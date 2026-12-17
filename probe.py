import os, sys, struct, json, re, requests
from huggingface_hub import hf_hub_url
f=sys.argv[1]; os.makedirs('out',exist_ok=True); u=hf_hub_url('clasher777/Raj',f,repo_type='dataset'); H={'Authorization':'Bearer '+os.environ['VENUE']}
def rd(a,n):
    r=requests.get(u,headers={**H,'Range':f'bytes={a}-{a+n-1}'},timeout=120); r.raise_for_status(); return r.content
size=int(requests.get(u,headers={**H,'Range':'bytes=0-0'},timeout=60).headers['Content-Range'].split('/')[1])
p=0; moov=None
while p<size:
    h=rd(p,16); n,t=struct.unpack('>I4s',h[:8])
    if n==1: n=struct.unpack('>Q',h[8:16])[0]
    if n==0: n=size-p
    if t==b'moov': moov=rd(p,n)
    p+=n
def boxes(b,a,e):
    while a+8<=e:
        n,t=struct.unpack('>I4s',b[a:a+8]); hd=8
        if n==1: n=struct.unpack('>Q',b[a+8:a+16])[0]; hd=16
        if n<hd: return
        yield t,a+hd,a+n; a+=n
def find(b,a,e,path):
    for t,x,y in boxes(b,a,e):
        if t==path[0]:
            if len(path)==1: return x,y
            r=find(b,x,y,path[1:])
            if r: return r
res={}
k=0
for t,a,e in boxes(moov,8,len(moov)):
    if t!=b'trak': continue
    st=find(moov,a,e,[b'mdia',b'minf',b'stbl']); sd=find(moov,*st,[b'stsd']); raw=moov[sd[0]:sd[1]]; idx=k; k+=1
    if raw[12:16]!=b'mebx': continue
    names=sorted(set(x.decode() for x in re.findall(rb'com\.apple\.[\w.\-]+|mdta[\w.\-]+',raw)))
    z=find(moov,*st,[b'stsz']); fix,cnt=struct.unpack('>II',moov[z[0]+4:z[0]+12]); sizes=[fix]*cnt if fix else list(struct.unpack(f'>{cnt}I',moov[z[0]+12:z[0]+12+4*cnt]))
    c=find(moov,*st,[b'co64']); w='Q'
    if not c: c=find(moov,*st,[b'stco']); w='I'
    n=struct.unpack('>I',moov[c[0]+4:c[0]+8])[0]; off=struct.unpack(f'>{n}{w}',moov[c[0]+8:c[0]+8+n*struct.calcsize(w)])
    print('track',idx,'keys',names,'samples',cnt,'sizes',sorted(set(sizes))[:8],'chunks',n,flush=True)
    res[idx]=dict(keys=names,count=cnt,sizes=sizes[:50],stsd=raw.hex(),first=[rd(off[i],256).hex() for i in sorted({0,n//3,n//2,n-1})] if n else [])
json.dump(res,open('out/meta.json','w'))
