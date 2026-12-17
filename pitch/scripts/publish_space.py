"""Publish the built pitch page (dist/) as a public static Space on your own Hugging Face account.

  npm run build
  python scripts/publish_space.py OWNER/NAME          e.g. jarvis2801/namma-pitch

Not signed in yet: it opens Hugging Face's own sign-in (a page in the browser and a short code). It stops when the signed-in
account is not OWNER, and never touches a Space of that name that is not this page."""
import sys, time, urllib.request
from pathlib import Path

from huggingface_hub import HfApi, get_token, hf_hub_download, login

MARK = 'namma-pitch-page'
README = f'''---
title: NAMMA pitch
emoji: 🚪
colorFrom: red
colorTo: yellow
sdk: static
app_file: index.html
pinned: true
short_description: Team Tron, Techfest Namma Space final
---
<!-- {MARK} -->
The ten-minute pitch of NAMMA: one phone video becomes a place you can walk, search and be guided in. By Team Tron.
'''


def main():
    space = sys.argv[1]; owner, name = space.split('/'); dist = Path(__file__).resolve().parents[1] / 'dist'
    if not (dist / 'index.html').is_file(): sys.exit('dist/ is not built: run "npm run build" first')
    if not get_token(): login()
    api = HfApi(); who = api.whoami()
    if owner != who['name'] and owner not in [o['name'] for o in who.get('orgs', [])]: sys.exit(f"signed in as {who['name']}, not {owner}: nothing published")
    if api.repo_exists(space, repo_type='space'):
        if MARK not in Path(hf_hub_download(space, 'README.md', repo_type='space')).read_text('utf8'): sys.exit(f'{space} already exists and is something else: nothing published')
    else: api.create_repo(space, repo_type='space', space_sdk='static', private=False)
    (dist / 'README.md').write_text(README, 'utf8')
    api.upload_folder(repo_id=space, repo_type='space', folder_path=dist, delete_patterns='*', commit_message='NAMMA pitch page')
    url = f'https://{owner}-{name}.static.hf.space/'
    for _ in range(30):
        try:
            if b'NAMMA' in urllib.request.urlopen(url, timeout=20).read(): print('LIVE', url); return
        except OSError: pass
        time.sleep(4)
    print('uploaded, but the page does not answer yet:', url)


if __name__ == '__main__': main()
