#!/bin/bash
# Rented-GPU 4K test, machine side (started over SSH by v3/rent4k_gh.py; owner 15 Dec: "real 4K, not compromised").
# Everything lives in /root/w (not /workspace: that folder is autosaved and billed as storage). No tokens on this machine.
# Inputs (copied in by the runner): /root/w/data_4k/{images,sparse/0}, /root/w/data_base/{images,sparse/0}, /root/w/code/*, /root/w/cfg.json
# Output: /root/w/out/ (log.txt, report.json, crops), /root/w/out/DONE when finished (also after a failure).
W=/root/w; mkdir -p $W/out; date +%s > $W/start; exec >> $W/out/setup.log 2>&1
say() { echo "[$(date -u +%H:%M:%S)] $*" | tee -a $W/out/log.txt; }
trap 'say "finished (exit $?)"; touch $W/out/DONE' EXIT
set -e
say "machine: $(nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader)"
export CUDA_HOME=${CUDA_HOME:-/usr/local/cuda}; export PATH=$CUDA_HOME/bin:$PATH
NV=$(nvcc --version 2>/dev/null | grep -o 'release [0-9.]*' | cut -d' ' -f2 || true); say "nvcc ${NV:-missing}"
if [ -z "$NV" ]; then                                                       # no compiler on the image: NVIDIA's own 12.8 one (apt, Ubuntu 22.04)
  say "no nvcc: installing CUDA 12.8 compiler and headers from NVIDIA's apt repository"
  apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq wget gnupg >/dev/null
  wget -q https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2204/x86_64/cuda-keyring_1.1-1_all.deb && dpkg -i cuda-keyring_1.1-1_all.deb >/dev/null
  apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq cuda-nvcc-12-8 cuda-cudart-dev-12-8 cuda-nvrtc-dev-12-8 libcublas-dev-12-8 \
      libcusparse-dev-12-8 libcusolver-dev-12-8 libcurand-dev-12-8 >/dev/null
  export CUDA_HOME=/usr/local/cuda-12.8; export PATH=$CUDA_HOME/bin:$PATH
  NV=$(nvcc --version 2>/dev/null | grep -o 'release [0-9.]*' | cut -d' ' -f2 || true); say "nvcc now ${NV:-still missing}"
  [ -n "$NV" ] || exit 3
fi
# a 5090 is compute 12.0: native code needs nvcc >= 12.8; older compilers build 9.0 PTX that the driver compiles for the card
if [ "$(printf '%s\n12.8\n' "$NV" | sort -V | head -1)" = "12.8" ]; then ARCH="12.0"; else ARCH="9.0+PTX"; fi
export TORCH_CUDA_ARCH_LIST="$ARCH"; say "building CUDA code for $ARCH"
command -v pip3 >/dev/null || (apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-pip python3-dev git >/dev/null)
command -v git >/dev/null || (apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq git >/dev/null)
T0=$(date +%s)
pip3 install -q --upgrade pip
pip3 install -q torch==2.7.1 torchvision==0.22.1 --index-url https://download.pytorch.org/whl/cu128      # first PyTorch with 5090 (sm_120) kernels
echo "torch==2.7.1" > $W/pin.txt
pip3 install -q -c $W/pin.txt ninja gsplat==1.5.3 tyro "torchmetrics[image]" tensorboard tensorly scikit-learn "imageio[ffmpeg]" pyyaml \
    matplotlib splines plyfile scikit-image opencv-python-headless viser
pip3 install -q --no-deps "git+https://github.com/nerfstudio-project/nerfview@4538024fe0d15fd1a0e4d760f3695fc44ca72787" \
    "git+https://github.com/rmbrualla/pycolmap@cc7ea4b7301720ac29287dbe450952511b32125e"
sed -i "s/np.uint64(-1)/np.uint64(np.iinfo(np.uint64).max)/" $(python3 -c "import importlib.util as u; print(u.find_spec('pycolmap').submodule_search_locations[0])")/scene_manager.py
git clone -q --depth 1 -b v1.5.3 https://github.com/nerfstudio-project/gsplat $W/gsplat && touch $W/gsplat/examples/datasets/__init__.py
pip3 install -q --no-build-isolation "git+https://github.com/rahul-goel/fused-ssim@328dc9836f513d00c4b5bc38fe30478b4435cbb5" || say "fused-ssim did not build: pure-torch SSIM"
say "packages in $(( ($(date +%s) - T0) / 60 )) min; torch $(python3 -c 'import torch; print(torch.__version__, torch.cuda.get_device_name(0))')"
python3 $W/code/gsplat_warm.py | tee -a $W/out/log.txt
set +e
python3 $W/code/rent4k.py
