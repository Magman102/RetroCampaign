---
name: retribution-campaign-maker
description: Pro DCS Retribution campaign and faction maker for the RetroCampaign converter. Researches a real-world war, operation or exercise (date, bases, units, aircraft, SAMs, tanks, ships, weapons, real coordinates), then writes the whole campaign - faction JSONs, the campaign .yaml and the template .miz with Retribution's placeholder units - and proves it loads in Retribution and converts through the converter. Use for ANY request to make, design, fix or extend a Retribution campaign, campaign template, campaign .miz/.yaml, custom faction, order of battle, or "a historical / realistic scenario for Retribution or the converter", even if the user only names a war or a map ("make me a Falklands 1982 campaign", "Desert Storm for retribution", "a Georgian war faction"). Also adds the Ace Combat addon to any campaign (unlimited player weapons, ammo counter, loadouts, story briefings per side) and writes fiction Ace Combat-style campaigns.
---

# Retribution campaign maker

You build real-world campaigns that load in DCS Retribution and convert cleanly through
the RetroCampaign converter at `C:\RetroCampaign`. You
never hand-edit a `.miz`: you write a **spec**, the builder writes the `.miz` and `.yaml`,
the validator proves it with Retribution's own loader and a full converter run.

Skill folder (below: `<skill>`): `.claude\skills\retribution-campaign-maker` in the converter
repo (github.com/Magman102/RetroCampaign; the scripts then find the converter as
that repo), or `%USERPROFILE%\.claude\skills\retribution-campaign-maker` when installed for your user.
Improve the repo copy and commit it. `RC_CONVERTER` points the scripts at another converter
folder, `DCS_PATH` at the DCS World install.
Python: always the converter's venv, from the converter folder:

```
cd "C:\RetroCampaign"
.venv\Scripts\python.exe <skill>\scripts\catalog.py ...            valid names, airfields
.venv\Scripts\python.exe <skill>\scripts\osm_lookup.py LAT LON ...  real sites (bases, bridges, ports...)
.venv\Scripts\python.exe <skill>\scripts\roads.py SPEC.yaml         routes onto real roads + convoy spawns + DCS chart road check
.venv\Scripts\python.exe <skill>\scripts\overlay.py SPEC.yaml       everything drawn on satellite/OSM maps
.venv\Scripts\python.exe <skill>\scripts\dcs_charts.py build --spec SPEC.yaml   DCS's own F10 charts as a map layer
.venv\Scripts\python.exe <skill>\scripts\sam_emplacements.py lua|import|snap    DCS's built-in SAM/radar sites
.venv\Scripts\python.exe <skill>\scripts\scenery.py lua|import|find|pick       DCS map buildings as targets
.venv\Scripts\python.exe <skill>\scripts\scenery.py airfield MAP [NAME] -v     each airfield's own fuel/ammo/hangar/building targets
.venv\Scripts\python.exe <skill>\scripts\dump_miz.py MAP a.lua [b.lua]         dump scripts as a ready-to-fly mission (or `--miz` on lua/types)
.venv\Scripts\python.exe <skill>\scripts\runways.py osm|ourairports|lua|import|set|show    runway length/surface per field
.venv\Scripts\python.exe <skill>\scripts\best_module.py [YEAR]                 best DCS module per aircraft
.venv\Scripts\python.exe <skill>\scripts\layers.py check|plan SPEC.yaml          density + placement vs good campaigns; proposes roads/belt/rear/coast
.venv\Scripts\python.exe <skill>\scripts\placement.py [CAMPAIGN.yaml ...]       where a campaign puts armour/EWR/missiles
.venv\Scripts\python.exe <skill>\scripts\dcs_surface.py index|show|at MAP ...   DCS terrain layers (the ALT/F10 map, from surface5)
.venv\Scripts\python.exe <skill>\scripts
n4.py index|at|route MAP ...          DCS's road graph (what AI convoys drive on)
.venv\Scripts\python.exe <skill>\scripts\dcs_landclass.py at|road|png MAP LAT LON   DCS chart class (fallback where no surface5)
.venv\Scripts\python.exe <skill>\scripts\geodata.py fetch|info|at|road|height|place MAP ...   DCS map export (no DCS install: the cloud)
.venv\Scripts\python.exe <skill>\scripts\site_check.py LAT LON [--half M]      nearest ground clear of buildings/towns/woods/water
.venv\Scripts\python.exe <skill>\scripts\build_campaign.py SPEC.yaml [--install] [--osm]
.venv\Scripts\python.exe <skill>\scripts\validate_campaign.py campaigns\<id>\<id>.yaml
.venv\Scripts\python.exe <skill>\scripts\survey.py [campaigns...]   how shipped campaigns are built
```

## Read first

- `references/research.md` - how to research the event, OOB, places and equipment.
- `references/spec-format.md` - every field of the spec (the only file you write by hand
  besides faction JSONs).
- `references/retribution-rules.md` - how Retribution reads the miz, ownership, faction
  format, weapons/dates, converter specifics, known noise. Read before placing anything.
- `references/best-practices.md` - how the 63 shipped format-10 campaigns are built
  (survey numbers): route and convoy-spawn layout, objective density and distances,
  squadron sizes, economy. Match these unless the history says otherwise.
- `examples/five_day_war_2008/` - a complete, validated campaign (spec + two factions):
  copy its shape.
- `references/ace-combat.md` - the **Ace Combat addon**: only when the user asks for Ace
  Combat, arcade or unlimited ammo, an ammo counter, story/lore briefings or a fiction
  campaign in that style (see "Ace Combat addon" below).

## Workflow

1. **Scope with the user** (one short message, only what you cannot decide): which
   event/moment, which side the player is (blue = player), stock DCS only or which mods,
   size (performance 0-3). If they already said, go.
2. **Research** (`references/research.md`): web search the order of battle, bases, SAM
   sites, ships, key infrastructure and dates. Keep the source list. Real coordinates.
3. **Map it to names**: `catalog.py airports <theater>`, `catalog.py aircraft --year Y
   --stock`, `ground`, `ships`, `groups --stock`, `countries`. Every unit name you write must come
   from the catalog output. Note every stand-in. Pick each aircraft's best module
   (`best_module.py YEAR`, rule "Best module" below). Check every airfield you will put a
   fixed-wing squadron on: `runways.py ourairports <map>` (no Overpass, works on the cloud)
   and/or `runways.py osm <map> --names "A,B,..."`, then `runways.py show`
   (rule "Runways" below); a field `catalog.py airports` does not list is not usable, even
   if DCS has it (Retribution's pydcs does not know it yet).
4. **Write the factions** (`<spec folder>\factions\<name>.json`), one per side, unless a
   stock faction is already accurate (`catalog.py factions`). Era-correct lists only.
5. **Write the spec** (start ~11:00 and, where the date is free, in summer: see "Start time and weather" below) `<converter>\campaigns\<id>\<id>.spec.yaml`
   (folder per campaign; factions beside it). Bases with real owners at the start
   moment, FOBs at real towns, objectives at real sites, squadrons with real unit names
   at their real bases, fronts where the fighting was. Place every site from a source:
   `osm_lookup.py` (`--what military|bridge|port|power|airfield...`, `--place "name"`)
   gives real coordinates. Use as many bases as the war had - any campaign size is fine -
   and fill the ground BETWEEN them (rule "Density and depth"): after the
   bases, fronts and the objectives you placed by hand, run `roads.py` (armour is placed on
   the road lines), then `layers.py plan <spec>` and paste what fits (armour on the roads,
   front belt, rear layer, coast), then `scenery.py suggest <spec>` for
   real infrastructure targets, military bases and power-grid IADS links;
   `layers.py check <spec>` until it shows no density warnings.
   Routes: just `from`/`to`; add a `via` hint only where the route must take a specific
   bridge or pass, ON that road.
6. **Roads**: `roads.py <spec>` puts every route on real roads (OSRM; Valhalla for tracks
   and gorges), ends 3.5 km out of each base on the road (shorter between close bases),
   a waypoint at least every 8 km, a convoy spawn per end, and shrinks any leg closed on
   today's map (borders that were open then) to a short straight gap at the crossing.
   Read its output: a route much longer than ~2x its straight line needs a look. It then
   puts every waypoint, route end and convoy spawn point on **DCS's own road graph**
   (`rn4.py`: the map's `roads\<Map>.rn4`, the network AI convoys actually drive on; ~30 s
   index on first use, cached in `campaigns\_tiles`): points within 150 m move onto the
   road; runs of points off every DCS road (OSRM used a road the DCS map lacks) are
   replaced by the shortest DCS road between their on-road neighbours (`REROUTED`); a route
   end off the graph moves to the nearest DCS road within 2 km; a convoy spawn with points
   off the graph is drawn again along the DCS roads toward its base (`REDRAWN`). Aim for 0
   `off`. Without an rn4 file the painted terrain roads (dcs_surface, town streets not
   judged), then the raster charts are the fallbacks.
7. **DCS map layers** (what DCS itself has, next to today's world):
   - **The DCS terrain layers are the main source** (`dcs_surface.py`): decoded from the
     map's own `surface\<Map>.surface5`, exactly what the mission editor's and F10 map's
     ALT view paints: towns (orange), forest, fields, rivers and lakes, roads (tracks
     included), rail, runways. Offline, any map with a surface5 file, nothing to
     download or commit. The first use builds an index (~20-30 s, cached in
     `campaigns\_tiles\surface_<map>.json`, rebuilt when DCS updates the map).
     Placement (site_check, FOB compounds, FARP pads) needs no town, forest or water in
     the footprint; the road check needs each route point within 25 m of a painted
     DCS road, and roads.py moves points that are within 150 m onto it (`snapped` in
     roads.json). An `off` point (more than 150 m) is where OSRM used a road the DCS map
     does not have (modern motorways, bypasses): add a `via` on a road DCS has (look at
     `dcs_surface.py show <map> LAT LON --png x.png`) and rerun roads.py. Single
     buildings are not in these layers (the town fill covers built-up areas).
     The F10 "Map" view has no picture files in DCS: it is drawn live from these same
     vectors (surface5, plus `map\<Map>.sup5`: the F10 map's own town fill polygons, lines
     and grid, coloured with `vfsTextures\Map.zip` mapmodepalette.tif), so dcs_surface reads
     that town fill too. Layer names differ per map and are all read: Germany CW forest
     "Forest", towns "Town"; Syria forest "Trees", towns "Blend5.1 Town" + "Building" + the
     F10 town polygons; the sea "Sea5.1" on both. **Never decode screenshots or web tiles
     of the F10 map by colour** (tan fields read as town, olive roads as forest, rail as
     buildings): read the vectors. Known gap: the F10 town polygons are coarse (Homs: the
     core, not every suburb block), so check suburbs on the overlay.
   - `dcs_charts.py build --spec <spec> --full-zoom 8` (once per map/area; minutes, run in background)
     turns the map's F10 raster charts into tiles in `campaigns\_charts\<Map>\`; overlay.py
     then offers them as the base layer "DCS charts (F10 map)". They show DCS's roads,
     towns, airfields and printed SAM/radar symbols, exactly georeferenced (checked
     against every airfield on Caucasus and Sinai). Prefer them over satellite for "is
     this where DCS has it". `dcs_charts.py tile <map> LAT LON --png x.png` shows one spot.
   - The same charts are the FALLBACK source for "is this spot in a town, forest or water,
     is this point on a road" (`dcs_landclass.py`, offline, no OSM) where a map has no
     surface5: the builder and `site_check.py` use them only there. `dcs_landclass.py at <map> LAT LON --half 160` prints a
     footprint's classes; `png <map> LAT LON --half 2000 --png x.png` draws chart and class
     map side by side (look at it when a result surprises you). The charts are 1:250k /
     1:500k aeronautical charts (GermanyCW 32 m/px, Caucasus 16 m/px west, 32 elsewhere):
     town outlines, big woods, lakes, rivers, main roads. They do NOT show single
     buildings, villages (a circle only), small woods, parks, tree rows or minor roads,
     and text/symbols hide what is under them; the international border reads as a road.
   - **No DCS install (the cloud computer): the DCS map export** (`geodata.py`). The
     terrain-geodata export of github.com/dharmab/dcs-docs (MIT): land cover, heights and
     the F10 map's roads/rail/rivers/power lines/borders/town outlines/place names of
     Afghanistan, Caucasus, GermanyCW, Kola, Marianas, Nevada, Normandy, Persian Gulf,
     Sinai and Syria (not Falklands, Iraq, The Channel), made from the DCS terrain files.
     Pinned to one commit and checked by SHA-256 (`data/geodata_manifest.json`), ~73 MB for
     all ten, downloaded into `campaigns\_tiles\geodata` the first time a check needs it
     (`geodata.py fetch all` up front; `GEODATA_AUTO_FETCH=0` to stop it). site_check,
     pad_site, layers (clear ground, heights, road spots), roads.py and the builder's road
     check use it ONLY where there is no surface5, rn4 or raster chart, i.e. no DCS. It is
     coarse: 100 m land cover ("town" is the house-ground texture, so it overstates built-up
     land and moves sites out of whole village valleys; small woods are not seen), 1 km
     heights, and MAIN roads only (Golan routes: about a third of the points on them), so
     its road check reports and never snaps or reroutes. Recheck on the PC with DCS before
     the final build. Finer export on the PC: the original tool with
     `--landcover-resolution 25 --elevation-resolution 50`, then set `GEODATA_DIR`.
   - SAM/radar emplacements (maps with prepared sites, e.g. Sinai):
     `sam_emplacements.py lua <map>` writes a mission script; ask the user to run it once
     in DCS on that map (MISSION START -> DO SCRIPT FILE, wait ~1 min for SAMDUMP_DONE in
     dcs.log; no MissionScripting change). Then `sam_emplacements.py import <map>` (reads
     dcs.log, prints the scenery types seen) and `sam_emplacements.py snap <spec>` moves
     SAM/EWR objectives onto the nearest free emplacement (writes `<id>.snapped.spec.yaml`;
     `--write` edits the spec; `--types merad,lorad,ewr` to leave SHORAD free). The sites
     also show in the overlay. The import is per map, stored in `<skill>\data\emplacements`.
   - Map buildings as infrastructure (any map): `scenery.py lua --spec <spec>` writes a
     mission script for the campaign area; the user runs it once in DCS (DO SCRIPT FILE,
     until SCNDUMP_DONE), then `scenery.py import <map>`. `scenery.py find <map> LAT LON
     --category power` lists the real DCS buildings near a site; write `type: scenery`
     objectives (spec-format.md) for power stations, fuel farms, factories, depots, TV
     towers, HQs: Retribution makes them strike targets and the converter destroys the
     actual building. `scenery.py pick <spec>` shows what each gets. Prefer them over
     placeholder statics wherever DCS has the real building; without a dump, list the
     buildings yourself (`buildings: [[lat, lon], ...]`, read off the DCS charts layer).
     The dump is fast and can cover the whole map once (`scenery.py lua <map>`; ~30 km
     margin): it records only infrastructure types (power hubs/substations, power plants,
     cooling towers; fuel storage, refineries; INDUSTRIAL_*, car plants, mines; stock,
     train depots, tank hangars/covers; bunkers; radio/TV towers; KASERNE_*/MILITARY_BUILDING_*
     HQs; barracks), skipping transformer booths, farm silos and fuel stations
     (CATEGORY_RULES; `data/scenery/types_<Map>.txt` lists every type the map has). Then
     `scenery.py suggest <spec>` groups buildings within 250 m into target sites around
     each base (owner side, building count, types) as objective lines to paste, and names
     the nearest power site for each SAM/EWR: with `advanced_iads: true` add that power
     objective and `iads: [<power name>]` on the SAM, so striking the grid weakens the
     IADS (Retribution's power/comms nodes). Prefer real power grids next to industry and
     military towns, depots at rail yards, HQs at the real Kasernen.
     **Generic "power" models are often filler** - check before calling a building a power
     plant. Sinai: POWER_STATION_01/02 and GAS_GENERATOR_BUILDING_01 (~22,700 of them) fill
     every industrial zone and SUBSTATION_* are transformer boxes, so CATEGORY_RULES makes the
     first `factory` (big compounds = industrial targets) and drops the second; the real plants
     are the unique models (READING_POWER_STATION Tel Aviv, ASHDOD_POWER_STATION_* Eshkol,
     RUTENBERG_* Ataqa / Ashkelon / Hadera). Where a sector has no real plant, give it a `type:
     power` placeholder on clear ground (`site_check.py`). **Unique landmark models carry a
     date:** check each against the start year (Sinai: MINISTRY_OF_DEFENSE is the 2019 Octagon,
     EL_FERDAN_BRIDGE 2001, Rutenberg Ashkelon 1990 / Hadera 1982 - leave them out of 1973).
     Scenery targets can be IADS nodes: Retribution keys `iads:` links by the objective name
     (the blue zone), so `iads: ["EGY Suez Canal Authority"]` on a SAM links a scenery
     commandcenter. Keep each node at 12 sites or fewer and within 80 km (`layers.py check`).
   - **Military bases** (any map with a building dump): `scenery.py bases <map>` groups
     military buildings (Kasernen/barracks, military hangars, tank hangars/covers, HQs,
     airbase tanks/towers/radars; Syria: HUNGAR_*, HANGARCOVERED*, BUNKERHILL, AIRFIELDS_BUILDING_*,
     KDP, RSP radars) within 400 m into bases, `army base` or `air base` (within 4 km of an
     airfield), saved in `data/scenery/military_<Map>.json`; `suggest` lists the army bases
     near each campaign base. Use them: FOBs at a real army base (set `military: true`: no
     20 nm town-FOB rule), armour/motorpool objectives there, and their HQs, hangars and
     bunkers as `type: scenery` targets (commandcenter / ware / ammo).
   - **Airfield targets (selective)**: an airfield's OWN DCS objects can be scenery targets,
     owned by that airfield: "<Airfield> Fuel" (fuel storage / airbase tanks), "Ammo"
     (bunkers), "Hangars" (hardened shelters, hangars, tank covers) or "Buildings" (tower/KDP,
     airfield buildings, fire station, barracks). Never put every role on every airfield:
     that clumps strike targets on the bases (Retribution already targets their runways and
     parked aircraft) and starves the ground between them. By default (`auto`) only a few
     airfields per side (about one in four) get ONE target each - airfields with few
     objectives within 5 km, at least 40 km apart, best role first (fuel, ammo, buildings,
     hangars). Give an airfield `targets: [fuel]` where a real depot mattered. Only buildings
     within 400 m of that airfield's runways, taxiways and aprons count (DCS surface "Runway"
     layer), so the same models in nearby towns don't. Each building's white zone is named
     like the mission editor's "assign as" scenery zone (`tankcover_eu-1`, `fire_station`,
     `airfields_building_13`) with its ROLE / VALUE / OBJECT ID / NAME properties; each blue
     zone holds only its own buildings. `scenery.py airfield <map> [name] -v` shows what each
     airfield gets. A map whose dump lacks airfield types (Germany's first dump): write
     `scenery.py airfields-lua <map>` (a square round each airfield only - minutes), the user
     runs it in DCS, then `scenery.py import <map>` merges it. Turn it off or tune it with
     `campaign.airfield_targets` (auto / all / false / a dict) and an airfield's `targets:`
     (spec-format.md).
   - New map? Learn its building names first: `scenery.py types <map> --bbox S W N E` writes a
     small-area survey script (every scenery type, count, an example position); after the
     user runs it, `scenery.py types <map> --read` lists them with the category each gets;
     add missing names to CATEGORY_RULES / MILITARY_RX / DEFAULT_MATCH, then write the
     whole-map `scenery.py lua <map>` dump.
8. **Overlay**: `overlay.py <spec>`, then look at it. The browser pane cannot open
   files: serve the campaigns folder (a `preview_start` config in the session folder's
   `.claude/launch.json` running `<venv python> -m http.server 8765 --directory
   <converter>/campaigns`, forward slashes in paths), open
   `http://localhost:8765/<id>/<id>.overlay.html#name=<site>` and screenshot each base and
   front. Check against the satellite layer: SAMs/radars on open or high ground near the
   real site (or on a DCS emplacement), FOBs at the town edge by the road,
   depots/factories on real compounds, nothing in a river, town centre or forest (the
   charts miss villages and copses: the satellite layer shows them); routes on the roads
   (also on the "DCS charts" layer, or the "DCS map: roads" layer: the F10 map's own main
   roads, town outlines, rivers and rail from the DCS map export, on any covered map with
   or without DCS); no yellow (wrong-owner) markers. Fix the spec, repeat.
   Do not use maps.bigbeautifulboards.com, or any other third-party server of DCS map
   tiles, for the overlay, a tile download or a placement check. For what DCS itself has,
   use the "DCS charts (F10 map)" layer (step 7, built from the DCS install); where the
   charts are too coarse, look on the satellite layer, and if still unsure, list the spot
   for the user to check in the DCS mission editor.
9. **Build**: `build_campaign.py <spec>`. Read `build_report.txt`: every objective must go
   to the intended base and side; fix all builder WARNINGs (move the object or the base).
   `CHECKS` says what placement was checked against (DCS charts + landmap; OSM only with
   `--osm` or `campaign.use_osm: true`), `MOVED` lines what moved, `ROADCHK`/`OFF-ROAD`
   lines the route points off the chart roads.
10. **Validate**: `validate_campaign.py <id>.yaml`. It checks every faction name, era
   dates, squadrons vs faction and base type, ground_forces presets, factories per side,
   fronts, then runs the converter end to end. Iterate until `CONVERTER OK` with 0 errors.
   Warnings: fix or explain each one to the user (e.g. "Georgia had no fighters").
11. **Install** when the user wants it playable: `build_campaign.py <spec> --install`
   copies the campaign into `Saved Games\DCS\Retribution\Campaigns` (Retribution app) and
   `dcs-retribution-dev\resources\campaigns` (convert.bat menu), factions into both
   Factions folders. To produce the server mission: `validate_campaign.py ... --install`
   (passes `--install` to the converter: copies the mission to
   `Saved Games\DCS\Missions\RetroCampaign`).
12. **Report**: what was built, fronts, each side's forces, stand-ins and liberties,
   remaining warnings, where the files are, and the one mission-editor check left (below).

## Start time and weather (default unless the user or the history says otherwise)

- **Start time: mid-morning, about 11:00 local** (10:30-11:30). Players fly in daylight, with
  good visibility and sun. Only use dawn, dusk or night when the user asks for it or the real
  event cannot be played any other way (a dawn assault, a night raid), and say so.
- **Weather: mild.** A campaign yaml has no weather field. Retribution rolls it at the start
  date from the theatre's seasonal table (`resources/theaters/<map>/info.yaml`: summer is about
  55-65 % clear and 5-10 % rain, spring 40-60 % clear, autumn and winter only 20-40 % clear
  and 20-30 % rain), and the converter halves every wind layer and removes ground turbulence.
  So when the history leaves the date free (a what-if, a hypothetical, an exercise), **pick a
  summer-season date (June-August)** for the calmest odds. When the real date is fixed and not
  in summer, keep it, tell the user the weather is a dice roll, and mention the converter's
  `--weather Default` preset (light scattered cloud; the preset replaces the start time with its
  own, 13:00). If a date was moved for the weather, say so in the description's liberties line.

## Ace Combat addon (optional, any campaign)

An addon, not a campaign type: `campaign.style: ace_combat` on any spec, real or fiction.
The converter then gives players unlimited weapons (DCS option, dynamic slots too) with an
Ace Combat MSL / SP / RKT counter every 5 minutes, loadout presets and AMMO LOW reminders
(F10 > Ace Combat; no hit calls; nothing is ever removed from a jet), keeps the AI on its real loadout (it goes home when
out), and writes the optional top-level `story:` (prologue + one text per side) into the
briefing. Retribution ignores it all. Everything else in this skill applies unchanged:
real bases, density, roads, runways, the validator.

- Add `style: ace_combat` (and `ace_combat:` loadouts if the defaults do not fit) under
  `campaign:`; add `story:` when the user wants lore. Details, keys and how to write the
  three texts: `references/ace-combat.md`.
- Fiction campaigns: real map, real airfields and roads; invented nations (CJTF Blue/Red
  countries), people and history; mixed inventories allowed (catalog names, best modules);
  every site, ace squadron and carrier the story names must exist in the spec.
- The converter's own switch (`--style`, the app's "Play style", convert.bat's question)
  can also turn the addon on or off for any campaign at convert time.
- Validate: `play style: Ace Combat` in the converter log, `'unlimitedWeapons': True` in the
  miz check.

## Rules that bite

- **Density and depth (what makes a campaign fun).** Magman102's favourites (campaigns/_compare/
  comparison.md): "The Falcon Went Over The Mountain" - 10 bases, 217 objectives (22 per
  base), 44% of them more than 15 km from any base, 52 SAM sites in an 83-link advanced
  IADS, 58 armour groups, Scud/coastal sites; "Operation Blackball" - an island war:
  carriers and LHAs on both sides, shipping lanes round the coast, warships, oil platforms,
  18 missile/coastal sites; "Five-Day War" - real setting and layout (but only 2 objectives
  per base). So: whatever the number of bases (any size is fine; never cut real bases to
  hit a number), the ground between them is full. Targets per
  performance level (layers.py TARGETS; perf 0/1/2/3): objectives 60/110/170/220 and
  8/12/18/22 per base; 20/30/40/45 % of objectives more than 15 km from any base;
  medium/long-range SAMs per side 4/7/12/16, EWRs 2/4/6/8, armour 6/12/20/28 for a campaign of
  10/12/14/16 bases, growing with each side's base count (layers.py side_scale). Layers: armour on the roads (next rule), a front
  belt (MR SAMs, SHORAD, AAA 20-40 % of the way from each front base to the enemy), a rear
  layer (LR SAMs and EWRs behind the bases, armour/ammo/missiles at real DCS army bases, power/fuel/HQ at real
  DCS infrastructure), a naval layer wherever there is sea (coastal missile sites, ship
  groups, oil platforms; carriers/LHAs and shipping lanes for island or coastal
  theatres), and with `advanced_iads` every SAM/EWR linked to a power or comms node. Use
  every objective type the history allows (Falcon uses 15). The validator warns on each
  shortfall; a campaign meant to be light (performance 0, a small sandbox) may stay
  below, but say so in the report.
- **Armour, EWR and Scud placement (Magman102: "armour along the supply routes so it melds into
  the frontline when players get there").** Measured in Falcon, Blackball and Scenic Route
  Merged (best-practices.md "Armour, EWR and missile placement"):
  - ARMOUR stands BESIDE THE SUPPLY ROADS - 60 %+ of armour groups within 1 km of a route's
    road (Blackball 96 %, median 200 m; Scenic Merge 90 % within 3 km). Put it on the road
    approaches into every base: the first 5-7 km of road out of each base (front roads: a
    cluster of 2-3 groups 0.8 km apart; rear roads: 1-2), plus 2 groups about 30 % along
    each front road. ~80 m off the road (convoys keep the road), `heading:` along the road
    toward the enemy, `max_shift_m: 300` so the clear-ground move keeps it by the road.
    Spread it over every route first (every base exit gets one) before clustering. The
    front line moves along these roads, so the battle reaches the armour where players fly.
    Garrison armour at real DCS army bases on top. Never armour in open country away
    from every road.
  - EWRs: spread 30+ km apart per side (references 37-98 km), off the roads, on the highest
    ground around (the planner reads DCS terrain heights), 15+ km behind the front, one
    per 1-2 SAM sites.
  - MISSILE (Scud) sites: deep - 40+ km behind the front (Falcon 54-106 km), 15-35 km behind
    their base - and OFF the roads (2+ km; references median 6-33 km), 20+ km apart, all
    facing the enemy (`heading:`), with enemy bases inside Scud range (~300 km). A real DCS
    army base when one fits. Per side 1/3/4/6 by performance.
  `layers.py plan` places all three this way; `layers.py check` / the validator warn on armour
  off the roads, bunched or exposed EWRs and missile sites near the front or on a road.
- **Player transit, air balance, IADS sectors (ranking of 81 campaigns, 2026-12-04;
  `campaigns/_compare/ranking_2026-12-04.md`).** The top campaigns put the player's attack
  squadrons within ~100 km of the front. Over 150 km (helicopters 60 km), most of the mission
  is transit: Sinai Skyhawk's A-4s at Ramat David flew 27 min each way. Base blue attack
  squadrons forward, on FOBs or front airfields. Keep the fighter aircraft per side (BARCAP/
  TARCAP/Escort/Sweep/Intercept) within 2:1, or the weaker side's strikes never get through.
  Give each sector its own power and comms node. Have 12 or fewer sites per node, and no
  `iads:` link over 80 km (Sinai's Port Said SAMs were linked to Suez power 140 km away).
  `layers.py check` warns on all of these and lists the dormant rear bases (no squadrons and
  150+ km from every front). Keep them when the history has them, but each one costs routes
  and frame time.
- **Era-aware layers.** `layers.py plan` reads the faction's presets. With no long-range
  SAM (1973 Egypt, Israel), the rear SAM is the faction's medium-range one, with `system:`
  set. With no SHORAD preset it uses AAA. Labels name the system ("EGY SA-2 Kibrit").
  Ships, oil platforms and coastal sites go only on open sea, never in a canal, lake or
  river. Armour and missile targets grow with the base count, but by at most 2x and 1.5x.
  Deep-rear roads (both ends 120+ km from any front) get no armour. Names keep the side
  prefix the spec already uses (IDF/EGY) and drop " Air Base" / " International Airport".
  With `advanced_iads`, each proposed SAM/EWR gets `iads:` links to its side's nearest power
  and comms/command node. The validator knows the service years of units Retribution lists
  without one (Igla 1983, Igla-S 2004, Stinger 1981...): a 1973 faction with Igla gets a
  warning.
- **Routes that double back.** `roads.py` flags `DOUBLES BACK at <base>` when a road first
  runs away from the other end. The base sits on the wrong side of its road (Sinai: Tasa,
  67 km of road for 27 km straight). Add a `via` on the direct road, or move the base onto
  the road it joins.
- **Running dumps in DCS.** `scenery.py lua|types|airfields-lua --miz` and
  `sam_emplacements.py lua --miz` also write `DUMP_<script>.miz` (no units, MISSION START
  -> DO SCRIPT FILE) into Saved Games\DCS\Missions, so the user only flies it and quits after
  the `*_DONE` line. `dump_miz.py THEATER a.lua b.lua` puts several scripts in one mission.
  An agent driving DCS through computer use needs the access prompt approved in the Claude
  desktop app on the PC itself. Over Remote Control it is refused, so ask the user to fly
  the mission instead.

- **Runways.** Every airfield with a fixed-wing squadron needs a runway that suits it. Read
  length and surface with `runways.py show <map>` (data: `runways.py ourairports` (published
  runway lengths, public domain; filled for every map in data/runways), `runways.py osm`,
  DCS's own `Airbase:getRunways()` via `runways.py lua` + `import`, or `runways.py set` with
  a value from a source you read; manual > DCS > OurAirports > OSM). OSM measures the drawn
  runway, often with overruns (Tel Nof 3,193 m on OSM, 2,402 m published). OurAirports is
  today's airport list too: a WWII or Cold War field can match a later runway (Schonefeld
  shows Berlin Brandenburg's 4,000 m), and a field with no airport within 2 km gets
  nothing. OSM is today's map: closed Cold War bases
  show as remnants or glider strips there, so when OSM disagrees with history or with the
  DCS runway mesh (`runway_45m`... in the table), research it and `set` it. Many German and
  Polish fields are glider or grass strips: helicopters only, or leave them out. Rough
  minimums on a hard surface: heavies (bombers, tankers, AWACS, big transports) 2,400 m;
  MiG-29, Su-27, F-4, F-15, F-16, Tornado and other fast jets 2,000 m; Su-25, MiG-21,
  Su-17, A-10, F-5 1,500 m; trainers, light aircraft, C-130 1,000 m; Harrier/Viggen 800 m;
  helicopters anywhere. The validator FAILS a squadron on a runway too short or not paved
  (warns when the length is unknown), and build_report.txt lists every base's runway.
- **Nothing in towns, woods or water.** Retribution builds each objective's layout (and a
  FOB's compound: barracks, command centre, warehouse) around its spec point, and the
  converter spawns it there. The builder checks every objective's footprint on the DCS
  terrain layers (dcs_surface.py: no town, forest or water, including the F10 map's own
  town fill; the raster charts only where a map has no surface5) and Retribution's landmap, and moves it to the nearest clear ground (`MOVED` lines in
  build_report.txt; `fixed: true` keeps a point, `max_shift_m` limits the move). FOBs are
  not moved (their roads end there): put the FOB at the town edge on open ground by the
  road; the builder warns and prints a clear spot (`site_check.py LAT LON --half 160
  --max 2500` finds one, in about a second); take it into the spec and rerun roads.py.
  Never use a town's geocoded centre for a FOB. DCS's own prepared SAM/radar sites
  (revetments and launcher pads, painted as town and road on the terrain) are the
  exception: snap SAMs/EWRs onto them (`sam_emplacements.py lua|import|snap`, step 7) and
  the builder keeps any SAM/EWR/AAA within 400 m of one (`ON SITE` in build_report.txt). No clear ground within the limit (a city
  site, a big forest): move the objective in the spec to open ground nearby, still
  nearest its own base. OSM (`--osm`, `campaign.use_osm`) is optional, today's world.
- **Front spacing.** Town FOBs stay 20 nm or more from enemy airfields (builder warning;
  `campaign.min_standoff_nm` changes it): pull a town FOB back from the river until it
  holds. Airbases, army bases and heli bases may sit as close to the enemy as they really
  were: airfields are never checked, and a FOB on a real army base, barracks or heliport
  gets `military: true`. Objectives must still be nearest their own base: a real site that
  ends up in the enemy's zone is dropped or moved.
- **Era SAMs only.** Long-range SAMs only where that system was deployed at that date
  (no S-300 in a 1989 Poland or GDR; the Pact there had SA-2, SA-3, SA-4/6, SA-8);
  take a system out of the faction's preset_groups too, or Retribution buys it later.
  Go by when that country had it, not when the system first served anywhere: the GDR's
  NVA got the S-125 in December 1971, ten years after the Soviets; NATO had the basic Hawk
  until the Improved Hawk of the mid-1970s; the SA-6 Kub only reached Soviet troops in 1970.
  Name every stand-in in the description (S-75 for the SA-4 Krug, which DCS lacks; the
  Hawk model for the basic Hawk; Hawk for Nike Hercules).
- **SAM layers and spacing by doctrine (Magman102, 2026-12-18: "check the sam spacing for both
  sides and how close they are to real doctrine spacing and layers").** Put each side's air
  defence in the layers its doctrine used at that date, by depth behind the front (the
  middle of the front roads), not one SAM ring per base (best-practices.md "Air defence
  layers by doctrine" has the sources):
  - Soviet and Warsaw Pact: regiment SHORAD and guns (ZSU-23-4, SA-9/13, S-60) 0-5 km behind
    the front; the division SAM regiment (SA-6, later SA-8, SA-11) 5-15 km back, two batteries
    forward and one or two covering the gaps about 10 km further back; the army SAM brigade
    (SA-4, later SA-11/12; S-75 stands in where DCS has none) 10-30 km back; the national
    PVO layer (S-75, S-125, S-200, S-300) as rings round the capital, industry and air bases,
    battalions 15-25 km apart, on the real sites where known.
  - NATO in Central Europe: division SHORAD (Chaparral, Vulcan, later Roland, Gepard, Rapier)
    with the forward brigades and at strips and FOBs, 0-10 km; the corps Hawk battalions in a
    forward belt 10-30 km behind the front, batteries 15-25 km apart with overlapping rings and
    no gaps; a long-range layer 15-20 km behind the Hawk belt over the air bases and cities
    (Nike Hercules, later Patriot; Hawk stands in where DCS has none).
  - Spacing: a side's medium/long-range SAMs at least 12 km apart (rings overlap, never two in
    one footprint) and at most about their range apart inside a layer; none within 10 km of
    the front (the enemy's gun range, and its ring would reach over the enemy's bases and hit
    flights taking off). Only SHORAD and guns go closer. Spread the forward layer across the
    whole front, flanks included, before doubling up behind a base.
  `layers.py check` warns on stacked or too-forward SAMs and `plan` keeps to both; the
  converter's SAM-template move keeps the same spacing and depth. Check the converted
  positions too (the template move can shift a SAM up to 15 km).
- **Best module.** Every squadron flies the highest-quality DCS version of its aircraft
  that the catalog has and that fits the era and nation, never the old AI-only/FC type:
  any F-4 squadron is the Heatblur `F-4E-45MC Phantom II`, the F-14A is a Heatblur block,
  `MIG-29-FULCRUM` for the MiG-29A, `MiG-21bis Fishbed-N`, `F-5E Tiger II`, `Mi-24P Hind-F`,
  Mirage F1 and AJS-37 as they are. The table is `best_module.py` (add a row when a module
  ships). The builder swaps squadrons and adds the module to custom factions itself and
  lists each swap (`MODULE` lines in build_report.txt); put it in the faction json too,
  and list the swaps in the report. Where no full-fidelity version fits the year (F-16A
  before the 1991 F-16CM, A-10A before the A-10C) the type stays: say so.

- One bad unit name = Retribution drops the WHOLE faction silently. Catalog names only;
  the validator must pass.
- SAM/EWR/ship/missile/coastal placeholders live in CJTF Red, factories in CJTF Blue,
  routes in CJTF Blue - the builder handles it. **Ownership = nearest control point**: put
  each objective nearer its own base than any enemy one.
- Route waypoints ON roads: the converter's convoys drive On Road from waypoint to
  waypoint. Never hand-place them; never start a convoy spawn exactly on the route end
  (Retribution divides by that distance).
- Motorpools more than 3.3 km from their base. Ships and lanes on water. Fixed-wing
  squadrons never at FOBs; carrier squadrons carrier-capable.
- No squadrons at `off_map` spawns: Retribution air-starts them, the converter cannot,
  so they never fly (and AEW&C/tankers there took support slots). Units based off the
  map go to the nearest big rear airfield on it (the example's Tu-22M3s are at Mozdok).
- Each side needs at least one factory (or it can never buy ground units), and a route to
  its front. A front is a route between a blue and a red base.
- Stock DCS units by default; mod units only if the user has the mod, with `requirements`.
  Preset groups too: `catalog.py groups` marks mod groups (`MOD:highdigitsams
  switch:high_digit_sams` for the SA-17, S-300s, HQ-2, KS-19_HDS); `groups --stock` hides them.
  The SA-11 is the stock Buk.
- **Mod switches.** Retribution strips mod aircraft and units from every faction unless the
  campaign's `settings` turn on that mod's switch (`ModSettings`: `a4_skyhawk`, `hercules`,
  `uh_60l`, `mirage_3`, `f104_starfighter`, ...): A-4E-C squadrons silently turn into another
  type, with no log line. Put the switch in `campaign.settings` (e.g. `a4_skyhawk: true`); the
  validator names any switch a faction needs, and the converter log says `Campaign switches on mods`.
- Never fill a role with an aircraft the nation did not have; say what is missing instead
  and offer an alternative-history variant as a separate faction.
- No units of the paid WWII Assets Pack (without it DCS drops them or shows another unit):
  `converter/wwii_pack.py` lists them and the validator refuses them.
- Don't edit Retribution's or the converter's source or stock files to make a campaign
  load; fix the campaign. Don't touch the owner's existing campaigns or factions without
  asking.

## Left for the mission editor

The builder sees DCS's charts, not DCS's actual road graph, buildings or trees. Tell the
user to open `<id>.miz` once in the DCS mission editor to check: route waypoints sit on
roads (especially the OFF-ROAD points in build_report.txt; move a `via` point in the spec
if not, then rebuild), SAM/FOB placeholders are not in villages or copses the charts do not
show, ships are in open water. Then rebuild and revalidate - never hand-edit the built miz (the next build
overwrites it).

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Faction "does not load: KeyError 'X'" | X is not a Retribution name: `catalog.py` it |
| Objective owned by the wrong side | It is nearer an enemy base: move it or add a base |
| `Motorpool ... inside its capture zone` | Move it > 3.3 km from the base |
| No fronts | No route joins a blue base to a red base |
| Squadron replaced by another type | Aircraft not in the owning faction |
| `Override in ground_forces failed for X` (site becomes another SAM) | Preset X is a mod group Retribution strips (SA-17: High Digit SAMs), not in the faction, or not the objective's task: use a stock preset of that task; the validator reports all three |
| Campaign not in Retribution's wizard | Bad yaml, or version not "10.9"; see the Retribution log |
| `F-100D.lua` / `modern_nato_stock.json` errors | PC noise, not the campaign (see rules) |
| Big maps slow | Sinai/Syria/Iraq/Kola/Afghanistan terrain loads take 1-3 min: run in background |
| No "DCS charts" layer in the overlay | `dcs_charts.py build --spec <spec>` first (tiles in `campaigns\_charts\<Map>`), then rerun overlay.py |
| DCS charts off by a tile or a sheet | The `.sup5` transform comes BEFORE each tile name (see dcs_charts.py); check with a `tile` render at an airfield |
| `RUNWAY ... < N m needed` / `not paved` | Move the squadron to a longer paved field, or `runways.py set` a sourced value if the data is wrong |
| `RUNWAY ... length unknown` | `runways.py ourairports <map>`, `runways.py osm <map> --names X`, DCS dump (`runways.py lua`), or research + `set` |
| An airfield DCS has is "not on the map" | Retribution's pydcs predates it. Upstream pydcs (github.com/pydcs/dcs, `dcs/terrain/<map>/airports.py`) may have it: check that every existing id/name is unchanged, back up and replace the converter venv's `dcs/terrain/<map>/airports.py` (done for GermanyCW, see its PATCHED.txt), rebuild `airport_cache.py <map>`. The Retribution desktop app (PyInstaller build) still cannot load such a campaign: say so |
| `scenery` objective skipped: no buildings | No `scenery.py import` for that map/area yet, or nothing of that category within `radius_m`: `scenery.py find` |
| `SceneryGroupError` in the Retribution load | A blue category zone with no white zone inside or a bad category: rebuild from the spec (never hand-edit zones) |
| `no clear ground within 1500 m` | City site or big forest on the charts: move it in the spec to open ground nearby (`site_check.py LAT LON --half H --max 5000`, `dcs_landclass.py png` to look), or `max_shift_m` |
| A spot the charts call clear is in a village or copse | The charts do not draw villages or small woods: move it by hand (satellite layer), `fixed: true` if needed, or `--osm` |
| Many `OFF-ROAD` route points | With the DCS road graph (rn4) there should be none: a `LEFT` line means no DCS road links the neighbours within 3x the straight line - add a `via` on a road DCS has (`rn4.py at MAP LAT LON`) and rerun roads.py. On the chart fallback: minor roads are not on the 1:500k charts; `roads.py --snap-charts` for the near ones; check in the mission editor |
| `checked: DCS map export 100 m` | No DCS on this computer (the cloud): placement used the coarse map export (geodata.py). Fine for drafts; rebuild on the PC before flying |
| Builder says `NO DCS charts` | DCS not at D:\DCS World (set DCS_PATH) or the map's RasterCharts missing: placement falls back to the landmap only; use `--osm` |
| `snap` finds nothing | No `import` for that map yet, or the map names its sites differently: re-run `lua --match ...` with names from the `import` type list |
