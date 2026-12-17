import os,hashlib
from huggingface_hub import HfApi,hf_hub_download,CommitOperationAdd
T=os.environ['HF_SPACE_TOKEN']; api=HfApi(token=T)
for f,sp,F,h in (('a','anasrazy1/namma-tour-5','20261217-1405-86f73892667d7dc0384e','91f3e3603807fded8ba0dcd8c8a452411cae6f425be0217e6a26cdeee189c841'),('b','anasrazy1/namma-tour-3','20261215-1911-4c26ef911c6c6d837237','a113525fdcd1955c3cdb9f6503426b75ca275dcfe50844520f69c04f4c82ffd9')):
    p=hf_hub_download(sp,f'{F}/index.html',repo_type='space',token=T,local_dir='chk'+f); was=hashlib.sha256(open(p,'rb').read()).hexdigest()
    print(sp,'before',api.space_info(sp).sha)
    if was!=h: print('changed by someone else: not touched',was); continue
    api.create_commit(sp,[CommitOperationAdd(f'{F}/index.html',f'low/{f}.html')],commit_message='Phones: sharp and fast setup (full size and 1.4 M splats at rest, smaller picture only while moving)',repo_type='space'); print('after',api.space_info(sp).sha)
