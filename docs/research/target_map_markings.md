# Strike target markings on the F10 map: research and 3 proposals

Status: the owner picked **A-lite** (section 5a), and it is **implemented** in `runtime/src/rc_draw.lua`. It has been tested only against the stub; nothing here has been tried in DCS. Proposals A, B and C stay below for reference. Each ends with the files it would touch and a rough effort estimate.

Owner's request (with an F10 screenshot of the Damascus area):

> "right now the map drawing are bland and dont attract attention as strike targets."
> "they overlap when some are too close."
> "if they were map objects instead of statics players wouldnt know which buldings to hit."
> "propose 3 ways either from your own or from other projects to have the infrastructure targets stand out while not getting in the way."

---

## 0. Summary

| | **A. Target plates + building boxes** | **B. Quiet symbols + target folders on request** | **C. Tasked targets light up + talk-on** |
|---|---|---|---|
| Idea | Redesign the map layer. Each site gets a small amber "target plate". Plates that would overlap are moved aside and get a leader line. Every target building gets a box drawn to scale, so it shows when you zoom in. | Keep the map quiet with small symbols in the style of Retribution's own map. The detail (coordinates, building list, map marks, smoke) comes from an F10 menu when a player asks. | Every site gets only a small status dot. The targets your side is actually tasked against stand out: a pin with a fixed screen size on the next building to hit, a flashing ring, and a 9-line-style talk-on with smoke. |
| Which buildings | Boxes around each target building; dead ones grey with a cross | Per-building mark points for the player who asked, plus coordinates and smoke | A pin that moves to the next living building, plus a talk-on and smoke |
| Needs player action | No | Yes (F10 menu) | Partly (talk-on, smoke) |
| Markups, Syria North (worst case) | about 500 to 800 | about 110 to 220 always on; marks only when asked | about 110 always on, plus 1 to 10 pins |
| Effort | 2 to 3 days | 2 to 3 days | 3 to 4 days |
| Closest real precedent | Retribution's MIL-STD status symbols; ME / F10 drawings | Retribution's map (fixed-size symbols, tooltip that lists the units) | Foothold (mission marks on target statics, flashing outlines, smoke and 9-line in its shop) |

**Recommendation: A, with B's "target list + smoke" menu added later.**
A fixes all three complaints with no player action, and it keeps pillar 5 ("infrastructure always shown to everyone"). The building boxes answer "which buildings" directly, and they also tell the real targets apart from the new `RC|D|` dressing. B's menu is cheap to add on top for players who want coordinates. Section 6 has the reasoning.

---

## 1. What is drawn today

### 1.1 Code

All campaign drawings come from `runtime/src/rc_draw.lua`. They go through the wrappers in `runtime/src/rc_dcs.lua:170-232`:

| Wrapper | DCS call | Coalition |
|---|---|---|
| `D.drawCircle` | `trigger.action.circleToAll` | hard-coded `-1` (all) |
| `D.drawLine` | `trigger.action.lineToAll` | `-1` |
| `D.drawPolygon` | `trigger.action.markupToAll(7, ...)` (freeform) | `-1` |
| `D.drawText` | `trigger.action.textToAll` | `-1` |
| `D.removeMark` | `trigger.action.removeMark` | – |

All markups are read-only. Mark ids come from one counter that starts at `draw.markIdBase = 7700000`. The front line (`rc_frontline.lua`) uses the same wrappers.

Infrastructure is drawn by `drawInfrastructure` (`rc_draw.lua:250-276`) through `drawIcon` (`rc_draw.lua:154-182`):

- **Shape.** A vector pictogram per category, taken from `ICONS`: factory sawtooth, ammo bunker, fuel tanks, oil derrick, power pylon, comms mast, warehouse shed, FOB compound. `derrick`, `warehouse` and `commandcenter` reuse other icons. FARPs are not drawn.
- **Size.** `draw.iconSize = 2200` is the *half*-size in metres, so every icon is **4.4 km across**. FOB and ship icons use `baseIconSize = 2600`.
- **Colour.** Body = owner colour at `iconFill = 0.55` opacity. Outline = owner colour × 0.45, fully opaque. So every red site is the same red blob.
- **Status.** Damaged adds a red slash and destroyed adds a red cross (each line drawn twice, 0.06 apart, because F10 lines have no width). Destroyed turns the body grey.
- **Labels.** Off (`infrastructureLabels = false`).
- **Cost.** 1 to 3 freeform polygons plus 0 to 4 lines, and 2 or 4 more lines when damaged or destroyed. That is about 3 to 9 markups per site.
- **Updates.** `R.refresh` runs every `draw.refreshSeconds = 60`. A site is redrawn only when its signature `owner|status` changes (remove and redraw). A building death therefore shows up within 60 s.
- **Coalition.** Everyone (`-1`). This matches plan.md pillar 5 and section 12: "infrastructure ... always shown to everyone".

The converter writes **no ME drawings** into the miz. `converter/miz.py` and `converter/export.py` have no `drawings` code.

### 1.2 Why it looks like the screenshot

- The icons are 4.4 km wide, but sites sit much closer than that. Numbers from the exported campaigns (script output, `out/*/RetroCampaign_Data.json`):

  | Campaign | Building sites | Target buildings | Buildings per site (min/median/max) | Buildings' distance from site centre (median/max) | Nearest other site (min / 25th percentile / median) | Sites with a neighbour within 4.4 km |
  |---|---|---|---|---|---|---|
  | Golan Heights (Damascus) | 23 | 92 (16 of them map scenery) | 1 / 4 / 8 | 75 / 128 m | 1.05 / 1.23 / 3.5 km | 13 |
  | Battle of Abu Dhabi | 26 | 100 | 3 / 4 / 9 | 82 / 215 m | 1.9 / 3.8 / 11.8 km | 6 |
  | Syria North | 55 | 335 | 4 / 5 / 9 | 50 / 215 m | 0.5 / 2.9 / 4.5 km | 24 |

  Every site's buildings sit within about 200 m of its centre. The icon around them is 4.4 km wide, about 20 times the size of the thing it marks. Any two sites closer than 4.4 km overlap, and that is half of Golan.
- **One colour for everything.** "Red site" and "red threat ring" are the same red, so targets do not stand out from threats or units.
- **No per-building information.** The icon sits on the site centre. Nothing says which of the 4 to 9 buildings are targets, or which are dead.
  - This matters more now that `rc_dress` adds neutral `RC|D|` statics around each target: guard huts, tents, `Building01_PBR`, berms. A pilot looking at the site sees 20 buildings and cannot tell the 5 that score.
- **Some targets *are* map objects.** In Golan, 16 of the 92 target "buildings" are Retribution **scenery** units: map buildings named by a trigger zone, with no `rcName` (`export.py:471-478`, `rc_state.lua:129`). The fuel site BONGO is one. These are exactly the case the owner describes: nothing on the ground or on the map marks them.

### 1.3 Data available for any new marking (no converter change needed)

- **Per site** (`S.objectives`, kind `building`): `id`, `name` (Retribution's codename, e.g. BONGO), `category`, `cp`, `owner`, `pos`, `groups`.
  - Categories seen: factory, fuel, ammo, ware, oil, derrick, fob, farp, power, comms, commandcenter.
- **Per building** (`group.units`):
  - `name` = `RC|U|<id>|<type>` for statics, or nil for scenery;
  - `type` (e.g. `Tech hangar A`, `Tank`, `.Ammunition depot`);
  - `kind` (`static` / `scenery`);
  - `alive`;
  - `src.pos` = x, y **and heading** (`_pth`, `export.py:72-77`);
  - scenery units also carry `src.zone` = {pos, radius}.
- **Footprints.** Length and width of every Retribution target static are in `S.data.unitTypes.static[type].size` (`layouts.target_sizes()`, merged by `export.add_dressing`). All 19 static types in the three campaigns above are covered, except `Oil platform`.
- **Status.**
  - `S.unitCounts(objective)` gives alive/total, which drives intact / damaged / destroyed.
  - **There is no "regenerating" state today.** Buildings do not come back; procurement only repairs runways (`rc_procurement.lua:247`). The proposals reserve a style for it.
- **Tasking.** `RC.air.active` holds each side's packages with `package.task` and `package.target`; the F10 "Mission board" already lists them (`rc_players.lua:73`). `RC.commander.focusOf(side)` gives the main effort.
- **Menus.** `rc_players.lua` already builds per-coalition F10 menus (`missionCommands.addSubMenuForCoalition` / `addCommandForCoalition`). `rc_stats.lua` builds per-group menus (`addCommandForGroup`) and sends per-group text (`outTextForGroup`).
- **Dressing** (`rc_dress.lua`, `converter/layouts.py`): neutral-country statics named `RC|D|<site>|<slot>`. They are in no objective and must **not** be marked as targets.

---

## 2. What other projects do

| Project | What it shows | Source checked |
|---|---|---|
| **DCS Retribution, miz drawings** | Only control-point circles (dotted white outline, owner fill at alpha 80/255, `TRIGGER_RADIUS_CAPTURE`), supply routes and front lines, all on the **Blue** ME layer. **No strike targets are drawn.** ME drawings have a real `line_thickness` (2 to 16), which script markups lack. | `dcs-retribution-dev/game/missiongenerator/drawingsgenerator.py` (110 lines, read in full) |
| **DCS Retribution, its own map** (React/Leaflet client) | One MIL-STD-2525 symbol per ground object, made with `milsymbol` at a **fixed 24 px** (`iconForTgo`, `client/src/components/tgos/shared.tsx`). Category maps to an installation entity: ammo → AMMUNITION_CACHE, factory → MAINTENANCE_FACILITY, fuel/ware → WAREHOUSE_STORAGE_FACILITY, oil/derrick → PETROLEUM_FACILITY, power → GENERATION_STATION, comms → TELECOMMUNICATIONS_TOWER, commandcenter → MILITARY_INFRASTRUCTURE (`theatergroundobject.py:320-346`). Status: `PRESENT_DAMAGED` if any unit is dead, `PRESENT_DESTROYED` if all are dead (`sidc_status`, line 94). A **hover tooltip lists the units**. Layers can be filtered by category. | local source |
| **DCS Retribution, strike flight plans** | One `STRIKE <target>` waypoint **per target building** (`location.strike_targets` loop in `game/ato/flightplans/strike.py:31`; `waypointbuilder.strike_point`). This is how Retribution itself tells a pilot which buildings to hit. | local source |
| **DCS Liberation** | Retribution is a fork of Liberation. I only checked Retribution's copy, so I make no separate claim about Liberation. | – |
| **Foothold** (`Foothold_SI_extended_6.4.8_Coldwar.miz` in this folder, `zoneCommanderv2.lua`) | **Zones**: `circleToAll` / `quadToAll` for everyone (line 4336). **Strike missions**: a read-only F10 **mark point** for the target coalition only, `trigger.action.markToCoalition(id, label, point, side, true, false)`, placed on the **first living target static** and labelled with the target name and "1" when there are several (lines 8963-8990). **Zone under attack**: outline flashes red/green once a second through `trigger.action.setMarkupColor` for a set time, Blue only, made dashed with `setMarkupTypeLine` (lines 26510-26558). **Shop items** include `smoke`, `flare`, `illum`, `9lineam` and `9linefm` (line 21779). `smokeTargets` puts red smoke (`trigger.action.smoke(p, 1)`) on 3 random living units or statics of the zone (line 23275). `illumTargets` drops `illuminationBomb` over 3 random statics (line 23431). Players also type commands into F10 mark points (`S_EVENT_MARK_*` handlers, line ~28376). | local miz, read |
| **Pretense** (Dzsek) | A web search summary says strike support and cruise missile strikes work only on zones "that have their information revealed", and that targets revealed by recon or spies persist between restarts (v1.6.3 / v1.7 notes). **I could not read the source or manual**: the GitHub repo returned 404 and the DCS file and forum pages returned 403. Treat this as unverified. | search result only |
| **OpsDCS / Persian Conflict** | **Not found.** No page for it turned up. I make no claims about it. | – |
| **DSMC** | A persistence tool that saves the mission state into a new .miz after each run (DCSServerBot docs). Nothing found about target marking. | [DCSServerBot DSMC page](https://special-k-s-flightsim-bots.github.io/DCSServerBot/extensions/dsmc.html) |
| **MOOSE** (`Moose_.lua` in this folder) | Thin wrappers over the same `trigger.action` calls: `COORDINATE:MarkToAll`, `:MarkToCoalition`, `:MarkToGroup`, `:CircleToAll`, `:RectToAll`, `:QuadToAll`, `:MarkupToAllFreeForm`, `:TextToAll`, `:ArrowToAll`, `:LineToAll`, `:RemoveMark`, `:Smoke`, `:IlluminationBomb`, plus `ZONE_RADIUS:DrawZone`. The `MARKER` class (line 34615) has `ToCoalition`, `ToGroup` and `UpdateText`. `UpdateText` **removes the mark and adds a new one** (`MARKER:Refresh` → `ToCoalition` → `Remove` + new id). `COORDINATE:ToStringMGRS` uses `coord.LOtoLL` and `coord.LLtoMGRS`. MOOSE adds nothing the raw API cannot do, so none of the proposals needs it (pillar 4). | `Moose_.lua` lines 19150-19352, 34628-34790, 10752, 19637 |

**Lessons taken:**
1. Retribution's map uses fixed-size symbols, with status in the symbol and the unit list on demand.
2. Retribution's flight plans make every building its own aim point.
3. Foothold puts a fixed-size mark point on the actual target static, per coalition. It flashes outlines to draw the eye. It offers smoke, illumination and a 9-line as rewards.

---

## 3. DCS facts the proposals rely on (verified)

Signatures are from the Hoggit wiki pages for each function (fetched 2026-11-21) and match how `rc_dcs.lua`, Foothold and MOOSE call them.

| Call | Signature | Notes that matter here |
|---|---|---|
| `trigger.action.markupToAll` | `(shapeId, coalition, id, point1, ..., color, fillColor, lineType, readOnly, message)` | Shapes: 1 line, 2 circle, 3 rect, 4 arrow, 5 text, 6 quad, **7 freeform (3+ points)**. Points are vec3. The wiki note on convex freeforms is cut off; our concave factory icons render, per the screenshot. |
| `trigger.action.circleToAll` | `(coalition, id, center, radius, color, fillColor, lineType, readOnly, message)` | radius in metres |
| `trigger.action.rectToAll` | `(coalition, id, startPoint, endPoint, color, fillColor, lineType, readOnly, message)` | axis-aligned only, so a box turned to a building's heading needs a freeform (shape 7) |
| `trigger.action.quadToAll` | `(coalition, id, p1, p2, p3, p4, color, fillColor, lineType, readOnly, message)` | used by Foothold (line 4339) and MOOSE `QuadToAll`; a turned box can be a quad |
| `trigger.action.lineToAll` | `(coalition, id, start, end, color, lineType, readOnly, message)` | |
| `trigger.action.textToAll` | `(coalition, id, point, color, fillColor, fontSize, readOnly, text)` | The wiki says **"Text scales with the map."** fontSize units are not documented. |
| `trigger.action.markToCoalition` | `(id, text, vec3, coalitionId, readOnly, message)` | A **mark point** (the pin players place), not a drawing. `readOnly = true` stops players deleting it. Ids share one space with markups. |
| `trigger.action.markToGroup` | `(id, text, vec3, groupId, readOnly, message)` | the same, for one group |
| `trigger.action.removeMark` | `(id)` | removes mark points and markups |
| `trigger.action.setMarkupColor` / `setMarkupColorFill` | `(id, {r,g,b,a})` | changes colours without a redraw (Foothold flashes with it) |
| `trigger.action.setMarkupText` / `setMarkupFontSize` | `(id, text)` / `(id, size)` | "if the mark has no text, nothing happens" |
| `trigger.action.setMarkupTypeLine` | `(id, lineType)` | the wiki says **"As of DCS 2.7.0 this function is NOT synced with multiplayer clients."** Do not use it; redraw instead. |
| `trigger.action.smoke` | `(vec3, smokeColor)` | Green 0, Red 1, White 2, Orange 3, Blue 4 |
| `trigger.action.illuminationBomb` | `(vec3, power)` | `vec3.y` is the release altitude; burns 300 s; power 1 to 1 000 000 |
| `coord.LOtoLL`, `coord.LLtoMGRS` | `(vec3) → lat, lon, alt`; `(lat, lon) → MGRS table` | used by MOOSE `COORDINATE:ToStringMGRS` (line 19637); `land.getHeight` for elevation is used 27 times in `Moose_.lua` |
| `missionCommands.addCommandForCoalition` / `addCommandForGroup`, `trigger.action.outTextForGroup` | already used in `rc_players.lua` and `rc_stats.lua` | |

**Coalition values** for markups: -1 all, 0 neutral, 1 red, 2 blue. In multiplayer a client sees only `-1` and its own coalition. So a per-coalition layer costs one copy per coalition that should see it.

**Scale.** Every shape is drawn in metres, so it grows and shrinks with zoom. This works both ways:
- It is bad for site symbols. Big enough to see at theatre zoom means kilometres wide, and then they overlap.
- It is **good for building boxes**. A 40 m box is invisible at theatre zoom, so it adds no clutter there. Once zoomed in far enough to see buildings, it outlines exactly the right one.

The only fixed-screen-size element a script can place is the **mark point**.

---

## 4. Shared building blocks

The three proposals reuse these pieces.

- **A separate target colour.** Amber `{1.0, 0.72, 0.0}`, which nothing else on the F10 map uses (coalition red/blue; the front is purple/pink). The owner colour stays on the border, so "whose" is still visible.
- **Status styles** (redraw on change, never `setMarkupTypeLine`):

  | Status | Plate / box | Extra |
  |---|---|---|
  | intact | amber outline, light amber fill | – |
  | damaged | amber outline, orange fill | "3/5" count; one red slash on the plate |
  | destroyed | grey outline and fill | red cross |
  | regenerating (future) | amber **dashed** outline (lineType 2), redrawn | only once a rebuild mechanic exists |

- **Building box.** For each living target building (static or scenery):
  - A freeform rectangle (shape 7, 4 points) turned to `src.pos.heading`.
  - Size: `unitTypes.static[type].size` plus 8 m each side, or a circle of the scenery zone radius. Fallback 25 × 25 m.
  - Drawn twice, 6 m apart, so it reads as a thick line.
  - On death: `setMarkupColor` / `setMarkupColorFill` to grey (2 calls, no redraw), plus 2 lines for a cross.
  - Heading convention: check against `strike_target_layouts.md` section 3.4.
- **Event-driven updates.** `rc_events` already sees static deaths. Asking `RC.draw` to refresh that one site at once (debounced to 5 s) removes the current 60 s lag. The 60 s pass stays as a backstop.
- **Coalition split.** `rc_dcs` wrappers take a coalition argument; the default stays `-1`.
  - Pillar 5 keeps the *site* layer for everyone.
  - *Detail* (boxes, lists, pins) can be "attacker only", "both sides" or "everyone", set by `draw.targetDetail`.
  - The default is **attacker only**: the coalition opposing the site owner, which matches "each side sees only its own intel".
  - Owner decision Q1 in section 7.

---

## 5. The proposals

### Proposal A: target plates with collision-free placement, plus building boxes ("make the map layer good")

**How it looks on F10**

- **Theatre zoom.**
  - Each site is a compact **target plate**: a square about 1.2 km across (`plateHalf = 600 m`), amber fill, owner-coloured double border.
  - The existing category pictogram sits inside it in black, at 70 % scale.
  - A small text beside the plate gives the count, e.g. `BONGO 3/4` or just `3/4`.
  - Plates that had to move get a thin leader line to their site.
- **Zoomed to about 10 km.**
  - A **site ring** appears: a circle of radius = farthest target building + 120 m (about 170 to 340 m), dashed amber, no fill.
  - The building boxes start to show inside it.
- **Zoomed to about 2 km.**
  - Each target building has its own amber box; dead ones are grey with a cross.
  - Dressing (`RC|D|`) has no box. Map buildings near the site have no box.
  - Scenery targets get the same box, on their zone.

```
 theatre zoom                      close zoom (site ring, building boxes)
  ┌──────┐ BONGO 3/4                  .  -  -  -  .
  │ ▓▓▓▓ │────────────●             /  [■]  [■]    \      ■ amber box = target, alive
  └──────┘   (leader to site)       |   [x]   [■]    |     x grey + cross = destroyed
                                     \   hut  tent  /      (dressing: no box)
                                      '  -  -  -  '
```

**How it avoids overlap and clutter**

- **Plates are 13× smaller in area** than today's 4.4 km icons.
- **Collision-free placement**, computed once at mission start and saved in `S` so plates never jump:
  1. Sort sites, front-line sites first.
  2. Try the plate on the site. If it is closer than 2.3 × `plateHalf` to a placed plate, or inside an airfield capture circle, try 8 bearings at 2.5 and 4 × `plateHalf`.
  3. Take the first free spot and draw a leader line.
  4. If every spot is taken, the site joins the nearest **cluster plate**: one plate showing `4 TGT` with a small pictogram for each category. The rings and boxes still show at their true positions when you zoom in.

  With about 55 sites this is a few thousand distance checks, once.
- **The boxes add no clutter at theatre zoom.** They are tens of metres wide, so they only show once you zoom in.
- **Optional `draw.siteRings = "front"`** draws rings only for sites within N km of an active front, if the owner wants even less.

**Which exact buildings to hit, and which are dead**

- One box per target building, built from the real footprint and heading.
- Dead buildings turn grey with a cross within about 5 s (event-driven).
- This mirrors Retribution's own "one STRIKE waypoint per building".
- Optional per-building numbers `T1..Tn` (`textToAll`, `draw.buildingLabels`). They are **off by default** until we see how text scales in DCS (section 8). If text keeps a fixed screen size, 300 numbers would clutter theatre zoom.

**Type and status**

- Type: the pictogram on the plate, plus the colour code being "amber = strike target".
- Status: the plate style (section 4 table) plus the `alive/total` count. Destroyed plates go grey and can optionally shrink to 60 %.

**Coalition visibility**

- Plates, rings and leader lines: `-1` (pillar 5: everyone sees where infrastructure is and how it stands).
- Building boxes: `draw.targetDetail`, default **attacker only**. They are redrawn for the new attacker when a site changes owner.

**Cost in DCS**

| Item | Markups per site | Golan (23 sites / 92 buildings) | Syria North (48 drawn sites / about 300 buildings*) |
|---|---|---|---|
| Plate (frame ×2, pictogram 1 to 3, count text) | 5 to 7 | ~140 | ~300 |
| Leader line + ring (×2 lines) | 2 to 3 | ~60 | ~130 |
| Building boxes (2 outlines each), one coalition | 2 per building | ~180 | ~600 |
| **Total** | | **~380** | **~1030** |

\* Syria North has 55 building sites; 7 are FARPs, which are not drawn.

- The front line uses up to 330 more. Syria North would pass `markBudget = 1200`.
- So for big campaigns either drop to **single-outline boxes** (≈ 300, total ≈ 730), or draw boxes only within `draw.boxRange` (e.g. 60 km) of an active front.
- Either way: no per-tick cost. Placement runs once. Updates are event-driven (2 to 4 calls per building death, about 8 per site status change).

**Files and effort**

| File | Change |
|---|---|
| `runtime/src/rc_draw.lua` | Replace `drawInfrastructure`: plate, placement, cluster plates, rings, boxes, status styles. About 250 lines. |
| `runtime/src/rc_dcs.lua` | Coalition argument on the wrappers; `D.drawFreeform` with coalition; `D.setMarkColor` / `D.setMarkFill` (pcall). About 40 lines. |
| `runtime/src/rc_config.lua` | `draw.plateHalf`, `siteRings`, `targetDetail`, `boxRange`, `buildingLabels`, target colours. About 20 lines. |
| `runtime/src/rc_events.lua` | On a target static or scenery death, call `RC.draw.siteChanged(objective)`. About 10 lines. |
| `runtime/src/rc_state.lua` / `rc_persist.lua` | Save the plate placements. About 15 lines. |
| `converter/tests` / `tools` stub tests | Placement unit test (no overlaps); mark count per campaign. |

- Converter: no change. Heading, footprint and scenery zone are already exported.
- **Effort: 2 to 3 days**, plus one DCS session to tune sizes and colours.

**Weaknesses**
- Plates are still world-scaled, so at the widest zoom they become small. They are tuned for the zoom players actually use to plan.
- It depends on how DCS renders thin double lines on small boxes (section 8).

---

### Proposal B: quiet installation symbols plus target folders on request ("Retribution map + briefing")

**How it looks on F10**

- **Always on:** a small **installation symbol** per site, about 1 km across (`symbolHalf = 500 m`), in the style of Retribution's MIL-STD symbols:
  - Frame shape by relation to the viewer. Enemy sites are a diamond with a red border, own sites a rectangle with a blue border. This needs one copy per coalition. A cheaper variant uses one copy for everyone with owner-coloured frames.
  - Inside: a 2 to 4 letter code (`POL`, `AMMO`, `FAC`, `PWR`, `COMM`, `WH`, `C2`, `OIL`, `FOB`) using `textToAll`, or the small pictogram if text scales badly.
  - No fill except status: intact = clear; damaged = orange fill + count text `3/5`; destroyed = grey fill + cross; regenerating = dashed frame (redrawn).
- **On request:** per-building **mark points** (the fixed-size pins) labelled `T2 Tech hangar A`. Only the player who asked sees them. They are removed after 15 min or when the building dies.

**How it avoids overlap and clutter**
- The permanent layer is about 1 km symbols with no fill, about 19× smaller in area than today.
- A simple nudge pass (push overlapping symbols apart by up to 700 m, with a leader line) covers the tightest pairs: 1.05 km in Golan, 0.5 km in Syria North.
- All the detail lives in menus and personal pins, so the shared map never gets busier.

**Which exact buildings to hit**

New F10 menu: `Campaign > Strike targets > <area (CP name)> > <site codename + category>`, per group. Each site has these commands:

- **Brief** (text with `outTextForGroup`, 60 s). Example:
  ```
  BONGO (fuel depot), owner RED, Marj as Sultan area - DAMAGED 3/4
  T1 Tank        ALIVE   37S BT 41234 56789  elev 702 m
  T2 Tank        DEAD
  T3 Tank        ALIVE   37S BT 41262 56801  elev 701 m
  T4 Tank        ALIVE   ...
  Centre 33 30.12N 036 25.40E. Nearest friendly base: X, 48 km 213 deg.
  ```
  Built only when asked, from `coord.LOtoLL`, `coord.LLtoMGRS` and `land.getHeight`. Gives both MGRS and lat/long, since aircraft differ.
- **Mark on my map**: one `markToGroup` read-only pin per living building.
- **Smoke**: red smoke (`trigger.action.smoke(p, 1)`) on up to 3 living buildings. Cooldown 5 min per site. This is Foothold's `smokeTargets`, but on target buildings only, never dressing.
- **Illuminate** (night only): `trigger.action.illuminationBomb` at about 700 m above the site centre. Cooldown.

**Type and status**
- On the map: the symbol code or pictogram plus the status fill.
- In detail: per building in the Brief.

**Coalition visibility**
- Symbols: `-1`, or per coalition for the friend/enemy frames.
- Briefs, pins and smoke requests are per group or per coalition. Each side can only open its own menu.
- Smoke is visible to everyone in the world, as in real life.

**Cost in DCS**
- Always on: about 2 to 4 markups per site. That is about 110 to 220 for Syria North, or double for per-coalition frames.
- Pins: 4 to 9 per request, removed on a timer.
- Menus: 1 submenu per area and 4 commands per site. That is about 220 entries for Syria North. Built once per group at birth (`rc_stats` already does per-group menus). The text is made only on click.
- **Watch-out:** DCS F10 menus show at most about 10 items per page and then add a "Next" entry. Large areas need paging; check in DCS.

**Files and effort**

| File | Change |
|---|---|
| `runtime/src/rc_draw.lua` | Replace the infrastructure section with the small symbols and nudge pass. About 120 lines. |
| new `runtime/src/rc_intel.lua` | Target menus, Brief text, pins with expiry, smoke and illumination with cooldowns. About 250 lines. |
| `runtime/src/rc_dcs.lua` | Coalition argument; `D.markToGroup`; `D.mgrs(pos)`. About 40 lines. |
| `runtime/src/rc_players.lua` / `rc_stats.lua` | Hook per-group menu creation. About 20 lines. |
| `runtime/src/rc_config.lua` | `intel.*` (pin minutes, cooldowns, menu paging). |
| `tools/build_runtime.py` | Add the new module to the build order. |

**Effort: 2 to 3 days.**

**Weaknesses**
- The map alone still does not say *which buildings*; the player has to ask.
- It is the least eye-catching option on the map.
- Text on F10 is rendered as typed. Long Briefs on small screens can scroll off.

---

### Proposal C: tasked targets light up, with a talk-on ("Foothold-style tasking")

**How it looks on F10**

- **Always on, for everyone:** a **status dot** per site, a circle about 400 m in radius. Owner-coloured outline, status fill: clear / orange / grey with a cross.
  - This is the quiet pillar-5 layer. It barely shows at theatre zoom until something is tasked.
- **Per coalition, only targets that side is tasked against** light up. These are the targets of its active strike packages (`RC.air.active`), and optionally up to `N` open targets the commander suggests for players (mission board proposals). Each one gets:
  - A **read-only mark point**, which has a fixed screen size and so is visible at any zoom:
    `markToCoalition(id, "STRIKE BONGO - FUEL 3/4 - next: T1 Tank", pos, side, true, "")`.
    It is placed **on the next living target building**. When that building dies the pin moves to the next one (remove and re-add, as MOOSE `MARKER:UpdateText` does). This is Foothold's pattern from line 8990.
  - An **amber ring** around the site. It flashes amber/white with `setMarkupColor` every 2 s for the first 60 s after the tasking appears, then stays solid. This is Foothold's flashing outline pattern, line 26522.
  - When the package is finished or the site is destroyed, the pin and ring are removed. A grey "destroyed" dot stays.

**How it avoids overlap and clutter**
- Only a handful of things are highlighted at once (≤ 10 per side). Everything else is a small dot.
- Pins have a fixed size, so they never become km-wide blobs.
- Pins at sites closer than about 2 km can be merged into one pin: "STRIKE BONGO + KOI".

**Which exact buildings to hit**

- The pin sits on the actual next building. It works for scenery targets too: the pin goes on the zone centre.
- F10 `Campaign > Talk-on > <tasked target>` gives a **9-line-style text** to the group, built from data:
  ```
  TARGET: BONGO fuel depot, 4 tanks (1 dead) in a row, heading 045
  LOCATION: 37S BT 41234 56789, elev 702 m; 3.1 km NE of Marj as Sultan
  NEXT AIMPOINT: T1 Tank (alive), then T3, T4
  THREATS: SA-6 site 9 km W (known); none closer
  FRIENDLIES: front line 22 km SW
  MARK: request smoke (red on aim points)
  ```
- **Smoke on request**, as in B.
- Threats come only from objectives the side may know about (owner decision Q3: fog of war).

**Type and status**
- Dot fill for everyone.
- Category and `alive/total` in the pin text and the talk-on for the tasked side.

**Coalition visibility**
- Dots: `-1`.
- Pins, rings, talk-on and smoke menu: per coalition, so each side sees only its own tasking. Red's tasking stays hidden from blue, which also keeps red playable (plan section 12).

**Cost in DCS**
- Always on: about 1 to 3 markups per site, about 110 for Syria North.
- Tasking: 2 markups per tasked target, ≤ 20 per side.
- Flash: 1 `setMarkupColor` per tasked ring every 2 s, for only 60 s.
- Pins move only on building death.
- Cheapest of the three.

**Files and effort**

| File | Change |
|---|---|
| `runtime/src/rc_draw.lua` | Status dots, tasked rings with a flash timer. About 120 lines. |
| new `runtime/src/rc_tasking.lua` (or inside `rc_players.lua`) | Tasked-target set from `RC.air.active` / commander, pins, talk-on text, smoke. About 250 lines. |
| `runtime/src/rc_air.lua` | Notify on package launch, finish or abort. About 10 lines. |
| `runtime/src/rc_dcs.lua` | Coalition argument, `D.markToCoalition`, colour setters. About 40 lines. |
| `runtime/src/rc_config.lua` | `tasking.*` (max highlighted, flash seconds, open-target count). |

**Effort: 3 to 4 days.** The talk-on wording and threat filter need iteration.

**Weaknesses**
- Untasked infrastructure is deliberately quiet. A player hunting targets on their own must zoom in, use the menu, or read the mission board.
- Pins look the same as player-made mark points. The `STRIKE` prefix is the only cue.
- It ties the map look to the AI planner.

---

### 5a. A-lite: what was built (owner's pick, 2026-11-21)

The owner liked A's close-zoom picture, but asked for something cheaper than a double box around every building:
- a text label describing the site and how many buildings remain;
- a box per building that is **deleted** once the building is destroyed;
- the site ring.

The theatre-zoom plates stay as an option.

**What each site gets** (`R.drawSites` / `drawSite` in `rc_draw.lua`):

| Element | DCS call | Who sees it | When it changes |
|---|---|---|---|
| Site ring: dashed amber circle, radius = farthest building + its half-diagonal + `ringMargin` (min `ringMin`) | `circleToAll` | everyone (`-1`) | redrawn on a status change; grey when destroyed |
| Label `BONGO - fuel depot - 3 of 4 standing` in the owner's colour, on a see-through white background | `textToAll` | everyone | `setMarkupText` in place on every death; removed and redrawn if that call fails; reads `... - destroyed` at the end |
| One amber box per living target building (footprint + `boxMargin`, turned to the building's heading; scenery targets get a square of their zone radius, capped at 60 m) | `markupToAll` shape 7 | `draw.targetDetail`: `"all"` (default) or `"enemy"` | **removed** when the building dies; nothing replaces it |
| Plate (optional, `draw.plates = true`): amber / orange / grey square, black category pictogram, double owner border, slash or cross by status, leader line to the ring | `markupToAll` + `lineToAll` | everyone | redrawn on a status change |

**Plate placement** (`layoutPlates`):
- Computed once at mission start. It is deterministic, so a restart gives the same layout and nothing is saved.
- Plates always sit **off** the site, so they never cover the boxes when zoomed in. Candidates are 8 bearings (east first, because the label sits north-west) at 3 distances.
- A candidate is scored against plates already placed (heavy penalty) and against every site ring and airfield capture circle (light penalty). The first clean spot wins; otherwise the least-bad one.

**Updates.**
- A static target's death (`rc_events.onDead`) calls `RC.draw.siteChanged(objective)` at once: one `removeMark` and one `setMarkupText`. The ring and plate are redrawn only when the status changes.
- A map-building death calls `RC.draw.sitesChanged()`, which checks all sites (only compares, unless something changed).
- The 60 s refresh stays as a backstop.
- A change of owner, or of `targetDetail`, rebuilds the site.

**Cost** (at start; it falls as buildings die):

| Campaign | Ring + label + boxes | Plates (about 5 to 8 each) | Old 4.4 km icons |
|---|---|---|---|
| Golan (23 sites, 92 buildings) | ~140 | +~150 | ~100 to 200 |
| Syria North (48 drawn sites, ~300 buildings) | ~400 | +~320 | ~250 to 400 |

With `plates = false`, Syria North stays around 400 markups. With plates it is about 720, plus up to 330 for the front line: within `markBudget = 1200`.

**Config** (`draw.*` in `rc_config.lua`): `targetDetail`, `plates`, `plateHalf = 600`, `ringMargin = 120`, `ringMin = 150`, `boxMargin = 8`, `boxFallback = 25`, `siteFontSize = 12`. Colours: `RC.colors.target`, `targetFill`, `plate`, `plateDamaged`, `plateDead`, `pictogram`, `siteDead`, `labelBack`. `infrastructureLabels` is gone.

**Files changed:**
- `runtime/src/rc_draw.lua` (strike target section)
- `runtime/src/rc_dcs.lua`: optional coalition argument on `drawCircle`, `drawPolygon` and `drawText`; new `D.setMarkText`
- `runtime/src/rc_config.lua`
- `runtime/src/rc_events.lua`: the two death hooks
- `runtime/tests/dcs_stub.lua`: accepts coalitions 0 to 2; adds `setMarkupText`
- `runtime/tests/run_tests.py`: ring, label and box counts; a death removes one box and counts the label down at once

**Check first in DCS:**
- The label's anchor and size: does the text run east from the point? Does it scale with zoom?
- Whether `setMarkupText` works and reaches clients.
- That the boxes line up with the buildings (heading).
- Whether `plates = false` is enough at theatre zoom.

---

## 6. Recommendation

**Build A first.** Then add B's Brief / Mark-on-my-map / Smoke menu as a second step (about 1 day on top, reusing A's per-building data).

- **A answers all three complaints on the map itself, with no player action:**
  - It stands out: amber plates, a colour nothing else uses.
  - Plates no longer overlap: they are 13× smaller and placed without collisions.
  - "Which buildings" is answered by the per-building boxes, which also separate targets from the new dressing.
- **It keeps pillar 5** unchanged for the site layer and adds per-coalition detail on top.
- **The building box is the best fit for DCS's limits.** World scaling, the system's main weakness, becomes the reason boxes do not clutter at theatre zoom.
- **B's menu then serves players who fly by coordinates** (JDAM, LGB, F-14 TARPS crews, helicopters) without adding anything to the shared map.
- **C is the most "game-like"** and the cheapest at run time. But it hides untasked infrastructure, which works against pillar 5's "always shown". Its best idea, Foothold-style fixed-size pins on the next aim point, can be added to A later for mission-board targets only.

---

## 7. Owner decisions needed

1. **Detail visibility.** Building boxes and lists: attacker only (default), both sides, or everyone? Pillar 5 says infrastructure is shown to everyone. The brief says each side sees only its own intel. I read that as "site layer for everyone, building detail per side".
2. **Target colour.** Amber for "strike target", with the owner colour on the border? Or keep the owner colour as the main colour?
3. **Threat info** in Brief or talk-on (B and C): none, IADS sites only, or what DCS fog of war has shown? Units are never drawn (section 12), but text is not a drawing.
4. **Mark budget.** Draw building boxes everywhere, or only within N km of an active front, for big campaigns like Syria North?

---

## 8. Unknown until seen in DCS

Nothing in this document has been run in DCS. These points decide the details:

1. **How text scales.**
   - Hoggit says "Text scales with the map", but fontSize units are undocumented.
   - If text keeps a fixed screen size, per-building numbers and count labels clutter at theatre zoom. In that case, labels only on plates, numbers off.
   - If text scales with the map, small labels vanish at theatre zoom, and the sizes need tuning.
2. **Thin lines on small shapes.** Script markups are 1 px lines with no thickness parameter, unlike ME drawings. Is a 30 to 60 m double-outline box readable at the zoom where buildings show? Does the 6 m second outline merge with the first?
3. **Mark point rendering.**
   - Is the pin a fixed screen size? Is its text always shown or only on hover/click? How much text is shown before it is cut off?
   - Does `setMarkupText` work on mark points? MOOSE re-creates them instead, which suggests not.
4. **`setMarkupColor` / `setMarkupColorFill` sync in multiplayer.** Hoggit flags only `setMarkupTypeLine` as not synced. Foothold relies on `setMarkupColor` for its flashing. If colour changes do not reach clients, fall back to remove and redraw (A and C both allow this).
5. **Markup limits.** No documented maximum. `draw.markBudget = 1200` is our own guess. Check the server's frame time and the client's F10 frame rate with about 1000 markups, and what late joiners receive.
6. **Freeform polygons.** The wiki's convex/concave note is cut off. A 4-point turned box is convex, so it should be safe.
7. **Building heading convention.** The boxes must line up with the statics (`strike_target_layouts.md` 3.4). Check on one site in DCS.
8. **F10 menu paging** with many target entries (B).
9. **Illumination altitude.** The wiki says the flare falls and gives no minimum altitude; tune it in DCS.
10. **Smoke duration** is not documented on the Hoggit page. Do not promise a duration in the UI text.

---

## 9. Sources

**Local:**
- `runtime/src/rc_draw.lua`, `rc_dcs.lua`, `rc_config.lua`, `rc_state.lua`, `rc_players.lua`, `rc_stats.lua`, `rc_dress.lua`
- `converter/export.py`, `converter/layouts.py`
- `plan.md` sections 2, 12, 15
- `docs/research/strike_target_layouts.md`
- `out/golan_heights_lite`, `out/battle_of_abu_dhabi`, `out/syria_north` `RetroCampaign_Data.json`. Read only; nothing was reconverted. `out/black_sea` and `out/mozdok_to_maykop` were not opened.
- `dcs-retribution-dev/game/missiongenerator/drawingsgenerator.py`, `client/src/components/tgos/shared.tsx`, `game/theater/theatergroundobject.py`, `game/ato/flightplans/strike.py`, `waypointbuilder.py`
- `Foothold_SI_extended_6.4.8_Coldwar.miz` → `l10n/DEFAULT/zoneCommanderv2.lua` (extracted to a scratch folder, read only)
- `Moose_.lua` (this folder)
- pydcs `dcs/drawing/` in `.venv` (ME drawings: `Icon`, `line_thickness`, layers Red/Blue/Neutral/Common/Author)

**Web (Hoggit wiki, DCS scripting API):**
- [markupToAll](https://wiki.hoggitworld.com/view/DCS_func_markupToAll), [textToAll](https://wiki.hoggitworld.com/view/DCS_func_textToAll), [rectToAll](https://wiki.hoggitworld.com/view/DCS_func_rectToAll), [circleToAll](https://wiki.hoggitworld.com/view/DCS_func_circleToAll)
- [markToCoalition](https://wiki.hoggitworld.com/view/DCS_func_markToCoalition), [markToGroup](https://wiki.hoggitworld.com/view/DCS_func_markToGroup), [removeMark](https://wiki.hoggitworld.com/view/DCS_func_removeMark)
- [setMarkupText](https://wiki.hoggitworld.com/view/DCS_func_setMarkupText), [setMarkupColor](https://wiki.hoggitworld.com/view/DCS_func_setMarkupColor), [setMarkupColorFill](https://wiki.hoggitworld.com/view/DCS_func_setMarkupColorFill), [setMarkupFontSize](https://wiki.hoggitworld.com/view/DCS_func_setMarkupFontSize), [setMarkupTypeLine](https://wiki.hoggitworld.com/view/DCS_func_setMarkupTypeLine)
- [smoke](https://wiki.hoggitworld.com/view/DCS_func_smoke), [illuminationBomb](https://wiki.hoggitworld.com/view/DCS_func_illuminationBomb)

**Web (other):**
- [DCSServerBot DSMC extension](https://special-k-s-flightsim-bots.github.io/DCSServerBot/extensions/dsmc.html)
- Pretense: [DCS forum thread](https://forum.dcs.world/topic/327483-pretense-dynamic-campaign) and [GitHub](https://github.com/Dzsek/pretense). Seen in search results only; both failed to load (403 / 404).

### Considered and rejected: ME drawings written by the converter

pydcs can write mission-editor drawings into the miz:
- per-coalition layers;
- real line thickness;
- an `Icon` primitive with NATO symbol PNGs and a `scale` field.

They are fixed when the miz is written, and the script cannot change or remove them. Our campaign state changes over days on the same miz, so status would go stale. Worth revisiting only for permanent decoration, never for target status.
