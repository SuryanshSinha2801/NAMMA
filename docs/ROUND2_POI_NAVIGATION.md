# Techfest Round 2: POIs and navigation

**Live web app:** https://jarvis2801-namma-tour.static.hf.space/
**Branch:** [`round2/poi-navigation`](https://github.com/SuryanshSinha2801/NAMMA/tree/round2/poi-navigation)
**Demo video:** `NAMMA_Round2_demo.mp4` in the Round 2 Drive folder

The live app is a real switch room (electrical panel room) reconstructed from a phone video as a 3D Gaussian splat. It runs in
any modern browser, desktop or phone, with no install. Everything below works on that link.

## Try it in two minutes

| Do this | What you see |
| --- | --- |
| Click a **pin** in the 3D view (e.g. *Main door*) | A walking route appears as a band with moving arrows on the floor, and as a line on the floor plan, with its length and walking time |
| Type **`nearest exit`** in the search box (bottom) | A spatial search: the nearest exit by *walking* distance, the search circle drawn on the floor and on the plan |
| Type **`within 2 m of the main door`**, **`near me`**, **`panels near spot 5`**, **`closest safety`** | Places within that distance of you, of a place or of a filmed spot, ranked by walking distance |
| Type a request: **`take me to the window`**, **`where is the light switch`** | The request words are dropped and the place is found; Enter routes there |
| Type a question nothing in the tour answers: **`what is this room used for`** | Enter passes it to the assistant (Ask NAMMA, Gemini, which sees the current view), which answers and can act: walk you to a place, open a help card |
| Press **Enter** or click a result, then **Take me there** | The camera turns to the place and glides along the route, stopping where a person would stand to look at it |
| Open the floor plan (top left, expand) and switch on **Walkable area** | The floor the route planner may use, brighter where it is further from obstacles |
| **Add obstacle**, then click the plan on the route | The route goes round the obstacle at once, in the 3D view and on the plan. **Clear obstacles** restores it |
| Click **any point** of the floor plan | A route to that exact point |
| Click the yellow **?** pins (*Panel safety*, *Using this tour*) | A help card anchored to that place in 3D |
| Open with **`?admin=1`** (there is no editor button for visitors) | Admin mode: tap to place a POI on the surface you tap, name it, choose its kind, write a help card, save it for every visitor |

## What is in the room: 14 tagged POIs

Every POI was placed by casting a ray from a camera view onto the room's collision surface, then checked by rendering the pin
back into the 3D view next to its object. Names come from what is written on the equipment itself (*From RM-1*, *To PDB-1*,
*To PSMB*); nothing is guessed. Earlier, an automatic object detector labelled the cable trays "computer tower" and the panels
"cabinet". Those labels were wrong, so that layer is off.

| POI | Kind | Where |
| --- | --- | --- |
| Main door | exit | double door, west wall |
| Light switch | other | wall switch beside the door |
| Incomer From RM-1, Incomer From RM-2 | appliance | incomer switches of the two panel boards |
| Feeder To PDB-1 | appliance | outgoing feeder switch |
| Stabiliser | appliance | added by the owner in admin mode |
| To PSMB box | appliance | box below the vertical cable tray |
| Vertical cable tray, Vertical cable riser | other | cable routes, floor to ceiling |
| Window | other | barred window, east wall |
| Rubber mat | safety | insulating mat in front of the panels |
| Raised plinth | safety | concrete plinth by the door (trip hazard) |
| Panel safety, Using this tour | help | 3D help cards |

The file is [`tours/switch-room/pois.json`](../tours/switch-room/pois.json). Each entry carries its position in room metres,
its kind, a note, its **Morton cell key** (spatial-index cell) and its **approach**: the walkable floor cell beside it where a
route ends.

## How it works

```mermaid
flowchart LR
  V[phone video] --> S[3D Gaussian splat<br/>+ 2DGS mesh]
  S --> C[collision mesh]
  C --> G["walkable grid (navgrid.py)<br/>0.1 m cells, body radius 0.25 m,<br/>obstacles 0.15-1.7 m high"]
  P[POIs: pois.json] --> I["spatial index<br/>3D hash grid, Morton keys"]
  Q[search box] --> SP[parseSpatial] --> I
  I --> A["A* on the grid<br/>clearance cost, no corner cutting"]
  G --> A
  O[test obstacles] --> G2[grid copy with<br/>blocked discs] --> A
  A --> SM[line-of-sight smoothing] --> R["route: floor band + arrows (3D),<br/>line (plan), distance, time"]
```

### Spatial indexing and POI tagging ([`poi_core.js`](../colab/real_scenes/final/poi_core.js))
- **`SpatialIndex`**: a 3D hash grid with 0.5 m cells keyed by a 30-bit Morton (Z-order) code. Points (POIs) and boxes (objects)
  are both supported; a box is listed in every cell it touches.
  - `within(p, r)` reads only the cells the sphere touches, clipped to the box that holds items.
  - `nearest(p)` grows rings of cells outwards and stops once nothing closer can exist, or once the circle holds every item.
  - `rayPick(o, d)` walks cells along a ray (3D DDA) for "what did I click".
  - All three are checked against brute force in the tests.
- The Python side ([`navgrid.py`](../colab/real_scenes/final/navgrid.py)) writes the same Morton key into `pois.json`, and a
  test proves both sides agree.
- **Tagging**: admin mode places a POI on the first surface the tap ray meets (collision mesh, or another POI or object). A POI has
  a name, one of 10 kinds (`exit`, `safety`, `help`, `appliance`, ...), a note and an optional help-card text.

### Spatial search ([`parseSpatial`, `matchWords`](../colab/real_scenes/final/poi_core.js); UI in [`poi_overlay.js`](../colab/real_scenes/final/poi_overlay.js))
- Plain words ("switch", "psmb") search names, kinds and notes. Places are listed nearest-first with their walking distance.
  Requests in front are dropped (`take me to`, `go to`, `where is`, `show me` ...: `cleanQuery`).
- **The tour's own answer comes first; nothing matching goes to the assistant.** When no place, spot or spatial result fits,
  Enter sends the question to Ask NAMMA (Gemini with a picture of the view; the key stays on a Cloudflare relay). The
  assistant uses the same tools (route to a place, open a help card) and never pins a second copy of an existing place.
- Spatial questions are parsed into `{kind: nearest | within, r, anchor: me | a place | a spot, what}`:
  - `near me`, `nearby`
  - `nearest exit`, `closest panel to the main door`
  - `within 2 m`, `in 50 cm`, `safety within 1.5 m of spot 3`
  - `panels near the main door`
- The spatial index gives the candidates. **Each candidate is then routed with A\*, and results are ranked by walking distance**,
  not straight-line distance: a place behind the panel line is further than it looks.
- The search circle is drawn on the floor in the 3D view and on both floor plans, and the places found are lit.

### Pathfinding ([`astar`, `smooth`, `route`](../colab/real_scenes/final/poi_core.js))
- **Walkable grid**: built from the reconstructed collision mesh. A cell is walkable if there is floor under it and nothing between
  0.15 m and 1.7 m within a 0.25 m body radius. Switch room: 80 x 50 cells of 0.1 m, 1,180 walkable.
- **A\***: 8-connected with an octile heuristic. It never cuts a corner diagonally, and steps cost more within 0.4 m of an
  obstacle (a chamfer distance field), so routes keep to the middle of free floor instead of scraping panels.
- **Smoothing**: from each kept cell, jump to the furthest later cell in straight sight. The shortcut must keep the clearance of
  the stretch it replaces, so smoothing never pulls the route back against a wall.
- **Snapping**: a POI on a wall or panel is reached from the nearest walkable cell beside it (its *approach*).
- **Live re-planning**: the route is planned again from the camera as the visitor moves (every 0.25 m, at most every 0.4 s), and
  the remaining distance and walking time update. On arrival the app says *"You have reached your destination"*.
- **Obstacle-aware, visibly**: obstacles from the scan are simply not walkable. **Test obstacles** dropped on the plan block a
  0.8 m disc in a copy of the grid (the published grid is never changed), redo its clearance field and re-plan at once.
  Measured on the live room: a 1 m obstacle placed on the route to the main door lengthened it from 4.14 m to 4.41 m, and the
  new route stays 0.58 m from the obstacle's centre. Blocking a doorway makes the place "unreachable", and the app says so.
- **Speed**: about 1 ms per route on this grid, so every search result gets its own A\* run.

### Search UI and transitions
- Search hits show the walking distance and time. The first row of a spatial search says what was understood ("3 places
  within 2 m of Main door").
- Choosing a result: the route band appears on the floor, the camera turns to the place, and a toast gives distance and time.
- **Take me there** glides the camera along the route (eased, 1.25 m/s, looking 1 m ahead), stops 1.2 m from the object and
  looks at it. Any key or drag hands control back.
- Parts of the route behind a wall are drawn dashed with a "behind this wall" tag, so the band never looks like it passes
  through a wall.
- Filmed spots fly the camera there (the viewer's own animated transition).

## Files

| File | What |
| --- | --- |
| [`colab/real_scenes/final/poi_core.js`](../colab/real_scenes/final/poi_core.js) | Spatial index, walkable grid decoding, A\*, smoothing, spatial-query parser, obstacles, route band geometry. No DOM: the same file runs in the page and in the Node tests |
| [`colab/real_scenes/final/poi_overlay.js`](../colab/real_scenes/final/poi_overlay.js) | In the page: pins, search, spatial search, route band, glide, floor-plan tools, admin mode |
| [`colab/real_scenes/final/navgrid.py`](../colab/real_scenes/final/navgrid.py) | Builds the walkable grid (`nav.json`) from the collision mesh |
| [`colab/real_scenes/final/make_tour.py`](../colab/real_scenes/final/make_tour.py) | Builds the tour page: viewer options, floor plan (2D/3D), search box, and puts the two JS files in |
| [`scripts/copy_tour.py`](../scripts/copy_tour.py), [`.github/workflows/deploy-tour.yml`](../.github/workflows/deploy-tour.yml) | Publish a tour to a Hugging Face static Space with the current page code |
| [`tours/switch-room/pois.json`](../tours/switch-room/pois.json) | The 14 POIs of the live room |
| [`tests/browser/poi_e2e.mjs`](../tests/browser/poi_e2e.mjs) | Tests (below) |

## Tests

```bash
node --test tests/browser/poi_e2e.mjs        # 16 tests, under 1 s, no browser needed
python -m pytest tests/v3/test_navgrid.py     # the Python grid builder, and that the browser code reads what it writes
```

What they check:
- Morton keys match Python's.
- `nearest`, `within` and `rayPick` match brute force over random points and boxes.
- A* goes through a doorway, never cuts a corner, keeps off walls, and reports a sealed room as unreachable.
- Smoothed legs stay in sight of each other.
- A POI inside furniture is reached from beside it.
- `nav.json` decodes.
- Spatial questions are parsed the way a person means them, and words do not match false friends ("out" is not "outgoing").
- `nearest` with nothing matching returns at once.
- Requests are stripped from a query ("take me to the window" is "window").
- An obstacle on the route makes it go round and keep out of the disc.
- A blocked doorway makes the far room unreachable.

## Evaluation criteria

| Criterion | Where it is met |
| --- | --- |
| Spatial indexing and POI tagging | Morton-keyed 3D hash grid (`within`, `nearest`, `rayPick`), 14 POIs placed by ray-cast and checked against their views, 10 kinds, 3D help cards, admin tagging that saves for every visitor |
| Pathfinding accuracy | A* on a 10 cm grid built from the scanned geometry with a 25 cm body radius, clearance-weighted, no corner cutting, line-of-sight smoothing that keeps clearance, live re-planning, test obstacles that the route visibly goes round |
| Search UI and transition | Plain and spatial search, results ranked by walking distance, search circle in 3D and on the plan, route band with moving arrows, camera turn and glide, help cards anchored in 3D |
| Code cleanliness and repository setup | One DOM-free core shared by page and tests, 16 Node tests plus Python tests, one manual workflow to publish, this document, POI data versioned in the repo, no secrets in the repo |

## Limits
- One room is published. The grid and the router handle several rooms and floors (the grid stores floor height per cell); the
  tests route between two rooms through a doorway.
- Test obstacles exist only in the visitor's browser; they are for showing and checking the planner, not saved.
- Places outside the walkable grid (e.g. on the ceiling) are routed to the nearest floor cell under them.
