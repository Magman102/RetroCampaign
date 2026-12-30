"""DCS's own things first: the map's heliports and buildings before anything of our own.

    python ingame.py find THEATER LAT LON [--km 25]     heliports and military bases near a point (FOB sites)
    python ingame.py heliports THEATER                  every heliport of a map, with its number of pads
    python ingame.py check SPEC.yaml [--km 8] [--write] what each FOB and building of a spec could use

Two sources, both already on this PC:
  - heliports: DCS's own helicopter bases ("H FRG 04", "HC01") with every painted pad, from
    pydcs's copy of the map's airfield list (airport_cache.py: `heliport`, `pads`). They are
    real DCS airbases: AI and players start on them, no FARP has to be placed.
  - buildings: every infrastructure building of the map with its exact position, listed inside
    DCS by the Lua script of `scenery.py lua` and read back with `scenery.py import`
    (world.searchObjects: the map's own objects, not a guess from a picture). Maps without a
    dump yet keep the heliports only; `check` says so.

build_campaign.py uses it on every build, on by default (campaign.ingame: false turns it off):
  - a FOB within HELIPORT_M of a DCS heliport uses that heliport: its pads are the FOB's
    pads, and no FARP is placed (spec: `heliport: none`, or a name to pick one);
  - a FOB standing in a DCS barracks (BUILDINGS_M) uses those buildings as its command post,
    barracks and garages, and none of its own are placed (`buildings: none` turns it off);
  - the two ZELL launchers and the airwing's warehouse have no in-game counterpart: at every FOB
    they are placed on ground that is clear of the map's pads, buildings, roads, towns, woods and water;
  - a placeholder building (ammo, comms, command, power, factory, strike) within TARGET_M of a
    map building of its kind becomes that building (`fixed: true` or `ingame: false` keeps it).
The converter reads the result from the campaign yaml (`retrocampaign_ingame_bases`,
converter/ingame.py).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Iterable, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402
import airport_cache  # noqa: E402
import scenery  # noqa: E402

YAML_KEY = "retrocampaign_ingame_bases"  # converter/ingame.py KEY
HELIPORT_M = 1500.0    # a FOB this close to a DCS heliport uses it
BUILDINGS_M = 700.0    # a FOB's buildings are looked for this far out
TARGET_M = 1500.0      # a placeholder building becomes a map building this close
MIN_PADS = 2           # auto never picks a one-pad heliport (hospital roofs, radar posts); a name does
MEDICAL_RX = re.compile(r"\bmed\b|hospital", re.I)

#: a FOB's buildings, as Retribution's own FOB layout has them (fob1.yaml: 1 command centre,
#: 3 barracks, 2 garages): (role, how many, type names, type names when there are none of those).
#: Germany has Kasernen, Sinai BARRACK_0n, Syria's bases are CG_BUILDING, airfield buildings and bunkers.
FOB_ROLES = (
    ("command", 1, re.compile(r"MILITARY_BUILDING|HEADQUARTER|KASERNE|ARMY_OFFICE|CG_BUILDING|^KDP", re.I),
     re.compile(r"AIRFIELDS_BUILDING|BARRACK", re.I)),
    ("barracks", 3, re.compile(r"KASERNE|BARRACK|MILITARY_BUILDING|ARMY_OFFICE", re.I),
     re.compile(r"AIRFIELDS_BUILDING|CG_BUILDING", re.I)),
    ("garage", 2, re.compile(r"TANK_HANGAR|HANGAR_MILLITARY|TANKCOVER|HANGARCOVERED|HANGAR_COVER|HUNGAR_|WORKSHOP", re.I),
     re.compile(r"BUNKERHILL|WAREHOUSE|^HANGAR|_HANGAR", re.I)),
)
#: fewer military buildings (scenery.is_military) than this, or fewer that fit a role, is no
#: barracks (a lone airfield hut by a warehouse): the FOB keeps Retribution's compound
FOB_MIN_BUILDINGS = 3

#: placeholder objective -> the building categories (scenery.py) that are the real thing, best first
TARGET_CATEGORIES = {"power": ("power",), "comms": ("comms",), "ammo": ("ammo",), "command": ("commandcenter",),
                     "factory": ("factory",), "strike": ("ware", "fuel", "factory")}
#: what `check` looks for beside a motorpool or an early-warning radar: they stay vehicles and
#: units, but belong next to the map's own vehicle halls and radar posts
VEHICLE_HALL_RX = re.compile(r"TANK_HANGAR|HANGAR_MILLITARY|TANKCOVER|HANGARCOVERED", re.I)
RADAR_RX = re.compile(r"RSP-10|RSP_|RADAR", re.I)

ZELL_SIDE_M = 70.0     # the two launchers stand this far apart (converter links.ZELL_SPACING_M)
ZELL_HALF_M = 28.0     # clear ground round each
ZELL_PAD_M = 90.0      # from the nearest helicopter pad
BUILDING_M = 45.0      # from the nearest map building (the dump has no sizes)
CLIMB_M = 500.0        # the ground under a rocket climb that should be open


def km(a: float, b: float, c: float, d: float) -> float:
    return scenery.km(a, b, c, d)


# ---------------------------------------------------------------- heliports
def heliports(theater: str) -> list[dict[str, Any]]:
    """The map's own heliports: airport_cache rows with `pads` [[x, y, stand name], ...]."""
    return [r for r in airport_cache.load(theater) if r.get("heliport")]


def heliports_near(theater: str, x: float, y: float, within_m: float, taken: Iterable[str] = (),
                   min_pads: int = MIN_PADS) -> list[tuple[float, dict]]:
    """(distance m, heliport), nearest first; no hospital pads and none in `taken`."""
    taken = set(taken)
    out = []
    for h in heliports(theater):
        if h["name"] in taken or len(h["pads"]) < min_pads or MEDICAL_RX.search(h["name"]):
            continue
        d = math.hypot(h["x"] - x, h["y"] - y)
        if d <= within_m:
            out.append((d, h))
    return sorted(out, key=lambda t: t[0])


def heliport_named(theater: str, name: str) -> Optional[dict]:
    want = " ".join(str(name).split()).lower()
    return next((h for h in heliports(theater) if h["name"].lower() == want or str(h["id"]) == want), None)


# ---------------------------------------------------------------- buildings
def fob_buildings(theater: str, lat: float, lon: float, radius_m: float = BUILDINGS_M,
                  used: Iterable[str] = ()) -> list[dict[str, Any]]:
    """The map's own buildings that serve as this FOB's command post, barracks and garages
    (nearest first), each with its `role`; [] when the FOB does not stand in a barracks."""
    used = {str(u) for u in used}
    near = [b for _, b in scenery.nearby(theater, lat, lon, radius_m / 1000) if str(b["id"]) not in used]
    if sum(scenery.is_military(b["type"]) for b in near) < FOB_MIN_BUILDINGS:
        return []
    out: list[dict[str, Any]] = []
    have: set[str] = set()
    for role, count, first, second in FOB_ROLES:
        rows = [b for rx in (first, second) for b in near if rx.search(b["type"])]
        for b in rows:
            if count and str(b["id"]) not in have:
                have.add(str(b["id"]))
                out.append(dict(b, role=role))
                count -= 1
        if role == "command" and not out:
            return []
    return out if len(out) >= FOB_MIN_BUILDINGS else []


def target_building(theater: str, otype: str, lat: float, lon: float, within_m: float = TARGET_M,
                    used: Iterable[str] = ()) -> Optional[tuple[float, str, dict]]:
    """(distance m, category, building) of the nearest map building of a placeholder's kind. A
    category earlier in TARGET_CATEGORIES wins over a nearer one of a later category."""
    used = {str(u) for u in used}
    for cat in TARGET_CATEGORIES.get(otype, ()):
        for d, b in scenery.nearby(theater, lat, lon, within_m / 1000, cat):
            if str(b["id"]) not in used:
                return d * 1000, cat, b
    return None


# ---------------------------------------------------------------- clear ground
class Ground:
    """What stands on the map round a point: DCS's painted layers (dcs_surface.py: town, forest,
    water, road, apron and pad), the dumped buildings and the heliport's pads."""

    def __init__(self, theater: str, terrain, x: float, y: float, reach_m: float, pads: list) -> None:
        import dcs_surface
        from dcs.mapping import Point

        self.x, self.y = x, y
        srf = dcs_surface.for_theater(_ret.theater_key(theater))
        self.area = dcs_surface.SurfaceArea(srf, x, y, reach_m) if srf is not None else None
        ll = Point(x, y, terrain).latlng()
        self.buildings = []
        for _, b in scenery.nearby(theater, ll.lat, ll.lng, reach_m / 1000, sam_sites=True):
            p = _point(b, terrain)
            self.buildings.append((p.x, p.y))
        self.pads = [(p[0], p[1]) for p in pads]

    def _window(self, x: float, y: float, half: float):
        r0, r1, c0, c1 = self.area._box(x, y, half)
        return self.area.cls[r0:r1, c0:c1]

    def clear(self, x: float, y: float, half: float, pad_m: float, building_m: float = BUILDING_M,
              others: Iterable[tuple[float, float, float]] = ()) -> bool:
        if any(math.hypot(x - a, y - b) < pad_m for a, b in self.pads):
            return False
        if any(math.hypot(x - a, y - b) < building_m for a, b in self.buildings):
            return False
        if any(math.hypot(x - a, y - b) < m for a, b, m in others):
            return False
        if self.area is not None:
            import dcs_surface

            w = self._window(x, y, half)
            # (NONE is ground the map paints nothing on: open country on Syria and Sinai)
            return bool(w.size) and bool(((w == dcs_surface.OPEN) | (w == dcs_surface.NONE)).all())
        return True

    def climb_cost(self, x: float, y: float, heading: float) -> float:
        """Share (0-1) of the ground under a launch along `heading` (deg) that is not open, plus
        the buildings and pads it passes over."""
        a = math.radians(heading)
        blocked = n = 0
        for d in range(60, int(CLIMB_M) + 1, 30):
            for side in (-0.08, 0.0, 0.08):
                px, py = x + d * math.cos(a + side), y + d * math.sin(a + side)
                n += 1
                if self.area is not None:
                    import dcs_surface

                    w = self._window(px, py, 6)
                    if w.size and bool(((w == dcs_surface.TOWN) | (w == dcs_surface.FOREST)).any()):
                        blocked += 1
                        continue
                if any(math.hypot(px - bx, py - by) < 40 for bx, by in self.buildings) or any(
                        math.hypot(px - bx, py - by) < 60 for bx, by in self.pads):
                    blocked += 1
        return blocked / n


def _point(b: dict, terrain):
    from dcs.mapping import LatLng, Point

    return Point.from_latlng(LatLng(float(b["lat"]), float(b["lon"])), terrain)


def _ring(reach_m: float, step: float = 20.0, start: float = 0.0):
    n = int(reach_m // step)
    cells = [(i * step, j * step) for i in range(-n, n + 1) for j in range(-n, n + 1)
             if start <= math.hypot(i * step, j * step) <= reach_m]
    return sorted(cells, key=lambda c: (round(math.hypot(*c)), c))


def zell_ground(ground: Ground, reach_m: float = 600.0) -> list[list[float]]:
    """[[x, y, heading], [x, y, heading]] for the FOB's two ZELL launchers: side by side on open
    ground as near to (ground.x, ground.y) as it goes, clear of DCS's pads, buildings and roads,
    facing the way with the most open ground under the climb. [] when nothing fits."""
    best: Optional[tuple[float, list[list[float]]]] = None
    for dx, dy in _ring(reach_m):
        d = math.hypot(dx, dy)
        if best is not None and d / 1000 >= best[0]:
            break  # farther centres can only score worse
        cx, cy = ground.x + dx, ground.y + dy
        # (the middle too: nothing between the two)
        if not ground.clear(cx, cy, ZELL_HALF_M / 2, ZELL_PAD_M * 0.7):
            continue
        for h in range(0, 360, 15):
            a = math.radians(h + 90)
            pair = [(cx + s * ZELL_SIDE_M / 2 * math.cos(a), cy + s * ZELL_SIDE_M / 2 * math.sin(a)) for s in (-1, 1)]
            if not all(ground.clear(x, y, ZELL_HALF_M, ZELL_PAD_M) for x, y in pair):
                continue
            # (a blocked climb counts as 400 m farther out: near the pads comes first)
            score = d / 1000 + 0.4 * sum(ground.climb_cost(x, y, h) for x, y in pair) / 2
            if best is None or score < best[0]:
                best = (score, [[round(x, 1), round(y, 1), float(h)] for x, y in pair])
    return best[1] if best else []


def supply_ground(ground: Ground, zell: list, reach_m: float = 600.0) -> Optional[list[float]]:
    """[x, y] for the warehouse the airwing is built on: the nearest open ground."""
    others = [(z[0], z[1], 60.0) for z in zell]
    for dx, dy in _ring(reach_m, start=40.0):
        x, y = ground.x + dx, ground.y + dy
        if ground.clear(x, y, 16.0, 70.0, 35.0, others):
            return [round(x, 1), round(y, 1)]
    return None


def beside_pads(theater: str, terrain, x: float, y: float, pads: list) -> tuple[list, Optional[list]]:
    """(ZELL launchers, warehouse spot) on clear ground round a FOB's pads at (x, y)."""
    ground = Ground(theater, terrain, x, y, 1700.0, pads)
    zell = zell_ground(ground)
    return zell, supply_ground(ground, zell)


# ---------------------------------------------------------------- one FOB
def plan_fob(theater: str, terrain, fob: dict[str, Any], pos, taken: Iterable[str] = (),
             used: Iterable[str] = ()) -> dict[str, Any]:
    """What DCS already has where a FOB stands. {"heliport": row or None, "heliport_m": m,
    "buildings": [...], "zell": [[x, y, heading]...], "supply": [x, y] or None, "notes": [...]}"""
    notes: list[str] = []
    want = fob.get("heliport", "auto")
    heli, dist = None, 0.0
    if want is False or str(want).lower() in ("none", "false", "off"):
        notes.append("heliport: none (spec)")
    elif want is True or str(want).lower() == "auto":
        near = heliports_near(theater, pos.x, pos.y, HELIPORT_M, taken)
        if near:
            dist, heli = near[0]
    else:
        heli = heliport_named(theater, str(want))
        if heli is None:
            raise SystemExit(f"FOB {fob.get('name')}: no DCS heliport '{want}' on {theater} "
                             f"(ingame.py heliports {theater})")
        dist = math.hypot(heli["x"] - pos.x, heli["y"] - pos.y)
        if heli["name"] in set(taken):
            raise SystemExit(f"FOB {fob.get('name')}: heliport {heli['name']} already belongs to another base")
        if dist > 2800:
            notes.append(f"heliport {heli['name']} is {dist:.0f} m away: outside the FOB's capture ring, move the FOB")
    ll = pos.latlng()
    buildings: list[dict] = []
    if str(fob.get("buildings", "auto")).lower() not in ("none", "false", "off"):
        buildings = fob_buildings(theater, ll.lat, ll.lng, used=used)
        if not buildings and heli is not None:  # the barracks may lie on the heliport's other side
            buildings = fob_buildings(theater, heli["lat"], heli["lon"], used=used)
    zell: list = []
    supply = None
    if heli is not None:
        zell, supply = beside_pads(theater, terrain, heli["x"], heli["y"], heli["pads"])
        if not zell:
            notes.append("no clear ground for the ZELL launchers within 600 m of the heliport")
    return {"heliport": heli, "heliport_m": dist, "buildings": buildings, "zell": zell, "supply": supply,
            "notes": notes}


def campaign_entry(plan: dict[str, Any], terrain) -> dict[str, Any]:
    """The FOB's entry in the campaign yaml (`retrocampaign_ingame_bases`, converter/ingame.py)."""
    e: dict[str, Any] = {}
    h = plan["heliport"]
    if h is not None:
        e["heliport"] = h["name"]
        e["heliport_id"] = int(h["id"])
        e["pads"] = len(h["pads"])
    if plan["zell"]:
        e["zell"] = plan["zell"]
    if plan["supply"]:
        e["supply"] = plan["supply"]
    if plan["buildings"]:
        e["buildings"] = []
        for b in plan["buildings"]:
            p = _point(b, terrain)
            e["buildings"].append({"type": b["type"], "role": b["role"], "id": str(b["id"]),
                                   "x": round(p.x, 1), "y": round(p.y, 1)})
    return e


# ---------------------------------------------------------------- commands
def _bases_file(theater: str) -> list[dict]:
    f = scenery.DATA / f"military_{scenery.map_folder(theater)}.json"
    return json.loads(f.read_text(encoding="utf-8"))["bases"] if f.is_file() else []


def no_dump_hint(theater: str) -> str:
    return (f"no building dump for {theater}: only its heliports are known. Run the list script once in DCS "
            f"(`scenery.py lua {theater} --miz`, fly the mission until 'Building dump done'), then "
            f"`scenery.py import {theater}` and `scenery.py bases {theater}`")


def cmd_find(a) -> None:
    rows = sorted(((km(a.lat, a.lon, h["lat"], h["lon"]), h) for h in heliports(a.theater)), key=lambda t: t[0])
    print(f"DCS heliports within {a.km:g} km (a FOB within {HELIPORT_M:.0f} m uses it):")
    for d, h in rows:
        if d <= a.km:
            note = "  hospital pad" if MEDICAL_RX.search(h["name"]) else "" if len(h["pads"]) >= MIN_PADS else \
                "  one pad: only with `heliport: " + h["name"] + "`"
            print(f"  {d:5.1f} km  {h['name']:20} {len(h['pads'])} pads  [{h['lat']:.5f}, {h['lon']:.5f}]{note}")
    if not scenery.load(a.theater):
        print(no_dump_hint(a.theater))
        return
    print(f"Military bases (the map's own barracks, `scenery.py bases`) within {a.km:g} km:")
    for d, m in sorted(((km(a.lat, a.lon, m["lat"], m["lon"]), m) for m in _bases_file(a.theater)),
                       key=lambda t: t[0]):
        if d <= a.km:
            top = ", ".join(f"{t} x{n}" for t, n in sorted(m["types"].items(), key=lambda x: -x[1])[:3])
            print(f"  {d:5.1f} km  {m['kind']:9} {m['buildings']:3} buildings, r {m['radius_m']} m  "
                  f"[{m['lat']:.5f}, {m['lon']:.5f}]  {top}")


def cmd_heliports(a) -> None:
    rows = heliports(a.theater)
    for h in sorted(rows, key=lambda h: h["name"]):
        print(f"  {h['id']:4}  {h['name']:28} {len(h['pads']):2} pads  [{h['lat']:.5f}, {h['lon']:.5f}]")
    print(f"{len(rows)} heliports on {a.theater}, {sum(len(h['pads']) >= MIN_PADS for h in rows)} with "
          f"{MIN_PADS} or more pads")


def _swap_at(line: str, lat: float, lon: float) -> str:
    """A one-line spec entry with its `at:` replaced ([lat, lon] or {near: ...})."""
    return re.sub(r"\bat:\s*(\[[^\]]*\]|\{[^}]*\})", f"at: [{lat:.5f}, {lon:.5f}]", line, count=1)


def cmd_check(a) -> None:
    """Every FOB, placeholder building, motorpool and EWR of a spec against what the map has."""
    import dcs_charts
    import yaml
    from dcs.mapping import LatLng, Point

    path = a.spec.resolve()
    with open(path, encoding="utf-8", newline="") as fh:  # keep the file's own line endings
        text = fh.read()
    spec = yaml.safe_load(text)
    theater = spec["campaign"]["theater"]
    lite = dcs_charts.LiteTerrain(theater)
    dump = bool(scenery.load(theater))
    aps = {r["name"]: r for r in airport_cache.load(theater)}
    bases: dict[str, tuple[float, float, str]] = {}
    for b in spec.get("airfields", []):
        ap = aps.get(str(b["airport"])) or next((r for r in aps.values() if str(r["id"]) == str(b["airport"])), None)
        if ap:
            bases[ap["name"]] = (ap["lat"], ap["lon"], str(b["side"]).lower())
    for f in spec.get("fobs", []):
        if isinstance(f.get("at"), (list, tuple)):
            bases[f["name"]] = (float(f["at"][0]), float(f["at"][1]), str(f["side"]).lower())

    def where(at) -> Optional[tuple[float, float]]:
        if isinstance(at, (list, tuple)):
            return float(at[0]), float(at[1])
        if isinstance(at, dict) and "lat" in at:
            return float(at["lat"]), float(at["lon"])
        if isinstance(at, dict) and at.get("near") in bases:
            bl, bo, _ = bases[at["near"]]
            k, br = float(at.get("km", 3)), math.radians(float(at.get("bearing", 0)))
            return bl + k * math.cos(br) / 110.6, bo + k * math.sin(br) / (111.3 * math.cos(math.radians(bl)))
        return None

    def side_of(la: float, lo: float) -> str:
        return min(bases.values(), key=lambda v: km(la, lo, v[0], v[1]))[2]

    def base_km(la: float, lo: float) -> float:
        return min(km(la, lo, v[0], v[1]) for v in bases.values())

    import sam_emplacements

    print(f"{'FOB':26} DCS has")
    taken: set[str] = {n for n in bases}
    used: set[str] = set()
    for f in spec.get("fobs", []):
        at = where(f["at"])
        if at is None:
            continue
        pos = Point.from_latlng(LatLng(*at), lite)
        plan = plan_fob(theater, lite, f, pos, taken, used)
        h = plan["heliport"]
        if h:
            taken.add(h["name"])
        used |= {str(b["id"]) for b in plan["buildings"]}
        parts = [f"heliport {h['name']} ({len(h['pads'])} pads, {plan['heliport_m']:.0f} m)" if h else "no heliport here"]
        parts.append(f"{len(plan['buildings'])} buildings for its compound" if plan["buildings"] else
                     "no barracks here" if dump else "buildings unknown")
        print(f"{f['name']:26} {'; '.join(parts + plan['notes'])}")
        on = sam_emplacements.pad_near(theater, *at, sam_emplacements.FOB_ON_SITE_M)
        if on:
            print(f"{'':26}   ON A PREPARED SAM SITE ({len(on[1]['launchers'])} launcher pads): move the FOB off it")
        if h is None or not plan["buildings"]:
            hs = heliports_near(theater, pos.x, pos.y, a.km * 1000, taken) if h is None else []
            ms = sorted((km(*at, m["lat"], m["lon"]), m["kind"], m["buildings"], m["lat"], m["lon"])
                        for m in _bases_file(theater))[:1]
            for d, near in hs[:1]:
                print(f"{'':26}   nearest heliport {near['name']} {d / 1000:.1f} km at [{near['lat']:.5f}, {near['lon']:.5f}]")
            for d, kind, n, la, lo in ms if not plan["buildings"] else []:
                if d <= a.km:
                    print(f"{'':26}   nearest barracks: {kind}, {n} buildings, {d:.1f} km at [{la:.5f}, {lo:.5f}] "
                          "(move the FOB there, `military: true`, then roads.py)")
    if not dump:
        print(no_dump_hint(theater))
        return

    halls = [b for b in scenery.load(theater) if VEHICLE_HALL_RX.search(b["type"]) and not b.get("sam_site")]
    radars = [b for b in scenery.load(theater) if RADAR_RX.search(b["type"])]
    lines = text.splitlines(keepends=True)
    changed = 0
    print(f"\n{'Objective':40} nearest thing DCS has (within {a.km:g} km, on the same side)")
    for o in spec.get("objectives", []):
        otype = str(o.get("type", "")).lower()
        at = where(o.get("at"))
        if at is None or o.get("fixed") or o.get("ingame") is False:
            continue
        side = str(o.get("side", "red")).lower()
        new = None
        if otype in TARGET_CATEGORIES:
            for cat in TARGET_CATEGORIES[otype]:
                got = next(((d, b) for d, b in scenery.nearby(theater, *at, a.km, cat)
                            if str(b["id"]) not in used and side_of(b["lat"], b["lon"]) == side), None)
                if got:
                    new = (got[0], got[1], cat)
                    break
        elif otype in ("motorpool", "ewr"):
            pool = halls if otype == "motorpool" else radars
            rows = sorted(((km(*at, b["lat"], b["lon"]), b["id"], b) for b in pool
                           if abs(b["lat"] - at[0]) < a.km / 110 and str(b["id"]) not in used), key=lambda t: t[:2])
            got = next(((d, b) for d, _, b in rows if d <= a.km and side_of(b["lat"], b["lon"]) == side
                        and (otype == "ewr" or base_km(b["lat"], b["lon"]) > 3.6)), None)
            if got:
                new = (got[0], got[1], None)
        else:
            continue
        label = str(o.get("name", otype))
        if new is None:
            print(f"{label:40} nothing: stays as placed ({otype})")
            continue
        d, b, cat = new
        used |= {str(x["id"]) for _, x in scenery.nearby(theater, b["lat"], b["lon"], 0.25)}
        what = f"becomes `type: scenery, category: {cat}`" if cat else "moves beside it"
        print(f"{label:40} {b['type']} {d:.1f} km at [{b['lat']:.5f}, {b['lon']:.5f}]: {what}")
        if a.write:
            rx = re.compile(r"name:\s*[\"']?" + re.escape(label) + r"[\"']?\s*[,}]")
            for i, line in enumerate(lines):
                if rx.search(line) and re.search(rf"\btype:\s*{otype}\b", line) and "at:" in line:
                    line = _swap_at(line, b["lat"], b["lon"])
                    if cat:
                        line = re.sub(rf"\btype:\s*{otype}\b", "type: scenery", line, count=1)
                        end = line.rindex("}")
                        line = (line[:end] + f", category: {cat}, radius_m: 250, max_buildings: 6, fallback: {otype}"
                                + line[end:])
                    lines[i] = line
                    changed += 1
                    break
            else:
                print(f"{'':40}   (not a one-line entry: change it by hand)")
    if a.write and changed:
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write("".join(lines))
        print(f"\n{changed} objectives rewritten in {path.name}: run layers.py check and build again")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("find")
    s.add_argument("theater")
    s.add_argument("lat", type=float)
    s.add_argument("lon", type=float)
    s.add_argument("--km", type=float, default=25)
    s = sub.add_parser("heliports")
    s.add_argument("theater")
    s = sub.add_parser("check")
    s.add_argument("spec", type=Path)
    s.add_argument("--km", type=float, default=8)
    s.add_argument("--write", action="store_true", help="put the objective moves into the spec")
    a = p.parse_args()
    globals()["cmd_" + a.cmd](a)


if __name__ == "__main__":
    main()
