# Fulcrum pack: lightweight MiG-29A campaigns

Six small Retribution campaigns (performance 0, 8-12 bases, 31-53 objectives each) built
around one idea: **you fly the DCS MiG-29A** (`MIG-29-FULCRUM`, with the FC3 `MiG-29A
Fulcrum-A` as the fallback) and the war is set up so that the Fulcrum's strengths pay off:
radar and R-27R/ET beyond visual range, R-73 and the helmet sight in the merge, lots of enemy
fighters and strike packages to hunt, and short distances (the jet has short legs and no
tanker probe).

Player = **blue** in every campaign. Every blue base has 3-4 MiG-29A squadrons (BARCAP,
TARCAP, Escort, and a BAI flight for ground attack) so every mission type has a slot.

| Campaign (id) | Map | Date | Blue (you) | Red | Front | Flavour |
|---|---|---|---|---|---|---|
| `fulcrum_alert_1989` | Germany CW | 20 Jun 1989, 11:00 | USSR, Wittstock MiG-29 regiment, A-50 | NATO NORTHAG: F-15C, F-16, F-4, Tornado, A-10 | Gardelegen - Wolfsburg, Salzwedel - Fassberg | Cold War turns hot on the North German Plain; sweep and escort. |
| `fulcrum_baltic_1989` | Germany CW | 4 Jul 1989, 10:45 | USSR, MiG-29 detachment at Laage | NATO Schleswig-Holstein: F-15C, F-16A, F-4F, Tornado | Schwerin - Luebeck, Schwerin - Ratzeburg | Coastal air war, clean sweep-and-escort sandbox. |
| `fulcrum_bekaa_1989` | Syria | 14 Jun 1989, 11:15 | Syria, new MiG-29A regiment (Dumayr, Rayak) | Israel: F-15C, F-16, F-4E, E-2C | Joub Jannine - Khiam | MiG-29A vs Baz and Netz over the Bekaa, no AIM-120 on either side. |
| `fulcrum_adana_1998` | Syria | 9 Jul 1998, 10:30 | Syria, MiG-29A at Aleppo and Minakh | Turkey: F-16C, F-4E | Minakh - Kilis, Abu al-Duhur - Hatay | The Adana ultimatum turns into a war; near-equal fighter fight. |
| `fulcrum_black_sea_1989` | Caucasus | 9 Jun 1989, 11:30 | USSR, MiG-29A regiment at Senaki, A-50 | NATO task force: F-14A and F/A-18C from a carrier, F-16, F-15C ashore | Senaki - Poti, Samtredia - Kobuleti | Pure fiction; Tomcats and Eagles over the Black Sea. |
| `fulcrum_georgia_2008` | Caucasus | 8 Aug 2008, 11:00 | Georgia with MiG-29A (what-if), Buk and Osa | Russia: Su-27, MiG-29S, Su-24M, A-50 | Gori - Tskhinvali, Zugdidi - Ochamchire | Outnumbered defenders; many strike packages to intercept. |

All six are alternative history or what-if (labelled in each description); the pieces
(bases, airfields, types and weapons dates) are real. Weapons are restricted by date, so
neither side has AIM-120 before the 1990s.

## Start times and weather

Every campaign starts mid-morning (10:30-11:30) in the summer season (June-August), so flights
begin in daylight and the weather odds are the mildest: Retribution rolls weather per theatre
and season at the start date (about 55-65 % clear skies and 5-10 % rain in summer, against
20-40 % clear in autumn and winter), and the converter halves every wind layer and removes
ground turbulence. A campaign yaml cannot fix the weather itself. Two dates were moved for
this and are labelled as such in their descriptions: the Adana ultimatum was in October 1998
(here July) and the Fulcrum Alert and Baltic wars are set in June and July 1989.
For guaranteed calm weather pick a converter preset (`--weather Default` is light scattered
cloud) when converting; a preset replaces the start time with its own (Default is 13:00).

## Files

Each folder `campaigns/<id>/` holds the built campaign (`<id>.yaml`, `<id>.miz`, factions
in-line and in `factions/`), the source `<id>.spec.yaml`, the OSM road routes
(`<id>.roads.json`), `build_report.txt`, `validate.log` and `<id>.overlay.html`.

This folder (`_fulcrum_pack`) keeps the Python used to generate the specs and factions:
`factions.py`, `specgen.py` and `landcheck.py` (checks every objective against Retribution's
landmap). Edit the generator and re-run it to regenerate all specs, or edit a spec and
rebuild it by hand (a hand edit is overwritten if you run the generator again).

## Rebuild, validate, install

```
cd "C:\RetroCampaign"
$sk = "$env:USERPROFILE\.claude\skills\retribution-campaign-maker\scripts"
.venv\Scripts\python.exe $sk\build_campaign.py campaigns\fulcrum_alert_1989\fulcrum_alert_1989.spec.yaml --install
.venv\Scripts\python.exe $sk\validate_campaign.py campaigns\fulcrum_alert_1989\fulcrum_alert_1989.yaml
```

`--install` copies the campaign and its factions into Retribution's Saved Games folders and the
converter's `dcs-retribution-dev\resources` (the `convert.bat` menu).

## Known caveats

- Stand-ins: F-16CM Block 50 (dated 1991) for the 1989 F-16C, F-4E for the F-4G, M1A2 and
  M109A6 for earlier models. Retribution warns about each; that is expected.
- Blue never has SEAD-primary or Transport-primary squadrons in some campaigns: those flights
  fall to secondary roles. Syria and Georgia have no AEW or tankers for blue (true to history).
- Open each `.miz` once in the DCS mission editor: check the SAM, radar and FOB placeholders
  are not in towns, forests or on water, and that route waypoints sit on roads. Change the
  spec, never the miz.
- The Poti FOB (Black Sea) and FOBs near rivers may lose some pads on conversion ("no dry
  ground" warnings); the converter keeps the campaign pads.
