"""16 Dec: the guided walk speaks with a recorded voice and never says "found by AI"."""
import json, os, shutil, sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__)); V3 = os.path.join(HERE, '..', '..', 'colab', 'real_scenes', 'v3'); sys.path.insert(0, V3)
import guide_voice

node = pytest.mark.skipif(not shutil.which('node'), reason='needs node')
AI = {'pois': [dict(id='gm-exit', name='EMERGENCY EXIT', pos=[0, 1, 0], source='ai'), dict(id='gm-door', name='Door 1', pos=[1, 1, 0], source='ai'),
               dict(id='gm-floor', name='3 FLOOR', pos=[2, 1, 0], source='ai'), dict(id='gone', name='Bin', pos=[2, 1, 0], source='ai')]}
MINE = {'pois': [dict(id='p1', name='Panel PSMB', pos=[3, 1, 0], note='Main switch, floor 2.'), dict(id='p2', name='Old mark', pos=[3, 1, 0], note='found by AI in 3 filmed views'),
                 dict(id='p3', name='Using this tour', pos=[3, 1, 0], category='help', card='Drag to look.')], 'removed': ['gone']}


def tour(tmp_path):
    json.dump(AI, open(tmp_path / 'pois_ai.json', 'w')); json.dump(MINE, open(tmp_path / 'pois.json', 'w')); return str(tmp_path)


@node
def test_sentences_are_spoken_names_without_the_ai_remark(tmp_path):
    s = guide_voice.sentences(tour(tmp_path)); text = ' | '.join(s)
    assert 'found by' not in text.lower() and 'filmed views' not in text and 'Bin' not in text and 'Using this tour' not in text
    assert 'First, the emergency exit.' in s and 'And finally, door 1.' in s and 'First, floor 3.' in s
    assert 'First stop: Panel PSMB. Main switch, floor 2.' in s and 'Next: Old mark.' in s                 # a typed name is said as typed
    assert len(s) == 5 * 3


def test_a_failed_sentence_is_left_to_the_device_and_old_files_go(tmp_path):
    def speak(voice, text):
        if text == 'b': raise OSError('no network')
        return b'x' * 2000
    (tmp_path / 'voice').mkdir(); (tmp_path / 'voice' / 'old.mp3').write_bytes(b'1')
    assert guide_voice.record(str(tmp_path), say=lambda *a: None, speak=speak, lines=['a', 'b']) == (1, 2)
    j = json.load(open(tmp_path / 'voice' / 'voice.json')); assert list(j['lines']) == ['a']
    assert sorted(os.listdir(tmp_path / 'voice')) == sorted(['voice.json', j['lines']['a']])
    calls = []; guide_voice.record(str(tmp_path), say=lambda *a: None, speak=lambda v, t: calls.append(t) or b'x' * 2000, lines=['a', 'b'])
    assert calls == ['b']                                                                             # what is recorded is not asked again


def test_publish_without_a_voice_leaves_the_tour_alone(tmp_path, monkeypatch):
    monkeypatch.delenv('TOUR_VOICE', raising=False); monkeypatch.setenv('TOUR_FOLDER', 'x')
    guide_voice.for_publish(str(tmp_path)); assert not (tmp_path / 'voice').exists()                   # updating in place: its recordings stay
    monkeypatch.delenv('TOUR_FOLDER'); guide_voice.for_publish(str(tmp_path))
    assert json.load(open(tmp_path / 'voice' / 'voice.json'))['lines'] == {}
    monkeypatch.setenv('TOUR_VOICE', 'x; rm'); guide_voice.for_publish(str(tmp_path), say=lambda *a: None)   # refused, and the publish goes on
