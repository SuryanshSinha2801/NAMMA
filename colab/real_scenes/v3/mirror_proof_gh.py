"""GitHub Actions side of the mirror proof (.github/workflows/mirror-proof.yml, settings in v3/MIRRORPROOF.json).
Mirror-NeRF's real captures (zju3dv/Mirror-NeRF's public Google Drive folder: photos, mirror masks, iPad poses) are fetched on this
runner -> private Kaggle dataset <account>/namma-mirror-in (with final/mirror.py) -> when the account has no other job running,
Kaggle job <account>/namma-mirror-proof (final/mirror_proof.py) -> report + pictures -> hf://datasets/<user>/namma-v3-out/mirror_proof/<time>/.
Nothing reaches a laptop; no links or tokens in the log."""
import json, os, shutil, sys, time
V = os.path.dirname(os.path.abspath(__file__)); FIN = os.path.join(os.path.dirname(V), 'final'); sys.path.insert(0, V)
cfg = json.load(open(f'{V}/MIRRORPROOF.json')); OUT = os.path.abspath('out'); T0 = time.time(); STAMP = time.strftime('%Y%m%d-%H%M')
FOLDER = '1fBeIAI64v5GRoIo7eceGnbqS0sF07YN_'                                                  # the README's data link (real + synthetic)


def say(*a): print(f'[{(time.time() - T0) / 60:5.1f} min]', *a, flush=True)


if not cfg.get('n'): say('MIRRORPROOF.json n = 0: nothing to do'); sys.exit(0)
tok = os.environ.get('HF_TOKEN'); assert tok and os.environ.get('KAGGLE_API_TOKEN'), 'needs HF_TOKEN and KAGGLE_API_TOKEN'
import gdown, glob, kaggle_io
if cfg.get('collect_only'):                                                                   # the last Kaggle job's outputs and log only
    KID = f'{kaggle_io.account(cfg)}/namma-mirror-proof'; say('status:', kaggle_io.kg('kernels', 'status', KID, check=False)[1][-150:])
    os.makedirs(OUT, exist_ok=True); kaggle_io.kg('kernels', 'output', KID, '-p', OUT, '-o', check=False)
    for f in sorted(glob.glob(f'{OUT}/**/*', recursive=True)):
        if f.endswith(('.log', '.txt', '.json')): print(f'==== {os.path.relpath(f, OUT)}\n' + ''.join(open(f, errors='ignore').readlines()[-150:]), flush=True)
    sys.exit(0)
scenes = cfg.get('scenes', ['market', 'lounge', 'discussion_room'])
if cfg.get('reuse_dataset'):                                                                  # the rooms are already on Kaggle: only the
    KU = kaggle_io.account(cfg); DS = f'{KU}/namma-mirror-in'; KID = f'{KU}/namma-mirror-proof'   # job's code is new (no 94-min Drive download)
    say('reusing dataset', DS, kaggle_io.kg('datasets', 'status', DS, check=False)[1][-60:])
else:
  files = gdown.download_folder(id=FOLDER, skip_download=True, quiet=True, remaining_ok=True)
  want = [f for f in files if f.path.split('/')[0] == 'real' and f.path.split('/')[1] in scenes and (f.path.split('/')[2] in ('images', 'masks') or f.path.endswith('.json'))]
  say('files listed:', len(files), '; for', scenes, ':', len(want))
  os.makedirs('in/scenes', exist_ok=True); skipped = []
  # Drive refuses single files now and then (run 49388219481: a rate limit after ~100 files). A photo it keeps refusing is skipped
  # (the job uses only photos that have their mask); the poses files must come through.
  for f in want:
      dst = os.path.join('in/scenes', *f.path.split('/')[1:]); os.makedirs(os.path.dirname(dst), exist_ok=True); ok = False
      for k in range(4):
          try: ok = bool(gdown.download(id=f.id, output=dst, quiet=True)) and os.path.getsize(dst) > 0
          except Exception as e: say('retry', f.path, type(e).__name__)
          if ok: break
          time.sleep(30 * (k + 1))
      if not ok:
          if f.path.endswith('.json'): sys.exit(f'could not download {f.path}')
          skipped.append(f.path); say('skipped', f.path)
      time.sleep(0.5)
  say('skipped', len(skipped), 'files')
  for s in list(scenes):
      d = f'in/scenes/{s}'; im = set(os.listdir(f'{d}/images')) if os.path.isdir(f'{d}/images') else set(); mk = set(os.listdir(f'{d}/masks')) if os.path.isdir(f'{d}/masks') else set()
      say(s, 'photo+mask pairs:', len(im & mk), sorted(x for x in os.listdir(d) if x.endswith('.json')) if os.path.isdir(d) else 'MISSING')
      if len(im & mk) < 20: say(s, 'dropped: too few photos'); shutil.rmtree(d, ignore_errors=True); scenes.remove(s)
  assert scenes, 'no room came through'
  cfg['scenes'] = scenes
  shutil.make_archive('in/scenes', 'zip', 'in/scenes'); shutil.rmtree('in/scenes')
  shutil.copy(f'{FIN}/mirror.py', 'in/mirror.py'); shutil.copy(f'{FIN}/thin_model.py', 'in/thin_model.py'); shutil.copy(f'{FIN}/fused_ssim_shim/fused_ssim.py', 'in/fused_ssim.py')
  say('inputs', {x: round(os.path.getsize(f'in/{x}') / 1e6, 1) for x in os.listdir('in')}, 'MB')

  KU = kaggle_io.account(cfg); DS = f'{KU}/namma-mirror-in'; KID = f'{KU}/namma-mirror-proof'
  kaggle_io.push_dataset('in', DS, 'namma-mirror-in', f'mirror proof {STAMP}', say)
t = time.time()                                                                               # one GPU job per account: wait for the running one
while (b := kaggle_io.busy(KU, say)) and time.time() - t < cfg.get('wait_min', 240) * 60:
    say('the account is busy with', b, '- waiting'); time.sleep(300)
assert not kaggle_io.busy(KU, say), 'the Kaggle account stayed busy'
kaggle_io.push_kernel(KID, 'namma-mirror-proof', f'{FIN}/mirror_proof.py', cfg, [DS], say)
s = kaggle_io.wait_kernel(KID, OUT, say, minutes=cfg.get('job_min', 200))
for p in sorted(glob.glob(f'{OUT}/**/*', recursive=True)):                                 # report, our log and Kaggle's own log
    if p.endswith(('.log', '.txt', '.json')): print(f'==== {os.path.relpath(p, OUT)}\n' + ''.join(open(p, errors='ignore').readlines()[-200:]), flush=True)
from huggingface_hub import HfApi
api = HfApi(token=tok); repo = f"{api.whoami()['name']}/namma-v3-out"; dst = f'mirror_proof/{STAMP}'
api.upload_folder(folder_path=OUT, path_in_repo=dst, repo_id=repo, repo_type='dataset'); say(f'results: hf://datasets/{repo}/{dst}')
sys.exit(0 if 'complete' in s else f'Kaggle job ended with: {s[-200:]}')
