"""Publish a built tour folder (make_tour.py build) to the public static Hugging Face Space <user>/namma-tour, like splattour's
share links: each tour in a folder with a random name (only people with the link find it), no listing page. A private static
Space cannot serve its files to a browser (the page loads, its scene/scripts do not), so the owner chose public. The link is
NOT printed (GitHub logs of this repo are public): it goes to <run>/tour_url.txt in the private results dataset.
Used by gh_run.py after a run, and on its own (.github/workflows/tour-publish.yml, v3/PUBLISH.json) to republish a run's tour:
  python tour_publish.py <run, e.g. 20261026-0309 | world/<time> | flashworld/<time>> [floorplan] [collision]   (HF_TOKEN in the environment; tour taken from the results
  dataset; 'floorplan': redraw floorplan.png from the run's model first (final/make_tour.py floorplan) and save it back there;
  'collision': rebuild collision.glb = room box + simplified mesh furniture; 'rebuild': convert the run's model.ply into the tour's
  scene file again with the current make_tour.build settings, e.g. all SH bands; 'head': only rewrite the stored tour's page
  (<run>/TOUR_DST) with the current viewer start options, make_tour.head)"""
import json, os, re, secrets, shutil, sys


def restore_js(api, repo, path, dst):
    """The newest version of `path` in the results dataset's history that is not empty, copied to dst."""
    from huggingface_hub import hf_hub_download
    for c in api.list_repo_commits(repo, repo_type='dataset'):
        info = api.get_paths_info(repo, [path], repo_type='dataset', revision=c.commit_id)
        if info and getattr(info[0], 'size', 0) > 100000:
            f = hf_hub_download(repo, path, repo_type='dataset', revision=c.commit_id, local_dir='restore_js')
            print('index.js restored from commit', c.commit_id[:8], os.path.getsize(f), 'bytes', flush=True)
            shutil.copy(f, dst); return dst
    raise SystemExit(f'no non-empty {path} in the history of {repo}')


_SECOND = {}


def second(api):
    """(api, user) of the second Hugging Face account (env HF_SPACE_TOKEN, 10 Dec: the first account's Spaces are nearly full), or
    (None, None). It holds only tour Spaces; the results dataset and the link files stay with the first account."""
    tok = os.environ.get('HF_SPACE_TOKEN')
    if not tok: return None, None
    if 'api' not in _SECOND:
        from huggingface_hub import HfApi
        a = HfApi(token=tok); _SECOND.update(api=a, user=a.whoami()['name'])
    return _SECOND['api'], _SECOND['user']


def api_for(api, sp):
    """The API that may write the Space `sp`: the second account's for its own Spaces, else the first."""
    a2, u2 = second(api)
    return a2 if a2 and sp.split('/')[0].lower() == u2.lower() else api


def root_files(api, sp, say=print):
    """18 Dec owner: the project is open source (MIT); crawlers and AI use are allowed. robots.txt and ai.txt (Allow /),
    /.well-known/tdmrep.json (no TDM reservation) and LICENSE.txt (MIT) at the Space's root, where crawlers look; the tour
    folders themselves are not touched. Files: v3/space_root. (14 Dec to 17 Dec these files blocked every crawler.)"""
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'space_root')
    for f in ('robots.txt', 'ai.txt', 'LICENSE.txt', '.well-known/tdmrep.json'):
        if os.path.isfile(os.path.join(d, f)):
            try: api.upload_file(path_or_fileobj=os.path.join(d, f), path_in_repo=f, repo_id=sp, repo_type='space', commit_message='Open source (MIT): crawling and AI use allowed')
            except Exception as e: say('root file', f, 'not uploaded:', type(e).__name__, str(e)[:100])


def prune(api, sp, results_repo, url_path, say=print):
    """The free Space holds 1 GB (30 Oct: full, publish refused). Keep only the folders some tour*_url.txt in the results dataset
    still points to (the links handed out), except the one about to be replaced, then squash the history so the space is freed."""
    from huggingface_hub import CommitOperationDelete, hf_hub_download
    keep = set(x for x in os.environ.get('TOUR_KEEP', '').split(',') if x)               # explicit list (PUBLISH.json "keep")
    for f in ([] if keep else api.list_repo_files(results_repo, repo_type='dataset')):       # else: the main runs' and worlds' links
        if re.fullmatch(r'(\d{8}-\d{4}|world/\d{8}-\d{4})/tour\d*_url\.txt', f) and f != url_path:
            try: keep.add(open(hf_hub_download(results_repo, f, repo_type='dataset', token=api.token, local_dir='urls')).read().strip().split('/')[-2])
            except Exception: pass
    rapi, api = api, api_for(api, sp)                                                     # from here on: the Space's own account
    folders = {x.split('/')[0] for x in api.list_repo_files(sp, repo_type='space') if '/' in x}
    drop = sorted(folders - keep)
    if drop:
        api.create_commit(sp, repo_type='space', operations=[CommitOperationDelete(path_in_repo=f + '/', is_folder=True) for f in drop],
                          commit_message=f'remove {len(drop)} tour folders no link points to')
        try: api.super_squash_history(repo_id=sp, repo_type='space')
        except Exception as e: say('history squash failed:', str(e)[:150])
    say('space: kept', len(folders & keep), 'linked tour folders, removed', len(drop))


def lfs_rules(api, sp, kinds=('ply', 'sog', 'spz', 'splat', 'glb', 'bin', 'png', 'jpg', 'webp', 'mp4', 'wasm')):
    """A new Space has no large-file rule for .ply etc. and the Hub rejects binary files sent as plain git blobs (30 Oct, namma-tour-2)."""
    from huggingface_hub import hf_hub_download
    try: ga = open(hf_hub_download(sp, '.gitattributes', repo_type='space', token=api.token, force_download=True, local_dir='ga_space')).read()
    except Exception: ga = ''
    add = [f'*.{k} filter=lfs diff=lfs merge=lfs -text' for k in kinds if f'*.{k} filter=lfs' not in ga]
    if add: api.upload_file(path_or_fileobj=(ga.rstrip('\n') + '\n' + '\n'.join(add) + '\n').encode(), path_in_repo='.gitattributes',
                            repo_id=sp, repo_type='space', commit_message='large-file storage for tour files')


def remember(api, sp, folder, results_repo, url_path):
    """What is live before this publish (Space commit, whether the folder and the link file existed): --verify can put it back."""
    sa = api_for(api, sp)
    try: prev = sa.list_repo_commits(sp, repo_type='space')[0].commit_id
    except Exception: prev = None
    had = bool(prev) and any(f.startswith(folder + '/') for f in sa.list_repo_files(sp, repo_type='space'))
    url_had = api.file_exists(results_repo, url_path, repo_type='dataset')
    json.dump(dict(space=sp, folder=folder, prev=prev, had_folder=had, results=results_repo, url_path=url_path, url_had=url_had),
              open('publish_state.json', 'w'), indent=1)


def verify(api, say=print, state='publish_state.json', check='out/assert.json'):
    """After the live check (scripts/site_look/look.py with ASSERT=1 -> out/assert.json): keep the publish, or put the previous
    version back (same folder as it was, or remove a new folder and its link) and fail. 31 Oct: a broken publish stayed live for
    40 min until the owner saw a white screen; this makes that impossible."""
    st = json.load(open(state)); a = json.load(open(check)) if os.path.exists(check) else dict(ok=False, fails=['the live check did not run'])
    if a.get('ok'):
        say('LIVE CHECK PASSED:', json.dumps(a.get('spots', [])))
        for w in a.get('warnings', []): say('WARNING (not rolled back):', w)
        if a.get('warnings') and os.environ.get('GITHUB_STEP_SUMMARY'):
            open(os.environ['GITHUB_STEP_SUMMARY'], 'a').write('Live check warnings:\n' + '\n'.join(f'- {w}' for w in a['warnings']) + '\n')
        return True
    say('LIVE CHECK FAILED:', a.get('fails')); sp, folder = st['space'], st['folder']; sa = api_for(api, sp)
    from huggingface_hub import snapshot_download
    if st.get('had_folder') and st.get('prev'):                                            # the previous version of this link, exactly
        d = snapshot_download(sp, repo_type='space', revision=st['prev'], allow_patterns=[f'{folder}/*', f'{folder}/**'], local_dir='rollback', token=sa.token)
        sa.upload_folder(folder_path=os.path.join(d, folder), path_in_repo=folder, repo_id=sp, repo_type='space', delete_patterns='*',
                          commit_message='roll back: the live check failed')
        say('ROLLED BACK', folder, 'to', st['prev'][:8])
    else:                                                                                  # a new link: take it down again
        sa.delete_folder(folder, repo_id=sp, repo_type='space', commit_message='remove: the live check failed')
        if not st.get('url_had'):
            try: api.delete_file(st['url_path'], repo_id=st['results'], repo_type='dataset')
            except Exception: pass
        say('REMOVED the new tour', folder)
    json.dump(dict(st, rolled_back=True, fails=a.get('fails')), open(state, 'w'), indent=1)
    return False


def merge_pois(live, built):
    """Places of a tour being published again. `live` = pois.json in the Space now (the admin's edits in the page), `built` = the
    one in the tour folder being uploaded (e.g. places the AI find wrote during the run). The live file wins: its entries stay
    exactly as they are, built entries with a new id are added, and an id the admin deleted (live 'removed') does not come back."""
    ok = lambda d: isinstance(d, dict) and isinstance(d.get('pois'), list)
    if not ok(live): return built if ok(built) else None
    if not ok(built): return live
    have = {p.get('id') for p in live['pois'] if isinstance(p, dict)} | set(live.get('removed') or [])
    out = dict(live, pois=live['pois'] + [p for p in built['pois'] if isinstance(p, dict) and p.get('id') not in have])
    for k in ('scale', 'checks'):                                                         # a taped scale kept in the repo reaches a tour whose
        if not out.get(k) and built.get(k): out[k] = built[k]                              # live file has none (the live one still wins)
    return out


def _live_pois(api, sp, path):
    from huggingface_hub import hf_hub_download
    return json.load(open(hf_hub_download(sp, path, repo_type='space', token=api.token, force_download=True, local_dir='pois_live')))


def keep_pois(api, sp, folder, tour_dir, say=print, fetch=_live_pois, repo_file=None):
    """Before a tour folder is uploaded over a published one: bring the places that are live there (the admin's pois.json) into
    the folder, so a republish never wipes them. Order: the live file, then a pois.json kept in the repo for this run
    (v3/pois/<run>.json, the no-sign-in way to save), then what the build made. Returns how many places the folder now has, or
    None when the live file exists but could not be read: then pois.json must not be uploaded at all (publish leaves it out)."""
    local = os.path.join(tour_dir, 'pois.json'); built = None
    for f in (local, repo_file):                                                           # the build's, then the repo's (it wins over the build's)
        try: built = merge_pois(json.load(open(f)), built) if f and os.path.exists(f) else built
        except (OSError, ValueError) as e: say('places file unreadable, skipped:', f, str(e)[:100])
    live = None
    try:
        if api.file_exists(sp, f'{folder}/pois.json', repo_type='space'): live = fetch(api, sp, f'{folder}/pois.json')
    except Exception as e:
        say('the live places could not be read: pois.json is left untouched in the Space:', str(e)[:150]); return None
    m = merge_pois(live, built)
    if m is None: return 0
    json.dump(m, open(local, 'w'), indent=1); say('places:', len(m['pois']), '(live', len(live['pois']) if isinstance(live, dict) and isinstance(live.get('pois'), list) else 0, 'kept)')
    return len(m['pois'])


def mirrors_from(api, user, results_repo, run, url_name, tour_dir, fetch=_live_pois):
    """PUBLISH.json env TOUR_MIRRORS_FROM = the url_name of the copy where the admin marked mirrors (and maybe places): its live
    pois.json is merged into the tour being built (live wins, as keep_pois), so the build bakes those mirrors (make_tour.build,
    final/mirror.py) and makes their glass solid (collide.assemble). -> how many mirrors the tour now has; never fails the publish."""
    try:
        cur = previous(api, user, results_repo, f'{run}/{url_name}')
        if not cur: return 'no such link'
        sp, folder = cur; live = fetch(api, sp, f'{folder}/pois.json')
    except Exception as e: return 'live places not read: ' + str(e)[:150]
    local = os.path.join(tour_dir, 'pois.json'); built = None
    try: built = json.load(open(local)) if os.path.exists(local) else None
    except (OSError, ValueError): pass
    m = merge_pois(live, built) or {'version': 1, 'pois': []}
    if isinstance(live, dict) and live.get('mirrors'): m['mirrors'] = live['mirrors']
    json.dump(m, open(local, 'w'), indent=1); return len(m.get('mirrors') or [])


def switch_on(tour_dir, cfg=None):
    """The assistant (chat + voice, final/agent_overlay.js) is in every page but stays off without agent.json beside it. Until
    10 Dec only deploy-tour.yml wrote that file, so every tour this publish made had no assistant and the owner found it
    "removed". Now: v3/AGENT.json's relay address goes into the folder (a folder that has its own agent.json keeps it), and an
    empty pois_ai.json where there is none (its 404 showed as an error in the browser console). -> 'on' / 'kept' / None."""
    ai = os.path.join(tour_dir, 'pois_ai.json'); p = os.path.join(tour_dir, 'agent.json')
    if not os.path.exists(ai): json.dump({'version': 1, 'pois': []}, open(ai, 'w'))
    if os.path.exists(p): return 'kept'
    try: url = str(json.load(open(cfg or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'AGENT.json'))).get('url') or '').rstrip('/')
    except (OSError, ValueError): url = ''
    if not re.fullmatch(r'https://[a-z0-9.-]+(?:/[\w./-]*)?', url): return None
    json.dump({'url': url}, open(p, 'w')); return 'on'


def previous(api, user, results_repo, url_path):
    """(space, folder) the run's link points to now, or None: a publish to a new random folder takes its places from there."""
    try:
        from huggingface_hub import hf_hub_download
        u = open(hf_hub_download(results_repo, url_path, repo_type='dataset', token=api.token, force_download=True, local_dir='url_prev')).read().strip()
        host, folder = u.split('/')[2].split('.')[0], u.split('/')[-2]
        for u_ in (user, second(api)[1]):                                                 # the link may be in either account's Space
            if u_ and host.lower().startswith(u_.lower() + '-'): return (f'{u_}/{host[len(u_) + 1:]}', folder)
        return None
    except Exception: return None


def publish(api, user, results_repo, run, tour_dir, say=print, url_path=None):
    rapi = api; sp = f'{second(api)[1] or user}/namma-tour'                                # new tours: the second account when it is set
    api = api_for(rapi, sp); api.create_repo(sp, repo_type='space', space_sdk='static', private=False, exist_ok=True)
    if os.environ.get('TOUR_SAME') and not os.environ.get('TOUR_FOLDER'):                 # PUBLISH.json "same": update the tour the link
        cur = previous(rapi, user, results_repo, url_path or f'{run}/tour_url.txt')       # (url_name) points to now, where it is (a tour
        assert cur, 'same: this link does not exist yet'                                  # that spilled over lives in namma-tour-2, -3, ...)
        sp, os.environ['TOUR_FOLDER'] = cur; api = api_for(rapi, sp)
    if os.environ.get('TOUR_PRUNE') == '1':                                               # deletes old tours: only with the owner's OK
        prune(rapi, sp, results_repo, url_path or f'{run}/tour_url.txt', say)
    for f in ({x.split('/')[0] for x in api.list_repo_files(sp, repo_type='space') if '/' in x}      # old guessable folders out
              if os.environ.get('TOUR_KEEP_OTHER') != '1' else ()):   # (never in somebody else's Space: site_tail.py, their splat files live there)
        if not re.fullmatch(r'\d{8}-\d{4}(-[a-z0-9]+)?-[0-9a-f]{20}', f): api.delete_folder(f, repo_id=sp, repo_type='space')   # (digits: 'world1')
    folder = os.environ.get('TOUR_FOLDER') or f'{run}-{secrets.token_hex(10)}'          # TOUR_FOLDER: update a published tour in place (same link)
    # places the admin saved in the published page live only in the Space: take them along (same folder, or the folder the
    # run's link pointed to until now), never upload over them blind
    was = (sp, folder) if os.environ.get('TOUR_FOLDER') else previous(rapi, user, results_repo, url_path or f'{run}/tour_url.txt')
    repo_pois = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pois', run.replace('/', '_') + '.json')
    try:                                           # the page's admin panel opens the collision editor on THIS tour: its run and its copy
        ov = os.path.join(tour_dir, 'overlay.json'); o = json.load(open(ov)); o['src'] = dict(run=run, dst=os.environ.get('TOUR_DST', 'tour')); json.dump(o, open(ov, 'w'))
    except (OSError, ValueError): pass             # (a generated world has no overlay.json)
    kept = keep_pois(api_for(rapi, was[0]), was[0], was[1], tour_dir, say, repo_file=repo_pois) if was else keep_pois(api, sp, folder, tour_dir, say, repo_file=repo_pois)
    say('assistant (Ask NAMMA, voice):', switch_on(tour_dir) or 'off: no relay address in v3/AGENT.json')
    try: import guide_voice; guide_voice.for_publish(tour_dir, say)                        # the guided walk's recorded voice (16 Dec): after the places are final
    except ImportError: pass                                                              # (a job that took only this file along)
    if os.environ.get('TOUR_OBJECTS') != '1':       # automatic object labels stay out unless PUBLISH.json "env" asks for them: the
        try:                                         # owner had them removed on 29 Nov ("i want it back to six"; 5 of 6 labels wrong)
            here = os.path.dirname(os.path.abspath(__file__))     # and tours from this publish brought them back until 10 Dec
            for d in (os.path.join(here, '..', 'final'), os.path.join(here, '..', '..', '..', 'scripts')): sys.path.insert(0, d)
            import copy_tour; say('automatic object labels:', copy_tour.drop_objects(tour_dir))
        except Exception as e: say('automatic object labels left as they were:', type(e).__name__, str(e)[:120])
    skip = ['plan.json'] + (['pois.json'] if kept is None else [])
    k0 = int(os.environ.get('TOUR_SPACE_FROM') or 4)   # 17 Dec: Spaces 1-3 are full (1 GB, 1 GB, 20,000 files); trying each again cost a new tour about 15 minutes
    if not os.environ.get('TOUR_FOLDER') and sp.endswith('/namma-tour') and k0 > 1: sp += f'-{k0}'; api.create_repo(sp, repo_type='space', space_sdk='static', private=False, exist_ok=True)
    else: k0 = 1
    for k in range(k0, 12):                         # a full free Space (1 GB) spills over to namma-tour-2, -3, ... (old links stay)
        try:
            lfs_rules(api, sp); remember(rapi, sp, folder, results_repo, url_path or f'{run}/tour_url.txt')    # for --verify / roll back
            api.upload_folder(folder_path=tour_dir, path_in_repo=folder, repo_id=sp, repo_type='space', ignore_patterns=skip, delete_patterns=['walkpath.json']); break
        except Exception as e:
            full_ = 'Storage limit' in str(e) or 'too many files' in str(e) or 'limit of 20000 files' in str(e)   # 17 Dec: Space 3 reached the Hub's 20,000 files per repository; the venue's tour was built and not published
            if not full_ or k == 11: raise
            sp = f"{sp.split('/')[0]}/namma-tour-{k + 1}"; say('Space full, publishing to the next Space, number', k + 1)
            api.create_repo(sp, repo_type='space', space_sdk='static', private=False, exist_ok=True)
    root_files(api, sp, say)
    page = '<!doctype html><meta charset="utf-8"><title>NAMMA</title><body style="font:16px sans-serif;padding:24px;background:#111;color:#ddd"><h1>NAMMA 3D tours</h1><p>Open a tour with its link.</p>'
    open('tours_index.html', 'w').write(page); api.upload_file(path_or_fileobj='tours_index.html', path_in_repo='index.html', repo_id=sp, repo_type='space')
    open('space_readme.md', 'w').write('---\ntitle: NAMMA tour\nemoji: 🏠\ncolorFrom: gray\ncolorTo: gray\nsdk: static\npinned: false\nhf_oauth: true\nhf_oauth_expiration_minutes: 480\nhf_oauth_scopes:\n- read-repos\n- write-repos\n---\n')
    api.upload_file(path_or_fileobj='space_readme.md', path_in_repo='README.md', repo_id=sp, repo_type='space')
    try: api.update_repo_settings(sp, repo_type='space', private=False)
    except Exception: api.update_repo_visibility(sp, private=False, repo_type='space')
    editor_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'collision_editor.html')
    if os.path.isfile(editor_file):
        api.upload_file(path_or_fileobj=editor_file, path_in_repo='editor/index.html', repo_id=sp, repo_type='space',
                        commit_message='Deploy NAMMA live collision editor')
        say('collision editor deployed (editor/index.html of the tour Space)')        # no Space name here: these logs are public
    open('tour_url.txt', 'w').write(f"https://{sp.replace('/', '-')}.static.hf.space/{folder}/index.html\n")
    rapi.upload_file(path_or_fileobj='tour_url.txt', path_in_repo=url_path or f'{run}/tour_url.txt', repo_id=results_repo, repo_type='dataset')
    say('tour published (public Space, random folder; link in the private results dataset: tour_url.txt)')


if __name__ == '__main__' and sys.argv[1:2] == ['--verify']:                         # keep or roll back after the live check
    from huggingface_hub import HfApi
    sys.exit(0 if verify(HfApi(token=os.environ['HF_TOKEN'])) else 'live check failed: rolled back (see the log above)')
if __name__ == '__main__':
    from huggingface_hub import HfApi, snapshot_download
    run = sys.argv[1]; tok = os.environ.get('HF_TOKEN'); assert tok, 'HF_TOKEN missing'
    api = HfApi(token=tok); user = api.whoami()['name']; repo = f'{user}/namma-v3-out'
    if run.startswith(('world/', 'flashworld/')):                                            # generated worlds: every sample's viewer folder
        import glob
        d = snapshot_download(repo, repo_type='dataset', allow_patterns=[f'{run}/*/index.html', f'{run}/*/world.*'], local_dir='pub', token=tok)
        pages = sorted(os.path.dirname(p) for p in glob.glob(os.path.join(d, run, '*', 'index.html')))
        assert pages, f'no viewer pages in {repo}/{run}'
        for k, pg in enumerate(pages):
            publish(api, user, repo, run.split('/')[-1] + '-world', pg, url_path=f'{run}/{"tour_url.txt" if k == 0 else f"tour{k + 1}_url.txt"}')
            print('published', os.path.basename(pg), 'as', 'tour_url.txt' if k == 0 else f'tour{k + 1}_url.txt', flush=True)
        sys.exit(0)
    fp, co, rb, hd, rs = ('floorplan' in sys.argv[2:], 'collision' in sys.argv[2:], 'rebuild' in sys.argv[2:],
                          'head' in sys.argv[2:], 'respot' in sys.argv[2:])
    co = co or fp                                                   # new walls are also what walk mode bumps into and routes go around
    rs = rs or ((hd or rb) and 'norespot' not in sys.argv[2:])      # every page update repairs spots + field of view itself (checked, safe)
    extra = ([f'{run}/full/{x}' for x in ('model.ply', 'level.json', 'nav.json')] if fp or rb else []) + ([f'{run}/mesh/{x}' for x in ('mesh.glb', 'mesh.json', 'mesh-edited.glb')] if co or rb or hd else [])
    if rb and os.environ.get('TOUR_MODEL'): extra.append(f"{run}/{os.environ['TOUR_MODEL']}")
    if co and os.environ.get('TOUR_COLLISION') == 'carve': extra.append(f"{run}/{os.environ.get('TOUR_MODEL', 'full/model.ply')}")   # the carve reads the model
    if rs: extra += [f'{run}/sparse/**', f'{run}/full/level.json']
    if rb and os.environ.get('TOUR_MODEL'):                                               # model still being made by another job: wait (max 90 min)
        import time; t0 = time.time()
        while not api.file_exists(repo, f"{run}/{os.environ['TOUR_MODEL']}", repo_type='dataset'):
            assert time.time() - t0 < 5400, 'model never appeared'; print('waiting for', os.environ['TOUR_MODEL'], flush=True); time.sleep(30)
    src = os.environ.get('TOUR_DST', 'tour') if hd and not rb else 'tour'                # 'head': the stored tour it updates
    # TOUR_FROM (PUBLISH.json "from"): a trial of new page code on a copy. The stored tour <run>/<TOUR_FROM> is only read; the
    # result is kept as <run>/<TOUR_DST> and published under its own link (url_name). Nothing of TOUR_FROM or its link changes.
    frm = os.environ.get('TOUR_FROM'); get = src
    if frm and frm != src and hd and not rb and not api.file_exists(repo, f'{run}/{src}/index.html', repo_type='dataset'): get = frm
    d = snapshot_download(repo, repo_type='dataset', allow_patterns=[f'{run}/{get}/*', f'{run}/{get}/**'] + extra, local_dir='pub', token=tok)
    tour = os.path.join(d, run, get); assert os.path.exists(f'{tour}/index.html'), f'no built tour in {repo}/{run}/{get}'
    if fp or co or rb or hd or rs: sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'final')); import make_tour
    mf = os.environ.get('TOUR_MIRRORS_FROM')                                              # 15 Dec: mirrors marked in a published copy
    if mf: print('mirrors from', mf, ':', mirrors_from(api, user, repo, run, mf, tour), flush=True)
    if rs:                                                                                # spots at the exact filmed poses (make_tour.respot)
        import subprocess
        if not os.path.isdir('gsplat'): subprocess.run('git clone -q --depth 1 -b v1.5.3 https://github.com/nerfstudio-project/gsplat gsplat', shell=True, check=True)
        try: print('respot:', make_tour.respot(os.path.join(d, run), tour, os.path.abspath('gsplat/examples')), flush=True)
        except (AssertionError, FileNotFoundError, StopIteration) as e: print('respot skipped (tour left as it was):', str(e)[:200], flush=True)
    if fp:
        print('floor plan redrawn:', make_tour.floorplan(os.path.join(d, run), tour), flush=True)
        for x in ('floorplan.png', 'walls.json'):
            api.upload_file(path_or_fileobj=f'{tour}/{x}', path_in_repo=f'{run}/{src}/{x}', repo_id=repo, repo_type='dataset')
    if os.environ.get('TOUR_SHAPES') == '1':                                              # walls and things measured by hand (v3/shapes/<run>.json, 16 Dec)
        import exact_shapes; assert not fp, 'TOUR_SHAPES: floorplan would draw its own walls over them'
        for x in exact_shapes.apply(tour, run): api.upload_file(path_or_fileobj=f'{tour}/{x}', path_in_repo=f'{run}/{src}/{x}', repo_id=repo, repo_type='dataset')
    if co:
        make_tour.collision(os.path.join(d, run), tour)
        api.upload_file(path_or_fileobj=f'{tour}/collision.glb', path_in_repo=f'{run}/{src}/collision.glb', repo_id=repo, repo_type='dataset')   # the tour being updated (was always tour/)
        try:                                                                              # the map on-site AR is located against
            if make_tour.ar_map(os.path.join(d, run), tour):
                for x in ('ar_map.bin', 'ar_shape.bin'):
                    if os.path.exists(f'{tour}/{x}'): api.upload_file(path_or_fileobj=f'{tour}/{x}', path_in_repo=f'{run}/{src}/{x}', repo_id=repo, repo_type='dataset')
        except Exception as e: print('AR map skipped:', type(e).__name__, str(e)[:120], flush=True)
    if (co or hd) and not rb and (co or not os.path.exists(f'{tour}/nav.json')):         # routes to places: the walkable grid of this collision
        if make_tour.navgrid(tour): api.upload_file(path_or_fileobj=f'{tour}/nav.json', path_in_repo=f'{run}/{src}/nav.json', repo_id=repo, repo_type='dataset')
    if rb:                                                                                # scene file again from the model (current settings)
        import subprocess; W = os.path.abspath('st')
        ver = lambda k, d: (re.fullmatch(r'[0-9A-Za-z.\-]{1,24}', os.environ.get(k, d)) or [d])[0]   # a trial can name newer releases
        pk = (f"playcanvas@{ver('TOUR_ENGINE', '2.23.3')} @playcanvas/supersplat-viewer@{ver('TOUR_VIEWER', '1.42.0')} "    # (PUBLISH.json "env"); the defaults are
              f"@playcanvas/splat-transform@{ver('TOUR_ST', '3.10.3')}"); print('rebuild with', pk, flush=True)                 # what every published tour was built with
        subprocess.run(f'mkdir -p {W} && cd {W} && npm init -y >/dev/null && npm i -s --no-audit --no-fund {pk}', shell=True, check=True)
        for f in ('scene.compressed.ply', 'scene.sog'):
            if os.path.exists(f'{tour}/{f}'): os.remove(f'{tour}/{f}')
        shutil.rmtree(f'{tour}/lod', ignore_errors=True)
        print('rebuilt:', make_tour.build(os.path.join(d, run), tour, f'{W}/node_modules/@playcanvas/supersplat-viewer/public',
                                          f'{W}/node_modules/.bin/splat-transform'), flush=True)
        api.upload_folder(folder_path=tour, path_in_repo=f"{run}/{os.environ.get('TOUR_DST', 'tour')}", repo_id=repo, repo_type='dataset', delete_patterns=['walkpath.json'])
    if hd and not rb:                                                                     # page only: current viewer start options
        h = open(f'{tour}/index.html').read(); b = re.search(r'q\.set\("budget","(\d+)"\)', h)
        jsl = open(f'{tour}/index.js').read() if os.path.exists(f'{tour}/index.js') else ''   # which quality settings this tour's viewer has
        h = make_tour.head(h, 'lod' if os.path.isdir(f'{tour}/lod') else 'sog', int(b.group(1)) if b else 4, make_tour.viewer_levels(jsl), make_tour.poster_of(tour))
        if os.path.exists(f'{tour}/overlay.json'): h = make_tour.overlay(h)                # current floor plan / spots / controls UI
        js_path = f'{tour}/index.js'
        if not os.path.exists(js_path) or os.path.getsize(js_path) == 0:                 # emptied by the 31 Oct publish bug: take it back
            js_path = restore_js(api, repo, f'{run}/{src}/index.js', js_path)               # from the newest commit where it wasn't empty
        js = open(js_path).read(); assert len(js) > 100000, f'viewer index.js looks wrong ({len(js)} bytes)'
        open(f'{tour}/index.js', 'w').write(make_tour.patch_js(js))                       # read first, then write (never truncate before reading)
        make_tour.minify_js(f'{tour}/index.js')
        assert os.path.getsize(f'{tour}/index.js') > 100000
        make_tour.gzip_js(tour)                                                             # packed copy the page loads first (12 Dec)
        make_tour.copy_avatar(tour)                                                         # walking guide's character (12 Dec)
        open(f'{tour}/index.html', 'w').write(h)
        arp = make_tour.ar_page()                                                           # the on-site AR page beside it
        if arp: open(f'{tour}/ar.html', 'w').write(arp)
        lc = os.path.join(os.path.dirname(make_tour.__file__), 'link_check.html')       # 14 Dec: add-a-room filming check
        if arp and os.path.exists(lc): shutil.copy(lc, f'{tour}/link.html')
        print('page start options updated', flush=True)
        for x in ('index.html', 'ar.html', 'link.html', 'index.js', 'index.js.gzb', 'avatar.glb', 'settings.json', 'overlay.json', 'tour.json'):     # page + repaired spots / fov kept with the run
            if os.path.exists(f'{tour}/{x}'): api.upload_file(path_or_fileobj=f'{tour}/{x}', path_in_repo=f'{run}/{src}/{x}', repo_id=repo, repo_type='dataset')
    if not os.path.exists(f'{tour}/overview.json'):                                       # the overview: room as a coloured mesh (13 Dec)
        try:
            if make_tour.overview(os.path.join(d, run), tour):
                for x in ('overview.glb', 'overview.json'): api.upload_file(path_or_fileobj=f'{tour}/{x}', path_in_repo=f'{run}/{src}/{x}', repo_id=repo, repo_type='dataset')
        except Exception as e: print('overview skipped:', type(e).__name__, str(e)[:120], flush=True)
    if get != src:                                                                        # the copy, whole, so it can be updated again later
        api.upload_folder(folder_path=tour, path_in_repo=f'{run}/{src}', repo_id=repo, repo_type='dataset')   # with plan.json: the collision editor reads it
        print(f'copy of {get} kept as {src}', flush=True)
    try:                                                                                  # "This twin" in the page: stage minutes, size, score (10 Dec)
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'final')); import make_tour as _mt
        from huggingface_hub import hf_hub_download
        def _j(path):
            try: return json.load(open(hf_hub_download(repo, f'{run}/{path}', repo_type='dataset', token=tok, local_dir='buildlog')))
            except Exception: return None
        # the stored tour folder was saved before the build wrote its facts (cost, where it was built): take them from the copy that
        # was published then (its address is in the private <run>/tour_url.txt, never printed), or a re-page says "Rs 0, free GPUs"
        try:
            ob = json.load(open(f'{tour}/build.json')) if os.path.exists(f'{tour}/build.json') else {}
            if not ob.get('where'):
                import urllib.request
                u = open(hf_hub_download(repo, f'{run}/tour_url.txt', repo_type='dataset', token=tok, local_dir='buildlog')).read().strip().split('?')[0]
                lb = json.loads(urllib.request.urlopen(urllib.request.Request(u.rsplit('/', 1)[0] + '/build.json', headers={'User-Agent': 'namma-publish'}), timeout=40).read().decode())
                if lb.get('where'): json.dump(dict(ob, cost_inr=lb.get('cost_inr', 0), where=lb['where']), open(f'{tour}/build.json', 'w')); print('build facts taken from the first published copy: Rs', lb.get('cost_inr'), flush=True)
        except Exception as e: print('first copy\'s build facts not read:', type(e).__name__, flush=True)
        print('build log:', {k: v for k, v in _mt.write_build_log(tour, _j('budget.json'), _j('full/metrics.json')).items() if k != 'stages'}, flush=True)
    except Exception as e: print('build log skipped:', type(e).__name__, str(e)[:120], flush=True)
    publish(api, user, repo, run, tour, url_path=f"{run}/{os.environ.get('TOUR_URL_NAME', 'tour_url.txt')}")   # a new name keeps the old link
    if os.environ.get('INBOX_JOB'):                                                       # finish an app job whose publish failed
        import inbox; inbox.set_status(os.environ['INBOX_JOB'], 'done', run=run, link=open('tour_url.txt').read().strip())
