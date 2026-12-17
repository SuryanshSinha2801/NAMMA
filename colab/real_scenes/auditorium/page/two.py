import os,sys,json,time,hashlib,tarfile,shutil,requests
sys.path.insert(0,'main/colab/real_scenes/v3'); os.environ['TOUR_KEEP_OTHER']='1'; os.environ['TOUR_SPACE_FROM']='5'
from huggingface_hub import HfApi
import tour_publish as P
api=HfApi(token=os.environ['HF_TOKEN']); user=api.whoami()['name']; repo=f'{user}/namma-v3-out'; J=json.load(open('two.json')); os.makedirs('out',exist_ok=True); L=J['look']
for k,j in J['tours'].items():
    s=hashlib.sha256()
    with requests.get(J['src']+j['file'],stream=True,timeout=120) as r, open('x.tar','wb') as o:
        r.raise_for_status()
        for b in r.iter_content(1<<20): o.write(b); s.update(b)
    assert s.hexdigest()==j['sha'],'checksum'; shutil.rmtree('x',ignore_errors=True); tarfile.open('x.tar').extractall('x',filter='data'); d='x/tour'
    q=json.load(open(d+'/settings.json')); p=q['postEffectSettings']; p['sharpness']=dict(enabled=True,amount=L['sharp']); p['grading']=dict(enabled=True,brightness=L['bright'],contrast=L['contrast'],saturation=L['sat'],tint=[1,1,1]); json.dump(q,open(d+'/settings.json','w'))
    P.publish(api,user,repo,j['run'],d); api.upload_folder(folder_path=d,path_in_repo=f"{j['run']}/tour",repo_id=repo,repo_type='dataset')
    if os.path.exists('x/model.ply'): api.upload_file(path_or_fileobj='x/model.ply',path_in_repo=f"{j['run']}/full/model.ply",repo_id=repo,repo_type='dataset')
    u=open('tour_url.txt').read().strip(); open('out/'+k,'w').write(u); print(k,'published',flush=True)
