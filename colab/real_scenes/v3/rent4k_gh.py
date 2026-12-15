"""Rented-GPU 4K test, GitHub side (.github/workflows/rent4k.yml, settings in v3/RENT4K.json; owner 15 Dec: "real 4K, not compromised").
mode "probe": lists the GridShare account's machines and keys (spends nothing).
mode "run":   DL3DV-Benchmark #44's 4K photos + DL3DV's solved cameras are prepared on THIS runner (PNG -> JPEG q95: 5.3 GB -> ~1 GB;
              a 1,440 px copy for the base model) -> a one-time SSH key (made here, deleted at the end) -> one GPU machine with
              >= min_vram_gb, refused if its hourly rate is above max_rate -> data and final/rent4k.{sh,py} copied over SSH -> the
              job is watched -> out/ copied back -> the machine is ALWAYS stopped (also on errors, and when it stops training) ->
              hf://datasets/<user>/namma-v3-out/rent4k/<time>/. No token ever goes to the machine; the API key stays on this runner."""
import json, os, shutil, subprocess, sys, time, urllib.request, urllib.error
V = os.path.dirname(os.path.abspath(__file__)); FIN = os.path.join(os.path.dirname(V), 'final'); sys.path.insert(0, V); sys.path.insert(0, FIN)
cfg = json.load(open(f"{V}/{os.environ.get('RENT_CFG', 'RENT4K.json')}")); T0 = time.time(); STAMP = time.strftime('%Y%m%d-%H%M'); OUT = os.path.abspath('out')
API = 'https://gridshare.in'; KEY = os.environ.get('GPU_API', '')


def say(*a): print(f'[{(time.time() - T0) / 60:5.1f} min]', *a, flush=True)


def api(method, path, body=None):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Authorization': f'Bearer {KEY}', 'Content-Type': 'application/json', 'User-Agent': 'namma-rent4k'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r: t = r.read().decode(); return r.status, (json.loads(t) if t.strip() else {})
    except urllib.error.HTTPError as e: return e.code, e.read().decode()[:500]


def brief(m): return {k: m.get(k) for k in ('id', 'status', 'image', 'gpu_count', 'gpu_name', 'gpu', 'vram_gb', 'rate_per_hr_inr', 'total_cost_inr', 'created_at') if k in m}


if not cfg.get('n'): say('RENT4K.json n = 0: nothing to do'); sys.exit(0)
KAG = cfg.get('where') == 'kaggle'                       # free: the same job on Kaggle's GPU, no machine is rented
assert KEY or KAG, 'GPU_API secret missing'
st, inst = (0, []) if KAG else api('GET', '/v1/instances/'); KAG or say('machines now:', st, [brief(m) for m in (inst if isinstance(inst, list) else inst.get('instances', inst.get('data', [])) if isinstance(inst, dict) else [])] if st == 200 else inst)
if cfg.get('mode') != 'run':
    st, keys = api('GET', '/buyers/ssh-keys/'); say('ssh keys:', st, len(keys) if isinstance(keys, list) else keys)
    L = inst if isinstance(inst, list) else next((v for v in inst.values() if isinstance(v, list)), []) if isinstance(inst, dict) else []
    if L: say('fields of a machine record (names only: a record can hold a login password):', sorted(L[0]), sorted(L[0].get('ssh') or {}))
    sys.exit(0)

# 1 inputs, on this runner (free), before any money is spent
tok = os.environ.get('HF_TOKEN'); assert tok, 'HF_TOKEN missing (DL3DV is gated)'
import cv2, numpy as np, thin_model
from huggingface_hub import snapshot_download
S = cfg['scene']; R = 'DL3DV/DL3DV-Benchmark'
d = snapshot_download(R, repo_type='dataset', token=tok, local_dir='dl', allow_patterns=[f'{S}/nerfstudio/colmap/sparse/0/cameras.bin', f'{S}/nerfstudio/colmap/sparse/0/images.bin',
                                                                                         f'{S}/nerfstudio/colmap/sparse/0/points3D.bin', f'{S}/nerfstudio/images/*'])
src = f'{d}/{S}/nerfstudio'; W = os.path.abspath('w'); say('downloaded', len(os.listdir(f'{src}/images')), 'photos')
cams, ims, pts = thin_model.read_model(f'{src}/colmap/sparse/0'); say('cameras:', {k: (v[0], v[1], v[2]) for k, v in cams.items()}, len(ims), 'posed photos,', len(pts), 'points')
FIX = cfg.get('trainer') == 'floater_fix'                # final/rent_fix.py: floaters at unseen angles, same machine setup
AB = FIX or cfg.get('trainer') == 'gsplat_ab'                   # our own trainer's A/B test: same photos as the LiteGS runs
LITE = cfg.get('trainer') == 'litegs' or AB             # LiteGS: one copy, undistorted to a centred pinhole (it ignores cx, cy)
for k in (('data',) if LITE else ('data_4k', 'data_base')): os.makedirs(f'{W}/{k}/images', exist_ok=True)
have = {os.path.splitext(f)[0]: f for f in os.listdir(f'{src}/images')}; n = 0
if LITE:
    import undistort_pinhole as up
    (cid, (mid, w0, h0, prm)), = cams.items(); assert mid == 4, f'expected one OPENCV camera, got model {mid}'
    NK, W2, H2, K0, D0 = up.plan(prm, w0, h0); say('undistorted pinhole:', W2, 'x', H2, 'from', w0, 'x', h0)
    for im in ims.values():
        stem = os.path.splitext(os.path.basename(im['name']))[0]
        if stem not in have: continue
        cv2.imwrite(f'{W}/data/images/{stem}.jpg', up.undistort(cv2.imread(f'{src}/images/{have[stem]}'), K0, D0, NK, W2, H2), [cv2.IMWRITE_JPEG_QUALITY, 95])
        os.remove(f'{src}/images/{have[stem]}'); im['name'] = f'{stem}.jpg'; n += 1
    ims = {i: im for i, im in ims.items() if im['name'].endswith('.jpg')}
    thin_model.write_model(f'{W}/data/sparse/0', {cid: (1, W2, H2, (NK[0, 0], NK[1, 1], NK[0, 2], NK[1, 2]))}, ims, pts)
    say('photos ready:', n, {'MB': round(sum(os.path.getsize(f'{W}/data/images/{f}') for f in os.listdir(f'{W}/data/images')) / 1e6)})
for im in (() if LITE else ims.values()):
    stem = os.path.splitext(os.path.basename(im['name']))[0]
    if stem not in have: continue
    img = cv2.imread(f'{src}/images/{have[stem]}'); h, w = img.shape[:2]; k = cfg['long_base'] / max(h, w)
    cv2.imwrite(f'{W}/data_4k/images/{stem}.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 95])
    cv2.imwrite(f'{W}/data_base/images/{stem}.jpg', cv2.resize(img, (round(w * k), round(h * k)), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 95])
    os.remove(f'{src}/images/{have[stem]}'); im['name'] = f'{stem}.jpg'; n += 1
if not LITE:
    ims = {i: im for i, im in ims.items() if im['name'].endswith('.jpg')}
    for k in ('data_4k', 'data_base'): thin_model.write_model(f'{W}/{k}/sparse/0', cams, ims, pts)
    say('photos ready:', n, 'at', f'{w}x{h}', 'and', cfg['long_base'], 'px;', {k: round(sum(os.path.getsize(f'{W}/{k}/images/{f}') for f in os.listdir(f'{W}/{k}/images')) / 1e6) for k in ('data_4k', 'data_base')}, 'MB')
shutil.rmtree('dl', ignore_errors=True)
os.makedirs(f'{W}/code/shim', exist_ok=True)
SCRIPT = 'rent_ab.sh' if AB else 'rent4k_lite.sh' if LITE else 'rent4k.sh'
for f in (('rent_ab.sh', 'rent_ab.py') if AB else ('rent4k_lite.sh', 'rent4k_lite.py', 'thin_model.py') if LITE else ('rent4k.sh', 'rent4k.py')) + ('gsplat_warm.py',): shutil.copy(f'{FIN}/{f}', f'{W}/code/{f}')
shutil.copy(f'{FIN}/fused_ssim_shim/fused_ssim.py', f'{W}/code/shim/fused_ssim.py')
if FIX:
    for f in ('rent_fix.py', 'fix_workers.py', 'dense_init.py', 'densify.py', 'fixer_lib.py'): shutil.copy(f'{FIN}/{f}', f'{W}/code/{f}')
    shutil.copytree(f'{FIN}/fixer_shim', f'{W}/code/fixer_shim', dirs_exist_ok=True); open(f'{W}/code/main.txt', 'w').write('rent_fix.py')
json.dump({k: cfg.get(k) for k in (('variants', 'long', 'keep_ply', 'reference', 'fix') if AB else ('iterations', 'runs', 'max_min', 'keep_ply') if LITE else ('steps', 'cap_base', 'cap_4k', 'keep_ply', 'max_min'))}, open(f'{W}/cfg.json', 'w'))

if KAG:
    import kaggle_io
    ku = kaggle_io.account(cfg); ds, kid = f'{ku}/namma-floater-in', f'{ku}/namma-floater'; b = kaggle_io.busy(ku, say); assert not b, f'Kaggle is busy with {b}: try later'
    os.makedirs('kin', exist_ok=True); subprocess.run(['tar', 'cf', 'kin/w.bin', '-C', W, '.'], check=True); shutil.rmtree(W)
    kaggle_io.push_dataset('kin', ds, 'namma-floater-in', f'floater {STAMP}', say)
    kaggle_io.push_kernel(kid, 'namma-floater', f'{FIN}/floater_kaggle.py', dict(fetch=kaggle_io.links([ds], [], say)), [], say)
    st = kaggle_io.wait_kernel(kid, 'kout', say, minutes=300); O = 'kout/out'
    for f in ('log.txt', 'report.json'):
        if os.path.exists(f'{O}/{f}'): print(f'==== {f}\n' + open(f'{O}/{f}', errors='ignore').read()[-9000:], flush=True)
    from huggingface_hub import HfApi
    h = HfApi(token=tok); repo = f"{h.whoami()['name']}/namma-v3-out"; h.upload_folder(folder_path='kout', path_in_repo=f'floater/{STAMP}', repo_id=repo, repo_type='dataset')
    say(f'results: hf://datasets/{repo}/floater/{STAMP}', st[-80:]); ok = os.path.exists(f'{O}/report.json') and json.load(open(f'{O}/report.json')).get('ok'); sys.exit(0 if ok else 'not finished')

# 2 rent: one-time key, one machine; everything after this point ends with the machine stopped
key = os.path.abspath('k'); subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', f'namma-rent4k-{STAMP}', '-f', key], check=True)
pub = open(key + '.pub').read().strip(); kid = iid = None; t_run = None; result = 'not started'
SSH = lambda port, alias: ['ssh', '-i', key, '-p', str(port), '-o', f'HostKeyAlias={alias}', '-o', 'CheckHostIP=no', '-o', 'StrictHostKeyChecking=accept-new',
                           '-o', 'ServerAliveInterval=30', '-o', 'ConnectTimeout=30', '-o', 'BatchMode=yes', 'root@relay.gridshare.in']
try:
    st, k = api('POST', '/buyers/ssh-keys/', dict(label=f'namma-rent4k-{STAMP}', public_key=pub)); kid = k.get('id') if isinstance(k, dict) else None; say('ssh key added:', st)
    body = dict(image=cfg['image'], label=f'namma-rent4k-{STAMP}', gpu_count=1, min_vram_gb=cfg['min_vram_gb'], disk_gb=cfg['disk_gb'], ssh_pubkey=pub, env={}, exposed_ports=[])
    st, m = api('POST', '/v1/instances/', body); say('machine requested:', st, brief(m) if isinstance(m, dict) else m)
    assert st in (200, 201, 202) and isinstance(m, dict) and m.get('id'), f'could not rent: {m}'
    iid = m['id']
    for _ in range(60):                                                                       # up to 20 min to start
        st, m = api('GET', f'/v1/instances/{iid}')
        if isinstance(m, dict) and m.get('status') in ('running', 'error', 'stopped'): break
        time.sleep(20)
    say('machine:', brief(m)); assert m.get('status') == 'running', f'machine did not start: {m.get("status")}'
    rate = float(m.get('rate_per_hr_inr') or 0); assert rate <= cfg['max_rate'], f'rate {rate} above max_rate {cfg["max_rate"]}: refused'
    sh = m['ssh']; ssh = SSH(sh['port'], sh['host_key_alias']); t_run = time.time()
    for _ in range(20):                                                                       # sshd can lag the status
        if subprocess.run(ssh + ['nvidia-smi -L'], capture_output=True, text=True).returncode == 0: break
        time.sleep(15)
    say('GPU:', subprocess.run(ssh + ['nvidia-smi --query-gpu=name,memory.total --format=csv,noheader; df -h / | tail -1'], capture_output=True, text=True).stdout.strip())
    t = time.time(); r = subprocess.run(f'tar cf - -C {W} . | {" ".join(ssh)} "mkdir -p /root/w && tar xf - -C /root/w"', shell=True)
    assert r.returncode == 0, 'copy to the machine failed'; say(f'inputs copied in {(time.time() - t) / 60:.1f} min')
    subprocess.run(ssh + [f'nohup bash /root/w/code/{SCRIPT} > /dev/null 2>&1 &'], check=True); say('job started on the machine')
    # Watch (owner 15 Dec: "we need the full model, stop only if it's not training"): no time cap. Every minute: the machine's
    # log, the GPU's own load (nvidia-smi over SSH) and how much its log files grew. The machine is stopped when it is finished,
    # when it has NOT been training for stall_min minutes in a row (GPU under 5 % and no log growth: a hang or a crash), or at
    # hard_min (GitHub ends a runner at 6 h, and a runner killed by GitHub could not stop the machine any more).
    # Every 5 min progress.txt (log tail, GPU load, cost so far) goes to the results folder, so the run can be checked live.
    from huggingface_hub import HfApi
    hf = HfApi(token=tok); hrepo = f"{hf.whoami()['name']}/namma-v3-out"; dst = f'rent4k/{STAMP}'; os.makedirs(OUT, exist_ok=True)
    LOOK = ('cat /root/w/out/log.txt 2>/dev/null; echo __GPU__ $(nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader,nounits | head -1);'
            ' echo __BYTES__ $(cat /root/w/out/setup.log /root/w/res_*.log 2>/dev/null | wc -c);'
            ' echo __BAR__ $(tail -c 400 $(ls -t /root/w/res_*.log 2>/dev/null | head -1) 2>/dev/null | tr "\r" "\n" | grep -a "%" | tail -1);'
            ' if test -f /root/w/out/DONE; then echo __DONE__; fi')
    seen, last_bytes, idle, hist = 0, -1, 0, []; stall, hard = cfg.get('stall_min', 20), cfg.get('hard_min', 330)
    while True:
        mins = (time.time() - t_run) / 60
        if mins > hard: result = f'stopped at the {hard} min safety limit (GitHub runner limit)'; break
        time.sleep(60); r = subprocess.run(ssh + [LOOK], capture_output=True, text=True)
        if r.returncode: say('could not reach the machine:', r.stderr[-150:]); continue
        get = lambda tag: next((x[len(tag):].strip() for x in r.stdout.splitlines() if x.startswith(tag)), '')
        lines = [x for x in r.stdout.splitlines() if x.strip() and not x.startswith('__')]
        for x in lines[seen:]: print('   machine', x, flush=True)
        seen = max(seen, len(lines))
        if '__DONE__' in r.stdout: result = 'finished'; break
        g = get('__GPU__').replace(',', ' ').split(); util = int(g[0]) if g and g[0].isdigit() else -1; b = int(get('__BYTES__') or 0)
        working = util >= 5 or b != last_bytes; idle = 0 if working else idle + 1; last_bytes = b
        hist.append(f'{mins:5.0f} min  GPU {util:>3} %  mem {g[1] if len(g) > 1 else "?"} MiB  logs {b} B  {get("__BAR__")[-90:]}')
        if int(mins) % 5 == 0: print('   watch', hist[-1], flush=True)
        if idle >= stall: result = f'stopped: not training for {stall} min (GPU idle, logs not growing)'; break
        if int(mins) % 5 == 0:
            try:
                st_, m_ = api('GET', f'/v1/instances/{iid}'); cost = m_.get('total_cost_inr') if isinstance(m_, dict) else None
                open(f'{OUT}/progress.txt', 'w').write(f'machine time {mins:.0f} min, cost so far Rs {cost}\n\n' + '\n'.join(lines[-40:]) + '\n\n' + '\n'.join(hist[-60:]) + '\n')
                hf.upload_file(path_or_fileobj=f'{OUT}/progress.txt', path_in_repo=f'{dst}/progress.txt', repo_id=hrepo, repo_type='dataset')
            except Exception as e: say('progress upload skipped:', str(e)[:120])
    subprocess.run(f'{" ".join(ssh)} "tar cf - -C /root/w out" | tar xf - -C {os.path.dirname(OUT)}', shell=True)
    say('results copied back:', os.listdir(OUT))
finally:
    if iid:
        st, m = api('DELETE', f'/v1/instances/{iid}'); say('MACHINE STOPPED:', st)
        for _ in range(6):
            st2, m2 = api('GET', f'/v1/instances/{iid}')
            if not isinstance(m2, dict) or m2.get('status') != 'running': break
            time.sleep(10)
        say('final machine state:', brief(m2) if isinstance(m2, dict) else (st2, m2))
    if kid: say('ssh key removed:', api('DELETE', f'/buyers/ssh-keys/{kid}')[0])
    os.path.exists(key) and os.remove(key)
    if t_run: say(f'machine time ~{(time.time() - t_run) / 60:.0f} min; run: {result}')
for f in ('report.json', 'log.txt'):
    if os.path.exists(f'{OUT}/{f}'): print(f'==== {f}\n' + ''.join(open(f'{OUT}/{f}', errors='ignore').readlines()[-120:]), flush=True)
from huggingface_hub import HfApi
api_ = HfApi(token=tok); repo = f"{api_.whoami()['name']}/namma-v3-out"; dst = f'rent4k/{STAMP}'
if os.path.isdir(OUT): api_.upload_folder(folder_path=OUT, path_in_repo=dst, repo_id=repo, repo_type='dataset'); say(f'results: hf://datasets/{repo}/{dst}')
sys.exit(0 if result == 'finished' and os.path.exists(f'{OUT}/report.json') else f'run: {result}')
