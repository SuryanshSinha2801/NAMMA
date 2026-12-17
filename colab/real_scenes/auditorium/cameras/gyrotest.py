import sys; sys.path.insert(0,'/w'); from match import *; import frames as FR, time
t0=time.time(); M,ex,pts,tb=FR.gyro('/w/v/5305.mov'); tt=(pts-pts[0])*tb
N=sorted(x for x in os.listdir('/w/img') if x[:2]=='v1'); N=[x for x in N if os.path.getmtime('/w/img/'+x)<time.time()-3]; fi=np.array([int(x[3:9]) for x in N]); T=tt[fi]; R=M[fi]; print(len(N),'frames to',T.max(),flush=True)
D=features(N,'/w/t/f.pt'); X=Matcher(D); K=np.array([[F,0,CX],[0,F,CY],[0,0,1.]])
ang=lambda Q:np.degrees(np.arccos(np.clip((np.trace(Q)-1)/2,-1,1)))
def ev(P,tag):
    t=time.time(); ms=X.run([(N[i],N[j]) for i,j in P]); torch.cuda.synchronize(); dt=time.time()-t; o=[]
    for (i,j),m in zip(P,ms):
        if len(m)<60 or not np.isfinite(R[i]).all() or not np.isfinite(R[j]).all(): continue
        a=D[N[i]][0].numpy()[m[:,0]].astype(np.float64); b=D[N[j]][0].numpy()[m[:,1]].astype(np.float64); E,ok=cv2.findEssentialMat(a,b,K,cv2.USAC_MAGSAC,.9999,1.)
        if E is None or E.shape!=(3,3): continue
        n,Q,tr,_=cv2.recoverPose(E,a,b,K,mask=ok.copy()); g=R[j]@R[i].T; o.append((i,j,len(m),ok.sum(),n,ang(Q),ang(g),ang(Q@g.T)))
    o=np.array(o); print(tag,len(P),'pairs',round(len(P)/dt),'/s; usable',len(o),flush=True); return o
rng=np.random.default_rng(0); n=len(N); p=ev([(i,i+s) for i in rng.choice(n-6,400) for s in (1,3)],'NEIGHBOURS'); q=p[p[:,4]>=80]
pr=lambda v:np.percentile(v,[25,50,75,90]).round(2)
print('  picture vs gyro deg p25/50/75/90',pr(q[:,7]),'turn',np.median(q[:,5]).round(1),'| turned>5:',pr(q[q[:,6]>5,7]))
z=R[:,2]; L=[]
for i in range(0,n,2):
    c=np.where((T>T[i]+30)&(z@z[i]>np.cos(np.radians(20))))[0]
    if len(c): L+=[(i,j) for j in rng.choice(c,min(6,len(c)),replace=False)]
L=[L[i] for i in rng.permutation(len(L))[:4000]]; p=ev(L,'REVISITS')
for k in(100,200,400):
    q=p[p[:,4]>=k]
    if len(q)>5: g=T[q[:,1].astype(int)]-T[q[:,0].astype(int)]; print('  inliers>=',k,len(q),'deg',pr(q[:,7]),{a:(int(((g>=a)&(g<b)).sum()),np.median(q[(g>=a)&(g<b),7]).round(2) if ((g>=a)&(g<b)).any() else None) for a,b in((30,90),(90,200),(200,500),(500,2000))})
np.save('/w/t/rev.npy',p)
