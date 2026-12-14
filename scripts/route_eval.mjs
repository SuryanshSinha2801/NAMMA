// Route check for a published or local tour: plan every ordered pair of places and prove each route stays on the walkable floor.
// The same test Claudus publishes as "552/552 routes" (scripts/nav_eval.mjs in their repo), run on our own planner and grid:
//   - every ordered pair of places (n * (n - 1) routes), normal and step-free
//   - every route sampled every 2.5 cm: each sample must be on a walkable cell (the grid already keeps the body radius off
//     obstacles), and no two neighbouring samples may differ in floor height by more than a step (STEP_MAX)
//   - minimum clearance to the nearest obstacle (body radius + cells to the nearest blocked cell), detour (route / straight line)
//     and planning time per route
// Usage: NODE_NO_WARNINGS=1 node scripts/route_eval.mjs <tour folder or https://.../tour/> [out.json]
// Prints one headline line and writes the full report (default <folder>/route_check.json for a local folder).
import { readFile, writeFile } from 'node:fs/promises';
import { performance } from 'node:perf_hooks';
import { decodeNav, route, walkable, STEP_MAX } from '../colab/real_scenes/final/poi_core.js';

const src = process.argv[2]; if (!src) { console.error('usage: node scripts/route_eval.mjs <tour folder or url> [out.json]'); process.exit(2); }
const web = /^https?:\/\//.test(src), base = src.endsWith('/') ? src : src + '/';
const get = async (f) => JSON.parse(web ? await (await fetch(new URL(f, base))).text() : await readFile(base + f, 'utf8'));

const navJ = await get('nav.json'), nav = await decodeNav(navJ);
let places = [];                                         // the tour's own places (pois.json, edited) and the AI-found ones (pois_ai.json)
for (const f of ['pois.json', 'pois_ai.json']) { try { const p = await get(f); for (const q of (Array.isArray(p) ? p : p.pois || []))
  if (q && Array.isArray(q.pos) && q.name && !places.some((o) => o.id && o.id === q.id)) places.push(q); } catch { } }
const cellOf = (x, z) => [Math.floor((x - nav.x0) / nav.cell), Math.floor((z - nav.z0) / nav.cell)];
const radius = navJ.radius || 0;
const pct = (a, q) => { if (!a.length) return null; const s = [...a].sort((x, y) => x - y); return s[Math.min(s.length - 1, Math.floor(q * (s.length - 1) + 0.5))]; };
const r2 = (v) => v == null ? null : Math.round(v * 100) / 100;

function check(pts) {                                    // samples off the walkable floor, steps over STEP_MAX, minimum clearance (m)
  let off = 0, steep = 0, minC = Infinity, n = 0, prevY = null;
  for (let i = 1; i < pts.length; i++) {
    const [ax, ay, az] = pts[i - 1], [bx, by, bz] = pts[i], L = Math.hypot(bx - ax, bz - az), k = Math.max(1, Math.ceil(L / 0.025));
    for (let j = i === 1 ? 0 : 1; j <= k; j++) {
      const t = j / k, x = ax + (bx - ax) * t, z = az + (bz - az) * t, [ix, iz] = cellOf(x, z); n++;
      if (!walkable(nav, ix, iz)) { off++; continue; }
      const c = iz * nav.w + ix; minC = Math.min(minC, radius + (nav.clear[c] - 0.5) * nav.cell);
      const y = nav.floor ? nav.floor[c] : 0; if (prevY != null && Math.abs(y - prevY) > STEP_MAX) steep++; prevY = y; } }
  return { off, steep, minC: minC === Infinity ? null : Math.max(0, minC), n };
}

function run(stepFree) {
  const rows = []; let ok = 0, unreachable = 0, stepsOnly = 0, offSamples = 0, steepSamples = 0, samples = 0;
  for (const a of places) for (const b of places) { if (a === b) continue;
    const t0 = performance.now(), r = route(nav, [a.pos[0], a.pos[2]], [b.pos[0], b.pos[2]], 3, stepFree ? { stepFree: true } : undefined), ms = performance.now() - t0;
    if (!r.ok) { if (r.reason === 'steps-only') stepsOnly++; else unreachable++; rows.push({ from: a.name, to: b.name, ok: false, reason: r.reason, ms: r2(ms) }); continue; }
    const c = check(r.points), P = r.points, straight = Math.hypot(P[P.length - 1][0] - P[0][0], P[P.length - 1][2] - P[0][2]);   // between the snapped ends
    ok++; offSamples += c.off; steepSamples += c.steep; samples += c.n;
    rows.push({ from: a.name, to: b.name, ok: true, length: r2(r.length), detour: straight > 0.5 ? r2(r.length / straight) : null, clearance: r2(c.minC),
                off: c.off, steep: c.steep, steps: r.steps, ms: r2(ms) }); }
  const good = rows.filter((x) => x.ok), det = good.map((x) => x.detour).filter((x) => x != null), cl = good.map((x) => x.clearance).filter((x) => x != null);
  return { pairs: rows.length, routed: ok, unreachable, steps_only: stepsOnly, samples, samples_off_floor: offSamples, samples_over_step: steepSamples,
           clean: good.filter((x) => !x.off && !x.steep).length, clearance_min: r2(cl.length ? Math.min(...cl) : null), clearance_median: r2(pct(cl, 0.5)),
           detour_median: r2(pct(det, 0.5)), detour_p95: r2(pct(det, 0.95)), ms_median: r2(pct(rows.map((x) => x.ms), 0.5)), ms_max: r2(Math.max(0, ...rows.map((x) => x.ms))), rows };
}

const normal = run(false), stepFree = nav.floor ? run(true) : null;
const report = { tour: src, places: places.length, grid: { cell: nav.cell, w: nav.w, h: nav.h, walkable_cells: navJ.walkable, body_radius: radius, levels: !!nav.floor },
                 normal, step_free: stepFree, at: new Date().toISOString() };
const head = `${normal.clean}/${normal.pairs} routes clean (${normal.routed} found, ${normal.samples_off_floor} of ${normal.samples} samples off the floor, ` +
  `${normal.samples_over_step} over a step); clearance min ${normal.clearance_min} m; detour median ${normal.detour_median}, p95 ${normal.detour_p95}; ` +
  `planning median ${normal.ms_median} ms, max ${normal.ms_max} ms` + (stepFree ? `; step-free ${stepFree.routed}/${stepFree.pairs} (${stepFree.steps_only} need steps)` : '');
report.headline = head; console.log(head);
const out = process.argv[3] || (web ? null : base + 'route_check.json');
if (out) await writeFile(out, JSON.stringify(report, null, 1));
if (normal.unreachable || normal.samples_off_floor || normal.samples_over_step) process.exitCode = 1;
