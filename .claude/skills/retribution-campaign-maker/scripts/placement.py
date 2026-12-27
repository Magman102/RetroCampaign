"""Where a campaign puts its armour, EWR, missile and coastal groups: distance to the nearest
supply route, which route (front / rear) and how far along it, distance to the front (the
middle of each front route), to its own and the enemy's bases, to the nearest group of the
same kind, and its altitude. The measurements behind SKILL.md "Armour, EWR and Scud
placement" (best-practices.md).

    python placement.py [CAMPAIGN.yaml ...]     (default: Falcon, Blackball, Scenic Merge + all shipped)
"""

from __future__ import annotations

import math
import statistics
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402
import airport_cache  # noqa: E402
import survey  # noqa: E402
import yaml  # noqa: E402
from dcs import lua  # noqa: E402

T = survey.ids()
rev = {t: c for c, ts in T.items() for t in ts}
CATS = ("armor", "ewr", "missile", "coastal")


def seg_proj(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy or 1e-9
    t = max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    q = (a[0] + t * dx, a[1] + t * dy)
    return math.hypot(p[0] - q[0], p[1] - q[1]), t


def on_route(p, pts):
    """(distance to polyline, distance along it from pts[0], total length)"""
    best, along, acc = 1e18, 0, 0
    for a, b in zip(pts, pts[1:]):
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        d, t = seg_proj(p, a, b)
        if d < best:
            best, along = d, acc + t * L
        acc += L
    return best, along, acc


def probe(yaml_path):
    y = yaml.safe_load(open(yaml_path, encoding="utf-8"))
    z = zipfile.ZipFile(yaml_path.parent / y["miz"])
    m = lua.loads(z.read("mission").decode("utf-8", "replace"))["mission"]
    wh = lua.loads(z.read("warehouses").decode("utf-8", "replace"))["warehouses"]
    aps = {a["id"]: a for a in airport_cache.load(str(y["theater"]))}
    cps = []
    for k, a in (wh.get("airports") or {}).items():
        coal = str(a.get("coalition", "NEUTRAL")).upper()
        if coal in ("BLUE", "RED") and int(k) in aps:
            ap = aps[int(k)]
            cps.append((coal.lower(), (ap["x"], ap["y"]), ap["name"]))
    groups = defaultdict(list)
    for side in ("blue", "red"):
        for c in survey.lv((m["coalition"].get(side) or {}).get("country")):
            cid = c.get("id")
            for kind in ("vehicle", "static", "ship"):
                for g in survey.lv((c.get(kind) or {}).get("group")):
                    us = survey.lv(g.get("units"))
                    if us:
                        groups[rev.get(us[0].get("type"), "other")].append((g, cid, us))
    for cat in ("fob", "fob_invisible"):
        for g, cid, us in groups.get(cat, []):
            cps.append(("blue" if cid == survey.CJTF_BLUE else "red", (us[0]["x"], us[0]["y"]), str(g.get("name"))))
    if not cps:
        return None

    def nearest(p):
        return min(cps, key=lambda c: math.dist(p, c[1]))

    routes = []
    for g, cid, us in groups.get("route", []):
        pts = [(q["x"], q["y"]) for q in survey.lv((g.get("route") or {}).get("points"))]
        if len(pts) < 2:
            continue
        a, b = nearest(pts[0]), nearest(pts[-1])
        routes.append({"pts": pts, "a": a, "b": b, "front": a[0] != b[0]})
    fronts = []  # (front point, own-side CP per side)
    for r in routes:
        if r["front"]:
            L = sum(math.dist(p, q) for p, q in zip(r["pts"], r["pts"][1:]))
            acc = 0
            for p, q in zip(r["pts"], r["pts"][1:]):
                s = math.dist(p, q)
                if acc + s >= L / 2:
                    t = (L / 2 - acc) / (s or 1)
                    fronts.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
                    break
                acc += s
    out = defaultdict(list)
    for cat in CATS:
        for g, cid, us in groups.get(cat, []):
            p = (us[0]["x"], us[0]["y"])
            own = nearest(p)
            side = own[0]
            rd, best_r, frac = 1e18, None, None
            for r in routes:
                d, along, L = on_route(p, r["pts"])
                if d < rd:
                    rd, best_r = d, r
                    # fraction from this side's end toward the other end
                    frac = along / L if r["a"][0] == side else 1 - along / L
            enemy = [c for c in cps if c[0] != side]
            pts = survey.lv((g.get("route") or {}).get("points"))
            alt = pts[0].get("alt") if pts else None
            out[cat].append({
                "route_m": rd, "route_kind": ("front" if best_r and best_r["front"] else "rear") if best_r else None,
                "frac": frac if best_r and best_r["front"] else None,
                "front_m": min((math.dist(p, f) for f in fronts), default=None),
                "cp_m": math.dist(p, own[1]),
                "enemy_cp_m": min((math.dist(p, c[1]) for c in enemy), default=None),
                "units": len(us), "alt": alt, "name": str(g.get("name")), "p": p, "side": side,
            })
    # spacing: nearest same-cat neighbour
    for cat, rows in out.items():
        for r in rows:
            r["nn_m"] = min((math.dist(r["p"], q["p"]) for q in rows if q is not r), default=None)
    return {"name": y.get("name"), "routes": len(routes), "front_routes": sum(r["front"] for r in routes),
            "cps": len(cps), "rows": out}


def S(xs, scale=1 / 1000, nd=1):
    xs = [x * scale for x in xs if x is not None]
    if not xs:
        return "-"
    return f"n={len(xs)} p10={survey.pct(xs,.1):.{nd}f} med={statistics.median(xs):.{nd}f} p90={survey.pct(xs,.9):.{nd}f}"


def show(r: dict) -> None:
    print(f"\n=== {r['name']}  ({r['cps']} bases, {r['routes']} routes, {r['front_routes']} front)")
    for cat in CATS:
        rows = r["rows"].get(cat, [])
        if not rows:
            continue
        print(f" {cat:7} n={len(rows)}")
        print(f"   to route km     {S([x['route_m'] for x in rows])}   within 1 km: "
              f"{sum(x['route_m'] < 1000 for x in rows)}, 3 km: {sum(x['route_m'] < 3000 for x in rows)}")
        print(f"   front/rear route {sum(x['route_kind'] == 'front' for x in rows)}/"
              f"{sum(x['route_kind'] == 'rear' for x in rows)}; along front route own->enemy "
              f"{S([x['frac'] for x in rows], 1, 2)}")
        print(f"   to front km     {S([x['front_m'] for x in rows])}")
        print(f"   to own base km  {S([x['cp_m'] for x in rows])}   to enemy base km {S([x['enemy_cp_m'] for x in rows])}")
        print(f"   nearest same km {S([x['nn_m'] for x in rows])}   alt m {S([x['alt'] for x in rows], 1, 0)}")


def main() -> None:
    root = _ret.CONVERTER / "dcs-retribution-dev" / "resources" / "campaigns"
    paths = [Path(p) for p in sys.argv[1:]]
    if paths:
        for p in paths:
            r = probe(p)
            if r:
                show(r)
        return
    fav = ("TheFalconWentOverTheMountain.yaml", "operation_blackball.yaml", "scenic_merge.yaml")
    allrows: dict[str, list] = defaultdict(list)
    for yp in sorted(root.glob("*.yaml")):
        try:
            r = probe(yp)
        except Exception:  # noqa: BLE001 - a campaign this script cannot read
            continue
        if not r:
            continue
        if yp.name in fav:
            show(r)
        for cat, rows in r["rows"].items():
            allrows[cat] += rows
    print("\n=== all campaigns in", root)
    for cat in CATS:
        rows = allrows[cat]
        if rows:
            print(f" {cat:7} n={len(rows)} to route {S([x['route_m'] for x in rows if x['route_m'] < 1e9])} "
                  f"(<1 km {sum(x['route_m'] < 1000 for x in rows) / len(rows):.0%}); front "
                  f"{S([x['front_m'] for x in rows])}; own base {S([x['cp_m'] for x in rows])}; nearest same "
                  f"{S([x['nn_m'] for x in rows])}")


if __name__ == "__main__":
    main()
