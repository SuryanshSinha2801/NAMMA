# Findings that must not be lost (newest first)

## 2026-10-25 (3): gsplat opacity reset never runs (confirmed in gsplat 1.5.3 source; found by the Mac session)
`DefaultStrategy.step_post_backward`: `if step % self.reset_every == 0 & step > 0:` is always False (`&` binds before `==`), so
the 3DGS opacity reset that clears floaters never happens. Every gsplat fit so far ran without it: a strong candidate for the
held-out fog. `train_splat.py` now resets opacities to 0.01 every 3000 steps while densifying. Training cap raised to 30 min for
the 600-view variants (the only capped run so far was A at step 10028; S1/D/V1 finished 15000 steps in 470-520 s).
Sanity check still worth one run: Nerfstudio splatfacto on the same SfM cameras (`scripts/ns_env.sh`), lobby gave 25-27 dB.

## 2026-10-25 (2): V1/V2 run
- SfM again 195/200, 1.14 px. DA3/SfM per-frame scale spread 47%.
- V1 (SfM cameras, no refinement): held-out 18.79 dB raw, SSIM 0.780, 841k splats. Owner-visible held-out renders are FOG: fan,
  window, door gone. PSNR on white-wall rooms hides this; always look at the held-out images.
- V2 (2M MCMC + SH3, fixed lr/opacity): 12.55 dB, train 16.0. Still broken. Found: we ran densify/relocate BEFORE the optimizer
  step; gsplat's trainer does it after. Fixed. MCMC paused until a plain fit is right.
- Floor up from mean image-up: biased by camera pitch when walking mostly one way (synthetic: 25 deg). Now from the camera x axes
  (always horizontal for a phone without roll): 0.4 deg in the same test.
- Next: 600 frames (SfM on all, DA3 on every 3rd), W1 vs W2 (stronger depth anchor), step-0 and final renders + splat stats.

## 2026-10-25: SfM cameras run (200 frames, Kaggle T4, 69 min)
- hloc SuperPoint+LightGlue (sequential 10 + NetVLAD 15 pairs): **195/200 registered, 8425 points, reprojection error 1.07 px**.
- Chunked DA3 depth scale wandered **32.8% between frames** (std of log DA3/SfM ratio): DA3 alone cannot give consistent geometry
  for a long walk; use it only for dense depth after per-frame alignment to SfM (`sfm_align.py`).
- Held-out (frames 3,11,19,..., 25 views) with camera refinement on, after aligning held-out cameras:
  SfM cameras 22.12 dB / SSIM 0.841 (722k splats); DA3 cameras 22.42 / 0.836 (645k). Raw cameras: 17.1 dB for both.
  -> camera refinement co-drifts with the scene (moved even SfM cameras ~10 cm / 2.8 deg). Turned off for SfM cameras.
- 2M MCMC + SH3 variant: 15.3 dB (train 16.3), clearly broken training, NOT evidence against more splats. Suspected cause: means
  learning rate scaled by point-cloud extent (~3x the camera extent) + init opacity 0.5. Fixed (camera extent, opacity 0.1).
- Floor "up" from surface normals was 25 deg off (SfM run) and 88 deg off on a synthetic room (it picked a wall): walkable area
  collapsed to 0.1-0.5 m2. Now taken from the upright phone cameras; synthetic walkable 4.5 -> 14.0 m2, robust to a 25 deg tilt.

## 2026-10-24: the SDXL-filled panorama invents the room (owner-verified)
`matrix3d/kaggle/run.py` builds `pano_img.jpg` from 22 Depth Anything 3 frames; ~55% of the sphere is unseen and SDXL inpaints it.
The owner (who was in the room) says the result shows a **yellow door that does not exist** and a **vent that is really a fan**; it does
not match the video. Earlier notes calling its contents "real" were reported, never verified. Treat that panorama as hallucinated.
- Do NOT feed it to Matrix-3D / Wan: the video model spreads the invention to the whole walk-through.
- Rule from the owner: generation may only fill gaps, never replace what was filmed, and must stay identifiable as generated.
- Safer order: (1) best splat from real frames (`final/run.py`, A/B with held-out PSNR), (2) find holes by rendering off-path views,
  (3) repair renders with a model that edits the render (Difix3D+) instead of inventing a whole panorama, (4) keep a per-pixel/
  per-Gaussian "generated" flag so the viewer can show what was not filmed.
- If a panorama is still wanted: render it from the 200-frame cloud only, leave the unseen pixels as an explicit mask, and have a human
  check it against the video before it goes into any generator.

## Measured so far (real video, 3:45, 4K, Kaggle T4)
- DA3 chunked (8 views, 3 shared, Sim3 merge): all frames placed; 60-frame splat looked better than the point cloud but blurry and broken
  (owner screenshot). Train-view PSNR 25.1 dB (training views, not a quality claim). A/B with 200 frames + camera correction + depth anchor
  is the next measurement (held-out PSNR/SSIM printed by `train_splat.py`).

## 2026-10-25: verified-camera list
- From the all-frame real-pixel check (median 34.3 dB): keep frames whose rebuild is >= 20 dB -> `good_frames.json`, 507/596.
  Dropped stretches 60-63, 89-108, 323-330, 444-447, 526-549 (corridor look-alikes linked by NetVLAD).
- Walk-order-only SfM (`namma-resfm`) was worse: 372/600 registered in 5 models, then OOM in sfm_align (lazy npz reads, fixed).
  So: keep the original SfM, drop the bad cameras. `ibr.py/ibr_check.py --keep`, training via env `KEEP_FRAMES`.
- The list is only valid for the current namma-prep cameras; re-run ibr_check if prep is re-run.
- Run 2 (507 kept): held-out real-pixel rebuild 27.0 -> **30.4 dB, SSIM 0.90**; camera-check median 34.9 dB. But 28 kept frames
  now fail (64-100, 274-294, 318-332, 439-443, 525-552): a misplaced stretch rebuilds itself fine and hides until its worst
  frames go. Frame 75 still shows a door where the photo has the window.
- Bug fixed in ibr.warp: np.round (half-to-even) left every other pixel empty when warped positions were near integers
  (synthetic test: coverage 0.30 -> 1.0). Real runs were less affected, but off-path renders had speckle from it.
- New `ibr_check --prune`: cut the walk where the camera jumps (step > 6x median and > 10 cm), drop short pieces whole, then
  drop < 20 dB and re-score the frames that used them, until clean. Synthetic test with 8 planted misplaced frames: drops exactly those 8.
- Run 3 (`--prune 6` from all 596): walk cut at 36 camera jumps; 319 frames kept, none below 20 dB, median 35.5 dB;
  held-out **30.7 dB / SSIM 0.91**, off-path 30 cm coverage 94%. Held-out images now show the right door/window everywhere.
  Cost: 46% of frames dropped (start 0-51, 60-93, 217-233, 268-294, 317-332, 354-384, 439-452, 489-502, 522-558, 570-599).
  Next: re-place dropped frames against the verified cameras (hloc localisation) instead of losing them.
- `photo_viewer.py` + `photo_viewer.html`: browser walkthrough from real photos (depth mesh per verified frame, nearest frame
  drawn first, others fill only its holes via stencil, depth edges cut). Synthetic box room: at a filmed pose the view matches
  the photo (26.5-26.9 dB on a hard 8-px random texture at 2x upscale); off-pose shows holes as holes.
- Owner, viewer: photos from different angles pop up in the wrong places (left wall appears when going right). The neighbour
  check only compares frames with their own walk-neighbours, so whole passes placed wrongly relative to each other pass it.
  Camera heights of the kept groups differ by up to ~0.75 m (not plausible for a hand-held walk). New `ibr_check --cross`:
  rebuild each frame only from OTHER walk pieces; synthetic test with one piece shifted 36 cm: 13.6 dB vs ~28 dB for correct pieces.
  Viewer now uses one walk pass at a time by default (M mixes passes).
- Cross-pass check on the 319 frames: only 52-59 (28 dB) and 453-488 (26 dB) agree with other passes; the rest 11-18 dB.
  Worst views: the real photo shows the corridor door, the other passes put the window there. The global SfM merged look-alike
  places (symmetric corridor / repeated grilled windows) = the "doppelganger" problem (Doppelgangers++, CVPR 2025, arXiv 2412.05826).
- `align_passes.py`: keep each pass rigid, hypotheses from SIFT + aligned depth (RANSAC similarity) plus the current placement,
  judge each by rebuilding pass A only from pass B's photos, join along best links >= 20 dB. Synthetic: one pass off by 25 deg /
  60 cm -> back within 0.4 cm, cross-pass 13.2 -> 28.5 dB.
- namma-dense: DA3 on the 216 verified frames without depth, 215 scaled from neighbours (1 skipped), viewer 318 photos, 8 min T4.
- align_passes run 1 (103 depth frames): only 333-353 joined 125-216 (20.7 dB, identity) and its cross rebuild still looks wrong
  (bin/pillar misplaced) -> 20 dB too permissive. Bugs: links used one direction only (385-438 <- 333-353 at 27.9 dB was ignored).
  Strong pairs seen: 94-121<-52-59 29.2, 385-438<-333-353 27.9, 52-59<-234-267 27.6, 453-488<-385-438 27.5, 453-488<-125-216 25.7.
  Fixed: both directions, MIN_DB 23, spanning forest = groups (nothing dropped), viewer mixes only within a group.
- align_passes run 2 (318 depth frames): 5 groups [125-216, 333-353, 385-438, 453-488] [52-59, 94-121, 234-267] + 3 singles;
  every accepted link was the current placement (moved 0.0 m): matches between passes never produced a better placement.
  Cross check was also unfair (it mixed groups); now only within a group.
- `--bridge`: follow the video across each gap between consecutive passes (SIFT + depth + PnP, chained over the dropped frames
  that have depth). Frames seconds apart cannot be look-alike confusions. Bridges compete with matches in the same judge; a bridge
  with no visible overlap to judge is trusted (the walk is continuous). Synthetic: 60 cm error found by the bridge; a pass with
  no overlap joined within 2 cm.
- align_passes run 3: all 9 video bridges failed at their first step; groups unchanged; within-group cross check only 15 dB
  for 125-216 / 385-438 (the judge's 4 test frames near matches said 25-28: too local).
  Fixes: (1) frames are 567x1008 but depth 280x504 (different aspect): lift/PnP used one scale for both axes -> per-axis now
  (synthetic with that aspect: matches failed with the old code, bridges 7 cm off); (2) PSNR after per-channel gain matching
  for cross-pass comparisons (auto-exposure differs between passes); (3) judge also tests 4 frames spread over the whole pass;
  (4) looser bridge (ratio 0.8, 15 PnP inliers, 5 frames ahead) and it prints why a step fails.
- align_passes run 4 (aspect fix): bridges 59->94 (0.01 m), 121->125 (1.00 m, judged 38.5 dB), 316->333 (2.14 m), 353->385
  (0.04 m) worked; 216->234 (2 matches), 267->295 / 521->559 (0 PnP inliers), 488->503 (0 matches) failed; 438->453 blew up
  (4e13 m). Cross check: 94-121 9 -> 36.8 dB, frames 125-137 at 37-39 dB. But 'already placed' look-alike links still joined
  passes that disagree with the rest of the group (125-216 vs 385-438 ~16 dB).
  Run 5: bridge sanity (step <= 0.6 m, total <= 5 m), bridges tried first, every join verified against all passes already in the
  group (>= 21 dB; a bridge may join with no overlap). Synthetic: a drifted bridge rejected (19.7), the right link taken.
- align_passes run 5 (bridges first + whole-group check): cross-pass median 15.7 -> **28.2 dB**, frames < 18 dB 142 -> 27.
  Groups: [52-59, 94-121, 125-216, 453-488] (162 frames; 94-121 at 38.4, 125-145 at 34-39) and [295-316, 333-353, 385-438]
  (94 frames, joined by video bridges; 385-438 at 27.9); wrong joins rejected at 13-17 dB. Worst views: the same wall rebuilt
  smaller/farther -> scale differs between passes (bridges are rigid). Run 6: trimmed similarity ICP on every candidate (kept only
  if the whole-group check improves) and whole-group merging. Synthetic: ICP never replaces a better placement (24.3 vs 30.3 kept).
- PROOF 4 run 1 (Wan 2.1 VACE 1.3B, fp16 T4, 49 frames 832x480, 25 steps = 14 min; one pass 453-488 as source, 50 cm off the
  path): holes 18% (max 40%); honesty strip (real plain wall hidden) 35.7 dB; but in the big hole behind the pillar Wan invented a
  glass door, a screen-like object and a small figure (owner: "fake, random stuff"). Rule from now on: real pixels from every
  aligned pass first; the model fills only small gaps (thin slivers / < 0.6% patches); large unfilmed regions are never invented
  (shown 'not filmed', flagged blue); the viewer limits how far off the path one can go (sweep measures holes vs offset).
  Bug fixed: ibr.synth image cache shared across render scales (keyed by size now).
- align run 6 (ICP + group merge): group 0 = 52-59, 94-121, 125-216, 453-488 (162 frames), cross-pass median **30.8 dB**
  (453-488 28.2 -> 30.8 with ICP, scale x0.996, 20 cm); ICP made 94-121 worse (39.2 -> 32.9, not used). Other passes agree with
  group 0 only at 13-20 dB (merges rejected). Frames 172-199 of 125-216 still ~17 dB (inside one pass).
- namma-model: splats trained ONLY on group 0 (cameras that agree), dense depth with real colours, fused init cloud, floor plan,
  photo viewer (mixes all photos by default when there is one group), .splat export (to_splat.py, 32 B/splat).
- 25 Oct evening, owner's viewer data debugged here (namma_debug.zip from align6): group 0 = 162 photos, own-pass rebuild 38.3 dB,
  other-pass rebuild 31.2 dB on 146 photos; only 198-201 marginal (19-22 dB). Group 1 (385-438) disagrees inside (16.4 dB): the
  1.19 m jump at 401/403 (pieces() now also splits at camera jumps). The 'random popping' was coverage, not cameras: neighbouring
  photos drawn as floating cut-out cards with dark gaps. Fix: fused 3D points of the group (viewer_to_splat --viewer,
  cloud_<g>.bin) drawn behind the photos where no photo drew (stencil): views 30-60 cm off the path and turned 40 deg now show the
  whole room continuously. Instant splat (no training) of group 0: 1.79M splats, 57 MB, owner opened it in SuperSplat.
- **namma-model (25 Oct): first good trained model.** Group 0 (162 frames, cameras agree at ~31 dB). A (default densify, SH3,
  depth 0.05, 15k steps / 15 min): **held-out 38.1 dB, SSIM 0.957**, 900k splats, but 37.8% splats stretched > 10x (smears).
  B (MCMC 1.5M, aniso 0.1): 34.2 dB / 0.946, needles 0.1%, only 7.6k steps in 15 min, mean opacity 0.02. Earlier splats on
  disagreeing cameras: 18.8 dB (fog). The camera fix was the missing piece. Floor 21.6 m2 seen, 5.6 m2 walkable.
  Model was tilted 7.9 deg (SfM world not gravity-aligned): to_splat.py now levels with nav.json (floor at y = 0).
- PROOF 4 run 2 (all aligned passes, small gaps only): holes 10.3% at 30 cm, generated 0.8% (slivers), 9.5% shown 'not filmed'
  (nothing invented in the composite), honesty strip 37.8 dB; Wan 49 frames = 19.5 min on a T4. BUG found: sweep gave identical
  holes for one pass vs all 162 photos (2.9/7.8/13/18.5/24.1%): ibr.synth only used the 6 nearest photos, always the same pass.
  Fix (kmax): keep adding photos (any aligned pass) while they still fill holes. Reproduced on the owner's data here: holes at
  30 cm 13.1 -> 7.0%, at 50 cm 24.3 -> 13.7% (real pixels; checked visually: the dark doorway behind the pillar, not misplaced).
  Verdict: video-model filling is honest now but adds little (0.8% of pixels for 20 GPU-minutes); real coverage matters more.
- **26 Oct (night of 25th): namma-all failed, v3 planned and built.** namma-all (ARKitScenes iPad video): Depth Anything 3 ran
  out of GPU memory on landscape frames, merged 5 of 300, every later stage failed on missing depth; SfM placed 168/300 frames in
  2 models. Decision (approved plan): stop compensating with custom code; the default path is now the standard stack: frames ->
  hloc SuperPoint+LightGlue (COLMAP model, SIMPLE_RADIAL) -> gsplat's own examples/simple_trainer.py (MCMC, bilateral grid for
  auto-exposure, SfM depth loss, held-out eval every 8th frame) -> v3_qa.py (QA sheet: held-out real | model, 50 cm off the walk,
  outside, top-down; metrics.json with pass = exposure-fair held-out PSNR >= 28 dB and < 10% needles) -> levelled .splat.
  Job: colab/real_scenes/v3 (preview 7k steps on GPU 1 while the full 30k model trains on GPU 0). Trained classic (not
  antialiased) so SuperSplat shows exactly what was measured. Checked here on CPU: trainer deps import on Python 3.13 + numpy 2
  (pycolmap fork needs np.uint64(-1) patched), Parser reads hloc-style COLMAP binaries incl. SIMPLE_RADIAL undistortion, the
  trainer CLI accepts every flag, depth-loss loader works, QA renders match the real frames (stub renderer), levelled floor y = 0,
  sharpest-frame picker skips blurred frames. Not checkable here: GPU training, fused-ssim build (pure-torch shim as fallback).
- **v3 run 1 (25 Oct 22:05 IST, from GitHub Actions; DL3DV-Benchmark #44 hotel room, handheld phone, 411 frames 960x540):**
  cameras **411/411 registered, 1 model, 1.15 px reprojection error** (hloc SuperPoint+LightGlue, SIMPLE_RADIAL k1 = -0.0007),
  11 min on a T4. gsplat build reused from namma-prep (ready in 1 s), fused-ssim compiled. Training never started: Kaggle's
  preinstalled Hugging Face `datasets` package hid gsplat's examples/datasets folder (namespace package, no __init__.py)
  -> "No module named 'datasets.colmap'". Fixed (touch __init__.py; the job now imports the trainer once and installs whatever
  is missing before training). Kaggle is driven from GitHub Actions now (.github/workflows/namma-v3.yml): this container
  cannot reach kaggle.com.
- **v3 run 2 (25-26 Oct, DL3DV hotel room, 411 handheld phone frames): first genuinely photoreal model.** Cameras 411/411,
  1.15 px. Full model (gsplat simple_trainer MCMC, bilateral grid, depth loss, 30k steps, 68 min on a T4, 1.5M splats):
  **held-out 29.50 dB exposure-fair (25.71 raw), SSIM 0.945, LPIPS 0.120** on 52 held-out frames; preview (7k, 10 min) 26.76 dB.
  Checked by eye: held-out renders near-identical to the real frames, views 50 cm off the walk clean. QA-tool faults found and
  fixed (not yet re-run): needle metric counted flat discs (76%); outside/top-down shots looked into the shell of big splats that
  models the view through the window -> dollhouse crop now. Results: HF dataset anasrazy/namma-v3-out/20261025-1835.
  Conclusion: with a good handheld capture the standard stack works; the owner's own re-filmed room is next.

## 30 Oct: true colours without retraining (fixer/20261030-1837-grade)
- Retrained colour (Fixer refine v1/v2) made walls blotchy off the filmed path: colour mottling on flat walls +55 % vs clean.
- Graded = run 4 clean.ply with the images_2 -> video colour polynomial applied to the splats directly (fixer_gh grade_ply, SH
  bands via the polynomial's Jacobian), geometry untouched. Held-out vs video-coloured frames: clean 17.4 dB, refined v2 18.0,
  graded 23.6 (ssim 0.89 / 0.89 / 0.92).
- Walls: graded mottling = clean's renders colour-graded in image space (ratio 0.94-1.07 per view), i.e. no new blotches; the
  colour change only scales existing contrast. Refined v2 adds local dark smudges (visible on the bed wall).
- Tour: tour_graded_url.txt (single-file compressed PLY, loads in ~15 s in CI).

## Whole house, one model (run 20261031-1528, 31 Oct - 1 Nov)
- Inputs reused from the failed namma-house run (its main camera piece, frames 1394-3357), thinned to every 2nd frame
  (final/thin_model.py): 982 frames, all registered, 1 model, 109,906 points. No new decode or camera solve.
- Run 4 recipe (mcmc, bilateral grid, depth loss, 1440 px), 83.6 steps per training view: 71,812 steps, 1.89 M splats for
  46.6 m^2. Go/no-go dry run: 0.221 s/step, 3.8 GB -> 5.34 h predicted; real 4.7 h training (16,793 s), 4.9 h Kaggle job, 5 h 20 min on GitHub.
- Held-out (123 views): 24.15 dB / SSIM 0.928 / LPIPS 0.146; exposure-fair 27.62 dB / 0.932; needles 7.2 %.
  Run 4: 25.57 / 0.928 / 0.202; exposure-fair 29.22 / 0.934; needles 12.7 %. Same SSIM, better LPIPS and fewer needles,
  1.6 dB lower PSNR. QA pass false (27.62 < 28).
- By eye: the living room and lounge are photoreal. Weak: the staircase (treads smeared, few views), a white door/hallway
  (washed out, streaks), kitchen off-path views (smears).
- Clean-up (solidify, never-seen splats) dropped 69 % (580,850 kept of 1,889,189). Checked with final/model_compare.py
  (fidelity/20261101-0056): trained vs cleaned rendered from 40 held-out + 9 off-path cameras: >= 79 dB, 0 changed pixels.
  The dropped splats are invisible; the tour ships the cleaned model.

## Fast training (26 Nov, branch `claude/fast-train`; owner: "6 hours is too much, do it in minutes")
Switch room, same video as run 20261116-2207 (5.8 h in all, 67,549 steps, 1.5 M splats, 30.59 dB exposure-fair / SSIM 0.951).
- **Speed run 1** (kernel `namma-speed`, `v3/SPEED.json`, GitHub run 45792182511): that run's 924 frames and cameras reused,
  same 116 held-out frames for every row, cap 1 M splats. Tokens are `fast_patch.recipe` kinds.

  | row | kind | steps | train min | PSNR ef | SSIM ef | LPIPS | needles |
  |---|---|---|---|---|---|---|---|
  | t0 | fbg (808 frames) | 15000 | 24.4 | 29.38 | 0.943 | 0.136 | 14.6 % |
  | t1 | fbg+thin3 (270 frames) | 15000 | 22.7 | 29.16 | 0.942 | 0.135 | 15.3 % |
  | t2 | t1 + res0.5_0.6 | 15000 | 18.8 | 28.95 | 0.942 | 0.133 | 15.8 % |
  | t3 | t2 + dense | 15000 | 18.7 | 29.66 | 0.945 | 0.122 | 9.4 % |
  | t4 | t2 + dense | 7000 | 8.3 | 29.22 | 0.937 | 0.138 | 2.1 % |

  s/step over 700 steps: plain grid 0.205, fused grid 0.102, no grid 0.094, fused at 1 M 0.079, at half size 0.065.
  The fused grid halves the step time; the dense start (DA3-BASE, 377 k points, 0.8 min) is worth +0.7 dB and far fewer
  needles; three times the frames only +0.2 dB; the resolution schedule saves 4 min for -0.2 dB. The frame-cache check was
  too short to mean anything. Two-GPU training still fails (CUDA illegal memory access with `--packed`), not used.
- gsplat's fly-through (`render_traj`, scipy `splprep` "Invalid inputs") crashed after every training in that run, also the
  row without any fast change; model and scores are written before it. SPEED/FAST runs pass `--disable-video`. Not checked
  whether `best` runs on the production branch lose `walkthrough.mp4` the same way.
- The token's Kaggle account cannot use the stored gsplat build (`anasrazy/namma-prep`): 322 s of compiling per run. FAST
  runs compile behind the installs while the frames are read (`run.py`, `gsplat_warm.py`).
- **End-to-end run** (`v3/FASTRUN.json`, workflow `fast`, GitHub run 45807293260, results `20261126-1119`), preset `fast`
  from the video: Kaggle job 55 min (frames 2.1, cameras 21.5 against 7.5 predicted, dense start 1.3, training 19.1 with
  17.6 of pure training, mesh 2.7, object layer 9.6), tour build + publish 4 min on GitHub, 14 min waiting in Kaggle's queue
  before it. 300 frames picked, 304 of 308 registered, 266 trained on, 38 held out.
  `full` (15k steps): 29.12 dB ef / SSIM 0.938 / LPIPS 0.120 / needles 8.4 %, QA pass. `quick` (10k, second T4, 11.7 min):
  28.88 / 0.934 / 0.127 / 4.0 %. These 38 held-out frames are not the 116 of the table above.
  Against the plan's marks: training <= 20 min yes; needles < 10 % yes; video-to-tour <= 45 min no (59); PSNR >= 29.6 no;
  SSIM >= 0.94 no. Tour opened and looked at (5 of 6 spots): door, window, panels and cable trays are clean, slightly softer
  than the 5.8 h model up close; not put side by side with the old tour.
- Open: the camera stage took 21.5 min for 308 frames (the formula says 7.5); that is now the largest stage after training.
  Not merged anywhere; `best` is unchanged.

## The tour page lowered the picture for everyone; spots were zoomed (27 Nov, branch `claude/fast-train`)
Owner, after the fast tour: patches, low frame rate on small devices, wrong views at spots. Measured on the live switch-room
tour (`20261116-2207`) in Chrome on a 1512 x 862 window, device pixel ratio 2:
- **Half resolution on every device.** `make_tour.head()` wrote `quality=performance` + `performanceMode=true` into every
  visitor's browser (a 17 Nov default). The canvas was 1512 x 862; with performance mode off it is 3024 x 1724, at 85 fps on
  this laptop. So part of "the tour looks soft" was the page, not the model.
- **Spots 1.6x zoomed.** The camera had fov 43.6 with `horizontalFov` true: the frames' VERTICAL angle applied across the
  window. The frames are 71.4 deg wide (1440 px, f 1001.9). The 1 Nov fix (63e52c0) was lost in the 2DGS revert (b40e616);
  the live check compared only the part view and photo share, so it passed. `respot` could not repair walks over 420 frames
  (it tried smoothing n//60 only; plan() caps it at 6).
- Fixed: horizontal fov (`lens_fov`), `respot` accepts both smoothings and writes the one used, spot markers kept inside
  the room (`look_inside`), walk eye height 1.35 m (the filmed height, was 1.5), walker 0.35 m from walls (was 0.2), a
  search hit for a spot or a thing shows it (it started a route), walk starts on arrival (was a fixed 1.6 s), wall sight
  on the grid in cells (`poi_core.hiddenParts` passed metres).
- **Quality by device** (`head()`): low = half resolution (phones with <= 4 GB or <= 4 cores), balanced = full resolution,
  high = the same + the viewer's high level (>= 8 cores and >= 8 GB, not a phone). Auto steps down to half resolution when
  the frame rate stays under 24 fps while moving (kept for the browser session). Settings > Picture quality: Auto / Low /
  Balanced / High; `?q=low` in a link. The splat budget stays above the splat count for the single-file format (30 Oct:
  a lower budget left black patches); fewer splats on small devices needs the streamed format (trial 2 below).
- Viewer pinned to 1.42.0 in `gh_run.py` too (it was 1.37 there and 1.42 in `tour_publish.py`, so tours behaved
  differently by which script built them). 1.42 has quality levels; its performance mode is a softer, unsorted renderer
  on WebGPU, so the level goes into `quality` there and performance mode stays off (`viewer_levels`).
- Live check (`scripts/site_look/view_check.py`): a spot view's zoom (best-matching scale against its photo must be ~1.0)
  and direction are now measured; warnings until they have run on a few tours. The check draws with `?q=low`.
- Trial 1 (`PUBLISH.json` n 48, copy `tour_ux` of the fast tour, old viewer file): phone window 375 x 812 draws 750 x 1624,
  fov 71.4 on the longer side; laptop window draws at full size, Auto: high; spot 1 shows the whole door wall as its photo.
- Not fixed today: the help card still opens on every visit (owner's decision of 31 Oct), a tap still walks AND opens an
  object card, the app's own checklist still says "keep the floor out".
- **What the three screenshots were**: floor blob = floor never filmed (`CAPTURE_GUIDE.md` said keep it out of the frame:
  now an eye-level loop, then one tilted ~20 deg down and one up); smeared panel = standing 20 cm from a wall filmed from
  1 m; ceiling needles = trainable, the needle guard (`room_prior.py`) was off in both presets.

## Preset `quality` and website jobs (27 Nov)
- `PIPELINE.json` preset `quality`: 420 frames, 28,000 steps, 1.5 M splats, full size all the way, fused grid, dense start,
  needle guard on (`FAST_KIND=fbg+dense+prior`). `FASTRUN.json` run 2 trains it with a no-guard twin on the second T4.
  Results: see below when the run has reported.
- `v3/site_tail.py` (SITE_JOB=1): the Kaggle job builds the tour (Node 22 installed in the kernel) and publishes it to the
  visitor's own Hugging Face account, then writes `status.json` done + link and a row in `library.json`. `run.py` takes
  `SOURCE=hf:<repo>:<job>/video.json`. Tested with fakes only; not yet run on Kaggle.
- Trial 2 (`PUBLISH.json` n 49, copy `tour_lod` of the fast tour, viewer 1.42, streamed format): built in 3 min 52 s on the
  GitHub runner, 57.7 MB in 250 files (the single file is 54 MB), levels 884,976 / 265,493 / 88,498 / 26,549 splats, all 3
  colour bands. Live check passed: the six spots match their photos 0.86-0.97, zoom 1.0, direction 0.0 deg, walk views
  sharp (0.99-1.18). So the page code, respot (fov 43.5 -> 71.4) and the new view checks work on viewer 1.42. Not yet
  done: a look at it on a real small phone, and its picture against the single file in dB (`tour-fidelity`), so the
  single file stays the default (`TOUR_FORMAT`).

## Own tour link, 3D help cards, the assistant (28 Nov, `SuryanshSinha2801/NAMMA` main)
Measured on 28 Nov unless a date says otherwise; claims not yet checked are marked "not tested".
- **Merges into `SuryanshSinha2801/NAMMA` main**: `claude/smart-budget-poi`, `feature/streetview-panorama-3d`,
  `feature/streetview-selector` (19 Nov), `claude/fast-train` (28 Nov). One conflict each time, both in the tour page: the
  device-quality default (kept `nammaQ` 4) and the search `pick` (help point opens its card; place routes; spot/thing shows it).
- **3D help cards** (`poi_core.js` category `help` + `card` text up to 1500 chars; `poi_overlay.js`; `make_tour.py`): an amber
  "?" pin; a tap opens a card anchored over it that follows it in 3D. POI e2e 11/11 pass. Saved through `pois.json` like places.
- **Own copy of the switch-room tour** (`scripts/copy_tour.py`, workflow `deploy-tour.yml`): folder
  `anasrazy/namma-tour-2/20261116-2207-1870a44c643c7a1c193e` (22 files, 42.6 MB) copied to `jarvis2801/namma-tour`, page code
  renewed the way `tour_publish.py head` does it (head, overlay, patch_js, ar_page). Live: loads, 6 spots, places, help card
  opens. A Space's own `pois.json` is never overwritten by a redeploy.
- **Hugging Face**: creating a Docker or Gradio Space now answers 402 ("requires a PRO subscription"); static Spaces stay free.
- **Gemini free tier, which models answer** (`gemini-check.yml`, from a GitHub runner in the US):
  | model | result |
  |---|---|
  | gemini-2.5-flash, gemini-2.5-flash-lite | 404, "no longer available to new users" |
  | gemini-flash-latest (and gemini-3.8-flash via the relay) | 503 "high demand"; once 429; once no answer in 40 s |
  | gemini-flash-lite-latest | 200 in 0.5 s |
  | gemini-3-flash-preview | 200 in 0.9 s |
  So the relay asks `gemini-3.5-flash-lite`, then `gemini-flash-lite-latest`, then `gemini-3.8-flash`, and finds the newest
  Flash by itself if all are retired.
- **"User location is not supported for the API use"** (400): the Worker ran in Cloudflare Tokyo (NRT) for a visitor whose
  traffic enters Cloudflare in Chennai (MAA); the same call from the US runner worked. Calls to Google now go out from a
  Durable Object pinned to eastern North America (`LOCATION_HINT=enam`). After that: from India 200 in 2.5 s (text only).
- **Assistant on the live tour** (from India, test browser): "What can you see in front of me?" -> "a barred window with a
  recess underneath, alongside some electrical equipment and cable trays on the left" (correct) and it pinned the window,
  9.5 s including the first-time spot photos. "मुझे स्टेबलाइज़र तक ले चलो" -> Hindi answer and the route to the Stabliser
  (3.5 m), 6.2 s. Each question sends the current view (checked: a real picture, mean 120, contrast 51, not a blank WebGL
  frame); the first also the 6 spot photos.
- **Microphone**: works in Chrome on a laptop (owner, Suryansh, 28 Nov). Not tested: a phone, Firefox (sends the recording to
  Gemini), spoken answers in Indian languages on a desktop (the test browser had 3 voices, none Indian: answers then show as
  text with a one-time note).
- **Quota guard**: hard cap 200 Gemini calls a day for everyone together (a question is 2-3 calls), 10 a minute per visitor,
  callers that are not tour pages get 403 (tested). The key is only in GitHub and the Worker's secrets.
- **Why `NAMMA Panorama to 3D` fails on this repo** (29 runs, all failed): it is Anas's timed job from the panorama merge
  (cron every 5 min). Each run polls the browser-job inbox in Anas's private Hugging Face datasets
  (`anasrazy/namma-panorama-inbox`, `-out`). Until 28 Nov 08:43 the repo had no `HF_TOKEN` ("HF_TOKEN secret is required");
  since then it has the owner's token, which may not create or read datasets in Anas's account (403, "You don't have the rights
  to create a dataset under the namespace anasrazy"). It never reaches Kaggle; it only uses Actions minutes and sends failure
  mails. It can only work here with its own inbox datasets (`PANORAMA_INBOX_DATASET`, `PANORAMA_OUTPUT_DATASET`) and a Kaggle
  token. Turned off on this repo on 28 Nov (owner's word); Anas's fork is unaffected.

## The owner's iPhone: search on the joystick, needles on the ceiling and floor (29 Nov)
- **Layout**: on phones the search box sat on the walk joystick, and so did the route bar (375 x 812: route bar y 630-678,
  joystick y 620-724). Now on phones and touch screens: search top right under "Ask NAMMA" (results drop down; a box at the
  bottom would also be under the keyboard), route bar under the floor plan and search. Live check at 375 x 812: no control
  overlaps another; desktop unchanged.
- **Needles and smears are the model, not a page setting.** Measured on the switch-room tour (20261116-2207), walk mode from
  spot 6 looking up 50 deg, same camera position (-2.07, 1.43, -1.13): `?q=low` with performance mode, `?q=low` without it and
  `?q=high` all look the same (sharp cable tray and fan). The shredded tray only showed from a position ~0.9 m away
  (-1.40, 1.42, -1.70), under the tray, in both settings tried there. So the cause is where the camera stands: under the
  trays and looking down at the floor, places the video hardly filmed (27 Nov: floor never filmed; ceiling needles with the
  needle guard off). A first guess that performance mode caused it was wrong and was not shipped.
- The 27 Nov build of the same room (20261127-1605, 77.9 MB, needle guard on) showed a smooth blur instead of needles in one
  look at the ceiling; not yet compared at the same places (its spots and coordinates differ). Real fixes: film the floor and
  ceiling (tilted loops, `CAPTURE_GUIDE.md`), or the photo fix (owner's task 4).
- **16 Nov vs 27 Nov build of the switch room, same camera poses** (29 Nov). Both builds are levelled into the same room
  frame (floor plans 7.17 x 4.03 m and 6.99 x 3.95 m, origins within 0.2 m; an eye-level view at (0, -0.6) heading 0 shows the
  same wall, tray and box in both), so poses compare directly. Walk mode, `?q=high`, four views: A (-1.41, -1.70) heading
  249.6 looking up 50 deg (the owner's iPhone view), B same spot looking down 50 deg, C (0.1, 0.1) floor down 55 deg, D (0.1,
  0.1) heading 90 ceiling up 60 deg. 16 Nov: tray shredded into needles (A), floor streaked with needles (B, C), ceiling
  smeared (D). 27 Nov (20261127-1605, 77.9 MB, needle guard on): tray, fan and ceiling clean (A, D); the floor keeps one
  smaller dark smear without most of the needles (B, C). Sheet: `.context/build_compare_16nov_vs_27nov.jpg` (not in git).
  Cost: the 27 Nov scene file is 77.9 MB against 31.8 MB, so the first load on a phone takes longer.
- **Switched** `jarvis2801/namma-tour` to the 27 Nov build (folder 20261127-1605-ec4a3a769690788628f7, viewer 1.42, owner's word,
  29 Nov). Live checks: loads (31 s here for 77.9 MB), the kept place "Stabliser" sits on the electrical panel (the frames
  agree), a help card opens, the assistant answered "an Electrical Control Panel used to manage and distribute power" and
  pinned it (10.4 s), phone layout at 375 x 812 has no overlaps. The build also carries the AI-find index (`regions.json`,
  643 regions) and an object layer. `deploy-tour.yml` failed once: the 27 Nov folder has no `pois.json` to remove (fixed).

## The tour lagged after the switch to the 27 Nov build: thinned to 40 % (29 Nov)
- Owner's screen recording (Chrome on their laptop, 1920 x 1140 window, 39 s): about 11 new frames a second while moving
  (8-15), stalls up to 6 s. Measured by counting changed frames in the recording.
- Cause: the 27 Nov build draws 1,271,612 splats, the 16 Nov build (which did not lag) 518,523. Chrome on this laptop renders
  on the Intel Iris Xe (WebGPU adapter "intel gen-12lp"), not the NVIDIA card, even when the page asks for high performance.
- Tried, not used: streamed LOD (`copy_tour.py --lod`, 4 levels 1,271,612 / 381,484 / 127,161 / 38,148, 47 MB in 85 files).
  For one small room the camera is always near, so it keeps level 0; a forced-render timing showed no gain. Halving the
  resolution also changed nothing (25.8 vs 25.6 ms per frame): the cost is the number of splats, not pixels.
- The forced-render timing (render + wait for the GPU queue, pane out of focus) is not a reliable instrument on this laptop:
  the same build gave 72 / 27 / 25 ms in three runs, and the thinned model came out slower than the full one. Not used as proof.
- Shipped: `copy_tour.py --thin=40` (splat-transform 3.10.3 adaptive decimation) -> 508,645 splats, 31 MB. At the same camera
  pose it renders within 34.0 dB of the full model, no needles under the cable tray. Live since 29 Nov: page loads in 11.4 s
  in the test browser (was ~30 s), places, help cards and the assistant work. The frame rate on the owner's laptop still has
  to be measured from a new recording.

## Any device, any browser: model per device, automatic step-down, WebKit fix (29 Nov)
Instrument: `scripts/site_look/fps_bench.py` (headless Chrome through Playwright, fixed window, walk mode at (0.1, 0.1), steady
camera turn for 6-8 s, every real frame). `--mode gpu` = the laptop's Intel Iris Xe over WebGPU; `--mode soft` = SwiftShader
(no GPU at all: the weakest case). Unlike the desktop app's browser pane it is not throttled.
- **27 Nov switch room, fps on the Iris Xe** (fps / worst frame): 1920x1080: 100 % 29.5 / 509 ms, 50 % 67.3 / 103, 40 % 64.5 / 91,
  25 % 85.5 / 85, 15 % 94.8 / 79. 1280x720: 103-133 fps for all. Old 16 Nov build (older viewer): 30.5 fps at 1280x720.
- **Same-pose quality** against 100 % (panel / under the tray / room): 40 % 35.5 / 34.1 / 37.6 dB, 25 % 32.9 / 31.8 / 35.0 dB,
  15 % 30.2 / 29.7 / 32.6 dB (labels visibly softer).
- **No GPU** (software WebGL2): 3-8 fps at 1280x720 whatever the splat count; pixels decide there (phone size about twice the fps).
- **Shipped**: each tour carries the 40 % model and a 25 % lite copy (`copy_tour.py --lite=25 --thin=40`, deploy-tour defaults).
  The page head picks one before the viewer starts (`make_tour.MODEL_PICK`): phones/tablets and devices rated low get lite,
  "High" in Settings means full, `?model=lite|full` forces. The Auto governor halves the resolution below 24 fps and, still under
  20 fps, switches to lite once (reload, remembered for the session). Tested: laptop downloads only the 40 % file, phone only the
  lite one; a no-GPU machine stepped down by itself (quality lowered at 12 s, lite at 17 s, then stable) and went from 3 to 14 fps.
- **WebKit** (Playwright 18.2, Safari's engine) never loaded viewer 1.42: "navigator.getGamepads is not a function". The head now
  stubs it (`GAMEPAD_SHIM`). Live: WebKit desktop and iPhone emulation load, no page errors, all features, 19-22 fps (Windows WebKit
  over WebGL2, not representative of Safari on Apple hardware). Firefox could not be tested here: the Playwright Firefox build
  will not start on this machine ("spawn UNKNOWN", probably the security software).
- **Live checks** (jarvis2801/namma-tour, 29 Nov): Chrome laptop 1600x900 104.7 fps (40 %), Chrome iPhone emulation 84.3 fps (lite).

## 12 markers back to 6; the automatic object labels were wrong (29 Nov)
- The 27 Nov build brought its automatic object layer: `settings.json` had 12 numbered markers (6 filmed spots + 6 AI objects).
  Checked against their photos, 5 of 6 labels were wrong: two vertical cable trays as "metal panel" and "computer tower", a
  "To PSMB" sticker read as "psmb", the control panels and a wall enclosure as "cabinet"; only "electrical panel" was right. Their
  boxes are ~10 cm slices, so the markers floated in front of the walls (owner: "saying cabinets to bunch of space").
- `copy_tour.py --no-objects` (deploy-tour default, input `objects`=false) removes the object markers, cards, search entries and
  `objects/*.jpg` (also from the Space). Live: 6 markers, 6 spot photos, no object text, searching cabinet / computer / psmb /
  metal finds nothing, the owner's place "Stabliser" stays (on the electrical panel).
- Each spot marker opens the view its photo shows: jump to each spot, compare the 3D view with `thumbs/spotN.jpg` (normalised
  correlation, 64 x 48 grey): own photo 0.78-0.91, best other photo at most 0.34, all 6 correct.

## Test report fixes (29 Nov)
A tester's report of 11 bugs on jarvis2801/namma-tour. Reproduced with Playwright + Chrome; fixed in `make_tour.py`,
`poi_overlay.js`, `agent_overlay.js`; checked again on the live link after deploy-tour.
- **Stuck on "Loading the room"**: a browser with no 3D graphics at all (`--disable-gpu --disable-software-rasterizer`: no WebGL,
  no WebGPU adapter). The viewer throws "Failed to create a graphics device" and stops; the spinner ran for 2 min. Chrome with GPU,
  SwiftShader and default headless all load in 11-13 s. Now the head script sees it (no WebGL context and no adapter, or that
  error) and says at once that this browser cannot show 3D and how to turn graphics acceleration on. The missing walk button,
  Shift+H, dead mini-plan dots and "no collision view" in the report were all this same browser (no viewer).
- Spinner over the floor plan / help cards: `#nm-load` z-index 40 (cards 30) -> 25, and hidden while a card is open.
- Shift+H before the viewer is in opens our controls card (the viewer's own shortcuts card comes with the viewer).
- Floor plan: Spot 1 and Spot 6 were filmed ~15 cm apart (dots on top of each other), Spot 2 and 4 labels touched ("Spot 2Spot 4").
  `declutter()` spreads dots that overlap just enough to tap each, and puts each label on the first side (above, below, right,
  left) that covers nothing; 2D plans and the 3D plan, spots and places together. Live: 0 overlaps on the mini and big plan.
  The "you are here" marker waits for the camera (it sat half off the plan at the top left without one).
- 2D/3D toggle back to 2D worked in every run (GPU and no-GPU); not reproduced.
- Assistant panel drew empty boxes on the tester's system (reply and the close icon). It asked only for Arial and took icons
  from emoji/symbol fonts. Now: system UI font, then Noto Sans + the Indian scripts from Google Fonts (loaded when the panel
  opens), SVG icons.
- Admin: Ask NAMMA sat on "Pin at centre"; it now moves left of the admin panel (hidden in admin mode under 700 px). The collision
  checkbox clicked before the room is in now waits for it ("still loading") instead of "no collision view". The Collision editor
  button is hidden where it cannot work: the editor is made for anasrazy's Space and private dataset, and this Space serves its
  tour at the root (folder= empty, `editor/` 404, "Entry not found").
- Place name: "Stabliser" -> "Stabiliser" on the Space with the new `rename-place.yml` workflow.

## Round 2: POIs, spatial search, obstacle-aware routes (30 Nov)
Branch `round2/poi-navigation`; write-up `docs/ROUND2_POI_NAVIGATION.md`. Live on jarvis2801/namma-tour.
- **14 POIs** (`tours/switch-room/pois.json`). Placed by casting a ray from views of the room onto the collision (walk camera at
  (-2.4|-0.6|1.2, -0.6), 8 headings each), then rendered back as pins next to their objects. Three were re-aimed (light switch
  25 cm low, rubber mat on bare floor, window hit the wall), and two "windows" were one window. Names are the labels on the
  equipment (From RM-1/RM-2, To PDB-1, To PSMB). The owner's Stabiliser is kept. All 14 have an approach cell.
- **Spatial search** (`parseSpatial`, `matchWords`): near me / nearest X / within N m [of Y] / X near Y. Candidates come from the
  spatial index; each one is routed with A* and ranked by walking distance. Spatial queries match a place's name and kind only:
  matching notes made the light switch (note "beside the main door") the "nearest exit". Synonym "out" matched "outgoing".
- **Bug found while testing**: `SpatialIndex.nearest` with nothing matching ("nearest kitchen") doubled its radius to 600 m, and
  `within` walked every empty cell of that cube, freezing the page. `within` is now clipped to the box around the items, and
  `nearest` stops once its circle holds every item. A test covers it.
- **Obstacles**: `blockDisc` on a copy of the grid, `makeNav` redoes the clearance field, re-plan. Live: a 1 m obstacle on the
  route to the main door lengthened it from 4.14 m to 4.41 m, and the route kept 0.58 m from the obstacle's centre. Blocking a
  doorway reports "unreachable" (test).
- **Glide** (Take me there): moves the walk controller along the route (eased, 1.25 m/s), stops 1.2 m from the thing, and
  pitches to look at it. Live: PSMB box reached in 3 s, arrival message shown.
- Tests: `node --test tests/browser/poi_e2e.mjs` 15/15; `tests/v3/test_navgrid.py`, `test_tour_view.py` 23/23. Last round's
  11 bug fixes re-checked live, no regression.
- Demo video recorded frame-exact. CDP screencast gave 6-18 fps, so the page runs on a virtual clock instead
  (rec/vclock.js: performance.now, Date.now, rAF and timers driven by the recorder) and each 1080p frame is a screenshot, 30 fps.
- Later on 30 Nov, from the owner's own testing:
  - The pencil under the floor plan (admin mode) is hidden for visitors; admin is `?admin=1` only.
  - "take me to the window" matched no place, so Enter asked the assistant, which pinned a second, wrong "Window" from the
    current view. Now requests are stripped (`cleanQuery`), the assistant routes to an existing place instead of pinning a copy,
    and nothing matching in the tour hands the question to Ask NAMMA by itself.
  - An English question got a Hindi answer: the prompt now says the language of the latest message.
  - "main door" listed the light switch first (its note says "beside the main door"): name matches now come first.
  - Checked live: the same questions route to Window / Main door, 14 places stay.
- Demo video: `.context/round2/NAMMA_Round2_demo.mp4` (3:44, 1080p30, original music). Frame-exact capture on a virtual
  clock, every scene checked on contact sheets. Repository PDF: `.context/round2/NAMMA_Round2_Repository.pdf`.
- 30 Nov, evening:
  - **Obstacles in drone mode.** Dropping a test obstacle switches to the viewer's fly (drone) camera. The page no longer switches
    to walk mode by itself while obstacles are down, and Take me there is hidden then. The visitor switching to walk mode removes
    the obstacles.
  - **Extensive live check**, all 58 checks passed (three first failures were the test's own setup and were re-checked):
    - loading, help card, no pencil, 6 markers, 14 places
    - a route to every place, 2 help cards, 15 search cases, the 6 spot photos, Take me there arriving
    - walkable area, obstacle reroute 3.54 -> 3.87 m, drone switch and walk clearing them, 2D/3D plan, plan click routing
    - Ask NAMMA in English routing to the exit; 56 fps while turning; every tour file present
    - admin mode; phone layout and search; the no-3D message; WebKit
  - An empty `pois_ai.json` is published, so the live page has no failed request and no console error.
  - **Take me there in drone mode** (owner: the button vanished with obstacles down). The viewer's fly controller is exposed as
    `window.nammaFly` (patch_js), and in drone mode or with obstacles down the glide drives it. Each frame it also resets the fly
    controller's collision mover, which otherwise pulls the camera back. It eases to eye height, and from orbit it switches to
    drone first. Live: in drone, with an obstacle (r 0.5 m) down, the mode stayed `fly` with the drone button lit the whole glide.
    It arrived at the Main door, 0.73 m from the obstacle's centre, and the obstacle stayed. From orbit it switched to drone and
    arrived; in drone with no obstacles it arrived; walk mode with no obstacles is unchanged. Switching to walk yourself removes
    the obstacles.
- **Demo video voice-over** (owner's choice: Microsoft Edge neural voice, Indian English male, en-IN-PrabhatNeural via edge-tts).
  - Caption times are exact: the recorder script is replayed without a browser, counting frames, and the NAMMA wait (128
    frames) is calibrated so every scene mark matches the recording (6,716 frames, all 8 marks equal).
  - 21 lines, each fitted to its caption slot: 17 at natural speed, the rest +3 to +10 %.
  - The music ducks under the voice (sidechain): voice 15-25 dB over the music per line (median 19.6), peak 0.94. The video
    stream is copied unchanged. The music-only version is kept beside the recording frames.
