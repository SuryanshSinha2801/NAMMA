import os,re,subprocess
from huggingface_hub import HfApi
T=os.environ['HF_TOKEN']; api=HfApi(token=T); u=api.whoami()['name']
for kind,rs in (('dataset',list(api.list_datasets(author=u))),):
    for r in rs:
        try: fs=api.list_repo_files(r.id,repo_type=kind)
        except Exception: continue
        h=[f for f in fs if re.search(r'(compare|before|after|patch|hole|paint|repair|spot_).*\.(png|jpe?g|webp)$',f,re.I)]
        print(r.id.split('/')[1],len(fs),h[:25],flush=True)
