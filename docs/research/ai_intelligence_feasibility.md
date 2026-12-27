# Smarter AI by doctrine: what the new Foothold, Pretense and Breakwater A2A offer (November 2026)

The owner asked for a study: read the new Foothold, all of Pretense and the Breakwater A2A script, then say how feasible it is to make our AI feel more intelligent with them, with each side acting by its faction's doctrine. This was a study. The owner then asked for all five steps, "our own, using parts of everything"; they are built in 0.4 pre-release 3 (`rc_gci`, `rc_ops`, see the CHANGELOG), stubbed tests only.

## What was read

| Source | File | Size | Notes |
|---|---|---|---|
| Foothold, new | `zoneCommanderv2.lua` (from the owner's WinRAR extract, dated 26 Nov) | 117,185 lines | A copy is in this session's scratchpad. The WinRAR temp folder disappears when WinRAR closes. Against our older `Foot/zoneCommanderv2.lua` it has 58 new functions. |
| Pretense | `Pretense/pretense_compiled.lua`, `Pretense/init.lua` | 15,862 + 4,715 lines | The MIST copy was not read; it is only a library. |
| Breakwater A2A | `Saved Games/DCS/Missions/414TrainingRedux/414Scripts/BreakwaterA2A.lua` | 1,575 lines | The owner's own MOOSE script. |

**What was read closely, and what was not.**
- **Foothold:** its `Director` (lines 71882 to 97408), which holds all the decision making, was read closely. `BattleCommander`, `GroupCommander` and the mission and logistics commanders were only surveyed by function. Of the new functions, most deal with blue package CAP cover, red CSAR and runway objectives.
- **Pretense:** read in full were `ZoneCommand` (build and mission choice), `BattlefieldManager`, `GroupMonitor`, the tactics in `TaskExtensions`, `CarrierCommand`, and the structure of `init.lua`. The player systems (missions, CSAR, JTAC, GCI, menus) were skimmed.
- **Breakwater:** read in full.

**Licences.**
- Foothold has no licence text.
- Pretense allows personal use but asks that modified versions are not shared.
- Breakwater is the owner's own script.

So, as before, nothing from Foothold or Pretense is copied. Each idea below would be our own Lua on our state and on MOOSE calls that exist in `Moose_.lua`. Breakwater's code could be reused directly.

## Verdict

**Feasible, and most of the value is in two places.**

1. **Breakwater's GCI layer is the biggest gain in how the AI feels, and it has the most to do with doctrine.** Today our fighters fly a MOOSE CAP and leave the fight to the DCS AI. Breakwater shows how to make them fight in a recognisable way: a commit range, a vector onto a collision course, a hand-off to the jet's own sensors, maneuvers (drag, split, bracket, beam, low), and SEAD flights that go weapons free only near their target. These map directly onto real differences between doctrines (see the table below). It is the riskiest item, though, because it overrides routes on groups that MOOSE also controls. It must be proven in DCS.
2. **Foothold's operation layer makes the commander look like it has a plan.** It has typed operations, feints, reassessment and redirection, a gate that holds CAS until SEAD flies, attack packages that launch only once their CAP is on station, and learning from outcomes. All of this is pure planning logic, which our stubbed tests can check, and it fits around Retribution's HTN as our existing Foothold rules do.

**Pretense adds little to the decision making.** Each zone picks a random valid build, weighted by bias; a priority zone is redrawn every 30 min; and zone modes follow distance to the front. We already do more than that. Two small things are worth taking: its group monitor's stuck-vehicle and out-of-weapons handling, and its per-role DCS options (for example missile attack range).

## What we already have (no need to redo)

- **From Retribution:** the HTN planner, with its packages, escorts and threat zones.
- **From Foothold, in pre-release 2:**
  - main effort with hysteresis;
  - counter-attack;
  - the defensive plan;
  - air posture (CONSERVE and PRESSURE);
  - SHAPE and ASSAULT air phases per front;
  - stance holds;
  - launch order by doctrine;
  - player pressure, loss memory and hunters.
- **Our own:**
  - six doctrine personalities in `rc_personality.lua`: airland, deep_battle, preemptive, umbrella, fires, plus neutral retribution. They are guessed from the faction.
  - the forward AWACS with an escort.

**The gap:** every personality knob is strategic or operational. None of them changes how a flight fights once it is airborne.

## What each source has that we do not

### Foothold, new Director

| Feature | Where | What it does |
|---|---|---|
| Operation doctrines | `_pickDoctrine`, `RED_PACKAGE_ROLE_WEIGHTS` | Each attack is one of six types: suppression, isolation, air_assault, ground_push, counterattack or probe. Each type has its own role weights (SEAD, CAP, CAS by plane, CAS by helicopter, runway strike, anti-ship, artillery, surface). The type is drawn by weight from what the target offers: SEAD targets, a runway, an open ground route, player pressure. |
| Campaign strategy | `_selectCampaignStrategy` | A side-wide aim, reviewed over time: air_supremacy, economic_pressure, island_campaign, breakthrough or counterpunch. It biases which operation types get picked. |
| Region intent | `_regionIntent` | Each region gets a label such as defend, consolidate, prepare_assault, counterattack_foothold, reduce_remnant or expand_control. The labels feed target choice. |
| Learning | `_doctrineSelectionWeight`, `_roleOutcomeSelectionWeight` | Outcomes are scored as success, partial or failure, with decay. An operation type's weight is scaled by 0.75 to 1.35 by its record and lowered for recent repeats. Each role within a type is scaled by 0.8 to 1.2. |
| Phases | `_updateOperation` | Each operation runs feint, shape, assault, then exploit, with deadlines. Assault starts only when shaping has settled and CAP cover is up; without CAP cover the operation is contained. |
| SEAD gate | `_updateSeadCasGate` | Fixed-wing CAS waits while a long-range SAM within 45 NM of the target lives and no SEAD is airborne. It gets at most 2 SEAD attempts, then falls back to ground forces. |
| Package CAP protection | `_redPackageCapFeasibility` and related | Attack flights are held, or cancelled when unprotected, until their CAP is on station. The CAP need follows players' air activity near the target. |
| Feint, second axis | `_pickFeintCandidate`, `_considerSecondaryAxisReserve` | With 4 or more players, a feint at a target at least 3 hops away goes first. The main attack follows after a delay. |
| Reassessment | `_reassessOperation` | Every 90 s, after the first 3 min: redirect the unlaunched part of an operation to a better target once, after 2 confirmations, if players shifted, losses were bad or the target was reinforced. Keep or release a conditional reserve. |
| Air posture, wider | `_airPostureCandidates` | Four postures: conserve, disperse, pressure and concentrate, scored from losses, serviceability, runway damage, fronts and players. Reactions are graded standdown, limited or full. |
| Ground release | `_updateGroundRelease` | Ground groups are released by role limits, with route exposure to players counted. |

### Pretense

| Feature | What it does | Worth it? |
|---|---|---|
| `ZoneCommand:chooseBuild` | Random pick, weighted by bias, among the valid upgrades, defences, repairs and missions. | No: our planner is richer. |
| `BattlefieldManager` | Ranks distance to the front through the neighbour graph. Modes: front zones normal, the second line supply, deeper export. A random enemy front zone is the priority, redrawn every 30 min with stickiness. Random boost. | Already covered by our main effort and convoys. |
| `GroupMonitor` | Sends flights home when out of weapons. A helicopter engages what it sees within 2 km and leaves after 5 min with nothing. Stuck-vehicle detection for ground groups. | **Yes, the stuck detection**: our convoys have only a 3 h timeout. |
| `TaskExtensions` | Sets per-role DCS options: missile attack at MAX_RANGE, EVADE_FIRE, no jettison, RTB when out of ammo. | **Yes, as doctrine knobs** (see below). |
| `CarrierCommand` | Support and strike calls from the carrier, and its navigation. | No: we have our own. |

### Breakwater A2A

| Feature | What it does |
|---|---|
| GCI commit | Fighters return fire only, with no engage task, until the nearest blue fighter is inside a commit range of 40 to 60 NM plus 15 to 20 %. Then the whole picture commits at once. |
| Vectoring | A collision-course intercept point, refreshed every 30 s until 30 NM, or until the group has blue on its own sensors or from an AWACS by datalink. After that the AI is left alone so a missile shot is not broken. |
| Maneuvers | Drag (decoy turns cold), split, bracket (pincer), beam (notch) and low (dive to 1,000 to 3,000 ft), flown weapons hold for 30 to 60 s, then vectored in. |
| Human error | Groups are off their slot, heading and speed by small amounts, so nothing flies too perfectly. |
| SEAD flights | Attack the SAMs in a set order, return fire only until 35 NM from the target SAM (15 % of flights go weapons free early), jam, defend themselves within 15 NM, egress and are removed. |
| Picture geometry | Azimuth, range, echelon, wall, ladder, vic and champagne formations. |

## Doctrine at the tactical level

Our six personalities would get a tactics block. These leanings are taken from the doctrines the profiles already cite.

| Personality | Fighters (Breakwater-style) | Packages (Foothold-style) | DCS options (Pretense-style) |
|---|---|---|---|
| **airland** (US/NATO) | Autonomous: little GCI, long commit (AWACS-fed), sweep ahead of packages, rare maneuvers | Suppression and isolation first; strikers wait for SEAD and CAP; feints common | Missile at NEZ or half range, ECM on lock |
| **deep_battle** (Soviet) | Tight GCI: no commit without the ground controller, vectors until hand-off, mass commits (whole picture), split and bracket | ground_push and air_assault; losses accepted; little reassessment | Missile at max range, salvo |
| **preemptive** (Israeli) | Long commit, early weapons free, aggressive bracket | isolation (runways) first, quick redirect, short shaping | Missile at NEZ |
| **umbrella** (Egypt 1973, Vietnam, Serbia) | Fighters stay under their own SAM cover; ambush from low and from behind; drag to pull enemy fighters into SAMs; short commit | probe and counterattack; strong defence; conserve | ECM always on, evade fire |
| **fires** (modern Russian) | GCI control, short commit, stays out of SAM reach | suppression by artillery, ground_push at a slow tempo | Stand-off missile range |
| **retribution** | As today | As today | As today |

A link to our IADS network: GCI needs radar coverage. If a side's commit decision only counts contacts seen by its own live EWR or AWACS, then a GCI-bound doctrine such as deep_battle loses effectiveness when its radars die. That is real doctrine, and it costs little, since the network is already modelled in `rc_iads`.

## Feasibility per item

Effort and risk are rough estimates. "Stub" means our stubbed tests can check it; "DCS" means only a DCS run can.

| # | Item | Effort | Risk | Checked by | Notes |
|---|---|---|---|---|---|
| 1 | Tactics block in each personality (commit range, GCI dependence, maneuver chance, missile range, ECM) | S | Low | Stub | Data only, until items 2 to 4 use it. |
| 2 | DCS options per doctrine on each flight: `CONTROLLABLE:OptionAAAttackRange`, `OptionECM`, `OptionEvasionOfARM`, `OptionRTBAmmo` | S | Low to medium | DCS | All four exist in `Moose_.lua` (lines 28130, 28026, 28002, 27956). MOOSE's OPSGROUP may reset some options when a mission starts, so set them after the mission's first waypoint. |
| 3 | GCI commit and intercept: a CAP flight with an enemy inside its commit range (seen by own EWR, AWACS or SAM radars) gets `AUFTRAG:NewINTERCEPT` (as our hunters already do) | M | Medium | Stub for the decision, DCS for the flight | MOOSE does the routing, so there is no clash with OPSGROUP. INTERCEPT is pursuit, not Breakwater's collision course. Hand-off is DCS's own. |
| 4 | Breakwater-style vectoring and maneuvers on our flights | L | **High** | DCS | Breakwater calls `GROUP:Route` on plain SPAWN groups. Ours are FLIGHTGROUPs under AIRWING and AUFTRAG, so a raw route fights MOOSE's state machine (it re-routes at the next waypoint or mission change). This needs a pause or detach step, or `AUFTRAG:SetMissionWaypointCoord` / `SetIngressCoordinate` before launch. Do 3 first. |
| 5 | SEAD weapons free near the target (return fire until N NM) | S to M | Medium | DCS | `seadApproach` in `rc_air` already shapes the approach. Add an ROE change by distance in the existing poll. |
| 6 | Operation types with role weights, picked by personality and by what the target offers | M | Low | Stub | It sits on top of the HTN: the HTN still lists the possible packages, and the operation type reweights launch order and which optional attacks are kept. That is how `taskWeights` works today. |
| 7 | Outcome learning per operation type and role (0.75 to 1.35, decaying) | S to M | Low | Stub | Needs one more saved table in `rc_persist`; the loss memory already records outcomes. |
| 8 | Strikers wait for their SEAD and CAP (package gate) | M | Medium | Stub for the plan, DCS for the timing | `AUFTRAG:AddConditionPush`, `SetPushTime` and `SetMissionHoldingCoord` exist (lines 91845, 91457, 92917). Packages then hold and push together, which also looks more organised from outside. |
| 9 | Feints and a second axis (with 4 or more players) | M | Low to medium | Stub | Uses the player count we already have for scaling. |
| 10 | Reassess and redirect the unlaunched part of a plan | M | Low | Stub | Our replan already runs between turns. This adds a 90 s check with 2 confirmations, so a plan does not flip-flop. |
| 11 | Stuck-vehicle detection for convoys and line groups (Pretense `GroupMonitor.isStuck`) | S | Low | Stub, DCS | Replaces waiting out the 3 h timeout. |
| 12 | Human error on formations, and spacing of package flights | S | Low | DCS | Cosmetic but noticeable. |

**Not taken:** Foothold's strategic budget and zone shop, campaign strategy for island regions, red CSAR, Pretense's random builds, and Pretense's player missions and GCI helper (the GCI helper is player support, not AI).

## Costs and limits

- **Performance.** The owner already saw lag from too many aircraft. Items 3 and 4 add a poll, and Breakwater's watchdog runs every 5 s for every tracked group. For us it would only cover CAP and intercept flights (at most `maxCapPackagesPerSide` × 2 groups), every 10 to 15 s, with the contact list built once per side per poll. Items 6 to 10 are planner-only and cheap.
- **MOOSE ownership of flights** is the main technical risk (item 4). Item 3 avoids it.
- **Detection realism.** Breakwater "knows where blue is". For doctrine to matter, commits should use only what the side's own radars see (`Controller.getDetectedTargets` on EWR, AWACS and SAM groups, or MOOSE `INTEL`, line 106279). If that costs too much, fall back to range checks plus "is a live own EWR or AWACS within X km of the contact".
- **Testing.** Everything in the "Stub" column fits the current suite. Items 2 to 5, 8 and 12 need a DCS run each, ideally one session per item, on Golan or Black Sea.

## Suggested order

1. Items 1, 2 and 11: doctrine data, DCS options and stuck detection. Small, safe, visible.
2. Item 3: GCI commit through `NewINTERCEPT`, gated by own radar coverage. The biggest gain in feel.
3. Items 6, 7 and 8: operation types, learning, and the package gate.
4. Items 9 and 10: feints and reassessment.
5. Item 4 only if item 3 in DCS still looks too simple. Prototype it first on one flight type.

Nothing here has been built or run in DCS.
