# Retribution notes (Phase 0)

Source checked: `dcs-retribution-dev` (1.6.0-dev) as it sits in the project folder, read on 2026-11-11.
Every line number below was opened in that source. The folder is not a git checkout, so the
commit `49e8067` named in `plan.md` could not be confirmed from disk; the converter records it as "pinned, unverified".

How to read this file:

- **Section 1** lists every place where the source differs from `plan.md` section 8 (and the parts of 5 and 7 it leans on). Read this first.
- **Sections 2–9** are the port specification: the rules as the source really implements them, in the order of plan section 8.
- **Section 10** fills the three "read" gaps (transfers, `best_squadrons_for`, flotgenerator stances).
- **Section 11** lists the "player = blue" assumptions that must become per-coalition.

Markers: **[DIFF]** the plan says something else. **[BUG]** the source does something its own comments say it should not. **[PILLAR]** a design pillar overrides the source here.

---

## 1. Where the source differs from the plan

### 1.1 Differences that change behaviour (decide before porting)

| # | Plan says | Source does | Where | Proposed handling |
|---|---|---|---|---|
| D1 | `InterdictReinforcements` plans against enemy convoys and cargo ships (8.2 item 4, 10.4) | **[BUG]** `ObjectiveFinder.convoys()` and `cargo_ships()` read **the planning coalition's own** transfers (`coalition_for(self.is_player).transfers`) and ask for those travelling to the *hostile* end of each front. A side never sends its own convoy to an enemy base, so both lists are always empty. Convoy interdiction and anti-shipping are never planned in dev | `objectivefinder.py:223-239` | **[PILLAR 2]** Port with the opponent's transfers. This is the one fix the logistics pillar depends on |
| D2 | `ReduceEnemyFrontLineCapacity`: strike ammo depots when enemy deployable / own capacity > 1.5 (8.2 item 6) | **[BUG]** `worth_destroying_ammo_depots` computes both numbers for the **planning side's own** CP (`units_deployable(state, own player)` / `unit_cap(state, own player)`), so the ratio is ≤ 1 and the test never passes. `enemy_has_ammo_dumps` wraps a generator in `bool()`, which is always true. `AttackBuildings` skips ammo depots on purpose. Net effect: the AI never strikes ammo depots | `capturebase.py:33-50`, `attackbuildings.py:14` | Port the intended rule (enemy deployable at the enemy CP / own capacity at the own CP > 1.5), behind a `rc_config` switch for fidelity tests. See open decision A |
| D3 | STRIKE, OCA and DEAD packages get "(+ tanker)" (8.2 table) | The tanker is proposed with `EscortType.Refuel`, but `check_needed_escorts` only ever sets `AirToAir` and `Sead` in a `defaultdict(bool)`. `needed_escorts[Refuel]` is always false, so the tanker flight is never planned | `packagefulfiller.py:132-143, 230-240`; proposals in `strike.py`, `oca.py`, `dead.py`, `motorpool.py` | Port as written (no auto tankers). Theater refuelling (`PlanRefueling`) still works |
| D4 | Squadron choice: "the closest capable squadron with free aircraft, primary task before secondary" (8.3) | A single score, lowest first: `(0 if squadron.primary_task == task else 1) + distance_NM / primary_task_distance_factor + aircraft_priority_index / priority_list_length`. With the default factor 75, a primary-task squadron 75 NM farther ties with a secondary-task one. Details in 10.2 | `airwing.py:61-111` | Port the score |
| D5 | Front capacity `15 + 12 × ammo depots` (8.4) | The multiplier is the number of **alive ammo-depot statics**, summed over all ammo TGOs of the CP (`ammo_depot.alive_unit_count`), not the number of depot objectives. One ammo objective can hold several buildings | `controlpoint.py:1213-1246` | Port as written; "stocked" (plan 10.5) then applies per building |
| D6 | Battle impact "per front", symmetric wording (8.6) | Evaluated **once per front from the blue CP's side**, using **only blue's stance** (`cp.stances[enemy_cp.id]` for `cp in player_points()`). Red's stance never enters the result. "Units alive" is all armour at the CP (`base.total_armor`), not the deployed part | `missionresultsprocessor.py:208-335` | Decided (1.4 B): each side is judged by its own stance |
| D7 | Target-area check: "if inside, the task fails **and** the SAM goes into `threatening_air_defenses`" (8.2) | Every SAM/ship whose **full** threat range covers the target is appended to `threatening_air_defenses`, whether or not the task is blocked. The task is blocked only if the **weighted** range covers it. Every detector whose detection range covers the target is appended to `detecting_air_defenses`, even with `ignore_iads=True` | `packageplanningtask.py:188-224` | Port as written. It makes `DegradeIads` plan DEAD against more sites than the plan implies |
| D8 | `PlanAntiShip`: "ANTISHIP × size (+1 flight if radar), ESCORT 2, SEAD 2 if radar" | With a radar ship: size is forced to 4 and the task proposes ANTISHIP 4 + ESCORT 2, then **again** ANTISHIP 4 + ESCORT 2, then SEAD 2 (two strike flights and two escort flights). Without radar: ANTISHIP size + ESCORT 2. Precondition: the ship is in `threatening_air_defenses` **or** is a carrier/LHA group | `antiship.py` | Port as written |
| D9 | IADS buildings are strike targets "only with advanced IADS" (8.2 item 8) | The gate is the **Skynet plugin option** (`settings.plugin_option("skynetiads")`), not the advanced-IADS flag | `objectivefinder.py:121-126` | Runtime has no Skynet. Use "MANTIS uses comms/power/command nodes" as the gate |
| D10 | Vulnerable CPs: "with chance 20 % the range counts as 0" (8.2) | `randint(1, 100) < opfor_autoplanner_aggressiveness`: 19 % at the default 20, rolled **per CP, per planning pass**, red only | `objectivefinder.py:186-193` | Port; make it per coalition (section 11) |
| D11 | The plan treats `vulnerable_control_points` as one list | Two different things share the name. `ObjectiveFinder.vulnerable_control_points()` = **friendly** CPs that need BARCAP. `TheaterState.vulnerable_control_points` (the persistent list) = **enemy or neutral** CPs with no capture-blocking battle position, or fleets: the air-assault targets | `objectivefinder.py:171`, `theaterstate.py:187-191` | Name them `barcap_cps` and `air_assault_targets` in Lua |
| D12 | Not mentioned | `Player.NEUTRAL` exists in dev: a third coalition (`game.neutral`), neutral control points, air-assault targets include neutral CPs, capture triggers handle them | `theater/player.py`, `objectivefinder.py:310-331`, `triggergenerator.py:260` | Black Sea has none. Export `owner = "neutral"` and keep the code paths |
| D13 | Results order: "front-line losses → convoy/cargo-ship/airlift losses → motorpool losses" (7) | Order is air → pilot experience → front line → **motorpool** → convoy → cargo ship → airlift → ground objects → runways → battle impact → captures → carcasses | `missionresultsprocessor.py:26-56` | Port in source order |
| D14 | Risk: "Retribution … uses shapely threat polygons. Use circle threat models" (19) | The threat zones **are** unions of circles: one per enemy CP (BARCAP reach) and one per air-defence group. Circles in Lua are exact, not an approximation. Polygons only matter for Retribution's navmesh routing, which MOOSE replaces | `threatzones.py:164-267` | Lower risk than stated |
| D15 | `MAX_COMBAT_GROUP_PER_CP = 10` listed as a rule (8.4) | Defined, never used | `ai_ground_planner.py:17` | Do not port |

### 1.2 Smaller differences and details the plan leaves out

- **Strength recovery** (`game.py:351-356`): front position update and `+0.2` run only when the turn was **not skipped**. `ENEMY_BASE_STRENGTH_RECOVERY = 0.05` (`game.py:85`) is defined and never used.
- **`refund_outstanding_orders`** (`coalition.py:201`): the guard is `if self.player and not automate_aircraft_reinforcements`. `self.player` is a `Player` enum, always truthy, so the blue setting gates refunds for red too. No effect once the converter forces automation on.
- **Front minimum distance**: `FRONTLINE_MIN_CP_DISTANCE = 5000` m (`frontline.py:20`). With one side's strength at 0 the front sits 5 km from that CP.
- **Runway repair** takes **4 turns** after it is ordered (`controlpoint.py:326-336`); damage during repair resets it.
- **Procurement requests are a set** (`OrderedSet` of frozen dataclasses): identical requests (same target, task, number, heli) collapse into one.
- **`purchase_aircraft`** also refuses a squadron when `expected_size_next_turn + n > expected_pilots_next_turn` (pilot limits on) (`procurement.py:199-204`).
- **Ground recruiting needs a factory** after turn 0 (`controlpoint.py:694-704`). On turn 0 any CP that can deploy ground units may recruit, which is why turn-0 orders exist everywhere.
- **Divert fields are never assigned**: `find_divert_field` compares a `Player` enum to a bool (`packagebuilder.py:111`). Irrelevant for MOOSE.
- **`TheaterState.clone()`** copies `enemy_battle_positions` with `dataclasses.replace`, which makes a new `BattlePositions` object that still **shares the two inner lists**. `eliminate()` therefore survives backtracking. Port as written (share the lists).
- **Campaign version**: Black Sea is `10.7`; dev's `CAMPAIGN_FORMAT_VERSION` is `(10, 9)` (`game/version.py:193`). It loads without complaint.
- **`settings.py:172`** maps "Fog of war" → `Views.Allies` as the plan says, but the **default** of `map_coalition_visibility` is `Views.All`. The converter must set it.

### 1.3 Converter findings on this PC (plan 5.2)

- Python 3.11.18 in `.venv` (created with `uv`), all of `requirements.txt` installed, including the pinned pydcs fork.
- **134 factions** load here (the plan saw 132 on Linux), none fail.
- pydcs **finds the DCS install** (`D:\DCS World`), so payloads resolve from DCS itself. One mod payload file there (`CoreMods\aircraft\F-100D\UnitPayloads\F-100D.lua`) is a script, not a payload table; pydcs logs an error for it on every aircraft type. Harmless; the converter logs it once.
- The headless test never called `inject_custom_payloads` (`qt_ui/main.py:46`), so Retribution's own `resources/customized_payloads` were not registered. `converter/generate.py` registers them as the fallback directory, as the GUI does.
- The test script needs **absolute** paths (it `chdir`s into the source after inserting a relative path).
- `retmissionsave\black_sea.yaml` and `resources\campaigns\black_sea.yaml` differ only in line endings; the two `.miz` files are byte-identical.
- **Generation is not repeatable**, even with a fixed `random` seed: Retribution picks from sets of unit-type classes (order follows memory addresses) and its ids are `uuid4`. Two runs give the same structure (17 CPs, 217 objectives, 35 squadrons) but different SAM layouts, orders and ids. Tests must use a saved data file as the fixture, not regenerate.
- Retribution warns `IL-78MD is neither a compatible squadron or a known aircraft type` for Black Sea: the campaign yaml's red transport squadron at Anapa names an aircraft dev does not know, so that squadron is skipped.
- The `.retribution` save input works on this PC: `testsave.retribution` (turn 2) converts and loads in Lua 5.1.
- Turn 0 leaves **every CP with pending ground orders** and 0 armour (confirmed). Budgets after turn-0 procurement: blue ≈ 450–610, red ≈ 20 (from 2000 each).

### 1.4 Owner decisions (2026-11-11)

The owner answered "fix everything, follow the plan". Recorded here so the Lua port follows them; each has a switch in `rc_config` (`RC.config.fixes`), default on, so a "faithful to dev" run stays possible for the planner comparison (plan rule 16.9).

- **A. Dead commander branches: fixed in the port.**
  - **D1** (`fixes.convoyInterdiction`): `InterdictReinforcements` plans against the **enemy's** convoys and cargo ships.
  - **D2** (`fixes.ammoDepotStrikes`): `worth_destroying_ammo_depots` compares the **enemy's** deployable units with **own** front capacity (> 1.5).
  - **D3** (tankers proposed with `EscortType.Refuel`): fixed too. A tanker is added when the package's route is longer than the squadron aircraft's combat range allows without refuelling; until fuel planning exists (Phase 4) the rule is "target farther than 60 % of `maxMissionRange`".
- **B. Battle impact (D6): each side is judged by its own stance** (`fixes.battleImpactOwnStance`). RETREAT is a strong defeat for the side that retreats; a win while DEFENSIVE/AMBUSH is capped at 0.1 for that side.
- **C. Strength recovery for both sides**: as the plan says (section 7).
- **Plan question 1**: one turn = 6 hours (`RC.config.turnMinutes = 360`).
- **Plan question 2**: F10 view is "Fog of war" (`optview_allies`). The converter forces it in the `.miz` whatever the Retribution setting says.
- **Plan question 6**: the server's `MissionScripting.lua` is desanitized (`io`, `lfs` available), so persistence can read and write. The runtime still logs a warning and runs without saving if they are missing.
- **Plan question 8**: Black Sea first; other campaigns in `resources/campaigns` can be converted the same way (coverage so far in section 1.5).

### 1.5 Converter coverage over all campaigns

`tools/convert_all.py` converts every campaign with its recommended factions. It is a coverage tool, not part of the normal workflow. One full data-only sweep ran: 54 of 68 converted, and the 14 failures were the two converter bugs below, now fixed. A second sweep with `.miz` output was stopped by the owner after 42 campaigns (all 42 converted and passed the `.miz` checks); the remaining 26 have not been re-run, and the runtime tests were run only on Black Sea and the owner's save.

- **No recommended start date** (10 campaigns, e.g. `afghanistan_full`, `nevada_full`): the converter now uses today's date, as the new-game wizard's calendar does, and logs a warning. Pass `--start-date` to choose.
- **A supply route from a base to itself** (4 campaigns, e.g. `scenic_route`, `operation_allied_sword`): ignored with a warning.

## 2. Turn order (plan 7)

### 2.1 `Game.finish_turn` (`game/game.py:302`)

1. `turn += 1`
2. `blue.end_turn()`, then `red.end_turn()` (`coalition.py:146`):
   1. `air_wing.end_turn()` → each squadron: relocate to `destination` if set → `replenish_lost_pilots` → `deliver_orders` (`squadron.py:256`)
   2. `budget += Income(game, player).total`
   3. `update_transit_network()`
   4. `transfers.perform_transfers()`
3. Every CP `process_turn` (`controlpoint.py:1111`): `ground_unit_orders.process` (delivery or new transfer order) → release parking → runway repair countdown → move carrier to `target_position`
4. `move_and_reparent_ships` (movable ship TGOs)
5. If not skipped: for each **blue** CP, each front `update_position()`, then `base.affect_strength(+0.2)`
6. If `turn > 1`: new weather/conditions

### 2.2 `Game.initialize_turn` (`:436`)

1. Win/loss check: a side with no control points loses (`check_win_loss` :422)
2. Bullseye, statistics
3. `compute_threat_zones`
4. `blue.initialize_turn`, `red.initialize_turn` (`coalition.py:173`): clear ATO → reset air wing (all pilots and aircraft untasked) → refund outstanding orders → clear procurement requests → transit network → `order_airlift_assets` → `plan_transports` → `plan_missions` (skipped on turn 0) → `plan_procurement`
5. Ground planner for every CP with a front (`GroundPlanner.plan_groundwar`)
6. Culling zones

`plan_missions` (`coalition.py:209`) = `TheaterCommander.plan_missions` then `MissionScheduler.schedule_missions` with `desired_player_mission_duration`.

### 2.3 `MissionResultsProcessor.commit` (`sim/missionresultsprocessor.py:26`)

air losses → pilot experience → front-line losses → motorpool losses → convoy losses → cargo-ship losses → airlift losses → ground-object and scenery losses → damaged runways → **front-line battle impact** → captures (+ `redeploy_units`) → carcasses. Battle impact runs **before** captures on purpose (source comment :46).

---

## 3. HTN planner and commander (plan 8.2)

### 3.1 Planner (`game/htn.py:71`)

Depth-first with a history stack of `(state, tasks_to_process, plan, methods)`.

- Primitive task: if `preconditions_met(state)` then `apply_effects(state)` and append to the plan; otherwise pop the history (backtrack). An empty history at that point raises in Python (cannot happen: a primitive is only reached through a compound that pushed).
- Compound task: take the next method from its generator (created on first visit, resumed after a backtrack). Push `(state.clone(), [task] + remaining, plan, methods)`, then prepend the method's tasks. When the generator is exhausted, pop; if the history is empty return `None`.
- The **plan list is shared** between a state and its pushed copy (`planning_state.plan` is passed by reference), so a task appended before a later backtrack stays in the plan. Port exactly; do not copy the plan.
- **Preconditions have side effects.** `PackagePlanningTask.preconditions_met` builds the package and reserves aircraft (`fulfill_mission`). A failed precondition has already released its aircraft and filed procurement requests.

`TheaterCommander.plan_missions` (`theatercommander.py:95`): build the state once, then loop `plan(state)` → execute every task → continue from `result.end_state`, until `plan` returns `None`. Because the root is a compound that yields its 12 methods in order, each loop iteration yields **one** primitive task (the first method that succeeds).

### 3.2 State (`theaterstate.py`)

Copied on clone (shallow): `barcaps_needed`, `active_front_lines`, `front_line_stances`, `vulnerable_front_lines`, `aewc_targets`, `refueling_targets`, `recovery_targets`, `enemy_air_defenses`, `enemy_convoys`, `enemy_shipping`, `enemy_ships`, `oca_targets`, `strike_targets`, `motorpool_targets`, `enemy_barcaps`. `enemy_battle_positions`: new dict, new `BattlePositions` objects, **shared inner lists**. `threat_zones`: same reference (replaced, not mutated, by `_rebuild_threat_zones`).

Not copied (shared): `threatening_air_defenses`, `detecting_air_defenses`, `vulnerable_control_points` (air-assault targets), `control_point_priority_queue`, `priority_cp`, `context`.

`from_game` (`:158`):

| Field | Built from |
|---|---|
| `barcaps_needed` | `finder.vulnerable_control_points()` → `ceil(mission_duration / barcap_duration)` rounds, ×2 for fleets |
| `active_front_lines`, `vulnerable_front_lines`, `front_line_stances` | every front (`theater.conflicts()`); stances start `None` |
| `aewc_targets` | every friendly **carrier** (not LHA) + the friendly CP farthest from enemy threat zones (off-map excluded) |
| `refueling_targets` | the friendly CP closest to enemy threat zones |
| `recovery_targets` | `{fleet CP: 0}` |
| `enemy_air_defenses` | alive `IadsGroundObject`s at enemy CPs |
| `enemy_ships` | alive `NavalGroundObject`s at enemy CPs |
| `enemy_convoys`, `enemy_shipping` | see D1 |
| `enemy_battle_positions` | per enemy **or neutral** CP: alive `VehicleGroupGroundObject`s, split into `blocking_capture` (< 3000 m from the CP) and `defending_front_line` |
| `vulnerable_control_points` | those CPs with no blocking position, or fleets |
| `oca_targets` | enemy `Airfield`/`Fob` with `total_present ≥ oca_target_autoplanner_min_aircraft_count` (20), nearest first |
| `strike_targets` | alive enemy `BuildingGroundObject`s, one per name, not the FOB structure, not IADS buildings unless D9, nearest first |
| `motorpool_targets` | enemy `MotorpoolGroundObject`s at CPs with a non-empty reserve, if `motorpool_enabled` and `motorpool_spawn_cap > 0`, nearest first |
| `enemy_barcaps` | all enemy CPs |
| `control_point_priority_queue` | enemy CPs: with an active front first (theater order), then the rest nearest first, isolated (no connections) last |

"Nearest first" = smallest distance to any friendly CP (`_targets_by_range`).

### 3.3 Root order (`tasks/compound/nextaction.py`)

Matches the plan: TheaterSupport, ProtectAirSpace, DefendBases, InterdictReinforcements, AttackBattlePositions, CaptureBases, AttackAirInfrastructure, AttackBuildings, AttackMotorpools, AttackShips, DegradeIads, RecoverySupport.

Details per compound:

- `TheaterSupport`: `PlanAewcSupport` (one method per AEW&C target), then `PlanRefuelingSupport`.
- `ProtectAirSpace`: one `PlanBarcap(cp, needed)` per CP with `needed > 0`.
- `DefendBases` → per active front `DefendBase`: `DefensiveStance`, else `RetreatStance`, else `PlanCas`.
- `InterdictReinforcements`: convoys, then cargo ships (D1).
- `AttackBattlePositions`: per enemy CP, `PlanBai` for blocking positions then defending ones; then `PlanArmedRecon` for the first two CPs of the priority queue that are not fleets.
- `CaptureBases`: per active front `CaptureBase` (`BreakthroughAttack`, else `DestroyEnemyGroundUnits` = `EliminationAttack` / `AggressiveAttack` / `PlanCas`, else `ReduceEnemyFrontLineCapacity`, D2); then `PlanAirAssault` per air-assault target.
- `AttackAirInfrastructure`: `PlanOcaStrike` per OCA target.
- `AttackBuildings`: `PlanStrike` per strike target that is not an ammo depot.
- `AttackMotorpools`: per motorpool `PlanMotorpoolAttack(BAI)`, else `(STRIKE)`.
- `AttackShips`: `PlanAntiShip` per enemy ship.
- `DegradeIads`: `threatening_air_defenses` in list order; then LORAD/MERAD sites sorted by `distance(priority_cp, site) − max_threat_range` (0 if no priority CP); then `detecting_air_defenses`. IADS objects get `PlanDead`, naval objects `PlanAntiShip`.
- `RecoverySupport`: `PlanRecovery` per fleet CP.

### 3.4 Primitive tasks (`tasks/primitive/*.py`)

All package tasks first fail if the side is blue and `auto_ato_behavior` is Disabled (`packageplanningtask.py:46`). "area" = `target_area_preconditions_met`. "common" = `propose_common_escorts`: SEAD_ESCORT 2 (Sead), ESCORT 2 (AirToAir), SEAD_SWEEP 2 (Sead). Flights with an escort type are optional (3.5); the rest are mandatory.

| Task | Preconditions, in source order | Effect | Flights |
|---|---|---|---|
| `PlanBarcap(cp, max_orders)` | `barcaps_needed[cp] > 0`; fulfil | `barcaps_needed[cp] -= 1` | BARCAP size. Purchase multiplier = `max_orders` |
| `PlanAewc` | blue needs `auto_ato_behavior_awacs`; **fulfil**; then target in `aewc_targets` | remove | AEWC 1, ESCORT 2 (mandatory). ASAP |
| `PlanRefueling` | blue needs `auto_ato_behavior_tankers`; fulfil; target in list | remove | REFUELING 1, ESCORT 2 (mandatory) |
| `PlanRecovery` | blue needs `auto_ato_behavior_tankers`; `recovery_targets[cp] ≥ aircraft_per_recovery_tanker (4) + MARGIN (4)`; fulfil | subtract that amount (no base effect) | RECOVERY 1 |
| `PlanCas(front)` | front in `vulnerable_front_lines`; enemy CP deployable > 0 **or turn 0**; fulfil | remove | CAS size, TARCAP 2 (AirToAir), SEAD_SWEEP 2 (**mandatory**, no escort type) |
| `PlanBai(position)` | position still in battle positions; area; fulfil | eliminate position | BAI `min(4, alive // 4 + 1)`, common |
| `PlanArmedRecon(cp)` | CP in priority queue; area; fulfil | remove from queue | ARMED_RECON size, common |
| `PlanConvoyInterdiction` | convoy in list; area; fulfil | remove | BAI 2, common |
| `PlanAntiShipping` | ship in list; area; fulfil | remove | ANTISHIP size, ESCORT 2 (AirToAir) |
| `PlanAntiShip(ship)` | in `threatening_air_defenses` or carrier/LHA group; area with `ignore_iads`; fulfil | `eliminate_ship` (rebuilds threat zones) | see D8 |
| `PlanStrike(tgo)` | in `strike_targets`; area; fulfil | remove | STRIKE `min(4, n // 2 + n % 2)`, common, tanker (D3) |
| `PlanOcaStrike(cp)` | in `oca_targets`; area; fulfil | remove | OCA_RUNWAY size **only if the CP is an airbase** (not a FOB); OCA_AIRCRAFT 2 if default start type is cold; common; tanker (D3) |
| `PlanMotorpoolAttack(mp, task)` | in `motorpool_targets`; rendered count > 0; area; fulfil | remove | BAI `min(4, n // 4 + 1)` or STRIKE `min(4, n // 2 + n % 2)` (+ tanker D3); common. `n = min(motorpool_spawn_cap, Σ reserve_armor_for(cp))` |
| `PlanDead(sam)` | in `threatening_` or `detecting_air_defenses`; area with `ignore_iads`; fulfil | `eliminate_air_defense` (rebuilds threat zones) | DEAD `min(4, alive // 2 + 1)`, common, SEAD 2 (Sead) if live radar SAM, tanker (D3) |
| `PlanAirAssault(cp)` | in air-assault targets and not a fleet; area; fulfil | remove | AIR_ASSAULT size, common |

Base effect of every package task (`packageplanningtask.py:54`): for each **carrier** a non-helicopter flight departs from, add the count of the first such flight to `recovery_targets[carrier]`.

- `get_flight_size` (:226): `random.choices([2, 3, 4], [fpa_2ship_weight, fpa_3ship_weight, fpa_4ship_weight])`, defaults 50/35/15.
- `asap`: a package containing AEWC is ASAP while the ATO has no AWACS package yet (:114-119).

### 3.5 Target-area check (`packageplanningtask.py:133-224`)

For every enemy air defence and ship (`enemy_air_defenses + enemy_ships`), with `d` = distance to the target:

1. Detection pass: if `max_detection_range > 0` and `d ≤ max_detection_range`, append to `detecting_air_defenses` (if absent). Always runs.
2. Threat pass (skipped with `ignore_iads`): candidates are sites with `d ≤ max_threat_range`, most overlap first. For each: `weighted = d − max_threat_range × (100 − aggressiveness) / 100 × factor`, factor 1.0 for LORAD/MERAD, 0.5 for AAA, 0.9 otherwise. If `weighted < 0` the target is threatened. **Every** candidate is appended to `threatening_air_defenses` (D7).
3. Result: not threatened.

Aggressiveness: `ownfor_autoplanner_aggressiveness` for blue, `opfor_autoplanner_aggressiveness` for red (both default 20).

### 3.6 Stance tasks (`tasks/frontlinestancetask.py`)

- `management_allowed`: always for red; blue needs `automate_front_line_stance`.
- Fails if a stance of **equal or higher** rank is already set in this pass (RETREAT < DEFENSIVE < AMBUSH < AGGRESSIVE < ELIMINATION < BREAKTHROUGH).
- Fails if the friendly CP has 0 deployable units.
- Balance = friendly deployable / enemy deployable, `inf` if the enemy has 0. Thresholds: BREAKTHROUGH ≥ 2.0 (and no enemy battle position blocking capture), ELIMINATION ≥ 1.5, AGGRESSIVE ≥ 0.8, DEFENSIVE ≥ 0.5, RETREAT always.
- Effect: `front_line_stances[front] = stance`. `BreakthroughAttack` also removes the front from `active_front_lines`.
- Execute: `friendly_cp.stances[enemy_cp.id] = stance`.
- AMBUSH is in the ranking and the group-size table but **no task ever sets it**; only the player can in the GUI.

Because `DefendBases` runs before `CaptureBases`, a front gets DEFENSIVE (balance ≥ 0.5) or RETREAT first, and is then upgraded by `CaptureBase` if the balance allows.

---

## 4. Package building (plan 8.3)

`PackageFulfiller.plan_mission` (`packagefulfiller.py:160`):

1. Split proposals into main flights (no escort type) and escorts.
2. For each main flight: if the air wing has **no squadron at all** that auto-assigns this task, mark it missing and stop, **without** a procurement request. Otherwise `plan_flight`; on failure mark missing and file `AircraftProcurementRequest(near, task, number × purchase_multiplier, heli)`.
3. If anything is missing: try the remaining flights only to file their requests, release all aircraft, return no package.
4. If no flight was planned, return no package.
5. Build the flight plans, then `check_needed_escorts` (:132): AirToAir if any flight's escorted waypoints cross the enemy **airbase** threat zone; Sead if they cross the **radar SAM** zone.
6. Plan each escort only if its type is needed **and** the air wing can plan it at all. A needed escort that cannot be filled scrubs the whole package (step 3).
7. Player packages may be forced ASAP (`auto_ato_player_missions_asap`).

`plan_flight` (:79): the procurement request's `near` is the mission target, except for the ESCORT of an AEWC/REFUELING package, where it is the primary flight's departure base.

`PackageBuilder.plan_flight` (`packagebuilder.py:43`): asks `air_wing.best_squadron_for(target, task, n, heli, this_turn=True)`. For AEWC/REFUELING/RECOVERY packages the escort is chosen relative to the primary flight's **departure base**. `heli` = the primary flight is a helicopter. Start type: the CP's required type (off-map = in flight), else the default.

`MissionScheduler.schedule_missions` (`missionscheduler.py:23`), per package in ATO order:

- BARCAP/TARCAP: TOT = max(earliest possible TOT, end of the previous CAP on the same target). On a naval CP two CAPs may overlap before the chain advances.
- ASAP packages: earliest possible TOT.
- AEWC: chained per target like CAP.
- Everything else: `earliest TOT + offset`, offsets spread evenly from 5 min to the mission length (60 min), each with ±5 min random error.
- RECOVERY: assigned afterwards from carrier landing times (landing − 10 min), at most 2 tankers within `desired_tanker_on_station_time / 2`.

Runtime mapping: the same offsets become `AUFTRAG:SetTime`. "Earliest possible TOT" needs a simple estimate (distance / cruise speed + start-up), since MOOSE builds the route.

---

## 5. Threat zones (`game/threatzones.py:164-267`)

Zones **projected by** a coalition (avoided by its enemy):

- **Airbases**: a circle around every CP the coalition owns. Radius = `min(cap_max_distance_from_cp + cap_engagement_range, 0.45 × distance to the closest enemy airfield within 2× that range)`. Modern doctrine: 40 + 50 NM.
- **Air defences**: per group of every TGO with a live anti-air unit: a circle at the TGO position with radius `min(group.max_threat_range(), max_threat_range setting = 200 NM)`, only if > 3 NM.
- **Radar SAMs**: same with `max_threat_range(radar_only=True)`.

`TheaterState._rebuild_threat_zones` recomputes them from `enemy_barcaps` and the remaining air defences each time the planner "eliminates" a SAM or ship.

`group.max_threat_range` (`theatergroup.py:241`) depends on launcher/tracker pairs (`game/data/radar_db.py`: `TELARS`, `TRACK_RADARS`, `LAUNCHER_TRACKER_PAIRS`): a launcher only counts while a matching track radar lives. The data file exports these tables and the per-unit ranges so Lua can recompute after losses.

---

## 6. Ground war (plan 8.4)

- Capacity: `min(perf_frontline_units_max_supply (60), 15 + 12 × alive ammo-depot statics)` (D5). Deployable = `min(capacity, total armour at the CP)`.
- `plan_groundwar` (`ai_ground_planner.py:159`): `ratio = min(capacity / total_armour, 1)`. For each unit type in dict order: class → role (TANK, APC, ARTILLERY, IFV, LOGISTICS, ATGM, SHORAD or AAA → SHORAD, RECON; other classes are skipped with a warning). `available = count × ratio`; a value between 0 and 1 becomes 1; clamp to what is left of the capacity; `round()` (Python banker's rounding: port with care); subtract from the remaining capacity. Split into groups: pick a **random connected enemy CP**, read the stance toward it (DEFENSIVE if missing), size 1 for SHORAD, else a random entry of the stance's size list that is ≤ available (1 if none). Stop when the capacity is used up.
- Group sizes and start distances: as in the plan (`:32`, `:44`).
- Reserve = armour − deployed, per type (`reserve_armor_for` :121); everything is reserve if the CP has no connected enemy CP.

Stance behaviour in DCS: section 10.3.

---

## 7. Economy and procurement (plan 8.5)

- **Income** (`income.py:25`): `(Σ cp.income_per_turn + Σ alive statics × REWARDS[tgo.category]) × multiplier`. Airfield 20, FOB 10, everything else 0. Multiplier: `player_income_multiplier` (blue) / `enemy_income_multiplier` (red). `REWARDS` as in the plan. Only TGOs whose category is in `REWARDS` count.
- **`spend_budget`** (`procurement.py:98`): runway repairs (each `RUNWAY_REPAIR_COST = 100`, stops when budget < 100) → `armor_budget = budget × ground_share`, the unspent part returns to the budget → `purchase_aircraft` with what is left.
- **Ground share** (:52): 0 if the faction has no front-line and no artillery units; 1 if it has no aircraft or no squadrons. Otherwise with `air = balance / 100`: `aircraft_value × air / (aircraft_value × air + armour_value × (1 − air))`; `balance / 100` if both values are 0. Values include present, ordered and in-transfer units. Balance: `auto_procurement_balance` (blue), `auto_procurement_balance_red` (red), both 50.
- **`reinforce_front_line`** (:144): loop while budget > 0: candidate CP → most needed class → random affordable unit → order 1.
- **Candidate** (:256): among own CPs with an active front and a ground-unit source: skip if `allocated.total ≥ capacity × frontline_reserves_factor / 100` (130; red has its own `_red` setting); pick the lowest `allocated.total`. If none: among own non-isolated CPs that can recruit: skip if `allocated.total ≥ reserves_procurement_target` (10; `_red` for red); pick the lowest.
- **Most needed class** (:166): over the classes the faction has, with a doctrine ratio > 0: `fulfilment = cost share at this CP / desired ratio`; skip classes at or above their ratio; pick the lowest fulfilment; TANK if none. Modern weights (`doctrine.py:158`): TANK 3, ATGM 2, APC 2, IFV 3, ARTILLERY 1, SHORAD 2, RECON 1. `for_unit_class` (`doctrine.py:13`) normalises them: desired ratio = weight / sum of weights (TANK = 3/14).
- **Affordable unit** (:127): from front-line ∪ artillery units of that class with `price ≤ budget`; if the faction has none of the class, from all of them; random choice.
- **`purchase_aircraft`** (:213): for each request, squadrons from `air_wing.best_squadrons_for(..., this_turn=False)` that can provide pilots, have unclaimed parking ≥ n and aircraft capacity; squadrons at **unthreatened** bases first. First squadron that passes the pilot check and price gets `pending_deliveries += n`.
- **Deliveries**: aircraft at the squadron's `end_turn` (orders beyond free parking are cancelled and refunded). Ground units at `ControlPoint.process_turn` (10.1).
- **Pilots**: `min(squadron_replenishment_rate (4), squadron_pilot_limit (16) − active pilots)` per turn, when pilot limits are on.

---

## 8. Results, front and capture (plan 8.6)

- **Battle impact** (`missionresultsprocessor.py:208`): as the plan describes, with the D6 caveats. Constants: MINOR 0.1, normal 0.3, STRONG 0.5 (:17-19). The "> 3×" branch is unreachable as the plan notes. Delta 0 (no casualties, both alive) = stalemate, nothing changes.
- **Strength** (`base.py:42`): add, cap at 1.0; a result ≤ 0 becomes 0.0.
- **Front position** (`frontline.py:181-207`): progress from the blue CP = `blue_strength / (blue + red) × route_length`; 0 or full length if a side has strength 0; then kept ≥ 5000 m from each end. The route is the convoy route with both ends snapped to the CPs; a straight line if there is none.
- **Capture trigger** (`triggergenerator.py:183-258`): for `Fob` and `Airfield` CPs (not carriers), a 3000 m zone. Capture: **all** ground units of the owner outside **and** part of the attacker's ground forces inside. A second trigger handles recapture. Any live owner ground unit inside blocks capture, including motorpool vehicles (the source warns about this, `controlpoint.py:106`).
- **`ControlPoint.capture`** (`controlpoint.py:1034`): refund ground orders to the old owner → `retreat_ground_units` (to connected friendly CPs, weakest first by armour value, one unit at a time; if none, the armour is **sold and credited to the capturer**) → `retreat_air_units` (per squadron: nearest operational friendly airfield within 2× max mission range with room and matching base type; fallbacks; aircraft that do not fit are **sold and credited to the capturer**) → release parking → clear TGOs that are not capturable → new owner → strength 0 → rebuild front lines → IADS update and TGO rotation.
- **`redeploy_units`** (:337): if the captured CP has an enemy neighbour, pull armour from friendly CPs reachable through friendly connections that have armour, least-exposed first. Each gives `int(count × max(0, 1 / (its fronts + 1) − (reserves − 1) / its armour))` per type, and the same share of its pending orders. Stop once the captured CP holds more than `frontline_reserves_factor × deployable` (the factor is used raw here, 130, so in practice this never stops early).
- **Carrier, LHA and off-map** CPs override `capture` and cannot be captured.

---

## 9. IADS (`theater/iadsnetwork/`)

- Built at `begin_turn_0` → `iads_network.initialize_network(ground_objects)`.
- Roles by group task (`iadsrole.py`): LORAD → `SamAsEwr`; MERAD and SHORAD → `Sam`; EWR, navy, carriers, AAA → `Ewr`; point defence → `PD`; comms → `ConnectionNode`; power → `PowerSource`; command centre → `CommandCenter`; everything else `NoBehavior`. `PD` and `NoBehavior` do not participate.
- Connection ranges: comms 15 NM, power 35 NM.
- Basic mode (Black Sea, no `iads_config`, `advanced_iads` false): nodes without comms/power/command links. Black Sea produces 141 nodes.
- The data file exports each participating group with its role and connections, per plan 5.3.

---

## 10. The three "read" gaps

### 10.1 Transfers (`game/transfers.py`, `groundunitorders.py`, `theater/transitnetwork.py`)

**Where transfers come from.** Only from ground purchases. `GroundUnitOrders.process` (`groundunitorders.py:56`), run for every CP at the end of the turn:

1. Find the source: on turn 1 (the reaction to turn 0) the destination itself; else the destination if it can recruit (has a live factory); else the friendly CP that can recruit with the cheapest transit path; else none → refund everything.
2. If the source is the destination: the units join `base.armor` at once.
3. Otherwise: the units are commissioned at the source and a `TransferOrder(source, destination, units)` is created (`new_transfer` takes them out of the source's armour again and arranges transport).

There is no AI logic that moves existing units between bases, except `redeploy_units` after a capture (direct, no transport) and retreats.

**Transit network** (`transitnetwork.py:155`), per coalition, rebuilt at turn start and end: for each owned CP, **road** links to connected friendly CPs; **shipping** links along shipping lanes where no road link exists; **airlift** links between every pair of owned CPs with an operational runway that have no other link. Path cost per link: road = distance, shipping = 2 × distance, airlift = 3 × distance. Shortest path by cost (Dijkstra).

**One leg per turn.** `plan_transports` (:742), at turn start: drop transfers that cannot complete (current position captured, or no path), then for each transfer without transport: first hop of the shortest path → road: join the `Convoy` for that origin/next-stop pair (one convoy per pair, shared by all transfers on that leg); shipping: the `CargoShip` likewise; airlift, or `request_airlift`: `AirliftPlanner` builds TRANSPORT flights. `perform_transfers` (:725), at turn end: drop uncompletable transfers, move every transfer with a transport to its next stop, disband completed ones into the destination's armour, then disband **all** convoys and ships (they are rebuilt next turn).

**Airlift** (:271-391): squadrons with the TRANSPORT task at friendly airfields, nearest to the pickup first. Capacity: 1 unit per helicopter, 2 per plane. Helicopters only if every leg ≤ 100 NM. A transfer larger than one flight is split. `order_airlift_assets` (:770) files TRANSPORT procurement requests: 4 aircraft at a factory CP that feeds a CP reachable only by air, 2 at the main hub (the factory CP with the most parking), bought in pairs, limited by free parking.

**Interruption**: a transfer whose next stop was captured is cancelled; its units disband at the current position if still friendly, otherwise they are destroyed (no escape route is implemented for any transport type).

**Losses**: convoy losses remove single units from the transfers in the convoy; a sunk cargo ship kills everything aboard; a lost airlift flight kills its cargo.

**What the runtime keeps** (plan 8.7): the decisions (what is bought for which CP, which source feeds it, the path and link type per leg, convoy sharing per leg, airlift as the last resort). **What it replaces**: "one leg per turn" becomes travel time along the route geometry (section 10 of the plan), and convoys persist instead of being rebuilt each turn.

### 10.2 `AirWing.best_squadrons_for` (`squadrons/airwing.py:61`)

1. Candidate bases: `ObjectiveDistanceCache.get_closest_airfields(location).operational_airfields`, i.e. every CP with an operational runway, nearest to the target first, filtered to the planning side's own.
2. At each base, squadrons that pass `can_auto_assign_mission` (`squadron.py:360`):
   - not a fixed-wing squadron at a FOB/FARP;
   - the task is in the squadron's `auto_assignable_mission_types`;
   - with `this_turn`: `untasked_aircraft ≥ size` and enough available pilots;
   - ESCORT / SEAD_ESCORT: helicopter packages take helicopters or LHA-capable aircraft only; other packages never take helicopters;
   - a helicopter package gets no REFUELING;
   - distance from the squadron's base to the target ≤ `max(aircraft.max_mission_range, max_mission_range_planes = 150 NM)` (helicopters: `max_mission_range_helicopters = 100 NM`), unless `ignore_range`.
3. Final order: ascending `int(primary_task != task) + distance_NM / primary_task_distance_factor (75) + aircraft_priority_index / len(priority_list)`, where the priority list is `AircraftType.priority_list_for_task(task)` extended with any capable type not already in it.

`best_squadron_for` takes the first. Procurement uses the same list with `this_turn=False`.

Runtime extension from the plan (base out of fuel or weapons, turnaround) becomes extra rejections in step 2.

### 10.3 Stance behaviour (`missiongenerator/flotgenerator.py`)

Constants (:55-70): `RETREAT_DISTANCE 20000`, `BREAKTHROUGH_OFFENSIVE_DISTANCE 35000`, `AGGRESIVE_MOVE_DISTANCE 16000`, `FIGHT_DISTANCE 3500`, `RANDOM_OFFSET_ATTACK 250`, `INFANTRY_GROUP_SIZE 5`. All moves are skipped if `perf_moving_units` is off. Waypoints are on-road only with `perf_frontline_units_prefer_roads`. "Forward" is the front's heading toward the enemy.

Every group first gets a **reform waypoint** 50 m forward with a hold. For tanks, IFVs, APCs and ATGMs in DEFENSIVE or AGGRESSIVE the hold lasts until the earliest CAS time on target of the **opposing** side (so they do not move before the enemy's CAS can arrive); otherwise 0.

| Role | DEFENSIVE | AGGRESSIVE | ELIMINATION | BREAKTHROUGH | RETREAT |
|---|---|---|---|---|---|
| Tank, IFV (:404) | hold | attack the nearest enemy group (waypoint at it ± 250 m, `AttackGroup`), then move to the enemy CP if it is ≤ 16 km away, else 16 km forward | attack the 3 nearest enemy groups in turn, then the enemy CP if ≤ 16 km | move to the enemy CP if ≤ 35 km, else 35 km forward | fall back |
| APC, ATGM (:495) | hold | follow: enemy CP if ≤ 16 km, else 16 km forward | same | same | fall back |
| Artillery (:334) | hold; fire at a point (`FireAtPoint`, `size × 10` rounds, radius 100 m) at a random minute 1–45; when any unit is damaged, fall back 6.7 km | same | same | same | fire once, then fall back |
| SHORAD, logistics, recon | no task (stay at the start position) | same | same | same | fall back |

- **Fall back (RETREAT)** (:565): to the own CP (random point within 250–500 m) if it is ≤ 20 km away, else 20 km to the rear; then a point 10 m forward so the group faces the enemy. Applies to every role.
- **Morale** (:581), for every tank/IFV/APC/ATGM group of more than one unit in a non-retreat stance: hold at the last waypoint; when group life drops below a random 51–76 %, go to a retreat waypoint 2.5 km to the rear.
- **AMBUSH** has no branch of its own: it behaves like DEFENSIVE with smaller groups.
- **Infantry** (:217): each vehicle group may get an infantry group of up to 5 (and a 50 % chance of a MANPADS with `manpads` on) within 250 m. They are not part of the armour count.
- Artillery targets: the nearest enemy group in range (`get_artillery_target_in_range` :708).

Port: the table maps to raw routes (`Controller:setTask` with a mission task) or ARMYGROUP missions; the morale and artillery fallback triggers become scheduled checks on group life.

---

## 11. "Player = blue" assumptions to remove (plan 8, pillar 6)

| Where | Assumption | Per-coalition form |
|---|---|---|
| `game.py:351-356` | Only blue CPs recover strength (+0.2) and update front positions | Both sides (plan section 7); see open decision C |
| `objectivefinder.py:186` | Only red randomises the airbase threat range | `aggressive_range_chance[side]` |
| `packageplanningtask.py:215` | `ownfor_` vs `opfor_autoplanner_aggressiveness` | Already two settings: map blue/red |
| `packageplanningtask.py:46`, `aewc.py`, `refueling.py`, `recovery.py` | Blue-only auto-ATO switches | Forced on by the converter for both |
| `frontlinestancetask.py:28` | Blue stance automation switch | Forced on |
| `coalition.py:227-234` | Blue-only procurement switches | Forced on |
| `procurement.py:79, 270, 309` | `auto_procurement_balance`, `frontline_reserves_factor`, `reserves_procurement_target` have `_red` twins | Already per side |
| `income.py:27` | `player_` / `enemy_income_multiplier` | Already per side |
| `missionresultsprocessor.py:208` | Battle impact from blue's side only | Each side by its own stance (1.4 B) |
| `missionscheduler` / `packagefulfiller.py:257` | Player packages forced ASAP | Not used: players are not in the ATO (plan section 12) |
| `flotgenerator.py:145` | JTAC only for blue | Runtime decision, both sides if wanted |

The converter forces these `Settings` fields on before generation: `automate_runway_repair`, `automate_front_line_reinforcements`, `automate_aircraft_reinforcements`, `automate_front_line_stance`, `auto_ato_behavior_awacs`, `auto_ato_behavior_tankers`, and sets `auto_ato_behavior` away from Disabled.

---

## 12. Line references in plan 8.1

All line numbers in the plan's source map were opened and match the dev source, including: `game.py` 302/363/436, `coalition.py` 146/173/209/220, `mizcampaignloader.py` 42/108, `faction.py` 197, `factionloader.py` 39, `theatergroundobject.py` 663, `htn.py` 71, `theatercommander.py` 95, `theaterstate.py` 119/158, `packagefulfiller.py` 132/160, `packagebuilder.py` 43, `missionscheduler.py` 23, `airwing.py` 61, `threatzones.py` 215, `ai_ground_planner.py` 32/44/121/159, `flotgenerator.py` 534, `procurement.py` 52/98/166/213/256, `income.py` 25, `config.py` 4/6, `controlpoint.py` 103/1034/1194/1427/1805, `missionresultsprocessor.py` 26/208/337, `debriefing.py` 171, `triggergenerator.py` 183/219, `frontline.py` 90/191, `base.py` 42, `transfers.py` 725/742, `squadron.py` 256/262, `doctrine.py` 132/158, `persistency.py` 332/425, `campaign.py` 64/140, `start_generator.py` 58/129, `settings.py` 172, `luagenerator.py` 415.
