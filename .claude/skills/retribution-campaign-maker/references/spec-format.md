# Campaign spec format (input to build_campaign.py)

One YAML file describes the whole campaign. `build_campaign.py` turns it into the `.miz`
template and the Retribution `.yaml`. Working example:
`examples/five_day_war_2008/five_day_war_2008.spec.yaml`.

Positions, everywhere a position is asked for, are one of:

```yaml
at: [42.228, 43.968]                 # [lat, lon], decimal degrees (WGS84)
at: {lat: 42.228, lon: 43.968}
at: {near: Gori, bearing: 250, km: 3.6}   # from a base/FOB already in the spec
```

`near:` only sees bases and FOBs, which the builder places first, so objectives and routes
can use it.

## campaign

```yaml
campaign:
  id: five_day_war_2008          # file stem; lower case letters, digits, _
  name: "Caucasus - Five-Day War (August 2008)"   # shown in the wizard; "<Map> - <Title>" by convention
  theater: Caucasus              # Afghanistan, Caucasus, Falklands, GermanyCW, Iraq, Kola,
                                 # MarianaIslands, Nevada, Normandy, Persian Gulf, Sinai, Syria, The Channel
  authors: ...
  start: 2008-08-08 11:00:00     # date, or date + time of turn 1 (local map time). Default ~11:00 and a
                                 # summer date for mild weather (see SKILL.md, Start time and weather)
  performance: 1                 # 0 light .. 3 huge
  budget: {blue: 1200, red: 2600}      # starting money (Retribution default 2000)
  ingame: true                   # default: DCS's own heliports, barracks and buildings before ours
                                 # (scripts/ingame.py); false places everything ourselves
  airfield_targets: auto         # default: a few airfields per side (~1 in 4) get ONE target of their
                                 # own DCS fuel/ammo/hangar/building objects (scenery.py airfield):
                                 # quiet airfields (< 3 objectives within 5 km), 40 km apart.
                                 # all = every role at every airfield (clumps targets); false = none;
                                 # or {max_per_side: 2, per_airfield: 1, spread_km: 40, busy: 3,
                                 #     roles: [fuel, ammo, buildings, hangars], max_buildings: 8}
  income: {blue: 1.0, red: 1.3}        # income multipliers
  advanced_iads: false           # true only with command/comms/power objectives placed
  settings: {restrict_weapons_by_date: true}   # any Retribution Settings field (catalog.py settings)
                                 # never a duration as text ("1:00:00"): it stays a string and
                                 # the RetroCampaign planner fails on it; leave durations out.
                                 # Mod aircraft/units need their Retribution mod switch here
                                 # (a4_skyhawk: true for the A-4E-C, hercules, uh_60l, mirage_3, ...)
                                 # or Retribution strips them from the faction
  personality: {red: air_offensive}    # optional RetroCampaign commander doctrine per side:
                                 # airland, deep_battle, preemptive, umbrella, fires,
                                 # air_offensive (SEAD + big escorted bomber raids), retribution;
                                 # written as retrocampaign_personality, --*-personality wins
  payloads:                      # optional per-campaign loadouts (converter only; written as
    M-2000C:                     # retrocampaign_payloads). Key: DCS type id (or Retribution
      BARCAP: Fox                # aircraft name) -> task -> an EXISTING payload name, from
      TARCAP: Fox                # Retribution's customized_payloads or the DCS install's
      CAS: "Fox / 4xMk-82 / Magic"   # UnitPayloads (<DCS>\CoreMods\aircraft\<type>\UnitPayloads).
                                 # Wins over the converter's payload_overrides.py for this
                                 # campaign only; the date rule still runs after it. A name not
                                 # found is a converter warning and the normal loadout stays.
                                 # Tasks: BARCAP, TARCAP, ESCORT, SWEEP, INTERCEPTION, CAS, BAI,
                                 # STRIKE, SEAD, DEAD, OCA/Runway, ... (any FlightType name).
                                 # Use it for period fits (guns-only stand-ins) the date rule
                                 # cannot make because the payload's CLSIDs have no weapon date.
    F-4E-45MC:                   # Or the loadout itself, {pylon number: weapon CLSID}, when no
      CAS: {1: "{SUU_23_POD_Wing}", 3: "{HB_F4E_MK-82_Snakeye_3x}", 7: "{HB_F4E_MK-82_Snakeye_6x}"}
                                 # payload has the fit (CLSIDs: pydcs weapons_data, or a payload
                                 # .lua that carries the rack). A pylon the aircraft lacks or an
                                 # unknown CLSID is a converter warning and the normal loadout stays.
  runtime:                       # optional RetroCampaign runtime settings for this campaign
    gci: {loneGuard: {enabled: true}}   # only (written as retrocampaign_runtime): rc_config.lua
                                 # sections merged over its defaults in the mission; the
                                 # server's RetroCampaignConfig still wins. Use it only for
                                 # what this one campaign needs different from every other.
  style: ace_combat              # optional converter play style (written as retrocampaign_style;
                                 # Retribution ignores it). ace_combat: the converter forces DCS's
                                 # "Unlimited weapons" on (player aircraft only, dynamic slots too;
                                 # AI keeps normal loadouts), adds an Ace Combat MSL / SP / RKT
                                 # counter every 5 minutes, loadout presets and AMMO LOW reminders
                                 # (runtime/acecombat/rc_acecombat.lua; no hit calls, the gun is
                                 # not counted, nothing is ever removed from a jet) and writes the `story:` below into the
                                 # briefing. For fiction campaigns.
  ace_combat:                    # optional, with style: ace_combat (retrocampaign_ace_combat)
    loadouts:                    # F10 > Ace Combat > Loadout presets (omit: 4 built in). Magazine =
    - {name: Standard, msl_per_missile: 8, sp_per_store: 4, rkt_per_rocket: 2, min_msl: 24}
    - {name: Missile Carrier, msl_per_missile: 12, sp_per_store: 2, min_msl: 48}
                                 # missiles/stores/rockets on the jet x the multiplier
    default_loadout: Standard    # name or 1-based number
    rearm: land                  # land = refill after landing at an own base; never
    counter_every_seconds: 300   # the MSL / SP / RKT counter this often, when it changed (F10 >
                                 # Ace Combat > Messages switches it and resupply messages off;
                                 # AMMO LOW always shows)
    low_reminder_seconds: 300    # AMMO LOW at once, then this often until resupplied
    ai_ammo: true                # AI aircraft keep their real loadout and go home when out
                                 # (the DCS option reaches AI too); false = AI unlimited
    ai_only: false               # true = only the AI part (AI flights go home when out of weapons):
                                 # limited weapons, nothing for players, the keys above unused
    gun_rate: 50                 # AI gun rounds per second of trigger time
                                 # (references/ace-combat.md: the whole addon)
  min_standoff_nm: 20           # optional: how far a TOWN FOB must stay from enemy airfields
                                 # (builder warning; default 20). Airfields and `military: true`
                                 # FOBs are never checked
  merge_fronts_km: 30           # optional: the converter makes one front of two closer than this
                                 # (default 30; 0 = keep every front; written as
                                 # retrocampaign_merge_fronts_km)
  use_osm: false                 # optional: also check objective/FOB/FARP placement against
                                 # OpenStreetMap (Overpass, today's world). Default: the DCS map's
                                 # own raster charts + Retribution's landmap only (offline);
                                 # build_campaign.py --osm does the same for one build
  sources: [url or citation, ...]      # written as comments at the top of the yaml
  description: >-                # HTML for the wizard: situation, sides, fronts, sources
    <p>...</p>
```

## story (optional, top level)

A story briefing for the converter (written as `retrocampaign_story`; Retribution ignores
it). Used with `campaign.style: ace_combat`: the prologue opens the mission description for
both sides, and each side's text opens its own task page (so blue and red can tell different
versions of the same war), above the converter's comms list.

```yaml
story:
  title: ACE COMBAT - SHATTERED COAST
  prologue: |
    STRANGEREAL, 2021. ...
  blue: |
    Blue's briefing, blue's version of events ...
  red: |
    Red's briefing, red's version ...
```

## factions

```yaml
factions:
  blue: factions/georgia_aug_2008.json   # a json next to the spec: written IN-LINE into the yaml
  red: "Russia 2010"                     # or the name of a faction Retribution already has
```

In-line factions make the campaign self-contained: the converter and the Retribution app
register them from the campaign itself. The json is also copied to `factions/` in the output
(and installed into both Factions folders with `--install`). Faction file format:
`references/retribution-rules.md` section "Factions".

## airfields

```yaml
airfields:
  - airport: Kutaisi        # exact pydcs name or id (catalog.py airports <theater>)
    side: blue              # blue | red | neutral (neutral = capturable by both)
    invert: false           # true = this base goes to the player when the campaign is inverted
    ctld: true              # optional: a 250 m CTLD/air-assault landing zone 0.8 km NE
    targets: [fuel]         # optional: this airfield always gets these own-building targets
                            # (fuel ammo hangars buildings navaids); false = never any here
    squadrons: [ ... ]      # see below
```

Before putting a fixed-wing squadron on a field, check its runway (`runways.py show`; SKILL.md
"Runways"): the validator fails a squadron on a runway too short or not paved.

Only the airfields listed become control points; every other airfield on the map is left
out of the campaign.

## fobs

```yaml
fobs:
  - name: Tskhinvali        # unique; this is the FOB's name everywhere (routes, squadrons, near:)
    side: red               # blue | red | neutral
    at: [42.228, 43.968]
    pads: 6                 # single helipads, the owner's FARP: two facing rows of three,
                            # centred 300 m out along pad_bearing (default 90); 1-6, default 6.
                            # Point pad_bearing at open ground (not the town centre, a river or
                            # woods); the converter rebuilds all six there, keeps them out of
                            # its landmap's towns, forests and water. The mission only REPORTS
                            # pads on a building, slope or road (dcs.log), it never moves them
    pad_at: [42.23, 43.97]  # optional: FARP centre yourself (default: open ground found on the
                            # DCS charts, 250 m - 2 km out, nearest first). The builder warns
                            # when DCS would refuse the ground (over 5 % slope, a road) and leaves
                            # the pads there: test a spot with pad_ground.py MAP LAT LON
    heliport: auto          # default: a DCS heliport within 1.5 km (2+ pads) IS the FOB's pads, and
                            # `pads`/`pad_at` are not used; a name ("H FRG 04", any size) picks
                            # one; none = our own pads
    buildings: auto         # default: in a DCS barracks (within 700 m) the map's own buildings are
                            # the FOB's command post, barracks and garages; none = place ours
    extra_pads: 0           # on a small heliport: this many pads of ours beside it (0-6)
    military: true          # optional: the FOB is on a real army base, barracks or heliport, so the
                            # 20 nm standoff from enemy airfields (town FOBs only) does not apply
    invisible: false        # true = no FOB statics (Truck M939 placeholder)
    ctld: true              # or a list of {at:, radius_m:} landing zones
    invert: false
    squadrons: [ ... ]      # helicopters only
```

## carriers, lhas, off_map

```yaml
carriers:
  - {name: "Blue CV", side: blue, at: [..], heading: 0, squadrons: [...]}   # needs a carrier in naval_units
lhas:
  - {name: "Blue LHA", side: blue, at: [..], squadrons: [...]}              # needs a helicopter carrier
off_map:
  - {name: Shaykovka, side: red, at: [45.40, 42.30]}      # Retribution spawns aircraft in the air here;
                                                          # the converter cannot: give it no squadrons (builder warns)
carrier_names:              # optional yaml `carriers:` override, keyed by carrier group name
  Blue CV: {preferred_name: CVN-71 Theodore Roosevelt, preferred_type: CVN_71}
```

Put carriers in open, deep water, away from coasts; the converter runs racetracks around them.

## squadrons (under any base)

```yaml
squadrons:
  - primary: CAS                     # catalog.py tasks; never Intercept
    secondary: air-to-ground         # any | air-to-air | air-to-ground | [list of tasks]
    aircraft: [Su-25 Frogfoot]       # names from the base owner's faction, first that fits wins;
                                     # the best DCS module of the type (best_module.py), which the
                                     # builder swaps in anyway and reports
    size: 10                         # max pilots/aircraft (default 12)
    name: "368th Assault Aviation Regiment"   # optional real unit name
    nickname: ...                    # optional
```

## objectives

```yaml
objectives:
  - type: merad             # see the table
    name: "GEO Buk-M1 Kareli"   # unique group name, shown in Retribution and the F10 map
    side: blue              # who it is meant for: the builder WARNS if the nearest base is not that side
    at: [41.985, 43.905]
    heading: 0              # 0 = Retribution turns it toward the conflict
    system: SA-11           # optional: preset group to force (written to ground_forces); must be
                            # in that side's faction preset_groups, a stock group (catalog.py
                            # groups --stock: SA-17, S-300s... need High Digit SAMs) and do the
                            # objective's task (lorad -> LORAD, merad -> MERAD, shorad -> SHORAD,
                            # aaa -> AAA, armor -> BASE_DEFENSE). Otherwise Retribution logs
                            # "Override in ground_forces failed" and puts a random group there.
                            # Ignored on ewr, missile, coastal and ship (always random)
    fixed: true             # optional: never move it (default: the builder moves it to the nearest
                            # ground clear of chart towns, woods and water; MOVED lines). On an
                            # air-defence site it also stays off the converter's SAM-template
                            # move (written as retrocampaign_fixed_sites): a historical belt
    max_shift_m: 1500       # optional: how far that move may go (default 1500)
```

The builder checks each objective's footprint (its layout's spread: 50-220 m by type) on
the DCS map's own raster charts (`dcs_landclass.py`) and Retribution's landmap, and moves
it to the nearest clear spot. The charts are generalised aeronautical charts: towns as
outlines, big woods, lakes and rivers; no single buildings, villages, parks or tree rows.
A `type: scenery` objective's `max_shift_m` applies to its placeholder fallback only.

| type | becomes | placeholder | notes |
|---|---|---|---|
| `lorad` / `lorad_west` | long-range SAM site | S-300PS TEL / Patriot LN | `_west` only changes what the editor shows |
| `merad` / `merad_west` | medium-range SAM | SA-3 LN / Hawk LN | |
| `shorad` / `shorad_west` | short-range SAM | Tunguska / Avenger | |
| `aaa` | AAA site | ZSU-23-4 | |
| `ewr` | early-warning radar | 1L13 | |
| `armor` | static armour group (base defence) | M1A2 | |
| `missile` | SRBM site (Scud etc.) | Scud-B | needs `missiles` in the faction |
| `coastal` | anti-ship missile site | Silkworm | needs a Coastal preset group |
| `ship` | naval group | Arleigh Burke | on water; needs `naval_units` |
| `factory` | ground-unit factory, $10M/turn | Workshop A | each side needs one |
| `ammo` | ammunition depot (+front capacity) | Ammunition depot | |
| `motorpool` | reserve vehicle park | Garage A | MORE than 3.3 km from its base |
| `strike` | income building target | Tech combine | |
| `oil` | offshore platform, 10 income | Oil platform | on water |
| `command` / `comms` / `power` | IADS buildings | Command Center / Comms tower / Generator | IADS targets; with `advanced_iads` they feed the network |

### Map buildings (`type: scenery`)

A real DCS map building (or a few) as the target instead of a placeholder static.
Retribution makes it a strike target from trigger zones (a blue zone with the category,
a white zone on each building); the converter destroys the building itself when the
target dies.

```yaml
  - type: scenery
    category: power         # power fuel factory ware ammo comms commandcenter oil derrick
                            # farp fob allycamp village ww2bunker (a scenery factory also
                            # counts as the side's factory), or bridge: a DCS bridge (its spans
                            # and ends), written as Retribution's `ware`; the converter cuts
                            # every road over it while it is down and rebuilds it with the road
    categories: [fuel, factory]  # optional: one compound, one target - the buildings of every
                            # category listed (a refinery's tanks AND its sheds); `category:`
                            # names it. layers.py plan and scenery.compounds() write it
    name: "Kraftwerk Vockerode"
    side: red
    at: [51.842, 12.350]    # [lat, lon] (or near:) the middle of the site
    radius_m: 500           # buildings: auto looks this far (default 500)
    buildings: auto         # default: from scenery.py's DCS dump, of that category, nearest
                            # first; or a list [[lat, lon], ...] / [{lat, lon, id}, ...]
    max_buildings: 6        # default 6
    types: [POWER_STATION]  # optional: regexes on DCS type names instead of the category
    fallback: power         # placeholder objective type used while the map has no building
                            # dump yet (default per category: power->power, fuel/ware/oil->strike,
                            # factory->factory, ammo->ammo, comms->comms, commandcenter->command;
                            # none = leave it out). Rebuild after `scenery.py import` and the
                            # real buildings replace the placeholder.
```

`scenery.py find <map> LAT LON --category power` lists candidates; `scenery.py pick SPEC`
shows what each objective gets. Ownership is the nearest base, as for every objective.

Where strike targets go (targets.py; `layers.py check` and the validator report each rule):
3 km between one side's strike targets, 1.5 km between a strike target and anything but its
own air defence, nothing but the base's own AAA / SHORAD within 3 km of a base, each target
5 km nearer its own base than any enemy base, depth bands behind the front by target set
(tactical 10-40 km, operational 30-100 km, strategic where the real ones stand), AAA or
SHORAD within 1-3 km of operational and strategic targets, 2+ buildings a target except
power and comms nodes.

Placeholder buildings (`power`, `comms`, `ammo`, `command`, `factory`, `strike`) within 1.5 km
of a map building of their kind are built as such a scenery target without being asked
(`IN-GAME` lines); `fixed: true` or `ingame: false` on the objective keeps the placeholder.

Some airfields get their own scenery targets without a spec line (`campaign.airfield_targets`,
selective by default): the builder names them "<Airfield> Fuel / Ammo / Hangars / Buildings /
Nav Aids". A building
serves one target only (spec objectives first), and the white zones are named like the
mission editor's assigned-scenery zones (`<type lower case>[-n]`, properties ROLE, VALUE,
OBJECT ID, NAME).

Armour, EWR and missile objectives follow SKILL.md "Armour, EWR and Scud placement": armour
beside a route road (`heading:` along it, `max_shift_m: 300`), EWRs spread out on high ground,
missile sites deep and off the roads facing the enemy. `layers.py plan` writes such lines.

`iads: [CommsGroupName, PowerGroupName]` on a SAM/EWR/command objective writes an
`iads_config` entry (only used when `advanced_iads: true`).

## routes and shipping lanes

```yaml
routes:
  - [Tbilisi-Lochini, Vaziani]                          # roads.py finds the road
  - {from: Gori, to: Tskhinvali, via: [[42.19, 43.99]]}  # hint: must pass here (ON the road)
  - {from: A, to: B, road: false}                       # keep it straight (no road exists)
shipping_lanes:
  - {from: Sochi-Adler, to: Ochamchire, via: [[43.42, 39.90], [43.15, 40.30], [42.70, 41.40]]}
```

A route between a blue and a red base is a front line. Routes are also the road network
for convoys, which drive "On Road" from waypoint to waypoint, so every waypoint must be on
the right road. Never write the waypoints yourself: run `roads.py`, which writes
`<id>.roads.json` (route ends 3.5 km out on the road, road waypoints, convoy spawns, gaps
across lines closed on today's map); the builder uses it, and warns about any route not
yet routed. `via` is only a hint for where the road must go (a bridge, a pass, one of two
valleys), placed ON that road; a hint off the road forces a detour. Shipping lanes are the
`via` points only: first point at sea off the `from` port, last off the `to` port, all on
water.

roads.py, the builder (ROADCHK / OFF-ROAD lines) and the validator (one warning) check every
route point against the DCS charts' roads: points with no chart road within 150 m outside
towns are listed. The charts draw main and secondary roads only, generalised by up to
~150-300 m, so check listed points in the mission editor; `roads.py --snap-charts` moves the
points 40-150 m off a chart road onto it (the result is stored as `chart_check` per route).
