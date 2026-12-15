"""Depth Anything 3 and NVIDIA Fixer for final/rent_fix.py, each in its own Python environment (found by rentfix-smoke, 15 Dec: in one
environment they change numpy, huggingface_hub and moviepy under each other and under torchmetrics). The environments see the
machine's torch and gsplat. Called with the environment's own python, its bin folder first in PATH:
  fix_workers.py depth <list.json of photo paths> <out dir>      writes 00000.npy ... (raw depth, the model's own scale)
  fix_workers.py fixer-setup <work dir> | fixer <work dir> <shim dir>      then one "in.png<TAB>out.png" per line on stdin, "OK" back"""
import json, os, subprocess, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
DEV = os.environ.get('NM_DEV', 'cuda')


def env(name, root):
    """Make (once) an environment that sees the machine's packages; returns (python, environment variables)."""
    v = f'{root}/env_{name}'
    if not os.path.exists(f'{v}/bin/python'): subprocess.run(f'{sys.executable} -m pip install -q virtualenv && {sys.executable} -m virtualenv -q --system-site-packages {v}', shell=True, check=True)
    return f'{v}/bin/python', {**os.environ, 'PATH': f'{v}/bin:' + os.environ['PATH'], 'VIRTUAL_ENV': v}


def depth(lst, out):
    import torch
    sh = lambda c: subprocess.call(c, shell=True)
    sh('pip -q install --no-deps --ignore-requires-python "git+https://github.com/ByteDance-Seed/Depth-Anything-3.git"; pip -q install "numpy<2" "moviepy==1.0.3" '
       '"opencv-python-headless<4.12" einops omegaconf huggingface_hub safetensors pillow imageio plyfile trimesh scipy addict evo e3nn pycolmap')
    if DEV == 'cpu': t_ = torch.nn.Module.to; torch.nn.Module.to = lambda s, *a, **k: t_(s, *['cpu' if x == 'cuda' else x for x in a], **k)
    import densify
    m = densify.da3('depth-anything/DA3-BASE'); files = json.load(open(lst)); os.makedirs(out, exist_ok=True)
    for a in range(0, len(files), 8):
        with torch.no_grad(): z = np.asarray(m.inference(files[a:a + 8]).depth)
        for j, d in enumerate(z): np.save(f'{out}/{a + j:05d}.npy', d.astype(np.float32))
    print('DEPTH OK', len(files), z.shape, float(z.min()), float(z.max()), flush=True)


def fixer(X, shim):
    from PIL import Image
    import fixer_lib
    fix = fixer_lib.load(X, shim, DEV, say=lambda *a: print(*a, file=sys.stderr, flush=True)); print('READY', flush=True)
    for line in sys.stdin:
        a, b = line.rstrip('\n').split('\t'); Image.fromarray(fix(np.asarray(Image.open(a).convert('RGB')))).save(b); print('OK', flush=True)


if __name__ == '__main__':
    if sys.argv[1] == 'depth': depth(*sys.argv[2:4])
    elif sys.argv[1] == 'fixer-setup':                            # Kaggle had these already; then install whatever an import still misses
        import fixer_lib
        fixer_lib.setup(sys.argv[2]); subprocess.run('pip install -q pandas', shell=True)
        for _ in range(15):
            r = subprocess.run([sys.executable, __file__, 'fixer', *sys.argv[2:4]], stdin=subprocess.DEVNULL, capture_output=True, text=True); last = (r.stderr.strip().splitlines() or [''])[-1]
            if r.returncode == 0 or 'No module named' not in last: break
            m = last.split("'")[1].split('.')[0]; print('missing package, installing:', m, flush=True)
            subprocess.run('pip install -q ' + {'cv2': 'opencv-python-headless', 'yaml': 'pyyaml', 'PIL': 'pillow', 'sklearn': 'scikit-learn'}.get(m, m), shell=True)
        print('import check ends with:', last[-300:], flush=True)
    elif sys.argv[1] == 'fixer': fixer(*sys.argv[2:4])
