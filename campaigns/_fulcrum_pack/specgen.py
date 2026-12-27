"""Generates the Fulcrum pack specs (campaigns/<id>/<id>.spec.yaml)."""
import datetime, json, math, os, sys
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CAMP = os.path.join(ROOT, "campaigns")
APD = os.path.join(ROOT, r".claude\skills\retribution-campaign-maker\data\airports")
THEATER_FILE = {"Caucasus": "Caucasus.json", "GermanyCW": "GermanyColdWar.json", "Syria": "Syria.json"}

FUL = ["MIG-29-FULCRUM", "MiG-29A Fulcrum-A"]


class Flow(dict):
    pass


class FlowL(list):
    pass


yaml.SafeDumper.add_representer(Flow, lambda d, x: d.represent_mapping("tag:yaml.org,2002:map", x, flow_style=True))
yaml.SafeDumper.add_representer(FlowL, lambda d, x: d.represent_sequence("tag:yaml.org,2002:seq", x, flow_style=True))
yaml.SafeDumper.add_representer(datetime.datetime, lambda d, x: d.represent_scalar("tag:yaml.org,2002:timestamp", x.strftime("%Y-%m-%d %H:%M:%S")))


def sq(primary, aircraft, size=12, secondary=None, name=None):
    d = {"primary": primary}
    if secondary is not None:
        d["secondary"] = secondary
    d["aircraft"] = FlowL(aircraft if isinstance(aircraft, list) else [aircraft])
    d["size"] = size
    if name:
        d["name"] = name
    return Flow(d)


def fighters(prefix, n=12):
    """The standard MiG-29A set for a Fulcrum base: CAP, sweep, escort and a ground-attack flight."""
    return [
        sq("BARCAP", FUL, n, "any", f"{prefix} 1st Squadron"),
        sq("TARCAP", FUL, n, "air-to-air", f"{prefix} 2nd Squadron"),
        sq("Escort", FUL, n, "air-to-air", f"{prefix} 3rd Squadron"),
        sq("BAI", FUL, 8, "air-to-ground", f"{prefix} Strike Flight"),
    ]


def bearing(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    y = math.sin(lo2 - lo1) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def dist(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


LABEL = {"shorad": "SHORAD", "aaa": "AAA", "ewr": "EWR", "merad": "SAM", "lorad": "SAM-L", "ammo": "Ammo Depot",
         "strike": "Fuel Depot", "armor": "Armor Group", "factory": "Vehicle Works", "motorpool": "Motor Pool",
         "command": "HQ"}
KINDS = {
    "main": [("shorad", 2.3, 70), ("aaa", 1.7, -110), ("ewr", 13, 200), ("merad", 8, 25), ("ammo", 3.4, 150),
             ("strike", 5.6, -150)],
    "front": [("shorad", 2.2, 60), ("aaa", 1.6, -90), ("armor", 5, -15), ("ammo", 3.3, 150), ("merad", 7, 35)],
    "rear": [("shorad", 2.3, 70), ("aaa", 1.7, -110), ("factory", 6.5, 170), ("motorpool", 4.6, -160),
             ("ammo", 3.4, 140), ("ewr", 12, 190)],
    "fob": [("shorad", 1.3, 60), ("aaa", 1.3, -90), ("armor", 2.2, 0)],
    "light": [("shorad", 2.2, 60), ("aaa", 1.6, -90)],
}


class Campaign:
    def __init__(self, cid, name, theater, start, side_tag, merad, **opts):
        self.cid, self.name, self.theater, self.start = cid, name, theater, start
        self.tag = side_tag          # {"blue": "SOV", "red": "NATO"}
        self.merad = merad           # {"blue": "SA-6", "red": "Hawk"}
        self.opts = opts
        self.ap = {a["name"]: (a["lat"], a["lon"]) for a in json.load(open(os.path.join(APD, THEATER_FILE[theater]), encoding="utf-8"))}
        self.airfields, self.fobs, self.objectives, self.routes, self.carriers = [], [], [], [], []
        self.pos, self.side = {}, {}
        self.kind = {}
        self.tweak = {}              # objective name -> (absolute bearing, km): coast / water fixes

    # ---- bases
    def airfield(self, airport, side, kind, squadrons=(), extras=(), **kw):
        self.airfields.append({"airport": airport, "side": side, "squadrons": list(squadrons), **kw})
        self.pos[airport] = self.ap[airport]
        self.side[airport] = side
        self.kind[airport] = (kind, extras)

    def fob(self, name, side, lat, lon, squadrons=(), pads=4, extras=(), kind="fob", **kw):
        d = {"name": name, "side": side, "at": FlowL([lat, lon]), "pads": pads, **kw}
        if squadrons:
            d["squadrons"] = list(squadrons)
        self.fobs.append(Flow(d))
        self.pos[name] = (lat, lon)
        self.side[name] = side
        self.kind[name] = (kind, extras)

    def carrier(self, name, side, lat, lon, squadrons, heading=0):
        self.carriers.append(Flow({"name": name, "side": side, "at": FlowL([lat, lon]), "heading": heading,
                                   "squadrons": squadrons}))
        self.pos[name] = (lat, lon)
        self.side[name] = side

    def route(self, a, b, **kw):
        self.routes.append(Flow({"from": a, "to": b, **kw}) if kw else FlowL([a, b]))

    def add(self, typ, name, side, at, **kw):
        self.objectives.append(Flow({"type": typ, "name": name, "side": side, "at": Flow(at) if isinstance(at, dict) else FlowL(at), **kw}))

    # ---- objectives
    def clusters(self):
        for b, (kind, extras) in self.kind.items():
            side = self.side[b]
            enemies = [n for n in self.pos if self.side[n] != side and n in self.kind]
            fb = bearing(self.pos[b], self.pos[min(enemies, key=lambda n: dist(self.pos[b], self.pos[n]))])
            tag = self.tag[side]
            for item in list(KINDS[kind]) + list(extras):
                typ, km, off = item[0], item[1], item[2]
                system = item[3] if len(item) > 3 else None
                if typ == "merad":
                    system = system or self.merad.get(side)
                    if not system:
                        continue
                nm = f"{tag} {LABEL[typ]} {b}"
                if any(o["name"] == nm for o in self.objectives):
                    nm += " 2"
                kw = {"system": system} if system else {}
                brg, dkm = (int(round((fb + off) % 360)), km)
                if nm in self.tweak:
                    brg, dkm = self.tweak[nm]
                self.add(typ, nm, side, {"near": b, "bearing": brg, "km": dkm}, **kw)

    def write(self, description, sources):
        o = self.opts
        self.clusters()
        doc = {
            "campaign": {
                "id": self.cid, "name": self.name, "theater": self.theater, "authors": "Magman102 (Fulcrum pack)",
                "start": self.start, "performance": 0,
                "budget": Flow(o.get("budget", {"blue": 2400, "red": 1800})),
                "income": Flow(o.get("income", {"blue": 1.25, "red": 0.9})),
                "advanced_iads": False,
                "settings": {"restrict_weapons_by_date": True},
                "personality": Flow(o.get("personality", {"blue": "umbrella", "red": "air_offensive"})),
                "sources": sources, "description": description,
            },
            "factions": {"blue": o["blue_faction"], "red": o["red_faction"]},
            "airfields": self.airfields,
        }
        if self.fobs:
            doc["fobs"] = self.fobs
        if self.carriers:
            doc["carriers"] = self.carriers
            doc["carrier_names"] = o["carrier_names"]
        doc["objectives"] = self.objectives
        doc["routes"] = self.routes
        if o.get("shipping_lanes"):
            doc["shipping_lanes"] = o["shipping_lanes"]
        p = os.path.join(CAMP, self.cid)
        os.makedirs(p, exist_ok=True)
        fn = os.path.join(p, self.cid + ".spec.yaml")
        with open(fn, "w", encoding="utf-8") as f:
            f.write(f"# {self.name}: part of the Fulcrum pack (lightweight MiG-29A campaigns).\n"
                    "# Player side = BLUE (the MiG-29A side). Generated, then hand-tuned: edit and rebuild.\n")
            yaml.dump(doc, f, Dumper=yaml.SafeDumper, sort_keys=False, allow_unicode=True, width=110)
        print("wrote", fn, len(self.objectives), "objectives")


# =========================================================================================== data
def common_sources():
    return []


def g1():
    c = Campaign("fulcrum_alert_1989", "Germany CW - Fulcrum Alert (Wittstock 1989)", "GermanyCW",
                 datetime.datetime(1989, 6, 20, 11, 0),
                 {"blue": "SOV", "red": "NATO"}, {"blue": "SA-6", "red": "Hawk"},
                 blue_faction="factions/ussr_wittstock_1989.json", red_faction="factions/nato_northag_1989.json")
    c.airfield("Wittstock", "blue", "main", fighters("Wittstock MiG-29") + [
        sq("AEW&C", "A-50", 2), sq("Transport", "IL-76MD", 4)],
        extras=[("lorad", 11, -40, "SA-10/S-300PS")])
    c.airfield("Stendal", "blue", "rear", [
        sq("Strike", "Su-24M Fencer-D", 10, "air-to-ground", "Su-24M Strike Regiment"),
        sq("BARCAP", "MiG-23MLD Flogger-K", 10, "any"),
        sq("BAI", "MiG-27K Flogger-J2", 8, "air-to-ground")])
    c.airfield("Gardelegen", "blue", "front", [
        sq("CAS", "Su-25 Frogfoot", 10, "air-to-ground", "Su-25 Close Support Regiment"),
        sq("CAS", "Mi-24V Hind-E", 6, "any")])
    c.fob("Salzwedel", "blue", 52.855, 11.155, [sq("Air Assault", "Mi-8MTV2 Hip", 4, ["Transport"])], 4, pad_bearing=0)
    c.airfield("Wunstorf", "red", "main", [
        sq("BARCAP", "F-15C Eagle", 12, "air-to-air", "36th TFW Detachment"),
        sq("Escort", "F-15C Eagle", 8, "air-to-air", "Eagle Escort Flight"),
        sq("AEW&C", "E-3A", 2), sq("Refueling", "KC-135 Stratotanker", 2)],
        extras=[])
    c.airfield("Celle", "red", "front", [
        sq("BARCAP", "F-16CM Fighting Falcon (Block 50)", 12, "any", "Viper Squadron"),
        sq("CAS", "F-16A", 8, "air-to-ground", "F-16A Netherlands/Belgium"),
        sq("SEAD", "F-4E Phantom II", 6, "air-to-ground", "Wild Weasel Flight")])
    c.airfield("Fassberg", "red", "rear", [
        sq("Strike", "Tornado IDS", 10, "air-to-ground", "Tornado Wing"),
        sq("BARCAP", "F-4F Phantom II", 10, "any", "Luftwaffe F-4F"),
        sq("CAS", "A-10A Thunderbolt II", 8, "air-to-ground")])
    c.fob("Wolfsburg", "red", 52.425, 10.790, [sq("CAS", "AH-64A Apache", 6, "any")], 4, pad_bearing=180)
    for a, b in [("Wittstock", "Stendal"), ("Stendal", "Gardelegen"), ("Gardelegen", "Salzwedel"),
                 ("Gardelegen", "Wolfsburg"), ("Salzwedel", "Fassberg"), ("Wolfsburg", "Celle"),
                 ("Celle", "Fassberg"), ("Celle", "Wunstorf")]:
        c.route(a, b)
    c.write(
        "<p><b>Fulcrum Alert - a lightweight MiG-29A campaign.</b> Alternative history, "
        "<b>20 June 1989, 11:00.</b> Talks have collapsed and the Group of Soviet Forces in Germany is "
        "moving on the North German Plain. You fly the new <b>MiG-29A</b> with the Wittstock fighter regiment from "
        "<b>Wittstock</b>: the best air-superiority jet the Pact owns, with R-27R/ET and R-73, a "
        "short-legged but deadly fighter. The A-50 and the ground radars give you the picture; use it.</p>"
        "<p><b>Blue (Soviet 16th Air Army):</b> three MiG-29A squadrons plus a strike flight at Wittstock, "
        "Su-24M and MiG-23/27 at Stendal, Su-25 and Mi-24 at Gardelegen and Salzwedel. "
        "<b>Red (NATO NORTHAG):</b> F-15C and E-3A at Wunstorf, F-16 and Phantoms at Celle, Tornado and "
        "A-10 at Fassberg, AH-64 at Wolfsburg. No AIM-120 (restricted by date).</p>"
        "<p>Fronts: Gardelegen - Wolfsburg and Salzwedel - Fassberg. About 100 km of sky between the two "
        "air arms: sweep, escort the Su-24s, and kill the Tornados before they reach Stendal. "
        "Small, fast, mostly air-to-air. Stand-ins and liberties: A-50/Il-78M and USAFE F-15C in theatre, "
        "F-16CM Block 50 for the Block 30, F-4E for the F-4G, M1A2 for the M1.</p>",
        ["https://en.wikipedia.org/wiki/16th_Air_Army", "https://www.scramble.nl/orbats/east-germany/airforce",
         "https://en.wikipedia.org/wiki/Mikoyan_MiG-29"])


def g2():
    c = Campaign("fulcrum_baltic_1989", "Germany CW - Fulcrum Baltic (Laage 1989)", "GermanyCW",
                 datetime.datetime(1989, 7, 4, 10, 45),
                 {"blue": "SOV", "red": "NATO"}, {"blue": "SA-6", "red": "Hawk"},
                 blue_faction="factions/ussr_baltic_1989.json", red_faction="factions/nato_schleswig_1989.json",
                 personality={"blue": "preemptive", "red": "air_offensive"})
    c.airfield("Laage", "blue", "main", fighters("Laage MiG-29") + [sq("AEW&C", "A-50", 2)],
               extras=[("lorad", 12, -50, "SA-10/S-300PS")])
    c.airfield("Tutow", "blue", "light", [
        sq("Strike", "Su-24M Fencer-D", 10, "air-to-ground", "Su-24M Strike Regiment"),
        sq("BARCAP", "MiG-23MLD Flogger-K", 10, "any")])
    c.airfield("Parchim", "blue", "rear", [
        sq("CAS", "Su-25 Frogfoot", 10, "air-to-ground"),
        sq("BAI", "MiG-27K Flogger-J2", 8, "air-to-ground")])
    c.fob("Schwerin", "blue", 53.640, 11.405, [sq("CAS", "Mi-24V Hind-E", 4, "any"),
                                              sq("Air Assault", "Mi-8MTV2 Hip", 4, ["Transport"])], 6, pad_bearing=0)
    c.airfield("Hamburg", "red", "main", [
        sq("BARCAP", "F-15C Eagle", 12, "air-to-air", "USAFE F-15C Detachment"),
        sq("Escort", "F-15C Eagle", 8, "air-to-air"),
        sq("AEW&C", "E-3A", 2), sq("Refueling", "KC-135 Stratotanker", 2)])
    c.airfield("Lubeck", "red", "front", [
        sq("BARCAP", "F-16A", 12, "any", "Danish/Dutch F-16A Wing"),
        sq("SEAD", "F-4E Phantom II", 6, "air-to-ground", "Wild Weasel Flight")])
    c.airfield("Kiel", "red", "rear", [
        sq("Strike", "Tornado IDS", 10, "air-to-ground", "Marineflieger Tornado"),
        sq("BARCAP", "F-4F Phantom II", 10, "any", "Luftwaffe F-4F")])
    c.airfield("Uetersen", "red", "light", [sq("CAS", "A-10A Thunderbolt II", 8, "air-to-ground")])
    c.fob("Ratzeburg", "red", 53.700, 10.800, [sq("CAS", "AH-64A Apache", 6, "any")], 4, pad_bearing=180)
    for a, b in [("Laage", "Tutow"), ("Laage", "Parchim"), ("Parchim", "Schwerin"), ("Schwerin", "Lubeck"),
                 ("Schwerin", "Ratzeburg"), ("Lubeck", "Hamburg"), ("Lubeck", "Kiel"), ("Hamburg", "Uetersen")]:
        c.route(a, b)
    c.write(
        "<p><b>Fulcrum Baltic - a lightweight MiG-29A campaign.</b> Alternative history, "
        "<b>4 July 1989, 10:45.</b> A MiG-29A detachment at <b>Laage</b> (Mecklenburg) covers the Soviet "
        "push along the Baltic coast towards Luebeck and Hamburg. The sea on your right and NATO fighters "
        "ahead: this is the cleanest sweep-and-escort sandbox in the pack.</p>"
        "<p><b>Blue (Soviet):</b> three MiG-29A squadrons and a strike flight at Laage, Su-24M and MiG-23 at "
        "Tutow, Su-25 and MiG-27 at Parchim, helicopters at Schwerin. <b>Red (NATO Schleswig-Holstein):</b> "
        "F-15C and E-3A at Hamburg, Danish/Dutch F-16A at Luebeck, Tornado and F-4F at Kiel, A-10 at "
        "Uetersen. Fronts: Schwerin - Luebeck and Schwerin - Ratzeburg. No AIM-120 (restricted by date).</p>"
        "<p>Liberties: MiG-29 at Laage and A-50/Il-78M are alternative history; NATO jets are reinforcements "
        "by type, not by historical base.</p>",
        ["https://en.wikipedia.org/wiki/16th_Air_Army", "https://en.wikipedia.org/wiki/Mikoyan_MiG-29"])


def s1():
    c = Campaign("fulcrum_bekaa_1989", "Syria - Fulcrum Bekaa (1989)", "Syria",
                 datetime.datetime(1989, 6, 14, 11, 15),
                 {"blue": "SYR", "red": "IAF"}, {"blue": "SA-6", "red": "Hawk"},
                 blue_faction="factions/syria_bekaa_1989.json", red_faction="factions/israel_1989.json",
                 personality={"blue": "umbrella", "red": "air_offensive"})
    c.airfield("Al-Dumayr", "blue", "main", fighters("MiG-29A Squadron", 12) + [
        sq("BARCAP", "MiG-25PD Foxbat-E", 6, "air-to-air", "MiG-25PD Interceptors")],
        extras=[("lorad", 11, -40, "SA-5/S-200")])
    c.airfield("Sayqal", "blue", "rear", [
        sq("BARCAP", "MiG-23MLD Flogger-K", 10, "any"),
        sq("Strike", "Su-22M4 Fitter-K", 10, "air-to-ground"),
        sq("CAS", "Mi-24V Hind-E", 6, "any")])
    c.airfield("Rayak", "blue", "front", [
        sq("TARCAP", FUL, 8, "any", "Rayak Forward Detachment"),
        sq("CAS", "Mi-8MTV2 Hip", 4, "any")])
    c.fob("Joub Jannine", "blue", 33.628, 35.768, [sq("CAS", "Mi-24V Hind-E", 6, "any")], 4, pad_bearing=0)
    c.airfield("Ramat David", "red", "main", [
        sq("BARCAP", "F-15C Eagle", 12, "air-to-air", "Baz F-15C Squadron"),
        sq("Escort", "F-15C Eagle", 8, "air-to-air"),
        sq("BARCAP", "F-16CM Fighting Falcon (Block 50)", 12, "any", "Netz F-16 Squadron"),
        sq("AEW&C", "E-2C Hawkeye", 2)],
        extras=[])
    c.airfield("Rosh Pina", "red", "front", [
        sq("CAS", "F-4E Phantom II", 10, "air-to-ground", "Kurnass F-4E Squadron"),
        sq("SEAD", "F-16A", 6, "air-to-ground")])
    c.airfield("Kiryat Shmona", "red", "light", [sq("CAS", "AH-1W SuperCobra", 8, "any")])
    c.airfield("Megiddo", "red", "rear", [
        sq("Strike", "F-16A", 10, "air-to-ground"),
        sq("Refueling", "KC-135 Stratotanker", 2)])
    c.fob("Khiam", "red", 33.330, 35.605, [sq("Air Assault", "UH-1H Iroquois", 4, ["Transport"])], 4, pad_bearing=180)
    for a, b in [("Sayqal", "Al-Dumayr"), ("Al-Dumayr", "Rayak"), ("Rayak", "Joub Jannine"),
                 ("Joub Jannine", "Khiam"), ("Khiam", "Kiryat Shmona"), ("Kiryat Shmona", "Rosh Pina"),
                 ("Rosh Pina", "Megiddo"), ("Megiddo", "Ramat David")]:
        c.route(a, b)
    c.write(
        "<p><b>Fulcrum Bekaa - a lightweight MiG-29A campaign.</b> Alternative history, "
        "<b>14 June 1989, 11:15.</b> Syria's brand-new MiG-29A regiment (delivered from 1987) is told to "
        "contest the Bekaa Valley, where the Israeli Air Force has owned the sky since 1982. You fly the "
        "<b>MiG-29A</b> from <b>Al-Dumayr</b> or the forward strip at <b>Rayak</b>: first-generation "
        "look-down radar, R-27R and R-73 against F-15C 'Baz' and F-16 'Netz'.</p>"
        "<p><b>Blue (Syria):</b> MiG-29A and MiG-25PD at Al-Dumayr, MiG-23 and Su-22 at Sayqal, SA-5, "
        "SA-6 and SA-3 belts. <b>Red (Israel):</b> F-15C, F-16 and E-2C at Ramat David, F-4E at Rosh Pina, "
        "AH-1 at Kiryat Shmona, Hawk and Chaparral. No AIM-120 and no Python-5: both sides fight with "
        "AIM-7M/R-27R and AIM-9/R-73. Front: Joub Jannine - Khiam, over the Litani and the Lebanon "
        "border. Liberties: the 1989 setting and a Fulcrum duel are hypothetical.</p>",
        ["https://en.wikipedia.org/wiki/Syrian_Air_Force", "https://en.wikipedia.org/wiki/Mikoyan_MiG-29",
         "https://en.wikipedia.org/wiki/Israeli_Air_Force"])


def s2():
    c = Campaign("fulcrum_adana_1998", "Syria - Fulcrum Adana (1998)", "Syria",
                 datetime.datetime(1998, 7, 9, 10, 30),
                 {"blue": "SYR", "red": "TUR"}, {"blue": "SA-6", "red": "Hawk"},
                 blue_faction="factions/syria_adana_1998.json", red_faction="factions/turkey_adana_1998.json",
                 personality={"blue": "umbrella", "red": "air_offensive"})
    c.airfield("Aleppo", "blue", "main", [   # only 23 parking spots: three smaller squadrons
        sq("BARCAP", FUL, 8, "any", "Aleppo MiG-29A 1st Squadron"),
        sq("Escort", FUL, 6, "air-to-air", "Aleppo MiG-29A 2nd Squadron"),
        sq("BAI", FUL, 4, "air-to-ground", "Aleppo MiG-29A Strike Flight")],
               extras=[("lorad", 11, -40, "SA-5/S-200")])
    c.airfield("Minakh", "blue", "front", [
        sq("TARCAP", FUL, 8, "any", "Minakh Forward Squadron"),
        sq("CAS", "Mi-24V Hind-E", 6, "any")])
    c.airfield("Abu al-Duhur", "blue", "rear", [
        sq("BARCAP", "MiG-23MLD Flogger-K", 10, "any"),
        sq("Strike", "Su-22M4 Fitter-K", 10, "air-to-ground"),
        sq("BARCAP", "MiG-21bis Fishbed-N", 8, "any")])
    c.airfield("Incirlik", "red", "main", [
        sq("BARCAP", "F-16CM Fighting Falcon (Block 50)", 12, "air-to-air", "Viper Squadron (Incirlik)"),
        sq("Escort", "F-16CM Fighting Falcon (Block 50)", 8, "air-to-air"),
        sq("Refueling", "KC-135 Stratotanker", 2)])
    c.airfield("Gaziantep", "red", "front", [
        sq("CAS", "F-4E Phantom II", 8, "air-to-ground", "F-4E 2020 Squadron"),
        sq("SEAD", "F-4E-45MC Phantom II", 6, "air-to-ground")])
    c.airfield("Adana Sakirpasa", "red", "rear", [
        sq("Strike", "F-16CM Fighting Falcon (Block 50)", 10, "air-to-ground", "Viper Strike Squadron"),
        sq("Transport", "C-130", 4)])
    c.airfield("Hatay", "red", "light", [sq("CAS", "AH-1W SuperCobra", 6, "any")])
    c.fob("Kilis", "red", 36.718, 37.115, [sq("Air Assault", "UH-60A", 4, ["Transport"])], 4, pad_bearing=0)
    for a, b in [("Aleppo", "Abu al-Duhur"), ("Aleppo", "Minakh"), ("Minakh", "Kilis"), ("Kilis", "Gaziantep"),
                 ("Gaziantep", "Incirlik"), ("Incirlik", "Adana Sakirpasa"), ("Incirlik", "Hatay"),
                 ("Abu al-Duhur", "Hatay")]:
        c.route(a, b)
    c.write(
        "<p><b>Fulcrum Adana - a lightweight MiG-29A campaign.</b> Alternative history, "
        "<b>9 July 1998, 10:30.</b> Turkey's Adana ultimatum is ignored; the border war nobody expected "
        "starts in broad daylight. Syria's MiG-29A squadrons have moved up to <b>Aleppo</b> and <b>Minakh</b>. You face "
        "the Turkish Air Force's F-16C Vipers and F-4E Phantoms: numerically even, but your radar and R-73 "
        "are worth a fair fight.</p>"
        "<p><b>Blue (Syria):</b> MiG-29A at Aleppo and Minakh, MiG-23 and Su-22 at Abu al-Duhur, SA-2/3/5/6. "
        "<b>Red (Turkey):</b> F-16C at Incirlik, F-4E at Gaziantep, strike Vipers at Adana, helicopters at "
        "Hatay and Kilis. No AIM-120 on either side (restricted by date; Turkey's AIM-120s come later). "
        "Fronts: Minakh - Kilis and Abu al-Duhur - Hatay. Hypothetical; the real ultimatum was in "
        "October 1998, moved to July here for clear summer weather.</p>",
        ["https://en.wikipedia.org/wiki/Adana_Agreement", "https://en.wikipedia.org/wiki/Syrian_Air_Force",
         "https://en.wikipedia.org/wiki/Turkish_Air_Force"])


def c1():
    c = Campaign("fulcrum_black_sea_1989", "Caucasus - Fulcrum Black Sea (1989)", "Caucasus",
                 datetime.datetime(1989, 6, 9, 11, 30),
                 {"blue": "SOV", "red": "NATO"}, {"blue": "SA-6", "red": "Hawk"},
                 blue_faction="factions/ussr_transcaucasus_1989.json",
                 red_faction="factions/nato_black_sea_1989.json",
                 personality={"blue": "preemptive", "red": "air_offensive"},
                 carrier_names={"NATO Task Force CV": {"preferred_name": "CV-59 Forrestal",
                                                        "preferred_type": "CV-59 Forrestal"}})
    c.airfield("Senaki-Kolkhi", "blue", "main", fighters("Senaki MiG-29A") + [sq("AEW&C", "A-50", 2)],
               extras=[("lorad", 11, -40, "SA-10/S-300PS")])
    c.airfield("Kutaisi", "blue", "rear", [
        sq("Strike", "Su-24M Fencer-D", 10, "air-to-ground"),
        sq("BARCAP", "MiG-23MLD Flogger-K", 10, "any"),
        sq("CAS", "Su-25 Frogfoot", 8, "air-to-ground")])
    c.airfield("Sukhumi-Babushara", "blue", "light", [sq("CAS", "Mi-24V Hind-E", 6, "any")])
    c.fob("Samtredia", "blue", 42.155, 42.340, [sq("Air Assault", "Mi-8MTV2 Hip", 4, ["Transport"])], 4, pad_bearing=0)
    c.airfield("Kobuleti", "red", "main", [
        sq("BARCAP", "F-16CM Fighting Falcon (Block 50)", 12, "any", "Task Force Viper"),
        sq("Escort", "F-15C Eagle", 8, "air-to-air", "Task Force Eagle"),
        sq("CAS", "F-4E Phantom II", 8, "air-to-ground"),
        sq("AEW&C", "E-3A", 2), sq("Refueling", "KC-135 Stratotanker", 2)],
        extras=[("factory", 6.5, 170), ("motorpool", 4.6, -160)])
    c.airfield("Batumi", "red", "light", [
        sq("CAS", "A-10A Thunderbolt II", 6, "air-to-ground"),
        sq("Air Assault", "UH-60A", 4, ["Transport"])])
    c.fob("Poti", "red", 42.160, 41.735, [sq("CAS", "AH-64A Apache", 6, "any")], 6, pad_bearing=90)
    c.tweak.update({"SOV SHORAD Sukhumi-Babushara": (90, 2.0), "NATO EWR Kobuleti": (80, 10.0),
                    "NATO AAA Batumi": (120, 1.8)})
    c.carrier("NATO Task Force CV", "red", 41.60, 40.20, [
        sq("BARCAP", "F-14A Tomcat (Block 135-GR Late)", 12, "air-to-air", "Tomcat Squadron"),
        sq("Strike", "F/A-18C Hornet (Lot 20)", 12, "air-to-ground", "Hornet Squadron"),
        sq("AEW&C", "E-2C Hawkeye", 2),
        sq("Refueling", "S-3B Tanker", 2)])
    for a, b in [("Senaki-Kolkhi", "Kutaisi"), ("Senaki-Kolkhi", "Sukhumi-Babushara"), ("Kutaisi", "Samtredia"),
                 ("Senaki-Kolkhi", "Poti"), ("Samtredia", "Kobuleti"), ("Poti", "Kobuleti"),
                 ("Kobuleti", "Batumi")]:
        c.route(a, b)
    c.write(
        "<p><b>Fulcrum Black Sea - a lightweight MiG-29A campaign.</b> Alternative history, "
        "<b>9 June 1989, 11:30.</b> A NATO task force has seized <b>Batumi</b> and <b>Kobuleti</b> in a "
        "coup de main and parked a carrier battle group off the coast. The Soviet 34th Air Army answers "
        "from <b>Senaki</b>. You fly the <b>MiG-29A</b>: F-14 Tomcats, F-15 Eagles and F-16 Vipers over "
        "the Black Sea against a regiment of Fulcrums that would never have been this lucky.</p>"
        "<p><b>Blue (USSR):</b> three MiG-29A squadrons plus a strike flight and an A-50 at Senaki, Su-24M "
        "and MiG-23 at Kutaisi, Mi-24 at Sukhumi. <b>Red (NATO Black Sea Task Force):</b> F-16C, F-15C, F-4E, "
        "E-3A at Kobuleti, A-10 at Batumi, the carrier Forrestal (F-14A, F/A-18C, E-2C), AH-64 at Poti. "
        "Fronts: Senaki - Poti and Samtredia - Kobuleti. No AIM-120 (restricted by date).</p>"
        "<p>Pure fiction; the carrier stands in for a task force that could not enter the Black Sea "
        "under the Montreux Convention.</p>",
        ["https://en.wikipedia.org/wiki/Montreux_Convention_Regarding_the_Regime_of_the_Straits",
         "https://en.wikipedia.org/wiki/Mikoyan_MiG-29", "https://en.wikipedia.org/wiki/USS_Forrestal"])


def c2():
    c = Campaign("fulcrum_georgia_2008", "Caucasus - Fulcrum Georgia (2008 what-if)", "Caucasus",
                 datetime.datetime(2008, 8, 8, 11, 0),
                 {"blue": "GEO", "red": "RUS"}, {"blue": "SA-11", "red": "SA-11"},
                 blue_faction="factions/georgia_2008_fulcrum.json", red_faction="factions/russia_2008_fulcrum.json",
                 budget={"blue": 2200, "red": 2200}, income={"blue": 1.2, "red": 1.0},
                 personality={"blue": "umbrella", "red": "air_offensive"})
    c.airfield("Vaziani", "blue", "main", fighters("Georgian Air Force 1st Fulcrum", 10),
               extras=[("merad", 12, 55, "SA-3/S-125")])
    c.airfield("Kutaisi", "blue", "rear", [
        sq("BARCAP", FUL, 10, "any", "Georgian Air Force 2nd Fulcrum"),
        sq("CAS", "Su-25 Frogfoot", 8, "air-to-ground"),
        sq("BAI", "L-39ZA Albatros", 6, "air-to-ground")])
    c.airfield("Senaki-Kolkhi", "blue", "front", [
        sq("CAS", "Mi-24V Hind-E", 6, "any"),
        sq("Air Assault", "UH-1H Iroquois", 6, ["Transport"])])
    c.fob("Gori", "blue", 41.985, 44.100, [sq("CAS", "Mi-24P Hind-F", 4, "any")], 4, pad_bearing=0)
    c.fob("Zugdidi", "blue", 42.508, 41.875, [sq("Air Assault", "Mi-8MTV2 Hip", 4, ["Transport"])], 4, pad_bearing=90)
    c.airfield("Mozdok", "red", "rear", [
        sq("Strike", "Su-24M Fencer-D", 10, "air-to-ground", "Su-24M Strike Regiment"),
        sq("CAS", "Su-25 Frogfoot", 10, "air-to-ground", "368th Assault Aviation Regiment"),
        sq("AEW&C", "A-50", 2), sq("Refueling", "IL-78M", 2)],
        extras=[("lorad", 11, 30, "SA-10/S-300PS")])
    c.airfield("Beslan", "red", "main", [
        sq("BARCAP", "Su-27 Flanker-B", 12, "any", "4th Air Army Flankers"),
        sq("Air Assault", "Mi-8MTV2 Hip", 4, ["Transport"])])
    c.airfield("Nalchik", "red", "front", [
        sq("BARCAP", "MiG-29S Fulcrum-C", 10, "any", "Russian 4th Army Fulcrum-C")])
    c.airfield("Gudauta", "red", "light", [
        sq("CAS", "Su-25 Frogfoot", 8, "air-to-ground"), sq("CAS", "Mi-24P Hind-F", 4, "any")])
    c.fob("Tskhinvali", "red", 42.228, 43.968, [sq("CAS", "Mi-24V Hind-E", 4, "any")], 4, pad_bearing=90)
    c.fob("Java", "red", 42.398, 43.928, [sq("Air Assault", "Mi-8MTV2 Hip", 4, ["Transport"])], 4, pad_bearing=90)
    c.fob("Ochamchire", "red", 42.715, 41.470, [], 4, pad_bearing=90)
    c.tweak.update({"RUS SHORAD Gudauta": (20, 2.2)})
    for a, b in [("Vaziani", "Gori"), ("Gori", "Kutaisi"), ("Kutaisi", "Senaki-Kolkhi"), ("Senaki-Kolkhi", "Zugdidi"),
                 ("Gori", "Tskhinvali"), ("Tskhinvali", "Java"), ("Java", "Beslan"), ("Beslan", "Mozdok"),
                 ("Beslan", "Nalchik"), ("Zugdidi", "Ochamchire"), ("Ochamchire", "Gudauta")]:
        c.route(a, b)
    c.write(
        "<p><b>Fulcrum Georgia - a lightweight MiG-29A campaign.</b> What-if, "
        "<b>8 August 2008, 11:00.</b> In this version of history Georgia bought a regiment of second-hand "
        "<b>MiG-29A</b> 'Fulcrums' from Ukraine and Poland. The Russian 58th Army pours through the Roki "
        "Tunnel and the Su-27, MiG-29S and Su-24M of the 4th Air Army cross the Caucasus. You are the "
        "outnumbered defender: stop the strike packages, protect Gori and the Kutaisi-Senaki corridor.</p>"
        "<p><b>Blue (Georgia):</b> two MiG-29A regiments at Vaziani and Kutaisi, Su-25 and L-39 for attack, "
        "Mi-24 and Buk-M1, Osa and S-125 air defence. <b>Red (Russia):</b> Su-27 at Beslan, MiG-29S at "
        "Nalchik, Su-24M, Su-25 and an A-50 at Mozdok, an S-300PS at Mozdok and Buk at Java. "
        "Fronts: Gori - Tskhinvali and Zugdidi - Ochamchire. Georgia never had any MiG-29: this is a "
        "deliberately unfair fight, designed for the Fulcrum to shine.</p>",
        ["https://en.wikipedia.org/wiki/Russo-Georgian_War",
         "https://en.wikipedia.org/wiki/Order_of_battle_of_the_Russo-Georgian_War"])


if __name__ == "__main__":
    which = sys.argv[1:] or ["g1", "g2", "s1", "s2", "c1", "c2"]
    for w in which:
        globals()[w]()
