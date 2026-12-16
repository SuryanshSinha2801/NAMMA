"""GitHub Actions side of the VGGT position prior (.github/workflows/vggt-prior.yml, 16 Dec): the frames of a stored prep (private
HF results dataset, prep/<name>/shards) shrunk to 518x294 -> a private Kaggle dataset -> Kaggle job (final/vggt_prior.py on a free
T4) -> wait -> prior.npz, prior_report.json, prior.png -> hf://datasets/<user>/namma-v3-out/priors/<name>-vggt/. Prints numbers only."""
import glob, io, json, os, subprocess, sys, tarfile, time
V = os.path.dirname(os.path.abspath(__file__)); FIN = os.path.join(os.path.dirname(V), 'final'); T0 = time.time()
PREP = os.environ.get('PREP', 'venue-full'); CFG = dict(chunk=int(os.environ.get('CHUNK', '56')), overlap=int(os.environ.get('OVERLAP', '20')))
def say(*a): print(f'[{(time.time() - T0) / 60:5.1f} min]', *a, flush=True)

def kg(*args, check=True):
    r = subprocess.run(['kaggle', *args], capture_output=True, text=True); out = (r.stdout + r.stderr).strip()
    if check and r.returncode: sys.exit(f'kaggle {" ".join(args[:2])} failed: {out[-800:]}')
    return r.returncode, out

tok = os.environ['HF_TOKEN']; assert os.environ.get('KAGGLE_API_TOKEN'), 'needs a Kaggle token'
from kaggle.api.kaggle_api_extended import KaggleApi
ka = KaggleApi(); ka.authenticate(); KU = ka.config_values['username']; KID, DS = f'{KU}/namma-vggt', f'{KU}/namma-vggt-in'
from huggingface_hub import HfApi, snapshot_download
from PIL import Image
api = HfApi(token=tok); repo = f"{api.whoami()['name']}/namma-v3-out"
snapshot_download(repo, repo_type='dataset', token=tok, local_dir='dl', allow_patterns=[f'prep/{PREP}/shards/*.tar'])
parts = sorted(os.path.join(dp, f) for dp, _, fs in os.walk('dl') for f in fs if f.endswith('.tar')); assert parts, f'no prep {PREP}'

class Cat:                                                     # the parts are ONE tar stream, in name order
    def __init__(s, ps): s.ps = list(ps); s.f = None
    def read(s, n=-1):
        out = b''
        while n < 0 or len(out) < n:
            if s.f is None:
                if not s.ps: break
                s.f = open(s.ps.pop(0), 'rb')
            b = s.f.read(n - len(out) if n >= 0 else -1)
            if not b: s.f.close(); s.f = None; continue
            out += b
        return out

os.makedirs('in/frames', exist_ok=True); k = 0
with tarfile.open(fileobj=Cat(parts), mode='r|') as tf:
    for mem in tf:
        if mem.isfile() and os.path.dirname(mem.name) == 'images' and mem.name.lower().endswith('.jpg'):
            im = Image.open(io.BytesIO(tf.extractfile(mem).read())); im.draft('RGB', (1036, 588)); im.convert('RGB').resize((518, 294), Image.LANCZOS).save(f'in/frames/{os.path.basename(mem.name)}', quality=92); k += 1
say('frames shrunk to 518x294:', k, '|', round(sum(os.path.getsize(f) for f in glob.glob('in/frames/*')) / 1e6), 'MB'); assert k >= 60
json.dump(dict(title='namma-vggt-in', id=DS, licenses=[dict(name='other')]), open('in/dataset-metadata.json', 'w'))
rc, st = kg('datasets', 'status', DS, check=False)
say((kg('datasets', 'version', '-p', 'in', '-m', f'{PREP} {time.strftime("%Y%m%d-%H%M")}', '-r', 'zip', '-q') if rc == 0 and 'ready' in st.lower()
     else kg('datasets', 'create', '-p', 'in', '-r', 'zip', '-q'))[1][-200:].replace(KU, '<user>'))
for _ in range(90):
    time.sleep(15); st = kg('datasets', 'status', DS, check=False)[1]
    if 'ready' in st.lower() or 'error' in st.lower(): break
say('dataset:', st[-40:])
os.makedirs('kern', exist_ok=True)
json.dump(dict(id=KID, title='namma-vggt', code_file='vggt_prior.py', language='python', kernel_type='script', is_private=True, enable_gpu=True, enable_internet=True,
               machine_shape='NvidiaTeslaT4', dataset_sources=[DS]), open('kern/kernel-metadata.json', 'w'))
code = open(f'{FIN}/vggt_prior.py').read(); first = 'import glob, json, os, subprocess, sys, time\n'; assert first in code
open('kern/vggt_prior.py', 'w').write(code.replace(first, first + f'os.environ["VGGT"] = {json.dumps(json.dumps(CFG))}  # set by vggt_gh.py\n', 1))
say(kg('kernels', 'push', '-p', 'kern')[1][-200:].replace(KU, '<user>')); t_push = time.time()
seen, last, s = False, '', ''
while time.time() - T0 < 150 * 60:
    time.sleep(45); rc, s = kg('kernels', 'status', KID, check=False); s = s.lower()
    if rc: say('status check failed'); continue
    if s != last: say('status:', s[-40:]); last = s
    if 'running' in s or 'queued' in s: seen = True
    if 'error' in s or 'cancel' in s: break
    if 'complete' in s and (seen or time.time() - t_push > 600): break
OUT = os.path.abspath('out'); os.makedirs(OUT, exist_ok=True); kg('kernels', 'output', KID, '-p', OUT, '-o', check=False)
for f in glob.glob(f'{OUT}/*.log'):
    try:
        for e in json.load(open(f))[-60:]:
            d = str(e.get('data', '')).rstrip()
            if d and 'http' not in d: print('  kaggle |', d[:400], flush=True)
    except Exception: print(''.join(open(f, errors='ignore').readlines()[-40:]))
if os.path.exists(f'{OUT}/prior.npz'):
    dst = f'priors/{PREP}-vggt'
    for x in ('prior.npz', 'prior_report.json', 'prior.png'):
        if os.path.exists(f'{OUT}/{x}'): api.upload_file(path_or_fileobj=f'{OUT}/{x}', path_in_repo=f'{dst}/{x}', repo_id=repo, repo_type='dataset')
    r = json.load(open(f'{OUT}/prior_report.json')); say('PRIOR STORED under', dst, json.dumps({k: v for k, v in r.items() if k != 'groups_report'}))
    say('worst joins (group, first frame, scale, misfit):', sorted([(g['group'], g['first'], g['scale'], g['misfit']) for g in r['groups_report']], key=lambda g: -g[3])[:8])
sys.exit(0 if os.path.exists(f'{OUT}/prior.npz') else f'no prior came back; Kaggle job ended with: {s[-80:]}')
