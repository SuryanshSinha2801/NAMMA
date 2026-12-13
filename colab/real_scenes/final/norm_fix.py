"""One world for a building made of rooms (13 Dec, "Add a room", docs/ROOMS_PLAN.md).

gsplat's Parser(normalize=True) re-centres, re-scales and re-orients the world from whatever cameras and points are in
sparse/0. A building grown room by room keeps its splats in room 1's frame, but its sparse model gains cameras with every
room, so a fresh Parser would compute a different frame and every tool (training, mesh, tour spots, places) would be off.
An add-a-room output therefore carries <run>/norm.json: the raw COLMAP -> splat world transform its splats are in. Tools
call fix(p, run) after building a Parser (or norm_of(run) on their own cameras); without norm.json nothing changes."""
import json, os
import numpy as np


def norm_of(run):
    f = os.path.join(run, 'norm.json')
    return np.array(json.load(open(f))['transform'], np.float64) if os.path.exists(f) else None


def save(run, T):
    json.dump(dict(transform=np.asarray(T, np.float64).tolist(),
                   note='raw COLMAP world -> the splat world of full/model.ply (room 1 of an add-a-room chain)'),
              open(os.path.join(run, 'norm.json'), 'w'), indent=1)


def _cams(T, C):
    """gsplat datasets/normalize.py transform_cameras (v1.5.3), copied: T on the left, rotations made orthonormal again."""
    C = np.einsum('nij, ki -> nkj', C, T)
    s = np.linalg.norm(C[:, 0, :3], axis=1); C[:, :3, :3] = C[:, :3, :3] / s[:, None, None]
    return C


def _pts(T, P):
    return P @ T[:3, :3].T + T[:3, 3]


def fix(p, run):
    """A gsplat Parser built on <run>: moved into the frame of <run>/norm.json when there is one."""
    Tn = norm_of(run)
    if Tn is None: return p
    C = Tn @ np.linalg.inv(p.transform)                                    # Parser's frame -> the stored frame
    p.camtoworlds = _cams(C, p.camtoworlds); p.points = _pts(C, p.points).astype(p.points.dtype); p.transform = Tn
    loc = p.camtoworlds[:, :3, 3]; p.scene_scale = float(np.max(np.linalg.norm(loc - loc.mean(0), axis=1)))   # as Parser does
    return p


def fix_raw(run, C_raw, P_raw):
    """Raw COLMAP cameras/points -> the stored frame (None when the run has no norm.json)."""
    Tn = norm_of(run)
    if Tn is None: return None
    return _cams(Tn, C_raw), _pts(Tn, P_raw).astype(np.float32)
