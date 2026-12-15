import json, os
from collections import defaultdict
from huggingface_hub import HfApi
V = os.path.dirname(os.path.abspath(__file__)); cfg = json.load(open(f'{V}/ARTIFIX.json')); api = HfApi(token=os.environ['HF_TOKEN']); user = api.whoami()['name']; repo = f'{user}/namma-v3-out'
n, s = defaultdict(int), defaultdict(int)
for x in api.list_repo_tree(repo, path_in_repo=cfg['run'], repo_type='dataset', recursive=True):
    if getattr(x, 'size', None) is None: continue
    k = x.path if x.path.count('/') <= 2 and not x.path.split('/')[1].startswith('tour') else '/'.join(x.path.split('/')[:2]) + '/*'
    n[k] += 1; s[k] += x.size
for k in sorted(n): print(k, n[k], f'{s[k] / 1e6:.1f} MB')
