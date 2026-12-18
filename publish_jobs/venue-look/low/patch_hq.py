# 17 Dec 2026, owner: phones must look great and stay fast. Replaces the light phone setup (420 px, 0.37 M splats) on both pages.
# Measured on a Nothing Phone (3a): drawing splats in order is the slow part (12 fps at 720 px); the viewer's sort-free drawing with
# smoothing over frames gives 39 fps with 1 M splats. So: sort-free always, about 1 M splats, 720 px while moving, full size at rest.
import sys,re
src,out=sys.argv[1:3]
for n in 'ab':
    s=open(f'{src}/{n}.html').read()
    i=s.index('// Phones: fewer splats, smaller picture'); i=s.rindex('<script>',0,i); j=s.index('</script>',i)+9; assert 'nammaLowState' in s[i:j] and s.count('nammaLowState')-s[i:j].count('nammaLowState')==(1 if n=='a' else 0),n
    new='''<script>
// Phones: the viewer's sort-free drawing (WebGPU) ; a smaller picture only while the view moves, full size and the
// most splats as soon as it rests. Adapts to the phone: up once when it is easily fast enough, down when it is slow. Fast button off = the sharpest of these, still sort-free (sorted drawing gave 4 fps).
(function(){ if (!window.nammaLow) return;
  // [width while moving, million splats, width at rest]
  var G = window.nammaLowState = Object.assign({ tiers: [[720, 1.0, 1080, 1.4], [600, 0.7, 1080, 1.4], [520, 0.55, 1080, 1.0], [420, 0.4, 900, 0.7]], best: [900, 1.4, 1080, 1.4], old: [420, 0.35, 900, 0.35], ride: [840, 1.0], k: 1, fps: 0, still: true, cua: 30, mc: 3, wait: 300, full: false }, window.nammaTest || {});
  var lite = function(){ var F = window.nammaFast; return !F || F.on(); }, v = function(){ return window.viewer && window.viewer.state; };
  var webgpu = function(){ try { return window.app.graphicsDevice.isWebGPU; } catch (e) { return !!navigator.gpu; } };
  var T = function(){ return webgpu() ? (lite() ? G.tiers[G.k] : G.best) : (lite() ? G.old : [720, 0.6, 1080, 0.6]); };
  var ride = function(){ var s = v(); return webgpu() && G.k < 2 && !!s && s.cameraMode === 'anim'; };   // the slow opening ride: sharper, it needs fewer frames
  window.nammaRes = function(){ var s = Math.min(screen.width, screen.height), full = Math.min(1080, s * devicePixelRatio), g = webgpu() ? 1 : 2, t = T(); return Math.min(g, (G.still ? t[2] : ride() ? Math.max(G.ride[0], t[0]) : t[0]) / full * g); };
  var apply = function(){ var st = v(), a = window.app; if (!st || !st.loaded || !a) return; var g = a.scene.gsplat, b = (G.full ? T()[3] : ride() ? Math.max(G.ride[1], T()[1]) : T()[1]) * 1e6, pm = webgpu();
    if (st.performanceMode !== pm) st.performanceMode = pm;
    if (g.splatBudget !== b) { g.splatBudget = b; a.renderNextFrame = true; }
    var an = G.cua; if (g.colorUpdateAngle !== an) g.colorUpdateAngle = an;
    var mc = G.mc; if (g.minContribution !== mc) g.minContribution = mc; };
  setInterval(function(){ try { apply(); } catch (e) {} }, 300);
  var cam = null, o = [0, 0, 0, 0, 0, 0], moved = 0, n = 0, t0 = 0, from = 0, slow = 0, quick = 0, up = false;
  var move = function(){ try { if (!cam || !cam.enabled) cam = window.app.root.findComponents('camera').sort(function(a, b){ return b.entity.camera.priority - a.entity.camera.priority; })[0].entity; var p = cam.getPosition(), f = cam.forward, c = [p.x, p.y, p.z, f.x, f.y, f.z], d = 0; for (var i = 0; i < 6; i++) d = Math.max(d, Math.abs(c[i] - o[i])); o = c; return d; } catch (e) { return 0; } };
  var redraw = function(){ try { window.app.renderNextFrame = true; } catch (e) {} };
  // the full-size picture starts with a few speckled frames: keep the last clean one on top for a moment and fade it out
  var hold = null, hid = 0, drop = function(){ clearTimeout(hid); if (hold) hold.style.display = 'none'; };
  var rest = function(){ G.still = true; var a = window.app; if (!a || !webgpu()) { redraw(); return; } G.still = false; G.wants = true; redraw();
    a.once('frameend', function(){ if (!G.wants) return; G.wants = false; try { var c = a.graphicsDevice.canvas, b = c.getBoundingClientRect(); if (!hold) { hold = document.createElement('canvas'); hold.setAttribute('aria-hidden', 'true'); }
        if (hold.parentNode !== c.parentNode) c.parentNode.insertBefore(hold, c.nextSibling); hold.width = c.width; hold.height = c.height; hold.getContext('2d').drawImage(c, 0, 0);
        hold.style.cssText = 'position:fixed;pointer-events:none;opacity:1;left:' + b.left + 'px;top:' + b.top + 'px;width:' + b.width + 'px;height:' + b.height + 'px';
        clearTimeout(hid); hid = setTimeout(function(){ hold.style.transition = 'opacity .25s'; hold.style.opacity = 0; hid = setTimeout(drop, 300); }, 450); } catch (e) { drop(); }
      G.still = true; redraw(); }); };
  var tier = function(k, t){ G.k = k; slow = quick = 0; from = t - 3000; t0 = 0; apply(); redraw(); };
  var tick = function(t){ requestAnimationFrame(tick); if (!document.body || !document.body.classList.contains('namma-show')) { t0 = 0; return; }
    if (move() > 0.0006) { moved = t; G.wants = false; if (G.still) { G.still = false; drop(); t0 = 0; if (G.full) { G.full = false; apply(); } redraw(); } } else if (!G.still && !G.wants && t - moved > G.wait) rest(); else if (G.still && !G.full && t - moved > 700) { G.full = true; apply(); redraw(); }
    if (!from) from = t; if (G.still || G.fix || ride() || !lite() || t - from < 6000) { t0 = 0; return; }
    if (!t0) { t0 = t; n = 0; return; } n++; if (t - t0 < 1500) return;
    var fps = n * 1000 / (t - t0); t0 = t; n = 0; G.fps = Math.round(fps);
    if (!webgpu()) return;
    if (G.k === 0) { if (fps < 48) tier(1, t); return; }
    if (fps < 36) { quick = 0; if (++slow >= 2 && G.k < G.tiers.length - 1) { up = true; tier(G.k + 1, t); } }
    else { slow = 0; if (fps > 57 && !up && G.k === 1 && ++quick >= 4) { up = true; tier(0, t); } } };
  requestAnimationFrame(tick); })();
</script>'''
    s=s[:i]+new+s[j:]
    if n=='a':
        a="const hi = window.nammaLow ? (window.nammaLowState.step ? 3 : 2) : 1, lo = window.nammaLow ? 1 : 0;"; assert s.count(a)==1; s=s.replace(a,"const hi = window.nammaLow ? 3 : 1, lo = 0;")
    for a,b in (('if(ls.getItem("nammaLow")!=="1"){','if(ls.getItem("nammaLow")!=="2"){'),('ls.setItem("nammaLow","1");','ls.setItem("nammaLow","2");')): assert s.count(a)==1,(n,a); s=s.replace(a,b)
    # Fast off on a phone is for this visit only: stored as "balanced" it made the next visit start with the slow sorted drawing
    a="try { localStorage.setItem('nammaLevel', to); sessionStorage.removeItem('nammaAuto'); } catch (e) {}\n"; assert s.count(a)==1,n; s=s.replace(a,"if (!window.nammaLow) try { localStorage.setItem('nammaLevel', to); sessionStorage.removeItem('nammaAuto'); } catch (e) {}\n")
    for a,b in (('if(ls.getItem("nammaLow")!=="2"){','if(ls.getItem("nammaLow")!=="3"){'),('ls.setItem("nammaLow","2");','ls.setItem("nammaLow","3");')): assert s.count(a)==1,(n,a); s=s.replace(a,b)
    open(f'{out}/{n}.html','w').write(s)
