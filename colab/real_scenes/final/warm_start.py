"""Continue a finished model on the same frames at the video's full size (17 Dec, the venue: "4K, as a new copy, from the earlier run").

run.py WARM=1: an earlier run's stored cameras (sparse/0) and full/model.ply are the start. No camera solve, no start points:
  frames_4k()   reads exactly the frames of that camera model again from the video at LONG_FULL px (HDR -> normal colour) and writes
                the LONG px copies from them.
  EDITS         hooks in gsplat's simple_trainer.py (v1.5.3), only put in when WARM=1.
  start()       before the first step: the splats are replaced by the stored model's; positions learn at WARM_LR (0.1) of the usual
                rate, the other rates fall to 0.2 over the run; every training frame's colour grid starts from the least-squares
                colour fit between the stored model and that frame (the grids of the first run were not stored).
                Stops at once if the stored model does not show what the frames show. Scores the stored model on the held-out
                frames at full size, so old and new are compared on the same pictures (warm_report.json)."""
import json, os, sys, time
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))

EDITS = [
    ('        pbar = tqdm.tqdm(range(init_step, max_steps))\n',
     '        import warm_start; warm_start.start(self, schedulers, max_steps)  # warm_start\n        pbar = tqdm.tqdm(range(init_step, max_steps))\n'),
    ('            sh_degree_to_use = min(step // cfg.sh_degree_interval, cfg.sh_degree)\n',
     '            sh_degree_to_use = cfg.sh_degree if os.environ.get("NM_WARM") else min(step // cfg.sh_degree_interval, cfg.sh_degree)\n'),
    ('            num_workers=4,\n', '            num_workers=int(os.environ.get("NM_WORKERS") or 4),\n'),
    ('        self.valset = Dataset(self.parser, split="val")\n',
     '        self.valset = Dataset(self.parser, split="val")\n        import warm_start; warm_start.as_bytes(self.trainset)\n'),
]


def patch(trainer_py):
    s = open(trainer_py).read()
    if 'warm_start.start(' in s: return True
    bad = [a.strip()[:60] for a, _ in EDITS if s.count(a) != 1]
    if bad: print('warm start: these trainer lines were not found once:', bad, flush=True); return False
    for a, b in EDITS: s = s.replace(a, b)
    open(trainer_py, 'w').write(f'import os, sys; sys.path.insert(0, {HERE!r})\n' + s); return True


def workers():
    """Loader workers: a 4K frame as bytes is 25 MB, two are waiting per worker in /dev/shm."""
    import shutil
    try: free = shutil.disk_usage('/dev/shm').free / 1e9
    except Exception: free = 0.5
    return int(max(2, min(12, (os.cpu_count() or 4) - 2, free / 0.12)))


def as_bytes(ds):
    """Frames travel from the loader to the card as bytes (a 4K frame as floats is 100 MB)."""
    if not os.environ.get('NM_WARM'): return
    import torch
    cls = type(ds)
    if getattr(cls, '_nm_bytes', False): return
    orig = cls.__getitem__

    def get(self, item): d = orig(self, item); d['image'] = d['image'].to(torch.uint8); return d
    cls.__getitem__ = get; cls._nm_bytes = True


def frames_4k(video, pickf, model, out, long_full, long_small, parts=3):
    """<out>/images_full and <out>/images: the frames named in the COLMAP model (candidate numbers), read from the video by the
    frame number the pick list keeps for each. Several readers at once, each with its own stretch. Returns (count, width, height)."""
    import cv2, dense_frames, thin_model
    at = dense_frames.pick_list(pickf)['at']; cams, ims, _ = thin_model.read_model(model); names = sorted(im['name'] for im in ims.values())
    want = {int(at[int(os.path.splitext(n)[0])]): n for n in names}; assert len(want) == len(names), 'two frames share a video frame number'
    order = sorted(want); k = -(-len(order) // parts); full, small = f'{out}/images_full', f'{out}/images'; os.makedirs(full, exist_ok=True); os.makedirs(small, exist_ok=True)
    with ThreadPoolExecutor(parts) as p:
        r = list(p.map(lambda c: dense_frames.read(video, {f: want[f] for f in c}, full, long_full), [order[i:i + k] for i in range(0, len(order), k)]))
    w, h = r[0][:2]; cw, ch = next(iter(cams.values()))[1:3]; assert abs(w / h - cw / ch) < 0.01, f'frames are {w}x{h}, the cameras were solved at {cw}x{ch}'

    def down(n):
        im = cv2.imread(f'{full}/{n}'); cv2.imwrite(f'{small}/{n}', cv2.resize(im, (int(cw), int(ch)), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 95]); return 1
    with ThreadPoolExecutor(16) as p: n = sum(p.map(down, names))
    return n, w, h


def load(ply):
    """gsplat's own .ply -> the trainer's raw parameters (log scales, logit opacities)."""
    import numpy as np, torch
    from plyfile import PlyData
    v = PlyData.read(ply)['vertex'].data; g = lambda c: torch.from_numpy(np.stack([np.asarray(v[k], np.float32) for k in c], 1))
    rest = sorted([k for k in v.dtype.names if k.startswith('f_rest_')], key=lambda k: int(k[7:])); K = len(rest) // 3; n = len(v)
    return dict(means=g('xyz'), scales=g(['scale_0', 'scale_1', 'scale_2']), quats=g(['rot_0', 'rot_1', 'rot_2', 'rot_3']), opacities=torch.from_numpy(np.array(v['opacity'], np.float32)),
                sh0=g(['f_dc_0', 'f_dc_1', 'f_dc_2'])[:, None, :], shN=g(rest).reshape(n, 3, K).transpose(1, 2).contiguous())


def colour_fit(ren, gt, lam=1e-3):
    """3 x 4 matrix M with M [ren, 1] close to gt (pixels [N, 3]), pulled to 'no change' where a frame says little."""
    import torch
    n = ren.shape[0]; A = torch.cat([ren, torch.ones_like(ren[:, :1])], 1).double(); I = torch.eye(4, dtype=torch.float64, device=ren.device)
    return torch.linalg.solve(A.T @ A / n + lam * I, A.T @ gt.double() / n + lam * I[:, :3]).T.float()


def start(r, schedulers, max_steps):
    f = os.environ.get('NM_WARM')
    if not f: return
    import numpy as np, torch, fast_patch
    cfg, dev = r.cfg, r.device; t0 = time.time(); S = load(f); n = len(S['means']); lr = float(os.environ.get('WARM_LR') or 0.1)
    assert set(S) == set(r.splats.keys()), f'the trainer has other parameters: {sorted(r.splats.keys())}'
    assert S['shN'].shape[1:] == r.splats['shN'].shape[1:], 'other colour degree than the stored model'
    for k in list(r.splats.keys()):
        p = torch.nn.Parameter(S[k].to(dev)); r.splats[k] = p; o = r.optimizers[k]; o.param_groups[0]['params'] = [p]; o.state.clear()
        if k == 'means': o.param_groups[0]['lr'] *= lr
        else: schedulers.append(torch.optim.lr_scheduler.ExponentialLR(o, gamma=0.2 ** (1.0 / max_steps)))
    print(f'WARM start: {n} splats from the stored model; positions at {lr} of the usual rate', flush=True)
    psnr = lambda a, b: float(-10 * torch.log10(((a - b) ** 2).mean().clamp(min=1e-10))); L = int(os.environ.get('LONG') or 1440)

    @torch.no_grad()
    def render(c2w, K, w, h): return r.rasterize_splats(camtoworlds=c2w, Ks=K, width=w, height=h, sh_degree=cfg.sh_degree, near_plane=cfg.near_plane, far_plane=cfg.far_plane)[0][..., :3]

    @torch.no_grad()
    def fit(d):
        px = d['image'].to(dev) / 255.0; px, K, _ = fast_patch.shrink(px, d['K'].to(dev), fast_patch.base_scale(px.shape[1:3], L))
        im = render(d['camtoworld'].to(dev), K, px.shape[2], px.shape[1]).reshape(-1, 3); gt = px.reshape(-1, 3); M = colour_fit(im, gt)
        return M, psnr((im @ M[:, :3].T + M[:, 3]).clamp(0, 1), gt)
    one = lambda i: {k: (v[None] if torch.is_tensor(v) else v) for k, v in r.trainset[i].items()}
    q = [fit(one(int(i)))[1] for i in np.linspace(0, len(r.trainset) - 1, 16)]; print(f'WARM check: the stored model shows the training frames at {np.median(q):.2f} dB (colour fitted)', flush=True)
    if np.median(q) < float(os.environ.get('WARM_MIN_DB') or 21): raise SystemExit(f'WARM: the stored model does not lie on these frames ({np.median(q):.1f} dB): stopping before any training')
    if max_steps <= 1000: return                                                              # run.py's dry run: only speed and memory
    rep = dict(splats=n, check_db=round(float(np.median(q)), 2), workers=int(os.environ.get('NM_WORKERS') or 4))
    if cfg.use_bilateral_grid:
        G = next(p for p in r.bil_grids.parameters() if p.dim() == 5); ident = torch.eye(4, device=dev)[:3].reshape(-1)
        if G.shape[0] == len(r.trainset) and G.shape[1] == 12 and torch.allclose(G.data[0, :, 0, 0, 0], ident):
            q = []
            for d in torch.utils.data.DataLoader(r.trainset, batch_size=1, shuffle=False, num_workers=int(os.environ.get('NM_WORKERS') or 4)):
                M, s = fit(d); G.data[int(d['image_id'][0])] = M.reshape(12)[:, None, None, None]; q.append(s)
            rep.update(train_db_colour_fitted=round(float(np.mean(q)), 2)); print(f'WARM colour grids: {len(q)} frames fitted, mean {np.mean(q):.2f} dB, {(time.time() - t0) / 60:.1f} min', flush=True)
        else: print('WARM colour grids: another layout than expected, they start at no change', G.shape, flush=True)
    try:                                                                                      # v3_qa.full_size's numbers for the stored model, the same 24 pictures
        import v3_qa; whole, det = [], []; C = r.parser.camtoworlds; vs = r.valset
        for k in np.linspace(0, len(vs) - 1, min(24, len(vs))).astype(int):
            d = vs[int(k)]; gt = d['image'].to(dev) / 255.0; h, w = gt.shape[:2]; im = render(d['camtoworld'][None].to(dev), d['K'][None].to(dev), w, h)[0].clamp(0, 1)
            c = min(1024, h, w); y, x = v3_qa.textured(gt.cpu().numpy(), c); whole.append(psnr(im, gt)); det.append(psnr(im[y:y + c, x:x + c], gt[y:y + c, x:x + c]))
        rep.update(before_fullsize_psnr_raw=round(float(np.mean(whole)), 2), before_fullsize_detail_psnr_raw=round(float(np.mean(det)), 2))
    except Exception as e: rep['before_error'] = f'{type(e).__name__}: {str(e)[:160]}'
    rep['minutes'] = round((time.time() - t0) / 60, 1); print('WARM', json.dumps(rep), flush=True)
    if os.environ.get('WARM_OUT'): json.dump(rep, open(os.environ['WARM_OUT'], 'w'), indent=1)
    torch.cuda.empty_cache()
