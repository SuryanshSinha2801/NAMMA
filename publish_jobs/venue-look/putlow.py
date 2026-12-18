import os,hashlib
from huggingface_hub import HfApi,hf_hub_download,CommitOperationAdd
T=os.environ['HF_SPACE_TOKEN']; api=HfApi(token=T)
for f,sp,F,h in (('a','anasrazy1/namma-tour-5','20261217-1405-86f73892667d7dc0384e','16d160c1abeb64b53cbdc0affe19e89e0053958514690eb2159a95e0f07e9288'),('b','anasrazy1/namma-tour-3','20261215-1911-4c26ef911c6c6d837237','a4db1f137241bcf8dd2a1fe4d0052869e03f01195b27795befea60a6037e6ae3')):
    p=hf_hub_download(sp,f'{F}/index.html',repo_type='space',token=T,local_dir='chk'+f); was=hashlib.sha256(open(p,'rb').read()).hexdigest()
    print(sp,'before',api.space_info(sp).sha)
    if was!=h: print('changed by someone else: not touched',was); continue
    api.create_commit(sp,[CommitOperationAdd(f'{F}/index.html',f'low/{f}.html')],commit_message='Phones: Fast off is for this visit only, so the next visit starts fast again',repo_type='space'); print('after',api.space_info(sp).sha)
