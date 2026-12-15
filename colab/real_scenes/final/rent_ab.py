"""Our own trainer, A/B test (machine side after final/rent_ab.sh). Owner 15 Dec: a commercially usable trainer of our own, taking
ideas (not code) from LiteGS and the papers, tested cheaply with the score early.
Base: gsplat 1.5.3 simple_trainer (Apache-2.0) + fused-ssim (MIT); gsplat's opacity-reset bug fixed by rent_ab.sh. Each variant in
cfg['variants'] trains on the same photos at 1,440 px (the tour's size) with every 8th photo held out, to its full step count
(never cut), and is scored twice: by the trainer at 1,440 px at 7k steps (the early score) and at the end, and then by a standard
renderer (gsplat rasterization, i.e. what a viewer sees) on the held-out photos at FULL 4K. Reference on the same photos and
held-out set: LiteGS (non-commercial) 32.23 dB at 1,440 px, 31.25 dB at full 4K (run 49454281802).
Ideas tested (each a published method that gsplat implements itself or a fix of ours):
  steps to the end of the schedule (3DGS / LiteGS: 30k); AbsGS absolute gradients for densification (gsplat --strategy.absgrad);
  the 3DGS opacity reset that removes floaters (gsplat's own is broken; fixed); Revising Densification (Bulo et al., gsplat
  --strategy.revised-opacity); MCMC (Kheradmand et al., our current recipe)."""
import glob, json, os, shutil, subprocess, sys, time
W = '/root/w'; OUT = f'{W}/out'; cfg = json.load(open(f'{W}/cfg.json')); T0 = time.time(); EX = f'{W}/gsplat/examples'
rep = dict(cfg=cfg, base='gsplat 1.5.3 (Apache-2.0) + fused-ssim (MIT), opacity-reset fix', reference=cfg.get('reference'), variants={})


def say(*a):
    m = f'[{time.strftime("%H:%M:%S", time.gmtime())}] ' + ' '.join(map(str, a)); print(m, flush=True); open(f'{OUT}/log.txt', 'a').write(m + '\n')


def save(): json.dump(rep, open(f'{OUT}/report.json', 'w'), indent=1)


def plys(res): return sorted(glob.glob(f'{res}/ply/*.ply'), key=lambda p: int(''.join(filter(str.isdigit, os.path.basename(p))) or 0))


import numpy as np, cv2
long = cfg.get('long', 1440); D1 = f'{W}/data_{long}'                                        # the tour's size, from the 4K photos
os.makedirs(f'{D1}/images', exist_ok=True); shutil.copytree(f'{W}/data/sparse', f'{D1}/sparse', dirs_exist_ok=True)
for f in sorted(os.listdir(f'{W}/data/images')):
    im = cv2.imread(f'{W}/data/images/{f}'); h, w = im.shape[:2]; k = long / max(h, w)
    cv2.imwrite(f'{D1}/images/{f}', cv2.resize(im, (round(w * k), round(h * k)), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 95])
say(f'photos at {long} px ready: {len(os.listdir(f"{D1}/images"))}')
PP = '' if subprocess.run('python3 -c "import fused_ssim"', shell=True).returncode == 0 else f'{W}/code/shim'

import torch
import torch.nn.functional as Fn
sys.path.insert(0, EX)
from gsplat import rasterization
from datasets.colmap import Parser, Dataset
from plyfile import PlyData
from torchmetrics.image import StructuralSimilarityIndexMeasure
from torchmetrics.image.lpip import LearnedPerceptualImagePatchSimilarity
DEV = 'cuda'
par = Parser(f'{W}/data', factor=1, normalize=True, test_every=8); ds = Dataset(par, split='val')   # 4K held-out photos, same
ssim = StructuralSimilarityIndexMeasure(data_range=1.0).to(DEV); lp = LearnedPerceptualImagePatchSimilarity(net_type='alex', normalize=True).to(DEV)
GT, SQ = [], []                                                                                  # (normalisation as the trainer)
for k in range(len(ds)):
    it = ds[k]; g8 = it['image'].numpy().astype(np.uint8); lv = cv2.Laplacian(cv2.cvtColor(g8, cv2.COLOR_RGB2GRAY), cv2.CV_32F) ** 2; h, w = g8.shape[:2]
    best, by, bx = -1, 0, 0
    for y in range(0, h - 1024 + 1, 256):
        for x in range(0, w - 1024 + 1, 256):
            s = float(lv[y:y + 1024, x:x + 1024].mean())
            if s > best: best, by, bx = s, y, x
    GT.append((it['K'].numpy(), it['camtoworld'].numpy(), w, h)); SQ.append((by, bx))
say(f'{len(ds)} held-out photos at {GT[0][2]}x{GT[0][3]}')


@torch.no_grad()
def score4k(ply):
    v = PlyData.read(ply)['vertex'].data; g = lambda *c: torch.tensor(np.stack([v[k] for k in c], 1), dtype=torch.float32, device=DEV)
    rest = sorted([k for k in v.dtype.names if k.startswith('f_rest_')], key=lambda k: int(k[7:])); K_ = len(rest) // 3
    S = dict(means=g('x', 'y', 'z'), quats=Fn.normalize(g('rot_0', 'rot_1', 'rot_2', 'rot_3'), dim=-1), scales=torch.exp(g('scale_0', 'scale_1', 'scale_2')),
             opac=torch.sigmoid(torch.tensor(np.asarray(v['opacity']), dtype=torch.float32, device=DEV)),
             col=torch.cat([g('f_dc_0', 'f_dc_1', 'f_dc_2')[:, None], g(*rest).reshape(len(v), 3, K_).transpose(1, 2)], 1))
    deg = int(round(np.sqrt(S['col'].shape[1]))) - 1; R = []
    for k, (K, c2w, w, h) in enumerate(GT):
        gt = (ds[k]['image'].float() / 255).to(DEV)
        out, _, _ = rasterization(S['means'], S['quats'], S['scales'], S['opac'], S['col'], torch.linalg.inv(torch.tensor(c2w, dtype=torch.float32, device=DEV))[None],
                                  torch.tensor(K, dtype=torch.float32, device=DEV)[None], w, h, sh_degree=deg)
        im = out[0].clamp(0, 1); by, bx = SQ[k]; a, b = im.permute(2, 0, 1)[None], gt.permute(2, 0, 1)[None]
        R.append((10 * np.log10(1 / max(float(((im - gt) ** 2).mean()), 1e-10)), 10 * np.log10(1 / max(float(((im[by:by + 1024, bx:bx + 1024] - gt[by:by + 1024, bx:bx + 1024]) ** 2).mean()), 1e-10)),
                  float(ssim(a, b)), float(lp(a, b))))
    del S; torch.cuda.empty_cache(); R = np.array(R)
    return dict(psnr=round(float(R[:, 0].mean()), 3), detail_psnr=round(float(R[:, 1].mean()), 3), ssim=round(float(R[:, 2].mean()), 4), lpips=round(float(R[:, 3].mean()), 4),
                splats=len(v)), R[:, 0]


per_photo = {}
for v in cfg['variants']:
    name, steps = v['name'], v['steps']; res = f'{W}/res_{name}'; early = min(7000, steps)
    c = (f'cd {EX} && PYTHONPATH={PP}:$PYTHONPATH python3 simple_trainer.py {v["strategy"]} --data-dir {D1} --data-factor 1 --result-dir {res} '
         f'--max-steps {steps} --eval-steps {early} {steps} --save-steps {steps} --ply-steps {steps} --save-ply --disable-viewer --disable-video '
         f'--test-every 8 {v.get("args", "")} > {res}.log 2>&1')
    say(name, f'training: {v["strategy"]} {v.get("args", "")}, {steps} steps'); t = time.time(); rc = subprocess.run(c, shell=True).returncode
    st = {int(''.join(filter(str.isdigit, os.path.basename(p)))) + 1: json.load(open(p)) for p in glob.glob(f'{res}/stats/val_step*.json')}
    R = dict(rc=rc, minutes=round((time.time() - t) / 60, 1), args=f'{v["strategy"]} {v.get("args", "")}', steps=steps,
             early_1440=st.get(early, {}).get('psnr'), final_1440=st.get(steps, {}).get('psnr'), final_1440_lpips=st.get(steps, {}).get('lpips'),
             splats=st.get(steps, {}).get('num_GS'))
    say(name, f'EARLY SCORE at {early} steps: {R["early_1440"] and round(R["early_1440"], 2)} dB (1,440 px held-out); final {R["final_1440"] and round(R["final_1440"], 2)} dB, '
              f'{R["splats"]} splats, {R["minutes"]} min')
    p = plys(res)
    if rc or not p: open(f'{OUT}/{name}_train_tail.log', 'w').write(open(f'{res}.log', errors='ignore').read()[-20000:])
    else:
        try: R['full_4k'], per_photo[name] = score4k(p[-1]); say(name, 'at FULL 4K (standard renderer, held-out):', json.dumps(R['full_4k']))
        except Exception as e: R['score_error'] = f'{type(e).__name__}: {str(e)[:200]}'; say(name, 'scoring failed', R['score_error'])
        if cfg.get('keep_ply'): shutil.copy(p[-1], f'{OUT}/{name}.ply')
        shutil.rmtree(f'{res}/ckpts', ignore_errors=True)
    rep['variants'][name] = R; save()
names = list(per_photo)
if len(names) > 1:
    base = names[0]; rep['beats_first_per_photo'] = {n: f'{int((per_photo[n] > per_photo[base]).sum())} of {len(per_photo[base])}' for n in names[1:]}
    say('per held-out photo at 4K, better than', base, ':', json.dumps(rep['beats_first_per_photo']))
rep['total_min'] = round((time.time() - T0) / 60, 1); save()
