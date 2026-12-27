"""Keeps placed objectives (and FOB compounds) out of towns, woods and water.

Retribution builds every objective's layout (a SAM site, a depot, the FOB compound of
barracks, command centre and warehouse) around the spec point, and the converter spawns it
there: a point in a town puts units inside DCS's buildings. This checks a square footprint
around each point (half-size HALF_M by objective type, aligned to the DCS grid) and finds
the nearest clear spot, nearest ring first (50 m steps), within max_shift_m; on the first
ring with clear spots it takes the one with the most open chart ground. Sources:

  - the DCS terrain's own layers (dcs_surface.py, PRIMARY, offline from the DCS install):
    no TOWN, FOREST or WATER in the footprint, as the map's surface5 paints them, plus the
    F10 map's own town fill (map/<Map>.sup5).
  - the DCS map's own raster charts (dcs_landclass.py): ONLY where a map has no surface5
    file. No TOWN, FOREST or WATER chart
    pixel (1 % allowance) and at least MIN_OPEN open ground; they do not show single
    buildings, villages (a circle symbol only), small woods, parks or tree rows.
  - Retribution's landmap.p exclusion zones (towns and forests as Retribution knows them):
    footprint corners and centre must be outside them. Always on when the file exists.
  - OpenStreetMap buildings, water and woods (pad_site's Overpass query, cached in
    <id>.osm_pads.json): ONLY with use_osm=True / --osm (spec: campaign.use_osm: true).
    Today's world, not DCS's; sends the point to public Overpass mirrors.

    python site_check.py LAT LON [--half 80] [--max 1500] [--theater Sinai] [--osm]   (theater inferred from the point if left out)

build_campaign.py moves every objective with it (report: MOVED lines; `fixed: true` on an
objective keeps it where it is) and warns about FOB centres that are not clear (FOBs are
not moved automatically: their routes are on roads to that point; take the suggested spot
into the spec and rerun roads.py).
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402
import pad_site  # noqa: E402

#: footprint half-size (m) by objective type: what Retribution's layouts spread over
HALF_M = {"lorad": 220, "lorad_west": 220, "merad": 150, "merad_west": 150, "shorad": 60, "shorad_west": 60,
          "aaa": 50, "ewr": 60, "armor": 90, "missile": 120, "coastal": 120, "factory": 90, "ammo": 90,
          "motorpool": 90, "strike": 80, "command": 70, "comms": 50, "power": 70, "fob": 160}
STEP_M = 50.0
#: least share of OPEN (or ROAD) chart pixels a footprint needs: one hidden under a big
#: text label or obstacle symbol (class OTHER) may be in a town, so it does not count
MIN_OPEN = 0.25


def square(lat: float, lon: float, half: float) -> list[tuple[float, float]]:
    dlat = half / 110574.0
    dlon = half / (111320.0 * math.cos(math.radians(lat)))
    return [(lat - dlat, lon - dlon), (lat - dlat, lon + dlon), (lat + dlat, lon + dlon), (lat + dlat, lon - dlon)]


def _theater_of(terrain) -> str:
    key = getattr(terrain, "theater_key", None)  # dcs_charts.LiteTerrain
    if key is None:
        name = type(terrain).__name__
        key = next((k for k, v in _ret.THEATERS.items() if v == name), name)
    return key


def find_clear(pos, half: float, terrain, landmap: Optional[pad_site.Landmap],
               cache: Optional[pad_site.OsmCache] = None, max_shift_m: float = 1500.0, *,
               use_osm: bool = False, charts: Any = "auto",
               surface: Any = "auto", geo: Any = "auto") -> dict[str, Any]:
    """{"pos": Point, "moved_m": float, "clear": bool, "why": str, "source": str} for a DCS
    Point. surface: a dcs_surface.Surface, "auto" (the terrain's map) or None - the primary
    source. charts: a dcs_landclass.LandClass, "auto" or None - used only where the map has
    no surface5. geo: a geodata.GeoData, "auto" or None - the terrain-geodata export, used only
    where there is neither (a computer without DCS). OSM is only asked when use_osm is True
    (and a cache is given)."""
    from dcs.mapping import LatLng, Point

    import dcs_landclass

    sources = []
    # The DCS terrain's own painted layers (dcs_surface.py, offline, every map with a
    # surface5 file): towns, forest, water, roads exactly as the ALT/F10 map draws them.
    sa = None
    if surface is not None:
        import dcs_surface

        srf = dcs_surface.for_theater(_theater_of(terrain)) if surface == "auto" else surface
        if srf is not None:
            sa = dcs_surface.SurfaceArea(srf, pos.x, pos.y, max_shift_m + half + 60)
            if sa.known_share < 0.05:
                sa = None
    if sa is not None:
        sources.append("DCS terrain layers")
    area = None
    if sa is None:
        lc = dcs_landclass.for_terrain(terrain) if charts == "auto" else charts
        area = lc.area(pos.x, pos.y, max_shift_m + half + 60) if lc is not None else None
        if area is not None:
            sources.append(f"DCS charts {area.mpp:g} m/px (fallback: no surface5 for this map)")
    ga = None
    if sa is None and area is None and geo is not None:
        import geodata

        gd = geodata.for_theater(_theater_of(terrain)) if geo == "auto" else geo
        if gd is not None:
            ga = geodata.GeoArea(gd, pos.x, pos.y, max_shift_m + half + 60)
            if ga.known_share < 0.05:
                ga = None
        if ga is not None:
            sources.append(geodata.source_name(gd))
    if landmap is not None and landmap.ok:
        sources.append("landmap")
    ll = pos.latlng()
    obs, why_osm = None, ""
    if use_osm and cache is not None:
        radius = int(max_shift_m + half * 1.5 + 30)
        try:
            obs = pad_site.Obstacles(ll.lat, ll.lng, cache.get(ll.lat, ll.lng, radius))
            sources.append("OSM")
        except RuntimeError as ex:  # every Overpass mirror failed
            why_osm = f"OSM not reachable ({ex})"
    if area is None and sa is None and ga is None and not why_osm:
        why_osm = "no DCS terrain layers, charts or map export here (landmap only)"

    def ok(dx: float, dy: float) -> tuple[bool, str, float]:
        """(clear, why not, open share) of the footprint at DCS offset (dx, dy) from pos."""
        x, y = pos.x + dx, pos.y + dy
        share = 0.0
        if area is not None:
            sq = area.square(x, y, half)
            if sq["n"] and sq["block"] > dcs_landclass.BLOCK_TOLERANCE * sq["n"]:
                return False, "DCS charts: " + "/".join(area.blockers_in(x, y, half)) + " in the footprint", 0.0
            share = sq["open"] / sq["n"] if sq["n"] else 0.0
            if sq["charted"] and share < MIN_OPEN:
                return False, "DCS charts: footprint hidden under text/symbols (no open ground seen)", share
        if sa is not None:
            import dcs_surface

            sq2 = sa.square(x, y, half)
            if sq2["n"] and sq2["block"] > dcs_surface.BLOCK_TOLERANCE * sq2["n"]:
                return False, "DCS terrain: " + "/".join(sa.blockers_in(x, y, half)) + " in the footprint", 0.0
            if sq2["n"]:
                share = max(share, sq2["open"] / sq2["n"])
        if ga is not None:
            import geodata

            sq3 = ga.square(x, y, half)
            if sq3["n"] and sq3["block"] > geodata.BLOCK_TOLERANCE * sq3["n"]:
                return False, "DCS map export: " + "/".join(ga.blockers_in(x, y, half)) + " in the footprint", 0.0
            if sq3["n"]:
                share = max(share, sq3["open"] / sq3["n"])
        if landmap is not None and landmap.ok:
            h = half * 0.7
            for cx, cy in ((x, y), (x - h, y - h), (x - h, y + h), (x + h, y + h), (x + h, y - h)):
                if not landmap.dry(cx, cy, strict=True):
                    return False, "Retribution landmap town/forest/water", 0.0
        if obs is not None:
            p = Point(x, y, terrain).latlng()
            sq_ll = square(p.lat, p.lng, half)
            if obs.blocked(sq_ll):
                return False, "OSM buildings/woods/water in the footprint", 0.0
            share = max(share, obs.open_share(sq_ll))
        return True, "", share

    good, why0, _ = ok(0.0, 0.0)
    src = " + ".join(sources) or "nothing"
    if good:
        return {"pos": pos, "moved_m": 0.0, "clear": True, "why": why_osm, "source": src}
    r = STEP_M
    while r <= max_shift_m:
        n = max(8, int(2 * math.pi * r / STEP_M))
        best = None
        for i in range(n):
            a = 2 * math.pi * i / n
            dx, dy = r * math.cos(a), r * math.sin(a)  # DCS x north, y east
            g, _, share = ok(dx, dy)
            if g and (best is None or share > best[0]):
                best = (share, dx, dy)
        if best:
            return {"pos": Point(pos.x + best[1], pos.y + best[2], terrain), "moved_m": r, "clear": True,
                    "why": why0, "source": src}
        r += STEP_M
    return {"pos": pos, "moved_m": 0.0, "clear": False, "why": why0, "source": src}


#: Rough lat/lon box per DCS map, smallest/most specific first (Sinai before Syria, the
#: Channel before Normandy), to infer --theater from the point when it is not given.
THEATER_BOXES = [
    ("The Channel", 50.0, 0.0, 51.8, 2.8), ("Normandy", 48.0, -3.0, 51.5, 3.0),
    ("Sinai", 27.0, 29.5, 32.3, 35.5), ("Syria", 31.5, 30.0, 38.5, 42.5),
    ("Caucasus", 40.5, 36.0, 46.0, 47.0), ("Persian Gulf", 23.0, 51.0, 30.5, 60.0),
    ("Iraq", 29.0, 38.5, 37.5, 49.0), ("Afghanistan", 29.0, 60.0, 38.5, 72.0),
    ("GermanyCW", 49.0, 6.0, 55.5, 16.5), ("Kola", 64.0, 15.0, 71.5, 45.0),
    ("Nevada", 35.0, -118.5, 38.5, -113.0), ("Mariana Islands", 12.0, 143.0, 21.0, 147.0),
    ("Falklands", -57.0, -77.0, -46.0, -55.0),
]


def infer_theater(lat: float, lon: float) -> str | None:
    for name, s, w, n, e in THEATER_BOXES:
        if s <= lat <= n and w <= lon <= e:
            return name
    return None


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("lat", type=float)
    p.add_argument("lon", type=float)
    p.add_argument("--half", type=float, default=80)
    p.add_argument("--max", type=float, default=1500)
    p.add_argument("--theater", default=None,
                   help="DCS map; inferred from the point when left out (always give it on overlapping maps)")
    p.add_argument("--osm", action="store_true", help="also check OpenStreetMap (Overpass); off by default")
    a = p.parse_args()
    if not a.theater:
        a.theater = infer_theater(a.lat, a.lon)
        if not a.theater:
            sys.exit("site_check: no --theater and the point is on no known DCS map; give --theater")
        print(f"NOTE: no --theater given; using {a.theater} from the point (give --theater to be sure)",
              file=sys.stderr)
    from dcs.mapping import LatLng, Point

    import dcs_charts

    terrain = dcs_charts.LiteTerrain(a.theater)  # lat/lon <-> x/z only: no 1 min terrain load
    lm = pad_site.Landmap(_ret.theater_key(a.theater))
    r = find_clear(Point.from_latlng(LatLng(a.lat, a.lon), terrain), a.half, terrain, lm,
                   pad_site.OsmCache(None) if a.osm else None, a.max, use_osm=a.osm)
    ll = r["pos"].latlng()
    print(f"{'clear' if r['clear'] else 'NOT clear'}: [{ll.lat:.5f}, {ll.lng:.5f}] moved {r['moved_m']:.0f} m "
          f"({r['why'] or 'ok'}; checked: {r['source']})")


if __name__ == "__main__":
    main()
