"""Rough camera positions for every frame of a walk from VGGT (Meta, CVPR 2025; weights facebook/VGGT-1B, non-commercial licence),
for a place whose look-alike parts fool feature matching (16 Dec: the venue, an auditorium of identical seat rows).

VGGT reads a group of frames in one pass and returns each frame's camera and depth; it needs no feature matches, so a stretch where
the camera only turns, or frames 1.4 s apart, do not break it. The walk is cut into overlapping groups in walk order (CHUNK frames,
OVERLAP shared with the group before). Each group is joined to the walk so far by the one scale, turn and shift (Umeyama, trimmed
twice) that best lays the shared frames' 3D points onto each other. No "which frames look alike" question is asked anywhere, so
look-alike places cannot pull a stretch elsewhere; the price is drift, which adds up from group to group.

The result is NOT the final camera solve. final/sfm_seq.py (SEQ_PRIOR) uses it only to choose which far-apart-in-time frames are
matched (those it puts close together, looking the same way); COLMAP then solves from real feature matches.

Runs as a Kaggle script (v3/vggt_gh.py) or anywhere with a GPU: frames in $VGGT_FRAMES (*.jpg, walk order by name), output in
$VGGT_OUT: prior.npz (names, C centres, F viewing directions, R camera-to-world, chunk), prior_report.json, prior.png."""
import glob, json, os, subprocess, sys, time
import numpy as np

FR = os.environ.get('VGGT_FRAMES')
if not FR:                                                                                 # Kaggle: wherever the dataset's pictures were put
    import collections; dirs = collections.Counter(os.path.dirname(f) for f in glob.glob('/kaggle/input/**/*.jpg', recursive=True))
    FR = dirs.most_common(1)[0][0] if dirs else 'frames'; print('frames folder:', FR, '| folders with pictures:', len(dirs), '| top of /kaggle/input:', os.listdir('/kaggle/input')[:5], flush=True)
OUT = os.environ.get('VGGT_OUT', '/kaggle/working'); CFG = json.loads(os.environ.get('VGGT') or '{}')
CHUNK, OVER, GRID = int(CFG.get('chunk', 64)), int(CFG.get('overlap', 24)), int(CFG.get('grid', 6)); T0 = time.time()
def say(*a): print(f'[{(time.time() - T0) / 60:5.1f} min]', *a, flush=True)

if not os.path.isdir('vggt'): subprocess.run('git clone -q --depth 1 https://github.com/facebookresearch/vggt && pip -q install einops safetensors huggingface_hub 2>&1 | tail -1', shell=True)
sys.path.insert(0, 'vggt')
import torch
from vggt.models.vggt import VGGT
from vggt.utils.load_fn import load_and_preprocess_images
from vggt.utils.pose_enc import pose_encoding_to_extri_intri
from vggt.utils.geometry import unproject_depth_map_to_point_map

names = sorted(glob.glob(f'{FR}/*.jpg')); N = len(names); assert N >= CHUNK, f'{N} frames in {FR}'
dev = 'cuda'; dtype = torch.bfloat16 if torch.cuda.get_device_capability()[0] >= 8 else torch.float16
say('frames', N, '| GPU', torch.cuda.get_device_name(0), round(torch.cuda.get_device_properties(0).total_memory / 2 ** 30), 'GB | group', CHUNK, 'overlap', OVER)
model = VGGT.from_pretrained('facebook/VGGT-1B').to(dev).eval(); say('model loaded')


def run(idx):
    """One group -> camera-to-world (S,4,4), points (S,h,w,3) and confidence (S,h,w) on a coarse pixel grid, in the group's own frame."""
    im = load_and_preprocess_images([names[i] for i in idx]).to(dev)
    with torch.no_grad(), torch.autocast('cuda', dtype=dtype): p = model(im)
    ex, K = pose_encoding_to_extri_intri(p['pose_enc'].float(), im.shape[-2:]); ex, K = ex[0].cpu().numpy(), K[0].cpu().numpy()
    dep = p['depth'][0].float().cpu().numpy(); conf = p['depth_conf'][0].float().cpu().numpy()
    pts = unproject_depth_map_to_point_map(dep, ex, K)                                   # (S,H,W,3) in the group's frame (first camera = origin)
    c2w = np.tile(np.eye(4), (len(idx), 1, 1)); R = ex[:, :3, :3]; t = ex[:, :3, 3]
    c2w[:, :3, :3] = R.transpose(0, 2, 1); c2w[:, :3, 3] = -np.einsum('nji,nj->ni', R, t)
    del p, im; torch.cuda.empty_cache()
    return c2w, pts[:, ::GRID, ::GRID], conf[:, ::GRID, ::GRID]


def umeyama(X, Y):
    """s, R, t with Y ~ s R X + t (least squares)."""
    mx, my = X.mean(0), Y.mean(0); Xc, Yc = X - mx, Y - my; U, D, Vt = np.linalg.svd(Yc.T @ Xc / len(X))
    S = np.eye(3); S[2, 2] = np.sign(np.linalg.det(U) * np.linalg.det(Vt)) or 1.0
    R = U @ S @ Vt; s = float((D * np.diag(S)).sum() / (Xc ** 2).sum() * len(X)); return s, R, my - s * R @ mx


def join(X, Y):
    """Robust: fit, drop the worst 30 %, fit again (twice). -> s, R, t, median misfit / spread of Y, share kept."""
    keep = np.ones(len(X), bool)
    for _ in range(3):
        s, R, t = umeyama(X[keep], Y[keep]); r = np.linalg.norm(s * X @ R.T + t - Y, axis=1); keep = r <= np.percentile(r, 70)
    return s, R, t, float(np.median(r) / (np.linalg.norm(Y - Y.mean(0), axis=1).mean() + 1e-9)), float(keep.mean())


while True:                                                                                # the group size this card holds
    try: run(list(range(CHUNK))); break
    except torch.cuda.OutOfMemoryError:
        torch.cuda.empty_cache(); CHUNK = int(CHUNK * 0.75); OVER = max(8, int(OVER * 0.75)); say('out of memory: group ->', CHUNK, 'overlap ->', OVER); assert CHUNK >= 16
starts = list(range(0, N - CHUNK, CHUNK - OVER)) + [N - CHUNK]; starts = sorted(set(starts))
G = np.zeros((N, 4, 4)); done = np.zeros(N, bool); chunk_of = np.zeros(N, int); prev = None; rep = []
for k, a in enumerate(starts):
    idx = list(range(a, a + CHUNK)); t1 = time.time(); c2w, pts, conf = run(idx)
    if prev is None: s, R, t, mis, kept = 1.0, np.eye(3), np.zeros(3), 0.0, 1.0
    else:
        sh = [i for i in idx if i in prev['idx']]; assert len(sh) >= 4, f'groups {k - 1} and {k} share {len(sh)} frames'
        A = np.concatenate([pts[idx.index(i)].reshape(-1, 3) for i in sh]); B = np.concatenate([prev['pts'][prev['idx'].index(i)].reshape(-1, 3) for i in sh])
        w = np.concatenate([np.minimum(conf[idx.index(i)], prev['conf'][prev['idx'].index(i)]).reshape(-1) for i in sh])
        ok = w >= np.percentile(w, 40); s, R, t, mis, kept = join(A[ok], B[ok])              # this group's points -> the walk's frame
    g = c2w.copy(); g[:, :3, :3] = R @ c2w[:, :3, :3]; g[:, :3, 3] = s * c2w[:, :3, 3] @ R.T + t
    for j, i in enumerate(idx):
        if not done[i]: G[i] = g[j]; done[i] = True; chunk_of[i] = k
    prev = dict(idx=idx, pts=s * pts @ R.T + t, conf=conf); rep.append(dict(group=k, first=a, scale=round(s, 4), misfit=round(mis, 4), kept=round(kept, 2), sec=round(time.time() - t1, 1)))
    if k % 5 == 0 or mis > 0.08: say(f'group {k + 1}/{len(starts)} from frame {a}: scale {s:.3f}, misfit {mis:.3f} of the scene, {time.time() - t1:.0f} s, GPU peak {torch.cuda.max_memory_allocated() / 2 ** 30:.1f} GB')
assert done.all()
C = G[:, :3, 3]; F = G[:, :3, 2]; d = np.linalg.norm(np.diff(C, axis=0), axis=1); med = float(np.median(d)); ext = C.max(0) - C.min(0)
turn = np.degrees(np.arccos(np.clip((F[1:] * F[:-1]).sum(1), -1, 1)))
R_ = dict(frames=N, groups=len(starts), chunk=CHUNK, overlap=OVER, minutes=round((time.time() - T0) / 60, 1), span=[round(float(x), 3) for x in ext],
          step_median=round(med, 4), step_p90=round(float(np.percentile(d, 90)), 4), step_p99=round(float(np.percentile(d, 99)), 4), step_max=round(float(d.max()), 4),
          jumps_over_8_medians=int((d > 8 * med).sum()), turn_median_deg=round(float(np.median(turn)), 1), turn_p90_deg=round(float(np.percentile(turn, 90)), 1),
          misfit_median=round(float(np.median([r['misfit'] for r in rep[1:]] or [0])), 4), misfit_max=round(float(max([r['misfit'] for r in rep[1:]] or [0])), 4),
          scale_min=min(r['scale'] for r in rep), scale_max=max(r['scale'] for r in rep), groups_report=rep)
os.makedirs(OUT, exist_ok=True); json.dump(R_, open(f'{OUT}/prior_report.json', 'w'), indent=1)
np.savez_compressed(f'{OUT}/prior.npz', names=np.array([os.path.basename(n) for n in names]), C=C, F=F, R=G[:, :3, :3], chunk=chunk_of)
say('PRIOR', json.dumps({k: v for k, v in R_.items() if k != 'groups_report'}))
try:
    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
    P = C - C.mean(0); _, _, Vt = np.linalg.svd(P, full_matrices=False); H = P @ Vt.T; fig, ax = plt.subplots(1, 3, figsize=(21, 7))
    sc = ax[0].scatter(H[:, 0], H[:, 1], c=np.arange(N), s=5, cmap='turbo'); ax[0].plot(H[:, 0], H[:, 1], lw=0.25, c='k', alpha=0.5); ax[0].set_aspect('equal')
    ax[0].set_title('camera positions from above (VGGT groups joined), colour = frame order'); plt.colorbar(sc, ax=ax[0])
    ax[1].plot(d, lw=0.5); ax[1].set_yscale('log'); ax[1].set_title('step to the next frame'); ax[2].plot(H[:, 2], lw=0.5); ax[2].set_title('height')
    fig.tight_layout(); fig.savefig(f'{OUT}/prior.png', dpi=60)
except Exception as e: say('no plot:', str(e)[:120])
