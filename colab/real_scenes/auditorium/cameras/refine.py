import sys; sys.path.insert(0,'/w'); from sfm import *
tt=lambda x,d=None:torch.as_tensor(x,device=dev,dtype=d)
def rounds(R,t,have,ci,pi,uv,I,ths=((20,8),(8,8),(4,12),(2.5,15)),first_fix=True,minang=1.0):
    k=have[ci]; ci,pi,uv=ci[k],pi[k],uv[k]; R_,t_,I_=tt(R,D),tt(t,D),tt(I,D); full=(tt(ci),tt(pi),tt(uv,D)); gi=tt(vid)[full[0]]; N=int(pi.max())+1
    for r,(th,it) in enumerate(ths):
        X,a=triangulate(R_,t_,I_,full[0],full[1],gi,full[2],N); u,z=project(R_,t_,X,I_,full[0],full[1],gi); e=(u-full[2]).norm(dim=1); k=(e<th*1.5)&(z>0)&(a[full[1]]>minang); c=torch.bincount(full[1][k],minlength=N); k&=c[full[1]]>=3; s=float((t_.norm(dim=1)).median())
        un,p=full[1][k].unique(return_inverse=True); say(f'round {r}: points {len(un)} obs {int(k.sum())} of {len(k)}; error median {float(e[k].median()):.2f} px; frames {int((torch.bincount(full[0][k],minlength=n)>=20).sum())}')
        if r==0 and first_fix: R_,t_,x,_,_=ba(R_,t_,X[un],I_,full[0][k],p,gi[k],full[2][k],iters=it,scale=th/3,fix_rot=True,lens=(0,0,0,0,0)); X[un]=x
        R_,t_,x,I_,e2=ba(R_,t_,X[un],I_,full[0][k],p,gi[k],full[2][k],iters=it,scale=max(th/4,.7),lens=(1,1,1,0,0)); X[un]=x
    g=e2<ths[-1][0]; K_=torch.where(k)[0][g]; say('final obs',len(K_),'median px',round(float(e2[g].median()),3),'lens',[[round(v,4) for v in q] for q in I_.tolist()]); return R_,t_,X,I_,full[0][K_],full[1][K_],full[2][K_],K_
def report(R_,t_,have,ci,tag=''):
    c=(-(R_.mT@t_[:,:,None])[:,:,0]).cpu().numpy(); h=have&(np.bincount(ci.cpu().numpy(),minlength=n)>=20); i=np.where(h)[0]; s=np.linalg.norm(np.diff(c[i],axis=0),axis=1); dt=np.diff(T[i]); o=(vid[i][1:]==vid[i][:-1])&(dt<2); v=s[o]/np.maximum(dt[o],.1); say(tag,'frames good',len(i),'of',n,'| speed units/s p50/95/99/max',np.percentile(v,[50,95,99,100]).round(3)); return c,h
