"""Floor and ceiling holes filled with NVIDIA ArtiFixer (owner 15 Dec: "run it on the switch room - i saw the floor and the ceiling
were having holes ... potentially add to pipeline"). Machine side, started by final/rent_ab.sh (code/main.txt); GitHub side
v3/artifix_gh.py. Code of ArtiFixer (nv-tlabs/ArtiFixer, SIGGRAPH 2026): Apache-2.0. Its WEIGHTS are NVIDIA non-commercial
("research or evaluation"): this is an optional layer, labelled AI-filled, never part of a commercial product.
What the holes are: not empty, but smeared junk splats where the phone never pointed. So:
  1 count, per splat, the photos that really see it (in the picture, not behind the surface; floor/ceiling also: not at a useless
    grazing angle). Splats with too few are "unfilmed"; without them the render has true holes and a true opacity map
  2 camera paths that follow the filmed walk and tilt to the floor / the ceiling; render + opacity + 12 real photos -> ArtiFixer
  3 its pixels, colour-matched to the render, are laid on the fitted floor / ceiling plane as small flat splats, ONLY in holes;
    unfilmed junk is removed ONLY in the cells that were filled. Every filmed splat stays byte for byte the same
  4 honest test first: stretches of the video are hidden, a fresh model is trained without them, the same steps run, and the
    result is compared with the real hidden photos
Engines (cfg 'engines'): "repair" = splat-repair by Nicolas Drum (github.com/NicolasDrum/splat-repair, Apache-2.0, sent by the owner
15 Dec) with LaMa (Apache-2.0): a straight picture of the surface, the hole filled in the picture, every pixel one flat splat.
Commercially usable, runs on a free T4. "artifixer" = the NVIDIA model above (needs > 16 GB).
Output: report.json, log.txt, look_*.jpg, filled_<engine>.ply"""
import gc, glob, json, os, subprocess, sys, time
W = '/root/w'; OUT = f'{W}/out'; cfg = json.load(open(f'{W}/cfg.json')); F = cfg['artifix']; T0 = time.time(); EX = f'{W}/gsplat/examples'; CODE = f'{W}/code'; AF = f'{W}/af'
rep = dict(cfg=F, ok=False); DEV = 'cuda'; os.makedirs(AF, exist_ok=True)


def say(*a):
    m = f'[{time.strftime("%H:%M:%S", time.gmtime())}] ' + ' '.join(map(str, a)); print(m, flush=True); open(f'{OUT}/log.txt', 'a').write(m + '\n')


@__import__('atexit').register
def tails():
    for f in glob.glob(f'{W}/res_*.log'): open(f'{OUT}/{os.path.basename(f)[:-4]}_tail.txt', 'w').write(open(f, errors='ignore').read()[-6000:])


def save(): rep['total_min'] = round((time.time() - T0) / 60, 1); json.dump(rep, open(f'{OUT}/report.json', 'w'), indent=1)


NGPU = len(subprocess.run(['nvidia-smi', '-L'], capture_output=True, text=True).stdout.strip().splitlines())
# UV_*: Kaggle's uv settings sent ArtiFixer's packages into the system Python and broke this job's own imports (run 1, 15 Dec)
ENV0 = {k: v for k, v in os.environ.items() if k not in ('PIP_CONSTRAINT', 'PYTHONPATH') and not k.startswith('UV_')}; os.environ['CUDA_VISIBLE_DEVICES'] = '0'

# ArtiFixer's own Python (it needs a newer torch than gsplat's proven one); made while the GPU trains
SETUP = f'''set -e
cd {AF}; python3 -m pip install -q uv; uv venv -q -p 3.12 env
uv pip install --python {AF}/env/bin/python -q torch==2.11.0 torchvision==0.26.0 --index-url https://download.pytorch.org/whl/cu128
uv pip install --python {AF}/env/bin/python -q diffusers==0.39.0 transformers==5.5.0 safetensors==0.8.0 accelerate==1.13.0 huggingface_hub ftfy h5py imageio imageio-ffmpeg \\
   "torchmetrics[image]==1.9.0" einops "numpy==2.2.6" scipy tqdm pillow matplotlib dataclasses-json pyyaml omegaconf regex opencv-python-headless
git clone -q https://github.com/nv-tlabs/ArtiFixer src; git -C src checkout -q 753543c
mkdir -p shim/threedgrut/datasets; touch shim/threedgrut/__init__.py shim/threedgrut/datasets/__init__.py
curl -sfL https://raw.githubusercontent.com/nv-tlabs/3DGRUT-ArtiFixer/6e913637ac3c1430f42619377db5dd0bb996e0a7/threedgrut/datasets/camera_models.py -o shim/threedgrut/datasets/camera_models.py
env/bin/python - <<'P'
from huggingface_hub import hf_hub_download
print(hf_hub_download('nvidia/ArtiFixer', 'artifixer-1.3b.pt', local_dir='{AF}/ckpt'))
P
cd src && PYTHONPATH={AF}/src:{AF}/shim ../env/bin/python -m model_eval.run_inference --help > /dev/null
PYTHONPATH={AF}/src:{AF}/shim ../env/bin/python -c "import model_eval.inference, torch; print('ready', torch.__version__, torch.cuda.get_device_name(0))"
touch {AF}/READY'''
open(f'{AF}/setup.sh', 'w').write(SETUP); ENG = F.get('engines', ['repair']); setup = None if 'artifixer' not in ENG else subprocess.Popen(['bash', f'{AF}/setup.sh'], env=ENV0, stdout=open(f'{W}/res_afsetup.log', 'w'), stderr=subprocess.STDOUT)

import cv2, numpy as np, torch
import torch.nn.functional as Fn
from PIL import Image
from scipy import ndimage
p = f'{EX}/datasets/colmap.py'; s = open(p).read(); a = '    def __len__(self):\n        return len(self.indices)'
if 'NM_HIDE' not in s:
    assert s.count(a) == 1
    s = s.replace(a, '        import os, json\n        if os.environ.get("NM_HIDE"):\n            hide = np.isin(indices, json.load(open(os.environ["NM_HIDE"])))\n'
                     '            self.indices = indices[~hide] if split == "train" else indices[hide]\n\n' + a); open(p, 'w').write(s)
sys.path[:0] = [EX, CODE]
from datasets.colmap import Parser
from gsplat import rasterization
from plyfile import PlyData, PlyElement
from torchmetrics.image.lpip import LearnedPerceptualImagePatchSimilarity

D = f'{W}/data'; par = Parser(D, factor=1, normalize=True, test_every=8); C = par.camtoworlds; N = len(C); K0 = par.Ks_dict[par.camera_ids[0]].copy()
def photo(i):                                                                                  # as gsplat's Dataset gives it to the trainer: lens distortion taken out, cropped
    im = np.asarray(Image.open(par.image_paths[i]).convert('RGB')); c = par.camera_ids[i]
    if len(par.params_dict[c]): im = cv2.remap(im, par.mapx_dict[c], par.mapy_dict[c], cv2.INTER_LINEAR); x, y, w, h = par.roi_undist_dict[c]; im = im[y:y + h, x:x + w]
    return im
H0, W0 = photo(0).shape[:2]; print('lens distortion:', par.params_dict[par.camera_ids[0]], 'photo size used:', W0, H0, flush=True)
Wf, Hf = 1024, 576; Kf = K0.copy(); Kf[0] *= Wf / W0; Kf[1] *= Hf / H0; assert abs(W0 / H0 - Wf / Hf) < 0.03, (W0, H0)
# model world -> room metres (the tour's own frame), checked against the tour's stored cameras
M = np.array(json.load(open(f'{W}/level.json'))['matrix']); R, t = M[:3, :3], M[:3, 3]; s_ = float(1.35 / np.median(C[:, :3, 3] @ R[1] + t[1]))
room = lambda x: (x @ R.T + t) * s_; unroom = lambda x: (x / s_ - t) @ R; ph = json.load(open(f'{W}/photos.json')); pc_ = np.array(ph['cams'])
Cr = np.tile(np.eye(4), (N, 1, 1)); Cr[:, :3, :3] = R @ C[:, :3, :3]; Cr[:, :3, 3] = room(C[:, :3, 3]); err = float(np.abs(Cr[:, :3, 3] - pc_[:, :3]).max()); err_r = float(np.abs(Cr[:, :3, :3].reshape(N, 9) - pc_[:, 3:]).max())
say(f'{N} photos {W0}x{H0}; scale {s_:.4f} m per unit; cameras agree with the tour to {err * 100:.2f} cm, {err_r:.4f}'); assert err < 0.02 and err_r < 0.01, 'the cameras do not match the stored tour'
def c2w_model(c):                                                                              # room metres camera -> model world camera
    m = np.eye(4); m[:3, :3] = R.T @ c[:3, :3]; m[:3, 3] = unroom(c[:3, 3]); return m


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


@torch.no_grad()
def render(S, c2w, K, w, h, depth=False):
    r, a, _ = rasterization(S['means'], Fn.normalize(S['quats'], dim=-1), torch.exp(S['scales']), torch.sigmoid(S['opacities']), torch.cat([S['sh0'], S['shN']], 1),
                            torch.linalg.inv(torch.as_tensor(c2w, dtype=torch.float32, device=DEV))[None], torch.as_tensor(K, dtype=torch.float32, device=DEV)[None],
                            w, h, sh_degree=int(round((S['shN'].shape[1] + 1) ** 0.5)) - 1, render_mode='RGB+ED' if depth else 'RGB')
    return r[0], a[0, ..., 0]


take = lambda S, m: {k: v[m] for k, v in S.items()}
join = lambda *Ss: {k: torch.cat([S[k] for S in Ss]) for k in Ss[0]}
u8 = lambda x: (x[..., :3].clamp(0, 1) * 255).byte().cpu().numpy()
Rt, tt = torch.tensor(R, dtype=torch.float32, device=DEV), torch.tensor(t, dtype=torch.float32, device=DEV); roomt = lambda x: (x @ Rt.T + tt) * s_
BOX = [float(x) for x in json.load(open(f'{W}/plan.json'))['box']]; say('room box (m):', np.round(BOX, 2).tolist())
wd, hd = 640, 360; Kd = K0.copy(); Kd[0] *= wd / W0; Kd[1] *= hd / H0; PX = float(K0[0, 0]) * 1280 / W0; fx, fy, cx_, cy_ = float(Kd[0, 0]), float(Kd[1, 1]), float(Kd[0, 2]), float(Kd[1, 2])


@torch.no_grad()
def depths(S): return torch.stack([render(S, C[i], Kd, wd, hd, depth=True)[0][..., 3] for i in range(N)]).half().cpu()


@torch.no_grad()
def seen(X, Z, cams, planes):
    """How many of the given photos really show each point X (model world); on the floor and the ceiling a look counts only if one photo pixel (1280 wide) covers less than F['grain'] metres."""
    Xr = roomt(X); cnt = torch.zeros(len(X), device=DEV); flat = torch.zeros(len(X), dtype=torch.bool, device=DEV)
    for q in planes.values(): flat |= (Xr[:, 1] - (q[0] * Xr[:, 0] + q[1] * Xr[:, 2] + q[2])).abs() < 0.12
    for i in cams:
        ci, yi = (C[i], float(Cr[i, 1, 3])) if not isinstance(Z, tuple) else (Z[1][i], float(roomt(torch.tensor(Z[1][i][None, :3, 3], dtype=torch.float32, device=DEV))[0, 1]))
        m = torch.tensor(np.linalg.inv(ci), dtype=torch.float32, device=DEV); pc = X @ m[:3, :3].T + m[:3, 3]; d = pc[:, 2]
        u = pc[:, 0] / d * fx + cx_; v = pc[:, 1] / d * fy + cy_; ok = (d > 1e-3) & (u >= 2) & (u < wd - 2) & (v >= 2) & (v < hd - 2)
        z = (Z[0] if isinstance(Z, tuple) else Z)[i].to(DEV).float()[v.clamp(0, hd - 1).nan_to_num().long(), u.clamp(0, wd - 1).nan_to_num().long()]; ok &= d < 1.06 * z + 0.04 / s_
        dm = d * s_; sin = ((Xr[:, 1] - yi).abs() / dm.clamp(min=1e-3)).clamp(max=1); cnt += ok & (~flat | (dm / PX / sin.clamp(min=0.02) < F['grain']))
    return cnt


def fit_planes(S, Z, cams):
    """Floor and ceiling as y = a x + b z + c in room metres, from well-filmed opaque splats."""
    cnt = seen(S['means'], Z, cams, {}); op = torch.sigmoid(S['opacities']); X = roomt(S['means'])[(cnt >= 8) & (op > 0.5)].cpu().numpy(); out = {}
    inb = (X[:, 0] > BOX[0]) & (X[:, 0] < BOX[3]) & (X[:, 2] > BOX[2]) & (X[:, 2] < BOX[5]); X = X[inb]
    w0, w1 = np.percentile(Cr[:, :3, 3], 5, 0) - 0.3, np.percentile(Cr[:, :3, 3], 95, 0) + 0.3; mid = X[(X[:, 0] > w0[0]) & (X[:, 0] < w1[0]) & (X[:, 2] > w0[2]) & (X[:, 2] < w1[2])]
    for n, lo, hi in (('floor', -0.3, 0.3), ('ceiling', max(2.0, BOX[4] - 0.45), BOX[4] + 0.6)):
        hs = np.arange(lo, hi, 0.02); area = [len(np.unique(np.floor(mid[np.abs(mid[:, 1] - h) < 0.04][:, [0, 2]] / 0.1).astype(int), axis=0)) * 0.01 for h in hs]; c0 = float(hs[int(np.argmax(area))]); q = np.array([0, 0, c0]); y = mid[np.abs(mid[:, 1] - c0) < 0.15]
        for tol in (0.08, 0.05, 0.03):
            m = np.abs(y[:, 1] - (q[0] * y[:, 0] + q[1] * y[:, 2] + q[2])) < tol; q = np.linalg.lstsq(np.c_[y[m][:, [0, 2]], np.ones(m.sum())], y[m][:, 1], rcond=None)[0]
        top = sorted(zip(area, hs), reverse=True)[:1] + [(round(a_, 2), round(float(h), 2)) for a_, h in zip(area, hs) if a_ > 0.4 * max(area)][::3]
        out[n] = q.tolist(); say(f'{n}: height {q[2]:.3f} m, tilt {np.degrees(np.hypot(q[0], q[1])):.2f} deg, {int(m.sum())} splats, covers {max(area):.1f} m2 of the walked part; other heights (m2, m): {top[1:8]}')
    return out


CELL = F.get('cell', 0.008); GX, GZ = [int(np.ceil((BOX[3 + i] - BOX[i]) / CELL)) for i in (0, 2)]


def path(idx, pitch, T):
    """A smooth camera path of T frames along the filmed walk idx (room metres), tilting from level to <pitch> degrees."""
    P = ndimage.gaussian_filter1d(Cr[idx, :3, 3], 5, axis=0, mode='nearest'); f = ndimage.gaussian_filter1d(Cr[idx, :3, 2], 5, axis=0, mode='nearest'); yaw = np.unwrap(np.arctan2(f[:, 0], f[:, 2]))
    st = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1) + np.abs(np.diff(yaw)) / np.radians(60) + 1e-6)]; g = np.linspace(0, st[-1], T); out = []
    for j in range(T):
        x = np.array([np.interp(g[j], st, P[:, k]) for k in range(3)]); y = np.interp(g[j], st, yaw); k = min(1, max(0, (j - 8) / (T * 0.2))); a = np.radians(pitch) * k * k * (3 - 2 * k)
        fw = np.array([np.sin(y) * np.cos(a), np.sin(a), np.cos(y) * np.cos(a)]); rt = np.cross(fw, [0, 1, 0]); rt /= np.linalg.norm(rt); c = np.eye(4); c[:3, :3] = np.c_[rt, np.cross(fw, rt), fw]; c[:3, 3] = x; out.append(c)
    return np.array(out)


def anchors(cams, pool, Z, S, n=12):
    """The n filmed photos that together show most of what the path looks at (greedy)."""
    X = []
    for c in cams[::max(1, len(cams) // 20)]:
        r, al = render(S, c2w_model(c), Kd, wd, hd, depth=True); z = r[::24, ::24, 3].cpu().numpy(); ok = al[::24, ::24].cpu().numpy() > 0.9; v, u = np.mgrid[0:hd:24, 0:wd:24]; m = c2w_model(c)
        X.append((np.stack([(u - Kd[0, 2]) / Kd[0, 0] * z, (v - Kd[1, 2]) / Kd[1, 1] * z, z], -1)[ok]) @ m[:3, :3].T + m[:3, 3])
    X = torch.tensor(np.concatenate(X), dtype=torch.float32, device=DEV); pool = list(pool)[::4]; V = torch.stack([seen(X, Z, [i], {}) > 0 for i in pool]).float(); left = torch.ones(len(X), device=DEV); out = []
    for _ in range(n):
        g = (V * left).sum(1)
        for j in out: g[pool.index(j)] = -1
        b = int(g.argmax()); out.append(pool[b]); left *= torch.where(V[b] > 0, 0.35, 1.0)
    return sorted(out)


def artifixer(name, cams, S, anc):
    """Render the path, run ArtiFixer on it, give back its frames in the render's own colours + the opacity maps."""
    d = f'{AF}/s_{name}'; [os.makedirs(f'{d}/{x}', exist_ok=True) for x in ('render', 'opacity', 'img')]; n = len(anc); fr = []; gl = np.diag([1., -1, -1, 1])
    for j, i in enumerate(anc): Image.fromarray(photo(i)).resize((Wf, Hf), Image.LANCZOS).save(f'{d}/img/{j:05d}.png'); fr.append(dict(file_path=f'{j:05d}.png', transform_matrix=(Cr[i] @ gl).tolist()))
    rgb, op = [], []
    for j, c in enumerate(cams):
        r, al = render(S, c2w_model(c), Kf, Wf, Hf); rgb.append(u8(r)); op.append((al.clamp(0, 1) * 255).byte().cpu().numpy()); k = n + j
        Image.fromarray(rgb[-1]).save(f'{d}/render/{k:05d}.png'); Image.fromarray(op[-1]).save(f'{d}/opacity/{k:05d}.png'); fr.append(dict(file_path=f'{k:05d}.png', transform_matrix=(c @ gl).tolist()))
    json.dump(dict(w=Wf, h=Hf, fl_x=float(Kf[0, 0]), fl_y=float(Kf[1, 1]), cx=float(Kf[0, 2]), cy=float(Kf[1, 2]), camera_model='OPENCV', k1=0, k2=0, p1=0, p2=0, frames=fr), open(f'{d}/transforms.json', 'w'))
    json.dump(list(range(n)), open(f'{d}/sel.json', 'w')); json.dump(list(range(n, n + len(cams))), open(f'{d}/tgt.json', 'w'))
    json.dump(dict(test={'room': dict(scene_id='room', transforms_path='transforms.json', image_root='img', render_dir='render', opacity_dir='opacity', selected_indices_path='sel.json', target_indices_path='tgt.json',
                                      prompt_path=f'{W}/caption.h5', camera_scale=0.01, has_gt=False)}), open(f'{d}/split.json', 'w'))
    torch.cuda.empty_cache(); ev = {**ENV0, 'PYTHONPATH': f'{AF}/src:{AF}/shim', 'PYTORCH_ALLOC_CONF': 'expandable_segments:True'}; ev.pop('CUDA_VISIBLE_DEVICES', None)
    base = (f'-m model_eval.run_inference --evalset reconstructed_colmap --checkpoint {AF}/ckpt/artifixer-1.3b.pt --model_id Wan-AI/Wan2.1-T2V-1.3B-Diffusers --save_dir {d}/o --render_name r '
            f'--split_path {d}/split.json --render_trajectory trajectory --neighbor_selection_mode covisibility --camera_pose_alignment mean --save_frame_outputs_only --replace_if_exists')
    tries = [(1, '')] if RAM >= 30 else []
    tries += [(1, ' --recompute_neighbor_kv --max_neighbors_per_encode 1 --vae_tiling')] + ([(2, ' --context_parallel_size 2 --recompute_neighbor_kv --max_neighbors_per_encode 1 --vae_tiling')] if NGPU > 1 else [])
    for g, x in (TRY[0:] and [TRY[0]] or tries):
        t1 = time.time(); run = f'{AF}/env/bin/python' if g == 1 else f'{AF}/env/bin/torchrun --nproc_per_node {g}'
        rc = subprocess.run(f'cd {AF}/src && {run} {base}{x}', shell=True, env={**ev, **({'CUDA_VISIBLE_DEVICES': str(NGPU - 1)} if g == 1 else {})}, stdout=open(f'{W}/res_af_{name}.log', 'a'), stderr=subprocess.STDOUT).returncode
        f = sorted(glob.glob(f'{d}/o/r/*/room/frames/batch_0000/pred/*.png'))
        if rc == 0 and len(f) == len(cams): TRY[:] = [(g, x)]; break
        tail = open(f'{W}/res_af_{name}.log', errors='ignore').read()[-2500:]; say(f'{name}: ArtiFixer with {g} GPU{x} failed (rc {rc}, {len(f)} frames):', tail[-900:]); f = None
    if not f: raise RuntimeError('ArtiFixer did not run')
    y = [np.asarray(Image.open(q).convert('RGB')) for q in f]; A, B = [], []
    for r_, o_, y_ in zip(rgb, op, y): m = ndimage.binary_erosion(o_ > 250, iterations=4)[::6, ::6]; A.append(y_[::6, ::6][m]); B.append(r_[::6, ::6][m])
    A, B = np.concatenate(A) / 255., np.concatenate(B) / 255.; A1 = np.c_[A, np.ones(len(A))]; w = np.ones(len(A), bool)
    for _ in range(3): X = np.linalg.lstsq(A1[w], B[w], rcond=None)[0]; e = np.abs(A1 @ X - B).max(1); w = e < max(0.05, np.percentile(e, 80))      # robust: the junk around holes does not count
    y = [np.clip((np.c_[q.reshape(-1, 3) / 255., np.ones(Wf * Hf)] @ X).reshape(Hf, Wf, 3), 0, 1).astype(np.float32) for q in y]
    info = dict(frames=len(y), min=round((time.time() - t1) / 60, 1), hole_share=round(float(np.mean([(o < 128).mean() for o in op])), 3), drift_before=round(float(np.abs(A - B).mean()) * 255, 1), drift_after=round(float(np.abs(A1 @ X - B).mean()) * 255, 1), anchors=list(map(int, anc)))
    say(f'{name}: ArtiFixer done', json.dumps(info)); rep.setdefault('paths', {})[name] = info; save()
    pick = np.argsort([-(o < 128).mean() for o in op])[:40:13]
    Image.fromarray(np.concatenate([np.concatenate([rgb[j], np.repeat(op[j][..., None], 3, 2), (y[j] * 255).astype(np.uint8)], 1) for j in sorted(pick)])[::2, ::2]).save(f'{OUT}/look_path_{name}.jpg', quality=85)
    return y, op


@torch.no_grad()
def bake(cams, ys, ops, planes, S_clean, S_low, which):
    """ArtiFixer's pixels -> flat splats on the floor / ceiling plane, only where the filmed model has a hole. Returns (new splats, junk to drop, info)."""
    new, drop, info = [], torch.zeros(len(S_low['means']), dtype=torch.bool, device=DEV), {}; Xc, Xl = roomt(S_clean['means']), roomt(S_low['means']); opc = torch.sigmoid(S_clean['opacities'])
    cell = lambda X: (((X[:, 0] - BOX[0]) / CELL).long(), ((X[:, 2] - BOX[2]) / CELL).long())
    for n in which:
        a, b, c = planes[n]; acc = torch.zeros(GX * GZ, 4, device=DEV); best = torch.zeros(GX * GZ, device=DEV); sgn = 1 if n == 'floor' else -1
        v, u = torch.meshgrid(torch.arange(Hf, device=DEV) + 0.5, torch.arange(Wf, device=DEV) + 0.5, indexing='ij'); dc = torch.stack([(u - float(Kf[0, 2])) / float(Kf[0, 0]), (v - float(Kf[1, 2])) / float(Kf[1, 1]), torch.ones_like(u)], -1).float()
        for cm, y, o in zip(cams, ys, ops):
            d = dc @ torch.tensor(cm[:3, :3], dtype=torch.float32, device=DEV).T; x0 = torch.tensor(cm[:3, 3], dtype=torch.float32, device=DEV); den = d[..., 1] - a * d[..., 0] - b * d[..., 2]; k = (a * x0[0] + b * x0[2] + c - x0[1]) / den
            X = x0 + k[..., None] * d; dist = k * d.norm(dim=-1); sin = (x0[1] - X[..., 1]).abs() / dist.clamp(min=1e-3); hole = torch.tensor(ndimage.binary_dilation(o < 140, iterations=3), device=DEV)
            ok = hole & (k > 0) & (dist < 3.5) & (sin > 0.3); gx, gz = ((X[..., 0] - BOX[0]) / CELL).long(), ((X[..., 2] - BOX[2]) / CELL).long(); ok &= (gx >= 0) & (gx < GX) & (gz >= 0) & (gz < GZ)
            i = (gx * GZ + gz)[ok]; q = sin[ok] / dist[ok]; w = q ** 6; acc.index_add_(0, i, torch.cat([torch.tensor(y, device=DEV)[ok] * w[:, None], w[:, None]], 1)); best.scatter_reduce_(0, i, q, 'amax')
        got = (acc[:, 3] > 0).reshape(GX, GZ)
        # not under / inside furniture: cells with well-filmed opaque splats standing over the floor (hanging under the ceiling), and not where the filmed surface already is
        def mark(m, grow):
            gx, gz = cell(Xc[m]); ok = (gx >= 0) & (gx < GX) & (gz >= 0) & (gz < GZ); h = torch.zeros(GX * GZ, device=DEV); h.index_add_(0, (gx * GZ + gz)[ok], torch.ones(int(ok.sum()), device=DEV)); r = max(1, int(grow / CELL)); return Fn.avg_pool2d(h.reshape(1, 1, GX, GZ), 2 * r + 1, 1, r)[0, 0] * (2 * r + 1) ** 2
        hgt = sgn * (Xc[:, 1] - (a * Xc[:, 0] + b * Xc[:, 2] + c)); block = mark((hgt > 0.12) & (hgt < (1.0 if n == 'floor' else 0.35)) & (opc > 0.5), 0.04) >= F.get('block', 25) if n == 'floor' else torch.zeros(GX, GZ, dtype=torch.bool, device=DEV)
        fill = got & ~block; f1 = fill.cpu().numpy(); f1 = ndimage.binary_opening(ndimage.binary_closing(f1, iterations=3), iterations=2); f1 &= got.cpu().numpy(); fill = torch.tensor(f1, device=DEV); m = int(fill.sum())
        info[n] = dict(filled_m2=round(m * CELL ** 2, 2), seen_holes_m2=round(int(got.sum()) * CELL ** 2, 2), blocked_m2=round(int((got & block).sum()) * CELL ** 2, 2))
        if not m: continue
        gx, gz = fill.nonzero().T; x = BOX[0] + (gx + 0.5) * CELL; z = BOX[2] + (gz + 0.5) * CELL; y_ = a * x + b * z + c; col = (acc[:, :3] / acc[:, 3:].clamp(min=1e-12)).reshape(GX, GZ, 3)[fill]
        nr = np.array([-a, 1, -b]); nr /= np.linalg.norm(nr); e1 = np.cross(nr, [0, 0, 1.]); e1 /= np.linalg.norm(e1); B_ = R.T @ np.c_[e1, np.cross(nr, e1), nr]; qw = np.sqrt(max(1e-12, 1 + np.trace(B_))) / 2
        from scipy.spatial.transform import Rotation
        qx, qy, qz, qw = Rotation.from_matrix(B_).as_quat(); sd = np.log(CELL * 0.62 / s_)
        new.append(dict(means=(torch.stack([x, y_, z], 1).float() / s_ - tt) @ Rt, scales=torch.tensor([sd, sd, np.log(CELL * 0.15 / s_)], dtype=torch.float32, device=DEV).expand(m, 3).clone(), quats=torch.tensor([qw, qx, qy, qz], dtype=torch.float32, device=DEV).expand(m, 4).clone(),
                        opacities=torch.full((m,), 3.5, device=DEV), sh0=((col - 0.5) / 0.28209479177387814)[:, None].float(), shN=torch.zeros(m, S_clean['shN'].shape[1], 3, device=DEV)))
        big = torch.tensor(ndimage.binary_dilation(f1, iterations=4), device=DEV); gx, gz = cell(Xl); ok = (gx >= 0) & (gx < GX) & (gz >= 0) & (gz < GZ); hl = sgn * (Xl[:, 1] - (a * Xl[:, 0] + b * Xl[:, 2] + c))
        drop |= ok & big[gx.clamp(0, GX - 1), gz.clamp(0, GZ - 1)] & (hl < (1.2 if n == 'floor' else 0.9)); info[n]['new_splats'] = m
    info['junk_dropped'] = int(drop.sum()); return new, drop, info


def photos_agree(S_old, S_new, h, G, cams, most=12):
    """The real photos judge each fill OUTSIDE the hole: the filmed floor / ceiling, walls and things around it must stay as good as they were
    (inside the hole the few photos are grazing ones that the smear was trained on: reported, not judged)."""
    i, k = np.nonzero(h['cells']); q = np.linspace(0, len(i) - 1, 40).astype(int); a, b, c = PL[h['plane']]; x, z = BOX[0] + (i[q] + .5) * G, BOX[2] + (k[q] + .5) * G; X = unroom(np.stack([x, a * x + b * z + c, z], 1)); hit = []
    for n in cams:
        p_ = (X - C[n, :3, 3]) @ C[n, :3, :3]; f = p_[:, 2] > 0.15; d_ = np.maximum(p_[:, 2], .15); u, v = Kf[0, 0] * p_[:, 0] / d_ + Kf[0, 2], Kf[1, 1] * p_[:, 1] / d_ + Kf[1, 2]
        if (f & (u > -Wf * .2) & (u < Wf * 1.2) & (v > -Hf * .2) & (v < Hf * 1.2)).mean() > 0.3: hit.append(n)
    e0 = e1 = 0.; px = 0; Dg = h['D'].cpu().numpy(); v, u = np.mgrid[0:Hf, 0:Wf]; ray = np.stack([(u - Kf[0, 2]) / Kf[0, 0], (v - Kf[1, 2]) / Kf[1, 1], np.ones_like(u, float)], -1)
    for n in ([hit[j] for j in np.unique(np.linspace(0, len(hit) - 1, min(most, len(hit))).astype(int))] if hit else []):
        g = np.asarray(Image.fromarray(photo(n)).resize((Wf, Hf), Image.LANCZOS)) / 255.; x0, x1 = (u8(render(m, C[n], Kf, Wf, Hf)[0]) / 255. for m in (S_old, S_new)); m = np.abs(x1 - x0).max(-1) > 0.03
        P_ = room((ray * render(S_old, C[n], Kf, Wf, Hf, depth=True)[0][..., 3].cpu().numpy()[..., None]) @ C[n, :3, :3].T + C[n, :3, 3]); gi, gk = np.floor((P_[..., 0] - BOX[0]) / G).astype(int), np.floor((P_[..., 2] - BOX[2]) / G).astype(int)
        ok_ = (gi >= 0) & (gi < Dg.shape[0]) & (gk >= 0) & (gk < Dg.shape[1]); inside = ok_ & (np.abs(P_[..., 1] - (a * P_[..., 0] + b * P_[..., 2] + c)) < 0.1) & (Dg[gi.clip(0, Dg.shape[0] - 1), gk.clip(0, Dg.shape[1] - 1)] < 0.03); m &= ~inside
        if m.sum() < 40: continue
        e0 += ((fit_colour(x0, g) - g) ** 2).mean(-1)[m].sum(); e1 += ((fit_colour(x1, g) - g) ** 2).mean(-1)[m].sum(); px += int(m.sum())
    return bool(px == 0 or e1 / px <= max(e0 / px * 1.1, e0 / px + 5e-4)), dict(photos=len(hit), changed_px=px, error_before=round(float(e0 / max(px, 1)) * 1e3, 2), error_after=round(float(e1 / max(px, 1)) * 1e3, 2))


def repair_setup():
    """splat-repair's Python engine beside ours; same gsplat 1.5.3. LaMa as its own setup_deep.py installs it (--no-deps)."""
    sh = lambda c: subprocess.run(c, shell=True, check=True)
    if not os.path.isdir(f'{W}/sr'): sh(f'git clone -q https://github.com/NicolasDrum/splat-repair {W}/sr && git -C {W}/sr checkout -q cef0d2c7ed9c44402bb59ec22b980117fa4c4162 && python3 -m pip install -q zstandard fire && python3 -m pip install -q --no-deps simple-lama-inpainting==0.1.2')
    if f'{W}/sr/core' not in sys.path: sys.path.append(f'{W}/sr/core')


def holes(S, Z, cams, planes):
    """The unfilmed spots of the floor and the ceiling a visitor can see: 2 cm cells of the plane that fewer than min_seen photos really show, but that the tilted walk views do see."""
    G = 0.02; out = []; info = {}; pc_ = np.concatenate([path(np.arange(N), a, 60) for a in (-65, -45, -25, 25, 45, 65)]); pm = np.array([c2w_model(c) for c in pc_]); pz = torch.stack([render(S, c, Kd, wd, hd, depth=True)[0][..., 3] for c in pm]).half().cpu()
    nx, nz = int((BOX[3] - BOX[0]) / G), int((BOX[5] - BOX[2]) / G); gx, gz = np.mgrid[0:nx, 0:nz]; x, z = BOX[0] + (gx.ravel() + 0.5) * G, BOX[2] + (gz.ravel() + 0.5) * G
    for n, (a, b, c) in planes.items():
        X = torch.tensor(unroom(np.stack([x, a * x + b * z + c, z], 1)), dtype=torch.float32, device=DEV); vis = (seen(X, (pz, pm), range(len(pm)), {}) >= 2).cpu().numpy().reshape(nx, nz); cnt = seen(X, Z, cams, planes).cpu().numpy().reshape(nx, nz)
        h = ndimage.binary_opening((cnt < F['min_seen']) & vis, iterations=2); h = ndimage.binary_fill_holes(ndimage.binary_closing(h, iterations=2)); lab, k = ndimage.label(h); big = [j for j in range(1, k + 1) if (lab == j).sum() * G * G >= F.get('min_hole', 0.015)]
        for j in big: out.append(dict(plane=n, cells=lab == j, m2=round(float((lab == j).sum() * G * G), 3)))
        info[n] = dict(visible_m2=round(float(vis.sum() * G * G), 2), holes=len(big), hole_m2=round(float(sum((lab == j).sum() for j in big) * G * G), 2)); m_ = np.zeros((nz, nx, 3), np.uint8); m_[vis.T] = [90, 90, 90]; m_[np.isin(lab, big).T] = [255, 60, 60]; info[n]['map'] = m_
    return out, info, G


@torch.no_grad()
def repair_fill(S, Z, cams, name):
    """Every hole closed by splat-repair's picture fill, working on the thin slab around its plane only: furniture, fan and trays cannot be touched. Returns the new model and which old splats went."""
    repair_setup(); from splatcore import imfill; from splatcore.io import SplatSet
    H, info, G = holes(S, Z, cams, PL); maps = {n: v.pop('map') for n, v in info.items()}; say(f'{name}: holes a visitor can see', json.dumps(info), [(h['plane'], h['m2']) for h in H]); cnt = seen(S['means'], Z, cams, PL); low = cnt < F['min_seen']
    gone = torch.zeros(len(cnt), dtype=torch.bool, device=DEV); add, done = [], []; nx, nz = int((BOX[3] - BOX[0]) / G), int((BOX[5] - BOX[2]) / G); reach = torch.exp(S['scales']).amax(1) * s_; X = roomt(S['means'])
    parts = lambda: join(take(S, ~gone), *[dict(means=T_(x[0]), sh0=T_(x[1])[:, None], shN=T_(x[2]), opacities=T_(x[3]), scales=T_(x[4]), quats=T_(x[5])) for x in add]); cur = S
    for h in sorted(H, key=lambda q: -q['m2'])[:F.get('max_holes', 40)]:
        a, b, c = PL[h['plane']]; sg = 1 if h['plane'] == 'floor' else -1; t1 = time.time(); was, n_add = gone.clone(), len(add); D_ = torch.tensor(ndimage.distance_transform_edt(~h['cells']) * G, device=DEV, dtype=torch.float32); h['D'] = D_      # metres to the hole, on the plane
        gx, gz = ((X[:, 0] - BOX[0]) / G).long(), ((X[:, 2] - BOX[2]) / G).long(); ins = (gx >= 0) & (gx < nx) & (gz >= 0) & (gz < nz); d = torch.where(ins, D_[gx.clamp(0, nx - 1), gz.clamp(0, nz - 1)], torch.full_like(X[:, 0], 9.)); hh = sg * (X[:, 1] - (a * X[:, 0] + b * X[:, 2] + c))
        slab = hh.abs() < 0.12; sel = slab & ((d < 0.03) | (low & (d < (2 * reach).clamp(max=0.6)))) & ~gone; junk = low & (d < 0.03) & (hh >= 0.12) & (hh < (1.2 if sg > 0 else 0.35)); keep = (slab & ~gone).nonzero()[:, 0]; si = sel[keep].nonzero()[:, 0].cpu().numpy(); say(f'  {h["plane"]} hole {h["m2"]} m2: {len(si)} splats to replace, {int(junk.sum())} loose ones in front')
        g = lambda k, q=None: (S[k][keep] if q is None else S[k][keep][:, q]).cpu().numpy(); sub = SplatSet(xyz=g('means'), f_dc=g('sh0', 0), f_rest=g('shN'), opacity=g('opacities'), scale=g('scales'), rot=Fn.normalize(S['quats'][keep], dim=-1).cpu().numpy())
        if add: sub = sub.concat(SplatSet(*[np.concatenate([x[j] for x in add]) for j in range(6)]))
        try:
            with torch.enable_grad(): res = imfill.fill(sub, si, (R.T @ np.array([0, -float(sg), 0])), imfill.ImFillParams(passes=1))
            A = res.added; rem = np.asarray(res.removed, int); n0 = len(keep); old = rem[rem < n0]; assert A.n > 0 and np.isfinite(A.xyz).all(), res.info
            # only the hole: every filmed splat stays; new splats inside it, plus a 6 cm rim tucked 8 mm behind the filmed surface (closes the seam, hidden where the surface is whole)
            old = old[low[keep].cpu().numpy()[old]]; Q = room(np.asarray(A.xyz)); qi, qk = np.floor((Q[:, 0] - BOX[0]) / G).astype(int).clip(0, nx - 1), np.floor((Q[:, 2] - BOX[2]) / G).astype(int).clip(0, nz - 1); dq = D_.cpu().numpy()[qi, qk]; in_ = dq < 0.06
            Q[:, 1] -= sg * 0.008 * (dq > 0.005); A.xyz = np.asarray(unroom(Q), np.float32); A = A.take(np.nonzero(in_)[0]); assert A.n > 0, 'nothing left inside the hole'
            gone[keep[torch.tensor(old, device=DEV)]] = True; gone |= junk
            add.append([np.asarray(x, np.float32) for x in (A.xyz, A.f_dc, A.f_rest, A.opacity, A.scale, A.rot)]); done.append(dict(plane=h['plane'], m2=h['m2'], new=int(A.n), removed=int(len(old)), sec=round(time.time() - t1, 1), mode=str(res.info.get('mode')), engine={k: v for k, v in res.info.items() if isinstance(v, (int, float, str, bool)) and k not in ('mode', 'added', 'removed')})); done[-1].pop('engine')
            new = parts(); ok, inf = photos_agree(cur, new, h, G, cams); done[-1].update(kept=ok, judge=inf)
            if ok: cur = new; h['ok'] = True
            else: gone = was; del add[n_add:]
        except Exception as e: gone = was; del add[n_add:]; done.append(dict(plane=h['plane'], m2=h['m2'], error=f'{type(e).__name__}: {str(e)[:200]}')); import traceback; say('   not filled:', traceback.format_exc()[-700:])
        say('  ', json.dumps(done[-1]))
    rep.setdefault('repair', {})[name] = dict(holes=info, fills=done, removed=int(gone.sum()), added=int(sum(len(x[0]) for x in add))); save()
    for n, m in maps.items(): Image.fromarray(m).resize((m.shape[1] * 3, m.shape[0] * 3), Image.NEAREST).save(f'{OUT}/look_holes_{name}_{n}.png')
    return cur, H, G


T_ = lambda x: torch.tensor(np.asarray(x), dtype=torch.float32, device=DEV)


def look_at_holes(S0_, S1_, H, G, name, most=6):
    """Before | after, from a visitor's eye (a filmed standing point 0.6 to 2.2 m away), the largest holes."""
    rows = []
    for h in sorted([q for q in H if q.get('ok')], key=lambda q: -q['m2'])[:most]:
        i, k = np.nonzero(h['cells']); x, z = BOX[0] + (i.mean() + .5) * G, BOX[2] + (k.mean() + .5) * G; a, b, c = PL[h['plane']]; tg = np.array([x, a * x + b * z + c, z]); P = Cr[:, :3, 3]; dd = np.linalg.norm(P[:, [0, 2]] - tg[[0, 2]], axis=1); e = P[int(np.argmin(np.abs(dd - 1.1)))].copy(); e[1] = 1.35
        fw = tg - e; fw /= np.linalg.norm(fw); rt = np.cross(fw, [0, 1, 0]); rt /= np.linalg.norm(rt); cm = np.eye(4); cm[:3, :3] = np.c_[rt, np.cross(fw, rt), fw]; cm[:3, 3] = e; rows.append(np.concatenate([u8(render(q, c2w_model(cm), Kf, Wf, Hf)[0]) for q in (S0_, S1_)], 1))
    if rows: Image.fromarray(np.concatenate(rows)).save(f'{OUT}/look_{name}.jpg', quality=88)


def fit_colour(x, y, m=None):                                                                   # exposure-fair: one affine colour map per picture
    a, b = x.reshape(-1, 3), y.reshape(-1, 3); A = np.c_[a, np.ones(len(a))]; return np.clip(A @ np.linalg.lstsq(A[::7], b[::7], rcond=None)[0], 0, 1).reshape(x.shape)


def hidden_test():
    """Hide stretches of the video that alone show some floor / ceiling, train without them, fill, compare with the real photos."""
    B, NB = F['block_frames'], F['blocks']; Xs, own = [], []
    for i in range(0, N, 2):
        z = Z0[i].float().numpy()[::24, ::24]; v, u = np.mgrid[0:hd:24, 0:wd:24]; X = np.stack([(u - Kd[0, 2]) / Kd[0, 0] * z, (v - Kd[1, 2]) / Kd[1, 1] * z, z], -1).reshape(-1, 3) @ C[i, :3, :3].T + C[i, :3, 3]; Xs.append(X); own += [i] * len(X)
    X = torch.tensor(np.concatenate(Xs), dtype=torch.float32, device=DEV); own = np.array(own); Xr = roomt(X); fl = torch.zeros(len(X), dtype=torch.bool, device=DEV)
    for a, b, c in PL.values(): fl |= (Xr[:, 1] - (a * Xr[:, 0] + b * Xr[:, 2] + c)).abs() < 0.06
    X, own = X[fl], own[fl.cpu().numpy()]; tot = seen(X, Z0, range(N), PL); sc = []
    for b in range(0, N - B + 1, B // 3): o = torch.tensor((own >= b) & (own < b + B), device=DEV); left = tot[o] - seen(X[o], Z0, range(max(0, b - 2), min(N, b + B + 2)), PL); sc.append((float((left < F['min_seen']).sum()) / (B / 2 * 405), b))
    pick = []
    for g, b in sorted(sc, reverse=True):
        if len(pick) < NB and all(abs(b - q[1]) >= 2 * B for q in pick): pick.append((round(g, 3), b))
    hid = sorted({i for _, b in pick for i in range(b, b + B)}); hs = set(hid); tr = [i for i in range(N) if i not in hs]; json.dump(hid, open(f'{W}/hide.json', 'w')); say('hidden stretches (share of their view nothing else shows, first photo):', pick)
    res = f'{W}/res_hidden'; st = F['steps']; shim = '' if subprocess.run([sys.executable, '-c', 'import fused_ssim'], capture_output=True).returncode == 0 else f'PYTHONPATH={CODE}/shim:$PYTHONPATH '; t1 = time.time()
    rc = subprocess.run(f'cd {EX} && {shim} NM_HIDE={W}/hide.json python3 simple_trainer.py mcmc --data-dir {D} --data-factor 1 --result-dir {res} --max-steps {st} --eval-steps {st} --save-steps {st} --ply-steps {st} --save-ply --disable-viewer --disable-video '
                        f'--strategy.cap-max {F["cap"]} > {res}.log 2>&1', shell=True).returncode; ply = glob.glob(f'{res}/ply/*.ply')
    if rc or not ply: raise RuntimeError('hidden training: ' + open(f'{res}.log', errors='ignore').read()[-1500:])
    S = load(ply[0]); say(f'model without the hidden photos: {len(S["means"])} splats, {(time.time() - t1) / 60:.1f} min'); Z = depths(S); cnt = seen(S['means'], Z, tr, PL); low = cnt < F['min_seen']; S_c, S_l = take(S, ~low), take(S, low)
    lp = LearnedPerceptualImagePatchSimilarity(net_type='alex', normalize=True).to(DEV); rows = []; new, drop = [], torch.zeros(len(S_l['means']), dtype=torch.bool, device=DEV); vids = {}
    from scipy.spatial.transform import Rotation, Slerp
    alt = {}
    if 'repair' in ENG:
        alt['repair'], H, G = repair_fill(S, Z, tr, 'hidden'); look_at_holes(S, alt['repair'], H, G, 'hidden_holes')
    if 'artifixer' in ENG:
        wait_setup()
        for q, (g, b) in enumerate(sorted(pick, key=lambda x: x[1])):
            ks = np.arange(b, b + B); tq = np.linspace(b, b + B - 1, (B - 1) * F['between'] + 1); rot = Slerp(ks, Rotation.from_matrix(Cr[ks, :3, :3]))(tq).as_matrix(); cs = np.tile(np.eye(4), (len(tq), 1, 1)); cs[:, :3, :3] = rot; cs[:, :3, 3] = np.stack([np.interp(tq, ks, Cr[ks, k, 3]) for k in range(3)], 1)
            y, o = artifixer(f'hidden{q}', cs, S_c, anchors(cs, tr, Z, S_c)); vids[q] = (b, y, o); nw, dr, inf = bake(cs, y, o, PL, S_c, S_l, ('floor', 'ceiling')); new += nw; drop |= dr; rep['paths'][f'hidden{q}']['bake'] = inf; say(f'hidden{q} baked', json.dumps(inf))
        alt['artifixer'] = join(S_c, take(S_l, ~drop), *new)
    T = lambda x: torch.tensor(x, dtype=torch.float32, device=DEV).permute(2, 0, 1)[None]
    for q, (g, b) in enumerate(sorted(pick, key=lambda x: x[1])):
        for j in range(B):
            gt = np.asarray(Image.fromarray(photo(b + j)).resize((Wf, Hf), Image.LANCZOS)) / 255.; hole = render(S_c, C[b + j], Kf, Wf, Hf)[1].cpu().numpy() < 0.5; pics = dict(now=u8(render(S, C[b + j], Kf, Wf, Hf)[0]) / 255., **{n: u8(render(x, C[b + j], Kf, Wf, Hf)[0]) / 255. for n, x in alt.items()})
            ch = np.zeros((Hf, Wf), bool)                                                      # where a fill changed the picture: the fair place to compare
            for n in alt: ch |= np.abs(pics[n] - pics['now']).max(-1) > 0.04
            hole = ndimage.binary_opening(ch, iterations=1); r = dict(i=b + j, hole=float(hole.mean()))
            for n, x in pics.items(): x2 = fit_colour(x, gt); e = ((x2 - gt) ** 2).mean(-1); r[n] = [-10 * np.log10(e.mean() + 1e-10), float(lp(T(x2), T(gt))), -10 * np.log10(e[hole].mean() + 1e-10) if hole.mean() > 0.005 else None]
            rows.append((r, [gt] + list(pics.values()) + [np.repeat(hole[..., None], 3, 2).astype(float)]))
    out = {}
    for n in ['now'] + list(alt):
        v = [r[0][n] for r in rows]; h = [x[2] for x in v if x[2] is not None]; out[n] = dict(psnr=round(float(np.mean([x[0] for x in v])), 2), lpips=round(float(np.mean([x[1] for x in v])), 4), psnr_in_holes=round(float(np.mean(h)), 2) if h else None)
    for n in alt: out[n]['photos_better_than_now'] = dict((k_, int(v_)) for k_, v_ in dict(psnr=sum(r[0][n][0] > r[0]['now'][0] for r in rows), lpips=sum(r[0][n][1] < r[0]['now'][1] for r in rows), in_holes=sum(1 for r in rows if r[0][n][2] is not None and r[0][n][2] > r[0]['now'][2]), of=len(rows), of_holes=len([1 for r in rows if r[0]['now'][2] is not None])).items())
    rep['hidden'] = dict(stretches=pick, photos=len(rows), mean_hole=round(float(np.mean([r[0]['hole'] for r in rows])), 3), scores=out); say('HIDDEN PHOTOS:', json.dumps(rep['hidden'])); save()
    top = sorted(rows, key=lambda r: -r[0]['hole'])[:30:6]; Image.fromarray(np.concatenate([np.concatenate([(p_[::2, ::2] * 255).astype(np.uint8) for p_ in pics], 1) for _, pics in top])).save(f'{OUT}/look_hidden.jpg', quality=86)


def wait_setup():
    if os.path.exists(f'{AF}/READY'): return
    t1 = time.time(); rc = setup.wait(); say(f'ArtiFixer installed (waited {(time.time() - t1) / 60:.1f} min), rc {rc}')
    if rc: raise RuntimeError('ArtiFixer setup: ' + open(f'{W}/res_afsetup.log', errors='ignore').read()[-2500:])


def top_view(S, n):
    """The floor seen from above / the ceiling from below, over the whole room (orthographic-like: a far, narrow camera)."""
    cx, cz = (BOX[0] + BOX[3]) / 2, (BOX[2] + BOX[5]) / 2; up = n == 'ceiling'; h = PL[n][2]; X = roomt(S['means'])[:, 1]; S = take(S, (X > h - 0.25) & (X < h + 0.15)); far = 30.; c = np.eye(4); c[:3, 3] = [cx, h + (-far if up else far), cz]
    c[:3, :3] = np.c_[[1, 0, 0], [0, 0, -1 if up else 1], [0, 1 if up else -1, 0]]; w = 1100; f = w * far / (BOX[3] - BOX[0]); hh = int(w * (BOX[5] - BOX[2]) / (BOX[3] - BOX[0]))
    return u8(render(S, c2w_model(c), np.array([[f, 0, w / 2], [0, f, hh / 2], [0, 0, 1.]]), w, hh)[0])


RAM = torch.cuda.get_device_properties(0).total_memory / 2 ** 30; TRY = []
S0 = load(f'{W}/model.ply'); rep['splats'] = len(S0['means']); say(f'stored model: {len(S0["means"])} splats; GPU {RAM:.0f} GB x {NGPU}')
g = []
for i in range(5, N, N // 12): x = u8(render(S0, C[i], K0, W0, H0)[0]) / 255.; y = photo(i) / 255.; g.append(-10 * np.log10(((fit_colour(x, y) - y) ** 2).mean()))
rep['check_psnr'] = round(float(np.mean(g)), 2); say(f'the stored model against its own photos: {rep["check_psnr"]} dB (cameras and model belong together)'); assert rep['check_psnr'] > 24, 'model and cameras do not match'
Z0 = depths(S0); PL = fit_planes(S0, Z0, range(0, N, 2)); rep['planes'] = PL; cnt = seen(S0['means'], Z0, range(N), PL); low = cnt < F['min_seen']; S_c, S_l = take(S0, ~low), take(S0, low); rep['unfilmed_splats'] = int(low.sum())
say(f'{int(low.sum())} of {len(cnt)} splats were seen by fewer than {F["min_seen"]} photos'); save()
for n in ('floor', 'ceiling'): Image.fromarray(np.concatenate([top_view(S0, n), top_view(S_c, n)])).save(f'{OUT}/look_map_{n}_before.jpg', quality=88)
MODELS = {}
if F.get('fill', True) and 'repair' in ENG:
    try: MODELS['repair'], H, G = repair_fill(S0, Z0, range(N), 'room'); look_at_holes(S0, MODELS['repair'], H, G, 'room_holes', 8)
    except Exception as e: import traceback; say('REPAIR FAILED:', traceback.format_exc()[-2500:]); rep['repair_error'] = str(e)[:800]; save()
if F.get('fill', True) and 'artifixer' in ENG:
    wait_setup(); new, drop = [], torch.zeros(len(S_l['means']), dtype=torch.bool, device=DEV); half = [range(0, N // 2 + 10), range(N // 2 - 10, N)]
    for n, pitch in (('floor', -F['pitch']), ('ceiling', F['pitch'])):
        for q, idx in enumerate(half):
            S_now = join(S_c, *new); cs = path(np.array(idx), pitch, F['frames']); y, o = artifixer(f'{n}{q}', cs, S_now, anchors(cs, range(N), Z0, S_c)); nw, dr, inf = bake(cs, y, o, PL, S_now, S_l, (n,)); new += nw; drop |= dr; rep['paths'][f'{n}{q}']['bake'] = inf; say(f'{n}{q} baked', json.dumps(inf)); save()
    S1 = join(S_c, take(S_l, ~drop), *new); rep['filled'] = dict(splats=len(S1['means']), new=sum(len(x['means']) for x in new), junk_dropped=int(drop.sum())); MODELS['artifixer'] = S1; say('filled model:', json.dumps(rep['filled']))
for name, S1 in MODELS.items():
    write(S1, f'{OUT}/filled_{name}.ply'); g = []
    for i in range(5, N, N // 12): x = u8(render(S1, C[i], K0, W0, H0)[0]) / 255.; y = photo(i) / 255.; g.append(-10 * np.log10(((fit_colour(x, y) - y) ** 2).mean()))
    rep.setdefault('check_psnr_filled', {})[name] = round(float(np.mean(g)), 2); say(f'{name}: the filled model against the filmed photos {np.mean(g):.2f} dB (was {rep["check_psnr"]}: filmed parts must not get worse), {len(S1["means"])} splats'); save()
    for n in ('floor', 'ceiling'): Image.fromarray(np.concatenate([top_view(S0, n), top_view(S1, n)])).save(f'{OUT}/look_map_{n}_{name}.jpg', quality=88)
    for n, pitch in (('floor', -55), ('ceiling', 50)):
        row = []
        for i in np.linspace(N * 0.05, N * 0.95, 6).astype(int): c = path(np.arange(max(0, i - 8), min(N, i + 8)), pitch, 12)[-1]; row.append(np.concatenate([u8(render(S, c2w_model(c), Kf, Wf, Hf)[0])[::2, ::2] for S in (S0, S1)], 1))
        Image.fromarray(np.concatenate([np.concatenate(row[:3]), np.concatenate(row[3:])], 1)).save(f'{OUT}/look_{n}_{name}.jpg', quality=86)
err_ = None
try: hidden_test() if F.get('hidden_test', True) else None      # off: pictures first, the long check later (owner 15 Dec: too slow)
except Exception as e: import traceback; err_ = traceback.format_exc()[-2500:]; rep['hidden_error'] = str(e)[:1500]; say('HIDDEN TEST FAILED:', err_); save(); gc.collect(); torch.cuda.empty_cache()
rep['ok'] = ('hidden' in rep or not F.get('hidden_test', True)) and (len(MODELS) == len(ENG) or not F.get('fill', True)); save(); say('done in', rep['total_min'], 'min; ok', rep['ok'])
