"""EA SEED's PERF-GS trainer (BSD-3-Clause, https://github.com/electronicarts/perf-gs, v1.0.0 of 25 Nov 2026) on a Kaggle T4,
as a test beside our gsplat recipe (owner, 12 Dec: "EA PERF-GS needs testing"). v3/run.py calls run() when PERFGS is set,
on a REUSE run, so the frames, cameras and held-out views are exactly those of the gsplat model it is compared with.

PERF-GS is Python + Slang on Vulkan (slangpy), nothing to compile. Its README tests RTX 40xx, RX 7900 and M2 only; Turing (T4)
and containers are not mentioned. So the first thing written is whether this container has an NVIDIA Vulkan device at all.
It reads only PINHOLE / SIMPLE_PINHOLE cameras (others are skipped without a word: data/colmap.py), so the frames are
undistorted first (pycolmap). It holds out every 8th camera, as gsplat's simple_trainer does (test_every 8).
Writes O/perfgs/report.json and pushes it with the logs."""
import glob, json, os, shutil, subprocess, sys, time

REPO = 'https://github.com/electronicarts/perf-gs'
ICD = '{"file_format_version": "1.0.0", "ICD": {"library_path": "libGLX_nvidia.so.0", "api_version": "1.3.0"}}'


def sh(c, t=None):
    r = subprocess.run(c, shell=True, capture_output=True, text=True, timeout=t)
    return r.returncode, (r.stdout or '') + (r.stderr or '')


def vulkan(say):
    """Vulkan loader + the NVIDIA ICD. Returns (ok, notes)."""
    notes = {}
    sh('apt-get install -y -qq libvulkan1 vulkan-tools > /dev/null 2>&1 || (apt-get update -qq > /dev/null 2>&1 && '
       'apt-get install -y -qq libvulkan1 vulkan-tools > /dev/null 2>&1)', 600)
    notes['icd_files'] = sorted(glob.glob('/usr/share/vulkan/icd.d/*') + glob.glob('/etc/vulkan/icd.d/*'))
    _, libs = sh("ldconfig -p | grep -E 'libGLX_nvidia|libnvidia-vulkan|libnvidia-glcore|libnvidia-gpucomp' | awk '{print $NF}'")
    notes['nvidia_libs'] = sorted(set(libs.split()))
    notes['driver_caps'] = os.environ.get('NVIDIA_DRIVER_CAPABILITIES')
    if not any('nvidia' in f for f in notes['icd_files']) and any('libGLX_nvidia' in x for x in notes['nvidia_libs']):
        os.makedirs('/usr/share/vulkan/icd.d', exist_ok=True)
        open('/usr/share/vulkan/icd.d/nvidia_icd.json', 'w').write(ICD); notes['icd_written'] = True
    rc, out = sh('vulkaninfo --summary', 120); notes['vulkaninfo'] = out[-3000:]
    ok = rc == 0 and 'NVIDIA' in out and 'llvmpipe' not in out.split('NVIDIA')[0][-200:]
    say('PERF-GS: Vulkan', 'NVIDIA device found' if ok else 'NO NVIDIA Vulkan device', {k: v for k, v in notes.items() if k != 'vulkaninfo'})
    return ok, notes


def undistort(D, U, say):
    """D (images/ + sparse/0) -> U (images/ + sparse/0) with pinhole cameras."""
    try: import pycolmap
    except ImportError: sh(f'{sys.executable} -m pip install -q pycolmap', 900); import pycolmap
    rec = pycolmap.Reconstruction(f'{D}/sparse/0')
    models = sorted({c.model.name if hasattr(c.model, 'name') else str(c.model) for c in rec.cameras.values()})
    say('PERF-GS: camera models', models)
    if all(m in ('PINHOLE', 'SIMPLE_PINHOLE') for m in models):
        os.makedirs(U, exist_ok=True); os.symlink(f'{D}/images', f'{U}/images'); shutil.copytree(f'{D}/sparse', f'{U}/sparse')
        return models
    pycolmap.undistort_images(U, f'{D}/sparse/0', f'{D}/images')
    if os.path.isdir(f'{U}/sparse') and not os.path.isdir(f'{U}/sparse/0'):
        os.makedirs(f'{U}/sparse/0'); [shutil.move(f, f'{U}/sparse/0/') for f in glob.glob(f'{U}/sparse/*.bin')]
    assert glob.glob(f'{U}/sparse/0/images.bin'), 'undistortion wrote no model'
    return models


def run(D, O, W, say, push, presets=None):
    presets = presets or os.environ.get('PERFGS', 'quality,quality+').split(',')
    out = f'{O}/perfgs'; os.makedirs(out, exist_ok=True); rep = dict(repo=REPO, presets=presets, runs={})
    t0 = time.time()
    try:
        ok, rep['vulkan'] = vulkan(say)
        if not ok: rep['result'] = 'no NVIDIA Vulkan device in this container'; return rep
        rc, o = sh(f'cd {W} && rm -rf perf-gs && git clone -q --depth 1 {REPO} perf-gs && cd perf-gs && git log -1 --format=%H%x20%cs '
                   f'&& {sys.executable} -m pip install -q -e . 2>&1 | tail -3', 1200)
        rep['install'] = o[-800:]; say('PERF-GS install', rc, o[-300:])
        if rc: rep['result'] = 'install failed'; return rep
        U = f'{W}/perfgs_data'; shutil.rmtree(U, ignore_errors=True); rep['camera_models'] = undistort(D, U, say)
        rep['images'] = len(os.listdir(f'{U}/images'))
        for p in presets:
            r0 = time.time(); lg = f'{out}/train_{p.replace("+", "plus")}.log'
            cmd = (f'cd {W}/perf-gs && {sys.executable} -m trainer.frontend.app --scene {U} --no-viewer --save-ply --preset {p} '
                   f'--downsample 1 --final-test-psnr > {lg} 2>&1')
            say('PERF-GS:', cmd); rc, _ = sh(cmd, 3 * 3600)
            res = sorted(glob.glob(f'{W}/perf-gs/outputs/train/*'), key=os.path.getmtime)
            psnr = None; ply = None
            if res:
                for f in glob.glob(f'{res[-1]}/**/test_psnr.json', recursive=True): psnr = json.load(open(f))
                ply = next(iter(glob.glob(f'{res[-1]}/**/output.ply', recursive=True)), None)
            n = None
            if ply:
                try:
                    from plyfile import PlyData; n = len(PlyData.read(ply)['vertex'].data)
                except Exception: pass
            rep['runs'][p] = dict(exit=rc, wall_min=round((time.time() - r0) / 60, 2), test_psnr=psnr, splats=n,
                                  ply_mb=round(os.path.getsize(ply) / 1e6, 1) if ply else None, log_tail=open(lg, errors='ignore').read()[-1500:])
            say('PERF-GS', p, {k: v for k, v in rep['runs'][p].items() if k != 'log_tail'})
            if ply and p == presets[-1] and os.path.getsize(ply) < 800e6: shutil.copy(ply, f'{out}/model.ply')
        rep['result'] = 'done'
    except Exception as e:
        rep['result'] = f'error: {type(e).__name__}: {str(e)[:300]}'
    finally:
        rep['total_min'] = round((time.time() - t0) / 60, 2)
        json.dump(rep, open(f'{out}/report.json', 'w'), indent=1); say('PERF-GS report:', rep.get('result'))
        try: push(out, 'perfgs')
        except Exception as e: say('PERF-GS push failed:', e)
    return rep
