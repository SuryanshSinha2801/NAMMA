# solved cameras -> training folder: even brightness/colour, PINHOLE model, points.   python export.py OUTDIR MAXBLUR
import sys; sys.path.insert(0,'/w'); from refine import *; import pycolmap, shutil
mb=float(sys.argv[2]); z=dict(np.load(f'{O}/ba.npz')); tt_=lambda k:torch.as_tensor(z[k],device=dev); I=tt_('I'); I[:,1:3]=0; gi=tt_('ci'); gv=torch.as_tensor(vid,device=dev)[gi]
un,p=tt_('pi').unique(return_inverse=True); R_,t_,X,I,e=ba(tt_('R'),tt_('t'),tt_('X')[un],I,gi,p,gv,tt_('uv'),iters=25,scale=.7,lens=(1,0,0,0,0),cg=200); say('pinhole refine: median px',float(e.median()),'focal',I[:,0].tolist()); k=e<2.5; ci,p=gi[k],p[k]; nd=z['nd'][k.cpu().numpy()]; h=z['have']
# brightness: log linear colour of a point = its own colour + one gain per frame and channel
C=np.concatenate(col)[nd][:,::1]/255.; C=np.where(C<=.04045,C/12.92,((C+.055)/1.055)**2.4); good=((C>.01)&(C<.75)).all(1); ok=torch.as_tensor(good,device=dev); lc=torch.as_tensor(np.log(np.clip(C,1e-4,1)),device=dev)[ok]; a,b=ci[ok],p[ok]; N=len(X); g=torch.zeros(n,3,device=dev,dtype=D); w=torch.ones(len(a),device=dev,dtype=D)
add=lambda i,m,v:torch.zeros((m,)+v.shape[1:],device=dev,dtype=D).index_add_(0,i,v)
for it in range(300):
    al=add(b,N,(lc-g[a])*w[:,None])/add(b,N,w).clamp(min=1e-9)[:,None]; r=lc-al[b]; g=add(a,n,r*w[:,None])/(add(a,n,w)+2)[:,None]; g=g-g[torch.as_tensor(h,device=dev)].mean(0); w=1/(1+((lc-al[b]-g[a])/.15).pow(2).sum(1))
res=lambda g:float((lc-add(b,N,(lc-g[a])*w[:,None]).div(add(b,N,w).clamp(min=1e-9)[:,None])[b]-g[a]).abs().median()); g=g.cpu().numpy(); say('gain per frame, stops p5/50/95 (R,G,B):',(np.percentile(g[h],[5,50,95],axis=0)/np.log(2)).round(2).tolist(),'colour mismatch before/after',round(res(torch.zeros(n,3,device=dev,dtype=D)),3),round(res(torch.as_tensor(g,device=dev)),3))
fz=np.load('/w/frames.npz') if os.path.exists('/w/frames.npz') else None; ob=np.bincount(ci.cpu().numpy(),minlength=n)
import frames as FR; bl=np.zeros(n)
for v in range(int(vid.max())+1):
    M,ex,pts,tb=pickle.load(open(f'/w/gy{v}.pkl','rb')); _,B,_=FR.pick(M,ex,pts,tb); bl[vid==v]=[B[int(x[3:9])] for x,q in zip(names,vid) if q==v]
use=h&(ob>=40)&(bl<=mb); say('frames',int(h.sum()),'-> used',int(use.sum()),'(blur limit',mb,'px)')
ds=f'{O}/ds'; shutil.rmtree(ds,ignore_errors=True); os.makedirs(f'{ds}/images'); os.makedirs(f'{ds}/sparse/0')
def wr(i):
    cv2.setNumThreads(1); im=cv2.imread(f'/w/img/{names[i]}'); x=np.arange(256)/255.; l=np.where(x<=.04045,x/12.92,((x+.055)/1.055)**2.4); o=np.zeros_like(im)
    for c in range(3): y=l*np.exp(-g[i,2-c]); y=np.where(y>.8,.8+.2*np.tanh((y-.8)/.2),y); y=np.where(y<=.0031308,12.92*y,1.055*np.clip(y,0,None)**(1/2.4)-.055); o[:,:,c]=cv2.LUT(im[:,:,c],np.clip(y*255+.5,0,255).astype(np.uint8))
    cv2.imwrite(f'{ds}/images/{names[i]}',o,[1,96])
with Pool(10) as P: P.map(wr,np.where(use)[0],chunksize=16)
rec=pycolmap.Reconstruction()
for v in range(len(I)): rec.add_camera_with_trivial_rig(pycolmap.Camera(model='PINHOLE',width=1600,height=900,params=[float(I[v,0]),float(I[v,0]),799.5+.5,449.5+.5],camera_id=v+1))
cn,pn,uv_=ci.cpu().numpy(),p.cpu().numpy(),np.concatenate(kp)[nd]; keep=use[cn]; cn,pn,uv_=cn[keep],pn[keep],uv_[keep]; o=np.argsort(cn,kind='stable'); cn,pn,uv_=cn[o],pn[o],uv_[o]; st=np.searchsorted(cn,np.arange(n+1)); R,t,Xn=R_.cpu().numpy(),t_.cpu().numpy(),X.cpu().numpy(); al=np.exp(al.cpu().numpy()); rgb=np.clip(np.where(al<=.0031308,12.92*al,1.055*al**(1/2.4)-.055)*255,0,255).astype(np.uint8)
for i in np.where(use)[0]: rec.add_image_with_trivial_frame(pycolmap.Image(name=names[i],camera_id=int(vid[i])+1,image_id=int(i)+1,points2D=pycolmap.Point2DList([pycolmap.Point2D(u+.5) for u in uv_[st[i]:st[i+1]]])),pycolmap.Rigid3d(pycolmap.Rotation3d(R[i]),t[i]))
o2=np.argsort(pn,kind='stable'); L=np.bincount(pn,minlength=N); s2=np.r_[0,np.cumsum(L)]; m=0
for q in np.where(L>=3)[0]:
    T_=pycolmap.Track(); [T_.add_element(int(cn[r])+1,int(r-st[cn[r]])) for r in o2[s2[q]:s2[q+1]]]; rec.add_point3D(Xn[q],T_,rgb[q]); m+=1
rec.write(f'{ds}/sparse/0'); say('EXPORT_DONE images',len(rec.images),'points',m)
