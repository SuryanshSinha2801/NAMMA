import os,hashlib
from huggingface_hub import HfApi,hf_hub_download,CommitOperationAdd
T=os.environ['HF_SPACE_TOKEN']; api=HfApi(token=T)
for f,sp,F,h in (('a','anasrazy1/namma-tour-5','20261217-1405-86f73892667d7dc0384e','20432b80831487be90b605779ec0a517b4f86b4cc3d78e1d96726794f58b37c9'),('b','anasrazy1/namma-tour-3','20261215-1911-4c26ef911c6c6d837237','504c9ba93e5b639063a62ef358b7f68c46301a26b14090c0eca27161c40ed149')):
    p=hf_hub_download(sp,f'{F}/index.html',repo_type='space',token=T,local_dir='chk'+f); was=hashlib.sha256(open(p,'rb').read()).hexdigest()
    print(sp,'before',api.space_info(sp).sha)
    if was!=h: print('changed by someone else: not touched',was); continue
    api.create_commit(sp,[CommitOperationAdd(f'{F}/index.html',f'low/{f}.html')],commit_message='Phones: light setup (fewer splats, smaller picture, grainy drawing, steps down by itself)',repo_type='space'); print('after',api.space_info(sp).sha)
