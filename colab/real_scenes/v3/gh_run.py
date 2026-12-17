"""GitHub Actions side of namma-v3 (.github/workflows/namma-v3.yml). The cloud session that writes the code cannot reach kaggle.com;
GitHub's runners can. input -> private Kaggle dataset (DL3DV frames are fetched here, so the HF token stays a GitHub secret)
-> push the Kaggle job (v3/run.py) -> wait -> download its outputs -> private HF dataset <hf user>/namma-v3-out/<run> + metrics here.
RUN.json: n         run counter: change it to start a run (0 = do nothing)
          collect   true: push nothing, just wait for the job already on Kaggle and collect its outputs
          source    dl3dv:auto | dl3dv:<scene hash> | dl3dv-video:<hash> | kaggle:<owner>/<dataset> (a video or frames already
                    on Kaggle) | hf:<owner>/<dataset>:<path of a video> (private HF dataset, e.g. the app's inbox);
                    several videos of one venue: hf:<owner>/<dataset>:<path 1>,<path 2> (joined in that order), or a Kaggle
                    dataset holding several videos (joined in name order)
          kaggle_user, env (overrides run.py settings, e.g. {"STEPS": "30000", "PREVIEW": "7000"})
          backend   "modal": run the job on a rented card instead of Kaggle (gpu, hours, image: see big_gpu.py); the inputs
                    are still taken from Kaggle datasets, the tour is built and published here as usual
                    "rent" (15 Dec): the same job on a rented GridShare machine (v3/rent_gpu.py, GPU_API secret). source is
                    hf:<repo>:<job>/video.json (the machine fetches the videos itself); "prep": "<name>" trains from an
                    earlier prep run's frames + cameras (a run with env PREP_STOP=1 stores them under that name)
          runner_env  settings for the tour build on the runner (e.g. {"TOUR_FORMAT": "lod"})
          places    "gemini" (default when the GEMINI_API_KEY secret exists) or "off"; places_frames (40): frames asked
Secrets: KAGGLE_API_TOKEN (contents of ~/.kaggle/access_token), HF_TOKEN (write; "Agree" clicked on DL3DV/DL3DV-Benchmark)."""
import glob, json, os, shutil, subprocess, sys, time
V = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, V)
cfg = json.load(open(os.environ.get('RUN_JSON') or f'{V}/RUN.json'))                     # RUN_JSON: the inbox runner's settings
import kaggle_io                                                                              # the Kaggle account is the token's own
KU = kaggle_io.account(cfg); KID = f"{KU}/{cfg.get('kernel', 'namma-v3')}"                      # inbox jobs: their own kernel
FROM = cfg.get('from_user') or KU      # patch runs: the account the earlier run and the clip live on; its token is KAGGLE_FROM_TOKEN
TOKENS = {FROM: os.environ['KAGGLE_FROM_TOKEN']} if FROM != KU and os.environ.get('KAGGLE_FROM_TOKEN') else {}
if os.environ.get('COLLECT'): cfg['collect'] = True                                       # the workflow's follow-up jobs
OUT = os.path.abspath('out'); T0 = time.time(); RUN = time.strftime('%Y%m%d-%H%M')
BACKEND = cfg.get('backend', 'kaggle')                 # 'modal' (11 Dec): the same job on a rented card (v3/big_gpu.py, v3/modal_app.py)
MRUN = str(cfg.get('modal_run') or RUN)                # its name on the Modal volume ("collect" names the earlier run to fetch)
os.environ.update({k: str(v) for k, v in cfg.get('runner_env', {}).items()})   # settings of the tour build on this runner

def say(*a): print(f'[{(time.time() - T0) / 60:5.1f} min]', *a, flush=True)

def stage(name, **kw):
    """Progress for the app: <inbox>/<job>/status.json, only when started by the inbox runner (INBOX_JOB set)."""
    if os.environ.get('INBOX_JOB'):
        try: import inbox; inbox.set_status(os.environ['INBOX_JOB'], name, **kw)
        except Exception as e: say('status update failed:', str(e)[:200])

def lfs_types(api, repo, kinds=('splat', 'ply', 'glb', 'spz', 'sog', 'bin', 'npz', 'mp4', 'jpg', 'png', 'webp')):
    """The Hub now rejects small binary files sent as plain git blobs (28 Oct: a quick run's 1 MB model.splat). Files of these
    types go to large-file storage whatever their size."""
    from huggingface_hub import hf_hub_download
    try: ga = open(hf_hub_download(repo, '.gitattributes', repo_type='dataset', token=api.token, force_download=True, local_dir='ga')).read()
    except Exception: ga = ''
    add = [f'*.{k} filter=lfs diff=lfs merge=lfs -text' for k in kinds if f'*.{k} filter=lfs' not in ga]
    if add: api.upload_file(path_or_fileobj=(ga.rstrip('\n') + '\n' + '\n'.join(add) + '\n').encode(), path_in_repo='.gitattributes',
                            repo_id=repo, repo_type='dataset', commit_message='large-file storage for splat/model/media types')

def kg(*args, check=True):
    r = subprocess.run(['kaggle', *args], capture_output=True, text=True); out = (r.stdout + r.stderr).strip()
    if check and r.returncode: sys.exit(f'kaggle {" ".join(args[:2])} failed: {out[-800:]}')
    return r.returncode, out

if not cfg.get('n'): say('RUN.json n = 0: nothing to do'); sys.exit(0)
assert os.environ.get('KAGGLE_API_TOKEN'), 'add the repository secret KAGGLE_API_TOKEN (contents of ~/.kaggle/access_token)'
src = cfg['source']; env = dict(cfg.get('env', {})); info = dict(source=src, github_run=RUN)
EXTRA_FETCH = []                                  # inputs the job fetches by link besides its Kaggle datasets
if cfg.get('collect'):                         # only wait for the version already on Kaggle and collect it (e.g. after a cancelled run)
    say('collect only: no new Kaggle version'); t_push = 0; s = 'complete'
    if BACKEND == 'modal': assert cfg.get('modal_run'), 'collect on Modal: name the run to fetch in "modal_run"'
else:
    if BACKEND == 'rent':                                                                     # the machine fetches its big inputs itself
        assert src.startswith('hf:') or cfg.get('prep') or cfg.get('warm'), 'backend rent: "source": "hf:<repo>:<job>/video.json" and/or "prep": "<name>"'
        datasets = []; info['rent'] = dict(prep=cfg.get('prep'))
        if src.startswith('hf:'): env['SOURCE'] = 'kaggle:namma-in-video'
        if cfg.get('prep') or cfg.get('warm'): env['REUSE'] = '1'
        if cfg.get('warm'): env['WARM'] = '1'; info['warm'] = cfg['warm']
    elif src == 'prep':                                                                      # 16 Dec: a Kaggle job trains from a prep stored in the
        import rent_gpu; from huggingface_hub import HfApi                                   # private results dataset (frames + cameras of a rented or
        assert cfg.get('prep'), '"source": "prep" needs "prep": "<name>"'                    # Kaggle prep run), fetched by the job through signed links
        _t = os.environ['HF_TOKEN']; e_, k_ = rent_gpu.prep_entry(f"{HfApi(token=_t).whoami()['name']}/namma-v3-out", cfg['prep'], _t)
        EXTRA_FETCH.append(e_); say(f"frames and cameras the job fetches itself: prep {cfg['prep']} ({k_} parts)")
        datasets, env['REUSE'] = [], '1'; info['reuse'] = f"prep:{cfg['prep']}"
        if cfg.get('video_too'):                                                             # the videos too (run.py RESOLVE_HOW=dpvo tracks the dense video)
            _vt = os.environ.get(str(cfg.get('video_token') or '')) or _t; _r, _p = str(cfg['video_too'])[3:].split(':', 1)
            e_v, vi_ = rent_gpu.video_entry(_r, _p, _vt, probe=False); EXTRA_FETCH.append(e_v); say('videos the job fetches itself:', vi_)
        if cfg.get('prior'):                                                                 # rough camera poses for the solve (final/vggt_prior.py; run.py RESOLVE)
            EXTRA_FETCH.append(dict(dir='namma-prior', files=[['prior.npz', rent_gpu.hf_links(f"{HfApi(token=_t).whoami()['name']}/namma-v3-out", [f"priors/{cfg['prior']}/prior.npz"], _t)[0]]])); info['prior'] = cfg['prior']
        if cfg.get('pick_from'): EXTRA_FETCH.append(dict(dir='namma-pick', files=[['pick.npz', rent_gpu.hf_links(f"{HfApi(token=_t).whoami()['name']}/namma-v3-out", [f"priors/{cfg['pick_from']}/pick.npz"], _t)[0]]]))
        if cfg.get('join'):                                                                  # two videos' own camera solves (final/sfm_join.py; run.py RESOLVE_HOW=join)
            _rr = f"{HfApi(token=_t).whoami()['name']}/namma-v3-out"
            EXTRA_FETCH.append(dict(dir='namma-join', files=[[f'{t_}_{b_}', rent_gpu.hf_links(_rr, [f'priors/{nm_}/sparse/{b_}'], _t)[0]] for t_, nm_ in zip('ab', cfg['join']) for b_ in ('cameras.bin', 'images.bin', 'points3D.bin')])); info['join'] = cfg['join']
            if cfg.get('join_loc'): EXTRA_FETCH.append(dict(dir='namma-join', files=[['join_loc.npz', rent_gpu.hf_links(_rr, [str(cfg['join_loc'])], _t)[0]]]))   # the located frames of an earlier join run
    elif src.startswith('hflink:'):                                                          # 16 Dec, the venue's 28 GB of video: the Kaggle job
        import rent_gpu                                                                      # fetches the files itself through signed links (about an
        repo_, path_ = src[7:].split(':', 1)                                                 # hour's life: a job with nothing attached starts in under a
        vtok = os.environ.get(str(cfg.get('video_token') or '')) or os.environ.get('HF_TOKEN')   # minute), nothing passes through this runner
        e_, vi_ = rent_gpu.video_entry(repo_, path_, vtok); EXTRA_FETCH.append(e_); say('videos the job fetches itself:', vi_)
        datasets, env['SOURCE'] = [], 'kaggle:namma-in-video'
    elif src.startswith('dl3dv:'):
        tok = os.environ.get('HF_TOKEN'); assert tok, 'add the repository secret HF_TOKEN (after clicking Agree on DL3DV/DL3DV-Benchmark)'
        import dl3dv
        from PIL import Image
        scene = src[6:]; rc, st = 1, ''; RES = cfg.get('dl3dv_res', 'images_4')            # images_4 960x540, images_2 1920x1080
        suf = '' if RES == 'images_4' else '-' + RES.replace('images_', 'r')
        if scene != 'auto':                                                                    # already on Kaggle? then no download
            rc, st = kg('datasets', 'status', f'{KU}/namma-dl3dv-{scene[:10]}{suf}', check=False)
        if rc or 'ready' not in st.lower(): scene, folder = dl3dv.fetch(scene, 'dl', tok, RES)
        info['scene'] = scene; slug = f'namma-dl3dv-{scene[:10]}{suf}'; DS = f'{KU}/{slug}'    # one dataset per scene + size: no races
        rc, st = kg('datasets', 'status', DS, check=False)
        if rc or 'ready' not in st.lower():
            files = sorted(glob.glob(f'{folder}/*.png') + glob.glob(f'{folder}/*.jpg')); assert files, f'no frames in {folder}'
            os.makedirs('fr', exist_ok=True); os.makedirs('in', exist_ok=True)
            for f in files: Image.open(f).convert('RGB').save(f'fr/{os.path.splitext(os.path.basename(f))[0]}.jpg', quality=95)
            shutil.make_archive('in/frames', 'zip', 'fr'); say(len(files), 'frames ->', f"{os.path.getsize('in/frames.zip') / 1e6:.0f} MB zip")
            json.dump(dict(title=slug, id=DS, licenses=[dict(name='other')]), open('in/dataset-metadata.json', 'w'))
            say(kg('datasets', 'create', '-p', 'in', '-q')[1][-300:]); kaggle_io.wait_ready(DS, say)
        else: say('dataset', DS, 'already on Kaggle')
        datasets, env['SOURCE'] = [DS], f'kaggle:{slug}'
    elif src.startswith('dl3dv-video:'):                                                       # the scene's original phone video:
        scene = src[12:]; slug = f'namma-dl3dv-{scene[:10]}-video'; DS = f'{KU}/{slug}'; info['scene'] = scene  # more frames than
        rc, st = kg('datasets', 'status', DS, check=False)                                     # the ~400 DL3DV extracted
        if rc or 'ready' not in st.lower():
            from huggingface_hub import HfApi, hf_hub_download
            tok = os.environ.get('HF_TOKEN'); vr = 'DL3DV/DL3DV-ALL-video'; api = HfApi(token=tok)
            sub = next(k for k in [f'{i}K' for i in range(1, 12)] if api.file_exists(vr, f'{k}/{scene}/video.mp4', repo_type='dataset'))
            os.makedirs('in', exist_ok=True)
            shutil.move(hf_hub_download(vr, f'{sub}/{scene}/video.mp4', repo_type='dataset', token=tok, local_dir='dl'), 'in/video.mp4')   # move, not copy: an 8 GB video twice fills the runner
            pr = subprocess.run('ffprobe -v error -show_entries stream=codec_name,width,height,r_frame_rate,nb_frames:format=duration,size '
                                '-of json in/video.mp4', shell=True, capture_output=True, text=True); print(pr.stdout[-1500:], flush=True)
            try: info['ffprobe'] = json.loads(pr.stdout)
            except Exception: pass
            json.dump(dict(title=slug, id=DS, licenses=[dict(name='other')]), open('in/dataset-metadata.json', 'w'))
            say(kg('datasets', 'create', '-p', 'in', '-q')[1][-300:]); kaggle_io.wait_ready(DS, say)
        else: say('dataset', DS, 'already on Kaggle')
        datasets, env['SOURCE'] = [DS], f'kaggle:{slug}'
    elif src.startswith('hf:'):                                                               # a video in a private HF dataset (the app's inbox):

        repo_, path_ = src[3:].split(':', 1)

        # Use the actual manifest filename as the job ID when INBOX_JOB is absent.
        manifest_name = os.path.basename(path_.rstrip('/'))

        if os.environ.get('INBOX_JOB'):
            job = os.environ['INBOX_JOB']
        elif manifest_name.endswith('.json') and '/' not in path_.strip('/'):        # 15 Dec: only a top-level <job>.json; for
            job = os.path.splitext(manifest_name)[0]                                # <job>/video.json the job is the folder (it
                                                                                    # was 'video': every app job shared namma-in-video)
        else:
            job = path_.strip('/').split('/')[0]

        slug = ('namma-in-' + ''.join(
            c for c in job.lower() if c.isalnum() or c == '-'
        ))[:50]
        DS = f'{KU}/{slug}'
        info['inbox_job'] = job

        rc, st = kg('datasets', 'status', DS, check=False)
        if rc or not st.strip().lower().endswith('ready'):
            from huggingface_hub import hf_hub_download
            os.makedirs('in', exist_ok=True); ext = os.path.splitext(path_)[1] or '.mp4'
            _man = {}
            if path_.endswith('.json'):
                try: _man = json.load(open(hf_hub_download(repo_, path_, repo_type='dataset', token=os.environ.get('HF_TOKEN'), local_dir='dl')))
                except Exception: _man = {}
            if _man.get('separate') and _man.get('videos'):                               # 15 Dec: videos staged by stage_videos.py (two 15 GB
                import inbox                                                              # files): each on its own, the job reads them as one
                for k, v_ in enumerate(_man['videos']):
                    e2 = os.path.splitext(str(v_.get('name') or ''))[1].lower() or '.mp4'
                    inbox.join_parts(repo_, v_, f'in/video{k + 1:02d}{e2}', os.environ.get('HF_TOKEN'))
                    say('video', k + 1, f"{os.path.getsize(f'in/video{k + 1:02d}{e2}') / 1e9:.2f} GB, checksum matches")
            elif path_.endswith('.json'):                                                # the app's parts -> one video
                import inbox; m = inbox.assemble(repo_, path_, 'in/video', os.environ.get('HF_TOKEN')); ext = os.path.splitext(m.get('name', ''))[1] or '.mp4'
                os.rename('in/video', f'in/video{ext}')
            elif ',' in path_:                                                            # several videos, one per wing (12 Dec):
                for k, pp in enumerate(x.strip() for x in path_.split(',') if x.strip()):  # the job joins them in this order
                    e2 = os.path.splitext(pp)[1] or '.mp4'
                    shutil.move(hf_hub_download(repo_, pp, repo_type='dataset', token=os.environ.get('HF_TOKEN'), local_dir='dl'), f'in/video{k + 1:02d}{e2}')
                    say('video', k + 1, pp, f"{os.path.getsize(f'in/video{k + 1:02d}{e2}') / 1e6:.0f} MB")
            else: shutil.move(hf_hub_download(repo_, path_, repo_type='dataset', token=os.environ.get('HF_TOKEN'), local_dir='dl'), f'in/video{ext}')
            if os.path.exists(f'in/video{ext}'): say('video', path_, f"{os.path.getsize(f'in/video{ext}') / 1e6:.0f} MB")
            json.dump(dict(title=slug, id=DS, licenses=[dict(name='other')]), open('in/dataset-metadata.json', 'w'))
            say(kg('datasets', 'create', '-p', 'in', '-q')[1][-300:]); kaggle_io.wait_ready(DS, say)
        datasets, env['SOURCE'] = [DS], f'kaggle:{slug}'
    elif src.startswith('github:'):
        # A repository-tracked video can be used as the reproducible sample input.
        # The GitHub runner stages it as a private Kaggle dataset, then the same
        # Kaggle kernel path used by normal production runs consumes it.
        rel = src[7:]
        root = os.path.realpath(os.getcwd())
        video = os.path.realpath(os.path.join(root, rel))
        if os.path.commonpath((root, video)) != root:
            sys.exit('github: source must stay inside the checked-out repository')
        if not os.path.isfile(video):
            sys.exit(f'github: input file not found: {rel}')
        if os.path.splitext(video)[1].lower() not in ('.mp4', '.mov'):
            sys.exit('github: sample input must be an .mp4 or .mov video')
        slug = str(cfg.get('kaggle_dataset', 'namma-r1-sample')).strip().lower()
        if not slug or any(not (c.isalnum() or c == '-') for c in slug):
            sys.exit('kaggle_dataset must contain only lowercase letters, digits and hyphens')
        DS = f'{KU}/{slug}'
        os.makedirs('in', exist_ok=True)
        shutil.copy2(video, os.path.join('in', os.path.basename(video)))
        say('staging repository sample as a private Kaggle input:', DS, os.path.basename(video))
        kaggle_io.push_dataset('in', DS, 'NAMMA Round 1 Sample',
                               f'NAMMA v3 sample input for run {cfg.get("n")}', say)
        datasets, env['SOURCE'] = [DS], f'kaggle:{slug}'
        info['sample_input'] = rel
    elif src.startswith('reuse:'):                                                            # an earlier run's frames + camera model
        datasets, env['REUSE'] = [], '1'; info['reuse'] = src[6:]                                # (its Kaggle output; own account)
    elif src.startswith('patch:'):
        assert FROM == KU or TOKENS.get(FROM), f'from_user {FROM}: KAGGLE_FROM_TOKEN is not set'    # fix one spot (final/patch_job.py, 12 Dec)
        clip = cfg.get('clip', '')                                                            # earlier run's output + the re-filmed clip
        if clip.startswith('hf:'):                     # sent from a tour (fix_inbox.py): the clip is in a private HF dataset -> a Kaggle dataset
            from huggingface_hub import hf_hub_download
            repo_, path_ = clip[3:].split(':', 1); cj = path_.split('/')[0]; cds = f"{KU}/namma-fixclip-{cj}"[:60]
            rc, st = kg('datasets', 'status', cds, check=False)
            if rc or not st.strip().lower().endswith('ready'):
                os.makedirs('clip_in', exist_ok=True)
                tok_ = os.environ.get('INBOX_HF_TOKEN') or os.environ.get('HF_TOKEN')
                if path_.endswith('.json'):                                                   # the Capture app's upload in parts (add a room)
                    import inbox; inbox.assemble(repo_, path_, 'clip_in/video.mp4', tok_)
                else: shutil.move(hf_hub_download(repo_, path_, repo_type='dataset', token=tok_, local_dir='clip_dl'), 'clip_in/video.mp4')
                say('clip', f"{os.path.getsize('clip_in/video.mp4') / 1e6:.0f} MB")
                json.dump(dict(title=cds.split('/')[1], id=cds, licenses=[dict(name='other')]), open('clip_in/dataset-metadata.json', 'w'))
                say(kg('datasets', 'create', '-p', 'clip_in', '-q')[1][-200:]); kaggle_io.wait_ready(cds, say)
            clip = f'kaggle:{cds}'
        assert clip.startswith('kaggle:'), 'patch: name the re-filmed clip as "clip": "kaggle:<dataset>" or "hf:<repo>:<path>"'
        ds_ = clip[7:] if '/' in clip[7:] else f'{FROM}/{clip[7:]}'
        with kaggle_io.as_user(TOKENS.get(ds_.split('/')[0])): rc, st = kg('datasets', 'status', ds_, check=False)
        if rc or 'ready' not in st.lower(): sys.exit(f'clip dataset {ds_} is not ready: nothing started')
        datasets = [ds_]; env.update(PATCH='1', SOURCE=f'kaggle:{ds_.split("/")[-1]}'); env.setdefault('FAST', '1'); info['patch_base'] = src[6:]
        sp_ = cfg.get('spot')                                                                 # the spot marked in the tour: [x, y, z, r] (room
        if isinstance(sp_, dict):                                                             # metres), or {space, folder, n}: fix n of that
            from huggingface_hub import hf_hub_download                                       # tour's pois.json (never printed: public log)
            fx = json.load(open(hf_hub_download(sp_['space'], f"{sp_['folder']}/pois.json", repo_type='space', local_dir='spot_dl',
                                                token=os.environ.get('HF_SPACE_TOKEN') or os.environ.get('HF_TOKEN')))).get('fixes') or []
            assert len(fx) >= int(sp_.get('n', 1)) >= 1, f"the tour has {len(fx)} marked spots, not spot {sp_.get('n', 1)}"
            f_ = fx[int(sp_.get('n', 1)) - 1]; sp_ = list(f_['pos']) + [f_.get('r', 1.2)]
            if f_.get('pts'): cfg['paint'] = dict(b=f_.get('b', 0.2), pts=f_['pts'])          # a painted area of that tour
        if sp_: assert len(sp_) == 4 and all(isinstance(v, (int, float)) for v in sp_), 'spot: [x, y, z, r] in metres'; env['PATCH_SPOT'] = ','.join(f'{float(v):.4f}' for v in sp_); info['spot'] = True
        pa_ = cfg.get('paint')                                                                # painted dabs (13 Dec): "b;x,y,z;x,y,z..." room metres
        if pa_ and pa_.get('pts'):
            assert sp_, 'paint needs the spot too (its centre and size)'
            env['PATCH_PAINT'] = f"{float(pa_.get('b', 0.2)):.3f};" + ';'.join(','.join(f'{float(v):.3f}' for v in q) for q in pa_['pts'][:600]); info['paint'] = len(pa_['pts'][:600])
    elif src.startswith('kaggle:'):
        ds_ = src[7:] if '/' in src[7:] else f'{KU}/{src[7:]}'                                  # no owner named: the token's own account
        rc, st = kg('datasets', 'status', ds_, check=False)                                     # (e.g. an inbox job's video, namma-in-<job>)
        if rc or 'ready' not in st.lower(): sys.exit(f'dataset {ds_.split("/")[-1]} is not on this Kaggle account (status: {st[-120:]}): nothing started')
        datasets, env['SOURCE'] = [ds_], f'kaggle:{ds_.split("/")[-1]}'
    else: sys.exit(f'unknown source {src}')

    # The camera solve's NetVLAD weights (530 MB, MIT) come from one university server; on 10 Dec it answered 429 and a run
    # stopped. A private copy on this Kaggle account is attached to every job (final/sfm_hloc.py looks there first); if the
    # copy cannot be made now, the job still tries the download itself, then another model.
    WDS = f'{KU}/namma-weights'
    try:
        rc, st = kg('datasets', 'status', WDS, check=False)
        if rc or 'ready' not in st.lower():
            os.makedirs('wts', exist_ok=True); wf = 'wts/VGG16-NetVLAD-Pitts30K.mat'
            for k in range(4):
                if subprocess.run(f'curl -fsSL --retry 3 --retry-delay 20 -o {wf} https://cvg-data.inf.ethz.ch/hloc/netvlad/Pitts30K_struct.mat', shell=True).returncode == 0: break
                time.sleep(40 * (k + 1))
            assert os.path.exists(wf) and os.path.getsize(wf) > 1e8, 'the weights could not be downloaded here either'
            json.dump(dict(title='namma-weights', id=WDS, licenses=[dict(name='other')]), open('wts/dataset-metadata.json', 'w'))
            say(kg('datasets', 'create', '-p', 'wts', '-q')[1][-200:]); kaggle_io.wait_ready(WDS, say)
        datasets = list(datasets) + [WDS]; say('camera-solve weights: the copy on Kaggle is attached')
    except Exception as e: say('camera-solve weights: no copy on Kaggle (the job downloads them itself):', str(e)[:160])

    if BACKEND == 'rent':                      # a rented GridShare machine (v3/rent_gpu.py): rent, run, collect into OUT, stop
        import rent_gpu
        t_push = time.time(); stage('training')
        s = rent_gpu.run(cfg, env, src, MRUN, kg, say, OUT, weights=WDS if WDS in datasets else None)
        if s == 'carry':                               # the job on the machine is still working at this GitHub job's limit: the workflow's next job takes over
            if os.environ.get('GITHUB_OUTPUT'): open(os.environ['GITHUB_OUTPUT'], 'a').write(f"carry={rent_gpu.LAST.get('carry')}\n")
            say('handed on: the next job collects the results'); sys.exit(0)
        if s == 'yielded': say('nothing to do here: the step runs on the other machine'); sys.exit(0)
        if rent_gpu.LAST.get('retry') and os.environ.get('GITHUB_OUTPUT'):          # no machine was rented (none free, wallet low): the workflow starts this job again later
            open(os.environ['GITHUB_OUTPUT'], 'a').write(f"retry={rent_gpu.LAST['retry']}\nfallback={cfg.get('fallback') or ''}\nfallback_after={int(cfg.get('fallback_after') or 99)}\n")
        os.environ['BUILD_WHERE'] = 'A rented GPU machine (GridShare), started from GitHub Actions; hosted free on Hugging Face'
        os.environ['BUILD_COST_INR'] = str(float(cfg.get('cost_before_inr') or 0) + float(rent_gpu.LAST.get('cost_inr') or 0))   # earlier sessions of this model + this one
    if BACKEND == 'modal':                     # the rented card: stage the same inputs, run, wait (the log streams here)
        import big_gpu
        t_push = time.time(); stage('training')
        s = big_gpu.run(cfg, env, datasets, f'{KU}/{src[6:]}' if src.startswith('reuse:') else '', MRUN, kg, say)
    if BACKEND == 'kaggle' and cfg.get('only_if_idle'):   # never beside another of the owner's Kaggle jobs (one GPU session at a time)
        b = kaggle_io.busy(KU, say)
        if b: sys.exit(f'another Kaggle job is running or queued ({b}): nothing started. Push again when it has finished.')
    if BACKEND == 'kaggle':
        # the Kaggle job = v3/run.py with these settings in front, plus the input dataset
        os.makedirs('kern', exist_ok=True)
        meta = json.load(open(f'{V}/kernel-metadata.json')); meta.update(id=KID, title=KID.split('/')[1], dataset_sources=datasets)
        meta['kernel_sources'] = [k for k in meta.get('kernel_sources', []) if k.startswith(KU + '/')]   # another account's build cache: not usable
        if src.startswith(('reuse:', 'patch:')):
            assert f'{FROM}/{src[6:]}' != KID, 'reuse/patch: the job must not overwrite the run it starts from (use another kernel name)'
            meta['kernel_sources'].append(f'{FROM}/{src[6:]}')
        # 14 Dec: the repo is private now, so the job can no longer `git clone` it. The code it needs (colab/real_scenes/final,
        # v3, scripts: ~3 MB) goes with each run as a private Kaggle dataset <account>/namma-code; run.py unpacks it.
        try:
            os.makedirs('codepack', exist_ok=True)
            subprocess.run('git archive --format=tar HEAD colab/real_scenes/final colab/real_scenes/v3 scripts | gzip -9 > codepack/code.pack', shell=True, check=True)
            kaggle_io.push_dataset('codepack', f'{KU}/namma-code', 'namma-code', f'code {os.environ.get("GITHUB_SHA", "")[:8]}', say)
            meta['dataset_sources'] = list(meta.get('dataset_sources') or []) + [f'{KU}/namma-code']
        except Exception as e: say('code pack failed (the job will try git clone):', type(e).__name__, str(e)[:160])
        fetch = None
        if not cfg.get('attach'):                 # 12 Dec: attached inputs keep a GPU job queued for hours; the job fetches them
            fetch = kaggle_io.links(meta.get('dataset_sources') or [], meta.get('kernel_sources') or [], say, TOKENS)   # itself instead
            fetch = list(fetch or []) + EXTRA_FETCH
            meta['dataset_sources'], meta['kernel_sources'] = [], []
        json.dump(meta, open('kern/kernel-metadata.json', 'w'))
        code = open(f'{V}/run.py').read(); first = 'import glob, json, os, shutil, subprocess, sys, time\n'; assert first in code
        code = code.replace(first, first + f'os.environ.update({json.dumps(env)})  # set by gh_run.py\n'
                            + (f'NAMMA_FETCH = {json.dumps(json.dumps(fetch))}  # input links (private job; never printed; too long for an environment variable)\n' if fetch else ''), 1)
        open('kern/run.py', 'w').write(code); say('job settings', env, 'inputs', datasets)
        say(kg('kernels', 'push', '-p', 'kern')[1][-400:]); t_push = time.time(); stage('training')

if cfg.get('collect') and os.environ.get('COLLECT_KERNEL'):   # the job may have been pushed again as <kernel>-r2 / -r3 (below)
    KID = os.environ['COLLECT_KERNEL']; say('collect:', KID.split('/')[1])
seen, last, ran, tries = False, '', False, 1
if BACKEND == 'kaggle': s = ''                          # Kaggle: the status is polled below; Modal: big_gpu.run has already waited
REQUEUE = float(cfg.get('requeue_min', 15))            # 13 Dec: run 11's push sat "queued" 2 h on one account and 1 h 20 min on the
while BACKEND == 'kaggle' and time.time() - T0 < 345 * 60:   # other while fresh 1-minute GPU jobs started at once on both; a new push
    time.sleep(60); rc, s = kg('kernels', 'status', KID, check=False); s = s.lower()          # of the same job then ran within minutes
    if rc: say('status check failed:', s[-150:]); continue
    if s != last: say('status:', s[-100:]); last = s
    if 'running' in s: ran = True
    if ('queued' in s and not ran and not cfg.get('collect') and t_push and tries < 3 and REQUEUE > 0
            and time.time() - t_push > REQUEUE * 60):  # still queued: remove that push (never ran, no output) and push it again
        say(f'queued for {(time.time() - t_push) / 60:.0f} min: removing that push and pushing the job again'); kg('kernels', 'delete', KID, '-y', check=False)
        tries += 1; KID = f"{KU}/{cfg.get('kernel', 'namma-v3')}-r{tries}"; m_ = json.load(open('kern/kernel-metadata.json'))
        m_.update(id=KID, title=KID.split('/')[1]); json.dump(m_, open('kern/kernel-metadata.json', 'w'))
        say(kg('kernels', 'push', '-p', 'kern')[1][-200:]); t_push = time.time(); last = ''; continue
    if 'running' in s or 'queued' in s: seen = True
    if 'error' in s or 'cancel' in s: break
    if 'complete' in s and (seen or time.time() - t_push > 900): break                    # (the previous version also reads 'complete')
ok = (s == 'complete') if BACKEND == 'rent' else 'complete' in s      # a rented run answers with exactly 'complete'; its error texts are free words
LATE = 240                                              # minutes; only in workflows with a follow-up job (they set COLLECT). Run 4 (10 Dec) came back after 308 min (115 of them in Kaggle's
if ok and BACKEND == 'kaggle' and os.environ.get('COLLECT') == '' and os.environ.get('GITHUB_OUTPUT') and time.time() - T0 > LATE * 60:   # queue) and its tour build was cut
    say(f'finished on Kaggle after {(time.time() - T0) / 60:.0f} min: results and tour are left to the next job, which has a full 6 hours')
    open(os.environ['GITHUB_OUTPUT'], 'a').write(f'still_running=true\nkernel={KID}\n'); sys.exit(0)
if BACKEND == 'kaggle' and ('running' in s or 'queued' in s):   # longer than one GitHub job (6 h): the workflow's next job collects it (Kaggle's status words only: 16 Dec, a rented run's error text held the word 'running')
    say('still running on Kaggle after', round((time.time() - T0) / 60), 'min: the next job collects it'); stage('training', note='still training')
    if os.environ.get('GITHUB_OUTPUT'): open(os.environ['GITHUB_OUTPUT'], 'a').write(f'still_running=true\nkernel={KID}\n')
    sys.exit(0)

os.makedirs(OUT, exist_ok=True)
if BACKEND == 'modal':
    import big_gpu
    if not big_gpu.fetch(MRUN, OUT, say) and ok: ok, s = False, 'the Modal job was cut off before its end (no done.json)'
elif BACKEND == 'rent': pass                           # rent_gpu.run has already put the outputs in OUT
else: kg('kernels', 'output', KID, '-p', OUT, '-o', '--page-size', '200', check=False)
json.dump(info, open(f'{OUT}/github_run.json', 'w'))
if BACKEND == 'kaggle' and cfg.get('env', {}).get('PREP_STOP') == '1' and cfg.get('prep_name') and os.path.exists(f'{OUT}/prep.json'):
    try:                                                # frames + cameras of a Kaggle prep, stored for the training runs ("prep": name)
        import rent_gpu
        from huggingface_hub import HfApi
        _h = HfApi(token=os.environ['HF_TOKEN']); rent_gpu.store_prep(OUT, str(cfg['prep_name']), _h, f"{_h.whoami()['name']}/namma-v3-out", say)
    except Exception as e: say('PREP NOT STORED:', type(e).__name__, str(e)[:300]); ok = False; s = 'complete, but the prep could not be stored'

for f in ['sfm_report.json', 'precheck.json', 'prep.json', 'fit.json', 'v3_summary.json', 'preview/metrics.json', 'full/metrics.json', 'budget.json', 'dense_report.json',
          'speed_bench.json', 'speed_report.json', 'warm_report.json']:
    if os.path.exists(f'{OUT}/{f}'): print(f'==== {f}\n' + open(f'{OUT}/{f}').read(), flush=True)
for lg in glob.glob(f'{OUT}/*.log'): print(f'==== {os.path.basename(lg)} (last 120 lines)\n' + ''.join(open(lg, errors='ignore').readlines()[-120:]), flush=True)
say('files:', sorted(os.path.relpath(f, OUT) for f in glob.glob(f'{OUT}/**/*', recursive=True) if os.path.isfile(f)))

def tour_step():
    """Tour like splattour.com (final/make_tour.py): cameras need gsplat's examples + CPU torch, the converter needs Node.
    Frames come from the run's images/ (saved since run 4) or are rebuilt from the scene's Kaggle dataset like the job did."""
    if not os.path.exists(f'{OUT}/full/model.ply') or not os.path.isdir(f'{OUT}/sparse'): say('tour: no model or cameras'); return
    T = os.path.abspath('tourwork'); FIN = os.path.join(os.path.dirname(V), 'final'); env_ = cfg.get('env', {})
    run = lambda c: subprocess.run(c, shell=True, check=True, executable='/bin/bash')
    run(f'git clone -q --depth 1 -b v1.5.3 https://github.com/nerfstudio-project/gsplat {T}/gsplat && touch {T}/gsplat/examples/datasets/__init__.py')
    run('pip install -q torch --index-url https://download.pytorch.org/whl/cpu && pip install -q opencv-python-headless imageio tqdm plyfile scipy trimesh fast-simplification '
        'typing_extensions "git+https://github.com/rmbrualla/pycolmap@cc7ea4b7301720ac29287dbe450952511b32125e" && sed -i '
        '"s/np.uint64(-1)/np.uint64(np.iinfo(np.uint64).max)/" $(python -c "import importlib.util as u; print(u.find_spec(\'pycolmap\').submodule_search_locations[0])")/scene_manager.py')
    run(f'cd {T} && npm init -y >/dev/null && npm i -s --no-audit --no-fund playcanvas@2.23.2 @playcanvas/supersplat-viewer@1.42.0 @playcanvas/splat-transform@3.10.1 | tail -1')
    data = f'{T}/data'; os.makedirs(data, exist_ok=True); shutil.copytree(f'{OUT}/sparse', f'{data}/sparse', dirs_exist_ok=True)
    if os.path.isdir(f'{OUT}/images'): os.symlink(f'{OUT}/images', f'{data}/images')
    else:                                                                                  # same frames as the job made (frames.py)
        if src.startswith('dl3dv:') and src[6:] != 'auto':                                   # straight from HF (same frames, same order)
            import dl3dv; dl3dv.fetch(src[6:], f'{T}/ds', os.environ['HF_TOKEN'], cfg.get('dl3dv_res', 'images_4'))
        else:
            rc, o = kg('datasets', 'download', src[7:], '-p', f'{T}/ds', '--unzip', check=False)
            if rc: raise RuntimeError(f'dataset download failed: {o[-300:]}')
            for z in glob.glob(f'{T}/ds/**/*.zip', recursive=True): shutil.unpack_archive(z, f'{T}/ds/unz')
        cnt = {}
        for f in glob.glob(f'{T}/ds/**/*', recursive=True):
            if f.lower().endswith(('.jpg', '.jpeg', '.png')): cnt[os.path.dirname(f)] = cnt.get(os.path.dirname(f), 0) + 1
        sys.path.insert(0, FIN); import frames
        frames.from_images(max(cnt, key=cnt.get), f'{data}/images', int(env_.get('NFRAMES', 300)), int(env_.get('LONG', 1280)))
    run(f'python {FIN}/make_tour.py plan {T}/gsplat/examples {data} {OUT} {OUT}/tour')
    # clean-up without training (final/solidify.py): drop splats no training view shows (run 4: 27 %, run 6: 59 %, both 0.00 dB)
    try:
        if src.startswith('patch:'): raise RuntimeError('patch run: no clean-up (it knows only the old cameras and would drop the fixed spot)')
        left = 345 - (time.time() - T0) / 60 - 45                                             # minutes for the view pass: what is left of the job, less the build and publish
        os.environ['SOLID_MAX_MIN'] = str(max(1, round(min(left, 150))))
        run(f'cd {T}/gsplat/examples && SOLID_ONLY_CLEAN=1 PYTHONPATH={T}/gsplat/examples:{FIN}:$PYTHONPATH python {FIN}/solidify.py {data} {OUT}/full/model.ply {OUT}/solid 480 3')
        os.environ['TOUR_MODEL'] = 'solid/clean.ply'
    except Exception as e: say('clean-up failed, the tour uses the trained model as is:', str(e)[:200])
    run(f'python {FIN}/make_tour.py build {OUT} {OUT}/tour {T}/node_modules/@playcanvas/supersplat-viewer/public {T}/node_modules/.bin/splat-transform')
    json.dump(dict(kernel=KID), open(f'{OUT}/tour/run.json', 'w'))                       # which Kaggle job this tour is from: a spot fix sent
    fx = cfg.get('fix_of')                                                                    # from the tour starts from it (fix_inbox.py)
    if fx:                                             # a fixed copy keeps the places of the tour it fixes (same rooms, same coordinates)
        import urllib.request
        for f in ('pois.json', 'pois_ai.json'):
            try:
                b_ = urllib.request.urlopen(f"https://huggingface.co/spaces/{fx['space']}/resolve/main/{fx['folder']}/{f}", timeout=30).read()
                d_ = json.loads(b_)
                if f == 'pois.json' and isinstance(d_, dict) and isinstance(d_.get('fixes'), list) and cfg.get('spot'):   # the spot just fixed
                    d_['fixes'] = [x for x in d_['fixes'] if max(abs(float(a_) - float(b2)) for a_, b2 in zip(x.get('pos', [9e9] * 3), cfg['spot'][:3])) > 1e-3]
                open(f'{OUT}/tour/{f}', 'w').write(json.dumps(d_, indent=1)); say('kept from the tour it fixes:', f)
            except Exception as e: say('not in the tour it fixes:', f, type(e).__name__)
    if not fx and os.environ.get('GEMINI_API_KEY') and cfg.get('places', 'gemini') == 'gemini':   # places named by Gemini, placed on the mesh
        try: run(f'python {FIN}/gemini_places.py {OUT} {OUT}/tour {int(cfg.get("places_frames", 40))}')   # (final/gemini_places.py)
        except Exception as e: say('Gemini places failed; the tour is published without them:', str(e)[:200])
    say('tour built:', json.load(open(f'{OUT}/tour/tour.json')))

stage('publishing')
tok = os.environ.get('HF_TOKEN'); api = repo = None
skip = lambda: [f'{n}/model.ply' for n in os.listdir(OUT) if n not in ('full', 'prior', 'damaged')] + ['images/*', 'sfm_work/*', 'tour/*']
if tok:                                       # the trained model goes to HF FIRST: a slow or failed tour build can never lose it
    try:
        from huggingface_hub import HfApi
        api = HfApi(token=tok); repo = f"{api.whoami()['name']}/namma-v3-out"; api.create_repo(repo, repo_type='dataset', private=True, exist_ok=True)
        lfs_types(api, repo); api.upload_folder(folder_path=OUT, path_in_repo=RUN, repo_id=repo, repo_type='dataset', ignore_patterns=skip())
        say(f'results (before the tour): https://huggingface.co/datasets/{repo}/tree/main/{RUN}')
    except Exception as e: say('HF upload failed:', str(e)[:300])
try:
    if cfg.get('own_tour') is False: say('tour: built by the venue-tour workflow from the stored model')
    else: tour_step()
except Exception as e: say('tour failed:', str(e)[:400])
if tok:
    try:
        from huggingface_hub import HfApi
        import tour_publish
        api = api or HfApi(token=tok); repo = repo or f"{api.whoami()['name']}/namma-v3-out"
        api.upload_folder(folder_path=OUT, path_in_repo=RUN, repo_id=repo, repo_type='dataset', ignore_patterns=[x for x in skip() if x != 'tour/*'])
        say(f'results: https://huggingface.co/datasets/{repo}/tree/main/{RUN}')
        if os.path.exists(f'{OUT}/tour/tour.json'):                          # any built tour (scene.sog or scene.compressed.ply)
            try:                                                             # "This twin" in the page: stage minutes, size, score (10 Dec)
                sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'final')); import make_tour as _mt
                _j = lambda f: json.load(open(f)) if os.path.exists(f) else None
                say('build log:', {k: v for k, v in _mt.write_build_log(f'{OUT}/tour', _j(f'{OUT}/budget.json'), _j(f'{OUT}/full/metrics.json')).items() if k != 'stages'})
            except Exception as e: say('build log skipped:', type(e).__name__, str(e)[:120])
            try:
                tour_publish.publish(api, repo.split('/')[0], repo, RUN, f'{OUT}/tour', say)
                if os.environ.get('INBOX_JOB'):                                               # the link, privately, for the app
                    stage('done', run=RUN, link=open('tour_url.txt').read().strip())
            except Exception as e: say('tour publish failed:', str(e)[:300])
        if os.environ.get('GITHUB_STEP_SUMMARY'):
            open(os.environ['GITHUB_STEP_SUMMARY'], 'a').write(f'Results: https://huggingface.co/datasets/{repo}/tree/main/{RUN}\n')
    except Exception as e: say('HF upload failed:', str(e)[:300])
if cfg.get('env', {}).get('PERFGS'):                                                 # PERF-GS test (12 Dec): a report, no tour
    _pf = f'{OUT}/perfgs/report.json'
    if os.path.exists(_pf):
        _r = json.load(open(_pf)); _v = _r.get('vulkan') or {}
        say('PERF-GS report:', json.dumps({k: v for k, v in _r.items() if k not in ('vulkan', 'runs', 'install')}))
        say('PERF-GS vulkan:', json.dumps({k: v for k, v in _v.items() if k != 'vulkaninfo'}), '\n', (_v.get('vulkaninfo') or '')[-1500:])
        for _k, _x in (_r.get('runs') or {}).items(): say('PERF-GS run', _k, json.dumps({a_: b_ for a_, b_ in _x.items() if a_ != 'log_tail'}), '\n', _x.get('log_tail', '')[-1200:])
    if ok and not os.path.exists(_pf): ok, s = False, 'complete, but no perfgs/report.json'
    sys.exit(0 if ok else f'the GPU job ended with: {s[-200:]}')
if cfg.get('env', {}).get('PREP_STOP') == '1':                                       # frames + cameras only (15 Dec): no model expected
    if ok and not os.path.exists(f'{OUT}/prep.json'): ok, s = False, 'complete, but no prep.json'
elif cfg.get('env', {}).get('PREP_ONLY') == '1':                                     # whole-house pre-check: no model expected
    if ok and not os.path.exists(f'{OUT}/precheck.json'): ok, s = False, 'complete, but no precheck.json'
elif cfg.get('env', {}).get('SPEED') == '1':                                         # speed check: a report, no deliverable model
    if ok and not os.path.exists(f'{OUT}/speed_report.json'): ok, s = False, 'complete, but no speed_report.json'
elif ok and not os.path.exists(f'{OUT}/full/metrics.json'): ok, s = False, 'complete, but no full model (metrics.json missing)'
if not ok: stage('failed', reason=f'the GPU job ended with: {s[-200:]}')
elif os.environ.get('INBOX_JOB') and not os.path.exists('tour_url.txt'): stage('failed', reason='no tour was published (see the GitHub log)')
QUICK = bool(getattr(sys.modules.get('rent_gpu'), 'LAST', {}).get('quick_fail'))       # died in set-up: the next step would die the same way
if (ok or (cfg.get('then_always') and not QUICK)) and BACKEND == 'rent' and cfg.get('then') and os.environ.get('GITHUB_OUTPUT'):   # this step is done and stored (or the next does not depend on it): the workflow starts the next ones itself
    open(os.environ['GITHUB_OUTPUT'], 'a').write('then=' + ','.join(str(x) for x in cfg['then']) + '\n')
sys.exit(0 if ok else f'the GPU job ended with: {s[-200:]}')
