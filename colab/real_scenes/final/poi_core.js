// Places (points of interest) in a tour: spatial index, walkable grid, route. No DOM in this file: make_tour.py puts it into the
// tour page next to poi_overlay.js (the `export` words are dropped there), and tests/browser/poi_e2e.mjs imports it in Node.
// Coordinates are room metres as in settings.json / overlay.json: x, y (up, floor near 0), z.

// ---- spatial index: a 3D hash grid keyed by Morton (Z-order) code, 0.5 m cells -------------------------------------------------
// 10 bits an axis, offset 512: cells from -256 m to +256 m. The same key is written to pois.json as `cell` (navgrid.morton3).
export const POI_CELL = 0.5;
const spread = (v) => { v = (v + 512) & 0x3ff; v = (v | (v << 16)) & 0x30000ff; v = (v | (v << 8)) & 0x300f00f; v = (v | (v << 4)) & 0x30c30c3; return (v | (v << 2)) & 0x9249249; };
export const morton3 = (ix, iy, iz) => (spread(ix) | (spread(iy) << 1) | (spread(iz) << 2)) >>> 0;
export const cellKey = (p, cell = POI_CELL) => morton3(Math.floor(p[0] / cell), Math.floor(p[1] / cell), Math.floor(p[2] / cell));

// Items are points ({id, pos}) or boxes ({id, lo, hi}: the object layer). A box is listed in every cell it touches.
export class SpatialIndex {
  constructor(cell = POI_CELL) { this.cell = cell; this.cells = new Map(); this.items = new Map(); this.lo = null; this.hi = null; }   // lo/hi: box around all items (grows only)
  _span(it) { const c = this.cell, lo = it.lo || it.pos, hi = it.hi || it.pos; return [0, 1, 2].map(k => [Math.floor(lo[k] / c), Math.floor(hi[k] / c)]); }
  _each(it, fn) { const [X, Y, Z] = this._span(it); for (let x = X[0]; x <= X[1]; x++) for (let y = Y[0]; y <= Y[1]; y++) for (let z = Z[0]; z <= Z[1]; z++) fn(morton3(x, y, z)); }
  insert(it) { this.remove(it.id); this.items.set(it.id, it); const a = it.lo || it.pos, b = it.hi || it.pos;
    if (!this.lo) { this.lo = a.slice(); this.hi = b.slice(); } else for (let k = 0; k < 3; k++) { this.lo[k] = Math.min(this.lo[k], a[k]); this.hi[k] = Math.max(this.hi[k], b[k]); }
    this._each(it, (k) => { const a = this.cells.get(k); if (a) a.push(it); else this.cells.set(k, [it]); }); return it; }
  remove(id) { const it = this.items.get(id); if (!it) return false; this.items.delete(id);
    this._each(it, (k) => { const a = this.cells.get(k); if (!a) return; const i = a.indexOf(it); if (i >= 0) a.splice(i, 1); if (!a.length) this.cells.delete(k); }); return true; }
  clear() { this.cells.clear(); this.items.clear(); this.lo = this.hi = null; }
  get size() { return this.items.size; }
  // distance from a point to an item: to the point, or to the box surface (0 inside)
  static dist(it, p) { if (it.pos) return Math.hypot(it.pos[0] - p[0], it.pos[1] - p[1], it.pos[2] - p[2]);
    let s = 0; for (let k = 0; k < 3; k++) { const d = Math.max(it.lo[k] - p[k], 0, p[k] - it.hi[k]); s += d * d; } return Math.sqrt(s); }
  // every item within r metres of p, nearest first: only the cells the sphere touches are read
  within(p, r, filter) { const c = this.cell, seen = new Set(), out = []; if (!this.lo) return out;
    // the sphere's cells, cut to the box that holds items: a big radius never walks empty space
    const a = [0, 1, 2].map(k => Math.max(Math.floor((p[k] - r) / c), Math.floor(this.lo[k] / c))), b = [0, 1, 2].map(k => Math.min(Math.floor((p[k] + r) / c), Math.floor(this.hi[k] / c)));
    for (let x = a[0]; x <= b[0]; x++) for (let y = a[1]; y <= b[1]; y++) for (let z = a[2]; z <= b[2]; z++) {
      const l = this.cells.get(morton3(x, y, z)); if (!l) continue;
      for (const it of l) { if (seen.has(it.id)) continue; seen.add(it.id); if (filter && !filter(it)) continue;
        const d = SpatialIndex.dist(it, p); if (d <= r) out.push({ item: it, d }); } }
    return out.sort((u, v) => u.d - v.d); }
  // the nearest item: rings of cells outwards, stopping once no closer cell is left, or once the circle holds every item there
  // is (29 Nov: a search with nothing that fits, "nearest kitchen", grew the circle to 600 m and froze the page reading empty cells)
  nearest(p, maxDist = Infinity, filter) { if (!this.items.size) return null;
    let far = 0; for (let k = 0; k < 3; k++) far += Math.max(Math.abs(p[k] - this.lo[k]), Math.abs(p[k] - this.hi[k])) ** 2;
    const lim = Math.min(maxDist, Math.sqrt(far) + this.cell), c = this.cell; let r = c;
    for (;;) { const h = this.within(p, Math.min(r, lim), filter); if (h.length) return h[0];
      if (r >= lim) return null; r *= 2; } }
  // first item a ray hits: the ray walks the cells in order (3D DDA); a point counts as a ball of `ball` metres
  rayPick(o, d, maxT = 30, ball = 0.25, filter) { const L = Math.hypot(d[0], d[1], d[2]) || 1, u = [d[0] / L, d[1] / L, d[2] / L], c = this.cell;
    const hitT = (it) => { if (it.pos) { const m = [o[0] - it.pos[0], o[1] - it.pos[1], o[2] - it.pos[2]], b = m[0] * u[0] + m[1] * u[1] + m[2] * u[2],
          q = m[0] * m[0] + m[1] * m[1] + m[2] * m[2] - ball * ball, D = b * b - q; if (D < 0) return -1; const t = -b - Math.sqrt(D); return t >= 0 ? t : (q <= 0 ? 0 : -1); }
      let t0 = 0, t1 = maxT; for (let k = 0; k < 3; k++) { const inv = 1 / (u[k] || 1e-12); let a = (it.lo[k] - o[k]) * inv, b = (it.hi[k] - o[k]) * inv;
        if (a > b) [a, b] = [b, a]; t0 = Math.max(t0, a); t1 = Math.min(t1, b); } return t0 <= t1 ? t0 : -1; };
    const g = [0, 1, 2].map(k => Math.floor(o[k] / c)), st = u.map(v => (v > 0 ? 1 : -1)), seen = new Set();
    const tm = [0, 1, 2].map(k => u[k] ? ((g[k] + (u[k] > 0 ? 1 : 0)) * c - o[k]) / u[k] : Infinity), td = u.map(v => (v ? Math.abs(c / v) : Infinity));
    let best = null, t = 0;
    for (let n = 0; n < 4096 && t <= maxT; n++) {
      for (let ex = -1; ex <= 1; ex++) for (let ey = -1; ey <= 1; ey++) for (let ez = -1; ez <= 1; ez++) {      // + neighbours: a ball reaches over a cell border
        const l = this.cells.get(morton3(g[0] + ex, g[1] + ey, g[2] + ez)); if (!l) continue;
        for (const it of l) { if (seen.has(it.id)) continue; seen.add(it.id); if (filter && !filter(it)) continue;
          const h = hitT(it); if (h >= 0 && h <= maxT && (!best || h < best.t)) best = { item: it, t: h }; } }
      const k = tm[0] <= tm[1] ? (tm[0] <= tm[2] ? 0 : 2) : (tm[1] <= tm[2] ? 1 : 2);
      if (best && best.t <= tm[k] - 2 * c) break;                 // nothing in a later cell can be nearer
      t = tm[k]; g[k] += st[k]; tm[k] += td[k]; }
    return best; }
}

// ---- walkable grid (nav.json, navgrid.py) --------------------------------------------------------------------------------------
const b64 = (s) => { const b = atob(s), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u; };
const inflate = async (s) => new Uint8Array(await new Response(new Blob([b64(s)]).stream().pipeThrough(new DecompressionStream('deflate'))).arrayBuffer());

// grid: 1 = walkable, index iz * w + ix; clear: cells to the nearest non-walkable cell (chamfer, capped), for routes that keep
// off walls; floor: metres under each cell (multi-level homes), or null
export function makeNav(j, grid, floorU8) { const { w, h } = j, n = w * h;
  if (grid.length !== n) throw new Error('nav grid size'); const clear = new Float32Array(n), INF = 1e6;
  for (let i = 0; i < n; i++) clear[i] = grid[i] ? INF : 0;
  const at = (x, z) => (x < 0 || z < 0 || x >= w || z >= h ? 0 : clear[z * w + x]);
  for (let z = 0; z < h; z++) for (let x = 0; x < w; x++) { const i = z * w + x; if (!clear[i]) continue;
    clear[i] = Math.min(clear[i], at(x - 1, z) + 1, at(x, z - 1) + 1, at(x - 1, z - 1) + 1.414, at(x + 1, z - 1) + 1.414); }
  for (let z = h - 1; z >= 0; z--) for (let x = w - 1; x >= 0; x--) { const i = z * w + x; if (!clear[i]) continue;
    clear[i] = Math.min(clear[i], at(x + 1, z) + 1, at(x, z + 1) + 1, at(x + 1, z + 1) + 1.414, at(x - 1, z + 1) + 1.414); }
  let floor = null;
  if (floorU8 && floorU8.length === n) { floor = new Float32Array(n); for (let i = 0; i < n; i++) floor[i] = floorU8[i] ? j.floor_base + (floorU8[i] - 1) / 20 : 0; }
  return { x0: j.x0, z0: j.z0, cell: j.cell, w, h, grid, clear, floor }; }
export async function decodeNav(j) { return makeNav(j, await inflate(j.grid), j.floor ? await inflate(j.floor) : null); }

export const cellOf = (nav, x, z) => [Math.floor((x - nav.x0) / nav.cell), Math.floor((z - nav.z0) / nav.cell)];
export const centre = (nav, ix, iz) => [nav.x0 + (ix + 0.5) * nav.cell, nav.z0 + (iz + 0.5) * nav.cell];
export const walkable = (nav, ix, iz) => ix >= 0 && iz >= 0 && ix < nav.w && iz < nav.h && nav.grid[iz * nav.w + ix] === 1;
export const floorAt = (nav, ix, iz) => (nav.floor && walkable(nav, ix, iz) ? nav.floor[iz * nav.w + ix] : 0);

// the walkable cell nearest to (x, z): a place inside a sofa or on a wall is reached from beside it. Rings outwards.
export function snap(nav, x, z, maxM = Infinity) { const [cx, cz] = cellOf(nav, x, z); if (walkable(nav, cx, cz)) return { ix: cx, iz: cz, d: 0 };
  const R = Math.min(Math.ceil(maxM / nav.cell), nav.w + nav.h); let best = null;
  for (let r = 1; r <= R; r++) { if (best && best.d <= (r - 1) * nav.cell) break;
    for (let dz = -r; dz <= r; dz++) for (let dx = -r; dx <= r; dx += (Math.abs(dz) === r ? 1 : 2 * r)) {
      const ix = cx + dx, iz = cz + dz; if (!walkable(nav, ix, iz)) continue; const [px, pz] = centre(nav, ix, iz), d = Math.hypot(px - x, pz - z);
      if (d <= maxM && (!best || d < best.d)) best = { ix, iz, d }; } }
  return best; }

// A*: 8 directions, never diagonally past a corner (both side cells must be walkable), each step dearer near obstacles so the
// route keeps to the middle of a corridor where it can. Returns the cells from start to goal, or null (no way).
// Floor heights (10 Dec, stepped lecture halls): the grid stores the floor under every cell, and until now the search ignored
// it, so a route could cross the edge of a tier. Now a move to a neighbour more than STEP_MAX up or down is not a move, a step
// (over STEP_FLAT) costs STEP_COST times a flat move, and with opt.stepFree no step is taken at all and the floor may not
// rise or fall more than RAMP_MAX over the last RAMP_RUN cells (a ramp passes, stairs and tiers do not).
const NEAR = 4, NEAR_W = 1.5;                                     // cells of extra clearance wanted (0.4 m); how much it is worth
export const STEP_MAX = 0.21, STEP_FLAT = 0.06, STEP_COST = 3, RAMP_RUN = 6, RAMP_MAX = 0.11;   // metres (heights are stored in 5 cm steps)
const dear = (nav, i) => 1 + NEAR_W * Math.max(0, NEAR - nav.clear[i]) / NEAR;
// may a walker go from cell index c to its neighbour i? (heights only; walkability and corners are checked by the caller)
export const stepOk = (nav, c, i, opt) => { if (!nav.floor) return true; const d = Math.abs(nav.floor[i] - nav.floor[c]); return d <= (opt && opt.stepFree ? STEP_FLAT : STEP_MAX); };
export function astar(nav, s, g, opt) { const { w, h, grid } = nav, n = w * h, S = s[1] * w + s[0], G = g[1] * w + g[0], fl = nav.floor, free = !!(opt && opt.stepFree);
  if (!walkable(nav, s[0], s[1]) || !walkable(nav, g[0], g[1])) return null; if (S === G) return [s];
  const gs = new Float32Array(n).fill(Infinity), from = new Int32Array(n).fill(-1), shut = new Uint8Array(n), heap = [], hk = [];
  const push = (i, f) => { let k = heap.length; heap.push(i); hk.push(f);
    while (k > 0) { const p = (k - 1) >> 1; if (hk[p] <= f) break; heap[k] = heap[p]; hk[k] = hk[p]; k = p; } heap[k] = i; hk[k] = f; };
  const pop = () => { const top = heap[0], li = heap.pop(), lf = hk.pop(), m = heap.length; if (m) { let k = 0;
      for (;;) { let c = 2 * k + 1; if (c >= m) break; if (c + 1 < m && hk[c + 1] < hk[c]) c++; if (hk[c] >= lf) break; heap[k] = heap[c]; hk[k] = hk[c]; k = c; }
      heap[k] = li; hk[k] = lf; } return top; };
  const gx = g[0], gz = g[1], H = (i) => { const dx = Math.abs(i % w - gx), dz = Math.abs(((i / w) | 0) - gz); return dx + dz - 0.5858 * Math.min(dx, dz); };
  const back = (c, k) => { for (; k > 0 && from[c] >= 0; k--) c = from[c]; return c; };          // the cell k moves back along the way here
  gs[S] = 0; push(S, H(S));
  while (heap.length) { const c = pop(); if (c === G) break; if (shut[c]) continue; shut[c] = 1; const cx = c % w, cz = (c / w) | 0;
    for (let dz = -1; dz <= 1; dz++) for (let dx = -1; dx <= 1; dx++) { if (!dx && !dz) continue; const x = cx + dx, z = cz + dz;
      if (x < 0 || z < 0 || x >= w || z >= h) continue; const i = z * w + x; if (!grid[i] || shut[i]) continue;
      if (dx && dz && (!grid[cz * w + x] || !grid[z * w + cx])) continue;                        // no cutting a corner
      let k = 1;
      if (fl) { const d = Math.abs(fl[i] - fl[c]); if (d > (free ? STEP_FLAT : STEP_MAX)) continue;   // a tier edge, a drop: not a move
        if (dx && dz && (!stepOk(nav, c, cz * w + x, opt) || !stepOk(nav, c, z * w + cx, opt))) continue;   // nor diagonally past one
        if (free && Math.abs(fl[i] - fl[back(c, RAMP_RUN - 1)]) > RAMP_MAX) continue;              // too steep for wheels
        if (d > STEP_FLAT) k = STEP_COST; }                                                       // a step: taken only when it pays
      const t = gs[c] + k * (dx && dz ? 1.4142 : 1) * 0.5 * (dear(nav, c) + dear(nav, i));
      if (t < gs[i]) { gs[i] = t; from[i] = c; push(i, t + H(i)); } } }
  if (from[G] < 0) return null; const out = []; for (let i = G; i >= 0; i = from[i]) { out.push([i % w, (i / w) | 0]); if (i === S) break; }
  return out.reverse(); }

// straight sight between two cells over walkable cells only that keep `min` cells clear of obstacles (never past a corner),
// and, where the floor heights are known, without a step on the way (so a route is never straightened across a tier edge:
// steps stay where the search put them)
export function sight(nav, a, b, min = 0) { const dx = b[0] - a[0], dz = b[1] - a[1], n = Math.max(1, Math.ceil(Math.hypot(dx, dz) * 3)); let px = a[0], pz = a[1];
  for (let k = 0; k <= n; k++) { const x = Math.round(a[0] + dx * k / n), z = Math.round(a[1] + dz * k / n);
    if (!walkable(nav, x, z) || nav.clear[z * nav.w + x] < min) return false;
    if (x !== px && z !== pz && (!walkable(nav, x, pz) || !walkable(nav, px, z))) return false;
    if (nav.floor && Math.abs(nav.floor[z * nav.w + x] - nav.floor[pz * nav.w + px]) > STEP_FLAT) return false; px = x; pz = z; }
  return true; }

// fewer, straighter legs: from each kept cell jump to the furthest later cell in sight. The clearance asked of a shortcut is
// what the stretch it replaces had (capped), so smoothing never pulls the route against a wall it kept away from.
export function smooth(nav, cells) { if (cells.length < 3) return cells.slice(); const out = [cells[0]]; let i = 0;
  const cl = (c) => nav.clear[c[1] * nav.w + c[0]], LOOK = 150;                           // at most 15 m a leg: keeps it quick
  while (i < cells.length - 1) { const end = Math.min(cells.length - 1, i + LOOK), pm = [];
    for (let k = i, m = Infinity; k <= end; k++) { m = Math.min(m, cl(cells[k])); pm.push(m); }
    let j = end; for (; j > i + 1; j--) if (sight(nav, cells[i], cells[j], Math.min(pm[j - i], NEAR))) break;
    out.push(cells[j]); i = j; }
  return out; }

export const pathLength = (pts) => { let s = 0; for (let i = 1; i < pts.length; i++) s += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][2] - pts[i - 1][2]); return s; };

// from (x, z) to (x, z): {ok, points [[x, y, z] ...] on the floor, length m, from/to snap distances} or {ok: false, reason}
// opt.stepFree: no steps, no steep ramps (a wheelchair, a trolley); the answer then says how many steps the usual way has
export function route(nav, a, b, maxSnap = 3, opt) { const s = snap(nav, a[0], a[1]), g = snap(nav, b[0], b[1], maxSnap);
  if (!s) return { ok: false, reason: 'no-floor' }; if (!g) return { ok: false, reason: 'target-off-floor' };
  const cells = astar(nav, [s.ix, s.iz], [g.ix, g.iz], opt);
  if (!cells) return { ok: false, reason: opt && opt.stepFree && astar(nav, [s.ix, s.iz], [g.ix, g.iz]) ? 'steps-only' : 'unreachable' };
  const pts = smooth(nav, cells).map(([ix, iz]) => { const [x, z] = centre(nav, ix, iz); return [x, floorAt(nav, ix, iz), z]; });
  return { ok: true, points: pts, length: pathLength(pts), from: s.d, to: g.d, cells: cells.length, steps: stepsOn(nav, cells), stepFree: !!(opt && opt.stepFree) }; }
// how many steps a walk over these cells takes (a change of floor height over STEP_FLAT between two cells)
export function stepsOn(nav, cells) { if (!nav.floor) return 0; let n = 0;
  for (let i = 1; i < cells.length; i++) if (Math.abs(nav.floor[cells[i][1] * nav.w + cells[i][0]] - nav.floor[cells[i - 1][1] * nav.w + cells[i - 1][0]]) > STEP_FLAT) n++;
  return n; }

// ---- test obstacles: a disc of floor made non-walkable (a copy of the grid; the file's grid is never changed) ----------------
// grid: Uint8Array of nav (1 = walkable); x, z, r in metres. Returns how many walkable cells were blocked.
export function blockDisc(nav, grid, x, z, r) { const [cx, cz] = cellOf(nav, x, z), R = Math.ceil(r / nav.cell); let n = 0;
  for (let iz = cz - R; iz <= cz + R; iz++) for (let ix = cx - R; ix <= cx + R; ix++) { if (ix < 0 || iz < 0 || ix >= nav.w || iz >= nav.h) continue;
    const [px, pz] = centre(nav, ix, iz); if (Math.hypot(px - x, pz - z) > r) continue; const i = iz * nav.w + ix; if (grid[i]) { grid[i] = 0; n++; } }
  return n; }

// ---- spatial search: what a typed query asks for ---------------------------------------------------------------------------------
// "near me", "around me", "nearby", "what is near me"           -> within 3 m of the visitor
// "nearest exit", "closest panel to the main door"              -> the nearest matching places (by walking distance, ranked later)
// "within 2 m", "safety within 1.5 m of spot 3", "in 50 cm"     -> within that radius
// "panels near the main door", "things around Spot 5"           -> within 3 m of that place or spot
// Returns null for a plain search (no spatial words), else { kind: 'nearest' | 'within', r: metres | null, anchor: 'me' | name, what }.
const STOP = new Set(['the', 'a', 'an', 'any', 'is', 'are', 'what', 'whats', "what's", 'where', 'show', 'me', 'find', 'list', 'all', 'thing', 'things',
  'stuff', 'everything', 'place', 'places', 'something', 'there', 'here', 'to', 'my', 'please', 'which', 'one', 'ones', 'i', 'can', 'see', 'get']);
// a request in front of the words ("take me to the window", "where is the light switch") is not part of what is searched for
// (30 Nov: "take me to the window" matched no place by its words, so Enter asked the assistant, which pinned a new "Window")
const INTENT = /^(?:(?:please|can you|could you|i want to|i'd like to|i need to|let me|lets|let's) )*(?:take me to|bring me to|lead me to|guide me to|walk me to|get me to|go to|navigate to|route to|directions to|how do i get to|how to get to|how do i reach|show me|where is|where's|wheres|where are|find me|find|locate|search for|search|reach)(?: |$)/;
export const stripIntent = (text) => String(text || '').toLowerCase().replace(/[?!,;]/g, ' ').replace(/\.(?=\s|$)/g, ' ').replace(/\s+/g, ' ').trim().replace(INTENT, '').trim();
// the words to search for: no request, no filler ("the", "me", "please")
export const cleanQuery = (text) => { const t = stripIntent(text); return t.split(' ').filter((w) => w && !STOP.has(w)).join(' ') || t; };
export function parseSpatial(text) {
  let t = ' ' + stripIntent(text) + ' ';
  let kind = null, r = null, anchor = null;
  const num = t.match(/ (?:within|in|under|inside|less than) (\d+(?:\.\d+)?) ?(cm|centimet(?:re|er)s?|m|met(?:re|er)s?) /);
  if (num) { r = +num[1] * (/^c/.test(num[2]) ? 0.01 : 1); kind = 'within'; t = t.replace(num[0], ' '); }
  if (/ (?:nearest|closest) /.test(t)) { kind = 'nearest'; t = t.replace(/ (?:nearest|closest) /g, ' '); }
  const me = / (?:near|around|close to|next to|beside|by|from|of|to) (?:me|here|my position|my location|where i am) /;
  if (me.test(t)) { anchor = 'me'; kind = kind || 'within'; t = t.replace(me, ' '); }
  else if (/ (?:nearby|around|close by) $/.test(t)) { anchor = 'me'; kind = kind || 'within'; t = t.replace(/ (?:nearby|around|close by) $/, ' '); }
  else { const m = t.match(/ (?:near|around|close to|next to|beside|by|from|of|to) (?:the )?(.+?) $/);
    if (m && (kind || / (?:near|around|close to|next to|beside) /.test(m[0]))) { anchor = m[1].trim(); kind = kind || 'within'; t = t.replace(m[0], ' '); } }
  if (!kind) return null;
  const what = t.split(' ').filter((w) => w && !STOP.has(w)).join(' ');
  return { kind, r: kind === 'within' ? (r || 3) : r, anchor: anchor || 'me', what }; }
// do the words of a query fit a place's words? Every query word must start a word of the place (plurals and short forms
// allowed: "panels" finds "panel", "elec" finds "electrical"); no words: everything fits.
const SYN = { exit: 'exit door', exits: 'exit door', door: 'door exit', panel: 'panel incomer feeder', panels: 'panel incomer feeder',
  switch: 'switch incomer feeder', danger: 'safety', hazard: 'safety', help: 'help', window: 'window', cable: 'cable tray riser', cables: 'cable tray riser' };
export function matchWords(what, words) { const q = String(what || '').toLowerCase().split(' ').filter(Boolean); if (!q.length) return true;
  const ws = String(words || '').toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  const hit = (t) => { const s = t.length > 3 && t.endsWith('s') ? t.slice(0, -1) : t; return ws.some((v) => v.startsWith(s) || (s.length > 4 && s.startsWith(v) && v.length > 3)); };
  return q.every((t) => hit(t) || (SYN[t] || '').split(' ').some((x) => x && hit(x))); }

// ---- places ------------------------------------------------------------------------------------------------------------------
export const CATEGORIES = ['place', 'room', 'exit', 'washroom', 'kitchen', 'furniture', 'appliance', 'safety', 'help', 'other'];
const r3 = (v) => Math.round(v * 1000) / 1000;
// A link a place may carry (10 Dec). To another area of the venue: the stairs to Floor 2, a door to the next hall (a relative
// address of that area's tour, so a venue of several floors or halls is several tours joined at their doors and stairs). Or
// to act on the place: pay at a stall, book a room, call the desk (https, upi, tel, mailto). Anything else, a script address
// above all, is dropped: pois.json can be edited by whoever holds the Space, and the page opens what it says.
export function safeLink(s) { s = String(s == null ? '' : s).trim(); if (!s || s.length > 500 || /[\s<>"'`\\]/.test(s)) return '';
  if (/^https:\/\/[\w-]/i.test(s) || /^upi:\/\/pay\?/i.test(s) || /^tel:\+?[\d-]{3,}$/i.test(s) || /^mailto:[^@:]+@[\w.-]+$/i.test(s)) return s;
  return /^\.\.?\/[\w\-./?=&%#~]*$/.test(s) ? s : ''; }
// An area's tour may live in another tour Space (a Space holds 1 GB): its full address is an area too, not an outside page.
export const linkKind = (l) => (!l ? '' : /^\.\.?\//.test(l) || /^https:\/\/[\w-]*namma-tour[\w-]*\.static\.hf\.space\//i.test(l) ? 'area' : /^upi:/i.test(l) ? 'pay' : /^tel:/i.test(l) ? 'call' : /^mailto:/i.test(l) ? 'mail' : 'web');
// the words on its button: the admin's own, else by what the link does
export const linkText = (p) => { const l = safeLink(p && p.link); if (!l) return ''; const t = String(p.linkLabel || '').trim().slice(0, 24);
  return t || { area: 'Go there', pay: 'Pay', call: 'Call', mail: 'Email', web: 'Open' }[linkKind(l)]; };
// a place as pois.json stores it. approach = the walkable spot beside it a route ends at (null: none within 3 m, or no grid).
export function makePoi(p, nav, now = Date.now()) { const pos = [r3(p.pos[0]), r3(p.pos[1]), r3(p.pos[2])]; let approach = null;
  const stand = Array.isArray(p.stand) && p.stand.length === 2 && p.stand.every(Number.isFinite) ? p.stand.map(r3) : null;   // where to stop to look at a thing one cannot walk up to (down a corridor that was not filmed)
  if (nav) { const s = (stand && snap(nav, stand[0], stand[1], 1)) || snap(nav, pos[0], pos[2], 3); if (s) approach = centre(nav, s.ix, s.iz).map(r3); }
  return Object.assign({ id: p.id || 'p' + now.toString(36) + Math.random().toString(36).slice(2, 6), name: String(p.name || 'Place').slice(0, 80),
    category: CATEGORIES.includes(p.category) ? p.category : 'place', note: String(p.note || '').slice(0, 400), pos, approach, cell: cellKey(pos),
    source: p.source === 'ai' ? 'ai' : 'admin', confidence: p.source === 'ai' ? Math.max(0, Math.min(1, +p.confidence || 0)) : 1,
    link: safeLink(p.link), linkLabel: String(p.linkLabel || '').trim().slice(0, 24),          // what can be done there, or where it leads (safeLink)
    card: String(p.card || '').slice(0, 1500),                                       // help annotations: the menu-card body text (category 'help')
    thumb: p.thumb || null, created: p.created || new Date(now).toISOString() }, stand ? { stand } : null); }
// a pois.json read from anywhere: bad entries dropped, never a throw (a broken file must not break the tour)
export function readPois(j) { const l = j && Array.isArray(j.pois) ? j.pois : [];
  return l.filter(p => p && typeof p.id === 'string' && Array.isArray(p.pos) && p.pos.length === 3 && p.pos.every(Number.isFinite) && typeof p.name === 'string'); }
// `removed`: ids the admin deleted, so a later publish of the tour does not bring a place the AI find made back (tour_publish.merge_pois)
export const poisFile = (pois, now = Date.now(), removed = [], extra = null) => Object.assign({ version: 1, frame: 'room-metres', updated: new Date(now).toISOString(), pois, removed },
  extra && extra.scale && extra.scale.taped ? { scale: extra.scale } : null, extra && extra.checks && extra.checks.length ? { checks: extra.checks } : null,
  extra && extra.fixes && extra.fixes.length ? { fixes: extra.fixes } : null, extra && extra.mirrors && extra.mirrors.length ? { mirrors: extra.mirrors } : null);
// ---- real-world accuracy (10 Dec) ----
// A camera solve has no scale: a tour's metres come from an assumed filming height (1.35 m), which can be 10 % out. One taped
// length fixes it: the operator tapes a door, clicks its two edges in the tour and types the number. k = taped / measured,
// and every length the page shows is multiplied by k. Further taped lengths check it: the accuracy sheet. Both live in
// pois.json (keys `scale`, `checks`), so they are saved with the places and survive a republish.
export function scaleOf(j) { const s = j && j.scale, k = s ? +s.k : NaN, ok = Number.isFinite(k) && k >= 0.5 && k <= 2 && +s.taped > 0 && +s.raw > 0;
  return ok ? { k, taped: +s.taped, raw: +s.raw, name: String(s.name || '').slice(0, 60), at: typeof s.at === 'string' ? s.at.slice(0, 30) : null } : { k: 1, taped: null, raw: null, name: '', at: null }; }
export function makeScale(taped, raw, name = '', now = Date.now()) { const k = taped / raw; if (!(taped > 0.05 && raw > 0.05 && k >= 0.5 && k <= 2)) return null;
  return { k: Math.round(k * 1e5) / 1e5, taped: r3(taped), raw: Math.round(raw * 1e4) / 1e4, name: String(name || '').slice(0, 60), at: new Date(now).toISOString() }; }
export const readChecks = (j) => (j && Array.isArray(j.checks) ? j.checks : []).filter((x) => x && +x.taped > 0 && +x.raw > 0).slice(0, 40)
  .map((x) => ({ name: String(x.name || '').slice(0, 60), taped: +x.taped, raw: +x.raw }));
// the accuracy sheet: each taped length against the same length in the twin (after the scale), the mean and the worst
export function accuracy(scale, checks) { const k = (scale && scale.k) || 1, rows = (checks || []).map((x) => { const twin = x.raw * k, err = twin - x.taped;
    return { name: x.name, taped: x.taped, twin: Math.round(twin * 1000) / 1000, err_cm: Math.round(err * 1000) / 10, err_pct: Math.round(err / x.taped * 1000) / 10 }; }), n = rows.length;
  return { k, scaled: !!(scale && scale.taped), from: scale && scale.taped ? { name: scale.name, taped: scale.taped } : null, n, rows,
    mean_abs_pct: n ? Math.round(rows.reduce((s, r) => s + Math.abs(r.err_pct), 0) / n * 10) / 10 : null, worst_cm: n ? Math.max(...rows.map((r) => Math.abs(r.err_cm))) : null }; }
// ---- spots to re-film (12 Dec, owner: "fix a smudge or a bad model at a certain position, very user friendly") ----
// The admin taps the bad spot; it is kept in pois.json (key `fixes`) as a ball: where (room metres, the surface tapped), how big
// (r, the radius: 0.3 / 0.6 / 1 m) and where the admin stood looking at it (from). A short clip filmed there goes to the fix job
// (final/patch_train.py, PATCH_SPOT): only that ball is retrained, the rest of the twin stays exactly as it is.
export const FIX_SIZES = [0.3, 0.6, 1];
const okV3 = (v) => Array.isArray(v) && v.length === 3 && v.every(Number.isFinite);
export function makeFix(pos, from, r = 0.6, now = Date.now()) {
  if (!okV3(pos)) return null;
  return { id: 'f' + now.toString(36) + Math.random().toString(36).slice(2, 5), pos: pos.map(r3), r: FIX_SIZES.includes(+r) ? +r : 0.6,
    from: okV3(from) ? from.map(r3) : null, note: '', created: new Date(now).toISOString() }; }
export const readFixes = (j) => (j && Array.isArray(j.fixes) ? j.fixes : []).filter((f) => f && typeof f.id === 'string' && okV3(f.pos)).slice(0, 20)
  .map((f) => { const pts = Array.isArray(f.pts) ? f.pts.filter(okV3).slice(0, PAINT_MAX).map((q) => q.map(Number)) : null;
    const o = { id: f.id.slice(0, 24), pos: f.pos.map(Number), r: FIX_SIZES.includes(+f.r) ? +f.r : 0.6, from: okV3(f.from) ? f.from.map(Number) : null,
      note: String(f.note || '').slice(0, 200), created: typeof f.created === 'string' ? f.created.slice(0, 30) : null };
    return pts && pts.length ? paintShape(Object.assign(o, { pts, b: BRUSH_SIZES.includes(+f.b) ? +f.b : 0.2 })) : o; });
// ---- painted areas (13 Dec, owner: "why circle, why not a brush to paint on that surface"). The admin paints the bad surface
// in the 3D view; each dab is a point on the surface (the collision mesh, as the measure tool), kept `b` metres apart at most
// half a brush. The fix retrains only splats within `b` of a dab (final/patch_train.py, PATCH_PAINT), not a whole ball. pos and r
// (the centre and the radius that holds the whole painted area) stay, for the filming card and older readers.
export const BRUSH_SIZES = [0.1, 0.2, 0.4];
export const PAINT_MAX = 600;
const d3 = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
export function paintShape(f) { const n = f.pts.length; if (!n) return f; const c = [0, 1, 2].map((k) => f.pts.reduce((s, q) => s + q[k], 0) / n);
  f.pos = c.map(r3); f.r = r3(Math.max(...f.pts.map((q) => d3(q, c))) + f.b); return f; }
export function makePaint(from, b = 0.2, now = Date.now()) {
  return { id: 'f' + now.toString(36) + Math.random().toString(36).slice(2, 5), pos: [0, 0, 0], r: 0, b: BRUSH_SIZES.includes(+b) ? +b : 0.2, pts: [],
    from: okV3(from) ? from.map(r3) : null, note: '', created: new Date(now).toISOString() }; }
// one dab at p with brush b: added when no dab of this area is within half a brush (an even trail, not a pile); false when
// full or too close. Brush size is per dab's area: a later dab with a bigger brush widens the area (b = the largest used).
export function paintAdd(f, p, b = f.b) { if (!okV3(p) || f.pts.length >= PAINT_MAX) return false;
  const bb = BRUSH_SIZES.includes(+b) ? +b : f.b; if (f.pts.some((q) => d3(q, p) < bb * 0.5)) return false;
  f.pts.push(p.map(r3)); f.b = Math.max(f.b, bb); paintShape(f); return true; }
export function paintErase(f, p, b = f.b) { if (!okV3(p)) return 0; const n = f.pts.length; f.pts = f.pts.filter((q) => d3(q, p) > b); if (f.pts.length !== n) paintShape(f); return n - f.pts.length; }
export const isPaint = (f) => !!(f && Array.isArray(f.pts) && f.pts.length);
// ---- mirrors (15 Dec, owner: "in 3dgs people get inside it and the 3dgs is bad there in mirror. marking with edit tool is fine").
// The admin clicks the glass's corners (on its frame, which sits on the wall); kept in pois.json (key `mirrors`) with where the admin
// stood (`inside`, the room side). The tour build makes the glass solid for walk mode (final/collide.py); since 16 Dec the picture is
// left as filmed (the swap for a mirrored real room scored 15 dB lower on held-out photos; TOUR_MIRROR_BAKE=1 to use it). A corner clicked through the glass lands in that fake room,
// behind the others: mirrorFit says how far the corners are off one plane, and more than MIRROR_FLAT asks for a new click.
export const MIRROR_FLAT = 0.05;
const planeOf = (pts) => { const n = pts.length, c = [0, 1, 2].map((k) => pts.reduce((a, q) => a + q[k], 0) / n);
  const X = pts.map((q) => q.map((v, k) => v - c[k])), C = [0, 1, 2].map((i) => [0, 1, 2].map((j) => X.reduce((a, q) => a + q[i] * q[j], 0)));
  const mul = (v) => C.map((r) => r[0] * v[0] + r[1] * v[1] + r[2] * v[2]), nrm = (v) => { const L = Math.hypot(...v) || 1; return v.map((x) => x / L); };
  let u = nrm([1, 0.31, 0.17]); for (let i = 0; i < 60; i++) u = nrm(mul(u));                                   // the two in-plane axes by power iteration
  let v = nrm([-u[1], u[0] + 0.13, 0.37]); for (let i = 0; i < 60; i++) { v = mul(v); const d = v[0] * u[0] + v[1] * u[1] + v[2] * u[2]; v = nrm(v.map((x, k) => x - d * u[k])); }
  return { c, u, v, n: nrm([u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]) }; };
// pts: 4+ corners, inside: where the admin stands. off = the largest distance of a corner from the plane through the others;
// worst = the corner furthest BEHIND that plane as seen from inside (a click through the glass), or -1 when all lie flat.
export function mirrorFit(pts, inside) { const n = pts.length; if (n < 4) return null; const P = planeOf(pts);
  const side = (pl, q) => { const s = [0, 1, 2].reduce((a, k) => a + (q[k] - pl.c[k]) * pl.n[k], 0); return s; };
  let off = 0, worst = -1, far = MIRROR_FLAT;
  pts.forEach((q, i) => { const pl = planeOf(pts.filter((_, j) => j !== i)), d = side(pl, q), din = inside ? side(pl, inside) : -d;
    off = Math.max(off, Math.abs(d)); const behind = din > 0 ? -d : d; if (behind > far) { far = behind; worst = i; } });
  const X = pts.map((q) => [0, 1].map((a) => [0, 1, 2].reduce((s, k) => s + (q[k] - P.c[k]) * (a ? P.v : P.u)[k], 0)));
  const o = X.map((q) => Math.atan2(q[1], q[0])), Q = X.map((q, i) => [q, o[i]]).sort((x, y) => x[1] - y[1]).map((x) => x[0]);   // ordered around the centre
  let area = 0; for (let i = 0, j = n - 1; i < n; j = i++) area += (Q[j][0] + Q[i][0]) * (Q[j][1] - Q[i][1]);
  return { c: P.c, n: P.n, off, worst, area: Math.abs(area / 2) }; }
export function makeMirror(corners, inside, now = Date.now()) {
  const pts = (corners || []).filter(okV3); if (!okV3(inside)) return null; const f = mirrorFit(pts, inside); if (!f || f.area < 0.01 || f.off > MIRROR_FLAT) return null;
  return { id: 'm' + now.toString(36) + Math.random().toString(36).slice(2, 5), corners: pts.map((q) => q.map(r3)), inside: inside.map(r3), created: new Date(now).toISOString() }; }
export const readMirrors = (j) => (j && Array.isArray(j.mirrors) ? j.mirrors : []).filter((m) => m && typeof m.id === 'string' && Array.isArray(m.corners)
  && m.corners.length >= 4 && m.corners.length <= 12 && m.corners.every(okV3) && okV3(m.inside)).slice(0, 20)
  .map((m) => ({ id: m.id.slice(0, 24), corners: m.corners.map((q) => q.map(Number)), inside: m.inside.map(Number), created: typeof m.created === 'string' ? m.created.slice(0, 30) : null }));
export const nextFixSize = (r) => FIX_SIZES[(FIX_SIZES.indexOf(+r) + 1) % FIX_SIZES.length];
// the filming card for one spot, in steps (the same rules as docs/CAPTURE_GUIDE.md, "re-film only that spot")
export const fixSizeName = (r) => (r <= 0.3 ? 'small' : r <= 0.6 ? 'medium' : 'large');
export function fixGuide(f, k = 1) {
  const back = f.from ? Math.max(1.5, Math.min(4, Math.hypot(f.pos[0] - f.from[0], f.pos[2] - f.from[2]) * k + 1)) : 2.5;
  return [isPaint(f) ? `Only the painted area (about ${(2 * f.r * k).toFixed(1)} m across) is rebuilt; everything else stays.` : `Only the circle (about ${(2 * f.r * k).toFixed(1)} m across) is rebuilt; everything else stays.`,
    '1. Same phone, same grip, same video setting as the first walk.',
    '2. Same lights if you can. Colour is matched for you; sun patches and shadows are not.',
    `3. Start about ${back.toFixed(1)} m back, where the first walk passed.`,
    '4. Walk slowly around the spot for 20-40 s, at chest height, then waist height. Keep it in view.',
    '5. Send the clip with this spot.'].join('\n'); }
// ---- what the tour says aloud (16 Dec) ----
// A place's note without the "found by AI ..." remark: where a mark came from is for the search list and the admin, never for
// the guided walk's voice, its caption or the assistant's answers.
export const plainNote = (p) => String((p && p.note) || '').replace(/\s*(?:·\s*)?found by AI\b(?: in (?:\d+|one) (?:filmed )?views?)?(?:: check it)?\.?/gi, ' ').replace(/\s+/g, ' ').trim();
export const guideText = (p) => { const n = plainNote(p), card = String(p.card || '').replace(/\s+/g, ' ').trim();
  return p.category === 'help' && card ? card.slice(0, 320) : (/^(na|n\/a|-)?$/i.test(n) ? '' : n); };
// A place's name as a person would say it. Only names read off signs or given by the AI find are touched: "EMERGENCY EXIT" is
// "the emergency exit", "3 FLOOR" is "floor 3"; short codes (PSMB) stay. A name the admin typed is said as it is.
export function spokenName(p) { let n = String(p.name || '').trim(); if (p.source !== 'ai') return n;
  if (n === n.toUpperCase()) n = n.replace(/[A-Z]+/g, (w) => (/^(?:TO|OF|IN|ON|NO|THE|AND)$/.test(w) || (w.length > 3 && /[AEIOU]/.test(w)) ? w.toLowerCase() : w));
  const f = n.match(/^(\d+) floor$/i); if (f) return 'floor ' + f[1];
  if (/^[A-Z][a-z]/.test(n)) n = n[0].toLowerCase() + n.slice(1);
  if (/^(?:no|do|please|keep|push|pull)\b.* /i.test(n)) return 'the sign “' + n + '”';
  return /\d$/.test(n) || /^(?:the|a|an)\b/i.test(n) ? n : 'the ' + n; }
// The sentence said at a stop: one opening for the first, one for the last, and the place's own one in between (so they vary, and
// yet every sentence is known beforehand and can be recorded: voice_lines.mjs, v3/guide_voice.py).
export function guideSay(p, at) { const n = spokenName(p), t = guideText(p), mid = ['Next, ', 'Here is ', 'Now, ', 'This is '][[...String(p.id)].reduce((s, c) => (s * 31 + c.charCodeAt(0)) >>> 0, 7) % 4];
  if (p.source !== 'ai') return ((at === 'first' ? 'First stop: ' : at === 'last' ? 'Last stop: ' : 'Next: ') + n + '. ' + t).trim();   // a name typed by a person has no article: "Next: Main counter."
  return ((at === 'first' ? 'First, ' : at === 'last' ? 'And finally, ' : mid) + n + '. ' + t).trim(); }
export const isStop = (p) => !!(p && p.pos) && !/^using this tour$/i.test(p.name);
// The best of the device's voices for a language: the natural online ones first, the old desktop ones last (Windows hands the page
// "Microsoft David" before anything better). null when the device has none for that language.
export function bestVoice(voices, tag) { const t = String(tag).toLowerCase(), p = t.split('-')[0]; let best = null, top = -1e9;
  for (const v of voices || []) { const l = String(v.lang).replace('_', '-').toLowerCase(), n = String(v.name); if (l.split('-')[0] !== p) continue;
    const s = (l === t ? 20 : 0) + (/natural|neural/i.test(n) ? 60 : /premium|enhanced|siri/i.test(n) ? 50 : /google/i.test(n) ? 40 : 0) + (/neerja/i.test(n) ? 10 : 0)
      - (/^microsoft (?:david|zira|mark|hazel|george|susan|heera|ravi|hemant|kalpana)\b/i.test(n) ? 30 : 0) - (/espeak|compact/i.test(n) ? 50 : 0);
    if (s > top) { top = s; best = v; } }
  return best; }
// Long text in pieces of whole sentences: Chrome's online voices fall silent about 15 s into one utterance.
export function sayParts(text, max = 180) { const out = []; let cur = '';
  for (const w of String(text || '').replace(/\s+/g, ' ').trim().split(/(?<=[.!?।])\s+/).flatMap((s) => (s.length <= max ? [s] : s.match(new RegExp('.{1,' + max + '}(?:\\s|$)', 'g')) || [s]))) {
    const s = w.trim(); if (!s) continue; if (cur && (cur + ' ' + s).length > max) { out.push(cur); cur = s; } else cur = cur ? cur + ' ' + s : s; }
  if (cur) out.push(cur); return out; }
export const fmtLen = (m) => (m < 1 ? Math.round(m * 100) + ' cm' : m.toFixed(2) + ' m');
// search words of a place, as the object layer's `words`
export const poiWords = (p) => [p.name, p.category, p.note, p.linkLabel].filter(Boolean).join(' ').toLowerCase();

// ---- AI find: the region index (ai_find.py region_index: every SAM mask of every frame as a CLIP embedding + its place in the
// room) and the instant search over it. ai_find.search is the reference; tests/browser/poi_e2e.mjs checks both give the same.
export function halfToFloat(h) { const s = h & 0x8000 ? -1 : 1, e = (h >> 10) & 31, f = h & 1023;
  return e === 0 ? s * 2 ** -14 * (f / 1024) : e === 31 ? (f ? NaN : s * Infinity) : s * 2 ** (e - 15) * (1 + f / 1024); }
// regions.json + regions.f16 (float16 [count, dim], little-endian) -> { items [{f frame, p [x, y, z] metres}], E Float32Array, dim, n, prompt }
export function decodeRegions(meta, buf) { const u = new Uint16Array(buf), n = Math.min(meta.count, Math.floor(u.length / meta.dim)), E = new Float32Array(n * meta.dim);
  for (let i = 0; i < E.length; i++) E[i] = halfToFloat(u[i]);
  return { items: meta.items.slice(0, n), E, dim: meta.dim, n, prompt: meta.prompt || 'a photo of a {}' }; }
// Candidates {pos, frame, score} grouped by place, strongest first; a group counts (ok) when two different frames are in it:
// one view can be a reflection, a picture of the thing or a wrong match, two views landing on the same 40 cm are the thing.
export function agree(cands, radius = 0.4, minFrames = 2) { const out = [];
  cands.slice().sort((a, b) => b.score - a.score).forEach((c) => { let best = null, bd = Infinity;
    out.forEach((g) => { const d = Math.hypot(c.pos[0] - g.pos[0], c.pos[1] - g.pos[1], c.pos[2] - g.pos[2]); if (d <= radius && d < bd) { bd = d; best = g; } });
    if (best) { best.members.push(c); let w = 0; const p = [0, 0, 0];
      best.members.forEach((m) => { w += m.score; for (let k = 0; k < 3; k++) p[k] += m.pos[k] * m.score; }); best.pos = p.map((v) => v / w); }
    else out.push({ pos: c.pos.slice(), members: [c] }); });
  out.forEach((g) => { const per = new Map(); g.members.forEach((m) => per.set(m.frame, Math.max(per.has(m.frame) ? per.get(m.frame) : -Infinity, m.score)));
    const top = [...per.values()].sort((a, b) => b - a).slice(0, 2); g.frames = [...per.keys()].sort((a, b) => a - b);
    g.score = top.reduce((a, b) => a + b, 0) / top.length; g.ok = per.size >= minFrames; });
  return out.sort((a, b) => (a.ok === b.ok ? b.score - a.score : a.ok ? -1 : 1)); }
// q = the text embedding (unit length, R.dim numbers). A region counts when the words beat generic words on it by `margin`
// (its score minus items[i].c, the region's best score against "an object / things / stuff / a texture", stored by ai_find.py)
// and the score is above `floor`; raw CLIP scores alone say little. An index without c: what stands out in the room (mean +
// 2.5 x std). found = the best place seen from two frames; else near = the single best region ("not found, the closest-looking
// thing is there").
export function aiSearch(q, R, { top = 24, radius = 0.4, minFrames = 2, floor = 0.2, margin = 0.03 } = {}) {
  const n = R.n, d = R.dim, s = new Float64Array(n); if (!n) return { found: null, near: null, threshold: null };
  let mean = 0; for (let i = 0; i < n; i++) { let v = 0; for (let k = 0; k < d; k++) v += R.E[i * d + k] * q[k]; s[i] = v; mean += v; } mean /= n;
  let sd = 0; for (let i = 0; i < n; i++) sd += (s[i] - mean) ** 2; sd = Math.sqrt(sd / n);
  const has = R.items.every((it) => typeof it.c === 'number'), m = Float64Array.from(s, (v, i) => v - (has ? R.items[i].c : mean + 2.5 * sd - margin));
  const order = [...m.keys()].sort((a, b) => m[b] - m[a]).slice(0, top), r3 = (v) => Math.round(v * 1000) / 1000;
  const c = order.filter((i) => m[i] >= margin && s[i] >= floor).map((i) => ({ pos: R.items[i].p, frame: R.items[i].f, score: m[i], region: i }));
  const g = agree(c, radius, minFrames).filter((x) => x.ok), i0 = order[0];
  return { found: g.length ? { pos: g[0].pos.map(r3), score: g[0].score, frames: g[0].frames, regions: g[0].members.map((x) => x.region) } : null,
    near: { pos: R.items[i0].p, score: m[i0], frame: R.items[i0].f, region: i0 }, threshold: margin }; }

// ---- the route as a ribbon on the floor (owner, 16 Nov: a wide band with arrows, like AR navigation, not a thin line) ----
// fine = the route's points every ~0.25 m ([x, y, z], y = the floor). Returns the band's two edges and the distance along it.
export function ribbon(fine, width = 0.55) { const n = fine.length, L = [], R = [], s = [0], h = width / 2;
  for (let i = 0; i < n; i++) { const a = fine[Math.max(0, i - 1)], b = fine[Math.min(n - 1, i + 1)]; let tx = b[0] - a[0], tz = b[2] - a[2]; const l = Math.hypot(tx, tz) || 1; tx /= l; tz /= l;
    const p = fine[i]; L.push([p[0] + tz * h, p[1], p[2] - tx * h]); R.push([p[0] - tz * h, p[1], p[2] + tx * h]);
    if (i) s.push(s[i - 1] + Math.hypot(p[0] - fine[i - 1][0], p[2] - fine[i - 1][2])); }
  return { L, R, s, length: s[n - 1] || 0 }; }
// The point at distance d along the route, its direction, and the index of the route point before it.
export function along(fine, s, d) { const n = fine.length; if (n < 2) return null; d = Math.max(0, Math.min(s[n - 1], d)); let i = 1; while (i < n - 1 && s[i] < d) i++;
  const a = fine[i - 1], b = fine[i], seg = s[i] - s[i - 1] || 1, k = (d - s[i - 1]) / seg; let tx = b[0] - a[0], tz = b[2] - a[2]; const l = Math.hypot(tx, tz) || 1;
  return { p: [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k], t: [tx / l, tz / l], i: i - 1 }; }
// Arrow heads on the band, one every `gap` metres, pointing the way to go; `phase` (0..gap) slides them forward (animation).
// Each is a chevron as 6 floor points (outer V then inner V back), so it is drawn in perspective like the band itself.
export function chevrons(fine, s, width = 0.55, gap = 1.0, phase = 0, from = 0.5) { const out = [], w = width * 0.34, len = width * 0.42, thick = width * 0.2, end = s[s.length - 1] || 0;
  for (let d = from + ((phase % gap) + gap) % gap; d < end - 0.3; d += gap) { const q = along(fine, s, d); if (!q) break; const [tx, tz] = q.t, [x, y, z] = q.p;
    const pt = (f, side) => [x + tx * f + tz * side, y + 0.005, z + tz * f - tx * side];   // f metres ahead, `side` metres to the left
    out.push({ at: d, i: q.i, pts: [pt(-len / 2, w), pt(len / 2, 0), pt(-len / 2, -w), pt(-len / 2 - thick, -w), pt(len / 2 - thick, 0), pt(-len / 2 - thick, w)] }); }
  return out; }
// Is the floor point b hidden from a (the camera, [x, z]) by a wall? walls = [[x1, z1, x2, z2], ...] (walls.json). A route part
// behind a wall is drawn as a dashed ghost, not as if it lay on this side of the wall.
export function behindWall(a, b, walls) { const dx = b[0] - a[0], dz = b[1] - a[1];
  for (const w of walls) { const ex = w[2] - w[0], ez = w[3] - w[1], den = dx * ez - dz * ex; if (Math.abs(den) < 1e-9) continue;
    const t = ((w[0] - a[0]) * ez - (w[1] - a[1]) * ex) / den, u = ((w[0] - a[0]) * dz - (w[1] - a[1]) * dx) / den;
    if (t > 0.02 && t < 0.98 && u >= 0 && u <= 1) return true; }
  return false; }
// Which route points the camera at `cam` [x, z] cannot see: behind a wall (walls.json), or, without walls, with no free line
// over the walkable grid. Points within `near` metres always count as seen (the band under the visitor's feet).
export function hiddenParts(fine, cam, walls, nav, near = 0.8) { return fine.map((p) => { if (Math.hypot(p[0] - cam[0], p[2] - cam[1]) < near) return false;
    if (walls && walls.length) return behindWall(cam, [p[0], p[2]], walls); return nav ? !sight(nav, cellOf(nav, cam[0], cam[1]), cellOf(nav, p[0], p[2])) : false; }); }   // cells, not metres (27 Nov: every far point counted as hidden)
// Walking time for a distance, in words ("20 s", "2 min"): 1.2 m/s, the usual indoor pace.
export const walkTime = (m) => { const t = m / 1.2; return t < 10 ? Math.max(1, Math.round(t)) + ' s' : t < 55 ? Math.round(t / 5) * 5 + ' s' : Math.round(t / 60) + ' min'; };


// ---- the next instruction, in words (12 Dec): "In 4 m, turn left at Electrical panel 2", the way Google Maps walking reads -----
// pts: the route as planned from where the visitor stands ([x, y, z], model units; pts[0] is their snapped cell). cam [x, z],
// fwd [fx, fz]: where they stand and look. places [{name, pos}] (landmarks: the nearest within 2 m of a turn names it), goal
// {name, pos}. toM: model units -> metres. Turns under 30 degrees are not turns. Left and right as the route arrow draws them
// (+ = right: the angle from the x axis towards z grows). Returns { key, text, say, dist } or null; key changes only when the
// instruction does, so speech says each one once, plus once more as "now" when the turn is under 2 m away.
export function nextTurn(pts, cam, fwd, places, goal, toM = (x) => x) {
  if (!pts || pts.length < 2 || !cam || !fwd) return null;
  const ang = (a, b) => { let d = Math.atan2(b[1], b[0]) - Math.atan2(a[1], a[0]); while (d > Math.PI) d -= 2 * Math.PI; while (d < -Math.PI) d += 2 * Math.PI; return d * 180 / Math.PI; };
  const side = (d) => d > 0 ? 'right' : 'left', word = (d) => { const a = Math.abs(d); return a < 60 ? 'bear ' + side(d) : a < 135 ? 'turn ' + side(d) : 'turn sharply ' + side(d); };
  const near = (p, skip) => { let best = null, bd = 2.0; for (const q of places || []) { if (!q || !q.pos || !q.name || q.name === skip) continue;
      const d = toM(Math.hypot(q.pos[0] - p[0], q.pos[2] - p[2])); if (d < bd) { bd = d; best = q.name; } } return best; };
  const metres = (m) => m < 10 ? (Math.round(m * 2) / 2).toFixed(m < 2 ? 1 : 0).replace(/\.0$/, '') : String(Math.round(m));
  // where along the route the visitor is: the first point more than 0.6 m away (the arrow's own rule)
  let k = 1; while (k < pts.length - 1 && toM(Math.hypot(pts[k][0] - cam[0], pts[k][2] - cam[1])) < 0.6) k++;
  const leg = [pts[k][0] - cam[0], pts[k][2] - cam[1]], face = ang(fwd, leg), name = goal && goal.name ? goal.name : 'your destination';
  if (Math.abs(face) > 50 && toM(Math.hypot(leg[0], leg[1])) > 0.3) {                       // facing the wrong way first
    const t = Math.abs(face) > 150 ? 'Turn around' : 'Turn ' + side(face); return { key: 'face:' + t, text: t, say: t, dist: 0 }; }
  let dist = toM(Math.hypot(leg[0], leg[1]));
  for (let i = k; i < pts.length - 1; i++) {
    const a = [pts[i][0] - pts[i - 1][0], pts[i][2] - pts[i - 1][2]], b = [pts[i + 1][0] - pts[i][0], pts[i + 1][2] - pts[i][2]];
    if (Math.hypot(a[0], a[1]) > 1e-6 && Math.hypot(b[0], b[1]) > 1e-6) { const d = ang(a, b);
      if (Math.abs(d) >= 30) { const lm = near(pts[i], goal && goal.name), w = word(d), at = lm ? ' at ' + lm : '', now = dist < 2;
        const text = now ? w[0].toUpperCase() + w.slice(1) + at : `In ${metres(dist)} m, ${w}${at}`;
        return { key: `turn:${i}:${now ? 'now' : 'ahead'}`, text, say: text, dist }; } }
    dist += toM(Math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][2] - pts[i][2])); }
  // no turn left: the destination, ahead or to one side of the last stretch
  const last = pts[pts.length - 1], prev = pts.length > 1 ? pts[pts.length - 2] : null, g = goal && goal.pos;
  let where = 'ahead'; if (g && prev) { const lg = [last[0] - prev[0], last[2] - prev[2]], to = [g[0] - last[0], g[2] - last[2]];
    if (Math.hypot(lg[0], lg[1]) > 1e-6 && toM(Math.hypot(to[0], to[1])) > 0.4) { const d = ang(lg, to); if (Math.abs(d) > 35) where = 'on your ' + side(d); } }
  const text = dist < 2 ? `${name} is here, ${where}` : `Go straight ${metres(dist)} m. ${name} is ${where}`;
  return { key: 'end:' + (dist < 2 ? 'here' : 'ahead'), text, say: text, dist }; }
