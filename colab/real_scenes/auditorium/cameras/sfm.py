# cameras from matches + gyro.  python sfm.py OUTDIR
import sys; sys.path.insert(0,'/w'); from ba import *; import numpy as np, pickle, cv2, time, os
from scipy.sparse import coo_matrix, diags; from scipy.sparse.csgraph import connected_components; from scipy.sparse.linalg import spsolve
from multiprocessing import Pool
from data import BAN
O=sys.argv[1]; m=pickle.load(open(f'{O}/match.pkl','rb')); names,T,R0,vid=m['names'],m['T'],m['R'],m['vid']; n=len(names); Dk=torch.load(f'{O}/feat.pt'); Lb=torch.load(f'{O}/lab.pt'); t0=time.time(); say=lambda *a:print(f'[{time.time()-t0:5.0f}s]',*a,flush=True)
F=1688*1600/3840; K=np.array([[F,0,799.5],[0,F,449.5],[0,0,1.]]); kp=[Dk[x][0].numpy().astype(np.float64) for x in names]; col=[Dk[x][2].numpy().astype(np.float32) for x in names]; land=[~np.isin(Lb[x].numpy(),BAN) for x in names]; rng=np.random.default_rng(0)
def epi(R,a,b,th=2.5,H=160):
    """inliers of matches a->b when the rotation is known (only the direction of movement is searched)"""
    tt=lambda x:torch.from_numpy(np.ascontiguousarray(x)).to(dev); a=tt(np.c_[(a-K[:2,2])/F,np.ones(len(a))]); b=tt(np.c_[(b-K[:2,2])/F,np.ones(len(b))]); q=a@tt(R).T; N=torch.linalg.cross(q,b); i=torch.randint(len(a),(H,2),device=dev); t=torch.linalg.cross(N[i[:,0]],N[i[:,1]]); t=t/t.norm(dim=1,keepdim=True).clamp(min=1e-12)
    def err(t): l2=torch.linalg.cross(t[:,None].expand(-1,len(q),-1),q[None].expand(len(t),-1,-1)); l1=torch.linalg.cross(b[None].expand(len(t),-1,-1),t[:,None].expand(-1,len(b),-1)); d=(l2*b[None]).sum(2).abs(); return F*d/(l2[:,:,:2].norm(dim=2)**2+l1[:,:,:2].norm(dim=2)**2).sqrt().clamp(min=1e-9)
    e=err(t); s=torch.clamp(1-(e/th)**2,min=0).sum(1); k=int(s.argmax()); rot=(q[:,:2]/q[:,2:]-b[:,:2]).norm(dim=1)*F
    return ((e[k]<th)).cpu().numpy(),float(rot.median())
def ess(a):
    i,j,p,q=a; cv2.setNumThreads(1); E,ok=cv2.findEssentialMat(p,q,K,cv2.USAC_MAGSAC,.9999,1.5)
    if E is None or E.shape!=(3,3): return None
    c,Q,_,_=cv2.recoverPose(E,p,q,K,mask=ok.copy()); return i,j,int(ok.sum()),Q,ok.ravel()>0
lg=lambda Q:cv2.Rodrigues(Q)[0].ravel()
if __name__=='__main__':
    # ---- revisits: landmark points only
    J=[]
    for (i,j),x in zip(m['loop'],m['ml']):
        k=land[i][x[:,0]]&land[j][x[:,1]] if len(x) else np.zeros(0,bool); x=x[k]
        if len(x)>=30: J.append((i,j,x))
    with Pool(12) as P: Q=P.map(ess,[(i,j,kp[i][x[:,0]],kp[j][x[:,1]]) for i,j,x in J],chunksize=32)
    W=[]
    for (i,j,x),q in zip(J,Q):
        if q is not None and q[2]>=25 and np.ptp(kp[i][x[q[4],0]][:,0])>250: W.append((i,j,q[3],x[q[4]]))
    say('revisit pairs',len(m['loop']),'with 30+ landmark matches',len(J),'one geometry',len(W))
    # second video: one rotation between the two gyro worlds, by vote
    if vid.max()>0:
        X=[(i,j,R0[j].T@q@R0[i]) for i,j,q,_ in W if vid[i]!=vid[j]]; A=np.array([x[2] for x in X]); c=np.array([np.degrees(np.arccos(np.clip((np.einsum('nij,ij->n',A,B)-1)/2,-1,1))) for B in A]); b=(c<4).sum(1).argmax(); U,_,V=np.linalg.svd(A[c[b]<4].mean(0)); Rv=U@V; say('video 2 vs video 1 gyro worlds:',len(X),'pairs, agree within 4 deg:',int((c[b]<4).sum()),'next best rotation:',int(max([(c[k]<4).sum() for k in range(len(A)) if c[b][k]>12] or [0])))
        # R_j^T Q R_i = Rv  ->  put video 2 in video 1's world: R_j' = R_j Rv
        R0=R0.copy(); R0[vid==1]=R0[vid==1]@Rv
    dv=np.array([lg(R0[j].T@q@R0[i]) for i,j,q,_ in W]); dg_=np.degrees(np.linalg.norm(dv,axis=1)); say('revisit rotation minus gyro, deg p25/50/75/90',np.percentile(dg_,[25,50,75,90]).round(2)); lim=6
    g=dg_<lim; W=[w for w,o in zip(W,g) if o]; dv=dv[g]; I_=np.array([w[0] for w in W]); J_=np.array([w[1] for w in W]); wt=np.ones(len(W)); same=np.where(vid[1:]==vid[:-1])[0]; d=np.zeros((n,3))
    for _ in range(12):           # slow gyro drift, one smooth correction per frame
        dt=np.maximum(T[same+1]-T[same],.05); r=np.r_[np.arange(len(same)),np.arange(len(W))+len(same)]; s1=1/(np.radians(.03)*np.sqrt(dt/.5)); s2=wt/np.radians(.5); A=coo_matrix((np.r_[s1,s2,-s1,-s2],(np.r_[r,r],np.r_[same+1,J_,same,I_])),(len(r),n)).tocsr(); b=np.r_[np.zeros((len(same),3)),dv*s2[:,None]]; M=(A.T@A+diags(np.full(n,1e-3))).tocsc(); d=np.stack([spsolve(M,A.T@b[:,k]) for k in range(3)],1); e=np.degrees(np.linalg.norm(d[J_]-d[I_]-dv,axis=1)); wt=1/(1+(e/.6)**2)
    say('after drift correction p25/50/75/90',np.percentile(e,[25,50,75,90]).round(2),'drift found, deg max',np.degrees(np.linalg.norm(d-d[0],axis=1)).max().round(2)); R=np.array([r@cv2.Rodrigues(x)[0] for r,x in zip(R0,d)]); keep=e<1.5; W=[w for w,o in zip(W,keep) if o]; say('revisits kept',len(W))
    hold=rng.random(len(W))<.15; test=[w for w,h in zip(W,hold) if h]; W=[w for w,h in zip(W,hold) if not h]
    # ---- walk pairs: all points, rotation known
    ed=[]; weak=0
    for (i,j),x in zip(m['seq'],m['ms']):
        if len(x)<15: weak+=1; continue
        ok,_=epi(R[j]@R[i].T,kp[i][x[:,0]],kp[j][x[:,1]]); x=x[ok]
        c=np.abs(col[i][x[:,0]]-col[j][x[:,1]]).max(1)<45; x=x[c]
        if len(x)>=12: ed.append((i,j,x))
    say('walk pairs kept',len(ed),'of',len(m['seq']),'too few matches',weak)
    lo=[]
    for i,j,q,x in W:
        ok,_=epi(R[j]@R[i].T,kp[i][x[:,0]],kp[j][x[:,1]],3.); x=x[ok&(np.abs(col[i][x[:,0]]-col[j][x[:,1]]).max(1)<60)]
        if len(x)>=20: lo.append((i,j,x))
    off=np.r_[0,np.cumsum([len(k) for k in kp])]
    def tracks(E,mx=200):
        a=np.concatenate([off[i]+x[:,0] for i,j,x in E]); b=np.concatenate([off[j]+x[:,1] for i,j,x in E]); _,l=connected_components(coo_matrix((np.ones(len(a),np.int8),(a,b)),(off[-1],off[-1])),directed=False); node=np.unique(np.r_[a,b]); l=l[node]; im=np.searchsorted(off,node,'right')-1
        o=np.lexsort((im,l)); node,l,im=node[o],l[o],im[o]; dup=np.zeros(len(l),bool); s=(l[1:]==l[:-1])&(im[1:]==im[:-1]); dup[1:]|=s; dup[:-1]|=s; node,l,im=node[~dup],l[~dup],im[~dup]; _,l,c=np.unique(l,return_inverse=True,return_counts=True); k=(c[l]>=3)&(c[l]<=mx); _,l=np.unique(l[k],return_inverse=True); return im[k],l,node[k]
    ci,pi,nd=tracks(ed+lo); uv=np.concatenate(kp)[nd]; say('tracks',pi.max()+1,'observations',len(ci),'frames with 20+',int((np.bincount(ci,minlength=n)>=20).sum()),'of',n)
    pickle.dump(dict(R=R,ed=ed,lo=lo,test=test,ci=ci,pi=pi,nd=nd),open(f'{O}/tracks.pkl','wb'))
    # ---- positions from known rotations (COLMAP's global positioning): every k-th frame first, the others are located in that map
    import pycolmap
    stp=max(1,round(n/2200)); core=np.zeros(n,bool)
    for v in range(int(vid.max())+1): core[np.where(vid==v)[0][::stp]]=True
    kk=core[ci]; a_,b_=ci[kk],pi[kk]; L_=np.bincount(b_,minlength=pi.max()+1); o=np.where(kk)[0][np.argsort(b_,kind='stable')]; st=np.r_[0,np.cumsum(L_)]; mx=np.zeros(len(L_)); np.maximum.at(mx,b_,a_); mn=np.full(len(L_),10**9); np.minimum.at(mn,b_,a_); far=(mx-mn>40*1)&(L_>=3); pri=np.where(L_>=3,np.minimum(L_,12)+50*far+rng.random(len(L_)),-1); cnt=np.zeros(n,int); use=[]
    for p in np.argsort(-pri):
        if pri[p]<0: break
        c=ci[o[st[p]:st[p+1]]]
        if (cnt[c]<100).mean()>.4 or (far[p] and (cnt[c]<220).mean()>.3): use.append(p); cnt[c]+=1
    say('positioning: core frames',int(core.sum()),'tracks',len(use),'across passes',int(far[use].sum()),'frames under 20:',int((cnt[core]<20).sum()))
    rec=pycolmap.Reconstruction(); cam=pycolmap.Camera(model='PINHOLE',width=1600,height=900,params=[701.,701.,799.5,449.5],camera_id=1); cam.has_prior_focal_length=True; rec.add_camera_with_trivial_rig(cam); per=[[] for _ in range(n)]; idx=np.zeros(len(pi),int)
    for p in use:
        for k in o[st[p]:st[p+1]]: idx[k]=len(per[ci[k]]); per[ci[k]].append(uv[k])
    for i in np.where(core&(cnt>=8))[0]: rec.add_image_with_trivial_frame(pycolmap.Image(name=names[i],camera_id=1,image_id=int(i)+1,points2D=pycolmap.Point2DList([pycolmap.Point2D(u) for u in per[i]])),pycolmap.Rigid3d(pycolmap.Rotation3d(R[i]),np.zeros(3)))
    for p in use:
        tr=pycolmap.Track(); [tr.add_element(int(ci[q])+1,int(idx[q])) for q in o[st[p]:st[p+1]] if cnt[ci[q]]>=8]; rec.add_point3D(rng.normal(size=3),tr)
    op=pycolmap.GlobalPositionerOptions(); op.use_gpu=False; op.random_seed=1; ok=pycolmap.run_global_positioning(op,pycolmap.PoseGraph(),rec); say('global positioning',ok)
    t=np.zeros((n,3)); have=np.zeros(n,bool)
    for i in rec.images: P_=rec.images[i].cam_from_world(); t[i-1]=P_.translation; R[i-1]=P_.rotation.matrix(); have[i-1]=True
    c=-np.einsum('nji,nj->ni',R,t); m_=np.median(c[have],0); c=(c-m_)*5/np.median(np.linalg.norm(c[have]-m_,axis=1)); t=-np.einsum('nij,nj->ni',R,c); X_=lambda x,d=None:torch.as_tensor(x,device=dev,dtype=d)
    for rnd in range(3):
        h=have[ci]; N=int(pi.max())+1; I=X_([[701.,0,0,799.5,449.5]],D); z=torch.zeros(len(ci),dtype=torch.long,device=dev); hh=X_(h); Ct,Pt,U=X_(ci),X_(pi),X_(uv,D); Rt,tT=X_(R,D),X_(t,D); P3,ang=triangulate(Rt,tT,I,Ct[hh],Pt[hh],z[hh],U[hh],N); nv=torch.bincount(Pt[hh],minlength=N); good=(nv>=2)&(ang>1.5)&torch.isfinite(P3).all(1); g=good[Pt]&~hh; a2,b2=Ct[g],Pt[g]
        if not len(a2): break
        v=(Rt[a2].mT@rays(U[g],I,z[g])[:,:,None])[:,:,0]; Q=torch.eye(3,device=dev,dtype=D)-v[:,:,None]*v[:,None]; w=torch.ones(len(a2),device=dev,dtype=D); acc=lambda q:torch.zeros((n,)+q.shape[1:],device=dev,dtype=D).index_add_(0,a2,q)
        for _ in range(25):
            H=acc(Q*w[:,None,None]); B=acc((Q@P3[b2][:,:,None])[:,:,0]*w[:,None]); cc=torch.linalg.solve(H+1e-9*torch.eye(3,device=dev,dtype=D),B); d=P3[b2]-cc[a2]; l=d.norm(dim=1).clamp(min=1e-6); s_=torch.linalg.cross(d/l[:,None],v).norm(dim=1); s_=torch.where((d*v).sum(1)>0,s_,torch.ones_like(s_)); w=1/(l*l).clamp(min=.01)/(1+(s_/.01)**2)
        nin=torch.bincount(a2[s_<.015],minlength=n).cpu().numpy(); nt=torch.bincount(a2,minlength=n).cpu().numpy(); new=~have&(nin>=15)&(nin>.4*nt); cc=cc.cpu().numpy(); t[new]=-np.einsum('nij,nj->ni',R[new],cc[new]); have|=new; say('located in the map:',int(new.sum()),'| placed',int(have.sum()),'of',n)
    np.savez(f'{O}/gp.npz',R=R,t=t,have=have); say('SFM1_DONE')
