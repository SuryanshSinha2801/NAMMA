echo "== upgrade pip"; python -m pip install -q -U pip setuptools wheel 2>&1 | tail -3; python -m pip -V; hash -r; pip -V
echo "== forks by the job's own lines"
fork(){ for i in 1 2 3; do python -m pip install -q --no-deps "git+https://github.com/$1@$2" && return 0; python -m pip install -q --no-deps "https://github.com/$1/archive/$2.zip" && return 0; sleep 20; done; echo "COULD NOT INSTALL $1"; return 1; }
fork nerfstudio-project/nerfview 4538024fe0d15fd1a0e4d760f3695fc44ca72787; fork rmbrualla/pycolmap cc7ea4b7301720ac29287dbe450952511b32125e
sed -i "s/np.uint64(-1)/np.uint64(np.iinfo(np.uint64).max)/" $(python -c "import importlib.util as u; print(u.find_spec('pycolmap').submodule_search_locations[0])")/scene_manager.py
echo "== after"; python -m pip list 2>/dev/null | grep -i -E "colmap|nerfview|^pip |setuptools"
python -c "from pycolmap import SceneManager; import nerfview; print('SceneManager and nerfview import')" 2>&1 | tail -2
ls /kaggle/temp/v3/gsplat/examples/simple_trainer.py && cd /kaggle/temp/v3/gsplat/examples && python -c "import simple_trainer; print('simple_trainer imports')" 2>&1 | tail -3
