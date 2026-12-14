"""Where is this phone picture? hloc localisation against a run's own camera-solve map (14 Dec), for the AR page's look-around lock.

The method is hloc's own (cvg/Hierarchical-Localization, Apache-2.0), the one benchmarked at 95.7 % of pictures within 5 cm / 5 deg
on 7-Scenes and 11 cm median on Cambridge (ACE paper Table 1, GLACE Table 4); CMU OpenFLAME runs the same server behind a WebXR
page (7.2 cm median). Nothing new here: the run's map as it is, then
  global descriptor (NetVLAD, or MegaLoc, whichever the run used) -> top-k look-alike map frames
  -> ALIKED-n16 keypoints + LightGlue matches to those frames -> 2D-3D -> PnP + RANSAC + refinement (hloc QueryLocalizer).
The pose comes back in the tour's room coordinates (metres, y up, floor 0): the same transform make_tour.plan() applies
(gsplat's normalisation, norm.json, level.json, camera height 1.35 m), recovered as one similarity from the map's cameras.

Needs the run's results folder: sparse/0, sfm_work/{feats-aliked-n16.h5, global-feats-*.h5}, full/level.json (+ norm.json for
room chains), and gsplat's examples/datasets/normalize.py (EXAMPLES dir).
  python hloc_locate.py <run folder> <gsplat examples dir> --test 40     # held-out check: each tested frame and its neighbours
                                                                          # are left out of retrieval; error vs its solved pose
"""
import json, os, shutil, sys, tempfile, time
import numpy as np
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__)); FINAL = os.path.join(HERE, '..', '..', 'colab', 'real_scenes', 'final')
sys.path.insert(0, FINAL)


def _cache_models():
    """hloc loads its networks inside every main(); keep one of each (same conf -> same object) so a query costs only inference."""
    from hloc import extract_features, match_features
    for mod in (extract_features, match_features):
        orig = mod.dynamic_load
        if getattr(orig, '_cached', False): continue
        store = {}
        def dl(root, name, _orig=orig, _store=store):
            cls = _orig(root, name)
            def make(conf):
                k = (name, json.dumps(conf, sort_keys=True, default=str))
                if k not in _store: _store[k] = cls(conf)
                return _store[k]
            return make
        dl._cached = True; mod.dynamic_load = dl


def umeyama(a, b):
    """Similarity (s, R, t) with b ~ s R a + t (least squares)."""
    ma, mb = a.mean(0), b.mean(0); A, B = a - ma, b - mb
    U, S, Vt = np.linalg.svd(B.T @ A / len(a)); D = np.eye(3); D[2, 2] = np.sign(np.linalg.det(U @ Vt))
    R = U @ D @ Vt; s = float(np.trace(np.diag(S) @ D) / (A ** 2).sum() * len(a)); return s, R, mb - s * R @ ma


def qvec2R(q):
    w, x, y, z = q
    return np.array([[1 - 2 * y * y - 2 * z * z, 2 * x * y - 2 * w * z, 2 * z * x + 2 * w * y], [2 * x * y + 2 * w * z, 1 - 2 * x * x - 2 * z * z, 2 * y * z - 2 * w * x],
                     [2 * z * x - 2 * w * y, 2 * y * z + 2 * w * x, 1 - 2 * x * x - 2 * y * y]])


def room_similarity(run, examples):
    """(s, R, t, report): room = s R raw + t, raw = the COLMAP map's world. Same chain as make_tour.plan()."""
    import make_tour
    from thin_model import read_model
    sparse = f'{run}/sparse/0'
    C, _ = make_tour.colmap_cameras(sparse, examples)                            # gsplat-normalised c2w, frames in name order
    _, ims, _ = read_model(sparse); raw = []
    for i in sorted(ims, key=lambda i: ims[i]['name']):
        w, x, y, z, *tv = ims[i]['qt']; Rw = qvec2R((w, x, y, z)); raw.append(-Rw.T @ np.array(tv))
    raw = np.array(raw); M = np.array(json.load(open(f'{run}/full/level.json'))['matrix']); Rl, tl = M[:3, :3], M[:3, 3]
    s_m = float(1.35 / max(np.median(C[:, :3, 3] @ Rl[1] + tl[1]), 1e-6))
    room = (C[:, :3, 3] @ Rl.T + tl) * s_m
    s, R, t = umeyama(raw, room); res = np.linalg.norm((raw @ R.T) * s + t - room, axis=1)
    return s, R, t, dict(metres_per_unit=round(s_m, 4), fit_residual_max_m=float(res.max()), cameras=len(raw))


class HlocLocator:
    def __init__(self, run, examples, top_k=8, min_inliers=40, device=None):
        import pycolmap, torch
        from hloc import extract_features, match_features
        from hloc.localize_sfm import QueryLocalizer
        _cache_models()
        self.run, self.k, self.min_inl = Path(run), top_k, min_inliers
        self.dev = device or ('cuda' if torch.cuda.is_available() else 'cpu')
        self.fc, self.mc = extract_features.confs['aliked-n16'], match_features.confs['aliked+lightglue']
        work = self.run / 'sfm_work'; self.db_feats = work / f"{self.fc['output']}.h5"
        g = next((n for n in ('netvlad', 'megaloc') if (work / f"{extract_features.confs[n]['output']}.h5").exists()), None)
        assert self.db_feats.exists(), f'no {self.db_feats.name} in sfm_work'
        assert g, 'no global descriptors (global-feats-netvlad.h5 / -megaloc.h5) in sfm_work'
        self.gc = extract_features.confs[g]; self.db_glob = work / f"{self.gc['output']}.h5"; self.gname = g
        self.rec = pycolmap.Reconstruction(str(self.run / 'sparse' / '0'))
        self.name_to_id = {im.name: i for i, im in self.rec.images.items()}
        self.loc = QueryLocalizer(self.rec, {'estimation': {'ransac': {'max_error': 12}}})
        self.s, self.R, self.t, self.info = room_similarity(str(self.run), examples)
        self.info.update(retrieval=g, top_k=top_k, min_inliers=min_inliers, map_images=len(self.name_to_id), device=self.dev)
        self.tmp = Path(tempfile.mkdtemp(prefix='hloc_q_'))

    def raw_pose(self, img_path, K, exclude=()):
        """cam_from_world (4x4, map world) and inliers, or (None, inliers)."""
        import pycolmap
        from hloc import extract_features, match_features, pairs_from_retrieval
        from hloc.localize_sfm import pose_from_cluster
        q = self.tmp / 'q'; shutil.rmtree(q, ignore_errors=True); q.mkdir(parents=True)
        name = 'query.jpg'; shutil.copy(img_path, q / name)
        qf, qg, pr, qm = q / 'f.h5', q / 'g.h5', q / 'pairs.txt', q / 'm.h5'
        extract_features.main(self.fc, q, feature_path=qf, image_list=[name], overwrite=True)
        extract_features.main(self.gc, q, feature_path=qg, image_list=[name], overwrite=True)
        db = [n for n in self.name_to_id if n not in exclude]
        pairs_from_retrieval.main(qg, pr, num_matched=self.k, db_descriptors=self.db_glob, query_list=[name], db_list=db)
        match_features.main(self.mc, pr, features=qf, matches=qm, features_ref=self.db_feats, overwrite=True)
        ids = [self.name_to_id[l.split()[1]] for l in open(pr) if len(l.split()) == 2 and l.split()[1] in self.name_to_id]
        from PIL import Image
        w, h = Image.open(q / name).size
        cam = pycolmap.Camera(model='PINHOLE', width=w, height=h, params=[K[0][0], K[1][1], K[0][2], K[1][2]])
        r, _ = pose_from_cluster(self.loc, name, cam, ids, qf, qm)
        if r is None: return None, 0
        n = int(r['num_inliers']); M = np.eye(4); M[:3] = np.asarray(r['cam_from_world'].matrix())
        return (M if n >= self.min_inl else None), n

    def to_room(self, cfw):
        """cam_from_world in the map -> T_w2c in room metres (OpenCV camera axes, like serve_ar.py's other locator)."""
        c2w = np.linalg.inv(cfw); Rr = self.R @ c2w[:3, :3]; c = self.s * self.R @ c2w[:3, 3] + self.t
        T = np.eye(4); T[:3, :3] = Rr.T; T[:3, 3] = -Rr.T @ c; return T

    def locate(self, img, K):
        """serve_ar.py's interface: RGB array + 3x3 K -> T_w2c (room metres) or None."""
        from PIL import Image
        p = self.tmp / 'in.jpg'; Image.fromarray(img).save(p, quality=95)
        cfw, n = self.raw_pose(p, K); self.last_inliers = n
        return None if cfw is None else self.to_room(cfw)


def held_out_test(L, n=40, gap=3):
    """Each tested map frame (evenly spread) is localised with itself and its +-gap neighbours left out of retrieval.
    Error = position (m, room) and angle (deg) against its own solved pose. (Its own 3D points stay in the map: mildly optimistic.)"""
    names = sorted(L.name_to_id); pick = np.linspace(0, len(names) - 1, min(n, len(names))).astype(int); out = []
    for i in pick:
        nm = names[i]; im = L.rec.images[L.name_to_id[nm]]; cam = L.rec.cameras[im.camera_id]
        K = cam.calibration_matrix(); ex = set(names[max(0, i - gap):i + gap + 1])
        t0 = time.time(); cfw, inl = L.raw_pose(L.run / 'images' / nm, K, exclude=ex); dt = time.time() - t0
        g = im.cam_from_world; g = g() if callable(g) else g; G = np.eye(4); G[:3] = np.asarray(g.matrix())
        if cfw is None: out.append(dict(frame=nm, ok=False, inliers=inl, s=round(dt, 2))); continue
        A, B = np.linalg.inv(L.to_room(cfw)), np.linalg.inv(L.to_room(G))
        dp = float(np.linalg.norm(A[:3, 3] - B[:3, 3])); da = float(np.degrees(np.arccos(np.clip((np.trace(A[:3, :3].T @ B[:3, :3]) - 1) / 2, -1, 1))))
        out.append(dict(frame=nm, ok=True, inliers=inl, cm=round(dp * 100, 1), deg=round(da, 2), s=round(dt, 2)))
    ok = [o for o in out if o['ok']]; cm = np.array([o['cm'] for o in ok]); dg = np.array([o['deg'] for o in ok])
    rep = dict(tested=len(out), located=len(ok), within_5cm_5deg=int(((cm <= 5) & (dg <= 5)).sum()), within_10cm_5deg=int(((cm <= 10) & (dg <= 5)).sum()),
               median_cm=round(float(np.median(cm)), 1) if len(cm) else None, p90_cm=round(float(np.percentile(cm, 90)), 1) if len(cm) else None,
               median_deg=round(float(np.median(dg)), 2) if len(dg) else None, seconds_median=round(float(np.median([o['s'] for o in out])), 2), rows=out)
    return rep


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument('run'); ap.add_argument('examples'); ap.add_argument('--test', type=int, default=40); ap.add_argument('--out')
    a = ap.parse_args(); t0 = time.time(); L = HlocLocator(a.run, a.examples)
    print('MAP', json.dumps(L.info), 'ready in', round(time.time() - t0, 1), 's', flush=True)
    rep = held_out_test(L, a.test); rep['map'] = L.info
    print('HLOC TEST', json.dumps({k: v for k, v in rep.items() if k != 'rows'}), flush=True)
    if a.out: json.dump(rep, open(a.out, 'w'), indent=1)
