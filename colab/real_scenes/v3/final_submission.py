"""Raw videos of the final -> the dataset <hf user>/namma-final-submission (see final-submission.yml).
Public since 17 Dec 2026, 21:55 IST (owner's yes: the judges must be able to open it). Skips what is there."""
import os, subprocess, sys
from huggingface_hub import HfApi, hf_hub_download
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import inbox
what = sys.argv[1]; T = os.environ['HF_TOKEN']; api = HfApi(token=T); me = api.whoami()['name']; repo = f'{me}/namma-final-submission'; box = f'{me}/namma-inbox'
api.create_repo(repo, repo_type='dataset', private=True, exist_ok=True)
if api.dataset_info(repo).private: print('files before opening:', api.list_repo_files(repo, repo_type='dataset')); api.update_repo_settings(repo, repo_type='dataset', private=False)
NAME = dict(venue1='raw_videos/auditorium_video_1_IMG_5305.MOV', venue2='raw_videos/auditorium_video_2_IMG_5306.MOV',
            hall='raw_videos/hall.mp4', switchroom='raw_videos/switch_room.mp4')[what]
if NAME in api.list_repo_files(repo, repo_type='dataset'): sys.exit(print('already there:', NAME))
if what.startswith('venue'):
    f = hf_hub_download('clasher777/Raj', NAME[-12:], repo_type='dataset', token=os.environ['VENUE'], local_dir='dl')
else:
    job = dict(hall='20261215-121708-e9c3', switchroom='20261116-132659-2f21')[what]; files = api.list_repo_files(box, repo_type='dataset')
    if f'{job}/video.json' in files: f = 'joined.mp4'; inbox.assemble(box, f'{job}/video.json', f, T)
    else: f = hf_hub_download(box, next(x for x in files if x.startswith(f'{job}/video.')), repo_type='dataset', token=T, local_dir='dl')
n = os.path.getsize(f)
print(what, f'{n / 1e9:.2f} GB', subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=codec_name,width,height:format=duration', '-of', 'csv=p=0', f], capture_output=True, text=True).stdout.split(), flush=True)
api.upload_file(path_or_fileobj=f, path_in_repo=NAME, repo_id=repo, repo_type='dataset', commit_message=f'Raw video: {what}')
i = api.dataset_info(repo, files_metadata=True); got = next(s.size for s in i.siblings if s.rfilename == NAME); assert got == n, (got, n)
print('stored', repo, NAME, got, 'private:', i.private)
