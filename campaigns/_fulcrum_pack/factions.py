"""Writes the faction JSONs for the Fulcrum pack (names checked by validate_campaign.py)."""
import json, copy, os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CAMP = os.path.join(ROOT, "campaigns")
EX = os.path.join(ROOT, r".claude\skills\retribution-campaign-maker\examples\five_day_war_2008\factions")
AUTH = "Magman102 (Fulcrum pack)"


def load(p):
    return json.load(open(p, encoding="utf-8"))


def base(country, name, desc, locale, doctrine, **kw):
    d = dict(country=country, name=name, authors=AUTH, description=desc, locales=[locale],
             doctrine=doctrine, aircrafts=[], awacs=[], tankers=[], frontline_units=[],
             artillery_units=[], logistics_units=[], infantry_units=[], missiles=[],
             preset_groups=[], air_defense_units=[], naval_units=[], requirements={},
             carrier_names=[], helicopter_carrier_names=[], has_jtac=True, jtac_unit="MQ-9 Reaper")
    d.update(kw)
    return d


FULCRUMS = ["MIG-29-FULCRUM", "MiG-29A Fulcrum-A"]

# ---------------------------------------------------------------- Soviet Union
SOV_GROUND = dict(
    frontline_units=["MBT T-80B", "T-72B with Kontakt-1 ERA", "BMP-1", "BMP-2", "BTR-80", "APC BTR-70",
                     "BRDM-2", "MT-LB", "ZSU-23-4 Shilka", "SA-13 Gopher (9K35 Strela-10M3)"],
    artillery_units=["2S1 Gvozdika", "2S3 Akatsiya", "BM-21 Grad", "BM-27 Uragan"],
    logistics_units=["LUV UAZ-469 Jeep", "Truck Ural-375", "Truck KAMAZ 43101"],
    infantry_units=["Infantry AK-74 Rus", "Infantry RPG", "Paratrooper AKS", 'MANPADS SA-18 Igla "Grouse"',
                    "Mortar 2B11 120mm"],
    air_defense_units=["EWR 1L13", "EWR 55G6", 'SAM SA-8 Osa "Gecko" TEL', "SA-9 Strela",
                       "SA-13 Gopher (9K35 Strela-10M3)", "ZSU-23-4 Shilka", "ZSU-57-2 'Sparka'",
                       "AAA ZU-23 Closed Emplacement"],
    missiles=["SSM SS-1C Scud-B"],
    jtac_unit="Mi-8MTV2 Hip")


def soviet(name, desc, aircrafts, groups, locale="ru_RU", doctrine="coldwar", awacs=("A-50",),
           tankers=("IL-78M",), **kw):
    d = base("USSR", name, desc, locale, doctrine, aircrafts=list(aircrafts), awacs=list(awacs),
             tankers=list(tankers), preset_groups=list(groups), **copy.deepcopy(SOV_GROUND))
    d.update(kw)
    return d


SOV_AIR = FULCRUMS + ["MiG-23MLD Flogger-K", "MiG-21bis Fishbed-N", "MiG-27K Flogger-J2", "Su-24M Fencer-D",
                      "Su-25 Frogfoot", "Mi-24V Hind-E", "Mi-8MTV2 Hip", "IL-76MD"]

# ---------------------------------------------------------------- NATO 1989
NATO_GROUND = dict(
    frontline_units=["M1A2 Abrams", "Leopard 2", "Leopard 1A3", "Chieftain Mk.3", 'M60A3 "Patton"',
                     "M2A2 Bradley", "Marder 1A3", "FV510 Warrior", "M113", "TPz Fuchs",
                     "M1045 HMMWV (BGM-71 TOW)", "Flakpanzer Gepard", "M163 Vulcan Air Defense System"],
    artillery_units=["M109A6 Paladin", "M270 Multiple Launch Rocket System"],
    logistics_units=["Truck M818 6x6"],
    infantry_units=["Infantry M249", "Infantry M4", "MANPADS Stinger", "Mortar 2B11 120mm"],
    air_defense_units=["EWR AN/FPS-117 Radar", "Flakpanzer Gepard", "M163 Vulcan Air Defense System",
                       "M48 Chaparral"],
    jtac_unit="UH-1H Iroquois")


def nato(name, desc, aircrafts, groups, locale="en_US", doctrine="coldwar", awacs=("E-3A",),
         tankers=("KC-135 Stratotanker",), country="USA", **kw):
    d = base(country, name, desc, locale, doctrine, aircrafts=list(aircrafts), awacs=list(awacs),
             tankers=list(tankers), preset_groups=list(groups), **copy.deepcopy(NATO_GROUND))
    d.update(kw)
    return d


def write(campaign_id, fname, d):
    p = os.path.join(CAMP, campaign_id, "factions")
    os.makedirs(p, exist_ok=True)
    json.dump(d, open(os.path.join(p, fname), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print("wrote", campaign_id, fname)


STAND = ("Stand-ins: F-16CM Block 50 (dated 1991 in Retribution) for the F-16C Block 25/30, "
         "F-4E for the F-4G Wild Weasel, M1A2 for the M1/M1A1, M109A6 for the M109A2, "
         "AV-8B NA for the Harrier GR5.")


def main():
    # ============================================================ G1  Wittstock alert
    write("fulcrum_alert_1989", "ussr_wittstock_1989.json", soviet(
        "USSR 16th Air Army (Fulcrum Alert 1989)",
        "<p>Alternative-history Soviet 16th Air Army, northern sector of the Group of Soviet Forces in "
        "Germany, summer 1989. MiG-29A (the new 'Fulcrum' regiments at Wittstock) lead; "
        "MiG-23MLD and MiG-27K, Su-24M and Su-25 from the older regiments; A-50 and Il-78M as plausible "
        "reinforcements (neither was based in the GDR). SA-6, SA-3 and S-300PS belts. Stand-ins: "
        "T-80B for the T-80BV.</p>",
        SOV_AIR, ["SA-2/S-75", "SA-3/S-125", "SA-6", "SA-10/S-300PS"]))
    write("fulcrum_alert_1989", "nato_northag_1989.json", nato(
        "NATO NORTHAG (Fulcrum Alert 1989)",
        "<p>Alternative-history NATO Northern Army Group, summer 1989, reinforced by USAFE: F-15C, F-16, "
        "F-4E/F, Tornado IDS, A-10A, AV-8B, E-3A and KC-135, Hawk and Roland air defence, Leopard 2 and "
        "Chieftain brigades. No AIM-120 (restricted by date): the Eagles fight with AIM-7M and AIM-9L/M. "
        + STAND + "</p>",
        ["F-15C Eagle", "F-16CM Fighting Falcon (Block 50)", "F-16A", "F-4E Phantom II", "F-4F Phantom II",
         "Tornado IDS", "A-10A Thunderbolt II", "AV-8B Harrier II Night Attack", "AH-64A Apache",
         "UH-1H Iroquois", "CH-47D", "C-130"],
        ["Hawk", "Roland", "Rapier"]))
    # ============================================================ G2  Baltic
    write("fulcrum_baltic_1989", "ussr_baltic_1989.json", soviet(
        "USSR Baltic Front (Fulcrum Baltic 1989)",
        "<p>Alternative-history Soviet 16th Air Army and Baltic coast forces, summer 1989: a MiG-29A "
        "detachment at Laage with MiG-23MLD, Su-24M, MiG-27K and Su-25 on the neighbouring fields. "
        "A-50 and Il-78M are plausible reinforcements.</p>",
        SOV_AIR, ["SA-2/S-75", "SA-3/S-125", "SA-6", "SA-10/S-300PS"]))
    write("fulcrum_baltic_1989", "nato_schleswig_1989.json", nato(
        "NATO Schleswig-Holstein (Fulcrum Baltic 1989)",
        "<p>NATO's northern flank in Schleswig-Holstein, summer 1989: Luftwaffe and Marineflieger "
        "F-4F and Tornado IDS, Danish and Dutch F-16A, USAFE F-15C and A-10A reinforcements, E-3A and "
        "KC-135. No AIM-120 (restricted by date). " + STAND + "</p>",
        ["F-15C Eagle", "F-16CM Fighting Falcon (Block 50)", "F-16A", "F-4E Phantom II", "F-4F Phantom II",
         "Tornado IDS", "A-10A Thunderbolt II", "AH-64A Apache", "UH-1H Iroquois", "CH-47D", "C-130"],
        ["Hawk", "Roland", "Rapier"]))
    # ============================================================ Syria 1989 Bekaa
    syria_air = FULCRUMS + ["MiG-23MLD Flogger-K", "MiG-21bis Fishbed-N", "MiG-25PD Foxbat-E",
                            "Su-22M4 Fitter-K", "Mi-24V Hind-E", "Mi-8MTV2 Hip"]
    syr_ground = dict(
        frontline_units=["T-72B with Kontakt-1 ERA", "T-55A", "BMP-1", "BMP-2", "MT-LB", "BTR-80",
                         "ZSU-23-4 Shilka", "ZSU-57-2 'Sparka'", "SA-13 Gopher (9K35 Strela-10M3)"],
        artillery_units=["BM-21 Grad", "2S1 Gvozdika"],
        logistics_units=["LUV UAZ-469 Jeep", "Truck Ural-375"],
        infantry_units=["Infantry AK-74 Rus", "Paratrooper AKS", "Paratrooper RPG-16",
                        'MANPADS SA-18 Igla "Grouse"'],
        air_defense_units=["EWR 1L13", 'SAM SA-8 Osa "Gecko" TEL', "SA-9 Strela",
                           "SA-13 Gopher (9K35 Strela-10M3)", "ZSU-23-4 Shilka", "AAA ZU-23 Closed Emplacement",
                           "ZU-23 on Ural-375"],
        missiles=["SSM SS-1C Scud-B"], jtac_unit="Mi-8MTV2 Hip")
    write("fulcrum_bekaa_1989", "syria_bekaa_1989.json", base(
        "Syria", "Syria 1989 (Fulcrum Bekaa)",
        "<p>The Syrian Arab Air Force and Air Defence Command in summer 1989: the first MiG-29A regiments "
        "(delivered from 1987) alongside MiG-23MLD, MiG-21bis, MiG-25PD and Su-22M4, backed by SA-2, SA-3, "
        "SA-6 and SA-5 belts and SA-8/SA-9 point defence. T-72 and T-55 tanks; no AEW aircraft "
        "(the Syrians relied on ground radar and GCI).</p>",
        "ar_SA", "coldwar", aircrafts=syria_air,
        preset_groups=["SA-2/S-75", "SA-3/S-125", "SA-6", "SA-5/S-200"], **syr_ground))
    write("fulcrum_bekaa_1989", "israel_1989.json", base(
        "Israel", "Israel 1989 (Fulcrum Bekaa)",
        "<p>The Israeli Air Force and Army, summer 1989: F-15C 'Baz' and F-16A/C 'Netz', F-4E 'Kurnass', "
        "E-2C Hawkeye and KC-135 (707 stand-in), Hawk and Chaparral air defence, M60A3 and M113 on the "
        "northern border. No AIM-120 (restricted by date): AIM-7M and AIM-9L/M. "
        "Stand-ins: F-16CM Block 50 for the F-16C Block 30, AH-1W for the AH-1S.</p>",
        "he_IL", "modern",
        aircrafts=["F-15C Eagle", "F-16A", "F-16CM Fighting Falcon (Block 50)", "F-4E Phantom II",
                   "AH-1W SuperCobra", "UH-1H Iroquois", "C-130"],
        awacs=["E-2C Hawkeye"], tankers=["KC-135 Stratotanker"],
        frontline_units=["M113", 'M60A3 "Patton"', "M163 Vulcan Air Defense System"],
        artillery_units=["M109A6 Paladin", "M270 Multiple Launch Rocket System"],
        logistics_units=["Truck M818 6x6"], infantry_units=["Infantry M249", "Infantry M4"],
        preset_groups=["Hawk"], air_defense_units=["EWR AN/FPS-117 Radar", "M163 Vulcan Air Defense System",
                                                      "M48 Chaparral"],
        jtac_unit="MQ-9 Reaper"))
    # ============================================================ Syria 1998 Adana
    write("fulcrum_adana_1998", "syria_adana_1998.json", base(
        "Syria", "Syria 1998 (Fulcrum Adana)",
        "<p>The Syrian Arab Air Force in July 1998: MiG-29A and MiG-23MLD regiments moved to the "
        "northern fields at Aleppo and Minakh, MiG-21bis and Su-22M4 for strike, Mi-24 and Mi-8 helicopters. "
        "SA-2, SA-3, SA-6 belts. Alternative history: a Turkish-Syrian war after the Adana ultimatum.</p>",
        "ar_SA", "modern", aircrafts=syria_air,
        preset_groups=["SA-2/S-75", "SA-3/S-125", "SA-6", "SA-5/S-200"], **syr_ground))
    write("fulcrum_adana_1998", "turkey_adana_1998.json", base(
        "Turkey", "Turkey 1998 (Fulcrum Adana)",
        "<p>The Turkish Air Force and Army in July 1998: F-16C Block 40/50 squadrons at "
        "Incirlik and Gaziantep, F-4E Phantoms, Hawk and Rapier air defence, M60A3 and Leopard 1 "
        "brigades on the border. Stand-ins: F-16CM Block 50 for the Block 40.</p>",
        "tr_TR", "modern",
        aircrafts=["F-16CM Fighting Falcon (Block 50)", "F-4E Phantom II", "F-4E-45MC Phantom II",
                   "AH-1W SuperCobra", "UH-1H Iroquois", "UH-60A", "CH-47D", "C-130"],
        awacs=[], tankers=["KC-135 Stratotanker"],
        frontline_units=["Leopard 1A3", 'M60A3 "Patton"', "M113", "BTR-80", "M1097 Heavy HMMWV Avenger"],
        artillery_units=["M109A6 Paladin", "M270 Multiple Launch Rocket System"],
        logistics_units=["Truck M818 6x6"],
        infantry_units=["Infantry M249", "Infantry M4", 'MANPADS SA-18 Igla-S "Grouse"'],
        preset_groups=["Hawk", "Rapier"],
        air_defense_units=["EWR AN/FPS-117 Radar", "M1097 Heavy HMMWV Avenger", "ZSU-23-4 Shilka"],
        weapons_introduction_year_overrides={"AIM-120B": 2001, "AIM-120C": 2004}))
    # ============================================================ C1 Black Sea gate
    write("fulcrum_black_sea_1989", "ussr_transcaucasus_1989.json", soviet(
        "USSR Transcaucasus (Fulcrum Black Sea 1989)",
        "<p>Alternative-history Soviet Air Forces in the Georgian SSR, summer 1989: a MiG-29A regiment at "
        "Senaki, MiG-23MLD and Su-24M at Kutaisi, Su-25 and Mi-24 for the ground war, SA-6, SA-3 and "
        "S-300PS belts, A-50 and Il-78M as plausible reinforcements.</p>",
        SOV_AIR, ["SA-2/S-75", "SA-3/S-125", "SA-6", "SA-10/S-300PS"]))
    write("fulcrum_black_sea_1989", "nato_black_sea_1989.json", nato(
        "NATO Black Sea Task Force (Fulcrum Black Sea 1989)",
        "<p>An alternative-history NATO task force that has seized Batumi and Kobuleti: the carrier "
        "Forrestal's F-14A Tomcat and F/A-18C (stand-in for the air wing) in the Black Sea, Turkish and USAFE "
        "F-16C, F-4E and F-15C ashore, E-3A and KC-135. No AIM-120 (restricted by date). "
        + STAND + "</p>",
        ["F-14A Tomcat (Block 135-GR Late)", "F/A-18C Hornet (Lot 20)", "F-16CM Fighting Falcon (Block 50)",
         "F-15C Eagle", "F-4E Phantom II", "A-10A Thunderbolt II", "A-6E Intruder", "E-2C Hawkeye",
         "S-3B Viking", "AH-64A Apache", "UH-60A", "UH-1H Iroquois", "C-130"],
        ["Hawk", "Rapier", "Roland"],
        awacs=["E-2C Hawkeye", "E-3A"], tankers=["KC-135 Stratotanker", "S-3B Tanker"],
        naval_units=["CV-59 Forrestal", "CG Ticonderoga", "FFG Oliver Hazard Perry"]))
    # ============================================================ C2 Georgian fulcrums
    geo = load(os.path.join(EX, "georgia_aug_2008.json"))
    geo["name"] = "Georgia 2008 (Fulcrum what-if)"
    geo["description"] = ("<p>Alternative-history Georgian Armed Forces, 8 August 2008, with a regiment of "
                          "second-hand MiG-29A 'Fulcrum' (jets Georgia never actually had) beside the Su-25, "
                          "L-39 and Mi-24 fleet and the Buk-M1, Osa and S-125 air defence. "
                          "Stand-ins: L-39ZA for the L-39C.</p>")
    geo["aircrafts"] = FULCRUMS + geo["aircrafts"]
    geo["awacs"] = []
    geo["authors"] = AUTH
    write("fulcrum_georgia_2008", "georgia_2008_fulcrum.json", geo)
    rus = load(os.path.join(EX, "russia_aug_2008.json"))
    rus["name"] = "Russia 2008 (Fulcrum what-if)"
    rus["authors"] = AUTH
    write("fulcrum_georgia_2008", "russia_2008_fulcrum.json", rus)


if __name__ == "__main__":
    main()
