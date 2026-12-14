"""floater_filter.py on a synthetic room: 4 x 3 m box (walls as splats and SfM points), a camera walking a loop inside at 1.4 m,
floaters in the free middle. Free-space and walk-bubble must catch the floaters and never a wall splat; the gate must undo a step
whose score drop is over 0.1 dB. Run: python3 tests/v3/test_floater_filter.py (numpy only)."""
import os, sys, numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'colab', 'real_scenes', 'final'))
import floater_filter as F

rng = np.random.default_rng(1)
def wall_pts(n):
    u = rng.uniform(0, 1, (n, 2)); side = rng.integers(0, 4, n); x = np.where(side == 0, 0, np.where(side == 1, 4, u[:, 0] * 4))
    z = np.where(side == 2, 0, np.where(side == 3, 3, u[:, 0] * 3)); y = u[:, 1] * 2.5
    x = np.where(side < 2, x, x); z = np.where(side < 2, u[:, 0] * 3, z); x = np.where(side >= 2, u[:, 0] * 4, x)
    return np.stack([x, y, z], 1)
pts = wall_pts(1500); walls = wall_pts(1500)
floaters = np.column_stack([rng.uniform(1.2, 2.8, 40), rng.uniform(0.6, 1.8, 40), rng.uniform(1.0, 2.0, 40)])
near_walk = np.array([[2.0, 1.4, 0.65], [3.02, 1.3, 1.5]])               # right on the walk
means = np.concatenate([walls, floaters, near_walk]); W, Fl = len(walls), len(floaters)
opac = np.full(len(means), 0.8); scales = np.full((len(means), 3), 0.02)
t = np.linspace(0, 2 * np.pi, 60, endpoint=False)
cams = np.column_stack([2 + 1.0 * np.cos(t), np.full(60, 1.4), 1.5 + 0.9 * np.sin(t)])
rays = [(c, p) for c in range(60) for p in rng.choice(len(pts), 200, replace=False)]
up = np.array([0, 1.0, 0]); ctx = dict(cams=cams, pts=pts, rays=rays, up=up, floor=0.0, unit=1.0)

fs = F.free_space(means, opac, scales, **ctx)
assert not fs[:W].any(), f'free_space hit {fs[:W].sum()} wall splats'
assert fs[W:W + Fl].mean() > 0.8, f'free_space caught only {fs[W:W + Fl].mean():.2f} of floaters'
wb = F.walk_bubble(means, opac, scales, **ctx)
assert not wb[:W].any() and wb[-2:].all(), (wb[:W].sum(), wb[-2:])
assert F.low_opacity(means, np.where(np.arange(len(means)) == 5, 0.01, 0.8), scales).sum() == 1
big = scales.copy(); big[7] = 3.0; assert F.huge(means, opac, big)[7] and F.huge(means, opac, big).sum() == 1
# gate: a score that drops 0.5 dB if any wall splat goes, rises a little per floater removed
def score(keep): return 30 + 0.01 * (~keep[W:]).sum() - (0.5 if (~keep[:W]).any() else 0)
keep, rep = F.run(means, opac, scales, score, ctx, steps=('free_space', 'walk_bubble', 'outliers'), say=lambda *_: None)
assert keep[:W].all() and (~keep[W:W + Fl]).mean() >= 0.9 and not keep[-2:].any(), rep
assert any(s['step'] == 'outliers' and (s['removed'] == 0 or not s['kept']) for s in rep['steps']), rep
print('ok', {s['step']: (s.get('removed'), s.get('kept')) for s in rep['steps']}, 'psnr', rep['psnr_before'], '->', rep['psnr_after'])
