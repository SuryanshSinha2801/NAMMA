"""Fix-one-spot jobs sent from a tour (13 Dec). The tour's admin mode ("Spots to re-film" -> Send clip) puts, in the private
HF dataset <tours' HF user>/namma-fixes:
  <job>/video.mp4    the short clip of the bad spot (any phone video)
  <job>/meta.json    {kind: 'fix', space, folder, spot: [x, y, z, r] (the tour's coordinates), n, title, created}
  <job>/status.json  stage: uploaded -> training -> publishing -> done | failed, plus link (the fixed copy of the tour), reason
then pushes colab/real_scenes/v3/fixes/<job>.json (job id and user only: no links, no tokens) to round3/finale, which starts
.github/workflows/fix.yml. This file's `pick` turns the oldest waiting job into gh_run.py settings (job_run.json):
  source patch:<the tour's Kaggle job>   the earlier run the tour was built from (its run.json, else fix_bases.json)
  clip   hf:<repo>:<job>/video.mp4       gh_run stages it as a Kaggle dataset
  spot   the marked spot                 only that area is retrained (final/patch_job.py, patch_train.py)
The fixed model is published as a NEW copy of the tour (no tour is overwritten); the link goes to status.json (private).

Add a room (14 Dec, the Capture app's "Add a room"): the app uploads the new room's video in parts to <app's HF user>/namma-rooms
(<job>/video.json + parts, meta.json {kind: 'room', space, folder, name, ...}, status.json 'uploaded') and pushes
colab/real_scenes/v3/rooms/<job>.json to round3/finale, which starts .github/workflows/room.yml (INBOX_NAME namma-rooms). The
same `pick` turns it into a room job: the new frames are placed into the tour's camera map with the old cameras fixed, only the
new room is trained (final/room_register.py, patch_job.py room mode, as the kitchen + family room test of 13-14 Dec), and the
joined building is published as a NEW copy of the tour with its places kept."""
import json, os, sys, time
V = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault('INBOX_NAME', 'namma-fixes'); sys.path.insert(0, V)
import inbox                                                                                 # noqa: E402  (set_status, read_json, hub)

JOB = __import__('re').compile(r'^\d{8}-\d{6}-[0-9a-f]{4}$')


def base_kernel(meta, say=print):
    """owner/slug of the Kaggle job whose output the tour was built from: <folder>/run.json on the Space (tours built from
    13 Dec on), else fix_bases.json (older tours)."""
    import urllib.request
    sp, fo = meta['space'], meta['folder']
    try:
        u = f"https://huggingface.co/spaces/{sp}/resolve/main/{fo}/run.json"
        k = json.load(urllib.request.urlopen(u, timeout=30)).get('kernel')
        if k: say('base: the tour\'s run.json'); return k
    except Exception as e: say('no run.json in the tour:', type(e).__name__)
    k = json.load(open(f'{V}/fix_bases.json')).get(fo)
    if k: say('base: fix_bases.json')
    return k


ROOM_ENV = dict(FAST='1', FAST_DEPS='1', LONG='1440', PATCH_KIND='room', ROOM_FRAMES='400', PATCH_STEPS='15000',   # the settings of
                PATCH_GROW_EVERY='200', PATCH_HOLD='8', PATCH_MAX_NEW='1000000', ROOM_DENSE='1', DENSE_EVERY='2')     # the family-room rerun (14 Dec)


def video_path(files, job):
    """The job's video: <job>/video.mp4 (sent from a tour) or <job>/video.json, the app's upload in parts (gh_run joins them)."""
    for f in (f'{job}/video.mp4', f'{job}/video.json'):
        if f in files: return f
    return None


def settings(meta, repo, job, say=print, video=None):
    k = base_kernel(meta, say)
    if not k: raise ValueError('this tour does not say which run it was built from (no run.json, not in fix_bases.json)')
    owner, slug = k.split('/')
    video = video or f'{job}/video.mp4'
    if meta.get('kind') == 'room':                                                           # add a room to a finished building
        return dict(n=1, backend='kaggle', source=f'patch:{slug}', from_user=owner, clip=f'hf:{repo}:{video}',
                    kernel=f'namma-room-{job}', places='keep', env=dict(ROOM_ENV, NAMMA_REF='round3/finale', ROOM_ID=f'r{job[-4:]}'),
                    scene=f"room job {job}: '{str(meta.get('name', 'new room'))[:60]}' added to tour {meta['folder']}",
                    fix_of=dict(space=meta['space'], folder=meta['folder']))
    sp = meta.get('spot')
    if not (isinstance(sp, list) and len(sp) == 4 and all(isinstance(v, (int, float)) for v in sp)): raise ValueError('the job has no marked spot')
    pt = meta.get('paint') or {}; pts = [q for q in (pt.get('pts') or []) if isinstance(q, list) and len(q) == 3 and all(isinstance(v, (int, float)) for v in q)][:600]
    paint = dict(b=float(pt.get('b', 0.2)), pts=pts) if pts else None                      # painted dabs (13 Dec): only these are rebuilt
    return dict(n=1, backend='kaggle', source=f'patch:{slug}', from_user=owner, clip=f'hf:{repo}:{video}', spot=sp, paint=paint,
                kernel=f'namma-fix-{job}', places='keep', env=dict(NAMMA_REF='round3/finale', PATCH_STEPS='4000', PATCH_OLD='1'),
                scene=f"fix job {job}: spot {meta.get('n', 1)} of tour {meta['folder']}", fix_of=dict(space=meta['space'], folder=meta['folder']))


def pick():
    """The oldest 'uploaded' fix job -> job_run.json; GITHUB_OUTPUT action=start|wait, job=<id>. A job that cannot run is
    marked failed with a reason the tour shows."""
    api, repo = inbox.hub(); files = api.list_repo_files(repo, repo_type='dataset')
    ids = sorted({f.split('/')[0] for f in files if f.endswith('/status.json') and JOB.match(f.split('/')[0])})
    act, job = 'wait', ''
    for j in ids:
        st = inbox.read_json(api, repo, f'{j}/status.json')
        if st.get('stage') != 'uploaded': continue
        vid = video_path(files, j)
        if not vid: continue                                                                 # still uploading
        meta = inbox.read_json(api, repo, f'{j}/meta.json')
        try: cfg = settings(meta, repo, j, video=vid)
        except Exception as e: inbox.set_status(j, 'failed', reason=str(e)[:200]); continue
        json.dump(cfg, open('job_run.json', 'w'), indent=1); act, job = 'start', j; break
    print('fix jobs:', len(ids), '| action', act, job, flush=True)
    if os.environ.get('GITHUB_OUTPUT'): open(os.environ['GITHUB_OUTPUT'], 'a').write(f'action={act}\njob={job}\n')
    return act, job


def again(job):
    """job_run.json for a job already started (room.yml's follow-up jobs collect a Kaggle job that outlived one GitHub job)."""
    api, repo = inbox.hub(); files = api.list_repo_files(repo, repo_type='dataset')
    cfg = settings(inbox.read_json(api, repo, f'{job}/meta.json'), repo, job, video=video_path(files, job))
    json.dump(cfg, open('job_run.json', 'w'), indent=1); print('settings again for', job, flush=True)


if __name__ == '__main__':
    if sys.argv[1:2] == ['pick']: pick()
    elif sys.argv[1:2] == ['again']: again(sys.argv[2])
    elif sys.argv[1:2] == ['status']: inbox.set_status(sys.argv[2], sys.argv[3], **dict(a.split('=', 1) for a in sys.argv[4:]))
    else: sys.exit('usage: fix_inbox.py pick | again <job> | status <job> <stage> [key=value ...]')
