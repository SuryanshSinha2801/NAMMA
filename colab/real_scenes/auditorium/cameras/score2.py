import sys,torch,numpy as np; from plyfile import PlyData; from gsplat import rasterization; from fused_bilagrid import color_correct
import os; DS=sys.argv[1]
N=open(''+DS+'/images.npy.txt').read().split(); A=np.load(''+DS+'/images.npy',mmap_mode='r'); T=open(''+DS+'/test.txt').read().split(); st=set((open(DS+'/stretch.txt').read().split() if os.path.exists(DS+'/stretch.txt') else []))
import sys as _; sys.path.insert(0,'/w/repo/colab/real_scenes/final'); import thin_model
c,im,_p=thin_model.read_model(''+DS+'/sparse/0'); Q={v['name']:v for v in im.values()}
for ply in sys.argv[2:]:
    v=PlyData.read(ply)['vertex'].data; f=lambda n:torch.tensor(np.stack([v[x] for x in n],1),device='cuda'); X=f('xyz'); q=f([f'rot_{i}' for i in range(4)]); s=f([f'scale_{i}' for i in range(3)]).exp(); o=torch.sigmoid(f(['opacity']))[:,0]; sh=torch.cat([f([f'f_dc_{i}' for i in range(3)])[:,None],f([f'f_rest_{i}' for i in range(45)]).view(-1,3,15).mT],1); r=[]
    for n in T:
        e=Q[n]; w,x,y,z,*t=e['qt']; M=torch.eye(4); M[:3,:3]=torch.tensor([[1-2*y*y-2*z*z,2*x*y-2*w*z,2*z*x+2*w*y],[2*x*y+2*w*z,1-2*x*x-2*z*z,2*y*z-2*w*x],[2*z*x-2*w*y,2*y*z+2*w*x,1-2*x*x-2*y*y]]); M[:3,3]=torch.tensor(t); p=c[e['cam']][3]; K=torch.tensor([[p[0],0,p[2]],[0,p[1],p[3]],[0,0,1.]])
        with torch.no_grad(): a,_,_=rasterization(X,q,s,o,sh,M[None].cuda(),K[None].cuda().float(),1600,900,sh_degree=3); a=a.clamp(0,1); g=torch.tensor(np.array(A[N.index(n)]),device='cuda')[None]/255.; cc=color_correct(a,g); P=lambda u:float(-10*torch.log10(((u-g)**2).mean())); h=lambda u:torch.nn.functional.avg_pool2d(u.permute(0,3,1,2),2); r.append((P(a),P(cc),n in st,float(-10*torch.log10(((h(cc)-h(g))**2).mean()))))
    r=np.array(r); d=float((s.max(1)[0]<5e-4).float().mean()); print(ply,len(X),'tiny share',round(d,3),'plain',r[:,0].mean().round(2),'colour-matched',r[:,1].mean().round(2),'| single frames plain',r[r[:,2]==0,0].mean().round(2),'matched',r[r[:,2]==0,1].mean().round(2),'| matched at half size 800x450, all',r[:,3].mean().round(2),'single',r[r[:,2]==0,3].mean().round(2),'best matched',r[:,1].max().round(1))
