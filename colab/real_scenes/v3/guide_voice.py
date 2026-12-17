"""The guided walk's recorded voice: every sentence the walk can say in a tour (final/voice_lines.mjs) read once by a natural
voice and kept beside the page, <tour>/voice/<id>.mp3 with <tour>/voice/voice.json {"voice", "lines": {sentence: file}}.

Why: the page used the device's own voice, and a Windows laptop hands it "Microsoft David", the old desktop one (16 Dec). A
recording sounds the same on every device and needs no key or service when the tour is watched.

    python guide_voice.py <tour folder> [voice]       (default en-IN-NeerjaExpressiveNeural, the owner's choice of 16 Dec)

tour_publish.py calls it when PUBLISH.json "env" has TOUR_VOICE. The sentences (names, notes and help cards of the places) go to
Microsoft's speech service through the edge-tts package, which is not an official client: it can stop working. A sentence without
a recording is read by the device's voice, so a failure here never breaks a tour.
"""
import asyncio, hashlib, json, os, re, subprocess, sys

VOICE = 'en-IN-NeerjaExpressiveNeural'
HERE = os.path.dirname(os.path.abspath(__file__))


def sentences(tour_dir):
    out = subprocess.run(['node', os.path.join(HERE, '..', 'final', 'voice_lines.mjs'), tour_dir], check=True, capture_output=True, timeout=60)
    return json.loads(out.stdout.decode('utf-8'))


def file_of(voice, text): return hashlib.sha256(f'{voice}\n{text}'.encode('utf-8')).hexdigest()[:16] + '.mp3'


def speak(voice, text):
    """One sentence as mp3 bytes."""
    import edge_tts
    async def go(): return b''.join([c['data'] async for c in edge_tts.Communicate(text, voice).stream() if c['type'] == 'audio'])
    return asyncio.run(go())


def record(tour_dir, voice=VOICE, say=print, speak=speak, lines=None, tries=3):
    """-> (recorded, wanted). Files already there for the same sentence and voice are kept, ones no sentence uses are removed."""
    assert re.fullmatch(r'[A-Za-z]{2,3}-[A-Za-z0-9-]{4,60}Neural', voice), 'not a voice name'
    lines = sentences(tour_dir) if lines is None else lines; d = os.path.join(tour_dir, 'voice'); os.makedirs(d, exist_ok=True); done = {}; why = ''
    for text in lines:
        f = file_of(voice, text); p = os.path.join(d, f)
        for _ in range(0 if os.path.exists(p) and os.path.getsize(p) > 1000 else tries):
            try:
                data = speak(voice, text)
                if len(data) > 1000: open(p, 'wb').write(data); break
                why = 'empty answer'
            except Exception as e: why = type(e).__name__
        if os.path.exists(p) and os.path.getsize(p) > 1000: done[text] = f
    for f in os.listdir(d):
        if f.endswith('.mp3') and f not in done.values(): os.remove(os.path.join(d, f))
    json.dump({'voice': voice, 'lines': done}, open(os.path.join(d, 'voice.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    say(f'guide voice: {len(done)} of {len(lines)} sentences recorded with {voice}' + (f' (the rest: {why}; the device\'s voice reads them)' if len(done) < len(lines) else ''))
    return len(done), len(lines)


def for_publish(tour_dir, say=print):
    """Called by tour_publish.publish: records when TOUR_VOICE is set, else leaves what the tour has. Never fails the publish."""
    voice = os.environ.get('TOUR_VOICE'); p = os.path.join(tour_dir, 'voice', 'voice.json')
    if voice:
        try:
            try: import edge_tts                                                          # noqa: F401
            except ImportError: subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', 'edge-tts'], check=True)
            return record(tour_dir, voice, say)
        except Exception as e: say('guide voice not recorded:', type(e).__name__, str(e)[:120])
    if not os.path.exists(p) and not os.environ.get('TOUR_FOLDER'):                       # a new folder: an empty list, not a 404 in the console
        os.makedirs(os.path.dirname(p), exist_ok=True); json.dump({'voice': None, 'lines': {}}, open(p, 'w'))
    return None


if __name__ == '__main__':
    n, want = record(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else VOICE); sys.exit(0 if n == want else 1)
