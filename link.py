import os,requests
from huggingface_hub import hf_hub_url
o=[]
for f in ('IMG_5305.MOV','IMG_5306.MOV'):
    r=requests.head(hf_hub_url('clasher777/Raj',f,repo_type='dataset'),headers={'Authorization':'Bearer '+os.environ['VENUE']},allow_redirects=False,timeout=60); u=r.headers.get('Location',''); assert u.startswith('http') and '/api/' not in u.split('?')[0][:40], r.status_code
    print(f,'link ok',len(u)); o.append(u)
os.makedirs('out',exist_ok=True); open('out/links','w').write('\n'.join(o))
