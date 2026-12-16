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
