# Switch room: places (POIs)

`pois.json`: the 14 places of the live tour (https://jarvis2801-namma-tour.static.hf.space/), in room metres (the frame of the
tour's `settings.json` / `nav.json`). Each entry: `name`, `category`, `note`, `pos` [x, y, z], `approach` (the walkable floor
cell a route ends at), `cell` (Morton key of its 0.5 m spatial-index cell), `card` (help-card text for category `help`).

Placed 30 Nov 2026 by casting rays from views of the room onto its collision surface, then rendered back as pins next to the
object to check each one. Names are what is written on the equipment. *Stabiliser* was placed by the owner in admin mode.

Publish: run the **Deploy a NAMMA tour** workflow with `places` = `tours/switch-room/pois.json`. Edits made on the site in admin
mode (`?admin=1`) are saved to the Space; download them from there to keep this file current.
