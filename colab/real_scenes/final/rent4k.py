"""Rented-GPU 4K test, machine side after setup (final/rent4k.sh). One room (DL3DV-Benchmark #44: 411 real 4K photos, cameras
solved by DL3DV; non-commercial, testing only), every 8th photo held out, trained twice on the same cameras with gsplat 1.5.3 MCMC
and no colour grid (runs 19-21: the grid loses on the tour's picture):
  base  - our tour recipe: photos at 1,440 px, 1.5 M splats
  4k    - the whole 3,840 px photos, no crops, cfg cap_4k splats (the 12 Dec T4 test could only use 1,024 px crops)
Both are scored on the held-out photos AT FULL 4K: PSNR, SSIM, LPIPS (whole photo) and PSNR of each photo's most detailed
1,024 px square ("fine detail"). Crops photo | base | 4k are saved for an eye check. Writes out/report.json after every stage."""
import glob, json, os, subprocess, sys, time
W = '/root/w'; OUT = f'{W}/out'; cfg = json.load(open(f'{W}/cfg.json')); T0 = time.time(); EX = f'{W}/gsplat/examples'
rep = dict(cfg={k: v for k, v in cfg.items()}, stages={})


def say(*a):
    m = f'[{time.strftime("%H:%M:%S", time.gmtime())}] ' + ' '.join(map(str, a)); print(m, flush=True); open(f'{OUT}/log.txt', 'a').write(m + '\n')


def save(): json.dump(rep, open(f'{OUT}/report.json', 'w'), indent=1)


def plys(res):                                                                               # point_cloud_<step>.ply, by step (5000 < 10000)
    return sorted(glob.glob(f'{res}/ply/*.ply'), key=lambda p: int(''.join(filter(str.isdigit, os.path.basename(p))) or 0))


START = float(open(f'{W}/start').read()); END = START + 60 * cfg['max_min'] - 12 * 60    # 12 min kept for scoring and copying back
PP = '' if subprocess.run('python3 -c "import fused_ssim"', shell=True).returncode == 0 else f'{W}/code/shim'
for name, data, cap in (('base', f'{W}/data_base', cfg['cap_base']), ('4k', f'{W}/data_4k', cfg['cap_4k'])):
    t = time.time(); res = f'{W}/res_{name}'; steps = cfg['steps']; left = int(END - time.time())
    if left < 300: say(name, 'skipped: no time left'); rep['stages'][name] = dict(skipped=True); save(); continue
    ps = ' '.join(str(x) for x in range(5000, steps, 5000)) + f' {steps}'                 # a model every 5k steps: a run cut by the
    c = (f'cd {EX} && PYTHONPATH={PP}:$PYTHONPATH timeout {left} python3 simple_trainer.py mcmc --data-dir {data} --data-factor 1 --result-dir {res} '   # time budget keeps its last one
         f'--max-steps {steps} --eval-steps {steps} --save-steps {steps} --ply-steps {ps} --save-ply --disable-viewer --disable-video '
         f'--test-every 8 --strategy.cap-max {cap} > {res}.log 2>&1')
    say(name, 'training:', steps, 'steps, cap', cap); rc = subprocess.run(c, shell=True).returncode
    st = sorted(glob.glob(f'{res}/stats/val_step*.json')); ply = plys(res)
    rep['stages'][name] = dict(minutes=round((time.time() - t) / 60, 1), rc=rc, cut_by_time=rc == 124, trainer_heldout=json.load(open(st[-1])) if st else None,
                               ply=os.path.basename(ply[-1]) if ply else None)
    say(name, 'done', rep['stages'][name]); save()
    if rc or not ply: print(open(f'{res}.log').read()[-4000:], flush=True); open(f'{OUT}/{name}_train_tail.log', 'w').write(open(f'{res}.log').read()[-20000:])

# score both on the held-out photos at full 4K
import numpy as np, torch, cv2
import torch.nn.functional as Fn
sys.path.insert(0, EX)
from gsplat import rasterization
from datasets.colmap import Parser, Dataset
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


@torch.no_grad()
def render(S, c2w, K, w, h):
    vm = torch.linalg.inv(torch.tensor(c2w, dtype=torch.float32, device=DEV))[None]; Kt = torch.tensor(K, dtype=torch.float32, device=DEV)[None]
    deg = int(round(np.sqrt(S['col'].shape[1]))) - 1
    out, _, _ = rasterization(S['means'], S['quats'], S['scales'], S['opac'], S['col'], vm, Kt, w, h, sh_degree=deg)
    return out[0].clamp(0, 1)


try:
    par = Parser(f'{W}/data_4k', factor=1, normalize=True, test_every=8); ds = Dataset(par, split='val')   # the trainer's own held-out
    # photos, undistorted exactly as in training (DL3DV's camera has lens distortion)
    M = {n: load(plys(f'{W}/res_{n}')[-1]) for n in ('base', '4k') if plys(f'{W}/res_{n}')}
    ssim = StructuralSimilarityIndexMeasure(data_range=1.0).to(DEV); lp = LearnedPerceptualImagePatchSimilarity(net_type='alex', normalize=True).to(DEV)
    rows, crops = [], 0
    for k in range(len(ds)):
        it = ds[k]; i = int(ds.indices[k]); gt = (it['image'].float() / 255).to(DEV)
        h, w = gt.shape[:2]; K = it['K'].cpu().numpy(); c2w = it['camtoworld'].cpu().numpy()
        g8 = cv2.cvtColor((gt.cpu().numpy() * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY); lv = cv2.Laplacian(g8, cv2.CV_32F) ** 2
        best, by, bx = -1, 0, 0                                                              # the most detailed 1,024 px square
        for y in range(0, h - 1024 + 1, 256):
            for x in range(0, w - 1024 + 1, 256):
                s = float(lv[y:y + 1024, x:x + 1024].mean())
                if s > best: best, by, bx = s, y, x
        row = dict(photo=par.image_names[i], size=[w, h]); pics = [gt]
        for n, S in M.items():
            im = render(S, c2w, K, w, h); pics.append(im)
            a, b = im.permute(2, 0, 1)[None], gt.permute(2, 0, 1)[None]
            mse = float(((im - gt) ** 2).mean()); dm = float(((im[by:by + 1024, bx:bx + 1024] - gt[by:by + 1024, bx:bx + 1024]) ** 2).mean())
            row[n] = dict(psnr=10 * np.log10(1 / max(mse, 1e-10)), detail_psnr=10 * np.log10(1 / max(dm, 1e-10)),
                          ssim=float(ssim(a, b)), lpips=float(lp(a, b)))
        rows.append(row)
        if crops < 4 and len(pics) == 3:
            strip = torch.cat([p[by:by + 1024, bx:bx + 1024] for p in pics], 1).cpu().numpy()
            cv2.imwrite(f'{OUT}/crop_{crops + 1}.jpg', cv2.cvtColor((strip * 255).astype(np.uint8), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 92]); crops += 1
        torch.cuda.empty_cache()
    rep['score_4k'] = {n: {k: round(float(np.mean([r[n][k] for r in rows])), 4) for k in ('psnr', 'detail_psnr', 'ssim', 'lpips')} | dict(splats=M[n]['n'])
                       for n in M}
    rep['score_4k'].update(views=len(rows), minutes=round((time.time() - t) / 60, 1)); rep['rows'] = rows
    say('scored at full 4K:', json.dumps(rep['score_4k']))
except Exception as e:
    import traceback; traceback.print_exc(); rep['score_error'] = f'{type(e).__name__}: {str(e)[:300]}'; say('scoring failed', rep['score_error'])
rep['total_min'] = round((time.time() - T0) / 60, 1); save()
if cfg.get('keep_ply'):
    for n in ('base', '4k'):
        p = plys(f'{W}/res_{n}')
        if p: os.replace(p[-1], f'{OUT}/{n}.ply')
