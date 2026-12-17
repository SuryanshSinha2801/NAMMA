from refine import *
import pickle
g=np.load(f'{O}/gp.npz'); R,t,have=g['R'],g['t'],g['have']; q=pickle.load(open(f'{O}/tracks.pkl','rb')); ci,pi,nd=q['ci'],q['pi'],q['nd']; uv=np.concatenate(kp)[nd]; G=int(vid.max())+1
c=-np.einsum('nji,nj->ni',R,t); s=np.median(np.linalg.norm(c[have]-np.median(c[have],0),axis=1)); t=t*5/s   # about hall size
I=[[F,0,0,799.5,449.5]]*G
R_,t_,X,I_,a,b,u,K_=rounds(R,t,have,ci,pi,uv,I); c,h=report(R_,t_,have,a)
np.savez(f'{O}/ba.npz',R=R_.cpu(),t=t_.cpu(),X=X.cpu(),I=I_.cpu(),ci=a.cpu(),pi=b.cpu(),uv=u.cpu(),nd=nd[K_.cpu().numpy()],have=h,c=c)
# ---- held-out revisits: points seen from pass A (landmarks), located in the frame of pass B
node=np.full(sum(map(len,kp)),-1); ok=nd[K_.cpu().numpy()]; node[ok]=b.cpu().numpy(); off=np.r_[0,np.cumsum([len(k) for k in kp])]; Rn,tn,Xn,In=[v.cpu().numpy() for v in (R_,t_,X,I_)]; res=[]
obs_by=[[] for _ in range(int(b.max())+1)]
for x,y in zip(b.cpu().numpy(),a.cpu().numpy()): obs_by[x].append(y)
for i,j,_,x in q['test']:
    for i,j,x in ((i,j,x),(j,i,x[:,::-1])):
        if not(h[i] and h[j]): continue
        p=node[off[i]+x[:,0]]; k=p>=0; k[k]=[not any(abs(T[o]-T[j])<8 and vid[o]==vid[j] for o in obs_by[z]) for z in p[k]]     # points NOT already seen by pass B: independent evidence
        if k.sum()<12: continue
        f,k1,k2,cx,cy=In[vid[j]]; KK=np.array([[f,0,cx],[0,f,cy],[0,0,1]]); y=kp[j][x[k,1]]; P=Xn[p[k]]; ret,rv,tv,inl=cv2.solvePnPRansac(P,y,KK,np.array([k1,k2,0,0]),reprojectionError=4,iterationsCount=1000,flags=cv2.SOLVEPNP_SQPNP)
        if not ret or inl is None or len(inl)<12: res.append((i,j,k.sum(),0,np.nan,np.nan,np.nan)); continue
        rv,tv=cv2.solvePnPRefineLM(P[inl[:,0]],y[inl[:,0]],KK,np.array([k1,k2,0,0]),rv,tv); Q=cv2.Rodrigues(rv)[0]; cc=-(Q.T@tv)[:,0]; e=cv2.projectPoints(P,cv2.Rodrigues(Rn[j])[0],tn[j],KK,np.array([k1,k2,0,0]))[0][:,0]-y
        res.append((i,j,k.sum(),len(inl),np.linalg.norm(cc-c[j]),np.degrees(np.linalg.norm(lg(Q@Rn[j].T))),np.median(np.linalg.norm(e,axis=1))))
r=np.array(res); np.save(f'{O}/held.npy',r); z=r[np.isfinite(r[:,4])]; ext=np.ptp(c[h],0); say('hall walk extent (units)',ext.round(2)); say('HELD-OUT revisits',len(r),'located',len(z),'| position gap, units p50/75/90/95',np.percentile(z[:,4],[50,75,90,95]).round(3),'| deg',np.percentile(z[:,5],[50,90]).round(2),'| landmark px p50/90',np.percentile(z[:,6],[50,90]).round(1))
# picture: from above
up=-Rn[h][:,1].mean(0); up/=np.linalg.norm(up); e1=np.cross(up,[1,0,0.3]); e1/=np.linalg.norm(e1); e2=np.cross(up,e1); cnt=np.bincount(b.cpu().numpy(),minlength=len(Xn)); P=Xn[cnt>=4]; lo_,hi_=np.percentile(P,1,0),np.percentile(P,99,0)
def xy(v,w=1400): q=np.c_[v@e1,v@e2]; return q
A=xy(P); m0,m1=np.percentile(A,1,0)-1,np.percentile(A,99,0)+1; s=1500/(m1-m0).max(); im=np.zeros((int((m1-m0)[1]*s)+1,int((m1-m0)[0]*s)+1,3),np.uint8)
for p in ((A-m0)*s).astype(int): 
    if 0<=p[0]<im.shape[1] and 0<=p[1]<im.shape[0]: im[p[1],p[0]]=np.minimum(im[p[1],p[0]]+60,255)
B=((xy(c)-m0)*s).astype(int); w=np.where(h)[0]
for k in w: cv2.circle(im,tuple(int(x) for x in B[k]),2,tuple(int(x) for x in cv2.applyColorMap(np.uint8([[int(255*k/n)]]),cv2.COLORMAP_JET)[0,0]),-1)
cv2.imwrite(f'{O}/top.jpg',im)
hh=c@up; say('camera height p5/50/95',np.percentile(hh[h]-np.percentile(P@up,3),[5,50,95]).round(2))
