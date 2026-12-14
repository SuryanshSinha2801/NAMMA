"""Run INSIDE the Python 3.10 SfM venv: hloc SuperPoint + LightGlue cameras for a folder of frames, exported to one npz.
Pairs: every frame with its next 10 (walk order) + NetVLAD top-15 (loop closures). One shared PINHOLE camera.
Usage: python sfm_hloc.py <frames_dir> <out_dir> [seq=10] [retrieval=15] [camera model=PINHOLE]  ->  <out_dir>/sfm.npz
(the COLMAP model itself is in <out_dir>/sfm: v3 trains gsplat's simple_trainer on it with SIMPLE_RADIAL, which undistorts)
retrieval=0: walk-order pairs only. In a repetitive corridor retrieval links the two look-alike ends of the corridor and pulls
whole stretches into the wrong place (found by ibr_check: frames 86-108 at ~11 dB, a door rebuilt as a window)."""
import sys, numpy as np, pycolmap
from pathlib import Path
from hloc import extract_features, match_features, reconstruction, pairs_from_retrieval
frames, out = Path(sys.argv[1]), Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
SEQ = int(sys.argv[3]) if len(sys.argv) > 3 else 10; RET = int(sys.argv[4]) if len(sys.argv) > 4 else 15
CAM = sys.argv[5] if len(sys.argv) > 5 else 'PINHOLE'
names = sorted(p.name for p in frames.glob('*.jpg'))
fc, mc, rc = extract_features.confs['aliked-n16'], match_features.confs['aliked+lightglue'], extract_features.confs['netvlad']   # ALIKED (BSD-3): SuperPoint's weights are non-commercial
import os, time
if os.environ.get('SFM_MP', '1') != '0':                     # LightGlue's documented `mp` option (half precision; hloc passes the
    mc = dict(mc, model=dict(mc['model'], mp=True))          # model settings straight to LightGlue). 26 Nov: 4,557 pairs in 7.4 min
T = {'start': time.time()}                                   # full precision on a T4. Each step's minutes go into sfm_report.json
pairs = {(names[i], names[j]) for i in range(len(names)) for j in range(i + 1, min(len(names), i + SEQ + 1))}
NV_URL, NV_FILE = 'https://cvg-data.inf.ethz.ch/hloc/netvlad/Pitts30K_struct.mat', 'VGG16-NetVLAD-Pitts30K.mat'


def netvlad_weights(waits=(0, 20, 60, 120, 240), roots=(os.environ.get('NAMMA_INPUT', '/kaggle/input'),)):
    """NetVLAD's weights (530 MB, MIT) come from ONE university server. 10 Dec: it answered "429 Too Many Requests" and a whole
    run stopped at the camera solve after 112 minutes in Kaggle's queue. So: 1. a copy attached to the job (v3/gh_run.py keeps
    one as a private Kaggle dataset), 2. the download, tried five times over seven minutes. False = neither worked."""
    import glob, os, shutil, time, torch
    dst = Path(torch.hub.get_dir(), 'netvlad', NV_FILE)
    if dst.exists() and dst.stat().st_size > 1e8: return True
    dst.parent.mkdir(parents=True, exist_ok=True)
    for r in roots:
        for f in glob.glob(f'{r}/**/*Pitts30K*.mat', recursive=True):
            if os.path.getsize(f) > 1e8: shutil.copy(f, dst); print('NetVLAD weights: the copy attached to the job', flush=True); return True
    for k, w in enumerate(waits):
        time.sleep(w)
        try:
            torch.hub.download_url_to_file(NV_URL, str(dst) + '.part', progress=False); os.replace(str(dst) + '.part', dst)
            print('NetVLAD weights: downloaded, try', k + 1, flush=True); return True
        except Exception as e: print(f'NetVLAD weights: try {k + 1} failed: {type(e).__name__} {str(e)[:100]}', flush=True)
    return False


def retrieval_pairs(frames, out, num, weights=netvlad_weights, extract=extract_features.main, confs=extract_features.confs, to_pairs=pairs_from_retrieval.main):
    """Look-alike frames for loop closures, with whatever works: NetVLAD (every result so far), else MegaLoc (MIT, in hloc,
    weights on GitHub), else none. A model without loop closures is worse; no model at all is a lost day. -> (pairs, name)."""
    for name in ((['netvlad'] if weights() else []) + ['megaloc']):
        if name not in confs: continue
        try:
            to_pairs(extract(confs[name], frames, out), out / 'pairs_ret.txt', num_matched=num)
            got = {tuple(sorted(l.split())) for l in open(out / 'pairs_ret.txt') if len(set(l.split())) == 2}
            print('look-alike frames by', name, flush=True); return got, name
        except Exception as e: print(f'look-alike frames by {name} failed: {type(e).__name__} {str(e)[:160]}', flush=True)
    print('NO look-alike frames: walk-order pairs only, so no loop closures', flush=True); return set(), None


RET_BY = None
if RET:
    more, RET_BY = retrieval_pairs(frames, out, RET); pairs |= more
(out / 'pairs.txt').write_text('\n'.join(f'{a} {b}' for a, b in sorted(pairs)))
print('pairs', len(pairs), flush=True); T['pairs'] = time.time()
feats = extract_features.main(fc, frames, out); T['features'] = time.time()
matches = match_features.main(mc, out / 'pairs.txt', fc['output'], out); T['matching'] = time.time()
rec = reconstruction.main(out / 'sfm', frames, out / 'pairs.txt', feats, matches,
                          camera_mode=pycolmap.CameraMode.SINGLE, image_options=dict(camera_model=CAM))
T['mapping'] = time.time()
print('registered', len(rec.images), 'of', len(names), 'images,', len(rec.points3D), 'points', flush=True)
import json
ks = list(T); steps = {k: round((T[k] - T[ks[i - 1]]) / 60, 2) for i, k in enumerate(ks) if i}
rep = dict(frames=len(names), registered=len(rec.images), points=len(rec.points3D), look_alike_by=RET_BY, minutes=steps, pairs=len(pairs),
           matcher_mp=bool(mc['model'].get('mp')),
           models=len([m for m in (out / 'sfm' / 'models').glob('*') if m.is_dir()]))   # > 1: the video fell apart into pieces
try:
    cam = next(iter(rec.cameras.values())); rep.update(mean_reproj_px=round(rec.compute_mean_reprojection_error(), 3),
                                                     camera=str(cam.model), camera_params=[round(float(x), 4) for x in cam.params])
except Exception as e: rep['report_error'] = str(e)[:100]
npts = lambda im: im.num_points3D() if callable(im.num_points3D) else im.num_points3D
try: rep['frames_without_points'] = int(sum(npts(im) == 0 for im in rec.images.values()))   # simple_trainer's depth loss needs >= 1
except Exception: pass
json.dump(rep, open(out / 'sfm_report.json', 'w'), indent=1); print('SFM', json.dumps(rep), flush=True)
N, K, W2C, WH, OBS = [], [], [], [], []
for im in rec.images.values():
    cam = rec.cameras[im.camera_id]; cfw = im.cam_from_world
    cfw = cfw() if callable(cfw) else cfw                       # property in older pycolmap, method in newer
    M = np.eye(4); M[:3] = cfw.matrix()
    uvz = []
    for p in im.points2D:
        if p.has_point3D():
            xc = M[:3, :3] @ rec.points3D[p.point3D_id].xyz + M[:3, 3]
            if xc[2] > 0: uvz.append((p.xy[0], p.xy[1], xc[2]))
    N.append(im.name); K.append(cam.calibration_matrix()); W2C.append(M); WH.append((cam.width, cam.height)); OBS.append(np.array(uvz, np.float32))
pts = np.array([p.xyz for p in rec.points3D.values()], np.float32); rgb = np.array([p.color for p in rec.points3D.values()], np.uint8)
np.savez(out / 'sfm.npz', names=np.array(N), K=np.array(K), w2c=np.array(W2C), wh=np.array(WH), obs=np.array(OBS, dtype=object), pts=pts, rgb=rgb)
