"""A run of v3/run.py on a rented GPU machine instead of Kaggle (gh_run.py, "backend": "rent"; 15 Dec, the venue's two 4K videos).

Why: Kaggle's T4s have 4 CPU cores, 16 GB of GPU memory and a 12 h limit; the rented machine (GridShare, GPU_API secret: an RTX
5090 with 32 cores so far) reads 45 minutes of 4K video and trains a venue-sized model in a fraction of the time, and can train
on whole 4K frames. The job is the SAME v3/run.py: v3/kagglebox.sh makes the machine look like a Kaggle session.

  inputs   big files never pass through this runner or the slow SSH relay: the machine fetches them itself from the private
           Hugging Face datasets through short-lived signed links made here (no token ever goes to the machine):
             the videos      hf:<repo>:<job>/video.json  (the inbox format: one or several videos, each in pieces)
             an earlier prep  <hf user>/namma-v3-out/prep/<name>/shards/*.tar  (frames + cameras: "prep": "<name>")
           small things go over SSH: run.py with its settings, the code pack, the camera solve's weights
  outputs  /kaggle/working packed into tar shards on the machine, pulled over several SSH connections at once, unpacked into
           gh_run.py's out/ (so the tour is built and published on the runner exactly as after a Kaggle job).
           A prep run (env PREP_STOP=1: frames + cameras only) also puts its shards in the private dataset under prep/<name>/.
  safety   one-time SSH key (made here, deleted at the end); the machine is ALWAYS stopped, also on errors, when it has not
           been working for stall_min minutes, and at hard_min (GitHub ends a runner at 6 h); machines the provider moved
           are found by their label and stopped too. Refused above max_rate.
Settings (the run's JSON, "rent": {...}): image, min_vram_gb, disk_gb, max_rate, stall_min, hard_min, back_skip, streams."""
import json, os, shutil, subprocess, sys, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor

V = os.path.dirname(os.path.abspath(__file__)); FIN = os.path.join(os.path.dirname(V), 'final')
API = 'https://gridshare.in'
DEF = dict(image='gridshare/ubuntu:latest', wait_min=30, min_vram_gb=30, disk_gb=120, max_rate=95, stall_min=25, hard_min=330, streams=12,
           back_skip=['images_full/*', 'sfm_work/matches*', 'sfm_work/pairs*', 'sfm_work/sfm/*', 'snapshot/*'])
FIRST = 'import glob, json, os, shutil, subprocess, sys, time\n'
LAST = {}                                           # what the last run cost (for the tour's build note)
JOB0 = time.time()                                  # when this GitHub job began (the module is loaded in its first seconds)
RUNNER_MIN = float(os.environ.get('RUNNER_MIN') or 340)   # GitHub ends a hosted job at 360 min WITHOUT running our clean-up: the machine is stopped by us before that


def runner_left(): return RUNNER_MIN - (time.time() - JOB0) / 60


def api(method, path, body=None):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Authorization': f"Bearer {os.environ.get('GPU_API', '')}", 'Content-Type': 'application/json', 'User-Agent': 'namma-rent'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r: t = r.read().decode(); return r.status, (json.loads(t) if t.strip() else {})
    except urllib.error.HTTPError as e: return e.code, e.read().decode()[:500]
    except Exception as e: return 0, f'{type(e).__name__}: {str(e)[:200]}'


def brief(m): return {k: m.get(k) for k in ('id', 'status', 'gpu_name', 'gpu', 'vram_gb', 'rate_per_hr_inr', 'total_cost_inr', 'label') if k in m}


def machines():
    L = api('GET', '/v1/instances/')[1]
    return L if isinstance(L, list) else next((v for v in L.values() if isinstance(v, list)), []) if isinstance(L, dict) else []


# ---- signed links (made on the runner, used by the machine)
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None


def storage_link(url, token, hops=5):
    """Where the Hub sends a download of this file: the signed storage link of its first redirect that leaves the Hub.
    (huggingface_hub's own metadata call returns the Hub address itself for these files, 15 Dec.) The token is sent to the Hub only."""
    op = urllib.request.build_opener(_NoRedirect)
    for _ in range(hops):
        req = urllib.request.Request(url, method='HEAD', headers={'Authorization': f'Bearer {token}'} if token else {})
        try:
            with op.open(req, timeout=60) as r: return None                       # answered directly: a small file kept in git, no storage link
        except urllib.error.HTTPError as e:
            if e.code not in (301, 302, 303, 307, 308): raise
            loc = e.headers.get('Location') or ''
        if loc.startswith('/'): url = 'https://huggingface.co' + loc; continue    # a redirect inside the Hub (renamed repo, cache): ask again
        if loc.split('/')[2].endswith('huggingface.co'): url = loc; continue
        return loc
    return None


def hf_links(repo, paths, token):
    """A signed storage link for each file of a private dataset. The first and last are tried without the token (1 byte), so
    links that would not work on the machine are found here, before any money is spent."""
    from huggingface_hub import hf_hub_url
    out = []
    for p in paths:
        loc = storage_link(hf_hub_url(repo, p, repo_type='dataset'), token)
        assert loc, f'{p}: the Hub gave no storage link (a small text file? those go over SSH)'
        out.append(loc)
    for u in (out[:1] + out[-1:]):
        with urllib.request.urlopen(urllib.request.Request(u, headers={'Range': 'bytes=0-0'}), timeout=60) as r: assert r.status in (200, 206), f'storage link answered {r.status}'
    return out


def video_entry(repo, manifest, token, dirname='namma-in-video', probe=True):
    """The inbox's video.json -> what run.py fetches: each video's pieces, joined on the machine and checked."""
    from huggingface_hub import hf_hub_download, HfApi
    if manifest.endswith('.json'):
        m = json.load(open(hf_hub_download(repo, manifest, repo_type='dataset', token=token, local_dir='rent_dl'))); vids = m.get('videos') or [m]
    else:                                         # plain video files: "a.mov,b.mov", or a folder ("job/"): its videos in name order
        fl = [x.strip() for x in manifest.split(',') if x.strip()]
        if manifest.endswith('/'): fl = sorted(f for f in HfApi(token=token).list_repo_files(repo, repo_type='dataset') if f.startswith(manifest) and f.lower().endswith(('.mov', '.mp4')))
        assert fl, f'no videos under {manifest}'; vids = [dict(name=os.path.basename(f), parts=[f]) for f in fl]
    cat = []; facts = []
    for k, v in enumerate(vids):
        ext = os.path.splitext(str(v.get('name') or ''))[1].lower() or '.mp4'
        cat.append(dict(name=f'video{k + 1:02d}{ext}', size=v.get('size'), sha256=v.get('sha256'), urls=hf_links(repo, v['parts'], token)))
        f = dict(name=cat[-1]['name'], gb=round((cat[-1]['size'] or 0) / 1e9, 2), pieces=len(cat[-1]['urls']))
        if len(cat[-1]['urls']) == 1 and probe: f.update(video_facts(cat[-1]['urls'][0]))   # a whole file: read what it is, free, before renting
        facts.append(f)
    return dict(dir=dirname, cat=cat), facts


def video_facts(url):
    """Codec, size, frame rate, length and colour of a video behind a link (ffprobe reads only the file's index over the
    network). The link is never printed: neither here nor in ffprobe's own messages."""
    if not shutil.which('ffprobe'): return {}
    try:
        for ent in ('stream=codec_name,pix_fmt,width,height,avg_frame_rate,nb_frames,color_transfer:stream_side_data=rotation:format=duration,size',
                    'stream=codec_name,pix_fmt,width,height,avg_frame_rate,nb_frames,color_transfer:format=duration,size'):   # older ffprobe: no side-data entry
            r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', ent, '-of', 'json', url], capture_output=True, text=True, timeout=240)
            if r.returncode == 0 and r.stdout.strip().startswith('{'): break
        j = json.loads(r.stdout); s = j['streams'][0]; a, b = (s.get('avg_frame_rate') or '0/1').split('/')
        rot = next((d.get('rotation') for d in s.get('side_data_list', []) if 'rotation' in d), 0)
        return dict(codec=s.get('codec_name'), pix_fmt=s.get('pix_fmt'), size=f"{s.get('width')}x{s.get('height')}", rotation=rot, fps=round(float(a) / max(float(b), 1), 2),
                    frames=int(s.get('nb_frames') or 0), minutes=round(float(j['format'].get('duration') or 0) / 60, 1), gb=round(float(j['format'].get('size') or 0) / 1e9, 2),
                    transfer=s.get('color_transfer'), hdr=s.get('color_transfer') in ('arib-std-b67', 'smpte2084'))
    except Exception as e: return dict(probe=f'not readable ({type(e).__name__})')


def prep_entry(repo, name, token):
    """An earlier prep run's shards -> what run.py fetches and unpacks (frames + cameras, in the layout REUSE reads)."""
    from huggingface_hub import HfApi
    files = sorted(x.path for x in HfApi(token=token).list_repo_tree(repo, path_in_repo=f'prep/{name}/shards', repo_type='dataset') if x.path.endswith('.tar'))   # (17 Dec: only that folder; listing the whole dataset, every run's pictures, took over 8 min)
    assert files, f'no prep run named {name} in the results dataset'
    return dict(dir=f'namma-prep-{name}', tar=hf_links(repo, files, token)), len(files)


def store_prep(out, name, hf, res_repo, say=print, skip=None):
    """A prep run's output folder (frames + cameras) -> prep/<name>/shards in the private results dataset: one tar stream in
    150 MB parts, as run.py's 'tar' input reads it. Used after a Kaggle prep run (gh_run.py); a rented run's parts are stored as they came."""
    skip = skip if skip is not None else DEF['back_skip'] + ['tour/*', 'rent_*', '*.log']
    sd = os.path.abspath('prep_shards'); shutil.rmtree(sd, ignore_errors=True); os.makedirs(sd)
    ex = ' '.join(f"--exclude='./{x}'" for x in skip)
    subprocess.run(f"tar cf - -C {out} {ex} . | split -b 150M -d -a 4 - {sd}/part.", shell=True, check=True, executable='/bin/bash')
    for f in sorted(os.listdir(sd)): os.rename(f'{sd}/{f}', f'{sd}/{f}.tar')
    n = len(os.listdir(sd)); gb = sum(os.path.getsize(f'{sd}/{f}') for f in os.listdir(sd)) / 1e9
    hf.create_repo(res_repo, repo_type='dataset', private=True, exist_ok=True)
    try: hf.delete_folder(f'prep/{name}/shards', repo_id=res_repo, repo_type='dataset')      # an older prep of this name must not mix in
    except Exception: pass
    hf.upload_folder(folder_path=sd, path_in_repo=f'prep/{name}/shards', repo_id=res_repo, repo_type='dataset', commit_message=f'prep {name}')
    for f in ('prep.json', 'sfm_report.json', 'source.json', 'pick.json'):
        if os.path.exists(f'{out}/{f}'): hf.upload_file(path_or_fileobj=f'{out}/{f}', path_in_repo=f'prep/{name}/{f}', repo_id=res_repo, repo_type='dataset')
    say(f'PREP STORED as "{name}": {n} parts, {gb:.2f} GB (private results dataset, prep/{name})'); shutil.rmtree(sd, ignore_errors=True)


# ---- AIC Cloud (16 Dec): marketplace machines from a rupee wallet. Its documented API has no GPU calls; the calls below are the
# ones its own dashboard makes, which also answer to an API key (AICLOUD_GPU_API). A machine's record can hold a login password:
# records are never printed, only the fields named in aic_brief.
AIC = 'https://api.aiccloud.in'


def aic(method, path, body=None):
    req = urllib.request.Request(AIC + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers=dict({'Authorization': f"Bearer {os.environ.get('AICLOUD_GPU_API', '')}", 'Accept': 'application/json', 'User-Agent': 'namma-rent'},
                                              **({'Content-Type': 'application/json'} if body is not None else {})))     # (a DELETE with that header and no body is refused)
    try:
        with urllib.request.urlopen(req, timeout=90) as r: t = r.read().decode(); return r.status, (json.loads(t) if t.strip() else {})
    except urllib.error.HTTPError as e:
        t = e.read().decode(errors='replace')[:400]
        try: return e.code, json.loads(t)
        except Exception: return e.code, t
    except Exception as e: return 0, f'{type(e).__name__}: {str(e)[:200]}'


def aic_brief(m): return {k: (str(m.get(k))[:8] if k == 'id' else m.get(k)) for k in ('id', 'status', 'display_name', 'gpu_name', 'cpu_cores', 'cpu_ram_mb', 'disk_gb', 'hourly_price_paise') if k in m}


def aic_list():
    st, d = aic('GET', '/api/v1/cloud-gpu'); return (d.get('instances') or []) if isinstance(d, dict) else []


def aic_offers(R):
    """The live offers that fit this job, best first: the settings' "offers" (parts of an offer id, in order of preference), enough
    GPU memory, disk and processor cores, under max_rate, and not hosted in China (Hugging Face downloads are unreliable there)."""
    with urllib.request.urlopen(urllib.request.Request('https://aiccloud.in/api/public/gpu-plans', headers={'User-Agent': 'namma-rent'}), timeout=60) as r: plans = json.load(r).get('plans') or []
    pref = [x.lower() for x in (R.get('offers') or ['rtx-pro-5000', 'l40s', 'rtx-6000ada', 'a40'])]
    rank = lambda p: next((i for i, x in enumerate(pref) if x in str(p.get('id')).lower()), None)
    ok = [p for p in plans if rank(p) is not None and 'CN' not in str(p.get('country')) and (p.get('disk_gb') or 0) >= R['disk_gb'] and (p.get('gpu_memory_mb') or 0) >= R['min_vram_gb'] * 1000
          and (p.get('custom_hourly_price_paise') or 10 ** 9) / 100 <= R['max_rate'] and (p.get('vcpus') or 0) >= int(R.get('min_cores') or 8)]
    return sorted(ok, key=lambda p: (rank(p), p.get('custom_hourly_price_paise') or 0))


def aic_destroy(iid, say=print):
    for k in range(6):
        st, d = aic('DELETE', f'/api/v1/cloud-gpu/{iid}')                                # (found with ids that do not exist, 16 Dec: this call answers to an API key)
        if st not in (200, 202, 204): st2, d2 = aic('DELETE', f'/api/v1/cloud-gpu?id={iid}'); st = st2 if st2 in (200, 202, 204) else st
        left = [m for m in aic_list() if str(m.get('id')) == str(iid) and m.get('status') not in ('destroyed', 'deleted', 'terminated')]
        say('MACHINE DESTROYED:' if not left else 'destroy asked, still listed:', st, [m.get('status') for m in left])
        if not left: return True
        time.sleep(15)
    say('CHECK THE MACHINE BY HAND AT AIC CLOUD: it still shows in the list'); return False


# ---- a run longer than one GitHub job (6 h): the watching job hands the machine on to the next one. What the next job needs (which
# machine, how to log in, when it started) is kept in the PRIVATE results dataset while the run lasts, and removed at its end.
def state_save(hf, res_repo, name, key, st):
    hf.upload_file(path_or_fileobj=key, path_in_repo=f'keys/run-{name}.key', repo_id=res_repo, repo_type='dataset', commit_message=f'run {name}: hand-over')
    hf.upload_file(path_or_fileobj=json.dumps(st).encode(), path_in_repo=f'keys/run-{name}.json', repo_id=res_repo, repo_type='dataset', commit_message=f'run {name}: hand-over')


def state_load(hf, res_repo, name, key):
    from huggingface_hub import hf_hub_download
    st = json.load(open(hf_hub_download(res_repo, f'keys/run-{name}.json', repo_type='dataset', token=hf.token, local_dir='rent_state', force_download=True)))
    open(key, 'wb').write(open(hf_hub_download(res_repo, f'keys/run-{name}.key', repo_type='dataset', token=hf.token, local_dir='rent_state', force_download=True), 'rb').read()); os.chmod(key, 0o600)
    return st


def state_clear(hf, res_repo, name):
    for f in (f'keys/run-{name}.key', f'keys/run-{name}.json'):
        try: hf.delete_file(f, repo_id=res_repo, repo_type='dataset', commit_message=f'run {name}: ended')
        except Exception: pass


def manual_machine():
    """A machine someone started by hand (any provider that gives root SSH: 16 Dec, AIC Cloud has no API for its GPUs), from the
    workflow's inputs (MANUAL_HOST, MANUAL_PORT, MANUAL_USER; masked in the log). None: rent one ourselves."""
    h = (os.environ.get('MANUAL_HOST') or '').strip()
    return dict(host=h, port=int(os.environ.get('MANUAL_PORT') or 22), user=(os.environ.get('MANUAL_USER') or 'root').strip()) if h else None


MANUAL_KEY = 'keys/manual_ed25519'               # in the PRIVATE results dataset; its public half is what goes into a by-hand machine


def manual_key(hf, res_repo, make=False):
    """The login key for by-hand machines: the private half lives only in the private results dataset (made by machine-key.yml,
    never printed); returns its local path."""
    from huggingface_hub import hf_hub_download
    if make and not hf.file_exists(res_repo, MANUAL_KEY, repo_type='dataset'):
        subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', 'namma-by-hand', '-f', 'manual_new'], check=True)
        hf.create_repo(res_repo, repo_type='dataset', private=True, exist_ok=True); assert hf.dataset_info(res_repo).private, 'the results dataset must be private'
        hf.upload_file(path_or_fileobj='manual_new', path_in_repo=MANUAL_KEY, repo_id=res_repo, repo_type='dataset', commit_message='login key for machines started by hand')
        os.remove('manual_new'); os.remove('manual_new.pub')
    return hf_hub_download(res_repo, MANUAL_KEY, repo_type='dataset', token=hf.token, local_dir='rent_key_dl')


def prelude(code, env, fetch):
    """run.py with this run's settings and input links in front, as gh_run.py prepares it for Kaggle."""
    assert FIRST in code, 'run.py no longer starts with the import line the settings are placed after'
    return code.replace(FIRST, FIRST + f'os.environ.update({json.dumps(env)})  # set by rent_gpu.py\n'
                        + f'NAMMA_FETCH = {json.dumps(json.dumps(fetch))}  # input links (never printed)\n', 1)


def shard_plan(files, limit=700e6):
    """[(path, size)] -> lists of paths, each list at most `limit` bytes (one bigger file gets its own)."""
    out, cur, n = [], [], 0
    for p, s in files:
        if cur and n + s > limit: out.append(cur); cur, n = [], 0
        cur.append(p); n += s
    if cur: out.append(cur)
    return out


def run(cfg, env, src, name, kg, say, out, weights=None):
    """Rent, run, collect, stop. Returns 'complete' or 'error: ...' (the words gh_run.py reads from a Kaggle status)."""
    tok = os.environ.get('HF_TOKEN'); assert tok, 'HF_TOKEN missing (the inputs are in private datasets)'
    from huggingface_hub import HfApi
    hf = HfApi(token=tok); res_repo = f"{hf.whoami()['name']}/namma-v3-out"; R = dict(DEF, **(cfg.get('rent') or {})); T0 = time.time()
    PROV = str(R.get('provider') or 'gridshare'); ATT = (os.environ.get('ATTACH') or '').strip(); name = ATT or name; KEEP = False
    assert manual_machine() or os.environ.get('AICLOUD_GPU_API' if PROV == 'aic' else 'GPU_API'), f'the secret for the provider {PROV} is missing'
    label = f"namma-{'long' if R.get('carry') else 'run'}-{name}"; Wd = os.path.abspath('rentw'); shutil.rmtree(Wd, ignore_errors=True)
    os.makedirs(f'{Wd}/code'); os.makedirs(f'{Wd}/input/namma-code')
    subprocess.run('git archive --format=tar HEAD colab/real_scenes/final colab/real_scenes/v3 scripts | gzip -9 > ' + f'{Wd}/input/namma-code/code.pack', shell=True, check=True)
    shutil.copy(f'{V}/kagglebox.sh', f'{Wd}/code/kagglebox.sh'); json.dump(dict(skip=R['back_skip']), open(f'{Wd}/code/back.json', 'w'))
    WP = 'weights/VGG16-NetVLAD-Pitts30K.mat'; have_w = False
    if env.get('REUSE') != '1':                                   # the camera solve's NetVLAD weights (530 MB): a private copy the machine
        try:                                                      # fetches by link (over the SSH relay they took 8 minutes, 15 Dec)
            if not hf.file_exists(res_repo, WP, repo_type='dataset') and weights:
                rc, o = kg('datasets', 'download', weights, '-p', 'rent_wts', '--unzip', check=False)
                mats = [os.path.join(d, f) for d, _, fs in os.walk('rent_wts') for f in fs if f.endswith('.mat')] if rc == 0 else []
                if mats: hf.upload_file(path_or_fileobj=mats[0], path_in_repo=WP, repo_id=res_repo, repo_type='dataset', commit_message='camera-solve weights (NetVLAD, MIT)')
            have_w = hf.file_exists(res_repo, WP, repo_type='dataset')
        except Exception as e: say('weights copy:', type(e).__name__, str(e)[:120])
        say('camera-solve weights:', 'our private copy, fetched by the machine' if have_w else 'no copy (the machine downloads them itself)')
    # nothing is rented until every link has been made and tried once
    def links():
        f = []; info = {}
        if src.startswith('hf:') and not (env.get('REUSE') == '1' and env.get('FULL_FROM_VIDEO') != '1'):
            vtok = os.environ.get(str(cfg.get('video_token') or '')) or tok       # the videos can live in another account (a secret named in "video_token")
            repo_, path_ = src[3:].split(':', 1); e, vi = video_entry(repo_, path_, vtok, probe=not seen_once); f.append(e); info['videos'] = vi
        if cfg.get('prep'):
            e, k = prep_entry(res_repo, cfg['prep'], tok); f.append(e); info['prep'] = f"{cfg['prep']} ({k} shards)"
        if have_w: f.append(dict(dir='namma-weights', files=[[os.path.basename(WP), hf_links(res_repo, [WP], tok)[0]]]))
        if cfg.get('video_too'):                                      # the videos as well as a prep (run.py RESOLVE_HOW=dpvo tracks the dense video)
            vtok = os.environ.get(str(cfg.get('video_token') or '')) or tok; repo_, path_ = str(cfg['video_too'])[3:].split(':', 1)
            e, vi = video_entry(repo_, path_, vtok, probe=False); f.append(e); info['videos'] = vi
        if cfg.get('prior'):                                          # rough camera positions for the solve's loop pairs (final/vggt_prior.py; run.py RESOLVE)
            f.append(dict(dir='namma-prior', files=[['prior.npz', hf_links(res_repo, [f"priors/{cfg['prior']}/prior.npz"], tok)[0]]])); info['prior'] = cfg['prior']
        if cfg.get('warm'):                                           # a finished run to train further (run.py WARM=1, final/warm_start.py): its cameras and model
            w_ = str(cfg['warm']); p_ = ['sparse/0/cameras.bin', 'sparse/0/images.bin', 'sparse/0/points3D.bin', 'full/model.ply']
            f.append(dict(dir='namma-warm', files=[[a_, u_] for a_, u_ in zip(p_, hf_links(res_repo, [f'{w_}/{x_}' for x_ in p_], tok))])); info['warm'] = w_
        if cfg.get('placed'): f.append(dict(dir='namma-join', files=[['a_prior.npz', hf_links(res_repo, [str(cfg['placed'])], tok)[0]]]))   # placed poses (sfm_chunks.py) for final/dense_frames.py
        if cfg.get('pick_from'): f.append(dict(dir='namma-pick', files=[['pick.npz', hf_links(res_repo, [f"priors/{cfg['pick_from']}/pick.npz"], tok)[0]]]))   # the first run's candidate list (final/dense_frames.py)
        if cfg.get('join'):                                           # two videos' own camera solves, to be laid onto each other (final/sfm_join.py; run.py RESOLVE_HOW=join).
            f.append(dict(dir='namma-join', files=[[f'{t_}_{b_}', hf_links(res_repo, [f'priors/{nm_}/sparse/{b_}'], tok)[0]]   # The models are put there by the prep-model workflow
                                                   for t_, nm_ in zip('ab'[:len(cfg['join'])], cfg['join']) for b_ in ('cameras.bin', 'images.bin', 'points3D.bin')])); info['join'] = cfg['join']
        if cfg.get('join_loc'): f.append(dict(dir='namma-join', files=[['join_loc.npz', hf_links(res_repo, [str(cfg['join_loc'])], tok)[0]]]))   # the located frames of an earlier join run
        return f, info
    seen_once = False; fetch, info = links(); seen_once = True; say('inputs the machine fetches itself:', info); assert fetch, 'nothing to fetch: name a video (source hf:...) or a prep run'

    key = os.path.abspath('rentkey'); [os.remove(x) for x in (key, key + '.pub') if os.path.exists(x)]
    MAN = manual_machine()                        # a machine someone started by hand at any provider (16 Dec): address from the workflow's inputs
    kid = iid = None; t_run = None; result = 'error: not started'; AD = None       # AD: a machine launched by hand at AIC Cloud that this job found by its name
    if ATT: STATE = state_load(hf, res_repo, ATT, key); PROV = STATE.get('provider', PROV); say(f'taking over the running job {ATT} ({PROV}, machine started {(time.time() - STATE["t_run"]) / 60:.0f} min ago)')
    elif MAN or (PROV == 'aic' and R.get('adopt')):
        open(key, 'wb').write(open(manual_key(hf, res_repo), 'rb').read()); os.chmod(key, 0o600)
        if MAN: say('MACHINE STARTED BY HAND: this job cannot stop it. Destroy it at the provider when the job has finished.')
    elif PROV == 'gridshare' and R.get('adopt_label'): open(key, 'wb').write(open(manual_key(hf, res_repo), 'rb').read()); os.chmod(key, 0o600)
    else:
        subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', label, '-f', key], check=True); pub = open(key + '.pub').read().strip()
    SSH = lambda port, alias: ['ssh', '-i', key, '-p', str(port), '-o', f'HostKeyAlias={alias}', '-o', 'CheckHostIP=no', '-o', 'StrictHostKeyChecking=accept-new',
                               '-o', 'ServerAliveInterval=30', '-o', 'ConnectTimeout=30', '-o', 'BatchMode=yes', 'root@relay.gridshare.in']
    try:
        if ATT:
            ssh = STATE['ssh']; sshs = ' '.join(ssh); t_run = STATE['t_run']; iid = STATE.get('iid'); kid = STATE.get('kid'); rate = float(STATE.get('rate') or 0); AD = STATE.get('adopt_id')
            assert subprocess.run(ssh + ['true'], capture_output=True, text=True, timeout=120).returncode == 0, 'the machine of this run does not answer any more'
        elif MAN:
            ssh = ['ssh', '-i', key, '-p', str(MAN['port']), '-o', 'StrictHostKeyChecking=no', '-o', 'UserKnownHostsFile=/dev/null', '-o', 'LogLevel=ERROR',
                   '-o', 'ServerAliveInterval=30', '-o', 'ConnectTimeout=30', '-o', 'BatchMode=yes', f"{MAN.get('user') or 'root'}@{MAN['host']}"]
            sshs = ' '.join(ssh); t_run = time.time()
            for _ in range(20):
                if subprocess.run(ssh + ['nvidia-smi -L'], capture_output=True, text=True).returncode == 0: break
                time.sleep(15)
            else: raise AssertionError('could not log in to the machine (is our public key in it, are the address and port right, is it running?)')
            busy = subprocess.run(ssh + ['pgrep -f "[k]agglebox.sh|[/]kaggle/temp/run.py" | head -1'], capture_output=True, text=True).stdout.strip()
            assert not busy, 'another job of ours is still running on this machine: wait for it, or start this one on another machine'
        elif PROV == 'aic' and R.get('adopt'):                                                   # 16 Dec: the key may list, stop and destroy GPU machines but not launch
            nm = str(R['adopt']); m = None                                                           # them. Someone launches one by hand with our public key and this name
            if R.get('yield_to'):                                                                    # 16 Dec: the same step may be running on a second machine
                L0 = aic_list(); o = next((x for x in L0 if str(x.get('display_name')) == str(R['yield_to']) and x.get('status') == 'running'), None)
                if o:                                                                                # launched to train two models side by side: this
                    mine = next((x for x in L0 if str(x.get('display_name')) == nm and x.get('status') == 'running'), None)   # machine has nothing left to do
                    say(f'a machine named "{R["yield_to"]}" is running this step: this one is not needed any more')
                    if mine: aic_destroy(mine['id'], say)
                    LAST['yielded'] = True; return 'yielded'
            for k in range(max(1, int(R.get('adopt_wait_min', 20)) * 4)):
                L1 = [x for x in aic_list() if str(x.get('display_name')) == nm and x.get('status') not in ('destroyed', 'deleted', 'terminated')]
                m = next((x for x in L1 if x.get('status') == 'running'), None) or (L1[0] if L1 else None)   # an old one stuck in "starting" does not hide a new one
                if m and m.get('status') == 'running' and m.get('ssh_host') and m.get('ssh_port'): break
                if k % 20 == 0: say(f'waiting for a running machine named "{nm}" at AIC Cloud:', aic_brief(m) if m else 'none launched yet')
                time.sleep(15)
            if not (m and m.get('status') == 'running' and m.get('ssh_host')): LAST['retry'] = 'no machine launched yet'; raise AssertionError(f'no running machine named "{nm}" at AIC Cloud yet')
            AD = m['id']; rate = (m.get('hourly_price_paise') or 0) / 100; say('machine found:', aic_brief(m))
            if float(R.get('need_inr') or 0) > 0:                                            # 16 Dec: hours are prepaid; a machine whose wallet runs dry is stopped and then destroyed with
                d_ = aic('GET', '/api/v1/cloud-gpu')[1]; bal_ = (d_.get('wallet_balance_paise') or 0) / 100 if isinstance(d_, dict) and d_.get('wallet_balance_paise') is not None else None   # everything on it
                say(f'wallet Rs {bal_}; this step needs about Rs {R["need_inr"]} to finish')
                if bal_ is not None and bal_ < float(R['need_inr']):
                    say('NOT STARTED: the wallet cannot pay for this step to its end. The machine is destroyed so that nothing more is billed; the same step runs free on Kaggle instead')
                    aic_destroy(AD, say); AD = None; raise AssertionError(f'wallet Rs {bal_:.0f} is below the Rs {R["need_inr"]} this step needs: not started, machine destroyed')
            for v_ in (m.get('ssh_host'), m.get('ssh_port'), m.get('public_ipaddr')):         # 16 Dec: an ssh error line carried the address into a public job log
                if v_ and os.environ.get('GITHUB_ACTIONS'): print(f'::add-mask::{v_}', flush=True)
            if m.get('ssh_private_key'):                    # the provider made its own login key for this machine (the dashboard offers it as a download):
                k2 = key + '.theirs'; open(k2, 'w').write(str(m['ssh_private_key']).strip() + '\n'); os.chmod(k2, 0o600)   # it comes with the machine's record; used if ours was not put in. Never printed
            mk = lambda kf: ['ssh', '-i', kf, '-p', str(m['ssh_port']), '-o', 'StrictHostKeyChecking=no', '-o', 'UserKnownHostsFile=/dev/null', '-o', 'LogLevel=ERROR', '-o', 'IdentitiesOnly=yes',
                             '-o', 'ServerAliveInterval=30', '-o', 'ConnectTimeout=30', '-o', 'BatchMode=yes', f"root@{m['ssh_host']}"]
            ssh = None; t_run = time.time()
            for _ in range(24):
                for kf in [key] + ([key + '.theirs'] if m.get('ssh_private_key') else []):
                    if subprocess.run(mk(kf) + ['nvidia-smi -L'], capture_output=True, text=True).returncode == 0: ssh = mk(kf); break
                if ssh: break
                time.sleep(15)
            if not ssh: AD = None; raise AssertionError('the machine runs but accepts neither our key nor its own')
            if ssh[2] != key: shutil.copy(ssh[2], key); os.chmod(key, 0o600); ssh = mk(key); say('logged in with the key the provider made for this machine')
            sshs = ' '.join(ssh)
            busy = subprocess.run(ssh + ['pgrep -f "[k]agglebox.sh|[/]kaggle/temp/run.py" | head -1'], capture_output=True, text=True).stdout.strip()
            if busy: AD = None; LAST['retry'] = 'the machine is busy with an earlier step'; raise AssertionError('an earlier step is still running on this machine')
        elif PROV == 'aic':
            need = float(R.get('need_min') or 60); assert runner_left() > min(need, 120) + 25, 'too little of this GitHub job is left to start a machine'
            offers = aic_offers(R); say('offers that fit:', [(p.get('id'), p.get('vcpus'), round((p.get('gpu_memory_mb') or 0) / 1024), 'GB', (p.get('custom_hourly_price_paise') or 0) / 100, p.get('country')) for p in offers][:6])
            if not offers: LAST['retry'] = 'no GPU free'; raise AssertionError('no offer at AIC Cloud fits this job right now')
            m = None
            for p in offers[:4]:
                st, d = aic('POST', '/api/v1/cloud-gpu', dict(offerId=p['id'], displayName=label, image=R.get('aic_image') or 'nvidia/cuda:12.4.1-cudnn-devel-ubuntu22.04', diskGb=int(R['disk_gb']), sshKey=pub))
                msg = (d.get('error') if isinstance(d, dict) else str(d)) or ''
                say('machine requested:', p.get('id'), st, str(msg)[:160] if st not in (200, 201, 202) else 'accepted')
                if st in (200, 201, 202): rate = (p.get('custom_hourly_price_paise') or 0) / 100; break
                if st in (401, 403, 404, 405): raise AssertionError(f'AIC Cloud does not let this key launch GPU machines ({st}): start one by hand and pass its address')
                if st == 402 or any(w in str(msg).lower() for w in ('wallet', 'balance', 'insufficient', 'funds')): LAST['retry'] = 'wallet too low'; raise AssertionError(f'AIC Cloud wallet too low: {str(msg)[:160]}')
            else: LAST['retry'] = 'no GPU free'; raise AssertionError('none of the fitting offers could be launched')
            for _ in range(80):                                                                    # image pull + start: up to 20 min
                m = next((x for x in aic_list() if x.get('display_name') == label), None)
                if m: iid = m.get('id')
                if m and m.get('status') == 'running' and m.get('ssh_host') and m.get('ssh_port'): break
                if m and m.get('status') in ('error', 'failed', 'destroyed'): break
                time.sleep(15)
            say('machine:', aic_brief(m or {})); assert m and m.get('status') == 'running' and m.get('ssh_host'), 'the machine did not start in 20 min'
            LAST.pop('retry', None)
            ssh = ['ssh', '-i', key, '-p', str(m['ssh_port']), '-o', 'StrictHostKeyChecking=no', '-o', 'UserKnownHostsFile=/dev/null', '-o', 'LogLevel=ERROR',
                   '-o', 'ServerAliveInterval=30', '-o', 'ConnectTimeout=30', '-o', 'BatchMode=yes', f"root@{m['ssh_host']}"]
            sshs = ' '.join(ssh); t_run = time.time()
            for _ in range(40):
                if subprocess.run(ssh + ['nvidia-smi -L'], capture_output=True, text=True).returncode == 0: break
                time.sleep(15)
            else: raise AssertionError('the machine runs but does not accept our login')
        elif PROV == 'gridshare' and R.get('adopt_label'):                                         # 17 Dec: a GridShare machine the owner launched on the website (our public key pasted into its Terminal);
            for k in range(int(R.get('adopt_wait_min', 30)) * 2):                                     # found by its label through the API, so this job can also watch its cost and stop it at the end
                m = next((x for x in machines() if x.get('label') == R['adopt_label'] and x.get('status') == 'running' and float(x.get('rate_per_hr_inr') or 999) <= R['max_rate']), None)
                if m:
                    m = api('GET', f"/v1/instances/{m['id']}")[1]; ssh = SSH(m['ssh']['port'], m['ssh']['host_key_alias'])
                    if subprocess.run(ssh + ['nvidia-smi -L'], capture_output=True, text=True).returncode == 0: break
                if k % 10 == 0: say('waiting for the machine launched by hand:', 'running, but it does not take our key yet' if m else 'none running')
                time.sleep(30)
            else: raise AssertionError('no machine launched by hand could be used')
            iid = m['id']; rate = float(m.get('rate_per_hr_inr') or 0); sshs = ' '.join(ssh); t_run = time.time(); say('machine launched by hand taken over:', brief(m))
        else:
            st, k = api('POST', '/buyers/ssh-keys/', dict(label=label, public_key=pub)); kid = k.get('id') if isinstance(k, dict) else None; say('ssh key added:', st)
            if R.get('swap_id'):                                                                      # 17 Dec: the owner launched this card on the website (no key of ours in it) and said to use it through the API:
                for x in machines():                                                                  # that empty machine is stopped and the same card is asked for at once, with our key
                    if str(x.get('id', '')).startswith(str(R['swap_id'])) and len(str(R['swap_id'])) >= 8 and x.get('status') == 'running' and not str(x.get('label', '')).startswith('namma-'):
                        say('the empty machine launched by hand is stopped to take its card:', api('DELETE', f"/v1/instances/{x['id']}")[0]); time.sleep(3)
            need = float(R.get('need_min') or 60)                                                     # minutes of machine this job needs at the very least
            for k in range(max(1, int(R.get('wait_min', 30)))):                                       # 15 Dec: "no NVIDIA GPU available right now, try again shortly"
                if runner_left() < need + 25: st, m = 0, f'no machine in time: {runner_left():.0f} min of this GitHub job are left, the run needs at least {need:.0f}'; LAST['retry'] = 'no GPU free'; break
                st, m = api('POST', '/v1/instances/', dict(image=R['image'], label=label, gpu_count=1, min_vram_gb=R['min_vram_gb'], disk_gb=R['disk_gb'], ssh_pubkey=pub, env={}, exposed_ports=[]))
                if st != 503: break
                LAST['retry'] = 'no GPU free'
                if k % 5 == 0: say(f'no GPU free at the provider (asked {k + 1} times, once a minute, for up to {R.get("wait_min", 30)} min)')
                time.sleep(60)
            say('machine requested:', st, brief(m) if isinstance(m, dict) else m)
            if st == 402: LAST['retry'] = 'wallet too low'
            assert st in (200, 201, 202) and isinstance(m, dict) and m.get('id'), f'could not rent: {m}'
            iid = m['id']; LAST.pop('retry', None)
            for _ in range(60):                                                                    # up to 20 min to start
                st, m = api('GET', f'/v1/instances/{iid}')
                if isinstance(m, dict) and m.get('status') in ('running', 'error', 'stopped'): break
                time.sleep(20)
            say('machine:', brief(m)); assert m.get('status') == 'running', f'machine did not start: {m.get("status")}'
            rate = float(m.get('rate_per_hr_inr') or 0); assert rate <= R['max_rate'], f'rate {rate} above max_rate {R["max_rate"]}: refused'
            sh_ = m['ssh']; ssh = SSH(sh_['port'], sh_['host_key_alias']); t_run = time.time(); sshs = ' '.join(ssh)
            for _ in range(20):                                                                    # sshd can lag the status
                if subprocess.run(ssh + ['nvidia-smi -L'], capture_output=True, text=True).returncode == 0: break
                time.sleep(15)
        if not ATT:
            say('GPU:', subprocess.run(ssh + ['nvidia-smi --query-gpu=name,memory.total --format=csv,noheader; nproc; free -g | awk \'/Mem/{print $2" GB RAM"}\'; df -h / | tail -1'],
                                       capture_output=True, text=True).stdout.strip().replace('\n', ' | '))
            fetch, _ = links()                                                                     # fresh links: they last about an hour
            open(f'{Wd}/code/run.py', 'w').write(prelude(open(f'{V}/run.py').read(), env, fetch))
            t = time.time(); _clean = 'rm -rf /root/w /kaggle/working /kaggle/temp/v3 /kaggle/temp/input /kaggle/temp/run.py'   # (a machine used before: nothing of the earlier job may remain)
            try: r = subprocess.run(f'tar cf - -C {Wd} . | {sshs} "{_clean}; mkdir -p /root/w && tar xf - -C /root/w"', shell=True, timeout=100)
            except subprocess.TimeoutExpired: r = subprocess.CompletedProcess([], 1)
            if r.returncode != 0:                                                                  # 16 Dec 21:15: to one host the 1.5 MB stream stalled every time while short commands went through;
                say('the copy to the machine stalled: the bundle goes to the private results dataset and the machine downloads it (one short command)')   # 22:15: sending the files in short pieces failed there too
                import tarfile
                bun = Wd + '.tar'; pth_ = f'handoff/{name}-{int(time.time())}.tar'
                with tarfile.open(bun, 'w') as tf_: tf_.add(Wd, arcname='.')
                hf.upload_file(path_or_fileobj=bun, path_in_repo=pth_, repo_id=res_repo, repo_type='dataset', commit_message='job bundle for a rented machine (removed after the copy)')
                url_ = hf_links(res_repo, [pth_], tok)[0]; ok = False
                get = f"{_clean}; mkdir -p /root/w && curl -fsSL --retry 5 --retry-delay 5 '{url_}' | tar xf - -C /root/w && test -s /root/w/code/run.py && test -s /root/w/input/namma-code/code.pack && echo COPIED"
                for _c in range(8):
                    try: g = subprocess.run(ssh + [get], capture_output=True, text=True, timeout=240); ok = 'COPIED' in g.stdout
                    except subprocess.TimeoutExpired: ok = False
                    if ok: break
                    say(f'the machine did not take the bundle (try {_c + 1} of 8)'); time.sleep(10)
                try: hf.delete_file(pth_, repo_id=res_repo, repo_type='dataset', commit_message='job bundle removed'); os.remove(bun)
                except Exception as e: say('bundle not removed from the results dataset:', str(e)[:100])
                r = subprocess.CompletedProcess([], 0 if ok else 1)
            assert r.returncode == 0, 'copy to the machine failed'; say(f'code and settings copied in {(time.time() - t) / 60:.1f} min; job settings', env)
            os.remove(f'{Wd}/code/run.py')                                                         # it holds the links
            subprocess.run(ssh + ['nohup bash /root/w/code/kagglebox.sh > /dev/null 2>&1 &'], check=True); say('job started on the machine')
            if R.get('carry'):
                state_save(hf, res_repo, name, key, dict(provider='manual' if MAN else PROV, ssh=ssh, t_run=t_run, iid=iid, kid=kid, rate=locals().get('rate') or 0, label=label, adopt_id=AD, cfg=os.path.basename(os.environ.get('RUN_JSON') or ''))); say('this run may outlast one GitHub job: its hand-over note is stored')
        # watch: the job's own log (progress bars left out), and whether the machine is working at all (GPU, CPU, growing logs)
        seen, last_bytes, idle, tick, gone_for = 0, -1, 0, 0, 0
        while True:
            mins = (time.time() - t_run) / 60
            if R.get('carry') and runner_left() < 22 and mins < R['hard_min']:                   # the job goes on; the next GitHub job takes over the watching
                result = 'carry'; break
            if mins > R['hard_min'] or runner_left() < 22:                                       # 22 min: packing, pulling the outputs, stopping
                result = f"error: stopped at the safety limit ({mins:.0f} min of machine, {runner_left():.0f} min of this GitHub job left)"; break
            time.sleep(60); tick += 1
            look = ("cat /root/w/out/log.txt /root/w/out/run.log 2>/dev/null | tr '\\r' '\\n' | grep -a -v -E 'it/s|s/it|%\\||non monotonically increasing' | tail -n +" + str(seen + 1) + " | head -400;"
                    " echo __GPU__ $(nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader,nounits | head -1);"
                    " echo __LOAD__ $(cut -d' ' -f1 /proc/loadavg);"
                    " echo __BYTES__ $(cat /root/w/out/*.log /kaggle/temp/v3/*.log 2>/dev/null | wc -c);"
                    " if test -f /root/w/out/DONE; then echo __DONE__; fi")
            r = subprocess.run(ssh + [look], capture_output=True, text=True)
            if r.returncode:
                gone_for += 1; say('could not reach the machine:', r.stderr[-150:])
                if gone_for >= int(R.get('lost_min', 10)):                                       # 16 Dec: both venue machines went down at the provider (status "starting" for hours) and this loop waited on
                    LAST['lost'] = True; LAST['retry'] = 'the machine was lost'
                    raise AssertionError(f'the machine could not be reached for {gone_for} min in a row: it has stopped or its host is offline. Nothing can be collected from it; the step starts again on a machine with that name')
                continue
            gone_for = 0
            get = lambda tag: next((x[len(tag):].strip() for x in r.stdout.splitlines() if x.startswith(tag)), '')
            lines = [x for x in r.stdout.splitlines() if x.strip() and not x.startswith('__')]
            for x in lines: print('   machine', x[:300], flush=True)
            seen += len(lines)
            if '__DONE__' in r.stdout: result = 'done'; break
            g = get('__GPU__').replace(',', ' ').split(); util = int(g[0]) if g and g[0].isdigit() else -1; b = int(get('__BYTES__') or 0)
            try: load = float(get('__LOAD__') or 0)
            except ValueError: load = 0.0
            working = util >= 5 or b != last_bytes or load > 1.5; idle = 0 if working else idle + 1; last_bytes = b
            if tick % 5 == 0:
                c_ = api('GET', f'/v1/instances/{iid}')[1] if iid and PROV == 'gridshare' else None
                cost = c_.get('total_cost_inr') if isinstance(c_, dict) else (round(max(mins / 60, 1) * float(locals().get('rate') or 0)) if PROV == 'aic' else 'not known (by-hand machine)')
                print(f'   watch {mins:5.0f} min  GPU {util:>3} %  mem {g[1] if len(g) > 1 else "?"} MiB  CPU load {load}  cost so far Rs {cost}', flush=True)
            if tick % 5 == 0 and float(R.get('min_balance') or 0) > 0 and iid and PROV == 'gridshare':                      # another job of ours shares the wallet: stop before it runs dry
                w_ = api('GET', '/buyers/wallet')[1]; bal = w_.get('total_inr', w_.get('balance_inr')) if isinstance(w_, dict) else None
                if isinstance(bal, (int, float)) and bal < float(R['min_balance']): result = f"error: stopped, the GPU wallet is down to Rs {bal:.0f} (limit Rs {R['min_balance']}): top it up and start this job again"; break
            if idle >= R['stall_min']: result = f"error: stopped, the machine did nothing for {R['stall_min']} min (GPU idle, CPU idle, logs not growing)"; break
        if result == 'carry':
            KEEP = True; LAST['carry'] = name; say(f'{mins:.0f} min of machine so far, the job is still working: handed on to the next GitHub job'); return 'carry'
        # outputs: shards made by the machine, pulled over several connections
        os.makedirs(out, exist_ok=True); bk = os.path.abspath('rent_back'); shutil.rmtree(bk, ignore_errors=True); os.makedirs(bk)
        if result != 'done' and (MAN or AD):                                                   # a by-hand machine keeps running: end our job on it
            subprocess.run(ssh + ['pkill -f kagglebox.sh; pkill -f /kaggle/temp/run.py; pkill -f simple_trainer.py; sleep 3; true'], capture_output=True, text=True, timeout=120)
        if result != 'done':                                                                   # stopped by us: pack what there is
            subprocess.run(ssh + ['cd /kaggle/working 2>/dev/null && python3 /root/w/code/pack.py'], capture_output=True, text=True, timeout=1200)
        subprocess.run(f'{sshs} "tar cf - -C /root/w/out ." | tar xf - -C {bk}', shell=True)
        for f in ('done.json', 'run.log', 'setup.log', 'log.txt'):
            if os.path.exists(f'{bk}/{f}'): shutil.copy(f'{bk}/{f}', f'{out}/rent_{f}' if f != 'run.log' else f'{out}/run.log')
        ls = subprocess.run(ssh + ['ls -l /root/w/back/part.* 2>/dev/null | awk \'{print $5, $9}\''], capture_output=True, text=True).stdout.split('\n')
        shards = sorted((x.split()[1], int(x.split()[0])) for x in ls if len(x.split()) == 2); t = time.time()
        def pull(s):
            dst = f'{bk}/{os.path.basename(s[0])}'
            for k in range(5):
                r_ = subprocess.run(f'{sshs} "cat {s[0]}" > {dst}', shell=True)
                if r_.returncode == 0 and os.path.getsize(dst) == s[1]: return True
                time.sleep(10)
            return False
        with ThreadPoolExecutor(int(R['streams'])) as ex: got = list(ex.map(pull, shards))
        gb = sum(s[1] for s in shards) / 1e9; dt = max(time.time() - t, 1)
        say(f'outputs pulled: {sum(got)} of {len(shards)} parts, {gb:.2f} GB in {dt / 60:.1f} min ({gb * 1000 / dt:.1f} MB/s over {R["streams"]} connections)')
        if shards and all(got): subprocess.run('cat ' + ' '.join(f'{bk}/{os.path.basename(s[0])}' for s in shards) + f' | tar xf - -C {out}', shell=True)
        done = json.load(open(f'{bk}/done.json')) if os.path.exists(f'{bk}/done.json') else {}
        if result == 'done': result = 'complete' if done.get('rc') == 0 and all(got) else f"error: run.py ended with exit {done.get('rc')}" if all(got) else 'error: some outputs could not be pulled'
        if result == 'complete' and env.get('PREP_STOP') == '1' and os.path.exists(f'{out}/prep.json'):      # frames + cameras for later runs
            pn = str(cfg.get('prep_name') or name); sd = os.path.abspath('rent_shards'); shutil.rmtree(sd, ignore_errors=True); os.makedirs(sd)
            for s in shards: shutil.move(f'{bk}/{os.path.basename(s[0])}', f'{sd}/{os.path.basename(s[0])}.tar')   # parts of ONE tar stream, in name order
            hf.create_repo(res_repo, repo_type='dataset', private=True, exist_ok=True)
            try: hf.delete_folder(f'prep/{pn}/shards', repo_id=res_repo, repo_type='dataset')      # an older prep of this name must not mix in (its parts are one stream)
            except Exception: pass
            hf.upload_folder(folder_path=sd, path_in_repo=f'prep/{pn}/shards', repo_id=res_repo, repo_type='dataset', commit_message=f'prep {pn}')
            for f in ('prep.json', 'sfm_report.json', 'source.json', 'pick.json'):
                if os.path.exists(f'{out}/{f}'): hf.upload_file(path_or_fileobj=f'{out}/{f}', path_in_repo=f'prep/{pn}/{f}', repo_id=res_repo, repo_type='dataset')
            say(f'PREP STORED as "{pn}": {len(shards)} parts, {gb:.2f} GB (private results dataset, prep/{pn})')
    except Exception as e:
        result = f'error: {type(e).__name__}: {str(e)[:300]}'; say('RENT FAILED:', result)
    finally:
        if KEEP: return 'carry'
        if ATT or R.get('carry'): state_clear(hf, res_repo, name)
        if AD and PROV == 'aic':                    # a machine found by name: destroyed after the last step, or when a step fails that the rest needs
            LAST['cost_inr'] = round((time.time() - (t_run or time.time())) / 3600 * float(locals().get('rate') or 0)); say('this step on the machine: about Rs', LAST['cost_inr'])
            mins = (time.time() - (t_run or time.time())) / 60; bad = not str(result).startswith('complete')
            quick = bad and t_run and not LAST.get('lost') and mins < float(R.get('quick_fail_min', 20))    # died in set-up (16 Dec: a missing library, 3 min): a fault of
            if quick:                                                              # ours to correct, not a reason to go on or to lose the machine
                LAST['quick_fail'] = True; say(f'this step failed after {mins:.0f} min, a set-up fault: the machine stays for a corrected run and the '
                                               'chain stops here (the sweeper destroys the machine if no job follows within 45 min)')
            gone = (LAST.get('lost') and not R.get('not_ours')) or (not quick and (R.get('destroy_after') or (bad and R.get('destroy_on_fail', True))))
            if gone: aic_destroy(AD, say)
            elif quick: pass
            else: say('the machine stays: the next step runs on it')
        if iid and PROV == 'aic':
            LAST['cost_inr'] = round(max((time.time() - (t_run or time.time())) / 3600, 1.0) * float(locals().get('rate') or 0)); say('cost of this machine: about Rs', LAST['cost_inr'], '(first hour charged in full)')
            aic_destroy(iid, say)
        if iid and PROV == 'gridshare':
            try: LAST['cost_inr'] = float((api('GET', f'/v1/instances/{iid}')[1] or {}).get('total_cost_inr') or 0); say('cost of this machine: Rs', LAST['cost_inr'])
            except Exception: pass
            for _ in range(5):
                try: say('MACHINE STOPPED:', api('DELETE', f'/v1/instances/{iid}')[0]); break
                except Exception as e: say('stop call failed, again:', str(e)[:100]); time.sleep(10)
        try:                                       # the provider can move a job to a new machine id with the same label: stop those too
            for _ in range(5):
                live = [] if (MAN or PROV != 'gridshare') else [x for x in machines() if str(x.get('label', '')).startswith(label) and x.get('status') not in ('stopped', 'error', 'deleted', 'terminated')]
                if MAN or not live: say('a by-hand machine: not ours to stop' if MAN and not iid else 'no machine of this job is left running'); break
                for x in live: say('stopping', str(x.get('id'))[:8], x.get('status'), api('DELETE', f"/v1/instances/{x['id']}")[0])
                time.sleep(15)
            else: say('CHECK THE MACHINES BY HAND (gpu-status / gpu-stop): one still shows as running')
        except Exception as e: say('CHECK THE MACHINES BY HAND:', str(e)[:100])
        if kid and PROV == 'gridshare': say('ssh key removed:', api('DELETE', f'/buyers/ssh-keys/{kid}')[0])
        for x in (key, key + '.pub'):
            if os.path.exists(x): os.remove(x)
        shutil.rmtree(Wd, ignore_errors=True)
        if t_run: say(f'machine time ~{(time.time() - t_run) / 60:.0f} min; run: {result}')
        if MAN: say('THIS MACHINE WAS STARTED BY HAND AND IS STILL RUNNING AND BILLING: destroy it at the provider unless another step follows on it.')
    return result
