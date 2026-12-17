cat /sys/fs/cgroup/cpu.max 2>/dev/null; uptime; cd /w; . sfm/bin/activate; export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python - <<"P"
import av,time,sys; sys.path.insert(0,"/w"); import frames as F
c=av.open(F.VID[0]); s=c.streams.video[0]; s.thread_type="FRAME"; s.thread_count=2; c.seek(int(500/float(s.time_base)),stream=s); t=time.time(); n=0
for f in c.decode(s):
    n+=1
    if n==60: break
print("decode fps, 2 threads",60/(time.time()-t)); t=time.time()
for _ in range(5): F.conv(f)
print("convert s",(time.time()-t)/5)
P
ls /usr/lib/x86_64-linux-gnu | grep -i nvcuvid; ffmpeg -hide_banner -decoders 2>/dev/null | grep hevc
time timeout 60 ffmpeg -v error -hwaccel cuda -hwaccel_output_format cuda -ss 500 -i v/5305.mov -frames:v 900 -an -f null - 2>&1 | tail -4
