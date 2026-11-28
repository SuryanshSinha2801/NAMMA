"""NAMMA assistant relay: keeps the Gemini and ElevenLabs keys on the server, so a public tour page can use them.

The tour page (agent_overlay.js) runs the conversation and the tools itself; this only forwards:
  POST /chat  {contents, tools, systemInstruction}  -> Gemini generateContent (fixed model list, size-capped)
  POST /tts   {text}                                -> ElevenLabs text-to-speech, audio/mpeg
  POST /stt   multipart file=<audio>                -> ElevenLabs speech-to-text {text, language_code}
  GET  /health                                       -> which keys are set, which model answered last (never the keys)
Only pages from *.static.hf.space (and localhost for testing) may call it, with a per-visitor and a daily limit, so the keys
cannot be used as a free open proxy from a browser.

Settings (Space secrets / variables): GEMINI_API_KEY, ELEVENLABS_API_KEY, GEMINI_MODEL (comma list, tried in order),
ELEVEN_TTS_MODEL, ELEVEN_VOICE, ALLOWED_ORIGINS (regex), PER_MINUTE, PER_DAY.
"""
import os, re, time
from collections import defaultdict, deque

import httpx
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

GEMINI_KEY = os.environ.get('GEMINI_API_KEY', '').strip()
ELEVEN_KEY = os.environ.get('ELEVENLABS_API_KEY', '').strip()
MODELS = [m.strip() for m in os.environ.get('GEMINI_MODEL', 'gemini-2.5-flash,gemini-2.0-flash').split(',') if m.strip()]
TTS_MODEL = os.environ.get('ELEVEN_TTS_MODEL', 'eleven_multilingual_v2')
VOICE = os.environ.get('ELEVEN_VOICE', 'JBFqnCBsd6RMkjVDRZzb')
ORIGINS = os.environ.get('ALLOWED_ORIGINS', r'https://[a-z0-9-]+\.static\.hf\.space|http://(127\.0\.0\.1|localhost)(:\d+)?')
PER_MINUTE, PER_DAY = int(os.environ.get('PER_MINUTE', 20)), int(os.environ.get('PER_DAY', 1500))
MAX_BODY, MAX_AUDIO, MAX_TEXT = 4_000_000, 5_000_000, 700
GEMINI = 'https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent'
ELEVEN = 'https://api.elevenlabs.io/v1'

app = FastAPI(title='NAMMA assistant relay')
app.add_middleware(CORSMiddleware, allow_origin_regex=ORIGINS, allow_methods=['GET', 'POST'], allow_headers=['content-type'])
allowed = re.compile(rf'^(?:{ORIGINS})$')
hits, day = defaultdict(deque), {'d': time.strftime('%Y-%m-%d'), 'n': 0}
state = {'model': None}


def guard(request: Request):
    """Browser pages of tours only, and limits: PER_MINUTE per visitor, PER_DAY in all."""
    origin = request.headers.get('origin', '')
    if not allowed.match(origin): raise HTTPException(403, 'this relay only answers NAMMA tour pages')
    who = (request.headers.get('x-forwarded-for', '') or (request.client.host if request.client else '')).split(',')[0].strip()
    now, q = time.time(), hits[who]
    while q and now - q[0] > 60: q.popleft()
    if len(q) >= PER_MINUTE: raise HTTPException(429, 'too many questions this minute: wait a little')
    today = time.strftime('%Y-%m-%d')
    if day['d'] != today: day.update(d=today, n=0)
    if day['n'] >= PER_DAY: raise HTTPException(429, 'the assistant has reached its daily limit: try again tomorrow')
    q.append(now); day['n'] += 1


@app.get('/health')
def health():
    return {'ok': True, 'gemini': bool(GEMINI_KEY), 'elevenlabs': bool(ELEVEN_KEY), 'models': MODELS, 'answered_with': state['model'],
            'tts_model': TTS_MODEL, 'used_today': day['n'], 'per_day': PER_DAY}


@app.post('/chat')
async def chat(request: Request):
    guard(request)
    if not GEMINI_KEY: raise HTTPException(503, 'GEMINI_API_KEY is not set on the relay')
    raw = await request.body()
    if len(raw) > MAX_BODY: raise HTTPException(413, 'message too large')
    body = await request.json()
    payload = {k: body[k] for k in ('contents', 'tools', 'systemInstruction') if k in body}
    if not isinstance(payload.get('contents'), list) or not payload['contents']: raise HTTPException(400, 'contents missing')
    payload['generationConfig'] = {'temperature': 0.4, 'maxOutputTokens': 800}
    last = None
    async with httpx.AsyncClient(timeout=60) as c:
        for m in ([state['model']] if state['model'] else []) + [x for x in MODELS if x != state['model']]:
            r = await c.post(GEMINI.format(m), params={'key': GEMINI_KEY}, json=payload)
            if r.status_code == 404: last = r; continue                       # model retired or unknown: try the next one
            if r.status_code >= 400: return JSONResponse({'error': _err(r)}, status_code=502 if r.status_code >= 500 else r.status_code)
            state['model'] = m
            return r.json()
    return JSONResponse({'error': 'no Gemini model answered: ' + (_err(last) if last else '')}, status_code=502)


@app.post('/tts')
async def tts(request: Request):
    guard(request)
    if not ELEVEN_KEY: raise HTTPException(503, 'ELEVENLABS_API_KEY is not set on the relay')
    text = str((await request.json()).get('text', '')).strip()[:MAX_TEXT]
    if not text: raise HTTPException(400, 'text missing')
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(f'{ELEVEN}/text-to-speech/{VOICE}', params={'output_format': 'mp3_44100_64'},
                         headers={'xi-api-key': ELEVEN_KEY}, json={'text': text, 'model_id': TTS_MODEL})
    if r.status_code >= 400: return JSONResponse({'error': _err(r)}, status_code=502)
    return Response(r.content, media_type='audio/mpeg')


@app.post('/stt')
async def stt(request: Request, file: UploadFile = File(...)):
    guard(request)
    if not ELEVEN_KEY: raise HTTPException(503, 'ELEVENLABS_API_KEY is not set on the relay')
    audio = await file.read()
    if not audio or len(audio) > MAX_AUDIO: raise HTTPException(413, 'recording empty or too long')
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(f'{ELEVEN}/speech-to-text', headers={'xi-api-key': ELEVEN_KEY}, data={'model_id': 'scribe_v1'},
                         files={'file': (file.filename or 'speech.webm', audio, file.content_type or 'audio/webm')})
    if r.status_code >= 400: return JSONResponse({'error': _err(r)}, status_code=502)
    j = r.json()
    return {'text': j.get('text', ''), 'language_code': j.get('language_code')}


def _err(r):
    """A provider's error, short, without anything that could echo a key back."""
    try: j = r.json(); msg = (j.get('error') or {}).get('message') if isinstance(j.get('error'), dict) else (j.get('detail') or j.get('error') or j)
    except Exception: msg = r.text
    s = str(msg)
    for k in (GEMINI_KEY, ELEVEN_KEY):                                                   # the real values first, wherever they appear
        if k: s = s.replace(k, '***')
    s = re.sub(r'(key=)[^\s&"\']+', r'\1***', s)
    s = re.sub(r'(xi-api-key["\']?\s*[:=]\s*["\']?)[^\s&"\',}]+', r'\1***', s, flags=re.I)
    return f'{r.status_code}: ' + s[:300]
