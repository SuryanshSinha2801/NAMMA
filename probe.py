# Does the phone's own rotation agree with the pictures, for neighbours and for revisits minutes later?
import os, sys, struct, subprocess, numpy as np, cv2, time
from multiprocessing import Pool
from huggingface_hub import hf_hub_download
f=sys.argv[1]; tag=f.split('.')[0]; os.makedirs('out',exist_ok=True)
p=hf_hub_download('clasher777/Raj',f,repo_type='dataset',token=os.environ['VENUE'],local_dir='/mnt/v')
d=subprocess.run(['ffmpeg','-v','error','-i',p,'-map','0:6','-c','copy','-f','data','-'],capture_output=True).stdout
a=0; H=[]
while a+144<=len(d):
    n=struct.unpack('>I',d[a:a+4])[0]; b=d[a:a+n]; H.append(struct.unpack('<9f',b[76:112])); a+=n
H=np.array(H).reshape(-1,3,3)
r=subprocess.run(['ffprobe','-v','error','-select_streams','v:0','-show_entries','packet=pts_time,flags','-of','csv=p=0',p],capture_output=True,text=True).stdout
rows=sorted((float(l.split(',')[0]),'K' in l.split(',')[1]) for l in r.split() if l and not l.startswith('N/A')); vt=np.array([x[0] for x in rows]); kf=np.where([x[1] for x in rows])[0]
K=lambda F:np.array([[F,0,1919.5],[0,F,1079.5],[0,0,1.]])
with np.errstate(all='ignore'):
    M=np.linalg.inv(K(1688))@H@K(2880); M=M/np.cbrt(np.linalg.det(M))[:,None,None]
w,h=1280,720; fx=1688*w/3840; Kc=np.array([[fx,0,(w-1)/2],[0,fx,(h-1)/2],[0,0,1.]])
q=subprocess.Popen(['ffmpeg','-v','error','-skip_frame','nokey','-i',p,'-map','0:v:0','-fps_mode','passthrough','-vf',f'scale={w}:{h}:flags=area,format=gray','-f','rawvideo','-'],stdout=subprocess.PIPE)
F=[]
while len(b:=q.stdout.read(w*h))==w*h: F.append(np.frombuffer(b,np.uint8).reshape(h,w))
kf=kf[:len(F)]; print('keyframes',len(F),flush=True)
def feat(i):
    k,D=cv2.SIFT_create(2500,contrastThreshold=.02).detectAndCompute(cv2.createCLAHE(2,(8,8)).apply(F[i]),None)
    if D is None: return np.zeros((0,2),np.float32),np.zeros((0,128),np.float32)
    D=np.sqrt(D/(D.sum(1,keepdims=True)+1e-6)); return np.float32([x.pt for x in k]),D.astype(np.float32)
with Pool(4) as P: T=P.map(feat,range(len(F)),chunksize=8)
print('features done',flush=True); cv2.setNumThreads(1)
def pair(ij):
    i,j=ij; (a,A),(b,B)=T[i],T[j]
    if len(a)<50 or len(b)<50: return None
    G=A@B.T; o=np.argpartition(-G,1,1)[:,:2]; r_=np.arange(len(a)); s=np.take_along_axis(G,o,1); sw=s[:,1]>s[:,0]; best=np.where(sw,o[:,1],o[:,0]); s1=s.max(1); s2=s.min(1)
    ok=(2-2*s1<.64*(2-2*s2))&(G.argmax(0)[best]==r_); x,y=a[ok],b[best[ok]]
    if len(x)<40: return None
    E,ms=cv2.findEssentialMat(x,y,Kc,cv2.USAC_MAGSAC,.9999,1.0)
    if E is None or E.shape!=(3,3): return None
    n,R,t,_=cv2.recoverPose(E,x,y,Kc,mask=ms.copy()); gi,gj=M[kf[i]],M[kf[j]]
    if not(np.isfinite(gi).all() and np.isfinite(gj).all()): return None
    g=gj@gi.T; ang=lambda X:float(np.degrees(np.arccos(np.clip((np.trace(X)-1)/2,-1,1))))
    g2=gi.T@gj
    dR=R@g.T
    return i,j,int(n),ang(R),ang(g),ang(dR),ang(R@g2.T),*cv2.Rodrigues(gj.T@dR@gj)[0].ravel()
seq=[(i,i+s) for s in(1,2) for i in range(0,len(F)-s,2)]
z=M[kf][:,2,:]; up=M[kf][:,1,:]; rng=np.random.default_rng(0); loop=[]
tk=vt[kf]; good=np.isfinite(z).all(1)
for i in range(0,len(F),6):
    if not good[i]: continue
    c=np.where(good&(tk>tk[i]+60)&(z@z[i]>np.cos(np.radians(22))))[0]
    if len(c): loop+=[(i,int(j)) for j in rng.choice(c,min(40,len(c)),replace=False)]
print('pairs',len(seq),len(loop),flush=True); t0=time.time()
with Pool(4) as P: S1=[x for x in P.imap(pair,seq,8) if x]; L=[x for x in P.imap(pair,loop,16) if x]
print('matched in',round(time.time()-t0),'s'); S1=np.array(S1); L=np.array(L); np.savez_compressed(f'out/{tag}_agree.npz',seq=S1,loop=L,t=tk)
pc=lambda v:np.percentile(v,[25,50,75,90]).round(2)
s=S1[S1[:,2]>=100]; m=s[:,3]>5; print(f,'NEIGHBOURS turned >5 deg:',m.sum(),'| picture-vs-gyro deg p25/50/75/90',pc(s[m,5]),'| other convention',pc(s[m,6]),'| picture turn median',np.median(s[m,3]).round(1))
for k in(40,80,150):
    l=L[L[:,2]>=k]
    if len(l)<5: continue
    gap=tk[l[:,1].astype(int)]-tk[l[:,0].astype(int)]; print(f' REVISITS inliers>={k}: {len(l)} pairs | deg p25/50/75/90',pc(l[:,5]),'| by gap',{g:(int(((gap>=g)&(gap<G)).sum()),np.median(l[(gap>=g)&(gap<G),5]).round(2) if ((gap>=g)&(gap<G)).any() else None) for g,G in((60,180),(180,420),(420,900),(900,2000))})
