import sys; sys.path.insert(0,'/w'); sys.argv=['x','/w/b']; from refine import *
from scipy.sparse import coo_matrix as cm, diags; from scipy.sparse.linalg import cg
z=np.load('/w/b/ba.npz'); nd,ci,pi=z['nd'],z['ci'],z['pi']; C=np.concatenate(col)[nd][:,::1]/255.; C=np.where(C<=.04045,C/12.92,((C+.055)/1.055)**2.4); ok=((C>.01)&(C<.75)).all(1); lc=np.log(np.clip(C[ok],1e-4,1)); a=ci[ok]; _,b=np.unique(pi[ok],return_inverse=True); N=b.max()+1; w=np.ones(len(a)); g=np.zeros((n,3))
for rnd in range(8):
    A=cm((w,(a,b)),(n,N)).tocsr(); da=np.asarray(A.sum(1)).ravel(); dbi=1/np.maximum(np.asarray(A.sum(0)).ravel(),1e-9); S=diags(da+.05)-A@diags(dbi)@A.T
    for c in range(3): r=np.bincount(a,w*lc[:,c],n)-A@(dbi*np.bincount(b,w*lc[:,c],N)); g[:,c],inf=cg(S,r,x0=g[:,c],rtol=1e-6,maxiter=4000,M=diags(1/(da+.05)))
    al=np.stack([dbi*np.bincount(b,w*(lc[:,c]-g[a,c]),N) for c in range(3)],1); e=lc-g[a]-al[b]; w=1/(1+(e**2).sum(1)/.15**2)
h=z['have']; g-=np.median(g[h],0); a0=np.stack([np.bincount(b,lc[:,c],N)/np.bincount(b,minlength=N) for c in range(3)],1)
say('mismatch before',np.median(np.abs(lc-a0[b])).round(3),'after',np.median(np.abs(e)).round(3),'gain stops p1/5/50/95/99',(np.percentile(g[h],[1,5,50,95,99],axis=0)/np.log(2)).round(2).tolist(),'cg',inf)
for v in (0,1): say('video',v+1,'median gain stops',(np.median(g[h&(vid==v)],0)/np.log(2)).round(3))
np.save('/w/b/gain.npy',g)
