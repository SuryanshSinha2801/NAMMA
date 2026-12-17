"""17 Dec 2026: the hall's double doors lead to the sharper auditorium tour (run 20261217-1405), and that tour gets its exit buttons. Auditorium:
index.html + pois.json; hall: pois.json only (two links). Same links, nothing deleted. Stops before any change when a live file is not the tested one."""
import hashlib, json, os
from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download
api = HfApi(token=os.environ['HF_SPACE_TOKEN']); user = api.whoami()['name']; sha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()
T = {'auditorium': (f'{user}/namma-tour-5', '20261217-1405-86f7', {'index.html': '35d3afad13313309594900569b99a7a3ec46e40200f5496b60a734a1ccea01e3', 'pois.json': None}),
     'hall': (f'{user}/namma-tour-3', '20261215-1911-4c26', {'pois.json': 'ab007991d81a9a0fceeb96a551e69af7ed582344a5dc7255a476d944e5a0be01'})}
to, url, head = {}, {}, {}
for t, (sp, run, was) in T.items():
    f = [x.path for x in api.list_repo_tree(sp, repo_type='space') if x.path.startswith(run)]; assert len(f) == 1, (t, 'folder not found'); to[t] = f[0]
    url['{' + t.upper() + '}'] = f"https://{sp.replace('/', '-')}.static.hf.space/{f[0]}/"; head[t] = api.repo_info(sp, repo_type='space').sha
    for n, h in was.items():
        if h: assert sha(hf_hub_download(sp, f'{f[0]}/{n}', repo_type='space', revision=head[t])) == h, (t, n, 'has changed on the live tour: start again from the new one')
        else: assert not api.file_exists(sp, f'{f[0]}/{n}', repo_type='space'), (t, n, 'exists now')
for t in ('auditorium', 'hall'):
    sp, _, was = T[t]; ops = []
    for n in was:
        b = open(f'{t}/{n}', 'rb').read()
        if n == 'pois.json':
            s = b.decode('utf-8')
            for k, v in url.items(): s = s.replace(k, v)
            assert '{HALL}' not in s and '{AUDITORIUM}' not in s and len(json.loads(s)['pois']) >= 2; b = s.encode('utf-8')
        ops.append(CommitOperationAdd(f'{to[t]}/{n}', b))
    api.create_commit(sp, ops, commit_message='Doors: the hall and the sharper auditorium joined', repo_type='space', parent_commit=head[t]); print(t, 'published; Space commit before it:', head[t][:10], flush=True)
