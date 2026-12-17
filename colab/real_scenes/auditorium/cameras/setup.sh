set -ex
mkdir -p /w/v /w/log; cd /w
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq; apt-get install -y -qq ffmpeg aria2 python3-venv python3-dev build-essential ninja-build libgl1 libglib2.0-0 rsync unzip >/dev/null
echo APT_DONE
curl -LsSf https://astral.sh/uv/install.sh | sh; export PATH=$HOME/.local/bin:$PATH
uv venv -p 3.10 /w/sfm; uv venv -p 3.10 /w/gs
(. /w/gs/bin/activate; uv pip install torch==2.4.1 torchvision==0.19.1 --index-url https://download.pytorch.org/whl/cu124; uv pip install pip wheel ninja "setuptools<81" "numpy<2" jaxtyping rich plyfile; uv pip install gsplat==1.5.3 --index-url https://docs.gsplat.studio/whl/pt24cu124; git clone -q --depth 1 -b v1.5.3 https://github.com/nerfstudio-project/gsplat /w/gsplat; cd /w/gsplat/examples; pip install -q --no-build-isolation -r requirements.txt; python -c "import gsplat,fused_ssim,fused_bilagrid,torch;print('GS_OK',gsplat.__version__,torch.cuda.is_available())") > /w/log/gs.log 2>&1 &
(. /w/sfm/bin/activate; uv pip install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cu124; uv pip install numpy scipy opencv-python-headless pycolmap pyceres kornia h5py tqdm "git+https://github.com/cvg/LightGlue.git"; python - <<'P'
import torch,pycolmap
from lightglue import ALIKED,LightGlue
ALIKED(max_num_keypoints=2048).eval().cuda(); LightGlue(features='aliked').eval().cuda()
print('SFM_OK',pycolmap.__version__,torch.cuda.is_available(),[x for x in dir(pycolmap) if 'lobal' in x or 'otation' in x or 'ravity' in x])
P
) > /w/log/sfm.log 2>&1 &
wait; echo SETUP_DONE
