"""The same job as on Kaggle (v3/run.py), on a rented card at Modal (11 Dec, owner: "we will do modal first").

Why: a free T4 has 16 GB, so every run so far trained on frames shrunk to 1,280 to 1,440 px and a fixed 1.5 M splats, while
the capture guide films in 4K. A 40 to 80 GB card holds the full-size frames and 4 to 6 M splats (docs/ROUND3_LOG.md, 11 Dec).

How: the container is made to look like a Kaggle session, so run.py runs unchanged:
  /kaggle/input    -> the run's inputs on the Modal volume `namma-io` (/in/<run>; put there by v3/big_gpu.py on the
                      GitHub runner, so NO Kaggle or Hugging Face token ever reaches Modal)
  /kaggle/working  -> the run's outputs on the same volume (/out/<run>; fetched by big_gpu.py afterwards)
  /kaggle/temp     -> the container's own disk
The image is Kaggle's own GPU image by default (the pipeline's pins were all made against it). NAMMA_IMAGE=cuda builds a
plain CUDA image instead, should that one stop being public.

Started by big_gpu.py:  modal run --detach modal_app.py --run <name> --env-json '{...}' --run-py v3/run.py
Settings come from the environment of that command: NAMMA_GPU (A100-80GB), NAMMA_HOURS (8), NAMMA_IMAGE."""
import json, os, shutil, subprocess, sys, time

FIRST = 'import glob, json, os, shutil, subprocess, sys, time\n'      # run.py's first import line (gh_run.py uses the same anchor)
VOLUME, ROOT = 'namma-io', '/vol'
ARCHS = {'T4': '7.5', 'A10G': '8.6', 'A100': '8.0', 'A100-40GB': '8.0', 'A100-80GB': '8.0', 'L4': '8.9', 'L40S': '8.9',
         'H100': '9.0', 'H200': '9.0'}                                 # CUDA compute capability per card, for the kernels run.py compiles


def prelude(code, env):
    """run.py with this run's settings in front, exactly as gh_run.py prepares it for Kaggle."""
    assert FIRST in code, 'run.py no longer starts with the import line the settings are placed after'
    return code.replace(FIRST, FIRST + f'os.environ.update({json.dumps(env)})  # set by modal_app.py\n', 1)


def arch(gpu=''):
    """CUDA architecture of the card in this container ('8.0' for an A100). The GPU itself is asked first; the card's name is
    the fallback; '' leaves run.py on its default."""
    try:
        import torch
        if torch.cuda.is_available(): a, b = torch.cuda.get_device_capability(0); return f'{a}.{b}'
    except Exception: pass
    return ARCHS.get(str(gpu).split(':')[0].upper(), '')


def link(path, target):
    """`path` becomes a link to `target`, whatever was there (Kaggle's image ships empty /kaggle/input and /kaggle/working)."""
    os.makedirs(os.path.dirname(path), exist_ok=True); os.makedirs(target, exist_ok=True)
    if os.path.islink(path): os.unlink(path)
    elif os.path.isdir(path): shutil.rmtree(path)
    os.symlink(target, path)


def box(run, env, code, gpu='', root=ROOT, kaggle='/kaggle', python=sys.executable, call=subprocess.call, hours=None):
    """Run one job in this machine as if it were a Kaggle session. Returns run.py's exit code; done.json in the outputs says
    how it ended, so the collector can tell a finished run from one that was cut off."""
    out = f'{root}/out/{run}'; t0 = time.time()
    link(f'{kaggle}/input', f'{root}/in/{run}'); link(f'{kaggle}/working', out); os.makedirs(f'{kaggle}/temp', exist_ok=True)
    env = dict(env); a = env.get('CUDA_ARCH') or arch(gpu)
    if hours and 'DEADLINE_H' not in env: env['DEADLINE_H'] = str(round(max(0.5, float(hours) - 0.3), 2))   # run.py plans its stages in this
    if a: env['CUDA_ARCH'] = a
    open(f'{kaggle}/temp/run.py', 'w').write(prelude(code, env))
    print(f'[box] run {run}: card {gpu or "?"}, CUDA arch {a or "default"}, inputs {sorted(os.listdir(f"{kaggle}/input"))}', flush=True)
    rc = call([python, '-u', f'{kaggle}/temp/run.py'], cwd=f'{kaggle}/temp')
    json.dump(dict(rc=rc, minutes=round((time.time() - t0) / 60, 1), gpu=gpu, cuda_arch=a), open(f'{out}/done.json', 'w'))
    return rc


try: import modal
except ImportError: modal = None                                       # the functions above are tested without Modal installed

if modal is not None:
    GPU = os.environ.get('NAMMA_GPU', 'A100-80GB'); HOURS = float(os.environ.get('NAMMA_HOURS', 8))
    IMAGE = os.environ.get('NAMMA_IMAGE', 'gcr.io/kaggle-gpu-images/python:v174')   # pinned: latest changes without notice (v174 = 17 Nov 2026, Python 3.13, CUDA 13.0)
    if IMAGE == 'cuda':                                                # fallback: CUDA toolkit + the packages run.py expects to find
        image = (modal.Image.from_registry('nvidia/cuda:12.4.1-devel-ubuntu22.04', add_python='3.11')
                 .apt_install('git', 'ffmpeg', 'build-essential', 'libgl1', 'libglib2.0-0', 'curl')
                 .pip_install('torch==2.5.1', 'torchvision==0.20.1', index_url='https://download.pytorch.org/whl/cu124')
                 .pip_install('numpy<2', 'opencv-python-headless', 'scipy', 'pillow', 'huggingface_hub', 'pandas', 'matplotlib',
                              'scikit-learn', 'scikit-image', 'tqdm', 'requests', 'uv', 'transformers', 'accelerate', 'open3d'))
    else:
        image = modal.Image.from_registry(IMAGE).entrypoint([])        # Kaggle's own image: the environment the pipeline is proven in
    app = modal.App('namma-big')
    vol = modal.Volume.from_name(VOLUME, create_if_missing=True)

    @app.function(image=image, gpu=GPU, timeout=int(HOURS * 3600), volumes={ROOT: vol}, cpu=12.0, memory=65536)
    def train(run: str, env: dict, code: str, gpu: str = '') -> int:
        try: return box(run, env, code, gpu, hours=HOURS)                # run.py's own clock ends before Modal's limit
        finally: vol.commit()                                          # the outputs so far are kept even if the job failed

    @app.local_entrypoint()
    def main(run: str, env_json: str = '{}', run_py: str = ''):
        code = open(run_py or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'run.py')).read()
        rc = train.remote(run, json.loads(env_json), code, GPU)
        print(f'[modal] run {run} ended with code {rc}', flush=True)
        if rc: raise RuntimeError(f'run.py ended with exit code {rc}')   # modal run turns only an exception into a failed exit
