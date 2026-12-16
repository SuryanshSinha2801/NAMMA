echo "== which"; which -a python python3 pip pip3 2>&1; python -V; pip -V
echo "== sys.path"; python -c "import sys; print(sys.path)"
echo "== pip sees"; pip list 2>/dev/null | grep -i -E "colmap|nerfview|gsplat|setuptools|^pip |wheel|numpy|torch "
echo "== pip show -f pycolmap"; pip show -f pycolmap 2>&1 | head -24
echo "== files"; ls -d /usr/local/lib/python3*/dist-packages/*colmap* /usr/lib/python3/dist-packages/*colmap* /usr/local/lib/python3*/dist-packages/*nerfview* 2>&1 | head
echo "== find_spec here ($(pwd))"; python -c "import importlib.util as u; print(u.find_spec('pycolmap'))"
echo "== find_spec in /kaggle/temp"; cd /kaggle/temp 2>/dev/null && python -c "import importlib.util as u; print(u.find_spec('pycolmap'))"; ls /kaggle/temp | head -20
echo "== install once more, loud"; cd /root; pip install --no-deps "https://github.com/rmbrualla/pycolmap/archive/cc7ea4b7301720ac29287dbe450952511b32125e.zip" 2>&1 | tail -12
echo "== after"; pip show -f pycolmap 2>&1 | head -16; python -c "import importlib.util as u; print(u.find_spec('pycolmap'))"
echo "== env"; env | grep -i -E "^PIP|^PYTHON|VIRTUAL|CONDA" ; pip config list 2>&1 | head
