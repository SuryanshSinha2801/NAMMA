# NAMMA pitch deck: what was built and checked (ten-slide version, 17 Dec 2026)

- **What it is:** 10 slides, 16 presses from the first to the last. Start with the team; filming SOP; pipeline 1 (4 steps) and 2 (3 steps); places, AI
  assistant and navigation on one slide (3 steps); performance matrix; challenges; the harder ones; limits and scale; end. Order and steps: `src/deck/slides.ts`.
  No slide says who speaks: the team is on the first slide only, in alphabetical order. The progress bar is gone, four buttons are left.
- **Presenting:** right arrow, Page Down, Space, a clicker or one wheel turn does the next step, then the next slide; left arrow or Page Up goes back.
  O shows all slides, F fills the screen. The address keeps the place, so a reload stays on the slide (`#features/1`).
- **Files:** `Ends.tsx` (first, last), `Sop.tsx`, `Pipeline.tsx`, `Features.tsx`, `Results.tsx` (matrix, challenges, the harder ones, limits); engine `Deck.tsx`; look
  `deck.css` (1rem = 10 pixels of a 1600x900 slide). Colours mean kinds of work: orange filming, blue cameras, yellow the model, green the visit.
- **Run:** `npm install`, `npm run dev` (port 5199) or `npm run build`. `dist-one/index.html` is the whole deck in one file and needs no internet.
- **Live:** https://jarvis2801-namma-pitch.static.hf.space/ ; publish with `scripts/publish_space.py` (its head says how).
- **Links:** `pitch/.env.local` (not in git) holds `VITE_TOUR_URL` and, for the code on the last slide, `VITE_TOUR_QR`: run `python scripts/qr.py` after changing the address.

Where the numbers come from (`docs/ROUND3_LOG.md` in RazyAnas/NAMMA). Each column of the matrix is one run: our room = run 7, 12 Dec (416 of 420, 30.09 dB
exposure-fair, 92 min; its 190 routes were walked on 10 Dec on the earlier model of the same room); house = run 8, 12 Dec, the public DL3DV test video, not
ours (900 of 1,000, 24.60 dB, 246 min including the tour); hall = the rebuild of 16 Dec (1,499 of 1,500, 29.0 dB, 286 min, Rs 133; 2,522 routes checked on
17 Dec). The auditorium model is not on the slides: its camera solve was not sound when this was written.
The harder ones (added 17 Dec, afternoon): doppelgangers = prep `venue-chunks` (98.5 % of 2,221 close pairs of different passes share 20+ points); mirrors = a
marked mirror becomes solid (tests only, no tour has one marked yet), swapping in the reflection scored worse (30.6 -> 15.7 dB in the mirror); unfilmed spot = run 18
(22.03 -> 37.42 dB at the spot; the hole was cut by us and the clip is from the same video); big models = faint splats 77 % (run 20261216-0458) -> 1.5 %
(30,461 of 2 M, run 20261216-2138) after the opacity regulariser was switched off; floaters = run 17 (239,882 of 1 M splats removed, 27.270 -> 27.265 dB).
The 43 matches were found with SIFT, not ALIKED and LightGlue; the slide says so. The 30, 300 and 3,000 blob pictures are flat drawings.
The routes on pipeline 2 are planned live between ten spots of the room, they are not the 190 of the test. Building and campus are marked "Next".

Fixed on the way: a blank page at random when a slide with a moving picture opened (the first animation frame can carry a time before the clock was read;
`use.ts`). It was in the earlier deck too. `src/data/` was never in git, so a fresh clone could not build the deck; it is now.

Checked (Chrome, laptop): every step at 1280x720, 1440x900, 1920x1080, 1024x768 and 390x844 (`scripts/page_shots.mjs`): no text outside its slide or box, no
console errors. Keys, wheel, buttons, all slides, stages, sliders, dragging, less motion, the one file without internet: `scripts/deck_test.mjs`, all
passed. 72 fresh openings of the moving slides: no crash.
Not passed: `film.mjs --gate` on the product demo, as before; only its window is shorter here.
Not checked: a real projector, a clicker, a real phone, Safari, Firefox; a rehearsal with the speakers; a fresh-eye review (stageshow's `review.md`).
