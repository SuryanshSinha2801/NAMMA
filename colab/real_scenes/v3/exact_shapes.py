"""A tour's walls, things and wrong pins as measured by hand: v3/shapes/<run>.json, put into a tour folder before its collision
and route grid are built. PUBLISH.json: "env": {"TOUR_SHAPES": "1"}, "collision": true, "floorplan": false (the floor plan step
would draw its own walls again).

Why: the walls found by the pipeline are right for most rooms, and wrong where a room has glass, stairs and corridors: the hall of
15 Dec had routes round the outside of the building and through the ends of its counter (289 m2 "walkable" in a room of 87)."""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))


def room_metres(j):
    """Shapes written in the room's own axes (`axes` = its two directions in room metres, 17 Dec) -> in room metres (x, z)."""
    if not j.get('axes'): return j
    (a, b), (c, d) = j['axes']; f = lambda p: [round(p[0] * a + p[1] * c, 4), round(p[0] * b + p[1] * d, 4)]; seg = lambda s: f(s[:2]) + f(s[2:])
    j = dict(j, border=[dict(x, side=seg(x['side'])) for x in j['border']])
    for k in ('objects', 'steps', 'ceiling'): j[k] = [dict(o, poly=[f(p) for p in o['poly']], **({'line': seg(o['line'])} if o.get('line') else {})) for o in j.get(k, [])]
    return j


def floor_grid(w, box, res=0.05):
    """The measured floor as shapes.json `floor` (make_tour.floor_levels' form): the collision map measures body height from it."""
    import sys; sys.path.insert(0, os.path.join(HERE, '..', 'final')); import navgrid, numpy as np
    box = navgrid.grown(box, w); x, z = np.arange(box[0], box[3], res), np.arange(box[2], box[5], res); X, Z = np.meshgrid(x + res / 2, z + res / 2, indexing='ij')
    return dict(x0=float(box[0]), z0=float(box[2]), res=res, h=np.round(navgrid.floor_under(w, np.c_[X.ravel(), Z.ravel()]).reshape(X.shape), 2).tolist())


def apply(tour, run, say=print, path=None):
    """-> the names of the files it changed in the tour folder, or [] when this run has no shapes."""
    path = path or os.path.join(HERE, 'shapes', run.replace('/', '_') + '.json')
    if not os.path.exists(path): return []
    j = room_metres(json.load(open(path, encoding='utf-8'))); B = j['border']; sides = [b['side'] for b in B]
    for a, b in zip(sides, sides[1:] + sides[:1]): assert a[2:] == b[:2], f'the border is not closed at {a[2:]}'
    wp = f'{tour}/walls.json'; old = json.load(open(wp)) if os.path.exists(wp) else {}; things = [dict(o) for o in j['objects']]
    w = dict(height=j['height'], box=old['box'], walls=[b['side'] for b in B if b['kind'] == 'wall'], open=[b['side'] for b in B if b['kind'] != 'wall'],
             outline=[s[:2] for s in sides], yaw=old.get('yaw', 0), source='measured', bound=sides, shapes=[], area_m2=j['area_m2'], own=len(sides), exact=True, objects=things, steps=j.get('steps', []), ceiling=j.get('ceiling', []))
    w.update({k: j[k] for k in ('body', 'pad', 'levels') if j.get(k) is not None})         # a hall of tiers (17 Dec): a thinner walker, walls given by their faces
    json.dump(w, open(wp, 'w')); done = ['walls.json']
    json.dump(dict(objects=things, **({'floor': floor_grid(w, old['box'])} if j.get('levels') else {})), open(f'{tour}/shapes.json', 'w')); done.append('shapes.json')
    pp = f'{tour}/pois_ai.json'
    if (j.get('places') or j.get('add')) and os.path.exists(pp):
        p = json.load(open(pp, encoding='utf-8')); n = 0
        for q in p.get('pois', []):
            if q.get('id') in j.get('places', {}): q.update(j['places'][q['id']]); n += 1
        ids = {q.get('id') for q in p['pois']}; p['pois'] += [q for q in j.get('add', []) if q['id'] not in ids]
        json.dump(p, open(pp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); done.append('pois_ai.json'); say('pins put where the thing is:', n)
    say(f"measured shapes: {len(sides)} sides, {len(things)} things, {j['area_m2']} m2"); return done
