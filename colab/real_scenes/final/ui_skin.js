// NAMMA tour, interface v2 (14 Dec 2026): ui_skin.css + this. It only moves, labels and marks controls that the page already has;
// every click still goes to the same handler. ?ui=1 keeps the old look. Icons: Lucide (ISC licence), drawn at 20 px, 1.75 stroke.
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
    expand: '<path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"/>' };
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
    const tour = mk('tour', 'Guided tour', 'tour', () => { const G = window.nammaGuide; if (G) (G.begin || G.start)(); });
    const ms = $('#nm-ms'); if (ms) { ms.className = 'nm-btn'; ms.dataset.l = 'Measure'; ms.insertAdjacentHTML('afterbegin', svg('ruler')); ms.classList.add('nm2-b'); g.appendChild(ms); }
    const cams = box.querySelector('.sse-orbitCamera').parentElement; cams.after(g);
    const sync = () => { const o = $('#nm-ovw'); ov.hidden = !o || o.style.display === 'none'; tour.hidden = !window.nammaGuide;
      if (ms) { const on = ms.classList.contains('on'); ms.classList.add('nm2-b'); ms.dataset.l = on ? 'Done' : 'Measure'; }
      document.body.style.setProperty('--nm2w', box.getBoundingClientRect().width + 'px'); };
    sync(); setInterval(sync, 400); });

  // spots: the photo of the spot you are standing at is outlined
  fetch('./overlay.json').then((r) => r.json()).then((o) => { const sp = o.spots || []; if (!sp.length) return;
    setInterval(() => { const a = window.app, c = a && a.root && a.root.findComponents('camera')[0], bs = document.querySelectorAll('#nm-strip button'); if (!c || !bs.length) return;
      const p = c.entity.getPosition(); let at = -1, bd = 0.35; sp.forEach((s, i) => { const d = Math.hypot(s.x - p.x, s.z - p.z); if (d < bd) { bd = d; at = i; } });
      bs.forEach((b, i) => b.classList.toggle('nm2-at', i === at)); }, 300); }).catch(() => {});
})();
