import os,hashlib
from huggingface_hub import HfApi,hf_hub_download,CommitOperationAdd
T=os.environ['HF_SPACE_TOKEN']; api=HfApi(token=T)
for f,sp,F,h in (('a','anasrazy1/namma-tour-5','20261217-1405-86f73892667d7dc0384e','c6f5d2e6b70a88903d210168af2992edcdabd21395fb3c6fe94090c448311f56'),('b','anasrazy1/namma-tour-3','20261215-1911-4c26ef911c6c6d837237','3c3767728df75362e9b52f05d9b63044996d633ca3005ce1d8c98f0c3941ada9')):
    p=hf_hub_download(sp,f'{F}/index.html',repo_type='space',token=T,local_dir='chk'+f); was=hashlib.sha256(open(p,'rb').read()).hexdigest()
    print(sp,'before',api.space_info(sp).sha)
    if was!=h: print('changed by someone else: not touched',was); continue
    api.create_commit(sp,[CommitOperationAdd(f'{F}/index.html',f'low/{f}.html')],commit_message='Phones: light setup (fewer splats, smaller picture, grainy drawing, steps down by itself)',repo_type='space'); print('after',api.space_info(sp).sha)
