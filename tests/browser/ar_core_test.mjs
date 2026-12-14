// On-site AR maths (colab/real_scenes/final/ar_core.js): the two-tap lock (two known floor points marked with the AR reticle),
// the anchor points a tour offers, following the route (next turn, metres left, off the route), and the older join from
// pictures a server located, some of them wrongly.   node --test tests/browser/ar_core_test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const src = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..', 'colab', 'real_scenes', 'final', 'ar_core.js');
const tmp = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'arcore-')), 'ar_core.mjs'); fs.copyFileSync(src, tmp);
const A = await import(pathToFileURL(tmp).href);

let seed = 7; const rnd = () => (seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296, gauss = () => Math.sqrt(-2 * Math.log(rnd() + 1e-12)) * Math.cos(6.2831853 * rnd());
const Ry = (a) => [[Math.cos(a), 0, Math.sin(a), 0], [0, 1, 0, 0], [-Math.sin(a), 0, Math.cos(a), 0], [0, 0, 0, 1]];
const Rx = (a) => [[1, 0, 0, 0], [0, Math.cos(a), -Math.sin(a), 0], [0, Math.sin(a), Math.cos(a), 0], [0, 0, 0, 1]];
const FLIP = [[1, 0, 0, 0], [0, -1, 0, 0], [0, 0, -1, 0], [0, 0, 0, 1]];
const toCm = (M) => { const o = []; for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) o.push(M[r][c]); return o; };
const at = (M, p) => { const T = M.map(r => [...r]); T[0][3] = p[0]; T[1][3] = p[1]; T[2][3] = p[2]; return T; };

// a phone at `pos` in the scan, heading `head`, pitched `pitch`; what the server and the AR session say about that picture
function picture(J, pos, head, pitch, o = {}) {
  const glTour = at(A.mul(Ry(head), Rx(pitch)), pos);                                       // camera (GL axes) -> tour
  const found = at(A.mul(A.mul(Ry(head + (o.dyaw || 0)), Rx(pitch + (o.dtilt || 0))), FLIP), [pos[0] + (o.dx || 0), pos[1] + (o.dy || 0), pos[2] + (o.dz || 0)]);
  const glXr = at(A.mul(Ry(J.yaw), A.mul(Ry(head), Rx(pitch))), A.apply(J, pos));          // the phone's own pose, real metres
  return A.fix(A.invRigid(found), toCm(glXr));
}
const walk = (J, n, o = () => ({})) => Array.from({ length: n }, (_, k) => picture(J, [-2.5 + 5 * rnd(), 1.3 + 0.2 * rnd(), -1.4 + 2.8 * rnd()], 6.28 * rnd(), 0.3 * (rnd() - 0.5), o(k)));
const noise = () => ({ dx: 0.02 * gauss(), dy: 0.01 * gauss(), dz: 0.02 * gauss(), dyaw: 0.012 * gauss(), dtilt: 0.008 * gauss() });
const wrong = () => ({ dx: 3 * (rnd() - 0.5), dz: 3 * (rnd() - 0.5), dyaw: 3 * (rnd() - 0.5) });

test('one exact fix gives the join', () => {
  const J = { yaw: 0.7, s: 1, t: [1.5, -1.2, 0.4] }, f = picture(J, [1, 1.35, -0.5], 2.1, -0.2), S = A.solve([f]);
  assert.ok(f.tilt < 1e-4 && Math.abs(f.yaw - 0.7) < 1e-6);
  assert.ok(S && S.used === 1 && !S.scaled && Math.abs(S.yaw - 0.7) < 1e-6 && Math.hypot(...S.t.map((v, k) => v - J.t[k])) < 1e-6);
  const p = [2, 0, 1], q = A.apply(S, p), w = A.apply(J, p); assert.ok(Math.hypot(q[0] - w[0], q[1] - w[1], q[2] - w[2]) < 1e-6);
});

test('noisy fixes with a third of them wrong: the join, and the scale the scan was off by', () => {
  const J = { yaw: -2.2, s: 1.13, t: [-0.8, -1.25, 2.0] };
  const F = walk(J, 14, (k) => k % 3 === 2 ? wrong() : noise()), S = A.solve(F);
  assert.ok(S.used >= 8 && S.used <= 10, `used ${S.used}`); assert.ok(S.scaled && Math.abs(S.s - 1.13) < 0.03, `scale ${S.s}`);
  assert.ok(Math.abs(Math.atan2(Math.sin(S.yaw - J.yaw), Math.cos(S.yaw - J.yaw))) < 0.02 && S.cm < 6 && S.deg < 2, JSON.stringify(S));
  for (const p of [[2.5, 0, 1.4], [-2.5, 0, -1.4], [0, 2.7, 0]]) { const q = A.apply(S, p), w = A.apply(J, p); assert.ok(Math.hypot(q[0] - w[0], q[1] - w[1], q[2] - w[2]) < 0.08, 'a room corner is more than 8 cm off'); }
  assert.ok(S.cm1 > S.cm, 'the error with the scale held at 1 is reported and is larger here');
});

test('two fixes close together do not set the scale', () => {
  const J = { yaw: 0.3, s: 1.1, t: [0, -1.3, 0] }, S = A.solve([picture(J, [0, 1.35, 0], 0.5, 0), picture(J, [0.5, 1.35, 0.2], 1.5, 0)]);
  assert.ok(S && !S.scaled && S.s === 1);
});

test('a fix that tilts the room is thrown out', () => {
  const J = { yaw: 1.0, s: 1, t: [0.2, -1.3, 0.1] }, good = picture(J, [0, 1.35, 0], 0.5, 0), bad = picture(J, [1, 1.35, 1], 2.5, 0, { dtilt: 0.2 });
  assert.ok(bad.tilt > 10 && good.tilt < 0.01); const S = A.solve([bad, good]); assert.equal(S.used, 1); assert.ok(Math.abs(S.yaw - 1.0) < 1e-6);
  assert.equal(A.solve([bad]), null);
});

test('lens from the WebXR projection matrix, and the join as a matrix', () => {
  const w = 867, h = 1920, fx = 1331, fy = 1329, cx = 430.2, cy = 965.5, P = new Array(16).fill(0);
  P[0] = 2 * fx / w; P[5] = 2 * fy / h; P[8] = 1 - 2 * cx / w; P[9] = 2 * cy / h - 1; P[10] = -1; P[11] = -1; P[14] = -0.02;
  const K = A.intrinsics(P, w, h); assert.ok(Math.abs(K[0][0] - fx) < 1e-6 && Math.abs(K[1][1] - fy) < 1e-6 && Math.abs(K[0][2] - cx) < 1e-6 && Math.abs(K[1][2] - cy) < 1e-6);
  const J = { yaw: 0.9, s: 1.2, t: [1, 2, 3] }, m = A.joinCm(J), p = [0.4, 1.1, -2], q = A.apply(J, p);
  for (let r = 0; r < 3; r++) assert.ok(Math.abs(m[r] * p[0] + m[4 + r] * p[1] + m[8 + r] * p[2] + m[12 + r] - q[r]) < 1e-9);
});

test('shape-lock joins are believed only when three in a row agree', () => {
  const refs = [[0, 0, 0], [6, 0, 0], [6, 0, 4], [0, 0, 4]], J = (yaw, tx) => ({ yaw, s: 1, t: [tx, -1.3, 0.5] });
  assert.equal(A.steady([J(0.5, 1), J(0.5, 1.02)], refs), false, 'two are not enough');
  assert.equal(A.steady([J(0.5, 1), J(0.505, 1.02), J(0.5, 1.03)], refs), true);
  assert.equal(A.steady([J(2.0, 4), J(0.5, 1), J(0.505, 1.02), J(0.5, 1.03)], refs), true, 'an old wrong one does not count');
  assert.equal(A.steady([J(0.5, 1), J(0.5, 1.02), J(0.56, 1.03)], refs), false, 'turned 3.4 deg: a corner 7 m away moves 40 cm');
  assert.equal(A.steady([J(0.5, 1), J(0.5, 1.4), J(0.5, 1.02)], refs), false);
});

// ---- the two-tap lock ----
const near = (a, b, e) => Math.abs(a - b) <= e, dist2 = (a, b) => Math.hypot(a[0] - b[0], a[2] - b[2]), wrapA = (a) => Math.atan2(Math.sin(a), Math.cos(a));
const jit = (p, sg) => [p[0] + sg * gauss(), p[1], p[2] + sg * gauss()];

test('two taps give the join exactly: turn, shift and a scan 3 % too small', () => {
  for (const J of [{ yaw: 0.7, s: 1.03, t: [1.5, -1.31, 0.4] }, { yaw: -2.6, s: 0.97, t: [-4, -1.2, 7] }, { yaw: 3.1, s: 1, t: [0, -1.4, 0] }]) {
    const a = [-3.4, -1.2], b = [1.1, 0.9], L = A.fromTwoPoints(a, b, A.apply(J, [a[0], 0, a[1]]), A.apply(J, [b[0], 0, b[1]]));
    assert.ok(L.ok && !L.clamped, JSON.stringify(L)); assert.ok(near(wrapA(L.yaw - J.yaw), 0, 1e-9) && near(L.s, J.s, 1e-9) && near(L.ratio, J.s, 1e-9));
    assert.ok(Math.hypot(...L.t.map((v, k) => v - J.t[k])) < 1e-9, 'shift, with the floor height from the taps');
    for (const p of [[2.5, 0, 1.4], [-9, 0, 3], [0, 1.3, 0]]) { const q = A.apply(L, p), w = A.apply(J, p); assert.ok(Math.hypot(q[0] - w[0], q[1] - w[1], q[2] - w[2]) < 1e-9); }
    const back = A.unapply(L, A.apply(L, [0.3, 0.2, -1.7])); assert.ok(Math.hypot(back[0] - 0.3, back[1] - 0.2, back[2] + 1.7) < 1e-9, 'unapply undoes apply');
  }
});

test('the scale is clamped to 0.9-1.1 and reported; a known scale is used as given', () => {
  const J = { yaw: 0.4, s: 1.13, t: [0, -1.3, 0] }, a = [0, 0], b = [3, 0], xa = A.apply(J, [0, 0, 0]), xb = A.apply(J, [3, 0, 0]);
  const L = A.fromTwoPoints(a, b, xa, xb); assert.ok(L.ok && L.clamped && L.s === 1.1 && near(L.ratio, 1.13, 1e-9), JSON.stringify(L));
  const K = A.fromTwoPoints(a, b, xa, xb, { scale: 1.13 }); assert.ok(K.ok && !K.clamped && K.s === 1.13 && K.cm < 1e-6);
  assert.equal(A.fromTwoPoints(a, b, xa, xb, { scale: 0.95 }).why, 'distance', 'the taps do not fit the scale the operator measured');
});

test('refused, with the reason: taps too close, 20 % distance mismatch, not one floor, phone outside the scan', () => {
  const J = { yaw: 1.1, s: 1, t: [2, -1.3, -1] }, X = (p) => A.apply(J, [p[0], 0, p[1]]), a = [0, 0], b = [2, 0], m = A.TAP.min;
  assert.equal(A.fromTwoPoints(a, [m - 0.01, 0], X(a), X([m - 0.01, 0])).why, 'close', 'two points of the scan under the minimum');
  assert.equal(A.fromTwoPoints(a, [0.7, 0], X(a), X([0.7, 0])).why, 'close'); assert.equal(A.fromTwoPoints(a, b, X(a), X([0.4, 0])).why, 'close', 'the same spot tapped twice');
  assert.ok(A.fromTwoPoints(a, [m, 0], X(a), X([m - 0.05, 0])).ok, 'points at the minimum, the taps 5 cm short of it: tap error, not refused');
  const far = A.fromTwoPoints(a, b, X(a), X([2.4, 0])); assert.ok(!far.ok && far.why === 'distance' && near(far.ratio, 1.2, 1e-9) && near(far.off, 0.4, 1e-9), JSON.stringify(far));
  assert.equal(A.fromTwoPoints(a, b, X(a), X([1.6, 0])).why, 'distance'); assert.ok(A.fromTwoPoints(a, b, X(a), X([2.2, 0])).ok, '10 % is within the 15 % allowed');
  const up = X(b); up[1] += 0.4; assert.equal(A.fromTwoPoints(a, b, X(a), up).why, 'level', 'second tap landed on a table');
  const box = [-1, -3, 6, 3], cam = A.apply(J, [1, 1.4, -1.5]); assert.ok(A.fromTwoPoints(a, b, X(a), X(b), { cam, box }).ok);
  const sw = A.fromTwoPoints(b, a, X(a), X(b), { cam: A.apply(J, [5.5, 1.4, -2.5]), box }); assert.equal(sw.why, 'outside', 'points marked in the wrong order: the phone lands at x = -3.5, outside the scan');
});

test('three or more points: least squares, and the worst tap is reported', () => {
  const J = { yaw: -0.9, s: 1.02, t: [3, -1.25, 1] }, P = [[0, 0], [4, 0], [4, 3], [-1, 2.5]], pairs = P.map(p => ({ tour: p, xr: A.apply(J, [p[0], 0, p[1]]) }));
  const L = A.fromPoints(pairs); assert.ok(near(wrapA(L.yaw - J.yaw), 0, 1e-9) && near(L.s, 1.02, 1e-9) && L.cm < 1e-6);
  pairs[3].xr[0] += 0.5; assert.ok(A.fromPoints(pairs).cm > 20, 'one tap half a metre off shows'); assert.equal(A.fromPoints(pairs.slice(0, 1)), null);
});

// What a tap error does to the route. 4000 locks per row: each tap off by sigma in x and in z (independent, normal). The far
// point is 10 m from the middle of the two taps.
function tapNoise(sep, sigma, scale, n = 4000) { const J = { yaw: 0.6, s: 1, t: [1, -1.3, 2] }, a = [-sep / 2, 0], b = [sep / 2, 0], farP = [0, 0, 10], deg = [], cm = [], sc = [];
  for (let k = 0; k < n; k++) { const L = A.fromTwoPoints(a, b, jit(A.apply(J, [a[0], 0, a[1]]), sigma), jit(A.apply(J, [b[0], 0, b[1]]), sigma), { scale, min: 0.5 });
    if (!L.ok) continue; deg.push(Math.abs(wrapA(L.yaw - J.yaw)) * 180 / Math.PI); cm.push(100 * dist2(A.apply(L, farP), A.apply(J, farP))); sc.push(Math.abs(L.s - 1) * 100); }
  const q = (v, f) => [...v].sort((x, y) => x - y)[Math.floor(f * (v.length - 1))];
  return { sep, deg50: q(deg, 0.5), deg95: q(deg, 0.95), cm50: q(cm, 0.5), cm95: q(cm, 0.95), sc95: q(sc, 0.95), refused: 1 - deg.length / n }; }

test('3 cm of tap error: what the lock is worth by how far apart the taps are (the numbers behind TAP.min and TAP.good)', () => {
  seed = 11; const seps = [1, 1.5, 2, 3, 4, 5], rows = seps.map(sep => tapNoise(sep, 0.03)), known = seps.map(sep => tapNoise(sep, 0.03, 1)), f = (v) => v.toFixed(1).padStart(6);
  console.log('  taps     turn, deg        10 m away, cm: scale from the taps   scale known       scale off %');
  console.log('  apart    median   95 %    median   95 %                        median   95 %     95 %');
  rows.forEach((r, i) => console.log(`  ${r.sep.toFixed(1)} m   ${f(r.deg50)} ${f(r.deg95)}    ${f(r.cm50)} ${f(r.cm95)}                       ${f(known[i].cm50)} ${f(known[i].cm95)}   ${f(r.sc95)}`));
  const at = (sep, R = rows) => R.find(r => r.sep === sep);
  // 1 m apart does NOT give "under 1 degree, under 5 cm at 10 m": about 1.6 deg and half a metre (median)
  assert.ok(at(1).deg50 > 1.3 && at(1).deg50 < 2.0 && at(1).cm50 > 40 && at(1).cm95 > 85, JSON.stringify(at(1)));
  assert.ok(at(1, known).cm50 > 22 && at(1, known).cm50 < 35, 'even with the scale known it is about 29 cm: ' + JSON.stringify(at(1, known)));
  // the minimum, 1.5 m: about half of all locks are within the 30 cm pass mark at 10 m (more with the scale known)
  assert.equal(A.TAP.min, 1.5); assert.ok(at(1.5).cm50 > 28 && at(1.5).cm50 < 38 && at(1.5, known).cm50 < 22, JSON.stringify([at(1.5), at(1.5, known)]));
  // from 3 m the median turn is under 1 deg; from 4 m (TAP.good) 19 locks of 20 pass
  assert.ok(at(3).deg50 < 1 && at(3).cm50 < 20 && at(3, known).cm95 < 30, JSON.stringify(at(3)));
  assert.equal(A.TAP.good, 4.0); assert.ok(at(4).cm95 < 30 && at(4, known).cm95 < 24, JSON.stringify([at(4), at(4, known)]));
  assert.ok(rows.every(r => r.refused < 0.002) && at(1).sc95 > 5, 'two taps 1 m apart alone put the scale off by more than 5 % in 1 lock of 20');
  // the closed form the page shows agrees with the measurement, to a tenth
  for (const sep of seps) for (const [R, kn] of [[rows, false], [known, true]]) { const w = A.tapWorth(sep, kn), m = at(sep, R);
    assert.ok(Math.abs(w.cm / m.cm50 - 1) < 0.1 && Math.abs(w.cm95 / m.cm95 - 1) < 0.1, `${sep} m, known ${kn}: ${JSON.stringify(w)} against ${JSON.stringify(m)}`); }
  assert.ok(near(A.tapWorth(3).deg, 0.81, 0.01) && A.tapWorth(4).reach > 10 && A.tapWorth(1.5).reach < 5 && A.tapWorth(3, true).reach > 10, JSON.stringify([A.tapWorth(4), A.tapWorth(1.5), A.tapWorth(3, true)]));
});

// ---- anchor points ----
test('doorways are the gaps the walk cut into the walls; a side never filmed is not a door', () => {
  const outline = [[0, 0], [6, 0], [6, 4], [0, 4]];
  const wj = { outline, walls: [[0, 0, 2, 0], [2.9, 0, 6, 0], [6, 0, 6, 4], [0, 4, 0, 0], [3, 1.5, 3, 4], [3, 0, 3, 0.4]], open: [[6, 4, 0, 4]] };
  const g = A.doorGaps(wj).map(d => [d.a, d.b].flat().map(v => +v.toFixed(2)).join(' ') + ' w' + d.width.toFixed(1)).sort();
  assert.deepEqual(g, ['2 0 2.9 0 w0.9', '3 0.4 3 1.5 w1.1']);
  assert.deepEqual(A.doorGaps({ outline, walls: [[0, 0, 6, 0], [6, 0, 6, 4], [6, 4, 0, 4], [0, 4, 0, 0]], open: [] }), [], 'a closed room has none');
  assert.equal(A.doorGaps({ outline, walls: [[1.2, 0, 6, 0], [6, 0, 6, 4], [6, 4, 0, 4], [0, 4, 0, 0]] }).length, 1, 'a door next to a corner');
  assert.deepEqual(A.doorGaps(null), []);
});

test('the pairs a tour offers: saved ones first, then doors and walls widest first, left end first, named by the place on them', () => {
  // the live switch room's walls.json (10 Dec): four sides, one short inner piece, no gap anywhere (its door was never walked through)
  const wj = { walls: [[-3.5, -2.42, -3.378, 1.078], [-3.118, -0.082, -3.081, 0.967], [2.147, -2.617, 2.269, 0.881], [-3.5, -2.42, 2.147, -2.617], [-3.378, 1.078, 2.269, 0.881]], open: [],
    outline: [[-3.5, -2.42], [2.147, -2.617], [2.269, 0.881], [-3.378, 1.078]] };
  const places = [{ name: 'Main door', category: 'exit', pos: [-3.357, 1.143, -0.285] }, { name: 'Light switch', category: 'other', pos: [-3.385, 1.319, -1.35] }, { name: 'Stabiliser', category: 'appliance', pos: [0.66, 0.775, 0.731] }];
  assert.deepEqual(A.doorGaps(wj), []);
  const P = A.anchorPairs(wj, { anchors: [{ name: 'Entrance tiles', a: [-3, -1], b: [0.5, -1], note: 'the two brass strips' }, { name: 'too close', a: [0, 0], b: [1.2, 0] }, { name: 'broken', a: [0], b: null }] }, places);
  assert.deepEqual(P.map(p => p.kind), ['saved', 'wall', 'wall', 'wall', 'wall']); assert.equal(P[0].name, 'Entrance tiles'); assert.ok(near(P[0].sep, 3.5, 1e-9));
  assert.ok(P[1].sep >= P[2].sep && P[2].sep >= P[3].sep && P[3].sep >= P[4].sep && near(P[1].sep, 5.65, 0.01));
  const door = P.find(p => p.by === 'Main door'); assert.ok(door && near(door.sep, 3.5, 0.01), 'the west wall is the one with the main door');
  // facing the west wall (x = -3.4) from inside, looking down -x: left is +z ... the left end is the corner at z = +1.078
  assert.deepEqual(door.a, [-3.378, 1.078]); assert.deepEqual(door.b, [-3.5, -2.42]);
  assert.equal(P.find(p => near(p.a[1], 0.881, 0.2) && near(p.b[1], 1.078, 0.2) || near(p.b[1], 0.881, 0.2) && near(p.a[1], 1.078, 0.2)).by, 'Stabiliser');
  assert.deepEqual(A.anchorPairs(null, null), []);
});

// ---- following the route ----
const fineOf = (pts, st = 0.25) => { const out = []; for (let i = 1; i < pts.length; i++) { const a = pts[i - 1], b = pts[i], n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[2] - a[2]) / st));
  for (let k = i === 1 ? 0 : 1; k <= n; k++) out.push([a[0] + (b[0] - a[0]) * k / n, 0, a[2] + (b[2] - a[2]) * k / n]); } return out; };
const lenS = (fine) => { const s = [0]; for (let i = 1; i < fine.length; i++) s.push(s[i - 1] + Math.hypot(fine[i][0] - fine[i - 1][0], fine[i][2] - fine[i - 1][2])); return s; };

test('turns of a route: left and right as the walker sees them, slight bends ignored, a rounded corner is one turn', () => {
  // walking along -z (the way a phone looks at the start of an AR session), x is to the right
  const R = fineOf([[0, 0, 0], [0, 0, -4], [3, 0, -4], [3, 0, -9], [0.5, 0, -9]]), s = lenS(R), T = A.turns(R, s);
  assert.deepEqual(T.map(t => t.dir), ['right', 'left', 'left']); assert.ok(near(T[0].at, 4, 0.01) && near(T[1].at, 7, 0.01) && near(T[2].at, 12, 0.01) && T.every(t => near(t.deg, 90, 1)), JSON.stringify(T));
  const bend = fineOf([[0, 0, 0], [0, 0, -4], [0.8, 0, -8]]); assert.deepEqual(A.turns(bend, lenS(bend)), [], 'an 11 degree bend is not a turn');
  const round = fineOf([[0, 0, 0], [0, 0, -3], [0.3, 0, -3.7], [1, 0, -4], [4, 0, -4]]), Tr = A.turns(round, lenS(round));
  assert.ok(Tr.length === 1 && Tr[0].dir === 'right' && Tr[0].at > 3 && Tr[0].at < 4.6, JSON.stringify(Tr));
  assert.deepEqual(A.turns(fineOf([[0, 0, 0], [5, 0, 0]]), lenS(fineOf([[0, 0, 0], [5, 0, 0]]))), []);
});

test('progress on the route: next turn, metres left, off the route, turn around, arrival', () => {
  const R = fineOf([[0, 0, 0], [0, 0, -4], [3, 0, -4], [3, 0, -9]]), s = lenS(R), T = A.turns(R, s), end = s[s.length - 1]; assert.ok(near(end, 12, 1e-9));
  let p = A.progress(R, s, T, [0.2, -1]); assert.ok(near(p.d, 1, 1e-9) && near(p.off, 0.2, 1e-9) && near(p.left, 11, 1e-9) && !p.offRoute && !p.arrived);
  assert.deepEqual([p.next.dir, +p.next.in.toFixed(2), p.next.k], ['right', 3, 0]);
  p = A.progress(R, s, T, [0.1, -3.9]); assert.ok(p.next.dir === 'right' && p.next.in < 0.2, 'at the corner');
  p = A.progress(R, s, T, [1.5, -4.1]); assert.deepEqual([p.next.dir, +p.next.in.toFixed(2), +p.left.toFixed(2)], ['left', 1.5, 6.5]);
  p = A.progress(R, s, T, [3, -6]); assert.deepEqual([p.next.dir, +p.next.in.toFixed(2), p.next.k], ['straight', 3, -1], 'no turn left: straight on to the end');
  p = A.progress(R, s, T, [1.4, -2]); assert.ok(!p.offRoute && near(p.off, 1.4, 1e-9), '1.4 m to the side is still on it');
  p = A.progress(R, s, T, [-1.6, -2]); assert.ok(p.offRoute && near(p.off, 1.6, 1e-9), 'more than 1.5 m to the side: plan again');
  p = A.progress(R, s, T, [0, -1], { face: [0, 1] }); assert.equal(p.next.dir, 'back', 'looking the opposite way');
  p = A.progress(R, s, T, [0, -1], { face: [0.3, -1] }); assert.equal(p.next.dir, 'right');
  p = A.progress(R, s, T, [3.1, -8.5]); assert.ok(p.arrived && p.next.dir === 'arrive' && p.left < 0.8);
  p = A.progress(R, s, T, [3, -7.5]); assert.ok(!p.arrived && near(p.left, 1.5, 1e-9));
  const one = A.progress([[1, 0, 1]], [0], [], [1.3, 1]); assert.ok(one.arrived && near(one.left, 0.3, 1e-9), 'a route of one point: already there');
});

test('a corner cut on the slant is one turn, counted from its first bend to its last', () => {
  // the route the tour's own planner gives round two corners of a 2 m wide corridor (made-up hall, 10 cm grid)
  const R = fineOf([[-0.45, 0, 0.05], [9.45, 0, 0.45], [10.35, 0, 1.45], [10.35, 0, 7.35], [10.95, 0, 7.95], [18.15, 0, 8.05]]), s = lenS(R), T = A.turns(R, s);
  assert.deepEqual(T.map(t => t.dir), ['right', 'left'], JSON.stringify(T));
  assert.ok(near(T[0].at, 9.91, 0.05) && near(T[0].end - T[0].at, 1.35, 0.05) && near(T[0].deg, 88, 3) && near(T[1].deg, 89, 3), JSON.stringify(T));
  const mid = A.progress(R, s, T, [9.9, 0.95]); assert.deepEqual([mid.next.dir, mid.next.in, mid.next.k], ['right', 0, 0], 'half way through the cut it is still this turn, not the next');
  assert.deepEqual(A.turns(R, s, { join: 0 }).map(t => t.dir), ['right', 'right', 'left'], 'unjoined, the two bends 1.35 m apart are two turns (the two 0.85 m apart already ran together)');
});

test('a walk along a route: the cues come once each and in order, the metres left only fall, a detour is seen and re-planned', () => {
  const R = fineOf([[-0.45, 0, 0.05], [9.45, 0, 0.45], [10.35, 0, 1.45], [10.35, 0, 7.35], [10.95, 0, 7.95], [18.15, 0, 8.05]]), s = lenS(R), T = A.turns(R, s), end = s[s.length - 1];
  // the page's own cue rule (ar_page.html step): "in N m" once inside 5 m, the turn itself once inside 1.5 m
  const walkIt = (fine, s, T, pts) => { const cues = [], said = new Set(); let lastLeft = Infinity, worst = 0, off = 0, arrivedAt = null;
    for (const here of pts) { const p = A.progress(fine, s, T, here); if (p.offRoute) off++; if (p.arrived) { arrivedAt = here; cues.push('arrive'); break; }
      worst = Math.max(worst, p.left - lastLeft); lastLeft = p.left; const nx = p.next;
      if (nx.dir === 'left' || nx.dir === 'right') { const soon = nx.in <= 1.5;
        if (soon && !said.has(nx.k + 'now')) { said.add(nx.k + 'now'); said.add(nx.k + 'pre'); cues.push(nx.dir); }
        else if (!soon && nx.in <= 5 && !said.has(nx.k + 'pre')) { said.add(nx.k + 'pre'); cues.push('soon ' + nx.dir); } } }
    return { cues, worst, off, arrivedAt }; };
  // a person: 20 cm steps, swaying 10 cm about the line, 3 cm of tracking noise
  const pts = []; for (let d = 0; d <= end; d += 0.2) { let i = 1; while (i < s.length - 1 && s[i] < d) i++; const k = (d - s[i - 1]) / ((s[i] - s[i - 1]) || 1), a = R[i - 1], b = R[i], tx = b[0] - a[0], tz = b[2] - a[2], l = Math.hypot(tx, tz) || 1, sway = 0.1 * Math.sin(d * 2.2);
    pts.push([a[0] + k * tx + sway * tz / l + 0.03 * gauss(), a[2] + k * tz - sway * tx / l + 0.03 * gauss()]); }
  const w = walkIt(R, s, T, pts);
  assert.deepEqual(w.cues, ['soon right', 'right', 'soon left', 'left', 'arrive'], JSON.stringify(w.cues));
  assert.ok(w.worst < 0.15, 'metres left never jump back up by more than the noise: ' + w.worst.toFixed(2)); assert.equal(w.off, 0, 'never called off the route');
  assert.ok(Math.hypot(w.arrivedAt[0] - 18.15, w.arrivedAt[1] - 8.05) <= 0.8 + 0.15, 'arrival is called within reach of the end, not before');
  // a detour: 4 m along, the walker goes 2 m to the side; the page then plans again from where they are
  const side = A.progress(R, s, T, [4, 0.23 - 2]); assert.ok(side.offRoute && side.off > 1.5);
  const R2 = fineOf([[4, 0, -1.77], [9.45, 0, 0.45], [10.35, 0, 1.45], [10.35, 0, 7.35], [10.95, 0, 7.95], [18.15, 0, 8.05]]), s2 = lenS(R2), T2 = A.turns(R2, s2), again = A.progress(R2, s2, T2, [4, -1.77]);
  assert.ok(!again.offRoute && near(again.d, 0, 1e-9) && again.next.dir === 'right' && near(again.left, s2[s2.length - 1], 1e-9), 'the new route starts under the walker');
  assert.deepEqual(T2.map(t => t.dir), ['right', 'left'], 'a 20 degree bend where the detour joins is not announced');
});

