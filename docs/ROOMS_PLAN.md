# "Add a room": one building from one video per room (plan, 13 Dec 2026)

Owner's goal: a whole building (rooms, halls, floors) cannot be filmed in one video. Film one video per room, add each to
the building later, without re-solving or retraining the rooms already done; one seamless tour with no extra loaders.

## What already exists (research, 13 Dec; [V] = read in source/README)
- Every product that does whole buildings links a new scan through overlap with an earlier one (Matterport, Polycam
  "Extend", Apple RoomPlan shared session). Nobody joins non-overlapping rooms automatically. Paid tours (WalkTortoise,
  Splat Tour) keep rooms as separate splats; a Reddit thread on a two-floor building advises "solve all images together".
- Placing a new video into an existing camera model: COLMAP FAQ "Register/localize new images" [V]: for images that need
  new 3D points, run the mapper with `--input_path <existing model>` (not image_registrator, which only registers images
  that see existing points; COLMAP issue #810). pycolmap 4.x [V]: `incremental_mapping(database, image_path, output_path,
  options, input_path=...)` and `IncrementalPipelineOptions.fix_existing_frames` (honoured since PR #3781, pycolmap 4.0;
  our camera-solve venv installs pycolmap 4.2.1, cp310 wheels). With fixed frames the result is fitted back to the
  original frame (Sim3), needs >= 3 fixed images.
- hloc [V] `triangulation.create_db_from_model` (pycolmap-4 rigs/frames aware), `import_features`, `import_matches`,
  `estimation_and_geometric_verification`. No hloc wrapper for "extend a model" (issues #426, #250): our glue.
- Training only the new part: CL-Splats [V] (frozen Gaussians, active mask, region pruning). Our `patch_train.py`
  already does this (frozen old splats concatenated at render time, only the region's splats + seeds optimised,
  densify/prune inside the region, per-view exposure, light match). Proven: run 11 (hole healed, rest 44-46 dB unchanged),
  painted fix 13 Dec (0.13 % retrained, rest 58-67 dB unchanged).
- Seams: Hierarchical 3DGS / VastGaussian: chunks in one shared frame. With old splats frozen and the loss on the combined
  render, new splats only learn what the old ones do not explain, so the doorway is not doubled (CL-Splats' behaviour).
- Merging/streaming: splat-transform streamed LOD, rebuilt from the joined model (no append; rebuild per room).
- Fallbacks: splatreg (BSD-3; needs high overlap), SuperSplat by hand.

## Design (reuses the spot-fix job; new code only where marked NEW)
Base = an earlier run's Kaggle output (images/, sparse/0, sfm_work/ features+matches, full/model.ply). Job = `PATCH=1`
with `PATCH_KIND=room`.

1. Frames of the new room's video: `frames.from_video_fast`, density like a normal run (NFRAMES, default 2.5/s, cap 300),
   named `<tag>_00000.jpg` (tag = r2, r3, ...: unique across rooms; today's `p_` would collide).
2. NEW `final/room_register.py` (SfM venv):
   a. db from the old model (`create_db_from_model`: same image ids), old keypoints imported from base `sfm_work`
      (re-extracted for old frames only if missing).
   b. new frames imported (`pycolmap.import_images`, single camera), then that camera's params overwritten with the old
      camera's; intrinsics not refined.
   c. ALIKED features for new frames; pairs = each new frame with its 20 NetVLAD look-alikes among old frames + its 10
      neighbours in walk order + 10 look-alikes among new frames (loops inside the room); LightGlue matches; imported;
      geometric verification.
   d. `pycolmap.incremental_mapping(..., input_path=old sparse/0)`, options: fix_existing_frames=True,
      ba_refine_focal_length/principal_point/extra_params=False, multiple_models=False.
   e. Checks: model containing the old images; new frames registered (share); old camera centres moved (max, must be
      ~0 after the Sim3 fit-back); mean reprojection error.
   f. Outputs in the spot fix's format (patch_cams.json, seeds.npz = 3D points seen by >= 2 new frames,
      register_report.json) + the merged model (old + new images) as `merged/` + merged sfm_work (features of all frames,
      so room N+1 finds rooms 1..N).
   Stop rule: fewer than 30 % of new frames placed, or the old cameras moved more than 1 cm (in metres via level.json
   scale): the job stops and says "the video does not overlap the building; film from inside the previous room" (no
   wrong model is published).
3. `patch_train.py` with the region = the new room: painted dabs = the new 3D points voxel-thinned (brush 0.3 m), read
   from a file (NEW: `PATCH_PAINT_FILE`, thousands of dabs do not fit an env variable). Old splats inside the paint (the
   doorway) may change, all others frozen. Steps 7,000 (the measured preview recipe at room size), max new splats
   1,000,000 per room. Training views: all new frames (every 8th held out) + old frames that see the region
   (`PATCH_OLD=1`).
4. Output = the building: full/model.ply (frozen + new), sparse = merged model, images = old + new, sfm_work merged.
5. NEW in patch_job: the collision/floor mesh rebuilt for the whole building (`mesh_tsdf.py`, as in run.py) so walking
   and routes work in the new room; places: the runner's Gemini step runs on the merged frames as usual (old places kept
   when they are still there).
6. Tour: built by the runner exactly like every run (streamed LOD from the joined model, spots across all rooms, floor
   plan, routes). One link, no second loader.

## Proof without new filming: the 17-minute house video (DL3DV scene d961728d, used by runs 3, 4, 8)
- Room 1: a normal fast run on 0:00-6:00 of the video (new env VIDEO_T0/VIDEO_T1, cut before frame picking).
- Room 2: add-a-room on 5:40-11:40 (20 s overlap); room 3: on 11:20-end, base = room 2's output.
- Reference: run 8 (the whole video solved at once: 900 of 1,000 frames placed; 24.60 dB fair, 79.6 m2).
Pass marks (decided before the runs):
1. Each added room: >= 80 % of its frames placed; old cameras moved < 1 cm.
2. Rooms already done unchanged: far views of old rooms >= 40 dB against the old model.
3. New room quality: held-out frames of the new room within 1 dB of run 8's held-out score (24.6 fair).
4. Seam: held-out frames in the overlap seconds score no worse than the room's average minus 1 dB; no doubled wall seen
   in the tour at the doorway (checked by eye at two spots).
5. Whole building in one tour: walk from room 1 into room 3 in walk mode without hitting an invisible wall and
   without a second loading screen; places from all rooms listed.
6. Time per added room on a free T4: reported (target <= 45 min).
Drift is not measured against ground truth here (no survey); it is stated as not measured.

## Risks and answers
- Thin overlap -> separate sub-model: the stop rule; SOP says start 5 s inside the previous room, walk slowly through
  the door; stairs as their own video overlapping both floors.
- pycolmap 4 API details (rigs/frames when adding images): use import_images + camera overwrite instead of writing
  frames by hand; tested in the first room-2 run with full logging.
- Memory: old frames loaded for training are limited to 3x the new ones (existing rule).
- Colour seam between videos: the spot fix's light match (one colour map per clip from the doorway pixels) + per-view
  exposure; reported.
- Drift grows along a chain of rooms (10-35 cm per join at the far end in published work): stated, not hidden.
- Kaggle queue: re-push after 15 min (in place).

## Build order and time
1. VIDEO_T0/T1 cut (run.py, gh_run clip windows) - small.
2. room_register.py + patch_job PATCH_KIND=room + PATCH_PAINT_FILE + mesh rebuild - main work.
3. Room 1 run (about 60 min), room 2 (about 45), room 3 (about 45), sequential on the first account; the second account
   stays free.
4. Tour check at phone and laptop size; log; report against the pass marks.

## Review by two independent judges (13 Dec) and what changed
Both: "sound with fixes". Every fix below is in the code (commit "Add a room to an existing building model").

Camera placement (judge 1, checked against COLMAP 4.2.1 and hloc source):
- Blocker: a database rebuilt with only new matches makes COLMAP throw on old frames with no matches. Now the base run's own
  `sfm_work/sfm/database.db` is copied and extended; ids, keypoint counts and keypoint positions are checked against the model.
- New frames are imported onto the old camera (`ImageReaderOptions.existing_camera_id`); intrinsics are not refined.
- Old keypoints are never re-extracted; the job stops if the base kept no features.
- "Old cameras moved" cannot fire (they are fixed), so the real checks are: at least 70 % of new frames placed, at least 10 new
  frames sharing 50+ points with the building (the doorway link), no jump between neighbouring frames over 6x the usual step,
  reprojection under 1.5 px, no old frame lost.
- Pairs: 20 building look-alikes per frame for the first and last 15 % of the walk (doorways), 5 in the middle; candidates only
  among frames in the model; loops inside the new room.
- `multiple_models=False`; output written to `merged/sparse/0`; seeds = points seen by 2+ new frames and no old frame (not by id).
- The merged database and features go to the output, so room 3 is placed against rooms 1-2.

Training, tour, proof (judge 2):
- Blocker: every tool rebuilt the world from all cameras, so adding cameras would shift the building. Now each run writes
  `norm.json` (the world its splats are in) and training, mesh and tour use it (`final/norm_fix.py`).
- Room region = the new room's own points thinned to 0.3 m dabs; only old splats within one dab are editable (the doorway).
- Old training views = frames that share 3D points with the new ones, at most half as many as the new ones.
- Scored on raw frames (no light match) so the numbers compare with a normal run; KD-tree instead of GPU distance matrices.
- Frames: up to 400 per room (run 4's density), not the spot fix's 90; files named r2_, r3_ ... per room.
- Mesh rebuilt for the whole building from model.ply (no training checkpoints after a room).

Proof actually run: the house video cut by time, room 1 = 0:00-5:00 (its own run), room 2 = 4:50-9:00 added to it (10 s of
overlap, like walking back through a door). Judge 2 preferred cutting run 8's own frames so cameras could be compared with
run 8; not done (frame names differ between runs). Drift is judged by the held-out frames of room 2 and the tour walk.
