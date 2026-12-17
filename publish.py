"""17 Dec 2026: measured collision for the auditorium tour (run 20261217-1405). Replaces the files in tour/ in the published tour, in one
commit, same link; nothing is deleted. Stops before any change when a live file is not the one this was made and tested on."""
import hashlib, os
from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download
WAS = {
    'collision.glb': '45e3c31439991757ba32e87845280a0e9e6373b2773ffb88a005037d81a26f90',
    'collision.json': '6864c310835a6af079074e3bee8d5634239ccf5f59cbab958c9252992a1a729f',
    'collision_check.json': '132cadb4b45c7d18d359e59777d82665e9465f3b187ef86cf176496118698d93',
    'collision_map.jpg': '2091c91046479e76d354a06851bbfd4a92cab29ee6a41dce16692c7b647f49ba',
    'index.html': '396d3aaf72181a5054e1d556f62aeea509d077efe25861cf9b632afcec0b4ab9',
    'nav.json': '1dbf3ef16b83bb2971c511c70deda7c2d6dfb78e86b83d7137cc2ee2159f2647',
    'shapes.json': '4cde4918efe2c2c947374cf8196ded3d4349bb1332182fed2b43bb019b749d91',
    'tour.json': 'aabd230a3e57bc7dc473df022de3cfe7f8878c94fef64119750885c2d2dda592',
    'walls.json': 'c79d9cb05817fd9af3d617bb06bbc0b352e65413ec798cb76ec3529a9970bd06',
}
api = HfApi(token=os.environ['HF_SPACE_TOKEN']); sp = api.whoami()['name'] + '/namma-tour-5'; head = api.repo_info(sp, repo_type='space').sha
f = [x.path for x in api.list_repo_tree(sp, repo_type='space') if x.path.startswith('20261217-1405-86f7')]; assert len(f) == 1, 'folder not found'
for n, h in WAS.items():
    assert hashlib.sha256(open(hf_hub_download(sp, f'{f[0]}/{n}', repo_type='space', revision=head), 'rb').read()).hexdigest() == h, (n, 'has changed on the live tour: start again from the new one')
assert sorted(os.listdir('tour')) == sorted(WAS)
api.create_commit(sp, [CommitOperationAdd(f'{f[0]}/{n}', f'tour/{n}') for n in WAS], commit_message='Auditorium: measured collision', repo_type='space', parent_commit=head)
print('published', len(WAS), 'files; Space commit before it:', head[:10], flush=True)
