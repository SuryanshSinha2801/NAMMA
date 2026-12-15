// NAMMA recorder for iPhone (home-screen web app). The Android app's guided recorder (RecordActivity + CameraRig,
// branch claude/wonderful-cori-i3fn41) rebuilt on what iOS Safari lets a web page do: checklist -> LOCK on the brightest
// wall -> REC with the same passes, spoken cues and on-screen rules -> the same video check -> save to Photos / Files or
// send to the NAMMA owner, with the same meta.json. Everything a web page cannot do on iPhone is shown, never hidden.
import * as Guide from './guide.js';

const NQ = self.NQ;
const $ = (id) => document.getElementById(id);
const TEST = new URLSearchParams(location.search).has('test');      // laptop check: a moving test picture instead of the camera

// ---------------------------------------------------------------- settings and presets
const PRESETS = {
  best: { label: 'NAMMA best (as the Android app)', res: '4k', fps: 30, codec: 'auto', mbps: 'auto' },
  small: { label: 'Smaller files: 1080p (slow uploads)', res: '1080p', fps: 30, codec: 'auto', mbps: 'auto' },
};
const RES = { '4k': [3840, 2160], '1080p': [1920, 1080], '720p': [1280, 720] };
const AUTO_MBPS = { '4k': 60, '1080p': 24, '720p': 12 };
const DEFAULTS = { preset: 'best', lens: 'auto', ...PRESETS.best, voice: true, grid: false, zoom: null, torch: false, ev: null, temp: null, iso: null, shutter: null, focus: null };
const load = (k, d) => { try { return { ...d, ...JSON.parse(localStorage.getItem(k) || '{}') }; } catch { return { ...d }; } };
let S = load('namma-ios-settings', DEFAULTS);
let userPresets = load('namma-ios-presets', {});
const saveSettings = () => localStorage.setItem('namma-ios-settings', JSON.stringify(S));

// ---------------------------------------------------------------- state
let stream = null, track = null, caps = {}, lenses = [], lensLabel = '', camReady = false, triedWidest = false;
let locked = false, lockState = { exposure: false, wb: false, focus: false }, exposureWords = '';
let recorder = null, recording = false, mime = '', codecName = '', bitrate = 0;
let job = '', chunkNo = 0, startedAt = 0, pass = 0, room = 1, passLog = [], lastCueAt = 0;
let coach = new NQ.Coach(), turnSince = 0, elevation = NaN, lastMotion = 0, busy = false, wakeLock = null;
let pendingWrites = [];
const worker = new Worker('check-worker.js');
const fw = 480, fh = 270;                                          // preview samples: 1/4 of 1920x1080, as on Android
const canvas = document.createElement('canvas'); canvas.width = fw; canvas.height = fh;
const ctx = canvas.getContext('2d', { willReadFrequently: true });

// ---------------------------------------------------------------- storage: every second of video goes to IndexedDB at once
// (a 10 minute 4K take is several GB: it cannot sit in memory, and a Safari reload must not lose it)
let dbp = null;
function db() {
  if (!dbp) dbp = new Promise((ok, no) => {
    const r = indexedDB.open('namma-ios-rec', 1);
    r.onupgradeneeded = () => { r.result.createObjectStore('chunks', { keyPath: ['job', 'i'] }); r.result.createObjectStore('takes', { keyPath: 'job' }); };
    r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error);
  });
  return dbp;
}
async function tx(store, mode, fn) {
  const d = await db();
  return new Promise((ok, no) => { const t = d.transaction(store, mode); const r = fn(t.objectStore(store)); t.oncomplete = () => ok(r && r.result); t.onerror = () => no(t.error); t.onabort = () => no(t.error); });
}
const putChunk = (j, i, blob) => tx('chunks', 'readwrite', (s) => s.put({ job: j, i, blob }));
const putTake = (take) => tx('takes', 'readwrite', (s) => s.put(take));
const allTakes = () => tx('takes', 'readonly', (s) => s.getAll());
async function takeBlob(j, type) {
  const rows = await tx('chunks', 'readonly', (s) => s.getAll(IDBKeyRange.bound([j, 0], [j, Infinity])));
  rows.sort((a, b) => a.i - b.i);
  return new Blob(rows.map((r) => r.blob), { type: type || 'video/mp4' });
}
async function deleteTake(j) {
  await tx('chunks', 'readwrite', (s) => s.delete(IDBKeyRange.bound([j, 0], [j, Infinity])));
  await tx('takes', 'readwrite', (s) => s.delete(j));
}

// ---------------------------------------------------------------- talking to the user (Android: cue banner, TTS, vibration)
function say(text, speak, warn = true, show = true) {
  if (show) { const c = $('cue'); c.textContent = text; c.dataset.warn = warn ? 'yes' : 'no'; c.hidden = false; lastCueAt = performance.now(); }
  if (speak && S.voice && 'speechSynthesis' in window) {
    speechSynthesis.cancel(); const u = new SpeechSynthesisUtterance(text); u.lang = 'en-GB'; speechSynthesis.speak(u);
  }
  if (warn && speak) {
    if (navigator.vibrate) navigator.vibrate(120);
    else { document.body.classList.remove('flash'); void document.body.offsetWidth; document.body.classList.add('flash'); }  // iPhone: no vibration API, so the frame flashes red
  }
}
setInterval(() => { if (performance.now() - lastCueAt > 2500) $('cue').hidden = true; }, 500);

// ---------------------------------------------------------------- camera
function testStream() {
  const c = document.createElement('canvas'); c.width = 1920; c.height = 1080; const g = c.getContext('2d'); let k = 0;
  setInterval(() => {
    k++; g.fillStyle = '#334'; g.fillRect(0, 0, 1920, 1080);
    for (let i = 0; i < 60; i++) { g.fillStyle = `hsl(${(i * 37) % 360} 60% ${30 + (i * 13) % 50}%)`; g.fillRect((i * 173 + k * 6) % 1920, (i * 97) % 1000, 120, 80); }
    g.fillStyle = '#fff'; g.font = '60px sans-serif'; g.fillText('NAMMA test picture ' + k, 60, 1000);
  }, 33);
  return c.captureStream(30);
}

async function openCamera() {
  if (camReady) return;
  if (!TEST && !(navigator.mediaDevices && navigator.mediaDevices.getUserMedia)) { say(window.isSecureContext ? 'This browser has no camera access' : 'Open this page over https://', false); return; }
  camReady = true;
  closeCamera(false);
  const [w, h] = RES[S.res] || RES['4k'];
  const lens = S.lens !== 'auto' ? S.lens : (lenses.find((l) => l.widest)?.deviceId || null);
  const video = { width: { ideal: w }, height: { ideal: h }, frameRate: { ideal: S.fps } };
  if (lens) video.deviceId = { exact: lens }; else video.facingMode = { ideal: 'environment' };
  try {
    stream = TEST ? testStream() : await navigator.mediaDevices.getUserMedia({ audio: false, video });
  } catch (e) {
    camReady = false;
    if (lens && e.name === 'OverconstrainedError') { S.lens = 'auto'; lenses = []; return openCamera(); }
    say(e.name === 'NotAllowedError' ? 'The camera permission is needed: Settings > Safari > Camera > Allow, then reload' : `Camera: ${e.message || e.name}`, false); return;
  }
  track = stream.getVideoTracks()[0];
  $('video').srcObject = stream; $('video').play().catch(() => {});
  caps = (track.getCapabilities && track.getCapabilities()) || {};
  await listLenses();
  // the widest back lens, as on Android: iOS names it "Back Ultra Wide Camera" (0.5x); reopen on it once
  if (S.lens === 'auto' && !triedWidest && !TEST) {
    triedWidest = true; const wide = lenses.find((l) => l.widest);
    if (wide && wide.deviceId !== track.getSettings().deviceId) { camReady = false; return openCamera(); }
  }
  await applyPro();
  pickCodec(); showInfo(); renderPro();
}

function closeCamera(resetReady = true) {
  if (stream) stream.getTracks().forEach((t) => t.stop());
  stream = null; track = null; if (resetReady) camReady = false;
}

async function listLenses() {
  if (TEST) { lenses = [{ deviceId: 'test', label: 'Test picture', widest: true }]; lensLabel = 'test picture'; return; }
  const all = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === 'videoinput');
  const back = all.filter((d) => !/front|facetime|user/i.test(d.label));
  const rank = (l) => (/ultra ?wide/i.test(l) ? 0 : /triple/i.test(l) ? 1 : /dual wide/i.test(l) ? 2 : /dual/i.test(l) ? 3 : /tele/i.test(l) ? 9 : 5);
  lenses = back.map((d) => ({ deviceId: d.deviceId, label: d.label || 'Back camera', widest: false, rank: rank(d.label) })).sort((a, b) => a.rank - b.rank);
  if (lenses.length && lenses[0].rank === 0) lenses[0].widest = true;
  const cur = track?.getSettings().deviceId;
  const l = lenses.find((x) => x.deviceId === cur);
  lensLabel = l ? (l.rank === 0 ? 'ultra-wide (0.5x)' : l.label) : 'back camera';
}

function pickCodec() {
  const choices = codecChoices();
  const want = S.codec === 'auto' ? choices.find((c) => c.ok) : choices.find((c) => c.id === S.codec && c.ok) || choices.find((c) => c.ok);
  mime = want ? want.mime : ''; codecName = want ? want.name : 'none';
  bitrate = 1e6 * (S.mbps === 'auto' ? AUTO_MBPS[S.res] || 24 : Number(S.mbps));
}

function codecChoices() {
  const ok = (m) => typeof MediaRecorder !== 'undefined' && MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(m);
  const first = (list) => list.find(ok) || null;
  // HEVC first (half the storage of H.264 at the same quality, as on Android); iOS 18.4+ records it
  const hevc = first(['video/mp4;codecs=hvc1', 'video/mp4;codecs="hvc1.1.6.L153.B0"', 'video/mp4;codecs=hev1']);
  const avc = first(['video/mp4;codecs=avc1', 'video/mp4;codecs="avc1.640033"', 'video/mp4']);
  const webm = first(['video/webm;codecs=vp9', 'video/webm']);
  return [
    { id: 'hevc', name: 'HEVC', mime: hevc, ok: !!hevc },
    { id: 'h264', name: 'H.264', mime: avc, ok: !!avc },
    { id: 'webm', name: 'VP9 WebM (not for the pipeline)', mime: webm, ok: !!webm && !avc },
  ];
}

function showInfo() {
  const s = track?.getSettings() || {};
  const size = s.width && s.height ? `${Math.max(s.width, s.height)}x${Math.min(s.width, s.height)}` : '?';
  $('info').textContent = `${lensLabel} · ${size} ${codecName} ${Math.round(bitrate / 1e6)} Mbps · ${Math.round(s.frameRate || S.fps)} fps · stabilisation: iPhone decides`;
}

// pro settings that live on the track (zoom, torch, colour temperature, exposure compensation, ISO, shutter, focus distance)
async function applyPro() {
  if (!track || !track.applyConstraints) return;
  const one = async (c) => { try { await track.applyConstraints({ advanced: [c] }); return true; } catch { return false; } };
  if (caps.zoom && S.zoom != null) await one({ zoom: S.zoom });
  if ('torch' in caps) await one({ torch: !!S.torch });
  if (caps.exposureCompensation && S.ev != null) await one({ exposureCompensation: S.ev });
  if (caps.colorTemperature && S.temp != null) await one({ whiteBalanceMode: 'manual', colorTemperature: S.temp });
  if (caps.iso && S.iso != null) await one({ exposureMode: 'manual', iso: S.iso });
  if (caps.exposureTime && S.shutter != null) await one({ exposureMode: 'manual', exposureTime: S.shutter });
  if (caps.focusDistance && S.focus != null) await one({ focusMode: 'manual', focusDistance: S.focus });
}

// ---------------------------------------------------------------- LOCK (Android: AE/AWB lock, focus held at its distance, 1/500 s shutter)
const modes = (k) => (Array.isArray(caps[k]) ? caps[k] : []);
async function setMode(key, want) {
  const list = modes(key); const m = want.find((x) => list.includes(x));
  if (!m) return false;
  try { await track.applyConstraints({ advanced: [{ [key]: m }] }); } catch { return false; }
  const now = track.getSettings()[key];
  return now === undefined ? true : now === m;
}

async function toggleLock() {
  if (recording) { say('The lock stays on while recording', false); return; }
  if (!track) { say('The camera is not open yet', false); return; }
  if (!locked) {
    lockState = {
      wb: await setMode('whiteBalanceMode', ['manual', 'single-shot']),
      exposure: await setMode('exposureMode', ['manual', 'single-shot']),
      focus: await setMode('focusMode', ['manual', 'single-shot']),
    };
    locked = true;
  } else {
    await setMode('whiteBalanceMode', ['continuous']); await setMode('exposureMode', ['continuous']); await setMode('focusMode', ['continuous']);
    lockState = { exposure: false, wb: false, focus: false }; locked = false;
  }
  const s = track.getSettings();
  exposureWords = [s.exposureTime ? `1/${Math.round(1e4 / s.exposureTime)} s` : '', s.iso ? `ISO ${s.iso}` : ''].filter(Boolean).join(', ');
  $('lock').textContent = locked ? 'UNLOCK' : 'LOCK';
  $('rec').disabled = !locked;
  if (locked) {
    const part = (ok, what) => `${what} ${ok ? 'locked' : 'automatic'}`;
    const missing = ['exposure', 'wb', 'focus'].filter((k) => !lockState[k]);
    $('tip').textContent = `Locked: ${part(lockState.exposure, 'exposure')}, ${part(lockState.wb, 'colour')}, ${part(lockState.focus, 'focus')}` +
      (exposureWords ? ` (${exposureWords})` : '') +
      (missing.length ? '. This iPhone does not let a web app lock what says automatic, so keep the lights the same.' : '.') +
      ' A fixed 1/500 s shutter needs the native app. Go to the entrance, then tap REC.';
    say('Locked. Go to the entrance, then tap record.', true, false);
  } else $('tip').textContent = Guide.LOCK;
  renderPro();
}

// ---------------------------------------------------------------- motion sensors (Android: gyroscope, gravity, step counter)
function onMotion(e) {
  if (!recording) return;
  const r = e.rotationRate; if (!r || r.alpha == null) return;
  const t = performance.now(); const deg = Math.hypot(r.alpha || 0, r.beta || 0, r.gamma || 0);          // deg/s
  if (lastMotion > 0) turnSince += deg * (t - lastMotion) / 1000;
  lastMotion = t; const c = coach.gyroDeg(t, deg); if (c) say(NQ.CUE[c], true, true);
}
function onOrientation(e) {
  if (!recording || e.beta == null) return;
  elevation = NQ.elevationFromOrientation(e.beta, e.gamma);
  const c = coach.elevation(performance.now(), elevation); if (c) say(NQ.CUE[c], true, true);
}
async function askMotion() {
  // iOS asks once, from a tap
  try { if (typeof DeviceMotionEvent !== 'undefined' && DeviceMotionEvent.requestPermission) await DeviceMotionEvent.requestPermission(); } catch {}
  try { if (typeof DeviceOrientationEvent !== 'undefined' && DeviceOrientationEvent.requestPermission) await DeviceOrientationEvent.requestPermission(); } catch {}
  addEventListener('devicemotion', onMotion); addEventListener('deviceorientation', onOrientation);
}

// ---------------------------------------------------------------- recording
const pad = (n, k = 2) => String(n).padStart(k, '0');
function newJobId() {
  const d = new Date(); const hex = Math.floor(Math.random() * 65536).toString(16).padStart(4, '0');
  return `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}-${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}-${hex}`;
}

async function startRec() {
  if (!track) { say('The camera is not open yet', false); return; }
  if (innerHeight > innerWidth) { say('Turn the phone sideways (landscape) first', true); return; }
  if (!mime) { say('This iPhone cannot record video in a web page: update iOS', false); return; }
  if (navigator.storage && navigator.storage.estimate && !startRec.spaceOk) {
    const e = await navigator.storage.estimate();
    if (e.quota && e.quota - (e.usage || 0) < 2 * 2 ** 30) { startRec.spaceOk = true; say('Less than 2 GB of space for this app: free some space first, or tap REC again to record anyway', false); return; }
  }
  startRec.spaceOk = false;
  job = newJobId(); chunkNo = 0; pendingWrites = [];
  try {
    recorder = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: bitrate });
  } catch (e) { say(`Could not start recording: ${e.message}`, false); return; }
  recorder.ondataavailable = (ev) => { if (ev.data && ev.data.size) pendingWrites.push(putChunk(job, chunkNo++, ev.data)); };
  recorder.onstop = () => afterStop();
  await putTake({ job, status: 'recording', created: Date.now(), mime: recorder.mimeType || mime, name: '' });
  recorder.start(1000);
  recording = true; startedAt = performance.now(); pass = 0; room = 1; passLog = [];
  coach = new NQ.Coach(); coach.hasSteps = false; turnSince = 0; lastMotion = 0; elevation = NaN;
  worker.postMessage({ type: 'reset' });
  $('rec').textContent = '■  STOP'; $('lock').classList.add('dim'); $('next').hidden = false; $('pro-btn').disabled = true;
  try { wakeLock = await navigator.wakeLock?.request('screen'); } catch {}
  showPass(); tick();
}

function showPass() {
  const p = Guide.passes[pass];
  $('pass').textContent = `Room ${room} · ${p.title}`;
  $('tip').textContent = p.tip + '\n' + Guide.rules.map((r) => '· ' + r).join('\n');
  passLog.push({ room, pass: p.title, t: (performance.now() - startedAt) / 1000 });
  say(p.say, true, false, false);
}

function nextPass() { if (pass < Guide.passes.length - 1) pass++; else { room++; pass = 0; } showPass(); }

function tick() {
  if (!recording) return;
  const s = Math.floor((performance.now() - startedAt) / 1000);
  $('timer').textContent = `REC  ${Math.floor(s / 60)}:${pad(s % 60)}   ·   turn ${Math.round(coach.turnDegPerS)}°/s`;
  const v = $('video');
  if (!busy && v.readyState >= 2) {                           // the preview picture, 4 per second
    ctx.drawImage(v, 0, 0, fw, fh);
    const px = ctx.getImageData(0, 0, fw, fh).data; const luma = new Int32Array(fw * fh);
    for (let i = 0, j = 0; i < luma.length; i++, j += 4) luma[i] = Math.trunc((px[j] * 299 + px[j + 1] * 587 + px[j + 2] * 114) / 1000);
    const turn = lastMotion ? turnSince : NaN; turnSince = 0;
    busy = true;
    worker.postMessage({ type: 'frame', t: (performance.now() - startedAt) / 1000, luma, w: fw, h: fh, turn, el: elevation, steps: NaN, now: performance.now() }, [luma.buffer]);
  }
  setTimeout(tick, 250);
}
worker.onmessage = (e) => {
  const m = e.data;
  if (m.type === 'sample') { busy = false; if (recording) { const c = coach.frame(performance.now(), m.luma, m.sharp); if (c) say(NQ.CUE[c], true, true); } }
  if (m.type === 'report' && worker.onReport) worker.onReport(m);
};

function stopRec() {
  if (!recording) return;
  recording = false;
  try { recorder.stop(); } catch { afterStop(); }
  $('rec').textContent = '●  REC'; $('lock').classList.remove('dim'); $('next').hidden = true; $('pro-btn').disabled = false; $('cue').hidden = true;
  try { wakeLock?.release(); } catch {} wakeLock = null;
}

async function afterStop() {
  const seconds = Math.round((performance.now() - startedAt) / 1000);
  await Promise.all(pendingWrites);
  const type = (recorder && recorder.mimeType) || mime;
  const blob = await takeBlob(job, type);
  if (blob.size < 100000) { await deleteTake(job); say('The recording is empty, try again', false); return; }
  const lockNote = lockState.exposure ? '' : ' (an iPhone web app cannot lock exposure: keep the lights the same)';
  const report = await new Promise((ok) => { worker.onReport = ok; worker.postMessage({ type: 'score', locked: lockState.exposure, lockNote }); });
  checked(job, blob, type, seconds, report);
}

// ---------------------------------------------------------------- the video check's answer (Android: dialog after STOP)
function checked(j, blob, type, seconds, rep) {
  const q = rep.report; const word = q.verdict === NQ.GOOD ? 'Good' : q.verdict === NQ.RISKY ? 'Risky' : 'Bad';
  const d = $('check');
  $('check-title').textContent = `Video check: ${word} (${q.score}/100)`; $('check-title').dataset.good = q.verdict === NQ.GOOD ? 'yes' : 'no';
  $('check-say').textContent = q.verdict === NQ.GOOD ? 'This take should give a good 3D model.'
    : q.verdict === NQ.RISKY ? 'It may work, but parts of the model can come out broken or smeared.'
      : 'This take will most likely give a bad model. Record again instead of spending GPU hours on it.';
  $('check-why').textContent = rep.words;
  const dt = new Date(); $('take-name').value = `Room ${dt.getDate()} ${dt.toLocaleString('en', { month: 'short' })} ${pad(dt.getHours())}:${pad(dt.getMinutes())}`;
  $('take-len').textContent = `Name (${Math.floor(seconds / 60)} min ${seconds % 60} s)`;
  const bad = q.verdict === NQ.BAD;
  $('check-keep').textContent = bad ? 'Keep anyway' : 'Keep';
  $('check-drop').textContent = bad ? 'Record again' : 'Delete';
  $('check-keep').className = bad ? 'secondary' : ''; $('check-drop').className = bad ? '' : 'secondary';
  $('check-keep').onclick = async () => { d.close(); await keep(j, blob, type, seconds, rep, bad); };
  $('check-drop').onclick = async () => { d.close(); await deleteTake(j); if (bad) say('Deleted. Go back to the entrance and tap REC when ready.', true, false); renderTakes(); };
  d.showModal();
}

function deviceWords() {
  const ua = navigator.userAgent; const v = (ua.match(/OS (\d+)_(\d+)/) || []).slice(1).join('.');
  const model = /iPad/.test(ua) ? 'iPad' : /iPhone/.test(ua) ? 'iPhone' : (navigator.platform || 'browser');
  return `${model}${v ? ` (iOS ${v})` : ''}, Safari web app`;
}

async function keep(j, blob, type, seconds, rep, forced) {
  const s = track?.getSettings() || {};
  const name = $('take-name').value.trim() || 'Room';
  const meta = {
    name, preset: 'best', seconds, rooms: room, device: deviceWords(),
    camera: {
      lens: lensLabel, zoom: s.zoom ?? (lensLabel.startsWith('ultra') ? 0.5 : 1), width: Math.max(s.width || 0, s.height || 0), height: Math.min(s.width || 0, s.height || 0),
      fps: Math.round(s.frameRate || S.fps), bitrate, bitrate_measured: Math.round(blob.size * 8 / Math.max(1, seconds)), codec: codecName === 'HEVC' ? 'hevc' : codecName === 'H.264' ? 'h264' : codecName,
      container: type, locked: lockState.exposure, white_balance_locked: lockState.wb, focus_locked: lockState.focus, exposure: exposureWords || 'automatic',
      manual_shutter: false, stabilisation: 'phone default', orientation: 'landscape', recorder: 'ios-web',
      settings: { res: S.res, fps: S.fps, codec: S.codec, mbps: S.mbps, zoom: S.zoom, torch: S.torch, ev: S.ev, temp: S.temp, iso: S.iso, shutter: S.shutter, focus: S.focus },
    },
    steps: null, passes: passLog, cues: coach.counts,
    quality: { ...rep.report, uploaded_anyway: forced },
    quality_samples: { columns: rep.columns, rows: rep.rows },
  };
  await putTake({ job: j, status: 'done', created: Date.now(), mime: type, name, size: blob.size, seconds, meta });
  say('Saved on this phone. Now save it to Photos or send it to the NAMMA owner.', true, false);
  await renderTakes(); openSheet('takes');
}

// ---------------------------------------------------------------- your takes: save to Photos / Files, send, delete
const ext = (type) => (/webm/.test(type) ? 'webm' : 'mp4');
function download(blob, name) { const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); }
async function shareFiles(files, fallbackName) {
  if (navigator.canShare && navigator.canShare({ files })) {
    try { await navigator.share({ files, title: 'NAMMA recording' }); return; } catch (e) { if (e.name === 'AbortError') return; }
  }
  files.forEach((f) => download(f, f.name || fallbackName));
}

async function renderTakes() {
  const list = $('takes-list'); list.textContent = '';
  const takes = (await allTakes()).sort((a, b) => b.created - a.created);
  if (!takes.length) { list.innerHTML = '<li class="dim">Nothing yet. Record a room first.</li>'; return; }
  for (const t of takes) {
    if (t.status === 'recording' && !(recording && t.job === job)) { t.status = 'recovered'; t.name = 'Unfinished take (recovered after the app closed)'; await putTake(t); }
    if (t.status === 'recording') continue;
    const li = document.createElement('li');
    const q = t.meta?.quality; const gb = t.size ? `${(t.size / 2 ** 20).toFixed(0)} MB` : '';
    li.innerHTML = `<b></b><span class="dim"></span><div class="row"></div>`;
    li.querySelector('b').textContent = t.name || t.job;
    li.querySelector('span').textContent = ` ${t.seconds ? `${Math.floor(t.seconds / 60)}:${pad(t.seconds % 60)}` : ''} ${gb} ${q ? `· check ${q.verdict} ${q.score}/100` : ''}`;
    const row = li.querySelector('.row');
    const btn = (label, cls, fn) => { const b = document.createElement('button'); b.textContent = label; b.className = cls; b.onclick = fn; row.appendChild(b); return b; };
    // the File objects are made before the tap, so the share sheet opens straight from it (iOS needs that)
    const blob = await takeBlob(t.job, t.mime);
    const video = new File([blob], `${t.job}.${ext(t.mime)}`, { type: t.mime || 'video/mp4' });
    const meta = t.meta ? new File([JSON.stringify(t.meta, null, 1)], `${t.job}-meta.json`, { type: 'application/json' }) : null;
    btn('Save video to Photos', '', () => shareFiles([video], video.name));
    if (meta) btn('Send video + notes', 'secondary', () => shareFiles([video, meta], video.name));
    if (meta) btn('meta.json', 'secondary', () => download(meta, meta.name));
    btn('Delete', 'secondary danger', async () => { if (confirm(`Delete "${t.name || t.job}" from this phone? Copies already saved to Photos stay.`)) { await deleteTake(t.job); renderTakes(); } });
    list.appendChild(li);
  }
}

// ---------------------------------------------------------------- pro settings sheet
function openSheet(tab) { if (recording) return; $('sheet').showModal(); if (tab === 'takes') $('takes-box').scrollIntoView(); }

function option(sel, value, label, disabled = false) { const o = document.createElement('option'); o.value = value; o.textContent = label; o.disabled = disabled; sel.appendChild(o); }

function renderPro() {
  // presets
  const ps = $('preset'); ps.textContent = '';
  for (const [k, p] of Object.entries(PRESETS)) option(ps, k, p.label);
  for (const k of Object.keys(userPresets)) option(ps, 'u:' + k, k);
  option(ps, 'custom', 'Custom');
  ps.value = S.preset in PRESETS || S.preset.startsWith('u:') ? S.preset : 'custom';
  $('preset-del').hidden = !S.preset.startsWith('u:');
  // lens
  const ls = $('lens'); ls.textContent = ''; option(ls, 'auto', 'Widest (automatic)');
  for (const l of lenses) option(ls, l.deviceId, l.label + (l.widest ? ' (widest)' : ''));
  ls.value = lenses.some((l) => l.deviceId === S.lens) ? S.lens : 'auto';
  $('res').value = S.res; $('fps').value = String(S.fps);
  const cs = $('codec'); cs.textContent = ''; option(cs, 'auto', 'Automatic (best this iPhone has)');
  for (const c of codecChoices()) if (c.id !== 'webm') option(cs, c.id, c.name + (c.ok ? '' : ' (not on this iOS: update iOS)'), !c.ok);
  option(cs, 'prores', 'Apple ProRes (needs the native app)', true);
  cs.value = S.codec; $('mbps').value = String(S.mbps);
  // track controls: shown with their range when the iPhone gives them to web pages, else said plainly
  const slider = (id, key, cap, fmt) => {
    const box = $(id); const c = caps[cap]; box.textContent = '';
    const head = document.createElement('div'); head.className = 'k'; head.textContent = box.dataset.label; box.appendChild(head);
    if (!c || c.max === undefined) { const n = document.createElement('div'); n.className = 'dim'; n.textContent = box.dataset.no; box.appendChild(n); return; }
    const r = document.createElement('input'); r.type = 'range'; r.min = c.min; r.max = c.max; r.step = c.step || (c.max - c.min) / 100;
    const cur = S[key] ?? track?.getSettings()[cap] ?? c.min; r.value = cur;
    const out = document.createElement('output'); out.textContent = fmt(Number(cur));
    const auto = document.createElement('button'); auto.className = 'secondary small'; auto.textContent = 'Auto';
    r.oninput = () => { out.textContent = fmt(Number(r.value)); };
    r.onchange = async () => { S[key] = Number(r.value); S.preset = 'custom'; saveSettings(); await applyPro(); renderPro(); };
    auto.onclick = async () => { S[key] = null; saveSettings(); camReady = false; await openCamera(); };
    box.append(r, out, auto);
  };
  slider('zoom-box', 'zoom', 'zoom', (v) => `${v.toFixed(1)}x`);
  slider('ev-box', 'ev', 'exposureCompensation', (v) => `${v > 0 ? '+' : ''}${v.toFixed(1)} EV`);
  slider('temp-box', 'temp', 'colorTemperature', (v) => `${Math.round(v)} K`);
  slider('iso-box', 'iso', 'iso', (v) => `ISO ${Math.round(v)}`);
  slider('shutter-box', 'shutter', 'exposureTime', (v) => `1/${Math.round(1e4 / v)} s`);
  slider('focus-box', 'focus', 'focusDistance', (v) => `${v.toFixed(2)} m`);
  $('torch').disabled = !('torch' in caps); $('torch').checked = !!S.torch;
  $('torch-note').textContent = 'torch' in caps ? '' : 'Not given to web pages on this iPhone';
  $('voice').checked = S.voice; $('grid').checked = S.grid; document.body.classList.toggle('grid', S.grid);
  renderAllowed();
}

function renderAllowed() {
  const rows = [
    ['Widest lens (0.5x)', lenses.some((l) => l.widest) ? 'yes' : TEST ? 'test' : 'no', 'chosen from the camera list'],
    ['4K', (() => { const s = track?.getSettings() || {}; return Math.max(s.width || 0, s.height || 0) >= 3840 ? 'yes' : 'no'; })(), 'the size iOS actually gave'],
    ['30 fps fixed', track ? 'yes' : '…', 'requested; iOS may vary it in the dark'],
    ['HEVC recording', codecChoices()[0].ok ? 'yes' : 'no', 'iOS 18.4 or later'],
    ['H.264 recording', codecChoices()[1].ok ? 'yes' : 'no', ''],
    ['Bitrate', 'partly', 'asked for; iOS may cap it (the real value goes in meta.json)'],
    ['Lock colour (white balance)', modes('whiteBalanceMode').some((m) => m !== 'continuous') ? 'yes' : 'no', ''],
    ['Lock exposure', modes('exposureMode').some((m) => m !== 'continuous') ? 'yes' : 'no', 'not exposed by iOS Safari so far'],
    ['Lock focus', modes('focusMode').some((m) => m !== 'continuous') ? 'yes' : 'no', 'not exposed by iOS Safari so far'],
    ['Fast 1/500 s shutter, ISO', caps.exposureTime && caps.iso ? 'yes' : 'native app', 'AVFoundation only'],
    ['Zoom', caps.zoom ? 'yes' : 'no', ''],
    ['Torch', 'torch' in caps ? 'yes' : 'no', ''],
    ['Stabilisation off', 'native app', 'iOS decides for web pages'],
    ['Apple ProRes', 'native app', 'AVFoundation, iPhone 13 Pro or later'],
    ['Motion sensors (turn, aim)', typeof DeviceMotionEvent !== 'undefined' ? 'yes' : 'no', 'after the motion permission'],
    ['Step counter ("walk, don\'t pan")', 'native app', 'no pedometer for web pages'],
    ['Spoken cues', 'speechSynthesis' in window ? 'yes' : 'no', ''],
    ['Vibration on warnings', navigator.vibrate ? 'yes' : 'flash', 'iPhone: red flash instead'],
    ['Keep screen on', 'wakeLock' in navigator ? 'yes' : 'no', 'iOS 18.4+ in the home-screen app'],
    ['Upload to the NAMMA inbox', 'send', 'needs the owner\'s keys: send video + notes to the owner instead'],
    ['Save to Photos / Files', navigator.canShare ? 'yes' : 'download', 'share sheet: Save Video / Save to Files'],
  ];
  const tb = $('allowed'); tb.textContent = '';
  for (const [what, v, note] of rows) {
    const tr = document.createElement('tr');
    tr.innerHTML = '<td></td><td></td><td class="dim"></td>';
    tr.children[0].textContent = what; tr.children[1].textContent = v; tr.children[1].dataset.v = v; tr.children[2].textContent = note;
    tb.appendChild(tr);
  }
}

async function changeCamera() {
  // a new lens, size or frame rate needs a new camera: the lock goes, as on Android after leaving the screen
  if (locked) await toggleLock();
  pickCodec(); camReady = false; await openCamera();
}

function wirePro() {
  $('preset').onchange = async () => {
    const v = $('preset').value;
    const p = PRESETS[v] || (v.startsWith('u:') ? userPresets[v.slice(2)] : null);
    S.preset = v; if (p) Object.assign(S, { res: p.res, fps: p.fps, codec: p.codec, mbps: p.mbps, ...(p.extra || {}) });
    saveSettings(); await changeCamera();
  };
  $('preset-save').onclick = () => {
    const n = prompt('Name for this preset'); if (!n) return;
    userPresets[n] = { res: S.res, fps: S.fps, codec: S.codec, mbps: S.mbps, extra: { lens: S.lens, zoom: S.zoom, torch: S.torch, ev: S.ev, temp: S.temp, iso: S.iso, shutter: S.shutter, focus: S.focus } };
    localStorage.setItem('namma-ios-presets', JSON.stringify(userPresets)); S.preset = 'u:' + n; saveSettings(); renderPro();
  };
  $('preset-del').onclick = () => {
    const n = S.preset.slice(2); delete userPresets[n]; localStorage.setItem('namma-ios-presets', JSON.stringify(userPresets)); S.preset = 'custom'; saveSettings(); renderPro();
  };
  const custom = (key, conv) => async (e) => { S[key] = conv(e.target.value); S.preset = 'custom'; saveSettings(); await changeCamera(); };
  $('lens').onchange = custom('lens', String);
  $('res').onchange = custom('res', String);
  $('fps').onchange = custom('fps', Number);
  $('codec').onchange = (e) => { S.codec = e.target.value; S.preset = 'custom'; saveSettings(); pickCodec(); showInfo(); renderPro(); };
  $('mbps').onchange = (e) => { S.mbps = e.target.value === 'auto' ? 'auto' : Number(e.target.value); S.preset = 'custom'; saveSettings(); pickCodec(); showInfo(); renderPro(); };
  $('torch').onchange = async (e) => { S.torch = e.target.checked; saveSettings(); await applyPro(); };
  $('voice').onchange = (e) => { S.voice = e.target.checked; saveSettings(); };
  $('grid').onchange = (e) => { S.grid = e.target.checked; saveSettings(); document.body.classList.toggle('grid', S.grid); };
  $('reset').onclick = async () => { S = { ...DEFAULTS }; saveSettings(); await changeCamera(); };
  $('sheet-close').onclick = () => $('sheet').close();
}

// ---------------------------------------------------------------- checklist, buttons, life cycle
function makeChecklist() {
  const box = $('checks');
  Guide.checklist.forEach((s, i) => { const l = document.createElement('label'); l.innerHTML = `<input type="checkbox" id="c${i}"> <span></span>`; l.querySelector('span').textContent = s; box.appendChild(l); });
  $('ready').onclick = async () => {
    if (![...box.querySelectorAll('input')].every((c) => c.checked)) { say('Tick all of them first', false); return; }
    await askMotion();
    if ('speechSynthesis' in window) speechSynthesis.speak(new SpeechSynthesisUtterance(''));   // iOS: speech is allowed after a tap
    $('checklist').hidden = true; document.body.classList.add('cam'); $('pass').textContent = 'Lock the camera'; say(Guide.LOCK, true, false);
    openCamera();
  };
}

function wire() {
  $('lock').onclick = toggleLock;
  $('rec').onclick = () => (recording ? stopRec() : startRec());
  $('next').onclick = nextPass;
  $('pro-btn').onclick = () => openSheet();
  $('takes-btn').onclick = () => openSheet('takes');
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {                                    // leaving mid-recording: keep what was filmed, give the camera back
      if (recording) stopRec();
      closeCamera(); locked = false; lockState = { exposure: false, wb: false, focus: false };
      $('lock').textContent = 'LOCK'; $('rec').disabled = true;
      if ($('checklist').hidden) $('tip').textContent = Guide.LOCK;
    } else if ($('checklist').hidden) openCamera();
  });
  const standalone = navigator.standalone || matchMedia('(display-mode: standalone)').matches;
  $('install').hidden = standalone || !/iPhone|iPad/.test(navigator.userAgent);
  $('install-close').onclick = () => { $('install').hidden = true; };
}

makeChecklist(); wire(); wirePro(); $('tip').textContent = Guide.LOCK; $('rec').disabled = true;
renderPro(); renderTakes();
if ('serviceWorker' in navigator && !TEST) navigator.serviceWorker.register('sw.js').catch(() => {});
window.__namma = { get state() { return { camReady, locked, lockState, recording, mime, codecName, bitrate, caps, lenses, S }; }, startRec, stopRec, toggleLock, nextPass };
