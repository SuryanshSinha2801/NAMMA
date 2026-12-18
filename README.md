<div align="center">

# NAMMA

**Turn one smartphone video of a room into a walkable, searchable 3D web app, with indoor navigation that routes around real obstacles.**

[![Live demo](https://img.shields.io/badge/Live%20demo-open%20the%20room-c46f2a?style=for-the-badge)](https://jarvis2801-namma-tour.static.hf.space/)
[![Round 2](https://img.shields.io/badge/Techfest%202026--27-Namma%20Space%20%C2%B7%20Round%202-1f1d1b?style=for-the-badge)](docs/ROUND2_POI_NAVIGATION.md)
[![Tests](https://img.shields.io/badge/navigation%20tests-16%20passing-2e7d32?style=for-the-badge)](tests/browser/poi_e2e.mjs)

![A real electrical switch room, reconstructed in 3D from one phone video](docs/img/round2/hero.jpg)

**[Open the live app](https://jarvis2801-namma-tour.static.hf.space/)** · [How it works](#how-it-works) · [Quick start](#quick-start) · [Repository map](#repository-map) · [Round 2 write-up](docs/ROUND2_POI_NAVIGATION.md)

</div>

---

## Final round: Techfest, IIT Bombay, 17 December 2026

Team Tron: Anas Razy, Farazuddin Khan, Raj Kamal Bhakat, Suryansh Sinha

| What | Link |
| --- | --- |
| Auditorium tour (the venue) | [Open](https://anasrazy1-namma-tour-5.static.hf.space/20261217-1405-86f73892667d7dc0384e/index.html?budget=6&showcollision=0&hpr=1) |
| Hall tour | [Open](https://anasrazy1-namma-tour-3.static.hf.space/20261215-1911-4c26ef911c6c6d837237/index.html?showcollision=0) |
| Switch room tour | [Open](https://anasrazy1-namma-tour.static.hf.space/20261211-1840-9517976a921baf7719ac/index.html) |
| Website | [anasrazy-namma.static.hf.space](https://anasrazy-namma.static.hf.space) |
| Presentation | [jarvis2801-namma-pitch.static.hf.space](https://jarvis2801-namma-pitch.static.hf.space/) |
| Raw videos | [Hugging Face dataset](https://huggingface.co/datasets/anasrazy/namma-final-submission/tree/main/raw_videos) |
| Android app | [APK 1.0.23](https://github.com/RazyAnas/NAMMA/releases/download/app-v1.0.23/namma-capture-1.0.23.apk) |
| Auditorium code | [`colab/real_scenes/auditorium`](colab/real_scenes/auditorium) |

## New in the final round: the phone's own sensors

Every iPhone video already stores, for each frame, which way the phone was pointing (from its gyroscope), how long the shutter was open and the lens focal length. We now read this data straight from the video file. There is nothing extra to install, carry or film: the same one video goes in.

| Where we use it | What it changes |
| --- | --- |
| **Picking frames** | Turning speed × shutter time predicts motion blur before a frame is even decoded, so only sharp frames are kept. |
| **Camera positions** | Rows of identical seats fool picture matching. The gyro already knows which way each frame faced, so wrong matches are thrown out, and frames are linked only through things that do not repeat. |
| **Joining two videos** | The rotation between the two recordings is found by a vote over many frame pairs. Both videos then make one model. |
| **Drift** | The small, slow gyro drift is corrected frame by frame with the pictures. |

**Result on the venue auditorium:** the old picture-only method put whole passes on the wrong seat row (16.8 dB on held-out frames). With the phone's sensors it reaches **22.9 dB**, and 23.6 dB for the sharper model: **about 6 dB better from the same video**, with no added hardware. Code: [`colab/real_scenes/auditorium/cameras`](colab/real_scenes/auditorium/cameras) (`frames.py`, `gyrotest.py`, `sfm.py`).

The **Android app** records the gyroscope, gravity and step sensors while you film. It coaches you live (too fast, too dark) and scores the take before uploading. The server accepts phone sensor bundles with ARCore camera positions as starting points ([`app/pipeline/stages/capture.py`](app/pipeline/stages/capture.py)).

**On phones, the tours now run smoothly too.** They draw without depth sorting and use a smaller picture while you move, then sharpen when you stop. On a mid-range Android phone this goes from 4–12 to about 50–68 frames a second. A how-to guide for visitors and admins is in [`docs/guide.pdf`](docs/guide.pdf).

## What it does

Open a link and you are standing inside a real room, filmed on a phone and rebuilt as a photorealistic 3D model. No install, no sign-in, any modern browser, laptop or phone.

- **Walk it like a game.** First-person <kbd>W</kbd><kbd>A</kbd><kbd>S</kbd><kbd>D</kbd> and mouse on the scanned floor, with collision; drone and orbit cameras; jump to any filmed spot.
- **Points of interest in 3D.** Places pinned on the real surfaces: doors, panel switches, safety items. Help pins open menu cards anchored in the scene.
- **Search that understands space.** `switch`, `take me to the window`, `nearest exit`, `near me`, `within 2 m of the main door`. Results are ranked by **walking** distance, not straight-line distance.
- **Routes that avoid obstacles.** A* on a walkable grid built from the scan. The route is drawn as a band with moving arrows on the floor, re-planned as you move. **Take me there** glides you along it.
- **Watch it re-plan.** Show the walkable area, drop a test obstacle on the floor plan, and the route bends round it instantly.
- **Ask NAMMA.** An AI assistant that sees your view, answers in your language (typed or spoken) and can walk you to a place. Search hands it any question the tour itself cannot answer.
- **Tag new places.** Admin mode (`?admin=1`): tap a spot in 3D, name it, save it for every visitor.

<table>
<tr>
<td width="50%"><img src="docs/img/round2/poi-route.jpg" alt="Route to a point of interest"><br><sub><b>Click a point of interest:</b> a walking route with distance and time</sub></td>
<td width="50%"><img src="docs/img/round2/spatial-search.jpg" alt="Spatial search"><br><sub><b>Spatial search:</b> "within 2 m of the main door", ranked by walking distance</sub></td>
</tr>
<tr>
<td><img src="docs/img/round2/obstacle-plan.jpg" alt="Obstacle on the floor plan"><br><sub><b>Obstacle-aware:</b> drop an obstacle and the route bends round it</sub></td>
<td><img src="docs/img/round2/drone-route.jpg" alt="Route in drone view"><br><sub><b>Drone view:</b> the same route on the real floor, around the obstacle</sub></td>
</tr>
<tr>
<td><img src="docs/img/round2/ask-namma.jpg" alt="Ask NAMMA"><br><sub><b>Ask NAMMA:</b> the assistant describes what it sees</sub></td>
<td><img src="docs/img/round2/admin.jpg" alt="Admin mode"><br><sub><b>Admin mode:</b> tap to place, name it, save for everyone</sub></td>
</tr>
</table>

## How it works

```mermaid
flowchart LR
  V["📱 Phone video"] --> F["Sharp frames"]
  Q["🧭 Phone sensors in the video<br/>gyro · shutter · lens"] --> F
  Q --> C
  F --> C["Camera poses<br/>matches + gyro"]
  C --> S["3D Gaussian splat<br/>(how it looks)"]
  C --> M["2DGS surface mesh<br/>(what is solid)"]
  M --> G["Walkable grid<br/>10 cm cells · 25 cm body radius"]
  S --> W["🌐 Web app"]
  G --> W
  P["Points of interest<br/>Morton-keyed spatial index"] --> W
  W --> R["Search · A* routes · Take me there · Ask NAMMA"]
```

| Stage | What happens |
| --- | --- |
| **Capture** | One uncut phone video, filmed per the [capture guide](docs/CAPTURE_GUIDE.md): slow, overlapping passes, every room and doorway. |
| **Reconstruct** | A GitHub Actions job runs the pipeline on a free Kaggle GPU: sharp frames, camera poses (SuperPoint + LightGlue + COLMAP), a photorealistic 3D Gaussian splat, a 2DGS surface mesh, and a QA report with held-out PSNR / SSIM / LPIPS. |
| **Walkable grid** | Every 10 cm floor cell with nothing between 0.15 m and 1.7 m within a 25 cm body radius is walkable, so walls, panels and furniture become obstacles automatically. |
| **Spatial index** | Places live in a 3D hash grid of 0.5 m cells keyed by 30-bit Morton codes: "within", "nearest" and "what did I click" read only nearby cells. |
| **Pathfinding** | A*, 8 directions, never cutting corners, with extra cost near obstacles so routes keep to open floor, then straightened along clear lines of sight. About 1 ms a route, so every search result gets its own route. |
| **Web app** | A static page (PlayCanvas / SuperSplat viewer) on a Hugging Face Space, with the floor plan, search, routes and assistant layered on top. |

## Quick start

**Try it:** open **https://jarvis2801-namma-tour.static.hf.space/** and type `nearest exit` in the search box.

**Run the navigation tests** (Node 18+, no browser, under a second):

```bash
git clone https://github.com/SuryanshSinha2801/NAMMA.git
cd NAMMA
node --test tests/browser/poi_e2e.mjs
```

**Build a tour locally** from a published one, with the current page code:

```bash
pip install huggingface_hub
python scripts/copy_tour.py anasrazy/namma-tour-2 20261127-1605-ec4a3a769690788628f7 out/tour --no-objects
python -m http.server 8000 --directory out/tour      # open http://localhost:8000
```

**Publish to your own Space:** run the **Deploy a NAMMA tour** workflow ([`deploy-tour.yml`](.github/workflows/deploy-tour.yml)) from the Actions tab. It needs an `HF_TOKEN` repository secret.

<details>
<summary><b>Reconstruct your own space</b> (cloud pipeline on a free Kaggle GPU)</summary>

<br>

The sample follows the production path with an isolated configuration at [`test/RUN.sample.json`](test/RUN.sample.json): it stages the included video as a private Kaggle dataset, trains on a Kaggle GPU and uploads results to a private Hugging Face dataset. The full, credential-safe walkthrough is in [`test/README.md`](test/README.md).

| Repository secret | Purpose |
| --- | --- |
| `KAGGLE_API_TOKEN` or `KAGGLE_TOKEN` | Kaggle dataset and kernel operations |
| `HF_TOKEN` or `HUGGINGFACE_WRITE_TOKEN` | Publishing results to Hugging Face |

A run publishes a timestamped folder: `source.json`, `sfm_report.json`, `full/model.ply`, `full/metrics.json`, `full/qa_sheet.jpg`, `mesh/mesh.glb` and the web-tour assets. Treat the QA sheet and metrics as release evidence: a finished job is not automatically a validated scene. Never commit credentials, tokens or private video.

</details>

<details>
<summary><b>Local FastAPI prototype</b> (laptop-first, separate from the cloud pipeline)</summary>

<br>

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
Set-Location viewer; npm install; npm run build; Set-Location ..
.\run.ps1
```

API at `http://127.0.0.1:8000/docs`, viewer at `http://127.0.0.1:8000/viewer/`. Tests: `python -m pytest -q`.

</details>

## Repository map

| Path | What it contains |
| --- | --- |
| [`colab/real_scenes/v3/`](colab/real_scenes/v3) | **Reconstruction pipeline**, run from GitHub Actions on Kaggle GPUs: frames, poses, splat and mesh training, QA, upload |
| [`colab/real_scenes/final/`](colab/real_scenes/final) | **Tour builder and every in-browser feature**: page, floor plan, walkable grid, points of interest, search, routes, assistant, AR guide. [`NOTES.md`](colab/real_scenes/final/NOTES.md) logs measured results |
| [`colab/real_scenes/auditorium/`](colab/real_scenes/auditorium) | **Final round venue**: camera positions from the phone's gyro, training, and the phone-ready tour pages |
| [`pitch/`](pitch) | The final pitch deck as a website (React and Vite, by Suryansh Sinha): `npm install`, then `npm run dev` |
| [`tours/switch-room/`](tours/switch-room) | Points of interest of the live room (`pois.json`) |
| [`scripts/`](scripts) | Tools; [`copy_tour.py`](scripts/copy_tour.py) builds and publishes a tour |
| [`agent_worker/`](agent_worker) | Secure relay for Ask NAMMA (Cloudflare Worker): keeps the AI key server-side, enforces daily limits |
| [`.github/workflows/`](.github/workflows) | One-click jobs: [`deploy-tour.yml`](.github/workflows/deploy-tour.yml), [`deploy-agent.yml`](.github/workflows/deploy-agent.yml), [`namma-v3.yml`](.github/workflows/namma-v3.yml) and more |
| [`tests/`](tests), [`test/`](test) | Automated tests (navigation, tour page, pipeline) and the sample run with data |
| [`docs/`](docs) | Capture guide, Round 2 write-up, pipeline hand-off, research notes and the [user and admin guide](docs/guide.pdf) |
| [`viewer/`](viewer), [`app/`](app), [`site/`](site) | Standalone Three.js viewer, local FastAPI prototype, project website |
| [`research/`](research), [`experiments/`](experiments), [`pipeline_cpu/`](pipeline_cpu) | Earlier experiments, kept for reference |

**Navigation core**, in `colab/real_scenes/final/`:

| File | Role |
| --- | --- |
| [`poi_core.js`](colab/real_scenes/final/poi_core.js) | The engine with no UI: spatial index, walkable grid, A*, smoothing, spatial-query parser, obstacles. Runs in the page and in the tests |
| [`poi_overlay.js`](colab/real_scenes/final/poi_overlay.js) | What you see: pins, search, route band, Take me there, floor-plan tools, admin mode |
| [`navgrid.py`](colab/real_scenes/final/navgrid.py) | Builds the walkable grid (`nav.json`) from the scanned collision mesh |
| [`make_tour.py`](colab/real_scenes/final/make_tour.py) | Assembles the tour page: viewer settings, floor plan, search, help cards |
| [`agent_overlay.js`](colab/real_scenes/final/agent_overlay.js) | The Ask NAMMA panel: chat, voice and actions |

## Documentation

- [Round 2: points of interest and navigation](docs/ROUND2_POI_NAVIGATION.md): how to try it, how it works, tests
- [Capture guide](docs/CAPTURE_GUIDE.md): how to film a space so it reconstructs well
- [Pipeline hand-off](docs/HANDOFF_V3.md): the v3 pipeline, how runs are started and collected, results
- [Sample run](test/README.md): reproduce a reconstruction end to end

## Team Tron

| Member | GitHub |
| --- | --- |
| **Anas Razy** | [@RazyAnas](https://github.com/RazyAnas) · [RazyAnas/NAMMA](https://github.com/RazyAnas/NAMMA) |
| **Farazuddin Khan** | |
| **Raj Kamal Bhakat** | |
| **Suryansh Sinha** | [@SuryanshSinha2801](https://github.com/SuryanshSinha2801) · main repository |

## Built with

[PlayCanvas](https://github.com/playcanvas/engine) and [SuperSplat viewer](https://github.com/playcanvas/supersplat-viewer) · [splat-transform](https://github.com/playcanvas/splat-transform) · [gsplat](https://github.com/nerfstudio-project/gsplat) · [2D Gaussian Splatting](https://github.com/hbb1/2d-gaussian-splatting) · [COLMAP](https://github.com/colmap/colmap) · [hloc](https://github.com/cvg/Hierarchical-Localization) with SuperPoint and LightGlue · [Transformers.js](https://github.com/huggingface/transformers.js) and CLIP · Google Gemini API · Cloudflare Workers · Hugging Face Spaces · Kaggle · GitHub Actions

## License and use

Copyright (c) 2026 Team Tron. **All rights reserved.** This is proprietary software, not open source. No one may use, copy, modify, distribute or build on any part of it without written permission from all of its authors, and that includes copying, scraping or replicating it with AI tools, bots or web scrapers. Using it with AI is forbidden: no training, no indexing, no scraping, and no AI assistants reading or extracting its code, settings or scores. Only the Techfest 2026-27 Namma Space organisers and judges may view, run and evaluate it, and only to judge the competition. See [LICENSE](LICENSE) for the full terms. Third-party tools and models keep their own licences, listed in [CREDITS.md](CREDITS.md).
