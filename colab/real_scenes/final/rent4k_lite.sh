#!/bin/bash
# Rented-GPU 4K test with LiteGS (MooreThreads/LiteGS, Inria 3DGS licence: non-commercial, used for testing with credit), machine
# side. Started over SSH by v3/rent4k_gh.py when RENT4K.json says trainer "litegs" (owner 15 Dec: research first, then "yes").
# Everything lives in /root/w (not /workspace: autosaved and billed). No tokens on this machine.
# Inputs: /root/w/data/{images,sparse/0} (4K photos, undistorted, PINHOLE with a centred principal point: LiteGS ignores cx, cy),
#         /root/w/code/*, /root/w/cfg.json.   Output: /root/w/out/ (log.txt, report.json, crops), /root/w/out/DONE at the end.
W=/root/w; mkdir -p $W/out; date +%s > $W/start; exec >> $W/out/setup.log 2>&1
say() { echo "[$(date -u +%H:%M:%S)] $*" | tee -a $W/out/log.txt; }
trap 'say "finished (exit $?)"; touch $W/out/DONE' EXIT
set -e
say "machine: $(nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader); RAM $(free -g | awk '/Mem/{print $2}') GB; $(nproc) cores"
export CUDA_HOME=${CUDA_HOME:-/usr/local/cuda}; export PATH=$CUDA_HOME/bin:$PATH
NV=$(nvcc --version 2>/dev/null | grep -o 'release [0-9.]*' | cut -d' ' -f2 || true); say "nvcc ${NV:-missing}"
# Blackwell is compute 12.0: only nvcc >= 12.8 makes code for it, and fused-ssim (which LiteGS needs) builds for the detected card,
# so on the 15 Dec run it failed with the image's 12.1. NVIDIA's own 12.8 compiler from their apt repository.
if [ -z "$NV" ] || [ "$(printf '%s\n12.8\n' "$NV" | sort -V | head -1)" != "12.8" ]; then
  . /etc/os-release; REPO=ubuntu${VERSION_ID//./}; say "installing the CUDA 12.8 compiler ($REPO)"
  apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq wget gnupg >/dev/null
  wget -q https://developer.download.nvidia.com/compute/cuda/repos/$REPO/x86_64/cuda-keyring_1.1-1_all.deb && dpkg -i cuda-keyring_1.1-1_all.deb >/dev/null
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq cuda-nvcc-12-8 cuda-cudart-dev-12-8 cuda-nvrtc-dev-12-8 cuda-cccl-12-8 cuda-nvtx-12-8 \
      cuda-profiler-api-12-8 libcublas-dev-12-8 libcusparse-dev-12-8 libcusolver-dev-12-8 libcurand-dev-12-8 libcufft-dev-12-8 >/dev/null \
    || DEBIAN_FRONTEND=noninteractive apt-get install -y -qq cuda-toolkit-12-8 >/dev/null
  export CUDA_HOME=/usr/local/cuda-12.8; export PATH=$CUDA_HOME/bin:$PATH
  NV=$(nvcc --version 2>/dev/null | grep -o 'release [0-9.]*' | cut -d' ' -f2 || true); say "nvcc now ${NV:-missing}"
fi
[ "$(printf '%s\n12.8\n' "$NV" | sort -V | head -1)" = "12.8" ] || { say "no CUDA 12.8 compiler: LiteGS cannot be built for this card"; exit 3; }
export TORCH_CUDA_ARCH_LIST="12.0" CUDA_ARCHITECTURES="120"; say "building CUDA code for 12.0 (native)"
command -v pip3 >/dev/null || (apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-pip python3-dev >/dev/null)
command -v git >/dev/null || (apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq git >/dev/null)
T0=$(date +%s)
pip3 install -q --upgrade pip
pip3 install -q torch==2.7.1 torchvision==0.22.1 --index-url https://download.pytorch.org/whl/cu128      # first PyTorch with sm_120 kernels
echo "torch==2.7.1" > $W/pin.txt
pip3 install -q -c $W/pin.txt ninja setuptools wheel plyfile tqdm pillow opencv-python-headless matplotlib "torchmetrics[image]" gsplat==1.5.3
git clone -q https://github.com/MooreThreads/LiteGS $W/LiteGS && cd $W/LiteGS && git checkout -q eb120335bf2b && git submodule -q update --init --recursive
for s in simple-knn fused_ssim gaussian_raster; do
  pip3 install -q --no-build-isolation $W/LiteGS/litegs/submodules/$s && say "built $s" || { say "LiteGS part $s did not build"; exit 4; }
done
say "packages in $(( ($(date +%s) - T0) / 60 )) min; torch $(python3 -c 'import torch; print(torch.__version__, torch.cuda.get_device_name(0))')"
python3 $W/code/gsplat_warm.py | tee -a $W/out/log.txt          # gsplat only renders for the scoring (same scorer for every model)
set +e
python3 $W/code/rent4k_lite.py
