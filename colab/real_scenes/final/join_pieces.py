"""Join two splat models of one venue into one (13 Dec, owner: "one video one model, then placed one after another").
Not our code: the placing and the overlap clean-up are splatreg's (BSD-3, github.com/Archerkattri/splatreg): a similarity
transform (move, turn, size) of piece B onto piece A from the two models' own geometry, then one model with the doubled seam
thinned. This file only tries its partial-overlap starters, keeps the most trustworthy result and writes a report.
  python join_pieces.py A.ply B.ply OUT_DIR      -> OUT_DIR/fused.ply, OUT_DIR/b_aligned.ply, OUT_DIR/join_report.json
Env: JOIN_INITS (default robust,features: splatreg's starters for scans that overlap only in part), JOIN_QUALITY (balanced)."""
import json, os, sys, time
import torch
from splatreg.io import load_ply, save_ply
from splatreg.api import register, apply_transform, _cat_scales, _as_col, _cat_optional
from splatreg.core.types import Gaussians
from splatreg.fuse import voxel_dedupe_report, auto_voxel_size

a_path, b_path, out = sys.argv[1:4]; os.makedirs(out, exist_ok=True)
A, B = load_ply(a_path), load_ply(b_path)
rep = dict(tool='splatreg', a=len(A), b=len(B), tries=[])
print('loaded', len(A), 'and', len(B), 'splats', flush=True)


def overlap(P, Q, r, n=20000):
    """Share of (a sample of) Q's splat centres within r of some centre of P: how much of B lands on A after placing."""
    g = torch.Generator().manual_seed(0)
    q = Q[torch.randperm(len(Q), generator=g)[:n]]; p = P[torch.randperm(len(P), generator=g)[:50000]]
    near = torch.zeros(len(q), dtype=torch.bool)
    for i in range(0, len(q), 500):                                                    # 500 x 50k distances at a time (100 MB)
        near[i:i + 500] = torch.cdist(q[i:i + 500], p).min(1).values < r
    return float(near.float().mean())


r_ov = 2 * auto_voxel_size(A); best = None
for init in os.environ.get('JOIN_INITS', 'robust,features').split(','):
    t0 = time.time()
    try: r = register(A, B, transform='sim3', init=init, quality=os.environ.get('JOIN_QUALITY', 'balanced'))
    except Exception as e:
        rep['tries'].append(dict(init=init, error=f'{type(e).__name__}: {str(e)[:300]}')); print(init, 'failed:', e, flush=True); continue
    info = r.info or {}
    Bt = apply_transform(B, r.T, r.scale)
    d = dict(init=init, seconds=round(time.time() - t0, 1), scale=round(float(r.scale), 4), converged=bool(r.converged),
             rmse=None if info.get('rmse') is None else round(float(info['rmse']), 5), ambiguous=bool(info.get('ambiguous', False)),
             confidence=None if info.get('confidence') is None else round(float(info['confidence']), 3),
             b_on_a_share=round(overlap(A.means.float().cpu(), Bt.means.float().cpu(), r_ov), 3), T=[[round(float(x), 6) for x in row] for row in r.T.cpu()])
    rep['tries'].append(d); print('TRY', json.dumps({k: v for k, v in d.items() if k != 'T'}), flush=True)
    key = (not d['ambiguous'], d['confidence'] or 0, d['b_on_a_share'])
    if best is None or key > best[0]: best = (key, d, Bt)

assert best, 'no starter could place piece B: place it by hand (SuperSplat) instead'
_, d, Bt = best; rep['chosen'] = d['init']
rep['trust'] = 'flagged ambiguous: the overlap does not pin the placement' if d['ambiguous'] else 'not flagged'
save_ply(Bt, f'{out}/b_aligned.ply')
fused = Gaussians(means=torch.cat([A.means, Bt.means]), quats=torch.cat([A.quats, Bt.quats]), scales=_cat_scales([A, Bt], A.log_scales),
                  opacities=torch.cat([_as_col(A.opacities), _as_col(Bt.opacities)]), colors=_cat_optional([A.colors, Bt.colors]),
                  log_scales=A.log_scales)
fused, edge = voxel_dedupe_report(fused, auto_voxel_size(A))
save_ply(fused, f'{out}/fused.ply')
rep.update(fused=len(fused), seam_voxel=round(float(edge), 5), overlap_radius=round(float(r_ov), 5))
json.dump(rep, open(f'{out}/join_report.json', 'w'), indent=1)
print('JOIN', json.dumps({k: v for k, v in rep.items() if k != 'tries'}), flush=True)
