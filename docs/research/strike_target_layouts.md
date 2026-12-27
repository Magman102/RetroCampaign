# Strike target layouts: research and proposal

Research only. No project file was changed, nothing was converted, no tests were run.
Written 2026-11-20.

**Scope:** how RetroCampaign (RC) and Retribution lay out strike targets today; real-world layouts; DCS-specific craft; and a template proposal for five site types: infrastructure, supply points, motor pools, command posts, and checkpoints/roadblocks.

**How things were checked**

- Every DCS type name in this file was checked against pydcs 0.15.0 in the project venv (`dcs/statics.py`, `dcs/vehicles.py`). All names used in the templates are present there. Section 3.1 says which of those types have no readable size.
- Sizes were read from the root bounding box of each object's `.edm` model in the local DCS install. Core statics are in `D:\DCS World\Bazar\World\Shapes` and the Massun92 pack is in `D:\DCS World\CoreMods\tech\Massun92-Asset Pack\Shapes`. I wrote a small parser for EDM version 10. Its results look physically right: the 20 ft container comes out at 6.2 x 2.4 x 2.7 m. Sizes are marked **E** (from the EDM) or **e** (my estimate).
- Life values and destroyed models for the Massun92 objects come from `...\Massun92-Asset Pack\Database\db_M92_Assets.lua`. Core objects are defined in the encrypted `Scripts\Database.edce`, which I could not read.
- Retribution layouts were read from `resources/layouts/buildings/*.yaml` and `buildings.miz` (parsed with pydcs). Foothold was read from the `mission` table in `Foothold_SI_extended_6.4.8_Coldwar.miz`, extracted to a scratch folder.
- Nothing in this report was tested in DCS. Section 3.6 lists what needs an in-game test.

---

## 0. Summary

1. **Retribution has one fixed layout per building category, with no dressing.** Every ammo depot is one `.Ammunition depot` plus two `Hangar B`. Every fuel depot is six `Tank` plus two `Tank 3`. Every factory is a `Tech combine` plus three `Tech hangar A`, and so on. Positions come from one authoring mission (`buildings.miz`). Retribution only rotates and translates them to the campaign designer's preset point and heading. There are no berms, fences, guards, vehicles or nets, and no terrain or road logic.
   - The layouts do **not** overlap: I checked footprints against the EDM boxes. They are simply bare.
   - RC spawns them verbatim at those coordinates.
2. **RC's own runtime sites are worse than Retribution's.**
   - A roadblock is 2 APC/IFV in line abreast, 45-70 m apart, offset up to ±60 m from the supply-route polyline. There are no obstacles and no road snap.
   - A forward motorpool or FOB is 3-4 live trucks in line abreast.
3. **Foothold's approach is the one to copy.**
   - Keep the scored targets few and owned by the side.
   - Add cheap Massun92 (M92) dressing around them: HESCO, sandbags, tents, nets, cargo. 191 of Foothold's 390 statics are in the **neutral** coalition, and 160 of those are M92 objects.
   - Foothold parks only small fixed vehicle groups, such as 4 ZIL-135 in a 29 x 35 m box beside an ammo depot.
4. **The proposal is a dressing layer that is separate from the campaign targets.**
   - Dressing gets its own names (`RC|D|...`), so kills, income, AI strike targeting and the save are untouched.
   - Parked vehicles are spawned as **static vehicles**, which have no AI. Live units are only added where something must shoot back: checkpoint overwatch and one CP guard.
   - Templates are oriented to the nearest road, fitted to terrain at run time with `land.*` and `world.searchObjects`, fitted once, and saved.
5. **Cost.**
   - Roughly 10-25 statics per site. For the Black Sea campaign that is about 350-450 extra statics at start, plus about 12 statics per roadblock.
   - The live-unit count stays flat or goes down: RC's motorpools and FOBs can stand on static vehicles instead of 3-4 live trucks. That needs code changes; see 4.5.

---

## 1. How targets are laid out today

### 1.1 Retribution's layout system

- **Authoring.** Each layout YAML names groups and the unit types allowed in each slot, and points at a `.miz`. The `.miz` holds the actual positions and headings.
  - The loader stores every unit's position **relative to the first unit of the layout** (`game/layout/layoutloader.py:250-253`). The heading is kept as authored, in integer degrees (`game/layout/layout.py:44-55`).
  - Layouts must be authored facing 0°. The comment at `game/armedforces/forcegroup.py:299-301` says so.
- **Placement.**
  - For each unit: position = TGO position + layout offset, and heading = layout heading + TGO heading.
  - The unit is then rotated about the TGO centre by the TGO heading (`forcegroup.py:302-324`). The rotation is `PointWithHeading.rotate` (`game/point_with_heading.py:20-27`): clockwise, with x = north and y = east.
  - Units whose group name has the fixed-position or fixed-heading marker skip the rotation (`game/theater/theatergroup.py:62-64, 160-166`).
- **Where the TGO position and heading come from.** The campaign designer places marker units in the campaign `.miz` (`game/campaignloader/mizcampaignloader.py:104-110`). For example, `Workshop A` marks a factory, `.Ammunition depot` an ammo depot, `Garage A` a motorpool and `Tech combine` a generic strike target.
  - The marker's position and heading become the TGO's.
  - Generic strike targets get a random building layout for the side (`game/theater/start_generator.py:632-634` → `generate_building_at`).
  - Nothing checks slope, roads or map buildings. Whatever the designer clicked is used.
- **Motorpools in Retribution** (`game/missiongenerator/motorpoolpopulator.py:14-19, 107-125`; `motorpoolgenerator.py:42-51`):
  - A `Garage A` stands at the marker.
  - Vehicles go in a grid behind it: 5 columns, 12 m spacing, with the first row 45.72 m (150 ft) behind the garage, all on the garage heading.
  - The vehicles are rebuilt every mission and are not saved. None of the exported RC data I looked at has a motorpool objective.

### 1.2 The building layouts that exist

Offsets are relative to the layout's first unit, before rotation. dx is north (forward) and dy is east (right), both in metres; hdg is in degrees. Footprints are L x W in metres from the EDM boxes (L along the model's own x axis, W along its z axis). All offsets come from `resources/layouts/buildings/buildings.miz`.

| Layout (yaml) | Objects (type, dx, dy, hdg) | Notes |
|---|---|---|
| `ammo1` | `.Ammunition depot` 0,0,0 (55.9 x 83.5); `Hangar B` -54,-20,270 and -54,19,270 (28.0 x 31.1) | Gap of about 11 m between depot and hangars. |
| `fuel1` | `Tank` x6 in 2 rows: (0,0) (1,24) (0,50) (-23,0) (-25,25) (-23,50), hdg 0 (21.3 x 21.3); `Tank 3` x2 at (-24,71) (1,71) (10.7 x 10.4) | Tanks 23-26 m centre to centre: about 2-5 m clear. No berm. |
| `factory1` | `Tech combine` 0,0,90 (58.9 x 80.2); `Tech hangar A` x3 at dx -79, dy -21/0/20, hdg 90 (18.0 x 35.0) | Hangars 2-3 m apart. |
| `ware1` | `Warehouse` 0,0,90 (41.3 x 43.2); `Hangar A` x3 at dx 40, dy -30/-9/11, hdg 270 (17.3 x 30.2) | |
| `power1` | `Repair workshop` 0,0,90 (61.5 x 50.8); `Workshop A` 15,68,180 (80.0 x 64.0); `Garage B` 53,-21,90 and 52,20,90; `Farm B` -51,28,0 | Used as IADS power. |
| `comms` | one `TV tower` (237 m tall box) or `Comms tower M` (19.1 x 19.1, 111 m tall) | A single object. |
| `command_center` | one `.Command Center` 0,0,270 (67.4 x 69.3; antenna 67 m) | A walled compound in one static. |
| `fob1` | `.Command Center` 0,0,180; `Barracks 2` x3 at dy about -69 (8.0 x 36.9); `Garage small B` x2 at -25,-45 and -25,-29 | |
| `farp1` | `FARP Tent` x5, `FARP Ammo Dump Coating`, `FARP CP Blindage`, `FARP Fuel Depot` x2 (6 m apart) | |
| `derrick1` | `Oil derrick` x2, `Pump station` x2, `Subsidiary structure 2` | |
| `oil1` | `Oil platform` x4 about 150 m apart | Offshore. |
| `Armor_Group` (ground_forces.miz) | 4-6 slots in a V/wedge: (0,0) (-24,38) (-28,-42) (-60,73) (-64,-80) (-62,-15) | A combat formation, also used for `BASE_DEFENSE` armour parked at bases. |

There is no roadblock or checkpoint layout in Retribution, and no supply-point layout apart from `farp1`.

### 1.3 How RetroCampaign places them

- **Export.**
  - `converter/export.py:462-499` exports every TGO unit's absolute position and heading. Headings are converted to degrees by `_pth` (`export.py:72-77`).
  - Static types go into `unitTypes.static`, with `shapeName`, `category` and `rate`, through `add_static` (`export.py:210-219`).
  - The objective records `pos`, `heading`, and income = reward x statics alive (`export.py:516-553`).
- **Spawn.**
  - `runtime/src/rc_world.lua:125-162` makes one job per static and one group per vehicle set.
  - `spawnStatic` (`rc_world.lua:59-73`) passes x, y, heading (degrees x π/180), category, shape_name, rate and dead straight to `coalition.addStaticObject`. There is no terrain, slope, road or scenery check.
  - Vehicle units use the same raw positions (`rc_world.lua:20-31`).
  - The queue spawns 8 objects every 0.5 s (`rc_config.lua:18-19`). Destroyed statics come back as wrecks after a restart (`spawnDeadStatics`, `rc_config.lua:21`; `rc_world.lua:137-139`).
  - Building objectives are never culled (`rc_world.lua:267-283`).
- **AI strikes.** A strike flight aims at the **first living static** of the objective (`objectiveTarget`, `runtime/src/rc_air.lua:469-495`, used at `rc_air.lua:844`). Anything added to `objective.groups` would become a strike aim point and would change income.
- **Kills.** `S.markDead` (`runtime/src/rc_state.lua:200-221`) only acts on names in `S.byName`. A static with an unknown name is ignored, which makes a separate dressing namespace safe.
- **Runtime roadblock** (`runtime/src/rc_ground.lua:949-963`):
  - It finds a point 5-9 km behind the front on the supply-route polyline (`pointAlong`, `rc_ground.lua:60-73`) and shifts it ±60 m sideways.
  - `spawnGroup` (`rc_ground.lua:181-215`) then puts up to 2 APC/IFV/RECON in line abreast, 45-70 m apart, with ±15 m jitter, facing along the route.
  - There is no obstacle, no road snap (it does not call `G.groundPoint`), and no slope check.
- **Runtime motorpool/FOB** (`rc_ground.lua:1820-1828, 1885-1897`):
  - The site is placed with `G.groundPoint` (`rc_ground.lua:371-407`), which snaps to the nearest road within 2.5 km if the spot is dry and not too steep (`surfaceOk`, `rc_ground.lua:333-353`).
  - It is 3 (motorpool) or 4 (FOB) live logistics trucks in line abreast, with no statics.
  - Snapping to the road point means the trucks sit **on** the road.
  - The emplacement is removed when every truck is dead (`rc_ground.lua:2070-2078`), and the commander targets it as a convoy (`rc_ground.lua:1517`).

### 1.4 Numbers from the exported campaigns (`out/*/RetroCampaign_Data.json`)

| Campaign | Building objectives (category: count) | Statics | Statics < 8 m apart |
|---|---|---|---|
| black_sea | ammo 12, factory 9, ware 4, fuel 4, derrick 2, fob 2, oil 1, farp 1 (35) | 155 | 1 pair (FARP fuel depots, 6 m, not overlapping) |
| golan_heights_lite | factory 9, comms 8, fuel 7, power 6, ammo 5, commandcenter 2, fob 2 (39) | 114 | 0 |
| battle_of_abu_dhabi | factory 7, ammo 6, oil 5, farp 2, fob 2, ware 1 (23) | 100 | 2 pairs (same FARP case) |

- Black Sea also has 34 `vehicleGroup` objectives (`armor`, `BASE_DEFENSE`) in the wedge layout.
- Golan's two command centres are **map scenery** (`kind = "scenery"`), so RC spawns nothing for them.

### 1.5 Weaknesses

1. **The same picture everywhere.** One layout per category means every ammo depot in a campaign is identical.
2. **Bare sites.** There are no berms around tanks, no revetments between ammo stacks, no perimeter, gate or guard post, no parked vehicles or nets, and nothing on the roads.
3. **Orientation ignores roads.** The TGO heading is whatever the designer gave the marker, for example 1° for Black Sea ware BULLDOG. Nothing faces or aligns to a road.
4. **No terrain fitting.**
   - Statics are spawned at designer coordinates and never checked for slope, water, roads or map buildings.
   - The M92 objects are placed at terrain height **without tilting**: `positioning = "ADD_HEIGTH"` is the default in `db_M92_Assets.lua:11`. On a slope one end floats or sinks. I could not read the positioning mode of the core objects.
5. **Armour parked at bases stands in a combat wedge** (`Armor_Group`), not like a vehicle park.
6. **RC roadblocks** are two vehicles near, not on, the road, without barriers, 45-70 m apart.
7. **RC motorpools and FOBs** are 3-4 live trucks on the road surface. They cost AI, look like a stalled convoy, and may block the side's own convoys. The blocking is untested.
8. **IADS comms** are a single tower and command centres are scenery or one compound static, so there is nothing to read as a command post.

---

## 2. Real-world references

Doctrinal figures below are as the sources state them. Spacing used in DCS has to be compressed: real quantity-distance figures for ammunition run to hundreds of metres, and at that scale a site would be invisible from the cockpit. The templates in section 4 keep the order of things and the relative spacing, not the full safety distances.

### 2.1 Fuel (Class III) supply points and depots

- **Bladders apart.** 10,000-gal collapsible tanks go at least 40 ft (12 m) apart. Spacing varies with terrain, cover, hose and roads.
- **Firewall.** Each tank gets its own firewall (berm) 3 ft high, 26 x 26 ft inside, 3 ft from the tank edge. It must hold the contents plus 1 ft of freeboard.
- **Siting.** Level ground. Tanks, pumps and filters in a tree line, under nets if available.
- **Road.** Receiving, truck-loading and vehicle refuelling points are next to a road inside the site.
  Source: QM 5095 *Direct Class III Operations*, <https://armyquartermaster.tpub.com/QM5095/Part-B-Selecting-The-Site-For-Class-Iii-Supply-Point-And-Fssp-Operation-17.htm>
- **Larger bladders.** 20,000-gal tanks go about 150 ft (46 m) apart, with firewalls 4 ft high, 35 x 31 ft inside and 4 ft from the tank. 50,000-gal firewalls are 73 x 33 ft inside.
  Source: <https://armyquartermaster.tpub.com/QM5095/Figure-1-1-Site-Selection-Guidelines-For-A-Class-Iii-Supply-Point-10.htm>
- **Superseded.** A later petroleum manual supersedes FM 10-67-1 (1998) and ATP 4-43 (2014), according to a search-result snippet. The figures above are from the older course material.

### 2.2 Ammunition (Class V) supply points and depots

- **ASP size and structure.** An ASP covers 4-6 km², with three separate storage sections where possible.
- **Bivouac.** The living area goes upwind and 700 m from the storage sites.
- **Roads.** Traffic must be able to pass vehicles that are loading. Avoid dead-ends that force backing up in a fire.
  Source: MM0166A *Establish Conventional Ammunition Storage Sites*, <https://armymunitions.tpub.com/MM0166A/Site-Selection-And-Layout-Contd-6.htm>
- **Storage systems.**
  - Roadside storage puts stacks along existing roads.
  - "Storage in depth" puts stacks behind the roadside ones.
  - Barricaded above-ground magazine blocks go at least 122 m apart.
  Source: <https://armymunitions.tpub.com/MM0166A/Figure-3-Roadside-Storage-9.htm>
- **Field storage units.** An FSU holds at least two stacks; how many depends on ammunition type and terrain.
  Source: <https://armymunitions.tpub.com/MM0163A/Figure-5-Example-Of-An-Asp-Layout-Showing-Storage-Location-Codes-11.htm> (search snippet)
- **Wartime distances.** For 9,000 lb net explosive weight, billets go 1,250 ft from the ammunition under garrison rules, against 499 ft asset-preservation distance under wartime rules (DA PAM 385-64 ch. 10). Munitions should be kept "out of sight to avoid being an easy target."
  Source: <https://www.army.mil/article/265889>
- **Not extracted.** The ATHP layout in ATP 4-35 (<https://irp.fas.org/doddir/army/atp4-35.pdf>) did not render through the fetch tool, so I have no ATHP figures.

### 2.3 Motor pools and vehicle parks

- **Two field set-ups.** FM 55-30, ch. 8 has a "minimum" set-up (administrative: vehicles in the unit motor park) and a "maximum" set-up. The maximum set-up disperses vehicles and facilities about 150 ft (46 m) apart against air and indirect fire.
  Source: <https://www.globalsecurity.org/military/library/policy/army/fm/55-30/ch8.htm>. GlobalSecurity refused direct fetches (HTTP 403), so the figure is from the search-result text.
- **Open column.** On the road, open column spacing is about 50-200 m (FM 3-21.21, search snippet; same caveat).
- **Retribution's motorpool** is the administrative case: a 12 m grid behind a garage.
- **What the templates assume.** The usual pieces of a real motor park are dispatch at the gate, a fuel point at the exit, a maintenance tent or shelter at the back, and rows facing the exit. **No source found** gives figures for these. The templates use them as layout assumptions.

### 2.4 Command posts

- **Antennas.** Offset (remote) antennas for CP radios, more than 1 km away if possible. Radar-scattering nets around antennas. Noise and light discipline.
  Source: <https://www.army.mil/article/284546>
- **Lessons from Ukraine.** Camouflage is mandatory. Move radio equipment and put antennas away from the CP.
  Source: Ukrainian TDF lessons, <https://www.army.mil/article-amp/273510>
- **Dispersion and concealment.** Several smaller dispersed facilities can be as redundant and more survivable than one large one. CP survivability rests mainly on concealment and mobility (FM 3-21.21 excerpt, search snippet).
  Search: <https://www.army.mil/article/235968/adapt_or_die_command_posts_surviving_the_future_fight>
- **ATP 6-0.5** (*Command Post Organization and Operations*, 2017) is the current reference, but I could not get its text.
- **Red side (Soviet/Russian).** FM 100-2-1, *The Soviet Army: Operations and Tactics* (1984), has the command-post section at p. 3-3 and regimental C2 in ch. 9. <https://irp.fas.org/doddir/army/fm100-2-1.pdf> did not render through the fetch tool, so **I have no verified Soviet CP distances.** The red CP template uses the same dispersion and camouflage principles with Soviet C2 vehicles available in DCS. Treat its spacing as an assumption.

### 2.5 Checkpoints and roadblocks

Source: FM 3-19.4 *Military Police Leaders' Handbook* (2002), ch. 6 "Area Security", paras 6-84 to 6-118. <https://www.theblackvault.com/documents/mpmanual/ch6.pdf>

- **Components.** Every checkpoint has obstacles or barriers, search areas, security overwatch and fighting positions, and holding areas (6-93).
- **Deliberate checkpoint (Figure 6-6).**
  - Vehicle search area, female search area, obstacle barriers at both ends, overwatch positions, a reaction force and a detention area.
  - The assault element sits beyond the search point and behind zigzag obstacles.
  - An escape lane lets a hostile vehicle pass so the fight happens away from the checkpoint (6-88, 6-91).
- **Hasty checkpoint (6-94/6-95, Figure 6-7).**
  - Vehicles partly block the route, reinforced with concertina.
  - The search happens between the vehicles. Teams at each end are covered by automatic weapons.
  - A concealed reaction force stands nearby.
  - Good sites are bridges, defiles, intersections, a reverse slope, or just beyond a sharp curve (6-96).
- **Roadblock (6-115 to 6-118, Figure 6-8).**
  - Vehicles, concertina or barbed wire, and signs.
  - Sited so it cannot be bypassed, with the flanks tied into cliffs, swamps or rivers.
  - Placed where drivers cannot see it until they are past all turn-offs.
  - Covered by a crew-served weapon position with fields of fire on the approaches.
- **Warning signs.** About 100 m before the vehicle checkpoint, according to a Marine MOUT programme citing FM 19-4 (search snippet, <https://www.oocities.org/Pentagon/6453/moutpoi39.html>).
- **Serpentine.** Concertina laid zigzag slows vehicles before the stop point. Source: <https://www.wearethemighty.com/tactical/this-is-how-marines-set-up-vehicle-checkpoints-in-enemy-territory.md>
- **Not extracted.** ATTP 3-39.32 (physical security) has a table of barrier spacing against speed for serpentines (<https://irp.fas.org/doddir/army/attp3-39-32.pdf>), but the PDF did not render. The 12 m chicane pitch used below is an assumption.

---

## 3. DCS-specific craft

### 3.1 Objects for each site (all ids verified in pydcs)

- **Life** is from `db_M92_Assets.lua`; core objects show "?" because their definitions are encrypted.
- **Dst** means the object has its own destroyed model, so it is destructible.
- **Rate** is the score value in pydcs.
- Footprints are L x W x H in metres. L is along the model's x axis, which is the heading direction.

**Fortification, cargo and building statics**

| Use | pydcs id (`type`) | shape_name | Category | L x W x H | Life / Dst | Rate |
|---|---|---|---|---|---|---|
| Sandbag wall, straight 10 m | `Sandbag_16` | M92_Sandbag_16 | Fortifications | 10.2 x 1.5 x 1.9 E | 2 / yes | 1 |
| Sandbag wall, long | `Sandbag_05`, `Sandbag_08` | M92_Sandbag_05/08 | Fortifications | 16.3 x 2.7 x 3.4 / 16.0 x 2.1 x 3.6 E | 2 / yes | 1 |
| Small sandbag post | `Sandbag_07` | M92_Sandbag_07 | Fortifications | 2.4 x 2.6 x 3.3 E | 2 / yes | 1 |
| Square sandbag position | `Sandbag_06` | M92_Sandbag_06 | Fortifications | 9.5 x 9.5 x 3.4 E | 2 / yes | 1 |
| Tall sandbag structure (Foothold uses pairs at camp edges) | `Sandbag_13` | M92_Sandbag_13 | Fortifications | 4.5 x 5.9 x 9.5 E | 2 / yes | 1 |
| Large sandbag enclosure | `Sandbag_17` | M92_Sandbag_17 | Fortifications | 29.3 x 26.1 x 3.6 E | 2 / yes | 1 |
| Earth/steel revetment | `Revetment_x4`, `Revetment_x8` | M92_Revetment_x4/x8 | Fortifications | 16.2 / 32.2 x 1.8 x 4.6 E | 2 / yes | 1 |
| HESCO wall | `HESCO_wallperimeter_1` … `_5` | M92_HESCO_wallperimeter_n | Fortifications | `_1`: 15.7 x 4.7 x 4.2 E | 2 / yes | 1 |
| HESCO post / generator pit | `HESCO_post_1`, `HESCO_generator` | M92_… | Fortifications | 9.9 x 11.2 / 14.3 x 14.2 E | 2 / yes | 1 |
| HESCO watchtower | `HESCO_watchtower_1` … `_3` | M92_… | Fortifications | 15.7 x 14.4 x 10 E | 2 / yes | 1 |
| T-wall | `Twall_x1`, `Twall_x6`, `Twall_x6_3mts` | M92_… | Fortifications | x6: 1.2 x 9.0 x 6.1 E (long along **z**) | 2 / yes | 1 |
| Concrete jersey block | `Barrier A` … `Barrier D` | M92_BarrierA… | Fortifications | A: 4.1 x 1.0 x 1.2 E | 2 / yes | 1 |
| Boom barrier | `BoomBarrier_closed` / `_open` | M92_… | Fortifications | arm 5-6 m along −z E | 2 / yes | 1 |
| Cones | `Cone01`, `Cone02` | M92_… | Fortifications | 0.4 x 0.4 E | 2 / yes | 1 |
| Concertina wire | `Concertina wire` | Concertina_wire | Fortifications | not readable | ? | 0 |
| Anti-vehicle obstacles | `Czech hedgehogs 1/2`, `Dragonteeth 1-5`, `Tetrahydra`, `Belgian gate` | Czech_hedgehogs_01 … | Fortifications | not readable | ? | 20 / 20 / 0 / 20 |
| Camo net, small | `Camouflage01` … `03` | M92_… | Fortifications | 8.2 x 6.8 x 3.5 E | 2 / yes | 1 |
| Camo net, medium/large | `Camouflage04`, `06`, `07` | M92_… | Fortifications | 14.1 x 10.8 / 13.1 x 11.9 / 18.8 x 18.1 E | 2 / yes | 1 |
| Tents | `Tent01` … `Tent05` | M92_… | Fortifications | Tent04: 14.2 x 10.9; Tent03: 16.8 x 6.0 E | 2 / yes | 1 |
| Russian field tent | `FARP Tent` | PalatkaB | Fortifications | 17.4 x 9.9 x 5.6 E | ? | 50 |
| Large tent shelter | `Shelter01`, `Shelter02` | M92_… | Fortifications | 33.5 x 22.8 / 22.2 x 16.5 E | 2 / yes | 1 |
| Dugout CP | `FARP CP Blindage` | kp_ug | Fortifications | 11.8 x 10.9 x 1.5 E | ? | 100 |
| Netted ammo dump | `FARP Ammo Dump Coating` | SetkaKP | Fortifications | 8.8 x 8.0 x 2.6 E | ? | 50 |
| Fuel bladder / drums | `FARP Fuel Depot` | GSM Rus | Fortifications | 5.7 x 5.0 x 2.0 E | ? | 20 |
| ISO containers (M92) | `Container_10ft`, `Container_20ft`, `Container_40ft` | M92_Container_… | Fortifications | 20ft: 6.2 x 2.4 x 2.7 E | 2 / yes | 1 |
| ISO containers (TechWeaponPack) | `container_20ft`, `container_40ft` | container_20ft/40ft | Fortifications | 20ft: **2.6 x 6.2** E (long along **z**) | ? | 1 |
| Office / generator / tower containers | `Container_office`, `Container_generator`, `Container_watchtower` | M92_… | Fortifications | 12.4 x 2.6 / 8.3 x 2.7 / 4.7 x 6.6 x 8.6 E | 2 / yes | 1 |
| Ammo and MRE pallets, crates | `Cargo01` … `Cargo06` | M92_Cargo0n | Fortifications | about 1.0-2.0 m E | 2 / yes | 1 |
| Barrels, jerrycan | `Oil Barrel`, `Jerrycan` | M92_Oilbarrel / M92_Jerrycan | Fortifications | 0.8 / 0.4 E | 2 / yes | 1 |
| Portable buildings | `Building01_PBR` … `08_PBR` | M92_Building0n_PBR | Fortifications | 07/08: 16 x 7 x 5; 03: 37.5 x 37.8 E | 10 / yes | 1 |
| Generator | `GeneratorF` | GeneratorF | Fortifications | 5.6 x 4.2 x 2.0 E | ? | 100 |
| Electric box (substation dressing) | `Electric power box` | tr_budka | Fortifications | 6.7 x 13.2 E | ? | 100 |
| Garage | `Garage A`, `Garage B`, `Garage small A/B` | garage_a … | Fortifications | Garage A 30.0 x 32.1 E | ? | 100 |
| Hangars | `Hangar A`, `Hangar B`, `Tech hangar A` | angar_a … | Fortifications | 17.3 x 30.2 / 28.0 x 31.1 / 18.0 x 35.0 E | ? | 100 |
| Bunker (static) | `Fire Control Bunker`, `Shelter`, `Shelter B` | fire_control / ukrytie / ukrytie_b | Fortifications | Shelter 37.6 x 45.0; Shelter B 6.6 x 10.0 E | ? | 100 |
| Comms mast | `Comms tower M`, `TV tower` | tele_bash_m / tele_bash | Fortifications | 19 x 19 x 111 / 68 x 52 x 237 E | ? | 100 |
| Fuel tanks | `Tank`, `Tank 2`, `Tank 3`, `Fuel tank` | bak / airbase_tbilisi_tank_01/02 / toplivo-bak | Warehouses (Fuel tank: Fortifications) | 21.3 / 17.7 / 10.7 / 15.8 x 24.8 x 3.5 E | ? | 100 |
| Depots | `Warehouse`, `.Ammunition depot` | sklad / SkladC | Warehouses | 41.3 x 43.2 / 55.9 x 83.5 E | ? | 100 |
| Command centre | `.Command Center` | ComCenter | Fortifications | 67.4 x 69.3 x 67 E | ? | 100 |

**Vehicle-type fortifications.** These are defined in `vehicles.py` as `Fortification` and are spawned with `coalition.addGroup`; they are units with AI.

| pydcs id | Name |
|---|---|
| `outpost_road` | Road outpost |
| `outpost_road_l` / `outpost_road_r` | Road outpost L / R |
| `outpost` | Outpost |
| `Sandbox` | Bunker 1 |
| `Bunker` | Bunker 2 |
| `house1arm` | Barracks armed |
| `house2arm` | Watch tower armed |
| `houseA_arm` | Building armed |

**Vehicles for parks, supply points and CPs (pydcs ids)**

| Side | Role | pydcs ids |
|---|---|---|
| Red | Fuel | `ATZ-5`, `ATZ-10`, `ATMZ-5`, `TZ-22_KrAZ`, `ATZ-60_Maz` |
| Red | Cargo | `Ural-4320T`, `Ural-375`, `KAMAZ Truck`, `GAZ-66`, `ZIL-135`, `KrAZ6322`, `MAZ-6303` |
| Red | C2 | `Ural-375 PBU` (ME name "Truck Ural-4320 MCC"), `ZIL-131 KUNG` ("Truck ZIL-131 (C2)"), `SKP-11` (mast) |
| Red | Power | `Ural-4320 APA-5D`, `ZiL-131 APA-80` |
| Red | Light vehicles | `UAZ-469`, `Tigr_233036` |
| Red | AFVs | `BTR-80`, `BTR-82A`, `BMP-1/2/3`, `MTLB`, `BRDM-2`, `T-72B`, `T-55` |
| Red | AAA | `ZU-23 Emplacement`, `ZU-23 Emplacement Closed`, `Ural-375 ZU-23`, `ZSU-23-4 Shilka`, `Strela-1 9P31` |
| Blue | Trucks and tankers | `M 818`, `M978 HEMTT Tanker` |
| Blue | Light vehicles | `Hummer`, `M1043 HMMWV Armament`, `M1045 HMMWV TOW` |
| Blue | AFVs | `M-113`, `M-2 Bradley`, `M1126 Stryker ICV`, `LAV-25`, `M-1 Abrams` |
| Blue | Air defence | `Vulcan`, `M1097 Avenger`, `M6 Linebacker` |
| Blue | Older/other trucks | `Land_Rover_101_FC`, `Bedford_MWD` |
| Civil | Factory and warehouse lots | `kamaz_tent_civil`, `ural_4230_civil_b`, `zil-131_civil`, `GD-20` (forklift) |

The `CHAP_*` types (for example `CHAP_M1083`, `CHAP_MATV`) belong to the third-party Currenthill pack ("[CH]" in their names). Do not use them; Foothold does.

### 3.2 Footprints

- **Templates must use the yaw-rotated L x W box.** A static at heading h has its L side along h and its W side to its right.
- **Inflated boxes for armour.** EDM root boxes for armoured vehicles include the turret sweep, so they are inflated (T-72 12.5 x 12.3, BMP-2 10.0 x 10.0). The templates use hull estimates (**e**) for armour and the EDM box for trucks.
- **Bogus boxes.** Some cargo boxes are defaults: `fueltank_cargo`, `iso_container_cargo` and `oiltank_cargo` all read 6.8 x 6.9 x 12.9.
- **Unreadable sizes.** `Concertina wire`, the hedgehogs and dragon's teeth, and the `FarpHide_*` objects have no readable size. Treat their numbers as estimates until they are measured in the Mission Editor.
- **Inconsistent long axis.** The long axis is not the same for every model. These are long along model **z**, across the heading: `Hangar A`, `Barracks 2`, `Container red 1`, `Container brown`, the TechWeaponPack `container_20ft/40ft`, and `Twall_x6`. These are long along **x**: the M92 `Container_20ft`, `Revetment_x4`, `Sandbag_05/16`, `Barrier A`. So the same "parallel to the road" intent needs different relative headings.

### 3.3 Destructibility and kills

- **M92 dressing has life 2.** It dies to any nearby blast. `Building0n_PBR` has 10. `Sandbag_11` has 100.
- **Every M92 object listed has a destroyed model.**
- **Core statics.** Rate is 100 for buildings, 50 for FARP Tent and ammo dump, 20 for the fuel depot and the obstacles, and 0 for concertina and haystacks. Their life values are in the encrypted database.
- **Kills in RC.** Only objects in `S.byName` count (`rc_state.lua:200-221`). An `RC|D|…` name is ignored by the campaign. Every death still fires `S_EVENT_DEAD`, which RC's handler and MOOSE both see.
- **Not tested:**
  - DCS's own scoreboard probably credits kills of enemy-coalition statics.
  - Whether it credits neutral-coalition statics is unknown.
- **Wrecks.**
  - In-game, a destroyed static shows its destroyed model.
  - RC respawns dead campaign statics as wrecks at restart (`dead = true`).
  - I did not test whether `StaticObject.getByName(...):isExist()` stays true for a wreck.
  - For dressing: either do not persist losses (it comes back intact after a restart, which is cosmetic), or keep a small set of dead dressing ids in the save.

### 3.4 Heading conventions

- **Mission coordinates.** x is map north, y (Vec3 z) is east, in metres. Heading is in radians, clockwise from +x. `addStaticObject` takes radians (<https://wiki.hoggitworld.com/view/DCS_func_addStaticObject>).
- **RC.** RC exports degrees and converts them (`rc_world.lua:28, 68`).
- **Grid north.** "North" is the map's grid north. I did not check how far grid north departs from true north on each map.
- **Offset formula.** `rc_ground.lua:112-117` (`offset`) already uses the right formula for a local frame:
  - x = cx + cos h·f − sin h·r
  - y = cy + sin h·f + cos h·r
  - world heading = h + relative heading
- **Same maths as Retribution.** Retribution's rotation (`point_with_heading.py:20-27`) is the same. The templates below use this frame.
- **Name reuse.** A name that matches an existing static destroys that static when the new one spawns (Hoggit, same page). Dressing names must be unique per site and slot.
- **Static vehicles.**
  - In the owner's ME-saved mission `Saved Games\DCS\Missions\AirAss.miz`, static vehicles are saved with `category` = the vehicle's ME category (`"Unarmed"`, `"Armor"`, `"Air Defence"`, `"Infantry"`) and **no** `shape_name`.
  - pydcs writes `"Vehicles"` instead (`dcs/unit.py:177`).
  - **Untested:** that `coalition.addStaticObject` accepts the ME categories for vehicle types. It is the first thing to test.

### 3.5 Roads and terrain (scripting API)

- **`land.getClosestPointOnRoads('roads', x, y)`** takes two numbers and returns two numbers. Use `'railroads'` for rail.
  - <https://wiki.hoggitworld.com/view/DCS_func_getClosestPointOnRoads>
  - RC already calls it correctly (`rc_ground.lua:386-387, 1140-1141`).
- **`land.findPathOnRoads('roads', x1, y1, x2, y2)`** returns a table of Vec2 points along the road. Rail needs `'rails'` because of a known bug. A short route can return many points.
  - <https://wiki.hoggitworld.com/view/DCS_func_findPathOnRoads>
- **`land.getSurfaceType({x, y})`** returns `land.SurfaceType`: LAND 1, SHALLOW_WATER 2, WATER 3, ROAD 4, RUNWAY 5.
  - <https://wiki.hoggitworld.com/view/DCS_func_getSurfaceType>
- **`land.getHeight({x, y})`** gives terrain height. RC's slope test samples ±60 m (`rc_ground.lua:341-350`, `maxSlope` 0.18). For statics, test at the footprint corners instead (see 4.4).
- **`world.searchObjects(Object.Category.SCENERY, {id = world.VolumeType.SPHERE, params = {point = vec3, radius = r}}, handler)`** calls the handler for each object found.
  - <https://wiki.hoggitworld.com/view/DCS_func_searchObjects>
  - The page does not document the handler's return value or the function's return value.
  - **Untested:** whether trees are reported as scenery, and the cost per call.
- **Road direction (untested).** Take `p0` = the closest road point to the centre. Then take `pA`/`pB` = the closest road points to `p0 ± 40 m` along x, and the same along y. Use the pair farthest apart: bearing = `atan2(pB.y − pA.y, pB.x − pA.x)`.
  - Near junctions this can pick the wrong road.
  - It is more robust to call `findPathOnRoads` between two road points about 200 m apart and use the segment that contains `p0`.
- **Road width (untested).** Step outward from `p0` perpendicular to the bearing in 1 m steps while `getSurfaceType == ROAD`. Whether ROAD is reported for every road class on every map is unverified. Fall back to a 3.5 m half-width.

### 3.6 Known pitfalls

| Pitfall | Evidence | Status |
|---|---|---|
| M92 objects do not tilt to the slope; one end floats or sinks | `positioning = "ADD_HEIGTH"` default in `db_M92_Assets.lua:11` | From the definition file. The core objects' mode is unknown. |
| Statics inside map buildings or trees | Retribution and RC do not check | I believe the map object is not removed. Untested. |
| Statics on a road block AI convoys | General DCS behaviour | Untested in RC. RC convoys use these supply roads, so checkpoint barriers on the carriageway may jam the side's own convoys. |
| RC's road snap puts trucks on the road (`rc_ground.lua:386-391`) | Code | Seen in code. |
| Wrong long axis for some models (3.2) | EDM boxes | Measured. |
| Name collision destroys the existing static | Hoggit | Documented. |
| Dressing near a target dies to the bomb blast (life 2) and fires many dead events | M92 definitions | Expected, untested. Costs one name lookup each in RC. |
| Dressing added to `objective.groups` would become AI aim points and change income | `rc_air.lua:469-495`, `export.py:524,545` | Seen in code. |
| Per-static performance cost | Nothing measured | See 4.6. Statics have no AI but are network objects for every client. |
| Startup spawn time | `rc_config.lua:18-19`: 16 objects/s | 400 extra statics add about 25 s at mission start. |

### 3.7 What Foothold does

- **Coalitions.** 390 statics in all: 191 neutral, 182 red, 17 blue. 160 of the neutral ones are M92 dressing.
- **Most common neutral types:**

  | Type | Count |
  |---|---|
  | `HESCO_generator` | 25 |
  | `Sandbag_02` | 17 |
  | `Sandbag_03` | 14 |
  | `Cargo05` | 13 |
  | `Camouflage07` | 11 |
  | `Tent04` | 10 |
  | `Tent03` | 9 |
  | `Building08_PBR` | 6 |

- **Red targets are mostly core statics:**

  | Type | Count |
  |---|---|
  | `FARP Tent` | 54 |
  | `.Command Center` | 20 |
  | `FARP Fuel Depot` | 13 |
  | `FARP Ammo Dump Coating` | 13 |
  | `Fuel tank` | 12 |

- **Vehicles.** 243 of 244 vehicle groups are late-activated templates spawned by script, so the parked dressing is mostly static.
- **Arrangements worth copying.** All are relative offsets in metres.
  - FARP tents in a straight row 9.8 m apart, heading 180°, beside the pad. With the EDM width of 9.9 m they are edge to edge.
  - Tent04 rows 9.5 m apart, along a 29° line, next to two `HESCO_generator` pits 12 m apart.
  - Supply cache: four `Cargo05` crates about 1.2 m apart in a 2 x 2 block, a `Cargo06` beside them, and a `Camouflage01` at the same point covering the pile, all on one heading.
  - Two neutral `Building08_PBR` 8.6 m apart, with a `Camouflage04` 11 m along.
  - Gate: two `BoomBarrier_closed` about 10 m apart facing opposite ways (165° / 345°), with `Building01_PBR` and `Building02_PBR` guard buildings 16-29 m away. These are red.
  - Fuel farm: six `Fuel tank` in a line about 55 m apart, all heading 179°, with ten `Nodding_Donkey_Pump` in two columns 50 m apart.
  - Ammo depot guard: four ZIL-135 in a 29 x 35 m box, about 150 m from the `.Ammunition depot`. A closed ZU-23 emplacement stands at 55-80 m.
  - Road outpost: `outpost_road` with two `Sandbag_04` 45-65 m off and two T-62M beside them.
- **Weakness to avoid.** Foothold's fixed armour groups include units displaced 230-500 m from the rest of the group. They are scattered on purpose, not parked.

---

## 4. Proposal

### 4.1 Principles

1. **Two layers.**
   - The **target layer** is what exists today: Retribution's statics, unchanged, still the strike aim points and the income.
   - The **dressing layer** is new. Its names are `RC|D|<objectiveId>|<slot>`. It is never in `objective.groups` and is never scored.
   - On RC's own sites (roadblock, motorpool, FOB) some template rows are targets. Each template marks them, and they stay in the existing group record.
2. **No AI where none is needed.** Anything parked is a **static vehicle**. Live units are only overwatch and guards that must shoot: 1-3 per site.
3. **Orient to the road.** The +f axis of a site faces the nearest road. A checkpoint lies along the road, with +f pointing from the enemy side toward the own rear.
4. **Fit once and save.** The runtime fits each template the first time it is spawned. The resolved offsets are stored in the save. Restarts reuse them, so `searchObjects` and `getHeight` are not called again and the layout does not move.
5. **Coalition for dressing.**
   - Default: the owner's country. It looks right and costs nothing.
   - Option: a neutral country (miz.py already puts every unused country in the neutrals coalition, `converter/miz.py:106-108`), as Foothold does. That keeps AI and DCS scoring away from it. It is untested whether neutral statics on an enemy base change anything for players.

### 4.2 Template frame and tables

- **Frame.** f is metres forward along the template heading h, r is metres to the right, and the relative heading is in degrees. World position and heading follow 3.4.
- **Kinds.** *static* = `addStaticObject` with a Fortifications, Cargos or Warehouses category. *static vehicle* = `addStaticObject` with a vehicle type (category per 3.4, untested). *live unit* = `addGroup`.
- **Checked.** All rows were checked in pydcs and checked for footprint overlap with a separating-axis test on the L x W boxes. Nets are allowed to cover what is under them. **Result: no overlaps, no unknown type names.**

#### A. Supply point (Class III and V point)

- **Use for:** RC FOB emplacements, Retribution `farp` sites, and the area beside a front base.
- **Layout.** About 150 x 130 m. Fuel on the left, ammunition on the right, at least 50 m apart. Control and tents at the back. Dispensing and loading near the road (+f, road at about f = +70).
- **Spacing.** Bladders 20 m apart, each between two sandbag walls (doctrine: at least 12 m apart and bermed). Ammo stacks 30 m apart behind revetments. That is compressed from real quantity-distance figures.

**supply_red**

| # | Type (pydcs id) | Kind | f (m) | r (m) | Rel. hdg (deg) |
|---|---|---|---|---|---|
| 1 | `FARP Fuel Depot` | static | 10 | -70 | 0 |
| 2 | `Sandbag_16` | static | 4.5 | -70 | 90 |
| 3 | `Sandbag_16` | static | 15.5 | -70 | 90 |
| 4 | `FARP Fuel Depot` | static | 10 | -50 | 0 |
| 5 | `Sandbag_16` | static | 4.5 | -50 | 90 |
| 6 | `Sandbag_16` | static | 15.5 | -50 | 90 |
| 7 | `FARP Fuel Depot` | static | 10 | -30 | 0 |
| 8 | `Sandbag_16` | static | 4.5 | -30 | 90 |
| 9 | `Sandbag_16` | static | 15.5 | -30 | 90 |
| 10 | `ATMZ-5` | static vehicle | 40 | -60 | 0 |
| 11 | `ATZ-10` | static vehicle | 40 | -40 | 0 |
| 12 | `FARP Ammo Dump Coating` | static | 0 | 30 | 0 |
| 13 | `Revetment_x4` | static | 7 | 30 | 90 |
| 14 | `FARP Ammo Dump Coating` | static | 0 | 60 | 0 |
| 15 | `Revetment_x4` | static | 7 | 60 | 90 |
| 16 | `FARP Ammo Dump Coating` | static | -30 | 45 | 0 |
| 17 | `Revetment_x4` | static | -23 | 45 | 90 |
| 18 | `Ural-4320T` | static vehicle | 35 | 35 | 0 |
| 19 | `Ural-4320T` | static vehicle | 35 | 55 | 0 |
| 20 | `FARP CP Blindage` | static | -40 | 0 | 0 |
| 21 | `FARP Tent` | static | -60 | -25 | 90 |
| 22 | `FARP Tent` | static | -60 | 0 | 90 |
| 23 | `Camouflage04` | static | 35 | 45 | 0 |
| 24 | `Sandbag_07` | static | 60 | -8 | 0 |
| 25 | `Sandbag_07` | static | 60 | 8 | 0 |

- **Count:** 25 statics, 4 of them static vehicles. No live units.
- **Target rows:** 1, 4, 7, 10-12, 14, 16, 18-20.
- **Optional guard:** one live `ZU-23 Emplacement` at about (-60, 70).

**supply_blue**

| # | Type (pydcs id) | Kind | f (m) | r (m) | Rel. hdg (deg) |
|---|---|---|---|---|---|
| 1 | `M978 HEMTT Tanker` | static vehicle | 40 | -60 | 0 |
| 2 | `M978 HEMTT Tanker` | static vehicle | 40 | -40 | 0 |
| 3 | `HESCO_wallperimeter_1` | static | 18 | -50 | 90 |
| 4 | `FARP Fuel Depot` | static | 5 | -60 | 0 |
| 5 | `FARP Fuel Depot` | static | 5 | -40 | 0 |
| 6 | `Oil Barrel` | static | 5 | -28 | 0 |
| 7 | `Oil Barrel` | static | 5 | -27 | 0 |
| 8 | `Container_20ft` | static | 0 | 30 | 0 |
| 9 | `Container_20ft` | static | 0 | 35 | 0 |
| 10 | `HESCO_wallperimeter_1` | static | 0 | 41 | 0 |
| 11 | `Container_20ft` | static | 0 | 55 | 0 |
| 12 | `Container_20ft` | static | 0 | 60 | 0 |
| 13 | `HESCO_wallperimeter_1` | static | 0 | 66 | 0 |
| 14 | `Cargo03` | static | -15 | 30 | 0 |
| 15 | `Cargo03` | static | -15 | 31.5 | 0 |
| 16 | `Cargo03` | static | -15 | 33 | 0 |
| 17 | `Camouflage01` | static | -15 | 31.5 | 0 |
| 18 | `M 818` | static vehicle | 35 | 35 | 0 |
| 19 | `M 818` | static vehicle | 35 | 55 | 0 |
| 20 | `Container_office` | static | -40 | 0 | 0 |
| 21 | `Tent04` | static | -60 | -20 | 90 |
| 22 | `Tent04` | static | -60 | 5 | 90 |
| 23 | `Container_generator` | static | -45 | -45 | 0 |
| 24 | `HESCO_post_1` | static | 60 | -12 | 0 |
| 25 | `Container_watchtower` | static | 60 | 14 | 180 |

- **Count:** 25 statics, 4 of them static vehicles. No live units.
- **Target rows:** 1, 2, 4, 5, 8, 9, 11, 12, 18-20.
- **Note.** `FARP Fuel Depot` is a Russian model; DCS has no US fuel-bladder static. For an ATHP look, the M92 containers sit between HESCO walls.

#### B. Motor pool (vehicle park)

- **Layout.** Two rows of five, facing the exit (+f). Vehicles 10-12 m centre to centre; rows 30 m apart, which leaves a lane. Maintenance at the back, fuel at the dispatch point near the gate, gate and guard at f = +60.
- **Under threat** (closer than about 15 km to the front): multiply all f and r by 4. That gives the FM 55-30 dispersion of about 46 m. Drop the gate and put a camo net on every second vehicle.

**motorpool_red**

| # | Type (pydcs id) | Kind | f (m) | r (m) | Rel. hdg (deg) |
|---|---|---|---|---|---|
| 1 | `BMP-2` | static vehicle | 20 | -20 | 0 |
| 2 | `BTR-80` | static vehicle | 20 | -10 | 0 |
| 3 | `BMP-2` | static vehicle | 20 | 0 | 0 |
| 4 | `BTR-80` | static vehicle | 20 | 10 | 0 |
| 5 | `BMP-2` | static vehicle | 20 | 20 | 0 |
| 6 | `Ural-4320T` | static vehicle | -10 | -20 | 0 |
| 7 | `Ural-4320T` | static vehicle | -10 | -10 | 0 |
| 8 | `Ural-4320T` | static vehicle | -10 | 0 | 0 |
| 9 | `GAZ-66` | static vehicle | -10 | 10 | 0 |
| 10 | `GAZ-66` | static vehicle | -10 | 20 | 0 |
| 11 | `Garage A` | static | -50 | -10 | 180 |
| 12 | `ZIL-131 KUNG` | static vehicle | -45 | 20 | 0 |
| 13 | `Ural-4320 APA-5D` | static vehicle | -45 | 30 | 0 |
| 14 | `FARP Tent` | static | -75 | 25 | 90 |
| 15 | `ATZ-10` | static vehicle | 45 | 35 | 0 |
| 16 | `BoomBarrier_closed` | static | 60 | 3 | 90 |
| 17 | `Sandbag_07` | static | 60 | -6 | 0 |
| 18 | `Building08_PBR` | static | 55 | -18 | 90 |
| 19 | `Camouflage07` | static | 20 | -15 | 0 |

- **Count:** 19 statics, 13 of them static vehicles. No live units.
- **Target rows:** all vehicles (1-10, 12, 13, 15) and the garage (11).
- **Vehicle types:** use the base's actual reserve where the data has it. The ones above are defaults.

**motorpool_blue**

| # | Type (pydcs id) | Kind | f (m) | r (m) | Rel. hdg (deg) |
|---|---|---|---|---|---|
| 1 | `M-2 Bradley` | static vehicle | 20 | -24 | 0 |
| 2 | `M-113` | static vehicle | 20 | -12 | 0 |
| 3 | `M-2 Bradley` | static vehicle | 20 | 0 | 0 |
| 4 | `M-113` | static vehicle | 20 | 12 | 0 |
| 5 | `M-2 Bradley` | static vehicle | 20 | 24 | 0 |
| 6 | `M 818` | static vehicle | -10 | -24 | 0 |
| 7 | `M 818` | static vehicle | -10 | -12 | 0 |
| 8 | `M 818` | static vehicle | -10 | 0 | 0 |
| 9 | `Hummer` | static vehicle | -10 | 12 | 0 |
| 10 | `Hummer` | static vehicle | -10 | 24 | 0 |
| 11 | `Shelter02` | static | -50 | -10 | 90 |
| 12 | `Container_office` | static | -45 | 20 | 0 |
| 13 | `Container_generator` | static | -45 | 30 | 0 |
| 14 | `Toolbox01` | static | -36 | -10 | 0 |
| 15 | `Toolbox01` | static | -36 | -8 | 0 |
| 16 | `M978 HEMTT Tanker` | static vehicle | 45 | 35 | 0 |
| 17 | `BoomBarrier_closed` | static | 60 | 3 | 90 |
| 18 | `HESCO_post_1` | static | 60 | -12 | 0 |
| 19 | `Container_watchtower` | static | 55 | 22 | 180 |

- **Count:** 19 statics, 11 of them static vehicles. No live units.
- **Check in the ME:** which way the boom arm swings. Per 3.1 it extends along the model's −z.

#### C. Command post (battalion/regiment)

- **Layout.** Staff vehicles 40-60 m apart, each under its own net, around a dugout (red) or a tent-extended TOC (blue).
- **Generator** 60-80 m away from the centre.
- **Remote signal node** 400 m out: a mast vehicle under a net. Doctrine asks for more than 1 km if possible; 400 m keeps it inside the strike area. **DCS has no field-antenna static.** `Comms tower M` is a 111 m mast and is too big.
- **One live guard vehicle.**

**cp_red**

| # | Type (pydcs id) | Kind | f (m) | r (m) | Rel. hdg (deg) |
|---|---|---|---|---|---|
| 1 | `FARP CP Blindage` | static | 0 | 0 | 0 |
| 2 | `Ural-375 PBU` | static vehicle | 40 | 15 | 200 |
| 3 | `Camouflage04` | static | 40 | 15 | 200 |
| 4 | `ZIL-131 KUNG` | static vehicle | 10 | 50 | 260 |
| 5 | `Camouflage04` | static | 10 | 50 | 260 |
| 6 | `ZIL-131 KUNG` | static vehicle | -40 | 20 | 340 |
| 7 | `Camouflage04` | static | -40 | 20 | 340 |
| 8 | `BTR-80` | static vehicle | -15 | -45 | 40 |
| 9 | `Camouflage06` | static | -15 | -45 | 40 |
| 10 | `UAZ-469` | static vehicle | 30 | -30 | 120 |
| 11 | `UAZ-469` | static vehicle | 36 | -26 | 120 |
| 12 | `FARP Tent` | static | -60 | -20 | 90 |
| 13 | `GeneratorF` | static | -70 | 40 | 0 |
| 14 | `Sandbag_07` | static | 75 | 0 | 0 |
| 15 | `BRDM-2` | live unit | 80 | 15 | 0 |
| 16 | `SKP-11` | static vehicle | 0 | 400 | 270 |
| 17 | `Camouflage04` | static | 0 | 400 | 270 |

- **Count:** 16 statics, 7 of them static vehicles, plus 1 live unit.
- **Target rows:** 1, 2, 4, 6, 8 and 16, plus the live guard.
- **Spacing is an assumption.** FM 100-2-1 could not be read.

**cp_blue**

| # | Type (pydcs id) | Kind | f (m) | r (m) | Rel. hdg (deg) |
|---|---|---|---|---|---|
| 1 | `M-113` | static vehicle | 8 | 0 | 0 |
| 2 | `M-113` | static vehicle | -8 | 0 | 180 |
| 3 | `Tent04` | static | 0 | 9 | 0 |
| 4 | `Camouflage07` | static | 0 | 3 | 0 |
| 5 | `Container_office` | static | -25 | -25 | 90 |
| 6 | `Hummer` | static vehicle | 35 | 20 | 180 |
| 7 | `Hummer` | static vehicle | 35 | 26 | 180 |
| 8 | `M1043 HMMWV Armament` | static vehicle | 35 | 32 | 180 |
| 9 | `Container_generator` | static | -55 | 30 | 0 |
| 10 | `Tent03` | static | -45 | -45 | 90 |
| 11 | `HESCO_post_1` | static | 60 | -10 | 0 |
| 12 | `HESCO_post_1` | static | -60 | 10 | 0 |
| 13 | `M1043 HMMWV Armament` | live unit | 62 | 10 | 0 |
| 14 | `Hummer` | static vehicle | 0 | 400 | 270 |
| 15 | `Camouflage02` | static | 0 | 400 | 270 |

- **Count:** 14 statics, 6 of them static vehicles, plus 1 live unit.
- **Target rows:** 1, 2, 5 and 14, plus the live unit.
- **M-113 stands in for the M577** command track, which is not in DCS. The two are tail to tail with a tent between them, under one net.

#### D. Checkpoint / roadblock

- **Frame.** h is the road bearing. The road centre is r = 0. Approaching traffic from the enemy side comes from −f.
- **Warning cones** at −150 m.
- **Chicane.** Blocks on alternating shoulders every 12 m from −60 to −24 m.
- **Stop line** at 0, with a guard post on the right and the search area beyond it.
- **Overwatch.** Two live vehicles 55-60 m off the road, facing the approach.
- **Keep the carriageway clear on own supply roads.** Put chicane blocks at |r| ≥ road half-width + 1 m and use `BoomBarrier_open`. Only on a road the side's convoys do not use, shift the blocks to r = ±2 and use `BoomBarrier_closed` (a real roadblock).

**checkpoint_red**

| # | Type (pydcs id) | Kind | f (m) | r (m) | Rel. hdg (deg) |
|---|---|---|---|---|---|
| 1 | `Cone02` | static | -150 | 3.5 | 0 |
| 2 | `Cone02` | static | -150 | -3.5 | 0 |
| 3 | `Barrier A` | static | -60 | 3.5 | 0 |
| 4 | `Barrier A` | static | -48 | -3.5 | 0 |
| 5 | `Barrier A` | static | -36 | 3.5 | 0 |
| 6 | `Czech hedgehogs 1` | static | -24 | 6.5 | 0 |
| 7 | `Czech hedgehogs 1` | static | -24 | -6.5 | 0 |
| 8 | `BoomBarrier_open` | static | 0 | 4.5 | 180 |
| 9 | `Sandbox` | live unit | 6 | 12 | 180 |
| 10 | `Sandbag_07` | static | 4 | -9 | 0 |
| 11 | `Building08_PBR` | static | 18 | 16 | 0 |
| 12 | `Concertina wire` | static | -8 | 9 | 0 |
| 13 | `Concertina wire` | static | -8 | -9 | 0 |
| 14 | `BMP-2` | live unit | 25 | -60 | 180 |
| 15 | `BTR-80` | live unit | 35 | 55 | 180 |

- **Count:** 12 statics and 3 live units. Without the `Sandbox` bunker it is 2 live units, the same as RC's roadblock today.
- **`Sandbox` ("Bunker 1")** is a vehicle-type fortification, so it is a unit with AI.

**checkpoint_blue**

| # | Type (pydcs id) | Kind | f (m) | r (m) | Rel. hdg (deg) |
|---|---|---|---|---|---|
| 1 | `Cone02` | static | -150 | 3.5 | 0 |
| 2 | `Cone02` | static | -150 | -3.5 | 0 |
| 3 | `Barrier A` | static | -60 | 3.5 | 0 |
| 4 | `Barrier A` | static | -48 | -3.5 | 0 |
| 5 | `Barrier A` | static | -36 | 3.5 | 0 |
| 6 | `Barrier A` | static | -24 | -3.5 | 0 |
| 7 | `BoomBarrier_open` | static | 0 | 4.5 | 180 |
| 8 | `Container_watchtower` | static | 8 | 12 | 180 |
| 9 | `HESCO_wallperimeter_1` | static | 22 | 16 | 0 |
| 10 | `Sandbag_07` | static | 4 | -9 | 0 |
| 11 | `Concertina wire` | static | -8 | 9 | 0 |
| 12 | `Concertina wire` | static | -8 | -9 | 0 |
| 13 | `M1043 HMMWV Armament` | live unit | 25 | -60 | 180 |
| 14 | `M-2 Bradley` | live unit | 35 | 55 | 180 |

- **Count:** 12 statics and 2 live units.
- **Siting** follows FM 3-19.4 6-96/6-117: prefer a bend, bridge, defile or junction. The script can prefer a road point where the bearing changes by more than 30° within 150 m, or a junction where `getClosestPointOnRoads` jumps.

#### E. Infrastructure dressing kit (around Retribution's existing statics)

Keep the Retribution statics exactly where they are. They are proven non-overlapping, and they are the income and the aim points. Wrap a kit around them:

1. **Measure.** Compute the site box in the template frame. h is the bearing to the nearest road if there is one within 400 m, otherwise the TGO heading. The box is the extent of every target static's footprint, plus 12 m.
2. **Gate on the road side** (front edge, centre):
   - `BoomBarrier_closed` at (front + 2, +3)
   - `Sandbag_07` at (front + 2, −6)
   - guard hut `Building08_PBR` (red) or `Container_office` (blue) at (front − 6, −18)
3. **Two corner posts at the front corners:** `Sandbag_13` (red) or `HESCO_watchtower_1` (blue).
4. **Category add-ons**, each at most 8 statics, placed outside the target footprints:

| Category | Add-on |
|---|---|
| ammo | 2-3 `FARP Ammo Dump Coating` field stacks 30-40 m apart in the box, each with one `Revetment_x4` on its road side; one `Revetment_x8` between the depot and each hangar. |
| fuel | Berm walls of `Revetment_x8` (32 m) around the tank block: about 10 for `fuel1`, whose block is about 46 x 92 m plus a 5 m margin. One `ATZ-10` / `M978 HEMTT Tanker` static vehicle at a loading point on the road side. |
| factory | 4 civilian trucks as static vehicles (`kamaz_tent_civil`, `ural_4230_civil_b`, `zil-131_civil`) in a row at 6 m spacing by the road. A stack of 2-4 `Container_20ft`/`container_40ft`. `Pile of Woods` x2. |
| ware | 2 rows of `Cargo01`-`Cargo06` pallets with a `Camouflage04` over one row (the Foothold pattern). `GD-20` forklift static. 2 trucks at the hangar doors. |
| power | 3 `Electric power box` in a row 10 m apart. One `GeneratorF`. |
| comms (single tower) | `Container_generator` and `Electric power box` 20-25 m from the tower base. 2 `Sandbag_07`. Total 4. |
| fob / commandcenter | `cp_red` / `cp_blue` rows 2-14 outside the compound. |
| armour parked at a base (`vehicleGroup`, BASE_DEFENSE) | No new objects. When the group is more than 40 km from the front, re-lay its existing live units in the motor-pool row pattern (rows 1-10 of template B) instead of the wedge. It costs nothing extra. |

**Count:** about 5 statics for gate and posts plus 4-10 for the category add-on, so 9-15 per site.

### 4.3 Fitting a template to terrain, roads and scenery

These rules are untested. They use only the API calls in 3.5, run in Lua at first spawn, and the result is saved.

1. **Orientation.**
   - Find `p0` = the closest road point to the centre c, within 400 m (sites) or 2.5 km (checkpoint, the existing `roadSnap`).
   - Find the road bearing b (3.5).
   - **Sites:** h = bearing from c to p0, snapped to b ± 90°, so +f faces the road. Keep the front edge at least 15 m from the road edge.
   - **Checkpoint:** centre = p0, and h = b or b + 180°, whichever points away from the enemy front (the dot product with the vector from `G.linePosition` to the own base).
   - **No road:** keep the TGO heading.
2. **Per-object test.** Corners are the four corners of the rotated L x W box.
   - `getSurfaceType` at the centre and the 4 corners is LAND. ROAD is allowed only for checkpoint rows flagged "on road".
   - Slope from `getHeight` at the 4 corners: (max − min) / L must be at most 0.05 for buildings, tanks, containers and walls (no tilt, 3.6), and at most 0.15 for vehicles, sandbags and nets. RC's front-group limit is 0.18.
   - No scenery inside the footprint's circumscribed circle plus 3 m (`world.searchObjects(Object.Category.SCENERY, sphere)`).
   - No overlap with the site's own targets or already placed rows. This is the same rectangle test as in the appendix, in Lua, with no API call.
3. **Clusters move together.** These rows move as one: a bladder and its two walls, a stack and its revetment, a vehicle and its net, the gate set, the remote node.
   - If a cluster fails, try shifts of ±6, ±12 and ±18 m along f, then along r: 12 tries.
   - Still failing: drop the cluster if it is dressing. Never drop targets on RC's own sites; move the whole site instead (step 4).
4. **Site-level fallback.**
   - If more than 40 % of the clusters fail, try the template mirrored (r → −r), then rotated 180°.
   - Then move the centre up to 150 m away from the scenery centroid, or 300 m for an RC emplacement.
   - Then give up and spawn only the targets, as today.
5. **Determinism.** Seed per objective id. Keep the RNG out of the template itself: fixed offsets, with ±1-2 m jitter and ±3° on dressing only.
6. **Budget per fit.** At most about 1 + 4 x rows `getHeight` calls and 1 `searchObjects` per cluster. Fit one site per spawn tick inside the existing world queue, so a fit never runs in the same frame as another. The time per call is unmeasured; log it with `D.every`-style timing on the first run.

### 4.4 Where it plugs in

| Step | Where | What |
|---|---|---|
| Templates as data | `converter/export.py` `build()` (`export.py:840-866`) | New top-level `layouts` table (the tables above, per side). Register every dressing type with `TypeTable.add_static` (`export.py:210-219`). Static vehicles need the ME category (`Unarmed`/`Armor`/`Air Defence`/`Infantry`) from the pydcs holder class, because pydcs's own static writer says `"Vehicles"`. |
| Template choice per objective | `export.py` `objective()` (`export.py:516-553`) | Add `layout = <category kit>`. Do **not** touch `groups` or `income`. |
| Fitting and spawning | new `runtime/src/rc_dress.lua`, called from `W.jobsFor` (`rc_world.lua:125-162`) | Append `kind = "static"` jobs with `RC|D|…` names and the fitted position. They use the same `spawnStatic` (`rc_world.lua:59-73`), extended to pass a category for static vehicles. |
| Persistence | `rc_state.lua` snapshot/restore (`rc_state.lua:266-410`) | `S.dress[objectiveId] = { h, cx, cy, rows = {{slot, x, y, hdg}} }`, plus optional dead slots. |
| Culling (optional) | `rc_world.lua:267-283, 389-460` | Dressing can sleep and wake with the objective's bubble even though buildings are never culled. That is cosmetic only. Decide after measuring. |
| Roadblock → checkpoint | `rc_ground.lua:949-963` | Snap to the road (`getClosestPointOnRoads`), take the bearing, place template D. Spawn its live rows as the existing `kind = "roadblock"` group (ids 14-15), and the statics as `RC|D|RB|<serial>|n`. Destroy the statics in `despawnAll`/`despawn` when the group goes. |
| Motorpool / FOB emplacement | `rc_ground.lua:1820-1828` (`spawnEmplacement`), 1885-1897 | **Option 1 (low risk):** keep the 3-4 live trucks, moved 20 m off the road, and add templates B or A as dressing. **Option 2 (fewer units):** make the trucks static vehicles. That needs `liveCount` and removal on death (`rc_ground.lua:2070-2078`) and the commander's convoy target list (`rc_ground.lua:1517`, BAI on a GROUP) to handle statics. |
| FOB command post | the same emplacement, `kind = "fob"` | Template C next to template A, 150 m apart. |

### 4.5 Cost

Counts are per campaign at mission start. Retribution counts are from the exported data (1.4).

| Item | Statics added | Live units added |
|---|---|---|
| Infrastructure kit, Black Sea 35 sites x 9-15 | 315-525 (about 400) | 0 |
| Infrastructure kit, Golan 39 sites (8 comms at 4 each) | about 400 | 0 |
| Checkpoint per roadblock (1 per side per front, `rc_ground.lua:951-962`) | +12 each | +0 (2 as today) or +1 with `Sandbox` |
| RC motorpool (today 3 live trucks) | +19 | Option 1: 0; option 2: **−3** |
| RC FOB (today 4 live trucks) | +25 (A) +14-16 (C) | Option 1: +1 (CP guard); option 2: **−3** |
| Base armour re-laid in rows | 0 | 0 |

- **Live AI is the load.** In the owner's logs the load was DCS AI for about 1,050 live ground units and the air war, not statics: `docs/optimization.md`, "Numbers from the owner's 0.15 run". Statics run no AI.
- **Startup.** At 16 objects/s, 400 statics add about 25 s at mission start.
- **Clients.** Each static is still a network object for each client and a draw call near it. Foothold runs 390 statics plus its units on public servers, which suggests a few hundred is normal. **This was not measured.**
- **Recommended limits:**
  - At most about 15 dressing statics per infrastructure site and 25 per RC site.
  - At most about 600 dressing statics campaign-wide. Thin the add-ons first if a campaign goes over.
  - Never more than 3 live units per site.
  - Add a `dress.enabled` switch and a `dress.maxStatics` cap in `rc_config.lua`, so one run can be done with dressing off for comparison.

### 4.6 Tests to run before building on this

1. `coalition.addStaticObject` with a vehicle type (`Ural-4320T`) and category `"Unarmed"`; and with `"Vehicles"`. Does it spawn, and is it destructible?
2. One M92 object and one core object on a 10 % slope: do they float or sink?
3. A static on top of a map building and on a tree line: what does it look like, and does `world.searchObjects(Object.Category.SCENERY, …)` see the building or the trees? Time 100 calls.
4. An RC convoy driving through template D with blocks at |r| = 3.5 m and at |r| = half-width + 1 m: does it pass, slow down or stop?
5. The road-bearing method (3.5) on 20 random road points per map: compare with `findPathOnRoads`.
6. A neutral-country static near a red target: does AI CAS or BAI engage it? Does the DCS scoreboard credit a player for it?
7. `isExist()` of a destroyed static, and whether a static spawned with `dead = true` counts as an object for collision.
8. FPS and server frame time with dressing on and off, same campaign, same time. Use `D.timingSummary` and the stats line.

---

## Appendix: verification notes

- **Type names.** Every id in the template tables and in section 3.1 was looked up in pydcs 0.15.0. Statics were checked in `Fortification`, `Warehouse`, `Cargo` and `Heliport`; vehicles in `vehicle_map`. None was missing.
  - Mod types are named only as warnings: `CHAP_*` (Currenthill), and Foothold's `tt_*`/`HL_*` technicals, which do exist in pydcs.
- **Overlap check.** Each template was tested in its own frame for pairwise overlap of the yaw-rotated L x W boxes (separating-axis test). Nets were allowed to cover vehicles and cargo. Result: no overlaps.
  - Boxes marked **e** are estimates: armour hulls, `Ural-375 PBU`, `GAZ-66`, `KAMAZ Truck`, `M978 HEMTT Tanker`, `Hummer`, `M-113`, `M-2 Bradley`, `Sandbox`, `outpost_road`, `Concertina wire`, `Czech hedgehogs 1`.
- **Retribution "under 8 m" pairs.** The pairs flagged in 1.4 are `FARP Fuel Depot` x2 at 6 m. With the EDM box (5.7 x 5.0, heading 180°) they are about 1 m clear, not overlapping.
- **Not reached.** These sources could not be read:
  - ATP 4-35, FM 100-2-1 and ATTP 3-39.32: the PDFs did not render through the fetch tool.
  - GlobalSecurity: HTTP 403.

  Figures attributed to them come from search snippets and are marked as such.
