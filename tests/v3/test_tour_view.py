"""The tour page's view and quality settings (27 Nov): horizontal field of view, spot markers inside the room, the spot
repair on long walks, quality by device instead of the lowest setting for everyone. No GPU, no viewer, no downloads."""
import os, re, subprocess, sys, shutil
import numpy as np
import pytest

FIN = os.path.join(os.path.dirname(__file__), '..', '..', 'colab', 'real_scenes', 'final')
sys.path.insert(0, os.path.abspath(FIN))
import make_tour                                                                          # noqa: E402

HTML = '<html><head><title>SuperSplat Viewer</title></head><body></body></html>'


def test_fov_is_the_horizontal_angle_of_the_frames():
    # the switch room's lens: 1440 x 808 px, f = 1001.9 px -> 71.4 deg across, 43.9 deg up and down (the old, wrong number)
    assert abs(make_tour.lens_fov(1440, 1001.9343) - 71.4) < 0.1
    src = open(os.path.join(FIN, 'make_tour.py')).read()
    assert 'arctan(Hd / 2 / K[1, 1])' not in src and "fov_kind='horizontal'" in src       # plan() and tour.json say which


def test_look_target_stays_inside_the_room():
    lo, hi = np.array([-2.0, 0, -1.5]), np.array([2.0, 2.6, 1.5])
    assert make_tour.look_inside([0, 1.35, 0], [1, 0, 0], lo, hi, 1.25) == 1.25            # room for the whole distance
    assert abs(make_tour.look_inside([1.5, 1.35, 0], [1, 0, 0], lo, hi, 1.25) - 0.6) < 1e-9   # 0.5 m from the wall: the least
    assert abs(make_tour.look_inside([0.9, 1.35, 0], [1, 0, 0], lo, hi, 1.25) - 0.8) < 1e-9   # 0.3 m short of the wall
    d = np.array([0.6, -0.2, 0.77]); d /= np.linalg.norm(d); far = make_tour.look_inside([1.0, 1.35, 1.0], d, lo, hi, 1.25)
    p = np.array([1.0, 1.35, 1.0]) + far * d; assert lo[0] < p[0] < hi[0] and lo[2] < p[2] < hi[2]


def test_respot_accepts_both_smoothings_ever_used():
    src = open(os.path.join(FIN, 'make_tour.py')).read()
    assert "pl['smooth']" in src and 'max(2, min(6, n // 60))' in src and 'smooth=r' in src   # 900 frames: 15 before 1 Nov, 6 since


def head_script(levels):
    h = make_tour.head(HTML, 'cply', 2, levels); m = re.search(r'<script>(\(function\(\)\{var q=new URLSearchParams.*?\}\)\(\);)</script>', h, re.S)
    assert m and h.count('nammaQuality') >= 1 and make_tour.head(h, 'cply', 2, levels).count('var q=new URLSearchParams') == 1   # put in once
    return m.group(1)


RUN = r'''
const [script, ua, mem, cores, stored, query, session] = process.argv.slice(2);
const mk = (o) => ({ _: o, getItem(k) { return k in this._ ? this._[k] : null; }, setItem(k, v) { this._[k] = String(v); }, removeItem(k) { delete this._[k]; } });
globalThis.localStorage = mk(JSON.parse(stored)); globalThis.sessionStorage = mk(JSON.parse(session));
Object.defineProperty(globalThis, 'navigator', { value: { userAgent: ua, deviceMemory: +mem || undefined, hardwareConcurrency: +cores, maxTouchPoints: /Android|iPhone/.test(ua) ? 5 : 0 }, configurable: true });
globalThis.location = { search: query, pathname: '/t/index.html', hash: '' }; globalThis.window = globalThis; let url = '';
globalThis.history = { replaceState(a, b, u) { url = u; } };
(0, eval)(require('fs').readFileSync(script, 'utf8'));
console.log(JSON.stringify({ q: window.nammaQuality, ls: localStorage._, url }));
'''
PHONE = 'Mozilla/5.0 (Linux; Android 14; Pixel 6a) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36'
MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/130 Safari/537.36'


def run_head(tmp_path, levels, ua, mem, cores, stored='{}', query='', session='{}'):
    import json
    js = tmp_path / 'head.js'; js.write_text(head_script(levels)); r = tmp_path / 'run.js'; r.write_text(RUN)
    out = subprocess.run(['node', str(r), str(js), ua, str(mem), str(cores), stored, query, session], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-600:]
    return json.loads(out.stdout)


@pytest.mark.skipif(not shutil.which('node'), reason='node not installed')
def test_quality_follows_the_device(tmp_path):
    a = run_head(tmp_path, False, PHONE, 4, 8)                                             # a 4 GB phone: low = half resolution
    assert a['q']['level'] == 'low' and a['ls']['performanceMode'] == 'true' and 'hpr=0' in a['url'] and a['ls']['gamingControls'] == 'true'
    b = run_head(tmp_path, False, PHONE, 8, 8)                                             # a strong phone: full resolution
    assert b['q']['level'] == 'balanced' and b['ls']['performanceMode'] == 'false' and 'hpr=1' in b['url']
    c = run_head(tmp_path, False, MAC, 8, 10)                                              # a laptop: never the lowest setting again
    assert c['q']['level'] == 'high' and c['ls']['performanceMode'] == 'false' and 'budget=2' in c['url'] and 'showcollision=0' in c['url']
    d = run_head(tmp_path, False, MAC, 0, 4); assert d['q']['level'] == 'balanced'          # small laptop, memory not reported
    # a viewer with quality levels (1.42): the level goes into 'quality'; performance mode (its softer renderer) stays off
    e = run_head(tmp_path, True, PHONE, 4, 4); assert e['ls']['quality'] == 'performance' and e['ls']['performanceMode'] == 'false' and e['q']['levels'] is True
    f = run_head(tmp_path, True, MAC, 8, 10); assert f['ls']['quality'] == 'high'


@pytest.mark.skipif(not shutil.which('node'), reason='node not installed')
def test_the_visitors_choice_wins_and_auto_remembers_a_slow_device(tmp_path):
    a = run_head(tmp_path, False, MAC, 8, 10, stored='{"nammaLevel":"low"}'); assert a['q'] == dict(pick='low', level='low', device='high', mobile=False, levels=False)
    b = run_head(tmp_path, False, PHONE, 4, 4, query='?q=high'); assert b['q']['level'] == 'high' and b['ls']['nammaLevel'] == 'high' and 'q=' not in b['url']
    c = run_head(tmp_path, False, MAC, 8, 10, session='{"nammaAuto":"low"}'); assert c['q']['pick'] == 'auto' and c['q']['level'] == 'low'   # the governor's step down
    d = run_head(tmp_path, False, MAC, 8, 10, stored='{"nammaLevel":"nonsense"}'); assert d['q']['pick'] == 'auto' and d['q']['level'] == 'high'
    e = run_head(tmp_path, False, MAC, 8, 10, stored='{"quality":"performance","performanceMode":"true","nammaQ":"4"}')   # a returning visitor
    assert e['ls']['performanceMode'] == 'false' and e['ls']['quality'] == 'high' and e['ls']['nammaQ'] == '5'


def test_viewer_levels_is_read_from_the_viewer_script():
    assert make_tour.viewer_levels("const k = ['quality', 'performanceMode']; const q = { performance: 1, 'default': 2, 'high': 3 };") is True
    assert make_tour.viewer_levels("state.performanceMode ? 0.5 : 1; // performance") is False


@pytest.mark.skipif(not shutil.which('node'), reason='node not installed')
def test_overlay_script_still_parses(tmp_path):
    h = make_tour.overlay(HTML); m = re.search(r'<script type="module">(.*?)</script>', h, re.S); assert m and 'Picture quality' in m.group(1) and 'nammaEye2' in m.group(1)
    f = tmp_path / 'o.mjs'; f.write_text(m.group(1)); r = subprocess.run(['node', '--check', str(f)], capture_output=True, text=True); assert r.returncode == 0, r.stderr[-800:]


RUN_MODEL = RUN.replace("console.log(JSON.stringify({ q: window.nammaQuality, ls: localStorage._, url }));",
                        "console.log(JSON.stringify({ model: window.nammaModel, session: sessionStorage._, url }));")


def run_model(tmp_path, ua, mem, cores, stored='{}', query='', session='{}'):
    import json
    js = tmp_path / 'head.js'; js.write_text(head_script(True)); r = tmp_path / 'runm.js'; r.write_text(RUN_MODEL)
    out = subprocess.run(['node', str(r), str(js), ua, str(mem), str(cores), stored, query, session], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-600:]
    return json.loads(out.stdout)


def test_phones_and_weak_devices_get_the_lite_model_laptops_the_full_one(tmp_path):
    # 29 Nov: a tour with a lighter copy (bootstrap liteUrl) serves it to phones and weak devices; the page is the same for all
    assert run_model(tmp_path, PHONE, 8, 8)['model'] == 'lite'
    assert run_model(tmp_path, MAC, 16, 12)['model'] == 'full'
    assert run_model(tmp_path, MAC, 4, 4)['model'] == 'full'           # laptops start on full; a slow one is moved by the Auto governor
    assert run_model(tmp_path, PHONE, 8, 8, stored='{"nammaLevel": "high"}')['model'] == 'full'   # the visitor chose High
    r = run_model(tmp_path, MAC, 16, 12, query='?model=lite')
    assert r['model'] == 'lite' and r['session'].get('nammaModel') == 'lite' and 'model=' not in r['url']   # forced, kept, link tidy
    assert run_model(tmp_path, MAC, 16, 12, session='{"nammaModel": "lite"}')['model'] == 'lite'     # the Auto governor's switch
    r = run_model(tmp_path, PHONE, 8, 8, query='?model=bogus'); assert r['model'] == 'lite' and 'nammaModel' not in r['session']


def test_the_lite_switch_is_in_the_auto_governor():
    t = make_tour.OVERLAY
    assert "sessionStorage.setItem('nammaModel', 'lite')" in t and 'window.nammaLite' in t and 'location.reload()' in t


def test_a_browser_without_the_gamepad_api_gets_an_empty_one(tmp_path):
    # 29 Nov: WebKit without navigator.getGamepads stopped viewer 1.42 from loading; the head gives it a stub (and leaves a real one)
    js = tmp_path / 'g.js'; js.write_text(head_script(True))
    run = ("globalThis.URLSearchParams = URLSearchParams; const mk = () => ({ getItem() { return null; }, setItem() {}, removeItem() {} });"
           "globalThis.localStorage = mk(); globalThis.sessionStorage = mk(); globalThis.window = globalThis;"
           "globalThis.location = { search: '', pathname: '/t/', hash: '' }; globalThis.history = { replaceState() {} };"
           "Object.defineProperty(globalThis, 'navigator', { value: { userAgent: 'x', hardwareConcurrency: 8 }, configurable: true });"
           "(0, eval)(require('fs').readFileSync(process.argv[2], 'utf8'));"
           "console.log(JSON.stringify(navigator.getGamepads()));")
    r = tmp_path / 'g_run.js'; r.write_text(run)
    out = subprocess.run(['node', str(r), str(js)], capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout.strip() == '[]', out.stderr[-400:]


def test_build_log_says_only_what_was_measured(tmp_path):
    """build.json ("This twin" in the page): stage minutes from the run's budget, size and score; a page-only update keeps them."""
    import json, make_tour
    info = dict(frames=416, walk_seconds=69.3, spots=6, objects=6, scene_mb=77.9, room_box=[[-3.9, -0.1, -2.6], [3.1, 2.9, 1.3]], nav=dict(walkable_m2=11.8))
    budget = dict(minutes=93, stages=[dict(stage='frames', minutes=2.1), dict(stage='cameras', minutes=21.5), dict(stage='train full', minutes=44.0),
                                      dict(stage='train preview', minutes=6.2), dict(stage='mesh', minutes=12.4), dict(stage='odd', minutes='x'), 'junk'])
    f = make_tour.build_facts(info, budget, dict(heldout_psnr_exposure_fair=30.019, heldout_psnr=29.1, splats=1500000))
    assert f['build_minutes'] == 93 and f['psnr_db'] == 30.02 and f['splats'] == 1500000 and f['cost_inr'] == 0
    assert f['room_m'] == [7.0, 3.9, 3.0] and f['walkable_m2'] == 11.8 and f['frames'] == 416 and f['filmed_seconds'] == 69.3
    assert [s['name'] for s in f['stages']] == ['Frames picked from the video', 'Camera positions solved', 'Training the 3D model', 'Training the 3D model (preview)', 'Solid mesh for walking']
    bare = make_tour.build_facts({}, None, None); assert 'stages' not in bare and 'psnr_db' not in bare and 'build_minutes' not in bare and bare['cost_inr'] == 0
    assert make_tour.build_facts({}, dict(stages=[dict(stage='frames', minutes=2.2), dict(stage='cameras', minutes=3.4)]))['build_minutes'] == 6
    t = tmp_path / 'tour'; t.mkdir(); json.dump(info, open(t / 'tour.json', 'w'))
    make_tour.write_build_log(str(t), budget, dict(heldout_psnr=29.5)); again = make_tour.write_build_log(str(t))        # a page-only update: no sources
    assert again['build_minutes'] == 93 and again['psnr_db'] == 29.5 and len(again['stages']) == 5 and json.load(open(t / 'build.json')) == again


def test_a_scale_kept_in_the_repo_reaches_a_tour_without_one():
    sys.path.insert(0, os.path.abspath(os.path.join(FIN, '..', 'v3')))
    import tour_publish as tp
    live = dict(pois=[dict(id='a')], removed=['x'])
    built = dict(pois=[dict(id='a'), dict(id='b'), dict(id='x')], scale=dict(k=1.1, taped=1.76, raw=1.6), checks=[dict(name='door', taped=0.9, raw=0.82)])
    m = tp.merge_pois(live, built)
    assert [p['id'] for p in m['pois']] == ['a', 'b'] and m['scale']['k'] == 1.1 and m['checks'][0]['name'] == 'door'
    live2 = dict(live, scale=dict(k=1.2, taped=2.0, raw=1.6667))                          # a scale set in the page wins
    assert tp.merge_pois(live2, built)['scale']['k'] == 1.2
    assert tp.merge_pois(None, built)['scale']['k'] == 1.1


def test_a_published_tour_gets_the_assistant_switch(tmp_path):
    """10 Dec: tours from tour_publish had no agent.json, so the assistant and voice were off on every new copy."""
    import json, os, sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'colab', 'real_scenes', 'v3'))
    import tour_publish
    cfg = tmp_path / 'AGENT.json'; cfg.write_text(json.dumps({'url': 'https://relay.example.workers.dev/'}))
    t = tmp_path / 'tour'; t.mkdir()
    assert tour_publish.switch_on(str(t), str(cfg)) == 'on'
    assert json.load(open(t / 'agent.json')) == {'url': 'https://relay.example.workers.dev'}
    assert json.load(open(t / 'pois_ai.json'))['pois'] == []
    (t / 'agent.json').write_text(json.dumps({'url': 'https://own.example'}))
    assert tour_publish.switch_on(str(t), str(cfg)) == 'kept' and json.load(open(t / 'agent.json'))['url'] == 'https://own.example'
    u = tmp_path / 'u'; u.mkdir(); cfg.write_text(json.dumps({'url': 'javascript:alert(1)'}))
    assert tour_publish.switch_on(str(u), str(cfg)) is None and not (u / 'agent.json').exists()
    assert json.load(open(os.path.join(os.path.dirname(tour_publish.__file__), 'AGENT.json')))['url'].startswith('https://')


def test_the_page_has_the_guided_walk_and_the_assistants_tools():
    """11 Dec: the guided walk (guide_overlay.js) is part of every page, before the assistant, and the assistant can walk, turn
    the view, give distances, open the ruler and start the tour."""
    import make_tour
    page = make_tour.OVERLAY
    assert 'window.nammaGuide' in page and 'nm-hgo2' in page
    assert page.index('window.nammaGuide = ') < page.index("const AG = await getJson('./agent.json')")
    for tool in ('go_to_place', 'look_at', 'turn_view', 'distance', 'open_ruler', 'start_tour', 'show_spot', 'open_help', 'mark_point'):
        assert "name: '%s'" % tool in page


def test_a_re_page_keeps_what_the_build_said_it_cost(tmp_path, monkeypatch):
    import json
    monkeypatch.delenv('BUILD_COST_INR', raising=False); monkeypatch.delenv('BUILD_WHERE', raising=False)
    t = str(tmp_path); json.dump(dict(cost_inr=133, where='A rented GPU machine', psnr_db=29.0), open(f'{t}/build.json', 'w'))
    out = make_tour.write_build_log(t)
    assert out['cost_inr'] == 133 and out['where'] == 'A rented GPU machine' and out['psnr_db'] == 29.0
    monkeypatch.setenv('BUILD_COST_INR', '50'); monkeypatch.setenv('BUILD_WHERE', 'Another machine')
    out = make_tour.write_build_log(t)
    assert out['cost_inr'] == 50 and out['where'] == 'Another machine'
