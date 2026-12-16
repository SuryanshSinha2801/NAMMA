"""The 3D room that the website (site/) draws: points of a real NAMMA tour, small enough for a phone.

Reads a tour's own splat file and spreads points over its solid splats (a plain wall is a few large flat ones), moves them into
the frame of the tour whose route and pictures the pages show (the two builds are of the same room, each with its own outline in
walls.json), and notes for every point when the filming phone had its best look at it. The pages use that time to let the room
appear along the real walk. Nothing is added: a place without splats stays empty. The ceiling is left out, to look in from above.

  python scripts/room_points.py SCENE.compressed.ply WALLS_OF_IT.json WALLS.json SETTINGS.json WALK.json site/media

WALK.json: pts (the route to the door), L (its length) and cams (the camera of each captured picture in site/media/walk/).
Writes room.bin (laptops) and room-lite.bin (phones): per point u16 x, y, z in the box of room.json, u8 r, g, b, u8 size, u8 time.
room.json: the box, the outline, the filmed walk (position and where the phone looked), the route and the cameras."""
import json, sys
from pathlib import Path

import numpy as np

FULL, LITE = 0.031, 0.056                       # one point per cube of this edge (metres): laptops, phones


def unpack(p, bits):
    out, shift = [], sum(bits)
    for b in bits: shift -= b; out.append(((p >> shift) & ((1 << b) - 1)) / float((1 << b) - 1))
    return np.stack(out, 1)


def read(path):
    """PlayCanvas packed splats: centre, the three axes (metres), opacity, colour. Room frame: x and y of the file negated."""
    raw = Path(path).read_bytes(); e = raw.index(b'end_header\n') + 11; count, props, cur = {}, {}, None
    for l in raw[:e].decode('ascii', 'replace').split('\n'):
        w = l.split()
        if w[:1] == ['element']: cur = w[1]; count[cur] = int(w[2]); props[cur] = []
        elif w[:1] == ['property'] and cur: props[cur].append(w[-1])
    nc, nv, k = count['chunk'], count['vertex'], len(props['chunk'])
    ch = np.frombuffer(raw, np.float32, nc * k, e).reshape(nc, k).astype(np.float64)[np.arange(nv) // 256]; col = {n: i for i, n in enumerate(props['chunk'])}
    v = np.frombuffer(raw, np.uint32, nv * 4, e + nc * k * 4).reshape(nv, 4); vc = {n: i for i, n in enumerate(props['vertex'])}
    span = lambda n, axes, x: (lo := ch[:, [col[f'min_{n}{a}'] for a in axes]]) + x * (ch[:, [col[f'max_{n}{a}'] for a in axes]] - lo)
    xyz = span('', 'xyz', unpack(v[:, vc['packed_position']], (11, 10, 11))); scale = np.exp(span('scale_', 'xyz', unpack(v[:, vc['packed_scale']], (11, 10, 11))))
    c = unpack(v[:, vc['packed_color']], (8, 8, 8, 8)); rgb = span('', 'rgb', c[:, :3]) if 'min_r' in col else c[:, :3]
    r = v[:, vc['packed_rotation']]; big = (r >> 30).astype(int); abc = (np.stack([(r >> s) & 1023 for s in (20, 10, 0)], 1) / 1023 - 0.5) * np.sqrt(2)
    q = np.zeros((nv, 4)); rest = np.array([[1, 2, 3], [0, 2, 3], [0, 1, 3], [0, 1, 2]])[big]                                    # w, x, y, z without the largest
    np.put_along_axis(q, rest, abc, 1); np.put_along_axis(q, big[:, None], np.sqrt(np.maximum(0, 1 - (abc ** 2).sum(1)))[:, None], 1)
    w, x, y, z = q.T
    R = np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y), 2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x),
                  2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], 1).reshape(-1, 3, 3)
    flip = np.array([-1.0, -1.0, 1.0]); return xyz * flip, (R * scale[:, None, :]) * flip[:, None], scale, c[:, 3], np.clip(rgb, 0, 1)


def align(a, b):
    """Rotation and shift in plan (x, z) that puts outline a on outline b."""
    a, b = np.array(a, float), np.array(b, float); ca, cb = a.mean(0), b.mean(0)
    u, _, vt = np.linalg.svd((a - ca).T @ (b - cb)); r = (u @ np.diag([1, np.linalg.det(u @ vt)]) @ vt).T
    print(f'outline fit: worst corner {np.abs((a - ca) @ r.T + cb - b).max() * 100:.1f} cm'); return r, cb - r @ ca


def outside(p, outline):
    """How far (metres) a plan point lies outside the outline, 0 inside."""
    o = np.array(outline, float); mid = o.mean(0); far = np.zeros(len(p))
    for a, b in zip(o, np.roll(o, -1, 0)):
        n = np.array([-(b - a)[1], (b - a)[0]]) / np.linalg.norm(b - a); n *= np.sign((mid - a) @ n); far = np.maximum(far, -(p - a) @ n)
    return far


def seen(xyz, pos, aim):
    """0..1: when on the walk the phone had its best look at each point (near the middle of the picture, from close by)."""
    f = aim - pos; f /= np.linalg.norm(f, axis=1, keepdims=True); best, when = np.full(len(xyz), -9.0), np.zeros(len(xyz))
    for i, (p, d) in enumerate(zip(pos, f)):
        v = xyz - p; dist = np.linalg.norm(v, axis=1); score = np.minimum((v @ d) / dist, 0.9) - 0.04 * dist
        up = score > best; when[up] = i / (len(pos) - 1); best = np.maximum(best, score)
    return when


def thin(p, c, op, cell):
    """One point per cube: the mean of what is there, weighted by opacity. Cubes hit once are floaters."""
    _, inv, cnt = np.unique(np.floor(p / cell).astype(np.int64), axis=0, return_inverse=True, return_counts=True); inv = inv.reshape(-1); ws = np.bincount(inv, op)
    mean = lambda a: np.stack([np.bincount(inv, a[:, j] * op) / ws for j in range(3)], 1); ok = cnt > 2; return mean(p)[ok], mean(c)[ok]


def main(ply, walls_a, walls_b, settings, route, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True); wa, wb, way = (json.load(open(p)) for p in (walls_a, walls_b, route)); rng = np.random.default_rng(3)
    xyz, axes, scale, opacity, rgb = read(ply); flat = np.sort(scale, 1)
    # the floor of this build is made of many faint splats, hence the lower bar there
    m = (opacity > np.where(xyz[:, 1] < 0.2, 0.08, 0.35)) & (flat[:, 2] < 0.9); area = flat[:, 1] * flat[:, 2]                                                     # its two long axes
    n = np.where(m, np.clip(np.ceil(area * 9 / 0.02 ** 2), 1, 900), 0).astype(int); i = np.repeat(np.arange(len(xyz)), n)
    p = xyz[i] + np.einsum('nij,nj->ni', axes[i], np.clip(rng.normal(size=(len(i), 3)), -1.5, 1.5) * 0.9); c = rgb[i]; print(len(xyz), 'splats,', m.sum(), 'solid,', len(p), 'points on them')
    r, t = align(wa['outline'], wb['outline']); p[:, [0, 2]] = p[:, [0, 2]] @ r.T + t
    keep = (p[:, 1] > -0.16) & (p[:, 1] < wb['height'] - 0.3) & (outside(p[:, [0, 2]], wb['outline']) < 0.16); p, c, op = p[keep], c[keep], opacity[i][keep]
    v = json.load(open(settings))['animTracks'][0]['keyframes']['values']; pos, aim = (np.array(v[k]).reshape(-1, 3) for k in ('position', 'target'))
    lo, hi = p.min(0), p.max(0)
    for name, cell in (('room', FULL), ('room-lite', LITE)):
        q, qc = thin(p, c, op, cell); when = seen(q, pos, aim); o = rng.permutation(len(q)); q, qc, when = q[o], qc[o], when[o]
        rec = np.zeros(len(q), np.dtype([('p', '<u2', 3), ('c', 'u1', 3), ('s', 'u1'), ('t', 'u1')]))
        rec['p'] = np.round((q - lo) / (hi - lo) * 65535); rec['c'] = np.round(qc * 255); rec['s'] = rng.integers(90, 255, len(q)); rec['t'] = np.round(when * 255)
        rec.tofile(out / f'{name}.bin'); print(name, len(rec), 'points,', rec.nbytes // 1000, 'KB; seen at', np.percentile(when, [5, 25, 50, 75, 95]).round(2))
    walk = [[round(float(x), 3) for x in (*q, *(a - q) / np.linalg.norm(a - q))] for q, a in zip(pos, aim)]
    json.dump(dict(lo=lo.round(4).tolist(), hi=hi.round(4).tolist(), outline=wb['outline'], height=wb['height'], walk=walk, route=way['pts'], length=way['L'],
                   cams=way['cams'][:len(list((out / 'walk').glob('*.webp')))]), open(out / 'room.json', 'w'), separators=(',', ':'))


if __name__ == '__main__': main(*sys.argv[1:])
