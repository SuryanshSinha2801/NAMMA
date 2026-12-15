"""Pieces of big videos in a private draft release (scripts/venue_upload.py) -> the private Hugging Face inbox, in the Capture
app's own format, so every job that reads an inbox video reads these (.github/workflows/stage-videos.yml, 15 Dec).
One video at a time (a runner has ~50 GB): its pieces are downloaded and checked against the manifest's sizes and checksums,
uploaded to <hf user>/namma-inbox/<tag>/parts/, then joined on the runner only to read what the video is (codec, size, frame
rate, length, colour) and to take the whole file's checksum. Writes <tag>/video.json = {"videos": [{name, size, sha256, parts,
probe}]}; no status.json, so the app's inbox runner leaves the folder alone. The draft is deleted only when everything matched.
Prints sizes and video facts only (this log is public): no links."""
import hashlib, json, os, shutil, subprocess, sys

TAG = os.environ['TAG']; REPO = os.environ['GITHUB_REPOSITORY']


def sh(*a, **k): return subprocess.run(a, check=True, **k)


def probe(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                        'stream=codec_name,profile,pix_fmt,width,height,r_frame_rate,avg_frame_rate,nb_frames,color_transfer,color_space,color_primaries,bit_rate:'
                        'stream_side_data=rotation:format=duration,size', '-of', 'json', path], capture_output=True, text=True)
    try: j = json.loads(r.stdout); s = j['streams'][0]
    except Exception: return dict(error=(r.stderr or 'ffprobe gave nothing')[-200:])
    rot = next((d.get('rotation') for d in s.get('side_data_list', []) if 'rotation' in d), 0)
    return dict(codec=s.get('codec_name'), profile=s.get('profile'), pix_fmt=s.get('pix_fmt'), width=s.get('width'), height=s.get('height'), rotation=rot,
                fps=s.get('avg_frame_rate'), fps_base=s.get('r_frame_rate'), frames=int(s.get('nb_frames') or 0), seconds=round(float(j['format'].get('duration') or 0), 2),
                mbit_s=round(float(s.get('bit_rate') or 0) / 1e6, 1), transfer=s.get('color_transfer'), matrix=s.get('color_space'), primaries=s.get('color_primaries'))


def verdict(p):
    """Plain words on what was uploaded: the phone's own 4K file, or a converted / HDR copy."""
    w = []
    if p.get('error'): return ['NOT READABLE: ' + p['error']]
    if p['codec'] != 'hevc': w.append(f"codec is {p['codec']}, not HEVC: this may be a converted copy, not the phone's own file")
    if max(p['width'] or 0, p['height'] or 0) < 3840: w.append(f"{p['width']}x{p['height']}: not 4K")
    if p.get('transfer') in ('arib-std-b67', 'smpte2084'): w.append(f"HDR video ({p['transfer']}): colours need converting before frames are taken")
    if '10' in str(p.get('pix_fmt')): w.append(f"10-bit ({p['pix_fmt']})")
    return w


def main():
    from huggingface_hub import HfApi
    api = HfApi(token=os.environ['HF_TOKEN']); repo = f"{api.whoami()['name']}/namma-inbox"
    api.create_repo(repo, repo_type='dataset', private=True, exist_ok=True); assert api.dataset_info(repo).private, 'the inbox must be private'
    sh('gh', 'release', 'download', TAG, '--repo', REPO, '-p', 'manifest.json', '-D', 'man', '--clobber')
    man = json.load(open('man/manifest.json')); out = dict(videos=[], separate=True, tag=TAG); warn = []
    for k, v in enumerate(man['videos']):
        d = f'pc{k}'; shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
        sh('gh', 'release', 'download', TAG, '--repo', REPO, '-p', f'v{k + 1:02d}.p*', '-D', d)
        for p in v['pieces']:
            f = f"{d}/{p['name']}"; assert os.path.exists(f), f"piece {p['name']} is not in the draft"
            h = hashlib.sha256()
            with open(f, 'rb') as fh:
                for b in iter(lambda: fh.read(8 << 20), b''): h.update(b)
            assert os.path.getsize(f) == p['size'] and h.hexdigest() == p['sha256'], f"piece {p['name']} does not match what left the laptop"
        api.upload_folder(repo_id=repo, repo_type='dataset', folder_path=d, path_in_repo=f'{TAG}/parts', commit_message=f'{TAG}: video {k + 1}')
        ext = os.path.splitext(v['name'])[1].lower() or '.mov'; whole = f'whole{ext}'; h = hashlib.sha256(); n = 0
        with open(whole, 'wb') as o:                                        # joined piece by piece, each removed as it is added
            for p in v['pieces']:
                with open(f"{d}/{p['name']}", 'rb') as fh:
                    for b in iter(lambda: fh.read(8 << 20), b''): o.write(b); h.update(b); n += len(b)
                os.remove(f"{d}/{p['name']}")
        assert n == v['size'], f"video {k + 1}: {n} bytes joined, the phone said {v['size']}"
        pr = probe(whole); os.remove(whole); w = verdict(pr); warn += [f'video {k + 1}: {x}' for x in w]
        out['videos'].append(dict(name=v['name'], size=n, sha256=h.hexdigest(), parts=[f"{TAG}/parts/{p['name']}" for p in v['pieces']], probe=pr))
        print(f"VIDEO {k + 1}: {n / 1e9:.2f} GB in {len(v['pieces'])} pieces, all checksums match;", json.dumps(pr), flush=True)
    out['warnings'] = warn
    api.upload_file(path_or_fileobj=json.dumps(out, indent=1).encode(), path_in_repo=f'{TAG}/video.json', repo_id=repo, repo_type='dataset', commit_message=f'{TAG}: manifest')
    have = set(api.list_repo_files(repo, repo_type='dataset')); miss = [p for v in out['videos'] for p in v['parts'] if p not in have]
    assert not miss and f'{TAG}/video.json' in have, f'{len(miss)} pieces are missing in the inbox'
    print('STAGED', TAG, f"{len(out['videos'])} videos, {sum(v['size'] for v in out['videos']) / 1e9:.2f} GB,", 'WARNINGS: ' + '; '.join(warn) if warn else 'no warnings', flush=True)
    if os.environ.get('KEEP_DRAFT') != '1': sh('gh', 'release', 'delete', TAG, '--repo', REPO, '-y'); print('draft deleted: the videos now live only in the private inbox (and on the phone)')


if __name__ == '__main__': main()
