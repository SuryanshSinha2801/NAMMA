"""16 Dec: measured shapes (v3/shapes/<run>.json) are a closed room no route leaves, and they win over the filmed walk."""
import json, os, sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__)); RS = os.path.join(HERE, '..', '..', 'colab', 'real_scenes'); sys.path[:0] = [os.path.join(RS, 'final'), os.path.join(RS, 'v3')]
import collide, exact_shapes, navgrid

RUN = '20261215-1911'; BOX = [-16.95, -0.228, -6.853, 10.031, 4.787, 5.5]


def inside(poly, x, z):
    r = False
    for (a, b), (c, d) in zip(poly, poly[1:] + poly[:1]):
        if (b > z) != (d > z) and x < (c - a) * (z - b) / (d - b) + a: r = not r
    return r


@pytest.fixture
def tour(tmp_path):
    import trimesh
    t = str(tmp_path); json.dump(dict(box=BOX), open(f'{t}/walls.json', 'w'))
    # a walk straight through the middle counter, over the desk and out of the room, as the phone's track has it
    json.dump(dict(box=BOX, walk=[[4, 1.35, -2], [1, 0.95, 0], [1, 1.35, 1.2], [-0.5, 1.35, -4.4], [4, 1.35, -2], [5.5, 1.35, -1], [8.4, 1.35, -1]]), open(f'{t}/plan.json', 'w'))
    json.dump(dict(pois=[dict(id='gm-door-3', name='Door 3', pos=[10.4, 1.2, -4])]), open(f'{t}/pois_ai.json', 'w'))
    assert exact_shapes.apply(t, RUN, say=lambda *a: None) == ['walls.json', 'shapes.json', 'pois_ai.json']
    w = json.load(open(f'{t}/walls.json')); path = navgrid.camera_path(t)
    parts, _ = collide.assemble(np.array(BOX[:3]), np.array(BOX[3:]), w, None, path, w['height'], lambda *a: None, None, bound=w['bound'], objects=w['objects'])
    trimesh.util.concatenate(parts).export(f'{t}/collision.glb'); assert navgrid.write(t)
    return t, w


def test_no_walkable_floor_outside_the_room_or_inside_a_thing(tour):
    t, w = tour; n = navgrid.decode(json.load(open(f'{t}/nav.json'))); iz, ix = np.nonzero(n['grid']); assert 50 < len(ix) * n['cell'] ** 2 < w['area_m2']
    for a, b in zip(ix, iz):
        x, z = n['x0'] + (a + .5) * n['cell'], n['z0'] + (b + .5) * n['cell']; assert inside(w['outline'], x, z), (x, z)
        for o in w['objects']:
            if o['top'] > 0.2 and o.get('base', 0) < 1.7: assert not inside(o['poly'], x, z), (o['name'], x, z)
    for x, z in ((1.0, -1.0), (1.0, 0.9), (-1.6, 0.0), (3.6, 0.0)): assert navgrid.snap(n, x, z, 0.1), 'the way round the counter is open'


def test_walk_test_passes_and_pins_have_a_place_to_stand(tour):
    t, w = tour; r = collide.check(t, lambda *a: None); assert r['blocked'] == 0, r['snags']
    p = json.load(open(f'{t}/pois_ai.json'))['pois'][0]; assert inside(w['outline'], *p['stand']) and p['pos'][0] > 10


def test_a_run_without_shapes_is_left_alone(tmp_path):
    assert exact_shapes.apply(str(tmp_path), 'no-such-run') == [] and not os.listdir(tmp_path)


def test_both_stairs_lead_to_their_doors(tour):
    t, w = tour; n = navgrid.decode(json.load(open(f'{t}/nav.json'))); start = navgrid.cell_of(n, 4.0, 0.0)
    for x, z in ((4.4, 4.5), (-2.1, 4.5)):
        c = navgrid.cell_of(n, x, z); assert navgrid.reachable(n, start, c) and abs(n['floor'][c[1], c[0]] - 0.89) < 0.06
    assert {p['id'] for p in json.load(open(f'{t}/pois_ai.json'))['pois']} >= {'hall-stairs-door-1', 'hall-stairs-door-2'}


def test_there_is_a_ceiling_over_every_walkable_cell(tour):
    import trimesh
    t, w = tour; n = navgrid.decode(json.load(open(f'{t}/nav.json'))); iz, ix = np.nonzero(n['grid'])
    occ, o, cell = collide.occupancy(np.asarray(trimesh.load(f'{t}/collision.glb', force='mesh').triangles, float), np.array(BOX[:3]), np.array(BOX[3:]))
    x, z = n['x0'] + (ix + .5) * n['cell'], n['z0'] + (iz + .5) * n['cell']; a, b = int((2.2 - o[1]) / cell), int((3.6 - o[1]) / cell)
    assert occ[((z - o[2]) / cell).astype(int), ((x - o[0]) / cell).astype(int), a:b].any(1).all()


# ---- the auditorium (17 Dec): tiers, rows of seats, a ramp and a stage, a thin walker
VENUE = '20261217-0427'; VBOX = [-7.048, -0.649, -7.295, 6.204, 13.636, 6.94]


@pytest.fixture(scope='module')
def venue(tmp_path_factory):
    import trimesh
    t = str(tmp_path_factory.mktemp('venue')); json.dump(dict(box=VBOX), open(f'{t}/walls.json', 'w'))
    j = json.load(open(os.path.join(RS, 'v3', 'shapes', f'{VENUE}.json'))); (a, b), (c, d) = j['axes']; m = lambda u, v, y=1.4: [u * a + v * c, y, u * b + v * d]
    # up the left aisle, along three gaps between rows, down the right aisle, up the stage steps, over the stage; once straight over the rows
    walk = [m(*p) for p in ((-3.5, 1.5), (-3.5, -5.2), (2.95, -5.0), (2.95, 1.6), (-3.4, .55), (2.95, .6), (2.8, 2.2), (2.6, 3.2), (0, 4.5), (-2.8, 5.63), (0, 3.5), (0, -4))]
    json.dump(dict(box=VBOX, walk=walk), open(f'{t}/plan.json', 'w')); exact_shapes.apply(t, VENUE, say=lambda *a: None)
    w = json.load(open(f'{t}/walls.json')); P = navgrid.camera_path(t)
    parts, rep = collide.assemble(np.array(VBOX[:3]), np.array(VBOX[3:]), w, None, P, w['height'], lambda *a: None, None, bound=w['bound'], objects=w['objects'])
    trimesh.util.concatenate(parts).export(f'{t}/collision.glb'); assert navgrid.write(t)
    return t, w, m


def test_tiers_hold_and_every_row_of_seats_can_be_walked_along(venue):
    t, w, m = venue; n = navgrid.decode(json.load(open(f'{t}/nav.json'))); at = lambda u, v: (lambda p: navgrid.cell_of(n, p[0], p[2]))(m(u, v)); s = at(0, 1.6)
    for v, y in ((-5.4, .79), (-3.6, .58), (-1.2, .29), (.4, .11), (1.6, 0)):
        c = at(-3.5, v); assert navgrid.reachable(n, s, c) and abs(n['floor'][c[1], c[0]] - y) < .07, v
    rows = [o for o in json.load(open(os.path.join(RS, 'v3', 'shapes', f'{VENUE}.json')))['objects'] if o['name'].startswith('seats')]; mid = lambda o, i, k: (o['poly'][i][1] + o['poly'][k][1]) / 2
    for a, b in zip(rows[1:], rows[2:]):                                                   # (the gap before the last row is 28 cm: a visitor fits, no route goes there)
        v = (mid(a, 2, 3) + mid(b, 0, 1)) / 2; assert any(navgrid.reachable(n, s, at(0, v + e)) for e in (-.05, 0, .05)), (a['name'], v)
    for u, v, y in ((2.8, 3.1, .31), (0, 5, .31), (-2.8, 5.63, .31)): c = at(u, v); assert navgrid.reachable(n, s, c) and abs(n['floor'][c[1], c[0]] - y) < .06, (u, v)


def test_venue_walk_is_free_and_nothing_walkable_is_outside_or_in_a_seat(venue):
    t, w, m = venue; r = collide.check(t, lambda *a: None); assert r['blocked'] == 0, r['snags']
    n = navgrid.decode(json.load(open(f'{t}/nav.json'))); iz, ix = np.nonzero(n['grid']); q = np.c_[n['x0'] + (ix + .5) * n['cell'], n['z0'] + (iz + .5) * n['cell']]
    assert navgrid.in_poly(w['outline'], q).all()
    for o in w['objects']:
        if o['name'].startswith('seats'): assert not navgrid.in_poly(o['poly'], q).any(), o['name']


def test_a_measured_wall_stands_behind_its_face():
    import trimesh
    sq = [[0, 0], [4, 0], [4, 3], [0, 3]]
    for P in (sq, sq[::-1]):
        segs = [[*a, *b] for a, b in zip(P, P[1:] + P[:1])]; V = np.concatenate([collide.wall_box(s, 2, .24).vertices for s in collide.outside(segs, P, .12)])
        assert not ((V[:, 0] > 1e-6) & (V[:, 0] < 4 - 1e-6) & (V[:, 2] > 1e-6) & (V[:, 2] < 3 - 1e-6)).any()


def test_a_section_pushed_along_a_line_is_closed_and_follows_the_floor():
    e = collide.extrude([[0, .8], [.1, .8], [.4, .45], [.3, 0], [.2, 0]], [0, 0, 5, 0], [0, .1]); assert e.is_watertight and abs(e.bounds[1][1] - .9) < 1e-9 and abs(e.bounds[1][2] - .4) < 1e-9
