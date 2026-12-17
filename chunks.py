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
for n,p in (('l2','30%'),('l3','8%')):
    assert st(f'-g cpu {light} -d {p} {n}.ply')==0
os.makedirs('lod'); assert st(f'{gpu} {full if gpu=='' else ''} {'-l 0' if gpu=='' else ''} {light} -l {1 if gpu=='' else 0} l2.ply -l {2 if gpu=='' else 1} l3.ply -l {3 if gpu=='' else 2} -H 3 -i 1 --lod-chunk-count 16 lod/lod-meta.json')==0
fs=[os.path.join(d,f) for d,_,x in os.walk('lod') for f in x]; say(len(fs),'files',sum(map(os.path.getsize,fs))//10**6,'MB')
api.upload_folder(folder_path='lod',path_in_repo=f'20261217-1530/lod-{osn}',repo_id=repo,repo_type='dataset'); say('stored')
