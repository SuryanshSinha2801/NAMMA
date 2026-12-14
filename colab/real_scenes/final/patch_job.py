"""The Kaggle side of "fix one spot" (12 Dec): run.py hands over here when PATCH=1, after starting the installs.

Inputs: an earlier run's Kaggle output attached as a kernel source (its frames images/, cameras sparse/0, camera-solve work
sfm_work/, model full/model.ply) and the re-filmed clip as the job's video (SOURCE). Steps:
  1 the clip's frames (frames.from_video_fast: sharpest frame per window, same size and edge repair as the old frames),
    named p_00000.jpg ... so they never collide with the old ones
  2 patch_register.py (SfM venv): the frames placed among the OLD cameras, new 3D points
  3 patch_train.py (gsplat): only the region the clip covers is retrained; everything else is the old model, untouched
  4 the output in the layout the GitHub runner builds a tour from (full/model.ply, full/level.json, sparse/, images/)

PATCH_SIM=hole (the test, nothing re-filmed): a hole is cut into the old model where the middle of the old walk looks, and
the "clip" is the stretch of the ORIGINAL video around it (frames at other moments than the old ones); the report then says
how much of the hole came back on frames the fix never trained on."""
import glob, json, os, shutil, subprocess, time


def run(g):
    say, sh, W, O, F, E, EX = g['say'], g['sh'], g['W'], g['O'], g['F'], g['E'], g['EX']
    T0 = time.time(); import frames
    hits = [h for h in glob.glob(os.environ.get('NAMMA_INPUT', '/kaggle/input') + '/**/sparse/0/images.bin', recursive=True)
            if os.path.exists(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(h))), 'full', 'model.ply'))]
    assert hits, 'PATCH: no earlier run with sparse/0 and full/model.ply is attached (source patch:<kernel>)'
    R0 = os.path.dirname(os.path.dirname(os.path.dirname(hits[0]))); say('patch base:', R0)
    work0 = os.path.join(R0, 'sfm_work') if os.path.isdir(os.path.join(R0, 'sfm_work')) else ''
    old = sorted(os.path.basename(f) for f in glob.glob(f'{R0}/images/*.jpg')); N = len(old)
    import cv2; h0, w0 = cv2.imread(f'{R0}/images/{old[0]}').shape[:2]; long_side = max(w0, h0)

    # 1 the clip's frames
    src = g['source'](); say('clip:', src); new = f'{W}/patch_new'; shutil.rmtree(new, ignore_errors=True)
    SIM = os.environ.get('PATCH_SIM', ''); hole = ''
    cap = cv2.VideoCapture(src); fps = cap.get(cv2.CAP_PROP_FPS) or 30; tot = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)); dur = tot / fps; cap.release()
    try:
        if frames.find_bands(src): say('smeared edges repaired like the old frames:', frames.BANDS['crop'])
    except Exception as e: say('edge check failed:', str(e)[:120])
    clip = src
    if SIM == 'hole':
        a, b = int(N * 0.47), int(N * 0.53); hole = f'{a},{b}'                  # the "bad spot": where the middle of the old walk looks
        pad = float(os.environ.get('PATCH_CLIP_PAD', 0.11))                     # the "re-filmed clip": that stretch of the original video
        t0, t1 = dur * (0.47 - pad), dur * (0.53 + pad)                         # (run 11: pad 0.01 = a short clip around the spot only)
        clip = f'{W}/clip.mp4'; sh(f'ffmpeg -v error -y -ss {t0:.2f} -to {t1:.2f} -i "{src}" -an -c:v libx264 -crf 12 -preset veryfast {clip}', check=True)
        say(f'hole test: hole where old frames {a}-{b} of {N} look; clip = the original video from {t0:.0f} s to {t1:.0f} s')
        dur = t1 - t0
    ROOM = os.environ.get('PATCH_KIND') == 'room'                               # add a room (13 Dec, docs/ROOMS_PLAN.md)
    rid = os.environ.get('ROOM_ID') or f'r{len({os.path.basename(x)[:3] for x in old if x[0] == "r" and x[3:4] == "_"}) + 2}'
    n = int(min(int(os.environ.get('ROOM_FRAMES', 400)), max(60, dur * 3.33))) if ROOM else int(min(90, max(30, dur * 2.5)))   # a room: run 4's density
    k = frames.from_video_fast(clip, f'{new}_raw', n, long_side, 0)
    os.makedirs(new, exist_ok=True)
    for i, f in enumerate(sorted(glob.glob(f'{new}_raw/*.jpg'))):
        im = cv2.imread(f)
        if im.shape[:2] != (h0, w0):
            if abs(im.shape[1] / im.shape[0] - w0 / h0) > 0.01: raise SystemExit(f'clip frames are {im.shape[1]}x{im.shape[0]}, the old ones {w0}x{h0}: film with the same phone, held the same way')
            im = cv2.resize(im, (w0, h0), interpolation=cv2.INTER_AREA)
        cv2.imwrite(f'{new}/{rid}_{i:05d}.jpg' if ROOM else f'{new}/p_{i:05d}.jpg', im, [cv2.IMWRITE_JPEG_QUALITY, 95])
    say(f'{k} clip frames -> {new} ({time.time() - T0:.0f} s)')

    # 2 place them among the old cameras
    if g.get('SFM_ENV') is not None: say('camera-solve environment: exit', g['SFM_ENV'].wait())
    else: sh(g['SFM_SETUP'])
    reg = f'{W}/patch_reg'; t = time.time()
    rc = sh(f'cd {W} && PYTHONUNBUFFERED=1 {E} {F}/{"room_register" if ROOM else "patch_register"}.py {R0}/sparse/0 {R0}/images {new} "{work0}" {reg} 2>&1 '
            f'| grep --line-buffered -v -E "it/s|s/it"')
    os.makedirs(f'{O}/patch', exist_ok=True)
    for x in ('register_report.json',):
        if os.path.exists(f'{reg}/{x}'): shutil.copy(f'{reg}/{x}', f'{O}/patch/{x}')
    assert os.path.exists(f'{reg}/patch_cams.json'), 'placing the clip failed (see the log above)'
    reg_min = (time.time() - t) / 60

    # 3 retrain only that region
    g['dep_proc'].wait(); sh(f'grep -v "^\\s*$" {W}/deps.log | tail -4'); t = time.time()
    tgz = glob.glob(os.environ.get('NAMMA_INPUT', '/kaggle/input') + '/**/gsplat_ext.tgz', recursive=True)                 # namma-prep's compiled gsplat, like run.py
    if tgz:
        sh(f'mkdir -p ~/.cache && tar xzf {tgz[0]} -C ~/.cache')
        sh('find $(python -c "import importlib.util, os; print(os.path.dirname(importlib.util.find_spec(\'gsplat\').origin))") -exec touch -d "2000-01-01" {} +')
    sh(f'python {F}/gsplat_warm.py', check=True)
    env = (f'PATCH_HOLE={hole} ' if hole else '') + ('PATCH_KIND=room PATCH_OLD=1 PATCH_LIGHT=0 ' if ROOM else '')
    if ROOM and os.environ.get('ROOM_DENSE', '1') == '1':                             # dense start for the new room (14 Dec: without it
        try:                                                                           # the family room scored 22.5 dB, the kitchen 27.5)
            import norm_fix; rd = f'{W}/room_data'; shutil.rmtree(rd, ignore_errors=True); os.makedirs(f'{rd}/images')
            shutil.copytree(f'{reg}/merged/sparse', f'{rd}/sparse')
            for f_ in glob.glob(f'{R0}/images/*.jpg') + glob.glob(f'{new}/*.jpg'): os.symlink(os.path.abspath(f_), f'{rd}/images/{os.path.basename(f_)}')
            Tn0 = norm_fix.norm_of(R0)
            if Tn0 is None:
                __import__('sys').path.insert(0, EX); from datasets.colmap import Parser as _P0; Tn0 = _P0(R0, factor=1, normalize=True, test_every=8).transform
            norm_fix.save(rd, Tn0); t_d = time.time()
            sh(f"cd {EX} && DENSE_ONLY_PREFIX={rid}_ PYTHONPATH={EX}:{F}:$PYTHONPATH python {F}/dense_init.py {rd} {W}/room_dense {int(os.environ.get('DENSE_EVERY', 2))} 2>&1 | grep -v 'it/s' | tail -6")
            if os.path.exists(f'{W}/room_dense/dense.npz'):
                env += f'PATCH_DENSE={W}/room_dense/dense.npz '; shutil.copy(f'{W}/room_dense/dense_report.json', f'{O}/patch/room_dense_report.json')
                say(f'dense start for the new room in {(time.time() - t_d) / 60:.1f} min')
            else: say('dense start for the new room made no points: sparse start')
        except Exception as e: say('dense start for the new room failed, sparse start:', str(e)[:200])
    rc = sh(f'cd {EX} && {env}PYTHONUNBUFFERED=1 PYTHONPATH={EX}:{F}:$PYTHONPATH python {F}/patch_train.py {R0} {R0}/full/model.ply {reg} {new} {O}/patch')
    assert rc == 0 and os.path.exists(f'{O}/patch/model.ply'), 'the local retraining failed (see the log above)'
    train_min = (time.time() - t) / 60

    # 4 the tour layout: the patched model as full/, the old cameras and frames (the plan, places and floor plan stay the old ones)
    os.makedirs(f'{O}/full', exist_ok=True); shutil.move(f'{O}/patch/model.ply', f'{O}/full/model.ply')
    for x in ('level.json', 'nav.json'):
        if os.path.exists(f'{R0}/full/{x}'): shutil.copy(f'{R0}/full/{x}', f'{O}/full/{x}')
    if os.path.exists(f'{R0}/full/metrics.json'): shutil.copy(f'{R0}/full/metrics.json', f'{O}/patch/base_metrics.json')
    rp = json.load(open(f'{O}/patch/patch_report.json'))                              # the runner's check + the tour's build log
    json.dump(dict(patch=True, splats=rp['splats_after'], heldout_psnr=rp['heldout']['after'], heldout_psnr_exposure_fair=rp['heldout']['after_fair']),
              open(f'{O}/full/metrics.json', 'w'), indent=1)
    if os.path.exists(f'{O}/patch/damaged.ply'): os.makedirs(f'{O}/damaged', exist_ok=True); shutil.move(f'{O}/patch/damaged.ply', f'{O}/damaged/model.ply')
    if ROOM:                                                                           # the building now: old + new cameras and frames,
        shutil.copytree(f'{reg}/merged/sparse', f'{O}/sparse', dirs_exist_ok=True)       # the extended camera-solve work (the next room is
        shutil.copytree(f'{R0}/images', f'{O}/images', dirs_exist_ok=True)               # placed against all of it), room 1's world
        for f in glob.glob(f'{new}/*.jpg'): shutil.copy(f, f'{O}/images/')
        shutil.copytree(f'{reg}/sfm_work', f'{O}/sfm_work', dirs_exist_ok=True)
        import norm_fix, numpy as _np
        Tn = norm_fix.norm_of(R0)
        if Tn is None:                                                                 # a base from before 13 Dec: its world from its own cameras
            sys_path = __import__('sys').path; sys_path.insert(0, EX); from datasets.colmap import Parser as _P
            Tn = _P(R0, factor=1, normalize=True, test_every=8).transform
        norm_fix.save(O, Tn)
        rooms = json.load(open(f'{R0}/rooms.json')) if os.path.exists(f'{R0}/rooms.json') else [dict(id='r1', frames=len(old))]
        rooms.append(dict(id=rid, frames=len(glob.glob(f'{new}/*.jpg')), placed=json.load(open(f'{reg}/register_report.json'))['localised']))
        json.dump(rooms, open(f'{O}/rooms.json', 'w'), indent=1)
        try:                                                                           # walls and floor of the whole building for walking
            sh(f'cd {EX} && MESH_CAMS=250 PYTHONPATH={EX}:{F}:$PYTHONPATH timeout -k 30 1800 python {F}/mesh_tsdf.py {EX} {O} {O}/full/model.ply {O}/mesh {O}/full/level.json 3dgs 384', check=True)
        except Exception as e: say('mesh of the building failed, the tour walks on the old room mesh:', str(e)[:160])
    else:
        shutil.copytree(f'{R0}/sparse', f'{O}/sparse', dirs_exist_ok=True); shutil.copytree(f'{R0}/images', f'{O}/images', dirs_exist_ok=True)
    if work0 and not ROOM: shutil.copytree(work0, f'{O}/sfm_work', dirs_exist_ok=True)   # a later fix of this fixed tour places its clip faster
    for x in glob.glob(f'{R0}/objects.json') + glob.glob(f'{R0}/regions.*'): shutil.copy(x, O)
    rep = json.load(open(f'{O}/patch/patch_report.json')); rr = json.load(open(f'{O}/patch/register_report.json'))
    summ = dict(kind='room' if ROOM else 'patch', room=rid if ROOM else None, base=os.path.basename(R0), sim=SIM or None, clip_frames=k, placed=rr['localised'], seeds=rr['seeds'],
                minutes=dict(frames=round((time.time() - T0) / 60 - reg_min - train_min, 1), place=round(reg_min, 1), retrain=round(train_min, 1),
                             total=round((time.time() - T0) / 60, 1)),
                heldout=rep['heldout'], old_views_of_spot=rep['old_views_of_spot'], light_match=rep.get('light_match'), region_share=rep['region_share'], far_views_unchanged_psnr=rep['far_views_unchanged_psnr'], far_views_with_hole_psnr=rep.get('far_views_with_hole_psnr'), train_views_old=rep.get('train_views_old'))
    json.dump(summ, open(f'{O}/patch/patch_summary.json', 'w'), indent=1); json.dump(dict(source=os.environ.get('SOURCE'), patch=summ), open(f'{O}/v3_summary.json', 'w'), indent=1)
    for x in ('patch/patch_summary.json', 'patch/patch_report.json', 'patch/register_report.json', 'patch/compare.jpg'):
        if os.path.exists(f'{O}/{x}'): g['push'](f'{O}/{x}', x)
    say('PATCH DONE', json.dumps(summ))
