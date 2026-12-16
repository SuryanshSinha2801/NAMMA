"""Camera solve for a place full of look-alikes (16 Dec: an auditorium with rows of identical seats, a grid of ceiling lights and
repeating wall panels). sfm_hloc.py asks NetVLAD "which frames look alike" for its loop closures; in that hall the answer put whole
stretches of the walk at a look-alike place a fixed distance away (prep venue-full: 79 jumps, most of them 3.3-3.6 units long and
in one direction, between frames 1.4 s apart) and the model trained on it came out at 16 dB. This solve never asks which frames
look alike. It closes loops only between frames that a first, walk-order-only solve already puts close together:

  1. features (ALIKED); every frame matched with its next SEQ frames in walk order (LightGlue).
  2. breaks: where no matched pair of the whole walk-order window spans a point of the walk, another video starts there (a
     fast turn is spanned by the frames before and after it). The longest piece is solved; the others are reported and left out (joining them would need look-alike matching again).
  3. coarse solve: every CO-th frame of that piece, walk-order pairs only: roughly where the camera was, with nothing to confuse it.
  4. loop pairs: frames more than SEQ apart in time whose coarse positions are within RAD typical steps of each other and that
     look the same way (within 60 degrees): the NEAR nearest of each frame.
  5. full solve with the walk-order pairs and the loop pairs.
  6. the walk is checked: a step from one frame to the next of more than JUMP times the median step is a jump. sfm_report.json
     says how many ("jumps"); the caller decides whether to train.

Usage: python sfm_seq.py <frames_dir> <out_dir> [seq=12] [near=12] [camera model=SIMPLE_RADIAL]
Env: SEQ_COARSE (2), SEQ_RADIUS (6), SEQ_JUMP (8), SEQ_FIRST / SEQ_LAST (frame names, inclusive), SEQ_MINMATCH (25),
     SEQ_PRIOR (an .npz with names, C, F: rough positions from outside, used for the loop pairs in place of the coarse solve).
Output as sfm_hloc.py: <out_dir>/sfm (COLMAP model), sfm_report.json, sfm.npz."""
import json, os, sys, time
from pathlib import Path
import numpy as np, pycolmap
from hloc import extract_features, match_features, reconstruction

frames, out = Path(sys.argv[1]), Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
SEQ = int(sys.argv[3]) if len(sys.argv) > 3 else 12; NEAR = int(sys.argv[4]) if len(sys.argv) > 4 else 12
CAM = sys.argv[5] if len(sys.argv) > 5 else 'SIMPLE_RADIAL'
CO = max(1, int(os.environ.get('SEQ_COARSE', '2'))); RAD = float(os.environ.get('SEQ_RADIUS', '6')); JUMP = float(os.environ.get('SEQ_JUMP', '8'))
MINM = int(os.environ.get('SEQ_MINMATCH', '25'))
names = sorted(p.name for p in frames.glob('*.jpg')); lo, hi = os.environ.get('SEQ_FIRST'), os.environ.get('SEQ_LAST')
names = [n for n in names if (not lo or n >= lo) and (not hi or n <= hi)]; N = len(names); assert N >= 10, f'only {N} frames'
fc, mc = extract_features.confs['aliked-n16'], match_features.confs['aliked+lightglue']
if os.environ.get('SFM_MP', '1') != '0': mc = dict(mc, model=dict(mc['model'], mp=True))
T = {'start': time.time()}; feats, matches = out / 'feats.h5', out / 'matches.h5'


def write_pairs(path, pairs): path.write_text('\n'.join(f'{a} {b}' for a, b in sorted(pairs))); return path


def centres(rec):
    """name -> (camera centre, viewing direction) of a COLMAP model."""
    P = {}
    for im in rec.images.values():
        cfw = im.cam_from_world; cfw = cfw() if callable(cfw) else cfw; M = np.asarray(cfw.matrix())
        R, t = M[:3, :3], M[:3, 3]; P[im.name] = (-R.T @ t, R.T @ np.array([0, 0, 1.0]))
    return P


def walk_steps(P, order):
    """Step from one placed frame to the next in walk order, per frame of time between them."""
    reg = [i for i, n in enumerate(order) if n in P]
    return np.array([np.linalg.norm(P[order[b]][0] - P[order[a]][0]) / (b - a) for a, b in zip(reg, reg[1:])]), reg


# 1. features, walk-order matches
extract_features.main(fc, frames, image_list=names, feature_path=feats); T['features'] = time.time()
seq = {(names[i], names[j]) for i in range(N) for j in range(i + 1, min(N, i + SEQ + 1))}
match_features.main(mc, write_pairs(out / 'pairs_seq.txt', seq), feats, matches=matches); T['matching'] = time.time()
print('frames', N, '| walk-order pairs', len(seq), flush=True)

# 2. breaks: a point of the walk that no matched pair of the whole walk-order window spans. (First version, 16 Dec 16:17: only pairs up
# to 3 frames apart were asked, so every fast turn counted as a break: 30 pieces, the longest 323 of 2,196 frames.)
import h5py
from hloc.utils.io import find_pair
covered = np.zeros(max(N - 1, 1), bool); pos = {n: i for i, n in enumerate(names)}
with h5py.File(str(matches), 'r') as hf:
    for a, b in seq:
        try: pair, _ = find_pair(hf, a, b); k = int((hf[pair]['matches0'][()] > -1).sum())
        except Exception: k = 0
        if k >= MINM: i, j = sorted((pos[a], pos[b])); covered[i:j] = True
cuts = [g for g in range(N - 1) if not covered[g]]
edges = [0] + [g + 1 for g in cuts] + [N]; pieces = [(a, b) for a, b in zip(edges, edges[1:]) if b > a]
a0, b0 = max(pieces, key=lambda p: p[1] - p[0]); use = names[a0:b0]; U = len(use); inuse = set(use)
print('pieces of the walk (frames):', [b - a for a, b in pieces], '| solving the longest:', U, 'frames,', use[0], 'to', use[-1], flush=True)
seq_u = {p for p in seq if p[0] in inuse and p[1] in inuse}

# 3. rough positions. Either given from outside (SEQ_PRIOR: an .npz with names, C = camera centres, F = viewing directions, from
#    something that follows the camera continuously and cannot be fooled by look-alike places), or a coarse solve in walk order.
loops, coarse = set(), dict(every=CO); PRI = os.environ.get('SEQ_PRIOR')


def loop_pairs(C, F, st):
    """Frames more than SEQ apart in time that the rough positions put within RAD typical steps, looking the same way: NEAR nearest each."""
    s = float(np.mean(np.clip(st, 0, np.percentile(st, 95)))) or 1e-6; got = set()
    D = np.linalg.norm(C[:, None] - C[None], axis=2); ok = (D < RAD * s) & (F @ F.T > 0.5) & (np.abs(np.arange(U)[:, None] - np.arange(U)[None]) > SEQ)
    for i in range(U):
        js = np.where(ok[i])[0]
        for j in js[np.argsort(D[i, js])[:NEAR]]: got.add(tuple(sorted((use[i], use[int(j)]))))
    return got - seq_u, s


if PRI:
    z = np.load(PRI, allow_pickle=True); pn = {str(n): i for i, n in enumerate(z['names'])}; reg = [i for i, n in enumerate(use) if n in pn]
    assert len(reg) >= 0.5 * U, f'the given positions cover only {len(reg)} of {U} frames'
    Cp = np.asarray(z['C'], float)[[pn[use[i]] for i in reg]]; Fp = np.asarray(z['F'], float)[[pn[use[i]] for i in reg]]
    C = np.stack([np.interp(np.arange(U), reg, Cp[:, k]) for k in range(3)], 1); near = np.abs(np.arange(U)[:, None] - np.array(reg)[None]).argmin(1); F = Fp[near]
    st = np.linalg.norm(np.diff(Cp, axis=0), axis=1) / np.maximum(np.diff(reg), 1); loops, s = loop_pairs(C, F, st)
    coarse = dict(source=os.path.basename(PRI), frames=len(reg), step=round(s, 4), radius=round(RAD * s, 4), jumps=int((st > JUMP * np.median(st)).sum()))
    print(f'given positions for {len(reg)} of {U} frames; loop pairs: {len(loops)} (within {RAD:g} steps = {RAD * s:.3f} units, looking the same way, more than {SEQ} frames apart)', flush=True)
elif CO > 1 and U >= 60:
    cn = use[::CO]; cset = set(cn)
    rec1 = reconstruction.main(out / 'coarse', frames, write_pairs(out / 'pairs_coarse.txt', {p for p in seq_u if p[0] in cset and p[1] in cset}), feats, matches,
                               camera_mode=pycolmap.CameraMode.SINGLE, image_options=dict(camera_model=CAM), image_list=cn)
    T['coarse solve'] = time.time(); P1 = centres(rec1) if rec1 is not None else {}
    coarse.update(frames=len(cn), registered=len(P1))
    print('coarse solve:', len(P1), 'of', len(cn), 'frames placed', flush=True)
    if len(P1) >= 0.5 * len(cn):
        st, reg = walk_steps(P1, use)
        C = np.stack([np.interp(np.arange(U), reg, [P1[use[i]][0][k] for i in reg]) for k in range(3)], 1)      # every frame: between its placed neighbours
        near = np.array(reg)[np.abs(np.arange(U)[:, None] - np.array(reg)[None]).argmin(1)]; F = np.stack([P1[use[i]][1] for i in near])
        loops, s = loop_pairs(C, F, st); coarse.update(step=round(s, 4), radius=round(RAD * s, 4), jumps=int((st > JUMP * np.median(st)).sum()))
        print(f'loop pairs: {len(loops)} (frames within {RAD:g} steps = {RAD * s:.3f} units, looking the same way, more than {SEQ} frames apart in time)', flush=True)
    else: print('the coarse solve placed under half of its frames: no loop pairs, walk order only', flush=True)

# 5. full solve
pairs = seq_u | loops; write_pairs(out / 'pairs.txt', pairs)
if loops: match_features.main(mc, write_pairs(out / 'pairs_loop.txt', loops), feats, matches=matches)
T['loop matching'] = time.time()
rec = reconstruction.main(out / 'sfm', frames, out / 'pairs.txt', feats, matches, camera_mode=pycolmap.CameraMode.SINGLE, image_options=dict(camera_model=CAM), image_list=use)
T['mapping'] = time.time(); assert rec is not None, 'no model came out of the full solve'
print('registered', len(rec.images), 'of', U, 'images,', len(rec.points3D), 'points', flush=True)

# 6. report, with the jump check
ks = list(T); steps = {k: round((T[k] - T[ks[i - 1]]) / 60, 2) for i, k in enumerate(ks) if i}
P = centres(rec); st, reg = walk_steps(P, use); med = float(np.median(st)) if len(st) else 0.0
rep = dict(frames=U, frames_given=N, registered=len(rec.images), points=len(rec.points3D), look_alike_by='coarse positions (sfm_seq)', minutes=steps, pairs=len(pairs),
           walk_pairs=len(seq_u), loop_pairs=len(loops), pieces=[b - a for a, b in pieces], first=use[0], last=use[-1], coarse=coarse, matcher_mp=bool(mc['model'].get('mp')),
           models=len([m for m in (out / 'sfm' / 'models').glob('*') if m.is_dir()]),
           step_median=round(med, 4), step_p99=round(float(np.percentile(st, 99)), 4) if len(st) else None, step_max=round(float(st.max()), 4) if len(st) else None,
           jumps=int((st > JUMP * med).sum()) if med > 0 else None, jump_rule=f'a step over {JUMP:g} x the median step')
try:
    cam = next(iter(rec.cameras.values())); rep.update(mean_reproj_px=round(rec.compute_mean_reprojection_error(), 3),
                                                     camera=str(cam.model), camera_params=[round(float(x), 4) for x in cam.params])
except Exception as e: rep['report_error'] = str(e)[:100]
npts = lambda im: im.num_points3D() if callable(im.num_points3D) else im.num_points3D
try: rep['frames_without_points'] = int(sum(npts(im) == 0 for im in rec.images.values()))
except Exception: pass
json.dump(rep, open(out / 'sfm_report.json', 'w'), indent=1); print('SFM', json.dumps(rep), flush=True)
Nn, K, W2C, WH, OBS = [], [], [], [], []
for im in rec.images.values():
    cam = rec.cameras[im.camera_id]; cfw = im.cam_from_world
    cfw = cfw() if callable(cfw) else cfw
    M = np.eye(4); M[:3] = cfw.matrix()
    uvz = []
    for p in im.points2D:
        if p.has_point3D():
            xc = M[:3, :3] @ rec.points3D[p.point3D_id].xyz + M[:3, 3]
            if xc[2] > 0: uvz.append((p.xy[0], p.xy[1], xc[2]))
    Nn.append(im.name); K.append(cam.calibration_matrix()); W2C.append(M); WH.append((cam.width, cam.height)); OBS.append(np.array(uvz, np.float32))
pts = np.array([p.xyz for p in rec.points3D.values()], np.float32); rgb = np.array([p.color for p in rec.points3D.values()], np.uint8)
np.savez(out / 'sfm.npz', names=np.array(Nn), K=np.array(K), w2c=np.array(W2C), wh=np.array(WH), obs=np.array(OBS, dtype=object), pts=pts, rgb=rgb)
