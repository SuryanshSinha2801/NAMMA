"""A published tour on this laptop in seconds, with the page code of the checkout, for trying page changes without publishing.
Only the small files are fetched (page, viewer script, settings, floor plan, collision, thumbnails: a few MB); the model stays
on the Space and the page is pointed at it there. Then: python -m http.server in <out>, and scripts/site_look/cdp.mjs.
  python scripts/site_look/local_tour.py <owner/space> <tour folder or ''> <out dir> [--max-mb 6]"""
import json, os, re, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..')); sys.path.insert(0, os.path.join(HERE, '..', '..', 'colab', 'real_scenes', 'final'))


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'namma-local-tour'}), timeout=120) as r: return r.read()


def tree(space, folder):
    out, todo = [], [folder]
    while todo:
        d = todo.pop(); u = f'https://huggingface.co/api/spaces/{space}/tree/main' + (f'/{d}' if d else '')
        for e in json.loads(get(u)):
            if e['type'] == 'directory':
                if os.path.basename(e['path']) not in ('lod', 'find', 'editor') and (folder or not re.match(r'\d{8}-', e['path'])): todo.append(e['path'])
            else: out.append((e['path'], int(e.get('size') or 0)))
    return out


def fetch(space, folder, out, max_mb=6.0):
    base = f'https://huggingface.co/spaces/{space}/resolve/main/'; pre = f'{folder}/' if folder else ''; big = []
    for path, size in tree(space, folder):
        rel = path[len(pre):]
        if size > max_mb * 1e6 or rel.endswith(('.ply', '.sog', '.bin', '.f16')): big.append(rel); continue
        dst = os.path.join(out, rel); os.makedirs(os.path.dirname(dst) or '.', exist_ok=True); open(dst, 'wb').write(get(base + path))
    return base + pre, big


def point_at_remote(out, remote):
    """The model (and its lighter copy) are loaded from the Space; everything else from here."""
    p = os.path.join(out, 'index.html'); h = open(p, encoding='utf-8').read()
    a = h.index('id="sse-bootstrap">') + len('id="sse-bootstrap">'); c = h.index('</script>', a); j = json.loads(h[a:c])
    for k in ('contentUrl', 'liteUrl'):
        if j.get(k) and not str(j[k]).startswith('http'): j[k] = remote + str(j[k]).lstrip('./').split('?')[0]
    open(p, 'w', encoding='utf-8', newline='').write(h[:a] + '\n' + json.dumps(j) + '\n        ' + h[c:]); return j


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]; space, folder, out = args[0], args[1].strip('/'), args[2]
    mb = float(next((sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == '--max-mb'), 6))
    os.makedirs(out, exist_ok=True); remote, big = fetch(space, folder, out, mb); print('fetched into', out, '; left on the Space:', big)
    import copy_tour
    print('page updated:', copy_tour.update_page(out)); print('model from:', {k: v for k, v in point_at_remote(out, remote).items() if k.endswith('Url')})
