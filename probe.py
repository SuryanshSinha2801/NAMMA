import os, sys, struct, subprocess, numpy as np
from huggingface_hub import hf_hub_download
f=sys.argv[1]; tag=f.split('.')[0]; os.makedirs('out',exist_ok=True)
p=hf_hub_download('clasher777/Raj',f,repo_type='dataset',token=os.environ['VENUE'],local_dir='/mnt/v')
d=subprocess.run(['ffmpeg','-v','error','-i',p,'-map','0:6','-c','copy','-f','data','-'],capture_output=True).stdout
a=0; H=[]; ex=[]; ts=[]; A=[]
while a+144<=len(d):
    n=struct.unpack('>I',d[a:a+4])[0]
    if n<112 or n>4096: print('bad box',a,n); break
    b=d[a:a+n]; ex.append(struct.unpack('<f',b[12:16])[0]); ts.append(struct.unpack('<q',b[16:24])[0]); A.append(struct.unpack('<6f',b[24:48])); H.append(struct.unpack('<9f',b[76:112])); a+=n
pt=subprocess.run(['ffprobe','-v','error','-select_streams','6','-show_entries','packet=pts_time','-of','csv=p=0',p],capture_output=True,text=True).stdout.split()
vt=subprocess.run(['ffprobe','-v','error','-select_streams','v:0','-show_entries','packet=pts_time','-of','csv=p=0',p],capture_output=True,text=True).stdout.split()
num=lambda L: np.array([float(x.strip(',')) for x in L if x.strip(',')!='N/A'])
np.savez_compressed(f'out/{tag}_gyro.npz',H=np.array(H),ex=np.array(ex),ts=np.array(ts),A=np.array(A),pt=num(pt),vt=np.sort(num(vt)))
print('samples',len(H),'bytes',len(d),'video frames',len(vt))
