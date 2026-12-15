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
import glob, json, math, os, re, shutil, subprocess, sys, time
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

# ---- scoring (fixed after run 49447604418: gsplat rendering LiteGS's .ply gave ~11 dB where LiteGS's own check gave 31.7-32.2,
# so the numbers now come from LiteGS's OWN renderer, example_metrics.py at full resolution (-r 1), for every model incl. the
# 1,440 px one; and the mismatch is diagnosed here, because the tour viewer is a standard-3DGS renderer like gsplat).
import numpy as np, torch, cv2
import torch.nn.functional as Fn
from plyfile import PlyData
from torchmetrics.image import StructuralSimilarityIndexMeasure
from torchmetrics.image.lpip import LearnedPerceptualImagePatchSimilarity
DEV = 'cuda'; t = time.time(); done = [n for n, r in rep['runs'].items() if r.get('ply')]; rep['litegs_4k'] = {}
for n in done:
    c = f'cd {LG} && python3 example_metrics.py -s {W}/data -i images -m {W}/res_{n} --eval --sh_degree 3 -r 1 --save_image > {W}/res_{n}_metrics.log 2>&1'
    rc = subprocess.run(c, shell=True).returncode; lg = open(f'{W}/res_{n}_metrics.log', errors='ignore').read()
    blk = lg[lg.find('Testset'):] if 'Testset' in lg else ''
    rep['litegs_4k'][n] = {k.lower(): float(v) for k, v in re.findall(r'(SSIM|PSNR|LPIPS)\s*:\s*([0-9.]+)', blk)[:3]} | dict(rc=rc)
    if rc: open(f'{OUT}/{n}_metrics_tail.log', 'w').write(lg[-8000:])
    say(n, 'LiteGS at full 4K, held-out (LPIPS vgg):', rep['litegs_4k'][n]); save()


def rendered(n):                                                                                 # LiteGS saves "<index>-<psnr>-rd.png"
    return {int(os.path.basename(p).split('-')[0]): p for p in glob.glob(f'{W}/res_{n}/Testset/*-rd.png')}


test = [nm for i, nm in enumerate(names) if i % 8 == 0]
try:
    R = {n: rendered(n) for n in done}; order = [n for n in done if len(R[n]) == len(test)]
    ssim = StructuralSimilarityIndexMeasure(data_range=1.0).to(DEV); lp = LearnedPerceptualImagePatchSimilarity(net_type='alex', normalize=True).to(DEV)
    T = lambda a: torch.tensor(a, dtype=torch.float32, device=DEV)
    rows, crops = [], 0
    for k, nm in enumerate(test):
        gt = cv2.cvtColor(cv2.imread(f'{W}/data/images/{nm}'), cv2.COLOR_BGR2RGB).astype(np.float32) / 255; h, w = gt.shape[:2]
        lv = cv2.Laplacian(cv2.cvtColor((gt * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY), cv2.CV_32F) ** 2
        best, by, bx = -1, 0, 0                                                                  # the most detailed 1,024 px square
        for y in range(0, h - 1024 + 1, 256):
            for x in range(0, w - 1024 + 1, 256):
                s_ = float(lv[y:y + 1024, x:x + 1024].mean())
                if s_ > best: best, by, bx = s_, y, x
        row = dict(photo=nm); pics = [gt]
        for n in order:
            im = cv2.cvtColor(cv2.imread(R[n][k]), cv2.COLOR_BGR2RGB).astype(np.float32) / 255; pics.append(im)
            a, b = T(im).permute(2, 0, 1)[None], T(gt).permute(2, 0, 1)[None]
            row[n] = dict(psnr=float(10 * np.log10(1 / max(((im - gt) ** 2).mean(), 1e-10))),
                          detail_psnr=float(10 * np.log10(1 / max(((im[by:by + 1024, bx:bx + 1024] - gt[by:by + 1024, bx:bx + 1024]) ** 2).mean(), 1e-10))),
                          ssim=float(ssim(a, b)), lpips=float(lp(a, b)))
        rows.append(row)
        if crops < 4 and len(pics) >= 3:
            strip = np.concatenate([p[by:by + 1024, bx:bx + 1024] for p in pics[:3]], 1)
            cv2.imwrite(f'{OUT}/crop_{crops + 1}.jpg', cv2.cvtColor((strip * 255).astype(np.uint8), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 92]); crops += 1
    rep['score_4k'] = {n: {k: round(float(np.mean([r[n][k] for r in rows])), 4) for k in ('psnr', 'detail_psnr', 'ssim', 'lpips')} for n in order}
    for i in range(1, len(order)):
        a, b = order[0], order[i]
        rep.setdefault('wins', {})[f'{b} beats {a}'] = {k: int(sum((r[b][k] < r[a][k]) if k == 'lpips' else (r[b][k] > r[a][k]) for r in rows)) for k in ('psnr', 'detail_psnr', 'ssim', 'lpips')} | dict(of=len(rows))
    rep['crops'] = f'photo | {order[0]} | {order[1]}' if len(order) > 1 else None
    rep['score_4k_note'] = 'from LiteGS\'s own renders (8-bit PNG), LPIPS alex; litegs_4k = LiteGS\'s own float numbers, LPIPS vgg'
    rep['rows'] = rows; say('scored at full 4K:', json.dumps(rep['score_4k'])); 'wins' in rep and say('per photo:', json.dumps(rep['wins']))
except Exception as e:
    import traceback; traceback.print_exc(); rep['score_error'] = f'{type(e).__name__}: {str(e)[:300]}'; say('scoring failed', rep['score_error'])
save()

# ---- why a standard renderer (gsplat) disagrees with LiteGS on LiteGS's .ply: one held-out view, a few readings of the file
try:
    from gsplat import rasterization
    n = done[-1]; v = PlyData.read(f'{W}/res_{n}/point_cloud/finish/point_cloud.ply')['vertex'].data
    g = lambda *c: np.stack([np.asarray(v[k], np.float64) for k in c], 1)
    xyz, rot, sc, op = g('x', 'y', 'z'), g('rot_0', 'rot_1', 'rot_2', 'rot_3'), g('scale_0', 'scale_1', 'scale_2'), np.asarray(v['opacity'], np.float64)
    rest = sorted([k for k in v.dtype.names if k.startswith('f_rest_')], key=lambda k: int(k[7:])); KK = len(rest) // 3
    col = np.concatenate([g('f_dc_0', 'f_dc_1', 'f_dc_2')[:, None], g(*rest).reshape(len(v), 3, KK).transpose(0, 2, 1)], 1)
    bad_rot = np.linalg.norm(rot, axis=1) < 1e-6; zero_xyz = (np.abs(xyz).sum(1) == 0); nonfinite = ~np.isfinite(np.concatenate([xyz, rot, sc, op[:, None]], 1)).all(1)
    diag = dict(model=n, splats=len(v), multiple_of_128=len(v) % 128 == 0, zero_rotation=int(bad_rot.sum()), at_origin=int(zero_xyz.sum()), not_finite=int(nonfinite.sum()),
                opacity_logit_range=[float(op.min()), float(op.max())], log_scale_range=[float(sc.min()), float(sc.max())])
    nm = test[0]; im = {i_['name']: i_ for i_ in ims.values()}[nm]; _, w, h, (fx, fy, cx, cy) = cams[im['cam']]
    K = np.array([[fx, 0, cx], [0, fy, cy], [0, 0, 1.0]]); qw, qx, qy, qz, tx, ty, tz = im['qt']
    Rm = np.array([[1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qw * qz), 2 * (qx * qz + qw * qy)], [2 * (qx * qy + qw * qz), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qw * qx)],
                   [2 * (qx * qz - qw * qy), 2 * (qy * qz + qw * qx), 1 - 2 * (qx * qx + qy * qy)]]); VM = np.eye(4); VM[:3, :3] = Rm; VM[:3, 3] = (tx, ty, tz)
    ref = cv2.cvtColor(cv2.imread(rendered(n)[0]), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    gt = cv2.cvtColor(cv2.imread(f'{W}/data/images/{nm}'), cv2.COLOR_BGR2RGB).astype(np.float32) / 255

    def go(keep, q, deg=3):
        T = lambda a: torch.tensor(a[keep], dtype=torch.float32, device=DEV)
        out, _, _ = rasterization(T(xyz), Fn.normalize(T(q), dim=-1), torch.exp(T(sc)), torch.sigmoid(T(op)), T(col)[:, :(deg + 1) ** 2], torch.tensor(VM, dtype=torch.float32, device=DEV)[None],
                                  torch.tensor(K, dtype=torch.float32, device=DEV)[None], w, h, sh_degree=deg)
        o = out[0].clamp(0, 1).cpu().numpy(); return dict(vs_litegs=round(float(10 * np.log10(1 / max(((o - ref) ** 2).mean(), 1e-10))), 2),
                                                         vs_photo=round(float(10 * np.log10(1 / max(((o - gt) ** 2).mean(), 1e-10))), 2), mean_rgb=[round(float(x), 3) for x in o.mean((0, 1))])
    ok_ = ~(bad_rot | nonfinite); diag['litegs_render'] = dict(vs_photo=round(float(10 * np.log10(1 / ((ref - gt) ** 2).mean())), 2), mean_rgb=[round(float(x), 3) for x in ref.mean((0, 1))])
    diag['gsplat'] = {'as saved': go(np.ones(len(v), bool), rot), 'without zero-rotation / non-finite rows': go(ok_, rot),
                      'same, quaternion read as x y z w': go(ok_, rot[:, [3, 0, 1, 2]]), 'same, colour only (no view-dependence)': go(ok_, rot, 0)}
    rep['viewer_check'] = diag; say('standard-renderer check:', json.dumps(diag))
except Exception as e:
    import traceback; traceback.print_exc(); rep['viewer_check'] = f'{type(e).__name__}: {str(e)[:300]}'
rep['total_min'] = round((time.time() - T0) / 60, 1); save()
if cfg.get('keep_ply'):                                                                          # the models themselves, for the tour
    for n in done: shutil.copy(f'{W}/res_{n}/point_cloud/finish/point_cloud.ply', f'{OUT}/{n}.ply')
