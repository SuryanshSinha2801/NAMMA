# render the .ply at filmed cameras and at cameras moved away from them
import sys,torch,numpy as np,cv2; from plyfile import PlyData; from gsplat import rasterization
ply,out=sys.argv[1:3]; v=PlyData.read(ply)['vertex'].data; f=lambda n:torch.tensor(np.stack([v[x] for x in n],1),device='cuda')
X=f('xyz'); q=f([f'rot_{i}' for i in range(4)]); s=f([f'scale_{i}' for i in range(3)]).exp(); o=torch.sigmoid(f(['opacity']))[:,0]; dc=f([f'f_dc_{i}' for i in range(3)]); nr=sum(n.startswith('f_rest') for n in v.dtype.names)//3; sh=torch.cat([dc[:,None],f([f'f_rest_{i}' for i in range(3*nr)]).view(-1,3,nr).mT],1); deg=int((nr+1)**.5)-1
print('splats',len(X),'opacity pct 5/25/50/75/95',torch.quantile(o[::7],torch.tensor([.05,.25,.5,.75,.95],device='cuda')).cpu().numpy().round(3),'scale max pct 50/95/99/99.9',np.percentile(s.max(1)[0].cpu().numpy(),[50,95,99,99.9]).round(3),'smallest',np.percentile(s.min(1)[0].cpu().numpy(),[1,50]).round(5))
z=np.load('/w/run1/ba.npz'); R,t=z['R'],z['t']; names=open('/w/b/only_names.txt').read().split(); K=torch.tensor([[701.,0,800],[0,701,450],[0,0,1]],device='cuda')
up=-R[z['have']][:,1].mean(0); up/=np.linalg.norm(up); rows=[]
for n in sys.argv[3:]:
    i=names.index(n); c=-R[i].T@t[i]; r=R[i]; ims=[]
    for lab,dc_,yaw in (('filmed',np.zeros(3),0),('right 0.15',r[0]*.15,0),('up 0.3',up*.3,0),('turn 25',np.zeros(3),25),('right .3 up .2 turn 15',r[0]*.3+up*.2,15)):
        a=np.radians(yaw); Y=np.array([[np.cos(a),0,-np.sin(a)],[0,1,0],[np.sin(a),0,np.cos(a)]]); Rn=Y@r; M=np.eye(4); M[:3,:3]=Rn; M[:3,3]=-Rn@(c+dc_)
        with torch.no_grad(): im,_,_=rasterization(X,q,s,o,sh,torch.tensor(M,device='cuda',dtype=torch.float32)[None],K[None],1600,900,sh_degree=deg,packed=True)
        ims.append(cv2.putText(cv2.resize((im[0].clamp(0,1)*255).byte().cpu().numpy()[:,:,::-1].copy(),(640,360),interpolation=3),lab,(8,30),0,.8,(0,0,255),2))
    rows.append(np.hstack(ims))
cv2.imwrite(out,np.vstack(rows),[1,85])
