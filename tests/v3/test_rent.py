"""The rented-machine path (v3/rent_gpu.py) and what run.py gained for the venue's big videos (15 Dec): pure parts only."""
import json, os, shutil, subprocess, sys
import pytest
HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, '../../colab/real_scenes/final')); sys.path.insert(0, os.path.join(HERE, '../../colab/real_scenes/v3'))
import frames as F, fast_patch, rent_gpu


def make(path, src='testsrc2', d=2):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'{src}=s=640x360:r=30', '-t', str(d), '-c:v', 'libx264', '-pix_fmt', 'yuv420p', path], check=True); return path


def test_prelude_puts_settings_and_links_first_and_keeps_run_py():
    code = open(os.path.join(HERE, '../../colab/real_scenes/v3/run.py')).read()
    out = rent_gpu.prelude(code, {'FAST': '1'}, [dict(dir='x', tar=['u'])])
    i = out.index(rent_gpu.FIRST); head = out[i + len(rent_gpu.FIRST):].split('\n')
    assert head[0].startswith('os.environ.update({"FAST": "1"})') and head[1].startswith('NAMMA_FETCH = ') and out.count('NAMMA_FETCH = ') == 1
    assert out[:i] == code[:code.index(rent_gpu.FIRST)] and out.endswith(code[code.index(rent_gpu.FIRST) + len(rent_gpu.FIRST):])
    compile(out, 'run.py', 'exec')


def test_run_py_reads_pieces_and_shards():
    code = open(os.path.join(HERE, '../../colab/real_scenes/v3/run.py')).read()
    for word in ("'cat' in _x", "'tar' in _x", 'PREP_STOP', 'SFM_CAP', 'SFM_LIMIT_MIN', 'FULL_FROM_VIDEO', 'FIT_H'): assert word in code, word


def test_shards_keep_order_and_size():
    plan = rent_gpu.shard_plan([('a', 400e6), ('b', 400e6), ('c', 900e6), ('d', 1)])
    assert plan == [['a'], ['b'], ['c'], ['d']] and rent_gpu.shard_plan([]) == []
    assert rent_gpu.shard_plan([('a', 1), ('b', 2), ('c', 3)], limit=10) == [['a', 'b', 'c']]


def test_full_token_trains_on_the_full_size_folder_only_if_there_is_one():
    r = fast_patch.recipe('fbg+dense+prior+full', 30000, True, None, '/data_full')
    assert r['data'] == '/data_full' and 'NM_CROP' not in r['env'] and r['grid'] == '--use-fused-bilagrid'
    r = fast_patch.recipe('fbg+full', 30000, True, None, None); assert r['data'] is None and any('no full-size' in n for n in r['notes'])


@pytest.mark.skipif(not shutil.which('ffmpeg'), reason='needs ffmpeg')
def test_two_videos_are_read_as_one_without_a_copy(tmp_path):
    a, b = make(str(tmp_path / 'a.mp4'), d=3), make(str(tmp_path / 'b.mp4'), 'mandelbrot', d=2); w = tmp_path / 'w'; w.mkdir()
    j = F.join_videos([a, b], str(w / 'joined.mp4'), say=lambda *x: None, link=True)
    assert j.get('linked') and j['video'].endswith('.ffconcat') and not os.path.exists(str(w / 'joined.mp4'))
    assert [os.path.basename(x) for x in F.listed(j['video'])] == ['part01.mp4', 'part02.mp4'] and F.listed(a) == []
    n, fps = F.count(j['video']); assert n == 150 and abs(fps - 30) < 0.01 and F.count(a)[0] == 90
    assert abs(F.probe(j['video'])['dur'] - 5.0) < 0.2
    k, pick = F.from_video_smart(j['video'], str(w / 'img'), 20, 320, n, fps, cand=str(w / 'cand'))
    at = json.load(open(str(w / 'cand' / 'pick.json')))['at']
    assert k >= 10 and min(at) < 90 <= max(at) < 150, 'frames must come from both videos'
    m, fw, fh = F.full_size(j['video'], str(w / 'cand'), str(w / 'img'), str(w / 'full'))
    assert m == k and (fw, fh) == (640, 360) and sorted(os.listdir(str(w / 'full'))) == sorted(os.listdir(str(w / 'img')))
