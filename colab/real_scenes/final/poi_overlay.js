// Places in the tour page: pins in the 3D view and on the floor plan, search, a walkable route with the distance left, the
// arrival message, and the admin mode (?admin=1) that adds / edits / saves them. make_tour.py puts this file inside OVERLAY's
// module script, in one block after poi_core.js, so it uses that script's o, P, el, mini, big, camState, go, obs, q, find,
// draw3d ... and core's SpatialIndex, decodeNav, route, makePoi ... directly. Nothing here runs for a tour without
// nav.json / pois.json except the (empty) hooks, and every step is guarded: a fault here must never break the tour.
const $ = (id) => document.getElementById(id), qs = new URLSearchParams(location.search);
const store = { get: (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } }, set: (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (e) {} } };
// admin mode: ?admin=1. The Hugging Face sign-in comes back to this page with code + state; should the admin flag be lost on
// the way, a mark left in this tab before leaving brings it back for that one load.
let admin = qs.get('admin') === '1';
try { if (!admin && qs.has('code') && qs.has('state') && sessionStorage.getItem('nammaAdmin') === '1') admin = true; sessionStorage.removeItem('nammaAdmin'); } catch (e) {}
const getJson = async (u) => { try { const r = await fetch(u + '?v=' + Date.now(), { cache: 'no-store' }); return r.ok ? await r.json() : null; } catch (e) { return null; } };
const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// ---- data: the walkable grid, the places, one spatial index over places and object boxes ----
// nav0 = the grid as published; nav = the one routes use (nav0 with any test obstacles blocked out, see 'test obstacles')
let nav = null, nav0 = null, navJ = null; { const j = await getJson('./nav.json'); if (j && j.grid && typeof DecompressionStream !== 'undefined') { try { nav = nav0 = await decodeNav(j); navJ = j; } catch (e) { console.warn('nav.json unreadable: no routes', e); } } }
const live = await getJson('./pois.json'), DRAFT = 'nammaPois:' + location.pathname;
let scale = scaleOf(live), checks = readChecks(live), fixes = readFixes(live), mirrors = readMirrors(live); const M = (x) => x * scale.k;                 // metres shown = the model's x the taped scale (poi_core: accuracy)
const index = new SpatialIndex(); let pois = [], dirty = false, base = (live && live.updated) || null, removed = (live && Array.isArray(live.removed) ? live.removed.filter((x) => typeof x === 'string') : []);
obs.forEach((x) => { if (x.lo && x.hi) index.insert({ id: 'o:' + x.id, lo: x.lo, hi: x.hi, obj: x }); });
{ let list = readPois(live);
  if (admin) { try { const d = JSON.parse(store.get(DRAFT) || 'null'); if (d && d.dirty && Array.isArray(d.pois)) { list = readPois(d); dirty = true; base = d.base || base; if (Array.isArray(d.removed)) removed = d.removed; scale = scaleOf(d); checks = readChecks(d); fixes = readFixes(d); mirrors = readMirrors(d); } } catch (e) {} }   // unsaved edits survive a reload
  pois = list; pois.forEach((p) => index.insert({ id: p.id, pos: p.pos, poi: p })); }
const keep = () => { if (admin) store.set(DRAFT, dirty ? JSON.stringify({ dirty: true, base, pois, removed, scale: scale.taped ? scale : undefined, checks, fixes, mirrors }) : null); };
const byId = (id) => pois.find((p) => p.id === id);
let ring = null, qhits = new Set(), obstacles = [], gl = null;
let ownWalk = 0;                                                                              // when the page itself last switched to walk mode                              // spatial search circle, its hits; test obstacles; the glide
const ends = (t) => t.approach || [t.pos[0], t.pos[2]];                                      // where a route to it stops
const feet = (ix, iz) => (nav ? floorAt(nav, ix, iz) : 0);
const listeners = []; const changed = () => { drawDots(); drawPins(); listeners.forEach((f) => { try { f(pois); } catch (e) {} }); if (panel) panel.list(); };

// ---- toast (arrival and plain messages) ----
const toastEl = $('nm-toast'); let toastT = 0;
const toast = (msg, ok, ms = 4500) => { toastEl.textContent = msg; toastEl.classList.toggle('ok', !!ok); toastEl.style.display = 'block'; clearTimeout(toastT); toastT = setTimeout(() => { toastEl.style.display = 'none'; }, ms); };

// ---- 3D view: world point -> screen (the camera's own projection), for pins and the route line ----
const camC = () => (window.app && window.app.root ? window.app.root.findComponents('camera')[0] : null);
const view = () => (window.app && window.app.graphicsDevice ? window.app.graphicsDevice.canvas : null);          // the viewer's canvas (not the 3D floor plan's)
let V3 = null, vin = null, vout = null;
const project = (x, y, z) => { const c = camC(); if (!c) return null; const e = c.entity, p = e.getPosition(), fw = e.forward;
  const d = (x - p.x) * fw.x + (y - p.y) * fw.y + (z - p.z) * fw.z; if (d < 0.12) return null;                 // behind the camera
  if (!V3) { V3 = p.constructor; vin = new V3(); vout = new V3(); } vin.set(x, y, z); c.worldToScreen(vin, vout);
  return Number.isFinite(vout.x) && Number.isFinite(vout.y) ? [vout.x, vout.y, d] : null; };
// a screen point -> ray from the camera (as the object click of OVERLAY)
const rayAt = (sx, sy) => { const c = camC(); if (!c) return null; const a = c.entity.getPosition(), p = c.screenToWorld(sx, sy, 10);
  const d = [p.x - a.x, p.y - a.y, p.z - a.z], L = Math.hypot(d[0], d[1], d[2]) || 1; return { o: [a.x, a.y, a.z], d: [d[0] / L, d[1] / L, d[2] / L] }; };

// ---- pins ----
const pinsEl = $('nm-pins'), pinEl = new Map(); let goal = null, sel = null; let pinSig = '', pinVer = 0;
function drawPins() { const seen = new Set();
  pois.forEach((p) => { seen.add(p.id); let b = pinEl.get(p.id);
    if (!b) { b = document.createElement('button'); b.className = 'nm-pin'; b.innerHTML = '<span></span><i></i>'; pinsEl.appendChild(b); pinEl.set(p.id, b);
      b.onclick = (e) => { e.stopPropagation(); if (admin && panel) panel.edit(p.id); else if (p.category === 'help') openCard(p); else routeTo(p.id); }; }
    b.firstChild.textContent = p.name; b.title = p.category === 'help' ? (p.name + ' — tap for help') : (plainNote(p) || p.name); b.classList.toggle('ai', p.source === 'ai'); b.classList.toggle('help', p.category === 'help'); });
  pinEl.forEach((b, id) => { if (!seen.has(id)) { b.remove(); pinEl.delete(id); } }); pinFresh(); }
// 16 Dec (owner: "its lagging on phone even in fast"): measured on the hall tour at phone size, this function took 3.0-3.6 ms of
// every frame on a laptop, four times the 3D engine's own 0.7 ms: each pin's size was read (offsetWidth) right after the pin
// before it had been moved, so the browser laid the page out again for every pin, every frame, also while nothing moved.
// Now a pin's size is measured once per look (label shown / hidden) and kept for 2 s; nothing is done while the camera, the
// screen and the choice are as they were (never skipped in admin, where a pin is dragged); a pin is only written when it changed.
const pinBox = (b, far) => { const k = far ? '_f' : '_n'; if (!b[k]) b[k] = [b.offsetWidth, b.offsetHeight]; return b[k]; };
const pinPut = (b, t, o) => { if (b._t !== t) { b._t = t; b.style.transform = t; } if (o !== undefined && b._o !== o) { b._o = o; b.style.opacity = o; } };
function pinFresh() { pinEl.forEach((b) => { b._n = b._f = null; }); pinVer++; }
addEventListener('resize', pinFresh); setInterval(pinFresh, 2000);          // a restyle (the interface skin, a font) is picked up within 2 s
function placePins() { const c = camC(); if (!c) return; const e = c.entity, q = e.getPosition(), f = e.forward;
  const sig = [q.x, q.y, q.z, f.x, f.y, f.z, c.fov, innerWidth, innerHeight, goal && goal.id, arrived && arrived.id, sel, pinEl.size, pinVer].join();
  if (sig === pinSig && !admin) return; pinSig = sig; const todo = [];
  pinEl.forEach((b, id) => { const p = byId(id); const s = p && project(p.pos[0], p.pos[1], p.pos[2]);
    const isGoal = !!(goal && goal.id === id); b.classList.toggle('goal', isGoal || !!(arrived && arrived.id === id)); b.classList.toggle('sel', sel === id);
    if (!s || (s[2] > 30 && !isGoal)) { pinPut(b, 'translate(-9999px,0)'); return; }
    const far = s[2] > 9 && !isGoal && sel !== id; b.classList.toggle('far', far); todo.push([b, s, far, isGoal]); });
  todo.forEach((t) => { t[4] = pinBox(t[0], t[2]); });                     // every size first (a layout only for a pin not measured yet), then every move
  todo.forEach(([b, s, far, isGoal, box]) => pinPut(b, `translate(${Math.round(s[0] - box[0] / 2)}px,${Math.round(s[1] - box[1])}px)`, isGoal ? 1 : +Math.max(0.45, Math.min(1, 1.25 - s[2] / 20)).toFixed(2))); }

// ---- what can be done at a place, or where it leads (poi.link, core.safeLink; 10 Dec) ----
// One bar with one button, shown on arrival; the same button sits in the route bar, so nobody has to walk first. A link to
// another area of the venue (the stairs to Floor 2, the door to the next hall) opens in this tab: the visitor moves on, and
// that tour's ?at=<place> puts them beside its end of the stairs. Pay / book / call open outside; the tour stays as it was.
const act = $('nm-act'), actGo = $('nm-actgo'), rlink = $('nm-rlink'); let actP = null;
function openLink(p) { const l = safeLink(p && p.link), k = linkKind(l); if (!l) return false;
  if (k === 'web') window.open(l, '_blank', 'noopener'); else if (k === 'area') passDoor(l, linkText(p)); else location.href = l; return true; }
// through a door: the view goes dark, then the next area's tour opens in this tab. Back in the browser brings this page as it was, so the dark is taken off again.
const veil = document.createElement('div'); veil.id = 'nm-veil'; veil.setAttribute('role', 'status');
veil.style.cssText = 'position:fixed;inset:0;z-index:24;display:none;align-items:center;justify-content:center;background:#111;color:#e0dcdd;font:600 16px Arial,sans-serif;opacity:0;transition:opacity 280ms ease'; document.body.appendChild(veil);
const veilOn = (text) => { veil.textContent = text; veil.style.display = 'flex'; void veil.offsetWidth; veil.style.opacity = 1; }, veilOff = () => { veil.style.opacity = 0; setTimeout(() => { if (veil.style.opacity === '0') veil.style.display = 'none'; }, 320); };
let passing = false; addEventListener('pageshow', (e) => { if (e.persisted) { passing = false; veilOff(); } });
function passDoor(l, text) { if (passing) return; passing = true; hideAct(); veilOn(text + ' …'); if (document.pointerLockElement) document.exitPointerLock(); setTimeout(() => { location.href = l; }, 300); }
function showAct(p) { const t = linkText(p); if (!act || !t) return; actP = p; act.querySelector('b').textContent = p.name; act.querySelector('small').textContent = 'You are here' + (p.note ? ' · ' + String(p.note).slice(0, 80) : '');
  actGo.textContent = t + (isDoor(p) ? ' →' : ''); act.style.display = 'flex'; }
const isDoor = (p) => linkKind(safeLink(p && p.link)) === 'area';
function hideAct() { actP = null; if (act) act.style.display = 'none'; }
if (act) { actGo.onclick = (e) => { e.stopPropagation(); if (actP) openLink(actP); }; $('nm-actx').onclick = (e) => { e.stopPropagation(); doorNo = actP; hideAct(); }; }
if (rlink) rlink.onclick = (e) => { e.stopPropagation(); if (goal) openLink(goal); };
// A door to another area: the same bar comes up by itself as the visitor walks up to it, no route needed. Near (DOOR_IN metres),
// looking towards it, and with no wall in between; it goes when they turn away or leave. Enter goes through too, as the mouse
// may be steering the view. Closed with its x, it stays away until they have left the door.
const DOOR_IN = 3.2, DOOR_OUT = 3.8; let doorP = null, doorNo = null;
function doorSeen(c, p) { const w = window.nammaWalk, col = w && (w.collision || w._collision || w._pendingCollision); if (!col || typeof col.queryRay !== 'function') return true;
  const d = [p.pos[0] - c.x, p.pos[1] - c.y, p.pos[2] - c.z], L = Math.hypot(d[0], d[1], d[2]) || 1;
  try { const h = col.queryRay(c.x, c.y, c.z, d[0] / L, d[1] / L, d[2] / L, L); return !h || !Number.isFinite(h.x) || Math.hypot(h.x - c.x, h.y - c.y, h.z - c.z) > L - 0.7; } catch (e) { return true; } }
function doorNear() { const st = window.viewer && window.viewer.state, c = camState(), h = $('nm-help'); if (!st || !c || admin || passing || st.cameraMode === 'anim' || document.body.classList.contains('nm-touring') || (h && h.style.display === 'flex')) return null;
  const f = Math.hypot(c.fx, c.fz) || 1; let best = null, bd = Infinity;
  pois.forEach((p) => { if (!isDoor(p)) return; const dx = p.pos[0] - c.x, dz = p.pos[2] - c.z, d = Math.hypot(dx, dz), on = doorP === p; if (doorNo === p && M(d) > DOOR_OUT) doorNo = null;
    if (M(d) > (on ? DOOR_OUT : DOOR_IN) || d >= bd || Math.abs(p.pos[1] - c.y) > 2.2 || (dx * c.fx + dz * c.fz) / ((d || 1) * f) < (on ? (M(d) < 1.6 ? -0.3 : 0.35) : 0.5) || !doorSeen(c, p)) return; best = p; bd = d; });
  return best === doorNo ? null : best; }
if (act) { setInterval(() => { const p = doorNear(); if (p === doorP) return;
    if (p) { doorP = p; showAct(p); act.querySelector('small').textContent = matchMedia('(pointer: coarse)').matches ? 'Tap to go through' : 'Click, or press Enter'; }
    else { if (actP === doorP) hideAct(); doorP = null; } }, 200);
  addEventListener('keydown', (e) => { if (e.key !== 'Enter' || e.repeat || !doorP || actP !== doorP || /^(INPUT|TEXTAREA|SELECT|BUTTON|A)$/.test((e.target || {}).tagName || '')) return; e.preventDefault(); openLink(doorP); }); }

// ---- measure (10 Dec): two taps in the 3D view, the distance between them ----
// A tap lands where its ray meets the room's solid shape (the collision mesh the walker stands on: collision.queryRay), so a
// length is as good as that mesh, a few centimetres. With ?admin=1 a measurement can also be given its taped length: the
// first sets the tour's scale, the rest are checks (the accuracy sheet). Kept in pois.json with the places.
const msBtn = $('nm-ms'), msSvg = $('nm-msv'), msLab = $('nm-msl'); let msOn = false, msA = null, msB = null, msDn = null, onScale = () => {};
const surfaceAt = (sx, sy) => { const r = rayAt(sx, sy), w = window.nammaWalk, col = w && (w.collision || w._collision); if (!r || !col || typeof col.queryRay !== 'function') return null;
  try { const h = col.queryRay(r.o[0], r.o[1], r.o[2], r.d[0], r.d[1], r.d[2], 40); return h && Number.isFinite(h.x) ? [h.x, h.y, h.z] : null; } catch (e) { return null; } };
const msRaw = () => (msA && msB ? Math.hypot(msA[0] - msB[0], msA[1] - msB[1], msA[2] - msB[2]) : null);
function setMeasure(on) { msOn = !!on; if (!msBtn) return; msBtn.classList.toggle('on', msOn); msBtn.setAttribute('aria-pressed', msOn ? 'true' : 'false'); document.body.classList.toggle('nm-measuring', msOn);
  if (msOn) toast('Measure: tap two points, on a wall, the floor or an object.', false, 3500); else { msA = msB = null; drawMeasure(); } }
function measureTap(sx, sy) { const p = surfaceAt(sx, sy); if (!p) { toast('Nothing solid there. Tap a wall, the floor or an object.', false, 2500); return null; }
  if (!msA || msB) { msA = p; msB = null; } else msB = p; drawMeasure(true); return p; }
function drawMeasure(fresh) { if (!msSvg) return; const [ln, ca, cb] = msSvg.children, a = msA && project(msA[0], msA[1], msA[2]), b = msB && project(msB[0], msB[1], msB[2]);
  const dot = (c, s) => { c.style.display = s ? 'inline' : 'none'; if (s) { c.setAttribute('cx', s[0].toFixed(1)); c.setAttribute('cy', s[1].toFixed(1)); } }; dot(ca, a); dot(cb, b);
  ln.style.display = a && b ? 'inline' : 'none'; if (a && b) { ln.setAttribute('x1', a[0].toFixed(1)); ln.setAttribute('y1', a[1].toFixed(1)); ln.setAttribute('x2', b[0].toFixed(1)); ln.setAttribute('y2', b[1].toFixed(1)); }
  const raw = msRaw(); if (raw != null && fresh) { msLab.firstChild.textContent = fmtLen(M(raw)); msLab.querySelector('span').style.display = admin ? '' : 'none'; }
  const at = a && b ? [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2] : (a || b); if (raw == null || !at) { msLab.style.display = 'none'; return; }      // an end behind the camera: the label stays on the other
  msLab.style.display = 'flex'; const lw = msLab.offsetWidth, lh = msLab.offsetHeight;
  msLab.style.transform = `translate(${Math.round(Math.max(8, Math.min(innerWidth - lw - 8, at[0] - lw / 2)))}px,${Math.round(Math.max(8, Math.min(innerHeight - lh - 8, at[1] - lh - 12)))}px)`; }
if (msBtn) { msBtn.onclick = (e) => { e.stopPropagation(); setMeasure(!msOn); };
  addEventListener('pointerdown', (e) => { msDn = msOn && e.target === view() ? [e.clientX, e.clientY, Date.now()] : null; }, true);
  addEventListener('pointerup', (e) => { if (!msOn || !msDn) return; const ok = Math.hypot(e.clientX - msDn[0], e.clientY - msDn[1]) <= 8 && Date.now() - msDn[2] < 600; msDn = null; if (!ok) return;
    const r = e.target.getBoundingClientRect(); measureTap(e.clientX - r.left, e.clientY - r.top); }, true);
  addEventListener('keydown', (e) => { if (e.key === 'Escape' && msOn) setMeasure(false); });
  // the operator's two buttons on a measurement (admin): its taped length sets the scale, or is added as a check
  const tape = (what) => { const v = parseFloat(String(prompt(what, '') || '').replace(',', '.')); return v > 0.05 && v < 200 ? v : null; };
  $('nm-mss').onclick = (e) => { e.stopPropagation(); const raw = msRaw(); if (raw == null) return; const t = tape('What does the tape measure say for this length, in metres? (for example 0.92)'); if (t == null) return;
    const sc = makeScale(t, raw, (prompt('What did you tape? (for example: door width)', 'Door width') || '').trim()); if (!sc) { toast('That would change every length by more than 2x. Check the two points and the number.', false, 6000); return; }
    scale = sc; dirty = true; keep(); drawMeasure(true); onScale(); toast(`Scale set from the tape: every length × ${sc.k.toFixed(3)}. Save to keep it.`, true, 6000); };
  $('nm-msc').onclick = (e) => { e.stopPropagation(); const raw = msRaw(); if (raw == null) return; const t = tape('What does the tape measure say for this length, in metres?'); if (t == null) return;
    checks.push({ name: (prompt('What did you tape?', 'Check ' + (checks.length + 1)) || '').trim().slice(0, 60), taped: t, raw: Math.round(raw * 1e4) / 1e4 }); dirty = true; keep(); onScale();
    const a = accuracy(scale, checks), r = a.rows[a.rows.length - 1]; toast(`Twin ${fmtLen(r.twin)} against tape ${fmtLen(r.taped)}: ${r.err_cm > 0 ? '+' : ''}${r.err_cm} cm. Save to keep it.`, true, 6000); }; }

// ---- help annotation cards: a menu card anchored over its help pin (category 'help'), opened by tapping the pin ----
const hcard = $('nm-hcard'), hcTitle = hcard && hcard.querySelector('h2'), hcBody = hcard && hcard.querySelector('.bd'); let cardId = null;
let cardP = null;
function openCard(p) { if (!p || !hcard) return; cardId = p.id; cardP = p; hcBody.style.whiteSpace = p.fix ? 'pre-line' : ''; hcTitle.textContent = p.name; hcBody.textContent = (p.card || p.note || '').trim() || 'No help text yet.'; hcard.style.display = 'flex'; positionCard(); }
function closeCard() { cardId = null; if (hcard) { hcard.style.display = 'none'; hcard.style.transform = 'translate(-9999px,0)'; } }
function positionCard() { if (cardId == null || !hcard) return; const p = byId(cardId) || (cardP && cardP.id === cardId ? cardP : null); if (!p) return closeCard();
  const s = project(p.pos[0], p.pos[1], p.pos[2]); if (!s || s[2] > 40) { hcard.style.transform = 'translate(-9999px,0)'; return; }
  const w = hcard.offsetWidth, h = hcard.offsetHeight, m = 8;
  let x = Math.max(m, Math.min(innerWidth - w - m, s[0] - 24)), y = Math.max(m, Math.min(innerHeight - h - m, s[1] - h - 22));   // sits above the pin, tail over it
  hcard.style.transform = `translate(${Math.round(x)}px,${Math.round(y)}px)`; }
if (hcard) { const hx = $('nm-hcx'); if (hx) hx.onclick = (e) => { e.stopPropagation(); closeCard(); };
  ['pointerdown', 'pointerup', 'click', 'wheel'].forEach((t) => hcard.addEventListener(t, (e) => e.stopPropagation()));
  addEventListener('keydown', (e) => { if (e.key === 'Escape' && cardId != null) closeCard(); }); }

// ---- floor plan: dots for places, the route line (both the minimap and the big plan; the 3D plan through extra3d) ----
const plans = [mini, big].map((m) => ({ m, g: el('g', {}, null), line: el('polyline', { class: 'route', 'stroke-width': Math.max(3, 0.09 * f.px) }, null) }));
plans.forEach((pl) => { pl.m.sv.insertBefore(pl.line, pl.m.cone); pl.m.sv.insertBefore(pl.g, pl.m.cone); });
function drawDots() { plans.forEach((pl, k) => { pl.g.textContent = ''; const r = Math.max(5, 0.11 * f.px) * (k ? 1 : 1.25);
    pois.forEach((p) => { const [x, y] = P(p.pos[0], p.pos[2]);
      const c = el('circle', { cx: x, cy: y, r, 'stroke-width': Math.max(2, r * 0.45), class: 'poi' + (p.source === 'ai' ? ' ai' : '') + (goal && goal.id === p.id ? ' goal' : '') + (qhits.has(p.id) ? ' qhit' : '') }, pl.g);
      c.onclick = (e) => { e.stopPropagation(); closeFp(); if (admin && panel) panel.edit(p.id); else if (p.category === 'help') openCard(p); else routeTo(p.id); };
      const t = el('title', {}, c); t.textContent = p.name;
      if (k) { const lb = el('text', { x, y: y - r - 5, 'text-anchor': 'middle', class: 'lbl' }, pl.g); lb.textContent = p.name; lb.__dot = c; } });
    relabel(pl.m.sv); }); }                                                                     // with the spots: no label over another
extra3d = (g, pr) => { if (R && R.pts && R.pts.length > 1) { g.beginPath(); R.pts.forEach((p, i) => { const s = pr(p[0], 0.05, p[2]); i ? g.lineTo(s[0], s[1]) : g.moveTo(s[0], s[1]); }); g.lineWidth = 4; g.strokeStyle = '#e8a96b'; g.stroke(); }
  obstacles.forEach((b) => { g.beginPath(); for (let k = 0; k <= 28; k++) { const a = k / 28 * Math.PI * 2, q = pr(b.x + b.r * Math.cos(a), 0.02, b.z + b.r * Math.sin(a)); k ? g.lineTo(q[0], q[1]) : g.moveTo(q[0], q[1]); }
    g.closePath(); g.fillStyle = 'rgba(230,70,60,.55)'; g.fill(); g.lineWidth = 2; g.strokeStyle = '#ff8a80'; g.stroke(); });          // test obstacles
  // the places, for draw3d to lay out with the spots and draw (no label over another)
  return pois.map((p) => { const s = pr(p.pos[0], 1.0, p.pos[2]); return { x: s[0], y: s[1], r: 6, w: g.measureText(p.name).width + 4, h: 15, name: p.name,
    fill: goal && goal.id === p.id ? '#e8a96b' : '#fff', ring: p.source === 'ai' ? '#7fc8ff' : '#e8a96b', lw: 2.5 }; }); };

// ---- route: A* on the walkable grid from where the camera is, redone as the visitor moves; distance left; arrival ----
// goal: {id, name, pos, approach?, view?: annotation index of an object}. R: {pts, fine, len} of the current route.
// "Avoid steps" (10 Dec): routes without a step or a steep ramp, for a wheelchair, a trolley or tired legs. Kept for the visitor.
let stepFree = false; try { stepFree = localStorage.getItem('nammaStepFree') === '1'; } catch (e) {}
const bar = $('nm-route'), rname = $('nm-rname'), rdist = $('nm-rdist'), rarr = $('nm-rarr'), rview = $('nm-rview'), rgo = $('nm-rgo'), pathEl = $('nm-path'), ribH = pathEl.children[0], chH = pathEl.children[1], ribV = pathEl.children[2], chV = pathEl.children[3], behind = $('nm-behind');
let R = null, arrived = null, lastPlan = 0, lastAt = null;
// spoken turns (12 Dec): off until the visitor presses Voice; each instruction once, at most one every 2.5 s, the browser's own voice
const rnext = $('nm-rnext'), rsay = $('nm-rsay'); let sayOn = store.get('nammaTurnVoice') === '1', sayKey = null, sayT = 0;
// the device's own speech, with its best voice, in sentence-sized pieces; `done` once after the last piece
function deviceSay(text, tag, rate = 1, done = null) { const sy = window.speechSynthesis; if (!sy) return false; const v = bestVoice(sy.getVoices(), tag), parts = sayParts(text);
  try { sy.cancel(); parts.forEach((t, k) => { const u = new SpeechSynthesisUtterance(t); u.lang = v ? v.lang.replace('_', '-') : tag; if (v) u.voice = v; u.rate = rate; if (done && k === parts.length - 1) u.onend = done; sy.speak(u); }); } catch (e) {} return true; }
function speakTurn(text) { const sy = window.speechSynthesis; if (!sayOn || !sy || !text) return true; if (Date.now() - sayT < 2500) return false; sayT = Date.now();   // false: too soon, try again
  deviceSay(text, 'en-IN', 1.05); return true; }
const sayUi = () => { rsay.classList.toggle('on', sayOn); rsay.setAttribute('aria-pressed', String(sayOn)); }; sayUi();
rsay.onclick = (e) => { e.stopPropagation(); sayOn = !sayOn; store.set('nammaTurnVoice', sayOn ? '1' : '0'); sayUi(); sayT = 0; if (sayOn) speakTurn(rnext.textContent || 'Voice on'); else try { window.speechSynthesis.cancel(); } catch (x) {} };
const ARRIVE = 1.0, BAND = 0.55;                                                           // metres: arrival distance, the band's width
//                                                                         // metres from the end point
function stopRoute(silent) { sayKey = null; if (rnext) rnext.textContent = ''; document.body.classList.remove('nm-routing'); stopAuto(); if (!silent) stopGlide(); goal = null; R = null; bar.style.display = 'none'; [ribH, chH, ribV, chV].forEach((x) => x.setAttribute('d', '')); behind.style.display = 'none'; plans.forEach((pl) => pl.line.setAttribute('points', '')); drawDots(); if (!silent && fp.style.display === 'flex' && mode === '3d') draw3d(); }
function startRoute(t) { arrived = null; goal = t; R = null; lastPlan = 0; lastAt = null; rname.textContent = t.name; rdist.textContent = ''; rview.style.display = t.view != null ? '' : 'none';
  hideAct(); if (rlink) { const lt = linkText(t); rlink.textContent = lt; rlink.style.display = lt ? '' : 'none'; }
  bar.style.display = 'flex'; document.body.classList.add('nm-routing'); drawDots(); if (!tick(true)) return false;
  const v = window.viewer, st = v && v.state;
  if (st && st.cameraMode === 'anim' && !obstacles.length) { try { ownWalk = Date.now(); st.cameraMode = 'walk'; } catch (e) {} }
  if (R && R.pts && st && st.cameraMode !== 'walk') toast('Follow the line. Walk mode: the person button.', false, 3500);
  return true; }
// the floor's height at a point of the walkable grid, or null
const floorY = (x, z) => { if (!nav || !nav.floor) return null; const [ix, iz] = cellOf(nav, x, z); return walkable(nav, ix, iz) ? floorAt(nav, ix, iz) : null; };
function fineOf(pts) { const out = []; for (let i = 1; i < pts.length; i++) { const a = pts[i - 1], b = pts[i], n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[2] - a[2]) / 0.25));
    for (let k = i === 1 ? 0 : 1; k <= n; k++) { const x = a[0] + (b[0] - a[0]) * k / n, z = a[2] + (b[2] - a[2]) * k / n, y = floorY(x, z); out.push([x, (y == null ? a[1] + (b[1] - a[1]) * k / n : y) + 0.04, z]); } } return out; }   // on the floor under it: a straight line up a staircase follows the steps
// one step of the route loop; false when the route had to be given up
function tick(force) { if (!goal) return false; const c = camState(); if (!c) return true; const e = ends(goal), now = Date.now();
  const moved = !lastAt || Math.hypot(c.x - lastAt[0], c.z - lastAt[1]) > 0.25;
  if (nav && (force || (moved && now - lastPlan > 400))) { lastPlan = now; lastAt = [c.x, c.z]; const r = route(nav, [c.x, c.z], e, 3, { stepFree });
    if (r.ok) { const fine = fineOf(r.points); R = { pts: r.points, fine, len: r.length + r.from, steps: r.steps || 0, rb: ribbon(fine, BAND), hid: null }; rgo.style.display = canAuto() || canGlide() ? '' : 'none'; plans.forEach((pl) => pl.line.setAttribute('points', r.points.map((p) => P(p[0], p[2]).map((v) => v.toFixed(1)).join(',')).join(' '))); }
    else if (!R) { const nm = goal.name; stopRoute();
      toast(r.reason === 'steps-only' ? `The only way to ${nm} has steps. Turn off "Avoid steps" to see it.` : r.reason === 'unreachable' ? `No walkable way to ${nm} from here.` : r.reason === 'target-off-floor' ? `${nm} is not next to any floor that was filmed: no route.` : 'No walkable floor in this tour: no route.', false, 6000); return false; } }
  else if (!nav) R = { pts: null, fine: null, len: Math.hypot(c.x - e[0], c.z - e[1]) };          // no grid: straight-line distance only
  const d = Math.hypot(c.x - e[0], c.z - e[1]), len = R ? R.len : d;
  const ml = M(len); rdist.textContent = (ml < 10 ? ml.toFixed(1) : Math.round(ml)) + ' m' + (nav ? ' · ' + walkTime(ml) : ' (straight line)') + (R && R.steps ? ` · ${R.steps} step${R.steps > 1 ? 's' : ''}` : stepFree && nav && nav.floor ? ' · no steps' : '');
  if (R && R.fine) R.hid = hiddenParts(R.fine, [c.x, c.z], inOutline(c.x, c.z) ? walls : [], nav);                     // which of it is behind a wall from here
  const nx = R && R.pts ? (R.pts.find((p) => Math.hypot(p[0] - c.x, p[2] - c.z) > 0.6) || R.pts[R.pts.length - 1]) : [e[0], 0, e[1]];      // the next turn: where the arrow points
  rarr.style.transform = `rotate(${(Math.atan2(nx[2] - c.z, nx[0] - c.x) - Math.atan2(c.fz, c.fx)) * 180 / Math.PI}deg)`;
  if (R && R.pts) { const t = nextTurn(R.pts, [c.x, c.z], [c.fx, c.fz], pois, { name: goal.name, pos: goal.pos || [e[0], 0, e[1]] }, M);   // the next turn, in words (12 Dec)
    const busy = auto || gl, show = t && !(busy && t.key.startsWith('face:')); rnext.textContent = show ? t.text : '';
    if (show && t.key !== sayKey && speakTurn(t.say)) sayKey = t.key; } else rnext.textContent = '';
  let level = true; if (nav && nav.floor && R && R.pts && window.viewer && window.viewer.state.cameraMode === 'walk') { const w = window.nammaWalk, eh = w ? (w.eyeHeight || 1.3) + (w.hoverHeight || 0.2) : 1.5;
    level = Math.abs(c.y - eh - R.pts[R.pts.length - 1][1]) < 1.2; }                                              // standing a floor above or below it is not there
  if (d <= ARRIVE && len <= ARRIVE + 1.5 && level) { const t = goal; stopRoute(true); arrived = t; if (linkText(t)) showAct(t); else toast(`You have reached your destination: ${t.name}`, true, 6000);   // a place with a link: its own bar says so, with the button setTimeout(() => { if (arrived === t) arrived = null; }, 6000);
    api.onArrive.forEach((fn) => { try { fn(t); } catch (er) {} }); return false; }
  return true; }
setInterval(() => { try { if (goal) { tick(false); document.body.style.setProperty('--nm-rh', bar.offsetHeight + 'px'); } } catch (e) { console.warn(e); } }, 200);   // --nm-rh: the bar's height, for what sits under it on a phone
// "Take me there": walks the route for the visitor through the viewer's own controls, the way holding the stick forward
// would (viewer.setMoveInput, every frame) while turning to the next point of the route (the walk controller's target yaw).
// The viewer's collision and floor stay in charge, so it cannot pass a wall; it stops on arrival, on any input of the
// visitor's, when leaving walk mode, and when 3 s of pushing forward make no headway (something the grid did not know).
let auto = false, autoT = 0, autoPush = 0, autoFrom = null, autoOn = 0;
const canAuto = () => { const v = window.viewer, w = window.nammaWalk; return !!(nav && v && typeof v.setMoveInput === 'function' && w && w._targetAngles && typeof w._targetAngles.y === 'number'); };
function stopAuto(why) { if (!auto) return; auto = false; rgo.classList.remove('on'); rgo.textContent = 'Take me there'; try { window.viewer.setMoveInput(0, 0); } catch (e) {} if (why) toast(why, false, 4000); }
function startAuto() { if (!goal || !canAuto() || obstacles.length) return; const st = window.viewer.state; if (st.cameraMode !== 'walk') { try { ownWalk = Date.now(); st.cameraMode = 'walk'; } catch (e) {} }
  auto = true; autoOn = autoT = performance.now(); autoPush = 0; autoFrom = null; rgo.classList.add('on'); rgo.textContent = 'Stop'; }
function autoStep() { const v = window.viewer, w = window.nammaWalk, c = camState(), now = performance.now(), dt = Math.min(0.25, (now - autoT) / 1000); autoT = now;
  if (!goal || !R || !R.pts || !c || !canAuto()) { stopAuto(); return; }
  if (v.state.cameraMode !== 'walk') { if (now - autoOn > 2500) stopAuto(); return; }                             // (walk mode takes a moment to start)
  const e = ends(goal), nx = R.pts.find((p) => Math.hypot(p[0] - c.x, p[2] - c.z) > 0.5) || [e[0], 0, e[1]];
  const turn = ((Math.atan2(-(nx[0] - c.x), -(nx[2] - c.z)) * 180 / Math.PI - w._targetAngles.y) % 360 + 540) % 360 - 180;   // shortest way round
  w._targetAngles.y += Math.max(-360 * dt, Math.min(360 * dt, turn)); if (Math.abs(w._targetAngles.x) > 12) w._targetAngles.x *= 0.9;   // a full turn a second at most; look level
  const push = Math.abs(turn) < 40; v.setMoveInput(0, push ? 0.45 : 0);                                         // turn first, then walk
  if (!autoFrom || Math.hypot(c.x - autoFrom[0], c.z - autoFrom[1]) > 0.3) { autoFrom = [c.x, c.z]; autoPush = 0; }
  else if (push && (autoPush += Math.min(dt, 0.1)) > 3) stopAuto('Something is in the way here. Walk around it, the line will follow.'); }   // 3 s of pushing, no headway
rgo.onclick = (e) => { e.stopPropagation(); if (auto || gl) { stopAuto(); stopGlide(); } else if (!startGlide()) startAuto(); };   // the glide; the push-walk where it cannot run
addEventListener('keydown', (e) => { if ((auto || gl) && !/INPUT|TEXTAREA|SELECT/.test((e.target || {}).tagName || '') && /^(Key[WASD]|Arrow|Space|Escape)/.test(e.code || '')) { stopAuto(); stopGlide(); } }, true);
addEventListener('pointerdown', (e) => { if ((auto || gl) && e.target && e.target === view()) { stopAuto(); stopGlide(); } }, true);
// the switch shows only on a tour whose floor is not all on one level (a flat room has no steps to avoid)
{ const sf = $('nm-rsf'), levels = () => { if (!nav || !nav.floor) return false; let lo = Infinity, hi = -Infinity; for (let i = 0; i < nav.floor.length; i++) if (nav.grid[i]) { const f = nav.floor[i]; if (f < lo) lo = f; if (f > hi) hi = f; } return hi - lo > 0.12; };
  const show = () => { sf.style.display = levels() ? '' : 'none'; sf.classList.toggle('on', stepFree); sf.setAttribute('aria-pressed', String(stepFree)); };
  sf.onclick = (e) => { e.stopPropagation(); stepFree = !stepFree; try { localStorage.setItem('nammaStepFree', stepFree ? '1' : '0'); } catch (x) {} show(); R = null; lastPlan = 0; tick(true); };
  setTimeout(show, 0); addEventListener('nm-nav', show); }
$('nm-rx').onclick = (e) => { e.stopPropagation(); stopRoute(); }; rview.onclick = (e) => { e.stopPropagation(); if (goal && goal.view != null) go(goal.view); };
// the 3D view, every frame: the route as a band on the floor with arrow heads sliding the way to go, drawn in perspective (each
// edge point through the camera's own projection); the pins. What the visitor cannot see from where they stand (a wall in
// between) is still drawn, since it is a guide, but as a dashed outline with hollow arrows and a tag where it goes out of sight.
function drawBand() { const { L, R: Rr, s: dist } = R.rb, n = R.fine.length, hid = R.hid || [], W = innerWidth, H = innerHeight;
  const ok = (q) => q && q[2] < 45 && q[0] > -W && q[0] < 2 * W && q[1] > -H && q[1] < 2 * H, xy = (q) => q[0].toFixed(1) + ' ' + q[1].toFixed(1);
  const pl = new Array(n), pr = new Array(n);
  for (let i = 0; i < n; i++) { const a = project(L[i][0], L[i][1], L[i][2]), b = project(Rr[i][0], Rr[i][1], Rr[i][2]); pl[i] = ok(a) ? a : null; pr[i] = ok(b) ? b : null; }
  let dv = '', dh = '', tag = null, i = 0;
  while (i < n) { if (!pl[i] || !pr[i]) { i++; continue; } const h = !!hid[i]; let j = i; while (j + 1 < n && pl[j + 1] && pr[j + 1] && !!hid[j + 1] === h) j++;
    const e = j + 1 < n && pl[j + 1] && pr[j + 1] ? j + 1 : j;                                    // up to the first point of the next part: no gap between them
    if (e > i) { let d = 'M' + xy(pl[i]); for (let k = i + 1; k <= e; k++) d += 'L' + xy(pl[k]); for (let k = e; k >= i; k--) d += 'L' + xy(pr[k]); d += 'Z'; if (h) dh += d; else dv += d; }
    if (h && !tag && i > 0 && !hid[i - 1]) tag = [(pl[i][0] + pr[i][0]) / 2, (pl[i][1] + pr[i][1]) / 2];
    i = j + 1; }
  ribV.setAttribute('d', dv); ribH.setAttribute('d', dh);
  let cv = '', ch = '';
  for (const c of chevrons(R.fine, dist, BAND, 1.0, (performance.now() / 1000 * 0.5) % 1.0)) { const q = c.pts.map((p) => project(p[0], p[1], p[2])); if (!q.every(ok)) continue;
    const d = 'M' + q.map(xy).join('L') + 'Z'; if (hid[c.i]) ch += d; else cv += d; }
  chV.setAttribute('d', cv); chH.setAttribute('d', ch);
  if (tag) { behind.style.display = 'block'; behind.style.transform = `translate(${tag[0].toFixed(0)}px,${tag[1].toFixed(0)}px) translate(-50%,-160%)`; } else behind.style.display = 'none'; }
let drawFixes = null;
function frame() { try { placePins(); if (drawFixes) drawFixes(); if (msA) drawMeasure(); if (cardId != null) positionCard(); if (auto) autoStep(); if (gl) glideStep(); if (R && R.fine && R.rb) drawBand(); drawFloorMarks(); } catch (e) {} requestAnimationFrame(frame); }
requestAnimationFrame(frame);

function routeTo(id) { const p = byId(id); if (!p) return false; return startRoute(p); }
function routeToPoint(name, pos, view) { let approach = null; if (nav) { const s = snap(nav, pos[0], pos[2], 3); if (s) approach = centre(nav, s.ix, s.iz); }
  return startRoute({ id: null, name, pos, approach, view }); }

// ---- search: places first, then the object layer; choosing one starts the route (objects: fly there when there is no grid) ----
const hitOf = new Map(), catName = (p) => p.category.charAt(0).toUpperCase() + p.category.slice(1);
// the tour's filmed spots can be searched and walked to as well, so the search box has something in it on a tour where the
// admin has not placed anything yet (the first published places tour: no search box at all, 16 Nov)
const spotHits = (o.spots || []).map((sp, i) => ({ spot: i, label: esc(sp.title), size: 'Filmed spot', words: (sp.title + ' spot view').toLowerCase(), thumb: sp.thumb }));
extra = () => pois.map((p) => [p, distOf(p)]).sort((a, b) => (a[1] ?? 1e9) - (b[1] ?? 1e9)).map(([p, d]) => { let h = hitOf.get(p);
  const size = catName(p) + (d != null ? ` · <em>${d.toFixed(1)} m</em>` : '') + (p.note ? ' · ' + esc(p.note).slice(0, 60) : '') + (p.source === 'ai' && !/found by AI/.test(p.note || '') ? ' · found by AI' : '');
  if (!h || h.label !== esc(p.name) || h.size !== size) { h = { poi: p, label: esc(p.name), size, words: poiWords(p), thumb: p.thumb }; hitOf.set(p, h); } return h; }).concat(spotHits);
pick = (x) => { if (x.ai) aiFind(x.ai); else if (x.poi) { if (x.poi.category === 'help') openCard(x.poi); else pickPlace(x.poi); } else if (x.spot != null) go(x.spot); else go(x.i); };   // a help point: its card; a place: route; a spot or a thing: show it (27 Nov: it used to start a route, so the view asked for never came up)
const searchOn = () => { find.style.display = 'block'; q.placeholder = aiMeta ? 'Search, or ask for anything ...' : obs.length ? 'Search places and things ...' : 'Search places and spots ...'; };

// ---- AI find: type anything; the tour's own frames are searched for it (regions.json / regions.f16 from ai_find.py), and it
// is marked only when two filmed frames agree on where it is. The words are embedded in the browser with CLIP's text half
// (transformers.js, ~65 MB once, then cached); nothing is sent anywhere.
const aiMeta = await getJson('./regions.json'); let aiR = null, aiEmbed = null, aiBusy = false;
const TJS = 'https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.8.1';
const slug = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40) || 'thing';
async function aiLoad() {
  if (!aiR) { const r = await fetch('./regions.f16'); if (!r.ok) throw new Error('no search index in this tour'); aiR = decodeRegions(aiMeta, await r.arrayBuffer()); }
  if (!aiEmbed) { const T = await import(TJS), id = 'Xenova/' + String(aiMeta.model || 'openai/clip-vit-base-patch32').split('/').pop();
    const tok = await T.AutoTokenizer.from_pretrained(id), model = await T.CLIPTextModelWithProjection.from_pretrained(id, { dtype: 'q8' });
    aiEmbed = async (text) => { const out = await model(tok([text], { padding: true, truncation: true })), e = Array.from(out.text_embeds.data).slice(0, aiR.dim);
      const n = Math.hypot(...e) || 1; return e.map((v) => v / n); }; }
}
async function aiFind(text) { text = String(text || '').trim(); if (!text || !aiMeta) return null; if (aiBusy) { toast('Still looking ...'); return null; }
  aiBusy = true; toast(aiEmbed ? 'Looking for “' + text + '” ...' : 'Getting the AI model (about 65 MB, the first time only) ...', false, 60000);
  try { await aiLoad(); const r = aiSearch(await aiEmbed(aiR.prompt.replace('{}', text)), aiR); api.lastAi = Object.assign({ query: text }, r);
    if (!r.found) { toast('“' + text + '” was not found in this tour (nothing was seen from two sides).'); return r; }
    const p = addPoi({ id: 'ai-' + slug(text), name: text.charAt(0).toUpperCase() + text.slice(1), pos: r.found.pos, source: 'ai', category: 'other',
      confidence: r.found.frames.length >= 3 ? 0.8 : 0.6, note: 'found by AI in ' + r.found.frames.length + ' filmed views' });
    toast('Found: ' + p.name, true); routeTo(p.id); return r;
  } catch (e) { console.warn('AI find', e); toast('AI find could not run here: ' + (e && e.message ? e.message : e)); return null; } finally { aiBusy = false; } }
if (aiMeta && aiMeta.count) more = (s) => (s.length >= 3 && !parseSpatial(s) ? [{ ai: s, label: 'Find “' + esc(s) + '” with AI', size: aiEmbed ? 'looks through the filmed frames' : 'first use downloads a 65 MB model, then looks through the filmed frames', words: '' }] : []);
// places the find agent marked on Kaggle (pois_ai.json): part of the tour unless the admin removed or re-placed them
{ const a = await getJson('./pois_ai.json'); ((a && a.pois) || []).forEach((p) => { if (p && p.id && Array.isArray(p.pos) && !byIdEarly(p.id) && !removed.includes(p.id))
    { const poi = makePoi({ id: p.id, name: p.name, pos: p.pos, source: 'ai', category: 'other', thumb: p.thumb, stand: p.stand, confidence: p.confidence === 'high' ? 0.9 : p.confidence === 'medium' ? 0.7 : 0.4,
        note: p.review ? 'found by AI in one view: check it' : 'found by AI' }, nav); pois.push(poi); index.insert({ id: poi.id, pos: poi.pos, poi }); } }); }
function byIdEarly(id) { return pois.find((p) => p.id === id); }

// ---- spatial search (poi_core.parseSpatial): "near me", "nearest exit", "within 2 m of the main door", "panels near Spot 3" ----
// The spatial index says which places are in range: `within` reads only the hash-grid cells the circle touches, `nearest` grows
// rings of cells outwards until something fits. Each candidate is then routed with A* on the walkable grid and the list is
// ranked by WALKING distance, not straight-line distance (a place behind the panel line is further than it looks). The search
// circle is drawn on both floor plans and on the floor of the 3D view; the places found are lit on the plans.
const walkFrom = (A, p) => { if (!nav) return null; const r = route(nav, A, ends(p)); return r.ok ? r.length + r.from : null; };
let dCache = { at: null, m: new Map() };                                                   // walking distance from the camera, per place
function distOf(p) { const c = camState(); if (!c || !nav) return null;
  if (!dCache.at || Math.hypot(c.x - dCache.at[0], c.z - dCache.at[1]) > 0.3 || dCache.nav !== nav) dCache = { at: [c.x, c.z], nav, m: new Map() };
  if (!dCache.m.has(p.id)) dCache.m.set(p.id, walkFrom([c.x, c.z], p)); return dCache.m.get(p.id); }
const norm = (t) => String(t || '').toLowerCase().replace(/^the /, '').trim();
function placeNamed(name) { const n = norm(name); if (n.length < 3) return null; const all = pois.map((p) => ({ name: p.name, pos: p.pos, poi: p })).concat((o.spots || []).map((sp) => ({ name: sp.title, pos: [sp.x, 1.0, sp.z] })));
  return all.find((x) => norm(x.name) === n) || all.find((x) => norm(x.name).includes(n)) || all.find((x) => matchWords(n, x.name)) || null; }
function runSpatial(text) { const s = parseSpatial(text); if (!s) return null; let A, from = 'you', self = null;
  if (s.anchor === 'me') { const c = camState(); if (!c) return { s, rows: [], error: 'The view is not ready yet.' }; A = [c.x, c.z]; }
  else { const a = placeNamed(s.anchor); if (!a) return norm(s.anchor).length < 3 ? null : { s, rows: [], error: `No place called “${s.anchor}” in this tour.` }; A = [a.pos[0], a.pos[2]]; from = a.name; self = a.poi || null; }
  // a place fits by its name and kind only: a note that mentions a door does not make it a door
  const at = [A[0], 1.0, A[1]], fits = (it) => !!it.poi && it.poi !== self && matchWords(s.what, it.poi.name + ' ' + it.poi.category), flat = (p) => Math.hypot(p.pos[0] - A[0], p.pos[2] - A[1]);
  let hits = [];
  if (s.kind === 'within') hits = index.within(at, s.r + 2.5, fits).map((h) => h.item.poi).filter((p) => flat(p) <= s.r);     // a circle on the floor (+ room for height)
  else { const first = index.nearest(at, Infinity, fits); if (first) hits = index.within(at, first.d + 3, fits).map((h) => h.item.poi); }  // nearest, + what may be nearer on foot
  const rows = hits.map((p) => ({ p, flat: flat(p), walk: walkFrom(A, p) })).sort((a, b) => (a.walk ?? a.flat + 100) - (b.walk ?? b.flat + 100)).slice(0, s.kind === 'nearest' ? 3 : 6);
  return { s, A, from, r: s.kind === 'within' ? s.r : rows.length ? Math.max(0.5, rows[0].flat + 0.3) : 1, rows }; }
clean = cleanQuery;
spatial = (text) => { const res = runSpatial(text); if (!res) { if (ring) setRing(null); return null; }
  if (res.error) { setRing(null); return [{ info: 1, label: 'Spatial search', size: esc(res.error), words: '' }]; }
  const { s, rows, from } = res, what = s.what ? '“' + esc(s.what) + '”' : 'places', R0 = s.r < 1 ? Math.round(s.r * 100) + ' cm' : s.r + ' m';
  const head = s.kind === 'within' ? `${rows.length || 'No'} ${what} within ${R0} of ${esc(from)}` : rows.length ? `Nearest ${what} to ${esc(from)}` : `No ${what} in this tour`,
    sub = rows.length ? 'ranked by walking distance (A* on the floor grid)' : 'try another word, a bigger distance, or Find with AI';
  setRing({ x: res.A[0], z: res.A[1], r: res.r }, rows.map((x) => x.p.id));
  return [{ info: 1, label: head, size: sub, words: '' }].concat(rows.map((x) => ({ poi: x.p, label: esc(x.p.name), thumb: x.p.thumb, words: '',
    size: catName(x.p) + ' · ' + (x.walk != null ? `<em>${x.walk.toFixed(1)} m walk</em> · ${walkTime(x.walk)}` : `<em>${x.flat.toFixed(1)} m</em> straight line`) }))); };
const ringEls = [mini, big].map((m) => { const c = el('circle', { class: 'qring', 'stroke-width': Math.max(2, 0.025 * f.px), style: 'display:none' }, null); m.sv.insertBefore(c, m.sv.querySelector('circle')); return c; });
function setRing(r, ids) { ring = r; qhits = new Set(ids || []);
  ringEls.forEach((c) => { if (!r) { c.style.display = 'none'; return; } const [x, y] = P(r.x, r.z); c.setAttribute('cx', x); c.setAttribute('cy', y); c.setAttribute('r', r.r * f.px); c.style.display = ''; }); drawDots(); }
q.addEventListener('input', () => { if (!q.value.trim() && ring) setRing(null); });
// the search circle and the test obstacles on the floor of the 3D view (through the camera's own projection, as the route band)
function discPath(x, z, r, n) { const y = (navJ && navJ.floor_base || 0) + 0.02; let d = '', pen = false;
  for (let k = 0; k <= n; k++) { const a = k / n * Math.PI * 2, t = project(x + r * Math.cos(a), y, z + r * Math.sin(a)); if (!t || t[2] > 40) { pen = false; continue; }
    d += (pen ? 'L' : 'M') + t[0].toFixed(1) + ' ' + t[1].toFixed(1); pen = true; } return d; }
function drawFloorMarks() { if (!ring && !obstacles.length && drawFloorMarks.clear) return;                    // nothing marked: nothing to do (was two lookups and two writes every frame)
  const qr = pathEl.querySelector('.qr'), ob = pathEl.querySelector('.ob');
  if (qr) qr.setAttribute('d', ring ? discPath(ring.x, ring.z, ring.r, 72) : ''); if (ob) ob.setAttribute('d', obstacles.map((b) => discPath(b.x, b.z, b.r, 32)).join(''));
  drawFloorMarks.clear = !ring && !obstacles.length; }

// ---- choosing a place: the route, then the camera turns to it (walk mode) and the distance is said ----
function faceTo(pos) { const v = window.viewer, m = v && v.state.cameraMode, w = m === 'fly' ? droneCtl() : window.nammaWalk, c = camState(); if (!v || !w || !w._targetAngles || !c || (m !== 'walk' && m !== 'fly')) return;
  const yaw = Math.atan2(-(pos[0] - c.x), -(pos[2] - c.z)) * 180 / Math.PI, cur = w._targetAngles.y; w._targetAngles.y = cur + (((yaw - cur) % 360 + 540) % 360 - 180); }
function pickPlace(p) { if (!routeTo(p.id)) return; const st = window.viewer && window.viewer.state;
  if (st && st.cameraMode !== 'walk' && !obstacles.length) { try { ownWalk = Date.now(); st.cameraMode = 'walk'; } catch (e) {} }
  [700, 4600].forEach((ms) => setTimeout(() => { if (goal && goal.id === p.id && !gl && !auto) faceTo(p.pos); }, ms));       // (entering walk mode from outside the room first goes to a spot)
  if (R && R.len != null) toast(`${p.name}: ${M(R.len).toFixed(1)} m, about ${walkTime(M(R.len))} on foot. Follow the line, or press Take me there.`, true, 5000);
  if (ring) setTimeout(() => { if (document.activeElement !== q) setRing(null); }, 8000); }

// ---- "Take me there": the camera glides along the route (eased, 1.25 m/s, looking 1 m ahead, turning to the place at the end).
// It moves the walk controller itself, so the viewer's floor and collision still hold it; any key, drag or Stop ends it.
// In drone mode, or with test obstacles down, the glide drives the drone (fly) camera and never leaves drone mode (owner, 30 Nov:
// "take me there should work in drone mode too ... just ui show the drone mode during whole take me there motion"). From orbit
// with obstacles down it switches to drone first; with no obstacles, outside drone mode, it walks as before.
const droneCtl = () => { const f = window.nammaFly; return f && f._position && f._targetAngles ? f : null; };
function canGlide() { const w = window.nammaWalk; return !!(nav && ((w && w._position && w._targetAngles) || droneCtl())); }
function startGlide() { const v = window.viewer, c = camState(); if (!goal || !R || !R.fine || !c || !canGlide()) return false;
  const drone = !!droneCtl() && (obstacles.length > 0 || v.state.cameraMode === 'fly'), w = window.nammaWalk;
  if (!drone && !(w && w._position && w._targetAngles)) return false;
  try { if (drone) { if (v.state.cameraMode !== 'fly') v.state.cameraMode = 'fly'; } else if (v.state.cameraMode !== 'walk') { ownWalk = Date.now(); v.state.cameraMode = 'walk'; } } catch (e) {}
  // from where the visitor stands; from beyond the walkable floor (drone, overview, an old position outside) the walk begins at the
  // route's first point, never in a straight line through a wall to it
  const off = Math.hypot(R.fine[0][0] - c.x, R.fine[0][2] - c.z) > 0.6, pts = (off && !drone ? [] : [[c.x, 0, c.z]]).concat(R.fine), s2 = [0]; for (let i = 1; i < pts.length; i++) s2.push(s2[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][2] - pts[i - 1][2]));
  const to = (goal.pos || [ends(goal)[0], 1, ends(goal)[1]]).slice(), e0 = ends(goal); let len = s2[s2.length - 1];
  // stop where a person stands to look at it: back along the route until 1.2 m from the thing, staying within the arrival distance
  for (let k = pts.length - 1; k > 0; k--) { const p = pts[k]; if (Math.hypot(p[0] - to[0], p[2] - to[2]) >= 1.2 || Math.hypot(p[0] - e0[0], p[2] - e0[1]) >= ARRIVE - 0.15) { len = s2[k]; break; } }
  let eye = 1.35; try { eye = parseFloat(localStorage.getItem('nammaEye2')) || 1.35; } catch (e) {}
  const now = performance.now(); gl = { pts, s: s2, len, t0: now + 400, last: now, to, drone, y0: c.y, eyeY: ((navJ && navJ.floor_base) || 0) + eye };
  rgo.classList.add('on'); rgo.textContent = 'Stop'; return true; }
function stopGlide() { if (!gl) return; gl = null; rgo.classList.remove('on'); rgo.textContent = 'Take me there'; }
function glideStep() { const v = window.viewer, w = gl.drone ? droneCtl() : window.nammaWalk, now = performance.now(), dt = Math.min(0.1, (now - gl.last) / 1000); gl.last = now;
  if (!w || !v || v.state.cameraMode !== (gl.drone ? 'fly' : 'walk') || now < gl.t0) { if (now - gl.t0 > 2500) stopGlide(); return; }
  const T = Math.max(1.5, gl.len / 1.25), u = Math.min(1, (now - gl.t0) / 1000 / T), e = u < 0.5 ? 2 * u * u : 1 - (-2 * u + 2) ** 2 / 2, d = e * gl.len, q1 = along(gl.pts, gl.s, d);
  if (!q1) { stopGlide(); return; }
  if (gl.drone) {                                                                           // the drone: eases to eye height, and its collision
    const y = gl.y0 + (gl.eyeY - gl.y0) * Math.min(1, e * 3);                               // mover is told where it is (else it pulls it back)
    w._position.set(q1.p[0], y, q1.p[2]); if (w._mover && typeof w._mover.reset === 'function') w._mover.reset(w._position); }
  else { w._position.x = q1.p[0]; w._position.z = q1.p[2]; if (w._velocity) { w._velocity.x = 0; w._velocity.z = 0; }
    // up a staircase with few pictures a second one move passes several steps, and the body was left inside them: never below the floor here (the
    // viewer drops its collision while the feet are under a floor, _hold, and takes it back once they are above it)
    const fy = floorY(q1.p[0], q1.p[2]); const up = fy != null && w.eyeHeight > 0 ? fy + w.eyeHeight + (w.hoverHeight || 0) : null; if (up != null && (w._position.y < up - 0.15 || (w._pendingCollision && Math.abs(w._position.y - up) > 0.15))) { w._position.y = up; if (w._velocity) w._velocity.y = 0; } }
  const ahead = gl.len - d > 1.0 ? along(gl.pts, gl.s, d + 1.0).p : gl.to, yaw = Math.atan2(-(ahead[0] - q1.p[0]), -(ahead[2] - q1.p[2])) * 180 / Math.PI;
  const cur = w._targetAngles.y, dy = ((yaw - cur) % 360 + 540) % 360 - 180; w._targetAngles.y = cur + dy * Math.min(1, dt * 5);
  const cy = camState(), near = gl.len - d < 1.5, pitch = near && cy ? Math.max(-35, Math.min(25, Math.atan2(gl.to[1] - cy.y, Math.hypot(gl.to[0] - q1.p[0], gl.to[2] - q1.p[2])) * 180 / Math.PI)) : -6;
  w._targetAngles.x += (pitch - w._targetAngles.x) * Math.min(1, dt * 3);                    // level while walking, then up / down at the thing
  if (u >= 1 && (Math.abs(dy) < 3 || now - gl.t0 > T * 1000 + 2000)) stopGlide(); }

// ---- test obstacles: drop one on the floor plan and every route goes round it at once (the grid copy gets a 40 cm disc
// blocked, its clearance field is redone, the route is planned again). The walkable area can be shown on the plan: the floor
// the routes may use (from the collision mesh, body radius 25 cm), brighter where it is further from anything (A* prefers it).
const OB_R = 0.4; let obMode = false, walkOn = false, walkImg = null;
const obG = [mini, big].map((m) => { const g = el('g', {}, null); m.sv.insertBefore(g, m.sv.querySelector('circle')); return g; });
function drawObst() { obG.forEach((g) => { g.textContent = ''; obstacles.forEach((b) => { const [x, y] = P(b.x, b.z); el('circle', { cx: x, cy: y, r: b.r * f.px, class: 'obst' }, g); }); }); }
function drawWalk() { if (walkImg) { walkImg.remove(); walkImg = null; } if (!walkOn || !nav) return;
  const c = document.createElement('canvas'); c.width = nav.w; c.height = nav.h; const g = c.getContext('2d'), im = g.createImageData(nav.w, nav.h);
  for (let i = 0; i < nav.w * nav.h; i++) { if (nav.grid[i]) { const t = Math.min(1, nav.clear[i] / 6); im.data.set([70 + 60 * t, 190 + 40 * t, 120 + 30 * t, 80 + 90 * t], i * 4); }
    else if (nav0.grid[i]) im.data.set([235, 70, 60, 200], i * 4); }
  g.putImageData(im, 0, 0); const [x, y] = P(nav.x0, nav.z0);
  walkImg = el('image', { href: c.toDataURL(), x, y, width: nav.w * nav.cell * f.px, height: nav.h * nav.cell * f.px, class: 'walkmap', preserveAspectRatio: 'none' }, null);
  big.sv.insertBefore(walkImg, big.sv.children[1] || null); }
function rebuildNav() { if (!nav0) return;
  if (!obstacles.length) nav = nav0;
  else { const g = Uint8Array.from(nav0.grid); obstacles.forEach((b) => blockDisc(nav0, g, b.x, b.z, b.r)); const n = makeNav(navJ, g, null); n.floor = nav0.floor; nav = n; }
  drawObst(); drawWalk(); dCache = { at: null, m: new Map() };
  if (goal) { lastAt = null; R = null; tick(true); }
  if (fp.style.display === 'flex' && mode === '3d') draw3d(); }
function addObstacle(x, z, r = OB_R) { obstacles.push({ x, z, r }); stopGlide(); stopAuto(); rebuildNav(); toDrone(); const b = $('nm-fptools'); if (b) b.children[2].style.display = ''; return obstacles.length; }
// entering walk mode yourself (person button, or its key) clears the test obstacles: they are for showing the planner on the plan,
// not for walking (owner, 30 Nov: "when we enter walk remove all the obstacle"). Take me there and choosing a place also switch to
// walk mode; those keep them, so the glide still goes round them.
{ const hookOb = () => { const v = window.viewer; if (!v || !v.events) return setTimeout(hookOb, 300);
    v.events.on('cameraMode:changed', (m) => { if (m !== 'walk' || !obstacles.length || gl || auto || Date.now() - ownWalk < 3000) return;
      clearObstacles(); toast('Walk mode: test obstacles removed.', true, 2500); }); };
  hookOb(); }
// owner, 30 Nov: "when any one use the obstacle navigation just switch it to drone mode until they manually change it back to walk
// mode and when they switch it remove the obstacle". Drone = the viewer's fly camera, from where the camera is.
function toDrone() { const st = window.viewer && window.viewer.state; if (!st || st.cameraMode === 'fly') return; try { st.cameraMode = 'fly'; } catch (e) { return; }
  toast('Drone mode: watch the route go round the obstacles. Switch to walk mode (person button) to walk again: that removes the obstacles.', true, 6000); }
function clearObstacles() { obstacles = []; rebuildNav(); if (goal) tick(true); const b = $('nm-fptools'); if (b) b.children[2].style.display = 'none'; }
if (nav && admin) { const tools = document.createElement('div'); tools.id = 'nm-fptools';   // the walkable-area view and test obstacles are the operator's (audit, 10 Dec)
  tools.innerHTML = '<button class="nm-pill" title="The floor routes can use (from the collision mesh, body radius 25 cm); brighter = further from obstacles">Walkable area</button>'
    + '<button class="nm-pill" title="Click the floor plan to put a test obstacle there; routes go round it">Add obstacle</button><button class="nm-pill" style="display:none">Clear obstacles</button>';
  fp.querySelector('.box').appendChild(tools); const [bw, bo, bc] = tools.children;
  const capNow = () => { if (mode === '2d') cap.textContent = obMode ? 'Click the floor to drop a test obstacle (80 cm): the route goes round it' : 'Click a spot, a place or any point of the floor to get a route there'; };
  bw.onclick = (e) => { e.stopPropagation(); walkOn = !walkOn; bw.classList.toggle('on', walkOn); if (mode !== '2d') setMode('2d'); drawWalk(); capNow(); };
  bo.onclick = (e) => { e.stopPropagation(); obMode = !obMode; bo.classList.toggle('on', obMode); fp.classList.toggle('nm-obmode', obMode); if (mode !== '2d') setMode('2d'); capNow(); };
  bc.onclick = (e) => { e.stopPropagation(); clearObstacles(); toast('Obstacles cleared: routes use the whole floor again.', true, 2500); };
  fp.querySelectorAll('.tog button').forEach((b) => b.addEventListener('click', () => setTimeout(capNow, 0)));
  $('nm-exp').addEventListener('click', () => setTimeout(capNow, 0)); capNow();
  v2.addEventListener('click', (e) => { const sv = big.sv, m = sv.getScreenCTM(); if (!m) return; const pt = sv.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY;
    const u = pt.matrixTransform(m.inverse()), x = f.x0 + u.x / f.px, z = f.z0 + u.y / f.px;
    if (obMode) { const n = addObstacle(x, z); toast(`Obstacle ${n} placed${goal ? ': the route goes round it' : ''}.`, true, 2500); return; }
    routeToPoint('Point on the plan', [x, 0, z]); }); }

if (pois.length || admin || aiMeta || nav || spotHits.length) searchOn();

// ---- hooks (AI find, tests, the console) ----
function addPoi(p, quiet) { const poi = makePoi(p, nav); const old = byId(poi.id); if (old) { index.remove(old.id); pois[pois.indexOf(old)] = poi; } else pois.push(poi);
  index.insert({ id: poi.id, pos: poi.pos, poi }); removed = removed.filter((x) => x !== poi.id); if (admin) { dirty = true; keep(); } searchOn(); if (!quiet) changed(); return poi; }
function removePoi(id) { const p = byId(id); if (!p) return false; index.remove(id); pois.splice(pois.indexOf(p), 1); if (!removed.includes(id)) removed.push(id); if (goal && goal.id === id) stopRoute(); if (admin) { dirty = true; keep(); } changed(); return true; }
// ---- arriving from another area of the venue: ?at=<place id, or its name> puts the visitor beside that place, in walk mode,
// with their back to it (they have just come out of those stairs / that door) ----
{ const at = qs.get('at'), p = at ? (byId(at) || pois.find((x) => x.name.toLowerCase() === at.toLowerCase())) : null;
  // until they stand there the view stays dark (the filmed walk showed for a second)
  if (p) { let n = 0, got = -1; veilOn(''); const k = setInterval(() => { const v = window.viewer, st = v && v.state, w = window.nammaWalk;
      if (st && st.progress !== got) { got = st.progress; n = 0; }                                // still arriving: a big model on a slow line
      if (++n > 3000) { veilOff(); return clearInterval(k); }                                    // 10 minutes with nothing new
      // the page's own loading circle goes away after 2 minutes (make_tour.head): on a line slower than that the dark says how far it is
      if (document.body.classList.contains('namma-show') && st && !st.loaded) veil.textContent = 'Loading the room … ' + Math.round(st.progress || 0) + ' %';
      if (!document.body.classList.contains('namma-show') || !st || !w || !w._position) return;
      veil.textContent = 'Stepping in …'; if (st.cameraMode !== 'walk') { try { ownWalk = Date.now(); st.cameraMode = 'walk'; } catch (e) {} return; }
      clearInterval(k); setTimeout(() => { try { const e = ends(p), s = nav ? snap(nav, e[0], e[1], 1) : null;
        w._position.x = e[0]; w._position.z = e[1]; if (s && nav.floor) w._position.y = feet(s.ix, s.iz) + (w.eyeHeight || 1.3) + (w.hoverHeight || 0.2) + 0.05;
        if (w._velocity) { w._velocity.x = 0; w._velocity.z = 0; }
        const dx = e[0] - p.pos[0], dz = e[1] - p.pos[2]; if (w._targetAngles && Math.hypot(dx, dz) > 0.05) w._targetAngles.y = Math.atan2(-dx, -dz) * 180 / Math.PI;
        window.nammaAt = p.id; toast(`You are at ${p.name}`, true, 3500); } catch (er) { console.warn(er); } setTimeout(veilOff, 350); }, 700); }, 200); } }
// ---- a link straight to a route: ?to=<place id, or its name> (the AR page's "Show me in 3D", a shared link) ----
{ const to = qs.get('to'), p = to ? (byId(to) || pois.find((x) => x.name.toLowerCase() === to.toLowerCase())) : null;
  if (p) { let n = 0; const k = setInterval(() => { if (++n > 600) return clearInterval(k); if (!document.body.classList.contains('namma-show') || !window.viewer) return; clearInterval(k);
      setTimeout(() => { try { if (p.category === 'help') openCard(p); else pickPlace(p); } catch (e) { console.warn(e); } }, 600); }, 200); } }
const api = window.nammaPoi = { version: 1, admin, onArrive: [],
  list: () => pois.slice(), get: byId, nav: () => nav, index,
  aiFind, lastAi: null, add: (p) => addPoi(p),                                                                    // {name, pos [x, y, z], category?, note?, thumb?}
  addAi: (p) => addPoi(Object.assign({}, p, { source: 'ai' })),                               // + confidence 0..1; shown blue, "found by AI"
  remove: removePoi, routeTo, routeToPoint, clearRoute: () => stopRoute(), takeMeThere: (on) => (on === false ? stopAuto() : startAuto()), walking: () => auto,
  nearest: (pos, max) => index.nearest(pos, max == null ? Infinity : max), within: (pos, r) => index.within(pos, r),
  pick: (sx, sy) => { const r = rayAt(sx, sy); return r ? index.rayPick(r.o, r.d, 30) : null; },
  measure: { on: setMeasure, tap: measureTap, state: () => ({ on: msOn, a: msA, b: msB, raw: msRaw(), shown: msRaw() == null ? null : M(msRaw()) }) }, accuracy: () => accuracy(scale, checks),
  onChange: (fn) => { listeners.push(fn); }, route: () => (goal ? { goal, length: R ? R.len : null, points: R ? R.pts : null } : null), file: () => poisFile(pois, Date.now(), removed, { scale, checks, fixes, mirrors }) };

// ---- admin (?admin=1): drop / edit / move / delete, save to the live tour ----
let panel = null;
// the pencil shows only in admin mode (to leave it); visitors never see an editor button (30 Nov, owner: it opened admin mode
// "in plain sight"). Admin mode is entered with the tour's link + ?admin=1.
{ const b = $('nm-adminbtn'); if (b) { b.style.display = admin ? '' : 'none'; b.style.color = admin ? 'var(--nm-acc)' : ''; b.title = admin ? 'Leave admin mode' : 'Admin: places and collision';
    b.onclick = (e) => { e.stopPropagation(); const u = new URL(location.href); if (admin) u.searchParams.delete('admin'); else u.searchParams.set('admin', '1'); location.href = u.toString(); }; } }
if (admin) {
  const HUB = 'https://cdn.jsdelivr.net/npm/@huggingface/hub@2.11.2/+esm';                    // as v3/collision_editor.html
  const d = document.createElement('div'); d.id = 'nm-admin'; d.className = 'nm-panel';
  d.innerHTML = `<h1><span>Places <small id="nm-adirty"></small></span><button class="nm-btn" id="nm-ax" title="Leave admin mode"><svg width="20" height="20" viewBox="0 0 24 24"><g class="s"><use href="#nmCloseIcon"/></g><g class="f"><use href="#nmCloseIcon"/></g></svg></button></h1>
    <div class="r"><button class="nm-pill" id="nm-atap">Tap to place</button><button class="nm-pill" id="nm-actr" title="Pin where the middle of the screen points (P)">Pin at centre</button></div>
    <div class="list" id="nm-alist"></div>
    <div class="sec" id="nm-aform" style="display:none"><label>Name<input id="nm-aname" maxlength="80"></label>
      <label>Kind<select id="nm-acat">${CATEGORIES.map((c) => `<option value="${c}">${c.charAt(0).toUpperCase() + c.slice(1)}</option>`).join('')}</select></label>
      <label>Note<textarea id="nm-anote" maxlength="400"></textarea></label>
      <label>Link (optional): another area's tour, or pay / book / call<input id="nm-alink" maxlength="500" placeholder="../floor-2/index.html?at=Stairs or https://..."></label>
      <label id="nm-alinkll" style="display:none">Words on its button<input id="nm-alinkl" maxlength="24" placeholder="Go to Floor 2"></label>
      <label id="nm-acardl" style="display:none">Help card text (shown when a visitor taps this help point)<textarea id="nm-acard" maxlength="1500" placeholder="What this point explains ..."></textarea></label>
      <div class="r"><button class="nm-pill" id="nm-amove">Move</button><button class="nm-pill" id="nm-atest">Route</button><button class="nm-pill" id="nm-adel">Delete</button></div></div>
    <div class="sec"><b style="color:var(--nm-light)">Spots to re-film</b>
      <div class="st">Smudged, blurred or changed since filming? Paint over it, film a short clip there, send it: only what you painted is rebuilt.</div>
      <div class="r"><button class="nm-pill" id="nm-afix">Paint a bad area</button></div>
      <div id="nm-apaint" style="display:none;flex-direction:column;gap:6px"><div class="st" id="nm-apst">Outline: click around the bad area, then click the first point again. Brush: click once to start, move over the surface, click again to stop.</div>
        <div class="r" role="group" aria-label="Paint tool"><button class="nm-pill on" id="nm-aoutl" aria-pressed="true">Outline</button><button class="nm-pill" id="nm-abrush" aria-pressed="false">Brush</button></div>
        <div class="r" role="group" aria-label="Brush size"><button class="nm-pill" data-b="0.1">Small brush</button><button class="nm-pill" data-b="0.2">Medium</button><button class="nm-pill" data-b="0.4">Large</button></div>
        <div class="r"><button class="nm-pill" id="nm-aerase" aria-pressed="false">Erase</button><button class="nm-pill" id="nm-aundo">Undo point</button><button class="nm-pill" id="nm-apdone">Done painting</button></div></div>
      <div class="list" id="nm-afixl"></div>
      <label id="nm-aghl" style="display:none">GitHub token, to start fixes (kept in this browser only)<input id="nm-agh" type="password" autocomplete="off" placeholder="github_pat_..."></label></div>
    <div class="sec"><b style="color:var(--nm-light)">Mirrors and glass</b>
      <div class="st">3D shows a mirror as a room behind the wall, and people can walk into it or through a window. Mark each mirror, window or glass wall: the next rebuild makes it solid. Its picture is not changed. Do not mark a glass door people use.</div>
      <div class="r"><button class="nm-pill" id="nm-amir">Mark a mirror</button></div>
      <div id="nm-amirbar" style="display:none;flex-direction:column;gap:6px"><div class="st" id="nm-amirst">Click the 4 corners of the glass, on its frame (not on the reflection), then click the first corner again.</div>
        <div class="r"><button class="nm-pill" id="nm-amirundo">Undo corner</button><button class="nm-pill" id="nm-amirx">Cancel</button></div></div>
      <div class="list" id="nm-amirl"></div></div>
    <div class="sec"><b style="color:var(--nm-light)">Collision</b>
      <label style="flex-direction:row;align-items:center;gap:8px;cursor:pointer"><input type="checkbox" id="nm-acol" style="width:auto;flex:none">Show what walk mode bumps into (objects and walls)</label>
      <div class="r"><button class="nm-pill" id="nm-aedit">Collision editor ↗</button></div>
      <div class="st">The editor works on the published tour (it signs in with Hugging Face and saves to the same link). Republish with "collision" afterwards so routes follow the new shape.</div></div>
    <div class="sec"><b style="color:var(--nm-light)">Scale and accuracy</b><div class="st" id="nm-aacc"></div>
      <div class="r"><button class="nm-pill" id="nm-aaccx" style="display:none">Clear taped lengths</button></div></div>
    <div class="sec"><div class="r"><button class="nm-pill on" id="nm-apub">Save to the live tour</button><button class="nm-pill" id="nm-adl">Download</button></div>
      <div class="r" id="nm-aauth"><button class="nm-pill" id="nm-ain">Sign in with Hugging Face</button></div>
      <label id="nm-atokl" style="display:none">Or a write token (kept in this browser only)<input id="nm-atok" type="password" autocomplete="off" placeholder="hf_..."></label>
      <label>Space<input id="nm-aspace" placeholder="owner/namma-tour"></label>
      <div class="st" id="nm-ast"></div></div>`;
  document.querySelector('.nm-ui').appendChild(d);
  const st = $('nm-ast'), say = (s) => { st.textContent = s; }, form = $('nm-aform'), nameI = $('nm-aname'), catI = $('nm-acat'), noteI = $('nm-anote'), cardI = $('nm-acard'), cardL = $('nm-acardl'), linkI = $('nm-alink'), linkLI = $('nm-alinkl'), linkLL = $('nm-alinkll');
  const showLink = () => { const v = linkI.value.trim(), ok = !!safeLink(v); linkLL.style.display = ok ? '' : 'none'; linkI.style.borderColor = v && !ok ? '#e06c5a' : ''; linkI.title = v && !ok ? 'Not a link the tour will open: use https://, upi://pay?, tel:, mailto: or ../another-tour/' : ''; };
  const showCard = (cat) => { cardL.style.display = cat === 'help' ? '' : 'none'; const tb = $('nm-atest'); if (tb) tb.textContent = cat === 'help' ? 'Preview' : 'Route'; };
  d.querySelectorAll('input,select,textarea').forEach((x) => ['keydown', 'keyup', 'keypress'].forEach((t) => x.addEventListener(t, (e) => e.stopPropagation())));   // typing must not walk
  ['pointerdown', 'pointerup', 'click', 'wheel'].forEach((t) => d.addEventListener(t, (e) => e.stopPropagation()));
  const folder = location.pathname.split('/').filter(Boolean).filter((x) => !/\.html?$/.test(x)).join('/'), file = (folder ? folder + '/' : '') + 'pois.json';
  const spaceI = $('nm-aspace'), hv = (window.huggingface && window.huggingface.variables) || {};
  spaceI.value = store.get('nammaSpace') || hv.SPACE_ID || ''; spaceI.onchange = () => store.set('nammaSpace', spaceI.value.trim());
  let token = null; try { const t = JSON.parse(store.get('nammaHf') || 'null'); if (t && t.t && (!t.exp || t.exp > Date.now() + 60000)) token = t.t; } catch (e) {}
  const accShow = () => { const a = accuracy(scale, checks), el = $('nm-aacc'); $('nm-aaccx').style.display = a.scaled || a.n ? '' : 'none';
    el.textContent = (a.scaled ? `Scale: taped "${a.from.name || 'length'}" ${fmtLen(a.from.taped)}, every length × ${a.k.toFixed(3)}.` : 'Scale: from the assumed filming height, not taped yet. Tape one length (a door width), measure it with the ruler button, then Set scale.')
      + (a.n ? ` Checks: ${a.rows.map((r) => `${r.name || 'length'} ${fmtLen(r.taped)} → ${fmtLen(r.twin)} (${r.err_cm > 0 ? '+' : ''}${r.err_cm} cm)`).join('; ')}. Mean error ${a.mean_abs_pct} %, worst ${a.worst_cm} cm.` : a.scaled ? ' Tape a few more lengths and Add check: that is the accuracy sheet.' : ''); };
  onScale = () => { accShow(); mark(); }; setTimeout(accShow, 0);
  $('nm-aaccx').onclick = () => { if (!confirm('Clear the taped scale and all checks?')) return; scale = scaleOf(null); checks = []; dirty = true; keep(); onScale(); };
  const mark = () => { $('nm-adirty').textContent = dirty ? 'unsaved' : ''; $('nm-ain').textContent = token ? 'Signed in · sign out' : 'Sign in with Hugging Face'; $('nm-atokl').style.display = token ? 'none' : ''; };
  // place = where the ray first meets something: an object box or another pin (the spatial index), else the collision mesh
  // (the walk controller's capsule test, as a 3 cm ball marched along the ray), else the floor, else 2 m ahead
  const hitOfRay = (r) => { const hit = index.rayPick(r.o, r.d, 15, 0.2, (it) => !!it.obj); let t = null;
    const w = window.nammaWalk, col = w && w.collision, out = { x: 0, y: 0, z: 0 };
    if (col && typeof col.queryCapsule === 'function') { try { for (let k = 0.3; k <= 15; k += 0.04) if (col.queryCapsule(r.o[0] + r.d[0] * k, r.o[1] + r.d[1] * k, r.o[2] + r.d[2] * k, 0, 0.03, out)) { t = k; break; } } catch (e) { t = null; } }
    if (hit && (t == null || hit.t <= t + 0.05)) { const x = hit.item.obj; return { pos: [(x.lo[0] + x.hi[0]) / 2, (x.lo[1] + x.hi[1]) / 2, (x.lo[2] + x.hi[2]) / 2], name: x.label, thumb: x.thumb || null, how: 'object' }; }
    if (t != null) return { pos: [r.o[0] + r.d[0] * t, r.o[1] + r.d[1] * t, r.o[2] + r.d[2] * t], how: 'surface' };
    if (r.d[1] < -0.05) { let fy = 0; for (let n = 0; n < 3; n++) { const k = (fy - r.o[1]) / r.d[1], c = nav ? cellOf(nav, r.o[0] + r.d[0] * k, r.o[2] + r.d[2] * k) : null; fy = c ? feet(c[0], c[1]) : 0; }
      const k = (fy - r.o[1]) / r.d[1]; if (k > 0.2 && k < 15) return { pos: [r.o[0] + r.d[0] * k, fy, r.o[2] + r.d[2] * k], how: 'floor' }; }
    return { pos: [r.o[0] + r.d[0] * 2, r.o[1] + r.d[1] * 2, r.o[2] + r.d[2] * 2], how: 'ahead' }; };
  let placing = false, moving = null, fixing = false;
  // spots to re-film (poi_core: makeFix, fixGuide): tap the bad area; it gets a ring and its filming card
  const fixBtn = $('nm-afix'), setFixing = (on) => { fixing = on; placing = on; moving = null; document.body.classList.toggle('nm-place', on); fixBtn.classList.toggle('on', on);
    $('nm-atap').classList.remove('on'); $('nm-amove').classList.remove('on'); if (on) say('Tap the middle of the bad area in the 3D view.'); };
  const fixCard = (f) => openCard({ id: f.id, fix: true, pos: f.pos, name: 'Re-film this spot', card: fixGuide(f, scale.k) });
  const fixAt = (sx, sy, r) => { const at = surfaceAt(sx, sy) || hitOfRay(r).pos, c = camC(), e = c && c.entity.getPosition();
    const f = makeFix(at, e ? [e.x, e.y, e.z] : null); setFixing(false); if (!f) { say('Nothing there to mark. Tap a wall, the floor or an object.'); return; }
    fixes.push(f); dirty = true; keep(); mark(); fixList(); fixCard(f); say(`Spot ${fixes.length} marked. Tap its row to make the area bigger or smaller.`);
    const ev = window.viewer && window.viewer.events; if (ev) [0, 60, 400].forEach((ms) => setTimeout(() => { try { ev.fire('navigateCancel'); } catch (x) {} }, ms)); };
  const fixList = () => { const L = $('nm-afixl'); L.textContent = '';
    fixes.forEach((f, i) => { const row = document.createElement('div'); row.className = 'r';
      const b = document.createElement('button'); b.className = 'nm-pill';
      if (Array.isArray(f.pts)) { b.title = 'Tap to paint more or erase'; b.textContent = f.pts.length ? `Area ${i + 1} · ${(2 * f.r * scale.k).toFixed(1)} m` : `Area ${i + 1} · not painted yet`; b.onclick = () => setPaint(f); }
      else { b.title = 'Tap to change the size'; b.textContent = `Spot ${i + 1} · ${fixSizeName(f.r)}`; b.onclick = () => { f.r = nextFixSize(f.r); dirty = true; keep(); mark(); fixList(); }; }
      const g = document.createElement('button'); g.className = 'nm-pill'; g.textContent = 'How to film'; g.onclick = () => fixCard(f);
      const x = document.createElement('button'); x.className = 'nm-pill'; x.textContent = 'Remove'; x.title = 'Remove this area (fixed, or not needed)';
      x.onclick = () => { fixes = fixes.filter((y) => y !== f); if (cardId === f.id) closeCard(); dirty = true; keep(); mark(); fixList(); };
      const sc = document.createElement('button'); sc.className = 'nm-pill'; const j = fixJobs[f.id], ready = j && !j.started && j.stage === 'uploaded';   // uploaded, not started
      sc.textContent = ready ? 'Start fix' : j && j.started ? 'Upload another video' : 'Upload video';
      sc.title = 'Choose the short video you filmed of this area (How to film). It is uploaded, and only this area is rebuilt from it, as a new copy of the tour';
      sc.onclick = () => (ready ? startFix(f) : pickClip(f));
      x.onclick = ((rm) => () => { if (painting && painting.f === f) setPaint(null); rm(); })(x.onclick);
      row.append(b, g, sc, x); L.appendChild(row);
      const stl = document.createElement('div'); stl.className = 'st'; stl.id = 'nm-afst-' + f.id; L.appendChild(stl); showFix(f.id); });
    if (!fixes.length) L.innerHTML = '<div class="st">Nothing painted yet.</div>'; };
  // paint a bad area (13 Dec, owner: "why circle, why not a brush to paint on that surface"): drag on the 3D view; each dab is the
  // surface under the pointer (the collision mesh, as the measure tool), kept half a brush apart (poi_core: paintAdd, paintErase).
  // The left button / one finger paints; right-drag and the keys still move the view. Only the painted surface is rebuilt.
  // 14 Dec (owner: "brush is not dragging with trackpad", "point click make frame"): two tools. OUTLINE (default): click points
  // around the bad area; clicking the first point again (or Enter) fills it: the screen inside the outline is sampled and each
  // sample's surface becomes a dab, the same data as the brush. BRUSH: a tap starts painting that follows the pointer with no
  // button held (tap-to-click trackpads), another tap stops; a real drag still paints while held.
  let painting = null, brush = 0.2, erase = false, stroke = false, lastDab = 0, cur = null, tool = 'outline', latch = false, down = null, outl = [];
  const paintBar = $('nm-apaint'), eraseBtn = $('nm-aerase');
  const toolUi = () => { $('nm-aoutl').classList.toggle('on', tool === 'outline'); $('nm-aoutl').setAttribute('aria-pressed', tool === 'outline'); $('nm-abrush').classList.toggle('on', tool === 'brush'); $('nm-abrush').setAttribute('aria-pressed', tool === 'brush'); $('nm-aundo').style.display = tool === 'outline' ? '' : 'none'; };
  $('nm-aoutl').onclick = () => { tool = 'outline'; latch = stroke = false; toolUi(); say('Click around the bad area; click the first point again to fill it.'); };
  $('nm-abrush').onclick = () => { tool = 'brush'; outl = []; toolUi(); say('Click once to start painting, move over the surface, click again to stop.'); };
  $('nm-aundo').onclick = () => { outl.pop(); };
  const brushUi = () => { paintBar.querySelectorAll('[data-b]').forEach((x) => x.classList.toggle('on', +x.dataset.b === brush)); eraseBtn.classList.toggle('on', erase); eraseBtn.setAttribute('aria-pressed', String(erase)); };
  paintBar.querySelectorAll('[data-b]').forEach((x) => { x.onclick = () => { brush = +x.dataset.b; brushUi(); }; });
  eraseBtn.onclick = () => { erase = !erase; brushUi(); };
  const setPaint = (f) => { const was = painting && painting.f; if (was && !was.pts.length) fixes = fixes.filter((y) => y !== was);   // an area left empty is dropped
    if (fixing) setFixing(false); if (placing) setPlacing(false);
    painting = f ? { f } : null; erase = false; stroke = latch = false; outl = []; brushUi(); toolUi();
    document.body.classList.toggle('nm-painting', !!painting);   // 14 Dec: the photo strip and search stay away while painting (clicks land on the view)
    if (f) { const vs = window.viewer && window.viewer.state; try { if (vs && vs.cameraMode === 'anim') { vs.animationPaused = true; vs.cameraMode = 'fly'; } } catch (x) {} }   // the flythrough would move the surface under the brush
    paintBar.style.display = f ? 'flex' : 'none';
    fixBtn.classList.toggle('on', !!f); fixBtn.textContent = f ? 'Painting…' : 'Paint a bad area'; document.body.classList.toggle('nm-paint', !!f);
    if (cur) cur.style.display = 'none'; keep(); mark(); fixList();
    if (f) say(f.pts.length ? 'Outline or brush more, or Erase. Done painting when finished.' : 'Click around the bad area in the 3D view; click the first point again to fill it.');
    else if (was && was.pts.length) say('Area kept in this browser (Save to the live tour keeps it for good). Film it (How to film), then Upload video.'); };
  fixBtn.onclick = () => { if (mirroring) setMirror(false); if (painting) { setPaint(null); return; } const c = camC(), e = c && c.entity.getPosition(); const f = makePaint(e ? [e.x, e.y, e.z] : null, brush); fixes.push(f); setPaint(f); };
  $('nm-apdone').onclick = () => setPaint(null);
  const pickAt = (sx, sy) => { const r = rayAt(sx, sy); if (!r) return null; const p = surfaceAt(sx, sy); if (p) return p; const h = hitOfRay(r); return h.how === 'ahead' ? null : h.pos; };
  const showCur = (sx, sy, p) => { if (!cur) { cur = document.createElement('div'); cur.style.cssText = 'position:fixed;left:0;top:0;pointer-events:none;z-index:5;border:2px solid #fff;border-radius:50%;box-shadow:0 0 0 1px rgba(0,0,0,.6)'; document.querySelector('.nm-ui').appendChild(cur); }
    const a = p && project(p[0], p[1], p[2]), b = a && project(p[0], p[1] + brush, p[2]); if (!a || !b) { cur.style.display = 'none'; return; }
    const rad = Math.max(4, Math.min(innerWidth / 2, Math.hypot(a[0] - b[0], a[1] - b[1]))), cv = view(), o = cv ? cv.getBoundingClientRect() : { left: 0, top: 0 };
    cur.style.display = 'block'; cur.style.borderColor = erase ? '#ff5a5a' : '#fff'; cur.style.width = cur.style.height = Math.round(2 * rad) + 'px';
    cur.style.transform = `translate(${Math.round(o.left + a[0] - rad)}px,${Math.round(o.top + a[1] - rad)}px)`; };
  const dab = (e) => { const cv = e.target.getBoundingClientRect(), sx = e.clientX - cv.left, sy = e.clientY - cv.top, p = pickAt(sx, sy); showCur(sx, sy, p); if (!p || !(stroke || latch)) return;
    const f = painting.f, ch = erase ? paintErase(f, p, brush) > 0 : paintAdd(f, p, brush); if (ch) dirty = true; };
  const onCanvas = (e) => painting && e.target && e.target.tagName === 'CANVAS';
  const inPoly = (x, y, P) => { let c = false; for (let i = 0, j = P.length - 1; i < P.length; j = i++) if ((P[i][1] > y) !== (P[j][1] > y) && x < (P[j][0] - P[i][0]) * (y - P[i][1]) / (P[j][1] - P[i][1]) + P[i][0]) c = !c; return c; };
  // 14 Dec (owner: "if something is fully blank how will the outline help", "connect the dots"): the outline is filled as one
  // sheet: a plane fitted through the clicked points, covered edge to edge with dabs half a brush apart, so the rebuilt region
  // has no gaps even over a hole (the fix job grows new splats there from the new video's own 3D points). The brush grows with
  // the area so a big outline stays within PAINT_MAX.
  const fillOutline = () => { const f = painting && painting.f; if (!f || outl.length < 3) { say('Click at least 3 points around the area.'); return; }
    const n0 = outl.length, c = [0, 1, 2].map((k) => outl.reduce((a, q) => a + q[k], 0) / n0), X = outl.map((q) => q.map((v, k) => v - c[k]));
    const C = [0, 1, 2].map((i) => [0, 1, 2].map((j) => X.reduce((a, q) => a + q[i] * q[j], 0)));          // covariance -> plane by power iteration
    const mul = (M, v) => M.map((r) => r[0] * v[0] + r[1] * v[1] + r[2] * v[2]), nrm = (v) => { const L = Math.hypot(...v) || 1; return v.map((x) => x / L); };
    let u = nrm([1, 0.3, 0.2]); for (let i = 0; i < 50; i++) u = nrm(mul(C, u));                        // first axis
    let v = nrm([-u[1], u[0] + 0.1, 0.4]); for (let i = 0; i < 50; i++) { v = mul(C, v); const d = v[0] * u[0] + v[1] * u[1] + v[2] * u[2]; v = nrm(v.map((x, k) => x - d * u[k])); }   // second axis
    const P = X.map((q) => [q[0] * u[0] + q[1] * u[1] + q[2] * u[2], q[0] * v[0] + q[1] * v[1] + q[2] * v[2]]);
    let area = 0; for (let i = 0, j = P.length - 1; i < P.length; j = i++) area += (P[j][0] + P[i][0]) * (P[j][1] - P[i][1]); area = Math.abs(area / 2);
    const need = 2 * Math.sqrt(area / (PAINT_MAX - f.pts.length - 20 || 1)), b = [0.1, 0.2, 0.4].find((x) => x >= Math.max(brush, need)) || 0.4;
    const st = b * 0.51, xs = P.map((q) => q[0]), ys = P.map((q) => q[1]); let n = 0;
    for (let y = Math.min(...ys); y <= Math.max(...ys) + 1e-6; y += st) for (let x = Math.min(...xs); x <= Math.max(...xs) + 1e-6; x += st) {
      if (!inPoly(x, y, P)) continue; const q = [0, 1, 2].map((k) => c[k] + x * u[k] + y * v[k]);
      if (erase ? paintErase(f, q, b) > 0 : paintAdd(f, q, b)) n++; }
    for (const q of outl) if (!erase && paintAdd(f, q, b)) n++;                                           // and the outline itself
    outl = []; dirty = true; keep(); mark(); fixList();
    say(n ? (erase ? `Removed ${n} patches.` : `Area filled edge to edge (${(area * scale.k * scale.k).toFixed(1)} m², ${f.pts.length} patches). Outline more, or Done painting.`) : 'Nothing filled: click points further apart.'); };
  addEventListener('keydown', (e) => { if (!painting || tool !== 'outline') return; if (e.key === 'Enter') fillOutline(); else if (e.key === 'Backspace' && outl.length) { e.preventDefault(); outl.pop(); } });
  window.addEventListener('pointerdown', (e) => { if (!onCanvas(e) || e.button !== 0 || !e.isPrimary) return; e.stopPropagation(); e.preventDefault();
    if (tool === 'outline') { const cv = e.target.getBoundingClientRect(), sx = e.clientX - cv.left, sy = e.clientY - cv.top;
      const a = outl.length >= 3 && project(outl[0][0], outl[0][1], outl[0][2]); if (a && Math.hypot(a[0] - sx, a[1] - sy) < 16) { fillOutline(); return; }
      let p = pickAt(sx, sy);
      if (!p && outl.length) { const r = rayAt(sx, sy), dd = outl.reduce((a, q) => a + Math.hypot(q[0] - r.o[0], q[1] - r.o[1], q[2] - r.o[2]), 0) / outl.length; p = r.d.map((x, k) => r.o[k] + x * dd); }   // empty air (a hole): at the depth of the other points
      if (!p) { say('Start on a surface next to the bad area (its edge). Later points can be over the empty part.'); return; } outl.push(p);
      say(outl.length < 3 ? `Point ${outl.length}. Keep clicking around the area.` : `Point ${outl.length}. Click the first point (or press Enter) to fill.`); return; }
    if (latch) { latch = false; stroke = false; keep(); mark(); fixList(); say('Stopped. Click again to paint more.'); return; }
    stroke = true; down = { x: e.clientX, y: e.clientY, t: performance.now() }; try { e.target.setPointerCapture(e.pointerId); } catch (x) {} dab(e); }, true);
  window.addEventListener('pointermove', (e) => { if (!onCanvas(e)) return; if (tool === 'outline') { const cv = e.target.getBoundingClientRect(); outl.hover = [e.clientX - cv.left, e.clientY - cv.top]; return; }
    if (stroke) { e.stopPropagation(); e.preventDefault(); } const t = performance.now(); if (t - lastDab < 25) return; lastDab = t; dab(e); }, true);
  window.addEventListener('pointerup', (e) => { if (!stroke) return; e.stopPropagation();
    if (down && Math.hypot(e.clientX - down.x, e.clientY - down.y) < 6 && performance.now() - down.t < 350) { latch = true; down = null; say('Painting: move over the surface. Click again to stop.'); return; }   // a tap: keep painting with no button held
    stroke = false; down = null; keep(); mark(); fixList();
    const ev = window.viewer && window.viewer.events; if (ev) [0, 60, 400].forEach((ms) => setTimeout(() => { try { ev.fire('navigateCancel'); } catch (x) {} }, ms)); }, true);
  addEventListener('keydown', (e) => { if (e.key === 'Escape' && painting) setPaint(null); });
  // ---- mirrors (15 Dec, owner: "people get inside it and the 3dgs is bad there in mirror. marking with edit tool is fine"). Click
  // the glass's corners on its frame; poi_core.mirrorFit checks the corners lie on one wall: a click that went through the glass
  // lands in the fake room behind it and is taken back with a note. Saved with the places (key `mirrors`); final/mirror.py uses it.
  let mirroring = null;                                                                  // corners clicked so far, while marking
  const mirBtn = $('nm-amir'), mirBar = $('nm-amirbar'), mirSt = (t) => { $('nm-amirst').textContent = t; say(t); };
  const mirList = () => { const L = $('nm-amirl'); L.textContent = '';
    mirrors.forEach((m, i) => { const row = document.createElement('div'); row.className = 'r'; const f = mirrorFit(m.corners, m.inside);
      const b = document.createElement('button'); b.className = 'nm-pill'; b.textContent = `Mirror ${i + 1} · ${f ? (f.area * scale.k * scale.k).toFixed(1) : '?'} m²`;
      b.title = 'Outlined in blue in the 3D view'; b.disabled = true;
      const x = document.createElement('button'); x.className = 'nm-pill'; x.textContent = 'Remove';
      x.onclick = () => { mirrors = mirrors.filter((y) => y !== m); dirty = true; keep(); mark(); mirList(); };
      row.append(b, x); L.appendChild(row); });
    if (!mirrors.length) L.innerHTML = '<div class="st">No mirrors marked.</div>'; };
  const setMirror = (on) => { if (on && painting) setPaint(null); if (on && placing) setPlacing(false);
    mirroring = on ? [] : null; mirBar.style.display = on ? 'flex' : 'none'; mirBtn.classList.toggle('on', on); mirBtn.textContent = on ? 'Marking…' : 'Mark a mirror';
    document.body.classList.toggle('nm-painting', on);                                   // the photo strip and search stay away (clicks land on the view)
    if (on) { const vs = window.viewer && window.viewer.state; try { if (vs && vs.cameraMode === 'anim') { vs.animationPaused = true; vs.cameraMode = 'fly'; } } catch (x) {}
      mirSt('Stand in front of the mirror. Click the 4 corners of the glass, on its frame (not on the reflection), then click the first corner again.'); } };
  mirBtn.onclick = () => { setMirror(!mirroring); mirBtn.blur(); };
  $('nm-amirx').onclick = () => { setMirror(false); say('Mirror not marked.'); };
  $('nm-amirundo').onclick = () => { if (mirroring && mirroring.length) mirroring.pop(); };
  const mirDone = () => { const c = camC(), e = c && c.entity.getPosition(), inside = e ? [e.x, e.y, e.z] : null;
    if (mirroring.length < 4) { mirSt('Click all 4 corners first.'); return; }
    const f = mirrorFit(mirroring, inside);
    if (f && f.off > MIRROR_FLAT) { const k = f.worst; if (k >= 0) { mirroring.splice(k, 1); mirSt(`Corner ${k + 1} went through the glass into the reflection. Click it again, on the frame.`); }
      else { mirroring = []; mirSt('The corners are not on one wall. Click the 4 corners again, on the frame.'); } return; }
    const m = makeMirror(mirroring, inside); if (!m) { mirSt('Too small to be a mirror. Click the 4 corners again.'); mirroring = []; return; }
    mirrors.push(m); dirty = true; keep(); mark(); setMirror(false); mirList();
    say(`Mirror ${mirrors.length} marked (${(f.area * scale.k * scale.k).toFixed(1)} m²). Save to the live tour; the next rebuild makes it solid.`); };
  // Enter and Escape are taken here: otherwise the still-focused "Mark a mirror" button also gets Enter and switches marking off (15 Dec)
  addEventListener('keydown', (e) => { if (!mirroring) return; if (e.key === 'Escape' || e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); }
    if (e.key === 'Escape') setMirror(false); else if (e.key === 'Enter') mirDone(); else if (e.key === 'Backspace' && mirroring.length) { e.preventDefault(); mirroring.pop(); } });
  window.addEventListener('pointerdown', (e) => { if (!mirroring || !e.target || e.target.tagName !== 'CANVAS' || e.button !== 0 || !e.isPrimary) return;
    e.stopPropagation(); e.preventDefault(); const cv = e.target.getBoundingClientRect(), sx = e.clientX - cv.left, sy = e.clientY - cv.top;
    const a = mirroring.length >= 4 && project(mirroring[0][0], mirroring[0][1], mirroring[0][2]); if (a && Math.hypot(a[0] - sx, a[1] - sy) < 16) { mirDone(); return; }
    const p = pickAt(sx, sy); if (!p) { mirSt('No surface there: click on the mirror\'s frame.'); return; } mirroring.push(p);
    mirSt(mirroring.length < 4 ? `Corner ${mirroring.length}. Click the next corner.` : `Corner ${mirroring.length}. Click the first corner again (or press Enter) to finish.`);
    const ev = window.viewer && window.viewer.events; if (ev) [0, 60, 400].forEach((ms) => setTimeout(() => { try { ev.fire('navigateCancel'); } catch (x) {} }, ms)); }, true);
  setTimeout(mirList, 0);
  // send a clip of a marked spot (13 Dec): the video, the spot and status 'uploaded' go to the private HF dataset <you>/namma-fixes
  // in one commit; a file with the job id only (no links, no tokens) is committed to the repository, which starts
  // .github/workflows/fix.yml (v3/fix_inbox.py): only the spot is retrained and published as a NEW copy of this tour. Its
  // progress is read back from the job's status.json here.
  const FIX_GH = { repo: 'RazyAnas/NAMMA', branch: 'round3/finale', dir: 'colab/real_scenes/v3/fixes' }, FIXKEY = 'nammaFixJobs:' + folder;
  let fixJobs = {}; try { fixJobs = JSON.parse(store.get(FIXKEY) || '{}') || {}; } catch (e) {}
  const saveJobs = () => store.set(FIXKEY, JSON.stringify(fixJobs));
  let gh = store.get('nammaGh') || ''; const ghL = $('nm-aghl'), ghI = $('nm-agh');
  ghI.onchange = () => { const v = ghI.value.trim(); ghI.value = ''; if (!v) return; gh = v; store.set('nammaGh', v); ghL.style.display = 'none'; say('GitHub token kept in this browser only.'); };
  const STAGES = { uploaded: 'Sent. Waiting for a free GPU …', training: 'Fixing on the GPU (about 15–25 min) …', publishing: 'Building the fixed copy of the tour …' };
  const showFix = (id) => { const el = $('nm-afst-' + id), j = fixJobs[id]; if (!el) return; el.textContent = '';
    if (!j) return;
    if (j.stage === 'done' && j.link) { el.append('Fixed. '); const a = document.createElement('a'); a.href = j.link; a.target = '_blank'; a.rel = 'noopener'; a.textContent = 'Open the fixed tour ↗'; a.style.color = 'var(--nm-acc)'; el.append(a); return; }
    el.textContent = j.stage === 'failed' ? (j.started ? 'Not fixed: ' : 'Not sent: ') + (j.reason || 'the run stopped') : j.stage === 'uploading' ? `Uploading the clip … ${Math.round((j.p || 0) * 100)} %`
      : !j.started ? 'Clip uploaded, the fix has not started: ' + (j.err || 'press Start fix') : STAGES[j.stage] || 'Sent.'; };
  const newJob = (d = new Date()) => { const p = (n, w = 2) => String(n).padStart(w, '0');
    return `${d.getUTCFullYear()}${p(d.getUTCMonth() + 1)}${p(d.getUTCDate())}-${p(d.getUTCHours())}${p(d.getUTCMinutes())}${p(d.getUTCSeconds())}-${p(crypto.getRandomValues(new Uint16Array(1))[0].toString(16), 4)}`; };
  const pickClip = (f) => { if (f.pts && !f.pts.length) { say('Paint the bad area first.'); return; } if (!token) { say('Sign in with Hugging Face first (below), then send the clip.'); $('nm-ain').scrollIntoView({ block: 'center' }); return; }
    if (!gh) { ghL.style.display = ''; ghI.focus(); say('Paste a GitHub token once (fine-grained, this repository, Contents: read and write). It starts the fix.'); return; }
    const inp = document.createElement('input'); inp.type = 'file'; inp.accept = 'video/*,.mp4,.mov'; inp.onchange = () => { const v = inp.files && inp.files[0]; if (v) sendClip(f, v); }; inp.click(); };
  const sendClip = async (f, video) => {
    if (video.size > 600e6) { say('That clip is over 600 MB. Film 20–40 s of just the spot.'); return; }
    const job = newJob(), id = f.id; fixJobs[id] = { job, stage: 'uploading', p: 0, started: false }; saveJobs(); fixList();
    try { const h = await hub(), me = (await h.whoAmI({ accessToken: token })).name, repo = { type: 'dataset', name: me + '/namma-fixes' };
      let space = spaceI.value.trim(); const sub = location.hostname.split('.')[0], u = (me || '').toLowerCase();
      if (!space && sub.toLowerCase().startsWith(u + '-')) space = me + '/' + sub.slice(u.length + 1);
      if (!/^[\w.-]+\/[\w.-]+$/.test(space)) throw new Error('fill in the Space as owner/name below');
      const now = new Date().toISOString().replace(/\.\d+Z$/, 'Z'), n = fixes.indexOf(f) + 1;
      if (isPaint(f) && painting && painting.f === f) setPaint(null);
      const meta = { kind: 'fix', space, folder, spot: [...f.pos, f.r], paint: isPaint(f) ? { b: f.b, pts: f.pts } : undefined, n, title: `Spot ${n} of ${folder}`, created: now, sender: 'tour', clip: { name: video.name, size: video.size, type: video.type } };
      const js = (o) => new Blob([JSON.stringify(o, null, 1)], { type: 'application/json' });
      const files = [{ path: job + '/video.mp4', content: video }, { path: job + '/meta.json', content: js(meta) }, { path: job + '/status.json', content: js({ stage: 'uploaded', updated: now, history: [[now, 'uploaded']] }) }];
      const args = { repo, accessToken: token, files, commitTitle: `${job}: clip of spot ${n} (${folder})` };
      if (h.uploadFilesWithProgress) { for await (const ev of h.uploadFilesWithProgress(args)) if (ev.event === 'fileProgress' && ev.path === job + '/video.mp4') { fixJobs[id].p = ev.progress; showFix(id); } }
      else await h.uploadFiles(args);
      fixJobs[id] = { job, stage: 'uploaded', started: false }; saveJobs(); say('Clip uploaded. Starting the fix …'); await startFix(f); }
    catch (e) { const m = String((e && e.message) || e); fixJobs[id] = { job, stage: 'failed', reason: /not found|404/i.test(m) ? 'there is no namma-fixes dataset in this Hugging Face account to hold clips' : 'upload: ' + m.slice(0, 160) }; saveJobs(); fixList(); say('The clip was not sent.'); } };
  const startFix = async (f) => { const j = fixJobs[f.id]; if (!j) return; if (!gh) { ghL.style.display = ''; ghI.focus(); say('Paste a GitHub token first.'); return; }
    try { const me = (await (await hub()).whoAmI({ accessToken: token })).name;
      const r = await fetch(`https://api.github.com/repos/${FIX_GH.repo}/contents/${FIX_GH.dir}/${j.job}.json`, { method: 'PUT', credentials: 'omit',
        headers: { Authorization: 'Bearer ' + gh, Accept: 'application/vnd.github+json' },
        body: JSON.stringify({ message: `Fix job ${j.job} (sent from the tour)`, branch: FIX_GH.branch, content: btoa(JSON.stringify({ job: j.job, user: me }) + '\n') }) });
      if (!r.ok) { if (r.status === 401) { gh = ''; store.set('nammaGh', null); }
        throw new Error(r.status === 401 ? 'the GitHub token was not accepted' : r.status === 403 || r.status === 404 ? 'the GitHub token cannot write to ' + FIX_GH.repo : 'GitHub answered ' + r.status); }
      Object.assign(j, { started: true, stage: 'uploaded', err: null }); saveJobs(); fixList(); say(`Fix sent (job ${j.job}). This row shows its progress; the fixed tour opens from here when it is done.`); pollFixes(); }
    catch (e) { Object.assign(j, { started: false, err: String((e && e.message) || e).slice(0, 160) }); saveJobs(); fixList(); say('The fix did not start: ' + j.err + '.'); } };
  let polling = null; const pollFixes = () => { if (polling) return;
    const tick = async () => { const open = Object.entries(fixJobs).filter(([, j]) => j.started && !['done', 'failed'].includes(j.stage));
      if (!open.length || !token) { polling = null; return; }
      try { const h = await hub(), me = (await h.whoAmI({ accessToken: token })).name;
        for (const [id, j] of open) { const r = await fetch(`https://huggingface.co/datasets/${me}/namma-fixes/resolve/main/${j.job}/status.json?t=${Date.now()}`, { headers: { Authorization: 'Bearer ' + token }, cache: 'no-store' });
          if (!r.ok) continue; const st = await r.json();
          if (st.stage && st.stage !== j.stage) { Object.assign(j, { stage: st.stage, link: st.link || null, reason: st.reason || null }); saveJobs(); showFix(id);
            if (st.stage === 'done') say('A spot was fixed: open it from its row.'); } } } catch (e) {}
      polling = setTimeout(tick, 30000); };
    polling = setTimeout(tick, 1000); };
  setTimeout(() => { if (!gh) ghL.style.display = Object.keys(fixJobs).length ? '' : 'none'; pollFixes(); }, 0);
  setTimeout(fixList, 0);                                                                 // (the button paints: see setPaint)
  { const layer = document.createElement('div'); layer.style.cssText = 'position:fixed;inset:0;pointer-events:none;z-index:4'; document.querySelector('.nm-ui').appendChild(layer); const rings = new Map();
    const pc = document.createElement('canvas'); pc.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;opacity:.45'; layer.appendChild(pc); const g2 = pc.getContext('2d');
    const drawPaint = () => { const dpr = Math.min(2, devicePixelRatio || 1), W = Math.round(innerWidth * dpr), H = Math.round(innerHeight * dpr);
      if (pc.width !== W || pc.height !== H) { pc.width = W; pc.height = H; } g2.clearRect(0, 0, W, H); const cv = view(), o = cv ? cv.getBoundingClientRect() : { left: 0, top: 0 };
      g2.fillStyle = '#ff8a3d'; fixes.forEach((f) => { if (!isPaint(f)) return; g2.beginPath();
        f.pts.forEach((q) => { const a = project(q[0], q[1], q[2]), b = a && project(q[0], q[1] + f.b, q[2]); if (!a || !b || a[2] > 40) return;
          const rad = Math.max(2, Math.hypot(a[0] - b[0], a[1] - b[1])) * dpr, x = (o.left + a[0]) * dpr, y = (o.top + a[1]) * dpr; g2.moveTo(x + rad, y); g2.arc(x, y, rad, 0, 6.2832); });
        g2.fill(); });
      if (painting && outl.length) { const P = outl.map((q) => project(q[0], q[1], q[2])).filter(Boolean).map((q) => [(o.left + q[0]) * dpr, (o.top + q[1]) * dpr]);
        g2.save(); pc.style.opacity = '1'; g2.globalAlpha = 1; g2.strokeStyle = '#fff'; g2.lineWidth = 2.5 * dpr; g2.setLineDash([8 * dpr, 6 * dpr]); g2.beginPath();
        P.forEach((q, i) => (i ? g2.lineTo(q[0], q[1]) : g2.moveTo(q[0], q[1]))); if (outl.hover) g2.lineTo((o.left + outl.hover[0]) * dpr, (o.top + outl.hover[1]) * dpr); g2.stroke(); g2.setLineDash([]);
        P.forEach((q, i) => { g2.beginPath(); g2.arc(q[0], q[1], (i ? 5 : 9) * dpr, 0, 6.2832); g2.fillStyle = i ? '#fff' : '#ff8a3d'; g2.fill(); g2.strokeStyle = '#111'; g2.lineWidth = 1.5 * dpr; g2.stroke(); }); g2.restore(); }
      else pc.style.opacity = '.45';
      const poly = (pts, dash, close) => { const P = pts.map((q) => project(q[0], q[1], q[2])); if (P.some((q) => !q || q[2] > 40)) return null;
        const Q = P.map((q) => [(o.left + q[0]) * dpr, (o.top + q[1]) * dpr]); g2.save(); g2.globalAlpha = 1; g2.strokeStyle = '#5ad1ff'; g2.lineWidth = 2.5 * dpr; g2.setLineDash(dash ? [8 * dpr, 6 * dpr] : []);
        g2.beginPath(); Q.forEach((q, i) => (i ? g2.lineTo(q[0], q[1]) : g2.moveTo(q[0], q[1]))); if (close) g2.closePath(); g2.stroke(); g2.setLineDash([]); g2.restore(); return Q; };
      if (admin) mirrors.forEach((m) => { const c = m.corners, cx = [0, 1, 2].map((k) => c.reduce((a, q) => a + q[k], 0) / c.length), f = mirrorFit(c, m.inside);   // ordered around the centre
        const n = f ? f.n : [0, 0, 1], h0 = [-n[2], 0, n[0]], hl = Math.hypot(...h0), h = hl > 0.3 ? h0.map((x) => x / hl) : [1, 0, 0], vv = hl > 0.3 ? [0, 1, 0] : [0, 0, 1];   // along the wall, and up
        const ang = (q) => { const d = q.map((v, k) => v - cx[k]); return Math.atan2(d[0] * vv[0] + d[1] * vv[1] + d[2] * vv[2], d[0] * h[0] + d[1] * h[1] + d[2] * h[2]); };
        poly(c.slice().sort((p, q) => ang(p) - ang(q)), false, true); });
      if (mirroring && mirroring.length) { pc.style.opacity = '1'; const Q = poly(mirroring, true, false);
        if (Q) Q.forEach((q, i) => { g2.beginPath(); g2.arc(q[0], q[1], (i ? 5 : 9) * dpr, 0, 6.2832); g2.fillStyle = i ? '#fff' : '#5ad1ff'; g2.fill(); g2.strokeStyle = '#111'; g2.lineWidth = 1.5 * dpr; g2.stroke(); }); } };
    drawFixes = () => { drawPaint(); const ids = new Set(fixes.map((f) => f.id));
      for (const [id, el] of rings) if (!ids.has(id)) { el.remove(); rings.delete(id); }
      fixes.forEach((f, i) => { let el = rings.get(f.id); if (!el) { el = document.createElement('div'); el.className = 'nm-fixring'; el.style.cssText = 'position:absolute;left:0;top:0;border:2px dashed #ff8a3d;border-radius:50%;box-shadow:0 0 0 2px rgba(0,0,0,.35);color:#fff;font:600 12px/1 system-ui;display:flex;align-items:center;justify-content:center;text-shadow:0 1px 2px #000'; layer.appendChild(el); rings.set(f.id, el); }
        const a = project(f.pos[0], f.pos[1], f.pos[2]), b = a && project(f.pos[0], f.pos[1] + f.r, f.pos[2]);
        if (!a || !b || a[2] > 40) { el.style.display = 'none'; return; }
        const rad = Math.max(14, Math.min(innerWidth, Math.hypot(a[0] - b[0], a[1] - b[1]))); el.style.display = 'flex'; el.textContent = String(i + 1);
        el.style.width = el.style.height = Math.round(2 * rad) + 'px'; el.style.transform = `translate(${Math.round(a[0] - rad)}px,${Math.round(a[1] - rad)}px)`;
        el.style.border = isPaint(f) ? 'none' : '2px dashed #ff8a3d'; el.style.boxShadow = isPaint(f) ? 'none' : '0 0 0 2px rgba(0,0,0,.35)'; }); }; }
  const setPlacing = (on, mv) => { placing = on; moving = on ? mv || null : null; document.body.classList.toggle('nm-place', on); $('nm-atap').classList.toggle('on', on && !mv); $('nm-amove').classList.toggle('on', on && !!mv);
    if (on) say(mv ? 'Tap where it should be.' : 'Tap the spot in the 3D view.'); };
  const dropAt = (sx, sy) => { const r = rayAt(sx, sy); if (!r) { say('The 3D view is not ready yet.'); return; }
    if (fixing) { fixAt(sx, sy, r); return; }
    const h = hitOfRay(r);
    if (moving) { const p = byId(moving); if (p) { addPoi(Object.assign({}, p, { pos: h.pos }), true); changed(); say(`Moved (${h.how}).`); panel.edit(p.id); } }
    else { const p = addPoi({ name: h.name || 'New place', pos: h.pos, thumb: h.thumb }); say(`Placed on ${h.how === 'ahead' ? 'nothing (2 m ahead): move it if needed' : 'the ' + h.how}${p.approach ? '' : nav ? '. No walkable floor within 3 m: no route to it.' : ''}.`); panel.edit(p.id); nameI.focus(); nameI.select(); }
    setPlacing(false); mark();
    // the viewer takes the same tap as "walk to this point" (its NavInteraction, on the canvas after us): call that walk off,
    // or the camera leaves while the admin types the name. A phone reports its tap a little later, hence the repeats.
    const ev = window.viewer && window.viewer.events; if (ev) [0, 60, 400].forEach((ms) => setTimeout(() => { try { ev.fire('navigateCancel'); } catch (e) {} }, ms)); };
  let dn = null;
  window.addEventListener('pointerdown', (e) => { dn = placing && e.target.tagName === 'CANVAS' ? [e.clientX, e.clientY, Date.now()] : null; }, true);
  window.addEventListener('pointerup', (e) => { if (!dn || !placing) return; const ok = Math.hypot(e.clientX - dn[0], e.clientY - dn[1]) <= 8 && Date.now() - dn[2] < 600; dn = null; if (!ok) return;
    const r = e.target.getBoundingClientRect(); dropAt(e.clientX - r.left, e.clientY - r.top); }, true);
  const centre2 = () => { const c = view(); if (!c) return; const r = c.getBoundingClientRect(); dropAt(r.width / 2, r.height / 2); };
  $('nm-atap').onclick = () => { if (fixing) setFixing(false); setPlacing(!(placing && !moving)); }; $('nm-actr').onclick = centre2;
  addEventListener('keydown', (e) => { if (/INPUT|TEXTAREA|SELECT/.test((e.target || {}).tagName || '')) return; if (e.code === 'KeyP') centre2(); else if (e.key === 'Escape' && placing) { if (fixing) setFixing(false); else setPlacing(false); } });
  const save = () => { const p = byId(sel); if (!p) return; const n = { ...p, name: nameI.value.trim() || 'Place', category: catI.value, note: noteI.value.trim(), card: cardI.value.trim(), link: linkI.value.trim(), linkLabel: linkLI.value.trim() }; showLink(); addPoi(n, true); changed(); mark(); };
  nameI.oninput = save; catI.onchange = () => { showCard(catI.value); save(); }; noteI.oninput = save; cardI.oninput = save; linkI.oninput = save; linkLI.oninput = save;
  $('nm-amove').onclick = () => { if (sel) setPlacing(!(placing && moving), sel); };
  $('nm-atest').onclick = () => { const p = byId(sel); if (!p) return; if (p.category === 'help') openCard(p); else routeTo(sel); };
  $('nm-adel').onclick = () => { const p = byId(sel); if (p && confirm(`Delete "${p.name}"?`)) { removePoi(p.id); sel = null; form.style.display = 'none'; mark(); say('Deleted.'); } };
  $('nm-ax').onclick = () => { const u = new URL(location.href); u.searchParams.delete('admin'); location.href = u.toString(); };
  // collision: the view of what walk mode bumps into (off for visitors since 1 Nov; on for the admin, who edits against it) and the
  // editor for it (v3/collision_editor.html, published beside the tours as ../editor/)
  const colI = $('nm-acol'), setCol = (on) => { const vs = window.viewer && window.viewer.state; if (!vs || !vs.hasCollisionOverlay) return false; try { vs.collisionOverlayEnabled = on; } catch (e) { return false; } return true; };
  colI.onchange = () => { if (setCol(colI.checked)) return; const vs = window.viewer && window.viewer.state;
    if (window.nammaNoGfx && window.nammaNoGfx()) { colI.checked = false; say('This browser cannot show the 3D room, so there is no collision view here.'); }
    else if (!(vs && vs.loaded)) say('The room is still loading. The collision view turns ' + (colI.checked ? 'on' : 'off') + ' when it is in.');   // the loop below applies it
    else { colI.checked = false; say('This tour has no collision view (no collision.glb).'); } };
  { let wanted = true; colI.addEventListener('change', () => { wanted = colI.checked; });
    let tl = 0; const t0 = Date.now(), k = setInterval(() => { const vs = window.viewer && window.viewer.state; if (!(vs && vs.loaded)) { if (Date.now() - t0 > 240000) clearInterval(k); return; }
      tl = tl || Date.now();                                                                   // the collision view comes a moment after the room
      if (vs.hasCollisionOverlay) { clearInterval(k); colI.checked = setCol(wanted) && wanted; } else if (Date.now() - tl > 20000) { clearInterval(k); colI.checked = false; } }, 500); }
  // the editor lives beside the tours on the Space and is told which tour this is (its folder, its run and copy: overlay.json src)
  { const ed = $('nm-aedit'), row = ed.parentElement, note = row.nextElementSibling, fo0 = location.pathname.split('/').filter(Boolean).filter((x) => !/\.html?$/.test(x)).pop() || '';
    const off = () => { row.style.display = 'none'; note.textContent = 'The collision editor is not set up for this tour. Collision is edited where the tour is built (make_tour.py), then republished.'; };
    if (!/\.hf\.space$/.test(location.hostname)) {} else if (!fo0) off();
    else fetch(new URL('../editor/index.html', location.href), { method: 'HEAD', cache: 'no-store' }).then((r) => { if (!r.ok) off(); }, off); }
  $('nm-aedit').onclick = () => { if (!/\.hf\.space$/.test(location.hostname)) { say('The collision editor works on the published tour only: it signs in with Hugging Face and loads the mesh from your private dataset. Open this tour from its link and use this button there.'); return; }
    const u = new URL('../editor/index.html', location.href), fo = location.pathname.split('/').filter(Boolean).filter((x) => !/\.html?$/.test(x)).pop() || '';
    u.searchParams.set('folder', fo); u.searchParams.set('run', (o.src && o.src.run) || fo.replace(/-[0-9a-f]{20}$/, '')); if (o.src && o.src.dst) u.searchParams.set('dst', o.src.dst);
    window.open(u.toString(), '_blank', 'noopener'); };
  panel = { list() { const L = $('nm-alist'); L.textContent = ''; pois.forEach((p) => { const b = document.createElement('button'); b.className = p.id === sel ? 'on' : '';
        b.innerHTML = `<span>${esc(p.name)}</span><small>${esc(p.category)}${p.source === 'ai' ? ' · AI' : ''}${nav && !p.approach ? ' · no route' : ''}</small>`; b.onclick = () => panel.edit(p.id); L.appendChild(b); });
      if (!pois.length) L.innerHTML = '<div class="st">No places yet. Tap to place the first one.</div>'; mark(); },
    edit(id) { const p = byId(id); if (!p) return; sel = id; form.style.display = 'flex'; if (document.activeElement !== nameI) nameI.value = p.name; catI.value = p.category; if (document.activeElement !== noteI) noteI.value = p.note; if (document.activeElement !== cardI) cardI.value = p.card || ''; if (document.activeElement !== linkI) linkI.value = p.link || ''; if (document.activeElement !== linkLI) linkLI.value = p.linkLabel || ''; showLink(); showCard(p.category); panel.list(); } };
  // save. 1) straight to the live tour: one commit of pois.json to the Space through the Hub API (@huggingface/hub in the page,
  //    the way v3/collision_editor.html applies collision edits), signed in with Hugging Face or with a pasted write token;
  // 2) always possible: download pois.json (see the note it shows).
  const out = () => new Blob([JSON.stringify(poisFile(pois, Date.now(), removed, { scale, checks, fixes, mirrors }), null, 1)], { type: 'application/json' });
  $('nm-adl').onclick = () => { const a = document.createElement('a'); a.href = URL.createObjectURL(out()); a.download = 'pois.json'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    say(`Downloaded. To put it live without signing in here: upload it as ${file} in the tour Space (Files tab), or commit it as colab/real_scenes/v3/pois/<run>.json and republish the tour.`); };
  const hub = () => import(HUB);
  $('nm-ain').onclick = async () => { if (token) { token = null; store.set('nammaHf', null); mark(); say('Signed out.'); return; }
    try { say('Opening the Hugging Face sign-in ...'); const h = await hub(), url = await h.oauthLoginUrl({ scopes: hv.OAUTH_SCOPES || 'openid profile write-repos' });
      try { sessionStorage.setItem('nammaAdmin', '1'); } catch (e) {} location.href = url; }
    catch (e) { say('Sign-in is not available here (' + (e.message || e) + '). Paste a write token below, or download the file.'); } };
  $('nm-atok').onchange = (e) => { const v = e.target.value.trim(); e.target.value = ''; if (!v) return; token = v; store.set('nammaHf', JSON.stringify({ t: v })); mark(); say('Token kept in this browser only.'); };
  $('nm-apub').onclick = async () => { if (!pois.length && !fixes.length && !mirrors.length && !live) { say('Nothing to save yet.'); return; } if (!token) { say('Sign in first (or paste a write token), or use Download.'); return; }
    const b = $('nm-apub'); b.disabled = true;
    try { const h = await hub(); let name = spaceI.value.trim();
      if (!name) { const me = await h.whoAmI({ accessToken: token }), sub = location.hostname.split('.')[0], u = (me.name || '').toLowerCase();    // owner-space.static.hf.space
        if (u && sub.toLowerCase().startsWith(u + '-')) name = me.name + '/' + sub.slice(u.length + 1); }
      if (!/^[\w.-]+\/[\w.-]+$/.test(name)) throw new Error('fill in the Space as owner/name');
      spaceI.value = name; store.set('nammaSpace', name);
      const now = await getJson('./pois.json'); if (now && now.updated && base && now.updated !== base && !confirm('The live places changed since you opened this page. Replace them with yours?')) { say('Not saved.'); return; }
      say('Saving ...'); const body = poisFile(pois, Date.now(), removed, { scale, checks, fixes, mirrors });
      await h.uploadFiles({ repo: { type: 'space', name }, accessToken: token, files: [{ path: file, content: new Blob([JSON.stringify(body, null, 1)], { type: 'application/json' }) }],
        commitTitle: `Places: ${pois.length} in ${folder || 'tour'}` });
      dirty = false; base = body.updated; keep(); mark(); say(`Saved ${pois.length} places to ${name}/${file}. Visitors see them after the Space refreshes (about a minute).`); }
    catch (e) { say('Not saved: ' + (e.message || e) + '. Your edits are kept in this browser; Download still works.'); }
    finally { b.disabled = false; } };
  // back from the Hugging Face sign-in (code + state in the address): take the token, keep it in this browser only
  if (qs.has('code') && qs.has('state')) { try { const h = await hub(), a = await h.oauthHandleRedirectIfPresent();
      if (a && a.accessToken) { token = a.accessToken; store.set('nammaHf', JSON.stringify({ t: token, exp: a.accessTokenExpiresAt ? +new Date(a.accessTokenExpiresAt) : Date.now() + 8 * 3600e3 })); say('Signed in.'); } }
    catch (e) { say('Sign-in did not finish: ' + (e.message || e)); } }
  panel.list(); mark(); if (!st.textContent) say(dirty ? 'Unsaved edits from last time were restored.' : nav ? '' : 'This tour has no walkable grid (nav.json): places work, routes do not.');
}
Object.assign(api, { search: runSpatial, addObstacle, clearObstacles, obstacles: () => obstacles.slice(), glide: startGlide, gliding: () => !!gl, walkMap: (on) => { walkOn = on !== false; drawWalk(); } });
drawPins(); drawDots();

// ---- overview: the whole room seen from outside, as a coloured mesh (make_tour.overview -> overview.glb; 13 Dec) ----
// Seen from above, the splats of a walk capture are a haze of large faint blobs the filmed path never saw; Matterport's and
// Nukxon's overviews are meshes for that reason. The button shows only when the tour has overview.glb and the viewer exposes
// its orbit camera (make_tour.patch_js). The splats are switched off while it shows and back on after; nothing else changes.
{ const btn = $('nm-ovw'), back = $('nm-ovback'); let ov = null, on = false, before = null, loading = false;
  const oj = await getJson('./overview.json'), has = !!oj;                                     // written with overview.glb
  const ready = () => !!(window.viewer && window.viewer.app && window.nammaOrbit && window.viewer.state && window.viewer.state.loaded);
  const splatEnt = () => { const g = window.viewer.app.root.findComponents('gsplat')[0]; return g && g.entity; };
  const camEnt = () => window.viewer.app.root.findComponents('camera')[0].entity;
  const pose = (from, to, fov) => { const dx = to[0] - from[0], dy = to[1] - from[1], dz = to[2] - from[2], L = Math.hypot(dx, dy, dz) || 1;
    return { position: { x: from[0], y: from[1], z: from[2] }, angles: { x: Math.asin(dy / L) * 180 / Math.PI, y: Math.atan2(-dx, -dz) * 180 / Math.PI, z: 0 }, distance: L, fov }; };
  const load = () => new Promise((res, rej) => { const app = window.viewer.app;
    app.assets.loadFromUrl('./overview.glb', 'container', (err, asset) => { if (err) return rej(err);
      const e = asset.resource.instantiateRenderEntity();
      e.findComponents('render').forEach((r) => r.meshInstances.forEach((mi) => { const m = mi.material.clone();
        m.useLighting = false; m.diffuse.set(0, 0, 0); m.emissive.set(1, 1, 1); m.emissiveVertexColor = true; m.emissiveVertexColorChannel = 'rgb';
        m.cull = 1; m.update(); mi.material = m; }));                                          // one-sided: walls between you and the room vanish
      e.enabled = false; app.root.addChild(e); res(e); }); });
  const show = async (v) => { if (!ready() || loading || v === on) return; const app = window.viewer.app, st = window.viewer.state;
    if (v) { if (!ov) { loading = true; btn.classList.add('busy'); try { ov = await load(); } catch (e) { loading = false; btn.classList.remove('busy'); toast('The overview could not load.', false, 3000); return; } loading = false; btn.classList.remove('busy'); }
      const c = camEnt(), p = c.getPosition(), f = c.forward; before = { mode: st.cameraMode, pose: pose([p.x, p.y, p.z], [p.x + f.x, p.y + f.y, p.z + f.z], 65) };
      const cx = (box[0] + box[3]) / 2, cz = (box[2] + box[5]) / 2, w = Math.max(box[3] - box[0], box[5] - box[2]);
      const se = splatEnt(); if (se) se.enabled = false; ov.enabled = true; on = true; document.body.classList.add('nm-ov');
      const vd = (oj && oj.view) || [0, 1], d = 1.35 * w + 2;                                 // from the side the room was filmed towards, 50° down
      try { st.cameraMode = 'orbit'; window.nammaOrbit.goto(pose([cx + vd[0] * d * 0.64, 0.4 + d * 0.77, cz + vd[1] * d * 0.64], [cx, 0.4, cz], 50)); } catch (e) {}
    } else { ov.enabled = false; const se = splatEnt(); if (se) se.enabled = true; on = false; document.body.classList.remove('nm-ov');
      try { window.nammaOrbit.goto(before.pose); st.cameraMode = before.mode === 'orbit' ? 'orbit' : before.mode; } catch (e) {} }
    app.renderNextFrame = true; };
  if (btn && has) { const wait = setInterval(() => { if (!ready()) return; clearInterval(wait); btn.style.display = ''; }, 500);
    btn.onclick = (e) => { e.stopPropagation(); show(!on); }; back.onclick = () => show(false);
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && on) show(false); });
    api.overview = (v) => show(v !== false); }
}

// ---- cinematic focus (13 Dec, owner): what is at the centre of the screen stays sharp, nearer and farther things go soft ----
// The engine's own depth of field (CameraFrame.dof, PlayCanvas 2.23), on the viewer's post-effect frame, which
// make_tour.patch_js exposes as window.nammaCF; the splats write depth (scene.gsplat.sceneDepthWrite) so the blur knows how far
// each pixel is. The focus distance follows the solid surface under the screen centre (collision mesh ray), eased so it does
// not jump. Off by default: only the visitor's own Settings > Cinematic focus turns it on (14 Dec, owner: off by default; a
// link's ?focus=1 used to turn it on and save "on" in the browser, so new key). ?focus=0 still turns it off. The post-effect frame
// exists only when the picture quality is Balanced or High (hpr=1), so on Low the switch says so. Off while the overview shows.
{ const KEY = 'nammaFocus2', q = new URLSearchParams(location.search), coarse = matchMedia('(pointer: coarse)').matches;
  let on = false; try { on = q.get('focus') !== '0' && localStorage.getItem(KEY) === '1'; } catch (e) {}
  let cur = 2.5, tm = 0;
  const wb = await getJson('./walls.json'), box = wb && Array.isArray(wb.box) && wb.box.length === 6 ? wb.box : null;
  const boxHit = (r) => { if (!box) return null; let t = Infinity;                               // no collision attached (fly mode): the room box's wall ahead
    for (let i = 0; i < 3; i++) { const d = r.d[i]; if (Math.abs(d) < 1e-6) continue; const k = ((d > 0 ? box[i + 3] : box[i]) - r.o[i]) / d; if (k > 0.2 && k < t) t = k; }
    return Number.isFinite(t) ? t : null; };
  const app = () => window.viewer && window.viewer.app, cf = () => window.nammaCF;
  const apply = (want) => { const f = cf(), a = app(); if (!f || !a || !f.dof) return false;
    const gp = a.scene.gsplat || (a.scene.getGsplatParams && a.scene.getGsplatParams()); if (gp) gp.sceneDepthWrite = !!want;
    f.dof.enabled = !!want; f.dof.nearBlur = true; f.dof.highQuality = !coarse; f.dof.blurRadius = coarse ? 4 : 6;
    f.dof.focusDistance = cur; f.dof.focusRange = Math.max(0.35, cur * 0.35); f.update(); a.renderNextFrame = true; return true; };
  const track = () => { if (!on || document.body.classList.contains('nm-ov')) return;
    const c = camC(); if (!c) return; const e = c.entity.getPosition(), w = window.innerWidth, h = window.innerHeight;
    const p = surfaceAt(w / 2, h / 2), r = p ? null : rayAt(w / 2, h / 2);
    const d = p ? Math.hypot(p[0] - e.x, p[1] - e.y, p[2] - e.z) : r ? boxHit(r) : null; if (!(d > 0.2 && d < 40)) return;
    const nx = cur + (d - cur) * 0.3; if (Math.abs(nx - cur) < 0.01) return; cur = nx;
    const f = cf(); if (f && f.dof) { f.dof.focusDistance = cur; f.dof.focusRange = Math.max(0.35, cur * 0.35); f.update(); app().renderNextFrame = true; } };
  const set = (v, say) => { on = !!v; try { localStorage.setItem(KEY, on ? '1' : '0'); } catch (e) {}
    const ok = apply(on); clearInterval(tm); if (on && ok) tm = setInterval(track, 120);
    if (say) toast(on && !ok ? 'Cinematic focus needs Picture quality Balanced or High (Settings).' : on ? 'Cinematic focus on: the centre of the view stays sharp.' : 'Cinematic focus off.', false, 2500);
    const v2 = document.getElementById('nm-fcv'); if (v2) v2.textContent = on ? 'On' : 'Off';
    document.querySelectorAll('#nm-fcgrp button').forEach((b) => b.classList.toggle('nm-on', (b.dataset.v === '1') === on)); return ok; };
  const row = () => { const sp = document.querySelector('.sse-settingsPanel'); if (!sp) return setTimeout(row, 400); if (document.getElementById('nm-fcgrp')) return;
    const g = document.createElement('div'); g.className = 'sse-settingsGroup'; g.id = 'nm-fcgrp';
    g.innerHTML = '<div class="sse-settingsRow"><div style="cursor:default">Cinematic focus</div><div id="nm-fcv" style="cursor:default;font-size:12px"></div></div>'
      + '<div class="sse-settingsRow nm-qrow"><button data-v="0" title="Everything sharp">Off</button><button data-v="1" title="The centre of the view sharp, the rest soft">On</button></div>';
    g.querySelectorAll('button').forEach((b) => { b.onclick = (ev) => { ev.stopPropagation(); set(b.dataset.v === '1', true); }; });
    const qg = document.getElementById('nm-qgrp'); if (qg && qg.nextSibling) sp.insertBefore(g, qg.nextSibling); else sp.appendChild(g);
    document.getElementById('nm-fcv').textContent = on ? 'On' : 'Off'; g.querySelectorAll('button').forEach((b) => b.classList.toggle('nm-on', (b.dataset.v === '1') === on)); };
  row();
  const wait = setInterval(() => { if (!(window.viewer && window.viewer.state && window.viewer.state.loaded)) return; clearInterval(wait); if (on) set(true, false); }, 500);
  new MutationObserver(() => { if (!on) return; const ovOn = document.body.classList.contains('nm-ov'); apply(!ovOn); })
    .observe(document.body, { attributes: true, attributeFilter: ['class'] });
  api.focus = (v) => set(v !== false, false); }
