# Herbststurm 1990: build notes

Built 2026-11-29 from `plan1990.md` with the retribution-campaign-maker tools (spec, then
roads.py, build_campaign.py and validate_campaign.py). Campaign format 10.9.

## Files
| File | What |
|---|---|
| `herbststurm_1990.spec.yaml` | The source. Edit this and rebuild. Never hand-edit the miz. |
| `herbststurm_1990.yaml` / `.miz` | The built Retribution campaign (factions in-line) |
| `factions/*.json` | The two custom factions, also installed as stand-alone factions |
| `herbststurm_1990.roads.json` | Supply routes on real roads (OSM), plus convoy spawns |
| `build_report.txt` | Every base, objective, owner and route |
| `herbststurm_1990.overlay.html` | All of it drawn on satellite and OSM maps |
| `validate.log` | Retribution loader checks plus the full converter run |

Installed to `Saved Games\DCS\Retribution\Campaigns` and `\Factions`, and to the
converter's `dcs-retribution-dev\resources\campaigns` (convert.bat menu).

Rebuild:
```
cd "C:\RetroCampaign"
.venv\Scripts\python.exe %USERPROFILE%\.claude\skills\retribution-campaign-maker\scripts\build_campaign.py campaigns\herbststurm_1990\herbststurm_1990.spec.yaml --install
.venv\Scripts\python.exe %USERPROFILE%\.claude\skills\retribution-campaign-maker\scripts\validate_campaign.py campaigns\herbststurm_1990\herbststurm_1990.yaml
```

## VERIFY items from the plan, and how each was resolved
| Plan item | Result |
|---|---|
| Blue in the miz = player side | Confirmed. *Crossing the Rubicon* puts NATO (its player side) on blue, and Retribution reads blue as the player. Pact = blue, NATO = red. |
| `version` = CAMPAIGN_FORMAT_VERSION | `game/version.py`: (10, 9), so the yaml says `"10.9"` |
| User campaign folder | `%USERPROFILE%\Saved Games\DCS\Retribution\Campaigns` (installed there) |
| GDR as faction country | `GDR` is a valid country (stock `gdr_1985.json` uses it). The Pact faction is GDR. |
| Date-restricted weapons setting | `restrict_weapons_by_date: true`. AIM-120B is dated 1994, so NATO has no AMRAAM. R-27ER (1990) and R-73 are allowed. |
| `desired_player_mission_duration`, `max_frontline_width` | Both are valid Settings fields. `max_frontline_width` is 60 km. The duration was removed: written as text it broke the RetroCampaign planner, and 1:00:00 is the default anyway. |
| Airfield names | Checked against GermanyCW (pydcs, via catalog.py). Substitutions below. |
| Tempelhof / Tegel / Gatow exist | Yes (ids 29, 28, 14) |
| Berlin front ring forms | Yes. Three fronts: FOB Berlin-Ost–Tempelhof, FOB Hennigsdorf–Tegel, FOB Potsdam–Gatow. Berlin has no route to West Germany. |
| Scenery bridges as targets | Not used. Bridgeheads are Tech Combine strike targets, as the plan's fallback says. |
| Il-78M valid | Yes (tanker at Werneuchen) |
| F-111F | Not stock (only the F-111C mod), so left out. No F-15E. |
| SA-10 | One site (S-300 Ladeburg, north of Berlin). The NVA did field S-300PMU near Berlin by 1989–90. |

## Base substitutions
| Plan | Used | Why |
|---|---|---|
| Preschen (JG-3) | **Holzdorf** | Preschen is not on the GermanyCW map. Holzdorf is the nearest NVA fighter base (JG-1). |
| Wuensdorf HQ (Command Center) | Objective near Wuensdorf, owned by **Sperenberg** (added, blue) | Without Sperenberg, the nearest control point to Wuensdorf was Tempelhof, so the HQ would have gone to NATO. Sperenberg (the real Soviet transport base) also hosts the Il-76/An-26 squadrons. |
| Finow | Not used | Werneuchen is the transit hub |
| FOB Fulda | **Fulda airfield** (US Army) | It exists on the map |
| Wittmundhafen, Jever (F-4F) | **Off-map spawn "Wittmundhafen"** | Not on the map |
| Geilenkirchen (E-3A) | **Off-map spawn "Geilenkirchen"** | Not on the map |
| Celle, Fassberg | Not used | Hannover covers that axis (kept the count down) |
| "Nearest Bavarian field" for the Hof chain | **Giebelstadt** (US Army aviation) | |
| Single Pact FOB at Berlin | Three: Berlin-Ost, Hennigsdorf, Potsdam | Gives a front on each Berlin airfield |

Control points: 38 (12 Pact airfields, 13 NATO airfields, 7 Pact FOBs, 3 NATO FOBs,
2 off-map). That is more than the plan's 18–22, because the plan's own base lists add up
to about 30. Drop Peenemunde, Parchim, Gutersloh or Giebelstadt if turns are too slow.

## Stand-ins (validator warnings, all expected)
- F-16CM Block 50 (Retribution dates it 1991) for the 1990 USAFE F-16C Block 25/30
- M1A2 Abrams (1992) for the M1/M1A1. DCS has no earlier Abrams.
- M109A6 Paladin (1994) for the M109A2/A3
- F-4E for the F-4G Wild Weasel, AV-8B NA for the Harrier GR5, C-130 for the C-160
- T-80UD for the T-80U/BV. Su-27 and MiG-25PD are PVO reinforcements (not in the GDR in 1990).
- Player jet: squadron list is `MIG-29-FULCRUM` (the full-fidelity MiG-29A module), then
  `MiG-29A Fulcrum-A` (FC3). Both are in the faction.

## Changes during the build
- Wunstorf Tornado IDS: OCA/Runway changed to **DEAD**. Retribution's Tornado IDS cannot fly OCA/Runway.
- Removed `squadron_start_full` from settings. It is not a Settings field in this build (the converter ignored it).
- The Pact faction file is named `warsaw_pact_1990_gsfg_nva.json` (the builder names files after the faction).

## Known noise (not this campaign)
- `Unable to load faction : resources\factions\modern_nato_stock.json`: that stock file on this PC is not JSON
- `F-100D.lua` parse error from the installed module
- `Incompatible loadout for Tornado IDS skipped: STRIKE` / `Mi-8MT ... Air Assault`: Retribution payload files

## Still to do (needs DCS / the Retribution app)
1. Open `herbststurm_1990.miz` once in the DCS Mission Editor. Check that route waypoints
   are on roads, that SAM, EWR and FOB placeholders are not in towns, forests or water, and
   that Berlin objectives are inside the right sector. Fix positions in the spec, never in
   the miz, then rebuild.
2. Plan tests 1–2: new game in the Retribution wizard with the recommended factions, turn 0.
3. Plan tests 6–7: fly turn 1 in a MiG-29A slot, then fast-forward 3–5 turns. Tune
   budget/income (now blue 2500 ×1.2, red 2000 ×1.0) and the Berlin garrison size.
