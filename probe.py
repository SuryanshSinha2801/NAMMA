import json, os, subprocess, sys, numpy as np, cv2
from huggingface_hub import hf_hub_download
f=sys.argv[1]; os.makedirs('out',exist_ok=True); tag=f.split('.')[0]
p=hf_hub_download('clasher777/Raj',f,repo_type='dataset',token=os.environ['VENUE'],local_dir='/mnt/v')
print('size',os.path.getsize(p),flush=True)
m=json.loads(subprocess.run(['ffprobe','-v','error','-show_format','-show_streams','-of','json',p],capture_output=True,text=True).stdout)
json.dump(m,open(f'out/{tag}_meta.json','w'),indent=1)
r=subprocess.run(['ffprobe','-v','error','-select_streams','v:0','-show_entries','packet=pts_time,size,flags','-of','csv=p=0',p],capture_output=True,text=True).stdout
rows=[l.split(',') for l in r.split() if l]; rows=[(float(a[0]),int(a[1]),'K' in a[2]) for a in rows if a[0]!='N/A']; rows.sort()
t=np.array([a[0] for a in rows]); s=np.array([a[1] for a in rows]); k=np.array([a[2] for a in rows]); np.savez_compressed(f'out/{tag}_pts.npz',t=t,s=s,k=k)
d=np.diff(t); print(f,'frames',len(t),'span',t[-1]-t[0],'mean fps',len(t)/(t[-1]-t[0]))
v,c=np.unique(np.round(d*1000,1),return_counts=True); o=np.argsort(-c)[:12]; print('frame gaps ms:count',{float(v[i]):int(c[i]) for i in o})
g=np.where(d>0.1)[0]; print('gaps >100 ms:',len(g),[(round(float(t[i]),2),round(float(d[i]),3)) for i in g[:60]])
n=int(t[-1]//30)+1; print('fps per 30 s:',[round(float(((t>=30*i)&(t<30*i+30)).sum()/30),1) for i in range(n)])
print('keyframes',int(k.sum()),'median spacing',float(np.median(np.diff(t[k]))),flush=True)
# keyframes only, small: contact sheets + sharpness / brightness / similarity between neighbouring keyframes
w,h=640,360
q=subprocess.Popen(['ffmpeg','-v','error','-skip_frame','nokey','-i',p,'-map','0:v:0','-fps_mode','passthrough','-vf',f'zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=full,scale={w}:{h}:force_original_aspect_ratio=decrease:flags=area,pad={w}:{h}:-1:-1,format=bgr24','-f','rawvideo','-'],stdout=subprocess.PIPE)
tk=t[k]; F=[]
while True:
    b=q.stdout.read(w*h*3)
    if len(b)<w*h*3: break
    F.append(np.frombuffer(b,np.uint8).reshape(h,w,3))
print('decoded keyframes',len(F),flush=True)
G=[cv2.cvtColor(x,cv2.COLOR_BGR2GRAY) for x in F]; sh=np.array([cv2.Laplacian(g,cv2.CV_64F).var() for g in G]); br=np.array([g.mean() for g in G])
orb=cv2.ORB_create(1500); D=[orb.detectAndCompute(g,None) for g in G]; bf=cv2.BFMatcher(cv2.NORM_HAMMING); inl=[]
for a,b in zip(D,D[1:]):
    n=0
    if a[1] is not None and b[1] is not None and len(a[1])>20 and len(b[1])>20:
        mm=[x[0] for x in bf.knnMatch(a[1],b[1],k=2) if len(x)==2 and x[0].distance<.8*x[1].distance]
        if len(mm)>=12:
            _,ms=cv2.findFundamentalMat(np.float32([a[0][x.queryIdx].pt for x in mm]),np.float32([b[0][x.trainIdx].pt for x in mm]),cv2.FM_RANSAC,2,.99); n=0 if ms is None else int(ms.sum())
    inl.append(n)
inl=np.array(inl); np.savez_compressed(f'out/{tag}_key.npz',t=tk[:len(F)],sharp=sh,bright=br,inl=inl)
print('sharpness pct 5/25/50/75/95',np.percentile(sh,[5,25,50,75,95]).round(0)); print('brightness pct',np.percentile(br,[1,25,50,75,99]).round(0))
print('keyframe-to-keyframe matches pct 1/5/25/50',np.percentile(inl,[1,5,25,50])); z=np.where(inl<15)[0]; print('weak links (<15):',len(z),[round(float(tk[i]),1) for i in z[:120]])
step=max(1,round(len(F)/240)); idx=list(range(0,len(F),step)); cols,rowsn=5,6
for pnum in range(0,len(idx),cols*rowsn):
    sheet=np.zeros((rowsn*225,cols*400,3),np.uint8)
    for j,i in enumerate(idx[pnum:pnum+cols*rowsn]):
        x=cv2.resize(F[i],(400,225),interpolation=cv2.INTER_AREA); cv2.putText(x,f'{tk[i]:.0f}s',(6,22),0,.7,(0,0,0),4); cv2.putText(x,f'{tk[i]:.0f}s',(6,22),0,.7,(0,255,255),2)
        sheet[j//cols*225:j//cols*225+225,j%cols*400:j%cols*400+400]=x
    cv2.imwrite(f'out/{tag}_sheet{pnum//(cols*rowsn):02d}.jpg',sheet,[1,85])
