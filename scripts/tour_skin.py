"""Interface v2 for a published tour page, without rebuilding the tour (colab/real_scenes/final/ui_skin.css + ui_skin.js).
The block goes in just before </body>, between <!--nm2--> and <!--/nm2-->; running it again replaces it. Publishing keeps the
page as it was before the first v2 block as index.v1.html beside it (once), so the old page can be put back.
  python scripts/tour_skin.py local   <index.html>                      add / renew the block in a local file
  python scripts/tour_skin.py publish <owner/space> <folder> <token file> download, add / renew, upload (and the backup)
  python scripts/tour_skin.py restore <owner/space> <folder> <token file> put index.v1.html back as index.html"""
import os, re, sys

FINAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'colab', 'real_scenes', 'final')
A, B = '<!--nm2-->', '<!--/nm2-->'


def block():
    rd = lambda f: open(os.path.join(FINAL, f), encoding='utf-8').read()
    return f'{A}<style id="nm2-css">\n{rd("ui_skin.css")}</style>\n<script>\n{rd("ui_skin.js")}</script>{B}'


# fixes to code already in published pages (each old text is gone once applied, so running again changes nothing)
FIXES = [
    # 14 Dec, owner: cinematic focus off by default; only the visitor's Settings choice turns it on (poi_overlay.js, same change)
    ("{ const KEY = 'nammaFocus', q = new URLSearchParams(location.search), coarse = matchMedia('(pointer: coarse)').matches;\n"
     "  let on = q.get('focus') === '1'; try { if (!q.has('focus')) on = localStorage.getItem(KEY) === '1'; } catch (e) {}",
     "{ const KEY = 'nammaFocus2', q = new URLSearchParams(location.search), coarse = matchMedia('(pointer: coarse)').matches;\n"
     "  let on = false; try { on = q.get('focus') !== '0' && localStorage.getItem(KEY) === '1'; } catch (e) {}"),
]


def apply(html):
    for old, new in FIXES: html = html.replace(old, new)
    html = re.sub(re.escape(A) + '.*?' + re.escape(B) + r'\n?', '', html, flags=re.S)
    i = html.rfind('</body>')
    if i < 0: raise SystemExit('no </body> in the page')
    return html[:i] + block() + '\n' + html[i:]


def _api(token_file):
    from huggingface_hub import HfApi
    return HfApi(token=open(token_file, encoding='utf-8').read().strip())


def publish(space, folder, token_file):
    import urllib.request
    api = _api(token_file); base = f'https://huggingface.co/spaces/{space}/resolve/main/{folder}/'
    get = lambda f: urllib.request.urlopen(urllib.request.Request(base + f, headers={'Cache-Control': 'no-cache'}), timeout=120).read().decode('utf-8')
    html = get('index.html'); files = set(api.list_repo_files(space, repo_type='space'))
    ops = []
    from huggingface_hub import CommitOperationAdd
    if f'{folder}/index.v1.html' not in files:
        old = re.sub(re.escape(A) + '.*?' + re.escape(B), '', html, flags=re.S)
        ops.append(CommitOperationAdd(f'{folder}/index.v1.html', old.encode('utf-8')))
    new = apply(html); ops.append(CommitOperationAdd(f'{folder}/index.html', new.encode('utf-8')))
    c = api.create_commit(space, operations=ops, repo_type='space', commit_message='Tour page: interface v2')
    print('published', len(new), 'bytes;', 'backup written' if len(ops) > 1 else 'backup already there', c.oid[:10])


def restore(space, folder, token_file):
    import urllib.request
    from huggingface_hub import CommitOperationAdd
    api = _api(token_file); old = urllib.request.urlopen(f'https://huggingface.co/spaces/{space}/resolve/main/{folder}/index.v1.html', timeout=120).read()
    api.create_commit(space, operations=[CommitOperationAdd(f'{folder}/index.html', old)], repo_type='space', commit_message='Tour page: back to v1')
    print('restored')


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'local':
        p = sys.argv[2]; h = apply(open(p, encoding='utf-8').read()); open(p, 'w', encoding='utf-8', newline='').write(h); print('ok', len(h))
    elif cmd == 'publish': publish(*sys.argv[2:5])
    elif cmd == 'restore': restore(*sys.argv[2:5])
    else: raise SystemExit(__doc__)
