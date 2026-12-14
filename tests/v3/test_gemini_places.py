"""gemini_places.py without the network: a synthetic room (a 6 x 3 x 5 m box), filmed cameras looking at its walls, and a
stand-in for Gemini's HTTP answer. Checks the box format, the lift onto the mesh, the two-view rule and the output file.
pytest -q --confcutdir=tests/v3 tests/v3/test_gemini_places.py"""
import json, os, sys
import numpy as np
import pytest

trimesh = pytest.importorskip('trimesh'); Image = pytest.importorskip('PIL.Image')
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, f'{ROOT}/colab/real_scenes/final')
import gemini_places as gp

W, H = 1280, 720; K = np.array([[900.0, 0, W / 2], [0, 900.0, H / 2], [0, 0, 1]])


def look(fwd):
    """Camera-to-room rotation of an OpenCV camera (x right, y down, z ahead) looking along fwd, room y up."""
    z = np.asarray(fwd, float); z /= np.linalg.norm(z); x = np.cross([0, 1.0, 0], z); x /= np.linalg.norm(x); y = np.cross(z, x)
    return np.stack([x, -np.cross(z, x), z], 1)


def box_room(tmp):
    m = trimesh.creation.box(extents=[6, 3, 5]); m.apply_translation([0, 1.5, 0]); m.invert()   # normals inward: we film from inside
    m.export(f'{tmp}/tour/collision.glb'); return m


def project(p, c, R):
    q = R.T @ (np.asarray(p) - c); u, v = K[0, 0] * q[0] / q[2] + K[0, 2], K[1, 1] * q[1] / q[2] + K[1, 2]; return u, v


@pytest.fixture
def scene(tmp_path):
    os.makedirs(tmp_path / 'tour'); os.makedirs(tmp_path / 'run' / 'images'); box_room(tmp_path)
    target = np.array([0.5, 1.2, 2.5])                       # a thing on the far wall (z = +2.5), at 1.2 m
    cams = [np.array([-1.5, 1.35, -1.0]), np.array([1.5, 1.35, -1.0]), np.array([0.0, 1.35, 1.8])]
    rots = [look(target - cams[0]), look(target - cams[1]), look([0, 0, -1.0])]   # the third looks away from it
    imgs = []
    for i in range(3):
        f = str(tmp_path / 'run' / 'images' / f'{i:04d}.jpg'); Image.new('RGB', (W, H), (90 + 40 * i, 90, 90)).save(f); imgs.append(f)
    np.savez(tmp_path / 'run' / 'cams_room.npz', pos=np.array(cams), rot=np.array(rots), K=K, size=[W, H], images=np.array(imgs))
    return tmp_path, target, cams, rots


def test_box_format_and_names_are_cleaned():
    t = json.dumps([{'label': 'Doors', 'box_2d': [100, 200, 600, 400]}, {'label': 'wall', 'box_2d': [0, 0, 1000, 1000]},
                    {'label': 'tiny', 'box_2d': [10, 10, 12, 12]}, {'label': 'Sign', 'box_2d': [1, 2, 300, 1200], 'text': 'EXIT'}, {'bad': 1}])
    out = gp.parse('```json\n' + t + '\n```')
    assert [o['label'] for o in out] == ['door', 'sign'] and out[0]['box'] == (200, 100, 400, 600) and out[1]['box'][2] == 1000
    assert gp.norm('Fire Extinguishers') == 'fire extinguisher' and gp.norm('Switches') == 'switch' and gp.norm('glass') == 'glass'
    assert gp.parse('not json') == [] and gp.parse('{"items": [{"label": "desk", "box_2d": [0,0,500,500]}]}')[0]['label'] == 'desk'


def test_a_ray_through_the_box_lands_on_the_thing(scene):
    tmp, target, cams, rots = scene; m = trimesh.load(f'{tmp}/tour/collision.glb', force='mesh')
    u, v = project(target, cams[0], rots[0]); box = ((u - 30) / W * 1000, (v - 30) / H * 1000, (u + 30) / W * 1000, (v + 30) / H * 1000)
    p = gp.lift(m, cams[0], gp.rays(box, K, (W, H), rots[0]))
    assert p is not None and np.linalg.norm(np.array(p) - target) < 0.05


@pytest.fixture(autouse=True)
def one_at_a_time(monkeypatch):            # the fake below tells frames apart by call order; the real run sends 6 at a time
    monkeypatch.setenv('GEMINI_PARALLEL', '1')


def fake_gemini(scene, label='fire extinguisher', text=''):
    tmp, target, cams, rots = scene; calls = []
    def post(url, body, key):
        calls.append(url); n = len(calls) - 1
        if 'gemini-3.8-flash' in url: return 404, 'gone'                                     # the first model name is retired
        i = min(n - 1, 2)                                                                        # call 0 was the retired name
        u, v = project(target, cams[i], rots[i]); items = []
        if 0 < u < W and 0 < v < H and (rots[i][:, 2] @ (target - cams[i])) > 0:
            items = [dict(label=label, box_2d=[(v - 40) / H * 1000, (u - 25) / W * 1000, (v + 40) / H * 1000, (u + 25) / W * 1000], text=text)]
        if i == 0: items.append(dict(label='door', box_2d=[100, 100, 900, 300]))               # a door seen by one frame only
        return 200, json.dumps(dict(candidates=[dict(content=dict(parts=[dict(text=json.dumps(items))]))]))
    return post, calls


def test_two_views_make_a_place_and_one_view_does_not(scene):
    tmp, target, cams, rots = scene; post, calls = fake_gemini(scene)
    out = gp.main(str(tmp / 'run'), str(tmp / 'tour'), k=3, key='k', post=post, say=lambda *a: None)
    p = json.load(open(tmp / 'tour' / 'pois_ai.json'))
    assert p == out and p['gemini']['model'] == 'gemini-3.6-flash' and p['gemini']['frames_asked'] == 3
    names = [q['name'] for q in p['pois']]; assert names == ['Fire extinguisher']                # the one-view door is not a place
    q = p['pois'][0]; assert np.linalg.norm(np.array(q['pos']) - target) < 0.1 and q['frames'] == [0, 1] and q['confidence'] == 'medium'
    assert q['source'] == 'ai' and q['id'] == 'gm-fire-extinguisher' and os.path.exists(tmp / 'tour' / q['thumb'])
    assert sum('gemini-3.8-flash' in c for c in calls) == 1                                    # a retired name is asked once, not per frame


def test_sign_text_names_the_place_and_existing_ai_places_are_kept(scene):
    tmp, target, cams, rots = scene
    json.dump(dict(pois=[dict(id='ai-projector', name='Projector', pos=[0, 2, 0])], not_found=[]), open(tmp / 'tour' / 'pois_ai.json', 'w'))
    post, _ = fake_gemini(scene, label='sign', text='Room 204')
    gp.main(str(tmp / 'run'), str(tmp / 'tour'), k=3, key='k', post=post, say=lambda *a: None)
    p = json.load(open(tmp / 'tour' / 'pois_ai.json'))
    assert [q['name'] for q in p['pois']] == ['Projector', 'Room 204'] and p['not_found'] == []


def test_no_key_does_nothing(scene, monkeypatch):
    monkeypatch.delenv('GEMINI_API_KEY', raising=False); tmp = scene[0]
    assert gp.main(str(tmp / 'run'), str(tmp / 'tour'), key=None) is None and not os.path.exists(tmp / 'tour' / 'pois_ai.json')
