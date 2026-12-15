# NAMMA hand-off: v3 pipeline (current, written 26 Oct 2026 ~00:30 IST)

**Start here.** This replaces `docs/HANDOFF.md` (24 Oct) and `docs/HANDOFF_CLOUD_2026-10-25.md` (25 Oct) as the entry point; they
describe the older custom pipeline and are kept for history. Measured findings, newest last: `colab/real_scenes/final/NOTES.md`.
Repo `github.com/RazyAnas/NAMMA` (public), branch **`claude/wonderful-cori-i3fn41`** (all work below is there, not on `main`).

## 1. Goal and owner rules
- **Free and open-source tools only, nothing paid** (owner, 26 Oct): no paid APIs (Gemini/OpenAI image APIs ruled out), free GPUs (Kaggle).
  Personal project, not commercial (owner, 26 Oct): research / non-commercial licences are fine (Difix3D+, Dr. Splat code,
  NC depth/pose models). Still free only: no paid APIs, no paid GPUs. Licences that forbid showing the results publicly (Lyra 2.0) stay out.
- **Goal**: phone video of a real room in → photoreal, walkable 3D model of *that* room out (real estate). Generation may only
  fill gaps, never replace or invent what was filmed, and generated content is flagged. Free GPUs only (Kaggle T4 x2).
  One command: video in, best possible 3D model out. Owner wants "extreme photorealism" (like Marble / Tencent HY-World) and
  quick proofs. The YouTube method (Mickmumpitz / Matrix-3D: geometry → drone views → re-project real pixels → video model fills
  only the rest → retrain) is planned as step 6 (below).
- **Owner**: Anas Razy (they/them), GitHub `RazyAnas`, Kaggle `anasrazy`, Hugging Face `anasrazy`. Time zone IST.
- **Rules** (keep them):
  - Don't ask questions, act. Short answers, plain words.
  - **Focus is 3D quality** (owner, 27 Oct: "i never asked u for object detection"): the object layer (objects3d.py,
    objects_refine.py) is stopped; work on how the room itself looks unless the owner asks otherwise.
  - Check every result yourself (QA sheet, metrics) before handing anything over. Never hand over unchecked models.
  - Measure with proof. Keep measured numbers and claims apart. Say plainly when something failed.
  - Give an expected finish time (IST) with every job.
  - Only one AI drives Kaggle at a time.
  - Tokens and keys: never in git or chat. They live in GitHub Actions secrets and Kaggle Secrets.
  - Public / passive data only; never leaked data; never log in as anyone else.
  - The owner's Mac disk is nearly full: download only small files (QA sheet, metrics, `.splat`), never the whole output.

## 2. Why v3 (decided 25 Oct after namma-all failed)
Three days of custom code produced one decent partial model (corridor: 162 of 596 frames, 38.1 dB held-out, 38% needle
splats, no windows). Root causes: (1) the owner's 22 Oct capture (fast turns, blank walls, look-alike corridor ends,
auto-exposure) broke the camera solve into disagreeing passes; (2) custom trainer + repair layers (pass alignment, video bridges,
IBR checks, Wan filling) compensated for a bad capture instead of using good capture + standard tools; (3) namma-all (ARKitScenes
video) died because Depth Anything 3 ran out of GPU memory on landscape frames (5/300 merged) and every later stage needed depth.
**v3 = what everyone with good results uses**: good capture → SfM cameras (hloc) → gsplat's own `simple_trainer.py` → QA.
The custom pieces stay in the repo as options (`final/train_splat.py`, `align_passes.py`, `ibr*.py`, `fill_holes.py`, `densify.py`,
photo viewer) but are out of the default path.

## 3. The v3 pipeline (one Kaggle job: `colab/real_scenes/v3/run.py`, kernel `anasrazy/namma-v3`, 2x T4)
| Step | What | Code | Measured time |
|---|---|---|---|
| 1 frames | video: sharpest frame per time window (variance of Laplacian); folder: evenly spaced subset; long side ≤ 1280 | `final/frames.py` | < 1 min |
| 2 cameras | hloc SuperPoint+LightGlue, pairs = next 10 frames + NetVLAD top 15, COLMAP mapper, one shared SIMPLE_RADIAL camera → `sfm_report.json` | `final/sfm_hloc.py` (py3.10 uv venv, torch 2.1.2 cu118) | 411 frames: ~11 min incl. venv install |
| 3 splats | gsplat v1.5.3 `examples/simple_trainer.py mcmc`, bilateral grid (phone auto-exposure), SfM depth loss, held-out eval every 8th frame, `--save-ply`. GPU 1: 7k-step preview (cap 1M splats); GPU 0 at the same time: 30k-step full model (cap 1.5M) | upstream trainer, system Python 3.13 | preview ~15 min, full ~60 min (estimate, not yet measured) |
| 4 QA | `qa_sheet.jpg` (row 1: 3 held-out frames real ∣ model; row 2: two views ~50 cm beside the walk, one from outside above, one top-down), `metrics.json` (held-out PSNR/SSIM/LPIPS, exposure-fair `cc_` versions, needle fraction, off-path coverage, `pass`), levelled `model.splat` (floor at y=0, for SuperSplat, SH0 only), `model.ply` (full SH3), `walkthrough.mp4` (trainer fly-through, colour ∣ depth) | `final/v3_qa.py`, `final/to_splat.py` | ~1 min |

**Pass** = exposure-fair held-out PSNR ≥ 28 dB, needles < 10%, and the QA sheet shows the whole room (no missing walls / fog /
floaters in the off-path, outside and top-down views), model levelled.

Kaggle output layout: `/kaggle/working/{source.json, sfm_report.json, v3_summary.json, preview/, full/}`, each model folder:
`qa_sheet.jpg metrics.json nav.json model.splat model.ply walkthrough.mp4 train.log`.

`SOURCE` (set by `gh_run.py`, or edit the default in `run.py`): `kaggle:<dataset name>` (video, frame folder or .zip in that
attached dataset) · `kaggle` (first .mp4/.mov under /kaggle/input) · `dl3dv:<hash>|dl3dv:auto` (needs Kaggle secret `HF_TOKEN`
attached in the Kaggle editor) · a path. Other env knobs: `NFRAMES` (default 300), `LONG` (1280), `STEPS` (30000), `PREVIEW` (7000).

## 4. How runs are started and collected (GitHub Actions; no Mac needed)
The Claude cloud container **cannot reach kaggle.com** (proxy 403). GitHub's runners can, so:
- Workflow `.github/workflows/namma-v3.yml` runs `colab/real_scenes/v3/gh_run.py` on every push to the branch that changes
  **`colab/real_scenes/v3/RUN.json`**. (`workflow_dispatch` only works once the file is on `main`.)
- **To start a run**: edit `RUN.json`: bump `n`, set `source`, make sure `"collect": false` (or remove it), push.
  `source`: `dl3dv:<hash>` / `dl3dv:auto` (runner downloads the DL3DV-Benchmark scene with the HF token, converts to JPG, uploads
  it once as private Kaggle dataset `anasrazy/namma-dl3dv-<hash[:10]>`) or `kaggle:<owner>/<dataset>` (a video/frames dataset
  already on Kaggle, e.g. the owner's re-filmed room). `env` overrides run.py knobs.
- **`"collect": true`** = push nothing; wait for the Kaggle version already running and collect its outputs (use when a GitHub run
  was cancelled: cancelling GitHub does NOT stop the Kaggle job). **Set it back to false before the next real run.**
- gh_run then pushes the Kaggle job (run.py with the settings prepended), polls `kaggle kernels status` every minute, downloads all
  outputs, prints sfm_report / v3_summary / metrics / log tail into the GitHub log, and uploads everything (except the preview .ply)
  to the private HF dataset **`anasrazy/namma-v3-out/<YYYYMMDD-HHMM UTC of the GitHub run>/`**. Exits red if the Kaggle job
  failed or made no full model.
- **Secrets** (repo Settings → Secrets and variables → Actions; already set by the owner): `KAGGLE_TOKEN` (contents of
  `~/.kaggle/access_token`; `KAGGLE_API_TOKEN` also accepted) and `HUGGINGFACE_WRITE_TOKEN` (`HF_TOKEN` also accepted). The
  owner has clicked "Agree" on `DL3DV/DL3DV-Benchmark` with that HF account.
- **Watching**: run status is public JSON: `curl -s https://api.github.com/repos/RazyAnas/NAMMA/actions/runs/<run id>`
  (`status`, `conclusion`). Job logs are only downloadable after the job ends (GitHub MCP `get_job_logs`). Results: HF connector
  `hf_fs` (authenticated as anasrazy): `cat hf://datasets/anasrazy/namma-v3-out/<run>/full/metrics.json`,
  `attach .../full/qa_sheet.jpg` to look at the sheet. Owner opens `model.splat` (or `model.ply`) by drag-and-drop in SuperSplat
  (superspl.at/editor), downloaded from the HF dataset page while logged in.
- Old way (owner's Mac, still works for kernels that need no secrets): `bash colab/real_scenes/final/run_and_alarm.sh <kernel
  folder> anasrazy/<kernel> <out dir> '<file regex>'` (pushes, waits, downloads matching files, rings).

## 5. State right now (00:30 IST, 26 Oct)
- **Test scene**: DL3DV-Benchmark #44 `389a460ca1995e0658e85fe8e6b520b4e88b370cd6710dfe728b1564bba31aee` (Hotels-Motels, bounded,
  non-reflective, non-transparent): a hotel room filmed handheld on a phone, 411 frames 960x540 (bed, sofa, window, bathroom door,
  a mirror, a dog walks through). Chosen by looking at its frames. On Kaggle as `anasrazy/namma-dl3dv-389a460ca1`.
- **Run 1** (Kaggle version 1): cameras **411/411 registered, 1 model, 1.15 px reprojection, k1 = -0.0007, 13,964 points**.
  gsplat CUDA build reused from namma-prep (ready in 1 s), fused-ssim compiled, 2 GPUs. Both trainers died on
  `No module named 'datasets.colmap'` (Kaggle's Hugging Face `datasets` package hides gsplat's `examples/datasets`, which has no
  `__init__.py`). Fixed: run.py touches `examples/datasets/__init__.py`, imports the trainer once and pip-installs anything missing.
- **Run 2** (Kaggle version 2, pushed 22:46 IST, finished ~00:04 IST; its GitHub runner was cancelled by hand at 00:03 IST, the
  outputs were fetched by collect run `40221983672`). **Results: `hf://datasets/anasrazy/namma-v3-out/20261025-1835/`**
  (https://huggingface.co/datasets/anasrazy/namma-v3-out/tree/main/20261025-1835): cameras 411/411 again (2 models in the folder,
  411 in the main one, 1.15 px).
  | model | steps / time | splats | held-out PSNR raw / exposure-fair | SSIM | LPIPS |
  |---|---|---|---|---|---|
  | preview (GPU 1) | 7k / 10 min | 317k | 24.54 / 26.76 dB | 0.908 | 0.207 |
  | **full (GPU 0)** | 30k / 68 min (~6.3 it/s on a T4 while the preview shared the CPU) | 1.5M (cap) | **25.71 / 29.50 dB** | **0.939 / 0.945** | **0.132 / 0.120** |
  QA sheet checked by eye: held-out renders are near-identical to the real frames (bed, mirror, bathroom, sofa, the dog), and the
  two views 50 cm beside the walk are clean and photoreal. **First genuinely photoreal model.** `pass` was false only because
  of two QA-tool faults, both fixed after the run (not yet re-run): (1) the needle count flagged flat discs (longest/shortest > 10),
  76%; now needle = longest/middle > 10, flat discs are reported separately; (2) the outside and top-down overview shots looked
  into the shell of big splats that models the view through the window and showed only blur; they now render a dollhouse (room box
  from the SfM points, ceiling cut). Files: `full/model.splat` (48 MB, levelled, SH0), `full/model.ply` (354 MB, SH3),
  `full/walkthrough.mp4`, `full/qa_sheet.jpg`, `full/metrics.json`; same for `preview/` (no .ply on HF).
- `RUN.json` was reset to `n: 0, collect: false` after collecting (pushing RUN.json always starts the workflow; n = 0 exits at once).
- No reminders or jobs are pending (the old session's check-in was deleted once run 2 was collected).

## 6. Next steps (in order)
1. Show the owner run 2 (`full/model.splat` in SuperSplat). Optional: re-run the same scene (RUN.json `n` bump, `collect` false)
   to get the fixed QA sheet (dollhouse views, true needle count) before claiming "whole room OK"; the off-path / outside quality is
   still unproven. If smears or floaters show up: MCMC `--scale-reg` up / cap down, or more steps.
2. **Owner's own room**: owner re-films following `docs/CAPTURE_GUIDE.md` (landscape, locked exposure/focus, slow turns, one loop,
   1-2 min), uploads the video as a Kaggle dataset, then RUN.json `source: "kaggle:anasrazy/<dataset>"`, bump `n`, push.
3. gh_run: check whether the Kaggle dataset already exists *before* downloading DL3DV (wastes ~8 min now); optionally upload a
   progress file to HF while waiting (logs are invisible until the GitHub job ends).
4. **Camera fallback** when SfM breaks a video into several models (`sfm_report.models > 1` or registered < 85%): VGGT-Long
   (`facebook/VGGT-1B`, CC BY-NC) poses → triangulate + bundle adjust with the hloc matches (new `final/vggt_poses.py`).
5. **Step 6, the YouTube method** (only after the base model passes): virtual "drone" paths 30-100 cm off the walk, render from the
   model, holes = low alpha; fill holes with real pixels re-projected from all frames first (`final/ibr.py` `synth(..., kmax=40)`),
   Wan 2.1 VACE 1.3B fills only what is left (`final/fill_holes.py`, flagged), add these views to training at weight 0.3 with
   unfilmed pixels masked, +5k steps (new `final/drone_views.py`). Measured on the old data: Wan filled 0.8% of pixels for 20 GPU
   minutes, so real coverage matters more than generation.
6. Viewer integration (trained model between photo spots, collision from the floor plan: `final/fuse_nav.py`, `photo_viewer.*`),
   Techfest R1 on **31 Oct** (`docs/TECHFEST_R1.md`: numbers, screen recording, abstract, hosted viewer).
7. Old bugs (only if those paths are used again): DA3 OOM on landscape frames in `final/run.py`; a failed depth merge must not kill
   the camera solve (`sfm_align.py`); clear errors on 0 frames in `ibr_check.py` / `align_passes.py`.

## 7. Gotchas (each one cost a run or an hour)
- **Two Pythons on Kaggle**: hloc needs the official `pycolmap` (py3.10 venv at `/kaggle/temp/v3/sfmenv`); simple_trainer needs
  the `rmbrualla/pycolmap` fork (system Python). The fork overflows on numpy 2 at import (`np.uint64(-1)`): run.py sed-patches
  `scene_manager.py`, locating it with `importlib.util.find_spec` (importing it would fail).
- gsplat 1.5.3 from PyPI compiles CUDA on first use (~5 min). namma-prep's output (`gsplat_ext.tgz`, attached via
  `kernel_sources`) is restored into `~/.cache` and the gsplat sources are back-dated so ninja reuses it; `final/gsplat_warm.py`
  compiles/loads once before two GPUs start.
- fused-ssim is compiled with `TORCH_CUDA_ARCH_LIST=7.5`; if it fails, `final/fused_ssim_shim/` (pure torch) goes on PYTHONPATH.
- simple_trainer's depth loss crashes (KeyError) if any image has no SfM points; sfm_report counts `frames_without_points` and
  run.py drops `--depth-loss` then.
- Checkpoints are `ckpts/ckpt_{steps-1}_rank0.pt`, PLY `ply/point_cloud_{steps-1}.ply`, stats `stats/val_step{steps-1:04d}.json`.
  With the bilateral grid, `psnr` is raw and `cc_psnr` is after colour matching (exposure-fair; compare this with old numbers).
- The trainer's world is normalised (Parser `normalize=True`); v3_qa uses the same Parser, so cameras/points match the PLY.
  `nav.json` has `flipped: false` (simple_trainer PLYs are not y/z flipped; old train_splat PLYs were).
- Trained in classic mode (not `--antialiased`) so SuperSplat shows exactly what was measured. `.splat` keeps only SH0 colour;
  `.ply` keeps view-dependent SH3.
- After `kaggle kernels push`, status can still show the previous version's `complete`; gh_run waits to see running/queued first
  (or 15 min).
- Kaggle mounts datasets at `/kaggle/input/datasets/<owner>/<name>/` (new layout) or `/kaggle/input/<name>/`: always glob.
- DL3DV-Benchmark meta labels: `environment` bounded/unbounded, `ref_degree_binary` (non)reflection, `trans_degree_binary`
  (non)transparent, `scene` category (no "indoor"/"room" words). Frames: `<hash>/nerfstudio/images_4/frame_00001.png` (960x540).
- kaggle CLI 2.2.5 authenticates with the `KAGGLE_API_TOKEN` env var alone.

## 8. Earlier results worth knowing (details in NOTES.md)
- Lobby/room tests with Nerfstudio and our trainer: fog and floaters whenever cameras were wrong; camera quality was the lever.
- Corridor model (namma-model, 25 Oct): 162 frames of one consistent pass group, **38.1 dB / SSIM 0.957 held-out** (custom trainer,
  15 min), 37.8% needles; MCMC variant 34.2 dB with 0.1% needles. Levelled .splat opened by the owner: no windows, smears.
- Wan 2.1 VACE hole filling: honest only for small gaps (0.8% of pixels at 30 cm off path); in big holes it invented objects.
- `docs/CAPTURE_GUIDE.md` is the owner's filming guide; `docs/VIDEO_METHOD_PLAN.md`, `docs/PHOTOREAL_PLAN.md` older plans;
  `docs/TODO_2026-10-26.md` the to-do written before v3 (its "one-command job" item is now v3).
- Status page: `dash/status.json` (+ `dash/index.html`, `dash/watch.sh`).

## 9. Work since 00:30 IST, 26 Oct (keep this section current)
- **Run 3 (00:16-02:07 IST, results `hf://datasets/anasrazy/namma-v3-out/20261025-1846/`)**: same hotel room.
  full 1.5M splats: **29.55 dB exposure-fair (25.70 raw), SSIM 0.946, LPIPS 0.13**, needle fraction (true metric) 15.8%, flat 50%;
  big 3M splats: 29.39 dB, needles 17.8% -> more splats do not help, keep 1.5M. Fixed QA sheet: held-out and off-path views
  photoreal; the dollhouse views (room crop) show the whole room recognisably but with spiky smears around the edges (the
  needles). Fix in the tour: make_tour build drops splats with longest > 8x middle axis AND longest > 1 % of the room before
  compressing. Next training run could raise MCMC `--scale-reg` (default 0.01) to stop them forming.
- **Tour publishing**: collect runs (RUN.json `collect: true`, n bump) build the tour for the latest Kaggle output. Kaggle CLI
  `datasets download` of our private dataset returned 404 on the runner, so for DL3DV sources gh_run fetches the frames straight
  from HF (dl3dv.fetch). First real tour build: GitHub run `40232064223` (n 6) -> private Space `anasrazy/namma-tour`.
  SOG compression of 1.5M splats on the runner's CPU is slow (tens of minutes).
- **SplatTour viewer UI (screenshots in `site_look/20261025-1957/`)**: top toggle Panoramas | Splats | Staging, floor-plan
  minimap bottom-left (top-down glowing point density), room-thumbnail strip, play/walk buttons. Their splats also smear when the
  camera goes off the walk (close to a wall). Our tour now has the same minimap (live dot, clickable spots) + photo strip.
- **run.py / gh_run.py**: `VARIANTS` env = JSON list `[name, steps, cap(, '2dgs')]`, first two run on the two GPUs, the rest
  queue; gh_run skips the DL3DV download when the Kaggle dataset already exists; HF upload skips `model.ply` except `full/`.
- **Geometry ("mould") branch, built + CPU-tested, not yet run on a GPU**: `final/mesh_tsdf.py` renders median depth from a
  2DGS checkpoint (gsplat `examples/simple_trainer_2dgs.py`, `--normal-loss --dist-loss`) or expected depth from the 3DGS
  model, fuses all cameras into a TSDF on the GPU, marching cubes (scikit-image), drops loose pieces, colours vertices from the
  real undistorted photos, applies `full/level.json` (written by `to_splat.level`, p' = R p + t) so the mesh lines up with
  `full/model.splat`. Outputs `mesh/{mesh.ply, mesh.glb, mesh_sheet.jpg, mesh.json}`. run.py builds it at the end of every run
  (from a `'2dgs'` variant if present, else from `full`). Synthetic test: 0.4 voxel median error, 97% faces toward cameras.
  Planned run 4: VARIANTS `[["full",30000,1500000],["geo",30000,0,"2dgs"]]`.
- **Owner wants results "exactly like splattour.com, not messy output".** Their own pages (read via the screenshot tool):
  capture = one uncut video per floor, phone upright, 0.5x ultra-wide, per room 3 passes (lap along walls, reverse lap, both
  diagonals), ~6 min for a 60 m2 flat; processing = frames 1-2 fps, COLMAP, gsplat training 20-90 min, SOG/SPZ compression;
  product = per-room splats in one shared frame streamed by room, floor plan + room thumbnails, 360 panoramas from real frames,
  floor markers to move. Sample tours: splattour.com/en/t/Terrassa_Apartment, /Manresa_Premium, /Airbnb_Santa_Teresa (they load
  `cdn.splattour.com/configs/<tour>.json`, `<room>.sog`, `thumbs/floorplan-*.jpg`, `thumbs/rooms/*.jpg`). Our splat quality is
  already in their class (hotel room); what we lack is capture discipline, room cropping and a tour viewer.
- **Screenshot tool**: `scripts/site_look/look.py` + `.github/workflows/site-look.yml` (push a change to
  `scripts/site_look/URLS.txt`; lines `tour <url>` are walked through). Screenshots land in
  `hf://datasets/anasrazy/namma-v3-out/site_look/<time>/` (view with hf_fs `attach`). WebGL on the runner is software-rendered:
  screenshots of 3D viewers need long timeouts (fixed: 240 s, 1100x700 viewport).
- **Tour (built, tested locally, not yet run on a real model)**: `final/make_tour.py` on the official **SuperSplat Viewer**
  (`@playcanvas/supersplat-viewer@1.37.0`, its static `public/` site) + **`@playcanvas/splat-transform@3.10.1`** (SOG works on
  CPU with `-g cpu`; `--filter-floaters` needs a GPU, not used). `plan` (needs gsplat examples Parser + torch + the frames):
  cameras in room coordinates (level matrix, floor y = 0), room box from SfM points (3-97 %, +12 %), start view = camera nearest
  the room middle, `animTracks` = 120-key guided walk along the smoothed real camera path (startMode `animTrack`; keyframe times
  are FRAME NUMBERS, ints), 6 hotspots; settings pass the viewer's `validateSettings(..., {limits: true})`. `build`:
  splat-transform `-r E -t t -B box -N` -> `scene.sog`, `collision.glb` = mesh if present, index.html bootstrap JSON.
  **Coordinates (measured)**: the viewer rotates every splat file 180 deg about z (F = diag(-1,-1,1)); splat-transform applies
  -r/-t in that flipped space (file' = F E F p + F t, Euler 'xyz' extrinsic). So file = F (R p + t) with E = R F, t as is, and
  settings/box are plain room coordinates. Orbit mode auto-rotates (start view drifts); the guided walk and fly/walk modes don't.
  `window.app` (PlayCanvas app) is exposed in the standalone page for probing. Local test: tour view at a real camera matches
  the photo (orientation, not mirrored).
  **gh_run.py** builds the tour after every run (CPU torch + pycolmap fork + gsplat examples + npm packages on the runner; frames
  from the run's `images/` (run.py saves them since run 4) or rebuilt from the scene's Kaggle dataset) and publishes it to the
  **private static HF Space `anasrazy/namma-tour`** (folder per GitHub run + index page; owner opens
  https://huggingface.co/spaces/anasrazy/namma-tour). The site-look tool sends the HF token only to `*.hf.space`, so it can
  screenshot the private tour for checking. For run 3 (started before this existed): after it finishes, push RUN.json with
  `collect: true` (n bump) -> collect run builds + publishes the tour.
- Network facts for the cloud container: kaggle.com, huggingface.co, splattour.com, unpkg/jsdelivr and Azure blob (workflow
  artifacts) are blocked; github.com, raw.githubusercontent.com, api.github.com (public JSON) and registry.npmjs.org work.
- **Capture guide rewritten** (`docs/CAPTURE_GUIDE.md`): SplatTour's method (upright, 0.5x ultra-wide, 3 passes per room, one
  uncut video per floor, floor out of frame) + our 22 Oct lessons; upload as a private Kaggle dataset, source `kaggle:anasrazy/<name>`.
- **Tour publishing now (26 Oct, replaces the private-Space note above)**: public static Space `anasrazy/namma-tour`, each tour
  in a folder `<RUN>-<20 random hex>` (owner's choice: private static Spaces cannot serve their files to a browser). The link
  is never printed (GitHub logs are public): it is in the private `namma-v3-out/<RUN>/tour_url.txt`. Code:
  `v3/tour_publish.py` (used by gh_run.py after a run). **Republish any run's built tour** without Kaggle: set `run` in
  `v3/PUBLISH.json` and push -> `.github/workflows/tour-publish.yml` (own concurrency group, ~5 min) publishes, then
  screenshots it with `scripts/site_look/look.py` in `TOUR_RUN` mode (link read from the dataset, folder redacted in logs) ->
  `site_look/<time>/`. Bug fixed: gh_run.py published only if `scene.sog` existed, so tour v2 (compressed PLY) was built but
  not published by the collect run; run 4 started before the fix, so republish it with PUBLISH.json when it ends.
- **Tour v2 (run 3 model, results `20261026-0309`, published 09:20 IST)**: metric scale 1.848 m/unit (median phone height
  1.35 m), room box 7.1 x 2.6 x 7.0 m, room-box collision, walk mode on (viewer's 5 m minimum patched to 2), SH1 colour as
  `scene.compressed.ply` (1.39M splats, 35 MB), 15,794 smear splats removed, sharpness 0.2, 6 spots, 68 s guided walk.
  **Checked on screenshots (site_look/20261026-0349)**: loads, guided walk start is photoreal, Walk Mode active with WASD.
  Still bad: streaky smears on the floor, ceiling and anything off the filmed path (needs run 4 detail + Difix3D+); the
  floor-plan minimap (SfM points top-down) is mostly black with sparse dots, hard to read (TODO: render a top-down image of
  the splat instead).
- **Run 4** (GitHub run 40262727449, started 08:40 IST): `images_2` 1920x1080 -> 1440 px, 420 frames, full 3DGS 30k + 2DGS geo
  20k -> TSDF mesh -> mesh collision; ETA ~12:00 IST.
- **Owner's YouTube link (2t-PLeenqqA) judged**: it shows the **Aholo Viewer** (Manycore, MIT): LOD chunk streaming of huge
  splat scenes + collision tools. A viewer/delivery upgrade, not reconstruction quality; its demos look sharp because of
  drone/scanner captures. Useful later for whole-house tours; our PlayCanvas viewer already has LOD streaming and voxel
  collision. Quality levers stay: training resolution, capture coverage, Difix3D+/GSFixer, SH colour.
- **Run 4 (results `20261026-0327`, owner: "excellent")**: 1440 px from images_2, 411/411 frames, held-out 29.22 dB exposure-fair
  (run 3: 29.55 at 960 px; not directly comparable), SSIM 0.934, needles 12.7 % (run 3: 15.8 %), 2DGS mesh 3M faces with holes
  (59 % voxels observed). Tour collision = room box + mesh furniture cut to the room, simplified to 150k faces (2.8 MB,
  `make_tour.collision`). Published via PUBLISH.json (floorplan + collision). site_look now logs the camera position per shot.
- **Run 5** (GitHub run 40278290892, started 11:42 IST): run 4 settings, variants `full` vs `prior` (room prior A/B).
- **Qwen smoke test ready, not started** (`final/qwen_smoke.py`, `v3/qwen_gh.py`, `.github/workflows/qwen-smoke.yml`, start by
  setting `n` > 0 in `v3/QWEN.json`, only when no namma-v3 run is training): renders 2 held-out + 3 off-path views of run 4,
  Qwen-Image-Edit-2511 with [render + 2 nearest real frames], text encoder 4-bit (freed), transformer GGUF Q4_K_M (fallback Q3_K_M,
  then bf16), Lightning 4-step LoRA; report = s/image, GPU GB, PSNR/SSIM/LPIPS before/after on held-out; sheet to
  `namma-v3-out/qwen_smoke/<time>/`. Owner rule: free/open only (Qwen weights Apache 2.0; unsloth GGUF = quantised Apache).
- **More frames (owner's idea, prepared)**: DL3DV gives only ~411 frames of this scene (~2-3 per second of video); we already use
  all of them. New source `dl3dv-video:<hash>` in gh_run.py: the scene's original phone video (DL3DV/DL3DV-ALL-video,
  `7K/389a460ca1.../video.mp4`, 1.6 GB) -> Kaggle dataset `namma-dl3dv-<hash10>-video` -> run.py `frames.from_video` (sharpest
  frame per time window; ffmpeg H.264 fallback if OpenCV cannot decode it). Planned **run 6** after the Qwen test: NFRAMES ~900,
  LONG 1440, STEPS 40000, variants per run 5's winner. Expected: better detail near the path and during fast turns; it does not
  add viewpoints the camera never reached (off-path smears need the room prior / AI fix).
- **Run 5 (results `20261026-0610`, room prior A/B, same frames/settings as run 4)**: `full` 29.07 dB exposure-fair / SSIM 0.925 /
  needles 13 %; `prior` (final/room_prior.py) 29.00 dB / 0.925 / **needles 0.0 %** (pass). QA sheets look the same; the prior
  costs nothing measurable and removes needle splats -> use `prior` from run 6 on. Mesh from 3DGS: 74 % voxels observed.
  Tour published (gh_run publish fix works): link in `20261026-0610/tour_url.txt`.
- **Hybrid "solid room" demo (`final/hybrid_demo.py`, hybrid-demo.yml, results `hybrid_demo/20261026-0906`)**: room shell from
  the TSDF mesh footprint + furniture mesh, both textured from real training photos (Open3D ray-cast visibility), as flat
  opaque surface splats. Synthetic room: fine (29-35 dB). **Run 4 room: worse than the splat model, stopped**: held-out
  13.6 / 20.2 / 22.5 dB vs splat 25.1 / 26.0 / 28.2 (QA JPEG); wavy textures (TSDF surface noise), black holes (mesh holes),
  floor only 2.3 % textured (bits of the TSDF floor above the shell floor block it), outline 78 corners. Lesson: with phone
  video only, mesh geometry is not accurate enough to carry the photos; splats stay the base. Possible later use: shell planes
  UNDER the trained splats only where splats are unreliable (not replacing them).
- **Owner rule (26 Oct): never mix the hall and the hotel room.** The hall is a separate capture/project (images of it sit in
  the `namma-prep` Kaggle kernel output, attached to jobs only for the gsplat build cache). Jobs on a run must take frames only
  from that run's own frames dataset; `qwen_smoke.py` now filters by dataset name and checks frames == cameras (the first Qwen
  test silently picked the hall images as "reference photos").
- **Qwen smoke test, attempt 2 (`qwen_smoke/20261026-0929`)**: Q4_K_M (13.2 GB) out of memory on one T4 (fp16 and bf16);
  Q3_K_M fp16 gave blank/NaN images; Lightning LoRA failed (Kaggle's torchao 0.10 too old). Attempt 3: torchao removed, bf16,
  Q4_K_M split by hand over both T4s (`split_gpus`), Q3_K_M bf16 on one T4 as fallback.
- **Qwen attempt 3 (`qwen_smoke/20261026-1010`)**: LoRA loads now (torchao removed), split over 2 T4s works, but attention
  needed a 5.1 GB block (3 inputs x ~4000 tokens at 1 MP each; bf16 on a T4 falls back to plain attention). Attempt 4: each
  input image at 512^2 for the VAE (`qp.VAE_IMAGE_SIZE`), output still 1024x576, expandable CUDA segments.
- **Qwen smoke test RESULT (attempt 5, `qwen_smoke/20261026-1102`)**: ran with Q3_K_M bf16 split over both T4s + Lightning
  4-step LoRA, inputs at 512^2, output 1024x576: **~4 min per image**, GPU peak 14.1 GB. Held-out frames: exposure-fair
  PSNR 28.03 -> 16.09 and 26.36 -> 15.84 dB, SSIM 0.92 -> 0.48, LPIPS 0.16 -> 0.56. Outputs look like sharp photos, but
  the editor re-frames the view (camera drift) and copies objects from the reference photos (the dog twice, wall art twice).
  **Not usable for training views** (would teach the model shifted walls and duplicates). Next candidate: FreeFix (MIT,
  per-pixel confidence mask keeps confident pixels fixed), Difix3D+ for the research demo only (non-commercial licence).
- **FreeFix RESULT (attempt 3, `freefix/20261026-1235`, Kaggle T4, 18.6 min)**: FreeFix's own loop (certainty from the
  splat Hessian -> masked SDXL-refiner img2img, fp16-safe VAE `madebyollin/sdxl-vae-fp16-fix` -> refine 400-800 steps) on
  8 off-path views of run 4, held-out frames never trained on. Held-out (16 frames, FreeFix renderer): PSNR 25.84 -> 27.11,
  but SSIM 0.925 -> 0.902 and LPIPS 0.203 -> 0.249 (worse): colours closer, fine texture softer (sofa fabric, floor). The
  SDXL views remove some smear but also invent/smooth detail (toilet, door). Tour of the refined model published
  (`freefix/20261026-1235/tour_url.txt`, screenshots `site_look/20261026-1312`): smears by the mirror/bathroom and on the
  floor are still there. **Not a fix in this form**; not merged into the pipeline.
- **SAM 3D Objects demo** (`v3/sam3d_gh.py`, `.github/workflows/sam3d-demo.yml`, `v3/SAM3D.json`; CPU runner + free
  ZeroGPU Space `dev-bjoern/sam3d-objects-mcp`, no Kaggle): torchvision Faster R-CNN finds sofa/bed/chair/TV/... in the
  hotel-room frames, picks each object's best frame, SAM 3 + SAM 3D Objects (Meta, SAM License) rebuild each in full 3D
  (GLB), viewer page published like a tour (`sam3d/<time>/tour_url.txt`). The object half of the Blender-style pipeline.
  **First result (`sam3d/20261026-1307`)**: detector picked bed/sofa/chair/TV/suitcase frames correctly (sofa frame_00043, bed
  frame_00127); sofa rebuilt in 82 s: clean solid shape with the back tufting, legs and the unseen back, but untextured grey
  (this Space turns texture baking off) and proportions only approximate. Free ZeroGPU quota (~4.5 min/day) allowed only that
  one object (bed/chair/TV refused: quota). More objects need the quota to reset (24 h) or our own GPU (SAM 3D Objects asks
  for 32 GB VRAM; a T4 has 16 GB).
- **Difix3D+ test** (`final/difix_test.py`, `v3/difix_gh.py`, `.github/workflows/difix-test.yml`, `v3/DIFIX.json`): NVIDIA's
  own gsplat progressive-update trainer started from run 4's splats; ~210 off-path targets (train cameras +-50 cm sideways),
  fixed by single-step Difix (`nvidia/difix_ref`, guided by the nearest real frame) every 2000 steps for 12000 steps, trained at
  0.3 weight beside the real frames. Held-out frames never trained on (Difix's own split trains on every 8th frame: patched)
  and measured exposure-fair before/after. Caveat: Difix was trained on 112 of DL3DV-Benchmark's 140 scenes and run 4's room
  is one of them, so a good result here can be flattered; the owner's home is the fair test. Results: `difix/<time>/`.
- **Object layer plan (approved 26 Oct, after run 6)**: copy Hyper3D WorldGen's good idea for free on a real video. The splat
  stays the look; each object gets an id/label/embedding (segment-everything masks voted onto splats + 3D clusters, so unknown
  objects are found too) and a proxy mesh (SAM 3D / Hunyuan3D fitted to its real points, measured shape as fallback) for
  collision, clicking, search and Blender export. Whole house = room by room. Details: `docs/TOUR_QUALITY_RESEARCH.md` 9.
  Order: Difix v2 -> owner's home video (priority) -> run 6 -> object layer demo.
- **Difix3D+ results.**
  - **v1** (`difix/20261026-1850`, 4 h on a T4: 9 s per Difix view). Held-out frames, exposure-fair: 29.51 -> 30.31 dB, but
    LPIPS 0.189 -> 0.195 (worse). The owner saw blotchy walls: the fine-tune ran without run 4's exposure correction, and Difix
    re-shades each view a little differently.
  - **v2** (`difix/20261026-1925`, 87 min): bilateral grid on real frames only, and a smear-only mask (colour-matched
    difference > 0.08). Held-out: exposure-fair PSNR 29.51 -> 30.31, SSIM 0.932 -> 0.937, LPIPS 0.189 -> 0.183, all better.
    Walls are no longer blotchy (sheet row 5). Smears by the mirror/bathroom and on the floor are only slightly reduced in the
    tour (screenshots `site_look/20261026-2113`). A small, safe gain, not the fix for off-path smears.
  - Caveat: Difix may have seen this DL3DV room in training.
- **Difix dropped (owner, 26 Oct: "not worth it").** Code, config and workflow removed from the repo (`difix_test.py`,
  `difix_gh.py`, `DIFIX.json`, `difix-test.yml`; in git history if ever needed). Its results stay above. The off-path smears are
  now tackled at training time instead (run 6: room prior + depth/surface guide), not by AI-fixed views.
- **Object layer v2 (27 Oct, `objects/20261027-0443`, 14.5 min on a T4)**: 17 objects. Better than v1: window went to the room;
  3 duplicates merged; bag (CLIP 0.97), AC, suitcase, coat, picture frame right. Worse than v1: the "bed" merge swallowed the
  dresser + TV (a lamp crop was renamed "bed" by CLIP 0.58, then merged on the shared word "bed"); sofa and dresser lost their
  names; 17 "couch" (3.25 m) and 11 "bed" are mixed wall pieces; side table -> "trash can", wall art -> "cushion", floor lamp ->
  "lampshade". Verdict: not better than v1 overall. Fixes for v3: merge only on look (CLIP) + overlap, never on a name; CLIP may
  only replace a generic VLM answer; give the VLM the measured size; split mixed objects. Tour labels / click / search are in
  `make_tour.py` (tested with a stub viewer), used by the next objects run (or `collect_only`).
- **Run 6 stopped (owner, 27 Oct: no Kaggle GPU hours left this week)**. RUN.json n=12 is prepared (original video, 900
  frames, 1920 px, 3M splats, 50k steps; A/B `full` room prior vs `geo` room prior + DA3 guide). The attempt had already failed
  in 30 s: gh_run pushed the kernel before the new video dataset `namma-dl3dv-389a460ca1-video` was ready ("not valid dataset
  sources"; ffprobe missing on the runner). Before rerunning: wait for the dataset to be ready, then bump n. Consider the
  `mcmc` strategy first (docs/KMYI_NOTES.md).
- **Kwang Moo Yi's posts** (owner: "all the important tweets related to our problems"): `docs/KMYI_NOTES.md`, about 55 posts
  grouped by our problems, with a ranked list of what to try (1: gsplat's `mcmc` strategy, his own 3DGS-MCMC).
- **CPU tools (27 Oct, no Kaggle GPU hours)**: `final/cpu_render.py` renders splats on a CPU with gsplat's math (analytic check
  exact; run 5 full: 24.54 dB at 480 px vs gsplat 25.39 at full size). Floater pruning on trained models (`final/cleanup_cpu.py`,
  dual-training agreement + neighbourhood shape) does nothing measurable (1.4k of 1.5M splats, +0.01 dB): the smudges are on the
  surfaces, so they need training-time fixes (mcmc, geo prior).
- **Tour fidelity (`final/tour_fidelity.py`, fidelity/20261027-0745, run 4, 20 held-out views at 640 px)**: trained 24.76 dB /
  SSIM 0.936; smear filter -0.05 dB; **the tour as shipped (compressed PLY, SH band 1) -2.1 dB** (0.896; wrong colours, hazy
  mirror/glass); compressed PLY with all SH bands -0.08 dB (91 MB vs 37.5 MB); SH 0 -2.8 dB. SOG with SH is hours on a CPU.
  make_tour.build now keeps all SH bands (TOUR_SH=1 for the small file); run 4's tour rebuilt with `tour_publish.py rebuild`.
- **Plan A (clay room) PAUSED by the owner (27 Oct, "we will do plan A later")**. Code: `final/clay_room.py`, `v3/clay_gh.py`,
  `clay-room.yml` (now installs the official Blender 4.2 build; apt's blender hung 54 min). Rerun = bump `v3/CLAY.json` n.
- **Plan B v1, NAMMA World by "drones" (27 Oct)**: `final/world_v1.py` (loop), `final/world_job.py` (Kaggle T4 job),
  `v3/world_gh.py` + `world.yml` + `v3/WORLD.json` (runner). Start from the photo as a textured surface (MoGe-2 metric depth,
  cut at depth jumps) + a painted "behind" layer; then virtual cameras (90-degree lens, ~40 views: turns, up/down, side steps)
  render the world, paint what is missing (RealVisXL V4 inpainting + LCM-LoRA, 8 steps), get its depth (MoGe-2 with the known
  lens), fit it to the depth already there and add it as a textured patch. Bug found and fixed with a synthetic room + oracle
  painter: the old gap-fill copied wrong seam pixels into whole patches (2.7-25 % depth error with a PERFECT depth model);
  now outliers are dropped and the correction is a smooth normalized convolution: 0 % wrong, 39.5 dB / 99.87 % coverage on
  random views; 32.9 dB with a depth model 1.3x off + 5 % noise. Test scripts were in the scratchpad (synthetic box room +
  table; `WORLD_LOCAL=1` runs world_job.py on the CPU with stand-in models). Output per sample: world.glb, look-around viewer
  (drag = turn 360 degrees, WASD walk within walk_m, "Show generated" tints AI parts orange), world360.jpg, drones/*.jpg
  (render | painted per drone), world_sheet.jpg (real neighbouring frames | world) and report.json (PSNR/SSIM, times).
- **28 Oct, PLAN A (owner: "we don't have time anymore"): run 6, then any video -> tour link with no edits, then an Android app.**
  World generation from images / ordinary video is to be discussed after this. Plan B (worlds) and FlashWorld are paused
  (`final/flashworld_job.py`, a Kaggle port, is written but has not run).
  - **Run 6** (RUN.json n 13, pushed 10:43 IST, GitHub run 40636702454):
    - run 4's recipe at more detail: the original phone video (900 sharpest frames), 1920 px, 40k steps, 3M cap;
    - `full` = run 4 exactly, `prior` = + room prior (one per T4);
    - mesh from the 3DGS model (run 5: 74 % observed vs 59 % for 2DGS);
    - the tour is back to **SH1**: the owner rejected the 27 Oct SH3 rebuild of run 4 (dark walls and ceiling), even though SH3
      measured +2 dB.
    - It runs past GitHub's 345 min poll, so collect it with RUN.json `collect: true` + an n bump.
    - Pick the winner on held-out exposure-fair PSNR/SSIM plus wall brightness vs the real frames, then set it as `best` in
      `v3/PIPELINE.json`.
  - **gh_run.py**:
    - the Kaggle account comes from the token (`v3/kaggle_io.py`);
    - it waits for the plain word 'ready' (run 6's first try pushed too early);
    - new source `hf:<repo>:<path>` (a video, or the app's `video.json` parts);
    - `kernel` setting: the inbox uses `namma-job`;
    - `COLLECT=1`; a clean exit with `still_running` while Kaggle still trains;
    - status hooks for the inbox.
  - **Inbox pipeline**: `docs/VIDEO_TO_TOUR.md`, `v3/inbox.py`, `v3/PIPELINE.json`, `.github/workflows/inbox.yml`.
    - Private HF dataset `namma-inbox`; trigger = a push to `v3/inbox/<job>.json`.
    - There is no cron, because workflows on non-default branches start only from pushes.
    - One Kaggle job at a time; follow-up jobs collect runs over 6 h.
    - The first smoke run (no jobs) worked.
  - **NAMMA Capture app** (`app/android/`):
    - `core/`: plain Kotlin, tested on the JVM: resumable upload in 32 MB LFS parts, GitHub trigger, coach cues, guide texts.
    - `capture/`: framework-only Android, no libraries.
      - Recording: Camera2 widest lens, 1080p30, EIS off, AE/AWB/focus lock; checklist and pass prompts; voice and vibration
        cues for turns over 35°/s, aim (floor / ceiling), blur, darkness and light jumps.
      - Upload: foreground service plus a persisted 15-min JobScheduler job.
      - Results: list with the tour link; the tokens are Keystore-encrypted.
    - Local type-check: kotlinc against Robolectric's android-all 15 jar (scratchpad).
    - CI (`android-app.yml`):
      - a real interrupted + resumed upload to `namma-inbox-test`, then `inbox.assemble` checks that the joined file is
        identical;
      - GitHub API calls with GITHUB_TOKEN;
      - signed APK; the key is kept in `namma-v3-out/app/`;
      - APK -> `namma-v3-out/app/namma-capture-latest.apk`.
    - `app/android/ci.json` `e2e: true` uploads a 25 s cut as a real `quick` inbox job (use it after run 6 frees Kaggle).
  - **Run 6 result (16:35 IST, `namma-v3-out/20261028-0513`)**:
    - The camera solve was perfect: 900/900 frames, 1 model.
    - Scores: full 28.02 dB / SSIM 0.899 (needles 8 %); prior 28.04 dB (needles 0 %). These are on a harder held-out set than run 4's.
    - The tour looked **worse than run 4 to the owner**.
    - Likely cause: 40k steps over 787 training views is about 51 steps per view, vs about 83 in run 4. The frames also come from the compressed video, not DL3DV's extracted frames.
    - So the pipeline's `best` preset is back to run 4's recipe exactly: 420 frames, 1440 px, 30k steps, 1.5M splats.
    - The run-4 SH1 tour (the excellent one) is still published: folder `20261026-0327-4d10a1bca1242609fa9a` in the Space.

## Per-room whole-house viewer (agreed with the owner, 30 Oct; not built yet)
- One shared camera map for the whole house; walk split into rooms (camera path + floor-plan doorways); one model per room,
  two rooms at a time on Kaggle's 2 T4s.
- Each room ships a full model (~40-80 MB) and a light preview (~10 % splats, 3-8 MB). The tour **opens inside the starting room**
  (full), previews of all other rooms load at once; ~1.5 m before a doorway the next room's full model prefetches; crossing the
  doorway fades preview -> full in ~0.5 s (blurry-then-sharp only if the download is late); the left room drops back to its
  preview after a few seconds (no flicker in doorways). Rooms overlap ~0.5 m at doors and blend. Drone/overview: all previews,
  centre room full. At most current + one neighbour full (~150 MB). Minimap shows rooms; tap = fly there.
- Whole-house test video (DL3DV, 17 min, 8 GB): 10K/d961728dc5b54ceb70018b4d433041737a51957ebe9f90747097b777c0879f73.
  Big-video path checked (move not copy on the runner, runner disk freed). Owner: do not start it until per-room is built.
- **Per-room step 1 done (30 Oct): `final/rooms.py`** (CPU, SfM only; check job `v3/rooms_gh.py` + `rooms.yml`, results
  `namma-v3-out/rooms/20261030-1139/`). Fine split = watershed of free space between everything standing, then neighbours merged
  while their cameras see the same points (co-visibility ratio > 0.2; measured doorways 0.00-0.15, pieces of one room 0.2-0.35).
  Checked by eye on photos: Zip-NeRF Berlin -> 6 = living room, study, bedroom, kitchen, bedroom 2, hall+bathroom (bathroom
  not split from the hall); run 4 hotel -> 2 (main 28 m2 + 9 m2 entry/bath); Alameda -> 7 (two low-camera pieces to check).
  Failed attempts (kept in git): walls from all points (split single rooms), co-visibility communities alone (mixed rooms),
  full-height walls only (white walls have too few SfM points).

## Whole house, 31 Oct: what went wrong in the pre-check runs, and the rules since then
Measured from `namma-v3-out/20261031-0831/` (namma-house.log, precheck.json, chunks.json):
1. The first run on the new Kaggle account got no GPU (6 h on CPU). run.py now stops in 1 s without a GPU.
2. OpenCV read the 62,458-frame 4K 60 fps video at 5 frames/s (3.6 h). Now ffmpeg + NVDEC: 34 min.
3. The SfM log was held back by `| tail`. Now it streams live with timestamps.
4. 3,470 frames went into the incremental mapper: 7.6 h, and one global bundle adjustment alone took 72 min.
5. The walk broke into 4 models.
   - The main one is frames 1394-3357 (1,964 frames, 6 rooms, 54 m², 1.06 px).
   - Frames 0-1393 and 3358-3469 are in 3 other pieces: matching broke at ~6.7 min and ~16.1 min of the video.
6. Features, matches and the other pieces were in /kaggle/temp and were lost.
7. Frame density counted video frames, so the 60 fps video gave 2x the frames. The slow walk also gave a 5 m² room 583 frames.
8. The gsplat multi-GPU benchmark crashed (`BilateralGrid` not imported in the workers). Not used.

The gate stopped everything before training: no GPU hours went into a broken model.

Rules:
- **R1:** SfM gets at most ~1,000 frames (`SFM_MAX`), picked by walking time.
- **R2:** SfM work is saved to `/kaggle/working/sfm_work`.
- **R3:** train only with proven code paths.
- **R4:** a full-size dry run before any long training (`AUTO_STEPS=1`). Since 16 Nov it no longer refuses: the run is sized to the time left in the session (see "Session time budget" below).
- **R5:** no mesh for a house (`NO_MESH=1`): collision comes from the floor-plan walls.
- **R6:** gh_run uploads the model to HF before building the tour.

Reuse: `RUN.json` `source: "reuse:<kernel>"` attaches that run's Kaggle output (frames + sparse/0). `THIN=k` keeps every k-th
frame (`final/thin_model.py`, tested byte-identical round trip). The job must use another kernel name.

### Whole house result (1 Nov)
- Run 20261031-1528 (namma-house-train): one model of the house's main camera piece with the run 4 recipe, no errors, 5 h 20 min.
  Held-out exposure-fair 27.62 dB / SSIM 0.932 / LPIPS 0.146 (run 4: 29.22 / 0.934 / 0.202). Details: final/NOTES.md.
- Clean-up check without photos: `final/model_compare.py` (fidelity job, FIDELITY.json `compare`). Cleaned = trained, renders identical.
- Tour v2 (viewer 1.41, current UI, cleaned model, floor plan redrawn): PUBLISH.json run 20261031-1528, link in
  `20261031-1528/tour_v2_url.txt` (private dataset only).
- Bug fixed 31 Oct: tour_publish 'head' emptied index.js (`open(f,'w').write(patch(open(f).read()))` truncates before reading);
  the live hotel tour showed a white screen for ~40 min. Now read first, size-checked, and restored from history if empty.
- 1 Nov: house spots 3-5 sat ~1 m off the walk (plan() smoothed the path over len/60 = 16 frames); spots now use the exact
  filmed pose, walk smoothing is capped at 6 frames, and `make_tour.respot` (PUBLISH.json "respot") fixes a built tour from its
  camera solve alone. All 6 house spots checked by eye in site_look/20261101-0141 (30 s per spot: software WebGL fly-overs are slow).
  Open: walk mode assumes one floor; this piece of the walk starts upstairs (camera ~3.7 m) and goes down the stairs.

## Automatic checks (1 Nov; owner: "the pipeline should solve problems without you coming to find them")
Every problem found by hand on the hotel and house tours is now checked (and fixed where possible) by the pipeline itself:
| What | Where | Rule |
|---|---|---|
| Walk collision | `run.py` | the mesh comes from the full model's depth (`mesh_tsdf.py`), on the finest grid (512, 384 or 256 voxels) whose predicted time fits what is left (`budget.mesh_minutes`: 35-70 min at 411 frames and 512 voxels, runs 4 and 5), with a time limit of 2.5 x that; if `OBJECTS=1`, the object layer's 25 min are held back first; with no room for a mesh the tour walks on the room box. (The 2DGS `geo` model beside `full` and `MESH_ONLY=1` were reverted on 1 Nov, commit b40e616, and are not in the code.) |
| Clean-up | `gh_run.py` tour step | `final/model_compare.py` cleaned vs trained (12 held-out + 9 off-path views): the cleaned model ships only if >= 40 dB and < 0.1 % pixels changed everywhere |
| Spots | `make_tour.plan` / `respot` | exact filmed poses; each spot is the frame near its place that sees farthest and is sharp (`pick_spots`); horizontal field of view (the viewer's fov is horizontal on landscape screens; vertical gave a 1.5x zoom). Every page update runs `respot` (refuses if cameras do not match) |
| Publish safety | `tour_publish.py` | index.js size guard + restore; before uploading, the live state is remembered (`publish_state.json`) |
| Live check | `scripts/site_look/look.py` ASSERT=1 (tour-publish and every new run) | loads, no script errors, index.js > 1 MB, collision.glb > 100 kB, every spot's view matches its real photo (correlation over the shared field of view >= 0.6; calibrated: good 0.78-0.99, broken -0.02-0.39), walk mode at every spot not blurred (>= 0.5 of the spot view's sharpness; broken 0.32-0.38, good >= 0.71) |
| Roll back | `tour_publish.py --verify` | live check failed -> the previous version of that link goes back up (or a new link is taken down) and the job fails with the reasons |


## Session time budget (16 Nov; merged into the production branch on 17 Nov with everything below, on the owner's word)
Merged with it: places / routes / AI find in the tour, `OBJECTS=1` in the `best` and `home` presets, the live-coverage recorder
in the app (its smeared-edge fix is built but not yet tried on a phone), the mesh time rule (not yet re-run on Kaggle) and the
photo-spot rule (not yet run on a real video).
Kaggle stops a session at 12 h. `final/budget.py` gives every stage of `v3/run.py` a share of that and writes what it chose to
`budget.json` (also on HF). Checked without a GPU by `pytest -q --confcutdir=tests/v3 tests/v3` (replays runs 4, 6 and the house).
| What | Where | Rule |
|---|---|---|
| Deadline | `budget.Clock` | everything done by `DEADLINE_H` (11.25 h); training must end 35 min before that (QA, copies, 20 min of mesh) |
| Frames | `frames.from_video_smart` | one decode pass keeps 4x the wanted frames as candidates with their sharpness and picture motion; half of the frames follow the motion, half the time (turns get more, pauses fewer); paused seconds do not count as walking; a frame far blurrier than its neighbours is left out. `FRAME_PICK=time` = the old equal time windows; any failure falls back to them |
| Frame cap | `budget.sfm_max_frames` | `SFM_MAX` (1,000) or what the camera solve is predicted to finish in a quarter of the time left: `4 + 3.7e-5 n^2` minutes (200 -> 5, 600 -> 15, 3,470 -> 456 measured) |
| Camera solve | `run.py solve()` | time limit (2.2x the prediction + 15 min). No model in time -> 60 % of the frames, once. Broke apart (< 85 % registered or > 1 model) and time allows -> unused candidates around the lost frames are added and it is solved again; kept only if more frames register |
| Inputs | `run.py` | frames + cameras go to `/kaggle/working/images` + `sparse/0` right after the solve (the layout `REUSE` reads), not after training |
| Recipe | `budget.fit` | run 4's recipe if the dry run says it fits; else the first rung that does: 70 then 60 steps per view, then 1280 / 1080 / 960 px, then every 2nd / 3rd / 4th frame, last the 7k preview recipe. A changed size is dry-run again. Never NO-GO, never more than run 4 (run 6 and the 3M-splat test showed no gain) |
| Trainer | `budget_patch.py` | `NM_DEADLINE`: once past it the trainer saves, writes the .ply, evaluates and stops. A checkpoint about every 20 min; each becomes `snapshot/<model>.splat` on HF (older checkpoints deleted). A trainer still running 10 min past the deadline is stopped and its model built from the last checkpoint (`budget.ckpt_to_ply`) |
| Splat refresh | `run.py start()` | `--strategy.refine-stop-iter` = 25/30 of the steps on runs over 30k steps (removed by the 1 Nov revert; back) |
| Second T4 | `run.py` | trains the 7k preview beside `full`. `CHALLENGER=<kind>` (off by default) trains one alternative after it; it replaces `full` only if it is 0.2 dB better (exposure-fair) with LPIPS not worse |
| Test runs | `run.py` | `NAMMA_REF=<branch>` makes the Kaggle job clone that branch instead of the production one |
Kaggle test 1 (16 Nov, GitHub run 43771334616, kernel `namma-budget-test`, code from this branch): the hotel-room video (7,398
frames, 60 fps) -> 150 frames by motion in 4.2 min (616 candidates; blurry stretches reported at 24, 28, 63-66 and 69-70 s) ->
cameras 150/150 in one model, 0.97 px, 4.6 min (predicted 4.8) -> a 30k-step model against a 1.15 h deadline: snapshots at steps
6,000 and 12,000, `NM_DEADLINE reached at step 15960 of 30000: saving and stopping`, trainer exit 0, QA ran (27.35 dB exposure-
fair, 1M splats), tour built and published; job done at 0.58 h. Two faults it showed, both fixed: the mesh was skipped for one
minute (34 left of 35 asked, though QA was already done), and nothing was sent to HF while the job ran because `kaggle:` sources
never set the upload up (so the snapshots stayed in the job's output). Sending to HF from Kaggle still needs the Kaggle secret
HF_TOKEN on that kernel.

Kaggle test 2 (16 Nov, GitHub run 43776362477, results `20261115-2345`, same kernel): run 4's inputs (dl3dv 389a460c, images_2,
420 frames, 1440 px) through the sized path with `OBJECTS=1`. Cameras 411/411, 10.5 min (predicted 10.3). Dry run 0.1663 s/step
-> PLAN `run 4 recipe`, 30,012 steps, predicted 1.53 h; trained in 92.1 min (1.535 h). Preview (7k, second T4) done at 0.56 h.
Snapshots at steps 7,216 / 14,432 / 21,648. **Held-out 29.24 dB exposure-fair / SSIM 0.930 / LPIPS 0.211 (run 4: 29.22 / 0.934 /
0.202)**, 1.5M splats, needles 13.7 % (run 4: 12.7 %; `pass` is false for both, it asks for under 10 %). Object layer: 15
objects, region index 577 regions of 646 masks in 40 frames, 7.8 min with installs. Job done at 2.33 h; tour built with the
index and published (first Space full -> `namma-tour-2`; link in the private dataset, `tour_url.txt`).
One fault, fixed, not yet re-run on Kaggle: the mesh was killed by its fixed 20-minute limit with 9.4 h left (the same mesh took
35 min in run 4 and 70 min in run 5), so this tour walks on the room box. The limit now follows the measured time (table above).
Still open: `Kaggle secret HF_TOKEN not available` on this kernel, so nothing was sent to HF while the job ran.
The region index measured for the first time (`ai_find.search`, full-precision CLIP text, this run's index): found suitcase,
lamp, bed, couch, picture frame, air conditioner, pillow, curtain, door, window, table, fridge, toilet (the photos behind
toilet, fridge, bed, lamp, couch and door were looked at: all there); missed television and coat (the nearest region was the
right one both times, but only one frame agreed); refused giraffe, swimming pool, bicycle. Not measured: the page's quantized
text model on this index. The object layer itself named two floor lamps "couch" (Qwen); the search still finds them as lamps.
Not yet measured on Kaggle: the motion-aware frame choice against the time windows on the same room (quality), the 960 / 1080 /
1280 px rungs (speed is scaled from one pair of runs, then re-measured by the second dry run).

## Places, routes and AI find in the tour (16 Nov, branch `claude/smart-budget-poi`)
Requirement: an admin adds places (POIs) in 3D with spatial indexing; visitors search them, get a walkable route and are told
when they arrive; an AI finds any named thing in the 3D space and marks it.
| What | Where | How |
|---|---|---|
| Walkable grid | `final/navgrid.py` -> `nav.json` (built by `make_tour.build`, rebuilt by `tour_publish` on `collision` / `head`) | the tour's `collision.glb` on 10 cm cells: clearance measured from the local floor, 25 cm body radius, the filmed path always walkable, only the part joined to it. One level per cell (overlapping floors are not handled) |
| Places | `pois.json` in the tour folder; code `final/poi_core.js` + `final/poi_overlay.js` (inlined into the page by `make_tour._places_js`) | each place: name, category, note, position in room metres, the walkable spot beside it, Morton cell key, source (admin / ai). In the page a Morton-keyed 3D hash grid answers nearest / within radius / tap-pick for places and object boxes |
| Admin | the tour link + `?admin=1` | tap to place (on the collision mesh), rename, move, delete; unsaved edits stay in the browser. Save: Hugging Face sign-in or a pasted write token commits `pois.json` to the Space (not yet verified against the real Space), or download the file. `tour_publish` keeps a live `pois.json` across republishes and merges `v3/pois/<run>.json` |
| Search, route, arrival | search box in the tour | places and objects by words; choosing one runs A* on the grid (8-connected, no corner cutting, keeps off walls, smoothed), draws the route in 3D and on the floor plan with the distance left; within 1 m: "You have reached your destination". "Take me there" walks it |
| Route look | `poi_core.js ribbon / chevrons / hiddenParts`, `poi_overlay.js drawBand` | a semi-transparent white band on the floor with arrow heads sliding the way to go, drawn in perspective over the 3D view; the part behind a wall (`walls.json`, else the walkable grid) is a dashed outline with hollow arrows and a "behind this wall" tag. Drawn over the picture: furniture in front of it does not cover it |
| Admin entry | pencil button in the floor-plan bar (`?admin=1`) | Places (tap to place, list, edit) and Collision: the view of what walk mode bumps into (on for the admin, off for visitors as since 1 Nov) and a button to the collision editor (`../editor/`, `v3/collision_editor.html`: works on the published Space only, it signs in with Hugging Face). After an edit there `nav.json` is not rebuilt until the tour is republished with `collision` |
| AI find, in the page | `final/ai_find.py region_index` -> `regions.json` + `regions.f16`; `poi_core.js aiSearch` | every SAM mask of ~40 frames as a CLIP embedding + its place in the room + its score against generic words. The page embeds the typed words with CLIP's text half (transformers.js, ~65 MB once) and marks a place only when the words beat the generic words on regions of two different frames within 40 cm. Row "Find ... with AI" in the search box |
| AI find, agent | `final/ai_find.py` as a script, run by `final/objects_job.py` when `v3/OBJECTS.json` has `"find": ["fire extinguisher", ...]` | Qwen2.5-VL plans (names to look for) -> CLIP ranks frames -> Grounding DINO boxes -> Qwen confirms each crop -> rendered depth gives the place -> two frames must agree; renamed and retried once; every step in the trace. Output `pois_ai.json` (shown in the tour as places "found by AI") |
| In every run | `v3/run.py`, `OBJECTS=1` (presets best, home) | after training, with 40 min left: the object layer + the region index (time-limited, never fails the run) |
Trial publish (16 Nov, GitHub run 43768617135, from this branch): the house tour with all of the above as a NEW link, read from
`20261031-1528/tour_v2`, kept as `20261031-1528/tour_poi`, link in `20261031-1528/tour_poi_url.txt` (private dataset). The first
Space was full, so it is on `anasrazy/namma-tour-2`, with its own copy of the collision editor (which now takes `?run`, `?folder`,
`?dst`; the admin panel's button passes them). Live check: ok, no script errors, all 6 spots match (0.84-0.99). `tour_v2` and the
stable link were not written. Not checked on the live link: saving places with the Hugging Face sign-in, the collision editor.
Measured: 51 Python tests (`pytest -q --confcutdir=tests/v3 tests/v3`) and 11 JS tests (`node tests/browser/poi_e2e.mjs`), incl. the page's
search against the Python reference. Checked in a browser on a local copy of the house tour: pins, route, arrival, admin edits.
On six real photos of that tour (240 px thumbnails, CLIP ViT-B/32): 5 of 6 present things found at the right spot (sofa,
kitchen, fridge, dining table, tripod; the television missed); of 4 absent things 3 refused (giraffe, pool, toilet), 1 wrongly
found (bed, on a sofa). SAM / Qwen ran in Kaggle test 2 (above): 13 of 15 things found and 3 of 3 absent ones refused at the 0.03 margin. Not run yet: Grounding DINO (the Kaggle agent).

## Smeared edges in a video (16 Nov)
The owner's first scan uploaded from the live-coverage recorder (inbox job `20261116-132659-2f21`, 349 MB) had the top and
bottom eighth of every frame smeared. Cause: `ArRig.encode` drew ARCore's CPU image corners (a 4:3 image) onto the 16:9 video,
so the picture was squeezed to 3/4 of its height and the texture's edge rows repeated above and below. Fixed in the app
(`core/TexQuad.whole`: the whole camera texture, same orientation; not yet tried on the phone, it was not attached).
For videos already recorded: `frames.find_bands(video)` (called by `run.py` before any frame is read, `FIX_BANDS=0` turns it
off) looks at 16 frames for rows that only repeat the edge row (row-to-row change under 0.3 x the change along the row; real
picture rows are 0.4 or more, measured), needs most frames to agree on the same width (at least 3 % of the picture), then
every reader cuts the bands off and shrinks the other axis by the squeeze factor (3/4 here), so shapes are right again:
1920x1080 with bands -> 1440x806. Checked: the bug simulated on run 4's frames through HEVC is found (134 px, 0.75) and the
restored frames match the originals at 40-42 dB; 5 real videos and 40 sets of clean frames give no bands. Not yet run on the
owner's own video (no access to it from here): the first job with it shows `smeared edges in the video: ...` in its log and
`bands` in `budget.json`.
That inbox job itself: the right video was used (349 MB = 332 MiB), but its Kaggle job `namma-job` was cancelled while still
queued (`cancel_acknowledged` one minute after `queued`; GitHub run 43877951428), so the job is `failed` and nothing trained.
**Retried on 16 Nov with the owner's go-ahead (GitHub run 43905920363, trigger file with `"retry": true`): done.** The repair
fired on the real video: bands top 134 / bottom 133 px, each frame cut to `[0, 137, 1920, 807]` and resized to 1440x808.
924 of 934 frames registered in one model at 1.01 px reprojection error with a single focal length (a still-squeezed picture
would not fit one), 67,549 steps, 1.5M splats, 30.59 dB exposure-fair PSNR, SSIM 0.951, QA pass, mesh built (61 min), 5.8 h
on Kaggle, tour published to `namma-tour-2`. Looked at in the tour: no bands, round knobs are round, panel labels readable.
One of the six photo spots ("Spot 2") faces a bare wall; fixed for the next tour on the dev branch (`make_tour.spot_frames`: a spot with under half the
detail of a typical frame moves to the most detailed frame within a third of the spacing; `plan.json` keeps the chosen frames
for `respot`). Not yet run on a real video, and the published tour still has the old spot. The trainer's exit code was 1 (gsplat's end-of-run camera-path video
crashed in `traj.py` `splprep`, after the model and metrics were saved); harmless here, same as the run still finishing.

## App: live coverage while recording (16 Nov, same branch; `app/android`)
"Record with live coverage (beta)" (`ScanActivity`): ARCore tracks the phone and measures depth; scanned surfaces are shown under a
blue plastic-like film that follows the real objects (violet = seen from one direction, deep blue = three or more), with a bright
edge where the scan ends; a top-down map, a coverage figure and a hint to the nearest thin area. After STOP: the usual video
check + the coverage line, then name and upload; `meta.json` gets `camera.mode: "ar"`, the coverage numbers and the camera track.
- `core/Coverage.kt`: sparse voxel map (one open-addressing table), 24 viewing-direction bits per voxel, voxel size doubles when
  full; `levels()` = per pixel of a depth image the coverage of the surface behind it. 11 unit tests (`CoverageTest`).
- `capture/ArRig.kt`: ARCore owns the camera; the video is encoded from ARCore's camera texture (1080p HEVC). Shared-camera
  mode with a MediaRecorder stream was refused by the test phone ("Error configuring streams (-38)").
- `capture/CoverageGl.kt`: the film shader (surface from the depth image, lit, 10 cm grid in room coordinates).
- Costs against the normal recorder: main lens (not the ultra-wide), 1080p (not 4K), automatic exposure.
- Test builds: `gradle -p app/android :capture:assembleDebug` installs as `namma.capture.dev` beside the released app;
  `adb shell am start -n namma.capture.dev/namma.capture.ScanActivity [--ez demo true]`.
- Checked on a Nothing A059 (Android 16): demo room; AR session with depth; REC -> film -> STOP -> video check; the recorded file
  (1920x1080 HEVC, 30 fps, upright, no overlay in it); 27-28 fps with the film. Not checked: a whole-room walk, upload from this
  screen, a phone without the Depth API, other phones.
- Also fixed: the recorder's text and `meta.json` now say what stabilisation really is (it has been ON since commit 3d95ed9 while
  both said off: decide which you want, the capture guide says off); Android 15+ insets; `quality_samples.columns` matches the rows.


## Floor plan: a closed outline (17 Nov, branch `claude/smart-budget-poi`)
Owner, on the switch room (app job `20261116-132659-2f21`, run `20261116-2207`): "this room is nearly rectangular but our model
is making the floor plan weirdly", fix it without retraining. Cause: `walls2d` ran a line detector on the splats between 55 and
92 % of the room height. In that room the band is full of cable trays, every tray became a wall, and nothing made the pieces a
room (12 loose pieces, some crossing). The same `walls.json` feeds walk collision, the route grid and "behind a wall" on the
route, so the wrong walls also blocked walking.
New `make_tour.walls_cells` (replaces `walls2d`; nothing else is retrained or rebuilt):
- wall = a 5 cm cell where at least 5 of 8 height slices (0.3 m to 0.9 x height) hold splats and one of the top two does.
  Measured on that room's published splat: the four walls show as lines with 3.4-5.4 m of such cells, trays and lamps none.
- direction = the turn at which those cells pile into the fewest rows and columns (the Hough direction gave 30 deg for a room
  turned 4.75 deg).
- inside = flood fill from the filmed walk (the tour's `settings.json` track, this storey only) over seen floor, stopped by walls.
- wall lines along both axes cut the plan into rectangles; the outline is the border of the inside ones: closed and
  right-angled by construction. From the edge of the seen floor a side goes on to the strongest wall line within 1 m (panel
  fronts 2.1 m of evidence, the wall behind them 5.4 m; "outermost line" was tried and was 15 cm too far: the window's bars).
- a side with no wall behind it (never filmed) is `open`: drawn dashed, still stops the walk; a line between two inside
  rectangles is a wall only with seen floor on both sides (a row of tall panels is furniture); the walk cuts a 0.9 m door
  into any wall it crosses, so a wall never stands where the recording walked.
- too little to go on, or an outline that loses the walk: one rectangle; under 1000 splats: the room box. The raw line pieces
  are never published.
`walls.json` gains `open`, `outline`, `yaw`, `source: cells`. `collision()` with an outline uses a floor slab + the plan's
sides instead of `room_collision.glb`'s four SfM-box walls. `tour_publish.py floorplan` now also redoes collision and the
route grid. The page draws open sides dashed and tests "inside the room" against the outline.
Results: switch room 4 walls, 4 corners, 5.60 x 3.40 m, turned -4.75 deg (was 12 pieces); the house (`20261031-1528`,
measured on its published splat only, its tour was not republished) keeps its outline with 3 inner walls and 5 open sides.
The switch-room tour was updated in place (same link; run 44065374818: floor plan, collision, route grid, current page code).
Tests: `tests/v3/test_walls.py` (rectangle with trays and panels, turned rooms, L shape, two rooms with a door, a side never
filmed, things outside a window, collision from the outline).
`scripts/ar/tour_cloud.py` reads a published `scene.compressed.ply` back into room metres with numpy only; this is how the
plans above were checked without the private data.
Not done: the picture inside the outline is filled from the nearest splat, which looks blocky where the floor was not seen.

## On-site AR with DRS-VPT (17 Nov, same branch; test only)
Owner: "implement AR using github.com/ori-drs/drs-vpt for this particular model; if AR is accurate we use it for all models
from the mobile app"; later: nothing may be downloaded to the laptop (no disk space). DRS-VPT (Oxford, ECCV 2026) takes one
picture and a point cloud in metres and returns the camera pose; code Apache 2.0, **weights CC BY-NC 4.0 (non-commercial)**:
fine for the competition test, not for a paid product.
Built (nothing of it has run on a phone):
- `.github/workflows/ar-check.yml` + `scripts/ar/check_drsvpt.py`: the accuracy check on a GitHub CPU runner (push
  `colab/real_scenes/v3/ARCHECK.json`). Pictures with a known camera: the scan drawn from the exact pose and lens of 16 filmed
  frames (the frames themselves are not kept after a job) and the six real 240 px spot thumbnails. Maps: the published splat's
  centres and the mesh. Report: private `<run>/ar_check/report.json`; numbers in the log.
- `colab/real_scenes/final/ar_core.js`: the join between the phone's AR world and the scan (one turn, one shift, one scale)
  from pictures the server located; answers that would tilt the room are thrown out, the rest by agreement; scale held at 1
  until the answers span 2.5 m. `tests/browser/ar_core_test.mjs`.
- `ar_page.html` -> `ar.html` beside `index.html` (written by `build` and by a page update): Android Chrome AR with camera
  access; draws the room outline, place posts and names, the route band with arrows, arrival within 1 m; status line with the
  agreement in cm and degrees; "Save report" sends numbers only. Opened as `ar.html#s=<server>&k=<key>`.
- `scripts/ar/serve_ar.py`: `/locate` (DRS-VPT against the tour's `ar_map.bin`, points on the room mesh written by
  `make_tour.ar_map` with the collision step; a tour without one: its splat's centres), `/report`, key header. It needs a machine with
  torch and about 8 GB of memory. **No such machine is chosen yet**: not the laptop; the choices are a free Hugging Face CPU
  Space (slow, always on) or a Kaggle GPU session with a tunnel (fast, started before going on site). The owner decides.

Measured on the switch room (ar-check runs 44065980869, 44071630168, 44080414402; CPU runner, 30-38 s per picture):
- the room's own axes (y up) are right for the model; a cloud turned z up gave 0 of 6.
- share of pictures placed within 10 cm / 5 deg, drawn views | 240 px photos: splat centres 2 cm 12 % | 0 of 6; splat centres
  1 cm incl. faint 25 % | 0 of 6; walk-collision mesh 16 % | 0 of 6; full mesh 1 cm 28 % (9 of 32) | 1 of 6 (2 of 6 within
  25 cm / 10 deg). A right answer is 2-8 cm and under 2 deg off.
- the wrong answers: about half put the camera upside down (floor taken for ceiling), most others are turned about half
  round; none is the exact half-turn twin of the true pose (tested), and they do not agree with each other.
- what the AR page would do with all 38 answers (gravity test, then agreement; phone tracking and scale taken as exact):
  full mesh: 17 upright, 12 agree, the room's corners end up 5.1 cm from where they are, and the join was within 15 cm after
  every number of pictures from the first on; walk-collision mesh: 10 upright, 7 agree, 6.3 cm. Photos alone: one usable
  answer (3.2 cm), so real photos are not proven: six thumbnails are too few and too small.
So: one picture is not trustworthy (about 1 in 4 right), the agreement of several is. On a CPU that is minutes of standing
around; the model wants a GPU. Not measured: real on-site photos at full size, the phone's own drift, the scan's guessed scale.

## Shape lock: finding the phone in the room in the browser, no server (18 Nov, same branch)
Owner: relocalisation must be real time and in the browser, no GPU; "gather what is already done by others, check what gap
they left and try something different; try by doing experiments".
What others do (survey, 18 Nov; sources in the session notes): every open method that finds a camera in a Gaussian splat
(iComMa, 6DGS, GS-CPR, SplatLoc, GSplatLoc, STDLoc, GSFeatLoc, GSVisLoc) needs a CUDA GPU and solves the full pose from one
picture, ignoring what an AR phone already knows; browser AR that is open stops at flat picture targets (MindAR, AR.js; 8th
Wall's hosted service ended Feb 2026); positioning against a scan in a browser is a cloud service (MultiSet, Niantic) or
closed (Immersal); floor-plan localisation uses trained depth networks on a GPU or an iPhone's LiDAR (PALMS: building scale,
4.7 m RMSE). Nothing found that matches a phone's own depth to a self-made scan in a browser.
What is different here: the phone already knows down, real metres and (depth API) the distance to what it looks at. Then only
a turn, a shift and a scale are unknown, and that is 2D scan matching against the scan's own mesh: `ar_shape.py` (reference,
explains the steps) = `ar_geo.js` (browser, in a Web Worker). The map is `ar_shape.bin` (256 kB, written with `ar_map.bin`).
Experiment 1 (`scripts/ar/exp_geo.py`: the switch room's real mesh and filmed walk, SIMULATED depth: 27 x 60 pixels at 5 Hz,
5 % noise, 30 % of pixels missing, 5 % wrong, 4.5 m range):
- one match after looking round for 5 s is right 70-90 %, after 10 s 100 % (30 of 30 over three runs), 5-8 cm at the room's
  corners; walking straight ahead without looking round: 50-65 % after 10 s. At 8-10 % depth noise it fails in 5 s.
- no score of a single match tells right from wrong (tested: the margin over the next-best place does not). What works:
  believe a position when three matches in a row, a second apart, agree within 15 cm: believed after 4-6 s, right in 31 of
  36 visits (12 of 12 standing and looking round), 7-11 cm off; the rest were wrong at that moment.
- scale: floor-to-ceiling seen by the phone over the scan's gives it directly, but from below the cable trays hide the
  ceiling (the scan's levels: 2.23 m trays, 2.65 m ceiling), so every pairing of levels is tried and the match decides.
- cost: 0.6 s per match in JavaScript on this laptop (5000 points, 10 deg steps, then a polish), 0.7 s in a real browser
  worker; the made-up room of `tests/v3/test_ar_shape.py` is found to 2-9 cm by the browser code, same answer as Python.
In the AR page: depth points every 6th frame (the unprojection that ran on the test phone), the last 25 s to the worker about
once a second, three agreeing matches set the join; the picture server stays optional (`#s=`). The page now starts without one.
NOT measured, and the real risk: ARCore's depth on a real phone (weak on blank white walls, which this room has), the phone's
speed (a match may take 2-4 s there), and the page itself on a phone. Experiment 2 (appearance: features baked from views of
the splat, matched on the phone with gravity known) is not started.
The way in (17 Nov evening, owner: "there is no AR button, it used to be there"): the tour page had no AR button of its own.
The one the owner remembered is the viewer's built-in button (`.sse-arMode`), which shows only on a phone with AR and floats
the scan in front of the camera; it has nothing to do with `ar.html`. `OVERLAY` now has `#nm-ar` (top right): shown when
`./ar_shape.bin` answers, opens `./ar.html` where `immersive-ar` is supported, and elsewhere says an Android phone with Chrome
is needed. On such tours the viewer's own AR button is hidden (`body.nm-has-ar`), so "AR" means one thing.

## Fast training (26 Nov, branch `claude/fast-train`, not merged)
Preset `fast` in `v3/PIPELINE.json` (default stays `best`): 300 frames for a single room, fused colour grid, half size for the
first 60 % of the steps, dense start from Depth Anything 3 Base depth, 15,000 steps, 1 M splats, mesh from 100 cameras at 384
voxels beside the object layer on the second T4. Code: `final/fast_patch.py`, `final/dense_init.py`, `final/budget.py`
(`fast_frame_cap`), `v3/run.py` (`FAST=1`), tests `tests/v3/test_fast.py`. Runs: `v3/SPEED.json` + workflow `speed` (recipes on
stored frames), `v3/FASTRUN.json` + workflow `fast` (a video end to end); both start on a push to this branch only.
Measured on the switch room: 55 min on Kaggle from video to model, mesh and objects (5.8 h before), training 17.6 min,
29.12 dB exposure-fair / SSIM 0.938 (30.59 / 0.951 before). Tables and open points: `final/NOTES.md`, "Fast training".

## Website, device quality, preset quality (27 Nov, branch `claude/fast-train`, not merged)
**Website** (owner: "a full website where people can upload their work use their own api keys ... library and public works"):
- Live: the static Space `<user>/namma` (`site/`, plain HTML / CSS / ES modules, no build step, no outside scripts). Deploy:
  workflow `site` on a push under `site/` (`scripts/site_deploy.py`): it lists the tour Spaces named in
  `site/gallery.src.json`, writes `gallery.json` (title, cover, splats, area; a run can be hidden with `"public": false`)
  and uploads the folder. The stock viewer for uploaded splat files goes to its own Space `<user>/namma-viewer`.
- No server. Sign-in is Hugging Face OAuth (PKCE) in the page; each person's data is in their own account: private datasets
  `namma-inbox` (video parts, the app's format) and `namma-v3-out` (results + `library.json`), public Space `namma-tour`.
  Their Kaggle key stays in the browser and goes only to Kaggle. The page pushes a private Kaggle notebook
  (`site/js/api/boot.js`) that runs `v3/run.py` with `SITE_JOB=1`; `v3/site_tail.py` builds and publishes the tour there.
  Contract and protocols: `site/api.md`.
- Proven: the pages, the gallery of the owner's 15 tours, the sign-in redirect to Hugging Face, the viewer Space opening a
  splat file. NOT yet proven with real accounts: sign-in back to the site, video upload from the browser, the Kaggle start
  from a page, the in-Kaggle tour build (Node 22 there), gallery submissions (pull requests on `<user>/namma-gallery`).
- Limits said on the site: link-only tours are not private (a public Space's folders can be listed); the person's 8-hour
  sign-in token is placed in their own private Kaggle notebook (Kaggle has no way to set secrets from outside).
**Tour page**: see NOTES "The tour page lowered the picture for everyone". Trials are started by hand:
`gh workflow run "tour publish" --ref claude/fast-train` with this branch's `v3/PUBLISH.json` (`from` / `dst` / `url_name`
= a copy under its own link).
**Preset `quality`**: `PIPELINE.json`; first run = `FASTRUN.json` n 2. Numbers in NOTES "Preset quality".


## Your own tour link, help cards and the assistant (28 Nov, `SuryanshSinha2801/NAMMA` main)
This repo (`SuryanshSinha2801/NAMMA`, main) is the main repo now. It has everything from Anas's branches up to
`claude/fast-train` (merged 28 Nov), plus the work below. Measured results: `colab/real_scenes/final/NOTES.md` (28 Nov).

**Links (Hugging Face account `jarvis2801`)**
- Tour (the switch room, the 27 Nov build `20261127-1605-ec4a3a769690788628f7` since 29 Nov: cleaner ceiling and floor than the
  16 Nov one, see NOTES.md 29 Nov; newest page code): https://jarvis2801-namma-tour.static.hf.space/ To change build: run
  `deploy-tour.yml` with another `folder` (16 Nov was `20261116-2207-1870a44c643c7a1c193e`).
  (`?admin=1` to add places and help points, saved for every visitor)
- Walking demo in the Three.js viewer (`viewer/`): https://jarvis2801-namma-viewer-demo.static.hf.space/
- Assistant relay (Cloudflare Worker): https://namma-agent.suryanshsinha28.workers.dev (`/health` shows today's use)

**Workflows (all manual: Actions -> the workflow -> Run workflow)**
| workflow | does |
|---|---|
| `deploy-tour.yml` | copies a published tour folder from a public Space to your Space and renews its page code (`scripts/copy_tour.py`); writes `agent.json` (assistant on); keeps the Space's own `pois.json` |
| `deploy-viewer-demo.yml` | builds `viewer/` (walk demo) with a scene from the repo, uploads it to a static Space |
| `deploy-agent.yml` | tests and deploys the relay (`agent_worker/`) to Cloudflare, stores the Gemini key as its secret, checks it live |
| `gemini-check.yml` | lists the Gemini models the key can use and times one tiny request each (uses a few free requests) |

**Secrets (repo Settings -> Secrets and variables -> Actions)**: `HF_TOKEN` (Hugging Face write), `GEMINI_API_KEY` (free tier),
`CLOUDFLARE_API_TOKEN` ("Edit Cloudflare Workers"), `CLOUDFLARE_ACCOUNT_ID`. Never in git or chat.

**The assistant** (`colab/real_scenes/final/agent_overlay.js`, in every tour page; on only where the tour has `agent.json`)
- "Ask NAMMA" panel and an "Ask NAMMA: ..." row in search. Answers in the visitor's language (picker: auto + 10 Indian
  languages and English). Each question carries a picture of the current view (the first also the spot photos), so it answers
  about anything visible. Tools: go to a place (route), show a spot, open a help card, pin a thing it sees.
- Voice: the browser's speech recognition (Chrome/Android: Google's) and the device's voices; free, no key. Firefox sends
  the recording to Gemini. No ElevenLabs.
- Relay (`agent_worker/`, Cloudflare free plan): holds the key; tour pages only; hard daily cap `PER_DAY` = 200 Gemini calls
  for everyone (Durable Object `Limiter`), `PER_MINUTE` = 10 per visitor; Google is called from a Durable Object pinned to
  eastern North America (`GeminiCaller`, `LOCATION_HINT`), because Google refuses the free API from some Cloudflare places.
  Model order `GEMINI_MODEL` = gemini-3.5-flash-lite, gemini-flash-lite-latest, gemini-3.8-flash; a busy model is tried once
  more, then the others; every hop has a time limit. Change the cap or models in `agent_worker/wrangler.toml`, then run
  `deploy-agent.yml`. Tests: `node --test tests/browser/agent_worker.test.mjs` (7).
- Hugging Face Docker Spaces need PRO now (402), so the relay is not on Hugging Face.

**Performance (29 Nov)**: the tour carries a 40 % model and a 25 % lite one; phones and weak devices get lite, the Auto governor
lowers resolution and then switches to lite on slow devices. Measure with `scripts/site_look/fps_bench.py` (NOTES.md, 29 Nov).
deploy-tour.yml inputs `thin` (40) and `lite` (25) control the sizes.

**Not done / next**
1. Feature "fix a bad spot with a photo" (owner's task 4): needs the owner's photo of the bad spot and a training job
   (localise the photo against the run, retrain that area with the photo weighted up). Not started.
2. Try the microphone on a phone (laptop Chrome works).
3. `NAMMA Panorama to 3D` is turned off on this repo (28 Nov, owner's word): every timed run failed because it polls Anas's
   private inbox datasets with this repo's token (403). To use it here: give it its own inbox datasets and a Kaggle token
   (NOTES.md, 28 Nov), then Actions -> NAMMA Panorama to 3D -> Enable workflow.
4. Anas's fork does not have this work: pull `SuryanshSinha2801/NAMMA` main before new work there, or the search code will
   conflict again.

## Capture app, 15 Dec (1.0.22)
Takes are saved as a row of files in `Movies/NAMMA/<date_time>/` and never deleted by the app; LOCK = 1/100 s + colour + focus; focus can be
unlocked, tapped, locked and undone while filming, in both recorders (`Lens.kt`, shared by `CameraRig.kt` and `ArRig.kt`). Jobs go to
`round3/finale` with preset `final` (`v3/PIPELINE.json`). Signed build: `android-app.yml` with `quick=true`. What is and is not tested on
a phone: last section of `docs/ROUND3_LOG.md` for 15 Dec.

## Interface v2, button feedback, admin pages (14-15 Dec, Suryansh)
Live on the cinematic-focus copy `tour_r3fx` and on the collision editor of the second tour Space. Off switch: Settings > Button animations. The code
(`final/ui_skin.css`, `final/ui_skin.js`, `scripts/tour_skin.py`) is on `SuryanshSinha2801/NAMMA` `main`, **not in this repo yet**: publishing over those two pages from here
removes it. Where it is, what is tested and how to undo it: last section of `docs/ROUND3_LOG.md`.
