"""More frames of the same walk (17 Dec, the venue: 1,298 of 90,924 video frames were used, about one per seat). Takes more of the
candidates the first run already picked (pick.json: the sharpest video frame of every short window), reads them from the 4K video in
one pass (small first, then HDR -> normal colour), and gives each a rough pose: the dense DPVO path, laid locally onto the solved
frames before and after it. sfm_prior.py then refines all of them together.

Usage: python dense_frames.py <video> <pick.json> <dpvo path npz> <solved COLMAP model> <out dir> <how many frames> [<last video frame>]
Writes <out>/images/NNNNN.jpg (candidate numbers, as before), <out>/prior.npz (names, R camera-to-world, C), <out>/dense_frames.json."""
import json, os, subprocess, sys, tempfile, time
import cv2, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import frames, thin_model
os.environ.setdefault('FRAME_EXACT', '1')


def pick_list(f): return json.loads(bytes(np.load(f)['json'])) if str(f).endswith('.npz') else json.load(open(f))      # (a small text file has no storage link: kept as npz)


def qrot(q):
    w, x, y, z = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def svdrot(M): U, _, Vt = np.linalg.svd(M); return U @ np.diag([1, 1, np.sign(np.linalg.det(U @ Vt))]) @ Vt


def choose(at, sharp, have, n, last):
    """Candidates to use: the solved ones, then the widest gap (in video frames) is split by the sharpest candidate near its middle."""
    use = sorted(have); lim = np.array([c for c in range(len(at)) if at[c] <= last]); poor = np.percentile(np.asarray(sharp)[lim], 10)
    import heapq; H = [(-(at[b] - at[a]), a, b) for a, b in zip(use, use[1:])]; heapq.heapify(H); use = set(use)
    while H and len(use) < n:
        g, a, b = heapq.heappop(H); mid = (at[a] + at[b]) / 2; c = [k for k in range(a + 1, b) if abs(at[k] - mid) <= (at[b] - at[a]) / 4 + 1 and sharp[k] > poor]
        if not c: continue
        k = max(c, key=lambda k: sharp[k]); use.add(k); heapq.heappush(H, (-(at[k] - at[a]), a, k)); heapq.heappush(H, (-(at[b] - at[k]), k, b))
    return sorted(use)


def read(video, want, out, long_side):
    """want {video frame: file name}: one decode pass; the chosen frames are made small, then HDR -> normal colour, then written."""
    os.makedirs(out, exist_ok=True); order = sorted(want); hdr = frames.hdr_kind(video); conv = bool(hdr) and frames.can_convert_hdr(); assert conv or not hdr, 'the video is HDR and this ffmpeg cannot convert it (no zscale)'
    def pick(k): return f'eq(n,{k[0]})' if len(k) == 1 else f'if(lt(n,{k[len(k) // 2]}),{pick(k[:len(k) // 2])},{pick(k[len(k) // 2:])})'
    sc = f"scale='if(gt(iw,ih),min(iw,{long_side}),-2)':'if(gt(iw,ih),-2,min(ih,{long_side}))':flags=area"; tail = sc + ',' + (frames.HDR_TO_SDR.format(curve=os.environ.get('HDR_CURVE', 'hable')) + ',' if conv else '') + 'format=bgr24'
    hw = ['-hwaccel', 'cuda'] if subprocess.run(['ffmpeg', '-v', 'error', '-hwaccel', 'cuda', '-i', video, '-t', '1', '-f', 'null', '-'], capture_output=True).returncode == 0 else []
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', video, '-vf', tail, '-frames:v', '1', f'{td}/f.png'], check=True); h, w = cv2.imread(f'{td}/f.png').shape[:2]; size = w * h * 3
        open(f'{td}/chain', 'w').write("select='" + pick(order) + "'," + tail); k = 0; err = ''
        for opt in (['-filter_script:v', f'{td}/chain'], ['-/filter:v', f'{td}/chain']):          # the option's name changed between ffmpeg versions
            p = subprocess.Popen(['ffmpeg', '-v', 'error', '-threads', '0', *hw, '-i', video, *opt, *(frames.exact_flags() or ['-vsync', '0']), '-frames:v', str(len(order)), '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'],
                                 stdout=subprocess.PIPE, stderr=open(f'{td}/err', 'w'), bufsize=size * 2); k = 0
            for fr in order:
                buf = p.stdout.read(size)
                if len(buf) < size: break
                cv2.imwrite(f'{out}/{want[fr]}', np.frombuffer(buf, np.uint8).reshape(h, w, 3), [cv2.IMWRITE_JPEG_QUALITY, 95]); k += 1
                if k % 500 == 0: print(f'  {k} of {len(order)} frames read', flush=True)
            p.stdout.close(); p.kill(); p.wait(); err = open(f'{td}/err').read()[-300:]
            if k: break
    assert k == len(order), f'ffmpeg gave {k} of {len(order)} frames: {err}'
    return w, h, hdr


def main(video, pickf, pathf, model, out, n, last=10 ** 9):
    t0 = time.time(); pk = pick_list(pickf); at, sharp = pk['at'], pk['sharp']; z = np.load(pathf); fr, Cp, Rp = z['frame'].astype(int), z['C'], z['R']; last = min(int(last), int(fr[-1]))
    S = {}
    if str(model).endswith('.npz'):                                        # poses only (sfm_chunks.py's placement, before any refinement)
        m_ = np.load(model, allow_pickle=True)
        for n_, r_, c_ in zip(m_['names'], m_['R'], m_['C']):
            c = int(os.path.splitext(str(n_))[0])
            if c < len(at) and at[c] <= last: S[c] = (np.asarray(r_, float), np.asarray(c_, float))
        ims = {}
    else: _, ims, _ = thin_model.read_model(model)
    for im in ims.values():
        c = int(os.path.splitext(im['name'])[0])
        if c < len(at) and at[c] <= last: Rw = qrot(im['qt'][:4]); S[c] = (Rw.T, -Rw.T @ np.asarray(im['qt'][4:7], float))
    use = choose(at, sharp, list(S), int(n), last); K = sorted(S); ka = np.array([at[c] for c in K]); SR, SC = np.array([S[c][0] for c in K]), np.array([S[c][1] for c in K])
    def path(a):                                                           # the DPVO pose at video frame a
        j = int(np.clip(np.searchsorted(fr, a), 1, len(fr) - 1)); w = float(np.clip((a - fr[j - 1]) / max(fr[j] - fr[j - 1], 1), 0, 1)); return svdrot((1 - w) * Rp[j - 1] + w * Rp[j]), (1 - w) * Cp[j - 1] + w * Cp[j]
    PP = [path(a) for a in ka]; PR, PC = np.array([p[0] for p in PP]), np.array([p[1] for p in PP]); names, R, C, chk = [], [], [], []
    def place(a, skip=None):
        j = int(np.clip(np.searchsorted(ka, a), 1, len(K) - 1)); lo, hi = (j - 1, j) if skip is None else (skip - 1, skip + 1); s0, s1 = max(0, lo - 4), min(len(K), hi + 5); ix = np.array([i for i in range(s0, s1) if i != skip])
        s = np.linalg.norm(SC[ix] - SC[ix].mean(0)) / max(np.linalg.norm(PC[ix] - PC[ix].mean(0)), 1e-9); Ra, Ca = path(a); w = float(np.clip((a - ka[lo]) / max(ka[hi] - ka[lo], 1), 0, 1)); q = []
        for i in (lo, hi): Q = SR[i] @ PR[i].T; q.append((Q @ Ra, SC[i] + s * Q @ (Ca - PC[i])))
        return svdrot((1 - w) * q[0][0] + w * q[1][0]), (1 - w) * q[0][1] + w * q[1][1]
    for c in use:
        r = S[c] if c in S else place(at[c]); names.append(f'{c:05d}.jpg'); R.append(r[0]); C.append(r[1])
    st = float(np.median(np.linalg.norm(np.diff(SC, axis=0), axis=1)))
    for i in range(2, len(K) - 2, 5): r = place(ka[i], i); chk.append((np.linalg.norm(r[1] - SC[i]) / st, np.degrees(np.arccos(np.clip((np.trace(r[0].T @ SR[i]) - 1) / 2, -1, 1)))))   # solved frames left out and put back from their neighbours
    chk = np.array(chk); w, h, hdr = read(video, {int(at[c]): f'{c:05d}.jpg' for c in use}, f'{out}/images', int(os.environ.get('LONG') or 1440)); np.savez_compressed(f'{out}/prior.npz', names=np.array(names), R=np.array(R), C=np.array(C))
    rep = dict(frames=len(use), solved_before=len(S), size=f'{w}x{h}', hdr=hdr, gap_video_frames=dict(before=float(np.median(np.diff(ka))), now=float(np.median(np.diff([at[c] for c in use])))),
               put_back_test=dict(steps_median=round(float(np.median(chk[:, 0])), 3), steps_p90=round(float(np.percentile(chk[:, 0], 90)), 3), deg_median=round(float(np.median(chk[:, 1])), 2)), minutes=round((time.time() - t0) / 60, 1))
    json.dump(rep, open(f'{out}/dense_frames.json', 'w'), indent=1); print('DENSER', json.dumps(rep), flush=True)


if __name__ == '__main__': main(*sys.argv[1:])
