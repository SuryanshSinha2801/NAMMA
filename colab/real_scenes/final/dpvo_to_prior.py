"""DPVO's path of each video -> rough poses for the picked frames (the names in a prep's images/), one prior file per video.

A picked frame NNNNN.jpg is candidate NNNNN; pick.json 'at' gives each candidate's frame number in the videos read one after the
other. With the videos' frame counts that is a frame number inside one video, and the path (a pose for every k-th frame of that
video) is read off there: position between its two neighbours, direction of the nearer one. Each video has its own path and so its
own frame of reference: the priors are NOT in one common frame.

Usage: python dpvo_to_prior.py <pick.json> <frames_dir> <out_dir> <frames in video 1>,<frames in video 2>,... <path_v1.npz> <path_v2.npz> ...
Writes <out_dir>/prior_v<i>.npz (names, C, R camera-to-world) and prior_split.json (how many picked frames each video has)."""
import json, os, sys
import numpy as np
pick, fdir, out, counts = sys.argv[1], sys.argv[2], sys.argv[3], [int(x) for x in sys.argv[4].split(',')]; paths = sys.argv[5:]; assert len(paths) == len(counts)
at = json.load(open(pick))['at']; names = sorted(n for n in os.listdir(fdir) if n.lower().endswith('.jpg')); os.makedirs(out, exist_ok=True)
start = np.concatenate([[0], np.cumsum(counts)]) + int(os.environ.get('DPVO_OFFSET', '0')); split = {}     # DPVO_OFFSET: video frames that come before the first video given here (an earlier video not fetched)
for v, pth in enumerate(paths):
    z = np.load(pth); fr, C, R = z['frame'].astype(float), z['C'], z['R']; got_n, got_C, got_R = [], [], []
    for n in names:
        a = at[int(os.path.splitext(n)[0])] - start[v]
        if not (0 <= a < counts[v]) or a > fr[-1] or a < fr[0]: continue             # another video, or beyond the stretch that was tracked
        j = int(np.clip(np.searchsorted(fr, a), 1, len(fr) - 1)); w = float(np.clip((a - fr[j - 1]) / max(fr[j] - fr[j - 1], 1e-9), 0, 1))
        got_n.append(n); got_C.append((1 - w) * C[j - 1] + w * C[j]); got_R.append(R[j] if w > 0.5 else R[j - 1])
    np.savez_compressed(f'{out}/prior_v{v + 1}.npz', names=np.array(got_n), C=np.array(got_C), R=np.array(got_R))
    split[f'video {v + 1}'] = dict(picked_frames=len(got_n), first=got_n[0] if got_n else None, last=got_n[-1] if got_n else None, video_frames=counts[v], path_poses=int(len(fr)))
json.dump(split, open(f'{out}/prior_split.json', 'w'), indent=1); print('PRIOR SPLIT', json.dumps(split), flush=True)
