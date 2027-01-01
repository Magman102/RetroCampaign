# RetroCampaign: version history

Newest first for 0.3; the older sections below are in the order they were written. "Not run in DCS" in an old section was true when it was written; the status table in the README is current.

### 0.6.1: Retribution 1.6.0, drawn SAM sites stay as drawn (2027-01-01)

Owner: "take a look at the new 1.6 retribution release and see if anything can be updated in retrocampaign with it", then all three changes. Converter only: **needs a new conversion**; existing missions and saves are not affected. **Not run in DCS yet**: checked by the tests and by converting campaigns.

- **Retribution v1.6.0** (`c3a3bda5`), from the dev build of 2026-12-11. New for a conversion: High Digit SAMs 2.1 and its Ultimate Compilation (`--mod`), and that mod's MANPADS and command post no longer slip in when the mod is off. pydcs and Python 3.11 stay. Run `tools/update_retribution.py`; it also writes `resources/channel`, so the version reads 1.6.0 and not "preview".
- **FIXED sites stay** (`sam_templates.is_drawn`): a campaign air-defence group named `FIXED ...` is drawn unit by unit (Retribution 1.6), and the SAM templates and revetments moved it anyway: 24 of 36 in Fulda Gap 1985, one SA-2 by 11 km, and 19 of 28 in Northern Shield 1988. Nothing else moves onto a template site within 500 m of one either.
- **F-14 chaff**: the AI's F-14A-95, F-14A-135, F-14B and F-14B(U) carry 30 flares and 30 chaff, as Retribution 1.6.0 sets them, in place of 60 flares and no chaff.

### 0.6.0: the download converts Ace Combat style campaigns (2026-12-30)

- **`release/make_release.py`** left `runtime/acecombat` out of the zip, so Shattered Coast (and `--style ace_combat`) stopped with a missing file when converted from a download. The scripts are in it now. A checkout of the repository was never affected.

### 0.6.0: more aircraft with more players, fronts that keep going, a red commander that answers (2026-12-30)

Owner: "fix the aircraft scaling and the fronts running out trying a few different methods in the simulation to find the most performant method", and "players would also be doing strikes, clearing sams, and bombing armor groups away from the front, and the red ai commander should match that to makeup the balance". About 40 variants were compared in the simulator (The Ramtha Line). Runtime only: a refresh (`tools/refresh_runtime.py`) brings it and the save carries on. **Not run in DCS yet.**

| 90 minutes, medium, before and after | 0 players | 2 | 6 | 12 |
|---|---|---|---|---|
| red aircraft up, average | 4.8, 4.7 | 4.8, 7.7 | 5.9, 7.4 | 5.0, 8.1 |
| red aircraft up, most | 8, 9 | 9, 13 | 10, 15 | 9, 16 |
| red vehicles on its main line, average | 9, 11 | 10, 21 | 9, 21 | 8, 17 |
| minutes red's main front had nobody | 16, 0 | 15, 0 | 17, 2 | 20, 0 |
| fps, average | 55, 54 | 45, 43 | 39, 40 | 34, 33 |

- **Convoys arrive** (`G.convoyThere`, `ground.roadEndRadius`): a convoy had to come within 2 km of the base's centre, and on The Ramtha Line every supply road ends 4 to 7 km from it. No convoy ever arrived there, in any of the owner's four logs, so no bought vehicle reached a front. The end of its road counts now.
- **Bought vehicles go in small convoys of their own** (`convoyOps.supply.vehiclesApart`), every 5 minutes at most, up to two more convoys a side. They waited for the hourly big convoy. Supplies still go with the big one only.
- **Rear bases send their vehicles forward** (`procurement.reserves`), all but four each.
- **The AI side answers the players** (`balance.answer`, `rc_balance`): its commander shares its attacks between the front, armour, SAM sites and strikes as the players share theirs; front vehicles it loses beyond the enemy's losses come again, by road from the rear; its line may be longer; a small line waits for a group of reinforcements instead of single ones; and it stops attacking while it loses far more than it kills. `balance.answer.enabled = false` turns it off.
- **Aircraft cost what they cost** (`frontfocus.budget.loadPerWatch`): the script took 3 % of the server's time for each, the owner's log says about half with 300 ground units awake. `fillMs` 50 in place of 60 keeps the low points over 15 fps. `air.loadRoom.minShare` and `fit`: the least a side may fly grows with the players, and a pair goes where four would wait.
- **Only CAPs that may launch are planned** (`commander.cap.planWithinLimit`): with many players near, red planned one over each of nine bases, could launch four, and had no plan left for attacks.
- **Site trucks rest** (`rest.trucks`), and sites wake at 10 km from a player in place of 15.
- **The drawn front line stays in front of the bases** (`draw.front.baseReach`, `edgeCrowd`; owner: "include the bases in calculating the drawing so the line doesnt fall way into the backline"). Forty groups together outweighed the one base they stood at, and the line ran up to 32 km behind it. A base counts for more now and a crowd for less.
- **Templates that wait are not counted as flying** (`FF.flying`): the playtest log had "94 aircraft in the air" with about 16.
- Tried and left out: free vehicles by the hour, more money for ground units, thinner lines when stocks are low, an aircraft cost learned while playing, not counting queued flights (more aircraft, but under 15 fps).
- The simulator's players split their work now and can be shot down, and its server speed is fitted to the playtest too.
- Tests: `answer` (new), `rest`, `logistics`, `convoyops`.

### 0.6.0: a simulator that plays the mission outside DCS (2026-12-30)

Owner: "take the simulation part of live theater but have it run the retro campaign runtime". A tool only. Guide: `docs/SIMULATOR.md`.

- **`runtime/sim/simulate.py`** plays the real runtime against a simulated DCS (driving, fighting, AI flights, players who join and leave, server speed), 90 minutes in about 10 seconds. It compares player counts and settings, checks the owner's rules (reinforcements from bases, no despawning, 15 fps) and writes a report and a map replay.
- Test: `runtime/sim/test_simulator.py`.

### 0.6.0: seven changes from the big playtest (2026-12-29)

From the owner's list after a two hour playtest of The Ramtha Line on his dedicated server (runtime 0.5.1, an earlier conversion) and its dcs.log. **Not run in DCS yet**; checked in the stubbed tests and on one real conversion.

- **Captured zones: nothing despawns** (`rc_ground` `G.carryOn`; it took 33 units and 17 groups out at FOB Deraa). The groups that took the base go on to its next front, spread over its fronts, or to the nearest own front; the groups that lost it fall back to the line of the next base; supply trucks drive home. With no front within `capture.carryOnKm` (120; on foot 25) they hold, and go on when their base has one. SAMs, armour and guns of the lost base outside its zone stay with their side and fight on. Groups falling back through the lost base do not take it back. A forward motorpool of the lost base is still overrun.
- **Strike targets that are map buildings count when they are destroyed** (`rc_state`, `rc_events`). Since the Dec 1 review their death was left to the mission's MapObjectIsDead triggers; in the playtest 2106 map objects died and no trigger fired. The death event decides now, the trigger is the second chance, and the log names each target with what is left of its site. A site is dead when all its buildings are. Targets still in the save's list of dead map objects are marked at the next start.
- **Neutral airfields can be taken with CTLD** (`capture.neutralAirfields`, `S.addMapFields`): every airfield of the map with a runway that is no campaign base is a neutral zone. Troops or vehicles of one side alone inside it take it. It becomes a CTLD load zone, a place to bank kills and drop pilots, and supply flights keep it stocked; no income, no AI squadrons, and it does not count for winning. Saved. Aircraft slots there need a **new conversion**.
- **Easy communication off**: it was off in the forced options and on in every mission's options table, copied from the settings mission. Both are off now.
- **No planes for FARPs and FOBs** (`A.planeServes`): supplies and vehicles go there by helicopter or road. Planes serve airfields with a working runway.
- **Downed pilots carry their money** (`St.hold`, `St.takeHeld`): a player's unbanked kills go with the ejected pilot, an AI crew's kills too. The player who brings the pilot back banks it on top of the rescue; it is on the F10 mark, in the menu and in the save. Score only, no budget. In the playtest DCS lost sight of a player in a crippled A-10 90 seconds before the ejection and $102.8M of kills were gone: they are kept for five minutes now, for the player or the downed pilot.
- **Supply flights stand on the ground for three minutes** (`air.airlift.groundSeconds`), then the supplies count and the aircraft goes. Planes land at the airfield; before, they dropped from an orbit.
- **Refresh or convert**: `tools/refresh_runtime.py` brings all of it but the slots at neutral airfields, and the save carries on.
- Tests: `playtest` (new), `capturekeep`, `scenerytargets`, `fixes`, `squads`, `ground`, `vehicles`; converter `test_mods`, `test_ingame`.

### 0.6.0: players are told the main effort and three top targets (2026-12-30)

Owner, asked for "more player direction in the mission", picked "Only calls and top targets". Runtime only: a refresh (`tools/refresh_runtime.py`) brings it and the save carries on. **Not run in DCS yet**; checked in the stubbed tests.

- **Joining** (new `rc_direction`, settings `direction`): a player who enters an aircraft reads the side's main effort and top targets, with bearing and distance from where they sit. Their own group only, and not again within 15 minutes unless the main effort has moved. Bearings are true.
- **Main effort moved**: the whole side is told, once it has stayed on the new base for 30 seconds. Before, only the F10 label changed.
- **Top targets**: three numbered purple circles on each side's own F10 map, near the main effort. A number stays on its target until 80 % of it is destroyed or the main effort moves; then the next best gets it.
- **Fog of war**: strike sites are marked where they stand (they were on the map already). An armour group gets a 3 km circle that is 800 to 1,850 m off. SAM sites are not numbered.
- Tests: new scenario `direction`.

### 0.6.0: AI jets no longer sent to land on a FOB's helicopter pad (2026-12-29)

From a crash of the owner's dedicated server (The Ramtha Line, 51 minutes in, `dcs.log-20261230-002319`). **Not run in DCS yet**; checked in the stubbed tests.

- **The crash**: `ACCESS_VIOLATION`, a null pointer read in `DCS_server.exe +0x8CDE43`, while DCS worked on an F-104G of a ramp-started BAI flight. Six minutes before, that flight had turned back to FOB Umm al-Jimal instead of King Hussein. That the missing object is the pad's runway is inferred; the dump does not name it.
- **Cause**: MOOSE's `FLIGHTGROUP:New` finds a flight's field by airbase id. DCS uses a pad's unit id as its airbase id, and FOB Umm al-Jimal Pad 1 had King Hussein's (19). `A.rampLaunch` put only the home base right, and MOOSE lands at the destination base.
- **Runtime**: ramp flights get both bases. Needs only a refresh (`tools/refresh_runtime.py`); saves carry on.
- **Converter**: unit ids start at 10001, above every airbase id. Needs a new conversion.
- Tests: `ramp`, `test_unit_ids`.

### 0.6.0: only the AI part of the Ace Combat style (2026-12-29)

Owner: "only use the added ai from the ace combat mode and leave out the rest of the ace combat script". **Not run in DCS yet.**

- **`retrocampaign_ace_combat: {ai_only: true}`** (with `retrocampaign_style: ace_combat`): AI fighters go home when their air-to-air missiles are gone, strikers when their bombs, rockets and air-to-ground missiles are gone. Weapons stay limited; no counter, loadouts, F10 menu, messages or mode text. The campaign's story still opens the briefing.
- **Scripts**: that part of `rc_acecombat.lua` is now `rc_acecombat_ai.lua`. The full style loads both and does what it did.
- **Campaign maker**: the validator no longer says a faction with the F-15E (Suite 4+) loses an F-15I it never listed.
- Tests: `test_acecombat` (`AceCombatAiOnlyTest`).

### 0.6.0: strike targets by target set and depth, Caucasus and Persian Gulf building dumps (2026-12-29)

Owner: "take all ideas and add them into the skill, make sure the converter can handle these ideas, send me the .miz's for the scenery dumps" (the 20 ideas of the Doc "Campaign maker skill: ideas to improve it"). Campaign maker plus one runtime change. **Not built into a campaign or flown in DCS yet**; checked on the specs in `campaigns/` and in the stubbed tests.

- **Strike targets** (`targets.py`, `layers.py`): 3 km between one side's strike targets and 1.5 km from anything but their own air defence (scenery targets used to skip the check); nothing but the base's own AAA / SHORAD within 3 km of a base, so the rear layer no longer turns an airfield's own tank farm and control tower into targets (it now looks 8-30 km out); depth bands behind the front by target set; AAA or SHORAD for operational and strategic targets; a 5 km ownership margin; 2+ buildings a target except power and comms nodes; one compound, one target (`categories:`); real bridges on the supply roads as tactical targets; an army base's ammo depot 3-8 km away by a road; armour 1.2 km apart, stepping out along the road.
- **Checks**: `layers.py check` and the validator warn on each rule, and validate.log ends with a scorecard (graded against Starfighter 1968). `regress.py` writes the scorecard of every campaign to `campaigns/_compare/scorecard.md` and lists what got worse. `overlay.py` previews F10 labels that would overlap.
- **Building dumps**: Caucasus (10,500 buildings: TEC power plants, cooling towers, factory halls, barracks, stations, 2,400 bridge pieces) and Persian Gulf (236,000) from the owner's flights, with their military bases. The dump missions are written without pydcs (`dump_miz.py --plain`, `data/dump_template`), so the cloud computer can make them; `scenery.py lua --with-types` adds the map's type survey to the same flight. New rules for the Russian-named Caucasus models and the Gulf's substations and tanks; a `bridge` category (written as Retribution's `ware`).
- **Converter runtime** (`rc_logistics.lua`): a bridge that is a campaign target comes back with its road after the repair time, so the next mission load leaves it standing and it can be struck again; an airport's jet bridge no longer counts as a road bridge.
- **Workflow**: `make_campaign.py SPEC` runs density, ingame, build, validate and overlay in order and stops at the first blocker. SKILL.md is down to 164 lines; the full workflow, rules and troubleshooting moved to `references/`. `research.md` has a step for the target list by target set. `tiles_export.py` (run on the PC with DCS) exports the terrain layers and road graph for the cloud, which then reads them instead of the coarse map export.
- Tests: `test_campaign_maker_targets`, runtime `logistics`.

### 0.6.0: Syria's prepared SAM sites are used by SAMs (2026-12-28)

Owner: "figure out why it used the premade sam emplacements on syria as fobs or strike targets instead of placing sam sites in them".

- **Cause**: the campaign maker had no list of Syria's prepared sites, and took their shelters for ammo depots and small barracks. 27 of the 148 ammo targets and 20 of the 152 army bases it offered on Syria were SAM sites, and 125 of 828 army bases on Sinai.
- **Campaign maker** (`sam_emplacements.py scan`): reads the launcher pads painted on DCS's terrain, without a DCS run: 85 sites on Syria, 60 for a whole battery. SAMs are planned there first; a FOB, target or armour group on one is a warning.
- **The Levant SAM template** (`templates/sam`): 26 of its 185 SAM sites use painted pads. On 15 its launchers stand on them, and its whole layout is used there; on the other 11 the pads are nearer the mark. Its 159 sites without pads are extra places for SAMs. 57 of the 85 prepared sites are not in the template at all.
- **Converter** (`converter/data/emplacements/Syria.json`): a SAM the campaign puts within 1.5 km of a prepared site gets its launchers on the pads and its radar in the middle, as on Sinai. Campaigns converted before are as they were.
- Tests: `test_sam_sites`.

### 0.6.0: more AI aircraft, 15 fps is the limit, nothing taken out for the fps (2026-12-28)

Owner, after LAG_TEST_4: "12 aircraft is only 6 per side and with higher player counts i still want more aircraft spawning in. since i dont want despawning of units after theyve been spawned make the lower limits now to be 15fps is the hard lower limit and dcs server can only go up to 62fps". Runtime only: a refresh (`tools/refresh_runtime.py`) brings it and the save carries on. **Not run in DCS yet**; tried on the load recorded in LAG_TEST_4, checked in the stubbed tests.

- **Limits** (`frontfocus.budget`, fps in the scaler's reading, 1 to 2 above DKS-Telemetry's): at 16 (`hardMs`) no new AI flights and no reinforcement groups until it is clear of it; reinforcements half as often from 17.5 (was 25); the unit cap goes down from 20 (was 33), eased from 25 (was 42).
- **AI flights** (`FF.airRoom`): they may fill the server up to 60 ms a frame (was 30). The load besides aircraft is taken as high as in the last 10 minutes, so a quiet minute does not send up more than a fight can carry; some is kept for the fronts in the first 15 minutes.
- **By player count**: the room is shared as the two sides' aircraft caps are (`balance.stages`), so the side against many players gets more of it. It was half each.
- **Nothing is taken out for the fps** (`cull.keepSpawned`): a lower cap or a slow server no longer shrinks the culling ranges or removes sooner. What still leaves DCS: sites with nobody near for 7 minutes, extra groups that drove home from a front that went quiet, the line of a base that was captured.
- **Simulated** on LAG_TEST_4's load: 15 to 20 aircraft in the air on average, 24 at most, where the rule of that test gives 13. It stays over 15 fps if an aircraft costs up to 0.02 of the server's time (0.01 to 0.014 in that test). In LAG_TEST_3, without resting units, it was about 0.03, and that would go under in the worst fights.
- **Log**: the fps line has the aircraft in the air and the room for more.
- Tests: `rest`, `cull`, `frontfocus`.

### 0.6.0: idle ground units rest, AI flights go by the server's spare time (2026-12-28)

From LAG_TEST_3 on the owner's dedicated server (The Ramtha Line, dcs.log 2026-12-28, 45 minutes, one thing changed at a time; the fps agree with DKS-Telemetry). Runtime only: a refresh (`tools/refresh_runtime.py`) brings it and the save carries on. **Run on the owner's server for 30 minutes** (LAG_TEST_4, together with the first version of the waves), no script errors.

| About 700 ground units and | fps |
|---|---|
| no aircraft in the air | 49 to 55 |
| 5 to 7 aircraft | 33 to 40 |
| 13 to 15 aircraft | 14 to 20 |
| 13 aircraft, the ground units' AI off | 47 |

- **LAG_TEST_4**: 48 fps on average over the first 18 minutes, 30 at the lowest, up to 12 AI aircraft in the air. The scaler's fps were 0.7 to 1.7 above DKS-Telemetry's in all five of its windows.
- **What the rest is worth**: switched off, on and off again it was 0.06 of the server's time (0.04 to 0.09), 3 to 7 fps at 40. Less than expected from LAG_TEST_3; heavy shooting at the front still takes the server to about 33 fps.
- **Cause**: AI aircraft over many ground units with their AI on. Holding fire changed little, the campaign's own scripts and the static objects next to nothing.
- **The unit cap had nothing left to cut**: it went from 550 to 471 and about 700 units stayed. A third were tanks and APCs parked at bases near a front, which the culling keeps.
- **Rest** (new `rc_rest`, settings `rest`): vehicle groups at bases, guards and guns outside the radar network have their AI off while no enemy ground group is within 10 km, no enemy player's aircraft within 15 km and, for guns, no enemy aircraft within their reach and 15 km. A hit wakes the group at once. They stay visible and can be killed. Front lines, convoys, batteries, ships and radar sites never rest. The unit cap counts only units that are awake.
- **AI flights** (`FF.airRoom`, `A.loadRoom`, settings `air.loadRoom`, `frontfocus.budget.loadPerAircraft`): new ones only while there is time for them within 30 ms a frame, about 0.03 of the server's time each. Always up to 4 combat aircraft per side. Before, they were only cut to three quarters under 33 fps and half under 25, when too many were up already.
- **Log**: the fps line has the units awake and at rest; a line every 10 minutes sums up the rest.
- Tests: new scenario `rest`.

### 0.6.0: ground units drive to the front from their base (2026-12-28)

Owner: "make sure the ai never just spawn in they should all have to drive from their motor pool, airbase, or fob". Runtime only: a refresh (`tools/refresh_runtime.py`) brings it and the save carries on. **Not run in DCS yet**; simulated and checked in the stubbed tests.

- **What appeared near the front during a mission**: the 30-minute refills of lines and batteries (4 km), and after a capture the new lines, batteries and roadblocks of both sides, in place.
- **Now** (`rc_ground` `G.leaveFrom`, settings `ground.leave`): whatever joins a front during a mission starts in column on the road out of its side's nearest motorpool or forward FOB, else at the edge of its base, and drives the supply road. Groups that leave together stand one behind the other.
- **The edge of the base** (`G.exitRoute`): 800 m from a FOB's centre, 3.5 km from an airfield's, clear of its runways. Most campaigns' supply roads begin 3 to 6 km outside the base, so reinforcements and convoys used to appear up to 9 km out. The missing piece of road is searched once per front, in the first minutes.
- **Motorpools and forward FOBs** set up during a mission open when their trucks have driven there from the base (or after 40 minutes); until then groups leave from the base.
- **In sight of players**: a group leaves its own base unless a player is within 2.5 km of that spot (it was 11 km, which would have held back everything of a side whose airfield has players on it).
- **On the way**: a base's new line on the road after a capture holds off a breakthrough, for 25 minutes at most. A battery fires once it is in place. A group that arrives goes to its place in the line as it stands by then.
- **Still in place**: the lines a mission starts with and their second waves (`ground.leave.opening = false`: whole lines drive up instead), troops set down by helicopters, a JTAC a player calls to a mark, and the units at objectives, which wake up out of sight as before.
- **Fixed**: two motorpools lost to one overrun could stop the check with an error.
- Tests: new scenario `driveup` follows every group that joins a front, from the call that adds it.

### 0.6.0: front lines fight in two waves, and fewer of them (2026-12-28)

Owner: "almost all of the first frontline fighting happens in the first 10 minutes of the mission, find a better way to make the fighting on the frontline last a little longer before a side breaks through". A first version with three waves flew once (WAVES_TEST, The Ramtha Line): "it does look kind of thin and i think its partly the 3 waves and partly how the frontlines spawn to begin with and partly because of the amount of fronts in close proximity ... only 2 waves that can randomly reinforce when the ai commander feels like it or 40% and edit either the converter or the campaign maker skill to merge frontlines more often or create less of them". **This version has not run in DCS yet**; chosen by simulation, checked in the stubbed tests.

- **Cause of the short fight**: a deploy put the whole line out at once. In the owner's log red's main line went from 46 vehicles to 11 in 16 minutes, and what was left at the base could not come up in time.
- **Two waves, at a mission's start only** (`ground.waves`, `rc_ground` `G.planWaves`, `G.secondTick`; owner: "the second wave should already be spawned at the beginning of the mission and this should only be a beginning of the mission thing the reinforcements for the front should come from bases"): 60 % of a line's groups, at least 5, stand at the front, the rest wait 5 km behind them. They move up together when the line is down to 40 % of its vehicles, when their commander calls them (`G.commanderCalls`: by chance, about once in 30 minutes, sooner when attacking, on his main effort and with an aggressive doctrine, not in the first 10 minutes nor on a slow server), or when the fight comes to them.
- **Later losses** are made good from the bases, group by group, also while the second wave still waits. After a capture there is no second wave.
- **No breakthrough** against a side whose second wave still waits or is moving up.
- **Quiet fronts** (no player near, not the main front) keep two groups a side and have no second wave.
- **Fuller lines**: line groups have at least 3 vehicles where the base has them (`minUnits`; they were often 2), a class the base lacks no longer leaves a gap, and neighbours stand at most 900 m apart (`frontfocus.maxGap`). Before, a few groups were spread over the width of a full line, or up to 5 km apart toward a joined front.
- **Fewer fronts** (converter, `links.merge_close_fronts`): of two fronts under 30 km apart the one of the smaller bases goes, before Retribution shares out the ground units, if both its bases have a way to the other front's bases behind their own lines. The Ramtha Line and Starfighters over Jordan go from 3 to 2, Skyhawks over the Canal 6 to 3, Yom Kippur Golan 4 to 2, Yom Kippur Sinai 5 to 3. `--no-merge-fronts` keeps them all; `retrocampaign_merge_fronts_km` in a campaign's yaml changes the distance (0 = keep). **Needs a new conversion**, which is a new world; the rest only a refreshed runtime.
- **Campaign maker**: rule "Few fronts, far apart", `campaign.merge_fronts_km`, and `validate_campaign.py` warns about fronts close together and more than four of them.
- **Simulated** (`runtime/tests/battle_sim.py`, new; a model matched to the owner's log). Ramtha Line's main front starts with 35 blue and 40 red vehicles (12 and 26 with three waves, 39 and 52 all at once) on 7 to 8 km instead of 12. First breakthrough there, all at once and now: Ramtha Line 18 and 32 minutes, Starfighters over Jordan 17 and 30, Black Sea 25 and 51. The second waves are live from the start: about 15 to 35 more ground units than with the whole line at once.
- **Also tried**: spawning 3 to 8 km farther apart only started the same fight later; stopping farther from the enemy helped less than waves.
- **Settings**: `ground.waves.enabled = false` gives the old deploy, `commanderMinutes = 0` waits for the 40 %, `behind` is how far back the second wave stands.
- Tests: new scenario `waves`, new `converter/tests/test_merge_fronts.py`. The older scenarios run with waves off, those with front focus on with them. `mainfront` compared a side's vehicles with the group limit; it compares groups now.

### 0.6.0: map labels, bases stand out and targets are quieter (2026-12-28)

Owner: "make the structure map labels look like the fob and airfield labels and lower their size a little and the airfield and fob labels look more like the structure labels, remove the long supply text from the labels". **Not seen in DCS yet**; checked in the stubbed `normal` scenario.

- **Strike targets** (`draw.targetLook`): size 14 (was 16), the plain coalition colour on the lighter background.
- **FOBs, ships and airfields** (new `draw.baseLook`): size 16, the darker colour on the near-solid background the targets had. `draw.fontSize` is gone.
- **No supply figures on the map.** An airfield's label, for its own side, reads `Kutaisi  RUNWAY OK` (or `RUNWAY DAMAGED`); FOBs and ships have only their name. The figures are on the Supply page of the F10 menu.
- **Needs**: only a refreshed runtime (`tools/refresh_runtime.py`).

### 0.6.0: the server's fps read from its real frames (2026-12-28)

Owner, on The Ramtha Line: "i was definitely feeling the lag but it wasnt 9 fps", later about 100 to 120 fps on his counter, and that the missions will mainly run on a dedicated server. The log had "server 9 fps, longest lag 136 ms, 49 % busy" for an hour, the unit cap at 300 and AI flights and reinforcements held back. Runtime only: a refresh (`tools/refresh_runtime.py`) brings it and the save carries on. **The method was checked on clock readings recorded in DCS on his PC and on his dedicated server; this version of the runtime has not run in DCS.**

- **Cause**: lag was measured from the lowest one ever seen. Mission time sometimes runs up to 60 ms ahead for a moment, and that moment stayed the yardstick.
- **Now** (`rc_frontfocus` `FF.chainOf`, `FF.frameByGaps`, `FF.readFrames`): every 2.5 s a chain of about 100 looks at the real clock, a few ms of mission time apart. The clock jumps where a frame ends; the real time from jump to jump is the frame.
- **Against real fps**: his PC 96 to 103 fps at about 100 on the counter, then mostly 109 to 138 at about 120. His server 47 falling to 32 fps, about 37 on average, over the five minutes for which DKS-Telemetry had 35.1 (freezes included).
- **Full server**: heavy work hides the jumps. When fewer than 75 % of the frames are about equally long (his server: 96 %, 77 % at worst), the lag of single looks between the chains counts instead, over a constant the frames set while they can be seen. On the server that constant stayed within 3 ms for a quarter of an hour. A chain itself makes the lag climb by 25 ms, so the first version, which read the lag inside the chains, had 20 fps there.
- **Start**: no reading in the first 90 s (`settleSeconds`). The start's spawning and road searches used to cut the cap from 500 to 350.
- **"% busy"** is now the share of a real frame that simulating takes. The rest was 12 to 14 ms a frame on the server at any load, so it is not all to spare.
- **Known**: in single player DCS drops the time of a freeze. A single player game that is also overloaded can read far too slow until its frames are even again.
- **Settings** (`frontfocus.budget`): new `settleSeconds`, `chainSeconds`, `minChains`, `evenShare`; gone `paceMs`, `minNotes`, `lagOffsetMs`, `lostMs`.
- **Log**: the 5-minute fps line and every change of the cap also say how many units are live and how many of them are on hot fronts, to see whether a cut helps. In the server's log of 2026-12-28 the cap fell from 500 to 300 on wrong readings while the real fps kept falling.
- Tests: `frontfocus` on Black Sea, Syria North and Ramtha Line with several seeds, and one real chain from the server.

### 0.6.0: FOBs on DCS's own heliports and in its own barracks (2026-12-28)

Owner, on Starfighter Summer: "it placed multiple fobs on real fob locations but didnt use the ingame spawns or map objects ... it should prioritize ingame objects instead of placing its own". Campaign maker and converter; the mission script is unchanged. **Not flown in DCS yet.**

- **Heliports**: a FOB the campaign maker builds within 1.5 km of a DCS heliport has that heliport as its base: AI and players start on the map's painted pads, the slots are under the heliport's name (the briefing says which), and it is stocked like a FARP. No pads are placed. New `converter/ingame.py`, campaign key `retrocampaign_ingame_bases`; a campaign without the key converts as before.
- **Barracks**: such a FOB's command post, barracks and garages are the map's own buildings, as targets that stay ruins after a restart, and no compound is placed.
- **ZELL launchers and the airwing's warehouse** (the map has neither) stand on ground clear of the map's pads, buildings, roads and woods. At Schwarzenbek a launcher used to stand on pad 01.
- **Campaign maker**: new `scripts/ingame.py` (`find`, `heliports`, `check --write`), and depots, HQs, radio masts and power sites next to a map building of their kind use that building. The reader of DCS's terrain layers took the grass of every German base for road and sometimes painted a coarse copy of the map over the fine one; both are fixed.
- **Starfighter Summer rebuilt**: Schwarzenbek on H FRG 04, Dannenberg on H FRG 07, Hagenow on H GDR 01, Schwerin moved 840 m into a real barracks. DCS has nothing at Salzwedel, so that FOB keeps its own pads. **Needs a new conversion**, and a save of the old one does not carry over.

### 0.5.4: freezes no longer read as a slow server, no WWII Assets Pack (2026-12-28)

**Not flown in DCS yet**; the stubbed tests replay the freezes of the dcs.log that showed it.

- **Stuck at "0 fps"**: DCS drops the mission time it misses in a freeze (a road search takes about a second on Syria), and the runtime counted that time as lag for the rest of the mission. The log climbed to "0 fps, longest lag 11040 ms" at 49 % busy, the unit cap stayed at 300 and the AI's flights and reinforcements held back for 34 minutes. Lost time is now told from long frames by the pace and spread of the readings and taken out (`FF.lostTime`, `frontfocus.budget.lostMs`); the 5-minute log line says how much was lost. The freezes themselves are DCS's road search and stay.
- **No WWII Assets Pack**: without the paid pack DCS left out the roadblocks' hedgehogs and showed Starfighter Summer's Schnellboote as landing ships. Hedgehogs and concertina wire are gone from the roadblocks. In the campaigns: La Combattante IIa for the Schnellboot, no M2A1 105 mm gun and no GMC truck (Golan Heights 1973 gets the M109 instead). `converter/wwii_pack.py` lists the pack's types; a test and the campaign maker's validator refuse them.
- **Needs** a new conversion, which is a new world: a save of the old one does not carry over. For the lag fix alone, `tools/refresh_runtime.py` on a converted mission is enough and its save carries on.

### 0.5.3: campaign Starfighter Summer, August 1968 (2026-12-28)

New campaign `starfighter_1968` (Germany CW), built around the F-104G. **Not flown in DCS yet**; it passes the campaign checks and converts.

- 82 Starfighters in eight squadrons: Fassberg, Hamburg, Luebeck, Wunstorf and the A1 Autobahn strip at Sittensen, plus ZELL ramps at the two forward FOBs. 16 bases, 196 objectives, three fronts along the inner German border.
- The Pact has 15 S-75 batteries and no low-level SAM, heavy flak, and Tu-16s with iron bombs to intercept. Weapons are held to 1968.
- Every route point is on a DCS road. What is stand-in, invented or unchecked: `campaigns/starfighter_1968/NOTES.md`.

### 0.5.2: Retribution with the F-104G, the airfields of DCS 2.9.32 (2026-12-28)

Owner: "update the retribution version for the f104 and new airfields". **Not run in DCS yet**: checked by the tests and by converting Fulcrum Oder, Autobahn Strips 1970 and Exercise Able Archer.

- **Retribution dev at `c9e152de`** (2026-12-11), the first with DCS's own F-104G. The 0.5.1 zip still held an older Retribution: Autobahn Strips 1970 flies the F-104G, and Retribution drops a whole faction over one aircraft it does not know, so NATO came out as another faction.
- **New airfields**: pydcs at `162cb86a`, Retribution's fork one commit past the one `c9e152de` asks for; it changes airfield data only. Germany gains 20 fields (Ahlhorn, Ahlhorn Highway Strip, Avno, Baden-Soellingen, Bremerhaven, Bruchsal, Finsterwalde, Kluczewo, Kolobrzeg-Bagicz, Lahr, Lolland-Falster, Makowice, Oldenburg, Pattonville, Phalsbourg, Sjobo, Sniatowo, Strasbourg Entzeim, Stuttgart, Vaerlose) and corrected parking at 36 others, Kola gains Hasvik, Honningsvag and Vardo. Every older id and name is unchanged.
- **`tools/update_retribution.py`** (new): installs both at their pinned commits (`converter/__init__.py`), keeps the old Retribution folder as `dcs-retribution-dev.old-<date>` and carries over the campaigns and factions added to it. `update.bat` says when they are behind. `release/make_release.py` refuses to build a zip from any other version.
- **Needs**: a new conversion to use either. The Retribution desktop app must know the F-104G too (dev build of 2026-12-11 or later) to open such a campaign there.

### A fuller mission description, the weather as a METAR on top (2026-12-27)

Owner: "make the converter also give a more descriptive mission description, make sure to include the current weather instead of just saying retribution default", then "make the weather more like a METAR report so it fits in the description when someone is looking at the mission from the server list". Converter only (`converter/briefing.py`, `converter/weather.py`): **needs a new conversion**; `tools/refresh_runtime.py` does not rewrite the description. Tested in `converter/tests/test_weather.py`, not looked at in DCS yet.

- **The first four lines** (what a short preview shows): campaign; theatre, date, start time local and Zulu; the METAR at the blue main base (now `Q0990`, four digits); an RMK line with what a METAR leaves out: winds aloft at 6,600 and 26,000 ft, fog top (or `FG AUTO` for DCS's automatic fog), ground turbulence as LGT/MOD/SEV (DCS gives it no unit), QNH in mmHg, sunrise and sunset (NOAA's sunrise equation, local `L` or Zulu `Z`). The weather choice's name ("Campaign (Retribution's weather ...)", a preset's label) is no longer shown: the values are.
- **Situation**: each side's faction with its airfields, FOBs and ships by name (12 at most, then "and N more"), every front as its two bases, the restart rule.
- **Forces**: each side's aircraft from its squadrons, combat types first by number, support types apart.
- **Objectives**: the fronts, how a base is taken (the enemy line gone, the attackers drive in), strikes on supply, each side's targets counted by kind, and the end of the campaign (`restart.resetOnWin`).
- The comms stay on each coalition's task page; the description says where they are. An Ace Combat mission still puts its story above all this.

### ZELL launchers for the F-104 and F-100D at every FARP, and CTLD-built FARPs (2026-12-26)

Owner: "add zell launchers for the f104 and the f100 to both the ctld farps and the spawned farps in the ret converter". **Not run in DCS yet**; tested on the stub (`zell` scenario) and in `converter/tests/test_zell.py`.

- **DCS's own launchers**: the F-100D's `Zell` (shape `ZELL`) and the F-104G's `F104 ZELL Platform` (shape `F-104G_ZELL_PLATFORM`), both pydcs `statics.Heliport` (Retribution's pydcs since its DCS 2.9.33 update). Each is a one-aircraft heliport: a player picks it in the dynamic-spawn slot list, takes the aircraft with its booster (F-100D station 10 `ZELL Booster`, `{GD_F100_ZELL}`; F-104G station 8 `RS-B 202 solid fuel rocket`, `ZELL_ROCKET_F104`) and launches with the module's own ZELL procedure. AI cannot use them; they are not in `cp.helipads`, so AI helicopter flights never pick them.
- **Spawned FARPs** (runtime, `rc_dress` `Dr.addZellRows`, `dress.zell`): every runtime pad site gets one launcher of each, `back` (80 m) behind its pads' centre, `spacing` (70 m) apart, facing away from the pads so the climb goes out over open ground, fitted like a pad (clear ground, no map building near, moved up to 120 m) and never on a pad. That is Retribution's FARP sites (`farpSitePads`), the forward FOBs (`fobPads`) and the CTLD FARPs below. Each launcher is its own static group with dynamic spawn ("Gori FOB F-104 ZELL", group "... Launcher"), of the site's side, no DCS auto-capture, stocked with `farpStock`, both boosters by name (`stockItems`) and 100 of its own aircraft (`aircraftStock`). Captures hand them over with the pads; a destroyed one stays a wreck. A pad site saved before this gets its launchers at the next start. `zell.sides` switches a coalition off.
- **The converter's FOBs** (`export.zell_launchers`, `links.zell_spots`, `miz.py` `place_zell_launchers`): the same pair beside every FOB's pads in the .miz, 80 m beyond the pads on the side away from the FOB, on dry ground of the landmap (moved up to 120 m, a launcher with none is left out with a warning). Shaped like a pad group's FARP (warehouse with dynamic spawn and unlimited stock); `verify_miz` counts them with the pad groups. They change hands with their FOB (`G.setBaseSide`). `--no-zell` leaves them out.
- **CTLD FARPs** (`rc_ctld`, `ctld.farp`): Foothold's FARP crates were never in our CTLD list (its own build logic). New: a "FARP kit (pads + ZELL launchers)" under the FARP sub-menu for both sides, 2 crates of 1,000 kg, which builds a fuel and an ammo truck (M978 and M818, red ATZ-10 and Ural-375). The FARP goes up `offset` (120 m) behind them, away from the enemy: `pads` (4) helicopter pads as one dynamic-spawn FARP and the two launchers, named "<nearest base> CTLD FARP <n>". The side is told; the FARP is saved and set up again at every start; a side keeps `maxPerSide` (3), the oldest goes for a new one. Groups put down near one are saved like those near a FOB.
- **F-104 booster in stock** (2026-12-27): the runtime launchers stock it by DCS's weapon name, `F104_ZeLLRocket` (`stockItems` had its loadout CLSID, which is not a warehouse item). Not run in DCS yet.
- **Hint** (`zell.hint`): a player who spawns on a launcher in its aircraft is told which booster to check and that the module's ZELL procedure launches it.
- **Needs**: the runtime part (FARP sites, forward FOBs) comes with `tools/refresh_runtime.py`; the FOB launchers in the .miz and the CTLD FARP kit need a new conversion. The launcher statics come with the F-100D and F-104 modules: check on the server that they load for players without those modules.
- **To check in DCS**: that both launchers appear in the dynamic-spawn list and take only their own aircraft; that the booster is in the rearm menu; that a launch from a script-spawned launcher works in multiplayer (ED forum reports from mid-2026: an F-100D could not launch from a FARP deployed by script in Foothold, and clients did not see a launch); the launcher footprint and facing; the CTLD kit's crate weight for the Huey and Mi-8.

### SAMs and convoys that stood still; the cap eases before the server is slow (2026-12-23)

Owner's log of 14:54 to 15:38 UTC, Falcon with the fps reading below, nobody flying. Runtime only: `tools/refresh_runtime.py` brings it and the save still loads. **Not run in DCS yet.**

- **The new fps reading works in DCS**: within a few fps of DKS-Telemetry on a steady server. The cap rose to 850, was cut to 371 when the server fell to 28 fps, and the server came back to 44 to 56 fps.
- **Who stood still** (the new `ways:` lines): both red mobile SA-11 sites after all 18 orders, walking squads after 14 of 15, the red supply convoys after 4 of 6. Tanks, IFVs and attack convoys drove.
- **The likely cause is the alarm state.** Every ground group was red, and MANTIS puts its sites in red with the radar off. DCS says some vehicles cannot move while combat ready. Not proven for the squads and the supply convoy yet; the `ways:` lines of the next run show it.
- **Now**: a mobile SAM drives in green and goes red when it stops to fight, so it needs some time to deploy (`rc_mobilesam`). Supply and repair convoys and walking squads are on auto (`ground.alarm`). A convoy that stands anyway is sent on in green until it moves. Line groups and attack convoys stay red.
- **Easing** (`FF.judge`; `easeMs`, `easeSeconds`, `easeStep`): a minute at 42 fps or less takes 5 % off what is live, at most every 3 minutes and not under `liveUnits` (500). In that run the server stood at 34 to 43 fps for ten minutes with the cap at 800.
- "CREATING PATH MAKES TOO LONG" came 13 times in 44 minutes, 181 in 50 before.

### The fps reading was wrong; it now follows how far the server runs behind (2026-12-23)

Owner's log of 12:37 to 13:27 UTC, Falcon with the two changes below it, nobody flying. Runtime only: `tools/refresh_runtime.py` brings it and the save still loads. **Not run in DCS yet.**

- **What went wrong**: DKS-Telemetry went from 58 to 5.6 fps while the runtime logged 64 to 86 fps and raised the cap from 500 to 950. It counted the jumps of DCS's real clock between scheduled calls as frames. DCS simulates a frame bit by bit, so on a full server the clock creeps on from call to call, and every call looked like a frame. The clock itself is right. The tests did not see it because the stub ran all calls of a frame at one real time.
- **Now** (`rc_frontfocus` `FF.noteLag`, `FF.readLag`): how late scheduled calls run against the real clock. Checked against DKS-Telemetry on the owner's logs: rank correlation 0.87 over 39 windows of 5 minutes. Replayed on that run, the cap is cut at 12:48 and reaches 300 at 12:55.
- **Busy share**: the real time that simulating takes (0.8 to 1.1 in the slow part of that log). No raise from 60 % on (`fullPace`), tight from 80 % on (`noReservePace`). Its value on a healthy server is not known from a log yet; the new log lines have it.
- **"CREATING PATH MAKES TOO LONG" is not shown to cause the slowdown**: 7 % of the warnings fell in a freeze, as many as random moments do. The routing change below did not make them fewer either (181 in 50 minutes, with more units than before), so its cause is still open.
- **To find it**: for the first `ground.routing.logWaysMinutes` (120) the log has the ground orders sent and the groups that stood still at least `stoodSeconds` after theirs (`ways:` lines).
- **Timer lines in ms** on servers without os.clock: the jobs are timed with DCS's real clock.
- The stub's server now simulates as DCS does (`STUB.frameTo`); the old reading fails on it.

### Orders DCS could not find a way for (2026-12-23)

Owner: "start work on fixing the convoys". Runtime only: `tools/refresh_runtime.py` brings it and the save still loads. **Not run in DCS yet**; tested on the stub, with mountains and driving vehicles.

- **What the log showed** (dcs.log 2026-12-23, 09:18 to 09:38, nobody flying): `CREATING PATH MAKES TOO LONG` every 25 s, started again every 60 s, while the server fell from 67 to 42 fps at an unchanged cap of 495.
- **The likely cause was the flank order, not the convoys** (`rc_frontfocus` `FF.flankRoute`). It took the outermost enemy group as the end of the enemy line, a reinforcement still on its road from the base included. On Falcon's 220 km road that sent a group up to 89 km cross-country, and as the reinforcement drove 840 m a minute (over rerouteMeters, 700), the group got a new such route every 60 s. Reproduced on the Falcon data. Now only groups at the line count (`flank.lineDepth`, `lineWidth`), and no way round is longer than `flank.maxDrive`.
- **Every ground route is made easy for DCS** (`rc_ground` `G.easyRoute`, `G.landWay`; `ground.routing.easyWays`): off-road legs of at most about 2.5 km over ground no steeper than `maxSlope`, round a ridge if need be (A* on a 250 m grid, 10 ms at worst here), else by the road, else not sent. It replaces `G.offRoadHops`, which only some orders used and which did not look at the slope between its points.
- **No order twice** (`G.keepsWay`, `keepMeters`, `keepShare`): an advancing line sent every group again each minute, and DCS began its search again each time.
- **Supply roads are checked at the start** (`G.checkRoads`), one search a frame: points not on a connected road are moved or left out. A `supply roads checked` line in the log, and one for each road with a gap.
- **Reinforcements** leave the road about 3 km before the line. On a bending road they left it up to 10 km early.
- The 30-minute "roads" line counts routes sent, left as they were, without a way, and the longest off-road leg. Road searches are timed with DCS's real clock.
- Falcon data, 3 h, hills, old against new: legs over 2.6 km 40 -> 0, longest 88.8 -> 2.5 km, routes with a leg too steep 68 -> 0, routes 486 -> 351.

### The unit cap reads DCS's own real clock; dcs.log is not read any more (2026-12-23)

Owner: "a way that only requires the runtime script", no hook, no files. Runtime only: `tools/refresh_runtime.py` brings it and the save still loads. **Not run in DCS yet.**

- **Why**: on the owner's server the runtime could not open `Logs/dcs.log` ("dcs.log cannot be read", 08:58:37), so the DKS-Telemetry reader of earlier today never worked and the cap stayed at 495.
- **Clock** (`rc_frontfocus` `FF.realTime`): `net.dostring_in("gui", "return tostring(DCS.getRealTime())")`, the same DCS call the 6-hour restart uses with "mission". State names are lower case. `Config/autoexec.cfg` (`net.allow_dostring_in`) or a changed MissionScripting.lua can close it, and ED calls the function unsafe and obsolete: then the log says `no real clock (...)` with DCS's answer and the cap stays where it is. `os.clock` is used where a server leaves os in.
- **Fps** (`FF.watchFrames`): DCS runs the calls that fell due in a frame together when the frame is done, so in a chain of calls 8 ms apart the real time jumps once per frame. A burst of 3 s every 15 s; its longest jump is kept apart as the longest frame. Modelled servers of 7 to 62 fps are read within 12 %.
- **The cap** (`FF.judge`) is this morning's: +50 every 2 minutes up to 1000 at 50 fps or more, -10 % under 33 fps, -20 % under 25, -30 % under 15, floor 300, on two readings in a row.
- **Log**: `frontfocus: server N fps, longest frame N ms, unit cap N` every 5 minutes, to compare with DKS-Telemetry's line.
- The settings of the DKS section below are gone again; new are `everySeconds`, `burstSeconds`, `stepSeconds`, `logSeconds`.

### The unit cap follows DKS-Telemetry; the file clock is gone (2026-12-23)

Owner: "since all my servers have dks can you just use that to know the sever performance and remove the file clock". Runtime only: `tools/refresh_runtime.py` puts it into a converted mission and the save still loads. **Not run in DCS**; the reader was run on the owner's real dcs.log.

- **Why**: the file clock worked on the server but read too slow: 37 to 50 fps while DKS-Telemetry had 62 (file dates there seem to move in steps of about 16 ms). It took back a raise for nothing.
- **Now** (`rc_frontfocus` `FF.readLog`, `FF.watchServer`): every 30 s the runtime reads what was added to `Logs/dcs.log` and takes the newest `DKS-Telemetry ... server fps N over 300 s, longest frame N ms`. Needs io and lfs, as saving does. Without DKS-Telemetry the cap stays where it is and the log says so.
- **The cap** (`FF.judge`) moves once per line, so every 5 minutes: +100 at DCS's limit of 62 fps, +50 from 50 fps, up to 1000. Under 33 fps -10 %, under 25 fps -20 %, under 15 fps -30 %, from what is live, down to 300; -10 % already under 40 fps when fps fell by a fifth since the last line. No raise after a freeze over 1 s or on a line that covers a pause.
- On the Falcon log of 2026-12-23 it cuts at 01:51 (31 fps), 20 minutes before the five minutes at 7 fps; the file clock would have at 01:49.
- Removed: `FF.realTime`, `FF.frameTime`, the clock's timers (about 3 file writes a second), and `raiseMostMs`, `slowSeconds`, `watchSeconds`, `averageSamples`, `minSamples`, `raiseSamples`. New in `frontfocus.budget`: `raiseUnitsFast`, `fastMs`, `earlyMs`, `earlyRise`, `freezeMs`, `waitSeconds`.
- An old `RetroCampaign_clock.txt` in the save folder can be deleted.
- Tests: `frontfocus`; the soak's modelled server writes the same lines.

### Freezes on long breakthroughs; the stock factions in the converter (2026-12-23)

From the owner's dcs.log of the Falcon mission. Runtime part: next mission start. **Not run in DCS.**

- **Off-road drives in short hops** (`rc_ground` `G.offRoadHops`, `ground.routing.maxOffRoadLeg` 2000 m). The server froze for 1 to 2.5 s again and again from 02:13:50 on, while a breakthrough sent 44 vehicles cross-country over the Amanus, with DCS's `CREATING PATH MAKES TOO LONG` in the log: DCS looks for a long off-road path over hills in one go. A longer off-road drive now has a waypoint at least every 2 km or so, on the flattest dry ground beside the straight way.
- **A breakthrough waits for its vehicles** (`G.caughtUp`, `ground.momentum.pushCatchUp` 1500 m, `pushMaxWait` 600 s). Each push moved the line about 3 km every 2 minutes, but vehicles drive about 1 km in that time, so their way grew with every push (3.2, 6.4, 9.3 km in the log).
- **Lower floor for the unit cap** (`cull.adMinRangeNm` 25, was 50): on Falcon 281 air defence vehicles within 50 NM of the fronts stayed live at the lowest cap, far from any player. A modelled weak server on the Falcon data: 27 fps to about 38 (it stopped at 31).
- **The cap against the real log**: fed with how late the server's own events were written, the new cap makes its first cut at 01:49:32 (46 ms frames), 22 minutes before the five minutes at 7 fps began.
- **Converter: its own Modern NATO Stock and Modern Russia Stock** (`converter/data/factions`, `generate.get_faction`): rebuilt from the Black Sea data; a Black Sea conversion with them gives the same factions field for field. Used when Retribution's folder has none of that name, so the broken `modern_nato_stock.json` there no longer matters. Falcon converts with both (no required modules).
- Tests: `routing`, `cull`, `test_own_factions`. On the Falcon data the scenarios that failed before still do, but `cull` (siege, guards, mainfront, squads, convoyops, fixes, quietlog, normal).

### The unit cap acts before the server is slow (2026-12-23)

Owner: "make sure it properly raises and lowers the cap before the server starts running slow", "start at 500 and go to 1000", file clock only. Evidence: the owner's dcs.log of the Falcon mission (2026-12-23), which carries a telemetry hook's server fps every 5 minutes. **Not run in DCS**; tested on a stub with frames. Takes effect at the next mission start.

- **The speed check of earlier today did not work.** It lowered the cap when mission time fell behind real time. The log's pause lines show 1911.7 s of mission time in 1915.0 s, 99.8 %, while the server ran at 31 to 7 fps: it would never have acted.
- **Frame time from the file clock** (`rc_frontfocus` `FF.realTime`, `FF.frameTime`). DCS runs every call that fell due in a frame when the frame is done, so calls are late by up to a frame (same log: jobs 0 to 14 ms late at 31 fps, 120 to 1285 ms at 7 fps). Every 2 s a short chain of calls looks for the moment the date of `RetroCampaign_clock.txt` turns to the next second; how far those moments scatter is the frame time. About 3 small file writes a second. On the stub it reads 16, 33, 70 and 140 ms frames within 35 %; single freezes and pauses do not count.
- **The cap** (`FF.judge`): starts at 500 every mission, +50 every 2 minutes up to 1000 while a frame takes 20 ms or less and the cap is nearly used. Two readings over 30 ms (33 fps): -10 %; over 40 ms (25 fps): -20 %; over 68 ms: -30 %, taken from what is live, down to 300. A raise the server felt is taken back, and a cap it could not carry is not tried again for 20 minutes.
- **The cap now takes units off the map** (`rc_world` `W.cullTick`). It used to change almost nothing: caps of 200 and 1500 left 563 and 572 vehicles live in Syria North, 497 and 545 in Black Sea, since air defences kept the whole front range and the rest a 45 NM minimum. Over the cap the other objectives' range goes to 25 NM, then the air defences' range from 120 to 50 NM (25 since the section above). Now caps of 300, 400, 500 and 700 leave 348, 388, 481 and 609, and 269, 376, 494 and 601. What is near a player, or can reach one, always stays.
- **Buildings do not count** toward the cap: they filled a third of it and cost DCS next to nothing.
- While the server is late, AI flights (75 %, slow: 50 % of the aircraft) and, when slow, reinforcements hold back (`air.loadShare`).
- **Falcon log fixes from alphabeta**: parked aircraft whose static did not spawn, every event handler protected, spawn errors written out, objective ranges cached.
- **Planner**: air defences out of reach are skipped before any range is read; the same campaign plays out bit for bit (three campaigns, 5.5 h), 5 to 13 % less planning time in the two larger ones. The whole runtime uses about 8 s of CPU in 5.5 mission hours; the longest single run is about 40 ms, at the start.
- **Tests**: `frontfocus`, `cull` and `lod`; `soak.py` has `--profile` (jobs over 8 and 25 ms, DCS calls per minute), `--no-os`, `--config` and `--server` (a server with frames, hitches, a load the cap cannot help and pauses).
- **Config**: `frontfocus.budget` (`raiseMs`, `lowerMs`, `slowMs`, `raiseUnits`, ...), `cull.lowRangeNm`, `cull.adMinRangeNm`, `air.loadShare`.

### SAM sites on the SAM template missions: a converter option (2026-12-02)

Owner: "i have pushed the sam template missions. have this be another option to use in the converter". The owner's template missions (`templates/sam/`: Levant_SAM_Template.miz for Syria, S3ntry_Germany_SAM_v2.0.miz for Germany Cold War) draw real air-defence sites unit by unit. **Reconvert to get it.** Not run through Retribution here: the placement is tested on stand-in ground objects.

- **Data** (`tools/sam_templates.py`, new): reads every vehicle group of the template missions (no pydcs needed) into `converter/data/sam_templates/<map>.json`. Groups with launchers or tracking radars are sites; radar, gun and truck groups within 300 m join them; other radar groups are EWR sites and gun groups AAA sites. Syria: 268 sites, Germany: 258. Rerun the tool after changing a template.
- **Converter** (`sam_templates.py`, new; `GenerateOptions.sam_templates`, **on** by default): after turn 0 (after the revetments option), every SAM, SHORAD, AAA and EWR ground object moves to a template site of the same family: its own system's site first (SA-2 on an SA-2 site), else any (an SA-6 on an SA-2 site), nearest first, at most 15 km, never onto a site closer to an enemy base than to its own; one object per site; no site in reach, it stays. Launchers take the drawn launcher spots nearest the tracking radar by bearing; radars, command posts, trucks and point defence take theirs; every unit on a drawn spot takes its drawn heading; the rest stand just outside the site.
- **Switch**: `--no-sam-templates` turns it off (`--sam-templates`: on, the default); Converter App tick box under Advanced IADS. The run summary says `SAM sites: N on the template missions' drawn sites (...)`.
- Tests: `converter/tests/test_sam_templates.py`.

### SAM sites on the map's own revetments: a converter option (2026-12-02)

Owner: "the sam revetments another option that can be turned on and off in the converter". Rebuilt from the Nov 30 `feature/sam-emplacements` snapshot (owner's sinaisam.miz review) on today's converter. **Reconvert to get it.** Not run through Retribution here (no Retribution source in the test machine): the placement is tested on stand-in ground objects.

- **Converter** (`emplacements.py`, new; `GenerateOptions.sam_emplacements`, **on** by default): after turn 0, each SAM ground object with 3 or more launchers within 1.5 km of a proper prepared SAM site on the map (a centre pad and 4 or more revetment rings) moves onto it: launchers into the revetments by bearing, the tracking radar onto the centre pad, every other unit onto flat ground 45 m outside the rings, 30 m from any mound piece. Each site and each ground object is used once, nearest first. Maps without data are left as they were.
- **Data** (`converter/data/emplacements/SinaiMap.json`): Sinai's 177 proper sites, from the campaign-maker skill's `sam_emplacements.py import` (it writes this file). Other maps get it the same way.
- **Switch**: `--no-sam-emplacements` turns it off (`--sam-emplacements`: on, the default). The run summary says how many sites were placed: `SAM sites: N on the map's own revetments (...)`.
- Tests: `converter/tests/test_emplacements.py` (a site 500 m off moves on with launchers in revetments, radar on the pad and support units off the mounds; a far site and a 2-launcher SHORAD stay; a map without data is left alone; the option's default and off).
### Converter App: the SAM revetments box (2026-12-02)

- **App** (`converter/app`): "SAM sites on the map's own revetments" under the options, ticked by default next to Advanced IADS; unticked it passes `--no-sam-emplacements` (the converter option from PR #24, "SAM sites on the map's own revetments"; owner: "another option that can be turned on and off in the converter"). Saves are not regenerated, so it changes nothing for a `.retribution` save. Test: `test_app` (on, off, a save).

### The main front: a few groups fewer (2026-12-02)

Owner: "change the frontline spread so that the main frontline has a few less groups to help performance". **Not run in DCS.** Takes effect at the next mission start; no reconversion.

- **Config** (`frontfocus.mainFront`): `maxGroupsPerSide` 24 to 18, and a new `maxUnitsPerGroup` (4, like `ground.maxUnitsPerGroup`; nil: `budget.liveMaxUnitsPerGroup`, 6) so the fewer groups do not grow into bigger ones. At most 18 groups of 4 a side (72 vehicles), was 24 of up to 6 (144); with the 700 start and SAMs first the budget had given it 23 of 4 (92) in the Black Sea test.
- **Runtime** (`rc_frontfocus` `FF.hotCaps`): the main front's group size comes from `mainFront.maxUnitsPerGroup`.
- Tests: `mainfront` checks a huge budget fills the main front to exactly 18 x 4.

### Front focus: a smaller unit budget, SAMs first (2026-12-02)

Owner: "sent the max lower to 1200 and have it starting at 700 prioritizing sam's then the frontlines then objectives". **Not run in DCS.** Takes effect at the next mission start; no reconversion.

- **Config** (`frontfocus.budget`): `liveUnits` (the start) 900 to 700, `maxUnits` 1500 to 1200. `minUnits` stays 500.
- **Saved budget** (`rc_frontfocus` `FF.budgetUnits`, `rc_state`): the learned budget is now saved with the start it was learned from (`S.frontBudgetStart`). A save whose start differs, or an older save without one, starts over at the new `liveUnits` and logs `frontfocus: the unit budget starts at 700 again (...)`. A kept one is cut to `maxUnits`.
- **Order** (`rc_frontfocus` `FF.liveUnits`/`FF.hotCaps`/`FF.objectiveRoom`, `rc_world` `W.cullTick`/`W.unitLimit`): air defence sites (SAMs and their radars) always keep the full culling range (`cull.rangeNm`, 120 NM); the ground groups off the hot fronts count with them. The hot fronts share what those leave (they no longer make room for other objectives, ships or buildings). The other objectives get what is left after the hot fronts, up to `cull.maxLiveUnits`; ships and buildings are never culled and come out of that share: the range shrinks first, down to `cull.minRangeNm` (45 NM). Over the budget, the air defence sites' trucks, dressing and guards still go before that range shrinks. The first culling pass keeps room for every line at its caps, so objectives are not spawned and then culled when the lines deploy.
- **Logs**: the frontfocus summary splits the live units into air defence and other ground, hot fronts and other objectives.
- Tests: `frontfocus` (a budget from another start is dropped, one from this start kept and cut to `maxUnits`, the hot fronts ignore other objectives, the objectives' room), `cull` (with room for nothing else the other objectives shrink to 45 NM and every air defence site inside 120 NM stays).

### The line spawns 1 km back and drives up into place (2026-12-02)

Owner, 2026-12-02, with the opening routes held for front focus's spread: "and maybe unit spawns a little further away to account to them immediately moving". Runtime only; **not run in DCS**.

- **Runtime** (`rc_ground` `deployLine`): at a deploy (mission start, a new front after a capture) every line group spawns `ground.deployBack` (1000 m) behind its place, toward its base, and drives up into it, at most 0.6 x the way back to the base. The main front keeps `frontfocus.mainFront.startBack` (1500 m), the farther of the two. A drive-up under `routing.minRoadLeg` (1500 m) goes straight, with no road search. 0 = spawns in its place, as before.
- Tests: `mainfront` checks a line spawned with the main front's own startBack off still drives up from deployBack; the `squads` tests set deployBack to 0 (they read squads where the line stands).

### Fewer road searches: one a frame, kept road choices, counts in the log (2026-12-02, after 0.5.1)

Owner, 2026-12-02: "what is causing all the road route requests", then "Make all four". In that night's dcs.log (Shattered Coast, Syria) 4 of the 5 slow road searches (862 to 1573 ms each) ran in the mission's first seconds, when every front group searched its road in the same frame, and a front focus re-spread re-routed every line group of a side to a place a few hundred metres from where it was going. Stub run on Syria North, 2 hours: 35 road searches before, 6 after (with a player near a front: 27 before, 13 after). Runtime only; **not run in DCS**.

- **One a frame** (`rc_ground` `G.nextFrame`): work that can search a road runs one group per frame from a queue of its own: a deploy's routes and the line's re-routes. `ground.routing.spreadFrames = false` runs it all at once as before.
- **A deploy spawns the line holding** (`frontRoute`, `spawnGroup`): each new line group stands where it spawned and gets its route, and its road search, a frame later.
- **Re-spreads move only the groups that moved** (`rc_frontfocus` `FF.spread`, flank release; `G.rerouteFront(cp, enemy, only)`): the other line groups keep their routes.
- **Road choices kept** (`G.legPoints`): a group sent within `pickReuse` (1500 m) of where it was last sent keeps that road-or-off-road choice without asking DCS again. 0 = search every time.
- **Opening routes wait for the spread** (owner, 2026-12-02: "Hold opening routes"; `G.releaseHeldRoutes`): front focus spreads a fresh line about a second after a deploy and moved most groups 3 to 5 km, so each group searched its road twice. With front focus on, a deploy's routes now wait for its next pass (it calls `G.releaseHeldRoutes`), at most `routing.holdSeconds` (10); each route is taken from the group's slot as it is then, and a group the spread already sent on is skipped. `holdForSpread = false` routes straight after the deploy.
- **Counts in the log** (`G.roadReport`, every `logMinutes`, 30): "ground: roads in the last 30 min: N road searches (N slow, N ms in all), N answered from the kept ones, N road choices kept; N legs by road, N off road".
- Tests: `routing` checks a kept road choice saves the search and a target 5 km away does not, three frame jobs take three frames, a re-spread of one group re-routes only it, a deploy's routes wait for front focus's pass (or holdSeconds) and no group searches twice, and the count line is logged.

### Front focus: the frame-rate reading (2026-12-02)

- **Fix** (`rc_frontfocus` `FF.sampleFps`): the unit budget's frame counter read 1000 fps on every server (dcs.log 2026-12-02: "server at 1000 fps" every 2 minutes on Shattered Coast, the budget only grew, 900 to 1264 in 12 minutes). It counted the scheduler's calls against the time each call was due, and DCS runs a call due every 1 ms over and over inside one frame. It now counts frames (a new model time) against the model time that passed, so the budget shrinks below `budget.lowFps` and grows at `budget.highFps` as the config always said. No config change. Test: a 30 fps stub server reads 30 fps.

### Ace Combat: quieter counter; Shattered Coast trimmed (2026-12-02)

Owner, after testing in DCS: "remove the hit/miss dialogue, only show the updated ammo count every 5 minutes, remove the gun ammo count"; a carrier on land; "way too many [objectives] spread too evenly". Stub-tested. **Reconvert** to get it.

- **Counter** (`rc_acecombat.lua`): no HIT, DESTROYED or friendly-fire calls; the MSL / SP / RKT counter is shown every `counter_every_seconds` (300) when it changed, never after each shot; the gun is not counted. AMMO LOW (at once, then every 5 minutes) now carries the counter line. F10 > Ace Combat > Messages: "Counter every 5 minutes" and "Resupply and status messages". `hit_calls` is gone (a warning if a yaml still has it).
- **Shattered Coast:** the blue faction's Carrier Strike Group 8 preset is gone (a naval objective spawned a CVN-74 on the coast north of Batroun); that naval group and the Akrotiri oil platform moved to open sea. Objectives 342 -> 215: everything within 15 km (armour) / 20 km (buildings) of a front road, air defence, ships, missile sites, depots and factories, the power sites the IADS needs, and six rear target areas (Damascus, Tiyas/ARCLIGHT, Homs industry, Latakia coast, Kaltos, Haifa); the scattered rear buildings and rear-road armour removed.

### Ace Combat play style; personality air budget near players (2026-12-02)

Owner, 2026-12-01: an Ace Combat fiction campaign the converter recognises, with unlimited ammunition for players, an Ace Combat ammo counter and a story briefing per side; Retribution ignores it. Then: "the ai also have infinite ammo, find a way around this", "the go home one", "remove anything that deletes missiles", and more aircraft from the personalities without the lag. Stub-tested; **not run in DCS** after the AI change. **Reconvert** to get it.

- **Ace Combat style** (`converter/acecombat.py`, `runtime/acecombat/rc_acecombat.lua`): a campaign yaml with `retrocampaign_style: ace_combat` (or `--style ace_combat`; `--style normal` turns it off) gets DCS's Unlimited weapons option and `RetroCampaign_AceCombat.lua` after the runtime.
  - Players: an MSL / SP / RKT / GUN counter after each shot, loadout presets in F10 > Ace Combat > Loadout (magazine = stores x the preset's multipliers; on the ground at an own base), AMMO LOW at once and every 5 minutes until resupplied, HIT and DESTROYED calls. F10 > Ace Combat > Messages switches the counter, the calls and resupply messages off; AMMO LOW always shows. Nothing is ever removed from an aircraft.
  - AI: the DCS option reaches AI aircraft too (owner, in DCS). The script counts each AI aircraft's shots and wraps `Unit.getAmmo` (mission scripting only) so MOOSE sees the real loadout run dry; a fighter goes home when its air-to-air missiles are gone, a striker when its bombs, rockets and air-to-ground missiles are gone (FLIGHTGROUP out-of-ammo hooks). Guns are estimated from trigger time. `ai_ammo: false` turns it off.
  - Briefing: `retrocampaign_story` (title, prologue for both sides, a text per side) opens the description and each side's task page.
  - New campaign: `campaigns/ace_shattered_coast_2021` (Syria, fiction).
- **Personality air budget** (`rc_personality` `airBudget`, `rc_air` `A.overBudget`): a doctrine may have more combat aircraft up than the side's budget (after the player-count stages and posture), but only for packages whose target is within `nearPlayerNm` (40) of a player: AirLand x1.15, Deep Battle x1.25, Pre-emption x1.2, Reconnaissance-fire x1.1, Air offensive x1.35, Umbrella and Retribution none. Away from players the budget is as before. `stats.bonusLaunches` counts its use.
- Tests: `converter/tests/test_acecombat.py` (21: yaml, briefing, counter, loadouts, reminders, message switches, AI ammo and going home, nothing removed); stub `doctrine` checks the air bonus next to a player, past budget + bonus, far from every player and with nobody on.

### FOB dressing in steps of its own (2026-12-02, after 0.5.1)

Owner's dcs.log of 2026-12-01: one emplacements step of the sliced ground pass took 70 to 201 ms, because a new FOB chose its place, spawned its trucks and laid out its supply point, command post and helicopter pads in the same frame. Owner, 2026-12-02: "fix the fob dressing too".

- **Runtime** (`rc_ground`): inside a live pass, a new emplacement's trucks and supply point come in the step after the one that chose its place, then a FOB's command post and its pads each in a step of their own (each skipped if the emplacement was overrun before its turn). Outside a pass (a restart, a redeploy) all of it is placed at once, as before. `ground.emplace.dressSteps = false` keeps it all in one step (old).
- Tests: stub `dress` checks that a FOB set up inside a pass puts only its supply point in its own step and its command post and pads in the two steps after it.

### Convoys as objectives: one big supply convoy, attack and artillery convoys (2026-12-02)

Owner, 2026-12-02: "see if you can make one big 10-15 vehicle convoy and have it as a sort of objective like the foothold supply, attack, and artillery convoys"; then "replace, default, 1 hour cooldown, default, attack and arty". The ideas come from Foothold's convoys; no Foothold code is used. Runtime only: **refresh** existing missions. Stub-tested; **not run in DCS**. Defaults in `RC.config.convoyOps` in `rc_config.lua`; set `enabled = false` (or one kind's `enabled`) to turn them off.

- **One big supply convoy per side** (`convoyOps.supply`) in place of the small backline runs: one at a time, to the base that needs it most, 10 to 15 vehicles (`vehicles`) with `escorts` (2) faction AAA or SHORAD in the column, carrying a full load and the vehicles bought for that base. The first goes `firstSeconds` (5 min) after the mission starts, the next `everySeconds` (1 hour) after the last left. Between runs a newly taken or starving base is flown supplies. Arrival delivers the load and adds `arrivalStrength` (0.1) to the base's strength; destroyed, the load is lost. Kept over a restart like other convoys.
- **Attack convoys** (`convoyOps.attack`): every 90 min per side (first after 20 min) 8 to 12 of a front base's reserve line vehicles (never what holds its line, at most half its reserve) drive the road to the enemy base of that front, the last leg off road into it, and take it by the usual capture rule if they win there. Called back after 2 hours.
- **Artillery convoys** (`convoyOps.artillery`): every hour per side (first after 15 min) 4 to 6 of a front base's reserve guns drive up to 4 km short of the line, fire a mission every 2 min for 30 min at enemy groups of that front or targets of the enemy base within 20 km (supplies and the guns-near-players limit as for batteries), then drive home.
- **Both sides hear about them** (`rc_convoyops`): the sender gets a departure call and a live F10 mark (every `marks.ownSeconds`, 60 s) with the vehicles left; the other side an intel call and a last-known mark 800 to 1850 m off, refreshed every `marks.enemySeconds` (5 min) with the time; calls when an attack convoy reaches its target, when artillery starts firing (where, roughly), and at the end. Destroying a convoy pays the side that did it (`reward`: 40 supply, 50 attack, 30 artillery, campaign budget). The AI commander can strike them like other convoys.
- Attack and artillery convoys are not kept over a restart (their vehicles stay on the base's books).
- Tests: stub `convoyops` (a big convoy of 10 to 15 vehicles per side and an hour to the next, an attack convoy into the enemy base with both calls and both marks, the reward and cleared marks when it is destroyed, an artillery convoy that sets up, fires and comes home, a vanished convoy's marks cleared); `logistics` runs with the small runs (`convoyOps.supply.enabled = false`).

### Supply convoys no longer stuck at their depot (2026-12-02)

Owner, 2026-12-02: "find out why these backline supply convoys are stuck" (a photo of red's "Supply convoy - to Pasewalk #59", four M939s standing among the tanks of fuel site MAGPIE on Germany, not moving). The dcs.log showed it spawned at the mission start for a 70-minute drive from that site. A convoy from a supply site started on the road point nearest the site's centre: at a tank farm or depot that is a road between its tanks and buildings, which DCS cannot drive through, so the trucks never got going. Being sent again "On Road" from the same spot changed nothing; after 24 minutes it was recalled and the next convoy came to the same spot. Runtime only: **refresh** existing missions. Stub-tested; **not run in DCS**.

- **A start clear of the site** (`rc_ground` G.siteRoute): a road point at least `logistics.siteStart.clear` (150 m) beyond the site's farthest target and `minRadius` (300 m) from its centre, probed in `directions` (12) directions at three distances, from which DCS finds a road (`land.findPathOnRoads`) to the convoy's route; the best `pathTries` (4) are tried. Else the convoy's own road where it passes the site; else the convoy loads at the base. Found once per site and mission. The road found is part of the convoy's road, so the column stands on it.
- **A stuck convoy drives off road first** (G.convoyUnstick): one that has not moved for `ground.stuck.convoySeconds` (240) drives off road to its own road `unstickAhead` (300 m, x the try) on, then on along the road. Still stuck after `reroutes` (2) tries: recalled as before, and its site is no convoy start for `siteStart.badSeconds` (2 h).
- Tests: stub `logistics` (a road through the depot is not the start; a stuck convoy's first legs are off road; a site whose convoy got stuck is skipped).

### Front line and parked aircraft timers do less work (2026-12-02, after 0.5.1)

Found in the owner's dcs.log of 2026-12-01 (timers, last 30 min): front line 20.1 ms a check (up to 57) and parked 12.5 ms a check (up to 43), the costliest repeating jobs after the ground pass and the start-up spawn queue.

- **Runtime** (`rc_frontline`): a check that is not due (redrawn less than `seconds` ago) no longer reads where every line group is; one look reads each group's position once for the signature and every front; after a recompute that was not drawn (moved less than `redrawMove`) the next recompute waits `draw.front.recheckSeconds` (180) instead of coming at every check (0 = old). The border field (`F.edges`) keeps no table per grid point and takes square roots only for points near enough to count: the same line. Stub, groups moving every check: 104 recomputes in 2 h before, 39 after; 11.4 ms a check before, 3.3 after.
- **Runtime** (`rc_parked`): a field's spots and their room to the next spot are read from DCS and worked out once per mission (`parked.layoutCache`); a field with no spot for a squadron's size is skipped for the next squadron of that size in the same look, and looked at again after `parked.retrySeconds` (300; a spot freed by one of ours clears it; 0 = every check, old). Stub, 2 h: 2,280 `getParking` reads of each kind before, 216 after.
- **Config** (owner, 2026-12-02, yes to checking less often): `draw.front.checkSeconds` 60 to 120 with `draw.front.redrawDelaySeconds` (3), so a capture or collapse still redraws the line a few seconds later (it used to wait for the next check); `draw.refreshSeconds` 60 to 120 (a capture still redraws its base at once); `parked.checkSeconds` 60 to 120.
- Tests: the normal stub scenario checks the front line reads no positions when not due, reads each group once per look and waits `recheckSeconds`; stub `parked` checks a kept ramp is not read again and a full field waits `retrySeconds`.

### CTLD drops: Expert AI that clears and captures bases or hunts the nearest enemy (2026-12-02)

Owner, 2026-12-02: "make ctld units dropped by players expert ai that either go to the closest zone to clear and capture it or they go to the closest units and kill them". Runtime only: **refresh** existing missions. Stub-tested on Black Sea, Syria North and Golan Heights Lite; **not run in DCS**. Defaults in `ctld.skill` and `ctld.attack` in `rc_config.lua`.

- **Expert** (`ctld.skill`, "Excellent", DCS's top ground skill): set on every CTLD template at mission start, so every group CTLD unloads or builds has it (MOOSE SPAWN copies the template). Groups put back after a restart get it too.
- **On the attack** (`rc_ctld` C.enlist, C.think): troops and combat vehicles players put down go for an enemy ground unit within `engageRadius` (3 km) first, straight off road and again at the next when it dies; otherwise for the nearer of the nearest enemy ground unit within `huntRadius` (15 km) and the nearest enemy base they can capture within `zoneRangeKm` (60 km). A base is driven to road first (`G.legPoints`), with the same stuck rule as the line (road to off road and back, up to 4 times). Inside half (`holdFraction`) of the base's capture radius with no enemy close they stay and hold it until the capture check gives it to their side, then go on to the next base. ROE open fire, alarm red, no dispersing.
- **What stays where it is put down**: engineers, FOB crates, anything CTLD cannot move (NoMove crates: L118, HIMARS, the SAM systems), JTACs, and by default the SAM/AAA, SAM add-on, artillery and support sub-menus plus the mortar squad, Anti-Air Soldiers and ammo trucks (`holdSubCategories`, `holdNames`). The two scouts fight (`attackNames`).
- **Light on the frame**: a timer from the first group on the attack, every `checkSeconds` (10), thinks for at most `perTick` (4) groups round robin, one unit search and at most one route each.
- **Culling**: they were never culled (culling only puts objectives to sleep). They now keep objectives within `wakeRadiusNm` (5 NM) of them in DCS (`rc_world` W.anchors), so the garrison of the base they go for can be fought and the base taken.
- Captures as before: they count as ground units of their side at any enemy base (`captureCheck`). Saved near an own FOB, they come back on the attack after a restart.
- Tests: stub `ctldattack` (Expert templates, which cargo fights, nearest base, stuck flip, enemy within reach, re-route after a moving enemy, back to the base after the kill, holding inside it, culling anchor, engineers stay, dead groups dropped).

### Timers no longer share a frame; parked aircraft one per frame (2026-12-02, after 0.5.1)

Found in the owner's dcs.log of 2026-12-01: about ten jobs on a 60 s period, the ground pass every 120 s and the parked aircraft check (first run at 120 s) all started together, so they ran in the same frame every minute, and DCS logged `ModelTimeQuantizer: ANTIFREEZE ENABLED` right after most of those minutes, usually just after 2 to 4 parked statics were added in that frame.

- **Runtime** (`rc_dcs` `D.every`): each repeating job of `timers.minPeriodSeconds` (5) or more gets its own offset on its first run, within its period and at most `timers.maxOffsetSeconds` (30), from a golden-ratio sequence, so jobs that share a period run in different frames. The period is unchanged; jobs asked to run sooner than their period (start-up work) keep their time. `timers.spreadPhases = false` restores the old timing.
- **Runtime** (`rc_parked`): the placements of one check take turns blue/red with `parked.placeGapSeconds` (1.5) between them, so each static is added in a frame of its own (`P.placeOne`). Same limits, order and count per check; 0 = all at once.
- Tests: the logistics scenario holds purchases and the simulated rear while it measures one convoy's delivery (a purchase tick could now fall inside its window). 54/54 on main.

### Road searches kept: no more 2-second freezes at an island front (2026-12-02, after 0.5.1)

Found in the owner's dcs.log of 2026-12-01 (Fulcrum Oder Line): two blue groups of the Peenemunde front froze the server for 2365 ms and 2256 ms, one after the other ("ground: slow step group ..."). Each road-first leg asked DCS for the road way (`land.findPathOnRoads`), and where there is none (Peenemunde is on an island) DCS searches the road net for seconds in one frame.

- **Runtime** (`rc_ground` `roadLength`): every answer is kept (`G.roadPaths`). A later leg whose road ends lie within `ground.routing.pathReuse` (1500 m) of a known way takes its length plus the extra distance at the ends; within `failReuse` (3000 m) of a leg with no road way it drives off road without a new search, as it would after one. At most `pathCacheSize` (300) answers, oldest out first; 0 = search every time. A search of `slowSearchMs` (250) or more is named in the log ("ground: road search over N km took N ms").
- The first search in an area still costs what DCS takes; the groups after it no longer do.
- Tests: `routing` checks a leg near a known way, the same way back and a leg near a no-road-way leg do not search again, a leg elsewhere does, and `pathCacheSize = 0` searches every time.

### Ground live pass in slices: no stutter every 2 minutes (2026-12-02)

Owner, 2026-12-02: "Fix the stutter". The dcs.log of a 6 PM run on test/all-prs showed `ModelTimeQuantizer: ANTIFREEZE ENABLED` every 2 minutes, and the 30-minute timer line `ground live 156.6/342 ms x14`: the whole ground pass ran in one frame. The worst of it was a breakthrough (one front pushed every tick, 5 units against 0): `push` re-routed every group of the front in that frame, each with a ground and view search (`standPoint`) and a road path (`G.legPoints`, `land.findPathOnRoads`). Runtime only: **refresh** existing missions. Stub-tested; **not run in DCS**. Defaults in `ground.liveSlice` in `rc_config.lua`.

- **The live pass is a list of steps** (`rc_ground` G.beginLive, G.stepLive): each live group, the securing, counter-battery, clean-up, missiles, supply, convoy and airlift jobs, and per front intercept, reinforce, push, advance, emplacements and air assault, in the order the one-frame pass ran them.
- **Run in slices** (G.liveStart, timer "ground slice"): steps for about `budgetMs` (8) per slice, a slice every `seconds` (0.1), so a pass takes a few seconds instead of one long frame. A pass still under way when the next is due finishes first. Without os.clock, `stepsWithoutClock` (6) steps per slice.
- **One route per step**: a push or a line move (`rerouteFront`) queues one step per group right after itself, so a breakthrough no longer routes the whole front in one frame. Outside a pass (front focus) they route at once as before.
- **Diagnostics**: a single step over `slowStepMs` (60) is named in the log (`ground: slow step push route (Blue Tanks ...) took 75 ms`, three per pass at most), and the 30-minute stats add `ground steps (avg/max)` per kind of step.
- A failing step is logged as `ground live (<step>)` and the pass goes on (an error in `push` used to end the whole tick).
- Tests: stub `liveslices` (a pass over many slices, one route step per line group, a failing step, `G.liveTick` finishing a pass under way).

### Smooth front lines, road-first front movement, no vehicles in water (2026-12-01)

Owner, 2026-12-01: "fix the supply lines snapping directions ... make the frontline ai prefer more roads and open terrain for movement unless they get stuck or are in trouble ... units spawning in water ... make sure the ai will still ford rivers" (a Germany front had Leopards, Bradleys and Abrams standing in a harbour). Runtime only: **refresh** existing missions (`tools/refresh_runtime.py`). Stub-tested on Black Sea, Syria North and Golan Heights Lite; **not run in DCS**. All defaults are in one table, `ground.routing` in `rc_config.lua`.

- **The line no longer snaps round at road bends** (`rc_ground` G.routeHeading): the line's heading, which sets where every group of a front stands and faces, was the heading of the one supply-route segment the front fell on, so it flipped the moment the line crossed a bend. It is now the route's direction over `window` (2500 m) either side, blended `axisBlend` (0.3) toward the straight base-to-base direction. Through a right-angle bend it turns about 3 degrees per 200 m.
- **The line moves along the supply route** (`lineOf`, `G.forwardLimit`): a push or creep used to carry the line straight on from where it started, off a bending road and into a lake or the sea where the road follows a coast or river. Pushes, sieges and the infantry's "at the base" test now measure along the route.
- **Road first** (`G.legPoints`, `G.moveTo`): a line group sent 1500 m or more (`minRoadLeg`) drives to the nearest road within 1500 m (`roadSearch`), along the roads with DCS "On Road" pathing (bridges included), and only the last stretch off road in its line formation, as MOOSE's TaskGroundOnRoad does. Straight off road as before when the leg is short, no road is near, or DCS's road way is more than 2.5 x (`maxDetour`) the straight distance or missing. Used when the line moves, on a push, a retreat, after a squad pickup, for refills and artillery driving up.
- **Off road in trouble or when stuck** (`G.moveTick`, every live tick): a group on a road route that loses a vehicle or has an enemy within 3000 m (`contactRadius`) goes straight on off road for 300 s (`troubleSeconds`). A group that makes less than 60 m in 300 s (`stuckMove`, `stuckSeconds`) switches from the road to off road, or from off road to the road, up to 4 times. Reinforcements on their road get the trouble rule too.
- **Refills drive up** to their place in the line when their side holds (they used to stay where they spawned, 4 km behind).
- **No vehicle spawns or stops in water** (`G.dry`, `G.landPoint`): every vehicle laid out abreast is checked (they reached 140 m to the side of a checked start), and so is the start and the last waypoint of every spawn and every route of a ground group. One in WATER or SHALLOW_WATER moves to the nearest road point, or the nearest land on rings out to 1500 m (`waterNudge`). Waypoints on the way are not checked, so groups still ford rivers and cross bridges.
- DCS scripting cannot see forests or towns, so "open terrain" is what DCS's own off-road pathing picks; road-first keeps most of the driving on roads.
- Tests: stub `routing` (bend smoothing, line on the route, road-first and its fallbacks, a river crossing and a stop in a river, a redeploy where water all but a 120 m strip around a front put 7 vehicles in the water before, trouble and stuck switching).

### Plan gaps (2026-12-01, after the review fixes)

The unbuilt parts of `plan.md` that the owner settled (`fix-plan.md` part B). Runtime only: **refresh** existing missions (`tools/refresh_runtime.py`); no reconversion. Stub-tested on Black Sea, Syria North and Golan Heights Lite; **none of this has run in DCS**.

- **The campaign ends and starts again** (`rc_main` RC.endgame, `rc_persist`): when a side holds no zone, every player is told in chat that the campaign is won and restarts from turn zero, with warnings at 15, 5 and 1 minutes; after `restart.wonMinutes` (30) the save is kept as `<save>.won-<h>h.lua` (never deleted) and the mission ends, so the next load starts from turn zero. Off with `restart.resetOnWin = false`. Stub `endgame`.
- **Anti-shipping** (`rc_commander`, `rc_air`, `rc_shipping`): enemy cargo convoys at sea draw an ANTISHIP package with a 2-ship escort, after convoy interdiction, as Retribution's `PlanAntiShipping`. Stub `shipping`.
- **Packages cancelled before launch** (`rc_air`): a queued package whose base can no longer fly it, or whose route a new live SAM, EWR or ship now blocks, is cancelled and planned again (checked every `air.abortCheckSeconds`, 60). Packages in the air fly on. Stub `abort`.
- **Road graph** (new `rc_graph`): convoys and supply sources take the cheapest open road over the campaign's routes (Dijkstra, rebuilt when a route is cut or repaired or a base changes hands), with detours up to `logistics.detourFactor` (2.5) times the straight distance; the SAM re-site picks the donor nearest by road. Stub `graph`.
- **Depots that feed the enemy's convoys are struck first** (`rc_commander`): each supply site's loaded tonnes are counted and saved, and building strikes order by them, stable otherwise. Bridges are not targets yet: the converted roads have no bridge points.
- **Quieter log** (`rc_dcs`): per-event lines are kept behind `RC.config.DEBUG` (default off) and counted as `details=` in the stats line; an 8-hour stub run logs 348 to 385 lines instead of 831 to 843. Stub `quietlog`.
- **FOBs, motorpools, roadblocks and SAM re-sites are commander HTN tasks** (`rc_htn`, `rc_ground`, `rc_defense`): same conditions and results, now planned through the HTN planner.
- **`tools/dcs_log_report.py`**: reads a `dcs.log` and prints per 30 minutes the Lua heap low point, units, errors, spawn failures, ANTIFREEZE warnings and the costliest timer, then repeating errors and whether memory and units stayed flat.
- Not built: weapon stocks at airbases (needs DCS warehouse item names), bridges as targets, virtual units (owner: wait for a DCS run), rail, and the player slot hook (not answered).

### Map buildings as infrastructure targets (2026-12-01)

A campaign template that uses map buildings as targets (Retribution's scenery zones) keeps them as map buildings; one that places statics keeps its statics (owner, 2026-12-01). Built on the review fixes, which already give map-building targets Retribution's MapObjectIsDead trigger and keep them ruins after a restart. Runtime only: **refresh** existing missions (`tools/refresh_runtime.py`). Stubbed-tested only; **not run in DCS**.

- **Strikes on a map-building site aim at a map building** (`rc_air`): a site whose living targets are all map buildings was struck at the objective's centre, which can be 100 m from any of them. The strike now aims at the first living map building's own spot and is called off once that building is down, as it already was for a static.
- **No dressing around map buildings** (`rc_dress`): a site with a map-building target gets no kit (fences, berms, gates, guard huts) among the real buildings (owner: "leave them off"). Its air defence guards stay: it gets an empty fit (a centre and a heading, no objects), so it keeps its chance of a small air defence group (MANPADS, AAA or SHORAD, `rc_guards`) like a dressed site. Before this the empty fit was missing, so map-building sites never rolled for guards (owner, 2026-12-02: "make sure that the strike targets still have the chance to build small defenses"). Guards also keep clear of the map buildings' own spots and get four farther spots to try in built-up areas.
- Checked on the test campaigns' real map-building targets (fuel and ammo depots, command centres, power stations): income, depot capacity, IADS power and comms, player stats, the map boxes and captures already treat them as buildings.
- Tests: stub `scenerytargets`.

### Review fixes (2026-12-01, after 0.5.1)

The Dec 1 code review, re-checked at `81bfed0` (`fix-plan.md` part A). Most of it is runtime only: **refresh** existing missions (`tools/refresh_runtime.py`). The ruins after a restart and the campaign settings need a **reconversion**. Stubbed-tested only; **none of this has run in DCS**, and the converter changes were not run on a real conversion here (unit tests only).

- **Threat ranges from the units alive now** (`rc_state`, used by the commander, air, GCI and the map): Retribution's `max_threat_range`, so a SAM with its track radars dead no longer blocks routes or draws DEAD at full range. At start the live ranges equal the converter's on all three test campaigns.
- **Target map buildings die only with their own map object**: a dying object counts only if the target's zone point is within its own size (model box + 5 m, at least 10 m), not anything within 60 m; the player stats use the same match. **Reconverted missions** carry Retribution's MapObjectIsDead trigger per target (exact) and a flag-driven scenery destruction, so a dead target stays a ruin after a restart (DCS rebuilds map objects at every load).
- **Campaign settings as the new-game wizard applies them** (`generate.py`): durations given in minutes become durations (a 45-minute BARCAP was read as 45 s), enum settings their members, plugins merged with the defaults; the campaign's generator keys (`no_carrier`, `no_lha`, `no_player_navy`, `no_enemy_navy`, `squadron_start_full`) and mod flags are switched on, and the command line can only add to them.

- **A capture redeploys only its own fronts** (`rc_ground`): it used to run the full deploy, which despawned every line group on the map, the assaults, the airborne and mechanised infantry and the interceptors, sent them back to their bases and reset every front's push. Now only the groups tied to the captured base go; the bases on either side deploy lines and support for the changed fronts, and every other front keeps its groups and push. Stub `capturekeep`.
- **Battle verdict judged from both sides** (`rc_ground`, with `fixes.battleImpactOwnStance`): the change is the mean of each side's own verdict, so it is the same whichever base is looked at first. The common both-defensive result moves from the minor step to halfway between minor and normal; `G.battleDelta` is the one place to change back.
- **Recalled convoys bring their load back** to their base, or the nearest connected base of their side, or count it lost (`G.returnLoad`); it used to vanish.
- **Deliveries never lower a stock** (`rc_logistics`): a capped delivery to a base holding more than the limit (a garrison, an uncapped delivery) used to cut it back to the limit.
- **Helicopter airlift speed and altitude no longer leak** onto every later AUFTRAG: MOOSE's `NewLANDATCOORDINATE` sets them on the class (`Moose_.lua` 90514), so the runtime moves them onto the mission and clears the class.
- **A flight's losses count until it is home** (`rc_air`): the squadron link was dropped when the package ended, so aircraft shot down on the way back were never lost. Kept until the group is gone (or `air.homeboundSeconds`, 4 h); a landed aircraft that MOOSE takes back is not a loss (new LAND/TAKEOFF handling in `rc_events`).
- **CSAR pick-ups are not kills** (`rc_csar`): MOOSE removes the pilot group at the pick-up and fires Boarded 5 s later; a check in that gap booked the pilot as killed. Now a pilot in MOOSE's in-transit list is on board, and a missing group is settled only after `csar.goneGraceSeconds` (15 s).
- **IADS sites come back from dark with radar on** (`rc_iads`): an EWR (which MANTIS never switches) stayed dark for good after its power came back.
- **An error in a planning slice no longer stops all planning** (`rc_main`): the pass is dropped, logged, and the side asks for a new one.
- **Procurement balance 0 or 100 with one value at zero** no longer gives NaN (`rc_procurement`).
- **Doctrine keys the neutral profile leaves nil** (`reserveShare`) are kept (`rc_personality`).
- **A refused save is also kept** as `<campaign>_state.refused.lua`, where backup rotation never reaches (`rc_persist`); a save from another conversion is not copied.
- Tests: stub `fixes` (one check per fix) and `capturekeep`; `iads` checks a site coming back from dark, `foreign` the refused copy, `cull` the class leak.

### Converter app (2026-12-01, after 0.5.1)

Phase 2 of `docs/app-design.md`: the converter in a browser tab, with the map preview built in. `convert.bat` stays.

- **App** (`converter/app/`, `Converter App.bat`): a web server on 127.0.0.1 (Python's own `http.server`, nothing new to install) and one page. Pick a campaign, a save or an earlier conversion; factions, weather, splash, SDB, and every other switch under Advanced; Preview (map, no mission) or Convert (mission and map, optional copy to Saved Games). The log streams to the page and the map opens in it when the run ends. Each run is the command line in a child process with a seed the app picks, so Convert matches the Preview. Requests only from localhost and changes only from the app's own page; files only under `out\`.
- **Converter**: `--result-json FILE` writes the run's paths, summary and warnings for the app. `--no-advanced-iads` turns Retribution's advanced IADS off even where the campaign yaml asks for it.
- **Advanced IADS is on by default in the app** (unticking it passes `--no-advanced-iads`); `convert.bat` still follows the campaign yaml.
- **Release**: carries `Converter App.bat`; README.txt describes it.

### Map preview of a campaign (2026-12-01, after 0.5.1)

Phase 1 of the converter app (`docs/app-design.md`): a map of the campaign before you fly it.

- **Converter** (`converter/preview.py`, `converter/data/preview.html`, `converter/geo.py`): `preview.html` next to the mission, a Leaflet page with a Campaign view (bases, SAM and EWR sites with rings, strike targets, routes, Retribution's front line) and a Server-at-start view (the front line the runtime draws, the groups holding it, every F10 drawing). `convert.bat` asks; `--preview`, `--no-miz --preview` for a preview alone, `--no-browser`; `python -m converter.preview <data file>` for a finished conversion. DCS coordinates to latitude and longitude with pydcs's projection table, in plain Python.
- **Runtime preview** (`runtime/preview/preview_run.lua`): loads the test stub, the data and the built runtime, plays ten minutes and returns the campaign, the F10 drawings with their geometry, the front and the ground groups as JSON. Runs in lupa, or in a `lua5.1` program without it. Under half a second for the three test campaigns.
- **Release**: carries `runtime/preview` and `runtime/tests/dcs_stub.lua`.

### Foothold's -smoke map marks (2026-12-01, after 0.5.1)

Players coming from Foothold type `-smoke` (its Zeus.lua game-master marks); the runtime only knew `smoke`, so the mark stayed on the map and nothing happened.

- **Runtime** (`rc_marks`): a command typed with Foothold's leading dash is the same command (`-smoke blue`, `-help`, `-jtac-code:1688`). Only for the runtime's own words: a player's note such as `-bridge out` stays on the map.
- **Runtime** (`rc_shop`): `-smoke` drops red smoke at the mark when no colour is given, and red for a colour it does not know, as Foothold does; `-smoke blue` / green / white / orange as named. Plain `smoke` keeps `shop.markSmoke.defaultColor` (green). The smoke-by-mark cooldown (60 s per player) and the coalition-only rule apply to both forms (Foothold has neither). `help` lists `-smoke`.
- Not copied: Foothold's other Zeus marks (`-create`, `-destroyN`, `-explode`, `-illuminate`), which any player could use to spawn or delete units.
- Tests: stub `shop` checks `-smoke`, `-smoke orange`, an unknown colour, the cooldown, plain `smoke` unchanged and a player's own `-` note left alone. **Refresh** missions (`tools/refresh_runtime.py`) to get it; no reconversion.

### Front focus (2026-12-01, after 0.5.1)

Owner: "more culling based on where players are", then "instead of simulating the other front make them have less units but never 0 ... i don't want players to notice them spawning in and out all the time so i'd say even the fronts out in the beginning but by using the reinforcements try to inflate a front where the players are playing without making it impossible to push through, maybe spreading the front or combining when they are close enough", "have them do flanking maneuvers after spreading and try to not completely pass enemy units" and "merging two fronts into a very wide one". This replaces the simulated fronts tried first (no front is simulated now). **Not run in DCS.** Refresh a mission to get it (`tools/refresh_runtime.py`); no reconversion needed.

- **Runtime** (`rc_frontfocus`, new; `frontfocus` in the config). Every front is a live DCS front. A front with no player within `hotNm` (40 NM, or where a flying player will be in 2 minutes) is quiet: each side holds `thinGroups` (2) line groups of `thinUnits` (4) plus its battery, never 0. A start with no players puts every front at that even size.
- **Hot fronts**: a player within 40 NM heats the front. Both sides then grow through the normal reinforcement flow (reinforcements drive up from 4 km behind the line, every `hotReinforceFactor` (0.35) of the usual pause), up to a share of the unit budget. A side never has more than `evenMargin` (2) groups beyond what the other side has on and toward the line, so a hot front stays even and can be pushed through.
- **Unit budget** (owner: "for the front lines using the culling fill them to max performance capacity", "900 unit cap sounds good"): hot fronts share `budget.liveUnits` (900) live campaign ground units, counting the objectives the culling keeps in DCS and every other ground group, up to 12 groups of 6 a side and within what the base can field. Adaptive: under `lowFps` (25) for a while it shrinks by 10 %, over `highFps` (40) it grows back, between `minUnits` (500) and `maxUnits` (1500); kept over a restart.
- **No pop-ins**: nothing spawns or despawns within `hideNm` (6 NM) of a player. A reinforcement whose start point is that close waits a minute; a group going home does not despawn at its base with a player that close.
- **Nobody in a slot**: DCS test 2026-12-01 with simulated fronts, watching without a slot: "the frontlines now have no units" (an observer on the F10 map or in spectators is no player to the mission). With front focus no front is ever empty: with nobody in a slot every front is at its thin size.
- **Going quiet**: 5 minutes (`coolSeconds`) after nobody is within 55 NM (`coolNm`), the extra groups drive home one at a time, outermost first and never one within 6 NM of a player, and despawn at their base. The front ends at its thin size.
- **Spreading**: a front's line groups are spread evenly across its width (at most every `spreadSeconds`, 180 s), and reinforcements fill the emptiest place.
- **Joined fronts**: two fronts side by side within `joinNm` (15 NM) are one wide front. Their edges extend toward each other (up to the midpoint), they heat and cool together, and a player near one heats both.
- **Flanking** (`flank`): on a hot front, a side on the attack with at least 6 line groups sends its outermost group on each wing round the enemy's edge (`outset` 1200 m past it), and its final point stops `short` (200 m) of the enemy line, so it does not drive through and past the enemy. A flanker rejoins the line when its side stops attacking.
- **More culling**: air defence sites around a quiet front are at their core (fighting groups only, no trucks, dressing or guards; `coreSitesAtQuietFronts`). `objectiveRangeNm` (off by default) can cull objectives closer around quiet fronts.
- **Logs**: `frontfocus: front A / B is hot ...`, `... is quiet again ...`, `... sends a group round the left/right flank ...`, the budget's frame-rate changes, and a summary every 30 minutes.
- Tests: stub scenario `frontfocus` (thin, even fronts at start; a player heats their front; growth stays even; no spawns within 6 NM; spreading width; joined edges; flankers stop short of the enemy line and rejoin on a stance change; the budget's caps, shrinking and frame-rate sampler; groups sent home after the player leaves; restart). The stub moves no units, so arrival, spreading and flanking routes are checked as orders, not as movement. The older scenarios run with `frontfocus` off.

### Foothold's CSAR map markers (2026-12-01, after 0.5.1)

Owner: "orange circle map marks for friendly csar like in foothold". Foothold (leka1986/Lekas-Foothold, `zoneCommanderv2.lua`, `LogisticCommander:createCsarMarker`) puts a read-only F10 mark point, DCS's own map pin drawn as an orange circle with its text, on each friendly downed pilot, for that pilot's side: "[player] Lost: N Credits" or "Downed pilot", then "ADF: nnn kHz". Ours had only the MAYDAY text, MOOSE's F10 > CSAR list and Campaign > Downed pilots. Our own code (Foothold: ideas only).

- **Runtime** (`rc_csar`): a read-only F10 mark point on every pilot waiting for rescue, for the pilot's own coalition only (the enemy sees nothing). Its text: "[player] type" or "Downed pilot (type)", "ADF: nnn kHz", what a rescue pays the budget, and "AI helicopter on the way" when an AI rescue helicopter is assigned. A mark point's text cannot change in place, so the mark is re-made only when its text changes, as Foothold does.
- When it appears: as soon as the pilot is down and waiting; also for pilots put back after a restart, and for pilots an AI helicopter put down again when it gave up. Pilots who come down near an enemy base (captured) or an own base (walk home) never get one.
- When it goes: the pilot is on board a helicopter (player or AI), killed, captured after `csar.timeoutMinutes`, or pushed out by the 10-pilot limit (checked every 20 s). Marks are not saved; they follow the saved pilots.
- Settings: `csar.marks` (`enabled`, `refreshSeconds`). Counted in the F10 mark budget as `csar` (20: 10 pilots per side).
- Tests: stub `csar` checks the mark for blue only and red only, on the pilot, its text and beacon, kept when nothing changed, gone after a player pick-up, the timeout and an AI pick-up, none for a captured pilot, "AI helicopter on the way", and the marks back after the restart. **Refresh** missions (`tools/refresh_runtime.py`) to get it; no reconversion beyond the one CSAR already needs.

### Loadouts follow the campaign date (2026-11-30, after 0.5.1)

Found by the Fulcrum pack (1989): the converter exported Retribution's default loadouts and its own overrides without the campaign's `restrict_weapons_by_date`, so F-15Cs carried AIM-120C (1996), F-16s and Hornets AIM-9X, JDAM and targeting pods, Su-24s KAB-1500LG-Pr, MiG-29s BetAB-500ShP. **Reconvert to get it.**

- **Converter** (`export.py`): with `restrict_weapons_by_date` on, every exported loadout goes through Retribution's own `Loadout.degrade_for_date` for the campaign date and the faction that flies the type (blue's if both; its `weapons_introduction_year_overrides` count): each late weapon gets its period fallback or goes. After the payload overrides, which name modern weapons outright. The conversion log lists the types changed. Fulcrum Alert 1989: 10 types changed, 0 late weapons left in 1,221.
- **Override**: the MiG-29 Fulcrum module's runway attack uses its plain BetAB-500 payload (the BetAB-500ShP one lost every bomb to the date rule).
- Known: the AV-8B NA keeps only AGM-122 Sidearms on CAS/DEAD/SEAD in 1989 (Mk-82/83 stay on strike); the AH-64A loses AGM-114K before 1993 unless the faction dates it earlier.

## Version 0.5.1 (2026-11-30): multiplayer client crash fixed

**The cause, found from the third crash** (`dcs.log-20261130-235141`, the mission DCS was running packed with it): 0.5.0's runtime moved the converter's FOB pads off map buildings at the start by destroying the mission editor's FARP statics and spawning the same names again (`Dr.fitCampaignPads`). Every multiplayer client that joined afterwards loaded the original FARPs from the .miz, was then told they were destroyed and replaced, and DCS read the position of a freed airbase: `DCS.exe +0xE38429` access violation, under a second after `NO ATC COMM HELIPAD` for FOB Karlshorst and Genthin, the two FOBs moved, logged a second time (the respawn). The crash came again with the editor-shaped pad groups below in the mission, so it was not their shape.

- **Runtime:** the converter's FOB pads are never destroyed or respawned. They are still checked against map buildings at the start; pads in the way are reported in the log with the clear spot found within 300 m (`Dr.campaignPadFits`), and left in place. Stub `campaignpads` checks that nothing is spawned, destroyed or re-registered. Pads the runtime makes itself (forward FOBs, FARP sites) are not editor objects and still avoid buildings.
- **Missions already converted with 0.5.0:** refresh them (`tools/refresh_runtime.py`); no new conversion needed.

### Pad groups shaped as the Mission Editor writes them (2026-11-30, after 0.5.0)

DCS crashed twice for a client joining Festung Berlin (SDB) on the 414th JFG-2 server: `DCS.exe +0xE38429` access violation, under a second after DCS set up the FOB heliports; `NO ATC COMM HELIPAD + FOB Karlshorst Pad 1` logged twice (once for each single-pad FOB). The six-pad groups (0.5.0) differed from an editor-made pad group (the owner's farpfobexample.miz): the group carried pad 1's own name, every pad had `dynamicSpawn` / `allowHotStart` (only the first pad is the FARP; the others are its spots), the frequency was a number, no `tasks`, `canCargo` set, group heading 0. **Not the cause** (see 0.5.1 above: the crash came again with this shape), kept because it matches the editor.

- **Converter** (`miz.py`), exactly as the owner's updated farpfobexample.miz (dynamic spawn and unlimited stock on): pad groups named apart from their pads ("FOB Karlshorst Pads"; the pads stay "FOB Karlshorst Pad 1".."6", which everything looks up), no `dynamicSpawn` / `allowHotStart` on any pad (the editor keeps them, with `dynamicCargo` and the unlimited flags, in the first pad's warehouse entry, which the converter already wrote that way), frequency as text, `tasks = {}`, no `canCargo`, the group facing as pad 1. `verify_miz` refuses any other shape and a FARP warehouse without dynamic spawn and unlimited stock.
- **Refresh** (`tools/refresh_runtime.py`): reshapes the pad groups of an existing mission the same way (keeps its world and save).
- **Runtime** (`rc_dress`): its own pad groups (forward FOBs, FARP sites) spawn in the same shape.
- Tests: converter tests for the shape and the refresh; stub `dress` and `campaignpads` check it.

## Version 0.5.0 (2026-11-30)

Everything since `0.4.0-pre2`: converter `0.5.0`, runtime `0.5.0`. **Reconvert your campaigns**: the converter changed (weather choice, briefing, FOB pads, splash damage, SDB, required modules, settings), and every conversion is a new world. The sections below, down to "Version 0.4 pre-release 2", have the details. In short:
- **Converter:** weather presets from 414TrainingRedux chosen at conversion and given as a METAR in a new briefing (mission paragraph, weather, comms channels, default briefing image); optional Modern F-15E SDB enabler and Splash Damage 3.4.7 (standard or ground ordnance); Required Modules cleared; LHAs moved toward the front; every FOB gets the six-pad FARP of single helipads; text durations in a campaign's settings become seconds; a clean release folder (this zip).
- **Air war:** strikes get aircraft and launch slots (the air picture was mostly CAP); heavy bombers are preferred for deep attacks, raid over short-range defences and attack from high, each doctrine its own way; ramp starts for the next flight; parked squadron aircraft on their fields as strike targets; CSAR after Foothold 6.5.6, paid by USAF pilot training cost; an Air Offensive doctrine.
- **Ground and sea:** the front tops up instead of respawning (the Tunguska that kept coming back), no spawns under players, fronts measured from the bases as Retribution does, routine convoys leave a slot for starving bases, fallen bridges cut every road over them; naval convoys with faction escorts on shipping lanes; carrier recovery legs that stay off the coast; the Tarawa movable by map mark.
- **Pads and menus:** FOB pads in the owner's layout, kept off map buildings at start; readable pad names; a cleaner F10 menu.
- **Campaigns** (campaign maker): Five-Day War 2008, Herbststurm 1990, Herbststurm II Berlin 1991, Festung Berlin 1990, Reforger 87, Yom Kippur 1973 (Sinai and Golan) and the six-campaign Fulcrum pack.
- **Not run in DCS yet:** most of the above is stubbed-tested only (162 scenarios); the README status table says what has been seen in DCS.

### Bombers by doctrine (2026-11-30)

Owner: "make the usage of bombers behave differently with each personality". The bomber settings below moved from `commander.bombers` (now only `types` and `minRangeNm`) into a personality trait `bombers` (`rc_personality`): `prefer` (task -> NM a bomber squadron counts closer; only those tasks prefer bombers), `over` (how far into air defences a bombers-only raid goes: `none`, `low` = over SHORAD/AAA, `medium` = into MERAD cover, then only with a SEAD escort it cannot do without; long-range SAMs always stop it), `minFlight` (bomber cell), `reserveShare` (bombers kept back) and `attackFt`. **Stubbed tests only, not run in DCS.**

| Doctrine | Bombers prefer | Raid over | Cell | Kept back | From |
|---|---|---|---|---|---|
| Retribution (neutral) | strike, runway, anti-ship 250 NM | SHORAD | - | side's | 30,000 ft |
| AirLand Battle | strike, runway 250, anti-ship, BAI 200 (follow-on forces) | SHORAD | 3 (B-52 cells) | side's | 30,000 ft |
| Deep Battle | runway 350, strike, anti-ship 300, BAI 200 | SHORAD | 4 (regiment raids) | side's | 25,000 ft |
| Pre-emption | runway 400, strike 150 | SHORAD | 2 | side's | 25,000 ft |
| Air Defence Umbrella | anti-ship 150, strike 100 | never into SAM cover | - | half | 33,000 ft |
| Reconnaissance-Fire | strike 400 (infrastructure), anti-ship 200, runway 150 | never into SAM cover | 2 | side's | 33,000 ft |
| Air Offensive | strike, runway 400, anti-ship 250, BAI 150 | MERAD, with SEAD (Linebacker II) | 3 (4 with its raids trait) | side's | 33,000 ft |

- Stub scenario `bombers` plans the same board under each doctrine. Black Sea, the enemy left with short-range defences: Retribution 3 bomber raids, Deep Battle 2 in 4-ship cells, Umbrella and Reconnaissance-Fire none; with MERAD left: Air Offensive 1 raid into MERAD cover with SEAD in a 4-ship cell, Retribution none. Each raid stays within its doctrine's `over`, every bomber flight meets its cell.

### Heavy bombers fly when they can (2026-11-30)

Owner: "check the commanders and make sure they use large bombers when able". Runtime only (`commander.bombers`). **Stubbed tests only, not run in DCS.**

- **What was wrong.** The commander picks a squadron by distance (75 NM counts as much as a wrong primary task); the aircraft's own task priority only broke ties. A bomber regiment at a rear field lost every strike to a nearer tactical squadron: Five-Day War's Tu-22M3s led 8 of 19 raids they could fly. Retribution also gives the Tu-22M3 (and Tu-142) a 150 NM mission range. And the big campaigns plan hardly any strikes at all: every building in Black Sea and Syria North is under a SAM circle, and Retribution's planner waits for DEAD on each one, SHORAD included, so bombers had nothing to fly.
- **Preference.** On a strike, runway or anti-ship attack, a heavy bomber squadron (`bombers.types`: B-52H, B-1B, Tu-160, Tu-95MS, Tu-142, Tu-22M3, H-6J) counts `preferNm` (250 NM) closer, and may fly at least `minRangeNm` (1200 NM). Five-Day War: 12 of 21.
- **Raids over short-range defences** (`overShorad`). A strike or runway attack on a target that only SHORAD and AAA cover goes at once as a bombers-only raid (escorts as usual) instead of waiting for DEAD on every SHORAD site; SHORAD on the way in does not stop it. Medium and long-range SAMs still do: the IADS rollback comes first. No purchase request when no bomber is free.
- **From high.** Heavy bombers' strike and runway attacks are flown from at least `attackFt` (30,000 ft); MOOSE's strike default was 2,000 ft, inside SHORAD and gun range.
- New stub scenario `bombers`: the raids a side's bombers could fly over 6 hours and how many they led; with the enemy's medium/long SAMs gone, the bombers fly (Black Sea: B-1B runway raid on Krasnodar-Center; Syria North: Taftanaz); every bomber attack at attackFt or above.
- **Not changed**: stand-off weapons. Retribution's strike loadouts are mostly bombs (B-52H and B-1B: GBU-31; the Tu-95MS has Kh-555 cruise missiles), so bombers are not sent into medium/long SAM cover.

### FOB pads: the six-pad FARP, off buildings (2026-11-30)

Owner (Bernau, Herbststurm Berlin): "the converter is still placing invisible farps in buildings they are not the correct farp type". The converter copied each FOB's pads from the campaign as they were (the campaign maker wrote Invisible FARPs in a line 300 m east of the town), and the runtime's building check covered only the pads it spawns itself. **Reconvert to get it. Stubbed tests only, not run in DCS.**

- **Converter** (`converter/links.py standard_fob_pads`, before Retribution's generator): every FOB's pads become the owner's layout (farpfobexample.miz): six `SINGLE_HELIPAD`s in two facing rows of three, one static group = one FARP, centred where the campaign put its pads. It moves up to 300 m to stay off water and out of Retribution's landmap exclusion zones (towns, forests, mountains), else onto any dry ground. `--campaign-pads` keeps the campaign's own pads.
- **Runtime** (`Dr.fitCampaignPads`, at the start before anything uses the pads): each FOB's pads are checked as one cluster against DCS map buildings at their real size, water and slope; a cluster in the way moves as a whole up to 300 m: the old statics are destroyed, the same names spawned as one dynamic-spawn group there, stocked, and MOOSE registers each airbase again (`_DATABASE:DeleteAirbase` / `AddAirbase`: it keeps a heliport's parking spots from load). Same result after every restart. Trees: DCS gives scripts none. New stub scenario `campaignpads`.
- **Campaign maker**: the builder writes the same layout of single helipads (`pads:` 1-6, default 6, centred 300 m out along `pad_bearing`), so Retribution itself gets them too. Five-Day War rebuilt.
- **Not run in DCS**: destroying and respawning a mission-editor FARP under the same names, and MOOSE flying a FOB airwing from the moved pads.

### Campaign-maker campaigns in the stub tests (2026-11-30)

The stub suite run on the skill-built campaigns (Five-Day War 2008, Herbststurm Berlin 1991) found runtime bugs and tests that assumed every side has fighters, AEW&C and many targets. Runtime only: a refresh brings it. **Stubbed tests only, not run in DCS.**

- **Squadrons at an off-map spawn fly nothing** (`C.grounded`). The converter builds no AIRWING there (Retribution air-starts those flights, the runtime cannot): Five-Day War's Tu-22M3, A-50 and IL-78M at Shaykovka got packages every plan that never launched, and their AEW&C and tanker took support slots from the rest. The commander no longer plans them and the mission start warns "squadron(s) at an off-map spawn cannot fly in DCS". The campaign maker now bases such units on a rear airfield (Five-Day War: Mozdok, Mineralnye Vody); its validator warns.
- **Fronts measured from the bases, as Retribution does.** `frontline.py` snaps a front's route ends to the two bases; the runtime used the route as drawn, which ends on the road a few km outside each base (the campaign maker's routes: 3.5 km), so every front, roadblock and emplacement distance along it was that much off. Convoy paths and where reinforcements join the road still use the road route.
- **A fallen bridge cuts every road over it**, not only the first route found (routes out of one base often share their first km).
- **Routine convoys leave a slot free** (`logistics.routineConvoyReserve` 1) for a base short of supply: Herbststurm II's five fronts' routine runs took all three slots.
- **Mobile SAM sites keep their home over a restart** while it is still a base of their side within `mobileSam.keepHomeWithin` (10 km) of the best one: two bases nearly as close to the front (Altes Lager 12.5 km, Tegel 13.5 km) swapped and sent a site 69 km across the map.
- **The assault wave fits the plan window.** Strikes were spread over a whole window after the SEAD/DEAD wave, so with many shaping packages (Five-Day War's red against Georgia's SAMs) the last ones were set past the next plan. The assault wave now starts at most half way and spreads over the rest.
- The `air_offensive` doctrine (section below) is in the runtime now; the campaign maker's spec already offered it (Herbststurm Berlin's red).
- Tests: CAP/AWACS checks only for a side that has such a squadron at a base it can fly from; the TACAN check knows Y channels 64 and up; the JTAC scenario brings two more enemy vehicles into sight where the campaign has none; the front-churn guard is 1500 marks a day for one front plus 250 per other front.

### Air Offensive commander doctrine (2026-11-29)

Owner: "make a new commander doctrine for more sead/large bomber raids" (for the Herbststurm II campaign). **Stubbed tests only, not run in DCS.**

- **New personality `air_offensive`** (`runtime/src/rc_personality.lua`): Linebacker II, the Desert Storm air campaign, Allied Force. Launch slots go to DEAD 1.9, SEAD 1.8, STRIKE 1.7, OCA/Runway 1.6 before CAS 0.7. SEAD/DEAD shaping may last twice as long (`shapeFactor` 2). The operations director weights suppression 2.0 and isolation 1.6. Strikes favour power, comms, command, fuel and depots. Fighters are AWACS-fed and commit together, jammers are always on, and SEAD flights are weapons free from 60 NM.
- **New trait `raids`** (every personality; neutral = Retribution's packages): `strikeFlights`, `minFlightSize` and `escortAll`. `C.fulfil` (rc_commander) plans STRIKE and OCA_RUNWAY main flights at `minFlightSize` when the squadron has the aircraft, otherwise as proposed. It adds `strikeFlights - 1` more main flights on the same target from any free squadron, and with `escortAll` gives every STRIKE, OCA and DEAD package SEAD and fighter escorts as optional escorts (a missing one never scrubs the package). The air offensive has 2 flights, 4 aircraft each, with escorts: a 2-ship strike becomes two 4-ships. Other personalities are unchanged.
- **Campaign-chosen doctrine:** a campaign yaml may carry `retrocampaign_personality: {blue: ..., red: ...}` (Retribution ignores the key). The converter uses it for a side left on `auto`, so `--blue-personality` / `--red-personality` still win. The retribution-campaign-maker builder writes it from the spec's `campaign.personality`.
- Tests: `doctrine` checks the air offensive launch order and a raid planned through `C.fulfil` against the neutral commander (black_sea, syria_north, golan_heights_lite: 2 aircraft become 8 in 2 flights, escorts kept).

### Parked aircraft at their airfields (2026-11-29)

Owner: "having bought aircraft waiting uncontrolled or alert 5 at their airfields so they are bombable by players like in real life. this should award money and effect the squadrons. enemy oca strikes should also target friendly planes. dont overcrowd airfields ... limit blue to 4 planes favoring long range bombers red should do the same but have a larger limit ... be careful for performance". Runtime only (`runtime/src/rc_parked.lua`, config `parked`): a refresh brings it. **Stubbed tests only, not run in DCS.**

- **FOB and FARP pads in the owner's layout (farpfobexample.miz, 2026-11-30).** Six single helipads in two rows of three, 38 m apart and facing each other across the lane, 40.5 m between the pads of a row, measured from the owner's mission. They are spawned as one static group: one FARP with a spot per pad (as in the example; before, each pad was its own 1-spot FARP). The layout moves as one block (up to 120 m) to ground that is clear: every pad's footprint is refused on water, shallow water, roads and runways and on slopes, and checked against nearby buildings at their real size. Where six do not fit, the same shape smaller (4 = two facing rows of two, 2 = one facing pair) is tried before the site goes without pads. `dress.fobPads.count` and `dress.farpSitePads.count` 6. **Trees**: DCS's scripting API offers no forest or tree query; the building check also refuses anything DCS reports as scenery, which may or may not include trees on a map. Not checked in DCS. The campaign's own FOB helipads (written into the .miz by the converter) keep their places.

- **Splash damage option (owner 2026-11-30).** `--splash standard` or `--splash ground` (`convert.bat` asks; default off) packs Splash Damage 3.4.7 by Stevey666 (https://github.com/stephenpostlethwaite/DCSSplashDamageScript, MIT, `converter/data/splash/`, files unchanged) into the mission, loaded at start after the campaign's scripts. "ground" is the author's "Standard With Ground Ordnance" file: the same script with `track_groundunitordnance` on, so artillery and tank shells get the larger explosions and cook-offs too. Read before shipping: no file, OS or code-loading calls, no MIST; it reads the player list only for its (off) killfeed; its F10 menus (radio menu, strobe control) and on-screen messages are off by default. **Not run in DCS** with the campaign. Expect: units finished by the script's explosions may not credit the player who dropped the bomb in the campaign's player stats (a script explosion has no shooter), and more explosions cost frame rate.

- **Server run 2026-11-29/30 (Five-Day War, about 2.5 hours, Hind and Apache players): no RetroCampaign errors (`errors=0`).** Fixed from it:
  - **The front respawned every 30 minutes** ("a tunguska continually respawned on the frontlines"). Since the economy became continuous the front cycle runs every 30 minutes, and it ended in `G.deploy`, which despawned every line group, fighting or not, and spawned the whole line again in place: a vehicle killed since the last cycle was back at once. The cycle now tops up only (`G.topUp`): live groups stay; a line slot with no live group is refilled from the base's pool `ground.refill.behind` (4 km) behind its place and drives up; a SHORAD slot waits `ground.refill.shoradMinutes` (30) after its vehicle was lost; artillery refills the same way; roadblocks only at a full deploy (mission start, captures). New stub scenario `refill`.
  - **FOB pads inside buildings** (owner: "use 4 single fob pads and make sure they arent in building"). `dress.fobPads.count` 4 (was 2). The scenery test only looked 24 m around a pad, and DCS finds buildings by their centre, so a pad beside a large building passed. Pads are now checked against every building within 70 m at its own size (its model box, `Object.getDesc().box`, or 25 m without one) plus 10 m, and move up to 120 m to clear ground; a pad that finds none is left out. New stub scenario `padclear`. The Five-Day War campaign's own FOB helipads (two invisible FARPs at each town centre, from its template) are not moved by this.
  - **Teleported back at the red FOB, vehicles spawned under players** (second log of the same run): at 01:03 Gori's line was 14.3 km past the front, "assaulting the base" Tskhinvali; the front cycle's redeploy at 01:04 put both lines back in place and red's defenders back at their places, under the players there; at 01:05 the breakthrough started again from 3.3 km. The top-up above keeps live groups and the push. New groups (refills, and a full deploy after a capture) also never start within `ground.refill.clearRadius` (1.5 km) of an enemy unit or player: they start farther back, or not this cycle (`G.enemyNear`, `G.clearStart`).
  - **Pad names players can read** (owner: "make the naming of the fob and farp pads more obvious and clear for players"). Runtime pads were named `RC|D|E|<id>|P|1` and the converter's `RC|PAD|7|1`; the slot list showed that. Now "Gori FOB Pad 1" (a forward FOB, a second one of the same base "Gori FOB 2 Pad 1"), "<base> FARP Pad 1" (a FARP site), and from the converter "<base> FOB Pad 1", "<base> FARP Pad 1", "<airfield> Helipad 1"; no doubled word ("CEYHAN FOB Pad 1"). The label is saved with the site; pad deaths still find their site (`Dr.padSite`). A reconversion brings the converter's names.
  - **MOOSE's per-player Settings menu off** (`_SETTINGS:SetPlayerMenuOff`): it added an F10 entry per player and raised "attempt to index field '?'" in `MENU_INDEX:SetGroupMenu` when a player took a dynamic slot.
  - Not ours: 471 errors from the server's `Scripts\Hooks\DKSWeatherSampler.lua` (`_DKSWX_EV`, "attempt to index local 's' (a number value)") and 3 from DCSServerBot's `commands.lua`. One warning: a parked Ural-375 PBU could not spawn as a static and is left out of the dressing.
  - **Not run in DCS**: the refills driving up from behind the line, the pad building check with real DCS scenery boxes.

- **Parked aircraft face their runway (owner, Beslan screenshot).** Each static took the field's one heading; now each faces the nearest point on the longest runway's centre line (DCS `Airbase:getRunways()`, `course` is minus the heading), nose out to the taxiway; without runway data, toward the field's centre. `RC.parked.spotHeading`.
- **Ramp starts, "next flight only" (owner 2026-11-29).** A queued attack package's flights from an airfield are spawned cold and uncontrolled on the ramp 12 minutes before launch (`air.rampStart`: MOOSE `SPAWN:InitUnControlled` + `SpawnAtAirbase` from the squadron's template for that task, so with its loadout). Players can bomb them there; a loss counts for the squadron like any other. At launch each is wrapped in a `FLIGHTGROUP`, given its AUFTRAG and started (`StartUncontrolled`); it lands at home and despawns (`SetHomebase`, `SetDespawnAfterLanding`). These flights skip the AIRWING; the aircraft are committed from the spawn. A flight that could not spawn, or whose aircraft were all destroyed on the ramp, launches through the airwing as before. At most 2 such groups per side at a time (performance: each is a full AI group), and only where 4 parking spots stay free for players. Statics, escorts, CAP, support and helicopters are unchanged. The squadron's parked statics now step aside the moment aircraft are committed (`RC.parked.fit`), not at the next tick. New stub scenario `ramp`. **Not run in DCS**: whether DCS starts, taxis and launches these groups cleanly, how MOOSE FLIGHTGROUP flies the AUFTRAG without a legion, and the parking and frame-rate cost.

- **What stands there.** Each side's own squadron aircraft, as static aircraft (category `Planes`, the squadron's DCS type and livery) on free parking spots of the squadron's home airfield: at most 4 per field for blue and 12 per field for red, wrecks included (`parked.maxPerAirfield`; owner: "the limits should be blue 4 per field and red 12 per field"). No campaign-wide cap by default (`parked.limits`, 0 = none). The room kept for players (below) caps a field first: one of 20 airplane spots takes at most 7. Long-range bombers first (`parked.preferTypes`: B-52H, B-1B, Tu-160, Tu-95MS, Tu-142, Tu-22M3, H-6J, then Su-34, Su-24M, F-15E, Tornado ...), then other strike-capable types by mission range, then the rest. Never AEW&C or tankers, never helicopters. Only aircraft the squadron has on the ground (`sq.owned` minus flights), keeping one more free (`parked.keepFlyable`).
- **Room for players.** Only airplane spots (DCS Term_Type 68, 72, 100, 104; bombers and other large types 104 only), with 15 m (large: 40 m) to the next spot, preferring the far end of the ramp, and only while 6 spots and 60 % of the field's airplane spots stay free (`parked.reserveSpots`, `reserveShare`): small fields get none.
- **Destroyed.** The squadron loses that aircraft (`sq.owned`, `sq.lost`; no pilot), the other side gets half its Retribution price (`parked.rewardShare`), the player who did it gets its real-world value as an air kill in the stats (banked as usual), and both sides get a line. The commander's defensive plan counts the loss. The wreck keeps its spot for 6 h (back as a wreck after a restart), and the field parks no new one for 2 h (`wreckHours`, `refillMinutes`).
- **Needed for a flight.** A parked aircraft is part of the squadron, not extra: when a flight leaves the squadron with fewer on the ground than parked, the static goes (nothing lost) and comes back later. They are not flights: the AI aircraft budget (balance stages) never counts them.
- **Saved.** Parked aircraft and wrecks are in the save (`parked`); after a restart they are back on the same spots.
- **Enemy OCA.** A base with parked aircraft is an OCA target for the enemy commander (besides the old 20-aircraft rule), and its OCA package gets an OCA/aircraft flight (before, only with cold starts). That flight's `AUFTRAG:NewSTRIKE` aims at the most valuable parked aircraft there (MOOSE `STATIC:FindByName`), else the base as before.
- **Uncontrolled (off).** `parked.kind = "uncontrolled"` makes up to `uncontrolledMax` per side real uncontrolled one-ship groups from the squadron's template, on the spot; they never start up (no alert-5 scramble). Statics are the default (owner: performance).
- **Cost.** One timer a minute over the squadrons and at most a few dozen records; `getParking` only on candidate fields while a side is below its limit. Statics have no AI.
- **Stub scenario `parked`**: limits, spots, the small field, bombers first, a player kill (squadron, reward, stats, message, wreck, the field resting), the OCA target and the strike's aim, removal for a flight, save and restart (wreck back as a wreck, live ones on their spots), uncontrolled groups. Test campaigns (stub ramps of 20 spots on every field): Black Sea 39, Golan Heights 12, Syria North 38 parked.
- **Cost, with per-field limits.** Statics only (no AI), but a campaign with many red fields can have several dozen; placed at most 2 per side a minute. If the frame rate suffers, set a campaign-wide cap (`parked.limits`) or lower `maxPerAirfield`.
- **Not seen in DCS.** Whether DCS's dynamic spawn keeps a player off a spot a static aircraft stands on (the stub assumes `getParking(true)` leaves it out; if DCS offers it, a player could spawn into the static: then lower the limits or turn `parked.enabled` off); whether `getParking` fields and the static's livery and heading (the runway heading) look right; whether AI OCA flights find and hit the statics; the uncontrolled kind as a whole.

### Converter polish (2026-11-28): briefing, weather choice, release folder

Converter only: a reconversion brings it. **Not seen in DCS**: the briefing pages, picture and weathers were checked by reading the written `.miz` back, not in the game.

- **Briefing.** The situation page has a short paragraph on the campaign (factions, bases, fronts, how it runs) and the weather as a METAR at blue's main airfield (time in Zulu from the theatre's time zone; Retribution has no ICAO codes, so the airfield is named). Each coalition's task page is its comms: the commander's AEW&C and tankers (TACAN and UHF in the runtime's own order), the F10 tankers its faction can call, FOB and FARP pads, JTAC laser codes, and the ATC frequencies of its airfields at the start. The channels are read from `runtime/src/rc_config.lua`, so they follow the config. `converter/briefing.py`.
- **Briefing picture.** `converter/data/Screen_241130_180603.jpg` for blue, red and neutrals; `--briefing-image FILE` or `none`.
- **Weather choice.** `convert.bat` asks for the weather after the factions; by hand `--weather NAME`. `campaign` (the default) is Retribution's weather with winds halved, as before. The others are the 414th Training Redux presets: Default, Night, NightRain, LightRain, RainWind, FogTurb, Dusk, Dust, HighWind (`converter/data/weather/`, the 414th WeatherBuilder files plus the base mission's own). A preset is written as the Mission Editor saved it and sets the time of day; the campaign's date stays. `converter/weather.py`.
- **Modern F-15E SDB (`--sdb`, `convert.bat` asks).** Places the mod's enable object, as in the owner's example `..._mountainSDB.miz`: one hidden `ModernF15E_SDB` static (Fortifications, blue country, hidden on the map, MFD and planner), 3 km behind blue's rearmost base. The AI's loadouts do not change. Whether the racks appear in DCS with this object is the mod's behaviour and has not been seen with a converted mission.
- **Required modules.** Every converted mission's `requiredModules` is empty, and `verify_miz` refuses one that is not. The Mission Editor fills the list again when it saves a mission with mod objects: drop the `.miz` on `Clear Required Modules.bat` (`tools/clear_required_modules.py`) afterwards; it rewrites only the `mission` entry and keeps a `.bak`.
- **From dcs.log 2026-11-29** (Falcon and Multi-Part Russia, about 3 hours): no runtime errors. Fixed:
  - A save from an earlier conversion was logged as an error (`errors=1` in the stats). It is expected after a reconversion, so it is now a warning; a save refused for any other reason is still an error.
  - MOOSE warned "Invalid SADL 0148" on A-10C templates. The Mission Editor numbers empty SADL TNs in decimal when it saves; MOOSE reads them as octal. Templates now carry unique octal SADL TNs and Link 16 STNs from 0101 / 00101, and `verify_miz` refuses an 8 or 9 in either.
  - Not fixed (MOOSE's own code): MANTIS asks a group for its position through its first unit, which can be dead while the group lives ("Cannot GetCoordinate", "Cannot get the Positionable DCS Object for GetVec3"); harmless log lines.
  - Not ours: `resources/factions/modern_nato_stock.json` in `dcs-retribution-dev` holds unrelated text (saved there on 2026-11-24), so Retribution logs an error on every conversion. The release build leaves out any faction file that is not JSON.
- **Ships (runtime, `rc_naval`, `rc_shipping`; converter `converter/naval.py`).** Owner: "make a ship convoy work if the campaign has it for either red or blue, move the carrier into more reasonable recovery legs and make sure it doesn't run aground, make the Tarawa closer to frontline and movable with the map marks". **Stubbed tests only, not run in DCS.**
  - **Recovery racetrack.** Was: a 55 km leg into the wind and back, water checked every 2.5 km on the centre line only. Now a racetrack centred on the station: a recovery leg of 30 min (`naval.recoveryMinutes`) into the wind at the speed that gives 27 kn of wind over the deck (12 to 30 kn), then downwind back to its start at 18 kn; the wind is read again for every recovery leg. Every leg is deep water (DCS `WATER`, not `SHALLOW_WATER`) every 500 m, 2 km either side of the track once clear of its start, and all round its end; a track that fails is turned up to 30 degrees or shortened, then tried with half the clearance; with none the ship holds and says so once. Escorts whose own track runs into shallows follow the carrier's track instead.
  - **The LHA near the front.** The converter moves each LHA (as Retribution moves a naval base at the end of a turn: the point and all its units by one offset) to the open-sea point nearest its side's closest front that keeps 25 km from the front, 5 km of sea all round (Retribution's sea zones), every enemy air defence site's threat range plus 10 km and 45 km from every enemy base away. Multi-Part Russia: LHA-4 Nassau 15 km closer. `--no-lha-forward` leaves it.
  - **The LHA by map mark.** `lha` or `tarawa` in a coalition F10 map mark: the side's LHA sails there if the mark has 2 km of deep water round it and a clear straight track from the ship, at most 250 km away, once per 10 min (`naval.lhaMarks`). The station is saved; after a restart the LHA sails back to it from its .miz place.
  - **Cargo ships.** A shipping lane whose two bases are one side's carries fuel and ammunition to the end that needs it: two of the faction's cargo ships, 250 t each, at 12 kn, at most one convoy per lane and one departure per hour (times the balance convoy factor). A sunk ship loses its share of the load; a convoy with no progress for 30 min, or whose port falls, gives up (the load goes back to the sender, or is lost to the enemy). Convoys at sea are saved and put back after a restart. The lane's supply floor (`logistics.seaTrickle`) stays. Lanes in the test campaigns: Black Sea 1 (between enemies until a capture), Multi-Part Russia 2 (Novorossiysk - Sochi is red's). The AI does not hunt cargo ships; players can.
  - **F10.** Campaign > Ships: each carrier and LHA (leg, heading, speed, distance from its station) and the cargo convoys at sea.
- **F10 menu cleanup.** The Campaign test menu (force a capture, deliveries) is off by default (`test.menu = true` puts it back): every player could capture a base with it. Campaign is now Status, Mission board, Supply, Support (status, map mark commands, F10 tanker controls), Ships. A JTAC's Laser code menu lists the side's preset codes first; the full Foothold dial is under Laser code > Other code. The JTAC menus stay on the F10 menu itself (owner decision of 0.3 pre 2).
- **The air war was mostly CAP (dcs.log 2026-11-29, Multi-Part Russia, nobody in a slot).** Each side ran at the 0-player stage (1 attack, 1 CAP, 8 aircraft). The commanders planned 8 to 11 packages a pass (DEAD, CAS, anti-ship), but nearly every pass ended "0 packages queued": the 8 aircraft were shared with helicopter CAS, troop lifts and supply flights (4 kept for them by `air.aircraftForExtras`), AEW&C and tankers, and a standing CAP over every carrier and LHA (the LHA's flown by F-16s from Gudauta). A strike of 2 to 4 aircraft never fitted. The stub replayed it: 2 hours, 5 CAPs, 3 helicopter flights, no strike, 189 packages held for aircraft. Fixed:
  - The aircraft budget (`air.maxAircraftPerSide`, the balance stages' `aircraft`) counts combat packages only: CAP and attacks (`RC.air.combatAircraftUsed`). AEW&C and tankers are limited by the support slots, helicopter CAS, troop lifts and supply flights by their own flight caps. `air.aircraftForExtras` is gone.
  - The attack slots are the attacks' own: a fifth support package no longer takes the one attack slot a side has with nobody on.
  - A carrier's or LHA's own standing CAP only when fighters are based on it (`RC.commander.deckFighters`).
  - Replayed: 2 hours with nobody on now fly AEW&C, tankers, 2 to 4 CAPs and 1 to 2 attacks (DEAD, CAS) per campaign; with 2 players a side 3 DEAD, with 4 also anti-ship. New stub scenario `airmix`.
  - Not seen in DCS yet. More AI aircraft are up than before at the same stage (support flights and helicopters on top of the budget): watch the frame rate.
- **Live run 2026-11-29 (Multi-Part Russia, reconverted with the fixes above, nobody in a slot): still no strike in the first 27 minutes.** No script errors; both commanders planned (main effort, operation, stances, DEAD / anti-ship), the racetracks and the first cargo convoy ran. Two more blockers, fixed after the run (the running mission has the old runtime):
  - **Packages bigger than the stage.** With 8 aircraft red planned a 6-aircraft anti-ship and a 7-aircraft DEAD package and CAPs of 3 and 4; none could ever fit. The executor now cuts a package down to the stage (`RC.air.fitPackage`): escorts to one aircraft each, then escorts dropped (tanker and fighter escorts before SEAD), then main flights to two. At most 60 % of the side's budget for an attack, 25 % for a CAP, never under 2 (`RC.air.maxPackage`); at 24 aircraft little changes.
  - **CAP reservation.** Each missing CAP kept `commander.cap.reserveAircraft` (4) from the strikes, the front's and the carrier's 8 of 8; now at most half the budget.
  - Replayed, nobody on: both sides' first strike 11 to 17 minutes after the start on all three test campaigns. `airmix` now needs an attack from each side and no package over its stage size.
  - Seen, not changed: CAPs ended 10 to 23 minutes after launch ("cancelled by MOOSE", one out of ammunition) where earlier runs flew about 70.
- **Ship convoys like the ground ones (owner 2026-11-29).** One cargo ship per 250 t of load, up to 3 (`shipping.maxShips`). At `shipping.escortChance` (0.5) one warship of the faction's own navy sails at the head: its smallest class, frigate, then destroyer, then cruiser (never a carrier, LHA or submarine). At `shipping.militaryChance` (0.25) a faction with a landing ship (Ropucha) sends a military convoy of landing ships, escorted when it has a warship. A sunk escort costs no load; an escort type DCS cannot spawn (a mod ship not installed) is left out. The Ships page and the log say which. Stubbed tests only.
- **Test fix.** The economy restock check took the soonest of every red aircraft order, including older ones that are rightly due sooner (syria_north failed since the continuous economy); it now checks the squadron's new order.
- **Release folder.** `release/Make Release.bat` (`release/make_release.py`) builds `release/RetroCampaign-Converter/` and a zip of it: the converter, runtime, MOOSE, the settings mission, Retribution's game code and data, pydcs in `lib/` (no git needed), `setup.bat`, `convert.bat`, a README and the licences. Nothing from this PC goes in. The build converts one campaign from the new folder as a check; `setup.bat`'s downloads have not been tried on a clean PC.
- **CSAR: downed pilots, paid by what their training cost (owner 2026-11-29: "take the csar portion" of Foothold 6.5.6; "award money on the worth of the pilot training").** Runtime `rc_csar` and `rc_training`, converter templates: **a reconversion brings it** (an older .miz has no pilot template, and CSAR stays off with a warning). **Stubbed tests only, not run in DCS.**
  - **Licence: rebuilt, no Foothold code.** Foothold 6.5.6's CSAR is its own code (about 3,000 lines of `LogisticCommander` in `zoneCommanderv2.lua`, settings in `Foothold Config.lua`); none of its scripts carries a licence or a permission to reuse, so the owner's rule (Foothold and Pretense: ideas only) holds. The same behaviour is built on MOOSE's `CSAR` class (MOOSE is GPL-3.0 and already in every mission), one instance per side, every MOOSE call checked in `Moose_.lua` (CSAR 1.1.39).
  - **What it does (Foothold's design).** A pilot who ejects comes down as a downed-pilot group with an ADF beacon and a MAYDAY to the side's helicopters; MOOSE's F10 > CSAR menu (list, who is on board, flare, smoke, smoke at the nearest drop-off) for every helicopter of the side, dynamic slots included. Coming down within 3 km of an enemy airfield, FOB or FARP: captured at once; within 3 km of an own one: walks home. Pick-up by landing next to the pilot or hovering within 20 m and under 60 m (Foothold's values); drop-off by landing at an own airfield, FOB or FARP (MOOSE's own airbase test, plus our bases, since a FOB is no DCS airbase). At most 10 per side on the map, the oldest goes (Foothold); AI aircrews come down too, half of them (Foothold's 50 %). Not picked up within 2 hours (`csar.timeoutMinutes`): captured. Seats for the Huey, Black Hawk, Mi-8 and Chinook as in the real aircraft. Campaign > **Downed pilots** lists the side's pilots, what each is worth, where, and the time left.
  - **What a pilot is worth.** What the US Air Force spends to train a basic qualified pilot of that aircraft (screening, undergraduate training, IFF, the type's formal training unit, with instructors, fuel, maintenance and the bases' share): RAND RR-2415 (2019), FY2018 dollars brought to 2024 with the CPI-U table of the unit costs. F-22 $13.6M, F-35A $12.7M, F-15C $11.5M, B-2 $12.4M, B-52 $12.1M, B-1 $9.17M, A-10 $7.45M, F-16 $7.02M, F-15E $6.97M, RC-135 (all AEW&C) $6.80M, C-130J $3.09M, KC-135 $1.49M, C-17 $1.37M; trainers and warbirds $2.44M, helicopters $1.5M / $2.0M (estimates: RAND has no helicopter figure), drones nothing. All 260 Retribution aircraft types are mapped to their closest USAF class (`docs/pilot_training_types.csv`); table and sources in [REAL_WORLD_COSTS.md](REAL_WORLD_COSTS.md#pilot-training-csar-rescues), generated by `tools/build_training.py`.
  - **Rewards.** A rescue (a) banks that value at once in the rescuing player's stats (score, like kills; new stat "Pilots rescued"), (b) pays the side's budget that value at the campaign's own price rate, and (c) gives the pilot back to the squadron when it counts pilots (Retribution's pilot limits). The **price rate** is the median, over the campaign's aircraft, of Retribution's price divided by the real-world cost in millions (`rc_costs`): 0.33 budget per real $M on Black Sea, 0.40 on Golan and Syria North. Retribution's money is nominally millions, but its prices are game prices (an F-16C is 22 against $36.2M); at this rate a pilot is the same share of an aircraft as in the real world (an F-16 pilot, $7.02M, about a fifth of an F-16): 2.3 to 2.8 budget, a KC-135 pilot 0.5, an F-22 pilot 4.5 to 5.5. `csar.budgetFactor` scales it. A pilot **captured**, killed on the ground, lost with the rescue helicopter or timed out costs the side the same amount (never below 0) and goes into the downed player's "value lost" (`csar.lossCosts = false` turns that off). A pilot who walks home costs nothing and goes back to the squadron.
  - **Saved over the restart.** Pilots waiting, and those on board a helicopter at the save (put back where they were picked up), come back at the next start, newest first, at most 10 per side, with their timeout clock running on.
  - **AI rescue helicopters for red (owner 2026-11-29: "add the red ai csar helicopters to pick up red pilots"; Foothold's red CSAR flights, our own code).** Up to 2 at a time (`csar.aiRescue`), for a red pilot down 5 minutes (red players get the first chance), not within 5 NM of a blue airfield, FOB or FARP, from the nearest red airfield, FOB or FARP within 40 NM (Foothold's ranges). The type is red's own transport helicopter (its squadrons: Mi-8MT first, then UH-60, UH-1H, CH-47, Mi-24), else a Mi-8MT; it starts in the air over its base, weapons hold, and is not taken from a squadron (as Foothold's). It lands next to the pilot (on the ground within 150 m for 20 s: on board), takes the next red pilot within 10 NM if it has a seat, flies home and lands; there it is removed and its pilots count as rescued: budget and squadron pilot as a player's rescue, no player stats. Shot down: its pilots are lost (the budget pays, as with a player's helicopter) and red sends none for 30 minutes. A red player who gets there first takes the pilot; the helicopter turns to the next one or home. Its base captured: it flies to the nearest red base. After 75 minutes it gives up and its pilots go back on the ground where it is. Flights are not saved; pilots on board come back on the ground where they were picked up. `csar.aiRescue.sides.blue = true` gives blue the same. Campaign > Downed pilots shows the flights. The test campaigns send a Mi-8MT (Golan, Syria North) and a Mi-24P (Black Sea: red has no Mi-8 squadron).
  - Not taken from Foothold: hostile infantry at the pick-up, enemy pilots captured for intel, rank credits, the pilot running to a nearby base. Foothold's helicopter hovers over the pilot and follows the pilot group; ours lands with the DCS Land task. Players' own aircraft belong to no squadron, so a rescued player pilot gives no squadron pilot back.
  - **Not tested in DCS:** everything above. To check in a mission: that MOOSE spawns the pilot from the template at the ejection point (land and sea), the beacon and the F10 > CSAR menu on a dynamic-slot helicopter, the hover pick-up at 20 m / 60 m, the drop-off at an own FOB (our addition to MOOSE's nearest-MASH test) and at an airfield, the half of AI aircrews and the 10-pilot limit, the capture near an enemy base, the messages, and the restore after the 6-hour restart. For the AI rescue helicopters: that the air start and the DCS Land task bring the helicopter down next to the pilot (and how close: the pick-up needs 150 m), that it takes off again on the new route after the pick-up, that it lands at its base (1.5 km) and is removed there, the weapons-hold and evade-fire options, and what DCS does at a FOB with no clear ground.
  - Files: new `runtime/src/rc_csar.lua`, `runtime/src/rc_training.lua` (generated), `tools/build_training.py`, `docs/pilot_training_costs.csv`, `docs/pilot_training_types.csv`; `rc_config` (`csar`), `rc_stats` (`St.rescue`, `St.pilotLost`, "Pilots rescued"), `rc_state` (save field `csar`), `rc_main`, `tools/build_runtime.py`, `tools/build_costs.py` (keeps the training section of REAL_WORLD_COSTS.md), `converter/miz.py` (`place_csar_templates`, checked in `verify_miz`), stubs `CSAR` and helicopter spawns in `runtime/tests/moose_stub.lua`, scenario `csar` (with the AI rescue: launch, pick-up, home, shot down, cooldown).

### Version 0.4 pre-release 3 (in progress): AI that fights by its doctrine

The owner asked for all five steps of the study in [docs/research/ai_intelligence_feasibility.md](research/ai_intelligence_feasibility.md): "our own, using parts of everything", wherever MOOSE does not give Breakwater's level of control. MOOSE gives the take-over of a flight (`FLIGHTGROUP:EngageTarget` pauses its CAP, and cancelling that task resumes it). It has no commit ranges, radar picture, collision-course vectors or maneuvers, so those are our own, partly reused from the owner's Breakwater A2A script. Foothold and Pretense gave ideas only; no code was copied. Runtime only: a refresh brings it.

**Not run in DCS.** Everything here passes the stubbed tests only. These need a DCS run:
- whether a DCS route pushed on top of MOOSE's attack task flies as intended, is popped cleanly, and leaves MOOSE's state consistent;
- whether flights really go back to their CAP;
- whether DCS honours the weapons-hold maneuver legs;
- how the gate and feints feel in a mission;
- the frame-rate cost of the GCI tick (every 10 s, both sides).

**Doctrine tactics** (`rc_personality`: `tactics` and `operations` for each personality).
- Each doctrine now also says how its fighters fight:
  - control, from autonomous (0) to bound to ground control (1);
  - commit and hand-off ranges;
  - maneuver chance and weights;
  - mass commits;
  - staying under own SAM cover;
  - DCS missile attack range and jammer use;
  - how close a SEAD flight must be to its target before it may fire.
- And how it fights a main effort: weights for the operation types, feint chance, reassessment, and the strike gate.
- The values per doctrine:

| Doctrine | Control | Commit | Missile range | Main trait |
|---|---|---|---|---|
| AirLand | 0.2 | 50-70 NM | half way to the no-escape zone | own-radar intercepts, pincers, suppression and isolation first, feints, gate |
| Deep Battle | 0.9 | 35-50 NM | maximum | ground-controlled, the formation commits together, splits; ground push; no reassessment, no gate |
| Pre-emption | 0.3 | 55-75 NM | no-escape zone | long commits, pincers; isolation (runways) first |
| Umbrella | 0.8 | 25-40 NM | maximum | only under own SAM cover; drags and low ambushes; jammers always on; probes and counter-attacks |
| Reconnaissance-Fire | 0.85 | 30-45 NM | maximum | under own SAMs; ground push with fires |

- Retribution's neutral profile keeps both new layers at middle values.
- **DCS options:**
  - `MISSILE_ATTACK` is set per doctrine on every air-to-air flight;
  - `ECM_USING` is set on every combat flight;
  - before this, every air-to-air flight used `TARGET_THREAT_EST`.

**Ground-controlled intercepts** (new `rc_gci`, its own timer, `gci.tickSeconds` 10).
- **Radar picture:** each side sees enemy AI flights and players through:
  - its live ground radars, within their detection range and above the radar horizon, so low flyers hide (a site the IADS has gone dark gives nothing);
  - its airborne AEW&C;
  - for autonomous doctrines only, its CAP flights' own radar (40 NM).
- **Commit:** a CAP flight on station commits on the nearest seen contact inside its commit range, which is drawn per flight with human error.
  - One flight per contact; two against a group of 3 or more; up to 3 for Deep Battle's mass commits.
  - Umbrella and Reconnaissance-Fire commit only where an own SAM covers the intercept point, or within 25 NM of the CAP station.
- **Vectors (ground-controlled doctrines):** a collision-course route every 30 s, pushed on top of MOOSE's attack task. It stops at the hand-off range, or as soon as the flight has the enemy on its own sensors; the route is then popped, and the flight flies MOOSE's attack itself.
- **Maneuvers:** by doctrine chance and weights, flown weapons hold for 30 to 60 s, then a final vector in:
  - drag, a decoy turning cold;
  - beam, to notch the radar;
  - low, a dive to 1,000-3,000 ft;
  - for a pair on one contact, bracket and split.
- **Back to the CAP:** when the target is gone, out of reach (commit range × 1.6) or after 15 min, the engage task is cancelled and MOOSE resumes the CAP. The flight may commit again after 3 min.
- **SEAD:** flights of doctrines with `seadFreeNm` return fire only until they are that close to their target (some go weapons free earlier), then open fire.
- **Log:**
  - `gci: red BARCAP flight ... committed on ... at 45 NM, GCI vector`;
  - `... handed off at 23 NM, fights on its own sensors`;
  - `... back to its CAP: the target is gone`;
  - `... weapons free 44 NM from ...`;
  - every 30 min, a `gci: picture ...` line.

**Operations** (new `rc_ops`, after Foothold's director).
- **Operation types:** each main effort is fought as a series of operations: suppression, isolation, air_assault, ground_push, counterattack or probe.
- **How a type is drawn:** from the doctrine's weights, multiplied by what the target offers:
  - a radar SAM over the target favours suppression;
  - an airfield favours isolation;
  - a strong own front favours a ground push;
  - no road favours an air assault;
  - a base just lost means a counter-attack;

  and multiplied again by what worked before. Learning: a capture counts as a success, a stall as a failure, and a target that lost 15 % of its strength as a partial success. The type's weight is then scaled from 0.75 to 1.35. Records fade with a 6 h half-life and are saved in the commander memory. Recent repeats count against a type.
- **What an operation changes:**
  - its role weights reorder the launches around the target;
  - a ground push fires 30 % more artillery at that front;
  - an operation is judged, and a new type drawn, every 75 min (× the doctrine's hold factor).
- **Gate:** for doctrines with a gate, the strikers near the target wait until a SEAD/DEAD flight is airborne there (while an enemy radar SAM covers it) and a CAP flies near (while enemy fighters are about), for at most 10 min. Log: `holds until its SEAD flies`, then `launches: its SEAD is up (held n s)` or `launches without its SEAD after 600 s`.
- **Feint:** with 4 or more people on the server, by the doctrine's chance, packages at another enemy front base at least 2 links away go first, and the attack waits 3 to 7 min.
- **Reassessment:** every 90 s, for doctrines that reassess. Bad losses at the target, a reinforced target, or the enemy players moving to another front, confirmed twice, move the main effort once to the best other target. Log: `main effort redirected to ...`.
- **Planning log:** the planning line now names the current operation.

**Stuck vehicles** (after Pretense's group monitor, `ground.stuck`).
- A convoy or reinforcement whose lead has not moved 60 m in 8 min is sent again from where it stands, up to 2 times.
- After that, a convoy is recalled (its load goes back) and a reinforcement goes back to its base. Before, a stuck convoy waited out the 3 h timeout.
- Side effect in the stubbed tests: vehicles there never move, so convoys in long stub runs are now recalled as stuck after about 24 min.

**Tests.**
- New stubbed scenarios `gci` and `ops`, described below.
- Changed scenarios:
  - `normal` and `air` count the new GCI timer;
  - the logistics checks are unchanged.
- Stubs:
  - air units in the DCS stub have `inAir` and `getVelocity`;
  - controllers take a pushed route and `popTask`;
  - the MOOSE stub's flight group has the FLIGHTGROUP engage interface.

`gci` checks:
- no commit without a picture; the AEW&C picture; the collision-course vector; the re-vector;
- the hand-off; the way back to the CAP; the rest before the next commit;
- mass commit; one flight per contact for AirLand; the radar horizon;
- the drag maneuver, weapons hold, then the vector in;
- the umbrella refusal; SEAD held and freed;
- the DCS options per doctrine.

`ops` checks:
- an operation per main effort; learning; outcomes; the timeout;
- roles in the launch order; feint timing;
- the gate: hold, release, timeout and scheduling;
- a redirect after two confirmations, once only; ground push artillery.

**From the owner's first DCS run of this build (2026-11-28, local Falcon, about 2 h).** The dcs.log shows no RetroCampaign errors (`errors=0`). The GCI committed, vectored, handed off and sent flights back to their CAP. The only script errors in the log come from MOOSE itself: `GROUP:GetVec3` from MANTIS's hit handler when an early-warning radar group had just died, and `LEGION:onafterAssetDead` with no asset. Both are harmless. The stubbed tests on a fresh Falcon conversion found:
- **Converter: duplicate unit ids.** Retribution numbers map-building targets apart from the other units, so 3 of Falcon's map buildings had the same id as a vehicle or static. The save keys deaths by unit id, so at a restart one of the two deaths was lost: in the stub, a destroyed red command centre came back and the air defence network was linked again. The converter now gives a clashing map building a fresh id (`unique_unit_ids`), and the converter test checks that unit ids are unique. **This needs a new conversion**; a refresh does not fix it.
- The CH mod's BMPT Terminator has a cost (priced as the T-72B3).
- Test fixes (no runtime change):
  - `air`: finds a squadron that was rebuilt after a move (`<name>-<generation>` in MOOSE);
  - `squads`: goes to the base's other front when the new deploy put the squads there;
  - `guards`: gives the dressing cap room, so the test checks the guards and not the cap.
- Falcon still fails the three known scenarios: `cap`, `commander` and `logistics`.

**No more turns: a campaign that runs all the time (owner, 2026-11-28).** The owner asked to "move away from the 6 hour turn and keep that more as mission restart timer ... the campaign should be dynamic at all times, with the commanders intelligently deciding what to buy, where and how to use it at all times". Before that he asked for a balance check "from the supply chains and their timing all the way up to restocking planes and commanders sending them out", one that every player action can influence and that scales with the player count. The review, its measurements and what was built are in [docs/research/balance_review.md](research/balance_review.md). Runtime only: a refresh brings it. Saves from before keep working.

- **The economy clock** (`rc_economy`, `economy` in the config):
  - every 5 min of campaign time: income and fuel/ammo production at Retribution's per-turn rates, per 6 h; strength recovery, pilots, deliveries and repairs as each one is due;
  - every 30 min: battle results and new formations, each step scaled to the time since the last;
  - every 10 min: purchases;
  - every hour: a `balance <side>:` log line, and the commander's free stance pass.

  `turnMinutes` is gone. The 6 h are only the mission restart (`restart.hours`).
- **Purchases decide all the time** (`rc_procurement.tick`):
  1. runway repairs: 4 h, the busiest bases first;
  2. **bought supplies** for a front below 50 %, delivered after 60 min to the base that supplies it, so convoys still carry them and can be cut off;
  3. ground units, where the commander wants them; none for a front below 40 % supply, where they would stand idle. They leave their rear base after 60 min;
  4. the commander's aircraft requests;
  5. **restock**: lost aircraft are bought back a pair at a time, the commander's priorities first. They arrive after 90 min at a base with fuel and a runway, and become MOOSE assets there (`AIRWING:AddAssetToSquadron`);
  6. transports.

  Before this:
  - aircraft were bought only for missions that could not be flown at all, so losses were never replaced and budgets piled up unused;
  - a delivery to a squadron that was already flying never reached MOOSE.
- **The airfield ration** goes only to a side whose campaign has no producer of that resource. A player who destroys a side's last factory no longer gives it more ammo than the factory made.
- **Difficulty and player-count stages** (new `rc_balance`, `balance` in the config; ideas from Foothold's stage tables and presets, no code):
  - **Enemy pressure:** the AI side's attack packages, CAP packages, aircraft in the air and helicopter flights follow the number of active players against it, in 7 steps from an empty server to 16+. 4 to 5 players gives the old fixed caps; the old ramp stopped growing at 5.
  - **Friendly support:** the players' side's own AI steps back as its players join. A lone pilot gets 4 attack packages, a full server 1.
  - **Ground war:** a big group meets a stronger ground war too, with +5 % front reserve per step above the default.
  - **easy / medium / hard** scale the steps, the friendly support, the AI side's income and production, and its delivery, repair and convoy times. While fewer than 2 players are on, the AI side's repairs take longer.
  - **Who counts:** transport aircraft are not counted as players.
  - **PvP:** `playerSide = "both"`.
- **On F10 > Campaign > Status:**
  - the campaign time instead of a turn number;
  - the enemy's income and how much it fell this session;
  - replacement aircraft due on both sides;
  - the AI air caps and the difficulty.

**Tests.** The stubbed suite is reworked for the clock:
- The `economy` scenario was rewritten. It checks:
  - income per hour;
  - vehicles waiting for their delivery time;
  - restock after its delivery time, and not onto a cratered runway;
  - the runway repair;
  - deliveries surviving a restart.
- The `scaling` scenario was rewritten. It checks:
  - the stages;
  - support;
  - transport pilots not counted;
  - the drop delay;
  - hard, easy and PvP;
  - aircraft reaching MOOSE as assets.
- Smaller changes:
  - `logistics` repairs bridges by time, and reads the warehouse right after a sync;
  - `siege` and `momentum` hold the economy clock still;
  - `ground` allows recovery right after a capture;
  - `mobilesam` allows an hour of income;
  - `logistics` accepts a lone front base that feeds itself (Falcon's Incirlik).

**Results:**
- The default campaign passes all 44 scenarios.
- On Falcon only `cap` and `commander` still fail, as before. The `logistics` failure listed since pre 1 is fixed: it was the warehouse read between two syncs.
- **Not run in DCS.** Unverified there:
  - whether bought supplies keep a real front supplied (stub vehicles never move, so stub convoys never arrive);
  - MOOSE taking added assets mid-mission;
  - the stage numbers with real player counts.

**From the owner's map test (2026-11-28).** Runtime only: a refresh brings it.
- **The unlabeled map objects.** Most of them were live units: SAM sites, armour, artillery and missile sites, shown by DCS itself in that map view. Units are never drawn by the campaign. Two were campaign targets with no label:
  - **IADS power plants, comms sites and command posts** (Falcon's CHAMELEON near Antakya) now get a ring and a label like the other strike targets (`PWR`, `COMM`, `C2`). Destroying them darkens or cuts SAMs.
  - **FARP sites** (TERMITE, the "FARP Command Post" near Hatay) stay undrawn, as decided before.
- **SAM and EWR sites face the enemy.** When a site spawns, its units are turned together so that the site's mean heading points at the nearest base the other side holds. Positions stay as laid out. Units the data marks with a fixed heading keep it, and ring layouts with no facing are left alone. Mobile SAMs used to face out of their ring; they now face the enemy too. `faceEnemy` switches it off.
- **Map text is 2 points larger:**
  - site labels 14;
  - base status and intel 13;
  - base names 16.
- **FOBs and motorpools are overrun, not despawned:**
  - One whose own line falls back past it now stays where it is.
  - It is lost only when enemy ground units are within 1.5 km with none of its own side there, when it is left more than 3 km inside enemy ground, or when its base falls.
  - Then its trucks are blown up (`D.explode`, wrecks stay), its dressing goes like any hit site (after 10 min), and a FOB's helicopter pads stop at once.
  - Before this, it was removed silently as soon as the line fell back past it.
  - Config: `ground.emplace.overrunRadius`, `.overrunDepth`, `.overrunPower`.
- **Recent-fighting X marks** take the colour of the side that lost the unit: a blue X for a blue death, a red X for a red one. Each mark goes after a random 10 to 20 minutes (it was 30). Marks are merged only within one side.
- **FARP sites are back on the map, with pads (owner):**
  - Retribution's FARP sites (tents, command post, ammo dump and fuel depots, no helipad) get a ring and a label again (`TERMITE  FARP  9/9`).
  - Each gets 4 single pads beside it, on its rear side away from the enemy and clear of its buildings: FARPs with dynamic spawn, stocked like the FOB pads (`dress.farpSitePads`).
  - The pads belong to the site's owner. They are placed once and saved, and spawn at every start.
  - When the site's base changes hands, they are set up again for the new owner in the same places.
- **Tests:**
  - `dress` checks the FARP site pads (count, owner, dynamic spawn, stock, clear of the buildings) and their hand-over on capture;
  - `normal` checks that SAM sites face the enemy, and counts IADS buildings and FARP sites as drawn sites;
  - `dress` overruns a motorpool: it stays when its line falls back, and is blown up when an enemy unit reaches it;
  - the DCS stub has `trigger.action.explosion`.

### Version 0.4 pre-release 2: a lighter world, a clearer map, players' FARPs (2026-11-28)

Everything since `0.4.0-pre1`. Runtime `0.4.0-pre2`, converter `0.4.0`. Most of it is runtime only, so a refresh brings it. The converter parts (unlimited dynamic FARPs at FOB and FARP bases, the A-G loadout overrides, the default secondary tasks) need a new conversion. In short:
- **Frame rates:**
  - SAM sites spawn by level of detail and wake ahead of fast players;
  - spare vehicles go before the front range shrinks;
  - an artillery cap near players;
  - FOBs and motorpools set up one per tick;
  - 3 save backups instead of 10.
- **F10 map:** one band per front instead of hundreds of segments, plates for targets and FOBs, base status for own bases, threat memory, recent fighting. About half the live marks and a small fraction of the front's mark traffic, in the stubbed runs.
- **Air defence:** mobile SAMs patrol around a home airbase under MANTIS, site guards, repair convoys.
- **Players:** dynamic-spawn FARPs with unlimited fuel and ammo, CTLD for dynamic slots and the C-130J.
- **Air war:** red plans DEAD and escorts now that primary-only squadrons get their task family; better A-G loadouts.
- **Ground:** 4-vehicle convoys in a road column.

**Known issues** (stubbed tests on the Falcon data, failing the same way on 0.4.0-pre1; the default campaign passes all 42 scenarios):
- `commander`: a DEAD package on SIDEWINDER is routed past one live SAM;
- `cap`: no CAP over the threatened LHA-3;
- `logistics`: an airfield warehouse not written from the stock.

None of the pre-release 2 work has run in DCS beyond the short local Falcon run of 2026-11-28 (start-up only).

**Air defence sites at their full reach, lighter for players' frame rates** ([docs/research/sam-culling-fps.md](research/sam-culling-fps.md), owner-approved 2026-11-28). Runtime only: a refresh brings it. **Not run in DCS.**
- **Wake lead** (`cull.leadSeconds` 120). Each player in the air also counts where he will be 120 s ahead (`Unit:getVelocity`, over 30 m/s), for enemy SAM and EWR sites only. A fast jet no longer outruns the one-minute culling check: a site is up about 2 minutes before he reaches its reach.
- **Two levels of detail for SAM and EWR sites** (`cull.lod`):
  - **Core, around a player in the air:** only the groups whose own reach (the data's `threatRange` per group, plus `samMarginNm`) covers him. An S-300 site 80 NM away is its S-300 group, without its point defence.
  - **Full** within `playerRangeNm` of a player, at a front, or pinned: the trucks, the point defence, the dressing kit and the guards come too. Going back to the core waits `lingerSeconds`, beyond the hysteresis radius, as sleeping does.
  - **Trucks.** A site's logistics trucks are now a DCS group of their own, `RC|LOG|<id>|<name>`. The name never contains `RC|SAM|`, the prefix MANTIS takes its groups by. MANTIS knows a site by its group name (`MANTIS:_GetSAMRange`), so a site without its trucks or point defence is the same site to it. A point-defence group that wakes later joins MANTIS's dynamic set on its birth event.
  - **Held-back units stay alive.** The reconcile check and a stray death event leave them alone (`S.partSpawned`), and the live unit counts count only what is in DCS.
  - **Unit counts in the stub data:** SA-11 and S-300 sites go from 9 to 11 units full to 6 to 8 at their core. Trucks are split off at 70 groups on Black Sea, 47 on Syria North and 25 on Golan Heights Lite.
- **Over the unit budget, the extras go first.** When more than `maxLiveUnits` would be live, front air defence sites away from players lose their trucks, kit and guards before the front range shrinks. They come back after the range has grown back to `rangeNm`. Log: `world: over the unit budget: front air defence sites away from players are without their trucks, dressing and guards` and `... have their trucks, dressing and guards again`. The culling summary counts sites at their core and trims.
- **Switches, off by default, to try in DCS:**
  - **`cull.lod.trucksAiOff`:** `Controller:setOnOff(false)` on the truck groups.
  - **`air.airStartNearPlayers`** (`radiusNm` 10): a flight from an airfield with a player within 10 NM starts in the air above it instead of taxiing.
    - MOOSE fixes an asset's takeoff type when the asset is made (`LEGION:onafterNewAsset`) and when it comes back. So the squadron's type (`SQUADRON:SetTakeoffType`) and the type of its assets in stock (`COHORT.assets`, `asset.takeoffType`, read by `WAREHOUSE` at the request and the spawn) are switched together.
    - They are switched back at a later launch with no player near. Log: `air: <squadron> at <base> takes off air (a player is near the airfield; ...)`.
- **Artillery near players** (`ground.artilleryNearPlayers`: within 15 NM, at most 12 rounds a minute). Every shell is a weapon DCS simulates and sends to every client. A fire mission or counter-battery answer whose battery or aim point is that close to a player is skipped once the minute's rounds are used (no shells are spent). Away from players nothing changes.
- **Stubbed tests:**
  - New `lod` scenario: core, full and trimmed sites; held-back trucks surviving a death event and the reconcile check; the wake lead; extras held over the budget, with the range kept; trucks' AI off; air starts near players; the artillery cap.
  - The stub's players can move (`vx`, `vy`), and its controllers have `setOnOff`.
  - Full suite on Black Sea, Syria North and Golan Heights Lite: 125 of 126 passed. The one failure was the new `lod` test on Golan Heights Lite, whose SAMs reach less than a player sees: the test now uses a 5 NM view there, and `lod` passes 3/3.
- **Needs a DCS check:**
  - an SA-11 or S-300 group firing without its trucks, and an S-300 without its point defence;
  - MANTIS picking up a point-defence group that spawns after its main group;
  - the time from a site's wake to the first RWR spike for a fast player;
  - `setOnOff(false)` accepted for a ground group;
  - MOOSE spawning a stocked asset in the air after its `takeoffType` is switched;
  - the frame rate on the server and on clients.

**F10 map, after the first look in DCS (2026-11-28): no plates, one continuous front.** Runtime only. The owner's screenshots showed that DCS text keeps its screen size while shapes scale with the map. A 1.2 km plate swamped the map at city zoom, and no plate size works at every zoom.
- **Strike targets:**
  - Plates are off (`draw.plates = false`).
  - The site code is now in a short label: `BASILISK  FUEL  8/8`, `... destroyed`, and `HIT` while under attack.
  - Ring and building boxes are unchanged.
- **FOBs and motorpools:** a small owner-coloured ring (`emplacementRadius`) with a `FOB` / `MP` label. The own-side `FARP pad` label stays.
- **Front line:** the new default style is `"edges"` (`rc_frontline` `F.edges`).
  - It draws the border between the sides: half-way between the facing line groups, and between the bases elsewhere.
  - The border is one smooth line that runs on from one front to the next. Syria North's and Falcon's two fronts now draw as one line.
  - It is shown as a blue edge and a red edge, parallel and `edgeGap` (3 km) apart.
  - Each edge is one freeform: a thin outline ribbon (`edgeWidth`). Usually that is 2 marks in all, plus attack arrows.
  - It is drawn only within `edgeReach` of both sides.
  - The per-front unit lines are still computed, for CAP tracks, arrows and tests.
  - Measured in the stub (front marks, then front adds per day): Golan 4 and 112, Syria North 5 and 210, Falcon 4 and 116.
- **Tests:**
  - Short labels; no plates when they are off.
  - Edges drawn as polygons, at most 12 marks.
  - Each front's units sit on their own side's edge.
  - A straight border between two rows of points lands at ±`edgeGap`/2.
  - The ribbon shape.
  - `RC_DUMP_FRONT=1` prints the geometry.
- **Needs a DCS check:**
  - the thin ribbon reads as one line at theatre zoom and as two close lines when zoomed in;
  - a 140-point freeform draws completely.
- **Not looked into:** DCS's own name labels on the dressing statics ("M92 Sandbag 13"). These are spawned with `hidden = false` in `rc_dress.lua`.

**F10 map: more on it, a fraction of the marks** ([docs/research/map_drawing_overhaul.md](research/map_drawing_overhaul.md), owner-approved 2026-11-28). Runtime only: a refresh brings it. **Not run in DCS.** Run [map_drawing_dcs_test.lua](research/map_drawing_dcs_test.lua) first: it checks freeform fill, zero-area shapes, text anchor and scale, and setter sync.
- **Measured in the stub, 24 h of the `normal` world:**

  | | Golan, before | Golan, after | Syria North, before | Syria North, after |
  |---|---|---|---|---|
  | Live marks | 416 | 234 | 876 | 471 |
  | Front marks added per day | 2,800 | 21 | 9,600 | 70 |
  | In-place text updates per day | 0 | about 350 | 0 | about 950 |

- **Front line** (`rc_frontline`):
  - **F1:** each front is ONE outline band (blue edge out, red edge back) instead of up to 330 line segments. `draw.front.style` is `"band"` (default), `"quads"` (a filled strip of convex quads) or `"lines"` (the old look). `bandFill` stays off until DCS shows concave fills are right.
  - **F2:** the front is redrawn only when a point moved more than `redrawMove` (1.5 km), or after a capture or collapse.
  - **F3:** an attack arrow per front for the attacking side only (`arrowToAll`, head at its start point per Hoggit).
  - **F4:** FLOT ticks are optional (`ticks`, off).
- **Strike targets:**
  - **S1:** plates are a square plus a text code (`FUEL`, `AMMO`, `FAC`...) and a leader line: 3 marks instead of 4 to 8.
  - **S2:** a site hit or losing a building reads `UNDER ATTACK` for 10 min.
  - **S3:** a status change recolours the ring and plate in place.
- **Bases:**
  - **B1:** each side's own bases get a status line only that side sees: supply %, fuel and ammo in 5-step values, runway. It changes at most every 10 min.
  - **B2:** contested bases show `CONTESTED n+ min` in 5-minute steps. A fresh capture shows a dashed ring and `CAPTURED by <side>` for 30 min.
  - **B3:** flashing contested bases are behind `draw.flash`, off.
- **FOBs and motorpools:**
  - **E1:** plates in the owner's colour, `FOB` / `MP`, 2 marks instead of a 3-to-6-stroke pictogram.
  - **E2:** a `FARP pad` label at forward FOBs for the own side.
- **Intel:**
  - **T1:** an enemy SAM that fires (`S_EVENT_SHOT`, campaign SAM sites and `RC|M|` mobile SAMs) leaves a dashed ring of its range and `<type> - fired n min ago` for the side it fired at. It lasts 45 min, at most 15 per side, and moves when a mobile site fires from elsewhere.
  - **X1:** an `X` for everyone where ground units died in the last 30 min. Deaths within 2 km share one mark; at most 12.
  - **X2:** `MAIN EFFORT: capture <base>` for each side's own commander focus.
- **Routes:**
  - **R1:** one closed freeform per route, behind `draw.routeShapes` (off until checked in DCS).
  - **R2:** a restyle that keeps the line type recolours the segments in place.
- **How updates happen:**
  - **U1:** `setMarkupText` / `Color` / `ColorFill` / `PositionStart` are used where only those change. `draw.setters = false` falls back to remove and redraw.
  - **U3:** `draw.budgets` sets a mark budget per part (front, targets, bases, routes, emplacements, texts, intel), and `RC.draw.markCounts()` reports the counts.
  - **U4:** who sees what is listed at the top of `rc_draw.lua`.
  - **U2** (spreading big redraws) is no longer needed: no single redraw now adds more than a handful of marks.
- **Tests:** the stub gained `arrowToAll` and the four setters. The `normal` scenario checks:
  - ring, label and plate size per site, and the parts adding up;
  - own-coalition status lines;
  - band and arrow marks, and front churn ≤ 1,500 a day;
  - SAM memory (blue only, expires) and fighting-mark merging.

**From the owner's 2026-11-28 local Falcon run (dcs.log).** Runtime only: a refresh brings it.
- **At most one new FOB or motorpool per ground tick, campaign-wide** (`ground.emplace.perTick` = 1, `G.emplaceBudget`). At 08:08:53 and again at 08:09:23, one tick set up four FOBs, then four motorpools, each with several groups and its dressing. DCS logged `ModelTimeQuantizer: ANTIFREEZE ENABLED` within a second each time. Now they come up one per tick, about two minutes for four.
- **3 rotated save backups instead of 10** (`persistence.backups` = 3, owner). `P.rotateBackups` also deletes older copies, `.4` to `.20`, so the files a server kept from before are cleaned up at its next backup.
- The log showed no script errors. Persistence was off only because the local DCS has the stock sanitised `MissionScripting.lua`, as expected; the server saves.

**CTLD for dynamic-spawn slots (owner, 2026-11-27; from the 414CARGOCSAR example).** Runtime only: a refresh brings it.
- **CTLD's pilots are every helicopter and plane group of the side** (`SetOwnSetPilotGroups` with a `SET_GROUP` filtered by coalition and category). Dynamic-spawn groups join it at birth. Before, no player got the CTLD menu: `CTLD:onafterStart` uses the name-prefix filter whenever `enableFixedWing` is on, and the prefix was "RC CTLD pilot". CTLD still gives menus only to helicopters and its `FixedWingTypes` (C-130J-30, Hercules, Bronco, Mosquito).
- **C-130J cargo system** (`ctld.c130LoadAndUnload`, `c130AutoBuild`): MOOSE's `UseC130LoadAndUnload` and `UseC130DynamicCargoAutoBuild`, as in the example.

**FARPs for players (owner, 2026-11-26).**
- **Converter: FOB and FARP control points are dynamic-spawn FARPs with unlimited fuel and munitions** (`MizWriter._unit_warehouse(farp=True)`, `_dynamic_spawn`). Every FARP group's warehouse has `dynamicSpawn`, `allowHotStart`, `dynamicCargo`, `unlimitedFuel`, `unlimitedMunitions` and `unlimitedAircrafts`. Before, only the first pad group was dynamic, and its fuel was limited. The pad units carry `dynamicSpawn`/`allowHotStart` too, as the Mission Editor and MOOSE's `SPAWNSTATIC:InitFARP` write them. The mission check fails a conversion whose FARP warehouses are not all dynamic and unlimited. Needs a new conversion.
- **Runtime: front-line FOB pads are dynamic-spawn FARPs** (`Dr.spawnFarp`). They are added as a static group (`coalition.addGroup(country, -1, ...)` with `dynamicSpawn`/`allowHotStart`), as MOOSE spawns FARPs. A plain static is the fallback.
  - A script cannot make a warehouse unlimited, so `Dr.stockFarp` fills each pad with `dress.farpStock`: 500 t of each liquid and 10,000 of every weapon item in MOOSE's `ENUMS.Storage.weapons`. That is far more than a mission uses.
  - The script never meters FARP stock: the jet fuel sync stays on airfields.
  - A refresh brings this part.

**From the owner's 2026-11-26 Falcon run (dcs (2).log).** Runtime only: a refresh brings it.
- **Convoys stand in a column on their road** (`spawnGroup`, kinds convoy and repair). They spawned abreast, 45–70 m apart across the road. Red's convoy NAUTILUS (Minakh) -> Hatay started at a road point next to the supply site, its outer trucks among the site's buildings, and did not get going. Now the leader stands in front and the others follow 18–26 m apart on the route.
- **Convoys are 4 vehicles again** (`ground.minConvoyTrucks` = `maxConvoyTrucks` = 4; repair convoys too). The escort chance is unchanged.
- **Mobile SAM sites drive around a home airbase** (`rc_mobilesam`, reworked):
  - **Home base:** the side's airbase nearest a front. A second site takes the airbase nearest another front if there is one. With no active front, the base nearest the enemy is used.
  - **Driving:** a site keeps driving within 20 NM (`radius`) of its base. At `needChance` it drives to where the commander's air-defence cover is weakest (`X.needs`), otherwise to a random point. It never goes within `frontStandoff` of a front line or onto enemy ground, and pauses 1–4 min at each point.
  - **Stopping:** each site joins its side's MANTIS, which keeps the radar off until enemy aircraft are in its engagement zone. While MANTIS has the radar on, the site halts. It drives on 2 min after MANTIS lets go. A side without MANTIS uses an enemy-aircraft range check instead.
  - **Getting stuck:** a site that has not moved 50 m in 5 min gets a new destination.
  - **Restart:** a site comes back where it was saved, or near its new home if its base changed. It no longer jumps to a new place at each start.
  - Log: `mobile SAM: <side> site N (...) based at <base>, drives within 20 NM of it (radar run by MANTIS)` and `... stops to fight (MANTIS)`.

**From the owner's 19:06 Dust To Dust run.** Runtime only: a refresh brings it.
- **MOOSE targets are stopped when a mission is purged** (`A.stopTarget`). Each AUFTRAG makes a MOOSE `TARGET`, which runs a status timer every 30 s and handles the Dead, UnitLost and RemoveUnit events until it is stopped, and nothing stopped it. The new handler count showed `TARGET` objects growing from 13 to 35 in 50 minutes, and MOOSE schedulers from 107 to 129. A purged mission's target now gets `TARGET:Stop` (its status loop only goes on while alive) and `UnHandleEvent` for those three events.
- **The halfway start of a new front only for the stronger side** (`G.placeNewFronts`, now after the garrison has moved in). Red took FOB Tang-e Dalan back with a 6-man air assault and no line vehicles, and the halfway start threw blue's line, 23 line vehicles strong, 27 km back toward FOB Anguran. A new front now starts halfway only when the captured base holds more line vehicles than the enemy base. Otherwise it stays near the captured base, where Retribution puts it. Log: `ground: the new front X - Y starts near X (0 line vehicles there against 23 at Y)`.
- **"Its time window ended"** instead of "by MOOSE" when MOOSE cancels a mission past its stop time (time on station, duration; `AUFTRAG:IsReadyToCancel`).
- **CTLD (owner: "players will reinforce fobs that are captured with ctld"):**
  - Crates can be built in load zones (held airfields and FOBs; `nobuildinloadzones` false). Crates could already be dropped anywhere.
  - Groups players put down within `ctld.saveRadiusNm` (10 NM) of a FOB or FARP their side holds (a base, or one of its own forward FOBs) are saved with the campaign. At the next start they go back in place as ground groups of their side and count for captures again (`C.snapshot`, `C.restore`; log `ctld: N player groups put back near their FOBs`). Groups farther away, or whose side no longer holds a FOB near them, are not.
  - Not done: MOOSE CTLD does not know a group that was put back, so it cannot be packed up again.

Stubbed tests: `newfront` (a weak capture keeps its new front near the base, a strong one moves it out), `flightlog` (the target stop, the time-window reason), new `ctldsave` (the group near a FOB comes back after a restart, the far one does not, in all three campaigns). Full suite 114/114. Not run in DCS.

**From the owner's server run of "The Falcon went over the mountain" (2026-11-25).**
- **Air defence at guarded sites** (new `rc_guards`; config `guards`). The unlabeled sandbags, gates, generators and containers on the map are RetroCampaign's site dressing (rc_dress kits). Each dressed objective with a gate (depots, factories, power, command posts, derricks) has a 35 % chance of an air defence group, each forward motorpool 50 % and each FOB supply point 60 %. The group comes from the owner's faction: two MANPADS (weight 0.5), one AAA vehicle (0.25) or one SHORAD vehicle such as a Tor, Pantsir, Avenger or Strela-10 (0.25). A tier the faction lacks falls to the next one down. The roll is saved per site, the dead stay dead, guards sleep and wake with their objective, a capture rolls again for the new owner, and at most 40 groups are live. They are real units of the side but not campaign objectives. Log: `guards: N sites rolled, N armed (...)`.
- **Logistics helicopters land beside airfields, not on runways** (`A.heliLandingPoint`). A supply or troop lift to an airfield used to aim at the base centre, which is usually the runway. Its landing point now moves to open land at least `runwayClear` (150 m) beyond each runway's edge (`Airbase:getRunways`), with no runway or taxiway surface within 60 m, searched out to 900 m.
- **Logistics helicopters despawn after the drop** (`A.despawnAirlift`; `airlift.despawnHelicopters`). Once landed (or 240 s after arriving) a helicopter leaves DCS where it is and its airframe goes back to its squadron (MOOSE `OPSGROUP:ReturnToLegion`), instead of flying home. Log: `air: <side> airlift helicopter to X despawned after its drop`.
- **Hunters are quieter and rarer**. The hunted player is no longer told (`hunter.notify = false`); a hunt now needs 15 ground or 6 air kills in one life (was 8 and 4), and each further kill has a 10 % chance (was 25 %).
- **Better air-to-ground loadouts** (converter, new `converter/payload_overrides.py`; needs a new conversion). A review of the aircraft in Modern NATO Stock and Modern Russia Stock found these, now set to payloads the aircraft already has:
  - F/A-18C: SEAD had TALD decoys only; it now carries 4 HARMs.
  - B-52H: CAS and armed recon flew clean; they now carry CBU-105 SFW.
  - Tornado IDS: Strike had nothing; it now carries 2 GBU-16. DEAD used Mk-82s; it now carries 2 HARMs.
  - Su-30: CAS, BAI and armed recon used unguided S-25 rockets and RBK-500; they now carry 4 Kh-29T. DEAD now carries 4 Kh-31P. OCA/aircraft carries RBK-500 cluster bombs.
  - Su-25T: DEAD used ATGMs and rockets; it now carries anti-radiation missiles.
  - Pass 2, counting each task's air-to-ground munitions (owner: "some F-15E with only 2 JSOWs"):
    - F-15E (AI): DEAD had 2 JSOWs and Strike 2 JDAMs; both now carry 4 GBU-31 JDAMs and 2 JSOWs.
    - F-15E Suite 4+: CAS, BAI and armed recon dropped GBU-38 or 2000 lb JDAMs on vehicles; they now carry 9 GBU-12 laser bombs, which hit moving targets. OCA/aircraft carries 6 CBU-87.
    - A-10C: Strike had 2 JDAMs, now 6 (2 GBU-31, 4 GBU-38). Runway attack had 2 penetrators, now 6 Mk-84.
    - F-16C: DEAD had 2 Mavericks, now 4. OCA/aircraft dropped 2 penetrator JDAMs on parked aircraft; it now carries 4 CBU-103.
    - F/A-18C: Strike had 2 JDAMs, now 4. OCA/aircraft used Mavericks; it now carries 4 GBU-38 and 4 GBU-12.
    - Tornado IDS: DEAD now carries 4 HARMs (was 2 in pass 1).
    - Su-34: DEAD used TV-guided Kh-29T (about 10 km) on SAM sites; it now carries 4 Kh-31P anti-radiation missiles.
    - Left as they are: 2 heavy guided bombs on Strike (F-16 2 GBU-31, Su-24M, Su-30, Su-34 2 KAB-1500), rockets on MiG-29 and Su-33 CAS (no guided option fits those factions), and helicopters.

**From the owner's next server run (2026-11-25, screenshot of guards as Leo-2s inside the hangars).**
- **Site guards fixed** (`rc_guards`, roll version 2). Guards were spawned under Retribution's display name ("SA-15 Tor") instead of the DCS type ("Tor 9A331"); DCS put a Leo-2 in their place for both sides. They now spawn as the DCS type. They stand outside the site, beyond everything it holds (dressing, live trucks, the target's own statics and vehicles), at least 22 m from any of it and from map buildings (`world.searchObjects`). Rolls saved before the fix are made again. Both factions checked: Modern NATO Stock has Stinger MANPADS, Gepard and C-RAM (AAA), Avenger and Linebacker (SHORAD); Modern Russia Stock has Igla MANPADS, Shilka and ZU-23 (AAA), Tor, Tor M2, Pantsir, Tunguska, Osa and Strela-10 (SHORAD).
- **Dressing follows the culling** (`Dr.wakeKit`, `Dr.sleepKit`). A target's kit spawns while the target is live and leaves when it sleeps, so the 700-object budget sits near the fronts and the players. At the start the kits of live targets spawn nearest first (`RC.world.anchors`). A kit that would go over the cap takes the place of the live kit farthest from the action. Motorpools, FOBs and checkpoints are unchanged (they are at the fronts already).
- **Hit dressing pays and goes**. A dressing object a player destroys is worth `dress.rewardValue` ($50,000, stats money like any kill). The first enemy hit or loss starts the site's timer, and `dress.razeSeconds` (10 min) later the whole site, guards included, is removed for good (`fit.razed`, saved). A site whose timer was running at a restart is gone at the next start. Friendly fire starts nothing; FOB helipads are never removed.
- **Bigger convoys** (`ground.minConvoyTrucks` 5, `maxConvoyTrucks` 10; were 2 and 4). `convoyEscortChance` (15 %) of convoys take one AAA or SHORAD vehicle of the faction in the middle of the column; it is kept when a convoy is resumed after a restart.
- **Repair convoys to damaged SAM sites** (`defense.repair.byConvoy`). A damaged air-defence site with more than 40 % of its vehicles alive gets a convoy of 5-10 trucks from its base, which takes `supplyTons` (30 t) from the base's stock. On arrival the dead vehicles come back and the convoy drives home. If the site is lost on the way, the convoy turns back and returns the supplies. Sites at or below 40 % are not repaired. At most 2 repair convoys per side. Repairs are instant only when convoys are off. Repair convoys are not kept over a restart.
- **Mobile front-line SAM sites** (new `rc_mobilesam`, config `mobileSam`). Each side keeps 1 site, or 2 with two or more active fronts. Each site is 2 SHORAD systems and one AAA vehicle of its faction. At every mission start the commander moves each site to where its air-defence cover is weakest (`X.needs`: an uncovered front first, its main effort and defensive priority ahead of others), at least 3 km from its last position and 15 km from the other site. The dead stay dead; a wiped-out site is replaced at a start for 60 of the side's budget.
- **Default secondary tasks** (converter, new `converter/squadron_defaults.py`; `--no-default-secondary` turns it off; needs a new conversion). Owner: "why isn't red sending strikes and SEAD?" In "The Falcon went over the mountain" only 2 squadrons have a `secondary` in the campaign file. Retribution then lets a squadron fly its primary task alone, so red had no squadron for DEAD, escort or SEAD escort. No DEAD package could form, and every strike that needed an escort was scrubbed: red flew AEW&C, tankers, CAP and late CAS only, while blue planned DEAD every pass. Now a squadron with its primary task alone gets that task's family, as the campaign's own alias would give it: an air-to-ground primary gets "air-to-ground" (air assault excluded), an air-to-air primary gets "air-to-air". AEW&C, tankers and transports keep their one task, and only tasks the aircraft can fly are added. Checked by generating the Falcon campaign in memory: the red Su-34 and Su-24M now fly DEAD and SEAD escort, the MiG-29S and Su-30 escort, the Su-25 and the strike MiG-29S BAI and Strike; 12 blue squadrons were widened the same way. Converter test `test_squadron_defaults` (5/5 converter tests).
- **Mobile medium-range SAM sites** (owner: "things like the SA-6 and SA-11"). A new mobile site is, at `mobileSam.mediumChance` (40 %), built from one of the faction's MERAD presets whose launchers, radars and command post all drive (`mediumTypes`: SA-6 Kub, SA-11/SA-17 Buk, Buk-M3, IRIS-T SLM, HQ-16, Roland; not NASAMS, which does not move in DCS). It has one of each radar and command post, 3 launchers on a 160 m ring, and one SHORAD vehicle as close-in cover. Modern Russia Stock gets SA-11 sites, and Modern NATO Stock IRIS-T SLM sites. Stubbed test `mobilesam` (with the chance at 1): every site of a side that has such a preset is medium-range, with the preset's launchers and radars. Full suite 123/123. Not run in DCS.

Stubbed tests: `guards` (DCS types, 21 m clear of the site's objects, old rolls made again, guards back after a wake), `dress` (a loss starts the timer and is worth money, friendly fire does nothing, an enemy hit removes the site after its timer and it does not come back on wake or after a restart), `capture` (the repair comes by a 5-10 truck convoy, the site is mended on arrival, the convoy goes home, and turns back from a site that is lost), new `mobilesam` (sites per side, DCS types, SHORAD in each, moved at least 3 km at a restart, the dead stay dead, a wiped-out site is replaced and paid for, the convoy escort is one AD vehicle in the middle). Full suite 123/123 on Black Sea, Golan Heights Lite and Syria North; converter tests 4/4. None of it has run in DCS.

Stubbed tests (earlier in this section): new `guards` (rolls from the owner's faction and tier, a dead guard stays dead through sleep, wake and a restart, a capture rolls again, motorpools and FOBs roll), new `helilift` (landing point clear of a runway, untouched away from airfields; despawn after landing or timeout, then the mission is cancelled once), `commander` (the hunted player is not told). Full suite 120/120 on Black Sea, Golan Heights Lite and Syria North; converter tests 4/4; the payload overrides were checked through the converter's own aircraft export. None of this has run in DCS.

### Version 0.4 pre-release 1: fronts that move, supply that arrives, a server that runs overnight (2026-11-24)

Everything since the `0.3.0-pre2` build, much of it from the owner's DCS runs (Syria North, Aleppo Insurgency, Noisy Cricket, Dust To Dust). Runtime `0.4.0-pre1`, converter `0.4.0`. In short:
- **Commanders:** Foothold, Pretense and AIEN ideas; CAP on demand (no CAP rush at the start); the last Retribution planner tasks; real escorts; stances that count only line vehicles.
- **Ground war:**
  - a line on every front, a front drawing that follows the units, interception, contested (purple) bases;
  - a siege rule, so a front no longer freezes in front of a base;
  - new fronts start halfway after a capture;
  - a retreat stops at the own base.
- **Logistics:** convoys only on the short legs (the rear simulated); convoys kept over a restart; bought vehicles flown in on long drives; no convoy loading on an airfield.
- **Captures:** buildings and FOB pads handed over in DCS; the old airwing stopped.
- **Air:** FOB pads merged into one FARP per base, with hot starts and 2-helicopter flights; a pad safety net that no longer recalls flights in the air; long-range missiles used sparingly; a log line for why a flight ends or turns back.
- **Server:** lag fixes (wreck clean-up, spawn budget, 5-minute autosave, MOOSE queues purged); the 6-hour reset reloads the mission itself.
- **Converter:**
  - the owner's mission settings from `syria.miz`, with halved winds and no turbulence;
  - fewer fronts in campaigns without routes;
  - faction lists in `convert.bat`;
  - `tools\refresh_runtime.py` also merges the FOB pads of older missions.

Clean-up for this release: old conversions in `out\` removed (kept: `black_sea`, `golan_heights_lite`, `syria_north` for the tests, and `mozdok_to_maykop`), Python caches removed, the test guide renamed `docs/GUIDE-0.4-pre.md`, a debug trace taken out of the stubbed `siege` test. Full stubbed suite 111/111 on Black Sea, Golan Heights Lite and Syria North; converter tests 4/4.

**The pad safety net no longer recalls flights in the air; FOB helicopters start on their pads (owner, Dust To Dust).** Runtime only: a refresh brings it.
- **Why the Mi-24s turned back:** the new flight log showed it. The pair (Dodge31, RCSQ028_AID-84) was a red air-assault lift from FOB Fars Border to FOB Tang-e Dalan, not CAS. Five minutes after launch the pad safety net cancelled it (`mission cancelled: no free spot on its pad`, then `turns back to RC|PAD|7|1`). The net asks MOOSE whether a mission is still queued or requested for its airwing, and MOOSE can still say "requested" for a flight that is already in the air. `A.checkPad` now leaves alone any mission whose flight has spawned (its group names, or `AUFTRAG:GetOpsGroups`).
- **FOB helicopters start on their pads, engines running** (`air.fobTakeoff` `"hot"`, was `"air"`). The air start was only needed while every pad was its own one-spot heliport; the pads of a FOB are one FARP now. A pad MOOSE finds full still falls under the safety net.
- **Flight log lines:** an airlift names its side and squadron (it read `?` before), and a turn-back names the base instead of the pad (`turns back to FOB Fars Border`, not `RC|PAD|7|1`).
- **Seen working in DCS** (the 18:52 run): `commander red: FOB Fars Border front toward FOB Tang-e Dalan: stance DEFENSIVE (was BREAKTHROUGH): no line vehicles`; `2 convoys back on the road where they were at the last save`; no duplicate capability warnings; the 2-helicopter flight spawned on the merged FARP.

Stubbed test `flightlog` extended (a spawned flight is not recalled, one that never left the pad is; FOB takeoff is hot). Full suite 111/111. Not run in DCS: hot starts on the merged FARPs.

**Why a flight ends or turns back is logged; a base with no line vehicles drops an attacking stance (owner: "why did these helicopters turn around half way to the frontline").** Runtime only: a refresh brings it. A red Mi-24P CAS pair from FOB Fars Border turned back halfway, and the log could not say why: MOOSE logs nothing at our level, and the runtime did not log when a flight ends.
- **Flight log** (`A.watchFlight`, `air.logFlightEnds`). Each flight group of ours gets MOOSE user hooks (FSM `OnAfterFuelLow`, `OnAfterOutOfAmmo`, `OnAfterMissionCancel`, `OnAfterMissionDone`, `OnAfterRTB`; MOOSE itself leaves them free on a FLIGHTGROUP). One line each, with side, task, target, callsign, group, squadron and base, and the minutes since launch. Example: `air: red CAS -> FOB Fars Border/FOB Tang-e Dalan (Dodge31, RCSQ028_AID-84, Squadron 028 from FOB Fars Border) turns back to FOB Fars Border: mission cancelled (by MOOSE) (14 min after launch)`.
- **Our own cancels give their reason:**
  - the target is gone (also logged as `air: X recalled: the target is gone`);
  - the package timed out (also logged);
  - no free spot on its pad;
  - an escort holding at the ingress point;
  - its base was captured.

  A cancel by MOOSE itself reads `by MOOSE`. A turn back with no known reason reads `no reason given by MOOSE`.
- **Stance:** an attacking stance at a base with no line vehicles left drops to DEFENSIVE at once (`C.dropEmptyStances`, at every stance pass). FOB Fars Border kept BREAKTHROUGH with only guns and air defence: the stance planner proposes nothing for such a base, so it never changed. Log: `commander red: FOB Fars Border front toward FOB Tang-e Dalan: stance DEFENSIVE (was BREAKTHROUGH): no line vehicles`.

Stubbed test `flightlog` (cancel and turn-back lines with the reason, the fuel reason, the stance drop). Full suite 111/111. Not run in DCS.

**FOB helipads are one FARP per base (owner: "merge them into one group so that heli groups can spawn").** Each FOB pad was its own static group, so in DCS each was its own heliport with one spot, and MOOSE refused any helicopter flight of 2 (the safety net then cancelled it, or the flight was cut to 1). In DCS the pads of one static group are one FARP with a spot per pad, named after its first pad.
- **Converter** (`MizWriter.place_helipads`): one static group per FOB and pad type, named after its first pad, which also holds the warehouse. Golan Heights Lite (one conversion into the scratchpad): blue FOB 12 pads, red FOB 10 pads, each one group. The converter's own check counts pad groups (`helipadGroups`). Converter tests 4/4.
- **Refresh** (`tools/refresh_runtime.py` `merge_pads`): a mission converted before this has its pad groups `RC|PAD|<base>|<n>` folded into one group per base and pad type, so a running campaign gets it without a new world. Dust To Dust dry run: 152 pad groups became 19 FARPs of 8 pads. Everything else in the mission table is unchanged, compared table by table, all 176 static objects with the same positions. A second run changes nothing. The mission file is written back with pydcs's Lua writer (same content, different layout).
- **Runtime:** unchanged. It already takes, of a FOB's pads, the one MOOSE knows as an airbase with the most spots (`AIRBASE:FindByName`, `GetParkingSpotsNumber`), and caps a FOB squadron's flight size at that pad's spots, now 8 instead of 1. Setting the owner at a capture and at mission start works on the FARP; the other pads are its parts, not airbases of their own.

Not run in DCS: whether DCS gives the merged group 8 helicopter spots, and whether MOOSE spawns a 2-ship there.

**Bought vehicles reach the front: flown in on long drives, convoys kept over a restart, stances count line vehicles (owner, Dust To Dust: "no reds spawning or pressing the frontline").** Runtime only: a refresh brings it. Red at FOB Fars Border had only artillery and air defence (2S1, M109, BM-21, Shilka, Sparka), so it had no line groups and nothing to siege with. Its 25 bought line vehicles (M60, BMP, BTR-80, M113) rode an 83-minute convoy from FOB Bikuyeh that started over at every mission start. Its commander still counted the guns as "24 deployable" and chose BREAKTHROUGH.
- **Long drives of bought vehicles are flown** (`G.flyVehicles`, owner: "alleviated by helicopters or cargo planes if the front is near an airfield"). A drive longer than `logistics.maxConvoySeconds` (60 min) gets a flight instead, if a transport is free; otherwise the convoy drives as before. Settings are in `logistics.vehicleAirlift`.
  - **Helicopter:** carries up to `heliTons` (12 t: one APC, IFV, ATGM carrier or recon vehicle, never a tank) to the base itself.
  - **Cargo plane:** carries up to `planeTons` (40 t), or one tank, to an own airfield within `airfieldKm` (40 km) of the base; the last leg is not driven. Without such an airfield only helicopters fly.
  - **Weights by class:** TANK 45, IFV 14, APC 12, ATGM 10, RECON 8 t.
  - The vehicles stay on order until the flight arrives; a lost flight loses only itself. Log: `logistics: 1 BTR-80 flown in to FOB Fars Border instead of a 83 min drive`. Vehicle flights count as supply flights (their own limit).
- **Convoys are saved and resumed** (`G.convoySnapshot`, `G.resumeConvoys`). Every save writes each convoy on the road, and each one still waiting to start, with its trucks, load, cargo and the road it has left. The next mission start puts it back where it was. The campaign clock does not run between sessions, so nothing is delivered for the time the server was down. Log: `ground: N convoys back on the road where they were at the last save`. Convoys sent before this version are not in old saves.
- **Stances count line vehicles only** (`T.lineDeployable`: tanks, IFVs, APCs, ATGM carriers, recon; artillery and air defence left out). A base with no line vehicles no longer takes an attacking stance. The front log line shows both (`24 deployable, 0 line`).

Stubbed tests: new `vehicles` (loads per aircraft, the plane only with an airfield near, delivery on arrival, line-only counts) and `convoysave` (convoys on the road resumed after a restart, in all three campaigns); `doctrine` updated. Full suite 108/108. Not run in DCS.

**After a capture the front no longer jumps back, and a retreat stops at the own base (owner, Dust To Dust: "the frontline is going the wrong way").** Runtime only: a refresh brings it.
- **New fronts start halfway.** A captured base starts at the minimum strength, so its next front was placed at the minimum distance from it (5 km), as Retribution does. After blue took FOB Tang-e Dalan, the line with FOB Fars Border sat at blue's doorstep, behind where the fighting had been. Now each new front of a captured base starts `capture.newFrontShare` (0.5) of the road out from it, by a saved shift of the line (`G.placeNewFronts`; log `ground: the new front X - Y starts N km out from X`). The base's strength is unchanged, so the fight moves the line from there. Only at a capture: the Tang-e Dalan front in the current Dust To Dust save stays where it is.
- **A retreat stops in front of the own base.** A group on RETREAT fell back `retreatDistance` (4 km) behind its place in the line, which took blue's line from 4 km in front of Tang-e Dalan through the base and on toward the rear. It now stops `ground.retreatHold` (1.5 km) in front of its base, toward the enemy, and defends it (`G.retreatPoint`).
- **Correction to the ORBIT fix above:** the capability list holds MOOSE's values (`"Orbit"`), not the key `"ORBIT"`, so the first version still logged the 19 duplicate warnings in DCS (17:26 run). It now compares with `AUFTRAG.Type.ORBIT`, and the stub checks the real value.

Stubbed test `newfront` (a capture's new front starts halfway: Golan 34 km, Syria North 14 km, Black Sea 48 km out; a retreat of tanks, IFVs and ATGMs stops in front of the base). Full suite 102/102. Not run in DCS.

**Fixes from the overnight run (owner approved fixes 2 to 6 of `docs/research/overnight-2026-11-24.md`).** Runtime only: a refresh or a new conversion brings them.
- **Siege: a front no longer freezes in front of a base.** After blue took FOB Tang-e Dalan its base had strength 0, so the new front was set 5 km from it. Red, on BREAKTHROUGH with 25 vehicles against 10, crept to the edge within minutes and stood there for 3.5 campaign hours. Creeping never goes closer than 3.5 km to the enemy base, blue's line sat back on RETREAT out of reach, nothing died (no momentum), and a breakthrough needs the enemy line gone or a 3:1 lead with momentum. Now (`G.siegeDue`) a side with an attacking stance whose line is stuck assaults the base with the push (`ground: X has stood at the edge of Y for N min with no way forward; it assaults the base ...`), from where the contest and hunt rules take over. Stuck means one of three:
  - it is at the 3.5 km edge;
  - it has used up its whole advance along the road (Black Sea's bending road ends such a line 9.7 km from the base);
  - it got no closer within `momentum.siegeWithin` (8 km).

  It must also have stayed stuck `momentum.siegeSeconds` (20 min) and not be outnumbered on the line (`siegeRatio` 1).
- **The old airwing of a captured base is stopped** (`A.retireWing`). After the capture, the red airwing at Tang-e Dalan logged `Request denied! No airbase` 231 times in 2 hours. At a capture its flights not yet in the air are cancelled and the airwing is stopped (`WAREHOUSE:Stop`: queue, requests and events dropped); flights already in the air fly on. Log: `air: the old airwing at X is stopped (N flights not yet in the air cancelled)`.
- **FOB assets fit their pad.** MOOSE scans the pad for every aircraft of an asset, air start or not (`WAREHOUSE:_SpawnAssetRequest`), so a 2-helicopter asset on a 1-spot pad was refused until the safety net cancelled it (4 flights overnight). A FOB squadron's grouping is now at most its pad's spots.
- **Finished flight groups gone from DCS are stopped** (`A.stopGoneGroups`, when a finished mission is purged). MOOSE stops a group that lands and returns to its airwing, or dies, but its event handlers still grew from 507 to 855 in 6 campaign hours. A group still in DCS is left alone. To find the rest, the `memory:` line now counts MOOSE's event handlers by the class of object that holds them: `handlersBy(handlers/objects)=FLIGHTGROUP 300/30,...`.
- **Small:** ORBIT is no longer added to squadrons a second time (SQUADRON:New has it; 20 "Mission capability already present" warnings at every start). The F10 mark budget warning is at 2,500 (Dust To Dust ran 6 h with about 1,980 marks).

Stubbed tests: new `overnight` and `siege`; full suite 99/99 on Black Sea, Golan Heights Lite and Syria North. Not run in DCS. The single-player reload stopping at the briefing (finding 1 of the report) is the owner's choice and is not changed.

**The 6-hour restart loads the mission again (owner: overnight runs).** Runtime only: a refresh brings it. At the reset the state is saved and the mission loads its own .miz again with the Mission Editor's Load Mission action (`a_load_mission`, run with `net.dostring_in("mission", ...)` as MOOSE's `UTILS.LoadMission` does, but with the path quoted by `%q` so a Windows path's backslashes survive). The server goes on by itself instead of stopping at the debrief. The file is `restart.missionFile` if set, else `<Saved Games>/Missions/RetroCampaign/RetroCampaign_<campaign>.miz` (the converter's `--install` name; `restart.missionFolder`). If it is not there, or the mission is still running `restart.fallbackSeconds` (120 s) later, flag 7701 ends the mission with the End Mission trigger, as before. Log: at start `restart: this mission loads again (<path>) after 6.0 h`; at the reset `restart: state saved, loading the mission again: <path>`, or `restart: ...; ending the mission (End Mission trigger)`. Stubbed test `reload` (the path for each campaign, one load, no end flag, then the fallback). Full suite 93/93. Not run in DCS: whether `net.dostring_in("mission", ...)` is allowed in this DCS version and whether the reloaded mission starts unpaused on a server.

**Lag over a session: FOB parking refusals, autosave, capture check, new diagnostics (owner, from `docs/research/optimization.md` items Q1 to Q4).** Runtime only: a refresh or a new conversion brings it. The planner (item L1) is unchanged.
- **FOB helicopters lost their air start after one sortie (Dust To Dust log: "Request denied! Not enough free parking spots", about 700 times in 90 min at FOB Tang-e Dalan and FOB Fars Border).** The takeoff type (`air.takeoff`, `air.fobTakeoff`) was set on the airwing only. MOOSE gives an asset that comes back (despawned after landing) its squadron's own takeoff type, with no fallback to the airwing's (`LEGION`, "Asset returned to legion": `asset.takeoffType=cohort.takeoffType`). So from its second sortie on, a FOB helicopter needed a free spot on the pad, and the warehouse refused it and scanned the pad's parking again at every status. Every squadron now gets its airwing's takeoff (`SQUADRON:SetTakeoffType`). On airfields this also keeps returned aircraft on hot starts; they had fallen back to cold.
- **Safety net:** a FOB pad flight MOOSE has still not started `air.padStuckSeconds` (300 s) after its start time (`AUFTRAG:IsQueued`/`IsRequested` for its airwing) is cancelled. A queued or requested mission is done at once on Cancel, and the airwing deletes its request. That pad takes no new flight for `air.padRestSeconds` (900 s). Log: `air: <side> <task> from <FOB> cancelled: MOOSE found no free spot on its pad ...`.
- **Autosave every 5 minutes** (`persistence.saveSeconds` 60 → 300). Each save of a big campaign is 12 to 14 ms (up to 65 ms) and about 1 MB of garbage, and the state changed nearly every minute (183 saves in 4 campaign hours). A capture is still saved at once. A turn and a banked player are now saved within `persistence.soonSeconds` (10 s, `RC.persist.saveSoon`). A crash loses at most 5 minutes of deaths and stock changes. Stub: the 24-hour `normal` run writes 295 saves instead of about 1,440.
- **Capture check:** each group's units are read from DCS once per check. Before, every base at a front read every group again: bases × groups × units API calls every 30 s. Syria North (`frontwar`): 23 lookups for 23 groups.
- **Diagnostics in the 30-minute stats block:**
  - The timer line now covers only the last 30 minutes. It lists every job over 0.5 ms average or 50 ms max, with its run count and ms per minute. The start-up jobs (world spawn, dress spawn, world wake) no longer hold the top places all session.
  - New `memory:` line: Lua heap now, and its low and high since the last line (sampled after every timer run). It also counts MOOSE's own tables: `_DATABASE` groups, units, statics and flight groups; `_SCHEDULEDISPATCHER` schedulers, scheduled calls and KeepAlive; `_EVENTDISPATCHER` handlers; and the airwings' mission queues and warehouse requests. These are read only. They will show which table, if any, grows over a session.

**Stubbed test runner.**
- **Order.** The pool starts the longest scenarios first, by their last measured times (`runtime/build/test_timings.json`). The old fixed order is kept only for scenarios not yet timed.
- **`--fast`** runs on LuaJIT (lupa's `luajit21`) instead of Lua 5.1. DCS runs Lua 5.1, so it is a first pass only; a change is checked once it passes without it.
- **Results** on Black Sea, Golan Heights Lite and Syria North, 90/90 passing:

  | Run | Wall time | Scenario time |
  |---|---|---|
  | `-j 3`, before these changes | 113 s | 322 s |
  | `-j 3` | 91 s | 273 s |
  | `-j 6` | 53 s | 312 s |
  | `-j 6 --fast` | 34 s | 198 s |

  Most of the scenario time left is the commander's planner (`State:zones`, `targetAreaOk`, `routeBlockers`, `State:clone`), which these changes leave alone.
- **New checks:**
  - `air`: every squadron takes off as its airwing, and a pad flight MOOSE keeps refusing is cancelled, its pad rests and the package is released.
  - `economy`: a turn is saved within `soonSeconds`, with no more than one autosave in `saveSeconds`.
  - `frontwar`: the capture check reads each group once.
  - `air` also checks the windowed timer line and the memory line.
- **Not run in DCS.** Not yet seen there: the refusals stopping, the new log lines, and MOOSE accepting `SQUADRON:SetTakeoffType("air")` for a returned FOB asset.

**Captures hand over pads and buildings in DCS; no convoy on an airfield; Scuds used sparingly (owner, Dust To Dust run).** Runtime only: a refresh or a new conversion brings it.
- **Helipads.** Only the airfield's own DCS owner was set at a capture, so a captured FOB's pads (each its own heliport) stayed red, and the new owner could not base helicopters there. `G.setBaseSide` now sets the airfield and every helipad (auto-capture off), at the capture and at every mission start (a FOB taken in an earlier session has red pads in the .miz). If DCS keeps the old side, the log says `DCS kept the old side at ...`.
- **Buildings.** Capturable buildings changed owner only in the save; in DCS they stayed red statics. A static cannot change country, so `W.changeHands` removes each living building that is undamaged (its life as when it was spawned) and spawns it again under the new owner's country, in the same place. A damaged one is left as it is, in the old owner's colours, until it is destroyed or spawned again (sleep and wake, a restart: then as the new owner's). Log: `ground: <base>: N buildings handed to blue, M damaged ones left as they are; K helipads`.
- **Convoys.** `convoy Bandar Abbas Intl -> FOB Anguran` loaded at the base and started 800 m from the airfield's centre, on the taxiway: one convoy in five ignored the supply sites at random (`convoyFromInfrastructure` 0.8). Now every convoy that can loads at one of the sending base's supply sites (`1.0`); what the sites make already goes into their own base's stock without trucks. A convoy that loads at the base itself (no living supply site, or bought vehicles) starts `logistics.airfieldConvoyStart` (3.5 km) along its road from an airfield's centre, at most 40 % of the road; from a FOB or FARP still 800 m.
- **Long-range missiles (new `rc_missiles`).** Retribution fires every missile site each turn (`generate_fire_tasks_for_missile_sites`); the runtime never fired them at all (Dust To Dust: 18 Scud sites, 54 launchers, asleep under culling away from fronts and players). Now each side fires at most one salvo every `missiles.intervalSeconds` (45 min, ±25 %), first after 20 min. The salvo comes from the site with the best target: an enemy building with something standing (highest value, one of the best three at random), else an enemy airfield, between 30 km and the launcher's range (Scud-B 290 km; mod Iskander, CJ-10, ATACMS, Shahed by name, 280 km; V-1 240 km). It costs the site's base 4 t of ammunition, and a culled site is woken for it and kept spawned 15 min. Runs from the ground live tick, so no timer of its own. Log: `missiles: red launches from <site> at <target> (N km); next red launch in M min`.

Stubbed tests: new `handover` (pads and the undamaged building go blue, the damaged one stays, start distances) and `missiles` (Golan: one launch per interval, a sleeping site is woken, pinned and fires). Full suite 90/90 on Black Sea, Golan Heights and Syria North. Not run in DCS: whether `Airbase.setCoalition` turns a FARP's map icon blue, whether a re-spawned building keeps its look, and whether a Scud site fires on a single `FireAtPoint` (expendQty 1 is for the whole group).

**Converter: fewer fronts in campaigns without routes (owner, Aleppo Insurgency).** A campaign that connects no bases gets its road network from `converter/links.py`. A rear airbase far from a tight enemy cluster got a link, and so a front, to every base in it: Aleppo Insurgency had 11 fronts, four of them from Gaziantep into the Aleppo cluster. New fan rule (`FAN_ANGLE_DEG` 30): a link is dropped when one of its ends already has a shorter link within 30° of it whose far end can reach this link's far end; the way goes on from that nearer base. Checked on the campaigns' map data only (no conversion):
- Aleppo Insurgency: 26 links to 19, and 11 fronts to 6 (Taftanaz 2, Abu al-Duhur 1, Hatay 2, Gaziantep 1).
- Battle for Syria North: unchanged.

Campaigns with their own routes are not touched. Needs a conversion (a new world). Not run in DCS.

**Converter: the owner's mission settings, calmer winds.** Needs a conversion (a new world); missions already converted keep theirs.
- **Settings from `syria.miz`** (the owner's editor-saved mission in the project folder; `--settings-miz other.miz`, or `none` for Retribution's as before):
  - **Mission options** (the editor's Mission Options tab, `forcedOptions`): the template's win; what it leaves unset keeps Retribution's value (unrestricted SATNAV). Today: labels 4, spotting dot 3, realistic G-effects, easy communication off, no AI damage indication (RBDAI) off, wake turbulence on, supercarrier deck crew off. Keys pydcs does not know (`spottingDot`) are written as they are. Views "allies only" (fog of war, pillar 5) is still enforced.
  - **Combined Arms seats** (`groundControl`): today 3 tactical commanders, 3 JTACs and 3 observers per side, 1 game master, pilots may control vehicles.
  - **Player options** (the `options` file): the template's, with its player name, instead of the DCS user options or Retribution's defaults.
- **Weather:** the campaign's weather, date and start time stay. Every wind layer (ground, 2,000 m, 8,000 m) is halved with its direction kept, and ground turbulence is 0.
- **Checked** with one conversion of Golan Heights Lite into a scratch folder:
  - the options, seats, turbulence 0 and the reset trigger's numbered dictionary key were all in the mission;
  - winds were 1.95 / 5.18 / 11.58 m/s;
  - the converter tests pass.
  - The player-name fix came after that conversion and has not been converted since.
  - Not run in DCS.

**DCS crashes when leaving the mission; faction lists in convert.bat (owner).** Runtime unchanged.
- **The crashes.** Seven crash records, 11 Nov to 23 Nov.
  - **Where:** all of them are an `ACCESS_VIOLATION` in DCS's own GUI library, `dxgui.dll`: `WindowsManager::handleTabButton`, `screenToWidget`, `prepareTooltip`, `ModalWindow::setLockFlow`.
  - **When:** each comes seconds after "load terrain done" on leaving the mission, on a click or key press. The owner starts from the Mission Editor, which loads the mission again after a flight.
  - **What they share:** every one was a RetroCampaign mission. The only GUI hook running in all of them is the SRS overlay; the Fulcrum Datalink pin window and the F-15EX HMD hook came later.
  - **Not ours, as far as the records show:** the campaign script runs in the mission environment, never touches DCS's GUI, and is in none of the stacks.
  - **One real Mission Editor incompatibility,** found by comparing with an empty editor-saved Syria mission (`syria.miz`): the scheduled-reset End Mission action kept its text under a made-up dictionary key (`"RetroCampaign: scheduled reset"`), where the editor only makes numbered keys (`DictKey_...`). The editor has to resolve it when it reloads the mission.
    - The converter now makes a numbered key (`mission.string`).
    - `tools/refresh_runtime.py` repairs missions converted before, keeping the world and the save: the text gets `DictKey_Translation_<maxDictId + 1>` in the dictionary, the trigger's code and the editor's rule, and `maxDictId` goes up by one. Checked on a copy of the owner's Syria North mission.
  - **Everything else matches the editor's mission:**
    - the top-level keys (ours adds `start_time` and `pictureFileNameServer`);
    - all 68 warehouse entries point to objects that exist;
    - the drawings layers are empty and there are no trigger zones;
    - the editor's own warning `getObjectPosition: object is not exists` also appears at every mission load.
  - **Not proven:** that the repaired key stops the crashes. The test is to leave the empty `syria.miz` the same way. If DCS still crashes, the cause is DCS or a GUI hook, not the mission.
- **Faction lists** (`convert.bat`):
  - After the campaign, each side gets a numbered list of every faction: its country and the mods it needs, from Retribution's `resources/factions` and the converter's own Retribution folder; 136 today, in columns.
  - A number picks, text filters, `*` shows all again, and Enter keeps the campaign's own (named in the prompt, e.g. Israel 2000 / Syria 2011 for Golan Heights).
  - `convert.bat --factions [filter]` prints the list and stops.

**Front war: a line on every front, a line drawing that follows the units, interception, contested bases (owner, Syria North run).** **Not run in DCS**; stubbed tests only. Runtime only: refresh the runtime, no reconversion needed. The installed Syria North mission was not refreshed: the owner is playing it.
- **Why one front got no line.**
  - `deployFront` ran front by front with one shared count of what the base had already fielded. It never used `T.deployable`.
  - The base's first front in its list took every vehicle it could place, up to 5 groups of 4. The next front was left with nothing.
  - Live log, 22:58: CEYHAN FOB had 5 deployable and two fronts. The Incirlik front got no red line, and blue then "broke through" against 0 units every minute, 21 km deep into the base.
- **Fix.** Each base's deployable vehicles are now shared between its fronts before any line is placed (`G.frontShares`).
  - Every front gets at least `ground.frontShare.minPerFront` (2) vehicles, as far as the base has them. A starving base still fields that skeleton line.
  - The rest goes by threat: the enemy base's own deployable at each front.
  - Every front's line is placed first; artillery and roadblocks come out of what is left.
  - The deploy log now gives each side's share: `... 8 deployable, 4 on this front ...`.
- **Why the drawn line snapped behind one side.**
  - The line picture is built around the line position, and that position moves with a breakthrough (21 km in that run).
  - A group farther than `draw.front.unitDepth` (14 km) from it was dropped. So the defending groups that stayed put fell out of the picture.
  - With their side "empty", that side's edge was drawn just ahead of the attacker. The line sat behind the defenders, and the two sides' units looked as if they had passed each other.
- **Fix.**
  - Only reinforcements still driving up are left out by `unitDepth` now.
  - Every group already in the line counts wherever it stands between the two bases, plus `draw.front.baseMargin` (2 km).
  - Where the units have passed each other, the FLOT stays between them, inside the fight, and the edges still never cross.
- **Units past the line are intercepted (`ground.intercept`).**
  - An enemy line group has got past when it stands more than `passMargin` (1.5 km) behind the rearmost own line group of a front. If a front has no own line at all, every enemy line group that has left its own base area (3 km) counts.
  - The front's base then sends an interception group: 2 to 4 vehicles from its reserve (tanks, IFVs or ATGM vehicles first). It starts from the base, or from its nearest motorpool or FOB.
  - It costs `budget` (15) and 2 t of fuel and 2 t of ammunition from the base's stock (with logistics on).
  - It drives at the deepest intruder and follows the nearest one every live tick. When nobody is left past the line, it joins the line.
  - Interception groups hold the line: an enemy can no longer break through against "0 units" while one is out. They take no line orders.
  - Limits: at most `maxPerFront` (2) per side and front, one every `cooldownSeconds` (600).
  - Log: `X sends an interception group (3 x T-72B) against 1 blue group past its line at the Y front (cost 15, 2 t fuel, 2 t ammo)`.
- **...or supplies are demanded.**
  - With no reserve vehicles, too little budget, or too little fuel or ammunition, the base demands supplies instead. The log says why, e.g. `... cannot send an interception group ... (budget 4 of 15); supplies demanded`.
  - The convoy dispatcher serves that base next after newly taken bases, topped up to the storage limit, with a convoy, or with a supply flight where no road is open. Its log line ends in `(demanded: interception at the ... front)`, and then `supplies demanded by X (...) are on the way by a convoy` or `by a supply flight`.
  - A demand expires after `demandSeconds` (30 min).
  - This lives in rc_ground's dispatcher; rc_logistics is unchanged.
- **Contested bases (`ground.contest`).**
  - When ground units of both sides are inside a base's capture radius (the base's garrison counts for the defender), the zone is drawn purple: ring and fill, with the label in the owner's colour.
  - Every attacking line group within `huntRadius` (8 km) of the base is sent at the nearest defender inside, again on every capture check (30 s), until the capture rule fires.
  - While hunting, these groups take no line, push or walk-back orders.
  - The zone returns to its normal colours when the base falls or one side is gone from it. Log: `X is contested: ...`, `X is no longer contested (captured)`.
  - The hunt uses a plain DCS route to the defender's position (Mission task, ROE open fire, alarm red). DCS has no ground "search and engage" task: `EngageTargets` and `EngageTargetsInZone` are en-route tasks for aircraft.
- **Stubbed tests.** A new `frontwar` scenario passes on Black Sea, Golan Heights lite and Syria North. It covers:
  - the shares (a 5-vehicle base, two fronts, 2 or more each);
  - CEYHAN FOB with 5 vehicles and two fronts: both get a line (COAST DEFENSES 2, Incirlik 3);
  - a 40 km breakthrough not dropping any group from the line picture, and the FLOT staying inside the fight when the lines have passed each other;
  - an interception: seen, paid, aimed at the intruder, following it, no second group before the cooldown, joining the line;
  - an unpaid one: a supply demand, served by a convoy on all three campaigns;
  - the no-line case;
  - a contested base: purple, attackers hunting, back to normal when the attacker leaves, then captured once the defenders are destroyed, and normal colours again.
- **Not tested in DCS:**
  - whether interception groups find and fight intruders over real terrain;
  - whether hunting groups clear a base;
  - how the purple zone looks on the F10 map;
  - whether a front's line now spawns at CEYHAN FOB in the live campaign. The share fix is checked only in the stub with CEYHAN FOB's numbers.

**Lag that grew as the campaign ran (owner).** **Not run in DCS**; stubbed tests only. Runtime only: refresh the runtime, no reconversion needed.
- **What the logs showed.**
  - **The last long session** (Syria North, 20:33 to 22:02, then a DCS crash):
    - 49 aircraft lost and 5,764 map objects destroyed in 1 h 26 min;
    - ANTIFREEZE came in waves;
    - our own timers stayed flat (front line about 20 ms, ground tick 20 to 50 ms);
    - Lua memory between 250 and 490 MB, not climbing.
  - **The crash** was in DCS's GUI (`dxgui` `WindowsManager::handleTabButton`, Tab pressed in a window), not the script.
  - **The newer run** logged 3 script errors from the support code's "Airborne:" message: `gsub` got a table.
- **Source 1: MOOSE never empties an airwing's mission queue.**
  - `LEGION:CheckMissionQueue` means to drop a mission 30 min after it is over, but only sets a local variable to nil. So every airwing's queue grows all session and is sorted and walked at each status tick, on 11 airwings in Syria North.
  - Now each finished mission is taken out of its airwing with `LEGION:RemoveMission` 60 s after it is over (`air.retireSeconds`); a stuck one goes after an hour.
  - On a stubbed day the queues stay at 13 to 23 missions while 104 to 157 finished ones are removed. Without this, every mission of the day would stay queued.
- **Source 2: wrecks and craters pile up.**
  - Every lost aircraft and vehicle leaves a wreck, burning for a while, and every shell leaves a crater. They stay until the mission ends.
  - Now the place where a campaign unit or aircraft died, or a fire mission landed, is written down. After 10 min, with no player within 3 km, DCS's `world.removeJunk` clears wrecks, debris and craters in a 600 m sphere there (`cleanup`). Places within 500 m count as one; at most 300 wait.
  - Buildings, statics and map objects are not touched. Log: `world: cleared n wrecks, debris and craters at m places`.
- **Source 3: blind artillery.**
  - A battery with nothing in sight fired at a random point on the enemy line every few minutes, wrecking map buildings and cratering the ground for nothing. Now it does so only a quarter of the time (`ground.artillerySpot.blindChance`).
  - Fire at groups its line can see is unchanged, and the shells are not used up when it holds fire.
- **The support error** is fixed: the "Airborne:" message now joins the grouped lines of the status entry.
- **Tests.**
  - New stubbed scenario `growth`, a simulated day: airwing queues do not grow; wrecks are cleared where units died, never with a player near, and not before 10 min; live groups stay bounded.
  - The stubs gained `world.removeJunk` and `AIRWING:RemoveMission`.
  - 81 scenarios pass on Black Sea, Golan Heights and Syria North.
- **Untested in DCS:**
  - how much of the lag each source was;
  - whether `world.removeJunk` also removes aircraft wrecks and burning vehicles (DCS documents wreckage, craters and debris);
  - whether taking a finished mission out of an airwing upsets MOOSE in any way;
  - the 2,600 to 5,800 destroyed map objects themselves stay destroyed, as DCS keeps them.

**Supply in tiers: convoys only on the short routes, the rear simulated, transport stocked, more demand (owner).** **Not run in DCS**; stubbed tests only. Runtime only: refresh or rebuild the runtime, no reconversion needed. Transport stock at turn zero applies to a new campaign only.
- **Tiers** (`logistics.tierOf`):
  - front bases (on an active front);
  - hubs (not on a front, next to an own front base by an open road);
  - the rear (everything else).
- **The rear is simulated** (`logistics.rearFlow`).
  - Every 10 min, each hub below 130 % of its target and each rear base below 85 % is filled from rear bases with a surplus that reach it by road. Nearest first, at most 120 t per base and tick, ammo first.
  - Nothing is spawned. It runs on the front tick, with no timer of its own.
  - On a stubbed day: 24,000 t moved in Syria North's rear, 54,000 t in Black Sea's.
- **Convoys only on the short routes.**
  - A convoy drives only to a front base, from a hub next to it (or, where there is none, from a better-stocked front base next to it).
  - Hubs and rear bases are never driven to.
  - Bought vehicles reach rear bases and hubs at once. Only a front base gets them by convoy, from the nearest hub next to it.
  - Before: a convoy could come from any base with a surplus, along the whole road chain.
- **Cargo planes and helicopters only to the front and the hubs.**
  - The front supply flights now go to front bases, and to hubs at half weight: airfields, FARPs and FOBs. The air bridge goes only to front and hub airfields.
  - Loads come from a hub or the rear. A side with no hub or rear (Syria North's blue: every base is on a front) may load at a front base.
  - The convoy-loss top-up and the one-carrier-per-base rule from the last change stay.
- **Transport stock** (`logistics.transport`).
  - **At turn zero** (a new campaign), each side's transport squadrons are filled to 6 helicopters and 2 cargo planes, free. Retribution fills a squadron only up to its base's free parking, so they often start empty: Syria North's blue had 0 helicopters, and now has 6.
  - **Every turn,** a side below that (counting aircraft on order) buys transport first: 2 helicopters or 1 cargo plane per turn.
  - **Faction gaps:** a faction without a transport squadron of a kind gets none of it. Syria North's red has no transport squadron at all; Black Sea's red and Syria North's blue have no cargo planes; Golan Heights' blue squadrons hold only 2 helicopters.
- **More demand, rebalanced.**
  - **What the war uses now:**
    - front vehicles 8 fuel and 3 ammo per turn (was 4.5 and 1.5);
    - attack sorties 5 t of ammo per aircraft (was 1.5);
    - CAP, escort, sweep and intercept sorties 1 t of missiles per aircraft (new);
    - artillery 1.5 t per fire mission (was 0.3).
  - **What it makes:** fuel sites 150 per turn, factories 50, and the airfields of a side with no producer 150 fuel and 200 ammo (was 120, 40 and 120 / 30).
  - **Measured over a stubbed day:** production had been 3 to 8 times what each side used. Now ammunition, the scarcer of the two, is about 1.6 times use for Golan Heights' blue and 4 to 6 times elsewhere. Syria North's blue makes about 60 % of the ammo it uses (no factory; the 30 % floor keeps it in the fight). Fuel stays at 2 to 6 times use.
  - Use per side is now counted (`logistics.used`) for these checks.
  - Money prices are unchanged.
- **Tests.**
  - New stubbed scenario `rear`: tiers, every convoy one step to a front base, a hub refilled with nothing spawned, flights only to front and hub fields, transport stock and its purchase, sortie costs.
  - Two logistics checks pause the rear flow and front use while they measure a warehouse read-back.
  - 78 scenarios pass on Black Sea, Golan Heights and Syria North.
- **Untested in DCS:** the stub moves no convoys or aircraft, so the balance of deliveries against use is not measured; only use against production is. Whether one convoy per front base at a time keeps a front supplied needs a DCS run: watch the Supply page and `logistics ...: supply n% average` at each turn.

**Owner's Syria North run: status by base, the last Retribution tasks, real escorts, convoys and helicopters together, carrier checks, spawn hitches.** **Not run in DCS**; stubbed tests only. Runtime only: refresh or rebuild the runtime, no reconversion needed. The support-menu and map-mark changes from the same request are the support session's own entry.
- **The live log (20:33 to 20:56, Syria North).**
  - **No `[RC]` errors.**
  - **Bug, passed to the support session:** the JTAC's own map marks ("JTAC Axeman 1: BMP-3 x1, seen ...") were read as player commands and answered with the jtac help text.
  - **Harmless, not ours:**
    - MANTIS logs "Cannot get the Positionable" after kills (MOOSE-internal, `MANTIS:_Check`);
    - MOOSE warns "Invalid SADL" on A-10 templates (non-octal datalink numbers, source not found yet);
    - DCS logs "INVALID ATC" for the map's hospital helipads and "NO ATC COMM HELIPAD" for our FOB pads.
  - **Two real problems:**
    - **Waking hitches:** waking an area near a player took 365 ms per half-second tick on average (1.4 s at worst), and DCS logged ANTIFREEZE 33 times. Now a spawn or wake tick stops once it has used `spawnBudgetMs` (40 ms), with at least one object per tick.
    - **Memory:** Lua memory went from 251 to 492 MB in the first half hour. This is not fixed yet; see plan-next Phase 2.
- **Status pages by base** (F10 Campaign > Status, Mission board, Supply).
  - **Status:** a short side summary (turn, reset, bases, budget, doctrine, main effort, defence, AI air), then one block per own base under `-- Incirlik (airfield) --`, front bases first. Each block gives strength, supply, each front with stance and line, and squadrons with ready aircraft.
  - **Mission board:** packages grouped by the base they fly from, `-- from Incirlik --`.
  - **Supply:** per base, how well supplied, fuel and ammo against their targets, and the convoys and supply flights on the way; then the cut roads.
- **The planner against Retribution's** ([docs/research/planner_comparison.md](research/planner_comparison.md)).
  - **Reference:** your latest build (1.6.0-3340, commit c9fb92b, checked on GitHub). Its commander code is identical to the copy we ported from.
  - **Ported now, so all twelve root tasks are in:**
    - **Armed recon** over the enemy's 2 most important bases.
    - **Motorpool attacks:** BAI on the enemy's motorpools, STRIKE as the fallback, with Retribution's flight sizes. Motorpools are no longer interdiction targets as well.
    - **Air assault:** a transport helicopter lands an infantry squad 400 m from the centre of an undefended enemy or neutral base next to one of ours. The troops take it by the capture rule, front or not. Limits: one per pass, one per base every 45 min. Log: `air: blue air assault on X`, `ground: blue air assault troops (6 men) landed at X`.
  - Armed recon and air assault wait for ASSAULT, like the other assault roles.
  - **Not ported:** anti-shipping against cargo ships, because the runtime has no sea transport.
- **Real escorts.** An attack package's fighter escort used to be a CAP over the target. Now:
  - the attack flights fly through an ingress point 20 NM before the target (`AUFTRAG:SetMissionIngressCoord`, at most 60 % of the way);
  - the escort takes off once the first flight of the package is up, and follows it as a MOOSE escort (`AUFTRAG:NewESCORT`, engaging aircraft within 25 NM);
  - within 3 NM of the ingress point it stops following and flies a 20-minute CAP there, on its own flight group, covering the way in and out. The ingress point is its last station. Log: `escort ... takes off with`, `... holds at the ingress point (20 min)`;
  - an escort whose flight never comes up stays home after 20 min.
- **Convoys and helicopters together.**
  - **One carrier per base:** a base a convoy is driving to gets no supply flight (front air supply, air bridge), and a base with a flight inbound gets no convoy. Before, both could go to the same base.
  - **Convoys closer to the front bases:** a convoy comes from the stocked base nearest along the road chain (before: fewest bases away), and loads at that base's supply site nearest the destination (before: a random site).
  - **Helicopters back up convoys:** when a convoy loses trucks on the way, a supply flight makes it up at once, if the base is still below 85 % and an aircraft is free. Log: `logistics: red lost 2 of 4 trucks on the way to X; a supply flight makes it up`.
  - **Found:** in Syria North all of blue's transport helicopter squadrons at Incirlik start with 0 aircraft. Retribution fills a squadron only up to the base's free parking at turn zero. Until deliveries arrive, blue has no helicopters to fly supplies or troops.
- **The carrier** (Syria North's Stennis; Black Sea's Kuznetsov):
  - In 2 simulated hours the Stennis flew its E-2D, a recovery tanker, Hornet escorts and, now, a CAP. Takeoffs were 7 minutes apart and there were no errors.
  - **Found:** with CAP on demand a carrier had no CAP unless an enemy came near, so its fighters sat idle. Each carrier or LHA now keeps one CAP of its own (`cap.fleetStanding`). It flies from its own deck, so it is outside the 2-CAP limit.
  - A package slot and 4 aircraft of the budget are kept free for each CAP a side should have and does not yet: its first one, and each carrier's own. This replaces letting those CAPs in over the limits, which broke the package cap.
- **Tests.** New stubbed scenario `ports`; the `cap` scenario checks each carrier's CAP; 75 scenarios pass on Black Sea, Golan Heights and Syria North.
- **Untested in DCS:**
  - whether a MOOSE escort follows a flight that took off minutes earlier and catches up;
  - whether adding a CAP to a flight group and cancelling its escort mission makes it orbit the ingress point;
  - whether `SetMissionIngressCoord` puts the waypoint where expected;
  - whether the AI's air assault troops land and walk in;
  - the spawn budget's effect on the wake hitches.

**CAP on demand: no more CAP rush and runway jam at the start (owner, Option 1).** **Not run in DCS**; stubbed tests only. Runtime only: refresh or rebuild the runtime, no reconversion needed. `commander.cap.onDemand = false` brings back Retribution's CAP.
- **Why every campaign opened with a CAP rush.**
  - Retribution puts a CAP over every base within 100 NM of an enemy airfield, which at a front is almost every base, from minute one.
  - Every AEW&C and tanker brought a pair of escort fighters.
  - Each fighter flight came from the squadron nearest its station, so they queued on one runway. On the stubbed runs, each side had 3 to 6 fighter flights up in the first 30 min before any enemy flew, and 12 of blue's 14 early missions in Syria North left from Incirlik.
- **One standing CAP** (idea from Foothold's CAP slots, which wait in the hangar). While no enemy aircraft is near, a side keeps one CAP, over the first land base of Retribution's order (the defensive priority first). It comes 10 to 25 min after each mission start, at a random time per side. Log: `commander blue: the standing CAP may launch now (13 min after the start)`; the plan line ends `CAP: standing only (no enemy aircraft near)`.
- **More CAP only where enemy aircraft are** (Foothold's reactive CAP, with our own threat check).
  - A base with enemy aircraft within 60 NM gets its CAP rounds as before, nearest threat first. Enemy aircraft means AI flights that are not AEW&C, tankers, transports or helicopter flights, and players who are not in helicopters.
  - So does a base under player pressure.
  - The side replans within about a minute. Log: `commander red: 2 enemy aircraft within 60 NM of Golan North (nearest 41 NM): CAP there`.
  - The limit of 2 CAP packages per side (`air.maxCapPackagesPerSide`) still holds.
- **AEW&C and tanker escorts wait for a threat.**
  - The escort pair is still planned, the forward AEW&C's included as you asked before, but it stays on the ground until enemy fighters come within 100 NM of the station; then it takes off. Log: `air: blue AEWC escort takes off: 1 enemy fighters within 100 NM of the station`.
  - While on the ground those fighters do not count against the aircraft budget.
  - This changes your earlier rule: the forward AEW&C flies alone until enemy fighters are near.
- **Spread over bases.** Each flight already planned from a base in a planning pass makes that base look 40 NM farther away (`cap.spreadNm`), so a second fighter flight goes to the next airfield when one is in reach. Syria North: blue's opening missions from Incirlik went from 12 to 8.
- **Takeoff spacing.**
  - Flights from one airfield or ship start at least 2 min apart per group of 2 aircraft (`air.takeoffGap`, MOOSE `AUFTRAG:SetTime`).
  - This works per airfield; the old 7-minute spacing was per side, and all flights of one package started together.
  - Helicopters, FOBs and air starts are not spaced.
- **The standing CAP is not crowded out.** Found while testing:
  - the opening strikes and transports used up the aircraft budget;
  - a full set of package slots stopped the executor at the first full slot;
  - in Syria North two AEW&C, a tanker and a recovery tanker filled all 4 support slots.
  - In each case blue's first CAP waited about 3 hours. Now, until a side has a CAP, 4 aircraft of its budget stay free for it (`cap.reserveAircraft`), and its first CAP gets in past full slots. On the three test campaigns each side's first CAP now goes to its airwing 16 to 45 min in (16 min for red in Golan Heights, where blue aircraft came near first).
- **What still flies early.** The first DEAD packages, with Retribution's SEAD and fighter escorts, plus AEW&C, tankers and transports. Those escorts follow Retribution's threat rules and are unchanged.
- **Tests.** New stubbed scenario `cap`; all 72 scenarios pass on Black Sea, Golan Heights and Syria North.
  - The air test now tells takeoff spacing apart from the strikers' wait behind the ARM flights.
  - The dressing restart test accepts a wreck whose site the static cap leaves out after the restart; this happens in Syria North when the random sequence changes.
- **Untested in DCS:**
  - whether `AUFTRAG:SetTime` delays the spawn itself;
  - whether MOOSE has the escort's aircraft ready the moment it is released;
  - whether 2 minutes per group is enough to clear a runway;
  - how late the first CAP meets the first enemy strike.

**Support by map mark, at any time: tankers, JTAC, cruise missile strike, smoke, flares and illumination (after Foothold's buy menu). One Support menu.** Owner requests:
- use Foothold's buy menu options (the scripts in `Foot/`);
- F10 tankers independent of the commander's, both controllable;
- JTACs called in with Foothold's functions;
- then: start the tanker or JTAC at the player's map mark (not tied to bases);
- tankers do not come back after a restart;
- no budget, and an IL-76 tanker option;
- ideas 34, 32 and 39;
- then: cruise missiles at every enemy within 5 km of the mark, and JTACs not back after a restart;
- then, after playing Syria North: no menu step, so every support asset spawns straight from its map mark; one support menu instead of three; status pages sectioned by base; `help` with one example per command.

**Not run in DCS**; stubbed tests only. Runtime only: rebuild or refresh the runtime, no reconversion needed. New module `rc_shop`; `rc_support` and `rc_jtac` extended. No Foothold code was copied; the menus and behaviour follow `Foot/MA_Setup_Sinai_extended.lua` :2135-3120 and `Foot/zoneCommanderv2.lua` (JTAC :7366, tankers :107169-107930, proximity watch :105596).
- **Map marks, any time, no menu step** (both coalitions, all free: no budget, no credits). An F10 map mark set to the coalition, with:
  - `tanker boom 090 30 FL200`, `tanker drogue ...`, `tanker il78 ...`: the side's F10 tanker of that kind starts there (heading, leg in NM, altitude). If it is already up, it moves there. Short forms: `boom ...`, `drogue ...`, `il78 ...`, `il76 ...`.
  - `jtac here`: a JTAC comes on station over the mark.
  - `strike`: the cruise missile strike.
  - `smoke blue`: smoke at the mark.
  - `smoke enemy`, `flare`, `illum`: red smoke, red flares or illumination on enemy positions within 5 km of the mark (Foothold's smoke / flare / illum items; 3 units, flares in 3 bursts). 5 min cooldown per side each.
  - `help`: every command with one example, grouped (Tankers, JTAC, Strikes and markers). The same list is in F10 Campaign > Support > Map mark commands.
  - Limits and cooldowns apply as before; anyone of the coalition may start or move an F10 tanker (moving the commander's tankers stays with pilots).
- **One support menu** (owner: three were confusing). F10 Campaign > Support:
  - Status (tankers, AEW&C, JTAC);
  - Map mark commands;
  - one controls menu per F10 tanker;
  - one menu per JTAC.

  The Request support menu and the separate JTAC menu are gone.
- **Fixed: the JTAC's own map marks were read as commands** (owner's Syria North log).
  - DCS sends MARK_ADDED for the script's own marks too. A sighting mark "JTAC Axeman 1: BMP-3 x1, seen 16:09" starts with "jtac", so `rc_marks` handled it: it removed the mark and logged a reply.
  - The JTAC then drew the mark again at its next check, so this happened every few seconds.
  - `rc_marks` now skips every mark id the script handed out (`D.isOwnMark`: ids above `draw.markIdBase`).
  - The stub now fires MARK_ADDED for `markToCoalition`, as DCS does, and the `jtac` scenario checks that no JTAC mark is answered or removed. It fails without the fix.
- **Status, sectioned by base.** Support > Status groups everything under `== <base> ==`:
  - the commander's tankers and AEW&C (under the base they serve, else their squadron's);
  - the F10 tankers and the JTACs (under the nearest own base);
  - each with its `#n` (for `tanker #2`), radios (`TACAN 52Y TK2 | 251.500 AM`), station, altitude and time left.

  It ends with "By map mark, any time": which F10 tankers are ready, up or shot down; JTACs up of 2; the strike and marker cooldowns. The JTAC status is grouped the same way.
- **F10 tankers.** Each side can have one boom, one drogue and one IL-78M tanker at a time.
  - **Types.** Boom and drogue come from the faction's tankers (KC-135 boom; KC-135 MPRS, KC-130, IL-78M, S-3B drogue). The IL-78M (the IL-76 tanker, drogue) is there for every faction (`shop.tanker.il78`). Red in the three test campaigns has only the IL-78M.
  - **Start.** It starts in the air 2 NM short of the mark, on the racetrack from the mark: no numbers is an orbit, one number a heading with a 30 NM leg, two numbers heading and leg. Altitude is Foothold's (boom FL160, drogue and IL-78M FL180) unless the mark says `FLxxx`; 286 kt; unlimited fuel.
  - **Radios.** Its own TACAN and frequency:

    | | Boom | Drogue | IL-78M |
    |---|---|---|---|
    | Blue | 41Y `TKB` / 241.000 | 42Y `TKD` / 242.000 | 43Y `TKI` / 243.000 |
    | Red | 71Y / 271.000 | 72Y / 272.000 | 73Y / 273.000 |

  - **Not the commander's.** It has no squadron and no package, and the commander's tankers fly as before.
  - **Visible.** Unlike Foothold's it is visible and can be shot down (`shop.tanker.invisible` / `immortal`). Shot down: "is down", and another one can be requested 15 min later.
  - **Control.** F10 Campaign > Support > <tanker> controls:
    - Info;
    - Racetrack: Orbit, or Hot hhh > leg, at its present station;
    - Altitude (Foothold's FL140-200 / FL160-220) and Speed (220-340 kt);
    - Send home.
  - **Moving it.** The same mark again moves it (`tanker boom 200 20`); `tanker 090 30` moves the nearest tanker of the side, `#n` or a callsign picks one. The commander's tankers stay map-mark only.
  - **Shown.** Its racetrack is drawn for its own coalition, and the Support list shows it.
  - **Restart.** It does **not** come back after a restart (owner). Older saves that list F10 tankers are cleared.
- **"You are near the tanker"** (idea 34, Foothold's proximity watch). A pilot of the side who comes within 5 NM of any tanker of his side (F10 or the commander's) is told, once, its TACAN, frequency and altitude. He is told again after being more than 10 NM away. Checked every 10 s; helicopters are not told.
- **Cruise missile strike** (idea 32). A `strike` mark on the target.
  - **Targets.** One missile at **every enemy within 5 km of the mark** (`shop.cruise.targetRadiusM`): enemy ground units (front groups and base defences) and enemy buildings and depots (statics found by `world.searchObjects`). Air defence comes first, then the nearest; at most 30 missiles (`shop.cruise.maxMissiles`). No enemy known within 5 km: "No enemy known".
  - **The ship.** A ship is placed out of sight on the nearest open sea, 30 to 1000 km from the mark (searched in 20 km rings, 16 bearings; the spot and 2 km around it must be water). It is hidden on the map, invisible and immortal. It gets one FireAtPoint per target, 4 s apart, each one missile with weapon flag 2097152 (MOOSE ARTY's cruise missile flag). It goes 15 min after the last launch order.
  - **Messages.** The coalition is told how many missiles, at what (e.g. `SA-11 Buk LN 9A310M1 x2, T-72B x3`), the range and the time to the first impact (480 kt).
  - **Limits.** "No open sea within 1000 km" fires nothing. One strike per side every 30 min. The ship type (`shop.cruise.shipType`) is the Arleigh Burke for both sides: the stock DCS ships that fire land-attack missiles are American.
- **Smoke on a map mark** (idea 39). `smoke` or `smoke red|green|white|orange|blue` in a coalition mark puts smoke there (green by default), once a minute per player.
- **JTAC: called in at a map mark, Foothold's functions.** It no longer comes up on its own over each front.
  - **Where it goes.** A `jtac here` mark: the drone orbits over the mark. A ground JTAC (factions without a JTAC aircraft) stands at the mark.
  - **How many.** Up to 2 per side (Foothold's number); a third replaces the oldest.
  - **What it sees.** The front groups and, through `world.searchObjects`, every other enemy ground unit in range and in sight (base defences).
  - **Menu.** F10 Campaign > Support > "JTAC n: 12 km NE of Anapa":
    - Target report (Foothold's: type, moving north bound, code, DDM, DMS, MGRS, altitude) and the 9-line.
    - Next target: a random other one.
    - Select target: the list of what it sees, 9 per page and "More"; a pick is kept until it dies.
    - Smoke on target: 50-100 m off, "the T-72B is 70 m north of the smoke". Smoke colour: orange by default.
    - Flare on target (20-40 m off), and Illuminate target.
    - Priority: SAM, armour, infantry, support. It is cleared, with a message, when no such target is in sight.
    - Laser code, dialled 1X__ > 1XY_ > 1XYZ.
    - Send home.
  - **After a kill:** "kill confirmed", and the next target 5 s later.
  - **Map marks:** `jtac flare`, `jtac 9line`, and Foothold's form `jtac-code:1688` are new.
  - **Kept from before:** a free respawn at its mark 15 min after being shot down (D2).
  - **No map marks, and higher (owner).** The coalition-only marks on seen groups (D1) are now off by default, because the fog of war shows those units anyway (`jtac.marks = true` puts them back). The drone orbits at 21000 ft instead of 15000 (`jtac.drone.altitudeFt`), so it is harder to shoot down; the Yak-52 keeps 5000 ft.
  - **JTAC menus on the F10 menu itself, and 100 kn indicated (owner).** Each JTAC's own menu ("JTAC 1: <place>": target report, 9-line, smoke, flare, illumination, laser code, priority and so on) sits right on the F10 menu, instead of under Campaign > Support; it comes with the JTAC and goes with it. The Support status page still lists the JTACs. The drone flies 100 kn indicated (`jtac.drone.speedKias`, was 120 kn true). DCS takes true airspeed in m/s, so it is converted for the orbit height with MOOSE's rule (`UTILS.IasToTas`, +1.7% per 1000 ft): about 136 kn TAS at 21000 ft, 108 kn for the Yak-52 at 5000 ft. Stubbed tests check the menu paths and the speed; not flown in DCS.
  - **When it leaves.** 10 min after the side's last player left, or when sent home or replaced. JTACs do **not** come back after a restart (owner), nor their codes; older saves that list them are cleared.
- **Tests.**
  - **New scenario `shop`:**
    - one Support menu with Status and Map mark commands, no Request support;
    - `help` (by menu and by mark) with every example;
    - `tanker boom 090 30 FL200` starting the tanker at once (radios, TACAN beacon, racetrack, altitude), and the same mark again moving it;
    - the status grouped by base;
    - the controls;
    - the IL-78M by `il76` from a helicopter crew;
    - "you are near" (once), and smoke by mark;
    - `smoke enemy`, `flare`, `illum` near enemies (and with none near);
    - the cruise missile strike (no enemy near, no sea, the ship, one missile per enemy unit and enemy depot within 5 km and none at our own or beyond, cooldown in the status, despawn);
    - a loss, sending home, an orbit from a mark without numbers;
    - after a restart, no F10 tanker.
  - **`jtac` rewritten:** `jtac here` at once, its menu under Campaign > Support, the status grouped by base, the Foothold functions, a JTAC by an enemy base seeing its defences, the oldest replaced, Send home; after a restart no JTAC and no saved JTAC state, then a new one and idle.
  - **Stubs:**
    - menu removal and menu paths;
    - statics in `world.searchObjects`, and every pushed task;
    - controller commands (beacon, fuel) and the last pushed task;
    - unit ids, signal flares, `world.searchObjects` for units;
    - player units in `coalition.getPlayers`.
  - **Timer counts:** +1 in the normal and air scenarios (tanker near).
  - **Result:** all 72 scenarios pass on Black Sea, Golan Heights and Syria North (`-j 3`).
- **Not run in DCS:**
  - whether DCS accepts the air-start tanker group (`task = "Refueling"`, group frequency, Tanker + Orbit race-track), and whether it refuels;
  - whether `ActivateBeacon` on the unit controller gives the A/A TACAN, and whether it survives a re-route (it is sent again 1 s after each move);
  - whether a hidden Arleigh Burke spawned by script fires Tomahawks on FireAtPoint with that weapon flag, for a red country too, whether it takes a new FireAtPoint every 4 s, how many it carries (DCS may run out before 30), and whether the missiles fly on after the ship is removed 15 min after the last order (a 1000 km shot takes over an hour);
  - whether `world.searchObjects` finds base defences;
  - the drone's air start, orbit and lasing (as before);
  - whether DCS gives the player who placed a map mark on a dedicated server (the reply then goes to the coalition; the command still works);
  - the F10 menu size: each JTAC adds about 520 entries for Foothold's digit dial, and each F10 tanker about 60.

**Commanders react to players and remember their losses: ideas from the new Foothold, Pretense and AIEN resources.** **Not run in DCS**; stubbed tests only. Runtime only: refresh or rebuild the runtime, no reconversion needed. What was taken, what was left out and why: [docs/research/commander_features_foothold_pretense.md](research/commander_features_foothold_pretense.md). No code was copied (Foothold has no licence; Pretense asks that modified versions are not shared), and MIST is not loaded, so MIST and MOOSE are never mixed.
- **Player pressure** (Foothold's reactive red, for both sides; `commander.pressure`).
  - Every 2 min, each enemy player in the air adds 3, 2 and 1 to the three own bases nearest him within 90 NM. Players parked or in Combined Arms do not count.
  - The total is a threat in the defensive plan (×5, at most 60).
  - A base at 10 or more that has enemy fighters among it gets **one more BARCAP round** for 25 min and an urgent replan. Four fighters over one base reach 12. Then there is a 25 min cooldown.
  - Log: `commander red: enemy players press <base> (pressure 12: fighters 12, strikers 0); one more CAP there for 25 min`. The plan line ends `n bases under player pressure`.
- **Loss memory** (Foothold's battlefield intelligence; `commander.memory`; saved).
  - Each side counts the packages it sends into each target area (the base the target belongs to), and the aircraft it loses there. The cause comes from the kill event: an enemy aircraft, ground fire, or unknown when no kill event came. A kill event that arrives after the loss corrects the cause.
  - The numbers fade with a 45 min half-life; an area with no news for 3 h is forgotten.
  - **Escorts.** A package into an area that cost at least 0.34 aircraft per sortie (counting at least 3 sorties) gets a fighter escort (losses to aircraft) or a SEAD escort (losses to ground fire), even where Retribution's threat circles would send none. If no escort is free, the package flies anyway. The plan line ends `n escorts from loss memory`.
  - **Convoys.** The share of trucks lost on the worst road into a base (×40) is a threat in the defensive plan, so that base can become the defensive priority (CAP, repairs and supply first).
- **Hunters** (Foothold; `commander.hunter`).
  - **Trigger.** An enemy player who has 8 ground or 4 air kills in one life has, at each further kill, a 25 % chance of being hunted.
  - **The hunters.** A pair of fighters from the nearest BARCAP or interceptor squadron 30 to 200 NM away flies a MOOSE intercept on his group. They are the squadron's own aircraft and count against the side's aircraft budget.
  - **Limits.** One hunt per life, at least 30 min apart; helicopter pilots are not hunted. The hunt is called off when his unit is gone (he dies or leaves it) or another player takes it.
  - His coalition gets "the enemy is scrambling 2 ... to hunt you down. Watch your six." Log: `air: red sends 2 MiG-29S from <base> to hunt <name> (n NM away)`.
- **Artillery fires at what the line sees** (AIEN fire missions; `ground.artillerySpot`). A battery fires at the enemy group of its front that one of its own line groups can see (line of sight, within 6 km). Only when nothing is seen does it fire at a random point on the enemy line, as before.
- **Counter-battery** (AIEN; `ground.counterBattery`). A battery that fires is located by any live, powered enemy SAM or EWR site within 50 km. The nearest enemy battery within 25 km answers at its position about 160 s later (±35 %, on the next front tick), with a 70 % chance. Log: `ground: counter-battery: red artillery of <base> answers blue artillery 14.2 km away (located by <site>)`.
- **Losing-side income boost** (Pretense's loss compensation; `economy.lossCompensation`).
  - A side whose share of the land bases has fallen below its share at the campaign start gets (start share − share now) × 1.25 more income per turn, at most +15 %.
  - Pretense measures from 50 %. In all three test campaigns that would have given blue +10 to 15 % at turn zero, only because red has more bases by design, so ours is measured from the start.
  - The turn line shows it: `blue income 132.0 (+12 % losing-side boost)`.
- **Tests.** New stubbed scenario `reactions`; all 69 scenarios pass on Black Sea, Golan Heights and Syria North.
  - The stubs gained player aircraft types (fighter, helicopter, parked, Combined Arms) for `coalition.getPlayers`, an optional line-of-sight rule, the aim point of each fire mission, and MOOSE `AUFTRAG:NewINTERCEPT`.
- **Untested in DCS:**
  - whether the hunters' intercept takes off and engages a player's group (MOOSE adds a player's group to its database at birth);
  - whether `getDesc().attributes` tells fighters apart for player units on a dedicated server;
  - the frame cost of the line-of-sight checks (at most one per battery and enemy group per 2 min);
  - whether batteries 15 to 25 km apart are in each other's range (DCS does not fire when out of range, but the log still says it answered).

**Player helpers on the F10 menu and map: tanker radios, tankers moved by map mark, a JTAC over each front.** Owner picked ideas 10, 1, 9 and 2 of [docs/research/f10_qol_ideas.md](research/f10_qol_ideas.md) and answered D1-D4. **Not run in DCS**; stubbed tests only. Runtime only: rebuild or refresh the runtime, no reconversion needed. New modules `rc_marks`, `rc_support`, `rc_jtac`.
- **Tanker and AEW&C radios (idea 10).** Until now no tanker or AEW&C had a TACAN or a set frequency, so players could not find them.
  - Each tanker squadron of a side gets its own A/A TACAN and UHF frequency, each AEW&C squadron its own frequency. They are numbered in squadron order, so they stay the same across restarts:
    - blue tankers: TACAN 51Y up, 251.000 AM up in 0.5 MHz steps, morse `TK1`, `TK2` and so on;
    - red tankers: 61Y and 261.000;
    - AEW&C: 255.000 (blue) and 265.000 (red).
  - rc_air puts them on the mission (`AUFTRAG:SetTACAN` / `SetRadio`); MOOSE switches them on when the flight starts the mission.
  - New **F10 Campaign > Support (tankers, AEW&C)**. For each tanker and AEW&C it lists callsign, type, boom or probe, TACAN, frequency, station (bearing and distance from the nearest own base, flight level), and minutes left or time to launch. The coalition also gets a message when one is airborne.
- **Map-mark commands (idea 1).** Players type into an F10 map mark set to their own coalition; `help` lists the commands.
  - A mark whose first word is not a command (a player's own note) is left alone.
  - A handled mark is removed, and the answer goes to the player's group.
  - Marks set "for all" are not obeyed, so the enemy cannot read them.
- **Tankers moved by map mark (idea 9).**
  - **The command.** `tanker`, optionally with a heading, leg, altitude and which tanker: `tanker 090 30 FL220`, `tanker boom`, `tanker #2`, `tanker Shell`. The nearest matching tanker of the side flies there.
  - **Who may move it.** A player in an aeroplane, not a helicopter. Owner D3: **anywhere**; there is no stand-off from the front or from SAMs. Cooldowns: 10 min per tanker station, 5 min per player.
  - **How it moves.** A flying tanker gets a new `AUFTRAG:NewTANKER` at the mark on the same flight group, and its old mission is cancelled. MOOSE does not move a running tanker orbit by itself. A tanker that has not spawned yet is moved as soon as it is airborne.
  - **The station is pinned for that base.** The next AI tankers for the base fly the player's racetrack for 6 hours (`tankerMarks.pinHours`), or until `tanker reset`. The pin is saved, so it survives a restart.
  - **On the map.** Owner D4: the pinned racetrack is drawn for the own coalition only: two lines, both ends, and a label with the TACAN and who set it.
  - **When the tanker dies.** A tanker shot down on a pinned station drops the pin, and the coalition is told who had set it.
  - **What it does not move.** The commander still decides when tankers fly. The tanker's escort stays on its old HAVCAP racetrack.
- **A JTAC over each front (idea 2).**
  - **Where and when.** Each side whose faction has a JTAC (Retribution `has_jtac`) gets one per front, up to 3, with the main effort first. It comes on station while a player of the side is in a slot and goes 10 min after the last one leaves.
  - **Drone or ground.** A drone of the faction's JTAC type (MQ-9 Reaper; red factions with a `Yak-52` fly it at 5,000 ft) orbits 5 km behind our line at 15,000 ft and sees 12 km. With `jtac.kind = "ground"`, or a faction without a JTAC aircraft, it is a recon vehicle on a good spot 2 km behind our line (6 km reach); it moves up when the line moves 2 km.
  - **It can die.** It is visible and can be shot down, unlike Retribution's and Foothold's. Owner D2: it comes back free 15 minutes later (`jtac.respawnSeconds = 900`).
  - **Lasing.** It lases on its own: a laser spot and an IR pointer stay on the best unit it can see (air defence, armour, artillery, other, infantry). It follows a moving target and moves to the next one after a kill, with a coalition message.
  - **Default codes.** 1688, 1687 and 1686 per front.
  - **F10 Campaign > JTAC.** Status; per JTAC a 9-line report (IP, elevation, description, MGRS and lat/long, mark, friendlies from our own line, egress, air defence in sight), next target, smoke (red, 60 s cooldown), illumination, priority, and laser code. The code is saved per front.
  - **Map marks.** `jtac 1511`, `jtac smoke`, `jtac illum`, `jtac next` and `jtac report` act on the nearest JTAC. A code set by mark is announced with the player's name.
  - **Marks on what it sees.** Owner D1: every enemy group it sees also gets a **coalition-only** F10 mark, for example `JTAC Axeman 1: T-72B x3, seen 14:32`. The mark moves with the group and goes 10 min after the last sighting; there are at most 12 per JTAC, air defence first. These are the only unit marks the script draws.
- **Tests.** New stubbed scenarios `support` and `jtac` (plus a ground-JTAC run); the stubs gained map-mark events, `Spot`, smoke, illumination, coordinates, air groups and MOOSE `SetTACAN`/`SetRadio`/flight groups.
- **Untested in DCS:**
  - whether a flying tanker really takes the new mission when the old one is cancelled (the fallback would be a raw `Orbit` task);
  - the drone's air start and orbit, and whether DCS accepts its group table (payload, `AFAC` task);
  - lasing seen from a cockpit;
  - whether `event.initiator` is set for mark events on a dedicated server (without it the answer goes to the whole coalition, and with `who = "pilots"` the move is refused);
  - TACAN and radio switching on through MOOSE.

**Both sides set up forward FOBs and motorpools, and a FOB has helicopter pads.** Not run in DCS. Runtime only: refresh the runtime, no reconversion needed.
- **Red never set one up.** An emplacement needed its full cost in the budget. Retribution's AI spends its money at turn zero, and the first income comes 6 hours later, when the mission restarts. In The Falcon Went Over the Mountain red started with 0, so only blue ever built. Now an emplacement is paid if there is money, like air defence repairs, and never puts a side into debt. The log line says what was paid (`cost 60, paid 0`).
- **Helipads.** A forward FOB gets `dress.fobPads.count` (2) `SINGLE_HELIPAD` statics, the type Retribution uses for FOB pads.
  - **Placement:** 45 m apart, 190 m to the side of the supply point, on the side away from its command post. They are fitted to the ground like the rest of the site: flat ground, no water, road or map building.
  - **Country:** the FOB's own side. DCS lets no one use a neutral pad until it is captured. DCS auto-capture is off on each pad, so the enemy cannot take one; the pads go when the FOB is overrun or destroyed.
  - **The dressing cap never drops them.** Before this change, Falcon reached the 700-object cap, so a new FOB's command post was left out.
  - **Existing FOBs get their pads** at the next mission start.
- **Not done:** the AI does not base or land helicopters at these pads yet; the pads are there for players and for show. Untested in DCS: whether `coalition.addStaticObject` takes a heliport with these fields.

**Strike targets stand out on the F10 map without hiding it.** Not run in DCS. Runtime only: rebuild the runtime, no reconversion needed. Design: [docs/research/target_map_markings.md](research/target_map_markings.md), section 5a.
- **What changed.** The 4.4 km red pictograms are gone. They overlapped into one blob wherever sites were closer than 4.4 km, which is half the sites in Golan.
- **What each site now gets:**
  - a dashed amber **site ring** around its target buildings;
  - a **label** in the owner's colour, e.g. `BONGO - fuel depot - 3 of 4 standing`;
  - an amber **box around each living target building**. The box is removed the moment the building dies, and the label counts down in place (`setMarkupText`).
  - Site dressing (`RC|D|`) and ordinary map buildings get no box, so pilots can see which buildings count. Targets that *are* map buildings (Golan has 16) get a box from their trigger zone.
  - A destroyed target map building updates only its own site. Before, every destroyed map object (trees and houses included) re-checked all sites and scanned every campaign unit; now it scans only the target map buildings.
- **Theatre zoom.** Optional **plates** (`draw.plates`, on by default): a 1.2 km amber square with the category pictogram and the status (orange with a slash = damaged, grey with a cross = destroyed). They are placed off the site, clear of other plates, rings and airfields, with a leader line.
- **Visibility.** The ring, label and plate are for everyone (pillar 5). The boxes follow `draw.targetDetail`: `"all"` (default), or `"enemy"` for only the side attacking the owner.
- **Cost.** Syria North: about 400 markups with plates off, about 720 with plates on. The count falls as buildings die. A death costs 2 DCS calls.

**Realistic sites: statics and fortifications around strike targets, motorpools, FOBs and roadblocks.** Not run in DCS. Needs a reconversion (new data fields `layouts` and `meta.dressCountry`, new runtime). Built from the research in [docs/research/strike_target_layouts.md](research/strike_target_layouts.md).
- **What it adds.**
  - Retribution's building targets keep their own statics exactly where they were and get a kit around them:
    - all except comms: a gate (closed boom, sandbags, a guard hut) on the road side and corner posts;
    - ammo depots: revetted ammunition stacks;
    - fuel depots: a berm of revetments around the tanks and a tanker truck;
    - factories: civilian trucks, containers and wood;
    - warehouses: pallets under a net, a forklift and a truck;
    - power: transformer boxes and a generator;
    - comms: a generator and sandbags;
    - command centres and FOBs: a command post's vehicles, nets and tents.
  - RC's own sites, with red and blue variants:
    - **Motorpool:** a vehicle park of two rows. Within 12 km of the line it spreads out 4x and drops its gate.
    - **FOB:** a supply point with bermed fuel bladders, revetted ammunition, trucks, tents and a dugout, plus a command post 230 m away.
    - **Roadblock:** a checkpoint on the road with cones, a chicane of barriers, hedgehogs, wire, an open boom and a guard hut. Its two live vehicles watch the approach from off the road.
- **What it does not change.**
  - **Unscored:** dressing spawns under a neutral country (`meta.dressCountry`, United Nations Peacekeepers unless a side uses it) with names `RC|D|<site>|<slot>`. It is in no objective, so kills, income, player stats and AI strike aim points are exactly as before. A destroyed dressing object is no campaign death.
  - **No AI:** parked vehicles are static objects. A roadblock still has its 2 live vehicles and an emplacement its 3-4 live trucks, now standing in their layout off the road instead of on it.
- **Fitting** (`rc_dress.lua`), once per site, then saved in the campaign save (`S.dress`), so a restart reuses it without terrain calls:
  - The site turns so its front faces the nearest road within 400 m. A checkpoint lies along the road, its far end toward the own base, its barriers at least 1 m past the road edge, with the boom open, so the side's own convoys pass. Road width is probed with `land.getSurfaceType`.
  - Every cluster of rows (a bladder and its walls, a vehicle and its net, the gate) is checked: no water, runway or road under it (except the road-side rows); slope at most 5 % along either side for buildings, containers and walls (they do not tilt) and 15 % for the rest; no map building nearby (`world.searchObjects`); no overlap with the targets or with what was placed before.
  - A failing cluster is shifted up to 18 m. If it still fails it is dropped. A site that loses more than 40 % is tried mirrored.
  - Destroyed dressing is saved and comes back as a wreck.
- **Cost.** Kits spawn after everything else is up, 12 objects every 0.5 s. They are capped at `dress.maxStatics` (700), with 200 of those kept for motorpools, FOBs and checkpoints.
  - On the stubbed runs: Black Sea 392 statics + 90 parked vehicles on 42 sites, Syria North 538 + 87 on 72 sites (it reaches the kit cap), Golan Heights 325 + 73 on 39 sites.
  - No live units are added.
- **The converter** checks every template type against pydcs (all 63 found), exports their footprints, and gives parked vehicles their Mission Editor category (`Unarmed`, `Armor`).
- **Untested in DCS** (research 4.6):
  - **Static-vehicle category:** whether `coalition.addStaticObject` takes the ME category for a vehicle type. The runtime tries it, then `"Vehicles"`, and logs which worked (`dress: parked vehicles spawn as statics with category ...`); if neither works, parked vehicles are left out.
  - **Boom barriers:** which way the arm swings.
  - **Map-building search:** whether `world.searchObjects` reports trees as scenery, and what it costs. If forests empty the sites, set `dress.avoidScenery = false`.
  - **Road width:** whether `getSurfaceType` reports ROAD on every road class.
  - **Convoys:** whether they pass a checkpoint without slowing.
  - **Neutral statics:** how AI and the DCS scoreboard treat them.
  - **Performance:** frame time with about 500 more statics.
  - The start log has a `dress:` summary line with sites, objects, dropped clusters and map-building checks.
- **Stubbed tests:** a new `dress` scenario, and 57/57 pass on Black Sea (reconverted), Syria North and Golan Heights (the older data gets the layouts injected by the harness). The scenario checks:
  - the neutral country, and no dressing in the campaign's name table;
  - no overlaps with targets or between rows;
  - a checkpoint with its barriers off the carriageway and its vehicles in place, rebuilt at a redeploy;
  - a motorpool and a FOB with trucks in their layout and a command post; a motorpool wiped out takes its dressing with it;
  - a dressing loss is not a campaign death and stays a wreck;
  - water, a 10 % slope and map buildings drop clusters, and a road to the east turns the site east;
  - the cap holds;
  - a restart reuses every saved fit.

  Every other scenario also passed with dressing switched on, except four that count every object in the world (the dressing raised their totals).

**Faster tests, and a faster commander planner.** The planner change needs a reconversion to reach a mission.
- **Where the time went.** The suite took about 7 minutes for three campaigns (Black Sea 197 s, Syria North 191 s, Golan 34 s). A profile showed two things:
  - The commander's planner did most of the work in every scenario, because it replans every 10 to 15 simulated minutes. Inside it, `addUnique` searched the growing `threatening`/`detecting` lists for every enemy air defence and every candidate task, so a planning pass grew with the square of those lists. `canFly`/`bestSquadron` re-checked every squadron's tasks thousands of times per pass.
  - The DCS stub's `Group:getUnits` and `destroy` scanned every unit in the world on each call.
- **Planner (`rc_commander.lua`), same decisions, less work:**
  - Membership sets for `addUnique`/`contains`, rebuilt whenever the list's length changes, so a list changed elsewhere is never answered wrongly.
  - `canFly` answers and per-side, per-task squadron lists are kept for one planning pass (`C.clearFlyCache` in `C.beginPlan`).
  - The aggressiveness term is computed once per call in `routeBlockers` and `targetAreaOk`, and the distance there is inlined.
  - Checked by running the old and new planners side by side on Black Sea for 12 simulated hours, with the same random seed and one package per slice: identical log output, 28 % less time. This also takes load off the DCS server's planning slices.
- **Stub:** units are indexed by group (`STUB.unitsOf`), including units a test adds directly.
- **Repeatable runs:** `math.random` is C `rand()`, shared by every Lua VM in a process, so a scenario's dice used to depend on which scenarios ran before it. Every test server now seeds it (`RC_SEED`, default 1). Planning slices are still cut by CPU time (`os.clock`), as in DCS.
- **Harness options:**
  - `-k name,name` runs only those scenarios (`--list` names them; `RC_ONLY` still works).
  - `-j N` runs scenarios in N processes (default 1, the lightest on the PC).
  - Each line shows its time, and the summary shows the total.
- **Result:** 54/54 on the same three campaigns in 221 s on one process (was about 422 s), or 77 s with `-j 3`. Peak memory is about 60 MB per process; there was no memory leak to fix. The 422 s baseline may have been somewhat slowed by other test runs on the PC at the time.

**Mechanised infantry squads that move, and are picked up when their side falls back.** Not run in DCS. Needs a reconversion (new runtime only; the data file is unchanged).
- **Why the infantry stood still.** `G.spawnInfantry` gave every infantry group one waypoint at speed 0 (its spawn point), and nothing ever gave it another. Pushes moved only `front` and `reinforce` groups (`sideAtFront`), the line shift moved only `front` groups (`rerouteFront`), and the advance/retreat orders (`frontOrders`) went only to the vehicle slots in `deployFront`. So infantry stayed where it spawned, 0.9 to 1.4 km behind the line, until the next turn's redeploy. Helicopter-borne troops had the same single waypoint. The converter's export (`factions.*.infantryUnits`) was fine.
- **Squads ride in their carriers.**
  - Every IFV or APC group of the line or a reinforcement brings a squad of the faction's own infantry. This follows Retribution's `flotgenerator.py`, which puts an infantry group next to every IFV/APC group.
  - A squad is `ground.infantrySize` (6) soldiers: riflemen and, from four soldiers up, one MANPADS gunner if the faction has one. Mortars are left out.
  - While mounted the squad is only a number on its carrier group's record. It has no DCS units, so it costs nothing in the live-unit budget.
  - A reinforcement drives up the road with its squad inside.
- **Getting out and advancing.**
  - When a carrier is within `squads.dismountAt` (600 m) of where it was sent, the squad is spawned 30 m in front of it.
  - The squad walks at `squads.footSpeed` (3.5 m/s) to its own place, which is closer to the line than the vehicles: 0.9 to 1.4 km behind the line when holding, 300 m short of it when attacking (`standoff.INFANTRY`).
  - It walks on with every push. When the push reaches the enemy base it walks into the base, so infantry can take bases.
  - No squad gets out while its side is in RETREAT.
- **Pickup when the side falls back.**
  - A pickup starts on any of three triggers: the side goes to RETREAT, the line falls back more than `squads.fallBack` (1 km) past the squad (an enemy breakthrough), or the squad's base is lost.
  - Carrier and squad are both sent to the point between them, and sent again each live tick as they close.
  - Within `squads.pickupRadius` (250 m) the infantry group is removed and its survivors ride again. The carrier then goes to its retreat point (RETREAT) or back to its place in the line.
  - If the carrier has not reached the squad within `squads.pickupTimeout` (15 min), it leaves without it and the squad walks.
- **Carriers that die (the rule).**
  - Riders in a carrier group that is wiped out die with it.
  - A squad on foot whose carrier group is gone stays on foot. It walks back with its side, and is lost (cut off) when:
    - it stands more than `squads.cutOff` (2.5 km) beyond its own line,
    - its base or front is gone, or
    - it was being withdrawn from a lost base.
- **A base is lost.**
  - Carriers with a squad out do not vanish in the redeploy. They become `withdraw` groups: they pick up their squad, drive to the base the side falls back on (the same base the vehicles go to), and leave the map when they get there.
  - Withdrawing groups neither take nor hold a base in the capture check.
  - Squads with no carrier are cut off. With no base to fall back on, everything is lost.
- **Manpower, saved.**
  - Each base keeps a pool of soldiers (`cp.infantry`, in the save): one squad per IFV/APC it owns. It regrows `squads.regrowPerTurn` (25 %) of that per turn.
  - Squads are drawn from what is not already out. Every dead soldier comes off the pool. Picked-up and withdrawn soldiers stay in it.
  - So a restart redeploys exactly the soldiers the base still has: a squad picked up with 4 of 6 men does not come back as 6.
  - On a capture the pool goes with the vehicles, minus those cut off.
  - An older save without the field starts the pool full. Helicopter-borne troops are extra and do not use the pool.
- **Caps.**
  - Squads are not line groups: `maxGroupsPerSidePerFront` and `maxUnitsPerGroup` are unchanged and do not count them.
  - The new `squads.maxPerSidePerFront` (3) limits squads per side and front, so at most 18 soldiers per side and front are on foot. The old fixed infantry was 2 groups of 6.
  - `ground.infantryGroups` is gone: a side with no IFV/APC at a front gets no infantry there, except by helicopter.
  - No new timer: the squads run in the existing ground live tick (`ground.liveSeconds`, 120 s), so a dismount or pickup can lag by up to 2 minutes.
- **Why despawn and respawn, not DCS embark tasks.** `EmbarkToTransport`/`Embarking` are documented and dependable for helicopters. For ground carriers they depend on per-type transport setup and fail silently on many types. A number on a record is deterministic, saves trivially, and needs no MOOSE. No MOOSE is used here.
- **Stubbed tests:** 54 of 54 scenarios pass on Black Sea (bs_new), Syria North and Golan Heights. The new `squads` scenario covers:
  - squads arriving mounted, with no soldier on the map; staying in 3 km short of their place and while retreating; getting out next to the carrier at their place, with the faction's own types and no mortars;
  - the advance on foot with a push (more than 1 km farther forward, at foot speed);
  - pickup on RETREAT (both sent to one meeting point, not picked up before they meet, survivors back in, the carrier withdraws) and pickup when the line falls back;
  - a dead carrier: the squad walks on, walks back on RETREAT, and is lost when an enemy breakthrough moves its line back past the cut-off distance; riders die with a wiped-out carrier;
  - a base loss: the carrier picks up its squad, the soldiers move to the fallback base, and the carrier drives there and leaves;
  - save and restore: a squad picked up with 4 of 6 men; after the restart the pool is the same and no more soldiers are out than the base has.
- **Not tested in DCS:**
  - whether DCS infantry follows the routes at 3.5 m/s over real terrain;
  - whether carriers and squads actually meet at the meeting point (a carrier that cannot reach its squad leaves it after 15 min);
  - how a dismount 30 m in front of a moving carrier looks;
  - the performance cost of the extra infantry units.

**Player-count scaling of the AI air war.** Not run in DCS. Needs a reconversion (new runtime only).
- Every 60 s the script counts the people in a unit on each side (`coalition.getPlayers`). A higher count is used after 2 minutes (`scaling.riseSeconds`), a lower one after 10 (`scaling.dropSeconds`), so slot switching and a crash-and-respawn do not swing it.
- Factor per side:
  - nobody on the server: ×0.5 for both (`emptyFactor`);
  - under 4 people (`minPlayers`): ×1.0, the normal caps;
  - from 4 on: 1 + 0.1 per enemy player (`perEnemyPlayer`), at most ×1.5 (`maxFactor`). A side's own players do not change its own AI.
- What scales: attack package slots (`maxActivePackagesPerSide` minus the AEW&C/tanker slots), `maxCapPackagesPerSide`, `maxAircraftPerSide` and `maxExtraFlightsPerSide` (helicopter CAS and troop lifts). Not scaled: AEW&C and tanker slots, supply flights and long hauls, the ground war, air defence, the economy. The commander's air posture still applies on top.
- When a factor rises, the side replans at once to fill the new slots. When it falls, nothing is cancelled or despawned: new launches wait until the side is under the cap.
- Log: `scaling: N blue and N red players online; blue air x1.0 (4 attack, 2 CAP, 24 aircraft, 2 helicopter flights); red air ...` on every change. F10 Campaign > Status shows `AI air activity: enemy x.., ours x..`. Not saved: worked out again after each restart.
- Stubbed tests: a new `scaling` scenario, 51/51 on Black Sea, Syria North and Golan Heights. It covers the empty server, 2 players (×1.0), 4 blue (red ×1.4: 6 attack, 3 CAP, 34 aircraft), 2 + 2, 12 blue (red held at ×1.5, packages within the cap), the rise and drop waits, a fall that cancels nothing, and switching it off. The older scenarios run with scaling off so their counts stay at ×1.0. Whether the commander actually fills the extra slots depends on its targets and free squadrons; that was not measured.

**Unlimited aircraft at airfields, so players can fly mod aircraft.** Not run in DCS. Needs a reconversion.
- Every owned airfield, FOB pad and ship warehouse in the `.miz` now has unlimited aircraft (new converter switch `--aircraft`, default `unlimited`). DCS then offers every aircraft installed on the server, mod aircraft included. A fixed list could only name the stock types.
- Squadron counts are unchanged. They were never kept in the DCS warehouse: the script tracks them (`sq.owned`) and the MOOSE airwings. With unlimited aircraft the script no longer writes the DCS warehouse at start or on capture, and logs `airfield aircraft are unlimited`. MOOSE only adds aircraft to a warehouse that is limited, and an unlimited one never denies an AI spawn.
- Fuel stays limited and synced as before. `--aircraft limited` gives the old behaviour (24 of every stock type, `capture.playerAirframes`).
- Stubbed tests: 48/48 on Black Sea (reconverted, unlimited), Syria North and Golan Heights (earlier conversions, limited). A new check confirms that with unlimited aircraft no warehouse is written and no squadron count changes. The new Black Sea `.miz` has 32 of 32 warehouses unlimited.

**Owner's notes from the Black Sea run: long hauls by air, convoys from the infrastructure, squadrons move up.** Not run in DCS; stubbed tests below. Needs a reconversion (new runtime and one new data field).
- **Long hauls are flown.**
  - The road time of a supply convoy is its route length at `ground.convoySpeed` (14 m/s).
  - When it is over `logistics.maxConvoySeconds` (3600 s), the load is flown in instead, by helicopter or transport plane, from the stock of a rear base that can spare it. These count as supply flights.
  - `air.maxSupplyFlightsPerSide` went from 1 to 2, so long hauls do not wait behind the other supply flights.
  - With no aircraft free, the convoy drives anyway and the log says so. Bought vehicles always drive.
  - While a supply flight is on its way to a base, no convoy is sent there.
  - Log lines: `flown in to X instead of a N min drive` and `no aircraft free to fly supplies to X; the convoy drives (N min)`.
- **Convoys from the infrastructure.**
  - `logistics.convoyFromInfrastructure` (0.8) of supply convoys load at a living supply site of the sending base instead of at the base. Supply sites are ammo depots, factories, fuel depots, warehouses and derricks. The site kind follows the bigger part of the load.
  - The convoy starts on the nearest road to the site and joins the base road where it is closest.
  - Not used: a site 3 NM (`infrastructureMinDistance`) or less from the destination, or one more than 20 km farther from the destination than the sending base.
  - Convoys carrying bought vehicles still leave from the base.
  - The convoy log line now gives the start site, the road time and `from a supply site`.
- **Squadrons move up (`air.basing`).**
  - Every 30 min, per side, one idle squadron moves to the own base nearest the enemy that is at least 40 km closer than its own base.
  - That base must be one its aircraft can operate from: Retribution's `can_operate`, exported as the new `squadron.canOperateAt`. Older data falls back to airfields for planes, and airfields and FOBs with pads for helicopters.
  - The base must also have parking room and must not be one being secured.
  - **Planes never move to a base on an active front** or one with a damaged runway. Attack helicopters may. Tankers, AEW&C and transports stay put.
  - A squadron stays at least 2 h after a move. The aircraft appear at the new base instead of flying there.
  - Capture forward deployment follows the same rule: no planes move to a newly taken airfield while it is on the front.
- **Tests:** 48 of 48 scenarios pass on Black Sea (new data), Syria North and Golan Heights.
  - The logistics check covers:
    - supply sites: right base, more than 3 NM from the destination, none when the share is 0;
    - a convoy loading at a site;
    - long hauls flown when an aircraft is free, and driven when none is.
  - Results by campaign:
    - Supply sites usable: 72 on Black Sea, 99 on Syria North, 8 on Golan Heights.
    - Long hauls flown: 16, 10 and 6.
    - In Syria North, the test front's supplier has no site.
  - The air check covers basing: no plane to a front base, only usable bases, the full gain, no ship squadrons, tankers, AEW&C or transports, nothing again before the next check, and no forward deployment to a front airfield.
    - With the real settings, no squadron moves at the start of any of the three campaigns: no own base off the front is 40 km closer.
    - With a 1 km gain, 2, 2 and 1 squadrons moved, all within the rules.
    - A helicopter moving to a front base was not exercised.

**New factions: Modern Russia Stock and Modern NATO Stock.** Added as `modern_russia_stock.json` and `modern_nato_stock.json` in `dcs-retribution-dev/resources/factions`, with copies in `Saved Games\DCS\Retribution\Factions` for the Retribution app. Both use only units that ship with DCS and have no requirements. The "[CH]" units in them are the CurrentHill units built into DCS, not the mod pack.
- **Modern Russia Stock**, based on Russia 2010:
  - Added: Tor M2, Pantsir-S1, T-90M, BMPT Terminator, TOS-1A, Iskander HE and CM, Mi-26, 2S9 Nona-S, BM-30 Smerch, and the Project 22160 patrol ships.
  - Large SAM sites: the stock SA-10 and SA-11 only. Russia 2010's SA-17, SA-10B, SA-12, SA-20, SA-20B and SA-23 sites come from the High Digit SAMs mod. Without that mod, Retribution removes them from a new game anyway.
  - Dropped as outdated: BMP-1, BTR-80, SA-6, SA-9, the ZU-23 emplacement.
- **Modern NATO Stock**, the counterpart (US, UK, France, Germany, 2010s and 2020s):
  - Air defence: IRIS-T SLM, NASAMS (AIM-120C) and Patriot sites, plus Avenger, Linebacker, Gepard and C-RAM.
  - Ground: M1A2C SEPv3, M1A2, Leopard 2A5, Challenger 2, Leclerc, Bradley, Warrior, Marder, Strykers (including the M1130), M-ATV, MaxxPro and HMMWVs. Artillery: Paladin, M270 and all four HIMARS loads.
  - Air: A-10C, F-15C/E, F-16C, F/A-18C, AV-8B, Mirage 2000-5, Tornado IDS, B-1B, B-52H, AH-64D, Gazelle, CH-47F, CH-53E, UH-60A, SH-60B, C-130J and C-17. Support: E-3A, E-2D, KC-135 (both) and KC-130. Navy: Stennis, Arleigh Burke, Ticonderoga, Perry and Tarawa.
  - Left out because they need mods: F-22, F-35, Super Hornets, Growler, UH-60L and all "[CH] …" mod-pack units.
- **Checks:**
  - Both load in Retribution.
  - Every unit in their lists and in their SAM site groups is found, and none comes from `pydcs_extensions`.
  - Retribution's no-mods filter removes nothing from either faction.
  - A Black Sea conversion with Modern NATO Stock against Modern Russia Stock completed. The data has Tor M2, Pantsir, IRIS-T, HIMARS, BMPT and T-90M, and no high-digit SAM is placed.
  - Not run in DCS.

**Owner's notes from the Golan Heights test: the front, supply traffic, tanker and AWACS.** Not run in DCS; passes the stubbed tests (Black Sea, Syria North, Golan Heights).
- **The winning side now drives on to the base.** In the run, blue built up momentum all session, but its line moved only 4.4 km in 1.5 h and did not break through until the last minutes. A breakthrough needed the enemy line to be empty, and red's reinforcements still on the road from Golan North counted as holding it, with a new one on the way about every 10 minutes. Now:
  - only groups that have reached the line count;
  - a side breaks through and drives toward the enemy base when it outnumbers the enemy line by `ground.momentum.breakthroughRatio` (3 : 1) and leads it by `breakthroughLead` (0.2) of momentum;
  - contact slows the line less the more it outnumbers the enemy: half speed at parity, full speed at 3 : 1.
  
  Capture is unchanged: no defender left within the capture radius, at least one attacker inside. The log says `breaks through toward X (... km past the front, N units on the line against M)`, with `assaulting the base` once the push reaches it.
- **Supply moves during a session.**
  - Before: front bases used fuel and ammo once per 6-hour turn, every base started full, and a convoy only went out below 85 % supply, so a 2-hour session never saw one.
  - The front now uses its fuel and ammo every ground tick, at 3.0 t fuel and 1.0 t ammo per deployed vehicle and turn (was 1.0 / 0.3).
  - **Routine convoys:** a front base with room for a truckload below its storage limit (1.5 × target) gets a convoy every `logistics.routineConvoySeconds` (40 min) from a rear base that can spare it. These convoys go after any base that is actually short. The log marks them `(routine run)`.
  - **Front supply flights:** per side, every `logistics.frontAirSupplySeconds` (30 min), the front base with the most room gets a helicopter landing, or a transport plane drop at an airfield. The load comes out of the stock of the rear base the aircraft flies from, and only bases that are not on a front send one.
  - In Golan Heights the only transport helicopters are based at the two front FOBs, so there no supply flight can come from the rear and the convoys carry everything.
  - Supply flights now have their own limit, `air.maxSupplyFlightsPerSide` (one at a time per side). This covers the new ones, the air bridge, and flights to bases without a road. They no longer use the two `air.maxExtraFlightsPerSide` slots, which are kept for attack helicopters and troop lifts. The overall aircraft limit per side still applies.
    - Why: in the first test runs, Black Sea flew no attack helicopter in 12 hours. Its two front airfields now dip below the air bridge's 95 % all the time, so a supply flight was nearly always up. Its gunship squadrons also lift troops, so a troop lift took the other slot.
- **Supply trucks no longer capture bases.** Convoys and motorpool camps now count neither as attackers nor as defenders in the capture check. With convoys running all the time, a red convoy that had just left Damascus was still inside its capture radius when blue took the base, and red took it straight back. Before this change, any ground group counted.
- **Tanker and AWACS stations.**
  - Before: the planner put the tanker on the friendly base nearest the enemy (for blue, the Golan South FOB at the front) and the AWACS on the farthest. Both flew a fixed 40 NM racetrack heading 090 from there, which on Golan ran over the front.
  - Now `RC.air.supportStation` searches in rings around that base for a station where both ends of the racetrack are:
    - in own territory (the nearest base is own);
    - clear of every live enemy radar SAM by its range plus a margin;
    - clear of enemy bases and of the front line.
  - The racetrack runs across the threat axis (along the front). Settings are in `air.support`: tanker 50 km from the front, 60 km from enemy bases, 20 km outside SAM range, 30 NM leg; AWACS 80 km, 90 km, 30 km, 40 NM.
  - A station under a friendly SAM of at least 25 km range is preferred, even up to 40 km farther out, and flies without escort.
  - A station without SAM cover gets the package's two fighters as a **HAVCAP**: a CAP racetrack 25 km from the station toward the threat, for as long as the tanker or AWACS is up. Before, the escort only flew if the route to the base crossed an enemy airbase zone, and then over the base.
  - On the Golan data, blue's tanker from Golan South sits 40 km back from the base, 54 km from the front, under SAM cover. Its AWACS is 87 km from the front. Red's AWACS stations have no SAM cover, but red has no AWACS squadron there.
  - If no station is found within 300 km, the log warns and the aircraft orbits at its base as before.
- Tests:
  - `momentum`: one red unit left on the line against 16 blue: blue breaks through.
  - `logistics`: front use per tick, a routine convoy to a base at 95 %, one supply flight per side at most.
  - `air`: every station from every base is checked against enemy SAMs, enemy bases, the front and own territory. HAVCAPs fly racetracks.
  - The MOOSE stub now records tanker and AWACS racetracks.

**Player stats in real-world dollars (owner: "go get real world costs of the vehicles in dcs then use those costs for the stats system").** Not run in DCS; passes the stubbed tests (Black Sea, Syria North, Mozdok to Maykop).
- **Prices:** every kill is now worth the real-world cost of the unit destroyed, in US dollars of 2024. Each figure is converted from its source year with the US CPI-U (BLS annual averages) and, for roubles, pounds, euros, Deutsche Mark and Reichsmark, at that year's exchange rate. Results are rounded to three significant figures. Examples: T-72B $2.47M, A-10C $36.2M, MiG-29 $29.6M, Tu-22M3 $108M, a Nimitz carrier $8.2B, an ammunition depot $3M, an infantryman $20K.
- **Coverage and sources:** all 262 DCS types in the converted campaigns (`out/*/`) have a row of their own: aircraft, helicopters, ground vehicles, SAM and radar parts, ships, the 26 statics, plus a value per building category for map buildings. Each row keeps its source and how far it can be trusted:
  - `page`: read on the cited page while building the table, with the Wikipedia revision id. Mostly English and Russian Wikipedia infoboxes and article text, which cite GAO, the services and the press.
  - `reference`: a published figure, such as a USAF fact sheet, not re-read.
  - `derived`: a contract total divided by the units delivered, or a battery price shared out between launchers, radars and command post.
  - `estimate`: no public figure was found, so the price comes from a named comparable system. This covers most Soviet aircraft and radars and every building.

  Of the 278 rows in the CSV, 59 are `page`, 12 `reference`, 28 `derived` and 179 `estimate`. Another 36 rows are fallbacks per unit class and group, each the median of the priced types in it. The 686 Retribution unit types that no converted campaign uses yet take those fallbacks.
- **Files:** `docs/real_world_costs.csv` (the data with sources), `tools/build_costs.py` (CSV → `runtime/src/rc_costs.lua` + `docs/REAL_WORLD_COSTS.md`, and a check that every type in `out/*/` has a row), the new runtime module `rc_costs`. `RC.config.stats.costOverrides` changes one figure on a server. `stats.buildingTurns` / `stats.buildingValues` are gone.
- **Stats only:** budgets, income and procurement stay on Retribution's prices. No converter change: the existing worlds and saves keep working; `tools/refresh_runtime.py` puts the new runtime into a running mission.
- **Display:** value banked, best sortie and value lost are dollars everywhere (F10 My stats, Top 5, pay-out, loss and kill messages, log lines), written as `$850K`, `$12.3M`, `$4.50B`.
- **Old stats:** records written in Retribution points by the first pre2 builds have their value banked, best sortie and value lost cleared once at start (kill counts, sorties, landings, deaths and flight time stay). The log says `stats: n player records kept value in Retribution points`. Each record now carries `money = "USD2024"`, and the all-time file is format 2.
- **Save files:** whole numbers past 2^31 are now written with `%.0f`. Lua 5.1's `%d` goes through a C `long`, which is 32 bits on Windows, so a dollar total over $2.1 billion would have been written wrong.
- An enemy player's aircraft still counts as an air kill worth $0 (the earlier owner decision), although its type now has a price.
- Stubbed `stats` test: kill values match the cost table, money formatting, class/group fallback, `costOverrides`, the points-to-dollars migration, and a 13-billion total written correctly to a save.

**Player stats (owner request).** Not run in DCS; passes the stubbed tests (Black Sea, Syria North, Mozdok to Maykop).
- **Identity:** each player is keyed by UCID: `Unit.getPlayerName()` is matched to `net.get_name(id)` over `net.get_player_list()`, then `net.get_player_info(id, 'ucid')` (the calls MOOSE's own EVENT and NET classes make in the mission environment). Without a UCID (single player) the name is the key and the log says `stats: no UCID for player ...`. The last name seen is stored for display.
- **Pending kills:** an enemy campaign asset a player destroys while airborne goes on that player's pending list with its value. Credit comes from `S_EVENT_KILL`; when a campaign object dies without one, the player who hit it in the last 60 s gets it, and for buildings, which seldom report a kill, the player whose bomb, rocket or air-to-ground missile came down within 100 m in the last 30 s. Campaign assets: objective units (SAM, EWR, armour, ships, carrier), front-line and convoy groups, campaign AI aircraft, target buildings (statics and map buildings). No friendly fire, nothing neutral, nothing culled. An enemy player's aircraft counts as an air kill worth 0 (owner).
- **Values** (replaced by real-world dollars, entry above): ground units and ships took Retribution's unit price, aircraft their type's price (both already in the data file: `unitTypes.*.price`, from Retribution's unit data). Retribution prices no buildings, so (owner: "whatever would be most realistic") a building that earns money in Retribution is worth its income per turn (`game/config.py` REWARDS, exported as `incomePerStatic`) × 10 turns: factory 25, ammo, fuel and warehouse 20, oil 100, derrick 80, FARP 10. Buildings that earn nothing take a value next to the equipment they serve: power plant 60 and command centre 60 (as much as a SAM site's radar, since they keep the IADS working), comms 25, FOB 10, anything else 15. All in `stats.buildingTurns` / `stats.buildingValues`. No converter change: the existing Mozdok to Maykop world and save keep working.
- **Banking:** after `S_EVENT_LAND` at a base the player's side holds (airfield, FARP, FOB helipad, carrier or LHA, found by the place DCS reports or, for a helicopter on the grass, by the base's radius), the player must still be alive and on the ground 10 s later (`stats.bankDelay`), or leave the aircraft there within that time. They get a message with each asset, its value and the total. A touch-and-go keeps the list pending.
- **Lost:** death, crash, ejection, leaving the aircraft in the air (slot change, disconnect, or the unit vanishing; a 15 s sweep catches missed events), a landing at an enemy-held base, the mission ending in the air. The player is told each time. A landing away from any base keeps the list (owner: a helicopter that does not die gets paid once it is at a friendly base). The restart warnings now say to land and bank.
- **Score only** (owner decision): banked value never reaches `S.budget`.
- **Stats per player**, kept twice: this campaign (new save field `players`, older saves load with none) and all time (server-wide `Saved Games\DCS\Missions\Saves\RetroCampaign_players.lua`, written atomically with the campaign save, one `.1` backup per start; it survives a new conversion). Categories: value banked, air kills, ground kills, ship kills, structures destroyed, best sortie (value of one landing), and also sorties (takeoffs), safe landings, deaths, value lost (pending value forfeited), flight time. Kills count only once banked.
- **F10 Stats** in each player's own group, added when the aircraft is born (works with dynamic slots, removed when the player leaves): My stats (this campaign / all time), My pending kills, Top 5 this campaign and Top 5 all time for the first six categories.
- New `rc_stats.lua`; it gets events from the one handler in `rc_events` (first, protected on its own, so a dying object is valued before the state marks it dead). Settings: `RC.config.stats`. Log lines `stats: <name> banked n kills worth v at <base>` / `lost n pending kills`.
- Stub: `net`, player units, group menus and group messages. New stubbed test `stats`: kills banked on a friendly landing, lost on death, on an enemy-field landing and on leaving in the air; field landing kept then banked (helicopter); friendly fire ignored; top-5 order and ties; stats survive a restart and all-time stats survive a new world. The `normal` and `air` timer counts expect one more permanent timer (the stats sweep, every 15 s).

**Fewer aircraft (owner's first pre2 run: lag and a crowded sky).** The limits counted packages, not aircraft, and one attack package could be 10 to 14 aircraft (main flight, SEAD escort, escort, SEAD sweep, SEAD, sometimes a tanker). The `dcs.log` showed DCS's ANTIFREEZE warning rising from 7 to 30 a minute over 25 minutes. Now:
- `air.maxAircraftPerSide` (24): every campaign AI aircraft of a side that is queued or in the air (package flights, helicopters, transports) counts; a package that does not fit waits for aircraft to come home. `air.aircraftForExtras` (4) of it is kept for helicopter CAS, troop lifts and supply flights. CONSERVE posture: ×0.6, PRESSURE: +4. 0 = no limit.
- `commander.escortsPerKind` (1): at most one SEAD-type and one air-to-air escort flight per package (Retribution proposes up to three SEAD-type flights for one DEAD package; in MOOSE they all fly the same SEAD mission). 0 = as Retribution.
- `air.maxExtraFlightsPerSide` 4 → 2.
- Stubbed air test on Black Sea, two hours: peak 56 blue / 45 red aircraft up or queued before, 23 / 23 now; missions launched in the first two hours 52 → 24. The 30-minute `stats:` line now has `aircraft=<blue>/<red>`.

**Red flew only BARCAP (owner's Golan Heights multiplayer test).** For 80 minutes every red plan was "BARCAP n, 0 aircraft requests" while its front shaped against four Hawk sites. Cause: each DEAD on a Hawk was planned and then dropped because a SHORAD site (LOACH, CENTIPEDE, OPOSSUM) stood between Damascus and the Hawk. The no-package-past-a-live-SAM rule (`commander.avoidLiveSams`) marks the site in the way as a threat so it gets a DEAD first, but `DegradeIads` had already listed its targets for that planner call, so the SHORAD was never tried. The pass ended with nothing more to plan, and the next pass started from a fresh state and forgot it. Blue was not caught because nothing stands in front of its first targets. Su-24M, the posture and the Umbrella personality were not the cause (Su-24M and Su-17M4 both fly DEAD). Now a planner call that plans nothing but has found new SAMs in the way runs again (at most 8 times per pass). On the Golan data, red's first plan is now BARCAP 2 + DEAD 1 on the front SHORAD, and the Hawks behind it come next once it is dead. The planning log line ends with `, n targets wait behind live SAMs` when that happens, so a blocked plan no longer looks like an empty one. Stubbed `commander` test: a side with targets waiting behind live SAMs, DEAD-capable squadrons and no aircraft requests must plan a DEAD (it fails on the Golan data without the fix). Not run in DCS.

**An AEW&C near the front, with an escort (owner).** The land AEW&C was anchored at the base farthest from the enemy (as Retribution does) and its station searched outward from there, so it orbited far behind the front. It now starts from the friendly land base nearest the enemy, and both ends of its racetrack must be within `air.support.awacs.maxFrontNm` (100 NM) of the front line, or of an enemy base where there is no front. It keeps every other rule: in own territory, at least 80 km from the front, clear of live enemy radar SAMs. This AEW&C always gets its fighter escort, which flies a HAVCAP racetrack between the station and the threat, even under friendly SAM cover. Without free fighters the package is not flown and fighters are requested. If no safe station lies within 100 NM, it uses the nearest safe one and the log says `no safe AEW&C station ... within 100 NM of the front`. A carrier's AEW&C is unchanged. The station log line ends with `escorted (HAVCAP), within 100 NM of the front`. Stubbed `commander` test: a forward AEW&C has an escort and a station within 100 NM. Not run in DCS.

**Supply convoys no longer spawn on top of one another (owner).** Several convoys from the same base or supply site spawned at the same spot in the same moment. A convoy whose start is within `ground.convoySpawnSpacing` (1500 m) of a start used less than `ground.convoySpawnGap` (90 s) ago now waits in a queue. It starts at the first live tick after its slot (every 2 minutes), so it waits 90 to 210 s and convoys from one start leave about 2 minutes apart. The log says `starts in n s (another convoy leaves there first)`, then `queued convoy A -> B starts`. A waiting convoy counts against `logistics.maxConvoysPerSide`, and no second convoy is sent to its base. Its load is taken when it is queued. If either base changes hands before it starts, the load goes back to the sender. A convoy still waiting at a restart is not saved, and its load is lost. Stubbed `logistics` test: a convoy on a start used a moment ago waits, then starts at the first live tick after its slot. Not run in DCS.

### Version 0.3 pre-release 2: commanders (Retribution planner + Foothold director rules)

**Other findings from the Golan Heights multiplayer test** (about 1 h 47 min of mission time on a dedicated server, 6 players, 4 restarts, `errors=0` throughout). None of these fixes has run in DCS; they pass the stubbed tests.
- **FOB helicopter flights refused for lack of parking.** Each FOB pad is its own DCS heliport, and the FOB's airwing flew from the first one. An invisible or single pad has one parking spot, and MOOSE refuses any request for more asset groups than its home base has spots, air starts included (`WAREHOUSE:_CheckRequestValid`: "Not enough parking spots of terminal type 216 ... 1 < 2 necessary"). Any FOB flight of more than one group (more than 2 helicopters) was refused this way; at Golan South one flight never left. The airwing now flies from the FOB pad with the most helicopter spots (`AIRBASE:GetParkingSpotsNumber`), and a FOB flight is cut to what fits (`air: <side> <task> from <FOB> cut to n aircraft`). The "No free parking spot for asset" lines that remain are harmless: with air starts MOOSE spawns the flight in the air without a spot. Stub: pads have their spots (FARP 4, others 1) and the stub airwing refuses a request that does not fit, as MOOSE does.
- **Saves on a server that frees only `io` and `lfs`.** That server has no `os` (the log said `timers: no timing (os.clock is not available)`), and without `os` the save was written straight over the old file, so a crash mid-write left a broken save and the next start began from turn zero. Now the complete copy goes to `<save>.tmp` first and is emptied once the save is whole. At load a broken or missing save is taken from the `.tmp`, and a broken one (not a deleted one) from the backups `.1`..`.10` (`persistence: ... continuing from ...`). The same applies with `os`, where a crash between removing the old file and renaming the new one used to lose the save too. Deleting the save still starts again from turn zero. The all-time player stats file is read the same way. New stubbed test `crash`: half-written save without `os`, save removed before the rename, deleted save, broken save with a good backup.
- **Ejection reported as "killed".** DCS sends several events for one loss (unit lost, dead, crash, ejection, pilot dead) in no fixed order, and the first one decided the reason. Now they are collected for half a second and the most telling reason is reported once (ejected, then crashed, then killed); a slot change in that half second is not reported as "left the aircraft in the air".
- Log wording: a side whose line is still behind where it started now "wins back ground" instead of "gains ground" with a negative distance; a MANTIS without AEW&C says "no AEW&C squadron" instead of "AEW&C prefix nil".
- Not ours, for the server: Tacview fails every frame ("attempt to index upvalue 'tacview' (a boolean value)"), which is 2 million of the log's 2.1 million lines and was already happening in the mission before ours. It starts right after the DKS.WX weather mod in Tacview's folder loads. That mod also failed on 4,411 events. The server pauses at load and when the last player leaves, so the campaign only runs while someone is connected.

Retribution's HTN planner is still the base and still builds every package in its own order. New rules sit around it, taken from Foothold's director and applied to bases and fronts (no zones, pillar 3). None of this has run in DCS; it passes the stubbed tests.

- **Doctrine personalities** (`rc_personality.lua`). Each side gets one, best fit for its faction:
  - **AirLand Battle** (US/NATO, FM 100-5 1982, the 1991 air campaign): SEAD/DEAD, OCA and strikes on power, comms and fuel get the launch slots first; shapes longer; casualty-averse.
  - **Deep Battle** (Soviet deep operations, Cold War OMGs): CAS, BAI and convoy interdiction first; attacks at a lower force ratio; shapes briefly; holds a main effort longer; convoys pushed hard to it; artillery fires more; accepts losses.
  - **Pre-emption** (Israel: Operation Focus 1967, Mole Cricket 19 1982, the 1973 counter-attacks): OCA first, then SEAD/DEAD; fast decisions (short stance and main-effort holds); the strongest and longest counter-attack.
  - **Air Defence Umbrella** (Egypt 1973, North Vietnam, Serbia 1999, Iran): CAP and CAS first, few deep strikes and OCA; attacks only at a better ratio; prefers targets under its own SAM cover; one more CAP base; defence and its supply first; never "presses" with its air arm.
  - **Reconnaissance-Fire** (Russia from 2014): BAI and infrastructure strikes first; most cautious near enemy SAMs; slow, long holds; artillery fires most.
  - **Retribution** (neutral): every leaning off.
  The guess reads the faction's name, country and era (then its order of battle for generic task forces). Of Retribution's 134 preset factions, 68 get AirLand, 25 Umbrella, 14 Pre-emption, 12 Deep Battle, 9 Reconnaissance-Fire, 6 stay neutral (insurgents, Morocco, Peru). Black Sea: USA 2005 AirLand vs Russia 2010 Reconnaissance-Fire; Golan Heights: Israel Pre-emption vs Syria Umbrella; Syria North's two WRL task forces both AirLand. Override with `commander.personality = { blue = ..., red = ... }` or the converter's `--blue-personality` / `--red-personality`; the converter prints what `auto` picks. Log line `commander <side> (<faction>): personality <name> [<reason>]`.
- **Replans start from the live ATO** (`commander.planAgainstActive`). A replan used to re-plan BARCAP, DEAD, CAS and strikes that were already queued or flying; the duplicates were dropped later, but in the pass they had used up aircraft and could order aircraft for missions already covered. Now their targets, CAP stations and aircraft count as covered.
- **Stances stick** (`commander.stances`). A replan may raise a stance at any time but lowers it only after the personality's hold (40 to 90 min), on two passes in a row, and only when the force ratio is clearly below the held stance's threshold; a collapsed front retreats at once; the pass at each turn decides freely. The ±15 % judgement is rolled once per stance decision. Each change is logged (`stance X (was Y)`).
- **Air phase per front.** SHAPE/ASSAULT is now decided for each front from the radar SAMs over that front; assault packages wait only near a front that still shapes (`phases.areaRadius`, 60 km). One SAM no longer holds back CAS on every front.
- **Dark SAM sites are no threat.** A site with no power (IADS network) no longer blocks routes, keeps a front in SHAPE or draws DEAD before live sites; it stays a DEAD target, last.
- **Culled objectives are not planned against** (they used up aircraft in the pass before being dropped).
- **Front losses per front.** Losses were counted per base, so a base with two fronts had each loss counted in both battle results.
- **Main effort, scored** (`commander.mainEffort`): value, airfield, force ratio and enemy strength, own supply, enemy SAM cover, own SAM cover (Umbrella), a base just lost, the last three main efforts; weighted pick among the top 3. Held 45 min to 3 h of campaign time (× personality), switched only for a 1.35× better base on two passes. Saved (it used to be re-rolled at every mission start). Log: `main effort toward X (score n: parts)`.
- **Counter-attack** (`commander.counterattack`): a side that loses a base it still borders makes it its main effort at once, replans within a minute, and its front there skips SHAPE and is judged stronger for the personality's window (30 to 45 min).
- **Defensive plan** (`commander.defensivePlan`): each side's most threatened base (enemy stance and momentum, own strength and supply, recent losses, the enemy's main effort, value) and a second one. They get BARCAP first (the primary even outside enemy airfield range), re-sited and repaired SAMs first, convoys first, and front-line reinforcements first (`defensivePlan.procurement`, a departure from Retribution's procurement, switchable).
- **Air posture** (`commander.posture`): after losing more than the personality's share of its aircraft in an hour (10 to 25 %) a side CONSERVEs for 8 to 15 min (half the attack slots, no strikes, OCA or anti-ship); with spare aircraft against a weaker enemy it PRESSes (+2 slots).
- **Supply follows the commander.** Convoy order and SAM repair/re-site order favour the main-effort front base and the defensive priorities.
- F10 Campaign status shows the doctrine, main effort, defensive priority and air posture. The planning log line now reads `commander <side> [<personality>, <phase>, <posture>]: ... n queued/flying taken as covered, main effort X, defensive priority Y`.
- Version `0.3.0-pre2`. New save field `commander` (older saves load; their sides start with a fresh main effort).

**From the owner's Mozdok to Maykop run (a format-9 campaign Retribution calls incompatible).**
- **FOB and FARP squadrons never had an airwing, in every campaign.** The converter named the warehouse building's group `RC|WH|n` but left pydcs's unit name `RC|WH|n object`; MOOSE's `STATIC:FindByName` looks for the unit, so `[RC] AIRWING ...: STATIC not found for: RC|WH|n` and no AIRWING at any FOB. Black Sea and the others did not show it because their FOBs have no squadrons; Mozdok's two FARPs hold helicopter squadrons, so blue had no transport helicopter for troop lifts. The unit now carries the name, and the converter's mission check fails if any airwing warehouse is missing as a static unit.
- Old-format campaigns: the converter now says when Retribution marks a campaign incompatible and lists the format-10 extras it lacks (designer headings, recommended budgets, CTLD zones, preset ground groups, squadron sizes, convoy spawn routes, motorpools); the `convert.bat` menu marks them "old format". They convert and run: Mozdok started with `spawnFailed=0` and no other campaign errors.
- **Squadrons that start empty.** Retribution fills a "start full" squadron only up to its base's free parking. At Mozdok blue's fighters take all 39 spots, so the A-50, IL-78, IL-76 and Ka-50 squadrons start with no aircraft (Retribution's own behaviour, unchanged). The converter now lists such squadrons. MANTIS used to skip an empty AEW&C squadron when it picked its AEW&C name at mission start, so an A-50 delivered later was never used as a radar until the next restart; it now takes that squadron's name anyway. An empty squadron also never joined an airwing when its first aircraft arrived at a turn change, so it could not fly until the mission restarted. It now joins its base's airwing on that delivery (`air: ... has aircraft now and joins the ... airwing`), under the same MOOSE name, so the AEW&C prefix still matches. More aircraft for a squadron that already flies are still added only at the next restart (MOOSE squadron assets are set when the airwing is built).
- New `tools\refresh_runtime.py <.miz ...>`: puts the current runtime into converted missions without converting them again. The world stays the same and a running campaign's save still loads. Converter fixes (mission or data file) still need a real conversion.

**Generator and folder clean-up.**
- Converter: two unused helpers removed; one `generate_game` entry point (the inner copy is gone); `setup_retribution()` takes its folders from shared defaults, so the converter, `convert_all.py` and `link_report.py` no longer each name them. Converter version 0.3.0 (it still said 0.1.0 in every data file).
- Retribution's private settings folder moved from `out\_user` to `.cache\retribution`, and the all-campaigns coverage run writes to `.cache\convert_all`, so `out\` holds only converted missions.
- Removed: `out\_all` (74 MB, a coverage run from 0.1), `out\testsave` and `out\wrlnorthaleppo` (missions from 0.1 and 0.2, replaced by `out\black_sea` and `out\syria_north`), `tools\headless_newgame_test.py` (the converter grew out of it), Python caches.
- Two stubbed tests depended on luck: the momentum test killed red units from both of Ceyhan's fronts but checked one, and the scoot test could pick a site still driving to a far re-site (whose position is already its destination). Both now pick their units properly.
- Black Sea, Golan Heights, Abu Dhabi and Syria North regenerated with pre2 (same factions and seeds as before). `out\operation_gazelle` (your own conversion, also installed in `Missions\RetroCampaign`) was left as it is.

### Version 0.3 pre-release 1: CAP limits, clean-up

- **Too many red CAP flights** (first long DCS run, Battle for Syria North: 56 of 89 finished missions were CAP, 14 to 20 an hour). Three causes together: every one of red's 12 bases is inside the 100 NM threat range of a blue airfield or the carrier, so Retribution's rule wanted a BARCAP over each; five of red's seven squadrons are fighters and, with no front, the planner had almost nothing else for red to fly; and a CAP that was shot down freed its slot, so the next one took off at once. Now:
  - BARCAP is planned over the fleet and the `commander.maxBarcapBases` (3) threatened land bases nearest the enemy;
  - at most `air.maxCapPackagesPerSide` (2) CAP packages per side are up or waiting;
  - a station whose CAP ended before three quarters of its time is left empty for `air.capRestMinutes` (20).
- **Air defence command network** (from the review of the design document). Retribution's advanced IADS links radar sites to comms buildings and power stations and gives each side command centres; the script used to ignore those links, so the buildings were only strike targets and income. Now Skynet's rules, which Retribution itself relies on, are followed:
  - a site whose power stations are all destroyed goes **dark**: radar off, alarm state green, out of MANTIS;
  - a site whose comms are all destroyed is **cut off**: out of MANTIS, radar on, alarm state red, it fights with what it sees itself;
  - a side whose command centres are all destroyed (or lack their own power or comms) has **every** linked site cut off;
  - a building only counts for its present owner, so capturing a comms site cuts the old owner's sites off.
  The states follow from the dead buildings in the save, so they hold over a restart; a site woken by culling, which MANTIS takes back on its birth event, is taken out again. Log lines `iads: <side> <site> is cut off ...` / `has no power left ...`; a network line in the 30-minute stats; F10 Campaign status shows `Air defence network: n of m sites cut off, n without power`. Only campaigns with Retribution's advanced IADS have the network (Golan Heights: 11 sites, Syria North: 27); Black Sea and Abu Dhabi have none. Setting: `iads.nodes.enabled`.
- **Airfields make what no factory makes.** A side with no standing producer of a resource gets `logistics.airbaseTrickle` (120 fuel, 30 ammunition) per airfield and turn. Battle for Syria North has no ammunition factory, so neither side ever produced ammunition there. The turn's logistics line says `no ammo producer left, airfields make some` while it applies; it also applies once a side's last factory is destroyed.
- **Clean-up.** Unused code and one unused setting removed; module headers say what has run in DCS; the README is the current state and this file the history; the guide is `docs/GUIDE-0.4-pre.md`.

### Mission length and reset

The mission ends itself after `restart.hours` (6): warnings at 15, 5 and 1 minute, state saved, then user flag 7701 ends the mission through a trigger in the `.miz`. On a dedicated server put only this mission in the list with list looping on, so it loads again and continues from the save. Each 6-hour run is one campaign turn.

### Ground war (Phase 5)

- The commander sets a stance per front for each side and plans CAS, BAI and (when the enemy outnumbers our front capacity 1.5 to 1) strikes on ammo depots.
- Each side has up to 4 live groups of up to 4 vehicles per front, a sample of what the base holds. They hold, fall back, advance to the enemy line or drive for the enemy base according to stance. Their losses come off the base's armour.
- Every turn: battle result per front from the losses (each side judged by its own stance), base strength changes, the front moves, formations are rebuilt.
- A base is captured when no ground unit of the owner is within 3000 m and an attacker's is. Then: orders refunded, armour retreats to a connected base, squadrons move to the nearest own airfield (they fly again after the next restart), buildings change hands, the garrison is removed, the airbase flips.
- Not yet: infantry, artillery fire missions, front-line drawing (Phase 5a), convoy interdiction and motorpools, warehouse changes on capture, an airwing for the new owner before the next restart.

### Front-line fight, convoys and drawings (version 0.9)

- **Lines, not drive-throughs.** Each side fields a combined-arms line (tanks, IFV/APC, ATGM or recon, SHORAD) plus artillery behind it. Holding units stand 1.3 to 3 km behind the front; attacking units stop 0.4 to 1.2 km short of it. No route crosses the front unless the enemy line is gone.
- **Breakthrough.** When an attacking side has units and the enemy line has none, it steps 2 to 3.5 km forward along the road every 2 minutes, finally into the enemy base, where the capture rule applies.
- **Reinforcements** drive up the road from the base every 8 to 15 minutes while the base has vehicles in reserve and a slot on the line is free.
- **Artillery** fires 6 rounds at a random point on the enemy line about every 2 minutes.
- **Roadblocks**: two APC/IFV on each side's own supply road, 5 to 9 km behind the front, at a different spot each deployment.
- **Convoys**: bought vehicles travel by truck convoy from the rear base and only count when the convoy arrives; a convoy also adds a little base strength. The enemy commander plans BAI against convoys. Convoys on the road at a restart are sent again at the next start.
- **Commanders**: each side picks a main effort (logged as `main effort toward X`) for 1 to 3 turns, judges distances and force ratios with some error, and sometimes passes over a target.
- **Air defences first, from the front backwards**: no attack package is routed past a living SAM that is nearer than its target; that SAM is attacked first. DEAD targets are taken nearest-first.
- **CAP** flies a 25 to 45 NM racetrack 25 to 70 km out from its base toward the threat, with a 70 km engagement zone.
- **Flights whose target has died are cancelled** (this caused the MOOSE `Cannot get coordinate of target` errors).
- **Drawings**: vector icons for airbases, FOBs, ships, factories, ammo, fuel, oil, power, comms, warehouses and FARPs in the owner's colour; a slash when damaged, grey with a red cross when destroyed. The front is three smooth lines from one influence field: FLOT (dark red with ticks), blue edge and red edge. It is recomputed only when owners, strengths, pushes or the number of line groups change.

All of this passes the stubbed tests only. Settings: `RC.config.ground`, `RC.config.commander.human`, `RC.config.draw.front`.

### Version 0.10: moving front, momentum, terrain, supply

- **Save file** is now `Saved Games\<DCS>\Missions\Saves\<campaign>_state.lua`.
- **Where units stand**: never in water, never on a slope steeper than 18 %, and for line units with line of sight to the front where possible. The script tries the wanted point, the nearest road within 2.5 km, then random points up to 2.4 km around. A group with no usable ground nearby stays at the base.
- **The front moves all the time.** An attacking side creeps forward 60 m per 2-minute tick. Every kill on the enemy line adds momentum (0.06, or 0.15 if an aircraft made it); momentum adds up to 350 m per tick and decays 10 % per tick. Speed is scaled by the two bases' strength and halved while the enemy line still has units.
- **Ground is base health.** Metres gained are moved from the enemy base's strength to the own base's, so the front (which is drawn from base strength) moves with it and the gain is saved. Front bases now recover only 0.05 strength per turn (rear bases 0.2), so gains are not undone each turn.
- **Pushes come from the base.** At momentum 0.5 an assault group drives up from the base (up to 2 beyond the normal line size) and costs 0.3 momentum.
- **Supply.** A front base fed by convoy loses 0.25 supply per turn and gains 0.5 per full convoy. Below 0.5 it fields 60 % of its deployable force, below 0.25 only 30 %, which pushes its stance to DEFENSIVE or RETREAT.
- **Drawings.** Infrastructure icons are 2.2 km half-size, filled, double-outlined, shaped as factory, bunker, tanks, derrick, pylon, mast, shed, compound. No FARP or airfield icons. The blue and red edge lines now run 1.6 km either side of the FLOT.
- Tunables: `RC.config.ground.momentum`, `maxSlope`, `roadSnap`, `supplyPerTurn`, `RC.config.draw.iconSize`.

### Version 0.11: units carry the front; motorpools and FOBs; MANTIS names

- **Momentum moves units only.** Creep and momentum shift the line the units hold (saved as `frontShift`, metres beyond the baseline). Base strength no longer changes with momentum; it changes only through the battle result each turn, which moves the baseline.
- **The drawn front follows the units.** The field is built from where the live line groups actually are; bases only give the far background. It redraws when a group has moved about 500 m.
- **A push needs manpower nearby.** Line movement is at full speed when the nearest support point (base, FOB or motorpool) is within 12 km of the line and stops beyond 40 km.
- **Motorpools and FOBs** (plan section 11): a side whose line is more than 18 km from support sets up a motorpool 9 to 14 km behind the line on its supply road (cost 20); beyond 35 km, a FOB 16 to 22 km behind (cost 60). They are a parked truck group, drawn with an icon, saved, attacked by the enemy commander as interdiction targets, destroyed when their trucks die and overrun when the enemy line comes within 2.5 km. Reinforcements and assault groups start from the nearest one.
- **Icons** have a single outline.
- **MANTIS**: SAM groups are named `RC|SAM|<id>|<MANTIS type>` (SA-10, SA-11, SA-6, SA-8, SA-9, SA-15, SA-19, Patriot, NASAMS, Avenger, Linebacker, C-RAM on Black Sea), so MANTIS reads the type from the name. Gun-only groups are `RC|AAA|...` and stay outside MANTIS. Before this, 5 NASAMS groups and 11 gun-only groups under the SAM prefix were not recognised.
- Settings: `RC.config.ground.momentum` (`supportNear`, `supportFar`), `RC.config.ground.emplace`.

### Version 0.12: logistics (plan section 10)

- **Stocks.** Every base holds fuel and ammo in abstract tonnes (`cp.stock`, saved). Targets grow with the aircraft and vehicles based there. All bases start full.
- **Production** each turn at the owning base: 40 ammo per living factory, 120 fuel per living fuel depot, oil platform or derrick.
- **Use.** Deployed front vehicles use 1.0 fuel and 0.3 ammo each per turn; an artillery fire mission 0.3 ammo; an attack sortie 1.5 ammo per aircraft; every sortie its aircraft's fuel load.
- **Convoys carry it.** A base below 85 % gets a convoy (60 t per truck, up to 4 trucks, up to 3 convoys per side) from the nearest rear base with a surplus that it can still reach by road, ammo loaded first. What the trucks lose on the way is lost. A convoy still on the road after 3 hours is recalled.
- **Effects.**
  - No fuel at a base: no sorties from it. No ammo: no attack sorties, no artillery.
  - Ammo depots count toward front capacity only while the base has ammo.
  - Below 50 % supply a base fields 60 % of its force, below 25 % only 30 %, which pushes its stance to DEFENSIVE or RETREAT.
- **Bridges.** A destroyed map bridge within 250 m of a supply road cuts that road for 2 turns. Cut roads are saved, drawn red-dotted with a cross, and convoys do not use them. A base with no open road to another own base gets no minimum supply.
- **Never freezes.** A base that still has an open road keeps at least 30 % of its targets each turn; carriers and LHAs replenish at sea every turn.
- **DCS warehouses.** At airfields the jet-fuel stock is the DCS warehouse: written at start and after deliveries, and what aircraft (AI and players) take is read back every 5 minutes. Weapons are still unlimited in the `.miz`.
- **Map.** A supply road is drawn in the owner's colour while a convoy is on it, grey dashed when idle.
- Log lines: `[RC] logistics blue: supply N% average, lowest X N%, N roads cut; produced ...` each turn, `[RC] ground: convoy A -> B: N trucks, fuel, ammo, vehicles`.
- Not yet: weapon-by-weapon stocks, rail and sea transport, airlift, bridges and depots as commander targets, unspawned (virtual) convoys. Settings: `RC.config.logistics`.

### Version 0.13: player menu, loss reporting

- **F10 > Campaign** for both coalitions: *Status* (turn, time to the reset, each front's stance, strength, supply and line position, main effort), *Mission board* (the side's packages, waiting or airborne, with targets), *Supply* (fuel and ammo per base, roads cut). Text is built only when asked.
- **Loss causes**: every 30 minutes the log has `[RC] air losses by killer: <type> <n>, ...`, from the kill events.
- **Front report**: at every deployment `[RC] ground: front A (STANCE, n deployable, strength) vs B (...), line +x km`.
- **Dead targets**: a flight is cancelled when the exact group or building it was sent against is gone, even if the rest of the objective stands (this was the remaining cause of the MOOSE `Cannot get coordinate of target` error, about once per session).

### Version 0.14: air phases, front-based CAP, infantry, airlift, timing

- **Air phases** (idea from Foothold's director, which tags roles "shape" or "assault"): while radar SAMs cover a front or the main effort, a side is in SHAPE and flies only DEAD/SEAD, CAP and OCA. CAS, BAI, strikes and interdiction wait for ASSAULT. SHAPE lasts at most 90 minutes; ASSAULT at least 30. The log shows `commander blue: air phase SHAPE (...)` and the phase in each plan line.
- **Launch order**: support first, then DEAD/SEAD/OCA 4 minutes apart, then assault roles.
- **Weapons**: attack missions no longer get the cruise altitude as attack altitude (MOOSE's own is used), and combat flights are weapons-free. SEAD flights attack the SAM site itself with `AUFTRAG:NewSEAD` when the target is one.
- **Loadouts**: SEAD tasks are only given to squadrons whose aircraft has a Retribution SEAD or DEAD payload; a task without its own payload uses the nearest relative's (SEAD escort uses SEAD, escort uses CAP, and so on), not the squadron's primary one.
- **Reserve**: a quarter of each squadron is kept out of attack packages.
- **CAP** flies a racetrack along the drawn front, 20 to 45 km on its own side; only with no front within 300 km does it use a station off its base.
- **Front drawing**: redrawn at most every 10 minutes, or at once after a capture, a collapse or 2 km of movement. Drawn only within 70 km of live line units or of a front, not across the whole theater. (Replaced in 0.15.)
- **Infantry**: two 6-man groups per side and front, from the faction's infantry. Their losses count in the battle but not against the base's vehicles.
- **Airlift**: a front short of infantry gets a helicopter troop drop (the infantry appears when the helicopter reaches the landing zone). A base below half supply with no road gets supplies by air: 4 t by helicopter, 40 t by transport plane from an orbit. One airlift per side every 20 minutes.
- **Timing**: `[RC] timers (avg/max): ...` every 30 minutes. Strategy and next steps: [docs/optimization.md](docs/optimization.md).

### Version 0.15: unit-based front line, calmer AI, ARM loadouts, sliced planning

Not run in DCS yet. Passes the stubbed tests only.

- **Front line from the units.** The line is no longer an influence field of bases. For each front the live line groups (vehicles, infantry, arriving reinforcements within 14 km of the line) are projected on the front's axis. The blue edge is drawn where the blue groups stand, the red edge where the red groups stand, and the FLOT half-way between. It runs 5 km past the outermost groups and at least 8 km either side of the centre. It is checked every minute, redrawn every 5 minutes if a group has moved 500 m, and at once after a capture, a collapse or a 2 km move. Settings: `RC.config.draw.front`.
- **Speed.** MOOSE's defaults were 350 KIAS on CAP (about 550 knots true at altitude) and up to 380 knots to the target. CAP now flies 250 KIAS between 18,000 and 28,000 ft; other missions cruise at 330 knots (`air.capSpeedKias`, `air.cruiseKnots`, `air.capAltitudeFt`).
- **Engagement range.** Version 0.14 made flights weapons-free, which lets DCS AI chase anything it detects; the log shows blue F-15E strikers shooting down nine aircraft. Flights are back to "open fire" (`air.roe = 2`): they engage the assigned target, and CAP engages aircraft within 46 km (25 NM) of its station (`air.capRadius`, was 70 km).
- **AI options taken from Foothold's set-up**: no flight jettisons its weapons under threat (in the 0.14 log every SEAD and BAI mission ended "failed" with the target untouched), empty tanks are dropped, fighters never attack ground targets and fire missiles at a range the target cannot simply outrun.
- **Anti-radiation loadouts.** The converter now counts anti-radiation missiles in every loadout (`payloads[task].arm`, from Retribution's weapon data). On Black Sea the F-16's SEAD loadout has HARMs, SEAD escort has HARMs and Mavericks, and SEAD sweep and DEAD have Mavericks only. SEAD, SEAD escort and SEAD sweep flights now always fly the squadron's loadout with the most anti-radiation missiles, and squadrons with none are not given those tasks.
- **DEAD against radar SAMs.** When the target is a radar SAM that reaches 15 km or more (`air.armStandoffRange`), the DEAD flight itself carries that anti-radiation loadout and attacks the radars from altitude (`AUFTRAG:NewSEAD`), if its squadron has one. Flights of the same package without anti-radiation missiles start 5 minutes later (`air.strikerDelay`).
- **Sliced planning.** A replan is spread over frames: 8 ms of planning every half second (`commander.sliceBudgetMs`, `sliceSeconds`). The log line reads `commander blue [...] [180 ms in 14 slices]`. The first plan at mission start and the plan at a turn change still run in one go.

### Version 0.16: SEAD fix, base hand-over, defences that move and mend, carriers under way

Not run in DCS yet. Passes the stubbed tests only (new scenario `capture`).

- **SEAD flights turning back, cause 1: a MOOSE bug.** `AUFTRAG.enrouteTasks` is one table on the class; `AUFTRAG:New` never gives a mission its own. So every mission's enroute task ("engage aircraft in this CAP zone", "engage ships") went into one shared list, and every flight starting any mission received all of them. Strikers and SEAD flights left their route to fight in the first CAP's zone. `rc_air` now gives each mission its own list. This also explains the strikers shooting down aircraft in the 0.14 and 0.15 logs.
- **Cause 2: the attack point.** MOOSE starts a SEAD attack at 20 % of the way to the target. MANTIS keeps a radar dark until aircraft are close, an anti-radiation missile cannot be fired at a dark radar, so the attack task ended at once and the flight went home. The attack now starts 45 km from the site (`air.seadIngress`), and on the way in the flight may engage air defences within 35 km of the site (`air.seadEngageRadius`).
- **Base hand-over.** On capture the base's airwing ends, its warehouse object is replaced by one of the new owner's country (`RC|WH|n|blue`), the DCS warehouse's aircraft are cleared and restocked for the new owner, and the squadrons that fled fly on from their new base at once. Part of the attacking base's vehicles (40 %) moves in as garrison.
- **Capture logistics.** The new owner finds a quarter of the fuel and ammo. The base is first in the queue for a convoy (an airlift where there is no road) and only works once a delivery has arrived, or after two hours without one. Then the owner's airwing opens there and up to two idle squadrons move in if the base is at least 40 km closer to the enemy than their own. Their aircraft are not flown over; they appear at the new base. Settings: `RC.config.capture`.
- **Players roam freely.** Every airfield a side holds, captured ones included, has four airframes of every flyable type that side operates in its DCS warehouse, on top of the squadron stock (`capture.playerAirframes`). Nothing a player does is charged to a squadron.
- **Air defences** (`rc_defense`, settings `RC.config.defense`):
  - *Repair*: a damaged SAM, AAA or EWR site that has been left alone for 30 minutes gets vehicles back, up to four an hour per side, if its base is held and supplied. It costs 6 budget per vehicle when the side has money.
  - *Scoot*: a mobile site that loses a unit moves 1.5 to 3.5 km.
  - *Re-site*: a mobile site at a base without a front drives by road to where cover is missing: a captured base first, then behind a front, then any held base without a live site. At most two sites per side are on the move, and none drives more than 150 km.
  - "Mobile" means every living vehicle in the site is self-propelled or a truck (Tor, Osa, Tunguska, Strela, Avenger, Linebacker, Shilka, Kub, Buk). S-300, Patriot, NASAMS and EWRs stay. Moved positions are saved.
- **Carriers** (`rc_naval`, settings `RC.config.naval`): each carrier and LHA steams 55 km into the wind at 25 knots, returns to its start at 20 knots, and repeats. A leg is only used if it is water all the way; otherwise other headings and shorter legs are tried.
- **AEW&C** flies at 30,000 ft (`air.awacsAltitudeFt`).
- **Opening launches**: for the first 40 minutes each side launches one package every 7 minutes instead of every 3 (`air.openingSpacing`, `air.openingSeconds`).

### Version 0.17: culling, momentum reinforcements, helicopters and transports, AEW&C for MANTIS, test capture

Not run in DCS yet. Passes the stubbed tests only (new scenario `cull`).

- **Culling** (`RC.config.cull`). An objective (SAM site, EWR, base-defence group, building) exists in DCS only while something is near it:
  - within the front range of a front: 120 NM to start with;
  - within 70 NM of any campaign flight or any player;
  - or it is the target of a package (spawned the moment the package is queued) or a site on the move.

  Everything else is a record in the state: it keeps its units, is repaired, planned against and drawn, but is not in DCS. It is removed only after 7 minutes beyond 1.12 x the range. Ships and carriers are never culled.
  - **Dynamic range**: while more than 650 campaign units would be live (`maxLiveUnits`), the front range shrinks 8 % per minute, down to 45 NM at the least; it grows back when there is room. On Black Sea at the start 98 of 217 objectives are asleep and 595 of 1,071 units are live at 120 NM. Lower `maxLiveUnits` for a lighter server.
  - Log: `world: culling: range 110 NM, 81 objectives asleep, ...` every 30 minutes and whenever the range moves 15 NM.
- **Momentum brings units.** When a side's momentum on a front leads the enemy's by 0.1 or more, it may field up to 3 extra line groups there and its reinforcements come up to about three times as fast (`ground.momentum.surgeAt`, `surgeGroups`, `surgeInterval`). The vehicles still come out of the base's stock. Log: `... sends reinforcements to the front (T-80UD) on momentum (lead 0.24, 2 extra groups allowed)`.
- **Helicopters and transports.** In the three-hour 0.15 log none flew: troop lifts were only asked for when a front had fewer than 2 infantry groups (it never did), supply flights only for a base under half supply with its road cut, and attack helicopters are too short-legged to be picked by the package planner. Now:
  - *Attack helicopters*: every 20 minutes per side, two helicopters from the nearest squadron that flies CAS within 260 km go to a front where both sides have units (`air.heliCas`).
  - *Troop lifts*: helicopters keep bringing infantry until a front has 4 infantry groups; any helicopter squadron that does air assault may fly them, from up to 280 km.
  - *Air bridge*: per side, the airfield lowest on supply (below 95 %) gets a transport flight, every 15 minutes at most. The load comes from outside the theater.
  - At most 4 such flights per side are in the air at once (`air.maxExtraFlightsPerSide`); they do not use package slots. If no aircraft is available the log says so every 30 minutes (`air: red has no free transport helicopter within 280 km for ...`).
- **MANTIS names.** EWR groups are `RC|EWR|<n>|<name> (EWR)` and SAM groups `RC|SAM|<n>|<MANTIS type>`; MANTIS matches both by prefix, and they were correct. AEW&C was not connected: MANTIS takes one name prefix for it, and the flights of an airwing are named `<squadron>_AID-<n>`, so each side's MANTIS now gets its AEW&C squadron's name (log: `iads: blue MANTIS started with ... AEW&C prefix RCSQ010_AID`). Only the first AEW&C squadron of a side is used.
- **Testing a capture** (`RC.config.test.menu`, on by default; switch it off for a public server):
  - F10 > Other > **Campaign test** > *Capture the enemy front base*: hands the weakest enemy base at one of your fronts to your side at once.
  - *Delivery arrives at captured bases*: skips the wait for a convoy, so the base opens (airwing, squadrons moving in).
  - From a trigger (DO SCRIPT): `RC.test.capture("Sochi-Adler", "blue")` and `RC.test.deliver("Sochi-Adler")`.
  - The real thing: destroy every vehicle of the owner inside the base's 3 km circle and drive one of your vehicles in.

### Version 0.2 pre-release 1: warehouses, culling that holds, CTLD

Not run in DCS yet. Passes the stubbed tests only.

- **Warehouses for players.** In the capture test the base was handed over but offered too few aircraft. Two causes. The mission listed, at each airfield, only the types based there, and DCS cannot be given a type later that the warehouse did not list at mission start. And only four airframes per type were set. Now the `.miz` lists every type either side flies at every airfield; at mission start and at every capture the script sets 24 of every type the owner flies (`capture.playerAirframes`) and zero of the types only the other side flies. If DCS refuses a type the log says `warehouse did not take: <type> <have>/<wanted>`.
- **Culling switched itself off.** Every campaign flight woke everything within 70 NM of it, so within minutes about 1,000 of 1,071 units were live again whatever the range did (the log shows the range shrinking from 120 to 57 NM without effect). A flight now wakes only the other side's early-warning radars within 70 NM and the other side's SAM sites within their own reach plus 22 NM. A player also wakes everything within 40 NM of him.
- **Never culled** (owner): supply convoys, helicopters and all other campaign groups (they never were), ships, and now every building, which is where supplies come from.
- **CTLD** (`rc_ctld`, `RC.config.ctld`): MOOSE CTLD for both sides with Foothold's cargo list and template compositions (30 blue and 14 red entries; `tools/extract_foothold_ctld.py` reads them from the Foothold mission). No cost, no rank, no stock limit. Load zones are every held airfield and FOB (2.5 km) and each carrier and LHA, and they follow captures. Any helicopter of the side can use it, and transport planes. Foothold's own 9,000-line script is not loaded, and its FARP building is not included.
- **CTLD units capture.** Troops and vehicles players put down count as ground units of their side in the capture rule, at any enemy base, front or not: a base falls when nothing of its owner is left inside its circle and one of them is.
- **AEW&C prefix** for MANTIS is now taken from the squadron list, so it is set even when the airwings start a few seconds late.
- **Map buildings as targets.** Found by running the Golan Heights data: campaign targets that are map buildings (Retribution "scenery" units) were not counted for income and never died in the state. They now count, and a destroyed map building within 60 m of one marks it dead.

### Version 0.2 pre-release 2: culling by the front only, any aircraft for players, FOB airwings

Not run in DCS yet. Black Sea, Golan Heights and Abu Dhabi pass the stubbed tests.

- **Culling** (owner decision). The front range (120 NM, shrinking with the unit budget) decides what is live. Beyond it only players bring things back: everything within 40 NM of a player, enemy early-warning radars within 70 NM, and enemy SAM sites within their reach plus 22 NM. AI flights wake nothing, and the commander's packages are not queued against a culled target (`air: ... culledTargets` in the stats table; the planner still proposes them).
- **Any aircraft for players.** The `.miz` now lists every aircraft DCS has a warehouse id for (144 planes, 28 helicopters) at every airfield, one each. At mission start and at every capture the script sets 24 of every listed type, plus the squadron aircraft based there (`capture.playerAnyType`, `capture.playerAirframes`). Set `playerAnyType = false` to offer only the types the owner's squadrons fly.
- **FOB airwings.** Found with Golan Heights: its helicopter squadrons are based at FOBs, which had no warehouse object and so no airwing; six squadrons never flew. FOBs with pads now get a warehouse object and an airwing. Each pad is a one-spot heliport in DCS, so FOB helicopters start in the air above the FOB (`air.fobTakeoff`) and land on its first pad.
- **Supply flights** may be flown by any squadron that has transport among its tasks, not only by pure transport squadrons.
- **Repairs** need 25 % supply at the site's base instead of 40 %: a base on the 30 % floor could never repair anything.
- **Beachheads.** Found with Abu Dhabi: blue's FOB there has no road to another blue base, only shipping lanes. Such a base got no supplies at all. A base with a shipping lane to an own base now never falls below half supply (`logistics.seaTrickle`). Ships are not simulated.
- **Assault groups cost less momentum** (0.15 instead of 0.3). With the extra groups momentum now allows, the old cost stopped the line moving.
- **Tests** no longer assume Black Sea: campaigns without ships, carriers, long-range SAMs, AEW&C, long fronts, roads between own bases, threatened bases or anything to buy are handled.

### Version 0.2 pre-release 3: fronts for campaigns without routes, FOB pads, escorts, easier conversion

From the first long DCS run (Battle for Syria North, about 4 hours with a restart in between). The log had no campaign script errors; these are the faults it showed. Not run in DCS yet.

- **Campaigns without a front line.** Battle for Syria North connects no bases, so Retribution made no front, no ground units and no convoys (`ground: 0 fronts`). The converter now links bases before Retribution generates the game (`converter/links.py`), so fronts, starting ground units and stances are Retribution's own work:
  - a campaign with no routes at all gets a network: neighbouring land bases are linked where the ground between them is clear, a base left alone is tied to its nearest neighbour, and clusters separated by a mountain range are joined by the shortest dry link;
  - a campaign with routes but no front only gets its closest clear pair of opposing bases linked;
  - a campaign that already has a front is not touched.
  "Clear" means: no more than 400 m of the straight line over sea, at most 45 % of it inside the exclusion zones of Retribution's landmap (mountains, forests, towns) and no unbroken stretch of more than 9 km. It is not an elevation check; the converter has no terrain heights. Syria North gets 18 links, two of them fronts: Coast Defenses to Ceyhan FOB and Incirlik to Ceyhan FOB. `tools/link_report.py <campaign>` prints the figures for every pair. `--no-links` switches it off.
- **FOBs without helipads** get four single pads beside them before generation (`--no-fob-pads` switches it off), so they can base helicopters and get an airwing.
- **FOB icon drawn twice.** The base icon is left out when the FOB has its FOB building, which is drawn as infrastructure with its damage state.
- **Escort ships** are a separate group from their carrier in Retribution, so the carrier's route did not move them. Every other ship group of the carrier's objective now sails the same leg, keeping the station it had at the start, at 8 % more speed.
- **Blue flew only patrols while "shaping".** In the SHAPE phase the assault packages are held back, and Retribution only plans DEAD against a defence another package found in its way, so nothing marked the SAM sites and no DEAD was flown. The sites that keep a side in SHAPE are now marked as threats directly.
- **MANTIS after a restart.** A side whose early-warning radars were all destroyed before the restart got no MANTIS at all (`blue has 16 SAM and 0 EWR groups; no MANTIS`). It now starts with SAM groups alone; a repaired radar or an AEW&C flight joins it.
- **Reinforcements never left small bases.** The reserve was counted as base armour minus everything fielded, infantry included, so a base with 10 to 20 vehicles looked empty. It is now counted per vehicle type. Found by the stubbed tests on the new Syria North front.
- **Supply between front bases.** A side whose every land base is on a front (blue here) had no supplier at all. A front base that is at least 25 % better supplied now sends convoys to another front base when no rear base can.
- **Conversion.** `convert.bat` (double-click, or drop a campaign `.yaml`/`.miz` or a `.retribution` save on it) shows a menu of the campaigns, asks for factions, and can copy the mission to `Saved Games\DCS\Missions\RetroCampaign`. `--out` is optional (`out\<campaign>`), `--install` copies the mission.
- **Left as it is**: one MOOSE error in that log (`attempt to index local 'ControllablePoint'`, in SHORAD's own evade routine for a group that had just died) and two `Asset and/or Request is nil in onafterAssetDead` lines are inside MOOSE and were caught by it. The `INVALID ATC` and `NO ATC COMM HELIPAD` lines come from DCS for the map's own heliports and the FOB pads.
