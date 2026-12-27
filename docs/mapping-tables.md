# Mapping tables

Checked against `Moose_.lua` (commit `69bb1ad`, the only MOOSE the runtime loads) on 2026-11-11 by grepping each `function CLASS:Method`. Nothing here has run in DCS yet.

## 1. Retribution FlightType → MOOSE AUFTRAG (used from Phase 4)

Signatures are copied from `Moose_.lua`.

| Retribution task | AUFTRAG constructor (verified signature) | Notes |
|---|---|---|
| BARCAP | `AUFTRAG:NewCAP(ZoneCAP, Altitude, Speed, Coordinate, Heading, Leg, TargetTypes)` | Zone around the protected base; rounds from the commander |
| TARCAP, SWEEP | `AUFTRAG:NewCAP(...)` + `AUFTRAG:SetTime(ClockStart, ClockStop)` | MOOSE has no sweep type |
| INTERCEPTION | `AUFTRAG:NewINTERCEPT(Target)` | |
| CAS | `AUFTRAG:NewCASENHANCED(CasZone, Altitude, Speed, RangeMax, NoEngageZoneSet, TargetTypes)` or `NewCAS(ZoneCAS, Altitude, Speed, Coordinate, Heading, Leg, TargetTypes)` | Zone = front section |
| BAI | `AUFTRAG:NewBAI(Target, Altitude)` | Battle position, convoy or motorpool |
| ARMED_RECON | `AUFTRAG:NewCASENHANCED(...)` around the base; alternative `NewRECON(ZoneSet, Speed, Altitude, Adinfinitum, Randomly, Formation)` | Test both in DCS |
| STRIKE | `AUFTRAG:NewSTRIKE(Target, Altitude, EngageWeaponType)`; `NewBOMBING(Target, Altitude, EngageWeaponType, Divebomb)`; `NewBOMBCARPET(Target, Altitude, CarpetLength)` | |
| OCA_RUNWAY | `AUFTRAG:NewBOMBRUNWAY(Airdrome, Altitude)` | |
| OCA_AIRCRAFT | `AUFTRAG:NewSTRIKE(...)` on parking | |
| SEAD, SEAD_ESCORT | `AUFTRAG:NewSEAD(Target, Altitude)` | |
| SEAD_SWEEP | `AUFTRAG:NewSEADInZone(TargetZone, Altitude, TargetTypes, Duration)` | |
| DEAD | `AUFTRAG:NewSEAD(...)` then `NewBAI(...)` / `NewSTRIKE(...)` | |
| ANTISHIP | `AUFTRAG:NewANTISHIP(Target, Altitude)` | |
| ESCORT | `AUFTRAG:NewESCORT(EscortGroup, OffsetVector, EngageMaxDistance, TargetTypes)` | Only once the escorted group is alive |
| AEWC | `AUFTRAG:NewAWACS(Coordinate, Altitude, Speed, Heading, Leg)` | |
| REFUELING | `AUFTRAG:NewTANKER(Coordinate, Altitude, Speed, Heading, Leg, RefuelSystem)` | |
| RECOVERY | `AUFTRAG:NewRECOVERYTANKER(Carrier, Altitude, Speed, Leg, RelHeading, OffsetDist, OffsetAngle, UpdateDistance)` | |
| AIR_ASSAULT | `AUFTRAG:NewTROOPTRANSPORT(TransportGroupSet, DropoffCoordinate, PickupCoordinate, PickupRadius)` | Helicopters must land to unload |
| TRANSPORT | `AUFTRAG:NewCARGOTRANSPORT(StaticCargo, DropZone)` / `NewTROOPTRANSPORT(...)` | Logistics, Phase 5b |

Executors: `AIRWING:New(warehousename, airwingname)`, `AIRWING:AddSquadron(Squadron)`, `AIRWING:NewPayload(Unit, Npayloads, MissionTypes, Performance)`, `SQUADRON:New(TemplateGroupName, Ngroups, SquadronName)`, `LEGION:AddMission(Mission)`. IADS: `MANTIS:New(name, samprefix, ewrprefix, hq, Coalition, dynamic, awacs, EmOnOff, Padding, Zones)`.

Ground stances (Phase 5): `NewARMORATTACK(Target, Speed, Formation)`, `NewGROUNDATTACK(Target, Speed, Formation)`, `NewONGUARD(Coordinate)`, `NewARMOREDGUARD(Coordinate, Formation)`, `NewPATROLZONE(Zone, Speed, Altitude, Formation)`, `NewARTY(Target, Nshots, Radius, Altitude)`, `NewBARRAGE(Zone, Heading, Angle, Radius, Altitude, Nshots)`.

## 2. Data file → DCS objects (Phase 1, `rc_world`)

| Data | DCS call | Name in DCS |
|---|---|---|
| Objective group, units of kind `vehicle` | `coalition.addGroup(countryId, Group.Category.GROUND, t)` | group `RC\|G\|<group id>\|<name>`, units `RC\|U\|<unit id>\|<DCS type>` |
| Objective group, units of kind `ship` | `coalition.addGroup(countryId, Group.Category.SHIP, t)` | same scheme |
| Unit of kind `static` (buildings) | `coalition.addStaticObject(countryId, t)` with `category` and `shape_name` from `unitTypes.static` | `RC\|U\|<unit id>\|<DCS type>` |
| Unit of kind `scenery` (a map building) | not spawned | tracked by its zone from Phase 2 |
| Carrier / LHA groups | placed in the `.miz` by the converter, adopted by name | same scheme |
| FOB helipads | placed in the `.miz` by the converter | `RC\|PAD\|<control point number>\|<pad number>` |

The country for each side is `meta.sideCountry` (one country per side; in a mirror match red uses "Combined Joint Task Forces Red").

## 3. Drawings (Phase 1, `rc_draw`)

All with coalition `-1` (everyone) and read-only.

| Thing | Call | Style |
|---|---|---|
| Base (airfield, FOB, carrier, LHA) | `trigger.action.circleToAll` + `textToAll` | Owner colour, faint fill, radius = capture radius (3000 m) |
| Infrastructure (building objective) | `circleToAll` (350 m) + `textToAll` | Owner colour; dashed when damaged; grey dotted when destroyed |
| Supply route / shipping lane | `lineToAll` per segment | Grey dashed / blue-grey dotted |

Line types: 1 solid, 2 dashed, 3 dotted.

## 4. Commodities (Phase 5b)

Not built yet. Until then the `.miz` has limited **aircraft** and **fuel** at campaign airbases and unlimited **munitions** (a limited munitions warehouse with no weapon list starts empty). Starting jet fuel: 500 t + 50 t per aircraft based there.
