# Kaggle job anasrazy/namma-v3 (2x T4; 1.3 h for a 2-min room, ~5 h for a house, never past Kaggle's 12 h: final/budget.py):
# video in -> photoreal 3D model out, built only from the standard tools that
# Polycam / Postshot / nerfstudio users get good rooms with. Our own trainer and repair layers are out of the default path.
#   1 frames   video: frames follow the camera's motion (more in turns, fewer in pauses), the sharpest of each stretch
#              (frames.from_video_smart; FRAME_PICK=time = the old equal time windows); frame folder (DL3DV): evenly spaced
#   2 cameras  hloc ALIKED + LightGlue -> COLMAP model (one shared SIMPLE_RADIAL camera) + sfm_report.json, with a time
#              limit: out of time -> fewer frames; broken apart -> more frames where it broke, once
#   3 splats   gsplat's own examples/simple_trainer.py: MCMC densification, bilateral grid (phone auto-exposure), SfM depth loss,
#              held-out eval on every 8th frame. GPU 1 trains a 7k-step preview while GPU 0 trains the full 30k-step model
#   time       every stage has a share of the session (final/budget.py -> budget.json): the splat recipe is the best one that
#              fits (run 4's, else fewer steps / pixels / frames, never nothing), the trainer stops itself at its deadline
#              and keeps what it has (final/budget_patch.py), a snapshot of the model goes to HF at every checkpoint
#   4 QA       per model: qa_sheet.jpg (held-out real | model, 50 cm off the walk, outside, top-down), metrics.json (pass/fail),
#              levelled model.splat (SuperSplat), model.ply (full colour detail), walkthrough.mp4 (trainer's fly-through: colour | depth)
# SOURCE  dl3dv:auto | dl3dv:<scene hash>   handheld scene from HF DL3DV/DL3DV-Benchmark (Kaggle secret HF_TOKEN; "Agree" on HF once)
#         kaggle:<dataset name>             video or frames (or a .zip of them) in that attached Kaggle dataset
#         kaggle                            first .mp4/.mov under /kaggle/input (attach the video as a Kaggle dataset)
#         <path>                            a video file or a folder of frames
# Usually started from GitHub (.github/workflows/namma-v3.yml -> gh_run.py), which fetches DL3DV itself and attaches it as a dataset.
# With a write HF_TOKEN each result is also uploaded as soon as it exists to the private HF dataset <user>/namma-v3-out, so the
# preview can be checked while the full model still trains.
import glob, json, os, shutil, subprocess, sys, time
T0 = time.time(); W = '/kaggle/temp/v3'; O = '/kaggle/working'; os.makedirs(W, exist_ok=True)
SOURCE = os.environ.get('SOURCE', 'dl3dv:auto')
NF = os.environ.get('NFRAMES', '300'); NFRAMES, LONG = (int(NF) if NF.isdigit() else 300), int(os.environ.get('LONG', 1280))   # what a T4 trains in ~1 h
PREP_ONLY = os.environ.get('PREP_ONLY') == '1'                                            # whole-house pre-check: frames, cameras, gate; no training
FULL, PREVIEW = int(os.environ.get('STEPS', 30000)), int(os.environ.get('PREVIEW', 7000))
CAP_FULL, CAP_PREVIEW = 1_500_000, 1_000_000                                               # MCMC splat budget
# models to train, [name, steps, splat cap(, '2dgs')]; the first two run at once on the two T4s, the rest after. 'full' is the
# photoreal deliverable; a '2dgs' model (flat surfels, normal + distortion losses) is the geometry source for the mesh.
VARIANTS = json.loads(os.environ.get('VARIANTS', json.dumps([['preview', PREVIEW, CAP_PREVIEW], ['full', FULL, CAP_FULL]])))
RUN = time.strftime('%Y%m%d-%H%M')
D = f'{W}/data'                                                                            # COLMAP layout: images/ + sparse/0
DFULL = f'{W}/data_full'                                                                  # FULL_RES=1: the same frames at the video's size (crop training)

def sh(c, check=False):
    print(f'\n[{time.time()-T0:5.0f}s] $ {c[:160]}', flush=True); r = subprocess.call(c, shell=True, executable='/bin/bash')
    if check and r: raise RuntimeError(f'failed: {c[:80]}')
    return r

def say(*a): print(f'[{time.time()-T0:5.0f}s]', *a, flush=True)

# no GPU = hours of CPU work that can never finish (30 Oct: a new account's run got no accelerator and ran 6 h on CPU): stop now
_g = subprocess.run('nvidia-smi --query-gpu=name,memory.total --format=csv,noheader', shell=True, capture_output=True, text=True)
say('GPUs:', _g.stdout.strip().replace('\n', ' | ') or 'none')
if _g.returncode or not _g.stdout.strip():
    raise SystemExit('NO GPU in this Kaggle session (account not phone-verified, or no GPU quota left): stopping before any work')
# inputs: attached by Kaggle under /kaggle/input, or (12 Dec, the default) fetched here from the links gh_run.py put in
# NAMMA_FETCH (a line in front of this script), because jobs with attachments sat queued for hours. /kaggle/input is read-only, so fetched inputs go to
# /kaggle/temp/input with the same layout (<dataset or job name>/...); every reader uses NAMMA_INPUT.
if globals().get('NAMMA_FETCH'):
    from concurrent.futures import ThreadPoolExecutor
    INP = '/kaggle/temp/input'; os.environ['NAMMA_INPUT'] = INP; _t = time.time(); _n = 0
    def _get(url, dst):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        r = subprocess.run(['curl', '-fsSL', '--retry', '5', '--retry-delay', '10', '-o', dst, url])
        if r.returncode: raise RuntimeError(f'input download failed ({r.returncode}): {dst[len(INP):]}')
    for _x in json.loads(NAMMA_FETCH):
        _d = f"{INP}/{_x['dir']}"
        if 'zip' in _x:
            _get(_x['zip'], f'{_d}.zip'); shutil.unpack_archive(f'{_d}.zip', _d); os.remove(f'{_d}.zip'); _n += 1
        elif 'cat' in _x:                        # 15 Dec: a big video kept as pieces (the venue's 4K videos): piece after piece onto one file
            import hashlib
            for _f in _x['cat']:
                _dst = f"{_d}/{_f['name']}"; os.makedirs(os.path.dirname(_dst), exist_ok=True); _h = hashlib.sha256()
                if len(_f['urls']) == 1 and not _f.get('sha256'):                # one whole file (the venue's 15 GB videos): straight to
                    _pre = f"/root/w/pre/{_f['name']}"                             # (kagglebox.sh may be fetching it since the machine started)
                    while os.path.exists(_pre + '.part') and time.time() - os.path.getmtime(_pre + '.part') < 60: time.sleep(2)
                    if os.path.exists(_pre): shutil.move(_pre, _dst); say('video fetched during the set-up')
                    else: _get(_f['urls'][0], _dst)                                    # its place, no second copy on the disk
                    assert os.path.getsize(_dst) == (_f.get('size') or os.path.getsize(_dst)), f"{_f['name']}: not the size the source gave"
                    _n += 1; continue
                with open(_dst, 'wb') as _o:
                    for _k, _u in enumerate(_f['urls']):
                        _get(_u, f'{_dst}.piece')
                        with open(f'{_dst}.piece', 'rb') as _p:
                            for _b in iter(lambda: _p.read(8 << 20), b''): _o.write(_b); _h.update(_b)
                        os.remove(f'{_dst}.piece')
                assert os.path.getsize(_dst) == (_f.get('size') or os.path.getsize(_dst)), f"{_f['name']}: the pieces do not add up to the video's size"
                assert not _f.get('sha256') or _h.hexdigest() == _f['sha256'], f"{_f['name']}: the joined video differs from the one uploaded"
                _n += 1
        elif 'files' in _x:                      # single files by link: [[name, link], ...] (16 Dec: the rough poses; until now such an entry was skipped)
            for _nm, _u in _x['files']: _get(_u, f'{_d}/{_nm}'); _n += 1
        elif 'tar' in _x:                        # an earlier prep run's frames + cameras (v3/rent_gpu.py): ONE tar stream in parts, in this order
            os.makedirs(_d, exist_ok=True)
            with ThreadPoolExecutor(8) as _p: list(_p.map(lambda ku: _get(ku[1], f'{_d}.part{ku[0]:04d}'), list(enumerate(_x['tar']))))
            _parts = ' '.join(f'{_d}.part{_k:04d}' for _k in range(len(_x['tar'])))
            subprocess.run(f'cat {_parts} | tar xf - -C {_d} && rm -f {_parts}', shell=True, check=True, executable='/bin/bash'); _n += len(_x['tar'])
    say(f'inputs fetched: {_n} files, {sum(os.path.getsize(os.path.join(a, f)) for a, _, fs in os.walk(INP) for f in fs) / 1e9:.2f} GB in {time.time() - _t:.0f} s')
INP = os.environ.get('NAMMA_INPUT', '/kaggle/input')
REF = os.environ.get('NAMMA_REF', 'claude/wonderful-cori-i3fn41')                           # a test run can take the code of another branch
_pack = next(iter(glob.glob(f'{INP}/namma-code/**/code.pack', recursive=True)), None)    # 14 Dec: the repo is private; gh_run.py
if _pack:                                                                                   # sends the code as a Kaggle dataset
    import tarfile; os.makedirs(f'{W}/repo', exist_ok=True)
    with tarfile.open(_pack, 'r:*') as _t: _t.extractall(f'{W}/repo')
    say('code from the code pack:', _pack[len(INP):])
else: sh(f'git clone -q --depth 1 -b {REF} https://github.com/RazyAnas/NAMMA {W}/repo', check=True)
F = f'{W}/repo/colab/real_scenes/final'; sys.path.insert(0, F)
import budget
CLK = budget.Clock(T0, path=f'{O}/budget.json'); say(f'session budget: done by {CLK.deadline_h:.2f} h (Kaggle stops at {budget.HARD_H:.0f} h)')
MESH = os.environ.get('NO_MESH') != '1'
sh(f'ls {INP} {INP}/* | head -30')
EX = f'{W}/gsplat/examples'

# training dependencies install in the background while the cameras are solved (system Python; the SfM venv is separate because
# simple_trainer needs a pycolmap fork that clashes with the official pycolmap hloc uses)
ARCH = os.environ.get('CUDA_ARCH') or '7.5'     # the CUDA kernels compiled here are built for this GPU: 7.5 = Kaggle's T4; a rented
                                                # card sets its own (v3/modal_app.py: 8.0 for an A100, 8.9 for an L40S, 9.0 for an H100)
PKGS = 'ninja gsplat==1.5.3 viser tyro "torchmetrics[image]" tensorboard tensorly scikit-learn "imageio[ffmpeg]" pyyaml matplotlib splines plyfile scikit-image trimesh'
# the two pinned GitHub packages, each on its own and tried three times, by git and then as a plain archive (16 Dec: on the venue's
# machine one pip line for both failed once, simple_trainer then had no pycolmap, PyPI's unrelated one was installed in its place, the
# step died in 3 minutes and the chain went on and destroyed the machine). The fork predates numpy 2: np.uint64(-1) overflows there
# (the file is located without importing it, since the import itself is what overflows).
# Second fault, same morning: Ubuntu 22.04's own pip (22.0.2) prepares the fork's metadata and then installs nothing, with exit 0;
# pip is brought up to date first, and called as `python -m pip` so it is this interpreter's.
FORKS = ('python -m pip install -q -U pip setuptools wheel 2>&1 | tail -1; fork(){ for i in 1 2 3; do python -m pip install -q --no-deps "git+https://github.com/$1@$2" && return 0; '
         'python -m pip install -q --no-deps "https://github.com/$1/archive/$2.zip" && return 0; sleep 20; done; echo "COULD NOT INSTALL $1"; return 1; }; '
         'fork nerfstudio-project/nerfview 4538024fe0d15fd1a0e4d760f3695fc44ca72787; '
         'fork rmbrualla/pycolmap cc7ea4b7301720ac29287dbe450952511b32125e; '
         'sed -i "s/np.uint64(-1)/np.uint64(np.iinfo(np.uint64).max)/" $(python -c "import importlib.util as u; print(u.find_spec(\'pycolmap\').submodule_search_locations[0])")/scene_manager.py; ')
FORK_OK = ('python -c "import importlib.util as u, os, sys; s = u.find_spec(\'pycolmap\'); '
           'sys.exit(0 if s and s.submodule_search_locations and os.path.exists(s.submodule_search_locations[0] + \'/scene_manager.py\') else 1)"')
deps = (f'git clone -q --depth 1 -b v1.5.3 https://github.com/nerfstudio-project/gsplat {W}/gsplat; '
        # a regular package, else Kaggle's preinstalled Hugging Face `datasets` hides examples/datasets (run 1 died on this)
        f'touch {W}/gsplat/examples/datasets/__init__.py; '
        f'echo "torch==$(python -c "import torch; print(torch.__version__)")" > {W}/pin.txt; '
        f'pip install -q -c {W}/pin.txt {PKGS} || pip install -q {PKGS}; '
        + FORKS +
        f'TORCH_CUDA_ARCH_LIST={ARCH} pip install -q --no-build-isolation "git+https://github.com/rahul-goel/fused-ssim@328dc9836f513d00c4b5bc38fe30478b4435cbb5" '
        '|| echo "fused-ssim did not build"')
if os.environ.get('FAST_DEPS') == '1':      # fast recipe (26 Nov): the fused colour grid (MIT; the plain grid's maths in one CUDA kernel)
    deps += (f'; TORCH_CUDA_ARCH_LIST={ARCH} pip install -q --no-build-isolation '
             '"git+https://github.com/harry7557558/fused-bilagrid@3bd774b644c3194225a5a0ddf46157092511ba3d" || echo "fused-bilagrid did not build"')
if os.environ.get('FAST') == '1' and not glob.glob(f'{INP}/**/gsplat_ext.tgz', recursive=True):
    # no stored build of gsplat's CUDA code (speed run 1: 322 s of compiling AFTER the camera solve): compile it here, behind the
    # installs, while the frames are read and the cameras solved. The same call further down then takes seconds.
    deps += f'; python {F}/gsplat_warm.py'
PREP_STOP = os.environ.get('PREP_STOP') == '1'   # 15 Dec: frames + cameras only (and the full-size frames), then stop: training runs elsewhere
if PREP_STOP: deps = 'true'
dep_proc = subprocess.Popen(deps, shell=True, executable='/bin/bash', stdout=open(f'{W}/deps.log', 'w'), stderr=subprocess.STDOUT)
# FAST=1 (preset 'fast', plan of 26 Nov): a room in minutes. At most FAST_FRAMES frames for a 5-minute walk, one short
# training with the fast recipe (final/fast_patch.py), a mesh from 100 cameras, mesh and object layer side by side.
FAST = os.environ.get('FAST') == '1'
if FAST: os.environ.setdefault('MESH_CAMS', '100'); os.environ.setdefault('MESH_VOXELS', '384')
SFM_TORCH = os.environ.get('SFM_TORCH') or 'torch==2.1.2 torchvision==0.16.2 --index-url https://download.pytorch.org/whl/cu118'   # an RTX 50 card needs cu128 builds
E = f'{W}/sfmenv/bin/python'; P = f'--python {E}'                                           # the camera solve's own Python (hloc)
SFM_SETUP = (f'pip -q install uv 2>&1 | tail -1; unset UV_SYSTEM_PYTHON UV_PYTHON PIP_TARGET; uv venv -q -p 3.10 {W}/sfmenv && '
             f'uv pip install -q {P} {SFM_TORCH} > {W}/sfm_pip.log 2>&1; '
             f'git clone -q --recursive https://github.com/cvg/Hierarchical-Localization {W}/hloc && '
             f'uv pip install -q {P} "numpy<2" -e {W}/hloc "lightglue @ git+https://github.com/cvg/LightGlue" >> {W}/sfm_pip.log 2>&1; tail -3 {W}/sfm_pip.log')
SFM_ENV = None                                   # FAST: installed while the frames are read (it was ~8 min of waiting before each solve)
RESOLVE = os.environ.get('RESOLVE') == '1'   # 16 Dec: an earlier run's frames, its cameras solved again without look-alike matching (final/sfm_seq.py)
if (FAST or PREP_STOP) and (os.environ.get('REUSE') != '1' or RESOLVE):
    SFM_ENV = subprocess.Popen(SFM_SETUP, shell=True, executable='/bin/bash', stdout=open(f'{W}/sfm_env.log', 'w'), stderr=subprocess.STDOUT)

def hf_token():
    try:
        from kaggle_secrets import UserSecretsClient; return UserSecretsClient().get_secret('HF_TOKEN')
    except Exception as e: say('Kaggle secret HF_TOKEN not available:', type(e).__name__, str(e)[:120])
    return os.environ.get('HF_TOKEN')

UP = None                                                                                  # (HfApi, repo) once uploads work
def hf_setup(tok):
    global UP
    if not tok: return
    try:
        from huggingface_hub import HfApi
        api = HfApi(token=tok); repo = f"{api.whoami()['name']}/namma-v3-out"
        api.create_repo(repo, repo_type='dataset', private=True, exist_ok=True); UP = (api, repo); say(f'results also go to hf.co/datasets/{repo}/{RUN}')
    except Exception as e: say('results stay on Kaggle only (the token cannot create a repo):', str(e)[:150])

def push(path, name):
    if not UP: return
    try:
        if os.path.isdir(path): UP[0].upload_folder(folder_path=path, path_in_repo=f'{RUN}/{name}', repo_id=UP[1], repo_type='dataset', ignore_patterns=['*.ply'])
        else: UP[0].upload_file(path_or_fileobj=path, path_in_repo=f'{RUN}/{name}', repo_id=UP[1], repo_type='dataset')
        say('uploaded', name)
    except Exception as e: say('upload failed:', str(e)[:150])

sys.path.insert(0, f'{W}/repo/colab/real_scenes/v3'); import dl3dv

def source():
    """The input, then (VIDEO_FROM / VIDEO_TO, seconds; 13 Dec, add a room) only that stretch of a video: one room of a longer walk."""
    v = _source(); a_, b_ = os.environ.get('VIDEO_FROM'), os.environ.get('VIDEO_TO')
    if not (a_ or b_) or not os.path.isfile(v): return v
    out = f'{W}/window.mp4'; rng = (f'-ss {float(a_)} ' if a_ else '') + (f'-to {float(b_)} ' if b_ else '')
    subprocess.run(f'ffmpeg -v error -y {rng}-i "{v}" -an -c copy {out}', shell=True, check=True)   # keyframe cut: frames are re-picked anyway
    say(f'video window {a_ or 0}-{b_ or "end"} s ->', out); return out

def _source():
    if SOURCE.startswith('dl3dv:'):
        tok = hf_token()
        assert tok, ('DL3DV needs a Hugging Face token: on huggingface.co open datasets/DL3DV/DL3DV-Benchmark and click Agree, create a token '
                     '(huggingface.co/settings/tokens), then in this Kaggle notebook: Add-ons -> Secrets -> add HF_TOKEN and attach it')
        hf_setup(tok); scene, folder = dl3dv.fetch(SOURCE[6:], f'{W}/dl3dv', tok)
        json.dump(dict(source=f'{dl3dv.REPO}/{scene}', frames='nerfstudio/images_4 (960 x 540)'), open(f'{O}/source.json', 'w'))
        return folder
    hf_setup(hf_token())                         # also for kaggle: sources (every run started from GitHub): without it nothing was
    if SOURCE.startswith('kaggle:'): return attached(SOURCE[7:])   # sent to HF while the job ran, the snapshots included (test 1, 16 Nov)
    if SOURCE.startswith('hf:'):                                    # a website job (27 Nov): the video's parts in the visitor's own inbox
        import inbox; rp, man = SOURCE[3:].split(':', 1); tok = hf_token(); assert tok, 'this job needs the Hugging Face sign-in token'
        m = inbox.assemble(rp, man, f'{W}/video.tmp', tok); v = f"{W}/video{os.path.splitext(str(m.get('name') or 'v.mp4'))[1].lower() or '.mp4'}"
        os.replace(f'{W}/video.tmp', v); json.dump(dict(source=SOURCE), open(f'{O}/source.json', 'w')); return v
    if SOURCE == 'kaggle':
        v = sorted(glob.glob(f'{INP}/**/*.mp4', recursive=True) + glob.glob(f'{INP}/**/*.mov', recursive=True)
                   + glob.glob(f'{INP}/**/*.MOV', recursive=True))
        assert v, 'SOURCE=kaggle but no .mp4/.mov under /kaggle/input: attach the video as a dataset'
        if len(v) == 1: json.dump(dict(source=v[0]), open(f'{O}/source.json', 'w'))
        return joined(v)
    return SOURCE

def joined(vids):
    """One video as it is; several (one per wing, 12 Dec) joined in name order into one walk (frames.join_videos)."""
    if len(vids) == 1: return vids[0]
    import frames as fr_; say('videos:', [os.path.basename(v) for v in vids])
    big = sum(os.path.getsize(v) for v in vids) > float(os.environ.get('JOIN_COPY_GB', 4)) * 1e9     # 15 Dec: 30 GB is not copied
    j = fr_.join_videos(vids, f'{W}/joined.mp4', int(os.environ.get('LONG', 1440)), say=say, link=big)
    json.dump(dict(source=[os.path.basename(v) for v in vids], parts=j['parts'], copied=j['copied']), open(f'{O}/source.json', 'w')); return j['video']

def attached(name):
    """Video, frame folder or .zip of frames inside the attached Kaggle dataset `name` (its mount path differs between Kaggle layouts)."""
    roots = [d for d in glob.glob(f'{INP}/**/', recursive=True) if os.path.basename(d.rstrip('/')) == name]
    assert roots, f'dataset {name} is not attached (see ls /kaggle/input above)'
    root = roots[0]; files = glob.glob(f'{root}/**/*', recursive=True)
    vid = sorted(f for f in files if f.lower().endswith(('.mp4', '.mov')))
    if vid: return joined(vid)
    for z in [f for f in files if f.lower().endswith('.zip')]: shutil.unpack_archive(z, f'{W}/unzipped')
    if os.path.exists(f'{W}/unzipped'): files = glob.glob(f'{W}/unzipped/**/*', recursive=True)
    count = {}
    for f in files:
        if f.lower().endswith(('.jpg', '.jpeg', '.png')): count[os.path.dirname(f)] = count.get(os.path.dirname(f), 0) + 1
    assert count, f'no video or frames in dataset {name}'
    return max(count, key=count.get)                                                       # the folder with the most frames

# fix one spot from a re-filmed clip (final/patch_job.py, 12 Dec): an earlier run's model + cameras, only the clip's region retrained
if os.environ.get('PATCH') == '1':
    import patch_job; patch_job.run(globals()); raise SystemExit(0)

# 1 frames
import frames
REUSE = os.environ.get('REUSE') == '1'      # plan of 31 Oct: an earlier run's frames + camera model (its Kaggle output, attached by
                                            # gh_run as a kernel source): no decode, no camera solve; THIN = keep every k-th frame
R0 = None; R0S = None                       # R0S: the camera model take() thins (RESOLVE: the new solve; else the earlier run's own)

def take(k):
    """The reused camera model thinned to every k-th frame (final/thin_model.py, COLMAP's own file format) + those frames."""
    shutil.rmtree(f'{W}/sfm/sfm', ignore_errors=True); shutil.rmtree(f'{D}/images', ignore_errors=True); os.makedirs(f'{W}/sfm', exist_ok=True)
    r = subprocess.run([sys.executable, f'{F}/thin_model.py', R0S or f'{R0}/sparse/0', f'{W}/sfm/sfm', str(k), f'{W}/kept.txt'], capture_output=True, text=True)
    assert r.returncode == 0, 'thin_model failed: ' + (r.stderr or r.stdout)[-800:]
    info = json.loads(r.stdout.strip().splitlines()[-1]); os.makedirs(f'{D}/images', exist_ok=True)
    for nm in open(f'{W}/kept.txt').read().split(): shutil.copy(f'{R0}/images/{nm}', f'{D}/images/{nm}')
    rep_ = dict(frames=info['images'], registered=info['images'], points=info['points'], models=1, frames_without_points=info['frames_without_points'],
                reused=R0, thin=k, images_in=info['images_in'], points_in=info['points_in'])
    json.dump(rep_, open(f'{W}/sfm/sfm_report.json', 'w')); say('reused cameras, every', k, 'th frame:', rep_); return rep_

WARM = os.environ.get('WARM') == '1'        # 17 Dec: a finished model trained further on the same frames at the video's full size (final/warm_start.py)
if WARM:
    import warm_start
    _t4 = time.time(); _wi = f'{W}/warm_in'; _src = f'{INP}/namma-warm'; shutil.copytree(f'{_src}/sparse', f'{_wi}/sparse'); os.environ['WARM_PLY'] = f'{_src}/full/model.ply'; assert os.path.getsize(os.environ['WARM_PLY']) > 1e6
    _k4 = os.environ.get('KEEP4K') or ''                                                  # frames being made on this machine already (final/frames_fast4k.py)
    if _k4:
        while not os.path.exists(f'{_k4}/DONE'):
            assert not os.path.exists(f'{_k4}/FAILED'), 'the 4K frames failed: ' + open(f'{_k4}/FAILED').read(); assert time.time() - _t4 < 1500, 'the 4K frames are not ready after 25 min'; time.sleep(5)
        if os.path.exists(f'{_k4}/plan.json'):                                            # the paid time changed while the frames were made: another length of training
            _p = json.load(open(f'{_k4}/plan.json')); os.environ.update({k: str(v) for k, v in _p.items()}); say('plan for the paid time:', _p)
            if 'DEADLINE_H' in _p: CLK.deadline_h = float(_p['DEADLINE_H'])
        _r = json.load(open(f'{_k4}/DONE')); [os.symlink(f'{_k4}/{_d}', f'{_wi}/{_d}') for _d in ('images_full', 'images')]
    else:
        _v = sorted(glob.glob(f'{INP}/namma-in-video/*'))[0]; _r = warm_start.frames_4k(_v, f'{INP}/namma-pick/pick.npz', f'{_wi}/sparse/0', _wi, int(os.environ.get('LONG_FULL') or 3840), LONG)
        os.remove(_v)                        # our own downloaded copy (15 GB): room for the training on a small disk
    os.environ['WARM_WORKERS'] = str(warm_start.workers()); os.environ['WARM_OUT'] = f'{O}/warm_report.json'
    say(f'frames of the stored cameras read again: {_r[0]} at {_r[1]}x{_r[2]} in {(time.time() - _t4) / 60:.1f} min; loader workers', os.environ['WARM_WORKERS'])

if REUSE:
    hits = glob.glob(f'{W}/warm_in/sparse/0/images.bin' if WARM else f'{INP}/**/sparse/0/images.bin', recursive=True); assert hits, 'REUSE: no sparse/0/images.bin under /kaggle/input'
    R0 = os.path.dirname(os.path.dirname(os.path.dirname(hits[0]))); assert os.path.isdir(f'{R0}/images'), f'REUSE: no images/ in {R0}'
    t_fr = t_sfm = time.time(); VTOT = 0; frames_min = sfm_min = 0.0
    if RESOLVE:
        # 16 Dec, the venue (an auditorium): the earlier solve's look-alike matching put whole stretches of the walk at a look-alike
        # place (79 jumps between frames 1.4 s apart; the model trained on it: 16 dB). Same frames, cameras again with
        # final/sfm_seq.py, which closes loops only between frames a walk-order-only solve already puts close together. The walk is
        # then checked for jumps, and nothing is trained on a solve that still has them.
        if SFM_ENV is not None: say('camera-solve environment: exit', SFM_ENV.wait()); sh(f'tail -3 {W}/sfm_env.log')
        else: sh(SFM_SETUP)
        sh(f'{E} -c "import hloc, lightglue, pycolmap; print(\'hloc ok, pycolmap\', pycolmap.__version__)"', check=True)
        lim_ = float(os.environ.get('SFM_LIMIT_MIN') or 240)
        if os.path.exists(f'{INP}/namma-prior/prior.npz'): os.environ['SEQ_PRIOR'] = f'{INP}/namma-prior/prior.npz'; say('rough positions given for the loop pairs (namma-prior)')
        HOW = os.environ.get('RESOLVE_HOW', 'seq'); _pri = os.environ.get('SEQ_PRIOR')
        if HOW == 'dpvo':                                    # 16 Dec: the camera path from the DENSE video (final/dpvo_prior.py), then refined (sfm_prior.py)
            _v = sorted(glob.glob(f'{INP}/namma-in-video/*')); assert _v and os.path.exists(f'{R0}/pick.json'), 'RESOLVE_HOW=dpvo needs the videos ("video_too") and the prep\'s pick.json'
            _lens = next(iter(__import__('thin_model').read_model(f'{R0}/sparse/0')[0].values()))[3]; _cnt = []; _pp = []
            for _i, _vid in enumerate(_v):
                _cnt.append(int(frames.count(_vid)[0])); _o = f'{W}/dpvo_out/v{_i + 1}'; os.makedirs(_o, exist_ok=True); _k = int(os.environ.get('DPVO_EVERY', '6'))
                _c = dict(video=_vid, clip=None, every=[_k], size=[672, 384], lens=[float(_lens[0]), float(_lens[1]), float(_lens[2])], loop=os.environ.get('DPVO_LOOP') == '1', buffer=int(os.environ.get('DPVO_BUFFER', '16384')), max_frames=int(os.environ.get('DPVO_MAXFRAMES', '0')))
                say(f'video {_i + 1}: {_cnt[-1]} frames; tracking every {_k}th with DPVO')
                sh(f"DPVO='{json.dumps(_c)}' DPVO_OUT={_o} DPVO_WORK={W}/dpvo {sys.executable} {F}/dpvo_prior.py 2>&1 | grep --line-buffered -v -E 'it/s|s/it'")
                assert os.path.exists(f'{_o}/path_k{_k}.npz'), f'DPVO gave no path for video {_i + 1} (see its lines above)'
                shutil.copy(f'{_o}/dpvo_report.json', f'{O}/dpvo_report_v{_i + 1}.json'); _pp.append(f'{_o}/path_k{_k}.npz')
            sh(f"{sys.executable} {F}/dpvo_to_prior.py {R0}/pick.json {R0}/images {W}/prior {','.join(str(x) for x in _cnt)} {' '.join(_pp)}", check=True)
            _pri = f"{W}/prior/prior_v{os.environ.get('DPVO_VIDEO', '1')}.npz"; shutil.copy(f'{W}/prior/prior_split.json', f'{O}/prior_split.json'); HOW = 'prior'
            os.makedirs(f'{O}/dpvo', exist_ok=True)                 # the paths and every video's rough poses come back with the results (small): the other video is solved from them later
            for _f in glob.glob(f'{W}/prior/prior_v*.npz') + _pp: shutil.copy(_f, f"{O}/dpvo/{os.path.basename(os.path.dirname(_f)) + '_' if _f in _pp else ''}{os.path.basename(_f)}")
        if HOW == 'denser':                                  # 17 Dec: more frames of the same walk, placed from the DPVO path and the solved frames (final/dense_frames.py), then refined together
            _j = f'{INP}/namma-join'; _m = f'{R0}/sparse/0'
            if os.path.exists(f'{_j}/a_images.bin'):
                _m = f'{W}/join_in/a'; os.makedirs(_m, exist_ok=True)
                for _b in ('cameras.bin', 'images.bin', 'points3D.bin'): shutil.copy(f'{_j}/a_{_b}', f'{_m}/{_b}')
            _ms_ = f'{_j}/a_prior.npz' if os.path.exists(f'{_j}/a_prior.npz') else _m      # placed poses of the solved frames, where there is no refined model yet
            _pk = next(f for f in (f'{INP}/namma-pick/pick.npz', f'{R0}/pick.json') if os.path.exists(f)); _pa = glob.glob(f'{R0}/dpvo/*path*.npz')[0]; _v = sorted(glob.glob(f'{INP}/namma-in-video/*'))[0]
            sh(f"{sys.executable} {F}/dense_frames.py {_v} {_pk} {_pa} {_ms_} {W}/dense_in {os.environ.get('DENSE_N', '3600')} {os.environ.get('DENSE_LAST', '')}", check=True)
            shutil.copy(f'{W}/dense_in/dense_frames.json', f'{O}/dense_frames.json'); os.makedirs(f'{W}/dense_in/sparse'); shutil.copytree(_m, f'{W}/dense_in/sparse/0'); open(f'{W}/dense_in/pick.json', 'w').write(json.dumps(__import__('dense_frames').pick_list(_pk)))
            R0 = f'{W}/dense_in'; _pri = f'{W}/dense_in/prior.npz'; HOW = 'prior'
        if HOW in ('locate', 'chunks'):                      # 17 Dec: the passes of the walk(s) onto each other, stretch by stretch (final/sfm_chunks.py): locate = matches only
            _j = f'{INP}/namma-join'; _ms = []
            for _t in 'ab':
                if os.path.exists(f'{_j}/{_t}_images.bin'):
                    os.makedirs(f'{W}/join_in/{_t}', exist_ok=True); _ms.append(f'{W}/join_in/{_t}')
                    for _b in ('cameras.bin', 'images.bin', 'points3D.bin'): shutil.copy(f'{_j}/{_t}_{_b}', f'{W}/join_in/{_t}/{_b}')
            os.makedirs(f'{W}/chunks', exist_ok=True); _gv = f'grep --line-buffered -v -E "it/s|s/it"'
            if os.path.exists(f'{_j}/join_loc.npz'): shutil.copy(f'{_j}/join_loc.npz', f'{W}/chunks/chunk_loc.npz'); say('located frames of an earlier run are used: no matching again')
            else: sh(f'cd {W} && PYTHONUNBUFFERED=1 NAMMA_INPUT={INP} {E} {F}/sfm_chunks.py locate {R0}/images {W}/chunks {" ".join(_ms)} 2>&1 | {_gv}')
            assert os.path.exists(f'{W}/chunks/chunk_loc.npz'), 'no located frames (see the lines above)'; shutil.copy(f'{W}/chunks/chunk_loc.npz', f'{O}/chunk_loc.npz')
            sh(f'cd {W} && PYTHONUNBUFFERED=1 {E} {F}/sfm_chunks.py solve {W}/chunks {" ".join(_ms)} 2>&1')
            for _f in ('chunk_report.json', 'prior_chunks.npz'):
                if os.path.exists(f'{W}/chunks/{_f}'): shutil.copy(f'{W}/chunks/{_f}', f'{O}/{_f}')
            if HOW == 'locate': CLK.note(done=True, minutes=round((time.time() - T0) / 60)); say('LOCATE DONE'); raise SystemExit(0)
            assert os.path.exists(f'{W}/chunks/prior_chunks.npz'), 'the stretches could not be placed'; _pri = f'{W}/chunks/prior_chunks.npz'; HOW = 'prior'
        if HOW == 'join':                                    # 16 Dec: two videos, each solved on its own: the second is laid onto the first (final/sfm_join.py),
            _j = f'{INP}/namma-join'                         # then all frames are refined together, tied to each other wherever the videos overlap
            assert os.path.exists(f'{_j}/a_images.bin') and os.path.exists(f'{_j}/b_images.bin'), 'RESOLVE_HOW=join needs both solves (settings: "join": ["<prep of video 1>", "<prep of video 2>"])'
            for _t in 'ab':
                os.makedirs(f'{W}/join_in/{_t}', exist_ok=True)
                for _b in ('cameras.bin', 'images.bin', 'points3D.bin'): shutil.copy(f'{_j}/{_t}_{_b}', f'{W}/join_in/{_t}/{_b}')
            if os.path.exists(f'{_j}/join_loc.npz'): os.environ['JOIN_LOC'] = f'{_j}/join_loc.npz'; say('located frames of an earlier join run are used: no matching again')
            sh(f'cd {W} && PYTHONUNBUFFERED=1 {E} {F}/sfm_join.py {R0}/images {W}/join {W}/join_in/a {W}/join_in/b 2>&1 | grep --line-buffered -v -E "it/s|s/it"')
            for _f in ('join_report.json', 'join_loc.npz'):
                if os.path.exists(f'{W}/join/{_f}'): shutil.copy(f'{W}/join/{_f}', f'{O}/{_f}')
            assert os.path.exists(f'{W}/join/prior_join.npz'), 'the second video could not be laid onto the first with confidence (see the JOIN line above): nothing is solved or trained from it'
            shutil.copy(f'{W}/join/prior_join.npz', f'{O}/prior_join.npz'); _pri = f'{W}/join/prior_join.npz'; HOW = 'prior'
        if HOW == 'prior':                                   # poses given (final/vggt_prior.py or an odometry run): refined, not solved from the matches
            assert _pri, 'RESOLVE_HOW=prior needs the rough poses (settings: "prior": "<name>")'
            _cmd = f'{F}/sfm_prior.py {R0}/images {W}/reso {_pri} {R0}/sparse/0 {os.environ.get("SEQ_N", "25")} {os.environ.get("SEQ_NEAR", "12")}'
        else: _cmd = f'{F}/sfm_seq.py {R0}/images {W}/reso {os.environ.get("SEQ_N", "12")} {os.environ.get("SEQ_NEAR", "12")} SIMPLE_RADIAL'
        sh(f'cd {W} && PYTHONUNBUFFERED=1 timeout -k 30 {int(lim_ * 60)} {E} {_cmd} 2>&1 '
           f'| tee -a {W}/sfm.log | grep --line-buffered -v -E "it/s|s/it" | while IFS= read -r l; do echo "[$(date -u +%H:%M:%S)] $l"; done')
        assert os.path.exists(f'{W}/reso/sfm/images.bin') and os.path.exists(f'{W}/reso/sfm_report.json'), 'the new camera solve gave no model (see its log above)'
        RS = json.load(open(f'{W}/reso/sfm_report.json')); R0S = f'{W}/reso/sfm'; shutil.copy(f'{W}/reso/sfm_report.json', f'{O}/resolve_report.json')
        sfm_min = round((time.time() - t_sfm) / 60, 1); say(f'cameras solved again in {sfm_min} min:', json.dumps({k: v for k, v in RS.items() if k != 'camera_params'}))
        mj = int(os.environ.get('RESOLVE_MAX_JUMPS', '6'))
        _still = (RS.get('still') or 0) / max(RS['frames'], 1); assert _still <= float(os.environ.get('RESOLVE_MAX_STILL', '0.25')), f"the new camera solve has {RS.get('still')} of {RS['frames']} steps with no movement at all: seats matched to their neighbours; not training on it"
        _ps = RS.get('passes') or {}; _need = float(os.environ.get('RESOLVE_MIN_PASS', '0.5'))      # 17 Dec: passes over the same spot must share their points
        assert not _ps.get('pairs') or _ps['pairs'] < 30 or (_ps.get('share_20_points') or 0) >= _need, f"separate passes do not lie on each other: only {_ps.get('share_20_points')} of {_ps['pairs']} close pairs share 20 points (needed {_need}); not training on it"
        for _f in ('sfm.npz', 'sfm_report.json'):                 # kept whatever the checks below say (17 Dec: a good solve of 3,600 frames was lost with its machine)
            if os.path.exists(f'{W}/reso/{_f}'): os.makedirs(f'{O}/solve', exist_ok=True); shutil.copy(f'{W}/reso/{_f}', f'{O}/solve/{_f}')
        sh(f'cd {W}/reso && tar cf {O}/solve/sfm.tar sfm'); _j = RS.get('jumps_against_path', RS.get('jumps'))
        assert _j is not None and _j <= mj and RS['registered'] >= 0.8 * RS['frames'], \
            f"the new camera solve is not sound ({_j} jumps in the walk, {RS['registered']} of {RS['frames']} frames placed): not training on it"
    n = take(int(os.environ.get('THIN', '1')))['frames']
    if os.path.isdir(f'{R0}/images_full'):                                                  # 15 Dec: the same frames at the video's own size
        os.makedirs(f'{DFULL}/images', exist_ok=True); k_ = 0
        for nm in os.listdir(f'{D}/images'):
            if os.path.exists(f'{R0}/images_full/{nm}'): os.symlink(f'{R0}/images_full/{nm}', f'{DFULL}/images/{nm}'); k_ += 1
        if k_ == n: os.symlink(f'{D}/sparse', f'{DFULL}/sparse'); say('full-size frames of the earlier run:', k_)
        else: say(f'only {k_} of {n} frames have a full-size copy: not used'); shutil.rmtree(DFULL, ignore_errors=True)
    elif os.environ.get('FULL_FROM_VIDEO') == '1' and os.path.exists(f'{R0}/pick.json'):   # the earlier run kept no full-size frames (8 GB over a slow
        t_fs = time.time(); src = source(); say('full-size frames: read again from', src)   # relay): the same frames again from the video, by the
        os.makedirs(f'{W}/pick', exist_ok=True); shutil.copy(f'{R0}/pick.json', f'{W}/pick/pick.json')   # video frame numbers the earlier run noted
        if os.environ.get('FIX_BANDS') != '0':
            try: frames.find_bands(src)
            except Exception as e: say('edge check failed:', str(e)[:160])
        k_, fw, fh = frames.full_size(src, f'{W}/pick', f'{D}/images', f'{DFULL}/images')
        if k_ == n and max(fw, fh) > LONG * 1.1: os.symlink(f'{D}/sparse', f'{DFULL}/sparse'); say(f'full-size frames: {k_} at {fw}x{fh} in {(time.time() - t_fs) / 60:.1f} min')
        else: say(f'full-size frames: {k_} of {n} at {fw}x{fh}: not used'); shutil.rmtree(DFULL, ignore_errors=True)
        CLK.mark('full-size frames', t_fs, frames=k_, size=f'{fw}x{fh}')
else:
    src = source(); say('source', src)
    VTOT = 0

    def plan_frames(v):
        """NFRAMES=auto: run 4's density (411 frames from 7398 video frames, one per 18) for any video length."""
        global NFRAMES, VTOT
        try: VTOT, fps = frames.count(v)                                                      # from the files' own index (also a list of videos)
        except Exception as e:
            say('ffprobe could not count the frames, asking OpenCV:', str(e)[:120])
            import cv2; cap_ = cv2.VideoCapture(v); VTOT = int(cap_.get(cv2.CAP_PROP_FRAME_COUNT)); fps = cap_.get(cv2.CAP_PROP_FPS) or 30
        # run 4's density by walking time (411 frames in 123 s), never more than the camera solve handles in its proven range
        # (31 Oct: 3,470 frames took 7.6 h of SfM and broke into 4 pieces; runs 4 / 6 solved 411 / 900 in minutes)
        # and never more than the solve is predicted to finish in its share of the session (budget.sfm_minutes)
        global FPS, CAP_N
        FPS = fps; CAP_N = min(int(os.environ.get('SFM_MAX', budget.SFM_MAX)), budget.sfm_max_frames(budget.sfm_budget_min(CLK.left_h())))
        if FAST and VTOT > 0: CAP_N = min(CAP_N, budget.fast_frame_cap(VTOT / fps, int(os.environ.get('FAST_FRAMES', 300))))
        if os.environ.get('SFM_CAP'): CAP_N = int(os.environ['SFM_CAP'])   # 15 Dec, a 45-min venue on a 32-core rented machine: set by hand, beyond the T4's proven 1,000
        if NF.startswith('auto') and VTOT > 0: NFRAMES = budget.frame_count(VTOT / fps, CAP_N)
        say('video frames', VTOT, '-> frames to extract', NFRAMES, f'(camera solve: at most {CAP_N} frames)')

    t_fr = time.time(); FPS = 30.0; CAP_N = NFRAMES; PICK = None; CAND = f'{W}/cand'; FRAME_NOTE = {}
    SMART = NF.startswith('auto') and os.environ.get('FRAME_PICK', 'smart') == 'smart'
    if not os.path.isdir(src): plan_frames(src)
    if not os.path.isdir(src) and os.environ.get('FIX_BANDS') != '0':                          # a squeezed picture with smeared edges
        try:                                                                                   # (frames.find_bands): repaired in every reader
            if frames.find_bands(src): say('smeared edges in the video:', frames.BANDS['bands'], '-> each frame cut to', frames.BANDS['crop'], 'and resized to', frames.BANDS['out'])
        except Exception as e: say('edge check failed:', str(e)[:160])
    if os.path.isdir(src): n = frames.from_images(src, f'{D}/images', NFRAMES, LONG)
    else:                                                                                      # ffmpeg on all cores; OpenCV if that fails
        n = 0
        if SMART:                                                                              # frames by motion; any trouble: by time
            try: n, PICK = frames.from_video_smart(src, f'{D}/images', CAP_N, LONG, VTOT, FPS, cand=CAND)
            except Exception as e: say('motion-aware frame reader failed:', str(e)[:200])
            if n < 20: shutil.rmtree(f'{D}/images', ignore_errors=True); PICK = None; n = 0
            else: say('frames by motion:', {k: v for k, v in PICK.items() if k != 'kept'})
        if n < 20:
            try: n = frames.from_video_fast(src, f'{D}/images', NFRAMES, LONG, VTOT)
            except Exception as e: say('fast frame reader failed:', str(e)[:200]); n = 0
        if n < 20: shutil.rmtree(f'{D}/images', ignore_errors=True); n = frames.from_video(src, f'{D}/images', NFRAMES, LONG)
    if n < 20 and not os.path.isdir(src):                                                       # e.g. 4K HEVC OpenCV cannot decode:
        say('only', n, 'frames decoded; converting the video with ffmpeg first')                 # H.264 at the training size
        sh(f'ffmpeg -v error -y -i "{src}" -vf "scale=\'if(gt(iw,ih),{LONG},-2)\':\'if(gt(iw,ih),-2,{LONG})\'" -c:v libx264 -crf 14 -preset veryfast {W}/video.mp4')
        plan_frames(f'{W}/video.mp4'); shutil.rmtree(f'{D}/images', ignore_errors=True); n = frames.from_video(f'{W}/video.mp4', f'{D}/images', NFRAMES, LONG)
    say(n, 'frames ->', f'{D}/images'); assert n >= 20, f'only {n} frames from {src}'
    t_sfm = time.time(); frames_min = round((t_sfm - t_fr) / 60, 1)
    CLK.mark('frames', t_fr, frames=n, video_frames=VTOT, pick={k: v for k, v in (PICK or dict(mode='time')).items() if k != 'kept'}, bands=frames.BANDS)

    count = lambda: len(glob.glob(f'{D}/images/*.jpg'))
    FULL_FIRST = os.environ.get('FULL_FIRST') == '1'   # 16 Dec, the venue: full-size frames (and HDR -> normal colour) BEFORE the camera solve, so the solve, the
                                                        # training and the tour all use the same converted frames; the solve then adds no frames afterwards
    def full_frames():
        """The kept frames again at the video's own size (and, FRAME_EXACT=1, a phone's HDR turned into normal colour)."""
        global FRAME_NOTE
        if not (os.environ.get('FULL_RES') == '1' and PICK and not os.path.isdir(src)): return
        t_fs = time.time(); k = fw = fh = 0                                                  # (fast_patch NM_CROP; 11 Dec), before the
        try:                                                                                 # candidates' frame numbers are deleted
            if os.environ.get('FRAME_EXACT') == '1':                                          # 16 Dec, the venue: frames chosen inside ffmpeg by number,
                HDRK = frames.hdr_kind(src) if os.environ.get('HDR_FIX', 'auto') != 'off' else ''  # and a phone's 10-bit HDR turned into normal colour first
                conv = bool(HDRK) and frames.can_convert_hdr(); FRAME_NOTE.update(exact=True, hdr=HDRK or None, hdr_converted=conv, hdr_curve=os.environ.get('HDR_CURVE', 'hable') if conv else None)
                if HDRK and not conv: say(f'the video is HDR ({HDRK}) but this ffmpeg cannot convert it (no zscale): frames stay as decoded')
                k, fw, fh = frames.full_size_exact(src, CAND, f'{D}/images', f'{DFULL}/images', hdr=conv, curve=os.environ.get('HDR_CURVE', 'hable'))
                assert k == count(), f'only {k} of {count()} full-size frames came out'
                if conv: say(f'HDR ({HDRK}) converted to normal colour on the full-size frames; training-size frames written again from them:', frames.downsize_from(f'{DFULL}/images', f'{D}/images', LONG))
            else: k, fw, fh = frames.full_size(src, CAND, f'{D}/images', f'{DFULL}/images')
            if max(fw, fh) <= LONG * 1.1: say(f'the video is {fw}x{fh}: no larger than the training frames, no full-size frames'); shutil.rmtree(DFULL, ignore_errors=True)
            else: os.symlink(f'{D}/sparse', f'{DFULL}/sparse'); say(f'full-size frames for crop training: {k} at {fw}x{fh} in {(time.time() - t_fs) / 60:.1f} min')
        except Exception as e:
            say('full-size frames failed, crops are off:', str(e)[:200]); shutil.rmtree(DFULL, ignore_errors=True)
            if os.environ.get('FULL_STRICT') == '1': raise SystemExit('FULL_STRICT: this run is for the full-size frames; stopping instead of going on without them')
        CLK.mark('full-size frames', t_fs, frames=k, size=f'{fw}x{fh}', **FRAME_NOTE)
        if os.environ.get('KEEP_FULL') == '1' and os.path.isdir(f'{DFULL}/images'):         # for a later run that trains on them
            shutil.copytree(f'{DFULL}/images', f'{O}/images_full', dirs_exist_ok=True); say('full-size frames kept in the output:', len(os.listdir(f'{O}/images_full')))
    if FULL_FIRST: full_frames()

    # 2 cameras (same hloc venv that solved 574/578 frames of the 22 Oct video)
    if SFM_ENV is not None: say('camera-solve environment, installed while the frames were read: exit', SFM_ENV.wait()); sh(f'tail -3 {W}/sfm_env.log')
    else: sh(SFM_SETUP)
    sh(f'{E} -c "import hloc, lightglue, pycolmap; print(\'hloc ok, pycolmap\', pycolmap.__version__)"', check=True)
    def solve(limit_min):
        """One camera solve with a time limit (30 Oct: 3,470 frames ran 7.6 h with nothing to stop it). hloc keeps its features
        and matches in {W}/sfm, so a second solve only works on what is new. True if a COLMAP model came out."""
        shutil.rmtree(f'{W}/sfm/sfm', ignore_errors=True)
        for x in ('sfm_report.json', 'sfm.npz'):
            if os.path.exists(f'{W}/sfm/{x}'): os.remove(f'{W}/sfm/{x}')
        # live in the Kaggle log (a `| tail` here held every line back until the end: the 30 Oct house run looked stuck for hours)
        sh(f'cd {W} && PYTHONUNBUFFERED=1 timeout -k 30 {int(limit_min * 60)} {E} {F}/sfm_hloc.py {D}/images {W}/sfm 10 15 SIMPLE_RADIAL 2>&1 '
           f'| tee -a {W}/sfm.log | grep --line-buffered -v -E "it/s|s/it" | while IFS= read -r l; do echo "[$(date -u +%H:%M:%S)] $l"; done')
        return os.path.exists(f'{W}/sfm/sfm/images.bin') and os.path.exists(f'{W}/sfm/sfm_report.json')

    LIM = float(os.environ.get('SFM_LIMIT_MIN') or 0)                                        # set by hand for a big solve
    lim = min(LIM, max(20.0, CLK.left_h() * 60 - 20)) if LIM else min(budget.sfm_timeout_min(n), max(30.0, CLK.left_h() * 60 * 0.4)); say(f'camera solve: {n} frames, predicted {budget.sfm_minutes(n):.0f} min, limit {lim:.0f} min')
    ok = solve(lim); sfm_tries = [dict(frames=n, ok=ok)]
    if not ok and n > 80:                                                                        # out of time: 60 % of the frames
        n = frames.thin_dir(f'{D}/images', int(n * 0.6)); lim = min(LIM, max(20.0, CLK.left_h() * 60 - 20)) if LIM else min(budget.sfm_timeout_min(n), max(30.0, CLK.left_h() * 60 * 0.4))
        say(f'camera solve gave no model in its time: again with {n} frames, limit {lim:.0f} min'); ok = solve(lim); sfm_tries.append(dict(frames=n, ok=ok))
    assert ok, 'camera solve failed: no COLMAP model (see the hloc log above)'
    r1 = json.load(open(f'{W}/sfm/sfm_report.json'))
    if (PICK and not FULL_FIRST and budget.refill_needed(r1) and os.path.isdir(CAND)                               # (was: any split; 11 Dec)
            and budget.sfm_minutes(n * 1.3) * 2.2 < CLK.left_h() * 60 * 0.25):                   # broke apart, and there is time:
        import numpy as np                                                                       # more frames where it lost the video
        reg = set(str(x) for x in np.load(f'{W}/sfm/sfm.npz', allow_pickle=True)['names'])
        lost = sorted(set(os.path.basename(f) for f in glob.glob(f'{D}/images/*.jpg')) - reg)
        room = int(CAP_N * 1.2) - n; added = frames.add_candidates(CAND, f'{D}/images', lost, around=2, most=room) if room > 0 else []
        if added:
            shutil.copytree(f'{W}/sfm/sfm', f'{W}/sfm_first', dirs_exist_ok=True)
            for x in ('sfm_report.json', 'sfm.npz'): shutil.copy(f'{W}/sfm/{x}', f'{W}/sfm_first_{x}')
            say(f"camera solve lost {len(lost)} of {r1['frames']} frames ({r1['models']} models): {len(added)} more frames around them, solving again")
            ok2 = solve(min(budget.sfm_timeout_min(count()), max(30.0, CLK.left_h() * 60 * 0.3)))
            r2 = json.load(open(f'{W}/sfm/sfm_report.json')) if ok2 else dict(registered=0)
            sfm_tries.append(dict(frames=count(), ok=ok2, added=len(added), registered=r2['registered'], was=r1['registered']))
            if r2['registered'] <= r1['registered']:                                             # no better: the first solve, the first frames
                say('the denser solve is no better: keeping the first one'); shutil.rmtree(f'{W}/sfm/sfm', ignore_errors=True)
                shutil.copytree(f'{W}/sfm_first', f'{W}/sfm/sfm')
                for x in ('sfm_report.json', 'sfm.npz'): shutil.copy(f'{W}/sfm_first_{x}', f'{W}/sfm/{x}')
                for a in added: os.remove(f'{D}/images/{a}')
            n = count()
    if not FULL_FIRST: full_frames()
    if os.path.exists(f'{CAND}/pick.json'): shutil.copy(f'{CAND}/pick.json', f'{O}/pick.json')
    shutil.rmtree(CAND, ignore_errors=True)
    sfm_min = round((time.time() - t_sfm) / 60, 1); CLK.mark('cameras', t_sfm, tries=sfm_tries, predicted_min=round(budget.sfm_minutes(n), 1))
    try: shutil.copytree(f'{W}/sfm', f'{O}/sfm_work', dirs_exist_ok=True); shutil.copy(f'{W}/sfm.log', O)   # a retry continues from here
    except Exception as e: say('could not keep the SfM work:', str(e)[:150])
rep = json.load(open(f'{W}/sfm/sfm_report.json')); shutil.copy(f'{W}/sfm/sfm_report.json', O); push(f'{O}/sfm_report.json', 'sfm_report.json')
if rep['registered'] < 0.85 * rep['frames'] or rep['models'] > 1:
    say(f"WARNING: only {rep['registered']} of {rep['frames']} frames in the main model ({rep['models']} models): the capture broke "
        "apart (fast turns / blank walls); the model covers only the registered part")
assert rep['registered'] >= 20, 'fewer than 20 frames have cameras: nothing to train on'
DEPTH = '--depth-loss' if not rep.get('frames_without_points') else ''                     # its loader needs points in every frame
os.makedirs(f'{D}/sparse/0', exist_ok=True)
for x in ('cameras.bin', 'images.bin', 'points3D.bin'): shutil.copy(f'{W}/sfm/sfm/{x}', f'{D}/sparse/0/{x}')
# frames + cameras into the job's output NOW, in the layout REUSE reads (images/ + sparse/0): until 16 Nov they were copied
# only after training, so a run that died while training had to decode and solve again (sfm_work has no frames)
try: shutil.copytree(f'{D}/sparse', f'{O}/sparse', dirs_exist_ok=True); shutil.copytree(f'{D}/images', f'{O}/images', dirs_exist_ok=True)
except Exception as e: say('could not keep frames + cameras early:', str(e)[:150])
if not REUSE: R0 = O                                                                       # take(k) thins from the full set
if PREP_STOP:
    json.dump(dict(source=SOURCE, sfm=rep, frames=len(os.listdir(f'{O}/images')), full_size=len(os.listdir(f'{O}/images_full')) if os.path.isdir(f'{O}/images_full') else 0,
                   minutes=round((time.time() - T0) / 60), frames_min=frames_min, sfm_min=sfm_min, frame_note=globals().get('FRAME_NOTE') or {},
                   pick={k: v for k, v in (PICK or {}).items() if k != 'kept'} if not REUSE else None), open(f'{O}/prep.json', 'w'), indent=1)
    CLK.note(done=True, minutes=round((time.time() - T0) / 60)); say('PREP DONE', open(f'{O}/prep.json').read()); raise SystemExit(0)

# 3 splats: wait for the dependencies, reuse namma-prep's compiled gsplat if it matches (else it compiles, ~5 min)
dep_proc.wait(); sh(f'grep -v "^\\s*$" {W}/deps.log | tail -8')
if sh(FORK_OK) != 0:                                                                      # the trainer cannot read cameras without it: once more, then stop here
    say("the trainer's pycolmap fork is not installed: installing it again"); sh('pip uninstall -y -q pycolmap 2>/dev/null; ' + FORKS)
    sh(FORK_OK, check=True)
tgz = glob.glob(f'{INP}/**/gsplat_ext.tgz', recursive=True)
if tgz:
    sh(f'mkdir -p ~/.cache && tar xzf {tgz[0]} -C ~/.cache')
    sh('find $(python -c "import importlib.util, os; print(os.path.dirname(importlib.util.find_spec(\'gsplat\').origin))") -exec touch -d "2000-01-01" {} +')
sh(f'python {F}/gsplat_warm.py', check=True)                                              # compile once, before two GPUs load it
PP = '' if sh('python -c "import fused_ssim"') == 0 else f'{F}/fused_ssim_shim'           # pure-torch SSIM if the CUDA one failed
if PP: say('using the pure-torch SSIM shim')
tried = set()
for _ in range(6):                                                                         # import the trainer once; install what it lacks
    r = subprocess.run(f'cd {EX} && PYTHONPATH={PP}:$PYTHONPATH python -c "import simple_trainer, simple_trainer_2dgs"', shell=True, capture_output=True, text=True)
    if r.returncode == 0: say('simple_trainer imports ok'); break
    print(r.stderr[-1500:], flush=True); import re; m = re.search(r"No module named '([\w.]+)'", r.stderr)
    if not m: break
    pkg = {'cv2': 'opencv-python-headless', 'sklearn': 'scikit-learn', 'yaml': 'pyyaml', 'PIL': 'pillow'}.get(m.group(1).split('.')[0], m.group(1).split('.')[0])
    if pkg in tried or pkg == 'pycolmap': break                                             # installing it did not help; PyPI's pycolmap is not the trainer's
    tried.add(pkg); sh(f'pip -q install {pkg} 2>&1 | tail -1')
import room_prior                                                                       # floor/ceiling + needle prior (kind 'prior')
say('room prior patched in:', room_prior.patch(f'{EX}/simple_trainer.py'))
import geo_prior                                                                        # dense depth + normal guide (kind 'geo')
say('geo prior patched in:', geo_prior.patch(f'{EX}/simple_trainer.py'))
import budget_patch                                                                     # the trainer stops itself at NM_DEADLINE
TIMED = budget_patch.patch(f'{EX}/simple_trainer.py'); say('deadline stop patched in:', TIMED)
import fast_patch                                                                       # fast training (kinds fbg, thin<k>, res<s>_<f>, dense, cache)
FASTP = fast_patch.patch(f'{EX}/simple_trainer.py'); say('fast training patched in:', FASTP)
if WARM: assert FASTP and warm_start.patch(f'{EX}/simple_trainer.py'), 'the warm start could not be put into the trainer'; say('warm start patched in')
FBG = os.environ.get('FAST_DEPS') == '1' and sh('python -c "from fused_bilagrid import BilateralGrid, color_correct, slice, total_variation_loss"') == 0
if os.environ.get('FAST_DEPS') == '1': say('fused colour grid:', 'installed' if FBG else 'NOT installed (the plain grid is used)')
import ppisp_patch                                                                      # kind 'ppisp' (11 Dec): PPISP instead of the colour grid
PPISP_ON = False
if 'ppisp' in (os.environ.get('VARIANTS') or '') + (os.environ.get('FAST_KIND') or '') + (os.environ.get('BENCH') or ''):
    sh(f'TORCH_CUDA_ARCH_LIST={ARCH} pip install -q --no-build-isolation "{ppisp_patch.PIP}" 2>&1 | tail -3')   # compiles one CUDA kernel
    PPISP_ON = sh('python -c "from ppisp import PPISP, PPISPConfig"') == 0 and bool(ppisp_patch.patch(f'{EX}/simple_trainer.py'))
    say('PPISP (camera model instead of the colour grid):', 'installed and patched in' if PPISP_ON else 'NOT available (the colour grid is used)')
fast_patch.PPISP_OK = PPISP_ON
SPEED = os.environ.get('SPEED') == '1'; DENSE_NPZ = None; BENCH_OUT = {}; TIMES = {}      # SPEED: the speed check (v3/SPEED.json)
if FAST and 'VARIANTS' not in os.environ:        # the fast recipe as the only model: it is done before a preview would be
    VARIANTS = [['full', int(os.environ.get('FAST_STEPS', 15000)), int(os.environ.get('FAST_CAP', 1_000_000)), os.environ.get('FAST_KIND', 'fbg+res0.5_0.6+dense')]]
if FAST and os.environ.get('FAST_SPV'):          # 11 Dec: steps per training view, not one number for every size (judge 3: 28,000
    _views = rep['registered'] - rep['registered'] // 8   # steps gave the switch room 77 per view, the house only 35.6). Every 8th is held out
    VARIANTS = [[v[0], max(v[1], int(float(os.environ['FAST_SPV']) * _views))] + list(v[2:]) if v[0] in ('full', 'challenger', 'base') else v for v in VARIANTS]
    say('steps per training view', os.environ['FAST_SPV'], 'x', _views, 'views ->', [v[:2] for v in VARIANTS])
if any(len(v) > 3 and 'geo' in v[3] for v in VARIANTS):                                  # DA3 depth per frame, before training
    sh(f'cd {EX} && PYTHONPATH={EX}:{F}:$PYTHONPATH python {F}/geo_prior.py {D} {W}/geo 2>&1 | grep -v "it/s" | tail -15')
    if os.path.exists(f'{W}/geo/geo_report.json'): shutil.copy(f'{W}/geo/geo_report.json', O); push(f'{O}/geo_report.json', 'geo_report.json')
    sh('nvidia-smi --query-gpu=memory.used --format=csv')
import torch
NGPU = torch.cuda.device_count(); say('GPUs:', NGPU)

if os.environ.get('PERFGS'):                     # 12 Dec: EA's PERF-GS on the same frames and cameras (final/perfgs_run.py)
    import perfgs_run; _pr = perfgs_run.run(D, O, W, say, push)
    if os.environ.get('PERFGS_ONLY', '1') == '1': say('PERF-GS test done:', _pr.get('result')); raise SystemExit(0)

if PREP_ONLY:                                    # plan of 30 Oct: prove a whole-house run fits before any splat training (final/precheck.py)
    tim = dict(frames=n, frames_planned=NFRAMES, video_frames=VTOT, frames_min=frames_min, sfm_min=sfm_min,
               hours_before_precheck=round((time.time() - T0) / 3600, 3))
    sh(f"cd {EX} && PYTHONPATH={EX}:{F}:$PYTHONPATH python {F}/precheck.py {EX} {D} {W} {O} '{json.dumps(tim)}' {PP}")
    shutil.copytree(f'{D}/sparse', f'{O}/sparse', dirs_exist_ok=True); shutil.copytree(f'{D}/images', f'{O}/images', dirs_exist_ok=True)
    for b in glob.glob(f'{W}/bench_*.log'): shutil.copy(b, O)
    for f in ('precheck.json', 'rooms.json', 'rooms.png', 'chunks.json'):
        if os.path.exists(f'{O}/{f}'): push(f'{O}/{f}', f)
    assert os.path.exists(f'{O}/precheck.json'), 'pre-check failed (see its log above)'
    say('PRE-CHECK DONE', json.load(open(f'{O}/precheck.json')).get('decision')); raise SystemExit(0)

if FASTP and (any(len(v) > 3 and 'dense' in v[3] for v in VARIANTS) or os.environ.get('DENSE') == '1'):   # dense start points, once
    t_d = time.time()
    sh(f"cd {EX} && PYTHONPATH={EX}:{F}:$PYTHONPATH python {F}/dense_init.py {D} {W}/dense {int(os.environ.get('DENSE_EVERY', 4))} 2>&1 | grep -v 'it/s' | tail -12")
    if os.path.exists(f'{W}/dense/dense.npz'):
        DENSE_NPZ = f'{W}/dense/dense.npz'; shutil.copy(f'{W}/dense/dense_report.json', O); push(f'{O}/dense_report.json', 'dense_report.json')
    else: say('dense start: no points were made, variants that ask for them start sparse')
    CLK.mark('dense start', t_d, ok=bool(DENSE_NPZ))

if SPEED and FASTP:                              # speed per step of each change alone (precheck.bench: 700 steps, splats grown to
    import math, threading, precheck             # the cap by step 500, s/step over the last 200), two at a time on the two T4s
    precheck.setup(EX, D, W, O, {}, PP); precheck.DEPTH = DEPTH; t_b = time.time()
    def bench_one(b, gpu):
        name, kind, cap = b; two = '2gpu' in kind
        fr = fast_patch.recipe(kind, 30000, FBG, DENSE_NPZ) or dict(env='', flags='', grid='--use-bilateral-grid', notes=[])
        extra = fr['flags'] + (' --packed' if two or 'packed' in kind else '') + (' --visible-adam' if 'vadam' in kind else '')
        try: r = precheck.bench(name, '0,1' if two else str(gpu), math.ceil(cap / 2) if two else cap, extra, env=fr['env'], grid=fr['grid'])
        except Exception as e: r = dict(ok=False, exit=repr(e)[:200])
        r.update(kind=kind, cap=cap, notes=fr['notes'], gpu='0,1' if two else gpu); BENCH_OUT[name] = r
    todo = [b for b in json.loads(os.environ.get('BENCH', '[]')) if '2gpu' not in b[1]]
    while todo:
        batch, todo = todo[:max(1, min(NGPU, 2))], todo[max(1, min(NGPU, 2)):]
        ths = [threading.Thread(target=bench_one, args=(b, g)) for g, b in enumerate(batch)]
        [t.start() for t in ths]; [t.join() for t in ths]
    for b in [b for b in json.loads(os.environ.get('BENCH', '[]')) if '2gpu' in b[1]]:
        if NGPU >= 2: bench_one(b, 0)
    json.dump(BENCH_OUT, open(f'{O}/speed_bench.json', 'w'), indent=1); push(f'{O}/speed_bench.json', 'speed_bench.json')
    for b in glob.glob(f'{W}/bench_*.log'): shutil.copy(b, O)
    CLK.mark('speed checks', t_b, n=len(BENCH_OUT)); say('SPEED CHECKS', json.dumps({k: v.get('s_per_step') for k, v in BENCH_OUT.items()}))

SPS = {}                                                                                   # model name -> predicted s/step
if os.environ.get('AUTO_STEPS') == '1':     # run 4's recipe for any size (~83.6 steps per training view, 1.5 M splats per 37 m2)
    # if it fits the session; else the best rung of budget.fit's ladder that does. Until 16 Nov a video that did not fit ended
    # here with NO-GO and nothing trained, after decode, cameras and the dry run had been paid for.
    import precheck, rooms, cv2
    precheck.setup(EX, D, W, O, {}, PP); precheck.DEPTH = DEPTH; t_plan = time.time()
    nm, C_, R_, P_, ob_ = rooms.load(f'{D}/sparse/0'); area = sum(r_['area_m2'] for r_ in rooms.split(nm, C_, R_, P_, ob_)[1])
    im0 = cv2.imread(sorted(glob.glob(f'{D}/images/*.jpg'))[0]); long0 = int(max(im0.shape[:2])); cap = budget.cap_for(area)
    dry = precheck.bench('dryrun', '0', cap)
    for _ in range(2):                                                                      # too much memory: fewer splats set it
        if not dry['ok'] or max(dry['peak_mem_gb'].values() or [0]) <= budget.MEM_GB: break
        cap = int(cap * 0.7); say('dry run peak memory over', budget.MEM_GB, 'GB: splat cap ->', cap); dry = precheck.bench('dryrun', '0', cap)
    if not dry['ok']: raise SystemExit(f"trainer dry run failed (exit {dry['exit']}, see bench_dryrun.log): nothing trained")
    sps0 = dry['s_per_step'] or 0.3                                                         # no speed read: a slow guess; the trainer's
    left = CLK.train_left_h(mesh=MESH)                                                      # own deadline is the safety either way
    plan = budget.fit(rep['registered'], area, long0, sps0, left, cap); dry2 = None
    if plan['thin'] > 1:
        rep = take(rep.get('thin', 1) * plan['thin']); n = rep['frames']; DEPTH = '--depth-loss' if not rep.get('frames_without_points') else ''; precheck.DEPTH = DEPTH
        for x in ('cameras.bin', 'images.bin', 'points3D.bin'): shutil.copy(f'{W}/sfm/sfm/{x}', f'{D}/sparse/0/{x}')
    if plan['long'] < long0: say('frames resized to', plan['long'], 'px:', frames.resize_dir(f'{D}/images', plan['long']))
    if plan['long'] < long0 or plan['thin'] > 1:                                            # another size: measure it, do not trust the scaling
        dry2 = precheck.bench('dryrun2', '0', plan['cap'])
        if dry2['ok'] and dry2['s_per_step']:
            plan['s_per_step'] = dry2['s_per_step']; left = CLK.train_left_h(mesh=MESH)
            fits = int(left * 3600 / budget.MARGIN / dry2['s_per_step'])
            if fits < plan['steps']: say(f"measured {dry2['s_per_step']} s/step: {fits} of {plan['steps']} steps fit"); plan['steps'] = max(500, fits)
            plan['hours'] = round(plan['steps'] * dry2['s_per_step'] * budget.MARGIN / 3600, 2)
    steps, cap = plan['steps'], plan['cap']; SPS['full'] = plan['s_per_step']
    say(f"PLAN: {n} frames, {plan['views']} train views, {area:.1f} m2, {long0} -> {plan['long']} px, cap {cap}, {steps} steps, "
        f"{plan['s_per_step']} s/step, peak {dry['peak_mem_gb']} GB -> {plan['hours']:.1f} h of {left:.1f} h for training: {plan['why']}")
    json.dump(dict(frames=n, train_views=plan['views'], area_m2=round(area, 1), cap=cap, steps=steps, dry=dry, dry2=dry2, hours=plan['hours'],
                   left=round(left, 2), plan=plan), open(f'{O}/go_nogo.json', 'w'), indent=1)       # the name older tools read
    CLK.mark('plan', t_plan, plan=plan, dry_s_per_step=dry['s_per_step'], peak_mem_gb=dry['peak_mem_gb']); push(f'{O}/budget.json', 'budget.json')
    VARIANTS = [['full', steps, cap]]
    if NGPU >= 2 and plan['kind'] == 'full':                                                # the other T4: a look at the room ~30 min in,
        VARIANTS.append(['preview', min(PREVIEW, steps), min(cap, CAP_PREVIEW)])            # then (CHALLENGER=<kind>) one alternative
        ch = os.environ.get('CHALLENGER', '')                                               # recipe, kept only if it scores better
        if ch: VARIANTS.append(['challenger', steps, cap, ch]); SPS['challenger'] = plan['s_per_step']
    say('training', VARIANTS)

if FASTP and os.environ.get('FIT_H') and not SPEED:   # 15 Dec, a rented card and frames of another size (whole 4K photos): the full
    # model's splat cap and step count from a 700-step dry run of its own recipe on its own frames, instead of the T4's fixed numbers.
    # Too much memory: fewer splats. Too slow for the hours given (FIT_H): fewer steps, with every schedule still run to its end.
    import precheck; t_fit = time.time()
    v0 = next(v for v in VARIANTS if v[0] == 'full'); kind0 = v0[3] if len(v0) > 3 else 'gs'; cap0 = v0[2]; dry0 = None
    fr0 = fast_patch.recipe(kind0, v0[1], FBG, DENSE_NPZ, DFULL if os.path.isdir(f'{DFULL}/images') else None) or dict(env='', flags='', grid='--use-bilateral-grid', data=None)
    precheck.setup(EX, fr0.get('data') or D, W, O, {}, PP); precheck.DEPTH = DEPTH
    try: gb = float(subprocess.run('nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits', shell=True, capture_output=True, text=True).stdout.split()[0]) / 1024
    except Exception: gb = 15.0
    for _ in range(4):
        dry0 = precheck.bench('fit', '0', cap0, fr0['flags'], env=fr0['env'] + (' ROOM_PRIOR=1' if 'prior' in kind0 else ''), grid=fr0['grid'])
        pk = max(dry0['peak_mem_gb'].values() or [0])
        if dry0['ok'] and pk <= 0.86 * gb: break
        say(f"fit: {cap0} splats " + (f"peak {pk} GB of {gb:.0f}" if dry0['ok'] else f"failed (exit {dry0['exit']})") + ': fewer splats'); cap0 = int(cap0 * 0.75)
    if not dry0['ok']: raise SystemExit(f"trainer dry run failed even with {cap0} splats (see bench_fit.log): nothing trained")
    sps0 = dry0['s_per_step'] or 0.3; fits = int(float(os.environ['FIT_H']) * 3600 / budget.MARGIN / sps0); want = v0[1]; steps0 = max(7000, min(want, fits))
    say(f"FIT: {cap0} splats (asked {v0[2]}), peak {max(dry0['peak_mem_gb'].values() or [0])} GB of {gb:.0f}, {sps0} s/step -> {steps0} steps"
        + (f" (asked {want}: only {fits} fit {os.environ['FIT_H']} h; the schedules are shortened to match, not cut)" if steps0 < want else f" in about {steps0 * sps0 / 3600:.1f} h"))
    VARIANTS = [[v[0], steps0, cap0] + list(v[3:]) if v[0] == 'full' else v for v in VARIANTS]; SPS['full'] = sps0
    json.dump(dict(asked=dict(steps=want, cap=v0[2]), steps=steps0, cap=cap0, s_per_step=sps0, dry=dry0, gpu_gb=round(gb, 1), fit_h=float(os.environ['FIT_H']),
                   data=fr0.get('data') or D), open(f'{O}/fit.json', 'w'), indent=1); push(f'{O}/fit.json', 'fit.json'); CLK.mark('fit', t_fit, steps=steps0, cap=cap0, s_per_step=sps0)

TRAIN_END = CLK.train_deadline(mesh=MESH)                                                  # trainers stop themselves here (NM_DEADLINE)

def start(name, steps, cap, gpu, kind='gs'):
    res = f'{W}/{name}'
    if kind == '2dgs':                                                                    # geometry model: flat surfels
        cmd = (f'cd {EX} && CUDA_VISIBLE_DEVICES={gpu} PYTHONPATH={PP}:$PYTHONPATH python simple_trainer_2dgs.py --data-dir {D} --data-factor 1 '
               f'--result-dir {res} --max-steps {steps} --eval-steps {steps} --save-steps {steps} --disable-viewer --normal-loss --dist-loss {DEPTH}')
    else:                                                                                  # 3DGS (+ room prior / pose refinement)
        env = ('ROOM_PRIOR=1 ' if 'prior' in kind else '') + (f'GEO_PRIOR=1 GEO_DIR={W}/geo ' if 'geo' in kind else '')
        pr = f'{env}PYTHONPATH={F}:' if env else 'PYTHONPATH='                              # kinds: gs, prior, pose, geo and + of them
        po = ' --pose-opt' if 'pose' in kind else ''                                           # refine the SfM cameras while training
        ss = ' '.join(str(x) for x in budget.save_steps(steps, SPS.get(name, 0.2)))            # a checkpoint about every 20 min
        # MCMC refreshes splats until step 25k whatever the length: keep run 4's share (25k of 30k) on longer runs (the house's
        # 71.8k steps ran 47k without a refresh). Shorter runs keep the stock setting they were measured with.
        rs = f' --strategy.refine-stop-iter {budget.refine_stop(steps)}' if steps > 30000 else ''
        fr = fast_patch.recipe(kind, steps, FBG, DENSE_NPZ, DFULL if os.path.isdir(f'{DFULL}/images') else None) if FASTP else None
        cmd = (f'cd {EX} && NM_DEADLINE={TRAIN_END:.0f} CUDA_VISIBLE_DEVICES={gpu} {pr}{PP}:$PYTHONPATH python simple_trainer.py mcmc --data-dir {D} '
               f'--data-factor 1 --result-dir {res} --max-steps {steps} --eval-steps {steps} --save-steps {ss} --ply-steps {steps} --save-ply '
               f'--disable-viewer --use-bilateral-grid {DEPTH} --strategy.cap-max {cap}{po}{rs}')
        if fr:                                 # fast recipe: gsplat's 30k-step schedules (colour detail, splat refresh, eval, save)
            N = fast_patch.NOMINAL             # shrunk together to `steps` by --steps-scaler; one save at the end (short runs)
            _ply = next((x.split('=', 1)[1].replace(',', ' ') for x in fr['env'].split(' ') if x.startswith('NM_PLY_STEPS=')), N)
            cmd = (f'cd {EX} && PYTHONUNBUFFERED=1 NM_DEADLINE={TRAIN_END:.0f} {fr["env"]} CUDA_VISIBLE_DEVICES={gpu} {pr}{PP}:$PYTHONPATH python simple_trainer.py mcmc --data-dir {fr.get("data") or D} '   # (unbuffered: the splat counts reach the log as they happen)
                   f'--data-factor 1 --result-dir {res} --max-steps {N} --eval-steps {N} --save-steps {N} --ply-steps {_ply} --save-ply '
                   f'--steps-scaler {fr["scaler"]:.8f} --disable-viewer {fr["grid"]} {DEPTH} --strategy.cap-max {cap}{po} {fr["flags"]}' + (' --disable-video' if SPEED or FAST else ''))   # no fly-through video
            if fr['notes']: say(name, 'recipe notes:', fr['notes'])
    say(cmd); return dict(name=name, gpu=gpu, res=res, kind=kind, t=time.time(), steps=steps, snap=-1,
                          p=subprocess.Popen(cmd, shell=True, executable='/bin/bash', stdout=open(f'{res}.log', 'w'), stderr=subprocess.STDOUT,
                                             start_new_session=True))                      # its own group: stop() ends the python too

def progress(j):
    try: return [x for x in open(j['res'] + '.log', errors='ignore').read()[-3000:].replace('\r', '\n').split('\n') if x.strip()][-1][:150]
    except Exception: return ''

def ckpts(j): return sorted(glob.glob(f"{j['res']}/ckpts/ckpt_*_rank0.pt"), key=lambda f: int(f.split('_')[-2]))

def snapshot(j):
    """The newest checkpoint as a small .splat in the job's output and on HF (snapshot/<model>.splat), older checkpoints
    deleted (350 MB - 1 GB each): if the session dies, the room as trained so far is still there."""
    if j['kind'] == '2dgs': return
    c = [f for f in ckpts(j) if time.time() - os.path.getmtime(f) > 20]                    # not one still being written
    if not c: return
    step = int(c[-1].split('_')[-2])
    if step <= j['snap'] or step >= j['steps'] - 1: return                                  # the last one is finish()'s
    try:
        os.makedirs(f'{O}/snapshot', exist_ok=True); dst = f"{O}/snapshot/{j['name']}.splat"; k = budget.ckpt_to_splat(c[-1], dst)
        json.dump(dict(step=step + 1, of=j['steps'], splats=k, minutes=round((time.time() - j['t']) / 60)), open(f"{O}/snapshot/{j['name']}.json", 'w'))
        say(f"snapshot {j['name']}: step {step + 1} of {j['steps']}, {k} splats"); push(dst, f"snapshot/{j['name']}.splat")
        push(f"{O}/snapshot/{j['name']}.json", f"snapshot/{j['name']}.json")
        for f in c[:-1]: os.remove(f)
    except Exception as e: say('snapshot failed:', str(e)[:150])
    j['snap'] = step

def stop(j, why):
    """A trainer that is still running 10 min after its deadline (the patch did not apply, or it hangs): end it. finish()
    then builds the model from its newest checkpoint."""
    import signal
    say(f"stopping {j['name']}: {why}"); j['stopped'] = why
    try: os.killpg(os.getpgid(j['p'].pid), signal.SIGTERM); j['p'].wait(timeout=60)
    except Exception:
        try: os.killpg(os.getpgid(j['p'].pid), signal.SIGKILL); j['p'].wait(timeout=30)
        except Exception as e: say('could not stop it:', str(e)[:100])

def salvage(j):
    """A trainer that ended without its .ply (stopped, crashed, out of memory late): the .ply from its newest checkpoint,
    so QA, the tour and the mesh still get a model. Its held-out numbers are missing (the trainer's own eval did not run)."""
    if j['kind'] == '2dgs' or glob.glob(f"{j['res']}/ply/point_cloud_*.ply"): return
    c = ckpts(j)
    if not c: return
    try:
        step = int(c[-1].split('_')[-2]); os.makedirs(f"{j['res']}/ply", exist_ok=True)
        k = budget.ckpt_to_ply(c[-1], f"{j['res']}/ply/point_cloud_{step}.ply"); j['salvaged'] = step + 1
        say(f"{j['name']}: no .ply from the trainer; built from the checkpoint of step {step + 1} ({k} splats)")
    except Exception as e: say('salvage failed:', str(e)[:150])

def finish(j):
    out = f"{O}/{j['name']}"; os.makedirs(out, exist_ok=True)
    lines = open(j['res'] + '.log', errors='ignore').read().replace('\r', '\n').split('\n')
    keep = [x for x in lines if x.strip() and '%|' not in x]                              # drop the progress bar
    open(f'{out}/train.log', 'w').write('\n'.join(keep)); print('\n'.join(keep[-25:]), flush=True)
    say(f"{j['name']} exit {j['p'].returncode} after {(time.time() - j['t']) / 60:.0f} min"); salvage(j)
    early = [x for x in keep if 'NM_DEADLINE reached' in x]
    CLK.mark('train ' + j['name'], j['t'], steps=j['steps'], exit=j['p'].returncode, stopped_early=(early[-1][:90] if early else j.get('stopped')),
             salvaged_step=j.get('salvaged'), predicted_s_per_step=SPS.get(j['name']))
    if j['kind'] == '2dgs':                                                              # its mesh is made at the end (needs full's level)
        st = sorted(glob.glob(f"{j['res']}/stats/val_step*.json"))
        if st: m = json.load(open(st[-1])); json.dump({k: round(v, 3) for k, v in m.items() if isinstance(v, float)}, open(f'{out}/metrics.json', 'w'))
    else: sh(f"cd {EX} && {('QA_FULL=' + DFULL + ' ') if os.path.isdir(DFULL + '/images') else ''}CUDA_VISIBLE_DEVICES={j['gpu']} python {F}/v3_qa.py {EX} {D} {j['res']} {out}")
    st_ = sorted(glob.glob(f"{j['res']}/stats/train_step*_rank0.json"))                     # the trainer's own clock: training only,
    try: tr = json.load(open(st_[-1])) if st_ else {}                                       # without loading, eval and the fly-through
    except Exception: tr = {}
    TIMES[j['name']] = dict(kind=j['kind'], steps=j['steps'], train_min=round(tr['ellipse_time'] / 60, 2) if tr.get('ellipse_time') else None,
                            wall_min=round((time.time() - j['t']) / 60, 1), splats=tr.get('num_GS'), train_mem_gb=round(tr['mem'], 2) if tr.get('mem') else None)
    if SPEED and os.path.exists(f'{out}/model.ply'): os.remove(f'{out}/model.ply')          # the speed check keeps the small .splat only
    v = sorted(glob.glob(f"{j['res']}/videos/traj_*.mp4"))
    if v: shutil.copy(v[-1], f'{out}/walkthrough.mp4')
    push(out, j['name'])

queue = [tuple(v) for v in VARIANTS]; free = list(range(max(1, min(NGPU, 2))))           # GPUs not training right now
running = [start(*v[:3], free.pop(0), *v[3:]) for v in [queue.pop(0) for _ in range(min(len(queue), len(free)))]]
last = time.time()
while running:
    time.sleep(30)
    for j in [j for j in running if j['p'].poll() is not None]:
        running.remove(j); finish(j)
        if queue and time.time() < TRAIN_END - 900: v = queue.pop(0); running.append(start(*v[:3], j['gpu'], *v[3:]))
        elif queue: say('not started (under 15 min to the training deadline):', [v[0] for v in queue]); queue.clear()
    for j in running:
        snapshot(j)
        if time.time() > TRAIN_END + 600: stop(j, 'still training 10 min after its deadline')
    if time.time() - last > 300: last = time.time(); [say(j['name'], progress(j), f'| {CLK.left_h():.1f} h left') for j in running]

S = {n: json.load(open(f'{O}/{n}/metrics.json')) for n in [v[0] for v in VARIANTS] if os.path.exists(f'{O}/{n}/metrics.json')}
for n_ in list(S):                               # 11 Dec: how many splats the trainer threw away and re-placed at its last refresh.
    try:                                         # Healthy runs: under 1 % (run 4's preview 0.7 %). Run 4's 2 M splat model: 42 %,
        import re                                # and it scored 2.3 dB below the preview: more splats than the pictures could hold.
        moved = re.findall(r'Relocated (\d+) GSs', open(f'{O}/{n_}/train.log', errors='ignore').read())
        if moved and S[n_].get('splats'):
            S[n_]['churn'] = round(int(moved[-1]) / S[n_]['splats'], 3)
            if S[n_]['churn'] > 0.05: say(f"WARNING {n_}: {S[n_]['churn']:.0%} of the splats were re-placed at the last refresh: the splat cap is too high for these frames")
    except Exception as e: say('churn not read:', type(e).__name__, str(e)[:100])
if TIMES:                                        # minutes of pure training per model, beside its held-out scores
    keys = ('heldout_psnr_exposure_fair', 'heldout_ssim_exposure_fair', 'heldout_psnr', 'heldout_ssim', 'heldout_lpips', 'needle_fraction', 'pass',
            'fullsize_psnr_raw', 'fullsize_detail_psnr_raw', 'heldout_psnr_1280_raw')
    runs = {n: dict(t, **{k: S.get(n, {}).get(k) for k in keys}) for n, t in TIMES.items()}
    json.dump(dict(frames=len(os.listdir(f'{D}/images')), fused_grid=FBG, dense=bool(DENSE_NPZ), bench=BENCH_OUT, runs=runs,
                   reference=os.environ.get('SPEED_REF', '')), open(f'{O}/speed_report.json', 'w'), indent=1)
    push(f'{O}/speed_report.json', 'speed_report.json'); say('SPEED REPORT', json.dumps(runs))
BEST = 'full'                                    # CHALLENGER: the alternative replaces full only if it is clearly better on the
q = lambda m: (m.get('heldout_psnr') or 0, -(m.get('heldout_lpips') or 9))   # 11 Dec: the plain score, the picture the tour shows
# (the exposure-fair score ranked a PPISP model at 27.28 dB that shows 20.76 dB in the tour)
for alt in ('challenger', 'preview'):            # held-out frames (exposure-fair PSNR + 0.2 dB, LPIPS not worse); both stay on HF.
    if alt not in S or 'full' not in S or BEST != 'full': continue     # 11 Dec: the preview too. Timing run 4's 2 M splat model
    a, b = q(S['full']), q(S[alt]); win = b[0] >= a[0] + 0.2 and b[1] >= a[1]   # scored 23.73 dB, its 1 M splat preview 26.02, and
    vf, va = S['full'].get('view_colour_rms'), S[alt].get('view_colour_rms')     # 15 Dec: run 19's grid-free model won on the score
    if win and vf and va and va > 1.25 * vf:                                       # and showed sheen and blotches off the filmed path
        win = False; say(f'{alt}: colour changes with the viewing angle {va} vs full {vf} (> 1.25x): blotches off the path, full stays')
    say(f"{alt}: {b[0]} dB vs full {a[0]} dB ->", 'it replaces full' if win else 'full stays')   # the tour was built from the worse one
    S[alt + '_won'] = bool(win)
    if win:
        os.rename(f'{O}/full', f'{O}/full_base'); os.rename(f'{O}/{alt}', f'{O}/full'); BEST = alt
        S['full_base'], S['full'] = S['full'], S.pop(alt)
# the world the splats were trained in (13 Dec, add a room): raw COLMAP -> splat world, from the frames + cameras actually
# trained on (D, maybe thinned); a later room of this building keeps it (final/norm_fix.py), whatever cameras it adds
try:
    sys.path.insert(0, EX); from datasets.colmap import Parser as _P; import norm_fix
    if not os.path.exists(f'{O}/norm.json'): norm_fix.save(O, _P(D, factor=1, normalize=True, test_every=8).transform); say('norm.json written')
except Exception as e: say('norm.json not written:', str(e)[:150])
# what still fits before the deadline: QA is done; the mesh on the finest grid its predicted time allows (budget.mesh_minutes),
# after the object layer's share if that was asked for (else the tour walks on the room box, make_tour.room_collision)
NIMG = len(os.listdir(f'{D}/images'))
MCAM = min(NIMG, int(os.environ.get('MESH_CAMS') or NIMG))                                # cameras the mesh looks through (mesh_tsdf MESH_CAMS)
TL = budget.tail(CLK.left_h() * 60, mesh=MESH, objects=os.environ.get('OBJECTS') == '1', frames=MCAM, voxels=int(os.environ.get('MESH_VOXELS', 512)))
say(f'{CLK.left_h() * 60:.0f} min left, {NIMG} frames ->', TL)
# the mould: a solid mesh in the same coordinates as full/model.splat, from the 2DGS model if one was trained, else the full model
geo = next(([v[0], '2dgs'] for v in VARIANTS if len(v) > 3 and v[3] == '2dgs'), [BEST, '3dgs'])
def do_mesh():
    t_mesh = time.time()
    sh(f"cd {EX} && timeout -k 30 {int(TL['mesh_timeout_min'] * 60)} python {F}/mesh_tsdf.py {EX} {D} {W}/{geo[0]} {O}/mesh {O}/full/level.json {geo[1]} {TL['mesh_voxels']}")
    if os.path.exists(f'{O}/mesh/mesh.json'): S['mesh'] = json.load(open(f'{O}/mesh/mesh.json'))
    CLK.mark('mesh', t_mesh, ok='mesh' in S, voxels=TL['mesh_voxels'], cameras=MCAM, limit_min=TL['mesh_timeout_min'], predicted_min=round(budget.mesh_minutes(MCAM, TL['mesh_voxels']), 1))
MESH_TH = None                                   # FAST with two T4s: the mesh runs on GPU 0 while the object layer runs on GPU 1
if os.path.isdir(f'{W}/{geo[0]}/ckpts') and TL['mesh']:
    if FAST and NGPU >= 2 and TL['objects']:
        import threading; MESH_TH = threading.Thread(target=do_mesh); MESH_TH.start()
    else: do_mesh()
elif MESH: say('mesh skipped: not enough time left (the tour uses the room box for walking)'); CLK.note(mesh_skipped=True)
# the object layer + the search index for the tour's "find anything" (final/objects3d.py, ai_find.region_index; 14.5 min on a
# T4, 27 Oct), only with OBJECTS=1 and 33 min still left, with a time limit, and never failing the run: the tour works without
if os.environ.get('OBJECTS') == '1' and os.path.exists(f'{O}/full/model.ply') and os.path.exists(f'{O}/full/level.json'):
    if budget.tail(CLK.left_h() * 60, mesh=False, objects=True)['objects']:
        t_ob = time.time(); lim = int((min(budget.TAIL_MIN['objects'] + 15, CLK.left_h() * 60 - budget.TAIL_MIN['base'])) * 60); OB = f'{W}/objects'
        sh(f'pip install -q -c {W}/pin.txt plyfile open3d scipy accelerate 2>&1 | tail -2; '
           f'SAM2_BUILD_CUDA=0 pip install -q -c {W}/pin.txt "git+https://github.com/facebookresearch/sam2.git" 2>&1 | tail -2')
        g_ob = 'CUDA_VISIBLE_DEVICES=1 ' if MESH_TH is not None else ''
        r_ob = sh(f"cd {EX} && {g_ob}PYTHONPATH={EX}:{F}:$PYTHONPATH timeout -k 30 {lim} python {F}/objects3d.py {D} {O}/full/model.ply {O}/full/level.json 0 {OB} "
                  f"{int(os.environ.get('OBJECT_FRAMES', 40))} 2>&1 | grep -v 'it/s' | tail -60")
        if os.path.exists(f'{OB}/objects.json'):                                            # not its tinted full/model.ply
            for x in ('objects.json', 'objects_sheet.jpg', 'regions.json', 'regions.f16'):
                if os.path.exists(f'{OB}/{x}'): shutil.copy(f'{OB}/{x}', f'{O}/{x}'); push(f'{O}/{x}', x)
            shutil.copytree(f'{OB}/crops', f'{O}/crops', dirs_exist_ok=True); S['objects'] = len(json.load(open(f'{O}/objects.json'))['objects'])
        CLK.mark('objects', t_ob, ok=os.path.exists(f'{O}/objects.json'), objects=S.get('objects'), regions=os.path.exists(f'{O}/regions.f16'))
    else: say('object layer skipped: under 33 min left'); CLK.note(objects_skipped=True)
if MESH_TH is not None: MESH_TH.join()
shutil.copytree(f'{D}/sparse', f'{O}/sparse', dirs_exist_ok=True)                        # cameras, so QA can be redone later
shutil.copytree(f'{D}/images', f'{O}/images', dirs_exist_ok=True)                        # frames, for the tour (cameras need them)
json.dump(dict(source=SOURCE, sfm=rep, models=S, minutes=round((time.time() - T0) / 60)), open(f'{O}/v3_summary.json', 'w'), indent=1)
push(f'{O}/v3_summary.json', 'v3_summary.json')
CLK.note(done=True, minutes=round((time.time() - T0) / 60)); push(f'{O}/budget.json', 'budget.json')
say(f'time: {CLK.elapsed_h():.2f} h used, {CLK.left_h():.2f} h before the deadline, {budget.HARD_H - CLK.elapsed_h():.2f} h before Kaggle stops the session')
say('V3 DONE', json.dumps(S)); sh(f'ls -la {O} {O}/*/ | head -40')
if os.environ.get('SITE_JOB') == '1':                                                       # started from the website: the tour is built and
    import site_tail                                                                        # published here, to the visitor's own account
    site_tail.run(W, O, D, EX, F, RUN, hf_token(), say, sh, S)
if 'full' not in S and not SPEED: raise SystemExit('V3 FAILED: no full model (see the trainer logs above)')
