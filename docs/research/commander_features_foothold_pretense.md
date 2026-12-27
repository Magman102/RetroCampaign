# Commander features from Foothold, Pretense and AIEN (November 2026 resources)

Owner request: "take any good features and add them to our commanders". The new resources were:
- `Foot/`: Foothold's `zoneCommanderv2.lua` (115k lines), `AIEN.lua` (ground AI), `MA_Setup_Sinai_extended.lua`, Splash Damage 3.4.1;
- `Pretense/`: `pretense_compiled.lua`, `init.lua` and MIST 4.5.121.

**Licences.**
- Foothold has no licence text.
- Pretense allows personal use but asks that modified versions are not shared.

So no code was copied: each feature below is our own Lua, written against our state and the MOOSE in `Moose_.lua`.

**MIST.** Neither MIST nor the Pretense scripts are loaded, so there is no MIST/MOOSE mix. Pretense uses MIST for distances and tables only; we already have both in `rc_theater`.

## What our commanders already had from Foothold (0.3 pre 2)

These were already in place before this work:
- the main effort with hysteresis;
- counter-attack;
- the defensive plan;
- the air posture (CONSERVE / PRESSURE);
- air phases (SHAPE / ASSAULT);
- stance holds;
- launch order by doctrine;
- the doctrine personalities.

None of this was redone.

## Taken (built, stubbed tests only)

| Feature | Source | What it does here |
|---|---|---|
| **Player pressure** | Foothold `BattleCommander:_redReactive*` (counter-pressure by players) | Each enemy player in the air adds 3, 2 and 1 to the three own bases nearest him within 90 NM. The total is a threat in the defensive plan. A base with at least 10 points that include enemy fighters gets one more BARCAP round for 25 min, with a 25 min cooldown, and an urgent replan. Foothold uses this for red only and also hurries supply runs and upgrades its zones; we have neither zones nor upgrades, so it acts on the defensive plan and the CAP. |
| **Loss memory** | Foothold `Director:_battlefield*` (battlefield intelligence: route risk from sortie outcomes, 45 min half-life, 3 h expiry) | Packages and their losses are counted per target area (the base the target belongs to), by cause: an enemy aircraft or ground fire, from the kill event. A package into an area that cost at least 0.34 aircraft per sortie gets a fighter or SEAD escort, even where Retribution's threat circles would send none. Such an escort is optional: if none is free, the package still flies. Convoy trucks lost per road make the base that road feeds a defensive priority. Saved with the campaign. Foothold also moves its CAP stations and supply modes by the same numbers; we did not take that part. |
| **Hunters** | Foothold `BattleCommander:initHunter` / `_spawnHunterForPlayer` | An enemy player who has 8 ground or 4 air kills in one life has, at each further kill, a 25 % chance of a pair of fighters sent after him. They come from the nearest BARCAP squadron 30 to 200 NM away (MOOSE `AUFTRAG:NewINTERCEPT` on his group) and use that squadron's real aircraft. Once per life, at least 30 min between hunts, no helicopter pilots. The player's coalition gets a "watch your six" message. Foothold rolls 10 % and spawns 2 extra jets from a template; ours come out of the squadron's stock. |
| **Spotted fire** | AIEN fire missions (artillery fires on targets that ground units and drones report) | A battery fires at the enemy group of its front that one of its own line groups can see (line of sight, 6 km). Only when nothing is seen does it fire at a random point on the enemy line, as before. |
| **Counter-battery** | AIEN `counterBatteryRadarRange` / `counterBatteryPlanDelay` | A battery that fires is located by any live, powered enemy SAM or EWR site within 50 km. The nearest enemy battery within 25 km answers at the firing position about 160 s later (±35 %, on the next 2-minute front tick), with a 70 % chance. |
| **Losing-side boost** | Pretense `BattlefieldManager` (loss compensation, +15 % at most) | A side whose share of the land bases has fallen below its share at the start gets (start share − share now) × 1.25 more income, at most +15 %. Pretense measures from 50 %. In all three test campaigns that would have given blue +10 to 15 % at turn zero, only because red has more bases by design, so ours is measured from the start. |

## Looked at and not taken (ask if you want any)

| Feature | Source | Why not now |
|---|---|---|
| Mass attack | Foothold `triggerRedMassAttack` (CAP, strike and SEAD together on one airfield) | Our planner already builds packages with escorts; a coordinated wave needs launch-time grouping in rc_air. A good next step if the AI's air war feels piecemeal. |
| CAP assist | Foothold `_capAssist*` (blue CAP is sent where red CAP fights) | Needs live air-to-air tracking per station; the pressure CAP covers part of it. |
| Decoys before SEAD | Foothold `spawnDecoyAt` / `pushDecoy` | Needs TALD-type weapons per faction; most Retribution factions lack them. |
| Strategic bombers with escort and interceptor response | Foothold `StrategicBomber`, `DynamicBomber` | Retribution's strike packages already cover this; the interceptor response is close to the hunter. |
| Night SAM state | Foothold `_applyNightMantisState` | MANTIS settings; separate from the commanders. |
| Ground reactions: suppression, dismount, withdraw | AIEN `reactions`, `suppression`, `dismount` | Unit-level AI with heavy event handling; our squads already dismount and withdraw. A candidate for a later ground-AI pass. |
| GCI picture | Pretense `GCI` (BRA calls from radar detections) | A player helper; it belongs to the support work running in its own session. |
| Base modes by depth (front / supply / export) | Pretense `BattlefieldManager` | Our convoys already move surplus from rear bases forward. |
| Priority-zone override | Pretense `overridePriority` | Our main effort already does this, with scoring. |

## Not run in DCS

Everything above passes the stubbed tests only. The following can only be checked in DCS:
- whether `AUFTRAG:NewINTERCEPT` on a player's group takes off and engages (and whether MOOSE has the player's group in its database at once: it adds groups at birth);
- whether `coalition.getPlayers` units give `getDesc().attributes` with "Fighters" on a dedicated server;
- whether `land.isVisible` between two ground groups costs anything noticeable;
- whether `FireAtPoint` at a battery 15 to 25 km away is within the shooter's range (DCS simply does not fire if not; the log still says it answered).
