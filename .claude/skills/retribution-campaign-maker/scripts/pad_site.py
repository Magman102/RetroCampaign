"""Finds open ground for a FOB's six-pad FARP: no town, forest or water on the DCS map's
own raster charts in the footprint (dcs_landclass.py, the default source), preferably all
open chart ground, and dry ground outside the landmap's exclusion zones (so the converter
keeps the pads where they are). OpenStreetMap (buildings, water, woods, mapped trees and
open land, via Overpass) is checked as well only when asked (use_osm=True, --osm, spec
campaign.use_osm: true). Used by build_campaign.py; can also be run on its own:

    python pad_site.py LAT LON [--bearing 90] [--theater GermanyCW] [--osm --cache FILE.json]

The FARP is the owner's layout (converter links.PAD_LAYOUT): two facing rows of three
single helipads, rows 38 m apart, 40.5 m between the pads of a row, rows across the
bearing from the FOB. The checked footprint is that block plus CLEARANCE_M all round.

The converter rebuilds the six pads centred on the CENTROID of the campaign's pads and
faces them along the bearing FOB -> centroid; it then moves them (up to 300 m) if any pad
is in a landmap exclusion zone (towns, forests). So a site is only "clear" here when the
landmap would leave it alone too.

The charts are generalised aeronautical charts: they show town outlines and big woods,
not single buildings, villages, parks or tree rows, so a "clear" site can still hold a
farm or a copse: check the spot on the overlay's satellite layer. OSM (optional) shows
today's buildings and woods, not DCS's; only the FOB point and search radius are sent
(Overpass mirrors), answers are cached in <id>.osm_pads.json.
"""

from __future__ import annotations

import argparse
import json
import math
import pickle
import sys
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402

#: (forward m, right m, heading offset deg) of each pad: converter links.PAD_LAYOUT.
LAYOUT = [(-19.0, 40.5, 0.0), (-19.0, 0.0, 0.0), (-19.0, -40.5, 0.0),
          (19.0, 0.0, 180.0), (19.0, 40.5, 180.0), (19.0, -40.5, 180.0)]
#: which LAYOUT pads a FOB with fewer pads keeps (same shape, fewer pads)
SUBSET = {6: [0, 1, 2, 3, 4, 5], 5: [0, 1, 2, 3, 4], 4: [0, 1, 4, 3], 3: [0, 1, 2], 2: [1, 3], 1: [1], 0: []}
CLEARANCE_M = 25.0
HALF_FWD = 19.0 + CLEARANCE_M      # footprint half-depth along the bearing
HALF_RIGHT = 40.5 + CLEARANCE_M    # footprint half-width across it
DEFAULT_M = 300.0                  # the old fixed placement
MIN_M, NEAR_M = 250.0, 600.0      # the near ring: tried first
#: tried only when nothing in the near ring is clear (a FOB in a town centre); still well
#: inside the 3 km capture ring
FAR_M = 2000.0
GRID_M = 25.0                      # candidate centres: a grid this fine, nearest first
_REACH = math.hypot(HALF_FWD, HALF_RIGHT) + 20
QUERY_RADIUS_M = int(NEAR_M + _REACH)     # first OSM query
FAR_QUERY_RADIUS_M = int(FAR_M + _REACH)  # only when the near ring has no site

#: obstacle kinds, plus "open": mapped open land the footprint should lie in
KINDS = ("building", "water", "wood", "open")
OPEN_LANDUSE = ("farmland", "meadow", "grass", "brownfield", "greenfield", "village_green", "recreation_ground")
OPEN_SHARE = 0.9  # share of the footprint that must be mapped open land to count as "open"
CACHE_FORMAT = 3  # bump when fetch_osm asks for more, so old cache entries are fetched again


# ---------------------------------------------------------------- OSM
def _local(lat0: float, lon0: float):
    kx = 111320.0 * math.cos(math.radians(lat0))
    return lambda lat, lon: ((lon - lon0) * kx, (lat - lat0) * 110574.0)


def _kind(tags: dict) -> str:
    if "building" in tags:
        return "building"
    if tags.get("natural") in ("wood", "scrub") or tags.get("landuse") in ("forest", "orchard"):
        return "wood"
    if (tags.get("landuse") in OPEN_LANDUSE or tags.get("natural") in ("grassland", "heath")
            or tags.get("leisure") == "pitch"):
        return "open"
    return "water"


def fetch_osm(lat: float, lon: float, radius: int = QUERY_RADIUS_M) -> dict[str, Any]:
    """Buildings, water, woods (and trees) and open land around a point from Overpass:
    {"rings": {kind: [ring]}, "parts": {kind: [[part, ...]]} (multipolygon outer ways),
    "water_lines": [line], "tree_lines": [line], "trees": [[lat, lon]]}, each ring/line a
    list of [lat, lon]. Raises RuntimeError when no mirror answers."""
    import osm_lookup

    a = f"(around:{radius},{lat:.6f},{lon:.6f})"
    lu = "|".join(OPEN_LANDUSE)
    q = (f'[out:json][timeout:180];(way["building"]{a};relation["building"]{a};'
         f'way["natural"="water"]{a};relation["natural"="water"]{a};way["waterway"="riverbank"]{a};'
         f'relation["waterway"="riverbank"]{a};way["landuse"~"^(reservoir|basin)$"]{a};'
         f'way["waterway"~"^(river|canal)$"]{a};'
         f'way["natural"~"^(wood|scrub)$"]{a};relation["natural"~"^(wood|scrub)$"]{a};'
         f'way["landuse"~"^(forest|orchard)$"]{a};relation["landuse"~"^(forest|orchard)$"]{a};'
         f'way["natural"="tree_row"]{a};node["natural"="tree"]{a};'
         f'way["landuse"~"^({lu})$"]{a};relation["landuse"~"^({lu})$"]{a};'
         f'way["natural"~"^(grassland|heath)$"]{a};relation["natural"~"^(grassland|heath)$"]{a};'
         f'way["leisure"="pitch"]{a};);out geom;')
    try:
        data = osm_lookup.overpass(q)
    except SystemExit as ex:  # osm_lookup exits when every mirror failed
        raise RuntimeError(str(ex)) from None
    out: dict[str, Any] = {"format": CACHE_FORMAT, "rings": {k: [] for k in KINDS}, "parts": {k: [] for k in KINDS},
                           "water_lines": [], "tree_lines": [], "trees": []}
    for e in data.get("elements", []):
        tags = e.get("tags", {})
        if e["type"] == "node":
            out["trees"].append([round(e["lat"], 6), round(e["lon"], 6)])
            continue
        kind = _kind(tags)
        if e["type"] == "way":
            pts = [[round(p["lat"], 6), round(p["lon"], 6)] for p in e.get("geometry", [])]
            if len(pts) < 2:
                continue
            if tags.get("waterway") in ("river", "canal"):
                out["water_lines"].append(pts)
            elif tags.get("natural") == "tree_row":
                out["tree_lines"].append(pts)
            elif len(pts) >= 4 and pts[0] == pts[-1]:
                out["rings"][kind].append(pts)
        elif e["type"] == "relation":
            parts = [[[round(p["lat"], 6), round(p["lon"], 6)] for p in m.get("geometry", [])]
                     for m in e.get("members", []) if m.get("role") == "outer" and m.get("geometry")]
            if parts:
                out["parts"][kind].append(parts)
    return out


class Obstacles:
    """OSM buildings, water, woods and trees around a FOB as one shapely geometry in local
    metres (multipolygon holes are ignored: a clearing inside a wood stays blocked), and
    the mapped open land (fields, meadows, grass, pitches) as another."""

    def __init__(self, lat0: float, lon0: float, osm: dict[str, Any]) -> None:
        import shapely
        from shapely.geometry import LineString, Point, Polygon
        from shapely.ops import linemerge, polygonize, unary_union

        self.to_xy = _local(lat0, lon0)
        polys: dict[str, list] = {k: [] for k in KINDS}
        for kind in KINDS:
            for ring in osm["rings"].get(kind, []):
                p = Polygon([self.to_xy(*q) for q in ring])
                if not p.is_valid:
                    p = p.buffer(0)
                if not p.is_empty:
                    polys[kind].append(p)
            for parts in osm["parts"].get(kind, []):
                lines = [LineString([self.to_xy(*q) for q in part]) for part in parts if len(part) >= 2]
                if not lines:
                    continue
                merged = linemerge(lines) if len(lines) > 1 else lines[0]
                for p in polygonize(list(getattr(merged, "geoms", [merged]))):
                    polys[kind].append(p if p.is_valid else p.buffer(0))
        self.counts = {k: len(v) for k, v in polys.items()}
        blockers = polys["building"] + polys["water"] + polys["wood"]
        blockers += [LineString([self.to_xy(*q) for q in ln]).buffer(10) for ln in osm.get("water_lines", [])]
        blockers += [LineString([self.to_xy(*q) for q in ln]).buffer(5) for ln in osm.get("tree_lines", [])]
        blockers += [Point(self.to_xy(*q)).buffer(5) for q in osm.get("trees", [])]
        self.geom = unary_union(blockers) if blockers else None
        if self.geom is not None:
            shapely.prepare(self.geom)
        self.open = unary_union(polys["open"]) if polys["open"] else None

    def _poly(self, corners_latlon):
        from shapely.geometry import Polygon

        return Polygon([self.to_xy(*c) for c in corners_latlon])

    def blocked(self, corners_latlon: list[tuple[float, float]]) -> bool:
        return self.geom is not None and self.geom.intersects(self._poly(corners_latlon))

    def open_share(self, corners_latlon: list[tuple[float, float]]) -> float:
        """Share of the footprint lying in mapped open land (0-1)."""
        if self.open is None:
            return 0.0
        fp = self._poly(corners_latlon)
        return fp.intersection(self.open).area / fp.area


class OsmCache:
    """<id>.osm_pads.json: OSM answers keyed by query point and radius."""

    def __init__(self, path: Optional[Path]) -> None:
        self.path = path
        self.data: dict[str, Any] = {}
        self.dirty = False
        if path and path.is_file():
            self.data = json.loads(path.read_text(encoding="utf-8"))

    def get(self, lat: float, lon: float, radius: int = QUERY_RADIUS_M) -> dict[str, Any]:
        key = f"{lat:.5f},{lon:.5f},{radius}"
        if self.data.get(key, {}).get("format") != CACHE_FORMAT:  # missing or older format: ask again
            self.data[key] = fetch_osm(lat, lon, radius)
            self.dirty = True
        return self.data[key]

    def save(self) -> None:
        if self.path and self.dirty:
            self.path.write_text(json.dumps(self.data, separators=(",", ":")), encoding="utf-8")
            self.dirty = False


# ---------------------------------------------------------------- landmap
class _Landmap:
    """Stand-in for Retribution's game.theater.landmap.Landmap, so the pickle loads
    without importing Retribution."""

    def __setstate__(self, state: dict) -> None:
        self.__dict__.update(state)


class _Unpickler(pickle.Unpickler):
    def find_class(self, module: str, name: str):
        if module == "game.theater.landmap" and name == "Landmap":
            return _Landmap
        return super().find_class(module, name)


class Landmap:
    """Retribution's landmap of a theater, tested the way ConflictTheater.is_on_land is."""

    def __init__(self, theater_key: str) -> None:
        import shapely

        path = _ret.RETRIBUTION / "resources" / "theaters" / theater_key / "landmap.p"
        self.ok = path.is_file()
        if not self.ok:
            return
        with open(path, "rb") as f:
            lm = _Unpickler(f).load()
        self.inc, self.exc = lm.inclusion_zones, lm.exclusion_zones
        shapely.prepare(self.inc)
        shapely.prepare(self.exc)

    def dry(self, x: float, y: float, strict: bool = True) -> bool:
        import shapely

        if not self.ok:
            return True
        if not shapely.contains_xy(self.inc, x, y):
            return False
        return not (strict and shapely.contains_xy(self.exc, x, y))


# ---------------------------------------------------------------- search
def pad_points(centre, heading: float, keep: list[int]) -> list[tuple[Any, float]]:
    """(DCS Point, heading deg) of the kept pads, shifted so their centroid is `centre`
    (the converter centres its six-pad FARP on the campaign pads' centroid)."""
    sel = [LAYOUT[k] for k in keep]
    if not sel:
        return []
    df = sum(f for f, _, _ in sel) / len(sel)
    dr = sum(r for _, r, _ in sel) / len(sel)
    return [(centre.point_from_heading(heading, f - df).point_from_heading(heading + 90, r - dr),
             (heading + rel) % 360) for f, r, rel in sel]


def footprint(centre, heading: float) -> list[tuple[float, float]]:
    out = []
    for f, r in ((HALF_FWD, HALF_RIGHT), (HALF_FWD, -HALF_RIGHT), (-HALF_FWD, -HALF_RIGHT), (-HALF_FWD, HALF_RIGHT)):
        ll = centre.point_from_heading(heading, f).point_from_heading(heading + 90, r).latlng()
        out.append((ll.lat, ll.lng))
    return out


def grid_bearing(a, b) -> float:
    return math.degrees(math.atan2(b.y - a.y, b.x - a.x)) % 360


class _Frame:
    """Maps DCS offsets from the FOB (dx north-grid, dy east-grid, metres) to the
    Obstacles' local true-north metres: an affine fit, exact to well under a metre within
    a few km, so the search needs no projection call per candidate."""

    def __init__(self, fob_pos, to_xy) -> None:
        o = fob_pos.latlng()
        n = fob_pos.point_from_heading(0, 1000).latlng()
        e = fob_pos.point_from_heading(90, 1000).latlng()
        self.o = to_xy(o.lat, o.lng)
        nx, ny = to_xy(n.lat, n.lng)
        ex, ey = to_xy(e.lat, e.lng)
        self.a = ((nx - self.o[0]) / 1000, (ny - self.o[1]) / 1000)
        self.b = ((ex - self.o[0]) / 1000, (ey - self.o[1]) / 1000)

    def __call__(self, dx: float, dy: float) -> tuple[float, float]:
        return (self.o[0] + dx * self.a[0] + dy * self.b[0], self.o[1] + dx * self.a[1] + dy * self.b[1])


def _offsets(cx: float, cy: float, heading: float, rows) -> list[tuple[float, float]]:
    """DCS offsets of (forward, right) points of a block centred at (cx, cy)."""
    h = math.radians(heading)
    fx, fy, rx, ry = math.cos(h), math.sin(h), -math.sin(h), math.cos(h)
    return [(cx + fx * f + rx * r, cy + fy * f + ry * r) for f, r in rows]


_CORNERS = ((HALF_FWD, HALF_RIGHT), (HALF_FWD, -HALF_RIGHT), (-HALF_FWD, -HALF_RIGHT), (-HALF_FWD, HALF_RIGHT))


def _chart_footprint(area, fob_pos, cx: float, cy: float, heading: float) -> tuple[bool, float]:
    """(clear, open share) of the FARP footprint on the chart class grid: sampled every
    half chart pixel; clear = blocking pixels within dcs_landclass.BLOCK_TOLERANCE and at
    least MIN_CHART_OPEN open ground (not hidden under overprint)."""
    import numpy as np

    import dcs_landclass

    step = area.mpp / 2
    f = np.arange(-HALF_FWD, HALF_FWD + 0.1, step)
    r = np.arange(-HALF_RIGHT, HALF_RIGHT + 0.1, step)
    ff, rr = np.meshgrid(f, r)
    h = math.radians(heading)
    xs = fob_pos.x + cx + ff * math.cos(h) - rr * math.sin(h)
    ys = fob_pos.y + cy + ff * math.sin(h) + rr * math.cos(h)
    cls = area.classes_at(xs, ys)
    n = cls.size
    block = int(np.isin(cls, dcs_landclass.BLOCKING).sum())
    opn = float(np.isin(cls, (dcs_landclass.OPEN, dcs_landclass.ROAD)).sum()) / n
    return block <= dcs_landclass.BLOCK_TOLERANCE * n and opn >= MIN_CHART_OPEN, opn


#: least open chart ground in a FARP footprint (as site_check.MIN_OPEN)
MIN_CHART_OPEN = 0.25


def check(fob_pos, cx: float, cy: float, heading: float, obstacles: Optional[Obstacles], landmap: Landmap,
          frame: Optional[_Frame] = None, need_open: bool = True, area=None) -> dict[str, Any]:
    """Tests the FARP centred at DCS offset (cx, cy) from the FOB, facing `heading`, against
    the chart class grid `area` (dcs_landclass.Area) and/or OSM `obstacles`. "osm_clear" is
    the combined verdict (key kept for pads.json / overlay.py), "open_share" the chart's
    open share when charts are used (the smaller of chart and OSM when both are)."""
    from shapely.geometry import Polygon

    clear, share = True, 0.0
    if obstacles is not None:
        frame = frame or _Frame(fob_pos, obstacles.to_xy)
        fp = Polygon([frame(*p) for p in _offsets(cx, cy, heading, _CORNERS)])
        clear = obstacles.geom is None or not obstacles.geom.intersects(fp)
        if need_open and obstacles.open is not None:
            share = fp.intersection(obstacles.open).area / fp.area
    chart_clear = True
    if area is not None:
        chart_clear, cshare = _chart_footprint(area, fob_pos, cx, cy, heading)
        share = min(share, cshare) if (obstacles is not None and need_open) else cshare
    pads = [(fob_pos.x + x, fob_pos.y + y) for x, y in _offsets(cx, cy, heading, [(f, r) for f, r, _ in LAYOUT])]
    return {"osm_clear": clear and chart_clear, "chart_clear": chart_clear, "open_share": round(share, 2),
            "open_land": share >= OPEN_SHARE,
            "landmap_strict": all(landmap.dry(x, y, True) for x, y in pads),
            "landmap_dry": all(landmap.dry(x, y, False) for x, y in pads)}


def _candidates(bearing: float, lo: float, hi: float) -> list[tuple[float, float, float]]:
    """(dx, dy, heading) on a GRID_M grid with lo <= distance < hi, nearest first, ties
    closest to `bearing`."""
    out = []
    n = int(hi / GRID_M) + 1
    for i in range(-n, n + 1):
        for j in range(-n, n + 1):
            dx, dy = i * GRID_M, j * GRID_M
            d = math.hypot(dx, dy)
            if lo <= d < hi:
                h = math.degrees(math.atan2(dy, dx)) % 360
                dev = abs((h - bearing + 180) % 360 - 180)
                out.append((round(d / GRID_M), dev, dx, dy, h))
    out.sort()
    return [(dx, dy, h) for _, _, dx, dy, h in out]


def find_site(fob_pos, bearing: float, terrain, landmap: Landmap, cache: Optional[OsmCache] = None,
              pad_at: Optional[list] = None, *, use_osm: bool = False, charts: Any = "auto") -> dict[str, Any]:
    """Chooses the FARP centre for a FOB. Returns {centre, heading, distance, bearing,
    how, osm_clear (= footprint clear on every source used), chart_clear, open_land,
    open_share, landmap_strict, landmap_dry, warning, source, osm_error}.

    Candidate centres lie on a 25 m grid, nearest first (ties: closest to pad_bearing),
    the FARP facing away from the FOB as the converter faces it: first the near ring
    (250-600 m), then out to 2 km. Passes: clear (DCS charts; + OSM when use_osm), all open
    ground and outside the landmap's exclusion zones; then without the all-open test;
    then allowing exclusion zones (with a warning: the converter moves those).
    charts: a dcs_landclass.LandClass, "auto" (the terrain's map) or None."""
    from dcs.mapping import LatLng, Point

    import dcs_landclass

    # The DCS terrain layers first (dcs_surface.py, from the DCS install), the raster charts
    # only where the map has no surface5.
    import site_check

    area, src_name = None, ""
    import dcs_surface

    srf = dcs_surface.for_theater(site_check._theater_of(terrain))
    if srf is not None:
        sa = dcs_surface.SurfaceArea(srf, fob_pos.x, fob_pos.y, FAR_M + _REACH + 40)
        if sa.known_share >= 0.6:
            area, src_name = sa, "DCS terrain layers"
    if area is None:
        lc = dcs_landclass.for_terrain(terrain) if charts == "auto" else charts
        area = lc.area(fob_pos.x, fob_pos.y, FAR_M + _REACH + 40) if lc is not None else None
        src_name = f"DCS charts {area.mpp:g} m/px" if area is not None else ""
    if area is None:  # no DCS install (the cloud): the terrain-geodata export, 100 m land cover
        import geodata

        gd = geodata.for_theater(site_check._theater_of(terrain))
        if gd is not None:
            ga = geodata.GeoArea(gd, fob_pos.x, fob_pos.y, FAR_M + _REACH + 40)
            if ga.known_share >= 0.6:
                area, src_name = ga, geodata.source_name(gd)
    ll = fob_pos.latlng()
    obstacles, osm_error = None, None
    if use_osm and cache is not None:
        try:
            obstacles = Obstacles(ll.lat, ll.lng, cache.get(ll.lat, ll.lng))
        except RuntimeError as ex:
            osm_error = str(ex)
    parts = ([src_name] if area is not None else []) + (["OSM"] if obstacles is not None else [])
    source = " + ".join(parts) or "landmap only"

    def result(centre, how: str, warning: str = "") -> dict[str, Any]:
        dist = fob_pos.distance_to_point(centre)
        heading = grid_bearing(fob_pos, centre) if dist > 20 else bearing
        r = {"centre": centre, "heading": heading, "distance": dist, "bearing": heading, "how": how,
             "warning": warning, "osm_error": osm_error, "source": source}
        r.update(check(fob_pos, centre.x - fob_pos.x, centre.y - fob_pos.y, heading, obstacles, landmap,
                       area=area))
        return r

    if pad_at is not None:
        c = Point.from_latlng(LatLng(float(pad_at[0]), float(pad_at[1])), terrain)
        r = result(c, "pad_at")
        problems = []
        if (obstacles is not None or area is not None) and not r["osm_clear"]:
            problems.append("town, forest or water (or no visible open ground) in the footprint")
        if not r["landmap_strict"]:
            problems.append("a landmap exclusion zone or water (the converter will move the pads up to 300 m)")
        if problems:
            r["warning"] = "pad_at has " + " and ".join(problems)
        return r
    if obstacles is None and area is None:
        why = f"OSM unreachable ({osm_error})" if osm_error else "no DCS charts for this map and OSM off"
        return result(fob_pos.point_from_heading(bearing, DEFAULT_M), "default",
                      f"{why}: pads at the old 300 m / {bearing:.0f} deg spot, unchecked for towns and woods "
                      "(landmap only); set pad_at or rebuild with campaign.use_osm")
    near = _candidates(bearing, MIN_M, NEAR_M + 1)
    far = _candidates(bearing, NEAR_M + 1, FAR_M + 1)
    passes = [(near, ("landmap_strict", "open_land")), (far, ("landmap_strict", "open_land")),
              (near, ("landmap_strict",)), (far, ("landmap_strict",)),
              (near, ("landmap_dry",)), (far, ("landmap_dry",))]
    frame = _Frame(fob_pos, obstacles.to_xy) if obstacles is not None else None
    for cands, need in passes:
        if obstacles is not None and cands is far and not getattr(obstacles, "far", False):
            try:  # the near query only reaches 600 m: fetch the wider area once
                obstacles = Obstacles(ll.lat, ll.lng, cache.get(ll.lat, ll.lng, FAR_QUERY_RADIUS_M))
                obstacles.far = True
                frame = _Frame(fob_pos, obstacles.to_xy)
            except RuntimeError as ex:
                osm_error = str(ex)
                break
        for dx, dy, h in cands:
            ok = check(fob_pos, dx, dy, h, obstacles, landmap, frame, need_open="open_land" in need, area=area)
            if ok["osm_clear"] and all(ok[k] for k in need):
                if "landmap_dry" in need:
                    warning = ("no site clear of towns/woods/water AND outside the landmap's exclusion zones "
                               f"within {FAR_M:.0f} m: the converter will move these pads up to 300 m, check the "
                               "converted mission or set pad_at")
                elif "open_land" not in need:
                    warning = (f"no all-open footprint within {FAR_M:.0f} m: pads are clear of chart towns, "
                               "woods and water, but check the spot on the overlay's satellite layer "
                               "(farms, copses?) or set pad_at")
                else:
                    warning = ""
                centre = Point(fob_pos.x + dx, fob_pos.y + dy, terrain)
                return result(centre, "search", warning)
    return result(fob_pos.point_from_heading(bearing, DEFAULT_M), "default",
                  f"no open ground for the FARP within {FAR_M:.0f} m: pads at the old 300 m spot, "
                  "set pad_at to an open field")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("lat", type=float)
    p.add_argument("lon", type=float)
    p.add_argument("--bearing", type=float, default=90)
    p.add_argument("--theater", default="GermanyCW")
    p.add_argument("--cache", type=Path, help="OSM answers cache (with --osm)")
    p.add_argument("--osm", action="store_true", help="also check OpenStreetMap (Overpass); off by default")
    a = p.parse_args()
    from dcs.mapping import LatLng, Point

    import dcs_charts

    terrain = dcs_charts.LiteTerrain(a.theater)  # lat/lon <-> x/z only: no terrain load
    cache = OsmCache(a.cache) if a.osm else None
    r = find_site(Point.from_latlng(LatLng(a.lat, a.lon), terrain), a.bearing, terrain,
                  Landmap(_ret.theater_key(a.theater)), cache, use_osm=a.osm)
    if cache:
        cache.save()
    c = r["centre"].latlng()
    print(f"centre {c.lat:.6f} {c.lng:.6f}  {r['distance']:.0f} m at {r['bearing']:.0f} deg ({r['how']}, "
          f"{r['source']})  clear={r['osm_clear']} open={r['open_share']:.0%} "
          f"landmap_strict={r['landmap_strict']}  {r['warning']}")


if __name__ == "__main__":
    main()
