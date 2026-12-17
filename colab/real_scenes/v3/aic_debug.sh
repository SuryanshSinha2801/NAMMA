# Read-only look at a machine (16 Dec 11:00): what is running, what has arrived, how fast its network is. Changes nothing.
echo "== up $(uptime | sed 's/.*up/up/' | cut -c1-60)"
nvidia-smi --query-gpu=name,utilization.gpu,memory.used,memory.total --format=csv,noheader | head -2
echo "cores $(nproc), RAM $(free -g | awk '/Mem/{print $2" GB, free "$7" GB"}'), disk $(df -h / | tail -1 | awk '{print $3" used, "$4" free"}')"
echo "== our processes"; ps -eo etimes,pcpu,rss,args --sort=-etimes | grep -E "sshd: root|tar |kagglebox|run.py|pip|apt|curl|python|simple_trainer" | grep -v grep | cut -c1-170 | head -14
echo "== /root/w"; ls -la /root/w 2>/dev/null | head -12; du -sh /root/w 2>/dev/null; ls /root/w/code 2>/dev/null | wc -l
echo "== job logs"; ls -la /root/w/out 2>/dev/null | head; tail -n 6 /root/w/out/setup.log 2>/dev/null | cut -c1-200; tail -n 8 /root/w/out/log.txt 2>/dev/null | cut -c1-200
echo "== run log"; cat /root/w/out/run.log 2>/dev/null | tr '\r' '\n' | grep -a -v -E 'it/s|s/it|%\||non monotonically increasing|https?://' | tail -n 14 | cut -c1-220
echo "== trainer"; ls -t /kaggle/temp/v3/*.log 2>/dev/null | head -3; for f in $(ls -t /kaggle/temp/v3/*.log 2>/dev/null | head -1); do tail -c 600 $f | tr '\r' '\n' | tail -n 2 | cut -c1-200; done
echo "== network"; curl -s -o /dev/null -m 25 -w "download from a CDN: %{speed_download} bytes/s, %{time_total}s\n" https://speed.cloudflare.com/__down?bytes=30000000 || echo "download test failed"
curl -s -o /dev/null -m 15 -w "huggingface.co reached in %{time_total}s (%{http_code})\n" https://huggingface.co/api/models/gpt2 || echo "huggingface not reached"
echo "== camera solve (sfm_seq)"; for f in /kaggle/temp/v3/sfm.log; do [ -f $f ] || continue; tr '\r' '\n' < $f | grep -a -E "pieces of the walk|coarse solve:|loop pairs|registered [0-9]+ of|^SFM |frames [0-9]+ \|" | tail -n 8 | cut -c1-700; echo "progress: $(tr '\r' '\n' < $f | grep -a "Reconstruction" | tail -n 1 | cut -c1-110)"; done
echo "== largest model of the new solve"; if [ -f /kaggle/temp/v3/reso/sfm.npz ]; then /kaggle/temp/v3/sfmenv/bin/python - <<'PY'
import numpy as np, glob, os
z = np.load('/kaggle/temp/v3/reso/sfm.npz', allow_pickle=True); names = [str(n) for n in z['names']]; w2c = z['w2c']
allf = sorted(os.path.basename(p) for p in glob.glob('/kaggle/temp/input/*/images/*.jpg')); pos = {n: i for i, n in enumerate(allf)}
o = np.argsort([pos[n] for n in names]); idx = np.array([pos[names[i]] for i in o]); R = w2c[o][:, :3, :3]; t = w2c[o][:, :3, 3]
C = -np.einsum('nij,ni->nj', R, t); F = R[:, 2, :]
runs = np.split(idx, np.where(np.diff(idx) > 3)[0] + 1); print('placed frames:', len(idx), 'of', len(allf), '| stretches (first index, length):', [(int(r[0]), len(r)) for r in runs if len(r) >= 5][:40])
d = np.linalg.norm(np.diff(C, axis=0), axis=1); a = np.degrees(np.arccos(np.clip((F[1:] * F[:-1]).sum(1), -1, 1))); ext = C.max(0) - C.min(0)
print('positions span', np.round(ext, 2), '| step percentiles 10/25/50/75/90/99:', np.round(np.percentile(d, [10, 25, 50, 75, 90, 99]), 4).tolist())
print('turn per step (deg) 50/90:', np.round(np.percentile(a, [50, 90]), 1).tolist(), '| steps under 1 % of the span:', int((d < 0.01 * ext.max()).sum()), 'of', len(d), '| steps over 10 % of the span:', int((d > 0.1 * ext.max()).sum()))
h, e = np.histogram(d / ext.max(), bins=[0, 1e-4, 1e-3, 3e-3, 0.01, 0.03, 0.1, 0.3, 2]); print('step / span histogram:', list(zip([float(x) for x in e[:-1]], h.tolist())))
ms = sorted(glob.glob('/kaggle/temp/v3/reso/sfm/models/*/images.bin')); print('models:', len(ms), 'sizes of images.bin (KB):', sorted([os.path.getsize(m) // 1024 for m in ms], reverse=True)[:15])
PY
fi
echo "== DPVO"; D=/kaggle/temp/v3/dpvo/DPVO; if [ -d $D ]; then ls $D/thirdparty 2>/dev/null | tr '\n' ' '; grep -c "" $D/build.log 2>/dev/null; grep -n -i -E "fatal error|error: command|finished with status|Successfully installed" $D/build.log 2>/dev/null | cut -c1-160 | tail -5; ls -la $D/dpvo.pth 2>/dev/null | cut -c1-80; ls /kaggle/temp/v3/dpvo/fr 2>/dev/null | wc -l; ls -la /kaggle/temp/v3/dpvo_out/*/ 2>/dev/null | cut -c1-120 | head -8; else echo "not yet"; fi
grep -E "DPVO|frames:|tracked|poses|PRIOR|frames [0-9]+ \||round [0-9]|ROUND|SFM " /root/w/out/run.log 2>/dev/null | cut -c1-260 | tail -14
echo "== splats: relocated at each clean-up (a healthy run relocates under 1 %)"; tr '\r' '\n' < /kaggle/temp/v3/full.log 2>/dev/null | grep -o "Step [0-9]*: Relocated [0-9]* GSs\|Now having [0-9]* GSs" | paste - - | awk 'NR<=4 || NR%12==0' | tail -14; tr '\r' '\n' < /kaggle/temp/v3/full.log 2>/dev/null | grep -o "Step [0-9]*: Relocated [0-9]* GSs\|Now having [0-9]* GSs" | paste - - | tail -2; tr "\r" "\n" < /kaggle/temp/v3/full.log 2>/dev/null | grep -o "ROOM PRIOR.*\|FAST resolution.*" | cut -c1-160 | head -3; tr "\r" "\n" < /kaggle/temp/v3/full.log 2>/dev/null | grep "loss=" | tail -1 | cut -c1-140; nvidia-smi --query-gpu=memory.used --format=csv,noheader
