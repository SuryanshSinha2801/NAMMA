"""Floaters at unseen angles, measured against real photos (owner 15 Dec: "fix the unseen angle floaters using some model ... in our
rented gpu"). Machine side after final/rent_ab.sh (code/main.txt names this file). Every 8th photo lies on the filmed path, so it
says little about unseen angles. Here whole STRETCHES of the path are hidden from training (the stretches farthest, in place and
direction, from every other camera) and their photos are the ground truth for angles the model has never seen.
Variants, all commercially usable:
  base        the trainer picked by the A/B test (cfg['base'])
  carve       base, minus splats that hang in front of the measured depth in most photos that see them (no training)
  depth       base trained with a dense depth guide (Depth Anything 3 Base, Apache-2.0, put on the camera solve's scale per
              photo by dense_init.sfm_scale) through gsplat's own depth loss; idea: DN-Splatter / 3DGS depth regularisation
  *_fixer     the better of the above, then rounds of: render views off the path -> NVIDIA Fixer (code Apache-2.0, weights NVIDIA
              Open Model License) -> a few training steps on real photos + only the parts Fixer changed (Difix3D+'s published
              idea; our loop of fixer_refine.py). Fixer's colours are matched to the render first: no colour drift.
The hidden stretches are never used to choose the off-path views. Output: report.json, log.txt, look_*.jpg, *.ply"""
import gc, glob, json, os, shutil, subprocess, sys, time
W = '/root/w'; OUT = f'{W}/out'; cfg = json.load(open(f'{W}/cfg.json')); F = cfg['fix']; T0 = time.time(); EX = f'{W}/gsplat/examples'; CODE = f'{W}/code'
rep = dict(cfg=F, variants={}); DEV = 'cuda'


def say(*a):
    m = f'[{time.strftime("%H:%M:%S", time.gmtime())}] ' + ' '.join(map(str, a)); print(m, flush=True); open(f'{OUT}/log.txt', 'a').write(m + '\n')


def save(): rep['total_min'] = round((time.time() - T0) / 60, 1); json.dump(rep, open(f'{OUT}/report.json', 'w'), indent=1)


NGPU = len(subprocess.run(['nvidia-smi', '-L'], capture_output=True, text=True).stdout.strip().splitlines()); os.environ['CUDA_VISIBLE_DEVICES'] = '0'      # gsplat would split the splats over two GPUs
import cv2, numpy as np
LONG = cfg.get('long') or 1440; D = f'{W}/data_{LONG}'
os.makedirs(f'{D}/images', exist_ok=True); shutil.copytree(f'{W}/data/sparse', f'{D}/sparse', dirs_exist_ok=True)
for f in sorted(os.listdir(f'{W}/data/images')):
    im = cv2.imread(f'{W}/data/images/{f}'); h, w = im.shape[:2]; k = LONG / max(h, w)
    cv2.imwrite(f'{D}/images/{f}', cv2.resize(im, (round(w * k), round(h * k)), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 95])

# gsplat's example Dataset, two additions: the split can come from a file, and the depth guide replaces the sparse points
p = f'{EX}/datasets/colmap.py'; s = open(p).read()
a = '    def __len__(self):\n        return len(self.indices)'; assert s.count(a) == 1
s = s.replace(a, '        import os, json\n        if os.environ.get("NM_HIDE"):\n            hide = np.isin(indices, json.load(open(os.environ["NM_HIDE"])))\n'
                 '            self.indices = indices[~hide] if split == "train" else indices[hide]\n\n' + a)
a = '            data["points"] = torch.from_numpy(points).float()'; assert s.count(a) == 1
s = s.replace(a, '            import os\n            q = os.path.join(os.environ.get("NM_DEPTH", "/none"), f"{index:05d}.npy")\n            if os.path.exists(q):\n'
                 '                z = np.load(q); v, u = np.nonzero(z > 0); j = np.random.randint(0, len(v), 8192); v, u = v[j], u[j]\n'
                 '                points = np.stack([(u + 0.5) * image.shape[1] / z.shape[1] - 0.5, (v + 0.5) * image.shape[0] / z.shape[0] - 0.5], 1)\n'
                 '                depths = z[v, u].astype(np.float64)\n' + a)
open(p, 'w').write(s)

import torch
import torch.nn.functional as Fn
from PIL import Image
from scipy import ndimage
sys.path[:0] = [EX, CODE]
from datasets.colmap import Parser
from gsplat import rasterization
from plyfile import PlyData, PlyElement
from torchmetrics.image import StructuralSimilarityIndexMeasure
from torchmetrics.image.lpip import LearnedPerceptualImagePatchSimilarity
par = Parser(D, factor=1, normalize=True, test_every=8); C = par.camtoworlds; N = len(C)
K0 = par.Ks_dict[par.camera_ids[0]].copy(); H0, W0 = cv2.imread(par.image_paths[0]).shape[:2]                 # the files' own size (the Parser rounds down)

# the hidden stretches: blocks of the path whose frames are farthest from every camera outside the block
B, NB = F.get('block', 16), F.get('blocks', 4); pos, fwd = C[:, :3, 3], C[:, :3, 2]; R0 = float(np.median(np.linalg.norm(pos - pos.mean(0), axis=1)))
gap = np.linalg.norm(pos[:, None] - pos[None], axis=2) / R0 + np.degrees(np.arccos(np.clip(fwd @ fwd.T, -1, 1))) / 45
sc = []
for b in range(0, N - B + 1, B // 2):
    o = np.ones(N, bool); o[max(0, b - 2):b + B + 2] = False; sc.append((float(np.median(gap[b:b + B][:, o].min(1))), b))
hide = []
for g_, b in sorted(sc, reverse=True):
    if len(hide) < NB and all(abs(b - x[1]) >= 3 * B for x in hide): hide.append((g_, b))
hid = sorted({i for _, b in hide for i in range(b, b + B)}); hset = set(hid); tr = [i for i in range(N) if i not in hset]
json.dump(hid, open(f'{W}/hide.json', 'w')); rep['hidden'] = dict(stretches=[dict(first=par.image_names[b], gap=round(g_, 3)) for g_, b in sorted(hide, key=lambda x: x[1])], photos=len(hid))
m_ = np.ones(N, bool); m_[hid] = False; near = gap[hid][:, m_].min(1); rep['hidden']['gap_to_nearest_training_camera'] = [round(float(x), 3) for x in np.percentile(near, [10, 50, 90])]
say(f'{N} photos at {W0}x{H0}; hidden from training: {len(hid)} in {len(hide)} stretches; gap to the nearest training camera (1 = path radius or 45 deg), p10/50/90:', rep['hidden']['gap_to_nearest_training_camera'])
photo = lambda i: np.asarray(Image.open(par.image_paths[i]).convert('RGB'))
ssim_m = StructuralSimilarityIndexMeasure(data_range=1.0).to(DEV); lp = LearnedPerceptualImagePatchSimilarity(net_type='alex', normalize=True).to(DEV)


def load(ply):
    v = PlyData.read(ply)['vertex'].data; g = lambda *c: torch.tensor(np.stack([v[k] for k in c], 1), dtype=torch.float32, device=DEV)
    n = len([k for k in v.dtype.names if k.startswith('f_rest_')]) // 3
    return dict(means=g('x', 'y', 'z'), scales=g('scale_0', 'scale_1', 'scale_2'), quats=g('rot_0', 'rot_1', 'rot_2', 'rot_3'), opacities=g('opacity')[:, 0],
                sh0=g('f_dc_0', 'f_dc_1', 'f_dc_2')[:, None], shN=g(*[f'f_rest_{i}' for i in range(3 * n)]).reshape(-1, 3, n).transpose(1, 2).contiguous())


def write(S, ply):
    g = lambda n: S[n].detach().cpu().numpy(); n = S['shN'].shape[1]; r = g('shN').transpose(0, 2, 1).reshape(-1, 3 * n)
    col = {**{k: g('means')[:, i] for i, k in enumerate('xyz')}, **{f'f_dc_{i}': g('sh0')[:, 0, i] for i in range(3)}, **{f'f_rest_{i}': r[:, i] for i in range(3 * n)},
           'opacity': g('opacities'), **{f'scale_{i}': g('scales')[:, i] for i in range(3)}, **{f'rot_{i}': g('quats')[:, i] for i in range(4)}}
    o = np.empty(len(r), dtype=[(k, 'f4') for k in col])
    for k, x in col.items(): o[k] = x
    PlyData([PlyElement.describe(o, 'vertex')]).write(ply)


def render(S, c2w, K, w, h, depth=False):
    r, a, _ = rasterization(S['means'], Fn.normalize(S['quats'], dim=-1), torch.exp(S['scales']), torch.sigmoid(S['opacities']), torch.cat([S['sh0'], S['shN']], 1),
                            torch.linalg.inv(torch.as_tensor(c2w, dtype=torch.float32, device=DEV))[None], torch.as_tensor(K, dtype=torch.float32, device=DEV)[None],
                            w, h, sh_degree=int(round((S['shN'].shape[1] + 1) ** 0.5)) - 1, render_mode='RGB+ED' if depth else 'RGB')
    return r[0], a[0]


keep = {}


@torch.no_grad()
def score(name, S):
    R = []
    for i in hid:
        im = render(S, C[i], K0, W0, H0)[0].clamp(0, 1); gt = torch.tensor(photo(i), device=DEV).float() / 255; x, y = im.permute(2, 0, 1)[None], gt.permute(2, 0, 1)[None]
        R.append((-10 * np.log10(max(float(((im - gt) ** 2).mean()), 1e-10)), float(ssim_m(x, y)), float(lp(x, y))))
    R = np.array(R); keep[name] = R; worst = np.sort(R[:, 0])[:len(R) // 4].mean()
    q = dict(psnr=round(float(R[:, 0].mean()), 3), worst_quarter_psnr=round(float(worst), 3), ssim=round(float(R[:, 1].mean()), 4), lpips=round(float(R[:, 2].mean()), 4), splats=len(S['means']))
    if name != 'base' and 'base' in keep: q['photos_better_than_base'] = dict(psnr=int((R[:, 0] > keep['base'][:, 0]).sum()), lpips=int((R[:, 2] < keep['base'][:, 2]).sum()), of=len(R))
    rep['variants'].setdefault(name, {}).update(q); say(name, 'UNSEEN ANGLES:', json.dumps(q)); save(); return q


def train(name, depth=False):
    b = F['base']; res = f'{W}/res_{name}'; st = b['steps']
    shim = '' if subprocess.run([sys.executable, '-c', 'import fused_ssim'], capture_output=True).returncode == 0 else f'PYTHONPATH={CODE}/shim:$PYTHONPATH '      # fused-ssim did not build on Kaggle
    env = shim + f'NM_HIDE={W}/hide.json ' + (f'NM_DEPTH={W}/depth ' if depth else '')
    c = (f'cd {EX} && {env} python3 simple_trainer.py {b["strategy"]} --data-dir {D} --data-factor 1 --result-dir {res} --max-steps {st} --eval-steps {st} --save-steps {st} '
         f'--ply-steps {st} --save-ply --disable-viewer --disable-video {b.get("args", "")} {"--depth-loss --depth-lambda " + str(F.get("depth_lambda", 0.1)) if depth else ""} > {res}.log 2>&1')
    t = time.time(); say(name, 'training', st, 'steps'); rc = subprocess.run(c, shell=True).returncode; p = glob.glob(f'{res}/ply/*.ply')
    rep['variants'][name] = dict(rc=rc, train_min=round((time.time() - t) / 60, 1))
    if rc or not p: open(f'{OUT}/{name}_tail.log', 'w').write(open(f'{res}.log', errors='ignore').read()[-8000:]); raise RuntimeError(f'{name}: training failed (rc {rc})')
    shutil.rmtree(f'{res}/ckpts', ignore_errors=True); say(name, 'trained in', rep['variants'][name]['train_min'], 'min'); return p[0]


def depth_maps():
    """One metric-consistent depth map per training photo; photos whose map disagrees with their own SfM points are left out."""
    import dense_init, fix_workers
    os.makedirs(f'{W}/depth', exist_ok=True); json.dump([par.image_paths[i] for i in tr], open(f'{W}/dl.json', 'w')); py, ev = fix_workers.env('depth', W); sp, used = [], 0
    r = subprocess.run([py, f'{CODE}/fix_workers.py', 'depth', f'{W}/dl.json', f'{W}/raw'], env=ev, capture_output=True, text=True)
    if r.returncode: raise RuntimeError('depth worker: ' + (r.stdout + r.stderr)[-1500:])
    for n_, i in enumerate(tr):
            z = np.load(f'{W}/raw/{n_:05d}.npy'); sc_, n, spr = dense_init.sfm_scale(z, K0, W0, H0, np.linalg.inv(C[i]), par.points[par.point_indices.get(par.image_names[i], np.zeros(0, int))])
            if sc_ is None or spr > 0.10: continue
            z = z * sc_; z[dense_init.edges(z)] = 0; np.save(f'{W}/depth/{i:05d}.npy', z); used += 1; sp.append(spr)
    rep['depth'] = dict(model='depth-anything/DA3-BASE (Apache-2.0)', photos=len(tr), used=used, median_disagreement=round(float(np.median(sp or [9])), 4)); say('depth guide:', json.dumps(rep['depth'])); save()
    assert used > len(tr) * 0.3, 'too few photos with a trustworthy depth map'


@torch.no_grad()
def carve(S):
    """Drop splats that sit clearly in front of the measured surface in most of the training photos that see them."""
    n = len(S['means']); see, front = torch.zeros(n, device=DEV), torch.zeros(n, device=DEV)
    for i in tr:
        q = f'{W}/depth/{i:05d}.npy'
        if not os.path.exists(q): continue
        z = torch.tensor(np.load(q), device=DEV); h, w = z.shape; m = torch.tensor(np.linalg.inv(C[i]), dtype=torch.float32, device=DEV); pc = S['means'] @ m[:3, :3].T + m[:3, 3]; d = pc[:, 2]
        u = ((K0[0, 0] * pc[:, 0] / d + K0[0, 2]) * w / W0).long(); v = ((K0[1, 1] * pc[:, 1] / d + K0[1, 2]) * h / H0).long()
        ok = (d > 1e-4) & (u >= 0) & (u < w) & (v >= 0) & (v < h); zz = z[v.clamp(0, h - 1), u.clamp(0, w - 1)]; ok &= zz > 0
        see += ok; front += ok & (d < 0.85 * zz)
    bad = (see >= 5) & (front > 0.7 * see); rep['carved'] = dict(splats=int(bad.sum()), share=round(float(bad.float().mean()), 4)); say('carve:', json.dumps(rep['carved']))
    return {k: v[~bad] for k, v in S.items()}


def ssim_map(a, b, win=11):
    g = torch.exp(-((torch.arange(win, device=a.device) - win // 2) ** 2) / (2 * 1.5 ** 2)); g = g / g.sum(); k2 = (g[:, None] * g[None]).expand(3, 1, win, win)
    f = lambda x: Fn.conv2d(x, k2, padding=win // 2, groups=3); a, b = a.permute(2, 0, 1)[None], b.permute(2, 0, 1)[None]; ma, mb = f(a), f(b)
    va, vb, cv = f(a * a) - ma ** 2, f(b * b) - mb ** 2, f(a * b) - ma * mb
    return (((2 * ma * mb + 1e-4) * (2 * cv + 9e-4)) / ((ma ** 2 + mb ** 2 + 1e-4) * (va + vb + 9e-4)))[0].mean(0)


def fixer_start():
    """Fixer in its own process (and on the second GPU if there is one); proven on one real photo before any training time is spent."""
    import fix_workers
    py, ev = fix_workers.env('fixer', W); ev = {**ev, 'CUDA_VISIBLE_DEVICES': str(NGPU - 1)}; wk = f'{CODE}/fix_workers.py'; el = open(f'{W}/res_fixer.log', 'w')
    subprocess.run([py, wk, 'fixer-setup', f'{W}/fx', f'{CODE}/fixer_shim'], env=ev, stdout=el, stderr=el, check=True)
    P = subprocess.Popen([py, wk, 'fixer', f'{W}/fx', f'{CODE}/fixer_shim'], env=ev, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=el, text=True)

    def wait(tag):
        for line in P.stdout:
            if line.startswith(tag): return
        el.flush(); raise RuntimeError('Fixer stopped: ' + open(f'{W}/res_fixer.log', errors='ignore').read()[-1500:])
    wait('READY'); say('Fixer ready')

    def fix(rgb):
        Image.fromarray(rgb).save(f'{W}/fi.png'); P.stdin.write(f'{W}/fi.png\t{W}/fo.png\n'); P.stdin.flush(); wait('OK'); return np.asarray(Image.open(f'{W}/fo.png').convert('RGB'))
    a = photo(tr[0]); t = time.time(); b = fix(a); d = float(np.abs(a.astype(np.float32) - b).mean()); say(f'Fixer check on a clean photo: {time.time() - t:.1f} s, mean change {d:.1f} of 255'); assert d < 25, 'Fixer returns a broken picture'
    return fix, P


def fixer_rounds(S, name):
    fix, P = FIXER
    S = {k: torch.nn.Parameter(v.clone()) for k, v in S.items()}; k_ = F.get('fix_lr', 0.3); lrs = dict(means=1.6e-4 * par.scene_scale * 0.1, scales=5e-3, quats=1e-3, opacities=5e-2, sh0=2.5e-3, shN=2.5e-3 / 20)
    opt = torch.optim.Adam([dict(params=[S[n]], lr=lrs[n] * k_) for n in S], eps=1e-15)
    up = -np.median(C[:, :3, 1], 0); up /= np.linalg.norm(up); rng = np.random.default_rng(0)

    def turn(deg):
        kx = np.array([[0, -up[2], up[1]], [up[2], 0, -up[0]], [-up[1], up[0], 0]]); a = np.radians(deg)
        return np.cos(a) * np.eye(3) + np.sin(a) * kx + (1 - np.cos(a)) * np.outer(up, up)
    Wf, Hf = 1024, 576; Kf = K0.copy(); Kf[0] *= Wf / W0; Kf[1] *= Hf / H0; G = {}
    for rnd in range(F.get('rounds', 3)):
        fv, t = [], time.time(); grow = (rnd + 1) / F.get('rounds', 3)                        # step farther off the path each round (Difix3D+'s idea)
        for n, i in enumerate(rng.choice(tr, F.get('views', 150), replace=False)):
            c = C[i].copy(); c[:3, 3] += c[:3, 0] * rng.choice([-1, 1]) * rng.uniform(0.1, 0.4) * R0 * grow; c[:3, :3] = turn(rng.choice([-1, 1]) * rng.uniform(10, 50) * grow) @ c[:3, :3]
            with torch.no_grad(): r, al = render(S, c, Kf, Wf, Hf, depth=True)
            z = r[..., 3]
            if float(al.mean()) < 0.9 or float((z < 0.1 * R0).float().mean()) > 0.2: continue                                  # in a wall or looking at nothing
            rgb = (r[..., :3].clamp(0, 1) * 255).byte().cpu().numpy(); fx = fix(rgb); x, y = fx.reshape(-1, 3) / 255., rgb.reshape(-1, 3) / 255.
            A = np.c_[x, np.ones(len(x))]; y2 = np.clip(A @ np.linalg.lstsq(A, y, rcond=None)[0], 0, 1).reshape(Hf, Wf, 3).astype(np.float32)          # Fixer in the render's colours
            m = ndimage.binary_dilation(ndimage.binary_opening(np.abs(y2 - rgb / 255.).max(2) > F.get('thr', 0.08), iterations=2), iterations=8)
            if m.any(): fv.append((c, torch.tensor(y2), torch.tensor(m), float(m.mean())))
            if n < 4: Image.fromarray(np.concatenate([rgb, (y2 * 255).astype(np.uint8), np.repeat(m[..., None] * 255, 3, 2).astype(np.uint8)], 1)).save(f'{OUT}/look_fixer_r{rnd}_{n}.jpg', quality=88)
        say(f'{name} round {rnd}: {len(fv)} views fixed in {(time.time() - t) / 60:.1f} min; changed share', round(float(np.mean([x[3] for x in fv] or [0])), 3))
        for st in range(F.get('fix_steps', 2000)):
            if rng.random() < 0.7 or not fv:
                i = int(rng.choice(tr)); g = G.get(i)
                if g is None: g = G[i] = torch.tensor(photo(i))
                g = g.to(DEV).float() / 255; r = render(S, C[i], K0, W0, H0)[0]; loss = 0.8 * (r - g).abs().mean() + 0.2 * (1 - ssim_map(r.clamp(0, 1), g).mean())
            else:
                c, g, m, _ = fv[rng.integers(len(fv))]; g, m = g.to(DEV), m.to(DEV).float(); r = render(S, c, Kf, Wf, Hf)[0]
                loss = F.get('fix_weight', 0.3) * (((r - g).abs().mean(-1) * m).sum() + 0.2 * ((1 - ssim_map(r.clamp(0, 1), g)) * m).sum()) / m.sum()
            opt.zero_grad(); loss.backward(); opt.step()
        score(f'{name}_round{rnd + 1}', S)
    P.kill()
    return {k: v.detach() for k, v in S.items()}


def attempt(name, f):
    try: return f()
    except Exception as e:
        import traceback; rep['variants'].setdefault(name, {})['error'] = f'{type(e).__name__}: {str(e)[:300]}'; say(name, 'FAILED:', traceback.format_exc()[-1500:]); save(); gc.collect(); torch.cuda.empty_cache()


FIXER = fixer_start() if 'fixer' in F.get('do', ['fixer']) else None
M = {'base': load(train('base'))}; score('base', M['base'])
DO = F.get('do', ['fixer'])                                   # carve / depth are off: papers disagree on depth guides (owner: only what is proven)
if ('carve' in DO or 'depth' in DO) and attempt('depth', lambda: (depth_maps(), True)[1]):
    M['carve'] = attempt('carve', lambda: carve(M['base']))
    if M['carve'] is not None: score('carve', M['carve'])
    M['depth'] = attempt('depth', lambda: load(train('depth', depth=True)))
    if M['depth'] is not None: score('depth', M['depth'])
best = max((n for n in M if M[n] is not None), key=lambda n: rep['variants'][n]['psnr']); say('best before Fixer:', best); torch.cuda.empty_cache()
r = attempt(f'{best}_fixer', lambda: fixer_rounds(M[best], f'{best}_fixer')) if 'fixer' in DO else None
if r is not None: M[f'{best}_fixer'] = r
for n, S in M.items():
    if S is not None: write(S, f'{OUT}/{n}.ply')
with torch.no_grad():                                                                        # photo | base | each variant, the 4 hidden photos base draws worst
    for q, j in enumerate(np.argsort(keep['base'][:, 0])[:4]):
        i = hid[j]; row = [photo(i)] + [(render(S, C[i], K0, W0, H0)[0].clamp(0, 1) * 255).byte().cpu().numpy() for S in M.values() if S is not None]
        Image.fromarray(np.concatenate([cv2.resize(x, (960, round(960 * H0 / W0)), interpolation=cv2.INTER_AREA) for x in row], 1)).save(f'{OUT}/look_hidden_{q}.jpg', quality=90)
rep['look_order'] = ['photo'] + [n for n in M if M[n] is not None]; rep['ok'] = True; save(); say('done in', rep['total_min'], 'min')
