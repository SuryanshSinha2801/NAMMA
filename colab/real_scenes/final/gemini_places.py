"""Places found automatically with Gemini (11 Dec, owner: "use more apis gemini ... we will use everything that can improve us").

  frames   about 40 filmed frames, evenly spaced along the walk (the run's own frames; held-out frames included, they are real)
  name     each frame goes to Gemini with one question: every thing a visitor might look for (doors, exits, signs, boards,
           equipment, furniture), each with a box, and the text of any sign. Gemini's documented box format: box_2d =
           [ymin, xmin, ymax, xmax], 0 to 1000 (ai.google.dev, image understanding)
  lift     a box becomes a point in the room: rays from the filmed camera through the middle of the box hit the tour's collision
           mesh (room metres, the same mesh routes are planned on); the median hit is the place
  agree    a place counts only when two different frames put the same name within 0.6 m (the rule ai_find.agree applies to the
           open-vocabulary search: one view can be a reflection or a wrong box). Same name in two spots = two places
  out      <tour>/pois_ai.json, the file the page already loads as places "found by AI" (poi_overlay.js), with a crop of the best
           view in <tour>/find/. The admin page removes or moves any of them like any other place.

What it is not: proof that every name is right. The page labels these places "found by AI" and an admin checks them; the
pipeline's earlier automatic names (Qwen2.5-VL-3B) were wrong on 5 of 6 places of the switch room, which is why names stay
reviewable. Privacy: the frames are sent to Google; on the free tier Google may use them to improve its products.

Needs: GEMINI_API_KEY (a GitHub secret), <run>/cams_room.npz (make_tour.plan writes it), <tour>/collision.glb.
  python gemini_places.py <run dir> <tour dir> [frames=40]"""
import base64, io, json, os, re, sys, time, urllib.error, urllib.request
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ai_find import agree, slug

MODELS = [m.strip() for m in os.environ.get('GEMINI_MODEL', 'gemini-3.8-flash,gemini-3.6-flash,gemini-3-flash-preview,gemini-2.5-flash').split(',') if m.strip()]
API = os.environ.get('GEMINI_BASE', 'https://generativelanguage.googleapis.com')
ASK = ('This is one frame of a walk through an indoor space. List every distinct thing a visitor might want to find or be '
       'guided to: doors, exits, staircases, lifts, signs, notice boards, whiteboards, screens, projectors, desks, podiums, '
       'counters, seating areas, electrical panels and switchboards, fire extinguishers, first-aid boxes, water points, bins, '
       'machines and equipment. Skip walls, floor, ceiling, lights and anything cut off at the frame edge. Use short common '
       'names ("fire extinguisher", "door", "notice board"). If a sign or label has readable text, put the exact text in '
       '"text". Return JSON only: a list of {"label": str, "box_2d": [ymin, xmin, ymax, xmax] (0-1000), "text": str or ""}.')
SKIP = {'wall', 'floor', 'ceiling', 'light', 'lights', 'lamp', 'window frame', 'room', 'object', 'thing', 'person', 'people'}


def say(*a): print('[gemini places]', *a, flush=True)


def norm(label):
    """One name per kind of thing: lower case, no punctuation, simple plural folded ('doors' -> 'door')."""
    s = re.sub(r'[^a-z0-9 ]+', ' ', str(label).lower()).strip(); s = re.sub(r'\s+', ' ', s)
    if len(s) > 3 and s.endswith('es') and s[:-2].endswith(('ch', 'sh', 'x', 's')): s = s[:-2]
    elif len(s) > 3 and s.endswith('s') and not s.endswith('ss'): s = s[:-1]
    return s


def parse(text):
    """Gemini's answer -> clean items. Anything malformed is dropped, never raised."""
    try: data = json.loads(re.sub(r'^```(?:json)?|```$', '', str(text).strip(), flags=re.M))
    except Exception: return []
    if isinstance(data, dict): data = data.get('items') or data.get('objects') or []
    out = []
    for d in data if isinstance(data, list) else []:
        try:
            lab = norm(d.get('label', '')); b = [float(x) for x in d.get('box_2d', [])]
            if not lab or lab in SKIP or len(b) != 4: continue
            y0, x0, y1, x1 = [min(1000.0, max(0.0, v)) for v in b]
            if y1 - y0 < 8 or x1 - x0 < 8: continue                                             # a box under 0.8 % of the frame: noise
            out.append(dict(label=lab, box=(x0, y0, x1, y1), text=str(d.get('text') or '').strip()[:60]))
        except Exception: continue
    return out


def ask(jpeg, key, models=None, post=None, tries=3):
    """One frame to Gemini; the first model that answers is kept for the rest of the run (MODELS order). Returns (items, model)."""
    models = list(models or MODELS); body = json.dumps(dict(contents=[dict(parts=[dict(inline_data=dict(mime_type='image/jpeg', data=base64.b64encode(jpeg).decode())), dict(text=ASK)])],
                                                       generationConfig=dict(responseMimeType='application/json', temperature=0))).encode()
    post = post or _post
    for m in models:
        for k in range(tries):
            code, txt = post(f'{API}/v1beta/models/{m}:generateContent', body, key)
            if code == 200:
                try: return parse(json.loads(txt)['candidates'][0]['content']['parts'][0]['text']), m
                except Exception: return [], m
            if code in (404, 400): break                                                       # this model name is gone: the next one
            time.sleep(min(30, 4 * (k + 1)))                                                   # 429 / 5xx: wait, try again
    return [], None


def _post(url, body, key):
    rq = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/json', 'x-goog-api-key': key})
    try:
        with urllib.request.urlopen(rq, timeout=90) as r: return r.status, r.read().decode()
    except urllib.error.HTTPError as e: return e.code, e.read().decode(errors='ignore')
    except Exception as e: return 0, str(e)


def rays(box, K, size, rot, n=3):
    """Directions (room frame) of n x n rays through the middle half of a 0-1000 box; OpenCV camera (x right, y down, z ahead)."""
    W, H = size; x0, y0, x1, y1 = box; cx, cy = (x0 + x1) / 2000 * W, (y0 + y1) / 2000 * H
    hw, hh = (x1 - x0) / 4000 * W, (y1 - y0) / 4000 * H; K = np.asarray(K, float)
    us = [cx] if n == 1 else np.linspace(cx - hw, cx + hw, n); vs = [cy] if n == 1 else np.linspace(cy - hh, cy + hh, n)
    d = np.array([[(u - K[0, 2]) / K[0, 0], (v - K[1, 2]) / K[1, 1], 1.0] for v in vs for u in us])
    d = d @ np.asarray(rot, float).T; return d / np.linalg.norm(d, axis=1, keepdims=True)


def hits(tri, origin, dirs, eps=1e-9):
    """Distance along each ray to the first triangle it meets (inf: none). Moller-Trumbore in numpy, so no ray library is
    needed on the runner (trimesh's own ray casting wants rtree or embree). tri [F, 3, 3] room metres."""
    v0, e1, e2 = tri[:, 0], tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]; o = np.asarray(origin, float); out = np.full(len(dirs), np.inf)
    for k, d in enumerate(np.asarray(dirs, float)):
        p = np.cross(d, e2); det = (e1 * p).sum(1); ok = np.abs(det) > eps; inv = np.where(ok, 1.0 / np.where(ok, det, 1), 0)
        s = o - v0; u = (s * p).sum(1) * inv; q = np.cross(s, e1); v = (q * d).sum(1) * inv; t = (q * e2).sum(1) * inv
        good = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-4)
        if good.any(): out[k] = t[good].min()
    return out


def lift(mesh, origin, dirs, far=25.0):
    """Median first hit of the rays on the mesh (room metres), along the middle ray; None when fewer than half of them hit."""
    tri = mesh if isinstance(mesh, np.ndarray) else np.asarray(mesh.triangles, float)
    t = hits(tri, origin, dirs); ok = t < far
    if ok.sum() * 2 < len(dirs): return None
    c = np.asarray(dirs, float)[len(dirs) // 2]
    return (np.asarray(origin, float) + float(np.median(t[ok])) * c).tolist()


def pick(n_frames, k):
    return sorted(set(np.linspace(0, n_frames - 1, min(k, n_frames)).round().astype(int).tolist()))


def places(cands, radius=0.6, min_frames=2):
    """Candidates {label, text, pos, frame, box, score} -> places: per name, groups that two frames agree on (ai_find.agree)."""
    by = {}
    for c in cands: by.setdefault(c['label'], []).append(c)
    out = []
    for lab, cs in by.items():
        ok = [g for g in agree(cs, radius=radius, min_frames=min_frames) if g['ok']]
        for k, g in enumerate(ok):
            texts = [m['text'] for m in g['members'] if m['text']]; text = max(set(texts), key=texts.count) if texts else ''
            if text and lab in ('sign', 'door sign', 'room sign', 'label', 'nameplate', 'plaque', 'notice'): name = text[:40]
            elif text and len(text) <= 30: name = f'{lab} ({text})'                            # "door (Room 204)"
            else: name = lab
            name = name[:1].upper() + name[1:]
            if len(ok) > 1 and name.lower() == lab: name += f' {k + 1}'
            best = max(g['members'], key=lambda m: (m['score'], -m['frame']))
            out.append(dict(name=name, label=lab, text=text, pos=[round(float(x), 3) for x in g['pos']], frames=g['frames'], best=best,
                            confidence='high' if len(g['frames']) >= 3 else 'medium'))
    return sorted(out, key=lambda p: (-len(p['frames']), p['name']))


def main(run, tour, k=40, key=None, post=None, say=say):
    key = key or os.environ.get('GEMINI_API_KEY')
    if not key: say('no GEMINI_API_KEY: skipped'); return None
    import trimesh
    from PIL import Image
    cams = np.load(f'{run}/cams_room.npz', allow_pickle=False); mesh = np.asarray(trimesh.load(f'{tour}/collision.glb', force='mesh').triangles, float)
    pos, rot, K, size, imgs = cams['pos'], cams['rot'], cams['K'], [int(x) for x in cams['size']], [str(x) for x in cams['images']]
    t0 = time.time(); cands, used, asked = [], None, 0
    def jpeg(i):
        sm = Image.open(imgs[i]).convert('RGB'); sm.thumbnail((1280, 1280)); b = io.BytesIO(); sm.save(b, 'JPEG', quality=88); return b.getvalue()
    todo = [i for i in pick(len(imgs), k) if os.path.exists(imgs[i])]; got = {}
    if todo:                                   # the first frame finds a model that answers; the rest go 6 at a time (run 6, 11 Dec:
        got[todo[0]] = ask(jpeg(todo[0]), key, None, post); used = got[todo[0]][1]   # 40 frames one by one took 30 minutes)
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(int(os.environ.get('GEMINI_PARALLEL', 6))) as ex:
            for i, r in zip(todo[1:], ex.map(lambda i: ask(jpeg(i), key, [used] if used else None, post), todo[1:])): got[i] = r
    for i in todo:
        items, m = got[i]; asked += 1; used = used or m
        for it in items:
            p = lift(mesh, pos[i], rays(it['box'], K, size, rot[i]))
            if p is None: continue
            area = (it['box'][2] - it['box'][0]) * (it['box'][3] - it['box'][1]) / 1e6
            cands.append(dict(label=it['label'], text=it['text'], pos=p, frame=i, box=it['box'], score=min(area, 0.25) + 0.01))
    found = places(cands)
    os.makedirs(f'{tour}/find', exist_ok=True); pois = []
    prev = json.load(open(f'{tour}/pois_ai.json')) if os.path.exists(f'{tour}/pois_ai.json') else dict(pois=[])
    taken = {p.get('id') for p in prev.get('pois', [])}
    for p in found:
        pid = 'gm-' + slug(p['name'])
        if pid in taken: continue
        taken.add(pid); b = p['best']; im = Image.open(imgs[b['frame']]).convert('RGB'); W, H = im.size; x0, y0, x1, y1 = b['box']
        pad = 0.15; bx = (max(0, (x0 / 1000 - pad * (x1 - x0) / 1000) * W), max(0, (y0 / 1000 - pad * (y1 - y0) / 1000) * H),
                         min(W, (x1 / 1000 + pad * (x1 - x0) / 1000) * W), min(H, (y1 / 1000 + pad * (y1 - y0) / 1000) * H))
        th = im.crop(tuple(int(v) for v in bx)); th.thumbnail((320, 320)); thumb = f'find/{pid}.jpg'; th.save(f'{tour}/{thumb}', quality=86)
        pois.append(dict(id=pid, name=p['name'], query=p['label'], pos=p['pos'], confidence=p['confidence'], frames=p['frames'],
                         seen_as=p['label'], text=p['text'], thumb=thumb, source='ai', review=False))
    out = dict(prev, pois=prev.get('pois', []) + pois, gemini=dict(model=used, frames_asked=asked, candidates=len(cands), places=len(pois),
                                                                   minutes=round((time.time() - t0) / 60, 1)))
    json.dump(out, open(f'{tour}/pois_ai.json', 'w'), indent=1)
    say(f'{len(pois)} places from {asked} frames ({len(cands)} sightings) with {used}:', [(p['name'], p['confidence'], len(p['frames'])) for p in pois])
    return out


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], *(int(x) for x in sys.argv[3:4]))
