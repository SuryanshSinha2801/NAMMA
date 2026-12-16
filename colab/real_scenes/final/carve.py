"""Collision from where a person can actually get to (16 Dec, owner: "the collision mappings are bad ... we have to use SOTA").

Until now the walk-mode collision was the room mesh (a TSDF of rendered depth) under the rule "seen means solid". Measured on the
two tours of 16 Dec, by our own walk test: the hall had 27 blocked points on the very walk that was filmed and no wall at all
(walls 0 m by plan and by mesh); the venue preview had 29, with most of the stage floor and the aisles solid. Fused depth noise
becomes obstacles, and a wall the mesh missed is a hole.

This is PlayCanvas's own pipeline for walkable splats (splat-transform, MIT; documented at
developer.playcanvas.com/user-manual/splat-transform/collision), run on the tour's model in tour metres:
  filter-cluster   keep the connected piece of the model around a seed point (the rest: floaters far outside)
  voxelise         5 cm voxels, solid where splats are opaque enough
  external fill    grow the solid by 1.6 m, flood the outside from the box edge and make it solid: gaps in walls are closed
  carve            flood-fill a standing person (a capsule, 1.6 m x 0.2 m radius) from the seed: only what that person can
                   reach stays open. Noise the person can walk around is all that is left of noise.
  collision mesh   marching cubes over the result, coplanar faces merged
The seed is a point of the filmed walk (someone stood there). make_tour.collision uses the mesh this returns in place of the
room mesh; its own rules still run after it (flat floor slab, fence at the room box, the tunnel along the filmed walk).

The splat file is in the viewer's file frame, F = diag(-1,-1,1) times tour metres (make_tour.py, "Coordinates"). The documentation
does not say which frame --seed-pos and the mesh are in, so both are tried and the mesh is put into tour metres by which frame
its box fits. Needs a graphics device (software Vulkan is enough: the publish workflow installs it).
  python carve.py <run dir> <tour dir>      -> <tour>/carve.glb + the report, for a look without building a tour"""
import glob, json, os, shutil, subprocess, sys, time
import numpy as np

F = np.array([-1.0, -1.0, 1.0])                      # viewer file frame <-> tour metres (a half turn about z)


def st_bin():
    """splat-transform with the voxel pipeline. TOUR_ST_BIN: one already installed; else its own install (TOUR_ST_CARVE version)."""
    b = os.environ.get('TOUR_ST_BIN')
    if b and os.path.exists(b): return b
    W = os.path.abspath('st_carve'); ver = os.environ.get('TOUR_ST_CARVE', 'latest')
    if not os.path.exists(f'{W}/node_modules/.bin/splat-transform'):
        subprocess.run(f'mkdir -p {W} && cd {W} && npm init -y >/dev/null && npm i -s --no-audit --no-fund @playcanvas/splat-transform@{ver}', shell=True, check=True)
    return f'{W}/node_modules/.bin/splat-transform'


def seeds(path, eye=1.35, n=4, up=1.0):
    """Seed points for the flood fill, tour metres: points of the filmed walk, `up` metres above the floor the person stood on
    (camera height minus eye height), spread along the walk, the middle of the walk first."""
    P = np.asarray(path, float).reshape(-1, 3)
    if not len(P): return []
    idx = [len(P) // 2] + [int(round(k)) for k in np.linspace(0, len(P) - 1, n + 2)[1:-1]]
    out, seen = [], set()
    for i in idx:
        if i in seen: continue
        seen.add(i); p = P[i]; out.append(np.array([p[0], p[1] - eye + up, p[2]]))
    return out


def frame_of(lo_m, hi_m, lo, hi):
    """Which frame a mesh's box (lo_m, hi_m) is in, against the room box in tour metres: 'tour' or 'file' (= F x tour), by how much
    of the mesh box lies inside the room box, grown 2 m, in each reading. -> (frame, share inside)."""
    def inside(a, b):
        a, b = np.minimum(a, b), np.maximum(a, b); L, H = np.asarray(lo, float) - 2.0, np.asarray(hi, float) + 2.0
        ov = np.clip(np.minimum(b, H) - np.maximum(a, L), 0, None); ext = np.maximum(b - a, 1e-6)
        return float(np.prod(ov / ext))
    t, f = inside(np.asarray(lo_m, float), np.asarray(hi_m, float)), inside(np.asarray(lo_m, float) * F, np.asarray(hi_m, float) * F)
    return ('tour', t) if t >= f else ('file', f)


def carve(run, tour, say=print):
    """-> (trimesh in tour metres or None, report dict). Never raises: a tour is built with the old collision if this fails."""
    rep = dict(ok=False); t0 = time.time()
    try:
        import trimesh
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import navgrid
        pl = json.load(open(f'{tour}/plan.json')); E, t, s = pl['rotate'], pl['translate'], pl.get('scale', 1.0)
        lo, hi = np.array(pl['box'][:3], float), np.array(pl['box'][3:], float)
        model = f"{run}/{os.environ.get('TOUR_MODEL', 'full/model.ply')}"
        if not os.path.exists(model): rep['why'] = 'no model file'; return None, rep
        st = st_bin(); W = os.path.abspath('carve_work'); shutil.rmtree(W, ignore_errors=True); os.makedirs(W)
        c = f'{st} -w -g cpu {model} -r {E[0]:.6f},{E[1]:.6f},{E[2]:.6f} -t {t[0]:.6f},{t[1]:.6f},{t[2]:.6f} -s {s:.6f} -N {W}/t.ply'
        say(c); subprocess.run(c, shell=True, check=True)
        try: eye = float(json.load(open(f'{tour}/tour.json')).get('eye_m', 1.35))
        except Exception: eye = 1.35
        cand = seeds(navgrid.camera_path(tour), eye)
        if not cand: rep['why'] = 'no filmed walk to seed from'; return None, rep
        hr = os.environ.get('TOUR_CARVE', '1.6,0.2'); vox = float(os.environ.get('TOUR_CARVE_VOXEL', 0.05)); fill = os.environ.get('TOUR_CARVE_FILL', '1.6')
        kind = os.environ.get('TOUR_CARVE_MESH', 'smooth'); gpus = [os.environ['TOUR_GPU']] if os.environ.get('TOUR_GPU') else ['', '-g 0', '-g 1']
        rep.update(capsule=hr, voxel=vox, fill=fill, tries=[])
        for frame in (os.environ.get('TOUR_CARVE_FRAME', 'tour,file').split(',')):
            for sd in cand[:int(os.environ.get('TOUR_CARVE_SEEDS', 2))]:
                p = sd if frame == 'tour' else sd * F
                for g in list(gpus):
                    for f in glob.glob(f'{W}/c.*'): os.remove(f)
                    fc = '' if os.environ.get('TOUR_CARVE_CLUSTER') == '0' else '--filter-cluster '
                    cmd = (f'{st} -w {g} {W}/t.ply {fc}--seed-pos {p[0]:.3f},{p[1]:.3f},{p[2]:.3f} {W}/c.voxel.json '
                           f'--voxel-size {vox} --voxel-external-fill {fill} --voxel-carve {hr} --collision-mesh {kind}')
                    t1 = time.time(); r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=int(os.environ.get('TOUR_CARVE_TIMEOUT', 3600)))
                    tail = '\n'.join((r.stdout + r.stderr).strip().splitlines()[-14:])
                    say(f'carve [{frame} frame, seed {np.round(p, 2).tolist()}, {g or "default device"}]: exit {r.returncode} in {time.time() - t1:.0f} s\n{tail}')
                    glbs = [x for x in glob.glob(f'{W}/*.glb')]
                    tr = dict(frame=frame, seed=np.round(p, 3).tolist(), device=g or 'default', exit=r.returncode, seconds=round(time.time() - t1), files=sorted(os.path.basename(x) for x in glob.glob(f'{W}/c.*')))
                    rep['tries'].append(tr)
                    if r.returncode != 0 and ('device' in tail.lower() or 'gpu' in tail.lower() or 'adapter' in tail.lower()): continue   # next device
                    if r.returncode == 0: gpus = [g]                                    # this device works: no need to try the others again
                    if r.returncode != 0 or not glbs: break                             # this seed gave nothing: next seed
                    m = trimesh.load(glbs[0], force='mesh'); tr['faces'] = int(len(m.faces))
                    if len(m.faces) < 200: tr['why'] = 'almost no surface: the seed is in something solid, or the person does not fit there'; break
                    fr, share = frame_of(m.bounds[0], m.bounds[1], lo, hi)
                    if fr == 'file': m.apply_transform(np.diag([-1.0, -1.0, 1.0, 1.0]))
                    tr.update(mesh_frame=fr, share_in_room=round(share, 3), box=np.round(m.bounds, 2).tolist())
                    vj = f'{W}/c.voxel.json'
                    rep.update(ok=True, frame=frame, mesh_frame=fr, seed=tr['seed'], faces=int(len(m.faces)), box=tr['box'], seconds=round(time.time() - t0),
                               voxel_kb=round(sum(os.path.getsize(x) for x in glob.glob(f'{W}/c.voxel.*')) / 1024) if os.path.exists(vj) else None)
                    return m, rep
        rep['why'] = 'no seed and frame gave a mesh'; rep['seconds'] = round(time.time() - t0); return None, rep
    except Exception as e:
        rep['why'] = f'{type(e).__name__}: {str(e)[:200]}'; rep['seconds'] = round(time.time() - t0); return None, rep


if __name__ == '__main__':
    m, rep = carve(sys.argv[1], sys.argv[2], lambda *a: print(*a, flush=True))
    print('CARVE', json.dumps(rep), flush=True)
    if m is not None: m.export(f'{sys.argv[2]}/carve.glb')
