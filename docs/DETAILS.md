# RetroCampaign in detail

The short version is the [README](../README.md).

Converts a [DCS Retribution](https://github.com/dcs-retribution/dcs-retribution) campaign into one self-running DCS mission: both sides plan and fly their own air war, fight along a front line, supply and capture bases, and the state is saved so the campaign continues after every restart.

- Spec: [plan.md](../plan.md)
- Test guide for this build: [docs/GUIDE-0.4-pre.md](GUIDE-0.4-pre.md)
- History of every version: [docs/CHANGELOG.md](CHANGELOG.md)
- Source study and API mappings: [docs/retribution-notes.md](retribution-notes.md), [docs/mapping-tables.md](mapping-tables.md), [docs/optimization.md](optimization.md)

## Quick start

**Using a release (Windows, Python 3.11 64-bit with the `py` launcher):**

1. Download `RetroCampaign-Converter-<version>.zip` from the Releases page and unzip it.
2. Run `setup.bat` once (and again after an update). It creates `.venv` and installs `requirements.txt` from PyPI.
3. Double-click `Converter App.bat` (a page in your browser: pick a campaign, Preview its map, Convert), or `convert.bat` for the menu in a console window. The mission is written to `out\<campaign>\RetroCampaign_<campaign>.miz`. Then see [Run it](#run-it).

`README.txt` in the zip is the user guide. What changed in each version is in [docs/CHANGELOG.md](CHANGELOG.md).

**From this repository:** the converter also needs a DCS Retribution checkout in `dcs-retribution-dev\` (not in git; its own LGPL-3.0 licence) and a `.venv` with Retribution's requirements and its pinned pydcs. `.venv\Scripts\python.exe tools\update_retribution.py` downloads both at the commits this version needs (pinned in `converter\__init__.py`; needs git) and keeps the campaigns and factions you added; `--check` only says what is behind. Release zips are built from a working checkout with `release\make_release.py` (or `release\Make Release.bat`). It bundles Retribution's game code, pydcs, `setup.bat` and `convert.bat` (templates in `release\templates\`). See [A folder for other people](#a-folder-for-other-people) and [Develop](#develop).

## Status: 0.4 pre-release 1 (2026-11-24)

| Part | State |
|---|---|
| Converter, static world, drawings | Runs in DCS |
| Persistence, 6-hour reset | Runs in DCS. The reset saves and loads the mission again (seen 2026-11-24); in single player the reloaded mission waits at its briefing until someone presses Fly |
| Economy, procurement (continuous since 0.4 pre 3; turns before) | Turns ran in DCS; the continuous clock not yet |
| Air war (commander, MOOSE airwings, MANTIS) | Runs in DCS. Planner never compared with Retribution's own |
| Air-defence repair and "scoot" | Runs in DCS. Re-siting has not been seen there |
| Carrier legs, culling | Run in DCS (the older fixed legs). Since 2026-11-28 a recovery racetrack with deep-water checks, the LHA placed near the front and moved by map mark, cargo ships on shipping lanes: stubbed tests only. Escorts following and the effect on frame rate are not verified |
| Front focus (thin even fronts away from players, fuller fronts where they fight, flanking, joined fronts) | New after 0.5.1. Stubbed tests only, not run in DCS |
| Ground war, convoys, capture, logistics | Runs in DCS (Dust To Dust, 2026-11-23/24): fronts move, a base was captured with its buildings and FOB pads handed over, convoys resume after a restart. The siege rule and the new-front placement after a capture are stubbed tests only so far |
| Fronts for campaigns without routes, FOB pads, CAP limits, air defence command network | New in 0.3. Stubbed tests only |
| Commander rules (personalities, main effort, counter-attack, defensive plan, air posture, stance holds, per-front phases) | New in 0.3 pre 2. Stubbed tests only, not run in DCS |
| CTLD, helicopters, transports | Start in DCS without errors; not seen in use. After 0.4.0-pre1: crates build in load zones, groups near own FOBs saved (stubbed tests only) |
| Player stats (kills banked on landing, top 5, campaign and all-time) | New in 0.3 pre 2. Stubbed tests only, not run in DCS |
| Tanker/AEW&C radios and Support list, map-mark commands, tankers moved by map mark | New in 0.3 pre 2. Stubbed tests only, not run in DCS |
| Support by map mark at any time (after Foothold's buy menu): F10 tankers and JTACs at the mark, cruise missile strike, smoke / flares / illumination, "you are near the tanker"; one Support menu with a status page by base | New in 0.3 pre 2. Stubbed tests only, not run in DCS |
| Long-range missile sites (one salvo per side every 45 min), vehicle airlift on long drives, merged FOB pads with hot starts, flight log (why a flight ends or turns back) | New in 0.4 pre 1. Missile launches, merged pads (2-helicopter flights) and the flight log seen in DCS; vehicle airlift and hot pad starts not yet |
| Doctrine-driven AI: ground-controlled intercepts with the radar picture, vectors, hand-off and maneuvers (after the owner's Breakwater A2A); operations per main effort with learning, strike gate, feints and reassessment (after Foothold's director); doctrine DCS options; stuck vehicles re-sent | New in 0.4 pre 3. Stubbed tests only, not run in DCS |
| CSAR (MOOSE CSAR, after Foothold 6.5.6): downed pilots rescued by helicopter, paid by the pilot's USAF training cost to the rescuer's stats, the side's budget and the squadron; captured or timed-out pilots cost it; red AI rescue helicopters for red's pilots; F10 map markers on each side's own downed pilots (as Foothold's); saved over the restart | New 2026-11-29. Stubbed tests only, not run in DCS; needs a reconversion (pilot templates) |
| Players in the campaign (squadron accounting, slots) | Not built, by owner decision for now |

The stubbed tests run on `black_sea`, `golan_heights_lite` and `syria_north` (in `out\`); `out\mozdok_to_maykop` is kept as converted.

## Convert a campaign

### The converter app

`Converter App.bat` (or `.venv\Scripts\python.exe -m converter.app`) starts a small web server on this computer only (127.0.0.1, port 8770 or the next free one) and opens its page in your browser. Keep its console window open while you use it.

- **Convert from:** a campaign (searchable list, with its theater), a `.retribution` save (from `retmissionsave\` or `Saved Games\DCS\Retribution\Saves`, or any path), or a mission converted earlier (its map only).
- **Options:** factions (empty keeps the campaign's own, shown greyed), weather, splash damage, the SDB mod; under Advanced the doctrines, seed, start date, budgets, stocks, Advanced IADS (ticked by default; unticked turns it off even where the campaign asks for it) and every other switch below.
- **Preview** shows the [map preview](#map-preview) without writing a mission. **Convert** writes the mission and its map, and copies the mission to `Saved Games\DCS\Missions\RetroCampaign` when that box is ticked. The app picks a seed for each campaign and passes it to both, so Convert gives the campaign you previewed (change it under Advanced for another).
- The run's log streams in the Log tab; when it ends the map opens, with Open folder and Copy to Saved Games.

Every run is `python -m converter ...` in a child process (the Log tab's first line shows it), so the app and `convert.bat` do the same thing. The page takes changes only from itself and serves nothing outside `out\`.

### convert.bat

Double-click `convert.bat` and pick the campaign from the menu (type a word to filter the list). A campaign `.yaml`, its `.miz` or a `.retribution` save can also be dropped on it.

Start from the campaign (the `.yaml` with its template `.miz`), not from a `.retribution` save, unless you need something only Retribution's new-game wizard can set. A save is a pickle tied to the Retribution version that wrote it, and the repairs for campaigns without a front line or FOB pads are only made when the game is generated here.

By hand, from this folder:

```
.venv\Scripts\python.exe -m converter --campaign black_sea
.venv\Scripts\python.exe -m converter --campaign black_sea --blue "USA 2005" --red "Russia 2010" --install
.venv\Scripts\python.exe -m converter --save retmissionsave\testsave.retribution
```

`--campaign` takes a name from `dcs-retribution-dev\resources\campaigns` or a path to a campaign yaml. Other switches: `--out`, `--install`, `--seed`, `--start-date`, `--blue-budget`, `--red-budget`, `--inverted`, `--advanced-iads` / `--no-advanced-iads` (default: the campaign yaml's; the app ticks it), `--no-carrier`, `--no-lha`, `--no-blue-navy`, `--no-red-navy`, `--no-links`, `--no-merge-fronts` (fronts under 30 km apart become one otherwise), `--no-fob-pads`, `--mod`, `--json`, `--no-miz`, `--weather` (`campaign`, the default, or a 414th preset: `Default`, `Night`, `NightRain`, `LightRain`, `RainWind`, `FogTurb`, `Dusk`, `Dust`, `HighWind`; `convert.bat` asks), `--briefing-image`, `--sdb` (the Modern F-15E SDB mod's enable object; `convert.bat` asks), `--splash standard|ground` (Splash Damage 3.4.7, MIT, unchanged; `ground` adds shells from artillery and tanks; `convert.bat` asks), `--munitions limited`, `--aircraft limited` (airfield aircraft are unlimited by default, so players can spawn any installed aircraft, mods included; squadron counts are kept by the script either way), `--style campaign|normal|ace_combat` (default `campaign`: a campaign yaml with `retrocampaign_style: ace_combat` gets DCS's Unlimited weapons for every player slot, dynamic slots included, an Ace Combat MSL / SP / RKT counter every 5 minutes when it changed, loadout presets and AMMO LOW reminders every 5 minutes (no hit calls, the gun is not counted; the counter and resupply messages switch off in F10 > Ace Combat, AMMO LOW does not) (`runtime/acecombat/rc_acecombat.lua`, options in `retrocampaign_ace_combat`; the DCS option is for player aircraft, AI keeps normal loadouts; nothing is removed from a jet) and its `retrocampaign_story` as a briefing per side; Retribution ignores these keys; `normal` turns it off, `ace_combat` forces it on any campaign; `converter/acecombat.py`), `--blue-personality` / `--red-personality` (`auto`, `airland`, `deep_battle`, `preemptive`, `umbrella`, `fires`, `air_offensive`, `retribution`; the converter prints which one `auto` will pick; a campaign yaml may set its own with `retrocampaign_personality: {blue: ..., red: ...}`, which the switches override).

**Faction keys** (`converter/faction_keys.py`): a faction file may carry a `retrocampaign_faction_key` block that the converter applies to whichever side flies that faction, and Retribution ignores: `extra_squadrons` (added to the campaign's own, at the airfields that already fly the type and have parking for them, or at named `bases`) and `skill` (DCS AI skill per aircraft, `Average` to `Excellent`; MOOSE's own default for every squadron is `Good`). Pick the faction with the key (`--red`, the app's faction box) to get the extras, the plain one to leave them out. Example: `campaigns/mole_cricket_1982/factions/syria_bekaa_1982_rookie_mig21.json` (two extra MiG-21 squadrons, every MiG-21 at Average).

A campaign yaml's `retrocampaign_fixed_sites` (the campaign maker writes it for spec objectives with `fixed: true`) lists air-defence sites the SAM-template move leaves where the campaign put them.

Result, in `out\<campaign>`:

- `RetroCampaign_<campaign>.miz`: the server mission. It contains `Moose_.lua`, the data file and `RetroCampaign.lua`, and loads them at mission start.
- `RetroCampaign_Data.lua`: the campaign as one Lua table (already inside the `.miz`).

Every conversion is a new world: bases and squadrons are the same, SAM layouts and ids differ, and a save from an earlier conversion is refused.

### Map preview

`convert.bat` asks for a map preview at the end of its questions (mission and preview, preview only, or mission only). The preview is `out\<campaign>\preview.html`, one page that opens in your browser (it needs internet for Leaflet and the map tiles). Two views on one map:

- **Campaign:** what Retribution set up: airfields, FOBs and FARPs, carriers and LHAs, SAM sites (long, medium, short range) with threat rings, EWRs, strike targets, supply roads and Retribution's front line position. Click anything for its details (squadrons, SAM type, ranges).
- **Server at start:** what the converted mission shows ten minutes in. The converter runs the built `RetroCampaign.lua` outside DCS against the test stub (`runtime/preview/preview_run.lua` with `runtime/tests/dcs_stub.lua`), so the front line, the ground groups holding it and every F10 drawing come from the mission's own code. The F10 drawings can be shown as blue or red sees them. The stub does not fight: this is the start-up picture, not a forecast.

By hand: `--preview` (with `--no-miz` for a preview without writing the mission, `--no-browser` to not open it), or for a data file already converted:

```
.venv\Scripts\python.exe -m converter.preview out\black_sea\RetroCampaign_Data.lua
```

## A folder for other people

`release\Make Release.bat` builds `release\RetroCampaign-Converter\` and a zip of it, ready to hand out: unzip, run `setup.bat` once (Python 3.11 needed), then `convert.bat`. Its `README.txt` is the user guide.

## Run it

1. `DCS World\Scripts\MissionScripting.lua` must leave `io`, `lfs` and `os` available, or nothing is saved (the log then says `running WITHOUT saving`). This lets any mission script on that machine read and write files, so run only missions you trust.
2. Open the `.miz` once in the mission editor and save it. If the mission holds mod objects (`--sdb`), the editor lists the mod as required again: drop the `.miz` on `Clear Required Modules.bat` afterwards.
3. After 6 hours the mission saves and loads itself again (`restart.reload`), and the campaign continues from the save. On a dedicated server, put only this mission in the list with list looping on, as a fallback: if the reload fails, the mission ends and the server loads it again. In single player the reloaded mission waits at its briefing until someone presses Fly.

The save is `Saved Games\DCS\Missions\Saves\<campaign>_state.lua`, written every 5 minutes when something changed, at once after a capture, soon after a capture or purchase, and at mission end, with ten backups. To start a campaign again from turn zero, delete that file.

Player stats of all time are in `RetroCampaign_players.lua` in the same folder (one file for the whole server, one backup `.1` per start); delete it to reset everyone. Stats of the running campaign are inside the campaign save and go with it.

Look for `[RC]` lines in `dcs.log`. A healthy start ends with a `[RC] stats:` line with `spawnFailed=0 errors=0`.

## What the mission does

- **World.** Every objective of the campaign (SAM sites, radars, armour, ships, buildings) is spawned by script. Bases, infrastructure, supply routes and the front line are drawn on the F10 map. Objectives beyond 120 NM of a front are culled; only players wake them.
- **No turns (0.4 pre 3).** The campaign runs on a clock: income and production every 5 minutes, purchases every 10, battle results every 30; bought aircraft arrive after 90 minutes, vehicles after 60, runway repairs take 4 hours. Retribution's per-turn numbers are rates per 6 hours. The 6 hours are only the mission restart. Difficulty (easy / medium / hard) and the number of players set how hard the AI presses: `balance` in the config, [the balance review](research/balance_review.md).
- **Air defences.** One MANTIS per side. Where the campaign has Retribution's advanced IADS, comms, power stations and command centres matter: a site without power goes dark, one without comms (or whose side has lost its command centres) leaves the network and fights on its own.
- **Ships.** Carriers and LHAs steam a racetrack around their station: 30 minutes into the wind at the speed that gives about 27 kn over the deck, then back downwind. Every leg is checked for deep water (not shallows) every 500 m, 2 km either side and around its ends, so a ship never steers for the coast; with no clear track it holds. The converter moves each LHA to open sea near its side's front, clear of enemy air defences (`--no-lha-forward` leaves it); `lha` (or `tarawa`) in a coalition F10 map mark sends it somewhere else, and that station is saved. On a campaign with Retribution shipping lanes, cargo ships carry fuel and ammunition between two bases of one side (two ships, 250 t each, about once an hour per lane); a sunk ship loses its share. F10 Campaign > Ships shows the fleet and the convoys at sea.
- **Air war.** Each side's commander (a port of Retribution's planner) plans packages; MOOSE airwings fly them. Over each front it first attacks the SAM sites that cover it, then supports the ground war there.
- **Commanders.** Each side has a doctrine picked from its faction (AirLand Battle, Deep Battle, Pre-emption, Air Defence Umbrella, Reconnaissance-Fire, or Retribution's neutral one): it decides which planned packages fly first, how readily the side attacks, how long it shapes, how hard it counter-attacks. Each side also keeps a scored main effort, a defensive priority that gets CAP, SAMs, convoys and reinforcements first, and an air posture that conserves aircraft after heavy losses. The F10 status shows all four. Fighters fight by doctrine too: a ground-controlled side (Deep Battle) commits only on what its radars and AEW&C see and vectors its fighters in, an autonomous one (AirLand) commits on its own radar, an umbrella side stays under its SAMs, and some intercepts open with a drag, beam, dive or pincer. Each main effort is fought as a series of operations (suppression, isolation, air assault, ground push, counter-attack, probe) drawn by doctrine and by what worked before; strikers may wait for their SEAD and CAP, a feint may come first, and bad losses can redirect the effort.
- **Ground war.** Combined-arms lines on every front, artillery, reinforcements, convoys, momentum, forward motorpools. Infantry comes as mechanised squads in the IFV/APC groups: it gets out near the line, advances on foot with every push, and is picked up again when its side retreats, its line falls back or its base is lost. A squad whose carrier dies walks, and is lost if cut off. Each base's soldiers are a saved pool. A base falls when no defender is left inside it and an attacker is.
- **Front focus.** Every front stays a live DCS front. A front with no player within 40 NM is quiet: 2 line groups of 4 a side plus a battery, never empty, the same on both sides at the start. A player within 40 NM heats it, and both sides grow through reinforcements driving up from the rear, sharing a budget of live ground units (900 to start, adapting to the server's frame rate), and no side gets more than 2 groups ahead of the other, so a front can still be pushed through. Nothing spawns or despawns within 6 NM of a player. Five minutes after nobody is within 55 NM, the extra groups drive home and despawn at their base. Line groups spread across the front's width; two fronts within 15 NM side by side join into one wide front. A side on the attack with 6 or more groups sends a group round each enemy wing, stopping short of the enemy line. The air defence sites around a quiet front keep their fighting groups but not their trucks, dressing and guards. `frontfocus` in the config; `frontfocus:` lines in the log.
- **Capture.** The base changes hands with its warehouse, waits for a supply delivery, then opens and players can spawn any aircraft there. Up to two squadrons move up to it if it is off the front; otherwise squadron basing (below) moves them in later.
- **Squadron basing.** Every 30 minutes each side may move one idle squadron to an own base at least 40 km closer to the enemy that its aircraft can use. Planes never move to a base on an active front; attack helicopters may. Tankers, AEW&C and transports stay at the rear. The aircraft appear at the new base instead of flying there.
- **Logistics.** Fuel and ammunition per base, produced at depots and moved by convoy, helicopter and transport plane. Most convoys load at the sending base's depots, factories and warehouses (never one within 3 NM of the destination). A haul that would take more than an hour by road is flown instead when an aircraft is free. Roads can be cut.
- **Realistic sites.** Strike targets get the scenery a real site has:
  - **Depots and factories:** gates, guard posts, revetments around ammunition stacks, berms around fuel tanks, parked trucks, pallets and generators, and command posts beside command centres.
  - **Motor pools and FOBs:** laid out as a vehicle park or a fuel-and-ammunition point beside the road. A FOB also gets a command post.
  - **Roadblocks:** checkpoints on the road, with the barriers clear of the carriageway.
  - **How it is placed and scored:** each site turns to face its road, keeps off water, steep ground and map buildings, and is saved, so a restart looks the same and wrecks stay wrecks. All of it is neutral and unscored: kills, income and AI aim points are as before. Parked vehicles are statics with no AI.
  - **Switches:** `dress` in `rc_config.lua`; layouts in `converter/layouts.py`, based on [docs/research/strike_target_layouts.md](research/strike_target_layouts.md).
- **Player-count scaling.** The AI air war stays at its normal size until 4 or more people are on the server. From then on, each side's attack packages, CAP, AI aircraft and helicopter flights grow by 10 % per enemy player online, up to ×1.5. With nobody on, both sides slow to ×0.5. AEW&C, tankers, supply flights and the ground war are not scaled. A rise counts after 2 minutes, a drop after 10, and nothing is despawned when a cap falls. The F10 status shows the current level.
- **Players.** Dynamic slots at every held airfield with every installed aircraft type (mods included), an F10 Campaign menu (status, mission board, supply), MOOSE CTLD with Foothold's cargo list, and a test menu to force a capture. Players are not yet charged to squadrons.
- **Tankers and AEW&C players can find and move.** Every tanker squadron has its own A/A TACAN and UHF frequency (blue from 51Y / 251.000 AM, red from 61Y / 261.000), every AEW&C squadron a frequency (255.000 / 265.000); F10 Campaign > Support lists callsign, type, boom or probe, TACAN, frequency, station and time left. A pilot moves a tanker with an F10 map mark set to their coalition: `tanker` or `tanker 090 30 FL220` (also `boom`, `probe`, `#2`, a callsign; `tanker reset`). It flies there at once, anywhere (owner decision), and the station is pinned for that base for 6 hours, saved, and drawn for the own side only. Cooldowns: 10 min per station, 5 min per player. `help` in a map mark lists the commands.
- **Player direction** (not run in DCS yet): a player entering an aircraft is told the side's main effort and three top targets, the side is told when the main effort moves, and the targets are numbered on that side's F10 map (`direction` in the config).
- **Support by map mark, at any time** (after Foothold's buy menu). Free (no budget, no credits), no menu step: put the text in an F10 map mark set to your coalition. `help` in a mark lists every command with an example. F10 Campaign > Support is the one support menu: Status (grouped by base), Map mark commands and the F10 tanker controls. Each JTAC's own menu ("JTAC 1: <place>") is right on the F10 menu.
  - **Tanker:** `tanker boom 090 30 FL200`, `tanker drogue ...` or `tanker il78 ...` (the IL-78M, for every faction). It starts in the air there, independent of the commander's tankers, one of each per side; the same mark again moves it.
    - Radios: its own TACAN and frequency (blue 41Y / 42Y / 43Y on 241 / 242 / 243 MHz; red 71Y / 72Y / 73Y on 271 / 272 / 273).
    - Control: F10 Campaign > Support > its controls (racetrack, altitude, speed, send home).
    - It can be shot down (another one 15 min later), and it does not come back after a restart.
  - **JTAC:** `jtac here`, and the drone orbits over the mark. It has Foothold's functions:
    - target report (DDM, DMS, MGRS, altitude) and 9-line;
    - next target and a list to select from;
    - smoke on target (off the target, colour of choice), flare, illumination;
    - priority, laser code dial, send home.
    - Behaviour: "kill confirmed", then the next target. Up to 2 per side; a third replaces the oldest.
    - It orbits at 21000 ft and 100 kn indicated. Its own menu is right on the F10 menu. It puts no marks on the map (the fog of war shows what it sees; `jtac.marks = true` adds coalition-only marks). It can be shot down and comes back free after 15 minutes; it does not come back after a restart.
    - Map marks: `jtac 1511` / `jtac-code:1511`, `jtac smoke`, `jtac flare`, `jtac next`, `jtac report`.
  - **Cruise missile strike:** `strike` on the target. A hidden ship on the nearest open sea fires one cruise missile at every enemy unit and building within 5 km of the mark (air defence first, at most 30); once per 30 min per side.
  - **Markers:** `smoke blue` (smoke at the mark); Foothold's `-smoke` / `-smoke blue` works too (red when no colour is given, as in Foothold); `smoke enemy`, `flare`, `illum` (on enemy positions within 5 km). Every command also takes Foothold's leading dash (`-help`, `-strike`).
  - **Near a tanker:** a pilot within 5 NM of a tanker of his side is told its TACAN, frequency and altitude.
- **Player stats.** Each player (by UCID) earns the real-world cost, in 2024 US dollars, of the enemy campaign assets they destroy (prices and sources: [docs/REAL_WORLD_COSTS.md](REAL_WORLD_COSTS.md); stats only, budgets stay on Retribution's prices), but only once they land at a base their side holds and are still alive and on the ground 10 s later; death, ejection, leaving the aircraft in the air or landing at an enemy base loses the pending list. Score only: it never reaches the coalition budget. F10 Stats (in each player's own group): my stats, pending kills, and the top 5 for value banked, air, ground and ship kills, structures and best sortie, for this campaign and for all time. This campaign's stats are in the campaign save; all-time stats are in `Saved Games\DCS\Missions\Saves\RetroCampaign_players.lua` and survive a new conversion.

Settings are in `runtime\src\rc_config.lua`. To override one without rebuilding, define `RetroCampaignConfig = { ... }` in a DO SCRIPT trigger placed before the script files load; the guide lists the most used.

## Open against the plan

Most important first.

1. **Players are only partly part of the campaign (Phase 7).** They spawn from the dynamic slots, their kills count for the campaign, and they now have personal stats (value banked on a safe landing, top 5; not run in DCS yet). A lost player aircraft is still not a squadron loss, banked value is score only (owner decision), and there is no slot control, no server hook, and nobody can take a mission from the board. The F10 helpers (Support list, tanker map marks, Request support, F10 tankers, JTAC) have only run against the stubs.
2. **No long run in DCS on one build (Phase 6).** The longest was about four hours, on a campaign without a front. The 24-hour checks have only run against the stubs. Virtual convoys and front groups are not built.
3. **A captured base**: aircraft are not ferried, a re-sited air defence site keeps its old base on paper, and runway damage is not part of the hand-over.
4. **Escorts are not escorts.** An ESCORT flight is a CAP over the target area. INTERCEPTION (alert fighters) is not flown.
5. **The planner has never been compared with Retribution's own** (plan rule 9).
6. **Commander extensions (plan section 11)** exist as rules outside the planner, not as HTN tasks. The commander knows where every enemy unit is (no fog of war for the AI).
7. **Logistics**: no weapon-by-weapon stocks, no rail or sea transport, and bridges and depots are not commander targets.
8. **Links added by the converter** are straight lines judged with Retribution's landmap, not with terrain heights.
9. **Debug output** is not stripped, and there is no install guide for a dedicated server (Phase 8).

## Develop

```
.venv\Scripts\python.exe tools\build_runtime.py            builds runtime\build\RetroCampaign.lua (Lua 5.1 syntax check)
.venv\Scripts\python.exe runtime\tests\run_tests.py [data files]   runs the runtime against a stubbed DCS API in Lua 5.1
    -k air,capture   only these scenarios (--list names them)
    -j 3             3 parallel processes: about 3x faster, but uses 3 cores (default 1, the lightest)
    --fast           LuaJIT instead of Lua 5.1, about 1.6x faster: a first pass only, check again without it
.venv\Scripts\python.exe -m unittest discover converter\tests
.venv\Scripts\python.exe tools\convert_all.py --miz        converts every campaign (coverage test, .cache\convert_all)
.venv\Scripts\python.exe tools\link_report.py <campaign>   why two bases were or were not linked
.venv\Scripts\python.exe tools\refresh_runtime.py out\<campaign>\*.miz   current runtime into a converted mission, same world (its save still loads)
```

`RC_ONLY=air,ground` limits the test run to those scenarios. The stubbed tests prove the Lua is valid 5.1 and the bookkeeping is right; they do not prove DCS behaviour.

Layout: `converter\` (Python: Retribution game → data file and `.miz`), `runtime\src\` (Lua 5.1 modules, concatenated into one script), `runtime\tests\`, `tools\`, `docs\`.

## Licence

The campaign logic is ported from DCS Retribution (LGPL-3.0); this project is LGPL-3.0. MOOSE is loaded unmodified.

This project is licensed under the GNU Lesser General Public License v3.0: [COPYING.LESSER](../COPYING.LESSER), which supplements the GNU General Public License v3.0 in [COPYING](../COPYING).

### Third-party software

| Component | Where | Licence |
|---|---|---|
| [DCS Retribution](https://github.com/dcs-retribution/dcs-retribution) | Logic ported into `runtime\` and `converter\`. Its code is not in this repository; release zips bundle its game code and resources | LGPL-3.0 |
| [pydcs](https://github.com/dcs-retribution/pydcs) (Retribution's fork) | Bundled in release zips only (`lib\`) | LGPL-3.0 |
| [MOOSE](https://github.com/FlightControl-Master/MOOSE) | `Moose_.lua`, unmodified | GPL-3.0 |
| [Splash Damage 3.4.7](https://github.com/stephenpostlethwaite/DCSSplashDamageScript), by Stevey666 | `converter\data\splash\`, unmodified | MIT ([licence](../converter/data/splash/LICENSE_SplashDamage.txt)) |
| Weather presets | `converter\data\weather\`, from the 414th Training Redux mission | Their authors' |

The full notice shipped with releases is [release/templates/THIRD_PARTY.txt](../release/templates/THIRD_PARTY.txt).
