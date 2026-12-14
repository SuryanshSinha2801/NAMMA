# On-site AR: the two-tap lock

The AR page (`ar.html`, beside the tour's `index.html`) shows the way to a place as a band on the real floor, in Chrome on an
Android phone. Before it draws anything it must know where the phone is in the scan. The visitor tells it: they pick two floor
points they can see, and mark each with the camera. Two marks give the turn, the shift and the scale between the phone's AR
world and the scan. Nothing is printed or brought to the venue, and a wrong room cannot match, because a person chose the points.

Code: `colab/real_scenes/final/ar_page.html` (the page), `ar_core.js` (the maths, no browser needed), tests in
`tests/browser/ar_core_test.mjs`. `make_tour.ar_page()` pastes them into one `ar.html`.

**State on 10 Dec: run in a desktop browser and in an emulated AR session only. Not yet run on a phone.** See "What is checked".

## What the visitor does

1. Opens `ar.html`, picks a place (search or list).
2. "Where are you standing?": picks a pair of floor points from the list, or two marked points on the plan.
3. Camera opens. Aims the ring at point 1, taps. Aims at point 2, taps.
4. Follows the band. The top chip says the next turn and the metres left. Turns are spoken and the phone buzzes.
5. At the place: "You have arrived", with "Show me in 3D" and "Another place".

The lock is refused, with the reason in plain words, when the two marks are under 1.5 m apart, when their distance differs
from the plan by more than 15 %, when they are not on one floor (over 15 cm apart in height), or when the phone would be more
than 2 m outside the scan. Tracking lost: the band freezes and fades, "Look around slowly". More than 1.5 m off the route for
a second: a new route, no question. Tracking restarted by the phone: the lock is asked for again.

## Links

| Link | What it does |
|---|---|
| `ar.html` | the visitor's page |
| `ar.html?to=<place id or name>` | the place already picked |
| `ar.html?lang=hi` | Hindi text and voice (default English) |
| `ar.html?check=1` | accuracy readout and log, for the phone test below |
| `ar.html?operator=1` | save anchor points; works on a laptop |
| `ar.html?demo=1` | the guidance screen with a made-up walk, for showing it anywhere |
| `ar.html?server=<address>#k=<key>` | the older picture server; off unless asked for, its answer is only offered as a button |

## What a lock is worth

Measured by `ar_core_test.mjs` (4000 made-up locks a row, each mark 3 cm off on each axis). Error of the band 10 m from the
lock points:

| marks apart | turn error, median | 10 m away, scale from the marks: median / 19 of 20 | scale saved in `anchors.json`: median / 19 of 20 |
|---|---|---|---|
| 1.0 m | 1.6° | 50 / 102 cm | 29 / 81 cm |
| 1.5 m | 1.1° | 33 / 70 cm | 19 / 56 cm |
| 2.0 m | 0.8° | 25 / 53 cm | 15 / 42 cm |
| 3.0 m | 0.5° | 17 / 35 cm | 10 / 29 cm |
| 4.0 m | 0.4° | 13 / 26 cm | 8 / 22 cm |
| 5.0 m | 0.3° | 10 / 21 cm | 6 / 17 cm |

So: **1.5 m is the least the page accepts, 4 m or more is what to aim for** (the list marks those "best"). A single door
(0.9 m) is too narrow to lock on. The 3 cm figure is an assumption until the phone test gives the real one.

## Day 1: naming the anchor points (operator, 10 minutes)

Without this the page still works: it offers the ends of each wall of the scan, and any two corners or "floor under a place"
points. Saved points are better because the team chose things a visitor can find.

1. Walk the venue and choose 3 to 6 pairs of floor points. A good point is on the floor, fixed, and sharp: a door post where
   it meets the floor, a pillar corner, a crossing of tile lines, a corner of a floor box. Both points of a pair must be
   visible from one standing place, 4 m or more apart if the place allows, never under 1.5 m. One pair near each entrance,
   one in each large area. Not on furniture, mats or anything that moves. Avoid plain shiny floor: the phone finds it badly.
2. On a laptop open `ar.html?operator=1`, pick any place, and on the plan tap point 1 then point 2 of a pair (zoom with + first).
   Point 1 is the one the visitor marks first; say which is which in the name or note ("left post first").
3. Type a name a stranger would understand ("Main door, the two posts") and a short note, press "Add this pair". Repeat.
4. Press "Download anchors.json" and put the file in the tour folder beside `index.html`. Format:

   ```json
   { "version": 1, "frame": "room-metres", "scale": 1.012,
     "anchors": [ { "name": "Main door, the two posts", "a": [-3.36, 0.42], "b": [-3.36, -0.98], "note": "left post first" } ] }
   ```

   `a` and `b` are `[x, z]` in the tour's metres. `scale` is optional (see below).
5. Save the scale once, on a phone: open `ar.html?check=1`, lock on the longest pair, pick another saved point in the check
   list, aim the gold ring at the real point, "Mark", then "Use this point too". The page prints `"scale": 1.0xx`. Type it in
   the operator page's scale box (or into the file). With a saved scale the lock no longer has to measure it from two marks,
   which is the right-hand column of the table.
6. Also save a point about 10 m from the main pair, as a pair with any second point 1.5 m or more from it: its point 1 is
   the cross for the phone test. Pick something that shows clearly in the plan picture, since the tap on the plan is part of the error.

## The 20-minute phone test

Needs: three Android phones with Chrome and Google Play Services for AR, masking tape, a tape measure, the tour on a link the
phones can open over https, `anchors.json` in place.

Before the clock: tape a cross on the floor on the saved point about 10 m from the main pair (step 6 above).

Per phone, about 5 minutes. Open `ar.html?check=1`.

1. **Lock** on the main pair (4 m or more). Do it twice (the target button in the bottom bar asks for the lock again). The log line gives the lock time ("x s after the
   camera opened"), plan and tapped distance, the scale, and what to expect at 10 m.
2. **Check** at the cross: pick its point in the check list. A blue ring appears on the floor where the page believes the
   point is. Aim the gold ring at the centre of the cross, tap "Mark". The big number is the error in cm. Three times, after
   stepping away and back. **Pass: 30 cm or less each time.** With a ruler, blue ring centre to cross centre should agree.
3. **Walk** a route of 20 m or more to a place and back to the cross. Note by eye: does the band stay in the corridor, do the
   turn chips come before the turns, did the voice and the buzz come, did "Look around slowly" appear and clear by itself.
4. **Check again** at the cross. The difference from step 2 is the drift of the phone's tracking over the walk.
5. Press "Copy log" and paste it into the notes.

Write down for each phone: model, Android and Chrome version; the pair used and its length; lock time (both tries) and any
refusal with its reason; scale; the three errors at the cross and the one after the walk; tracking losses and how long each
took to come back; voice yes or no, buzz yes or no; anything a visitor would not have understood.

Reading the result: errors about the size of the table row for the pair used mean the marks are about 3 cm good. Larger
everywhere: use a longer pair or save the scale. Good at first, bad after the walk: the phone's tracking drifts, so add a pair
half way and tell visitors to press the target button there.

## Demo mode: `ar.html?demo=1`

For a pitch that is not in the scanned place. Pick a place and the whole guidance screen runs: band, arrows, turn chip, voice,
buzz, plan chip, arrival card, "Another place". There is no lock. The walk is made up: it starts at the place farthest from
the one picked and moves along the route at walking pace (0.9 m/s, slower in a small room so it lasts about 12 s). A fixed
label on top says "Demo: not your real position" the whole time.

On an Android phone it runs in AR: the band lies on the real floor in front of the holder, who stands still and holds the
phone pointing ahead and a little down; the turns come to them. On other phones and on a laptop it draws the same band over
the plain camera picture (or a dark background if the camera is refused). The demo has its own start and its own tick
(`demoBegin`, `demoTick`, `startFlat`); the real flow does not read `?demo`, and the demo turns `?check` and `?operator` off.

## Checks on a laptop

```bash
node --test tests/browser/ar_core_test.mjs
```

17 tests: the lock maths, the refusals, the table above, doors and wall pairs, turns, progress, and a walked route with a detour.

```bash
node tests/browser/ar_sim.mjs <tour folder>
```

Writes `ar_sim.html` into the tour folder: the AR page inside an emulated AR session (IWER, Meta's open-source WebXR emulator,
MIT, loaded from unpkg when the page opens; nothing is installed). Serve the folder and open it; `W A S D Q E R F` move the
phone, `sim.aim(x, z)`, `sim.stand(x, z, degrees, tilt)` and `sim.lose(true)` in the console place it. With no window:

```bash
node scripts/site_look/cdp.mjs http://localhost:8791/ar_sim.html?check=1 --wait none --mobile --run steps.js --shot out.jpg
```

## What is checked, and what is not

Checked on 10 Dec in headless Chrome on the laptop (the live switch room's files, and a made-up 25 m corridor with two turns):

- the page loads with no script errors on desktop and phone size and shows "AR is not available on this device" with the
  button to the 3D tour;
- in the emulated AR session: both marks, a refused lock (marks on one spot), the lock itself (found the emulation's turn,
  shift and 3 % scale), the check readout (0 cm aimed exactly, 21 cm aimed 20 cm off in a world 3 % larger), turn chips in
  order, "Turn around", a new route after stepping 2 m off, tracking lost and back, arrival card, voice and buzz calls;
- demo mode, both ways of drawing, English and Hindi, another place, exit and start again;
- the operator page: two taps on the plan, the too-close refusal, the `anchors.json` text.

**Not checked: anything on a real phone.** The floor hit test, how well a person aims the ring, tracking drift, the camera
permission, speech voices (Hindi needs a Hindi voice on the phone), vibration, and how the overlay sits over the camera. The
picture-server path (`?server=`) was not run either.

## Known limits

- Door detection is not reliable enough to offer doors. `walls.json` only has a gap where the filmed walk crossed a wall, the
  gap is a fixed 0.9 m cut centred on the walk and not the measured posts, and a door never walked through (the switch room's
  main door) is a solid wall. 0.9 m is under the 1.5 m minimum in any case. The page offers wall ends and saved points instead.
- The order of the two marks is trusted. Marked the wrong way round, the band points the opposite way; the refusal for
  "outside the scan" catches it only when that puts the phone more than 2 m outside.
- One floor. The band is drawn on the level of the marks.
- A wall of the scan is as good as the scan: its ends can be 10 cm from the real corner. Saved points avoid that.

## For the sessions that own the other files

- `poi_overlay.js`: honour `index.html?to=<place id>` (call `routeTo(id)`), so "Show me in 3D" opens the route.
- `make_tour.py`: the tour's AR button still appears only when `ar_shape.bin` exists; the two-tap page does not need that file.
- `tests/v3/test_ar_check.py` still asks for the `geo-src` tag of the shape lock, so the page keeps that tag, unused.
