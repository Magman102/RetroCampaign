# Herbststurm II: The Berlin Line (March 1991): build notes

The sequel to `herbststurm_1990`, built 2026-11-29 after Magman102's feedback that the first
campaign was too wide and that a NATO pocket inside Pact territory played badly.

## Scenario
It is five months after the 3 October 1990 offensive. NATO's winter counter-offensive has
relieved West Berlin and holds the whole city plus everything west of it. The Pact (the
player side, blue) holds a ring east of Berlin back to the Oder. NATO's commander runs the
new **Air Offensive** doctrine.

## Size
| | Pact (blue) | NATO (red) |
|---|---|---|
| Airfields | Brand (JG-3, player MiG-29), Finow, Werneuchen, Marxwalde, Templin, Chojna, Holzdorf | Tegel, Tempelhof, Gatow, Oranienburg, Neuruppin, Briest, Altes Lager, Zerbst |
| FOBs | Bernau, Hoppegarten, Koenigs Wusterhausen | Marzahn, Koepenick |
| Off-map | none | "Bomber Stream West" (B-52H, B-1B) |

Totals: 21 control points (was 38), 5 fronts, 92 objectives (97 after the converter adds
its own), 36 squadrons, performance 1.

Fronts: Oranienburg–FOB Bernau, FOB Marzahn–FOB Hoppegarten, FOB Koepenick–FOB Koenigs
Wusterhausen, Altes Lager–Holzdorf, Neuruppin–Templin.

## Commander doctrines
The campaign sets them itself (`retrocampaign_personality` in the yaml), and the
converter's `--blue-personality` / `--red-personality` still override them.
- **NATO: `air_offensive`** (new). Launch slots go to DEAD/SEAD/strike/runway attack
  before CAS. SEAD shaping may last twice as long. Strike and runway-attack packages fly as
  **raids**: two 4-ship main flights, plus SEAD and fighter escorts on every raid and DEAD
  package. Fighters are AWACS-fed mass sweeps, with jammers on. Its B-52H and B-1B
  squadrons fly Strike and OCA/Runway.
- **Pact: `deep_battle`**. It is set explicitly because the faction name says 1991, and
  the automatic guess treats a 1991+ Pact country as post-Cold-War NATO.

## Factions
- `Warsaw Pact 1991 (GSFG + NVA)`: the 1990 faction, renamed.
- `NATO Central Front 1991`: the 1990 faction plus **B-52H** (stand-in for the B-52G) and **B-1B**.

## Validation (2026-11-29)
- Retribution loader: 0 errors, 2 warnings (M1A2 and M109A6 stand-ins dated after 1991).
- Converter: CONVERTER OK. It reports "blue deep_battle, red air_offensive, set by the campaign".
- Runtime stub suite on this campaign's data: see the session report.

## Fixed in herbststurm_1990 at the same time
`desired_player_mission_duration: "1:00:00"` was written as text. Retribution kept it as a
string and the RetroCampaign planner failed on it ("planning blue: attempt to perform
arithmetic on a string value"). Removed and reinstalled. The builder now warns about text
durations.

## Still to do (needs DCS)
- Open the miz once in the DCS Mission Editor: check FOBs and SAMs are not in buildings,
  especially in Berlin.
- New game in Retribution, then fly turn 1. Check that NATO raids arrive as 8-ship
  strikes with Weasels and Eagles, and tune budgets (now Pact 1800 ×1.1, NATO 2200 ×1.1).
