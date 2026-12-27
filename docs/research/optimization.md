# Optimisation research: where the time and memory go (0.3.0-pre2)

Research only. No source file, build, conversion or installed mission was changed. Every number below comes from:

- the owner's DCS logs (`Saved Games\DCS\Logs`: `dcs.log` = Aleppo Insurgency + Dust To Dust, 24 Nov 01:17 to 03:04; the three crash archives of 23 Nov = Battle for Syria North; `dcs - Copy.log` = Slava Ukraini);
- a profiler run of the stubbed runtime on a copy of the project (Syria North, culling, dressing and scaling on, MOOSE stub, 6 simulated hours);
- small benchmarks in a Lua 5.1 VM (lupa), including the owner's real Dust To Dust save file.

The older strategy file is `docs/optimization.md`. This file adds measurements and a ranked list.

> **Status, 23 Nov:**
> - **Done:** Q1 to Q4 and the test-runner items (see `docs/CHANGELOG.md`, 0.3 pre-release 2, "Lag over a session").
> - **Q2 changed when it was done.** The parking refusals had a root cause: MOOSE gives a returned asset its squadron's takeoff type, not the airwing's. So FOB helicopters lost their air start after one sortie. The fix sets the takeoff on every squadron, and the 5-minute cancel stays as a safety net.
> - **Left for later:** L1 (the planner) by the owner's choice, and Q5, Q6 and L2 to L5. Nothing here has run in DCS yet.

---

## 1. Summary

**The campaign script is still not the main frame cost, but it has three real problems:**

1. **Single-frame hitches.** The averages are small, but some jobs do all their work in one frame:
   - the start-up spawn (855 to 1,518 ms);
   - waking a culled area (365 to 517 ms per tick before `spawnBudgetMs`, 62 ms after);
   - the ground live tick (max 216 to 517 ms);
   - the front line (max 117 ms);
   - the autosave (max 65 ms, every minute).
2. **Garbage.** Lua memory goes up and down between about 150 and 500 MB within 30 minutes. In the stub, the campaign's own code makes about **150 MB of garbage per simulated hour**, while its live data is only 9 to 10 MB. Most of it comes from three jobs: the autosave, the commander slices and the capture check. DCS's own API calls make more garbage than the stub's (every `getByName`, `getUnits` and `getPoint` builds new tables), so the real figure is higher. Lua's collector has to work through all of it, in whatever frame it happens to run.
3. **A MOOSE request that retries for ever.** In Dust To Dust, two red FOB airwings retried a request that MOOSE kept refusing ("not enough free parking spots") about every 4 to 10 seconds for 90 minutes. That is about 700 refusals, and each one scans the pad's parking spots with `ScanObjects`. It is the only steady, growing cost found in the logs that the campaign can stop.

**What grows over a session:**

- Lua memory peaks: Dust To Dust 147 → 325 → 297 → 369 → 446 MB over 4 campaign hours; H3 (20 Nov) 224 → 582 MB.
- The campaign's own live data grows slowly: 8.8 to 10.0 MB over 6 stubbed hours, about 0.2 MB an hour. That cannot explain hundreds of MB.
- Everything else in the Lua heap is MOOSE: 147 MB at start in Dust To Dust. There is no counter for it yet, so the first suggestion is to log one.

**What is already fixed and shows in the logs:**

- **Blind artillery.** Map objects destroyed per run went from 5,764 (Syria North, before the fix) to 394 to 482 (later runs).
- **The wake budget.** `world wake` went from 365 to 517 ms per tick to 62 ms average (Dust To Dust).
- **ANTIFREEZE.** The worst wave (223 warnings, Syria North, 22:17 to 22:29) came during the opening air battle. Dust To Dust at 4x speed had 64 warnings in 1.5 hours.

---

## 2. Evidence

### 2.1 DCS logs (`[RC] timers (avg/max)` and `[RC] stats:`)

| Run | Units live | Marks | luaKB (30-min samples) | Worst timers (avg/max ms) | ANTIFREEZE |
|---|---|---|---|---|---|
| Syria North 20:33 (before the fixes) | 673 → 708 | 767 → 782 | 251k, 492k, 407k, 348k | world wake 365/1393, world spawn 90/1518, ground live 50/517, front line 28/112 | 71 |
| Syria North 22:10 | 675 → 687 | 811 → 817 | 252k, 257k, 362k | world wake 517/1030, world spawn 50/1384, ground live 36/342 | 223 |
| Syria North 22:57 | 644 → 681 | 812 | 249k, 497k | world wake 216/965, ground live 28/201 | 40 |
| Slava Ukraini (small) | 183 to 188 | 280 to 380 | 89k → 236k | world spawn 740/1535, ground live 48/394 | 15 |
| Dust To Dust 01:35 (4x speed, newest code) | 563 → 643 | **1,972 → 2,003** | 147k, 326k, 218k, 298k, 215k, 370k, 308k, 274k, 446k | autosave 13.6/65, front line 11 to 19/117, ground live 10 to 24/249, commander slice 9 to 10/32, world wake 62/186 | 64 |

What the table shows:

- **The jobs that run all session** are the autosave (13 to 14 ms every minute on Dust To Dust), the front line (11 to 28 ms a minute), the ground live tick (10 to 50 ms every 2 minutes) and the commander slices (9 to 10 ms, twice a second while planning). Spread over time this is well under 1 % of a core. Each run of them is still a 10 to 250 ms frame.
- **Saves are almost every minute:** `saves=183` at campaign hour 4.0. The state is nearly always dirty.
- **Dust To Dust has 2,000 F10 marks.** Every mark goes to every client when it joins, and the F10 map draws them all.
- **The timer line hides most jobs.** It shows the top 6 by total since the mission started. The start-up jobs (world spawn, dress spawn, world wake) hold three of the six places for the whole session. Air, capture, reconcile and JTAC never appear.

### 2.2 MOOSE in the logs (line counts, `dcs.log`)

| Line | Count | When |
|---|---|---|
| `DATABASE._RegisterGroupsAndUnits` | 1,171 | start-up only (MOOSE registers the mission's groups) |
| `DATABASE._RegisterDynamicGroup` | 395 | each spawned group; most in the first 20 min |
| `AIRWING._FindParkingForAssets ... No free parking spot for asset RCSQ027_AID-93/94, RCSQ028_AID-95` | 705 | **steady from 01:42 to 03:15** |
| `AIRWING._InfoMessage ... FOB Tang-e Dalan red / FOB Fars Border red: Request denied! Not enough free parking spots` | 576 + 123 | **same period, about 160 per 10 minutes** |
| `UNIT.GetVec3 ... Cannot get the Positionable` | 4 | harmless |

The refusal comes from `WAREHOUSE` (Moose_.lua:54357-54362). The request stays queued and is tried again at every warehouse status. Each try runs `WAREHOUSE:_FindParkingForAssets` (Moose_.lua:54620), which calls `ScanObjects` for units, statics and scenery at each parking spot.

The runtime already cuts a FOB flight down to the pad's total number of spots (`requiredAssets`, rc_air.lua:126-137). That does not help when the spots exist but are taken, for example by a parked or landed helicopter.

### 2.3 Profiler (stub, Syria North, 6 simulated hours, own code only)

| Job | Runs | Avg ms | Max ms | Garbage per run | Garbage in 6 h |
|---|---|---|---|---|---|
| commander slice | 517 | 2.6 | 15 | 628 KB | 325 MB |
| autosave | 370 | 4.5 | 13 | 598 KB | 221 MB |
| capture | 739 | 0.36 | 3 | 166 KB | 123 MB |
| reconcile | 739 | 0.21 | 1 | 129 KB | 96 MB |
| ground live | 184 | 1.2 | 4 | 256 KB | 47 MB |
| front line | 369 | 0.17 | 1 | 55 KB | 20 MB |
| dress spawn (start-up) | 57 | 1.3 | 6 | 353 KB | 20 MB |
| economy | 370 | 0.13 | 49 | 33 KB | 12 MB |
| all others (jtac laser, tanker near, air, iads, support, ...) | | | | | under 7 MB each |

- **Total:** about 900 MB of garbage in 6 hours (150 MB an hour).
- **Live heap after a full collection:** 8.8 MB at 0.2 h, 10.0 MB at 6.2 h.
- **In the stub,** DCS calls return plain tables and MOOSE does nothing. Real times are higher; the DCS log shows autosave at 13.6 ms against 4.5 ms here.

### 2.4 Benchmarks

- **Serializer** (`rc_persist` `writeValue`) on the real Dust To Dust save (219 KB): 12 ms and 917 KB of garbage per save. That matches the 13.6 ms autosave in DCS, so serializing is the whole cost of a save.
  - A leaner version (cached tab strings, `key = ` for plain names, no `%q` for plain strings) took 11.6 ms. Most of the time is sorting keys and formatting numbers.
  - **Saving less often is the lever, not a faster serializer.**
- **Data file** (Dust To Dust, 1.0 MB): parsing takes 18 ms and running it 3 ms, once at mission load. 20 % of the file is indentation; stripping it saves 2 ms. **Not worth changing.**

---

## 3. Ranked suggestions

Ranked by expected gain against the owner's complaint (lag that grows over a session), then by effort. Every one must keep the 90 stubbed scenarios passing.

### Quick wins (small code, low risk)

#### Q1. Measure what is not measured yet (diagnostics; do this first)

- **What:** two changes to the stats output.
  - `D.timingSummary` (rc_dcs.lua:39) and the `stats` timer (rc_main.lua:212):
    - report per window (reset the counters at each summary) instead of since the mission started;
    - list every job over 0.5 ms average, or over 50 ms max in the window;
    - add each job's share of the window (ms per minute).
  - A memory line every 30 min, sampled by a cheap 10 s job:
    - `collectgarbage("count")` lowest and highest in the window;
    - MOOSE's own registries: count of `_DATABASE.GROUPS`, `.UNITS`, `.STATICS`, `.FLIGHTGROUPS`; `_SCHEDULEDISPATCHER.Schedule` (schedulers) and `.KeepAlive`; the handler count per event id in `_EVENTDISPATCHER.Events`; the summed mission queues of the airwings.
  - All these fields exist in this `Moose_.lua`: DATABASE fields at the `DATABASE={` block; `SCHEDULEDISPATCHER.Schedule` and `KeepAlive` at lines 7939-7963 and 8090-8101; `_EVENTDISPATCHER` at 132057. Read them with `pairs` only, never change them.
- **Gain:** none by itself. It turns "luaKB climbs" into "this MOOSE table climbs", which decides between L3 and L4 below.
- **Risk:** none to play. The 10 s sampler is one `collectgarbage("count")` call.
- **Effort:** about an hour.
- **Check:** a stubbed test that the window resets and that start-up jobs drop out of later lines. In DCS, the new lines.

#### Q2. Stop a mission that MOOSE keeps refusing for lack of parking

- **What:** in `rc_air` (the air tick, `A.tick`), for each mission handed to an airwing:
  - if it has been queued or requested for more than about 10 min without starting (`AUFTRAG:IsQueued(legion)` / `AUFTRAG:IsRequested(legion)`, Moose_.lua:91890-91903);
  - and its home is a FOB pad (`A.padSpots[sq.cp]`):
  - cancel it (`AUFTRAG:Cancel()`, the FSM transition at Moose_.lua:90461), let the existing `retire` / `A.purgeRetired` take it out of the airwing, and release the package so the commander can plan again.
  - Better still: keep at most one queued flight per pad at a time.
  - Log it once: `air: <base> has no free spot on its pad; <task> cancelled after N min`.
- **Gain:** removes about 700 parking scans per 90 min on Dust To Dust, and the log lines with them. Other campaigns with busy FOBs will gain the same.
- **Risk:** low. A flight that would have left once a spot freed up is planned again in the next pass instead.
- **Effort:** half a day.
- **Check:** a stubbed scenario where `MSTUB` keeps a mission requested, then it is cancelled and retired after the limit. In DCS: no more than a few `Request denied! Not enough free parking spots` lines per hour.

#### Q3. Autosave every 5 minutes, at once after big events

- **What:** set `persistence.saveSeconds` (rc_config.lua:38) from 60 to 300. Keep the forced saves (mission end, restart). Add `P.saveSoon()`: a save in the next 5 to 10 s, called after a capture, a turn and a player bank. Today the state is dirty almost every minute (183 saves in 4 campaign hours).
- **Gain:**
  - Dust To Dust: one 12 to 14 ms (max 65 ms) save per 5 min instead of every minute;
  - about 1 to 1.5 MB less garbage a minute (917 KB measured from serializing, plus the snapshot);
  - in the stub, 221 MB of the 900 MB.
- **Risk:** a DCS crash loses at most 5 min of deaths and stock changes. Captures and turns are saved within seconds.
- **Effort:** one hour.
- **Check:** the `restart` and `crash` scenarios still pass. A stubbed check that a capture is on disk within 10 s. In DCS: `saves=` grows about 12 per campaign hour.

#### Q4. Read positions once per capture check, and only near the base

- **What:** `G.captureCheck` (rc_ground.lua:3163-3253).
  - Today it calls `unitsInside` (rc_ground.lua:3145) for every group in `G.groups`, for every capturable base at a front. Each call is `Group.getByName` + `getUnits` + one `getPoint` per unit. That is bases × groups × units DCS calls every 30 s.
  - Instead, build one table at the start of the check: group name → unit positions, one read per group. Then test every base against that table.
  - Also skip groups that cannot reach a base: those whose record belongs to a front of a different pair of bases, and that were last seen farther away than the capture radius plus 20 km. Use the cached lead position, or read it once.
- **Gain:** in the stub 166 KB per check (123 MB in 6 h). In DCS the number of API calls drops by the number of front bases (10 to 15 in the larger campaigns). This is the largest per-tick DCS call count in the ground code.
- **Risk:** none to play when done as a cache. The skip by distance must use a generous margin (groups move about 7 km in 30 s at most on roads).
- **Effort:** half a day.
- **Check:** the `capture`, `frontwar` (contested base) and `ground` scenarios. A stubbed counter of `Group.getByName` calls per check (the stub can count them).

#### Q5. Split the remaining one-frame spawns

- **What:**
  - **Start-up.** The last `world spawn` tick (rc_world.lua:743-761) runs `onDone`, which starts the air war, the airwings, MANTIS, logistics, ground, front line, defence, naval, missiles, CTLD, players, support, JTAC, shop and dressing in one frame (rc_main.lua:99-117). That is the 855 to 1,518 ms maximum. Run each `D.try` step in its own 0.5 s tick, keeping the order.
  - **Missile sites.** `W.wake(objective, true)` (rc_world.lua:600-606, used by `rc_missiles.lua:176`) spawns a whole objective in one frame. Spawn its first group now and put the rest at the head of `W.wakeQueue`.
- **Gain:** the start-up hitch goes from up to 1.5 s to several frames of under 200 ms. The missile wake, a few hundred ms once per 45 min per side, goes away.
- **Risk:** start-up order must not change. The air must still start after the world exists, which it does, since the steps still run in order.
- **Effort:** a few hours.
- **Check:** the `normal`, `missiles` and `fail` scenarios. In DCS: `world spawn` max under 300 ms.

#### Q6. Small garbage cleanups in loops (do them together with Q4)

- **What:**
  - `D.try("squad " .. name, ...)`, `"intercept " .. cp.name`, `"advance " .. cp.name` and similar build a label string on every call, even when nothing fails: 14 places in rc_ground, 7 in rc_air. Pass the label parts separately and join them only in the error branch (`D.try2(what, suffix, fn, ...)`).
  - `D.debug("lost " .. tostring(name))` (rc_events.lua:66) builds its text with DEBUG off. Guard it with `if RC.config.DEBUG then`.
- **Gain:** small: tens of KB per ground tick.
- **Risk:** none.
- **Effort:** one hour.
- **Check:** suite passes.

### Larger changes

#### L1. Commander: copy-on-write state clones in the HTN planner

- **What:**
  - `H.plan` (rc_htn.lua:54) clones the theatre state at every compound-task decomposition. `State:clone` (rc_commander.lua:319-331) copies 16 lists and 3 maps each time.
  - Make the clone share the lists. A task that changes a list goes through `state:mutable(field)`, which copies that one list the first time this clone changes it.
  - Every `effects` function that writes to a list field must use it. A grep for `state.<field>[...] =`, `table.insert(state.<field>` and `table.remove(state.<field>` finds them.
- **Gain:**
  - In the stub the commander slices are the largest source of garbage: 628 KB per slice, 325 MB in 6 h.
  - Most decompositions change one list or none, so most of that goes.
  - Planner calls also get faster. The owner's 0.15 run measured one call at 24 ms, three times the 8 ms slice budget; a slice cannot split a single call.
- **Risk:** medium. A task that changes a shared list in place by mistake would leak changes between backtracking branches and give a different plan. That is why it is not a quick win.
- **Effort:** one to two days, with a test that compares plans before and after the change on the three campaigns with a fixed `RC_SEED`. The packages must be identical.
- **Check:** `commander`, `air`, `reactions`, `cap` and `economy`, plus the plan comparison. In DCS: `commander slice` average under 5 ms, and a lower luaKB sawtooth.

#### L2. One shared position read per group per tick

- **What:**
  - The ground live tick, the capture check, the interception hunt, the front line, the culling anchors and the convoy arrival check each read group positions themselves (`leadPosition`, rc_ground.lua:246, and `unitsInside`).
  - Add `G.positions(now)`: it reads every live group's units once and keeps the result for, say, 20 s. Every job above uses it.
- **Gain:** DCS calls and the tables they build drop to one read per group per 20 s, from several. It also makes Q4 trivial.
- **Risk:** low if the cache time is shorter than the 30 s capture check. A position up to 20 s old is fine for every one of these uses.
- **Effort:** one day.
- **Check:** the ground, capture, frontwar, logistics and squads scenarios. A stub counter of `getUnits` calls per hour.

#### L3. F10 marks: fewer, and changed in place

- **What:**
  - **Front line.** `F.refresh` (rc_frontline.lua:270-285) draws the whole new line (up to 330 line marks) and then removes the old one, at most every 5 min. Compare the new segments with the old ones and replace only those that moved more than about 200 m.
  - **Base and site drawings** (rc_draw.lua:380-405): config switches for the extras, so the owner can try them off in multiplayer:
    - the second square border (line 390, "F10 lines have no width");
    - the cross on destroyed sites;
    - the route lines (`draw.routes`).
  - Dust To Dust has about 2,000 marks.
- **Gain:** little for the server frame. Real for clients: fewer markup messages, a faster join and a smoother F10 map. Not measurable without two clients.
- **Risk:** the look of the map; nothing in the play.
- **Effort:** a day for the front-line diff; an hour for the switches.
- **Check:** the `normal` scenario counts marks; a stubbed test that an unchanged front adds no marks on a recompute. In DCS: the `marks=` count, and how F10 feels with a client connected.

#### L4. Fewer live units (test before changing defaults)

- **Today:**
  - **Culling** keeps 560 to 710 units live (`cull.maxLiveUnits` 650, rc_config.lua:330), of which 270 to 360 are statics (dressing and buildings, never culled).
  - **Front groups:** about 19 line groups over 2 fronts in Syria North.
  - **Convoys:** 3 per side.
  - **The rest** is SAM and EWR sites near the fronts and around players.
- **What to try, one at a time, each for an hour at the same speed:**
  1. `cull.maxLiveUnits` 650 → 500. The range shrinks toward `minRangeNm` (45 NM) first. Play changes only away from the fronts.
  2. `dress.enabled = false` for one run. Statics are cheap for the CPU, but 215 to 360 of them are also F10 objects and network objects in multiplayer.
  3. `iads.enabled = false` for one run, to price MANTIS. MANTIS here runs two INTEL objects and one INTEL_DLINK per side (Moose_.lua:57454-57495), sweeping its EWR and SAM sets one group at a time every 0.1 s.
- **Gain:** unknown until measured. These are the knobs `docs/optimization.md` section 5 already names. Read ANTIFREEZE counts per hour and the frame rate next to the new timer line from Q1.
- **Risk:** each is a config change, undone by setting it back.
- **Effort:** test runs only.
- **Check:** ANTIFREEZE per hour, fps, `units=`.

#### L5. If the MOOSE counters from Q1 climb

What to do depends on which counter climbs:

- **`_DATABASE.GROUPS` climbs.** MOOSE never deletes a GROUP: `DATABASE:DeleteUnit` exists, `DeleteGroup` does not. Every front, convoy, assault and interception group with a new name stays. Reuse names from a small pool per front and kind (e.g. `RC|F|<cp>|<enemy>|<slot>`), so the same entries are reused.
- **`_DATABASE.FLIGHTGROUPS` climbs.** A FLIGHTGROUP leaves it only in `OPSGROUP:onafterStop` (Moose_.lua:114658-114701). A flight group that never reaches Stop (for example despawned by the runtime) stays registered, with its timers. Stop the FLIGHTGROUP when the runtime ends a package.
- **`_SCHEDULEDISPATCHER.KeepAlive` climbs.** Something keeps creating FSM delayed calls on objects that are gone. The counter names the class (`CallID` contains `GetClassNameAndID`), so log the top classes.

Each of these needs the Q1 numbers first; none should be done blind.

### Not worth doing

- **A faster serializer:** measured 12 → 11.6 ms. Save less often (Q3).
- **A smaller or binary data file:** 21 ms to load once.
- **Merging the small timers:** jtac laser (1 s), tanker near (10 s), stats sweep (15 s) and restart (20 s) cost under 0.01 ms per run in the stub. Each is one entry in DCS's scheduler; merging them saves nothing measurable.
- **`reconcile`:** 150 name lookups per 30 s, under 1 ms. Its garbage (129 KB per run in the stub) shrinks a little with L2, but it is a safety net worth keeping as it is.
- **Stripping MOOSE's trace calls** (`self:T({...})` and `self:F({...})` build their argument tables even with tracing off): that means editing `Moose_.lua`, which is shared code. Not suggested.

---

## 4. Converter

- **Run time:** not measured; converting was out of scope for this research.
  - The work is in Retribution, not the converter: importing `game` and pydcs, `GameGenerator(...).generate()` and `game.begin_turn_0(...)` (converter/generate.py:270-282: theatre, IADS network, squadrons, turn-0 procurement).
  - The converter's own export (export.py, luaser.py, miz.py, about 2,100 lines) only walks the finished game.
- **Cheap speed-up if needed:** time each phase once with `time.perf_counter()` around `generate_game`, the export and the .miz write. Only then decide; a re-export from a saved game (`load_save`, generate.py:309) already skips generation.
- **Data file:** 405 KB (Golan Heights Lite) to 1,013 KB (Dust To Dust, `out/scenic_inland`).
  - 20 % of it is tabs.
  - It loads in about 21 ms in Lua 5.1, once.
  - Its keys (`x`, `y`, `name`, `rcName`, `dcsName`, ...) are interned strings in Lua, so repeating them costs file size, not memory.
  - Leave it as it is. Readable data is worth more than 2 ms.
- **The .json file** written next to each data file (1.1 MB for Black Sea) is not used by DCS. Writing it is cheap.

---

## 5. Test runner

Measured on a copy of the project (`-j 3`, the three campaigns):

- **90 scenarios, all passing:** 113 s wall, 322 s of scenario time.
  - Black Sea 161 s, Syria North 118 s, Golan Heights Lite 43 s.
  - The longest scenarios: normal 26 s, air 25 s, growth 24 s, economy 14 s, logistics 14 s.
- **In long simulated runs, most of the scenario time is the runtime itself.** In the 6-hour profile, the autosave (370 saves) and the commander slices were 3.0 s of 4.9 s.

Suggestions, cheapest first:

1. **`-j 6`** (20 cores on this PC): the queue is already ordered longest first, so wall time should fall to about 60 to 65 s. The default stays 1, as the owner wants.
2. **Q3 above** (saves every 5 min) also speeds up every long scenario. A 24-hour scenario writes 1,440 saves today, 288 after.
3. **An optional LuaJIT pre-check:** `lupa` here also has `luajit21`.
   - Swapping the engine in a copy of `run_tests.py`, the four heaviest Black Sea scenarios all passed in 66 s of scenario time, against 125 s on `lua51`.
   - LuaJIT is not DCS's Lua 5.1 (e.g. `pairs` order), so it can only be a fast first pass (`--fast`); the final run stays on `lua51`.
4. **The stub scheduler** (`STUB.run`, dcs_stub.lua:69-86) scans every timer to pick the next one. With 23 timers that is well under 1 s per 24 hours; not worth a heap.

---

## 6. What could not be measured without DCS

- **MOOSE's share of the frame and the heap:** AIRWING and FLIGHTGROUP status loops, MANTIS and INTEL, CTLD, `EVENT:onEvent` on every shot and hit. The stub has none of it. Q1's counters are the way to find out.
- **Whether the parking refusals cost frames, not just log lines:** they almost certainly do, since `ScanObjects` runs each time, but by how much is unknown.
- **The real garbage rate of the campaign's own code with real DCS objects,** and how much of each GC cycle it causes.
- **How much the ANTIFREEZE waves come from the AI air battle, artillery shells, or time acceleration** (Dust To Dust ran at 4x: 30 campaign minutes every 7.5 minutes).
- **F10 and network cost of 2,000 marks with clients connected.**
- **Whether `group:destroy()` (culling) makes MOOSE drop its UNIT entries** (it listens for `RemoveUnit`; whether DCS sends it for a script destroy is not documented).
- **Conversion time per phase** (no conversion was allowed).

---

## 7. Top 5, in the order to do them

1. **Q1 diagnostics:** windowed timers plus MOOSE registry counts. Every later decision needs them.
2. **Q2:** cancel FOB missions MOOSE keeps refusing for lack of parking. Confirmed in the log: about 700 refusals and parking scans in 90 minutes.
3. **Q3:** autosave every 5 minutes, with a quick save after captures and turns. 12 to 14 ms and about 1 MB of garbage every minute today.
4. **Q4 + L2:** read group positions once per tick, starting with the capture check. Its DCS calls grow with the number of front bases × groups.
5. **L1:** copy-on-write state clones in the planner. The largest source of garbage in the campaign's own code (628 KB per slice).
