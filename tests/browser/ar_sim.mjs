// Try the on-site AR page on a laptop, with no phone: writes <tour>/ar_sim.html = the AR page with an emulated AR session.
//   node tests/browser/ar_sim.mjs <tour folder>      then serve the folder (python3 -m http.server) and open ar_sim.html
// The session is IWER, Meta's open-source WebXR emulator (MIT, https://github.com/meta-quest/immersive-web-emulation-runtime),
// loaded from unpkg when the page opens; nothing is installed. IWER has no floor of its own without its room package, so the
// few lines of FloorOnly below answer the hit test with a flat floor at height 0. The "real world" of the emulation is the
// tour turned by 40 degrees, shifted, and 3 % larger than the scan (SIM.yaw, SIM.t, SIM.s): a lock is right when it finds that.
// Keys: W A S D walk, Q E turn, R F look up / down. In the console: sim.aim(x, z) looks at a tour floor point from 1.2 m away,
// sim.stand(x, z, facingDegrees, tilt) stands on one (0 looks along the tour's -z, 90 along -x; tilt in radians, below 0 looks
// down), sim.lose(true / false) drops and restores tracking of the position. Add ?check=1, ?demo=1 or ?lang=hi as on the page.
// It can be driven with no window at all: node scripts/site_look/cdp.mjs <address>/ar_sim.html --wait none --mobile --run steps.js
// This checks the page's flow and maths. It says nothing about a phone's tracking, hit test, speech or vibration.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const tour = process.argv[2]; if (!tour) { console.error('usage: node tests/browser/ar_sim.mjs <tour folder>'); process.exit(1); }
const src = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..', 'colab', 'real_scenes', 'final');
const strip = (f) => fs.readFileSync(path.join(src, f), 'utf8').replace(/^export\s+/gm, '');
let html = fs.readFileSync(path.join(src, 'ar_page.html'), 'utf8');                              // the same pasting as make_tour.ar_page
for (const [mark, file] of [['/*NM_AR_GEO*/', 'ar_geo.js'], ['/*NM_AR_CORE*/', 'ar_core.js'], ['/*NM_POI_CORE*/', 'poi_core.js']]) html = html.split(mark).join(strip(file));

const SIM = `<script crossorigin="anonymous" src="https://unpkg.com/iwer@2.9.2/build/iwer.min.js"></scr` + `ipt><script>
(() => { const SIM = { yaw: 0.7, s: 1.03, t: [2, 0, -1], eye: 1.4 };
  const toWorld = (x, z) => { const c = Math.cos(SIM.yaw), s = Math.sin(SIM.yaw); return [SIM.s * (c * x + s * z) + SIM.t[0], SIM.s * (-s * x + c * z) + SIM.t[2]]; };
  // IWER 2.9.2 does not move a hit-test source made from the 'viewer' space with the headset, so the ray is taken from the
  // emulated phone itself: from its position, along the way it looks.
  class FloorOnly { constructor() { this.trackedPlanes = new Map(); this.trackedMeshes = new Map(); } render() {}
    computeHitTestResults() { const d = [-Math.sin(head) * Math.cos(pitch), Math.sin(pitch), -Math.cos(head) * Math.cos(pitch)]; if (lost || d[1] > -0.05) return [];       // looking at or above the horizon: no floor
      const k = -pos[1] / d[1]; return k < 8 ? [new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, pos[0] + k * d[0], 0, pos[2] + k * d[2], 1])] : []; } }
  const cfg = { ...IWER.metaQuest3, supportedFeatures: [...IWER.metaQuest3.supportedFeatures, 'dom-overlay'] }, dev = new IWER.XRDevice(cfg, { stereoEnabled: false, fovy: 1.2 });
  dev.installSEM(FloorOnly); dev.installRuntime({ forceInstall: true });
  // IWER never reports a lost position, so sim.lose(true) says it for it: the pose is the last one, marked as a guess (what a phone gives when tracking drops)
  const gvp = XRFrame.prototype.getViewerPose; XRFrame.prototype.getViewerPose = function (sp) { const p = gvp.call(this, sp); return p && lost ? Object.create(p, { emulatedPosition: { value: true } }) : p; };
  // on a phone the AR canvas is never on the page (the system shows it); here it must be, behind the page's own screen
  const getCtx = HTMLCanvasElement.prototype.getContext; HTMLCanvasElement.prototype.getContext = function (kind, o) { if (o && o.xrCompatible && !this.isConnected) { this.style.cssText = 'position:fixed;inset:0;width:100%;height:100%;background:#26303a'; this.width = innerWidth * devicePixelRatio; this.height = innerHeight * devicePixelRatio; document.body.insertBefore(this, document.getElementById('hud')); }
    return getCtx.call(this, kind, o); };
  let pos = [0, SIM.eye, 0], head = 0, pitch = 0, lost = false;     // level when the session starts: IWER takes its 'local' space from the headset as it is then, tilt included
  const put = () => { if (!lost) dev.position.set(pos[0], pos[1], pos[2]); const cy = Math.cos(head / 2), sy = Math.sin(head / 2), cp = Math.cos(pitch / 2), sp = Math.sin(pitch / 2); dev.quaternion.set(cy * sp, sy * cp, -sy * sp, cy * cp); };   // turn about y, then look up / down
  const sim = window.sim = { SIM, dev, toWorld, state: () => ({ pos, head, pitch }),
    stand(x, z, deg = 0, down = 0) { const w = toWorld(x, z); pos = [w[0], SIM.eye, w[1]]; head = deg * Math.PI / 180 + SIM.yaw; pitch = down; put(); },   // deg in the tour: 0 looks along -z, 90 along -x
    aim(x, z, from = 1.2) { const w = toWorld(x, z), dx = w[0] - pos[0], dz = w[1] - pos[2], l = Math.hypot(dx, dz) || 1; pos = [w[0] - dx / l * from, SIM.eye, w[1] - dz / l * from];
      head = Math.atan2(-dx, -dz); pitch = -Math.atan2(SIM.eye, from); put(); },
    lose(on) { lost = on; put(); } };
  put(); addEventListener('keydown', (e) => { if (/INPUT|TEXTAREA/.test(e.target.tagName)) return; const f = [-Math.sin(head), -Math.cos(head)], k = e.key.toLowerCase(), st = 0.25;
    if (k === 'w') { pos[0] += f[0] * st; pos[2] += f[1] * st; } else if (k === 's') { pos[0] -= f[0] * st; pos[2] -= f[1] * st; } else if (k === 'a') { pos[0] += f[1] * st; pos[2] -= f[0] * st; } else if (k === 'd') { pos[0] -= f[1] * st; pos[2] += f[0] * st; }
    else if (k === 'q') head += 0.1; else if (k === 'e') head -= 0.1; else if (k === 'r') pitch += 0.08; else if (k === 'f') pitch -= 0.08; else return; put(); });
})();
</scr` + `ipt>`;
html = html.replace('<script type="module">', SIM + '\n<script type="module">');
fs.writeFileSync(path.join(tour, 'ar_sim.html'), html); console.log('wrote', path.join(tour, 'ar_sim.html'));
