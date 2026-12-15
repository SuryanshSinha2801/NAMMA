"""A trainer test's model as a normal tour page (owner, 15 Dec: "viewer link for that", the hotel room of the trainer test).
Runs on a GitHub runner, no GPU (.github/workflows/ply-tour.yml, settings v3/PLY_TOUR.json): the model (.ply, our own trainer) from
the private results dataset + the DL3DV scene's solved cameras and small photos (images_4: start views, spots, thumbnails) ->
make_tour.plan + build -> its own new folder in the tour Space. The cameras are normalised exactly as the trainer did (the same
pinhole sparse model rent4k_gh.py wrote, gsplat's own normalize.py), so spots and walk sit in the model. No mesh: walk mode has
the floor and the room box only. Nothing that is already published changes."""
import json, os, shutil, subprocess, sys, types
V = os.path.dirname(os.path.abspath(__file__)); FIN = os.path.join(os.path.dirname(V), 'final'); sys.path.insert(0, V); sys.path.insert(0, FIN)
import cv2, numpy as np
from huggingface_hub import HfApi, snapshot_download, hf_hub_download
import thin_model, undistort_pinhole as up, make_tour, tour_publish
cfg = json.load(open(f'{V}/PLY_TOUR.json')); tok = os.environ['HF_TOKEN']; api = HfApi(token=tok); user = api.whoami()['name']; repo = f'{user}/namma-v3-out'
S = cfg['scene']; run = os.path.abspath('run'); tour = f'{run}/tour'; small = cfg.get('images', 'images_4')
for x in ('full', 'images', 'sparse/0'): os.makedirs(f'{run}/{x}', exist_ok=True)
shutil.copy(hf_hub_download(repo, cfg['ply'], repo_type='dataset', token=tok, local_dir='dl_ply'), f'{run}/full/model.ply')
d = snapshot_download('DL3DV/DL3DV-Benchmark', repo_type='dataset', token=tok, local_dir='dl',
                      allow_patterns=[f'{S}/nerfstudio/colmap/sparse/0/*.bin', f'{S}/nerfstudio/{small}/*'])
src = f'{d}/{S}/nerfstudio'; cams, ims, pts = thin_model.read_model(f'{src}/colmap/sparse/0')
(cid, (mid, w0, h0, prm)), = cams.items(); assert mid == 4, mid
NK, W2, H2, _, _ = up.plan(prm, w0, h0); have = {os.path.splitext(f)[0]: f for f in os.listdir(f'{src}/{small}')}                    # as rent4k_gh.py
ims = {i: im for i, im in ims.items() if os.path.splitext(os.path.basename(im['name']))[0] in have}
for im in ims.values(): im['name'] = os.path.splitext(os.path.basename(im['name']))[0] + '.jpg'
thin_model.write_model(f'{run}/sparse/0', {cid: (1, W2, H2, (NK[0, 0], NK[1, 1], NK[0, 2], NK[1, 2]))}, ims, pts)
h1, w1 = cv2.imread(f'{src}/{small}/{next(iter(have.values()))}').shape[:2]; k = w1 / w0                                          # small photos, undistorted
NKs, Ws, Hs, Ks, Ds = up.plan([p * (k if j < 4 else 1) for j, p in enumerate(prm)], w1, h1); names = sorted(im['name'] for im in ims.values())
for n in names: cv2.imwrite(f'{run}/images/{n}', up.undistort(cv2.imread(f'{src}/{small}/{have[n[:-4]]}'), Ks, Ds, NKs, Ws, Hs), [cv2.IMWRITE_JPEG_QUALITY, 92])
print(len(names), 'photos', f'{Ws}x{Hs}', flush=True)
subprocess.run('git clone -q --depth 1 -b v1.5.3 https://github.com/nerfstudio-project/gsplat gsplat', shell=True, check=True); ex = os.path.abspath('gsplat/examples')
C, P = make_tour.colmap_cameras(f'{run}/sparse/0', ex)


class Parser:                                   # gsplat's Parser without pycolmap / torch: what make_tour.plan reads of it
    def __init__(self, data, **kw):
        self.camtoworlds, self.points = C, P; self.image_paths = [f'{data}/images/{n}' for n in names]; self.camera_ids = [1] * len(names)
        self.Ks_dict = {1: NKs}; self.imsize_dict = {1: (Ws, Hs)}; self.transform = np.eye(4)


m = types.ModuleType('datasets'); m.__path__ = []; c = types.ModuleType('datasets.colmap'); c.Parser = Parser; sys.modules.update({'datasets': m, 'datasets.colmap': c})
src_qa = open(f'{FIN}/v3_qa.py').read(); i = src_qa.index('def camera_up'); ns = dict(np=np); exec(src_qa[i:src_qa.index('\ndef ', i + 5)], ns)    # (v3_qa imports torch)
u = ns['camera_up'](C); floor = float(np.percentile(P @ u, 2)); json.dump(dict(up=u.tolist(), floor=floor, flipped=False), open(f'{run}/full/nav.json', 'w'))
from plyfile import PlyData
import to_splat
v = PlyData.read(f'{run}/full/model.ply')['vertex'].data; X = np.stack([v['x'], v['y'], v['z']], 1).astype(float)
json.dump(dict(matrix=to_splat.level_matrix(f'{run}/full/nav.json', X).tolist()), open(f'{run}/full/level.json', 'w'))
near = float(np.mean(np.linalg.norm(X - np.median(C[:, :3, 3], 0), axis=1) < 3 * np.ptp(C[:, :3, 3], 0).max())); print(len(v), 'splats, near the cameras', round(near, 3), flush=True)
make_tour.plan(ex, run, run, tour)
st = os.path.abspath('st'); pk = 'playcanvas@2.23.3 @playcanvas/supersplat-viewer@1.42.0 @playcanvas/splat-transform@3.10.3'               # as tour_publish.py
subprocess.run(f'mkdir -p {st} && cd {st} && npm init -y >/dev/null && npm i -s --no-audit --no-fund {pk}', shell=True, check=True)
make_tour.build(run, tour, f'{st}/node_modules/@playcanvas/supersplat-viewer/public', f'{st}/node_modules/.bin/splat-transform')
open(f'{tour}/CREDIT.txt', 'w').write('Test video and camera poses: DL3DV-10K benchmark (Ling et al., CVPR 2024), non-commercial use. Model: NAMMA, trained with gsplat (Apache-2.0).\n')
api.upload_file(path_or_fileobj=f'{tour}/tour.json', path_in_repo=f"{cfg['out']}/tour.json", repo_id=repo, repo_type='dataset')
os.environ['TOUR_KEEP_OTHER'] = '1'                                                        # removes nothing in the Space
tour_publish.publish(api, user, repo, cfg['run'], tour, url_path=f"{cfg['out']}/tour_url.txt")
