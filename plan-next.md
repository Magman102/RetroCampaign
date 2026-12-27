# PLAN-NEXT: RetroCampaign after 0.3 pre-release 2

**Date:** 2026-11-22
**Baseline:** `plan.md` (2026-11-11).
**Read for this plan:** `plan.md`, `README.md`, `docs/CHANGELOG.md`, `docs/GUIDE-0.4-pre.md`, `docs/optimization.md`, `docs/retribution-notes.md`, `docs/research/*.md`, the first 40 lines of every `runtime/src/rc_*.lua`, and the notes from the owner's DCS runs of 2026-11-20.

Nothing was run, built or converted to write this. Where a fact is not in those sources, this file says so.

---

## 1. Where it stands

The converter and the runtime work. The converter turns a Retribution campaign and two factions into a `.miz` plus a data file. The runtime (30 Lua modules, about 20,500 lines) runs both sides' commanders, air wings, MANTIS, ground war, logistics, drawings, saving and the 6-hour reset. Thirteen campaigns are converted in `out\`.

The build has moved a long way past the plan in player features and commander rules. It has moved less on the plan's hard parts: the logistics graph, virtual (unspawned) ground units and convoys, the server hook, players as part of the squadrons, and the 24-hour soak. A very large share of 0.3 pre-release 2 has only been run against the stubbed DCS API. The first real DCS runs of that build (2026-11-20) were short and found memory growth, a jump in scenery deaths and a start hitch. The next job is to run the new features in DCS and fix what that shows.

---

## 2. Constraints (the owner's standing rules)

1. **Real APIs only.** Check every MOOSE call against `Moose_.lua`. Check Retribution behaviour against the source in `dcs-retribution-dev`.
2. **Lua 5.1.** No MIST, and never mix MIST and MOOSE.
3. **Never edit `D:\DCS World\Scripts\MissionScripting.lua`.**
4. **Every delivery says plainly what was not tested in DCS.**
5. **Test runs use at most 3 campaign conversions.** This covers the stubbed suite and any regeneration for a check.
6. **Do not patch or reconvert `out\mozdok_to_maykop`.** Do not touch `out\black_sea` (reading it is fine).
7. **The folder is not under git.** Commit nothing.
8. **No code is copied from Foothold or Pretense** (licences). Ideas only.

Other rules that stay from `plan.md`: pillars 1 to 6, both sides run full AI, no code assumes player = blue, `pcall` and an `[RC]` log line around every raw call, the stubbed suite proves bookkeeping but not DCS behaviour.

---

## 3. Original plan against what was built

Status words: **done**, **partly**, **not started**, **changed** (built a different way on purpose).
"DCS" says what has been seen in DCS. Where the sources do not say, it says "not recorded".

### 3.1 Pillars

| Plan item | Status | Where | In DCS |
|---|---|---|---|
| P1. Front line always drawn, trailer look | **changed** | `rc_frontline`, `rc_draw`. Since 0.15 the line comes from where the live line groups stand (blue edge, red edge, FLOT, Chaikin smoothing, never crossing). No influence field, no marching squares, no flow between ticks, no territory fill, no SVG test bed. | Bases and infrastructure drawings run. The Golan Heights run had a front; whether the drawn line was looked at is not recorded. |
| P2. Logistics is the backbone | **partly** | `rc_logistics`, `rc_ground`. Fuel and ammo as tonnes per base, production at depots and factories, convoys, helicopter and plane supply, cut roads from bridges, jet fuel synced to the DCS warehouse. No graph or Dijkstra, no rail, no sea, no weapon-by-weapon stock, no virtual convoys. | Convoys ran at Golan (they stacked on one spot; fixed since, stubbed only). |
| P3. No zones, each side runs its own theater | **partly** | Motorpools, FOBs, roadblocks, SAM repair/scoot/re-site, squadron basing exist as rules in `rc_ground`, `rc_defense`, `rc_air`. They are not HTN tasks. | Motorpools set up on both sides (Georgia, 11-20). SAM repair and scoot seen. Re-siting not seen. FOB set-up by the commander: not recorded. |
| P4. Not limited by MOOSE | **done** | Own Lua everywhere; MOOSE for AIRWING, SQUADRON, AUFTRAG, MANTIS, CTLD. | Yes. |
| P5. Visibility: bases, infrastructure, front always shown; units by DCS fog of war | **done, one exception** | `optview_allies` forced by the converter. Units are never drawn, except JTAC marks on enemy groups, coalition-only (owner decision D1). | Not recorded. |
| P6. Both sides full AI, blue main, red playable | **partly** | Both commanders run. Dynamic slots for any aircraft at every held airfield, both sides. No slot control, no hook, players are not charged to squadrons. | Golan run had 6 players on a dedicated server; slot results beyond `errors=0` are not recorded. |

### 3.2 Numbered sections

| Plan section | Status | Where | In DCS |
|---|---|---|---|
| 1. Goal and "done" (72 h run) | **not started** | Longest DCS run recorded: 3 h real / 6 campaign h (H3, 11-20). | No 24 h or 72 h run. |
| 4. Two parts: converter and runtime | **done** | `converter/`, `runtime/src/`. | Yes. |
| 5.1 Converter inputs and CLI | **done** | `converter/__main__.py`, `convert.bat`. More switches than planned (`--seed`, personalities, `--munitions`, `--aircraft`, `--no-links`). | Yes. |
| 5.2 Headless generation | **done** | `converter/generate.py`. `tools/headless_newgame_test.py` was folded into it and removed. | n/a |
| 5.3 Data export | **done** | `converter/export.py`, `luaser.py`. Added: `layouts`, `canOperateAt`, costs, personalities. | Yes. |
| 5.4 Server `.miz` | **changed** | `converter/miz.py`. Fog of war, triggers and warehouses done. Aircraft are unlimited by default (owner), munitions unlimited. Plan wanted limited aircraft and munitions. | Yes. |
| 5.5 Retribution's own mission as a model | **done** | Used for naming and warehouses. | n/a |
| 6.1 Layers | **done** | Raw API through `rc_dcs`; MOOSE where it helps. | Yes. |
| 6.2 Modules | **partly** | Built: config, state, persist, theater, economy, procurement, commander, htn, air, ground, logistics, iads, events, draw, frontline, players, dcs, plus many extras. **Not built:** `rc_graph`, `rc_field`, `rc_geo`, `rc_capture` (capture is inside `rc_ground`), `rc_virtual`, `rc_opscmd`, `rc_supply_effects` (effects are inside `rc_logistics`), `rc_debug`, `hooks/rc_hooks.lua`. | n/a |
| 7. Time model | **changed** | One turn = 6 h of mission time (owner decision 1; plan default was 60 min). Front, economy and planning cycles exist. Top-up planning exists. | One turn change seen. |
| 8.1 Source map and `retribution-notes.md` | **done** | `docs/retribution-notes.md`. Records 15 places where dev differs from the plan. | n/a |
| 8.2 HTN commander | **partly** | `rc_htn`, `rc_commander`. All roots ported except `AttackMotorpools`; `PlanAirAssault` and `PlanArmedRecon` are also missing (module header). Three dead Retribution branches fixed on purpose (convoy interdiction, ammo depot strikes, tankers). `AbortNonViableMissions` not built beyond "cancel when the target is dead". | Runs in DCS. **Never compared with Retribution's own planner** (plan rule 9). |
| 8.3 Package building and the air executor | **partly** | `rc_air`. AIRWING, SQUADRON, AUFTRAG per flight; escorts; support stations; takeoff spacing; aircraft caps. **ESCORT is a CAP over the target area, not an escort.** INTERCEPTION is not flown. No SWEEP (MOOSE has none). | Runs in DCS. Escorts following their flight: not verified. |
| 8.4 Ground war | **partly** | `rc_ground`. Stances, lines per front, artillery, reinforcements, momentum, breakthrough, roadblocks, mechanised squads. | Seen at Golan (1 h 47 min, before later fixes). Squads dismounted and advanced at Georgia (11-20, 2.5 min run). |
| 8.5 Economy and procurement | **done** | `rc_economy`, `rc_procurement`. Added: losing-side boost. | Runs. One turn change seen. |
| 8.6 Results, capture, IADS | **partly** | Battle impact and capture in `rc_ground`. MANTIS in `rc_iads`. Command network (power, comms, command centres) added. | MANTIS runs. Capture seen only by the test menu (short forced capture). Command network: not verified. |
| 8.7 Transfers | **changed** | Replaced by simple real-time convoys and supply flights, no transit network. | Partly seen. |
| 9. Front-line renderer | **changed** | See P1. Phase 5a (SVG test bed, field) was dropped. | See P1. |
| 10.1 Network (`rc_graph`) | **not started** | The runtime uses the campaign's own routes and DCS road pathing. | n/a |
| 10.2 Commodities | **partly** | Fuel and ammo only. No materiel or airframes as commodities. | n/a |
| 10.3 Flows | **partly** | Pull model, minimum trickle, airfield trickle. | Partly. |
| 10.4 Movement and interdiction | **partly** | Real convoys on roads, interdicted by the commander. No trains, no ships, no virtual convoys. | Partly. |
| 10.5 Supply effects | **partly** | No fuel = no sorties; no ammo = no attack sorties; depots count only when stocked; supply thresholds cap stance. Not built: weapons removed from player loadouts, SAMs silent without missiles, FOB/FARP services. | Not recorded. |
| 10.6 Warehouse API | **partly** | Jet fuel synced both ways at airfields. Aircraft unlimited. Munitions unlimited. | Fuel sync runs. |
| 11. Operational commander (EXT tasks) | **partly** | Forward motorpools and FOBs, roadblocks, SAM re-site, squadron basing, main effort, defensive plan, counter-attack. Not HTN tasks, and `AbortNonViableMissions`, bridge and depot targets, `ConcentrateForBreakthrough` as a task are not built. Hysteresis (1.35x) is used. | Motorpools yes (11-20). Others not recorded. |
| 12. Visibility and sides | **partly** | See P5, P6. Fog of war forced. The AI plans as if players exist in part (see 3.4). | See P5, P6. |
| 13. Persistence | **done** | `rc_persist`. Atomic save, ten backups, `.tmp` fallback for servers with no `os`, all-time player file. | 274 saves on H3 with no error; a restart in the middle of a run. The `.tmp` repair is stubbed only. |
| 14. Performance | **partly** | Culling of objectives (0.17), caps on aircraft, groups and convoys, timers, `[RC] stats` line. No spawn bubble for ground groups, no virtual convoys. | Memory growth and a start hitch seen (section 4). Frame cost of culling not measured. |
| 15. Naming and editor | **done** | `RC|<kind>|...` names, `validate()` in `rc_main`. | Yes. |
| 16. Engineering rules | **partly** | Rules 1 to 8 followed. Rule 9 (test pure logic outside DCS) done by the stubbed suite, 72 scenarios on 3 campaigns. The planner-fidelity comparison in rule 9 is not done. Rule 8 (strip debug) not done. | n/a |
| 17. Phases 0 to 4 | **done**, except the planner comparison | See 3.3. | |
| 17. Phase 5 to 5c | **partly** | See above. | |
| 17. Phase 6 (virtualisation, 24 h soak) | **partly** | Culling only. Soak only against the stubs. | No. |
| 17. Phase 7 (players) | **not started** (owner decision for now) | `rc_players`, `rc_stats`, F10 helpers exist. Not built: squadron accounting, slot control, hook, taking a mission from the board. | |
| 17. Phase 8 (release) | **not started** | Debug not stripped. No dedicated-server install guide. | |
| 18. Repository layout | **partly** | `hooks/` and `converter/tests/` fixtures are missing. `converter/tests` has one file (`test_luaser.py`). | n/a |
| 19. Risks | See section 4. | | |
| 20. Open questions | Answered in `retribution-notes.md` 1.4; three still open (see section 6). | | |
| 21. Reference map | **done** | Used. | n/a |

### 3.3 The plan's phases, one line each

| Phase | Verdict |
|---|---|
| 0 Study | Done. |
| 1 Converter and static world | Done, runs in DCS. |
| 2 Persistence and events | Done, runs in DCS. |
| 3 Economy | Done, runs in DCS. |
| 4 Air war | Done. Missing: planner comparison, three HTN tasks. |
| 5 Ground war and capture | Built, partly seen in DCS. Capture beyond a forced one not seen. |
| 5a Front-line renderer | Changed (unit-based). |
| 5b Logistics | Partly (no graph, rail, sea, weapons). |
| 5c Operational commander | Partly, as rules. |
| 6 Virtualisation and soak | Partly (culling). No soak. |
| 7 Players | Not started (owner decision). |
| 8 Polish and release | Not started. |

### 3.4 Where the build went beyond or against the plan

**Beyond the plan (not in `plan.md`):**
- Doctrine personalities, scored main effort, counter-attack, defensive plan, air posture, stance holds, air phases per front (`rc_personality`, `rc_commander`).
- Reactions: player pressure, loss memory, hunters, spotted artillery, counter-battery, losing-side income boost.
- CAP on demand: one standing CAP, more CAP only where enemy aircraft are, escorts that wait on the ground.
- Mechanised infantry squads, carrier movement, SAM repair and scoot, squadron basing, long hauls by air, convoys from depots.
- Site dressing (statics around targets, motorpools, FOBs, roadblocks), FOB pads, strike-target map markings (`rc_dress`, `rc_draw`).
- Player-count scaling of the AI air war (`rc_air`).
- Player stats in 2024 US dollars (`rc_stats`, `rc_costs`).
- F10 helpers: Support list with tanker and AEW&C radios, tankers moved by map mark, Request support (F10 tankers, JTAC, cruise strike, smoke), "you are near the tanker" (`rc_marks`, `rc_support`, `rc_shop`, `rc_jtac`).
- Converter: links for campaigns with no routes, FOB pads, old-format campaigns, two new factions, 13 campaigns converted.

**Against the plan, on purpose:**
- **Plan non-goal: "No CTLD/CSAR in v1."** CTLD was built (`rc_ctld`) with Foothold's cargo list and unit compositions, read from Foothold's mission by `tools/extract_foothold_ctld.py`. This is data, not code. It is still a use of Foothold material (see open question 5).
- **Plan: "Foothold and Pretense: design reference only" (Q9).** Many Foothold and Pretense features were rebuilt as our own code from ideas (pressure, hunters, loss memory, shop, JTAC functions, loss compensation). No code was copied, as the changelog states. The line between "idea" and "reference" has moved, and the owner should know.
- **Plan section 12: "The AI plans as if no players exist."** Pressure, hunters and scaling make the AI react to players.
- **Plan pillar 5: "The script never draws units."** JTAC marks enemy groups for its own coalition only (D1).
- **Plan section 12: same airframe pool, slots follow stock.** Aircraft at airfields are unlimited, so slot control by stock cannot work as drawn.
- **Plan section 7: 60 min turns.** 6 h turns.
- **Plan section 9: influence field.** Unit-projection line.
- **Plan 8.2: port one-for-one.** Owner-approved departures from Retribution: CAP caps and on-demand CAP, one escort per kind, aircraft budget, no-package-past-a-live-SAM. They make a one-for-one planner comparison harder (see Phase 3).

---

## 4. Open problems and risks

Sources: CHANGELOG "untested in DCS" lists, GUIDE section 7, `README.md` "Open against the plan", `docs/optimization.md`, the 2026-11-20 DCS notes.

### 4.1 Seen in DCS and not yet fixed (2026-11-20 runs)

| # | Problem | What is known | What is not known |
|---|---|---|---|
| R1 | **Lua memory growth.** H3: `luaKB` sawtooth 224 to 582 MB over 6 campaign hours. Georgia starts at 108 MB. `optimization.md` already measured 35 MB/h in an older 3 h run. | Peaks reached about 570 MB at hour 6. | Whether the low points rise (a leak) or only the peaks (garbage that is later collected). The `[RC] stats` line shows one number only. Suspects named in `optimization.md`: finished MOOSE missions and flight groups. |
| R2 | **Scenery deaths jumped** from 2.6k to 12.8k between campaign hours 3 and 5 on H3. | `E.scenery` counts every map object that dies (`rc_events`). The saved list is capped at 500. | What destroys that much scenery (artillery, bombs, fires, DCS itself). Whether it costs frames. |
| R3 | **Start hitch.** World spawn tick max 1232 ms at start. | `optimization.md` saw 1033 ms in 0.14, and left it because nobody is in the mission at start. | Whether a player joining at start feels it. |
| R4 | **GD-20 forklift** static gives `wWeaponSystem: invalid connector CENTER_LIFT for unit GD-20`. | It is in the warehouse kit, `converter/layouts.py` line 254. | Whether it looks wrong in game. |
| R5 | **`.Command Center`** gives `GRAPHICSVISTA: Can't open model .Command Center` at spawn (N Russia, H3). | The data has shapeName `ComCenter`. | Whether command centres render. |
| R6 | **Scaling never left x0.5** because no player was in a slot. | Counting a real pilot is untested. | Both single player and server. |

### 4.2 Built, never run in DCS (stubbed tests only)

- **CAP on demand:** whether `AUFTRAG:SetTime` delays the spawn; whether escorts are ready when released; whether 2 min per 2 aircraft clears a runway; how late the first CAP meets the first strike.
- **Request support:** the air-start tanker group (`Refueling` task, group frequency, race-track), TACAN from `ActivateBeacon` and whether it survives a re-route, the hidden Arleigh Burke firing cruise missiles on `FireAtPoint` (for a red country too, a new order every 4 s, enough missiles for 30 targets, missiles flying on after the ship is removed), `world.searchObjects` finding base defences, who `event.initiator` is for map marks on a dedicated server.
- **JTAC:** the drone's air start, orbit and lasing; F10 menu size (about 520 entries per JTAC for the digit dial; each F10 tanker about 60).
- **Tanker by map mark:** a flying tanker taking a new station when the old mission is cancelled.
- **Reactions:** hunters' intercept on a player's group; `getDesc().attributes` for player units; cost of line-of-sight checks; counter-battery range.
- **Squads:** infantry following routes at 3.5 m/s; carrier and squad meeting; extra unit cost.
- **Dressing:** boom barrier direction, `world.searchObjects` and scenery, road width, convoys passing checkpoints, how neutral statics are treated by AI and scoreboard, frame cost of about 500 statics. (Research 4.6 item 1, parked vehicles as `Unarmed` statics, is settled by 11-20.)
- **FOB pads:** `coalition.addStaticObject` for a heliport; the AI does not use the pads.
- **Player stats:** banking on landing, UCID lookup, top 5.
- **Commander rules:** personalities, main effort, counter-attack, defensive plan, posture, stance holds, per-front phases. (Whether any of this showed in the 11-20 H3 log is not recorded.)
- **Airfield aircraft unlimited:** confirmed in DCS at Georgia (11-20). Other warehouse items: not recorded.
- **Saves without `os`:** the `.tmp` repair after a half-written save.

### 4.3 Known limits (GUIDE section 7 and README)

- **The planner has never been compared with Retribution's.**
- **ESCORT is a CAP, INTERCEPTION is not flown.**
- **The AI commander knows where every enemy unit is** (no fog of war for the AI). It also knows which enemy SAM sites are dark: since 0.3 pre 2 a dark site is no threat and is attacked last (`rc_commander` `isDark`). The GUIDE's known-limits line saying otherwise was out of date and has been corrected.
- **A captured base:** aircraft are not ferried, a re-sited SAM keeps its old base on paper, runway damage is not handed over.
- **Logistics:** no weapon-by-weapon stock, no rail or sea, bridges and depots are not commander targets, no virtual convoys.
- **Players are not part of the squadrons.** No slot control, no server hook, no taking a mission from the board.
- **Units that players put down with CTLD are not saved.**
- **Links added by the converter** are straight lines judged with Retribution's landmap, not with terrain height.
- **The static cap is reached in big campaigns.** The `dress.maxStatics` cap (700) was reached by Falcon (the changelog does not say whether in DCS or in a stubbed run) and by Syria North in a stubbed run; a FOB's command post was once dropped for it. FOB pads are now exempt. No real count from a big campaign in DCS is recorded.
- **The AI does not base or land helicopters at the FOB pads.** FOB helicopters start in the air.
- **Frame-rate effect of culling not measured.** DCS ANTIFREEZE warnings were the symptom in 0.14 and 0.15 runs.
- **Debug output is not stripped. No dedicated-server install guide.**
- **Docs are behind.** README says ground war is stubbed-only and the longest run was 4 h with no front. The Golan run (1 h 47 min, with a front, 6 players) and the 11-20 runs (H3 3 h) are not in the status table.
- **Not ours:** Tacview and the DKS.WX weather mod flood the server log; they slow it but are outside the project.

### 4.4 Process risks

- **The suite is the only safety net for most features, and it is stubbed.** Every stub is an assumption about DCS. The Golan run found things the stubs could not (FOB parking, convoys stacking, saves on a server with no `os`).
- **Build and test run time.** The suite takes about 77 s with `-j 3` on 3 campaigns. Keep to 3 campaigns (rule 5).
- **One session wrote most of the build quickly.** Many features were added after the last real run. Expect several first-contact bugs in the first DCS run, and plan time for them.
- **Licences:** Pretense asks that modified versions are not shared; Foothold has no licence. See open question 5.

---

## 5. The new plan

Phases in order. Each phase has a goal, tasks, "done" and how it is verified. A phase can be cut short by what the one before it finds.

### Phase 1. Run the pre2 feature set in DCS

**Goal.** Find out which of the stubbed features work in DCS, and collect the first real numbers on frame time and memory.

**Tasks.**
1. **Pick the 3 campaigns** (proposal, confirm in open question 1):
   - **Golan Heights Lite**: small (374 units), a real front, advanced IADS, FOBs with pads, helicopter squadrons at FOBs. Needs a reconversion with the current converter so it has site dressing. Where the ground war, squads, convoys, FOB and command-network checks go.
   - **The Long Road to H3**: the campaign of the 11-20 run, so memory curves compare. Run for at least 6 h of mission time with two restarts.
   - **Caucasus Multi-Part Georgia**: large, the static cap and the start hitch; run about 1 h.
   - `tools\refresh_runtime.py` puts the current runtime into an existing converted `.miz` without a new conversion. Use it for H3 and Georgia (their worlds already have dressing). Do not use it on `out\black_sea` or `out\mozdok_to_maykop`.
2. **Write `tools\dcs_log_report.py`.** It reads a `dcs.log` (read-only) and prints, per checklist item below, the matching `[RC]` lines, counts, and pass or fail. It also prints a table of `luaKB` per 30 min (with low points), the `timers` maxima, `scenery`, `errors`, `spawnFailed`, and the number of `ANTIFREEZE` lines. Test it on the saved 11-20 log first, if that file still exists.
3. **Use config overrides so one pilot can test everything.** In a DO SCRIPT trigger before the script files: `RetroCampaignConfig = { scaling = { minPlayers = 1 }, commander = { hunter = { groundKills = 2 } } }`. Say so in the report. Revert for the real runs.
4. **Run the checklist** below. The owner flies blue in a slot and watches; a second client (red) is needed only for items marked "2 players".
5. **After the runs:** put every result (pass, fail, not tried) in a new section of `docs/CHANGELOG.md` and update the README status table and the GUIDE's known limits. Do not mark anything "runs in DCS" unless a log line shows it.

**Checklist for the owner** (log words are what to search in `dcs.log`):

| ID | Feature | What to do | Pass looks like |
|---|---|---|---|
| A1 | Start | Start each mission, wait 5 min. | `[RC] stats:` with `spawnFailed=0 errors=0`. Write down the world-spawn max in the `timers` line. |
| A2 | Scaling | Sit empty for 5 min, then take a slot. | Log `scaling:` line: x0.5 empty, x1.0 after you join (and x1.1 or more with the `minPlayers = 1` override). F10 Status shows `AI air activity`. |
| A3 | CAP on demand | Watch the first 45 min from the F10 map. | No fighters over quiet bases; one CAP per side 10 to 25 min in (`the standing CAP may launch now`). Flights from one airfield about 2 min apart. |
| A4 | Escorts wait | Watch an AEW&C or tanker. | `escort takes off: n enemy fighters within 100 NM` only when enemies are near. |
| A5 | Reactive CAP | Fly toward an enemy base in a fighter. | `enemy aircraft within 60 NM of <base>: CAP there`, and `enemy players press <base>`. |
| A6 | Hunters | With the override, kill 2 ground targets in one life. | `air: red sends 2 ... to hunt <you>`; the fighters take off and come to you. |
| A7 | Support list and radios | F10 Campaign > Support. Tune a tanker's TACAN. | Needle points at it; it answers on its frequency. |
| A8 | Tanker by map mark | Mark `tanker 090 30 FL220` set to your coalition. | Mark disappears, tanker re-routes to the mark, racetrack drawn for your side only. Note whether the reply went to you or to the whole coalition (`event.initiator` check). |
| A9 | F10 tanker | Request support > Tanker boom, then mark `boom 090 30 FL200`. | Tanker appears in the air, refuels you, its TACAN works after a re-route. |
| A10 | JTAC | Request JTAC, mark `jtac here` near a front. | Drone orbits, a laser appears on an enemy unit, target report, smoke, kill message. Note the F10 menu size and any lag when it opens. |
| A11 | Cruise strike | Request, mark `strike` on an enemy base. | Missiles launch and hit. Note how many left the ship. |
| A12 | Smoke by mark and menu smoke | Mark `smoke orange`; menu smoke at a front. | Smoke at the place. |
| A13 | Ground war | Watch one front for 1 h with the F10 map. | Lines hold, reinforcements arrive, the line moves, `breaks through toward` only after a real lead. |
| A14 | Squads | Fly low over a front. | `squad (6 men) dismounts`, infantry walks ahead; on a retreat `picked up its squad`. |
| A15 | Convoys | Watch a rear base. | Convoys leave about 2 min apart (`starts in n s`), reach the base, supply rises. |
| A16 | Capture and counter-attack | Test menu: capture the enemy front base, then deliver. | Base flips, `opens for blue air operations`, you can spawn; the loser logs `counter-attack toward`. |
| A17 | Dressing | Fly over a depot, a motorpool, a FOB, a roadblock. | Gates, berms, trucks as designed; start log `dress:` line; no log noise except the two known ones (R4, R5). |
| A18 | FOB pads | Land a helicopter on a forward FOB pad. | Landing works; it can rearm or refuel if the FOB is supplied. Note whether the AI ever uses it. |
| A19 | IADS network | Golan: destroy comms or power near a SAM site. | `is cut off from the network` or `has no power left`; the site behaves as stated. |
| A20 | Artillery and counter-battery | Watch a front with artillery. | `ground: counter-battery:` lines; shells land on seen groups, not random points. |
| A21 | Stats | Kill a ground target, land at a held base. | `stats: <name> banked n kills worth v`. Check UCID in the log (`no UCID` means single player). |
| A22 | Persistence | Restart the mission in the middle. | Same units; main effort, squad pool, dressing and pinned tanker stations kept; F10 tankers and JTACs gone (as designed). |
| A23 | Memory | H3 only, 6 h. | `luaKB` at each 30 min, with and without a forced collect (see Phase 2). Low points flat or not. |
| A24 | Scenery | H3 only. | `scenery=` per 30 min; if it jumps again, note the time and what was happening. |
| A25 | Carrier and escorts | Not covered by these 3 campaigns. | Skipped, unless open question 2 adds a campaign. |
| A26 | 2 players | A second client on red joins. | Both menus work; the other side's helpers are not visible to you; stats keyed per UCID. |

**Done.** Every row of the checklist has a result written down; the changelog and status table match the logs; the list of failures is ordered for Phase 2.

**Verified by.** The owner's `dcs.log` for each run (`tools\dcs_log_report.py` output), plus the owner's notes on what he saw. Not by the stubbed suite.

### Phase 2. Fix what DCS shows

**Goal.** Close the known problems and whatever Phase 1 adds.

**Tasks.**
1. **R1 memory.** In `rc_main.lua` (the `[RC] stats` line), add: `luaKB` after a forced `collectgarbage("collect")` once per 30 min (so the log shows retained memory, not garbage), the size of the large tables (state, `S.byName`, `S.sceneryDead`, dress, marks, the air module's active, finished and flight tables), and the number of MOOSE AUFTRAG and flight-group objects held. Then find who holds what. Fix by releasing finished AUFTRAG and flight-group references in `rc_air.lua` first (the suspects in `optimization.md`). Done when retained memory is flat over 6 campaign hours on H3.
2. **R2 scenery.** In `rc_events.lua`, log each 30 min the top scenery types that died and the count by cause where known. Check `S.addSceneryDeath` and `RC.logistics.onSceneryDead` cost per event. If the deaths are real (artillery, bombs), keep counting but stop doing per-event work for types that matter to nothing. Done when the cause is named and the per-event cost is shown to be small.
3. **R3 start hitch.** If a player-visible freeze at join is confirmed in Phase 1, split the last spawn batch in `rc_world.lua` from the airwing and MANTIS start, and start those on later ticks. Done when the world spawn tick max is under 250 ms.
4. **R4 forklift.** Remove `GD-20` from the warehouse kit (`converter/layouts.py` line 254 and the footprint table at 70). Reconversion needed to reach a mission; for the 3 test campaigns this is the only real fix, so batch it with the next Phase 1 conversion.
5. **R5 command centre.** Check in game whether it renders. If not, the type name `.Command Center` comes from Retribution's static data; map it to the working shape name in `converter/export.py`, or drop it from the kit.
6. **R6 scaling.** Fix only if Phase 1 A2 fails.
7. **Static cap.** After Georgia in Phase 1, record the real static count and the cap's effect. Tune `dress.maxStatics` and `reserveForSites`.
8. **FOB pads.** Make the AI base its FOB helicopters on a pad (`rc_air.lua`, the `fobTakeoff` path) only if A18 shows pads work for players. Otherwise leave as is.
9. **Everything else Phase 1 found**, in the order the owner ranks.
10. **Docs.** Bring README, GUIDE and CHANGELOG in line with Phase 1 results.

**Done.** Each fix has a stubbed test where it can have one. The delivery lists what is still not tested in DCS.

**Verified by.** The stubbed suite on 3 campaigns (Black Sea data from `out\black_sea` is read-only input, not patched; if a test needs its own world, use Syria North and Golan), then one DCS rerun of H3 to compare memory and scenery against Phase 1.

### Phase 3. Planner fidelity and the missing air-war pieces

**Goal.** Know how far the Lua commander is from Retribution's, and finish the plan's air tasks.

**Tasks.**
1. **Planner comparison (plan rule 9).** Add a converter step that exports a theater snapshot from a generated game, runs Retribution's commander headless on it (Python), and writes the proposal list. Run the Lua commander on the same snapshot with the owner's departures switched off (`RC.config.fixes`, `commander.cap.onDemand = false`, `escortsPerKind = 0`, `avoidLiveSams`, `planAgainstActive` and the new rules off) and compare packages by task and target. Files: `converter/` (new `snapshot.py`), `runtime/tests/`. Done when the differences are listed and each is either fixed or recorded as an intended departure.
2. **Port the missing HTN tasks** in `rc_commander.lua`: `AttackMotorpools` / `PlanMotorpoolAttack` (the reserve armour pool and `motorpool_spawn_cap`), `PlanAirAssault`, `PlanArmedRecon`. Check each against `dcs-retribution-dev` first (`game/commander/tasks/`).
3. **Real escorts.** `rc_air.lua`: fly an ESCORT as MOOSE `AUFTRAG:NewESCORT` (or a group follow) behind its escorted flight, instead of a CAP over the target. Verify the call and its limits in `Moose_.lua` first. Keep the HAVCAP for AEW&C and tankers.
4. **INTERCEPTION** for alert fighters (`AUFTRAG:NewINTERCEPT`, already used by hunters). Optional, only if Phase 1 A6 shows the intercept works.
5. **`AbortNonViableMissions`.** Cancel a package when its route becomes threatened or its base runs out of fuel (plan section 11). The target-dead cancel stays.
6. **Dark SAM sites:** already built (a dark site is no threat and is a DEAD target last). Only check in DCS that a site going dark shows in the plan lines (Phase 1 A19).

**Done.** A written comparison; the three tasks ported; escorts follow in stubbed tests.

**Verified by.** The snapshot comparison (Python vs Lua, no DCS), the stubbed suite, then the Phase 1 checklist rows A3 to A6 repeated for items 3 and 4 in DCS.

### Phase 4. Players in the campaign (plan Phase 7)

**Goal.** A player's sortie changes the campaign state the way an AI sortie does.

This phase is the owner's decision (open question 3). It needs the airfield aircraft choice (open question 4).

**Tasks.**
1. **Squadron accounting:** a player aircraft is taken from a squadron at takeoff, returned on a landing at a held base, lost on a shoot-down. `rc_players.lua`, `rc_stats.lua`, `rc_state.lua`.
2. **Slot control.** `hooks/rc_hooks.lua` in `Saved Games\DCS\Scripts\Hooks` (`onPlayerTryChangeSlot`) to block slots at bases the coalition lost or that are out of stock. This is a GameGUI hook, not `MissionScripting.lua`. Verify each `net.*` and hook call against the hoggit pages in `plan.md` section 22 before use.
3. **Take a mission from the board** (research idea 6): brief, join, credit.
4. **Player credit** stays score only unless the owner decides otherwise.

**Done.** A blue and a red player both join, fly, and change squadron stock and base ownership.

**Verified by.** Stubbed tests for the accounting; the DCS check is a two-player run on a dedicated server (A26 extended). The hook can only be tested on a server.

### Phase 5. Logistics depth and operational commander as HTN tasks

**Goal.** The plan's pillar 2 and 3 as designed, in the order of value.

**Tasks (pick in order, stop when the owner is satisfied).**
1. **Weapon stocks at airbases** (plan Q4 "yes"): abstract ammo converted to DCS weapon counts by a table; limited munitions in the `.miz` (`--munitions limited` exists); a weapon at zero is dropped from loadouts. Files: `rc_logistics.lua`, `converter/miz.py`, a new mapping table in `docs/mapping-tables.md`. This conflicts with unlimited aircraft only if the owner chooses limited aircraft too.
2. **Bridges and depots as commander targets** (`rc_commander.lua`): strike a bridge on the road a front depends on; rank depots by how much they feed the front.
3. **`rc_graph`**: cached road paths between nodes, Dijkstra for the cheapest route that avoids cut bridges, used by convoys and by the SAM re-site. Real API check: `land.findPathOnRoads` with `'roads'` and `'rails'`.
4. **Virtual convoys and ground groups** (the spawn bubble for ground). Only if Phase 1 and 2 show live units cost frames. Plan section 14, `optimization.md` item 3.
5. **Move motorpool, FOB, roadblock and SAM decisions into HTN EXT tasks**, with hysteresis. This is a rewrite with no new behaviour; do it only if the owner wants the plan's structure, not for features.
6. **Rail and sea transport.** Last. Needs terrain with rails or lanes; low value in tested campaigns.

**Done.** Each item behaves in the stubbed suite and in the Phase 1 style DCS check for it.

**Verified by.** Stubbed tests first; DCS rows added to the checklist for each item.

### Phase 6. Best ideas not yet built

From `docs/research/f10_qol_ideas.md` and `docs/research/commander_features_foothold_pretense.md`. Ordered by value for effort. The owner picks by number (open question 8). The first group is small and has no open decision.

**Group A, small, no decision needed (S effort in the research):**
- **26** restart countdown and welcome message (`rc_players.lua`).
- **23** base info: runway, wind, QNH, stock, frequencies.
- **24** nearest friendly field, FARP or FOB.
- **16** front report: FLOT coordinates and trend.
- **5** strike target briefs (MGRS, lat/long, elevation).
- **33** F10 AEW&C (same code as the F10 tankers, `rc_shop.lua`).
- **40** JTAC "lase for me" by map mark (`rc_jtac.lua`).

**Group B, medium:**
- **28** request CAP and **29** request CAS from F10 (needs D7: free, or charged to a squadron).
- **Mass attack** (Foothold): launch-time grouping of CAP, strike and SEAD on one airfield in `rc_air.lua`. Good if the AI air war feels piecemeal.
- **14** bogey dope and picture from own AEW&C and EWR.
- **6** take a mission from the board (also in Phase 4).
- **17** recon by overflight (text report).
- **20** CTLD crates that feed campaign stock (needs CTLD units to be saved, a known limit).
- **CAP assist** (Foothold): blue CAP sent where red CAP fights.

**Group C, ask first or leave:**
- **21** CSAR; **37** intel on an enemy base (fog-of-war decision); **38** player credits and ranks (large); **30** SEAD request; **31** TALD decoys (most factions lack the weapon); **35, 36** deploy and resupply from base stock.
- AIEN ground reactions (suppression, dismount, withdraw): unit-level AI, event-heavy.
- Pretense GCI picture: a player helper.

**Done and verified.** Each idea as in earlier work: stubbed scenario, then a short DCS check added to the checklist. Each delivery says what was not tested in DCS. No Foothold or Pretense code; ideas only (constraint 8).

### Phase 7. Long run and release (plan Phases 6 and 8)

**Goal.** The plan's "done" condition: it runs for days.

**Tasks.**
1. **24 h soak in DCS**, then 72 h: restarts every 6 h, no repeating errors, `luaKB` low points, `marks`, `units` and timers flat. Use `tools\dcs_log_report.py`.
2. **End condition** (plan Q5): not built. Decide what happens when a side is wiped out (open question 6), then build it in `rc_main.lua` / `rc_ground.lua`.
3. **Strip debug output** and decide what to keep behind `RC.config.debug`. Set `test.menu = false` by default for a public server.
4. **Install guide for a dedicated server** (README): where files go, the `MissionScripting.lua` change (the owner makes it, the script never does), restart schedule, config overrides, converter use. Write the Tacview/weather-mod warning in it.
5. **Converter tests:** add Black Sea fixture tests under `converter/tests` (read the existing data, do not reconvert `out\black_sea`).

**Done.** A 72 h run meets the plan's section 1 criteria: fronts moved, at least one base changed hands, losses replaced, restarts resume cleanly, no repeating errors, memory and unit counts flat.

**Verified by.** The owner's logs from the soak. The stubbed 24 h test remains as a regression check.

---

## 6. Open questions for the owner

1. **Which 3 campaigns for Phase 1?** Proposal: Golan Heights Lite (reconvert), The Long Road to H3 and Caucasus Multi-Part Georgia (runtime refreshed into the existing missions with `tools\refresh_runtime.py`). Does a refresh count as a conversion for the 3-conversion rule? May Golan be reconverted?
2. **Carrier and escort checks.** None of the three has a carrier. Add Syria North (it has one) as a fourth run, swap it for Georgia, or leave carrier checks for later?
3. **Players in the campaign (Phase 4).** README says "not built, by owner decision for now". Do it after Phases 1 to 3, later, or never?
4. **Unlimited aircraft or stock.** Airfield aircraft are unlimited so mod aircraft can be spawned. That conflicts with plan section 12 (a player takes an airframe from stock, slot control follows stock). Keep unlimited and drop that part of the plan, or add a stock mode for servers without mod aircraft?
5. **Foothold material.** The CTLD cargo list and unit compositions were extracted from Foothold's mission (`tools\extract_foothold_ctld.py`), and several number defaults follow Foothold (tanker altitudes, smoke colours, JTAC functions). Foothold has no licence. Keep this as "data and ideas", replace it with our own list, or ask the author?
6. **End condition (plan Q5).** What happens when a side is out of bases and formations: announce, wait 30 min and restart from turn zero (plan default), or something else? This is not built.
7. **Planner comparison (Phase 3).** The owner's approved departures (CAP on demand, escort limits, aircraft caps) mean the Lua planner is not meant to match Retribution's. Run the comparison with the departures off (proposed), or accept that it will always differ and skip it?
8. **Which ideas from Phase 6 do you want**, by number? The proposal is Group A first (26, 23, 24, 16, 5, 33, 40), then mass attack and 28/29. For 28/29 (D7): are F10-requested AI flights free, or charged to a squadron?
9. **AI fog of war.** The AI commander sees every enemy unit. Is that acceptable, or should it only know what its INTEL or radars see (a larger change, plan section 11 note)?
10. **Front line.** The plan's influence-field line was dropped in favour of the unit-based line. Accept the unit-based line as final, or build the field for the trailer look?
11. **JTAC menu size.** The Foothold-style digit dial adds about 520 F10 entries per JTAC. Keep it, or limit codes to the map mark (`jtac-code:1688`) and a short preset list?
12. **Lua memory ceiling.** What peak and low point counts as acceptable for a 72 h server (for example under 600 MB peak and flat low points)? Phase 2 needs a number to call R1 fixed.
13. **Server hook.** Phase 4 needs `Saved Games\DCS\Scripts\Hooks\rc_hooks.lua` on the server. This is not `MissionScripting.lua`. Is a hook acceptable?
14. **Plan documents.** `plan.md` is the baseline and is out of date in places (section 3 above). Replace it with this file, keep both, or update `plan.md`? Nothing here edits it.
15. **Restart interval.** Built as 6 h; the plan default was 8 h. Keep 6 h?
