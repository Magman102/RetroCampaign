# Researching a real-world campaign

The aim is a campaign a historian would recognise: the right date and hour, the real bases
and places, the units that were there, the aircraft, SAMs, tanks and ships they had then,
and their real weapons. Research before writing anything; cite what you used.

## 1. Pick the event and the moment

- Fix one moment: the day (and hour) turn 1 starts. A war's opening night, a specific
  operation, or a well-documented exercise. Write it in the description.
- Check the DCS map covers it (`catalog.py airports <map>`; map edges cut many theatres).
  Fit by map: Caucasus (Georgia 2008, Chechnya, Abkhazia 1992-93, hypothetical NATO-Russia),
  Syria (1973 Yom Kippur north, 1982 Bekaa, Syrian civil war 2015-18, Op. Inherent
  Resolve), Persian Gulf (1987-88 Tanker War / Praying Mantis, Iran-Iraq, Desert Storm
  south), Iraq (1991 Desert Storm, 2003 OIF), Sinai (1967, 1973), Afghanistan (Soviet war,
  2001 OEF), Kola (Cold War NATO North flank), GermanyCW (Cold War Fulda Gap), Falklands
  (1982), Normandy / The Channel (1944), Mariana Islands (1944, modern Pacific), Nevada
  (Red Flag exercises).
- If the real event cannot be played as a two-sided Retribution campaign (one side had no
  air force, front too small), say so and propose the closest playable framing (e.g. a
  plausible escalation), labelled as such in the description.

## 2. Order of battle per side

Search (WebSearch, extended for niche OOBs) and read sources. Good kinds of source:
Wikipedia "Order of battle of ..." pages and their references, CAST / Moscow Defence Brief,
IISS Military Balance for the year, Air Combat Information Group (acig.info), Scramble
(scramble.nl) for squadrons and bases, Oryx for equipment and losses (2014+), official
histories (USAF/USN/RAF/IDF), Jane's summaries, Tom Cooper's books.

Collect, per side:
- **Air units**: unit name, aircraft type and variant, home base, approximate strength.
  Map each to a squadron (`name:` = the real unit) at its real airfield; units based off
  the map go to the rear airfield on the map nearest their real base (bombers, AEW&C and
  tankers included). Not to an `off_map` spawn: the converter's runtime cannot fly
  squadrons there (no air start), so they would sit out the whole converted campaign.
- **Air defence**: system and site (named place). Map to lorad/merad/shorad/aaa/ewr and
  `system:` preset.
- **Ground forces**: formations (brigade/division), their equipment, where they stood or
  moved from. These become FOBs, armour groups, motorpools and the faction's front-line
  and artillery lists.
- **Navy**: ships present and where. `ship` objectives, `naval_units`, carriers.
- **Infrastructure**: real HQs, depots, factories, ports, refineries, power plants,
  bridges, radars that were struck or mattered. Use real coordinates.
- **Who held what**: which towns and airfields each side controlled at the start
  moment; that is the `side:` of every base.

## 2b. The target list, by target set (before any strike objective)

The order of battle gives the bases, units and SAMs; the strike targets need their own list.
Without it the planner filled targets from whatever buildings stood near a base, which is how
HQs came out as control towers and "Works" sheds (ideas Doc, 2026-12-29). Real air campaigns
pick targets by target set and by depth: the Gulf War planners worked from 12 sets, among them
leadership and C3, electricity, oil, railroads and bridges, military production and storage,
ports, airfields and air defence.

For each side, search and list (with a source per line) the real targets of each set:

| Set | What to find | Depth band (targets.py) |
|---|---|---|
| Command (C3) | national and army HQs, division HQs, signal and radio sites | national: where they stood; division: tactical |
| Electricity | the power plants and big substations that fed the area | strategic |
| Oil | refineries, POL storage, pipeline pump stations | strategic (refineries), tactical (fuel dumps) |
| Rail and bridges | junctions, marshalling yards, the bridges on the supply roads | operational (yards), tactical (bridges) |
| Production and storage | arms factories, depots, ammunition storage | strategic (factories), operational (depots), tactical (field dumps) |
| Ports | the harbours, piers and their cranes | operational |
| Garrisons | the army bases behind the front | operational |

Then map each to the DCS map object: `scenery.py find <map> LAT LON --km 3` (`--category
power|fuel|bridge|...`); a bridge, a rail yard, a port or a refinery is the real map object
(`type: scenery, category: bridge`, `ware`, `fuel`), never a placeholder factory beside it (the
validator warns when a `strike` objective's name says bridge, rail, port or refinery and the
map object is within 1 km). Keep the list in the spec's comments or NOTES.md: it is what the
description's "Sources" line points to.

Place them by the rules in `targets.py` (depth bands, 3 km between one side's strike targets,
nothing but air defence within 3 km of a base, air defence for the operational and strategic
ones). `layers.py plan` proposes the gaps by the same rules.

## 3. Equipment to Retribution names

- Run `catalog.py aircraft|ground|ships|groups ... --year <start year> --stock` and pick
  the exact name. Prefer the exact variant; if DCS lacks it, the nearest stand-in of the
  same nation and era, and list every stand-in in the faction description
  ("Stand-ins: L-39ZA for the L-39C").
- Never put in a type the side did not have at that date to "fill a role". A side with no
  fighters has no BARCAP (warn the user what that means for play, and offer an
  alternative-history option).
- Weapon realism: `restrict_weapons_by_date: true`, plus
  `weapons_introduction_year_overrides` where a nation received a weapon later than its
  first service date.
- Budget and income: set them to reflect real disparity (a superpower vs a small state);
  test that the weaker side can still fight (it should have SAMs, factories, depots).

## 4. Places

- Coordinates from the source, Wikipedia (GeoHack) or OpenStreetMap; round to 3 decimals
  (~100 m). Airfields come from `catalog.py airports` (DCS's own positions).
- SAM and radar sites: on high ground near the real site, clear of towns; never inside an
  airfield's runway area. FOBs: on the town's edge by the main road. Motorpools > 3.3 km
  from their base. Ships and oil platforms on deep water.
- Route `via` points: real towns or junctions on the actual road between the two places
  (e.g. the E60 through Khashuri and Zestaponi). One to three per route.

## 5. Write it up

The description says: the date and situation, each side's forces and their real strengths
and weaknesses, the fronts, what the player is expected to do, and a "Sources" and
"Stand-ins / liberties" line. Put the source URLs in `campaign.sources`.
