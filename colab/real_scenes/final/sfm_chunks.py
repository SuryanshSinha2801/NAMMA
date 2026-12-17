"""Put the passes of a long walk onto each other (17 Dec, the venue). Every stretch of ~40 frames of the pose-prior solves is right on
its own, but passes over the same seat rows minutes apart lie rows away from each other: frames of two passes at the same spot,
looking the same way, shared NO 3D point (0 in 270 pairs). No jump shows it, and the 16.8 dB model was trained on it.

Stage "locate" (GPU): every Q-th frame is matched (no pose gate) to the frames that look most like it outside its own stretch, and
located in EACH other stretch's own 3D points (2D-3D RANSAC). Writes chunk_loc.npz.
Stage "solve" (CPU, seconds): one similarity per stretch; a located frame says "this place in stretch i = this place in stretch j";
neighbouring stretches of one walk must meet. Graduated robust least squares, so stretches located a seat row off are outvoted by
the cycle of all others. Writes prior_chunks.npz for sfm_prior.py and chunk_report.json.

Usage: python sfm_chunks.py locate <frames_dir> <out_dir> <model A> [<model B>]     |     solve <out_dir> <model A> [<model B>]
Models: COLMAP folders, one per video (own coordinates each)."""
import json, os, sys, time
from pathlib import Path
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import thin_model
E_ = os.environ.get; CH = int(E_('CHUNK', '40')); QE = int(E_('CHUNK_Q', '4')); TOPK = int(E_('CHUNK_TOPK', '40')); MINI = int(E_('CHUNK_MIN_INL', '25'))


def qrot(q):
    w, x, y, z = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def load(models, points):
    """-> names, video, chunk id, R (camera-to-world), C, {name: (2D, 3D, point id)}, camera"""
    names, vid, ch, R, C, obs, cam = [], [], [], [], [], {}, None; c0 = 0
    for v, d in enumerate(models):
        cams, ims, pts = thin_model.read_model(d); cam = next(iter(cams.values())); rows = sorted(ims.values(), key=lambda i: i['name']); n = len(rows); k = max(1, round(n / CH))
        for j, im in enumerate(rows):
            Rw = qrot(im['qt'][:4]); names.append(im['name']); vid.append(v); ch.append(c0 + min(k - 1, j * k // n)); R.append(Rw.T); C.append(-Rw.T @ np.asarray(im['qt'][4:7], float))
            if points:
                p2 = im['p2']; s = np.array([p >= 0 and p in pts for p in p2['p']], bool) if len(p2) else np.zeros(0, bool)
                obs[im['name']] = (np.stack([p2['x'][s], p2['y'][s]], 1), np.array([pts[p]['xyz'] for p in p2['p'][s]], float).reshape(-1, 3))
        c0 += k
    return names, np.array(vid), np.array(ch), np.array(R), np.array(C), obs, (int(cam[1]), int(cam[2]), [float(x) for x in cam[3]])


def locate(frames, out, models):
    import h5py, torch, pycolmap
    from hloc import extract_features, match_features
    from hloc.utils.io import get_keypoints, get_matches
    from scipy.spatial import cKDTree
    t0 = time.time(); names, vid, ch, R, C, OBS, (W, H, prm) = load(models, True); N = len(names); Q = np.arange(0, N, QE); qn = [names[i] for i in Q]
    fc, mc, gc = extract_features.confs['aliked-n16'], match_features.confs['aliked+lightglue'], None
    if E_('SFM_MP', '1') != '0': mc = dict(mc, model=dict(mc['model'], mp=True))
    for g in ('netvlad', 'megaloc'):
        try:
            if g == 'netvlad':
                import glob, shutil
                for f in glob.glob(E_('NAMMA_INPUT', '/kaggle/input') + '/**/VGG16-NetVLAD-Pitts30K.mat', recursive=True) + glob.glob('/kaggle/temp/input/**/VGG16-NetVLAD-Pitts30K.mat', recursive=True):
                    d = Path(torch.hub.get_dir(), 'netvlad'); d.mkdir(parents=True, exist_ok=True); shutil.copy(f, d / os.path.basename(f)); break
            extract_features.main(extract_features.confs[g], frames, image_list=qn, feature_path=out / f'{g}.h5'); gc = out / f'{g}.h5'; print('look-alike frames by', g, flush=True); break
        except Exception as e: print(g, 'not usable:', str(e)[:150], flush=True)
    with h5py.File(gc, 'r') as h: D = np.stack([h[n]['global_descriptor'][()] for n in qn]).astype(np.float32)
    S = D @ D.T; far = (vid[Q][:, None] != vid[Q][None]) | (np.abs(Q[:, None] - Q[None]) > CH // 2); S[~far] = -1
    pairs = set()
    for a in range(len(Q)):
        for b in np.argsort(-S[a])[:TOPK]:
            if S[a, b] > 0: pairs.add((min(a, int(b)), max(a, int(b))))
    pf = out / 'pairs.txt'; pf.write_text('\n'.join(f'{qn[a]} {qn[b]}' for a, b in sorted(pairs)))
    print(f'{N} frames, {ch.max() + 1} stretches, {len(Q)} frames to locate, {len(pairs)} pairs', flush=True)
    extract_features.main(fc, frames, image_list=qn, feature_path=out / 'feats.h5'); match_features.main(mc, pf, out / 'feats.h5', matches=out / 'matches.h5'); print(f'matched after {(time.time() - t0) / 60:.1f} min', flush=True)
    part = {a: [] for a in range(len(Q))}
    for a, b in pairs: part[a].append(b); part[b].append(a)
    kp = {n: get_keypoints(out / 'feats.h5', n) + 0.5 for n in qn}; tree = {}; cam = pycolmap.Camera(model='SIMPLE_RADIAL', width=W, height=H, params=prm); L = []
    for a in range(len(Q)):
        by = {}
        for b in part[a]:
            m = get_matches(out / 'matches.h5', qn[a], qn[b])[0]
            if len(m) >= 15: by.setdefault(int(ch[Q[b]]), []).append((len(m), b, m))
        for c, ms in by.items():
            if c == ch[Q[a]]: continue
            p2, p3 = [], []
            for _, b, m in sorted(ms, key=lambda x: -x[0])[:6]:
                xy, xyz = OBS[qn[b]]
                if len(xy) < 10: continue
                if b not in tree: tree[b] = cKDTree(xy)
                d, j = tree[b].query(kp[qn[b]][m[:, 1]]); ok = d < 2; p2.append(kp[qn[a]][m[ok, 0]]); p3.append(xyz[j[ok]])
            n = sum(len(x) for x in p2)
            if n < MINI: continue
            try: r = pycolmap.estimate_and_refine_absolute_pose(np.concatenate(p2), np.concatenate(p3), cam, dict(ransac=dict(max_error=8.0)), {})
            except Exception: r = pycolmap.estimate_and_refine_absolute_pose(np.concatenate(p2), np.concatenate(p3), cam)
            if r is None: continue
            M = np.asarray(r['cam_from_world'].matrix())[:3]; k = int(r.get('num_inliers') or np.sum(r.get('inlier_mask', [])))
            if k >= MINI: L.append((int(Q[a]), c, k, n, *(-M[:, :3].T @ M[:, 3]), *M[:, :3].T.ravel(), int(Q[max(ms, key=lambda x: x[0])[1]])))
    L = np.array(L); np.savez_compressed(out / 'chunk_loc.npz', loc=L, names=np.array(names), chunk=ch, video=vid)
    print(f'LOCATED: {len(L)} times a frame in another stretch, {len(set(L[:, 0]))} of {len(Q)} frames, inliers median {int(np.median(L[:, 2]))}; {(time.time() - t0) / 60:.1f} min', flush=True)


def rv(w):
    t = np.linalg.norm(w, axis=-1, keepdims=True)[..., None] + 1e-12; k = w[..., None] / t; K = np.zeros(w.shape[:-1] + (3, 3))
    x, y, z = k[..., 0, 0], k[..., 1, 0], k[..., 2, 0]; K[..., 0, 1], K[..., 0, 2], K[..., 1, 0], K[..., 1, 2], K[..., 2, 0], K[..., 2, 1] = -z, y, z, -x, -y, x
    return np.eye(3) + np.sin(t) * K + (1 - np.cos(t)) * K @ K


def solve(out, models):
    from scipy.optimize import least_squares
    from scipy.sparse import lil_matrix
    names, vid, ch, R, C, _, _ = load(models, False); z = np.load(out / 'chunk_loc.npz', allow_pickle=True); L = z['loc']; assert [str(x) for x in z['names']] == names and (z['chunk'] == ch).all(), 'the located frames belong to other models'
    q, ci, w = L[:, 0].astype(int), L[:, 1].astype(int), L[:, 2]; cj = ch[q]; Cl, Rl = L[:, 4:7], L[:, 7:16].reshape(-1, 3, 3); K = ch.max() + 1
    vc = np.array([vid[ch == c][0] for c in range(K)]); step = np.array([np.median(np.linalg.norm(np.diff(C[vid == v], axis=0), axis=1)) for v in range(vid.max() + 1)])
    mid = np.array([C[ch == c].mean(0) for c in range(K)]); rng = np.random.default_rng(0)
    G = [(1.0, np.eye(3), np.zeros(3))]                                                          # video B into A's coordinates: the similarity most located frames agree with
    for v in range(1, vid.max() + 1):
        m = (vc[cj] == v) & (vc[ci] == 0); a, b, ra, rb = Cl[m], C[q[m]], Rl[m], R[q[m]]; best = (0,)
        for _ in range(20000):
            i, j = rng.integers(len(a), size=2); d = np.linalg.norm(b[i] - b[j])
            if d < 8 * step[v]: continue
            Rs = ra[i] @ rb[i].T; s = np.linalg.norm(a[i] - a[j]) / d; t = a[i] - s * Rs @ b[i]; n = int((np.linalg.norm(s * b @ Rs.T + t - a, axis=1) < 5 * step[0]).sum())
            if n > best[0]: best = (n, s, Rs, t)
        G.append(best[1:]); print(f'video {v + 1} onto video 1 to begin with: {best[0]} of {len(a)} located frames within 5 steps, scale {best[1]:.3f}', flush=True)
    s0 = np.array([G[v][0] for v in vc]); Rg = np.array([G[v][1] for v in vc]); tg = np.array([G[v][2] for v in vc]); m0 = s0[:, None] * np.einsum('nij,nj->ni', Rg, mid) + tg; u = step[0]
    def to(p, x, c):                                                                             # points x (n, 3) of stretch c -> common coordinates
        P = p.reshape(K, 7); y = s0[c][:, None] * np.einsum('nij,nj->ni', Rg[c], x - mid[c]); return np.exp(P[c, 0])[:, None] * np.einsum('nij,nj->ni', rv(P[c, 1:4]), y) + m0[c] + u * P[c, 4:7]
    A = 4.0                                                                                      # a camera as 4 points: its centre and one point 4 steps along each axis
    anch = lambda c, rr, st: np.stack([c] + [c + A * st[:, None] * rr[:, :, k] for k in range(3)], 1)
    Xi, Xj = anch(Cl, Rl, step[vc[ci]]), anch(C[q], R[q], step[vc[cj]])                          # (n, 4, 3): the same camera seen from stretch i, and in its own stretch j
    if True:                                                                                     # a located camera in i's coordinates: its axes' length follows i's scale
        sci, scj = s0[ci], s0[cj]; Xj = anch(C[q], R[q], step[0] / scj); Xi = anch(Cl, Rl, step[0] / sci)
    seq = [(c, c + 1) for c in range(K - 1) if vc[c] == vc[c + 1]]; sa, sb, sx = [], [], []
    for a, b in seq:
        e = np.concatenate([np.where(ch == a)[0][-4:], np.where(ch == b)[0][:4]]); X = anch(C[e], R[e], np.full(len(e), step[0] / s0[a])).reshape(-1, 3); sa += [a] * len(X); sb += [b] * len(X); sx.append(X)
    sa, sb, sx = np.array(sa), np.array(sb), np.concatenate(sx); n = len(q); ii, jj = np.repeat(ci, 4), np.repeat(cj, 4); fi, fj = Xi.reshape(-1, 3), Xj.reshape(-1, 3); ww = np.sqrt(np.minimum(w, 200) / 100)
    # measured in the stretches' OWN size (divided by the scale of the pair), with a weak pull of every scale to its start: else the
    # cheapest way to make wrong links agree is to shrink the hall (seen in the synthetic test: scales fell to 0.3)
    raw = lambda p: (to(p, fi, ii) - to(p, fj, jj)).reshape(n, 12) / np.exp((p[7 * ci] + p[7 * cj]) / 2)[:, None] / u / 2
    SEQW = float(E_('CHUNK_SEQ_W', '1.5'))
    SCW = float(E_('CHUNK_SCALE_W', '8')); nr = n * 12 + len(sa) * 3 + K + 7; Sp = lil_matrix((nr, 7 * K), dtype=np.int8)
    for k in range(n):
        for c in (ci[k], cj[k]): Sp[k * 12:k * 12 + 12, 7 * c:7 * c + 7] = 1
    for k in range(len(sa)):
        for c in (sa[k], sb[k]): Sp[n * 12 + 3 * k:n * 12 + 3 * k + 3, 7 * c:7 * c + 7] = 1
    for c in range(K): Sp[n * 12 + 3 * len(sa) + c, 7 * c] = 1
    ref = int(np.bincount(ci[vc[ci] == 0]).argmax()); Sp[nr - 7:, 7 * ref:7 * ref + 7] = 1; p = np.zeros(7 * K)
    for lim in [float(x) for x in E_('CHUNK_GNC', '40,25,15,10,6,4,2.5,1.5,1').split(',')]:     # from "everything counts" to "only what agrees within a step"
        for _ in range(4):
            g = (lim ** 2 / (lim ** 2 + (raw(p) ** 2).sum(1)))[:, None] * ww[:, None]             # Geman-McClure weights
            f = lambda p: np.concatenate([(raw(p) * g).ravel(), (SEQW * (to(p, sx, sa) - to(p, sx, sb)) / np.exp((p[7 * sa] + p[7 * sb]) / 2)[:, None] / u).ravel(), SCW * p[::7], 100 * p[7 * ref:7 * ref + 7]])
            p = least_squares(f, p, jac_sparsity=Sp, method='trf', max_nfev=8, x_scale='jac').x
    e = np.sqrt((raw(p) ** 2).sum(1)); ok = e < 2.5; P = p.reshape(K, 7)
    sg = np.linalg.norm(to(p, sx, sa) - to(p, sx, sb), axis=1) / u; bend = [round(float(np.median(sg[(sa == a)])), 2) for a, _ in seq]
    # every frame: its own stretch's similarity, blended into the neighbour's towards the seam
    idx = np.arange(len(names)); Cn, Rn = np.zeros_like(C), np.zeros_like(R); cen = np.array([idx[ch == c].mean() for c in range(K)])
    for i in idx:
        c = ch[i]; o = c + 1 if i > cen[c] else c - 1; a = abs(i - cen[c]) / abs(cen[o] - cen[c]) if 0 <= o < K and vc[o] == vc[c] else 0.0
        o = o if a else c; x = C[i][None]; Cn[i] = (1 - a) * to(p, x, np.array([c]))[0] + a * to(p, x, np.array([o]))[0]
        M = (1 - a) * rv(P[c, 1:4]) @ Rg[c] @ R[i] + a * rv(P[o, 1:4]) @ Rg[o] @ R[i]; U, _, Vt = np.linalg.svd(M); Rn[i] = U @ Vt
    pas = np.array([abs(a - b) > 2 or vc[a] != vc[b] for a, b in zip(ci, cj)]); deg = np.bincount(ci[ok], minlength=K) + np.bincount(cj[ok], minlength=K)
    rep = dict(frames=len(names), stretches=int(K), located=len(L), agree=int(ok.sum()), agree_share=round(float(ok.mean()), 3), between_passes=int(pas.sum()), between_passes_agree=int((ok & pas).sum()),
               misfit_steps=round(float(np.median(e[ok])), 2), links_per_stretch=deg.tolist(), seam_steps=bend, scale=[round(float(x), 3) for x in np.exp(P[:, 0])], moved_steps=[round(float(np.linalg.norm(x)), 1) for x in P[:, 4:7]])
    json.dump(rep, open(out / 'chunk_report.json', 'w'), indent=1); print('CHUNKS', json.dumps(rep), flush=True)
    np.savez_compressed(out / 'prior_chunks.npz', names=np.array(names), R=Rn, C=Cn, group=vid); return rep


if __name__ == '__main__':
    if sys.argv[1] == 'locate': o = Path(sys.argv[3]); o.mkdir(parents=True, exist_ok=True); locate(Path(sys.argv[2]), o, sys.argv[4:])
    else: solve(Path(sys.argv[2]), sys.argv[3:])
