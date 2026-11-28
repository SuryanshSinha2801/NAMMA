"""Copy a published NAMMA tour (a folder of a public Hugging Face static Space) and give its page the current code.

Same steps as tour_publish.py's 'head' (page only) update: the viewer start options (make_tour.head), the overlay with the floor
plan, spots, search, places and 3D help cards (make_tour.overlay), the patched viewer script (make_tour.patch_js) and the on-site
AR page (make_tour.ar_page). The model, floor plan, spots, collision and AR map files are copied unchanged.

  python scripts/copy_tour.py <owner/space> <tour folder> <out dir>
  e.g. python scripts/copy_tour.py anasrazy/namma-tour-2 20261116-2207-1870a44c643c7a1c193e out/tour
"""
import os, re, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'colab', 'real_scenes', 'final'))


def fetch(space, folder, out):
    """The tour's files from the public Space (no token needed), into out/."""
    from huggingface_hub import snapshot_download
    tmp = out + '.dl'
    d = snapshot_download(space, repo_type='space', allow_patterns=[f'{folder}/*', f'{folder}/**'], local_dir=tmp)
    src = os.path.join(d, folder)
    assert os.path.isfile(os.path.join(src, 'index.html')), f'{space}/{folder}: no index.html (not a tour folder?)'
    shutil.rmtree(out, ignore_errors=True); shutil.copytree(src, out)
    shutil.rmtree(tmp, ignore_errors=True)
    return out


def update_page(tour):
    """tour_publish.py 'head', page only: current start options, overlay, viewer patch and AR page. Returns what changed."""
    import make_tour
    rd = lambda p: open(p, encoding='utf-8').read()
    wr = lambda p, s: open(p, 'w', encoding='utf-8', newline='').write(s)
    h = rd(f'{tour}/index.html'); b = re.search(r'q\.set\("budget","(\d+)"\)', h)
    js = rd(f'{tour}/index.js'); assert len(js) > 100000, f'viewer index.js looks wrong ({len(js)} bytes)'
    fmt = 'lod' if os.path.isdir(f'{tour}/lod') else 'sog'
    h = make_tour.head(h, fmt, int(b.group(1)) if b else 4, make_tour.viewer_levels(js))
    if os.path.exists(f'{tour}/overlay.json'): h = make_tour.overlay(h)
    assert 'nm-hcard' in h, 'the new page code (help cards) did not go in'
    wr(f'{tour}/index.js', make_tour.patch_js(js)); assert os.path.getsize(f'{tour}/index.js') > 100000
    wr(f'{tour}/index.html', h)
    arp = make_tour.ar_page()
    if arp and os.path.exists(f'{tour}/ar_map.bin'): wr(f'{tour}/ar.html', arp)
    return dict(format=fmt, budget=int(b.group(1)) if b else 4, files=len(os.listdir(tour)))


def set_agent(tour, url):
    """agent.json: where the page's assistant finds its relay (agent_relay/). No url: no assistant on this tour."""
    import json
    p = os.path.join(tour, 'agent.json')
    if url: json.dump({'url': url.rstrip('/')}, open(p, 'w', encoding='utf-8')); return url
    if os.path.exists(p): os.remove(p)
    return None


if __name__ == '__main__':
    space, folder, out = sys.argv[1:4]
    print('copied:', fetch(space, folder, out), flush=True)
    print('page updated:', update_page(out), flush=True)
    print('assistant relay:', set_agent(out, sys.argv[4] if len(sys.argv) > 4 else ''), flush=True)
