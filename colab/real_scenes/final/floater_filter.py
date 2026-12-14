"""Floater removal for the web model, each step kept only if it does not cost picture quality (14 Dec).

Steps (the rules other finalists ship, read in their code on 14 Dec; nothing here is new):
  low_opacity   opacity under 0.02                                   (Splats clean_splat.py, CheckMate auto_clean.py)
  huge          longest axis over 0.2 x the scene diagonal (1-99 %)  (Splats clean_splat.py)
  free_space    centre in a 10 cm cell that at least 6 camera-to-point rays pass through, with no SfM point in it or next to it
                                                                     (Claudus remove_floaters.py)
  walk_bubble   within 0.15 m of the filmed camera path, 0.15-2.05 m above the floor: the space the person filming walked
                through is free                                     (Sher clean.py 0.15 m; Claudus 0.32 m, 0.15-2.05 m height)
  outliers      mean distance to the 16 nearest splats over mean + 1.5 sigma   (Splats clean_splat.py --sor-k 16 --std-ratio 1.5)
Gate (Sher110106 export/__main__.py): each step is applied on top of the kept ones and stays only if the held-out raw PSNR
drops by at most 0.10 dB (Sher measured one such filter costing 2.0 dB on a room, so none is applied blind).
The masks are numpy only (tests/v3/test_floater_filter.py); the gate takes a scoring function from the caller (v3_qa.py)."""
import numpy as np

STEPS = ('low_opacity', 'huge', 'free_space', 'walk_bubble', 'outliers')
GATE_DB = 0.10


def _knn_mean(a, k):
    """Mean distance from each row of a to its k nearest other rows (scipy when present, else a voxel-free brute force)."""
    try:
        from scipy.spatial import cKDTree
        d, _ = cKDTree(a).query(a, k=k + 1, workers=-1); return d[:, 1:].mean(1)
    except ImportError:
        out = np.empty(len(a))
        for i in range(0, len(a), 512):
            d = np.linalg.norm(a[i:i + 512, None] - a[None], axis=2); d.sort(1); out[i:i + 512] = d[:, 1:k + 1].mean(1)
        return out


def _near(a, b, r):
    """Is each row of a within r of any row of b."""
    try:
        from scipy.spatial import cKDTree
        return np.isfinite(cKDTree(b).query(a, k=1, distance_upper_bound=r, workers=-1)[0])
    except ImportError:
        out = np.zeros(len(a), bool)
        for i in range(0, len(a), 512): out[i:i + 512] = (np.linalg.norm(a[i:i + 512, None] - b[None], axis=2) < r).any(1)
        return out


def low_opacity(means, opac, scales, **_): return opac < 0.02


def huge(means, opac, scales, **_):
    diag = float(np.linalg.norm(np.percentile(means, 99, 0) - np.percentile(means, 1, 0)))
    return scales.max(1) > 0.2 * diag


def free_space(means, opac, scales, cams=None, pts=None, rays=None, unit=1.0, max_rays=400_000, seed=0, **_):
    """rays: (cam index, point index) pairs (which SfM point each camera saw). unit = metres per scene unit."""
    if rays is None or not len(rays) or pts is None or not len(pts): return np.zeros(len(means), bool)
    v = 0.10 / unit                                                       # 10 cm cells
    r = np.asarray(rays)
    if len(r) > max_rays: r = r[np.random.default_rng(seed).choice(len(r), max_rays, replace=False)]
    o, p = cams[r[:, 0]], pts[r[:, 1]]; L = np.linalg.norm(p - o, axis=1); d = (p - o) / np.maximum(L, 1e-9)[:, None]
    key = lambda c: ((c[:, 0] + 2**20) << 42) | ((c[:, 1] + 2**20) << 21) | (c[:, 2] + 2**20)   # exact, |cell| < 2**20
    hits, prev = [], np.full(len(r), -1, np.int64)
    for t in np.arange(0, L.max(), v / 2):                                # half-cell steps, stopping one cell short of the point
        m = t < L - v
        if not m.any(): break
        k = key(np.floor((o[m] + d[m] * t) / v).astype(np.int64)); new = k != prev[m]     # a ray counts once per cell it crosses
        hits.append(k[new]); prev[np.flatnonzero(m)[new]] = k[new]
    if not hits: return np.zeros(len(means), bool)
    ks, cnt = np.unique(np.concatenate(hits), return_counts=True)
    free = set(ks[cnt >= 6].tolist())
    pc = np.floor(pts / v).astype(np.int64); occ = set()
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1): occ.update(key(pc + np.array([dx, dy, dz])).tolist())
    free -= occ
    if not free: return np.zeros(len(means), bool)
    mk = key(np.floor(means / v).astype(np.int64))
    return np.isin(mk, np.fromiter(free, np.int64))


def walk_bubble(means, opac, scales, cams=None, up=None, floor=0.0, unit=1.0, **_):
    if cams is None or len(cams) < 2: return np.zeros(len(means), bool)
    path = [cams[0]]
    for a, b in zip(cams[:-1], cams[1:]):                                 # the walk, densified to 5 cm
        n = int(np.ceil(np.linalg.norm(b - a) / (0.05 / unit)))
        path.extend(a + (b - a) * t for t in np.linspace(0, 1, max(2, n + 1))[1:])
    path = np.asarray(path); h = (means @ up - floor) * unit
    band = (h > 0.15) & (h < 2.05)
    out = np.zeros(len(means), bool)
    if band.any(): out[band] = _near(means[band], path, 0.15 / unit)
    return out


def outliers(means, opac, scales, **_):
    m = _knn_mean(means, 16); return m > m.mean() + 1.5 * m.std()


def run(means, opac, scales, score, ctx, steps=STEPS, gate=GATE_DB, say=print):
    """Greedy gated filtering. score(keep bool mask) -> held-out raw PSNR of the model with only those splats.
    Returns (keep mask, report dict)."""
    keep = np.ones(len(means), bool); base = score(keep); rep = dict(psnr_before=round(base, 3), steps=[], gate_db=gate)
    fns = dict(low_opacity=low_opacity, huge=huge, free_space=free_space, walk_bubble=walk_bubble, outliers=outliers)
    for name in steps:
        try: drop = fns[name](means, opac, scales, **ctx) & keep
        except Exception as e: rep['steps'].append(dict(step=name, error=str(e)[:160])); say(f'floaters {name}: failed {e}'); continue
        n = int(drop.sum())
        if not n: rep['steps'].append(dict(step=name, removed=0, kept=True)); continue
        cand = keep & ~drop; s = score(cand); ok = base - s <= gate
        rep['steps'].append(dict(step=name, removed=n, psnr=round(s, 3), kept=bool(ok)))
        say(f'floaters {name}: {n} splats, {s:.3f} dB vs {base:.3f} -> {"kept" if ok else "undone"}')
        if ok: keep = cand; base = s
    rep.update(psnr_after=round(base, 3), removed=int((~keep).sum()), splats_after=int(keep.sum()))
    return keep, rep
