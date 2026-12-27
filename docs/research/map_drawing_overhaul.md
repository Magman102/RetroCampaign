# F10 map drawing: better looks, fewer marks (proposal)

Status: **approved and implemented** (2026-11-28), with these owner decisions:
- F1a is the default, with F1b as an option. Ticks are off.
- T1 and X1 are allowed. FARP pads are for the own side only.
- Flashing and R1 are off by default. The setters have a fallback.

**After the first DCS look (2026-11-28):**
- DCS text keeps its screen size while shapes scale, so S1/E1 plates are off. The site code now goes in the label.
- F1's band, one box per front, looked poor. The default front is now style `"edges"`: the border between the sides as one smooth blue edge and one smooth red edge across all fronts.

See CHANGELOG "After 0.4.0-pre1" for what was built and the measured mark counts. It has been tested only in the stub; nothing has been tried in DCS. The DCS check from section 4.1 is [map_drawing_dcs_test.lua](map_drawing_dcs_test.lua).

Owner's request: "find better or more interesting ways to draw everything, the frontline, the fobs, strike targets, anything else drawn. try to stay as optimized as possible."

This builds on [target_map_markings.md](target_map_markings.md) (A-lite, now in the code). The verified API table there still applies.

---

## 1. What is drawn now, and what it costs

**How this was measured.** A scratch profiler (outside the repo) wrapped every `trigger.action` mark call in the stub. It recorded which module made each mark, then ran the stubbed `normal` world for 24 h on the current build (commit 5fd30a0 + working tree).

| Module : call | Golan: live marks | Golan: adds / removes per 24 h | Syria North: live marks | Syria North: adds / removes per 24 h |
|---|---|---|---|---|
| `rc_frontline` : lines | 100 (peak 200) | **2,800 / 2,900** | 200 (peak 400) | **9,600 / 9,800** |
| `rc_draw` : freeform (target boxes, plates, icons) | 176 | 2 / 0 | 458 | 2 / 2 |
| `rc_draw` : lines (routes, leaders, pictograms) | 85 | 0 / 39 | 99 | 1 / 2 |
| `rc_draw` : circles (bases, site rings) | 28 | 0 / 0 | 64 | 1 / 1 |
| `rc_draw` : text | 25 | 0 / 0 | 55 | 1 / 1 |
| **Total live** | **416** | | **876** | |

Two smaller sources were not used in the stub run: the JTAC marks (`rc_jtac`) and the tanker tracks (`rc_support`, 5 marks per track, own coalition).

**What this shows:**
- **The front line is about 98 % of all mark traffic.** It redraws all its line segments, up to 330, every time any line group moves about 500 m and 300 s have passed. During each swap the count briefly doubles, because the new line is drawn before the old one is removed.
- Everything else is nearly static. The cost there is the **number of live marks**, which every joining client receives: Syria North has about 460 freeform shapes, and about 160 of those are plates.
- None of the current drawings use the in-place setters: colour, text, radius and position updates all go through remove and redraw.

---

## 2. Options

Mark costs are for Syria North, the largest campaign tested.

### F. Front line (the big win)

**F1. Draw each front as one freeform "band" instead of hundreds of line segments.**
- One closed `markupToAll(7, ...)` shape per front stretch: along the blue edge, then back along the red edge. Outline in the FLOT colour, a light fill between the edges ("no man's land"). This reads more like the DCS trailer look than three thin lines.
- MOOSE already draws freeforms with any number of points (`COORDINATE:MarkupToAllFreeForm`, `Moose_.lua:19249`).
- **Cost: 200 live → about 4.** Churn per day: 9,600 → about 200.
- **Risk.** MOOSE fills its polygon zones with triangles and has its freeform path switched off (`ZONE_POLYGON_BASE:DrawZone`, `Moose_.lua:11616`). That hints that DCS fills **concave** freeforms wrongly; the band is concave. Two fallbacks:
  - **F1a:** outline only, no fill. Nothing is filled, so nothing can be filled wrongly. Same cost.
  - **F1b:** a strip of convex quads, one per sample pair, with fill. About 20 per front, so about 60 live and about 3,000 a day. Still 3× cheaper.
- Water skipping (`skipWater`) cannot apply inside one shape. The band would be split where it crosses open sea.

**F2. Redraw only when the drawn line really moved.**
- Today's trigger is "any line group moved 500 m". Instead, compare the new polylines with the drawn ones and redraw only if a sample point moved more than about 1.5 km, or after a capture or collapse (`requestRedraw`, as today).
- Same look, fewer swaps. In the stub the front swapped 48 times in 24 h; I expect a third to a half of that, but have not measured it.
- Cost: no marks.

**F3. Own-side push arrows (coalition only).**
- One `arrowToAll` per front for the side whose stance is attacking, shown to that side only. It points at the enemy base or the commander's main effort.
- Hoggit: the arrow points at **`startPoint`**. MOOSE `COORDINATE:ArrowToAll` swaps the arguments for that reason (`Moose_.lua:19338`).
- Updated only when the stance or the target changes. Cost: 1 to 2 marks per side.

**F4. FLOT ticks.** These go away with F1. Optionally keep 1 short tick line per 10 km, about 15 marks, or drop them.

### S. Strike targets (A-lite, already built)

**S1. Cheaper plates.**
- Replace the pictogram strokes (4 to 8 marks per plate) with **one square + one text code** (`FUEL`, `AMMO`, `FAC`, `PWR` ...).
- About 160 → about 100 live in Syria North. That is also the one change that keeps the plates readable if fonts turn out to keep a fixed screen size.

**S2. "Under attack" in the label.**
- When a target building is hit (or a site loses one) within the last 10 min, the label reads `BONGO - fuel depot - 3 of 4 standing - UNDER ATTACK`, using `setMarkupText`.
- Cost: 0 marks, 2 text updates per attack.

**S3. Status by colour instead of redraw.** A damaged or destroyed site would change ring and plate colour with `setMarkupColor` / `setMarkupColorFill` instead of a remove and redraw (6 to 10 marks). This depends on test T1 below.

### B. Bases

**B1. Status line per coalition.**
- An own-coalition text under each own base, e.g. `Kobuleti - fuel 64% ammo 80% - runway OK`. The data comes from `RC.logistics.level` / `stockOf` and `cp.runwayDamaged`.
- Updated with `setMarkupText` at each turn or delivery. The enemy does not see it.
- Cost: 1 mark per own base, about 30 in Syria North for both sides.

**B2. Contested and captured.**
- Contested bases are purple today. Add the time since the contest started to the label, e.g. `CONTESTED 4 min`, updated each minute with `setMarkupText`.
- A freshly captured base keeps a dashed ring in the new owner's colour for 30 min.
- Cost: 0 to 1 marks per event.

**B3. Flashing "under attack".**
- Foothold flashes outlines with `setMarkupColor` once a second.
- Cheap in marks, but it means 1 call a second per flashing base. **Only if T1 shows colour changes reach clients**, and capped at 3 bases.

### E. FOBs, motorpools and FARP pads (`rc_ground` emplacements)

**E1. One style for all owned sites.**
- Today each emplacement is a 1.5 km pictogram in the owner's colour, 3 to 6 marks.
- Make it the same small plate as the targets (square + text code `FOB` / `MP`, 2 marks) plus the FOB's name as its text.
- Same cost or less. FOBs and motorpools then read as one family with the strike targets.

**E2. Dynamic FARP pads, own coalition only.**
- A `FARP` text at each own spawnable pad, so players know where they can spawn.
- 1 mark each, own coalition. Owner decision on whether the enemy should see them.

### T. Threat rings (needs an owner decision: plan.md section 12 says units are never drawn)

**T1. "SAM engaged here", coalition only.**
- When an enemy SAM fires (`S_EVENT_SHOT`, initiator is a unit of a known SAM objective; Hoggit: "Occurs whenever any unit in a mission fires a weapon"), the victim's coalition gets:
  - a dashed red circle of that site's `threatRange` (already exported, used by `rc_air` and `rc_commander`);
  - a text, e.g. `SA-6 - fired 12 min ago`, updated by `setMarkupText`.
- It expires after 45 min. Mobile SAMs (`rc_mobilesam`) make this fair by design: the ring is a **last known** position, not live tracking.
- Cost: 2 marks per remembered site, capped at 15 per side (≤ 60 live).

**T2. Not proposed: live rings for every SAM.** That breaks fog of war and pillar 12, and moving SAMs would need constant redraws.

### R. Supply network

**R1. One mark per route.**
- Routes are drawn as one line per segment today (99 live in Syria North). A closed freeform that runs out along the route and back would draw the same polyline as **1 mark per route**.
- **Not verified:** how DCS renders such a zero-area shape. Try it in the same DCS session as F1. Fallback: keep the segments.

**R2. Restyle "in use" / "cut" in place.** Use `setMarkupColor` and redraw only when the line type has to change. `setMarkupTypeLine` is "NOT synced with multiplayer clients" (Hoggit), so a change of line type still needs a redraw.

### U. How updates happen (all modules)

1. **Prefer in-place setters** over remove and redraw: `setMarkupText`, `setMarkupColor`, `setMarkupColorFill`, `setMarkupRadius`, `setMarkupPositionStart` / `End` (all on Hoggit, added 2.5.5). They change one mark instead of sending a removal and a new shape to every client. Text is already used this way (A-lite labels).
2. **Spread big redraws.** The front's 200 to 330 adds land in one frame today. With F1 this goes away; without it, draw over 3 to 4 scheduler ticks.
3. **A hard budget per module** (front, targets, bases, intel), logged once when exceeded. Today there is only one global `markBudget = 1200`.
4. **Coalition split**, written down once:

   | Who sees it | What |
   |---|---|
   | everyone | front band, base circles and names, site rings, labels and plates, routes |
   | own coalition | base status (B1), push arrows (F3), FARP pads (E2), threat memory (T1), tanker tracks (already), JTAC marks (already) |
   | configurable | target boxes (`targetDetail`) |

### X. Extras that make the map more interesting

- **X1. Recent ground fighting.** A small red `x` text where a ground unit died in the last 30 min, capped at 12 for everyone. It shows where the war is hot without drawing units. Cost ≤ 12 live, about 1 add and 1 remove per kill (capped).
- **X2. Commander's intent board (own coalition).** The main-effort base gets a short label, e.g. `MAIN EFFORT: capture Maykop`, from `RC.commander.focusOf(side)`. Cost: 1 mark per side.
- **X3. Capture progress on contested bases** (see B2).

---

## 3. Totals (Syria North)

| | Live marks | Front churn per day |
|---|---|---|
| Today | 876 | 9,600 adds + 9,800 removes |
| F1a + F2 + S1 + E1 | about 620 | about 100 to 200 |
| … + B1 + F3 + T1 (cap) + X1 | about 740 | same |

So the map gets more information, and the mark traffic drops by about 95 %.

---

## 4. Recommendation and order

1. **Run one DCS test first** (about 30 min, no code):
   - Does a concave freeform fill correctly?
   - How does a long thin freeform render?
   - How does a zero-area "polyline" freeform render?
   - Do text sizes stay fixed on screen?
   - Do `setMarkupText` / `setMarkupColor` reach a second client?
   - Where are the existing A-lite labels anchored?

   Every option above depends on these answers. A tiny test mission with one script can answer them all.
2. **F1 (or F1a/F1b, depending on 1) + F2.** This is the optimisation that matters.
3. **S1 + E1**: one plate style for targets, FOBs and motorpools; fewer marks.
4. **B1 + F3 + X2**: own-coalition information, cheap.
5. **T1 and X1**, if the owner accepts threat memory and kill markers under the "units are never drawn" rule.

## 5. Owner decisions

1. Is the front band (F1) OK in place of the three thin lines? Keep FLOT ticks?
2. Threat memory (T1) and recent-fighting marks (X1): allowed under plan.md section 12?
3. Should the enemy see dynamic FARP pads (E2)?
4. Should flashing (B3) be allowed if T1's sync test passes?

## 6. Not verified

- No rendering in DCS: freeform fill, zero-area shapes, text scale, setter sync in multiplayer.
- The churn numbers come from the stubbed ground war, which moves less than a real one, so the real front churn is likely higher.
- F2's saving is estimated, not measured.
- No DCS mark limit is documented.

Sources:
- Hoggit pages for `arrowToAll`, `quadToAll`, `lineToAll`, `setMarkupRadius`, `setMarkupPositionStart` / `End` and `S_EVENT_SHOT` (fetched 2026-11-28);
- `Moose_.lua` lines 11616-11685 (polygon fill by triangles and borderline as lines), 19249-19322 (freeform with any number of points), 19338 (arrow);
- earlier sources in [target_map_markings.md](target_map_markings.md).
