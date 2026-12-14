// On-site AR: joining the phone's own AR world to the scan. No DOM, no WebXR calls: the AR page pastes this file in, Node tests
// import it (tests/browser/ar_core_test.mjs).
//
// Two worlds, both upright (y up, metres):
//   tour  the scan's room coordinates (walls.json, nav.json, pois.json; scale is a guess: phone height taken as 1.35 m)
//   xr    the phone's AR session (WebXR 'local': origin where the session started, real metres, y against gravity)
// The join between them is one turn about the vertical, one shift and one scale:
//   p_xr = s * Ry(yaw) * p_tour + t
// How the page gets it (10 Dec): the TWO-TAP LOCK, fromTwoPoints below. The visitor marks two floor points whose place in the
// scan is known (an operator's anchors.json, a doorway, the two ends of a wall) with the AR floor reticle. Two points and
// gravity fix the join exactly, and the visitor has said which points they are, so it cannot land in another room the way the
// shape lock (ar_geo.js, no longer used by the page) did. What it cannot know is a tap on the wrong spot: the distance between
// the taps must fit the scan's within 15 %, and both must lie on one floor.
// The older way stays for the page's ?server= option: a "fix" is one camera picture located in the scan by a server (DRS-VPT:
// world-to-camera T_w2c in tour coordinates, camera axes x right, y down, z forward) together with the phone's own pose for
// that picture (WebXR view.transform.matrix: camera-to-xr, camera axes x right, y up, looking down -z); the server is right for
// about half to two thirds of pictures, so solve() takes the join most fixes agree on. A fix that would need the scan tilted
// is wrong by exactly that tilt (gravity is known on both sides): thrown out above 4 deg.
// All matrices here are row-major arrays of 4 rows unless a name says `cm` (column-major, 16 numbers, as WebXR gives them).

export const mul = (A, B) => A.map(r => B[0].map((_, j) => r.reduce((s, v, k) => s + v * B[k][j], 0)));
export const fromCm = (m) => [0, 1, 2, 3].map(r => [0, 1, 2, 3].map(c => m[c * 4 + r]));
export const invRigid = (T) => { const R = [0, 1, 2].map(i => [0, 1, 2].map(j => T[j][i])), t = R.map(r => -(r[0] * T[0][3] + r[1] * T[1][3] + r[2] * T[2][3]));
  return [[...R[0], t[0]], [...R[1], t[1]], [...R[2], t[2]], [0, 0, 0, 1]]; };
const FLIP = [[1, 0, 0, 0], [0, -1, 0, 0], [0, 0, -1, 0], [0, 0, 0, 1]];                       // camera axes: OpenCV <-> OpenGL

// Lens of the AR camera picture from the WebXR projection matrix (column-major) and the picture's own size (view.camera
// width / height, not the screen): pixels, origin top left, y down. Measured on the test phone: 867 x 1920, f 1331 (SENSOR_CAPTURE.md).
export function intrinsics(P, w, h) { return [[P[0] * w / 2, 0, (1 - P[8]) * w / 2], [0, P[5] * h / 2, (1 + P[9]) * h / 2], [0, 0, 1]]; }

// One fix: where the scan would have to sit in the AR world for this picture to be right.
export function fix(T_w2c, viewCm, at = 0) {
  const tourFromGl = mul(invRigid(T_w2c), FLIP), xrFromGl = fromCm(viewCm), S = mul(xrFromGl, invRigid(tourFromGl));   // xr <- tour
  const up = [S[0][1], S[1][1], S[2][1]], tilt = Math.acos(Math.max(-1, Math.min(1, up[1]))) * 180 / Math.PI;
  return { at, tilt, yaw: Math.atan2(S[0][2] - S[2][0], S[0][0] + S[2][2]),                 // the turn about y nearest to S's rotation
    tour: [tourFromGl[0][3], tourFromGl[1][3], tourFromGl[2][3]], xr: [xrFromGl[0][3], xrFromGl[1][3], xrFromGl[2][3]] };
}

const ry = (a, p) => [Math.cos(a) * p[0] + Math.sin(a) * p[2], p[1], -Math.sin(a) * p[0] + Math.cos(a) * p[2]];
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]], len = (a) => Math.hypot(a[0], a[1], a[2]);
const wrap = (a) => Math.atan2(Math.sin(a), Math.cos(a)), med = (v) => { const s = [...v].sort((a, b) => a - b); return s.length ? s[s.length >> 1] : 0; };
export const apply = (J, p) => { const q = ry(J.yaw, p); return [J.s * q[0] + J.t[0], J.s * q[1] + J.t[1], J.s * q[2] + J.t[2]]; };
// The same join as a column-major 4x4 for the renderer (model matrix of everything drawn in tour coordinates).
export const joinCm = (J) => { const c = Math.cos(J.yaw) * J.s, s = Math.sin(J.yaw) * J.s; return [c, 0, -s, 0, 0, J.s, 0, 0, s, 0, c, 0, J.t[0], J.t[1], J.t[2], 1]; };

// The join most fixes agree on. Returns null without a usable fix, else {yaw, s, t, used, of, cm, deg, span, scaled, cm1}:
// used / of = fixes that agree / fixes given, cm and deg = how far the agreeing fixes are from the join (median), span = how
// far apart they are (m), scaled = whether s was measured (else 1), cm1 = the same error with s held at 1 (a free scale can hide error).
export function solve(fixes, o = {}) {
  const tol = o.tol ?? 0.15, tolDeg = (o.tolDeg ?? 5) * Math.PI / 180, F = fixes.filter(f => f.tilt <= (o.tilt ?? 4));
  if (!F.length) return null;
  const err = (J, f) => [len(sub(apply(J, f.tour), f.xr)), Math.abs(wrap(f.yaw - J.yaw))];
  const fit = (yaw, s, set) => { const t = [0, 0, 0]; set.forEach(f => { const q = ry(yaw, f.tour); for (let k = 0; k < 3; k++) t[k] += (f.xr[k] - s * q[k]) / set.length; }); return { yaw, s, t }; };
  const agree = (J) => F.filter(f => { const e = err(J, f); return e[0] <= tol && e[1] <= tolDeg; });
  let best = null;
  const tryJ = (J) => { const a = agree(J); if (!a.length) return; const e = med(a.map(f => err(J, f)[0]));
    if (!best || a.length > best.a.length || (a.length === best.a.length && e < best.e)) best = { J, a, e }; };
  for (const f of F) tryJ(fit(f.yaw, 1, [f]));                                             // one fix, scale 1
  for (let i = 0; i < F.length; i++) for (let j = i + 1; j < F.length; j++) {              // two fixes far enough apart: scale too
    const dt = len(sub(F[j].tour, F[i].tour)), dx = len(sub(F[j].xr, F[i].xr));
    if (dt < 1 || dx / dt < 0.7 || dx / dt > 1.4) continue;
    const yaw = Math.atan2(Math.sin(F[i].yaw) + Math.sin(F[j].yaw), Math.cos(F[i].yaw) + Math.cos(F[j].yaw)); tryJ(fit(yaw, dx / dt, [F[i], F[j]]));
  }
  if (!best) return null;
  let a = best.a, span = 0; const ratios = [];
  for (let i = 0; i < a.length; i++) for (let j = i + 1; j < a.length; j++) { const dt = len(sub(a[j].tour, a[i].tour)); span = Math.max(span, dt);
    if (dt >= 1) ratios.push(len(sub(a[j].xr, a[i].xr)) / dt); }
  const yaw = Math.atan2(a.reduce((s, f) => s + Math.sin(f.yaw), 0), a.reduce((s, f) => s + Math.cos(f.yaw), 0));
  const scaled = a.length >= 3 && span >= 2.5 && ratios.length > 0, s = scaled ? Math.max(0.8, Math.min(1.25, med(ratios))) : 1;
  const J = fit(yaw, s, a), J1 = fit(yaw, 1, a);
  return { ...J, used: a.length, of: fixes.length, cm: med(a.map(f => err(J, f)[0])) * 100, deg: med(a.map(f => err(J, f)[1])) * 180 / Math.PI,
    span, scaled, cm1: med(a.map(f => err(J1, f)[0])) * 100 };
}

// The shape lock (ar_geo.js) gives a join about once a second. One alone is not to be believed (measured: no score tells a right
// match from a wrong one); the last k that put the same points (the room's corners, tour coordinates) within tol metres are.
export function steady(joins, refs, k = 3, tol = 0.15) {
  if (joins.length < k) return false; const last = joins[joins.length - 1];
  for (let i = joins.length - k; i < joins.length - 1; i++) for (const p of refs) { const a = apply(joins[i], p), b = apply(last, p);
    if (Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) > tol) return false; }
  return true;
}

// ---- the two-tap lock ------------------------------------------------------------------------------------------------------
// What the numbers are worth is measured in ar_core_test.mjs (each tap off by 3 cm in x and in z, 4000 locks a row; the error
// is that of a point 10 m from the taps):
//   taps apart   turn, median   10 m off, median / 95 %: scale measured from the taps   scale known (anchors.json)
//   1.0 m        1.6 deg        50 / 102 cm                                              29 / 81 cm
//   1.5 m        1.1 deg        33 /  70 cm                                              19 / 56 cm
//   3.0 m        0.5 deg        17 /  35 cm                                              10 / 29 cm
//   4.0 m        0.4 deg        13 /  26 cm                                               8 / 22 cm
// min: points (and taps) closer than this are refused: under 1.5 m more than half of all locks miss a 30 cm mark 10 m away.
// good: from here 19 locks of 20 are within 30 cm at 10 m. tol: how far the tapped distance may differ from the scan's.
// level: two floor points must be this close in height (m), or one tap was on a step, a table or a wall. sigma: the tap
// error the page assumes when it says what a lock is worth.
export const TAP = { min: 1.5, good: 4.0, tol: 0.15, sLo: 0.9, sHi: 1.1, level: 0.15, sigma: 0.03 };
const arP3 = (p) => (p.length === 2 ? [p[0], 0, p[1]] : p);
// xr -> tour (the inverse of apply)
export const unapply = (J, p) => { const q = [(p[0] - J.t[0]) / J.s, (p[1] - J.t[1]) / J.s, (p[2] - J.t[2]) / J.s]; return ry(-J.yaw, q); };
// What a lock from taps `sep` metres apart is worth when each tap is off by `sigma` metres (1 sigma, each floor axis): deg =
// the direction error (1 sigma), cm = the usual (median) error of a point `at` metres from the taps, cm95 = what 19 locks of
// 20 stay within, reach = how many metres from the taps those 19 stay within 30 cm. With the scale measured from the same two
// taps (known = false) the error along the way is as large as the one across it.
export const tapWorth = (sep, known = false, sigma = TAP.sigma, at = 10) => { const a = Math.SQRT2 * sigma / sep, e = (d) => Math.hypot(a * d, sigma / Math.SQRT2), k50 = known ? 0.674 : 1.177, k95 = known ? 1.96 : 2.448;
  return { deg: a * 180 / Math.PI, cm: 100 * k50 * e(at), cm95: 100 * k95 * e(at), reach: Math.sqrt(Math.max(0, (0.30 / k95) ** 2 - sigma * sigma / 2)) / a }; };

// The join that best lays tour points on the xr points they were tapped at: pairs [{tour: [x, z] or [x, y, z], xr: [x, y, z]}],
// two or more. Turn and shift by least squares over the floor plane, height by the mean; scale measured (clamped to
// TAP.sLo..sHi) unless o.scale gives the scan's known scale. Returns {yaw, s, t, ratio (the unclamped measured scale), cm (the
// worst distance of a tap from its point after the join)}, or null when the points do not spread.
export function fromPoints(pairs, o = {}) { const n = pairs.length; if (n < 2) return null;
  const T = pairs.map(q => arP3(q.tour)), X = pairs.map(q => q.xr), mean = (A, k) => A.reduce((s, p) => s + p[k], 0) / n;
  const cT = [0, 1, 2].map(k => mean(T, k)), cX = [0, 1, 2].map(k => mean(X, k)); let dot = 0, crs = 0, uu = 0, vv = 0;
  for (let i = 0; i < n; i++) { const ux = T[i][0] - cT[0], uz = T[i][2] - cT[2], vx = X[i][0] - cX[0], vz = X[i][2] - cX[2];
    dot += vx * ux + vz * uz; crs += vx * uz - vz * ux; uu += ux * ux + uz * uz; vv += vx * vx + vz * vz; }
  if (uu < 1e-9 || vv < 1e-9) return null;
  const yaw = Math.atan2(crs, dot), ratio = Math.sqrt(vv / uu), s = o.scale || Math.max(TAP.sLo, Math.min(TAP.sHi, ratio)), q = ry(yaw, cT);
  const J = { yaw, s, t: [cX[0] - s * q[0], cX[1] - s * cT[1], cX[2] - s * q[2]], ratio };
  J.cm = 100 * Math.max(...pairs.map((_, i) => { const a = apply(J, T[i]); return Math.hypot(a[0] - X[i][0], a[2] - X[i][2]); }));
  return J; }

// The lock itself. tA, tB: the two known floor points in the scan ([x, z], or [x, y, z] where floors differ); xA, xB: where
// the visitor's taps hit the real floor (xr). o.scale: the scan's scale when an operator has measured it (anchors.json), else
// it is measured from these two taps; o.cam + o.box: the phone's xr position and the scan's floor box [x0, z0, x1, z1], to
// refuse a lock that would put the phone far outside the scan (the two points marked in the wrong order turn it half round).
// Returns {ok: true, yaw, s, t, ratio, clamped, tour, real (the two distances, m), worth (tapWorth of this lock)} or
// {ok: false, why, tour, real, ...}: why = 'close' (the points under TAP.min apart, or the taps plainly nearer than that), 'distance' (they differ by more than
// TAP.tol: not those two points), 'level' (the taps are not on one floor), 'outside'.
export function fromTwoPoints(tA, tB, xA, xB, o = {}) { const a = arP3(tA), b = arP3(tB), min = o.min ?? TAP.min, tol = o.tol ?? TAP.tol;
  const tour = Math.hypot(b[0] - a[0], b[2] - a[2]), real = Math.hypot(xB[0] - xA[0], xB[2] - xA[2]), base = { tour, real };
  if (tour < min || real < min * (1 - tol)) return { ok: false, why: 'close', min, ...base };
  const want = (o.scale || 1) * tour, ratio = real / tour, dy = (xB[1] - xA[1]) - (o.scale || 1) * (b[1] - a[1]);
  if (Math.abs(real - want) > tol * want) return { ok: false, why: 'distance', ratio, off: real - want, ...base };
  if (Math.abs(dy) > (o.level ?? TAP.level)) return { ok: false, why: 'level', dy, ratio, ...base };
  const J = fromPoints([{ tour: a, xr: xA }, { tour: b, xr: xB }], o);
  if (o.cam && o.box) { const c = unapply(J, o.cam), m = o.margin ?? 2, B = o.box;
    if (c[0] < B[0] - m || c[0] > B[2] + m || c[2] < B[1] - m || c[2] > B[3] + m) return { ok: false, why: 'outside', ratio, at: [c[0], c[2]], ...base }; }
  return { ok: true, ...J, clamped: !o.scale && J.s !== J.ratio, worth: tapWorth(Math.min(tour, real), !!o.scale), ...base }; }

// ---- anchor points: where a visitor can mark the floor -------------------------------------------------------------------------
// Doorways in walls.json: make_tour.walls_cells leaves a gap in a wall line where the filmed walk went through it, so a gap of
// door width between two pieces of one line, or between a piece and the outline's corner, is a doorway. `open` pieces (a side
// never filmed) are not gaps. Returns [{a: [x, z], b: [x, z], width}]. Two things to know about what comes back: a room whose
// door was never walked through has no gap at all, and the gap is a fixed 0.9 m cut centred on the walk, not the measured jambs.
export function doorGaps(wj, o = {}) { const min = o.min ?? 0.6, max = o.max ?? 2.4, near = o.near ?? 0.15, out = [];
  const segs = [...((wj && wj.walls) || []), ...((wj && wj.open) || [])].filter(w => Math.hypot(w[2] - w[0], w[3] - w[1]) > 0.05);
  const lines = [], ol = (wj && wj.outline && wj.outline.length > 2) ? wj.outline : [];
  ol.forEach((p, i) => { const q = ol[(i + 1) % ol.length]; lines.push({ p, q, side: true }); });
  const on = (L, w) => { const dx = L.q[0] - L.p[0], dz = L.q[1] - L.p[1], l = Math.hypot(dx, dz), ux = dx / l, uz = dz / l;
    const d = (x, z) => Math.abs((x - L.p[0]) * uz - (z - L.p[1]) * ux), t = (x, z) => (x - L.p[0]) * ux + (z - L.p[1]) * uz;
    return d(w[0], w[1]) <= near && d(w[2], w[3]) <= near ? [Math.min(t(w[0], w[1]), t(w[2], w[3])), Math.max(t(w[0], w[1]), t(w[2], w[3]))] : null; };
  const taken = segs.map(w => lines.some(L => on(L, w)));
  segs.forEach((w, i) => { if (taken[i]) return; const L = { p: [w[0], w[1]], q: [w[2], w[3]], side: false }; lines.push(L);   // an inner line
    segs.forEach((v, j) => { if (!taken[j] && on(L, v)) taken[j] = true; }); });
  for (const L of lines) { const l = Math.hypot(L.q[0] - L.p[0], L.q[1] - L.p[1]), ux = (L.q[0] - L.p[0]) / l, uz = (L.q[1] - L.p[1]) / l;
    const iv = segs.map(w => on(L, w)).filter(Boolean).sort((a, b) => a[0] - b[0]); if (!iv.length) continue;
    const pt = (t) => [L.p[0] + ux * t, L.p[1] + uz * t], gap = (t0, t1) => { const w = t1 - t0; if (w >= min && w <= max) out.push({ a: pt(t0), b: pt(t1), width: w }); };
    let end = L.side ? 0 : iv[0][0]; for (const v of iv) { if (v[0] > end) gap(end, v[0]); end = Math.max(end, v[1]); }
    if (L.side && end < l) gap(end, l); }
  return out.filter((g, i) => !out.slice(0, i).some(h => Math.hypot((g.a[0] + g.b[0] - h.a[0] - h.b[0]) / 2, (g.a[1] + g.b[1] - h.a[1] - h.b[1]) / 2) < 0.2)); }

// Every pair of floor points the page offers, best first: [{kind, name, a, b, sep, note?, by?, len?}].
//   'saved'  an operator's anchors.json: {anchors: [{name, a: [x, z], b: [x, z], note?}], scale?} (or the bare list)
//   'door'   a doorway from doorGaps (a and b are its two sides)
//   'wall'   the two ends of one side of the room's outline, a = the left one seen from inside the room
// `by`: the name of the place nearest to a door or wall (places: [{name, pos: [x, y, z]}]), so the page can say "the wall with
// the Main door". Pairs closer than TAP.min are left out; doors and walls are sorted widest apart first.
export function anchorPairs(wj, saved, places = []) { const out = [], sep = (a, b) => Math.hypot(b[0] - a[0], b[1] - a[1]), ok2 = (p) => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite);
  for (const s of (Array.isArray(saved) ? saved : (saved && saved.anchors) || [])) if (s && ok2(s.a) && ok2(s.b) && sep(s.a, s.b) >= TAP.min)
    out.push({ kind: 'saved', name: String(s.name || 'Anchor').slice(0, 60), note: s.note ? String(s.note).slice(0, 160) : '', a: s.a, b: s.b, sep: sep(s.a, s.b) });
  const by = (a, b, reach) => { let best = null, bd = reach; const dx = b[0] - a[0], dz = b[1] - a[1], l2 = dx * dx + dz * dz || 1;
    for (const p of places) { const k = Math.max(0, Math.min(1, ((p.pos[0] - a[0]) * dx + (p.pos[2] - a[1]) * dz) / l2)), d = Math.hypot(p.pos[0] - a[0] - k * dx, p.pos[2] - a[1] - k * dz) - (p.category === 'exit' ? 0.3 : 0);
      if (d < bd) { bd = d; best = p; } } return best ? best.name : null; };
  const ol = (wj && wj.outline && wj.outline.length > 2) ? wj.outline : [], c = ol.length ? [ol.reduce((s, p) => s + p[0], 0) / ol.length, ol.reduce((s, p) => s + p[1], 0) / ol.length] : [0, 0];
  const lr = (a, b) => { const mx = (a[0] + b[0]) / 2 - c[0], mz = (a[1] + b[1]) / 2 - c[1]; return (a[0] - b[0]) * mz - (a[1] - b[1]) * mx >= 0 ? [a, b] : [b, a]; };   // facing it from the middle of the room: left end first
  const found = [];
  for (const g of doorGaps(wj)) if (g.width >= TAP.min) { const [a, b] = lr(g.a, g.b); found.push({ kind: 'door', a, b, sep: g.width, by: by(a, b, 0.8) }); }
  ol.forEach((p, i) => { const q = ol[(i + 1) % ol.length], l = sep(p, q); if (l < TAP.min) return; const [a, b] = lr(p, q); found.push({ kind: 'wall', a, b, sep: l, len: l, by: by(a, b, 0.7) }); });
  return [...out, ...found.sort((u, v) => v.sep - u.sep)]; }

// ---- following the route -----------------------------------------------------------------------------------------------------
// fine = the route's points every ~0.25 m ([x, y, z]), s = the distance along it at each (poi_core ribbon().s).
const arAlong = (fine, s, d) => { const n = fine.length; d = Math.max(0, Math.min(s[n - 1], d)); let i = 1; while (i < n - 1 && s[i] < d) i++;
  const k = (d - s[i - 1]) / (s[i] - s[i - 1] || 1); return [fine[i - 1][0] + (fine[i][0] - fine[i - 1][0]) * k, fine[i - 1][2] + (fine[i][2] - fine[i - 1][2]) * k]; };
// Where the route turns: [{at: metres along, end: where its last bend is, dir: 'left' | 'right', deg}]. The heading over the `w` metres before a point
// against the `w` metres after it; a bend of 30 deg or more counts, and a bend spread over several points is one turn.
// Bends the same way within 2 m of each other (o.join) are one turn too, counted from the first.
// Left and right as the walker sees them (y up, so left of the heading (tx, tz) is (tz, -tx)).
export function turns(fine, s, o = {}) { const w = o.w ?? 0.75, minDeg = o.min ?? 30, out = [], n = fine.length; if (n < 3) return out; const end = s[n - 1]; let cur = null;
  const bend = (p, q, r, u) => { const ax = q[0] - p[0], az = q[1] - p[1], bx = u[0] - r[0], bz = u[1] - r[1]; return Math.hypot(ax, az) < 1e-6 || Math.hypot(bx, bz) < 1e-6 ? null : Math.atan2(bx * az - bz * ax, ax * bx + az * bz) * 180 / Math.PI; };   // + = to the left
  const shut = () => { if (cur) out.push({ at: cur.best.at, end: cur.best.at, a: cur.from, b: cur.last, dir: cur.best.dir }); cur = null; };
  for (let i = 1; i < n - 1; i++) { const d = s[i]; if (d < 0.2 || d > end - 0.2) continue; const q = [fine[i][0], fine[i][2]], deg = bend(arAlong(fine, s, d - w), q, q, arAlong(fine, s, d + w)); if (deg == null) continue;
    if (Math.abs(deg) < minDeg) { if (cur && d - cur.last > w) shut(); continue; }
    const t = { at: d, dir: deg > 0 ? 'left' : 'right', deg: Math.abs(deg) };
    if (cur && cur.best.dir !== t.dir) shut();
    if (!cur) cur = { best: t, from: d, last: d }; else { cur.last = d; if (t.deg > cur.best.deg) cur.best = t; } }
  shut(); const one = [];                                                                       // a corner cut on the slant is two bends the same way, a step or two apart: one turn to the walker
  for (const t of out) { const l = one[one.length - 1]; if (l && l.dir === t.dir && t.at - l.end <= (o.join ?? 2)) { l.end = t.at; l.b = t.b; } else one.push(t); }
  // how far it turns in all: the heading just before its first bend against the heading just after its last
  return one.map(t => ({ at: t.at, end: t.end, dir: t.dir, deg: Math.round(Math.abs(bend(arAlong(fine, s, t.a - w), arAlong(fine, s, t.a), arAlong(fine, s, t.b), arAlong(fine, s, t.b + w)) ?? 0)) })); }
// Where the walker is on the route. here = [x, z] (tour); T = turns(fine, s); o.face = the way the phone looks [x, z] (to say
// "turn around" when the route leads off behind the walker), o.off = how far from the route counts as off it (1.5 m), o.arrive
// = how near the end counts as there (0.8 m). Returns {d: metres along, off: metres from the route, left: metres to go, next:
// {dir: 'left' | 'right' | 'straight' | 'back' | 'arrive', in: metres, k: index in T or -1}, offRoute, arrived}.
export function progress(fine, s, T, here, o = {}) { const n = fine.length, end = n ? s[n - 1] : 0; if (n < 2) { const off = n ? Math.hypot(here[0] - fine[0][0], here[1] - fine[0][2]) : 0;
    return { d: 0, off, left: off, next: { dir: 'arrive', in: off, k: -1 }, offRoute: off > (o.off ?? 1.5), arrived: off <= (o.arrive ?? 0.8) }; }
  let best = Infinity, d = 0, hx = 0, hz = 0;
  for (let i = 1; i < n; i++) { const a = fine[i - 1], b = fine[i], dx = b[0] - a[0], dz = b[2] - a[2], l2 = dx * dx + dz * dz || 1e-9, k = Math.max(0, Math.min(1, ((here[0] - a[0]) * dx + (here[1] - a[2]) * dz) / l2));
    const e = Math.hypot(here[0] - a[0] - k * dx, here[1] - a[2] - k * dz); if (e < best - 1e-9) { best = e; d = s[i - 1] + k * (s[i] - s[i - 1]); hx = dx; hz = dz; } }
  const left = end - d, arrived = left <= (o.arrive ?? 0.8) && best <= (o.off ?? 1.5), k = T.findIndex(t => (t.end ?? t.at) > d - 0.4); let next;
  if (arrived) next = { dir: 'arrive', in: 0, k: -1 };
  else if (o.face && (o.face[0] * hx + o.face[1] * hz) / ((Math.hypot(o.face[0], o.face[1]) || 1) * (Math.hypot(hx, hz) || 1)) < -0.5 && (k < 0 || T[k].at - d > 1)) next = { dir: 'back', in: 0, k: -1 };
  else if (k >= 0) next = { dir: T[k].dir, in: Math.max(0, T[k].at - d), k };
  else next = { dir: 'straight', in: left, k: -1 };
  return { d, off: best, left, next, offRoute: best > (o.off ?? 1.5), arrived }; }
