// One shot, driven by the page's own scroll: the filmed walk, the room it becomes, the floor plan, and the way to the door in
// the real tour. The page scrolls as usual (nothing is held back); this only moves the picture behind the text.
// Used by the start page (js/pages/home.js).
//
//   <section class="story"> with children marked data-beat, in order: opening, film, build, plan, walk, arrive.
//   const stop = mountStory(section, { base: 'media/' });
import { openRoom } from './room.js';

const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const ramp = (s, a, b) => clamp((s - a) / (b - a));
const step = (s, a, b) => { const t = ramp(s, a, b); return t * t * (3 - 2 * t); };
const mix = (a, b, t) => a + (b - a) * t;
const mix3 = (a, b, t) => a.map((v, i) => mix(v, b[i], t));
const MID = [-0.54, 0.85, -0.76];                       // the middle of the room, metres

// Where the camera stands around the room: at (beat), az and el in degrees, r in metres, x and y shift of the picture (-1 to 1),
// z its size beside the text; yt the up and down shift on a phone held upright, where the room has the full width
const SHOTS = [
  { at: 0.1, az: -66, el: 33, r: 6.6, x: 0.5, y: -0.04, z: 0.8, yt: -0.5 },
  { at: 0.95, az: -28, el: 40, r: 7.0, x: 0.4, y: 0, z: 0.92, yt: 0.3 },
  { at: 1.6, az: 24, el: 36, r: 6.6, x: 0.42, y: 0, z: 0.9, yt: 0.3 },
  { at: 2.15, az: 66, el: 35, r: 6.4, x: 0.46, y: 0, z: 0.86, yt: 0.3 },
  { at: 2.72, az: 90, el: 87, r: 7.2, x: 0.4, y: 0, z: 1, yt: 0.34 },
  { at: 3.3, az: 90, el: 87, r: 7.2, x: 0.4, y: 0, z: 1, yt: 0.34 },
];
const STILL = [0, 1.36, 2.12, 3.22, 4.27, 5];           // the one picture of each beat for people who asked for less motion
const TALL = '(max-width: 759px), (max-width: 1100px) and (orientation: portrait)';
const ALL = 1.06;                                       // film time at which the last points have landed
const INTRO = 4600;                                     // milliseconds the room takes to appear when the page opens

function el(tag, cls, ...kids) {
  const n = document.createElement(tag); if (cls) n.className = cls;
  for (const k of kids) n.append(k);
  return n;
}

/** The tour's own controls (interface v2) over its picture: what a visitor sees when they search for the door. */
function makeHud() {
  const query = el('span', 'hud__query'), caret = el('i', 'hud__caret'), field = el('div', 'hud__field', el('i', 'hud__lens'), query, caret);
  const left = el('small'), name = el('b', '', 'Door'), go = el('span', 'hud__go', 'Take me there');
  const route = el('div', 'hud__route', el('i', 'hud__up'), el('span', 'hud__text', name, left), go);
  const root = el('div', 'hud', field, route); root.setAttribute('aria-hidden', 'true');
  return {
    root,
    set(s, metres, length) {
      const on = s > 4.0; root.toggleAttribute('data-on', on); if (!on) return;
      const typed = 'door'.slice(0, Math.round(ramp(s, 4.05, 4.2) * 4)), there = s > 4.93;
      query.textContent = typed || 'Search, or ask anything'; field.toggleAttribute('data-typed', Boolean(typed)); caret.hidden = s > 4.24;
      route.toggleAttribute('data-on', s > 4.22); go.hidden = there; go.textContent = s > 4.32 ? 'Stop' : 'Take me there'; go.toggleAttribute('data-hot', s > 4.32);
      name.textContent = there ? 'You have reached the door' : 'Door';
      left.textContent = there ? `${length.toFixed(1)} m from where you started` : `${metres.toFixed(1)} m, ${Math.max(1, Math.round(metres / 1.2))} s`;
    },
  };
}

export function mountStory(section, { base = 'media/' } = {}) {
  const calm = window.matchMedia('(prefers-reduced-motion: reduce)'), beats = [...section.querySelectorAll('[data-beat]')];
  const glc = el('canvas'), top = el('canvas'), hud = makeHud(), stage = el('div', 'story__stage', glc, top, hud.root), rail = el('div', 'story__rail', stage);
  glc.setAttribute('aria-hidden', 'true'); top.setAttribute('aria-hidden', 'true');
  section.prepend(rail);
  let room = null, raf = 0, dead = false, seen = true, cur = null, intro = 0, t0 = 0, mids = [], aim = [0, 0];
  const ptr = [0, 0], small = () => window.innerWidth < 760, tallQuery = window.matchMedia(TALL);
  const lite = small() || (navigator.deviceMemory || 8) <= 4 || Boolean(navigator.connection?.saveData);

  function measure() {
    const y = window.scrollY, vh = window.innerHeight;
    mids = beats.map((b) => { const r = b.getBoundingClientRect(); return y + r.top + r.height / 2 - vh / 2; });
    mids[0] = Math.min(mids[0], Math.max(0, section.getBoundingClientRect().top + y - 80));
  }

  /** The beat on screen as a number: 2.5 is half way from the third to the fourth. */
  function where() {
    const y = window.scrollY; let i = 0; while (i < mids.length - 2 && y > mids[i + 1]) i++;
    const s = i + ramp(y, mids[i], Math.max(mids[i] + 1, mids[i + 1]));
    return calm.matches ? STILL[Math.round(s)] : s;
  }

  function scene(s) {
    const [W, H] = room.box(), tall = tallQuery.matches, cover = room.cover();
    let i = 0; while (i < SHOTS.length - 2 && s > SHOTS[i + 1].at) i++;
    const a = SHOTS[i], b = SHOTS[i + 1], k = step(s, a.at, b.at), v = (n) => mix(a[n], b[n], k);
    const az = ((v('az') + ptr[0] * 7) * Math.PI) / 180, e = (clamp(v('el') + ptr[1] * 4, 12, 87.5) * Math.PI) / 180, r = v('r');
    const orbit = [MID[0] + r * Math.cos(e) * Math.cos(az), MID[1] + r * Math.sin(e), MID[2] + r * Math.cos(e) * Math.sin(az)];
    const fit = tall ? W * 1.02 : Math.min(W * 0.58, H * 1.04) * v('z'), shift = tall ? [0, v('yt')] : [v('x'), v('y')];
    // from the plan down to eye height, then along the captured pictures
    const fly = step(s, 3.3, 3.95), frame = ramp(s, 4.32, 4.94) * (room.info.cams.length - 1), cam = room.camAt(s > 4 ? frame : 0);
    const out = {
      eye: mix3(orbit, cam.p, fly), aim: mix3(MID, cam.p.map((q, j) => q + cam.f[j] * 1.2), step(fly, 0, 0.75)),
      zoom: Math.exp(mix(Math.log(fit / cover), 0, fly)), shift: shift.map((q) => q * (1 - fly)), cut: 1 - step(fly, 0.55, 0.95),
      film: ALL, solid: 1, walk: 0, walkAlpha: 1, phone: false, route: 0, routeAlpha: 1, from: 0, door: 0, photo: step(s, 3.93, 4.08), frame,
    };
    if (s < 0.8) {                                       // it appears out of the phone, and on the way down goes back into it
      const back = step(s, 0.2, 0.78);
      out.film = intro * ALL * (1 - back); out.solid = Math.min(step(intro, 0.35, 1), 1 - step(s, 0.15, 0.5)); out.walk = out.film / ALL;
      out.phone = intro < 1 || s > 0.2; out.walkAlpha = Math.max(1 - step(intro, 0.86, 1), step(s, 0.15, 0.3));
    } else if (s < 2.4) {
      out.walk = ramp(s, 0.8, 1.6); out.film = out.walk * ALL; out.solid = step(s, 1.6, 2.05); out.phone = s < 1.62; out.walkAlpha = 1 - step(s, 1.9, 2.2);
    }
    if (s > 2.6) {
      out.route = step(s, 2.62, 2.98); out.from = s > 3.3 ? (cam.s + 0.5) * fly : 0;
      out.routeAlpha = s < 4.1 ? 1 - step(s, 3.93, 4.02) : step(s, 4.22, 4.3) * (1 - step(s, 4.86, 4.95));
      out.door = s < 4.1 ? step(s, 2.9, 3.0) * (1 - step(s, 3.93, 4.02)) : step(s, 4.22, 4.3) * (1 - step(s, 4.82, 4.9)); out.doorY = mix(0.2, 0.95, fly);
    }
    return { out, left: Math.max(0, room.info.length - cam.s) };
  }

  function frame(now) {
    raf = 0; if (dead || !room || !seen) return;
    const to = where(); let busy = false;
    if (calm.matches) { cur = to; intro = 1; ptr.fill(0); } else {
      cur = cur == null || Math.abs(to - cur) > 1.6 ? to : cur + (to - cur) * 0.16;
      if (Math.abs(to - cur) < 0.0008) cur = to; else busy = true;
      if (intro < 1) { t0 ||= now; intro = cur > 0.7 ? 1 : clamp((now - t0) / INTRO); busy = true; }
      for (const j of [0, 1]) { ptr[j] += (aim[j] - ptr[j]) * 0.07; if (Math.abs(aim[j] - ptr[j]) > 0.002) busy = true; }
    }
    if (cur > 1.2) room.loadWalk(kick);
    const { out, left } = scene(cur); room.draw(out); hud.set(cur, left, room.info.length);
    if (busy) kick();
  }
  function kick() { if (!raf && !dead) raf = requestAnimationFrame(frame); }

  const onMove = (e) => { if (e.pointerType !== 'mouse' || calm.matches) return; aim = [(e.clientX / window.innerWidth) * 2 - 1, (e.clientY / window.innerHeight) * 2 - 1]; kick(); };
  const onSize = () => { if (dead) return; measure(); room?.size(); kick(); };
  const eye = new IntersectionObserver(([e]) => { seen = e.isIntersecting; if (seen) kick(); });
  const ro = new ResizeObserver(onSize);
  window.addEventListener('scroll', kick, { passive: true }); section.addEventListener('pointermove', onMove); calm.addEventListener('change', kick);
  eye.observe(section); ro.observe(section); ro.observe(stage); measure();

  /** No WebGL, or the data did not come: one picture of the same room, and the text stays as it is. */
  const still = () => {
    if (dead) return;
    const im = el('img', 'story__still'); im.src = typeof base === 'function' ? base('room.webp') : `${base}room.webp`; im.alt = ''; stage.replaceChildren(im); room = null;
  };
  glc.addEventListener('webglcontextlost', (e) => { e.preventDefault(); still(); });
  openRoom({ gl: glc, top, base, lite, maxDpr: small() ? 2 : 1.75 }).then((r) => {
    if (dead) return;
    if (!r) { still(); return; }
    room = r; onSize();
  }).catch((err) => { if (dead) return; console.warn('[namma] room', err); still(); });

  return () => {
    dead = true; cancelAnimationFrame(raf); eye.disconnect(); ro.disconnect();
    window.removeEventListener('scroll', kick); section.removeEventListener('pointermove', onMove); calm.removeEventListener('change', kick);
    glc.getContext('webgl2')?.getExtension('WEBGL_lose_context')?.loseContext(); rail.remove();
  };
}
