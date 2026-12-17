"""Fast training for gsplat's examples/simple_trainer.py (v1.5.3), patched in like room_prior / geo_prior / budget_patch
(plan of 26 Nov: a room took 5.8 h, 3.4 h of it splat training). Each part is off unless its environment variable is set, so
the patched trainer behaves exactly as before without them.
  NM_TRAIN_EVERY=k    train on every k-th training frame only. The held-out frames (every 8th of ALL frames) stay the same, so
                      runs with different frame counts are scored on the same photos.
  NM_RES=s:f          resolution schedule: photos and cameras shrunk to s (0..1) of their size for the first f (0..1) of the
                      steps, full size after (DashGaussian's idea as a plain schedule; most early steps only place big shapes).
  NM_DENSE=<npz>      dense start: the points of dense_init.py (xyz, rgb in the trainer's world) are added to the SfM points
                      the splats start from, so training does not spend its first thousands of steps growing splats.
  NM_CACHE=1          each loader worker keeps its decoded frames (as bytes) instead of reading + undistorting them every step;
                      only for runs of at most 350 training frames (memory).
  NM_CROP=P:f:L       full-size detail on a 16 GB card (11 Dec): the trainer reads the video's own full-size frames (run.py
                      FULL_RES), shrinks each whole frame to L px on its long side for the first f of the steps, then trains on
                      random P x P crops of the full-size frame (gsplat's own patch_size idea, done in the trainer so the colour
                      grid and the depth samples are cropped with the picture). The held-out scores stay at L px.
Also fixes the import that made two-GPU training crash (HANDOFF_V3: "BilateralGrid not imported in the workers"): the colour
grid was imported only under __main__, which spawned workers never run.
  python fast_patch.py <simple_trainer.py>   ->  prints True / False (False: this trainer version has different lines)"""
import os, sys

MARK = '# fast_patch'
HERE = os.path.dirname(os.path.abspath(__file__))
# (text that must occur exactly once, its replacement)
EDITS = [
    ('        self.valset = Dataset(self.parser, split="val")\n',
     '        self.valset = Dataset(self.parser, split="val")\n'
     '        import fast_patch; fast_patch.thin(self.trainset); fast_patch.cache(self.trainset)  # fast_patch\n'),
    ('        raise ValueError("Please specify a correct init_type: sfm or random")\n',
     '        raise ValueError("Please specify a correct init_type: sfm or random")\n'
     "    if os.environ.get('NM_DENSE'):  # fast_patch\n"
     '        import fast_patch; points, rgbs = fast_patch.dense_points(points, rgbs)\n'),
    ('        pbar = tqdm.tqdm(range(init_step, max_steps))\n',
     '        import fast_patch; _nm_res = fast_patch.res_plan(max_steps); _nm_crop = fast_patch.crop_plan(max_steps)  # fast_patch\n'
     '        pbar = tqdm.tqdm(range(init_step, max_steps))\n'),
    ('            height, width = pixels.shape[1:3]\n\n            if cfg.pose_noise:\n',
     '            _nm_off = None  # fast_patch: (top, left, full height, full width) of a crop, for the colour grid\n'
     '            if _nm_crop is not None and masks is None:  # fast_patch: whole frames at L px, then full-size crops\n'
     '                _nm_p = (points, depths_gt) if cfg.depth_loss else None\n'
     '                pixels, Ks, _nm_p, _nm_off = fast_patch.crop_step(pixels, Ks, step, _nm_crop, _nm_p)\n'
     '                if cfg.depth_loss: points, depths_gt = _nm_p\n'
     '            elif _nm_res is not None and step < _nm_res[1] and masks is None:  # fast_patch\n'
     '                _nm_p = points if cfg.depth_loss else None\n'
     '                pixels, Ks, _nm_p = fast_patch.shrink(pixels, Ks, _nm_res[0], _nm_p)\n'
     '                if cfg.depth_loss: points = _nm_p\n'
     '            height, width = pixels.shape[1:3]\n\n            if cfg.pose_noise:\n'),
    ('    runner = Runner(local_rank, world_rank, world_size, cfg)\n',
     '    if cfg.use_bilateral_grid or cfg.use_fused_bilagrid:  # fast_patch: spawned workers (2 GPUs) never ran the __main__ imports\n'
     '        global BilateralGrid, color_correct, slice, total_variation_loss\n'
     '        if cfg.use_fused_bilagrid: from fused_bilagrid import BilateralGrid, color_correct, slice, total_variation_loss\n'
     '        else: from lib_bilagrid import BilateralGrid, color_correct, slice, total_variation_loss\n'
     '    runner = Runner(local_rank, world_rank, world_size, cfg)\n'),
    ('                    (torch.arange(height, device=self.device) + 0.5) / height,\n'
     '                    (torch.arange(width, device=self.device) + 0.5) / width,\n',
     '                    (torch.arange(height, device=self.device) + 0.5 + (_nm_off[0] if _nm_off else 0)) / (_nm_off[2] if _nm_off else height),  # fast_patch\n'
     '                    (torch.arange(width, device=self.device) + 0.5 + (_nm_off[1] if _nm_off else 0)) / (_nm_off[3] if _nm_off else width),\n'),
    ('            masks = data["mask"].to(device) if "mask" in data else None\n            height, width = pixels.shape[1:3]\n\n            torch.cuda.synchronize()\n',
     '            masks = data["mask"].to(device) if "mask" in data else None\n'
     '            if (os.environ.get("NM_CROP") or os.environ.get("NM_EVAL_L")) and masks is None:  # fast_patch: held-out frames scored at L px like the other runs\n'
     '                import fast_patch; pixels, Ks, _ = fast_patch.shrink(pixels, Ks, fast_patch.base_scale(pixels.shape[1:3]))\n'
     '            height, width = pixels.shape[1:3]\n\n            torch.cuda.synchronize()\n'),
]


def patch(trainer_py):
    """Insert the fast-training hooks (idempotent). Returns False and leaves the file alone unless every edit point is found once."""
    s = open(trainer_py).read()
    if MARK in s: return True
    if any(s.count(a) != 1 for a, _ in EDITS): return False
    for a, b in EDITS: s = s.replace(a, b)
    s = f'import os, sys; sys.path.insert(0, {HERE!r})  {MARK}: where this module lives\n' + s
    open(trainer_py, 'w').write(s); return True


# ---- used by the patched trainer
def thin(ds):
    """Keep every k-th training frame (NM_TRAIN_EVERY). Only the training set: the held-out set is not touched."""
    k = int(os.environ.get('NM_TRAIN_EVERY') or 1)
    if k > 1:
        n = len(ds.indices); ds.indices = ds.indices[::k]
        print(f'FAST training on every {k}. frame: {len(ds.indices)} of {n} training frames', flush=True)


def res_plan(max_steps, spec=None):
    """NM_RES 's:f' -> (scale, step at which full size starts); None = always full size."""
    spec = os.environ.get('NM_RES') if spec is None else spec
    if not spec: return None
    s, f = (float(x) for x in spec.split(':')); s = min(1.0, max(0.1, s)); f = min(1.0, max(0.0, f))
    if s >= 1.0 or f <= 0.0: return None
    until = int(round(f * max_steps)); print(f'FAST resolution schedule: {s} of full size until step {until} of {max_steps}', flush=True)
    return s, until


def small_size(H, W, s): return max(8, int(round(H * s))), max(8, int(round(W * s)))


def shrink(pixels, Ks, s, points=None):
    """One training batch at scale s: photo [B, H, W, 3] averaged down (area), intrinsics [B, 3, 3] scaled by the real size
    ratios, SfM-depth sample positions [B, M, 2] (pixel indices) moved to the same places in the small picture."""
    import torch.nn.functional as F
    H, W = pixels.shape[1:3]; h, w = small_size(H, W, s)
    if (h, w) == (H, W): return pixels, Ks, points
    px = F.interpolate(pixels.permute(0, 3, 1, 2), size=(h, w), mode='area').permute(0, 2, 3, 1).contiguous()
    K = Ks.clone(); K[:, 0, :] = K[:, 0, :] * (w / W); K[:, 1, :] = K[:, 1, :] * (h / H)
    if points is not None:
        r = points.new_tensor([w / W, h / H]); points = ((points + 0.5) * r - 0.5).clamp(min=0)
        points = points.minimum(points.new_tensor([w - 1.0, h - 1.0]))
    return px, K, points


def crop_plan(max_steps, spec=None):
    """NM_CROP 'P:f:L' -> (P, step at which crops start, L); None = off."""
    spec = os.environ.get('NM_CROP') if spec is None else spec
    if not spec: return None
    P, f, L = spec.split(':'); P, L, f = int(P), int(L), min(1.0, max(0.0, float(f)))
    start = int(round(f * max_steps)); print(f'FAST crops: whole frames at {L} px until step {start} of {max_steps}, then {P} px crops at full size', flush=True)
    return P, start, L


def base_scale(hw, L=None):
    """Scale that brings a frame of size hw down to L px on its long side (never up)."""
    L = L or int(os.environ.get('NM_EVAL_L') or (os.environ.get('NM_CROP') or '0:0:1440').split(':')[2]); return min(1.0, L / max(hw))


def crop_step(pixels, Ks, step, plan, pts=None, tries=8, rng=None):
    """One training batch under NM_CROP. Before the plan's start step: the whole frame shrunk to L px (like shrink). After it: a
    random P x P window of the full-size frame, with the intrinsics moved to it and the SfM depth samples (points [1, M, 2] in
    pixels, depths [1, M]) kept only where they fall inside. Of `tries` random windows the one with the most depth samples is
    used; a frame whose windows hold none is trained whole at L px. Returns pixels, Ks, (points, depths) or None, and the
    window (top, left, full height, full width) for the colour grid, or None for a whole frame."""
    import numpy as np
    P, start, L = plan; H, W = pixels.shape[1:3]; s = min(1.0, L / max(H, W))

    def whole():
        if pts is None: px, K, _ = shrink(pixels, Ks, s); return px, K, None, None
        px, K, q = shrink(pixels, Ks, s, pts[0]); return px, K, (q, pts[1]), None
    if step < start or (P >= H and P >= W): return whole()
    rng = rng or np.random; ph, pw = min(P, H), min(P, W); best = None
    for _ in range(tries if pts is not None else 1):
        y, x = int(rng.randint(0, H - ph + 1)), int(rng.randint(0, W - pw + 1))
        if pts is None: best = (y, x, None); break
        p = pts[0][0]; m = (p[:, 0] >= x) & (p[:, 0] <= x + pw - 1) & (p[:, 1] >= y) & (p[:, 1] <= y + ph - 1)
        if best is None or int(m.sum()) > int(best[2].sum()): best = (y, x, m)
    y, x, m = best
    if m is not None and int(m.sum()) == 0: return whole()
    px = pixels[:, y:y + ph, x:x + pw].contiguous(); K = Ks.clone(); K[:, 0, 2] -= x; K[:, 1, 2] -= y
    q = None if pts is None else ((pts[0][0][m] - pts[0].new_tensor([x, y]))[None], pts[1][0][m][None])
    return px, K, q, (y, x, H, W)


def dense_points(points, rgbs):
    """SfM start points + the dense ones (NM_DENSE: npz with xyz float32 [N, 3] in the trainer's world, rgb uint8 [N, 3])."""
    import numpy as np, torch
    d = np.load(os.environ['NM_DENSE']); xyz = torch.from_numpy(d['xyz']).float(); rgb = torch.from_numpy(d['rgb']).float() / 255.0
    print(f'FAST dense start: {len(xyz)} points added to {len(points)} SfM points', flush=True)
    return torch.cat([points, xyz]), torch.cat([rgbs, rgb])


NOMINAL = 30000                                    # the step count gsplat's schedules are written for; --steps-scaler shrinks them together
TOKENS = ('gs', 'prior', 'geo', 'pose', 'packed', 'vadam', '2gpu')       # kinds handled elsewhere (run.py start / the speed check)


def recipe(kind, steps, fused=True, dense=None, full=None):
    """Trainer settings for a variant kind such as 'fbg+thin3+res0.5_0.6+dense' (run.py VARIANTS / BENCH). Tokens:
      fbg          fused colour grid (the plain one if it did not build)        nobg   no colour grid
      thin<k>      train on every k-th training frame                           cache  frames kept in memory
      ppisp        PPISP camera model instead of the colour grid (the grid if PPISP is not installed)
      res<s>_<f>   s of full size for the first f of the steps                  dense  dense start points (if they were made)
      warm         start from a stored model instead of points (final/warm_start.py)
      full         train on the video's own full-size frames (run.py FULL_RES / a prep run's images_full), whole frames
    Returns None for a kind without any of them (the stock recipe), else env (text for the command line), flags, grid (the
    colour-grid flag), scaler (for --steps-scaler with --max-steps NOMINAL: exactly `steps` steps), notes, and data (the data
    folder with full-size frames when a crop token uses it, else None). `full`: that folder, if run.py made one."""
    env, flags, grid, notes, fast, data = {}, [], '--use-bilateral-grid', [], False, None
    for t in kind.split('+'):
        if t == 'fbg':
            fast = True
            if fused: grid = '--use-fused-bilagrid'
            else: notes.append('fused colour grid not installed: plain grid')
        elif t == 'nobg': fast = True; grid = ''
        elif t == 'ppisp':                       # PPISP camera model instead of the colour grid (final/ppisp_patch.py, 11 Dec)
            fast = True
            if PPISP_OK: grid = ''; env['NM_PPISP'] = '1'
            else:
                notes.append('PPISP not installed: colour grid')
                if fused: grid = '--use-fused-bilagrid'
        elif t == 'cache': fast = True; env['NM_CACHE'] = '1'
        elif t.startswith('thin') and t[4:].isdigit(): fast = True; env['NM_TRAIN_EVERY'] = str(int(t[4:]))
        elif t.startswith('crop') and '_' in t:  # crop<P>_<f>: full-size crops from f of the steps on (NM_CROP)
            fast = True; P, f = t[4:].split('_')
            if not full: notes.append('no full-size frames: whole frames only')
            elif 'ppisp' in kind.split('+'): notes.append('crops are not wired into PPISP: whole frames only')
            else: env['NM_CROP'] = f"{int(P)}:{float(f)}:{int(os.environ.get('LONG') or 1440)}"; data = full
        elif t == 'full':                        # whole full-size frames from the first step (15 Dec: 4K video, rented 32 GB card)
            fast = True
            if full: data = full; env['NM_EVAL_L'] = str(int(os.environ.get('LONG') or 1440))   # held-out scores at the usual size: comparable with the
            else: notes.append('no full-size frames: trained at the usual size')                # other runs, and the colour-matched score's solver fails on 8 M pixels
        elif t == 'warm':                        # 17 Dec: continue a stored model (final/warm_start.py; run.py WARM=1)
            fast = True; env['NM_WARM'] = os.environ['WARM_PLY']; env['NM_WORKERS'] = os.environ.get('WARM_WORKERS', '4')
        elif t.startswith('res') and '_' in t:
            fast = True; s, f = t[3:].split('_'); env['NM_RES'] = f'{float(s)}:{float(f)}'
        elif t == 'dense':
            fast = True
            if dense: env['NM_DENSE'] = dense; flags.append(f"--init-scale {float(os.environ.get('DENSE_SCALE') or 0.5)}")
            else: notes.append('no dense points: sparse start')
        elif t not in TOKENS: raise ValueError(f'unknown variant kind {t!r} in {kind!r}')
    if not fast: return None
    if os.environ.get('REFINE_STEPS'):
        # 17 Dec, the venue: --steps-scaler stretches the splat clean-up with the schedule (every 100 steps of 30,000 became every
        # 290 of 87,000, first at step 1,746). In that hall about 0.012 % of the splats fade out per step (the same in the fast
        # test and in the long runs), so 9 to 24 % were dead at the first clean-up, landed as many copies on the few live ones, and
        # the share grew to 99 % (out of memory at step 8,148 and 52,598). The fast test, cleaning up every 26 steps, relocated
        # 0.3 % at a time and held 25.8 dB. REFINE_STEPS = the clean-up interval in REAL steps, whatever the length.
        sc_ = (int(steps) + 0.5) / NOMINAL; rs_ = float(os.environ['REFINE_STEPS'])
        flags.append(f'--strategy.refine-every {max(1, round(rs_ / sc_))} --strategy.refine-start-iter {max(1, round(5 * rs_ / sc_))}')
        notes.append(f'splat clean-up every {int(max(1, round(rs_ / sc_)) * sc_)} steps (REFINE_STEPS)')
    if os.environ.get('TRAIN_FLAGS'):             # further trainer flags as they are (17 Dec: --opacity-reg 0 for the venue, see docs/ROUND3_LOG.md)
        flags.append(os.environ['TRAIN_FLAGS']); notes.append('trainer flags: ' + os.environ['TRAIN_FLAGS'])
    if os.environ.get('PLY_PARTS'):               # the model also written on the way (a run that dies late leaves its newest one): n parts of the schedule
        n_ = max(1, int(os.environ['PLY_PARTS'])); env['NM_PLY_STEPS'] = ','.join(str(int(NOMINAL * k / n_)) for k in range(1, n_ + 1))   # (read by run.py for --ply-steps; as an env word it changes nothing)
    if 'NM_CROP' in env and 'NM_RES' in env: notes.append('crop and res together: the crop schedule decides the size'); env.pop('NM_RES')
    return dict(env=' '.join(f'{k}={v}' for k, v in env.items()), flags=' '.join(flags), grid=grid, scaler=(int(steps) + 0.5) / NOMINAL, notes=notes, data=data)


PPISP_OK = False                                   # run.py sets it once ppisp is installed and its hooks are in the trainer
CACHE_MAX = 350


def cache(ds):
    """NM_CACHE=1: a decoded frame is kept (photo as bytes, 3.5 MB at 1440 px) by the loader worker that read it."""
    if os.environ.get('NM_CACHE') != '1' or len(ds.indices) > CACHE_MAX: return False
    cls = type(ds)
    if getattr(cls, '_nm_cached', False): return True
    import torch
    orig = cls.__getitem__

    def get(self, item):
        store = self.__dict__.setdefault('_nm_store', {})
        if item not in store:
            d = orig(self, item); d['image'] = d['image'].to(torch.uint8); store[item] = d
        d = dict(store[item]); d['image'] = d['image'].float(); return d

    cls.__getitem__ = get; cls._nm_cached = True; print('FAST frames are kept in memory after the first read', flush=True); return True


if __name__ == '__main__':
    print(patch(sys.argv[1]))
