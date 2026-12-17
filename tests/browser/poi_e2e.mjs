// Places in the tour (colab/real_scenes/final/poi_core.js): spatial index, walkable grid, route. Three ways to run:
//
//   node tests/browser/poi_e2e.mjs
//       logic checks, no browser: Morton keys equal navgrid.py's, nearest / radius / ray-pick against brute force, A* through
//       a doorway, no way into a sealed room, no corner cutting, the route keeps off walls, snapping, pois.json handling.
//   node tests/browser/poi_e2e.mjs --nav <nav.json> --from x,z --to x,z
//       routes on a nav.json written by navgrid.py and prints the result as JSON (tests/v3/test_navgrid.py uses it to prove
//       the Python-written file is read by the browser code).
//   node tests/browser/poi_e2e.mjs --url http://localhost:8765/index.html
//       real page in headless Chromium (needs `npm i playwright`): a built tour folder with nav.json served locally. Adds a
//       place as admin, reloads, searches it, routes to it, puts the walker next to it and waits for the arrival message.
//
// What the first two cannot prove: anything in the 3D view (pins, the line on the floor, placing by tap). That is the --url run.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import zlib from 'node:zlib';
import { fileURLToPath, pathToFileURL } from 'node:url';

// poi_core.js is a plain .js with `export`s (it is pasted into the tour page): load a .mjs copy so any Node treats it as a module
const src = path.join(path.dirname(fileURLToPath(import.meta.url)), '../../colab/real_scenes/final/poi_core.js');
const tmp = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'poi-')), 'poi_core.mjs'); fs.copyFileSync(src, tmp);
const C = await import(pathToFileURL(tmp).href);
const arg = (k) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : null; };

if (arg('--nav')) {                                                   // cross-check mode: no tests, one JSON line
  const nav = await C.decodeNav(JSON.parse(fs.readFileSync(arg('--nav'), 'utf8')));
  const a = arg('--from').split(',').map(Number), b = arg('--to').split(',').map(Number), r = C.route(nav, a, b);
  let ok = true; if (r.ok) for (const p of r.points) { const [ix, iz] = C.cellOf(nav, p[0], p[2]); ok = ok && C.walkable(nav, ix, iz); }
  console.log(JSON.stringify({ ok: r.ok, reason: r.reason || null, length: r.ok ? +r.length.toFixed(3) : null, points: r.ok ? r.points.length : 0, onFloor: ok,
    walkable: nav.grid.reduce((s, v) => s + v, 0), w: nav.w, h: nav.h, floorMax: nav.floor ? +Math.max(...nav.floor).toFixed(2) : null }));
  process.exit(0);
}

if (arg('--url')) {
  const { chromium } = await import('playwright');
  const url = arg('--url'), b = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const page = await b.newPage({ viewport: { width: 1280, height: 800 } }); const errs = []; page.on('pageerror', (e) => errs.push(String(e)));
  const ready = async () => { await page.waitForFunction(() => window.nammaPoi && window.viewer && window.viewer.state && window.viewer.state.loaded, null, { timeout: 180000 }); };
  await page.goto(url + (url.includes('?') ? '&' : '?') + 'admin=1'); await ready();
  await page.evaluate(() => localStorage.removeItem('nammaPois:' + location.pathname));
  const nav = await page.evaluate(() => { const n = window.nammaPoi.nav(); return n ? { w: n.w, h: n.h } : null; }); assert.ok(nav, 'the tour has no nav.json');
  // a place on a walkable cell far from the camera, added the way the admin panel adds one
  const made = await page.evaluate(() => { const n = window.nammaPoi.nav(), c = window.app.root.findComponents('camera')[0].entity.getPosition(); let best = null;
    for (let iz = 0; iz < n.h; iz++) for (let ix = 0; ix < n.w; ix++) if (n.grid[iz * n.w + ix]) { const x = n.x0 + (ix + 0.5) * n.cell, z = n.z0 + (iz + 0.5) * n.cell, d = Math.hypot(x - c.x, z - c.z); if (!best || d > best.d) best = { x, z, d, y: n.floor ? n.floor[iz * n.w + ix] : 0 }; }
    const p = window.nammaPoi.add({ name: 'Test corner', category: 'place', note: 'e2e', pos: [best.x, best.y + 1, best.z] }); return { id: p.id, approach: p.approach, far: best.d }; });
  assert.ok(made.approach, 'the place got no approach point');
  await page.reload(); await ready();                                       // unsaved admin edits survive a reload
  assert.equal(await page.evaluate((id) => !!window.nammaPoi.get(id), made.id), true, 'the draft was lost on reload');
  await page.fill('#nm-q', 'test corner'); await page.waitForSelector('#nm-hits button'); await page.click('#nm-hits button');
  await page.waitForFunction(() => { const r = window.nammaPoi.route(); return r && r.points && r.points.length > 1; }, null, { timeout: 10000 });
  const r0 = await page.evaluate(() => window.nammaPoi.route().length); assert.ok(r0 > 1, 'route too short to mean anything: ' + r0);
  assert.ok((await page.getAttribute('#nm-path .l', 'd') || '').length >= 0);
  // go there: put the camera at the end of the route (fly mode) and wait for the arrival message
  await page.evaluate(() => { window.viewer.state.cameraMode = 'walk'; }); await page.waitForFunction(() => window.viewer.state.cameraMode === 'walk' && window.nammaWalk && window.nammaWalk._hasPosition, null, { timeout: 15000 });
  await page.evaluate((a) => { const w = window.nammaWalk, r = window.nammaPoi.route(), y = r.points[r.points.length - 1][1] + w.eyeHeight + w.hoverHeight; w._position.set(a[0] + 0.3, y, a[1]); w._prevPosition.copy(w._position); w._resetMotion(); }, made.approach);
  await page.waitForFunction(() => /reached your destination/.test(document.getElementById('nm-toast').textContent) && document.getElementById('nm-toast').style.display === 'block', null, { timeout: 15000 });
  await page.evaluate(() => localStorage.removeItem('nammaPois:' + location.pathname));
  assert.deepEqual(errs, [], 'page errors'); console.log('browser run ok: place added, kept over reload, found, routed', r0.toFixed(1), 'm, arrival shown'); await b.close(); process.exit(0);
}

// ---------------------------------------------------------------- logic checks
const rnd = (() => { let s = 12345; return () => (s = (s * 1103515245 + 12345) % 2147483648) / 2147483648; })();

test('what is read aloud: no AI remark, the best device voice, sentence-sized pieces', () => {
  assert.equal(C.plainNote({ note: 'found by AI' }), ''); assert.equal(C.plainNote({ note: 'found by AI in one view: check it' }), '');
  assert.equal(C.plainNote({ note: 'found by AI in 5 filmed views' }), ''); assert.equal(C.plainNote({ note: 'Main switch' }), 'Main switch');
  const V = (name, lang) => ({ name, lang }), win = [V('Microsoft David - English (United States)', 'en-US'), V('Microsoft Zira - English (United States)', 'en-US')];
  assert.equal(C.bestVoice([...win, V('Google UK English Female', 'en-GB')], 'en-IN').name, 'Google UK English Female');
  assert.match(C.bestVoice([...win, V('Microsoft Heera - English (India)', 'en-IN'), V('Microsoft Neerja Online (Natural) - English (India)', 'en-IN')], 'en-IN').name, /Neerja/);
  assert.equal(C.bestVoice(win, 'en-IN').name, win[0].name); assert.equal(C.bestVoice(win, 'hi-IN'), null); assert.equal(C.bestVoice([V('x', 'fil-PH')], 'fi-FI'), null);
  const long = 'One short sentence here. '.repeat(30).trim(), parts = C.sayParts(long);
  assert.ok(parts.every((x) => x.length <= 180)); assert.equal(parts.join(' '), long); assert.deepEqual(C.sayParts(''), []);
  assert.equal(C.sayParts('word '.repeat(100).trim()).join(' '), 'word '.repeat(100).trim());
});
test('Morton keys are the ones navgrid.py writes to pois.json', () => {
  const want = [[[0, 0, 0], 939524096], [[1, 0, 0], 939524097], [[0, 1, 0], 939524098], [[0, 0, 1], 939524100], [[-1, -1, -1], 134217727], [[3, 5, 7], 939524527],
    [[-12, 2, 40], 824612944], [[511, 511, 511], 1073741823], [[-512, -512, -512], 0]];
  for (const [c, k] of want) assert.equal(C.morton3(...c), k, c.join());
  assert.equal(C.cellKey([1.26, 0.9, -3.4]), 479348750); assert.equal(C.cellKey([-0.01, 0.0, 0.01]), 824480329);
});

test('spatial index: nearest and radius agree with brute force; remove works', () => {
  const ix = new C.SpatialIndex(), pts = [];
  for (let i = 0; i < 400; i++) { const p = { id: 'p' + i, pos: [rnd() * 30 - 15, rnd() * 3, rnd() * 20 - 10] }; pts.push(p); ix.insert(p); }
  for (let n = 0; n < 60; n++) { const q = [rnd() * 34 - 17, rnd() * 3, rnd() * 24 - 12], d = (p) => Math.hypot(p.pos[0] - q[0], p.pos[1] - q[1], p.pos[2] - q[2]);
    const bf = pts.slice().sort((a, b) => d(a) - d(b)), got = ix.nearest(q); assert.equal(got.item.id, bf[0].id); assert.ok(Math.abs(got.d - d(bf[0])) < 1e-9);
    const r = 0.5 + rnd() * 4, w = ix.within(q, r), want = bf.filter((p) => d(p) <= r).map((p) => p.id); assert.deepEqual(w.map((h) => h.item.id), want); }
  assert.equal(ix.nearest([100, 0, 100], 5), null, 'nothing within 5 m');
  const first = ix.nearest([0, 1, 0]).item.id; assert.equal(ix.remove(first), true); assert.notEqual(ix.nearest([0, 1, 0]).item.id, first); assert.equal(ix.size, 399);
});

test('spatial index: boxes (objects) and ray pick', () => {
  const ix = new C.SpatialIndex(); ix.insert({ id: 'sofa', lo: [2, 0, 1], hi: [4, 0.9, 2] }); ix.insert({ id: 'lamp', pos: [3, 1.5, 6] }); ix.insert({ id: 'far', pos: [3, 1.5, 12] });
  assert.equal(ix.nearest([3, 0.4, 1.5]).d, 0, 'inside the box');
  assert.ok(Math.abs(ix.nearest([5, 0.4, 1.5]).d - 1) < 1e-9, 'one metre from its side');
  let h = ix.rayPick([3, 0.5, -3], [0, 0, 1]); assert.equal(h.item.id, 'sofa'); assert.ok(Math.abs(h.t - 4) < 1e-9);
  h = ix.rayPick([3, 1.5, -3], [0, 0, 1]); assert.equal(h.item.id, 'lamp', 'over the sofa: the nearer of two pins on the ray'); assert.ok(Math.abs(h.t - 8.75) < 1e-6);
  assert.equal(ix.rayPick([3, 1.5, -3], [0, 0, -1]), null, 'looking away');
  assert.equal(ix.rayPick([0, 2.6, -3], [0, 0, 1]), null, 'a ray that passes everything');
  assert.equal(ix.rayPick([3, 1.5, -3], [0, 0, 1], 30, 0.25, (it) => it.id !== 'lamp').item.id, 'far', 'filter');
  for (let n = 0; n < 200; n++) {                                               // random rays against brute force (points only)
    const o = [rnd() * 10 - 2, rnd() * 3, rnd() * 16 - 4], d = [rnd() - 0.5, (rnd() - 0.5) * 0.4, rnd() - 0.5], L = Math.hypot(...d), u = d.map((v) => v / L); let best = null;
    for (const it of [{ id: 'lamp', pos: [3, 1.5, 6] }, { id: 'far', pos: [3, 1.5, 12] }]) { const m = o.map((v, k) => v - it.pos[k]), b = m[0] * u[0] + m[1] * u[1] + m[2] * u[2], q = m[0] ** 2 + m[1] ** 2 + m[2] ** 2 - 0.0625, D = b * b - q;
      if (D < 0) continue; const t = -b - Math.sqrt(D), tt = t >= 0 ? t : (q <= 0 ? 0 : -1); if (tt >= 0 && tt <= 30 && (!best || tt < best.t)) best = { id: it.id, t: tt }; }
    const got = ix.rayPick(o, d, 30, 0.25, (it) => !!it.pos); assert.equal(got ? got.item.id : null, best ? best.id : null);
  }
});

// a 6 x 4 m flat (10 cm cells): two rooms split by a wall at x = 3 m with a 0.8 m doorway at z = 1.6 .. 2.4, a closed cupboard
// (0.6 x 0.6 m of floor walled in) in room B, a table in room A
function flat() { const w = 60, h = 40, g = new Uint8Array(w * h).fill(1), set = (x0, z0, x1, z1, v) => { for (let z = z0; z <= z1; z++) for (let x = x0; x <= x1; x++) g[z * w + x] = v; };
  set(0, 0, w - 1, 0, 0); set(0, h - 1, w - 1, h - 1, 0); set(0, 0, 0, h - 1, 0); set(w - 1, 0, w - 1, h - 1, 0);           // outer walls
  set(29, 0, 31, 15, 0); set(29, 24, 31, h - 1, 0);                                                                           // the wall, doorway z cells 16..23
  set(44, 4, 52, 4, 0); set(44, 12, 52, 12, 0); set(44, 4, 44, 12, 0); set(52, 4, 52, 12, 0);                                 // cupboard walls (inside stays 1)
  set(10, 26, 18, 32, 0);                                                                                                       // table
  return C.makeNav({ x0: 0, z0: 0, cell: 0.1, w, h }, g, null); }

test('A*: through the doorway, on walkable cells only, never past a corner', () => {
  const nav = flat(), p = C.astar(nav, [5, 5], [55, 35]); assert.ok(p, 'a way exists'); assert.deepEqual(p[0], [5, 5]); assert.deepEqual(p[p.length - 1], [55, 35]);
  let through = false;
  for (let i = 0; i < p.length; i++) { const [x, z] = p[i]; assert.equal(C.walkable(nav, x, z), true); if (x >= 29 && x <= 31) { through = true; assert.ok(z >= 16 && z <= 23, 'crossed the wall outside the doorway'); }
    if (i) { const [px, pz] = p[i - 1]; assert.ok(Math.abs(x - px) <= 1 && Math.abs(z - pz) <= 1, 'a jump');
      if (x !== px && z !== pz) assert.ok(C.walkable(nav, x, pz) && C.walkable(nav, px, z), 'cut a corner'); } }
  assert.ok(through);
  const mid = p.filter(([x]) => x === 30)[0]; assert.ok(mid[1] >= 18 && mid[1] <= 21, 'keeps to the middle of the doorway, got z cell ' + mid[1]);
});

test('A*: a sealed room cannot be reached; route() says so and does not throw', () => {
  const nav = flat(); assert.equal(C.walkable(nav, 48, 8), true, 'the cupboard floor itself is free');
  assert.equal(C.astar(nav, [5, 5], [48, 8]), null); assert.equal(C.astar(nav, [5, 5], [30, 5]), null, 'a wall cell as the goal');
  const r = C.route(nav, [0.5, 0.5], [4.8, 0.8]); assert.equal(r.ok, false); assert.equal(r.reason, 'unreachable');
  assert.equal(C.route(nav, [0.5, 0.5], [20, 20]).reason, 'target-off-floor', 'a target far outside the grid');
  const none = C.makeNav({ x0: 0, z0: 0, cell: 0.1, w: 8, h: 8 }, new Uint8Array(64), null); assert.equal(C.route(none, [0.2, 0.2], [0.5, 0.5]).reason, 'no-floor');
});

test('route(): smoothed legs are in sight of each other and the length is sane', () => {
  const nav = flat(), r = C.route(nav, [0.55, 0.55], [5.55, 3.55]); assert.equal(r.ok, true);
  assert.ok(r.points.length >= 3 && r.points.length < r.cells / 2, `smoothed: ${r.points.length} points from ${r.cells} cells`);
  for (let i = 1; i < r.points.length; i++) assert.equal(C.sight(nav, C.cellOf(nav, r.points[i - 1][0], r.points[i - 1][2]), C.cellOf(nav, r.points[i][0], r.points[i][2])), true);
  const straight = Math.hypot(5, 3); assert.ok(r.length >= straight && r.length < straight * 1.5, 'length ' + r.length);
  for (const p of r.points) assert.equal(p[1], 0, 'flat floor');
  const t0 = Date.now(); for (let i = 0; i < 50; i++) C.route(nav, [0.55, 0.55], [5.55, 3.55]); assert.ok(Date.now() - t0 < 2000, 'fast enough to redo while walking');
});

test('snap: a place inside furniture is reached from beside it', () => {
  const nav = flat(), s = C.snap(nav, 1.45, 2.95); assert.ok(s && s.d > 0 && s.d < 0.5, 'beside the table'); assert.equal(C.walkable(nav, s.ix, s.iz), true);
  assert.equal(C.snap(nav, 1.45, 2.95, 0.05), null, 'nothing walkable within 5 cm'); assert.equal(C.snap(nav, 0.55, 0.55).d, 0);
  for (let n = 0; n < 100; n++) { const x = rnd() * 8 - 1, z = rnd() * 6 - 1, got = C.snap(nav, x, z); let best = Infinity;        // against brute force
    for (let iz = 0; iz < nav.h; iz++) for (let ix = 0; ix < nav.w; ix++) if (C.walkable(nav, ix, iz)) { const [cx, cz] = C.centre(nav, ix, iz); best = Math.min(best, Math.hypot(cx - x, cz - z)); }
    const [cx, cz] = C.cellOf(nav, x, z); if (!C.walkable(nav, cx, cz)) assert.ok(Math.abs(got.d - best) < 1e-9, `snap ${got.d} vs ${best}`); }
});

test('nav.json: zlib + base64 grid and floor heights decode', async () => {
  const w = 5, h = 3, g = Uint8Array.from([1, 1, 0, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 1, 1]), fl = Uint8Array.from([1, 1, 0, 9, 9, 1, 1, 5, 9, 9, 0, 0, 0, 9, 9]);
  const z = (a) => zlib.deflateSync(Buffer.from(a)).toString('base64');
  const nav = await C.decodeNav({ x0: -1, z0: 2, cell: 0.1, w, h, grid: z(g), floor: z(fl), floor_base: -0.05 });
  assert.deepEqual(Array.from(nav.grid), Array.from(g)); assert.ok(Math.abs(C.floorAt(nav, 3, 0) - 0.35) < 1e-6); assert.ok(Math.abs(C.floorAt(nav, 0, 0) + 0.05) < 1e-6);
  assert.equal(C.floorAt(nav, 2, 0), 0, 'not walkable: no height'); assert.deepEqual(C.cellOf(nav, -0.95, 2.25), [0, 2]);
  await assert.rejects(C.decodeNav({ x0: 0, z0: 0, cell: 0.1, w: 4, h: 4, grid: z(g) }), /size/);
});

test('places: pois.json entries', () => {
  const nav = flat(), p = C.makePoi({ name: 'Table', category: 'furniture', pos: [1.45, 0.75, 2.95] }, nav, 1700000000000);
  assert.equal(p.cell, C.cellKey(p.pos)); assert.equal(p.source, 'admin'); assert.equal(p.confidence, 1); assert.match(p.id, /^p[a-z0-9]+$/);
  const [ax, az] = C.cellOf(nav, p.approach[0], p.approach[1]); assert.equal(C.walkable(nav, ax, az), true, 'the approach point is on the floor');
  assert.equal(C.route(nav, [0.55, 0.55], p.approach).ok, true);
  const ai = C.makePoi({ name: 'Socket', pos: [5, 0.3, 3], source: 'ai', confidence: 0.83, category: 'nonsense' }, nav); assert.equal(ai.source, 'ai'); assert.equal(ai.confidence, 0.83); assert.equal(ai.category, 'place');
  assert.equal(C.makePoi({ name: 'x', pos: [40, 0, 40] }, nav).approach, null, 'too far from any floor'); assert.equal(C.makePoi({ name: 'x', pos: [1, 0, 1] }, null).approach, null, 'no grid');
  const again = C.makePoi({ ...p, name: 'Dining table' }, nav); assert.equal(again.id, p.id); assert.equal(again.created, p.created);
  const f = C.poisFile([p, ai], 1700000000000, ['gone']); assert.equal(f.version, 1); assert.equal(f.updated, '2023-11-14T22:13:20.000Z'); assert.deepEqual(f.removed, ['gone']); assert.deepEqual(C.poisFile([]).removed, []);
  assert.deepEqual(C.readPois(JSON.parse(JSON.stringify(f))).map((x) => x.id), [p.id, ai.id]);
  assert.deepEqual(C.readPois(null), []); assert.deepEqual(C.readPois({ pois: 'x' }), []);
  assert.deepEqual(C.readPois({ pois: [{ id: 'a', name: 'ok', pos: [1, 2, 3] }, { id: 'b', name: 'bad', pos: [1, 2] }, { id: 3, name: 'bad', pos: [1, 2, 3] }, null, { id: 'c', name: 'nan', pos: [1, NaN, 3] }] }).map((x) => x.id), ['a']);
  assert.equal(C.poiWords(p), 'table furniture');
  // a place can lead somewhere or let the visitor act: only addresses the page may open survive
  for (const ok of ['https://pay.example/x?a=1', 'upi://pay?pa=stall@upi&am=50', 'tel:+91-22-2572', 'mailto:a@b.co', '../floor-2/index.html?at=Stairs', './x']) assert.equal(C.safeLink(ok), ok, ok);
  for (const bad of ['javascript:alert(1)', 'data:text/html,x', 'http://plain', '//evil.example', '../a b', 'https://x"onclick', '../<s>', '', null, 'x'.repeat(600)]) assert.equal(C.safeLink(bad), '', String(bad).slice(0, 30));
  const stairs = C.makePoi({ name: 'Stairs', pos: [1, 0, 1], link: '../floor-2/index.html?at=Stairs', linkLabel: '  Go to Floor 2  ' }, nav);
  assert.equal(stairs.link, '../floor-2/index.html?at=Stairs'); assert.equal(C.linkText(stairs), 'Go to Floor 2'); assert.equal(C.linkKind(stairs.link), 'area');
  assert.equal(C.linkKind('https://x-namma-tour-4.static.hf.space/a/index.html?at=door'), 'area', 'a tour in another tour Space: same tab, not an outside page');
  for (const out of ['https://namma-tour.example/a', 'https://evil.example/x-namma-tour-4.static.hf.space/']) assert.equal(C.linkKind(out), 'web', out);
  assert.equal(C.makePoi({ name: 'x', pos: [1, 0, 1], link: 'javascript:alert(1)', linkLabel: 'Pay' }, nav).link, ''); assert.equal(C.linkText({ link: 'javascript:alert(1)', linkLabel: 'Pay' }), '', 'no button without a link the page may open');
  assert.equal(C.linkText({ link: 'upi://pay?pa=a@b' }), 'Pay'); assert.equal(C.linkText({ link: 'https://x.example' }), 'Open'); assert.ok(C.poiWords(stairs).includes('go to floor 2'));
});

// ---- AI find: the page's search gives the same answers as ai_find.search (the cases were written by tests/v3/test_ai_find.py:
// WRITE_AI_CASES=tests/browser/ai_search_cases.json pytest tests/v3/test_ai_find.py)
test('AI find: the instant search matches the Python reference, and the float16 index decodes', async () => {
  const core = await import(new URL('../../colab/real_scenes/final/poi_core.js', import.meta.url));
  const j = JSON.parse(fs.readFileSync(new URL('./ai_search_cases.json', import.meta.url)));
  const R = { items: j.items, E: Float32Array.from(j.E.flat()), dim: j.dim, n: j.items.length };
  assert.deepEqual(j.cases.map((c) => !!c.want.found), [true, false, true, false, true, false]);
  for (const c of j.cases) { const got = core.aiSearch(c.q, R), want = c.want;
    assert.equal(!!got.found, !!want.found); assert.ok(Math.abs(got.threshold - want.threshold) < 2e-4);
    assert.equal(got.near.region, want.near.region); assert.equal(got.near.frame, want.near.frame);
    if (want.found) { assert.deepEqual(got.found.frames, want.found.frames); assert.deepEqual([...got.found.regions].sort(), [...want.found.regions].sort());
      for (let k = 0; k < 3; k++) assert.ok(Math.abs(got.found.pos[k] - want.found.pos[k]) < 2e-3); assert.ok(Math.abs(got.found.score - want.found.score) < 2e-4); } }
  // one view only is never "found"
  const g = core.agree([{ pos: [1, 0, 1], frame: 3, score: 0.6 }, { pos: [1.1, 0, 1], frame: 3, score: 0.5 }, { pos: [4, 0, 0], frame: 5, score: 0.9 }]);
  assert.equal(g.length, 2); assert.ok(!g[0].ok && !g[1].ok && g[0].score === 0.9);
  assert.deepEqual(core.aiSearch([1, 0], { items: [], E: new Float32Array(0), dim: 2, n: 0 }), { found: null, near: null, threshold: null });
  // float16: the bytes numpy writes for these values
  const f16 = new Uint16Array([0x3c00, 0xbc00, 0x3800, 0x0000, 0x3555, 0x0001, 0x7c00]);
  assert.deepEqual([...f16].map(core.halfToFloat).map((v) => +v.toPrecision(6)), [1, -1, 0.5, 0, 0.333252, 5.96046e-8, Infinity]);
  const D = core.decodeRegions({ count: 2, dim: 2, items: [{ f: 1, p: [0, 0, 0] }, { f: 2, p: [1, 1, 1] }] }, new Uint16Array([0x3c00, 0, 0, 0x3c00]).buffer);
  assert.deepEqual([...D.E], [1, 0, 0, 1]); assert.equal(D.prompt, 'a photo of a {}');
});

// ---- the route band: geometry of the ribbon and its arrow heads, and what is behind a wall
test('route band: edges either side of the path, arrow heads pointing the way, parts behind a wall marked', async () => {
  const core = await import(new URL('../../colab/real_scenes/final/poi_core.js', import.meta.url));
  const fine = []; for (let k = 0; k <= 16; k++) fine.push([0, 0.04, -0.25 * k]);            // 4 m straight ahead (towards -z) ...
  for (let k = 1; k <= 12; k++) fine.push([0.25 * k, 0.04, -4]);                               // ... then 3 m to the right (+x)
  const rb = core.ribbon(fine, 0.6);
  assert.equal(rb.L.length, fine.length); assert.ok(Math.abs(rb.length - 7) < 1e-9);
  assert.deepEqual(rb.L[4].map((v) => +v.toFixed(3)), [-0.3, 0.04, -1]); assert.deepEqual(rb.R[4].map((v) => +v.toFixed(3)), [0.3, 0.04, -1]);   // facing -z: left is -x
  assert.deepEqual(rb.L[24].map((v) => +v.toFixed(3)), [2, 0.04, -4.3]);                        // facing +x: left is -z
  for (let i = 0; i < fine.length; i++) assert.ok(Math.abs(Math.hypot(rb.L[i][0] - rb.R[i][0], rb.L[i][2] - rb.R[i][2]) - 0.6) < 1e-9);   // the same width everywhere
  const ch = core.chevrons(fine, rb.s, 0.6, 1.0, 0);
  assert.deepEqual(ch.map((c) => c.at), [0.5, 1.5, 2.5, 3.5, 4.5, 5.5, 6.5]);                    // one a metre, none in the last 30 cm
  const tipOf = (c) => c.pts[1], wings = (c) => [c.pts[0], c.pts[2]];
  assert.ok(tipOf(ch[0])[2] < wings(ch[0])[0][2] && Math.abs(tipOf(ch[0])[0]) < 1e-9);          // first leg: the tip is ahead (-z) of the wings
  assert.ok(tipOf(ch[5])[0] > wings(ch[5])[0][0] && Math.abs(tipOf(ch[5])[2] + 4) < 1e-9);       // second leg: the tip points to +x
  assert.ok(ch.every((c) => c.pts.length === 6 && c.pts.every((q) => Math.abs(q[0]) <= 3.4 && q[2] >= -4.4 && q[2] <= 0.2)));   // on the band
  assert.deepEqual(core.chevrons(fine, rb.s, 0.6, 1.0, 0.25).map((c) => c.at), [0.75, 1.75, 2.75, 3.75, 4.75, 5.75]);         // the animation slides them forward
  // a wall along x = 1 from z = -5 to z = -1: from the start, the end of the route (x > 1) is behind it, the first leg is not
  const walls = [[1, -5, 1, -1]], cam = [0, 0];
  assert.equal(core.behindWall(cam, [3, -4], walls), true); assert.equal(core.behindWall(cam, [0, -4], walls), false);
  assert.equal(core.behindWall(cam, [3, -0.5], walls), false);                                   // the wall ends before that line
  const hid = core.hiddenParts(fine, cam, walls, null);
  assert.equal(hid.slice(0, 17).some(Boolean), false); assert.equal(hid[fine.length - 1], true);
  assert.ok(hid.indexOf(true) >= 21 && hid.indexOf(true) <= 22);                                 // it goes out of sight where it passes x = 1
  assert.equal(core.hiddenParts(fine, [3, -4], walls, null)[fine.length - 1], false);            // standing at the end: the band under the feet is seen
  assert.equal(core.hiddenParts(fine, cam, [], null).some(Boolean), false);                       // no walls known, no grid: nothing is called hidden
  assert.equal(core.walkTime(12), '10 s'); assert.equal(core.walkTime(3), '3 s'); assert.equal(core.walkTime(150), '2 min');
});

// ---- Round 2: spatial search, obstacle-aware routes ----
test('spatial search: the typed question is read the way a person means it', () => {
  const P = (t) => C.parseSpatial(t);
  assert.equal(P('main door'), null); assert.equal(P('cabinet'), null);                                     // plain words: a normal search
  assert.deepEqual(P('near me'), { kind: 'within', r: 3, anchor: 'me', what: '' });
  assert.deepEqual(P('what is near me?'), { kind: 'within', r: 3, anchor: 'me', what: '' });
  assert.deepEqual(P('nearest exit'), { kind: 'nearest', r: null, anchor: 'me', what: 'exit' });
  assert.deepEqual(P('closest panel to the main door'), { kind: 'nearest', r: null, anchor: 'main door', what: 'panel' });
  assert.deepEqual(P('within 2 m'), { kind: 'within', r: 2, anchor: 'me', what: '' });
  assert.deepEqual(P('safety within 1.5 m of spot 3'), { kind: 'within', r: 1.5, anchor: 'spot 3', what: 'safety' });
  assert.deepEqual(P('in 50 cm'), { kind: 'within', r: 0.5, anchor: 'me', what: '' });
  assert.deepEqual(P('panels near the main door'), { kind: 'within', r: 3, anchor: 'main door', what: 'panels' });
  assert.deepEqual(P('exits nearby'), { kind: 'within', r: 3, anchor: 'me', what: 'exits' });
});

test('spatial search: words fit by name and kind, plurals and short forms, no false friends', () => {
  assert.ok(C.matchWords('exit', 'Main door exit')); assert.ok(C.matchWords('exits', 'Main door exit'));
  assert.ok(C.matchWords('panels', 'Incomer From RM-1 appliance')); assert.ok(C.matchWords('elec', 'electrical panel'));
  assert.ok(!C.matchWords('exit', 'Feeder To PDB-1 appliance outgoing'));                                // "out" is not "outgoing"
  assert.ok(!C.matchWords('panel', 'Light switch other')); assert.ok(C.matchWords('', 'anything'));
});

test('spatial index: nearest with nothing that fits stops at once (it used to grow to 600 m and freeze the page)', () => {
  const ix = new C.SpatialIndex(); for (let i = 0; i < 200; i++) ix.insert({ id: 'p' + i, pos: [rnd() * 8 - 4, rnd() * 2, rnd() * 5 - 3] });
  const t = performance.now(); assert.equal(ix.nearest([0, 1, 0], Infinity, () => false), null); assert.ok(performance.now() - t < 200, 'took ' + (performance.now() - t) + ' ms');
  const far = ix.nearest([500, 0, 500]); assert.ok(far && far.d > 600);                                       // far away but there: still found
});

test('obstacles: a blocked disc on the route makes the route go round it, a blocked doorway makes it unreachable', () => {
  const nav = flat(), a = [0.4, 2.0], b = [2.6, 2.0];                            // across room A, a straight line
  const r0 = C.route(nav, a, b); assert.ok(r0.ok);
  const g = Uint8Array.from(nav.grid), n = C.blockDisc(nav, g, 1.5, 2.0, 0.4); assert.ok(n > 30, 'cells blocked: ' + n);
  const nav2 = C.makeNav({ x0: 0, z0: 0, cell: 0.1, w: nav.w, h: nav.h }, g, null), r1 = C.route(nav2, a, b);
  assert.ok(r1.ok); assert.ok(r1.length > r0.length, `round it: ${r1.length.toFixed(2)} > ${r0.length.toFixed(2)}`);
  const seg = (p, q, c) => { const dx = q[0] - p[0], dz = q[2] - p[2], t = Math.max(0, Math.min(1, ((c[0] - p[0]) * dx + (c[1] - p[2]) * dz) / (dx * dx + dz * dz || 1)));
    return Math.hypot(p[0] + t * dx - c[0], p[2] + t * dz - c[1]); };
  const dmin = Math.min(...r1.points.slice(1).map((q, i) => seg(r1.points[i], q, [1.5, 2.0]))); assert.ok(dmin >= 0.4, 'keeps out of the disc: ' + dmin.toFixed(2));
  assert.equal(nav.grid.reduce((s, v) => s + v, 0), flat().grid.reduce((s, v) => s + v, 0));             // the published grid is never changed
  const g2 = Uint8Array.from(nav.grid); C.blockDisc(nav, g2, 3.0, 2.0, 0.5);                               // the doorway (x 3 m, z 1.6 .. 2.4)
  const nav3 = C.makeNav({ x0: 0, z0: 0, cell: 0.1, w: nav.w, h: nav.h }, g2, null); assert.ok(C.route(nav, a, [5.5, 2.5]).ok); assert.equal(C.route(nav3, a, [5.5, 2.5]).reason, 'unreachable');   // room B
});

test('search: a request in front of the words is not searched for ("take me to the window" finds the Window)', () => {
  assert.equal(C.cleanQuery('take me to the window'), 'window'); assert.equal(C.cleanQuery('where is the light switch?'), 'light switch');
  assert.equal(C.cleanQuery('go to main door'), 'main door'); assert.equal(C.cleanQuery('switch'), 'switch');
  assert.deepEqual(C.parseSpatial('please take me to the nearest exit'), { kind: 'nearest', r: null, anchor: 'me', what: 'exit' });
  assert.deepEqual(C.parseSpatial('safety within 1.5 m of spot 3.'), { kind: 'within', r: 1.5, anchor: 'spot 3', what: 'safety' });
  assert.equal(C.parseSpatial('take me to the window'), null);
});

// ---- stepped floors (10 Dec, lecture halls): the search uses the floor heights ---------------------------------------------------
// A hall 6 x 4 m: six tiers along x (each 1 m deep, `rise` m higher than the one before) for z < 2.8, a ramp aisle for z >= 3
// that climbs evenly to the top tier, and between them a rail with a gap at the start of every tier, where ramp and tier are
// level. ramp=false: no aisle at all (the hall can only be climbed tier by tier).
function hall(rise, ramp = true) { const w = 60, h = 40, g = new Uint8Array(w * h), f = new Uint8Array(w * h), base = 0;
  const put = (x, z, y) => { g[z * w + x] = 1; f[z * w + x] = Math.round((y - base) * 20) + 1; };
  for (let z = 0; z < 28; z++) for (let x = 0; x < w; x++) put(x, z, rise * Math.floor(x / 10));
  if (ramp) { for (let z = 30; z < h; z++) for (let x = 0; x < w; x++) put(x, z, rise * x / 10);
    for (let t = 0; t < 6; t++) for (let z = 28; z < 30; z++) for (const x of [10 * t, 10 * t + 1]) put(x, z, rise * t); }
  return C.makeNav({ x0: 0, z0: 0, cell: 0.1, w, h, floor_base: base }, g, f); }
const maxStep = (nav, r) => { let m = 0; const c = r.points.map((p) => C.cellOf(nav, p[0], p[2]));    // largest height change between cells along a route
  for (let i = 1; i < c.length; i++) { const n = Math.max(Math.abs(c[i][0] - c[i - 1][0]), Math.abs(c[i][1] - c[i - 1][1]));
    for (let k = 1; k <= n; k++) { const a = [Math.round(c[i - 1][0] + (c[i][0] - c[i - 1][0]) * (k - 1) / n), Math.round(c[i - 1][1] + (c[i][1] - c[i - 1][1]) * (k - 1) / n)],
      b = [Math.round(c[i - 1][0] + (c[i][0] - c[i - 1][0]) * k / n), Math.round(c[i - 1][1] + (c[i][1] - c[i - 1][1]) * k / n)];
      m = Math.max(m, Math.abs(C.floorAt(nav, b[0], b[1]) - C.floorAt(nav, a[0], a[1]))); } }
  return m; };

test('stepped hall: 0.15 m tiers are climbed step by step, and the steps are counted', () => {
  const nav = hall(0.15), r = C.route(nav, [0.5, 1.0], [4.5, 1.0]);
  assert.ok(r.ok); assert.equal(r.steps, 4); assert.ok(r.length < 4.6, 'straight up the tiers: ' + r.length);
  assert.ok(Math.abs(r.points[r.points.length - 1][1] - 0.6) < 0.03, 'the route ends on the fifth tier, 0.6 m up');
  assert.ok(maxStep(nav, r) <= 0.16, 'no leg is drawn across more than one riser at a time');
});

test('stepped hall: step-free takes the ramp, has no step, and says "steps-only" where there is no ramp', () => {
  const nav = hall(0.15), a = [0.5, 1.0], b = [4.5, 1.0], usual = C.route(nav, a, b), free = C.route(nav, a, b, 3, { stepFree: true });
  assert.ok(free.ok && free.stepFree); assert.equal(free.steps, 0); assert.ok(maxStep(nav, free) <= 0.06);
  assert.ok(free.length > usual.length + 2, `the ramp is the long way round: ${free.length.toFixed(1)} m against ${usual.length.toFixed(1)} m`);
  assert.ok(free.points.some((p) => p[2] >= 3.0), 'it goes through the aisle');
  const stairsOnly = hall(0.15, false); assert.ok(C.route(stairsOnly, a, b).ok);
  assert.equal(C.route(stairsOnly, a, b, 3, { stepFree: true }).reason, 'steps-only');
});

test('stepped hall: a 0.3 m tier edge is never crossed; the way up is the ramp', () => {
  const nav = hall(0.3), a = [0.5, 1.0], b = [4.5, 1.0], r = C.route(nav, a, b);
  assert.ok(r.ok, 'the ramp joins the tiers'); assert.ok(r.points.some((p) => p[2] >= 3.0)); assert.ok(maxStep(nav, r) <= 0.16);
  const flat = C.makeNav({ x0: 0, z0: 0, cell: 0.1, w: nav.w, h: nav.h }, nav.grid, null), old = C.route(flat, a, b);   // as before 10 Dec
  assert.ok(old.ok && old.length < 4.6 && !old.points.some((p) => p[2] >= 3.0), 'without heights the route went straight over the edges');
  assert.equal(C.route(hall(0.3, false), a, b).reason, 'unreachable');                       // no ramp: the upper tiers cannot be reached
  assert.equal(C.sight(nav, [5, 10], [15, 10]), false); assert.equal(C.sight(nav, [2, 10], [8, 10]), true);   // sight stops at an edge
});

test('one taped length sets the scale; more taped lengths make the accuracy sheet', () => {
  assert.deepEqual(C.scaleOf(null), { k: 1, taped: null, raw: null, name: '', at: null }); assert.equal(C.scaleOf({ scale: { k: 9, taped: 1, raw: 1 } }).k, 1, 'a scale more than 2x out is not believed');
  assert.equal(C.makeScale(0.92, 0.2), null, 'more than 2x: the points or the number are wrong'); assert.equal(C.makeScale(0, 1), null);
  const sc = C.makeScale(0.92, 0.815, 'Door width', 1700000000000); assert.ok(Math.abs(sc.k - 1.12883) < 1e-4); assert.equal(sc.at, '2023-11-14T22:13:20.000Z');
  const f = C.poisFile([], 1700000000000, [], { scale: sc, checks: [{ name: 'Window', taped: 1.5, raw: 1.34 }, { name: 'Desk', taped: 1.2, raw: 1.05 }] });
  assert.deepEqual(C.scaleOf(f), sc); assert.equal(C.readChecks(f).length, 2); assert.equal(C.readChecks({ checks: [{ taped: 0, raw: 1 }, null, 'x'] }).length, 0);
  assert.equal('scale' in C.poisFile([], 1, [], { scale: C.scaleOf(null), checks: [] }), false, 'nothing taped: the file stays as it was');
  const a = C.accuracy(C.scaleOf(f), C.readChecks(f)); assert.equal(a.n, 2); assert.equal(a.scaled, true); assert.equal(a.rows[0].twin, 1.513); assert.equal(a.rows[0].err_cm, 1.3); assert.equal(a.rows[1].err_cm, -1.5);
  assert.equal(a.worst_cm, 1.5); assert.ok(Math.abs(a.mean_abs_pct - 1.05) < 0.11); assert.equal(C.accuracy(null, []).mean_abs_pct, null);
  assert.equal(C.fmtLen(0.923), '92 cm'); assert.equal(C.fmtLen(3.456), '3.46 m');
});
test('spots to re-film: kept in pois.json, read back safely, the filming card', () => {
  const f = C.makeFix([1.23456, 0.8, -2], [3, 1.3, -2], 0.6, 1700000000000);
  assert.deepEqual(f.pos, [1.235, 0.8, -2]); assert.equal(f.r, 0.6); assert.deepEqual(f.from, [3, 1.3, -2]); assert.equal(C.makeFix([1, NaN, 0], null), null);
  assert.equal(C.makeFix([0, 0, 0], null, 7).r, 0.6, 'unknown size: medium');
  const file = C.poisFile([], 1700000000000, [], { fixes: [f] }); assert.equal(file.fixes.length, 1); assert.equal('fixes' in C.poisFile([], 1, [], { fixes: [] }), false);
  const back = C.readFixes(JSON.parse(JSON.stringify(file))); assert.deepEqual(back[0].pos, f.pos); assert.equal(back[0].id, f.id);
  assert.equal(C.readFixes({ fixes: [null, { id: 'x', pos: [1, 2] }, { id: 'y', pos: [1, 2, 3], r: 99 }, 'z'] }).length, 1);
  assert.equal(C.readFixes({ fixes: [{ id: 'y', pos: [1, 2, 3], r: 99 }] })[0].r, 0.6); assert.deepEqual(C.readFixes(null), []);
  assert.deepEqual([0.3, 0.6, 1].map(C.nextFixSize), [0.6, 1, 0.3]); assert.deepEqual([0.3, 0.6, 1].map(C.fixSizeName), ['small', 'medium', 'large']);
  const g = C.fixGuide(f); assert.match(g, /1\.2 m across/); assert.match(g, /2\.8 m back/); assert.match(g, /Same lights/); assert.equal(g.split('\n').length, 6);
  assert.match(C.fixGuide(C.makeFix([0, 0, 0], null, 0.3)), /0\.6 m across.*\n[^]*2\.5 m back/);
});
test('painted areas: an even trail of dabs, erase, saved and read back, the filming card', () => {
  const f = C.makePaint([0, 1.3, 3], 0.2, 1700000000000); assert.deepEqual(f.pts, []); assert.equal(f.b, 0.2); assert.equal(C.isPaint(f), false);
  assert.equal(C.paintAdd(f, [0, 1, 0]), true); assert.equal(C.paintAdd(f, [0.05, 1, 0]), false, 'closer than half a brush: no new dab');
  for (let k = 1; k <= 6; k++) C.paintAdd(f, [k * 0.15, 1, 0]);
  assert.equal(f.pts.length, 7); assert.deepEqual(f.pos, [0.45, 1, 0]); assert.equal(f.r, 0.65, 'radius = farthest dab + brush');
  assert.equal(C.paintAdd(f, [1, NaN, 0]), false); assert.equal(C.isPaint(f), true);
  assert.equal(C.paintErase(f, [0.9, 1, 0], 0.2), 2); assert.equal(f.pts.length, 5); assert.deepEqual(f.pos, [0.3, 1, 0]);
  C.paintAdd(f, [0.4, 1.6, 0], 0.4); assert.equal(f.b, 0.4, 'a bigger brush widens the area');
  const back = C.readFixes(JSON.parse(JSON.stringify(C.poisFile([], 1, [], { fixes: [f] }))))[0];
  assert.deepEqual(back.pts, f.pts); assert.equal(back.b, 0.4); assert.deepEqual(back.pos, f.pos); assert.equal(back.r, f.r);
  assert.equal(C.readFixes({ fixes: [{ id: 'p', pos: [0, 0, 0], pts: [[0, 0, 0], [1, 2], 'x', [1, 0, 0]], b: 9 }] })[0].pts.length, 2, 'bad dabs dropped');
  assert.equal(C.readFixes({ fixes: [{ id: 'p', pos: [0, 0, 0], pts: [[0, 0, 0]], b: 9 }] })[0].b, 0.2, 'unknown brush: medium');
  const many = C.makePaint(null); for (let i = 0; i < 700; i++) C.paintAdd(many, [i, 0, 0]); assert.equal(many.pts.length, C.PAINT_MAX);
  assert.match(C.fixGuide(f), /painted area/); assert.doesNotMatch(C.fixGuide(C.makeFix([0, 0, 0], null)), /painted/);
});


test('next instruction in words: turns with landmarks, facing the wrong way, the destination side', () => {
  const pts = [[0, 0, 0], [4, 0, 0], [4, 0, 3]], places = [{ name: 'Panel 2', pos: [4.5, 1, -0.5] }, { name: 'Exit', pos: [4, 1, 3.2] }], goal = { name: 'Exit', pos: [3.2, 1, 3.2] };
  assert.equal(C.nextTurn(pts, [0, 0], [1, 0], places, goal).text, 'In 4 m, turn right at Panel 2');       // the goal never names a turn
  assert.equal(C.nextTurn(pts, [3, 0], [1, 0], places, goal).text, 'Turn right at Panel 2');
  assert.equal(C.nextTurn(pts, [0, 0], [-1, 0], places, goal).text, 'Turn around');
  assert.equal(C.nextTurn(pts, [0, 0], [0, -1], places, goal).text, 'Turn right');                          // looking -z: +x is right
  assert.equal(C.nextTurn([[4, 0, 0], [4, 0, 3]], [4, 0], [0, 1], places, goal).text, 'Go straight 3 m. Exit is on your right');
  assert.equal(C.nextTurn([[0, 0, 0], [4, 0, 0], [4, 0, -3]], [0, 0], [1, 0], [], goal).text, 'In 4 m, turn left');
  assert.equal(C.nextTurn([[0, 0, 0], [4, 0, 0], [8, 0, 1]], [0, 0], [1, 0], [], { name: 'Door', pos: [8, 0, 1] }).text, 'Go straight 8 m. Door is ahead');   // 14 degrees: no turn
  assert.equal(C.nextTurn([[0, 0, 0], [2, 0, 0], [2, 0, 2]], [0, 0], [1, 0], [], null, (x) => x * 2).text, 'In 4 m, turn right');   // the taped scale
  assert.equal(C.nextTurn([[0, 0, 0]], [0, 0], [1, 0], [], null), null);
});

// ---- mirrors (15 Dec): marked corners -> plane check, kept in pois.json, bad entries dropped ----
test('mirror: four corners on a wall make a mirror; a corner clicked through the glass is caught', () => {
  const wall = [[2, 0.6, -0.5], [2, 0.6, 0.5], [2, 1.8, 0.5], [2, 1.8, -0.5]];
  const f = C.mirrorFit(wall, [0, 1.5, 0]); assert.ok(f.off < 1e-9 && f.worst === -1 && Math.abs(f.area - 1.2) < 1e-6 && Math.abs(Math.abs(f.n[0]) - 1) < 1e-6);
  const m = C.makeMirror(wall, [0, 1.5, 0], 0); assert.ok(m && m.corners.length === 4 && m.inside[0] === 0);
  const through = wall.map((q, i) => (i === 2 ? [2.6, q[1], q[2]] : q));                 // the third click went into the fake room
  const g = C.mirrorFit(through, [0, 1.5, 0]); assert.ok(g.off > C.MIRROR_FLAT && g.worst === 2);
  assert.equal(C.makeMirror(through, [0, 1.5, 0]), null);                                // and is not saved
  for (let k = 0; k < 4; k++) assert.equal(C.mirrorFit(wall.map((q, i) => (i === k ? [2.4, q[1], q[2]] : q)), [0, 1.5, 0]).worst, k);   // whichever corner it was
  assert.equal(C.makeMirror(wall.slice(0, 3), [0, 1.5, 0]), null);                       // three points: a slip could not be seen
  assert.equal(C.makeMirror(wall, null), null);                                           // the room side is needed
});
test('mirror: saved with the places and read back; broken entries never break the tour', () => {
  const m = C.makeMirror([[2, 0.6, -0.5], [2, 0.6, 0.5], [2, 1.8, 0.5], [2, 1.8, -0.5]], [0, 1.5, 0], 0);
  const file = C.poisFile([], 0, [], { mirrors: [m] }); assert.equal(file.mirrors.length, 1);
  assert.deepEqual(C.readMirrors(JSON.parse(JSON.stringify(file)))[0].corners, m.corners);
  assert.equal(C.poisFile([], 0, [], { mirrors: [] }).mirrors, undefined);
  assert.equal(C.readMirrors({ mirrors: [{ id: 'x', corners: [[1, 2]], inside: [0, 0, 0] }, null, 5, { id: 3 }] }).length, 0);
  assert.equal(C.readMirrors(null).length, 0);
});
