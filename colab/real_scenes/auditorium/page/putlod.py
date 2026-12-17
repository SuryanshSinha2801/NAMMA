import os,sys,json,hashlib
from huggingface_hub import HfApi,hf_hub_download,snapshot_download,CommitOperationAdd
T=os.environ['HF_TOKEN']; api=HfApi(token=T); u=api.whoami()['name']; api2=HfApi(token=os.environ['HF_SPACE_TOKEN']); sp='anasrazy1/namma-tour-5'; F='20261217-1405-86f73892667d7dc0384e'
msg=os.environ['MSG']
if '[putlod' in msg:
    src=msg.split('[putlod ')[1].split(']')[0]
    d=snapshot_download(f'{u}/namma-v3-out',repo_type='dataset',token=T,local_dir='dl',allow_patterns=f'20261217-1530/{src}/*')
    p=f'{d}/20261217-1530/{src}'; assert os.path.exists(p+'/lod-meta.json')
    n=sum(len(f) for _,_,f in os.walk(p)); print(n,'files')
    api2.upload_folder(folder_path=p,path_in_repo=f'{F}/lod/h3',repo_id=sp,repo_type='space',commit_message='Auditorium: best model in streamed chunks, merged levels (not used yet)')
if '[switch]' in msg:
    sha=lambda f:hashlib.sha256(open(f,'rb').read()).hexdigest()
    want={'index.html':'ca3ddf2033d5838f889e806c34287b66ed7a3ecef160ff08758308f69232c632','settings.json':'2074054843bc4bf59859c6059718f8625f356cff5030d04174ae7b87cc294d2e'}
    for k,v in want.items(): assert sha(hf_hub_download(sp,f'{F}/{k}',repo_type='space',token=os.environ['HF_SPACE_TOKEN'],local_dir='chk'))==v,k+' changed by someone else: not touched'
    t=json.load(open(hf_hub_download(sp,f'{F}/tour.json',repo_type='space',token=os.environ['HF_SPACE_TOKEN'],local_dir='chk'))); t['format']='lod'; json.dump(t,open('page1405/tour.json','w'),indent=1)
    ops=[CommitOperationAdd(f'{F}/{f}',f'page1405/{f}') for f in ('index.html','settings.json','tour.json','pois.json')]
    api2.create_commit(sp,ops,commit_message='Auditorium: best model, streamed chunks, no black screens',repo_type='space')
print('head now',api2.space_info(sp).sha)
