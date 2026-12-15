# Tour page, interface v2 (14 Dec 2026)

Files: `colab/real_scenes/final/ui_skin.css` + `ui_skin.js`. One layer on top of the page: it moves, labels and restyles
controls the page already has; every click still goes to the same handler. New tours get it from `make_tour.py` (OVERLAY);
published tours get it with `scripts/tour_skin.py` (no rebuild). `?ui=1` on a link shows the old look.

## What changed for a visitor
| Before | Now |
|---|---|
| Controls on all four edges: plan top left, search top centre, Ask top right, ruler mid-right, photos and the viewer's icon bar at the bottom | One labelled toolbar at the bottom holds every tool: Play, Orbit / Fly / Walk, Floor plan / Overview / Guided tour / Measure, Settings / Help / Full screen |
| Unlabelled icons in two styles (filled viewer icons, outlined ours) | One line-icon set (Lucide, ISC), a name under each on laptops; icons only on phones, each with its name for screen readers |
| No name on the page | The NAMMA mark (the site's own) on the plan card and on the loading screen |
| "Floor plan" caption under the plan | The plan card is headed by the mark; Overview and full plan are icons in its header |
| Measuring kept every other button on screen | Measuring clears the bar down to "Done" |
| Spot photos all alike | The photo of the spot you stand at is outlined |
| Arial, 6 to 8 px radii, borders of different weights | System font, 9 / 12 / 18 px radii, one dark material (74 % black, 24 px blur) and one hairline for every surface |
| Search results said "found by AI" twice | Once (fixed in `poi_overlay.js` too) |
| No keyboard way into search | `/` focuses search |
| Teardrop pins | Round markers with a white ring; AI-found places light blue, help cards white with "?" |

## Motion
- Ease-out `cubic-bezier(.23,1,.32,1)` for everything that enters; 160 to 260 ms; nothing over 300 ms.
- Panels grow from where they were opened (assistant: top right; settings: bottom right; results: under the field), from 96 %.
- Things centred with a transform (route bar, toasts) only fade, so they never jump.
- Buttons press to 97 %. The toolbar sinks 8 px as it fades when idle.
- `prefers-reduced-motion`: no animation.

## Sources (read 14 Dec 2026)
- Matterport, "Refreshing the way to explore your digital twins" (21 Jul 2026): every tool in one bottom toolbar, labelled; measuring
  makes the rest step aside; clear shapes and visible states.
- Apple Human Interface Guidelines, Materials: a thick material for overlays that need a dark scheme over busy content; keep contrast.
- Emil Kowalski, "Good vs great animations" and his design-engineering notes: custom ease-out curves, no ease-in for UI, under 300 ms,
  animate from the trigger, press scale .97.

## Button feedback and the switch that turns it off (15 Dec 2026)
Every button now answers to pointing, pressing and the keyboard. The 3D view itself is unchanged.
- **Off switch:** Settings > Button animations. Off = no button moves or fades; colours still change, at once. Kept on the device
  (`localStorage.nammaButtonFx`). First visit: on, or off where the device asks for reduced motion; the visitor's own choice wins.
- **Press:** scale .97 in 80 ms, held at least 120 ms so a quick tap shows. **Pointing:** the icon moves 1 to 3 px in the direction of
  what the button does (Fly up and away, Higher up, Reset back). Nothing loops.
- **Choices** (picture quality, third person, focus, Orbit / Fly / Walk) share one marker that slides (`transform` only, so it stays
  smooth while the 3D view is busy). The value a button changed lights up for a moment.
- **Keyboard:** the settings switches take Tab, Space and Enter and are announced as switches.
- **Fixed on the way:** markers of the room and, on phones, the floor plan lay over the open Settings panel and took clicks; the panel ran
  into "Ask NAMMA" on low screens (it now scrolls); "Third-person view" sometimes landed at the end of the panel; Guided tour started
  from the Overview stayed outside the room.

Sources (read 15 Dec 2026): W3C, Understanding SC 2.3.3 Animation from Interactions (give a control that turns it off, site-wide);
web.dev, Animation and motion (a toggle beside `prefers-reduced-motion`); Emil Kowalski, 7 practical animation tips (press = .97);
eBay Playbook, Interaction states (one state layer at a time).

### The admin pages (15 Dec 2026)
- **Admin panel (`?admin=1`):** the same feedback, icons on the main actions, a sliding marker for the brush size, a switch for the
  collision view, and the Button animations switch at the end (one setting, shared with Settings). The title and the close button
  stay in view while the panel scrolls. What each control does is unchanged.
- **Collision editor (`v3/collision_editor.html`):** the tour's look, icons, a sliding marker for eraser / orbit, its own Button
  animations switch in the footer (same setting on the same Space). Only its look changed, plus one line: the 3D view now follows
  the size of its area. `tour_publish.py` uploads it as `editor/index.html`.

## Not checked
- The collision editor after sign-in (loading, erasing and applying a mesh): it needs the owner's Hugging Face account.
- A real phone (checked at 375 x 812 in an emulated touch browser) and Safari.
- The guided tour, route bar and AR button in the new look (they keep their old places, restyled only).
