import base64, gc, glob, io, json, os, shutil, subprocess, sys, time
"""Proof of the mirror fix (final/mirror.py) on Mirror-NeRF's real rooms (zju3dv/Mirror-NeRF, MIT code; the iPad captures the
mirror papers report on: market, lounge, discussion room). Kaggle T4, started by v3/mirror_proof_gh.py.

Per room: gsplat 1.5.3 MCMC (plain 3DGS, the tour's kind of model) on the published photos and iPad poses, every 8th photo held
out. The mirror is found from the mirror masks of TRAINING photos only, the way the admin marks it in the tour: the wall ring just
outside the mask gives the plane (rendered depth, RANSAC), the mask's rays on that plane give the outline. Then the bake, and the
held-out photos are scored before and after: PSNR of the whole photo, inside the mirror (the mask) and outside it (must not
change). Side-by-side pictures (photo | before | after) are kept. Output: out/report.json, out/<room>_*.jpg."""
cfg = json.loads(os.environ.get('JOB_CFG', '{}')); T0 = time.time(); W = '/kaggle/working'; OUT = f'{W}/out'; os.makedirs(OUT, exist_ok=True)


def say(*a):
    m = f'[{(time.time() - T0) / 60:5.1f} min] ' + ' '.join(map(str, a)); print(m, flush=True); open(f'{OUT}/log.txt', 'a').write(m + '\n')


def sh(c, check=False):
    r = subprocess.run(c, shell=True, executable='/bin/bash'); assert r.returncode == 0 or not check, f'failed: {c[:200]}'; return r.returncode


INP = os.path.dirname((glob.glob('/kaggle/input/**/mirror.py', recursive=True) or [''])[0]); assert INP, 'no mirror.py in the inputs'
sys.path.insert(0, INP); import mirror, thin_model                                         # final/mirror.py, as pushed with the inputs
# Kaggle unpacks a .zip it is given (run 49389901090 failed looking for scenes.zip): use the folder, or unpack the zip if it is still one
zp = glob.glob('/kaggle/input/**/scenes.zip', recursive=True)
if zp and os.path.isfile(zp[0]): shutil.unpack_archive(zp[0], f'{W}/scenes')
else:
    tj = glob.glob('/kaggle/input/**/transforms.json', recursive=True); assert tj, 'no rooms (transforms.json) in the inputs'
    os.makedirs(f'{W}/scenes', exist_ok=True)
    for t in tj:
        if not os.path.exists(f'{W}/scenes/{os.path.basename(os.path.dirname(t))}'): os.symlink(os.path.dirname(t), f'{W}/scenes/{os.path.basename(os.path.dirname(t))}')
print('rooms in the inputs:', sorted(os.listdir(f'{W}/scenes')), flush=True)

PKGS = 'ninja gsplat==1.5.3 viser tyro "torchmetrics[image]" tensorboard tensorly scikit-learn "imageio[ffmpeg]" pyyaml matplotlib splines plyfile scikit-image trimesh opencv-python-headless'
sh(f'git clone -q --depth 1 -b v1.5.3 https://github.com/nerfstudio-project/gsplat {W}/gsplat; touch {W}/gsplat/examples/datasets/__init__.py; '
   f'echo "torch==$(python -c "import torch; print(torch.__version__)")" > {W}/pin.txt; pip install -q -c {W}/pin.txt {PKGS} || pip install -q {PKGS}; '
   'pip install -q --no-deps "git+https://github.com/nerfstudio-project/nerfview@4538024fe0d15fd1a0e4d760f3695fc44ca72787" '
   '"git+https://github.com/rmbrualla/pycolmap@cc7ea4b7301720ac29287dbe450952511b32125e"; '
   'sed -i "s/np.uint64(-1)/np.uint64(np.iinfo(np.uint64).max)/" $(python -c "import importlib.util as u; print(u.find_spec(\'pycolmap\').submodule_search_locations[0])")/scene_manager.py; '
   'TORCH_CUDA_ARCH_LIST=7.5 pip install -q --no-build-isolation "git+https://github.com/rahul-goel/fused-ssim@328dc9836f513d00c4b5bc38fe30478b4435cbb5" || echo "fused-ssim did not build"')
EX = f'{W}/gsplat/examples'; PP = ''
if sh('python -c "import fused_ssim"'): os.makedirs(f'{W}/shim', exist_ok=True); shutil.copy(f'{INP}/fused_ssim.py', f'{W}/shim/fused_ssim.py'); PP = f'{W}/shim'
say('dependencies in', '(pure-torch SSIM)' if PP else '')

import numpy as np, torch, cv2
import torch.nn.functional as Fn
sys.path.insert(0, EX)
from gsplat import rasterization
from datasets.colmap import Parser
DEV = 'cuda'


def colmap_from_ipad(scene, data, flip):
    """transforms.json (NeRF style: camera-to-world, OpenGL axes when flip) + the photos -> COLMAP binary model in data/sparse/0
    (metres, the iPad's own frame; the pycolmap fork's text reader is Python 2 code, so binary via final/thin_model.py), photos and
    masks at long side cfg['long']. Starting splats: 100k grey points spread over the cameras' box + 2 m (no SfM points here)."""
    J = json.load(open(f'{scene}/transforms.json')); fr = sorted(J['frames'], key=lambda f: os.path.basename(f['file_path']))
    os.makedirs(f'{data}/images', exist_ok=True); os.makedirs(f'{data}/masks', exist_ok=True)
    cams, ims, C, empty = {}, {}, [], np.zeros(0, dtype=[('x', '<f8'), ('y', '<f8'), ('p', '<i8')])
    for f in fr:
        name = os.path.basename(f['file_path']); name = name if name.endswith('.jpg') else name + '.jpg'
        im = cv2.imread(f'{scene}/images/{name}'); mk = cv2.imread(f'{scene}/masks/{name}', 0)
        if im is None or mk is None: continue                                              # transforms.json can list more frames than the folder holds
        H0, W0 = im.shape[:2]; k = cfg.get('long', 960) / max(H0, W0); Wd, Ht = round(W0 * k), round(H0 * k)
        cv2.imwrite(f'{data}/images/{name}', cv2.resize(im, (Wd, Ht), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 95])
        mk = ((mk > mk.max() / 2) * 255).astype(np.uint8) if mk.max() > 0 else mk                # some rooms store 0/1 masks, not 0/255
        cv2.imwrite(f'{data}/masks/{name[:-4]}.png', cv2.resize(mk, (Wd, Ht), interpolation=cv2.INTER_NEAREST))
        if 'intrinsics' in f: Kf = np.array(f['intrinsics'], float)
        elif 'fl_x' in J or 'fx' in J:
            fx = J.get('fl_x', J.get('fx')); Kf = np.array([[fx, 0, J.get('cx', W0 / 2)], [0, J.get('fl_y', J.get('fy', fx)), J.get('cy', H0 / 2)], [0, 0, 1]])
        else: fx = 0.5 * W0 / np.tan(0.5 * J['camera_angle_x']); Kf = np.array([[fx, 0, W0 / 2], [0, fx, H0 / 2], [0, 0, 1]])
        i = len(ims) + 1; cams[i] = (1, Wd, Ht, (Kf[0, 0] * k, Kf[1, 1] * k, Kf[0, 2] * k, Kf[1, 2] * k))     # 1 = PINHOLE
        c2w = np.array(f['transform_matrix'], float); c2w = c2w @ np.diag([1, -1, -1, 1]) if flip else c2w; w2c = np.linalg.inv(c2w); C.append(c2w[:3, 3])
        ims[i] = dict(qt=(*mirror.mat_to_quat(w2c[None, :3, :3])[0], *w2c[:3, 3]), cam=i, name=name, p2=empty)
    assert len(ims) >= 16, f'only {len(ims)} photos with poses and masks'
    C = np.array(C); P = np.random.default_rng(0).uniform(C.min(0) - 2, C.max(0) + 2, size=(100000, 3))
    thin_model.write_model(f'{data}/sparse/0', cams, ims, {j + 1: dict(xyz=tuple(p), rgb=(128, 128, 128), err=1.0, track=np.zeros((0, 2), np.int32)) for j, p in enumerate(P)})
    return len(ims), len(fr)


def train(data, res, steps):
    # one GPU: on two the trainer splits the splats between them and the saved .ply holds only one GPU's share
    c = (f'cd {EX} && CUDA_VISIBLE_DEVICES=0 PYTHONPATH={PP}:$PYTHONPATH python simple_trainer.py mcmc --data-dir {data} --data-factor 1 --result-dir {res} '
         f'--max-steps {steps} --eval-steps {steps} --save-steps {steps} --ply-steps {steps} --save-ply --disable-viewer --disable-video '
         f'--test-every 8 --no-normalize-world-space --strategy.cap-max {cfg.get("cap", 1000000)} '
         f'> {res}.log 2>&1')
    os.makedirs(res, exist_ok=True); rc = sh(c); st = sorted(glob.glob(f'{res}/stats/val_step*.json'))
    if rc or not st: print(open(f'{res}.log').read()[-3000:], flush=True); return None
    return json.load(open(st[-1]))


def load_ply(p):
    from plyfile import PlyData
    v = PlyData.read(p)['vertex'].data; g = lambda *c: np.stack([v[k].astype(np.float64) for k in c], 1)
    rest = sorted([k for k in v.dtype.names if k.startswith('f_rest_')], key=lambda k: int(k[7:])); K = len(rest) // 3
    return dict(means=g('x', 'y', 'z'), quats=g('rot_0', 'rot_1', 'rot_2', 'rot_3'), scales=g('scale_0', 'scale_1', 'scale_2'), opacities=v['opacity'].astype(np.float64),
                sh0=g('f_dc_0', 'f_dc_1', 'f_dc_2')[:, None, :], shN=g(*rest).reshape(len(v), 3, K).transpose(0, 2, 1))


def to_dev(s): return {k: torch.tensor(np.asarray(v), dtype=torch.float32, device=DEV) for k, v in s.items()}


@torch.no_grad()
def render(S, c2w, K, Wd, Ht):
    vm = torch.linalg.inv(torch.tensor(c2w, dtype=torch.float32, device=DEV))[None]; Kt = torch.tensor(K, dtype=torch.float32, device=DEV)[None]
    col = torch.cat([S['sh0'], S['shN']], 1); deg = int(round(np.sqrt(col.shape[1]))) - 1
    out, alpha, _ = rasterization(S['means'], Fn.normalize(S['quats'], dim=-1), torch.exp(S['scales']), torch.sigmoid(S['opacities']), col, vm, Kt, Wd, Ht,
                                  sh_degree=deg, render_mode='RGB+ED')
    return out[0, ..., :3].clamp(0, 1).cpu().numpy(), out[0, ..., 3].cpu().numpy(), alpha[0, ..., 0].cpu().numpy()


def find_mirror(S, par, idx, masks):
    """The mirror from training photos, as the admin would mark it: plane from the wall ring around the mask (rendered depth,
    RANSAC), outline = the masks' rays on that plane (convex hull of all views), room side = those cameras."""
    ring_pts, views = [], []
    for i in idx:
        m = masks[i]
        if m.mean() < 0.02: continue
        Ht, Wd = m.shape; K = par.Ks_dict[par.camera_ids[i]]; c2w = par.camtoworlds[i]; _, dep, al = render(S, c2w, K, Wd, Ht)
        ring = (cv2.dilate(m.astype(np.uint8), np.ones((31, 31), np.uint8)) > 0) & ~(cv2.dilate(m.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0) & (al > 0.95) & (dep > 0.05)
        v, u = np.nonzero(ring); sel = np.random.default_rng(i).permutation(len(u))[:4000]; u, v = u[sel], v[sel]
        d = np.linalg.inv(K) @ np.stack([u + 0.5, v + 0.5, np.ones_like(u, float)]); p = (d * dep[v, u]).T
        ring_pts.append(p @ c2w[:3, :3].T + c2w[:3, 3]); views.append(i)
        if len(views) >= 12: break
    assert views, 'no training photo shows the mirror'
    X = np.concatenate(ring_pts); rng = np.random.default_rng(0); best, bn = None, -1
    for _ in range(800):
        a, b, c = X[rng.choice(len(X), 3, replace=False)]; n = np.cross(b - a, c - a); L = np.linalg.norm(n)
        if L < 1e-9: continue
        n /= L; k = int((np.abs((X - a) @ n) < 0.015).sum())
        if k > bn: bn, best = k, (a, n)
    a, n = best; inl = X[np.abs((X - a) @ n) < 0.015]; c = inl.mean(0); n = np.linalg.svd(inl - c)[2][2]
    cams = par.camtoworlds[views][:, :3, 3]; n = n if ((cams.mean(0) - c) @ n) > 0 else -n
    u_ = np.linalg.svd(inl - c)[2][0]; v_ = np.cross(n, u_); P2 = []
    for i in views:
        m = masks[i]; K = par.Ks_dict[par.camera_ids[i]]; c2w = par.camtoworlds[i]; v, u = np.nonzero(m[::4, ::4]); u, v = u * 4, v * 4
        d = (np.linalg.inv(K) @ np.stack([u + 0.5, v + 0.5, np.ones_like(u, float)])).T @ c2w[:3, :3].T; o = c2w[:3, 3]
        dn = d @ n; cos = np.abs(dn) / np.linalg.norm(d, axis=1); t = ((c - o) @ n) / np.where(np.abs(dn) > 1e-9, dn, 1e-9)
        ok = (t > 0) & (cos > 0.15); Q = o + t[ok, None] * d[ok]; Q = Q[np.linalg.norm(Q - c, axis=1) < 6]   # grazing rays and far hits are noise
        if len(Q): P2.append(np.stack([(Q - c) @ u_, (Q - c) @ v_], 1))
    assert P2, 'the mask rays never meet the wall plane'
    P2 = np.concatenate(P2).astype(np.float32); hull = cv2.convexHull(P2)[:, 0]; per = cv2.arcLength(hull, True)
    hull = cv2.approxPolyDP(hull, 0.01 * per, True)[:, 0]
    corners = [list(map(float, c + x * u_ + y * v_)) for x, y in hull]
    ext = np.ptp(hull, 0); assert len(corners) >= 3 and ext.max() < 8, f'outline not a mirror: {len(corners)} corners, {ext.round(2).tolist()} m'
    return dict(corners=corners, inside=list(map(float, cams.mean(0)))), dict(views=len(views), ring_inliers=int(len(inl)), ring_points=int(len(X)),
                plane_rms_cm=round(float(np.sqrt((((inl - c) @ n) ** 2).mean())) * 100, 2), corners=len(corners))


def psnr(a, b, m=None):
    e = (a - b) ** 2; e = e[m] if m is not None else e
    return float(10 * np.log10(1 / max(e.mean(), 1e-10))) if e.size else None


rep = dict(source='zju3dv/Mirror-NeRF real captures (MIT code)', steps=cfg.get('steps', 15000), long=cfg.get('long', 960), scenes={})
for name in cfg.get('scenes', ['market', 'lounge', 'discussion_room']):
    scene = f'{W}/scenes/{name}'
    if not os.path.isdir(scene): say(name, 'not in the inputs'); continue
    try:
        R = {}
        # the iPad poses' axis convention is not written down: a short training on each, the better one is used
        pick = None
        for flip in (True, False):
            data = f'{W}/data_{name}_{int(flip)}'; n, listed = colmap_from_ipad(scene, data, flip); st = train(data, f'{W}/try_{name}_{int(flip)}', 1500)
            say(name, 'axes', 'OpenGL' if flip else 'OpenCV', 'short-training held-out PSNR', st and round(st['psnr'], 2))
            if st and (pick is None or st['psnr'] > pick[1]): pick = (flip, st['psnr'], data)
        assert pick, 'training failed both ways'
        flip, _, data = pick; t = time.time(); st = train(data, f'{W}/res_{name}', cfg.get('steps', 15000)); assert st, 'training failed'
        R.update(photos=n, listed_in_transforms=listed, axes='OpenGL' if flip else 'OpenCV', train_min=round((time.time() - t) / 60, 1), trainer_heldout=dict(psnr=round(st['psnr'], 3), ssim=round(st['ssim'], 4), lpips=round(st['lpips'], 4), splats=st.get('num_GS')))
        say(name, 'trained', R['trainer_heldout'])
        par = Parser(data, factor=1, normalize=False, test_every=8); N = len(par.image_names); ids = np.arange(N)
        test, trn = ids[ids % 8 == 0], ids[ids % 8 != 0]
        masks = [cv2.imread(f'{data}/masks/{os.path.splitext(nm)[0]}.png', 0) > 127 for nm in par.image_names]
        sh_ = np.array([m.mean() for m in masks]); say(name, f'mask share: photos over 2% {int((sh_ > 0.02).sum())}/{len(sh_)}, largest {sh_.max():.3f}')
        s0 = load_ply(sorted(glob.glob(f'{W}/res_{name}/ply/*.ply'))[-1]); S0 = to_dev(s0)
        mk, R['found'] = find_mirror(S0, par, trn, masks); say(name, 'mirror found from training photos:', R['found'])
        s1, R['bake'] = mirror.bake(s0, [mk]); S1 = to_dev(s1); say(name, 'bake:', R['bake'])
        rows, pics = [], 0
        for i in test:
            img = cv2.cvtColor(cv2.imread(par.image_paths[i]), cv2.COLOR_BGR2RGB).astype(np.float32) / 255; Ht, Wd = img.shape[:2]; m = masks[i][:Ht, :Wd]
            K = par.Ks_dict[par.camera_ids[i]]; b0 = render(S0, par.camtoworlds[i], K, Wd, Ht)[0]; b1 = render(S1, par.camtoworlds[i], K, Wd, Ht)[0]
            rows.append(dict(photo=par.image_names[i], mirror_share=round(float(m.mean()), 3), full=[psnr(b0, img), psnr(b1, img)],
                             mirror=[psnr(b0, img, m), psnr(b1, img, m)] if m.mean() > 0.01 else None, rest=[psnr(b0, img, ~m), psnr(b1, img, ~m)]))
            if m.mean() > 0.05 and pics < 4:
                pic = (np.concatenate([img, b0, b1], 1) * 255).astype(np.uint8); cv2.imwrite(f'{OUT}/{name}_{pics + 1}.jpg', cv2.cvtColor(pic, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 88]); pics += 1
        mv = [r for r in rows if r['mirror']]; avg = lambda L, k, j: round(float(np.mean([r[k][j] for r in L])), 3) if L else None
        R['heldout'] = dict(photos=len(rows), with_mirror=len(mv),
                            full_before=avg(rows, 'full', 0), full_after=avg(rows, 'full', 1),
                            mirror_before=avg(mv, 'mirror', 0), mirror_after=avg(mv, 'mirror', 1),
                            rest_before=avg(rows, 'rest', 0), rest_after=avg(rows, 'rest', 1),
                            full_before_mirror_photos=avg(mv, 'full', 0), full_after_mirror_photos=avg(mv, 'full', 1))
        # self-check: this scorer and the trainer score the same model on the same held-out photos
        R['heldout']['scorer_minus_trainer_db'] = round(R['heldout']['full_before'] - st['psnr'], 2)
        if abs(R['heldout']['scorer_minus_trainer_db']) > 1.5: say(name, 'WARNING: scorer disagrees with the trainer; numbers below are not valid')
        R['rows'] = rows; say(name, 'held-out:', R['heldout'])
    except Exception as e:
        import traceback; traceback.print_exc(); R['error'] = f'{type(e).__name__}: {str(e)[:300]}'; say(name, 'FAILED', R['error'])
    rep['scenes'][name] = R; json.dump(rep, open(f'{OUT}/report.json', 'w'), indent=1)
    for d in glob.glob(f'{W}/try_{name}_*') + glob.glob(f'{W}/data_{name}_*'): shutil.rmtree(d, ignore_errors=True)
    gc.collect(); torch.cuda.empty_cache()
say('done'); print(json.dumps({k: v.get('heldout', v.get('error')) for k, v in rep['scenes'].items()}, indent=1), flush=True)
