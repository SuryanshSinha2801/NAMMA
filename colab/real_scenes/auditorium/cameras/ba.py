# Bundle adjustment on the GPU (Levenberg-Marquardt, implicit Schur complement, PCG). Camera from world x=RX+t; lens f,k1,k2,cx,cy per group.
import torch, math
dev='cuda'; D=torch.float64
def skew(v): z=torch.zeros_like(v[:,0]); return torch.stack([z,-v[:,2],v[:,1],v[:,2],z,-v[:,0],-v[:,1],v[:,0],z],-1).view(-1,3,3)
def expm(w): return torch.linalg.matrix_exp(skew(w))
def project(R,t,X,I,ci,pi,gi,jac=False):
    q=(R[ci]@X[pi][:,:,None])[:,:,0]; p=q+t[ci]; z=p[:,2]; zi=1/torch.where(z.abs()<1e-6,torch.full_like(z,1e-6),z); x,y=p[:,0]*zi,p[:,1]*zi; r2=x*x+y*y; f,k1,k2,cx,cy=I[gi].unbind(1); d=1+k1*r2+k2*r2*r2
    uv=torch.stack([f*x*d+cx,f*y*d+cy],1)
    if not jac: return uv,z
    e=k1+2*k2*r2; a=f*(d+2*x*x*e); b=f*2*x*y*e; c=f*(d+2*y*y*e); o=torch.zeros_like(x); one=torch.ones_like(x)
    P=torch.stack([torch.stack([a*zi,b*zi,-(a*x+b*y)*zi],1),torch.stack([b*zi,c*zi,-(b*x+c*y)*zi],1)],1)
    Jc=torch.cat([-P@skew(q),P],2); Jp=P@R[ci]; Ji=torch.stack([torch.stack([x*d,f*x*r2,f*x*r2*r2,one,o],1),torch.stack([y*d,f*y*r2,f*y*r2*r2,o,one],1)],1)
    return uv,z,Jc,Jp,Ji
def ba(R,t,X,I,ci,pi,gi,uv,w0=None,iters=20,scale=2.,fix_rot=False,lens=(1,1,1,0,0),cg=120,verbose=True,lam=1e-4,prior=None,tol=2e-4):
    """prior: (weight_rot [1/rad], R0) keeps rotations near a known value. returns R,t,X,I,resid"""
    C,N,G=len(R),len(X),len(I); s2=scale**2; w0=torch.ones(len(ci),device=dev,dtype=D) if w0 is None else w0; lm=torch.tensor(lens,device=dev,dtype=D); nl=5
    def cost(R,t,X,I):
        u,z=project(R,t,X,I,ci,pi,gi); r=u-uv; e=(r*r).sum(1); e=torch.where(z>1e-3,e,torch.full_like(e,1e6)); return (w0*s2*torch.log1p(e/s2)).sum(),e
    c0,e=cost(R,t,X,I)
    for it in range(iters):
        u,z,Jc,Jp,Ji=project(R,t,X,I,ci,pi,gi,True); r=u-uv; e=(r*r).sum(1); w=w0/(1+e/s2)*(z>1e-3); sw=w.sqrt()[:,None,None]; Jc=Jc*sw; Jp=Jp*sw; Ji=Ji*sw*lm; r=(r*sw[:,:,0])[:,:,None]
        if fix_rot: Jc=Jc.clone(); Jc[:,:,:3]=0
        A=lambda idx,n,v:torch.zeros((n,)+v.shape[1:],device=dev,dtype=D).index_add_(0,idx,v)
        Hc=A(ci,C,Jc.mT@Jc); Hp=A(pi,N,Jp.mT@Jp); Hi=A(gi,G,Ji.mT@Ji); bc=-A(ci,C,Jc.mT@r)[:,:,0]; bp=-A(pi,N,Jp.mT@r)[:,:,0]; bi=-A(gi,G,Ji.mT@r)[:,:,0]
        if prior is not None:
            from_log=lambda Q:torch.stack([Q[:,2,1]-Q[:,1,2],Q[:,0,2]-Q[:,2,0],Q[:,1,0]-Q[:,0,1]],1)/2; d=from_log(R@prior[1].mT); pw=prior[0]**2; Hc[:,:3,:3]+=pw*torch.eye(3,device=dev,dtype=D); bc[:,:3]-=pw*d
        ok=False
        for _ in range(6):
            dg=lambda H,m:H+torch.diag_embed(torch.diagonal(H,dim1=1,dim2=2)*lam+m)
            Vi=torch.linalg.inv(dg(Hp,1e-6)); Uc=dg(Hc,1e-6); Ui=dg(Hi,1e-6)
            if fix_rot: Uc[:,:3,:3]+=torch.eye(3,device=dev,dtype=D)
            if (lm==0).any(): Ui=Ui+torch.diag_embed((lm==0).double())
            Y=Jc.mT@Jp; M=Uc-A(ci,C,Y@Vi[pi]@Y.mT); L,info=torch.linalg.cholesky_ex(M); L[info>0]=torch.linalg.cholesky(Uc[info>0]); Li=torch.linalg.cholesky(Ui)
            def mul(a,b):
                q=(Jc@a[ci][:,:,None])+(Ji@b[gi][:,:,None]); y=(Vi@A(pi,N,Jp.mT@q))[:,:,0]; q=q-Jp@y[pi][:,:,None]
                return (dgm(Uc-Hc,a)+(A(ci,C,Jc.mT@q)[:,:,0])+pr(a),dgm(Ui-Hi,b)+A(gi,G,Ji.mT@q)[:,:,0])
            dgm=lambda H,a:(H@a[:,:,None])[:,:,0]
            def pr(a):
                if prior is None: return 0
                o=torch.zeros_like(a); o[:,:3]=prior[0]**2*a[:,:3]; return o
            y=(Vi@bp[:,:,None]); q=Jp@y[pi]; ra=bc-A(ci,C,Jc.mT@q)[:,:,0]; rb=bi-A(gi,G,Ji.mT@q)[:,:,0]
            xa=torch.zeros_like(ra); xb=torch.zeros_like(rb); S=lambda a,b:(torch.cholesky_solve(a[:,:,None],L)[:,:,0],torch.cholesky_solve(b[:,:,None],Li)[:,:,0])
            za,zb=S(ra,rb); pa,pb=za,zb; rz=(ra*za).sum()+(rb*zb).sum(); r0=rz
            for k in range(cg):
                qa,qb=mul(pa,pb); al=rz/((pa*qa).sum()+(pb*qb).sum()); xa=xa+al*pa; xb=xb+al*pb; ra=ra-al*qa; rb=rb-al*qb; za,zb=S(ra,rb); rn=(ra*za).sum()+(rb*zb).sum()
                if rn<1e-6*r0 or not torch.isfinite(rn): break
                pa=za+rn/rz*pa; pb=zb+rn/rz*pb; rz=rn
            q=(Jc@xa[ci][:,:,None])+(Ji@xb[gi][:,:,None]); dx=(Vi@(bp[:,:,None]-A(pi,N,Jp.mT@q)))[:,:,0]
            E=expm(xa[:,:3]); Rn=E@R; tn=t+xa[:,3:]; Xn=X+dx; In=I+xb*lm; c1,_=cost(Rn,tn,Xn,In)
            if torch.isfinite(c1) and c1<c0: ok=True; break
            lam=max(lam*8,1e-8)
        if not ok: break
        g=float((c0-c1)/c0); U,_,V=torch.linalg.svd(Rn); R,t,X,I,c0=U@V,tn,Xn,In,c1; lam=max(lam/5,1e-9)
        if verbose and (it%5==0 or g<tol): print(f'   ba {it} cost {float(c0):.4g} gain {g:.2e} lam {lam:.0e} cg {k+1} f {I[:,0].tolist()}',flush=True)
        if g<tol: break
    u,z=project(R,t,X,I,ci,pi,gi); e=(u-uv).norm(dim=1); e[z<=1e-3]=1e3; return R,t,X,I,e
def rays(uv,I,gi):
    f,k1,k2,cx,cy=I[gi].unbind(1); x=(uv[:,0]-cx)/f; y=(uv[:,1]-cy)/f; a,b=x,y
    for _ in range(8): r=a*a+b*b; d=1+k1*r+k2*r*r; a,b=x/d,y/d
    v=torch.stack([a,b,torch.ones_like(a)],1); return v/v.norm(dim=1,keepdim=True)
def triangulate(R,t,I,ci,pi,gi,uv,N,iters=6):
    """robust mid-point of all rays of each track; returns X, max ray angle deg"""
    v=(R[ci].mT@rays(uv,I,gi)[:,:,None])[:,:,0]; c=-(R.mT@t[:,:,None])[:,:,0]; o=c[ci]; Q=torch.eye(3,device=dev,dtype=D)-v[:,:,None]*v[:,None]; w=torch.ones(len(ci),device=dev,dtype=D)
    for _ in range(iters):
        H=torch.zeros(N,3,3,device=dev,dtype=D).index_add_(0,pi,Q*w[:,None,None]); b=torch.zeros(N,3,device=dev,dtype=D).index_add_(0,pi,(Q@o[:,:,None])[:,:,0]*w[:,None]); tr=torch.diagonal(H,dim1=1,dim2=2).sum(1); X=torch.linalg.solve(H+torch.diag_embed((tr*1e-9+1e-12)[:,None].expand(-1,3)),b)
        d=X[pi]-o; n=d.norm(dim=1).clamp(min=1e-9); s=torch.linalg.cross(d/n[:,None],v).norm(dim=1); s=torch.where((d*v).sum(1)>0,s,torch.ones_like(s)); w=1/(n*n).clamp(min=1e-6)/(1+(s/.004)**2)
    m=torch.zeros(N,3,device=dev,dtype=D).index_add_(0,pi,v); m=m/m.norm(dim=1,keepdim=True).clamp(min=1e-9); a=torch.acos((v*m[pi]).sum(1).clamp(-1,1)); A=torch.zeros(N,device=dev,dtype=D).scatter_reduce_(0,pi,a,'amax'); return X,A*2*180/math.pi
