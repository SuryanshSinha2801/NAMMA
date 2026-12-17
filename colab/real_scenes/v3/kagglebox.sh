#!/bin/bash
# Machine side of v3/rent_gpu.py (15 Dec): a rented Ubuntu GPU machine made to look like a Kaggle session, then v3/run.py in it.
# Came over SSH: /root/w/code/{run.py (settings + input links in front), kagglebox.sh, back.json}, /root/w/input/<name>/...
# Only commercially usable code is installed here (PyTorch BSD; the rest is run.py's own list). No tokens on this machine.
# Output: /root/w/out/{log.txt, setup.log, run.log, done.json, DONE}; /kaggle/working packed into /root/w/back/*.tar.
W=/root/w; mkdir -p $W/out $W/back; date +%s > $W/start; exec >> $W/out/setup.log 2>&1
say() { echo "[$(date -u +%H:%M:%S)] $*" | tee -a $W/out/log.txt; }
RC=1
finish() {
  say "packing the outputs"
  (cd /kaggle/working 2>/dev/null && python3 $W/code/pack.py) | tee -a $W/out/log.txt
  echo "{\"rc\": $RC}" > $W/out/done.json; say "finished (exit $RC)"; touch $W/out/DONE
}
trap finish EXIT
cat > $W/code/pack.py <<'PY'
# /kaggle/working -> one tar stream cut into 150 MB parts in /root/w/back/ (the SSH relay gives ~1 MB/s per connection, 15 Dec:
# many parts are pulled at once, then joined and unpacked on the runner)
import fnmatch, json, os, subprocess
skip = json.load(open('/root/w/code/back.json'))['skip']; files = []
for d, _, fs in os.walk('.'):
    for f in fs:
        p = os.path.relpath(os.path.join(d, f), '.')
        if os.path.islink(p) or any(fnmatch.fnmatch(p, s) for s in skip): continue
        files.append((p, os.path.getsize(p)))
files.sort()
for f in os.listdir('/root/w/back'): os.remove('/root/w/back/' + f)
open('/root/w/list.txt', 'w').write('\n'.join(p for p, _ in files) + '\n')
if files: subprocess.run('tar cf - -T /root/w/list.txt | split -b 150M -d -a 4 - /root/w/back/part.', shell=True, check=True)
print(f'packed {len(files)} files, {sum(s for _, s in files) / 1e9:.2f} GB, in {len(os.listdir("/root/w/back"))} parts', flush=True)
PY
set -e
say "machine: $(nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader); RAM $(free -g | awk '/Mem/{print $2}') GB; $(nproc) cores; disk $(df -h / | tail -1 | awk '{print $4}') free"
# the big video is fetched while the packages install (17 Dec: 9 minutes of waiting each time); run.py takes it from here, or fetches it itself
mkdir -p $W/pre; (python3 - <<'PY' >/dev/null 2>&1 &
import json, os, re, urllib.request
m = re.search(r'^NAMMA_FETCH = (".*")  # input links', open('/root/w/code/run.py').read(), re.M)
for x in json.loads(json.loads(m.group(1))):
    for f in x.get('cat', []):
        if len(f['urls']) != 1 or f.get('sha256'): continue
        d = '/root/w/pre/' + f['name']; n = 0
        with urllib.request.urlopen(f['urls'][0], timeout=60) as r, open(d + '.part', 'wb') as o:
            want = int(r.headers.get('Content-Length') or 0)
            while True:
                b = r.read(8 << 20)
                if not b: break
                o.write(b); n += len(b)
        os.rename(d + '.part', d) if n == want else os.remove(d + '.part')
PY
) || true
export DEBIAN_FRONTEND=noninteractive PIP_BREAK_SYSTEM_PACKAGES=1 PIP_ROOT_USER_ACTION=ignore PIP_DISABLE_PIP_VERSION_CHECK=1
export CUDA_HOME=${CUDA_HOME:-/usr/local/cuda}; export PATH=$CUDA_HOME/bin:$PATH
T0=$(date +%s)
apt-get update -qq
apt-get install -y -qq git ffmpeg curl wget gnupg python3-pip python3-dev python3-venv build-essential libgl1 libglib2.0-0 >/dev/null
NV=$(nvcc --version 2>/dev/null | grep -o 'release [0-9.]*' | cut -d' ' -f2 || true); say "nvcc ${NV:-missing}"
CAP=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader | head -1)                     # e.g. 12.0 (Blackwell), 8.9, 8.6
if [ -z "$NV" ] || { [ "${CAP%%.*}" -ge 12 ] && [ "$(printf '%s\n12.8\n' "$NV" | sort -V | head -1)" != "12.8" ]; }; then
  . /etc/os-release; REPO=ubuntu${VERSION_ID//./}; say "installing the CUDA 12.8 compiler ($REPO) for compute $CAP"
  wget -q https://developer.download.nvidia.com/compute/cuda/repos/$REPO/x86_64/cuda-keyring_1.1-1_all.deb && dpkg -i cuda-keyring_1.1-1_all.deb >/dev/null
  apt-get update -qq
  apt-get install -y -qq cuda-nvcc-12-8 cuda-cudart-dev-12-8 cuda-nvrtc-dev-12-8 cuda-cccl-12-8 cuda-nvtx-12-8 \
      cuda-profiler-api-12-8 libcublas-dev-12-8 libcusparse-dev-12-8 libcusolver-dev-12-8 libcurand-dev-12-8 libcufft-dev-12-8 >/dev/null \
    || apt-get install -y -qq cuda-toolkit-12-8 >/dev/null
  export CUDA_HOME=/usr/local/cuda-12.8; export PATH=$CUDA_HOME/bin:$PATH
  NV=$(nvcc --version 2>/dev/null | grep -o 'release [0-9.]*' | cut -d' ' -f2 || true); say "nvcc now ${NV:-missing}"
fi
export TORCH_CUDA_ARCH_LIST="$CAP" CUDA_ARCHITECTURES="${CAP/./}" CUDA_ARCH="$CAP" MAX_JOBS=$(nproc); say "CUDA code is built for $CAP (native)"
ln -sf "$(command -v python3)" /usr/local/bin/python
command -v pip >/dev/null || ln -sf "$(command -v pip3)" /usr/local/bin/pip
pip3 install -q torch==2.7.1 torchvision==0.22.1 --index-url https://download.pytorch.org/whl/cu128
pip3 install -q numpy opencv-python-headless scipy pillow huggingface_hub pandas matplotlib scikit-learn scikit-image tqdm requests uv psutil
say "base packages in $(( ($(date +%s) - T0) / 60 )) min; python $(python -V 2>&1 | cut -d' ' -f2); torch $(python -c 'import torch; print(torch.__version__, torch.cuda.get_device_name(0))'); ffmpeg $(ffmpeg -version | head -1 | cut -d' ' -f3)"
mkdir -p /kaggle/input /kaggle/working /kaggle/temp/input
cp -r $W/input/. /kaggle/temp/input/; cp $W/code/run.py /kaggle/temp/run.py
set +e
cd /kaggle/temp && python -u run.py > $W/out/run.log 2>&1; RC=$?
say "run.py ended with exit $RC after $(( ($(date +%s) - T0) / 60 )) min"
