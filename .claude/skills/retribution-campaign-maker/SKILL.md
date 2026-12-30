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
.venv\Scripts\python.exe <skill>\scripts\sam_emplacements.py scan|near|snap|lua|import    DCS's prepared SAM sites: SAMs on them, nothing else
.venv\Scripts\python.exe <skill>\scripts\scenery.py lua|import|find|pick       DCS map buildings as targets
.venv\Scripts\python.exe <skill>\scripts\scenery.py airfield MAP [NAME] -v     each airfield's own fuel/ammo/hangar/building targets
.venv\Scripts\python.exe <skill>\scripts\dump_miz.py MAP a.lua [b.lua]         dump scripts as a ready-to-fly mission (or `--miz` on lua/types)
.venv\Scripts\python.exe <skill>\scripts\runways.py osm|ourairports|lua|import|set|show    runway length/surface per field
.venv\Scripts\python.exe <skill>\scripts\best_module.py [YEAR]                 best DCS module per aircraft
.venv\Scripts\python.exe <skill>\scripts\layers.py check|plan SPEC.yaml          density + placement vs good campaigns; proposes roads/belt/rear/coast
.venv\Scripts\python.exe <skill>\scripts\placement.py [CAMPAIGN.yaml ...]       where a campaign puts armour/EWR/missiles
.venv\Scripts\python.exe <skill>\scripts\dcs_surface.py index|show|at MAP ...   DCS terrain layers (the ALT/F10 map, from surface5)
.venv\Scripts\python.exe <skill>\scripts\rn4.py index|at|route MAP ...          DCS's road graph (what AI convoys drive on)
.venv\Scripts\python.exe <skill>\scripts\dcs_landclass.py at|road|png MAP LAT LON   DCS chart class (fallback where no surface5)
.venv\Scripts\python.exe <skill>\scripts\geodata.py fetch|info|at|road|height|place MAP ...   DCS map export (no DCS install: the cloud)
.venv\Scripts\python.exe <skill>\scripts\ingame.py find|heliports|check ...      DCS's own heliports, barracks and buildings, used before anything of ours
.venv\Scripts\python.exe <skill>\scripts\site_check.py LAT LON [--half M]      nearest ground clear of buildings/towns/woods/water
.venv\Scripts\python.exe <skill>\scripts\pad_ground.py MAP LAT LON [--heading H]   would DCS take a helipad there (slope, road)?
.venv\Scripts\python.exe <skill>\scripts\build_campaign.py SPEC.yaml [--install] [--osm]
.venv\Scripts\python.exe <skill>\scripts\validate_campaign.py campaigns\<id>\<id>.yaml
.venv\Scripts\python.exe <skill>\scripts\survey.py [campaigns...]   how shipped campaigns are built
.venv\Scripts\python.exe <skill>\scripts\targets.py SPEC.yaml                  strike target spacing, depth, defence: scorecard + warnings
.venv\Scripts\python.exe <skill>\scripts\make_campaign.py SPEC.yaml [--dcs]       the whole build in order, stops at the first blocker
.venv\Scripts\python.exe <skill>\scripts\regress.py                              scorecard of every campaign: what got worse
.venv\Scripts\python.exe <skill>\scripts\tiles_export.py MAP [--spec SPEC]       (PC with DCS) terrain layers + roads for the cloud
```

## Read first

- `references/research.md` - how to research the event, OOB, the target list by target set, places and equipment.
- `references/workflow.md` - every workflow step in full (map layers, dumps, overlay, build).
- `references/rules.md` - every rule in full, with the measurements and Magman102's own words.
- `references/troubleshooting.md` - symptom -> cause / fix.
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

## Workflow (the detail of every step: `references/workflow.md`)

1. **Scope with the user** in one short message: event and moment, the player's side (blue),
   stock or which mods, size (performance 0-3). If they already said, go.
2. **Research** (`references/research.md`): order of battle, bases, SAM sites, ships, dates,
   real coordinates, sources. Then **the target list by target set** (research.md 2b): command,
   electricity, oil, rail and bridges, production and storage, ports, garrisons - real ones.
3. **Map it to names** (`catalog.py`, `best_module.py`, `runways.py`): every unit name from the
   catalog; note each stand-in.
4. **Write the factions** (`<spec folder>/factions/*.json`) unless a stock faction fits.
5. **Write the spec** (`references/spec-format.md`): bases with their real owners, FOBs on DCS's
   own heliports and barracks (`ingame.py find`), fronts where the fighting was, the target list
   as `type: scenery` objectives on the real map objects (`scenery.py find`), placed by the
   strike target rules below. Then `roads.py`, `layers.py plan` (paste what fits),
   `scenery.py suggest`, `layers.py check` until clean, `ingame.py check`.
6. **Roads**: `roads.py <spec> --dcs` on the PC (DCS's own road graph), `roads.py <spec>` elsewhere.
7. **DCS map layers**: the map's terrain layers, charts, prepared SAM sites and building dumps
   (`dcs_surface.py`, `dcs_charts.py`, `sam_emplacements.py`, `scenery.py`); a map without a
   building dump gets one flight of `scenery.py lua MAP --with-types --miz`.
8. **Overlay**: `overlay.py <spec>` and look at it (it also previews F10 label clashes).
9. **Build**, 10. **Validate**: `make_campaign.py <spec>` runs density, ingame, build, validate and
   overlay in order and stops at the first blocker (`--dcs`, `--from STEP`); or run each script.
   Every builder WARNING fixed, `CONVERTER OK`, and the scorecard at the end of validate.log read.
11. **Install** when the user wants it playable: `build_campaign.py <spec> --install`.
12. **Report**: what was built, fronts, forces, stand-ins, liberties, warnings left, the scorecard,
    where the files are, the mission-editor check below.

After a change to the skill itself: `regress.py` (the scorecard of every campaign, and what got
worse).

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

`campaign.style: ace_combat` on any spec: unlimited player weapons with an ammo counter, loadout
presets, story briefings per side. Only when the user asks for Ace Combat, arcade or unlimited
ammo, a counter, story briefings or a fiction campaign: `references/ace-combat.md` (and the
section at the end of `references/workflow.md`).

## Rules that bite (one line each; the full rule, with numbers and Magman102's words: `references/rules.md`)

- **Strike targets by target set and depth (ideas Doc 2026-12-29; `targets.py`).** Strike targets
  of one side 3 km apart, 1.5 km from anything but their own air defence; nothing but the base's
  AAA / SHORAD within 3 km of a base (never an airfield's own tanks and tower as rear-layer
  targets); depth bands behind the front (tactical 10-40 km: dumps, HQs, bridges; operational
  30-100 km: rail yards, depots, garrisons; strategic where the real ones stand); AAA / SHORAD
  1-3 km from operational and strategic targets; each 5 km nearer its own base than any enemy
  base; one compound, one target (`categories:`); 2+ buildings except power and comms nodes;
  real bridges, rail yards, ports and refineries as map objects. `layers.py check` and the
  validator warn; the scorecard at the end of validate.log grades it against Starfighter 1968.
- **DCS's own objects first.** Heliports, barracks, depots, HQs, masts before anything of ours (`ingame.py`).
- **Prepared SAM sites are for SAMs.** Nothing else on them (`sam_emplacements.py snap`).
- **Density and depth.** Fill the ground between the bases (`layers.py plan`), Falcon is the model.
- **Armour, EWR and Scud placement.** Armour beside the supply roads, 1.2 km apart, stepping out along the road; EWRs spread and high; Scuds deep and off road.
- **Player transit, air balance, IADS sectors.** Attack squadrons near the front; fighters within 2:1; IADS nodes of 12 sites or fewer, within 80 km.
- **Era-aware layers.** SAM types from the faction's presets; AAA where it has no SHORAD.
- **Routes that double back.** Fix every `DOUBLES BACK` from roads.py.
- **Running dumps in DCS.** `--miz` writes a ready-to-fly dump mission; without pydcs it is written from `data/dump_template`.
- **Parking.** Fixed-wing stands before jets.
- **Level ground under our own pads.** 5 % slope at most (`pad_ground.py`).
- **Runways.** A runway that suits every fixed-wing squadron (`runways.py`).
- **Nothing in towns, woods or water.** The builder moves objectives to clear ground; check the overlay.
- **Few fronts, far apart.** Merge fronts under 30 km apart.
- **Front spacing.** Town FOBs 20 nm or more from enemy airfields.
- **Era SAMs only.** Long-range SAMs only where and when they were deployed.
- **SAM layers and spacing by doctrine.** Medium/long-range SAMs 12+ km apart and 10+ km behind the front.
- **Best module.** Each squadron on the best DCS version of its aircraft (`best_module.py`).
- **Mod switches.** A mod aircraft needs its `settings` switch, or Retribution strips it.

## Left for the mission editor

The builder sees DCS's charts, not DCS's actual road graph, buildings or trees. Tell the
user to open `<id>.miz` once in the DCS mission editor to check: route waypoints sit on
roads (especially the OFF-ROAD points in build_report.txt; move a `via` point in the spec
if not, then rebuild), SAM/FOB placeholders are not in villages or copses the charts do not
show, ships are in open water. Then rebuild and revalidate - never hand-edit the built miz (the next build
overwrites it).

## Troubleshooting

`references/troubleshooting.md`.
