#!/bin/bash
# Our own trainer, A/B test on a rented GPU (owner 15 Dec: "trainer should be commercial, our own, take inspiration and fixes from
# LiteGS and others; test something that won't cost much but gives the score early"). Machine side, started by v3/rent4k_gh.py
# when RENT4K.json says trainer "gsplat_ab". Only commercially usable code: gsplat 1.5.3 (Apache-2.0), fused-ssim (MIT),
# PyTorch (BSD). LiteGS / Taming / 3DGS code is NOT used, only published ideas. No tokens on this machine.
# Inputs: /root/w/data/{images,sparse/0} (4K photos undistorted to a centred pinhole, same as the LiteGS runs), /root/w/code/*,
# /root/w/cfg.json. Output: /root/w/out/ (log.txt, report.json), /root/w/out/DONE at the end.
W=/root/w; mkdir -p $W/out; date +%s > $W/start; exec >> $W/out/setup.log 2>&1
say() { echo "[$(date -u +%H:%M:%S)] $*" | tee -a $W/out/log.txt; }
trap 'say "finished (exit $?)"; touch $W/out/DONE' EXIT
set -e
say "machine: $(nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader); RAM $(free -g | awk '/Mem/{print $2}') GB; $(nproc) cores"
export CUDA_HOME=${CUDA_HOME:-/usr/local/cuda}; export PATH=$CUDA_HOME/bin:$PATH
NV=$(nvcc --version 2>/dev/null | grep -o 'release [0-9.]*' | cut -d' ' -f2 || true); say "nvcc ${NV:-missing}"
CAP=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader | head -1)                     # e.g. 12.0 (Blackwell), 8.9, 8.6
if [ "${CAP%%.*}" -ge 12 ] && { [ -z "$NV" ] || [ "$(printf '%s\n12.8\n' "$NV" | sort -V | head -1)" != "12.8" ]; }; then
  . /etc/os-release; REPO=ubuntu${VERSION_ID//./}; say "installing the CUDA 12.8 compiler ($REPO) for compute $CAP"
  apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq wget gnupg >/dev/null
  wget -q https://developer.download.nvidia.com/compute/cuda/repos/$REPO/x86_64/cuda-keyring_1.1-1_all.deb && dpkg -i cuda-keyring_1.1-1_all.deb >/dev/null
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq cuda-nvcc-12-8 cuda-cudart-dev-12-8 cuda-nvrtc-dev-12-8 cuda-cccl-12-8 cuda-nvtx-12-8 \
      cuda-profiler-api-12-8 libcublas-dev-12-8 libcusparse-dev-12-8 libcusolver-dev-12-8 libcurand-dev-12-8 libcufft-dev-12-8 >/dev/null \
    || DEBIAN_FRONTEND=noninteractive apt-get install -y -qq cuda-toolkit-12-8 >/dev/null
  export CUDA_HOME=/usr/local/cuda-12.8; export PATH=$CUDA_HOME/bin:$PATH
  NV=$(nvcc --version 2>/dev/null | grep -o 'release [0-9.]*' | cut -d' ' -f2 || true); say "nvcc now ${NV:-missing}"
fi
export TORCH_CUDA_ARCH_LIST="$CAP" CUDA_ARCHITECTURES="${CAP/./}"; say "building CUDA code for $CAP (native)"
command -v pip3 >/dev/null || (apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-pip python3-dev >/dev/null)
command -v git >/dev/null || (apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq git >/dev/null)
T0=$(date +%s)
pip3 install -q --upgrade pip
pip3 install -q torch==2.7.1 torchvision==0.22.1 --index-url https://download.pytorch.org/whl/cu128
echo "torch==2.7.1" > $W/pin.txt
pip3 install -q -c $W/pin.txt ninja gsplat==1.5.3 tyro "torchmetrics[image]" tensorboard tensorly scikit-learn "imageio[ffmpeg]" pyyaml \
    matplotlib splines plyfile scikit-image opencv-python-headless viser
pip3 install -q --no-deps "git+https://github.com/nerfstudio-project/nerfview@4538024fe0d15fd1a0e4d760f3695fc44ca72787" \
    "git+https://github.com/rmbrualla/pycolmap@cc7ea4b7301720ac29287dbe450952511b32125e"
sed -i "s/np.uint64(-1)/np.uint64(np.iinfo(np.uint64).max)/" $(python3 -c "import importlib.util as u; print(u.find_spec('pycolmap').submodule_search_locations[0])")/scene_manager.py
git clone -q --depth 1 -b v1.5.3 https://github.com/nerfstudio-project/gsplat $W/gsplat && touch $W/gsplat/examples/datasets/__init__.py
pip3 install -q --no-build-isolation "git+https://github.com/rahul-goel/fused-ssim@328dc9836f513d00c4b5bc38fe30478b4435cbb5" && say "fused-ssim built" \
  || say "fused-ssim did not build: pure-torch SSIM (slower)"
# gsplat 1.5.3 bug (NOTES.md, 25 Oct): 'step % self.reset_every == 0 & step > 0' is always False, so the 3DGS opacity reset that
# clears floaters never runs in the default strategy. Fixed in the installed copy:
D=$(python3 -c "import gsplat, os; print(os.path.dirname(gsplat.__file__))")/strategy/default.py
sed -i -E 's/% self\.reset_every == 0 & step > 0/% self.reset_every == 0 and step > 0/' $D
grep -q "reset_every == 0 and step > 0" $D && say "gsplat opacity-reset bug fixed" || say "WARNING: opacity-reset line not found, not patched"
say "packages in $(( ($(date +%s) - T0) / 60 )) min; torch $(python3 -c 'import torch; print(torch.__version__, torch.cuda.get_device_name(0))')"
python3 $W/code/gsplat_warm.py | tee -a $W/out/log.txt
set +e
export PIP_CONSTRAINT=$W/pin.txt PIP_BREAK_SYSTEM_PACKAGES=1
python3 $W/code/$(cat $W/code/main.txt 2>/dev/null || echo rent_ab.py)      # rent_ab.py or rent_fix.py
