// NAMMA tour, interface v2 (14 Dec 2026): ui_skin.css + this. It only moves, labels and marks controls that the page already has;
// every click still goes to the same handler (the one control it adds is Settings > Button animations). ?ui=1 keeps the old look. Icons: Lucide (ISC licence), drawn at 20 px, 1.75 stroke.
(() => {
  if (window.__nm2 || new URLSearchParams(location.search).get('ui') === '1') return; window.__nm2 = 1;
  const $ = (s, r) => (r || document).querySelector(s), I = {
    play: '<path d="M7 4.5v15l12-7.5z"/>', pause: '<rect x="6" y="4.5" width="4" height="15" rx="1"/><rect x="14" y="4.5" width="4" height="15" rx="1"/>',
    orbit: '<circle cx="12" cy="12" r="2.5"/><ellipse cx="12" cy="12" rx="9.5" ry="4.5"/>',
    fly: '<path d="M21.5 2.5 11 13"/><path d="M21.5 2.5 15 21.5l-4-8.5-8.5-4z"/>',
    walk: '<circle cx="13" cy="4" r="1.6"/><path d="m8.5 21 2.5-5.5 2.5 2V21"/><path d="m11 15.5 1-6-3.5 2v3"/><path d="m12 9.5 2.5 3H18"/>',
    plan: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 11h7v10M14 3v8h7"/>',
    box: '<path d="M21 8 12 3 3 8v8l9 5 9-5z"/><path d="m3 8 9 5 9-5M12 13v8"/>',
    tour: '<circle cx="6" cy="19" r="2.5"/><path d="M8.5 19h8.5a3.5 3.5 0 0 0 0-7H7a3.5 3.5 0 0 1 0-7h8.5"/><circle cx="18" cy="5" r="2.5"/>',
    ruler: '<path d="M21.3 15.3a2.4 2.4 0 0 1 0 3.4l-2.6 2.6a2.4 2.4 0 0 1-3.4 0L2.7 8.7a2.4 2.4 0 0 1 0-3.4l2.6-2.6a2.4 2.4 0 0 1 3.4 0z"/><path d="m14.5 12.5 2-2M11.5 9.5l2-2M8.5 6.5l2-2M17.5 15.5l2-2"/>',
    gear: '<path d="M20 7h-9M14 17H5"/><circle cx="17" cy="17" r="3"/><circle cx="7" cy="7" r="3"/>',
    help: '<circle cx="12" cy="12" r="9.5"/><path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3"/><path d="M12 17h.01"/>',
    full: '<path d="M8 3H5a2 2 0 0 0-2 2v3M21 8V5a2 2 0 0 0-2-2h-3M3 16v3a2 2 0 0 0 2 2h3M16 21h3a2 2 0 0 0 2-2v-3"/>',
    exit: '<path d="M8 3v3a2 2 0 0 1-2 2H3M21 8h-3a2 2 0 0 1-2-2V3M3 16h3a2 2 0 0 1 2 2v3M16 21v-3a2 2 0 0 1 2-2h3"/>',
    ask: '<path d="M7.9 20A9 9 0 1 0 4 16.1L2 22z"/><path d="M8 10.5h8M8 14h5"/>',
    expand: '<path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"/>',
    down: '<path d="m6 9 6 6 6-6"/>', up: '<path d="m18 15-6-6-6 6"/>', frame: '<path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2"/><circle cx="12" cy="12" r="3"/>',
    reset: '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
    pin: '<path d="M20 10c0 5-5.5 10.2-7.4 11.8a1 1 0 0 1-1.2 0C9.5 20.2 4 15 4 10a8 8 0 0 1 16 0"/><circle cx="12" cy="10" r="3"/>', target: '<circle cx="12" cy="12" r="9"/><path d="M22 12h-4M6 12H2M12 6V2M12 22v-4"/>',
    brush: '<path d="m14.6 17.9-10.7-2.9"/><path d="M18.4 2.6a1 1 0 0 1 3 3L17.4 9.6a1 1 0 0 0 0 1.4l.9.9a2 2 0 0 1 0 2.9l-.9.9-8.3-8.3.9-.9a2 2 0 0 1 2.9 0l.9.9a1 1 0 0 0 1.4 0z"/><path d="M9 8c-1.8 2.7-4 3.5-6.5 4a.5.5 0 0 0-.3.8l7.3 8.9a1 1 0 0 0 1.2.2C12.8 21 16 16.8 16 15"/>',
    eraser: '<path d="m7 21-4.3-4.3a2 2 0 0 1 0-2.8L12.9 3.7a2 2 0 0 1 2.8 0l4.6 4.6a2 2 0 0 1 0 2.8L10.5 21"/><path d="M21 21H7M5 11.6l7.4 7.4"/>',
    check: '<path d="M20 6 9 17l-5-5"/>', save: '<path d="M12 3v12M17 8l-5-5-5 5M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>', load: '<path d="M12 15V3M7 10l5 5 5-5M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>',
    enter: '<path d="m10 17 5-5-5-5M15 12H3M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4"/>', move: '<path d="M12 2v20M2 12h20M15 19l-3 3-3-3M19 9l3 3-3 3M5 9l-3 3 3 3M9 5l3-3 3 3"/>',
    bin: '<path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
    zap: '<path d="M4 14a1 1 0 0 1-.78-1.63l9.9-10.2a.5.5 0 0 1 .86.46l-1.92 6.02A1 1 0 0 0 13 10h7a1 1 0 0 1 .78 1.63l-9.9 10.2a.5.5 0 0 1-.86-.46l1.92-6.02A1 1 0 0 0 11 14z"/>' };
  const svg = (k) => `<svg class="nm2-i" viewBox="0 0 24 24" aria-hidden="true">${I[k]}</svg>`;
  const css = document.getElementById('nm2-css'); if (css) document.body.appendChild(css);   // last in the page: wins over styles the overlays add later
  document.body.classList.add('nm2');
  const when = (test, fn, ms = 250, max = 240) => { let n = 0; const k = setInterval(() => { const v = test(); if (v || ++n > max) { clearInterval(k); if (v) fn(v); } }, ms); };

  // place card: the NAMMA mark (the site's own) and what this is, above the floor plan
  when(() => $('#nm-plan .bar>span:first-child'), (s) => {
    s.innerHTML = '<span class="nm2-brand"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 19V5l8 9V5m0 14 8-9v9"/></svg>NAMMA</span>';
    const exp = $('#nm-exp'); if (exp) exp.innerHTML = svg('expand'); });

  // search: one field with a "/" shortcut; a result says "found by AI" once (pages built before 14 Dec said it twice)
  when(() => $('#nm-hits'), (h) => new MutationObserver(() => h.querySelectorAll('small').forEach((s) => {
    if (/found by AI.*found by AI/.test(s.textContent)) s.innerHTML = s.innerHTML.replace(/ · found by AI(?=[^]*found by AI)/, ''); })).observe(h, { childList: true }));
  when(() => $('#nm-q'), (q) => {
    const k = document.createElement('span'); k.className = 'nm2-kbd'; k.textContent = '/'; k.setAttribute('aria-hidden', 'true'); q.after(k);
    addEventListener('keydown', (e) => { if (e.key !== '/' || e.metaKey || e.ctrlKey || /INPUT|TEXTAREA|SELECT/.test((e.target || {}).tagName || '') || q.offsetParent === null) return;
      e.preventDefault(); e.stopPropagation(); q.focus(); }, true); });
  when(() => $('#nm-askbtn'), (b) => { b.innerHTML = svg('ask') + 'Ask NAMMA'; });
  // the help card names the controls where they are now
  when(() => $('#nm-rows .row'), (r) => { document.querySelectorAll('#nm-rows .keys').forEach((k) => {
    if (/person button/.test(k.textContent)) k.textContent = 'Walk, in the bar below';
    if (/^photo bar or floor plan$/.test(k.textContent.trim())) k.textContent = 'photos above the bar, or the plan'; }); }, 300, 400);
  // the loading screen carries the mark
  { const ld = $('#nm-load'); if (ld && !$('.nm2-loadmark', ld)) ld.insertAdjacentHTML('afterbegin', '<span class="nm2-brand nm2-loadmark"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 19V5l8 9V5m0 14 8-9v9"/></svg>NAMMA</span>'); }

  // the toolbar: the viewer's bar, labelled, with the tour's own tools as one group in it
  when(() => $('.sse-buttonsContainer .sse-orbitCamera'), () => {
    const box = $('.sse-buttonsContainer'), L = [['sse-play', 'Play', 'play'], ['sse-pause', 'Pause', 'pause'], ['sse-orbitCamera', 'Orbit', 'orbit'], ['sse-flyCamera', 'Fly', 'fly'],
      ['sse-fpsCamera', 'Walk', 'walk'], ['sse-settings', 'Settings', 'gear'], ['sse-info', 'Help', 'help'], ['sse-enterFullscreen', 'Full screen', 'full'], ['sse-exitFullscreen', 'Exit', 'exit']];
    L.forEach(([c, l, ic]) => { const b = box.querySelector('.' + c); if (!b) return; b.dataset.l = l; b.setAttribute('aria-label', l); b.insertAdjacentHTML('afterbegin', svg(ic)); });
    const g = document.createElement('div'); g.className = 'sse-buttonGroup nm2-tools'; g.setAttribute('role', 'group'); g.setAttribute('aria-label', 'Tools');
    const mk = (k, l, ic, fn) => { const b = document.createElement('button'); b.className = 'nm2-b'; b.dataset.k = k; b.dataset.l = l; b.title = l; b.setAttribute('aria-label', l); b.innerHTML = svg(ic);
      b.onclick = (e) => { e.stopPropagation(); fn(); }; g.appendChild(b); return b; };
    mk('plan', 'Floor plan', 'plan', () => { const x = $('#nm-exp'); if (x) x.click(); });
    const ov = mk('overview', 'Overview', 'box', () => { const x = $('#nm-ovw'); if (x) x.click(); });
    const tour = mk('tour', 'Guided tour', 'tour', () => { const G = window.nammaGuide, out = $('#nm-ovback'); if (out && out.getClientRects().length) out.click();   // from the overview: go back inside first
      if (G) (G.begin || G.start)(); });
    const ms = $('#nm-ms'); if (ms) { ms.className = 'nm-btn'; ms.dataset.l = 'Measure'; ms.insertAdjacentHTML('afterbegin', svg('ruler')); ms.classList.add('nm2-b'); g.appendChild(ms); }
    // 16 Dec, owner: the high-frame-rate mode of the first tours as a button again (the page's nammaFast: half resolution, live)
    const fast = mk('fast', 'Fast', 'zap', () => { const F = window.nammaFast; if (F) { F.toggle(); sync(); } });
    const cams = box.querySelector('.sse-orbitCamera').parentElement; cams.after(g); cams.classList.add('nm2-segs'); slide(cams, '.sse-controlButton.sse-active');
    const sync = () => { const o = $('#nm-ovw'); ov.hidden = !o || o.style.display === 'none'; tour.hidden = !window.nammaGuide;
      { const F = window.nammaFast, on = !!(F && F.on()); fast.hidden = !F; fast.classList.toggle('on', on); fast.setAttribute('aria-pressed', on ? 'true' : 'false'); fast.title = on ? 'Fast mode is on: tap for full sharpness' : 'Fast mode: highest frame rate'; }
      if (ms) { const on = ms.classList.contains('on'); ms.classList.add('nm2-b'); ms.dataset.l = on ? 'Done' : 'Measure'; }
      document.body.style.setProperty('--nm2w', box.getBoundingClientRect().width + 'px'); };
    sync(); setInterval(sync, 400); });

  // spots: the photo of the spot you are standing at is outlined
  fetch('./overlay.json').then((r) => r.json()).then((o) => { const sp = o.spots || []; if (!sp.length) return;
    setInterval(() => { const a = window.app, c = a && a.root && a.root.findComponents('camera')[0], bs = document.querySelectorAll('#nm-strip button'); if (!c || !bs.length) return;
      const p = c.entity.getPosition(); let at = -1, bd = 0.35; sp.forEach((s, i) => { const d = Math.hypot(s.x - p.x, s.z - p.z); if (d < bd) { bd = d; at = i; } });
      bs.forEach((b, i) => b.classList.toggle('nm2-at', i === at)); }, 300); }).catch(() => {});

  // button feedback: body.nm2-fx lets buttons move (ui_skin.css). On unless the device asks for reduced motion; the visitor's own
  // choice in Settings > Button animations wins over both and is kept on this device.
  const FX = 'nammaButtonFx', calm = matchMedia('(prefers-reduced-motion: reduce)');
  let pick = null; try { pick = localStorage.getItem(FX); } catch (e) {}
  const fx = () => (pick === null ? !calm.matches : pick === '1');
  const paint = () => { document.body.classList.toggle('nm2-fx', fx()); const t = $('#nm-fxrow .sse-toggleSwitch'), a = $('#nm-afx'); if (t) t.classList.toggle('sse-active', fx()); if (a) a.checked = fx(); };
  const setFx = (on) => { pick = on ? '1' : '0'; try { localStorage.setItem(FX, pick); } catch (e) {} paint(); };
  paint(); calm.addEventListener('change', paint);

  // a quick tap is over before :active can be seen: the pressed look stays for at least 120 ms
  addEventListener('pointerdown', (e) => { const b = e.target.closest && e.target.closest('button'); if (!b || !fx()) return;
    const t0 = performance.now(), up = () => { removeEventListener('pointerup', up, true); removeEventListener('pointercancel', up, true);
      setTimeout(() => b.classList.remove('nm2-press'), Math.max(0, 120 - (performance.now() - t0))); };
    b.classList.add('nm2-press'); addEventListener('pointerup', up, true); addEventListener('pointercancel', up, true); }, true);

  // one marker that slides to the chosen button of a group (it follows the page's own "selected" class)
  function slide(row, sel) {
    if ($('.nm2-seg', row)) return;
    const m = document.createElement('i'); m.className = 'nm2-seg'; m.setAttribute('aria-hidden', 'true'); row.prepend(m);
    const put = () => { const b = $(sel, row), seen = b && b.offsetWidth > 0;
      if (!seen) { m.classList.remove('in'); return; }
      Object.assign(m.style, { transform: `translate(${b.offsetLeft}px,${b.offsetTop}px)`, width: b.offsetWidth + 'px', height: b.offsetHeight + 'px' });
      if (!m.classList.contains('in')) { void m.offsetWidth; m.classList.add('in'); } };   // the first time it is simply there, it does not fly in
    new MutationObserver((l) => { if (l.some((x) => x.target !== m)) put(); }).observe(row, { subtree: true, attributes: true, attributeFilter: ['class'] });
    new ResizeObserver(put).observe(row); put(); }

  // the settings panel: the switch for button motion, sliding choices, line icons, and switches that work from the keyboard
  when(() => $('.sse-settingsPanel .sse-annotationsRow') && $('#nm-eyegrp') && $('.sse-settingsPanel'), (P) => {
    const ann = $('.sse-annotationsRow', P), r = document.createElement('div'); r.className = 'sse-settingsRow'; r.id = 'nm-fxrow'; r.title = 'Buttons move when you point at them or press them';
    r.innerHTML = '<div>Button animations</div><div class="sse-toggleSwitch"><div class="sse-toggleTrack"><div class="sse-toggleThumb"></div></div></div>';
    r.onclick = () => setFx(!fx());
    ann.before(r); paint();
    const icon = (b, k, t) => { if (b && !$('svg', b)) b.innerHTML = svg(k) + `<span>${t || b.textContent.trim()}</span>`; };
    icon($('#nm-down'), 'down', 'Lower'); icon($('#nm-up'), 'up', 'Higher'); icon($('.sse-frame', P), 'frame'); icon($('.sse-reset', P), 'reset');
    const dress = () => { const av = $('#nm-avgrp', P), qg = $('#nm-qgrp', P); if (av && qg && av.previousElementSibling !== qg) qg.after(av);   // it lands last when it loads before the quality row
      P.querySelectorAll('.nm-qrow').forEach((q) => slide(q, 'button.nm-on'));
      P.querySelectorAll('.nm-qrow button').forEach((b) => { const v = String(b.classList.contains('nm-on')); if (b.getAttribute('aria-pressed') !== v) b.setAttribute('aria-pressed', v); });
      P.querySelectorAll('.sse-toggleSwitch').forEach((t) => {
        const v = String(t.classList.contains('sse-active')); if (t.getAttribute('aria-checked') !== v) t.setAttribute('aria-checked', v);
        if (t.tabIndex === 0) return; t.tabIndex = 0; t.setAttribute('role', 'switch'); t.setAttribute('aria-label', t.previousElementSibling.textContent.trim());
        t.addEventListener('keydown', (e) => { if (e.key !== ' ' && e.key !== 'Enter') return; e.preventDefault(); e.stopPropagation(); if (!e.repeat) { t.click(); setTimeout(() => t.focus({ preventScroll: true })); } }); }); };
    dress(); new MutationObserver(dress).observe(P, { subtree: true, childList: true, attributes: true, attributeFilter: ['class'] });
    // the number a button changed lights up for a moment, so the eye finds it
    let hit = 0; P.addEventListener('click', () => { hit = Date.now(); }, true);
    P.querySelectorAll('#nm-hv,#nm-qv,#nm-avv,#nm-fcv,.sse-qualityValue').forEach((v) => { let was = v.textContent;
      new MutationObserver(() => { if (v.textContent === was) return; was = v.textContent;
        if (fx() && Date.now() - hit < 600) v.animate([{ color: '#e8a96b' }, { color: '#e8a96b', offset: 0.4 }, { color: getComputedStyle(v).color }], { duration: 700, easing: 'ease-out' }); })
        .observe(v, { childList: true, characterData: true, subtree: true }); });
    const rs = $('.sse-reset', P); if (rs) rs.addEventListener('click', () => { const i = $('svg', rs); if (fx() && i) i.animate([{ transform: 'rotate(0)' }, { transform: 'rotate(-360deg)' }], { duration: 420, easing: 'cubic-bezier(.23,1,.32,1)' }); });
  }, 300, 400);

  // the admin panel (?admin=1): icons, the sliding marker for the brush size, and the same switch for button motion
  when(() => $('#nm-admin #nm-ast'), () => {
    const A = $('#nm-admin'), mask = (k) => `url("data:image/svg+xml,${encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='#000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'>${I[k]}</svg>`).replace(/'/g, '%27')}")`;
    Object.entries({ atap: 'pin', actr: 'target', afix: 'brush', aerase: 'eraser', apdone: 'check', amove: 'move', atest: 'tour', adel: 'bin', aedit: 'box', aaccx: 'reset', apub: 'save', adl: 'load', ain: 'enter' })
      .forEach(([id, k]) => { const b = $('#nm-' + id); if (b) { b.classList.add('nm2-ic'); b.style.setProperty('--ic', mask(k)); } });
    const g = $('[aria-label="Brush size"]', A); if (g) { g.classList.add('nm2-group'); slide(g, '.nm-pill.on'); }
    const s = document.createElement('div'); s.className = 'sec'; s.innerHTML = '<label title="Buttons move when you point at them or press them"><input type="checkbox" id="nm-afx" role="switch">Button animations</label>';
    s.querySelector('input').onchange = (e) => setFx(e.target.checked); A.appendChild(s); paint();
    const c = $('#nm-acol'); if (c) c.setAttribute('role', 'switch');
  }, 300, 40);
})();
