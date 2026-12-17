import os,sys,json,time,requests
sys.path.insert(0,'main/colab/real_scenes/v3'); os.environ['TOUR_KEEP_OTHER']='1'; os.environ['TOUR_SPACE_FROM']='5'
from huggingface_hub import HfApi,snapshot_download
api=HfApi(token=os.environ['HF_TOKEN']); user=api.whoami()['name']; repo=f'{user}/namma-v3-out'; SRC='20261217-1350'; RUN='20261217-1405'
d=snapshot_download(repo,repo_type='dataset',allow_patterns=[f'{SRC}/tour/**'],local_dir='p',token=api.token)+f'/{SRC}/tour'
s=json.load(open(d+'/settings.json')); p=s['postEffectSettings']
p['sharpness']=dict(enabled=True,amount=.85); p['grading']=dict(enabled=True,brightness=1.02,contrast=1.1,saturation=1.02,tint=[1,1,1]); p['vignette']=dict(enabled=True,intensity=.12,inner=.5,outer=1.1,curvature=.5); json.dump(s,open(d+'/settings.json','w'))
h=open(d+'/index.html').read(); assert h.count('</body>')==1
js='''<script>/* venue look: vibrance, haze removal, shadows; follows the viewer's own grading switch */
setInterval(function(){var f=window.nammaCF,c=f&&f.colorEnhance;if(!c||!f.grading||f.grading.enabled===c.enabled)return;
Object.assign(c,{enabled:f.grading.enabled,vibrance:.14,dehaze:.15,shadows:.06,highlights:-.12});f.update();if(window.viewer&&viewer.app)viewer.app.renderNextFrame=true;},400);</script>
'''
open(d+'/index.html','w').write(h.replace('</body>',js+'</body>'))
import tour_publish as P; P.publish(api,user,repo,RUN,d); api.upload_folder(folder_path=d,path_in_repo=f'{RUN}/tour',repo_id=repo,repo_type='dataset')
os.makedirs('out',exist_ok=True); u=open('tour_url.txt').read().strip(); open('out/url','w').write(u)
for k in range(20):
    r=requests.get(u,timeout=60); q=requests.head(u.replace('index.html','scene.compressed.ply'),allow_redirects=True,timeout=60)
    if r.ok and q.ok: break
    time.sleep(10)
print('page',r.status_code,'scene',q.status_code); assert r.ok and q.ok
