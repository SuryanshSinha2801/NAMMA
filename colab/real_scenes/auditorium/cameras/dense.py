# second pass: with the cameras solved, accept every revisit match (seats too) that fits the solved geometry and colour, merge tracks, adjust again
from refine import *
z=np.load(f'{O}/ba.npz'); R,t,h=z['R'],z['t'],z['have']; I=z['I']; f=I[:,0]; q=pickle.load(open(f'{O}/tracks.pkl','rb')); P_=lambda x:torch.as_tensor(np.ascontiguousarray(x),device=dev,dtype=D); It=P_(I)
node=np.full(sum(map(len,kp)),-1); node[z['nd']]=z['pi']; off=np.r_[0,np.cumsum([len(k) for k in kp])]; Xn=z['X']; testp={(i,j) for i,j,_,_ in q['test']}; new=[]; cntp=0; tested=[]
for (i,j),x in zip(m['loop'],m['ml']):
    if not(h[i] and h[j]) or len(x)<15: continue
    gi=torch.full((len(x),),int(vid[i]),device=dev); gj=torch.full((len(x),),int(vid[j]),device=dev); va=rays(P_(kp[i][x[:,0]]),It,gi).cpu().numpy()@R[i]; vb=rays(P_(kp[j][x[:,1]]),It,gj).cpu().numpy()@R[j]; ca,cb=-R[i].T@t[i],-R[j].T@t[j]; b=cb-ca
    nn=np.cross(va,vb); s=np.linalg.norm(nn,axis=1); e=np.abs(nn@b)/np.maximum(s,1e-9)                # gap between the two rays (units)
    d=np.einsum('ij,ij->i',va,vb); den=np.maximum(1-d*d,1e-9); la=(va@b-d*(vb@b))/den; lb=(d*(va@b)-vb@b)/den
    far=s<.01; px=np.where(far,s*700,e/np.maximum(np.minimum(la,lb),.05)*700); ok=(px<3)&(far|((la>.1)&(lb>.1)))&(np.abs(col[i][x[:,0]]-col[j][x[:,1]]).max(1)<45)
    # both already have a 3D point: they must be the same place
    pa,pb=node[off[i]+x[:,0]],node[off[j]+x[:,1]]; bo=(pa>=0)&(pb>=0); ga=np.linalg.norm(Xn[pa]-Xn[pb],axis=1); dist=np.linalg.norm(Xn[pa]-ca,axis=1); ok&=~bo|(ga<.02*np.maximum(dist,1))
    if (i,j) in testp: tested.append((ok.mean(),ok.sum())); continue
    if ok.sum()>=15 and ok.mean()>.25: new.append((i,j,x[ok])); cntp+=1
tt2=np.array(tested); say('revisit pairs that fit the solved map:',cntp,'of',len(m['loop']),'| between the videos',sum(vid[i]!=vid[j] for i,j,_ in new),'| held-out pairs: share of matches that fit, median',np.median(tt2[:,0]).round(2),'with 15+',(tt2[:,1]>=15).mean().round(2))
W2=q['ed']+new; a=np.concatenate([off[i]+x[:,0] for i,j,x in W2]); b=np.concatenate([off[j]+x[:,1] for i,j,x in W2]); _,l=connected_components(coo_matrix((np.ones(len(a),np.int8),(a,b)),(off[-1],off[-1])),directed=False); nd=np.unique(np.r_[a,b]); l=l[nd]; im=np.searchsorted(off,nd,'right')-1; o=np.lexsort((im,l)); nd,l,im=nd[o],l[o],im[o]; dup=np.zeros(len(l),bool); s=(l[1:]==l[:-1])&(im[1:]==im[:-1]); dup[1:]|=s; dup[:-1]|=s; nd,l,im=nd[~dup],l[~dup],im[~dup]; _,l,c=np.unique(l,return_inverse=True,return_counts=True); k=(c[l]>=3)&(c[l]<=400); _,l=np.unique(l[k],return_inverse=True); ci,pi,nd=im[k],l,nd[k]; uv=np.concatenate(kp)[nd]; say('tracks',pi.max()+1,'obs',len(ci),'mean length',round(len(ci)/(pi.max()+1),1))
R_,t_,X,I_,a,b,u,K_=rounds(R,t,h,ci,pi,uv,I,ths=((6,10),(3,10),(2,14)),first_fix=False); c,h2=report(R_,t_,h,a)
c0=-np.einsum('nji,nj->ni',R,t); p,qq=c0[h2]-c0[h2].mean(0),c[h2]-c[h2].mean(0); U,S_,V=np.linalg.svd(p.T@qq); Q=U@V; sc=S_.sum()/(p*p).sum(); mv=np.linalg.norm(sc*p@Q-qq,axis=1); say('cameras moved by the second pass: p50/95/max',np.percentile(mv,[50,95,100]).round(3))
np.savez(f'{O}/ba.npz',R=R_.cpu(),t=t_.cpu(),X=X.cpu(),I=I_.cpu(),ci=a.cpu(),pi=b.cpu(),uv=u.cpu(),nd=nd[K_.cpu().numpy()],have=h2,c=c); say('DENSE_DONE')
