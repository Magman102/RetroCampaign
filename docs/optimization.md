# Optimisation strategy

Goal (plan section 14): a server that runs for days with flat memory, unit count and mark count, and no repeating errors. This file says how cost is measured, what is already bounded, and the order in which the remaining work should be done. Nothing here has been measured in DCS yet except the numbers quoted from the owner's logs.

## 1. Measure first

Every repeating job goes through `D.every`, which times it with `os.clock`. Every 30 minutes the log has:

```
[RC] timers (avg/max): commander 41.2/88 ms, front line 12.0/35 ms, ground live 3.1/9 ms, ...
[RC] stats: air=<active>/<flights>/<finished> ... units=<n> marks=<n> luaKB=<n>
[RC] air losses by killer: ...
```

Rules for reading them:

- A job over **50 ms** average is a visible hitch on a server frame. It is the next thing to slice or slow down.
- `luaKB` may swing (it did, 145 to 465 MB in a 4-hour run) but its low points must not climb from hour to hour. Rising low points mean something is being kept: look at MOOSE missions and flight groups first.
- `marks` and the number of timers must be the same at hour 1 and hour 20. The stubbed 24-hour test already checks both.

### Numbers from the owner's 0.14 run (first 45 minutes, 2x speed)

```
timers (avg/max): world spawn 123.6/1033 ms, commander 10.0/207 ms, autosave 1.5/3 ms,
                  air 0.7/9 ms, ground live 2.4/15 ms, front line 0.8/20 ms
luaKB 158113 -> 263005 in 30 minutes; marks 282 -> 284; units 1051
```

What they say:

- **The campaign script is not the load.** Every repeating job except the commander averages under 3 ms.
- **Commander**: one planning pass for blue took 81 to 207 ms in a single frame, every 10 to 15 minutes. That was the only recurring hitch from the script. Fixed in 0.15 by slicing (8 ms per half second).
- **World spawn** is start-up only: 383 groups in batches of 8 every half second, about 25 seconds. The 1,033 ms maximum is the last batch, which also starts the airwings and MANTIS. Nobody is in the mission yet, so it stays as it is.
- **Front line**: 20 ms for the grid in 0.14. The 0.15 line needs no grid.
- **DCS itself fell behind**: 222 `ModelTimeQuantizer: ANTIFREEZE ENABLED` warnings, most of them between minute 12 and minute 28, when the air battle peaked (15 aircraft lost by minute 23). That is DCS's AI and missile load at 2x speed, not a script timer. The 0.15 engagement limits should thin those fights; the spawn bubble would not have changed this.
- **Memory** rose by 105 MB in 30 minutes. One sample pair proves nothing; it needs the low points of a run of several hours.
- **MOOSE noise**: 80 `Cannot get the Positionable DCS Object for GetVec3` lines from MOOSE looking at units that had just died. Harmless, but each one is a log write.

### Numbers from the owner's 0.15 run (three hours, 40 fps reported)

```
timers (avg/max): commander slice 24/46 ms, front line 3.6/25 ms, ground live 3.7/23 ms,
                  autosave 2.4/10 ms, air 0.4/19 ms
luaKB low points: 156, 202, 209, 268 MB      units 1057 the whole time
559 ANTIFREEZE warnings; 96 aircraft lost in three hours
```

- The campaign's own jobs are a few milliseconds every one or two minutes. They do not explain one core at 100 %.
- What runs every frame is DCS's AI for 1,057 ground units (about 115 of them radar SAM groups), the AI flights, and MOOSE's own loops (9 airwings, up to 16 packages of flight groups, two MANTIS). Culling (0.17) removes the first of these wherever nothing is happening.
- One planner call takes about 24 ms, three times the 8 ms slice budget. The slice cannot split a single call; it is still five to eight times shorter than before.
- Memory low points rise by roughly 35 MB an hour. Not proven to be a leak in three hours; finished MOOSE missions and flight groups are the first suspects.

If the frame rate is still low with culling on, the next steps in order: lower `cull.maxLiveUnits` (the range then shrinks), lower `air.maxActivePackagesPerSide`, then switch `iads.enabled` off for one run to see what MANTIS costs.

## 2. What is already bounded

| Thing | Bound |
|---|---|
| Timers | 17 permanent ones, each a single instance; no per-event closures |
| Live campaign units | `cull.maxLiveUnits` (650) by shrinking the culling range; never below 45 NM around a front |
| Helicopter and transport flights | 4 per side in the air |
| Air defences | one pass over about 140 sites every 5 minutes; at most 2 sites per side on the move |
| Carriers | one position read per carrier every 2 minutes |
| Air packages | 8 active per side, 4 of them support; one launch per side per 3 minutes; 3-hour timeout |
| Planning | at most every 10 minutes per side, at least every 15; 40 packages per pass; 8 ms per half second |
| Front groups | 5 line groups + 2 infantry + artillery + roadblock per side and front; 2 extra assault groups |
| Convoys | 3 per side, recalled after 3 hours |
| Front drawing | recomputed at most every 5 minutes or after a large change; at most 330 line marks; no grid |
| CAP engagement | aircraft within 46 km of the station only |
| Other drawing | redrawn only when a thing's owner or state changes |
| Saving | only when state changed; a few KB |
| Unit re-check | 150 name lookups per 30 seconds |
| Scenery deaths | list capped at 500 |

## 3. Where the cost really is

1. **Live units.** Black Sea spawns about 1,050 units at start and keeps them all. DCS's own AI for ground units and especially for radar SAMs is the largest fixed cost, and it is paid whether or not anyone is near.
2. **MOOSE flight groups.** Each AI flight is a FLIGHTGROUP with its own state machine and timers. Sixteen packages of two to four flights each is the largest variable cost, and the most likely source of memory that is not given back.
3. **MANTIS.** One detection loop per side over 39 and 76 SAM groups.
4. **The commander.** One pass clones state many times. It is the heaviest single call the campaign script makes.

## 4. Order of work

1. **Read the timer line from a long run.** Decide with numbers, not guesses. Done once for 0.14 (section 1); the result was "slice the commander" (done) and "limit air engagements" (done).
2. **Spawn bubble for objectives (plan section 14). Done in 0.17 as culling; see README.** Original note: Keep live: everything within `bubbleKm` of a front, of any enemy base, of a player, or that is the target of an active package; every radar a side's MANTIS needs near the front. Everything else becomes a number in state and is spawned when one of those conditions becomes true. Expected effect: the deep rear of both sides (most of the 1,050 units) is not simulated. State already knows every unit's position and life, so this is a change in `rc_world` only, plus a "wake" call from `rc_air` when a package is assigned.
3. **Virtual convoys.** A convoy far from any enemy or player moves as a timer along its route and is spawned when an enemy package is assigned to it or a player comes near.
4. **Slice the commander.** Done in 0.15: one planner call (one package) at a time, 8 ms per half second, one side at a time.
5. **Release finished MOOSE objects.** After a package ends, check that its AUFTRAG and flight groups are no longer referenced; if `luaKB` low points climb, find who holds them.
6. **Front line field.** Done in 0.15: the grid is gone; the line is computed from the line groups of each front.
7. **The spawn bubble (item 2) waits for a longer run.** The 0.14 log does not show the idle rear units costing frames. Build it if a run without a large air battle still shows ANTIFREEZE warnings, or if two clients report a slow F10 map.

## 5. Knobs that trade realism for load (no code change)

| Setting | Effect |
|---|---|
| `air.maxActivePackagesPerSide`, `maxSupportPackagesPerSide` | fewer AI flights |
| `air.grouping` | 2-ship groups instead of singles (fewer groups for the same aircraft) |
| `ground.maxGroupsPerSidePerFront`, `infantryGroups`, `maxUnitsPerGroup` | fewer live ground units at the front |
| `logistics.maxConvoysPerSide` | fewer convoys |
| `commander.minReplanSeconds`, `topUpSeconds` | less planning |
| `draw.front.seconds`, `maxSegments`, `draw.routes` | fewer mark changes |
| `iads.enabled` | no MANTIS loops (SAMs act on their own) |

## 6. Check before calling a build "server ready"

- 24-hour run: `luaKB` low points flat, `marks` flat, no repeating error, timer averages under 50 ms.
- Restart in the middle: same unit count after the restart as before it, minus what died.
- Two clients connected: F10 map stays responsive with all drawings on.
