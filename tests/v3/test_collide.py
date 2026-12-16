import os
import sys
"""Walk collision by the "seen means solid" rule (final/collide.py, 10 Dec): no invisible walls, nothing solid where the
person filming walked, specks in the air removed, and a walk test that finds what is left. No GPU, no downloads."""
import json, os, sys
import numpy as np
import pytest

trimesh = pytest.importorskip('trimesh'); pytest.importorskip('scipy')
FIN = os.path.join(os.path.dirname(__file__), '..', '..', 'colab', 'real_scenes', 'final')
sys.path.insert(0, os.path.abspath(FIN))
import collide, navgrid                                                                   # noqa: E402

LO, HI, H = np.array([-0.5, -0.1, -0.5]), np.array([6.5, 2.8, 4.5]), 2.6                  # a 6 x 4 m room, plan corners (0,0)-(6,4)


def panel(x0, z0, x1, z1, y0=0.0, y1=2.6, step=0.1):
    """A real wall as the room mesh has it: a sheet of small triangles from the floor up."""
    L = np.hypot(x1 - x0, z1 - z0); n = max(1, int(round(L / step))); m = max(1, int(round((y1 - y0) / step)))
    t, y = np.meshgrid(np.linspace(0, 1, n + 1), np.linspace(y0, y1, m + 1), indexing='ij')
    V = np.stack([x0 + (x1 - x0) * t, y, z0 + (z1 - z0) * t], -1).reshape(-1, 3); i = np.arange(n * (m + 1)).reshape(n, m + 1)[:, :-1].ravel()
    F = np.concatenate([np.stack([i, i + 1, i + m + 1], 1), np.stack([i + 1, i + m + 2, i + m + 1], 1)])
    return trimesh.Trimesh(V, F, process=False)


def room():
    """Mesh: three real walls (z=0, x=6, z=4), nothing on the west side x=0 except a real doorway wall with a gap, a table
    blob lying on the filmed walk, a small speck hanging in the air, a bin on the floor."""
    parts = [panel(0, 0, 6, 0), panel(6, 0, 6, 4), panel(6, 4, 0, 4)]
    blob = trimesh.creation.box(extents=(0.4, 0.5, 0.4)); blob.apply_translation([3.0, 0.9, 2.0]); blob = blob.subdivide().subdivide()
    speck = trimesh.creation.box(extents=(0.1, 0.1, 0.1)); speck.apply_translation([4.5, 1.2, 3.0])
    bin_ = trimesh.creation.box(extents=(0.25, 0.4, 0.25)); bin_.apply_translation([5.5, 0.2, 0.5])
    return trimesh.util.concatenate(parts + [blob, speck, bin_])


WALLS = dict(walls=[[0, 0, 6, 0], [6, 0, 6, 4], [6, 4, 0, 4], [2, 0, 2, 4]],              # the last: a line of the plan with NOTHING there
             open=[[0, 4, 0, 0]], outline=[[0, 0], [6, 0], [6, 4], [0, 4]], height=H)
# the walk: in through the open west side, across the room (through the phantom line and the blob), out of the south wall's door
PATH = np.array([[-0.3, 1.35, 2.0], [1.0, 1.35, 2.0], [3.0, 1.35, 2.0], [5.0, 1.35, 2.0], [5.0, 1.35, 0.6], [5.0, 1.35, -0.3]])


def build(walls=WALLS, mesh=None, path=PATH):
    parts, rep = collide.assemble(LO, HI, walls, room() if mesh is None else mesh, path, H, say=lambda *a: None)
    return trimesh.util.concatenate(parts), rep


def solid_at(m, x, z, y=1.0, r=0.06):
    """Is there collision geometry near this point?"""
    p = navgrid.sample_triangles(np.asarray(m.triangles, float), 0.04)
    return bool((np.linalg.norm(p - [x, y, z], axis=1) < r).any())


def test_pieces_and_specks():
    m = room(); lab, n = collide.face_labels(m.vertices, m.faces); assert n == 6           # 3 walls, blob, speck, bin
    bad = collide.specks(m.vertices, m.faces); c = np.asarray(m.triangles_center)[bad]
    assert bad.sum() == 12 and np.allclose(c.mean(0), [4.5, 1.2, 3.0], atol=0.02)          # only the speck: the bin stands on the floor


def boxes(m):
    """Number of 12-face box pieces in a collision mesh (slab, fence sides, wall boxes)."""
    lab, n = collide.face_labels(m.vertices, m.faces); return int((np.bincount(lab) == 12).sum())


def test_open_side_is_free_real_walls_stop_you_at_their_own_surface():
    m, rep = build()
    assert not solid_at(m, 0.0, 1.0, 1.0, 0.1) and not solid_at(m, 0.0, 3.5, 1.0, 0.1)      # the open west side: no box at all
    assert solid_at(m, 3.0, 4.0) and solid_at(m, 6.0, 2.0) and solid_at(m, 1.0, 0.0)       # real walls: the mesh itself, at its own surface
    p = navgrid.sample_triangles(np.asarray(m.triangles, float), 0.04)                      # ... and no box standing in front of it:
    near = (np.abs(p[:, 2] - 4.0) < 0.2) & (p[:, 0] > 2.5) & (p[:, 0] < 5.5) & (p[:, 1] > 0.5) & (p[:, 1] < 2.0)
    assert np.abs(p[near, 2] - 4.0).max() < 0.01                                            # nothing but the wall's own sheet at z = 4
    assert rep['open_freed_m'] == 4.0 and rep['walls_by_mesh_m'] > 14


def test_a_wall_the_plan_shows_but_the_mesh_lacks_stays_solid_except_where_the_walk_went():
    """Plain white walls often have no mesh; a visitor still sees them (the plan is drawn from the splats), so they stop the
    walk. The line x = 2 is such a wall here, and the filmed walk goes through it at z = 2: a doorway."""
    m, rep = build()
    assert solid_at(m, 2.0, 0.6, 1.0, 0.1) and solid_at(m, 2.0, 3.4, 1.0, 0.1)             # solid away from the walk
    assert not solid_at(m, 2.0, 2.0, 1.0, 0.3) and rep['door_cuts'] >= 1 and rep['walls_boxed_m'] > 2.5   # open where the person went through


def test_nothing_solid_where_the_walk_went():
    m, rep = build()
    assert not solid_at(m, 3.0, 2.0, 0.9, 0.15) and rep['tunnel_faces'] > 0                # the blob on the walk is cut away
    assert not solid_at(m, 5.0, 0.0, 1.0, 0.2)                                             # the south wall's mesh is opened where the walk left
    assert solid_at(m, 4.0, 0.0) and solid_at(m, 5.8, 0.0)                                 # ... and only there
    assert rep['specks_faces'] == 12 and not solid_at(m, 4.5, 3.0, 1.2, 0.1) and solid_at(m, 5.5, 0.5, 0.2, 0.15)   # speck gone, bin kept


def test_fence_at_the_edge_of_the_scan_never_inside_the_room():
    m, _ = build(); b = m.bounds
    assert b[0][0] <= LO[0] - 0.4 and b[1][0] >= HI[0] + 0.4 and b[0][2] <= LO[2] - 0.4     # the slab and its fence reach past the room box
    assert solid_at(m, LO[0] - 0.45, 2.0, 1.0, 0.1) and solid_at(m, 3.0, HI[2] + 0.45, 1.0, 0.1)   # the fence is there (its faces are 6 cm either side) ...
    for x in (0.5, 1.0, 1.5, 2.5, 3.5): assert not solid_at(m, x, 2.0, 1.0, 0.2)            # ... and the walked middle of the room is free


def test_a_hole_in_a_real_wall_is_sealed_and_a_doorway_of_the_plan_stays_open():
    """The mesh shows the south wall with a 0.5 m hole (a body fits) and a 0.2 m one (nobody fits); the plan has that wall in
    two parts with a 1 m doorway between them (an open side)."""
    holes = trimesh.util.concatenate([panel(0, 0, 0.6, 0), panel(0.8, 0, 1.2, 0), panel(1.7, 0, 2.5, 0), panel(3.5, 0, 6, 0), panel(6, 0, 6, 4), panel(6, 4, 0, 4)])
    pts = collide.sample(holes.triangles)
    bare = collide.bare_pieces([0, 0, 2.5, 0], pts)
    assert len(bare) == 1 and 1.0 <= bare[0][0] <= 1.2 and 1.7 <= bare[0][2] <= 1.9         # only the 0.5 m hole, with overlap
    assert collide.bare_pieces([3.5, 0, 6, 0], pts) == [] and abs(collide.support([3.5, 0, 6, 0], pts) - 1.0) < 1e-9     # all mesh: no box
    walls = dict(walls=[[0, 0, 2.5, 0], [3.5, 0, 6, 0], [6, 0, 6, 4], [6, 4, 0, 4]], open=[[2.5, 0, 3.5, 0], [0, 4, 0, 0]], height=H)
    m, rep = build(walls=walls, mesh=holes, path=np.zeros((0, 3)))
    assert solid_at(m, 1.45, 0.0, 1.0, 0.1) and not solid_at(m, 3.0, 0.0, 1.0, 0.25)         # hole sealed by a box; the doorway open
    assert boxes(m) == 1 + 4 + 1 and rep['walls_boxed_m'] < 1.0                               # slab, fence, and that one small box


def test_no_mesh_keeps_the_plan_walls_but_never_the_open_side():
    parts, rep = collide.assemble(LO, HI, WALLS, None, np.zeros((0, 3)), H, say=lambda *a: None); m = trimesh.util.concatenate(parts)
    assert len(m.faces) == 12 * (1 + 4 + 4) and not solid_at(m, 0.0, 2.0, 1.0, 0.1)        # slab + fence + the plan's 4 walls; the open side free


def old_way():
    """As make_tour.collision() did until 10 Dec: a box on every plan side (open ones too) + the mesh as it came."""
    return trimesh.util.concatenate([collide.slab(LO, HI)] + [collide.wall_box(s, H) for s in WALLS['walls'] + WALLS['open']] + [room()])


def test_walk_test_finds_the_old_blocks_and_passes_the_new_collision():
    places = [('door', 1.0, 2.0), ('far corner', 5.0, 3.2), ('exit', 5.0, 0.8)]; box = list(LO) + list(HI)
    nav_of = lambda mesh: navgrid.build(np.asarray(mesh.triangles, float), box, PATH)
    old = old_way(); r0 = collide.walk_test(np.asarray(old.triangles, float), LO, HI, PATH, nav_of(old), places)
    on_walk = [s for s in r0['snags'] if s['on'] == 'filmed walk' and s['grade'] == 'blocked']
    assert not r0['ok'] and len(on_walk) >= 3                                               # the open side, the line at x = 2, the blob, the south wall
    new, _ = build(); r1 = collide.walk_test(np.asarray(new.triangles, float), LO, HI, PATH, nav_of(new), places)
    assert r1['ok'] and r1['blocked'] == 0 and r1['routes'] == 3 and r1['routes_none'] == 0, r1
    assert not [s for s in r1['snags'] if s['on'] == 'filmed walk'], r1                     # the filmed walk is clear, not even tight


def test_take_apart_gets_the_room_back_from_a_published_file(tmp_path):
    old = old_way(); back = collide.take_apart(old)
    assert len(back.faces) == len(room().faces) - 12 * 2                                    # the speck and the bin are 12-face boxes too and
    # go with the old wall boxes: a real mesh has no perfect boxes, so on a real tour only the slab and the old walls are taken out
    tour = tmp_path / 't'; tour.mkdir(); old.export(tour / 'collision.glb')
    json.dump(dict(scale=1.0, box=list(LO) + list(HI)), open(tour / 'plan.json', 'w')); json.dump(WALLS, open(tour / 'walls.json', 'w'))
    json.dump(dict(animTracks=[dict(keyframes=dict(values=dict(position=PATH.ravel().tolist())))], cameras=[]), open(tour / 'settings.json', 'w'))
    json.dump(dict(spots=[dict(title='Spot 1', x=1.0, z=2.0), dict(title='Spot 2', x=5.0, z=3.2)]), open(tour / 'overlay.json', 'w'))
    rep, chk = collide.rebuild(str(tour), say=lambda *a: None)
    assert chk['ok'] and rep['open_freed_m'] == 4.0 and os.path.exists(tour / 'collision_check.json') and os.path.exists(tour / 'nav.json')
    assert json.load(open(tour / 'collision.json'))['rule'] == 'seen'


def test_low_floor_patches_go_so_the_slab_is_the_only_floor():
    """15 Dec (owner: the avatar vibrates walking on the floor): the room mesh's floor lies in patches 3-15 cm above the slab;
    they go, so the walker stands on one flat floor. A sofa (taller than a step) and the bin stay."""
    rng = np.random.RandomState(0); tiles = []
    for x in np.arange(0.5, 5.5, 0.3):
        for z in np.arange(0.5, 3.5, 0.3):
            h = rng.uniform(0.03, 0.12); t = trimesh.Trimesh([[x, h, z], [x + 0.2, h + 0.02, z], [x, h, z + 0.2]], [[0, 1, 2]], process=False); tiles.append(t)
    sofa = trimesh.creation.box(extents=(1.6, 0.45, 0.8)); sofa.apply_translation([3.0, 0.225, 3.4])
    mesh = trimesh.util.concatenate([room(), sofa] + tiles)
    m, rep = build(walls=None, mesh=mesh)                                               # no plan walls: their boxes stand on the floor by design
    assert rep['floor_faces'] >= len(tiles)
    p = navgrid.sample_triangles(np.asarray(m.triangles, float), 0.04)
    inside = (p[:, 0] > 0.3) & (p[:, 0] < 5.7) & (p[:, 2] > 0.3) & (p[:, 2] < 2.9)
    assert not ((p[:, 1] > 0.005) & (p[:, 1] < 0.15) & inside & ~((np.abs(p[:, 0] - 5.5) < 0.2) & (np.abs(p[:, 2] - 0.5) < 0.2))).any()
    assert solid_at(m, 3.0, 3.4, y=0.45, r=0.1)                                         # the sofa's seat is still there to stand on
    assert solid_at(m, 5.5, 0.5, y=0.3, r=0.16)                                         # the bin too (its sides are 12.5 cm out)


def test_a_marked_mirror_is_solid_glass_and_the_fake_room_behind_it_goes():
    """15 Dec (owner: "in 3dgs people get inside it"): 3DGS makes a mirror a hole in the wall with a blurry room behind it, so the
    room mesh has an opening there and stuff beyond. Marked, the glass is solid down to the floor and that stuff is cut; the
    real walls around it stay."""
    east = [panel(6, 0, 6, 1.5), panel(6, 2.5, 6, 4), panel(6, 1.5, 6, 2.5, y0=1.8), panel(6, 1.5, 6, 2.5, y1=0.5)]   # mirror: z 1.5-2.5, y 0.5-1.8
    fake = panel(6.4, 1.6, 6.4, 2.4, y0=0.7, y1=1.6)                                     # the room "in" the mirror
    mesh = trimesh.util.concatenate([panel(0, 0, 6, 0), panel(6, 4, 0, 4), fake] + east)
    mir = [dict(corners=[[6, 0.5, 1.5], [6, 0.5, 2.5], [6, 1.8, 2.5], [6, 1.8, 1.5]], inside=[3, 1.4, 2])]
    m0, rep0 = build(walls=None, mesh=mesh)
    assert solid_at(m0, 6.4, 2.0) and not solid_at(m0, 6.0, 2.0, r=0.04)                  # unmarked: a hole you can walk through
    parts, rep = collide.assemble(LO, HI, None, mesh, PATH, H, say=lambda *a: None, mirrors=mir); m = trimesh.util.concatenate(parts)
    assert rep['mirrors'] == 1 and rep['mirror_faces'] >= len(fake.faces)
    assert not solid_at(m, 6.4, 2.0)                                                      # the fake room is gone
    assert solid_at(m, 6.02, 2.0) and solid_at(m, 6.02, 2.0, y=0.25)                       # the glass, and below it to the floor
    assert solid_at(m, 6.0, 0.8) and solid_at(m, 6.0, 3.2)                                 # the real wall beside it is untouched
    p = navgrid.sample_triangles(np.asarray(m.triangles, float), 0.04)
    assert not ((p[:, 0] > 6.1) & (p[:, 0] < 6.5) & (np.abs(p[:, 2] - 2.0) < 0.35) & (p[:, 1] > 0.6)).any()


def test_a_marked_mirror_cuts_only_what_the_filmed_cameras_saw_through_the_glass():
    """16 Dec: the old cut took a 70-degree cone behind the glass (a 6 m band at 1 m: real walls and rooms went with it). Now a
    face goes only if a filmed camera position looks at it THROUGH the glass, and never where someone filmed from its own side."""
    sys.path.insert(0, os.path.dirname(collide.__file__)); import mirror
    m = mirror.frame([[6, 0.5, 1.5], [6, 0.5, 2.5], [6, 1.8, 2.5], [6, 1.8, 1.5]], [3, 1.4, 2])
    cams = np.array([[3.0, 1.5, 2.0], [4.0, 1.5, 1.8], [2.0, 1.5, 2.3]])                  # the walk: in front of the mirror, 2-4 m away
    X = np.array([[6.5, 1.2, 2.0],        # straight behind the glass: fake room
                  [7.0, 1.2, 0.0],        # 1 m behind the plane but 2 m to the side: the old cone took it, no camera sees it through the glass
                  [5.5, 1.2, 2.0],        # in front of the glass: real
                  [6.5, 2.4, 2.0]])       # behind the plane above the mirror, out of every camera's line through the glass
    assert mirror.seen_through(X, m, 6.0).tolist() == [True, True, False, True]            # what it was
    assert mirror.seen_by(X, m, cams, 6.0).tolist() == [True, False, False, False]
    walked = np.concatenate([cams, [[6.8, 1.5, 2.0]]])                                    # the next room was filmed too (a joined building)
    assert mirror.seen_by(X, m, walked, 6.0).tolist() == [False, False, False, False]
    assert mirror.seen_by(X, m, np.zeros((0, 3)), 6.0).tolist() == [True, False, False, False]   # no cameras known: a 45-degree cone


def test_mirrors_of_reads_only_good_marks(tmp_path):
    good = dict(id='m1', corners=[[6, 0.5, 1.5], [6, 0.5, 2.5], [6, 1.8, 2.5], [6, 1.8, 1.5]], inside=[3, 1.4, 2])
    (tmp_path / 'pois.json').write_text(json.dumps(dict(pois=[], mirrors=[good, dict(id='x', corners=[[1, 2, 3]], inside=[0, 0, 0]), None, 'm'])))
    assert collide.mirrors_of(str(tmp_path)) == [dict(corners=good['corners'], inside=good['inside'])]
    assert collide.mirrors_of(str(tmp_path / 'nothing')) == []
