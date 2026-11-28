"""agent_relay/app.py: only tour pages may call it, limits hold, Gemini/ElevenLabs are called with the server's keys (never
echoed back), a retired Gemini model falls through to the next one. No network: httpx is replaced by a recorder."""
import importlib, os, sys

import pytest

fastapi = pytest.importorskip('fastapi')
from fastapi.testclient import TestClient  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), '..', '..', 'agent_relay')
TOUR = {'origin': 'https://jarvis2801-namma-tour.static.hf.space'}


class Resp:
    def __init__(self, code, js=None, content=b'', text=''):
        self.status_code, self._js, self.content, self.text = code, js, content, text
    def json(self):
        if self._js is None: raise ValueError('no json')
        return self._js


@pytest.fixture
def relay(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY', 'gk-secret'); monkeypatch.setenv('ELEVENLABS_API_KEY', 'el-secret')
    monkeypatch.setenv('GEMINI_MODEL', 'old-model,new-model'); monkeypatch.setenv('PER_MINUTE', '3'); monkeypatch.setenv('PER_DAY', '100')
    sys.path.insert(0, ROOT); app = importlib.reload(importlib.import_module('app')); sys.path.remove(ROOT)
    calls = []

    class Client:
        def __init__(self, **kw): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, **kw):
            calls.append((url, kw))
            if 'old-model' in url: return Resp(404, {'error': {'message': 'model not found'}})
            if 'generateContent' in url: return Resp(200, {'candidates': [{'content': {'role': 'model', 'parts': [{'text': 'OK'}]}}]})
            if 'text-to-speech' in url: return Resp(200, content=b'ID3mp3')
            if 'speech-to-text' in url: return Resp(200, {'text': 'नमस्ते', 'language_code': 'hin'})
            return Resp(500, {})

    monkeypatch.setattr(app.httpx, 'AsyncClient', Client)
    return TestClient(app.app), calls, app


def test_only_tour_pages(relay):
    c, calls, _ = relay
    body = {'contents': [{'role': 'user', 'parts': [{'text': 'hi'}]}]}
    assert c.post('/chat', json=body).status_code == 403                                    # no origin (curl, a script)
    assert c.post('/chat', json=body, headers={'origin': 'https://evil.example'}).status_code == 403
    assert c.post('/chat', json=body, headers=TOUR).status_code == 200
    assert c.post('/chat', json=body, headers={'origin': 'http://127.0.0.1:8765'}).status_code == 200   # local testing


def test_chat_uses_server_key_and_falls_through_retired_model(relay):
    c, calls, app = relay
    r = c.post('/chat', headers=TOUR, json={'contents': [{'role': 'user', 'parts': [{'text': 'hi'}]}], 'tools': [{'functionDeclarations': []}],
                                            'systemInstruction': {'parts': [{'text': 's'}]}, 'model': 'gemini-ultra-expensive'})
    assert r.status_code == 200 and r.json()['candidates'][0]['content']['parts'][0]['text'] == 'OK'
    urls = [u for u, _ in calls]
    assert 'old-model' in urls[0] and 'new-model' in urls[1]                                # 404 -> next model
    sent = calls[1][1]
    assert sent['params'] == {'key': 'gk-secret'} and 'model' not in sent['json']           # the page cannot pick the model
    assert set(sent['json']) == {'contents', 'tools', 'systemInstruction', 'generationConfig'}
    assert 'secret' not in r.text and app.state['model'] == 'new-model'
    assert c.get('/health').json()['answered_with'] == 'new-model' and 'secret' not in c.get('/health').text


def test_limits(relay):
    c, _, app = relay
    body = {'contents': [{'role': 'user', 'parts': [{'text': 'hi'}]}]}
    codes = [c.post('/chat', json=body, headers=TOUR).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]                                                     # PER_MINUTE=3
    app.hits.clear()                                                                         # a new minute
    big = {'contents': [{'role': 'user', 'parts': [{'text': 'x' * 4_100_000}]}]}
    assert c.post('/chat', json=big, headers=TOUR).status_code == 413
    app.hits.clear(); app.day['n'] = app.PER_DAY
    assert c.post('/chat', json=body, headers=TOUR).status_code == 429                      # daily cap for everyone


def test_voice(relay):
    c, calls, _ = relay
    r = c.post('/tts', headers=TOUR, json={'text': 'नमस्ते ' * 300})
    assert r.status_code == 200 and r.headers['content-type'] == 'audio/mpeg' and r.content == b'ID3mp3'
    url, kw = calls[-1]
    assert kw['headers'] == {'xi-api-key': 'el-secret'} and len(kw['json']['text']) <= 700
    r = c.post('/stt', headers=TOUR, files={'file': ('speech.webm', b'\x1a\x45' * 2000, 'audio/webm')})
    assert r.json() == {'text': 'नमस्ते', 'language_code': 'hin'}
    assert calls[-1][1]['data'] == {'model_id': 'scribe_v1'}


def test_provider_error_never_echoes_key(relay):
    _, _, app = relay
    msg = app._err(Resp(400, text='bad request for https://x/y?key=gk-secret&alt=json xi-api-key: el-secret'))
    assert 'gk-secret' not in msg and 'el-secret' not in msg
