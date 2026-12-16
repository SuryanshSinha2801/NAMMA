// Third-person view (12 Dec; owner: "a photorealistic one for fun, from settings, we can enable", then "it should be like a
// game, views adjustable like GTA San Andreas, height adjustable, colours matching the surroundings"). A Microsoft Rocketbox
// character (MIT; avatar.glb beside the page, built by scripts/avatar/build_avatar.py with an 'idle' and a 'walk' clip) IS the
// walker: it stands where walk mode puts you, WASD / the joystick move it, and the camera sits behind it on the line you look
// along, so dragging the mouse (or a finger) orbits the view around the person and does not move them. The wheel zooms. The
// camera is pulled in when a wall is behind it. The person faces the way they walk, plays 'walk' at your speed and 'idle'
// when you stop. Its colours are tinted to the light of the room around it (the average of the rendered picture, the person
// left out). Settings > Third-person view: On / Off, the person's height, the camera distance. Off by default; nothing is
// fetched until it is switched on. While it is on, camState() (routes, floor plan, assistant) reports the person's position.
{
  const ls = (k, d) => { try { const v = parseFloat(localStorage.getItem(k)); return Number.isFinite(v) ? v : d; } catch (e) { return d; } };
  const AV = { on: localStorage.getItem('nammaAvatar') === '1', ent: null, loading: false, yaw: 0, state: '', eye: null,
    ht: ls('nammaAvH', 1.72), dist: ls('nammaAvD', 2.6), camD: 2.6, tint: [1, 1, 1], hooked: false };
  window.nammaAvatar = AV;
  const app = () => window.app;
  const walkMode = () => { const v = window.viewer; return !!(v && v.state && v.state.cameraMode === 'walk'); };
  const col = () => { const w = window.nammaWalk, c = w && (w.collision || w._collision); return c && typeof c.queryRay === 'function' ? c : null; };
  const ray = (x, y, z, dx, dy, dz, max) => { const c = col(); if (!c) return null; try { const h = c.queryRay(x, y, z, dx, dy, dz, max); return h && Number.isFinite(h.x) ? h : null; } catch (e) { return null; } };

  function load() {
    const a = app(); if (!a || AV.loading || AV.ent) return; AV.loading = true;
    a.assets.loadFromUrl('./avatar.glb', 'container', (err, asset) => {
      AV.loading = false; if (err || !asset) { console.warn('third-person: no avatar.glb', err); AV.on = false; sync(); return; }
      const r = asset.resource, e = r.instantiateRenderEntity({ castShadows: false, receiveShadows: false });
      const holder = new e.constructor('nm-avatar'); holder.addChild(e); a.root.addChild(holder);
      // the viewer's engine build has no anim component (only camera, light, render, gsplat, script), so the clips are played
      // here: each glTF track's curves are sampled by hand and written to the bones (linear; rotations normalised)
      AV.clips = {}; const byName = {};
      (r.animations || []).forEach((an) => { const tr = an.resource; if (!tr || !tr.curves) return;
        const nl = (tr.name || an.name || '').toLowerCase(), nm = ['run', 'crouch', 'walk', 'idle'].find((k) => nl.includes(k)) || 'idle';
        const ch = []; tr.curves.forEach((cv) => cv.paths.forEach((pt) => { const leaf = pt.entityPath[pt.entityPath.length - 1];
          const ent = byName[leaf] || (byName[leaf] = e.findByName(leaf)); const prop = pt.propertyPath[0];
          if (ent && (prop === 'localRotation' || prop === 'localPosition')) ch.push({ ent, rot: prop === 'localRotation', t: tr.inputs[cv.input].data, v: tr.outputs[cv.output].data }); }));
        AV.clips[nm] = { dur: tr.duration || 1, ch }; });
      // height from its bones in world space (a skinned mesh's own box is in its bind space, 95x off on 12 Dec): the Bip01
      // skeleton spans toe to the top of the head (HeadNub). Tour units are metres.
      e.setLocalScale(1, 1, 1); e.setLocalPosition(0, 0, 0); holder.setPosition(0, 0, 0); let lo = Infinity, hi = -Infinity;
      e.find((n) => /^Bip01/.test(n.name || '')).forEach((n) => { const y = n.getPosition().y; lo = Math.min(lo, y); hi = Math.max(hi, y); });
      AV.base = Number.isFinite(hi - lo) && hi - lo > 0.05 ? [lo, hi - lo] : [0, 1];
      // the viewer lights nothing (the splats carry their own light), so meshes came out black (12 Dec): each material shows its
      // own colour texture as emitted light, tinted to the room (tint(), below)
      AV.mats = [];
      e.findComponents('render').forEach((rc) => rc.meshInstances.forEach((mi) => { const m = mi.material; if (!m || !('emissiveMap' in m)) return;
        m.emissiveMap = m.diffuseMap || null; if (m.emissive && m.emissive.set) m.emissive.set(1, 1, 1); m.emissiveIntensity = 1;
        m.useLighting = false; m.useSkybox = false; m.normalMap = null; if (m.diffuse && m.diffuse.set) m.diffuse.set(0, 0, 0); m.update(); AV.mats.push(m); }));
      AV.ent = holder; AV.inner = e; AV.state = 'idle'; setHeight(AV.ht); applyTint();
      if (!AV.hooked) { AV.hooked = true; a.on('update', tick); a.on('frameend', sampleRoom); }   // after the viewer's own update: it has just placed the camera
      console.info('third-person ready', { clips: Object.keys(AV.clips).join(','), channels: (AV.clips.walk || { ch: [] }).ch.length }); });
  }
  function setHeight(h) { AV.ht = Math.max(0.6, Math.min(2.1, h)); try { localStorage.setItem('nammaAvH', AV.ht.toFixed(2)); } catch (x) {}
    if (!AV.inner) return; const s = AV.ht / AV.base[1]; AV.inner.setLocalScale(s, s, s); AV.inner.setLocalPosition(0, -AV.base[0] * s, 0); }

  // pose of clip c at time t into out[i] (4 numbers per channel)
  // 15 Dec (owner: the walk "gets stuck after a walk, not continuous"): the clips' keys run from 1/30 s to dur and the last
  // pose is the first one again, so looping over the whole dur held that pose an extra 33 ms every cycle; loop over the keys only
  function sample(c, t, out) { if (c.len == null) { c.t0 = Math.min(...c.ch.map((h) => h.t[0])); c.len = Math.max(1e-3, c.dur - c.t0); }
    const q = c.t0 + t % c.len;
    c.ch.forEach((h, i) => { const T = h.t, n = T.length, k = h.rot ? 4 : 3; let j = 0;
      if (q <= T[0]) j = 0; else if (q >= T[n - 1]) j = n - 2; else { let lo = 0, hi = n - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (T[m] <= q) lo = m; else hi = m; } j = lo; }
      const j1 = Math.min(j + 1, n - 1), u = T[j1] > T[j] ? Math.max(0, Math.min(1, (q - T[j]) / (T[j1] - T[j]))) : 0, o = out[i] || (out[i] = [0, 0, 0, 1]);
      for (let d = 0; d < k; d++) o[d] = h.v[j * k + d] * (1 - u) + h.v[j1 * k + d] * u; }); }
  // blend of the clips by weight (idle, walk, run, crouch), each with its own clock; weights ease toward the targets in 0.15 s
  const P = {}; AV.w = { idle: 1 }; AV.tc = {};
  function animate(dt, target, rate) { const cl = AV.clips; if (!cl) return;
    Object.keys(cl).forEach((k) => { const w0 = AV.w[k] || 0, w1 = target[k] || 0; AV.w[k] = w0 + (w1 - w0) * Math.min(1, dt / 0.15);
      AV.tc[k] = (AV.tc[k] || 0) + dt * ((rate && rate[k]) || 1); });
    const ks = Object.keys(cl).filter((k) => AV.w[k] > 0.01), tot = ks.reduce((a, k) => a + AV.w[k], 0) || 1; if (!ks.length) return;
    ks.forEach((k) => sample(cl[k], AV.tc[k], P[k] || (P[k] = [])));
    const ch0 = cl[ks[0]].ch;
    ch0.forEach((h, i) => { const r = [0, 0, 0, 0], ref = P[ks[0]][i];
      ks.forEach((k) => { const v = P[k][i], w = AV.w[k] / tot; if (!v) return;
        const sg = h.rot && (ref[0] * v[0] + ref[1] * v[1] + ref[2] * v[2] + ref[3] * v[3]) < 0 ? -1 : 1;
        for (let d = 0; d < (h.rot ? 4 : 3); d++) r[d] += sg * v[d] * w; });
      if (h.rot) { const l = Math.hypot(r[0], r[1], r[2], r[3]) || 1; h.ent.setLocalRotation(r[0] / l, r[1] / l, r[2] / l, r[3] / l); }
      else h.ent.setLocalPosition(r[0], r[1], r[2]); }); }
  function setAnim() {}

  // crouch (C, or the crouch button on touch screens): the walker's own capsule and eye get lower, so you fit under things;
  // standing up waits until there is head room (a ray up from the floor)
  AV.crouch = false; let stand = null;
  function setCrouch(on) { const w = window.nammaWalk; if (!w) return;
    if (on && !AV.crouch) { stand = { eye: w.eyeHeight, cap: w.capsuleHeight }; w.eyeHeight = Math.max(0.6, stand.eye * 0.6); w.capsuleHeight = Math.max(0.9, stand.cap * 0.62); AV.crouch = true; }
    else if (!on && AV.crouch && stand) { const p = w._position, fl = p && p.y - w.eyeHeight - w.hoverHeight, up = p && ray(p.x, fl + 0.3, p.z, 0, 1, 0, 2);
      if (up && up.y - fl < stand.cap + 0.05) { if (typeof toast === 'function') toast('No room to stand up here.', false, 1800); return; }
      w.eyeHeight = stand.eye; w.capsuleHeight = stand.cap; AV.crouch = false; }
    const b = document.getElementById('nm-crouch'); if (b) b.classList.toggle('nm-on', AV.crouch); }
  window.addEventListener('keydown', (e) => { if (e.code !== 'KeyC' || e.repeat || !(AV.on && AV.ent && walkMode())) return;
    const t = e.target; if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return; setCrouch(!AV.crouch); });

  // every frame, inside the engine's update, right after the viewer has put the camera at the walker's eye
  let last = null, moveT = 0;
  function tick(dt) {
    const a = app(), cam = a && a.root.findComponents('camera')[0]; if (!AV.ent || !cam) return;
    const show = AV.on && walkMode(); AV.ent.enabled = show;
    if (!show) { AV.eye = null; last = null; AV.fyS = null; if (AV.crouch) setCrouch(false); crouchBtn(false); return; }
    crouchBtn(true);
    const ce = cam.entity, p = ce.getPosition(), f = ce.forward, ex = p.x, ey = p.y, ez = p.z;
    const fl = Math.hypot(f.x, f.z) || 1; AV.eye = { x: ex, y: ey, z: ez, fx: f.x / fl, fz: f.z / fl };
    const w = window.nammaWalk, air = !!(w && w._grounded === false), hit = air ? null : ray(ex, ey, ez, 0, -1, 0, 3.5);
    // feet: the floor under you; in the air, the same distance below the eye as on the last floor (so a jump lifts the person)
    if (hit && ey - hit.y < 3) AV.off = ey - hit.y; const fy0 = ey - (AV.off || ((w && w.eyeHeight) || 1.3) + ((w && w.hoverHeight) || 0.2));
    // 15 Dec (owner: the avatar vibrates walking on the floor): feet and the camera behind follow the floor over ~0.1 s, not
    // every frame's bump; in the air, or a real level change (> 35 cm: onto a sofa, a step down), they follow at once
    const fy = (air || AV.fyS == null || Math.abs(fy0 - AV.fyS) > 0.35) ? (AV.fyS = fy0) : (AV.fyS += (fy0 - AV.fyS) * Math.min(1, dt * 10));
    // facing: the way it walks (GTA: the person turns to the direction of travel, the camera stays where you put it)
    let sp = 0; if (last && dt > 0) { const vx = ex - last[0], vz = ez - last[1]; sp = Math.hypot(vx, vz) / dt;
      if (sp > 0.2) { const want = Math.atan2(vx, vz) * 180 / Math.PI, d = ((want - AV.yaw + 540) % 360) - 180; AV.yaw += d * Math.min(1, dt * 10); } }
    last = [ex, ez];
    AV.ent.setPosition(ex, fy, ez); AV.ent.setEulerAngles(0, AV.yaw, 0);
    if (sp > 0.25) moveT = 0.15; else moveT -= dt;
    if (AV.wasAir && !air) AV.land = 0.3; AV.wasAir = air; AV.land = Math.max(0, (AV.land || 0) - dt);
    const moving = moveT > 0, run = moving && sp > 3.4, tw = {}, rate = { walk: Math.max(0.6, Math.min(1.8, sp / 1.4)), run: Math.max(0.7, Math.min(1.5, sp / 4.2)) };
    if (air) { tw.crouch = 0.45; tw.idle = 0.55; rate.crouch = 0; }                             // airborne: knees tucked
    else if (AV.crouch) { if (moving) { tw.walk = 0.35; tw.crouch = 0.65; rate.walk *= 0.7; } else tw.crouch = 1; }
    else if (run) tw.run = 1; else if (moving) tw.walk = 1; else tw.idle = 1;
    if (AV.land > 0 && !air) { tw.crouch = (tw.crouch || 0) + 0.5 * AV.land / 0.3; }          // landing: a short dip
    AV.state = air ? 'air' : AV.crouch ? 'crouch' : run ? 'run' : moving ? 'walk' : 'idle';
    animate(dt, tw, rate);
    // camera: behind the person on the line you look along, from a point a little above the head; pulled in by walls
    const px = ex, py = fy + AV.ht * (AV.crouch ? 0.72 : 1) + 0.12, pz = ez, want = AV.dist;
    const back = ray(px, py, pz, -f.x, -f.y, -f.z, want + 0.4), room = back ? Math.max(0.3, Math.hypot(back.x - px, back.y - py, back.z - pz) - 0.3) : want;
    const tgt = Math.min(want, room); AV.camD = tgt < AV.camD ? tgt : AV.camD + (tgt - AV.camD) * Math.min(1, dt * 4);
    const cy = Math.max(fy + 0.25, py - f.y * AV.camD);
    ce.setPosition(px - f.x * AV.camD, cy, pz - f.z * AV.camD);
    if (AV.fit) { AV.fit = false; AV.yaw = Math.atan2(f.x, f.z) * 180 / Math.PI; makeRoom(px, py, pz, f, room, fy); }   // faces where you look
    AV.inner.enabled = AV.camD > 0.6;                                       // too close (a wall right behind): first person for a moment
    a.renderNextFrame = true;
  }

  // switched on with a wall right behind you (the first spot often is): step forward, so the camera fits behind the person
  function makeRoom(px, py, pz, f, room, fy) {
    const need = Math.min(AV.dist, 1.8) - room; if (need < 0.2) return; const w = window.nammaWalk; if (!w || !w._position) return;
    const fl = Math.hypot(f.x, f.z) || 1, dx = f.x / fl, dz = f.z / fl, ahead = ray(px, fy + 1.0, pz, dx, 0, dz, 4), free = ahead ? Math.hypot(ahead.x - px, ahead.z - pz) - 0.6 : 3.4;
    const step = Math.min(need, free); if (step < 0.2) return;
    [w._position, w._prevPosition].forEach((v) => { if (v && 'x' in v) { v.x += dx * step; v.z += dz * step; } });
    AV.camD = 0.3; }

  // the room's light: the rendered picture (24 x 24) without the person's box, averaged.
  // 16 Dec (owner: "its lagging on phone even in fast"): this ran every 12th frame and read the 3D picture back from the graphics
  // card on the page's own thread, which waits for the card to finish the frame: 13-17 ms each time on a laptop (measured on the
  // hall tour, phone size), a hitch five times a second, longer on a phone. Now: at most every 1.5 s (3 s on a touch screen), only
  // after the view moved, and the picture is handed to a background worker, which does the reading (the old way where a browser
  // has no such worker, at the new slower pace).
  const GAP = navigator.maxTouchPoints > 0 ? 3000 : 1500, cv2 = document.createElement('canvas'); cv2.width = cv2.height = 24;
  let tS = 0, lastS = null, busy = false, cx2 = null, noTint = false, wk = null, wkBad = false;
  function tintFrom(d, bx) { let r = 0, g = 0, b = 0, n = 0;
    for (let y = 0; y < 24; y++) for (let x = 0; x < 24; x++) { if (x >= bx[0] && x <= bx[1] && y >= bx[2] && y <= bx[3]) continue; const i = (y * 24 + x) * 4; r += d[i]; g += d[i + 1]; b += d[i + 2]; n++; }
    if (n < 20) return; r /= n * 255; g /= n * 255; b /= n * 255;
    const L = 0.2126 * r + 0.7152 * g + 0.0722 * b || 1e-3, lvl = Math.max(0.55, Math.min(1.15, L / 0.55)), mix = (c) => Math.max(0.82, Math.min(1.2, 1 + (c / L - 1) * 0.45));
    const t = [lvl * mix(r), lvl * mix(g), lvl * mix(b)]; AV.tint = AV.tint.map((v, i) => v + (t[i] - v) * 0.6); applyTint(); const a = app(); if (a) a.renderNextFrame = true; }
  function worker() { if (wk || wkBad) return wk;
    try { if (!window.OffscreenCanvas || !window.createImageBitmap || !window.Worker) throw new Error('no worker canvas');
      const src = 'var c=new OffscreenCanvas(24,24),x=c.getContext("2d",{willReadFrequently:true});onmessage=function(e){try{x.drawImage(e.data.bm,0,0,24,24);e.data.bm.close();'
        + 'postMessage({d:x.getImageData(0,0,24,24).data,bx:e.data.bx});}catch(err){postMessage({err:String(err&&err.message||err)});}};';
      wk = new Worker(URL.createObjectURL(new Blob([src], { type: 'text/javascript' })));
      wk.onmessage = (e) => { busy = false; if (e.data.err) { wkBad = true; try { wk.terminate(); } catch (x) {} wk = null; return; } tintFrom(e.data.d, e.data.bx); };
      wk.onerror = () => { busy = false; wkBad = true; wk = null; };
    } catch (e) { wkBad = true; wk = null; } return wk; }
  function sampleRoom() {
    if (noTint || busy || !AV.on || !AV.ent || !AV.ent.enabled) return; const now = performance.now(); if (now - tS < GAP) return;
    const a = app(), gc = a && a.graphicsDevice && a.graphicsDevice.canvas, cam = a && a.root.findComponents('camera')[0]; if (!gc || !cam) return;
    const q = cam.entity.getPosition(), f = cam.entity.forward, k = [q.x, q.y, q.z, f.x, f.y, f.z];
    if (lastS && Math.hypot(k[0] - lastS[0], k[1] - lastS[1], k[2] - lastS[2]) < 0.4 && k[3] * lastS[3] + k[4] * lastS[4] + k[5] * lastS[5] > 0.94) return;   // the view is as it was: so is its light
    tS = now; lastS = k;
    try {
      const pp = AV.ent.getPosition(), V = pp.constructor, s1 = new V(), s2 = new V();
      cam.worldToScreen(new V(pp.x, pp.y, pp.z), s1); cam.worldToScreen(new V(pp.x, pp.y + AV.ht, pp.z), s2);
      const kk = 24 / (gc.clientWidth || gc.width), hy = Math.abs(s1.y - s2.y) * kk,
        bx = [Math.min(s1.x, s2.x) * kk - hy * 0.3, Math.max(s1.x, s2.x) * kk + hy * 0.3, Math.min(s1.y, s2.y) * kk, Math.max(s1.y, s2.y) * kk];
      const w = worker();
      if (w) { busy = true; createImageBitmap(gc).then((bm) => { try { w.postMessage({ bm, bx }, [bm]); } catch (e) { busy = false; wkBad = true; } }, () => { busy = false; wkBad = true; }); return; }
      cx2 = cx2 || cv2.getContext('2d', { willReadFrequently: true }); cx2.drawImage(gc, 0, 0, 24, 24); tintFrom(cx2.getImageData(0, 0, 24, 24).data, bx);
    } catch (e) { noTint = true; console.warn('third-person: room colour not readable here', e && e.message); }
  }
  function applyTint() { (AV.mats || []).forEach((m) => { if (m.emissive && m.emissive.set) { m.emissive.set(AV.tint[0], AV.tint[1], AV.tint[2]); m.update(); } }); }

  // touch screens: a crouch button above the jump button while the view is third person
  const touch = matchMedia('(pointer: coarse)').matches;
  function crouchBtn(show) { if (!touch) return; let b = document.getElementById('nm-crouch');
    if (!b && show) { b = document.createElement('button'); b.id = 'nm-crouch'; b.type = 'button'; b.title = 'Crouch'; b.setAttribute('aria-label', 'Crouch');
      b.innerHTML = '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="5" r="2"/><path d="M12 8v5l-4 3v4M12 13l4 2 1 5"/></svg>';
      b.style.cssText = 'position:fixed;right:16px;bottom:262px;width:56px;height:56px;border-radius:50%;border:0;background:rgba(40,40,40,.72);color:#fff;z-index:30;display:flex;align-items:center;justify-content:center;backdrop-filter:blur(6px)';
      b.addEventListener('pointerdown', (e) => { e.stopPropagation(); e.preventDefault(); setCrouch(!AV.crouch); }); document.body.appendChild(b); }
    if (b) { b.style.display = show ? 'flex' : 'none'; b.style.background = AV.crouch ? '#e8a96b' : 'rgba(40,40,40,.72)'; } }

  // wheel: camera distance, while the view is third person
  window.addEventListener('wheel', (e) => { if (!(AV.on && AV.ent && walkMode()) || e.target.tagName !== 'CANVAS') return;
    AV.dist = Math.max(1.2, Math.min(6, AV.dist * Math.exp(e.deltaY * 0.0012))); try { localStorage.setItem('nammaAvD', AV.dist.toFixed(2)); } catch (x) {}
    syncVals(); e.preventDefault(); e.stopImmediatePropagation(); }, { capture: true, passive: false });

  // the ticker only loads the file once it is switched on (the engine hook starts with the file)
  (function wait() { if (AV.on && !AV.ent) load(); setTimeout(wait, 400); })();

  function syncVals() { const h = document.getElementById('nm-avh'), d = document.getElementById('nm-avd');
    if (h) { h.value = AV.ht; h.previousElementSibling.lastChild.textContent = AV.ht.toFixed(2) + ' m'; }
    if (d) { d.value = AV.dist; d.previousElementSibling.lastChild.textContent = AV.dist.toFixed(1) + ' m'; } }
  function sync() { const b = document.getElementById('nm-avv'); if (b) b.textContent = AV.on ? 'On' : 'Off';
    document.querySelectorAll('#nm-avgrp button').forEach((x) => x.classList.toggle('nm-on', (x.dataset.v === '1') === AV.on));
    document.querySelectorAll('#nm-avgrp .nm-avs').forEach((x) => { x.style.display = AV.on ? '' : 'none'; });
    try { localStorage.setItem('nammaAvatar', AV.on ? '1' : '0'); } catch (e) {} syncVals(); }
  AV.set = (on) => { AV.on = !!on; AV.fit = !!on; sync(); const v = window.viewer;
    if (on && v && v.state && v.state.cameraMode !== 'walk') { try { v.state.cameraMode = 'walk'; } catch (e) {} }
    const a = app(); if (a) a.renderNextFrame = true; };
  AV.setHeight = (h) => { setHeight(h); syncVals(); }; AV.setCrouch = setCrouch;
  const row = () => { const sp = document.querySelector('.sse-settingsPanel'); if (!sp) return setTimeout(row, 500); if (document.getElementById('nm-avgrp')) return;
    const g = document.createElement('div'); g.className = 'sse-settingsGroup'; g.id = 'nm-avgrp';
    const slider = (id, lab, mn, mx, st) => '<div class="sse-settingsRow nm-avs" style="flex-direction:column;align-items:stretch;gap:4px">'
      + '<div style="display:flex;justify-content:space-between;cursor:default"><span>' + lab + '</span><span style="font-size:12px;opacity:.8"></span></div>'
      + '<input id="' + id + '" type="range" min="' + mn + '" max="' + mx + '" step="' + st + '" style="width:100%;accent-color:#e8a96b"></div>';
    g.innerHTML = '<div class="sse-settingsRow"><div style="cursor:default">Third-person view</div><div id="nm-avv" style="cursor:default;font-size:12px"></div></div>'
      + '<div class="sse-settingsRow nm-qrow"><button data-v="0" title="Your own eyes">Off</button><button data-v="1" title="See yourself as a person in the room; drag to look around them, wheel to zoom">On</button></div>'
      + slider('nm-avh', 'Person height', 0.6, 2.0, 0.01) + slider('nm-avd', 'Camera distance', 1.2, 6, 0.1);
    const q = document.getElementById('nm-qgrp'); q && q.nextSibling ? sp.insertBefore(g, q.nextSibling) : sp.appendChild(g);
    g.querySelectorAll('button').forEach((x) => { x.onclick = (ev) => { ev.stopPropagation(); AV.set(x.dataset.v === '1'); }; });
    const h = g.querySelector('#nm-avh'), d = g.querySelector('#nm-avd');
    h.oninput = () => AV.setHeight(parseFloat(h.value));
    d.oninput = () => { AV.dist = parseFloat(d.value); try { localStorage.setItem('nammaAvD', AV.dist.toFixed(2)); } catch (x) {} syncVals(); };
    [h, d].forEach((x) => ['pointerdown', 'keydown', 'wheel'].forEach((t) => x.addEventListener(t, (ev) => ev.stopPropagation())));
    sync(); };
  row();
}
