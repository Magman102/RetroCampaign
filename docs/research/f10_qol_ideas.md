# F10 quality-of-life ideas for players (brainstorm, for owner approval)

Written 2026-11-21 against RetroCampaign 0.3.0-pre2.
The owner asked for: "jtacs over frontlines or zones, tankers that can be repositioned with map marks, anything that would fit the campaign."
Pick ideas by number. The summary table is at the end.

**Status 2026-11-22: ideas 10, 1, 9 and 2 approved and built** (`rc_support.lua`, `rc_marks.lua`, `rc_jtac.lua`). They pass the stubbed tests (`support`, `jtac`) on Black Sea, Golan Heights and Syria North. **They have not run in DCS.**

The owner's answers to the decisions, and how they were built:
- **D1, both.** The JTAC gives text reports and puts coalition-only F10 marks (`markToCoalition`) on every enemy group it sees. A mark goes 10 min after the last sighting (`jtac.markSeconds`). There are at most 12 per JTAC, air defence first.
- **D2, free respawns.** A JTAC that is shot down comes back free after **15 minutes** (`jtac.respawnSeconds = 900`).
- **D3, anywhere.** A player may move a tanker anywhere: the safety test and stand-off described in idea 9 are **not** applied.
- **D4, draw it.** The pinned racetrack is drawn for its own coalition only: two lines, both ends, and a label with the TACAN and who set it.

Built differently from the text below:
- **Idea 9:** the tanker's HAVCAP escort is not moved with it. Altitude can be set in the mark (`FL220`); the separate altitude/speed menus and the "nearest safe spot" offer were not built, because D3 made them moot.
- **Idea 2:** the drone and the ground JTAC are both built (`jtac.kind`). The JTAC menus are added only for a side that has a JTAC. Ground JTAC re-siting removes the vehicle and spawns it again, with no loss and no cooldown.
- **Idea 10:** AEW&C get a frequency but no TACAN. The callsign comes from MOOSE once the flight is alive.

Owner guide: README, `docs/GUIDE-0.4-pre.md` (things to try, settings) and `docs/CHANGELOG.md`.

**Status 2026-11-22, second round: Foothold's buy menu.**
- **The owner asked:**
  - use Foothold's buy menu (the scripts in `Foot/`) for the F10 helpers;
  - tankers spawned from F10, independent of the commander's, both controllable;
  - JTACs called in, with Foothold's functions.
- **Built:**
  - `rc_shop.lua`: F10 Campaign > Request support, with Tanker boom/drogue, JTAC, smoke, flares and illumination. Free by default; `shop.pay = "budget"` pays from the side's budget.
  - In `rc_support.lua`, the F10 tankers: started in the air, own TACAN and radio, F10 controls (move, altitude, speed, send home), map marks, saved.
  - In `rc_jtac.lua`, the called-in JTAC with Foothold's functions.
- **Changed:** idea 27 (the shop) is now in, but without credits or ranks.
- **Owner, third request:**
  - start the tanker or JTAC at the player's map mark (not tied to bases);
  - F10 tankers do not come back after a restart;
  - no budget at all, and an IL-76 tanker option.
- **Approved and built:** 34 ("you are near the tanker"), 32 (cruise missile strike at a `strike` mark, from a hidden ship on the nearest open sea) and 39 (smoke by map mark). The IL-78M is offered to every faction.
- **Owner, fourth request:** the cruise missiles go at every enemy within 5 km of the mark (one each, air defence first, at most 30), and JTACs do not come back after a restart either.
- **Owner, fifth request (after playing Syria North):**
  - no menu step: every support asset spawns straight from its map mark (`tanker boom 090 30 FL200`, `jtac here`, `strike`, `smoke enemy`, `flare`, `illum`);
  - one Support menu: Status, Map mark commands, F10 tanker controls, JTAC menus;
  - status pages sectioned by base;
  - `help` lists every command with one example.
- **Tests:** all pass on the stubs (`shop`, `jtac`). **Not run in DCS.**
- New ideas for approval: section H below.

Sources read:
- Ours: `runtime/src/rc_players.lua` (Campaign menu), `rc_ctld.lua`, `rc_stats.lua` (header, menu), `rc_air.lua` (support stations :562-724, `buildMission` :750, `launch` :925, `tick` :1031, scaling :1132-1260, `heliCas` :1937), `rc_commander.lua` (`PlanAewc`/`PlanRefueling` :1570-1588), `rc_ground.lua` (header, `fireMission` :2020), `rc_events.lua`, `rc_draw.lua`/`rc_frontline.lua` (headers), `rc_config.lua` (`air.support` :204, `players` :322), `converter/export.py:672` (faction `hasJtac`/`jtacUnit` already exported), `plan.md` sections 2, 11, 12, 21.
- Foothold 6.4.8 Cold War (`l10n/DEFAULT/*.lua` extracted to the scratchpad only; the .miz was not changed). Line numbers are from that extraction, `zoneCommanderv2.lua` unless named.
- MOOSE: `Moose_.lua` in this folder. Retribution: `dcs-retribution-dev`.

---

## 0. What players have today

| Menu / feature | Where | What it does |
|---|---|---|
| F10 Campaign > Status | `rc_players.lua:23` | Turn, reset time, bases, budget, each front (stance, strength, supply, line shift), IADS summary, doctrine, main effort, air posture, scaling |
| F10 Campaign > Mission board | `rc_players.lua:73` | Up to 14 of the side's packages: task, target, size, launch time or time airborne |
| F10 Campaign > Supply | `rc_players.lua:102` | Fuel/ammo per base, cut roads |
| F10 Stats (per group) | `rc_stats.lua:217` | Campaign and all-time stats; kill values in real-world dollars |
| CTLD (MOOSE) | `rc_ctld.lua` | Troops and crates from every owned airfield/FOB/carrier; dropped troops count for captures; free, not saved |
| F10 drawings | `rc_draw.lua`, `rc_frontline.lua` | Front line, bases, infrastructure, strike target rings/labels/boxes, for everyone |

What is **missing** and matters for the ideas below:
- **Tankers and AEW&C have no TACAN and no set radio.** `buildMission` (`rc_air.lua:762-783`) creates `AUFTRAG:NewTANKER` / `NewAWACS` and never calls `SetTACAN`/`SetRadio`; the converter exports no frequencies. A player cannot find the tanker today except by the Mission board text "REFUELING -> Kutaisi". Retribution itself gives every tanker a Y-band A/A TACAN (`game/missiongenerator/aircraft/flightgroupconfigurator.py:309`).
- **No JTAC.** Retribution puts an invisible, immortal MQ-9 with a FAC task and a per-front laser code over every blue front (`game/missiongenerator/flotgenerator.py:144-200`); RetroCampaign does not. The converter already exports each faction's `hasJtac` and `jtacUnit` (`converter/export.py:672-673`), so the runtime knows which side has a JTAC and what airframe it is.
- **No map-mark handling.** `rc_events.lua` has one world event handler and ignores `S_EVENT_MARK_*`. Every mark-driven idea needs one small shared dispatcher (idea 1).

## 0.1 Rules every idea has to follow (from plan.md)

- **Both coalitions.** Every menu and mark command exists for blue and red alike (`plan.md` section 12: "No code may assume player = blue").
- **Fog of war (pillar 5).** The script never draws units. A JTAC or intel report is **text** about what something on the side actually sees (`land.isVisible` / `Controller:getDetectedTargets`); it does not put F10 marks on enemy units unless the owner says otherwise (open decision D1).
- **The AI plans as if no players exist (section 12).** Players may steer *where* an AI asset works (a tanker station) or ask the commander for something it then plans, but they never buy flights out of the AI's budget like Foothold's shop.
- **Same airframe pool, same stock.** Anything that flies or drives is taken from a squadron, a base stock or the side's budget. Losses are real losses.
- **Persistence.** Settings a player makes that should outlive the reset (pinned tanker station, laser code per front, JTAC cooldown) go into `rc_state`; live units are never saved (section 13).
- **Lua 5.1, no MIST, MOOSE only where it helps (pillar 4).**

---

## A. Foundation

### 1. Shared map-mark command dispatcher (`rc_marks`)
- **Player:** types a short command into an F10 map mark, for example `tanker`, `jtac`, `smoke`, `help`. The mark disappears and a reply comes to their group: "Tanker Shell 1-1 moving 34 NM to the new station" or "Rejected: inside SA-6 range".
- **Precedent:** Foothold reads mark text in one handler (`markEditedEvent:onEvent` :28088, commands `help`, `buy`, `buy:<item>` :28187, admin commands), and its JTAC listens for `jtac-code:<n>` (:7415). MOOSE `MARKEROPS_BASE:New(Tagname, Keywords)` (`Moose_.lua:23206`, events `MarkAdded`/`MarkChanged`/`MarkDeleted` :23298-23304); Retribution's `MooseMarkerOps` plugin is built on it.
- **Campaign fit:** one entry in our existing `rc_events` handler, one table of commands. Each command checks the mark's coalition (`event.coalition`) and the player who placed it (`event.initiator`, `event.groupID`). Marks set "for all" (coalition -1) are ignored, so the enemy never sees the command. Foothold relies on `event.initiator` in multiplayer for its permission checks (:27833); we do the same and fall back to "anyone of that coalition" when it is nil (spectators, Game Masters).
- **APIs:** `world.event.S_EVENT_MARK_ADDED` / `S_EVENT_MARK_CHANGE` (fields `idx`, `text`, `pos`, `coalition`, `initiator`, `groupID`), `trigger.action.removeMark(idx)`, `trigger.action.outTextForGroup`. Raw API is enough; `MARKEROPS_BASE` would add a second event handler and FSM for no gain.
- **Effort:** S. **Recommendation: yes.** It is required by ideas 3, 9, 10, 14 and 25, and costs one handler.

---

## B. Targeting and JTAC

### 2. JTAC over each front, drone or ground (owner example, in depth)

**What the player does and sees**
- F10 `Campaign > JTAC` lists one entry per active front of the side: `Senaki > Kutaisi: SPRINGFIELD 1-1 (MQ-9), code 1688, lasing T-72 x3`.
- Per JTAC: `Target report` (9-line text), `Next target`, `Priority > SAM / Armour / Artillery / Infantry / Any`, `Smoke on target`, `Illuminate` (night only), `Laser code > 1688 / 1687 / ...` or mark `jtac 1511`.
- **Auto-lase by default:** the JTAC picks the highest-priority target it can see and keeps a laser and an IR pointer on it until it dies, then reports "Kill confirmed, next target" to the coalition and moves on. Players do not need to ask; the menu only changes what it does.
- 9-line text (no SRS), for example:
  ```
  SPRINGFIELD 1-1, Senaki > Kutaisi front, code 1688
  1-3  IP: Senaki, 214 / 18 NM
  4  Elevation 412 ft
  5  T-72B x3, in the open, moving NE
  6  38T KM 6123 4510  (N42 15.112 E042 28.440)
  7  Mark: laser 1688, smoke RED on request
  8  Friendlies: 2.1 km SW (our line)
  9  Egress: west, back to Senaki
  Remarks: ZSU-23-4 seen 1.5 km E of target
  ```
  Line 8 comes from `rc_frontline` (our own edge of the front at that point); "remarks" lists only threats the JTAC itself sees (fog of war).

**Precedent**
- Retribution: invisible, immortal MQ-9 per blue front with a DCS `FAC` task, `SetInvisible`/`SetImmortal`, laser code per front, its own UHF frequency (`flotgenerator.py:144-200`); laser codes 1xxx with second digit 5-7, third and fourth 1-8, plus 1113 for FC3 (`game/lasercodes/lasercode.py:19`). Retribution's `MooseAutolase` plugin wraps `AUTOLASE` (`resources/plugins/MooseAutolase/Plugin_Autolase_JTAC.lua:184`).
- Foothold: `JTAC` class (:7373): target categories (:7376), threat sort SAM TR > IR SAM > SAM SR > AAA > tanks > IFV > APC > artillery > ... (:7466), laser code 1111-1788 by menu or `jtac-code:` mark (:7510, :7415), `Spot.createLaser` + `Spot.createInfraRed` refreshed every 0.5 s (:7737-7785), smoke and flare menus, priority and select-target menus (localization `JTAC_MENU_*`). Its drone spawns over a zone at 6000 m and is made invisible, immortal and fuel-unlimited (`setOrbit` :8009). The "9line AM/FM" items are a drone with a native `FAC` task (`JTAC9line:setTasks` :8205). Player laser designator `SelfJtac` (:95549).
- MOOSE: `AUTOLASE:New(RecceSet, Coalition, Alias, PilotSet)` (`Moose_.lua:60984`): detection through `INTEL` (real sensors), up to 4 lased targets, `SetLaserCodes` (:61079), `SetRecceLaserCode` (:61231), `SetLasingParameters(Distance, Duration)`, `SetSmokeTargets` (:61265), `EnableSmokeMenu` (:61277), `SetPilotMenu` (:61091), FSM events `Lasing`, `TargetDestroyed`, `TargetLost`, `RecceKIA` (:61100-61107). `PLAYERRECCE` (:122757) for player helicopters that can lase (`PLAYERRECCE.CanLase` :122734: Gazelle, Ka-50, OH-58D).

**How it fits RetroCampaign**
- **Who gets one:** each side whose faction has `hasJtac` (exported already), one per active front, at most `jtac.maxPerSide` (default 3: the fronts with the most enemy strength or the side's main effort first). Config can force it on for a side whose faction lacks one (most red factions in Retribution have `has_jtac = false`).
- **Drone or ground:**
  - *Drone* (the faction's `jtacUnit`, default MQ-9 like Retribution; Cold War factions may have none, then ground only). Orbits **over our own side of the line**, 4-6 km behind our edge from `rc_frontline`, at about 15,000 ft (config).
  - *Ground JTAC* (a light vehicle from the faction's `frontlineUnits`/`logisticsUnits`, e.g. HMMWV or BRDM-2). Placed on high ground behind our edge with `G.groundPoint(p, lookAt)` (`rc_ground.lua:381`), which already tests line of sight with `sees` (:366). Re-sited when the line moves more than 2 km. Shorter reach (about 8 km), works in any era.
  - Default: drone if the faction has one, else ground. Config `jtac.kind = "auto" | "drone" | "ground"`.
- **What it targets:** enemy line groups of *that* front (`RC.ground.groups` with `cp`/`enemy` of the front), and enemy emplacements within reach (roadblocks, motorpools, SHORAD). Not strike targets (that is idea 5). It lases only what it can see (`land.isVisible` from the emitter to the target, plus range).
- **How it dies:** **not invisible, not immortal** (unlike Retribution and Foothold). Enemy SHORAD and CAP can shoot the drone; artillery and CAS can kill the ground JTAC. On death: coalition message "SPRINGFIELD 1-1 is down", its menu entry shows "replacement in 40 min", and a replacement costs `jtac.cost` from the side's budget (default small, e.g. 5% of one turn's income; owner decision D2). The cooldown is saved, so a restart does not reset it. The enemy AI does not need new logic: its fighters and SAMs already engage what they detect.
- **Economy and logistics:** drone sorties call `RC.logistics.sortie` like any flight (fuel at the base). Ground JTAC: none.
- **Performance (plan section 14):** a JTAC is spawned only while at least one player of that side is in an aircraft (scaling already counts players: `A.countPlayers`, `rc_air.lua:1137`), and removed 10 min after the last one leaves. One laser refresh per JTAC every 0.5-1 s on one target; target search every 15 s.
- **Multiplayer:** one JTAC is shared by everyone on the side; any player can change the code, and the change is announced to the coalition with the player's name (prevents silent griefing). Laser code per front is saved.
- **Abuse:** lasing reveals only what the JTAC sees; it does not mark units on the F10 map (D1). Kills still credit only the player whose weapon hit (`rc_stats` unchanged).

**APIs (verified)**
- Own implementation (recommended): `coalition.addGroup` (drone with an `Orbit` task, ground vehicle), `Spot.createLaser(unit, localPoint, targetPoint, code)`, `Spot.createInfraRed`, `spot:setPoint`, `spot:setCode`, `spot:destroy`, `land.isVisible`, `land.getHeight`, `coord.LOtoLL`, `coord.LLtoMGRS`, `trigger.action.smoke`, `trigger.action.illuminationBomb`, `missionCommands.addCommandForCoalition`, `trigger.action.outTextForCoalition`. Foothold proves the Spot pattern in multiplayer (:7737).
- Alternative: MOOSE `AUTOLASE` with a `SET_GROUP` of our JTAC groups (`SET_GROUP:New():FilterPrefixes("RC JTAC blue"):FilterStart()`). It brings detection, multi-target lasing, smoke and its own F10 "Autolase" menu. Downsides: its menu sits outside `Campaign`, target choice is by threat level across everything it sees (not "this front"), and `INTEL` runs its own detection loop. Own code is about 300 lines and fits the Campaign menu; AUTOLASE is less code but less fit.
- **Effort:** M (drone + menu + 9-line), L with the ground JTAC and re-siting. **Recommendation: yes**, drone first, ground second. It is the most-asked-for Foothold feature and fills the gap Retribution's own JTAC leaves.

### 3. Smoke, flare and illumination on a front or a mark
- **Player:** `Campaign > Fronts > <front> > Smoke the enemy line` (red smoke at three points along the enemy edge), `Illuminate` (night), or a mark `smoke` / `illum` on the map. A cooldown per side and front; artillery fires it.
- **Precedent:** Foothold shop items `smoke`, `flare`, `illum` (`MA_Setup_Sinai_extended.lua:3049`, :3067, :3085; `BattleCommander:illumTargets` :23353 uses `trigger.action.illuminationBomb` :23431). MOOSE `COORDINATE:SmokeOrange` (:19070), `COORDINATE:IlluminationBomb(Power, Delay)` (:18984).
- **Campaign fit:** delivered by our own artillery on that front (`fireMission`, `rc_ground.lua:2020`, already spends `logistics.ammoPerFireMission`): no artillery or no ammo at the front base means no smoke. Mark version only within artillery range of a live friendly artillery group. Fog of war: smoke goes where the *line* is (drawn for everyone anyway), not on individual units.
- **APIs:** `trigger.action.smoke(vec3, trigger.smokeColor.Red)`, `trigger.action.illuminationBomb(vec3, power)`, `trigger.action.signalFlare`.
- **Effort:** S. **Recommendation: yes.** Cheap, and it ties player help to logistics.

### 4. Artillery fire mission on a map mark
- **Player:** mark `arty` (or `arty 4` for four rounds per gun) within range of a friendly artillery group at a front. Reply: "Battery at Senaki front: 12 rounds, splash in 45 s".
- **Precedent:** MOOSE `ARTY:SetMarkAssignmentsOn` (:48579), `ARTY:AssignTargetCoord` (:48217); Retribution plugins `arty`/`artymbot` (`plan.md` 21.4). Foothold's artillery is AI only.
- **Campaign fit:** uses the front's artillery group and its ammo (`RC.logistics.consume`, as `fireMission` does). Limits: only in front of our own line (not deep strikes), range by artillery type, cooldown per battery, and the AI's own fire missions pause meanwhile. The commander does not need to know.
- **APIs:** `Controller:pushTask({ id = "FireAtPoint", params = { point, radius, expendQty, expendQtyEnabled } })` (same call as `rc_ground.lua:2034`).
- **Effort:** S-M. **Recommendation: maybe.** Fun for helicopter and CA players; risk of "artillery as a free strike" is held down by the range and ammo limits.

### 5. Strike target briefs
- **Player:** `Campaign > Targets` lists the side's strike targets that the AI has packaged or that are drawn on the map: name, type, MGRS, LL DDM and LL DMS, elevation, number of buildings left, and "package Strike-3 tasked" if the AI is going. A target can be pinned for the group (`markToGroup` with coordinates), or smoked if a friendly JTAC/drone is near.
- **Precedent:** Foothold strike mission menu (`MissionCommander:createStrikeMissionSubMenuForGroup` :102292); MOOSE `PLAYERTASKCONTROLLER` info menu ("Info", "Mark on map", "Smoke", "Flare", `Moose_.lua:120299-120304`). Retribution's kneeboard target pages.
- **Campaign fit:** strike targets (buildings, depots) are already drawn for everyone (pillar 5), so coordinates are not a fog-of-war leak. Overlaps with proposal B in `docs/research/target_map_markings.md` (the map-drawings session): approve together.
- **APIs:** `coord.LOtoLL`, `coord.LLtoMGRS`, `land.getHeight`, `trigger.action.markToGroup(id, text, pos, groupId, readOnly)`.
- **Effort:** S. **Recommendation: yes.**

### 6. Take a mission from the board
- **Player:** on `Campaign > Mission board`, each package gets a submenu: `Brief me` (target coordinates, TOT, the other flights and their callsigns), `Join` (the player's flight is listed with the package; the AI escort/SEAD timing is told to the player), `Leave`. The board shows "+ 2 players" on joined packages.
- **Precedent:** `plan.md` section 12 ("Players fly freely or pick a task from the F10 mission board"); `rc_players.lua:8` ("Not yet: taking a mission from the board"). Foothold `MissionCommander` accept/deny (`MISSION_ACCEPT`/`MISSION_DENY`), MOOSE `PLAYERTASKCONTROLLER:New(Name, Coalition, Type, ClientFilter)` (:120443).
- **Campaign fit:** joining does not change the AI plan (section 12). It links a player to a package for briefing and stats ("flew with Strike-3"). PLAYERTASKCONTROLLER is **not** a fit: it builds its own task list from detection, not from our planner.
- **APIs:** `missionCommands.addSubMenuForGroup`/`addCommandForGroup` (as `rc_stats` does), `OPSGROUP:GetCallsignName` (:117018) for the AI flights' callsigns, `AUFTRAG:GetOpsGroups` (:92246).
- **Effort:** M. **Recommendation: yes.** It closes a plan item.

### 7. Unique laser code per player flight
- **Player:** `Campaign > My laser code` gives the flight a free code from the side's pool (for buddy-lasing with a wingman, so two flights do not lase on the same code), shown with the front JTAC codes.
- **Precedent:** Retribution `LaserCodeRegistry` (`game/lasercodes/lasercoderegistry.py:8`), code rules (`lasercode.py:19`).
- **Effort:** S. **Recommendation: maybe** (useful only once JTACs exist).

### 8. Scripted laser designator for aircraft without a pod
- **Player:** a helicopter or jet without a targeting pod gets `Laser designator > Search`, and the script lases the nearest enemy it can see ahead.
- **Precedent:** Foothold `SelfJtac` (:95549), MOOSE `PLAYERRECCE` (only airframes in `PLAYERRECCE.CanLase`, :122734).
- **Campaign fit:** weak: it makes the JTAC and the drone less valuable and is a sensor the aircraft does not have.
- **Effort:** M. **Recommendation: no** (maybe `PLAYERRECCE` later for the Gazelle/Ka-50/OH-58D, which really can lase).

---

## C. Air support

### 9. Tanker repositioned by map mark (owner example, in depth)

**Today:** the AI commander plans `REFUELING` packages (`PlanRefueling`, `rc_commander.lua:1581`) for bases on `refuelingTargets`, one tanker plus a 2-ship escort. `rc_air` picks the station with `A.supportStation(side, anchor, task)` (`rc_air.lua:606`): rings around the base, both racetrack ends in own territory, clear of every live enemy radar SAM by its range plus `samMargin` (20 km), at least `frontStandoff` (50 km) from the front and `baseStandoff` (60 km) from enemy bases, cached 15 min. The mission is `AUFTRAG:NewTANKER(coordinate, alt, nil, heading, leg)` (`rc_air.lua:773`), on station for `desired_tanker_on_station_time` (Retribution setting, default 3600 s). Carrier tankers only do recovery (`commander.carrierTankersRecoveryOnly`).

**What the player does and sees**
- Prerequisite: idea 10 (TACAN, frequency, `Campaign > Support` list), so players know which tanker they are moving.
- Place a mark: `tanker` (moves the only tanker, or the nearest one to the mark), `tanker boom` / `tanker probe`, or `tanker Shell` (callsign). Optional heading and leg: `tanker 090 30` (racetrack heading 090, 30 NM). With no heading, the racetrack lies **parallel to the nearest front** (the station is then "a lane behind the line"), which is what players usually want.
- Reply to the group: "Shell 1-1 (KC-135, boom), TACAN 51Y, 251.0 AM: moving 42 NM to the new station, heading 090, 30 NM leg, FL220, on station in about 8 min." Coalition gets a one-liner with the player's name.
- Rejections say why: "inside SA-11 range (Maykop) by 6 NM", "too close to the front (31 km, minimum 50)", "over enemy territory", "Shell 1-1 was moved 6 min ago, next move in 4 min".
- Optional `Campaign > Support > Shell 1-1 > Altitude > FL180 / FL220 / FL260` and `Speed > 270 / 300 / 330 KIAS` (Foothold has both: `DYNAMIC_TANKER_ARCO_ALTITUDE`/`_SPEED`).
- `Campaign > Support > Shell 1-1 > Back to AI station` undoes the pin.

**Who may move it**
- A player of that coalition **in a fixed-wing aircraft** (`event.initiator` is a unit with `getPlayerName()`, group category airplane). Helicopters cannot (Foothold rule, :27859). Spectators and Game Masters (no initiator) cannot, unless their UCID is on the admin list (idea 25).
- Config `tanker.markControl = "all" | "airborne" | "off"`. Default "all" pilots in a slot (planning on the ground is the common use).

**Limits (the safety test is the one the AI already uses)**
- The new racetrack must pass the same checks as `A.supportStation`: both ends in own territory, clear of known live enemy radar SAMs by range + margin, at least `frontStandoff` from the front line, away from enemy bases, inside the theater box. Refactor: split the per-candidate test out of `A.supportStation` so the mark and the AI use one function.
- Optionally relax the front stand-off for player moves (`tanker.playerFrontStandoff`, e.g. 30 km instead of 50): players want the tanker closer than the cautious AI. Owner decision D3.
- If the mark fails, offer the nearest safe point on the line from the mark back toward the tanker's base ("Rejected; nearest safe spot is 14 NM SW, mark `tanker ok` to accept").
- Maximum move per command: 150 NM (it burns on-station time to transit).
- **Cooldown:** 10 min per tanker, 5 min per player (Foothold has none beyond "one tanker active").

**How it works with rc_air and the commander**
- The tanker stays an AI package entry in `A.active`. A move builds a new `AUFTRAG:NewTANKER` at the new station with the remaining on-station time, adds it to the same flight group (`OPSGROUP:AddMission`, `Moose_.lua:113231`; the flight group from `AUFTRAG:GetOpsGroups`, :92246), then cancels the old mission; `entry.missions` is updated so `isOver`/`release` (`rc_air.lua:1021`, :873) still see the right mission. MOOSE does not re-route a running `TANKER` orbit by itself: `FLIGHTGROUP` only updates moving orbits for `ORBIT`, `RECOVERYTANKER`, `CAP` and `AWACS` (`Moose_.lua:104157`), so the add-then-cancel swap is needed. **This swap must be tested in DCS first** (risk: the group RTBs on cancel before it takes the new mission; fallback: raw `Controller:setTask` with an `Orbit` race-track task, as Foothold does in `BuildOrbitTask`, :104664).
- The new station is **pinned** for that base (`A.pinnedStation["side|cp"] = { pos, heading, leg, alt, by, at }`, saved in `rc_state`). The next AI tanker for the same base uses the pinned station if it still passes the safety test; otherwise the AI picks its own and tells the coalition "pinned tanker station dropped: SA-6 moved in". Pins expire after `tanker.pinHours` (default 6, one turn).
- The planner is unchanged: it still decides **whether** and **when** a tanker flies; players only decide **where**. That keeps the section 12 rule.
- HAVCAP: the package's escort fighters fly `havcapStation(station)` (`rc_air.lua:728`), a CAP racetrack between the station and the threat. When the tanker moves, the escort's CAP mission moves the same way.

**When the tanker dies**
- It is a real squadron loss (section 12 "same airframe pool"). The package ends; `release` frees the escort; `requestPlan` lets the commander replan as now.
- If it died **on a pinned station**, the pin is cleared and that station rests 30 min (the same idea as `A.capRest` for BARCAPs, `rc_air.lua:1068`). The coalition is told who set the pin. That makes "drag the tanker to the front and get it killed" costly and visible.
- Stats: the player who moved it gets "tanker lost on your station" in their campaign stats (no budget effect).

**Multiplayer and abuse**
- Two players fighting over the tanker: the per-tanker cooldown and the coalition announcement settle it. `Back to AI station` has the same cooldown.
- Enemy players cannot see or move it: coalition marks only, coalition-only replies.
- Red gets the same feature for its tankers.
- Optional coalition-only drawing of the tanker *station* (racetrack line + label). A station is not a unit, but it shows an AI aircraft's position to its own side; owner decision D4.

**APIs (verified)**
- Marks: idea 1. Station test: our `supportThreats`/`A.supportStation` (`rc_air.lua:575`, :606). Missions: `AUFTRAG:NewTANKER(Coordinate, Altitude, Speed, Heading, Leg, RefuelSystem)` (`Moose_.lua:90614`), `AUFTRAG:SetDuration`, `AUFTRAG:SetTACAN` (:91770), `AUFTRAG:SetRadio` (:91764), `OPSGROUP:AddMission` (:113231), `AUFTRAG:GetOpsGroups` (:92246), `AUFTRAG:onafterCancel` (:92503). Text: `COORDINATE:ToStringBRA` (:19510), `ToStringMGRS` (:19637).
- **Effort:** M. **Recommendation: yes** (with idea 10 first).

### 10. Support list: tanker and AEW&C TACAN, radio, station, time left
- **Player:** `Campaign > Support` shows, for the side: `Shell 1-1 KC-135 (boom) TACAN 51Y SHL, 251.000 AM, station 214/45 NM from Senaki, FL220, 300 KIAS, 38 min left` and the same for AEW&C (callsign, frequency, station) and recovery tankers. Optional message to the coalition when a tanker comes on station or has 10 min left.
- **Precedent:** Foothold radio settings per tanker (`BattleCommander:getTankerRadioSettings` :13682, `formatTankerRadioInfo` :13687, `ActivateTankerBeacon` :106513, `DYNAMIC_TANKER_ARCO_INFO`), proximity message when a player approaches (`startArcoProximityWatch` :104639). Retribution TACAN allocation (`flightgroupconfigurator.py:309`).
- **Campaign fit:** the tankers already exist; this only makes them findable. TACAN and frequency per squadron from a config pool (Y band, A/A), kept the same across restarts so pilots can put them in their kneeboard.
- **APIs:** per squadron: `COHORT:AddTacanChannel(ChannelMin, ChannelMax)` (:100002, fetched per asset by `COHORT:FetchTacan` :100017), `COHORT:SetRadio(Frequency, Modulation)` (:99805), `COHORT:SetCallsign` (:99876) (`SQUADRON` inherits `COHORT`); or per mission `AUFTRAG:SetTACAN(Channel, Morse, UnitName, Band)` (:91770) and `AUFTRAG:SetRadio` (:91764). Reading back: `OPSGROUP:GetTACAN` (:116851), `GetRadio` (:116933), `GetCallsignName` (:117018).
- **Effort:** S. **Recommendation: yes, first.** Without it no tanker idea is usable.

### 11. Request a tanker when none is up
- **Player:** `Campaign > Support > Request tanker near <base>`. If no tanker of the side is airborne or waiting, the base goes onto the commander's `refuelingTargets` and a replan is asked (`RC.commander.requestPlan`). Reply: "Request passed to the commander; Shell 1-1 launches in about 12 min" or "No tanker squadron free".
- **Precedent:** Foothold `dynamicarco` / `dynamictexaco` shop items, spawned at a chosen friendly zone with heading and leg menus (`MA_Setup_Sinai_extended.lua:2127`, :2194; `spawnArcoAt` :106601).
- **Campaign fit:** the AI still plans the package from its own squadrons; nothing is free. Cooldown 30 min per side; only with at least one player of the side in a slot.
- **Effort:** S-M. **Recommendation: maybe.** In most campaigns the AI already keeps a tanker up; this helps quiet hours on a small server.

### 12. Move AEW&C by mark
- Same mechanics as idea 9 for AEW&C.
- **Campaign fit:** poor. The AEW&C position drives MANTIS and the AI's own picture (`rc_iads`), and the forward AEW&C already obeys the owner's "within 100 NM of the front, escorted" rule (`air.support.awacs.maxFrontNm`). Players moving it would change the AI air war.
- **Effort:** S once 9 exists. **Recommendation: no** (maybe "rear only").

### 13. Request CAP over a base or escort for a player package
- **Player:** `Campaign > Support > Request CAP over <base>`; the base is added to the commander's `barcapsNeeded` for the next replan.
- **Precedent:** Foothold `dynamiccap` shop item (:2060) and CAP mark control `caphere1`/`caphere2` (`DYNAMIC_CAP_MARKER_HELP`).
- **Campaign fit:** it bends the "AI plans as if no players exist" rule, and the scaling code already sizes the AI air war by player count. Request only; the commander may refuse when no fighters are free.
- **Effort:** S. **Recommendation: maybe.**

### 14. Bogey dope and picture from the side's own sensors
- **Player:** `Campaign > Picture > Bogey dope` gives BRAA from the player to the nearest hostile aircraft that the side's AEW&C or EWR actually detects; `Picture` lists up to 5 groups by bullseye. Text, per group.
- **Precedent:** Foothold EWRS (`EWRS.lua`, `EWRS_REQUEST_BOGEY_DOPE`, `EWRS_REQUEST_PICTURE`), MOOSE `AWACS` (:93823; needs an AIRWING of its own and SRS, too heavy here), MOOSE `INTEL:New` (:106279).
- **Campaign fit:** good: it uses the side's real detection (fog of war), and losing the AEW&C or the EWRs takes it away. A reason to protect the AEW&C.
- **APIs:** `Controller:getDetectedTargets(Controller.Detection.RADAR, ...)` on the side's EWR and AEW&C units, `COORDINATE:ToStringBRAANATO` (:19517), `coalition.getMainRefPoint` (bullseye).
- **Effort:** M. **Recommendation: yes** (bogey dope first; picture optional). Many servers run SRS/LotATC; config switch to turn it off.

### 15. Carrier info and "turn into the wind"
- **Player:** `Campaign > Carrier` shows TACAN, ICLS, BRC, wind over the deck, time left on the recovery leg (`rc_naval` sails recovery legs into the wind). Optional `Request recovery leg now` with a cooldown.
- **Precedent:** Foothold `DYNAMIC_CARRIER_INFO`, carrier navigation and `tarawahere` marks.
- **Effort:** S (info), M (request). **Recommendation: maybe** (info yes if there is a carrier in the campaign; navigation by mark no).

---

## D. Intel

### 16. Front report
- **Player:** `Campaign > Fronts > <front>`: the FLOT as three MGRS points (left, middle, right), our and their edge, stance both sides (theirs as "pushing / holding / falling back" from line movement, not their stance setting), our groups and losses since the last cycle, artillery and ammo at the front base, JTAC there.
- **Precedent:** `P.status` already has one line per front; Foothold `MENU_INTEL_ZONE_STATUS` (:39914).
- **Campaign fit:** the front line is drawn for everyone, so its coordinates leak nothing. Enemy unit counts stay out (only "strength %", as today).
- **Effort:** S. **Recommendation: yes.**

### 17. Recon by overflight
- **Player:** fly within a few km and below a few thousand feet of an enemy site (motorpool, roadblock, FOB, SAM site) or use a recon pod; the coalition gets a text report "Recon by <player>: motorpool 12 km N of Gudauta, 6 T-72, 4 trucks, seen 14:32". Option: a coalition-only mark "last seen 14:32" that expires after 30 min (D1).
- **Precedent:** Foothold recon missions (`SYRIA_DYNAMIC_RECON_*`) and satellite intel (`intel` shop item, `MA_Setup_Sinai_extended.lua:3291`, `startZoneIntel`). MOOSE `PLAYERRECCE` (:122757).
- **Campaign fit:** strong with pillar 3: the AI hides FOBs, motorpools and roadblocks dynamically, so finding them is real work. Feeds idea 18.
- **APIs:** `land.isVisible`, `Unit:getPoint`, our emplacement list (`rc_ground.lua:1835`).
- **Effort:** M. **Recommendation: yes**, text-only first.

### 18. Enemy convoys spotted
- **Player:** `Campaign > Intel > Convoys` lists enemy convoys a friendly sensor has seen in the last 20 min (JTAC, recon, AEW&C for helicopters): road, direction, last position, time.
- **Precedent:** Foothold JTAC messages `JTAC_ENEMY_CONVOY_MOVING_OUT_FROM` / `_ARRIVING_AT` (localization :1461).
- **Campaign fit:** pillar 2 (cutting supply has real effects). Fog of war kept: only what was seen, and the report ages.
- **Effort:** M. **Recommendation: maybe** (after 2 and 17).

### 19. Known SAM threats near me
- **Player:** `Campaign > Intel > Threats` lists enemy SAM sites the side *knows about* within 60 NM: type, range, BRA, "last active 14:20".
- **Campaign fit:** only sites that fired, were seen by recon/JTAC, or whose radar was seen by our EWRs. Retribution shows all enemy TGOs on its map, but our plan does not (section 12), so "known" has to mean seen.
- **Effort:** M. **Recommendation: maybe.**

---

## E. Logistics

### 20. CTLD supply crates that feed the campaign stock
- **Player:** a new CTLD crate type "Fuel" / "Ammo" loaded at a base with stock and dropped at a friendly FOB or a base low on supply adds to its stock (`RC.logistics`). `Campaign > Supply` shows "players delivered 6 t to Senaki today".
- **Precedent:** Foothold zone supplies (`LOGISTICS_*`, overview text at localization :1633), MOOSE `CTLD:AddCratesCargoNoMove`.
- **Campaign fit:** pillar 2 in its purest form: helicopter players keep a cut-off FOB alive. Not free: the crate's tonnes leave the origin base's stock.
- **APIs:** the CTLD `CratesDropped` event (`Moose_.lua:76143`) next to the `OnAfterCratesBuild` hook already used in `rc_ctld.lua:133`; `RC.logistics.stockOf`/`consume`.
- **Effort:** M. **Recommendation: yes.**

### 21. CSAR: rescued pilots go back to their squadron
- **Player:** a shot-down pilot (player or AI) leaves a beacon; a helicopter picks them up and lands at a friendly base. The squadron gets the pilot back (Retribution counts pilots per squadron, `rc_state.lua:105`).
- **Precedent:** MOOSE `CSAR:New(Coalition, Template, Alias)` (:86620, save/load :88389/:88473); Foothold CSAR (`AllowedCsar`, `Foothold Config.lua:2008`).
- **Campaign fit:** good (economy: pilots are a limit). Needs a pilot template group in the .miz (converter change).
- **Effort:** M. **Recommendation: maybe.**

### 22. Nearest load zone and what can be carried
- **Player:** `Campaign > Logistics > Nearest load zone` (BRA), list of crates and troops and their weights.
- **Precedent:** Foothold `LOGISTICS_LIST_SUPPLY_ZONES`, `LOGISTICS_MARK_ZONE`. MOOSE CTLD has its own menu for loading but not "where".
- **Effort:** S. **Recommendation: maybe.**

---

## F. Comms and navigation

### 23. Base info
- **Player:** `Campaign > Bases > <base>`: owner, runway state (cratered by OCA or open), wind and QNH, its frequencies, aircraft and weapons in stock (the DCS warehouse is already kept in step: `A.stockDcsWarehouse`, `rc_air.lua:1435`), FOB helipad frequency (`ground.fobPads.frequency`, `rc_config.lua:348`), whether a capture is in progress.
- **Precedent:** Foothold zone status; MOOSE `ATIS:New` (:74554; SRS, not needed for text).
- **APIs:** `atmosphere.getWind`, `atmosphere.getTemperatureAndPressure`, `Airbase:getWarehouse`.
- **Effort:** S. **Recommendation: yes.**

### 24. Nearest friendly field, FARP or FOB
- **Player:** `Campaign > Nearest friendly base` gives BRA and type to the three nearest landing places, for helicopters and diverts.
- **Effort:** S. **Recommendation: yes.**

---

## G. Admin and server

### 25. Admin mark commands
- **Admin (UCID list in config):** marks `rc save`, `rc replan blue`, `rc capture <base> <side>` (existing `RC.test.capture`, `rc_players.lua:132`), `rc jtac off`, `rc status` (to the admin's group).
- **Precedent:** Foothold admin marks (`debug`, `adminbuy`, `spawn`, `upgradeallblue`, :28254-28431), `Zeus.lua` (:85-105).
- **Campaign fit:** replaces the `Campaign test` menu (`config.test.menu`) on live servers, where it must not be visible to everyone.
- **Effort:** S. **Recommendation: maybe.**

### 26. Restart countdown and welcome message
- **Player:** messages at 60, 30, 10 and 5 minutes before the mission reset (`config.restart.hours` exists; `P.status` already shows the time) and "state saved, the campaign continues". On entering a slot: campaign name, turn, side's main effort, "F10 > Campaign for status".
- **Precedent:** Foothold `WelcomeMessage.lua`.
- **Effort:** S. **Recommendation: yes.**

### 27. Foothold-style shop with credits
- Buying AI flights, upgrades and units with player credits (Foothold `registerShopItem`, 40+ items, `MA_Setup_Sinai_extended.lua:2060-3782`).
- **Campaign fit:** none. The side's budget belongs to the AI commander (Retribution economy), and player stats are score only (owner decision in `rc_stats.lua:11`).
- **Recommendation: no.**

---

## H. Second round (after the Foothold buy menu)

Ideas 28-40 are new, and Foothold's shop has most of them. Ideas from the first round that are still open are repeated at the end of the table so one list can be approved. The rules of section 0.1 still apply.

| # | Idea | What it does | Effort | Rec. |
|---|---|---|---|---|
| 28 | Request CAP (Foothold `dynamiccap`) | Two fighters from the faction start over a chosen base on Orbit / Hot hhh / leg, like the F10 tankers. Move, altitude and send home from F10. Independent of the commander's CAP | S-M | yes |
| 29 | Request CAS (`dynamiccas`) | Two attack aircraft from the nearest base 25 NM or more from a chosen front. They attack what is on that front, then go home | M | yes |
| 30 | Request SEAD (`dynamicsead`) | A SEAD pair against an enemy base's SAMs, "push now" or "push on command" (Foothold) | M | maybe |
| 31 | TALD decoys (`dynamicdecoy`) | Decoys launched at an enemy base to light up its SAMs before a strike | S-M | maybe |
| 32 | Cruise missile strike (`cruisemsl`) | A ship or bomber fires at an enemy base's most valuable target. Budget cost only | M | maybe |
| 33 | F10 AEW&C | As the F10 tankers, an AEW&C started in the air over a base, with its own frequency | S | yes |
| 34 | Tanker "you are near" message (Foothold's proximity watch) | A player who comes within 5 NM of a tanker gets its TACAN, frequency and altitude once | S | yes |
| 35 | Deploy from base stock (`armor`, `artillery`, `recon`, `airdef`) | Players send real units from a base's Retribution stock to its front (not free units). Counts in the ground war | M | maybe |
| 36 | Emergency resupply (`supplies2`) | Moves fuel and ammo from the side's best-stocked base to one at the front. It costs budget and uses the logistics model | S-M | maybe |
| 37 | Intel on an enemy base (`intel`) | The base's units are listed (text) for 10 min. **Needs a decision:** fog of war (pillar 5) | S | ask |
| 38 | Player credits and ranks (Foothold economy) | Players earn credits from kills, captures and CTLD, and pay for Request support with them instead of "free" or the side's budget. Ranks unlock items | L | ask |
| 39 | Smoke on a map mark | `smoke red` in a coalition mark puts smoke there, as Foothold's admin smoke. For CTLD drops and meeting points | S | yes |
| 40 | JTAC "lase for me" | `jtac lase <code>` in a mark: the nearest JTAC lases the nearest enemy unit to the mark, on that code | S | yes |
| 5 | Strike target briefs | MGRS, LL and elevation for a strike target | S | yes |
| 14 | Bogey dope / picture | From the side's own AEW&C and EWR | M | yes |
| 16 | Front report | FLOT coordinates and trend | S | yes |
| 23 | Base info | Runway, wind, QNH, stock, frequencies | S | yes |
| 24 | Nearest friendly field, FARP or FOB | | S | yes |
| 26 | Restart countdown and welcome message | | S | yes |
| 6 | Take a mission from the board | | M | yes |
| 17 | Recon by overflight | Text report | M | yes |
| 20 | CTLD crates that feed the campaign stock | | M | yes |
| 21 | CSAR | Rescued pilots go back to their squadron | M | maybe |

**Suggested order if approved:** 34, 33, 28, 39, 40, then 26, 23, 24, 16, then 29, 14, 20.

**Decisions these need:**
- **D5:** idea 37 (intel lists enemy units).
- **D6:** idea 38 (credits instead of free/budget).
- **D7:** are F10-requested AI flights (28-31) charged to a real squadron's aircraft, or free like the F10 tankers?

## Owner decisions these ideas need

- **D1 Fog of war for reports:** JTAC, recon and convoy reports as text only (default), or also coalition-only F10 marks on seen enemy units that expire? Pillar 5 says the script never draws units.
- **D2 JTAC cost:** free, or a small budget cost per replacement after it is shot down (default: small cost plus a 40 min cooldown)?
- **D3 Tanker stand-off for player moves:** same 50 km from the front as the AI, or closer (30 km)?
- **D4 Own-side tanker station drawing:** draw the pinned racetrack for its coalition, or text only?

---

## Summary (approve by number)

| # | Idea | Group | Effort | Rec. |
|---|---|---|---|---|
| 1 | Map-mark command dispatcher (foundation for 3, 4, 9, 25) | Foundation | S | yes |
| 2 | **JTAC over each front** (drone or ground, auto-lase, codes, smoke, 9-line, killable) | Targeting | M-L | yes |
| 3 | Smoke / illumination on the enemy line or a mark (by our artillery) | Targeting | S | yes |
| 4 | Artillery fire mission on a mark | Targeting | S-M | maybe |
| 5 | Strike target briefs (MGRS, LL, elevation, pin) | Targeting | S | yes |
| 6 | Take a mission from the board (brief, join) | Targeting | M | yes |
| 7 | Unique laser code per player flight | Targeting | S | maybe |
| 8 | Scripted laser designator without a pod | Targeting | M | no |
| 9 | **Tanker moved by map mark** (safety test, pin, cooldown, swap) | Air support | M | yes |
| 10 | Support list: tanker/AEW&C TACAN, radio, station, time left | Air support | S | yes, first |
| 11 | Request a tanker when none is up | Air support | S-M | maybe |
| 12 | Move AEW&C by mark | Air support | S | no |
| 13 | Request CAP over a base | Air support | S | maybe |
| 14 | Bogey dope / picture from own AEW&C and EWR | Air support | M | yes |
| 15 | Carrier info (and recovery leg on request) | Air support | S-M | maybe |
| 16 | Front report (FLOT coordinates, trend) | Intel | S | yes |
| 17 | Recon by overflight (text report) | Intel | M | yes |
| 18 | Enemy convoys spotted | Intel | M | maybe |
| 19 | Known SAM threats near me | Intel | M | maybe |
| 20 | CTLD fuel/ammo crates that feed campaign stock | Logistics | M | yes |
| 21 | CSAR: rescued pilots return to squadrons | Logistics | M | maybe |
| 22 | Nearest load zone and cargo list | Logistics | S | maybe |
| 23 | Base info (runway, wind, QNH, stock, frequencies) | Comms/nav | S | yes |
| 24 | Nearest friendly field / FARP / FOB | Comms/nav | S | yes |
| 25 | Admin mark commands | Admin | S | maybe |
| 26 | Restart countdown and welcome message | Admin | S | yes |
| 27 | Foothold credit shop | Admin | L | no |

Suggested order if approved: 10, 1, 9, 2, then the S items (3, 5, 16, 23, 24, 26), then 6, 14, 17, 20.
