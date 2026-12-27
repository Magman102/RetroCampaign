# RetroCampaign 0.4 pre-release: test guide

This build passes its own stubbed tests. In DCS the air war, air defences, saving and the reset have run for many hours; the ground war on a real front, captures, the siege rule, merged FOB pads and the 6-hour reload have run on Persian Gulf "Scenic Route 2 - Dust To Dust" (2026-11-23/24). Vehicle airlift and hot starts on FOB pads have not been seen in DCS yet. Treat every campaign you convert as a test.

## 1. Convert a campaign

Double-click `convert.bat` in the project folder.

1. Type a word to filter the list (`syria`, `golan`), then the number of the campaign.
2. Factions: each side gets a numbered list of every faction (country, and any mods it needs). Type a number to pick, a word to filter (`russia`, `2010`), `*` for the full list again; Enter keeps the campaign's own (named in the prompt). `convert.bat --factions` (or `--factions russia`) only prints the list.
3. Answer `y` to have the mission copied to `Saved Games\DCS\Missions\RetroCampaign`.

Every conversion takes its mission options (the Mission Editor's Mission Options tab), Combined Arms seats and player options from `syria.miz` in the project folder; re-save that mission in the editor to change them. `--settings-miz other.miz` uses another, `--settings-miz none` Retribution's. The date stays the campaign's. Each LHA is moved to open sea near its side's front (`--no-lha-forward` leaves it); `--sdb` places the Modern F-15E SDB mod's enable object. The weather is the campaign's (every wind layer halved, no ground turbulence) unless one of the 414th presets is picked (`convert.bat` asks; `--weather Night` and so on), which also sets the time of day.

A campaign `.yaml`, its template `.miz` or a `.retribution` save can also be dropped on `convert.bat`. Prefer the campaign: a save is tied to the Retribution version that wrote it, and campaigns without a front line or FOB pads are only repaired when the game is generated here.

The same from PowerShell:

```powershell
.venv\Scripts\python -m converter --campaign golan_heights_lite --install
```

- `--campaign` is the file name of a campaign in `dcs-retribution-dev\resources\campaigns`, without `.yaml` (68 are there).
- The result is in `out\<campaign>`: `RetroCampaign_<name>.miz` and `RetroCampaign_Data.lua` (already inside the `.miz`).
- Every conversion is a **new world**. A save from an earlier conversion of the same campaign is refused and kept as `<name>_state.lua.1`.
- The last lines say how many fronts the campaign has and whether links between bases or helipads were added.

Useful options:

| Option | Effect |
|---|---|
| `--blue "USA 2005" --red "Russia 2010"` | other factions than the campaign's own |
| `--seed 1` | the same world again (same seed, same campaign, same factions) |
| `--inverted` | swap the starting sides |
| `--no-carrier`, `--no-lha`, `--no-blue-navy`, `--no-red-navy` | leave ships out |
| `--json` | also write the data as JSON, to look at |
| `--no-links`, `--no-fob-pads` | leave a campaign without a front line, or a FOB without pads, as it is |
| `--out <folder>`, `--install [folder]` | where the result goes, and where a copy of the mission goes |

The stubbed tests run on `black_sea`, `golan_heights_lite` and `syria_north` (in `out\`).

## 2. Before the first run

1. `Saved Games\DCS\Missions\Saves` must exist or be creatable: the campaign state goes there.
2. `DCS World\Scripts\MissionScripting.lua` must leave `io`, `lfs` and `os` available (the lines that sanitize them commented out). Without that the campaign runs but nothing is saved. This lowers DCS's script sandbox for every mission you load; put it back when you are done testing.
3. Open the `.miz` once in the mission editor and save it. That stopped the crash on exit in earlier tests.

## 3. What to expect in the first ten minutes

- About 20 to 40 seconds of unit spawning.
- F10 map: bases and buildings with icons, the front line drawn where the line units stand, supply routes.
- One package per side takes off every 7 minutes for the first 40 minutes; helicopters and transports from about minute 2.
- Carriers start steaming into the wind.
- F10 > Other: **Campaign** (status, mission board, supply, **Support**), **Campaign test** (force a capture), and MOOSE's **CTLD** menu when you sit in a helicopter or transport.
- No JTAC and no F10 tanker until a player puts its map mark down (e.g. `tanker boom 090 30`, `jtac here`); `help` in a map mark, or Campaign > Support > Map mark commands, lists them all.

## 4. Things to try

| Test | How | Good result |
|---|---|---|
| Spawn | Take any dynamic slot at a held airfield | Unlimited airframes of every aircraft installed on the server, mods included (`--aircraft limited` at conversion: 24 of every stock type instead) |
| Air defence network | Golan Heights or Syria North: destroy the comms or power buildings near an enemy SAM site | Log says `is cut off from the network` or `has no power left`; a dark site stops emitting, a cut-off one fights on its own; F10 Campaign status counts them |
| Capture | F10 > Other > Campaign test > *Capture the enemy front base*, then *Delivery arrives at captured bases* | Base changes colour; log says `opens for blue air operations`; you can spawn there |
| CTLD capture | Load troops at a held base (CTLD menu), land inside an enemy base's 3 km circle after its defenders are dead, unload | Base is yours within 30 seconds |
| CTLD vehicles | Get crates, drop them, build (at a held FOB too) | Vehicle appears after 60 seconds |
| CTLD over a restart | Build a vehicle within 10 NM of a held FOB, wait for an autosave (5 min), restart | `ctld: 1 player groups put back near their FOBs`; the vehicle stands where it was |
| Persistence | Destroy something, wait for the autosave (every 5 min; a capture at once), restart the mission | It stays destroyed; captured bases stay captured |
| Six-hour reset | Leave it running | Warnings at 15, 5 and 1 minute, then the mission ends and continues from the save when loaded again |
| Commanders (pre 2) | Read F10 > Campaign > status for each side; watch the log | Doctrine, main effort, defensive priority and air posture are shown. Log: `personality ...` at start, `main effort toward ...`, `stance ... (was ...)` only now and then, `front A/B air phase ...` per front, `air posture CONSERVE` after heavy losses |
| Counter-attack (pre 2) | Force a capture with the test menu | Within about a minute the loser logs `counter-attack toward <base>` and plans CAS/BAI there |
| SAMs in the way (pre 2) | Golan Heights: watch red's planning lines while its front is in SHAPE | Red plans DEAD (first on the SHORAD site in front of the Hawks), not only BARCAP; `n targets wait behind live SAMs` at the end of a line is normal while the sites in front still live |
| AEW&C near the front (pre 2) | F10 map: find each side's AEW&C; watch the log | One land AEW&C orbits within 100 NM of the front with a pair of fighters on a racetrack in front of it. Log: `AEW&C station ... escorted (HAVCAP), within 100 NM of the front` |
| Mechanised squads (pre 2) | Fly over a front at low level or use Combined Arms; force a RETREAT by destroying one side's line | IFV/APC groups arrive with infantry inside; near their place the infantry gets out and walks ahead of the vehicles. Log: `squad (6 men) dismounts at the ... front`, on a retreat `turns back to pick up its squad` then `picked up its squad (n men)`; `is lost: cut off ...` for a squad left behind |
| Tanker radios (pre 2) | F10 > Campaign > Support (tankers, AEW&C); tune the TACAN it gives | Each tanker and AEW&C listed with callsign, TACAN (e.g. `51Y TK1`), frequency, station and time left; the TACAN needle points at the tanker; it answers on its frequency. Coalition message "Airborne: ..." when one takes off |
| Tanker by map mark (pre 2) | In an aeroplane, place an F10 mark set to **your coalition** with the text `tanker 090 30 FL220`; try it again at once; after 10 min `tanker reset` | Mark disappears, reply "... moving to the new station", the racetrack is drawn in your side's colour (the other side does not see it), the tanker flies there and orbits; the second try says "next move in n min". Log: `marks: blue tanker 090 30 FL220 by <name>`, and for the next tanker of that base `tanker for <base> on the station <name> set` |
| F10 tanker (pre 2) | An F10 mark set to your coalition with `tanker boom 090 30 FL200`; tune 41Y; fly within 5 NM; Campaign > Support > Status; Campaign > Support > its controls > Altitude FL180; a mark `tanker boom 200 20` elsewhere; a mark `il78` | "Boom tanker (KC-135 Stratotanker) on station 30 km NE of <base>: TACAN 41Y TKB, 241.000 AM, FL200, 286 kt, racetrack 090, 30 NM leg"; it is in the air at once, the TACAN needle points at it, it answers on 241.000 and refuels you; "You are near the Boom tanker ..." once; the racetrack is drawn in your colour; Status lists it under `== <base> ==` with `#n`, radios and station; it climbs to FL180; the second mark moves it (no second tanker). After a restart it is gone. Shot down: "is down", another 15 min later |
| JTAC (pre 2) | A mark `jtac here` near the front (after a restart there is none until a new mark); then F10 > JTAC 1: <place> (right on the F10 menu): Target report, Select target, Smoke on target, Flare on target, Laser code > 15__ > 151_ > 1511; mark `jtac-code:1688` | "JTAC Axeman 1 (MQ-9 Reaper) on station 12 km NE of ..., laser code 1688" over the mark; a laser on an enemy unit; Target report with DDM, DMS, MGRS and altitude; the Select target list; orange smoke "the T-72B is 70 m north of the smoke"; a red flare; the drone at 21000 ft and 100 kn IAS (about 136 kn TAS) and no JTAC marks on the map; after a kill "kill confirmed", the next target 5 s later. A third JTAC replaces the oldest. Shoot it down from the other side: "is down", back 15 min later at the same mark |
| Cruise missile strike (pre 2) | A mark `strike` on an enemy base or front | "Cruise missile strike: n missiles, one at each enemy within 5 km of the mark (SA-11 ... x2, T-72B x3, ...), from a ship ... km ...; first impact in about n min"; the missiles arrive one by one, air defence first, and hit those units and buildings. A mark with no enemy within 5 km: "No enemy known". Again at once: "The ships are reloading". On a map with no sea within 1000 km: "No open sea" |
| Smoke by mark (pre 2) | A mark `smoke orange` anywhere | Orange smoke there; a second one within a minute: "Next smoke in ... s" |
| Smoke / flares / illumination (pre 2) | A mark `smoke enemy` near enemy positions; then `flare`, then `illum` | "Red smoke on 3 enemy positions near the mark", red smoke on enemy units within 5 km; again at once: "Not yet: next in 5 min"; red flares in 3 bursts; illumination over them |
| CAP on demand (pre 2) | Start any campaign and watch the first 45 minutes from the F10 map | No fighters over quiet bases at first; one CAP per side 10 to 25 min in (log: `the standing CAP may launch now`); AEW&C and tankers fly alone until enemy fighters come near (`... escort takes off: n enemy fighters within 100 NM`); flights from one airfield leave about 2 minutes apart; fly toward an enemy base and its CAP comes (`n enemy aircraft within 60 NM of <base>: CAP there`) |
| Commander reactions (pre 2) | Fly 4 fighters near one enemy airfield; kill 8 ground targets in one jet without dying; watch a front with artillery | Log: `enemy players press <base>` and a CAP there soon after; `air: red sends 2 ... to hunt <you>` and a coalition message "Watch your six" (25 % chance per kill after the 8th); `ground: counter-battery: ...`; plan lines ending `n escorts from loss memory` after a side lost aircraft over one area |
| GCI intercepts (pre 3) | Fly toward an enemy CAP station with a red AEW&C or EWR up; then the same low (below 500 ft) far from their radars | Log: `gci: red BARCAP flight ... committed on <your group> at n NM, GCI vector` and `handed off at n NM`; a Deep Battle side sends the whole formation, an Umbrella side only where its SAMs cover you. Low and far from their radars: no commit. After the fight `back to its CAP` |
| Maneuvers (pre 3) | Several intercepts by a Deep Battle or Umbrella side | Some flights turn cold (drag), beam or dive low before they come in (`..., DRAG` in the commit line); pairs bracket or split |
| Operations (pre 3) | Watch the planning lines over an hour; with 4+ people on the server watch the first packages | `operation <type> against <base>` with the weights; the planning line ends with the operation; strikers `hold until its SEAD flies`, then `launches: its SEAD is up`; sometimes `feint at <base> first`; after heavy losses `main effort redirected to ...` |
| SEAD by range (pre 3) | Watch an enemy SEAD flight come in | It does not fire until within its doctrine's range of its target (`weapons free n NM from ...`) |
| No turns (pre 3) | Play an hour; open F10 > Campaign > Status | `balance blue: ...` and `balance red: ...` every hour (income, made, spent, aircraft bought and arrived); `procurement red: ...` lines every 10 min when it buys; the status page shows the campaign time, the enemy's income this session and replacements due |
| Restock (pre 3) | Shoot down 4+ enemy aircraft from one squadron | `procurement red: ... n aircraft (n replacements)`, then about 90 min later `economy: 2 <type> joined <squadron>`; the new aircraft fly (MOOSE adds the assets). Crater its airfield first: they wait (`retry`) until the runway is repaired (`repairs the runway at ...`, 4 h) |
| Strikes that show (pre 3) | Destroy enemy factories, fuel depots or a front base's supply | Within 10 min the status page's enemy income drops; the hourly balance line shows less made; a short front buys supplies (`bought n t of ammo ... delivered to <base>`) and stops buying vehicles there; convoys still carry them, so they can be cut |
| SAMs face the enemy (pre 3) | Look at a SAM site from the F10 map or an external view | Its launchers and radars point toward the nearest enemy base |
| FOB and motorpool overrun (pre 3) | Let a front fall back past a FOB or motorpool; then drive enemy armour into one (Combined Arms) | It stays when its line falls back. When the enemy reaches it, its trucks explode (`was overrun by enemy ground units`), and the buildings go 10 min later |
| FARP site pads (pre 3) | Open the slot list as the side owning a FARP site (blue Falcon: none at the start; capture Hatay or Minakh, or play red) | 4 dynamic-spawn pads beside each FARP site, labelled on the map (`<name>  FARP`); a helicopter spawns there with fuel and weapons; after a capture they belong to the new owner. Log: `dress: n FARP sites have dynamic-spawn pads` |
| Kill marks (pre 3) | Watch a front where both sides lose vehicles | Blue X where blue units died, red X where red died; each goes after 10 to 20 min |
| Player-count stages (pre 3) | Join with 1, then 4, then 8+ players (or ask friends) | `scaling: n blue and 0 red active players; blue air (... attack ...); red air (...)`: red's attack and CAP caps rise with each stage, blue's own AI attacks fewer as more blue players join. Transport pilots (C-130 and similar) are not counted |
| Convoy spawns (pre 2) | Watch a rear base or supply site when several convoys leave it | Convoys start one after another, about 2 minutes apart, not stacked on one spot. Log: `starts in n s (another convoy leaves there first)` then `queued convoy ... starts` |

## 5. What to send back

`Saved Games\DCS\Logs\dcs.log`. The lines that matter all start with `[RC]`. Every 30 minutes:

```
[RC] commander blue [airland, ASSAULT, NORMAL]: 9 packages (...), ... main effort X, defensive priority Y
[RC] stats: ... units=<live> ... luaKB=<memory>
[RC] timers (avg/max), last 30 min: ...
[RC] memory: luaKB now ..., low ..., high ... since the last line; MOOSE groups=... flightgroups=... schedulers=... eventHandlers=... airwingMissions=... warehouseRequests=...
[RC] air losses by killer: ...
[RC] defense: ...
[RC] gci: picture blue n/n, red n/n contacts seen; n commits, n vectors, n hand-offs, n maneuvers, n back to CAP, ...
[RC] world: culling: range <n> NM, <n> objectives asleep, ...
```

Also useful: your frame rate, and a screenshot of anything that looks wrong on the F10 map.

## 6. Settings

Everything is in `RC.config` (`runtime/src/rc_config.lua`). To change a setting without rebuilding, add a DO SCRIPT trigger **before** the script-file trigger in the `.miz`:

```lua
RetroCampaignConfig = {
  cull = { maxLiveUnits = 450 },          -- lighter: fewer live ground units
  air = { maxAircraftPerSide = 16 },     -- fewer AI aircraft (default 24 per side)
  test = { menu = false },                -- no "Campaign test" menu
  restart = { hours = 4 },
}
```

Most used:

| Setting | Default | Meaning |
|---|---|---|
| `cull.rangeNm` / `cull.maxLiveUnits` | 120 / 650 | culling range around fronts, and the unit budget that shrinks it |
| `air.maxActivePackagesPerSide` | 8 | AI packages per side |
| `dress.enabled`, `.infrastructure`, `.emplacements`, `.checkpoints` | true | site dressing (gates, berms, tents, nets, parked vehicles) around targets, motorpools, FOBs and roadblocks; neutral and unscored |
| `dress.maxStatics`, `.reserveForSites` | 700, 200 | dressing objects at most, campaign-wide, and the part the infrastructure kits leave to motorpools, FOBs and checkpoints. Lower it, or set `enabled = false`, if the server's start or frame rate suffers |
| `dress.fobPads` | count 2, spacing 45, offset 190, frequency 127.5 | helicopter pads beside a forward FOB (`SINGLE_HELIPAD`s of the FOB's side, never dropped by the cap); `count = 0` for none |
| `dress.staticVehicles`, `dress.avoidScenery` | true, true | parked vehicles as statics; keep dressing clear of map buildings (`world.searchObjects`) |
| `scaling.enabled`, `.minPlayers`, `.perEnemyPlayer`, `.maxFactor`, `.emptyFactor` | true, 4, 0.1, 1.5, 0.5 | player-count scaling of the AI air war: ×1.0 below 4 people on the server, then +10 % per enemy player up to ×1.5, ×0.5 when empty. Scales attack package slots, CAP, `maxAircraftPerSide` and `maxExtraFlightsPerSide`; not AEW&C/tankers or supply flights |
| `scaling.riseSeconds`, `.dropSeconds` | 120, 600 | how long a higher / lower player count must hold before it is used |
| `air.maxAircraftPerSide` | 24 | AI combat aircraft (CAP and attack packages) per side queued or in the air; AEW&C, tankers, helicopters and transports have their own slot and flight caps. With balance on, the stages' `aircraft` replaces it. The first knob to turn if the server lags |
| `ground.squads.enabled`, `.maxPerSidePerFront` | true, 3 | mechanised squads: every IFV/APC group brings a squad of `ground.infantrySize` (6) of the faction's infantry; at most this many squads per side and front |
| `ground.squads.dismountAt`, `.footSpeed` | 600, 3.5 | the squad gets out when its carrier is this many metres from where it was sent, then walks at this speed (m/s) to its place in the line, and on with every push |
| `ground.squads.fallBack`, `.pickupRadius`, `.pickupTimeout` | 1000, 250, 900 | a squad this many metres beyond its own line (or in RETREAT, or at a lost base) is picked up: carrier and squad meet half-way, within 250 m it is back in; after 900 s the carrier leaves it to walk |
| `ground.squads.cutOff`, `.regrowPerTurn` | 2500, 0.25 | a squad with no carrier this far beyond its own line is lost; each base's soldier pool (one squad per IFV/APC, saved) regrows this share per turn |
| `commander.escortsPerKind` | 1 | escort flights of each kind per package (0 = Retribution's full set) |
| `air.maxExtraFlightsPerSide` | 2 | helicopter and transport flights per side |
| `air.maxCapPackagesPerSide`, `air.capRestMinutes` | 2, 20 | CAP packages per side at once; minutes a station stays empty after its CAP was lost |
| `commander.maxBarcapBases` | 3 | land bases per side that get a CAP |
| `commander.personality` | `{ blue = "auto", red = "auto" }` | doctrine per side: `airland`, `deep_battle`, `preemptive`, `umbrella`, `fires`, `retribution` (neutral) |
| `gci.enabled`, `.tickSeconds` | true, 10 | ground-controlled intercepts (rc_gci); off = MOOSE's CAP fights alone as before |
| `gci.awacsRangeKm`, `.fighterRadarNm`, `.maxEngageSeconds` | 370, 40, 900 | the radar picture from an AEW&C and from a CAP flight's own radar; how long a committed flight stays off its CAP |
| `operations.enabled`, `.minutes`, `.gateMaxHoldSeconds` | true, 75, 600 | operations (rc_ops): one type per main effort, judged after 75 min; strikers wait at most 10 min for their SEAD and CAP |
| `operations.feintMinPlayers`, `.reassessSeconds` | 4, 90 | feints only with this many people on the server; how often an operation is reassessed |
| `ground.stuck.seconds`, `.reroutes` | 480, 2 | a convoy or reinforcement that has not moved 60 m in 8 min is sent again, twice, then recalled |
| `commander.mainEffort.minMinutes`, `.maxHours` | 45, 3 | how long a main effort is held at least / at most (× the doctrine's hold factor) |
| `commander.posture.enabled`, `commander.defensivePlan.enabled`, `commander.counterattack.enabled` | true | the new commander rules, each switchable |
| `commander.cap.onDemand`, `.standing`, `.firstMinutes`, `.threatNm` | true, 1, 10-25, 60 | CAP on demand: one standing CAP per side, the first 10 to 25 min after each mission start; more only over bases with enemy aircraft within 60 NM or under player pressure. `onDemand = false`: Retribution's CAP as before |
| `commander.cap.escortOnThreat`, `.escortThreatNm`, `.spreadNm`, `.reserveAircraft` | true, 100, 40, 4 | AEW&C and tanker escort fighters wait on the ground until enemy fighters are within 100 NM of the station; flights spread over bases; aircraft kept free for the first CAP |
| `air.escorts.enabled`, `.ingressNm`, `.handoverNm`, `.holdMinutes` | true, 20, 3, 20 | real escorts: the fighter escort follows its attack flight and holds a CAP at the attackers' ingress point (20 NM before the target) |
| `commander.airAssault.enabled`, `.cooldownMinutes`; `commander.motorpools` | true, 45; true | Retribution's air assault (helicopter troops onto an undefended base next to ours) and motorpool attacks (BAI, else STRIKE) |
| `commander.cap.fleetStanding` | true | a carrier or LHA keeps one CAP of its own (outside the CAP limit) |
| `logistics.rearFlow.enabled`, `.seconds`, `.tons`, `.hubFill` | true, 600, 120, 1.3 | the simulated rear: hubs (bases next to a front base) and rear bases are filled from the rear with nothing on the map; convoys drive only hub -> front base; supply flights only to front and hub fields |
| `logistics.transport.helicopters`, `.planes`, `.startFill` | 6, 2, true | transport stock per side: procurement buys transport helicopters and cargo planes first while below it; a new campaign fills its transport squadrons to it at turn zero |
| `logistics.frontFuelPerVehicle`, `.frontAmmoPerVehicle`, `.ammoPerAttackSortie`, `.ammoPerAirSortie`, `.ammoPerFireMission` | 8, 3, 5, 1, 1.5 | what the war uses (raised for more supply demand) |
| `logistics.fuelPerSite`, `.ammoPerFactory`, `.airbaseTrickle` | 150, 50, fuel 150 / ammo 200 | what it makes per 6 h, paid every 5 min (airfields only for a side whose campaign has no producer of that resource) |
| `logistics.airTopUp` | true | a convoy's losses are made up by a supply flight at once; a base with a convoy coming gets no supply flight and the other way round |
| `ground.frontShare.minPerFront` | 2 | a base with several fronts gives each at least this many vehicles, the rest by the enemy's strength at each |
| `ground.intercept.enabled`, `.passMargin`, `.budget`, `.fuel`, `.ammo`, `.maxPerFront` | true, 1500, 15, 2, 2, 2 | enemy line groups past the own line: the base sends a 2-4 vehicle interception group (paid from budget and stock), or demands supplies when it cannot pay |
| `ground.contest.enabled`, `.huntRadius` | true, 8000 | ground units of both sides inside a capture radius: the zone is drawn purple and the attacker's line groups within 8 km hunt the defenders until the capture |
| `cleanup.enabled`, `.minAgeSeconds`, `.playerDistance`, `.radius` | true, 600, 3000, 600 | wrecks, debris and craters are cleared (DCS `world.removeJunk`) where units died or shells landed, after 10 min and with no player within 3 km |
| `air.retireSeconds` | 60 | a finished mission leaves its MOOSE airwing's queue this long after it is over |
| `ground.artillerySpot.blindChance` | 0.25 | how often a battery with nothing in sight still fires at the enemy line |
| `spawnBudgetMs` | 40 | a spawn or wake tick stops after this many ms (at least one object); against the wake hitches |
| `air.takeoffGap` | 120 | seconds between flights (per group of 2) taking off from one airfield or ship; 0 = off |
| `commander.pressure.enabled`, `.rangeNm`, `.capAt`, `.holdMinutes` | true, 90, 10, 25 | the AI answers enemy players near its bases: a defensive threat, and one more CAP where enemy fighters press (4 fighters over one base reach 12) |
| `commander.memory.enabled`, `.escortAt`, `.halfLifeMinutes`, `.forgetHours` | true, 0.34, 45, 3 | loss memory (saved): escorts into areas that cost aircraft per sortie, lost convoys make their base a defensive priority |
| `commander.hunter.enabled`, `.groundKills`, `.airKills`, `.chance` | true, 8, 4, 0.25 | an enemy player past that many kills in one life may get a pair of fighters sent after him (once per life, 30 min apart; not helicopters) |
| `ground.artillerySpot.enabled`, `.spotRange` | true, 6000 | artillery fires at the enemy group its own line can see, else at the enemy line |
| `missiles.enabled`, `.intervalSeconds`, `.salvo`, `.minRange`, `.ammoPerLaunch` | true, 2700, 1, 30000, 4 | long-range missile sites (Scud-B, mod Iskander/CJ-10/ATACMS/Shahed, V-1): each side fires at most one salvo every 45 min (±25 %), from one site at one enemy building (else an airfield) in range; a culled site is woken for it |
| `logistics.convoyFromInfrastructure`, `.airfieldConvoyStart` | 1.0, 3500 | every convoy that can loads at one of its base's supply sites; one that loads at the base itself starts 3.5 km along its road from an airfield's centre (800 m from a FOB) |
| `ground.counterBattery.enabled`, `.radarRange`, `.chance` | true, 50000, 0.7 | a firing battery located by an enemy SAM/EWR radar draws return fire about 2 to 4 min later |
| `economy.lossCompensation`, `.lossCompensationMax` | 1.25, 0.15 | income boost for a side that has lost land bases since the start (0 = off) |
| `capture.playerAirframes`, `capture.playerAnyType` | 24, true | only for a mission converted with `--aircraft limited`: airframes of each type at every held airfield; every DCS type, or only the owner's |
| `ctld.enabled`, `ctld.buildSeconds` | true, 60 | player logistics |
| `support.tacan`, `.tankerMHz`, `.awacsMHz`, `.step` | 51/61 Y, 251/261, 255/265, 0.5 | first TACAN channel and frequencies per side for tankers and AEW&C (one per squadron, counted up) |
| `tankerMarks.enabled`, `.who` | true, `"pilots"` | tanker moves by map mark; `"anyone"` also lets helicopter crews, spectators and Game Masters of the coalition do it |
| `tankerMarks.cooldownSeconds`, `.playerCooldownSeconds`, `.pinHours` | 600, 300, 6 | time between two moves of one station / by one player; how long the next tankers keep the player's station |
| `tankerMarks.clearPinOnLoss`, `.draw` | true, true | a tanker shot down on a player's station drops it; draw the station for the own side |
| `shop.enabled` | true | support by map mark (free): F10 tankers, strike, markers |
| `shop.cooldownSeconds` | smoke / flare / illum 300, cruise 1800 | per side |
| `shop.tanker.il78`, `.tacan`, `.mhz`, `.morse` | true; blue 41/42/43 Y, 241/242/243; red 71/72/73 Y, 271/272/273; TKB/TKD/TKI, TRB/TRD/TRI | the IL-78M for every faction; F10 boom / drogue / IL-78M tanker radios |
| `shop.tanker.altitudeFt`, `.speedKts`, `.altitudeOptions`, `.speedOptions` | boom 16000, drogue 18000; 286; FL140-200 / FL160-220; 220-340 | start and F10 choices (Foothold's) |
| `shop.tanker.invisible`, `.immortal`, `.unlimitedFuel`, `.lostCooldownSeconds` | false, false, true, 900 | Foothold makes its tankers invisible and immortal; here they can be shot down |
| `shop.markers.radiusM`, `.count` | 5000, 3 | smoke / flares / illumination: enemy units this close to the front line or base, how many |
| `shop.near.enabled`, `.radiusNm`, `.resetNm` | true, 5, 10 | "you are near the tanker": how close, and how far away before it is said again |
| `shop.cruise.targetRadiusM`, `.maxMissiles`, `.salvoSeconds` | 5000, 30, 4 | cruise missile strike: one missile at every enemy within this of the mark, at most this many, launch orders this far apart |
| `shop.cruise.shipType`, `.maxRangeKm`, `.despawnSeconds` | Arleigh Burke (both sides), 1000, 900 | the ship, how far the sea may be, when the ship goes after its last launch order |
| `shop.markSmoke.enabled`, `.defaultColor`, `.cooldownSeconds` | true, 0 (green), 60 | `smoke [colour]` map marks |
| `jtac.enabled`, `.sides`, `.maxPerSide`, `.kind` | true, auto, 2, `"auto"` | called-in JTACs; `sides = { red = true }` forces one on a faction without; `kind = "ground"` for a vehicle (fronts only) instead of the drone |
| `jtac.respawnSeconds`, `.idleSeconds`, `.killHoldSeconds` | 900, 600, 5 | a shot-down JTAC is back free after this; a JTAC leaves this long after the side's last player left; next target after a kill |
| `jtac.drone.altitudeFt`, `.speedKias`, `.rangeM` | 21000, 100, 12000 | drone orbit height over the mark, its speed in knots indicated (flown as true airspeed for that height), how far it lases (ground distance) |
| `jtac.marks`, `.markSeconds`, `.maxMarks` | false, 600, 12 | coalition-only F10 marks on the enemy groups a JTAC sees, how long one lasts after the last sighting, how many per JTAC |
| `jtac.codes`, `.smokeColor`, `.smokeCooldown`, `.flareCooldown` | 1688, 1687, ... ; 3 (orange); 30; 20 | default code per JTAC slot; default smoke colour (changeable per JTAC); seconds between two smokes / flares |
| `iads.enabled` | true | MANTIS on or off |
| `iads.nodes.enabled` | true | comms, power and command centres affect the radar sites linked to them |
| `ground.momentum.siegeSeconds`, `.siegeRatio`, `.siegeWithin` | 1200, 1, 8000 | an attacking line stuck in front of the enemy base this long (at the 3.5 km edge, at the end of its advance, or no closer within 8 km), not outnumbered on its line, assaults the base |
| `capture.newFrontShare` | 0.5 | the new fronts of a captured base start this share of the road out from it when the new owner is the stronger there (more line vehicles at the base than at the enemy's); otherwise near the base, as Retribution places it (0 = always near the base) |
| `ctld.saveRadiusNm` | 10 | groups players put down this close to a FOB or FARP their side holds are saved and put back at the next start |
| `ground.retreatHold` | 1500 | a retreat stops this far in front of the own base, never past it |
| `logistics.vehicleAirlift` (`heliTons`, `planeTons`, `airfieldKm`) | 12, 40, 40 | bought vehicles on a drive longer than `maxConvoySeconds` are flown: a helicopter takes one light vehicle to the base, a cargo plane up to 40 t (or one tank) to an own airfield within 40 km of it |
| `restart.hours` | 6 | mission length before the reset |
| `restart.reload`, `.missionFile`, `.fallbackSeconds` | true, nil, 120 | at the reset the state is saved and the mission loads its own .miz again (`Missions/RetroCampaign/RetroCampaign_<campaign>.miz`, or `missionFile`); if the file is missing or the mission still runs 2 min later, the End Mission trigger ends it as before |
| `economy.tickSeconds`, `.rateHours`, `.frontCycleMinutes` | 300, 6, 30 | the economy clock (no turns since pre 3): income and production every tick at Retribution's per-turn rates per 6 h; battle results every 30 min |

## 7. Known limits of this pre-release

- **Air defence command network**: only in campaigns made with Retribution's advanced IADS (Golan Heights and Syria North of the tested ones). Whether a SAM taken out of MANTIS keeps its radar on and fights as expected in DCS is not verified. The AI commander treats a dark enemy site as no threat (it does not block routes or keep a front in SHAPE) and attacks it last.
- **Support by map mark, F10 tankers, called-in JTACs**: stubbed tests only. Not seen in DCS: the F10 tanker's air start (`Refueling` task, group frequency, race-track orbit), its TACAN from `ActivateBeacon` and whether a re-route keeps it, `world.searchObjects` finding base defences near a JTAC, whether the script-spawned Arleigh Burke fires its cruise missiles on FireAtPoint (and for a red country) and whether they fly on after the ship is removed, and the F10 menu size (about 520 entries per JTAC for Foothold's code dial). All free; no budget is used. F10 tankers and JTACs are gone after a restart. Whether the ship takes a new launch order every 4 s and carries enough missiles for 30 targets is not known.
- **F10 helpers (Support, tanker marks, JTAC)**: stubbed tests only. Not seen in DCS: a flying tanker taking its new station (the old mission is cancelled after the new one is queued), the JTAC drone's air start and orbit, the laser from a cockpit, and whether DCS gives the player (`event.initiator`) for map marks on a dedicated server; without it the reply goes to the whole coalition and a tanker move is refused unless `tankerMarks.who = "anyone"`. A moved tanker's escort stays on its old racetrack.
- **Not verified in DCS**: the ground war on a real front (the long run had none), fronts made by the converter, FOB pads, escorts following their carrier, the CAP limits, re-siting, base hand-over beyond a short forced capture, CTLD in use, and the frame-rate effect of culling.
- **Warehouses**: airfield aircraft are unlimited by default, so every installed type (mods included) can be spawned, and the log says `airfield aircraft are unlimited`. With `--aircraft limited` the mission lists every stock aircraft type at every airfield instead; if a base offers too few, the log has a line `warehouse did not take <n> types: ...` naming them.
- **Culling**: only players bring culled objectives back beyond the front range. AI packages against culled targets are dropped.
- **FOB helicopters** start in the air above their FOB.
- **Bases reached only by sea** (Abu Dhabi's blue FOB) are kept at half supply through their shipping lane; no ship sails.
- **CTLD**: Foothold's cargo list and unit compositions, free and unlimited. Foothold's FARP building, costs, ranks and its own script are not included. Crates can be built anywhere, held airfields and FOBs (the load zones) included. Groups players put down within 10 NM (`ctld.saveRadiusNm`) of a FOB or FARP their side holds are saved and put back at the next start; others are gone after a restart. Put back, they count for captures, but CTLD cannot pack them up again.
- **Players** are not charged to squadrons, earn nothing, and cannot take a mission from the board.
- **Aircraft are not ferried** when a squadron changes base; they appear there.
- **Campaigns without supply routes** (WRL Battle for Syria North): the converter links neighbouring bases over clear ground so there is a front. The links are straight lines judged with Retribution's landmap (sea and exclusion zones), not with terrain heights; vehicles are sent by road between the two bases and DCS finds the way. Untested in DCS.
- **Escort ships** are sent on the carrier's leg as their own group; whether they hold station well in DCS is untested.
- **Other campaigns**: maps without a road between two bases, campaigns with no ground front at the start, and factions with unusual units have only been through the converter, not through DCS.
- **Performance**: culling is the only measure taken; its effect on frame rate has not been measured. Small campaigns (Golan Heights: 374 units) fit inside the range entirely, so nothing is culled there.
- **Golan Heights buys nothing at first.** That follows Retribution's rules: both fronts hold more than 130 % of their capacity, the rear bases have their reserve and the squadrons are full, so the money is kept.
- **Campaigns without factories of a kind** (Syria North has no ammunition factory): each airfield makes a little of that resource per 6 h (`logistics.airbaseTrickle`). A side whose factories are all destroyed gets none of it (since pre 3).
- **Supply on campaigns with few depots**: bases settle near the 30 % floor (Golan Heights does). That limits sorties and artillery; `logistics.trickle` raises the floor.
- **Map-building targets** (campaigns that use scenery as strike targets, such as Golan Heights) now count for income and die when the building at that spot is destroyed. This is new in this build and untested in DCS.
