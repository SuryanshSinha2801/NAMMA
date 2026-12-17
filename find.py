import os
from huggingface_hub import HfApi,hf_hub_download
T=os.environ['HF_TOKEN']; api=HfApi(token=T); r=api.whoami()['name']+'/namma-v3-out'
for p in ('20261212-2108','20261213-1711'):
    for x in api.list_repo_tree(r,f'{p}/patch',repo_type='dataset'):
        n=x.path; s=getattr(x,'size',0) or 0; print(n,s)
        if s and s<6e6 and n.endswith(('.jpg','.json','.png')): hf_hub_download(r,n,repo_type='dataset',token=T,local_dir='out')
