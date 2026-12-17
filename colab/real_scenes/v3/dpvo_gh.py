"""GitHub Actions side of the DPVO path test (.github/workflows/dpvo-prior.yml, 16 Dec): a signed link to one of the venue's videos
-> Kaggle job (final/dpvo_prior.py on a free T4: installs DPVO, reads a clip of the video, tracks it at two frame spacings) -> wait
-> path files, report and plot -> hf://datasets/<user>/namma-v3-out/priors/<name>/. Prints numbers only; the link is never printed."""
import glob, json, os, subprocess, sys, time
V = os.path.dirname(os.path.abspath(__file__)); FIN = os.path.join(os.path.dirname(V), 'final'); T0 = time.time(); sys.path.insert(0, V)
def say(*a): print(f'[{(time.time() - T0) / 60:5.1f} min]', *a, flush=True)

def kg(*args, check=True):
    r = subprocess.run(['kaggle', *args], capture_output=True, text=True); out = (r.stdout + r.stderr).strip()
    if check and r.returncode: sys.exit(f'kaggle {" ".join(args[:2])} failed: {out[-800:]}')
    return r.returncode, out

import rent_gpu
from kaggle.api.kaggle_api_extended import KaggleApi
from huggingface_hub import HfApi
ka = KaggleApi(); ka.authenticate(); KU = ka.config_values['username']; KID = f'{KU}/namma-dpvo'; NAME = os.environ.get('NAME', 'venue-dpvo-test')
vtok = os.environ.get('VENUE') or os.environ['HF_TOKEN']; repo_v, file_v = os.environ.get('VIDEO', 'clasher777/Raj:IMG_5305.MOV').split(':', 1)
link = rent_gpu.hf_links(repo_v, [file_v], vtok)[0]; print(f'::add-mask::{link}')
clip = [float(x) for x in os.environ.get('CLIP', '840,90').split(',')] if os.environ.get('CLIP', '840,90') not in ('', 'all') else None
CFG = dict(video=link, clip=clip, every=[int(x) for x in os.environ.get('EVERY', '4,6').split(',')], size=[672, 384], lens=[631.83, 720.0, 405.0], loop=os.environ.get('LOOP') == '1')
say('video', file_v, '| clip', clip, '| every', CFG['every'], '| loop closure', CFG['loop'])
os.makedirs('kern', exist_ok=True)
json.dump(dict(id=KID, title='namma-dpvo', code_file='dpvo_prior.py', language='python', kernel_type='script', is_private=True, enable_gpu=True, enable_internet=True,
               machine_shape='NvidiaTeslaT4'), open('kern/kernel-metadata.json', 'w'))
code = open(f'{FIN}/dpvo_prior.py').read(); first = 'import glob, json, os, subprocess, sys, time\n'; assert first in code
open('kern/dpvo_prior.py', 'w').write(code.replace(first, first + f'os.environ["DPVO"] = {json.dumps(json.dumps(CFG))}  # set by dpvo_gh.py\n', 1))
say(kg('kernels', 'push', '-p', 'kern')[1][-120:].replace(KU, '<user>')); t_push = time.time()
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
        for e in json.load(open(f))[-70:]:
            d = str(e.get('data', '')).rstrip()
            if d and 'http' not in d and 'X-Amz' not in d: print('  kaggle |', d[:600], flush=True)
    except Exception: print('  (kaggle log not readable as a list)')
ok = os.path.exists(f'{OUT}/dpvo_report.json')
if ok:
    api = HfApi(token=os.environ['HF_TOKEN']); repo = f"{api.whoami()['name']}/namma-v3-out"
    for x in glob.glob(f'{OUT}/path_k*.npz') + [f'{OUT}/dpvo_report.json', f'{OUT}/dpvo.png']:
        if os.path.exists(x): api.upload_file(path_or_fileobj=x, path_in_repo=f'priors/{NAME}/{os.path.basename(x)}', repo_id=repo, repo_type='dataset')
    say('DPVO PATH STORED under priors/' + NAME, json.dumps(json.load(open(f'{OUT}/dpvo_report.json'))))
sys.exit(0 if ok else f'no path came back; Kaggle job ended with: {s[-80:]}')
