"""final/mirror.py: the mirrored copy is exactly the room seen in a flat mirror (positions, shapes, view-dependent colour), and the
bake removes only what is seen through the glass."""
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'colab', 'real_scenes', 'final'))
import mirror

C0 = 0.28209479177387814
rng = np.random.default_rng(3)


def splats(n, lo, hi):
    q = rng.normal(size=(n, 4))
    return dict(means=rng.uniform(lo, hi, size=(n, 3)), quats=q, scales=rng.normal(-3, 0.5, size=(n, 3)), opacities=rng.normal(size=n),
                sh0=rng.normal(size=(n, 1, 3)), shN=rng.normal(size=(n, 15, 3)) * 0.3)


def colour(s, i, d):
    """3DGS colour of splat i seen along unit directions d (m,3)."""
    return 0.5 + C0 * s['sh0'][i, 0] + mirror.sh_basis(d) @ s['shN'][i]


# a mirror on the wall x = 2 (glass 1 m wide, 1.2 m high), the room on the x < 2 side
CORNERS = [[2, 0.6, -0.5], [2, 0.6, 0.5], [2, 1.8, 0.5], [2, 1.8, -0.5]]
M = mirror.frame(CORNERS, inside=[0, 1.5, 0])


def test_frame_finds_the_plane_and_the_room_side():
    assert np.allclose(M['n'], [-1, 0, 0]) and np.allclose(M['c'], [2, 1.2, 0])
    assert np.allclose(sorted(np.ptp(M['poly'], 0)), [1.0, 1.2])


def test_reflected_colour_is_the_real_colour_seen_along_the_mirrored_ray():
    s = splats(20, -1, 1); new = mirror.reflect(s, M, np.ones(20, bool))
    d = rng.normal(size=(50, 3)); d /= np.linalg.norm(d, axis=1, keepdims=True)
    for i in range(20): assert np.allclose(colour(new, i, d), colour(s, i, d @ M['M'].T), atol=1e-6)


def test_reflected_shape_is_M_sigma_M_and_a_proper_rotation():
    s = splats(30, -1, 1); new = mirror.reflect(s, M, np.ones(30, bool))
    cov = lambda q, sc: np.einsum('nij,nj,nkj->nik', mirror.quat_to_mat(q), np.exp(2 * sc), mirror.quat_to_mat(q))
    assert np.allclose(cov(new['quats'], new['scales']), M['M'] @ cov(s['quats'], s['scales']) @ M['M'], atol=1e-9)
    assert np.allclose(np.linalg.det(mirror.quat_to_mat(new['quats'])), 1)
    assert np.allclose(new['means'][:, 0], 4 - s['means'][:, 0]) and np.allclose(new['means'][:, 1:], s['means'][:, 1:])


def test_mirroring_twice_gives_the_same_splats():
    s = splats(25, -1, 1); k = np.ones(25, bool); back = mirror.reflect(mirror.reflect(s, M, k), M, k)
    assert np.allclose(back['means'], s['means']) and np.allclose(back['shN'], s['shN'], atol=1e-9)
    R0, R1 = mirror.quat_to_mat(s['quats']), mirror.quat_to_mat(back['quats'])
    S = np.exp(2 * s['scales']); assert np.allclose(np.einsum('nij,nj,nkj->nik', R0, S, R0), np.einsum('nij,nj,nkj->nik', R1, S, R1), atol=1e-9)


def test_bake_swaps_the_fake_room_for_the_mirrored_real_one_and_leaves_the_rest():
    room = splats(4000, [-2, 0, -2], [1.9, 2.5, 2])                       # the real room, in front of the mirror
    fake = splats(500, [2.3, 0.8, -0.3], [3.5, 1.6, 0.3])                 # the blurry room 3DGS learned behind the glass
    beside = splats(200, [2.3, 0.2, 3.5], [3.0, 2.0, 4.5])                # behind the wall, far to the side: not seen through the glass
    s = {k: np.concatenate([room[k], fake[k], beside[k]]) for k in room}
    out, rep = mirror.bake(s, [dict(corners=CORNERS, inside=[0, 1.5, 0])], depth=2.0)
    X = out['means']
    def has(blob): return np.isin(X.view([('', X.dtype)] * 3), blob['means'].view([('', X.dtype)] * 3)).ravel()
    assert not has(fake).any(), 'the fake room is gone'
    assert has(room).sum() == 4000 and has(beside).sum() == 200, 'the real room and what is not behind the glass stay'
    assert rep[0]['removed'] == 500 and rep[0]['mirrored_in'] > 0
    new = X[~has(room) & ~has(beside)]
    assert (new[:, 0] > 2.03).all() and len(new) == rep[0]['mirrored_in']
    img = room['means'] * [-1, 1, 1] + [4, 0, 0]; inside = mirror.seen_through(img, M, 2.0)
    assert rep[0]['mirrored_in'] == int(inside.sum())


def test_glass_box_reaches_the_floor_and_sits_behind_the_glass():
    V, F = mirror.glass_box(M, floor=0.0)
    assert np.isclose(V[:, 1].min(), 0.0) and np.isclose(V[:, 1].max(), 1.8)
    assert (V[:, 0] >= 2 - 1e-9).all() and np.isclose(V[:, 0].max(), 2.05) and F.shape == (12, 3)
