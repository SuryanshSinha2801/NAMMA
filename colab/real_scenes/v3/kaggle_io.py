"""Small Kaggle helpers for the GitHub-side runners (the same steps world_gh.py does inline): the token's own account, a flat input
dataset (create or new version, wait until ready), push a script kernel with its settings prepended, wait for it, collect."""
import json, os, subprocess, sys, time


def kg(*args, check=True):
    r = subprocess.run(['kaggle', *args], capture_output=True, text=True); out = (r.stdout + r.stderr).strip()
    if check and r.returncode: sys.exit(f'kaggle {" ".join(args[:2])} failed: {out[-800:]}')
    return r.returncode, out


def account(cfg):
    """The account the KAGGLE_API_TOKEN belongs to (a new token can be a new account), unless the settings name one."""
    from kaggle.api.kaggle_api_extended import KaggleApi
    a = KaggleApi(); a.authenticate(); return cfg.get('kaggle_user') or a.config_values['username']


def push_dataset(folder, ds, title, msg, say=print):
    """Flat folder -> private Kaggle dataset ds (owner/slug); returns when Kaggle says ready (+1 min to attach)."""
    json.dump(dict(title=title, id=ds, licenses=[dict(name='other')]), open(f'{folder}/dataset-metadata.json', 'w'))
    rc, st = kg('datasets', 'status', ds, check=False)
    say(kg('datasets', 'version', '-p', folder, '-m', msg, '-q')[1][-300:] if rc == 0 and 'ready' in st.lower() else kg('datasets', 'create', '-p', folder, '-q')[1][-300:])
    wait_ready(ds, say)


def wait_ready(ds, say=print, minutes=60):
    """Wait until Kaggle has processed dataset ds. Only the plain word 'ready' counts: right after create, status calls can
    answer with an error text (not found yet) - run 6's first try pushed the job then and failed ("not valid dataset sources")."""
    t0, st = time.time(), ''
    while time.time() - t0 < minutes * 60:
        time.sleep(20); rc, st = kg('datasets', 'status', ds, check=False); w = st.strip().lower().split()[-1:] or ['']
        if rc == 0 and w[0] == 'ready': break
        if rc == 0 and w[0] in ('error', 'failed') and time.time() - t0 > 300: break
    say('dataset', ds, st[-120:]); assert st.strip().lower().endswith('ready'), f'{ds} not ready: {st[-200:]}'
    time.sleep(60)                                                                            # a fresh version can need a minute more to attach


def push_kernel(kid, title, script, cfg, datasets, say=print, first='import base64, gc, glob, io, json, os, shutil, subprocess, sys, time\n'):
    """script (path) -> Kaggle script kernel kid on 2x T4 with internet; cfg goes in as the JOB_CFG environment variable."""
    os.makedirs('kern', exist_ok=True); name = os.path.basename(script)
    json.dump(dict(id=kid, title=title, code_file=name, language='python', kernel_type='script', is_private=True, enable_gpu=True,
                   enable_internet=True, machine_shape='NvidiaTeslaT4', dataset_sources=datasets), open('kern/kernel-metadata.json', 'w'))
    code = open(script).read(); assert code.startswith(first), f'{name} must start with: {first!r}'
    open(f'kern/{name}', 'w').write(code.replace(first, first + f'os.environ["JOB_CFG"] = {json.dumps(json.dumps(cfg))}  # set by the runner\n', 1))
    say(kg('kernels', 'push', '-p', 'kern')[1][-400:])


class as_user:
    """Run Kaggle calls with another account's token while inside (KAGGLE_FROM_TOKEN): a job on one account can then fetch
    a run and a clip that live on the other (13 Dec: run 11 sat queued on the first account while the second was idle)."""
    def __init__(self, tok): self.tok = tok
    def __enter__(self):
        self.old = os.environ.get('KAGGLE_API_TOKEN')
        if self.tok: os.environ['KAGGLE_API_TOKEN'] = self.tok
    def __exit__(self, *a):
        if self.old is not None: os.environ['KAGGLE_API_TOKEN'] = self.old


def links(datasets, kernels, say=print, tokens=None):
    """Short-lived download links for a job's inputs, so the job can fetch them itself instead of having them attached.
    Why (12 Dec): on both accounts GPU jobs with attached datasets mostly sat 'queued' for hours (3 of 8 started within
    4 min), while every job with nothing attached started in under 20 s (7 of 7). Links are never printed: the log is
    public. Dataset links last 3 days (signed storage URLs); an earlier job's output files are listed one by one."""
    from kaggle.api.kaggle_api_extended import KaggleApi
    from kagglesdk.datasets.types.dataset_api_service import ApiDownloadDatasetRequest
    from kagglesdk.kernels.types.kernels_api_service import ApiListKernelSessionOutputRequest
    out, tokens = [], tokens or {}
    for owner in sorted({x.split('/')[0] for x in list(datasets) + list(kernels)}):   # each source with its owner's token
      with as_user(tokens.get(owner)):
        a = KaggleApi(); a.authenticate()
        with a.build_kaggle_client() as k:
          for ds in [d for d in datasets if d.startswith(owner + '/')]:
            o, s = ds.split('/'); r = ApiDownloadDatasetRequest(); r.owner_slug, r.dataset_slug = o, s
            try:
                resp = k.datasets.dataset_api_client.download_dataset(r); url = resp.request.url; resp.close()
                out.append(dict(dir=s, zip=url)); continue
            except Exception as e:                                                        # 13 Dec: the 8 GB house video has no
                say(f'{s}: no whole-dataset link ({type(e).__name__}); fetching its files one by one')   # whole-dataset zip (404)
            from kagglesdk.datasets.types.dataset_api_service import ApiListDatasetFilesRequest
            files, tok = [], None
            while True:
                lr = ApiListDatasetFilesRequest(); lr.owner_slug, lr.dataset_slug, lr.page_size = o, s, 200
                if tok: lr.page_token = tok
                lresp = k.datasets.dataset_api_client.list_dataset_files(lr)
                for f in (lresp.dataset_files or []):
                    fr = ApiDownloadDatasetRequest(); fr.owner_slug, fr.dataset_slug, fr.file_name = o, s, f.name
                    resp = k.datasets.dataset_api_client.download_dataset(fr); files.append([f.name, resp.request.url]); resp.close()
                tok = lresp.next_page_token
                if not tok: break
            assert files, f'{ds} has no files to fetch'
            out.append(dict(dir=s, files=files))
          for ks in [x for x in kernels if x.startswith(owner + '/')]:
            o, s = ks.split('/'); files, tok = [], None
            while True:
                r = ApiListKernelSessionOutputRequest(); r.user_name, r.kernel_slug, r.page_size = o, s, 200
                if tok: r.page_token = tok
                resp = k.kernels.kernels_api_client.list_kernel_session_output(r)
                files += [[f.file_name, f.url] for f in (resp.files or [])]; tok = resp.next_page_token
                if not tok: break
            assert files, f'{ks} has no output files to fetch'
            out.append(dict(dir=s, files=files))
    say('inputs fetched by the job itself (nothing attached):', [f"{x['dir']} ({len(x['files'])} files)" if 'files' in x else x['dir'] for x in out])
    return out

def wait_kernel(kid, out, say=print, minutes=240, already_running=False):
    """Poll until the kernel ends (a status can still show the previous version's 'complete' just after a push), then download
    its outputs into out. Returns the last status text."""
    t0 = time.time(); seen, last, s = already_running, '', ''
    while time.time() - t0 < minutes * 60:
        time.sleep(60); rc, s = kg('kernels', 'status', kid, check=False); s = s.lower()
        if rc: say('status check failed:', s[-150:]); continue
        if s != last: say('status:', s[-100:]); last = s
        if 'running' in s or 'queued' in s: seen = True
        if 'error' in s or 'cancel' in s: break
        if 'complete' in s and (seen or time.time() - t0 > 900): break
    os.makedirs(out, exist_ok=True); kg('kernels', 'output', kid, '-p', out, '-o', check=False); return s


def busy(ku, say=print, most=40):
    """The first of the account's own kernels that is running or queued right now (owner/slug), else None. Kernels whose
    status cannot be read are skipped."""
    rc, out = kg('kernels', 'list', '--mine', '--page-size', str(most), '--csv', check=False)
    if rc: say('could not list kernels:', out[-150:]); return None
    refs = [ln.split(',')[0].strip() for ln in out.splitlines()[1:] if ln.strip().startswith(ku + '/')]
    for r in refs:
        rc, st = kg('kernels', 'status', r, check=False); st = st.lower()
        if rc == 0 and ('running' in st or 'queued' in st): return r
    say('no Kaggle job of', ku, 'is running:', len(refs), 'kernels checked'); return None
