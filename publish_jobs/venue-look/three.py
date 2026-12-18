import os,sys,json,shutil
sys.path.insert(0,'main/colab/real_scenes/v3'); os.environ['TOUR_KEEP_OTHER']='1'; os.environ['TOUR_SPACE_FROM']='5'
from huggingface_hub import HfApi,snapshot_download
import tour_publish as P
api=HfApi(token=os.environ['HF_TOKEN']); user=api.whoami()['name']; repo=f'{user}/namma-v3-out'; os.makedirs('out',exist_ok=True)
for k,src,run,lens in (('full','20261217-1425','20261217-1530',75),('phone','20261217-1426','20261217-1531',88)):
    d=os.path.join(snapshot_download(repo,repo_type='dataset',allow_patterns=[f'{src}/tour/*',f'{src}/tour/**'],local_dir='dl',token=os.environ['HF_TOKEN']),src,'tour')
    assert os.path.getsize(d+'/settings.json')>1000
    for f in os.listdir('col'):
        if f=='index.html' and k!='full': continue
        shutil.copy('col/'+f,d+'/'+f)
    t=json.load(open(d+'/tour.json')); t['nav']=json.load(open('nav_meta.json')); json.dump(t,open(d+'/tour.json','w'),indent=1)
    q=json.load(open(d+'/settings.json'))
    def lensed(o):
        if isinstance(o,dict):
            for a,b in o.items():
                if a=='fov': o[a]=[lens]*len(b) if isinstance(b,list) else lens
                else: lensed(b)
        elif isinstance(o,list):
            for x in o:
                if isinstance(x,(dict,list)): lensed(x)
    lensed(q); q['cameras']=[{'initial':dict(q['annotations'][1]['camera']['initial'])}]; q['startMode']='default'; json.dump(q,open(d+'/settings.json','w'))
    P.publish(api,user,repo,run,d); api.upload_folder(folder_path=d,path_in_repo=f'{run}/tour',repo_id=repo,repo_type='dataset')
    open('out/'+k,'w').write(open('tour_url.txt').read().strip()); print(k,'published',flush=True)
