"""Retrain ONE spot of a finished splat model from a short re-filmed clip; every splat outside the spot stays exactly as it was
(12 Dec, owner: "if a spot is bad, re-film just that spot, without retraining the whole model"). The method is CL-Splats'
(ICCV 2025, github.com/jan-ackermann/cl-splats, MIT): find the region the new frames cover, optimise only the splats inside it
(gradients of all others never exist here: they are plain tensors, not parameters), grow and prune only inside it, so the
result is the old model with that region replaced: no seams to blend, no other view changes.

Inputs come from patch_register.py (new frames' poses in the OLD COLMAP world, seed points). The trained model lives in
gsplat's normalised world, which gsplat recomputes from ALL cameras: it is rebuilt here from the OLD model only (Parser of the
old data) and forced on the new cameras, so old splats, the tour plan and every place stay where they are.

Usage (gsplat examples dir on PYTHONPATH): python patch_train.py <old data dir: images/ + sparse/0> <old model.ply>
       <register out dir> <new frames dir> <out dir>
Env:   PATCH_STEPS (4000), PATCH_HOLD (5: every 5th new frame held out for the check), PATCH_OLD (0: the region learns
       from the clip only; 1: also from old frames that see it), PATCH_HOLE ('' | 'a,b': test only, cut a hole where old frames
       a..b look, see patch_job.py), PATCH_LIGHT (1: match the clip's light to the old model's, see 'lighting'),
       PATCH_SPOT ('x,y,z,r': the spot marked in the tour, room metres; else the region the clip covers)
Out:   <out>/model.ply (whole model, spot replaced), damaged.ply (hole test), patch_report.json, compare.jpg"""
import json, math, os, sys, time
import numpy as np, torch, torch.nn.functional as Fn, cv2
from PIL import Image
from datasets.colmap import Parser
from datasets.normalize import transform_cameras, transform_points
from gsplat.rendering import rasterization

DATA, PLY, REG, NEW, OUT = sys.argv[1:6]; os.makedirs(OUT, exist_ok=True); T0 = time.time(); dev = 'cuda'
STEPS, HOLD = int(os.environ.get('PATCH_STEPS', 4000)), int(os.environ.get('PATCH_HOLD', 5))
say = lambda *a: print(f'[patch {time.time() - T0:5.0f}s]', *a, flush=True)
torch.manual_seed(0); np.random.seed(0)


from patch_ply import read_ply, write_ply
cat = lambda a, b: {k: torch.cat([a[k], b[k]], 0) for k in a}
take = lambda s, m: {k: v[m] for k, v in s.items()}

# --- cameras: old ones as gsplat trained them, new ones forced into the same world
import norm_fix; p = norm_fix.fix(Parser(DATA, factor=1, normalize=True, test_every=8), DATA); T = p.transform; cid = p.camera_ids[0]   # a room chain's world (norm.json)
Kmat = p.Ks_dict[cid].copy(); W, H = p.imsize_dict[cid]; SC = float(p.scene_scale) * 1.1
reg = json.load(open(f'{REG}/patch_cams.json')); rr = json.load(open(f'{REG}/register_report.json'))
new_names = sorted(reg['frames']); c2w_new = transform_cameras(T, np.stack([np.linalg.inv(np.array(reg['frames'][n]['cam_from_world'])) for n in new_names]))
def load(path):
    im = np.asarray(Image.open(path).convert('RGB'))
    if len(p.params_dict[cid]) > 0:                                                         # undistort exactly like gsplat's Dataset
        im = cv2.remap(im, p.mapx_dict[cid], p.mapy_dict[cid], cv2.INTER_LINEAR); x, y, w, h = p.roi_undist_dict[cid]; im = im[y:y + h, x:x + w]
    return torch.from_numpy(im.copy())
held = [i for i in range(len(new_names)) if HOLD and i % HOLD == HOLD // 2]; trn_new = [i for i in range(len(new_names)) if i not in held]
seeds = np.load(f'{REG}/seeds.npz'); sxyz = transform_points(T, seeds['xyz'].astype(np.float64)).astype(np.float32); srgb = seeds['rgb']
say(f'old model frames {len(p.image_names)}, new frames placed {len(new_names)} ({len(trn_new)} train, {len(held)} held out), seeds {len(sxyz)}, scene scale {SC:.2f}')

s0 = read_ply(PLY, dev); N0 = s0['means'].shape[0]; shd = int(round(math.sqrt(s0['shN'].shape[1] + 1))) - 1
say(f'old model: {N0} splats, SH degree {shd}')
m0 = s0['means'].cpu().numpy()

def box_of(pts, lo=3, hi=97, grow=0.1):
    a, b = np.percentile(pts, lo, 0), np.percentile(pts, hi, 0); pad = (b - a) * grow + 0.02 * SC; return a - pad, b + pad
inside = lambda x, bx: np.all((x >= bx[0]) & (x <= bx[1]), 1)
paint = None; hp = 0.0
def near(x, P, h):                                                                   # within h of any painted dab: a KD-tree (13 Dec:
    from scipy.spatial import cKDTree                                                 # a whole room is thousands of dabs; the GPU distance
    out = np.zeros(len(x), bool); bx = inside(x, (P.min(0) - h, P.max(0) + h)); idx = np.flatnonzero(bx)   # matrix was 65k x dabs a chunk)
    if not len(idx): return out
    d, _ = cKDTree(np.asarray(P, np.float64)).query(np.asarray(x[idx], np.float64), k=1, distance_upper_bound=h); out[idx] = d < h
    return out

# --- test only: cut a hole where old frames a..b look (the "bad spot"), chosen from the OLD walk, not from the clip
hole = None; damaged = s0
if os.environ.get('PATCH_HOLE'):
    a, b = map(int, os.environ['PATCH_HOLE'].split(','))
    nm = next(p.image_names[i] for i in sorted(range(a, b + 1), key=lambda i: abs(i - (a + b) // 2)) if len(p.point_indices.get(p.image_names[i], [])) > 50)
    pts = p.points[p.point_indices[nm]]; c = np.median(pts, 0); half = np.percentile(np.abs(pts - c), 50, 0) * 1.3
    hole = (c - half, c + half); cut = inside(m0, hole)
    damaged = take(s0, torch.from_numpy(~cut).to(dev)); write_ply(damaged, f'{OUT}/damaged.ply')
    say(f'hole test: {int(cut.sum())} splats removed ({cut.mean() * 100:.1f} %) in a {np.round(2 * half, 2).tolist()} box where frame {nm} looks')

# --- the region the clip covers: its seed points and its camera centres
assert len(sxyz) >= 30, f'only {len(sxyz)} new 3D points: the clip has too little parallax or overlap to place a fix'
keep = inside(sxyz, box_of(sxyz, 2, 98, 0.0)); sxyz, srgb = sxyz[keep], srgb[keep]
region = box_of(np.concatenate([sxyz, c2w_new[:, :3, 3]]), 3, 97, 0.1)
spot = None
ROOM = os.environ.get('PATCH_KIND') == 'room'                                         # add a room (13 Dec, docs/ROOMS_PLAN.md)
if ROOM:   # the region = the new room itself: the 3D points only its frames see (room_register.py seeds), thinned to dabs one brush apart
    lv = f'{DATA}/full/level.json'
    if os.path.exists(lv):
        Mv = np.array(json.load(open(lv))['matrix']); Rv, tv = Mv[:3, :3], Mv[:3, 3]
        sv = float(1.35 / max(np.median(p.camtoworlds[:, :3, 3] @ Rv[1] + tv[1]), 1e-6))    # metres per scene unit (make_tour.build)
        hp = float(os.environ.get('ROOM_BRUSH_M', 0.3)) / sv
    else: hp = 0.01 * SC
    key = np.floor(sxyz / hp).astype(np.int64); _, inv_, cnt_ = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    inv_ = inv_.reshape(-1); paint = np.stack([np.bincount(inv_, sxyz[:, i]) / cnt_ for i in range(3)], 1)
    region = (paint.min(0) - hp, paint.max(0) + hp)
    say(f'new room: {len(sxyz)} new points -> {len(paint)} dabs, brush {hp:.4f} scene units; old splats near them may change (the doorway)')
    if os.environ.get('PATCH_DENSE') and os.path.exists(os.environ['PATCH_DENSE']):   # dense start (dense_init.py on the new room's frames,
        dz = np.load(os.environ['PATCH_DENSE']); dx, dc = dz['xyz'].astype(np.float32), dz['rgb'].astype(np.uint8)   # building world):
        kd = near(dx, paint, 1.5 * hp); sxyz, srgb = np.concatenate([sxyz, dx[kd]]), np.concatenate([srgb, dc[kd]])   # only where the new room is
        say(f'dense start: {int(kd.sum())} of {len(dx)} depth points inside the new room added to the seeds ({len(sxyz)} seeds)')
if os.environ.get('PATCH_SPOT'):                                                      # the spot the admin marked in the tour (pois.json
    x, y, z, rr_ = map(float, os.environ['PATCH_SPOT'].split(','))                    # `fixes`, room metres) -> this model's world: the
    lv = f'{DATA}/full/level.json'; assert os.path.exists(lv), 'PATCH_SPOT needs the old run\'s full/level.json'   # tour's own map, inverted
    Mv = np.array(json.load(open(lv))['matrix']); Rv, tv = Mv[:3, :3], Mv[:3, 3]
    sv = float(1.35 / max(np.median(p.camtoworlds[:, :3, 3] @ Rv[1] + tv[1]), 1e-6))   # make_tour.build: room = (model R^T + t) * s
    c_ = (np.array([x, y, z]) / sv - tv) @ Rv; h_ = rr_ / sv
    spot = (c_ - h_, c_ + h_); clip_box = region
    seen = inside(np.concatenate([sxyz, c2w_new[:, :3, 3]]), (spot[0] - 3 * h_, spot[1] + 3 * h_)).mean()
    say(f'marked spot: {rr_} m ball -> {2 * h_:.3f} scene units; clip points near it: {seen * 100:.0f} %')
    assert inside(sxyz, spot).sum() >= 10 or inside(mb := damaged['means'].cpu().numpy(), spot).sum() >= 10, \
        'the marked spot is empty in both the old model and the clip: check that the clip films that spot'
    region = spot; sxyz, srgb = sxyz[inside(sxyz, (spot[0] - 0.1 * h_, spot[1] + 0.1 * h_))], srgb[inside(sxyz, (spot[0] - 0.1 * h_, spot[1] + 0.1 * h_))]
    if os.environ.get('PATCH_PAINT'):                                                 # painted dabs (13 Dec, owner: "why circle, why not a brush"):
        b_, *q_ = os.environ['PATCH_PAINT'].split(';')                                # only splats within one brush of a dab are rebuilt, not the
        paint = (np.array([list(map(float, x.split(','))) for x in q_]) / sv - tv) @ Rv; hp = float(b_) / sv   # whole ball; same map as the spot
        region = (paint.min(0) - hp, paint.max(0) + hp)                               # (box: training views, pruning bounds, reports)
        kk = near(sxyz, paint, 1.1 * hp); sxyz, srgb = sxyz[kk], srgb[kk]
        say(f'painted area: {len(paint)} dabs, brush {float(b_)} m -> {hp:.3f} scene units; clip points on it: {int(kk.sum())}')
    assert len(sxyz) >= 10 or os.environ.get('PATCH_SIM'), f'only {len(sxyz)} new 3D points inside the marked spot: film closer to it, slowly, with more sideways movement'
if os.environ.get('PATCH_REGION') == 'hole' and hole is not None and spot is None:    # test (run 11): the region is the bad spot
    hc, hh = (hole[0] + hole[1]) / 2, (hole[1] - hole[0]) / 2 * float(os.environ.get('PATCH_REGION_GROW', 2.0))   # itself, as if marked
    region = (hc - hh, hc + hh); kk = inside(sxyz, (hc - 1.1 * hh, hc + 1.1 * hh)); sxyz, srgb = sxyz[kk], srgb[kk]  # in the tour, not all
    say(f'region = the bad spot grown x{os.environ.get("PATCH_REGION_GROW", 2.0)} (not everything the clip sees); clip points inside: {int(kk.sum())}')
if os.environ.get('PATCH_REGION') == 'hole_paint' and hole is not None and spot is None:   # test (14 Dec): the bad spot PAINTED,
    lv = f'{DATA}/full/level.json'                                                    # as the tour's brush paints a damaged surface:
    if os.path.exists(lv):                                                            # the cut splats' centres thinned to dabs one
        Mv = np.array(json.load(open(lv))['matrix']); Rv, tv = Mv[:3, :3], Mv[:3, 3]  # brush apart (brush 0.2 m, the tour's default),
        sv = float(1.35 / max(np.median(p.camtoworlds[:, :3, 3] @ Rv[1] + tv[1]), 1e-6)); hp = float(os.environ.get('PATCH_PAINT_M', 0.2)) / sv
    else: hp = float(np.max(hole[1] - hole[0])) * 0.15                                # then exactly the PATCH_PAINT path below
    cm = np.asarray(m0)[cut]; key = np.floor(cm / hp).astype(np.int64); _, inv_, cnt_ = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    inv_ = inv_.reshape(-1); paint = np.stack([np.bincount(inv_, cm[:, i]) / cnt_ for i in range(3)], 1)
    region = (paint.min(0) - hp, paint.max(0) + hp); kk = near(sxyz, paint, 1.1 * hp); sxyz, srgb = sxyz[kk], srgb[kk]
    say(f'painted hole: {len(paint)} dabs over the {int(cut.sum())} cut splats, brush {hp:.4f} scene units; clip points on it: {int(kk.sum())}')
mb = damaged['means'].cpu().numpy(); act = near(mb, paint, hp) if paint is not None else inside(mb, region)
frozen = take(damaged, torch.from_numpy(~act).to(dev)); active0 = take(damaged, torch.from_numpy(act).to(dev))
say(f'region {np.round(region[1] - region[0], 2).tolist()} (scene units): {int(act.sum())} old splats retrained ({act.mean() * 100:.1f} %), {int((~act).sum())} frozen')
if hole is not None: say('hole box inside the region:', bool(np.all(hole[0] >= region[0]) and np.all(hole[1] <= region[1])))

# seeds -> new splats (3DGS init: scale = mean distance to the 3 nearest seeds)
if len(sxyz) < 4: sxyz, srgb = sxyz[:0], srgb[:0]                                   # no new points there: the old splats alone are retrained
xs = torch.tensor(sxyz, device=dev)
if len(sxyz) >= 4:                                                                 # 3 nearest seeds (KD-tree: a room has 100k+ seeds)
    from scipy.spatial import cKDTree
    dd, _ = cKDTree(sxyz.astype(np.float64)).query(sxyz.astype(np.float64), k=4); nn_ = torch.tensor(dd[:, 1:].mean(1), device=dev, dtype=torch.float32)
else: nn_ = torch.zeros(len(xs), device=dev)
nn_ = nn_.clamp(1e-4, 0.05 * SC)
C0 = 0.28209479177387814
seed = dict(means=xs, sh0=((torch.tensor(srgb, device=dev).float() / 255 - 0.5) / C0)[:, None, :], shN=torch.zeros(len(xs), active0['shN'].shape[1], 3, device=dev),
            opacities=torch.logit(torch.full((len(xs),), 0.1, device=dev)), scales=torch.log(nn_)[:, None].repeat(1, 3),
            quats=torch.tensor([[1., 0, 0, 0]], device=dev).repeat(len(xs), 1))
active = cat(active0, seed)

# --- training views: the new frames + old frames that look at the region (closest first, at most 3x the new ones)
ctr = (region[0] + region[1]) / 2; rad = np.linalg.norm(region[1] - region[0]) / 2
def sees(c2w):
    w2c = np.linalg.inv(c2w); xc = w2c[:3, :3] @ ctr + w2c[:3, 3]
    if xc[2] <= 0.05: return False
    u = Kmat @ xc; u = u[:2] / u[2]; return -0.1 * W < u[0] < 1.1 * W and -0.1 * H < u[1] < 1.1 * H
dn = np.median(np.linalg.norm(c2w_new[:, :3, 3] - ctr, axis=1))
old_ok = [i for i in range(len(p.image_names)) if sees(p.camtoworlds[i]) and np.linalg.norm(p.camtoworlds[i][:3, 3] - ctr) < max(2.5 * dn, rad * 2)]
by_dist = sorted(old_ok, key=lambda i: np.linalg.norm(p.camtoworlds[i][:3, 3] - ctr))   # not 'near': that is the painted-area test (13 Dec crash)
old_test = [i for i in by_dist if i % 8 == 0][:12]                                    # never trained on, by the old model either
# PATCH_OLD=0 (default): the region learns from the clip only, like CL-Splats (the old frames there are the bad ones, or show
# what has changed); 1: also old frames that look at it (closest first, at most 3x the clip's, never the held-out ones)
old_ok = [i for i in by_dist if i % 8][:3 * len(trn_new)] if os.environ.get('PATCH_OLD', '0') == '1' else []
if ROOM:                                                                              # old frames that share 3D points with the new ones
    ix = {n: i for i, n in enumerate(p.image_names)}                                  # (the doorway: VastGaussian-style visibility), not
    shared = [ix[n] for n, _ in sorted(rr.get('old_shared', {}).items(), key=lambda kv: -kv[1]) if n in ix]   # 'sees the centre'
    old_test = [i for i in shared if i % 8 == 0][:12]
    old_ok = [i for i in shared if i % 8][:max(1, int(0.5 * len(trn_new)))]
views = [('new', i, c2w_new[i], load(f'{NEW}/{new_names[i]}')) for i in trn_new] + [('old', i, p.camtoworlds[i], load(p.image_paths[i])) for i in old_ok]
say(f'training views: {len(trn_new)} new + {len(old_ok)} old that see the region')

Kt = torch.tensor(Kmat, dtype=torch.float32, device=dev)[None]
def render(s, c2w, keep_grad=False):
    vm = torch.tensor(np.linalg.inv(c2w), dtype=torch.float32, device=dev)[None]
    img, alpha, info = rasterization(s['means'], Fn.normalize(s['quats'], dim=-1), torch.exp(s['scales']), torch.sigmoid(s['opacities']),
                                     torch.cat([s['sh0'], s['shN']], 1), vm, Kt, W, H, sh_degree=shd, packed=False)
    if keep_grad: info['means2d'].retain_grad()
    return img[0], alpha[0, ..., 0], info

# --- lighting: the clip may be filmed at another time of day (owner, 12 Dec: "the model at night, the fix in the morning").
# The region must match the OLD model's light, or the fixed spot shows as a patch. Every clip frame also sees the untouched
# surroundings: there the old model is the target, so one colour map clip -> old light is fitted on those pixels (all clip
# frames pooled, robust: the worst 25 % dropped twice, against parallax, moved things, people) and applied to every clip frame
# before training. Per channel: affine 3x4 plus a square term (a camera's tone curve differs by exposure); identity if too
# little surrounding is visible. It cannot undo light that changes direction (sun patches, shadows): those are measured and
# reported (light_match), so the operator knows to re-film with the same lights.
def feats(x): return torch.cat([x, x * x, torch.ones_like(x[:, :1])], 1)           # r g b r2 g2 b2 1
def surround(c2w, gt):
    with torch.no_grad():
        ref, a_f, _ = render(frozen, c2w); _, a_r, _ = render(active0, c2w) if len(active0['means']) else (None, torch.zeros_like(a_f), None)
    m = (a_f > 0.95) & (a_r < 0.05); return gt.reshape(-1, 3)[m.reshape(-1)], ref.clamp(0, 1).reshape(-1, 3)[m.reshape(-1)], float(m.float().mean())
CM = None; light = dict(fitted=False)
if os.environ.get('PATCH_LIGHT', '1') == '1':
    X, Y, shares = [], [], []
    for i in range(len(new_names)):
        gt = load(f'{NEW}/{new_names[i]}').to(dev).float() / 255; x_, y_, sh_ = surround(c2w_new[i], gt); shares.append(sh_)
        if ROOM and sh_ < 0.3: continue                                              # a new room: only doorway frames show the old light
        if len(x_): pick = torch.randperm(len(x_), device=dev)[:20000]; X.append(x_[pick]); Y.append(y_[pick])
    X = torch.cat(X) if X else torch.zeros(0, 3, device=dev); Y = torch.cat(Y) if Y else torch.zeros(0, 3, device=dev)
    light.update(surround_share=round(float(np.median(shares)), 3), pixels=int(len(X)))
    if len(X) > 20000:
        keep = torch.ones(len(X), dtype=torch.bool, device=dev)
        for _ in range(3):
            sol = torch.linalg.lstsq(feats(X[keep]), Y[keep]).solution; res = ((feats(X) @ sol).clamp(0, 1) - Y).abs().sum(1)
            keep = res <= torch.quantile(res[keep], 0.75)
        CM = sol; fit = (feats(X[keep]) @ CM).clamp(0, 1)
        p_raw = float(-10 * torch.log10(((X[keep] - Y[keep]) ** 2).mean())); p_fit = float(-10 * torch.log10(((fit - Y[keep]) ** 2).mean()))
        gain = (feats(torch.full((1, 3), 0.5, device=dev)) @ CM)[0] / 0.5
        light.update(fitted=True, psnr_raw=round(p_raw, 2), psnr_matched=round(p_fit, 2), mid_grey_gain_rgb=[round(float(g), 3) for g in gain],
                     too_different=p_fit < 22, note='matched' if p_fit >= 22 else 'the light differs in more than brightness/colour (sun, shadows, lamps): re-film with the same lights for a seamless fix')
    say('light match:', json.dumps(light))
def match(gt):                                                                        # clip frame -> the old model's light
    if CM is None: return gt
    h_, w_ = gt.shape[:2]; return (feats(gt.reshape(-1, 3)) @ CM).clamp(0, 1).reshape(h_, w_, 3)

try:
    from fused_ssim import fused_ssim
    ssim = lambda a, b: fused_ssim(a.permute(2, 0, 1)[None], b.permute(2, 0, 1)[None], padding='valid')
except Exception:
    def ssim(a, b, C1=0.01 ** 2, C2=0.03 ** 2):
        a, b = a.permute(2, 0, 1)[None], b.permute(2, 0, 1)[None]; f = lambda x: Fn.avg_pool2d(x, 11, 1, 5)
        mu_a, mu_b = f(a), f(b); sa, sb, sab = f(a * a) - mu_a ** 2, f(b * b) - mu_b ** 2, f(a * b) - mu_a * mu_b
        return (((2 * mu_a * mu_b + C1) * (2 * sab + C2)) / ((mu_a ** 2 + mu_b ** 2 + C1) * (sa + sb + C2))).mean()

LR = dict(means=1.6e-4 * SC, scales=5e-3, quats=1e-3, opacities=5e-2, sh0=2.5e-3, shN=2.5e-3 / 20)
aff = torch.nn.Parameter(torch.zeros(len(views), 3, 4, device=dev))          # per-view colour fix (phone exposure), identity at 0
def make_opt(act):
    ps = {k: torch.nn.Parameter(v.detach().clone()) for k, v in act.items()}
    return ps, torch.optim.Adam([dict(params=[ps[k]], lr=LR[k], name=k) for k in ps] + [dict(params=[aff], lr=1e-3, name='aff')], eps=1e-15)
P, opt = make_opt(active); NF = frozen['means'].shape[0]
acc = torch.zeros(P['means'].shape[0], device=dev); cnt = torch.zeros_like(acc)
grow_until = int(STEPS * 0.6); GROW_EVERY = int(os.environ.get('PATCH_GROW_EVERY', 100)); new_cap = int(os.environ.get('PATCH_MAX_NEW', 600_000))
for it in range(STEPS):
    k = np.random.randint(len(trn_new)) if np.random.rand() < 0.5 else np.random.randint(len(views))
    kind_, _, c2w, gt = views[k]; gt = gt.to(dev).float() / 255
    if kind_ == 'new': gt = match(gt)
    for g in opt.param_groups:                                                     # position rate decays like 3DGS (x0.01 over the run)
        if g['name'] == 'means': g['lr'] = LR['means'] * (0.01 ** (it / max(1, STEPS)))
    img, _, info = render(cat(frozen, P), c2w, keep_grad=True)
    A = aff[k]; img = img @ (torch.eye(3, device=dev) + A[:, :3]).T + A[:, 3]
    loss = 0.8 * (img - gt).abs().mean() + 0.2 * (1 - ssim(img, gt))
    opt.zero_grad(set_to_none=True); loss.backward(); opt.step()
    with torch.no_grad():
        g2 = info['means2d'].grad[0, NF:].clone(); g2[:, 0] *= W / 2; g2[:, 1] *= H / 2
        vis = info['radii'][0, NF:] > 0
        if vis.dim() > 1: vis = vis.all(-1)
        acc[vis] += g2[vis].norm(dim=-1); cnt[vis] += 1
    if 300 <= it < grow_until and it % GROW_EVERY == 0 and it:                            # grow + prune, inside the region only
        with torch.no_grad():
            cur = {k_: v.detach() for k_, v in P.items()}; n = cur['means'].shape[0]
            g = acc / cnt.clamp(min=1); big = torch.exp(cur['scales']).max(1).values > 0.01 * SC
            grow = (g > 2e-4) & (n - len(active0['means']) < new_cap)
            clone, split = grow & ~big, grow & big
            sp = take(cur, split); std = torch.exp(sp['scales']); q = Fn.normalize(sp['quats'], dim=-1)
            w_, x_, y_, z_ = q.unbind(-1)                                          # rotation matrices of the split splats
            R = torch.stack([1 - 2 * (y_ * y_ + z_ * z_), 2 * (x_ * y_ - w_ * z_), 2 * (x_ * z_ + w_ * y_),
                             2 * (x_ * y_ + w_ * z_), 1 - 2 * (x_ * x_ + z_ * z_), 2 * (y_ * z_ - w_ * x_),
                             2 * (x_ * z_ - w_ * y_), 2 * (y_ * z_ + w_ * x_), 1 - 2 * (x_ * x_ + y_ * y_)], -1).reshape(-1, 3, 3)
            kids = []
            for _ in range(2):
                c_ = dict(sp); c_['means'] = sp['means'] + (R @ (torch.randn_like(std) * std)[..., None])[..., 0]
                c_['scales'] = sp['scales'] - math.log(1.6); kids.append(c_)
            keepm = ~split
            op = torch.sigmoid(cur['opacities']); cm_ = cur['means'].cpu().numpy()
            outside = ~torch.from_numpy(near(cm_, paint, 1.5 * hp) if paint is not None else inside(cm_, (region[0] - 0.25 * (region[1] - region[0]), region[1] + 0.25 * (region[1] - region[0])))).to(dev)
            keepm &= (op > 0.005) & ~outside
            nxt = cat(cat(take(cur, keepm), take(cur, clone & keepm)), cat(kids[0], kids[1]))
            say(f'step {it}: loss {loss.item():.4f}, {int(clone.sum())} cloned, {int(split.sum())} split, {int((~keepm & ~split).sum())} pruned -> {nxt["means"].shape[0]} active')
            P, opt = make_opt(nxt); acc = torch.zeros(nxt['means'].shape[0], device=dev); cnt = torch.zeros_like(acc)
    elif it % 500 == 0: say(f'step {it}: loss {loss.item():.4f}')
with torch.no_grad():
    fin = {k: v.detach() for k, v in P.items()}; fin = take(fin, torch.sigmoid(fin['opacities']) > 0.005)
    patched = cat(frozen, fin)
n_out = write_ply(patched, f'{OUT}/model.ply'); train_min = (time.time() - T0) / 60
say(f'patched model: {n_out} splats ({len(fin["means"])} in the region, was {int(act.sum())}) after {train_min:.1f} min')

# --- the check: held-out new frames (never trained on), old frames far from the spot (must be unchanged)
def psnr(a, b, m=None):
    e = ((a - b) ** 2).mean(-1); e = e[m] if m is not None else e; return float(-10 * torch.log10(e.mean().clamp(min=1e-10)))
def fair(img, gt):                                                                   # one colour fix per frame (least squares), for all models alike
    X = torch.cat([img.reshape(-1, 3), torch.ones(img.shape[0] * img.shape[1], 1, device=dev)], 1)
    sol = torch.linalg.lstsq(X, gt.reshape(-1, 3)).solution; return (X @ sol).reshape(img.shape).clamp(0, 1)
rows, ev = [], []
with torch.no_grad():
    hole_s = take(s0, torch.from_numpy(inside(m0, hole)).to(dev)) if hole is not None else None
    for i in held:
        raw = load(f'{NEW}/{new_names[i]}').to(dev).float() / 255; gt = raw if ROOM else match(raw); c2w = c2w_new[i]
        r = {nm: render(s, c2w)[0].clamp(0, 1) for nm, s in (('before', s0), ('damaged', damaged), ('after', patched))}
        m = (render(hole_s, c2w)[1] > 0.5) if hole_s is not None and len(hole_s['means']) else None
        e = dict(frame=new_names[i])
        for nm, im in r.items():
            e[nm] = round(psnr(im, gt), 2); e[nm + '_fair'] = round(psnr(fair(im, gt), gt), 2)
            if m is not None and m.sum() > 100: e[nm + '_spot'] = round(psnr(fair(im, gt), gt, m), 2)
        if m is not None: e['spot_pixels'] = int(m.sum())
        ev.append(e); rows.append(torch.cat(([raw] if CM is not None else []) + [gt] + [r[k] for k in ('before', 'damaged', 'after') if k in r and (k != 'damaged' or hole is not None)], 1))
    old_ev = []                                                                    # old views of the spot: no worse after the fix
    for i in old_test:
        gt = load(p.image_paths[i]).to(dev).float() / 255
        old_ev.append([round(psnr(fair(render(s, p.camtoworlds[i])[0].clamp(0, 1), gt), gt), 2) for s in (s0, damaged, patched)])
    far = sorted(range(len(p.image_names)), key=lambda i: -np.linalg.norm(p.camtoworlds[i][:3, 3] - ctr))[:3]
    same = [round(psnr(render(s0, p.camtoworlds[i])[0].clamp(0, 1), render(patched, p.camtoworlds[i])[0].clamp(0, 1)), 1) for i in far]
    same_hole = [round(psnr(render(s0, p.camtoworlds[i])[0].clamp(0, 1), render(damaged, p.camtoworlds[i])[0].clamp(0, 1)), 1) for i in far] if hole is not None else None   # how much the hole alone changes them
if rows:
    pick = rows[:: max(1, len(rows) // 3)][:3]; sheet = torch.cat(pick, 0).cpu().numpy()
    sc = 1600 / sheet.shape[1]; Image.fromarray((sheet * 255).astype(np.uint8)).resize((1600, int(sheet.shape[0] * sc))).save(f'{OUT}/compare.jpg', quality=90)
mean = lambda k: round(float(np.mean([e[k] for e in ev if k in e])), 2) if any(k in e for e in ev) else None
rep = dict(new_frames=rr['new_frames'], placed=len(new_names), held_out=len(held), train_views_new=len(trn_new), train_views_old=len(old_ok),
           seeds=int(len(sxyz)), splats_before=N0, splats_after=n_out, region_splats_before=int(act.sum()), region_splats_after=int(len(fin['means'])),
           region_share=round(float(act.mean()), 4), steps=STEPS, minutes=round(train_min, 1),
           heldout=dict(before=mean('before'), damaged=mean('damaged') if hole is not None else None, after=mean('after'),
                        before_fair=mean('before_fair'), damaged_fair=mean('damaged_fair') if hole is not None else None, after_fair=mean('after_fair'),
                        before_spot=mean('before_spot'), damaged_spot=mean('damaged_spot'), after_spot=mean('after_spot')),
           old_views_of_spot=dict(frames=len(old_ev), before_fair=round(float(np.mean([x[0] for x in old_ev])), 2) if old_ev else None,
                                  damaged_fair=round(float(np.mean([x[1] for x in old_ev])), 2) if old_ev and hole is not None else None,
                                  after_fair=round(float(np.mean([x[2] for x in old_ev])), 2) if old_ev else None),
           light_match=light, spot=None if spot is None else dict(room=os.environ['PATCH_SPOT'], scene_box=[np.round(spot[0], 4).tolist(), np.round(spot[1], 4).tolist()],
                                                                    painted_dabs=None if paint is None else len(paint)), used_old_frames=len(old_ok), far_views_unchanged_psnr=same, far_views_with_hole_psnr=same_hole, hole_test=hole is not None, room=dict(dabs=len(paint), brush=round(float(hp), 5), old_shared=len(rr.get('old_shared', {})), old_near_overlap_test=len(old_test)) if ROOM else None, per_frame=ev)
json.dump(rep, open(f'{OUT}/patch_report.json', 'w'), indent=1); say('PATCH', json.dumps({k: v for k, v in rep.items() if k != 'per_frame'}))
