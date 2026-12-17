import os,sys,hashlib,tarfile,requests
sys.path.insert(0,'main/colab/real_scenes/v3'); os.environ['TOUR_KEEP_OTHER']='1'
B='http://ssh9.vast.ai:20523/'+os.environ['SRC']+'/'; RUN=os.environ['RUN']
def get(f,h):
    s=hashlib.sha256()
    with requests.get(B+f,stream=True,timeout=120) as r, open(f,'wb') as o:
        r.raise_for_status()
        for b in r.iter_content(1<<20): o.write(b); s.update(b)
    assert s.hexdigest()==h,'checksum'; print(f,'ok',os.path.getsize(f),flush=True)
from huggingface_hub import HfApi
api=HfApi(token=os.environ['HF_TOKEN']); user=api.whoami()['name']; repo=f'{user}/namma-v3-out'
if os.environ.get('SAVE'):
    get('save.tar',os.environ['SAVE']); tarfile.open('save.tar').extractall('save',filter='data'); api.upload_folder(folder_path='save',path_in_repo=f'{RUN}/full',repo_id=repo,repo_type='dataset'); print('model saved'); sys.exit()
get('tour.tar',os.environ['TOUR']); tarfile.open('tour.tar').extractall('t',filter='data')
import tour_publish as P; P.publish(api,user,repo,RUN,'t/tour'); api.upload_folder(folder_path='t/tour',path_in_repo=f'{RUN}/tour',repo_id=repo,repo_type='dataset'); os.makedirs('out',exist_ok=True); u=open('tour_url.txt').read().strip(); open('out/url','w').write(u)
import time
for k in range(20):
    r=requests.get(u,timeout=60); s=requests.head(u.replace('index.html','scene.compressed.ply'),allow_redirects=True,timeout=60)
    if r.ok and s.ok: break
    time.sleep(15)
print('page',r.status_code,'scene',s.status_code,s.headers.get('content-length'))
