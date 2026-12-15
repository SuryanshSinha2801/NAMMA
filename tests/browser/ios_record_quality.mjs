// Checks the iPhone recorder's port of the Android video check (app/static/ios-record/quality.js) on synthetic frames:
// same frame -> no movement; a shifted frame -> the shift is found; a steady 2-minute take -> good; a 10 s take -> bad;
// a take with jumps and dark stretches -> worse. Run: node tests/browser/ios_record_quality.mjs
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
new Function(readFileSync(new URL('../../app/static/ios-record/quality.js', import.meta.url), 'utf8'))();
const NQ = globalThis.NQ;
const W = 480, H = 270;
// a wide random room picture (blocks of random grey, lightly smoothed); a frame is a window into it `off` pixels along
const BW = 4000, BIG = new Int32Array(BW * H); let seed = 7; const rnd = () => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648);
const blocks = Array.from({ length: (BW >> 3) * (H >> 3) + BW }, () => 40 + 200 * rnd());
for (let y = 0; y < H; y++) for (let x = 0; x < BW; x++) BIG[y * BW + x] = Math.round(blocks[(y >> 3) * (BW >> 3) + (x >> 3)] * 0.7 + 60 * Math.sin(x / 13) * Math.sin(y / 11) * 0.5 + 20);
function scene(off, bright = 1) {
  const l = new Int32Array(W * H); off = Math.round(off) % (BW - W);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) l[y * W + x] = Math.min(255, Math.max(0, Math.round(bright * BIG[y * BW + x + off])));
  return l;
}
let e = new NQ.Extractor();
const a = e.add(0, scene(0), W, H); const b = e.add(0.25, scene(0), W, H);
assert.equal(b.shift, 0); assert.ok(b.ncc > 0.99, 'same frame matches');
const c = e.add(0.5, scene(30), W, H);
assert.ok(Math.abs(c.shift - 30 / W) < 0.03, `shift found: ${c.shift}`);
assert.ok(a.texture > 0.015 && a.luma > 45, 'textured and bright');

function take(seconds, f) { const ex = new NQ.Extractor(); const s = []; for (let i = 0; i < seconds * 4; i++) s.push(ex.add(i / 4, f(i), W, H, 5, 0, NaN)); return s; }
const good = NQ.score(take(120, (i) => scene(i * 6)), true);
assert.equal(good.verdict, NQ.GOOD, NQ.words(good)); assert.equal(good.score, 100, NQ.words(good));
const short = NQ.score(take(10, (i) => scene(i * 6)), true);
assert.equal(short.verdict, NQ.BAD);
const unlocked = NQ.score(take(120, (i) => scene(i * 6)), false, ' (iPhone)');
assert.equal(unlocked.score, good.score - 20); assert.match(NQ.words(unlocked), /not locked.*iPhone/);
const rough = NQ.score(take(120, (i) => (i % 40 < 8 ? scene(i * 6, 0.2) : scene(i % 50 === 0 ? i * 6 + 300 : i * 6))), true);
assert.ok(rough.score < good.score, 'dark stretches and jumps cost points');
assert.equal(NQ.sampleJson(good.stats ? take(1, () => scene(0))[0] : null).length, NQ.COLUMNS.length);
const co = new NQ.Coach(); let fired = null; for (let t = 0; t <= 1000; t += 50) fired = co.gyroDeg(t + 1, 60) || fired;
assert.equal(fired, 'TURN');
assert.equal(Math.round(NQ.elevationFromOrientation(90, 0)) + 0, 0); assert.equal(Math.round(NQ.elevationFromOrientation(0, 0)), -90);
assert.equal(Math.round(NQ.elevationFromOrientation(0, 90)) + 0, 0); assert.equal(Math.round(NQ.elevationFromOrientation(135, 0)), 45);
console.log('ok: good', good.score, '| short', short.verdict, '| unlocked', unlocked.score, '| rough', rough.score, rough.verdict);
