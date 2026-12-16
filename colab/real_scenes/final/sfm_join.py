"""Lay the camera solve of a second video onto the first video's, so both can be refined and trained as ONE model (16 Dec, the venue:
two videos of the same hall, each solved on its own from its own DPVO path, so each has its own origin, direction and scale).

How: some frames of solve B are located in solve A the standard way (matches to A's frames -> A's 3D points -> pose from 2D-3D
pairs, RANSAC). In a hall of identical seats a single frame can be located one row off, so no single frame decides: every pair
of located frames proposes one similarity (rotation from one frame, scale and shift from the two centres) and the proposal most
located frames agree with wins. It is then fitted to all frames that agree. The best DIFFERENT proposal is reported beside it.

Usage: python sfm_join.py <frames_dir> <out_dir> <A> <B>
  A: COLMAP model folder of the first video's solve (its 3D points are used).  B: COLMAP model folder, or npz (names, R, C).
Env: JOIN_QUERIES (60 frames of B to locate), JOIN_A_EVERY (every 5th frame of A is matched against), JOIN_TOP (6 best A frames
per query), JOIN_MIN_INL (30 2D-3D pairs), JOIN_THR (3 steps of A), JOIN_A_LIST / JOIN_B_LIST (text files: only these frame names).
Output: <out_dir>/prior_join.npz (names, R camera-to-world, C, group 0/1: what sfm_prior.py takes), join_report.json."""
import json, os, sys, time
from pathlib import Path
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import thin_model

frames, out, A_, B_ = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]; out.mkdir(parents=True, exist_ok=True); T0 = time.time()
MQ = int(os.environ.get('JOIN_QUERIES', '60')); EVERY = int(os.environ.get('JOIN_A_EVERY', '5')); TOP = int(os.environ.get('JOIN_TOP', '6'))
MIN_INL = int(os.environ.get('JOIN_MIN_INL', '30')); THR = float(os.environ.get('JOIN_THR', '3'))


def qrot(q):
    w, x, y, z = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def load(path, keep, points):
    """-> names (sorted), R (camera-to-world), C, {name: (xy of observed points, their xyz)}, camera (w, h, params) or None"""
    keep = set(open(keep).read().split()) if keep else None
    if os.path.isdir(path):
        cams, ims, pts = thin_model.read_model(path); rows = []; obs = {}
        for im in ims.values():
            if keep is not None and im['name'] not in keep: continue
            Rw = qrot(im['qt'][:4]); t = np.asarray(im['qt'][4:7], float); rows.append((im['name'], Rw.T, -Rw.T @ t))
            if points:
                p2 = im['p2']; sel = np.array([p >= 0 and p in pts for p in p2['p']], bool) if len(p2) else np.zeros(0, bool)
                obs[im['name']] = (np.stack([p2['x'][sel], p2['y'][sel]], 1), np.array([pts[p]['xyz'] for p in p2['p'][sel]], float).reshape(-1, 3))
        cam = next(iter(cams.values())); rows.sort(key=lambda r: r[0])
        return [r[0] for r in rows], np.array([r[1] for r in rows]), np.array([r[2] for r in rows]), obs, (int(cam[1]), int(cam[2]), tuple(float(x) for x in cam[3]))
    z = np.load(path, allow_pickle=True); o = np.argsort([str(n) for n in z['names']]); names = [str(z['names'][i]) for i in o]
    ok = [i for i, n in enumerate(names) if keep is None or n in keep]
    return [names[i] for i in ok], np.asarray(z['R'], float)[o][ok], np.asarray(z['C'], float)[o][ok], {}, None


nA, RA, CA, OBS, cam = load(A_, os.environ.get('JOIN_A_LIST'), True); nB, RB, CB, _, _ = load(B_, os.environ.get('JOIN_B_LIST'), False)
assert cam is not None and len(cam[2]) == 4, 'A must be a COLMAP model with one SIMPLE_RADIAL camera'; W_, H_, (f_, cx_, cy_, k_) = cam
assert not set(nA) & set(nB), 'the two solves share frames'; assert len(nA) >= 10 and len(nB) >= 10, f'too few frames: {len(nA)}, {len(nB)}'
stepA = float(np.median(np.linalg.norm(np.diff(CA, axis=0), axis=1))) or 1e-9; stepB = float(np.median(np.linalg.norm(np.diff(CB, axis=0), axis=1))) or 1e-9
subA = nA[::EVERY]; qs = [nB[int(i)] for i in sorted(set(np.linspace(0, len(nB) - 1, min(MQ, len(nB))).round().astype(int)))]
print(f'solve A: {len(nA)} frames, step {stepA:.4f} | solve B: {len(nB)} frames, step {stepB:.4f} | {len(qs)} frames of B against {len(subA)} of A = {len(qs) * len(subA)} pairs', flush=True)

# 1. features and matches: each query frame of B with each frame of the A subset
from hloc import extract_features, match_features
from hloc.utils.io import get_keypoints, get_matches
fc, mc = extract_features.confs['aliked-n16'], match_features.confs['aliked+lightglue']
if os.environ.get('SFM_MP', '1') != '0': mc = dict(mc, model=dict(mc['model'], mp=True))
feats, matches, pfile = out / 'feats.h5', out / 'matches.h5', out / 'pairs.txt'
pfile.write_text('\n'.join(f'{q} {a}' for q in qs for a in subA))
extract_features.main(fc, frames, image_list=sorted(set(qs) | set(subA)), feature_path=feats); t_f = time.time()
match_features.main(mc, pfile, feats, matches=matches); t_m = time.time()


# 2. each query located in A: its keypoints -> A's 3D points through the matches of its best A frames, then pose from 2D-3D pairs
def undist(xy):
    x = (xy - [cx_, cy_]) / f_; u = x.copy()
    for _ in range(8): u = x / (1 + k_ * (u ** 2).sum(1, keepdims=True))
    return u


def pnp(p2, p3):
    """-> (camera-to-world rotation, centre, inliers) or None. pycolmap's estimator; OpenCV's if that call is not there."""
    try:
        import pycolmap
        c = pycolmap.Camera(model='SIMPLE_RADIAL', width=W_, height=H_, params=[f_, cx_, cy_, k_])
        try: a = pycolmap.estimate_and_refine_absolute_pose(p2, p3, c, dict(ransac=dict(max_error=8.0)), {})
        except Exception: a = pycolmap.estimate_and_refine_absolute_pose(p2, p3, c)
        if a is None: return None
        cfw = a['cam_from_world']; M = np.asarray(cfw.matrix())[:3]; n = int(a.get('num_inliers') or np.sum(a.get('inlier_mask', a.get('inliers', []))))
        return M[:, :3].T, -M[:, :3].T @ M[:, 3], n
    except Exception as e:
        if not pnp.said: print('pycolmap absolute pose not usable (', str(e)[:120], '): OpenCV', flush=True); pnp.said = True
        import cv2
        ok, rv, tv, inl = cv2.solvePnPRansac(p3.astype(np.float64), undist(p2).astype(np.float64), np.eye(3), None, reprojectionError=8.0 / f_, iterationsCount=2000, confidence=0.999)
        if not ok or inl is None: return None
        Rw = cv2.Rodrigues(rv)[0]; return Rw.T, -Rw.T @ tv[:, 0], len(inl)


pnp.said = False
from scipy.spatial import cKDTree
trees = {}; kp = {}; loc = []
for q in qs:
    cnt = []
    for a in subA:
        try: m = get_matches(matches, q, a)[0]
        except Exception: m = np.zeros((0, 2), int)
        cnt.append(len(m))
    best = [subA[i] for i in np.argsort(cnt)[::-1][:TOP] if cnt[i] >= 20]; p2 = []; p3 = []
    if q not in kp: kp[q] = get_keypoints(feats, q) + 0.5                 # COLMAP's pixel origin (hloc adds the same 0.5 when it fills a database)
    for a in best:
        xy, xyz = OBS.get(a, (np.zeros((0, 2)), np.zeros((0, 3))))
        if len(xy) < 10: continue
        if a not in trees: trees[a] = cKDTree(xy); kp[a] = get_keypoints(feats, a) + 0.5
        m = get_matches(matches, q, a)[0]; d, j = trees[a].query(kp[a][m[:, 1]]); ok = d < 2.0
        p2.append(kp[q][m[ok, 0]]); p3.append(xyz[j[ok]])
    n23 = int(sum(len(x) for x in p2)); r = pnp(np.concatenate(p2), np.concatenate(p3)) if n23 >= MIN_INL else None
    if r is not None and r[2] >= MIN_INL and np.all(np.isfinite(r[1])): loc.append((q, r[0], r[1], r[2]))
print(f'located in A: {len(loc)} of {len(qs)} query frames (2D-3D inliers: median {int(np.median([l[3] for l in loc])) if loc else 0})', flush=True)
assert len(loc) >= 4, f'only {len(loc)} frames of B could be located in A: the two solves cannot be joined from this'

# 3. the similarity most located frames agree with
iB = {n: i for i, n in enumerate(nB)}; qi = [iB[l[0]] for l in loc]; cb = CB[qi]; rb = RB[qi]; ca = np.array([l[2] for l in loc]); ra = np.array([l[1] for l in loc]); thr = THR * stepA
ang = lambda Ra_, Rb_: np.degrees(np.arccos(np.clip((np.einsum('nij,nij->n', Ra_, Rb_) - 1) / 2, -1, 1)))


def agree(s, Rs, t): return (np.linalg.norm(s * cb @ Rs.T + t - ca, axis=1) < thr) & (ang(ra, np.einsum('ij,njk->nik', Rs, rb)) < 15)


hyp = []; L = len(loc)
for i in range(L):
    Rs = ra[i] @ rb[i].T
    for j in range(L):
        db = np.linalg.norm(cb[i] - cb[j])
        if i == j or db < 10 * stepB: continue
        s = float(np.linalg.norm(ca[i] - ca[j]) / db); t = ca[i] - s * Rs @ cb[i]; m = agree(s, Rs, t); hyp.append((int(m.sum()), s, Rs, t, m))
assert hyp, 'the located frames lie too close together to fix a scale'
hyp.sort(key=lambda h: -h[0]); n0, s, Rs, t, m = hyp[0]
for _ in range(3):                                                         # fitted to every frame that agrees
    if m.sum() < 3: break
    U, _, Vt = np.linalg.svd(np.einsum('nij,nkj->ik', ra[m], rb[m])); Sg = np.eye(3); Sg[2, 2] = np.sign(np.linalg.det(U) * np.linalg.det(Vt)) or 1.0; Rs = U @ Sg @ Vt
    X = cb[m] @ Rs.T; mx, ma = X.mean(0), ca[m].mean(0); s = float(((X - mx) * (ca[m] - ma)).sum() / max(((X - mx) ** 2).sum(), 1e-12)); t = ma - s * mx; m = agree(s, Rs, t)
res = np.linalg.norm(s * cb @ Rs.T + t - ca, axis=1) / stepA; cen = s * CB.mean(0) @ Rs.T + t
other = next((h for h in hyp if np.linalg.norm(h[1] * CB.mean(0) @ h[2].T + h[3] - cen) > 2 * thr or ang(h[2][None], Rs[None])[0] > 15 or abs(np.log(h[1] / s)) > 0.2), None)
CBn = s * CB @ Rs.T + t; RBn = np.einsum('ij,njk->nik', Rs, RB); lo, hi = CA.min(0), CA.max(0); pad = 0.2 * (hi - lo) + 2 * stepA
inside = float(np.mean(np.all((CBn > lo - pad) & (CBn < hi + pad), axis=1)))
rep = dict(frames_a=len(nA), frames_b=len(nB), queries=len(qs), a_frames_matched=len(subA), located=len(loc), agree=int(m.sum()), best_other=int(other[0]) if other else 0,
           scale_b_to_a=round(s, 5), step_a=round(stepA, 4), step_b_after=round(stepB * s, 4), misfit_steps=dict(median=round(float(np.median(res[m])), 2), max=round(float(res[m].max()), 2)) if m.any() else None,
           direction_misfit_deg=round(float(np.median(ang(ra[m], np.einsum('ij,njk->nik', Rs, rb[m])))), 2) if m.any() else None, b_inside_a_box=round(inside, 3),
           rule=f'agree = within {THR:g} steps of A and 15 degrees', minutes=dict(features=round((t_f - T0) / 60, 1), matching=round((t_m - t_f) / 60, 1), total=round((time.time() - T0) / 60, 1)))
json.dump(rep, open(out / 'join_report.json', 'w'), indent=1); print('JOIN', json.dumps(rep), flush=True)
need = max(int(os.environ.get('JOIN_MIN', '8')), int(np.ceil(0.4 * len(loc))))
assert rep['agree'] >= need and rep['agree'] >= 1.5 * rep['best_other'], f"the second video could not be laid onto the first with confidence: {rep['agree']} of {len(loc)} located frames agree (needed {need}), best other placement {rep['best_other']}"
np.savez(out / 'prior_join.npz', names=np.array(nA + nB), R=np.concatenate([RA, RBn]), C=np.concatenate([CA, CBn]), group=np.array([0] * len(nA) + [1] * len(nB)))
print(f'JOIN OK: {len(nA)} + {len(nB)} frames in one frame of reference -> {out / "prior_join.npz"}', flush=True)
