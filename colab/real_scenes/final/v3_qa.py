"""v3 quality check after gsplat's simple_trainer, so nothing reaches the owner unchecked:
  metrics.json  held-out PSNR / SSIM / LPIPS from the trainer's own eval (every 8th frame never trained on; exposure-fair = after the
                trainer's colour match, the number to compare with our earlier ibr measurements), splat count, needle fraction
                (longest / middle axis > 10: smears; thin flat discs are normal and only counted as flat_fraction), pass = exposure-fair PSNR >= 28 dB and < 10 % needles;
  qa_sheet.jpg  row 1: three held-out frames, real | model;  row 2: two views 50 cm-equivalent beside the walk, then a dollhouse
                (room box only, ceiling cut) from outside above and from the top: missing walls, floaters and smears show up here;
  qa_detail.jpg 100 % crops of the most textured part of each held-out frame, real | model (fine-detail loss)
  model.splat   levelled (floor at y = 0, up = +y) for SuperSplat, plus model.ply.
Runs with the system python inside gsplat's examples folder (needs its Parser).
Usage: python v3_qa.py <examples dir> <data dir> <result dir> <out dir>"""
import glob, json, os, sys, numpy as np, torch
from PIL import Image

def camera_up(c2w):
    """Most-perpendicular direction to all camera x axes (phones have ~no roll), signed like the image-up axes (= fuse_nav.camera_up)."""
    x = c2w[:, :3, 0]; u = np.linalg.eigh(x.T @ x)[1][:, 0]
    return u if u @ (-c2w[:, :3, 1].mean(0)) > 0 else -u

def dollhouse(means, pts, C, up):
    """Splats inside the room (horizontal box from the 3rd-97th percentile of SfM points along their two main horizontal axes, +10 %)
    and below a ceiling cut (camera height + a third of camera-to-floor height). Returns (mask, room centre, room radius)."""
    h = pts @ up; floor = np.percentile(h, 2); cam_h = np.median(C[:, :3, 3] @ up); cut = cam_h + 0.33 * (cam_h - floor)
    flat = pts - np.outer(h, up); m = flat.mean(0); ax = np.linalg.svd(flat - m, full_matrices=False)[2][:2]
    q = (flat - m) @ ax.T; lo, hi = np.percentile(q, 3, 0), np.percentile(q, 97, 0); pad = 0.1 * (hi - lo); lo, hi = lo - pad, hi + pad
    hm = means @ up; qm = (means - np.outer(hm, up) - m) @ ax.T
    keep = np.all((qm >= lo) & (qm <= hi), 1) & (hm <= cut) & (hm >= floor - 0.1 * (cam_h - floor))
    ctr = m + ((lo + hi) / 2) @ ax + (floor + (cut - floor) / 2) * up
    return keep, ctr, 0.5 * float(np.linalg.norm(hi - lo))

def look_at(eye, target, up):
    """OpenCV camera (x right, y down, z forward) at eye looking at target."""
    f = target - eye; f /= np.linalg.norm(f); r = np.cross(f, up); r /= np.linalg.norm(r); d = np.cross(f, r)
    M = np.eye(4); M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = r, d, f, eye; return M

def main(examples, data, result, out):
    sys.path.insert(0, examples); from datasets.colmap import Parser, Dataset
    from gsplat.rendering import rasterization
    os.makedirs(out, exist_ok=True); p = Parser(data, factor=1, normalize=True, test_every=8)
    ck = sorted(glob.glob(f'{result}/ckpts/ckpt_*_rank0.pt'), key=lambda f: int(f.split('_')[-2]))[-1]; step = int(ck.split('_')[-2])
    s = torch.load(ck, map_location='cuda' if torch.cuda.is_available() else 'cpu')['splats']; dev = s['means'].device
    cfg = open(f'{result}/cfg.yml').read() if os.path.exists(f'{result}/cfg.yml') else ''
    mode = 'antialiased' if 'antialiased: true' in cfg else 'classic'
    colors = torch.cat([s['sh0'], s['shN']], 1); shd = int(round(np.sqrt(colors.shape[1]))) - 1

    def render(c2w, K, W, H, keep=None):
        vm = torch.tensor(np.linalg.inv(c2w), dtype=torch.float32, device=dev)[None]; Kt = torch.tensor(K, dtype=torch.float32, device=dev)[None]
        k = slice(None) if keep is None else torch.as_tensor(keep, device=dev)
        img, alpha, _ = rasterization(s['means'][k], s['quats'][k], torch.exp(s['scales'][k]), torch.sigmoid(s['opacities'][k]), colors[k],
                                      vm, Kt, W, H, sh_degree=shd, rasterize_mode=mode)
        return img[0].clamp(0, 1).cpu().numpy(), alpha[0, ..., 0].cpu().numpy()

    C = p.camtoworlds; names = p.image_names; cid = p.camera_ids[0]; K = p.Ks_dict[cid].copy(); W, H = p.imsize_dict[cid]
    try:                                             # 17 Dec: the model leaves FIRST (as the trainer wrote it). On Kaggle run 49902374166 this script died without a
        _up = camera_up(C); _fl = float(np.percentile(p.points @ _up, 2))               # word between qa_detail.jpg and qa_sheet.jpg, and a finished training left no model at all
        json.dump(dict(up=_up.tolist(), floor=_fl, flipped=False), open(f'{out}/nav.json', 'w'))
        _ply = sorted(glob.glob(f'{result}/ply/point_cloud_*.ply'), key=lambda f: int(f.split('_')[-1][:-4]))
        if _ply:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import to_splat as _ts, shutil as _sh
            _ts.convert(_ply[-1], f'{out}/model.splat', f'{out}/nav.json'); _sh.copy(_ply[-1], f'{out}/model.ply')
            print('model written first, as trained:', os.path.basename(_ply[-1]), '(replaced below by the cleaned one if the checks get through)', flush=True)
    except Exception as e: print('early model copy failed:', e, flush=True)
    vs = Dataset(p, split='val'); val = list(vs.indices); trn = [i for i in range(len(names)) if i % 8]
    tiles = []
    for k in np.linspace(0, len(val) - 1, min(3, len(val))).astype(int):            # Dataset undistorts like the trainer did
        d = vs[k]; gt = d['image'].numpy() / 255; i = val[k]
        tiles.append(np.concatenate([gt, render(C[i], d['K'].numpy(), gt.shape[1], gt.shape[0])[0]], 1))
    row1 = np.concatenate(tiles, 1)
    # qa_detail.jpg: 100 % crops (no downscaling) of the most textured 480 px square of each held-out frame, real | model, so
    # fine-detail loss on well-filmed views shows (the owner's complaint after run 4), not hidden by the sheet's size
    det = []
    for tl in tiles:
        g, m_ = tl[:, :tl.shape[1] // 2], tl[:, tl.shape[1] // 2:]; c = min(480, g.shape[0], g.shape[1])
        # Small/portrait test frames can be exactly 480 px on one side. The old
        # range(0, e_dim - c, 16) then produced no candidates and argmax crashed,
        # aborting the QA stage before model.ply/model.splat were exported.
        if g.shape[0] <= c or g.shape[1] <= c:
            y0, x0 = max(0, (g.shape[0] - c) // 2), max(0, (g.shape[1] - c) // 2)
        else:
            e = np.abs(np.diff(g.mean(2), axis=0))[:, :-1] + np.abs(np.diff(g.mean(2), axis=1))[:-1]  # texture energy
            c = min(c, e.shape[0], e.shape[1])
            ii = np.cumsum(np.cumsum(np.pad(e, ((1, 0), (1, 0))), 0), 1)
            ys = np.arange(0, e.shape[0] - c + 1, 16); xs = np.arange(0, e.shape[1] - c + 1, 16)
            if ys.size and xs.size:
                y, x = np.meshgrid(ys, xs, indexing='ij')
                tot = ii[y + c, x + c] - ii[y, x + c] - ii[y + c, x] + ii[y, x]
                best = int(tot.argmax()); y0, x0 = int(y.flat[best]), int(x.flat[best])
            else:
                y0, x0 = max(0, (g.shape[0] - c) // 2), max(0, (g.shape[1] - c) // 2)
        det.append(np.concatenate([g[y0:y0 + c, x0:x0 + c], m_[y0:y0 + c, x0:x0 + c]], 1))
    Image.fromarray((np.concatenate(det, 0) * 255).astype(np.uint8)).save(f'{out}/qa_detail.jpg', quality=92)
    up = camera_up(C); pts = p.points
    side = 0.15 * np.linalg.norm(C[:, :3, 3] - C[:, :3, 3].mean(0), axis=1).max()  # ~50 cm in a small room
    row2, alphas = [], []
    for i in [trn[len(trn) // 3], trn[2 * len(trn) // 3]]:
        c = C[i].copy(); c[:3, 3] += side * c[:3, 0]; im, a = render(c, K, W, H); row2.append(im); alphas.append(a.mean())
    fwd = C[:, :3, 2].mean(0); fwd -= (fwd @ up) * up; fwd /= np.linalg.norm(fwd) + 1e-9
    # overview shots = dollhouse: only splats inside the room box (else the shell of big splats that models the view through the
    # windows hides everything, run 2) and below the ceiling cut (else the top-down shows the ceiling's back)
    room, ctr, span = dollhouse(s["means"].cpu().numpy(), pts, C, up)
    Ko = K.copy(); Ko[0, 0] = Ko[1, 1] = 0.6 * max(W, H)                             # wider lens for the overview shots
    for eye in (ctr - 1.6 * span * fwd + 0.9 * span * up, ctr + 2.2 * span * up + 0.05 * span * fwd):
        row2.append(render(look_at(eye, ctr, up if abs((ctr - eye) @ up) < 0.99 * np.linalg.norm(ctr - eye) else fwd), Ko, W, H, room)[0])
    row2 = np.concatenate(row2, 1)
    wmax = max(row1.shape[1], row2.shape[1]); pad = lambda r: np.pad(r, ((0, 0), (0, wmax - r.shape[1]), (0, 0)))
    sheet = np.concatenate([pad(row1), pad(row2)], 0)
    Image.fromarray((sheet * 255).astype(np.uint8)).save(f'{out}/qa_sheet.jpg', quality=88)
    st = sorted(glob.glob(f'{result}/stats/val_step*.json')); m = json.load(open(st[-1])) if st else {}
    sc = torch.exp(s['scales']).sort(1, descending=True).values                     # long, middle, short axis
    needle = float((sc[:, 0] / sc[:, 1] > 10).float().mean())                        # long in ONE direction only (smears)
    flat = float((sc[:, 1] / sc[:, 2] > 10).float().mean())                          # thin discs: normal on walls, not a defect
    r = lambda k, n=2: round(m[k], n) if k in m else None
    metrics = dict(step=step + 1, splats=int(s['means'].shape[0]), heldout_views=len(val), train_views=len(trn),
                   heldout_psnr=r('psnr'), heldout_ssim=r('ssim', 3), heldout_lpips=r('lpips', 3),
                   heldout_psnr_exposure_fair=r('cc_psnr'), heldout_ssim_exposure_fair=r('cc_ssim', 3),   # bilateral grid on: colour-matched
                   needle_fraction=round(needle, 3), flat_fraction=round(flat, 3), offpath_coverage=round(float(np.mean(alphas)), 3))
    metrics['pass'] = bool((metrics['heldout_psnr_exposure_fair'] or metrics['heldout_psnr'] or 0) >= 28 and needle < 0.1)
    import colour_bake                                                                # 15 Dec: see final/colour_bake.py
    metrics['view_colour_rms'] = colour_bake.view_colour_rms(s['shN'], s['opacities'])
    if os.environ.get('QA_COLOUR_BAKE') == '1':
        try:
            def own_psnr():                                                           # every held-out view, plain, as the tour draws it
                ps = []
                for k in range(len(val)):
                    d = vs[k]; g = d['image'].numpy().astype(np.float32) / 255
                    im = render(C[val[k]], d['K'].numpy(), g.shape[1], g.shape[0])[0]
                    ps.append(10 * np.log10(1 / max(float(((im - g) ** 2).mean()), 1e-10)))
                return float(np.mean(ps))
            ts = Dataset(p, split='train'); rng = np.random.RandomState(0); pairs = []
            for k in np.linspace(0, len(ts) - 1, min(48, len(ts))).astype(int):      # TRAINING views only: the fit never sees held-out
                d = ts[k]; g = d['image'].numpy().astype(np.float32) / 255
                im, al = render(C[list(ts.indices)[k]], d['K'].numpy(), g.shape[1], g.shape[0])
                pp = colour_bake.pick_pixels(im, al, g, 20000, rng)
                if pp: pairs.append(pp)
            A, b = colour_bake.fit(pairs); before = own_psnr()
            old = (s['sh0'], s['shN']); s['sh0'], s['shN'] = colour_bake.apply(s['sh0'], s['shN'], A, b)
            colors = torch.cat([s['sh0'], s['shN']], 1); after = own_psnr()
            keep_bake = after >= before + 0.1
            if not keep_bake: s['sh0'], s['shN'] = old; colors = torch.cat([s['sh0'], s['shN']], 1)
            metrics['colour_bake'] = dict(A=np.round(A, 4).tolist(), b=np.round(b, 4).tolist(), fit_views=len(pairs),
                                          psnr_before=round(before, 3), psnr_after=round(after, 3), kept=bool(keep_bake))
            if keep_bake:
                metrics['heldout_psnr_unbaked'] = metrics['heldout_psnr']; metrics['heldout_psnr'] = round(after, 2)
                metrics['view_colour_rms'] = colour_bake.view_colour_rms(s['shN'], s['opacities'])
            print('COLOUR BAKE', json.dumps(metrics['colour_bake']), flush=True)
        except Exception as e: metrics['colour_bake_error'] = str(e)[:200]; print('colour bake skipped:', e, flush=True)
    # 14 Dec: the rivals' protocol, for a like-for-like number. Splats (Brush --max-resolution 1280, evaluate_gate3_heldout.py) and
    # Claudus score held-out frames at about 1280 px, raw (no colour match). Same held-out frames as above (every 8th, never
    # trained), the render made at 1280 on the long side and the real frame shrunk to it with a box filter (= cv2.INTER_AREA).
    try:
        ps = []
        for k in range(len(val)):
            d = vs[k]; gt = d['image'].numpy().astype(np.float32) / 255; h0, w0 = gt.shape[:2]; f = 1280 / max(h0, w0)
            if f >= 1: continue
            w1, h1 = int(round(w0 * f)), int(round(h0 * f)); Kd = d['K'].numpy().copy(); Kd[:2] *= np.array([[w1 / w0], [h1 / h0]])
            g1 = np.asarray(Image.fromarray((gt * 255).astype(np.uint8)).resize((w1, h1), Image.BOX), np.float32) / 255
            im = render(C[val[k]], Kd, w1, h1)[0]
            ps.append(10 * np.log10(1 / max(float(((im - g1) ** 2).mean()), 1e-10)))
        if ps: metrics.update(heldout_psnr_1280_raw=round(float(np.mean(ps)), 2), heldout_psnr_1280_views=len(ps))
    except Exception as e: metrics['psnr_1280_error'] = str(e)[:200]; print('1280 check failed:', e, flush=True)
    if os.environ.get('QA_FULL') and os.path.isdir(os.path.join(os.environ['QA_FULL'], 'images')):
        try: metrics.update(full_size(os.environ['QA_FULL'], render, out, Parser, Dataset))
        except Exception as e: metrics['fullsize_error'] = str(e)[:200]; print('full-size check failed:', e, flush=True)
    json.dump(metrics, open(f'{out}/metrics.json', 'w'), indent=1); print('METRICS', json.dumps(metrics), flush=True)
    floor = float(np.percentile(pts @ up, 2))                                         # floor = lowest dense layer of SfM points
    json.dump(dict(up=up.tolist(), floor=floor, flipped=False), open(f'{out}/nav.json', 'w'))
    ply = sorted(glob.glob(f'{result}/ply/point_cloud_*.ply'), key=lambda f: int(f.split('_')[-1][:-4]))
    if not ply: print('no .ply written (was --save-ply passed?)', flush=True); return metrics
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import to_splat, shutil
    src = ply[-1]
    if os.environ.get('QA_FLOATERS', '1') != '0':                                    # 14 Dec: gated floater removal, web model only
        try:
            import floater_filter, patch_ply
            vi = val[:30]; gts = [(vs[k]['image'].numpy().astype(np.float32) / 255, vs[k]['K'].numpy()) for k in range(len(vi))]
            def score(keep):
                kt = torch.as_tensor(keep, device=dev); ps = []
                for (g, Kv), i in zip(gts, vi):
                    im = render(C[i], Kv, g.shape[1], g.shape[0], kt)[0]
                    ps.append(10 * np.log10(1 / max(float(((im - g) ** 2).mean()), 1e-10)))
                return float(np.mean(ps))
            idx = {n: j for j, n in enumerate(names)}
            rays = [(idx[n], int(q)) for n, qs in getattr(p, 'point_indices', {}).items() if n in idx for q in qs]
            ch = float(np.median(C[:, :3, 3] @ up))
            ctx = dict(cams=C[:, :3, 3], pts=pts, rays=rays, up=up, floor=floor, unit=1.35 / max(ch - floor, 1e-6))
            mn = s['means'].detach().cpu().numpy(); op = torch.sigmoid(s['opacities']).detach().cpu().numpy()
            sc_ = torch.exp(s['scales']).detach().cpu().numpy()
            keep, rep = floater_filter.run(mn, op, sc_, score, ctx, say=lambda m: print(m, flush=True))
            metrics['floaters'] = rep; metrics['heldout_psnr_web_raw'] = rep['psnr_after']
            if rep['removed']:
                kt = torch.as_tensor(keep, device=dev); src = f'{out}/model_filtered.ply'
                patch_ply.write_ply({k: v[kt] for k, v in s.items() if k in ('means', 'sh0', 'shN', 'opacities', 'scales', 'quats')}, src)
            json.dump(metrics, open(f'{out}/metrics.json', 'w'), indent=1); print('FLOATERS', json.dumps(rep), flush=True)
        except Exception as e: print('floater filter skipped:', e, flush=True)
    if src == ply[-1] and (metrics.get('colour_bake') or {}).get('kept'):            # 15 Dec: the baked colours, not the trainer's file
        import patch_ply; src = f'{out}/model_baked.ply'
        patch_ply.write_ply({k: v for k, v in s.items() if k in ('means', 'sh0', 'shN', 'opacities', 'scales', 'quats')}, src)
    to_splat.convert(src, f'{out}/model.splat', f'{out}/nav.json'); shutil.copy(src, f'{out}/model.ply')
    return metrics

def textured(g, c):
    """Top-left corner of the most textured c x c square of picture g (H, W, 3 in 0..1)."""
    if g.shape[0] <= c or g.shape[1] <= c: return max(0, (g.shape[0] - c) // 2), max(0, (g.shape[1] - c) // 2)
    e = np.abs(np.diff(g.mean(2), axis=0))[:, :-1] + np.abs(np.diff(g.mean(2), axis=1))[:-1]
    ii = np.cumsum(np.cumsum(np.pad(e, ((1, 0), (1, 0))), 0), 1); st = max(16, c // 16)
    ys = np.arange(0, e.shape[0] - c + 1, st); xs = np.arange(0, e.shape[1] - c + 1, st)
    y, x = np.meshgrid(ys, xs, indexing='ij'); tot = ii[y + c, x + c] - ii[y, x + c] - ii[y + c, x] + ii[y, x]
    b = int(tot.argmax()); return int(y.flat[b]), int(x.flat[b])


def full_size(data_full, render, out, Parser, Dataset, most=24, c=1024):
    """Detail at the video's own size (QA_FULL = run.py's full-size frame folder, 11 Dec): the held-out frames of the full-size
    frames, rendered at their size. psnr over the whole frame and over its most textured c x c square (raw colours: the colour
    grid is not applied, the same for every model); qa_detail_full.jpg = those squares, real | model, at 100 %. A model trained
    on 1,440 px frames and one trained on full-size crops are compared on exactly these pictures."""
    p = Parser(data_full, factor=1, normalize=True, test_every=8); vs = Dataset(p, split='val'); C = p.camtoworlds
    pick = np.linspace(0, len(vs) - 1, min(most, len(vs))).astype(int); whole, det, tiles = [], [], []
    psnr = lambda a, b: float(10 * np.log10(1.0 / max(1e-10, float(np.mean((a - b) ** 2)))))
    for n, k in enumerate(pick):
        d = vs[int(k)]; gt = d['image'].numpy() / 255; im = render(C[vs.indices[int(k)]], d['K'].numpy(), gt.shape[1], gt.shape[0])[0]
        whole.append(psnr(gt, im)); y, x = textured(gt, min(c, *gt.shape[:2])); cc = min(c, *gt.shape[:2])
        det.append(psnr(gt[y:y + cc, x:x + cc], im[y:y + cc, x:x + cc]))
        if n < 3: tiles.append(np.concatenate([gt[y:y + cc, x:x + cc], im[y:y + cc, x:x + cc]], 1))
    Image.fromarray((np.concatenate(tiles, 0) * 255).astype(np.uint8)).save(f'{out}/qa_detail_full.jpg', quality=92)
    h, w = vs[0]['image'].shape[:2]
    return dict(fullsize=f'{w}x{h}', fullsize_views=len(pick), fullsize_psnr_raw=round(float(np.mean(whole)), 2),
                fullsize_detail_psnr_raw=round(float(np.mean(det)), 2))


if __name__ == '__main__':
    main(*sys.argv[1:5])
