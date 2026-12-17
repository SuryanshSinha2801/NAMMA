"""Camera solve from given rough camera poses, for a place whose repeats fool feature matching (16 Dec, the venue: an auditorium).

What goes wrong there: frames one seat-width apart look the same, so features match to the NEIGHBOURING seat. A solve that works
out the motion from the matches then decides the camera did not move, or puts a stretch a few rows off. Here the motion is not
taken from the matches. Rough poses for every frame come from outside (final/vggt_prior.py, or an odometry run on the dense
video): they follow the walk continuously. This script only refines them:

  1. features (ALIKED) and matches (LightGlue) for walk-order pairs (each frame with its next SEQ) and loop pairs (frames more than
     SEQ apart in time that the rough poses put within RAD typical steps, looking the same way; NEAR nearest each).
  2. rounds, from loose to strict (ROUNDS, pixels): a match is kept only if it agrees with the CURRENT poses (epipolar error under
     the round's limit: hloc's known-pose verification), points are triangulated with the poses held, then a bundle adjustment
     moves poses, points and the lens together. A seat matched to its neighbour gives rays that do not meet at the walk's real
     motion, so it is dropped instead of deciding the motion.
  3. the walk is checked for jumps; sfm_report.json says how many and how far the refined poses moved from the rough ones.

Usage: python sfm_prior.py <frames_dir> <out_dir> <prior.npz> <f,cx,cy,k | cameras.bin dir> [seq=25] [near=12]
prior.npz: names, R (camera-to-world, Nx3x3), C (centres, Nx3). Env: SEQ_RADIUS (6), SEQ_JUMP (8), ROUNDS ("40,16,6,4"),
SEQ_FIRST / SEQ_LAST (frame names, inclusive: a stretch of the walk only).
Output as sfm_hloc.py: <out_dir>/sfm (COLMAP model), sfm_report.json, sfm.npz."""
import json, os, shutil, sys, time
from pathlib import Path
import numpy as np, pycolmap
from hloc import extract_features, match_features, triangulation
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import thin_model

frames, out, PRI, CAMARG = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]; out.mkdir(parents=True, exist_ok=True)
SEQ = int(sys.argv[5]) if len(sys.argv) > 5 else 25; NEAR = int(sys.argv[6]) if len(sys.argv) > 6 else 12
LENS = os.environ.get('REFINE_LENS', 'never')            # never (the lens of an earlier solve of all frames is kept) | last | all
RAD = float(os.environ.get('SEQ_RADIUS', '6')); JUMP = float(os.environ.get('SEQ_JUMP', '8')); ROUNDS = [float(x) for x in os.environ.get('ROUNDS', '40,16,6,4').split(',')]
T = {'start': time.time()}; feats, matches = out / 'feats.h5', out / 'matches.h5'
z = np.load(PRI, allow_pickle=True); pn = {str(n): i for i, n in enumerate(z['names'])}
lo, hi = os.environ.get('SEQ_FIRST'), os.environ.get('SEQ_LAST')                           # a stretch of the walk only (frame names, inclusive)
names = [n for n in sorted(p.name for p in frames.glob('*.jpg')) if n in pn and (not lo or n >= lo) and (not hi or n <= hi)]; N = len(names); assert N >= 10, f'the rough poses cover {N} of the frames'
R0 = np.asarray(z['R'], float)[[pn[n] for n in names]]; C0 = np.asarray(z['C'], float)[[pn[n] for n in names]]; F0 = R0[:, :, 2]
G0 = np.asarray(z['group'])[[pn[n] for n in names]].astype(int) if 'group' in z.files else np.zeros(N, int)   # 16 Dec: two videos laid onto each other (sfm_join.py): 0 / 1
fc, mc = extract_features.confs['aliked-n16'], match_features.confs['aliked+lightglue']
if os.environ.get('SFM_MP', '1') != '0': mc = dict(mc, model=dict(mc['model'], mp=True))


def write_pairs(path, pairs): path.write_text('\n'.join(f'{a} {b}' for a, b in sorted(pairs))); return path


def quat(Rm):
    """Rotation matrix -> (w, x, y, z)."""
    t = np.trace(Rm)
    if t > 0: s = np.sqrt(t + 1) * 2; q = [0.25 * s, (Rm[2, 1] - Rm[1, 2]) / s, (Rm[0, 2] - Rm[2, 0]) / s, (Rm[1, 0] - Rm[0, 1]) / s]
    else:
        i = int(np.argmax(np.diag(Rm))); j, k = (i + 1) % 3, (i + 2) % 3; s = np.sqrt(Rm[i, i] - Rm[j, j] - Rm[k, k] + 1) * 2
        q = [0, 0, 0, 0]; q[0] = (Rm[k, j] - Rm[j, k]) / s; q[1 + i] = 0.25 * s; q[1 + j] = (Rm[j, i] + Rm[i, j]) / s; q[1 + k] = (Rm[k, i] + Rm[i, k]) / s
    q = np.array(q); return q / np.linalg.norm(q)


def centres(rec):
    P = {}
    for im in rec.images.values():
        cfw = im.cam_from_world; cfw = cfw() if callable(cfw) else cfw; M = np.asarray(cfw.matrix()); R, t = M[:3, :3], M[:3, 3]; P[im.name] = (-R.T @ t, R.T)
    return P


# the lens: f, cx, cy, k of one SIMPLE_RADIAL camera (from an earlier solve of these frames, or given)
from PIL import Image
W_, H_ = Image.open(frames / names[0]).size
if os.path.isdir(CAMARG): cam = next(iter(thin_model.read_model(CAMARG)[0].values())); assert cam[0] == 2 and (cam[1], cam[2]) == (W_, H_), f'that camera is not a SIMPLE_RADIAL {W_}x{H_}: {cam[:3]}'; prm = tuple(cam[3])
else: prm = tuple(float(x) for x in CAMARG.split(','))
assert len(prm) == 4, 'the lens needs f,cx,cy,k'

# 1. pairs from the rough poses, features, matches
st = np.linalg.norm(np.diff(C0, axis=0), axis=1); s = float(np.mean(np.clip(st, 0, np.percentile(st, 95)))) or 1e-6


def near_pairs(C, F, s_):
    """Frames the poses put within RAD steps, looking the same way: for each frame its NEAR nearest of the same video that are more
    than SEQ apart in time, and its NEAR nearest of the OTHER video (so the two videos are tied to each other everywhere they overlap)."""
    D = np.linalg.norm(C[:, None] - C[None], axis=2); close = (D < RAD * s_) & (F @ F.T > 0.5); same = G0[:, None] == G0[None]
    far = np.abs(np.arange(N)[:, None] - np.arange(N)[None]) > SEQ; got = set()
    for i in range(N):
        for cand in (np.where(close[i] & same[i] & far[i])[0], np.where(close[i] & ~same[i])[0]):
            for j in cand[np.argsort(D[i, cand])[:NEAR]]: got.add(tuple(sorted((names[i], names[int(j)]))))
    return got


seq = {(names[i], names[j]) for i in range(N) for j in range(i + 1, min(N, i + SEQ + 1)) if G0[i] == G0[j]}; loops = near_pairs(C0, F0, s)
loops -= seq; pairs = seq | loops; pfile = write_pairs(out / 'pairs.txt', pairs)
_p = {n: i for i, n in enumerate(names)}; cross0 = sum(1 for a_, b_ in loops if G0[_p[a_]] != G0[_p[b_]]) if G0.any() else 0
print(f'frames {N} | rough step {s:.4f} | walk-order pairs {len(seq)} | loop pairs {len(loops)} (within {RAD * s:.3f} units, looking the same way)' + (f' | of these between the two videos: {cross0}' if G0.any() else ''), flush=True)
extract_features.main(fc, frames, image_list=names, feature_path=feats); T['features'] = time.time()
match_features.main(mc, pfile, feats, matches=matches); T['matching'] = time.time()

# the rough poses as a COLMAP model without points. pycolmap 4 keeps a frame's pose in its rig and frame records, which the three
# old model files do not have (16 Dec: a model written the old way was read, and nothing could be triangulated from it), so the
# model is built through pycolmap's own calls; the old files are the fallback for an older pycolmap.
def rough_model():
    try:
        rec_ = pycolmap.Reconstruction(); cam_ = pycolmap.Camera(model='SIMPLE_RADIAL', width=W_, height=H_, params=list(prm), camera_id=1)
        rec_.add_camera_with_trivial_rig(cam_)
        for i, n in enumerate(names):
            Rw = R0[i].T; im = pycolmap.Image(name=n, camera_id=1, image_id=i + 1)
            rec_.add_image_with_trivial_frame(im, pycolmap.Rigid3d(pycolmap.Rotation3d(Rw), -Rw @ C0[i]))
        return rec_, 'built with pycolmap'
    except Exception as e:
        why = str(e)[:160]; pts_dt = np.dtype([('x', '<f8'), ('y', '<f8'), ('p', '<i8')]); ims = {}
        for i, n in enumerate(names):
            Rw = R0[i].T; ims[i + 1] = dict(qt=[*quat(Rw), *(-Rw @ C0[i])], cam=1, name=n, p2=np.zeros(0, pts_dt))
        thin_model.write_model(str(out / 'ref0'), {1: (2, W_, H_, prm)}, ims, {}); return pycolmap.Reconstruction(str(out / 'ref0')), 'read from old-style files (' + why + ')'


def posed(r):
    n = 0
    for im in r.images.values():
        hp = getattr(im, 'has_pose', None); n += bool(hp() if callable(hp) else hp)
    return n


ref, how = rough_model(); c0 = centres(ref)


def n_reg(r):
    for a_ in ('num_reg_images', 'num_reg_frames'):
        f_ = getattr(r, a_, None)
        if f_ is not None:
            try: return int(f_() if callable(f_) else f_)
            except Exception: pass
    return -1


if n_reg(ref) == 0:                                    # a pose alone is not "registered": the triangulator only works on registered frames
    for fid in list(ref.frames.keys()):
        try: ref.register_frame(fid)
        except Exception as e: print('register_frame:', str(e)[:120]); break
print('registered frames in the rough model:', n_reg(ref), flush=True)
print(f'rough model {how}: {len(ref.images)} frames, {posed(ref)} with a pose, rigs {len(getattr(ref, "rigs", {}))}, frames {len(getattr(ref, "frames", {}))}; '
      f'first centre off by {np.linalg.norm(c0[names[0]][0] - C0[0]):.2e}, last by {np.linalg.norm(c0[names[-1]][0] - C0[-1]):.2e}', flush=True)

def verify(ids, reference, dbo, max_error):
    """hloc's known-pose verification (a match is kept when both points lie within max_error px of the other's epipolar line for the
    reference poses), with one difference: the kept matches are written as CALIBRATED. hloc writes them without a kind, and COLMAP 4
    skips two-view geometries of UNDEFINED kind when it loads the database (database_cache.cc), so nothing was triangulated (16 Dec)."""
    from hloc.utils.io import get_keypoints, get_matches
    from hloc.utils.parsers import parse_retrieval
    from hloc.utils.geometry import compute_epipolar_errors
    kind = pycolmap.TwoViewGeometryConfiguration.CALIBRATED; done = set(); kp = {}; kept_ = {False: [], True: []}
    gi = dict(zip(names, G0)); cross_ = []

    def keys(n):
        if n not in kp:
            im = reference.images[ids[n]]; cam = reference.cameras[im.camera_id]; k_, noise = get_keypoints(feats, n, return_uncertainty=True)
            kp[n] = (im, cam, np.stack(cam.cam_from_img(k_)) if len(k_) else np.zeros((0, 2)), 1.0 if noise is None else noise)
        return kp[n]
    for n0, others in parse_retrieval(pfile).items():
        im0, cam0, k0, s0 = keys(n0)
        for n1 in others:
            id0, id1 = ids[n0], ids[n1]
            if (id0, id1) in done or (id1, id0) in done: continue
            done.add((id0, id1)); im1, cam1, k1, s1 = keys(n1); m = get_matches(matches, n0, n1)[0]; g = pycolmap.TwoViewGeometry()
            if len(m):
                c0, c1 = im0.cam_from_world, im1.cam_from_world; c0 = c0() if callable(c0) else c0; c1 = c1() if callable(c1) else c1
                e0, e1 = compute_epipolar_errors(c1 * c0.inverse(), k0[m[:, 0]], k1[m[:, 1]])
                g.inlier_matches = m[(e0 <= cam0.cam_from_img_threshold(s0 * max_error)) & (e1 <= cam1.cam_from_img_threshold(s1 * max_error))]; g.config = kind
            dbo.write_two_view_geometry(id0, id1, g); kept_[(n0, n1) in loops or (n1, n0) in loops].append(len(g.inlier_matches))
            if gi[n0] != gi[n1]: cross_.append((len(m), len(g.inlier_matches)))
    kept_['cross'] = cross_; return kept_


# 2. rounds: keep the matches that agree with the poses, triangulate, adjust
rounds = []; rec = None
for k, E in enumerate(ROUNDS):
    d = out / f'round{k}'; shutil.rmtree(d, ignore_errors=True); d.mkdir(parents=True); db = d / 'database.db'; t1 = time.time()
    ids = triangulation.create_db_from_model(ref, db)
    with pycolmap.Database.open(db) as dbo:
        triangulation.import_features(ids, dbo, feats); triangulation.import_matches(ids, dbo, pfile, matches, None, False)
        kept = verify(ids, ref, dbo, E)
    cross = kept.pop('cross', [])
    say_kept = {('loop' if t else 'walk'): f"{sum(1 for x in v if x >= 15)} of {len(v)} pairs keep 15+ matches (median {int(np.median(v)) if v else 0})" for t, v in kept.items()}
    print(f'  round {k}, limit {E:g} px:', say_kept, flush=True)
    xv = dict(pairs=len(cross), keep_15=int(sum(1 for a_, b_ in cross if b_ >= 15)), keep_50=int(sum(1 for a_, b_ in cross if b_ >= 50)), matches=int(sum(a_ for a_, b_ in cross)), kept_matches=int(sum(b_ for a_, b_ in cross))) if cross else None
    if xv: print(f'  round {k}, BETWEEN the two videos:', json.dumps(xv), flush=True)
    lim = max(4.0, E * 0.6)
    opt = dict(triangulation=dict(create_max_angle_error=max(2.0, E / 6), continue_max_angle_error=max(2.0, E / 6), merge_max_reproj_error=lim, complete_max_reproj_error=lim),
               mapper=dict(filter_max_reproj_error=lim))
    try: rec = triangulation.run_triangulation(d / 'tri', db, frames, ref, False, opt)
    except Exception as e:
        print('  triangulation did not take the loosened limits (', str(e)[:140], '): default limits', flush=True); rec = triangulation.run_triangulation(d / 'tri', db, frames, ref, False, {})
    n_tri = len(rec.points3D)
    if n_tri == 0:
        try: print('  nothing triangulated; the model says:', rec.summary().replace('\n', ' | ')[:500], '| registered', n_reg(rec), flush=True)
        except Exception as e: print('  nothing triangulated;', str(e)[:100], flush=True)
    try:
        bo = pycolmap.BundleAdjustmentOptions(); lens_free = LENS == 'all' or (LENS == 'last' and k == len(ROUNDS) - 1)
        for a, v in (('refine_focal_length', lens_free), ('refine_extra_params', lens_free), ('refine_principal_point', False)):
            if hasattr(bo, a): setattr(bo, a, v)
        try: bo.loss_function_type = pycolmap.LossFunctionType.CAUCHY                    # one bad point must not drag a camera
        except Exception: pass
        pycolmap.bundle_adjustment(rec, bo); ba = 'done' + (' (lens free)' if lens_free else '')
    except Exception as e: ba = 'failed: ' + str(e)[:140]
    try: rec.filter_all_points3D(lim, 1.5)
    except Exception as e: print('  points not filtered after the adjustment:', str(e)[:120], flush=True)
    try:                                                                                 # a point the adjustment threw far away
        bad = [pid for pid, p3 in rec.points3D.items() if not np.all(np.isfinite(p3.xyz)) or not np.isfinite(p3.error) or p3.error > 4 * lim]
        for pid in bad: rec.delete_point3D(pid)
        if bad: print(f'  {len(bad)} wild points removed', flush=True)
    except Exception as e: print('  wild points not removed:', str(e)[:120], flush=True)
    err = None
    try: err = round(float(rec.compute_mean_reprojection_error()), 3)
    except Exception: pass
    npts = lambda im: im.num_points3D() if callable(im.num_points3D) else im.num_points3D
    with_pts = int(sum(npts(im) > 0 for im in rec.images.values()))
    rounds.append(dict(between_videos=xv, limit_px=E, triangulated=n_tri, points=len(rec.points3D), reproj_px=err, frames_with_points=with_pts, adjust=ba, minutes=round((time.time() - t1) / 60, 1)))
    print('ROUND', json.dumps(rounds[-1]), flush=True)
    rec.write(str(d / 'tri')); ref = rec                                   # the next round verifies against the adjusted poses
    if k < len(ROUNDS) - 1 and os.environ.get('REPAIR', '1') != '0':       # places walked past again, far apart in time: the rough path may have drifted there by
        Pk = centres(rec); Ck = np.array([Pk[n][0] for n in names]); Fk = np.array([Pk[n][1][:, 2] for n in names])   # more than the radius; the adjusted poses, tied row to row, are closer
        sk = float(np.mean(np.clip(np.linalg.norm(np.diff(Ck, axis=0), axis=1), 0, np.percentile(np.linalg.norm(np.diff(Ck, axis=0), axis=1), 95)))) or 1e-6
        new = near_pairs(Ck, Fk, sk)
        new -= pairs
        if new:
            match_features.main(mc, write_pairs(out / f'pairs_more{k}.txt', new), feats, matches=matches); loops |= new; pairs |= new; write_pairs(pfile, pairs)
        print(f'  after round {k}: {len(new)} more loop pairs from the adjusted poses (now {len(loops)})', flush=True)
if os.environ.get('LENS_MODEL') == 'OPENCV' and rec is not None and len(rec.points3D) > 100:
    # 17 Dec: the venue is filmed with the ultra-wide lens (about 97 degrees across), and one radial term was all the solve had. The same
    # solve goes on with two radial and two tangential terms, the lens free, shared by all frames; kept only if the error falls.
    try:
        t2 = time.time(); e0 = float(rec.compute_mean_reprojection_error()); keep_ = str(out / 'before_lens'); shutil.rmtree(keep_, ignore_errors=True); os.makedirs(keep_); rec.write(keep_)
        for c_ in rec.cameras.values(): f0, x0, y0, k0 = [float(v) for v in c_.params][:4]; c_.model = pycolmap.CameraModelId.OPENCV; c_.params = [f0, f0, x0, y0, k0, 0.0, 0.0, 0.0]
        for it in range(3):
            bo = pycolmap.BundleAdjustmentOptions(); bo.refine_focal_length = True; bo.refine_extra_params = True; bo.refine_principal_point = it > 0
            try: bo.loss_function_type = pycolmap.LossFunctionType.CAUCHY
            except Exception: pass
            pycolmap.bundle_adjustment(rec, bo); rec.filter_all_points3D([4.0, 3.0, 2.5][it], 1.5)
        e1 = float(rec.compute_mean_reprojection_error()); cam1 = [round(float(v), 5) for v in next(iter(rec.cameras.values())).params]
        LENS_REP = dict(before_px=round(e0, 3), after_px=round(e1, 3), points=len(rec.points3D), params=cam1, kept=e1 < e0, minutes=round((time.time() - t2) / 60, 1))
        if not e1 < e0: rec = pycolmap.Reconstruction(keep_)
        print('LENS', json.dumps(LENS_REP), flush=True)
    except Exception as e: LENS_REP = dict(failed=str(e)[:200]); rec = pycolmap.Reconstruction(keep_); print('LENS not refined:', str(e)[:200], flush=True)
else: LENS_REP = None
T['rounds'] = time.time(); assert rec is not None and len(rec.points3D) > 100, 'no points could be triangulated from the rough poses'
shutil.rmtree(out / 'sfm', ignore_errors=True); (out / 'sfm').mkdir(parents=True); rec.write(str(out / 'sfm'))

pos = {n: i for i, n in enumerate(names)}
# 3. report: jumps in the walk, and how far the poses moved from the rough ones (after laying one onto the other)
IDS = {im.name: iid for iid, im in rec.images.items()}; P = centres(rec); reg = [i for i, n in enumerate(names) if n in P]; C1 = np.array([P[names[i]][0] for i in reg]); R1 = np.array([P[names[i]][1] for i in reg])
stp = np.linalg.norm(np.diff(C1, axis=0), axis=1) / np.maximum(np.diff(reg), 1); stp = stp[G0[reg][1:] == G0[reg][:-1]]; med = float(np.median(stp))   # (the step from one video's last frame to the other's first is not part of a walk)
X = C0[reg]; U, _, Vt = np.linalg.svd(np.einsum('nij,nkj->ik', R1, R0[reg])); Sg = np.eye(3); Sg[2, 2] = np.sign(np.linalg.det(U) * np.linalg.det(Vt)) or 1.0; Ra = U @ Sg @ Vt
Xr = X @ Ra.T; mx, my = Xr.mean(0), C1.mean(0); sa = float(np.sqrt(((C1 - my) ** 2).sum() / max(((Xr - mx) ** 2).sum(), 1e-12))); moved = np.linalg.norm(sa * (Xr - mx) + my - C1, axis=1) / (med or 1e-9)
turned = np.degrees(np.arccos(np.clip((np.einsum('nij,nij->n', R1, np.einsum('ij,njk->nik', Ra, R0[reg])) - 1) / 2, -1, 1)))
ks = list(T); mins = {k: round((T[k] - T[ks[i - 1]]) / 60, 2) for i, k in enumerate(ks) if i}
rep = dict(lens=LENS_REP, frames=N, registered=len(rec.images), points=len(rec.points3D), look_alike_by='given poses (sfm_prior)', minutes=mins, pairs=len(pairs), walk_pairs=len(seq), loop_pairs=len(loops),
           rounds=rounds, models=1, videos=int(G0.max()) + 1, pairs_between_videos=sum(1 for a_, b_ in loops if G0[pos[a_]] != G0[pos[b_]]) if G0.any() else 0, step_median=round(med, 4), step_p99=round(float(np.percentile(stp, 99)), 4), step_max=round(float(stp.max()), 4),
           jumps=int((stp > JUMP * med).sum()) if med > 0 else None, jump_rule=f'a step over {JUMP:g} x the median step', still=int((stp < 0.02 * med).sum()),
           moved_from_rough_steps=dict(median=round(float(np.median(moved)), 2), p90=round(float(np.percentile(moved, 90)), 2), max=round(float(moved.max()), 2)),
           turned_from_rough_deg=dict(median=round(float(np.median(turned)), 2), p90=round(float(np.percentile(turned, 90)), 2)), matcher_mp=bool(mc['model'].get('mp')))
try:                                                                                     # 17 Dec: with unevenly spaced, denser frames a brisk step is over 8 x the median without any fault (29 "jumps" in a solve whose passes agreed
    r_ = np.linalg.norm(np.diff(X, axis=0), axis=1) * sa; same_ = G0[reg][1:] == G0[reg][:-1]; n_ = np.linalg.norm(np.diff(C1, axis=0), axis=1)        # to 100 %): a real jump is a step the rough path (the dense video's own motion) does not have
    rep['jumps_against_path'] = int(((n_ > JUMP * med) & (n_ > 2.5 * r_ + 2 * med) & same_).sum()); print('JUMPS', rep['jumps'], 'over the old rule,', rep['jumps_against_path'], 'that the tracked path does not have', flush=True)
except Exception as e: print('jumps against the path not checked:', str(e)[:120], flush=True)
try:                                                                                     # 17 Dec: do separate passes over the same spot see the SAME points? A solve with 0 jumps and 1 px had passes rows
    import scipy.sparse as sp_                                                           # apart that shared none (0 of 270 such pairs), and its model came out at 16.8 dB
    pi_ = {pid: k for k, pid in enumerate(rec.points3D)}; ii_, jj_ = [], []
    for k, i in enumerate(reg):
        for p2 in rec.images[IDS[names[i]]].points2D:
            if p2.has_point3D(): ii_.append(k); jj_.append(pi_[p2.point3D_id])
    A_ = sp_.csr_matrix((np.ones(len(ii_)), (ii_, jj_)), shape=(len(reg), len(pi_))); A_.data[:] = 1; S_ = (A_ @ A_.T).toarray(); D_ = np.linalg.norm(C1[:, None] - C1[None], axis=2); F_ = R1[:, :, 2]
    ra_ = np.array(reg); far_ = (np.abs(ra_[:, None] - ra_[None]) > 100) | (G0[ra_][:, None] != G0[ra_][None]); cl_ = np.triu((D_ < 2 * med) & (F_ @ F_.T > 0.9) & far_, 1); sh_ = S_[cl_]
    rep['passes'] = dict(pairs=int(cl_.sum()), share_20_points=round(float(np.mean(sh_ >= 20)), 3) if len(sh_) else None, median_shared=int(np.median(sh_)) if len(sh_) else None, rule='frames of different passes (over 100 frames apart, or the two videos) within 2 steps, looking the same way')
    print('PASSES', json.dumps(rep['passes']), flush=True)
except Exception as e: print('passes not checked:', str(e)[:150], flush=True)
try:
    cam_ = next(iter(rec.cameras.values())); rep.update(mean_reproj_px=round(rec.compute_mean_reprojection_error(), 3), camera=str(cam_.model), camera_params=[round(float(x), 4) for x in cam_.params])
except Exception as e: rep['report_error'] = str(e)[:100]
npts = lambda im: im.num_points3D() if callable(im.num_points3D) else im.num_points3D
rep['frames_without_points'] = int(sum(npts(im) == 0 for im in rec.images.values()))
json.dump(rep, open(out / 'sfm_report.json', 'w'), indent=1); print('SFM', json.dumps(rep), flush=True)
Nn, K, W2C, WH, OBS = [], [], [], [], []
for im in rec.images.values():
    cam_ = rec.cameras[im.camera_id]; cfw = im.cam_from_world; cfw = cfw() if callable(cfw) else cfw
    M = np.eye(4); M[:3] = cfw.matrix(); uvz = []
    for p in im.points2D:
        if p.has_point3D():
            xc = M[:3, :3] @ rec.points3D[p.point3D_id].xyz + M[:3, 3]
            if xc[2] > 0: uvz.append((p.xy[0], p.xy[1], xc[2]))
    Nn.append(im.name); K.append(cam_.calibration_matrix()); W2C.append(M); WH.append((cam_.width, cam_.height)); OBS.append(np.array(uvz, np.float32))
pts = np.array([p.xyz for p in rec.points3D.values()], np.float32); rgb = np.array([p.color for p in rec.points3D.values()], np.uint8)
np.savez(out / 'sfm.npz', names=np.array(Nn), K=np.array(K), w2c=np.array(W2C), wh=np.array(WH), obs=np.array(OBS, dtype=object), pts=pts, rgb=rgb)
