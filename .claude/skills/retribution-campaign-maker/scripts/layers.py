"""Campaign density: measure a spec against the campaigns that play well, and propose the
missing layers as spec lines (never edits the spec).

    python layers.py check SPEC.yaml            density report vs the targets for its performance
    python layers.py plan SPEC.yaml [--side red|blue|both] [--only belt,rear,coast]

Why (campaigns/_compare/comparison.md, 2026-12-01): the campaigns Magman102 enjoys are DENSE and
DEEP - "The Falcon Went Over The Mountain": 10 bases, 217 objectives (22 per base), half of
them more than 15 km from any base, 52 SAM sites in an 83-link IADS, 58 armour groups, Scud
and coastal sites; "Operation Blackball": an island war, 113 objectives, carriers and LHAs on
both sides, shipping lanes round the coast, warships, oil platforms, 18 missile/coastal
sites. The skill used to build WIDE and SHALLOW: 15-23 bases, 2-6 objectives each, all
within 4 km of a base. These rules and the planner close that gap.

Placement (2026-12-01, measured in Falcon, Blackball and Scenic Route Merged; best-practices.md
"Armour, EWR and missile placement"):
  - ARMOUR stands beside the supply roads (Blackball 24 of 25 within 1 km of a route, median
    200 m; Falcon 48 of 58 within 3 km; Scenic Merge 43 of 48 within 3 km), on the road
    approaches into the bases - the first ~15 km of road out of each base, small clusters
    of 2-3 groups 0.5-1.5 km apart - plus groups further along the front roads. When the
    players push up a road the front reaches them there and they join the fight.
  - EWRs are spread 30-100 km apart per side (Falcon 41, Blackball 37, Scenic 98), off the
    roads, on high ground, 15+ km behind the front.
  - MISSILE (Scud) sites sit deep and off the roads (median 6-33 km from any route), 15-35 km
    behind their base, 50-100 km behind the front, 25-40 km apart, all facing the enemy, with
    enemy bases in range (110-200 km in the references; Scud-B reaches ~300 km).

Layers the planner proposes (each objective still nearest its own side's base, as
Retribution assigns objectives to the nearest base):
  - roads: ARMOUR beside every route's road (roads.py line): a cluster at each base's road
           exit (front routes 3 groups, rear routes 1) and 2 more 30 % along each front road,
           facing along the road toward the other end.
  - belt:  along every front route, 20-40 % of the way from the own base toward the enemy:
           medium-range SAMs, SHORAD and AAA, offset either side of the axis.
  - rear:  behind each side's bases (away from the front): long-range SAMs, EWRs (highest
           ground, spread apart), ammo, missile sites (deep, off road, spread apart; when the
           faction has missiles) and armour at REAL DCS army bases
           (scenery.py bases), power / HQ / fuel at real DCS infrastructure sites
           (scenery.py sites).
  - interior: the ground more than 15 km from every base (Falcon: 44 % of its objectives):
           the biggest REAL DCS sites there - army bases (armour garrison + their HQ),
           power stations, industry, fuel farms, depots, radio sites (scenery.py sites) -
           until the interior share reaches the target.
  - coast: where a side's base is near the sea: a coastal missile site on the shore, a
           warship group and an oil platform offshore (when the faction can have them).
SAMs go on DCS's own prepared SAM sites where the side has a free one in reach
(sam_emplacements.py: Syria, Sinai), else on a site of the owner's SAM template mission; nothing
else ever stands on a prepared one, and `check` names every FOB or
target on one and every SAM beside a free one (`sam_emplacements.py snap` moves those). The
builder moves the rest to clear ground (site_check); give SAMs/EWRs `iads: [power/comms]` links.

Era and scale (2026-12-04, from building and ranking Sinai Skyhawk 1973 against 81 campaigns):
  - SAM types follow the FACTION: no long-range SAM when its presets have none (a 1973 SA-2
    is a medium-range `merad` with `system:`), AAA instead of SHORAD when it has no SHORAD
    preset; labels name the system ("SA-2 Kibrit", not "SAM-L Kibrit").
  - ships, oil platforms and coastal missile sites only by OPEN sea (most of a ring of points
    8 km out is water), never in a canal, lake or river.
  - per-side targets grow with the base count, but armour at most 2x and missiles 1.5x (a
    42-base campaign asked for 146 armour groups); no armour on deep-rear roads (both ends
    120+ km from every front).
  - names drop " Air Base"/" International Airport"..., and use the prefix the spec already
    uses for that side (IDF/EGY), else BLUE/RED.
  - with advanced_iads, each proposed SAM/EWR gets `iads:` links to the nearest power and
    comms/command node of its side.
  - check also warns about player transit (blue attack squadrons more than 150 km, helicopters
    60 km, from the front), lopsided fighter numbers (over 2:1) and IADS nodes with too many
    sites or links longer than 80 km, and counts the dormant rear bases.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402
import airport_cache  # noqa: E402
import targets  # noqa: E402
from targets import (BASE_KEEP_KM, DEFENCE_TYPES, OWNER_MARGIN_KM, STRIKE_CLEAR_KM,  # noqa: E402
                     STRIKE_SPACING_KM, STRIKE_TYPES)

#: per performance level (0-3): what a campaign should reach. From the comparison: shipped
#: median 8 objectives/base, Blackball 11, Falcon 22; Falcon 32 MR/LR SAMs, shipped median 11.
#: Any campaign size is fine (no base or route limit): the per-side SAM / EWR / armour / missile
#: numbers are for a campaign of ref_bases bases and grow with the base count (side_scale).
TARGETS = {
    0: {"missile_side": 1, "obj_per_base": 8, "objectives": 60, "mrlr_sam_side": 4, "ewr_side": 2, "armor_side": 6,
        "interior_share": 0.20, "ref_bases": 10},
    1: {"missile_side": 3, "obj_per_base": 12, "objectives": 110, "mrlr_sam_side": 7, "ewr_side": 4, "armor_side": 12,
        "interior_share": 0.30, "ref_bases": 12},
    2: {"missile_side": 4, "obj_per_base": 18, "objectives": 170, "mrlr_sam_side": 12, "ewr_side": 6, "armor_side": 20,
        "interior_share": 0.40, "ref_bases": 14},
    3: {"missile_side": 6, "obj_per_base": 22, "objectives": 220, "mrlr_sam_side": 16, "ewr_side": 8, "armor_side": 28,
        "interior_share": 0.45, "ref_bases": 16},
}
#: what the planner keeps first when it trims to the budget
PRIORITY = {"interior": 1, "merad": 0, "merad_west": 0, "lorad": 0, "lorad_west": 0, "ewr": 1, "armor": 2, "shorad": 3,
            "shorad_west": 3, "scenery": 4, "missile": 4, "coastal": 4, "aaa": 5, "ammo": 6, "ship": 7, "oil": 8}
SAMS = ("lorad", "lorad_west", "merad", "merad_west", "shorad", "shorad_west")
MRLR = SAMS[:4]
INTERIOR_KM = 15.0
#: placement rules (see the docstring): armour within this of a route road
ARMOUR_ROAD_KM = 1.0
ARMOUR_ROAD_SHARE = 0.6
EWR_SPACING_KM = 30.0
EWR_FRONT_KM = 15.0
MISSILE_FRONT_KM = 40.0
MISSILE_SPACING_KM = 20.0
MISSILE_RANGE_KM = 280.0   # Scud-B ~300 km; keep enemy bases inside it
MISSILE_ROAD_KM = 2.0
#: no stacking: armour this far from any other armour group, anything this far from any other
#: objective (km; the footprint clearance only). Routes out of one base share their first km of
#: road, and a second plan run would land on the first run's spots. Armour was 0.6 km: the
#: campaigns Magman102 likes have a median 1.1 km (Blackball) and 1.5 km (Falcon) between armour
#: groups, Steel Crescent had 32 pairs under 1 km (ideas Doc 2026-12-29). Strike targets keep
#: their own gameplay spacing (targets.py STRIKE_SPACING_KM / STRIKE_CLEAR_KM).
ARMOUR_SPACING_KM = 1.2
OBJECTIVE_SPACING_KM = 0.3
#: armour of a base-exit cluster steps out along its road, this far from the route end (km)
#: (it stood side by side, 0.8 km apart)
EXIT_STEPS_KM = (1.0, 2.5, 4.0)
#: the rear layer's infrastructure: real sites this far from the airfield (km), never the
#: airfield's own tanks and tower (ideas Doc idea 1)
REAR_SITE_KM = (8.0, 30.0)
#: an army base's ammo depot stands apart from the barracks, by a road (field ammo dumps sat
#: away from the garrison): this far from it (km) and this close to a supply road
AMMO_APART_KM = (3.0, 8.0)
AMMO_ROAD_KM = 1.0
#: an airfield's own buildings: never a rear-layer HQ (KDP = the control tower)
AIRFIELD_TYPES_RX = re.compile(r"^KDP|AIR_BASE_TOWER|AIRFIELDS_BUILDING|AIRBASE_|BATUMI_KDP|_KDP|FIRE_STATION|"
                               r"US_AFB_|SAFSHUNGAR|^UKRYTIE|AVIASHTAB", re.I)
#: a strategic or operational target gets this much air defence near it (targets.py defended)
GUARD_KM = (1.5, 2.5)
#: bridges per side on the supply roads in the tactical band, at most
BRIDGES_SIDE = 4
#: the interior layer's picks: at most this share more than 100 km behind the front, and this
#: share strategic (power plants, industry)
DEEP_SHARE = 0.15
STRATEGIC_SHARE = 0.4
#: the per-side targets grow with the base count, but not past these factors (a 42-base
#: Sinai asked for 146 armour groups: too many units for the frame rate, mostly idle)
MAX_SCALE = {"armor_side": 2.0, "missile_side": 1.5}
#: no armour on a road whose both ends are this far from every front
DEEP_REAR_KM = 120.0
#: player transit (blue = player): attack squadrons this far from the front spend the
#: mission flying there (Sinai: A-4s at Ramat David 27 min each way at 420 kt)
TRANSIT_FIXED_KM = 150.0
TRANSIT_HELO_KM = 60.0
DORMANT_KM = 150.0
FIGHTER_RATIO = 2.0
IADS_FANOUT = 12
IADS_LINK_KM = 80.0
ATTACK_TASKS = {"cas", "bai", "strike", "sead", "dead", "anti-ship", "oca/runway", "oca/aircraft", "armed recon"}
FIGHTER_TASKS = {"barcap", "tarcap", "escort", "fighter sweep", "intercept", "sweep"}
HELO_RX = re.compile(r"^(UH-|AH-|CH-|MH-|SH-|HH-|OH-|Mi-|Ka-|SA342|Bo-?105|Lynx|Hughes|Gazelle|Puma|Super Puma)", re.I)
#: faction preset / unit names -> SAM class (Retribution's lorad / merad / shorad)
LORAD_RX = re.compile(r"\b(sa-5|s-200|sa-10|s-300|sa-12|sa-20|s-400|sa-21|sa-23|patriot|nike|hq-9)\b", re.I)
MERAD_RX = re.compile(r"\b(sa-2|s-75|sa-3|s-125|sa-6|kub|sa-11|buk|sa-17|hawk|nasams|bloodhound|sa-4)\b", re.I)
SHORAD_RX = re.compile(r"\b(sa-8|osa|sa-9|sa-13|strela|sa-15|tor|sa-19|tunguska|roland|rapier|chaparral|"
                       r"avenger|linebacker|gepard|hq-7|sa-22|pantsir|crotale)\b", re.I)
NAME_SUFFIXES = (" International Airport", " Intl Airport", " Air Base", " Airbase", " Airfield", " Airport",
                 " Air Station")
#: air-defence doctrine (best-practices.md "Air defence layers by doctrine", Magman102 2026-12-18):
#: a side's medium/long-range SAMs at least SAM_SPACING_KM apart (their rings overlap but no
#: two stand in one footprint) and SAM_FRONT_KM+ behind the front (closer is the enemy's gun
#: range, and the ring reaches deep over the enemy's bases); only SHORAD and guns go closer.
SAM_SPACING_KM = 12.0
SAM_FRONT_KM = 10.0
#: a SAM moves this far onto one of DCS's prepared SAM sites (sam_emplacements.py), and one this
#: close to a site's middle already stands on it
SAM_SITE_KM = 15.0
SAM_ON_SITE_KM = 0.4


def _xy(la: float, lo: float, la0: float) -> tuple[float, float]:
    return lo * 111.3 * math.cos(math.radians(la0)), la * 110.6


def line_km(line: list) -> list[float]:
    """Cumulative km along a [(lat, lon)] polyline."""
    out = [0.0]
    for (a, b), (c, d) in zip(line, line[1:]):
        out.append(out[-1] + km(a, b, c, d))
    return out


def point_along(line: list, cum: list, at_km: float) -> tuple[float, float, float]:
    """(lat, lon, bearing of the road there) at_km along the polyline."""
    at_km = max(0.0, min(cum[-1], at_km))
    for k in range(1, len(line)):
        if cum[k] >= at_km:
            seg = cum[k] - cum[k - 1] or 1e-9
            t = (at_km - cum[k - 1]) / seg
            (a, b), (c, d) = line[k - 1], line[k]
            return a + t * (c - a), b + t * (d - b), bearing(a, b, c, d)
    (a, b), (c, d) = line[-2], line[-1]
    return c, d, bearing(a, b, c, d)


def dist_to_line(la: float, lo: float, line: list) -> float:
    """km from a point to a [(lat, lon)] polyline."""
    px, py = _xy(la, lo, la)
    best = 1e18
    for (a, b), (c, d) in zip(line, line[1:]):
        ax, ay = _xy(a, b, la)
        bx, by = _xy(c, d, la)
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / ((dx * dx + dy * dy) or 1e-12)))
        best = min(best, math.hypot(px - ax - t * dx, py - ay - t * dy))
    return best


def dist_to_roads(S: dict, la: float, lo: float) -> Optional[float]:
    if not S["roads"]:
        return None
    return min(dist_to_line(la, lo, ln) for ln in S["roads"].values())


def km(a: float, b: float, c: float, d: float) -> float:
    return math.hypot((a - c) * 110.6, (b - d) * 111.3 * math.cos(math.radians(a)))


def move(la: float, lo: float, bearing_deg: float, dist_km: float) -> tuple[float, float]:
    b = math.radians(bearing_deg)
    return (la + dist_km * math.cos(b) / 110.6, lo + dist_km * math.sin(b) / (111.3 * math.cos(math.radians(la))))


def bearing(a: float, b: float, c: float, d: float) -> float:
    return math.degrees(math.atan2((d - b) * 111.3 * math.cos(math.radians(a)), (c - a) * 110.6)) % 360


# ------------------------------------------------------------------ spec reading
def read_spec(path: Path) -> dict[str, Any]:
    import yaml

    spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    c = spec["campaign"]
    theater = c["theater"]
    aps = {a["name"]: a for a in airport_cache.load(theater)}
    bases: dict[str, dict] = {}
    squadrons: list[dict] = []

    def sqns(base: str, side: str, entry: dict) -> None:
        for q in entry.get("squadrons") or []:
            ac = q.get("aircraft") or []
            squadrons.append({"base": base, "side": side, "primary": str(q.get("primary", "")),
                              "aircraft": str(ac[0] if isinstance(ac, list) and ac else ac),
                              "size": int(q.get("size") or 0), "name": q.get("name") or ""})

    for a in spec.get("airfields", []):
        ap = aps.get(str(a["airport"]))
        if ap:
            bases[ap["name"]] = {"lat": ap["lat"], "lon": ap["lon"], "side": str(a["side"]), "kind": "airfield"}
            sqns(ap["name"], str(a["side"]), a)
    for f in spec.get("fobs", []):
        at = f.get("at")
        if isinstance(at, (list, tuple)):
            bases[f["name"]] = {"lat": float(at[0]), "lon": float(at[1]), "side": str(f["side"]), "kind": "fob",
                                "military": bool(f.get("military"))}
            sqns(f["name"], str(f["side"]), f)
    for kind in ("carriers", "lhas"):
        for s in spec.get(kind, []):
            at = s.get("at")
            if isinstance(at, (list, tuple)):
                bases[s["name"]] = {"lat": float(at[0]), "lon": float(at[1]), "side": str(s["side"]), "kind": kind[:-1]}
                sqns(s["name"], str(s["side"]), s)

    def at_ll(at) -> Optional[tuple[float, float]]:
        if isinstance(at, (list, tuple)) and len(at) == 2:
            return float(at[0]), float(at[1])
        if isinstance(at, dict) and "lat" in at:
            return float(at["lat"]), float(at["lon"])
        if isinstance(at, dict) and at.get("near") in bases:
            b = bases[at["near"]]
            return move(b["lat"], b["lon"], float(at.get("bearing", 0)), float(at.get("km", 3)))
        return None

    objs = []
    for o in spec.get("objectives", []):
        ll = at_ll(o.get("at"))
        if ll:
            objs.append({"type": str(o.get("type")).lower(), "name": o.get("name", ""), "side": str(o.get("side", "red")),
                         "lat": ll[0], "lon": ll[1], "category": o.get("category"), "iads": o.get("iads"),
                         "fixed": bool(o.get("fixed")), "system": o.get("system")})
    routes = []
    for r in spec.get("routes", []):
        a, b = (r[0], r[1]) if isinstance(r, (list, tuple)) else (r.get("from"), r.get("to"))
        if a in bases and b in bases:
            routes.append((a, b))
    fronts = [(a, b) for a, b in routes if {bases[a]["side"], bases[b]["side"]} == {"blue", "red"}]
    # the road line of each route (roads.py: <id>.roads.json beside the spec), from -> to
    roads: dict[tuple[str, str], list] = {}
    rp = path.parent / f"{c['id']}.roads.json"
    if rp.is_file():
        for e in json.loads(rp.read_text(encoding="utf-8")).values():
            ln = [(float(q[0]), float(q[1])) for q in (e.get("line") or [])]
            if len(ln) >= 2 and ((e.get("from"), e.get("to")) in routes or (e.get("to"), e.get("from")) in routes):
                roads[(e["from"], e["to"])] = ln  # only the spec's routes (the cache keeps old ones)
    # where the fronts start: the middle of each front road (or of the straight line)
    front_pts = []
    for a, b in fronts:
        ln = roads.get((a, b)) or (roads.get((b, a)) or [])[::-1]
        if ln:
            cum = line_km(ln)
            la, lo, _ = point_along(ln, cum, cum[-1] / 2)
            front_pts.append((la, lo))
        else:
            front_pts.append(((bases[a]["lat"] + bases[b]["lat"]) / 2, (bases[a]["lon"] + bases[b]["lon"]) / 2))
    return {"spec": spec, "theater": theater, "perf": int(c.get("performance", 1)), "bases": bases, "objs": objs,
            "routes": routes, "fronts": fronts, "advanced_iads": bool(c.get("advanced_iads")), "path": path,
            "roads": roads, "front_pts": front_pts, "squadrons": squadrons}


def owner(S: dict, la: float, lo: float, naval: bool = False) -> tuple[str, str, float]:
    best = None
    for n, b in S["bases"].items():
        if b["kind"] in ("carrier", "lha") and not naval:
            continue
        d = km(la, lo, b["lat"], b["lon"])
        if best is None or d < best[2]:
            best = (n, b["side"], d)
    return best


def faction_caps(S: dict, side: str) -> dict[str, bool]:
    """What the side's faction can field (custom json beside the spec; stock names: assume yes)."""
    f = S["spec"].get("factions", {}).get(side)
    data = None
    if isinstance(f, str) and f.lower().endswith(".json"):
        p = (S["path"].parent / f)
        if p.is_file():
            data = json.loads(p.read_text(encoding="utf-8"))
    if data is None:
        return {"missiles": True, "naval": True, "coastal": True, "known": False,
                "lorad": True, "merad": True, "shorad": True}
    groups = [str(g) for g in data.get("preset_groups") or []]
    presets = " ".join(groups).lower()
    units = " ".join(str(u) for u in (data.get("air_defense_units") or []))

    def first(rx):
        """The faction's first preset of that class (its name, for `system:`), True when only a
        unit of the class is listed, False when it has none."""
        for g in groups:
            if rx.search(g):
                return g
        return bool(rx.search(units))

    return {"missiles": bool(data.get("missiles")), "naval": bool(data.get("naval_units")),
            "coastal": any(k in presets for k in ("silkworm", "bastion", "coastal", "ssc", "rubezh", "harpoon")),
            "known": True, "lorad": first(LORAD_RX), "merad": first(MERAD_RX), "shorad": first(SHORAD_RX)}


def system_label(preset) -> str:
    """'SA-2/S-75' -> 'SA-2'; 'Hawk' -> 'Hawk'; True/False -> ''."""
    if not isinstance(preset, str):
        return ""
    return re.split(r"[/(]", preset)[0].strip()


def short_name(text: str) -> str:
    for suf in NAME_SUFFIXES:
        text = text.replace(suf, "")
    return text


# ------------------------------------------------------------------ check
def metrics(S: dict) -> dict[str, Any]:
    objs, bases = S["objs"], S["bases"]
    land_bases = [b for b in bases.values() if b["kind"] in ("airfield", "fob")]
    n = len(objs)
    interior = 0
    for o in objs:
        _, _, d = owner(S, o["lat"], o["lon"], naval=o["type"] in ("ship", "oil"))
        if d > INTERIOR_KM:
            interior += 1
    per_side: dict[str, dict] = {}
    for side in ("blue", "red"):
        so = [o for o in objs if o["side"] == side]
        per_side[side] = {
            "objectives": len(so),
            "mrlr_sam": sum(1 for o in so if o["type"] in MRLR),
            "sam": sum(1 for o in so if o["type"] in SAMS),
            "ewr": sum(1 for o in so if o["type"] == "ewr"),
            "armor": sum(1 for o in so if o["type"] == "armor"),
            "missile": sum(1 for o in so if o["type"] in ("missile", "coastal")),
            "naval": sum(1 for o in so if o["type"] in ("ship", "oil")),
            "infra": sum(1 for o in so if o["type"] in ("factory", "ammo", "strike", "power", "comms", "command",
                                                       "motorpool", "scenery")),
            "iads_linked": sum(1 for o in so if o["type"] in MRLR + ("ewr",) and o.get("iads")),
            "bases": sum(1 for b in land_bases if b["side"] == side),
        }
    return {"bases": len(land_bases), "routes": len(S["routes"]), "fronts": len(S["fronts"]), "objectives": n,
            "obj_per_base": round(n / max(len(land_bases), 1), 1), "interior": interior,
            "interior_share": round(interior / max(n, 1), 2), "types": len({o["type"] for o in objs}),
            "sides": per_side}


def side_scale(S: dict, side: str) -> float:
    """How much bigger than a reference campaign this side is (1.0 up): the per-side targets
    are for ref_bases / 2 land bases a side and grow in proportion beyond that."""
    t = TARGETS.get(S["perf"], TARGETS[1])
    n = sum(1 for b in S["bases"].values() if b["side"] == side and b["kind"] in ("airfield", "fob"))
    return max(1.0, n / (t["ref_bases"] / 2))


def side_target(S: dict, side: str, key: str) -> int:
    scale = min(side_scale(S, side), MAX_SCALE.get(key, 1e9))
    return int(round(TARGETS.get(S["perf"], TARGETS[1])[key] * scale))


def check_lines(S: dict) -> list[tuple[str, str]]:
    """[(level, text)]: 'warn' lines are what the campaign lacks vs TARGETS[performance]
    (objectives per base, interior share, per-side SAMs/EWRs/armour scaled to the side's
    base count). Never a limit on bases or routes: any campaign size is fine."""
    m = metrics(S)
    t = TARGETS.get(S["perf"], TARGETS[1])
    out = [("info", f"density (performance {S['perf']}): {m['objectives']} objectives on {m['bases']} bases "
                    f"({m['obj_per_base']}/base), {m['interior']} more than {INTERIOR_KM:.0f} km from any base "
                    f"({m['interior_share']:.0%}), {m['types']} objective types, {m['routes']} routes "
                    f"({m['fronts']} fronts)")]
    if m["obj_per_base"] < t["obj_per_base"] or m["objectives"] < t["objectives"]:
        out.append(("warn", f"thin: {m['objectives']} objectives ({m['obj_per_base']}/base); aim for "
                            f"{t['objectives']}+ and {t['obj_per_base']}+/base at performance {S['perf']} "
                            f"(Falcon: 217, 22/base) - `layers.py plan`"))
    if m["interior_share"] < t["interior_share"]:
        out.append(("warn", f"objectives hug the bases: {m['interior_share']:.0%} are more than {INTERIOR_KM:.0f} km "
                            f"out (aim {t['interior_share']:.0%}; Falcon 44%): add the front belt and rear layer"))
    for side, s in m["sides"].items():
        sam, ewr, arm = (side_target(S, side, k) for k in ("mrlr_sam_side", "ewr_side", "armor_side"))
        if s["mrlr_sam"] < sam:
            out.append(("warn", f"{side}: {s['mrlr_sam']} medium/long-range SAMs (aim {sam}+ for {s['bases']} bases)"))
        if s["ewr"] < ewr:
            out.append(("warn", f"{side}: {s['ewr']} EWRs (aim {ewr}+, about one per two SAM sites)"))
        if s["armor"] < arm:
            out.append(("warn", f"{side}: {s['armor']} armour groups (aim {arm}+: on the supply roads and at real "
                                f"army bases)"))
        if S["advanced_iads"] and s["mrlr_sam"] + s["ewr"] and s["iads_linked"] < (s["mrlr_sam"] + s["ewr"]) * 0.7:
            out.append(("warn", f"{side}: only {s['iads_linked']} of {s['mrlr_sam'] + s['ewr']} SAM/EWR sites have "
                                f"`iads:` links (power/comms nodes; scenery.py suggest lists them)"))
    out += placement_lines(S)
    out += sam_site_lines(S)
    out += air_lines(S)
    out += iads_lines(S)
    # strike target spacing, depth, defence, ownership margin, F10 labels (targets.py)
    report = S["path"].parent / "build_report.txt"
    out += targets.check_lines(S, report)
    out.append(("info", targets.scorecard_text(targets.scorecard(S, report))))
    return out


def prepared_sites(S: dict, whole_battery: bool = True) -> list[dict]:
    """DCS's prepared SAM sites on the map (sam_emplacements.py): those for a whole battery, or all.
    Without the template mission's extra `drawn` sites (drawn_sites)."""
    import sam_emplacements

    return [s for s in sam_emplacements.reserved_sites(S["theater"])
            if not whole_battery or sam_emplacements.is_proper(s)]


#: a template site this close to a FOB is not free
DRAWN_FOB_KM = 0.8


def drawn_sites(S: dict) -> list[dict]:
    """The SAM sites the owner's template mission draws where DCS has no pads (Syria: 170-odd),
    without those a FOB or another objective already stands on."""
    import sam_emplacements

    out = []
    for s in sam_emplacements.load_sites(S["theater"]):
        if s.get("drawn") and not any(
                b["kind"] == "fob" and km(s["lat"], s["lon"], b["lat"], b["lon"]) < DRAWN_FOB_KM
                for b in S["bases"].values()) and not any(
                o["type"] not in MRLR and km(s["lat"], s["lon"], o["lat"], o["lon"]) < OBJECTIVE_SPACING_KM
                for o in S["objs"]):
            out.append(s)
    return out


def site_rank(site: dict, system: object) -> int:
    """Which site a SAM takes first: launcher pads of DCS's own (0), then the template mission's
    site for the same system (1), then another it draws with room for a battery (2); 9: none."""
    import sam_emplacements

    if not site.get("drawn"):
        return 0
    if sam_emplacements.fields(system, site):
        return 1
    return 2 if len(site["launchers"]) >= sam_emplacements.MIN_SITE_RINGS else 9


def site_squatters(S: dict) -> list[tuple[str, dict]]:
    """(name, prepared SAM site) of every FOB, target and vehicle group that stands on one."""
    import sam_emplacements

    out = []
    for name, b in S["bases"].items():
        if b["kind"] == "fob":
            got = sam_emplacements.pad_near(S["theater"], b["lat"], b["lon"], sam_emplacements.FOB_ON_SITE_M)
            if got:
                out.append((name, got[1]))
    for o in S["objs"]:
        if o["type"] not in SAMS + ("ewr", "aaa"):
            got = sam_emplacements.pad_near(S["theater"], o["lat"], o["lon"])
            if got:
                out.append((o["name"], got[1]))
    return out


def snap_plan(S: dict, types: tuple[str, ...] = MRLR, max_km: float = SAM_SITE_KM) -> list[tuple[dict, dict, float]]:
    """[(SAM objective, prepared site, km)]: the SAMs that should move onto one of DCS's prepared
    sites or, failing that, one the template mission draws (site_rank), nearest pairs first, each
    site once. The site must be on the SAM's own side (nearest
    base), free of FOBs and targets, SAM_SPACING_KM from the side's other medium/long-range SAMs
    and SAM_FRONT_KM behind the front; a SAM that already breaks one of the two rules may move to
    a site that is no worse. `fixed: true` SAMs stay."""
    sites = prepared_sites(S) + drawn_sites(S)
    if not sites:
        return []
    taken = {id(s) for _, s in site_squatters(S)}
    pos = {id(o): (o["lat"], o["lon"]) for o in S["objs"]}
    todo = []
    for o in S["objs"]:
        near = min(sites, key=lambda s: km(o["lat"], o["lon"], s["lat"], s["lon"]))
        if o["type"] in SAMS and km(o["lat"], o["lon"], near["lat"], near["lon"]) <= SAM_ON_SITE_KM:
            taken.add(id(near))
        elif o["type"] in types and not o.get("fixed"):
            todo.append(o)

    def front(la: float, lo: float) -> float:
        return min((km(la, lo, a, b) for a, b in S["front_pts"]), default=1e9)

    pairs = sorted(((site_rank(s, o.get("system")), km(o["lat"], o["lon"], s["lat"], s["lon"]), i, k)
                    for i, o in enumerate(todo) for k, s in enumerate(sites)
                    if km(o["lat"], o["lon"], s["lat"], s["lon"]) <= max_km and site_rank(s, o.get("system")) < 9))
    out, done = [], set()
    for _rank, d, i, k in pairs:
        o, s = todo[i], sites[k]
        if i in done or id(s) in taken or owner(S, s["lat"], s["lon"])[1] != o["side"]:
            continue
        if front(s["lat"], s["lon"]) < min(SAM_FRONT_KM, front(o["lat"], o["lon"])):
            continue
        if o["type"] in MRLR:
            rest = [pos[id(q)] for q in S["objs"] if q is not o and q["type"] in MRLR and q["side"] == o["side"]]
            if any(km(s["lat"], s["lon"], *q) < min(SAM_SPACING_KM, km(o["lat"], o["lon"], *q)) for q in rest):
                continue
        done.add(i)
        taken.add(id(s))
        pos[id(o)] = (s["lat"], s["lon"])
        out.append((o, s, d))
    return out


def sam_site_lines(S: dict) -> list[tuple[str, str]]:
    """DCS's prepared SAM sites: who stands on them, and which SAMs stand in the open beside a
    free one (Magman102 2026-12-28: Ramtha Line used them as FOBs and strike targets)."""
    sites = prepared_sites(S)
    if not sites:
        return []
    out = []
    bad = site_squatters(S)
    if bad:
        out.append(("warn", f"on DCS's prepared SAM sites (launcher pads, only for a SAM): "
                            + ", ".join(n for n, _ in bad[:8]) + (" ..." if len(bad) > 8 else "")
                            + ": move them off (ingame.py find for FOBs)"))
    held = {sd: [s for s in sites if (w := owner(S, s["lat"], s["lon"])) and w[1] == sd and w[2] <= 40.0]
            for sd in ("blue", "red")}
    for sd, mine in held.items():
        sams = [o for o in S["objs"] if o["type"] in MRLR and o["side"] == sd]
        on = [o for o in sams if any(km(o["lat"], o["lon"], s["lat"], s["lon"]) <= SAM_ON_SITE_KM for s in sites)]
        tpl = [o for o in sams if o not in on and any(km(o["lat"], o["lon"], s["lat"], s["lon"]) <= SAM_ON_SITE_KM
                                                      for s in drawn_sites(S))]
        if mine:
            out.append(("info", f"{sd}: {len(on)} of {len(sams)} medium/long-range SAMs on DCS's prepared sites"
                                + (f", {len(tpl)} more on the SAM template's sites" if tpl else "") + "; "
                                f"{len(mine)} such sites within 40 km of its bases"))
    move_ = snap_plan(S)
    if move_:
        out.append(("warn", f"{len(move_)} SAMs stand in the open with a free prepared or template SAM site near ("
                            + ", ".join(f"{o['name']} {d:.0f} km" for o, _, d in move_[:6])
                            + (" ..." if len(move_) > 6 else "") + "): `sam_emplacements.py snap SPEC --write`"))
    return out


def air_lines(S: dict) -> list[tuple[str, str]]:
    """Player transit, fighter balance and the dormant rear (constants above)."""
    out = []
    fp, B = S["front_pts"], S["bases"]
    if not fp:
        return out

    def front_d(n):
        b = B[n]
        return min(km(b["lat"], b["lon"], la, lo) for la, lo in fp)

    far = []
    for q in S["squadrons"]:
        if q["side"] != "blue" or q["base"] not in B or B[q["base"]]["kind"] in ("carrier", "lha"):
            continue
        helo = bool(HELO_RX.match(q["aircraft"]))
        task = q["primary"].lower()
        if helo and task not in ATTACK_TASKS | {"air assault"}:
            continue
        if not helo and task not in ATTACK_TASKS:
            continue
        d = front_d(q["base"])
        lim = TRANSIT_HELO_KM if helo else TRANSIT_FIXED_KM
        if d > lim:
            far.append(f"{q['aircraft']} {q['primary']} at {q['base']} {d:.0f} km "
                       f"(~{d / 1.852 / (120 if helo else 420) * 60:.0f} min each way)")
    if far:
        out.append(("warn", f"player transit: {len(far)} blue attack squadrons more than {TRANSIT_FIXED_KM:.0f} km "
                            f"(helicopters {TRANSIT_HELO_KM:.0f} km) from the front: " + "; ".join(far[:6])
                            + (" ..." if len(far) > 6 else "") + " - base the player's squadrons forward (FOBs or "
                            "airfields near the front), or the missions are mostly transit"))
    fighters = {sd: sum(q["size"] for q in S["squadrons"] if q["side"] == sd and q["primary"].lower() in FIGHTER_TASKS)
                for sd in ("blue", "red")}
    lo_, hi_ = sorted(fighters.values())
    if hi_ and (lo_ == 0 or hi_ / lo_ > FIGHTER_RATIO):
        out.append(("warn", f"fighters: blue {fighters['blue']} vs red {fighters['red']} aircraft in BARCAP/TARCAP/"
                            f"Escort/Sweep/Intercept squadrons (over {FIGHTER_RATIO:g}:1; Retribution keeps every "
                            f"squadron flying, so the weaker side's strikes rarely get through)"))
    with_sq = {q["base"] for q in S["squadrons"]}
    dormant = [n for n, b in B.items() if b["kind"] in ("airfield", "fob") and n not in with_sq
               and front_d(n) > DORMANT_KM]
    if dormant:
        out.append(("info", f"{len(dormant)} bases with no squadrons, more than {DORMANT_KM:.0f} km from every front "
                            f"(fine when the history has them; each adds routes, garrisons and frame time without "
                            f"play): {', '.join(short_name(n) for n in dormant[:8])}{' ...' if len(dormant) > 8 else ''}"))
    return out


def iads_lines(S: dict) -> list[tuple[str, str]]:
    """IADS nodes with too many sites on them, and links much longer than a real network."""
    out = []
    pos = {o["name"]: o for o in S["objs"]}
    fan: dict[str, int] = {}
    long_links = []
    for o in S["objs"]:
        links = o.get("iads") or []
        if isinstance(links, str):
            links = [links]
        for n in links:
            fan[n] = fan.get(n, 0) + 1
            t = pos.get(n)
            if t:
                d = km(o["lat"], o["lon"], t["lat"], t["lon"])
                if d > IADS_LINK_KM:
                    long_links.append((o["name"], n, d))
    big = sorted(((c, n) for n, c in fan.items() if c > IADS_FANOUT), reverse=True)
    if big:
        out.append(("warn", "IADS: " + ", ".join(f"{n} feeds {c} sites" for c, n in big[:5])
                            + f" (aim {IADS_FANOUT} or fewer: add a power/comms node per sector, so one strike "
                            "does not blind the whole network)"))
    if long_links:
        long_links.sort(key=lambda x: -x[2])
        out.append(("warn", f"IADS: {len(long_links)} links longer than {IADS_LINK_KM:.0f} km ("
                            + ", ".join(f"{a} -> {b} {d:.0f} km" for a, b, d in long_links[:5])
                            + (" ..." if len(long_links) > 5 else "") + "): link to a node in the same sector"))
    return out


def placement_lines(S: dict) -> list[tuple[str, str]]:
    """Armour beside the supply roads, EWRs spread out and back from the front, missile sites
    deep and off road (the module docstring has the measurements)."""
    out = []
    objs, fp = S["objs"], S["front_pts"]
    bases = S["bases"]
    arm = [o for o in objs if o["type"] == "armor"]
    if arm and S["roads"]:
        far = [o for o in arm if dist_to_roads(S, o["lat"], o["lon"]) > ARMOUR_ROAD_KM]
        share = 1 - len(far) / len(arm)
        if share < ARMOUR_ROAD_SHARE:
            out.append(("warn", f"armour: {len(arm) - len(far)} of {len(arm)} groups within {ARMOUR_ROAD_KM:g} km of a "
                                f"supply road (aim {ARMOUR_ROAD_SHARE:.0%}+; Blackball 96%): put armour beside the "
                                f"route roads at the base exits so the front meets it (`layers.py plan --only roads`); "
                                f"off-road: {', '.join(o['name'] for o in far[:6])}{' ...' if len(far) > 6 else ''}"))
    stacked = [(a["name"], b["name"], km(a["lat"], a["lon"], b["lat"], b["lon"]))
               for i, a in enumerate(arm) for b in arm[i + 1:]
               if km(a["lat"], a["lon"], b["lat"], b["lon"]) < ARMOUR_SPACING_KM]
    if stacked:
        out.append(("warn", f"armour stacked: {len(stacked)} pairs closer than {ARMOUR_SPACING_KM * 1000:.0f} m ("
                            + ", ".join(f"{a} / {b} {d * 1000:.0f} m" for a, b, d in stacked[:5])
                            + (" ..." if len(stacked) > 5 else "") + "): keep one, or move it along its road"))
    for side in ("blue", "red"):
        ew = [o for o in objs if o["type"] == "ewr" and o["side"] == side]
        close = [(a["name"], b["name"], km(a["lat"], a["lon"], b["lat"], b["lon"]))
                 for i, a in enumerate(ew) for b in ew[i + 1:]
                 if km(a["lat"], a["lon"], b["lat"], b["lon"]) < EWR_SPACING_KM / 2]
        if close:
            out.append(("warn", f"{side} EWRs bunched: " + ", ".join(f"{a} / {b} {d:.0f} km" for a, b, d in close[:4])
                                + f" (spread them {EWR_SPACING_KM:.0f}+ km apart, on high ground)"))
        for o in ew:
            d = min((km(o["lat"], o["lon"], la, lo) for la, lo in fp), default=None)
            if d is not None and d < EWR_FRONT_KM / 1.5:
                out.append(("warn", f"{o['name']}: EWR {d:.0f} km from the front (keep it {EWR_FRONT_KM:.0f}+ km back)"))
        sams = [o for o in objs if o["type"] in MRLR and o["side"] == side]
        tight = [(a["name"], b["name"], km(a["lat"], a["lon"], b["lat"], b["lon"]))
                 for i, a in enumerate(sams) for b in sams[i + 1:]
                 if km(a["lat"], a["lon"], b["lat"], b["lon"]) < SAM_SPACING_KM]
        if tight:
            out.append(("warn", f"{side} medium/long-range SAMs stacked: "
                                + ", ".join(f"{a} / {b} {d:.0f} km" for a, b, d in tight[:4])
                                + (" ..." if len(tight) > 4 else "")
                                + f" (doctrine: {SAM_SPACING_KM:.0f}+ km apart, rings overlapping, one per "
                                  f"footprint; move one to a gap or the other layer)"))
        for o in sams:
            d = min((km(o["lat"], o["lon"], la, lo) for la, lo in fp), default=None)
            if d is not None and d < SAM_FRONT_KM:
                out.append(("warn", f"{o['name']}: medium/long-range SAM {d:.0f} km from the front (doctrine: "
                                    f"{SAM_FRONT_KM:.0f}+ km back, only SHORAD and guns closer)"))
        foe = [b for b in bases.values() if b["side"] not in (side, "neutral") and b["kind"] in ("airfield", "fob")]
        ms = [o for o in objs if o["type"] == "missile" and o["side"] == side]
        for o in ms:
            d = min((km(o["lat"], o["lon"], la, lo) for la, lo in fp), default=None)
            if d is not None and d < MISSILE_FRONT_KM * 0.75:
                out.append(("warn", f"{o['name']}: missile site {d:.0f} km from the front (references: 50-100 km "
                                    f"back, deep in the rear)"))
            r = dist_to_roads(S, o["lat"], o["lon"])
            if r is not None and r < 1.0:
                out.append(("warn", f"{o['name']}: missile site on a supply road ({r * 1000:.0f} m): put it off "
                                    f"the roads ({MISSILE_ROAD_KM:g}+ km; references median 6-33 km)"))
            if foe and min(km(o["lat"], o["lon"], b["lat"], b["lon"]) for b in foe) > MISSILE_RANGE_KM:
                out.append(("warn", f"{o['name']}: no enemy base within {MISSILE_RANGE_KM:.0f} km (Scud range)"))
    return out


# ------------------------------------------------------------------ plan
class Planner:
    def __init__(self, S: dict):
        self.S = S
        self.items: list[tuple] = []  # (priority, order, group, line)
        self.used_sites: set[tuple[float, float]] = set()
        self.names: set[str] = {o["name"] for o in S["objs"]}
        import scenery

        self.scenery = scenery
        try:
            self.mil = [b for b in scenery.military_bases(S["theater"]) if b["kind"] == "army base"]
        except Exception:  # noqa: BLE001 - no building dump for this map
            self.mil = []
        try:  # one compound, one target: tanks and sheds of one refinery are one site
            self.sites = scenery.compounds(S["theater"])
        except Exception:  # noqa: BLE001
            self.sites = []
        try:  # bridges: their pieces (spans, ends) within 150 m are one bridge
            self.bridges = scenery.sites_of([b for b in scenery.load(S["theater"]) if b["category"] == "bridge"], 150.0)
        except Exception:  # noqa: BLE001
            self.bridges = []
        self._land = None
        self.placed: dict[tuple[str, str], list[tuple[float, float]]] = {}
        for o in S["objs"]:
            self.placed.setdefault((o["side"], o["type"]), []).append((o["lat"], o["lon"]))
        self._srf = False
        #: per side, existing + proposed, scaled to the side's base count: EWRs a little over the
        #: target, missile sites at it, armour up to 1.5x (every base exit first), MR/LR SAMs +2
        self.prefix = {}
        for side, dflt in (("blue", "BLUE"), ("red", "RED")):
            heads = [o["name"].split()[0] for o in S["objs"] if o["side"] == side and o["name"].split()]
            top = max(set(heads), key=heads.count) if heads else None
            self.prefix[side] = top if top and heads.count(top) >= max(3, len(heads) // 2) else dflt
        self.fcaps = {side: faction_caps(S, side) for side in ("blue", "red")}
        self.caps = {side: {"ewr": side_target(S, side, "ewr_side") + 1,
                            "missile": side_target(S, side, "missile_side"),
                            "armor": int(side_target(S, side, "armor_side") * 1.5),
                            "mrlr": side_target(S, side, "mrlr_sam_side") + 2} for side in ("blue", "red")}

    # land / water test (Retribution's landmap)
    def land(self, la: float, lo: float) -> Optional[bool]:
        if self._land is None:
            import dcs_charts
            import pad_site

            self._lt = dcs_charts.LiteTerrain(self.S["theater"])
            self._land = pad_site.Landmap(_ret.theater_key(self.S["theater"]))
        if not self._land.ok:
            return None
        from dcs.mapping import LatLng, Point

        p = Point.from_latlng(LatLng(la, lo), self._lt)
        return self._land.dry(p.x, p.y, strict=False)

    def open_sea(self, la: float, lo: float, r_km: float = 8.0, need: int = 6) -> bool:
        """Water here and at `need` of 8 points r_km around: the open sea, not a canal, lake
        or river (the Suez Canal and the Bitter Lakes pass a plain water test)."""
        if self.land(la, lo) is not False:
            return False
        return sum(self.land(*move(la, lo, b, r_km)) is False for b in range(0, 360, 45)) >= need

    def sam(self, side: str, want: str) -> Optional[tuple[str, str, str]]:
        """(objective type, label, extra) for a `want` = lorad/merad/shorad site that this side's
        faction can field: lorad falls back to merad (with the merad preset as `system:`),
        shorad to aaa; None when the faction has neither."""
        c = self.fcaps[side]
        west = "" if side == "red" else "_west"
        order = {"lorad": ("lorad", "merad"), "merad": ("merad",), "shorad": ("shorad", "aaa")}[want]
        for kind in order:
            if kind == "aaa":
                return "aaa", "AAA", ""
            got = c.get(kind)
            if not got:
                continue
            lab = system_label(got) or {"lorad": "LR SAM", "merad": "SAM", "shorad": "SHORAD"}[kind]
            extra = f", system: {got}" if isinstance(got, str) and (kind != want or c.get("known")) else ""
            return kind + west, lab, extra
        return None

    def iads_extra(self, side: str, otype: str, la: float, lo: float) -> str:
        """`, iads: [...]`: the nearest power and comms/command node of the side within
        IADS_LINK_KM (advanced_iads only)."""
        if not self.S["advanced_iads"] or otype not in MRLR + ("ewr",):
            return ""
        links = []
        for kinds in (("power",), ("comms", "command")):
            best = None
            for o in self.S["objs"]:
                cat = str(o.get("category") or "").lower()
                ok = o["type"] in kinds or (o["type"] == "scenery" and (cat in kinds or (cat == "commandcenter"
                                                                                       and "command" in kinds)))
                if not ok or o["side"] != side:
                    continue
                d = km(la, lo, o["lat"], o["lon"])
                if d <= IADS_LINK_KM and (best is None or d < best[0]):
                    best = (d, o["name"])
            if best:
                links.append(best[1])
        return f", iads: [{', '.join(json.dumps(n) for n in links)}]" if links else ""

    def _surface(self):
        """The DCS terrain (dcs_surface), else the terrain-geodata export (geodata.py, a computer
        without DCS: 1 km heights, 100 m land cover), else None."""
        if self._srf is False:
            import dcs_surface

            self._srf = dcs_surface.area_source(self.S["theater"])
            if self._srf is None:
                import geodata

                self._srf = geodata.for_theater(self.S["theater"])
        return self._srf

    def _area(self, x: float, z: float, half_m: float):
        import geodata

        if isinstance(self._srf, geodata.GeoData):
            return geodata.GeoArea(self._srf, x, z, half_m)
        import dcs_surface

        return dcs_surface.SurfaceArea(self._srf, x, z, half_m)

    def height(self, la: float, lo: float) -> Optional[float]:
        """Ground height (m) from the DCS terrain mesh (dcs_surface), else the DCS map export's
        1 km grid (geodata), None without either."""
        if self._surface() is None:
            return None
        self.land(la, lo)  # sets up the projection
        from dcs.mapping import LatLng, Point

        p = Point.from_latlng(LatLng(la, lo), self._lt)
        return self._srf.height_at(p.x, p.y, 250.0)

    def road_spot(self, ln: list, cum: list, at_km: float, first_side: int) -> tuple[float, float, float, str]:
        """(lat, lon, road bearing, note) of open ground beside the road near at_km: tries
        along the road (up to 2.5 km either way) and 80-250 m off either side, until the DCS
        terrain shows no town/forest/water under the builder's armour footprint (dcs_surface,
        site_check.HALF_M; the DCS map export's 100 m land cover without DCS). Without
        either: 80 m off the road at at_km."""
        import site_check
        from dcs.mapping import LatLng, Point

        half = float(site_check.HALF_M.get("armor", 90))  # the builder's clear-ground footprint
        la, lo, brg = point_along(ln, cum, at_km)
        if self._surface() is None:
            a, b = move(la, lo, brg + 90 * first_side, 0.08)
            return a, b, brg, ""
        self.land(la, lo)  # projection
        for shift in (0, 0.4, -0.4, 0.8, -0.8, 1.2, -1.2, 1.8, -1.8, 2.5, -2.5):
            ra, ro, rb = point_along(ln, cum, at_km + shift)
            c = Point.from_latlng(LatLng(ra, ro), self._lt)
            area = self._area(c.x, c.y, 450.0)
            for off in (0.1, 0.18, 0.28):
                for sd in (first_side, -first_side):
                    a, b = move(ra, ro, rb + 90 * sd, off)
                    q = Point.from_latlng(LatLng(a, b), self._lt)
                    hh = half * 0.7  # Retribution's landmap too, as site_check tests it
                    dry = not self._land.ok or all(self._land.dry(cx, cy, strict=True) for cx, cy in (
                        (q.x, q.y), (q.x - hh, q.y - hh), (q.x - hh, q.y + hh), (q.x + hh, q.y + hh), (q.x + hh, q.y - hh)))
                    if dry and area.square(q.x, q.y, half)["charted"] and not area.blockers_in(q.x, q.y, half):
                        return a, b, rb, f"open ground {off * 1000:.0f} m off the road" + (
                            f", {shift:+.1f} km along" if shift else "")
        a, b = move(la, lo, brg + 90 * first_side, 0.08)
        return a, b, brg, "no open ground beside this road within 2.5 km: check it"

    def crowded(self, otype: str, la: float, lo: float, side: Optional[str] = None,
                partner: Optional[tuple[float, float]] = None) -> bool:
        """Another objective (existing or proposed) too close (ideas Doc 2026-12-29: scenery
        targets used to skip this): armour ARMOUR_SPACING_KM from armour; strike targets of one
        side STRIKE_SPACING_KM apart; a strike target STRIKE_CLEAR_KM from anything but air
        defence (its own guns and SAMs stand beside it); anything OBJECTIVE_SPACING_KM (the
        footprint) from anything. `partner`: the one spot this objective belongs with (an army
        base's armour and its HQ buildings are one site)."""
        strike = otype in STRIKE_TYPES
        for (sd, t), pts in self.placed.items():
            other_strike = t in STRIKE_TYPES
            defence = t in DEFENCE_TYPES or t in SAMS
            if otype == "armor" and t == "armor":
                lim = ARMOUR_SPACING_KM
            elif strike and other_strike:
                lim = STRIKE_SPACING_KM if (side is None or sd == side) else STRIKE_CLEAR_KM
            elif (strike and not defence) or (other_strike and otype not in DEFENCE_TYPES and otype not in SAMS):
                lim = STRIKE_CLEAR_KM
            else:
                lim = OBJECTIVE_SPACING_KM
            for a, b in pts:
                if partner and abs(a - partner[0]) < 1e-6 and abs(b - partner[1]) < 1e-6:
                    continue
                if km(la, lo, a, b) < lim:
                    return True
        return False

    def near_base(self, la: float, lo: float) -> Optional[tuple[str, float]]:
        """(name, km) of a land base within BASE_KEEP_KM, else None."""
        for n, b in self.S["bases"].items():
            if b["kind"] in ("airfield", "fob"):
                d = km(la, lo, b["lat"], b["lon"])
                if d <= BASE_KEEP_KM:
                    return n, d
        return None

    def margin_ok(self, side: str, la: float, lo: float) -> bool:
        """Ownership margin: OWNER_MARGIN_KM nearer an own base than any enemy base, so the
        builder's clear-ground move (up to 1.5 km) cannot hand it to the enemy."""
        _n, own = targets.nearest_base(self.S, la, lo, side=side)
        _m, foe = targets.nearest_base(self.S, la, lo, foe_of=side)
        return foe - own >= OWNER_MARGIN_KM

    def clear(self, la: float, lo: float, otype: str) -> Optional[tuple[float, float]]:
        """(lat, lon) of clear ground (no town/forest/water under the objective's footprint:
        site_check, as the builder checks it) within 1.5 km (0.8 km for EWRs on their high
        ground, 0.3 km for armour by its road), or None."""
        import sam_emplacements
        import site_check
        from dcs.mapping import LatLng, Point

        if otype in MRLR and any(km(la, lo, s["lat"], s["lon"]) < 0.05 for s in drawn_sites(self.S)):
            return la, lo  # the template mission's own spot
        on = sam_emplacements.pad_near(self.S["theater"], la, lo)
        if on:  # DCS's prepared SAM site: painted as built-up ground, and clear for a SAM only
            return (la, lo) if otype in SAMS + ("ewr", "aaa") else None
        self.land(la, lo)  # projection + landmap
        if not self._land.ok and self._surface() is None:
            return la, lo
        lim = {"ewr": 800.0, "armor": 300.0}.get(otype, 1500.0)
        r = site_check.find_clear(Point.from_latlng(LatLng(la, lo), self._lt), site_check.HALF_M.get(otype, 80),
                                  self._lt, self._land, None, lim)
        if not r["clear"]:
            return None
        q = r["pos"].latlng()
        return (la, lo) if r["moved_m"] < 1 else (round(q.lat, 5), round(q.lng, 5))

    def far_from(self, side: str, otype: str, la: float, lo: float, km_min: float) -> bool:
        return all(km(la, lo, a, b) >= km_min for a, b in self.placed.get((side, otype), []))

    def sam_fits(self, side: str, la: float, lo: float) -> bool:
        """Doctrine spacing for a medium/long-range SAM: SAM_SPACING_KM from the side's other
        MR/LR SAMs and SAM_FRONT_KM behind the front."""
        if any(km(la, lo, a, b) < SAM_SPACING_KM for t in MRLR for a, b in self.placed.get((side, t), [])):
            return False
        f = self.front_km(la, lo)
        return f is None or f >= SAM_FRONT_KM

    def prepared(self, side: str, la: float, lo: float, system: str = "",
                 within_km: float = SAM_SITE_KM) -> list[tuple[float, float]]:
        """The SAM sites of this side round a point: DCS's own prepared ones, then the template
        mission's (site_rank), nearest first. A SAM tries these before open ground."""
        rows = sorted((site_rank(s, system), km(la, lo, s["lat"], s["lon"]), s["lat"], s["lon"])
                      for s in prepared_sites(self.S) + drawn_sites(self.S))
        return [(a, b) for r, d, a, b in rows if r < 9 and d <= within_km and owner(self.S, a, b)[1] == side]

    def front_km(self, la: float, lo: float) -> Optional[float]:
        return min((km(la, lo, a, b) for a, b in self.S["front_pts"]), default=None)

    def name(self, base: str) -> str:
        i = 1
        while f"{base}" in self.names or (i > 1 and f"{base} {i}" in self.names):
            i += 1
            if f"{base} {i}" not in self.names:
                base = f"{base} {i}"
                break
        self.names.add(base)
        return base

    def add(self, layer: str, side: str, otype: str, label: str, la: float, lo: float, note: str, extra: str = "",
            partner: Optional[tuple[float, float]] = None):
        n, s, d = owner(self.S, la, lo, naval=otype in ("ship", "oil"))
        if s != side:
            return False
        # inside BASE_KEEP_KM of a base only its air defence (and the builder's airfield target):
        # Retribution already targets the runway and the parked aircraft there
        if otype not in DEFENCE_TYPES and otype not in SAMS and otype not in ("ship", "oil") and self.near_base(la, lo):
            return False
        if otype in STRIKE_TYPES and not self.margin_ok(side, la, lo):
            return False
        caps = self.caps[side]
        if otype in caps and len(self.placed.get((side, otype), [])) >= caps[otype]:
            return False
        if otype in MRLR and sum(len(self.placed.get((side, t), [])) for t in MRLR) >= caps["mrlr"]:
            return False
        if self.crowded(otype, la, lo, side, partner):
            return False
        if otype in MRLR and not self.sam_fits(side, la, lo):
            return False
        if otype not in ("ship", "oil", "scenery"):
            # the builder's clear-ground check, here: a spot with no clear ground nearby is skipped
            # (the next candidate is tried) instead of becoming a builder warning
            got = self.clear(la, lo, otype)
            if got is None:
                return False
            if got != (la, lo):
                la, lo = got
                n, s, d = owner(self.S, la, lo)
                if s != side or self.crowded(otype, la, lo, side, partner) or (
                        otype not in DEFENCE_TYPES and otype not in SAMS and self.near_base(la, lo)):
                    return False
                if otype in STRIKE_TYPES and not self.margin_ok(side, la, lo):
                    return False
                if otype in MRLR and not self.sam_fits(side, la, lo):
                    return False
        if otype not in ("ship", "oil") and self.land(la, lo) is False:
            return False
        if otype in ("ship", "oil") and self.land(la, lo) is not False:
            return False
        if otype in ("ship", "oil") and not self.open_sea(la, lo):
            return False
        nm = self.name(f"{self.prefix[side]} {short_name(label)}")
        extra = extra + self.iads_extra(side, otype, la, lo)
        self.placed.setdefault((side, otype), []).append((la, lo))
        self.items.append((PRIORITY.get(otype, 9), len(self.items), f"{layer} / {side}",
                           f"- {{type: {otype}, name: {nm}, side: {side}, at: [{la:.5f}, {lo:.5f}]{extra}}}   # {note}; "
                           f"nearest base {n} {d:.1f} km"))
        return True

    def try_add(self, layer, side, otype, label, base, tries, note, extra=""):
        """tries: [(lat, lon)] candidates, first that is owned by `side` and on land/water wins."""
        for la, lo in tries:
            if self.add(layer, side, otype, label, la, lo, note, extra):
                return True
        return False

    def real_site(self, side: str, la: float, lo: float, kinds: str, within_km: float,
                  min_km: float = 0.0) -> Optional[dict]:
        """The nearest real site of `kinds` owned by `side` between min_km and within_km of the
        point. Never one inside BASE_KEEP_KM of a base (an airfield's own tanks and tower: the
        selective airfield-target pass handles those), never an HQ that is only airfield
        buildings (the KDP control tower), and a strike site needs scenery.CAT_MIN buildings
        unless it is an IADS power / comms node."""
        import scenery

        pool = self.mil if kinds == "army" else [x for x in self.sites if x["category"] in kinds.split(",")]
        best = None
        for b in pool:
            key = (round(b["lat"], 3), round(b["lon"], 3))
            if key in self.used_sites:
                continue
            d = km(la, lo, b["lat"], b["lon"])
            if not (min_km <= d <= within_km) or self.near_base(b["lat"], b["lon"]):
                continue
            if kinds != "army":
                bs = b["buildings"]
                own = [q for q in bs if not AIRFIELD_TYPES_RX.search(q["type"])]
                if not own:
                    continue  # the airfield's own buildings (KDP, hangars, airbase tanks)
                if b["category"] not in scenery.SINGLE_OK and len(bs) < max(2, scenery.CAT_MIN.get(b["category"], 2)):
                    continue  # one bomb would end it
            if owner(self.S, b["lat"], b["lon"])[1] == side and (best is None or d < best[0]):
                best = (d, b, key)
        if best:
            self.used_sites.add(best[2])
            return best[1]
        return None

    def site_extra(self, st: dict, cat: Optional[str] = None) -> str:
        """`, category: ..., [categories: [...],] radius_m: ..., max_buildings: ...` for a real site."""
        cat = cat or st["category"]
        r = max(150, min(800, int(max(km(st["lat"], st["lon"], q["lat"], q["lon"]) for q in st["buildings"]) * 1000)
                         + 80))
        cats = [c for c in st.get("categories") or [] if c]
        many = f", categories: [{', '.join(cats)}]" if len(cats) > 1 else ""
        return f", category: {cat}{many}, radius_m: {r}, max_buildings: {min(8, len(st['buildings']))}"

    def defended(self, side: str, la: float, lo: float) -> bool:
        """Own AAA / SHORAD within targets.GUNS_KM, or an own MR/LR SAM within targets.COVER_KM."""
        for (sd, t), pts in self.placed.items():
            if sd != side:
                continue
            lim = targets.GUNS_KM if t in DEFENCE_TYPES else targets.COVER_KM if t in MRLR else None
            if lim and any(km(la, lo, a, b) <= lim for a, b in pts):
                return True
        return False

    def guard(self, layer: str, side: str, label: str, la: float, lo: float) -> None:
        """Defend what matters (ideas Doc: 38 of Mole Cricket's 113 targets had no air defence near):
        AAA or SHORAD (era: aaa when the faction has no SHORAD) GUARD_KM from a strategic or
        operational target that no own gun or SAM ring covers yet. It counts against the plan's
        budget like any objective, so the total stays the same."""
        if self.defended(side, la, lo):
            return
        sh = self.sam(side, "shorad")
        if not sh:
            return
        tries = [move(la, lo, brg, dk) for dk in GUARD_KM for brg in range(0, 360, 45)]
        self.try_add(layer, side, sh[0], f"{sh[1]} {label}", "", tries, f"air defence for {label}", sh[2])

    def add_site(self, layer: str, side: str, st: dict, label: str, note: str, cat: Optional[str] = None) -> bool:
        """A real site as a scenery strike target, guarded when it is operational or strategic."""
        cat = cat or st["category"]
        if not self.add(layer, side, "scenery", label, st["lat"], st["lon"], note, self.site_extra(st, cat)):
            return False
        if targets.BAND_OF.get(cat, "operational") != "tactical":
            self.guard(layer, side, short_name(label), st["lat"], st["lon"])
        return True

    def front_dir(self, side: str) -> Optional[float]:
        """Mean bearing from this side's bases toward the enemy's (the front direction)."""
        B = self.S["bases"]
        own = [b for b in B.values() if b["side"] == side and b["kind"] in ("airfield", "fob")]
        foe = [b for b in B.values() if b["side"] not in (side, "neutral") and b["kind"] in ("airfield", "fob")]
        if not own or not foe:
            return None
        oa, oo = sum(b["lat"] for b in own) / len(own), sum(b["lon"] for b in own) / len(own)
        fa, fo = sum(b["lat"] for b in foe) / len(foe), sum(b["lon"] for b in foe) / len(foe)
        return bearing(oa, oo, fa, fo)

    def belt(self, sides):
        B = self.S["bases"]
        for a, b in self.S["fronts"]:
            for own, foe in ((a, b), (b, a)):
                side = B[own]["side"]
                if side not in sides:
                    continue
                oa, oo, fa, fo = B[own]["lat"], B[own]["lon"], B[foe]["lat"], B[foe]["lon"]
                d = km(oa, oo, fa, fo)
                brg = bearing(oa, oo, fa, fo)
                def at(frac, off):
                    p = move(oa, oo, brg, d * frac)
                    return move(p[0], p[1], brg + 90, off)
                lab = f"{own}-{foe}"
                mr = self.sam(side, "merad")
                if mr and not any(self.add("front belt", side, mr[0], f"{mr[1]} {lab}", a_, o_,
                                           "medium-range SAM on a prepared or template SAM site", mr[2])
                                  for a_, o_ in self.prepared(side, *at(0.1, 0), mr[2])):
                    # 20-35 % toward the enemy, or behind the own base on a short front (sam_fits
                    # keeps it SAM_FRONT_KM back from the front and SAM_SPACING_KM from other SAMs)
                    for frac in (0.35, 0.28, 0.2, 0.1, 0.0, -0.2, -0.4):
                        if self.try_add("front belt", side, mr[0], f"{mr[1]} {lab}", own, [at(frac, 0)],
                                        "medium-range SAM on the front axis", mr[2]):
                            break
                sh = self.sam(side, "shorad")
                for off in (-7, 7):
                    self.try_add("front belt", side, sh[0], f"{sh[1]} {lab}", own, [at(f, off) for f in (0.3, 0.22, 0.15)],
                                 "short-range air defence covering the belt", sh[2])
                self.try_add("front belt", side, "aaa", f"AAA {lab}", own, [at(f, 2) for f in (0.2, 0.12)],
                             "AAA on the supply road")

    def roads(self, sides):
        """Armour beside the route roads: a cluster at each base's road exit (the first ~15 km
        out of the base, 0.8 km apart; 3 groups on a front road, 1-2 on a rear road) and 2 more
        30 % along each front road, added round-robin (every base exit first) up to the cap. Each stands ~80 m beside the road (convoys keep the road)
        facing along it toward the other end; max_shift_m keeps the builder's clear-ground
        move near the road."""
        B = self.S["bases"]
        cands = []  # (rank, ...): every base exit first, then front-road forward groups, then the clusters
        for (a, b), line in self.S["roads"].items():
            front = {B[a]["side"], B[b]["side"]} == {"blue", "red"}
            fa, fb = (self.front_km(B[x]["lat"], B[x]["lon"]) for x in (a, b))
            if not front and fa is not None and min(fa, fb) > DEEP_REAR_KM:
                continue  # deep rear: no fighting reaches this road
            for own, foe, ln in ((a, b, line), (b, a, line[::-1])):
                side = B[own]["side"]
                if side not in sides or B[own]["kind"] not in ("airfield", "fob"):
                    continue
                cum = line_km(ln)
                L = cum[-1]
                # a base-exit cluster steps out along the road (EXIT_STEPS_KM from the route end,
                # which roads.py puts ~3.5 km out of the base), not side by side
                e1, e2, e3 = (min(x, 0.4 * L) for x in EXIT_STEPS_KM)
                spots = [(0 if front else 1, e1, "base exit")]
                if front:
                    spots += [(3, e2, "base exit"), (5, e3, "base exit")]
                    if 0.3 * L > 12:
                        spots += [(2, 0.3 * L, "forward"), (4, 0.3 * L + ARMOUR_SPACING_KM + 0.3, "forward")]
                elif L > 40:
                    spots += [(6, e2, "base exit")]
                for k, (rank, at_km, where) in enumerate(spots):
                    cands.append((rank, L, own, foe, ln, cum, at_km, where, k, side))
        cands.sort(key=lambda c: (c[0], -c[1]))
        for rank, L, own, foe, ln, cum, at_km, where, k, side in cands:
            if len(self.placed.get((side, "armor"), [])) >= self.caps[side]["armor"]:
                continue
            # a spot another route's armour already holds (routes out of one base share their
            # first km of road) slides further along this road, 0.8 km at a time
            for slide in (0.0, 1.2, 2.4, 3.6, 4.8):
                if at_km + slide > 0.45 * L:
                    break
                la, lo, brg, how = self.road_spot(ln, cum, at_km + slide, 1 if k % 2 else -1)
                if how.startswith("no open ground") or self.crowded("armor", la, lo, side):
                    continue  # woods/town here, or armour already there: further along
                if self.add("roads", side, "armor", f"Armour {own}-{foe}", la, lo,
                            f"armour beside the {own}-{foe} road, {at_km + slide:.0f} of {L:.0f} km ({where}; "
                            f"{how}): the front reaches it along this road", f", heading: {brg:.0f}, max_shift_m: 300"):
                    break

    def ewr_site(self, side: str, n: str, la: float, lo: float, back: float) -> None:
        """EWR: the highest candidate behind/beside the base that is 15+ km from the front and
        30+ km from the side's other EWRs (falls back to the first that fits without heights)."""
        cands = [move(la, lo, back + o, dk) for dk in (12, 20, 30, 40) for o in (0, 50, -50, 100, -100)]
        ok = [(a, b) for a, b in cands
              if (self.front_km(a, b) is None or self.front_km(a, b) >= EWR_FRONT_KM)
              and self.far_from(side, "ewr", a, b, EWR_SPACING_KM) and owner(self.S, a, b)[1] == side
              and self.land(a, b) is not False]
        if not ok:
            return
        hs = [(self.height(a, b), (a, b)) for a, b in ok]
        known = [(h, p) for h, p in hs if h is not None]
        h, (a, b) = max(known) if known else (None, ok[0])
        self.add("rear", side, "ewr", f"EWR {n}", a, b,
                 f"EWR on high ground ({h:.0f} m)" if h is not None else "EWR (check the terrain for high ground)")

    def missile_site(self, side: str, n: str, la: float, lo: float, back: float, fd: float) -> None:
        """Missile (Scud) site: deep (40+ km from the front), off the roads (2+ km), 20+ km from
        the side's other missile sites, an enemy base within range; a real DCS army base when one
        fits, else open ground behind the base. Faces the enemy."""
        foe = [b for b in self.S["bases"].values() if b["side"] not in (side, "neutral")
               and b["kind"] in ("airfield", "fob")]

        def fits(a, b):
            fk = self.front_km(a, b)
            rd = dist_to_roads(self.S, a, b)
            return ((fk is None or fk >= MISSILE_FRONT_KM) and (rd is None or rd >= MISSILE_ROAD_KM)
                    and self.far_from(side, "missile", a, b, MISSILE_SPACING_KM)
                    and (not foe or min(km(a, b, f["lat"], f["lon"]) for f in foe) <= MISSILE_RANGE_KM)
                    and owner(self.S, a, b)[1] == side and self.land(a, b) is not False)

        for mb in sorted(self.mil, key=lambda x: km(la, lo, x["lat"], x["lon"])):
            if km(la, lo, mb["lat"], mb["lon"]) > 70:
                break
            key = (round(mb["lat"], 3), round(mb["lon"], 3))
            if key not in self.used_sites and fits(mb["lat"], mb["lon"]):
                self.used_sites.add(key)
                self.add("rear", side, "missile", f"Missile Brigade {n}", mb["lat"], mb["lon"],
                         "SRBM site at a real army base: deep, off the roads", f", heading: {fd:.0f}")
                return
        for dk in (25, 35, 15, 45):
            for o in (0, 40, -40, 80, -80):
                a, b = move(la, lo, back + o, dk)
                if fits(a, b):
                    self.add("rear", side, "missile", f"Missile Brigade {n}", a, b,
                             "SRBM site deep behind the base, off the roads", f", heading: {fd:.0f}")
                    return

    def rear(self, sides):
        B = self.S["bases"]
        for side in sides:
            fd = self.front_dir(side)
            if fd is None:
                continue
            back = (fd + 180) % 360
            caps = faction_caps(self.S, side)
            own = [(n, b) for n, b in B.items() if b["side"] == side and b["kind"] == "airfield"]
            for n, b in own:
                la, lo = b["lat"], b["lon"]
                # long-range SAM and EWR behind the base
                lr = self.sam(side, "lorad")
                if lr and not any(self.add("rear", side, lr[0], f"{lr[1]} {n}", a_, o_,
                                           "on a prepared or template SAM site", lr[2])
                                  for a_, o_ in self.prepared(side, *move(la, lo, back, 8), lr[2])):
                    self.try_add("rear", side, lr[0], f"{lr[1]} {n}", n,
                                 [move(la, lo, back + o, dk) for dk in (18, 12, 8) for o in (0, 40, -40)],
                                 "long-range SAM covering the base from behind" if lr[0].startswith("lorad")
                                 else "the faction's best SAM covering the base from behind (it has no long-range "
                                      "system)", lr[2])
                self.ewr_site(side, n, la, lo, back)
                # armour / ammo / missiles at real army bases
                mb = self.real_site(side, la, lo, "army", 35)
                if mb:
                    top = ", ".join(t for t, _ in sorted(mb["types"].items(), key=lambda x: -x[1])[:2])
                    if self.add("rear", side, "armor", f"Armour Garrison {n}", mb["lat"], mb["lon"],
                                f"real DCS army base ({mb['buildings']} bldgs: {top})"):
                        self.ammo_apart(side, n, mb["lat"], mb["lon"], back)
                if caps["missiles"]:
                    self.missile_site(side, n, la, lo, back, fd)
                # infrastructure from real DCS buildings, REAR_SITE_KM out (never the airfield's own
                # tank farm and control tower: they were three targets within 1.5 km of the runway)
                for cat, label in (("power", "Power"), ("fuel", "Fuel"), ("commandcenter", "HQ")):
                    st = self.real_site(side, la, lo, cat, REAR_SITE_KM[1], REAR_SITE_KM[0])
                    if st:
                        self.add_site("rear", side, st, f"{label} {n}",
                                      f"real DCS {cat} site ({len(st['buildings'])} bldgs"
                                      + (f": {', '.join(st['categories'])}" if len(st.get("categories") or []) > 1
                                         else "") + f"), {km(la, lo, st['lat'], st['lon']):.0f} km from the airfield")

    def ammo_apart(self, side: str, n: str, la: float, lo: float, back: float) -> bool:
        """An army base's ammo depot AMMO_APART_KM away from the barracks, by a supply road when
        the spec has roads (it stood 0.6 km east of the armour: three objectives on one compound)."""
        tries = [move(la, lo, back + o, dk) for dk in (4.0, 5.5, 3.0, 7.0, 8.0) for o in (0, 45, -45, 90, -90)]
        if self.S["roads"]:
            near = [(a, b) for a, b in tries if (dist_to_roads(self.S, a, b) or 99) <= AMMO_ROAD_KM]
            tries = near or tries
        return self.try_add("rear", side, "ammo", f"Ammo Depot Garrison {n}", n, tries,
                            f"field ammo depot {AMMO_APART_KM[0]:g}-{AMMO_APART_KM[1]:g} km from the army base, "
                            f"by a road")

    def bridges_layer(self, sides) -> None:
        """Real bridges on the supply roads as strike targets in the tactical band (10-40 km
        behind the front), BRIDGES_SIDE per side at most: interdiction is a real choice, since
        the converter cuts every road over a fallen bridge until it is repaired (rc_logistics)."""
        if not self.bridges or not self.S["roads"]:
            return
        lo_km, hi_km = targets.BANDS[0][1], targets.BANDS[0][2]
        for side in sides:
            got = 0
            cands = []
            for br in self.bridges:
                rd = dist_to_roads(self.S, br["lat"], br["lon"])
                f = self.front_km(br["lat"], br["lon"])
                if rd is None or rd > 0.3 or f is None or not (lo_km <= f <= hi_km):
                    continue
                if owner(self.S, br["lat"], br["lon"])[1] != side:
                    continue
                cands.append((len(br["buildings"]), f, br))
            for _n, f, br in sorted(cands, key=lambda c: (-c[0], c[1])):
                if got >= BRIDGES_SIDE:
                    break
                n, _s, _d = owner(self.S, br["lat"], br["lon"])
                st = dict(br, category="bridge", categories=["bridge"])
                top = ", ".join(sorted(br["types"]))[:60]
                if self.add_site("tactical band", side, st, f"Bridge near {n}",
                                 f"real DCS bridge on a supply road ({top}), {f:.0f} km behind the front"):
                    got += 1

    def interior(self, sides, want: int):
        """Real DCS sites more than INTERIOR_KM from every base (and within 60 km of one), the
        biggest first, each owned by `sides` and 2+ km from any objective: army bases get an
        armour garrison and their HQ buildings, infrastructure sites a scenery target. Up to
        `want` objectives (what the interior share still lacks)."""
        import scenery

        B = self.S["bases"]
        land = [b for b in B.values() if b["kind"] in ("airfield", "fob")]

        def nearest(la, lo):
            return min(((n, b, km(la, lo, b["lat"], b["lon"])) for n, b in B.items()
                        if b["kind"] in ("airfield", "fob")), key=lambda t: t[2])

        def compass(a, b, c, d):
            return ("N", "NE", "E", "SE", "S", "SW", "W", "NW")[int((bearing(a, b, c, d) + 22.5) % 360 // 45)]

        taken = [p for v in self.placed.values() for p in v]
        ORDER = ("army", "power", "fuel", "commandcenter", "comms", "ammo", "ware", "factory")
        queues: dict[str, list] = {c: [] for c in ORDER}
        for st in self.sites:
            cat = st["category"]
            n_b = len(st["buildings"])
            if cat not in queues or (n_b < max(2, scenery.CAT_MIN.get(cat, 2)) and cat != "power"):
                continue
            if n_b > 120:
                continue  # a city's sprawl of generic sheds, not a target site
            queues[cat].append(("site", n_b, st))
        for mb in self.mil:
            queues["army"].append(("army", mb["buildings"], mb))
        for q in queues.values():
            q.sort(key=lambda c: -c[1])
        n_land = {sd: sum(1 for b in land if b["side"] == sd) for sd in ("blue", "red")}
        tot = max(1, sum(n_land[sd] for sd in sides))
        quota = {sd: max(1, round(want * n_land[sd] / tot)) if want else 0 for sd in sides}
        picked: list[tuple[float, float]] = []

        def in_band(cat, la, lo) -> bool:
            """Depth bands by target set (targets.BANDS): tactical sites 10-40 km behind the
            front, operational 30-100 km, strategic where the real ones stand."""
            band = targets.BAND_OF.get("command" if cat == "army" else cat, "operational")
            if cat == "army":
                band = "operational"
            f = self.front_km(la, lo)
            if f is None or band == "strategic":
                return True
            lo_km, hi_km = next((b[1], b[2]) for b in targets.BANDS if b[0] == band)
            return lo_km <= f <= hi_km

        deep = {sd: 0 for sd in sides}  # picks more than 100 km behind the front, per side
        strat = {sd: 0 for sd in sides}

        def take(side, cat):
            q = queues[cat]
            strategic = targets.BAND_OF.get(cat) == "strategic"
            # depth: a real air campaign hits the strategic sets too, but most strike missions
            # should be short (41 % of Mole Cricket's targets were 100+ km back): at most
            # DEEP_SHARE of the picks that deep, STRATEGIC_SHARE strategic
            if strategic and strat[side] >= max(1, STRATEGIC_SHARE * quota[side]):
                return 0
            for k, (kind, size, st) in enumerate(q):
                la, lo = st["lat"], st["lon"]
                n, b, d = nearest(la, lo)
                far = 100 if strategic else 60
                if d <= INTERIOR_KM or d > far or b["side"] != side or not in_band(cat, la, lo):
                    continue
                f = self.front_km(la, lo)
                if f is not None and f > 100 and deep[side] >= max(1, DEEP_SHARE * quota[side]):
                    continue
                if any(km(la, lo, a, c) < 2.0 for a, c in taken) or any(km(la, lo, a, c) < 10.0 for a, c in picked):
                    continue
                del q[k]
                where = f"{compass(b['lat'], b['lon'], la, lo)} of {n}"
                got = 0
                if kind == "army":
                    top = ", ".join(t for t, _ in sorted(st["types"].items(), key=lambda x: -x[1])[:2])
                    if self.add("interior", side, "armor", f"Armour Garrison {where}", la, lo,
                                f"real DCS army base ({size} bldgs: {top}), {d:.0f} km from any base"):
                        got += 1
                        r = max(200, min(700, int(st.get("radius_m", 300))))
                        # the armour and its HQ buildings are one site (partner); the ammo depot
                        # stands apart, by a road
                        got += self.add("interior", side, "scenery", f"Garrison HQ {where}", *move(la, lo, 0, 0.05),
                                        "its barracks and HQ buildings",
                                        f", category: commandcenter, radius_m: {r}, max_buildings: 8, "
                                        f"types: [KASERNE, MILITARY_BUILDING, BARRACK, KAZARMA, AVIASHTAB]",
                                        partner=(la, lo))
                else:
                    label = scenery.CAT_LABEL.get(cat, cat.title())
                    cats = st.get("categories") or [cat]
                    got += self.add_site("interior", side, st, f"{label} {where}",
                                         f"real DCS {cat} site ({size} bldgs{': ' + ', '.join(cats) if len(cats) > 1 else ''})"
                                         f", {d:.0f} km from any base, {self.front_km(la, lo) or 0:.0f} km behind the "
                                         f"front")
                if got:
                    picked.append((la, lo))
                    taken.append((la, lo))
                    if f is not None and f > 100:
                        deep[side] += 1
                    if strategic:
                        strat[side] += 1
                    return got
            return 0

        for side in sides:
            n = 0
            for _round in range(20):
                before = n
                for cat in ORDER:
                    if n >= quota[side]:
                        break
                    n += take(side, cat)
                if n >= quota[side] or n == before:
                    break

    def coast(self, sides):
        B = self.S["bases"]
        cap = {"coastal": 2, "ship": 3, "oil": 3}  # per side: a naval layer, not a fleet per airfield
        for side in sides:
            caps = faction_caps(self.S, side)
            done = {k: 0 for k in cap}
            for n, b in B.items():
                if b["side"] != side or b["kind"] != "airfield":
                    continue
                if all(done[k] >= cap[k] for k in cap):
                    break
                la, lo = b["lat"], b["lon"]
                sea = None
                for brg in range(0, 360, 20):
                    for dk in (10, 20, 30):
                        p = move(la, lo, brg, dk)
                        if self.open_sea(*p):  # the sea, not a canal or lake
                            sea = (brg, dk)
                            break
                    if sea:
                        break
                if not sea:
                    continue
                brg, dk = sea
                if caps["coastal"] and done["coastal"] < cap["coastal"]:
                    done["coastal"] += self.try_add("coast", side, "coastal", f"Coastal Missiles {n}", n,
                                                    [move(la, lo, brg, max(2, dk - f)) for f in (6, 9, 12)],
                                                    "anti-ship missile site on the shore")
                if caps["naval"] and done["ship"] < cap["ship"]:
                    done["ship"] += self.try_add("coast", side, "ship", f"Naval Group {n}", n,
                                                 [move(la, lo, brg, dk + f) for f in (15, 25, 10)], "warship group offshore")
                if done["oil"] < cap["oil"]:
                    done["oil"] += self.try_add("coast", side, "oil", f"Oil Platform {n}", n,
                                                [move(la, lo, brg + o, dk + 20) for o in (25, -25, 0)],
                                                "offshore oil platform (income)")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("check")
    s.add_argument("spec", type=Path)
    s = sub.add_parser("plan")
    s.add_argument("spec", type=Path)
    s.add_argument("--side", default="both", choices=("blue", "red", "both"))
    s.add_argument("--only", default="roads,belt,rear,bridges,interior,coast")
    s.add_argument("--max", type=int, default=-1, help="objectives to add at most (default: up to the targets + 20%%)")
    a = p.parse_args()
    S = read_spec(a.spec.resolve())
    for lvl, text in check_lines(S):
        print(("WARNING: " if lvl == "warn" else "") + text)
    if a.cmd == "check":
        return
    sides = ("blue", "red") if a.side == "both" else (a.side,)
    P = Planner(S)
    only = set(a.only.split(","))
    if "roads" in only:
        if not S["roads"]:
            print("# (no roads.json beside the spec: run roads.py first so armour can stand on the real roads)")
        P.roads(sides)
    if "belt" in only:
        P.belt(sides)
    if "rear" in only:
        P.rear(sides)
    if "bridges" in only:
        P.bridges_layer(sides)
    if "interior" in only:
        # what the interior share still lacks (with the objectives proposed so far), + 20 %
        m0 = metrics(S)
        t0 = TARGETS.get(S["perf"], TARGETS[1])
        n_new = len(P.items)
        n_int = m0["interior"] + sum(1 for it in P.items if "interior" in it[2])
        share = t0["interior_share"]
        lack = math.ceil(max(0.0, share * (m0["objectives"] + n_new) - n_int) / (1 - share) * 1.2)
        P.interior(sides, lack)
    if "coast" in only:
        P.coast(sides)
    m = metrics(S)
    t = TARGETS.get(S["perf"], TARGETS[1])
    want = max(t["objectives"], t["obj_per_base"] * m["bases"])
    budget = a.max if a.max >= 0 else max(0, int(want * 1.2) - m["objectives"])
    keep = sorted(sorted(P.items)[:budget], key=lambda x: x[1])
    print(f"\n# layers.py plan: {len(keep)} of {len(P.items)} proposed objectives (budget {budget}: up to "
          f"{int(want * 1.2)} for performance {S['perf']}; --max to change). Paste under `objectives:`, rerun roads/"
          f"build; the builder moves each onto clear ground; give SAMs/EWRs `iads:` links")
    groups: dict[str, list[str]] = {}
    for _p, _o, g, line in keep:
        groups.setdefault(g, []).append(line)
    for group, lines in groups.items():
        print(f"\n# --- {group} ({len(lines)})")
        print("\n".join(lines))
    if not P.mil:
        print(f"\n# (no DCS building dump for {S['theater']}: armour/missiles/infrastructure could not snap to real "
              f"sites - scenery.py lua/import)")


if __name__ == "__main__":
    main()
