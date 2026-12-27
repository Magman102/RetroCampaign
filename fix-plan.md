# FIX PLAN: bugs from the Dec 1 review, then the unbuilt parts of plan.md

**Date:** 2026-12-01
**Baseline:** `main` at `81bfed0` (runtime 0.5.1 plus the loadout-date commit).
**Branch:** `fix/bugs-and-plan-gaps`. Nothing is pushed to `main`; the owner merges the pull request.
**Inputs:** `plan.md`, `plan-next.md`, `docs/retribution-notes.md`, the Dec 1 review notes, `Moose_.lua` in this repo, Retribution `dev` (github.com/dcs-retribution/dcs-retribution).

Every finding below was checked again against the code at `81bfed0` before it went in this file.
Every fix is verified by the stubbed suite (`runtime/tests/run_tests.py`) and, where it can be,
a new scenario. **None of it is tested in DCS** until the owner runs it; each section says what a
DCS check should look for.

Standing rules kept: real APIs only (MOOSE checked in `Moose_.lua`, Retribution in its source),
Lua 5.1, no MIST, `pcall` and an `[RC]` line around raw calls, no code from Foothold or Pretense,
test runs on at most 3 campaigns (the 3 data files in `out/`).

---

## Part A. Bugs, by severity

Status after re-check: **10 of the 11 review findings still stand. #10 (payloads and
restrict_weapons_by_date) was fixed by `cb6f9a1`** and is dropped. Five smaller bugs from the
same review were confirmed and are added as A12 to A16.

### A1. A capture wipes unrelated ground groups and resets every front (critical)
- **Where:** `rc_ground.lua` `G.captureBase` calls `G.deploy()`, which calls `despawnAll(true)`
  (line 314) and resets `G.push` for all fronts (line 1295).
- **What goes wrong:** `despawnAll` keeps only convoys, emplacements, repair and withdrawing groups.
  Air-assault troops (`assault`), helicopter-dropped infantry (`infantry`), interceptors (`intercept`),
  artillery and every line group on fronts far from the captured base are destroyed, then the
  whole line is spawned again from the pools. Vehicles killed since the last refill come back
  (the "Tunguska respawns" problem the front-cycle change fixed, brought back by every capture).
- **Fix:** a capture redeploys only the fronts that changed. New `G.redeployFronts(changed)`:
  despawn line, artillery and roadblock groups whose `cp` or `enemy` is a changed base; keep
  everything else and its push state; deploy lines, support and emplacements for the new fronts
  only. `G.deploy()` stays the full deploy for mission start.
- **Verify:** new scenario `capturekeep`: an air-assault group, an infantry group and a line group
  on another front exist before a capture and are still there after it, with their push state;
  the captured base's new fronts get lines. Existing `capture` and `ground` scenarios pass.
- **DCS check:** capture a base by the test menu while a far front fights; units there do not
  blink out.

### A2. A normal delivery destroys stock above the storage cap (high)
- **Where:** `rc_logistics.lua` `L.deliver` (line 114).
- **What goes wrong:** `min(max(cap, 0), stock + amount)` clamps the stock to the cap, so a base
  holding a bought surplus (kept above the cap by an `uncapped` delivery) loses it all at the next
  ordinary delivery of any size.
- **Fix:** a capped delivery never lowers stock: `new = min(stock + amount, max(cap, stock))`.
- **Verify:** unit check in the `logistics` scenario: stock 150 with cap 100, deliver 5, stock
  stays 150; stock 50, deliver 80, stock 100.

### A3. A helicopter airlift changes MOOSE defaults for every later mission (high)
- **Where:** `rc_air.lua` line 3123 calls `AUFTRAG:NewLANDATCOORDINATE`. In `Moose_.lua` line
  90514-90515 that constructor calls `self:SetMissionSpeed(...)` / `self:SetMissionAltitude(...)`
  on `self`, which is the `AUFTRAG` class, not the new mission.
- **What goes wrong:** every later mission that does not set its own speed or altitude inherits
  150 kn / 1000 ft through the class (intercepts, escorts, CAS...).
- **Fix:** after the call, set the speed and altitude on the mission itself and `rawset` the two
  class fields back to nil (`clearClassLeaks`, beside `clearSharedEnroute`). Also cleared before
  every mission build, in case another script trips the same constructor.
- **Verify:** `helilift` scenario: after an airlift, `rawget(AUFTRAG, "missionSpeed")` and
  `missionAltitude` are nil and the airlift mission carries its own values. The stub's
  `NewLANDATCOORDINATE` is changed to behave like MOOSE (it writes to `self`).
- **DCS check:** after the first helicopter airlift, an intercept flies at its normal speed.

### A4. Aircraft shot down on the way home are never taken off their squadron (high)
- **Where:** `rc_air.lua` `release()` (line 1225) clears `A.groupSquadron` as soon as MOOSE calls
  the mission over, which is when the flight turns for home.
- **What goes wrong:** a flight shot down on RTB is not found by `A.unitLost`, so `sq.owned` never
  drops. Squadrons never run out.
- **Fix:** `release()` keeps the group's squadron link while the group still exists in DCS
  (`A.homebound`). The link goes when the group is gone (landed and returned by MOOSE) or when its
  unit lands (`S_EVENT_LAND`, so a despawn after landing that DCS reports as `UNIT_LOST` is not
  booked as a loss).
- **Verify:** new check in `air`/`growth` scenarios: a released group's unit dies, `sq.owned`
  drops by one; a unit that landed and is then removed does not.
- **DCS check:** shoot down a flight that is heading home; the squadron count drops (F10 status).

### A5. Any map object near a target building kills it; dead buildings stand again after a restart (medium)
- **Where:** `rc_state.lua` `S.markSceneryDead` (line 276), `S.snapshot`/`S.restore`.
- **What goes wrong:** a tree or house dying within 60 m of a target building marks the building
  dead. After a restart the building is dead in the state but intact in DCS (DCS restores scenery
  at every mission load), so players see and bomb it again.
- **Fix (done):** Retribution knows a scenery target as "the map object under its trigger zone"
  (`MapObjectIsDead` on that zone). The converter now writes that zone (16 ft, as Retribution)
  and trigger per target, calling `RC.sceneryZoneDead(<id>)`, plus a trigger on flag
  `RC_SC_<id>` that runs Retribution's `SceneryDestructionZone` 100 %; `meta.sceneryTriggers`
  tells the runtime, which then marks targets from the trigger only and raises the flag at start
  for every dead target. Without the triggers (old missions) and for the player stats, a dying
  object counts only if the target's zone point is within its own size (larger half-extent of
  `getDesc().box` + 5 m, at least 10 m; 15 m with no box). No `OBJECT ID` export was needed.
  Ruins after a restart need a reconversion; old missions keep the tighter matching.
- **Verify (done):** stub `fixes`: a tree 30 m and a hut 25 m away do not kill a target, its own
  building does; with triggers only the trigger marks it, and the start raises the flags.
  Converter test `test_scenery_targets_get_dead_and_ruin_triggers`.
- **DCS check:** destroy a target building, restart; it is still a ruin.

### A6. A SAM keeps its full threat range until its last vehicle dies (medium)
- **Where:** `rc_commander.lua` lines 370, 459, 2311, 2337, 2979 (and `rc_air` 656/706, `rc_gci`
  418, `rc_draw` 901) read the conversion-time `objective.src.threatRange`.
- **What goes wrong:** a site with its radar and launchers dead still blocks routes and draws
  DEAD packages at full range until the last truck dies.
- **Fix:** `S.threatRange(objective)` / `S.radarThreatRange` / `S.detectionRange`: computed from
  living units as Retribution's `TheaterGroup.max_threat_range` does (launcher needs a living
  paired track radar; TELARs on their own; others by their own range). The radar roles were
  already in the data (`rules.airDefense`, from `radar_db.py`), so no reconversion. Data without
  them falls back to: a range over 8 km needs a living unit with a detection range. Cached per
  group, invalidated on a death or a repair. **Done**; at start the live ranges equal the
  converter's on all three test campaigns.
- **Verify:** new check in `iads`: kill a site's radars, its threat range drops to its gun/IR
  range; DEAD/route blockers use the new number.

### A7. Campaign settings are copied raw into Retribution's Settings (medium)
- **Where:** `converter/generate.py` lines 242-248.
- **What goes wrong:** durations given in minutes stay ints and are read as seconds downstream
  (`desired_barcap_mission_duration: 45` becomes 45 s); enum settings stay strings; the plugins
  dict replaces Retribution's instead of merging; generator keys (`no_carrier`, `no_lha`,
  `no_player_navy`, `no_enemy_navy`, `squadron_start_full`) and mod keys (`f9f_panther`, ...) are
  "not a Settings field" and dropped.
- **Fix:** apply campaign settings exactly as the new-game wizard does
  (`Settings.deserialize_state_dict` and the plugins merge from `QNewGameSettings`); generator and
  mod keys from the campaign are switched on as `QGeneratorSettings.update_settings` does, and the
  command line can only add to them.
- **Verify:** converter unit test with a fake campaign dict (int minutes -> timedelta, enum string
  -> member, plugins merged, generator and mod keys picked up).

### A8. About one rescue in four is booked as a killed pilot (medium)
- **Where:** `rc_csar.lua` `C.check` (line 383).
- **What goes wrong:** MOOSE CSAR destroys the downed pilot's group at pickup and fires `Boarded`
  5 s later (`Moose_.lua` 87366-87372). A check in that gap finds the group gone and settles the
  pilot as killed.
- **Fix:** a missing group is first looked up in the side's MOOSE `inTransitGroups`; if it is not
  there it gets a grace period (`csar.goneGraceSeconds`, 15 s) before it is settled killed.
- **Verify:** `csar` scenario: the group goes, the check runs, then `Boarded` comes; the pilot is
  rescued, not killed.

### A9. The strong battle-impact rules apply to blue only (medium)
- **Where:** `rc_ground.lua` `G.battleDelta` (line 3717).
- **What goes wrong:** owner decision D6 says each side is judged by its own stance. Only the
  RETREAT and passive-cap rules were mirrored; red's BREAKTHROUGH win, red's aggressive-but-losing
  rule and the ratio rules use blue's stance only.
- **Fix:** with `fixes.battleImpactOwnStance`, after the "no units" and RETREAT checks the change
  is the mean of Retribution's verdict from each side's own view: `(f(A,B) - f(B,A)) / 2`. It is
  symmetric (swapping the sides flips the sign) and equals Retribution's rule when both sides hold
  the same stance and losses favour one side. With the fix off it is Retribution's rule as before.
- **Verify:** `momentum` scenario plus a table check: `battleDelta(a,b) == -battleDelta(b,a)`
  for every stance pair; red BREAKTHROUGH winning 4:1 moves the front as far as blue's would.

### A10. (dropped) Payloads ignore restrict_weapons_by_date
Fixed by `cb6f9a1` (Retribution's `Loadout.degrade_for_date` per faction).

### A11. A recalled convoy's load goes to the enemy if its source base fell (medium)
- **Where:** `rc_ground.lua` lines 3539-3554 (timeout and stuck recalls).
- **Fix:** the load goes back only to a source still held by the convoy's side; otherwise to the
  nearest connected base the side holds; otherwise it is lost (logged).
- **Verify:** `logistics` scenario: capture the source while a convoy is out, force the recall;
  the enemy base's stock does not change.

### A12. An early-warning radar that comes back into the network stays dark (low)
- **Where:** `rc_iads.lua` lines 253-265: emission and alarm state are set only when a site leaves
  the network, never when it is linked again.
- **Fix:** going back to "linked" turns emission on and the alarm state to RED before MANTIS takes
  the site again.
- **Verify:** `iads` scenario: dark -> linked -> emission on (stub records it).

### A13. Procurement balance can be NaN (low)
- **Where:** `rc_procurement.lua` lines 75-78: `auto_procurement_balance` 0 or 100 with one value
  at zero gives 0/0.
- **Fix:** guard the denominator; return `air` when it is zero.
- **Verify:** unit check in `economy`.

### A14. A planning slice that errors stops all later planning (low)
- **Where:** `rc_main.lua` lines 256-275: an error in `stepPlan` is logged by `D.every`, the slice
  timer runs again, errors again, and `job` is never cleared, so no side plans again.
- **Fix:** the slice body runs in `pcall`; on an error the job is dropped, `slicing` cleared, the
  error logged once, and the side asks for a new plan.
- **Verify:** new scenario check: a forced error in one slice; the next pass plans.

### A15. Doctrine settings that the neutral profile leaves nil are lost (low)
- **Where:** `rc_personality.lua` `merged()` (line 360) walks only the neutral profile's keys, so
  `reserveShare` (nil there) never reaches a doctrine that sets it.
- **Fix:** copy the profile's own keys too.
- **Verify:** unit check: a profile with `reserveShare = 0.4` keeps it.

### A16. A refused save can be rotated away (low)
- **Where:** `rc_persist.lua` `P.load`: a save refused for a newer format is kept only as `.1`,
  which the backup rotation overwrites after `backups` cycles.
- **Fix:** a refused save (other than "from an earlier conversion") is also copied once to
  `<name>_state.refused.lua`, which rotation never touches.
- **Verify:** `foreign` scenario: the refused copy exists after three backup cycles.

---

## Part B. The unbuilt parts of plan.md, in build order

Order: what the owner already settled and needs no DCS numbers first; what needs an owner
decision or DCS measurements last. Items marked **(ask)** wait for the owner's answer before
anything is built (owner rule: design choices that change gameplay and are not settled by
`plan.md`, and the player/server-hook part).

### B1. PlanAntiShipping (plan 8.2; Retribution `InterdictReinforcements`)
- **Now possible:** `rc_shipping` (0.5) sails real cargo convoys on shipping lanes.
- **Build:** in `rc_commander.lua`, inside `InterdictReinforcements` after convoy interdiction:
  for each enemy cargo convoy at sea, `PlanAntiShipping`: preconditions (target in the enemy
  shipping list, target-area check), effects (remove it), flights `ANTISHIP` (flight size) plus a
  2-ship air-to-air `ESCORT`, as `game/commander/tasks/primitive/antishipping.py`.
  `rc_air` flies it like `ANTISHIP` against a moving group (target = the convoy's lead ship).
- **Verify:** `shipping` scenario: an enemy convoy at sea draws an ANTISHIP package; a sunk or
  delivered convoy cancels it.
- **Built** (`9ec7e9d`): `rc_shipping.convoysOf`, `PlanAntiShipping` in `rc_commander` (gated by
  `fixes.convoyInterdiction`), `AUFTRAG:NewANTISHIP` in `rc_air`; a convoy that is gone cancels
  the package like any dead target. Stub `shipping`.

### B2. AbortNonViableMissions (plan 11)
- **Build:** in `rc_air.tick`, a queued or flying package is cancelled when its base runs out of
  fuel before launch, or its route becomes blocked by a live SAM that was not there when it was
  planned (uses `C.routeBlockers` with A6's live ranges). Target-dead cancel stays.
- **Verify:** `airmix` scenario: a SAM appears on the route of a queued strike; it is cancelled
  and logged.
- **Built** (`6883ecb`) for packages not yet launched: every `air.abortCheckSeconds` (60) each
  queued flight's base is checked with `L.canFly` and the planned route against live enemy SAMs,
  EWRs and ships that were not blockers when it was planned. A package already in the air flies
  on (target-dead cancel still applies). New stub `abort`.

### B3. Bridges and depots as commander targets (plan 10.4, plan-next Phase 5 item 2)
- **Build:** `rc_commander.lua`: a STRIKE on the bridge (scenery target or the bridge point of a
  route in `S.cutRoutes` data) of the road an enemy front base depends on, ranked by how many
  convoys used it; ammo/fuel depots ranked by how much they feed the front (stock sent through
  them). Runs as part of `AttackBuildings` ordering, so Retribution's order is kept.
- **Verify:** `logistics` scenario: an enemy front base fed over one bridge; a strike on that
  bridge is planned; cutting it changes the convoy route (B4).
- **Depots built** (`f9b1b36`): the tonnes each supply site loads into convoys are counted
  (`S.siteFed`, saved), and `AttackBuildings` and the capture-base ammo strikes order targets fed
  first, stable otherwise, so Retribution's order holds between equals. Stub `logistics`.
- **Bridges not built:** the converted road routes are coarse straight segments (Syria North
  averages 49 km per segment), so no route has a bridge point to strike. Needs the converter to
  export real road geometry with the bridges on it first.

### B4. Route graph (`rc_graph`, plan 10.1)
- **Build:** a graph of bases over the campaign's routes (roads, shipping lanes), edge cost =
  route length, cut edges from `S.cutRoutes` removed; Dijkstra for the cheapest path; cached and
  rebuilt when a route is cut or repaired or a base changes hands. Used by convoy sources
  (`G.convoySource`, `pathRoute`) and the SAM re-site. `land.findPathOnRoads` is not called at run
  time (DCS road pathing still drives the vehicles). Rail stays out (B10).
- **Verify:** new scenario `graph`: a cut bridge makes the convoy take the other road; no road
  left means no convoy and a supply flight instead.
- **Built** (`9b95489`): `rc_graph.lua` (adjacency over `network.routes`, rebuilt when a route is
  cut or repaired or a base changes hands, Dijkstra). `L.path` uses it; `L.convoyPath` caps a
  detour at `logistics.detourFactor` (2.5) times the straight distance; the SAM re-site ranks
  donors by road cost. New stub `graph`.

### B5. Weapon stocks at airbases (plan 10.2/10.5, plan Q4 = yes)
- **Build:** only for missions converted with `--munitions limited`. A table (new
  `docs/mapping-tables.md` section and `converter/data/weapon_classes.json`) turns a base's abstract
  ammo tonnes into DCS weapon counts by class; the runtime writes them to the DCS warehouse
  (`Warehouse.setItem`, `pcall`) every economy tick; a weapon at zero is gone from player loadouts
  (DCS does that) and AI payloads that need it fall back to the squadron's next payload.
- **Verify:** stubbed warehouse records the counts; an AI payload with a missing weapon falls back.
- **DCS check:** a player at a base low on ammo sees fewer weapons in the rearm menu.
- **Not built:** `Warehouse.setItem` needs each weapon's DCS item name or wsType, and neither the
  converter nor Retribution's data has them for every weapon. A one-time dump from DCS (the
  warehouse item list of one airbase) would give the table; then this can be built.

### B6. Debug output behind `RC.config.debug`, release defaults (plan rule 8, Phase 8)
- **Build:** every `D.debug` and the noisiest `D.log` lines (per-flight, per-group) go behind
  `RC.config.debug` (default off); `test.menu` defaults to off for a public server, on by a config
  override; the `[RC] stats` line stays.
- **Verify:** the suite with `debug = true` sees the same lines as before; with the default, the
  log of the 24 h scenario is at least half as long.
- **Built** (`38606d0`): the key is `RC.config.DEBUG` (default false). Per-event lines (convoys
  sent and delivered, front moves, counter-battery, purchases, reinforcements, missile launches)
  go through `D.detail`: logged with DEBUG on, else counted in the stats line as `details=`.
  `test.menu` was already off by default. New stub `quietlog` (8 h): Black Sea 348 lines against
  843, Syria North 370 against 831, Golan 385 against 831.

### Owner's answers (2026-12-01)

Asked in one batch; the answers decide B7 to B12:

| Item | Answer | What happens |
|---|---|---|
| B7 end condition | "once all the zones are clear send a message in chat with a restart to 0" | Built (below). |
| B8 virtual units | "wait for dcs run" | Not built on this branch. |
| B9 planner comparison | "skip" | Dropped. |
| B10 front line | "unit positions" | The unit-based line stays final; no influence field. |
| B11 commander rules as HTN tasks | "yes" | Built (below). |
| B12 players | "keep it unlimited for players" | Player aircraft are not charged to squadrons. The slot-control server hook was not answered; not built. |

### B7. End condition **(owner: build)**
- **Rule:** when the losing side holds no zone (the existing win check in `captureBase`), every
  player gets a chat message that the campaign is won and restarts from turn zero, with the
  time. After `restart.wonMinutes` (default 30, plan Q5) the save is moved aside (kept as a
  backup, never deleted) and the mission ends through the existing end flag, so the server
  loads it fresh from turn zero.
- **Verify:** stub: capture the last base of a side; the message goes out, the save is kept as a
  backup and the next start is turn zero.
- **Built** (`fca3dcf`): `restart.resetOnWin` (true), `restart.wonMinutes` (30) and
  `restart.wonWarnMinutes` ({15, 5, 1}). The won save is kept as `<save>.won-<h>h.lua` and the
  save file is replaced by a marker, so the next load starts from turn zero. New stub `endgame`.

### B8. Unspawned ("virtual") ground units and convoys **(owner: wait for a DCS run)**
Not on this branch.

### B9. Planner comparison **(owner: skip)**
Dropped.

### B10. Influence-field front line **(owner: keep unit positions)**
Dropped; the unit-based line is final.

### B11. Commander decisions as HTN EXT tasks **(owner: build)**
- Motorpools, FOBs, roadblocks and SAM siting move from rules into HTN tasks of the commander
  (plan 11), one task each, with the same conditions and effects they have today. No new
  behaviour: the stub scenarios for them must pass unchanged.
- **Built** (`0d8825d`): `RC.htn.run` plans and executes small EXT compounds on the planner of
  `rc_htn`: `SupportFront` (EstablishForwardBases, then PlaceMotorpools), `ProtectSupplyRoutes`
  (PlaceRoadblock) and `PositionAirDefenses` (ResiteAirDefense), each with the old conditions as
  preconditions and the old placement as execute. All scenarios pass unchanged; `normal` checks
  the HTN counters.

### B12. Players in the campaign **(owner: player aircraft stay unlimited)**
- Not charged to squadron stock. The slot-control hook (`rc_hooks.lua`, `onPlayerTryChangeSlot`)
  was not answered and is not built; ask in one line if it still matters.

### B13. Rail and sea transport beyond the lanes (plan 10.4)
- Last, as plan-next says: few tested campaigns have rails. Not built on this branch.

### B14. Long runs (plan Phase 6 and 8): 24 h then 72 h soak **(plan only, owner runs it)**
- Can't be run here. Built here: `tools/dcs_log_report.py`, which reads a `dcs.log` and prints the
  `[RC] stats` memory low points, timers, errors, spawn failures and ANTIFREEZE count per 30 min,
  so the owner's soak logs can be judged the same way each time.
- **Built** (`8e19290`): `python tools/dcs_log_report.py dcs.log [--window 30]`, with
  `converter/tests/test_dcs_log_report.py`. Not yet run on a real soak log.
- **Pass:** plan section 1: fronts moved, at least one base changed hands, losses replaced,
  restarts resume, no repeating errors, memory low points and unit counts flat.

---

## Part C. Order of work on this branch

1. This file.
2. A1 to A16 (A10 dropped), one commit each, suite green after each.
3. B1 to B6 and B14's log reader.
4. B7 and B11 (the owner said yes); B8, B9, B10 and B12's hook are not built. B13 last.
5. Pull request against `main`. If the branch gets too big for one review, the PR goes up with
   Part A done and this file lists what is left.
