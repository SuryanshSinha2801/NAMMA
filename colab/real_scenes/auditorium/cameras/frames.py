# Pick sharp frames by gyro blur + motion, decode in parallel, one fixed HLG->SDR curve. Output /w/img/v{1,2}_{frame:06d}.jpg + /w/frames.npz
import av, cv2, numpy as np, struct, subprocess, sys, os, time
from multiprocessing import Pool
W,Hh=1600,900; cv2.setNumThreads(1); VID=['/w/v/5305.mov','/w/v/5306.mov']; os.makedirs('/w/img',exist_ok=True)
K=lambda F:np.array([[F,0,1919.5],[0,F,1079.5],[0,0,1.]])
def gyro(p):
    d=subprocess.run(['ffmpeg','-v','error','-i',p,'-map','0:6','-c','copy','-f','data','-'],capture_output=True).stdout; a=0; H=[]; ex=[]
    while a+144<=len(d):
        n=struct.unpack('>I',d[a:a+4])[0]; b=d[a:a+n]; ex.append(struct.unpack('<f',b[12:16])[0]); H.append(struct.unpack('<9f',b[76:112])); a+=n
    H=np.array(H).reshape(-1,3,3)
    with np.errstate(all='ignore'): M=np.linalg.inv(K(1688))@H@K(2880); M=M/np.cbrt(np.linalg.det(M))[:,None,None]
    ok=np.isfinite(M).all((1,2)); U,_,V=np.linalg.svd(M[ok]); M[ok]=U@V; M[~ok]=np.nan
    c=av.open(p); s=c.streams.video[0]; pts=sorted(k.pts for k in c.demux(s) if k.pts is not None); key=None; tb=float(s.time_base); c.close()
    n=min(len(M),len(pts)); return M[:n],np.array(ex[:n]),np.array(pts[:n]),tb
def pick(M,ex,pts,tb):
    t=(pts-pts[0])*tb; n=len(t); ok=np.isfinite(M[:,0,0]); idx=np.where(ok)[0]; Mi=M.copy()
    for i in np.where(~ok)[0]: Mi[i]=M[idx[np.abs(idx-i).argmin()]]
    a=np.zeros(n); a[1:]=np.degrees(np.arccos(np.clip((np.einsum('nij,nij->n',Mi[1:],Mi[:-1])-1)/2,-1,1))); a[a>4]=0; dt=np.diff(t,prepend=t[0]-.0167)
    sp=np.convolve(a/np.maximum(dt,.005),np.ones(3)/3,'same'); blur=np.radians(sp)*ex*1688*W/3840+ex*8           # px at training size; long exposure also costs (walking blur)
    blur[~ok]+=3; prog=np.cumsum(dt/.5+a/9.); slot=np.floor(prog).astype(int); out=[]                             # a frame every 0.5 s, or every 9 degrees turned
    b=np.searchsorted(slot,np.arange(slot[-1]+2))
    for k in range(slot[-1]+1):
        i=np.arange(b[k],b[k+1]); 
        if len(i)==0: continue
        o=i[np.argsort(blur[i])]; c=[o[0]]+[x for x in o[1:] if abs(x-o[0])>2][:1]; out.append(c)
    return out,blur,t
def hlg(e): return np.where(e<=.5,e*e/3,(np.exp((e-.55991073)/.17883277)+.28466892)/12)
L=hlg(np.clip(np.arange(4096)/4095*1.1-.05,0,1)).astype(np.float32)
M709=np.float32([[1.6605,-.5876,-.0728],[-.1246,1.1329,-.0083],[-.0182,-.1006,1.1187]])
x=np.linspace(0,1.2,8192)*4; y=x*(1+x/16)/(1+x); y=np.clip(y,0,1); OUT=np.clip(np.where(y<=.0031308,12.92*y,1.055*y**(1/2.4)-.055)*255+.5,0,255).astype(np.uint8)
def conv(f):
    if f.format.name!='yuv420p10le': f=f.reformat(format='yuv420p10le')
    pl=lambda p:np.frombuffer(p,np.uint16).reshape(p.height,-1)[:,:p.width].astype(np.float32)
    Y,u,v=(pl(p) for p in f.planes)
    r=lambda z:cv2.resize(z,(W,Hh),interpolation=cv2.INTER_AREA); Y,u,v=(r(Y)-64)/876,(r(u)-512)/896,(r(v)-512)/896
    rgb=np.stack([Y+1.4746*v,Y-.16455*u-.57135*v,Y+1.8814*u],-1); lin=L[np.clip((rgb+.05)/1.1*4095,0,4095).astype(np.int32)]@M709.T
    return OUT[np.clip(lin/1.2*8191,0,8191).astype(np.int32)][:,:,::-1]
def job(a):
    vi,sl,pts=a; c=av.open(VID[vi]); s=c.streams.video[0]; s.thread_type='FRAME'; s.thread_count=2; want={int(pts[i]):(k,int(i)) for k,q in sl for i in q}; last=max(want); c.seek(min(want),stream=s,backward=True,any_frame=False); best={}; left=set(want)
    for f in c.decode(s):
        if f.pts in want:
            k,i=want[f.pts]; left.discard(f.pts); im=conv(f); sh=cv2.Laplacian(cv2.GaussianBlur(cv2.cvtColor(im,6),(0,0),.8),cv2.CV_32F).var()
            if k not in best or sh>best[k][1]*1.08: best[k]=(i,sh,im)
            if k-1 in best and best[k-1][2] is not None: i0,s0,m0=best[k-1]; cv2.imwrite(f'/w/img/v{vi+1}_{i0:06d}.jpg',m0,[1,96]); best[k-1]=(i0,s0,None)
        if f.pts is not None and f.pts>=last and not left: break
    for k,(i,sh,m) in best.items():
        if m is not None: cv2.imwrite(f'/w/img/v{vi+1}_{i:06d}.jpg',m,[1,96])
    return vi,[(i,float(sh)) for i,sh,_ in best.values()],len(left)
if __name__=='__main__':
    t0=time.time(); R=[];T=[];N=[];E=[];B=[];S=[];jobs=[];G=[]
    for vi,p in enumerate(VID):
        g=gyro(p); sl,bl,t=pick(*g); G.append((g,bl,t)); print(p,'frames',len(t),'slots',len(sl),'predicted blur px p50/90/99',np.percentile([bl[q[0]] for q in sl],[50,90,99]).round(2),flush=True)
        e=list(enumerate(sl)); n=12 if len(sys.argv)>1 else 40
        if len(sys.argv)>1: e=e[:240]
        jobs+=[(vi,e[a:a+n],g[2]) for a in range(0,len(e),n)]
    with Pool(26) as P:
        for j,(vi,o,left) in enumerate(P.imap_unordered(job,jobs)):
            (M,ex,pts,tb),bl,t=G[vi]
            for i,sh in o: N.append(f'v{vi+1}_{i:06d}.jpg'); R.append(M[i]); T.append(t[i]); E.append(ex[i]); B.append(bl[i]); S.append(sh)
            if left: print('missed',left)
            if j%20==0: print(j,'/',len(jobs),round(time.time()-t0),'s',flush=True)
    o=np.argsort(N); np.savez('/w/frames.npz',**{k:np.array(v)[o] for k,v in dict(name=N,R=R,t=T,ex=E,blur=B,sharp=S).items()}); print('FRAMES_DONE',len(N),round(time.time()-t0),'s')
