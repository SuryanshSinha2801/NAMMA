"""Flat mirrors in a splat model (15 Dec, owner: "in 3dgs people get inside it and the 3dgs is bad there in mirror. marking with
the edit tool is fine").

Plain 3DGS explains a mirror as a second, blurry room BEHIND the glass (it has no notion of reflection), so the walker can step
"into" it and it looks bad. The published fix (MirrorGaussian, ECCV 2024; Mirror-3DGS, VCIP 2024) is: the picture in a flat
mirror is the real room mirrored across the mirror's plane. Here that idea is baked into the plain splats, so every viewer shows
it with no new renderer:
  1. the admin marks the mirror's corners in the tour (on its frame, which sits on the wall),
  2. the splats behind the glass that only the mirror shows (the learned fake room) are removed,
  3. a mirrored copy of the real room's splats is put there: positions, shapes (covariance M S M) and view-dependent colour
     (spherical harmonics, c'(d) = c(M d)) all mirrored, so it changes with the viewing angle as a real reflection does,
  4. the glass becomes solid in the collision (final/collide.py), so nobody walks into it.
Limits: flat mirrors only; objects that the walk never filmed are not in the reflection either; in a joined building the space
behind a mirror wall belongs to the next room, so `depth` must stop at the wall's far side (default 0.6 x the room's depth seen in
front of the mirror, at most 6 m).

Splat dict as final/patch_ply.read_ply (numpy or torch): means (N,3), quats (N,4, w x y z), scales (N,3, log), opacities (N,),
sh0 (N,1,3), shN (N,K,3). SH order and signs as 3DGS (the tour's viewer)."""
import numpy as np

C1 = 0.4886025119029199
C2 = [1.0925484305920792, -1.0925484305920792, 0.31539156525252005, -1.0925484305920792, 0.5462742152960396]
C3 = [-0.5900435899266435, 2.890611442640554, -0.4570457994644658, 0.3731763325901154, -0.4570457994644658,
      1.445305721320277, -0.5900435899266435]


def sh_basis(d):
    """3DGS real SH basis, degrees 1-3 (15 functions, the f_rest order) at unit directions d (n,3)."""
    x, y, z = d[:, 0], d[:, 1], d[:, 2]; xx, yy, zz = x * x, y * y, z * z
    return np.stack([-C1 * y, C1 * z, -C1 * x,
                     C2[0] * x * y, C2[1] * y * z, C2[2] * (2 * zz - xx - yy), C2[3] * x * z, C2[4] * (xx - yy),
                     C3[0] * y * (3 * xx - yy), C3[1] * x * y * z, C3[2] * y * (4 * zz - xx - yy), C3[3] * z * (2 * zz - 3 * xx - 3 * yy),
                     C3[4] * x * (4 * zz - xx - yy), C3[5] * z * (xx - yy), C3[6] * x * (xx - 3 * yy)], 1)


def sh_matrix(M, K=15, n=2000, seed=0):
    """W (K,K) with shN' = W @ shN giving c'(d) = c(M d) for an orthogonal M (exact: each SH degree is closed under rotations
    and reflections, so the least-squares fit has zero residual)."""
    d = np.random.default_rng(seed).normal(size=(n, 3)); d /= np.linalg.norm(d, axis=1, keepdims=True)
    Y, YM = sh_basis(d)[:, :K], sh_basis(d @ M.T)[:, :K]
    return np.linalg.lstsq(Y, YM, rcond=None)[0].T


def quat_to_mat(q):
    q = q / np.linalg.norm(q, axis=1, keepdims=True); w, x, y, z = q.T
    return np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y),
                     2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x),
                     2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], 1).reshape(-1, 3, 3)


def mat_to_quat(R):
    """Proper rotations (N,3,3) -> unit quaternions (N,4) w x y z (Shepperd's method: stable in every case)."""
    t = np.trace(R, axis1=1, axis2=2); q = np.zeros((len(R), 4)); m0 = t > 0
    s = np.sqrt(t[m0] + 1) * 2
    q[m0] = np.stack([0.25 * s, (R[m0, 2, 1] - R[m0, 1, 2]) / s, (R[m0, 0, 2] - R[m0, 2, 0]) / s, (R[m0, 1, 0] - R[m0, 0, 1]) / s], 1)
    big = np.argmax(np.stack([R[:, 0, 0], R[:, 1, 1], R[:, 2, 2]], 1), 1)
    for i, (a, b, c) in enumerate(((0, 1, 2), (1, 2, 0), (2, 0, 1))):
        m = ~m0 & (big == i)
        if not m.any(): continue
        s = np.sqrt(np.maximum(1 + R[m, a, a] - R[m, b, b] - R[m, c, c], 1e-12)) * 2
        q[m, 0] = (R[m, c, b] - R[m, b, c]) / s; q[m, 1 + a] = 0.25 * s
        q[m, 1 + b] = (R[m, a, b] + R[m, b, a]) / s; q[m, 1 + c] = (R[m, a, c] + R[m, c, a]) / s
    return q / np.linalg.norm(q, axis=1, keepdims=True)


def frame(corners, inside):
    """The mirror from its marked corners (3+ points on its frame) and a point on the room side (where the admin stood):
    centre c, unit normal n (towards the room), in-plane axes u, v and the corners in (u, v), ordered around the centre."""
    P = np.asarray(corners, float); c = P.mean(0); _, _, Vt = np.linalg.svd(P - c); n = Vt[2]
    if np.dot(np.asarray(inside, float) - c, n) < 0: n = -n
    u = Vt[0]; v = np.cross(n, u); uv = np.stack([(P - c) @ u, (P - c) @ v], 1)
    uv = uv[np.argsort(np.arctan2(uv[:, 1], uv[:, 0]))]
    return dict(c=c, n=n, u=u, v=v, poly=uv, M=np.eye(3) - 2 * np.outer(n, n))


def _in_poly(q, poly, grow):
    """Inside the convex polygon `poly` (ordered, counter-clockwise) grown outward by `grow` (per point)."""
    ok = np.ones(len(q), bool)
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]; e = b - a; L = np.hypot(*e) or 1.0
        out = ((q[:, 0] - a[0]) * e[1] - (q[:, 1] - a[1]) * e[0]) / L                     # > 0 = outside this edge
        ok &= out <= grow
    return ok


def seen_through(X, m, depth, spread=2.75, skin=0.03):
    """Points behind the glass that are visible only through it: behind the plane (skin .. depth) and inside the mirror's
    outline grown by |distance| x spread (rays through the glass at up to ~70 degrees from its normal, tan 70 = 2.75)."""
    d = (X - m['c']) @ m['n']; q = np.stack([(X - m['c']) @ m['u'], (X - m['c']) @ m['v']], 1)
    return (d < -skin) & (d > -depth) & _in_poly(q, m['poly'], -d * spread)


def seen_by(X, m, cams, depth, skin=0.03, grow=0.05, walked=3.0, chunk=200000):
    """Points behind the glass that the FILMED cameras could only have seen through it (16 Dec). The 70-degree cone of
    `seen_through` took a 6 m wide band at 1 m behind a 0.9 m mirror (proof run of 15 Dec: 26 % of a room's splats), most of it
    real. Here a point counts only if (1) it is behind the plane (skin .. depth), (2) the straight line from at least one filmed
    camera position on the room side passes through the glass's outline (grown by `grow` m) on its way to the point, and
    (3) nobody filmed that space from its own side: no camera position behind the plane within `walked` m of it (so the next
    room of a joined building, or the far side of a free-standing mirror, stays). cams: (n, 3) camera positions, tour metres.
    With no camera on the room side it falls back to a 45-degree cone."""
    X = np.asarray(X, float); cams = np.asarray(cams, float).reshape(-1, 3)
    d = (X - m['c']) @ m['n']; out = np.zeros(len(X), bool); cand = np.where((d < -skin) & (d > -depth))[0]
    if not len(cand): return out
    dc = (cams - m['c']) @ m['n'] if len(cams) else np.zeros(0); front, back = cams[dc > skin], cams[dc < -skin]
    if not len(front): out[cand] = seen_through(X[cand], m, depth, spread=1.0, skin=skin); return out
    fd = (front - m['c']) @ m['n']; fuv = np.stack([(front - m['c']) @ m['u'], (front - m['c']) @ m['v']], 1)
    for i in range(0, len(cand), chunk):
        k = cand[i:i + chunk]; xd = d[k]; xuv = np.stack([(X[k] - m['c']) @ m['u'], (X[k] - m['c']) @ m['v']], 1); hit = np.zeros(len(k), bool)
        for j in range(len(front)):
            todo = ~hit
            if not todo.any(): break
            t = fd[j] / (fd[j] - xd[todo])                                                # where the line camera -> point meets the plane
            hit[todo] = _in_poly(fuv[j] + t[:, None] * (xuv[todo] - fuv[j]), m['poly'], grow)
        if len(back) and hit.any():                                                       # filmed from its own side: real, it stays
            h = np.where(hit)[0]; P = X[k[h]]
            near = np.zeros(len(h), bool)
            for b in back: near |= ((P - b) ** 2).sum(1) < walked * walked
            hit[h[near]] = False
        out[k] = hit
    return out


def on_glass(X, m, skin=0.03, inset=0.03):
    """Splats lying on the glass itself, inside the outline (the frame excluded by `inset`)."""
    d = (X - m['c']) @ m['n']; q = np.stack([(X - m['c']) @ m['u'], (X - m['c']) @ m['v']], 1)
    return (np.abs(d) <= skin) & _in_poly(q, m['poly'], -inset)


def reflect(s, m, keep):
    """The splats `keep` (mask) mirrored across the plane of m (dict of numpy arrays, same keys as s)."""
    M = m['M']; X = s['means'][keep]; d = (X - m['c']) @ m['n']
    R = quat_to_mat(s['quats'][keep]); F = np.diag([1.0, 1.0, -1.0])
    W = sh_matrix(M, s['shN'].shape[1]) if s['shN'].shape[1] else None
    return dict(means=X - 2 * d[:, None] * m['n'], quats=mat_to_quat(M @ R @ F), scales=s['scales'][keep], opacities=s['opacities'][keep],
                sh0=s['sh0'][keep], shN=np.einsum('ij,njc->nic', W, s['shN'][keep]) if W is not None else s['shN'][keep])


def bake(s, mirrors, depth=None, spread=2.75, with_index=False, min_alpha=0.02):
    """s: splat dict (numpy). mirrors: [dict(corners=[[x,y,z]...], inside=[x,y,z])]. -> (new splat dict, report). For each mirror:
    the splats seen only through it (and those on the glass) go; the real room's splats whose mirror image falls in that space
    are added, mirrored (only those not almost invisible: opacity above `min_alpha`). with_index: also the source row of every
    output splat (a mirrored one points at the splat it copies), so other columns of a file can follow."""
    s = {k: np.asarray(v) for k, v in s.items()}; rep = []; idx = np.arange(len(s['means']))
    for mk in mirrors:
        m = frame(mk['corners'], mk['inside']); X = s['means']; d = (X - m['c']) @ m['n']
        front = d > 0.03
        D = depth or float(min(6.0, 0.6 * np.percentile(d[front & _in_poly(np.stack([(X - m['c']) @ m['u'], (X - m['c']) @ m['v']], 1), m['poly'], d * spread)], 95))) if front.any() else 3.0
        gone = seen_through(X, m, D, spread) | on_glass(X, m)
        img = X - 2 * d[:, None] * m['n']; src = front & seen_through(img, m, D, spread) & (s['opacities'] > np.log(min_alpha / (1 - min_alpha)))
        new = reflect(s, m, src)
        s = {k: np.concatenate([s[k][~gone], new[k].astype(s[k].dtype)]) for k in s}; idx = np.concatenate([idx[~gone], idx[src]])
        rep.append(dict(depth_m=round(D, 2), removed=int(gone.sum()), mirrored_in=int(src.sum()), width_m=round(float(np.ptp(m['poly'][:, 0])), 2),
                        height_m=round(float(np.ptp(m['poly'][:, 1])), 2)))
    return (s, rep, idx) if with_index else (s, rep)


def bake_ply(src, dst, mirrors, **kw):
    """A 3DGS .ply (float columns: x y z, f_dc_*, f_rest_* channel-major, opacity, scale_*, rot_*; any others are carried along)
    in the same frame as the mirror marks -> the baked .ply. -> report list."""
    from plyfile import PlyData, PlyElement
    v = PlyData.read(src)['vertex'].data; g = lambda *c: np.stack([v[k].astype(np.float64) for k in c], 1)
    rest = sorted([k for k in v.dtype.names if k.startswith('f_rest_')], key=lambda k: int(k[7:])); K = len(rest) // 3
    s = dict(means=g('x', 'y', 'z'), quats=g('rot_0', 'rot_1', 'rot_2', 'rot_3'), scales=g('scale_0', 'scale_1', 'scale_2'),
             opacities=v['opacity'].astype(np.float64), sh0=g('f_dc_0', 'f_dc_1', 'f_dc_2')[:, None, :],
             shN=g(*rest).reshape(len(v), 3, K).transpose(0, 2, 1) if K else np.zeros((len(v), 0, 3)))
    out, rep, idx = bake(s, mirrors, with_index=True, **kw)
    w = v[idx].copy(); put = lambda cols, a: [w.__setitem__(k, a[:, i]) for i, k in enumerate(cols)]
    put(('x', 'y', 'z'), out['means']); put(('rot_0', 'rot_1', 'rot_2', 'rot_3'), out['quats']); put(('scale_0', 'scale_1', 'scale_2'), out['scales'])
    w['opacity'] = out['opacities']; put(('f_dc_0', 'f_dc_1', 'f_dc_2'), out['sh0'][:, 0])
    if K: put(rest, out['shN'].transpose(0, 2, 1).reshape(len(w), -1))
    PlyData([PlyElement.describe(w, 'vertex')]).write(dst)
    return rep


def glass_box(m, floor=None, thick=0.05):
    """The glass as a solid for the collision: the outline (down to the floor when `floor` is given), `thick` deep behind the
    plane. -> (vertices (8,3), faces (12,3)) of a box."""
    P = m['poly']; u0, u1 = P[:, 0].min(), P[:, 0].max(); v0, v1 = P[:, 1].min(), P[:, 1].max()
    pt = lambda a, b, t: m['c'] + a * m['u'] + b * m['v'] - t * m['n']
    if floor is not None:                                            # stretch the box down to the floor along whichever in-plane axis is vertical-ish
        for ax, (lo_, hi_) in (('u', (u0, u1)), ('v', (v0, v1))):
            if abs(m[ax][1]) > 0.7:
                k = (floor - m['c'][1]) / m[ax][1]
                if ax == 'u': u0, u1 = min(u0, k), max(u1, k)
                else: v0, v1 = min(v0, k), max(v1, k)
    V = np.array([pt(a, b, t) for t in (0.0, thick) for a, b in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))])
    F = np.array([[0, 1, 2], [0, 2, 3], [4, 6, 5], [4, 7, 6], [0, 4, 5], [0, 5, 1], [1, 5, 6], [1, 6, 2], [2, 6, 7], [2, 7, 3], [3, 7, 4], [3, 4, 0]])
    return V, F
