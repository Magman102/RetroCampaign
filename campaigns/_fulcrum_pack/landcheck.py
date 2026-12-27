"""Checks every spec objective and FOB against Retribution's landmap (land / exclusion / sea)."""
import json, math, os, pickle, sys
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RET = os.path.join(ROOT, "dcs-retribution-dev")
sys.path.insert(0, RET)
os.chdir(RET)
import shapely as shp
from dcs.terrain import Caucasus, GermanyColdWar, Syria
from game.theater.landmap import poly_contains

TER = {"Caucasus": (Caucasus, "caucasus", "Caucasus.json"), "GermanyCW": (GermanyColdWar, "germanycw", "GermanyColdWar.json"),
       "Syria": (Syria, "syria", "Syria.json")}
APD = os.path.join(ROOT, r".claude\skills\retribution-campaign-maker\data\airports")


def offset(lat, lon, brg, km):
    R = 6371.0
    b = math.radians(brg)
    la1, lo1 = math.radians(lat), math.radians(lon)
    la2 = math.asin(math.sin(la1) * math.cos(km / R) + math.cos(la1) * math.sin(km / R) * math.cos(b))
    lo2 = lo1 + math.atan2(math.sin(b) * math.sin(km / R) * math.cos(la1), math.cos(km / R) - math.sin(la1) * math.sin(la2))
    return math.degrees(la2), math.degrees(lo2)


for cid in sys.argv[1:]:
    spec = yaml.safe_load(open(os.path.join(ROOT, "campaigns", cid, cid + ".spec.yaml"), encoding="utf-8"))
    th = spec["campaign"]["theater"]
    cls, folder, apf = TER[th]
    terrain = cls()
    lm = pickle.load(open(os.path.join(RET, "resources", "theaters", folder, "landmap.p"), "rb"))
    ap = {a["name"]: (a["lat"], a["lon"]) for a in json.load(open(os.path.join(APD, apf), encoding="utf-8"))}
    pos = {a["airport"]: ap[a["airport"]] for a in spec["airfields"]}
    for f in spec.get("fobs", []):
        pos[f["name"]] = tuple(f["at"])
    for c in spec.get("carriers", []):
        pos[c["name"]] = tuple(c["at"])
    bad = []

    def ok(lat, lon):
        p = terrain.projection if False else None
        pt = __import__("dcs.mapping", fromlist=["Point"]).Point.from_latlng(__import__("dcs.mapping", fromlist=["LatLng"]).LatLng(lat, lon), terrain)
        inc = poly_contains(pt.x, pt.y, lm.inclusion_zones)
        exc = any(poly_contains(pt.x, pt.y, z) for z in lm.exclusion_zones.geoms)
        sea = any(poly_contains(pt.x, pt.y, z) for z in lm.sea_zones.geoms)
        return inc, exc, sea

    for o in spec["objectives"]:
        at = o["at"]
        if isinstance(at, dict):
            la, lo = pos[at["near"]]
            la, lo = offset(la, lo, at["bearing"], at["km"])
        else:
            la, lo = at
        inc, exc, sea = ok(la, lo)
        water_ok = o["type"] in ("ship", "oil")
        if (not inc or exc or sea) and not water_ok:
            bad.append((o["name"], o["type"], round(la, 4), round(lo, 4), "NOT-LAND" if not inc else "", "EXCL" if exc else "", "SEA" if sea else ""))
    for n, (la, lo) in pos.items():
        if n in [c["name"] for c in spec.get("carriers", [])]:
            inc, exc, sea = ok(la, lo)
            print(f"  carrier {n} on land={inc}, sea={sea}")
    for f in spec.get("fobs", []):
        inc, exc, sea = ok(*f["at"])
        if not inc or exc or sea:
            bad.append((f["name"], "FOB", *f["at"], "NOT-LAND" if not inc else "", "EXCL" if exc else "", "SEA" if sea else ""))
    print(cid, "objectives checked:", len(spec["objectives"]), "problems:", len(bad))
    for b in bad:
        print("   ", b)
