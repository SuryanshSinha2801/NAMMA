"""Floor-plan outline and walls (make_tour.walls_cells) on made-up rooms: splat centres on the floor, walls, trays, cupboards.
The 16 Nov switch room is the reason: a plain rectangle with cable trays under the ceiling and tall panels along a wall came
out as a dozen loose wall pieces. Each case here is that room or one way a home differs from it."""
import os, sys
import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'colab', 'real_scenes', 'final'))
import make_tour

H = 2.8


def plane(p0, e1, e2, step=0.03):
    """Points on the parallelogram p0 + s e1 + t e2."""
    p0, e1, e2 = (np.asarray(v, float) for v in (p0, e1, e2)); n1, n2 = (max(2, int(np.linalg.norm(e) / step)) for e in (e1, e2))
    s, t = np.meshgrid(np.linspace(0, 1, n1), np.linspace(0, 1, n2)); return p0 + s.reshape(-1, 1) * e1 + t.reshape(-1, 1) * e2


def wall(x0, z0, x1, z1, top=H, bottom=0.0): return plane([x0, bottom, z0], [x1 - x0, 0, z1 - z0], [0, top - bottom, 0])
def floor(x0, z0, x1, z1, y=0.0): return plane([x0, y, z0], [x1 - x0, 0, 0], [0, 0, z1 - z0], 0.04)


def turn(P, deg):
    a = np.radians(deg); R = np.array([[np.cos(a), 0, -np.sin(a)], [0, 1, 0], [np.sin(a), 0, np.cos(a)]]); return P @ R.T


def run(parts, path, deg=0.0, pad=0.8):
    rng = np.random.default_rng(0); Q = turn(np.concatenate(parts), deg); Q = Q + rng.normal(0, 0.01, Q.shape)
    path = turn(np.asarray(path, float), deg); lo, hi = Q.min(0) - pad, Q.max(0) + pad; lo[1], hi[1] = -0.05 * H, 1.05 * H
    return make_tour.walls_cells(Q, np.full(len(Q), 0.8), lo, hi, H, path), (lambda xz: turn(np.c_[xz[0], 0, xz[1]], deg)[0, [0, 2]])


def loop(x0, z0, x1, z1, n=60, y=1.35):
    t = np.linspace(0, 2 * np.pi, n); return np.c_[(x0 + x1) / 2 + (x1 - x0) / 2 * np.cos(t), np.full(n, y), (z0 + z1) / 2 + (z1 - z0) / 2 * np.sin(t)]


def room(x0, z0, x1, z1): return [floor(x0, z0, x1, z1), wall(x0, z0, x1, z0), wall(x1, z0, x1, z1), wall(x1, z1, x0, z1), wall(x0, z1, x0, z0)]


def corners_match(outline, want, to, tol=0.2):
    got = np.array(outline); assert len(got) == len(want), f'{len(got)} corners, wanted {len(want)}: {outline}'
    for c in want:
        d = np.linalg.norm(got - to(c), axis=1).min(); assert d < tol, f'no corner within {tol} m of {c} (nearest {d:.2f} m)'


def length(ws): return sum(float(np.hypot(w[2] - w[0], w[3] - w[1])) for w in ws)


def switch_room():
    """6 x 4 m, cable trays across it under the ceiling, a row of 2 m panels along one wall, a tall cabinet in a corner."""
    trays = [plane([0.3, 2.3, z], [5.4, 0, 0], [0, 0, 0.3]) for z in (0.8, 2.0, 3.2)] + [plane([x, 2.25, 0.3], [0.3, 0, 0], [0, 0, 3.4]) for x in (1.5, 4.5)]
    panels = [wall(5.5, 0.6, 5.5, 3.6, top=2.0), plane([5.5, 2.0, 0.6], [0.5, 0, 0], [0, 0, 3.0])]
    cabinet = [wall(0.0, 3.4, 0.6, 3.4, top=2.1), wall(0.6, 3.4, 0.6, 4.0, top=2.1)]
    return room(0, 0, 6, 4) + trays + panels + cabinet


def test_rectangle_with_trays_and_panels():
    wc, to = run(switch_room(), loop(1.2, 1.0, 4.6, 3.0))
    assert wc['source'] == 'cells' and wc['open'] == [], wc
    corners_match(wc['outline'], [(0, 0), (6, 0), (6, 4), (0, 4)], to)
    assert len(wc['walls']) == 4 and abs(length(wc['walls']) - 20) < 0.8, wc['walls']        # four sides, nothing inside the room


@pytest.mark.parametrize('deg', [20.0, -33.0, 44.0])
def test_turned_room(deg):
    wc, to = run(switch_room(), loop(1.2, 1.0, 4.6, 3.0), deg)
    corners_match(wc['outline'], [(0, 0), (6, 0), (6, 4), (0, 4)], to); assert len(wc['walls']) == 4
    assert abs(((wc['yaw'] - deg + 45) % 90) - 45) < 1.5, wc['yaw']                           # the walls' direction, mod 90 degrees


def test_l_shape():
    parts = [floor(0, 0, 6, 3), floor(0, 3, 3, 6), wall(0, 0, 6, 0), wall(6, 0, 6, 3), wall(6, 3, 3, 3), wall(3, 3, 3, 6), wall(3, 6, 0, 6), wall(0, 6, 0, 0)]
    path = np.r_[loop(1, 0.8, 5, 2.2), loop(0.8, 1.5, 2.2, 5.2)]
    wc, to = run(parts, path, 12.0)
    corners_match(wc['outline'], [(0, 0), (6, 0), (6, 3), (3, 3), (3, 6), (0, 6)], to); assert wc['open'] == []


def test_two_rooms_with_a_door():
    """A wall across the middle with a 0.9 m doorway the walk goes through: one outline, the dividing wall with its door."""
    parts = room(0, 0, 8, 4) + [wall(4, 0, 4, 1.5), wall(4, 2.4, 4, 4), wall(4, 1.5, 4, 2.4, bottom=2.1)]   # lintel over the door
    t = np.linspace(0, 1, 40); through = np.c_[1 + 6 * t, np.full(40, 1.35), np.full(40, 1.95)]
    wc, to = run(parts, np.r_[loop(0.8, 0.8, 3.2, 3.2), through, loop(4.8, 0.8, 7.2, 3.2)])
    corners_match(wc['outline'], [(0, 0), (8, 0), (8, 4), (0, 4)], to)
    mid = [w for w in wc['walls'] if abs(w[0] - 4) < 0.2 and abs(w[2] - 4) < 0.2]
    assert 2.0 < length(mid) < 3.4, mid                                                    # both parts of the wall, not the doorway
    assert not any(min(w[1], w[3]) < 1.95 < max(w[1], w[3]) for w in mid), f'the doorway is walled up: {mid}'


def test_side_never_filmed_is_open_not_a_wall():
    """The camera never turned to one end: floor and side walls stop at x = 5, nothing there. That side must not be a wall."""
    parts = [floor(0, 0, 5, 4), wall(0, 0, 5, 0), wall(5, 4, 0, 4), wall(0, 4, 0, 0)]
    wc, to = run(parts, loop(0.8, 0.8, 4.0, 3.2))
    assert len(wc['outline']) == 4 and len(wc['open']) == 1, wc
    o = wc['open'][0]; assert abs(o[0] - 5) < 0.3 and abs(o[2] - 5) < 0.3 and abs(length([o]) - 4) < 0.6, o
    assert not any(abs(w[0] - 5) < 0.3 and abs(w[2] - 5) < 0.3 for w in wc['walls'])


def test_things_outside_the_window_are_not_the_room():
    """Splats far outside one wall (a building seen through the window) and loose floaters change nothing."""
    rng = np.random.default_rng(1); far = np.c_[rng.uniform(7.5, 9, 4000), rng.uniform(0, 2.6, 4000), rng.uniform(0, 4, 4000)]
    floaters = np.c_[rng.uniform(-0.6, 6.6, 1500), rng.uniform(0, 2.8, 1500), rng.uniform(-0.6, 4.6, 1500)]
    wc, to = run(switch_room() + [far, floaters], loop(1.2, 1.0, 4.6, 3.0))
    corners_match(wc['outline'], [(0, 0), (6, 0), (6, 4), (0, 4)], to); assert len(wc['walls']) == 4


def test_too_little_to_go_on():
    Q = np.random.default_rng(2).uniform(0, 3, (300, 3))
    assert make_tour.walls_cells(Q, np.full(300, 0.8), np.array([-1., -0.1, -1]), np.array([4., 3, 4]), H) is None


def test_collision_uses_the_outline(tmp_path):
    """With an outline the walk collision is a floor slab, a fence at the edge of the room box and the plan's walls; an open
    side of the plan is NOT a wall (10 Dec: it was, an invisible one). No room mesh here, so the walls stand as drawn."""
    import json, trimesh
    tour = tmp_path / 'tour'; tour.mkdir()
    json.dump(dict(scale=1.0, box=[-1, -0.1, -1, 7, 3, 5]), open(tour / 'plan.json', 'w'))
    trimesh.creation.box(extents=(1, 1, 1)).export(tour / 'room_collision.glb')              # would be 12 faces if it were used
    json.dump(dict(walls=[[0, 0, 6, 0], [6, 0, 6, 4], [6, 4, 0, 4]], open=[[0, 4, 0, 0]], outline=[[0, 0], [6, 0], [6, 4], [0, 4]], height=2.8),
              open(tour / 'walls.json', 'w'))
    make_tour.collision(str(tmp_path), str(tour)); m = trimesh.load(tour / 'collision.glb', force='mesh')
    assert len(m.faces) == 12 * (1 + 4 + 3)                                                 # slab + fence + 3 walls; the open side free
    assert m.bounds[0][0] < -1 and m.bounds[1][0] > 7 and abs(m.bounds[1][1] - 2.8) < 0.01
    assert json.load(open(tour / 'collision.json'))['open_freed_m'] == 4.0
    os.environ['TOUR_COLLISION'] = 'plan'                                                   # the old way is still there
    try: make_tour.collision(str(tmp_path), str(tour)); assert len(trimesh.load(tour / 'collision.glb', force='mesh').faces) == 12 * 5
    finally: del os.environ['TOUR_COLLISION']


# ---- walls of any shape (16 Dec, the hall: a column, a curved wall, a straight one, and things that are not walls) ----
def _column(pts, x0, z0, x1, z1, top, step=0.03):
    for y in np.arange(0.05, top, 0.1):
        for x in np.arange(x0, x1 + 1e-9, step):
            for z in np.arange(z0, z1 + 1e-9, step): pts.append((x, y, z))


def test_walls_of_any_shape():
    pts = []
    _column(pts, 2.0, 2.0, 2.5, 2.5, 3.0)                                                  # a square column, floor to ceiling
    for t in np.radians(np.arange(0, 181, 0.5)):                                           # half a round wall, radius 2 m, 10 cm thick
        for rr in (1.95, 2.0, 2.05):
            for y in np.arange(0.05, 3.0, 0.1): pts.append((6 + rr * np.cos(t), y, 5 + rr * np.sin(t)))
    _column(pts, 0.5, 8.0, 5.0, 8.1, 3.0)                                                  # a straight wall
    _column(pts, 8.0, 1.0, 9.0, 1.4, 0.9)                                                  # a low cupboard: not a wall
    _column(pts, 9.5, 9.5, 9.6, 9.6, 3.0)                                                  # a 10 cm post: not a wall
    for x in np.arange(0, 10, 0.05):
        for z in np.arange(0, 10, 0.05): pts.append((x, 0.0, z))                           # the floor
    Q = np.array(pts); a = np.ones(len(Q)); lo, hi = np.array([0, 0, 0.]), np.array([10, 3.15, 10.])
    sh = make_tour.wall_shapes(Q, a, lo, hi, 3.0)
    mid = lambda s_: (np.min(s_, 0) + np.max(s_, 0)) / 2                                    # the middle of its box (corners are few after simplifying)
    ctr = [mid(np.array(s)) for s in sh]; ext = [np.ptp(np.array(s), 0) for s in sh]
    has = lambda x, z, tol=0.4: any(abs(c[0] - x) < tol and abs(c[1] - z) < tol for c in ctr)
    assert has(2.25, 2.25) and has(2.75, 8.05, 0.5), ctr                                   # the column and the straight wall
    assert any(e[0] > 3.5 and e[1] > 1.6 for e in ext), ext                                # the round wall: 4 m wide, 2 m deep, one piece
    assert not has(8.5, 1.2) and not has(9.55, 9.55), ctr                                  # the cupboard and the post are left out
    assert all(len(s) >= 3 for s in sh) and len(sh) <= 5
    arc = max(sh, key=lambda s: np.ptp(np.array(s), 0).sum()); assert len(arc) > 12        # a curve keeps its bends
    # where people walked is never a wall; a wall that is already drawn is not drawn twice
    walk = np.array([[2.25, 1.4, z] for z in np.arange(1.0, 4.0, 0.1)])
    assert not any(abs(np.mean(s, 0)[0] - 2.25) < 0.2 and abs(np.mean(s, 0)[1] - 2.25) < 0.2 and np.ptp(np.array(s), 0).min() > 0.4 for s in make_tour.wall_shapes(Q, a, lo, hi, 3.0, walk))
    again = make_tour.wall_shapes(Q, a, lo, hi, 3.0, known=[[0.5, 8.05, 5.0, 8.05]])
    assert not any(abs(np.mean(s, 0)[1] - 8.05) < 0.3 and np.ptp(np.array(s), 0)[0] > 3 for s in again)


def test_large_splats_count_over_their_extent():
    n = 4; v = np.zeros(n, dtype=[(k, 'f8') for k in ('x', 'y', 'z', 'opacity', 'scale_0', 'scale_1', 'scale_2', 'rot_0', 'rot_1', 'rot_2', 'rot_3')])
    v['rot_0'] = 1; v['opacity'] = 3.0; v['scale_0'] = np.log(0.3); v['scale_1'] = np.log(0.3); v['scale_2'] = np.log(0.005)   # flat discs, 30 cm sigma
    v['x'] = [0, 5, 10, 15]; v['opacity'][3] = -3.0                                          # the last one is nearly invisible
    Q, a = make_tour.splat_cloud(v, np.eye(4), 1.0)
    assert len(Q) == n + 3 * 12 and len(a) == len(Q)
    near0 = Q[np.abs(Q[:, 0]) < 1]; assert np.ptp(near0[:, 0]) > 0.55 and np.ptp(near0[:, 1]) > 0.55 and np.ptp(near0[:, 2]) < 1e-6   # across the disc, not through it
    v2 = v.copy(); v2['scale_0'] = v2['scale_1'] = np.log(0.01)
    assert len(make_tour.splat_cloud(v2, np.eye(4), 1.0)[0]) == n                          # small splats: centres only


def test_what_is_seen_through_a_window_is_not_a_wall_of_the_place():
    pts = []
    _column(pts, 0.0, 4.0, 6.0, 4.1, 3.0)                                                  # a wall of the room
    _column(pts, 2.0, 8.0, 4.0, 8.2, 3.0)                                                  # a tall thing outside, 4 m beyond, no floor between
    for x in np.arange(0, 6, 0.05):
        for z in np.arange(0, 4, 0.05): pts.append((x, 0.0, z))                            # the room's floor
    Q = np.array(pts); a = np.ones(len(Q)); lo, hi = np.array([-1, 0, -1.]), np.array([7, 3.15, 10.])
    walk = np.array([[x, 1.4, 2.0] for x in np.arange(1.0, 5.0, 0.1)])
    sh = make_tour.wall_shapes(Q, a, lo, hi, 3.0, walk); zc = [(np.min(s, 0)[1] + np.max(s, 0)[1]) / 2 for s in sh]
    assert any(abs(z - 4.05) < 0.3 for z in zc) and not any(z > 7 for z in zc), zc
    assert any(np.max(s, 0)[1] > 7 for s in make_tour.wall_shapes(Q, a, lo, hi, 3.0))   # with no walk to go by, nothing is ruled out


# ---- the border of where a visitor can be (16 Dec: closed by how it is made, and straight) ----
def _l_room():
    """An L of floor: 8 x 4 m with a 4 x 4 m arm, turned by 7 degrees; walls on every side but one (the arm's far end is not
    filmed: the floor just stops), a column in the middle, a low table. -> (Q, a, lo, hi, walk, turn)"""
    pts = []
    for x in np.arange(0, 8, 0.04):
        for z in np.arange(0, 4, 0.04): pts.append((x, 0.0, z))
    for x in np.arange(4, 8, 0.04):
        for z in np.arange(4, 8, 0.04): pts.append((x, 0.0, z))
    def wall(x0, z0, x1, z1):
        n = int(np.hypot(x1 - x0, z1 - z0) / 0.03) + 1
        for t in np.linspace(0, 1, n):
            for y in np.arange(0.05, 3.0, 0.1):
                for d in (-0.03, 0.03): pts.append((x0 + t * (x1 - x0) + d * (z1 - z0 != 0), y, z0 + t * (z1 - z0) + d * (x1 - x0 != 0)))
    wall(0, 0, 8, 0); wall(0, 0, 0, 4); wall(0, 4, 4, 4); wall(4, 4, 4, 8); wall(8, 0, 8, 8)     # z = 8, x 4..8: open
    _column(pts, 2.0, 1.8, 2.4, 2.2, 3.0); _column(pts, 5.5, 1.5, 6.5, 2.1, 0.75)           # a column; a table
    Q = np.array(pts); th = np.radians(7.0); R = np.array([[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]])
    walk = np.array([[x, 1.35, 1.0] for x in np.arange(0.8, 7.0, 0.1)] + [[7.0, 1.35, z] for z in np.arange(1.0, 7.0, 0.1)])
    for A in (Q, walk): A[:, [0, 2]] = A[:, [0, 2]] @ R.T
    lo = np.r_[Q[:, 0].min() - 1, 0, Q[:, 2].min() - 1]; hi = np.r_[Q[:, 0].max() + 1, 3.15, Q[:, 2].max() + 1]
    return Q, np.ones(len(Q)), lo, hi, walk, 7.0


def test_the_border_of_the_visitors_area_is_closed_and_straight():
    Q, a, lo, hi, walk, yaw = _l_room()
    A = make_tour.walk_area(Q, a, lo, hi, 3.0, walk, yaw=yaw)
    assert A and 44 < A['area_m2'] < 49, A and A['area_m2']                               # 48 m2 of floor less the column and the table
    outer = max(A['polys'], key=lambda P: np.ptp(P, 0).prod()); fl = A['solid'][[id(P) for P in A['polys']].index(id(outer))]
    assert 6 <= len(outer) <= 12, len(outer)                                               # an L has six corners (a small step at a worn corner is fine)
    d = np.roll(outer, -1, 0) - outer; ang = (np.degrees(np.arctan2(d[:, 1], d[:, 0])) - yaw) % 90
    assert np.all(np.minimum(ang, 90 - ang) < 0.5), ang                                    # every side runs along the walls' two directions
    L = np.hypot(d[:, 0], d[:, 1]); assert 30 < L.sum() < 34                               # 32 m round the L
    openL = L[~np.array(fl)].sum(); assert 3.0 < openL < 5.0, (openL, fl)                  # only the unfilmed end, 4 m, is "open"
    assert any(0.2 < np.ptp(P, 0).max() < 0.9 for P in A['polys'] if P is not outer)       # the column is a wall of its own
    assert len(A['polys']) == 2                                                            # the table is furniture, not a wall


def test_nobody_gets_out_through_the_collision():
    import collide
    from scipy import ndimage
    Q, a, lo, hi, walk, yaw = _l_room(); A = make_tour.walk_area(Q, a, lo, hi, 3.0, walk, yaw=yaw)
    bound = [[*p, *q] for P in A['polys'] for p, q in zip(P.tolist(), np.roll(P, -1, 0).tolist())]
    parts, rep = collide.assemble(lo, hi, None, None, walk, 3.0, lambda *x: None, bound=bound)
    assert rep['rule'] == 'area' and 30 < rep['bound_m'] < 36
    import trimesh
    occ, o, cell = collide.occupancy(np.asarray(trimesh.util.concatenate(parts).triangles, float), lo, hi)
    y0, y1 = int((0.3 - o[1]) / cell), int((1.6 - o[1]) / cell); free = ~occ[:, :, y0:y1].any(2)   # [nz, nx]: nothing at body height
    free = ndimage.binary_erosion(free, iterations=2)                                      # a body 10 cm thin
    lab, _ = ndimage.label(free); s = lab[int((walk[0, 2] - o[2]) / cell), int((walk[0, 0] - o[0]) / cell)]; assert s > 0
    reach = (lab == s).sum() * cell * cell
    assert 35 < reach < 49, reach                                                          # the room, and nothing but the room
    assert not (lab == s)[0].any() and not (lab == s)[:, 0].any() and not (lab == s)[-1].any() and not (lab == s)[:, -1].any()
    assert collide.walk_test(np.asarray(trimesh.util.concatenate(parts).triangles, float), lo, hi, walk)['blocked'] == 0   # and the walk itself is free


def test_square_up_keeps_a_round_wall_round():
    t = np.radians(np.arange(0, 360, 5)); ring = np.c_[3 + 2 * np.cos(t), 3 + 2 * np.sin(t)]
    out = make_tour.square_up(ring); assert len(out) >= 7 and np.abs(np.hypot(*(out - 3).T) - 2).max() < 0.3   # still a ring, not a square
    box = np.array([[0, 0], [2, 0.03], [4, 0], [4.02, 3], [0, 3.02]])                      # a wobbly rectangle
    sq = make_tour.square_up(box); assert len(sq) == 4 and np.allclose(np.sort(np.round(sq, 1), 0), [[0, 0], [0, 0], [4, 3], [4, 3]], atol=0.06)


def test_a_straightened_wall_never_stands_on_the_walk():
    walk = np.array([[x, 1.35, 3.8] for x in np.arange(1, 5, 0.1)])                        # walked 20 cm from the top wall
    for sq in (np.array([[0, 0], [6, 0], [6, 4], [0, 4.]]), np.array([[0, 0], [0, 4], [6, 4], [6, 0.]])):   # the outline either way round
        P, left = make_tour.clear_of_walk(sq, walk); assert left == 0
        top = np.isclose(sq[:, 1], 4); assert np.allclose(P[top, 1], 3.8 + 0.42, atol=1e-6) and np.allclose(P[~top], sq[~top])   # that wall out to 42 cm; the rest stay
        over = np.r_[walk, [[x, 1.35, 4.2] for x in np.arange(2, 3, 0.1)]]                  # and once 20 cm past where the wall was put
        P2, l2 = make_tour.clear_of_walk(sq, over); assert l2 == 0 and np.allclose(P2[top, 1], 4.2 + 0.42, atol=1e-6)
    # a stepped outline with the walk tight in the corner of the step: every point ends up clear, nothing folds over
    st = np.array([[0, 0], [8, 0], [8, 3], [5, 3], [5, 3.3], [0, 3.3]], float); wk = np.array([[x, 1.35, 2.9] for x in np.arange(0.6, 7.6, 0.1)] + [[x, 1.35, 3.15] for x in np.arange(0.6, 4.9, 0.1)])
    P4, l4 = make_tour.clear_of_walk(st, wk); g, _, room = make_tour.walk_gap(P4, wk[:, [0, 2]])
    assert l4 == 0 and room and g.min() >= 0.42 - 1e-6 and make_tour._inside(P4, wk[:, [0, 2]]).all()
    area = lambda Q: 0.5 * abs(np.sum(Q[:, 0] * np.roll(Q[:, 1], -1) - np.roll(Q[:, 0], -1) * Q[:, 1])); assert area(st) < area(P4) < area(st) + 6
    # a column the walk goes round: its sides move inwards, away from the walk
    col = np.array([[2, 2], [3, 2], [3, 3], [2, 3.]]); rnd = np.array([[1.8, 1.35, z] for z in np.arange(1.5, 3.5, 0.1)])
    P5, l5 = make_tour.clear_of_walk(col, rnd); assert l5 == 0 and abs(P5[:, 0].min() - 2.22) < 1e-6 and np.allclose(P5[:, 0].max(), 3)
    zig = np.array([[0, 0], [10, 0], [10, 6], [6.5, 6], [5.6, 4.9], [4.4, 6.1], [3.3, 5.0], [2.2, 6.0], [0, 6.]])   # a frayed top edge, 5 m of zigzag
    out = make_tour.square_up(zig); d = np.roll(out, -1, 0) - out; ang = np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 90
    assert np.all(np.minimum(ang, 90 - ang) < 0.5), out                                   # steps, not one false slanted wall


def test_things_inside_are_their_own_straight_shapes():
    import collide, trimesh
    from scipy import ndimage
    Q, a, lo, hi, walk, yaw = _l_room(); A = make_tour.walk_area(Q, a, lo, hi, 3.0, walk, yaw=yaw)
    assert len(A['objects']) == 1, [o['top'] for o in A['objects']]                       # the table; the column is a wall, not a thing
    o = A['objects'][0]; th = np.radians(yaw); R = np.array([[np.cos(th), np.sin(th)], [-np.sin(th), np.cos(th)]]); P = o['poly'] @ R.T   # back in the room's own frame
    assert 0.6 <= o['top'] <= 0.85                                                         # it stops at the table top (its splats end at 0.65 m), not at the ceiling
    assert np.allclose(P.min(0), [5.5, 1.5], atol=0.12) and np.allclose(P.max(0), [6.5, 2.1], atol=0.12), P   # its own size: nothing bulges
    Hc = np.array(o['cells']['h']); assert (Hc > 0).sum() * 0.05 ** 2 > 0.5 and Hc.max() <= 0.85   # and its own height, cell by cell
    bound = [[*p, *q] for Pm in A['polys'] for p, q in zip(Pm.tolist(), np.roll(Pm, -1, 0).tolist())]
    parts, rep = collide.assemble(lo, hi, None, None, walk, 3.0, lambda *x: None, bound=bound, objects=A['objects'])
    assert rep['objects'] == 1 and rep['mesh_faces'] == 0
    tri = np.asarray(trimesh.util.concatenate(parts).triangles, float); assert collide.walk_test(tri, lo, hi, walk)['blocked'] == 0
    occ, org, cell = collide.occupancy(tri, lo, hi); mid = np.array([6.0, 1.8]) @ R        # the middle of the table, in the turned room
    assert collide.stopped(occ, org, cell, mid[0], mid[1], 0.0, 0.10)                       # a body cannot stand in the table
    beside = np.array([6.0, 2.7]) @ R; assert not collide.stopped(occ, org, cell, beside[0], beside[1], 0.0, 0.25)   # but 60 cm beside it is free


def test_prism_and_ear_clip():
    import collide
    L = np.array([[0, 0], [4, 0], [4, 2], [2, 2], [2, 4], [0, 4.]])
    for P in (L, L[::-1]):
        T = collide.ear_clip(P); assert abs(sum(0.5 * abs(np.cross(P[b] - P[a], P[c] - P[a])) for a, b, c in T) - 12.0) < 1e-9
    m = collide.prism(L, 0.75); assert len(m.faces) == 16 and np.allclose(m.bounds, [[0, 0, 0], [4, 0.75, 4]])


def test_a_phone_held_high_is_not_a_raised_floor():
    fl = np.array([(x, 0.0, z) for x in np.arange(0, 6, 0.05) for z in np.arange(0, 3, 0.05)])           # ground floor, x 0..6
    st = np.array([(x, 0.6, z) for x in np.arange(6, 9, 0.05) for z in np.arange(0, 3, 0.05)])           # a stage 0.6 m up, x 6..9 (no ground under it)
    Q = np.r_[fl, st]; a = np.ones(len(Q))
    walk = np.array([[x, 1.35, 1.5] for x in np.arange(0.5, 3, 0.1)] + [[x, 1.60, 1.5] for x in np.arange(3, 5.5, 0.1)] + [[x, 1.95, 1.5] for x in np.arange(6.5, 8.5, 0.1)])
    w, n = make_tour.ground_walk(walk, Q, a)
    assert n == 25 and np.allclose(w[:50, 1], 1.35)                                       # held high over the ground floor: back on it
    assert np.allclose(w[50:, 1], 1.95)                                                    # on the stage: stays up


def test_the_phone_held_over_a_counter_does_not_cut_it():
    Q, a, lo, hi, walk, yaw = _l_room(); th = np.radians(yaw); R = np.array([[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]])
    reach = np.array([[x, 1.35, 1.8] for x in np.arange(5.0, 7.0, 0.1)]); reach[:, [0, 2]] = reach[:, [0, 2]] @ R.T   # the phone goes right over the table
    A = make_tour.walk_area(Q, a, lo, hi, 3.0, np.r_[walk, reach], yaw=yaw)
    assert A['moved'] >= 8 and len(A['objects']) == 1
    P = A['objects'][0]['poly'] @ R                                                        # back in the room's own frame
    assert np.allclose(P.min(0), [5.5, 1.5], atol=0.12) and np.allclose(P.max(0), [6.5, 2.1], atol=0.12), P   # the table is whole
    g, _, room = make_tour.walk_gap(A['objects'][0]['poly'], A['walk'][:, [0, 2]]); assert not room and g.min() >= 0.25   # and the feet are beside it


def test_a_thing_keeps_its_own_shape_and_heights():
    import collide
    # a round table, 1 m across, 0.75 m high, with a 1.2 m lamp post in its middle; its outline has 16 sides
    t = np.radians(np.arange(0, 360, 22.5)); poly = np.c_[5 + 0.5 * np.cos(t), 5 + 0.5 * np.sin(t)]
    ii, jj = np.mgrid[0:20, 0:20]; cx, cz = 4.5 + (ii + 0.5) * 0.05, 4.5 + (jj + 0.5) * 0.05; r2 = (cx - 5) ** 2 + (cz - 5) ** 2
    H = np.where(r2 <= 0.25, 0.75, 0.0); H[r2 <= 0.01] = 1.2
    m = collide.shape(poly, dict(x0=4.5, z0=4.5, res=0.05, h=H.tolist())); V = np.asarray(m.vertices)
    assert abs(V[:, 1].max() - 1.2) < 1e-6 and np.isclose(V[:, 1], 0.75).any() and V[:, 1].min() == 0     # floor, table top and the post on it
    assert np.hypot(V[:, 0] - 5, V[:, 2] - 5).max() <= 0.5 + 0.08                                          # round: nothing sticks out to a square's corner
    occ, o, cell = collide.occupancy(np.asarray(m.triangles, float), np.array([3, 0, 3.]), np.array([7, 3, 7.]))
    assert collide.stopped(occ, o, cell, 5.0, 5.0, 0.0, 0.10) and not collide.stopped(occ, o, cell, 5.0 + 0.45, 5.0 + 0.45, 0.0, 0.10)   # the corner a box would fill is free


def _tiers():
    """A hall of tiers, 8 x 6 m: a flat front 2 m deep, then six tiers 1 m deep, each 0.15 m higher (the last 0.9 m up), walls
    all round to 3.2 m; on tiers 2 and 4 a row of seats (0.35 m deep, 0.3 to 0.75 m above its tread) from z = 1.2 to 4.8.
    Walked across the front and along every tier, phone 1.35 m above the tread. -> (Q, a, lo, hi, cams)"""
    pts = []; tread = lambda x: 0.0 if x < 2 else 0.15 * (int(x - 2) + 1)
    for x in np.arange(0.02, 8, 0.04):
        for z in np.arange(0.02, 6, 0.04): pts.append((x, tread(x), z))
    for x0, z0, x1, z1 in ((0, 0, 8, 0), (0, 6, 8, 6), (0, 0, 0, 6), (8, 0, 8, 6)):
        n = int(np.hypot(x1 - x0, z1 - z0) / 0.03) + 1
        for t in np.linspace(0, 1, n):
            for y in np.arange(0.05, 3.2, 0.1): pts.append((x0 + t * (x1 - x0), y, z0 + t * (z1 - z0)))
    for xr in (3.6, 5.6):
        for x in np.arange(xr, xr + 0.35, 0.03):
            for z in np.arange(1.2, 4.8, 0.03):
                for y in np.arange(0.3, 0.76, 0.05): pts.append((x, tread(x) + y, z))
    cams = [[1.0, 1.35, z] for z in np.arange(0.6, 5.4, 0.15)]
    for k in range(6):
        x = 2.2 + k; zs = np.arange(0.6, 5.4, 0.15); cams += [[x, tread(x) + 1.35, z] for z in (zs if k % 2 == 0 else zs[::-1])]
    Q = np.array(pts); return Q, np.ones(len(Q)), np.r_[-1.0, 0, -1.0], np.r_[9.0, 3.4, 7.0], np.array(cams)


def test_one_level_has_no_floor_levels():
    Q, a, lo, hi, walk, _ = _l_room()
    assert make_tour.floor_levels(Q, a, lo, hi, walk) is None                              # the hall: nothing changes for a flat place


def test_tiers_are_floor_not_things_and_the_rows_on_them_are():
    import collide, trimesh
    Q, a, lo, hi, cams = _tiers(); lev = make_tour.floor_levels(Q, a, lo, hi, cams)
    assert lev is not None and lev['lo'] <= 0.05 and 0.8 <= lev['hi'] <= 1.0, lev and (lev['lo'], lev['hi'])
    u0, shape = make_tour._area_grid(lo, hi); F = lev['F']; at = lambda x, z: float(F[int((x - u0[0]) / 0.05), int((z - u0[1]) / 0.05)])
    assert abs(at(1.0, 3.0)) < 0.05 and abs(at(4.5, 3.0) - 0.45) < 0.12 and abs(at(7.5, 3.0) - 0.9) < 0.12      # front, third tier, last tier
    assert np.allclose(lev['walk'][:, 1] - 1.35, [at(x, z) for x, _, z in lev['walk']], atol=1e-6)               # the walk stands on that floor
    A = make_tour.walk_area(Q, a, lo, hi, 3.2, lev['walk'], floor=F)
    assert A is not None and 40 <= A['area_m2'] <= 49, A and A['area_m2']                                          # the whole hall (48 m2), tiers and all
    rows = [o for o in A['objects'] if np.ptp(np.asarray(o['poly'])[:, 1]) > 2.5]
    assert len(A['objects']) == len(rows) == 2, [np.ptp(np.asarray(o['poly']), 0).round(2).tolist() for o in A['objects']]
    for o, x in zip(sorted(rows, key=lambda o: o['base']), (3.6, 5.6)):
        t = 0.15 * (int(x - 2) + 1); assert abs(o['base'] - t) < 0.12 and abs(o['top'] - (t + 0.75)) < 0.15, (o['base'], o['top'], t)   # from its tread to its own top
    assert A['floor'] and abs(np.max(A['floor']['h']) - lev['hi']) < 0.05
    segs = [[*p, *q] for Pm in A['polys'] for p, q in zip(Pm.tolist(), np.roll(Pm, -1, 0).tolist()) if np.hypot(q[0] - p[0], q[1] - p[1]) >= 0.05]
    parts, rep = collide.assemble(lo, hi, None, None, A['walk'], 3.2, lambda *a_: None, None, bound=segs, objects=A['objects'], floor=A['floor'])
    assert rep['ground_faces'] > 100 and 0.8 <= rep['ground_top'] <= 1.0
    T = collide.walk_test(np.asarray(trimesh.util.concatenate(parts).triangles, float), lo, hi, A['walk'])
    assert T['blocked'] == 0 and T['tight'] == 0, T['snags'][:6]                                                 # the whole walk, on every tier
    g = collide.ground(A['floor']); V = np.asarray(g.vertices); n = np.cross(*(np.asarray(g.triangles)[:, 1:] - np.asarray(g.triangles)[:, :1]).transpose(1, 0, 2))
    assert (n[:, 1] > 0).all() and V[:, 1].min() >= -1e-6                                                        # one sheet, facing up, never under the slab


def test_positions_filmed_far_apart_are_not_joined():
    import collide
    w = np.array([[x, 1.35, 0.0] for x in np.arange(0, 30, 0.2)] + [[x, 1.35, 4.0] for x in np.arange(30, 0, -0.2)])   # 300 positions 0.2 m apart, one jump of 4 m
    d = collide.dense(w, 0.1); assert abs(collide.jump(w) - 0.6) < 1e-6 and not ((d[:, 2] > 0.3) & (d[:, 2] < 3.7)).any()
    k = np.array([[0, 1.35, 0.0], [2.3, 1.35, 0], [4.6, 1.35, 0.5], [6.9, 1.35, 0]])                                 # keyframes metres apart: joined as before
    assert collide.jump(k) == 3.0 and len(collide.dense(k, 0.1)) > 60
