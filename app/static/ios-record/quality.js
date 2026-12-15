// NAMMA iPhone recorder: the Android app's live coach and video check, ported line by line from
// app/android/core (namma.core.Coach and namma.core.Quality, branch claude/wonderful-cori-i3fn41).
// Same limits, same messages, same meta.json columns, so the pipeline and the owner read iPhone takes
// exactly like Android takes. Plain script: loaded by the page (Coach) and by check-worker.js (Quality).
(function (root) {
  'use strict';

  // ---- Coach: live cues from motion sensors and the preview picture ------------------------------
  const CUE = {
    TURN: 'Turn slower',
    FLOOR: 'Aim higher: keep the floor out',
    CEILING: 'Aim lower: eye level',
    BLUR: 'Slow down: the picture is blurry',
    DARK: 'Too dark: switch more lights on',
    LIGHTS: 'Keep the same lights',
    PAN: "Walk, don't just turn: zoom with your feet",
  };
  const TURN_MAX = 35.0, PAN_DEG = 15.0, FLOOR_DEG = 25.0, CEILING_DEG = 30.0, DARK_LUMA = 45.0, COACH_BLUR_RATIO = 0.4;

  class Coach {
    constructor(cooldownMs = 6000) {
      this.cooldownMs = cooldownMs;
      this.counts = {};
      this.lastSaid = {};
      this.turnRate = 0; this.lastGyroT = 0; this.fastSince = -1;
      this.sharpHistory = []; this.blurRun = 0; this.lumaHistory = [];
      this.hasSteps = false; this.lastStep = 0; this.turnSince = -1;
    }
    get turnDegPerS() { return this.turnRate; }
    step(t) { this.lastStep = t; }
    fire(c, t) {
      const last = this.lastSaid[c] ?? -this.cooldownMs;
      if (t - last < this.cooldownMs) return null;
      this.lastSaid[c] = t; this.counts[c] = (this.counts[c] || 0) + 1; return c;
    }
    /** Angular speed in degrees per second (the web gives deg/s; Android's rad/s is converted there). */
    gyroDeg(t, deg) {
      const dt = this.lastGyroT === 0 ? 0 : (t - this.lastGyroT) / 1000; this.lastGyroT = t;
      const a = Math.min(1, Math.max(0, dt / 0.3)); this.turnRate += a * (deg - this.turnRate);
      if (this.turnRate > TURN_MAX) { if (this.fastSince < 0) this.fastSince = t; if (t - this.fastSince >= 500) return this.fire('TURN', t); }
      else this.fastSince = -1;
      if (this.hasSteps && this.turnRate > PAN_DEG) {
        if (this.turnSince < 0) this.turnSince = t;
        if (t - this.turnSince >= 3000 && t - this.lastStep > 3000) return this.fire('PAN', t);
      } else this.turnSince = -1;
      return null;
    }
    /** Degrees the back camera points above the horizon. */
    elevation(t, e) {
      if (e < -FLOOR_DEG) return this.fire('FLOOR', t);
      if (e > CEILING_DEG) return this.fire('CEILING', t);
      return null;
    }
    frame(t, luma, sharp) {
      if (luma < DARK_LUMA) return this.fire('DARK', t);
      this.lumaHistory.push([t, luma]);
      while (this.lumaHistory.length && t - this.lumaHistory[0][0] > 700) this.lumaHistory.shift();
      const old = this.lumaHistory[0][1];
      if (this.turnRate < 10 && old > 0 && Math.abs(luma - old) / old > 0.4) return this.fire('LIGHTS', t);
      const sorted = this.sharpHistory.length >= 8 ? [...this.sharpHistory].sort((a, b) => a - b) : null;
      const base = sorted ? sorted[Math.floor(sorted.length / 2)] : null;
      if (base != null && sharp < COACH_BLUR_RATIO * base) { this.blurRun++; if (this.blurRun >= 2) return this.fire('BLUR', t); }
      else { this.blurRun = 0; this.sharpHistory.push(sharp); if (this.sharpHistory.length > 40) this.sharpHistory.shift(); }
      return null;
    }
  }

  /** Elevation of the back camera from deviceorientation (beta, gamma in degrees). The camera looks along the
   *  device's -z axis; its up component is -cos(beta)cos(gamma) for any alpha (W3C DeviceOrientation frame). */
  function elevationFromOrientation(beta, gamma) {
    const r = Math.PI / 180;
    const up = -Math.cos(beta * r) * Math.cos(gamma * r);
    return Math.asin(Math.max(-1, Math.min(1, up))) / r;
  }

  // ---- Quality: will this video give a good 3D model? --------------------------------------------
  const COLUMNS = ['t', 'sharp', 'crisp', 'luma', 'texture', 'shift', 'ncc', 'turn_deg', 'elevation', 'steps'];
  const BREAK_SHIFT = 0.30, BREAK_NCC = 0.55, FAST_SHIFT = 0.15, BLUR_RATIO = 0.30, CRISP_MIN = 0.25, FLAT_TEXTURE = 0.015, JUMP = 0.35;
  const GOOD = 'good', RISKY = 'risky', BAD = 'bad';

  const rnd = (v, d) => Math.round(v * 10 ** d) / 10 ** d;
  function sampleJson(s) {
    return [rnd(s.t, 2), rnd(s.sharp, 1), rnd(s.crisp, 3), rnd(s.luma, 1), rnd(s.texture, 4), rnd(s.shift, 3), rnd(s.ncc, 3),
      Number.isNaN(s.turnDeg) ? null : rnd(s.turnDeg, 1), Number.isNaN(s.elevation) ? null : rnd(s.elevation, 1), Number.isNaN(s.steps) ? null : s.steps];
  }

  function laplacianVar(l, w, x0, y0, cw, ch) {
    let s = 0, s2 = 0, k = 0;
    for (let y = y0 + 1; y < y0 + ch - 1; y++) for (let x = x0 + 1; x < x0 + cw - 1; x++) {
      const i = y * w + x; const v = 4 * l[i] - l[i - 1] - l[i + 1] - l[i - w] - l[i + w]; s += v; s2 += v * v; k++;
    }
    if (k === 0) return 0;
    const m = s / k; return s2 / k - m * m;
  }

  function down(l, w, h, f) {
    const sw = Math.floor(w / f), sh = Math.floor(h / f), o = new Int32Array(sw * sh);
    for (let y = 0; y < sh; y++) for (let x = 0; x < sw; x++) {
      let s = 0; for (let dy = 0; dy < f; dy++) for (let dx = 0; dx < f; dx++) s += l[(y * f + dy) * w + x * f + dx];
      o[y * sw + x] = Math.trunc(s / (f * f));
    }
    return o;
  }

  function ncc(a, b, w, h, dx, dy, step) {
    const x0 = Math.max(0, dx), x1 = Math.min(w, w + dx), y0 = Math.max(0, dy), y1 = Math.min(h, h + dy);
    if ((x1 - x0) * (y1 - y0) < 0.35 * w * h) return -1;
    let sa = 0, sb = 0, saa = 0, sbb = 0, sab = 0, k = 0;
    for (let y = y0; y < y1; y += step) for (let x = x0; x < x1; x += step) {
      const p = a[y * w + x], q = b[(y - dy) * w + (x - dx)];
      sa += p; sb += q; saa += p * p; sbb += q * q; sab += p * q; k++;
    }
    const va = saa - sa * sa / k, vb = sbb - sb * sb / k;
    if (va < 1e-6 || vb < 1e-6) return (va < 1e-6 && vb < 1e-6) ? 1 : 0;
    return (sab - sa * sb / k) / Math.sqrt(va * vb);
  }

  function match(a, b, w, h) {
    const mx = Math.trunc(w * 0.4), my = Math.trunc(h * 0.25);
    let best = -2, bx = 0, by = 0;
    for (let dy = -my; dy <= my; dy++) for (let dx = -mx; dx <= mx; dx++) {
      const c = ncc(a, b, w, h, dx, dy, 2); if (c > best) { best = c; bx = dx; by = dy; }
    }
    return [Math.sqrt(bx * bx + by * by) / w, ncc(a, b, w, h, bx, by, 1)];
  }

  class Extractor {
    constructor() { this.prev = null; this.pw = 0; this.ph = 0; }
    add(t, luma, w, h, turnDeg = NaN, elevation = NaN, steps = NaN) {
      const c = Math.trunc(Math.min(w, h) * 6 / 10), x0 = Math.trunc((w - c) / 2), y0 = Math.trunc((h - c) / 2);
      const sharp = laplacianVar(luma, w, x0, y0, c, c);
      const half = down(luma, w, h, 2); const half2 = laplacianVar(half, Math.trunc(w / 2), Math.trunc(x0 / 2), Math.trunc(y0 / 2), Math.trunc(c / 2), Math.trunc(c / 2));
      const crisp = half2 > 1e-6 ? sharp / half2 : 0;
      let sum = 0; for (let i = 0; i < luma.length; i++) sum += luma[i];
      const f = Math.max(1, Math.trunc(Math.min(w, h) / 45)), sw = Math.trunc(w / f), sh = Math.trunc(h / f), small = down(luma, w, h, f);
      let edges = 0;
      for (let y = 1; y < sh - 1; y++) for (let x = 1; x < sw - 1; x++) {
        const i = y * sw + x;
        if (Math.abs(small[i + 1] - small[i - 1]) + Math.abs(small[i + sw] - small[i - sw]) > 24) edges++;
      }
      let shift = 0, n = 1;
      if (this.prev && this.pw === sw && this.ph === sh) [shift, n] = match(this.prev, small, sw, sh);
      this.prev = small; this.pw = sw; this.ph = sh;
      return { t, sharp, crisp, luma: sum / luma.length, texture: edges / ((sw - 2) * (sh - 2)), shift, ncc: n, turnDeg, elevation, steps };
    }
  }

  function runs(flag, minLen) {
    const out = []; let i = 0;
    while (i < flag.length) {
      if (!flag[i]) { i++; continue; }
      let j = i; while (j + 1 < flag.length && flag[j + 1]) j++;
      if (j - i + 1 >= minLen) out.push([i, j]); i = j + 1;
    }
    return out;
  }

  const sortedNums = (a) => [...a].sort((x, y) => x - y);
  const firstRun = (s, p) => { const x = s.find(p); return x ? x.t : null; };

  function finish(reasons, hard, samples, dur, stats = {}) {
    const score = Math.min(100, Math.max(0, 100 - reasons.reduce((a, r) => a + r.penalty, 0)));
    const verdict = (hard || score < 50) ? BAD : score < 75 ? RISKY : GOOD;
    return { score, verdict, reasons: [...reasons].sort((a, b) => b.penalty - a.penalty), stats: { ...stats, seconds: dur, samples: samples.length } };
  }

  function score(samples, locked = true, lockNote = '') {
    const reasons = []; let hard = false;
    const n = samples.length, dur = n > 1 ? samples[n - 1].t - samples[0].t : 0, dt = n > 1 ? dur / (n - 1) : 0.25;
    const add = (text, at, penalty) => reasons.push({ text, at, penalty });
    if (dur < 30) { add(`Too short (${Math.trunc(dur)} s): a room needs about 2 minutes`, null, 60); hard = true; }
    else if (dur < 60) add(`Short (${Math.trunc(dur)} s): a room usually needs about 2 minutes`, null, 15);
    if (dur > 12 * 60) add(`Very long (${Math.trunc(dur / 60)} min): film one floor per video`, null, 10);
    if (!locked) add('Exposure was not locked: walls will change brightness' + lockNote, null, 20);
    if (n < 8) return finish(reasons, true, samples, dur);

    const brk = samples.map((s, i) => i > 0 && s.luma >= DARK_LUMA && (s.shift > BREAK_SHIFT || s.ncc < BREAK_NCC || (!Number.isNaN(s.turnDeg) && s.turnDeg / dt > 100)));
    const breaks = runs(brk, 1);
    breaks.slice(0, 3).forEach((r) => add('Lost track here (moved or turned too fast, or the view changed at once)', samples[r[0]].t, 15));
    if (breaks.length > 3) add(`…and ${breaks.length - 3} more places like that`, null, 15 * (breaks.length - 3));
    if (breaks.length >= 4) hard = true;

    const fastSec = samples.filter((s) => (s.shift >= FAST_SHIFT && s.shift <= BREAK_SHIFT) || (!Number.isNaN(s.turnDeg) && s.turnDeg / dt > 35)).length * dt;
    if (fastSec >= 3) add(`Turned too fast for ${Math.trunc(fastSec)} s in total (3 s per quarter turn)`, firstRun(samples, (s) => s.shift > FAST_SHIFT), Math.min(20, Math.trunc(2 * fastSec)));

    const ref = sortedNums(samples.map((s) => s.sharp))[Math.min(Math.trunc(n * 0.8), n - 1)];
    const blurRuns = runs(samples.map((s) => s.sharp < BLUR_RATIO * ref), Math.max(2, Math.trunc(1.5 / dt)));
    const blurSec = blurRuns.reduce((a, r) => a + r[1] - r[0] + 1, 0) * dt;
    if (blurSec > 0) add(`Blurry for ${Math.trunc(blurSec)} s (moving too fast or shaking)`, samples[blurRuns[0][0]].t, Math.min(40, Math.trunc(100 * blurSec / dur) + 5));
    if (blurSec > 0.3 * dur) hard = true;

    const crispMed = sortedNums(samples.map((s) => s.crisp))[Math.trunc(n / 2)];
    if (crispMed < CRISP_MIN) { add('The whole video is soft (out of focus, a smudged lens or constant motion blur): clean the lens and move slower', null, 50); hard = true; }

    const flatRuns = runs(samples.map((s) => s.texture < FLAT_TEXTURE && s.luma >= DARK_LUMA), Math.max(2, Math.trunc(3.0 / dt)));
    const flatSec = flatRuns.reduce((a, r) => a + r[1] - r[0] + 1, 0) * dt;
    if (flatSec > 0) add(`Blank wall filled the picture for ${Math.trunc(flatSec)} s: put something in view, or film it from farther away`, samples[flatRuns[0][0]].t, Math.min(25, Math.trunc(3 * flatSec)));

    const darkFrac = samples.filter((s) => s.luma < DARK_LUMA).length / n;
    if (darkFrac > 0.1) add(`Too dark in ${Math.trunc(100 * darkFrac)} % of the video: switch more lights on`, firstRun(samples, (s) => s.luma < DARK_LUMA), Math.min(50, Math.trunc(100 * darkFrac)));
    if (darkFrac > 0.4) hard = true;

    const jumps = [];
    for (let i = 1; i < n; i++) { const a = samples[i - 1].luma, b = samples[i].luma; if (a > DARK_LUMA && samples[i].shift < 0.05 && Math.abs(b - a) / a > JUMP) jumps.push(i); }
    if (jumps.length) add(`The light changed ${jumps.length} time(s): keep the same lights on the whole time`, samples[jumps[0]].t, Math.min(20, 5 * jumps.length));

    let panSec = 0, turnSec = 0, totalSteps = NaN;
    if (samples.filter((s) => !Number.isNaN(s.steps) && !Number.isNaN(s.turnDeg)).length > n / 2) {
      const pre = new Float64Array(n + 1); for (let i = 0; i < n; i++) pre[i + 1] = pre[i] + (Number.isNaN(samples[i].steps) ? 0 : samples[i].steps);
      const k = Math.max(1, Math.trunc(1 / dt));
      for (let i = 0; i < n; i++) {
        const s = samples[i]; if (Number.isNaN(s.turnDeg) || s.turnDeg / dt < PAN_DEG) continue;
        turnSec += dt; if (pre[Math.min(n, i + k + 1)] - pre[Math.max(0, i - k)] === 0) panSec += dt;
      }
      totalSteps = pre[n];
      if (panSec >= 3) add(`Turned on the spot for ${Math.trunc(panSec)} s without walking: walk, don't pan`, null, Math.min(30, Math.trunc(2 * panSec)));
      if (panSec > 10 && panSec > 0.3 * turnSec) hard = true;
      if (dur >= 30 && totalSteps / dur < 0.4) add(`Barely walked (${Math.trunc(totalSteps)} steps in ${Math.trunc(dur)} s): walk around the room`, null, 25);
    }

    const el = samples.filter((s) => !Number.isNaN(s.elevation));
    if (el.length > n / 2) {
      const floor = el.filter((s) => s.elevation < -25).length / el.length;
      if (floor > 0.2) add(`Aimed at the floor ${Math.trunc(100 * floor)} % of the time: aim at eye level`, null, Math.min(25, Math.trunc(60 * floor)));
    }
    return finish(reasons, hard, samples, dur, { breaks: breaks.length, fast_s: fastSec, blurry_s: blurSec, pan_s: panSec, turn_s: turnSec,
      steps: Number.isNaN(totalSteps) ? null : totalSteps, blank_s: flatSec, crisp_median: crispMed, dark_frac: darkFrac, light_jumps: jumps.length, sharp_ref: ref });
  }

  function words(report) {
    if (!report.reasons.length) return 'Nothing wrong found';
    return report.reasons.map((r) => (r.at != null ? `${Math.trunc(r.at / 60)}:${String(Math.trunc(r.at) % 60).padStart(2, '0')}  ` : '') + r.text).join('\n');
  }

  root.NQ = { CUE, Coach, elevationFromOrientation, Extractor, score, words, sampleJson, COLUMNS, GOOD, RISKY, BAD, runs, laplacianVar, down, match, ncc };
})(typeof self !== 'undefined' ? self : globalThis);
