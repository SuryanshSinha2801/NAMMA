# Credits and licences

NAMMA is the team's own work: the capture guide, the pipeline that turns a phone video into a walkable tour, the tour page
(places, search, routes, measure, AR) and the website. It stands on the open-source tools and models below. Each line was
checked on 10 December 2026 against the project's own repository or model card (GitHub licence field, Hugging Face model
card); "where" says which part of NAMMA uses it.

Round 3 rule 4 asks for original work, with third-party tools credited and their licences followed. This file is that list.

## In every tour (code that reaches the visitor's browser)

| Tool | Licence | Where |
|---|---|---|
| PlayCanvas engine | MIT | 3D rendering in the tour page |
| SuperSplat viewer (`@playcanvas/supersplat-viewer` 1.42) | MIT | the viewer the tour page is built on; its interface code is used as it is |
| splat-transform (`@playcanvas/splat-transform`) | MIT | makes the scene file and its streamed levels (build time) |
| esbuild | MIT | makes the viewer script smaller (build time) |
| CLIP ViT-B/32 (OpenAI), browser copy `Xenova/clip-vit-base-patch32` | MIT (OpenAI CLIP repository) | text half of "find anything" search, in the page |
| Transformers.js (`@huggingface/transformers`) | Apache-2.0 | runs that search model in the browser |
| `@huggingface/hub` | MIT | saves the admin's places to the tour (admin mode only) |
| Lucide icons (lucide.dev), paths redrawn at 24 px | ISC | the tour's toolbar and buttons (interface v2, `final/ui_skin.js`) |
| Microsoft Rocketbox avatar `Male_Adult_01` with the `m_idle_breathe_01` and `m_walk_neutral_01` clips (github.com/microsoft/Microsoft-Rocketbox) | MIT | the optional walking guide (`avatar.glb`, Settings > Walking guide); converted with Blender 4.2 (GPL, build time only) and gltf-transform (MIT, build time) |

## Building a tour (runs on Kaggle and GitHub runners; nothing of it is shipped to visitors)

| Tool | Licence | Where |
|---|---|---|
| gsplat 1.5.3 | Apache-2.0 | trains the Gaussian splat |
| COLMAP / pycolmap | BSD-3-Clause (the project's own licence text) | camera solve |
| hloc (Hierarchical-Localization) | Apache-2.0 | camera solve: pairs, matching, mapping |
| ALIKED | BSD-3-Clause | image features for the camera solve |
| LightGlue | Apache-2.0 | feature matching |
| NetVLAD | MIT | finds frames of the same place (loop closure) |
| SAM 2.1 (`facebook/sam2.1-hiera-large`) | Apache-2.0 | object masks |
| Grounding DINO (`IDEA-Research/grounding-dino-tiny`) | Apache-2.0 | finds a named thing in a frame |
| CLIP ViT-B/32 | MIT | image half of the search index |
| Qwen2.5-VL-3B-Instruct | **Qwen Research licence (not a commercial-use licence)** | names objects; checks an AI-found place. See "Open point" below |
| PyTorch | BSD-3-Clause | all training and models |
| NumPy, SciPy | BSD-3-Clause | maths |
| OpenCV | Apache-2.0 | frames, images |
| trimesh | MIT | collision mesh |
| fast-simplification | MIT | thins the collision mesh |
| plyfile | GPL-3.0 | reads and writes model files at build time only; not part of anything shipped |
| Playwright | Apache-2.0 | the automatic check of a published tour |
| huggingface_hub, Kaggle API | Apache-2.0 | uploads, starting runs |

## Services

| Service | Use |
|---|---|
| Kaggle notebooks (2 x T4, free tier) | training |
| GitHub Actions | starts and collects every run |
| Hugging Face Spaces and Datasets | hosts the tours and the run results |
| Google Gemini API (through our own Cloudflare Worker relay) | the in-tour assistant |

## Design references

The interface was built against these products as references for layout and behaviour. No logo, icon, picture or wording of
theirs is used: Google Maps indoor Live View, Apple Maps, Mappedin, MazeMap, Matterport, Scaniverse, RealityScan. The
SuperSplat viewer's interface is MIT-licensed and is used directly. Interface v2 (14 Dec 2026, `docs/UI_V2.md`) follows written
guidance only: Matterport's July 2026 Showcase update (one labelled toolbar), Apple's Human Interface Guidelines (Materials) and
Emil Kowalski's animation notes (emilkowal.ski).

## Open point

`Qwen/Qwen2.5-VL-3B-Instruct` is published under the Qwen Research licence, which does not allow commercial use (the
7B model of the same family is Apache-2.0). A comment in `colab/real_scenes/final/ai_find.py` called it Apache-2.0; that was
wrong. For the competition it is research use and is credited here. Before any commercial use it has to be replaced by an
Apache-2.0 model (for example Qwen2.5-VL-7B-Instruct, which needs more GPU memory than one T4 has at full precision); that
swap has not been made or tested.

## Not used

Nothing from Niantic's or Scaniverse's application binaries or from 8th Wall's tracking engine is in this repository or
in the tours. The pipeline that builds the Round 3 tours (presets `fast`, `quality`, `best`) uses no model with a
non-commercial licence other than the one named above. Older experiments kept under `experiments/` and some `*_gh.py`
trial scripts tried other models; they are not part of that pipeline.

## Website (16 Dec 2026)
- Plus Jakarta Sans, (c) 2020 The Plus Jakarta Sans Project Authors, SIL Open Font License 1.1: `site/fonts/OFL.txt`.
