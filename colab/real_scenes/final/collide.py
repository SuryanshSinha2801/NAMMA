"""Walk collision you can trust (10 Dec; owner: "it makes invisible boundaries when in real life there is nothing there to stop
me"). Until now make_tour.collision() made a full-height solid box of EVERY side of the drawn floor plan, the "open" sides
included (a doorway, an alcove, a side nobody filmed), took the room mesh as it came (smears and specks in the air are solid)
and nothing checked the result. The rule here: you collide only with what the scan really has, and never where the person
filming walked.

  walls     the plan's walls are drawn from the splats, so they are what a visitor SEES as a wall: they stay solid. But where
            the room mesh itself has that wall, the mesh is the collision and no box is added: a box on the tidied plan line
            stood 12-16 cm in front of the real surface on the live switch room (measured 10 Dec), an invisible step before
            every wall. A box is kept only on the stretches where the mesh has a hole (plain white walls often have none),
            so nobody walks through a wall they can see. Open sides get no box at all.
  walked    the filmed camera path is proof of free space (someone's body went through): every wall box is cut open where
            the walk crosses it, and mesh triangles inside a body-sized tunnel along the walk are removed.
  specks    small pieces of mesh hanging in the air (not on the floor, smaller than a hand span) are removed.
  fence     four sides at the edge of the room box, so nobody falls off the floor slab into the void. Out there nothing is
            drawn either, so this is where the scan ends, not a wall inside the room.
  walk test a body is moved along the filmed path and along the shortest route between every two places; each spot where it
            would be stopped is listed. Zero is the pass mark; the list goes into collision.json and the build log.

Pure numpy / scipy / trimesh, no GPU: tests/v3/test_collide.py. Used by make_tour.collision() (TOUR_COLLISION=plan gives the
old behaviour) and, for a tour that is already published, by `python collide.py <tour dir>` (its collision.glb is taken apart
into slab, old wall boxes and room mesh, and put together again by these rules)."""
import json, os, sys
import numpy as np

RADIUS = 0.25                 # the walker's body (the viewer's capsule and navgrid's body radius)
BODY_LO, BODY_HI = 0.30, 1.60  # what of a standing person can bump into things, above the floor under them
TUBE = 0.35                   # half-width of the tunnel kept free along the filmed walk (the body radius + 10 cm)
DOOR = 0.90                   # width of the opening cut into a wall box where the walk crosses it
EYE = 1.35                    # camera height above the floor (make_tour.plan's scale)
THICK = 0.12                  # wall box thickness
BOUND_THICK = 0.24            # the border of the visitor's area: thicker, it is the only thing between the walker and the outside


# ---- pieces of a mesh
def face_labels(vertices, faces):
    """Connected piece of every face (faces sharing a vertex are one piece) -> (labels per face, number of pieces)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    f = np.asarray(faces, np.int64); n = len(vertices)
    if not len(f): return np.zeros(0, np.int64), 0
    i = np.concatenate([f[:, 0], f[:, 1]]); j = np.concatenate([f[:, 1], f[:, 2]])
    k, lab = connected_components(coo_matrix((np.ones(len(i), bool), (i, j)), shape=(n, n)), directed=False)
    fl = lab[f[:, 0]]; _, fl = np.unique(fl, return_inverse=True)
    return fl, int(fl.max()) + 1


def specks(vertices, faces, floor=0.0, max_size=0.30, max_area=0.05, gap=0.25, labels=None):
    """Mask of faces that belong to a small piece hanging in the air: its largest extent under `max_size` m or its area under
    `max_area` m2, and its lowest point more than `gap` above the floor. A bin on the floor stays; a lamp or a fan (large) stays."""
    V, F = np.asarray(vertices, float), np.asarray(faces, np.int64)
    if not len(F): return np.zeros(0, bool)
    lab, n = labels if labels is not None else face_labels(V, F)
    tri = V[F]; area = 0.5 * np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    lo = np.full((n, 3), np.inf); hi = np.full((n, 3), -np.inf)
    for c in range(3): np.minimum.at(lo, lab, tri[:, c]); np.maximum.at(hi, lab, tri[:, c])
    a = np.bincount(lab, area, n); size = (hi - lo).max(1)
    bad = ((size < max_size) | (a < max_area)) & (lo[:, 1] > floor + gap)
    return bad[lab]


STEP = 0.15                   # what a walker steps over (navgrid.Y_LO); the walker floats 0.2 m above the floor anyway
MIRROR_DEPTH = 6.0            # how far behind a marked mirror the fake room is cut (metres)


def ground_clutter(vertices, faces, floor=0.0, step=STEP):
    """Faces lying wholly within `step` of the floor (15 Dec; owner: "collision on the floor makes the avatar vibrate while
    walking"). The room mesh's own floor is a patchwork 3-15 cm above the flat slab (run 7 and run 19 tours: median 5 cm,
    neighbouring 5 cm cells up to 9-13 cm apart at the 99th percentile), so the walker kept stepping between slab and patches.
    The slab is the floor: these faces go. A step, a sofa, a table is taller than `step` and keeps all its faces that reach above it."""
    V, F = np.asarray(vertices, float), np.asarray(faces, np.int64)
    if not len(F): return np.zeros(0, bool)
    return V[F][:, :, 1].max(1) < floor + step


def jump(path):
    """How far apart two filmed positions in a row may be and still be one walk: 3 m for a walk of keyframes metres apart, down
    to 0.6 m where every filmed position is known (three times their usual step). 16 Dec, the venue: 2,180 positions 0.23 m
    apart, 99 steps of 1.5 to 8.6 m between them (frames dropped for blur, the second video); joined by straight lines they ran
    through the rows of seats, and the walk test tried to walk them."""
    P = np.asarray(path, float).reshape(-1, 3)
    if len(P) < 200: return 3.0                                                            # keyframes (120 at most) or a few points: as before
    st = np.linalg.norm(np.diff(P[:, [0, 2]], axis=0), axis=1); st = st[st > 1e-6]
    return float(np.clip(3 * np.median(st), 0.6, 3.0)) if len(st) else 3.0


def dense(path, step=0.1):
    """The walk sampled every `step` m (a jump, see above, is a new place, not joined)."""
    P = np.asarray(path, float).reshape(-1, 3)
    if len(P) < 2: return P
    out = [P[:1]]; far = jump(P)
    for a, b in zip(P[:-1], P[1:]):
        d = float(np.linalg.norm((b - a)[[0, 2]]))
        if d > far: out.append(b[None]); continue
        k = max(1, int(np.ceil(d / step))); out.append(a + (b - a) * (np.arange(1, k + 1) / k)[:, None])
    return np.concatenate(out)


def tunnel(vertices, faces, path, tube=TUBE, lo=0.15, hi=BODY_HI + 0.15, eye=EYE):   # 0.15 m: what can be stepped over (navgrid.Y_LO)
    """Mask of faces inside the body-sized tunnel along the filmed walk: centre within `tube` m (seen from above) of the walk,
    and between `lo` and `hi` above the floor under the camera (the camera is `eye` above that floor): a little more than
    the body the walk test moves through it."""
    from scipy.spatial import cKDTree
    V, F = np.asarray(vertices, float), np.asarray(faces, np.int64); d = dense(path)
    if not len(F) or not len(d): return np.zeros(len(F), bool)
    c = V[F].mean(1); dist, k = cKDTree(d[:, [0, 2]]).query(c[:, [0, 2]], distance_upper_bound=tube)
    near = np.isfinite(dist); k = np.where(near, k, 0); floor = d[k, 1] - eye
    return near & (c[:, 1] > floor + lo) & (c[:, 1] < floor + hi)


# ---- walls of the plan
def along(seg, pts, reach=0.30, lo=0.4, hi=1.6):
    """Positions (metres from the line's start) of the room-mesh points that lie along a plan line: within `reach` m to
    either side of it (a drawn line is tidied, the real wall can be a hand's width off) and between `lo` and `hi` above the floor."""
    x0, z0, x1, z1 = (float(v) for v in seg); L = float(np.hypot(x1 - x0, z1 - z0))
    if L < 1e-6 or pts is None or not len(pts): return np.zeros(0), L
    u = np.array([x1 - x0, z1 - z0]) / L; d = pts[:, [0, 2]] - [x0, z0]; t = d @ u; s_ = d @ np.array([-u[1], u[0]])
    ok = (np.abs(s_) <= reach) & (t >= 0) & (t <= L) & (pts[:, 1] >= lo) & (pts[:, 1] <= hi)
    return t[ok], L


def support(seg, pts, step=0.2, min_pts=3):
    """How much of a plan line has real surface along it: the share of its `step` m stretches that hold room-mesh points.
    pts = points sampled on the mesh (n, 3)."""
    t, L = along(seg, pts)
    if L < 1e-6: return 0.0
    n = max(1, int(np.ceil(L / step))); return float((np.bincount(np.minimum((t / L * n).astype(int), n - 1), minlength=n) >= min_pts).mean())


def bare_pieces(seg, pts, step=0.1, min_len=0.4, lap=0.15, min_pts=3):
    """The parts of a plan wall where the room mesh has NO surface along it for `min_len` m or more (a body is 0.5 m wide: a
    smaller hole lets nobody through), as sub-segments, each `lap` m longer at both ends so box and mesh overlap. The whole
    wall when there is no mesh; nothing when the mesh has all of it."""
    x0, z0, x1, z1 = (float(v) for v in seg); t, L = along(seg, pts)
    if L < 1e-6: return []
    if not len(t): return [[x0, z0, x1, z1]]
    n = max(1, int(np.ceil(L / step))); w = L / n; on = np.bincount(np.minimum((t / L * n).astype(int), n - 1), minlength=n) >= min_pts
    out = []; i = 0
    while i < n:
        if on[i]: i += 1; continue
        j = i
        while j + 1 < n and not on[j + 1]: j += 1
        a, b = max(0.0, i * w - lap), min(L, (j + 1) * w + lap)
        if (j + 1 - i) * w >= min_len - 1e-9: out.append([x0 + (x1 - x0) * a / L, z0 + (z1 - z0) * a / L, x0 + (x1 - x0) * b / L, z0 + (z1 - z0) * b / L])
        i = j + 1
    return out


def cut_at_walk(seg, path, gap=DOOR, min_len=0.3):
    """A wall line with an opening `gap` m wide wherever the filmed walk crosses it (a person went through there)."""
    x0, z0, x1, z1 = (float(v) for v in seg); A = np.array([x0, z0]); u = np.array([x1 - x0, z1 - z0]); L = float(np.linalg.norm(u))
    if L < 1e-6: return []
    u /= L; nrm = np.array([-u[1], u[0]]); d = dense(path)[:, [0, 2]] if len(path) else np.zeros((0, 2)); cuts = []
    if len(d) > 1:
        s = (d - A) @ nrm; t = (d - A) @ u
        for i in np.nonzero(np.sign(s[:-1]) * np.sign(s[1:]) <= 0)[0]:                       # the walk changes side here
            if abs(s[i] - s[i + 1]) < 1e-9 or np.linalg.norm(d[i + 1] - d[i]) > 1.0: continue
            tc = t[i] + (t[i + 1] - t[i]) * s[i] / (s[i] - s[i + 1])
            if -gap / 2 < tc < L + gap / 2: cuts.append((tc - gap / 2, tc + gap / 2))
    keep = [(0.0, L)]
    for a, b in cuts:
        keep = [p for k0, k1 in keep for p in ((k0, min(k1, a)), (max(k0, b), k1)) if p[1] - p[0] >= min_len]
    return [[*(A + u * a), *(A + u * b)] for a, b in keep]


def wall_box(seg, height, thick=THICK):
    import trimesh
    x0, z0, x1, z1 = (float(v) for v in seg); L = float(np.hypot(x1 - x0, z1 - z0)); u = np.array([x1 - x0, z1 - z0]) / L
    T = np.eye(4); T[[0, 2], 0] = u; T[[0, 2], 2] = [-u[1], u[0]]; T[0, 3], T[1, 3], T[2, 3] = (x0 + x1) / 2, height / 2, (z0 + z1) / 2
    return trimesh.creation.box(extents=(L, height, thick), transform=T)


def ear_clip(P):
    """Triangles [[i, j, k], ...] over a simple closed outline (n, 2), by ear clipping (either way round)."""
    P = np.asarray(P, float); n = len(P)
    if n < 3: return []
    idx = list(range(n)); area = 0.5 * np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])
    if area < 0: idx.reverse()
    cr = lambda a, b, c: (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]); out = []; guard = 0
    while len(idx) > 3 and guard < 10 * n:
        guard += 1; done = False
        for q in range(len(idx)):
            i, j, k = idx[q - 1], idx[q], idx[(q + 1) % len(idx)]; a, b, c = P[i], P[j], P[k]
            if cr(a, b, c) <= 1e-12: continue                                               # not a corner that sticks out
            if any(cr(a, b, P[m]) >= -1e-12 and cr(b, c, P[m]) >= -1e-12 and cr(c, a, P[m]) >= -1e-12 for m in idx if m not in (i, j, k)): continue
            out.append([i, j, k]); idx.pop(q); done = True; break
        if not done: idx.pop(0)                                                            # a flat or folded bit: drop a corner and go on
    if len(idx) == 3: out.append(idx)
    return out


def prism(poly, top, floor=0.0):
    """A thing standing in the room as a closed shape: its outline (n, 2) in room metres from `floor` up to `top`, with a lid
    (someone who jumps onto a table lands on it). Flat straight sides: nothing bulges. `top`: one height, or one per corner (a ramp,
    a floor that leans)."""
    import trimesh
    P = np.asarray(poly, float); n = len(P)
    V = np.r_[np.c_[P[:, 0], np.full(n, floor), P[:, 1]], np.c_[P[:, 0], np.broadcast_to(np.asarray(top, float), n), P[:, 1]]]
    F = [[i, (i + 1) % n, n + (i + 1) % n] for i in range(n)] + [[i, n + (i + 1) % n, n + i] for i in range(n)] + [[n + a, n + b, n + c] for a, b, c in ear_clip(P)]
    return trimesh.Trimesh(V, np.array(F, np.int64), process=False)


def extrude(profile, line, base=0.0):
    """A section pushed along a line (17 Dec: a row of seats, which no upright outline describes: the back leans over the legs).
    `profile`: closed [[t, y], ...], t metres to the left of the line's direction in (x, z), y metres above `base`; `line`:
    [x0, z0, x1, z1]; `base`: the floor under it, one height or one for each end of the line."""
    import trimesh
    Q = np.asarray(profile, float); n = len(Q); a, b = np.asarray(line[:2], float), np.asarray(line[2:], float); e = (b - a) / np.linalg.norm(b - a)
    t = np.array([-e[1], e[0]]); b0, b1 = np.broadcast_to(np.asarray(base, float), 2)
    V = np.concatenate([np.c_[(p + Q[:, :1] * t)[:, 0], y0 + Q[:, 1], (p + Q[:, :1] * t)[:, 1]] for p, y0 in ((a, b0), (b, b1))])
    cap = ear_clip(Q); F = [[i, (i + 1) % n, n + (i + 1) % n] for i in range(n)] + [[i, n + (i + 1) % n, n + i] for i in range(n)]
    F += [[i, j, k] for i, j, k in cap] + [[n + i, n + k, n + j] for i, j, k in cap]
    return trimesh.Trimesh(V, np.array(F, np.int64), process=False)


def outside(segs, outline, off, more=0.0):
    """Each side of a closed outline moved `off` m outwards (and `more` m longer at both ends): a wall box on the result has its
    face on the line, not its middle (measured shapes are the faces of the walls as seen)."""
    P = np.asarray(outline, float); way = np.sign(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])); out = []
    for s in segs:
        a, b = np.array(s[:2], float), np.array(s[2:], float); e = (b - a) / max(np.linalg.norm(b - a), 1e-9); n = way * np.array([e[1], -e[0]]) * off
        out.append([*(a - e * more + n), *(b + e * more + n)])
    return out


def shape(poly, cells, floor=0.0):
    """A thing standing in the room in its own shape (16 Dec, owner: boxes are "not correct ... it should depend on shape of the
    objects"): its outline (n, 2) as its sides, each side as high as the thing is there, and on top its own height in every 5 cm
    cell (`cells`: x0, z0, res, h[i][j] metres above the floor, 0 outside), with the step between two cells of different height.
    Someone who jumps onto a sofa lands on its seat, not on a lid at the height of its back."""
    import trimesh
    P = np.asarray(poly, float); n = len(P); H = np.asarray(cells['h'], float); r = float(cells['res']); x0, z0 = float(cells['x0']), float(cells['z0'])
    ni, nj = H.shape; V, F = [], []
    def quad(a, b, c, d): k = len(V); V.extend([a, b, c, d]); F.extend([[k, k + 1, k + 2], [k, k + 2, k + 3]])
    def at(p):                                                                             # the thing's height at a point of its outline: the nearest cell of it
        i, j = int(np.clip((p[0] - x0) / r, 0, ni - 1)), int(np.clip((p[1] - z0) / r, 0, nj - 1))
        if H[i, j] > 0: return float(H[i, j])
        w = H[max(i - 2, 0):i + 3, max(j - 2, 0):j + 3]; return float(w[w > 0].max()) if (w > 0).any() else float(H.max())
    hv = [at(p) for p in P]
    for k in range(n):                                                                     # the sides
        a, b = P[k], P[(k + 1) % n]; quad([a[0], floor, a[1]], [b[0], floor, b[1]], [b[0], hv[(k + 1) % n], b[1]], [a[0], hv[k], a[1]])
    for i in range(ni):                                                                    # the top: runs of cells of one height along z
        j = 0
        while j < nj:
            h = H[i, j]
            if h <= 0: j += 1; continue
            e = j
            while e + 1 < nj and abs(H[i, e + 1] - h) < 1e-6: e += 1
            xa, xb, za, zb = x0 + i * r, x0 + (i + 1) * r, z0 + j * r, z0 + (e + 1) * r; quad([xa, h, za], [xb, h, za], [xb, h, zb], [xa, h, zb]); j = e + 1
    for i in range(ni):                                                                    # the steps between cells of different height (and down
        for j in range(nj):                                                                # to the floor at the edge of the cells)
            h = H[i, j]
            if h <= 0: continue
            for di, dj in ((1, 0), (0, 1), (-1, 0), (0, -1)):
                a_, b_ = i + di, j + dj; g = H[a_, b_] if 0 <= a_ < ni and 0 <= b_ < nj else 0.0
                if h - g < 0.04: continue
                lo_ = max(g, floor)
                if di: xs = x0 + (i + (di > 0)) * r; quad([xs, lo_, z0 + j * r], [xs, lo_, z0 + (j + 1) * r], [xs, h, z0 + (j + 1) * r], [xs, h, z0 + j * r])
                else: zs = z0 + (j + (dj > 0)) * r; quad([x0 + i * r, lo_, zs], [x0 + (i + 1) * r, lo_, zs], [x0 + (i + 1) * r, h, zs], [x0 + i * r, h, zs])
    return trimesh.Trimesh(np.array(V, float), np.array(F, np.int64), process=False)


def ground(fl, least=0.03):
    """The floor of a place that is not on one level, as a surface to walk on (make_tour.floor_levels): `fl` = dict(x0, z0, res,
    h[i][j] metres above y = 0). One continuous sheet (each corner the mean of the cells round it), only where it is above the
    slab at y = 0; the tiers of a lecture hall come out as a ramp, which the walker goes up without jumping. None: flat."""
    import trimesh
    from scipy import ndimage
    H = np.asarray(fl['h'], float); r = float(fl['res']); x0, z0 = float(fl['x0']), float(fl['z0']); ni, nj = H.shape
    need = ndimage.binary_dilation(H > least, iterations=2)
    if not need.any(): return None
    Hp = np.pad(H, 1, mode='edge'); cor = (Hp[:-1, :-1] + Hp[1:, :-1] + Hp[:-1, 1:] + Hp[1:, 1:]) / 4      # (ni + 1, nj + 1)
    ii, jj = np.nonzero(need); vid = -np.ones((ni + 1, nj + 1), np.int64); V = []
    def vert(i, j):
        if vid[i, j] < 0: vid[i, j] = len(V); V.append([x0 + i * r, cor[i, j], z0 + j * r])
        return vid[i, j]
    F = []
    for i, j in zip(ii, jj):
        a, b, c, d = vert(i, j), vert(i + 1, j), vert(i + 1, j + 1), vert(i, j + 1); F += [[a, c, b], [a, d, c]]   # facing up
    return trimesh.Trimesh(np.array(V, float), np.array(F, np.int64), process=False)


def fence(lo, hi, height, pad=0.45):
    """Four sides at the edge of the room box (`pad` m outside it, still on the floor slab): where the scan ends."""
    a, b = np.asarray(lo, float)[[0, 2]] - pad, np.asarray(hi, float)[[0, 2]] + pad
    return [wall_box(s, height) for s in ([a[0], a[1], b[0], a[1]], [b[0], a[1], b[0], b[1]], [b[0], b[1], a[0], b[1]], [a[0], b[1], a[0], a[1]])]


def slab(lo, hi):
    import trimesh
    lo, hi = np.asarray(lo, float), np.asarray(hi, float); c, e = (lo + hi) / 2, hi - lo + 1.0
    T = np.eye(4); T[0, 3], T[1, 3], T[2, 3] = c[0], -0.05, c[2]
    return trimesh.creation.box(extents=(e[0], 0.1, e[2]), transform=T)


def sample(mesh_tri, step=0.08):
    """Points on the mesh no further apart than `step` (navgrid.sample_triangles)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import navgrid
    return navgrid.sample_triangles(np.asarray(mesh_tri, float), step)


# ---- the collision of a tour
def assemble(lo, hi, walls, mesh, path, height=2.5, say=print, mirrors=None, bound=None, objects=None, floor=None):
    """lo, hi: room box; walls: dict(walls=[[x0, z0, x1, z1]], open=[...], outline=...) or None; mesh: trimesh of the room
    (tour metres, cut to the box) or None; path: filmed camera positions (n, 3); mirrors: the admin's marked mirrors (pois.json
    `mirrors`: corners + inside, tour metres) or None: each one's glass is a solid box down to the floor and the room mesh seen only
    through it (the fake room 3DGS learns behind a mirror) is cut (final/mirror.py). -> (list of trimesh parts, report dict)."""
    rep = dict(rule='seen', radius=float((walls or {}).get('body') or RADIUS), walls_plan=0, walls_boxed_m=0.0, walls_by_mesh_m=0.0, open_freed_m=0.0, door_cuts=0,
               specks_faces=0, tunnel_faces=0, floor_faces=0, mesh_faces=0, mirrors=0, mirror_faces=0)
    mir = []
    if mirrors:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import mirror
        mir = [mirror.frame(m['corners'], m['inside']) for m in mirrors]
    if walls and walls.get('exact'): import navgrid as ng_; g_ = ng_.grown([*lo, *hi], walls); lo, hi = np.array(g_[:3]), np.array(g_[3:])   # (the fence stays outside the border)
    parts = [slab(lo, hi)] + fence(lo, hi, height); pts = None
    if bound and objects is not None:
        # 16 Dec: with the border and the things inside as clean shapes, the lumpy room mesh is no longer the collision. Only where
        # the walk goes above the ground floor (stairs, a stage) is the mesh kept, as the surface to walk on.
        P_ = dense(path) if len(np.asarray(path).reshape(-1, 3)) else np.zeros((0, 3)); up = P_[P_[:, 1] - EYE > 0.12] if len(P_) else P_
        if mesh is not None and len(mesh.faces) and len(up):
            from scipy.spatial import cKDTree
            c_ = mesh.triangles_center; dd, kk = cKDTree(up[:, [0, 2]]).query(c_[:, [0, 2]], distance_upper_bound=1.0); ok_ = np.isfinite(dd)
            ok_ &= np.abs(c_[:, 1] - (up[np.where(ok_, kk, 0), 1] - EYE)) < 0.35
            mesh = mesh.copy(); mesh.update_faces(ok_); mesh.remove_unreferenced_vertices(); rep['raised_floor_faces'] = int(ok_.sum())
            if len(mesh.faces): parts.append(mesh)
        mesh = None
        made = [extrude(o['profile'], o['line'], o.get('base', 0.0)) if o.get('profile') else shape(o['poly'], o['cells'], float(o.get('base', 0.0))) if o.get('cells') else prism(o['poly'], float(o['top']), float(o.get('base', 0.0))) for o in objects if len(o.get('poly', [])) >= 3]
        # measured shapes (v3/exact_shapes.py): the treads of the stairs, and the ceiling (beams, panels, low parts), so that nobody
        # jumps or flies out through the top
        extra = [prism(o['poly'], o['top'], float(o.get('base', 0.0))) for k_ in ('steps', 'ceiling') for o in (walls or {}).get(k_) or []]
        parts += extra; rep.update(steps=len((walls or {}).get('steps') or []), ceiling=len((walls or {}).get('ceiling') or []))
        parts += made; rep.update(objects=len(made), object_faces=int(sum(len(m_.faces) for m_ in made)))
        g_ = ground(floor) if floor else None                                             # a place not on one level: its floor to walk on
        if g_ is not None: parts.append(g_); rep.update(ground_faces=int(len(g_.faces)), ground_top=round(float(np.max(floor['h'])), 2))
    if mesh is not None and len(mesh.faces):
        V, F = np.asarray(mesh.vertices, float), np.asarray(mesh.faces, np.int64)
        bad = specks(V, F); cut = tunnel(V, F, path) & ~bad; low = ground_clutter(V, F) & ~bad & ~cut
        for m in mir:                                                                      # the fake room behind each mirror
            fake = mirror.seen_by(V[F].mean(1), m, path if path is not None else np.zeros((0, 3)), MIRROR_DEPTH) & ~bad & ~cut & ~low   # only what the filmed cameras saw through the glass (16 Dec)
            rep['mirror_faces'] += int(fake.sum()); low = low | fake
        rep.update(specks_faces=int(bad.sum()), tunnel_faces=int(cut.sum()), floor_faces=int(low.sum())); cut = cut | low
        if (bad | cut).any():
            mesh = mesh.copy(); mesh.update_faces(~(bad | cut)); mesh.remove_unreferenced_vertices()
        rep['mesh_faces'] = int(len(mesh.faces))
        if len(mesh.faces): parts.append(mesh); pts = sample(mesh.triangles)
    import trimesh
    for m in mir:                                                                          # the glass: solid, down to the floor
        gv, gf = mirror.glass_box(m, floor=float(min(lo[1], 0.0))); parts.append(trimesh.Trimesh(gv, gf, process=False)); rep['mirrors'] += 1
    if bound:                                                                              # 16 Dec: the border of where a visitor can be (make_tour.walk_area),
        segs = [list(map(float, s)) for s in bound if np.hypot(s[2] - s[0], s[3] - s[1]) >= 0.05]   # every side solid, wall or end of the filmed floor: closed by
        pad = (walls or {}).get('pad')                                                     # measured faces (17 Dec): the box behind the face, `pad` m in front of it
        boxes = segs if pad is None else outside(segs, walls['outline'], BOUND_THICK / 2 - float(pad), float(pad))
        parts += [wall_box(s, height, BOUND_THICK) for s in boxes]                               # how it is made, so no gap to walk out through
        rep.update(rule='area', walls_plan=len(segs), bound_m=round(float(sum(np.hypot(s[2] - s[0], s[3] - s[1]) for s in segs)), 2))
    elif walls:
        segs = [list(map(float, s)) for s in walls.get('walls', [])]; rep['walls_plan'] = len(segs)
        rep['open_freed_m'] = round(float(sum(np.hypot(s[2] - s[0], s[3] - s[1]) for s in walls.get('open', []))), 2)
        for s in segs:
            L = float(np.hypot(s[2] - s[0], s[3] - s[1]))
            if L < 0.3: continue
            bare = bare_pieces(s, pts)                                                     # no room mesh at all: the whole wall
            kept = [p for r in bare for p in cut_at_walk(r, path)]
            rep['door_cuts'] += sum(1 for r in bare if sum(np.hypot(p[2] - p[0], p[3] - p[1]) for p in cut_at_walk(r, path)) < np.hypot(r[2] - r[0], r[3] - r[1]) - 0.05)
            k = float(sum(np.hypot(p[2] - p[0], p[3] - p[1]) for p in kept)); rep['walls_boxed_m'] += k; rep['walls_by_mesh_m'] += max(0.0, L - k)
            parts += [wall_box(p, height) for p in kept if np.hypot(p[2] - p[0], p[3] - p[1]) >= 0.05]
        rep['walls_boxed_m'], rep['walls_by_mesh_m'] = round(rep['walls_boxed_m'], 2), round(rep['walls_by_mesh_m'], 2)
    say('collision (the border of the visitor\'s area is solid):' if bound else 'collision (seen means solid):', json.dumps(rep))
    return parts, rep


def take_apart(m):
    """A published collision.glb -> the room mesh alone (trimesh, or None): the slab and the old wall boxes are the pieces of
    exactly 12 faces whose 8 corners make a box; everything else is the room."""
    V, F = np.asarray(m.vertices, float), np.asarray(m.faces, np.int64)
    if not len(F): return None
    lab, n = face_labels(V, F); cnt = np.bincount(lab, minlength=n); box = np.zeros(n, bool)
    for c in np.nonzero(cnt == 12)[0]:
        v = np.unique(F[lab == c]); box[c] = len(v) == 8
    keep = ~box[lab]
    if not keep.any(): return None
    r = m.copy(); r.update_faces(keep); r.remove_unreferenced_vertices(); return r


# ---- the walk test
def occupancy(tri, lo, hi, cell=0.05):
    """Solid cells of the collision (5 cm) over the room box + 0.6 m: (bool array [nz, nx, ny], origin, cell)."""
    o = np.array([lo[0] - 0.6, min(lo[1], 0.0) - 0.2, lo[2] - 0.6]); top = np.array([hi[0] + 0.6, max(hi[1], 2.5) + 0.3, hi[2] + 0.6])
    n = np.ceil((top - o) / cell).astype(int); occ = np.zeros((n[2], n[0], n[1]), bool)
    if len(tri):
        p = sample(tri, cell / 2); i = np.floor((p - o) / cell).astype(int)
        ok = np.all((i >= 0) & (i < n), 1); occ[i[ok, 2], i[ok, 0], i[ok, 1]] = True
    return occ, o, cell


def stopped(occ, o, cell, x, z, floor, radius=RADIUS, lo=BODY_LO, hi=BODY_HI):
    """Whether a body standing at (x, z) on `floor` touches anything solid."""
    r = int(np.ceil(radius / cell)); cx, cz = int(np.floor((x - o[0]) / cell)), int(np.floor((z - o[2]) / cell))
    y0, y1 = int(np.floor((floor + lo - o[1]) / cell)), int(np.ceil((floor + hi - o[1]) / cell))
    nz, nx, ny = occ.shape; y0, y1 = max(0, y0), min(ny, y1)
    if y1 <= y0: return False
    for dz in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if (dx * dx + dz * dz) * cell * cell > radius * radius: continue
            ix, iz = cx + dx, cz + dz
            if 0 <= ix < nx and 0 <= iz < nz and occ[iz, ix, y0:y1].any(): return True
    return False


def route(grid, a, b):
    """Shortest 4-connected walk over the grid's walkable cells from cell a to cell b ((ix, iz)), as a list of cells, or None."""
    from collections import deque
    h, w = grid.shape
    for ix, iz in (a, b):
        if not (0 <= ix < w and 0 <= iz < h and grid[iz, ix]): return None
    prev = {a: None}; q = deque([a])
    while q:
        c = q.popleft()
        if c == b: break
        for ex, ez in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            j = (c[0] + ex, c[1] + ez)
            if 0 <= j[0] < w and 0 <= j[1] < h and grid[j[1], j[0]] and j not in prev: prev[j] = c; q.append(j)
    if b not in prev: return None
    out = [b]
    while prev[out[-1]] is not None: out.append(prev[out[-1]])
    return out[::-1]


def walk_test(tri, lo, hi, path, nav=None, places=(), radius=RADIUS, eye=EYE, merge=0.3):
    """Move a body along the filmed walk and along the shortest route between every two places; list where it is stopped.
    tri: collision triangles (n, 3, 3); nav: navgrid dict (x0, z0, cell, grid, floor) or None; places: [(name, x, z)].
    Two grades, each spot listed once with how many routes pass it:
      blocked  even a body 10 cm thin cannot pass: the walker is stopped there (a wall or a blob across the way);
      tight    the full body (less 5 cm of give) touches something: the walker slides past, the route line looks too close.
    Pass = nothing blocked on the filmed walk or on any route, and every pair of places has a route.
    -> dict(ok, path_m, routes, routes_none, blocked, tight, snags=[{x, z, on, grade, routes}])."""
    occ, o, cell = occupancy(np.asarray(tri, float), lo, hi); snags = []; d = dense(path, 0.1)
    def add(x, z, on, grade):
        for s in snags:
            if s['on'] == on and np.hypot(s['x'] - x, s['z'] - z) < merge:
                s['routes'] += 1; s['grade'] = 'blocked' if 'blocked' in (grade, s['grade']) else 'tight'; return
        snags.append(dict(x=round(float(x), 2), z=round(float(z), 2), on=on, grade=grade, routes=1))
    def probe(x, z, floor, on):
        if stopped(occ, o, cell, x, z, floor, 0.10): add(x, z, on, 'blocked')
        elif radius - 0.05 > 0.10 and stopped(occ, o, cell, x, z, floor, radius - 0.05): add(x, z, on, 'tight')
    for p in d: probe(p[0], p[2], p[1] - eye, 'filmed walk')
    routes = none = 0; near_walk = None
    if len(d):                                                                             # a route cell (10 cm) right beside the filmed walk is judged at
        from scipy.spatial import cKDTree                                                  # the walk: between rows of seats the way is 0.4 m wide, and a
        near_walk = cKDTree(d[:, [0, 2]])                                                  # cell centre 8 cm off it "touched" the seats (16 Dec, the venue)
    if nav is not None and len(places) > 1:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import navgrid
        g = np.asarray(nav['grid']).astype(bool); fl = nav.get('floor'); cells = []
        for name, x, z in places:
            s = navgrid.snap(nav, x, z, 3.0); cells.append((name, navgrid.cell_of(nav, *s)) if s else (name, None))
        for i in range(len(cells)):
            for j in range(i + 1, len(cells)):
                if cells[i][1] is None or cells[j][1] is None: continue
                routes += 1; r = route(g, cells[i][1], cells[j][1])
                if r is None: none += 1; continue
                for ix, iz in r:
                    x, z = nav['x0'] + (ix + 0.5) * nav['cell'], nav['z0'] + (iz + 0.5) * nav['cell']
                    if near_walk is not None:
                        dd_, kk_ = near_walk.query([x, z])
                        if dd_ <= 0.15 and not stopped(occ, o, cell, d[kk_, 0], d[kk_, 2], d[kk_, 1] - eye, 0.10) and (radius - 0.05 <= 0.10 or not stopped(occ, o, cell, d[kk_, 0], d[kk_, 2], d[kk_, 1] - eye, radius - 0.05)): continue
                    probe(x, z, float(fl[iz, ix]) if fl is not None and np.isfinite(fl[iz, ix]) else 0.0, 'route')
    length = float(np.linalg.norm(np.diff(d[:, [0, 2]], axis=0), axis=1).sum()) if len(d) > 1 else 0.0
    nb = sum(1 for s in snags if s['grade'] == 'blocked')
    return dict(ok=not nb and not none, path_m=round(length, 1), routes=routes, routes_none=none, blocked=nb, tight=len(snags) - nb, snags=snags)


def floor_of(tour):
    """The floor of a place that is not on one level (make_tour.floor_levels, kept in shapes.json), or None."""
    try: return json.load(open(f'{tour}/shapes.json')).get('floor')
    except (OSError, ValueError): return None


def body(occ, o, cell, floor=None):
    """(nz, nx): something solid at body height (BODY_LO to BODY_HI) above the floor under each 5 cm column of `occ`."""
    nz, nx, ny = occ.shape; fy = np.zeros((nz, nx))
    if floor:
        H = np.asarray(floor['h'], float); r = float(floor['res'])
        xi = np.floor((o[0] + (np.arange(nx) + 0.5) * cell - floor['x0']) / r).astype(int); zi = np.floor((o[2] + (np.arange(nz) + 0.5) * cell - floor['z0']) / r).astype(int)
        okx, okz = (xi >= 0) & (xi < H.shape[0]), (zi >= 0) & (zi < H.shape[1]); fy[np.ix_(okz, okx)] = H[np.ix_(xi[okx], zi[okz])].T
    cs = np.concatenate([np.zeros((nz, nx, 1), np.int32), np.cumsum(occ, 2, dtype=np.int32)], 2)
    y0 = np.clip(np.floor((fy + BODY_LO - o[1]) / cell).astype(int), 0, ny); y1 = np.clip(np.ceil((fy + BODY_HI - o[1]) / cell).astype(int), 0, ny)
    return (np.take_along_axis(cs, y1[:, :, None], 2) - np.take_along_axis(cs, y0[:, :, None], 2))[:, :, 0] > 0


def solid_map(tour, tri, lo, hi, snags=(), scale=3):
    """<tour>/collision_map.jpg: the room from above (the tour's own floorplan.png, drawn from the splats) with everything that
    is solid at body height painted red over it, the filmed walk in blue and the walk test's spots as rings. Red over what
    looks like open floor is what a visitor would call an invisible wall: the operator sees it at a glance and removes it in
    the collision editor. Returns the path, or None when the tour has no floor plan picture."""
    fpng, ovj = f'{tour}/floorplan.png', f'{tour}/overlay.json'
    if not (os.path.exists(fpng) and os.path.exists(ovj)): return None
    from PIL import Image, ImageDraw
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import navgrid
    fl = json.load(open(ovj)).get('floor') or {}
    if not fl.get('px'): return None
    occ, o, cell = occupancy(np.asarray(tri, float), lo, hi)
    body_ = body(occ, o, cell, floor_of(tour))                                             # above the floor under each cell (tiers: not from y = 0)
    img = Image.open(fpng).convert('RGB'); W, H = img.size[0] * scale, img.size[1] * scale; img = img.resize((W, H), Image.LANCZOS)
    k = fl['px'] * scale; P = lambda x, z: ((x - fl['x0']) * k, (z - fl['z0']) * k); d = ImageDraw.Draw(img, 'RGBA'); r = cell * k / 2
    iz, ix = np.nonzero(body_)
    for a, b in zip(o[0] + (ix + 0.5) * cell, o[2] + (iz + 0.5) * cell):
        u, v = P(a, b)
        if -r <= u <= W + r and -r <= v <= H + r: d.rectangle([u - r, v - r, u + r, v + r], fill=(255, 40, 40, 105))
    path = dense(navgrid.camera_path(tour), 0.1)
    if len(path) > 1: d.line([P(p[0], p[2]) for p in path], fill=(80, 220, 255, 255), width=2)
    for s in snags:
        u, v = P(s['x'], s['z']); c = (255, 255, 0, 255) if s.get('grade') == 'tight' else (255, 255, 255, 255)
        d.ellipse([u - 9, v - 9, u + 9, v + 9], outline=c, width=3)
    out = f'{tour}/collision_map.jpg'; img.save(out, quality=84); return out


def places_of(tour):
    """Names and floor positions of what a visitor can go to: the filmed spots and the saved places."""
    out = []
    try: out += [(s.get('title', f'spot {i + 1}'), float(s['x']), float(s['z'])) for i, s in enumerate(json.load(open(f'{tour}/overlay.json')).get('spots', []))]
    except (OSError, ValueError, KeyError): pass
    try:
        pj = json.load(open(f'{tour}/pois.json')); ps = pj.get('pois', pj) if isinstance(pj, dict) else pj
        out += [(str(p.get('name', 'place')), float(p['pos'][0]), float(p['pos'][2])) for p in ps if isinstance(p, dict) and p.get('pos')]
    except (OSError, ValueError, KeyError, TypeError): pass
    try:                                                                                   # the AI's marks are places too: the assistant walks people to them
        have = {n for n, _, _ in out}
        for p in json.load(open(f'{tour}/pois_ai.json', encoding='utf-8')).get('pois', []):
            if isinstance(p, dict) and p.get('pos') and p.get('name') not in have: at = p.get('stand') or [p['pos'][0], p['pos'][2]]; out.append((str(p.get('name', 'place')), float(at[0]), float(at[1])))
    except (OSError, ValueError, KeyError, TypeError, AttributeError): pass
    return out


def mirrors_of(tour):
    """The admin's marked mirrors of a tour folder (pois.json `mirrors`, as poi_core.readMirrors keeps them), or []."""
    try: j = json.load(open(f'{tour}/pois.json'))
    except (OSError, ValueError): return []
    ok = lambda v: isinstance(v, list) and len(v) == 3 and all(isinstance(x, (int, float)) and np.isfinite(x) for x in v)
    return [dict(corners=m['corners'], inside=m['inside']) for m in (j.get('mirrors') or [])[:20]
            if isinstance(m, dict) and isinstance(m.get('corners'), list) and 4 <= len(m['corners']) <= 12 and all(map(ok, m['corners'])) and ok(m.get('inside'))]


def box_of(tour):
    if os.path.exists(f'{tour}/plan.json'): b = json.load(open(f'{tour}/plan.json'))['box']
    else: rb = json.load(open(f'{tour}/tour.json'))['room_box']; b = list(rb[0]) + list(rb[1])
    return np.array(b[:3], float), np.array(b[3:], float)


def check(tour, say=print):
    """The walk test of a built tour folder (collision.glb, settings.json, nav.json, overlay.json, pois.json) -> report,
    also written to <tour>/collision_check.json."""
    import trimesh
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import navgrid
    lo, hi = box_of(tour); m = trimesh.load(f'{tour}/collision.glb', force='mesh')
    try: g_ = navgrid.grown([*lo, *hi], json.load(open(f'{tour}/walls.json'))); lo, hi = np.array(g_[:3]), np.array(g_[3:])
    except (OSError, ValueError): pass
    nav = navgrid.decode(json.load(open(f'{tour}/nav.json'))) if os.path.exists(f'{tour}/nav.json') else None
    try: body_r = float(json.load(open(f'{tour}/walls.json')).get('body') or RADIUS)          # a hall of tiers: the thinner walker of make_tour.TIER_BODY
    except (OSError, ValueError, TypeError): body_r = RADIUS
    rep = walk_test(np.asarray(m.triangles, float), lo, hi, navgrid.camera_path(tour), nav, places_of(tour), radius=body_r)
    if body_r != RADIUS: rep['body'] = body_r
    json.dump(rep, open(f'{tour}/collision_check.json', 'w'), indent=1)
    try: solid_map(tour, np.asarray(m.triangles, float), lo, hi, rep['snags'])
    except Exception as e: say('collision map not drawn:', type(e).__name__, str(e)[:120])
    say('walk test:', json.dumps({k: v for k, v in rep.items() if k != 'snags'}), 'at', [(s['x'], s['z'], s['on'], s['grade'], s['routes']) for s in rep['snags'][:12]])
    return rep


def rebuild(tour, say=print):
    """A tour that is already built or published: its collision.glb taken apart and put together again by the rules above,
    then the route grid and the walk test. Returns (assemble report, walk test report)."""
    import trimesh
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import navgrid
    lo, hi = box_of(tour); wj = json.load(open(f'{tour}/walls.json')) if os.path.exists(f'{tour}/walls.json') else None
    mesh = take_apart(trimesh.load(f'{tour}/collision.glb', force='mesh'))
    parts, rep = assemble(lo, hi, wj, mesh, navgrid.camera_path(tour), float((wj or {}).get('height', 2.5)), say, mirrors_of(tour))
    trimesh.util.concatenate(parts).export(f'{tour}/collision.glb'); json.dump(rep, open(f'{tour}/collision.json', 'w'), indent=1)
    say('nav grid:', navgrid.write(tour)); return rep, check(tour, say)


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[2] == 'check': check(sys.argv[1])
    else: rebuild(sys.argv[1])
