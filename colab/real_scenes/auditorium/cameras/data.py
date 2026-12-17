# features, scene labels, retrieval, matches.  python data.py OUTDIR [v1|all] [maxtime]
import sys; sys.path.insert(0,'/w'); from match import *; import frames as FR, pickle, torch.nn.functional as TF
BAN=[3,5,19,23,28,30,31,51,53,59,69,75,82,85,110,121,134]   # ADE20K: floor, ceiling, chairs/seats, rugs, stairs, lights = things that repeat in this hall
def labels(names,D,out):
    L=torch.load(out) if os.path.exists(out) else {}; todo=[x for x in names if x not in L]
    if todo:
        from transformers import SegformerForSemanticSegmentation as M
        m=M.from_pretrained('nvidia/segformer-b2-finetuned-ade-512-512').to(dev).half().eval(); mu=torch.tensor([.485,.456,.406],device=dev).view(1,3,1,1); sd=torch.tensor([.229,.224,.225],device=dev).view(1,3,1,1); rd=lambda x:cv2.resize(cv2.imread(f'/w/img/{x}'),(896,512),interpolation=cv2.INTER_AREA)[:,:,::-1].copy()
        with ThreadPoolExecutor(12) as P:
            for a in range(0,len(todo),16):
                b=todo[a:a+16]; g=torch.from_numpy(np.stack(list(P.map(rd,b)))).to(dev).permute(0,3,1,2).float()/255; y=TF.interpolate(m(((g-mu)/sd).half()).logits.float(),(225,400),mode='bilinear').argmax(1)
                for x,s in zip(b,y): k=(D[x][0].to(dev)/4).long(); L[x]=s[k[:,1].clamp(0,224),k[:,0].clamp(0,399)].byte().cpu()
        torch.save(L,out)
    return L
def globald(names,out):
    G=torch.load(out) if os.path.exists(out) else {}; todo=[x for x in names if x not in G]
    if todo:
        m=torch.hub.load('gmberton/MegaLoc','get_trained_model',trust_repo=True).to(dev).eval(); mu=torch.tensor([.485,.456,.406],device=dev).view(1,3,1,1); sd=torch.tensor([.229,.224,.225],device=dev).view(1,3,1,1); rd=lambda x:cv2.resize(cv2.imread(f'/w/img/{x}'),(574,322),interpolation=cv2.INTER_AREA)[:,:,::-1].copy()
        with ThreadPoolExecutor(12) as P:
            for a in range(0,len(todo),32):
                b=todo[a:a+32]; g=torch.from_numpy(np.stack(list(P.map(rd,b)))).to(dev).permute(0,3,1,2).float()/255
                with torch.autocast('cuda',torch.float16): y=m((g-mu)/sd).float()
                for x,s in zip(b,y): G[x]=s.half().cpu()
        torch.save(G,out)
    return G
if __name__=='__main__':
    O=sys.argv[1]; which=sys.argv[2]; tmax=float(sys.argv[3]) if len(sys.argv)>3 else 1e9; os.makedirs(O,exist_ok=True); t0=time.time(); V=[]
    for vi,p in enumerate(FR.VID[:1 if which=='v1' else 2]):
        c=f'/w/gy{vi}.pkl'
        if not os.path.exists(c): pickle.dump(FR.gyro(p),open(c,'wb'))
        V.append(pickle.load(open(c,'rb')))
    names=[]; T=[]; R=[]; vid=[]
    only=set(open(O+"/only.txt").read().split()) if os.path.exists(O+"/only.txt") else None
    for x in sorted(os.listdir("/w/img")):
        if only is not None and x not in only: continue
        v=int(x[1])-1; i=int(x[3:9])
        if v>=len(V) or os.path.getmtime('/w/img/'+x)>time.time()-3: continue
        M,ex,pts,tb=V[v]; t=(pts[i]-pts[0])*tb
        if t<tmax and np.isfinite(M[i]).all(): names.append(x); T.append(t); R.append(M[i]); vid.append(v)
    T,R,vid=np.array(T),np.array(R),np.array(vid); n=len(names); D=features(names,f'{O}/feat.pt'); L=labels(names,D,f'{O}/lab.pt'); G=globald(names,f'{O}/glob.pt'); print(n,'frames; labels+retrieval',round(time.time()-t0),'s; landmark share of points',round(float(np.mean([(~np.isin(L[x].numpy(),BAN)).mean() for x in names])),2),flush=True)
    seq=[(i,i+s) for s in(1,2,3,5,8) for i in range(n-s) if vid[i]==vid[i+s] and T[i+s]-T[i]<8]
    g=torch.stack([G[x] for x in names]).to(dev).float(); z=torch.from_numpy(R[:,2]).to(dev).float(); TT=torch.from_numpy(T).to(dev); vv=torch.from_numpy(vid).to(dev); st=3 if n>3000 else 1; loop=set()
    nl=torch.tensor([float((~np.isin(L[x].numpy(),BAN)).sum()) for x in names],device=dev)
    for i in range(0,n,st):
        s=g@g[i]; same=vv==vv[i]; ok=torch.where(same,((TT-TT[i]).abs()>12)&(z@z[i]>.6),torch.ones_like(same))&(nl>150); s=torch.where(ok,s,torch.full_like(s,-1))
        for grp,k in((same,9),(~same,6)):
            if nl[i]<150 or not grp.any(): continue
            q=torch.where(grp,s,torch.full_like(s,-1)); 
            for _ in range(k):                              # spread over time: one per 2 s
                j=int(q.argmax()); 
                if q[j]<.15: break
                loop.add((min(i,j),max(i,j))); q=torch.where((vv==vv[j])&((TT-TT[j]).abs()<2),torch.full_like(q,-1),q)
    loop=sorted(loop); print('pairs: walk',len(seq),'revisits',len(loop),flush=True); X=Matcher(D); t=time.time(); nm=lambda P:[(names[a],names[b]) for a,b in P]; ms=X.run(nm(seq)); print('walk matched',round(time.time()-t),'s',flush=True); loop.sort(key=lambda p:p[0]); ml=X.run(nm(loop)); print('all matched',round(time.time()-t),'s',flush=True)
    pickle.dump(dict(names=names,T=T,R=R,vid=vid,seq=seq,ms=ms,loop=loop,ml=ml),open(f'{O}/match.pkl','wb')); print('DATA_DONE',round(time.time()-t0),'s')
