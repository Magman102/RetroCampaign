"""Puts every supply route of a spec on real roads.

    python roads.py SPEC.yaml [--dcs] [--tolerance-m 600] [--refresh] [--only "Gori"] [--snap-charts]

--dcs: route on DCS's OWN road graph only (rn4.py, the DCS install's roads\\<Map>.rn4), no
network at all. The way is the one AI convoys can drive in DCS, with the roads and border
crossings that map has (Germany CW: the inner German border as it was), so prefer it on a PC
with DCS. Main roads are preferred over lanes and tracks.

For each route (and its `via` hints, which the road must pass through) it asks OSRM for
the driving route over OpenStreetMap roads, leg by leg, and shapes it the way the shipped
reference campaigns are built (references/best-practices.md):
  - the route's ends sit ON the road 3.5 km outside each base (not at the airfield centre);
  - waypoints: the road line thinned to the points that keep its shape (Douglas-Peucker,
    300 m), with a road point at least every 8 km; every waypoint lies ON the road;
  - a convoy spawn per end: ~4 km of road behind the route end toward the base, a point
    every 150 m (the "Scout HMMWV" Retribution lines new convoys up on).
The result goes to <id>.roads.json beside the spec; build_campaign.py uses it. The raw
road lines are cached, so changing the shaping options needs no new download.

Legs that today's map cannot drive (closed borders such as the South Ossetia and Abkhazia
lines, which were open roads in 2008, or ferries) come back as long detours. A leg whose
road distance is more than DETOUR x the straight distance is kept as a straight gap and
reported: add a `via` hint at each end of the gap (on the road, on either side of the
closed line) so only the short crossing is straight.

DCS chart road check (offline, after every run; --no-chart-check skips it): every point
the builder will use - route start, via points, end and both convoy spawns - is looked up
on the DCS map's own raster charts (dcs_landclass.road_point):
  on      a chart road pixel within max(40 m, 2 px)
  near    the nearest chart road is 40-150 m away (snap candidate)
  off     no chart road within 150 m (outside towns and overprint): warned
  town / hidden  in a chart town (streets are not drawn) / under text: not judged
--snap-charts moves every "near" point onto that chart road pixel, keeping the order (and
dropping a point that would repeat its neighbour); the result is stored per route as
"chart_check" (counts, off/near points, snaps with the original position). Snaps are made
again on every run with --snap-charts (the route is reshaped from the cached road line).
Caveat: the charts are 1:250k/1:500k aeronautical charts. They draw main and secondary
roads only, displaced by up to ~150-300 m by generalisation (measured on GermanyCW and
Caucasus against OSRM roads), so "off" often means a minor road the chart leaves out, and
a snap can move a point that was exactly on the real road a little off it (DCS's On Road
convoys snap to the nearest DCS road anyway). Check "off" points in the mission editor.

Only place coordinates are sent (to router.project-osrm.org); results are cached. Where the
routing servers cannot be reached (a proxy refuses them), legs come from the DCS map
export's main roads (geodata.py route, offline): coarse, main roads only; --refresh on a
computer that reaches OSRM redoes them.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402

import yaml  # noqa: E402

OSRM = "https://router.project-osrm.org/route/v1/driving/"
VALHALLA = "https://valhalla1.openstreetmap.de/route"
DETOUR = 3.0          # road / straight ratio above which a leg counts as undrivable today
DETOUR_MIN_KM = 15.0  # ... and only when the road is at least this much longer
SHORT_KM = 10.0       # legs shorter than this ...
SHORT_MIN_KM = 25.0   # ... need a much bigger detour (airfield access roads wind)
GAP_STEP_KM = 0.25    # straight gaps are drawn with a point this often
USER_AGENT = "retribution-campaign-maker/1.0 (DCS campaign tool)"


def is_detour(road: float, straight: float) -> bool:
    extra = road - straight
    if straight < SHORT_KM:
        return extra > SHORT_MIN_KM
    return road > DETOUR * straight and extra > DETOUR_MIN_KM


#: Set when the routing servers cannot be reached (a proxy refuses them, no network):
#: legs then come from the DCS map export's main roads (geodata.py), offline.
OFFLINE: dict = {"on": False, "theater": None, "why": ""}


def geo_leg(a, b):
    """Offline leg over the F10 map's main roads (terrain-geodata export): (geometry, km).
    Where no main road joins the two ends, the straight line (main roads only: a minor road
    may exist that the export lacks)."""
    import geodata

    gd = geodata.for_theater(OFFLINE["theater"]) if OFFLINE["theater"] else None
    r = gd.route(a, b) if gd is not None else None
    if r is None:
        return [a, b], km(a, b)
    return r


def dcs_leg(a, b):
    """Leg along DCS's own road graph (rn4.py): (geometry, km). None joins them: straight line."""
    import dcs_charts
    import rn4

    net = rn4.for_theater(OFFLINE["theater"])
    if net is None:
        raise SystemExit("--dcs needs the DCS install's road file (rn4.py); leave --dcs out to use OSRM")
    lite = OFFLINE.setdefault("lite", dcs_charts.LiteTerrain(OFFLINE["theater"]))
    (ax, az), (bx, bz) = lite._ll_to_point_transformer.transform(*a), lite._ll_to_point_transformer.transform(*b)
    way = net.route(ax, az, bx, bz, snap_m=2500, max_factor=4.0, main_roads=True)
    if not way:
        print(f"    no DCS road joins {a} and {b}: straight line")
        return [a, b], km(a, b)
    pts = [tuple(lite._point_to_ll_transformer.transform(x, z)) for x, z in way]
    return pts, sum(math.hypot(q[0] - p[0], q[1] - p[1]) for p, q in zip(way, way[1:])) / 1000


def valhalla_leg(a, b):
    """Valhalla auto route ignoring access/closures (finds tracks and gated roads OSRM
    will not use, e.g. mountain gorges); (geometry, km) or None."""
    if OFFLINE["on"]:
        return None
    body = json.dumps({"locations": [{"lat": a[0], "lon": a[1]}, {"lat": b[0], "lon": b[1]}],
                       "costing": "auto", "units": "km",
                       "costing_options": {"auto": {"ignore_access": True, "ignore_restrictions": True,
                                                    "ignore_closures": True}}}).encode()
    for attempt in range(3):
        try:
            req = urllib.request.Request(VALHALLA, data=body, headers={"User-Agent": USER_AGENT,
                                                                       "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=40) as r:
                d = json.load(r)
            trip = d["trip"]
            pts = []
            for leg in trip["legs"]:
                pts += decode_polyline6(leg["shape"])
            return pts, trip["summary"]["length"]
        except urllib.error.HTTPError as ex:  # 400 = no path: a real answer, not a hiccup
            if ex.code == 400:
                return None
            time.sleep(2 * (attempt + 1))
        except Exception:  # noqa: BLE001
            time.sleep(2 * (attempt + 1))
    return None


def decode_polyline6(s: str) -> list[tuple[float, float]]:
    out, idx, lat, lon = [], 0, 0, 0
    while idx < len(s):
        for which in (0, 1):
            shift = result = 0
            while True:
                b = ord(s[idx]) - 63
                idx += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            d = ~(result >> 1) if result & 1 else result >> 1
            if which == 0:
                lat += d
            else:
                lon += d
        out.append((lat / 1e6, lon / 1e6))
    return out


def lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def road_leg(s, t, log):
    """Road from s to t as [(lat, lon, on_road)], its km, and the straight gap (or None).

    OSRM first; a detour (today's closed border) is retried with Valhalla; still closed,
    the gap is shrunk to the crossing: binary search along the straight line for the
    farthest point each side still reachable by road without a detour."""
    straight = km(s, t)
    geom, dist = osrm_leg(s, t)
    if OFFLINE.get("dcs") or not is_detour(dist, straight):
        return [(p[0], p[1], len(geom) > 2) for p in geom], dist, None
    v = valhalla_leg(s, t)
    if v and not is_detour(v[1], straight):
        log(f"    leg {s}->{t}: closed for OSRM, Valhalla found {v[1]:.0f} km (tracks/gated road)")
        return [(p[0], p[1], True) for p in v[0]], v[1], None

    def reach(frm, to, from_start: bool):
        lo, hi, best = 0.0, 1.0, None  # fraction along frm->to still drivable from frm
        for _ in range(7):
            mid = (lo + hi) / 2
            target = lerp(frm, to, mid)
            g, d = osrm_leg(frm, target) if from_start else osrm_leg(target, frm)
            time.sleep(0.3)
            if is_detour(d, km(frm, target)) or km(g[-1] if from_start else g[0], target) > 1.5:
                hi = mid
            else:
                lo, best = mid, (g, d)
        return lo, best

    f0, a_side = reach(s, t, True)
    f1, b_side = reach(t, s, False)
    pts: list = []
    dist = 0.0
    if a_side:
        pts += [(p[0], p[1], True) for p in a_side[0]]
        dist += a_side[1]
    else:
        pts.append((s[0], s[1], True))
    g0 = pts[-1][:2]
    g1 = b_side[0][0] if b_side else t
    n = max(1, int(km(g0, g1) / GAP_STEP_KM))
    pts += [(*lerp(g0, g1, i / n), False) for i in range(1, n)]
    if b_side:
        pts += [(p[0], p[1], True) for p in b_side[0]]
        dist += b_side[1]
    else:
        pts.append((t[0], t[1], True))
    gap_km = km(g0, g1)
    dist += gap_km
    log(f"    leg {s}->{t}: closed on today's map; road to {f0:.0%} / from {1 - f1:.0%} of the way, "
        f"straight gap {gap_km:.1f} km")
    return pts, dist, {"from": [round(g0[0], 5), round(g0[1], 5)], "to": [round(g1[0], 5), round(g1[1], 5)],
                       "straight_km": round(gap_km, 1), "road_km_today": round(geom and dist or 0, 1)}


def osrm_leg(a: tuple[float, float], b: tuple[float, float]) -> tuple[list[tuple[float, float]], float]:
    """Road geometry [(lat, lon)...] and length in km from a to b (both (lat, lon))."""
    if OFFLINE.get("dcs"):
        return dcs_leg(a, b)
    if OFFLINE["on"]:
        return geo_leg(a, b)
    url = f"{OSRM}{a[1]:.6f},{a[0]:.6f};{b[1]:.6f},{b[0]:.6f}?overview=full&geometries=geojson"
    last = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=30) as r:
                d = json.load(r)
            if d.get("code") != "Ok":
                raise RuntimeError(d.get("message", d.get("code")))
            route = d["routes"][0]
            coords = [(c[1], c[0]) for c in route["geometry"]["coordinates"]]
            return coords, route["distance"] / 1000
        except urllib.error.HTTPError as ex:
            last = ex
            if ex.code in (401, 403, 405, 407):  # refused (a proxy, a block): not a hiccup
                break
            time.sleep(1.5 * (attempt + 1))
        except urllib.error.URLError as ex:  # no route to the server at all
            last = ex
            break
        except Exception as ex:  # noqa: BLE001 - network: retry with backoff
            last = ex
            time.sleep(1.5 * (attempt + 1))
    if OFFLINE["theater"]:
        OFFLINE["on"], OFFLINE["why"] = True, f"OSRM unreachable ({last})"
        print(f"  OSRM unreachable ({last}): routing offline on the DCS map export's main roads "
              f"(geodata.py); rerun roads.py --refresh where OSRM can be reached")
        return geo_leg(a, b)
    raise RuntimeError(f"OSRM failed for {a} -> {b}: {last}")


def km(a, b) -> float:
    la = math.radians((a[0] + b[0]) / 2)
    dy = (a[0] - b[0]) * 111.32
    dx = (a[1] - b[1]) * 111.32 * math.cos(la)
    return math.hypot(dx, dy)


def simplify_idx(points: list[tuple[float, float]], tol_m: float) -> list[int]:
    """Douglas-Peucker on a local flat projection; indices of the kept points (both ends kept)."""
    if len(points) < 3:
        return list(range(len(points)))
    lat0 = math.radians(points[0][0])
    xy = [((p[1]) * 111320 * math.cos(lat0), p[0] * 110540) for p in points]

    def dist(p, a, b):
        (x, y), (x1, y1), (x2, y2) = p, a, b
        dx, dy = x2 - x1, y2 - y1
        if dx == dy == 0:
            return math.hypot(x - x1, y - y1)
        t = max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
        return math.hypot(x - (x1 + t * dx), y - (y1 + t * dy))

    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        i, j = stack.pop()
        best, idx = 0.0, -1
        for k in range(i + 1, j):
            d = dist(xy[k], xy[i], xy[j])
            if d > best:
                best, idx = d, k
        if best > tol_m and idx > 0:
            keep[idx] = True
            stack += [(i, idx), (idx, j)]
    return [k for k, kept in enumerate(keep) if kept]


#: a route that first runs this many km further from its other end than the base itself is
#: (and is 1.6x its straight line) doubles back: the base sits on the wrong side of its road
BACKTRACK_KM = 5.0


def doubles_back(line, s, t, s_name: str, t_name: str, road_km: float) -> str:
    """'; DOUBLES BACK ...' when the road leaves an end heading AWAY from the other end
    (Sinai: Tasa - Ismailia East 67 km of road for 27 km straight, the FOB on the far side
    of its road), else ''. The fix is a `via` on the direct road or moving the base."""
    straight = km(s, t)
    if road_km < 1.6 * straight or not line:
        return ""
    out = []
    for name, base, other in ((s_name, s, t), (t_name, t, s)):
        worst = max(line, key=lambda p: km(p, other))
        extra = km(worst, other) - km(base, other)
        if extra > BACKTRACK_KM:
            out.append(f"DOUBLES BACK at {name}: the road first runs {extra:.0f} km further from the other end "
                       f"(to [{worst[0]:.3f}, {worst[1]:.3f}]): move {name} onto the road it joins, or add a "
                       f"`via` on the direct road")
    return ("; " + "; ".join(out)) if out else ""


def route_key(r: dict) -> str:
    return json.dumps([r["from"], r["to"], [list(map(float, p)) for p in r.get("via", [])]])


def cp_positions(spec: dict) -> dict[str, tuple[float, float]]:
    """lat/lon of every base/FOB/carrier in the spec (airfields from the DCS terrain)."""
    out: dict[str, tuple[float, float]] = {}
    terrain = None
    for b in spec.get("airfields", []):
        if terrain is None:
            terrain = _ret.load_terrain(spec["campaign"]["theater"])
        key = b["airport"]
        ap = next((a for a in terrain.airport_list()
                   if (str(a.id) == str(key)) or a.name.lower() == str(key).lower()), None)
        if ap is None:
            sys.exit(f"airfield {key} not on the map")
        ll = ap.position.latlng()
        out[ap.name] = (ll.lat, ll.lng)
    for kind in ("fobs", "carriers", "lhas", "off_map"):
        for f in spec.get(kind, []):
            at = f["at"]
            if isinstance(at, dict) and "lat" in at:
                at = [at["lat"], at["lon"]]
            if isinstance(at, (list, tuple)):
                out[f["name"]] = (float(at[0]), float(at[1]))
    return out


def path_km(points) -> list[float]:
    """Cumulative path length (km) at each point."""
    out = [0.0]
    for a, b in zip(points, points[1:]):
        out.append(out[-1] + km(a, b))
    return out


def walk(points, max_km: float, step_km: float) -> list[tuple[float, float]]:
    """Points every step_km along a polyline, up to max_km from its start."""
    out = [points[0]]
    acc, nxt = 0.0, step_km
    for a, b in zip(points, points[1:]):
        seg = km(a, b)
        while seg > 0 and acc + seg >= nxt and nxt <= max_km:
            t = (nxt - acc) / seg
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
            nxt += step_km
        acc += seg
        if acc >= max_km:
            break
    return out


def r5(p) -> list[float]:
    return [round(p[0], 5), round(p[1], 5)]


def past_gap(flags, cum, i: int, step: int, spawn_km: float) -> int:
    """A route end reached from its base only by a straight gap (the airfield's own roads are cut
    off from the network: King Hussein Air College on the Syria map) has no road behind it for the
    convoys to form up on: move it one convoy spawn further along the road it starts on."""
    if not 0 <= i - step < len(flags) or flags[i - step]:
        return i
    j = i
    while 0 < j + step < len(flags) - 1 and flags[j + step] and abs(cum[j] - cum[i]) < spawn_km:
        j += step
    return j if abs(cum[j] - cum[i]) >= 0.9 * spawn_km and cum[-1] > 4 * spawn_km else i


def shape(line, a, off0: float | None = None, off1: float | None = None) -> dict:
    """Route ends, waypoints and convoy spawns from a full base-to-base road line."""
    flags = [p[2] if len(p) > 2 else True for p in line]
    line = [(p[0], p[1]) for p in line]
    cum = path_km(line)
    total = cum[-1]
    start, end = line[0], line[-1]
    # Ends sit on the road `end_offset` km out (Starfire's references: 3-7 km), never more
    # than a quarter of the route, so short routes keep their middle.
    o0 = min(a.end_offset_km if off0 is None else off0, 0.25 * total)
    o1 = min(a.end_offset_km if off1 is None else off1, 0.25 * total)
    i0 = next((i for i, p in enumerate(line) if km(p, start) >= o0), 0)
    i1 = next((i for i in range(len(line) - 1, -1, -1) if km(line[i], end) >= o1), len(line) - 1)
    # Ends must be on a road, never inside a straight gap.
    while i0 < len(line) - 1 and not flags[i0]:
        i0 += 1
    while i1 > 0 and not flags[i1]:
        i1 -= 1
    i0, i1 = past_gap(flags, cum, i0, 1, a.spawn_km), past_gap(flags, cum, i1, -1, a.spawn_km)
    if i1 <= i0:
        i0, i1 = 0, len(line) - 1
    core = line[i0:i1 + 1]
    keep = simplify_idx(core, a.tolerance_m)
    ci = path_km(core)
    # Never a gap longer than max_spacing between waypoints: add road points in between.
    idx = [keep[0]]
    for kp, kq in zip(keep, keep[1:]):
        span = ci[kq] - ci[kp]
        n = int(span // a.max_spacing_km)
        for j in range(1, n + 1):
            target = ci[kp] + span * j / (n + 1)
            k = min(range(kp, kq + 1), key=lambda k: abs(ci[k] - target))
            if k != idx[-1]:
                idx.append(k)
        idx.append(kq)
    dense = [core[k] for k in idx]
    # A convoy spawn follows the road only: it stops where a straight gap begins.
    back = []
    for k in range(i0, -1, -1):
        if not flags[k]:
            break
        back.append(line[k])
    fwd = []
    for k in range(i1, len(line)):
        if not flags[k]:
            break
        fwd.append(line[k])
    spawn_from = walk(back, a.spawn_km, a.spawn_step_km)[1:] if len(back) > 1 else []
    spawn_to = walk(fwd, a.spawn_km, a.spawn_step_km)[1:] if len(fwd) > 1 else []
    return {"start": r5(dense[0]), "end": r5(dense[-1]), "via": [r5(p) for p in dense[1:-1]],
            "spawn_from": [r5(p) for p in spawn_from] if len(spawn_from) >= 3 else [],
            "spawn_to": [r5(p) for p in spawn_to] if len(spawn_to) >= 3 else [],
            "end_offset_km": [round(km(dense[0], start), 2), round(km(dense[-1], end), 2)]}


POINT_LISTS = ("via", "spawn_from", "spawn_to", "dcs_via")


def drop_repeated_points(cache: dict, min_m: float = 1.0) -> int:
    """Removes a point that repeats its neighbour (within min_m) from every route's waypoint
    and convoy-spawn lists. Two equal consecutive points make Retribution's campaign loader
    divide by zero (mizcampaignloader._interpolate_points); a road-graph reroute can make one."""
    dropped = 0
    for entry in cache.values():
        for key in POINT_LISTS:
            pts = entry.get(key)
            if not isinstance(pts, list) or len(pts) < 2:
                continue
            kept = [pts[0]]
            for p in pts[1:]:
                q = kept[-1]
                dy = (p[0] - q[0]) * 111_000.0
                dx = (p[1] - q[1]) * 111_000.0 * math.cos(math.radians(p[0]))
                if math.hypot(dx, dy) < min_m:
                    dropped += 1
                    continue
                kept.append(p)
            entry[key] = kept
    return dropped


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("spec", type=Path)
    p.add_argument("--tolerance-m", type=float, default=300,
                   help="how far the thinned line may stray from the road between kept points")
    p.add_argument("--max-spacing-km", type=float, default=8.0, help="longest allowed gap between waypoints")
    p.add_argument("--end-offset-km", type=float, default=3.5, help="route ends this far out of each base")
    p.add_argument("--spawn-km", type=float, default=4.0, help="convoy spawn length along the road")
    p.add_argument("--spawn-step-km", type=float, default=0.15, help="convoy spawn point spacing")
    p.add_argument("--dcs", action="store_true",
                   help="route on DCS's own road graph (rn4.py) only: offline, the roads this map really has")
    p.add_argument("--refresh", action="store_true", help="ask OSRM again (default: reuse cached road lines)")
    p.add_argument("--only", default="", help="only routes whose from/to contains this text")
    p.add_argument("--snap-charts", action="store_true",
                   help="move points 40-150 m off a DCS chart road onto it (default: report only)")
    p.add_argument("--no-chart-check", action="store_true", help="skip the DCS chart road check")
    a = p.parse_args()
    spec_path = a.spec.resolve()
    spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    cid = spec["campaign"]["id"]
    OFFLINE["theater"] = spec["campaign"]["theater"]
    OFFLINE["dcs"] = a.dcs
    cache_path = spec_path.parent / f"{cid}.roads.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.is_file() else {}
    cps = cp_positions(spec)
    land_names = {n for n in cps} - {f["name"] for k in ("carriers", "lhas", "off_map") for f in spec.get(k, [])}

    new_cache = {}
    for r in spec.get("routes", []):
        if isinstance(r, (list, tuple)):
            r = {"from": r[0], "to": r[1]}
        if r.get("road") is False:
            continue
        key = route_key(r)
        label = f"{r['from']} - {r['to']}"
        old = cache.get(key)
        if a.only and a.only.lower() not in label.lower():
            if old:
                new_cache[key] = old
            continue
        for end in ("from", "to"):
            if r[end] not in cps:
                sys.exit(f"route {label}: '{r[end]}' has no lat/lon position (FOBs need [lat, lon])")
        stops = [cps[r["from"]]] + [tuple(map(float, v)) for v in r.get("via", [])] + [cps[r["to"]]]
        if old and old.get("line") and not a.refresh:
            line = [(p[0], p[1], bool(p[2]) if len(p) > 2 else True) for p in old["line"]]
            gaps, total = old["gaps"], old["road_km"]
        else:
            line, gaps, total = [], [], 0.0
            for s, t in zip(stops, stops[1:]):
                seg, dist, gap = road_leg(s, t, print)
                if gap:
                    gaps.append(gap)
                total += dist
                line += seg if not line else seg[1:]
                if not OFFLINE.get("dcs"):
                    time.sleep(0.4)  # be polite to the public demo servers
            line = [(round(p[0], 6), round(p[1], 6), bool(p[2])) for p in line]
        e = {"from": r["from"], "to": r["to"], "hints": r.get("via", []), "road_km": round(total, 1),
             "straight_km": round(km(stops[0], stops[-1]), 1), "gaps": gaps, "source": "DCS road graph (rn4)" if OFFLINE.get("dcs") else "OSRM / OpenStreetMap",
             "params": {k: getattr(a, k) for k in ("tolerance_m", "max_spacing_km", "end_offset_km",
                                                    "spawn_km", "spawn_step_km")}}
        # Retribution joins each route end to the control point NEAREST it: shrink an
        # end's offset until that is its own base.
        land = {n: q for n, q in cps.items() if n in land_names}
        off0 = off1 = a.end_offset_km
        for _ in range(8):
            sh = shape(line, a, off0, off1)
            n0 = min(land, key=lambda n: km(sh["start"], land[n]))
            n1 = min(land, key=lambda n: km(sh["end"], land[n]))
            if n0 == r["from"] and n1 == r["to"]:
                break
            off0 = off0 * 0.6 if n0 != r["from"] else off0
            off1 = off1 * 0.6 if n1 != r["to"] else off1
        else:
            print(f"  WARNING {label}: an end is still nearer another base; add a via hint or move a base")
        e.update(sh)
        if old and old.get("dcs_via") is not None and old.get("line") and [list(p) for p in old["line"]] == [list(p) for p in line]:
            for k in ("dcs_via", "dcs_start", "dcs_end", "dcs_check"):  # keep a DCS snap of the same road
                if k in old:
                    e[k] = old[k]
        e["line"] = [list(p) for p in line]
        new_cache[key] = e
        msg = (f"{label}: {total:.0f} km road ({e['straight_km']:.0f} km straight), {len(e['via']) + 2} waypoints, "
               f"ends {e['end_offset_km'][0]}/{e['end_offset_km'][1]} km out, spawns "
               f"{len(e['spawn_from'])}/{len(e['spawn_to'])} pts")
        if gaps:
            msg += "; STRAIGHT GAPS (closed on today's map): " + "; ".join(
                f"{g['straight_km']} km near {g['from']}->{g['to']} (today {g['road_km_today']} km round)"
                for g in gaps)
        msg += doubles_back(line, stops[0], stops[-1], r["from"], r["to"], total)
        print(msg, flush=True)
    if not a.no_chart_check:
        chart_check(spec["campaign"]["theater"], new_cache, a.snap_charts)
    dropped = drop_repeated_points(new_cache)
    if dropped:
        print(f"dropped {dropped} repeated point(s) (Retribution divides by the distance between neighbours)")
    cache_path.write_text(json.dumps(new_cache, indent=1), encoding="utf-8")
    print(f"\nWrote {cache_path} ({len(new_cache)} routes). Rebuild to use it.")


#: check_route_points "where" -> roads.json keys (the dcs_* snap first, as the builder reads)
_WHERE = {"start": ("dcs_start", "start"), "end": ("dcs_end", "end"), "via": ("dcs_via", "via"),
          "spawn_from": ("spawn_from",), "spawn_to": ("spawn_to",)}


def _key(e: dict, where: str) -> str:
    return next(k for k in _WHERE[where] if e.get(k) is not None)


def snap_entry(e: dict, chk: dict) -> list[dict]:
    """Moves each "near" point of a roads.json entry onto its chart road pixel (in place,
    order kept); drops a point that would equal its neighbour or the route end (Retribution
    divides by those distances). Returns the snaps made."""
    snaps = []
    for p in chk["points"]:
        if p["state"] != "near" or not p["snap"]:
            continue
        k = _key(e, p["where"])
        if p["where"] in ("start", "end"):
            e[k] = list(p["snap"])
        else:
            e[k][p["i"]] = list(p["snap"])
        snaps.append({"where": p["where"], "i": p["i"], "from": [p["lat"], p["lon"]], "to": p["snap"],
                      "dist_m": p["dist_m"]})
    for where, end in (("via", None), ("spawn_from", "start"), ("spawn_to", "end")):
        k = _key(e, where)
        pts, out = e.get(k) or [], []
        stop = e.get(_key(e, end)) if end else None
        for q in pts:
            if (out and list(q) == list(out[-1])) or (stop is not None and list(q) == list(stop)):
                continue
            out.append(q)
        if pts:
            e[k] = out
    return snaps


def chart_check(theater: str, cache: dict, snap: bool) -> None:
    """Road check of every route: DCS's road graph (rn4_check) first, the terrain's painted
    roads (surface_check) where the map has no road graph, the raster charts (module
    docstring) only as the last fallback. Prints and stores it."""
    import dcs_landclass

    if rn4_check(theater, cache) or surface_check(theater, cache):
        return
    lc = dcs_landclass.for_theater(theater)
    if lc is None:
        if not geodata_check(theater, cache):
            print("\n(no DCS road graph, terrain layers, raster charts or map export: road check skipped)")
        return
    print("(fallback: no DCS road graph or surface5 for this map)")
    print(f"\nDCS chart road check ({', '.join(f'{m:g}' for m in lc.levels)} m/px charts; "
          f"near = {dcs_landclass.NEAR_ROAD_M:.0f} m):")
    tot: dict[str, int] = {}
    for e in cache.values():
        label = f"{e['from']} - {e['to']}"
        chk = dcs_landclass.check_route_points(lc, e)
        snaps = snap_entry(e, chk) if snap else []
        if snaps:
            chk = dcs_landclass.check_route_points(lc, e)
        e["chart_check"] = {"counts": chk["counts"], "n": chk["n"], "near_m": dcs_landclass.NEAR_ROAD_M,
                            "off": [[p["lat"], p["lon"], f"{p['where']}[{p['i']}]"] for p in chk["points"]
                                    if p["state"] == "off"],
                            "near": [[p["lat"], p["lon"], f"{p['where']}[{p['i']}]", p["dist_m"]]
                                     for p in chk["points"] if p["state"] == "near"],
                            "snapped": snaps}
        for k, v in chk["counts"].items():
            tot[k] = tot.get(k, 0) + v
        print(f"  {label}: {dcs_landclass.summary_line(chk)}" + (f"; snapped {len(snaps)}" if snaps else ""))
        for p in chk["points"]:
            if p["state"] == "off":
                print(f"      OFF-ROAD {p['where']}[{p['i']}] [{p['lat']}, {p['lon']}]")
    n = sum(tot.values())
    print(f"  total: {tot.get('on', 0)}/{n} on, {tot.get('near', 0)} near, {tot.get('off', 0)} off, "
          f"{tot.get('town', 0)} in towns, {tot.get('hidden', 0)} under overprint"
          + ("" if snap or not tot.get("near") else "  (--snap-charts moves the near ones onto the chart road)"))


def rn4_check(theater: str, cache: dict) -> bool:
    """Every route point against DCS's own road graph (rn4.py: roads\\<Map>.rn4, the network AI
    convoys drive on). Points near an edge move onto it; runs of points off every road are
    replaced by the DCS road way between their on-road neighbours. Stored as "road_check"."""
    import dcs_charts
    import rn4

    net = rn4.for_theater(theater)
    if net is None:
        return False
    lite = dcs_charts.LiteTerrain(theater)
    print(f"\nDCS road network check (the map's road graph, roads\\*.rn4; on < {rn4.ROAD_ON_M:.0f} m, "
          f"near < {rn4.ROAD_NEAR_M:.0f} m):")
    tot: dict[str, int] = {}
    for e in cache.values():
        snaps = rn4.snap_route(net, e, lite)
        rer = rn4.reroute_off(net, e, lite)
        if rer:
            snaps += rn4.snap_route(net, e, lite)
        chk = rn4.check_route_points(net, e, lite)
        e["road_check"] = {"source": "dcs_rn4", "snapped": snaps, "rerouted": rer, "counts": chk["counts"],
                           "n": chk["n"],
                           "off": [[p["lat"], p["lon"], f"{p['where']}[{p['i']}]"] for p in chk["points"]
                                   if p["state"] == "off"],
                           "near": [[p["lat"], p["lon"], f"{p['where']}[{p['i']}]", p["dist_m"]]
                                    for p in chk["points"] if p["state"] == "near"]}
        for k, v in chk["counts"].items():
            tot[k] = tot.get(k, 0) + v
        print(f"  {e['from']} - {e['to']}: {rn4.summary_line(chk)}")
        for c in rer:
            print(f"      {c['kind'].upper():8} {c['where']}: " + ", ".join(f"{k} {v}" for k, v in c.items()
                                                                     if k not in ("kind", "where")))
        for p in chk["points"]:
            if p["state"] == "off":
                print(f"      OFF-ROAD {p['where']}[{p['i']}] [{p['lat']}, {p['lon']}]")
    print(f"  total: {rn4.summary_line({'counts': tot, 'n': sum(tot.values())})}")
    return True


def geodata_check(theater: str, cache: dict) -> bool:
    """Every route point against the F10 map's roads from the terrain-geodata export
    (geodata.py): the check on a computer without DCS. Main roads only, so it reports and
    never moves a point. Stored as "road_check" with source "geodata"."""
    import geodata

    gd = geodata.for_theater(theater)
    if gd is None or not gd.has_roads():
        return False
    print("\nF10 map road check (DCS map export, no DCS install; main roads only, points are not moved; "
          f"on < {geodata.ROAD_ON_M:.0f} m, near < {geodata.ROAD_NEAR_M:.0f} m):")
    tot: dict[str, int] = {}
    for e in cache.values():
        chk = geodata.check_route_points(gd, e)
        e["road_check"] = {"source": "geodata", "snapped": [], "rerouted": [], "counts": chk["counts"],
                           "n": chk["n"],
                           "off": [[p["lat"], p["lon"], f"{p['where']}[{p['i']}]"] for p in chk["points"]
                                   if p["state"] == "off"],
                           "near": [[p["lat"], p["lon"], f"{p['where']}[{p['i']}]", p["dist_m"]]
                                    for p in chk["points"] if p["state"] == "near"]}
        for k, v in chk["counts"].items():
            tot[k] = tot.get(k, 0) + v
        print(f"  {e['from']} - {e['to']}: {geodata.summary_line(chk)}")
    print(f"  total: {geodata.summary_line({'counts': tot, 'n': sum(tot.values())})}")
    print("  (off here may still be on a minor DCS road: rerun roads.py on the PC to snap and reroute)")
    return True


def surface_check(theater: str, cache: dict) -> bool:
    """Every route point against the roads painted on the DCS terrain itself (dcs_surface.py:
    the network the map really has, tracks included, rail not). Stored as "road_check"."""
    import dcs_charts
    import dcs_surface

    srf = dcs_surface.for_theater(theater)
    if srf is None:
        return False
    lite = dcs_charts.LiteTerrain(theater)
    print("\nDCS terrain road check (roads painted on the DCS map; on < "
          f"{dcs_surface.ROAD_ON_M:.0f} m, near < {dcs_surface.ROAD_NEAR_M:.0f} m):")
    tot: dict[str, int] = {}
    for e in cache.values():
        # The terrain's roads are exact: points near one are moved onto it (kept in "snapped").
        snaps = dcs_surface.snap_route(srf, e, lite)
        # points still OFF (OSRM used a road the DCS map lacks): follow the DCS road between
        # their on-road neighbours instead (dcs_surface.reroute_off)
        rer = dcs_surface.reroute_off(srf, e, lite)
        if rer:
            snaps += dcs_surface.snap_route(srf, e, lite)
        chk = dcs_surface.check_route_points(srf, e, lite)
        e["road_check"] = {"source": "dcs_surface", "snapped": snaps, "rerouted": rer, "counts": chk["counts"],
                           "n": chk["n"],
                           "off": [[p["lat"], p["lon"], f"{p['where']}[{p['i']}]"] for p in chk["points"]
                                   if p["state"] == "off"],
                           "near": [[p["lat"], p["lon"], f"{p['where']}[{p['i']}]", p["dist_m"]]
                                    for p in chk["points"] if p["state"] == "near"]}
        for k, v in chk["counts"].items():
            tot[k] = tot.get(k, 0) + v
        print(f"  {e['from']} - {e['to']}: {dcs_surface.summary_line(chk)}")
        for c in rer:
            print(f"      {c['kind'].upper():8} {c['where']}: " + ", ".join(f"{k} {v}" for k, v in c.items()
                                                                     if k not in ("kind", "where")))
        for p in chk["points"]:
            if p["state"] == "off":
                print(f"      OFF-ROAD {p['where']}[{p['i']}] [{p['lat']}, {p['lon']}]")
    print(f"  total: {dcs_surface.summary_line({'counts': tot, 'n': sum(tot.values())})}")
    return True


if __name__ == "__main__":
    main()
