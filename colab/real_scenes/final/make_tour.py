"""v3 tour: the trained room as a web tour like splattour.com, built on the official SuperSplat Viewer (PlayCanvas, MIT).
  scene.sog      the full model levelled (floor at y = 0), cropped to the room box (no blurry shell from the window view, no
                 floaters outside), SOG-compressed (~10x smaller than the .ply) by @playcanvas/splat-transform
  settings.json  start view inside the room at the height the phone was held, a guided walk along the real camera path (where the
                 model is at its best: it plays first), hotspots at evenly spaced spots of the walk, all in room coordinates
  collision.glb  room box + the room mesh's furniture (mesh_tsdf.py, simplified): walk mode stays inside, on the floor
  nav.json       the walkable grid (10 cm cells) for routes to places, from collision.glb (navgrid.py)
Coordinates: the viewer turns every splat file 180 deg about z (3DGS convention), so the file gets F (R p + t) with F = diag(-1,-1,1)
while cameras/hotspots are written in room coordinates R p + t (measured with a test scene, see HANDOFF_V3.md section 9).
Two steps (the camera reader needs gsplat's examples + torch, the converter needs Node):
  python make_tour.py plan  <examples dir> <data dir (images/ + sparse/0)> <run out dir (full/, mesh/)> <tour dir>
  python make_tour.py build <run out dir> <tour dir> <viewer public dir> [splat-transform command]
Places (points of interest): nav.json (navgrid: the walkable grid, from collision.glb) + pois.json (the places; written by the
admin in the page with ?admin=1, or by the AI find) + the code in poi_core.js / poi_overlay.js, put into the page with OVERLAY:
search, a walkable route with the distance left, "You have reached your destination". No nav.json / pois.json: nothing shows."""
import json, os, re, shutil, subprocess, sys, numpy as np
F = np.diag([-1., -1, 1])

# Floor plan minimap (live position dot, clickable spots) + strip of real-photo thumbnails; clicking goes to that spot.
OVERLAY = """<style>
  /* SuperSplat viewer's design system (its index.css tokens): Arial, panels of 50 % black + 20 px blur, 16 px corners,
     1 px white-8 % borders, 34 px icon buttons (filled icon + 40 % black outline), keycap chips; our accent stays #e8a96b */
  :root{--nm-text:#e0dcdd;--nm-light:#fff;--nm-dark:#aaa;--nm-acc:#e8a96b;--nm-wall:#f1e9d8;--nm-panel:rgba(0,0,0,.5);--nm-line:rgba(255,255,255,.08)}
  .nm-ui,.nm-ui *{box-sizing:border-box;font-family:Arial,sans-serif;-webkit-user-select:none;user-select:none}
  .nm-panel{background:var(--nm-panel);backdrop-filter:blur(20px);-webkit-backdrop-filter:blur(20px);border:1px solid var(--nm-line);color:var(--nm-text)}
  .nm-btn{width:34px;height:34px;padding:0;margin:0;border:0;cursor:pointer;color:var(--nm-text);background:transparent;display:flex;align-items:center;justify-content:center}
  .nm-btn:hover{color:var(--nm-light)} .nm-btn svg{display:block}
  .nm-btn svg>g.s{fill:none;stroke:#000;stroke-width:2;stroke-linejoin:round;opacity:.4} .nm-btn svg>g.f{fill:currentColor;stroke:none}
  .nm-group{display:flex;background:rgba(0,0,0,.3);border-radius:6px}
  .nm-qrow button{flex:1;min-width:0;padding:0 4px;font-size:12px} .sse-settingsPanel .nm-qrow button.nm-on{background:var(--nm-acc)!important;color:#111!important;font-weight:600}
  body:has(.sse-settingsPanel:not(.sse-hidden)) #nm-strip,body:has(.sse-settingsPanel:not(.sse-hidden)) #nm-find{display:none!important}   /* the open Settings panel lay under the photo bar and the search box */
  .nm-key{display:inline-flex;align-items:center;justify-content:center;min-width:20px;height:20px;padding:0 5px;border-radius:4px;border:1px solid rgba(255,255,255,.14);border-bottom-color:rgba(255,255,255,.26);background:rgba(255,255,255,.08);color:var(--nm-light);font-size:11px}
  .nm-pill{height:34px;padding:0 20px;border:1px solid rgba(255,255,255,.1);border-radius:8px;font-size:13px;cursor:pointer;color:var(--nm-dark);background:rgba(255,255,255,.04);transition:background-color 250ms ease,color 250ms ease}
  .nm-pill:hover,.nm-pill.on{color:var(--nm-light);background:rgba(255,255,255,.1)}
  #nm-plan{position:fixed;left:max(16px,env(safe-area-inset-left));top:max(16px,env(safe-area-inset-top));width:min(30vw,260px);border-radius:16px;padding:8px;z-index:10}
  #nm-plan .wrap{position:relative;cursor:pointer;border-radius:10px;overflow:hidden}
  #nm-ovback{position:fixed;left:50%;bottom:96px;transform:translateX(-50%);z-index:25;display:none;min-height:44px;padding:0 20px;border-radius:22px;font-size:15px;font-weight:600;background:var(--nm-acc);color:#111;border:0;cursor:pointer;box-shadow:0 4px 16px rgba(0,0,0,.35)}
  body.nm-ov #nm-ovback{display:block} body.nm-ov #nm-strip,body.nm-ov #nm-jump{display:none!important}
  #nm-plan .bar{display:flex;justify-content:space-between;align-items:center;padding:4px 2px 0 6px;font-size:12px}
  .nm-svg{display:block;width:100%;height:auto;background:#141414}
  .nm-svg .wall{stroke:var(--nm-wall);stroke-linecap:square;fill:none}
  .nm-svg .wall.open{stroke-linecap:butt;opacity:.55}
  .nm-svg .wall.fill{fill:var(--nm-wall);fill-rule:evenodd;stroke:var(--nm-wall);stroke-width:1.5;stroke-linejoin:round}
  .nm-svg .spot{fill:var(--nm-acc);stroke:#fff;stroke-width:2;cursor:pointer} .nm-svg .spot:hover{fill:#ffc58a}
  .nm-svg .lbl{fill:#fff;font:bold 13px Arial,sans-serif;paint-order:stroke;stroke:rgba(0,0,0,.7);stroke-width:3px}
  .nm-svg .me{fill:var(--nm-acc);stroke:#fff;stroke-width:2} .nm-svg .cone{fill:var(--nm-acc);opacity:.5}
  #nm-strip{position:fixed;left:50%;transform:translateX(-50%);bottom:calc(max(16px,env(safe-area-inset-bottom)) + 72px);display:flex;gap:6px;z-index:10;max-width:calc(100vw - 32px);overflow-x:auto;padding:6px;border-radius:16px;scrollbar-width:none}
  #nm-strip button{border:1px solid rgba(255,255,255,.1);border-radius:8px;padding:0;background:#141414;cursor:pointer;position:relative;flex:none;overflow:hidden;transition:border-color 250ms ease}
  #nm-strip button:hover{border-color:var(--nm-acc)}
  #nm-strip img{width:96px;height:58px;object-fit:cover;display:block}
  #nm-strip span{position:absolute;left:0;right:0;bottom:0;padding:10px 6px 3px;color:#fff;font-size:11px;text-align:left;background:linear-gradient(transparent,rgba(0,0,0,.7))}
  #nm-jump{position:fixed;right:max(16px,env(safe-area-inset-right));bottom:calc(max(16px,env(safe-area-inset-bottom)) + 112px);z-index:10;display:none;width:52px;height:52px;border-radius:50%}
  #nm-jump svg{width:26px;height:26px}
  /* AR guide (ar.html): top right; shown only when the tour carries its AR map. The viewer's own AR button (the scan floating in
     front of the camera, not laid over the real room) is hidden then, so that "AR" means one thing */
  #nm-ar{position:fixed;right:max(16px,env(safe-area-inset-right));top:max(16px,env(safe-area-inset-top));z-index:10;display:none;align-items:center;gap:7px;height:40px;padding:0 15px 0 11px;border-radius:20px;font:600 13px Arial,sans-serif;cursor:pointer}
  #nm-ar svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linejoin:round;stroke-linecap:round}
  body.nm-has-ar .sse-viewer .sse-arMode{display:none!important}
  body:has(.sse-settingsPanel:not(.sse-hidden)) #nm-jump{display:none!important}
  #nm-fp,#nm-help{position:fixed;inset:0;z-index:30;display:none;align-items:center;justify-content:center;background:rgba(0,0,0,.25);backdrop-filter:blur(3px);-webkit-backdrop-filter:blur(3px)}
  #nm-fp .box{position:relative;width:min(92vw,980px);height:min(78vh,700px);border-radius:16px;overflow:hidden}
  #nm-fp .tog{position:absolute;left:12px;top:12px;z-index:2;display:flex;gap:4px}
  #nm-fp .tog .nm-pill{height:30px;padding:0 14px}
  #nm-fp .box.nm-panel,#nm-help .card.nm-panel{background:rgba(20,20,20,.86)}
  #nm-fp .x,#nm-help .x{position:absolute;right:10px;top:10px;z-index:2}
  #nm-fp .v2d,#nm-fp canvas{position:absolute;left:0;top:52px;right:0;bottom:36px;width:100%;height:calc(100% - 88px)} #nm-fp .v2d svg{width:100%;height:100%;background:none}
  #nm-fp .cap{position:absolute;left:0;right:0;bottom:12px;text-align:center;color:var(--nm-dark);font-size:12px}
  #nm-help .card{position:relative;width:340px;max-width:calc(100% - 32px);max-height:calc(100% - 32px);overflow-y:auto;padding:24px 20px 20px;border-radius:16px;display:flex;flex-direction:column;gap:14px;font-size:13px}
  #nm-help .title{font-size:16px;color:var(--nm-light);font-weight:bold} #nm-help .sub{color:var(--nm-dark);font-size:12px;margin-top:-8px}
  #nm-help h1{font-size:11px;font-weight:bold;text-transform:uppercase;letter-spacing:1px;color:var(--nm-acc);padding-bottom:6px;margin:0}
  #nm-help .sec{padding-top:12px;border-top:1px solid rgba(255,255,255,.06)}
  #nm-help .row{display:flex;justify-content:space-between;align-items:center;gap:16px;min-height:28px;font-size:12px}
  #nm-help .keys{display:flex;gap:3px;align-items:center;color:var(--nm-dark);font-size:11px}
  #nm-help .go{align-self:stretch} #nm-twin{display:contents} #nm-twin .keys{text-align:right;white-space:normal;justify-content:flex-end} #nm-twin .row span:first-child{flex:none;max-width:46%}
  #nm-twin details{font-size:12px;color:var(--nm-dark)} #nm-twin summary{cursor:pointer;padding:2px 0 6px} #nm-twin details .row{min-height:22px}
  #nm-find{position:fixed;left:50%;bottom:calc(max(16px,env(safe-area-inset-bottom)) + 156px);transform:translateX(-50%);width:min(80vw,340px);z-index:11;font:13px Arial,sans-serif;color:var(--nm-text);display:none}
  #nm-q{width:100%;padding:9px 12px;border-radius:8px;border:1px solid rgba(255,255,255,.1);background:var(--nm-panel);backdrop-filter:blur(20px);color:#fff;font:inherit;outline:none}
  #nm-hits{display:flex;flex-direction:column-reverse;gap:4px;margin-bottom:6px;max-height:50vh;overflow-y:auto}
  #nm-hits button,#nm-card{display:flex;align-items:center;gap:8px;background:rgba(0,0,0,.6);border:1px solid rgba(255,255,255,.1);border-radius:8px;color:var(--nm-text);font:inherit;padding:4px;cursor:pointer;text-align:left}
  #nm-hits button.info{cursor:default;background:rgba(232,169,107,.16);border-color:rgba(232,169,107,.5);padding:6px 10px} #nm-hits button.info small{color:var(--nm-text)}
  #nm-hits small em{color:var(--nm-acc);font-style:normal;font-weight:600}
  .nm-svg .qring{fill:rgba(232,169,107,.12);stroke:var(--nm-acc);stroke-dasharray:6 5} .nm-svg .poi.qhit{stroke:#fff!important;fill:var(--nm-acc)!important}
  .nm-svg .obst{fill:rgba(230,70,60,.55);stroke:#ff8a80;stroke-width:2} .nm-svg .walkmap{image-rendering:pixelated;pointer-events:none}
  #nm-path .qr{fill:rgba(232,169,107,.10);stroke:#e8a96b;stroke-width:2.5;stroke-dasharray:10 7} #nm-path .ob{fill:rgba(230,70,60,.35);stroke:#ff6f61;stroke-width:2.5}
  body:has(#nm-fp[style*="flex"]) #nm-toast{top:auto;bottom:calc(max(16px,env(safe-area-inset-bottom)) + 16px)}   /* over the plan: at the bottom, not on it */
  #nm-fptools{position:absolute;left:120px;top:12px;z-index:2;display:flex;gap:4px;flex-wrap:wrap} #nm-fptools .nm-pill{height:30px;padding:0 12px}
  @media (max-width:700px){#nm-fptools{left:12px;right:12px;top:48px} #nm-fp .v2d,#nm-fp canvas{top:88px;height:calc(100% - 124px)}}   /* phones: a row of their own, under 2D / 3D and the close button */
  #nm-fptools .nm-pill.on{background:var(--nm-acc);color:#111} #nm-fp.nm-obmode .v2d{cursor:crosshair}
  #nm-hits img,#nm-card img{width:44px;height:44px;object-fit:cover;border-radius:5px;flex:none}
  #nm-card{position:fixed;z-index:11;display:none;max-width:260px;padding:6px 8px}
  #nm-card b{display:block} #nm-card small{color:var(--nm-dark)}
  /* places (poi_overlay.js): pins in the 3D view, the route line, the route bar, the arrival message, the admin panel */
  #nm-pins{position:fixed;inset:0;z-index:9;pointer-events:none;overflow:hidden}
  .nm-pin{position:absolute;left:0;top:0;transform:translate(-9999px,0);display:flex;flex-direction:column;align-items:center;gap:3px;pointer-events:auto;cursor:pointer;border:0;background:none;padding:0;margin:0;color:#fff;font:bold 12px Arial,sans-serif;will-change:transform}
  .nm-pin i{display:block;width:20px;height:20px;border-radius:50% 50% 50% 0;transform:rotate(-45deg);background:var(--nm-acc);border:2px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,.5)}
  .nm-pin.ai i{background:#7fc8ff} .nm-pin.sel i{background:#fff;border-color:var(--nm-acc)}
  .nm-pin.help i{background:#ffd36b;border-radius:50%;transform:none;position:relative} .nm-pin.help i::after{content:'?';position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#3a2a10;font:900 14px Arial,sans-serif}
  .nm-pin span{order:-1;padding:2px 7px;border-radius:8px;background:rgba(0,0,0,.6);white-space:nowrap;max-width:160px;overflow:hidden;text-overflow:ellipsis}
  .nm-pin.far span{display:none} .nm-pin.goal i{animation:nmpulse 1s ease-in-out infinite}
  /* help annotation menu card: anchored over its pin in the 3D view, opened by tapping the help pin */
  #nm-ms{position:fixed;right:max(16px,env(safe-area-inset-right));bottom:calc(max(16px,env(safe-area-inset-bottom)) + 76px);z-index:10;display:flex;align-items:center;justify-content:center;width:44px;height:44px;border-radius:50%}
  #nm-ms svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linejoin:round;stroke-linecap:round} #nm-ms.on{color:#1a1208;background:var(--nm-acc)}
  body:has(.sse-settingsPanel:not(.sse-hidden)) #nm-ms,body:has(#nm-fp[style*="flex"]) #nm-ms,body:not(.namma-show) #nm-ms{display:none}
  #nm-msv{position:fixed;inset:0;width:100%;height:100%;z-index:9;pointer-events:none} #nm-msv line{stroke:var(--nm-acc);stroke-width:3;stroke-linecap:round;display:none;filter:drop-shadow(0 0 2px rgba(0,0,0,.8))}
  #nm-msv circle{fill:var(--nm-acc);stroke:#1a1208;stroke-width:2;display:none}
  #nm-msl{position:fixed;left:0;top:0;z-index:11;display:none;align-items:center;gap:8px;padding:6px 12px;border-radius:14px;pointer-events:auto;white-space:nowrap}
  #nm-msl b{font:700 16px Arial,sans-serif;color:var(--nm-light)} #nm-msl span{display:flex;gap:6px} body.nm-measuring canvas{cursor:crosshair}
  #nm-act{position:fixed;left:50%;bottom:calc(max(16px,env(safe-area-inset-bottom)) + 92px);transform:translateX(-50%);z-index:13;display:none;align-items:center;gap:12px;padding:8px 8px 8px 16px;border-radius:18px;max-width:calc(100vw - 24px);pointer-events:auto}
  #nm-act span{display:flex;flex-direction:column;min-width:0} #nm-act b{font:700 14px Arial,sans-serif;color:var(--nm-text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:46vw}
  #nm-act small{font:12px Arial,sans-serif;color:var(--nm-dark);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:46vw} #nm-act small:empty{display:none} body:has(#nm-act[style*="flex"]) #nm-strip{display:none!important}
  #nm-act .nm-pill{height:40px;padding:0 18px;font-size:14px;white-space:nowrap} #nm-actgo,#nm-rlink{background:var(--nm-acc);color:#1a1208;font-weight:700} #nm-actgo:hover,#nm-rlink:hover{background:#f2bd88;color:#1a1208}
  #nm-hcard{position:fixed;left:0;top:0;z-index:12;display:none;flex-direction:column;gap:6px;width:min(300px,86vw);max-height:46vh;padding:12px 14px;pointer-events:auto;transform:translate(-9999px,0)}
  #nm-hcard h2{margin:0;padding-right:22px;font:700 15px Arial,sans-serif;color:var(--nm-text)}
  #nm-hcard .bd{margin:0;overflow:auto;font:13px/1.45 Arial,sans-serif;color:var(--nm-text);white-space:pre-wrap;-webkit-user-select:text;user-select:text}
  #nm-hcard .nm-btn.x{position:absolute;top:6px;right:6px}
  #nm-hcard::after{content:'';position:absolute;left:24px;bottom:-9px;width:16px;height:16px;background:inherit;border:inherit;border-top:0;border-left:0;transform:rotate(45deg)}
  @keyframes nmpulse{0%{box-shadow:0 0 0 0 rgba(232,169,107,.9)}100%{box-shadow:0 0 0 16px rgba(232,169,107,0)}}
  #nm-path{position:fixed;inset:0;width:100%;height:100%;z-index:8;pointer-events:none}
  /* the route: a semi-transparent white band on the floor with arrow heads (rv, cv); the part behind a wall is a dashed
     ghost (rh, ch) with a tag where it goes out of sight */
  #nm-path path{stroke-linejoin:round}
  #nm-path .rv{fill:rgba(255,255,255,.42);stroke:rgba(255,255,255,.9);stroke-width:1.5;filter:drop-shadow(0 1px 5px rgba(0,0,0,.4))} #nm-path .cv{fill:rgba(255,255,255,.97);stroke:none}
  #nm-path .rh{fill:rgba(255,255,255,.07);stroke:rgba(255,255,255,.8);stroke-width:2;stroke-dasharray:9 8} #nm-path .ch{fill:none;stroke:rgba(255,255,255,.65);stroke-width:1.5;stroke-dasharray:4 5}
  #nm-behind{position:fixed;left:0;top:0;z-index:9;pointer-events:none;display:none;padding:3px 9px;border-radius:10px;font:600 11px Arial,sans-serif;color:#fff;background:rgba(20,24,30,.74);border:1px dashed rgba(255,255,255,.75);white-space:nowrap}
  @keyframes nmdash{to{stroke-dashoffset:-24}}
  .nm-svg .route{fill:none;stroke:var(--nm-acc);stroke-linecap:round;stroke-linejoin:round;pointer-events:none}
  .nm-svg .poi{fill:#fff;stroke:var(--nm-acc);cursor:pointer} .nm-svg .poi.ai{stroke:#7fc8ff} .nm-svg .poi.goal{fill:var(--nm-acc);stroke:#fff}
  #nm-route{position:fixed;left:50%;top:calc(max(16px,env(safe-area-inset-top)) + 48px);transform:translateX(-50%);z-index:12;display:none;align-items:center;gap:10px;padding:6px 6px 6px 12px;border-radius:16px;font-size:13px;max-width:calc(100vw - 32px)}
  #nm-route .arr{width:26px;height:26px;flex:none;color:var(--nm-acc);transition:transform .2s} #nm-route .arr svg{display:block;width:26px;height:26px;fill:currentColor}
  #nm-route b{display:block;color:var(--nm-light);max-width:38vw;overflow:hidden;text-overflow:ellipsis;white-space:nowrap} #nm-route small{color:var(--nm-dark)}
  #nm-route>span:nth-child(2){min-width:0} #nm-route .nm-pill{height:28px;padding:0 10px;font-size:12px;white-space:nowrap;flex:none} #nm-rsf.on{background:var(--nm-acc);color:#111} #nm-rsay.on{background:var(--nm-acc);color:#111} #nm-route #nm-rnext{display:block;color:var(--nm-acc);font-weight:600;margin-top:1px} #nm-route #nm-rnext:empty{display:none}
  #nm-toast{position:fixed;left:50%;top:22%;transform:translateX(-50%);z-index:35;display:none;padding:14px 20px;border-radius:16px;font-size:15px;color:#fff;text-align:center;width:max-content;max-width:min(88vw,420px);pointer-events:none}
  #nm-toast.ok{border-color:var(--nm-acc);background:rgba(20,20,20,.86)}
  #nm-admin{position:fixed;right:max(16px,env(safe-area-inset-right));top:max(16px,env(safe-area-inset-top));width:min(88vw,300px);max-height:calc(100vh - 150px);overflow-y:auto;z-index:12;border-radius:16px;padding:12px;font-size:12px;display:flex;flex-direction:column;gap:8px}
  #nm-admin h1{font-size:13px;margin:0;color:var(--nm-light);display:flex;justify-content:space-between;align-items:center} #nm-admin h1 small{color:var(--nm-acc);font-weight:normal}
  #nm-admin .r{display:flex;gap:6px;flex-wrap:wrap} #nm-admin .nm-pill{height:30px;padding:0 10px;font-size:12px;flex:1 1 auto} #nm-admin .nm-pill:disabled{opacity:.4;cursor:default}
  #nm-admin input,#nm-admin select,#nm-admin textarea{width:100%;padding:7px 8px;border-radius:8px;border:1px solid rgba(255,255,255,.14);background:rgba(0,0,0,.35);color:#fff;font:12px Arial,sans-serif;outline:none;-webkit-user-select:text;user-select:text}
  #nm-admin textarea{resize:vertical;min-height:44px} #nm-admin label{display:flex;flex-direction:column;gap:3px;color:var(--nm-dark)}
  #nm-admin>*{flex:none} /* a short window: the panel scrolls, its parts keep their height (the list had shrunk to nothing) */
  #nm-admin .list{display:flex;flex-direction:column;gap:3px;max-height:150px;overflow-y:auto}
  #nm-admin .list button{display:flex;justify-content:space-between;gap:8px;text-align:left;padding:6px 8px;border-radius:8px;border:1px solid rgba(255,255,255,.08);background:rgba(255,255,255,.04);color:var(--nm-text);font:12px Arial,sans-serif;cursor:pointer}
  #nm-admin .list button.on{border-color:var(--nm-acc);color:#fff} #nm-admin .list small{color:var(--nm-dark)}
  #nm-admin .st{color:var(--nm-dark);line-height:1.35;-webkit-user-select:text;user-select:text} #nm-admin .sec{border-top:1px solid rgba(255,255,255,.08);padding-top:8px;display:flex;flex-direction:column;gap:6px}
  body.nm-place canvas{cursor:crosshair!important} body.nm-paint canvas{cursor:none!important;touch-action:none}
  @media (max-width:640px),(pointer:coarse){#nm-strip{display:none!important}#nm-plan{width:42vw;padding:6px}body.nm-walk #nm-jump{display:flex}
    /* phones: the walk joystick (bottom left) and jump button (bottom right) own the bottom, and the keyboard would cover a
       box there: search sits top right under "Ask NAMMA", its results drop down (owner's iPhone, 29 Nov) */
    #nm-find{top:calc(max(16px,env(safe-area-inset-top)) + 112px);bottom:auto;left:auto;right:16px;transform:none;width:calc(58vw - 40px)}
    #nm-hits{position:absolute;top:100%;left:0;right:0;margin:6px 0 0;flex-direction:column;max-height:45vh}
    /* phones: the route bar goes up too, under the floor plan and the search box: at the bottom it covered the joystick
       (measured 29 Nov at 375 x 812: route bar y 630-678, joystick y 620-724) */
    #nm-ms{bottom:calc(max(16px,env(safe-area-inset-bottom)) + 176px)}
    #nm-act{left:12px;right:12px;top:calc(max(16px,env(safe-area-inset-top)) + 160px);bottom:auto;transform:none;max-width:none} #nm-act span{flex:1} #nm-act b,#nm-act small{max-width:none}
    #nm-route{left:12px;right:12px;top:calc(max(16px,env(safe-area-inset-top)) + 160px);bottom:auto;transform:none;max-width:none;flex-wrap:wrap;row-gap:6px} #nm-route>span:nth-child(2){flex:1 1 calc(100% - 80px)} #nm-route b{max-width:none}
    #nm-route>.nm-pill{order:3} #nm-route>.nm-btn{order:2} #nm-route>.nm-pill:not([style*="none"]){margin-left:0}   /* 12 Dec: name, distance and the next turn on the first row, the buttons under them (three pills had crushed the text to nothing) */
    #nm-admin{top:auto;bottom:calc(max(16px,env(safe-area-inset-bottom)) + 170px);max-height:44vh}}
  /* ---- 10 Dec, UX pass after an independent audit of the trial (laptop 2000x1200, phone 390x844; docs/ROUND3_LOG.md).
     Measured there: 27 controls visible at rest on a laptop, 19 of them under 44 px; four ways to switch spots; three help
     buttons, two with the same icon; the search box floating in the scene 10 px above the photo strip; operator tools in
     every visitor's floor plan. Rules applied: one place per kind of control, the centre of the scene stays empty,
     targets of 44 px on touch screens, nothing shown that the visitor cannot use, the page says what it is doing. */
  .sse-annotationNav,.sse-annotationPrev,.sse-annotationNext,.sse-controlsButton{display:none!important}  /* spots: the photo strip and the plan; help: one button, the viewer's "i" */
  #nm-helpbtn{display:none}
  #nm-find{top:max(16px,env(safe-area-inset-top));bottom:auto;width:min(420px,36vw);transition:opacity .4s}   /* search: top centre, where the eye starts; results drop down */
  #nm-q{height:44px;padding:0 14px;border-radius:12px;font-size:15px;border-color:rgba(255,255,255,.22);background:rgba(17,17,17,.78)}
  #nm-q::placeholder{color:#d2d2d2;opacity:1} #nm-q:focus{border-color:var(--nm-acc)}
  #nm-hits{position:absolute;top:100%;left:0;right:0;margin:6px 0 0;flex-direction:column;max-height:50vh}
  #nm-route{top:calc(max(16px,env(safe-area-inset-top)) + 60px);z-index:31}                 /* under the search box; above the open floor plan (phone: "Take me there" was behind it) */
  #nm-strip,#nm-ms{transition:opacity .4s}
  body.nm-idle #nm-strip,body.nm-idle #nm-ms,body.nm-idle #nm-find,body.nm-painting #nm-strip,body.nm-painting #nm-find{opacity:0;pointer-events:none}   /* ours leave with the viewer's own bar after a few idle seconds */
  #nm-help .go{min-height:48px;font-size:15px;font-weight:600;background:var(--nm-acc);color:#111;border-color:transparent}
  #nm-twind{border-top:1px solid rgba(255,255,255,.1);padding-top:10px} #nm-twind summary{cursor:pointer;color:var(--nm-text);font-size:13px;min-height:28px}
  #nm-twind:not(:has(#nm-twin>*)){display:none}
  @media (max-width:640px),(pointer:coarse){
    #nm-find{left:16px;right:16px;width:auto;transform:none;top:max(12px,env(safe-area-inset-top))}   /* phone: the whole top row, 44 px high, nothing clipped */
    #nm-plan{top:calc(max(12px,env(safe-area-inset-top)) + 56px)} #nm-ar{top:calc(max(12px,env(safe-area-inset-top)) + 56px)}
    body.nm-routing #nm-plan,body.nm-routing #nm-ar{top:calc(max(12px,env(safe-area-inset-top)) + 60px + var(--nm-rh,96px) + 8px)}   /* 12 Dec: the route bar covered the plan and the AR button */
    /* the assistant on a phone (10 Dec): its button sat on the AR button, its open panel left the plan peeking out above it and
       the loading pill lay across the answer. Button under the AR button; while the panel is open it has the space below the
       search box to itself and the pill waits at the bottom. (agent_overlay.js adds its styles later: `body` makes these win.) */
    body #nm-askbtn{top:calc(max(12px,env(safe-area-inset-top)) + 104px);height:44px}
    body #nm-agent{top:calc(max(12px,env(safe-area-inset-top)) + 116px);left:16px;right:16px;width:auto;max-height:min(52vh,480px)}   /* under the route bar's row: a route the assistant starts must not cover its header and close button */
    body #nm-agent .ic{width:44px;height:44px} body #nm-agent .mic{min-width:44px;min-height:44px}
    body.nm-asking #nm-plan,body.nm-asking #nm-ar,body.nm-asking #nm-askbtn{display:none!important}
    body.nm-asking #nm-sharp{top:auto;bottom:calc(max(12px,env(safe-area-inset-bottom)) + 84px);transform:translateX(-50%)}
    #nm-plan .nm-btn{min-width:44px;min-height:44px} .sse-ui button{min-width:40px;min-height:40px}}
</style>
<svg width="0" height="0" style="position:absolute" aria-hidden="true">
  <symbol id="nmPlanIcon" viewBox="0 0 24 24"><path fill-rule="evenodd" d="M4 3h16a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zm1 2v14h6v-5h2v5h6v-6h-4v-2h4V5h-8v4h-2V5H5z"/></symbol>
  <symbol id="nmExpandIcon" viewBox="0 0 24 24"><path d="M14 3h7v7h-2V6.41l-4.29 4.3-1.42-1.42L17.59 5H14V3zM3 14h2v3.59l4.29-4.3 1.42 1.42L6.41 19H10v2H3v-7z"/></symbol>
  <symbol id="nmKeysIcon" viewBox="0 0 24 24"><path d="M20 5H4a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2zm-9 3h2v2h-2V8zm0 3h2v2h-2v-2zM8 8h2v2H8V8zm0 3h2v2H8v-2zm-1 2H5v-2h2v2zm0-3H5V8h2v2zm9 7H8v-2h8v2zm0-4h-2v-2h2v2zm0-3h-2V8h2v2zm3 3h-2v-2h2v2zm0-3h-2V8h2v2z"/></symbol>
  <symbol id="nmUpIcon" viewBox="0 0 24 24"><path d="M12 7.6l7 7-1.6 1.6-5.4-5.4-5.4 5.4L5 14.6z"/></symbol>
  <symbol id="nmCloseIcon" viewBox="0 0 24 24"><path d="M19 6.41 17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/></symbol>
  <symbol id="nmJumpIcon" viewBox="0 0 24 24"><path d="M12 3l6.5 6.5h-4.25V15h-4.5V9.5H5.5L12 3zM5 18h14v2.5H5z"/></symbol>
</svg>
<svg id="nm-path" aria-hidden="true"><path class="rh"/><path class="ch"/><path class="rv"/><path class="cv"/><path class="qr"/><path class="ob"/></svg><div id="nm-behind">behind this wall</div>
<div class="nm-ui">
<div id="nm-pins"></div>
<div id="nm-route" class="nm-panel"><span class="arr" id="nm-rarr"><svg viewBox="0 0 24 24"><path d="M12 3l7 9h-4.5v9h-5v-9H5z"/></svg></span><span><b id="nm-rname"></b><small id="nm-rdist"></small><small id="nm-rnext" aria-live="polite"></small></span>
  <button class="nm-pill" id="nm-rsf" style="display:none" title="Routes without steps or steep ramps" aria-pressed="false">Avoid steps</button><button class="nm-pill" id="nm-rsay" title="Read the turns aloud" aria-pressed="false">Voice</button><button class="nm-pill" id="nm-rgo" style="display:none">Take me there</button><button class="nm-pill on" id="nm-rlink" style="display:none"></button><button class="nm-pill" id="nm-rview" style="display:none">View</button><button class="nm-btn" id="nm-rx" title="Stop the route"><svg width="22" height="22"><g class="s"><use href="#nmCloseIcon"/></g><g class="f"><use href="#nmCloseIcon"/></g></svg></button></div>
<div id="nm-toast" class="nm-panel" role="status"></div>
<div id="nm-find"><div id="nm-hits"></div><input id="nm-q" type="search" placeholder="Search the room: sofa, lamp, bag ..." autocomplete="off" aria-label="Search this place"></div>
<div id="nm-card" class="nm-panel"></div>
<button class="nm-btn nm-panel" id="nm-ms" title="Measure a distance" aria-label="Measure a distance" aria-pressed="false"><svg viewBox="0 0 24 24"><path d="M3 16.5L16.5 3 21 7.5 7.5 21zM7 12.5l1.8 1.8M10 9.5l2.6 2.6M13 6.5l1.8 1.8"/></svg></button>
<svg id="nm-msv"><line/><circle r="6"/><circle r="6"/></svg>
<div id="nm-msl" class="nm-panel"><b></b><span><button class="nm-pill" id="nm-mss">Set scale</button><button class="nm-pill" id="nm-msc">Add check</button></span></div>
<div id="nm-act" class="nm-panel" role="dialog" aria-label="At this place"><span><b></b><small></small></span><button class="nm-pill on" id="nm-actgo"></button><button class="nm-btn" id="nm-actx" title="Close"><svg width="22" height="22"><g class="s"><use href="#nmCloseIcon"/></g><g class="f"><use href="#nmCloseIcon"/></g></svg></button></div>
<div id="nm-hcard" class="nm-panel"><button class="nm-btn x" id="nm-hcx" title="Close"><svg width="20" height="20" viewBox="0 0 24 24"><g class="s"><use href="#nmCloseIcon"/></g><g class="f"><use href="#nmCloseIcon"/></g></svg></button><h2></h2><div class="bd"></div></div>
<div id="nm-plan" class="nm-panel"><div class="wrap" id="nm-mini"></div><div class="bar"><span>Floor plan</span><span class="nm-group">
  <button class="nm-btn" id="nm-adminbtn" title="Admin: places and collision"><svg width="20" height="20" viewBox="0 0 24 24"><path fill="currentColor" d="M3 17.2V21h3.8L17.8 9.9l-3.7-3.7L3 17.2zM20.7 7a1 1 0 000-1.4l-2.3-2.3a1 1 0 00-1.4 0l-1.8 1.8 3.7 3.7L20.7 7z"/></svg></button>
  <button class="nm-btn" id="nm-helpbtn" title="Controls (?)"><svg width="24" height="24"><g class="s"><use href="#nmKeysIcon"/></g><g class="f"><use href="#nmKeysIcon"/></g></svg></button>
  <button class="nm-btn" id="nm-ovw" title="See the whole room from outside" style="display:none"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M4 7.5l8 4.5 8-4.5M12 12v9"/></svg></button>
  <button class="nm-btn" id="nm-exp" title="Open floor plan"><svg width="20" height="20" viewBox="0 0 24 24"><g class="s"><use href="#nmExpandIcon"/></g><g class="f"><use href="#nmExpandIcon"/></g></svg></button></span></div></div>
<div id="nm-strip" class="nm-panel"></div>
<button id="nm-ovback">Back inside</button>
<button class="nm-panel" id="nm-ar" title="AR guide: see the route laid over the real room (Android phone, standing in this room)"><svg viewBox="0 0 24 24"><path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M4 7.5l8 4.5 8-4.5M12 12v9"/></svg>AR</button>
<button class="nm-btn nm-panel" id="nm-jump" title="Jump" aria-label="Jump"><svg viewBox="0 0 24 24"><g class="s"><use href="#nmJumpIcon"/></g><g class="f"><use href="#nmJumpIcon"/></g></svg></button>
<div id="nm-fp"><div class="box nm-panel"><button class="nm-btn x" id="nm-fpx" title="Close"><svg width="24" height="24"><g class="s"><use href="#nmCloseIcon"/></g><g class="f"><use href="#nmCloseIcon"/></g></svg></button>
  <div class="tog"><button class="nm-pill on" data-m="2d">2D</button><button class="nm-pill" data-m="3d">3D</button></div>
  <div class="v2d" id="nm-fp2d"></div><canvas id="nm-fp3d" style="display:none"></canvas><div class="cap" id="nm-fpcap">Choose a point to go there</div></div></div>
<div id="nm-help"><div class="card nm-panel"><button class="nm-btn x" id="nm-hx" title="Close"><svg width="24" height="24"><g class="s"><use href="#nmCloseIcon"/></g><g class="f"><use href="#nmCloseIcon"/></g></svg></button>
  <div class="title">How to explore</div><div class="sub" id="nm-hsub"></div><div id="nm-rows"></div><details id="nm-twind"><summary>About this 3D model</summary><div id="nm-twin"></div></details><button class="nm-pill go on" id="nm-hgo">Start exploring</button></div></div>
</div>
<script type="module">
  const o = await (await fetch('./overlay.json')).json(); const f = o.floor;
  let wj = null; try { wj = await (await fetch('./walls.json')).json(); } catch (e) {}
  if (wj && wj.body > 0.09 && wj.body < 0.4) { window.nammaBody = wj.body; const w0 = window.nammaWalk; if (w0 && typeof w0.capsuleRadius === 'number') w0.capsuleRadius = wj.body; }   // a hall of tiers: a body that fits between its rows
  const walls = (wj && wj.walls) || [], H = (wj && wj.height) || 2.5;
  const openW = (wj && wj.open) || [], outline = (wj && wj.outline && wj.outline.length > 2) ? wj.outline : null;   // sides never filmed; the closed outline
  const inOutline = (x, z) => { if (!outline) return true; let c = false;                    // inside the room's outline (even-odd)
    for (let i = 0, j = outline.length - 1; i < outline.length; j = i++) { const a = outline[i], b = outline[j];
      if ((a[1] > z) !== (b[1] > z) && x < (b[0] - a[0]) * (z - a[1]) / (b[1] - a[1]) + a[0]) c = !c; } return c; };
  const box = (wj && wj.box) || [f.x0, 0, f.z0, f.x0 + f.w / f.px, H, f.z0 + f.h / f.px];
  const go = (i) => { try { window.viewer.selectAnnotation(i); } catch (e) {} };
  const P = (x, z) => [(x - f.x0) * f.px, (z - f.z0) * f.px];                              // room metres -> floor-plan pixels
  // nothing that is not needed for the first picture is fetched before it (10 Dec: the 426 kB floor-plan picture and the spot
  // photos were downloaded ahead of the room itself on a slow line)
  const whenShown = (fn) => { const k = setInterval(() => { if (document.body.classList.contains('namma-show')) { clearInterval(k); fn(); } }, 200); };
  const NS = 'http://www.w3.org/2000/svg', el = (t, a, p) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (p) p.appendChild(e); return e; };
  // 2D plan: the top-down picture (dimmed), solid cream walls, spots; `big` adds labels
  function plan2d(big) {
    const sv = el('svg', { viewBox: `0 0 ${f.w} ${f.h}`, class: 'nm-svg', preserveAspectRatio: 'xMidYMid meet' });
    { const im = el('image', { x: 0, y: 0, width: f.w, height: f.h, opacity: 0.42 }, sv); whenShown(() => im.setAttribute('href', './floorplan.png')); }
    // walls of any shape (walls.json `shapes`, 16 Dec): each a closed footprint, filled; a ring's inside stays open (even-odd).
    // Their edges are also in `walls` for the 3D plan and the routes: here only the outline's own lines (the first `own`) are stroked.
    const shp = (wj && Array.isArray(wj.shapes)) ? wj.shapes : [], own = (wj && Number.isInteger(wj.own)) ? wj.own : walls.length;
    if (shp.length) el('path', { d: shp.map(s => 'M' + s.map(p => P(p[0], p[1]).map(v => v.toFixed(1)).join(' ')).join('L') + 'Z').join(''), class: 'wall fill' }, sv);
    walls.slice(0, own).forEach(w => { const [a, b] = P(w[0], w[1]), [c, d] = P(w[2], w[3]); el('line', { x1: a, y1: b, x2: c, y2: d, class: 'wall', 'stroke-width': Math.max(4, 0.13 * f.px) }, sv); });
    openW.forEach(w => { const [a, b] = P(w[0], w[1]), [c, d] = P(w[2], w[3]), t = Math.max(2, 0.05 * f.px);   // not filmed: a thin dashed side, never a solid wall
      el('line', { x1: a, y1: b, x2: c, y2: d, class: 'wall open', 'stroke-width': t, 'stroke-dasharray': `${3 * t} ${3 * t}` }, sv); });
    const r = Math.max(7, 0.16 * f.px) * (big ? 1 : 1.25);
    o.spots.forEach((s, i) => { const [x, y] = P(s.x, s.z); const c = el('circle', { cx: x, cy: y, r, class: 'spot' }, sv); c.onclick = (e) => { e.stopPropagation(); go(i); closeFp(); };
      el('title', {}, c).textContent = s.title;
      if (big) { const t = el('text', { x, y: y - r - 6, 'text-anchor': 'middle', class: 'lbl' }, sv); t.textContent = s.title; t.__dot = c; } });
    // where the visitor is: shown once the camera is known (before, it sat half off the plan at its top-left corner)
    const cone = el('path', { class: 'cone', style: 'display:none' }, sv), me = el('circle', { r: r * 0.85, class: 'me', style: 'display:none' }, sv);
    return { sv, cone, me };
  }
  // 29 Nov, tester: "Spot 2Spot 4" (two labels side by side), Spot 1 and Spot 6 on top of each other (filmed 15 cm apart).
  // declutter: dots closer than their size are pushed apart just enough to tap each; each label then takes the first side
  // (above, below, right, left) where it covers no other label or dot and stays inside the plan, else the least covered.
  // items: {x, y, r, w, h}; moves x, y and adds lx, ly (label centre). For the 2D plans (plan units) and the 3D plan (pixels).
  const declutter = (items, gap, W, Hh) => {
    for (let it = 0; it < 40; it++) { let moved = false;
      for (let i = 0; i < items.length; i++) for (let j = i + 1; j < items.length; j++) { const a = items[i], b = items[j];
        let dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy); const m = a.r + b.r + gap;
        if (d < m) { if (d < 1e-6) { dx = 1; dy = 0.3; d = Math.hypot(dx, dy); } const k = (m - d) / 2 / d; a.x -= dx * k; a.y -= dy * k; b.x += dx * k; b.y += dy * k; moved = true; } }
      if (!moved) break; }
    const taken = items.map((a) => [a.x - a.r, a.y - a.r, a.x + a.r, a.y + a.r]);
    const cost = (q) => taken.reduce((n, b) => n + Math.max(0, Math.min(q[2], b[2]) - Math.max(q[0], b[0])) * Math.max(0, Math.min(q[3], b[3]) - Math.max(q[1], b[1])), 0)
      + ((q[0] < 0 || q[1] < 0 || q[2] > W || q[3] > Hh) ? 1e9 : 0);
    items.forEach((a) => { if (!a.w) return; const g = gap;
      const up = a.y - a.r - g - a.h / 2, dn = a.y + a.r + g + a.h / 2, rt = a.x + a.r + g + a.w / 2, lf = a.x - a.r - g - a.w / 2, H2 = a.h + g;   // sides, corners, then a row further out
      const at = [[a.x, up], [a.x, dn], [rt, a.y], [lf, a.y], [rt - a.r, up], [lf + a.r, up], [rt - a.r, dn], [lf + a.r, dn], [a.x, up - H2], [a.x, dn + H2], [rt - a.r, up - H2], [lf + a.r, up - H2], [rt - a.r, dn + H2], [lf + a.r, dn + H2]];
      let best = null, bc = Infinity; for (const [x, y] of at) { const q = [x - a.w / 2, y - a.h / 2, x + a.w / 2, y + a.h / 2], c = cost(q); if (c < bc) { bc = c; best = [x, y, q]; } if (!c) break; }
      a.lx = best[0]; a.ly = best[1]; taken.push(best[2]); });
    return items; };
  // a 2D plan's dots (spots and places) and their labels, laid out again from their true positions each time
  const relabel = (sv) => { const dots = [...sv.querySelectorAll('circle.spot, circle.poi')], lbls = new Map();
    sv.querySelectorAll('text.lbl').forEach((t) => { if (t.__dot) lbls.set(t.__dot, t); });
    const items = dots.map((c) => { if (c.dataset.x == null) { c.dataset.x = c.getAttribute('cx'); c.dataset.y = c.getAttribute('cy'); }
      const t = lbls.get(c), fs = 13, w = t ? (t.textContent.length * fs * 0.62 + 4) : 0;
      return { c, t, x: +c.dataset.x, y: +c.dataset.y, r: +c.getAttribute('r') + 1, w, h: t ? fs + 3 : 0 }; });
    declutter(items, Math.max(2, 0.03 * f.px), f.w, f.h).forEach((a) => { a.c.setAttribute('cx', a.x); a.c.setAttribute('cy', a.y);
      if (a.t) { a.t.setAttribute('x', a.lx); a.t.setAttribute('y', a.ly); a.t.setAttribute('dominant-baseline', 'central'); } }); };
  const mini = plan2d(false); document.getElementById('nm-mini').appendChild(mini.sv); relabel(mini.sv);
  const camState = () => { const av = window.nammaAvatar; if (av && av.eye) return av.eye;   // third-person view: where the person stands, not the camera behind them
    const app = window.app; if (!app) return null; const c = app.root.findComponents('camera')[0]; if (!c) return null;
    const p = c.entity.getPosition(), fw = c.entity.forward; return { x: p.x, y: p.y, z: p.z, fx: fw.x, fz: fw.z }; };
  const putMe = (m) => { const c = camState(); if (!c) return; const [x, y] = P(c.x, c.z), L = 0.9 * f.px, a = Math.atan2(c.fz, c.fx), s = 0.55;
    m.me.setAttribute('cx', x); m.me.setAttribute('cy', y); m.me.style.display = m.cone.style.display = '';
    m.cone.setAttribute('d', `M${x},${y} L${x + L * Math.cos(a - s)},${y + L * Math.sin(a - s)} A${L},${L} 0 0 1 ${x + L * Math.cos(a + s)},${y + L * Math.sin(a + s)} Z`); };
  // spots bar at the bottom (laptops; hidden on phones, where the floor plan is the way to jump)
  o.spots.forEach((s, i) => { const b = document.createElement('button'); b.title = s.title; b.innerHTML = `<img data-src="./${s.thumb}" alt=""><span>${s.title}</span>`; b.onclick = () => go(i); document.getElementById('nm-strip').appendChild(b); });
  whenShown(() => document.querySelectorAll('#nm-strip img[data-src]').forEach((im) => { im.src = im.dataset.src; }));
  // full floor plan: 2D / 3D (solid walls, drag to rotate), click a point to enter
  const fp = document.getElementById('nm-fp'), v2 = document.getElementById('nm-fp2d'), cv = document.getElementById('nm-fp3d'), cap = document.getElementById('nm-fpcap');
  const big = plan2d(true); v2.appendChild(big.sv); relabel(big.sv); let mode = '2d', yaw = -0.6, pitch = 0.95, img = new Image(); whenShown(() => { img.src = './floorplan.png'; });
  const openFp = () => { fp.style.display = 'flex'; setMode(mode); }; const closeFp = () => { fp.style.display = 'none'; };
  document.getElementById('nm-exp').onclick = (e) => { e.stopPropagation(); openFp(); }; document.getElementById('nm-mini').onclick = openFp; document.getElementById('nm-fpx').onclick = closeFp;
  fp.onclick = (e) => { if (e.target === fp) closeFp(); };
  const setMode = (m) => { mode = m; fp.querySelectorAll('.tog button').forEach(b => b.classList.toggle('on', b.dataset.m === m));
    v2.style.display = m === '2d' ? 'block' : 'none'; cv.style.display = m === '3d' ? 'block' : 'none';
    cap.textContent = m === '2d' ? (matchMedia('(pointer:coarse)').matches ? 'Tap' : 'Click') + ' a point to go there' : 'Drag to rotate · ' + (matchMedia('(pointer:coarse)').matches ? 'Tap' : 'Click').toLowerCase() + ' a point to go there'; if (m === '3d') draw3d(); };
  fp.querySelectorAll('.tog button').forEach(b => b.onclick = () => setMode(b.dataset.m));
  const cx = (box[0] + box[3]) / 2, cz = (box[2] + box[5]) / 2, span = Math.max(box[3] - box[0], box[5] - box[2]), WH = Math.min(H * 0.82, 2.4), T = 0.12;
  let dots3d = [];
  function draw3d() {
    const r = cv.getBoundingClientRect(), dpr = devicePixelRatio || 1; cv.width = r.width * dpr; cv.height = r.height * dpr;
    const g = cv.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, r.width, r.height);
    const S = Math.min(r.width, r.height) * 0.78 / span, cy_ = Math.cos(yaw), sy = Math.sin(yaw), sp = Math.sin(pitch), cp = Math.cos(pitch);
    const pr = (x, y, z) => { const u = (x - cx) * cy_ - (z - cz) * sy, v = (x - cx) * sy + (z - cz) * cy_;
      return [r.width / 2 + u * S, r.height / 2 + 30 + (v * sp - y * cp) * S, v * cp + y * sp]; };
    // floor: the top-down picture, an affine image of the floor plane
    const o0 = pr(f.x0, 0, f.z0), ox = pr(f.x0 + 1 / f.px, 0, f.z0), oz = pr(f.x0, 0, f.z0 + 1 / f.px);
    g.save(); g.globalAlpha = 0.5; g.setTransform(dpr * (ox[0] - o0[0]), dpr * (ox[1] - o0[1]), dpr * (oz[0] - o0[0]), dpr * (oz[1] - o0[1]), dpr * o0[0], dpr * o0[1]);
    if (img.complete) g.drawImage(img, 0, 0); g.restore(); g.setTransform(dpr, 0, 0, dpr, 0, 0);
    // solid walls: prisms, faces drawn back to front
    const faces = [];
    walls.forEach(w => { const dx = w[2] - w[0], dz = w[3] - w[1], L = Math.hypot(dx, dz) || 1, nx = -dz / L * T / 2, nz = dx / L * T / 2, ex = dx / L * T / 2, ez = dz / L * T / 2;
      const c = [[w[0] - ex + nx, w[1] - ez + nz], [w[2] + ex + nx, w[3] + ez + nz], [w[2] + ex - nx, w[3] + ez - nz], [w[0] - ex - nx, w[1] - ez - nz]];
      for (let k = 0; k < 4; k++) { const a = c[k], b = c[(k + 1) % 4]; const q = [pr(a[0], 0, a[1]), pr(b[0], 0, b[1]), pr(b[0], WH, b[1]), pr(a[0], WH, a[1])];
        const mx = (a[0] + b[0]) / 2 - (w[0] + w[2]) / 2, mz = (a[1] + b[1]) / 2 - (w[1] + w[3]) / 2, lit = 0.72 + 0.28 * Math.abs((mx * cy_ - mz * sy) / (Math.hypot(mx, mz) || 1));
        faces.push({ q, d: q.reduce((s, p) => s + p[2], 0) / 4, col: `rgb(${Math.round(225 * lit)},${Math.round(217 * lit)},${Math.round(200 * lit)})` }); }
      const top = c.map(p => pr(p[0], WH, p[1])); faces.push({ q: top, d: top.reduce((s, p) => s + p[2], 0) / 4 + 0.01, col: '#f4ede0' }); });
    g.save(); g.setLineDash([7, 7]); g.lineWidth = 2; g.strokeStyle = '#e1d9c8aa';               // sides never filmed: dashed on the floor
    openW.forEach(w => { const a = pr(w[0], 0, w[1]), b = pr(w[2], 0, w[3]); g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.stroke(); }); g.restore();
    faces.sort((a, b) => a.d - b.d).forEach(F => { g.beginPath(); F.q.forEach((p, i) => i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.closePath(); g.fillStyle = F.col; g.fill(); g.strokeStyle = '#00000022'; g.stroke(); });
    g.font = 'bold 12px Arial, sans-serif';
    const items = o.spots.map((s, i) => { const p = pr(s.x, 1.0, s.z); return { x: p[0], y: p[1], r: 9, w: g.measureText(s.title).width + 4, h: 15, name: s.title, fill: '#e8a96b', ring: '#fff', lw: 2, i }; })
      .concat(extra3d ? extra3d(g, pr) || [] : []);                                         // places (and the route, drawn there): poi_overlay.js
    declutter(items, 3, r.width, r.height).forEach((a) => { g.beginPath(); g.arc(a.x, a.y, a.r, 0, 7); g.fillStyle = a.fill; g.fill(); g.lineWidth = a.lw; g.strokeStyle = a.ring; g.stroke(); });
    g.textAlign = 'center'; g.textBaseline = 'middle';
    items.forEach((a) => { g.lineWidth = 3; g.strokeStyle = '#000b'; g.strokeText(a.name, a.lx, a.ly); g.fillStyle = '#fff'; g.fillText(a.name, a.lx, a.ly); });
    g.textBaseline = 'alphabetic'; dots3d = items.filter((a) => a.i != null).map((a) => [a.x, a.y, a.i]);
  }
  let drag = null;
  cv.addEventListener('pointerdown', e => { drag = [e.clientX, e.clientY, yaw, pitch, 0]; cv.setPointerCapture(e.pointerId); });
  cv.addEventListener('pointermove', e => { if (!drag) return; const dx = e.clientX - drag[0], dy = e.clientY - drag[1]; drag[4] = Math.max(drag[4], Math.hypot(dx, dy));
    yaw = drag[2] + dx * 0.008; pitch = Math.max(0.45, Math.min(1.45, drag[3] - dy * 0.006)); draw3d(); });
  cv.addEventListener('pointerup', e => { const moved = drag && drag[4] > 5; drag = null; if (moved) return; const r = cv.getBoundingClientRect();
    const hit = dots3d.find(d => Math.hypot(d[0] - (e.clientX - r.left), d[1] - (e.clientY - r.top)) < 16); if (hit) { go(hit[2]); closeFp(); } });
  addEventListener('resize', () => { if (fp.style.display === 'flex' && mode === '3d') draw3d(); });
  addEventListener('keydown', e => { if (e.key === 'Escape') { closeFp(); closeHelp(); } }, true);
  setInterval(() => { putMe(mini); if (fp.style.display === 'flex') putMe(big); }, 150);
  // walk mode stands on the floor inside the room: entered from outside (orbit / fly), it first goes to the nearest spot
  const inRoom = (c) => c && c.x > box[0] + 0.15 && c.x < box[3] - 0.15 && c.z > box[2] + 0.15 && c.z < box[5] - 0.15 && c.y > 0.4 && c.y < Math.min(box[4] - 0.2, 2.4) && inOutline(c.x, c.z);
  let fixing = false;
  const hookWalk = () => { const v = window.viewer; if (!v || !v.events) return setTimeout(hookWalk, 300);
    v.events.on('cameraMode:changed', (m) => { if (m !== 'walk' || fixing) return; const c = camState(); if (inRoom(c)) return;
      fixing = true; v.state.cameraMode = 'orbit'; let best = 0, bd = 1e9; o.spots.forEach((s, i) => { const d = c ? Math.hypot(s.x - c.x, s.z - c.z) : i; if (d < bd) { bd = d; best = i; } });
      go(best); const sp = o.spots[best], t0 = Date.now(), k = setInterval(() => { const q = camState();          // there (or 4 s): walk
        if (!(q && sp && Math.hypot(q.x - sp.x, q.z - sp.z) < 0.08) && Date.now() - t0 < 4000) return; clearInterval(k);
        setTimeout(() => { try { v.toggleWalk(); } catch (e) {} fixing = false; }, 250); }, 100); }); };
  hookWalk();
  // walk mode. The viewer's walk controller is exposed as window.nammaWalk by make_tour.patch_js. Eye height (owner, 31 Oct:
  // inside the gear settings, not on screen): a group at the top of the viewer's own Settings panel, in its row/button style,
  // and Q / E; eye = camera above the floor (controller eyeHeight + its 0.2 m hover). Jump button on touch screens, walk only.
  let eye = 1.35, hv = null; try { eye = parseFloat(localStorage.getItem('nammaEye2')) || 1.35; } catch (e) {}   // 1.35 m = the filmed height (plan(): the scale), so walk mode sees what the spots show (was 1.5)
  const setEye = (h) => { eye = Math.round(Math.max(0.9, Math.min(2.2, h)) * 10) / 10; if (hv) hv.textContent = eye.toFixed(1) + ' m';
    const w = window.nammaWalk; if (w) { const up = eye - 0.2 - w.eyeHeight; w.eyeHeight = eye - 0.2; if (window.viewer && window.viewer.state.cameraMode === 'walk' && w._position) { w._position.y += up; if (w._prevPosition) w._prevPosition.y += up; } } try { localStorage.setItem('nammaEye2', String(eye)); } catch (e) {} };
  const eyeRow = () => { const sp = document.querySelector('.sse-settingsPanel'); if (!sp || !window.nammaWalk) return setTimeout(eyeRow, 400);
    if (document.getElementById('nm-eyegrp')) return;
    const g = document.createElement('div'); g.className = 'sse-settingsGroup'; g.id = 'nm-eyegrp';
    g.innerHTML = '<div class="sse-settingsRow"><div style="cursor:default">Eye height (walk)</div><div id="nm-hv" style="cursor:default;font-size:12px"></div></div>'
      + '<div class="sse-settingsRow"><button id="nm-down" title="Lower (Q)">▼ Lower</button><button id="nm-up" title="Higher (E)">▲ Higher</button></div>';
    sp.insertBefore(g, sp.firstChild); hv = document.getElementById('nm-hv'); setEye(eye);
    document.getElementById('nm-up').onclick = (e) => { e.stopPropagation(); setEye(eye + 0.1); };
    document.getElementById('nm-down').onclick = (e) => { e.stopPropagation(); setEye(eye - 0.1); }; };
  eyeRow();
  // Picture quality (owner, 27 Nov): Auto / Low / Balanced / High in the viewer's Settings panel. The level itself is applied by
  // the head script before the viewer starts (make_tour.head), so a choice reloads the page once.
  const NQ = window.nammaQuality || { pick: 'auto', level: 'balanced', device: 'balanced', levels: false }, cap1 = (t) => t[0].toUpperCase() + t.slice(1);
  const setLevel = (p) => { try { localStorage.setItem('nammaLevel', p); sessionStorage.removeItem('nammaAuto'); } catch (e) {} location.reload(); };
  const qRow = () => { const sp = document.querySelector('.sse-settingsPanel'); if (!sp) return setTimeout(qRow, 400);
    if (document.getElementById('nm-qgrp')) return;
    const g = document.createElement('div'), r1 = document.createElement('div'), r2 = document.createElement('div'), a = document.createElement('div'), b = document.createElement('div');
    g.className = 'sse-settingsGroup'; g.id = 'nm-qgrp'; r1.className = 'sse-settingsRow'; r2.className = 'sse-settingsRow nm-qrow';
    a.style.cursor = 'default'; a.textContent = 'Picture quality'; b.id = 'nm-qv'; b.style.cssText = 'cursor:default;font-size:12px';
    b.textContent = NQ.pick === 'auto' ? 'Auto: ' + NQ.level : cap1(NQ.level); r1.append(a, b);
    ['auto', 'low', 'balanced', 'high'].forEach((p) => { const x = document.createElement('button'); x.textContent = cap1(p); x.title = { auto: 'Fits this device and keeps it smooth', low: 'Fastest: half resolution', balanced: 'Full resolution', high: 'Full resolution, best detail: for strong computers' }[p];
      if (p === NQ.pick) x.className = 'nm-on'; x.onclick = (e) => { e.stopPropagation(); if (p !== NQ.pick) setLevel(p); }; r2.append(x); });
    g.append(r1, r2); sp.insertBefore(g, sp.firstChild);
    sp.querySelectorAll('.sse-settingsRow').forEach((r) => { if (/^\s*Performance Mode/i.test(r.textContent || '')) r.style.display = 'none'; }); };   // one quality control, ours (the level sets that switch)
  qRow();
  // Auto keeps it smooth: frame rate over 2 s windows, only while the view moves (a still view is not drawn again) and the tab is
  // in front. Two slow windows in a row (< 24 fps) on full resolution -> half resolution, live where the viewer allows it, and
  // for the rest of this browser session. A device started on Low that runs fast (> 50 fps for 10 s of moving) gets one try at
  // full resolution; if that is slow it goes back and stays.
  if (NQ.pick === 'auto') { let n = 0, t0 = 0, last = 0, bad = 0, good = 0, lc = null, level = NQ.level, tried = false, since = 0, slow = 0;
    const half = (on) => { const v = window.viewer; try { if (NQ.levels) v.state.quality = on ? 'performance' : 'default'; else v.state.performanceMode = on; } catch (e) {} };
    const say = (t) => { const e = document.getElementById('nm-toast'); if (!e) return; e.textContent = t; e.classList.add('ok'); e.style.display = 'block'; setTimeout(() => { e.style.display = 'none'; }, 6000); };
    const to = (lv, msg) => { level = lv; bad = good = 0; half(lv === 'low'); try { sessionStorage.setItem('nammaAuto', lv); } catch (e) {} const q = document.getElementById('nm-qv'); if (q) q.textContent = 'Auto: ' + lv; if (msg) say(msg); };
    const tick = (t) => { requestAnimationFrame(tick);
      if (window.nammaManual) return;                                                     // the visitor chose with the Fast button: no more automatic changes
      if (!document.body.classList.contains('namma-show') || document.visibilityState !== 'visible') { t0 = 0; return; }
      if (!since) since = t; if (t - since < 3000) return;                                 // the first seconds: still loading
      if (!t0 || t - last > 400) { t0 = t; n = 0; last = t; lc = camState(); return; }      // a pause: start a new window
      n++; last = t; if (t - t0 < 2000) return;
      const c = camState(), fps = n * 1000 / (t - t0), moved = !!(c && lc && (Math.hypot(c.x - lc.x, c.y - lc.y, c.z - lc.z) > 0.05 || Math.hypot(c.fx - lc.fx, c.fz - lc.fz) > 0.05));
      t0 = t; n = 0; lc = c; if (!moved) return;
      if (fps < 24) { good = 0; if (level !== 'low') { if (++bad >= 2) to('low', 'Picture quality lowered to keep it smooth. Change it in Settings (gear).'); }
        else if (fps < 20 && window.nammaLite && window.nammaModel === 'full' && ++slow >= 3) {   // half resolution was not enough: the lighter model
          slow = 0; try { sessionStorage.setItem('nammaModel', 'lite'); } catch (e) {} say('Switching to a lighter version of the room to keep it smooth…'); setTimeout(() => location.reload(), 1500); } }
      else { bad = 0; slow = 0; if (fps > 50 && level === 'low' && !tried && !NQ.fast) { if (++good >= 5) { tried = true; to('balanced'); } } else good = 0; } };
    requestAnimationFrame(tick); }
  // Fast mode (16 Dec, owner: "a button for turning on ... optimized mode, it has very high fps", as the viewer's own Performance
  // Mode switch of the first tours, which Picture quality replaced on 27 Nov): one tap in the bar, live, no reload. On = half
  // resolution (the level "low"); off = full resolution. It is the Picture quality choice, kept on the device the same way.
  { let cur = NQ.level;
    const live = (lv) => { const v = window.viewer; try { if (NQ.levels) v.state.quality = lv === 'low' ? 'performance' : 'default'; else v.state.performanceMode = lv === 'low'; return true; } catch (e) { return false; } };
    const mark = () => { const b = document.getElementById('nm-qv'); if (b) b.textContent = cap1(cur);
      document.querySelectorAll('#nm-qgrp .nm-qrow button').forEach((x) => x.classList.toggle('nm-on', x.textContent.trim().toLowerCase() === cur)); };
    const tell = (t) => { const e = document.getElementById('nm-toast'); if (!e) return; e.textContent = t; e.classList.add('ok'); e.style.display = 'block'; clearTimeout(tell.k); tell.k = setTimeout(() => { e.style.display = 'none'; }, 3500); };
    window.nammaFast = { on: () => cur === 'low', toggle: () => { const to = cur === 'low' ? 'balanced' : 'low';
      window.nammaManual = true; try { localStorage.setItem('nammaLevel', to); sessionStorage.removeItem('nammaAuto'); } catch (e) {}
      if (!live(to)) { location.reload(); return to === 'low'; }
      cur = to; mark(); tell(to === 'low' ? 'Fast mode on: highest frame rate, a little less sharp' : 'Fast mode off: full sharpness'); return to === 'low'; } }; }
  // Jump height (owner, 31 Oct: "on phone it sometimes jumps little"): while moving, the capsule brushes walls and furniture, and the
  // viewer reads any downward push-out as a ceiling and cancels the jump. Same check, but a ceiling only when the push is mostly
  // downward: a wall brushed while moving keeps the full jump (the jump itself, gravity and speed are the viewer's own).
  const fixJump = (w) => { if (!w || w.__nmJump || typeof w._checkCollision !== 'function' || !w._velocity) return; w.__nmJump = 1;
    const o = { x: 0, y: 0, z: 0 };
    w._checkCollision = function (pos, disp) { const c = this.collision; if (!c) return;
      const center = pos.y - this.eyeHeight + this.capsuleHeight * 0.5, half = this.capsuleHeight * 0.5 - this.capsuleRadius;
      if (!c.queryCapsule(pos.x, center, pos.z, half, this.capsuleRadius, o)) return;
      disp.set(o.x, o.y, o.z); pos.add(disp);
      if (o.y < 0 && this._velocity.y > 0 && -o.y > Math.hypot(o.x, o.z)) this._velocity.y = 0;
      if (!this._grounded && o.y > 0 && this._velocity.y < 0) { this._velocity.y = 0; this._grounded = true; } }; };
  document.getElementById('nm-jump').onpointerdown = (e) => { e.preventDefault(); e.stopPropagation(); const w = window.nammaWalk; if (w && w._pendingMove) w._pendingMove[1] = 1; };
  const walkUi = (m) => { document.body.classList.toggle('nm-walk', m === 'walk' && !!window.nammaWalk);
    if (m === 'walk') { const w = window.nammaWalk; fixJump(w); setEye(eye); if (w && typeof w.capsuleRadius === 'number') w.capsuleRadius = window.nammaBody || 0.25; } };   // the walker's body: 0.25 m, the same as the route grid (it was 0.35 from 27 Nov to 10 Dec, which with wall boxes 12-16 cm proud of the walls stopped people half a metre from a wall)
  const hookUi = () => { const v = window.viewer; if (!v || !v.events) return setTimeout(hookUi, 300); v.events.on('cameraMode:changed', walkUi); walkUi(v.state.cameraMode); };
  hookUi();
  // Stopped by something you cannot see (10 Dec; owner: "invisible boundaries when in real life there is nothing there"). Looking
  // ahead in walk mode nobody sees a knee-high ledge (the switch room has two concrete plinths 0.35 m high in its corners), so
  // being stopped by one feels like an invisible wall. When the walker is pushed for 0.7 s without getting anywhere and what
  // it touches is only below hip height, say so once and tip the view down a little so the thing is in the picture.
  { const held = new Set(), MOVE = /^(Key[WASD]|Arrow(Up|Down|Left|Right))$/; let pushT = -1e9, ref = null, refT = 0, lastSay = -1e9;
    addEventListener('keydown', (e) => { if (MOVE.test(e.code || '')) held.add(e.code); }, true);
    addEventListener('keyup', (e) => held.delete(e.code), true); addEventListener('blur', () => held.clear());
    const touches = (w, y0, y1) => { const c = w._collision || w.collision, p = w._position; if (!c || !p || typeof c.queryCapsule !== 'function') return false;
      const r = w.capsuleRadius + 0.08, foot = p.y - w.eyeHeight, o = { x: 0, y: 0, z: 0 };
      try { return !!c.queryCapsule(p.x, foot + (y0 + y1) / 2, p.z, Math.max(0, (y1 - y0) / 2 - r), r, o); } catch (e) { return false; } };
    const tell = (t) => { const e = document.getElementById('nm-toast'); if (!e) return; e.textContent = t; e.classList.remove('ok'); e.style.display = 'block'; setTimeout(() => { e.style.display = 'none'; }, 5000); };
    window.nammaBump = { last: null };                                                    // for checks: what was said last, and why
    const loop = (t) => { requestAnimationFrame(loop); const v = window.viewer, w = window.nammaWalk, st = v && v.state;
      if (!st || !w || st.cameraMode !== 'walk' || !w._position) { ref = null; return; }
      const mv = w._pendingMove; if (held.size || (mv && (Math.abs(mv[0]) > 0.2 || Math.abs(mv[2]) > 0.2))) pushT = t;
      if (t - pushT > 250) { ref = null; return; }                                          // nobody is pushing
      const p = w._position; if (!ref || Math.hypot(p.x - ref[0], p.z - ref[1]) > 0.06) { ref = [p.x, p.z]; refT = t; return; }   // getting somewhere
      if (t - refT < 700 || t - lastSay < 8000) return;
      const low = touches(w, 0.0, 0.6), high = touches(w, 0.75, 1.5); lastSay = t; window.nammaBump.last = { low, high, x: p.x, z: p.z };
      if (low && !high) { tell('A low ledge is in the way here. Walk around it.'); try { if (w._targetAngles && w._targetAngles.x > -25) w._targetAngles.x = -25; } catch (e) {} } };
    requestAnimationFrame(loop); }
  addEventListener('keydown', (e) => { const v = window.viewer; if (!v || v.state.cameraMode !== 'walk' || /INPUT|TEXTAREA/.test((e.target || {}).tagName || '')) return;
    if (e.code === 'KeyE') setEye(eye + 0.1); else if (e.code === 'KeyQ') setEye(eye - 0.1); });
  // every visit (owner, 31 Oct), once the room is in: how to move (the viewer's own controls panel is closed for new visitors by the head script, so one card shows)
  const touch = matchMedia('(pointer:coarse)').matches || /Mobi|Android|iPhone|iPad/.test(navigator.userAgent);
  const K = (...k) => k.map(x => `<span class="nm-key">${x}</span>`).join('');
  const sec = (t, rows) => `<div class="sec"><h1>${t}</h1>${rows.map(r => `<div class="row"><span>${r[0]}</span><span class="keys">${r[1]}</span></div>`).join('')}</div>`;
  document.getElementById('nm-hsub').textContent = touch ? 'Walk through the real place with your fingers.' : 'Walk through the real place like in a game.';
  document.getElementById('nm-rows').innerHTML = touch
    ? sec('Walk', [['Move', 'left joystick'], ['Look around', 'drag with one finger'], ['Jump', 'jump button (right), or tap'], ['Eye height', 'gear (Settings)']])
      + sec('Go to a place', [['Rooms and spots', 'tap the floor plan'], ['Walk mode', 'person button (bottom right)']])
    : sec('Walk', [['Move', K('W', 'A', 'S', 'D')], ['Look around', 'mouse'], ['Jump', K('Space')], ['Eye height', K('Q') + ' / ' + K('E') + ' or gear'], ['Run / slow', K('Shift') + ' / ' + K('Ctrl')], ['Crouch (third-person view)', K('C')], ['Walk to a point', 'click']])
      + sec('Go to a place', [['Rooms and spots', 'photo bar or floor plan'], ['Walk mode', 'person button (bottom right)'], ['All shortcuts', K('Shift', 'H')]]);
  // "This twin" (10 Dec): how it was made, read from build.json (make_tour.build_facts) and the taped accuracy (pois.json): the
  // minutes from video to tour, the size, the score, the cost. Only lines that were measured are shown.
  const twin = async () => { let b = null; try { const r = await fetch('./build.json?v=' + Date.now(), { cache: 'no-store' }); if (r.ok) b = await r.json(); } catch (e) {}
    const A = window.nammaPoi && window.nammaPoi.accuracy ? window.nammaPoi.accuracy() : null, rows = [], hm = (m) => (m >= 60 ? Math.floor(m / 60) + ' h ' + Math.round(m % 60) + ' min' : Math.round(m) + ' min');
    if (b) { if (b.filmed_seconds) rows.push(['Filmed', (b.filmed_seconds >= 90 ? Math.round(b.filmed_seconds / 60) + ' min' : Math.round(b.filmed_seconds) + ' s') + ' on a phone' + (b.frames ? ', ' + b.frames + ' frames used' : '')]);
      if (b.build_minutes) rows.push(['Video to 3D model', hm(b.build_minutes)]);
      if (b.room_m) rows.push(['Size', b.room_m[0] + ' × ' + b.room_m[1] + ' m' + (b.walkable_m2 ? ', ' + b.walkable_m2 + ' m² walkable' : '')]);
      if (b.psnr_db) rows.push(['Picture match to unseen frames', b.psnr_db + ' dB' + (b.splats ? ', ' + (b.splats / 1e6).toFixed(2) + ' M splats' : '')]);
      rows.push(['Cost', b.cost_inr ? '₹' + b.cost_inr + ' (rented GPU, free hosting)' : '₹0 (free GPUs, free hosting)']); }
    if (A && A.scaled) rows.push(['Scale', 'taped: ' + (A.from.name || 'one length') + ' ' + A.from.taped + ' m']);
    if (A && A.n) rows.push(['Checked against a tape', A.n + ' length' + (A.n > 1 ? 's' : '') + ': mean ' + A.mean_abs_pct + ' %, worst ' + A.worst_cm + ' cm']);
    if (!rows.length) return; const el = document.getElementById('nm-twin'); window.nammaTwin = { build: b, accuracy: A };
    el.innerHTML = sec('This twin', rows) + (b && b.stages && b.stages.length ? '<details><summary>Every stage</summary>' + b.stages.map((s) => `<div class="row"><span>${String(s.name).replace(/[<>&]/g, '')}</span><span class="keys">${(+s.minutes).toFixed(1)} min</span></div>`).join('') + '</details>' : ''); };
  const help = document.getElementById('nm-help'), openHelp = () => { help.style.display = 'flex'; twin(); },
    closeHelp = () => { help.style.display = 'none'; };
  document.getElementById('nm-hx').onclick = closeHelp; document.getElementById('nm-hgo').onclick = closeHelp; help.onclick = (e) => { if (e.target === help) closeHelp(); };
  document.getElementById('nm-helpbtn').onclick = (e) => { e.stopPropagation(); openHelp(); };
  // one help button: the viewer's own "i" opens this card (its About panel said nothing about this place)
  document.addEventListener('click', (e) => { const b = e.target && e.target.closest && e.target.closest('.sse-info'); if (!b) return;
    e.stopImmediatePropagation(); e.preventDefault(); openHelp(); }, true);
  // our controls leave with the viewer's bar when nothing is touched for a few seconds, and come back with it; never while
  // someone is typing, following a route or measuring
  setInterval(() => { const v = window.viewer, st = v && v.state, P = window.nammaPoi, r = document.getElementById('nm-route');
    const busy = document.activeElement === document.getElementById('nm-q') || (r && r.style.display && r.style.display !== 'none') || !!(P && P.measure && P.measure.state().on);
    document.body.classList.toggle('nm-idle', !!(st && st.controlsHidden) && !busy); }, 300);
  // AR guide: the button appears when this tour has its AR page (ar.html: the two-tap lock needs only walls, floor grid and places,
  // 10 Dec; before, only with the shape map ar_shape.bin). A device without AR gets the page's demo walk, labelled as a demo.
  { const ar = document.getElementById('nm-ar');
    // only where it can be used: a phone or tablet (a laptop has no AR; the audit found the button there)
    if (navigator.maxTouchPoints > 0) fetch('./ar.html', { method: 'HEAD' }).then(r => { if (r.ok) { ar.style.display = 'flex'; document.body.classList.add('nm-has-ar'); } }).catch(() => {});
    ar.onclick = async (e) => { e.stopPropagation();
      const ok = !!navigator.xr && await navigator.xr.isSessionSupported('immersive-ar').catch(() => false);
      const r = window.nammaPoi && window.nammaPoi.route && window.nammaPoi.route(), to = r && r.goal && r.goal.id ? 'to=' + encodeURIComponent(r.goal.id) : '';
      location.href = './ar.html' + (ok ? (to ? '?' + to : '') : '?demo=1' + (to ? '&' + to : '')); }; }
  { const t0 = Date.now(), k = setInterval(() => { const v = window.viewer; if (window.nammaNoGfx && window.nammaNoGfx()) { clearInterval(k); return; }
      if ((v && v.state && v.state.loaded) || Date.now() - t0 > 120000) { clearInterval(k); if (!/[?&]at=/.test(location.search)) openHelp(); } }, 300); }   // not for someone who came in through a door
  addEventListener('keydown', (e) => { const v = window.viewer; if (e.shiftKey && e.code === 'KeyH' && !(v && v.state && v.state.loaded) && !/INPUT|TEXTAREA|SELECT/.test((e.target || {}).tagName || '')) openHelp(); });
  // objects (objects3d.py): search by name / description, and click an object in the 3D view to see what it is
  const obs = o.objects || [], find = document.getElementById('nm-find'), q = document.getElementById('nm-q'), hits = document.getElementById('nm-hits'), card = document.getElementById('nm-card');
  const row = (x) => `${x.thumb ? `<img src="./${x.thumb}" alt="">` : ''}<span><b>${x.label}</b><br><small>${x.size}</small></span>`;
  // places (poi_overlay.js, below) join the list through `extra` and are listed first; `pick` is what choosing a hit does (an
  // object: fly to its best filmed view, as before; with places on: start a route to it); `extra3d` draws them on the 3D plan
  // `more` adds rows that are not word matches (poi_overlay.js: 'Find "..." with AI')
  // `spatial` (poi_overlay.js): a spatial question ("near me", "nearest exit", "within 2 m of the main door") -> its own rows
  let extra = () => [], pick = (x) => go(x.i), extra3d = null, more = () => [], spatial = () => null, clean = (t) => t;   // clean (poi_core.cleanQuery): "take me to the window" -> "window"
  // a match in the NAME comes first (30 Nov: "main door" put the light switch, "beside the main door" in its note and nearer, on top),
  // then matches in the kind or note; each group keeps its order (places nearest first)
  const match = (s) => { const sp = spatial(s); if (sp) return sp; const w = clean(s).toLowerCase().split(' ').filter(Boolean), fit = (t, words) => words.includes(t) || words.split(' ').some(v => v.startsWith(t.slice(0, Math.max(3, t.length - 1))));
    const all = extra().concat(obs).filter(x => w.every(t => fit(t, x.words))), named = (x) => w.every(t => fit(t, String(x.label || '').toLowerCase()));
    return all.filter(named).concat(all.filter(x => !named(x))); };
  const show = () => { hits.innerHTML = ''; (q.value.trim() ? match(q.value).slice(0, 7).concat(more(q.value.trim())) : extra().concat(obs)).slice(0, 8).forEach(x => {
    const b = document.createElement('button'); b.innerHTML = row(x); if (x.info) { b.className = 'info'; b.tabIndex = -1; } else b.onclick = () => { pick(x); hits.innerHTML = ''; q.blur(); }; hits.appendChild(b); }); };
  q.oninput = show; q.onfocus = show; q.onblur = () => setTimeout(() => { if (document.activeElement !== q) hits.innerHTML = ''; }, 200);
  ['keydown', 'keyup', 'keypress'].forEach(t => q.addEventListener(t, e => { e.stopPropagation(); if (t === 'keydown' && e.key === 'Enter') { const s0 = q.value.trim(); if (!s0) return;
    // the tour's own answer first (a place, a spatial result, a spot); nothing inside matches: the assistant (Ask NAMMA, Gemini)
    // takes the question by itself, else AI find (owner, 30 Nov: "if there is no answer internally it will reroute automatically")
    const own = match(q.value).filter((x) => !x.info), mo = more(s0), m1 = own[0] || mo.find((x) => x.ask) || mo.find((x) => !x.info);
    if (m1) { pick(m1); hits.innerHTML = ''; q.blur(); } } }));
  if (obs.length) {
    find.style.display = 'block';
    let down = null;
    window.addEventListener('pointerdown', e => { down = e.target.tagName === 'CANVAS' ? [e.clientX, e.clientY, Date.now()] : null; });
    window.addEventListener('pointerup', e => {
      if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6 || Date.now() - down[2] > 400) return;
      const cam = window.app && window.app.root.findComponents('camera')[0]; if (!cam) return;
      const r = e.target.getBoundingClientRect(), a = cam.entity.getPosition(), p = cam.screenToWorld(e.clientX - r.left, e.clientY - r.top, 10);
      const d = [p.x - a.x, p.y - a.y, p.z - a.z], o_ = [a.x, a.y, a.z]; let best = null, bt = 1e9;
      obs.forEach(x => { let t0 = 0, t1 = 1e9;                                                  // ray vs the object's box (+2 cm)
        for (let k = 0; k < 3; k++) { const inv = 1 / (d[k] || 1e-9); let u = (x.lo[k] - 0.02 - o_[k]) * inv, v = (x.hi[k] + 0.02 - o_[k]) * inv;
          if (u > v) [u, v] = [v, u]; t0 = Math.max(t0, u); t1 = Math.min(t1, v); }
        if (t0 <= t1 && t0 < bt) { bt = t0; best = x; } });
      if (!best || (window.nammaPoi && window.nammaPoi.measure && window.nammaPoi.measure.state().on)) { card.style.display = 'none'; return; }   // measuring: a tap is a point, not an object
      card.innerHTML = row(best); card.style.display = 'flex'; card.onclick = () => { go(best.i); card.style.display = 'none'; };
      { const ev = window.viewer && window.viewer.events;                                      // one meaning per tap (27 Nov): a tap on a thing shows what it
        if (ev) [0, 60, 400].forEach((ms) => setTimeout(() => { try { ev.fire('navigateCancel'); } catch (x) {} }, ms)); }   // is; it no longer also walks there
      card.style.left = Math.min(e.clientX + 12, innerWidth - 270) + 'px'; card.style.top = Math.min(e.clientY + 12, innerHeight - 70) + 'px';
    });
  }
/*NM_POI*/
</script>"""

def _places_js():
    """The places code for the tour page: poi_core.js (spatial index, walkable grid, A*; also imported as a module by the Node
    tests, so its `export` words are dropped here) + poi_overlay.js (pins, search, route, arrival, admin), in one block inside
    OVERLAY's script so they share its floor plan and camera helpers without sharing names. Files missing: no places, same tour."""
    d = os.path.dirname(os.path.abspath(__file__)); rd = lambda f: open(os.path.join(d, f), encoding='utf-8').read()
    try: core, ui = rd('poi_core.js'), rd('poi_overlay.js')
    except OSError: return ''
    try: guide = rd('guide_overlay.js')      # the guided walk (10 Dec): place to place with captions and voice; no key, no network
    except OSError: guide = ''
    try: agent = rd('agent_overlay.js')      # the assistant (chat + voice); it stays off unless the tour has an agent.json
    except OSError: agent = ''
    try: photo = rd('photo_overlay.js')      # real-photo detail (11 Dec); it stays off unless the tour has a photos.json
    except OSError: photo = ''
    try: avatar = rd('avatar_overlay.js')    # walking guide (12 Dec): off until Settings > Walking guide; fetches avatar.glb only then
    except OSError: avatar = ''
    return '  {\n' + re.sub(r'(?m)^export\s+', '', core) + '\n' + ui + '\n' + guide + '\n' + agent + '\n' + photo + '\n' + avatar + '\n  }'

OVERLAY = OVERLAY.replace('/*NM_POI*/', _places_js())


def _skin():
    """Interface v2 (14 Dec 2026, docs/UI_V2.md): ui_skin.css + ui_skin.js, last in the page so they win; ?ui=1 shows the old look.
    The same block scripts/tour_skin.py puts into pages that are already published."""
    d = os.path.dirname(os.path.abspath(__file__)); rd = lambda f: open(os.path.join(d, f), encoding='utf-8').read()
    try: return f'\n<!--nm2--><style id="nm2-css">\n{rd("ui_skin.css")}</style>\n<script>\n{rd("ui_skin.js")}</script><!--/nm2-->'
    except OSError: return ''


OVERLAY = OVERLAY + _skin()


def ar_page():
    """The on-site AR page (ar.html beside index.html): ar_page.html with ar_core.js (joining the phone's AR world to the scan)
    and poi_core.js (route, arrows) pasted in, and ar_geo.js (the shape lock) as the text of its Web Worker, their `export` words
    dropped. None when a file is missing: a tour without AR."""
    d = os.path.dirname(os.path.abspath(__file__)); strip = lambda f: re.sub(r'(?m)^export\s+', '', open(os.path.join(d, f)).read())
    try: return open(os.path.join(d, 'ar_page.html')).read().replace('/*NM_AR_GEO*/', strip('ar_geo.js')).replace('/*NM_AR_CORE*/', strip('ar_core.js')).replace('/*NM_POI_CORE*/', strip('poi_core.js'))
    except OSError: return None

def room_collision(pts, h, path):
    """Walk-mode collision when there is no mesh yet: a floor slab at y = 0 and four walls along the room's main horizontal axes
    (2nd-98th percentile of the SfM points), 3 m high. Room coordinates in metres."""
    import trimesh
    flat = pts[:, [0, 2]]; m0 = flat.mean(0); ax = np.linalg.svd(flat - m0, full_matrices=False)[2]
    if np.linalg.det(ax) < 0: ax[1] *= -1
    q = (flat - m0) @ ax.T; lo, hi = np.percentile(q, 2, 0), np.percentile(q, 98, 0); pad = 0.02 * (hi - lo); lo, hi = lo - pad, hi + pad
    def box(cu, cv, cy, eu, ev, ey):
        T = np.eye(4); T[[0, 2], 0] = ax[0]; T[[0, 2], 2] = ax[1]; T[0, 3], T[2, 3] = m0 + cu * ax[0] + cv * ax[1]; T[1, 3] = cy
        return trimesh.creation.box(extents=(eu, ey, ev), transform=T)
    (u0, v0), (u1, v1) = lo, hi; cu, cv, wu, wv, th, hh = (u0 + u1) / 2, (v0 + v1) / 2, u1 - u0, v1 - v0, 0.1, 3.0
    parts = [box(cu, cv, -0.05, wu + 1, wv + 1, 0.1),                                      # floor (top at y = 0)
             box(u0 - th / 2, cv, hh / 2, th, wv + 2 * th, hh), box(u1 + th / 2, cv, hh / 2, th, wv + 2 * th, hh),
             box(cu, v0 - th / 2, hh / 2, wu + 2 * th, th, hh), box(cu, v1 + th / 2, hh / 2, wu + 2 * th, th, hh)]
    trimesh.util.concatenate(parts).export(path)

def smooth(x, r):
    """Gaussian moving average along the walk (handheld jitter out), edges kept."""
    k = np.exp(-0.5 * (np.arange(-2 * r, 2 * r + 1) / max(r, 1e-6)) ** 2); k /= k.sum()
    xp = np.pad(x, ((2 * r, 2 * r), (0, 0)), mode='edge'); return np.stack([np.convolve(xp[:, j], k, 'valid') for j in range(x.shape[1])], 1)

def euler_xyz(M):
    """Extrinsic x-y-z Euler angles in degrees of a rotation matrix (splat-transform -r)."""
    from scipy.spatial.transform import Rotation
    return Rotation.from_matrix(M).as_euler('xyz', degrees=True)

def _runs(m):
    """[(start, end)] of the True runs of a 1D bool array (end exclusive)."""
    d = np.diff(np.r_[0, m.astype(np.int8), 0]); return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


def _close(m, n):
    """1D closing (gaps shorter than n cells filled) that leaves the two ends of the array alone."""
    from scipy import ndimage
    return ndimage.binary_closing(np.pad(m, n, mode='edge'), np.ones(n, bool))[n:-n] if n > 1 and len(m) else m


def walls_cells(Q, a, lo, hi, h, path=None, res=0.05):
    """The room's outline and walls for the floor plan, the 3D plan, walk collision and routes. Returns dict(walls, open,
    outline, yaw, source): `walls` = solid walls [[x0, z0, x1, z1]] in room metres, `open` = sides of the outline where no wall
    was filmed (drawn dashed, no collision), `outline` = the closed outline [[x, z], ...].

    Why not lines in the band under the ceiling (the 16 Nov switch room: every cable tray became a wall, nothing closed): a
    wall is the only thing that fills the height from knee to ceiling. Measured on that room's published splat, cells where
    >= 5 of 8 height slices (0.3 m .. 0.9 x height) hold splats trace a closed 5.6 x 3.5 m rectangle; trays, lamps and the fan
    fill 1-2 slices. Steps: 1 main direction (the turn at which the mask's cells pile into the fewest rows and columns), work
    in a frame turned to it; 2 wall mask;
    3 inside = flood fill from the filmed walk over seen floor, stopped by walls (seen floor bounds it where a side was never
    filmed); 4 wall lines = peaks of the wall mask along both axes + the inside area's own extent; they cut the plan into
    rectangles, a rectangle is inside when more than half of it is; the outline is the border of the inside rectangles, so
    it is closed and right-angled by construction; 5 a border is a solid wall where the wall mask backs it (gaps < 1.2 m
    bridged), otherwise 'open'; a line between two inside rectangles is a wall where the mask backs >= 1 m of it; the walk
    cuts a 0.9 m door into any wall it crosses. None when there is too little to go on (the caller draws the room box)."""
    from scipy import ndimage
    ok = (a > 0.2) & np.all((Q[:, [0, 2]] >= lo[[0, 2]]) & (Q[:, [0, 2]] <= hi[[0, 2]]), 1); P = Q[ok]
    if len(P) < 1000: return None
    path = np.zeros((0, 3)) if path is None else np.asarray(path, float).reshape(-1, 3)
    if len(path): path = path[np.abs(path[:, 1] - np.median(path[:, 1])) < 0.6]             # this storey only (a house with stairs)
    ys = np.linspace(0.3, min(0.9 * h, 2.6), 9); c0 = (lo[[0, 2]] + hi[[0, 2]]) / 2

    def masks(uv, u0, shape):
        ij = ((uv - u0) / res).astype(int); inb = np.all((ij >= 0) & (ij < shape), 1); ij = ij[inb]; y = P[inb, 1]
        occ = lambda m: np.bincount(ij[m, 0] * shape[1] + ij[m, 1], minlength=shape[0] * shape[1]).reshape(shape) > 0
        sl = [ndimage.binary_dilation(occ((y > y0) & (y < y1))) for y0, y1 in zip(ys[:-1], ys[1:])]
        cov = np.sum(sl, 0); return (cov >= 5) & (sl[-1] | sl[-2]), occ(np.abs(y) < 0.2)       # wall (reaches the top), seen floor

    # 1 main direction of the walls, mod 90 degrees
    shape0 = tuple(((hi[[0, 2]] - lo[[0, 2]]) / res).astype(int) + 2); wall0, _ = masks(P[:, [0, 2]], lo[[0, 2]], shape0)
    w0 = np.argwhere(wall0).astype(float)
    if len(w0) < 40: return None
    # walls line up with the axes when the wall cells pile into the fewest rows and columns: the sharpest histograms win
    def sharp(t):
        q = w0 @ np.array([[np.cos(t), -np.sin(t)], [np.sin(t), np.cos(t)]])
        return sum(float((np.bincount((q[:, k] - q[:, k].min()).astype(int)) ** 2).sum()) for k in range(2))
    cand = np.radians(np.arange(-45, 45, 1.0)); th = float(cand[int(np.argmax([sharp(t) for t in cand]))])
    cand = th + np.radians(np.arange(-1, 1.01, 0.25)); th = float(cand[int(np.argmax([sharp(t) for t in cand]))])
    th = (th + np.pi / 4) % (np.pi / 2) - np.pi / 4                                           # the smallest turn
    Rm = np.array([[np.cos(th), np.sin(th)], [-np.sin(th), np.cos(th)]]); to = lambda xz: (np.asarray(xz, float) - c0) @ Rm.T
    back = lambda uv: np.asarray(uv, float) @ Rm + c0
    uv = to(P[:, [0, 2]]); u0 = uv.min(0) - 0.3; shape = tuple(((uv.max(0) + 0.3 - u0) / res).astype(int) + 1)
    wall, floor = masks(uv, u0, shape)
    # 3 inside: from the walk, over seen floor, not through walls
    pc = np.zeros(shape, bool); pf = (to(path[:, [0, 2]]) - u0) / res if len(path) else np.zeros((0, 2))   # the walk, in cells
    if len(path):
        pj = pf.astype(int); pj = pj[np.all((pj >= 0) & (pj < shape), 1)]; pc[pj[:, 0], pj[:, 1]] = True
    r = lambda m: int(round(m / res))
    near = ndimage.binary_dilation(pc, iterations=r(0.6)) if pc.any() else np.zeros(shape, bool)
    seal = wall | ndimage.binary_closing(wall, np.ones((r(0.45), 1), bool)) | ndimage.binary_closing(wall, np.ones((1, r(0.45)), bool))
    if pc.any(): seal &= ~ndimage.binary_dilation(pc, iterations=r(0.25))                 # where people walked is never a wall
    free = (ndimage.binary_closing(floor, iterations=r(0.15)) | near) & ~seal
    lab, n = ndimage.label(free)
    if pc.any(): keep = np.unique(lab[pc & free]); keep = keep[keep > 0]
    else: keep = [1 + int(np.argmax(ndimage.sum(free, lab, range(1, n + 1))))] if n else []
    inside = ndimage.binary_fill_holes(np.isin(lab, keep)) & ~wall
    if inside.sum() * res * res < 1.5: return None

    # 4 wall lines along both axes, the rectangles between them, which of them are inside
    def lines(axis):
        prof = ndimage.uniform_filter1d(wall.sum(1 - axis) * res, 3); out = []
        for i in np.argsort(-prof):
            if prof[i] < 0.8: break
            if all(abs(i - o) * res >= 0.3 for o in out): out.append(int(i))
        idx = np.flatnonzero(inside.any(1 - axis)); ext = [int(idx.min()), int(idx.max()) + 1]
        for e in ext:
            if all(abs(e - o) * res >= 0.3 for o in out): out.append(int(e))
        out = sorted(set(o for o in out if ext[0] - r(1.0) <= o <= ext[1] + r(1.0))) or ext   # a wall can be a cupboard's depth behind the seen floor
        if out[0] > ext[0]: out = [ext[0]] + out[int(out[0] - ext[0] < r(0.3)):]                 # never a sliver next to the extent
        if out[-1] < ext[1]: out = out[:len(out) - int(ext[1] - out[-1] < r(0.3))] + [ext[1]]
        out = np.array(sorted(set(out))); return out, prof[np.clip(out, 0, len(prof) - 1)]   # the lines and how much wall each has
    (U, su), (V, sv) = lines(0), lines(1)
    cell = np.zeros((len(U) - 1, len(V) - 1), bool)
    for i in range(len(U) - 1):
        for j in range(len(V) - 1):
            blk = inside[U[i]:U[i + 1], V[j]:V[j + 1]]; cell[i, j] = blk.size > 0 and blk.mean() > 0.5
    lab, n = ndimage.label(cell)
    if n > 1:                                                                              # the part people walked in (or the largest)
        best = np.array([(pc[U[i]:U[i + 1], V[j]:V[j + 1]].sum(), (U[i + 1] - U[i]) * (V[j + 1] - V[j])) for i, j in zip(*np.nonzero(cell))])
        score = [best[lab[cell] == k].sum(0) for k in range(1, n + 1)]; cell = lab == 1 + max(range(n), key=lambda k: tuple(score[k]))
    # the wall is behind the cupboards and panels standing at it, not along their fronts: from each edge of the seen floor the
    # room goes on to the strongest wall line within 1 m (the switch room: panel fronts 2.1 m of wall evidence, the wall
    # behind them 5.4 m; a weaker line further out, 1.8 m, is the window's bars and stays outside)
    wu, wv = np.diff(U) * res, np.diff(V) * res; grown = cell.copy()
    for axis, w, sup in ((0, wu, su), (1, wv, sv)):
        was, g = np.moveaxis(cell, axis, 0), np.moveaxis(grown, axis, 0); n_ = len(w)
        for j in range(was.shape[1]):
            for i in np.flatnonzero(was[:, j]):
                for sgn in (1, -1):                                                         # line k is the far side of cell k-1 (going up)
                    k = i + sgn; cand, depth = [i + (sgn > 0)], 0.0                          # the edge of the seen floor itself
                    while 0 <= k < n_ and not was[k, j] and depth + w[k] <= 1.0: depth += w[k]; cand.append(k + (sgn > 0)); k += sgn
                    stop = max(cand, key=lambda q: (sup[q], -abs(q - cand[0])))
                    g[min(cand[0], stop):max(cand[0], stop), j] = True
    pg = np.pad(grown, 1); small = (wu[:, None] <= 1.0) & (wv[None, :] <= 1.0)                # the corner between two such strips
    cell = grown | (small & (pg[:-2, 1:-1] | pg[2:, 1:-1]) & (pg[1:-1, :-2] | pg[1:-1, 2:]))
    how = 'cells'
    fine = np.zeros(shape, bool)
    for i, j in zip(*np.nonzero(cell)): fine[U[i]:U[i + 1], V[j]:V[j + 1]] = True
    area = fine.sum() * res * res; box_area = float(np.prod(hi[[0, 2]] - lo[[0, 2]]))
    if not cell.any() or area < 1.5 or area > 1.05 * box_area or (pc.any() and fine[pc].mean() < 0.9):
        U, V = U[[0, -1]], V[[0, -1]]; cell = np.ones((1, 1), bool); how = 'rectangle'     # safety net: one rectangle
        fine[:] = False; fine[U[0]:U[1], V[0]:V[1]] = True
    # 5 solid / open sides and inner walls, per line, cell by cell along it
    back_ = ndimage.binary_dilation(wall, iterations=r(0.15)); pad = np.pad(cell, 1); deep = r(0.5)
    step = np.linalg.norm(np.diff(pf, axis=0), axis=1) * res < 1.0 if len(pf) > 1 else np.zeros(0, bool)
    solid, opened = [], []
    for axis, A, B in ((0, U, V), (1, V, U)):
        for k, c in enumerate(A):
            n_ = shape[1 - axis]; border, inner = np.zeros(n_, bool), np.zeros(n_, bool)
            for j in range(len(B) - 1):
                p, q = (pad[k, j + 1], pad[k + 1, j + 1]) if axis == 0 else (pad[j + 1, k], pad[j + 1, k + 1])
                border[B[j]:B[j + 1]] = p != q; inner[B[j]:B[j + 1]] = p and q
            ci = int(np.clip(c, 0, shape[axis] - 1)); wm = wall if axis == 0 else wall.T; ev = (back_ if axis == 0 else back_.T)[ci].copy()
            ev |= border & (wm[max(ci - deep, 0):ci + deep + 1].any(0))                     # a side: the wall or tall things standing at it
            wk = np.zeros(n_, bool)                                                         # a door where the walk goes through this line
            if len(pf) > 1:
                d0, d1 = pf[:-1, axis] - c, pf[1:, axis] - c
                for k_ in np.flatnonzero(step & (d0 * d1 < 0)):
                    t = d0[k_] / (d0[k_] - d1[k_]); x = int(pf[k_, 1 - axis] + t * (pf[k_ + 1, 1 - axis] - pf[k_, 1 - axis]))
                    wk[max(x - r(0.45), 0):x + r(0.45) + 1] = True
            sb = border & _close(ev | ~border, r(1.2))
            for s0, s1 in _runs(border):                                                    # a side with too little behind it stays open
                if ev[s0:s1].mean() < 0.35: sb[s0:s1] = False
            # between two inside rectangles: a wall only with walked / seen floor on both sides of it (a row of tall cupboards
            # or panels has the room on one side only: furniture, not a wall)
            fm = inside if axis == 0 else inside.T; both = fm[max(ci - r(0.5), 0):ci].any(0) & fm[ci + 1:ci + r(0.5) + 1].any(0)
            si = inner & _close(ev, r(0.4)) & _close(both, r(0.4))
            for s0, s1 in _runs(si):
                if (s1 - s0) * res < 1.0: si[s0:s1] = False
            for m, dst in (((sb | si) & ~wk, solid), (border & ~sb & ~wk, opened)):
                for s0, s1 in _runs(m):
                    if (s1 - s0) * res < 0.3: continue
                    e = np.array([[c, s0], [c, s1]], float) if axis == 0 else np.array([[s0, c], [s1, c]], float)
                    dst.append([round(float(v), 3) for v in back(e * res + u0).reshape(-1)])
    # the closed outline: border edges of the inside rectangles chained corner to corner (the longest loop)
    nxt = {}
    for i, j in zip(*np.nonzero(cell)):
        for (di, dj), e in (((-1, 0), ((i, j + 1), (i, j))), ((1, 0), ((i + 1, j), (i + 1, j + 1))), ((0, -1), ((i, j), (i + 1, j))), ((0, 1), ((i + 1, j + 1), (i, j + 1)))):
            if not pad[i + 1 + di, j + 1 + dj]: nxt.setdefault(e[0], []).append(e[1])
    loops = []
    while nxt:
        p0 = next(iter(nxt)); loop, p = [p0], p0
        while True:
            q = nxt[p].pop(); nxt.pop(p) if not nxt[p] else None; p = q
            if p == p0 or p not in nxt: break
            loop.append(p)
        loops.append(loop)
    ring = max(loops, key=len) if loops else []
    ring = [p for k, p in enumerate(ring) if (ring[k - 1][0] != ring[(k + 1) % len(ring)][0]) and (ring[k - 1][1] != ring[(k + 1) % len(ring)][1])]   # corners only
    outline = [[round(float(v), 3) for v in back(np.array([U[i], V[j]], float) * res + u0)] for i, j in ring]
    return dict(walls=solid, open=opened, outline=outline, yaw=round(float(np.degrees(th)), 2), source=how,
                grid=dict(th=th, c0=c0, u0=u0, res=res, fine=fine))


def splat_cloud(v, M, s, min_size=0.04, a_min=0.2, most=0.3):
    """Points over the extent of the splats, room metres: every centre, and for each opaque splat larger than `min_size` twelve
    points across its two long axes (out to one sigma, a sigma never taken longer than `most` metres). A plain wall is drawn by a
    few large flat splats: their centres alone leave most 5 cm cells of the wall empty, the same wall counted over the splats'
    extent is filled (16 Dec, the hall: 2.5 M splats over 460 m2 and not one wall found). -> (points (n, 3), opacity (n,))."""
    xyz = np.stack([v['x'], v['y'], v['z']], 1).astype(np.float64); A = np.asarray(M, float)[:3, :3]; t = np.asarray(M, float)[:3, 3]
    Q = (xyz @ A.T + t) * s; a = 1 / (1 + np.exp(-v['opacity'].astype(np.float64)))
    S = np.exp(np.stack([v['scale_0'], v['scale_1'], v['scale_2']], 1).astype(np.float64)) * s
    big = (a > a_min) & (S.max(1) > min_size)
    if not big.any(): return Q, a
    q = np.stack([v['rot_0'], v['rot_1'], v['rot_2'], v['rot_3']], 1).astype(np.float64)[big]; q /= np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12)
    w, x, y, z = q.T
    R = np.stack([np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], 1),
                  np.stack([2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], 1),
                  np.stack([2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], 1)], 1)          # (n, 3, 3), columns = the splat's axes
    Sb = np.minimum(S[big], most); o = np.argsort(-Sb, 1)[:, :2]; n = len(Sb); ar = np.arange(n)
    U = np.linalg.norm(A, axis=0).mean()                                                   # the level matrix may carry a scale
    e = [(R[ar, :, o[:, k]] @ A.T) / max(U, 1e-12) * Sb[ar, o[:, k]][:, None] for k in range(2)]     # the two long axes, room metres
    offs = [(0.5, 0), (-0.5, 0), (0, 0.5), (0, -0.5), (1, 0), (-1, 0), (0, 1), (0, -1), (0.7, 0.7), (0.7, -0.7), (-0.7, 0.7), (-0.7, -0.7)]
    extra = np.concatenate([Q[big] + i * e[0] + j * e[1] for i, j in offs]); return np.concatenate([Q, extra]), np.concatenate([a, np.tile(a[big], len(offs))])


def _simplify(P, eps):
    """Douglas-Peucker on an open line of points (n, 2) -> the kept points."""
    P = np.asarray(P, float)
    if len(P) < 3: return P
    keep = np.zeros(len(P), bool); keep[[0, -1]] = True; todo = [(0, len(P) - 1)]
    while todo:
        i, j = todo.pop()
        if j - i < 2: continue
        d = P[j] - P[i]; L = np.hypot(*d); q = P[i + 1:j] - P[i]
        dist = np.abs(d[0] * q[:, 1] - d[1] * q[:, 0]) / L if L > 1e-9 else np.hypot(q[:, 0], q[:, 1])
        k = int(np.argmax(dist))
        if dist[k] > eps: keep[i + 1 + k] = True; todo += [(i, i + 1 + k), (i + 1 + k, j)]
    return P[keep]


def wall_shapes(Q, a, lo, hi, h, path=None, res=0.05, known=None, eps=0.06):
    """Walls of any shape (16 Dec, owner: "wall means something that comes from ceiling to floor and doesn't let us pass ... it
    may be circular, rectangular, a line"). walls_cells finds one right-angled outline and reports walls only along it: a hall
    with columns, a curved counter wall and corridors got none. Here a wall is every patch of floor plan whose height is filled
    from knee to above head (the same measure: at least 5 of 8 slices from 0.3 m up, the top ones among them), whatever its
    shape: the patch's own border is traced and returned as a closed polygon.
    Not walls: where people walked (within 0.25 m of the filmed walk), patches under 0.4 m across (posts, plants, noise),
    patches that do not stand at floor one can reach from the walk (what is seen through a window, floaters outside), and
    patches that lie along a wall already in `known` ([[x0, z0, x1, z1]]: walls_cells' own), so a room is not drawn twice.
    -> list of closed polygons [[x, z], ...] in room metres (a hole in a patch, such as the inside of a ring, is its own polygon)."""
    from scipy import ndimage
    Q, a, lo, hi = np.asarray(Q, float), np.asarray(a, float), np.asarray(lo, float), np.asarray(hi, float)
    ok = (a > 0.2) & np.all((Q[:, [0, 2]] >= lo[[0, 2]]) & (Q[:, [0, 2]] <= hi[[0, 2]]), 1); P = Q[ok]
    if len(P) < 200: return []
    ys = np.linspace(0.3, min(0.9 * h, 2.6), 9); u0 = lo[[0, 2]] - res; shape = tuple(((hi[[0, 2]] - lo[[0, 2]]) / res).astype(int) + 3)
    ij = ((P[:, [0, 2]] - u0) / res).astype(int); inb = np.all((ij >= 0) & (ij < shape), 1); ij = ij[inb]; y = P[inb, 1]
    occ = lambda m: np.bincount(ij[m, 0] * shape[1] + ij[m, 1], minlength=shape[0] * shape[1]).reshape(shape) > 0
    sl = [ndimage.binary_dilation(occ((y > y0) & (y < y1))) for y0, y1 in zip(ys[:-1], ys[1:])]
    # the slices are grown by a cell so that a wall leaning a few centimetres still stacks up; the footprint itself is then cut
    # back to where splats really are between knee and head, or every wall would come out 10 cm thicker
    foot = ndimage.binary_closing(np.pad(occ((y > ys[0]) & (y < ys[-1])), 2), np.ones((3, 3), bool))[2:-2, 2:-2]
    wall = (np.sum(sl, 0) >= 5) & (sl[-1] | sl[-2]) & foot
    r = lambda m: max(1, int(round(m / res))); reach = None
    path = np.zeros((0, 3)) if path is None else np.asarray(path, float).reshape(-1, 3)
    if len(path):
        pj = ((path[:, [0, 2]] - u0) / res).astype(int); pj = pj[np.all((pj >= 0) & (pj < shape), 1)]; pc = np.zeros(shape, bool); pc[pj[:, 0], pj[:, 1]] = True
        wall &= ~ndimage.binary_dilation(pc, iterations=r(0.25))
    wall = ndimage.binary_closing(np.pad(wall, 2), np.ones((3, 3), bool))[2:-2, 2:-2]
    if len(path) and pc.any():                                                            # the place itself: the floor one can get to from the
        free = (ndimage.binary_closing(occ(np.abs(y) < 0.2), iterations=r(0.15)) | ndimage.binary_dilation(pc, iterations=r(0.6))) & ~wall   # walk, not through walls
        lf, _ = ndimage.label(free); ids = np.unique(lf[pc & free]); ids = ids[ids > 0]
        if len(ids):
            ins = np.isin(lf, ids); reach = ndimage.binary_dilation(ins, iterations=r(0.35))   # a wall stands at that floor; what is seen through a window does not
            wall &= ndimage.binary_dilation(ins, iterations=r(0.8))                         # and it is drawn 0.8 m deep at most: what lies behind it is not this place
    if known:                                                                              # cells along a wall that is already drawn
        near = np.zeros(shape, bool)
        for sg in known:
            p0, p1 = (np.array(sg[:2], float) - u0) / res, (np.array(sg[2:], float) - u0) / res; n = int(np.hypot(*(p1 - p0))) + 2
            pts = np.round(p0 + np.linspace(0, 1, n)[:, None] * (p1 - p0)).astype(int); pts = pts[np.all((pts >= 0) & (pts < shape), 1)]; near[pts[:, 0], pts[:, 1]] = True
        near = ndimage.binary_dilation(near, iterations=r(0.3))
    lab, n = ndimage.label(wall, np.ones((3, 3), int)); keep = np.zeros(shape, bool)
    for k, sl_ in enumerate(ndimage.find_objects(lab), 1):
        m = lab[sl_] == k; ext = max(m.shape) * res
        if ext < 0.4 or m.sum() * res * res < 0.04: continue
        if known and near[sl_][m].mean() > 0.6: continue
        if reach is not None and not reach[sl_][m].any(): continue
        keep[sl_] |= m
    if not keep.any(): return []
    # the border of the kept patches: unit edges between a wall cell and a free one, the wall on the left, chained into loops
    pad = np.pad(keep, 1); nxt = {}
    for i, j in zip(*np.nonzero(keep)):
        for (di, dj), e in (((-1, 0), ((i, j + 1), (i, j))), ((1, 0), ((i + 1, j), (i + 1, j + 1))), ((0, -1), ((i, j), (i + 1, j))), ((0, 1), ((i + 1, j + 1), (i, j + 1)))):
            if not pad[i + 1 + di, j + 1 + dj]: nxt.setdefault(e[0], []).append(e[1])
    out = []
    while nxt:
        p0 = next(iter(nxt)); loop, p = [p0], p0
        while True:
            q = nxt[p].pop()
            if not nxt[p]: nxt.pop(p)
            p = q
            if p == p0 or p not in nxt: break
            loop.append(p)
        if len(loop) < 8: continue                                                         # under 0.4 m of border
        L = np.array(loop + [loop[0]], float) * res + u0; S = _simplify(L, eps)[:-1]
        if len(S) >= 3 and np.ptp(S, 0).max() < 0.3: continue                               # a pinhole in a wall, a crumb beside it
        if len(S) >= 3: out.append([[round(float(x), 3), round(float(z), 3)] for x, z in S])
    return out


def _loops(mask):
    """The borders of a cell mask as closed loops of grid corners [(i, j), ...], the mask on the left of the way round."""
    pad = np.pad(mask, 1); nxt = {}
    for i, j in zip(*np.nonzero(mask)):
        for (di, dj), e in (((-1, 0), ((i, j + 1), (i, j))), ((1, 0), ((i + 1, j), (i + 1, j + 1))), ((0, -1), ((i, j), (i + 1, j))), ((0, 1), ((i + 1, j + 1), (i, j + 1)))):
            if not pad[i + 1 + di, j + 1 + dj]: nxt.setdefault(e[0], []).append(e[1])
    out = []
    while nxt:
        p0 = next(iter(nxt)); loop, p = [p0], p0
        while True:
            q = nxt[p].pop()
            if not nxt[p]: nxt.pop(p)
            p = q
            if p == p0 or p not in nxt: break
            loop.append(p)
        out.append(loop)
    return out


def square_up(L, th=0.0, tol=25.0, eps=0.18, join=0.3, short=1.0, long=2.0):
    """A closed outline [[x, z], ...] made of straight walls (16 Dec, owner: "the wall in map is not straight even"). The outline
    is thinned to its corners (Douglas-Peucker, `eps` m); every side within `tol` degrees of one of the two wall directions (`th`
    radians and across it) becomes exactly that direction, at the mean position of what it replaces; neighbouring sides on the same
    line (within `join` m) become one; corners are where two such lines cross. Slanted pieces that add up to less than `long` m
    are a frayed edge or a worn corner and become steps along the two directions; a longer slanted or round wall keeps its points. -> (m, 2) array, closed by its first point being repeated implicitly."""
    c, s_ = np.cos(th), np.sin(th); Rm = np.array([[c, s_], [-s_, c]]); P = np.asarray(L, float) @ Rm.T
    S = _simplify(np.r_[P, P[:1]], eps)[:-1]
    if len(S) < 3: return np.asarray(L, float)
    t = np.tan(np.radians(tol)); E = []                                                    # sides: [kind, line, length, end point]
    for a, b in zip(S, np.roll(S, -1, 0)):
        d = b - a; k = 0 if abs(d[1]) <= t * abs(d[0]) else 1 if abs(d[0]) <= t * abs(d[1]) else 2    # 0: along u (v fixed), 1: along v (u fixed), 2: free
        E.append([k, 0.0, float(np.hypot(*d)), b.copy(), a.copy()])
    # a round wall: three or more corners in a row that all turn the same way, each by 8 to 65 degrees between sides of like length,
    # 60 degrees or more in all and `long` m or more of wall.
    # Its sides keep their own points whatever their direction (a frayed edge turns left and right; a square corner turns 90)
    nE = len(E); D = np.array([e[3] - e[4] for e in E]); turn = np.degrees(np.arctan2(np.roll(D, 1, 0)[:, 0] * D[:, 1] - np.roll(D, 1, 0)[:, 1] * D[:, 0], (np.roll(D, 1, 0) * D).sum(1)))   # at each side's start
    Ls = np.array([e[2] for e in E]); Lp = np.roll(Ls, 1)                                  # a curve is drawn in sides of like length: a long wall
    bend = (np.abs(turn) >= 8) & (np.abs(turn) <= 65) & (np.maximum(Ls, Lp) <= 2.5 * np.minimum(Ls, Lp)); sg = np.sign(turn); lock = np.zeros(nE, bool)   # meeting a cut corner is not one
    if bend.all() and (sg == sg[0]).all() and np.abs(turn).sum() >= 300 and sum(e[2] for e in E) >= 2 * long: lock[:] = True     # all the way round: a rotunda, a big round column
    else:
        i0 = next((i for i in range(nE) if not bend[i]), 0); i = 0
        while i < nE:
            j = (i0 + i) % nE
            if not bend[j]: i += 1; continue
            run = [j]; i += 1
            while i < nE and bend[(i0 + i) % nE] and sg[(i0 + i) % nE] == sg[run[0]]: run.append((i0 + i) % nE); i += 1
            sides = run[:-1] if len(run) > 1 else run                                       # the sides between those corners
            if len(run) >= 3 and np.abs(turn[run]).sum() >= 60 and sum(E[k_][2] for k_ in sides) >= long: lock[run] = True; lock[(run[0] - 1) % nE] = True   # (a corner the smoothing rounded is short)
    for k_ in np.flatnonzero(lock): E[k_][0] = 2
    # slanted pieces in a row: shorter than `long` m in all, or zigzagging along one of the two wall directions (its ends line up
    # with it), they are the frayed edge of the filmed floor or a worn corner, and each piece takes the direction it is nearer to
    # (a step). A longer run whose pieces all point one slanted way is a slanted wall: one straight side from end to end.
    free = [e[0] == 2 for e in E]
    if any(free) and not all(free):
        i0 = next(i for i in range(nE) if not free[i]); i = 0; E2 = []
        while i < nE:
            j = (i0 + i) % nE
            if not free[j]: E2.append(E[j] + [False]); i += 1; continue
            run = []
            while i < nE and free[(i0 + i) % nE]: run.append((i0 + i) % nE); i += 1
            if any(lock[k_] for k_ in run): E2 += [E[k_] + [True] for k_ in run]; continue    # a round wall: as it is
            ch = E[run[-1]][3] - E[run[0]][4]; along = abs(ch[1]) <= t * abs(ch[0]) or abs(ch[0]) <= t * abs(ch[1])
            cu = ch / max(np.hypot(*ch), 1e-9); same = all(abs(float((E[k_][3] - E[k_][4]) @ cu)) >= np.cos(np.radians(25)) * E[k_][2] and float((E[k_][3] - E[k_][4]) @ cu) > 0 for k_ in run)
            if sum(E[k_][2] for k_ in run) < long or along or not same:                    # frayed, or a zigzag (its pieces point different ways): steps
                for k_ in run: d = E[k_][3] - E[k_][4]; E[k_][0] = 0 if abs(d[0]) >= abs(d[1]) else 1; E2.append(E[k_] + [False])
            else: E2.append([2, 0.0, float(np.hypot(*ch)), E[run[-1]][3], E[run[0]][4], False])   # a slanted wall: one straight side, end to end
        E = E2
    else: E = [e + [bool(lock[k_])] for k_, e in enumerate(E)]
    for e in E: e[1] = float((e[4][1] + e[3][1]) / 2 if e[0] == 0 else (e[4][0] + e[3][0]) / 2 if e[0] == 1 else 0.0)
    merged = True
    while merged and len(E) > 2:
        merged = False
        for i in range(len(E)):
            j = (i + 1) % len(E); a, b = E[i], E[j]
            if a[0] == b[0] != 2 and abs(a[1] - b[1]) < join:                              # neighbours on one line are one wall
                w = a[2] + b[2]; a[1] = (a[1] * a[2] + b[1] * b[2]) / max(w, 1e-9); a[2] = w; a[3] = b[3]; E.pop(j); merged = True; break
            if b[0] == 2 and b[2] < short and a[0] != 2 and E[(j + 1) % len(E)][0] != 2 and len(E) > 3 and not b[5]:   # a short slanted piece between two straight
                a[3] = (a[3] + b[3]) / 2; E.pop(j); merged = True; break                    # walls is a rounded corner: the walls meet
    out = []
    for i in range(len(E)):
        a, b = E[i], E[(i + 1) % len(E)]; q = a[3]
        if a[0] == 0 and b[0] == 1: out.append([b[1], a[1]])
        elif a[0] == 1 and b[0] == 0: out.append([a[1], b[1]])
        elif a[0] == 0 and b[0] == 0: out += [[q[0], a[1]], [q[0], b[1]]]                    # a step between two parallel walls
        elif a[0] == 1 and b[0] == 1: out += [[a[1], q[1]], [b[1], q[1]]]
        elif a[0] == 0: out.append([q[0], a[1]])
        elif b[0] == 0: out.append([q[0], b[1]])
        elif a[0] == 1: out.append([a[1], q[1]])
        elif b[0] == 1: out.append([b[1], q[1]])
        else: out.append([q[0], q[1]])
    out = np.array(out, float); keep = np.hypot(*(out - np.roll(out, 1, 0)).T) > 1e-6
    return (out[keep] if keep.sum() >= 3 else out) @ Rm


def _inside(P, pts):
    """Which points (m, 2) lie inside the closed outline P (n, 2): even-odd."""
    P = np.asarray(P, float); pts = np.asarray(pts, float).reshape(-1, 2); a_, b_ = P, np.roll(P, -1, 0)
    x, z = pts[:, 0][:, None], pts[:, 1][:, None]
    with np.errstate(divide='ignore', invalid='ignore'):
        cross = ((a_[:, 1] > z) != (b_[:, 1] > z)) & (x < (b_[:, 0] - a_[:, 0]) * (z - a_[:, 1]) / (b_[:, 1] - a_[:, 1]) + a_[:, 0])
    return cross.sum(1) % 2 == 1


def walk_gap(P, W):
    """For walk points W (m, 2) and a closed outline P: (distance to the nearest side, positive on the walk's own side of the
    outline and negative across it; index of that side; whether the walk belongs inside this outline: True for the border of the
    visitor's area, False for a column the walk goes round)."""
    P = np.asarray(P, float); W = np.asarray(W, float).reshape(-1, 2); a_, b_ = P, np.roll(P, -1, 0); d = b_ - a_; L = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-9); u = d / L[:, None]
    t = np.clip(((W[:, None, :] - a_[None]) * u[None]).sum(-1), 0, L[None]); dist = np.linalg.norm(W[:, None, :] - (a_[None] + t[..., None] * u[None]), axis=-1)
    k = dist.argmin(1); ins = _inside(P, W); room = bool(ins.mean() > 0.5)
    return np.where(ins == room, 1.0, -1.0) * dist[np.arange(len(W)), k], k, room


def clear_of_walk(Pm, walk, clear=0.42, most=0.8):
    """A straightened outline moved off the walk. Straightening puts a wall at the mean of the bumps it removes, so it can land
    on, or a little beyond, where someone walked. Every walk point is measured against the side nearest to it; a side with a
    point nearer than `clear` m (or across it) is moved along its own normal, away from the walk, by what is missing (at most
    `most` m a round), and its two corners with it. `clear` = half the border's thickness in the collision + the walker's radius
    + 5 cm. Nothing here assumes which way round the outline runs (16 Dec: an earlier version did, and where that was wrong it
    pushed walls onto the walk: 84 blocked points in a published copy).
    -> (outline, number of walk points still nearer than `clear`)."""
    P = np.array(Pm, float); W = np.asarray(walk, float).reshape(-1, 3)[:, [0, 2]]
    if not len(W) or len(P) < 3: return P, 0
    for it in range(5):
        g, k, room = walk_gap(P, W); bad = g < clear
        if not bad.any(): break
        a_, b_ = P, np.roll(P, -1, 0); d = b_ - a_; u = d / np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-9)[:, None]; nr = np.stack([-u[:, 1], u[:, 0]], 1)
        own = _inside(P, (a_ + b_) / 2 + 0.02 * nr) == room                               # does this normal point to the walk's side?
        away = np.where(own[:, None], -nr, nr); sh = np.zeros(len(P))
        for kk in np.unique(k[bad]): sh[kk] = min(clear - float(g[bad & (k == kk)].min()), most)
        mv = sh[:, None] * away; P = P + mv + np.roll(mv, 1, 0)                            # a corner moves with both of its sides
    g, _, _ = walk_gap(P, W)
    return P, int((g < clear - 0.03).sum())


TIER_BODY = 0.10              # the walker's radius in a place of tiers (0.25 elsewhere: collide.RADIUS): rows of seats 0.7 m apart.
                              # 0.15 at first: 2 to 5 cm to spare on each side between two rows, and the walker rubbed along the seats at a
                              # tenth of its speed (measured in the viewer, tour_c3); 0.12 with the seats 0.22 m off the walk (tour_c4) gave room but
                              # left three of the rows; 0.10 with the seats 0.20 m off keeps tour_c3's rows with 7 to 10 cm to spare


def _area_grid(lo, hi, res=0.05):
    """The 5 cm grid walk_area and floor_levels share: (corner (x, z) of cell [0, 0], shape)."""
    lo, hi = np.asarray(lo, float), np.asarray(hi, float); pd = max(1, int(round(0.3 / res))) + 2
    return lo[[0, 2]] - pd * res, tuple(((hi[[0, 2]] - lo[[0, 2]]) / res).astype(int) + 2 * pd + 1)


def floor_levels(Q, a, lo, hi, cams, res=0.05, eye=1.35):
    """The floor under every part of a place that is not on one level (16 Dec, the venue: tiers of seats rising 0.9 m from the
    front row to the last; everything measured from y = 0 called the back rows' floor "a thing at body height", 1,341 of 2,180
    walk points "over a counter", and the walk test 162 blocked). Read where it is known best, under the filmed cameras:
      under a camera  the lowest 15 cm layer of splats, at least 0.5 m below the phone, that is nearly as filled (60 %) as the
                      fullest one there (the tread, not the seat pans above it), in a 45 cm square;
      under a cell    the 40th percentile of what was found under the cameras within 0.7 m (a phone held over a seat reads the
                      seat's own level: the lower readings are the floor), the 15 nearest further away; smoothed over 15 cm,
                      so the steps of the tiers become a ramp a walker goes up without a jump.
    -> None when the place is on one level (fewer than 5 % of the cameras stand 25 cm or more off y = 0: the hall), else
    dict(F=(nx, nz) floor height on _area_grid, walk=(n, 3) the cameras' x, z at eye height above that floor, found, lo, hi)."""
    from scipy import ndimage
    from scipy.spatial import cKDTree
    Q, a, lo, hi = np.asarray(Q, float), np.asarray(a, float), np.asarray(lo, float), np.asarray(hi, float); cams = np.asarray(cams, float).reshape(-1, 3)
    if len(cams) < 20: return None
    u0, shape = _area_grid(lo, hi, res); y0, dy = -1.0, 0.05; ny = int((min(float(hi[1]), 3.5) - y0) / dy) + 1
    ok = (a > 0.2) & (Q[:, 1] >= y0) & (Q[:, 1] < y0 + ny * dy); ij = ((Q[ok][:, [0, 2]] - u0) / res).astype(int); kb = ((Q[ok][:, 1] - y0) / dy).astype(int)
    inb = np.all((ij >= 0) & (ij < shape), 1); H = np.zeros(shape + (ny,), bool); H[ij[inb, 0], ij[inb, 1], kb[inb]] = True
    C = ndimage.uniform_filter(H.astype(np.float32), size=(9, 9, 1)); del H
    C[:, :, 1:-1] = C[:, :, 1:-1] + C[:, :, :-2] + C[:, :, 2:]; ys = y0 + (np.arange(ny) + 0.5) * dy
    ci = ((cams[:, [0, 2]] - u0) / res).astype(int); fl = np.full(len(cams), np.nan)
    for q in np.flatnonzero(np.all((ci >= 0) & (ci < shape), 1)):
        col = C[ci[q, 0], ci[q, 1]]; under = ys < cams[q, 1] - 0.5
        if not under.any() or col[under].max() < 0.5: continue
        j = int(np.flatnonzero(under & (col >= 0.6 * col[under].max()))[0])
        while j + 1 < ny and under[j + 1] and col[j + 1] > col[j]: j += 1
        fl[q] = ys[j]
    del C; v = np.isfinite(fl)
    if v.sum() < 20 or (np.abs(fl[v]) >= 0.25).sum() < max(10, 0.05 * v.sum()): return None
    cxz = cams[v][:, [0, 2]]; f = fl[v]
    for _ in range(2):                                                                     # a reading 20 cm off what the 15 cameras round it read is
        if len(f) < 16: break                                                              # dropped (the venue: a 0.6 m pit in the middle of the seats,
        _, kn = cKDTree(cxz).query(cxz, k=15); keep = np.abs(f - np.median(f[kn], 1)) <= 0.2   # from a few cameras that read the ground under the tiers)
        cxz, f = cxz[keep], f[keep]
    T = cKDTree(cxz); cs = 2                                                               # on every second cell (10 cm), then spread
    gi, gj = np.arange(0, shape[0], cs), np.arange(0, shape[1], cs); pts = np.stack(np.meshgrid(u0[0] + (gi + 0.5 * cs) * res, u0[1] + (gj + 0.5 * cs) * res, indexing='ij'), -1).reshape(-1, 2)
    near = T.query_ball_point(pts, 0.7); _, k5 = T.query(pts, k=min(15, len(f)))
    Fc = np.array([np.percentile(f[i_], 40) if len(i_) >= 5 else np.median(f[np.atleast_1d(k_)]) for i_, k_ in zip(near, k5)]).reshape(len(gi), len(gj))
    md = ndimage.median_filter(Fc, size=15, mode='nearest'); Fc = np.clip(Fc, md - 0.15, md + 0.15)   # no pit or bump of over 15 cm in 1.5 m of floor
    F = ndimage.gaussian_filter(np.repeat(np.repeat(ndimage.gaussian_filter(Fc, 1.5, mode='nearest'), cs, 0), cs, 1)[:shape[0], :shape[1]], 1.5, mode='nearest')
    F = np.where(np.abs(F) < 0.03, 0.0, F); w = cams.copy(); cc = np.clip(ci, 0, np.array(shape) - 1); w[:, 1] = F[cc[:, 0], cc[:, 1]] + eye
    return dict(F=F, walk=w, found=int(v.sum()), lo=round(float(F.min()), 2), hi=round(float(F.max()), 2))


def walk_area(Q, a, lo, hi, h, path, res=0.05, yaw=0.0, floor=None):
    """Where a visitor can be, and its border as the walls of the tour (16 Dec, owner: "collision detection itself is bad ... i am
    going inside wall"). Measured in the published hall tour, in the viewer's own collision: from the start a body could reach
    213 m2 outside the room, through gaps between pieces of wall and through every side the plan called "open", which had no
    collision at all. Walls found piece by piece always leave gaps; here the border is closed by how it is made:
      the area   floor that was filmed (splats within 30 cm of floor level) or walked (within 0.6 m of the walk), not under
                 anything that fills the height from knee to above head, and joined to the walk without crossing such a thing;
      inside it  a gap of under 0.06 m2 is floor (missing splats); a larger one is a wall or column when a quarter of it is filled
                 floor to ceiling, else furniture, which is left to the room mesh;
      the border of the area and of the walls and columns inside it, made straight (square_up); each side is a `wall` where
                 something tall stands within 35 cm of it, else `open`: the filmed floor just ends there (drawn dashed).
    Every side, wall or open, is solid for the walker: nobody walks where nothing was filmed. Needs the walk.
    `floor`: the floor height on this grid where the place is not on one level (floor_levels): every height below is then
    measured from the floor under it, and the things' heights are given back from y = 0 with their `base`.
    -> dict(polys=[(n, 2) arrays], solid=[[bool per side]], area_m2) or None."""
    from scipy import ndimage
    Q, a, lo, hi = np.asarray(Q, float), np.asarray(a, float), np.asarray(lo, float), np.asarray(hi, float)
    path = np.zeros((0, 3)) if path is None else np.asarray(path, float).reshape(-1, 3)
    ok = (a > 0.2) & np.all((Q[:, [0, 2]] >= lo[[0, 2]]) & (Q[:, [0, 2]] <= hi[[0, 2]]), 1); P = Q[ok]
    if len(P) < 200 or len(path) < 2: return None
    r = lambda m: max(1, int(round(m / res))); pd = r(0.3) + 2
    ys = np.linspace(0.3, min(0.9 * h, 2.6), 9); u0, shape = _area_grid(lo, hi, res)
    ij = ((P[:, [0, 2]] - u0) / res).astype(int); inb = np.all((ij >= 0) & (ij < shape), 1); ij = ij[inb]; y = P[inb, 1]
    Fg = np.zeros(shape) if floor is None else np.nan_to_num(np.asarray(floor, float))     # the floor under each cell
    if floor is not None: y = y - Fg[ij[:, 0], ij[:, 1]]
    occ = lambda m: np.bincount(ij[m, 0] * shape[1] + ij[m, 1], minlength=shape[0] * shape[1]).reshape(shape) > 0
    # eight slices of the height between knee and head, each cell's own: under a low ceiling (the last rows of a hall of tiers:
    # 1.5 m of headroom) they are thinner, so that a row of seats there is not "filled floor to ceiling"
    top_c = np.clip(ys[-1] - Fg, 1.2, ys[-1]); ks = np.floor((y - ys[0]) / (top_c[ij[:, 0], ij[:, 1]] - ys[0]) * 8).astype(int)
    sl = [ndimage.binary_dilation(occ(ks == k_)) for k_ in range(8)]
    foot = ndimage.binary_closing(occ((ks >= 0) & (ks < 8)), np.ones((3, 3), bool))
    # The walk is where the phone was, not where the feet were: someone filming over a counter or a desk holds it out over the
    # thing. Such points stand 0.4 m outside it instead (16 Dec, the hall: the counter's shape was carved along the phone's way
    # over it, and the walk test called 13 points there blocked). "Over a thing": the cell under the point is solid at body
    # height (three or more splat points between 0.3 and 1.6 m), in a patch 0.25 m or more thick, whose top is no higher than
    # 1.25 m: one can reach over a counter, not through a cupboard, so a tall patch on the walk is noise and is cut as before.
    band = (y > 0.3) & (y < 1.6); flat = ij[:, 0] * shape[1] + ij[:, 1]; cnt = np.bincount(flat[band], minlength=shape[0] * shape[1]).reshape(shape)
    topg = np.zeros(shape[0] * shape[1]); hb = (y > 0.3) & (y < 2.2); np.maximum.at(topg, flat[hb], y[hb]); topg = topg.reshape(shape)
    solid_b = ndimage.binary_closing(cnt >= 3, np.ones((3, 3), bool))
    over = ndimage.binary_opening(solid_b & (ndimage.maximum_filter(topg, size=5) <= 1.25), iterations=2); moved = 0
    if over.any():
        over_ = ndimage.binary_dilation(over, iterations=1) if floor is not None else ndimage.binary_dilation(over, iterations=r(0.4))
        keep_off = ndimage.binary_dilation(over, iterations=r(0.4)); _, (ni, nj) = ndimage.distance_transform_edt(keep_off, return_indices=True)   # 0.4: clear of the 0.3 its shape keeps from the walk
        pi = ((path[:, [0, 2]] - u0) / res).astype(int); okp = np.all((pi >= 0) & (pi < shape), 1); path = path.copy()
        for q in np.flatnonzero(okp):
            i_, j_ = pi[q]
            if not over_[i_, j_]: continue                                                 # (16 Dec: only a point over the thing itself; one beside it, a row of seats on each hand, walked there)
            a_, b_ = int(ni[i_, j_]), int(nj[i_, j_])
            if np.hypot(a_ - i_, b_ - j_) * res <= 1.0: path[q, 0], path[q, 2] = u0[0] + (a_ + 0.5) * res, u0[1] + (b_ + 0.5) * res; moved += 1
    pj = ((path[:, [0, 2]] - u0) / res).astype(int); pj = pj[np.all((pj >= 0) & (pj < shape), 1)]; pc = np.zeros(shape, bool); pc[pj[:, 0], pj[:, 1]] = True
    if not pc.any(): return None
    pcd = pc
    if floor is not None:                                                                  # and the lines between positions filmed one after the other
        try:                                                                               # (what the walk test walks: nothing may stand on them). Tiers
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import collide   # only: on one level a line from a point moved off a counter
            dj = ((collide.dense(path, res)[:, [0, 2]] - u0) / res).astype(int); dj = dj[np.all((dj >= 0) & (dj < shape), 1)]; pcd = pc.copy(); pcd[dj[:, 0], dj[:, 1]] = True   # clips its corner
        except Exception: pass
    wall = (np.sum(sl, 0) >= 5) & (sl[-1] | sl[-2]) & foot & ~ndimage.binary_dilation(pc, iterations=r(0.25))
    wall = ndimage.binary_closing(wall, np.ones((3, 3), bool))
    def joined(m):                                                                         # the part of a mask the walk is in
        lf, _ = ndimage.label(m); ids = np.unique(lf[pc & m]); return np.isin(lf, ids[ids > 0])
    W = joined((ndimage.binary_closing(occ(np.abs(y) < 0.3), iterations=r(0.15)) | ndimage.binary_dilation(pc, iterations=r(0.6))) & ~wall)
    if W.sum() * res * res < 1.5: return None
    W = ndimage.binary_closing(W, iterations=r(0.25)) & ~wall                              # the frayed edge of the filmed floor: notches under 0.5 m closed,
    W = joined(ndimage.binary_opening(W, iterations=r(0.2)) | (ndimage.binary_dilation(pc, iterations=r(0.45)) & ~wall))  # tongues under 0.4 m gone (no body fits)
    out_, _ = ndimage.label(~W); edge = np.unique(np.r_[out_[0], out_[-1], out_[:, 0], out_[:, -1]]); S = W.copy()
    for k, sl_ in enumerate(ndimage.find_objects(out_), 1):
        if k in edge or sl_ is None: continue
        m = out_[sl_] == k; tall = wall[sl_][m].sum()
        if m.sum() * res * res < 0.06 or tall < 0.25 * m.sum(): S[sl_] |= m                  # a pinhole, or furniture: not a wall
    tallnear = ndimage.binary_dilation(wall, iterations=r(0.45)); th = np.radians(yaw); polys, solid = [], []; crossed = 0; cols = []
    for loop in _loops(S):
        if len(loop) < 16: continue                                                        # under 0.8 m of border
        Pm = square_up(np.array(loop, float) * res + u0, th)
        if len(Pm) < 3: continue
        Pm, cr = clear_of_walk(Pm, path)
        if floor is not None and np.ptp(Pm, 0).max() < 0.15: continue                       # a speck
        if cr and floor is not None and np.ptp(Pm, 0).max() < 1.5:
            # a column or stand (never the area's own border: under 1.5 m across) that the walk goes round too closely for
            # straight sides to keep off it: what of it is a body's width from the walk, in its own shape
            gi_, gj_ = np.mgrid[0:shape[0], 0:shape[1]]; cm_ = _inside(Pm, np.c_[u0[0] + (gi_.ravel() + 0.5) * res, u0[1] + (gj_.ravel() + 0.5) * res]).reshape(shape)
            cm_ &= ~ndimage.binary_dilation(pcd, iterations=r(0.3)); lb_, nb_ = ndimage.label(cm_)
            if not nb_: continue
            cm_ = lb_ == 1 + int(np.argmax(ndimage.sum(cm_, lb_, range(1, nb_ + 1)))); lp_ = max(_loops(cm_), key=len)
            Pm = _simplify(np.array(lp_ + [lp_[0]], float) * res + u0, 0.03)[:-1]
            if len(Pm) >= 3: cols.append(dict(poly=Pm, base=round(float(Fg[cm_].min()), 2), top=round(float(Fg[cm_].max() + h), 2)))   # a thing of its own shape, floor
            continue                                                                       # to ceiling: not sides of the border (those are boxes 24 cm thick)
        crossed += cr
        flags = []
        for p_, q_ in zip(Pm, np.roll(Pm, -1, 0)):
            k_ = max(2, int(np.hypot(*(q_ - p_)) / 0.1) + 1); pts = ((p_ + np.linspace(0, 1, k_)[:, None] * (q_ - p_) - u0) / res).astype(int)
            pts = pts[np.all((pts >= 0) & (pts < shape), 1)]; flags.append(bool(len(pts) and tallnear[pts[:, 0], pts[:, 1]].mean() >= 0.4))
        polys.append(Pm); solid.append(flags)
    if not polys: return None
    # Things standing inside the area (16 Dec, owner: the collision "has to be very precise and smart and not be bulging out here
    # and there"). Until now they collided as the room mesh: a fused, decimated surface, lumpy and fatter than the things. Here each
    # is its own footprint, read from the splats at body height (0.3 to 1.6 m), made straight like the walls, with its own height:
    #   solid     a 5 cm cell with three or more splat points in that band;
    #   a thing   a patch of such cells 0.3 m or more across, standing on the floor (a third of it has splats below 1 m: a sign or
    #             lamp hanging into the band is not in the way), inside the area, and not where someone walked (within 0.3 m);
    #   its shape the patch's own outer border (holes filled: a cupboard is seen as its sides only), kept 0.3 m off the walk;
    #   its top   its own height in every cell (see below), up to 2.2 m.
    objects = []
    try:
        # how far a thing keeps from the walk: 0.3 m and an outline 0.36 m off. Between tiers of seats (rows 0.7 m apart in the
        # venue, each 0.45 m deep, walked on both sides) that leaves nothing of a row, and 0.25 m leaves a 10 cm fence in a way
        # exactly as wide as the walker: there the walker is 0.2 m wide (TIER_BODY: walls.json `body`, the page's capsule and the
        # walk test use it) and a thing keeps 0.2 m from the walk, in the shape its own cells have: a row keeps 0.3 m of itself
        off, clr = (0.20, None) if floor is not None else (0.3, 0.36)
        excl = ndimage.binary_dilation(pcd, iterations=r(off)) if floor is None else ndimage.distance_transform_edt(~pcd) * res <= off   # tiers: a true 0.2 m, on the slant too
        ob = solid_b & S & ~wall & ~excl
        low = occ((y > 0.15) & (y < 1.0)); lab_o, _ = ndimage.label(ob, np.ones((3, 3), int)); cell_of = ij[:, 0] * shape[1] + ij[:, 1]
        for k, sl_ in enumerate(ndimage.find_objects(lab_o), 1):
            m = lab_o[sl_] == k
            if max(m.shape) * res < 0.3 or m.sum() * res * res < 0.04 or low[sl_][m].mean() < 0.33: continue
            full = np.zeros(shape, bool); full[sl_] = ndimage.binary_fill_holes(m)
            if floor is not None: full &= ~excl                                            # (a hole that is the walk through it stays a hole)
            if not full.any(): continue
            lp = max(_loops(full), key=len)
            # its own outline, not a box (16 Dec, owner: "its making cuboidal shapes which is not correct ... it should depend on shape
            # of the objects"): the border of the patch thinned by 3 cm only, so a round table stays round and a slanted desk slanted
            L_ = np.array(lp + [lp[0]], float) * res + u0; Po = _simplify(L_, 0.03)[:-1]
            if len(Po) < 3: continue
            if clr: Po, _ = clear_of_walk(Po, path, clear=clr)                             # 0.36: the walker's radius + a 5 cm cell + 6 cm
            if np.ptp(Po, 0).max() < 0.25: continue
            gi, gj = np.arange(sl_[0].start, sl_[0].stop), np.arange(sl_[1].start, sl_[1].stop)
            inP = _inside(Po, np.stack([np.broadcast_to(u0[0] + (gi + 0.5)[:, None] * res, m.shape), np.broadcast_to(u0[1] + (gj + 0.5)[None, :] * res, m.shape)], -1).reshape(-1, 2)).reshape(m.shape)
            full[sl_] &= inP                                                              # its cells end where its outline was moved to
            if not full[sl_].any(): continue
            if floor is not None:                                                         # and its outline is theirs again (the moved one can bulge
                lb_, nb_ = ndimage.label(full)                                            # across a line of the walk): the largest piece of them
                if nb_ > 1: full = lb_ == 1 + int(np.argmax(ndimage.sum(full, lb_, range(1, nb_ + 1))))
                lp = max(_loops(full), key=len); Po = _simplify(np.array(lp + [lp[0]], float) * res + u0, 0.03)[:-1]
                if len(Po) < 3 or np.ptp(Po, 0).max() < 0.25: continue
            # and its own height at every 5 cm of it: the highest splat in each cell up to 2.2 m (a chair's seat is lower than its
            # back, a counter has its top), a cell with none taking its neighbours'; 3 x 3 median against a lone high splat
            hg = np.where(full[sl_], topg[sl_], 0.0); have = hg > 0.3
            if not have.any(): continue
            if (full[sl_] & ~have).any(): _, (fi, fj) = ndimage.distance_transform_edt(~have, return_indices=True); hg = np.where(full[sl_], hg[fi, fj], 0.0)
            hg = np.where(full[sl_], np.round(ndimage.median_filter(hg, size=3, mode='nearest') / 0.05) * 0.05, 0.0); hg = np.where(full[sl_], np.maximum(hg, 0.35), 0.0)
            base = float(Fg[sl_][full[sl_]].min()); hg = np.where(full[sl_], hg + Fg[sl_], 0.0)
            objects.append(dict(poly=Po, top=round(float(hg.max()), 2), base=round(base, 2),
                                cells=dict(x0=round(float(u0[0] + sl_[0].start * res), 4), z0=round(float(u0[1] + sl_[1].start * res), 4), res=res, h=np.round(hg, 2).tolist())))
    except Exception as e: print('things inside the area skipped:', type(e).__name__, str(e)[:160], flush=True)
    objects += cols
    out = dict(polys=polys, solid=solid, area_m2=round(float(W.sum() * res * res), 1), crossed=crossed, objects=objects, walk=path, moved=moved)
    if floor is not None:                                                                  # the floor to walk on, 10 cm cells, 0 away from the area
        gi_, gj_ = np.mgrid[0:shape[0], 0:shape[1]]; big_ = max(polys, key=lambda Pm_: float(np.ptp(Pm_, 0).prod()))   # the area and all inside its straightened border
        in_ = _inside(big_, np.c_[u0[0] + (gi_.ravel() + 0.5) * res, u0[1] + (gj_.ravel() + 0.5) * res]).reshape(shape)
        Fa = np.where(ndimage.binary_dilation(S | in_, iterations=r(0.6)), Fg, 0.0); m2 = (shape[0] // 2) * 2, (shape[1] // 2) * 2
        out['floor'] = dict(x0=round(float(u0[0]), 4), z0=round(float(u0[1]), 4), res=2 * res, h=np.round(Fa[:m2[0], :m2[1]].reshape(m2[0] // 2, 2, m2[1] // 2, 2).mean((1, 3)), 2).tolist())
        cc = np.clip(((path[:, [0, 2]] - u0) / res).astype(int), 0, np.array(shape) - 1); path = path.copy(); path[:, 1] = Fg[cc[:, 0], cc[:, 1]] + 1.35; out['walk'] = path
        out['body'] = TIER_BODY
    return out


def walk_track(cam, eye=1.35, win=31):
    """Every filmed camera position as the walk of the tour, room metres (n, 3), for plan.json `walk`. x and z are the cameras' own;
    the height is `eye` above the floor the person stood on, read from the camera heights over about 30 frames (their median, so a
    phone held low or raised for a moment does not move the floor), never below the ground floor, and exactly on it when within
    40 cm of it (someone filming over a counter holds the phone 15 to 35 cm higher for a long while: the hall kept a lump of room
    mesh beside its counter as "a raised floor"; a stage or stairs lift the camera by more). 16 Dec, the hall: the tour kept only the 120 keyframes of its fly-through as "the filmed walk"; on a 274 m walk
    they are 2.3 m apart, and the straight lines between them ran through a counter and two columns. The walk test called 17
    such points blocked, the collision build cut a body-sized tunnel through real things along them."""
    from scipy import ndimage
    cam = np.asarray(cam, float).reshape(-1, 3)
    if not len(cam): return cam
    fl = np.maximum(ndimage.median_filter(cam[:, 1], size=min(win, max(1, len(cam) // 2 * 2 - 1)), mode='nearest') - eye, 0.0); fl[fl < 0.4] = 0.0   # under two steps: the hand, not the floor
    return np.c_[cam[:, 0], fl + eye, cam[:, 2]]


def ground_walk(walk, Q, a, eye=1.35, rad=0.35):
    """Walk points that walk_track put above the ground floor, back on it where the ground floor itself was filmed under them.
    walk_track reads the floor level from how high the camera was; someone filming over a counter holds the phone high for a
    while, and that looked like 15 to 30 cm of raised floor (16 Dec, the hall: the room mesh was kept as "the surface of a
    raised floor" all round the counter, 13 blocked points). On stairs or a stage the ground floor is not there to be seen.
    A point stays raised unless at least five opaque splats lie within 12 cm of floor level inside `rad` m of it, and at least
    as many as lie at the level it was thought to stand on. -> (walk, number of points put back)."""
    w = np.array(walk, float).reshape(-1, 3); up = np.flatnonzero(w[:, 1] > eye + 0.01)
    if not len(up): return w, 0
    from scipy.spatial import cKDTree
    Q, a = np.asarray(Q, float), np.asarray(a, float); low = (a > 0.2) & (Q[:, 1] > -0.2) & (Q[:, 1] < 1.5); T = cKDTree(Q[low][:, [0, 2]]); yl = Q[low][:, 1]; n = 0
    for i in up:
        idx = T.query_ball_point(w[i, [0, 2]], rad)
        if not len(idx): continue
        yy = yl[idx]; fl = w[i, 1] - eye; ground = int((np.abs(yy) < 0.12).sum()); raised = int((np.abs(yy - fl) < 0.12).sum()) if fl >= 0.25 else 0
        if ground >= 5 and ground >= raised: w[i, 1] = eye; n += 1
    return w, n


def _walk(tour):
    """The filmed walk in room metres, (n, 3), from the tour's settings.json (navgrid.camera_path); empty when there is none."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import navgrid
        return navgrid.camera_path(tour)
    except Exception: return np.zeros((0, 3))


def floorplan(run, tour, M=None):
    """Floor plan like splattour's: the model seen from straight above with the ceiling and wall tops cut off (each pixel = the
    highest splat below the cut, in its own colour, holes filled from the nearest splat), walls drawn dark on top (splat density
    between knee and head height). Needs only <run>/full/model.ply, the level matrix and <tour>/plan.json (scale, room box), so
    it can be redone without a GPU: make_tour.py floorplan <run> <tour>. Returns (width, height, pixels per metre)."""
    from plyfile import PlyData
    from PIL import Image
    from scipy import ndimage
    pl = json.load(open(f'{tour}/plan.json')); s = pl['scale']; lo, hi = np.array(pl['box'][:3]), np.array(pl['box'][3:]); h = hi[1] / 1.05
    v = PlyData.read(f'{run}/full/model.ply')['vertex'].data
    if M is None and os.path.exists(f'{run}/full/level.json'): M = np.array(json.load(open(f'{run}/full/level.json'))['matrix'])
    if M is None:                                                                         # older runs: same matrix plan() used
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import to_splat
        M = to_splat.level_matrix(f'{run}/full/nav.json', np.stack([v['x'], v['y'], v['z']], 1).astype(np.float64))
    Q = (np.stack([v['x'], v['y'], v['z']], 1).astype(np.float64) @ M[:3, :3].T + M[:3, 3]) * s
    a = 1 / (1 + np.exp(-v['opacity'].astype(np.float64))); size = np.exp(np.stack([v['scale_0'], v['scale_1'], v['scale_2']], 1).max(1)) * s
    rgb = np.clip(0.5 + 0.28209479 * np.stack([v['f_dc_0'], v['f_dc_1'], v['f_dc_2']], 1), 0, 1)
    wk = _walk(tour)                                                                       # the filmed walk; a phone held high is not a raised floor
    try:
        wk, nfix = ground_walk(wk, Q, a)
        if nfix:
            print(f'floor plan: {nfix} points of the walk put back on the ground floor (the floor was filmed under them: the phone was held high)', flush=True)
            if pl.get('walk') and len(pl['walk']) == len(wk): pl['walk'] = np.round(wk, 3).tolist(); json.dump(pl, open(f'{tour}/plan.json', 'w'))
    except Exception as e: print('walk heights not checked:', type(e).__name__, str(e)[:120], flush=True)
    inside = np.all((Q[:, [0, 2]] >= lo[[0, 2]]) & (Q[:, [0, 2]] <= hi[[0, 2]]), 1)
    span = hi[[0, 2]] - lo[[0, 2]]; px = 900 / span.max(); Wp, Hp = (span * px).astype(int) + 1
    out_px = px; px = min(px, 1 / max(float(np.median(size)), 1e-3)); Wp, Hp = (span * px).astype(int) + 1   # ~1 splat size per pixel
    col = np.clip(((Q[:, 0] - lo[0]) * px).astype(int), 0, Wp - 1); row = np.clip(((Q[:, 2] - lo[2]) * px).astype(int), 0, Hp - 1)
    # photo: every splat under the cut (0.75 x room height: wall tops show as lines, no ceiling) blended from the top down by its
    # opacity, like a camera looking straight down (MCMC models are mostly semi-transparent splats: "solid only" left gaps)
    below = inside & (Q[:, 1] < 0.75 * h) & (Q[:, 1] > -0.05 * h); m = below & (a > 0.02) & (size < 0.3)
    print(f'floor plan: {len(a)} splats, {inside.sum()} inside the room, {below.sum()} under the cut, {m.sum()} drawn; '
          f'opacity median {np.median(a):.2f}, size median {np.median(size) * 100:.1f} cm', flush=True)
    sig = size[m] * px; pid, hh, aa, cc = [], [], [], []                                    # each splat over its own footprint
    for dy in range(-3, 4):
        for dx in range(-3, 4):
            d2 = dy * dy + dx * dx; k = (2.25 * sig ** 2 >= d2) if d2 else np.ones(len(sig), bool)
            r, c = row[m][k] + dy, col[m][k] + dx; ok = (r >= 0) & (r < Hp) & (c >= 0) & (c < Wp)
            pid.append((r * Wp + c)[ok]); hh.append(Q[m, 1][k][ok]); cc.append(rgb[m][k][ok])
            aa.append((a[m][k] * np.exp(-0.5 * d2 / np.maximum(sig[k], 0.5) ** 2))[ok])
    pid, hh, cc = np.concatenate(pid), np.concatenate(hh), np.concatenate(cc); aa = np.clip(np.concatenate(aa), 0, 0.99)
    o = np.lexsort((-hh, pid)); pid, aa, cc = pid[o], aa[o], cc[o]                          # per pixel, top first
    lt = np.log1p(-aa); ex = np.cumsum(lt) - lt                                              # log transmittance before each splat
    st = np.r_[0, np.flatnonzero(np.diff(pid)) + 1]; ex -= np.repeat(ex[st], np.diff(np.r_[st, len(pid)]))
    wgt = aa * np.exp(ex); n = Hp * Wp
    alpha = np.bincount(pid, wgt, n); img = np.stack([np.bincount(pid, wgt * cc[:, k], n) for k in range(3)], -1)
    img = (img / np.maximum(alpha, 1e-6)[:, None]).reshape(Hp, Wp, 3); alpha = alpha.reshape(Hp, Wp)
    has = alpha > 0.2
    dist, (ii, jj) = ndimage.distance_transform_edt(~has, return_indices=True)
    # outline and walls (walls_cells); the picture shows the room only: every gap inside the outline filled from the nearest
    # splat, everything further than 25 cm outside it black (floaters and things seen through a window are not the room)
    wc = walls_cells(Q, a, lo, hi, h, wk); room = np.ones((Hp, Wp), bool); fill = dist <= 4
    if wc:
        g = wc.pop('grid'); rr, cc_ = np.mgrid[0:Hp, 0:Wp]; xz = np.stack([lo[0] + (cc_ + 0.5) / px, lo[2] + (rr + 0.5) / px], -1)
        k = (((xz - g['c0']) @ np.array([[np.cos(g['th']), -np.sin(g['th'])], [np.sin(g['th']), np.cos(g['th'])]]) - g['u0']) / g['res']).astype(int)
        fine = ndimage.binary_dilation(g['fine'], iterations=int(round(0.25 / g['res']))); okk = np.all((k >= 0) & (k < fine.shape), -1)
        room = np.zeros((Hp, Wp), bool); room[okk] = fine[k[okk][:, 0], k[okk][:, 1]]; fill = (fill | (dist <= 0.6 * px)) & room
    else:
        b4 = [[lo[0], lo[2]], [hi[0], lo[2]], [hi[0], hi[2]], [lo[0], hi[2]]]
        wc = dict(walls=[[round(float(v), 3) for v in b4[k] + b4[(k + 1) % 4]] for k in range(4)], open=[], outline=[[round(float(v), 3) for v in q] for q in b4], yaw=0.0, source='box')
    # 16 Dec: the walls are the border of where a visitor can be (walk_area): closed by how it is made, and straight. TOUR_WALLS=cells:
    # the outline fit above and the free shapes below, as until the morning of 16 Dec (walls piece by piece; they left gaps).
    area = lev = None
    if os.environ.get('TOUR_WALLS', 'area') == 'area':
        try:
            Qx, ax = splat_cloud(v, M, s)
            if os.environ.get('TOUR_DUMP_CLOUD'):                                           # for working on walk_area away from the model: its input as 5 cm voxel counts
                try:
                    ok_ = (ax > 0.2) & np.all((Qx[:, [0, 2]] >= lo[[0, 2]]) & (Qx[:, [0, 2]] <= hi[[0, 2]]), 1) & (Qx[:, 1] > -0.5) & (Qx[:, 1] < 3.5)
                    k_ = ((Qx[ok_] - np.array([lo[0], -0.5, lo[2]])) / 0.05).astype(int); n_ = k_.max(0) + 1
                    vox = np.minimum(np.bincount((k_[:, 0] * n_[1] + k_[:, 1]) * n_[2] + k_[:, 2], minlength=int(n_.prod())), 255).astype(np.uint8).reshape(n_)
                    np.savez_compressed(os.environ['TOUR_DUMP_CLOUD'], vox=vox, lo=np.asarray(lo, float), hi=np.asarray(hi, float), h=float(h), yaw=float(wc.get('yaw', 0.0)),
                                        walk=np.asarray(wk, float), walk_raw=np.asarray(pl.get('walk_raw') or [], float))
                except Exception as e: print('cloud not dumped:', type(e).__name__, str(e)[:120], flush=True)
            try:                                                                           # a place not on one level: the floor under the cameras
                raw = np.array(pl.get('walk_raw') or [], float).reshape(-1, 3)
                if len(raw) >= 20 and len(raw) == len(wk) and os.environ.get('TOUR_LEVELS', '1') == '1': lev = floor_levels(Qx, ax, lo, hi, raw)
                if lev: print(f"floor plan: the floor is not on one level: {lev['lo']} to {lev['hi']} m above y = 0, read under {lev['found']} of {len(raw)} cameras", flush=True)
            except Exception as e: print('floor levels skipped:', type(e).__name__, str(e)[:160], flush=True)
            area = walk_area(Qx, ax, lo, hi, h, lev['walk'] if lev else wk, yaw=float(wc.get('yaw', 0.0)), floor=lev['F'] if lev else None); del Qx, ax
        except Exception as e: print('walk area skipped:', type(e).__name__, str(e)[:160], flush=True)
    if area:
        if area.get('moved') or lev:                                                       # the walk where the feet were (walk_area): kept for the collision and the walk test
            if area.get('moved'): print(f"floor plan: {area['moved']} points of the walk were over a counter or desk (the phone was held out): they stand at its edge now", flush=True)
            if pl.get('walk') and len(pl['walk']) == len(area['walk']): pl['walk'] = np.round(area['walk'], 3).tolist(); json.dump(pl, open(f'{tour}/plan.json', 'w'))
        seg = lambda p_, q_: [round(float(p_[0]), 3), round(float(p_[1]), 3), round(float(q_[0]), 3), round(float(q_[1]), 3)]
        sides = [(seg(p_, q_), f) for Pm, fl in zip(area['polys'], area['solid']) for p_, q_, f in zip(Pm, np.roll(Pm, -1, 0), fl) if np.hypot(*(q_ - p_)) >= 0.05]
        big = max(area['polys'], key=lambda Pm: float(np.ptp(Pm, 0).prod()))
        wc.update(walls=[sg for sg, f in sides if f], open=[sg for sg, f in sides if not f], bound=[sg for sg, _ in sides], shapes=[],
                  outline=[[round(float(x), 3), round(float(z), 3)] for x, z in big], source='area', area_m2=area['area_m2'],
                  objects=[dict(poly=[[round(float(x), 3), round(float(z), 3)] for x, z in o_['poly']], top=o_['top'], base=o_.get('base', 0.0)) for o_ in area.get('objects', [])])
        if lev: wc['levels'] = [lev['lo'], lev['hi']]; wc['body'] = area.get('body', 0.25)
        else: wc.pop('levels', None); wc.pop('body', None)
        json.dump(dict(objects=[dict(poly=[[round(float(x), 3), round(float(z), 3)] for x, z in o_['poly']], top=o_['top'], base=o_.get('base', 0.0), cells=o_.get('cells')) for o_ in area.get('objects', [])],
                       floor=area.get('floor')), open(f'{tour}/shapes.json', 'w'))                                         # the same things with their height in every cell: for the collision
        wc['own'] = len(wc['walls'])
        if area.get('crossed'): print(f"floor plan: WARNING {area['crossed']} points of the walk are still within 42 cm of the border (the walk test will show where)", flush=True)
        print(f"floor plan: the visitor's area {area['area_m2']} m2, border of {len(sides)} straight sides in {len(area['polys'])} loops: "
              f"{sum(np.hypot(sg[2] - sg[0], sg[3] - sg[1]) for sg, f in sides if f):.1f} m wall, {sum(np.hypot(sg[2] - sg[0], sg[3] - sg[1]) for sg, f in sides if not f):.1f} m where the filmed floor ends; "
              f"{len(wc['objects'])} things inside, tops {sorted(o_['top'] for o_ in wc['objects'])}", flush=True)
    else:
      try:
        Qx, ax = splat_cloud(v, M, s); own = [list(w_) for w_ in wc['walls']] if wc.get('source') != 'box' else []
        shapes = wall_shapes(Qx, ax, lo, hi, h, wk, known=own); del Qx, ax
        if wc.get('source') == 'box' and shapes: wc.update(walls=[], open=wc['walls'], source='box+shapes')   # a box drawn for want of walls: its sides are not walls
        edges = [[p[0], p[1], q[0], q[1]] for sh in shapes for p, q in zip(sh, sh[1:] + sh[:1]) if np.hypot(q[0] - p[0], q[1] - p[1]) >= 0.08]
        wc['own'] = len(wc['walls']); wc['shapes'] = shapes; wc['walls'] = list(wc['walls']) + edges   # `own`: the first so many are the outline's own lines
        print(f"floor plan: {len(shapes)} walls of free shape, {sum(np.hypot(e[2] - e[0], e[3] - e[1]) for e in edges):.1f} m of border in {len(edges)} pieces", flush=True)
      except Exception as e: print('walls of free shape skipped:', type(e).__name__, str(e)[:160], flush=True)
    img = img[ii, jj] * fill[..., None]
    # walls: opacity-weighted density between knee and head height (vertical surfaces stack up there)
    w = inside & (Q[:, 1] > 0.15 * h) & (Q[:, 1] < 0.85 * h) & (a > 0.3)
    g, _, _ = np.histogram2d(row[w], col[w], bins=(Hp, Wp), range=((0, Hp), (0, Wp)), weights=a[w])
    g = np.log1p(ndimage.gaussian_filter(g, 1.0)); g = np.clip(g / max(np.percentile(g[g > 0], 99), 1e-6), 0, 1) if (g > 0).any() else g
    img = img * (1 - 0.75 * np.clip((g - 0.35) / 0.4, 0, 1))[..., None] * room[..., None]
    W2, H2 = (span * out_px).astype(int) + 1
    Image.fromarray((img * 255).clip(0, 255).astype(np.uint8)).resize((int(W2), int(H2)), Image.LANCZOS).save(f'{tour}/floorplan.png')
    json.dump(dict(height=round(float(h), 2), box=[round(float(x), 3) for x in list(lo) + list(hi)], **wc), open(f'{tour}/walls.json', 'w'))
    print(f"floor plan: {len(wc['walls'])} walls, {len(wc['open'])} open sides, {len(wc['outline'])} corners, turned {wc['yaw']} deg ({wc['source']})", flush=True)
    return int(W2), int(H2), float(out_px)


def colmap_cameras(sparse, examples):
    """gsplat Parser(normalize=True)'s camtoworlds (frames in name order) and points from a COLMAP model alone: no frames, no
    pycolmap. Uses gsplat's own datasets/normalize.py from <examples>, the same steps as datasets/colmap.py (v1.5.3)."""
    import importlib.util
    from thin_model import read_model
    sp = importlib.util.spec_from_file_location('gs_normalize', f'{examples}/datasets/normalize.py'); N = importlib.util.module_from_spec(sp); sp.loader.exec_module(N)
    _, ims, pts = read_model(sparse); C = []
    for i in sorted(ims, key=lambda i: ims[i]['name']):
        w, x, y, z, *tv = ims[i]['qt']; M = np.eye(4); M[:3, 3] = tv
        M[:3, :3] = [[1 - 2 * y * y - 2 * z * z, 2 * x * y - 2 * w * z, 2 * z * x + 2 * w * y], [2 * x * y + 2 * w * z, 1 - 2 * x * x - 2 * z * z, 2 * y * z - 2 * w * x],
                     [2 * z * x - 2 * w * y, 2 * y * z + 2 * w * x, 1 - 2 * x * x - 2 * y * y]]
        C.append(M)
    C = np.linalg.inv(np.stack(C)); P = np.array([p['xyz'] for p in pts.values()], np.float32)
    import norm_fix; fx = norm_fix.fix_raw(os.path.dirname(os.path.dirname(sparse.rstrip('/'))), C, P)   # a room chain: its stored world
    if fx is not None: return fx
    T1 = N.similarity_from_cameras(C); C = N.transform_cameras(T1, C); P = N.transform_points(T1, P)
    T2 = N.align_principal_axes(P); C = N.transform_cameras(T2, C); P = N.transform_points(T2, P)
    if np.median(P[:, 2]) > np.mean(P[:, 2]):
        T3 = np.diag([1.0, -1.0, -1.0, 1.0]); C = N.transform_cameras(T3, C); P = N.transform_points(T3, P)
    return C, P


def detail(path, w=96):
    """How much there is to see in a frame: mean change between neighbouring pixels of a small grey copy (0-255 scale).
    Measured on the six spots of inbox job 20261116-132659-2f21: a bare wall 5.9, a wall with a cable tray 9.7, a door 10.3,
    switch panels 17-24."""
    from PIL import Image
    im = Image.open(path); im.draft('L', (2 * w, 2 * w)); g = np.asarray(im.convert('L').resize((w, max(8, w * im.size[1] // im.size[0]))), np.float32)
    return float(np.abs(np.diff(g, axis=0)).mean() + np.abs(np.diff(g, axis=1)).mean())


def spot_frames(paths, n=6, score=detail):
    """Frame numbers of the n photo spots: evenly spaced along the walk, but a spot that faces a bare wall (under half the
    detail of a typical frame of this video) moves to the most detailed frame within a third of the spacing (owner's panel
    room, 16 Nov: spot 2 of 6 was a blank wall). Still in walk order, never two on one frame."""
    N = len(paths); base = [int(i) for i in np.linspace(0, N - 1, n + 2).astype(int)[1:-1]]
    if N < 4 * n: return base
    memo = {}; sc = lambda i: memo[i] if i in memo else memo.setdefault(i, score(paths[i]))
    typical = float(np.median([sc(int(i)) for i in np.unique(np.linspace(0, N - 1, min(N, 60)).astype(int))]))
    half = max(1, (N - 1) // (n + 1) // 3); out = []
    for i in base:
        if sc(i) < 0.5 * typical:
            i = max((int(j) for j in np.unique(np.linspace(i - half, i + half, 15).astype(int))), key=sc)
        out.append(i)
    return out


def lens_fov(width, fx):
    """The frames' HORIZONTAL field of view, degrees. The viewer applies a camera's fov to the longer side of the window
    (horizontal on a laptop or a phone held sideways), so the vertical angle showed every spot zoomed in ~1.5x."""
    return float(np.clip(np.degrees(2 * np.arctan(width / 2 / fx)), 10, 140))


def look_inside(pos, d, lo, hi, look, margin=0.3, least=0.6):
    """How far ahead of `pos` along `d` a spot's look target (and its marker in the room) goes: `look`, but never through the
    room box: `margin` short of the wall it would hit, at least `least` so the view direction stays well defined."""
    pos, d, lo, hi = (np.asarray(x, float) for x in (pos, d, lo, hi)); far = np.inf
    for a in (0, 2):                                                                      # the walls (x, z); floor and ceiling do not limit it
        if abs(d[a]) > 1e-6:
            w = (hi[a] - pos[a]) / d[a] if d[a] > 0 else (lo[a] - pos[a]) / d[a]
            if w > 0: far = min(far, w)
    return float(max(least, min(look, far - margin))) if np.isfinite(far) else float(look)


def respot(run, tour, examples):
    """Spots of a built tour moved to the exact filmed camera poses (their thumbnails), and the guided walk smoothed over at
    most 6 frames (owner, 1 Nov, house: spots 3-5 sat ~1 m off the walk, inside furniture). plan() smoothed the path over
    len/60 frames: fine for 411 frames (r 6), but 16 for the house's 982, which cut corners at doors. Needs <run>/sparse/0,
    <run>/full/level.json and the tour's plan.json / settings.json / overlay.json; checks first that the cameras rebuilt here
    reproduce the tour's own walk track (same normalisation as the trainer) before changing anything."""
    C, _ = colmap_cameras(f'{run}/sparse/0', examples)
    from thin_model import read_model
    _, cw, _, prm = next(iter(read_model(f'{run}/sparse/0')[0].values()))                    # the lens: horizontal fov of the frames
    fov_h = lens_fov(cw, prm[0])
    M = np.array(json.load(open(f'{run}/full/level.json'))['matrix']); R, t = M[:3, :3], M[:3, 3]
    pl = json.load(open(f'{tour}/plan.json')); sc = pl['scale']; lo, hi = np.array(pl['box'][:3]), np.array(pl['box'][3:])
    st = json.load(open(f'{tour}/settings.json')); ov = json.load(open(f'{tour}/overlay.json'))
    cam = (C[:, :3, 3] @ R.T + t) * sc; fwd = C[:, :3, 2] @ R.T; fn = fwd / np.linalg.norm(fwd, axis=1, keepdims=True)
    tr = st['animTracks'][0]; fov0 = tr['keyframes']['values']['fov'][0]; fov = fov_h; n = len(cam)
    keys = np.unique(np.linspace(0, n - 1, min(n, 120)).astype(int)); old = np.array(tr['keyframes']['values']['position']).reshape(-1, 3)
    assert len(keys) == len(old), f'{len(old)} walk keys in the tour, {len(keys)} from the cameras: not changed'
    # the track as plan() made it: the smoothing it wrote down, else the two it has ever used (n//60 before 1 Nov, capped at 6 since;
    # 27 Nov: only n//60 was tried here, so tours of walks over 420 frames were never repaired)
    r0, err = min(((q, float(np.abs(smooth(cam, q)[keys] - old).max())) for q in ([pl['smooth']] if pl.get('smooth') else [max(2, n // 60), max(2, min(6, n // 60))])), key=lambda e: e[1])
    assert err < 0.01, f'cameras do not match the tour (max {err:.3f} m): not changed'
    look = 0.25 * float(np.linalg.norm(hi[[0, 2]] - lo[[0, 2]])); r = max(2, min(6, n // 60))
    if not pl.get('walk'):                                                                # a tour built before 16 Dec: every filmed position, now that
        pl['walk'] = np.round(walk_track(cam), 3).tolist(); pl['walk_raw'] = np.round(cam, 3).tolist(); json.dump(pl, open(f'{tour}/plan.json', 'w'))   # the cameras are proven to be this tour's
    cs = smooth(cam, r); fs = smooth(fwd, r); fs /= np.linalg.norm(fs, axis=1, keepdims=True)
    P = lambda a, b, i, d=None: dict(position=[round(float(x), 4) for x in a[i]], target=[round(float(x), 4) for x in a[i] + (d or look) * b[i]], fov=round(fov, 1))
    tr['keyframes']['values']['position'] = [float(x) for k in keys for x in P(cs, fs, k)['position']]
    tr['keyframes']['values']['target'] = [float(x) for k in keys for x in P(cs, fs, k)['target']]
    tr['keyframes']['values']['fov'] = [round(fov, 1)] * len(keys)
    for c_ in [a_['camera']['initial'] for a_ in st['annotations'] if a_.get('camera', {}).get('initial')] + [c_['initial'] for c_ in st.get('cameras', [])]: c_['fov'] = round(fov, 1)
    spots = pl.get('spots') or np.linspace(0, n - 1, 8).astype(int)[1:-1]; moved = []           # the frames plan() chose (spot_frames)
    for k, i in enumerate(spots):
        a = st['annotations'][k]; e = P(cam, fn, i, look_inside(cam[i], fn[i], lo, hi, look)); moved.append(round(float(np.linalg.norm(np.array(a['camera']['initial']['position']) - cam[i])), 2))
        a['camera']['initial'] = e; a['position'] = e['target']; ov['spots'][k].update(x=float(cam[i][0]), z=float(cam[i][2]))
    json.dump(st, open(f'{tour}/settings.json', 'w')); json.dump(ov, open(f'{tour}/overlay.json', 'w'))
    pl['smooth'] = r; json.dump(pl, open(f'{tour}/plan.json', 'w'))
    if os.path.exists(f'{tour}/tour.json'):
        ti = json.load(open(f'{tour}/tour.json')); ti.update(fov=round(fov, 1), fov_kind='horizontal'); json.dump(ti, open(f'{tour}/tour.json', 'w'), indent=1)
    print('respot: track check', round(err, 4), 'm; spots moved (m):', moved, '; walk smoothing', r0, '->', r, '; fov', fov0, '->', round(fov, 1), 'horizontal', flush=True)
    return dict(check_m=err, moved_m=moved, smoothing=[r0, r], fov=[fov0, round(fov, 1)])


def photos(paths, pos, rot, K, Wd, Hd, tour, long=int(os.environ.get('TOUR_PHOTO_PX', 1280)), q=int(os.environ.get('TOUR_PHOTO_Q', 80))):
    """Real-photo detail (11 Dec, photo_overlay.js): every filmed frame at <long> px and its camera in room metres, so the page
    can project the real frames onto the room's surfaces when the visitor stops (the training-free core of Sample&Fuse,
    arXiv 2612.13496). photos.json: w, h, fx, fy, cx, cy (pixels at w x h) and per frame [x, y, z, R row-major] with R's columns
    the camera's right, down and forward axes (OpenCV) in room coordinates."""
    from PIL import Image
    os.makedirs(f'{tour}/photos', exist_ok=True); k = min(1.0, long / max(Wd, Hd)); w, h = int(round(Wd * k)), int(round(Hd * k))
    cams, files = [], []
    for i, f in enumerate(paths):
        n = f'photos/p{i:04d}.jpg'; Image.open(f).convert('RGB').resize((w, h), Image.LANCZOS).save(f'{tour}/{n}', quality=q)
        Rn = np.asarray(rot[i], float); Rn = Rn / np.linalg.norm(Rn, axis=0, keepdims=True)
        cams.append([round(float(x), 5) for x in list(pos[i]) + list(Rn.reshape(-1))]); files.append(n)
    json.dump(dict(w=w, h=h, fx=float(K[0, 0] * k), fy=float(K[1, 1] * k), cx=float(K[0, 2] * k), cy=float(K[1, 2] * k), files=files, cams=cams),
              open(f'{tour}/photos.json', 'w'))
    print('photos:', len(files), 'frames at', w, 'x', h, flush=True)


def plan(examples, data, run, tour):
    sys.path.insert(0, examples); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from datasets.colmap import Parser
    from plyfile import PlyData
    import to_splat
    os.makedirs(tour, exist_ok=True)
    import norm_fix; p = norm_fix.fix(Parser(data, factor=1, normalize=True, test_every=8), run if os.path.exists(f'{run}/norm.json') else data); C = p.camtoworlds; nav = f'{run}/full/nav.json'   # room chains: norm.json
    if os.path.exists(f'{run}/full/level.json'): M = np.array(json.load(open(f'{run}/full/level.json'))['matrix'])
    else:
        v = PlyData.read(f'{run}/full/model.ply')['vertex'].data; M = to_splat.level_matrix(nav, np.stack([v['x'], v['y'], v['z']], 1).astype(np.float64))
    R, t = M[:3, :3], M[:3, 3]
    # metres: SfM has no scale; the phone was held ~1.35 m above the floor, so scale the median camera height to that. Then the
    # viewer's walk mode (eyes at 1.3 m) walks exactly where the video was filmed, where the model is at its best
    s = float(1.35 / max(np.median(C[:, :3, 3] @ R[1] + t[1]), 1e-6))
    L = lambda x: (x @ R.T + t) * s                                                        # model world -> room coordinates, metres
    cam = L(C[:, :3, 3]); fwd = C[:, :3, 2] @ R.T; pts = L(p.points)
    # room box: SfM points, 3rd-97th percentile horizontally (+12 %), floor - 5 % to the 99th percentile height (+5 %)
    lo, hi = np.percentile(pts, 3, 0), np.percentile(pts, 97, 0); pad = 0.12 * (hi - lo); lo, hi = lo - pad, hi + pad
    h = np.percentile(pts[:, 1], 99); lo[1], hi[1] = -0.05 * h, 1.05 * h
    E = euler_xyz(R @ F)                                                                   # file' = F E F p + F t  ->  E = R F
    spots = spot_frames(p.image_paths)                                                     # evenly spaced, none facing a bare wall
    r = max(2, min(6, len(cam) // 60))                                                     # walk smoothing, <= 6: see respot
    json.dump(dict(rotate=E.tolist(), translate=t.tolist(), scale=s, box=lo.tolist() + hi.tolist(), spots=spots, smooth=r,
                   walk=np.round(walk_track(cam), 3).tolist(), walk_raw=np.round(cam, 3).tolist()), open(f'{tour}/plan.json', 'w'))            # every filmed position (navgrid.camera_path)
    room_collision(pts, h, f'{tour}/room_collision.glb')
    # cameras in room coordinates, in walk order (Parser sorts the frame names = video order)
    K = p.Ks_dict[p.camera_ids[0]]; Wd, Hd = p.imsize_dict[p.camera_ids[0]]
    try:                                       # every filmed camera in room metres (gemini_places.py lifts what it names onto the mesh)
        np.savez(f'{run}/cams_room.npz', pos=cam, rot=np.einsum('ij,njk->nik', R, C[:, :3, :3]), K=np.asarray(K, float), size=[Wd, Hd],
                 images=np.array([os.path.abspath(x) for x in p.image_paths]))
    except Exception as e: print('room cameras not saved:', str(e)[:120], flush=True)
    if os.environ.get('TOUR_PHOTOS', '0') == '1':           # off by default since 12 Dec (38 MB a tour, no visible gain); real-photo detail (photo_overlay.js): the filmed frames and their cameras
        try: photos(p.image_paths, cam, np.einsum('ij,njk->nik', R, C[:, :3, :3]), K, Wd, Hd, tour)
        except Exception as e: print('photos not written:', str(e)[:160], flush=True)
    fov = lens_fov(Wd, K[0, 0])                                                            # HORIZONTAL (27 Nov: the 1 Nov fix was lost in a revert)
    cs, fs = smooth(cam, r), smooth(fwd, r); fs /= np.linalg.norm(fs, axis=1, keepdims=True)
    look = 0.25 * float(np.linalg.norm(hi[[0, 2]] - lo[[0, 2]]))                            # look-at distance ~ quarter of the room
    pose = lambda i: dict(position=[round(float(x), 4) for x in cs[i]], target=[round(float(x), 4) for x in cs[i] + look * fs[i]], fov=round(fov, 1))
    fn = fwd / np.linalg.norm(fwd, axis=1, keepdims=True)                                 # spots: the exact filmed pose, as their thumbnail
    exact = lambda i: dict(position=[round(float(x), 4) for x in cam[i]], fov=round(fov, 1),   # the marker (= target) never behind a wall
                           target=[round(float(x), 4) for x in cam[i] + look_inside(cam[i], fn[i], lo, hi, look) * fn[i]])
    centre = (lo + hi) / 2; start = int(np.argmin(np.linalg.norm((cam - centre)[:, [0, 2]], axis=1)))   # nearest to the middle
    keys = np.unique(np.linspace(0, len(cam) - 1, min(len(cam), 120)).astype(int)); dur = round(len(cam) / 6.0, 1)
    frames = [int(round(k / (len(cam) - 1) * dur * 30)) for k in keys]                        # keyframe times are frame numbers
    track = dict(name='Walk', duration=dur, frameRate=30, loopMode='repeat', interpolation='spline', smoothness=1,
                 keyframes=dict(times=frames,
                                values=dict(position=[float(x) for k in keys for x in pose(k)['position']],
                                            target=[float(x) for k in keys for x in pose(k)['target']], fov=[fov] * len(keys))))
    ann = [dict(position=exact(i)['target'], title=f'Spot {n + 1}', text='Real filmed view', camera=dict(initial=exact(i))) for n, i in enumerate(spots)]
    oann, oitems = objects_layer(run, tour, cam, fov, len(ann)); ann += oann
    settings = dict(version=2, tonemapping='none', highPrecisionRendering=False, background=dict(color=[0.08, 0.08, 0.09]),
                    postEffectSettings=dict(sharpness=dict(enabled=True, amount=0.2), bloom=dict(enabled=False, intensity=0.1, blurLevel=2),
                                            grading=dict(enabled=False, brightness=1, contrast=1, saturation=1, tint=[1, 1, 1]),
                                            vignette=dict(enabled=False, intensity=0.5, inner=0.3, outer=0.75, curvature=1),
                                            fringing=dict(enabled=False, intensity=0.5)),
                    animTracks=[track], cameras=[dict(initial=pose(start))], annotations=ann, startMode='animTrack')
    json.dump(settings, open(f'{tour}/settings.json', 'w'))
    Wp, Hp, px = floorplan(run, tour, M)                                                   # top-down picture for the minimap
    from PIL import Image
    os.makedirs(f'{tour}/thumbs', exist_ok=True)
    try: im0 = Image.open(p.image_paths[0]).convert('RGB'); im0.thumbnail((960, 960)); im0.save(f'{tour}/poster.jpg', quality=72)   # behind the loading spinner
    except Exception as e: print('poster not written:', str(e)[:100], flush=True)
    for n, i in enumerate(spots):
        Image.open(p.image_paths[i]).convert('RGB').resize((240, int(240 * Hd / Wd))).save(f'{tour}/thumbs/spot{n + 1}.jpg', quality=82)
    overlay = dict(floor=dict(x0=float(lo[0]), z0=float(lo[2]), px=px, w=Wp, h=Hp),
                   spots=[dict(title=a_['title'], x=float(cam[i][0]), z=float(cam[i][2]), thumb=f'thumbs/spot{n + 1}.jpg') for n, (i, a_) in enumerate(zip(spots, ann))], objects=oitems)
    json.dump(overlay, open(f'{tour}/overlay.json', 'w'))
    info = dict(metres_per_unit=round(s, 4), frames=len(cam), start_frame=start, fov=round(fov, 1), fov_kind='horizontal', eye_m=1.35, room_box=[lo.round(3).tolist(), hi.round(3).tolist()], walk_seconds=dur, spots=len(spots), objects=len(oitems))
    json.dump(info, open(f'{tour}/tour.json', 'w'), indent=1); print('TOUR PLAN', json.dumps(info), flush=True)
    return info

def objects_layer(run, tour, cam, fov, first):
    """The object layer (objects3d.py: <run>/objects.json + crops/) in the tour: a labelled hotspot on top of each object; clicking
    it, its search hit or the object itself flies to the real filmed frame that showed it best, looking at it (cameras = video order,
    room coordinates; objects3d writes boxes in the same coordinates: level matrix x metres per unit). No objects.json: nothing."""
    for x in ('regions.json', 'regions.f16', 'pois_ai.json'):                                # ai_find.py: the search index for "find anything"
        if os.path.exists(f'{run}/{x}'): shutil.copy(f'{run}/{x}', f'{tour}/{x}')              # in the page, and the places its agent found
    if os.path.isdir(f'{run}/find'): shutil.copytree(f'{run}/find', f'{tour}/find', dirs_exist_ok=True)
    f = f'{run}/objects.json'
    if not os.path.exists(f): return [], []
    from PIL import Image
    os.makedirs(f'{tour}/objects', exist_ok=True); ann, items = [], []
    for o in json.load(open(f))['objects']:
        lo, hi = np.array(o['box_m'][0], float), np.array(o['box_m'][1], float); c = (lo + hi) / 2; sz = hi - lo
        fi = o.get('frame')
        if fi is None or fi >= len(cam):                                                    # no best frame: the nearest one >= 1 m away
            d = np.linalg.norm(cam - c, axis=1); fi = int(np.argmin(np.where(d >= 1.0, d, 1e9)))
        eye = cam[fi]; r = lambda v: [round(float(x), 3) for x in v]
        w, dp = sorted([sz[0], sz[2]], reverse=True)
        size = f'about {w:.1f} x {dp:.1f} m, {sz[1]:.1f} m tall'
        thumb = None
        if o.get('crop') and os.path.exists(f'{run}/{o["crop"]}'):
            t = Image.open(f'{run}/{o["crop"]}').convert('RGB'); t.thumbnail((200, 200)); thumb = f'objects/{o["id"]}.jpg'; t.save(f'{tour}/{thumb}', quality=82)
        label = o.get('label') or f'object {o["id"]}'
        ann.append(dict(position=r([c[0], hi[1] + 0.06, c[2]]), title=label[:1].upper() + label[1:], text=size,
                        camera=dict(initial=dict(position=r(eye), target=r(c), fov=round(fov, 1)))))
        words = ' '.join(x for x in (label, o.get('vlm', ''), o.get('clip_label', '')) if x).lower()
        items.append(dict(i=first + len(ann) - 1, id=o['id'], label=label, size=size, words=words, thumb=thumb, lo=r(lo), hi=r(hi)))
    print('tour objects:', len(items), [x['label'] for x in items], flush=True)
    return ann, items

def collision(run, tour, faces=int(os.environ.get('TOUR_COLLISION_FACES', 80000))):   # 80k since 10 Dec (was 150k: 2.7 MB fetched before the first picture)
    """Walk-mode collision. Since 10 Dec by the rule of collide.py, "seen means solid" (owner: "invisible boundaries when in
    real life there is nothing there to stop me"; measured on the live switch room: the plan's wall boxes stood 12-16 cm in
    front of the real walls, 144 loose specks of mesh hung at body height, and the open sides of a plan were solid too):
      floor slab + a fence at the edge of the room box (never a hole to fall through);
      the room mesh (mesh_tsdf.py), cut to the room box above the floor, simplified to ~150k faces, without the specks
      hanging in the air and without what lies in a body-sized tunnel along the filmed walk;
      the plan's walls only as boxes where that mesh has a hole a body could pass (the mesh itself is the wall elsewhere),
      opened where the filmed walk crosses them; open sides of the plan: nothing.
    TOUR_COLLISION=plan: the old way (a box on every side of the plan, open ones too, the mesh as it comes).
    Run 4's full mesh was 3M faces / 63 MB with holes in walls (59 % of voxels observed): too big to download and leaky alone."""
    import trimesh
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import collide, navgrid as ng
    pl = json.load(open(f'{tour}/plan.json')); s = pl['scale']; lo, hi = np.array(pl['box'][:3]), np.array(pl['box'][3:])
    wj = json.load(open(f'{tour}/walls.json')) if os.path.exists(f'{tour}/walls.json') else None
    old = os.environ.get('TOUR_COLLISION') == 'plan' and not (wj or {}).get('exact')
    mesh_meta = f'{run}/mesh/mesh.json'
    mesh_kind = ''
    if os.path.exists(mesh_meta):
        try: mesh_kind = json.load(open(mesh_meta)).get('kind', '')
        except Exception: pass
    # The browser editor saves full-resolution 2DGS edits separately. Prefer that file
    # for the live collider; keep the source mesh untouched so Restore Original still works.
    edited = f'{run}/mesh/mesh-edited.glb'
    source = edited if os.path.exists(edited) else f'{run}/mesh/mesh.glb'
    use_2dgs = os.path.exists(edited) or mesh_kind != '2dgs'
    m = None
    if os.path.exists(source) and use_2dgs:
        m = trimesh.load(source, force='mesh'); m.apply_scale(s)
        c = m.triangles_center
        keep = np.all((c >= lo + [0, 0.08, 0]) & (c <= hi), 1)            # inside room, above floor slab
        m.update_faces(keep); m.remove_unreferenced_vertices()
        print('2DGS edited collision source:' if os.path.exists(edited) else 'mesh collision source:',
              os.path.basename(source), len(m.faces), 'faces after room crop', flush=True)
        if len(m.faces) > faces:
            try: m = m.simplify_quadric_decimation(face_count=faces)
            except Exception as e: print('mesh simplify failed, keeping', len(m.faces), 'faces:', str(e)[:120], flush=True)
        if not len(m.faces): print('WARNING: 2DGS mesh had no faces inside the room box; room and wall boundaries only', flush=True); m = None
    if (wj or {}).get('exact'): m = None                                                   # measured shapes (v3/exact_shapes.py): nothing of the lumpy mesh
    carved = None
    if os.environ.get('TOUR_COLLISION') == 'carve' and not (wj or {}).get('exact'):                                       # 16 Dec: solid = what a standing person cannot reach
        import carve                                                                      # (final/carve.py: splat-transform's voxel flood fill)
        cm, carved = carve.carve(run, tour, lambda *a: print(*a, flush=True)); print('carve:', json.dumps(carved), flush=True)
        if cm is not None:
            c = cm.triangles_center; cm.update_faces(np.all((c >= lo + [0, 0.08, 0]) & (c <= hi), 1)); cm.remove_unreferenced_vertices()
            carved['faces_in_room'] = int(len(cm.faces))
            if len(cm.faces) > faces:
                try: cm = cm.simplify_quadric_decimation(face_count=faces)
                except Exception as e: print('carve mesh simplify failed, keeping', len(cm.faces), 'faces:', str(e)[:120], flush=True)
            if len(cm.faces): m = cm
            else: carved.update(ok=False, why='no faces inside the room box')
        if not carved.get('ok'): print('WARNING: carve gave no collision mesh (' + str(carved.get('why')) + '): the room mesh is used as before', flush=True)
    if old:                                                                               # every side of the plan is a wall
        if wj and wj.get('outline'): parts = [collide.slab(lo, hi)]
        else: parts = [trimesh.load(f'{tour}/room_collision.glb', force='mesh')] if os.path.exists(f'{tour}/room_collision.glb') else []
        if wj: parts += [collide.wall_box(sg, float(wj.get('height', 2.5))) for sg in wj['walls'] + wj.get('open', []) if np.hypot(sg[2] - sg[0], sg[3] - sg[1]) >= 0.3]
        if m is not None: parts.append(m)
    else:
        say_ = lambda *a: print(*a, flush=True); wk_ = ng.camera_path(tour); hh_ = float((wj or {}).get('height', max(2.5, float(hi[1])))); mir_ = collide.mirrors_of(tour)
        obj_ = (wj or {}).get('objects'); floor_ = None
        if obj_ is not None and os.path.exists(f'{tour}/shapes.json'):                       # with their height in every cell, and the floor of a place not on one level
            try: sh_ = json.load(open(f'{tour}/shapes.json')); obj_ = sh_['objects']; floor_ = None if wj.get('exact') else sh_.get('floor')   # (measured: the floor is in `steps`)
            except Exception: pass
        parts, rep = collide.assemble(lo, hi, wj, m, wk_, hh_, say_, mir_, bound=(wj or {}).get('bound'), objects=obj_, floor=floor_)
        # 16 Dec: the border-and-shapes collision is right for a place on one level (the hall: walk test 0 blocked) and wrong, so far,
        # for one with a stage and stepped seating (the venue preview: 183 blocked). It is never allowed to be worse than what it
        # replaces: when it stops the walker on the filmed walk more than five times, the room-mesh collision is built as well and
        # the one with fewer stops is used.
        if (wj or {}).get('bound') and not wj.get('exact') and os.environ.get('TOUR_COLLISION_FALLBACK', '1') == '1':
            try:
                tris_ = lambda ps: np.asarray(trimesh.util.concatenate(ps).triangles, float)
                t1 = collide.walk_test(tris_(parts), lo, hi, wk_); rep['walk_blocked'] = t1['blocked']
                if t1['blocked'] > 5:
                    parts0, rep0 = collide.assemble(lo, hi, wj, m, wk_, hh_, say_, mir_); t0 = collide.walk_test(tris_(parts0), lo, hi, wk_)
                    print(f"collision: border and shapes stop the walk {t1['blocked']} times, the room mesh {t0['blocked']} times", flush=True)
                    if t0['blocked'] < t1['blocked']:
                        parts, rep = parts0, dict(rep0, walk_blocked=t0['blocked'], fallback=dict(area_blocked=t1['blocked'], reason='the border and shapes stopped the filmed walk more often than the room mesh'))
                        print('collision: FALLBACK to the room mesh for this place', flush=True)
            except Exception as e: print('collision fallback not checked:', type(e).__name__, str(e)[:120], flush=True)
        if carved is not None: rep.update(source='carve' if carved.get('ok') else 'mesh', carve=carved)
        json.dump(rep, open(f'{tour}/collision.json', 'w'), indent=1)
    if parts:
        trimesh.util.concatenate(parts).export(f'{tour}/collision.glb')
        print('collision:', sum(len(x.faces) for x in parts), 'faces,', round(os.path.getsize(f'{tour}/collision.glb') / 1e6, 1), 'MB', flush=True)


def ar_map(run, tour, cap=600000, grid=0.01):
    """The map on-site AR is located against (scripts/ar/serve_ar.py): points on the room mesh, one per 1 cm cell inside the
    room box, at most `cap`, room metres -> <tour>/ar_map.bin (6 floats: min and max corner, then uint16 x y z per point, about
    3.6 MB; scripts/ar/tour_cloud.read_map reads it). Measured on the switch room (ar-check, 17 Nov): with this map DRS-VPT
    places 28 % of pictures within 10 cm, with the public walk-collision mesh 16 %, with splat centres 12-25 %. No mesh: no
    file, and the server falls back to those. Returns the number of points or None."""
    import trimesh
    src = next((f for f in (f'{run}/mesh/mesh-edited.glb', f'{run}/mesh/mesh.glb') if os.path.exists(f)), None)
    if not src: return None
    pl = json.load(open(f'{tour}/plan.json')); lo, hi = np.array(pl['box'][:3]), np.array(pl['box'][3:])
    m = trimesh.load(src, force='mesh'); m.apply_scale(pl['scale'])
    if not len(m.faces): return None
    p = np.asarray(m.sample(2500000), float); p = p[np.all((p >= lo - 0.3) & (p <= hi + 0.3), 1)]
    _, first = np.unique(np.floor(p / grid).astype(np.int64), axis=0, return_index=True); p = p[first]
    if len(p) > cap: p = p[np.random.default_rng(0).choice(len(p), cap, replace=False)]
    if len(p) < 1000: return None
    try:                                                                                    # the same points as the shape-lock map (ar_shape.py)
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import ar_shape
        ar_shape.ShapeMap(p).write(f'{tour}/ar_shape.bin'); print('AR shape map:', round(os.path.getsize(f'{tour}/ar_shape.bin') / 1e3), 'kB', flush=True)
    except Exception as e: print('AR shape map skipped:', type(e).__name__, str(e)[:120], flush=True)
    a, b = p.min(0), p.max(0); q = np.round((p - a) / np.maximum(b - a, 1e-9) * 65535).astype('<u2')
    open(f'{tour}/ar_map.bin', 'wb').write(np.r_[a, b].astype('<f4').tobytes() + q.tobytes())
    print('AR map:', len(p), 'points,', round(os.path.getsize(f'{tour}/ar_map.bin') / 1e6, 1), 'MB', flush=True); return len(p)


def overview(run, tour, faces=int(os.environ.get('TOUR_OVERVIEW_FACES', 160000)), cell=0.04):
    """The clean overview ("dollhouse") as a coloured mesh, the way Matterport's and Nukxon's are (13 Dec, read from Nukxon's
    viewer: a 0.9 MB mesh for the overview, splats only for standing inside). Source: the run's room mesh (mesh_tsdf.py: TSDF
    fusion of rendered depth, each vertex coloured from the real photos), in room metres like collision.glb, cut to the room
    box. Seen from above, splats of a walk capture are a haze of large faint blobs never seen from the filmed path; this mesh
    has none. The floor is where the mesh has most holes (dark mats, shiny floor: no depth), so the floor is laid again as a
    grid of `cell` squares at y = 0 over the room's outline, each coloured from the nearest floor vertices of the mesh.
    Simplified to `faces`, colours taken back from the full mesh by nearest vertex. -> <tour>/overview.glb. None without a mesh."""
    import trimesh
    from scipy.spatial import cKDTree
    src = next((f for f in (f'{run}/mesh/mesh-edited.glb', f'{run}/mesh/mesh.glb') if os.path.exists(f)), None)
    if not src or not os.path.exists(f'{tour}/plan.json'): return None
    pl = json.load(open(f'{tour}/plan.json')); s = pl['scale']; lo, hi = np.array(pl['box'][:3]), np.array(pl['box'][3:])
    m = trimesh.load(src, force='mesh'); m.apply_scale(s)
    if not len(m.faces) or m.visual.kind != 'vertex': return None
    full_v, full_c = np.asarray(m.vertices), np.asarray(m.visual.vertex_colors)[:, :3]
    cut = float(hi[1]) - 0.4                                                               # no ceiling: seen from above, the room opens
    c = m.triangles_center; m.update_faces(np.all((c >= lo - [0.05, 0.02, 0.05]) & (c <= hi + [0.05, 0, 0.05]), 1) & (c[:, 1] > 0.03) & (c[:, 1] < cut))
    m.remove_unreferenced_vertices()
    if len(m.faces) > faces:
        try: m = m.simplify_quadric_decimation(face_count=faces)
        except Exception as e: print('overview simplify failed:', str(e)[:120], flush=True)
    tree = cKDTree(full_v); _, k = tree.query(np.asarray(m.vertices)); col = full_c[k]
    # which side to look from: faces point at the cameras that saw them (mesh_tsdf), so the filmed sides of the walls and
    # furniture face the side the room is best seen from; seen from the other side they are the unfilmed backs
    fn, fa = np.asarray(m.face_normals), np.asarray(m.area_faces); wall = np.abs(fn[:, 1]) < 0.3
    vd = (fn[wall][:, [0, 2]] * fa[wall][:, None]).sum(0); vd = vd / (np.linalg.norm(vd) or 1)
    parts = [trimesh.Trimesh(m.vertices, m.faces, vertex_colors=np.c_[col, np.full(len(col), 255)].astype(np.uint8), process=False)]
    fl = full_v[:, 1] < 0.06; wj = json.load(open(f'{tour}/walls.json')) if os.path.exists(f'{tour}/walls.json') else {}
    if fl.sum() > 100:                                                                     # the floor again, coloured from the mesh's floor
        xs, zs = np.arange(lo[0], hi[0], cell), np.arange(lo[2], hi[2], cell); X, Z = np.meshgrid(xs, zs, indexing='ij')
        ctr = np.c_[X.ravel() + cell / 2, Z.ravel() + cell / 2]; ol = wj.get('outline')
        if ol and len(ol) > 2:
            P = np.asarray(ol, float); x, y = ctr[:, 0][:, None], ctr[:, 1][:, None]        # even-odd rule (no matplotlib on the publish runner)
            x1, y1, x2, y2 = P[:, 0], P[:, 1], np.roll(P[:, 0], -1), np.roll(P[:, 1], -1)
            hit = ((y1 > y) != (y2 > y)) & (x < (x2 - x1) * (y - y1) / np.where(y2 == y1, 1e-12, y2 - y1) + x1)
            ctr = ctr[hit.sum(1) % 2 == 1]
        ft = cKDTree(full_v[fl][:, [0, 2]]); _, kk = ft.query(ctr, k=8); fc = np.median(full_c[fl][kk], 1)
        n = len(ctr); q = np.array([[0, 0], [cell, 0], [cell, cell], [0, cell]]) - cell / 2
        v = (ctr[:, None, :] + q[None]).reshape(-1, 2); v = np.c_[v[:, 0], np.full(len(v), 0.005), v[:, 1]]
        f = (np.arange(n)[:, None] * 4 + np.array([[0, 2, 1], [0, 3, 2]]).reshape(1, 6)).reshape(-1, 3)
        vc = np.repeat(fc, 4, 0); parts.append(trimesh.Trimesh(v, f, vertex_colors=np.c_[vc, np.full(len(vc), 255)].astype(np.uint8), process=False))
    out = trimesh.util.concatenate(parts); out.export(f'{tour}/overview.glb')
    info = dict(faces=int(len(out.faces)), mb=round(os.path.getsize(f'{tour}/overview.glb') / 1e6, 2), floor_cells=int(n) if fl.sum() > 100 else 0,
                view=[round(float(vd[0]), 3), round(float(vd[1]), 3)], cut=round(cut, 2))
    json.dump(info, open(f'{tour}/overview.json', 'w'))
    print('overview:', info, flush=True); return info


def navgrid(tour):
    """Walkable grid for routes to places: <tour>/collision.glb -> <tour>/nav.json (navgrid.py: what blocks a standing person,
    grown by a body radius, only the part joined to the filmed walk). The browser runs A* on it (poi_core.js). collision.glb is
    only read. No collision file, no scipy/trimesh, a broken mesh: no nav.json, the tour has no routes and is otherwise the same."""
    info = None
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import navgrid as ng
        info = ng.write(tour)
    except Exception as e:                                                                  # never fail a tour build for this
        print('nav grid failed:', type(e).__name__, str(e)[:160], flush=True)
        if os.path.exists(f'{tour}/nav.json'): os.remove(f'{tour}/nav.json')
    print('nav grid:', info if info else 'none: no routes in this tour', flush=True)
    try:                                                                                  # a body walked along the filmed path and between
        import collide; collide.check(tour, lambda *a: print(*a, flush=True))             # all places: where it is stopped (collision_check.json)
    except Exception as e: print('walk test not run:', type(e).__name__, str(e)[:160], flush=True)
    return info


def smear_mask(v, box, scale):
    """Spiky streaks: longest axis > 8x the middle one and > 1 % of the room diagonal (box in metres, scale = metres per unit)."""
    sc = np.sort(np.exp(np.stack([v['scale_0'], v['scale_1'], v['scale_2']], 1)), 1)
    room = float(np.linalg.norm(np.array(box[3:]) - np.array(box[:3]))) / scale
    return (sc[:, 2] > 8 * sc[:, 1]) & (sc[:, 2] > 0.01 * room)

def clean(run, tour, out):
    """The model as the tour ships it before conversion (smear filter only), in the model's own coordinates, for measuring."""
    from plyfile import PlyData, PlyElement
    pl = json.load(open(f'{tour}/plan.json')); v = PlyData.read(f'{run}/full/model.ply')['vertex'].data
    bad = smear_mask(v, pl['box'], pl.get('scale', 1.0)); PlyData([PlyElement.describe(v[~bad], 'vertex')]).write(out)
    print(f'smears removed: {bad.sum()} of {len(v)}', flush=True)

def overlay(html):
    """The floor plan / spots / controls overlay (OVERLAY) put in, or swapped for an earlier version (tour_publish.py head)."""
    if 'id="nm-plan"' in html:
        i = html.rfind('<style>', 0, html.index('id="nm-plan"')); j = html.index('</body>', i); html = html[:i] + html[j:]
    return html.replace('</body>', OVERLAY + '\n    </body>', 1)


def patch_js(js):
    """The viewer script, patched: walk mode also in rooms smaller than 5 x 5 m, and its walk controller exposed as
    window.nammaWalk (eye height and the touch jump button of OVERLAY). Idempotent."""
    if 'window.nammaWalk' not in js:
        js, k = re.subn(r'walk\s*:\s*new\s+([\w$]+)\(\)', r'walk: (window.nammaWalk = new \1())', js, count=1)
        if not k: print('patch_js: walk controller not found in this viewer build: eye height stays hidden', flush=True)
    if 'window.nammaFly' not in js:                                   # the drone (fly) camera too: Take me there glides it (30 Nov)
        js, k = re.subn(r'fly\s*:\s*new\s+([\w$]+)\(\)', r'fly: (window.nammaFly = new \1())', js, count=1)
        if not k: print('patch_js: fly controller not found in this viewer build: Take me there walks instead', flush=True)
    if 'window.nammaCF' not in js:                                    # the post-effect frame: cinematic focus switches its depth of field (13 Dec)
        js, k = re.subn(r'([\w$]+)(\.rendering\.renderFormats\s*=)', r'(window.nammaCF = \1)\2', js, count=1)
        if not k: print('patch_js: camera frame not found in this viewer build: cinematic focus stays off', flush=True)
    if 'window.nammaOrbit' not in js:                                 # the orbit camera: the overview places it outside the room (13 Dec)
        js, k = re.subn(r'orbit\s*:\s*new\s+([\w$]+)(?:\(\))?(?=[,}\s])', r'orbit: (window.nammaOrbit = new \1())', js, count=1)   # minified builds: orbit:new Zq,
        if not k: print('patch_js: orbit controller not found in this viewer build: the overview button stays hidden', flush=True)
    return re.sub(r'WALK_MIN_HORIZONTAL_RANGE\s*=\s*5\b', 'WALK_MIN_HORIZONTAL_RANGE = 2', js)


# Which model a device downloads (29 Nov, owner: "run on any type of browser or system spec ... smooth"). A tour can carry a lighter
# copy of its model (scripts/copy_tour.py --lite, bootstrap key "liteUrl"; switch room: 25 % = 317,903 splats, within 31.8-35.0 dB
# of the full model at the same poses). Phones, tablets and devices the page rates "low" get it, unless the visitor picked High;
# ?model=lite|full forces one for the session. The bootstrap JSON is rewritten when the page has been parsed and before the viewer
# (a module script) reads it. No liteUrl: nothing changes. The Auto governor below can still move a slow device to it.
MODEL_PICK = ('var T=q.get("model")||"";try{if(/^(lite|full)$/.test(T))sessionStorage.setItem("nammaModel",T);else T=sessionStorage.getItem("nammaModel")||"";}catch(e){}'
              'if(!/^(lite|full)$/.test(T))T=(P!=="high"&&(M||D==="low"))?"lite":"full";window.nammaModel=T;window.nammaLite=false;q.delete("model");'
              'if(typeof document!=="undefined")document.addEventListener("readystatechange",function(){if(document.readyState!=="interactive")return;'
              'var b=document.getElementById("sse-bootstrap");if(!b)return;try{var j=JSON.parse(b.textContent);'
              'if(!j.liteUrl){window.nammaModel="full";return;}window.nammaLite=true;'
              'if(T==="lite"){j.contentUrl=j.liteUrl;b.textContent=JSON.stringify(j);}}catch(e){}});')


# Viewer 1.42 calls navigator.getGamepads() every frame; a browser without the Gamepad API (Playwright's WebKit build, some
# in-app browsers) threw "navigator.getGamepads is not a function" and the tour never loaded (29 Nov). No gamepads then.
GAMEPAD_SHIM = 'try{if(typeof navigator!=="undefined"&&typeof navigator.getGamepads!=="function")navigator.getGamepads=function(){return[];};}catch(e){}'


def head(html, fmt, bud=4, levels=False, poster=None):
    """The viewer start options, put first in <head>. Also used to update a published tour's page (tour_publish.py head).
    levels: the viewer has quality levels (1.42: localStorage 'quality' = performance / default / high); older ones (1.37-1.41)
    only have 'performanceMode' (half resolution). viewer_levels(index.js) tells which."""
    html = re.sub(r'\n    <script>\(function\(\)\{var q=new URLSearchParams.*?</script>(<style>body:not\(\.namma-ready\).*?</script>)?', '',
                  html, count=1)                                                         # an earlier version
    # streamed LOD: no fixed budget (the viewer sizes it for the device), but 'fullload': the loading screen stays until full
    # detail is in, so nobody sees a blurry room first (owner, 30 Oct: "load full room at once ... else people think it's bad")
    # 10 Dec: a streamed tour now shows its coarse level at once and sharpens as the rest arrives (a phone on 4G waited 25.6 s
    # for the first picture of the live switch room: measured with scripts/site_look/cdp.mjs --mobile --net 4g). The page says
    # "Sharpening" while detail is still coming, so nobody takes the first seconds for the final quality (the worry of 30 Oct,
    # when the whole room was held back until everything was in; ?fullload=1 still does that).
    pre = 'if(q.get("fullload")==="0")q.delete("fullload");' if fmt == 'lod' else 'if(!q.has("budget"))q.set("budget","%d");' % bud
    # Collision geometry overlay is opt-in: leave it off unless a visitor explicitly asks for it.
    # This avoids showing the collision volume on first load across desktop and mobile browsers.
    pre += 'if(!q.has("showcollision"))q.set("showcollision","0");'
    # 12 Dec, tried and dropped: holding the collision mesh until the first picture gained about 0.4 s on throttled 4G (runs vary
    # by a second) but made walk mode wait 7-13 s longer, since the mesh then had the line to itself only afterwards.
    # Picture quality by device (owner, 27 Nov: "small devices cant handle this so for them quality can be reduced by default ...
    # by default it should be balanced for all devices"). Until now EVERY device got the lowest setting (performance mode =
    # half resolution; measured on the live switch-room tour: a 3024x1724 screen drew 1512x862). Three levels:
    #   low       half resolution                          phones with <= 4 GB or <= 4 cores
    #   balanced  full resolution, high precision          other phones and tablets, small laptops
    #   high      the same + the viewer's 'high' level      desktops / laptops with >= 8 cores
    # 'auto' (default) = the device's level, lowered by the page itself if the frame rate stays low (OVERLAY: governor, kept
    # for the browser session). The visitor's own choice (Settings > Picture quality, or ?q=low|balanced|high|auto) is kept
    # in localStorage 'nammaLevel'. Touch devices still get gaming controls; one help card: ours.
    # 15 Dec (owner: "optimised by default ... some grains but high fps we used to have early"): TOUR_START=fast makes Auto start every
    # device on the fast level (half resolution, the default of 17-27 Nov) and stay there; Settings > Picture quality still goes up.
    fast = os.environ.get('TOUR_START') == 'fast'
    pre += ('var L="balanced",P="auto",D="balanced",M=false;try{var ls=localStorage,ua=navigator.userAgent;'
            'M=/Mobi|Android|iPhone|iPad/.test(ua)||(navigator.maxTouchPoints>1&&/Macintosh/.test(ua));'
            'var mem=navigator.deviceMemory||8,co=navigator.hardwareConcurrency||4;'
            'D=M?((mem<=4||co<=4)?"low":"balanced"):((co>=8&&mem>=8)?"high":"balanced");' + ('D="low";' if fast else '') +
            'P=q.get("q")||ls.getItem("nammaLevel")||"auto";if(!/^(auto|low|balanced|high)$/.test(P))P="auto";'
            'if(q.get("q")&&P!==ls.getItem("nammaLevel")){ls.setItem("nammaLevel",P);sessionStorage.removeItem("nammaAuto");}'
            'L=P==="auto"?(sessionStorage.getItem("nammaAuto")||D):P;if(!/^(low|balanced|high)$/.test(L))L=D;'
            'ls.setItem("quality",{low:"performance",balanced:"default",high:"high"}[L]);'
            'ls.setItem("performanceMode",(L==="low"&&!%s)?"true":"false");'
            'if(ls.getItem("nammaQ")!=="5"){if(M)ls.setItem("gamingControls","true");ls.setItem("controlsPanelOpen","false");ls.setItem("nammaQ","5");}'
            '}catch(e){}window.nammaQuality={pick:P,level:L,device:D,mobile:M,levels:%s' + (',fast:true' if fast else '') + '};q.delete("q");'
            'if(!q.has("hpr"))q.set("hpr",L==="low"?"0":"1");') % (('true', 'true') if levels else ('false', 'false'))
    pre += MODEL_PICK + GAMEPAD_SHIM
    # The viewer draws the room while it streams in (pieces popping in behind the loading bar); hide the 3D view until the
    # viewer reports it loaded (all detail in, with fullload), at most 2 min; dark meanwhile. Owner, 31 Oct: a clear loading
    # state in the centre of the screen -> our spinner + the viewer's own percent, until loaded; a hint if it stalls.
    cover = ('<style>body:not(.namma-ready){background:#111}body:not(.namma-show) canvas{visibility:hidden}'
             '#nm-load{position:fixed;inset:0;z-index:25;display:flex;flex-direction:column;align-items:center;justify-content:center;'
             'gap:14px;pointer-events:none;color:#e0dcdd;font:14px Arial,sans-serif;text-align:center;padding:0 24px}'
             'body.namma-ready #nm-load{display:none}body:not(.namma-ready) .sse-loadingWrap{display:none}'
             'body:has(#nm-fp[style*="flex"]) #nm-load,body:has(#nm-help[style*="flex"]) #nm-load{visibility:hidden}'
             # a picture of the room behind the spinner from the first moment (a filmed frame, blurred and dimmed), not a black screen
             '#nm-load .p{position:absolute;inset:-48px;z-index:-1;background:#111 center/cover no-repeat;filter:blur(18px) brightness(.5)}'
             # Owner, 10 Dec: "if the model is not loaded, [the] loading full model indication with % should be at the center".
             # Two phases, one place (the centre), always a number: 1. the cover, "Loading the room NN%", until the first picture;
             # 2. on a streamed tour, a small pill "Loading full detail NN%" over the live scene until every piece is in. The pill
             # takes no taps (the room is already usable) and leaves by itself.
             '#nm-sharp{position:fixed;left:50%;top:50%;transform:translate(-50%,-50%);z-index:24;display:none;'
             'align-items:center;gap:10px;height:44px;padding:0 18px 0 12px;border-radius:22px;background:rgba(17,17,17,.72);color:#f3efef;'
             'font:600 14px Arial,sans-serif;pointer-events:none;backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);'
             'box-shadow:0 4px 18px rgba(0,0,0,.35);white-space:nowrap;transition:opacity .5s}'
             '#nm-sharp.ok{opacity:0}#nm-sharp b{font-variant-numeric:tabular-nums;min-width:38px;text-align:right;color:#f0b77c}'
             '#nm-sharp i,#nm-load .r i{--p:0;border-radius:50%;background:conic-gradient(#e8a96b calc(var(--p)*1%),rgba(255,255,255,.2) 0);'
             '-webkit-mask:radial-gradient(farthest-side,transparent 64%,#000 66%);mask:radial-gradient(farthest-side,transparent 64%,#000 66%)}'
             '#nm-sharp i{width:22px;height:22px}'
             '#nm-load .r{position:relative;width:84px;height:84px}#nm-load .r i{position:absolute;inset:0}'
             '#nm-load .r i.s{background:conic-gradient(#e8a96b 25%,rgba(255,255,255,.14) 0);animation:nmspin .9s linear infinite}'   # no number yet: it spins
             '#nm-load .r em{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font:600 20px Arial,sans-serif;'
             'font-style:normal;font-variant-numeric:tabular-nums;color:#f3efef}#nm-load b{font-size:16px}'
             '#nm-load small{color:#bbb;font-size:13px;max-width:440px;line-height:1.5;min-height:1.5em}'
             'body.namma-fail #nm-load{display:flex}body.namma-fail #nm-load .r{display:none}'
             '@media (prefers-reduced-motion:reduce){#nm-load .r i.s{animation:none}#nm-sharp{transition:none}}'
             '@keyframes nmspin{to{transform:rotate(360deg)}}</style>'
             # 29 Nov, tester: "stuck on Loading the room" in a browser with no 3D graphics (no WebGL, no WebGPU adapter): the viewer
             # throws "Failed to create a graphics device" and stops; the spinner ran for 2 min. Now: say so, at once, and how to fix it.
             '<script>(function(){var POSTER=%POSTER%,t0=Date.now(),L=null,bad=false,k=0,R=/graphics device|webgl|webgpu/i,'
             # streamed tours: "Sharpening" while pieces of the model are still arriving (2.5 s without a new one = done)
             'lodT=0,lodN=0,F0=0,metaU=null;try{new PerformanceObserver(function(l){l.getEntries().forEach(function(e){if(/\\/lod\\//.test(e.name)){lodT=Date.now();lodN++;'
             # how many files the finest level has (the model's own index, already in the browser's cache): the percentage can
             # then move with every file that arrives, not only when a whole piece is switched on
             'if(!metaU&&/lod-meta\\.json/.test(e.name)){metaU=e.name;fetch(metaU).then(function(r){return r.json();}).then(function(m){var S={},w=function(n){'
             'if(n.lods&&n.lods["0"])S[n.lods["0"].file]=1;(n.children||[]).forEach(w);};w(m.tree);F0=8*Object.keys(S).length;}).catch(function(){});}'
             '}});}).observe({type:"resource",buffered:true});}catch(e){}'
             # The viewer (engine 2.23, GSplatAssetLoader) fetches a streamed model two pieces at a time; measured on the switch room
             # (10 Dec, laptop, 8 runs): all detail in after 42-81 s with 2, 15-18 s with 8-12, frame rate unchanged. 8 here, 6 on phones.
             'ld=null,CONC=(navigator.maxTouchPoints>0&&Math.min(screen.width,screen.height)<700)?6:8,'
             'eng=setInterval(function(){try{var A=window.app,g=A&&A.systems&&A.systems.gsplat,l,i,o;if(!g)return;'
             'if(ld===null){ld=-1;g.on("frame:ready",function(c,y,r,n){ld=n;});}'          # pieces asked for and not yet shown
             'l=A.assets.list();for(i=0;i<l.length;i++){o=l[i].resource&&l[i].resource.octree;if(o&&o.assetLoader){o.assetLoader.maxConcurrentLoads=CONC;window.nammaConc=CONC;clearInterval(eng);}}'
             '}catch(e){}},50);setTimeout(function(){clearInterval(eng);},120000);'
             'var sharp=function(d){if(!lodN)return;var s=document.createElement("div"),ts=Date.now(),pk=0,z=0,hi=0,j,n0=lodN;s.id="nm-sharp";s.setAttribute("role","status");'
             's.innerHTML="<i></i><span>Loading full detail</span><b>0%</b>";d.appendChild(s);s.style.display="flex";window.nammaSharp={done:null,pct:0};'
             'var fin=function(){clearInterval(j);s.lastChild.textContent="100%";s.firstChild.style.setProperty("--p",100);window.nammaSharp.pct=100;'
             'window.nammaSharp.done=Date.now()-t0;setTimeout(function(){s.classList.add("ok");},500);setTimeout(function(){s.remove();},1100);};'
             'j=setInterval(function(){if(ld===null||ld<0){if(Date.now()-lodT>2500&&Date.now()-ts>4000)fin();return;}'   # no engine signal: the old rule
             'pk=Math.max(pk,ld);var p=pk?Math.round(100*(1-ld/pk)):0;if(F0)p=Math.max(p,Math.min(96,Math.round(100*(lodN-n0)/F0)));'
             'p=Math.max(window.nammaSharp.pct,Math.min(99,p));window.nammaSharp.pct=p;'
             # 16 Dec: while the visitor moves, the viewer keeps asking for pieces for the new view, so "nothing left to load" never held
             # for a second and the pill stayed in the middle of the screen (hall tour at phone size: 96-97 % from 20 s on, still there
             # after 30 s). It now also leaves when it has stood at 95 % or more for 3 s, and at the latest 40 s after it appeared.
             'if(p>=95&&!hi)hi=Date.now();if((hi&&Date.now()-hi>3000)||Date.now()-ts>40000){fin();return;}'
             's.lastChild.textContent=p+"%";s.firstChild.style.setProperty("--p",p);'
             'if(ld===0&&(pk>0||Date.now()-ts>3000)){if(++z>=4)fin();}else z=0;},250);};var k9=0,'
             'mk=function(d){L=document.createElement("div");L.id="nm-load";L.setAttribute("role","status");d.appendChild(L);'
             'L.innerHTML="<div class=p></div><div class=r><i class=s></i><em></em></div><b>Loading the room</b><small></small>";'
             'if(POSTER)L.firstChild.style.backgroundImage="url("+POSTER+")";},'
             'fail=function(){if(bad)return;bad=true;clearInterval(k);var go=function(){var d=document.body;if(!d)return setTimeout(go,100);if(!L)mk(d);'
             'L.innerHTML="<b>This browser cannot show the 3D room</b><small>3D graphics (WebGL) are switched off or not available here. '
             'Turn on hardware acceleration (Chrome or Edge: Settings, System, Use graphics acceleration), update the browser, '
             'or open this link on another device.</small>";d.classList.add("namma-fail");};go();};'
             'window.nammaNoGfx=function(){return bad;};'
             'addEventListener("error",function(e){if(R.test(String(e&&(e.message||e.error))))fail();});'
             'addEventListener("unhandledrejection",function(e){var r=e&&e.reason;if(R.test(String(r&&(r.message||r))))fail();});'
             'try{var c=document.createElement("canvas");if(!(c.getContext("webgl2")||c.getContext("webgl"))){if(!navigator.gpu)fail();'
             'else navigator.gpu.requestAdapter().then(function(a){if(!a)fail();},fail);}}catch(e){}'
             'k=setInterval(function(){var v=window.viewer,d=document.body,s=(Date.now()-t0)/1000;'
             'if(!d||bad)return;if(!L){mk(d);}'
             'var t=document.querySelector(".sse-loadingText"),p=t&&/(\\d+)\\s*%/.exec(t.textContent||""),m=L.querySelector("small");'
             'var st=v&&v.state,q=new URLSearchParams(location.search);'
             'if(st&&st.hasCollisionOverlay&&q.get("showcollision")!=="0"&&!st.collisionOverlayEnabled)st.collisionOverlayEnabled=true;'
             'var pc=p?+p[1]:(st&&typeof st.progress==="number"?st.progress:null),ri=L.querySelector(".r i"),re=L.querySelector(".r em");'
             'if(pc!==null&&pc>0&&ri){ri.className="";ri.style.setProperty("--p",pc);re.textContent=pc+"%";window.nammaLoadPct=pc;}'
             'if(s>90&&!(st&&st.loaded))m.textContent="Taking longer than usual. Check your connection and reload.";'
             'if((st&&st.loaded)||s>120){d.classList.add("namma-ready","namma-show");clearInterval(k);window.nammaShown=Date.now()-t0;sharp(d);}},200);})();</script>')
    cover = cover.replace('%POSTER%', json.dumps('./' + poster) if poster else 'null')
    # Stable tour URLs can leave old assets in browser cache; version all changed files on each publish.
    cache = os.urandom(6).hex()
    html = re.sub(r'href="\./index\.css(?:\?[^"]*)?"', lambda _: f'href="./index.css?v={cache}"', html, count=1)
    # 12 Dec: the static Space sends files uncompressed, so the 2.35 MB viewer script went over the line as it is (2 s of a
    # phone's 4G before anything starts). The tour now also carries index.js.gzb (gzip, 0.63 MB); the page fetches that, unpacks
    # it with the browser's own DecompressionStream and imports it. Any failure (old browser, file missing) imports index.js.
    loader = JS_LOADER.replace('%V%', cache)
    html = re.sub(r"import \{ createViewer \} from '\./index\.js(?:\?v=[0-9a-f]*)?';", lambda _: loader, html, count=1)
    html = re.sub(r"const \{ createViewer \} = await \(async \(\) => \{ const v = '[0-9a-f]*'.*?return await import\(p\); \} \}\)\(\);",
                  lambda _: loader, html, count=1)                                  # a page built before: the loader renewed
    html = html.replace("from './index.js';", f"from './index.js?v={cache}';", 1)
    html = re.sub(r'("collisionUrl"\s*:\s*")\./collision\.glb(?:\?[^"]*)?(")',
                  lambda m: m.group(1) + f'./collision.glb?v={cache}' + m.group(2), html, count=1)
    if 'name="robots"' not in html:                                                 # 14 Dec owner: no indexing, no AI use (LICENSE)
        html = html.replace('<head>', '<head>\n    <meta name="robots" content="noindex, nofollow, noarchive, noai, noimageai">', 1)
    return html.replace('<head>', '<head>\n    <script>(function(){var q=new URLSearchParams(location.search);' + pre +
                        'history.replaceState(null,"",location.pathname+"?"+q.toString()+location.hash);})();</script>' +
                        cover, 1)


STAGE_WORDS = {'frames': 'Frames picked from the video', 'cameras': 'Camera positions solved', 'dense start': 'Dense starting points',
               'speed checks': 'Speed checks', 'plan': 'Training plan chosen', 'mesh': 'Solid mesh for walking', 'objects': 'Objects and search index'}


FREE_WHERE = 'Free cloud GPUs (Kaggle, 2 x T4), started from GitHub Actions; hosted free on Hugging Face'


def build_facts(info, budget=None, metrics=None, now=None):
    """What the tour says about how it was made (build.json, shown under "This twin" in the page): each stage's minutes from the
    run's budget.json, the size of the place, the quality score, the cost. Only what was measured: a missing source leaves its
    lines out. 10 Dec, Round 3: the judges read turnaround off the tour itself."""
    import datetime
    info, budget, metrics = info or {}, budget or {}, metrics or {}; out = {}
    stages = []
    for s in budget.get('stages') or []:
        if not isinstance(s, dict) or not isinstance(s.get('minutes'), (int, float)): continue
        n = str(s.get('stage', '')); w = STAGE_WORDS.get(n) or ('Training the 3D model' + (f" ({n[6:]})" if n[6:] not in ('', 'full') else '') if n.startswith('train ') else n.capitalize())
        stages.append(dict(name=w, minutes=round(float(s['minutes']), 1)))
    if stages: out['stages'] = stages
    if isinstance(budget.get('minutes'), (int, float)): out['build_minutes'] = int(budget['minutes'])       # the whole Kaggle session
    elif stages: out['build_minutes'] = int(round(sum(s['minutes'] for s in stages)))
    for k_out, k_in, src in (('frames', 'frames', info), ('filmed_seconds', 'walk_seconds', info), ('spots', 'spots', info), ('objects', 'objects', info), ('scene_mb', 'scene_mb', info)):
        if isinstance(src.get(k_in), (int, float)): out[k_out] = src[k_in]
    nav = info.get('nav') if isinstance(info.get('nav'), dict) else {}
    if isinstance(nav.get('walkable_m2'), (int, float)): out['walkable_m2'] = nav['walkable_m2']
    rb = info.get('room_box')
    if rb and len(rb) == 2: out['room_m'] = [round(float(rb[1][i] - rb[0][i]), 1) for i in (0, 2, 1)]            # length, width, height
    p = metrics.get('heldout_psnr_exposure_fair') or metrics.get('heldout_psnr')
    if isinstance(p, (int, float)): out['psnr_db'] = round(float(p), 2)
    if isinstance(metrics.get('heldout_ssim_exposure_fair') or metrics.get('heldout_ssim'), (int, float)): out['ssim'] = round(float(metrics.get('heldout_ssim_exposure_fair') or metrics['heldout_ssim']), 3)
    if isinstance(metrics.get('splats'), (int, float)): out['splats'] = int(metrics['splats'])
    out.update(cost_inr=round(float(os.environ.get('BUILD_COST_INR') or 0)), where=os.environ.get('BUILD_WHERE') or FREE_WHERE,
               published=(now or datetime.datetime.now(datetime.timezone.utc)).strftime('%Y-%m-%dT%H:%M:%SZ'))
    return out


def write_build_log(tour, budget=None, metrics=None):
    """build.json in the tour folder (build_facts). A build.json already there keeps its measured lines when this call has no
    source for them (a page-only update must not wipe the stage minutes)."""
    try: info = json.load(open(f'{tour}/tour.json'))
    except (OSError, ValueError): info = {}
    try: old = json.load(open(f'{tour}/build.json'))
    except (OSError, ValueError): old = {}
    new = build_facts(info, budget, metrics); out = dict({k: v for k, v in old.items() if k not in new}, **new)
    # cost and where it was built are said by the job that built it (BUILD_COST_INR, BUILD_WHERE). A later re-page has neither and
    # must not overwrite them (16 Dec: a copy of the hall rebuild, Rs 133 on a rented GPU, came out as "Rs 0, free Kaggle GPUs").
    if old.get('where') and not (os.environ.get('BUILD_COST_INR') or os.environ.get('BUILD_WHERE')):
        out.update(cost_inr=old.get('cost_inr', 0), where=old['where'])
    json.dump(out, open(f'{tour}/build.json', 'w'), indent=1); return out


JS_LOADER = ("const { createViewer } = await (async () => { const v = '%V%', p = new URL('./index.js?v=' + v, location.href).href;"
             " try { if (typeof DecompressionStream !== 'function') throw 0; const r = await fetch('./index.js.gzb?v=' + v); if (!r.ok) throw 0;"
             " const t = (await new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).text()).replace(/import\\.meta\\.url/g, JSON.stringify(p));"
             " if (t.length < 100000) throw 0; const m = await import(URL.createObjectURL(new Blob([t], { type: 'text/javascript' })));"
             " window.nammaJsGz = 1; return m; } catch (e) { window.nammaJsGz = 0; return await import(p); } })();")


def copy_avatar(tour):
    """avatar.glb (the walking guide's character, scripts/avatar/build_avatar.py) into the tour, if the repo has it."""
    src = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'avatar', 'avatar.glb')
    if os.path.exists(src): shutil.copy(src, os.path.join(tour, 'avatar.glb')); return os.path.getsize(src)
    return None


def gzip_js(tour):
    """index.js.gzb beside index.js: the same script gzipped, for JS_LOADER. Returns its size in bytes, or None."""
    import gzip
    src = os.path.join(tour, 'index.js')
    if not os.path.exists(src): return None
    data = open(src, 'rb').read(); out = os.path.join(tour, 'index.js.gzb')
    with open(out, 'wb') as f: f.write(gzip.compress(data, 9, mtime=0))
    print(f'viewer script packed: {len(data) / 1e6:.2f} MB -> {os.path.getsize(out) / 1e6:.2f} MB', flush=True)
    return os.path.getsize(out)


def minify_js(path):
    """The viewer script made smaller, in place (esbuild, MIT, through npx; names of object fields are kept, so the page's hooks
    into the walk controller still work). 10 Dec: the static Space sends index.js as it is, 3.9 MB with no compression, which
    is 3.5 s of a phone's 4G line before anything can start. Skipped when it is already small, when TOUR_MINIFY=0, or when
    esbuild cannot run (the file is then left as it was). Returns (bytes before, bytes after) or None."""
    if os.environ.get('TOUR_MINIFY') == '0' or not os.path.exists(path): return None
    n0 = os.path.getsize(path); src = open(path, encoding='utf-8').read()
    if src.count('\n') < 500: return None                                                # one long line already
    tmp = path + '.min.js'
    try:
        r = subprocess.run(f'npx --yes esbuild@0.25.0 "{path}" --minify --format=esm --log-level=error --outfile="{tmp}"', shell=True, capture_output=True, text=True, timeout=300)
        out = open(tmp, encoding='utf-8').read() if r.returncode == 0 and os.path.exists(tmp) else ''
        ok = len(out) > 300000 and ('nammaWalk' in out) == ('nammaWalk' in src) and 'createViewer' in out
        if ok: open(path, 'w', encoding='utf-8', newline='').write(out); print(f'viewer script: {n0 / 1e6:.2f} MB -> {len(out.encode()) / 1e6:.2f} MB', flush=True)
        else: print('viewer script not made smaller:', (r.stderr or r.stdout or 'output looks wrong')[-200:], flush=True)
        return (n0, os.path.getsize(path)) if ok else None
    except Exception as e: print('viewer script not made smaller:', type(e).__name__, str(e)[:120], flush=True); return None
    finally:
        if os.path.exists(tmp): os.remove(tmp)


def poster_of(tour):
    """The picture shown blurred behind the loading spinner: poster.jpg (plan() writes it: the first frame of the walk), else the
    first spot's photo, else none."""
    return next((x for x in ('poster.jpg', 'thumbs/spot1.jpg') if os.path.exists(os.path.join(tour, x))), None)


def viewer_levels(js):
    """True if this viewer script (index.js) has quality levels (1.42+), False for the older ones with performance mode only."""
    return bool(re.search(r"""['"]quality['"]""", js)) and 'performance' in js and bool(re.search(r"""['"]high['"]""", js))


def build(run, tour, public, st='npx --no-install splat-transform'):
    """plan.json + settings.json (from plan) + the model -> a static tour folder."""
    pl = json.load(open(f'{tour}/plan.json')); E, t, b, s = pl['rotate'], pl['translate'], pl['box'], pl.get('scale', 1.0)
    # Remove the obsolete walk-path metadata from a tour being rebuilt.
    if os.path.exists(f'{tour}/walkpath.json'): os.remove(f'{tour}/walkpath.json')
    # The tour must show what the trained model.ply shows (owner, 30 Oct: floor, ceiling and wall patches were missing, black
    # patches). Two of our own steps deleted real structure, so both are now off by default:
    #  - the smear filter (big elongated splats are also how plain walls/ceilings are made): TOUR_SMEAR=1 to use it again;
    #  - the room-box crop (-B): the SfM box ended below the ceiling and cut floor/walls, and it also deleted what lies beyond
    #    the walls (a mirror is a second room behind it, a window shows the outside): TOUR_CROP=1 to use it again.
    # Only invalid splats go (-N). TOUR_FLOATERS=1 adds splat-transform's voxel floater filter (-F).
    from plyfile import PlyData, PlyElement
    v = PlyData.read(f"{run}/{os.environ.get('TOUR_MODEL', 'full/model.ply')}")['vertex'].data   # TOUR_MODEL=solid/clean.ply: cleaned
    bad = smear_mask(v, b, s) if os.environ.get('TOUR_SMEAR') == '1' else np.zeros(len(v), bool)
    PlyData([PlyElement.describe(v[~bad], 'vertex')]).write(f'{tour}/clean.ply'); print(f'smears removed: {bad.sum()} of {len(v)}', flush=True)
    # TOUR_FLOATERS=1: splat-transform's voxel floater filter (-F) as its own pass. It voxelises on a graphics device (11 Dec: with
    # `-g cpu` it stops with "filterFloaters requires a createDevice function"), so it is tried with the runner's software Vulkan
    # driver; where no device answers, the tour is built without it and the log says so.
    if os.environ.get('TOUR_FLOATERS') == '1':
        n0, done = int((~bad).sum()), False
        for g in ([os.environ['TOUR_GPU']] if os.environ.get('TOUR_GPU') else ['', '-g 0', '-g 1']):
            r = subprocess.run(f'{st} -w {g} {tour}/clean.ply -F {tour}/clean_f.ply', shell=True, capture_output=True, text=True)
            print(f'floater filter [{g or "default device"}]: exit {r.returncode}\n' + '\n'.join((r.stdout + r.stderr).strip().splitlines()[-12:]), flush=True)
            if r.returncode == 0 and os.path.exists(f'{tour}/clean_f.ply'):
                n1 = len(PlyData.read(f'{tour}/clean_f.ply')['vertex'].data); os.replace(f'{tour}/clean_f.ply', f'{tour}/clean.ply')
                print(f'floater filter: {n0 - n1} of {n0} splats removed ({100 * (n0 - n1) / max(n0, 1):.2f} %)', flush=True); done = True; break
        if not done: print('floater filter: no graphics device here, the tour is built WITHOUT it', flush=True)
    # colour: SOG's spherical-harmonics clustering takes hours on a CPU (150k splats: SH1 208 s, SH3 > 300 s, SH0 2 s), so the
    # tour is PlayCanvas compressed PLY with SH band 1 (view-dependent colour). Measured on run 4's held-out frames
    # (final/tour_fidelity.py, fidelity/20261027-0745) all 3 bands scored 2 dB higher, but the owner rejected that tour
    # (27 Oct rebuild: dark walls and ceiling in the viewer), so SH1 stays the default; TOUR_SH=3 for all bands (91 MB vs 37.5 MB
    # for 1.5M splats). TOUR_FORMAT=sog gives base colour only at ~11 bytes/splat (-2.8 dB).
    fmt = os.environ.get('TOUR_FORMAT', 'cply')
    # 15 Dec: mirrors the admin marked (pois.json `mirrors`, tour metres): the model is moved into tour metres first (the same
    # -r -t -s as below), the fake room behind each mirror is swapped for the real room mirrored (final/mirror.py), and the
    # result is written without moving it again.
    # 16 Dec: the swap is OFF unless TOUR_MIRROR_BAKE=1. Measured on real rooms with mirrors (proof run of 15 Dec, held-out photos):
    # the plain model scores 30.6 dB inside the mirror, the swapped one 15.7 dB, because the reflection shows the sides of things
    # that face the mirror, which the camera only ever saw THROUGH the mirror: that picture lives in the "fake room" and nowhere
    # else. So a marked mirror (or window, or glass wall) now only becomes solid for walking (collide.assemble); its picture stays.
    import collide; mir = collide.mirrors_of(tour)
    if mir and os.environ.get('TOUR_MIRROR_BAKE') != '1':
        print(f'mirrors / glass marked: {len(mir)}: solid in the collision, the picture is left as filmed', flush=True); mir = []
    if mir:
        import mirror
        c = f'{st} -w -g cpu {tour}/clean.ply -r {E[0]:.6f},{E[1]:.6f},{E[2]:.6f} -t {t[0]:.6f},{t[1]:.6f},{t[2]:.6f} -s {s:.6f} -N {tour}/tour_t.ply'
        print(c, flush=True); subprocess.run(c, shell=True, check=True)
        print('mirrors:', json.dumps(mirror.bake_ply(f'{tour}/tour_t.ply', f'{tour}/clean.ply', mir)), flush=True); os.remove(f'{tour}/tour_t.ply')
        json.dump(dict(mirrors=len(mir)), open(f'{tour}/mirrors_baked.json', 'w'))
        E, t, s = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0], 1.0
    # 30 Oct, measured in the real conversion on run 4 and run 6 held-out photos: all 3 bands -0.02 dB vs the trained model, band 1
    # only -2.2 / -2.4 dB. The "dark walls" of 27 Oct came from the room crop and smear filter (both gone), so all bands is the default.
    out, sh = (f'{tour}/scene.compressed.ply', int(os.environ.get('TOUR_SH', 3))) if fmt == 'cply' else (f'{tour}/scene.sog', 0)
    if fmt == 'lod':                     # 30 Oct, whole-house plan: Streamed SOG = the same model at several levels of detail in spatial
        sh = int(os.environ.get('TOUR_SH', 3)); out = f'{tour}/lod/lod-meta.json'   # chunks; the viewer opens on a coarse whole and
        shutil.rmtree(f'{tour}/lod', ignore_errors=True); os.makedirs(f'{tour}/lod')   # streams full detail near the camera
    cmd = (f'{st} -w -g cpu {tour}/clean.ply -H {sh} -r {E[0]:.6f},{E[1]:.6f},{E[2]:.6f} -t {t[0]:.6f},{t[1]:.6f},{t[2]:.6f} -s {s:.6f} '
           + (f'-B {",".join(f"{x:.4f}" for x in b)} ' if os.environ.get('TOUR_CROP') == '1' else '')
           + f'-N {tour}/full_t.ply' if fmt == 'lod' else
           f'{st} -w -g cpu {tour}/clean.ply -H {sh} -r {E[0]:.6f},{E[1]:.6f},{E[2]:.6f} -t {t[0]:.6f},{t[1]:.6f},{t[2]:.6f} -s {s:.6f} '
           + (f'-B {",".join(f"{x:.4f}" for x in b)} ' if os.environ.get('TOUR_CROP') == '1' else '')
           + f'-N {out}')
    print(cmd, flush=True); subprocess.run(cmd, shell=True, check=True); os.remove(f'{tour}/clean.ply')
    if fmt == 'lod':                                                       # levels: 100 % (LOD 0), then decimated copies
        lv = [x for x in os.environ.get('TOUR_LOD_LEVELS', '30,10,3').split(',') if x]; parts = [f'{tour}/full_t.ply -l 0']
        for k, pct in enumerate(lv):
            c = f'{st} -w -g cpu {tour}/full_t.ply -d {pct}% {tour}/lod{k + 1}.ply'; print(c, flush=True); subprocess.run(c, shell=True, check=True)
            parts.append(f'{tour}/lod{k + 1}.ply -l {k + 1}')
        c = f'{st} -w -g cpu ' + ' '.join(parts) + f" -H {sh} -i {os.environ.get('TOUR_SH_ITER', '1')} --lod-chunk-count {os.environ.get('TOUR_LOD_CHUNK_K', '16')} {out}"   # small chunks: SH palette <= chunk size (512K chunks with a 64K palette ran > 1.5 h)
        print(c, flush=True); subprocess.run(c, shell=True, check=True)
        assert os.path.exists(out) and len(os.listdir(os.path.dirname(out))) > 1, 'streamed LOD not written'
        for f in [f'{tour}/full_t.ply'] + [f'{tour}/lod{k + 1}.ply' for k in range(len(lv))]: os.remove(f)
        subprocess.run(f'{st} {out} --info null | head -20', shell=True)
    boot = dict(contentUrl='./' + os.path.relpath(out, tour), settingsUrl='./settings.json')
    # collision for walk mode: the room mesh (mesh_tsdf.py, room coordinates before scaling) if there is one, else the room box
    collision(run, tour)
    try: ar_map(run, tour)                                                                  # never fail a tour build for this
    except Exception as e: print('AR map skipped:', type(e).__name__, str(e)[:120], flush=True)
    if os.path.exists(f'{tour}/collision.glb'): boot['collisionUrl'] = './collision.glb'
    try: overview(run, tour)                                                               # the overview: room as a coloured mesh (13 Dec)
    except Exception as e: print('overview skipped:', type(e).__name__, str(e)[:120], flush=True)
    nav = navgrid(tour)                                                                    # walkable grid for routes to places
    shutil.copy(f'{public}/index.css', tour)
    js = open(f'{public}/index.js').read()
    assert 'WALK_MIN_HORIZONTAL_RANGE = 5' in js; open(f'{tour}/index.js', 'w').write(patch_js(js)); minify_js(f'{tour}/index.js'); gzip_js(tour); copy_avatar(tour)
    html = open(f'{public}/index.html').read(); a = html.index('id="sse-bootstrap">') + len('id="sse-bootstrap">'); c = html.index('</script>', a)
    html = (html[:a] + '\n' + json.dumps(boot) + '\n        ' + html[c:]).replace('<title>SuperSplat Viewer</title>', '<title>NAMMA 3D tour</title>')
    nsp = len(v) - int(bad.sum()); bud = max(4, int(np.ceil(nsp / 1e6)) + 1)                 # the viewer's splat budget, millions
    html = head(html, fmt, bud, viewer_levels(js), poster_of(tour))
    html = html.replace("createViewer({ container: document.body, settings, ...options });",
                        "window.viewer = await createViewer({ container: document.body, settings, ...options });")
    if os.path.exists(f'{tour}/overlay.json'): html = overlay(html)
    open(f'{tour}/index.html', 'w').write(html)
    arp = ar_page()                                                                        # on-site AR for this tour (needs a server: scripts/ar/serve_ar.py)
    if arp: open(f'{tour}/ar.html', 'w').write(arp)
    lc = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'link_check.html')     # 14 Dec: add-a-room filming check (same server)
    if arp and os.path.exists(lc): shutil.copy(lc, f'{tour}/link.html')
    info = json.load(open(f'{tour}/tour.json')); info.update(smears_removed=int(bad.sum()), collision='collisionUrl' in boot, nav=nav, scene_mb=round((sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(os.path.dirname(out)) for f in fs) if fmt == 'lod' else os.path.getsize(out)) / 1e6, 1), format=fmt, sh_bands=sh)
    json.dump(info, open(f'{tour}/tour.json', 'w'), indent=1); print('TOUR', json.dumps(info), flush=True)
    return info

if __name__ == '__main__':
    {'plan': plan, 'build': build, 'floorplan': floorplan, 'collision': collision, 'clean': clean, 'respot': respot, 'navgrid': navgrid}[sys.argv[1]](*sys.argv[2:])
