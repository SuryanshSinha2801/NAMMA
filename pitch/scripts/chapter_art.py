"""Pictures of the speaker chapters, all drawn from the tour's own files. Writes pitch/public/img and src/data/match.json.

  python scripts/chapter_art.py COLLISION.glb            (from pitch/; needs numpy, opencv, trimesh, torch)

match.json : points that two pictures of the tour really share. Found with OpenCV's SIFT and kept only when they fit one
             camera geometry (fundamental matrix). The pipeline itself uses ALIKED and LightGlue; this only draws the idea.
mesh.webp  : the tour's collision mesh, drawn from the same camera as walk/00.webp (pose in site/media/room.json).
blob-N.webp: that picture painted with N soft blobs (flat Gaussians fitted to it), to show what a splat is."""
import json, sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parents[1]; MEDIA = HERE.parent / 'site/media'; IMG = HERE / 'public/img'
W, H, TAN = 1152, 720, np.tan(np.radians(71.4 / 2))


def match():
    a, b = cv2.imread(str(MEDIA / 'img/room.webp')), cv2.imread(str(MEDIA / 'walk/35.webp'))
    a, b = cv2.resize(a, (W, H), interpolation=cv2.INTER_AREA), cv2.resize(b, (W, H))
    s = cv2.SIFT_create(8000); (ka, da), (kb, db) = [s.detectAndCompute(cv2.cvtColor(i, cv2.COLOR_BGR2GRAY), None) for i in (a, b)]
    m = [x for x, y in cv2.BFMatcher().knnMatch(da, db, k=2) if x.distance < 0.78 * y.distance]
    A, B = np.float32([ka[x.queryIdx].pt for x in m]), np.float32([kb[x.trainIdx].pt for x in m])
    _, ok = cv2.findFundamentalMat(A, B, cv2.FM_RANSAC, 1.2, 0.999); ok = ok.ravel() > 0; A, B = A[ok], B[ok]
    keep = []                                                                        # spread out: nothing closer than 16 px
    for i in range(len(A)):
        if all(np.hypot(*(A[i] - A[j])) > 16 for j in keep): keep.append(i)
    def strong(k, d, n=260):
        out = []
        for p in sorted(k, key=lambda p: -p.response):
            if all((p.pt[0] - q[0]) ** 2 + (p.pt[1] - q[1]) ** 2 > 14 ** 2 for q in out): out.append(p.pt)
            if len(out) == n: break
        return [[round(x), round(y)] for x, y in out]
    data = {'w': W, 'h': H, 'a': strong(ka, da), 'b': strong(kb, db), 'pairs': [[*map(round, map(float, (*A[i], *B[i])))] for i in keep]}
    (HERE / 'src/data/match.json').write_text(json.dumps(data, separators=(',', ':')))
    print('match', len(m), 'kept', len(keep))


def camera():
    c = json.loads((MEDIA / 'room.json').read_text())['cams'][0]; p, f = np.array(c[:3]), np.array(c[3:6]); f /= np.linalg.norm(f)
    r = np.cross(f, [0, 1, 0]); r /= np.linalg.norm(r); return p, np.stack([r, np.cross(r, f), f])


def mesh(path):
    import trimesh
    m = trimesh.load(path, force='mesh'); v = np.asarray(m.vertices, float); print('mesh', v.min(0).round(2), v.max(0).round(2), len(m.faces))
    p, R = camera(); q = (v - p) @ R.T; foc = W / 2 / TAN; S = 2
    tri = q[m.faces]; tri = tri[(tri[:, :, 2] > 0.08).all(1)]; order = np.argsort(-tri[:, :, 2].mean(1)); tri = tri[order]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]); n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-9
    uv = np.stack([W / 2 + foc * tri[:, :, 0] / tri[:, :, 2], H / 2 - foc * tri[:, :, 1] / tri[:, :, 2]], 2) * S
    im = np.zeros((H * S, W * S, 3), np.uint8); im[:] = (29, 26, 27)
    light = np.abs(n @ (np.array([0.35, 0.75, -0.55]) / 0.993)); lo, hi = np.array([60, 66, 70.]), np.array([190, 214, 222.])
    for t, l, z in zip(uv, light, tri[:, :, 2].mean(1)):
        c = lo + (hi - lo) * min(1, l) ** 0.9; poly = np.clip(np.round(t), -20000, 20000).astype(np.int32)
        cv2.fillConvexPoly(im, poly, c.tolist()); cv2.polylines(im, [poly], True, (c * 0.62).tolist(), 1, cv2.LINE_AA)
    cv2.imwrite(str(IMG / 'mesh.webp'), cv2.resize(im, (W, H), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_WEBP_QUALITY, 80])


def blobs():
    import torch
    dev = 'cuda' if torch.cuda.is_available() else 'cpu'; w, h = 576, 360
    t = torch.tensor(cv2.cvtColor(cv2.resize(cv2.imread(str(MEDIA / 'walk/00.webp')), (w, h), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB) / 255., dtype=torch.float32, device=dev)
    ys, xs = torch.meshgrid(torch.arange(h, device=dev) + 0.5, torch.arange(w, device=dev) + 0.5, indexing='ij'); flat = torch.stack([xs, ys], -1).reshape(-1, 2)
    g = cv2.GaussianBlur(np.abs(cv2.Laplacian(t.mean(-1).cpu().numpy(), cv2.CV_32F)), (0, 0), 3); g = (g / g.max()) ** 0.7 + 0.05
    for n in (30, 300, 3000):
        rng = np.random.default_rng(3); i = rng.choice(w * h, n, replace=False, p=(g / g.sum()).ravel())
        pos = torch.tensor(np.stack([i % w, i // w], 1) + 0.5, dtype=torch.float32, device=dev).requires_grad_()
        s0 = np.sqrt(w * h / n) * 0.55; logs = torch.full((n, 2), float(np.log(s0)), device=dev, requires_grad=True); rot = (torch.rand(n, device=dev) * 3.14).requires_grad_()
        col = t.reshape(-1, 3)[torch.tensor(i, device=dev)].clone().requires_grad_(); a = torch.zeros(n, device=dev, requires_grad=True)
        opt = torch.optim.Adam([{'params': [pos], 'lr': s0 * 0.04}, {'params': [logs], 'lr': 0.03}, {'params': [rot], 'lr': 0.03}, {'params': [col, a], 'lr': 0.02}])
        def draw(pix):                                                               # soft blobs, each weighed by its own reach
            d = pix[:, None] - pos[None]; c, s = torch.cos(rot), torch.sin(rot); u = (d[..., 0] * c + d[..., 1] * s) / logs[:, 0].exp(); v = (-d[..., 0] * s + d[..., 1] * c) / logs[:, 1].exp()
            k = torch.exp(-0.5 * (u * u + v * v) + a); return (k @ col) / (k.sum(1, keepdim=True) + 1e-4)
        for step in range(1500):
            j = torch.randint(0, w * h, (6000,), device=dev); loss = (draw(flat[j]) - t.reshape(-1, 3)[j]).abs().mean(); opt.zero_grad(); loss.backward(); opt.step()
        with torch.no_grad(): out = torch.cat([draw(q) for q in flat.split(8000)]).reshape(h, w, 3).clamp(0, 1).cpu().numpy()
        print('blobs', n, 'mean error', float(np.abs(out - t.cpu().numpy()).mean()).__round__(4))
        cv2.imwrite(str(IMG / f'blob-{n}.webp'), cv2.cvtColor((cv2.resize(out, (W, H), interpolation=cv2.INTER_CUBIC).clip(0, 1) * 255).astype(np.uint8), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_WEBP_QUALITY, 78])


if __name__ == '__main__':
    match(); mesh(sys.argv[1]); blobs()
