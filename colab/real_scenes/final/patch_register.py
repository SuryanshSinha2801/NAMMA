"""Run INSIDE the Python 3.10 SfM venv (hloc). Places a short re-filmed clip of one spot inside an EXISTING camera model,
without changing a single old camera (12 Dec, owner: "if a spot is bad, re-film just that spot"; method after CL-Splats,
ICCV 2025, github.com/jan-ackermann/cl-splats, which adds new frames to the old COLMAP model before a local update).

  1. ALIKED features + NetVLAD (or MegaLoc) descriptors for the new frames, the same models the old solve used
  2. pairs: each new frame with its 15 look-alike old frames (retrieval) and its next 6 new frames (walk order)
  3. LightGlue matches for those pairs
  4. each new frame localised against the old model's 3D points (hloc's QueryLocalizer: PnP + RANSAC + refinement), with the
     old model's own camera: the old model, its cameras and so the trained splats' world are never touched
  5. new 3D points: matches between localised new frames triangulated with their fixed poses (OpenCV), kept when the angle is
     over 1.5 deg and both reprojections are under 2 px. They seed splats where the old model has none (a hole).

Usage: python patch_register.py <old sparse/0> <old images dir> <new frames dir> <old sfm_work or ''> <out dir>
Out:   <out>/patch_cams.json (per new frame: cam_from_world 4x4 in the old COLMAP world, inliers), <out>/seeds.npz (xyz, rgb),
       <out>/register_report.json"""
import json, os, shutil, sys, time
from pathlib import Path
import numpy as np, pycolmap, cv2
from hloc import extract_features, match_features, pairs_from_retrieval
from hloc.localize_sfm import QueryLocalizer, pose_from_cluster
from hloc.utils.io import get_keypoints, get_matches

OLD, OLD_IM, NEW_IM, WORK0, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4], Path(sys.argv[5])
OUT.mkdir(parents=True, exist_ok=True); T0 = time.time(); RET, SEQ, MIN_INL = 15, 6, 40
say = lambda *a: print(f'[register {time.time() - T0:5.0f}s]', *a, flush=True)

ref = pycolmap.Reconstruction(str(OLD)); cams = list(ref.cameras.values())
assert len(cams) == 1, f'the old model has {len(cams)} cameras; this tool expects the one shared camera our solve makes'
cam = cams[0]; old_names = sorted(im.name for im in ref.images.values())
new_names = sorted(p.name for p in NEW_IM.glob('*.jpg')); assert new_names, f'no .jpg frames in {NEW_IM}'
assert not set(new_names) & set(old_names), 'new frame names must differ from the old ones (patch_job prefixes them with p_)'
w0, h0 = cv2.imread(str(NEW_IM / new_names[0])).shape[1::-1]
assert (w0, h0) == (cam.width, cam.height), (f'new frames are {w0}x{h0}, the old camera {cam.width}x{cam.height}: film the spot with the '
                                             'same phone, held the same way (landscape/portrait), at the same video size')
say(f'{len(new_names)} new frames, old model: {len(old_names)} frames, {len(ref.points3D)} points, camera {cam.model.name} {cam.width}x{cam.height}')

# one folder holding both (hloc reads frames by name)
ALL = OUT / 'all'; ALL.mkdir(exist_ok=True)
for d, names in ((OLD_IM, old_names), (NEW_IM, new_names)):
    for n in names:
        if not (ALL / n).exists(): os.symlink(os.path.abspath(d / n), ALL / n)

fc, mc = extract_features.confs['aliked-n16'], match_features.confs['aliked+lightglue']
feats = OUT / 'feats.h5'; old_feats = next(iter(sorted(Path(WORK0).glob(f"{fc['output']}.h5"))), None) if WORK0 else None
if old_feats: shutil.copy(old_feats, feats); say('old features reused from', old_feats.name)     # hloc skips names already in the file
else: say('WARNING: no old features (sfm_work): re-extracted; their keypoint order may not match the old model')
if old_feats:                                                                       # the old model's points2D index these keypoints
    for im in list(ref.images.values())[:5]:
        assert len(get_keypoints(feats, im.name)) == len(im.points2D), f'old features of {im.name} do not match the old model (sfm_work is not this model\'s)'
extract_features.main(fc, ALL, feature_path=feats, image_list=(new_names if old_feats else old_names + new_names))

# look-alike old frames for each new frame: NetVLAD (the old solve's), else MegaLoc
gname = None
for g in ('netvlad', 'megaloc'):
    if g not in extract_features.confs: continue
    try:
        gc = extract_features.confs[g]; gf = OUT / f"{gc['output']}.h5"; og = next(iter(sorted(Path(WORK0).glob(f"{gc['output']}.h5"))), None) if WORK0 else None
        if g == 'netvlad':                                                                   # the private copy attached to the job (sfm_hloc.py)
            import glob as _g, torch
            dst = Path(torch.hub.get_dir(), 'netvlad', 'VGG16-NetVLAD-Pitts30K.mat')
            if not dst.exists():
                hit = [f for f in _g.glob(os.environ.get('NAMMA_INPUT', '/kaggle/input') + '/**/*Pitts30K*.mat', recursive=True) if os.path.getsize(f) > 1e8]
                if hit: dst.parent.mkdir(parents=True, exist_ok=True); shutil.copy(hit[0], dst)
        if og: shutil.copy(og, gf)
        extract_features.main(gc, ALL, feature_path=gf, image_list=(new_names if og else old_names + new_names))
        pairs_from_retrieval.main(gf, OUT / 'pairs_ret.txt', num_matched=RET, query_list=new_names, db_list=old_names)
        gname = g; break
    except Exception as e: say(f'look-alike frames by {g} failed: {type(e).__name__} {str(e)[:160]}')
assert gname, 'no retrieval model worked: cannot find which old frames the clip shows'
ret_pairs = [tuple(l.split()) for l in open(OUT / 'pairs_ret.txt') if len(l.split()) == 2]
seq_pairs = [(new_names[i], new_names[j]) for i in range(len(new_names)) for j in range(i + 1, min(len(new_names), i + SEQ + 1))]
(OUT / 'pairs.txt').write_text('\n'.join(f'{a} {b}' for a, b in ret_pairs + seq_pairs))
matches = OUT / 'matches.h5'
match_features.main(mc, OUT / 'pairs.txt', features=feats, matches=matches)
say(f'pairs: {len(ret_pairs)} new-old by {gname}, {len(seq_pairs)} new-new')

# localise every new frame against the old 3D points (old cameras fixed by construction)
by_q = {}
for a, b in ret_pairs: by_q.setdefault(a, []).append(b)
name_to_id = {im.name: i for i, im in ref.images.items()}
loc = QueryLocalizer(ref, {'estimation': {'ransac': {'max_error': 12}}})
poses, inl = {}, {}
for q in new_names:
    ids = [name_to_id[n] for n in by_q.get(q, []) if n in name_to_id]
    if not ids: continue
    try: r, _ = pose_from_cluster(loc, q, cam, ids, feats, matches)
    except Exception as e: say('localisation error', q, type(e).__name__, str(e)[:120]); r = None
    if r is None: continue
    inl[q] = int(r['num_inliers'])
    if inl[q] >= MIN_INL:
        M = np.eye(4); M[:3] = np.asarray(r['cam_from_world'].matrix()); poses[q] = M
say(f'localised {len(poses)} of {len(new_names)} new frames (>= {MIN_INL} inliers); inliers median',
    int(np.median(list(inl.values()))) if inl else 0)
assert len(poses) >= 5, 'fewer than 5 new frames could be placed in the old model: the clip does not overlap the old walk enough'

# new points: triangulate new-new matches with the fixed poses
K = cam.calibration_matrix(); params = np.asarray(cam.params, float)
k1 = float(params[3]) if cam.model.name == 'SIMPLE_RADIAL' else 0.0
def undist(xy):                                                                                # SIMPLE_RADIAL pixels -> pinhole pixels
    if not k1: return xy
    p = cv2.undistortPoints(xy.reshape(-1, 1, 2).astype(np.float64), K, np.array([k1, 0, 0, 0], float), P=K); return p.reshape(-1, 2)
xyz, rgb = [], []
for a, b in seq_pairs:
    if a not in poses or b not in poses: continue
    try: m, _ = get_matches(matches, a, b)
    except Exception: continue
    if len(m) < 8: continue
    ka = get_keypoints(feats, a)[m[:, 0]].astype(np.float64) + 0.5; kb = get_keypoints(feats, b)[m[:, 1]].astype(np.float64) + 0.5   # COLMAP pixel centres (hloc stores float16)
    ua, ub = undist(ka), undist(kb); Pa, Pb = K @ poses[a][:3], K @ poses[b][:3]
    X = cv2.triangulatePoints(Pa, Pb, ua.T, ub.T); X = (X[:3] / X[3:]).T
    ok = np.ones(len(X), bool)
    for P, u, M in ((Pa, ua, poses[a]), (Pb, ub, poses[b])):
        xc = (M[:3, :3] @ X.T + M[:3, 3:4]).T; ok &= xc[:, 2] > 0.05
        pr = (P @ np.c_[X, np.ones(len(X))].T).T; ok &= np.linalg.norm(pr[:, :2] / pr[:, 2:3] - u, axis=1) < 2.0
    ca, cb = -poses[a][:3, :3].T @ poses[a][:3, 3], -poses[b][:3, :3].T @ poses[b][:3, 3]
    ra, rb = X - ca, X - cb
    ang = np.degrees(np.arccos(np.clip((ra * rb).sum(1) / (np.linalg.norm(ra, axis=1) * np.linalg.norm(rb, axis=1) + 1e-9), -1, 1)))
    ok &= ang > 1.5
    if not ok.any(): continue
    im = cv2.imread(str(NEW_IM / a))[..., ::-1]; px = np.clip(ka[ok].astype(int), 0, [im.shape[1] - 1, im.shape[0] - 1])
    xyz.append(X[ok]); rgb.append(im[px[:, 1], px[:, 0]])
xyz = np.concatenate(xyz) if xyz else np.zeros((0, 3)); rgb = np.concatenate(rgb) if rgb else np.zeros((0, 3), np.uint8)
n_raw = len(xyz)                                                                    # the same point comes back from up to 6 pairs:
if n_raw:                                                                           # one per small voxel, at most 100k (seeds, not the model)
    ext = np.percentile(xyz, 98, 0) - np.percentile(xyz, 2, 0); v = max(float(ext.max()) / 400, 1e-6)
    _, first = np.unique(np.floor(xyz / v).astype(np.int64), axis=0, return_index=True); xyz, rgb = xyz[first], rgb[first]
    if len(xyz) > 100_000: pick = np.random.default_rng(0).choice(len(xyz), 100_000, replace=False); xyz, rgb = xyz[pick], rgb[pick]
np.savez(OUT / 'seeds.npz', xyz=xyz.astype(np.float32), rgb=rgb.astype(np.uint8))
json.dump(dict(camera=dict(model=cam.model.name, width=cam.width, height=cam.height, params=[float(x) for x in cam.params]),
               frames={q: dict(cam_from_world=poses[q].tolist(), inliers=inl[q]) for q in sorted(poses)}),
          open(OUT / 'patch_cams.json', 'w'))
rep = dict(new_frames=len(new_names), localised=len(poses), inliers_median=int(np.median([inl[q] for q in poses])),
           failed=sorted(set(new_names) - set(poses)), seeds=int(len(xyz)), seeds_raw=int(n_raw), retrieval=gname, minutes=round((time.time() - T0) / 60, 1))
json.dump(rep, open(OUT / 'register_report.json', 'w'), indent=1); say('REGISTER', json.dumps({k: v for k, v in rep.items() if k != 'failed'}))
