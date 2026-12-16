# 16 Dec 22:00: the CUDA image has no unzip; dpvo_prior.py's set-up line needs it for Eigen (before the build) and for the weights
# (after it), and its "&&" chain skipped the small pip packages. Put right on the machine while the build's first part compiles.
D=/kaggle/temp/v3/dpvo/DPVO; cd $D || { echo "no DPVO folder"; exit 0; }
date -u +%H:%M:%S; ls thirdparty 2>/dev/null | tr '\n' ' '; echo
if [ ! -d thirdparty/eigen-3.4.0/Eigen ]; then python3 -c "import zipfile; zipfile.ZipFile('eigen-3.4.0.zip').extractall('thirdparty')" && echo "Eigen unpacked: $(ls thirdparty/eigen-3.4.0 | wc -l) entries"; fi
(apt-get install -y -qq unzip >/dev/null 2>&1; which unzip) &
pip -q install numba einops pypose kornia plyfile yacs 2>&1 | tail -1
wait; which unzip || echo "unzip still missing"
python3 -c "import numba, einops, pypose, kornia, plyfile, yacs; print('small packages ok')" 2>&1 | tail -1
echo "== build so far"; ls -la build.log 2>/dev/null; grep -c "" build.log 2>/dev/null; grep -n -i -E "building '|error|fatal|Eigen" build.log | grep -v -i "werror|error_|errors=|-Wno|-I" | cut -c1-200 | tail -12
echo "== still building?"; ps -eo etimes,args | grep -E "pip install -v|cc1plus|nvcc" | grep -v grep | cut -c1-120 | head -5
ls -la dpvo.pth 2>/dev/null; ls build/lib*/ 2>/dev/null | head; date -u +%H:%M:%S
