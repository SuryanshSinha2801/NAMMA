// What is switched ON in a tour page. Run:  node scripts/site_look/cdp.mjs <tour url> --wait loaded --run scripts/site_look/features.js
// Written 10 Dec after new copies went out without the assistant, voice, places and help cards and nobody noticed until the
// owner opened one. Run it on every new copy and compare with the team's reference tour before handing a link over.
const sleep = (ms) => new Promise((r) => setTimeout(r, ms)); let n = 0;
while (!(window.viewer && window.viewer.state.loaded) && n++ < 200) await sleep(150);
const b = [...document.querySelectorAll('button')].find((x) => /Start exploring/.test(x.textContent)); const welcome = !!b; if (b) b.click(); await sleep(600);
const has = (s) => !!document.querySelector(s), j = async (f) => { try { const r = await fetch('./' + f, { cache: 'no-store' }); return r.ok ? await r.json() : null; } catch (e) { return null; } };
const pois = await j('pois.json'), agent = await j('agent.json'), nav = await j('nav.json'), set = await j('settings.json'), tour = await j('tour.json');
const P = (pois && pois.pois) || [], box = document.getElementById('nm-agent');
let relay = null; if (agent && agent.url) { try { const h = await (await fetch(agent.url + '/health')).json(); relay = h.ok && h.gemini ? `ok, ${h.used_today}/${h.per_day} used today` : 'answers, but no key'; } catch (e) { relay = 'not reachable from this page'; } }
return {
  'welcome card': welcome, 'search box': has('#nm-q'), 'floor plan': has('#nm-plan'), 'photo spots': ((set && set.annotations) || []).filter((a) => /^Spot /.test(a.title || '')).length,
  'places (pois.json)': P.filter((p) => p.category !== 'help').length, 'help cards': P.filter((p) => p.category === 'help').length,
  'route grid (nav.json)': nav ? `${nav.walkable} cells of ${nav.cell} m` : false, 'avoid-steps switch': has('#nm-rsf'),
  'assistant (Ask NAMMA)': has('#nm-askbtn'), 'assistant relay': relay, 'voice: microphone button': !!(box && box.querySelector('.mic')), 'voice: speak answers': !!(box && box.querySelector('[data-k=spk]')),
  'languages': box && box.querySelector('select') ? box.querySelector('select').options.length : 0, 'speech recognition in this browser': !!(window.SpeechRecognition || window.webkitSpeechRecognition),
  'ruler': has('#nm-ms'), 'taped scale': pois && pois.scale ? pois.scale.k : false, 'about this 3D model': has('#nm-twind') || has('#nm-twin'),
  'AR page (ar.html)': await fetch('./ar.html', { method: 'HEAD' }).then((r) => r.ok).catch(() => false), 'picture quality': window.nammaQuality || null,
  'model': window.nammaModel || null, 'streamed levels': await fetch('./lod/lod-meta.json', { method: 'HEAD' }).then((r) => r.ok).catch(() => false),
  'walk collision': await fetch('./collision.glb', { method: 'HEAD' }).then((r) => r.ok).catch(() => false),
};
