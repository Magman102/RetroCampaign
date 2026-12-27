# Retribution and converter rules a campaign must obey

Checked against the converter's vendored source (`dcs-retribution-dev`, campaign format
10.9) on 2026-11-29. When in doubt, read the source, not the wiki:
`game/campaignloader/mizcampaignloader.py`, `campaign.py`, `campaignairwingconfig.py`,
`game/factions/faction.py`, `game/version.py`.

## How the .miz is read

- Only two countries matter: **Combined Joint Task Forces Blue** and **Combined Joint Task
  Forces Red**. Anything else in the miz is ignored.
- An airfield is a control point only if its warehouse coalition is BLUE or RED, or it is
  NEUTRAL **with dynamic spawn on**. pydcs defaults every airfield to "unlimited aircraft",
  which Retribution reads as **"captured when inverted"**: the builder sets it explicitly.
- Read only from **CJTF Red**: LORAD/MERAD/SHORAD/EWR placeholders, Scud (missile), Silkworm
  (coastal), Arleigh Burke (ship), oil platform, neutral FOB (KrAZ-6322).
- Read only from **CJTF Blue**: factories (Workshop A), supply routes (M113), shipping
  lanes (Handy Wind), convoy spawns (Scout HMMWV).
- Read from either: AAA, armour (M1A2), ammo depot, motorpool (Garage A), strike (Tech
  combine), IADS buildings, FARP pads, ground spawns, FOBs, carriers, LHAs, off-map.
- **Ownership of every objective = the nearest control point** (carriers/LHAs only count for
  ships; off-map never), unless red trigger-zone influence zones say otherwise. The
  placeholder's country never decides it. Place each objective clearly nearer its own base
  than any enemy base; the builder's report shows every assignment.
- Supply route: first waypoint near the origin CP, last near the destination. Shipping lane
  the same, with every point on water. A route between enemy CPs is a front line.
- CTLD / air-assault zones: trigger zones whose name contains `"<CP name> CTLD"`.
- Heading 0 on a SAM/EWR/armour/missile/coastal placeholder = auto-face the conflict.

## Ground-object rules found by running the converter

- A motorpool within ~3000 m of its control point is an ERROR (its parked reserves block
  capture). The builder warns under 3300 m.
- Retribution logs and drops: squadrons at unknown bases, aircraft not in the faction
  (replaced by any type able to fly the primary task), `ground_forces` presets the
  owning faction lacks (ignored), carriers when the faction has no carrier (absent).

## Factions

```json
{
  "country": "Georgia",                 // a DCS country name (catalog.py countries)
  "name": "Georgia (Aug 2008)",         // unique; what --blue/--red and the menus show
  "authors": "...", "description": "<p>HTML: era, sources, stand-ins used</p>",
  "locales": ["ka_GE"],                  // pilot-name generator (Faker locale), optional
  "aircrafts": [...], "awacs": [...], "tankers": [...],
  "frontline_units": [...], "artillery_units": [...], "logistics_units": [...],
  "infantry_units": [...], "air_defense_units": [...], "missiles": [...],
  "preset_groups": ["SA-11", ...],       // SAM/navy/coastal groups (catalog.py groups)
  "naval_units": [...],                  // carriers go here too
  "carrier_names": [...], "helicopter_carrier_names": [...],
  "requirements": {},                    // {"Mod name": "url"} when any unit needs a mod
  "has_jtac": true, "jtac_unit": "MQ-9 Reaper",
  "doctrine": "modern",                  // modern | coldwar | ww2
  "building_set": "default",             // default | ww2free | ww2ally | ww2germany
  "unrestricted_satnav": false,
  "weapons_introduction_year_overrides": {"AGM-88C": 1993},   // per-nation weapon dates
  "liveries_overrides": {"Su-25 Frogfoot": ["livery folder name"]}
}
```

- **One unknown name and Retribution drops the whole faction** (an in-line campaign
  faction silently becomes "USA 2005" / "Russia 1990"). Take every name from `catalog.py`;
  `validate_campaign.py` checks each one.
- A mod unit (catalog "mod" column) needs its mod in `requirements`, and every player needs
  the mod. Default to stock DCS units.
- A mod unit also needs Retribution's mod switch in the campaign `settings` (`ModSettings` in
  `game/theater/start_generator.py`; `Faction.apply_mod_settings` removes the unit otherwise):
  `a4_skyhawk: true` for the A-4E-C. Without it the faction loses the type and its squadrons
  silently become another aircraft (validate_campaign.py reports it as an error).
- **Preset groups need mods too.** `apply_mod_settings` also drops preset groups: SA-17,
  S-300PS/V/PMU, HQ-2, KS-19_HDS and the 5V23/5V27 SA-2/3 variants need `high_digit_sams`
  (the SA-17 launcher is a High Digit SAMs unit, not stock DCS); the Swedish, UK, US, Russian,
  Chinese and Iron Dome packs drop theirs. `catalog.py groups` has a "mod" column. A
  `ground_forces` entry (the spec's `system:`) works only if the group survives those
  switches, is in the faction's preset_groups and does the site's first task
  (`start_generator.get_unit_group_for_task`): long-range site LORAD, medium MERAD, short
  SHORAD, AAA AAA, armour BASE_DEFENSE. Otherwise the converter log says `Override in
  ground_forces failed` and the site gets a random group of that task (Steel Crescent 2024's
  five SA-17 sites all came out as SA-2s). EWR, missile, coastal and ship sites never read
  ground_forces. validate_campaign.py reports each case, and any mod unit that reaches the
  game in a faction with no `requirements`.
- Front-line ground war needs `frontline_units`, `artillery_units`, `logistics_units` and
  `infantry_units`. SAM sites need LORAD/MERAD preset groups (SHORAD/AAA/EWR also come
  from `air_defense_units`); missing types are downgraded, never upgraded.
- The RetroCampaign commander picks its doctrine from the faction (country, era, order of
  battle): the converter prints which; `--blue-personality` / `--red-personality` override.

## Weapons and dates

- `settings: {restrict_weapons_by_date: true}` makes Retribution's loadouts skip weapons
  introduced after the campaign date (years in `resources/weapons/**.yaml`,
  `catalog.py weapons`).
  The converter (from commit cb6f9a1) applies it to every exported loadout through
  Retribution's `degrade_for_date`: set it on every historical campaign, or a 1989 F-15C flies
  with AIM-120C and a 1989 F-16 with JDAMs and AIM-9X. Check the result with the conversion
  log line "Loadouts restricted to <date> ... N aircraft types changed", and look at what
  survives: some tasks can end nearly empty (an AV-8B NA keeps only Sidearms).
- Stand-in weapons: when DCS only has a later variant of a weapon the nation really had (the
  AH-64A's Hellfire is the AGM-114K, dated 1993), list the weapon group in the faction's
  `weapons_introduction_year_overrides` with the real year, e.g. `{"AGM-114K * 4": 1984,
  "AGM-114K * 2": 1984, "AGM-114K * 1": 1984}`; otherwise the aircraft loses it or falls back to
  a worse weapon (the AH-1W falls back to the TOW, which is right for the AH-1S).
- A nation that got a weapon later than its introduction year (export customers): put it in
  the faction's `weapons_introduction_year_overrides` with the year THAT nation got it.
- Retribution chooses payloads from `resources/customized_payloads` and the DCS install;
  the converter's `payload_overrides.py` adjusts some. Custom loadouts are out of scope for
  the campaign files.

## Converter specifics (RetroCampaign)

- Input: the campaign yaml path (`--campaign <path>`); the menu in `convert.bat` lists only
  `dcs-retribution-dev\resources\campaigns` (the builder's `--install` copies there).
- Factions: the converter's Retribution sees `dcs-retribution-dev\resources\factions` and
  `.cache\retribution\Retribution\Factions` (NOT the owner's Saved Games). In-line factions
  avoid the question.
- Campaigns with no route between bases get straight links added; FOBs without pads get
  pads. Better to define both in the spec.
- Every conversion is a new world: an older save of that campaign is refused.
- A healthy run prints `CONVERTER OK` from the validator and writes
  `out\<id>\RetroCampaign_<name>.miz`.
- `CONVERTER OK` does not run the mission logic. For a new campaign also run the runtime
  stubs on its data: `.venv\Scripts\python.exe runtime\tests\run_tests.py
  out\<id>\RetroCampaign_Data.lua -k doctrine` (found: a text duration in `settings`
  passed the converter and broke blue's planning).
- Commander doctrine: `campaign.personality` in the spec becomes the yaml's
  `retrocampaign_personality`; the converter uses it for sides left on `auto`.
- Runtime settings for one campaign: `campaign.runtime` becomes `retrocampaign_runtime`;
  the converter writes it into the data and the mission merges it over rc_config.lua.

## Known noise (not campaign problems)

- `pydcs: Failed to parse Lua code in ...\F-100D.lua` — an installed module's payload file.
- `Unable to load faction : resources\factions\modern_nato_stock.json` — that stock file is
  currently not JSON (it holds a text paragraph); the owner should restore it.
- `Incompatible loadout for Mi-8MT skipped`, shapely pickle warnings.
