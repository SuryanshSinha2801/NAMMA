import torch, numpy as np, cv2, os, sys, time, glob
from concurrent.futures import ThreadPoolExecutor
from lightglue import ALIKED, LightGlue
torch.set_grad_enabled(False); dev='cuda'
F=1688*1600/3840; CX,CY=799.5,449.5
def features(names,out,n=2048):
    """names -> dict name: kpts (N,2) float32 px, desc half, col uint8 (mean colour around the point)"""
    D=torch.load(out) if os.path.exists(out) else {}; todo=[x for x in names if x not in D]; ex=ALIKED(max_num_keypoints=n,detection_threshold=.05).eval().to(dev); t=time.time()
    rd=lambda x:(x,cv2.imread(f'/w/img/{x}'))
    with ThreadPoolExecutor(12) as P:
        for a in range(0,len(todo),64):
            for x,im in P.map(rd,todo[a:a+64]):
                if im is None: continue
                g=torch.from_numpy(im[:,:,::-1].copy()).to(dev).permute(2,0,1)[None].float()/255
                f=ex({'image':g}); o_=f['keypoint_scores'][0].argsort(descending=True); f['descriptors']=f['descriptors'][:,o_]; k=f['keypoints'][0][o_]; k=(k+1)/2*torch.tensor([1599.,899.],device=dev) if k.abs().max()<=1.01 else k
                bl=torch.nn.functional.avg_pool2d(g,9,1,4); q=k.round().long(); c=(bl[0,:,q[:,1].clamp(0,899),q[:,0].clamp(0,1599)].T*255).byte()
                D[x]=(k.cpu().float(),f['descriptors'][0].half().cpu(),c.cpu())
    torch.save(D,out); print('features',len(D),round(time.time()-t),'s',flush=True); return D
class Matcher:
    def __init__(s,D,conf=.1):
        s.D=D; s.m=LightGlue(features='aliked',depth_confidence=-1,width_confidence=-1,filter_threshold=conf,flash=True).eval().to(dev); s.size=torch.tensor([[1600.,900.]],device=dev); s.c={}
    def g(s,x):
        if x not in s.c:
            if len(s.c)>6000: s.c.clear()
            k,d,_=s.D[x]; s.c[x]=(k.to(dev),d.to(dev))
        return s.c[x]
    def run(s,pairs,bs=48):
        """grouped by point count (cut to a multiple of 128, weakest points first), so that everything runs in full batches"""
        out=[None]*len(pairs); gr={}
        for q,(x,y) in enumerate(pairs):
            a,b=len(s.D[x][0]),len(s.D[y][0])
            if min(a,b)<64: out[q]=np.zeros((0,2),np.int32); continue
            gr.setdefault((a//128*128 or 64,b//128*128 or 64),[]).append(q)
        pend=[]
        for (na,nb),Q in gr.items():
            for k in range(0,len(Q),bs):
                b=Q[k:k+bs]; A=[s.g(pairs[q][0]) for q in b]; B=[s.g(pairs[q][1]) for q in b]; st=lambda Z,i,n:torch.stack([z[i][:n] for z in Z]); z=s.size.expand(len(b),2)
                with torch.autocast('cuda',torch.float16): r=s.m({'image0':dict(keypoints=st(A,0,na),descriptors=st(A,1,na).float(),image_size=z),'image1':dict(keypoints=st(B,0,nb),descriptors=st(B,1,nb).float(),image_size=z)})
                for q,m in zip(b,r['matches0'].cpu().numpy()): i=np.where(m>=0)[0]; out[q]=np.stack([i,m[i]],1).astype(np.int32)
        return out
