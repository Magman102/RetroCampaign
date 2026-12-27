# Germany CW - Autobahn Strips (Summer 1970), version 2: Leipzig to Berlin

A rebuild of the campaign that was made on the owner's PC and lost before it was committed.
It was rebuilt from that session's summary, on a cloud computer with no DCS install.

The first rebuild was set in the Fulda Gap (NATO on Sprendlingen and Adelsheim, AI from
Ramstein and Buchel). The owner found the flights there too long, so the war moved to
Leipzig - Berlin, where the GDR Autobahn strips are. The Fulda layout is still in this
branch's git history (commits e1bd11d and a11a5cc).

## The layout

- **NATO (players, blue)** has broken through to Leipzig and Halle.
  - Player squadrons on the A9 Autobahn strips: Zollschen (F-4E CAS, F-104G Strike) and
    Thurland (F-100D CAS). Thurland is about 20 km from the front.
  - AI squadrons on the captured GDR airfields behind them: Merseburg (F-4E BARCAP, BAI and
    SEAD, C-130) and Allstedt (F-104G Strike and BARCAP as JaboG 33, KC-135).
  - FOB Bitterfeld with the UH-1H air cavalry troop.
- **GSFG and NVA (red)** hold the Elbe and the road to Berlin.
  - FOB Rosslau and FOB Wittenberg on the Elbe face Thurland and FOB Bitterfeld (the two
    fronts).
  - Behind them FOB Treuenbrietzen (Mi-8 squadron), FOB Potsdam and the Perwenitz strip on
    the Berlin ring (one MiG-21 flight).
  - AI squadrons on real airfields: Holzdorf (MiG-21bis, Su-17M4) and Sperenberg (MiG-21bis,
    MiG-15bis, Su-17M4, An-26B).
- **12 control points, 189 objectives after conversion** (987 units), down from 16 control
  points and 198 objectives in the Fulda layout.
- **IADS.** NATO: command post and comms at Halle, comms at Leipzig, power at Lippendorf and
  Deuben. Pact: command bunker at Wuensdorf, comms at Berlin and Juterbog, power at the
  Vockerode power station (a real DCS map building) and Klingenberg.
- Leuna and Buna are now NATO targets for the Pact.

## What changed from the lost version

- **Performance 2.** `performance: 2` is set, and the map has about 190 objectives instead
  of 378.
- **F-104G Starfighter (NATO).** Players can fly it from Zollschen. The AI flies Strike and
  BARCAP with it from Allstedt. Its Strike payload is a campaign one: Mk-82 and Mk-83 bombs,
  AIM-9B and tip tanks. Retribution's own F-104G Strike payload carries only AIM-9J.
- **Real airfields near the rear** for most AI squadrons (see the layout above).
- **Mi-8 bombs.** The Mi-8 carries OFAB-250-270 (1962) instead of 100 kg bombs. Retribution
  dates the OFAB-100-120 to 1980, so the date rule removed the 100 kg bombs.

## What is not checked

- **Nobody has flown it.**
- **No DCS map files were available.** These checks did not run:
  - the DCS road network (rn4);
  - raster charts and surface;
  - FOB pad placement (all five FOBs use the default spot 300 m east of the FOB);
  - runway lengths for Zollschen, Merseburg and Allstedt (no data). The F-4E needs
    2000 m and the KC-135 2400 m.
- **Roads came from saved lines, not live map data.** The road lines are built from the lines
  saved in the repo's other GermanyCW campaigns. Live road routing was blocked from the cloud
  computer, and the saved lines do not cover Thurland, Bitterfeld or Rosslau.
- **11 of 16 routes have no road (`road: false`)**, so convoys there have no spawn points:
  both fronts, Zollschen-Thurland, Zollschen-FOB Bitterfeld, Thurland-FOB Bitterfeld,
  FOB Rosslau-FOB Wittenberg, FOB Rosslau-FOB Treuenbrietzen, FOB Wittenberg-FOB
  Treuenbrietzen, Holzdorf-Sperenberg, FOB Treuenbrietzen-Sperenberg and FOB Potsdam-Perwenitz.
- **The inline F-4E racks are not checked in DCS.** These are the TER and MER racks on
  stations 3, 11 and 7 (`{HB_F4E_MK-82_Snakeye_3x/6x}`, `{HB_F4E_ROCKEYE_*}`, `{HB_F4E_M117_*}`).
  pydcs knows every CLSID used.
- **Dynamic spawn is on at every owned airfield.** It is on at all 7 owned airfields, not only
  the strips. Players can pick a strip, but nothing stops them spawning at Merseburg or
  Allstedt.

### Rebuild on the PC with DCS installed

To give the `road: false` routes real roads, first change them back to plain `[A, B]` routes
in the spec, then:

```
python .claude/skills/retribution-campaign-maker/scripts/roads.py campaigns/autobahn_strips_1970/autobahn_strips_1970.spec.yaml --refresh
python .claude/skills/retribution-campaign-maker/scripts/build_campaign.py campaigns/autobahn_strips_1970/autobahn_strips_1970.spec.yaml
python .claude/skills/retribution-campaign-maker/scripts/validate_campaign.py campaigns/autobahn_strips_1970/autobahn_strips_1970.yaml
```

`dcs-retribution-dev` must be on dev at c9e152de (2026-12-11) or later, because the F-104G
first appears there.

## Air defence layers (Dec 18 2026)

Magman102 asked to check both sides' SAM spacing against real doctrine. Rebuilt to 1970 doctrine
(sources and the rules in the campaign maker skill, best-practices.md "Air defence layers by
doctrine"):

- NATO: Chaparral and Vulcan with the forward brigades (3-9 km behind the front) and at the
  strips; a forward Hawk belt of six batteries 12-28 km back across the whole front (Wettin,
  Thurland, Bitterfeld, Loebnitz, Eilenburg, Dahlener Heide), 14-22 km apart; six Hawks over
  the bases and cities behind (Eisleben, Halle, Merseburg, Allstedt, Zollschen, Leipzig),
  where the Nike Hercules belt stood (no Nike in DCS).
  Changed: the belt Hawk 5 km behind the front (its ring reached both Pact FOBs) moved back
  to Loebnitz, 15 km; the Naumburg battery, a third behind Merseburg, moved to the open east
  flank (Dahlener Heide).
- Pact: Shilka and Strela-1 with the regiments (3-9 km); one SA-6 Kub regiment 7-15 km back
  (Woerlitz and Pretzsch forward, Wittenberg behind the gap); S-75 for the SA-4 army brigade
  17-30 km back (Rosslau, Zahna, Holzdorf, Torgau); S-75 round the A9 and Berlin
  (Treuenbrietzen, Potsdam, Ludwigsfelde, Zossen, and Kremmen, an NVA FRR-16 site).
  Changed: no S-125 (the NVA got its first in December 1971; it is out of the faction too):
  Wittenberg became S-75 Zahna, Ludwigsfelde and Perwenitz (now Kremmen) S-75, Belzig and
  Sperenberg went; the Kubs moved up from 16-38 km to 7-15 km. 12 medium SAMs a side.

## Remaining anachronisms

- F-100D AIM-9J.
- F-4E ALE-40 (and the ALQ-131, where a stock payload carries it).
- MiG-21 ASO-2.
- Player weapons are not limited by date.
- The F-104G and F-4E stock payloads that the date rule changed fall back to period weapons.
  Retribution chooses those weapons, so check them in the loadout screen.
- Holzdorf really opened in 1979.
- NATO on GDR airfields and strips is the scenario, not history.
- Stand-ins:
  - Su-17M4 for the Su-7B;
  - MiG-21bis for the MiG-21PFM/SM;
  - Mi-8MTV2 for the Mi-8T;
  - An-26B for the An-24;
  - M60A3 for the M60A1;
  - Leopard 1A3 for the Leopard 1;
  - the Hawk model (Improved Hawk, 45 km) for the 1970 basic Hawk (about 25-32 km);
  - S-75 for the SA-4 Krug army SAM brigades (no Krug in DCS).
- The SA-6 Kub was accepted in 1967 and reached Soviet troops in 1970, so one early regiment.
