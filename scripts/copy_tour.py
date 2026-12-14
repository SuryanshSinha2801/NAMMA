"""Copy a published NAMMA tour (a folder of a public Hugging Face static Space) and give its page the current code.

Same steps as tour_publish.py's 'head' (page only) update: the viewer start options (make_tour.head), the overlay with the floor
plan, spots, search, places and 3D help cards (make_tour.overlay), the patched viewer script (make_tour.patch_js) and the on-site
AR page (make_tour.ar_page). The model, floor plan, spots, collision and AR map files are copied unchanged.

  python scripts/copy_tour.py <owner/space> <tour folder> <out dir>
  e.g. python scripts/copy_tour.py anasrazy/namma-tour-2 20261116-2207-1870a44c643c7a1c193e out/tour
"""
import json, os, re, shutil, sys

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
    h = make_tour.head(h, fmt, int(b.group(1)) if b else 4, make_tour.viewer_levels(js), make_tour.poster_of(tour))
    if os.path.exists(f'{tour}/overlay.json'): h = make_tour.overlay(h)
    assert 'nm-hcard' in h, 'the new page code (help cards) did not go in'
    wr(f'{tour}/index.js', make_tour.patch_js(js)); assert os.path.getsize(f'{tour}/index.js') > 100000
    if os.environ.get('TOUR_MINIFY', '1') != '0' and not os.environ.get('NAMMA_LOCAL'): make_tour.minify_js(f'{tour}/index.js')
    make_tour.gzip_js(tour)
    make_tour.copy_avatar(tour)
    wr(f'{tour}/index.html', h)
    arp = make_tour.ar_page()
    if arp: wr(f'{tour}/ar.html', arp)                                # the two-tap page needs no AR map (10 Dec)
    return dict(format=fmt, budget=int(b.group(1)) if b else 4, files=len(os.listdir(tour)))


def make_thin(tour, pct, st=os.environ.get('SPLAT_TRANSFORM', 'npx --yes @playcanvas/splat-transform@3.10.3'), name='scene.compressed.ply'):
    """Keep pct % of the splats (splat-transform's adaptive decimation: it removes where it costs the least error), in place.
    Owner, 29 Nov: the 27 Nov switch room (1,271,612 splats) ran at ~11 fps in Chrome on their laptop (Intel Iris Xe), the
    16 Nov build (518,523) did not lag. 40 % = 508,645 splats, 30 MB; at the same camera pose it renders within 34.0 dB of the
    full model, and the cable tray stays free of needles. Decimating needs a plain .ply out, so two steps."""
    import subprocess, tempfile
    src = os.path.join(tour, 'scene.compressed.ply'); assert os.path.exists(src), f'{tour}: no scene.compressed.ply'
    dst = os.path.join(tour, name); tmp = os.path.join(tempfile.mkdtemp(prefix='thin'), 'thin.ply')
    subprocess.run(f'{st} -w -g cpu "{src}" --decimate-adaptive {pct}% "{tmp}"', shell=True, check=True)
    subprocess.run(f'{st} -w -g cpu "{tmp}" -H 3 "{dst}"', shell=True, check=True)
    shutil.rmtree(os.path.dirname(tmp), ignore_errors=True)
    with open(dst, 'rb') as f: head = f.read(4096).decode('latin-1')
    n = int(re.search(r'element vertex (\d+)', head).group(1)); return n


def make_lite(tour, pct, st=os.environ.get('SPLAT_TRANSFORM', 'npx --yes @playcanvas/splat-transform@3.10.3')):
    """A lighter copy of the model for phones and weak devices: scene-lite.compressed.ply with pct % of the splats of the FULL model
    (so run it before make_thin), and its address as "liteUrl" in the page's bootstrap; make_tour.MODEL_PICK serves it to them.
    Switch room, 29 Nov, same-pose PSNR against the full model: 25 % = 317,903 splats, 19 MB, 31.8-35.0 dB (40 %: 34.1-37.6 dB;
    15 %: 29.7-32.6 dB and visibly softer labels). Fps on the owner's laptop GPU at 1920 x 1080: 85.5 against 64.5 for 40 %."""
    n = make_thin(tour, pct, st, name='scene-lite.compressed.ply')
    p = os.path.join(tour, 'index.html'); h = open(p, encoding='utf-8').read()
    a = h.index('id="sse-bootstrap">') + len('id="sse-bootstrap">'); c = h.index('</script>', a); j = json.loads(h[a:c])
    j['liteUrl'] = './scene-lite.compressed.ply'
    open(p, 'w', encoding='utf-8', newline='').write(h[:a] + '\n' + json.dumps(j) + '\n        ' + h[c:])
    return n


def make_lod(tour, st=os.environ.get('SPLAT_TRANSFORM', 'npx --yes @playcanvas/splat-transform@3.10.3'), levels='30,10,3'):
    """Streamed level-of-detail (make_tour.build's 'lod' recipe) from the tour's single scene file: full model + uniformly
    decimated copies (30 %, 10 %, 3 %) packed as lod/lod-meta.json, which viewer 1.42+ streams, drawing full detail only near
    the camera. The page's contentUrl is pointed at it and scene.compressed.ply leaves the folder. Measured 29 Nov on the 27 Nov
    switch room: 1,271,612 / 381,484 / 127,161 / 38,148 splats, 47 MB in 85 files (the single file was 77.9 MB)."""
    import subprocess, tempfile
    src = os.path.join(tour, 'scene.compressed.ply'); meta = os.path.join(tour, 'lod', 'lod-meta.json')
    if not os.path.exists(meta):
        assert os.path.exists(src), f'{tour}: no scene.compressed.ply to make levels from'
        tmp = tempfile.mkdtemp(prefix='lod'); parts = [f'"{src}" -l 0']
        for k, pct in enumerate(x for x in levels.split(',') if x):
            out = os.path.join(tmp, f'lod{k + 1}.ply')
            subprocess.run(f'{st} -w -g cpu "{src}" -d {pct}% "{out}"', shell=True, check=True); parts.append(f'"{out}" -l {k + 1}')
        shutil.rmtree(os.path.join(tour, 'lod'), ignore_errors=True); os.makedirs(os.path.join(tour, 'lod'))
        subprocess.run(f'{st} -w -g cpu ' + ' '.join(parts) + f' -H 3 -i 1 --lod-chunk-count 16 "{meta}"', shell=True, check=True)
        shutil.rmtree(tmp, ignore_errors=True)
    assert os.path.exists(meta) and len(os.listdir(os.path.dirname(meta))) > 1, 'streamed LOD not written'
    p = os.path.join(tour, 'index.html'); h = open(p, encoding='utf-8').read()
    h2 = re.sub(r'("contentUrl"\s*:\s*")[^"]*(")', r'\1./lod/lod-meta.json\2', h, count=1)
    assert '"contentUrl": "./lod/lod-meta.json"' in h2 or '"contentUrl":"./lod/lod-meta.json"' in h2, 'contentUrl not found in the page'
    open(p, 'w', encoding='utf-8', newline='').write(h2)
    if os.path.exists(src): os.remove(src)
    return json.load(open(meta, encoding='utf-8')).get('counts')


def drop_objects(tour):
    """Remove the automatic object layer (objects3d.py): its numbered markers in settings.json, its cards and search entries in
    overlay.json, and objects/*.jpg. Only the filmed spots stay as markers; the visitor's own places (pois.json) are untouched.
    29 Nov, owner: "it is spotting 12 spots i want it back to six ... it is saying cabinets to bunch of space". The 27 Nov switch
    room carried 6 such objects next to its 6 spots; checked against their photos, 5 of 6 labels were wrong (two vertical cable
    trays called "metal panel" and "computer tower", a "To PSMB" sticker read as "psmb", the control panels called "cabinet", an
    enclosure called "cabinet"), and their boxes are ~10 cm slices, so the markers float in front of the walls. The object layer
    was stopped on 27 Oct (owner: "i never asked u for object detection")."""
    ov = os.path.join(tour, 'overlay.json'); st = os.path.join(tour, 'settings.json')
    o = json.load(open(ov, encoding='utf-8')); spots = [sp.get('title') for sp in o.get('spots', [])]
    n_obj = len(o.get('objects') or []); o.pop('objects', None)
    json.dump(o, open(ov, 'w', encoding='utf-8'), ensure_ascii=False)
    s = json.load(open(st, encoding='utf-8')); before = len(s.get('annotations') or [])
    keep = [a for a in (s.get('annotations') or []) if a.get('title') in spots]
    assert len(keep) == len(spots), f'spot markers not found in settings.json ({len(keep)} of {len(spots)})'
    s['annotations'] = keep; json.dump(s, open(st, 'w', encoding='utf-8'), ensure_ascii=False)
    shutil.rmtree(os.path.join(tour, 'objects'), ignore_errors=True)
    return dict(objects_removed=n_obj, markers=f'{before} -> {len(keep)}')


def set_agent(tour, url):
    """agent.json: where the page's assistant finds its relay (agent_relay/). No url: no assistant on this tour."""
    import json
    p = os.path.join(tour, 'agent.json')
    if url: json.dump({'url': url.rstrip('/')}, open(p, 'w', encoding='utf-8')); return url
    if os.path.exists(p): os.remove(p)
    return None


if __name__ == '__main__':
    lod = '--lod' in sys.argv; opt = lambda k: next((a.split('=', 1)[1] for a in sys.argv if a.startswith(f'--{k}=')), '')
    thin, lite = opt('thin'), opt('lite'); no_objects = '--no-objects' in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    space, folder, out = args[:3]
    print('copied:', fetch(space, folder, out), flush=True)
    if no_objects: print('automatic objects:', drop_objects(out), flush=True)
    if lite: print(f'lite model {lite} %:', make_lite(out, lite), 'splats', flush=True)   # from the full model, so before thinning
    if thin: print(f'thinned to {thin} %:', make_thin(out, thin), 'splats', flush=True)
    if lod: print('streamed LOD levels:', make_lod(out), flush=True)      # before update_page: it picks the start options by format
    print('page updated:', update_page(out), flush=True)
    if not os.path.exists(os.path.join(out, 'pois_ai.json')):            # optional; its 404 showed as an error in the browser console
        json.dump({'version': 1, 'pois': []}, open(os.path.join(out, 'pois_ai.json'), 'w', encoding='utf-8'))
    print('assistant relay:', set_agent(out, args[3] if len(args) > 3 else ''), flush=True)
