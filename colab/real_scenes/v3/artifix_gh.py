"""ArtiFixer on the switch room's floor and ceiling holes, GitHub side (.github/workflows/artifix.yml, settings v3/ARTIFIX.json).
mode "probe":  lists the stored run (spends nothing)
mode "kaggle": the whole job on Kaggle's free GPU (proves every step before money is spent)
mode "run":    the same job on one rented GridShare GPU (owner 15 Dec: yes, Rs 160 in total). Stopped when finished, when idle, at
               max_rs of cost, or at hard_min; the machine is ALWAYS stopped and the one-time key removed. No token goes to it.
Results: hf://datasets/<user>/namma-v3-out/artifix/<time>/ (private); the filled model also to <run>/artifix/filled.ply.
These logs are public, so pictures leave only encrypted (artifix_view.crt is a public certificate; its key stays with the owner)."""
import glob, hashlib, json, os, shutil, subprocess, sys, time, urllib.request, urllib.error
from huggingface_hub import HfApi, hf_hub_download, snapshot_download
V = os.path.dirname(os.path.abspath(__file__)); FIN = os.path.join(os.path.dirname(V), 'final'); sys.path[:0] = [V, FIN]; cfg = json.load(open(f'{V}/ARTIFIX.json')); T0 = time.time(); STAMP = time.strftime('%Y%m%d-%H%M')
tok = os.environ['HF_TOKEN']; hf = HfApi(token=tok); repo = f"{hf.whoami()['name']}/namma-v3-out"; RUN = cfg['run']; W = os.path.abspath('w'); OUT = os.path.abspath('out'); DST = f'artifix/{STAMP}'; API = 'https://gridshare.in'; KEY = os.environ.get('GPU_API', '')


def say(*a): print(f'[{(time.time() - T0) / 60:5.1f} min]', *a, flush=True)


def api(method, path, body=None):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None, headers={'Authorization': f'Bearer {KEY}', 'Content-Type': 'application/json', 'User-Agent': 'namma-rent4k'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r: t = r.read().decode(); return r.status, (json.loads(t) if t.strip() else {})
    except urllib.error.HTTPError as e: return e.code, e.read().decode()[:500]


def brief(m): return {k: m.get(k) for k in ('id', 'status', 'gpu_count', 'gpu_name', 'vram_gb', 'rate_per_hr_inr', 'total_cost_inr', 'created_at') if k in m}


files = [x.path for x in hf.list_repo_tree(repo, path_in_repo=RUN, repo_type='dataset', recursive=True) if getattr(x, 'size', None) is not None]
say('photos stored with the tour:', sum('/tour/photos/' in f for f in files), '| camera model:', [f.split('/', 1)[1] for f in files if '/sparse' in f], '| plan:', [f.split('/', 1)[1] for f in files if f.endswith('plan.json')][:4])
if cfg.get('mode') not in ('kaggle', 'run'): sys.exit(0)

# 1 the caption ArtiFixer was trained to expect, encoded once on this runner (its text model is 23 GB: not on paid time)
cap = ' '.join(cfg['caption'].split()); cpath = f"artifix/caption_{hashlib.sha1(cap.encode()).hexdigest()[:10]}.h5"; os.makedirs(W, exist_ok=True)
if not hf.file_exists(repo, cpath, repo_type='dataset'):
    say('disk:', subprocess.run('df -h / /mnt | tail -2; free -g | grep Mem', shell=True, capture_output=True, text=True).stdout.replace('\n', ' | '))
    subprocess.run('pip install -q torch --index-url https://download.pytorch.org/whl/cpu && pip install -q transformers==5.5.0 sentencepiece protobuf accelerate h5py ftfy regex', shell=True, check=True)
    open('cap.py', 'w').write('''import html, sys, ftfy, h5py, numpy as np, re, torch
from transformers import AutoTokenizer, UMT5EncoderModel
m = 'Wan-AI/Wan2.1-T2V-1.3B-Diffusers'; c = open('cap.txt').read(); p = re.sub(r'\\s+', ' ', html.unescape(html.unescape(ftfy.fix_text(c)))).strip()
t = AutoTokenizer.from_pretrained(m, subfolder='tokenizer')(p, padding='max_length', max_length=512, truncation=True, add_special_tokens=True, return_attention_mask=True, return_tensors='pt')
e = UMT5EncoderModel.from_pretrained(m, subfolder='text_encoder', dtype=torch.bfloat16, low_cpu_mem_usage=True); n = int(t.attention_mask.sum())
with torch.inference_mode(): x = e(t.input_ids, t.attention_mask).last_hidden_state[0, :n]
assert torch.isfinite(x.float()).all() and x.float().std() > 1e-3; print('caption', n, 'tokens', tuple(x.shape), 'std', float(x.float().std()))
with h5py.File('caption.h5', 'w') as f: d = f.create_dataset('0', data=x.contiguous().view(torch.uint16).numpy()); d.attrs['caption'] = c; d.attrs['image_indices'] = np.arange(1); d.attrs['fps'] = 15.0
'''); open('cap.txt', 'w').write(cap)
    big = '/mnt/hf' if subprocess.run('sudo mkdir -p /mnt/hf && sudo chmod 777 /mnt/hf', shell=True).returncode == 0 and shutil.disk_usage('/mnt').free > shutil.disk_usage('/').free else os.path.abspath('hfc')
    subprocess.run([sys.executable, 'cap.py'], env={**{k: v for k, v in os.environ.items() if k not in ('GPU_API', 'KAGGLE_API_TOKEN')}, 'HF_HOME': big}, check=True); shutil.rmtree(big, ignore_errors=True)
    hf.upload_file(path_or_fileobj='caption.h5', path_in_repo=cpath, repo_id=repo, repo_type='dataset'); say('caption encoded and kept')
shutil.copy(hf_hub_download(repo, cpath, repo_type='dataset', token=tok), f'{W}/caption.h5')

# 2 the stored room: photos, cameras, model
d = snapshot_download(repo, repo_type='dataset', token=tok, local_dir='dl', allow_patterns=[f'{RUN}/sparse/*', f'{RUN}/sparse/0/*', f'{RUN}/full/model.ply', f'{RUN}/full/level.json', f'{RUN}/tour/photos/*', f'{RUN}/tour/photos.json', f'{RUN}/tour/plan.json']); d = f'{d}/{RUN}'
import thin_model
sp = os.path.dirname(next(iter(glob.glob(f'{d}/sparse/**/cameras.bin', recursive=True)))); cams, ims, pts = thin_model.read_model(sp); ph = json.load(open(f'{d}/tour/photos.json')); names = sorted(x['name'] for x in ims.values())
say('camera model:', {k: (v[0], v[1], v[2]) for k, v in cams.items()}, len(names), 'posed photos,', len(pts), 'points; tour photos', len(ph['files']), f"{ph['w']}x{ph['h']}"); assert len(names) == len(ph['files']), 'photos and cameras do not match'
os.makedirs(f'{W}/data/sparse', exist_ok=True); shutil.copytree(sp, f'{W}/data/sparse/0', dirs_exist_ok=True)
for n, f in zip(names, ph['files']): q = f'{W}/data/images/{n}'; os.makedirs(os.path.dirname(q), exist_ok=True); shutil.copy(f'{d}/tour/{f}', q)
assert all(n.lower().endswith(('.jpg', '.jpeg')) for n in names), names[:2]
shutil.copy(f'{d}/full/model.ply', f'{W}/model.ply'); shutil.copy(f'{d}/full/level.json', f'{W}/level.json'); shutil.copy(f'{d}/tour/photos.json', f'{W}/photos.json')
json.dump(json.load(open(f'{d}/tour/plan.json')) if os.path.exists(f'{d}/tour/plan.json') else dict(box=cfg['box']), open(f'{W}/plan.json', 'w')); shutil.rmtree('dl')
os.makedirs(f'{W}/code/shim', exist_ok=True)
for f in ('rent_ab.sh', 'gsplat_warm.py', 'artifix.py'): shutil.copy(f'{FIN}/{f}', f'{W}/code/{f}')
shutil.copy(f'{FIN}/fused_ssim_shim/fused_ssim.py', f'{W}/code/shim/fused_ssim.py'); open(f'{W}/code/main.txt', 'w').write('artifix.py'); json.dump(dict(artifix=cfg['artifix']), open(f'{W}/cfg.json', 'w')); result = 'not started'


def kaggle():
    import kaggle_io
    ku = kaggle_io.account(cfg); ds, kid = f'{ku}/namma-artifix-in', f'{ku}/namma-artifix'; b = kaggle_io.busy(ku, say); assert not b, f'Kaggle is busy with {b}: try later'
    os.makedirs('kin', exist_ok=True); subprocess.run(['tar', 'cf', 'kin/w.bin', '-C', W, '.'], check=True); shutil.rmtree(W); kaggle_io.push_dataset('kin', ds, 'namma-artifix-in', f'artifix {STAMP}', say)
    kaggle_io.push_kernel(kid, 'namma-artifix', f'{FIN}/floater_kaggle.py', dict(fetch=kaggle_io.links([ds], [], say)), [], say); st = kaggle_io.wait_kernel(kid, 'kout', say, minutes=cfg.get('kaggle_min', 285))
    if os.path.isdir('kout/out'): shutil.copytree('kout/out', OUT, dirs_exist_ok=True)
    return 'finished' if 'complete' in st else st[-120:]


def rent():
    assert KEY, 'GPU_API secret missing'; key = os.path.abspath('k'); subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', f'namma-artifix-{STAMP}', '-f', key], check=True); pub = open(key + '.pub').read().strip(); kid = iid = None; t_run = None; result = 'not started'; cost = 0
    SSH = lambda port, alias: ['ssh', '-i', key, '-p', str(port), '-o', f'HostKeyAlias={alias}', '-o', 'CheckHostIP=no', '-o', 'StrictHostKeyChecking=accept-new', '-o', 'ServerAliveInterval=30', '-o', 'ConnectTimeout=30', '-o', 'BatchMode=yes', 'root@relay.gridshare.in']
    try:
        st, k = api('POST', '/buyers/ssh-keys/', dict(label=f'namma-artifix-{STAMP}', public_key=pub)); kid = k.get('id') if isinstance(k, dict) else None; say('ssh key added:', st)
        st, m = api('POST', '/v1/instances/', dict(image=cfg['image'], label=f'namma-artifix-{STAMP}', gpu_count=1, min_vram_gb=cfg['min_vram_gb'], disk_gb=cfg['disk_gb'], ssh_pubkey=pub, env={}, exposed_ports=[])); say('machine requested:', st, brief(m) if isinstance(m, dict) else m)
        assert st in (200, 201, 202) and isinstance(m, dict) and m.get('id'), f'could not rent: {m}'; iid = m['id']
        for _ in range(60):
            st, m = api('GET', f'/v1/instances/{iid}')
            if isinstance(m, dict) and m.get('status') in ('running', 'error', 'stopped'): break
            time.sleep(20)
        t_run = time.time(); say('machine:', brief(m)); assert m.get('status') == 'running', f'machine did not start: {m.get("status")}'; rate = float(m.get('rate_per_hr_inr') or 0); assert 0 < rate <= cfg['max_rate'], f'rate {rate} above max_rate {cfg["max_rate"]}: refused'
        hard = min(cfg['hard_min'], cfg['max_rs'] / rate * 60 - 6); say(f'Rs {rate}/h: stops at the latest after {hard:.0f} min (Rs {cfg["max_rs"]} limit)'); sh = m['ssh']; ssh = SSH(sh['port'], sh['host_key_alias'])
        for _ in range(20):
            if subprocess.run(ssh + ['nvidia-smi -L'], capture_output=True, text=True).returncode == 0: break
            time.sleep(15)
        t = time.time(); r = subprocess.run(f'tar cf - -C {W} . | {" ".join(ssh)} "mkdir -p /root/w && tar xf - -C /root/w"', shell=True); assert r.returncode == 0, 'copy to the machine failed'; say(f'inputs copied in {(time.time() - t) / 60:.1f} min')
        subprocess.run(ssh + ['nohup bash /root/w/code/rent_ab.sh > /dev/null 2>&1 &'], check=True); say('job started on the machine')
        LOOK = ('cat /root/w/out/log.txt 2>/dev/null; echo __GPU__ $(nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader,nounits | head -1); echo __BYTES__ $(cat /root/w/out/setup.log /root/w/res_*.log 2>/dev/null | wc -c); if test -f /root/w/out/DONE; then echo __DONE__; fi')
        seen, last, idle = 0, -1, 0
        while True:
            mins = (time.time() - t_run) / 60
            if mins > hard: result = f'stopped at the limit ({hard:.0f} min)'; break
            time.sleep(60); r = subprocess.run(ssh + [LOOK], capture_output=True, text=True)
            if r.returncode:
                lost = locals().get('lost', 0) + 1; say('could not reach the machine:', r.stderr[-150:])
                if lost >= 5: result = 'stopped: the machine was lost for 5 min'; break
                continue
            lost = 0
            get = lambda tag: next((x[len(tag):].strip() for x in r.stdout.splitlines() if x.startswith(tag)), ''); lines = [x for x in r.stdout.splitlines() if x.strip() and not x.startswith('__')]
            for x in lines[seen:]: print('   machine', x, flush=True)
            seen = max(seen, len(lines))
            if '__DONE__' in r.stdout: result = 'finished'; break
            g = get('__GPU__').replace(',', ' ').split(); util = int(g[0]) if g and g[0].isdigit() else -1; b = int(get('__BYTES__') or 0); idle = 0 if util >= 5 or b != last else idle + 1; last = b
            if idle >= cfg['stall_min']: result = f'stopped: nothing happened for {idle} min'; break
            if int(mins) % 5 == 0:
                try: cost = float(api('GET', f'/v1/instances/{iid}')[1].get('total_cost_inr') or 0); say(f'GPU {util} %, {g[1] if len(g) > 1 else "?"} MiB, cost so far Rs {cost}')
                except Exception as e: say('cost not read:', str(e)[:80])
                if cost > cfg['max_rs'] - 8: result = f'stopped: Rs {cost} reached'; break
        subprocess.run(f'{" ".join(ssh)} "tar cf - -C /root/w out" | tar xf - -C {os.path.dirname(OUT)}', shell=True); say('results copied back:', os.listdir(OUT))
    finally:
        if iid:
            for _ in range(5):
                try: st, m = api('DELETE', f'/v1/instances/{iid}'); say('MACHINE STOPPED:', st); break
                except Exception as e: say('stop call failed, again:', str(e)[:100]); time.sleep(10)
            for _ in range(6):
                st2, m2 = api('GET', f'/v1/instances/{iid}')
                if not isinstance(m2, dict) or m2.get('status') != 'running': break
                time.sleep(10)
            say('final machine state:', brief(m2) if isinstance(m2, dict) else (st2, m2))
        try:                                     # GridShare can move a job to a new machine with a new id, same label + "[migrated]" (15 Dec): stop those too
            for _ in range(4):
                L = api('GET', '/v1/instances/')[1]; L = L if isinstance(L, list) else next((v for v in L.values() if isinstance(v, list)), []) if isinstance(L, dict) else []
                live = [x for x in L if str(x.get('label', '')).startswith(f'namma-artifix-{STAMP}') and x.get('status') not in ('stopped', 'error', 'deleted', 'terminated')]
                if not live: say('no machine of this job is left running'); break
                for x in live: say('also stopping', x['id'][:8], api('DELETE', f"/v1/instances/{x['id']}")[0])
                time.sleep(15)
        except Exception as e: say('CHECK THE MACHINES BY HAND:', str(e)[:100])
        if kid: say('ssh key removed:', api('DELETE', f'/buyers/ssh-keys/{kid}')[0])
        os.path.exists(key) and os.remove(key)
        if t_run: say(f'machine time ~{(time.time() - t_run) / 60:.0f} min; run: {result}')
    return result


result = kaggle() if cfg['mode'] == 'kaggle' else rent()
for f in ('log.txt', 'report.json'):
    if os.path.exists(f'{OUT}/{f}'): print(f'==== {f}\n' + open(f'{OUT}/{f}', errors='ignore').read()[-14000:], flush=True)
if not os.path.exists(f'{OUT}/report.json'):
    for f in glob.glob(f'{OUT}/*tail.txt') + glob.glob(f'{OUT}/setup.log') + glob.glob('kout/*.log'): print(f'==== {f}\n' + open(f, errors='ignore').read()[-5000:], flush=True)
if os.path.isdir(OUT):
    hf.upload_folder(folder_path=OUT, path_in_repo=DST, repo_id=repo, repo_type='dataset'); say(f'results: hf://datasets/{repo}/{DST}')
    for f in glob.glob(f'{OUT}/filled_*.ply'): hf.upload_file(path_or_fileobj=f, path_in_repo=f'{RUN}/artifix/{os.path.basename(f)}', repo_id=repo, repo_type='dataset')
    os.makedirs('enc', exist_ok=True); subprocess.run(f'cd {OUT} && tar cf /tmp/p.tar $(ls | grep -E "jpg$|png$|json$|txt$|log$") && openssl cms -encrypt -binary -aes256 -in /tmp/p.tar -out {os.path.abspath("enc")}/view.cms -outform DER {V}/artifix_view.crt', shell=True, check=True)
rep = json.load(open(f'{OUT}/report.json')) if os.path.exists(f'{OUT}/report.json') else {}; sys.exit(0 if rep.get('ok') else f'run: {result}')
