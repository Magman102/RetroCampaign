# Overnight run, 2026-11-23/24: bugs and proposed fixes

Collected from `%USERPROFILE%\Saved Games\DCS\Logs\dcs.log` every hour by the main session. Nothing here is applied: each fix waits for the owner's approval in the morning.

Checkpoint (updated each check): log opened `UTC 2026-11-24 08:05:10`, read up to line 6825.

Log times are UTC; local (PST) is 8 hours earlier. The first mission runs at 2x time acceleration, so 1 real minute is 2 mission minutes there.

## Morning summary (08:23 local)

The mission ran 3 real hours at 2x (6 campaign hours, 00:08 to 03:09), then reloaded itself as planned and has waited at its briefing since. No script error all night (`errors=0`), no crash. What worked in DCS for the first time: the capture handover (9 buildings and 8 helipads to blue, DCS took the new owner), the Scud limit (6 launches, 40 to 55 min apart), the 6-hour save and reload (continued from the save at 6.0 campaign hours), and the optimization fixes (no more "Request denied! Not enough free parking spots" floods).

**Status 09:00 local: fixes 2 to 6 applied (owner approved), stubbed suite 99/99, not run in DCS yet; see docs/CHANGELOG.md. Item 1 waits for the owner's choice.**

To approve, most important first:

1. **Reload in single player stops at the briefing** (finding 8). Your choice, not a code fix: run overnight as a multiplayer host or the dedicated server with pausing off, or let me try a GameGUI hook that unpauses after a RetroCampaign mission loads (needs a DCS test).
2. **A front can freeze for good after a capture** (finding 9): no ground kill for 3.5 campaign hours while red was on BREAKTHROUGH. First a stubbed check and one log line to see where the lines stand after a capture, then the fix. Biggest gameplay bug of the night.
3. **The old airwing of a captured base keeps asking for flights** (finding 0): 231 refusals in 2 hours. Fix ready: cancel its queued flights and stop it at the capture. Low risk.
4. **FOB helicopter flights of 2 on a 1-spot pad** (finding 1): 4 flights lost to the safety net. Fix ready: a FOB squadron's flight size is capped at its pad spots. Low risk.
5. **MOOSE event handlers and Lua memory grow over a session** (finding 2): handlers 507 to 855 and the heap's peak to 466 MB in 6 campaign hours. First a read-only count per type, then stop finished flight groups. Low risk.
6. Small: duplicate MOOSE capability warnings at start (finding 5), F10 marks over their budget (finding 10).

Watching only, no action: map buildings destroyed (slowed after the first clash), ANTIFREEZE (about 4 an hour at 2x, mostly at launches and the capture), the Rapier lookups (finding 6).

The hourly checks are stopped. Pressing Fly on the waiting mission continues the campaign from 6.0 campaign hours.

## Findings

### 8. NEW, most important: the 6-hour reload worked, but single player then waits at the briefing (all night)
- **Evidence:** at 11:09:01 UTC (03:09 local) `restart: state saved, loading the mission again: ...Dust_To_Dust.miz`; 11:09:05 `loading mission from: ...Dust_To_Dust.miz`; 11:09:15 the new mission's script ran: `persistence: continued from save (start #2, 6.0 campaign hours, 32 units stay dead)`, `economy: turn 1`, both commanders planned. So the save, the reload and the continue all work. The End Mission fallback was not needed.
- **But:** the last line of the log is `11:09:18 DXGUI_WIN_ADAPTER: resize main window to [0, 0]`, and nothing at all after it (checked at 11:23). In single player, a mission loaded by Load Mission opens at its briefing screen and does not start until someone presses Fly, so the campaign stands still from 03:09 until the owner is back. (Time acceleration is also back at 1x, as expected.)
- **Options (owner to choose):**
  1. Run the overnight mission as a multiplayer host or the dedicated server, with "pause on load" / "pause without clients" off: a server starts the loaded mission by itself. No time acceleration there.
  2. Keep single player and add a GameGUI hook in `Saved Games\DCS\Scripts\Hooks` (not MissionScripting.lua) that unpauses after a RetroCampaign mission loads (`onMissionLoadEnd` -> `DCS.setPause(false)`). Not known whether that gets past the single-player briefing; would need a test in DCS.
- No runtime change needed for the reload itself.

### 9. NEW: the front stood still for 3.5 campaign hours although red attacked (investigation proposed)
- **Evidence:** `deaths=134`, `units=640`, `groups=64` unchanged in every block from 09:23 to the reload (campaign hours 2.5 to 6.0). Red's stance was BREAKTHROUGH and at the turn `FOB Fars Border front toward FOB Tang-e Dalan: stance ELIMINATION (was BREAKTHROUGH)`; red's main effort was Tang-e Dalan (`main effort toward FOB Tang-e Dalan`, 10:42:59). Still no ground kill, no `gains ground`, no reinforcements logged after 09:19.
- **Why it matters:** a front moves only on momentum, and momentum only comes from kills (`rc_ground.lua` `push`, about line 1912: `perKill`, `perAirKill`). If the two lines of a front never come within reach of each other, nothing dies and the front freezes for good, whatever the stances say.
- **Likely cause (to confirm):** after the capture the new front (Tang-e Dalan vs Fars Border) is set up from the old front's groups (`ground: 1 fronts; 6 line groups` logged just before and just after the capture). The lines may have been left far apart (blue had broken through 22 km past the old front just before), or one side's groups still belong to the old front.
- **Proposed investigation, then fix:** a stubbed `capture` check: after `G.capture`, the new front has front groups of both sides, and their lines are within `ground` engagement range of each other; plus one log line in `G.deploy` per front: groups per side and the distance between the two lines. If they are too far apart, move the losing side's line to the new front position at a capture. No fix written until the check shows which one it is.

### 0. NEW: the old airwing of a captured base keeps asking for flights (fix proposed)
- **Evidence:** blue took FOB Tang-e Dalan at 09:12:57 (`ground: FOB Tang-e Dalan captured by blue from red`). From then on the red MOOSE airwing there logged `Warehouse RC AW FOB Tang-e Dalan red: Request denied! No airbase` 27 times in 10 minutes (2 to 4 a minute, still going at 09:23). MOOSE's own warehouse had already seen the capture at 09:09:28 (`We were captured by enemy coalition (side=2)!`).
- **Cause:** `rc_air.lua` `A.baseCaptured` only forgets the airwing (`A.wings[cp.id] = nil`). The MOOSE AIRWING object keeps running with the red flights it had queued, and its warehouse retries each request at every status; its pad now belongs to blue, so MOOSE refuses each time ("No airbase", Moose_.lua about line 54371). Harmless to the war but it is log spam and wasted work every few seconds, for every base that changes hands.
- **Update 03:23:** 88 more until the reload (231 in total). The reload cleared it (a new mission has no old airwing), which confirms the cause.
- **Update 02:23:** 116 more this hour (143 in total), still 2 a minute at 10:22. It will not stop by itself.
- **Proposed fix:** in `A.baseCaptured`, before forgetting the wing: cancel every mission still in its queue (`wing.missionqueue`, `mission:Cancel()` in a pcall; the commander plans them again from the squadrons' new bases) and stop the wing (`wing:Stop()`: WAREHOUSE `onafterStop` drops its queue, pending requests and stock, unhooks its events and clears its scheduler, Moose_.lua line 52461). Flights already in the air are not touched.
- **Risk:** low. Only for a base that changed hands; its squadrons have already been moved by the capture.
- **Test:** stubbed `capture`: after the capture, the old wing's queued missions are cancelled and the wing is stopped (MOOSE stub records Cancel and Stop), and no request is made for it afterwards.

### 1. FOB helicopter flights still refused now and then (watching; fix proposed)
- **Update 01:23:** 2 more (08:48 red TRANSPORT and 09:01 red CAS, both FOB Tang-e Dalan, assets `AID-93-2` and `AID-92-2`), so 4 in total, every one a 2-aircraft asset on a 1-spot pad. That fits the cause below.
- **Evidence:** MOOSE `_FindParkingForAssets ... No free parking spot for asset RCSQ027_AID-92-2` (FOB Tang-e Dalan, 08:17:42) and `RCSQ028_AID-95-2` (FOB Fars Border, 08:21:12). Both flights were cancelled by the new safety net 5 mission minutes later (`air: red CAS from FOB Tang-e Dalan cancelled ...`, `air: red BAI from FOB Fars Border cancelled ...`). Count: 2 in the first 17 real minutes, against about 700 "Request denied" lines in 90 min before the optimization fix. There are no "Request denied" lines at all now.
- **Likely cause:** the flight is a 2-ship (one MOOSE asset of 2 aircraft, `-2`) on a pad with 1 spot (`air: red CAS from FOB Tang-e Dalan cut to 2 aircraft (1 parking spots on its pad)`). MOOSE's `WAREHOUSE:_SpawnAssetRequest` (Moose_.lua about line 53550) scans the pad's parking for every aircraft asset, air start or not. A 2-aircraft asset on a 1-spot pad finds no room. MOOSE's aircraft spawns are not logged, so whether the group then spawned in the air or not at all cannot be seen; the mission stayed "requested", so it most likely did not.
- **Proposed fix:** `runtime/src/rc_air.lua`, `addSquadron` (`squadron:SetGrouping(grouping)`, about line 156): for a squadron at a FOB, cap the grouping at that FOB's pad spots (`A.padSpots[sq.cp]`, at least 1), so each asset is a single helicopter. A 2-ship package then is two assets of 1, each air-started. Also in the flight cut (`cut to N aircraft (M parking spots on its pad)`), keep the package at most the pad spots × assets available.
- **Risk:** low. FOB helicopter packages fly as single ships in MOOSE terms (still together as a package). No effect on airfields or carriers.
- **Test:** stubbed `air` scenario: a FOB squadron with 1 pad spot gets grouping 1; a 2-aircraft package from it makes 2 requests and no parking refusal.

### 2. Lua memory and MOOSE event handlers growing (watching; investigation proposed)
- **Update 01:23 (5 blocks, 15 real min apart at 2x):**

  | Time (UTC) | Campaign h | Lua now / high (MB) | MOOSE event handlers | KeepAlive | schedulers | MOOSE groups |
  |---|---|---|---|---|---|---|
  | 08:23 | 0.5 | 255 / 297 | 507 | 122 | 109 | 383 |
  | 08:38 | 1.0 | 293 / 353 | 603 | 134 | 115 | 400 |
  | 08:53 | 1.5 | 268 / 373 | 651 | 140 | 117 | 412 |
  | 09:08 | 2.0 | 341 / 385 | 666 | 142 | 121 | 418 |
  | 09:23 | 2.5 | 295 / 405 | 711 | 154 | 129 | 438 |

  | 09:38 | 3.0 | 396 / 424 | 741 | 161 | 134 | 440 |
  | 09:53 | 3.5 | 313 / 342 | 735 | 158 | 133 | 440 |
  | 10:08 | 4.0 | 274 / 433 | 825 | 173 | 142 | 445 |

  | 10:23 | 4.5 | 404 / 404 | 807 | 169 | 141 | 446 |
  | 10:38 | 5.0 | 315 / 444 | 801 | 169 | 143 | 447 |
  | 10:53 | 5.5 | 225 / 466 | 864 | 178 | 149 | 450 |
  | 11:09 | 6.0 | 377 / 377 | 855 | 179 | 150 | 454 |

  **Update 03:23:** over the 6 hours: event handlers 507 to 855, KeepAlive 122 to 179, schedulers 109 to 150; the Lua heap's high mark peaked at 466 MB. The reload started from scratch, so this is the size a 6-hour session reaches; slow but steady, so worth the check below.

  **Update 02:23:** the trend goes on with no ground fighting at all (see 7): event handlers +114 and KeepAlive +19 in 1.5 campaign hours, a few released now and then (09:53). So it comes from the air war (flights launched and landed), not the ground. The Lua heap's high mark stays around 420 to 440 MB; its low mark is about 205 MB, so most of it is garbage the collector frees.

  The Lua heap's high mark climbs about 25 MB each block, and MOOSE's event handlers climb steadily (+204 in 2 campaign hours) while flight groups stay about 20. New airwings (FOB Akbarabad, captured Tang-e Dalan, blue's new FOB) explain some of it, not all.
- **Likely cause (to confirm):** flights that land are despawned by MOOSE (`SetDespawnAfterLanding`). A group removed that way may never reach OPSGROUP's `Stop`, which is what unhooks its ~10 event handlers (Moose_.lua `OPSGROUP:onafterStop`), so each finished flight could leave its handlers behind.
- **Proposed check, then fix:** add the handler count per object type to the `memory:` line (read only), to see whether finished FLIGHTGROUPs are the ones left. If so: in `rc_air.lua`, when a package is retired and purged (`A.purgeRetired`), call `__Stop(1)` on each of its flight groups that no longer exists in DCS. Risk: low if limited to groups gone from DCS. Test: stubbed `air`, retired packages' flight groups get Stop.
- Earlier baseline:
- **Evidence:** first 30-minute `memory:` line (08:23:57): Lua heap 261 MB now, low 139 MB, high 304 MB since start; MOOSE groups 383, units 757, statics 1030, flight groups 13, schedulers 109, KeepAlive 122, event handlers 507, airwing missions 12, warehouse requests 12. Stats: `luaKB` 147,649 at start, 261,195 after 30 min.
- The start-up fills the heap (world, dress and MOOSE), so this is the baseline. Growth will show in the next blocks; nothing to fix yet.

### 3. Map buildings destroyed: 260 in the first half hour (watching; slowing)
- **Update 01:23:** 260, 392, 460, 472, 488 at the five blocks: the rate fell from 260 to 16 per half campaign hour as the first clash at the front settled. Probably not a problem; watching.
- **Evidence:** stats `scenery=260` at 08:23:57 (0 at start), with `deaths=42`. 260 map objects is a lot for 1 mission hour; artillery (blind barrages are rare now), the first Scud (08:22:12, `missiles: red launches from MANTIS at VIPER (129 km)`) and bombing are the candidates. Each one is a wreck DCS keeps. To compare at the next blocks; if it keeps climbing, the cause will be traced then.

### 4. ANTIFREEZE: 13 in the 3 real hours at 2x (watching)
- **Update 03:23:** 2 more (10:33, 11:00). About 4 an hour at 2x, mostly at launches and the capture. The 1x comparison did not happen (the reloaded mission is at its briefing).
- **Update 02:23:** 2 this hour (both at 09:33, 3 s apart, during an AEW&C and escort launch). Quieter, as the ground war is quiet.
- **Update 01:23:** 3 more this hour, at 08:46, 09:13 (the capture: `capture` max 104 ms, `ground live` max 215 ms in that block) and 09:15. Our own timers stay low after start-up (front line about 10 ms/min, everything else under 10 ms/min), so most freezes look like DCS itself at 2x. Compare after the reload at 1x.
- 08:09:36 right after a motorpool was set up (spawns), 08:10:45 at a main window resize (the owner), 08:17:42 next to a MOOSE parking scan and a DCS model error (`Unit [S-3B Tanker]: Corrupt damage model`). The 30-minute timer line shows start-up jobs on top (`world spawn` max 1149 ms, `dress spawn` max 155 ms, `ground live` max 394 ms). At 2x more ANTIFREEZE is expected; the 1x stretch after the reload is the fair comparison.

### 5. MOOSE "Mission capability already present" at start (cosmetic; fix proposed)
- **Evidence:** 20 lines at mission start, e.g. `SQUADRON07630.AddMissionCapability((COHORT RCSQ027 | WARNING: Mission capability already present!`.
- **Cause:** `rc_air.lua` `addSquadron` (about line 168) builds the task list from the primary task plus the auto tasks, and two of them map to the same MOOSE mission type (`missionTypes`), so the same capability is added twice.
- **Proposed fix:** skip a mission type already added (a small set by type name) before `AddMissionCapability`. Risk: none (MOOSE only updates the performance value). Test: stubbed `air` (no duplicate capability calls on any squadron).

### 7. NEW: the front has stood still since the capture (watching)
- **Evidence:** after blue took FOB Tang-e Dalan (09:12:57) the new front is FOB Tang-e Dalan (blue, DEFENSIVE, 10 vehicles, strength 0.00) vs FOB Fars Border (red, DEFENSIVE, 25 vehicles), `line +0.0 km`. The last ground line about it is `FOB Fars Border gains ground ... (line 0.5 km past where it started)` at 09:16:13. Since 09:23 the stats have not moved: `deaths=134`, `units=643`, `groups=64`, `lostAircraft=15`, over 4 blocks (2 campaign hours at 2x). Our `ground live` timer fell to about 1 ms per run.
- **Why, most likely:** both sides are DEFENSIVE. Blue's new base had strength 0 and was not working until it was supplied; the supply convoy took 83 min and was recalled (`convoy ... did not arrive in time and was recalled`, 10:00:14), so it only opened on the timeout (`FOB Tang-e Dalan is secured for blue (no delivery came; it opens on what it has)`, 10:13:14). Red, with 25 vehicles to 10, chose DEFENSIVE (it switched from AGGRESSIVE at 08:3x) and kept it after the capture.
- **Next check decides:** if blue or red moves now that the base is secured, this was only the securing wait. If not, the commander's stance choice after a capture needs a look (`rc_commander.lua`, the per-front stance; a side 2.5 to 1 up should not sit DEFENSIVE for hours). No fix proposed yet.

### 6. NEW, minor: MOOSE cannot find a Rapier SAM group (watching)
- **Update 02:23:** none this hour.
- `GROUP.GetVec2 ... Cannot get Vec2 of group RC|SAM|N|Rapier` 4 times this hour, and once for a finished flight group (`RCSQ..._AID-N`). MOOSE was asked for the position of a group that is not in DCS (a culled, re-sited or dead site, e.g. a mission target). Harmless so far; to trace if it repeats.

### 10. Minor: F-10 marks over budget at every start
- `draw: 1872 marks exceed the budget of 1200` at the first start and `1877` after the reload. The drawing makes about 1,900 marks against its own budget of 1,200 (`rc_draw`). Harmless so far (DCS took them all); either raise the budget for big campaigns or thin the objective plates. Low priority.

### Not ours (no action)
- `Unit [S-3B Tanker]: Corrupt damage model` (DCS asset), missing sound `warrior_distant`, missing particle presets (`missile`, `smoke`, `ArleighBurkeReverse`).
- About 330 `APP: task "..." still exists` warnings at 11:09:05 when DCS unloaded the old mission (its AI tasks), plus beacon/ATC errors and `Corrupt damage model` lines when the new one loaded: DCS's own, at every load.
- MOOSE `TIMER.Stop ... Could not remove timer function! isrunning=false` (3), `NO ATC COMM HELIPAD` for blue's new FOB pads (DCS warning on script-made pads), `Can't open model AV-8BNA-OBLOMOK-ELEVATOR-R`, `Unit [F-14] Corrupt damage model`, sound `afterburner/distantab` errors.
- `No path found ... from parking ... to runway` for an A-50 at Shiraz and IL-76s at Kerman (6 lines, 4 more this hour): DCS cannot taxi those types from the spot MOOSE chose. Watch whether those flights ever take off.

### Working as intended
- **The capture handover (new last night) worked:** `FOB Tang-e Dalan: 9 buildings handed to blue, 0 damaged ones left as they are; 8 helipads`, and no `DCS kept the old side` warning, so DCS took the new owner for all 8 pads.
- Scuds: 4 launches in 4 campaign hours, all from MANTIS (66 to 169 km), about 40 to 55 min apart as set.
- Second Scud launch: `missiles: red launches from MANTIS at ERMINE (169 km); next red launch in 55 min`.
- The 6-hour reload is armed with the right file: `restart: this mission loads again (...RetroCampaign_Persian_Gulf_-_Scenic_Route_2_-_Dust_To_Dust.miz) after 6.0 h`.
- Scud limit: one launch so far (`missiles: red launches from MANTIS at VIPER (129 km); next red launch in 42 min`).
- `red sets up a motorpool ... (cost 20, paid 0)` is by design: a motorpool is paid when there is money, like air defence repairs.
- Autosave every 5 min: `saves=7` after 30 mission minutes plus start (the turn-zero save and the soon-saves).
- Script errors: `errors=0`; no Lua tracebacks.

## Hourly notes

- 00:03 local: DCS closed by the owner; Dust To Dust refreshed with the current runtime (6-hour reload, missiles, handover, the optimization fixes). Backup: `RetroCampaign_Persian_Gulf_-_Scenic_Route_2_-_Dust_To_Dust.before-reload-20261124-0003.miz.bak` next to the mission. The overnight run starts from the next DCS log.
- 00:08 local (08:06 UTC): Dust To Dust started fresh from turn zero (save reset by the owner) on the refreshed runtime. Confirmed in the log: `restart: this mission loads again (...RetroCampaign_Persian_Gulf_-_Scenic_Route_2_-_Dust_To_Dust.miz) after 6.0 h`, `missiles: blue 0 sites, red 18 sites (54 launchers)`, stats `units=563 statics=301 marks=1972 errors=0 luaKB=147649`. Reload due about 06:07 local.
- The owner may run the first mission at 2x time acceleration: then the reload comes after 6 mission hours, about 3 real hours (about 03:07 local), and the reloaded mission runs at 1x. Read timer ms/min and frame times from the 2x stretch with that in mind.
- 00:24 local: running (0.5 campaign hours). Units 615, groups 61, deaths 42, map objects 260, errors 0, Lua 261 MB (high 304). 2 FOB pad flights cancelled by the safety net, 3 ANTIFREEZE, 1 Scud launch.
- 01:23 local: running at 2x (2.5 campaign hours). Blue took FOB Tang-e Dalan (handover worked; old red airwing now spams `Request denied! No airbase`, new finding 0). Units 643, deaths 134, aircraft lost 15, map objects 488, errors 0, Lua 295 MB (high 405, rising), MOOSE event handlers 711 (rising). 2 more pad refusals, 3 ANTIFREEZE, 2nd Scud launch. Reload due about 03:07.
- 02:23 local: running at 2x (4.0 campaign hours, about 10:23 UTC). No ground fighting since 09:23 (deaths 134, units 643 unchanged), FOB Tang-e Dalan secured for blue at 10:13 on the timeout. Old red airwing still spamming (143 in total). MOOSE event handlers 825 (rising), Lua high 433 MB. 2 ANTIFREEZE, 2 more Scud launches, errors 0. Reload due about 03:07.
- 03:23 local: the reload happened at 03:09 (11:09 UTC) and worked (save, load, continue from 6.0 campaign hours), but the reloaded single-player mission sits at its briefing: the log has been silent since 11:09:18. Before it: no ground fighting for 3.5 campaign hours (deaths stuck at 134), 23 aircraft lost, 6 Scud launches, old red airwing spam 231 in total, MOOSE event handlers 855, Lua high 466 MB, errors 0.
- 04:23 local: still waiting at the briefing (finding 8). Only 23 new log lines this hour, all at 12:09 UTC: Windows audio devices unplugged and plugged again (the monitors going to sleep), no script line, no error. Nothing else to collect until the mission runs again.
- 05:23 local: still at the briefing. 20 new log lines, all audio devices reconnecting (monitor sleep); no script line, no error.
- 06:23 local: still at the briefing. 22 new log lines, all audio devices reconnecting; no script line, no error.
- 07:23 local: still at the briefing. 24 new log lines, all audio devices reconnecting; no script line, no error.
- 08:23 local: still at the briefing; 22 new log lines, all audio devices; no script line, no error. Morning summary written; hourly checks stopped.
