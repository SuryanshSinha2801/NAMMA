// NAMMA assistant in the tour page: type or talk, in any language. Gemini answers about anything the visitor can see (each
// question carries a picture of the current view, the first one also the filmed spots' photos) and acts through the tour's own
// tools: walk to a place (the route line), jump to a filmed spot, open a help card, and put a pin on a thing it sees (a ray from
// that point of the view onto the walk collision, as the admin's "tap to place").
// Voice is free and keyless, in the visitor's browser: its speech recognition (Google's, in Chrome and Android) listens in the
// chosen language, and its own voices read the answer. Where a browser has no speech recognition (Firefox), the recording goes to
// Gemini itself, which understands speech and the language. The Gemini key stays on the relay (agent_worker/, a Cloudflare
// Worker with a hard daily cap); the page only knows its address, from agent.json beside the tour. No agent.json: nothing here
// runs, the tour is unchanged.
// make_tour.py puts this file in OVERLAY's script after poi_overlay.js, in the same block, so it uses that code's o, go, q, hits,
// pick, more, toast, openCard, routeTo, addPoi, pois, rayAt, view, slug, esc, getJson, searchOn directly.
const AG = await getJson('./agent.json');
if (AG && AG.url) {
  const RELAY = String(AG.url).replace(/\/+$/, '');
  // [answer language, label, speech tag]
  const LANGS = [['auto', 'Same as I speak', ''], ['English', 'English', 'en-IN'], ['Hindi', 'हिन्दी', 'hi-IN'], ['Kannada', 'ಕನ್ನಡ', 'kn-IN'],
    ['Tamil', 'தமிழ்', 'ta-IN'], ['Telugu', 'తెలుగు', 'te-IN'], ['Malayalam', 'മലയാളം', 'ml-IN'], ['Marathi', 'मराठी', 'mr-IN'], ['Bengali', 'বাংলা', 'bn-IN'],
    ['Gujarati', 'ગુજરાતી', 'gu-IN'], ['Punjabi', 'ਪੰਜਾਬੀ', 'pa-IN']];
  const TAG = Object.fromEntries(LANGS.filter((l) => l[2]).map((l) => [l[0], l[2]]));
  // "Same as I speak" while talking: the browser's own language when it is one of these, else Indian English
  const guessTag = () => { const n = (navigator.languages || [navigator.language || '']).map((x) => String(x).toLowerCase());
    for (const x of n) for (const l of LANGS) if (l[2] && x.split('-')[0] === l[2].split('-')[0]) return l[2]; return 'en-IN'; };
  const nameOf = (tag) => (LANGS.find((l) => l[2] === tag) || [])[0] || 'auto';
  const st = document.createElement('style');
  st.textContent = `:root{--nm-afont:system-ui,-apple-system,"Segoe UI",Roboto,"Noto Sans","Noto Sans Devanagari","Noto Sans Kannada","Noto Sans Tamil","Noto Sans Telugu","Noto Sans Malayalam","Noto Sans Bengali","Noto Sans Gujarati","Noto Sans Gurmukhi",Arial,sans-serif}
  #nm-agent .ic svg,#nm-agent .mic svg{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round;vertical-align:middle}
  /* admin mode: its panel is at the top right; the assistant moves left of it (on a phone, where the panel is most of the width, it waits) */
  body:has(#nm-admin) #nm-askbtn,body:has(#nm-admin) #nm-agent{right:calc(min(88vw,300px) + 28px)}
  @media (max-width:700px){body:has(#nm-admin) #nm-askbtn,body:has(#nm-admin) #nm-agent{display:none!important}}
  #nm-askbtn{position:fixed;right:16px;top:72px;z-index:20;display:flex;align-items:center;gap:7px;height:42px;padding:0 15px;border-radius:14px;font:600 14px var(--nm-afont);color:var(--nm-text);cursor:pointer}
  #nm-askbtn:hover{color:var(--nm-light)} #nm-askbtn i{width:9px;height:9px;border-radius:50%;background:var(--nm-acc)}
  #nm-agent{position:fixed;right:16px;top:124px;z-index:21;display:none;flex-direction:column;width:min(360px,calc(100vw - 32px));max-height:min(62vh,560px);border-radius:16px;overflow:hidden}
  #nm-agent .hd{display:flex;align-items:center;gap:8px;padding:10px 10px 10px 14px;border-bottom:1px solid var(--nm-line)}
  #nm-agent .hd b{flex:1;font:700 14px var(--nm-afont);color:var(--nm-light)}
  #nm-agent select{max-width:120px;height:30px;border-radius:8px;border:1px solid var(--nm-line);background:rgba(0,0,0,.3);color:var(--nm-text);font:12px var(--nm-afont)}
  #nm-agent .ic{width:32px;height:32px;border:0;border-radius:8px;background:transparent;color:var(--nm-dark);cursor:pointer;font:16px var(--nm-afont)}
  #nm-agent .ic:hover,#nm-agent .ic.on{color:var(--nm-light);background:rgba(255,255,255,.1)}
  #nm-agent .log{flex:1;overflow:auto;padding:12px;display:flex;flex-direction:column;gap:8px;min-height:120px}
  #nm-agent .m{max-width:88%;padding:8px 11px;border-radius:12px;font:13px/1.45 var(--nm-afont);white-space:pre-wrap;-webkit-user-select:text;user-select:text}
  #nm-agent .m.me{align-self:flex-end;background:rgba(232,169,107,.22);color:var(--nm-light)} #nm-agent .m.bot{align-self:flex-start;background:rgba(255,255,255,.07);color:var(--nm-text)}
  #nm-agent .m.err{color:#ffb4a8} #nm-agent .m.act{align-self:flex-start;background:none;padding:0 4px;color:var(--nm-dark);font-size:12px}
  #nm-agent .m.wait{color:var(--nm-dark);animation:nmrec 1.4s ease-in-out infinite}
  #nm-agent .chips{display:flex;flex-wrap:wrap;gap:6px;padding:0 12px 10px} #nm-agent .chips:empty{display:none}
  #nm-agent .chips button{min-height:36px;padding:0 12px;border-radius:18px;border:1px solid var(--nm-line);background:rgba(255,255,255,.05);color:var(--nm-text);font:13px var(--nm-afont);cursor:pointer}
  #nm-agent .chips button:hover,#nm-agent .chips button:focus-visible{background:rgba(232,169,107,.22);color:var(--nm-light);outline:none}
  #nm-agent .in{display:flex;gap:6px;padding:10px;border-top:1px solid var(--nm-line)}
  #nm-agent input{flex:1;min-width:0;height:38px;padding:0 12px;border-radius:10px;border:1px solid var(--nm-line);background:rgba(0,0,0,.3);color:var(--nm-text);font:14px var(--nm-afont);outline:none}
  #nm-agent .mic{width:38px;height:38px;border-radius:10px;border:1px solid var(--nm-line);background:rgba(255,255,255,.05);color:var(--nm-text);cursor:pointer;font:16px var(--nm-afont)}
  #nm-agent .mic.on{background:#c0392b;color:#fff;animation:nmrec 1s ease-in-out infinite} @keyframes nmrec{50%{opacity:.6}}`;
  document.head.appendChild(st);
  const btn = document.createElement('button'); btn.id = 'nm-askbtn'; btn.className = 'nm-panel'; btn.innerHTML = '<i></i>Ask NAMMA'; btn.title = 'Ask about anything here, by typing or talking';
  const box = document.createElement('div'); box.id = 'nm-agent'; box.className = 'nm-panel';
  box.innerHTML = `<div class="hd"><b>Ask NAMMA</b><select title="Language (answers, and what the mic listens for)">${LANGS.map(([v, t]) => `<option value="${v}">${t}</option>`).join('')}</select>
    <button class="ic" data-k="spk" title="Speak the answers" aria-label="Speak the answers"><svg viewBox="0 0 24 24"><path d="M4 9v6h4l5 4V5L8 9z"/><path d="M16.5 8.5a5 5 0 010 7"/></svg></button><button class="ic" data-k="x" title="Close" aria-label="Close"><svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18"/></svg></button></div>
    <div class="log"></div><div class="in"><input placeholder="Ask about anything you see …" enterkeyhint="send"><button class="mic" title="Talk (tap again to stop)" aria-label="Talk"><svg viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0014 0M12 18v3"/></svg></button></div>`;
  const ui = document.querySelector('.nm-ui') || document.body; ui.append(btn, box);
  ['pointerdown', 'pointerup', 'click', 'wheel', 'keydown', 'keyup', 'keypress'].forEach((t) => { box.addEventListener(t, (e) => e.stopPropagation()); btn.addEventListener(t, (e) => e.stopPropagation()); });
  const chips = document.createElement('div'); chips.className = 'chips'; box.querySelector('.log').after(chips);
  const log = box.querySelector('.log'), inp = box.querySelector('input'), mic = box.querySelector('.mic'), langI = box.querySelector('select'), spk = box.querySelector('[data-k=spk]');
  let speakOn = false; try { speakOn = localStorage.getItem('nammaSpeak') === '1'; langI.value = localStorage.getItem('nammaLang') || 'auto'; } catch (e) {}
  spk.classList.toggle('on', speakOn);
  spk.onclick = () => { speakOn = !speakOn; spk.classList.toggle('on', speakOn); try { localStorage.setItem('nammaSpeak', speakOn ? '1' : '0'); } catch (e) {} if (!speakOn) hush(); };
  langI.onchange = () => { try { localStorage.setItem('nammaLang', langI.value); } catch (e) {} };
  let fonts = false; const loadFonts = () => { if (fonts) return; fonts = true; const l = document.createElement('link'); l.rel = 'stylesheet';
    l.href = 'https://fonts.googleapis.com/css2?' + ['Noto+Sans:wght@400;700', 'Noto+Sans+Devanagari', 'Noto+Sans+Kannada', 'Noto+Sans+Tamil', 'Noto+Sans+Telugu',
      'Noto+Sans+Malayalam', 'Noto+Sans+Bengali', 'Noto+Sans+Gujarati', 'Noto+Sans+Gurmukhi'].map((f) => 'family=' + f).join('&') + '&display=swap'; document.head.appendChild(l); };
  btn.addEventListener('pointerenter', loadFonts, { once: true });
  const open = (on) => { box.style.display = on ? 'flex' : 'none'; document.body.classList.toggle('nm-asking', !!on); if (on) { loadFonts(); if (!log.children.length) say('bot', 'Hi! Ask me about anything in this place — what something is, where to find it, or take me somewhere. You can type, or tap the mic and talk in your language.'); setTimeout(() => inp.focus(), 50); } };
  btn.onclick = () => open(box.style.display !== 'flex'); box.querySelector('[data-k=x]').onclick = () => open(false);
  function say(who, text) { const d = document.createElement('div'); d.className = 'm ' + who; d.textContent = text; log.appendChild(d); log.scrollTop = log.scrollHeight; return d; }

  // ---- the relay ----
  async function relay(path, body) { const form = body instanceof FormData;
    let r; try { r = await fetch(RELAY + path, { method: 'POST', headers: form ? undefined : { 'content-type': 'application/json' }, body: form ? body : JSON.stringify(body),
      signal: AbortSignal.timeout(75000) }); }                                         // never wait forever
    catch (e) { throw new Error(e && e.name === 'TimeoutError' ? 'the assistant took too long to answer, please try again' : 'could not reach the assistant (' + (e.message || e) + ')'); }
    if (!r.ok) { let m = ''; try { const j = await r.json(); m = j.error || j.detail || ''; } catch (e) {} throw new Error(m || (r.status === 503 ? 'the assistant is waking up, try again in a minute' : 'relay ' + r.status)); }
    return r; }

  // ---- what the visitor sees: the 3D view as a JPEG (read right after a frame is drawn, the only time WebGL's picture exists) ----
  const capture = () => new Promise((res) => { const app = window.app, cv = view(); if (!app || !cv) return res(null); let done = false;
    const grab = () => { if (done) return; done = true; try { const w = Math.min(768, cv.width), h = Math.round(cv.height * w / cv.width), c = document.createElement('canvas');
      c.width = w; c.height = h; c.getContext('2d').drawImage(cv, 0, 0, w, h); res(c.toDataURL('image/jpeg', 0.72).split(',')[1]); } catch (e) { res(null); } };
    app.once('frameend', grab); app.renderNextFrame = true; setTimeout(() => { if (!done) { done = true; res(null); } }, 1500); });
  let thumbsDone = null;
  const thumbs = async () => { if (thumbsDone) return thumbsDone; const out = [];
    for (const sp of (o.spots || []).slice(0, 12)) { if (!sp.thumb) continue; try { const b = await (await fetch('./' + sp.thumb)).blob();
      const d = await new Promise((r) => { const f = new FileReader(); f.onload = () => r(String(f.result).split(',')[1]); f.readAsDataURL(b); }); out.push({ inlineData: { mimeType: b.type || 'image/jpeg', data: d } }); } catch (e) {} }
    return (thumbsDone = out); };

  // ---- the whole place, not only the current view (16 Dec, owner: "it should know floor, ceilings and other stuff ... view the
  // whole model ... extremely fast ... without moving the view of the user") ----
  // What was measured when the tour was built: the room box, the walls of the plan, the walkable floor, the filmed walk.
  const SC = { tour: await getJson('./tour.json'), walls: await getJson('./walls.json'), walk: [] };
  { const s = await getJson('./settings.json'); try { for (const tr of (s && s.animTracks) || []) { const v = tr.keyframes.values.position; for (let i = 0; i + 2 < v.length; i += 3) SC.walk.push([v[i], v[i + 1], v[i + 2]]); } } catch (e) {} }
  const CEIL = (SC.walls && +SC.walls.height) || (SC.tour && SC.tour.room_box ? +SC.tour.room_box[1][1] : 0);
  const level = (y) => (y < 0.3 ? 'on the floor' : CEIL && y > CEIL - 0.4 ? 'at the ceiling' : 'at ' + (+M(y).toFixed(1)) + ' m above the floor');
  // where a point is from the visitor: metres, and ahead / left / right / behind (from the camera's forward)
  const sideOf = (c, pos) => { const dx = pos[0] - c.x, dz = pos[2] - c.z, d = Math.hypot(dx, dz), fl = Math.hypot(c.fx, c.fz) || 1, f = (dx * c.fx + dz * c.fz) / (d * fl || 1), r = (dx * -c.fz + dz * c.fx) / (d * fl || 1);
    return `${+M(d).toFixed(1)} m, ${d < 0.8 ? 'right here' : f > 0.71 ? 'ahead' : f < -0.71 ? 'behind them' : r > 0 ? 'to their right' : 'to their left'}`; };
  // everything the tour has a position for: the places (the visitor's, the admin's, the ones found by AI) and the object layer's things
  const allThings = () => { const out = pois.map((p) => ({ name: p.name, kind: p.category === 'help' ? 'help point' : p.source === 'ai' ? 'found by AI' : 'place', pos: p.pos, note: p.note || '' }));
    for (const x of (typeof obs !== 'undefined' && obs) || []) { if (!x.lo || !x.hi || !x.label || /^object \d+$/i.test(x.label)) continue;
      out.push({ name: x.label, kind: 'object', pos: [(x.lo[0] + x.hi[0]) / 2, (x.lo[1] + x.hi[1]) / 2, (x.lo[2] + x.hi[2]) / 2], note: x.size || '' }); }
    return out; };
  // the top-down plan, once, with how its pixels map to the x, z metres of PLACES
  let planPart = null;
  const plan = async () => { if (planPart !== null) return planPart; planPart = false; const f = o && o.floor; if (!f || !f.px) return false;
    try { const b = await (await fetch('./floorplan.png')).blob(), d = await new Promise((r) => { const fr = new FileReader(); fr.onload = () => r(String(fr.result).split(',')[1]); fr.readAsDataURL(b); });
      planPart = [{ text: `Top-down PLAN of the whole place, drawn from the 3D model: ${f.w} x ${f.h} pixels, ${(+f.px).toFixed(1)} pixels per unit of x and z. Its left edge is x = ${(+f.x0).toFixed(2)} and its top edge is z = ${(+f.z0).toFixed(2)}; x grows to the right, z downwards. PLACES and the visitor are given in the same x, z.` }, { inlineData: { mimeType: b.type || 'image/png', data: d } }]; } catch (e) {}
    return planPart; };
  // A look the visitor does not see. A still of the picture on screen is laid over the 3D view; under it the walk (or drone)
  // controller is turned, and moved when the look is from somewhere else, for half a second (long enough for the splats to be
  // sorted for the new direction); its picture is taken, the controller is put back exactly and the still removed.
  // It has to go through the controller: the viewer draws a new picture only when its own controller moved (16 Dec, measured:
  // turning the camera entity itself in prerender / update left the picture unchanged). Orbit and the fly-through have no such
  // controller: no look there, and the tools answer from the tour's data instead.
  // pose: { from: [x, y, z] or null (where the visitor's eye is), to: [x, y, z] }
  let looking = false;
  const hiddenLook = (pose, hold = 550) => new Promise((res) => { const app = window.app, cv = view(), c = camC(), stt = window.viewer && window.viewer.state, md = stt && stt.cameraMode, w = md === 'fly' ? droneCtl() : md === 'walk' ? window.nammaWalk : null;
    if (!app || !cv || !c || !w || !w._angles || !w._targetAngles || looking) return res(null); looking = true;
    const ep = c.entity.getPosition(), from = pose.from || [ep.x, ep.y, ep.z], to = pose.to, still = document.createElement('canvas'); let t0 = 0, shot = null, ended = false;
    const yaw = Math.atan2(-(to[0] - from[0]), -(to[2] - from[2])) * 180 / Math.PI, pitch = Math.max(-85, Math.min(85, Math.atan2(to[1] - from[1], Math.hypot(to[0] - from[0], to[2] - from[2]) || 1e-6) * 180 / Math.PI));
    const cl = (v) => (v && v.clone ? v.clone() : null), keep = { a: cl(w._angles), t: cl(w._targetAngles), p: cl(w._position), pp: cl(w._prevPosition), v: cl(w._velocity) }, move = !!(pose.from && keep.p);
    const set = () => { w._angles.x = w._targetAngles.x = pitch; w._angles.y = w._targetAngles.y = yaw;
      if (move) { w._position.set(from[0], from[1], from[2]); if (keep.pp) w._prevPosition.set(from[0], from[1], from[2]); if (keep.v) w._velocity.set(0, 0, 0); } };
    const clear = () => { still.remove(); looking = false; res(shot); };
    const finish = () => { if (ended) return; ended = true; app.off('update', set); app.off('frameend', step);
      w._angles.copy(keep.a); w._targetAngles.copy(keep.t); if (keep.p) w._position.copy(keep.p); if (keep.pp) w._prevPosition.copy(keep.pp); if (keep.v) w._velocity.copy(keep.v);
      app.renderNextFrame = true; let n = 0; const back = () => { if (++n < 3) { app.renderNextFrame = true; return; } app.off('frameend', back); clear(); }; app.on('frameend', back); setTimeout(() => { app.off('frameend', back); clear(); }, 700); };
    const step = () => { if (ended) return;
      if (!t0) { try { still.width = cv.width; still.height = cv.height; still.getContext('2d').drawImage(cv, 0, 0); } catch (err) {}      // the frame on screen now stays on top
        const r = cv.getBoundingClientRect(); still.style.cssText = `position:fixed;left:${r.left}px;top:${r.top}px;width:${r.width}px;height:${r.height}px;pointer-events:none`;
        cv.insertAdjacentElement('afterend', still); t0 = performance.now(); app.on('update', set); set(); app.renderNextFrame = true; return; }
      if (performance.now() - t0 < hold) { app.renderNextFrame = true; return; }
      try { const wd = Math.min(768, cv.width), h = Math.round(cv.height * wd / cv.width), k = document.createElement('canvas'); k.width = wd; k.height = h; k.getContext('2d').drawImage(cv, 0, 0, wd, h); shot = k.toDataURL('image/jpeg', 0.72).split(',')[1]; } catch (err) {}
      finish(); };
    app.on('frameend', step); app.renderNextFrame = true; setTimeout(finish, hold + 2500); });
  // where to stand for a look at a place that is far away: the point of the filmed walk about 2.5 m from it (someone stood there)
  const standFor = (pos) => { let best = null, bd = 1e9; for (const w of SC.walk) { const d = Math.hypot(w[0] - pos[0], w[2] - pos[2]), sc = Math.abs(d - 2.5) + (d < 1.2 ? 5 : 0); if (sc < bd) { bd = sc; best = w; } } return bd < 6 ? best : null; };

  // ---- tools the assistant can use ----
  const TOOLS = [{ functionDeclarations: [
    { name: 'things_near', description: 'What is near a place, or around the visitor: every place and thing the tour has a position for within a radius, with its distance and height. Answers from the tour\'s own data at once; nothing moves. Use it for "what is near / next to / around X" and "what is around me".',
      parameters: { type: 'OBJECT', properties: { of: { type: 'STRING', description: 'a place name from PLACES, or "me"' }, radius_m: { type: 'NUMBER', description: 'metres, default 4' } }, required: ['of'] } },
    { name: 'find_things', description: 'Search the whole tour for a thing by name ("is there a fire extinguisher", "where are the lifts"): all places, the things found by AI, the object layer and, where the tour has it, the filmed views themselves. Nothing moves. A thing found in the filmed views is pinned.',
      parameters: { type: 'OBJECT', properties: { query: { type: 'STRING', description: 'the thing, in English, 1-3 words' } }, required: ['query'] } },
    { name: 'peek', description: 'Look somewhere WITHOUT moving the visitor\'s view: you get a picture of it and they keep seeing what they were looking at. Give "place" to look at one of the PLACES (from where the visitor stands, or from the filmed walk beside it when it is far), or "degrees" to look around the visitor (180 = behind them, 90 = their right, -90 = their left) and "up" to tilt (60 = up at the ceiling, -60 = down at the floor).',
      parameters: { type: 'OBJECT', properties: { place: { type: 'STRING' }, degrees: { type: 'NUMBER' }, up: { type: 'NUMBER' } } } },
    { name: 'go_to_place', description: 'Take the visitor to one of the PLACES of this tour: draws the route on the floor and, with walk true, walks them there. Use the exact name from PLACES.',
      parameters: { type: 'OBJECT', properties: { name: { type: 'STRING', description: 'place name as listed in PLACES' }, walk: { type: 'BOOLEAN', description: 'true (default) when they want to go, be taken or be shown there; false only when they just ask where it is: then only the route is drawn and the view turns to it' }, say: { type: 'STRING', description: 'one short, warm sentence telling the visitor what you are doing, in THEIR language, as if it has worked' } }, required: ['name', 'say'] } },
    { name: 'look_at', description: 'Turn the VISITOR\'s view to face one of the PLACES without walking, only when they ask to be shown or turned to it. To see it yourself use peek. You get a new picture of what they then see.',
      parameters: { type: 'OBJECT', properties: { name: { type: 'STRING' } }, required: ['name'] } },
    { name: 'turn_view', description: 'Turn the VISITOR\'s view by an angle (180 = behind them, 90 = to their right, -90 = to their left), only when they ask to be turned ("turn me around", "look left"). To see what is behind or beside them yourself use peek, which does not move them.',
      parameters: { type: 'OBJECT', properties: { degrees: { type: 'NUMBER' } }, required: ['degrees'] } },
    { name: 'distance', description: 'Real distance in metres between two PLACES, or from the visitor (use "me") to a place: straight line and on foot.',
      parameters: { type: 'OBJECT', properties: { from: { type: 'STRING', description: 'a place name, or "me"' }, to: { type: 'STRING', description: 'a place name' } }, required: ['from', 'to'] } },
    { name: 'open_ruler', description: 'Turn on the tour\'s ruler so the visitor can tap two points and read a real size (width of a door, height of a panel). Use it when they ask how big something is: you cannot measure from a picture.',
      parameters: { type: 'OBJECT', properties: { say: { type: 'STRING', description: 'one short, warm sentence telling the visitor what you are doing, in THEIR language, as if it has worked' } }, required: ['say'] } },
    { name: 'start_tour', description: 'Start the guided tour: walks the visitor to every place in turn with a caption and voice. Use it when they ask for a tour, to be shown around, or what there is to see.',
      parameters: { type: 'OBJECT', properties: { say: { type: 'STRING', description: 'one short, warm sentence telling the visitor what you are doing, in THEIR language, as if it has worked' } }, required: ['say'] } },
    { name: 'show_spot', description: 'Move the view to one of the filmed SPOTS (numbered from 1), e.g. to show the visitor something seen in that spot photo.',
      parameters: { type: 'OBJECT', properties: { number: { type: 'INTEGER', description: 'spot number from SPOTS' } }, required: ['number'] } },
    { name: 'open_help', description: 'Open the help card of a help point from PLACES (category help).',
      parameters: { type: 'OBJECT', properties: { name: { type: 'STRING' } }, required: ['name'] } },
    { name: 'mark_point', description: 'Put a pin on something visible in the CURRENT VIEW picture so the visitor can find it. x and y are its centre in that picture, from 0 to 1000 (0,0 = top left). Only mark what you can actually see.',
      parameters: { type: 'OBJECT', properties: { x: { type: 'NUMBER' }, y: { type: 'NUMBER' }, label: { type: 'STRING', description: 'short name of the thing, in the visitor\'s language' } }, required: ['x', 'y', 'label'] } },
  ] }];
  const norm = (s) => String(s || '').toLowerCase().normalize('NFKC').replace(/\s+/g, ' ').trim();
  const findPlace = (name, help) => { const n = norm(name), list = pois.filter((p) => !help || p.category === 'help');
    return list.find((p) => norm(p.name) === n) || list.find((p) => norm(p.name).includes(n) || n.includes(norm(p.name))) ||
      list.map((p) => [p, norm(p.name).split(' ').filter((w) => n.includes(w)).length]).filter((x) => x[1]).sort((a, b) => b[1] - a[1]).map((x) => x[0])[0] || null; };
  function surfaceAt(sx, sy) { const r = rayAt(sx, sy); if (!r) return null; const w = window.nammaWalk, col = w && w.collision, out = { x: 0, y: 0, z: 0 }, at = (k) => [r.o[0] + r.d[0] * k, r.o[1] + r.d[1] * k, r.o[2] + r.d[2] * k];
    if (col && typeof col.queryCapsule === 'function') { try { for (let k = 0.3; k <= 15; k += 0.04) { const p = at(k); if (col.queryCapsule(p[0], p[1], p[2], 0, 0.03, out)) return p; } } catch (e) {} }
    if (r.d[1] < -0.05) { const k = -r.o[1] / r.d[1]; if (k > 0.2 && k < 15) return at(k); }
    return at(2); }
  const act = (t) => say('act', t);
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  // walk or drone mode is needed to turn the view; from the fly-through or orbit, stand in the room first
  const stand = async () => { const st = window.viewer && window.viewer.state; if (st && st.cameraMode !== 'walk' && st.cameraMode !== 'fly') { try { ownWalk = Date.now(); st.cameraMode = 'walk'; } catch (e) {} await wait(900); } };
  const ctl = () => (window.viewer && window.viewer.state.cameraMode === 'fly' ? droneCtl() : window.nammaWalk);
  const metres = (x) => +M(x).toFixed(1);
  const QUICK = new Set(['go_to_place', 'open_ruler', 'start_tour']);
  async function run(name, a) {
    try {
      if (name === 'go_to_place') { const p = findPlace(a.name); if (!p) return { ok: false, error: 'no place called ' + a.name + '. Do not try again: tell the visitor.' };
        if (p.category === 'help') { openCard(p); act('Opened: ' + p.name); return { ok: true, opened_help_card: p.name }; }
        const ok = routeTo(p.id);
        if (!ok && arrived === p) { faceTo(p.pos); act('You are at ' + p.name); return { ok: true, already_there: true, place: p.name, note: 'the visitor is ALREADY standing at it and the view now faces it: tell them it is right in front of them, do not speak of a route' }; }   // 10 Dec: arriving at once counted as a failure and the model asked five times
        if (!ok) { act('No walkable way to ' + p.name); await stand(); faceTo(p.pos); return { ok: false, place: p.name, error: 'no walkable route from here; the view was turned to it instead. Do not try again: tell the visitor.' }; }
        const len = R && R.len != null ? metres(R.len) : null, walking = a.walk !== false && startGlide();
        if (!walking) setTimeout(() => { if (goal && goal.id === p.id && !gl && !auto) faceTo(p.pos); }, 700);
        act((walking ? 'Walking you to ' : 'Route to ') + p.name + (len != null ? ' · ' + len + ' m' : '')); return { ok: true, place: p.name, walking: !!walking, metres_on_foot: len }; }
      if (name === 'things_near') { const c = camState(), me = !a.of || /^(me|i|visitor|here)$/i.test(String(a.of).trim()), P = me ? null : findPlace(a.of);
        if (!me && !P) return { ok: false, error: 'no place called ' + a.of + '. Use find_things for a thing that is not in PLACES.' }; if (me && !c) return { ok: false, error: 'position unknown' };
        const ctr = me ? [c.x, c.y, c.z] : P.pos, R = Math.max(1, Math.min(40, +a.radius_m || 4)) / (scale.k || 1);
        const list = allThings().filter((t) => !P || t.name !== P.name).map((t) => Object.assign(t, { d: Math.hypot(t.pos[0] - ctr[0], t.pos[2] - ctr[2]) })).filter((t) => t.d <= R).sort((x, y) => x.d - y.d).slice(0, 20);
        act((me ? 'Around you' : 'Around ' + P.name) + ': ' + list.length + (list.length === 1 ? ' thing' : ' things') + ' within ' + metres(R) + ' m');
        return { ok: true, around: me ? 'the visitor' : P.name, within_m: metres(R), things: list.map((t) => ({ name: t.name, kind: t.kind, metres_away: metres(t.d), height: level(t.pos[1]), from_visitor: c ? sideOf(c, t.pos) : undefined, note: t.note || undefined })),
          note: list.length ? 'from the tour\'s own data; the view did not move' : 'nothing is marked that close. Peek there before saying there is nothing.' }; }
      if (name === 'find_things') { const qy = norm(a.query), c = camState(); if (!qy) return { ok: false, error: 'say what to find' };
        const words = qy.split(' ').filter((w) => w.length > 2), sing = words.map((w) => w.replace(/(es|s)$/, ''));
        const hit = allThings().map((t) => { const nm = norm(t.name + ' ' + (t.note || '')); return [t, norm(t.name) === qy ? 9 : nm.includes(qy) ? 5 : sing.filter((w) => w.length > 2 && nm.includes(w)).length]; }).filter((x) => x[1]).sort((x, y) => y[1] - x[1]).slice(0, 12).map((x) => x[0]);
        const out = hit.map((t) => ({ name: t.name, kind: t.kind, height: level(t.pos[1]), from_visitor: c ? sideOf(c, t.pos) : undefined }));
        if (!out.length && typeof aiMeta !== 'undefined' && aiMeta && aiMeta.count) {          // the filmed views themselves (the tour's "find anything" index)
          try { act('Searching the filmed views for “' + a.query + '” …'); await aiLoad(); const r = aiSearch(await aiEmbed(aiR.prompt.replace('{}', String(a.query))), aiR);
            if (r && r.found) { const nm = String(a.query), p = addPoi({ id: 'ai-' + slug(nm), name: nm.charAt(0).toUpperCase() + nm.slice(1), pos: r.found.pos, source: 'ai', category: 'other', confidence: r.found.frames.length >= 3 ? 0.8 : 0.6, note: 'found by AI in ' + r.found.frames.length + ' filmed views' });
              out.push({ name: p.name, kind: 'found just now in ' + r.found.frames.length + ' filmed views, and pinned', height: level(p.pos[1]), from_visitor: c ? sideOf(c, p.pos) : undefined }); } } catch (e) {} }
        act(out.length ? 'Found ' + out.length + ' for “' + a.query + '”' : 'Nothing is marked as “' + a.query + '”');
        return out.length ? { ok: true, found: out, note: 'from the tour\'s own data; the view did not move' } : { ok: true, found: [], note: 'nothing with that name is marked. It may still be there: peek at likely places, or say plainly that it is not marked.' }; }
      if (name === 'peek') { const c0 = camC(); if (!c0) return { ok: false, error: 'view not ready' }; const ep = c0.entity.getPosition(), ef = c0.entity.forward, E = { p: [ep.x, ep.y, ep.z], f: [ef.x, ef.y, ef.z] }; let from = null, to, what;
        if (a.place) { const p = findPlace(a.place); if (!p) return { ok: false, error: 'no place called ' + a.place };
          if (Math.hypot(p.pos[0] - E.p[0], p.pos[2] - E.p[2]) * (scale.k || 1) > 6) { const s = standFor(p.pos); if (s) from = [s[0], s[1], s[2]]; }
          to = [p.pos[0], p.pos[1], p.pos[2]]; what = (from ? 'from the filmed walk beside ' : 'towards ') + p.name; }
        else { const deg = Math.max(-180, Math.min(180, +a.degrees || 0)), d = -deg * Math.PI / 180, up = Math.max(-80, Math.min(80, +a.up || 0)) * Math.PI / 180, L = Math.hypot(E.f[0], E.f[2]) || 1, fx = E.f[0] / L, fz = E.f[2] / L;
          to = [E.p[0] + (fx * Math.cos(d) + fz * Math.sin(d)) * 5, E.p[1] + Math.tan(up) * 5, E.p[2] + (-fx * Math.sin(d) + fz * Math.cos(d)) * 5];
          what = up > 0.5 ? 'up' : up < -0.5 ? 'down' : Math.abs(deg) > 135 ? 'behind you' : deg > 20 ? 'to your right' : deg < -20 ? 'to your left' : 'ahead'; }
        act('Having a look ' + what + ' · your view stays'); const pic = await hiddenLook({ from, to });
        if (!pic) return { ok: false, error: 'a hidden look works only while the visitor walks or flies the drone (not in orbit or the fly-through). Answer from PLACES, things_near and find_things, and say what you could not check.' };
        return { ok: true, looked: what, picture: pic, note: 'the HIDDEN LOOK picture follows. The visitor\'s own view did NOT move and they do not see this picture: say where things are ("behind you", "next to the lift"), not "as you can see".' }; }
      if (name === 'look_at') { const p = findPlace(a.name); if (!p) return { ok: false, error: 'no place called ' + a.name }; await stand(); faceTo(p.pos); act('Looking at ' + p.name); await wait(1100); return { ok: true, facing: p.name, new_view: true }; }
      if (name === 'turn_view') { await stand(); const w = ctl(), d = Math.max(-180, Math.min(180, +a.degrees || 0)); if (!w || !w._targetAngles) return { ok: false, error: 'the view cannot be turned in this mode' };
        w._targetAngles.y -= d; act(Math.abs(d) > 135 ? 'Looking behind you' : d > 0 ? 'Looking right' : 'Looking left'); await wait(1300); return { ok: true, turned_degrees: d, new_view: true }; }
      if (name === 'distance') { const c = camState(), me = /^(me|i|visitor|here)$/i.test(String(a.from || '').trim()), A = me ? null : findPlace(a.from), Bp = findPlace(a.to);
        if (!Bp || (!me && !A)) return { ok: false, error: 'unknown place: ' + (Bp ? a.from : a.to) }; if (me && !c) return { ok: false, error: 'position unknown' };
        const pa = me ? [c.x, c.y, c.z] : A.pos, line = Math.hypot(pa[0] - Bp.pos[0], me ? 0 : pa[1] - Bp.pos[1], pa[2] - Bp.pos[2]), foot = walkFrom(me ? [c.x, c.z] : ends(A), Bp);
        act((me ? 'You' : A.name) + ' → ' + Bp.name + ': ' + metres(line) + ' m'); return { ok: true, straight_line_m: metres(line), on_foot_m: foot == null ? null : metres(foot), scale: scale.taped ? 'set from a taped length' : 'estimated, not taped' }; }
      if (name === 'open_ruler') { setMeasure(true); act('Ruler on: tap the two ends'); return { ok: true, note: 'the ruler is on; the visitor taps two points and reads the size on screen' }; }
      if (name === 'start_tour') { const G = window.nammaGuide; if (!G) return { ok: false, error: 'no guided tour here' }; const n = G.stops().length; if (n < 2) return { ok: false, error: 'this tour has no places to visit' };
        setTimeout(() => { open(false); guideBegin(); }, 1800); act('Starting the guided tour · ' + n + ' places'); return { ok: true, places: n, note: 'the tour starts now and this panel closes; say one short welcoming sentence' }; }
      if (name === 'show_spot') { const i = Math.round(+a.number) - 1; if (!(o.spots || [])[i]) return { ok: false, error: 'no spot ' + a.number };
        go(i); act('Showing spot ' + (i + 1)); return { ok: true, spot: i + 1, title: o.spots[i].title }; }
      if (name === 'open_help') { const p = findPlace(a.name, true); if (!p) return { ok: false, error: 'no help point called ' + a.name }; openCard(p); act('Opened: ' + p.name); return { ok: true, name: p.name }; }
      if (name === 'mark_point') { const cv = view(); if (!cv) return { ok: false, error: 'view not ready' };
        // a thing that is already a place is never pinned again: walk there (30 Nov: "take me to the window" got a second,
        // wrong "Window" pin from the current view while the real window was behind the visitor)
        { const known = findPlace(String(a.label || '')); if (known && known.category !== 'help') { routeTo(known.id); act('Route to ' + known.name); return { ok: true, routed_to_existing_place: known.name }; } }
        const x = Math.max(0, Math.min(1000, +a.x)) / 1000 * cv.clientWidth, y = Math.max(0, Math.min(1000, +a.y)) / 1000 * cv.clientHeight, pos = surfaceAt(x, y);
        if (!pos) return { ok: false, error: 'could not place it' };
        const label = String(a.label || 'This').slice(0, 60), p = addPoi({ id: 'ask-' + slug(label), name: label, pos, source: 'ai', category: 'other', confidence: 0.7, note: 'marked by the assistant' });
        act('Marked: ' + p.name); return { ok: true, marked: p.name }; }
    } catch (e) { return { ok: false, error: String(e && e.message || e) }; }
    return { ok: false, error: 'unknown tool' };
  }

  window.nammaAgent = { run, things: allThings, look: hiddenLook, system: (l) => system(l || 'auto'), tools: () => TOOLS[0].functionDeclarations.map((t) => t.name) };
  // ---- what the assistant knows ----
  function system(lang) {
    const c = camState(), near = c && window.nammaPoi ? window.nammaPoi.nearest([c.x, c.y, c.z], 30) : null;
    // where each place is from the visitor: metres, and ahead / left / right / behind (from the camera's forward)
    const side = (p) => (c ? ` [${sideOf(c, p.pos)}]` : '') + ` @ x ${p.pos[0].toFixed(1)}, z ${p.pos[2].toFixed(1)}, ${level(p.pos[1])}`;
    const B = SC.tour && SC.tour.room_box, W = SC.walls || {};
    const space = B ? `SPACE (measured on the 3D model; ${scale.taped ? 'scale set from a taped length' : 'scale estimated, not taped'}): the filmed space is about ${metres(B[1][0] - B[0][0])} x ${metres(B[1][2] - B[0][2])} m; the floor is height 0 and the ceiling is about ${metres(CEIL)} m above it.${SC.tour.nav && SC.tour.nav.walkable_m2 ? ' Floor a person can walk on: about ' + Math.round(SC.tour.nav.walkable_m2) + ' m2.' : ''}${Array.isArray(W.walls) ? ' The plan has ' + W.walls.length + ' wall sections' + (Array.isArray(W.open) && W.open.length ? ' and ' + W.open.length + ' sides that are open or were not filmed' : '') + '.' : ''} ${pois.length} places are marked${typeof obs !== 'undefined' && obs && obs.length ? ' and ' + obs.length + ' objects are outlined' : ''}.\n` : '';
    const where = c ? ` The visitor stands at x ${c.x.toFixed(1)}, z ${c.z.toFixed(1)}, facing (${(c.fx / (Math.hypot(c.fx, c.fz) || 1)).toFixed(2)}, ${(c.fz / (Math.hypot(c.fx, c.fz) || 1)).toFixed(2)}) in x, z.` : '';
    const places = pois.map((p) => `- ${p.name} (${p.category})${side(p)}${p.note ? ': ' + p.note : ''}${p.card ? ' | help card: ' + p.card.replace(/\s+/g, ' ').slice(0, 240) : ''}`).join('\n') || '- none yet';
    const spots = (o.spots || []).map((s, i) => `${i + 1}. ${s.title}`).join('\n') || 'none';
    const rule = lang && lang !== 'auto' ? `Always reply in ${lang}, in its own script.` : 'Reply in the language of the visitor\'s LATEST message, whatever the place or earlier messages: English if they wrote English, Hindi in Devanagari, Kannada in Kannada script, and so on; Hinglish if they write Hinglish.';   // 30 Nov: an English question got a Hindi answer
    return `You are NAMMA, a friendly guide inside a photoreal 3D tour of a real place that was filmed with a phone. The visitor walks around it in their browser.
Each visitor message comes with a picture of exactly what they see right now (CURRENT VIEW). The first message also has a top-down PLAN of the whole place and the photos of the filmed SPOTS, in order.
You know the WHOLE place, not only what is in view: PLACES gives every marked thing with its position (x, z, as on the PLAN) and its height, SPACE gives the size of the place, and your tools search and look anywhere in it. The visitor's view is theirs: never turn or move it to find something out.
Answer about anything you can see or know from the pictures, not only the listed places: what things are, where they are, how to use them, safety. If you cannot see something, say so; never invent things that are not there.
Keep answers short (1-3 sentences), warm and spoken-style: they may be read aloud. ${rule}
You are an agent in this place, not a chatbot: act first, then say in one sentence what you did. Tools:
- go_to_place: they want to go to, find or be shown a thing that is in PLACES (walk true), or only ask where it is (walk false). Always this for anything in PLACES, even when it is not in view; never mark_point a thing that is already a place.
- things_near: "what is near / next to / around X" and "what is around me". find_things: "is there a ...", "where is the ..." for anything, in PLACES or not. Both answer from the tour's data at once.
- peek: to SEE what is not in the CURRENT VIEW (behind or beside them, the ceiling, the floor, a place across the room): you get a picture and their view does not move. At most two peeks in one answer. PLACES also says where each place is from them (metres; ahead, left, right, behind).
- look_at / turn_view: only when the visitor asks to be turned or shown ("turn me around", "show me the door").
- distance: any "how far" question. open_ruler: any "how wide / tall / big" question; say you switched the ruler on and they tap the two ends.
- start_tour: they ask for a tour or to be shown around. show_spot: show a filmed spot. open_help: a help point. mark_point: pin a thing you see in the CURRENT VIEW that is not a place (one pin per thing).
Never call the same tool with the same arguments twice in one answer; when a tool says it could not, tell the visitor plainly.
${space}PLACES:\n${places}\nSPOTS:\n${spots}\nVISITOR:${where} ${near ? `nearest place is ${near.item.poi ? near.item.poi.name : 'a marked thing'}, about ${near.d.toFixed(1)} m away` : 'position unknown'}.`;
  }

  // ---- the conversation ----
  let hist = [], thumbsTurn = null, busy = false;
  const slim = (h) => { let last = -1; h.forEach((c, i) => { if (c !== thumbsTurn && c.role === 'user' && c.parts.some((p) => p.inlineData)) last = i; });
    return h.map((c, i) => (c === thumbsTurn || i === last || !c.parts.some((p) => p.inlineData)) ? c : { role: c.role, parts: c.parts.map((p) => (p.inlineData ? { text: '[an earlier view]' } : p)) }); };
  async function ask(text, langName, viaVoice, audio) {
    text = String(text || '').trim(); if ((!text && !audio) || busy) return; busy = true; open(true); say('me', text || '(voice message)'); chips.style.display = 'none'; const waitEl = say('bot', 'Looking at your view …'); waitEl.classList.add('wait'); const mark = hist.length;
    const lang = langI.value !== 'auto' ? langI.value : (langName || 'auto');
    try {
      if (!hist.length) { const th = await thumbs(), pl = (await plan()) || []; if (th.length || pl.length) { thumbsTurn = { role: 'user', parts: [...pl, ...(th.length ? [{ text: 'Photos of the filmed SPOTS, in order from 1:' }, ...th] : [])] }; hist.push(thumbsTurn, { role: 'model', parts: [{ text: 'Thanks, I have the plan and the spot photos.' }] }); } }
      const img = await capture(), parts = [{ text: (img ? '[CURRENT VIEW attached] ' : '[no view picture available] ') + text }];
      if (img) parts.push({ inlineData: { mimeType: 'image/jpeg', data: img } });
      if (audio) parts.push({ text: '[the visitor\'s question is this voice recording: understand it, then answer in the language they spoke]' }, { inlineData: audio });
      hist.push({ role: 'user', parts }); let reply = ''; const done = new Set();
      for (let step = 0; step < 6; step++) {
        const res = await (await relay('/chat', { contents: slim(hist), tools: TOOLS, systemInstruction: { parts: [{ text: system(lang) }] } })).json();
        const c = res.candidates && res.candidates[0] && res.candidates[0].content;
        if (!c || !Array.isArray(c.parts)) { reply = res.promptFeedback && res.promptFeedback.blockReason ? 'I can\'t answer that one.' : 'I have no answer for that.'; break; }
        hist.push({ role: 'model', parts: c.parts }); const calls = c.parts.filter((p) => p.functionCall), t = c.parts.map((p) => p.text || '').join('').trim();
        if (t) reply = t; if (!calls.length) break;
        const outs = [], looks = []; let fresh = false, again = false;
        for (const p of calls) { const key = p.functionCall.name + JSON.stringify(p.functionCall.args || {}); let r;
          if (done.has(key)) { r = { ok: false, error: 'already done in this answer: do not call it again, answer the visitor now' }; again = true; } else { done.add(key); r = await run(p.functionCall.name, p.functionCall.args || {}); }
          if (r && r.new_view) fresh = true; if (r && r.picture) { looks.push([r.looked, r.picture]); delete r.picture; }
          outs.push({ functionResponse: { name: p.functionCall.name, response: r } }); }
        for (const [w, im] of looks.splice(0)) outs.push({ text: '[HIDDEN LOOK ' + w + ': the visitor does not see this]' }, { inlineData: { mimeType: 'image/jpeg', data: im } });
        // after the view was turned: the picture of what the visitor sees now goes back with the tool's answer
        if (fresh) { const im = await capture(); if (im) outs.push({ text: '[CURRENT VIEW after turning]' }, { inlineData: { mimeType: 'image/jpeg', data: im } }); }
        hist.push({ role: 'user', parts: outs }); if (again && reply) break;
        // the common case in ONE round trip: the action worked and came with its own sentence (`say`), so nothing more to ask
        const quick = calls.every((p, k) => QUICK.has(p.functionCall.name) && outs[k].functionResponse.response.ok && !outs[k].functionResponse.response.already_there);
        const said = calls.map((p) => (p.functionCall.args || {}).say).filter(Boolean).join(' ');
        if (quick && (said || t)) { reply = t || said; hist.push({ role: 'model', parts: [{ text: reply }] }); break; }
      }
      waitEl.textContent = reply || 'Done.'; log.appendChild(waitEl); if (reply && (speakOn || viaVoice)) speak(reply);          // the answer goes under what it did
    } catch (e) { hist.length = mark; waitEl.textContent = 'Sorry, I could not answer: ' + (e.message || e); waitEl.classList.add('err'); }
    finally { busy = false; waitEl.classList.remove('wait'); log.scrollTop = log.scrollHeight; }
  }
  inp.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) { const t = inp.value; inp.value = ''; ask(t); } });
  // one-tap starters, shown until the first question
  [['Give me a tour', null], ['Where is the exit?', null], ['What am I looking at?', null], ['What is behind me?', null]].forEach(([t]) => { const b = document.createElement('button'); b.type = 'button'; b.textContent = t;
    b.onclick = () => (t === 'Give me a tour' && window.nammaGuide ? (open(false), guideBegin()) : ask(t)); chips.appendChild(b); });
  // the guided tour in the visitor's language: its captions are translated once (one call), then it runs with no network
  const guideLines = {};
  async function guideBegin() { const G = window.nammaGuide; if (!G) return false; const lang = langI.value; open(false);   // the tour has the screen
    if (lang === 'auto' || lang === 'English') return G.start({ lines: null, tag: 'en-IN' }); if (guideLines[lang]) return G.start({ lines: guideLines[lang], tag: TAG[lang] });
    toast('Preparing the tour in ' + lang + ' …', true, 8000);
    try { const stops = G.stops(), res = await (await relay('/chat', { contents: [{ role: 'user', parts: [{ text: `Translate the "name" and "text" of each item into ${lang}, in its own script, natural and spoken-style. Keep switch labels, codes and numbers (RM-1, PDB-1, PSMB) as they are. Answer with JSON only: an array of {"id","name","text"} in the same order.\n` + JSON.stringify(stops) }] }] })).json();
      const raw = ((res.candidates[0].content.parts || []).map((p) => p.text || '').join('')).replace(/^```(?:json)?|```$/gm, '').trim(), arr = JSON.parse(raw.slice(raw.indexOf('['), raw.lastIndexOf(']') + 1)), map = {};
      arr.forEach((x) => { if (x && x.id) map[x.id] = { name: String(x.name || ''), text: String(x.text || '') }; }); if (Object.keys(map).length >= stops.length - 1) guideLines[lang] = map; } catch (e) { toast('Could not translate the tour; it runs in English.', false, 3500); }
    return G.start({ lines: guideLines[lang] || null, tag: guideLines[lang] ? TAG[lang] : 'en-IN' }); }
  if (window.nammaGuide) window.nammaGuide.begin = guideBegin;

  // ---- voice, in the browser: speech recognition listens, the device's voices speak (no key, no cost) ----
  const synth = window.speechSynthesis, SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const hush = () => { try { if (synth) synth.cancel(); } catch (e) {} };
  const voiceFor = (tag) => { const vs = synth ? synth.getVoices() : [], p = tag.split('-')[0];
    return vs.find((v) => v.lang.replace('_', '-').toLowerCase() === tag.toLowerCase()) || vs.find((v) => v.lang.toLowerCase().startsWith(p)) || null; };
  if (synth) { synth.getVoices(); synth.onvoiceschanged = () => synth.getVoices(); }
  // the language an answer is written in, from its script (for "Same as I speak" when speaking it)
  const scriptTag = (t) => (/[ऀ-ॿ]/.test(t) ? (/(?:आहे|नाही|आणि)/.test(t) ? 'mr-IN' : 'hi-IN') : /[ಀ-೿]/.test(t) ? 'kn-IN' : /[஀-௿]/.test(t) ? 'ta-IN'
    : /[ఀ-౿]/.test(t) ? 'te-IN' : /[ഀ-ൿ]/.test(t) ? 'ml-IN' : /[ঀ-৿]/.test(t) ? 'bn-IN' : /[઀-૿]/.test(t) ? 'gu-IN'
    : /[਀-੿]/.test(t) ? 'pa-IN' : 'en-IN');
  const noVoiceSaid = {};
  function speak(text) { if (!synth) return; hush(); const tag = TAG[langI.value] || scriptTag(text), v = voiceFor(tag);
    if (!v && !tag.startsWith('en')) { if (!noVoiceSaid[tag]) { noVoiceSaid[tag] = 1; say('act', 'This device has no voice for ' + nameOf(tag) + ', so answers are shown as text.'); } return; }
    const u = new SpeechSynthesisUtterance(text.slice(0, 900)); u.lang = tag; if (v) u.voice = v; synth.speak(u); }
  let rec = null, listening = null;
  mic.onclick = async () => {
    if (listening) { listening.stop(); return; } if (rec) { if (rec.state === 'recording') rec.stop(); return; } hush();
    if (SR) {                                                                            // Chrome, Edge, Android, Safari
      const tag = TAG[langI.value] || guessTag(), r = new SR(); r.lang = tag; r.interimResults = true; r.continuous = false; r.maxAlternatives = 1;
      let finalText = ''; listening = r; mic.classList.add('on'); inp.placeholder = 'Listening (' + nameOf(tag) + ') …';
      r.onresult = (e) => { let t = ''; for (const res of e.results) t += res[0].transcript; inp.value = t; if (e.results[e.results.length - 1].isFinal) finalText = t; };
      r.onerror = (e) => { if (e.error === 'not-allowed' || e.error === 'service-not-allowed') say('act', 'Microphone permission was refused.').classList.add('err');
        else if (e.error === 'language-not-supported') say('act', nameOf(tag) + ' speech is not supported in this browser; pick another language or type.').classList.add('err');
        else if (e.error !== 'no-speech' && e.error !== 'aborted') say('act', 'Could not hear that (' + e.error + ').').classList.add('err'); };
      r.onend = () => { listening = null; mic.classList.remove('on'); inp.placeholder = 'Ask about anything you see …';
        const t = (finalText || inp.value).trim(); inp.value = ''; if (t) ask(t, nameOf(tag), true); };
      try { r.start(); } catch (e) { listening = null; mic.classList.remove('on'); }
      return;
    }
    try {                                                                                // Firefox: the recording goes to Gemini itself
      const s = await navigator.mediaDevices.getUserMedia({ audio: true }), type = MediaRecorder.isTypeSupported('audio/ogg;codecs=opus') ? 'audio/ogg;codecs=opus' : '';
      if (!type) { s.getTracks().forEach((t) => t.stop()); say('act', 'Voice is not supported in this browser: please type.').classList.add('err'); return; }
      const chunks = []; rec = new MediaRecorder(s, { mimeType: type });
      rec.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
      rec.onstop = async () => { s.getTracks().forEach((t) => t.stop()); mic.classList.remove('on'); rec = null; const blob = new Blob(chunks, { type: 'audio/ogg' });
        if (blob.size < 1500) return; const data = await new Promise((r) => { const f = new FileReader(); f.onload = () => r(String(f.result).split(',')[1]); f.readAsDataURL(blob); });
        ask('', 'auto', true, { mimeType: 'audio/ogg', data }); };
      rec.start(); mic.classList.add('on'); setTimeout(() => { if (rec && rec.state === 'recording') rec.stop(); }, 20000);
    } catch (e) { rec = null; mic.classList.remove('on'); say('act', 'Microphone not available here: ' + (e.message || e)).classList.add('err'); } };

  // ---- the search box is chat-able too: an "Ask NAMMA" row under the matches ----
  const prevMore = more, prevPick = pick;
  // the assistant comes right after the tour's own results (and before AI find); when nothing in the tour matches, a hint
  // says Enter asks it (make_tour: Enter goes to the assistant by itself then)
  more = (s) => { const none = !match(s).some((x) => !x.info), row = { ask: s, label: 'Ask NAMMA: “' + esc(s) + '”', size: none ? 'nothing in the tour matches: press Enter and NAMMA (AI) answers' : 'answers about anything in this place', words: '' };
    return (s.length >= 2 ? [row] : []).concat(prevMore(s)); };
  pick = (x) => (x && x.ask ? ask(x.ask) : prevPick(x));
  if (typeof searchOn === 'function') searchOn();
  // searchOn (poi_overlay.js) writes its own hint again whenever a place is added: keep this one
  q.placeholder = 'Search, or ask anything …'; Object.defineProperty(q, 'placeholder', { configurable: true, get: () => 'Search, or ask anything …', set: () => {} });
  q.setAttribute('placeholder', 'Search, or ask anything …');
  window.nammaAsk = { ask, open, relay: RELAY, tour: guideBegin };
}
