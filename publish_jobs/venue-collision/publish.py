"""17 Dec 2026: measured collision for the auditorium tour (run 20261217-1320). Replaces the files in tour/ in the published tour, in one
commit, same link; nothing is deleted. Stops before any change when a live file is not the one this was made and tested on."""
import hashlib, os
from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download
WAS = {
    'collision.glb': '5c5945550d4067c7312ffba0b3637f661c0f1d233ecada301a42d806d757a030',
    'collision.json': '75c13e8af4c499dbbd76367f31c1ea2120bfe102161edd9da8dadfba6597a2a6',
    'collision_check.json': '08037d433b2d3bb05edd022719b596428c6f1c0a93eacaff60447f0443232024',
    'collision_map.jpg': 'e4a764eb231e955748c4535211d9c35f66638ccf0851602ba224903bd9085c35',
    'index.html': 'd48f147e512fcc7311482479a725f11cc9861db54d5662445ec9bb0b05134d3b',
    'nav.json': '4cd32891d986e0280e4a3b104d1a9d590ea10d319d1862c2d308b782303bfcc1',
    'shapes.json': '3d08e97954cd969f57690dfad61e8de878f7cae3b5593007185eed03c870a7bc',
    'tour.json': 'bc40900e4628ea8f65be4f07acb1324f3bed39918b587337be101b267afb00c8',
    'walls.json': '861e5b58578b1735960cfcd32021ac63991bbccdc7047040d0b4aa9b0568b55d',
}
api = HfApi(token=os.environ['HF_SPACE_TOKEN']); sp = api.whoami()['name'] + '/namma-tour-4'; head = api.repo_info(sp, repo_type='space').sha
f = [x.path for x in api.list_repo_tree(sp, repo_type='space') if x.path.startswith('20261217-1320-13ba')]; assert len(f) == 1, 'folder not found'
for n, h in WAS.items():
    assert hashlib.sha256(open(hf_hub_download(sp, f'{f[0]}/{n}', repo_type='space', revision=head), 'rb').read()).hexdigest() == h, (n, 'has changed on the live tour: start again from the new one')
assert sorted(os.listdir('tour')) == sorted(WAS)
api.create_commit(sp, [CommitOperationAdd(f'{f[0]}/{n}', f'tour/{n}') for n in WAS], commit_message='Auditorium: measured collision', repo_type='space', parent_commit=head)
print('published', len(WAS), 'files; Space commit before it:', head[:10], flush=True)
