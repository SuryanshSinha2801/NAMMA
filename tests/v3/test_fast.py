"""Fast training (plan of 26 Nov): the trainer patch, the variant recipes and the dense start. No GPU, no gsplat, no downloads."""
import os, sys
import numpy as np
import pytest

FIN = os.path.join(os.path.dirname(__file__), '..', '..', 'colab', 'real_scenes', 'final')
sys.path.insert(0, os.path.abspath(FIN))
import fast_patch, dense_init                                                             # noqa: E402

# the lines of gsplat 1.5.3's simple_trainer.py that the patch hooks into, in file order
TRAINER = '''import os
def create_splats_with_optimizers(parser, init_type="sfm"):
    if init_type == "sfm":
        points = 1
    else:
        raise ValueError("Please specify a correct init_type: sfm or random")
    return points
class Runner:
    def __init__(self):
        self.trainset = Dataset(self.parser, split="train")
        self.valset = Dataset(self.parser, split="val")
    def train(self):
        pbar = tqdm.tqdm(range(init_step, max_steps))
        for step in pbar:
            height, width = pixels.shape[1:3]

            if cfg.pose_noise:
                pass
            if cfg.use_bilateral_grid:
                grid_y, grid_x = torch.meshgrid(
                    (torch.arange(height, device=self.device) + 0.5) / height,
                    (torch.arange(width, device=self.device) + 0.5) / width,
                    indexing="ij",
                )
    def eval(self):
        for i in range(3):
            masks = data["mask"].to(device) if "mask" in data else None
            height, width = pixels.shape[1:3]

            torch.cuda.synchronize()
def main(local_rank, world_rank, world_size, cfg):
    runner = Runner(local_rank, world_rank, world_size, cfg)
'''


def test_patch_applies_once_and_compiles(tmp_path):
    f = tmp_path / 'simple_trainer.py'; f.write_text(TRAINER)
    assert fast_patch.patch(str(f)) is True
    s = f.read_text(); compile(s, 'simple_trainer.py', 'exec')
    assert s.count('fast_patch.thin(self.trainset)') == 1 and s.count('fast_patch.shrink(') == 2 and s.count('fast_patch.dense_points(') == 1
    assert 'global BilateralGrid, color_correct, slice, total_variation_loss' in s      # the two-GPU import fix
    assert s.index('fast_patch.shrink(') < s.index('if cfg.pose_noise') and s.index('fast_patch.shrink(') < s.index('def eval')   # training loop only
    assert fast_patch.patch(str(f)) is True and f.read_text() == s                     # a second call changes nothing
    tr, ev = s.index('def train'), s.index('def eval')                                  # crops: hook + colour grid in training,
    assert tr < s.index('fast_patch.crop_step(') < s.index('if cfg.pose_noise') < s.index('_nm_off[0] if _nm_off') < ev   # whole frames
    assert s.index('fast_patch.base_scale(') > ev                                        # at L px for the held-out scores


def test_patch_leaves_an_unknown_trainer_alone(tmp_path):
    f = tmp_path / 'simple_trainer.py'; other = TRAINER.replace('if cfg.pose_noise:', 'if cfg.something_else:'); f.write_text(other)
    assert fast_patch.patch(str(f)) is False and f.read_text() == other


def test_recipe_tokens():
    assert fast_patch.recipe('gs', 30000) is None and fast_patch.recipe('prior+geo', 30000) is None      # stock recipes: untouched
    r = fast_patch.recipe('fbg+thin3+res0.5_0.6+dense', 15000, fused=True, dense='/x/dense.npz')
    assert r['grid'] == '--use-fused-bilagrid' and 'NM_TRAIN_EVERY=3' in r['env'] and 'NM_RES=0.5:0.6' in r['env'] and 'NM_DENSE=/x/dense.npz' in r['env']
    assert '--init-scale' in r['flags'] and r['notes'] == []
    r = fast_patch.recipe('fbg+dense', 15000, fused=False, dense=None)                                    # nothing installed / made:
    assert r['grid'] == '--use-bilateral-grid' and 'NM_DENSE' not in r['env'] and len(r['notes']) == 2     # falls back and says so
    assert fast_patch.recipe('nobg', 7000)['grid'] == ''
    assert fast_patch.recipe('fbg+2gpu+packed', 7000)['env'] == ''
    with pytest.raises(ValueError): fast_patch.recipe('fbg+tihn3', 7000)                                 # a typo must not pass silently


def test_scaler_gives_exactly_the_asked_steps():
    for steps in (500, 6999, 7000, 10000, 12345, 15000, 20000, 30000):
        assert int(fast_patch.NOMINAL * fast_patch.recipe('fbg', steps)['scaler']) == steps


def test_resolution_plan_ends_at_full_size():
    assert fast_patch.res_plan(15000, '') is None and fast_patch.res_plan(15000, '1.0:0.6') is None and fast_patch.res_plan(15000, '0.5:0') is None
    s, until = fast_patch.res_plan(15000, '0.5:0.6')
    assert s == 0.5 and until == 9000                                                    # steps 9000.. run at full size
    assert fast_patch.res_plan(700, '0.5:1')[1] == 700                                   # the speed check: small all the way


def test_thin_keeps_every_kth_training_frame_only(monkeypatch):
    class DS: pass
    allf = np.arange(924); tr, va = DS(), DS(); tr.indices = allf[allf % 8 != 0]; va.indices = allf[allf % 8 == 0]
    monkeypatch.setenv('NM_TRAIN_EVERY', '3'); fast_patch.thin(tr)
    assert len(tr.indices) == 270 and not set(tr.indices) & set(va.indices) and len(va.indices) == 116   # held-out frames untouched
    monkeypatch.delenv('NM_TRAIN_EVERY'); before = tr.indices.copy(); fast_patch.thin(tr); assert (tr.indices == before).all()


def test_shrink_keeps_the_picture_and_the_cameras_together():
    torch = pytest.importorskip('torch')
    H, W = 808, 1440; px = torch.rand(1, H, W, 3); K = torch.tensor([[[1100.0, 0, 720.0], [0, 1100.0, 404.0], [0, 0, 1]]])
    pts = torch.tensor([[[0.0, 0.0], [1439.0, 807.0], [719.5, 403.5]]])
    p2, K2, q = fast_patch.shrink(px, K, 0.5, pts)
    assert p2.shape == (1, 404, 720, 3) and abs(float(p2.mean() - px.mean())) < 1e-3     # area average: same brightness
    assert torch.allclose(K2[0, 0], K[0, 0] * 0.5) and torch.allclose(K2[0, 1], K[0, 1] * 0.5) and K[0, 0, 0] == 1100   # input not changed
    assert q.min() >= 0 and q[0, 1, 0] <= 719 and q[0, 1, 1] <= 403                       # sample positions stay inside
    assert torch.allclose(q[0, 2], torch.tensor([359.5, 201.5]))                          # the picture centre stays the centre
    same = fast_patch.shrink(px, K, 1.0, pts); assert same[0] is px


# ---- dense start: a made-up room (a box seen from inside) with exact depth maps
ROOM = np.array([4.0, 2.6, 3.0])                                                          # x, y (height), z in "metres"


def look(eye, yaw):
    """Camera-to-world, +z forward (OpenCV), level, turned by yaw about the vertical (y down in the camera)."""
    f = np.array([np.sin(yaw), 0.0, np.cos(yaw)]); r = np.array([np.cos(yaw), 0.0, -np.sin(yaw)]); d = np.cross(f, r)
    c = np.eye(4); c[:3, 0], c[:3, 1], c[:3, 2], c[:3, 3] = r, d, f, eye; return c


def box_depth(c2w, K, h, w):
    """Exact z-depth of the room's inside walls for every pixel."""
    v, u = np.mgrid[0:h, 0:w]; d = np.stack([(u + 0.5 - K[0, 2]) / K[0, 0], (v + 0.5 - K[1, 2]) / K[1, 1], np.ones((h, w))], -1)
    dw = d @ c2w[:3, :3].T; o = c2w[:3, 3]; t = np.full((h, w), np.inf)
    for ax in range(3):
        for wall in (0.0, ROOM[ax]):
            with np.errstate(divide='ignore', invalid='ignore'): tt = (wall - o[ax]) / dw[..., ax]
            t = np.where((tt > 1e-6) & (tt < t), tt, t)
    return t.astype(np.float32)                                                           # d has z = 1, so t is the z-depth


def wall_distance(p): return np.minimum(p, ROOM - p).min(1)


def views(n=10, h=90, w=160):
    K = np.array([[110.0, 0, w / 2], [0, 110.0, h / 2], [0, 0, 1]]); cs = [look(np.array([2.0 + 0.5 * np.cos(a), 1.3, 1.5 + 0.4 * np.sin(a)]), a) for a in np.linspace(0, 2 * np.pi, n, endpoint=False)]
    return [box_depth(c, K, h, w) for c in cs], [K] * n, cs, [np.full((h, w, 3), 100 + 10 * i, np.uint8) for i in range(n)]


def test_dense_points_land_on_the_walls():
    D, K, C, I = views(); xyz, rgb = dense_init.cloud(D, K, C, I, voxel=0.04)
    assert len(xyz) > 2000 and rgb.dtype == np.uint8 and rgb.min() >= 100 and rgb.max() <= 190
    assert np.percentile(np.abs(wall_distance(xyz)), 99) < 0.03                           # on a wall, floor or ceiling


def test_one_wrong_depth_map_plants_nothing_in_the_air():
    D, K, C, I = views(); D[3] = D[3] * 0.6                                               # one frame's depth far too short
    xyz, _ = dense_init.cloud(D, K, C, I, voxel=0.04)
    assert np.mean(wall_distance(xyz) > 0.15) < 0.01                                      # its points had no second frame agreeing
    alone, _ = dense_init.cloud(D[3:4], K[3:4], C[3:4], I[3:4], voxel=0.04)
    assert len(alone) == 0                                                                # a single frame never passes on its own


def test_cap_and_edges():
    D, K, C, I = views(); xyz, _ = dense_init.cloud(D, K, C, I, voxel=0.04, cap=500); assert len(xyz) == 500
    z = np.ones((6, 8), np.float32); z[:, 4:] = 3.0; e = dense_init.edges(z)
    assert e[:, 3].all() and e[:, 4].all() and not e[:, :3].any() and not e[:, 5:].any()   # only the two sides of the jump


def test_sfm_scale_recovers_the_scale():
    D, K, C, _ = views(1, 90, 160); z = D[0]; c2w = C[0]; rng = np.random.default_rng(0)
    v, u = rng.integers(5, 85, 200), rng.integers(5, 155, 200); d = z[v, u]
    pc = np.stack([(u + 0.5 - K[0][0, 2]) / 110.0 * d, (v + 0.5 - K[0][1, 2]) / 110.0 * d, d], 1); pts = pc @ c2w[:3, :3].T + c2w[:3, 3]
    s, n, spread = dense_init.sfm_scale(z / 2.5, K[0], 160, 90, np.linalg.inv(c2w), pts)   # the network's depth is 2.5x too small
    assert n >= 150 and abs(s - 2.5) < 0.05 and spread < 0.02
    assert dense_init.sfm_scale(z, K[0], 160, 90, np.linalg.inv(c2w), pts[:10])[0] is None  # too few points to trust


# ---- preset 'fast': frames and mesh cameras
def test_fast_frame_cap_is_a_room_sized_number():
    import budget
    assert budget.fast_frame_cap(280) == 300                                              # the switch room's walk: 934 frames before
    assert budget.fast_frame_cap(60) == 300 and budget.frame_count(60, budget.fast_frame_cap(60)) == 200   # a short walk keeps run 4's density
    assert budget.fast_frame_cap(600) == 600                                              # a longer walk (more rooms) gets more
    assert budget.sfm_minutes(300) < 8 < 30 < budget.sfm_minutes(934)                     # what that does to the camera solve
    assert budget.mesh_minutes(100, 384) < 10 < 60 < budget.mesh_minutes(924, 512)        # and to the mesh (100 cameras, 384 voxels)


def test_mesh_cameras_are_spread_over_the_whole_walk():
    pytest.importorskip('torch')
    import mesh_tsdf
    allf = np.arange(924); items = [(int(i), 'train', k) for k, i in enumerate(allf[allf % 8 != 0])] + [(int(i), 'val', k) for k, i in enumerate(allf[allf % 8 == 0])]
    assert mesh_tsdf.pick_cameras(items) == sorted(items) and mesh_tsdf.pick_cameras(items[:50], 100) == sorted(items[:50])
    got = mesh_tsdf.pick_cameras(items, 100); idx = [g[0] for g in got]
    assert len(got) == 100 and idx == sorted(idx) and idx[0] == 0 and idx[-1] == 923
    assert max(np.diff(idx)) <= 10                                                        # no stretch of the walk is left out


def test_ppisp_kind_swaps_the_colour_grid_only_when_ppisp_is_installed():
    """11 Dec: kind 'ppisp' turns the colour grid off and PPISP on; without the package the run keeps the colour grid."""
    import fast_patch
    old = fast_patch.PPISP_OK
    try:
        fast_patch.PPISP_OK = True; r = fast_patch.recipe('ppisp+dense', 15000, True, None)
        assert r['grid'] == '' and 'NM_PPISP=1' in r['env']
        fast_patch.PPISP_OK = False; r = fast_patch.recipe('ppisp+dense', 15000, True, None)
        assert r['grid'] == '--use-fused-bilagrid' and 'NM_PPISP' not in r['env'] and any('PPISP' in n for n in r['notes'])
    finally: fast_patch.PPISP_OK = old


def test_ppisp_patch_fits_the_trainer_lines_it_names(tmp_path):
    """Every edit of ppisp_patch names lines of gsplat 1.5.3's trainer; a made-up trainer with exactly those lines is patched
    once, and a second call changes nothing."""
    import ppisp_patch
    t = tmp_path / 'simple_trainer.py'; t.write_text('\n'.join(a for a, _ in ppisp_patch.EDITS))
    assert ppisp_patch.patch(str(t)) is True; one = t.read_text()
    assert ppisp_patch.patch(str(t)) is True and t.read_text() == one and one.count('NM_PPISP') == 1
    (tmp_path / 'other.py').write_text('print(1)\n'); assert ppisp_patch.patch(str(tmp_path / 'other.py')) is False


# ---- full-size crops (11 Dec)
def test_crop_token_needs_full_size_frames():
    r = fast_patch.recipe('fbg+dense+prior+crop1024_0.5', 28000, dense='/x/d.npz', full='/w/data_full')
    assert 'NM_CROP=1024:0.5:' in r['env'] and r['data'] == '/w/data_full' and r['notes'] == []
    r = fast_patch.recipe('fbg+crop1024_0.5', 28000, full=None)                         # no full-size frames: trains as before
    assert 'NM_CROP' not in r['env'] and r['data'] is None and len(r['notes']) == 1
    r = fast_patch.recipe('ppisp+crop1024_0.5', 28000, full='/w/data_full')               # not wired into PPISP: says so
    assert 'NM_CROP' not in r['env'] and r['data'] is None
    r = fast_patch.recipe('fbg+res0.5_0.6+crop1024_0.5', 28000, full='/w/data_full')      # one size schedule only
    assert 'NM_CROP' in r['env'] and 'NM_RES' not in r['env']
    assert fast_patch.recipe('fbg+dense', 28000, full='/w/data_full')['data'] is None    # other variants keep the 1,440 px frames


def test_crop_plan():
    assert fast_patch.crop_plan(28000, '') is None
    assert fast_patch.crop_plan(28000, '1024:0.5:1440') == (1024, 14000, 1440)
    assert fast_patch.base_scale((2160, 3840), 1440) == 0.375 and fast_patch.base_scale((808, 1440), 1440) == 1.0


def test_crop_step_moves_camera_depths_and_colour_grid_with_the_window():
    torch = pytest.importorskip('torch')
    H, W = 2160, 3840; px = torch.rand(1, H, W, 3); K = torch.tensor([[[2900.0, 0, 1920.0], [0, 2900.0, 1080.0], [0, 0, 1]]])
    g = torch.stack(torch.meshgrid(torch.arange(50.0, W, 300.0), torch.arange(50.0, H, 300.0), indexing='xy'), -1).reshape(-1, 2)
    pts = g[None]; dep = torch.arange(1.0, len(g) + 1.0)[None]                           # SfM samples every 300 px: any window holds some
    plan = (1024, 100, 1440)
    a, Ka, qa, off = fast_patch.crop_step(px, K, 99, plan, (pts, dep))                    # before the start: whole frame at 1440 px
    assert a.shape == (1, 810, 1440, 3) and off is None and torch.allclose(Ka[0, 0, 0], K[0, 0, 0] * 0.375) and torch.equal(qa[1], dep)
    b, Kb, qb, off = fast_patch.crop_step(px, K, 100, plan, (pts, dep), rng=np.random.RandomState(0))
    y, x, h, w = off; assert b.shape == (1, 1024, 1024, 3) and (h, w) == (H, W)
    assert torch.equal(b, px[:, y:y + 1024, x:x + 1024]) and Kb[0, 0, 2] == 1920 - x and Kb[0, 1, 2] == 1080 - y and K[0, 0, 2] == 1920   # input unchanged
    assert qb[0].shape[1] == qb[1].shape[1] and qb[1].shape[1] >= 1                     # depth samples: only the ones inside, moved
    assert (qb[0] >= 0).all() and (qb[0] <= 1023).all()
    back = qb[0][0] + torch.tensor([float(x), float(y)]); idx = (qb[1][0] - 1).long()       # each kept sample: its own depth, moved
    assert torch.allclose(back, g[idx]) and len(idx) == int(((g[:, 0] >= x) & (g[:, 0] <= x + 1023) & (g[:, 1] >= y) & (g[:, 1] <= y + 1023)).sum())
    none = (torch.tensor([[[5.0, 5.0]]]), torch.tensor([[1.0]]))                          # a frame whose windows hold no sample:
    c, Kc, qc, off = fast_patch.crop_step(px, K, 100, (64, 100, 1440), none, rng=np.random.RandomState(1))
    assert off is None or qc[1].shape[1] == 1                                            # whole at 1440 px (or a lucky window)
    small = torch.rand(1, 808, 1440, 3); d, Kd, _, off = fast_patch.crop_step(small, K, 100, (2048, 100, 1440))
    assert off is None and d is small                                                    # frames smaller than the window: whole


# ---- one colour correction baked into the splats (15 Dec, final/colour_bake.py)
def test_colour_fit_recovers_a_known_map():
    import colour_bake
    rng = np.random.RandomState(1); A = np.array([[1.1, 0.05, 0], [0.02, 0.95, 0.03], [0, -0.04, 1.2]]); b = np.array([0.02, -0.01, 0.05])
    X = rng.rand(5000, 3); A2, b2 = colour_bake.fit([(X[:2500], X[:2500] @ A.T + b), (X[2500:], X[2500:] @ A.T + b)])
    assert np.allclose(A2, A, atol=1e-9) and np.allclose(b2, b, atol=1e-9)


def test_colour_bake_is_exact_for_opaque_pixels_and_mixes_the_view_part():
    torch = pytest.importorskip('torch'); import colour_bake
    g = torch.Generator().manual_seed(0); sh0 = torch.randn(4, 1, 3, generator=g, dtype=torch.float64); shN = torch.randn(4, 15, 3, generator=g, dtype=torch.float64)
    A = np.array([[1.1, 0.05, 0], [0.02, 0.95, 0.03], [0, -0.04, 1.2]]); b = np.array([0.02, -0.01, 0.05]); At = torch.tensor(A); bt = torch.tensor(b)
    s0, sN = colour_bake.apply(sh0, shN, A, b)
    c, c2 = 0.5 + colour_bake.C0 * sh0, 0.5 + colour_bake.C0 * s0
    assert torch.allclose(c2, c @ At.T + bt) and torch.allclose(sN, shN @ At.T)
    w = torch.tensor([0.5, 0.3, 0.15, 0.05], dtype=torch.float64)[:, None]          # weights of one opaque pixel (sum 1)
    assert torch.allclose((w * c2[:, 0]).sum(0), (w * c[:, 0]).sum(0) @ At.T + bt)


def test_view_colour_rms_is_the_spread_over_directions():
    torch = pytest.importorskip('torch'); import colour_bake
    op = torch.tensor([5.0, 5.0, -5.0])                                               # the third splat is see-through: not counted
    assert colour_bake.view_colour_rms(torch.zeros(3, 15, 3), op) == 0.0
    shN = torch.zeros(3, 15, 3); shN[:2, 0, 0] = 1.0; shN[2] = 9.0
    assert abs(colour_bake.view_colour_rms(shN, op) - float(np.sqrt(1 / (4 * np.pi))) / 3) < 1e-4    # channel 0 only, mean of 3
    rng = np.random.RandomState(0)                                                    # check of the formula: sample directions
    d = rng.randn(200000, 3); d /= np.linalg.norm(d, axis=1, keepdims=True)
    y1 = 0.4886025119029199 * d[:, 1]                                                 # real SH, l = 1, m = -1 (gsplat's first shN term)
    assert abs(np.sqrt((y1 ** 2).mean()) - np.sqrt(1 / (4 * np.pi))) < 1e-3


def test_colour_bake_picks_only_opaque_unclipped_pixels():
    import colour_bake
    r = np.full((2, 2, 3), 0.5); al = np.array([[1.0, 0.5], [1.0, 1.0]]); ph = np.array([[[0.5] * 3, [0.5] * 3], [[0.99, 0.5, 0.5], [0.4] * 3]])
    x, y = colour_bake.pick_pixels(r, al, ph, 10, np.random.RandomState(0))
    assert len(x) == 2 and sorted(y[:, 0].tolist()) == [0.4, 0.5]


def test_warm_start_colour_fit_and_token(monkeypatch):
    """17 Dec: a stored model trained further at full size: the colour fit finds a known change, the token passes the model on."""
    import torch, warm_start
    torch.manual_seed(0); ren = torch.rand(4000, 3); M = torch.tensor([[1.1, 0.02, 0, 0.03], [0, 0.9, 0.01, -0.02], [0.01, 0, 1.05, 0.01]])
    fit = warm_start.colour_fit(ren, ren @ M[:, :3].T + M[:, 3], lam=1e-6); assert torch.allclose(fit, M, atol=1e-3)
    same = warm_start.colour_fit(torch.full((50, 3), 0.5), torch.full((50, 3), 0.5)); assert torch.allclose(same, torch.eye(4)[:3], atol=1e-4)   # a frame that says nothing: no change
    monkeypatch.setenv('WARM_PLY', '/m.ply'); r = fast_patch.recipe('fbg+full+warm', 45000, True, None, '/full')
    assert 'NM_WARM=/m.ply' in r['env'] and r['data'] == '/full' and 'NM_DENSE' not in r['env']
