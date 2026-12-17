"""4K frames of a stored camera model, fast (17 Dec: the first way read 27 frames a minute on an RTX 4090: every decoded 4K frame was
copied off the card and the HDR conversion ran on one core per reader). Here the card decodes, the wanted frames are chosen ON the card,
only those are copied, and a pool of processes converts HDR -> normal colour with the same filter chain.
  python frames_fast4k.py <video> <pick.npz> <model dir> <out>      -> <out>/images_full, <out>/images, <out>/DONE (or <out>/FAILED)"""
import json, os, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
import cv2, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import dense_frames, frames, thin_model


def main(video, pickf, model, out):
    t0 = time.time(); say = lambda *a: print(f'[{time.time() - t0:4.0f}s]', *a, flush=True); cv2.setNumThreads(1)
    full, small = f'{out}/images_full', f'{out}/images'; os.makedirs(full, exist_ok=True); os.makedirs(small, exist_ok=True)
    at = dense_frames.pick_list(pickf)['at']; cams, ims, _ = thin_model.read_model(model); want = {int(at[int(os.path.splitext(i['name'])[0])]): i['name'] for i in ims.values()}
    cw, ch = (int(x) for x in next(iter(cams.values()))[1:3]); have = sorted(f for f, n in want.items() if os.path.exists(f'{full}/{n}')); test = have[2:4]; have = [f for f in have[:-4] if f not in test]
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_streams', '-of', 'json', video], capture_output=True, text=True); assert r.stdout.strip(), f'ffprobe: {r.stderr[-300:]} size {os.path.getsize(video)}'
    q = json.loads(r.stdout)['streams'][0]; q = {k: q.get(k) for k in ('width', 'height', 'color_transfer', 'color_space', 'color_primaries', 'color_range', 'codec_name', 'pix_fmt', 'side_data_list')}
    w, h = q['width'], q['height']; say(q, '| wanted', len(want), 'already made', len(have)); assert q.get('color_transfer') == 'arib-std-b67', 'not the HLG video this was written for'
    rot = int(next((s['rotation'] for s in q.get('side_data_list', []) if 'rotation' in s), 0)) % 360; assert rot in (0, 180), f'rotation {rot}'
    order = sorted(set(want) - set(have)); size = w * h * 3                                # p010: 1.5 samples a pixel, 2 bytes each
    def pick(k): return f'eq(n,{k[0]})' if len(k) == 1 else f'if(lt(n,{k[len(k) // 2]}),{pick(k[:len(k) // 2])},{pick(k[len(k) // 2:])})'
    open(f'{out}/chain', 'w').write("select='" + pick(order) + "',hwdownload,format=p010le"); vf = frames.HDR_TO_SDR.format(curve=os.environ.get('HDR_CURVE', 'hable'))
    assert vf.startswith('zscale=t=linear'); vf = vf.replace('zscale=t=linear', 'zscale=tin=arib-std-b67:pin=2020:min=2020_ncl:rin=limited:t=linear', 1) + (',hflip,vflip' if rot == 180 else '') + ',format=bgr24'
    gate = threading.BoundedSemaphore(60); bad = []; done = [0]

    def convert(fr, buf):
        try:
            r = subprocess.run(['ffmpeg', '-v', 'error', '-threads', '1', '-filter_threads', '1', '-f', 'rawvideo', '-pix_fmt', 'p010le', '-s', f'{w}x{h}', '-i', '-', '-vf', vf, '-f', 'rawvideo', '-'], input=buf, capture_output=True)
            assert len(r.stdout) == w * h * 3, r.stderr.decode()[-300:]
            im = np.frombuffer(r.stdout, np.uint8).reshape(h, w, 3); n = want[fr]
            if fr in test:
                old = cv2.imread(f'{full}/{n}').astype(np.float32); p = 10 * np.log10(255 ** 2 / max(1e-9, float(((old - im) ** 2).mean()))); say(f'CHECK {n}: {p:.1f} dB against the first way')
                assert p > 36, 'the fast way gives another picture'
            cv2.imwrite(f'{full}/{n}', im, [cv2.IMWRITE_JPEG_QUALITY, 95]); done[0] += 1
        except Exception as e: bad.append(f'{fr}: {type(e).__name__} {str(e)[:300]}')
        finally: gate.release()
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-hwaccel', 'cuda', '-hwaccel_output_format', 'cuda', '-extra_hw_frames', '4', '-noautorotate', '-i', video, '-filter_script:v', f'{out}/chain', *(frames.exact_flags() or ['-vsync', '0']),
                          '-frames:v', str(len(order)), '-f', 'rawvideo', '-pix_fmt', 'p010le', '-'], stdout=subprocess.PIPE, stderr=open(f'{out}/err', 'w'), bufsize=size)
    with ThreadPoolExecutor(int(os.environ.get('NP') or max(4, (os.cpu_count() or 8) - 3))) as ex:
        for k, fr in enumerate(order):
            b = p.stdout.read(size)
            if len(b) < size or bad: break
            gate.acquire(); ex.submit(convert, fr, b)
            if k % 100 == 0: say(f'{k} of {len(order)} read, {done[0]} converted')
    p.kill(); assert not bad and done[0] == len(order), f'{done[0]} of {len(order)}: {bad[:2]} {open(out + "/err").read()[-400:]}'
    def down(n): cv2.imwrite(f'{small}/{n}', cv2.resize(cv2.imread(f'{full}/{n}'), (cw, ch), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 95]); return 1
    with ThreadPoolExecutor(24) as ex: n = sum(ex.map(down, want.values()))
    assert n == len(want); open(f'{out}/DONE', 'w').write(json.dumps([n, w, h])); say('ALL FRAMES', n, w, h)


if __name__ == '__main__':
    try: main(*sys.argv[1:5])
    except BaseException as e: open(f'{sys.argv[4]}/FAILED', 'w').write(str(e)[:500]); print('FAILED', str(e)[:900], flush=True); raise
