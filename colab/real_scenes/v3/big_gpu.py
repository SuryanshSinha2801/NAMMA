"""GitHub runner's side of a run on a rented card (v3/modal_app.py), used by gh_run.py when the run's JSON has
"backend": "modal" (11 Dec).

  stage()  the run's inputs, exactly the Kaggle datasets gh_run.py would attach (and, for "reuse:", the earlier job's
           outputs), are downloaded here and laid out as /kaggle/input would be: <stage>/<dataset name>/...
  run()    they go to the Modal volume (/in/<run>), the job runs there, and its log streams into this job's log
  fetch()  the outputs (/out/<run>) come back into gh_run.py's out/ folder; the tour is then built and published here
           exactly as after a Kaggle job

The Kaggle and Hugging Face tokens stay on the runner: Modal only ever sees the video, the settings and run.py.
Secrets needed: MODAL_TOKEN_ID, MODAL_TOKEN_SECRET (the owner's Modal account)."""
import json, os, shutil, subprocess, sys

V = os.path.dirname(os.path.abspath(__file__))
VOLUME = 'namma-io'


def stage(datasets, reuse, kg, say=print, root='stage'):
    """Inputs laid out like /kaggle/input. `kg` is gh_run.py's Kaggle call. Returns the folder."""
    shutil.rmtree(root, ignore_errors=True); os.makedirs(root)
    for ds in datasets:
        dst = os.path.join(root, ds.split('/')[-1]); os.makedirs(dst)
        rc, o = kg('datasets', 'download', ds, '-p', dst, '--unzip', check=False)
        if rc: sys.exit(f'input {ds.split("/")[-1]} could not be fetched from Kaggle: {o[-300:]}')
        for z in [f for f in os.listdir(dst) if f.endswith('.zip')]: os.remove(os.path.join(dst, z))   # the archive, once unpacked
    if reuse:                                                            # an earlier job's frames + cameras (its Kaggle output)
        dst = os.path.join(root, reuse.split('/')[-1]); os.makedirs(dst)
        rc, o = kg('kernels', 'output', reuse, '-p', dst, '-o', '--page-size', '200', check=False)
        if rc or not os.path.exists(os.path.join(dst, 'sparse', '0', 'images.bin')):
            sys.exit(f'reuse: the earlier job {reuse.split("/")[-1]} has no frames + cameras to take: {o[-300:]}')
    n = sum(len(f) for _, _, f in os.walk(root)); gb = sum(os.path.getsize(os.path.join(d, x)) for d, _, f in os.walk(root) for x in f) / 1e9
    say(f'inputs staged: {sorted(os.listdir(root))}, {n} files, {gb:.2f} GB'); return root


def modal(*a, env=None, check=True, say=print):
    r = subprocess.run(['modal', *a], env=env)
    if check and r.returncode: sys.exit(f'modal {" ".join(a[:2])} failed with code {r.returncode}')
    return r.returncode


def settings(cfg):
    """The card, the time limit and the image, from the run's JSON, as modal_app.py reads them."""
    e = dict(os.environ, NAMMA_GPU=str(cfg.get('gpu', 'A100-80GB')), NAMMA_HOURS=str(cfg.get('hours', 8)))
    if cfg.get('image'): e['NAMMA_IMAGE'] = str(cfg['image'])
    return e


def run(cfg, env, datasets, reuse, name, kg, say=print):
    """Stage, upload, run. Returns 'complete' or 'error: ...' (the words gh_run.py reads from a Kaggle status)."""
    if not (os.environ.get('MODAL_TOKEN_ID') and os.environ.get('MODAL_TOKEN_SECRET')):
        sys.exit('add the repository secrets MODAL_TOKEN_ID and MODAL_TOKEN_SECRET (modal.com -> Settings -> API Tokens)')
    root = stage(datasets, reuse, kg, say); e = settings(cfg)
    modal('volume', 'create', '--version=2', VOLUME, check=False)        # v2 (Modal's advice); exists already after the first run: an error, ignored
    modal('volume', 'put', VOLUME, root, f'/in/{name}'); shutil.rmtree(root, ignore_errors=True)
    say(f"Modal job {name}: card {e['NAMMA_GPU']}, at most {e['NAMMA_HOURS']} h, settings {env}")
    rc = modal('run', '--detach', os.path.join(V, 'modal_app.py'), '--run', name, '--env-json', json.dumps(env),
               '--run-py', os.path.join(V, 'run.py'), env=e, check=False)
    return 'complete' if rc == 0 else f'error: the Modal job ended with code {rc}'


def fetch(name, out, say=print, keep_inputs=False):
    """The job's outputs into `out`. The staged inputs (the venue's video) are removed from Modal afterwards."""
    shutil.rmtree('modal_dl', ignore_errors=True); os.makedirs('modal_dl')   # must exist: modal 1.7.0 writes every file to one path otherwise
    modal('volume', 'get', VOLUME, f'/out/{name}', 'modal_dl', '--force', check=False)
    src = os.path.join('modal_dl', name) if os.path.isdir(os.path.join('modal_dl', name)) else 'modal_dl'
    os.makedirs(out, exist_ok=True); shutil.copytree(src, out, dirs_exist_ok=True); shutil.rmtree('modal_dl', ignore_errors=True)
    done = os.path.join(out, 'done.json'); say('Modal job:', json.load(open(done)) if os.path.exists(done) else 'no done.json (cut off before the end)')
    if not keep_inputs: modal('volume', 'rm', '-r', VOLUME, f'/in/{name}', check=False)
    if not os.path.exists(done): return False
    return json.load(open(done)).get('rc') == 0                         # the job's own exit code, not only `modal run`'s
