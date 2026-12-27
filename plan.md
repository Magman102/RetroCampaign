# PLAN: Retribution → Persistent Dynamic DCS Server Campaign

**For:** Claude Fable 5.2 (implementer)  **Owner:** Magman102  **Date:** 2026-11-11
**Status:** Planning only. No code exists yet. This is the single, consolidated plan. It replaces `plan-1.md` and `plan-2.md`, which can be deleted.

---

## 0. How to use this plan

- Read sections 1–3 first (goal, owner's design pillars, what is in the folder). Then read 4–5 (architecture and converter) before writing any code.
- **Precedence:** the owner's design pillars (section 2) beat everything else. Where Retribution's behaviour and a pillar disagree, follow the pillar and say so in `docs/retribution-notes.md`.
- **"Verified"** means it was run or read in the files listed in section 3 on 2026-11-11. **"Confirm"** means check it before relying on it.
- All Retribution paths and line numbers refer to the source in the project folder (`dcs-retribution-dev`, Retribution **1.6.0-dev**, identical to GitHub `dcs-retribution/dcs-retribution` `dev` at commit `49e8067`, Aug 2026).
- You cannot run DCS. Every delivery must say plainly what was not tested in DCS. The owner tests on his dedicated server and returns `dcs.log` lines or screenshots.

---

## 1. Goal

Take any DCS Retribution **campaign template** (a `.yaml` + `.miz` pair from `resources/campaigns/`) and any two Retribution **preset factions** (`resources/factions/*.json`), and produce a **persistent DCS mission** that runs on a dedicated server for days. The war keeps moving in real time: both sides' AI fly packages, ground forces push and retreat, logistics move supplies, bases are captured, money is earned and spent, losses are replaced. Players join and leave at any time, and their actions count exactly like AI actions.

Campaign **decisions** (what to buy, what to attack, front-line stance, when a base falls) follow **Retribution's own logic** as closely as practical. Retribution makes these decisions once per turn outside DCS; here they are made inside DCS on repeating real-time cycles. Decisions Retribution never makes (where to put a FOB, roadblock, motorpool or SAM site, which airfield a squadron uses) are added as clearly marked extensions in the same planner (section 11).

### Inputs (owner decision)
- **Where:** the map, bases, front lines, supply routes and objective locations come from the **campaign `.miz` template** (and its `.yaml`).
- **Who:** the units for each side come from **any preset faction** in Retribution (132 load in the dev source), chosen per side, for example USA 2005 vs Russia 2010.
- The converter runs Retribution's own new-game generator with those inputs (section 5). This was **verified** headless (section 5.2).

### What "done" looks like
- Pick a campaign template and two factions, run the converter, start the server, leave it for 72 hours.
- Fronts have moved; at least one base has changed hands; both sides have bought, moved and lost aircraft, ground units and supplies; logistics cuts have had visible effects.
- Server restarts (planned or crash) resume from the last save with no duplicated or lost units beyond the autosave window.
- `dcs.log` shows no repeating errors; memory, unit count and F10 mark count stay flat.

### Non-goals
- Not a replacement for the Retribution GUI; no turn-by-turn mission generation.
- **No zone-style campaign.** No pre-made capture zones with fixed garrisons, no "zone A → zone B" chains like Foothold or Pretense. Territory comes from where forces are (section 9). Infrastructure is placed and moved by each side's commander (section 11). Airfields, ports and FOBs stay capturable as infrastructure because DCS airbases have owners.
- No MIST. No CTLD/CSAR in v1 (possible add-ons later). Retribution's in-DCS plugins are not used (section 21.4).
- Retribution's Pretense generator is a converter reference only. Its runtime makes Pretense decisions, not Retribution's (section 21.2).

---

## 2. Owner design pillars (highest priority)

1. **The front line is always drawn**: a smooth, flowing line between red and blue, like the DCS dynamic campaign trailers (section 9).
2. **Logistics is the backbone**: everything runs on supply, and cutting it has real, visible effects (section 10).
3. **No zones**: each side's own logic decides which airfields to use and where to set up roadblocks, FOBs, motorpools and air defence. It stays dynamic until a side is wiped out (section 11).
4. **Not limited by MOOSE**: MOOSE only where it helps; the raw DCS API and the project's own Lua everywhere else (section 6).
5. **Visibility**: front lines, main bases and infrastructure are **always shown to everyone**. Units follow **DCS's own fog of war** (section 12).
6. **Sides**: **both sides fly full AI air forces**. **Blue is the main player team**, and **red stays joinable and playable** (section 12).

---

## 3. What is in the project folder

Folder: `C:\RetroCampaign\`

| Item | What it is | Use |
|---|---|---|
| `dcs-retribution-dev\` | Retribution **source code**, version **1.6.0-dev** (changelog head "Retribution v1.6.0"), identical to GitHub `dev` @ `49e8067`. Includes `game/` (engine), `qt_ui/`, `resources/` (campaigns, factions, layouts, groups, payloads, squadrons, units, plugins, theaters), `docs/dev/design/turnless.md`, `tests/`. | **The** Retribution reference. The converter imports it; the Lua port is checked against it. Requires Python 3.11 + `requirements.txt` (pinned pydcs fork from GitHub). |
| `retmissionsave\black_sea.yaml` / `.miz` | The Caucasus "Black Sea" campaign template (17 bases; yaml lists squadrons per base, recommended factions USA 2005 / Russia 2010, campaign version 10.7). | **First test campaign.** |
| `retmissionsave\testsave.retribution` | A saved game (pickle), **written by the 1.5.0 build**, turn 2, USA 2005 vs Russia 2010, 17 CPs. | **Verified** to load with the dev source (section 5.2). Optional converter input and a fixture for tests. |
| `retmissionsave\retribution_nextturn.miz` | The mission Retribution generated for that save. | Shows Retribution's naming, warehouses, forced options and exported Lua data (section 5.5). |
| `retmissionsave\state.json` | Results file from that mission (all event lists empty). | Format of what DCS reports back (section 8.6). |
| `Foothold_SI_extended_6.4.8_Coldwar.miz` | A mature persistent multi-day server mission (Foothold, Sinai, Cold War). Engine in `l10n/DEFAULT/zoneCommanderv2.lua` (~114k lines), data in `MA_Setup_Sinai_extended.lua`, settings in `Foothold Config.lua`, own MOOSE `Moose_2026-10-11.lua`. | **Runtime design reference** only (persistence, idle suspension, director tick, drawings). No licence text found, so do not copy code (section 21.1). |
| `Moose_.lua` | MOOSE build, commit `69bb1ad`, 2026-11-08, compact build (no doc comments). | **The** MOOSE the runtime targets. Verify every call against it. Load only this MOOSE (Foothold and Retribution each carry another build). |
| `tools\headless_newgame_test.py` | Verified script: campaign template + two preset factions → full Retribution game → one AI planning turn, no GUI. | Starting point for the converter (section 5.2). |
| `plan-1.md`, `plan-2.md` | Earlier drafts. | Superseded by this file. Delete. |

The compiled Retribution 1.5.0 install was removed from the folder. That is fine: everything the plan needs is in the dev source.

---

## 4. Architecture

Two deliverables:

| Part | Runs where | Language | Job |
|---|---|---|---|
| **A. Converter** (`ret2dcs`) | Once, on a PC, before the server starts | Python 3.11, importing the Retribution source | Campaign template + two preset factions (+ start date and settings) → Retribution's own generated turn-zero theater → `RetroCampaign_Data.lua` + a prepared server `.miz`. |
| **B. Runtime** (`RetroCampaign`) | Inside DCS on the server, forever | Lua 5.1 (own code + raw DCS API + MOOSE where it helps) | Holds campaign state; runs the ported Retribution logic plus the extensions on real-time cycles; executes in DCS; saves and loads state. |

**Why split it:** a campaign `.miz` does not contain the real SAM sites, armour or buildings. It holds **marker units** that Retribution's `MizCampaignLoader` (`game/campaignloader/mizcampaignloader.py:42`) interprets: an M-113 marks a front line, an M1 Abrams an armour group, a Workshop a factory, an Ammunition depot static an ammo depot, a Garage_A a **motorpool**, an SKP-11 a FOB, an F-15C an off-map spawn, a Stennis/Tarawa a carrier/LHA, a HandyWind a shipping lane, and so on (constants at the top of that file). The real groups are generated from the chosen **factions**, **layouts** (`resources/layouts`) and **groups** (`resources/groups`) at new-game time. Re-implementing that would mean re-implementing most of Retribution, so the converter runs Retribution itself. The decision logic must live in DCS so the war moves in real time, so that part is ported to Lua.

---

## 5. The converter (`ret2dcs`)

### 5.1 Inputs
- `campaign`: a campaign yaml from `resources/campaigns/` (its `miz:` key names the template), e.g. `black_sea.yaml`.
- `blue_faction`, `red_faction`: preset faction **names** (the `"name"` field in `resources/factions/*.json`, e.g. `"USA 2005"`, `"Russia 2010"`). Default: the campaign's `recommended_player_faction` / `recommended_enemy_faction`.
- `start_date` (default: the campaign's `recommended_start_date`), budgets, `inverted`, `advanced_iads`, `squadrons_start_full`, carrier/LHA/navy switches, mod flags (all default off).
- Optional **alternative input**: a `.retribution` save (the owner can convert a game he has already set up or played in the GUI).
- Command line, for example: `python -m ret2dcs --campaign black_sea --blue "USA 2005" --red "Russia 2010" --out out/black_sea`.

### 5.2 Verified headless generation (2026-11-11, dev source, Python 3.11, Linux)
The following sequence ran successfully with **no GUI** (the script is in the folder as `tools\headless_newgame_test.py`; grow it into `converter/generate.py`):
1. `game.persistency.setup(user_folder, prefer_liberation_payloads=False, port=...)` (`game/persistency.py:332`).
2. `FACTIONS[...]` (`game/factions/__init__.py`, loader `factionloader.py:39`): 132 factions loaded. One faction failed on an unknown ship (`R05 Invincible`, a mod unit). Catch and skip such factions with a log line.
3. `Campaign.from_file(path)` (`campaignloader/campaign.py:64`) → `campaign.load_theater(advanced_iads)` (`:140`).
4. `GameGenerator(blue_faction, red_faction, theater, campaign.load_air_wing_config(theater), Settings(...), GeneratorSettings(...), ModSettings(...))` (`theater/start_generator.py:129`, `GeneratorSettings` `:58`) → `.generate()` → `game.begin_turn_0(squadrons_start_full=True)` (`game/game.py:363`).
5. Result for Black Sea, USA 2005 vs Russia 2010: generated in ~5 s; **17 control points** (8 blue / 9 red), **217 TGOs** (91 SAM, 50 EWR, 35 building, 34 vehicle group, 4 ship, 2 carrier, 1 LHA), **~1050 TGO units**, blue 19 squadrons / 174 aircraft, red 16 squadrons / 156 aircraft, 1 front line.
6. `game.initialize_turn(GameUpdateEvents())` (`game/game.py:436`) then planned a full ATO for both sides: **blue 15–16 packages** (mostly BARCAP and DEAD, plus AEW&C, CAS, anti-ship, strike, BAI), **red 14–15** (BARCAP, anti-ship, AEW&C, refuelling, CAS, DEAD, BAI, strike). Counts vary a little between runs because Retribution randomises flight sizes and red aggressiveness. So the commander runs headless too, which makes the Python-vs-Lua planner comparison (section 8.2) practical.

Gotchas found:
- `qt_ui/main.py` `create_game` (`:264`, CLI `new-game`) is **stale in dev**: it does not pass the new required `GeneratorSettings.squadrons_start_full`. Build `GameGenerator` directly as above, don't call `create_game`.
- pydcs logs "Cannot read registry keys / Couldn't detect any installed DCS World version" off Windows. Harmless for generation. On Windows set the DCS install path so payloads resolve (`qt_ui/liberation_install.py`, `inject_custom_payloads`).
- At turn 0, front-line **armour is still on order** (`total_armor` 0 at every CP): turn-0 procurement creates pending ground orders that deliver at the next turn. The converter exports pending orders and the runtime delivers them at campaign start.
- The alternative `.retribution` path: `persistency.load_game(path)` (`:425`, `MigrationUnpickler`) **loaded the owner's 1.5.0 save** in the dev source (turn 2, 17 CPs). It only failed on Linux because the pickle contains `WindowsPath`; on Windows it works as is. Saves are pickles: load only saves the owner made.

### 5.3 What the converter exports: `RetroCampaign_Data.lua`
One global table of plain data (no functions), written with Retribution's own Lua serializer `LuaData`/`LuaItem` (`missiongenerator/luagenerator.py:415`) or an equivalent:
- **meta**: campaign name, theater, Retribution version + commit, converter version, data-format version, factions per side, start date, the full settings snapshot (multipliers, aggressiveness, durations, doctrine).
- **controlPoints**: id, name, type (airbase / FOB / FARP / carrier / LHA / off-map), owner, position, DCS airbase id/name, base strength, garrison and pending ground orders, connected CPs, supply-route ids, capture radius (3000 m).
- **frontLines**: CP pairs, route geometry, initial position.
- **objectives** (TGOs): id, owner CP, category (SAM, EWR, building/factory/ammo/fuel/power/comms/oil/derrick, vehicle group, ship, missile/coastal, motorpool), position/heading, every group and unit with DCS type names, value/income, IADS role.
- **iads**: network nodes and links (`theater/iadsnetwork/`, campaign yaml `iads_config`).
- **squadrons**: id, side, home CP, aircraft type, size/owned, primary + secondary tasks, pilots, livery, payloads per task (from Retribution payload data), player-capable flag.
- **factions**: per side, the whole preset: aircraft, AWACS, tankers, front-line / artillery / infantry / logistics / air-defence units, preset groups (SAM layouts), naval units, carriers, missiles, doctrine, unit prices, building set. The runtime buys only from this list.
- **economy**: budgets, income per objective type (`config.py:6` `REWARDS`), multipliers.
- **network**: supply routes and shipping lanes (campaign), plus road/rail paths between logistics nodes precomputed where possible (section 10).

### 5.4 The server `.miz`
Written with pydcs (already a Retribution dependency), starting from the campaign template's terrain/theatre:
- Late-activated **templates** for every aircraft type × task loadout and every ground unit/group type the runtime may spawn (naming in section 15), or none if the runtime spawns everything with `coalition.addGroup` (preferred for ground; decide in Phase 1).
- **Airbase warehouses set to limited** at every airbase the campaign uses (fuel, munitions, aircraft), owners set per CP, dynamic slots enabled where players may spawn (section 12).
- **Forced options**: `optionsView = "optview_allies"` (= "Fog of war", **verified**: Retribution `settings.py:172` maps "Fog of war" → `Views.Allies`, and its generated mission contains exactly that value). Labels, RBDAI etc. as configured.
- Client/dynamic slots for blue (main) and red (smaller default set) (section 12).
- A trigger loading `Moose_.lua`, then `RetroCampaign_Data.lua`, then `RetroCampaign.lua`.
- Nothing else baked in: live units are spawned by the runtime, so the save file is the single source of truth.

### 5.5 What Retribution's own generated mission shows (`retribution_nextturn.miz`)
- **Unit/group naming**: units `"NNNN | <DCS type name>"` (e.g. `0923 | Admiral Kuznetsov`); flights `"<CP> <Task>|<coalition>|<id>|<type>|"`; infantry `"infantry|<a>|<b>|<type>| Unit NN"`. Capture trigger zones `CAPTURE-<n>`. Keep a stable, parseable scheme of the same kind so events map back to state.
- **Warehouses** (`warehouses` file in the miz): per airport `coalition`, `unlimitedFuel/Munitions/Aircrafts = true` (Retribution leaves them unlimited), `dynamicSpawn = true` at 45 airports, `allowHotStart`, `dynamicCargo`, fuel `InitFuel` per liquid, aircraft entries with `initialAmount`, `unlimited`, `wsType`, `linkDynTempl`. The converter must write **limited** values instead.
- **Forced options**: `optionsView = "optview_allies"`, `labels = 4`, `RBDAI = false`, `easyCommunication = false`.
- **Scripts loaded**: MIST, json, `dcs_retribution.lua`, Moose.lua, CTLD + config, Skynet + config. None of these are used by this project (section 21.4).
- **Exported data**: a `dcsRetribution` Lua table with `Airbases, Carriers (group/unit/callsign/radio/TACAN/ICLS), Tankers, AWACs, JTACs, Logistics, flights, crates, transports, TargetPoints, RedAA, BlueAA, IADS (Ewr, Sam, SamAsEwr per side), artilleryGroups, forwardObserverUnits` (`missiongenerator/luagenerator.py`). A good model for parts of `RetroCampaign_Data.lua`.

---

## 6. Runtime architecture

### 6.1 Layers: MOOSE where it helps

| Layer | Use for | Why |
|---|---|---|
| **Own Lua (no dependencies)** | State, persistence, HTN planner + Retribution port + extensions, front-line field/geometry, logistics graph and routing, auto-resolve, serialization | Pure logic; unit-testable in plain Lua 5.1 outside DCS; full control of per-tick cost |
| **Raw DCS API** (`rc_dcs` wrappers) | Spawning (`coalition.addGroup`), tasking (`Controller:setTask/pushTask/setOption`), `land.*` (roads, rails, height, surface, LOS), `world.addEventHandler`, `world.searchObjects` (bridges, scenery), Airbase owner control (`autoCapture(false)`, `autoCaptureIsOn()`, `setCoalition(n)`, `getCoalition()` with 3 = contested; since DCS 2.8.8.43489), warehouses (section 10.6), all F10 markups (section 9), `timer.scheduleFunction`, `net.*` | No overhead; markup moves, warehouses and airbase owners are simplest raw |
| **MOOSE** (`Moose_.lua`) | AIRWING / SQUADRON / AUFTRAG for AI air packages (section 8.3), FLIGHTGROUP / ARMYGROUP where their state machines save real work, INTEL (detection picture), MANTIS (IADS), optionally OPSZONE (capture checks), STORAGE (warehouse wrapper), OPSTRANSPORT (airlift) | Mature and verified; the air war is where MOOSE pays off most |
| **Server hook** (`Saved Games/DCS/Scripts/Hooks/rc_hooks.lua`, GameGUI) | Slot blocking (`onPlayerTryChangeSlot`) by base ownership and stock, admin chat commands | Mission scripts cannot refuse a slot |

Rules: one MOOSE instance only; no MIST; every raw call is wrapped in `pcall` with a `[RC]` log line; anything per tick gets a cost estimate.

### 6.2 Modules
Separate source files concatenated into one `RetroCampaign.lua` for deployment (the owner prefers standalone scripts).

| Module | Job |
|---|---|
| `rc_config` | All tunables: cycle lengths, turn equivalence, caps, bubble radii, mark budget, DEBUG flag, save path, per-coalition settings |
| `rc_state` | The single in-memory campaign state (mirror of Retribution's Game/Theater + logistics + emplacements). Only this module mutates it |
| `rc_persist` | Save/load, autosave, rotated backups, format migration (section 13) |
| `rc_theater` | CPs, objectives, front lines, emplacements; queries ("CPs on a front", "objectives owned by side") |
| `rc_economy` | Income, repairs, squadron deliveries, pilot replenishment |
| `rc_procurement` | Port of Retribution procurement |
| `rc_commander` | Port of the HTN planner, theater state, objective finder, primitive/compound tasks |
| `rc_opscmd` | Extension tasks: airfield use, FOBs, motorpools, roadblocks, air defence, supply routes, breakthrough focus (section 11) |
| `rc_air` | Packages → MOOSE AIRWING/SQUADRON + AUFTRAG; tracks missions; reports losses |
| `rc_ground` | Front formations per stance, ground tasking, transfers handed to logistics |
| `rc_logistics` | Stocks, production, consumption, convoys/trains/ships/airlift (live and virtual), supply levels |
| `rc_supply_effects` | Applies supply to the world: warehouses, sortie availability, stance caps, SAM reloads, FOB/FARP services |
| `rc_graph` | Logistics network: roads, rails, lanes, air links; Dijkstra/A*; edge cuts (bridges); route cache |
| `rc_capture` | Capture rule, ownership flips, airbase coalition, squadron relocation, slots |
| `rc_iads` | MANTIS per side from IADS data; rebuild on changes |
| `rc_virtual` | Spawn bubble, aggregation, auto-resolve |
| `rc_events` | One DCS event handler: births, deaths, kills, crashes, landings, takeoffs, captures, scenery deaths (bridges) |
| `rc_field` | Influence field, contour extraction, smoothing, temporal flow for the front line |
| `rc_geo` | vec2 maths, resampling, Chaikin/Catmull-Rom, Douglas-Peucker, point-in-polygon, intersections, land/water |
| `rc_draw` | F10 drawings: front line, bases, infrastructure, supply network (section 9, 12) |
| `rc_players` | F10 menus per coalition: status, mission board, stocks; player credit |
| `rc_dcs` | Thin raw-API wrappers with `pcall` and logging |
| `rc_debug` | Debug-only tools and marks behind `DEBUG` |

---

## 7. Time model: turns become cycles

Retribution's turn, in order:
- **End of turn** (`Game.finish_turn`, `game/game.py:302`): `turn += 1` → per coalition `end_turn` (`coalition.py:146`: air wing `end_turn` (relocations, pilot replenishment, aircraft deliveries) → budget += income → transit network → `transfers.perform_transfers`) → per CP `process_turn` (ground deliveries, parking, runway repair) → ships move → for each **blue** CP front line `update_position()` and `base.affect_strength(+0.2)` (`PLAYER_BASE_STRENGTH_RECOVERY`, `game.py:82`; only blue gets it) → weather.
- **Start of turn** (`Game.initialize_turn`, `:436`): win/loss check → bullseye, stats → threat zones → per coalition `initialize_turn` (`coalition.py:173`: clear ATO, reset air wing, refund outstanding orders, clear procurement requests, transit network, order airlift, plan transports, **`plan_missions`** (`:209`, skipped on turn 0), **`plan_procurement`** (`:220`)) → ground planner for every front CP.
- **After the mission** (`MissionResultsProcessor.commit`, `sim/missionresultsprocessor.py:26`): air losses → pilot experience → front-line losses → convoy/cargo-ship/airlift losses → motorpool losses → ground-object losses → runways → **front-line battle impact** → **captures** + redeploy → carcasses.

Runtime cycles (keep this order inside each cycle):

| Cycle | Contents (Retribution order) | Default |
|---|---|---|
| Live events | Loss accounting (air, ground, TGO, convoy, motorpool, runway), capture detection, bridge cuts | live |
| **Front cycle** | Front-line battle impact (8.6), front position | every "turn" |
| **Economy cycle** | Squadron `end_turn` → income → transit network → transfers/logistics step → CP deliveries → strength recovery (**both sides**) | every "turn", right after the front cycle |
| **Planning cycle** | Threat zones → commander HTN (8.2) + extensions (11) → schedule → procurement (8.5) → ground planner (8.4) | after the economy cycle |
| **Top-up planning** | Re-run the HTN against live state; may only **add** missions or **upgrade** a stance, never undo the turn's commitments | every 15 min |
| Drawing | Front field + drawings (9) | 30–60 s |
| Autosave | Save if dirty | 60 s + on capture + on mission end |

Procurement runs **after** planning on purpose: missions that could not be filled create `AircraftProcurementRequest`s, and those requests drive what gets bought. Keep that order.

**Turn length** (open question 1): Retribution plans a **60-minute** mission window (`desired_player_mission_duration`). Retribution's own turnless design note (`docs/dev/design/turnless.md`) assumes **one turn = 6 hours** of game time (4 per day). Default here: `TURN_MINUTES = 60` real time, with every per-turn rate (income, deliveries, replenishment, strength recovery, runway repair) scaled through one `rc_config` factor, so the pace can be slowed without touching the logic.

**Ideas taken from `turnless.md`** (Retribution's own roadmap for this exact problem):
- Combat is not simulated in detail. Engagements are "frozen" for DCS to resolve when players or live AI are present; otherwise a deadline triggers a strength-based **auto-resolve**.
- SAMs do not freeze engagements (their zones are too large); they "shoot" periodically at tracked groups with a kill chance. Use this for virtual (unspawned) air fights.
- The commander must be able to **abort missions** that are no longer viable, and re-plan against pending plans.
- Transports move per link with a designer-set or measured travel time; spawn at the most appropriate route waypoint.
- Turn-based systems become time-based: runway repair, unit delivery, pilot replenishment, income, weather.
- Track last known positions, fuel and weapon state; add **turnaround time** for landed aircraft before reuse.

---

## 8. Porting Retribution's logic (the brain)

Port **one-for-one** from the dev source, then document every rule, constant and line in `docs/retribution-notes.md`. Numbers marked *(setting)* are Retribution defaults from `game/settings/settings.py`: they become `rc_config` values, copied from the generated game's settings.

**Replace every "player = blue" assumption with per-coalition settings** (`is_player`, `player.is_blue`, blue-only strength recovery, red-only aggressiveness randomisation, player-only procurement switches). Both sides must run the full AI (section 12).

### 8.1 Source map (dev)

| Concept | Source |
|---|---|
| Turn order | `game/game.py` (`finish_turn` :302, `begin_turn_0` :363, `initialize_turn` :436); `game/coalition.py` (`end_turn` :146, `initialize_turn` :173, `plan_missions` :209, `plan_procurement` :220) |
| Campaign loading | `game/campaignloader/` (`mizcampaignloader.py` :42 marker types incl. `MOTORPOOL_UNIT_TYPE` :108, `campaign.py`, `campaignairwingconfig.py`, `campaigngroundconfig.py`) |
| Factions | `game/factions/faction.py` (`Faction` fields, `from_dict` :197), `factionloader.py` :39, `resources/factions/*.json` |
| Theater model | `game/theater/controlpoint.py`, `frontline.py`, `theatergroundobject.py` (`MotorpoolGroundObject` :663), `conflicttheater.py`, `transitnetwork.py`, `iadsnetwork/` |
| HTN planner | `game/htn.py` (`plan` :71) |
| Commander | `game/commander/theatercommander.py` (`plan_missions` :95), `theaterstate.py` (`clone` :119, `from_game` :158), `objectivefinder.py`, `battlepositions.py`, `tasks/compound/*`, `tasks/primitive/*`, `tasks/packageplanningtask.py`, `tasks/frontlinestancetask.py` |
| Package building | `commander/packagefulfiller.py` (`check_needed_escorts` :132, `plan_mission` :160), `packagebuilder.py` (`plan_flight` :43), `missionscheduler.py` :23; `squadrons/airwing.py` (`best_squadrons_for` :61) |
| Threat zones | `game/threatzones.py` (`for_threats` :215) |
| Ground war | `game/ground_forces/ai_ground_planner.py` (distances :32, group sizes :44, `reserve_armor_for` :121, `plan_groundwar` :159), `combat_stance.py`, `missiongenerator/flotgenerator.py` (`plan_action_for_groups` :534), `missiongenerator/motorpoolpopulator.py` |
| Procurement / economy | `game/procurement.py` (`calculate_ground_unit_budget_share` :52, `spend_budget` :98, `most_needed_unit_class` :166, `purchase_aircraft` :213, `ground_reinforcement_candidate` :256), `game/income.py` :25, `game/config.py` (`RUNWAY_REPAIR_COST` :4, `REWARDS` :6), `controlpoint.py` `income_per_turn` (:1194 base, :1427 airfield, :1805 FOB) |
| Results | `game/sim/missionresultsprocessor.py` (`commit` :26, `commit_front_line_battle_impact` :208, `redeploy_units` :337), `game/debriefing.py` :171 |
| Capture | `missiongenerator/triggergenerator.py` (`_create_capture_trigger` :183, `_generate_capture_triggers` :219); `controlpoint.py` (`TRIGGER_RADIUS_CAPTURE` :103, `capture` :1034) |
| Front position / strength | `theater/frontline.py` (`update_position` :90, strength ratio :191), `theater/base.py` (`affect_strength` :42) |
| Transfers | `game/transfers.py` (`perform_transfers` :725, `plan_transports` :742) |
| Squadrons | `game/squadrons/squadron.py` (`end_turn` :256, `replenish_lost_pilots` :262) |
| Doctrine | `game/data/doctrine.py` (`MODERN_DOCTRINE` :132, procurement ratios :158) |
| Turnless design | `docs/dev/design/turnless.md` |

### 8.2 The theater commander (HTN): port one-for-one

**Planner** (`game/htn.py`, ~126 lines): depth-first decomposition with a history stack. A primitive task whose preconditions hold applies its effects and is appended to the plan, otherwise the planner backtracks. A compound task tries each valid method in turn, pushing a clone of the state first. `TheaterCommander.plan_missions` calls `plan(state)` in a loop, executing each plan, until it returns `None`. `TheaterState.clone()` copies **lists only** (shallow); do the same in Lua.

**Root task order** (`tasks/compound/nextaction.py`, dev):
1. `TheaterSupport` → `PlanAewcSupport` (carriers + farthest-from-threat CP), `PlanRefuelingSupport` (closest-to-threat CP)
2. `ProtectAirSpace` → `PlanBarcap` per vulnerable friendly CP
3. `DefendBases` → per active front `DefendBase`: `DefensiveStance`, else `RetreatStance`, else `PlanCas`
4. `InterdictReinforcements` → `PlanConvoyInterdiction`, `PlanAntiShipping`
5. `AttackBattlePositions` → `PlanBai` per enemy battle position (blocking first), then `PlanArmedRecon` for the top 2 priority CPs
6. `CaptureBases` → per front `CaptureBase`: `BreakthroughAttack`, else `DestroyEnemyGroundUnits` (`EliminationAttack`, else `AggressiveAttack`, else `PlanCas`), else `ReduceEnemyFrontLineCapacity` (strike ammo depots when enemy deployable / own capacity > 1.5); then `PlanAirAssault` per vulnerable enemy CP
7. `AttackAirInfrastructure` → `PlanOcaStrike` per enemy airfield/FOB with ≥ 20 aircraft *(setting `oca_target_autoplanner_min_aircraft_count`)*
8. `AttackBuildings` → `PlanStrike` per enemy building TGO (not ammo depots; IADS buildings only with advanced IADS)
9. **`AttackMotorpools`** (new in dev) → `PlanMotorpoolAttack(motorpool, BAI)`, else `STRIKE`, sized from the reserve armour pool (`reserve_armor_for`), capped by `motorpool_spawn_cap` *(setting)*
10. `AttackShips` → `PlanAntiShip`
11. `DegradeIads` → `PlanDead`/`PlanAntiShip`: threatening air defences first, then LORAD/MERAD by (distance to priority CP − range), then detecting radars
12. `RecoverySupport` → `PlanRecovery`

**Persistent lists**: `threatening_air_defenses`, `detecting_air_defenses`, `vulnerable_control_points`, `control_point_priority_queue` are **not** copied on clone. When a BAI or strike fails because a SAM covers the target, the SAM is added to `threatening_air_defenses`, and `DegradeIads` later plans DEAD against it. This is how "kill the SAM first" emerges. Keep these as shared references in Lua.

**Primitive tasks** (`tasks/primitive/*.py`):

| Task | Precondition (beyond target-area check) | Effect | Flights |
|---|---|---|---|
| PlanBarcap | `barcaps_needed[cp] > 0` | decrement | BARCAP × size; purchase multiplier = rounds |
| PlanAewc | target in `aewc_targets` | remove | AEWC 1, ESCORT 2 |
| PlanRefueling | target in `refueling_targets` | remove | REFUELING 1, ESCORT 2 |
| PlanRecovery | `recovery_targets[cp] ≥ aircraft_per_recovery_tanker + 4` | subtract | RECOVERY 1 |
| PlanCas | front in `vulnerable_front_lines`, enemy has deployable units | remove | CAS × size, TARCAP 2, SEAD_SWEEP 2 |
| PlanBai | battle position still alive | eliminate | BAI min(4, units//4+1) + common escorts |
| PlanArmedRecon | CP in priority queue | remove | ARMED_RECON × size + escorts |
| PlanConvoyInterdiction | convoy in list | remove | BAI 2 + escorts |
| PlanAntiShipping | cargo ship in list | remove | ANTISHIP × size, ESCORT 2 |
| PlanAntiShip | ship threat or naval CP | eliminate ship | ANTISHIP × size (+1 flight if radar), ESCORT 2, SEAD 2 if radar |
| PlanStrike | target in `strike_targets` | remove | STRIKE min(4, ceil(units/2)) + escorts (+ tanker) |
| PlanOcaStrike | CP in `oca_targets` | remove | OCA_RUNWAY × size, OCA_AIRCRAFT 2 if cold start, escorts (+ tanker) |
| PlanMotorpoolAttack | motorpool in `motorpool_targets`, reserve > 0 | remove | BAI min(4, n//4+1) or STRIKE min(4, ceil(n/2)), escorts (+ tanker) |
| PlanDead | SAM threatening/detecting | eliminate | DEAD min(4, units//2+1), escorts, SEAD 2 if live radar (+ tanker) |
| PlanAirAssault | CP vulnerable, not a fleet | remove | AIR_ASSAULT × size + escorts |

- Flight size: random 2/3/4, weights 50/35/15 *(setting)* (`packageplanningtask.py` `get_flight_size` :226).
- Common escorts (`propose_common_escorts` :128): SEAD_ESCORT 2, ESCORT 2, SEAD_SWEEP 2, **added only if the route is threatened** (8.3).
- Target-area check (`target_area_preconditions_met` :188): for each enemy SAM/ship covering the target, weighted range = `max_threat_range × (100 − aggressiveness)/100 × factor` (factor 1.0 LORAD/MERAD, 0.9 SHORAD, 0.5 AAA; aggressiveness 20 *(setting)*). If inside, the task fails **and** the SAM goes into `threatening_air_defenses`.

**Front-line stances** (`tasks/frontlinestancetask.py`, `ground_force_balance` :55): balance = friendly deployable / enemy deployable (∞ if enemy 0). Breakthrough ≥ 2.0 and no enemy battle positions blocking capture; Elimination ≥ 1.5; Aggressive ≥ 0.8; Defensive ≥ 0.5; Retreat otherwise. Never downgrade in a pass (RETREAT < DEFENSIVE < AMBUSH < AGGRESSIVE < ELIMINATION < BREAKTHROUGH). Not allowed with 0 deployable units. Result written to `friendly_cp.stances[enemy_cp.id]`.

**State construction** (`TheaterState.from_game` :158, `objectivefinder.py`):
- Vulnerable friendly CPs (`vulnerable_control_points` :171): an operational enemy airfield within `airbase_threat_range` = 100 NM *(setting)*; carriers/LHAs always; off-map never. Red only: with chance `opfor_autoplanner_aggressiveness` (20 %) the range counts as 0. Make this per coalition.
- BARCAP rounds = ceil(mission duration / BARCAP on-station time) (60/60 min *(settings)*); carriers ×2.
- Battle positions (`battlepositions.py`): enemy vehicle groups per CP; **blocking** if within `CAPTURE_DISTANCE` 3000 m (:46).
- Priority CPs (`prioritized_points` :294): enemy CPs on an active front first, then by distance; isolated last.

### 8.3 Package building and the air war executor
- `plan_mission` (`packagefulfiller.py:160`): plan every non-escort flight. If a task can't be filled, record it, create an `AircraftProcurementRequest(near target, task, number × multiplier)`, release the reserved aircraft and drop the package. Otherwise build flight plans, then `check_needed_escorts` (:132): A2A escort only if the route crosses enemy aircraft threat zones, SEAD escort only if it crosses radar SAM zones.
- Squadron choice: `airwing.py` `best_squadrons_for` (:61): the closest capable squadron with free aircraft, primary task before secondary. **Extended here**: a squadron is unavailable if its base lacks fuel or the needed weapons (section 10.5) or is in a turnaround.
- Timing: `missionscheduler.py` (:23) spreads packages over the window. In real time: TOT = now + offset; MOOSE `AUFTRAG:SetTime(start, stop)`.

**FlightType → MOOSE AUFTRAG** (all constructors exist in `Moose_.lua`; grep each signature before use):

| Retribution | AUFTRAG | Notes |
|---|---|---|
| BARCAP | `NewCAP` (`NewGCICAP` for alert) | rounds from 8.2 |
| TARCAP / SWEEP | short `NewCAP` with `SetTime` | MOOSE has **no** sweep type |
| INTERCEPTION | `NewINTERCEPT` | |
| CAS | `NewCAS` / `NewCASENHANCED` | zone = front section |
| BAI | `NewBAI` | battle position, convoy or motorpool |
| ARMED_RECON | `NewCASENHANCED` around the CP or `NewRECON` | test both |
| STRIKE | `NewSTRIKE`, `NewBOMBING`, `NewBOMBCARPET` | |
| OCA_RUNWAY / OCA_AIRCRAFT | `NewBOMBRUNWAY` / `NewSTRIKE` on parking | |
| SEAD / SEAD_ESCORT / SEAD_SWEEP | `NewSEAD` / `NewSEADInZone` | |
| DEAD | `NewSEAD` + `NewBAI`/`NewSTRIKE` | |
| ANTISHIP | `NewANTISHIP` | |
| ESCORT | `NewESCORT` | spawn after the escorted flight is alive |
| AEWC | `NewAWACS` | |
| REFUELING / RECOVERY | `NewTANKER` / `NewRECOVERYTANKER` | |
| AIR_ASSAULT | `NewTROOPTRANSPORT` (helos **must land** to unload) | |
| TRANSPORT (airlift) | `NewCARGOTRANSPORT` / `NewTROOPTRANSPORT` / OPSTRANSPORT | logistics (10.4) |
| Ground stances | ARMYGROUP + `NewARMORATTACK` / `NewGROUNDATTACK` / `NewONGUARD` / `NewARMOREDGUARD` / `NewPATROLZONE` / `NewARTY` / `NewBARRAGE`, or raw routes | see 8.4 |

Use `AIRWING:AddMission` / `LEGION:AddMission` directly. **Do not** use MOOSE CHIEF/COMMANDER strategy to pick targets; target choice comes from `rc_commander`.

### 8.4 Ground war
- Front capacity (`controlpoint.py` :1213–1218): `min(perf_frontline_units_max_supply (60), 15 + 12 × ammo depots)` (`FREE_FRONTLINE_UNIT_SUPPLY` :101, `AMMO_DEPOT_FRONTLINE_UNIT_CONTRIBUTION` :102). Deployable = min(capacity, CP armour). **Here, an ammo depot only counts if it is stocked** (10.5).
- `plan_groundwar` (`ai_ground_planner.py:159`): per unit type, take `armour × min(capacity/armour, 1)` (≥ 1), split into groups sized by stance (:44: DEFENSIVE/AGGRESSIVE [2,4,6], RETREAT [2,4,6,8], BREAKTHROUGH [4,6,6,8], ELIMINATION [2,4,4,4,6], AMBUSH [1,1,2,2,2,2,4], SHORAD 1), assigned to a connected enemy CP. `MAX_COMBAT_GROUP_PER_CP = 10` (:17). The rest is **reserve**, `reserve_armor_for` (:121), which is what motorpools hold.
- Start distances from the front (:32, m): tank 2200–3200, APC/IFV 2700–3700, infantry 2800–3300, ATGM 5200–6200, recon 2000–3000, SHORAD 5000–8000, artillery 16000–18000, logistics 18000–20000.
- DCS behaviour per stance: `flotgenerator.py` `plan_action_for_groups` (:534): port as ARMYGROUP missions or raw routes.

### 8.5 Economy and procurement
- Income per turn (`income.py`): `(Σ CP income + Σ building income) × multiplier`. Airfield 20, FOB 10, others 0. Building income = alive statics × `REWARDS` (`config.py:6`: warehouse/ware/fuel/ammo 2, farp 1, factory 2.5, oil 10, derrick 8, village 0.25, allycamp 0.5). **Here, a source must also be connected to the network** to produce (10.3).
- Spend order (`spend_budget` :98): runway repairs (100 each) → ground share → `reinforce_front_line` → `purchase_aircraft` from procurement requests.
- Ground share (:52) with balance b = `auto_procurement_balance` (50 % *(setting)*, per side): `air_value × b / (air_value × b + armour_value × (1−b))`; turn 0: b.
- `ground_reinforcement_candidate` (:256): the front CP with the lowest allocation below `capacity × frontline_reserves_factor` (130 %), else a rear CP below `reserves_procurement_target` (10). Buy one unit of `most_needed_unit_class` (:166): the class furthest below the doctrine ratio (modern: TANK 3, IFV 3, ATGM 2, APC 2, SHORAD 2, ARTILLERY 1, RECON 1; `doctrine.py:158`), a random affordable unit of that class **from the side's preset faction**.
- `purchase_aircraft` (:213): for each procurement request, the best squadron in range with pilots, parking and capacity; unthreatened bases first.
- Deliveries arrive next turn (squadron `end_turn` :256; CP `process_turn`). Pilot replenishment min(4 *(setting)*, empty slots) per turn (:262).
- Bought ground units appear at a source or motorpool and must be **moved by logistics** to the front (10.4).

### 8.6 Results, front movement and capture
- **Events**: Retribution's `dcs_retribution.lua` records crash, unit-lost, kill, dead (with position and type), mission-end and base-capture events into `state.json` (sample in the folder). `rc_events` captures the same set directly into state, plus scenery deaths (bridges).
- **Front-line battle impact** (`missionresultsprocessor.py:208`), per front: ratio = (1 + enemy casualties)/(1 + own casualties); aggressive = stance in {AGGRESSIVE, ELIMINATION, BREAKTHROUGH}. Own units 0 → loss 0.5; enemy units 0 → win 0.5; own stance RETREAT → loss 0.5. Enemy casualties > own: win, BREAKTHROUGH or ratio > 3 → 0.5, ratio < 1.5 → 0.1, else 0.3. Own casualties > enemy: if aggressive and own alive > 2× enemy → win 0.1 (the following "> 3×" branch can never trigger because > 2× is tested first: port as written and note it), else loss (BREAKTHROUGH 0.5, else 0.3). A win while DEFENSIVE/AMBUSH is capped at 0.1. Apply ± delta to each side's `base.strength`, clamped 0..1 (`base.py:42`). Casualties = front losses since the last front cycle (live + auto-resolved).
- **Front position** (`frontline.py:191`): along the CP-to-CP route at `blue_strength / (blue + red) × length`, kept a minimum distance from each CP. Here this feeds the influence field as CP anchor weights (section 9).
- **Capture** (`triggergenerator.py:183`, radius 3000 m `controlpoint.py:103`): one zone per airfield/FOB (not carriers). Captured when **no ground unit of the owner is inside and at least one attacking ground unit is inside**. Runtime: a scheduled check per contested CP (MOOSE `OPSZONE` with `SetCaptureNunits`, `SetCaptureThreatlevel`, `SetCaptureTime`, `SetObjectCategories`, `OnAfterCaptured`, or a raw unit scan). Same rule.
- **Capture effects** (`ControlPoint.capture` :1034): refund ground orders → retreat ground units → squadrons relocate → release parking → depopulate uncapturable TGOs → change owner → strength to minimum → rebuild front lines → IADS update. Then `redeploy_units` (:337) moves armour from connected friendly CPs in. DCS side: `Airbase:autoCapture(false)` at start, `setCoalition` on capture, warehouse owner and slots updated.
- **IADS**: built at `begin_turn_0` from campaign `iads_config` (`theater/iadsnetwork/`). Export EWR / SAM / command / power nodes; MANTIS per side; rebuild when nodes die.

### 8.7 Transfers (read before Phase 5b)
`game/transfers.py` (~870 lines): `TransferOrder`, convoys, cargo ships, airlift, `plan_transports` (:742), `perform_transfers` (:725), transit network from the campaign's supply routes and shipping lanes (`theater/transitnetwork.py`), one leg per turn. Document it, then replace it with the real-time logistics of section 10 while keeping the same decisions (what moves where).

---

## 9. Front line: the trailer look (pillar 1)

**Visual target** (owner's screenshots from the DCS dynamic campaign trailer):
- A **red-side edge line** (magenta/pink) and a **blue-side edge line** (purple/violet), each drawn as two close parallel strands, smooth and flowing.
- In active sectors, a **FLOT line** between them: dark red with ticks (a "railroad"/zigzag pattern), plus black **dash-dot** phase lines through the contested band.
- Where the front is quiet, the two edges run **side by side** as one double border around each side's territory (a closed double outline, with bulges where one side pushes in). Where fighting is active they **separate**, and the gap is the contested band.
- DCS draws the unit icons itself. The script draws lines, fills and a few labels only.

**Computing it** (`rc_field` + `rc_geo`, pure Lua):
1. Inputs every 30–60 s: live ground groups in the bubble, virtual formations from state, emplacements (FOBs, roadblocks, SAM sites, motorpools), CP ownership with Retribution **base strength** (8.6). Weight = combat value × supply level (a starving formation pushes less).
2. **Influence field** on a grid over the contested area only (around active CP-to-CP corridors, 1–2 km cells; coarse elsewhere): `f(p) = Σ blue wᵢ·exp(−d²/2σ²) − Σ red wⱼ·exp(−d²/2σ²)`, plus CP anchors scaled by base strength. This is how Retribution's front-movement number moves the line, and live units bend it.
3. **Marching squares**: `f = 0` → FLOT; `f = +k` → blue edge; `f = −k` → red edge (the level-set method of the front-line paper in section 22). The edges are level sets of one field, so they **cannot cross**. That fixes the owner's earlier MapFrontline problem where the lines met and the drawing disappeared.
4. Join segments, drop tiny islands (or keep closed loops as **encirclement pockets**), clip at the coast with `land.getSurfaceType`.
5. Resample (2–3 km), 2 Chaikin passes (or Catmull-Rom), Douglas-Peucker to a point budget.
6. **Flow**: match points to last tick's line by arc length and move each toward its target by α ≈ 0.3 with a maximum step. No redraw for changes under ~300 m.
7. Quiet borders: away from active fronts both edges follow the territory boundary and are drawn close together.

**Drawing it in DCS** (`rc_draw`, raw API):
- `trigger.action.markupToAll(shapeId, coalition, id, point1, ..., color, fillColor, lineType, readOnly, message)`. Shapes: 1 line, 2 circle, 3 rect, 4 arrow, 5 text, 6 quad, 7 freeform (closed, ≥ 3 points). Line types: 0 none, 1 solid, 2 dashed, 3 dotted, 4 dot-dash, 5 long dash, 6 two-dash. Points are vec3 `{x, y = 0, z}`. Mark ids share one space with `markToAll`. Coalition **−1** = everyone (always, see section 12).
- **Open lines are chains of line marks**. Freeform shapes are closed (territory fill only). There is no width parameter, so "thick" means **two parallel strands** 150–300 m apart (the trailer lines are doubled anyway).
- **Move, don't recreate**: a fixed **pool of segment marks** per line, moved with `trigger.action.setMarkupPositionStart` / `setMarkupPositionEnd` (plus `setMarkupColor` / `setMarkupLineType`). Remove/add only when the segment count changes. **Confirm on the dedicated server in the first week**; fall back to remove/add with object-owned ids if needed.
- FLOT ticks: short perpendicular segments every ~1.5 km, alternating sides. Phase lines: `lineType 4`.
- Territory fill (optional): very low alpha freeform polygons; triangulate concave shapes (ear clipping). Outline only if fill misbehaves.
- **Mark budget**: ≤ ~300 marks for the front system (config); log the count in `[RC] stats`. There are user reports of F10 slowdowns with many shapes.
- **Test bed first**: run `rc_field` in plain Lua 5.1 on recorded positions and write SVG frames to tune the look before DCS (the owner already prototyped front lines in a 2D web test bed).

---

## 10. Logistics: the backbone (pillar 2)

ED describes the same idea for its official dynamic campaign: industrial capacity produces tanks, aircraft, ammo and fuel; goods move from production to depots as **visible vehicles**, so interdiction becomes a major mission type, and units away from players are **aggregated**. Falcon 4/BMS shows the failure to avoid: if supply only falls, the campaign stalls.

### 10.1 Network (`rc_graph`)
- **Nodes**: sources (factories, oil/derricks, ports, off-map spawns, rail yards from the campaign), depots (ammo/fuel TGOs, warehouses), airbases (real DCS warehouses), FOBs, motorpools, front formations, SAM sites, ships.
- **Edges**: roads (`land.findPathOnRoads('roads', ...)`), rail (`'rails'`: the hoggit page notes `'railroads'` is wrong), the campaign's supply routes and shipping lanes, air links.
- Precompute and cache paths between node pairs (converter or first start). Record which **bridges** each road edge crosses (scenery objects via `world.searchObjects`). A destroyed bridge cuts the edge; routes are recomputed with Dijkstra/A* in Lua.

### 10.2 Commodities
FUEL, AMMO, MATERIEL (ground units, i.e. Retribution armour counts), AIRFRAMES (squadron aircraft). Optional later: PARTS (repairs). Players' airbases convert AMMO into real DCS weapon counts through a table (open question 4).

### 10.3 Flows: extend Retribution
- Income (8.5) remains the industrial output. Sources produce only if alive **and connected** to a depot.
- Procurement (8.5) decides what to buy from the **preset faction**. Bought units appear at a source or motorpool and are transported to the front, which is what Retribution's transfers model (8.7), now real-time.
- Fuel and ammo flow sources → depots → airbases / FOBs / front formations / SAM sites on a pull model: each consumer has a target stock; the logistics planner sends the cheapest feasible shipment along the safest route (threat zones from 8.2).
- Keep a **minimum trickle** at every connected node and cap idle attrition so the war never freezes.

### 10.4 Movement and interdiction
- **Inside a bubble**: convoys are real groups on roads (raw `coalition.addGroup` + road route, or ARMYGROUP); trains on rails where the map has them; ships on lanes; airlift as real transport flights.
- **Outside**: virtual, moving along the cached path at road speed. If an enemy flight is tasked against one or a player comes near, it is spawned at its current path position; otherwise attacks are auto-resolved (turnless-note SAM model).
- Retribution's `InterdictReinforcements` already plans against convoys and cargo ships. With real-time logistics there are always convoys on the road, so interdiction happens often. That is the intended gameplay.
- New logistics targets for the planner (11): bridges, rail yards, fuel/ammo depots ranked by how much they feed the front.
- Saved: stocks, convoys in transit (path index + cargo), cut edges.

### 10.5 Real effects (`rc_supply_effects`)

| Shortage | Effect in game |
|---|---|
| Airbase jet fuel low/out | AI packages from that base are not planned (squadron unavailable in 8.3). Players can't refuel: the DCS warehouse is limited and drained |
| Airbase weapons out | That weapon disappears from player loadouts (warehouse count 0); AI payloads needing it are skipped |
| Airbase airframes out | Dynamic slots for that type are unavailable (warehouse aircraft count 0). Start counts ≥ 1 and reduce: there are reports of templates misbehaving when a count starts at 0 and is raised later |
| Ammo depot unsupplied | Front capacity `15 + 12 × depots` counts only stocked depots, so the front force shrinks |
| Front formation < 50 % supply | Highest stance capped at DEFENSIVE; < 25 % → RETREAT; 0 % for a while → surrenders/disbands (losses). Applied as a multiplier on deployable units before the stance tasks, so Retribution's thresholds do the rest |
| SAM site out of missiles | Goes silent (removed from MANTIS) until resupplied; radar repairs need materiel |
| FOB/FARP unsupplied | No helicopter rearm/refuel, no forward spawning, no staging |
| Source cut off | No production, so income drops even though it is intact |

### 10.6 DCS warehouse API (raw; verified through the owner's MOOSE `STORAGE` wrapper which calls them)
`Airbase:getWarehouse()`, `Warehouse.getCargoAsWarehouse(...)`, `warehouse:getInventory()`, `getItemCount(name)`, `addItem(name, n)`, `removeItem(name, n)`, `setItem(name, n)`, `getLiquidAmount(type)`, `addLiquid`, `removeLiquid`, `setLiquidAmount(type, kg)`. Liquids: 0 jet fuel, 1 avgas, 2 MW50, 3 diesel. An **unlimited** category returns an empty inventory, so the converter writes **limited** warehouses (5.4).

---

## 11. No zones: each side runs its own theater (pillar 3, `rc_opscmd`)

Territory is the influence field (9). What a side **owns and builds** is decided by its commander. These are **extension (EXT) tasks** in the same HTN, run after Retribution's root tasks in the planning cycle, with the same precondition/effect/execute structure (the persistent-list trick works for them too). A "Retribution-only" mode disables them for fidelity tests.

| EXT task | Decides | Inputs | Output |
|---|---|---|---|
| `ManageAirBasing` | Which owned airfields each squadron uses | Distance to the front (outside artillery/SAM reach, inside range), runway, stocks, threat zones, parking | Relocation as ferry flights; base stocked first (Retribution supports relocation via squadron `destination`) |
| `EstablishForwardBases` | Where to build FOBs | Points 10–25 km behind own front on a main supply route, flat open land (`land.getSurfaceType`, slope from `land.getHeight`), outside enemy artillery/SAM reach | Engineer convoy with materiel; on arrival a FOB node: forward depot, FARP, staging. Capturable (3 km rule) |
| `PlaceMotorpools` | Where reserves park | Reserve armour (`reserve_armor_for`), near depots, 20–40 km behind the front | Motorpool emplacement holding the reserve. Retribution dev only uses **campaign-authored** motorpools (Garage_A markers) plus `PlanMotorpoolAttack`; here placement is dynamic, and Retribution's attack task still targets them |
| `ProtectSupplyRoutes` | Roadblocks and checkpoints | Own supply edges near the front, bridges and choke points, enemy approach roads (field gradient) | Small groups (APC + infantry + MANPADS from the faction) on road segments; raise enemy convoy risk |
| `PositionAirDefenses` | SAM siting | Value protected (depots by throughput, FOBs, airfields), enemy air activity heat map, EWR gaps; SHORAD with formations and convoys | Moves for mobile SAMs, **shoot-and-scoot** after firing or detection (cooldown, fuel cost), MANTIS rebuilt |
| `SustainLogistics` | What ships where, by which route | Stocks vs targets, threat-weighted routes, transport | Convoy/train/ship/airlift orders (10) |
| `ConcentrateForBreakthrough` | Where on a front to push | Weakest enemy section along the FLOT, own supply | Formations assigned to sections; feeds stance per front |
| `AbortNonViableMissions` | Cancel packages | Target gone, route newly threatened, base out of fuel | Mission aborts (turnless note) |

Rules: everything placed costs materiel, needs supply, is persisted, can be found by enemy recon/INTEL and attacked, and is **re-decided every planning cycle with hysteresis** (Foothold's director re-assesses every 90 s and only switches when a new option scores 1.35× better: copy that idea). Nothing is pre-placed beyond Retribution's turn-zero theater. The campaign runs until a side is wiped out (open question 5).

---

## 12. Visibility and sides (pillars 5 and 6)

**Always shown to everyone** (script drawings, coalition −1, readOnly):
- The front-line system (section 9).
- **Main bases**: airfields, FOBs, ports and carriers, owner colour and name; re-coloured on capture; a contested style when `Airbase:getCoalition()` returns 3 or a capture is in progress.
- **Infrastructure**: factories, oil/refineries, fuel and ammo depots, power, rail yards, bridges, and the supply-network lines in use, each styled intact / damaged / destroyed / cut-off.

**Never drawn by the script**: any unit, either side: formations, convoys and trains, SAM/EWR sites, roadblocks, motorpool vehicles, ships, aircraft. A supply line may show "in use", never the convoy on it. Units follow DCS's own fog of war: forced option `optionsView = "optview_allies"` = **"Fog of war"** (verified, 5.4). Open question 2 covers the stricter "Allies only" (`optview_onlyallies`).

**Sides**:
- **Both coalitions run the full AI**: commander, ATO, stances, procurement, logistics, EXT tasks. Blue's AI flies with or without blue players, red's with or without red players. The converter forces Retribution's automation settings on for both sides (auto ATO, front-line stance, reinforcements, runway repair).
- **Blue is the main player side**: most client/dynamic slots (all types in blue squadrons at blue airfields, FOBs and carriers) and the player helpers.
- **Red is fully playable**: dynamic slots at red airfields for red squadron types (smaller default set, configurable), the same F10 menus in red's coalition menu, the same warehouse rules and slot control. **No code may assume player = blue.**
- **Players and the AI plan**: player sorties are not reserved in the ATO. The AI plans as if no players exist. Players fly freely or pick a task from the F10 **mission board** (current packages and unfilled proposals). Player kills, losses and captures feed the same state.
- **Same airframe pool**: a player who spawns takes the aircraft from that base's warehouse and squadron; a shoot-down or crash is a squadron loss; a landing at a friendly base returns it to that base's stock.
- **Slot control**: dynamic slots follow warehouse counts (set the wrong side's counts to 0 at a captured base). The server hook blocks static slots at bases a coalition no longer owns or that are out of stock.
- **Balance knobs**: per-coalition income multiplier, slot sets, AI aggressiveness, optional intensity scaling by player count (open question 3).

---

## 13. Persistence

- DCS's scripting environment is sanitized (`io`, `lfs`, `os` removed). Saving **requires** the server's `Scripts/MissionScripting.lua` to keep `io` and `lfs` (Retribution ships a desanitized copy at `resources/scripts/MissionScripting.lua`). Document the security trade-off. Without it, run in "no persistence" mode with a warning. `Moose_.lua` logs a warning at load when `io`/`lfs` are missing: use that as the self-test.
- Save file: `lfs.writedir() .. "RetroCampaign/<campaign>_state.lua"`, written to a temp file then renamed; keep the last 10 rotated backups; a format version in the file (refuse newer, migrate older).
- Saved: everything in `rc_state` (ownership, strengths, budgets, squadrons and pilots, aircraft per base, ground units per CP/front/formation with positions, objective unit status, emplacements, stocks, convoys in transit, cut edges, cycle timers, campaign clock). Not saved: live DCS handles.
- On load: rebuild from state. Aircraft airborne at save time return to their bases' stock (no mid-air respawns). Ground units respawn inside the bubble, virtual outside. Warehouses are rewritten from state.
- Assume mission restarts every 6–12 h; the campaign must look continuous.
- Proven patterns to follow: Foothold `Utils.saveTable` (`zoneCommanderv2.lua:7139`) / `Utils.loadTable` (:7255) with a staged backup, `getStateTable` (:25367), `saveToDisk`/`loadFromDisk` (:44125/:44149), update 10 s / save 60 s; Pretense `PersistenceManager` (restore order zones → missions → battlefield → squads → targets → carriers); MOOSE `UTILS.SaveToFile`/`LoadFromFile`/`CheckFileExists` (`Moose_.lua` :3759/:3780/:3809); Retribution's `dirty_state` flag (write only on change).

---

## 14. Performance and server stability

- **Spawn bubble**: ground units and objectives exist as live groups only within X km of a player, an active AI package's target, or an active front section. Outside they are numbers in state. Foothold does this with `autoSuspendNmBlue/Red = 80/120` (`zoneCommanderv2.lua:8523`), `_autoZoneSuspend` (:37071), `_proximityWakeSuspendedZones` (:36702): copy the idea, not the code.
- **Auto-resolve** for virtual fights: front-line attrition feeding Retribution's battle-impact rule (8.6); air/SAM per the turnless note; Retribution's turn simulator `game/sim/combat/` (`aircombat.py`, `defendingsam.py`) as a model.
- **Hard caps**: live ground groups, airborne AI flights, concurrent packages per side; F10 marks.
- **Timers**: each is one permanent instance or self-stopping with a cap; no per-event closures; prune every table keyed by unit/group name. Time-slice heavy work (HTN pass, field computation) across frames.
- **Cleanup**: wrecks removed after a delay; finished AUFTRAG/OPSGROUP objects released.
- **Telemetry**: every economy cycle one `[RC] stats` line: live/virtual groups, airborne flights, queued missions, convoys, marks, supply per side, Lua memory (`collectgarbage("count")`). A 24 h soak must show these flat.
- State the cost of each cycle in the README.

---

## 15. Mission editor and naming conventions

- Group/unit names follow a stable parseable scheme like Retribution's (5.5), so every DCS event maps back to state: e.g. `RC|<side>|<kind>|<stateId>|<type>`.
- Templates if used: `TPL_<SIDE>_<ROLE>_<TYPE>[_<LOADOUT>]`, late activated.
- Zones are created by script only.
- The runtime header lists every editor object it expects; a `validate()` step logs anything missing by name and disables only the features that need it.

---

## 16. Engineering rules (not optional)

1. **Real APIs only.** Check every MOOSE call against `Moose_.lua` (grep `function CLASS:Method`). Raw DCS calls follow the same rule (hoggit wiki / DCS changelog, newer ones confirmed in game). If a call cannot be verified, guard it (`if obj.method then`) and log it.
2. **MOOSE where it helps, not everywhere** (section 6.1).
3. **Lua 5.1** (DCS): no `goto`, no `//`, no bit operators. Syntax-check every file (`luac5.1 -p`).
4. **Isolate optional parts**: a failing escort, drawing or IADS rebuild must not stop the economy or strikes. `pcall` per component, `[RC]` log lines.
5. **Late-activated groups are templates, not alive**: check them via `_DATABASE.Templates.Groups[name]`.
6. **Helicopters must land to unload troops.**
7. **F10 drawings**: one object owns its mark ids; redraw only past a threshold; keep the old drawing if building the new one fails; must work on a dedicated multiplayer server.
8. **DEBUG flag** for menus, marks, on-screen text; strip debug output in the final build.
9. **Pure logic is tested outside DCS** in plain Lua 5.1: planner, field, graph, logistics, persistence. Planner fidelity: feed the same theater snapshot (exported by the converter from a generated or loaded game) to Retribution (Python, headless) and to the Lua port, and compare the proposal lists.
10. Say what was not tested in DCS in every delivery.

---

## 17. Phases and acceptance tests

| Phase | Build | Owner checks |
|---|---|---|
| **0. Study** | `docs/retribution-notes.md` (section 8 checked line by line against dev), mapping tables, turnless notes | Approves the notes |
| **1. Converter + static world** | `ret2dcs`: campaign template + two preset factions → data `.lua` + server `.miz` (limited warehouses, Fog of war, slots); runtime spawns the turn-zero world and the always-on base/infrastructure drawings | Mission loads; map matches what Retribution shows for the same campaign and factions |
| **2. Persistence + events** | `rc_state`, `rc_persist`, `rc_events` | Kill something, restart, it stays dead |
| **3. Economy + procurement** | Income, repairs, replenishment, buying from the preset faction | `[RC]` log matches Retribution's rules |
| **4. Air war** | Commander port (air tasks), `rc_air`, IADS, both sides | Packages launch against sensible targets; losses reduce squadrons; planner comparison passes |
| **5. Ground war + capture** | Stances, front formations, capture, relocation | A base flips; slots and warehouses update |
| **5a. Front-line renderer** (can start in parallel from Phase 1) | `rc_geo`, `rc_field`, `rc_draw`; SVG test bed first | Trailer-style lines flow, never cross, survive 24 h on the dedicated server |
| **5b. Logistics** | `rc_graph`, `rc_logistics`, `rc_supply_effects`; warehouse sync; bridges | Cutting a road or killing convoys visibly starves a base or front within a cycle or two; players see empty warehouses |
| **5c. Operational commander** | `rc_opscmd` EXT tasks | Each side builds and moves FOBs, motorpools, roadblocks and SAMs itself |
| **6. Virtualization + caps** | Bubble, auto-resolve, cleanup | 24 h soak: stats flat, no repeating errors |
| **7. Players** | Mission board and status for **both** coalitions, player credit, airframes from stock, slot control both sides | A blue and a red player both join, see front/bases/infrastructure but not enemy units, and their sorties change state |
| **8. Polish + release** | Strip debug; README (install, MissionScripting change, restart schedule, config, converter usage); performance notes | 72 h run meets the done criteria |

---

## 18. Repository layout

```
retro-campaign/
  plan.md
  docs/retribution-notes.md        (Phase 0 spec)
  docs/mapping-tables.md           (FlightType → AUFTRAG, unit roles, commodities)
  converter/                       (Python ret2dcs: generate.py, export.py, miz.py)
  converter/tests/                 (Black Sea fixture; planner snapshot export)
  runtime/src/                     (rc_*.lua)
  runtime/build/RetroCampaign.lua  (concatenated)
  runtime/tests/                   (plain Lua 5.1 tests; SVG front-line test bed)
  hooks/rc_hooks.lua               (server GameGUI hook)
  out/<campaign>/                  (generated data .lua + server .miz)
  README.md
```

---

## 19. Risks

- **Planner thrash**: live re-planning can cancel and re-queue. Commit to a turn's plan; top-ups only add (section 7); hysteresis on EXT tasks.
- **Planner cost in Lua**: Retribution clones state and uses shapely threat polygons. Use circle threat models and time-slice the pass. Measure in Phase 4.
- **Logistics death spiral**: keep a minimum trickle, cap attrition, log supply per side every cycle.
- **Front-line cost and marks**: grid only around active corridors; mark budget; `setMarkup*` on a dedicated server is unproven, so test early.
- **Warehouse quirks**: unlimited categories hide inventory; zero-count dynamic templates misbehave; captured bases may still offer the old side's aircraft. Build a warehouse test mission in Phase 5b.
- **DCS ground pathing** is unreliable on long routes: virtual movement between bubbles, live only near players.
- **Retribution version drift**: the converter imports internal APIs. Pin the dev commit (`49e8067`) and record it in `meta`. `create_game` is already stale in dev (5.2).
- **Faction data errors**: some presets reference mod units (one failed to load). Validate the chosen factions at convert time and list missing units.
- **MOOSE**: three builds exist in the folder's sources; load only `Moose_.lua`. Retribution's changelog notes a past "pretense generation and moose script conflicts" fix, so double-loading is a known failure.
- **Licences (not legal advice)**: Retribution is LGPL-3.0, so the Lua port is a derivative: keep the licence and credit. Foothold, Pretense and Crossfire: design references only unless the authors agree.

---

## 20. Open questions for the owner (defaults in brackets)

1. "Turn" length for economy, deliveries and front movement: 60 min real time, or slower (Retribution's turnless note assumes 6 h)? [6h]
2. F10 view: "Fog of war" (`optview_allies`) or the stricter "Allies only" (`optview_onlyallies`)? [Fog of war]
3. Scale red AI intensity with the number of blue players online? [off, config switch]
4. Commodity detail at player airbases: abstract ammo converted to real DCS weapon counts through a table? [yes]
5. End condition: a side is out when it has no airfields/FOBs **and** no formations, or when it has no connected production? [both, configurable; then announce, wait 30 min, restart from turn zero]
6. OK to modify the server's `MissionScripting.lua` to keep `io`/`lfs` for saving? [yes]
7. Server mission restart interval? [8 h]
8. First test pair: Black Sea with USA 2005 vs Russia 2010 (the campaign's recommended factions and the owner's test save)? [yes]
9. Foothold's role: design reference only, or reuse some systems (shop/ranks, CTLD supply, player missions) with the author's permission? [reference only]

---

## 21. Reference map (non-Retribution)

### 21.1 Foothold (runtime design reference)
`l10n/DEFAULT/zoneCommanderv2.lua` (engine), `MA_Setup_Sinai_extended.lua` (data), `Foothold Config.lua`. Load order: MOOSE → AIEN → localization → zoneCommanderv2 → config → setup → CTLD → EWRS → splash damage → welcome/Zeus.

| Need | Where Foothold does it | Take away |
|---|---|---|
| Object model | `BattleCommander` (:11974, `new` :17020, `init` :29850, `update` :42900); `ZoneCommander` (:45410, `capture` :55744, `upgrade` :56073, `update` :54334); `bc:addConnection` (79 links) | CP objects with side, templates, connections |
| Strategic tick | `Director` (:70172; `update` :94987; `_selectCampaignStrategy` :76239; reassess every 90 s, switch only at 1.35× score) | Commitment and hysteresis |
| Capabilities | `DirectorCapability`, `GroupCommander` (:56294, `shouldSpawn` :65777) | "This base can launch this" = squadrons |
| Economy | `BudgetCommander` (:95421) | Simpler than Retribution's; not used |
| Logistics | `LogisticCommander` (:96696), CTLD | Later player logistics |
| Persistence | section 13 | |
| Spawn bubble | section 14 | |
| Drawings | territory overlay (:39065 and neighbours), supply/attack arrows | Next to section 9 |
| Player missions/ranks/shop | `MissionCommander` (:101528) | Out of scope for v1 |

### 21.2 Retribution's Pretense generator (converter reference)
`game/pretense/pretensemissiongenerator.py`, `pretenseluagenerator.py` (zones per CP, zone connections `:1495`, ground templates per side, carriers, supply points), `pretensetgogenerator.py`, `pretenseaircraftgenerator.py`, `pretensetriggergenerator.py`; Lua in `resources/plugins/pretense/`. Reuse the ideas for exporting TGOs as templates, CPs with connections and squadrons as air templates. Do not reuse the Pretense runtime.

### 21.3 MOOSE (`Moose_.lua`, 69bb1ad, 2026-11-08)
- Present (method counts): AUFTRAG 231, AIRWING 58, SQUADRON 15, BRIGADE 15, PLATOON 4, FLEET 13, LEGION 61, CHIEF 93, COMMANDER 52, OPSZONE 57, OPSTRANSPORT 85, INTEL 92, MANTIS 104, SHORAD 24, WAREHOUSE 165, ARMYGROUP 54, FLIGHTGROUP 141, TARGET 53, STRATEGO 49, EASYGCICAP 64, CTLD 197, CSAR 65.
- AUFTRAG constructors: `NewANTISHIP, NewHOVER, NewLANDATCOORDINATE, NewPATROL_RACETRACK, NewORBIT*, NewGCICAP, NewTANKER, NewAWACS, NewRECOVERYTANKER, NewINTERCEPT, NewCAP, NewCAPGROUP, NewCAS, NewCASENHANCED, NewFAC, NewFACA, NewBAI, NewSEAD, NewSEADInZone, NewSTRIKE, NewBOMBING, NewSTRAFING, NewBOMBRUNWAY, NewBOMBCARPET, NewGROUNDESCORT, NewESCORT, NewRESCUEHELO, NewTROOPTRANSPORT, NewCARGOTRANSPORT, NewFREIGHTTRANSPORT, NewARTY, NewBARRAGE, NewPATROLZONE, NewCAPTUREZONE, NewARMORATTACK, NewGROUNDATTACK, NewNAVALENGAGEMENT, NewRECON, NewAMMOSUPPLY, NewFUELSUPPLY, NewREARMING, NewALERT, NewONGUARD, NewAIRDEFENSE, NewEWR, NewNOTHING, NewARMOREDGUARD, NewFromTarget, NewAUTO`. No SWEEP.
- Executors: `AIRWING:AddSquadron` :88557, `AIRWING:NewPayload` :88602, `SetTakeoffCold/Hot/Air` :88935–88943, `SetDespawnAfterLanding/Holding` :88967/:88975, `SQUADRON:New` :124201, `BRIGADE:New` :98137, `BRIGADE:AddPlatoon` :98154, `PLATOON:New` :119459, `LEGION:AddMission` :107822.
- `OPSZONE`: capture zone states, draw/mark options, capture rules, FSM events (fits 8.6).
- `STRATEGO`: node graph of airbases/ports/FARPs with routes (`AnalyseRoutes`, `FindRoute`, `FindNeighborNodes`). A graph helper only; its target choice is not Retribution logic.
- Persistence helpers: `UTILS.SaveToFile` :3759, `LoadFromFile` :3780, `CheckFileExists` :3809, `SaveStationaryListOfGroups` :3856, `SaveSetOfGroups` :3881, `SaveSetOfStatics` :3913, `LoadStationaryListOfGroups` :3943, `LoadSetOfGroups` :4036, `LoadSetOfStatics` :4168.
- `STORAGE` wraps the raw warehouse API (10.6).

### 21.4 Retribution's in-DCS plugins (not used)
`resources/plugins/` (dev): base (MIST, json, `dcs_retribution.lua`, its own Moose.lua), ctld, arty, artymbot, bigeye, dismounts, ewrj, ewrs, herculescargo, lotatc, skynetiads, splashdamage3, airboss, MooseSoundhandler, MooseAutolase, MooseMarkerOps, pretense. **Drop** base (replaced by `rc_events`/`rc_persist`, and it loads MIST and a second MOOSE). **Replace** Skynet with MANTIS. Optional later: ctld, ewrs, splashdamage3, airboss, autolase, lotatc, all independent of the campaign logic and kept out of v1 so stability problems are easy to trace.

---

## 22. Web resources

**Similar campaigns and engines**

| Resource | Why it matters |
|---|---|
| [ED Dynamic Campaign summary (Simulation Daily)](https://simulationdaily.com/news/dcs-world-dynamic-campaign-progress/), [DCS 2026 roadmap newsletter](https://www.digitalcombatsimulator.com/en/news/newsletters/dec8c7ef1bfdac7e7de267e337f264e4/) | The official direction: strategic AI + ATO, production → depots as visible vehicles, aggregation, ground phases, morale. Source of the trailer screenshots |
| [Falcon BMS campaign supply discussion](https://forum.falcon-bms.com/post/7802) | Classic logistics campaign; supply attrition, priorities, and how low supply stalls a campaign |
| [DCT – Dynamic Campaign Tools](https://github.com/jtoppins/dct) (LGPL-3.0, Lua) | Persistent DCS campaign framework: theater/regions, asset manager, AI + player missions, IADS, persistence |
| [Pretense](https://github.com/Dzsek/pretense) | Readable source of the engine Retribution bundles compiled; persistence and supply-point mechanics |
| [Foothold (DCS files)](https://www.digitalcombatsimulator.com/en/files/3319499) | In the folder; runtime patterns |
| [Crossfire](https://www.digitalcombatsimulator.com/en/files/3347986) | Persistent campaign with full DCS-warehouse logistics |
| [FDMM](https://github.com/dogjutsu/FDMM_DCS) (MIT, abandoned) | Design goals close to this project: convoys from map edges gate planes, ammo and fuel |
| [DCC – Digital Crew Chief](https://github.com/kilcekru/dcc) (MIT) | External dynamic campaign; structures feed nearby depots |
| [Vector Strike](https://www.vectorstrike.org/) | 24/7 PvP persistent campaign with a live front line |

**Retribution**

| Resource | Why |
|---|---|
| [dcs-retribution on GitHub](https://github.com/dcs-retribution/dcs-retribution) | Source, issues, releases; pin `dev` @ `49e8067` |
| [dcs-retribution pydcs fork](https://github.com/dcs-retribution/pydcs) | Writing the server `.miz` (the commit pinned in `requirements.txt`) |
| `docs/` in the source (Sphinx: layouts, weather, fuel measurement, `dev/design/turnless.md`) | Layout format for SAM/ground groups; turnless design |
| [Liberation wiki: Custom Campaigns](https://github.com/dcs-liberation/dcs_liberation/wiki/Custom-Campaigns), [Custom Factions](https://github.com/dcs-liberation/dcs_liberation/wiki/Custom-Factions) | Campaign template markers and faction file format (Retribution inherits both from Liberation) |
| [Retribution forum thread](https://forum.dcs.world/topic/368593-dcs-retribution-dynamic-campaign-generator) | Developer and community discussion |

**DCS scripting API**

| Resource | Why |
|---|---|
| [hoggit: Simulator Scripting Engine](https://wiki.hoggitworld.com/view/Simulator_Scripting_Engine_Documentation) | Full raw API index (singletons, classes, events) |
| [hoggit: markupToAll](https://wiki.hoggitworld.com/view/DCS_func_markupToAll), [lineToAll](https://wiki.hoggitworld.com/view/DCS_func_lineToAll), [arrowToAll](https://wiki.hoggitworld.com/view/DCS_func_arrowToAll) | Drawing (section 9) |
| [hoggit: findPathOnRoads](https://wiki.hoggitworld.com/view/DCS_func_findPathOnRoads), [getClosestPointOnRoads](https://wiki.hoggitworld.com/view/DCS_func_getClosestPointOnRoads) | Routing (`'rails'`) |
| [hoggit: DCS server gameGUI](https://wiki.hoggitworld.com/view/DCS_server_gameGUI), [Scripting Engine Changelog](https://wiki.hoggitworld.com/view/Scripting_Engine_Changelog) | Server hooks (`rc_hooks`, slot blocking); when API functions were added |
| [Airbase owner control functions (forum)](https://forum.dcs.world/topic/332632-airbase-owner-control-functions-newly-released-with-28843489) | `autoCapture`, `setCoalition`, `getCoalition` |
| [Warehouse control functions (forum)](https://forum.dcs.world/topic/332300-warehouse-control-functions/page/3), [TypeScript typings of the warehouse API](https://unpkg.com/@flying-dice/tslua-dcs-mission-types@0.32.23/dist/Warehouse.d.ts) | Warehouse API reference |
| [Dynamic spawn guide](https://forum.dcs.world/topic/352814-dynamic-spawn-guide), [zero-count template bug](https://forum.dcs.world/topic/391378-dynamic-template-bug-when-aircraft-count-equals-zero/), [0-then-increase bug](https://forum.dcs.world/topic/356557-dynamic-client-spawn-templates-not-working-if-initial-value-is-set-to-0-and-later-increased) | Dynamic slots and warehouse counts |
| [F10 performance with many shapes](https://forum.dcs.world/topic/323718-f10-map-severe-perf-regr-when-lots-of-shapes-drawn) | Mark budget |
| [Lua 5.1 reference manual](https://www.lua.org/manual/5.1/) | The language DCS embeds |

**MOOSE**

| Resource | Why |
|---|---|
| [MOOSE documentation](https://flightcontrol-master.github.io/MOOSE_DOCS/) ([Wrapper.Storage](https://flightcontrol-master.github.io/MOOSE_DOCS/Documentation/Wrapper.Storage.html)) | Class docs (the owner's `Moose_.lua` has no comments) |
| [MOOSE source](https://github.com/FlightControl-Master/MOOSE) | Commented source matching the build |
| [MOOSE demo missions](https://github.com/FlightControl-Master/MOOSE_Demos), [MOOSE guides](https://github.com/FlightControl-Master/MOOSE_GUIDES) | Working OPS examples (AIRWING, AUFTRAG, OPSZONE, STORAGE) |

**Persistence examples**

| Resource | Why |
|---|---|
| [SWS – Simple Warehouse Saving](https://github.com/thebgpikester/SWS) | Warehouse persistence |
| [SPGG – Simple Persistent Ground Groups](https://forum.dcs.world/topic/307157-spgg-simple-persistent-ground-groups-script) | Ground-group persistence |

**Front-line geometry**

| Resource | Why |
|---|---|
| ["Where are the Frontlines?" (arXiv 2507.19193)](https://arxiv.org/html/2507.19193v1) | Front lines as level sets of a smooth field from unit positions (centre at 0, team lines at ±0.75) |
| [Influence maps](https://turtle-finch-r9my.squarespace.com/influence-maps) | Territory/frontier background for game AI |
| [Marching squares (Wikipedia)](https://en.wikipedia.org/wiki/Marching_squares), [Chaikin's algorithm](https://www.cs.unc.edu/%7Edm/UNC/COMP258/LECTURES/Chaikins-Algorithm.pdf), [Ramer–Douglas–Peucker](https://en.wikipedia.org/wiki/Ramer%E2%80%93Douglas%E2%80%93Peucker_algorithm) | The three algorithms of section 9 |

Licences: DCT, Retribution and SWS are LGPL/GPL family; FDMM and DCC are MIT; Foothold, Pretense and Crossfire: ask the authors before copying code. Ideas are fine.
