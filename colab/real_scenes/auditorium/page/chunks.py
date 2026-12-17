import os,subprocess,time,json
from huggingface_hub import HfApi,hf_hub_download
t0=time.time(); say=lambda *a:print(f'[{time.time()-t0:6.0f}s]',*a,flush=True)
api=HfApi(token=os.environ['HF_TOKEN']); repo=api.whoami()['name']+'/namma-v3-out'; osn=os.environ['OSN']
g=lambda r:hf_hub_download(repo,f'{r}/tour/scene.compressed.ply',repo_type='dataset',token=os.environ['HF_TOKEN'],local_dir='dl')
full,light=g('20261217-1530'),g('20261217-1531'); say('models here',os.path.getsize(full)//10**6,os.path.getsize(light)//10**6,'MB')
def st(a):
    say('run',a[:150]); r=subprocess.run('splat-transform -w '+a+' 2>&1 | tr "\\r" "\\n" | grep -v "^$" | tail -8; exit ${PIPESTATUS[0]}',shell=True,executable='/bin/bash'); say('exit',r.returncode); return r.returncode
st('--list-gpus'); gpu='-g cpu'
if osn.startswith('mac'): gpu=''
# a quick try first: the graphics chip must really work
if gpu=='' and st(f'{light} -d 2% try.ply') : raise SystemExit('no')
if gpu=='' and st(f'try.ply -H 3 -i 1 try.sog'): say('graphics chip does not work here, stopping: the Linux job goes on'); raise SystemExit(1)
sh=os.environ['SH']; a=full if sh=='3' else light
assert st(f'-g cpu {full} -H {sh} l0.ply')==0
if sh=='3':
    for n,p in (('l1','30%'),('l2','8%'),('l3','2.5%')): assert st(f'-g cpu {"l0.ply" if n=="l1" else "l1.ply"} -d {dict(l1="30%",l2="28%",l3="8%")[n]} {n}.ply')==0
else:
    assert st(f'-g cpu {light} -H 2 l1.ply')==0
    for n,p in (('l2','30%'),('l3','8%')): assert st(f'-g cpu l1.ply -d {p} {n}.ply')==0
os.makedirs('lod'); assert st(f'l0.ply -l 0 l1.ply -l 1 l2.ply -l 2 l3.ply -l 3 -H {sh} -i 4 --lod-chunk-count 64 lod/lod-meta.json')==0
osn=f'sh{sh}'
fs=[os.path.join(d,f) for d,_,x in os.walk('lod') for f in x]; say(len(fs),'files',sum(map(os.path.getsize,fs))//10**6,'MB')
api.upload_folder(folder_path='lod',path_in_repo=f'20261217-1530/lod-{osn}',repo_id=repo,repo_type='dataset'); say('stored')
