# How the shipped campaigns are built (survey of the examples)

From `scripts/survey.py` over the 68 example campaigns in the converter's
`dcs-retribution-dev\resources\campaigns` (63 at format 10.x; campaigns this skill built are skipped), 2026-11-29. Full numbers:
`data/survey.md`; per campaign: `data/survey.json`. Re-run the survey after Retribution
updates. The reference builds are Starfire's format-10.9 campaigns
(`operation_vectrons_claw` - the wiki's own example, Caucasus; `operation_peace_spring`,
`crossing_the_rubicon`, `exercise_able_archer`, `operation_gazelle`, `red_sea_rising`):
they use every current feature. Open them in the mission editor to see the patterns below.

## Supply routes - the part AI supply depends on

The converter's convoys drive **"On Road" from one route waypoint to the next**
(`runtime/src/rc_ground.lua`); every waypoint snaps to the nearest DCS road. A waypoint
off the road, or on a side road, sends the convoy the wrong way. So:

- **Every route waypoint sits on the intended road.** Take them from a real road line
  (`roads.py`), never by hand between towns. Measured against OpenStreetMap roads, the
  reference campaigns' waypoints are a median 2-44 m from the road (77-99% within 100 m;
  ends and convoy spawns even closer). That also shows DCS roads match real roads to tens
  of metres on these maps, so OSM road lines are a sound source for DCS waypoints.
- Never hand-place a `via` hint between towns "roughly on the road": a hint off the road
  forces a detour (one bad hint turned a 22 km road into 28 km). Hints only where the
  route must choose (e.g. a specific bridge or pass), placed on that road.
- **Ends 3-7 km outside the base**, on the road at the edge of town / the base gate
  road, not at the airfield centre (reference routes: first/last waypoint 3-7 km from the
  control point; all-campaign median 1 km). Retribution assigns each end to the CONTROL
  POINT NEAREST it, so an end must still be nearer its own base than any other.
- **Spacing:** reference routes have a waypoint every 1-18 km (median ~5 km) along main
  roads, more where the road turns or forks; dense "traced" campaigns (`scenic_route`,
  `operation_blackball`) put one every 0.4-0.7 km. Keep every turn and junction where the
  convoy must choose a road; never leave a gap long enough for DCS to pick another road.
- **Route length / straight line**: median 1.09 (max ~2.4). Much more means a detour
  (wrong road or a closed border on today's map).
- Waypoint action on the M113 route: "Off Road" (all references); it is a path, not a drive.
- Front lines are drawn across these routes, so a route that zig-zags flips the front.

## Convoy spawns (Scout HMMWV, format 10.7+)

Used by every reference campaign (about a third of all campaigns). One per route end: a CJTF Blue
"M1043 HMMWV Armament" group whose first point is within ~50-200 m of the route end and
whose **"On Road"** waypoints trace the road **back toward the base** for 3.5-5 km, a
point every 50-300 m. Retribution lines new convoys up along it (100 ft apart), so they
start on the road instead of forming up in fields. The builder generates them from the
road line (`roads.py`).

## Control points

| per campaign | p10 | median | p90 |
|---|---|---|---|
| blue airfields | 1 | 2 | 5 |
| red airfields | 2 | 5 | 9 |
| neutral airfields | 0 | 0 | 2 (references: 1-5) |
| FOBs | 0 | 1 | 10 |
| blue carrier / LHA | 0 | 1 | 1 |

- 62 of 63 mark bases for inversion (airfield "unlimited aircraft", FOB/carrier late
  activation): give every campaign an `invert: true` set that makes sense reversed.
- FOBs with pads: median **8 invisible FARP pads**, 0.5 km (p90 1.4 km) from the FOB.
- CTLD / air-assault zones: radius median **152 m** (500 ft), 2-3.5 km from the CP, 1-2
  per CP, on open flat ground with a clear walk to the CP.
- Influence zones (red trigger zones whose property value is a CP name) in references
  where a FOB sits close to an enemy base.

## Objectives (density and distance)

Median **9.5 objectives per land control point** (p90 19); a base is a cluster, not one
site. Distance from the owning control point (km):

| type | p10 | median | p90 | notes |
|---|---|---|---|---|
| AAA | 0.9 | 2.7 | 20 | point defence around bases and depots |
| SHORAD | 0.9 | 4.0 | 23 | with every base and key target |
| MERAD | 1.5 | 12.6 | 53 | covering approaches, not on the runway |
| LORAD | 1.5 | 10.3 | 64 | few (references: 4) |
| EWR | 0.6 | 19.6 | 78 | high ground, spread out |
| armour | 1.2 | 5.1 | 28 | many (references 16-23), toward the front |
| factory | 1.2 | 5.1 | 28 | rear bases |
| ammo depot | 0.5 | 2.4 | 15 | |
| motorpool | 4.3 | 6.2 | 10 | always > 3.3 km |
| strike | 1.0 | 6.0 | 38 | plus map-building (scenery) targets: 21-35 in references |
| missile | 5.5 | 35 | 83 | |
| coastal | 5.2 | 21 | 81 | |
| ship | 7.0 | 34 | 106 | |
| oil platform | 16 | 53 | 169 | |

References set a heading on 100% of objectives (all campaigns: ~60%); 0 means "auto".

### The campaigns Magman102 enjoys (2026-12-01; `campaigns/_compare/comparison.md`, `layouts.png`)

| | Falcon Went Over The Mountain | Operation Blackball | Five-Day War (skill) | shipped median |
|---|---|---|---|---|
| bases | 10 | 10 (3 airfields, 3 FOBs, CV + LHA each side) | 23 | 14 |
| objectives (per base) | 217 (22) | 113 (11) | 44 (2) | 100 (8) |
| more than 15 km from any base | 96 (44 %) | 48 | 6 | 29 |
| SAM sites (MR/LR) | 52 (32) | 15 (7) | 9 (5) | 24 (11) |
| EWR / armour | 13 / 58 | 9 / 25 | 6 / 6 | 4 / 25 |
| missile + coastal / ships / oil | 12 / 0 / 2 | 18 / 11 / 7 | 0 / 3 / 0 | 1 / 1 / 0 |
| advanced IADS links | 83 | 0 | 0 | 0 |
| routes | 8 (4-5 waypoints, off road) | 5 + 6 shipping lanes round the island | 21 | 5 |

What they share: few bases, many objectives, and the objectives spread through the
ground between bases (SAM belts across the approaches, EWRs, depots, missile sites,
industry), not clustered on the bases. `layers.py` measures a spec against these
(`check`) and proposes the missing layers (`plan`).

## Armour, EWR and missile placement (2026-12-01)

Measured in the campaigns Magman102 enjoys plus "Scenic Route Merged" (Persian Gulf, which he
points to as the best example), against each group's nearest supply route, the front (the
middle of each front road) and its own base; `scripts/placement.py` [campaign.yaml]; rules in
`layers.py`.

| | Blackball | Falcon | Scenic Merge | all shipped |
|---|---|---|---|---|
| armour groups | 25 | 58 | 48 | 1864 |
| armour within 1 km / 3 km of a route | 96 % / 100 % | 60 % / 83 % | 60 % / 90 % | 37 % / - |
| armour distance from the road (median) | 0.2 km | 0.6 km | 0.8 km | 1.8 km |
| armour nearest other armour (median) | 1.1 km | 1.5 km | 17 km | 3.6 km |
| EWR nearest other EWR (median) | 37 km | 41 km | 98 km | 50 km |
| EWR distance from routes (median) | 1.1 km | 9.6 km | 3.9 km | 17 km |
| missile sites | 8 | 10 | 31 | 202 |
| missile distance from routes (median) | 6 km | 10 km | 33 km | 28 km |
| missile behind own base / behind the front | 16 km / - | 32 km / 54-106 km | 35 km / - | 36 km / 60-180 km |
| missile nearest other missile (median) | 31 km | 26 km | 37 km | 48 km |

- **Armour lines the roads.** Along each route the armour sits in the first 0-15 km of road
  out of the bases (both ends) in clusters of 2-5 groups 0.2-1.5 km apart (Blackball,
  Falcon), or one or two per road spread through the whole network (Scenic Merge), with
  a few clusters partway along (towns, junctions). Headings follow the road. The front
  advances along those roads, so the armour joins the battle where the players are.
- **EWRs spread out and stand off the roads**, on high ground (Falcon EWRs 20-1620 m), near
  a base or between bases, never two together.
- **Missile sites are deep and hidden**: far from the roads, well behind the front, spread
  25-40 km apart, all facing the same way (toward the enemy; Scenic Merge: every one 324°),
  enemy bases 110-200 km away (inside Scud range).

## Ranking of 81 campaigns by player enjoyment (2026-12-04)

Full table: `campaigns/_compare/ranking_2026-12-04.md`. Top 5: Falcon Went Over The
Mountain, Scenic Route Merged, Operation Blackball, Hornet's Nest, Allied Sword. What
separates the top from the middle:

- **Short transit.** The player's attack squadrons are within ~100 km of the front, so a
  mission is mostly fighting. The skill-built Sinai Skyhawk (14th) loses most here: A-4s 200-
  315 km back (16-27 min each way at 420 kt).
- **Fewer, busier bases.** The top five have 8-16 bases. Sinai Skyhawk has 42 bases and 51
  routes (the most of all 81), and many rear bases see no fighting.
- **Armour where the fight is.** 25-60 groups, on the front roads. Sinai's planner proposed
  146 because its targets grew with 42 bases, so layers.py now caps that scaling (2x armour,
  1.5x missiles).
- **Balanced air.** Fighter aircraft per side within about 2:1. Sinai: red 100 vs blue 32.
- **A sectored IADS.** Several power and comms nodes, each feeding nearby sites. One node
  feeding 46 sites up to 340 km away makes a single strike blind the whole network.
- **Era-true kit.** No SAM, MANPADS or vehicle newer than the start date (the validator
  now checks units with no year in Retribution too).

## Air defence layers by doctrine (2026-12-18)

On a map with prepared SAM sites (Syria, Sinai) choose each battery's place from
`sam_emplacements.py near` first, then check it against the layers below: a site 5 km off the
textbook depth beats an open field at the exact depth.

Magman102 asked for SAM spacing and layers that match real doctrine. What each side used, by
depth behind the front (rules in SKILL.md and `layers.py`: SAM_SPACING_KM 12, SAM_FRONT_KM 10):

| layer | Soviet / Warsaw Pact | NATO (Central Europe) |
|---|---|---|
| 0-5 km | regiment: ZSU-23-4, SA-9 (later SA-13), S-60 guns, MANPADS | division: Chaparral, Vulcan (later Roland, Gepard, Rapier) with the forward brigades |
| 5-15 km | division SAM regiment: SA-6 (1970+), later SA-8, SA-11; 3 batteries ~5 km back, 2 covering the 10 km gaps 10 km further back | division SHORAD at strips, FOBs and HQs |
| 10-30 km | army SAM brigade: SA-4 Krug (1967+, 27 launchers; first echelon ~10 km back, second 15 km further); S-75 stands in (no SA-4 in DCS) | corps Hawk belt: batteries 15-25 km apart, overlapping rings, no gaps |
| 30 km + | national PVO: S-75 rings round the capital, industry and air bases (NVA FRR-16 round Berlin: Fuerstenwalde, Proetzel, Klosterfelde, Kremmen), later S-125, S-200, S-300 | Nike Hercules belt 15-20 km behind the Hawk belt (later Patriot); Hawk stands in (no Nike in DCS) |

In-service dates are per country: the NVA's first S-125 battalions came on 1 December 1971
(43rd brigade, on the coast), the Soviets had it from 1961; the SA-6 Kub was accepted in 1967
and reached troops in 1970; the Luftwaffe flew basic Hawk (about 25 km) from the mid-1960s and
Improved Hawk from the mid-1970s.

Example, Autobahn Strips 1970 (Dec 18): NATO had one Hawk 5 km from the front (its ring
covered both Pact FOBs) and a third battery 11 km behind Merseburg; the Pact had five S-125s
(not in the GDR until late 1971) and its Kubs 16-38 km back. Rebuilt: NATO forward Hawk belt
of six 12-28 km back across the whole front, six over the bases behind; Pact Kub regiment
7-15 km back, S-75 army layer 17-30 km back, S-75 round Berlin on the real Kremmen site.

Sources: warhistory.org "Soviet Air Defence" (2020); vtnvagt.de "Die Entwicklung der
Luftverteidigung der NVA"; Wikipedia "Air Forces of the National People's Army";
usarmygermany.com 94th ADA Brigade (Hawk belt 15-20 km in front of the Nike belt, 1960
plan); dewiki "MIM-23 HAWK" (Hawk belt from Denmark to Austria, overlapping coverage).

## Squadrons

- Median 28 squadrons per campaign (p10 15, p90 51), 3 per base (max ~6 at a hub).
- Sizes (references): 16 fighters / multirole, 12 strike, 4 helicopters, tankers and
  transports, 2 AEW&C. 50 of 64 campaigns set sizes.
- Primary mix (all campaigns): BARCAP, CAS, BAI, Strike, Transport, Refueling, AEW&C, SEAD,
  Escort, Air Assault, DEAD, TARCAP. Secondary: `any` or `air-to-ground` mostly.
- Airfields keyed by id (with a `# name` comment), FOBs/carriers by group name.
- One aircraft per squadron is normal; add an alternative for players who pick another
  faction.

## Economy and settings

- Money when set: player median 1200, enemy 1450; income player ~1.1, enemy ~0.7 (the AI
  is generous with money, so references give it less).
- Common settings: `squadron_start_full: true`; mod switches (`hercules`, `uh_60l`,
  `f22_raptor`, `fa_18efg`) only when the faction uses those mods; `max_frontline_width`.
- Faction choice: references pick a playable faction over a too-thin historical one and
  say so in the description ("Turkey 2005 would be historical ... only two jets"). For a
  real-world campaign keep the historical faction, and offer the playable alternative.

## Naming

Shipped campaigns mostly keep editor default names ("Ground-12", "Static Workshop A-3").
Name groups for what they are ("RUS Buk Java", "Gori Military Base"): the names show in
Retribution, kneeboards and the converter's F10 map.
