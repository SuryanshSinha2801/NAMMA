"""The rented-card path (v3/modal_app.py, v3/big_gpu.py and gh_run.py with "backend": "modal"), tested without a Modal or
Kaggle account: stand-in `kaggle` and `modal` commands record what they were asked and lay out the files the real ones would.
What this cannot show: that Modal builds the image, gets the card, or that a 4K training fits it. That needs the first real run.
pytest -q --confcutdir=tests/v3 tests/v3/test_big_gpu.py"""
import json, os, stat, subprocess, sys, textwrap
import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
V3 = f'{ROOT}/colab/real_scenes/v3'; sys.path.insert(0, V3)
import big_gpu, modal_app


def test_run_py_still_has_the_line_the_settings_go_after():
    code = open(f'{V3}/run.py').read(); out = modal_app.prelude(code, {'LONG': '2880'})
    assert out.count("os.environ.update({\"LONG\": \"2880\"})") == 1 and out.index('os.environ.update') > out.index(modal_app.FIRST)
    assert "os.environ.get('CUDA_ARCH') or '7.5'" in code and 'TORCH_CUDA_ARCH_LIST=7.5' not in code   # no kernel is pinned to a T4


def test_card_names_map_to_cuda_architectures():
    assert modal_app.arch('A100-80GB') == '8.0' and modal_app.arch('L40S') == '8.9' and modal_app.arch('H100') == '9.0'
    assert modal_app.arch('a100-80gb:2') == '8.0' and modal_app.arch('something new') == ''


def test_box_makes_the_machine_look_like_kaggle(tmp_path):
    vol, kag = tmp_path / 'vol', tmp_path / 'kaggle'
    (vol / 'in' / 'r1' / 'namma-in-x').mkdir(parents=True); (vol / 'in' / 'r1' / 'namma-in-x' / 'video.mp4').write_text('v')
    (kag / 'input').mkdir(parents=True); (kag / 'working' / 'old').mkdir(parents=True)      # what Kaggle's image ships, not empty
    code = modal_app.FIRST + textwrap.dedent(f'''
        K = {str(kag)!r}
        assert os.path.exists(K + '/input/namma-in-x/video.mp4') and os.getcwd() == os.path.realpath(K + '/temp'), os.getcwd()
        json.dump(dict(arch=os.environ['CUDA_ARCH'], long=os.environ['LONG'], dl=os.environ.get('DEADLINE_H')), open(K + '/working/seen.json', 'w'))
        sys.exit(int(os.environ.get('RC', 0)))
    ''')
    rc = modal_app.box('r1', {'LONG': '2880'}, code, gpu='A100-80GB', root=str(vol), kaggle=str(kag), hours=4)
    out = vol / 'out' / 'r1'
    assert rc == 0 and json.load(open(out / 'seen.json')) == dict(arch='8.0', long='2880', dl='3.7')   # run.py's deadline inside Modal's
    d = json.load(open(out / 'done.json')); assert d['rc'] == 0 and d['cuda_arch'] == '8.0' and d['gpu'] == 'A100-80GB'
    assert os.path.islink(kag / 'working') and not (out / 'old').exists()
    rc = modal_app.box('r1', {'LONG': '2880', 'RC': '3', 'CUDA_ARCH': '9.0'}, code, gpu='A100-80GB', root=str(vol), kaggle=str(kag))
    assert rc == 3 and json.load(open(out / 'done.json'))['rc'] == 3 and json.load(open(out / 'seen.json'))['arch'] == '9.0'
    assert json.load(open(out / 'seen.json'))['dl'] is None                                    # no limit given: run.py keeps its own   # a failed job still reports


def fake_kg(log, sparse=True):
    def kg(*a, check=True):
        log.append(a); dst = a[a.index('-p') + 1]
        if a[:2] == ('datasets', 'download'):
            open(f'{dst}/video.mp4', 'w').write('v'); open(f'{dst}/{a[2].split("/")[-1]}.zip', 'w').write('z')
        if a[:2] == ('kernels', 'output') and sparse:
            os.makedirs(f'{dst}/sparse/0'); open(f'{dst}/sparse/0/images.bin', 'w').write('b'); os.makedirs(f'{dst}/images'); open(f'{dst}/images/0000.jpg', 'w').write('j')
        return 0, ''
    return kg


def test_stage_lays_inputs_out_like_kaggle_input(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path); log = []
    root = big_gpu.stage(['me/namma-in-x', 'me/namma-weights'], 'me/namma-speed', fake_kg(log), root='stage')
    assert sorted(os.listdir(root)) == ['namma-in-x', 'namma-speed', 'namma-weights']
    assert os.listdir('stage/namma-in-x') == ['video.mp4']                                   # the archive is gone once unpacked
    assert os.path.exists('stage/namma-speed/sparse/0/images.bin') and '--unzip' in log[0]
    with pytest.raises(SystemExit, match='no frames \\+ cameras'): big_gpu.stage([], 'me/namma-speed', fake_kg([], sparse=False), root='stage2')


def test_run_needs_the_modal_secrets(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path); monkeypatch.delenv('MODAL_TOKEN_ID', raising=False); monkeypatch.delenv('MODAL_TOKEN_SECRET', raising=False)
    with pytest.raises(SystemExit, match='MODAL_TOKEN_ID'): big_gpu.run({}, {}, [], '', 'r', fake_kg([]))


def test_run_and_fetch_call_modal_in_order(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path); monkeypatch.setenv('MODAL_TOKEN_ID', 'x'); monkeypatch.setenv('MODAL_TOKEN_SECRET', 'y'); calls = []
    def modal(*a, env=None, check=True, say=print):
        calls.append((a, env))
        if a[:2] == ('volume', 'put'): assert os.path.exists(f'{a[3]}/namma-in-x/video.mp4') and a[4] == '/in/r7'
        if a[:2] == ('volume', 'get'): os.makedirs(f'{a[4]}/r7/full'); json.dump(dict(rc=0), open(f'{a[4]}/r7/done.json', 'w')); open(f'{a[4]}/r7/full/metrics.json', 'w').write('{}')
        return 0
    monkeypatch.setattr(big_gpu, 'modal', modal)
    s = big_gpu.run(dict(gpu='L40S', hours=3), {'LONG': '2880'}, ['me/namma-in-x'], '', 'r7', fake_kg([]))
    assert s == 'complete' and [c[0][:2] for c in calls] == [('volume', 'create'), ('volume', 'put'), ('run', '--detach')]
    a, env = calls[2]; assert env['NAMMA_GPU'] == 'L40S' and env['NAMMA_HOURS'] == '3' and 'NAMMA_IMAGE' not in env
    assert a[a.index('--run') + 1] == 'r7' and json.loads(a[a.index('--env-json') + 1]) == {'LONG': '2880'} and a[a.index('--run-py') + 1].endswith('v3/run.py')
    assert not os.path.exists('stage')                                                         # the runner's copy of the video is removed
    assert big_gpu.fetch('r7', 'out') and os.path.exists('out/full/metrics.json') and calls[-1][0][:3] == ('volume', 'rm', '-r')
    assert calls[-1][0][-1] == '/in/r7'                                                        # the staged video is removed from Modal


def _tool(path, body):
    path.write_text('#!' + sys.executable + '\n' + textwrap.dedent(body)); path.chmod(path.stat().st_mode | stat.S_IEXEC)


def test_gh_run_end_to_end_on_the_modal_backend(tmp_path):
    """gh_run.py itself, as the workflow starts it: Kaggle source -> staged -> Modal -> outputs fetched -> exit 0."""
    b = tmp_path / 'bin'; b.mkdir(); log = tmp_path / 'calls.jsonl'
    _tool(b / 'kaggle', f'''
        import json, os, sys
        a = sys.argv[1:]; open({str(log)!r}, 'a').write(json.dumps(['kaggle'] + a) + chr(10))
        if a[:2] == ['datasets', 'status']: print('ready')
        if a[:2] == ['datasets', 'download']: open(a[a.index('-p') + 1] + '/video.mp4', 'w').write('v')
    ''')
    _tool(b / 'modal', f'''
        import json, os, sys
        a = sys.argv[1:]; open({str(log)!r}, 'a').write(json.dumps(['modal'] + a + [os.environ.get('NAMMA_GPU', '')]) + chr(10))
        if a[:2] == ['volume', 'get']:
            d = a[4] + '/' + a[3].split('/')[-1]; os.makedirs(d + '/full'); json.dump(dict(rc=0), open(d + '/done.json', 'w'))
            json.dump(dict(psnr=31.0), open(d + '/full/metrics.json', 'w'))
    ''')
    pk = tmp_path / 'py' / 'kaggle' / 'api'; pk.mkdir(parents=True); (pk.parent / '__init__.py').write_text(''); (pk / '__init__.py').write_text('')
    (pk / 'kaggle_api_extended.py').write_text("class KaggleApi:\n    config_values = {'username': 'me'}\n    def authenticate(self): pass\n")
    cfg = tmp_path / 'BIG.json'; cfg.write_text(json.dumps(dict(n=1, backend='modal', gpu='A100-80GB', hours=6, source='kaggle:namma-in-x',
                                                               env={'LONG': '2880'}, runner_env={'TOUR_FORMAT': 'lod'})))
    env = {k: v for k, v in os.environ.items() if k not in ('HF_TOKEN', 'COLLECT', 'GITHUB_OUTPUT', 'INBOX_JOB', 'GITHUB_STEP_SUMMARY')}
    env.update(PATH=f'{b}:{env["PATH"]}', PYTHONPATH=str(tmp_path / 'py'), RUN_JSON=str(cfg), KAGGLE_API_TOKEN='t', MODAL_TOKEN_ID='i', MODAL_TOKEN_SECRET='s')
    r = subprocess.run([sys.executable, f'{V3}/gh_run.py'], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:]
    calls = [json.loads(x) for x in open(log)]; kinds = [c[:3] for c in calls]
    assert ['kaggle', 'kernels', 'push'] not in kinds and ['kaggle', 'kernels', 'status'] not in kinds     # nothing is started on Kaggle
    m = [c for c in calls if c[0] == 'modal']; assert [c[1:3] for c in m] == [['volume', 'create'], ['volume', 'put'], ['run', '--detach'], ['volume', 'get'], ['volume', 'rm']]
    run = m[2]; sent = json.loads(run[run.index('--env-json') + 1]); assert sent == {'LONG': '2880', 'SOURCE': 'kaggle:namma-in-x'} and run[-1] == 'A100-80GB'
    name = run[run.index('--run') + 1]; assert m[1][-2] == f'/in/{name}' and m[3][4] == f'/out/{name}'
    assert json.load(open(tmp_path / 'out' / 'full' / 'metrics.json'))['psnr'] == 31.0 and 'tour: no model or cameras' in r.stdout
