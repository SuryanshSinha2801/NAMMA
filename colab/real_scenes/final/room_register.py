"""Run INSIDE the Python 3.10 SfM venv (hloc + pycolmap 4.x). "Add a room" (13 Dec, docs/ROOMS_PLAN.md): places a NEW room's
video inside an EXISTING building's camera model without moving a single old camera, and makes the new room's 3D points.

Not our method: COLMAP's own way to extend a model (FAQ "Register/localize new images": run the mapper with --input_path,
not image_registrator, when the new images need new 3D points; issue #810), with pycolmap 4's fix_existing_frames (PR #3781:
old poses constant in every bundle adjustment, a Sim3 fit back onto the old camera centres at the end). hloc's ALIKED +
LightGlue + NetVLAD, the same models the building's first solve used. Reviewed by two independent judges (13 Dec):
  - the base solve's own database.db is extended (same image ids and keypoints as the model; every old frame keeps its
    verified pairs, else COLMAP throws on old frames with no matches), never rebuilt; old keypoints are never re-extracted
  - new frames are imported onto the OLD camera (ImageReaderOptions.existing_camera_id), intrinsics not refined
  - multiple_models=False (unplaced new frames must not form a second model in another frame)
  - checks that catch a wrong join, since old cameras cannot move: doorway link, jumps, share placed, reprojection

Usage: python room_register.py <old sparse/0> <old images dir> <new frames dir> <old sfm_work> <out dir>
Out:   <out>/patch_cams.json, <out>/seeds.npz (points ONLY new frames see: the new room), <out>/register_report.json (with
       old_shared: old frames sharing points with new ones = the doorway), <out>/merged/sparse/0 (old + new cameras),
       <out>/sfm_work (database.db + features of all frames, so the next room finds this one)."""
import json, os, shutil, sys, time
from pathlib import Path
import numpy as np, pycolmap
from hloc import extract_features, match_features, pairs_from_retrieval
from hloc.triangulation import import_features, import_matches, estimation_and_geometric_verification

OLD, OLD_IM, NEW_IM, WORK0, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]), Path(sys.argv[5])
OUT.mkdir(parents=True, exist_ok=True); T0 = time.time()
RET_DOOR, RET_MID, SEQ, RET_NEW = 20, 5, 10, 10
MIN_SHARE, MIN_DOOR_FRAMES, MIN_DOOR_PTS, MAX_REPROJ = float(os.environ.get('ROOM_MIN_SHARE', 0.7)), 10, 50, 1.5
say = lambda *a: print(f'[room {time.time() - T0:5.0f}s]', *a, flush=True)
def stop(msg): json.dump(dict(ok=False, error=msg), open(OUT / 'register_report.json', 'w'), indent=1); raise SystemExit('ROOM NOT ADDED: ' + msg)

ref = pycolmap.Reconstruction(str(OLD)); cams = list(ref.cameras.values())
assert len(cams) == 1, f'the building model has {len(cams)} cameras; this tool expects the one shared camera our solve makes'
cam = cams[0]; cid = cam.camera_id; old_names = sorted(im.name for im in ref.images.values())
new_names = sorted(p.name for p in NEW_IM.glob('*.jpg')); assert new_names, f'no .jpg frames in {NEW_IM}'
assert not set(new_names) & set(old_names), 'new frame names must differ from the building\'s (patch_job prefixes them per room)'
import cv2
w0, h0 = cv2.imread(str(NEW_IM / new_names[0])).shape[1::-1]
assert (w0, h0) == (cam.width, cam.height), (f'new frames are {w0}x{h0}, the building camera {cam.width}x{cam.height}: same phone, held the same '
                                             'way, same video size')
say(f'{len(new_names)} new frames; building: {len(old_names)} frames, {len(ref.points3D)} points, camera {cam.model.name} {cam.width}x{cam.height}')

# one folder holding old and new frames (COLMAP and hloc read frames by name)
ALL = OUT / 'all'; ALL.mkdir(exist_ok=True)
for d in (OLD_IM, NEW_IM):
    for f in d.glob('*.jpg'):
        if not (ALL / f.name).exists(): os.symlink(os.path.abspath(f), ALL / f.name)

# 1 the base solve's database, extended (never rebuilt)
db0 = WORK0 / 'sfm' / 'database.db'
if not db0.exists(): stop(f'no database.db in the base run\'s sfm_work ({db0}): a room can only be added to a building solved by this pipeline')
SW = OUT / 'sfm_work'; (SW / 'sfm').mkdir(parents=True, exist_ok=True); DB = SW / 'sfm' / 'database.db'; shutil.copy(db0, DB)
fc, mc = extract_features.confs['aliked-n16'], match_features.confs['aliked+lightglue']
feats = SW / f"{fc['output']}.h5"; f0 = WORK0 / f"{fc['output']}.h5"
if not f0.exists(): stop('the base run kept no ALIKED features (sfm_work): old keypoints must never be re-extracted')
shutil.copy(f0, feats)
with pycolmap.Database.open(str(DB)) as db:
    ids = {im.name: im.image_id for im in db.read_all_images()}
    bad = []
    for iid, im in ref.images.items():                                            # the model's points2D index the db keypoints
        if ids.get(im.name) != iid: bad.append(f'{im.name}: id {ids.get(im.name)} in db, {iid} in model'); continue
        kp = db.read_keypoints(iid)
        if len(kp) != len(im.points2D): bad.append(f'{im.name}: {len(kp)} keypoints in db, {len(im.points2D)} in model')
    if bad: stop('the base database does not match its model: ' + '; '.join(bad[:3]))
    for im in list(ref.images.values())[:: max(1, len(ref.images) // 4)]:      # same pixels, not only the same count
        kp = db.read_keypoints(im.image_id)[:, :2]; xy = np.array([p.xy for p in im.points2D])
        if len(xy) and np.abs(kp - xy).max() > 1e-3: stop(f'keypoints of {im.name} differ between database and model')
say('base database matches its model (ids, keypoint counts and positions)')

# 2 new frames onto the OLD camera
ro = pycolmap.ImageReaderOptions()
try: ro.existing_camera_id = cid
except Exception as e: stop(f'this pycolmap has no ImageReaderOptions.existing_camera_id ({e})')
pycolmap.import_images(str(DB), str(ALL), pycolmap.CameraMode.SINGLE, image_names=new_names, options=ro)
with pycolmap.Database.open(str(DB)) as db:
    ids = {im.name: im.image_id for im in db.read_all_images()}
    newcam = {im.camera_id for im in db.read_all_images() if im.name in set(new_names)}
    if newcam != {cid}: stop(f'new frames got camera(s) {newcam}, not the building camera {cid}')
    say(f'imported {len(new_names)} new frames on camera {cid}; database: {db.num_images()} images')

# 3 features (old ones kept), look-alikes, pairs, matches
extract_features.main(fc, ALL, feature_path=feats, image_list=new_names)
gname = None
for g in ('netvlad', 'megaloc'):
    if g not in extract_features.confs: continue
    try:
        gc = extract_features.confs[g]; gf = SW / f"{gc['output']}.h5"; og = WORK0 / f"{gc['output']}.h5"
        if g == 'netvlad':                                                         # the private copy attached to the job (sfm_hloc.py)
            import glob as _g, torch
            dst = Path(torch.hub.get_dir(), 'netvlad', 'VGG16-NetVLAD-Pitts30K.mat')
            if not dst.exists():
                hit = [f for f in _g.glob(os.environ.get('NAMMA_INPUT', '/kaggle/input') + '/**/*Pitts30K*.mat', recursive=True) if os.path.getsize(f) > 1e8]
                if hit: dst.parent.mkdir(parents=True, exist_ok=True); shutil.copy(hit[0], dst)
        if og.exists(): shutil.copy(og, gf)
        extract_features.main(gc, ALL, feature_path=gf, image_list=(new_names if og.exists() else old_names + new_names))
        n = len(new_names); edge = max(1, int(0.15 * n)); door = new_names[:edge] + new_names[-edge:]; mid = new_names[edge:-edge]
        pairs_from_retrieval.main(gf, OUT / 'p_door.txt', num_matched=RET_DOOR, query_list=door, db_list=old_names)
        if mid: pairs_from_retrieval.main(gf, OUT / 'p_mid.txt', num_matched=RET_MID, query_list=mid, db_list=old_names)
        pairs_from_retrieval.main(gf, OUT / 'p_new.txt', num_matched=RET_NEW + 2 * SEQ, query_list=new_names, db_list=new_names)
        gname = g; break
    except Exception as e: say(f'look-alike frames by {g} failed: {type(e).__name__} {str(e)[:160]}')
if not gname: stop('no retrieval model worked: cannot find which building frames the new video shows')
rd = lambda f: [tuple(l.split()) for l in open(f) if len(l.split()) == 2] if f.exists() else []
pos = {n: i for i, n in enumerate(new_names)}
new_old = rd(OUT / 'p_door.txt') + rd(OUT / 'p_mid.txt')
seq = [(new_names[i], new_names[j]) for i in range(len(new_names)) for j in range(i + 1, min(len(new_names), i + SEQ + 1))]
loop = [(a, b) for a, b in rd(OUT / 'p_new.txt') if a != b and abs(pos[a] - pos[b]) > SEQ]
seen, pairs = set(), []
for a, b in new_old + seq + loop:
    k = tuple(sorted((a, b)))
    if k not in seen: seen.add(k); pairs.append(k)
(OUT / 'pairs_new.txt').write_text('\n'.join(f'{a} {b}' for a, b in pairs))
say(f'pairs: {len(new_old)} new-old by {gname} ({RET_DOOR} per doorway frame, {RET_MID} mid-room), {len(seq)} in walk order, {len(loop)} loops in the room')
matches = OUT / 'matches_new.h5'
match_features.main(mc, OUT / 'pairs_new.txt', features=feats, matches=matches)
with pycolmap.Database.open(str(DB)) as db:
    import_features({n: ids[n] for n in new_names}, db, feats)
    import_matches(ids, db, OUT / 'pairs_new.txt', matches)
estimation_and_geometric_verification(DB, OUT / 'pairs_new.txt')
say('new keypoints and matches in the database, geometrically verified')

# 4 the mapper, continuing the building model with every old camera fixed
opt = pycolmap.IncrementalPipelineOptions()
opt.fix_existing_frames = True; opt.multiple_models = False
opt.ba_refine_focal_length = False; opt.ba_refine_principal_point = False; opt.ba_refine_extra_params = False
try: opt.image_names = new_names                                                  # COLMAP adds the model's own frames itself
except Exception as e: say('image_names not set:', e)
MER = OUT / 'merged_raw'; t = time.time()
recs = pycolmap.incremental_mapping(str(DB), str(ALL), str(MER), options=opt, input_path=str(OLD))
if not recs: stop('the mapper returned no model')
rec = max(recs.values(), key=lambda r: len(r.images)); say(f'mapper: {len(rec.images)} frames, {len(rec.points3D)} points in {(time.time() - t) / 60:.1f} min')

# 5 checks (old cameras cannot move, so a wrong join shows elsewhere)
by_name = {im.name: im for im in rec.images.values()}
placed = [n for n in new_names if n in by_name]; share = len(placed) / len(new_names)
def centre(im): return np.asarray(im.projection_center())
moved = max((np.linalg.norm(centre(by_name[im.name]) - centre(im)) for im in ref.images.values() if im.name in by_name), default=np.inf)
lost = [im.name for im in ref.images.values() if im.name not in by_name]
ext = float(np.ptp(np.stack([centre(im) for im in ref.images.values()]), 0).max())
old_ids = {by_name[n].image_id for n in old_names if n in by_name}; new_ids = {by_name[n].image_id for n in placed}
door_pts, old_shared, seeds, cols = {}, {}, [], []
for pid, pt in rec.points3D.items():
    tr = {e.image_id for e in pt.track.elements}; o, nw = tr & old_ids, tr & new_ids
    if nw and o:
        for i in nw: door_pts[i] = door_pts.get(i, 0) + 1
        for i in o: nm = rec.images[i].name; old_shared[nm] = old_shared.get(nm, 0) + 1
    if len(nw) >= 2 and not o: seeds.append(pt.xyz); cols.append(pt.color)
door_frames = sum(1 for v in door_pts.values() if v >= MIN_DOOR_PTS)
C = np.stack([centre(by_name[n]) for n in placed]) if placed else np.zeros((0, 3))
steps = np.linalg.norm(np.diff(C, axis=0), axis=1) if len(C) > 2 else np.zeros(0)
jump = float(steps.max() / max(np.median(steps), 1e-9)) if len(steps) else 0.0
err = float(rec.compute_mean_reprojection_error())
rep = dict(ok=True, new_frames=len(new_names), localised=len(placed), share=round(share, 3), retrieval=gname,
           old_frames=len(old_names), old_lost=len(lost), old_moved_max=float(moved), old_moved_vs_extent=float(moved / max(ext, 1e-9)),
           doorway_frames=door_frames, doorway_points_median=int(np.median(list(door_pts.values()))) if door_pts else 0,
           jump_vs_median_step=round(jump, 2), reproj_px=round(err, 3), seeds=len(seeds), old_shared_frames=len(old_shared),
           points=len(rec.points3D), minutes=round((time.time() - T0) / 60, 1), failed=sorted(set(new_names) - set(placed)))
say('ROOM CHECK', json.dumps({k: v for k, v in rep.items() if k != 'failed'}))
why = []
if share < MIN_SHARE: why.append(f'only {len(placed)} of {len(new_names)} new frames placed (< {MIN_SHARE:.0%})')
if door_frames < MIN_DOOR_FRAMES: why.append(f'only {door_frames} new frames share >= {MIN_DOOR_PTS} points with the building (the doorway link)')
if lost: why.append(f'{len(lost)} building frames lost from the model')
if moved > 1e-3 * max(ext, 1e-9): why.append(f'old cameras moved {moved:.4f} (should be fixed)')
if err > MAX_REPROJ: why.append(f'reprojection error {err:.2f} px')
if jump > 6: why.append(f'a jump of {jump:.1f}x the usual step between neighbouring frames (likely a wrong join)')
if why:
    rep.update(ok=False, error='; '.join(why) + ': film from 5 s inside the previous room, slowly through the door')
    json.dump(rep, open(OUT / 'register_report.json', 'w'), indent=1); raise SystemExit('ROOM NOT ADDED: ' + rep['error'])

# 6 outputs: spot-fix format for patch_train.py, the merged model, the merged sfm_work for the next room
frames = {}
for n in placed:
    im = by_name[n]; cfw = im.cam_from_world() if callable(im.cam_from_world) else im.cam_from_world
    M = np.eye(4); M[:3] = np.asarray(cfw.matrix()); frames[n] = dict(cam_from_world=M.tolist(), inliers=int(door_pts.get(im.image_id, 0)))
json.dump(dict(camera=dict(model=cam.model.name, width=cam.width, height=cam.height, params=[float(x) for x in cam.params]), frames=frames),
          open(OUT / 'patch_cams.json', 'w'))
xyz = np.array(seeds, np.float32).reshape(-1, 3); rgb = np.array(cols, np.uint8).reshape(-1, 3)
if len(xyz) > 400_000: pick = np.random.default_rng(0).choice(len(xyz), 400_000, replace=False); xyz, rgb = xyz[pick], rgb[pick]
np.savez(OUT / 'seeds.npz', xyz=xyz, rgb=rgb)
(OUT / 'merged' / 'sparse' / '0').mkdir(parents=True, exist_ok=True); rec.write(str(OUT / 'merged' / 'sparse' / '0'))
rep['old_shared'] = old_shared; rep['seeds'] = int(len(xyz))
json.dump(rep, open(OUT / 'register_report.json', 'w'), indent=1)
say('REGISTER', json.dumps({k: v for k, v in rep.items() if k not in ('failed', 'old_shared')}))
