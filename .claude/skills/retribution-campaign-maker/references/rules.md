# Rules that bite, in full

Each rule with its measurements and Magman102's own words (moved from SKILL.md verbatim on
2026-12-29). SKILL.md lists them in one line each; read the full rule before you act on it.

- **DCS's own objects first (Magman102 2026-12-28: "it should prioritize ingame objects instead of
  placing its own").** Starfighter 1968 put FOBs on two real DCS bases and then laid its own six
  pads and compound beside the map's. Never place what the map has:
  - *Heliports.* Germany has 112 helicopter bases ("H FRG 04", 66 with two or more pads), Syria
    150 ("HC01"), a few on Afghanistan, Kola, Sinai, the Marianas and the Falklands. They are real DCS
    airbases with painted pads and spawn points. A FOB within 1.5 km of one uses it by itself:
    the builder puts Invisible FARPs on the map's pads for Retribution, and the converter drops
    those and makes the heliport the FOB's base (dynamic slots under the heliport's own name,
    unlimited fuel and weapons). So choose FOB sites with `ingame.py find <map> LAT LON` first.
    One-pad heliports (hospital roofs, radar posts) are never picked by themselves; a small one
    makes helicopters take turns (`extra_pads: N` adds pads of ours beside it).
  - *Barracks.* A FOB in a DCS barracks gets the map's own buildings as its command post, three
    barracks and two garages: they are the FOB's target buildings (they can be bombed and stay ruins), and
    no compound is placed. No barracks within 700 m: move the FOB to the one `ingame.py check`
    names if it is close enough for the history.
  - *Depots, HQs, radio masts, power, factories.* A placeholder within 1.5 km of a map building
    of its kind becomes that building; `ingame.py check --write` reaches farther (8 km).
  - *Still placed by us*, on ground checked against the map's pads, buildings, roads and woods:
    the two ZELL launchers and the airwing's warehouse (no map has them), and pads or a
    compound where DCS has nothing.
  `IN-GAME` lines in build_report.txt say what each FOB got; the validator warns on a FOB with
  pads of its own beside a DCS heliport. Positions come from pydcs (pads) and from the Lua
  dump run inside DCS (`scenery.py lua` / `import`: Germany, Sinai and Syria are done). A map
  without a dump has its heliports only: ask the user to fly the dump mission once before
  you settle its FOBs.
- **Prepared SAM sites are for SAMs (Magman102 2026-12-28: "figure out why it used the premade sam
  emplacements on syria as fobs or strike targets instead of placing sam sites in them").**
  Ramtha Line had FOB Deraa and FOB Izra on two S-75 rings and bombed two more as "Ammo
  Bunkers", while all nine of its S-75s stood in open fields. Three causes, all fixed: Syria had
  no site data (the tools only knew Sinai's mounds); a ring's six BUNKERHILL shelters, two stores
  and a hut read as an ammo depot and as a small "army base"; and its pads are painted as town, so
  the clear-ground check pushed SAMs away. Now:
  - `scenery.py suggest|bases|find`, `ingame.py` and `layers.py plan` leave those buildings out;
    the builder and the validator WARN on any FOB, target or vehicle group on a site. Fix every
    one of those warnings: move the FOB or drop the target.
  - **The owner's SAM template mission counts too** (`templates/sam/Levant_SAM_Template.miz`;
    Magman102 2026-12-28: "a majority of them are already placed perfectly in the levant sam template
    miz"). `scan` merges it: where its launchers stand on DCS's pads (15 sites) the whole drawn
    layout is used, radars and trucks too; where they stand beside the pads (10 sites, and one
    with its radar 530 m off) the pads win; its 159 SAM sites without pads are extra sites for
    SAMs (`drawn`), not reserved ground.
  - `layers.py plan` and `snap` take a prepared site first, then the template's site for the same
    system, then another of its sites; `check` says how many SAMs stand on each. A SAM in the
    open near a free one is a warning: `sam_emplacements.py snap`.
  - Match the pads to the battery: a ring of six for an S-75 (six launchers), a four for SA-6
    or SA-3; launchers without a pad stand beside the site.
  - Moving a SAM onto a site adds no units. Do not add batteries just to fill sites: the number
    of SAMs comes from the history and the server's unit budget, and an empty site stays empty.
    Where the history has no SAMs in a region, keep its sites free anyway and say so.
- **Density and depth (what makes a campaign fun).** Magman102's favourites (campaigns/_compare/
  comparison.md): "The Falcon Went Over The Mountain" - 10 bases, 217 objectives (22 per
  base), 44% of them more than 15 km from any base, 52 SAM sites in an 83-link advanced
  IADS, 58 armour groups, Scud/coastal sites; "Operation Blackball" - an island war:
  carriers and LHAs on both sides, shipping lanes round the coast, warships, oil platforms,
  18 missile/coastal sites; "Five-Day War" - real setting and layout (but only 2 objectives
  per base). So: whatever the number of bases (any size is fine; never cut real bases to
  hit a number), the ground between them is full. Targets per
  performance level (layers.py TARGETS; perf 0/1/2/3): objectives 60/110/170/220 and
  8/12/18/22 per base; 20/30/40/45 % of objectives more than 15 km from any base;
  medium/long-range SAMs per side 4/7/12/16, EWRs 2/4/6/8, armour 6/12/20/28 for a campaign of
  10/12/14/16 bases, growing with each side's base count (layers.py side_scale). Layers: armour on the roads (next rule), a front
  belt (MR SAMs, SHORAD, AAA 20-40 % of the way from each front base to the enemy), a rear
  layer (LR SAMs and EWRs behind the bases, armour/ammo/missiles at real DCS army bases, power/fuel/HQ at real
  DCS infrastructure), a naval layer wherever there is sea (coastal missile sites, ship
  groups, oil platforms; carriers/LHAs and shipping lanes for island or coastal
  theatres), and with `advanced_iads` every SAM/EWR linked to a power or comms node. Use
  every objective type the history allows (Falcon uses 15). The validator warns on each
  shortfall; a campaign meant to be light (performance 0, a small sandbox) may stay
  below, but say so in the report.
- **Armour, EWR and Scud placement (Magman102: "armour along the supply routes so it melds into
  the frontline when players get there").** Measured in Falcon, Blackball and Scenic Route
  Merged (best-practices.md "Armour, EWR and missile placement"):
  - ARMOUR stands BESIDE THE SUPPLY ROADS - 60 %+ of armour groups within 1 km of a route's
    road (Blackball 96 %, median 200 m; Scenic Merge 90 % within 3 km). Put it on the road
    approaches into every base: the first 5-7 km of road out of each base (front roads: a
    cluster of 2-3 groups stepping out along the road, 1, 2.5 and 4 km from the route end,
    1.2 km apart at least (ideas Doc 2026-12-29: it was 0.8 km side by side; Blackball's median
    is 1.1 km, Falcon's 1.5 km); rear roads: 1-2), plus 2 groups about 30 % along
    each front road. ~80 m off the road (convoys keep the road), `heading:` along the road
    toward the enemy, `max_shift_m: 300` so the clear-ground move keeps it by the road.
    Spread it over every route first (every base exit gets one) before clustering. The
    front line moves along these roads, so the battle reaches the armour where players fly.
    Garrison armour at real DCS army bases on top. Never armour in open country away
    from every road.
  - EWRs: spread 30+ km apart per side (references 37-98 km), off the roads, on the highest
    ground around (the planner reads DCS terrain heights), 15+ km behind the front, one
    per 1-2 SAM sites.
  - MISSILE (Scud) sites: deep - 40+ km behind the front (Falcon 54-106 km), 15-35 km behind
    their base - and OFF the roads (2+ km; references median 6-33 km), 20+ km apart, all
    facing the enemy (`heading:`), with enemy bases inside Scud range (~300 km). A real DCS
    army base when one fits. Per side 1/3/4/6 by performance.
  `layers.py plan` places all three this way; `layers.py check` / the validator warn on armour
  off the roads, bunched or exposed EWRs and missile sites near the front or on a road.
- **Player transit, air balance, IADS sectors (ranking of 81 campaigns, 2026-12-04;
  `campaigns/_compare/ranking_2026-12-04.md`).** The top campaigns put the player's attack
  squadrons within ~100 km of the front. Over 150 km (helicopters 60 km), most of the mission
  is transit: Sinai Skyhawk's A-4s at Ramat David flew 27 min each way. Base blue attack
  squadrons forward, on FOBs or front airfields. Keep the fighter aircraft per side (BARCAP/
  TARCAP/Escort/Sweep/Intercept) within 2:1, or the weaker side's strikes never get through.
  Give each sector its own power and comms node. Have 12 or fewer sites per node, and no
  `iads:` link over 80 km (Sinai's Port Said SAMs were linked to Suez power 140 km away).
  `layers.py check` warns on all of these and lists the dormant rear bases (no squadrons and
  150+ km from every front). Keep them when the history has them, but each one costs routes
  and frame time.
- **Era-aware layers.** `layers.py plan` reads the faction's presets. With no long-range
  SAM (1973 Egypt, Israel), the rear SAM is the faction's medium-range one, with `system:`
  set. With no SHORAD preset it uses AAA. Labels name the system ("EGY SA-2 Kibrit").
  Ships, oil platforms and coastal sites go only on open sea, never in a canal, lake or
  river. Armour and missile targets grow with the base count, but by at most 2x and 1.5x.
  Deep-rear roads (both ends 120+ km from any front) get no armour. Names keep the side
  prefix the spec already uses (IDF/EGY) and drop " Air Base" / " International Airport".
  With `advanced_iads`, each proposed SAM/EWR gets `iads:` links to its side's nearest power
  and comms/command node. The validator knows the service years of units Retribution lists
  without one (Igla 1983, Igla-S 2004, Stinger 1981...): a 1973 faction with Igla gets a
  warning.
- **Routes that double back.** `roads.py` flags `DOUBLES BACK at <base>` when a road first
  runs away from the other end. The base sits on the wrong side of its road (Sinai: Tasa,
  67 km of road for 27 km straight). Add a `via` on the direct road, or move the base onto
  the road it joins.
- **Running dumps in DCS.** `scenery.py lua|types|airfields-lua --miz` and
  `sam_emplacements.py lua --miz` also write `DUMP_<script>.miz` (no units, MISSION START
  -> DO SCRIPT FILE) into Saved Games\DCS\Missions, so the user only flies it and quits after
  the `*_DONE` line. `dump_miz.py THEATER a.lua b.lua` puts several scripts in one mission.
  An agent driving DCS through computer use needs the access prompt approved in the Claude
  desktop app on the PC itself. Over Remote Control it is refused, so ask the user to fly
  the mission instead.

- **Parking.** Check that a field has fixed-wing stands before giving it jets: some are
  helicopter bases in DCS whatever their runway (Germany CW: Celle has 59 slots, 4 for planes),
  and few take heavies (Tu-16/H-6J, KC-135: Mahlwinkel 22, Larz 6, Stendal 4, Parchim and
  Wittstock 0). Count pydcs `ParkingSlot`s with `airplanes=True` that fit the wingspan and length.
- **Level ground under our own pads.** DCS takes a FOB pad only on at most 5 % slope across its 30 m
  and with no road under it. The builder tests that on DCS's own terrain triangles
  (`pad_ground.py`; `PADGROUND` lines in build_report.txt) and WARNS; it never moves a pad (Magman102
  2026-12-28: "only warn, don't move"). You choose the new spot: try places with `pad_ground.py
  MAP LAT LON`, put the good one in `pad_at`, rebuild until the warning is gone. It does not see
  single houses: look at the satellite layer too. Starfighters over Jordan flew with bad pads at
  four FOBs before this test existed; it gives DCS's answer for all 76 spots that log yields at three
  of them (the fourth is on a DCS heliport now).
- **Runways.** Every airfield with a fixed-wing squadron needs a runway that suits it. Read
  length and surface with `runways.py show <map>` (data: `runways.py ourairports` (published
  runway lengths, public domain; filled for every map in data/runways), `runways.py osm`,
  DCS's own `Airbase:getRunways()` via `runways.py lua` + `import`, or `runways.py set` with
  a value from a source you read; manual > DCS > OurAirports > OSM). OSM measures the drawn
  runway, often with overruns (Tel Nof 3,193 m on OSM, 2,402 m published). OurAirports is
  today's airport list too: a WWII or Cold War field can match a later runway (Schonefeld
  shows Berlin Brandenburg's 4,000 m), and a field with no airport within 2 km gets
  nothing. OSM is today's map: closed Cold War bases
  show as remnants or glider strips there, so when OSM disagrees with history or with the
  DCS runway mesh (`runway_45m`... in the table), research it and `set` it. Many German and
  Polish fields are glider or grass strips: helicopters only, or leave them out. Rough
  minimums on a hard surface: heavies (bombers, tankers, AWACS, big transports) 2,400 m;
  MiG-29, Su-27, F-4, F-15, F-16, Tornado and other fast jets 2,000 m; Su-25, MiG-21,
  Su-17, A-10, F-5 1,500 m; trainers, light aircraft, C-130 1,000 m; Harrier/Viggen 800 m;
  helicopters anywhere. The validator FAILS a squadron on a runway too short or not paved
  (warns when the length is unknown), and build_report.txt lists every base's runway.
- **Nothing in towns, woods or water.** Retribution builds each objective's layout (and a
  FOB's compound: barracks, command centre, warehouse) around its spec point, and the
  converter spawns it there. The builder checks every objective's footprint on the DCS
  terrain layers (dcs_surface.py: no town, forest or water, including the F10 map's own
  town fill; the raster charts only where a map has no surface5) and Retribution's landmap, and moves it to the nearest clear ground (`MOVED` lines in
  build_report.txt; `fixed: true` keeps a point, `max_shift_m` limits the move). FOBs are
  not moved (their roads end there). One in a DCS barracks needs no clear ground (its compound
  is the map's buildings); otherwise put the FOB at the town edge on open ground by the road; the builder warns and prints a clear spot (`site_check.py LAT LON --half 160
  --max 2500` finds one, in about a second); take it into the spec and rerun roads.py.
  Never use a town's geocoded centre for a FOB. DCS's own prepared SAM/radar sites
  (revetments and launcher pads, painted as town and road on the terrain) are the
  exception: put SAMs on them (`sam_emplacements.py near|snap`, step 7) and
  the builder keeps any SAM/EWR/AAA within 400 m of one (`ON SITE` in build_report.txt). No clear ground within the limit (a city
  site, a big forest): move the objective in the spec to open ground nearby, still
  nearest its own base. OSM (`--osm`, `campaign.use_osm`) is optional, today's world.
- **Few fronts, far apart (Magman102, 2026-12-28: the front lines look thin "partly because of
  the amount of fronts in close proximity ... create less of them in the first place").**
  Every blue-red route is a front, and each one takes its own share of a base's vehicles
  and of the units the server can carry. Plan 2 or 3 fronts (4 on a map-wide war), their
  middles 30 km or more apart, for a whole army sector each, not one per crossing, pass or
  town. Bases that fought side by side share a front: give ONE pair of them the blue-red
  route and link the others to their own side's base behind or beside it, so they feed that
  front and are next in line when it moves. `validate_campaign.py` warns (`FRONTS`) about
  fronts under 30 km apart; the converter merges them where both sides have such a link
  (`campaign.merge_fronts_km`: another distance, 0 = keep them all, for a war that really
  was several separate fights close together).
- **Front spacing.** Town FOBs stay 20 nm or more from enemy airfields (builder warning;
  `campaign.min_standoff_nm` changes it): pull a town FOB back from the river until it
  holds. Airbases, army bases and heli bases may sit as close to the enemy as they really
  were: airfields are never checked, and a FOB on a real army base, barracks or heliport
  gets `military: true`. Objectives must still be nearest their own base: a real site that
  ends up in the enemy's zone is dropped or moved.
- **Era SAMs only.** Long-range SAMs only where that system was deployed at that date
  (no S-300 in a 1989 Poland or GDR; the Pact there had SA-2, SA-3, SA-4/6, SA-8);
  take a system out of the faction's preset_groups too, or Retribution buys it later.
  Go by when that country had it, not when the system first served anywhere: the GDR's
  NVA got the S-125 in December 1971, ten years after the Soviets; NATO had the basic Hawk
  until the Improved Hawk of the mid-1970s; the SA-6 Kub only reached Soviet troops in 1970.
  Name every stand-in in the description (S-75 for the SA-4 Krug, which DCS lacks; the
  Hawk model for the basic Hawk; Hawk for Nike Hercules).
- **SAM layers and spacing by doctrine (Magman102, 2026-12-18: "check the sam spacing for both
  sides and how close they are to real doctrine spacing and layers").** Put each side's air
  defence in the layers its doctrine used at that date, by depth behind the front (the
  middle of the front roads), not one SAM ring per base (best-practices.md "Air defence
  layers by doctrine" has the sources):
  - Soviet and Warsaw Pact: regiment SHORAD and guns (ZSU-23-4, SA-9/13, S-60) 0-5 km behind
    the front; the division SAM regiment (SA-6, later SA-8, SA-11) 5-15 km back, two batteries
    forward and one or two covering the gaps about 10 km further back; the army SAM brigade
    (SA-4, later SA-11/12; S-75 stands in where DCS has none) 10-30 km back; the national
    PVO layer (S-75, S-125, S-200, S-300) as rings round the capital, industry and air bases,
    battalions 15-25 km apart, on the real sites where known.
  - NATO in Central Europe: division SHORAD (Chaparral, Vulcan, later Roland, Gepard, Rapier)
    with the forward brigades and at strips and FOBs, 0-10 km; the corps Hawk battalions in a
    forward belt 10-30 km behind the front, batteries 15-25 km apart with overlapping rings and
    no gaps; a long-range layer 15-20 km behind the Hawk belt over the air bases and cities
    (Nike Hercules, later Patriot; Hawk stands in where DCS has none).
  - Spacing: a side's medium/long-range SAMs at least 12 km apart (rings overlap, never two in
    one footprint) and at most about their range apart inside a layer; none within 10 km of
    the front (the enemy's gun range, and its ring would reach over the enemy's bases and hit
    flights taking off). Only SHORAD and guns go closer. Spread the forward layer across the
    whole front, flanks included, before doubling up behind a base.
  `layers.py check` warns on stacked or too-forward SAMs and `plan` keeps to both; the
  converter's SAM-template move keeps the same spacing and depth. Check the converted
  positions too (the template move can shift a SAM up to 15 km).
- **Best module.** Every squadron flies the highest-quality DCS version of its aircraft
  that the catalog has and that fits the era and nation, never the old AI-only/FC type:
  any F-4 squadron is the Heatblur `F-4E-45MC Phantom II`, the F-14A is a Heatblur block,
  `MIG-29-FULCRUM` for the MiG-29A, `MiG-21bis Fishbed-N`, `F-5E Tiger II`, `Mi-24P Hind-F`,
  Mirage F1 and AJS-37 as they are. The table is `best_module.py` (add a row when a module
  ships). The builder swaps squadrons and adds the module to custom factions itself and
  lists each swap (`MODULE` lines in build_report.txt); put it in the faction json too,
  and list the swaps in the report. Where no full-fidelity version fits the year (F-16A
  before the 1991 F-16CM, A-10A before the A-10C) the type stays: say so.

- One bad unit name = Retribution drops the WHOLE faction silently. Catalog names only;
  the validator must pass.
- SAM/EWR/ship/missile/coastal placeholders live in CJTF Red, factories in CJTF Blue,
  routes in CJTF Blue - the builder handles it. **Ownership = nearest control point**: put
  each objective nearer its own base than any enemy one.
- Route waypoints ON roads: the converter's convoys drive On Road from waypoint to
  waypoint. Never hand-place them; never start a convoy spawn exactly on the route end
  (Retribution divides by that distance).
- Motorpools more than 3.3 km from their base. Ships and lanes on water. Fixed-wing
  squadrons never at FOBs; carrier squadrons carrier-capable.
- No squadrons at `off_map` spawns: Retribution air-starts them, the converter cannot,
  so they never fly (and AEW&C/tankers there took support slots). Units based off the
  map go to the nearest big rear airfield on it (the example's Tu-22M3s are at Mozdok).
- Each side needs at least one factory (or it can never buy ground units), and a route to
  its front. A front is a route between a blue and a red base.
- Stock DCS units by default; mod units only if the user has the mod, with `requirements`.
  Preset groups too: `catalog.py groups` marks mod groups (`MOD:highdigitsams
  switch:high_digit_sams` for the SA-17, S-300s, HQ-2, KS-19_HDS); `groups --stock` hides them.
  The SA-11 is the stock Buk.
- **Mod switches.** Retribution strips mod aircraft and units from every faction unless the
  campaign's `settings` turn on that mod's switch (`ModSettings`: `a4_skyhawk`, `hercules`,
  `uh_60l`, `mirage_3`, `f104_starfighter`, ...): A-4E-C squadrons silently turn into another
  type, with no log line. Put the switch in `campaign.settings` (e.g. `a4_skyhawk: true`); the
  validator names any switch a faction needs, and the converter log says `Campaign switches on mods`.
- Never fill a role with an aircraft the nation did not have; say what is missing instead
  and offer an alternative-history variant as a separate faction.
- No units of the paid WWII Assets Pack (the owner does not have it; DCS drops them or shows
  another unit): `converter/wwii_pack.py` lists them and the validator refuses them.
- Don't edit Retribution's or the converter's source or stock files to make a campaign
  load; fix the campaign. Don't touch the owner's existing campaigns or factions without
  asking.
