import argparse, json, os, shutil, sys, types, numpy as np
a = argparse.ArgumentParser()
for x in ('fin', 'ply', 'sparse', 'images', 'run'): a.add_argument('--' + x, required=True)
a.add_argument('--transform'); a.add_argument('--scale', type=float); a.add_argument('--public'); a.add_argument('--st', default='splat-transform')
a = a.parse_args(); F = os.path.abspath(a.fin); sys.path.insert(0, F)
import thin_model, to_splat; from plyfile import PlyData
R = os.path.abspath(a.run); T = f'{R}/tour'; os.makedirs(f'{R}/full', exist_ok=True); os.makedirs(T, exist_ok=True)
if os.path.abspath(a.ply) != f'{R}/full/model.ply': shutil.copy(a.ply, f'{R}/full/model.ply')
cams, ims, pts = thin_model.read_model(a.sparse)
ids = sorted((i for i in ims if os.path.exists(f"{a.images}/{ims[i]['name']}")), key=lambda i: ims[i]['name'])
assert len(ids) > 20, 'sparse names do not match the images folder'
def c2w(qt):
    w, x, y, z, *t = qt; M = np.eye(4); M[:3, 3] = t
    M[:3, :3] = [[1-2*y*y-2*z*z, 2*x*y-2*w*z, 2*z*x+2*w*y], [2*x*y+2*w*z, 1-2*x*x-2*z*z, 2*y*z-2*w*x], [2*z*x-2*w*y, 2*y*z+2*w*x, 1-2*x*x-2*y*y]]
    return np.linalg.inv(M)
C = np.stack([c2w(ims[i]['qt']) for i in ids]); P = np.array([p['xyz'] for p in pts.values()], float)
if a.transform:  # 4x4 raw COLMAP -> .ply world, only if the trainer normalised
    N = json.load(open(a.transform)); N = np.array(N['transform'] if isinstance(N, dict) else N, float)
    C = N @ C; C[:, :3, :3] /= np.linalg.norm(C[:, :3, :1], axis=1, keepdims=True); P = P @ N[:3, :3].T + N[:3, 3]
mid, W, H, prm = cams[ims[ids[0]]['cam']]; assert mid == 1, 'use the undistorted PINHOLE model'
K = np.array([[prm[0], 0, prm[2]], [0, prm[1], prm[3]], [0, 0, 1.]])
v = PlyData.read(f'{R}/full/model.ply')['vertex'].data; X = np.stack([v['x'], v['y'], v['z']], 1).astype(float)
ext = np.ptp(C[:, :3, 3], 0).max(); near = np.mean(np.linalg.norm(X - np.median(C[:, :3, 3], 0), axis=1) < 3 * ext)
print('splats near cameras', round(float(near), 3)); assert near > .5, '.ply and cameras are in different worlds: pass --transform'
x = C[:, :3, 0]; u = np.linalg.eigh(x.T @ x)[1][:, 0]; u = u if u @ (-C[:, :3, 1].mean(0)) > 0 else -u
nav = dict(up=u.tolist(), floor=float(np.percentile(P @ u, 2)), flipped=False); json.dump(nav, open(f'{R}/full/nav.json', 'w'))
json.dump(dict(matrix=to_splat.level_matrix(nav, X).tolist()), open(f'{R}/full/level.json', 'w'))
class Parser:
    def __init__(s, *_, **k):
        s.camtoworlds, s.points, s.transform = C, P, np.eye(4); s.image_paths = [f"{os.path.abspath(a.images)}/{ims[i]['name']}" for i in ids]
        s.camera_ids = [1] * len(ids); s.Ks_dict = {1: K}; s.imsize_dict = {1: (W, H)}
m = types.ModuleType('datasets'); m.__path__ = []; c = types.ModuleType('datasets.colmap'); c.Parser = Parser; sys.modules.update({'datasets': m, 'datasets.colmap': c})
src = open(f'{F}/make_tour.py').read(); old = 's = float(1.35 / max(np.median(C[:, :3, 3] @ R[1] + t[1]), 1e-6))'; assert src.count(old) == 1
if a.scale: src = src.replace(old, f's = {a.scale!r}')  # metres per .ply unit, in memory only
mt = types.ModuleType('make_tour'); mt.__file__ = f'{F}/make_tour.py'; sys.modules['make_tour'] = mt; exec(compile(src, mt.__file__, 'exec'), mt.__dict__)
if os.environ.get('SPOTS'): mt.spot_frames = lambda *_, **k: [int(x) for x in os.environ['SPOTS'].split(',')]
mt.plan(F, R, R, T)
if a.public: mt.build(R, T, a.public, a.st)
