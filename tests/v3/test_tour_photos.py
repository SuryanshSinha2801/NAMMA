"""Real-photo detail (12 Dec): the tour carries every filmed frame with its camera, and the page code goes in.

The camera convention matters most: photo_overlay.js projects a room point P into a frame with x = R^T (P - c), u = fx x/z + cx,
v = fy y/z + cy (OpenCV: right, down, forward). A point straight ahead of a frame must land on its principal point, and a point
to its right on a larger u.
"""
import json, os, sys
import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'colab', 'real_scenes', 'final'))
Image = pytest.importorskip('PIL.Image')


def project(cam, meta, P):
    c, R = np.array(cam[:3]), np.array(cam[3:]).reshape(3, 3)
    x = R.T @ (np.asarray(P, float) - c)
    return meta['fx'] * x[0] / x[2] + meta['cx'], meta['fy'] * x[1] / x[2] + meta['cy'], x[2]


def test_photos_writes_frames_and_cameras_in_the_overlays_convention(tmp_path):
    import make_tour
    src = []
    for i in range(3):
        f = tmp_path / f'f{i}.jpg'; Image.new('RGB', (1440, 808), (40 * i, 80, 120)).save(f); src.append(str(f))
    yaw = np.radians([0, 30, -45])
    rot = []                                   # columns: right, down, forward in room coordinates (y up); forward +z at yaw 0
    for a in yaw:
        fwd = np.array([np.sin(a), 0, np.cos(a)]); down = np.array([0, -1, 0.]); right = np.cross(down, fwd)
        rot.append(np.stack([right, down, fwd], 1))
    pos = np.array([[0, 1.35, 0], [1, 1.35, 2], [-2, 1.35, 1]], float)
    K = np.array([[1000, 0, 720], [0, 1000, 404], [0, 0, 1.]])
    tour = tmp_path / 'tour'; tour.mkdir()
    make_tour.photos(src, pos, np.array(rot), K, 1440, 808, str(tour), long=720)
    meta = json.load(open(tour / 'photos.json'))
    assert (meta['w'], meta['h']) == (720, 404) and abs(meta['fx'] - 500) < 1e-6 and abs(meta['cx'] - 360) < 1e-6
    assert len(meta['files']) == 3 and all(os.path.isfile(tour / f) for f in meta['files'])
    assert Image.open(tour / meta['files'][0]).size == (720, 404)
    for cam, a, p in zip(meta['cams'], yaw, pos):
        fwd = np.array([np.sin(a), 0, np.cos(a)]); right = np.cross([0, -1, 0.], fwd)
        u, v, z = project(cam, meta, p + 3 * fwd)
        assert abs(u - meta['cx']) < 0.05 and abs(v - meta['cy']) < 0.05 and z > 0      # straight ahead: the principal point
        u2, v2, _ = project(cam, meta, p + 3 * fwd + 0.5 * right)
        assert u2 > u + 50                                                                 # to the right: further right in the picture
        u3, v3, _ = project(cam, meta, p + 3 * fwd + np.array([0, 0.5, 0]))
        assert v3 < v - 50                                                                 # up in the room: up in the picture


def test_photo_layer_goes_into_the_page():
    import make_tour
    js = make_tour._places_js()
    assert 'phTick' in js and "fetch('./photos.json'" in js
