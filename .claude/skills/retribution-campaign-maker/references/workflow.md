# Workflow in full

The step-by-step detail behind SKILL.md's short workflow (moved here verbatim on 2026-12-29 so
SKILL.md stays short). Read the step you are on.

## Steps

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
   moment, FOBs on DCS's own heliports and barracks (`ingame.py find <map> LAT LON`; rule
   "DCS's own objects first"), at a real town only where DCS has neither, objectives at real sites, squadrons with real unit names
   at their real bases, fronts where the fighting was. Place every site from a source:
   `osm_lookup.py` (`--what military|bridge|port|power|airfield...`, `--place "name"`)
   gives real coordinates. On a map with prepared SAM sites (Syria, Sinai) list them before
   anything else (`sam_emplacements.py near`), give them to the SAMs, and keep every FOB, target
   and armour group off them. Use as many bases as the war had - any campaign size is fine -
   and fill the ground BETWEEN them (rule "Density and depth"): after the
   bases, fronts and the objectives you placed by hand, run `roads.py` (armour is placed on
   the road lines), then `layers.py plan <spec>` and paste what fits (armour on the roads,
   front belt, rear layer, coast), then `scenery.py suggest <spec>` for
   real infrastructure targets, military bases and power-grid IADS links;
   `layers.py check <spec>` until it shows no density warnings. Then `ingame.py check <spec>`:
   what each FOB, depot, HQ, radio site, motorpool and radar could use of DCS's own within
   8 km; `--write` moves the objectives there (FOBs by hand, then roads.py).
   Routes: just `from`/`to`; add a `via` hint only where the route must take a specific
   bridge or pass, ON that road.
6. **Roads**: on a PC with DCS use `roads.py <spec> --dcs`: it routes on DCS's own road graph
   (rn4) only, offline, with the roads and border crossings that map really has (Starfighter
   1968: 19 routes, 1364 of 1364 points on DCS roads in 14 s). Without `--dcs`, `roads.py <spec>`
   puts every route on real roads (OSRM; Valhalla for tracks and gorges), ends 3.5 km out of each base on the road (shorter between close bases),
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
     F10 town polygons; the sea "Sea5.1" on both. The "Runway" layer is paving only as material
     Runway5.1; Germany's Splatmap5.1 "Runway" is the grass inside a base's fence (read as open
     ground since 2026-12-28; before, every base was one big "road"). **Never decode screenshots or web tiles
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
   - **Prepared SAM sites** (Syria 85, 60 of them for a whole battery; Sinai): launcher pads,
     berms and shelters DCS's map makers built for SAMs. They are for SAMs only (rule "Prepared
     SAM sites are for SAMs" below). `sam_emplacements.py near <map> LAT LON --km 60` lists
     them; `snap <spec> --write` moves the spec's SAMs onto the free ones its side holds, by
     the doctrine spacing; the overlay shows them. A map without data: `scan <map>` first
     (offline, seconds: the pads painted on the terrain, Syria's kind; scanned 2026-12-28 and
     found none: Germany, Caucasus, Kola, Persian Gulf, Iraq, Afghanistan, Nevada, Marianas,
     Normandy, Sinai). Then, for sites built from scenery objects (Sinai's
     mounds), `lua <map> --miz` writes a mission the user flies once until dcs.log says
     SAMDUMP_DONE, and `import <map>` reads it. `scan` and `import` also write the converter's
     copy (`converter/data/emplacements`), which puts each launcher on a pad and the radar in
     the middle. Data per map: `<skill>\data\emplacements`.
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
