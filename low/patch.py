import sys
for n in 'ab':
    s=open(n+'.html').read()
    def rep(a,b,c=1):
        global s
        assert s.count(a)==c,(n,s.count(a),a[:70]); s=s.replace(a,b)
    # 1. head: phones start on the light setup (17 Dec, owner: "very laggy on phone", "more grainy so more faster")
    rep('P=q.get("q")||ls.getItem("nammaLevel")||"auto";','if(M){D="low";if(ls.getItem("nammaLow")!=="1"){ls.removeItem("nammaLevel");sessionStorage.removeItem("nammaAuto");ls.setItem("nammaLow","1");}}P=q.get("q")||ls.getItem("nammaLevel")||"auto";')
    rep('(L==="low"&&!true)?"true":"false"','(L==="low"&&M)?"true":"false"')
    rep('levels:true'+(',fast:true' if n=='b' else '')+'};','levels:true'+(',fast:true' if n=='b' else ',fast:M')+'};window.nammaLow=M&&L==="low";if(window.nammaLow){q.set("budget","0.4");q.set("hpr","0");q.set("nofx","");document.documentElement.classList.add("nm-low");}else if(!M&&q.has("nofx")&&q.get("budget")==="0.4"){q.delete("nofx");q.delete("hpr");'+('q.set("budget","6");' if n=='a' else 'q.delete("budget");')+'}')
    # 2. the 3D picture's size on phones (window.nammaRes), laptops: factor 1
    rep(".replace(/import\\.meta\\.url/g, JSON.stringify(p));",".replace(/import\\.meta\\.url/g, JSON.stringify(p)).replace(/(\\?1080:2160;return )(Math\\.min\\(l\\/Math\\.min\\(screen\\.width,screen\\.height\\),window\\.devicePixelRatio\\))/, '$1$2*(window.nammaRes?window.nammaRes():1)');")
    # 3. the light setup itself
    low='''<style>html.nm-low *{backdrop-filter:none!important;-webkit-backdrop-filter:none!important}</style><script>
// Phones: fewer splats, smaller picture, and the viewer's grainy drawing (no sorting) where the phone has WebGPU. Still slow: steps down
// by itself, trying the sorted drawing once and keeping the faster of the two. The Fast button (off) gives the full picture back.
(function(){ if (!window.nammaLow) return;
  var STEPS = [[420, 0.37, 1], [340, 0.22, 1], [340, 0.22, 0], [280, 0.12, 2]], k = 0, best = 1, got = {}, G = window.nammaLowState = { step: 0, fps: 0, steps: STEPS };
  var lite = function(){ var F = window.nammaFast; return !F || F.on(); }, v = function(){ return window.viewer && window.viewer.state; };
  var grain = function(){ var m = STEPS[k][2]; return (m === 2 ? best : m) === 1; };
  var webgpu = function(){ try { return window.app.graphicsDevice.isWebGPU; } catch (e) { return !!navigator.gpu; } };
  window.nammaRes = function(){ if (!lite()) return 1; var s = Math.min(screen.width, screen.height), full = Math.min(1080, s * devicePixelRatio), g = webgpu() && grain(); return Math.min(g ? 1 : 2, STEPS[k][0] / full * (g ? 1 : 2)); };
  var apply = function(){ var st = v(), a = window.app; if (!st || !st.loaded || !a) return; var on = lite(), g = a.scene.gsplat, b = on ? STEPS[k][1] * 1e6 : 1.5e6, pm = on && grain() && webgpu();
    if (st.performanceMode !== pm) st.performanceMode = pm;
    if (g.splatBudget !== b) { g.splatBudget = b; a.renderNextFrame = true; }
    var an = on ? 15 : 1; if (g.colorUpdateAngle !== an) g.colorUpdateAngle = an;
    var mc = on ? 5 : 3; if (g.minContribution !== mc) g.minContribution = mc; };
  setInterval(function(){ try { apply(); } catch (e) {} }, 300);
  // frames per second, only while the view moves
  var n = 0, t0 = 0, last = 0, lc = '', slow = 0, from = 0;
  var pos = function(){ try { var c = window.app.root.findComponents('camera')[0].entity, p = c.getPosition(), f = c.forward; return [p.x, p.y, p.z, f.x, f.y, f.z]; } catch (e) { return null; } };
  var far = function(a, b){ return a && b && a.some(function(x, i){ return Math.abs(x - b[i]) > 0.04; }); };
  var tick = function(t){ requestAnimationFrame(tick); if (!lite() || document.visibilityState !== 'visible' || !document.body || !document.body.classList.contains('namma-show')) { t0 = 0; return; }
    if (!from) from = t; if (t - from < 6000) return;
    if (!t0 || t - last > 500) { t0 = last = t; n = 0; lc = pos(); return; }
    n++; last = t; if (t - t0 < 1500) return;
    var c = pos(), fps = n * 1000 / (t - t0), mv = far(c, lc); t0 = t; n = 0; lc = c; if (!mv) return; G.fps = Math.round(fps); got[k] = fps;
    if (fps >= 28) { slow = 0; return; } if (++slow < 2) return; slow = 0;
    if (k < STEPS.length - 1) { if (k === 2) best = got[2] > (got[1] || 0) * 1.1 ? 0 : 1; k++; if (k === 2 && !webgpu()) k = 3; G.step = k; from = t - 4500; t0 = 0; apply(); window.app.renderNextFrame = true; } };
  requestAnimationFrame(tick); })();
</script>'''
    rep('</head>',low+'</head>',s.count('</head>')) if s.count('</head>')==1 else (_ for _ in ()).throw(SystemExit('head'))
    rep('Date.now()-ts>40000','Date.now()-ts>(window.nammaLow?12000:40000)')
    if n=='a':
        rep("if (g && g.lodRangeMax !== 1) g.lodRangeMax = 1;","const hi = window.nammaLow ? (window.nammaLowState.step ? 3 : 2) : 1, lo = window.nammaLow ? 1 : 0; if (g && g.lodRangeMax !== hi) g.lodRangeMax = hi; if (g && g.lodRangeMin !== lo) g.lodRangeMin = lo;")
    open(n+'_new.html','w').write(s)
