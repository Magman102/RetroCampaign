# Germany CW - Starfighter Summer (August 1968)

An F-104G campaign: 82 Starfighters in eight squadrons, on five kinds of base.

| Base | F-104G | Job |
|---|---|---|
| Fassberg | JaboG 36 (14), JaboG 31 "Boelcke" (12) | BAI, Strike |
| Hamburg | JG 71 "Richthofen" (12), MFG 1 (10) | Escort, Strike |
| Luebeck | MFG 2 (8), Danish Esk 726 (8) | OCA, TARCAP |
| Wunstorf | Dutch 312 Squadron (12) | CAS |
| Sittensen (A1 Autobahn strip) | JG 71 alert flight (6) | BARCAP |
| FOB Schwarzenbek, FOB Dannenberg | ZELL ramps (players) | rocket launch |

16 bases, 196 objectives (204 after conversion), 3 fronts, 27 SAM sites, advanced IADS.

**Idea.** The Pact has 15 S-75 batteries and no low-level SAM: 200 ft and 500 kt beats the
missiles, the flak is the threat. Tu-16s with iron bombs give the interceptors a job.

## Where the map data came from (all local)

- Routes: DCS's own road graph (rn4), no web router: 1363 of 1363 points on DCS roads.
- FOBs (rebuilt 2026-12-28 after Magman102 saw our pads beside the map's own): Schwarzenbek is DCS's
  heliport H FRG 04 (6 pads), Dannenberg H FRG 07 (2 pads), Hagenow H GDR 01 (3 pads); slots are
  under those names. Their command posts, barracks and garages, and Schwerin's (moved 840 m into a
  real barracks), are the map's own buildings. DCS has nothing at Salzwedel: pads and compound
  there are ours. Everywhere the ZELL ramps and one warehouse are ours, on checked open ground.
- Clear ground: DCS terrain layers (surface5) and Retribution's landmap; 0 builder warnings.
- S-75, Hawk and radar positions: S3ntry's Germany SAM template. The S-75s end up on the drawn
  sites (Warin, Tramm, Ziegendorf, Steffenshagen, Retschow, Hinrichshagen, Barth, Abtshagen).
- Power stations, shipyards, tank parks, barracks, radio sites (Steinhude's is a real mast): the DCS building dump.
- Runways and parking: Damgarten and Sittensen lengths checked against the DCS Runway layer.
  That layer also counts grass fields (Wismar), so it is only used where a second source agrees.

## What is not checked

- **Nobody has flown it.** Look at frame rate round Hamburg, and whether the AI gets off the
  Sittensen strip.
- AI Starfighters wear DCS's default skin: the converter uses squadron skins only, not the
  faction's `liveries_overrides`. Players can pick theirs.
- No source gave a 1968 list of Soviet regiments by airfield. The 33rd, 773rd and 19th Guards
  regiments are placed by later records; Mahlwinkel's bombers are invented.
- Eskadrille 730 on F-100Ds comes from DCS's own skin, not from a source on 1968.

## Liberties and stand-ins

- ZELL was tested at Lechfeld in 1966 and never fielded.
- The Luftwaffe and Dutch wings are dispersed forward from their real bases.
- The F-4E flight with Shrikes is there so the AI has a SEAD option.
- Stand-ins: MiG-21bis (PFM/SPS), MiG-15bis (MiG-17F), Su-17M4 (Su-7B), Tu-16 (Il-28),
  Leopard 1A3, M60A3 (M48A2), M109A6 (M109G), the later Hawk model.

## Needs

Converter 0.5.2 or later: the first with a Retribution that knows the F-104G. To open the campaign
in the Retribution app itself, that needs a dev build of 2026-12-11 or later. Players need DCS's
F-104 module to fly the Starfighter.
