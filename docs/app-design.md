# RetroCampaign Converter as an app (design, not built)

Status: brainstorm, 1 Dec 2026. Nothing here is built yet. Open choices are at the end.

The one thing the app must do well: **show how the campaign will look before you convert it**:
airfields, FOBs and FARPs, carriers, SAM and EWR sites with their rings, strike targets and
front lines, in each side's colours, on a real map.

## 1. What exists today

- `convert.bat` runs `python -m converter`. With no arguments, `converter/__main__.py` asks
  in the console: campaign (list, filter or a dropped .yaml / .miz / .retribution), blue and
  red faction, weather, splash damage, SDB object, install to Saved Games. Everything else
  is a command-line switch (budgets, start date, inverted, navy, personalities, munitions,
  aircraft stock, seed, settings miz, briefing image, LHA forward, links, FOB pads).
- The pipeline (all in `main()`): `generate.setup_retribution` -> `generate.generate_game`
  (or `load_save`) -> `naval.place_lhas_forward` -> `export.build_data` (+ warnings) ->
  `export.write_data` (RetroCampaign_Data.lua, optional .json) -> `verify_lua` ->
  `tools/build_runtime` + `miz.write_server_miz` -> optional copy to Saved Games.
  The slow step is `generate_game` (Retribution builds the whole game).
- **Everything a preview needs is already in the data** that `build_data` returns, in DCS
  coordinates (x north, y east, metres):
  - control points: type (airbase, fob, farp, carrier, lha...), owner, starting owner,
    position, connections, squadrons, front-line capacity, parking;
  - objectives: kind (`sam`, `ewr`, `building`, `iadsBuilding`, `vehicleGroup`, `ship`,
    `missile`, `coastal`, `motorpool`...), owner, position, `threatRange`,
    `detectionRange`, groups with unit types and IADS role;
  - the IADS network (nodes and connections);
  - front lines: blue and red base, road route points, Retribution's line position
    (`blueProgress`), stances; supply routes and shipping lanes.
- **The runtime can already be run outside DCS.** `runtime/tests/run_tests.py` has a
  `Server` class that boots the built RetroCampaign.lua in Lua 5.1 (lupa, already a
  requirement) against `dcs_stub.lua`, and `STUB.run(600)` plays ten minutes. Afterwards
  `STUB.marks` holds every F10 drawing the mission made (lines, circles, polygons, text,
  arrows, with colour and coalition), `RC.frontline.lines` the FLOT and both edges, and
  `STUB.units` where every ground group stands. The converter already uses lupa the same
  way to show which commander personality `auto` picks.
- The campaign maker's `<id>.overlay.html` files (in `campaigns/*/`) already draw a
  campaign on Leaflet with Esri satellite, OSM and topo layers, base and objective symbols,
  capture rings, routes and lanes. That is the look to start from. Its generator
  (overlay.py) is on the PC, not in the repo yet.
- DCS x/y to latitude/longitude: pydcs (shipped with the converter) converts a point on a
  terrain to lat/lon, which is how the overlay places things today.

## 2. Three ways to build it

| | A. Local web app (pick) | B. Desktop Qt app (PySide6) | C. Tkinter + map widget |
|---|---|---|---|
| What it is | The converter starts a small server on 127.0.0.1 and opens a page in the browser (later optionally in its own window) | A native window with forms and a web view for the map | Python's built-in GUI with a tile-map widget |
| Map | Leaflet, the same as overlay.html | Still Leaflet inside QWebEngine | Basic tiles, markers and lines; no rings with fill, weak labels |
| New installs | None (stdlib `http.server`; Leaflet vendored as two files) | PySide6, about 200+ MB | `tkintermapview` |
| Keeps the game in memory between preview and convert | Yes (same process) | Yes | Yes |
| Looks | Modern, easy to style dark like the F10 map | Native | Dated |
| Effort | Medium | High | Medium, and the map is the weak part |

**Pick: A.** The map is the point of the app and Leaflet already draws these campaigns well,
so every option ends up as a web map anyway. A keeps setup.bat and the release zip as they
are (no new packages), works on the dedicated server box over the LAN if wanted, and can be
put in its own window later with `pywebview` (a few MB, uses Windows' built-in Edge
WebView2) without touching the page.

A cheaper first step, before any app: a `--preview` switch that writes
`preview.html` (one self-contained Leaflet page, like overlay.html) next to the mission, and
opens it. That is phase 1 below and the app reuses all of it.

## 3. The map preview

### Layers (each a toggle)

| Layer | Drawn as | From |
|---|---|---|
| Airfields | blue/red/neutral plane symbol, name, 3 km capture ring | control points, `type = airbase` |
| FOBs and FARPs | "F" / "H" symbol, capture ring, pad count in the popup | control points |
| Carriers and LHAs | ship symbol where the LHA really ends up (after "LHA forward") | control points + `naval.place_lhas_forward` |
| SAM sites | symbol by size (LR / MR / SR / AAA), filled threat ring (`threatRange`), thin detection ring (`detectionRange`), system name | objectives `kind = sam` + groups |
| EWRs and IADS | "EW" symbol, detection ring, IADS links as faint lines (off by default) | objectives `ewr`, `iadsBuilding`, IADS network |
| Strike targets | amber plate with category (fuel, ammo, factory, power, comms...) | objectives `building`, `iadsBuilding` |
| Front lines | FLOT plus blue and red edges, attack arrows | the runtime (below) |
| Supply routes, shipping lanes | thin lines between bases, dashed lanes at sea | control point routes and lanes |
| Ground forces at the front | dots where the start-up groups stand (off by default) | `STUB.units` after the runtime run |
| F10 exactly | every F10 drawing the server makes at minute 10, same colours and text | `STUB.marks` |

Clicking anything opens its details: base squadrons and aircraft, SAM type and units, target
buildings and income. A side panel counts per side: bases, squadrons, SAMs by type, EWRs,
targets, fronts, plus the converter's warnings (today printed to the console).

### Front lines from the runtime's own logic

The front in DCS is drawn by `rc_frontline.lua` from where the ground groups stand, so a line
computed in Python would drift from what players see (and PR #4 is changing that logic right
now). Instead the preview boots the built runtime in lupa with the DCS stub, exactly as the
tests do, plays the first ten minutes, and reads the FLOT, both edges and every F10 mark. The
preview then follows whatever front code the branch has, with no second copy to keep in step.
Cost: a few seconds on top of the conversion. If the runtime run fails, the preview falls
back to Retribution's own line (route points at `blueProgress`) and says so.

`dcs_stub.lua`, `moose_stub.lua` and the `Server` class move from `runtime/tests/` to a
shared `runtime/preview/` (tests import them from there), so the release zip carries them.

### Map backgrounds

Satellite (Esri World Imagery) with a road and place-name overlay by default, OpenStreetMap
and topographic as alternatives, plus a plain dark background that reads like the F10 map.
All need internet; an offline mode can reuse the campaign maker's tile cache
(`campaigns/_charts/`, gitignored).

### Before and after

Two views on one map, switched with a toggle:
- **Campaign** (before): what Retribution set up, its bases, objectives and its line
  positions.
- **Server at start** (after): what the converted mission shows at minute 10, the
  runtime's front and drawings, LHAs moved forward, added FOB pads and links.

## 4. Screens and flow

```
[1 Campaign] -> [2 Options] -> [3 Preview] -> [4 Convert and install]
                     ^              |
                     +-- change ----+   (regenerate)
```

1. **Campaign.** Searchable list of every campaign (name, theatre, era, "old format"
   note), the repo's own `campaigns/` first, plus "open file" for a .yaml, .miz or
   .retribution save (drag and drop works too). A small instant map of the campaign's bases
   and objective spots, read from its template .miz, so you can tell campaigns apart
   before generating anything.
2. **Options.** Blue and red faction (searchable, mods each needs, campaign default
   marked), weather preset, splash damage, SDB object, commander personalities (with the
   one `auto` would pick), and an "Advanced" fold for budgets, start date, inverted,
   carrier / LHA / navy, munitions and aircraft stock, seed, settings miz, briefing image.
   Defaults are exactly today's command-line defaults.
3. **Preview.** "Generate" runs Retribution and the data step (progress and log shown,
   no console window), then the map above. "Reroll" generates again with a new seed
   (SAM placement and layouts are random); the seed is kept so convert gives the same
   world.
4. **Convert and install.** Writes the .miz from the same generated game (no second
   generation, so it matches the preview), shows the summary that is printed today
   (fronts, pads, LHA moves, weather, mods), an "Install to Saved Games" button and
   "open folder".

`convert.bat` and every switch keep working; the app is a second front door
(`RetroCampaign.bat` or a shortcut) over the same code.

## 5. What it takes

Code changes:
- Split `__main__.main()` into a small pipeline module (`converter/pipeline.py`):
  `generate()`, `build()`, `preview()`, `write_mission()`, `install()`, each taking an
  options object. The CLI and the app both call it. The interactive console menu stays.
- `converter/preview.py`: data + runtime run -> one JSON (lat/lon via pydcs, symbols,
  rings, fronts, F10 marks) and the self-contained `preview.html`.
- `converter/app/`: `server.py` (stdlib `http.server`, JSON endpoints, a background
  thread for generation, progress by polling) and `static/` (index.html, app.js,
  style.css, vendored Leaflet). Bound to 127.0.0.1 only.
- Move the stubs as described in section 3.
- Release: `make_release.py` copies `converter/app` and `runtime/preview`; setup.bat
  unchanged.

Risks:
- Retribution keeps state per process (`setup_retribution` changes the working folder
  and can only run once). Generating a second game in one process needs testing; if it
  misbehaves, each generation runs in a child process that saves the game as a
  .retribution file, and the app keeps that file (the converter already loads saves).
- Tile providers' fair-use rules: fine for one person previewing campaigns; the dark
  background and an offline cache avoid relying on them.
- The stub is not DCS: the preview shows the start-up picture the runtime computes, not
  how the war goes. A "play the first day" slider was considered and left out because the
  stub has no real combat and would mislead.

Phases:
1. `--preview` switch: preview.html from the CLI (pipeline split, preview.py, stubs
   moved). Useful on its own with convert.bat. Built (2026-12-01).
2. The web app: the four screens over the same pipeline. Built (2026-12-01) as one page
   in `converter/app/`: the source list, options and run log sit beside the map rather
   than on separate screens. Runs are the CLI in a child process with a fixed seed.
3. Polish: own window (pywebview), offline tiles, and optionally a "live campaign" view
   that opens a running server's save and shows the war as it stands on day N.

## 6. Choices only the owner can make

1. **App shape:** browser tab (default), own window via pywebview, or both (window later).
2. **First step:** `--preview` page from the current convert.bat first (default), or go
   straight to the full app.
3. **Front lines in the preview:** the runtime's own drawing at mission start (default),
   or only Retribution's simple line (faster, but not what DCS shows).
4. **Map style:** satellite with roads (default), F10-like dark, OSM or topo; and must it
   work offline (default: no, online tiles).
5. **Before/after toggle:** keep both views (default), or only "server at start".
6. **Live campaign view** of a running server's save (day N): later in phase 3
   (default), now, or not at all.
7. **convert.bat:** keep it next to the app (default) or retire it once the app works.
