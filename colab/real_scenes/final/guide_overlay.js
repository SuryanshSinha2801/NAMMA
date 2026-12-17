// NAMMA guided walk: the place introduces itself. One tap and the visitor is walked from place to place along the same routes
// the search uses (poi_core's A*), the camera turns to each thing, a caption says what it is and a voice reads it.
// It needs no key: the words are the places' own names, notes and help cards (poi_core.js guideSay), the walk is the route glide
// ("Take me there"), the voice is the tour's recorded one (voice/voice.json: sentence -> mp3, made by v3/guide_voice.py when the
// tour is published). A sentence with no recording (a place added since, another language) is read by the device's own voice. Any touch, drag or key pauses it; Next / Back / Pause / Close.
// make_tour.py puts this file after poi_overlay.js in the same block, so it uses that code's pois, routeTo, startGlide, stopGlide,
// stopRoute, faceTo, walkFrom, ends, camState, M, toastEl, $ and the variables arrived, gl, goal directly. With the assistant on
// (agent_overlay.js, after this file) the captions can be translated once: window.nammaGuide.lines.
{
  const stopsOf = () => pois.filter(isStop);
  // order: from the way in (an exit, else the nearest place), then always the nearest place on foot that is left
  const ordered = () => { const left = stopsOf(); if (left.length < 2) return left; if (left.every(isDoor)) return []; const c = camState(), out = [];
    let at = left.find((p) => p.category === 'exit') || left.slice().sort((a, b) => (c ? Math.hypot(a.pos[0] - c.x, a.pos[2] - c.z) - Math.hypot(b.pos[0] - c.x, b.pos[2] - c.z) : 0))[0];
    while (at) { out.push(at); left.splice(left.indexOf(at), 1); const A = ends(at);
      at = left.map((p) => { const d = walkFrom(A, p); return [p, d == null ? 1e3 + Math.hypot(p.pos[0] - A[0], p.pos[2] - A[1]) : d]; }).sort((a, b) => a[1] - b[1]).map((x) => x[0])[0]; }
    return out; };
  const textOf = guideText;
  const minutes = (list) => { let m = 0; for (let i = 1; i < list.length; i++) { const d = walkFrom(ends(list[i - 1]), list[i]); m += (d == null ? 3 : M(d)) / 1.25; }
    return Math.max(1, Math.round((m + list.reduce((t, p) => t + 2.5 + Math.max(3.2, (p.name + ' ' + textOf(p)).split(/\s+/).length * 0.42), 0)) / 60)); };   // walking + reading each caption

  const st = document.createElement('style');
  st.textContent = `#nm-guide{position:fixed;left:50%;transform:translateX(-50%);bottom:calc(max(12px,env(safe-area-inset-bottom)) + 84px);z-index:22;display:none;flex-direction:column;gap:10px;width:min(560px,calc(100vw - 32px));padding:14px 14px 12px 18px;border-radius:16px;background:rgba(20,20,20,.86)}
  #nm-guide .top{display:flex;align-items:center;gap:10px} #nm-guide .n{font:600 12px system-ui,sans-serif;letter-spacing:.6px;text-transform:uppercase;color:var(--nm-acc);white-space:nowrap}
  #nm-guide .bar{flex:1;height:3px;border-radius:2px;background:rgba(255,255,255,.12);overflow:hidden} #nm-guide .bar i{display:block;height:100%;width:0;background:var(--nm-acc);transition:width 400ms ease}
  #nm-guide h2{margin:0;font:700 18px/1.25 system-ui,sans-serif;color:var(--nm-light)} #nm-guide p{margin:0;font:15px/1.5 system-ui,sans-serif;color:var(--nm-text)} #nm-guide p:empty{display:none}
  #nm-guide .ctl{display:flex;align-items:center;gap:6px;margin-left:-8px} #nm-guide .sp{flex:1}
  #nm-guide button{min-width:44px;height:44px;padding:0 10px;border:0;border-radius:10px;background:transparent;color:var(--nm-text);font:600 14px system-ui,sans-serif;cursor:pointer;display:flex;align-items:center;justify-content:center;gap:6px}
  #nm-guide button:hover,#nm-guide button:focus-visible{background:rgba(255,255,255,.1);color:var(--nm-light);outline:none} #nm-guide button.off{color:var(--nm-dark)}
  #nm-guide button.main{background:var(--nm-acc);color:#111;padding:0 16px} #nm-guide svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
  body.nm-touring #nm-strip,body.nm-touring #nm-route,body.nm-touring #nm-toast,body.nm-touring #nm-askbtn,body.nm-touring #nm-ms{display:none!important}
  body.nm-touring #nm-pins>*{transition:opacity 300ms ease} body.nm-touring #nm-pins>*:not(.nm-cur){opacity:.22!important}   /* the place being shown stands out */
  #nm-hgo2{align-self:stretch;min-height:44px;font-size:14px;font-weight:600;color:var(--nm-light)}
  @media (max-width:700px){#nm-guide{top:calc(max(12px,env(safe-area-inset-top)) + 56px);bottom:auto;padding:12px 12px 8px 16px}   /* a phone: under the search box, the bottom stays free for the stick */ #nm-guide h2{font-size:17px} #nm-guide p{font-size:14px}
    body.nm-touring #nm-plan,body.nm-touring #nm-ar{display:none!important}}
  @media (prefers-reduced-motion:reduce){#nm-guide .bar i{transition:none}}`;
  document.head.appendChild(st);
  const I = { prev: '<path d="M15 6l-6 6 6 6"/>', next: '<path d="M9 6l6 6-6 6"/>', pause: '<path d="M8 5v14M16 5v14"/>', play: '<path d="M7 5l12 7-12 7z"/>',
    snd: '<path d="M4 9v6h4l5 4V5L8 9z"/><path d="M16.5 8.5a5 5 0 010 7"/>', mute: '<path d="M4 9v6h4l5 4V5L8 9z"/><path d="M17 9l5 6M22 9l-5 6"/>', x: '<path d="M6 6l12 12M18 6L6 18"/>' };
  const svg = (k) => `<svg viewBox="0 0 24 24" aria-hidden="true">${I[k]}</svg>`;
  const box = document.createElement('div'); box.id = 'nm-guide'; box.className = 'nm-panel'; box.setAttribute('role', 'region'); box.setAttribute('aria-label', 'Guided tour');
  box.innerHTML = `<div class="top"><span class="n"></span><span class="bar"><i></i></span></div><h2></h2><p aria-live="polite"></p>
    <div class="ctl"><button data-k="prev" aria-label="Previous place" title="Previous place">${svg('prev')}</button><button data-k="pause" aria-label="Pause" title="Pause">${svg('pause')}</button>
    <button data-k="next" aria-label="Next place" title="Next place">${svg('next')}</button><button data-k="snd" aria-label="Voice on or off" title="Voice on or off">${svg('snd')}</button>
    <span class="sp"></span><button data-k="x" aria-label="End the tour" title="End the tour">${svg('x')}</button></div>`;
  (document.querySelector('.nm-ui') || document.body).appendChild(box);
  ['pointerdown', 'pointerup', 'click', 'wheel', 'keydown', 'keyup', 'keypress'].forEach((t) => box.addEventListener(t, (e) => e.stopPropagation()));
  const nEl = box.querySelector('.n'), barEl = box.querySelector('.bar i'), hEl = box.querySelector('h2'), pEl = box.querySelector('p'), B = (k) => box.querySelector(`[data-k=${k}]`);

  const synth = window.speechSynthesis; let sound = true; try { sound = localStorage.getItem('nammaGuideSound') !== '0'; } catch (e) {}
  let list = [], i = -1, on = false, paused = false, run = 0, timer = 0, lines = null, voiceTag = 'en-IN', ended = false;
  const rec = await getJson('./voice/voice.json'), recLines = (rec && rec.lines) || {}, clips = {}, player = new Audio(); let saying = 0, via = null;
  const hush = () => { saying++; player.onended = player.onerror = null; try { player.pause(); } catch (e) {} try { if (synth) synth.cancel(); } catch (e) {} };
  const voice = (tag) => bestVoice(synth ? synth.getVoices() : [], tag);
  // a recorded sentence as an address the player can use, fetched once (the next stop's is fetched during this one)
  const clip = (text) => { const f = Object.hasOwn(recLines, text) ? recLines[text] : null; if (!f || !/^[\w-]+\.mp3$/.test(f)) return null;
    return clips[f] || (clips[f] = fetch('./voice/' + f).then((r) => { if (!r.ok) throw new Error('voice ' + r.status); return r.blob(); }).then((b) => URL.createObjectURL(b)).catch((e) => { delete clips[f]; throw e; })); };
  // phones only let a page play sound after a tap: the tap that starts the tour plays a moment of silence on the same player
  const SILENCE = 'data:audio/wav;base64,UklGRiUAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQEAAACA';
  const unlock = () => { try { player.src = SILENCE; const q = player.play(); if (q) q.catch(() => {}); } catch (e) {} };
  // read it aloud; `done` is called once, when the voice ends or after the time a person needs to read it (no voice, muted, or a
  // browser whose speech never reports its end)
  function tell(text, done) { const words = text.split(/\s+/).length, read = Math.max(3200, words * 420); let fin = false; const end = () => { if (fin) return; fin = true; clearTimeout(timer); done(); };
    clearTimeout(timer); hush();
    const me = saying, device = () => { if (synth && (voice(voiceTag) || voiceTag.startsWith('en'))) { via = 'device'; deviceSay(text, voiceTag, 1, () => setTimeout(end, 700)); timer = setTimeout(end, read * 1.7 + 2500); } else timer = setTimeout(end, read); };
    via = null; if (!sound || !text) { timer = setTimeout(end, read); return; }
    const c = lines ? null : clip(text); if (!c) return device();
    let failed = false; const fail = () => { if (failed || me !== saying) return; failed = true; clearTimeout(timer); device(); };
    timer = setTimeout(() => { if (me === saying) { hush(); end(); } }, read + 12000);                              // a line so slow that nothing came
    c.then((src) => { if (me !== saying) return; player.onended = () => { if (me === saying) setTimeout(end, 700); }; player.onerror = fail; player.src = src; via = 'recorded'; return player.play(); }).catch(fail); }
  const label = (p) => { const L = lines && lines[p.id]; return { name: (L && L.name) || p.name, text: L && L.text != null ? L.text : textOf(p) }; };
  const sayAt = (k) => { const p = list[k]; if (!p) return ''; if (!lines) return guideSay(p, k === 0 ? 'first' : k === list.length - 1 ? 'last' : ''); const L = label(p); return (L.name + '. ' + L.text).trim(); };
  function paint() { const p = list[i]; if (!p) return; const L = label(p); nEl.textContent = `Guided tour · ${i + 1} of ${list.length}`; barEl.style.width = ((i + 1) / list.length * 100).toFixed(1) + '%'; hEl.textContent = L.name; pEl.textContent = L.text; pinEl.forEach((b, id) => b.classList.toggle('nm-cur', id === p.id));
    B('pause').innerHTML = svg(paused ? 'play' : 'pause'); B('pause').setAttribute('aria-label', paused ? 'Resume' : 'Pause'); B('pause').title = paused ? 'Resume' : 'Pause';
    B('snd').innerHTML = svg(sound ? 'snd' : 'mute'); B('snd').classList.toggle('off', !sound); B('prev').classList.toggle('off', i === 0); }
  function toWalk() { const s = window.viewer && window.viewer.state; if (s && s.cameraMode !== 'walk' && s.cameraMode !== 'fly') { try { ownWalk = Date.now(); s.cameraMode = 'walk'; } catch (e) {} return true; } return false; }
  function visit(k) { if (!on) return; clearTimeout(timer); hush(); i = Math.max(0, Math.min(list.length - 1, k)); const p = list[i], me = ++run; ended = false; paint(); if (paused) return;
    const waited = toWalk() ? 900 : 0;                                                       // from the fly-through: first stand in the room
    setTimeout(() => { if (me !== run || !on || paused) return;
      const ok = routeTo(p.id), there = !ok && arrived === p, moving = ok && startGlide(); if (ok && !moving) stopRoute(true);
      const t0 = Date.now(), arrive = () => { if (me !== run || !on || paused) return;
        if (moving && gl && Date.now() - t0 < 30000) return setTimeout(arrive, 150);          // still walking
        stopRoute(true); faceTo(p.pos); toastEl.style.display = 'none'; if (sound && !lines && list[i + 1]) { const n = clip(sayAt(i + 1)); if (n) n.catch(() => {}); }
        tell(sayAt(i), () => { if (me !== run || !on || paused) return; if (i + 1 < list.length) visit(i + 1); else finish(); }); };
      setTimeout(arrive, there || !moving ? 350 : 600); }, waited); }
  function finish() { ended = true; clearTimeout(timer); nEl.textContent = 'Guided tour · done'; barEl.style.width = '100%'; hEl.textContent = 'That was the tour'; pEl.textContent = 'Walk around freely, search for anything, or ask NAMMA.';
    B('pause').innerHTML = svg('play'); B('pause').title = 'Start again'; B('pause').setAttribute('aria-label', 'Start the tour again'); }
  function stop() { if (!on) return; on = false; run++; clearTimeout(timer); hush(); stopGlide(); stopRoute(true); box.style.display = 'none'; document.body.classList.remove('nm-touring'); }
  function pause(yes) { if (!on || ended || paused === yes) return; paused = yes; if (yes) { run++; clearTimeout(timer); hush(); stopGlide(); paint(); } else visit(i); }
  function start(opt) { const l = ordered(); if (l.length < 2) { toast('This tour has no places yet, so there is nothing to guide you through.', false, 4000); return false; }
    lines = opt && 'lines' in opt ? opt.lines : lines; voiceTag = (opt && opt.tag) || (lines ? voiceTag : 'en-IN'); unlock(); list = l; on = true; paused = false; document.body.classList.add('nm-touring'); box.style.display = 'flex';
    const h = $('nm-help'); if (h && h.style.display === 'flex') { const g = $('nm-hgo'); if (g) g.click(); }
    visit(0); return true; }
  B('prev').onclick = () => { paused = false; visit(i - 1); }; B('next').onclick = () => { paused = false; if (i + 1 < list.length) visit(i + 1); else finish(); };
  B('pause').onclick = () => { if (ended) { paused = false; visit(0); } else pause(!paused); }; B('x').onclick = stop;
  B('snd').onclick = () => { sound = !sound; try { localStorage.setItem('nammaGuideSound', sound ? '1' : '0'); } catch (e) {} if (!sound) hush(); paint(); };
  // the visitor takes over (drags the view, walks, presses a key): the tour waits for them
  const cv = view(); const mine = (e) => on && !paused && !ended && !box.contains(e.target);
  if (cv) cv.addEventListener('pointerdown', (e) => { if (mine(e)) pause(true); }, true);
  window.addEventListener('keydown', (e) => { if (!on) return; if (e.key === 'Escape') return stop(); if (mine(e) && !e.metaKey && !e.ctrlKey && /^(Arrow|[wasdWASD ]$)/.test(e.key)) pause(true); }, true);
  if (synth) { synth.getVoices(); }

  const api2 = window.nammaGuide = { start, stop, pause: () => pause(true), resume: () => pause(false), next: () => B('next').click(), stops: () => ordered().map((p) => ({ id: p.id, name: p.name, text: textOf(p) })),
    state: () => ({ on, paused, ended, i, n: list.length, place: list[i] ? list[i].name : null, caption: pEl.textContent, sound, via, says: list[i] ? sayAt(i) : null }), begin: (o2) => start(o2) };
  // the welcome card offers it, under "Start exploring"
  const go1 = $('nm-hgo'), n0 = ordered().length;
  if (go1 && n0 >= 2) { const b = document.createElement('button'); b.id = 'nm-hgo2'; b.className = 'nm-pill'; b.textContent = `Guided tour · ${n0} places · about ${minutes(ordered())} min`; b.onclick = () => api2.begin();
    go1.insertAdjacentElement('afterend', b); }
  if (qs.get('tour') === '1') { let n = 0; const w = setInterval(() => { if ((window.viewer && window.viewer.state.loaded) || n++ > 200) { clearInterval(w); setTimeout(() => api2.begin(), 1200); } }, 200); }
}
