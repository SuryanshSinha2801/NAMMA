"""17 Dec 2026: the hall tour and the auditorium tour joined at their double doors. Replaces index.html and pois.json of the two published
tours, nothing else, same links. Stops before any change when a live page is not the one the change was made and tested on."""
import hashlib, json, os
from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download
api = HfApi(token=os.environ['HF_SPACE_TOKEN']); user = api.whoami()['name']
T = {'hall': (f'{user}/namma-tour-3', '20261215-1911-', '4c26', 'f3e716dc53464dc8a867ee87158a02619aebbf5414d0d81a8d43198ea6c35fed', '6ef81272feb17686a77e06fa8f2579b936c425de95b366e6dcf0297dd740a5cc'), 'auditorium': (f'{user}/namma-tour-4', '20261217-1320-', '13ba', '6d0fd1e39da26ebd17d7953be038e077146a233cf3570c390f10f4ff54cb7c7b', None)}
sha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest(); to, url, undo = {}, {}, {}
for t, (sp, run, mark, page, places) in T.items():
    f = [x.path for x in api.list_repo_tree(sp, repo_type='space') if x.path.startswith(run + mark)]; assert len(f) == 1, (t, 'folder not found'); to[t] = f[0]
    url['{' + t.upper() + '}'] = f"https://{sp.replace('/', '-')}.static.hf.space/{f[0]}/"; undo[t] = api.repo_info(sp, repo_type='space').sha
    assert sha(hf_hub_download(sp, f'{f[0]}/index.html', repo_type='space')) == page, (t, 'the live page has changed: make the change again on the new one')
    if places: assert sha(hf_hub_download(sp, f'{f[0]}/pois.json', repo_type='space')) == places, (t, 'the live places have changed')
    else: assert not api.file_exists(sp, f'{f[0]}/pois.json', repo_type='space'), (t, 'this tour has places now')
for t in ('auditorium', 'hall'):
    s = open(f'{t}/pois.json', encoding='utf-8').read()
    for k, v in url.items(): s = s.replace(k, v)
    assert '{HALL}' not in s and '{AUDITORIUM}' not in s and len(json.loads(s)['pois']) >= 2
    api.create_commit(T[t][0], [CommitOperationAdd(f'{to[t]}/index.html', open(f'{t}/index.html', 'rb').read()), CommitOperationAdd(f'{to[t]}/pois.json', s.encode())],
        commit_message='Doors: the hall and the auditorium joined', repo_type='space'); print(t, 'published; Space commit before it:', undo[t][:10], flush=True)
