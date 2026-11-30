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
  const log = box.querySelector('.log'), inp = box.querySelector('input'), mic = box.querySelector('.mic'), langI = box.querySelector('select'), spk = box.querySelector('[data-k=spk]');
  let speakOn = false; try { speakOn = localStorage.getItem('nammaSpeak') === '1'; langI.value = localStorage.getItem('nammaLang') || 'auto'; } catch (e) {}
  spk.classList.toggle('on', speakOn);
  spk.onclick = () => { speakOn = !speakOn; spk.classList.toggle('on', speakOn); try { localStorage.setItem('nammaSpeak', speakOn ? '1' : '0'); } catch (e) {} if (!speakOn) hush(); };
  langI.onchange = () => { try { localStorage.setItem('nammaLang', langI.value); } catch (e) {} };
  let fonts = false; const loadFonts = () => { if (fonts) return; fonts = true; const l = document.createElement('link'); l.rel = 'stylesheet';
    l.href = 'https://fonts.googleapis.com/css2?' + ['Noto+Sans:wght@400;700', 'Noto+Sans+Devanagari', 'Noto+Sans+Kannada', 'Noto+Sans+Tamil', 'Noto+Sans+Telugu',
      'Noto+Sans+Malayalam', 'Noto+Sans+Bengali', 'Noto+Sans+Gujarati', 'Noto+Sans+Gurmukhi'].map((f) => 'family=' + f).join('&') + '&display=swap'; document.head.appendChild(l); };
  btn.addEventListener('pointerenter', loadFonts, { once: true });
  const open = (on) => { box.style.display = on ? 'flex' : 'none'; if (on) { loadFonts(); if (!log.children.length) say('bot', 'Hi! Ask me about anything in this place — what something is, where to find it, or take me somewhere. You can type, or tap the mic and talk in your language.'); setTimeout(() => inp.focus(), 50); } };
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

  // ---- tools the assistant can use ----
  const TOOLS = [{ functionDeclarations: [
    { name: 'go_to_place', description: 'Walk the visitor to one of the PLACES of this tour: shows the route line on the floor. Use the exact name from PLACES.',
      parameters: { type: 'OBJECT', properties: { name: { type: 'STRING', description: 'place name as listed in PLACES' } }, required: ['name'] } },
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
  function run(name, a) {
    try {
      if (name === 'go_to_place') { const p = findPlace(a.name); if (!p) return { ok: false, error: 'no place called ' + a.name };
        if (p.category === 'help') { openCard(p); act('Opened: ' + p.name); return { ok: true, opened_help_card: p.name }; }
        const ok = routeTo(p.id); act((ok ? 'Route to ' : 'Could not route to ') + p.name); return { ok: !!ok, place: p.name }; }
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

  // ---- what the assistant knows ----
  function system(lang) {
    const c = camState(), near = c && window.nammaPoi ? window.nammaPoi.nearest([c.x, c.y, c.z], 30) : null;
    const places = pois.map((p) => `- ${p.name} (${p.category})${p.note ? ': ' + p.note : ''}${p.card ? ' | help card: ' + p.card.replace(/\s+/g, ' ').slice(0, 240) : ''}`).join('\n') || '- none yet';
    const spots = (o.spots || []).map((s, i) => `${i + 1}. ${s.title}`).join('\n') || 'none';
    const rule = lang && lang !== 'auto' ? `Always reply in ${lang}, in its own script.` : 'Reply in the language of the visitor\'s LATEST message, whatever the place or earlier messages: English if they wrote English, Hindi in Devanagari, Kannada in Kannada script, and so on; Hinglish if they write Hinglish.';   // 30 Nov: an English question got a Hindi answer
    return `You are NAMMA, a friendly guide inside a photoreal 3D tour of a real place that was filmed with a phone. The visitor walks around it in their browser.
Each visitor message comes with a picture of exactly what they see right now (CURRENT VIEW). The first message also has the photos of the filmed SPOTS, in order.
Answer about anything you can see or know from the pictures, not only the listed places: what things are, where they are, how to use them, safety. If you cannot see something, say so; never invent things that are not there.
Keep answers short (1-3 sentences), warm and spoken-style: they may be read aloud. ${rule}
Act with tools when it helps: go_to_place to walk them somewhere, show_spot to show a filmed spot, open_help for a help point, mark_point to pin a thing you see in the CURRENT VIEW (one pin per thing). When the visitor wants to go to or find something that is in PLACES, always use go_to_place, even if it is not in view; never mark_point a thing that is already a place. Say briefly what you did.
PLACES:\n${places}\nSPOTS:\n${spots}\nVISITOR: ${near ? `nearest place is ${near.item.poi ? near.item.poi.name : 'a marked thing'}, about ${near.d.toFixed(1)} m away` : 'position unknown'}.`;
  }

  // ---- the conversation ----
  let hist = [], thumbsTurn = null, busy = false;
  const slim = (h) => { let last = -1; h.forEach((c, i) => { if (c !== thumbsTurn && c.role === 'user' && c.parts.some((p) => p.inlineData)) last = i; });
    return h.map((c, i) => (c === thumbsTurn || i === last || !c.parts.some((p) => p.inlineData)) ? c : { role: c.role, parts: c.parts.map((p) => (p.inlineData ? { text: '[an earlier view]' } : p)) }); };
  async function ask(text, langName, viaVoice, audio) {
    text = String(text || '').trim(); if ((!text && !audio) || busy) return; busy = true; open(true); say('me', text || '(voice message)'); const wait = say('bot', '…'); const mark = hist.length;
    const lang = langI.value !== 'auto' ? langI.value : (langName || 'auto');
    try {
      if (!hist.length) { const th = await thumbs(); if (th.length) { thumbsTurn = { role: 'user', parts: [{ text: 'Photos of the filmed SPOTS, in order from 1:' }, ...th] }; hist.push(thumbsTurn, { role: 'model', parts: [{ text: 'Thanks, I have the spot photos.' }] }); } }
      const img = await capture(), parts = [{ text: (img ? '[CURRENT VIEW attached] ' : '[no view picture available] ') + text }];
      if (img) parts.push({ inlineData: { mimeType: 'image/jpeg', data: img } });
      if (audio) parts.push({ text: '[the visitor\'s question is this voice recording: understand it, then answer in the language they spoke]' }, { inlineData: audio });
      hist.push({ role: 'user', parts }); let reply = '';
      for (let step = 0; step < 5; step++) {
        const res = await (await relay('/chat', { contents: slim(hist), tools: TOOLS, systemInstruction: { parts: [{ text: system(lang) }] } })).json();
        const c = res.candidates && res.candidates[0] && res.candidates[0].content;
        if (!c || !Array.isArray(c.parts)) { reply = res.promptFeedback && res.promptFeedback.blockReason ? 'I can\'t answer that one.' : 'I have no answer for that.'; break; }
        hist.push({ role: 'model', parts: c.parts }); const calls = c.parts.filter((p) => p.functionCall), t = c.parts.map((p) => p.text || '').join('').trim();
        if (t) reply = t; if (!calls.length) break;
        hist.push({ role: 'user', parts: calls.map((p) => ({ functionResponse: { name: p.functionCall.name, response: run(p.functionCall.name, p.functionCall.args || {}) } })) });
      }
      wait.textContent = reply || 'Done.'; if (reply && (speakOn || viaVoice)) speak(reply);
    } catch (e) { hist.length = mark; wait.textContent = 'Sorry, I could not answer: ' + (e.message || e); wait.classList.add('err'); }
    finally { busy = false; log.scrollTop = log.scrollHeight; }
  }
  inp.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) { const t = inp.value; inp.value = ''; ask(t); } });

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
  window.nammaAsk = { ask, open, relay: RELAY };
}
