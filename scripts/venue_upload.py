"""Big venue videos from an iPhone (or from disk) to the private inbox, without ever holding a whole video on the laptop
(15 Dec: two 4K 60 fps videos, 30 GB, 11 GB free on the laptop).

The phone's own files are read over the cable (AFC: the bytes as the Camera app stored them, nothing is converted), 1.9 GB at a
time, and each piece goes up as a file of a PRIVATE draft release of this repo (drafts and their files are visible only to
people with write access; GitHub takes files under 2 GB). Pieces already there are skipped, so the upload can be stopped and
started again. `.github/workflows/stage-videos.yml` then checks every piece, moves them to the private Hugging Face inbox
(<hf user>/namma-inbox/<tag>/, the Capture app's own format) and deletes the draft. No token is used here but `gh`'s login.

  python venue_upload.py list                          videos on the plugged-in, unlocked, trusted iPhone, newest first
  python venue_upload.py send  <tag> <name> [<name>]   those videos (names as `list` shows them), in this order
  python venue_upload.py local <tag> <file> [<file>]   the same for files on a disk
Needs: gh (logged in); for the iPhone, pymobiledevice3 (pip)."""
import asyncio, hashlib, json, os, shutil, subprocess, sys, tempfile, threading, time

REPO = os.environ.get('VENUE_REPO', 'RazyAnas/NAMMA')
PIECE = int(float(os.environ.get('VENUE_PIECE', 1.9e9)))          # GitHub release files must stay under 2 GiB
READ = 4 << 20; UPLOADS = int(os.environ.get('VENUE_UPLOADS', 2))  # pieces going up at once
TMP = os.environ.get('VENUE_TMP') or tempfile.gettempdir()
VIDEO = ('.mov', '.mp4', '.m4v')


def say(*a): print(time.strftime('[%H:%M:%S]'), *a, flush=True)


def gh(*a, check=True):
    r = subprocess.run(['gh', *a], capture_output=True, text=True)
    if check and r.returncode: sys.exit(f'gh {" ".join(a[:3])} failed: {(r.stdout + r.stderr)[-400:]}')
    return r.returncode, r.stdout


def pieces(size, piece=PIECE):
    """[(offset, length), ...] covering a file of `size` bytes."""
    return [(o, min(piece, size - o)) for o in range(0, size, piece)] or [(0, 0)]


def piece_name(k, i): return f'v{k + 1:02d}.p{i:03d}'


def codec_hint(head, tail):
    """What the first and last bytes of a QuickTime/MP4 file say about its video: 'hevc', 'h264' or '?'. The index (moov) of
    a phone recording is at the end; a converted copy (H.264) would show here before 30 GB go up."""
    b = head + tail
    return 'hevc' if (b'hvc1' in b or b'hev1' in b) else 'h264' if b'avc1' in b else '?'


class Disk:
    """Files on a disk, read like the phone."""
    def __init__(self, paths): self.paths = {os.path.basename(p): p for p in paths}
    async def open(self): return self
    async def size(self, name): return os.path.getsize(self.paths[name])
    async def read(self, name, off, n, sink):
        with open(self.paths[name], 'rb') as f:
            f.seek(off)
            while n > 0:
                b = f.read(min(READ, n))
                if not b: break
                sink(b); n -= len(b)
    async def close(self): pass


class Phone:
    """The iPhone's camera roll over the cable (AFC, /DCIM)."""
    async def open(self):
        from pymobiledevice3.lockdown import create_using_usbmux
        from pymobiledevice3.services.afc import AfcService
        self.lock = await create_using_usbmux(); self.afc = AfcService(self.lock); c = getattr(self.afc, 'connect', None)
        if c: await _aw(c())
        return self

    async def videos(self):
        out = []
        for d in sorted(await _aw(self.afc.listdir('/DCIM'))):
            if d.startswith('.'): continue
            try: names = await _aw(self.afc.listdir(f'/DCIM/{d}'))
            except Exception: continue
            for n in names:
                if n.lower().endswith(VIDEO) and not n.startswith('.'):
                    st = await _aw(self.afc.stat(f'/DCIM/{d}/{n}'))
                    out.append(dict(name=n, path=f'/DCIM/{d}/{n}', size=int(st['st_size']), when=st.get('st_mtime') or st.get('st_birthtime')))
        return sorted(out, key=lambda v: str(v['when']), reverse=True)

    async def find(self, name):
        hit = [v for v in await self.videos() if v['name'].lower() == name.lower()]
        if len(hit) != 1: sys.exit(f'{name}: {len(hit)} videos with that name on the phone (see `list`)')
        return hit[0]

    async def size(self, name): return (await self.find(name))['size']

    async def read(self, name, off, n, sink):
        path = (await self.find(name))['path']; h = await _aw(self.afc.fopen(path, 'r'))
        try:
            await _aw(self.afc.fseek(h, off, 0))
            while n > 0:
                b = await _aw(self.afc.fread(h, min(READ, n)))
                if not b: break
                sink(b); n -= len(b)
        finally: await _aw(self.afc.fclose(h))

    async def close(self):
        for c in (getattr(self.afc, 'aclose', None), getattr(self.afc, 'close', None)):
            if c:
                try: await _aw(c())
                except Exception: pass
                break


async def _aw(x): return await x if asyncio.iscoroutine(x) or isinstance(x, asyncio.Future) else x


def assets(tag):
    rc, o = gh('release', 'view', tag, '--repo', REPO, '--json', 'assets,isDraft', check=False)
    if rc: return None
    j = json.loads(o); assert j['isDraft'], f'release {tag} is not a draft: its files would be public. Nothing sent.'
    return {a['name']: a['size'] for a in j['assets']}


def upload(tag, path, tries=6):
    for k in range(tries):
        rc, o = gh('release', 'upload', tag, path, '--repo', REPO, '--clobber', check=False)
        if rc == 0: return True
        time.sleep(15 * (k + 1))
    return False


async def send(tag, src, names, state_dir):
    have = assets(tag)
    if have is None:
        gh('release', 'create', tag, '--repo', REPO, '--draft', '--title', f'upload {tag}', '--notes', 'private upload in pieces; removed after staging')
        have = assets(tag); assert have is not None, 'the draft was not created'
    os.makedirs(state_dir, exist_ok=True); sp = f'{state_dir}/{tag}.json'
    st = json.load(open(sp)) if os.path.exists(sp) else {}
    await src.open(); man = dict(tag=tag, piece=PIECE, videos=[]); total = done = 0; plan = []
    for k, n in enumerate(names):
        size = await src.size(n); pcs = pieces(size); total += size
        head, tail = bytearray(), bytearray()
        await src.read(n, 0, min(1 << 20, size), head.extend); await src.read(n, max(0, size - (8 << 20)), min(8 << 20, size), tail.extend)
        c = codec_hint(bytes(head), bytes(tail)); say(f'{n}: {size / 1e9:.2f} GB, {len(pcs)} pieces, video codec by its index: {c}')
        man['videos'].append(dict(name=n, size=size, codec=c, pieces=[]))
        for i, (o, ln) in enumerate(pcs): plan.append((k, n, i, o, ln))
    t0 = time.time(); sent0 = 0; up = []; fail = []

    def reap(block):
        for t in list(up):
            if block: t[0].join()
            if not t[0].is_alive():
                up.remove(t)
                if os.path.exists(t[1]): os.remove(t[1])

    for k, n, i, o, ln in plan:
        pn = piece_name(k, i); rec = st.get(pn)
        if have.get(pn) == ln and rec and rec.get('size') == ln:              # already up, and we know its checksum
            man['videos'][k]['pieces'].append(dict(name=pn, size=ln, sha256=rec['sha256'])); done += ln; continue
        while len(up) >= UPLOADS or shutil.disk_usage(TMP).free < ln + (2 << 30):
            reap(False)
            if len(up) >= UPLOADS or shutil.disk_usage(TMP).free < ln + (2 << 30):
                if not up: sys.exit(f'not enough free space in {TMP} for one piece ({ln / 1e9:.1f} GB + 2 GB)')
                time.sleep(2)
        path = f'{TMP}/{pn}'; h = hashlib.sha256(); got = 0
        for attempt in range(4):
            try:
                h = hashlib.sha256(); got = 0
                with open(path, 'wb') as f:
                    def sink(b):
                        nonlocal got
                        f.write(b); h.update(b); got += len(b)
                    await src.read(n, o, ln, sink)
                if got == ln: break
            except Exception as e:
                say(f'{pn}: reading stopped ({type(e).__name__}: {str(e)[:100]}), trying again'); await asyncio.sleep(5)
                try: await src.close(); await src.open()
                except Exception: pass
        if got != ln: sys.exit(f'{pn}: only {got} of {ln} bytes could be read. Is the phone still unlocked and plugged in? Run the same command again.')
        rec = dict(size=ln, sha256=h.hexdigest()); st[pn] = rec; json.dump(st, open(sp, 'w'))
        man['videos'][k]['pieces'].append(dict(name=pn, **rec))
        if have.get(pn) == ln and os.environ.get('VENUE_TRUST_SIZE') == '1': os.remove(path); done += ln; continue

        def go(path=path, pn=pn, ln=ln):
            nonlocal done, sent0
            if upload(tag, path): done += ln; sent0 += ln
            else: fail.append(pn)
            el = time.time() - t0; rate = sent0 / max(el, 1); left = (total - done) / rate / 60 if rate > 0 else 0
            say(f'{pn} up: {done / 1e9:.1f} of {total / 1e9:.1f} GB, {rate * 8 / 1e6:.0f} Mbit/s, about {left:.0f} min left')
        t = threading.Thread(target=go, daemon=True); t.start(); up.append((t, path))
    reap(True); await src.close()
    if fail: sys.exit(f'{len(fail)} pieces did not go up ({fail[:4]}...): run the same command again, it continues')
    have = assets(tag); bad = [p['name'] for v in man['videos'] for p in v['pieces'] if have.get(p['name']) != p['size']]
    if bad: sys.exit(f'{len(bad)} pieces are missing or have the wrong size on GitHub ({bad[:4]}): run the same command again')
    mp = f'{TMP}/manifest.json'; json.dump(man, open(mp, 'w'), indent=1)
    assert upload(tag, mp), 'the manifest did not go up'; os.remove(mp)
    say(f'ALL UP: {len(names)} videos, {total / 1e9:.2f} GB in {sum(len(v["pieces"]) for v in man["videos"])} pieces, draft release {tag} (private)')


async def main(a):
    if a[:1] == ['list']:
        p = await Phone().open()
        for v in (await p.videos())[:int(a[1]) if len(a) > 1 else 15]:
            print(f"{v['name']:<16} {v['size'] / 1e9:7.2f} GB   {v['when']}")
        await p.close()
    elif a[:1] == ['send'] and len(a) >= 3: await send(a[1], Phone(), a[2:], os.path.join(TMP, 'venue_upload_state'))
    elif a[:1] == ['local'] and len(a) >= 3: await send(a[1], Disk(a[2:]), [os.path.basename(x) for x in a[2:]], os.path.join(TMP, 'venue_upload_state'))
    else: sys.exit(__doc__)


if __name__ == '__main__':
    try: asyncio.run(main(sys.argv[1:]))
    except Exception as e:
        if type(e).__name__ in ('NoDeviceConnectedError', 'ConnectionFailedToUsbmuxdError', 'ConnectionFailedError'):
            sys.exit('No iPhone found. Plug it in with a cable, unlock it and tap "Trust" on its screen, then run this again.')
        if type(e).__name__ in ('PasswordRequiredError', 'UserDeniedPairingError', 'PairingDialogResponsePendingError', 'NotPairedError'):
            sys.exit('The iPhone is locked or has not trusted this Mac: unlock it, tap "Trust", enter its passcode, then run this again.')
        raise
