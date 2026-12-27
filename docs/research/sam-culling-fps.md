# Research: long-range SAMs at their full reach, and player frame rates

Research only, for the owner's approval. No code was changed and nothing was converted. The sources:

- the runtime at commit 5fd30a0: `rc_world.lua` (culling), `rc_iads.lua`, `rc_config.lua`;
- `Moose_.lua` (MANTIS);
- the Falcon campaign data (`out/TheFalconWentOverTheMountain/RetroCampaign_Data.lua`), read only.

None of this has been tried in DCS.

> **Status, 28 Nov:**
> - **Implemented** after the owner's approval: P1 to P5, and the artillery cap from P6. See `docs/CHANGELOG.md`, "After 0.4.0-pre1".
> - **P4 and P5 are switches, off by default:** `cull.lod.trucksAiOff` and `air.airStartNearPlayers`.
> - **Left to the Map Drawing work:** the front-line marks and the drawing switches from P6.
> - **P5 changed when it was done.** It switches the squadron's waiting assets too (`COHORT.assets`), not only the squadron, because MOOSE fixes an asset's takeoff type when the asset is made.

## 1. What is already true

- **Long-range SAMs already wake around players at about their full reach.** A player's air anchor counts an enemy SAM site at `threatRange + samMarginNm` (22 NM) from the site (`near()`, rc_world.lua:422):

  | Falcon site type | Engagement reach | Wakes at | Its radar sees |
  |---|---|---|---|
  | LORAD (S-300) | 120 km (65 NM) | 87 NM | 160 km (86 NM) |
  | MERAD (SA-11) | 50 km (27 NM) | 49 NM | 100 km (54 NM) |

  So a woken S-300 can already lock a player and show on the RWR from its full range. The owner's goal is met for reach.
- **What is missing is cost control and timing:**
  - **The whole site wakes.** That means every unit, its point-defence group, its trucks, its site dressing and its guards. They wake at 87 NM from the player, where none of them but the S-300 itself can matter.
  - **Waking can be late.** A fast player can get there first (see P1).
- **Most live units come from the front, not from players.** The front anchors (`rangeNm` 120, shrinking to 45 under `maxLiveUnits` 650) keep every SAM site near a front fully live. That is what the AI air war fights against: AI flights wake nothing.
- **Falcon's SAM sites: 541 units in 75 sites.** Three parts of them never fight a player far away:
  - **Logistics trucks:** 95 (LORAD 0, MERAD 41, SHORAD 22, AAA 32).
  - **Point-defence groups** next to LORAD and MERAD sites (the second group): 74 units. They reach 12 to 20 km, against 50 to 120 km for the main group.
  - **Command posts:** these must stay, because DCS needs them for the S-300 and the SA-11 to work.

## 2. Proposals, best value first

### P1. Wake ahead of fast players (small, low risk)

- **Problem:** culling checks every 60 s, and the wake queue spawns over the next ticks. At 600 kt a jet covers 10 NM a minute, and at Mach 1.5 about 15 NM. The flat 22 NM margin then leaves one to two minutes. That is about one culling check, plus the time MANTIS takes to list the new site (it refreshes its SAM table every third status).
- **Change:** for each player, add a second air anchor ahead of it, at its position plus velocity × `cull.leadSeconds` (120 s). Use `Unit:getVelocity`, a raw DCS call. Sites wake for whichever point is nearer. Keep the current anchor, so turning back costs nothing.
- **Effect:** a site is up about 2 minutes before the player reaches its reach, whatever his speed. It adds a few units at most, and only in the player's direction.
- **Risk:** none to play. A slightly earlier wake for each player in a fast jet.
- **Check:** stubbed, a player moving at 300 m/s wakes a LORAD site one check earlier. In DCS, the time between `world wake` of the site and the first RWR spike.

### P2. Two levels of detail for SAM sites (main proposal; medium effort)

- **Change:** each SAM or EWR objective has a *core* and *extras*.
  - **Core:** the groups that can reach the player: every group whose own `threatRange` (in the data per group) plus the margin covers the anchor. For an S-300 site woken at 87 NM, that is the S-300 group only.
  - **Extras:** the logistics trucks, the point-defence groups that cannot reach the anchor, the site's dressing kit and its guards.
- **When each comes up:**

  | Anchor | Core | Extras |
  |---|---|---|
  | Player air anchor (enemy SAM or EWR) | yes | no |
  | Player visual anchor (`playerRangeNm` 40) | yes | yes |
  | Front anchors | yes | yes |

  The front keeps everything, because AI strike packages fly into point defence there.
- **The trucks get a group of their own.** Today they sit inside the SAM group, and DCS can't add units to a living group without spawning it again: that would reset the SAM in the middle of an engagement.
  - In `W.jobsFor`, LOGISTICS units go into a second job named `RC|LOG|<rest of the group name>`.
  - **The name must not contain `RC|SAM|`.** MANTIS finds its groups by that prefix and would take a group named `...|L` for an SA-11 site.
  - The trucks keep their unit names, so deaths and the saves are unchanged.
- **Effect** (Falcon, estimated from the data, not measured):
  - **At sites woken only by a player in the air:** 25 to 45 % fewer units (an SA-11 site: 8 + 2 units to 6; an S-300 site: 13 to 10), with no dressing and no guards.
  - **At the front:** 95 trucks campaign-wide are moved into their own groups. The truck count doesn't change there, but the SAM groups get smaller.
  - **How much of this is frame rate:** not known without DCS. Trucks that stand still and have no sensors cost DCS little CPU, but each is still a networked object for every client.
- **Risks and what has to change with it:**
  - **Reconcile** (`W.startReconcile`) would mark units that were held back as dead. Held-back units must be skipped, or they are lost from the save.
  - **`W.stats.units` and `wantedUnits`** must count only what is live, or the unit budget is wrong.
  - **`W.sleep`** must destroy the `RC|LOG|` group too, and the dressing and guards must follow the extras, not the objective.
  - **Point-defence groups** that sleep while their main group is awake need state per group: today `objective.virtual` is one flag for the whole objective.
  - **IADS network** (`rc_iads.lua`): it works per group name (`I.sites`), so it is unaffected. Its `apply()` skips a site that isn't spawned and applies the state again when it spawns.
  - **MANTIS** classifies a site by its group name (`_GetSAMRange`, Moose_.lua:57730, matched in `SamData`), not by which units stand. A site without its trucks or point-defence group is the same site to MANTIS. Dynamic mode adds a group on its birth event, so a point-defence group that wakes later joins by itself.
- **Check:** stubbed:
  - a player 80 NM from an S-300 site wakes only its S-300 group;
  - at 40 NM, the trucks, the point-defence group and the kit wake too;
  - reconcile marks nothing dead;
  - MANTIS never holds an `RC|LOG|` group.

  In DCS: an SA-11 without trucks fires, and an S-300 group without its point-defence group fires.

### P3. Drop extras before shrinking the front (small, after P2)

- **Change:** when the live world is over `maxLiveUnits`, the first lever is extras beyond `playerRangeNm` of any player, front sites included. Only after that does the front range shrink (step 0.92 down to 45 NM).
- **Effect:**
  - Players keep the full SAM picture around them.
  - The AI air war keeps more combat groups at the front, because trucks, kits and guards far from any player go first.
  - On Falcon this frees up to about 95 trucks plus the kits before any SAM site is culled.
- **Risk:** low. Things far from players look emptier.
- **Check:** the stubbed `cull` scenario, with a budget set so that it must cut. The front range should shrink later than today.

### P4. Turn off the AI of groups that never fight (small)

- **Change:** `Controller:setOnOff(false)` on the new `RC|LOG|` truck groups, and on any other group that only stands there.
- **Verified?** The DCS scripting docs say `setOnOff` works for ground and naval groups only. That is not verified in this project; the call would be guarded like every DCS call here.
- **Effect:** small server CPU, no AI thinking for those groups. They would still be shot at.
- **Risk:** a group with its AI off does not move and does not react. That is right for trucks; it is wrong for anything that should drive (convoys, the mobile SAMs).

### P5. Fewer AI aircraft on the ground near players (small; check first)

- **Today:** `air.takeoff` is "hot", so AI taxis at the airfields where players spawn. Taxiing AI and the parking checks cost the server, and players see them.
- **Change:** a flight from an airfield with a player within N NM starts in the air above it ("air" for that flight's asset).
  - In MOOSE the takeoff type is per squadron or per airwing, and a returned asset takes the squadron's own (the FOB fix of 23 Nov). So this must stay per squadron and be set at launch: `SQUADRON:SetTakeoffType` before `AddMission`.
  - Despawning after landing is already on.
- **Risk:** players lose the AI traffic around their base. Make it a switch, off by default, for the owner to try.

### P6. Items from the 23 Nov research that also help clients

- **Front-line marks changed in place** (L3 there). Today up to 330 marks are redrawn at once, broadcast to every client.
- **Switches for the extra drawings** on base and site markers.
- **Artillery near players.** Every shell is a networked weapon. A cap on rounds per minute within `playerRangeNm` of a player would bound that cost. Today it is 6 rounds per mission, and blind fire is already limited.

## 3. What does not help, or is already done

- **MANTIS emission control:** already on (`EmOnOff` true), so radars stay off until a threat is in range.
- **Wreck clean-up:** already on (`world.removeJunk`, away from players).
- **Helicopters** are despawned after a drop (`despawnHelicopters`), and airwings despawn after landing.
- **Culling EWRs more tightly:** 13 units in Falcon. Nothing to gain.
- **Spawning LORAD at a larger radius than today:** it already wakes near its radar range (87 NM against 86 NM). A larger radius only adds units.
- **Keeping fewer units "for FPS" by measuring frame rate in the script:** the mission environment has no frame-rate reading. Timer drift is not a reliable stand-in.

## 4. What can only be checked in DCS

- Whether an SA-11 or S-300 group without its trucks, or a SAM group without its point-defence group, works and fires as before. This is expected, since Retribution adds the trucks for looks.
- How many frames per second each proposal gives on the server and on a client. The script can count units, but it can't read frame rate.
- The wake lead in practice: the time from `world wake` to the first RWR spike for a fast player, with and without P1.
- Whether `Controller:setOnOff(false)` is accepted for a ground group in the current DCS version.
- Whether MANTIS picks up a point-defence group that wakes after its main group, on the birth event, as the code reads.

## 5. Suggested order, for approval

1. **P1** (wake lead) and **P2** (levels of detail, with the reconcile, stats and sleep changes).
2. **P3** once P2 is in.
3. **P4 and P5** as switches, off by default, for an A/B run in DCS.

Each comes with stubbed checks on three campaigns at most, and changes only the runtime: a refresh brings it, with no conversion.
