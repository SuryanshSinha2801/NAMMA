// Drive a real Chrome from the command line and look at a page: no Playwright, no install. Node >= 22 (its own WebSocket and
// fetch) and the Chrome that is on the machine, started headless with a throw-away profile (10 Dec: the browser tools were not
// reachable, and every tour check so far depended on a GitHub runner with software rendering; this uses the laptop's own GPU).
//
//   node scripts/site_look/cdp.mjs <url> [--mobile] [--net 4g|3g] [--wait loaded|show|none] [--run file.js] [--shot out.jpg]
//        [--size 1280x800] [--timeout 90]
//   --mobile   a 390 x 844 phone screen, touch, an Android Chrome user agent
//   --net      4g = 9 Mbit/s down, 170 ms; 3g = 1.6 Mbit/s, 300 ms (Chrome's own presets, about)
//   --wait     what "ready" means: the tour's viewer reports loaded (default), the 3D view is shown, or nothing
//   --run      a JS file evaluated in the page when ready (an async function body; its return value is printed as JSON)
//   --shot     a JPEG of the page after --run
// Prints one JSON line: times in ms from the start of navigation (first_picture = the 3D view became visible, loaded = the
// viewer says everything is in), the page's quality level and model, the canvas size, the GPU, console errors, the result.
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const argv = process.argv.slice(2), url = argv[0];
const opt = (k, d) => { const i = argv.indexOf('--' + k); return i > 0 ? (argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[i + 1] : true) : d; };
const CHROME = process.env.CHROME || ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/usr/bin/google-chrome', '/usr/bin/chromium-browser', '/usr/bin/chromium'].find((p) => fs.existsSync(p));
if (!url || !CHROME) { console.error(!url ? 'usage: node cdp.mjs <url> [options]' : 'no Chrome found (set CHROME=/path/to/chrome)'); process.exit(2); }
const [W, H] = String(opt('size', '1280x800')).split('x').map(Number), mobile = !!opt('mobile'), timeout = +opt('timeout', 90) * 1000;
const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'namma-chrome-')), port = 9300 + Math.floor(Math.random() * 600);
const chrome = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, '--no-first-run', '--no-default-browser-check',
  '--disable-extensions', '--hide-scrollbars', '--mute-audio', '--ignore-gpu-blocklist', `--window-size=${W},${H}`, 'about:blank'], { stdio: 'ignore' });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let ws, id = 0; const waits = new Map(), errors = [];
const send = (method, params = {}) => new Promise((r) => { const i = ++id; waits.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async (expr) => { const r = await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true });
  if (r.result && r.result.exceptionDetails) throw new Error((r.result.exceptionDetails.exception || {}).description || r.result.exceptionDetails.text);
  return r.result && r.result.result ? r.result.result.value : undefined; };
let code = 0;
try {
  let tab; for (let i = 0; i < 60 && !tab; i++) { await sleep(200); try { tab = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find((t) => t.type === 'page'); } catch (e) {} }
  if (!tab) throw new Error('Chrome did not start');
  ws = new WebSocket(tab.webSocketDebuggerUrl); await new Promise((r, j) => { ws.onopen = r; ws.onerror = () => j(new Error('no DevTools connection')); });
  ws.onmessage = (m) => { const d = JSON.parse(m.data);
    if (d.id && waits.has(d.id)) { waits.get(d.id)(d); waits.delete(d.id); }
    else if (d.method === 'Runtime.exceptionThrown') errors.push(String((d.params.exceptionDetails.exception || {}).description || d.params.exceptionDetails.text).slice(0, 200));
    else if (d.method === 'Runtime.consoleAPICalled' && d.params.type === 'error') errors.push(d.params.args.map((a) => a.value || a.description || '').join(' ').slice(0, 200)); };
  await send('Page.enable'); await send('Runtime.enable'); await send('Network.enable');
  if (mobile) { await send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 2, mobile: true }); await send('Emulation.setTouchEmulationEnabled', { enabled: true });
    await send('Emulation.setUserAgentOverride', { userAgent: 'Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36', platform: 'Android' }); }
  else await send('Emulation.setDeviceMetricsOverride', { width: W, height: H, deviceScaleFactor: 1, mobile: false });
  const net = { '4g': [9e6 / 8, 9e6 / 8 / 6, 170], '3g': [1.6e6 / 8, 0.75e6 / 8, 300] }[opt('net', '')];
  if (net) await send('Network.emulateNetworkConditions', { offline: false, downloadThroughput: net[0], uploadThroughput: net[1], latency: net[2] });
  const t0 = Date.now(), want = opt('wait', 'loaded'); await send('Page.navigate', { url });
  let first = null, loaded = null;
  while (Date.now() - t0 < timeout) { await sleep(200); let j = {};
    try { j = JSON.parse(await ev(`JSON.stringify({show: !!(document.body && document.body.classList.contains('namma-show')), loaded: !!(window.viewer && window.viewer.state && window.viewer.state.loaded), ready: document.readyState})`)); } catch (e) {}
    if (j.show && first == null) first = Date.now() - t0; if (j.loaded && loaded == null) loaded = Date.now() - t0;
    if (want === 'none' ? j.ready === 'complete' : want === 'show' ? first != null : loaded != null && first != null) break; }
  let result; const run = opt('run');
  if (run) result = await ev(`(async () => { ${fs.readFileSync(run, 'utf8')} })()`);
  const info = JSON.parse(await ev(`JSON.stringify({quality: window.nammaQuality || null, model: window.nammaModel || null, canvas: [...document.querySelectorAll('canvas')].map((c) => [c.width, c.height]).pop() || null,
    gpu: (() => { try { const c = document.createElement('canvas').getContext('webgl2'), e = c.getExtension('WEBGL_debug_renderer_info'); return c.getParameter(e.UNMASKED_RENDERER_WEBGL); } catch (e) { return null; } })(), title: document.title})`));
  const shot = opt('shot');
  if (shot) { const s = await send('Page.captureScreenshot', { format: 'jpeg', quality: 72 }); fs.writeFileSync(shot, Buffer.from(s.result.data, 'base64')); }
  console.log(JSON.stringify({ first_picture_ms: first, loaded_ms: loaded, mobile, net: opt('net', null), ...info, errors: errors.slice(0, 6), result: result === undefined ? null : result, shot: shot || null }));
} catch (e) { console.log(JSON.stringify({ error: String(e && e.message || e).slice(0, 400), errors })); code = 1;
} finally { try { ws && ws.close(); } catch (e) {} chrome.kill('SIGKILL'); await sleep(300); try { fs.rmSync(profile, { recursive: true, force: true }); } catch (e) {} process.exit(code); }
