import base64, gc, glob, io, json, os, shutil, subprocess, sys, time
"""Kaggle job namma-floater: final/rent_fix.py (floaters at unseen angles) on Kaggle's free GPU instead of a rented one (owner
15 Dec: "dont waste money"). Fetches the packed inputs itself (nothing attached: such jobs start in seconds), unpacks them to
/root/w as on a rented machine and runs the same final/rent_ab.sh. Output: /kaggle/working/out/"""
import urllib.request, zipfile
cfg = json.loads(os.environ['JOB_CFG']); W = '/root/w'; os.makedirs(W, exist_ok=True); O = '/kaggle/working/out'
f0 = cfg['fetch'][0]; url = f0.get('zip') or next(u for n, u in f0['files'] if os.path.basename(n) == 'w.bin')     # kaggle_io.links: whole dataset, or file by file when Kaggle has no zip of it yet
urllib.request.urlretrieve(url, '/tmp/in.zip')
if zipfile.is_zipfile('/tmp/in.zip') and 'w.bin' in zipfile.ZipFile('/tmp/in.zip').namelist(): zipfile.ZipFile('/tmp/in.zip').extract('w.bin', '/tmp'); os.remove('/tmp/in.zip')
else: os.rename('/tmp/in.zip', '/tmp/w.bin')
print('inputs:', round(os.path.getsize('/tmp/w.bin') / 1e6), 'MB'); subprocess.run(['tar', 'xf', '/tmp/w.bin', '-C', W], check=True); os.remove('/tmp/w.bin')
print(subprocess.run('nvidia-smi; df -h /root /kaggle/working; nvcc --version; python3 --version', shell=True, capture_output=True, text=True).stdout)
P = subprocess.Popen(['bash', f'{W}/code/rent_ab.sh']); seen = 0
while True:
    done = P.poll() is not None; t = open(f'{W}/out/log.txt').read() if os.path.exists(f'{W}/out/log.txt') else ''
    print(t[seen:], end='', flush=True); seen = len(t)
    if done: break
    time.sleep(20)
for f in glob.glob(f'{W}/res_*.log'): open(f'{W}/out/' + os.path.basename(f)[:-4] + '_tail.txt', 'w').write(open(f, errors='ignore').read()[-6000:])
shutil.copytree(f'{W}/out', O, dirs_exist_ok=True); print(open(f'{O}/setup.log', errors='ignore').read()[-3000:])
