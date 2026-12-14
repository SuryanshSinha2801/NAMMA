"""Several videos of one venue joined into one walk (frames.join_videos, 12 Dec)."""
import os, shutil, subprocess, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../colab/real_scenes/final'))
import frames as F

pytestmark = pytest.mark.skipif(not shutil.which('ffmpeg'), reason='needs ffmpeg')


def make(path, src='testsrc', size='320x180', d=2, rot=None):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'{src}=s={size}:r=30:d={d}', '-c:v', 'libx264', path], check=True)
    if rot is not None:
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-display_rotation', str(rot), '-i', path, '-c', 'copy', path + '.r.mp4'], check=True)
        os.replace(path + '.r.mp4', path)
    return path


def test_same_settings_are_copied_in_order(tmp_path):
    a, b = make(str(tmp_path / 'a.mp4'), d=3), make(str(tmp_path / 'b.mp4'), 'testsrc2', d=2)
    j = F.join_videos([a, b], str(tmp_path / 'j.mp4'), say=lambda *x: None)
    assert j['copied'] and [p['start'] for p in j['parts']] == [0.0, 3.0] and [p['file'] for p in j['parts']] == ['a.mp4', 'b.mp4']
    assert abs(F.probe(j['video'])['dur'] - 5.0) < 0.2


def test_different_size_or_rotation_is_reencoded_to_the_first(tmp_path):
    a, c = make(str(tmp_path / 'a.mp4')), make(str(tmp_path / 'c.mp4'), rot=90)
    assert F.probe(c)['rot'] == 90
    j = F.join_videos([a, c], str(tmp_path / 'j.mp4'), say=lambda *x: None)
    p = F.probe(j['video']); assert not j['copied'] and (p['w'], p['h']) == (320, 180) and abs(p['dur'] - 4.0) < 0.2


def test_one_video_is_left_alone(tmp_path):
    a = make(str(tmp_path / 'a.mp4'))
    assert F.join_videos([a], str(tmp_path / 'j.mp4'))['video'] == a and not os.path.exists(tmp_path / 'j.mp4')
