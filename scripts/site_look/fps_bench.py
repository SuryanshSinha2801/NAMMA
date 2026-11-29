"""Frame rate of a tour page in a real Chrome, the same way every time (29 Nov: the desktop app's own browser pane is throttled when
its window is not in focus, so its numbers meant nothing).

For each URL: headless Chrome at a fixed window size, wait until the viewer reports loaded, close the help card, walk mode in the
middle of the room, then turn the camera at a steady speed for SECONDS and record every real frame (requestAnimationFrame).
Prints frames per second, median / 95th-percentile / worst frame time, load time, and the graphics API and adapter used.

  python scripts/site_look/fps_bench.py [--mode gpu|soft] [--size 1280x720] [--seconds 8] URL [URL ...]
  gpu  = this machine's graphics card (Chrome picks the adapter; on the owner's laptop that is the Intel Iris Xe)
  soft = SwiftShader software rendering: stands in for the weakest devices (very old laptops, cheap phones, no GPU drivers)
CHROME=<path to chrome.exe> to choose the browser (default: the installed Google Chrome).
"""
import argparse, json, os, sys, time
from playwright.sync_api import sync_playwright

CHROME = os.environ.get('CHROME') or r'C:\Program Files\Google\Chrome\Application\chrome.exe'
ARGS = {'gpu': ['--enable-gpu', '--ignore-gpu-blocklist', '--enable-unsafe-webgpu', '--use-angle=d3d11'],
        'soft': ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--disable-gpu-compositing']}

MEASURE = r"""async (secs) => {
  const x = document.getElementById('nm-hx'); if (x) x.click(); const h = document.getElementById('nm-help'); if (h) h.style.display = 'none';
  const v = window.viewer; if (v.state.cameraMode !== 'walk') { v.state.cameraMode = 'walk'; await new Promise(r => setTimeout(r, 1500)); }
  const w = window.nammaWalk;
  if (w) { w._position.set(0.1, w._position.y, 0.1); w._angles.set(0, 0, 0); w._targetAngles.set(0, 0, 0); }
  await new Promise(r => setTimeout(r, 2000));
  const dts = []; let last = performance.now(); const end = last + secs * 1000;
  await new Promise(res => { const f = (t) => { dts.push(t - last); last = t; if (w) w._targetAngles.y += 1.0; if (t < end) requestAnimationFrame(f); else res(); }; requestAnimationFrame(f); });
  dts.shift(); const s = dts.slice().sort((a, b) => a - b), q = (p) => s[Math.min(s.length - 1, Math.floor(s.length * p))];
  const d = window.app && window.app.graphicsDevice, wg = d && d.wgpu, ai = wg && wg.adapterInfo;
  let gl = null; try { if (d && d.gl) { const e = d.gl.getExtension('WEBGL_debug_renderer_info'); gl = e ? d.gl.getParameter(e.UNMASKED_RENDERER_WEBGL) : 'webgl'; } } catch (e) {}
  return { fps: +(dts.length / secs).toFixed(1), msMedian: +q(0.5).toFixed(1), ms95: +q(0.95).toFixed(1), msWorst: +s[s.length - 1].toFixed(0),
           api: wg ? 'webgpu' : (d && d.gl ? 'webgl2' : '?'), adapter: ai ? `${ai.vendor} ${ai.architecture}` : gl,
           canvas: d ? [d.canvas.width, d.canvas.height] : null, quality: window.nammaQuality || null };
}"""


def run(urls, mode, size, secs):
    W, H = (int(v) for v in size.split('x')); out = []
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, headless=True, args=ARGS[mode])
        for u in urls:
            pg = b.new_page(viewport={'width': W, 'height': H}); t0 = time.time()
            try:
                pg.goto(u, wait_until='domcontentloaded', timeout=180000)
                pg.wait_for_function('window.viewer && window.viewer.state && window.viewer.state.loaded', timeout=240000, polling=500)
                load = round(time.time() - t0, 1); pg.wait_for_timeout(2000)
                r = pg.evaluate(MEASURE, secs); r.update(url=u, mode=mode, size=size, loadS=load)
            except Exception as e:
                r = dict(url=u, mode=mode, error=str(e)[:200])
            print(json.dumps(r), flush=True); out.append(r); pg.close()
        b.close()
    return out


if __name__ == '__main__':
    a = argparse.ArgumentParser(); a.add_argument('--mode', default='gpu', choices=list(ARGS)); a.add_argument('--size', default='1280x720')
    a.add_argument('--seconds', type=float, default=8); a.add_argument('urls', nargs='+'); o = a.parse_args()
    run(o.urls, o.mode, o.size, o.seconds)
