"""Rented-GPU 4K test with LiteGS, machine side after setup (final/rent4k_lite.sh). Research of 15 Dec (ROUND3_LOG): the best 4K
results come from full-resolution training run to the END of its schedule (30k steps), and LiteGS had the best PSNR on Tanks &
Temples at 4K. One room (DL3DV-Benchmark #44: 411 real 4K photos, DL3DV's cameras; non-commercial, testing only), every 8th photo
held out (LiteGS's own split: by name, index % 8 == 0), runs in cfg['runs'] order, each to its full step count:
  e.g. 1440  - photos at 1,440 px (our tour's size), 1.5 M splats   |   4k - the whole photos, 4 M splats   |   4k_1.5m
With a time budget (max_min) a run that would not finish in the time left is skipped, never cut (a cut run is what spoiled the
15 Dec gsplat test); with max_min null (owner 15 Dec: "we need the full model") every run trains to the end.
Every model is scored the same way, on the held-out photos AT FULL 4K, rendered by gsplat from LiteGS's standard 3DGS .ply:
PSNR, SSIM, LPIPS (alex) and PSNR of each photo's most detailed 1,024 px square. Self-check: LiteGS's own held-out PSNR (at the
run's own resolution) next to ours. Crops photo | first run | second run for an eye check. report.json after every stage."""
import glob, json, math, os, re, subprocess, sys, time
W = '/root/w'; OUT = f'{W}/out'; cfg = json.load(open(f'{W}/cfg.json')); T0 = time.time(); LG = f'{W}/LiteGS'
rep = dict(cfg=cfg, trainer='LiteGS eb120335bf2b (MooreThreads, Inria 3DGS licence)', runs={})
sys.path.insert(0, f'{W}/code'); import thin_model


def say(*a):
    m = f'[{time.strftime("%H:%M:%S", time.gmtime())}] ' + ' '.join(map(str, a)); print(m, flush=True); open(f'{OUT}/log.txt', 'a').write(m + '\n')


def save(): json.dump(rep, open(f'{OUT}/report.json', 'w'), indent=1)


START = float(open(f'{W}/start').read())                                                     # max_min None (owner 15 Dec): no time cap
END = START + 60 * cfg['max_min'] - 15 * 60 if cfg.get('max_min') else float('inf')        # else 15 min kept for scoring and copying back
cams, ims, _ = thin_model.read_model(f'{W}/data/sparse/0'); names = sorted(im['name'] for im in ims.values())
n_train = sum(1 for i in range(len(names)) if i % 8); last_epoch = int(cfg['iterations'] / n_train) - 1
say(f'{len(names)} photos, {n_train} to train, {len(names) - n_train} held out; {cfg["iterations"]} steps = {last_epoch + 1} passes')
pace = None                                                                                     # minutes per 1k steps per megapixel
for r in cfg['runs']:
    name, res, prims = r['name'], r['res'], r['prims']; out = f'{W}/res_{name}'; left = (END - time.time()) / 60
    w0 = cams[next(iter(cams))][1]; h0 = cams[next(iter(cams))][2]; mp = (w0 * h0 if res == 1 else res * res * h0 / w0) / 1e6
    guess = pace * mp * cfg['iterations'] / 1000 * (prims / 1.5e6) ** 0.3 if pace else None
    if left < 8 or (guess and guess * 1.15 > left):
        say(name, f'skipped: {left:.0f} min left, needs ~{guess or 0:.0f}'); rep['runs'][name] = dict(skipped=True, left_min=round(left)); save(); continue
    c = (f'cd {LG} && {"" if left == float("inf") else f"timeout {int(left * 60)} "}python3 example_train.py -s {W}/data -i images -m {out} --eval --sh_degree 3 -r {res} '
         f'--iterations {cfg["iterations"]} --position_lr_max_steps {cfg["iterations"]} --target_primitives {prims} '
         f'--test_epochs {last_epoch} > {out}.log 2>&1')
    say(name, f'training: {res if res != 1 else "full"} px, {prims} splats, {cfg["iterations"]} steps'); t = time.time()
    rc = subprocess.run(c, shell=True).returncode; mins = (time.time() - t) / 60; log = open(f'{out}.log', errors='ignore').read()
    ply = f'{out}/point_cloud/finish/point_cloud.ply'; ok = rc == 0 and os.path.exists(ply)
    own = {m.group(1): float(m.group(2)) for m in re.finditer(r'(Trainingset|Testset) Evaluating: PSNR (?:tensor\()?([0-9.]+)', log)}
    took = re.search(r'takes:\s*([0-9.]+)', log)
    rep['runs'][name] = dict(res=res, prims=prims, rc=rc, cut_by_time=rc == 124, minutes=round(mins, 1),
                             train_seconds=float(took.group(1)) if took else None, litegs_own_psnr=own, ply=ok)
    if ok and took: pace = (float(took.group(1)) / 60) / (mp * cfg['iterations'] / 1000) / (prims / 1.5e6) ** 0.3
    say(name, 'done', rep['runs'][name]); save()
    if not ok: open(f'{OUT}/{name}_train_tail.log', 'w').write(log[-20000:]); print(log[-4000:], flush=True)

# ---- score every finished model on the held-out photos at full 4K, all rendered by the same gsplat call
import numpy as np, torch, cv2
import torch.nn.functional as Fn
from gsplat import rasterization
from plyfile import PlyData
from torchmetrics.image import StructuralSimilarityIndexMeasure
from torchmetrics.image.lpip import LearnedPerceptualImagePatchSimilarity
DEV = 'cuda'; t = time.time()


def load(p):
    v = PlyData.read(p)['vertex'].data; g = lambda *c: torch.tensor(np.stack([v[k] for k in c], 1), dtype=torch.float32, device=DEV)
    rest = sorted([k for k in v.dtype.names if k.startswith('f_rest_')], key=lambda k: int(k[7:])); K = len(rest) // 3
    return dict(means=g('x', 'y', 'z'), quats=Fn.normalize(g('rot_0', 'rot_1', 'rot_2', 'rot_3'), dim=-1), scales=torch.exp(g('scale_0', 'scale_1', 'scale_2')),
                opac=torch.sigmoid(torch.tensor(np.asarray(v['opacity']), dtype=torch.float32, device=DEV)),
                col=torch.cat([g('f_dc_0', 'f_dc_1', 'f_dc_2')[:, None], g(*rest).reshape(len(v), 3, K).transpose(1, 2)], 1), n=len(v))


def w2c(qt):
    w, x, y, z, tx, ty, tz = qt; R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                                               [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                                               [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])
    M = np.eye(4); M[:3, :3] = R; M[:3, 3] = (tx, ty, tz); return M


@torch.no_grad()
def render(S, vm, K, w, h):
    deg = int(round(np.sqrt(S['col'].shape[1]))) - 1
    out, _, _ = rasterization(S['means'], S['quats'], S['scales'], S['opac'], S['col'], torch.tensor(vm, dtype=torch.float32, device=DEV)[None],
                              torch.tensor(K, dtype=torch.float32, device=DEV)[None], w, h, sh_degree=deg)
    return out[0].clamp(0, 1)


try:
    M = {n: load(f'{W}/res_{n}/point_cloud/finish/point_cloud.ply') for n, r in rep['runs'].items() if r.get('ply')}
    by_name = {im['name']: im for im in ims.values()}; test = [nm for i, nm in enumerate(names) if i % 8 == 0]
    ssim = StructuralSimilarityIndexMeasure(data_range=1.0).to(DEV); lp = LearnedPerceptualImagePatchSimilarity(net_type='alex', normalize=True).to(DEV)
    rows, crops = [], 0; order = list(M)
    for nm in test:
        im = by_name[nm]; _, w, h, (fx, fy, cx, cy) = cams[im['cam']]; K = np.array([[fx, 0, cx], [0, fy, cy], [0, 0, 1.0]])
        gt = torch.tensor(cv2.cvtColor(cv2.imread(f'{W}/data/images/{nm}'), cv2.COLOR_BGR2RGB), dtype=torch.float32, device=DEV) / 255
        g8 = cv2.cvtColor((gt.cpu().numpy() * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY); lv = cv2.Laplacian(g8, cv2.CV_32F) ** 2
        best, by, bx = -1, 0, 0                                                                  # the most detailed 1,024 px square
        for y in range(0, h - 1024 + 1, 256):
            for x in range(0, w - 1024 + 1, 256):
                s = float(lv[y:y + 1024, x:x + 1024].mean())
                if s > best: best, by, bx = s, y, x
        row = dict(photo=nm, size=[w, h]); pics = [gt]
        for n in order:
            img = render(M[n], w2c(im['qt']), K, w, h); pics.append(img); a, b = img.permute(2, 0, 1)[None], gt.permute(2, 0, 1)[None]
            mse = float(((img - gt) ** 2).mean()); dm = float(((img[by:by + 1024, bx:bx + 1024] - gt[by:by + 1024, bx:bx + 1024]) ** 2).mean())
            row[n] = dict(psnr=10 * np.log10(1 / max(mse, 1e-10)), detail_psnr=10 * np.log10(1 / max(dm, 1e-10)), ssim=float(ssim(a, b)), lpips=float(lp(a, b)))
        rows.append(row)
        if crops < 4 and len(pics) >= 3:
            strip = torch.cat([p[by:by + 1024, bx:bx + 1024] for p in pics[:3]], 1).cpu().numpy()
            cv2.imwrite(f'{OUT}/crop_{crops + 1}.jpg', cv2.cvtColor((strip * 255).astype(np.uint8), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 92]); crops += 1
        torch.cuda.empty_cache()
    rep['score_4k'] = {n: {k: round(float(np.mean([r[n][k] for r in rows])), 4) for k in ('psnr', 'detail_psnr', 'ssim', 'lpips')} | dict(splats=M[n]['n'])
                       for n in order}
    if len(order) >= 2:
        a, b = order[0], order[1]
        rep['wins'] = {f'{b} beats {a}': {k: sum((r[b][k] < r[a][k]) if k == 'lpips' else (r[b][k] > r[a][k]) for r in rows) for k in ('psnr', 'detail_psnr', 'ssim', 'lpips')},
                       'of': len(rows), 'crops': f'photo | {a} | {b}'}
    rep['score_4k'].update(views=len(rows), minutes=round((time.time() - t) / 60, 1)); rep['rows'] = rows
    say('scored at full 4K:', json.dumps(rep['score_4k'])); 'wins' in rep and say('per photo:', json.dumps(rep['wins']))
except Exception as e:
    import traceback; traceback.print_exc(); rep['score_error'] = f'{type(e).__name__}: {str(e)[:300]}'; say('scoring failed', rep['score_error'])
rep['total_min'] = round((time.time() - T0) / 60, 1); save()
