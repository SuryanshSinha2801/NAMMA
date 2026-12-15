# How to film a room for NAMMA (v3, 26 Oct; 28 Oct: landscape, fast shutter, walk-don't-pan; the NAMMA Capture app does all of this itself)

SplatTour's published method (their clean tours come from it) plus what broke on our 22 Oct video. A 2-3 room flat is about
3 minutes of video, a big room about 2 minutes, a bathroom about 1 minute; up to 10 minutes per floor.

## 15 December, the final: one person films one floor
The organisers (10 Dec): one member films on 15 Dec, the place is told on the day, "you can expect a floor"; the pitch is on
17 Dec, so there are about 40 hours to train. Everything below this section still applies; this is the order for the day.

| Step | What | Why |
|---|---|---|
| 1 | **Walk the floor once without filming** (5 min). Decide the order of rooms, switch every light on, open the doors that should be open, note rooms with plain walls or mirrors | A plan avoids going back; the lights must not change during a take |
| 2 | **Take 1, the whole floor in one video**, at most 15 minutes: corridor first, then each room off it, in and out through every doorway, the three loops inside each room | One video keeps all rooms in one model; 17 minutes of video is the longest we have run (the whole-house test) |
| 3 | **Take 2, the same walk again from the other end**, as a separate video | Insurance: it is trained on the second Kaggle account. If take 1 has a break, take 2 covers it |
| 4 | **If the floor is too long for 15 minutes: one video per wing**, each starting and ending at the same landmark (the lift lobby, a stair door), filmed slowly from two sides | The shared landmark is what joins the videos. Upload all of them; one run joins them in name order (name them 1, 2, 3 in walking order) |
| 5 | **Tape measure: one length in every room and two in the corridor** (a door width, a window, the corridor width). Write them down with a photo of where the tape was | The twin's scale is a guess until one taped length is entered; the others become the accuracy sheet shown to the judges |
| 6 | **Photos of signs and room numbers**, and a note of what each room is | Places and search need the real names |
| 7 | **Upload both videos from the venue** if the network allows, else as soon as you are back | The fast run gives a first tour within the hour; the quality run takes the night |
| 8 | **Ask before leaving: can one of us come back on 16 Dec for 20 minutes?** | The AR walk can only be filmed there once the twin exists |

Phone: battery above 80 %, 10 GB free, flight mode with Wi-Fi off while filming (no calls in the video), a second phone as a spare.

## Before you press record
| Do this | Why |
|---|---|
| **Phone sideways (landscape), slightly angled, 0.5x ultra-wide lens** (0.6x on some Android) | More of the room in every frame: tracking is far more robust; wide lenses forgive shake |
| **Clean the lens** | A smudge makes every frame soft |
| **Shutter 1/100 s (one pulse of 50 Hz lights); never faster under room lights** | 15 Dec: at 1/500 s dark bands crawled through the video. Daylight only: faster is fine. Turn slowly (4 s for a quarter turn), 1/100 s smears more |
| **Lock exposure and focus** (iPhone: long-press until "AE/AF LOCK"; Android: Pro mode) | 22 Oct: the same white wall was brighter/darker on different passes and that broke the camera check |
| **HDR off, "super steady"/action stabilisation off, 4K at 30 fps, highest bitrate (HEVC)** | HDR and heavy stabilisation change the image between frames; matching gets worse |
| **Lights on, doors as they should be shown, nobody walking through** | Moving things and people break matching and leave ghosts |
| **Plain walls: tape up a poster or put a chair/plant near them for the recording** | Blank walls have nothing to match; 22 Oct lost track exactly there (frames 216, 488) |

## In every room: three passes, one take
1. **Lap along the walls**, about 1 m from them, phone at chest height pointing straight ahead at eye level.
2. **The same lap the other way round.**
3. **Loops around the big furniture** (bed, table): walk around each one.
4. **Corner to corner**: cross the room along both diagonals.
5. **A little past the edge**: film slightly beyond where the tour should end, so the edges hold up.

Detail comes from seeing every surface from more than one place. Walk through doorways through the middle, looking ahead, without
stopping in the frame; walk hallways on the way.

## While walking
| Do this | Why |
|---|---|
| **Walk, don't pan ("zoom with your feet")**: parallax comes only from moving the phone through space; walk loops around big furniture |
| **Walk slowly, in a line; never orbit around one point** | Slow, steady motion is what lets every frame be placed |
| **To change direction: stop, turn slowly (3 s for a quarter turn), keep walking** | A ~35 deg jump between frames breaks matching; 22 Oct: 4 of 9 gaps came from fast turns |
| **First loop at eye level.** Never point straight down: the floor must not fill the frame | Repetitive tiles filling the frame is the most common reason a room fails |
| **Then a second loop, the other way round, phone tilted about 20 degrees down** (floor in the lower half, walls still in the upper half; the app warns past 25) | 27 Nov, switch room: the floor beside the path was a dark smear in the tour because no frame ever showed it. What was never filmed cannot be trained |
| **Then a third loop tilted about 20 degrees up, ceiling fans switched off** | Same reason for the ceiling: needle streaks around the fan. A turning fan can never come out sharp |
| **Stay about 1 m from walls and cupboards; for small labels walk closer once, slowly** | The tour is sharp from where the video was filmed. From 20 cm a wall filmed from 1 m is a smear (the tour now keeps the walker 0.35 m away) |
| **Pass look-alike places slowly with something unique in view** (a switch board, a bin, a sticker) | 22 Oct: both corridor ends looked alike and the solver put a window where a door is |
| **One video per floor, never cut**: start at the entrance, stop after the last room | Rooms are linked by the walk between them; a cut loses that link |
| **Every doorway twice: once walking in, once walking out, slowly** | Rooms are trained one by one and joined at the doors; both directions give the overlap that joins them |
| **Same lights the whole time; don't switch lights between rooms** | Brightness jumps between rooms show up as seams and blotchy walls |
| **Show big furniture from two sides** (walk past the sofa, bed, table so both ends are seen) | Each object gets its own solid shape for walking into, clicking and search; two sides make it fit |
| **Mirrors: pass them sideways, don't stand facing one** | The model builds a fake room behind a mirror; a short, side-on view keeps it small |

## Send it
Upload the video to Kaggle as a new **private** dataset (kaggle.com -> Datasets -> New dataset -> drop the video; any name, e.g.
`namma-room-2026-10-26`) and tell Claude the name. Claude starts the run (`colab/real_scenes/v3/RUN.json`, source
`kaggle:anasrazy/<name>`) and sends the tour link after checking it.

## Add a room (or a wing, or a floor) to a finished model
Measured 13-14 Dec: the family room was added to the finished kitchen this way; 400/400 frames placed, 55 frames shared through
the doorway, the kitchen unchanged, one tour. Two station clips that shared only ~3 s of an exit could NOT be joined.
1. **Same phone, same lens, same video settings and the same lights** as the first video (exposure and focus locked).
2. **Start inside the part that is already built**, 3-5 m before the doorway, and film 5-10 s there with the doorway and
   something unique in view (a sign, a switch board). This is what places the new video: it must see what the old one saw.
3. **Walk slowly through the doorway into the new room**, then film the new room with the usual three loops.
4. **End by walking back out through the same doorway** into the built part for 3-5 s.
5. **One new video per room or wing.** For a new floor, start on the landing or stair of the built floor.
6. Send it. The job places the new frames into the existing camera map (old cameras held fixed) and stops instead of
   publishing if fewer than 70 % of the new frames are placed, fewer than 10 frames link through the doorway, or the path jumps.
   Only the new room and the doorway are trained; the rest of the building, its places and routes stay as they were.
7. Open the joined tour, walk through the doorway both ways, and check the floor plan shows both rooms connected.

## One spot came out badly: re-film only that spot
If the tour shows one bad corner (blurred, a hole, floating specks, or something moved), you do not film the whole floor again.
1. Same phone, held the same way (landscape or portrait), same video setting as the first walk.
2. Start 2-3 m before the spot, where the first walk also passed, so the clip can be placed among the old frames.
3. Walk slowly past the spot and around it for 20-40 seconds, in two heights (chest, then waist), turning gently. Keep the
   spot in view the whole time.
4. Send the clip. The job places it among the old cameras and retrains only that area; the rest of the model does not change,
   and the places and routes stay where they were. It takes minutes of GPU, not hours.
