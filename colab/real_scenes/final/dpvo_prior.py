"""Camera path from the DENSE video with DPVO (Deep Patch Visual Odometry, Teed, Lipson, Deng, NeurIPS 2023; MIT licence), for a place
whose repeats fool matching between frames that are far apart (16 Dec, the venue: an auditorium of identical seats).

Why dense: a repeating scene is ambiguous once the camera moves more than half the repeat distance between two matched frames. At
one frame every 1.4 s a walking step is about a seat's width; at 10 or more frames a second it is a few centimetres, so following
the video frame by frame cannot slip to the neighbouring seat. DPVO does exactly that and returns a pose for every frame it is fed.

The path is NOT the final camera solve: final/sfm_prior.py refines it against real feature matches.

Runs as a Kaggle script (v3/dpvo_gh.py) or on a rented machine. Settings in $DPVO (JSON): video (a link or a path), clip [start s,
seconds] or null for all of it, every [k, ...] (every k-th video frame; two values = two runs that must agree), size [w, h],
lens [f, cx, cy] of a 1440x810 frame, loop (DPV-SLAM's own proximity loop closure). Output in $DPVO_OUT: path_k<k>.npz
(frame = video frame number from the clip's start, C centres, R camera-to-world), dpvo_report.json, dpvo.png."""
import glob, json, os, subprocess, sys, time
import numpy as np
CFG = json.loads(os.environ['DPVO']); OUT = os.environ.get('DPVO_OUT', '/kaggle/working'); W = os.environ.get('DPVO_WORK', '/kaggle/temp/dpvo'); T0 = time.time()
def say(*a): print(f'[{(time.time() - T0) / 60:5.1f} min]', *a, flush=True)
def sh(c, **k): return subprocess.run(c, shell=True, executable='/bin/bash', **k)

os.makedirs(W, exist_ok=True); os.makedirs(OUT, exist_ok=True); D = f'{W}/DPVO'
import torch
if not os.path.exists(f'{D}/dpvo.pth'):
    tv = torch.__version__.split('+'); whl = f"https://data.pyg.org/whl/torch-{tv[0].rsplit('.', 1)[0]}.0+{tv[1] if len(tv) > 1 else 'cpu'}.html"      # their wheels are named by the .0 release
    r = sh(f'cd {W} && rm -rf DPVO && git clone -q --recursive https://github.com/princeton-vl/DPVO && cd DPVO && '
           'wget -q https://gitlab.com/libeigen/eigen/-/archive/3.4.0/eigen-3.4.0.zip; python3 -c "import zipfile; zipfile.ZipFile(\'eigen-3.4.0.zip\').extractall(\'thirdparty\')"; ls thirdparty/eigen-3.4.0/Eigen > /dev/null && echo Eigen unpacked; '   # (16 Dec 22:00: a rented CUDA image has no unzip, and the && chain then skipped the packages below)
           f'pip -q install numba einops pypose kornia plyfile yacs 2>&1 | tail -1; (pip -q install torch-scatter -f {whl} 2>&1 | tail -2); python -c "import torch_scatter; print(\'torch_scatter\', torch_scatter.__version__)"; '
           "grep -rlE '\\.type\\(\\), *\"' dpvo | xargs -r sed -i -E 's/\\.type\\(\\), *\"/.scalar_type(), \"/g'; echo patched files: $(grep -rlE 'scalar_type\\(\\), *\"' dpvo | wc -l), old calls left: $(grep -rhE '\\.type\\(\\), *\"' dpvo | wc -l); "   # newer PyTorch: a tensor's .type() no longer converts to the scalar type the dispatch macros take (altcorr, lietorch)
           'pip install -v --no-build-isolation --no-deps . > build.log 2>&1; echo "build exit $?"; grep -n -i -E "error|fatal|unsupported|not found|No such" build.log | grep -v -i "werror|error_|errors=|-Wno" | cut -c1-330 | head -40; nvcc --version | tail -1; gcc --version | head -1; '
           'wget -q -O models.zip "https://www.dropbox.com/scl/fo/2g6e134ruh1acmaye5bmy/AK0DY9WLZ25elq-7N7sJcB0/models.zip?rlkey=4j336vcc4h324j4p4ji3ppl0t" && python3 -c "import zipfile; zipfile.ZipFile(\'models.zip\').extractall(\'.\')"; ls -la dpvo.pth')
    say('DPVO set up, torch', torch.__version__, '| GPU', torch.cuda.get_device_name(0))
assert os.path.exists(f'{D}/dpvo.pth'), 'DPVO did not install (see the build lines above)'

# frames: every k-th video frame, small, for each k asked
sw, sh_ = CFG.get('size', [672, 384]); f, cx, cy = CFG['lens']; fx, fy, cx, cy = f * sw / 1440, f * sh_ / 810, cx * sw / 1440, cy * sh_ / 810
open(f'{W}/calib.txt', 'w').write(f'{fx} {fy} {cx} {cy}'); clip = CFG.get('clip'); ks = [int(k) for k in CFG.get('every', [4])]; k0 = int(np.gcd.reduce(ks))
fr = f'{W}/fr'; sh(f'rm -rf {fr}; mkdir -p {fr}'); t1 = time.time()
mx = int(CFG.get('max_frames') or 0)                         # only the first mx video frames (their numbers stay exact: no seeking)
sel = f"lt(n\\,{mx})*not(mod(n\\,{k0}))" if mx else f"not(mod(n\\,{k0}))"
def grab(hw):
    sh(f'rm -rf {fr}; mkdir -p {fr}')
    c = (f"ffmpeg -v error -y {hw}{'-ss %s -t %s ' % (clip[0], clip[1]) if clip else ''}-i '{CFG['video']}' -map 0:v:0 "
         f"-vf \"select='{sel}',scale={sw}:{sh_},format=yuv420p\" -vsync 0 {'-frames:v %d ' % -(-mx // k0) if mx else ''}-q:v 3 {fr}/%06d.jpg")
    r_ = sh(c, capture_output=True, text=True); return r_, len(glob.glob(f'{fr}/*.jpg'))
r, n = grab('-hwaccel cuda ') if CFG.get('hwaccel', True) else (None, 0); how = "the card's decoder"
if n <= 50: r, n = grab(''); how = 'software decoder'
assert n > 50, 'no frames from the video: ' + (r.stderr or '')[-300:].replace(CFG['video'], '<link>')
say(f'frames: {n} (every {k0}th video frame, {sw}x{sh_}, {how}) in {(time.time() - t1) / 60:.1f} min')

sys.path.insert(0, D); os.chdir(D)
import cv2
from dpvo.config import cfg
from dpvo.dpvo import DPVO


@torch.no_grad()
def track(stride):
    """DPVO over every stride-th saved frame. The frames are read here, in this process: DPVO's own demo reads them in a second
    process, which Python 3.13 starts by running this whole script again (16 Dec, Kaggle: it crashed there and the job hung)."""
    cfg.merge_from_file('config/default.yaml')
    if CFG.get('loop'): cfg.merge_from_list(['LOOP_CLOSURE', True])
    if CFG.get('buffer'): cfg.merge_from_list(['BUFFER_SIZE', int(CFG['buffer'])])      # keyframes kept: a long video needs more than the 4,096 it starts with
    files = sorted(glob.glob(f'{fr}/*.jpg'))[::stride]; intr = torch.tensor([fx, fy, cx, cy], dtype=torch.float64).cuda(); slam = None
    for t, f_ in enumerate(files):
        im = cv2.imread(f_); h, w, _ = im.shape; im = im[:h - h % 16, :w - w % 16]
        image = torch.from_numpy(im).permute(2, 0, 1).cuda()
        if slam is None: slam = DPVO(cfg, 'dpvo.pth', ht=image.shape[1], wd=image.shape[2], viz=False)
        slam(t, image, intr)
        if t and t % 2000 == 0: say(f'  tracked {t} of {len(files)} frames')
    poses, ts = slam.terminate(); return np.asarray(poses, float), np.asarray(ts, float)


def rot(q):                                                    # x y z w -> matrix
    x, y, z, w = q; return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def umeyama(X, Y):
    mx, my = X.mean(0), Y.mean(0); U, Dg, Vt = np.linalg.svd((Y - my).T @ (X - mx) / len(X)); S = np.eye(3); S[2, 2] = np.sign(np.linalg.det(U) * np.linalg.det(Vt)) or 1.0
    R = U @ S @ Vt; s = float(np.sqrt(((Y - my) ** 2).sum() / ((X - mx) ** 2).sum())); return s, R, my - s * R @ mx          # scale from the spreads (not pulled down by noise)


rep = dict(frames_fed=n, every=ks, size=[sw, sh_], clip=clip, loop=bool(CFG.get('loop')), runs=[]); paths = {}
for k in ks:
    t1 = time.time(); P, ts = track(k // k0); C = P[:, :3]; Rm = np.array([rot(q) for q in P[:, 3:7]]); frame = ts * (k // k0) * k0
    d = np.linalg.norm(np.diff(C, axis=0), axis=1); med = float(np.median(d)); Fw = Rm[:, :, 2]; turn = np.degrees(np.arccos(np.clip((Fw[1:] * Fw[:-1]).sum(1), -1, 1)))
    one = dict(every=k, poses=len(C), minutes=round((time.time() - t1) / 60, 1), fps=round(len(C) / max(time.time() - t1, 1), 1), path_length=round(float(d.sum()), 3), span=[round(float(x), 3) for x in C.max(0) - C.min(0)],
               step_median=round(med, 5), step_p99=round(float(np.percentile(d, 99)), 5), step_max=round(float(d.max()), 5), still=int((d < 0.02 * med).sum()), jumps_over_8_medians=int((d > 8 * med).sum()),
               turn_median_deg=round(float(np.median(turn)), 2), turn_p99_deg=round(float(np.percentile(turn, 99)), 2))
    rep['runs'].append(one); paths[k] = (frame, C, Rm); np.savez_compressed(f'{OUT}/path_k{k}.npz', frame=frame, C=C, R=Rm); say('RUN', json.dumps(one))
if len(ks) >= 2:                                               # two runs at different frame spacings must give the same path (one laid onto the other)
    (fa, Ca, _), (fb, Cb, _) = paths[ks[0]], paths[ks[1]]; common = np.intersect1d(fa, fb); ia = np.searchsorted(fa, common); ib = np.searchsorted(fb, common)
    s, R, t = umeyama(Cb[ib], Ca[ia]); e = np.linalg.norm(s * Cb[ib] @ R.T + t - Ca[ia], axis=1); stepc = float(np.median(np.linalg.norm(np.diff(Ca[ia], axis=0), axis=1))) or 1e-9
    rep['agree'] = dict(common_frames=int(len(common)), scale=round(s, 4), off_in_steps=dict(median=round(float(np.median(e) / stepc), 3), p90=round(float(np.percentile(e, 90) / stepc), 3), max=round(float(e.max() / stepc), 3)),
                        off_share_of_span=round(float(np.median(e) / np.linalg.norm(Ca.max(0) - Ca.min(0))), 4))
    say('AGREE', json.dumps(rep['agree']))
rep['minutes'] = round((time.time() - T0) / 60, 1); json.dump(rep, open(f'{OUT}/dpvo_report.json', 'w'), indent=1); say('DPVO', json.dumps(rep))
try:
    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 3, figsize=(21, 7)); _, C, _ = paths[ks[0]]; Pc = C - C.mean(0); _, _, Vt = np.linalg.svd(Pc, full_matrices=False); H = Pc @ Vt.T
    sc = ax[0].scatter(H[:, 0], H[:, 1], c=np.arange(len(H)), s=4, cmap='turbo'); ax[0].plot(H[:, 0], H[:, 1], lw=0.3, c='k', alpha=0.5); ax[0].set_aspect('equal'); ax[0].set_title('DPVO path from above, colour = time'); plt.colorbar(sc, ax=ax[0])
    ax[1].plot(np.linalg.norm(np.diff(C, axis=0), axis=1), lw=0.5); ax[1].set_yscale('log'); ax[1].set_title('step to the next frame'); ax[2].plot(H[:, 2], lw=0.5); ax[2].set_title('height')
    fig.tight_layout(); fig.savefig(f'{OUT}/dpvo.png', dpi=60)
except Exception as e: say('no plot:', str(e)[:120])
