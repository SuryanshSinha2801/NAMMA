<div align="center">

# NAMMA

**Film a room on your phone. Get a walkable, searchable 3D tour in the browser, with routes that go around real obstacles.**

[![Open the auditorium](https://img.shields.io/badge/Open-the%20auditorium-c46f2a?style=for-the-badge)](https://anasrazy1-namma-tour-5.static.hf.space/20261217-1405-86f73892667d7dc0384e/index.html?budget=6&showcollision=0&hpr=1)
[![Techfest 2026-27](https://img.shields.io/badge/Techfest%202026--27-Final%20round-1f1d1b?style=for-the-badge)](docs/ROUND3_LOG.md)
[![Guide](https://img.shields.io/badge/How%20to%20use-guide.pdf-2e7d32?style=for-the-badge)](docs/guide.pdf)

![The venue auditorium, rebuilt in 3D from two iPhone videos](docs/img/round3/auditorium.jpg)

[Links](#links) · [Use it](#use-it) · [Pipeline](#pipeline) · [Phone sensors](#new-in-round-3-the-phones-own-sensors) · [Where is what](#where-is-what) · [How it connects](#how-the-parts-connect) · [Run it](#run-it)

</div>

## Links

Team Tron: Anas Razy ([@RazyAnas](https://github.com/RazyAnas)), Farazuddin Khan, Raj Kamal Bhakat, Suryansh Sinha ([@SuryanshSinha2801](https://github.com/SuryanshSinha2801)). Final round, Techfest, IIT Bombay, 17 December 2026.

| What | Link |
| --- | --- |
| Auditorium tour (the venue) | [Open](https://anasrazy1-namma-tour-5.static.hf.space/20261217-1405-86f73892667d7dc0384e/index.html?budget=6&showcollision=0&hpr=1) |
| Hall tour (its doors lead into the auditorium) | [Open](https://anasrazy1-namma-tour-3.static.hf.space/20261215-1911-4c26ef911c6c6d837237/index.html?showcollision=0) |
| Switch room tour | [Open](https://anasrazy1-namma-tour.static.hf.space/20261211-1840-9517976a921baf7719ac/index.html) |
| How to use, for visitors and admins | [docs/guide.pdf](docs/guide.pdf) |
| Website · Presentation | [anasrazy-namma.static.hf.space](https://anasrazy-namma.static.hf.space) · [jarvis2801-namma-pitch.static.hf.space](https://jarvis2801-namma-pitch.static.hf.space/) |
| Raw videos | [Hugging Face dataset](https://huggingface.co/datasets/anasrazy/namma-final-submission/tree/main/raw_videos) |
| Android Capture app | [APK 1.0.23](https://github.com/RazyAnas/NAMMA/releases/download/app-v1.0.23/namma-capture-1.0.23.apk) |

## Use it

Open a link in Chrome, Edge or Safari, on a laptop or a phone. There is nothing to install and no sign-in. Press **Start exploring**, then **Walk**.

- **Move:** <kbd>W</kbd><kbd>A</kbd><kbd>S</kbd><kbd>D</kbd> and the mouse, or the joystick on a phone. Walls and seats stop you.
- **Find a place:** type `stage`, `nearest exit` or `within 2 m of the stage`. Results are ranked by walking distance. **Take me there** walks you along the route.
- **Guided tour:** visits every place and reads its note aloud.
- **Ask NAMMA:** ask by typing or talking, in English and 9 Indian languages. It sees your view and can walk you somewhere.
- **Also:** floor plan, measuring tape, an AR route on Android phones, and doors that open the next tour.
- **Slow on a phone?** Keep **Fast** on (orange). The auditorium and hall open that way on phones.
- **Admin:** add `?admin=1` to the link to add, move or delete places and save them for everyone. This needs a Hugging Face account with write access.

<table><tr>
<td width="40%"><img src="docs/img/round3/route.jpg" alt="Route to a place"><br><sub>A route on the real floor, with distance and time</sub></td>
<td width="40%"><img src="docs/img/round3/admin.jpg" alt="Admin mode"><br><sub>Admin mode: tap to place, name it, save it</sub></td>
<td width="20%"><img src="docs/img/round3/phone.jpg" alt="On a phone"><br><sub>On a phone</sub></td>
</tr></table>

## Pipeline

```mermaid
flowchart LR
  V["📱 Phone video"] --> I["Private inbox<br/>HF dataset namma-inbox"]
  I --> J["GitHub Actions job<br/>inbox.yml · rent.yml · kaggle-run.yml"]
  J --> G["GPU: free Kaggle or rented<br/>v3/run.py"]
  G --> R
  Q["🧭 Phone sensors in the video<br/>gyro · shutter · lens"] --> AU["Venue solve and training<br/>auditorium/cameras"] --> R["Results<br/>HF dataset namma-v3-out/&lt;run&gt;"]
  R --> T["Tour builder<br/>final/make_tour.py"]
  T --> P["Public tour<br/>HF Space namma-tour-N"]
```

| Step | What happens | Files |
| --- | --- | --- |
| 1. Film | One slow video per room, filmed as the [capture guide](docs/CAPTURE_GUIDE.md) says | Android app, or `scripts/venue_upload.py` for big iPhone files (the website runs the same steps on your own Kaggle) |
| 2. Upload | The video goes in parts to a private Hugging Face dataset (`namma-inbox`). A small trigger file starts a GitHub job | `v3/inbox.py`, `inbox.yml`, `stage-videos.yml` |
| 3. Reconstruct | On a GPU: sharp frames, camera positions (ALIKED + LightGlue + COLMAP), 3D Gaussian splat training, then a quality check on left-out frames | `v3/gh_run.py` sends `v3/run.py` to the GPU |
| 4. Store | Model, cameras, scores and the QA sheet go to the private dataset `namma-v3-out/<YYYYMMDD-HHMM>` | `v3/gh_run.py` |
| 5. Build the tour | Start view and spots, a compressed or streamed model, collision, a walkable grid (10 cm cells), places, voice and the AR page | `final/make_tour.py`, `final/navgrid.py` |
| 6. Publish | Upload to a random folder of a public static Hugging Face Space. The link is saved only in the private results | `v3/tour_publish.py`, `tour-publish.yml`, `venue-tour.yml` |

`v3/` and `final/` are short for `colab/real_scenes/v3/` and `colab/real_scenes/final/`. The app and the website start their jobs on branch `round3/finale`.

## New in Round 3: the phone's own sensors

Every iPhone video already stores, for each frame, which way the phone was pointing (from its gyroscope), the shutter time and the lens focal length. We read this straight from the video file. There is nothing extra to install, carry or film.

| Where we use it | What it changes |
| --- | --- |
| **Picking frames** | Turning speed × shutter time predicts motion blur before a frame is decoded, so only sharp frames are kept |
| **Camera positions** | Rows of identical seats fool picture matching. The gyro knows which way each frame faced, so wrong matches are dropped, and frames are linked only through things that do not repeat |
| **Two videos, one model** | The rotation between the two recordings is found by a vote over many frame pairs |
| **Drift** | The small, slow gyro drift is corrected frame by frame against the pictures |

**Result:** the picture-only solve put whole passes on the wrong seat row (16.8 dB on left-out frames). The gyro solve fixes that and joins both videos into one model (22.9 dB, and 23.6 dB for the sharper version; see the [log](docs/ROUND3_LOG.md)). The live auditorium tour is built on it. These scripts are run by hand; the automatic pipeline does not use the gyro yet. Code: [`colab/real_scenes/auditorium/cameras`](colab/real_scenes/auditorium/cameras) (`frames.py`, `gyrotest.py`, `sfm.py`).

**On phones, the auditorium and hall tours now run smoothly.** They draw without depth sorting and use a smaller picture while you move, then sharpen when you stop. On a mid-range Android phone this goes from 4–12 to about 50–68 frames a second (`auditorium/page/patch_hq.py`).

## Where is what

| Folder | What it holds |
| --- | --- |
| [`colab/real_scenes/v3/`](colab/real_scenes/v3) | **Reconstruction pipeline:** the GPU job (`run.py`), job runner (`gh_run.py`), inbox, rented GPUs (`rent_gpu.py`), publisher (`tour_publish.py`), job settings (`*.json`) |
| [`colab/real_scenes/final/`](colab/real_scenes/final) | **The tour page:** builder (`make_tour.py`), navigation engine (`poi_core.js`), places, search and routes (`poi_overlay.js`), guided tour (`guide_overlay.js`), Ask NAMMA (`agent_overlay.js`), interface (`ui_skin.*`), AR page (`ar_page.html`, `ar_core.js`), walkable grid (`navgrid.py`) |
| [`colab/real_scenes/auditorium/`](colab/real_scenes/auditorium) | **The venue:** gyro-based camera solve and training (`cameras/`), streamed and phone pages (`page/`) |
| [`.github/workflows/`](.github/workflows) | One job per step, started by a trigger file or by hand (see below) |
| [`app/android/`](app/android) | **Capture app:** films with spoken tips, uploads in parts, starts the job and shows "Open the 3D tour" when done |
| [`site/`](site) | **Website:** each visitor runs the pipeline on their own Hugging Face and Kaggle accounts |
| [`agent_worker/`](agent_worker) | **Ask NAMMA relay** (Cloudflare Worker): keeps the Gemini key off the page; 200 Gemini calls a day in all, 10 a minute per visitor |
| [`pitch/`](pitch) | The final presentation as a website (React and Vite) |
| [`scripts/`](scripts) | Tools, for example `copy_tour.py` (a published tour with the current page code) and `venue_upload.py` |
| [`app/`](app), [`viewer/`](viewer) | Local FastAPI server with a step-by-step pipeline API and the phone studio; a standalone Three.js viewer |
| [`tests/`](tests), [`test/`](test) | Navigation, website, relay and pipeline tests; a sample run |
| [`docs/`](docs) | [Round 3 log](docs/ROUND3_LOG.md), [guide](docs/guide.pdf), [capture guide](docs/CAPTURE_GUIDE.md), [Round 2 write-up](docs/ROUND2_POI_NAVIGATION.md), [pipeline API](docs/PIPELINE_API.md) |
| [`research/`](research), [`experiments/`](experiments), [`pipeline_cpu/`](pipeline_cpu) | Earlier experiments, kept for reference |

**Workflows that matter most:** `inbox.yml` (app video to tour) · `stage-videos.yml` (big laptop videos into the inbox) · `fast.yml` and `kaggle-run.yml` (free Kaggle GPU) · `rent.yml` (rented GPU; `gpu-sweep.yml` stops forgotten machines) · `tour-publish.yml` and `venue-tour.yml` (build or rebuild a tour from stored results) · `deploy-tour.yml` (copy a tour to your own Space) · `deploy-agent.yml` (Ask NAMMA relay) · `android-app.yml` (build the APK) · `site.yml` (website).

## How the parts connect

```mermaid
flowchart TB
  APP["Android app"] -- "video in parts" --> INBOX[("namma-inbox<br/>private dataset")]
  APP -- "trigger file" --> GH["GitHub Actions"]
  GH -- "run.py" --> GPU["Kaggle or rented GPU"]
  INBOX --> GPU
  GPU --> OUT[("namma-v3-out<br/>private results")]
  OUT --> GH2["make_tour.py + tour_publish.py"]
  GH2 --> SPACE[("namma-tour-N<br/>public Space")]
  GH2 -- "status: done + link" --> INBOX
  SPACE --> PAGE["Tour page in the browser"]
  PAGE -- "Ask NAMMA" --> RELAY["agent_worker relay"] --> GEM["Gemini"]
  PAGE -- "admin save: pois.json" --> SPACE
  PAGE -- "door" --> SPACE
```

- The **website** skips GitHub: it sends the same `run.py` to the visitor's own Kaggle account as a notebook, which also builds the tour. **Big laptop videos** go in through `venue_upload.py` and `stage-videos.yml`, and a `rent.yml` job then reads them.
- The **tour page** loads its files from its own folder: the model, `settings.json`, `nav.json` (walkable grid), `pois.json` (places), `agent.json` (relay address), `voice/` and `ar.html`. Without `nav.json` there are no routes, and without `pois.json` there are no places. The 3D view works either way.
- **Admin mode** saves `pois.json` straight back to the Space, and visitors see it about a minute later.
- **Secrets** (names only): `KAGGLE_API_TOKEN`, `HF_TOKEN`, `HUGGINGFACE_FINE_TOKEN` (tour Spaces), `GEMINI_API_KEY`, `GPU_API` / `AICLOUD_GPU_API` (rented GPUs), `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` (relay).

## Run it

Tests, with Node 18+ and nothing to install:

```bash
git clone https://github.com/RazyAnas/NAMMA.git && cd NAMMA
node --test tests/browser/poi_e2e.mjs tests/browser/agent_worker.test.mjs tests/browser/site_api.test.mjs
```

A published tour on your laptop, with the current page code (needs `pip install huggingface_hub numpy`; add the Ask NAMMA relay address as a fourth argument to keep the assistant):

```bash
python scripts/copy_tour.py anasrazy1/namma-tour-3 20261215-1911-4c26ef911c6c6d837237 out/tour --no-objects
python -m http.server 8000 --directory out/tour
```

Reconstruct your own room: sign in on the [website](https://anasrazy-namma.static.hf.space) and upload the video. It runs on your own free Kaggle GPU and keeps the tour in your Hugging Face account. For the GitHub route, follow [`test/README.md`](test/README.md): set the `KAGGLE_API_TOKEN` and `HF_TOKEN` secrets, then push a run config whose `source` is your video. Pitch deck: `cd pitch && npm install && npm run dev`.

## Built with

[PlayCanvas](https://github.com/playcanvas/engine) and [SuperSplat viewer](https://github.com/playcanvas/supersplat-viewer) · [splat-transform](https://github.com/playcanvas/splat-transform) · [gsplat](https://github.com/nerfstudio-project/gsplat) · [2D Gaussian Splatting](https://github.com/hbb1/2d-gaussian-splatting) · [COLMAP](https://github.com/colmap/colmap) · [hloc](https://github.com/cvg/Hierarchical-Localization) with SuperPoint and LightGlue · [Transformers.js](https://github.com/huggingface/transformers.js) and CLIP · Google Gemini API · Cloudflare Workers · Hugging Face Spaces · Kaggle · GitHub Actions

## License and use

Copyright (c) 2026 Team Tron. **All rights reserved.** This is proprietary software, not open source. No one may use, copy, modify, distribute or build on any part of it without written permission from all of its authors, and that includes copying, scraping or replicating it with AI tools, bots or web scrapers. Using it with AI is forbidden: no training, no indexing, no scraping, and no AI assistants reading or extracting its code, settings or scores. Only the Techfest 2026-27 Namma Space organisers and judges may view, run and evaluate it, and only to judge the competition. See [LICENSE](LICENSE) for the full terms. Third-party tools and models keep their own licences, listed in [CREDITS.md](CREDITS.md).
