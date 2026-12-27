"""What the DCS map's own charts show at a spot: town, forest, water, road or open ground.

Reads the map's F10 raster charts (dcs_charts.py: RasterCharts\\rasterCharts.sup5 + the
DDS tiles), offline, at the finest chart scale covering the point (16 or 32 m/px; 64 m/px
where nothing finer exists), and sorts every pixel into a class by its colour:

    OPEN    light background, hypsometric (height) tints, fields and grass
    TOWN    built-up area: the chart's town tint (grey on the 1:500k ONC/TPC sheets,
            dark red-brown with white streets on Caucasus' 1:250k sheets)
    FOREST  the green wood tint
    WATER   blue: sea, lakes, rivers (big rivers as a band, small ones as a 1-2 px line)
    ROAD    the red-brown road lines (main roads only, see below)
    OTHER   overprint and line work: black/navy/purple text, airspace and obstacle
            symbols, railways, contours, borders, unreadable mixtures
    NONE    no chart there

    python dcs_landclass.py at THEATER LAT LON [--half 150]          class counts of a footprint
    python dcs_landclass.py png THEATER LAT LON --half 2000 --png X.png  chart | class map side by side
    python dcs_landclass.py road THEATER LAT LON [--within 40]       nearest chart road pixel

What the charts can and cannot tell (looked at on GermanyCW Schwedt, Gryfino/Oder, Laage,
Schorfheide, and on Caucasus Tbilisi, Gori, Kutaisi, Sukhumi):
  - They are aeronautical charts (GermanyCW: 1:500k at 32/64 m/px; Caucasus: 1:250k at
    16 m/px on the west/coast, 1:500k at 32 m/px elsewhere), georeferenced exactly
    (airfield symbols sit on the airfields). Generalised: a town is its built-up outline,
    not buildings. NO individual buildings, no single trees, no tree rows, no parks.
  - Villages are only a small open circle symbol (no area): not detected as TOWN. Many
    small woods are left out. Retribution's landmap (pad_site.Landmap) is checked as well.
  - Roads: main and secondary roads only (brown/red lines, 2-4 px wide); tracks and minor
    roads are not drawn, and the 1:250k sheets draw some main roads as white bands with a
    black casing and secondary roads black (neither read as ROAD). Generalisation puts a
    drawn road up to ~150-300 m from the real one (no systematic offset: measured against
    OSRM routes, median offset 0 m north / 30 m east on GermanyCW, but a typical 100-300 m
    spread). Of fulcrum_oder_1989's OSRM route points only ~25 % have a chart road within
    150 m, ~10 % lie in towns (streets not drawn), ~20 % under overprint. So the road check
    finds points far from any main road, it cannot prove a point is on a DCS road. The
    international border is drawn the same brown and reads as ROAD.
  - Text, airspace and obstacle overprint hide what is under them (class OTHER); inside a
    town/wood/lake it takes that area's class. Pale blue chart text can read as WATER
    (conservative for placement).
  - GermanyCW has no 16 m/px sheets: one pixel is 32 m.
  - The F10 "Map" mode vectors (dcs_f10map.py) are DCS's own road graph but too sparse on
    GermanyCW (main roads, Germany only; median 1.2 km from fulcrum_oder's route points),
    so the charts are used.
Speed: opening a map ~0.1-0.5 s (index only, no terrain load); a tile decodes and
classifies in ~0.5 s the first time it is touched (cached after: 160 tiles); then a
footprint check takes ~0.3-0.5 ms, a road_point ~0.5-0.8 ms, and site_check / pad_site
test a candidate in microseconds (one class grid per search, summed-area tables).

Used by site_check.py (objectives and FOB compounds), pad_site.py (FARP pads) and roads.py /
validate_campaign.py (route waypoints and convoy spawn points on chart roads).
"""

from __future__ import annotations

import argparse
import functools
import math
import sys
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dcs_charts  # noqa: E402

NONE, OPEN, TOWN, FOREST, WATER, ROAD, OTHER = range(7)
NAMES = {NONE: "none", OPEN: "open", TOWN: "town", FOREST: "forest", WATER: "water", ROAD: "road", OTHER: "other"}
#: classes a placed objective's footprint must not contain
BLOCKING = (TOWN, FOREST, WATER)
#: display colours of the classes (png)
PALETTE = {NONE: (40, 40, 40), OPEN: (235, 235, 215), TOWN: (200, 30, 30), FOREST: (30, 140, 40),
           WATER: (40, 110, 230), ROAD: (250, 160, 0), OTHER: (150, 150, 150)}
#: chart scales used for classification, finest first (coarser sheets are cruder drawings)
MAX_MPP = 64.0
#: how far a chart road may be for a route point to count as "near" it (snap candidate)
NEAR_ROAD_M = 150.0


def _box_sum(m, k: int):
    """Sum of a k x k box (top-left anchored at offset -(k//2)) over a 2-D array."""
    import numpy as np

    p = k // 2
    a = np.pad(m.astype(np.int32), ((p + 1, k - p - 1), (p + 1, k - p - 1)))
    c = a.cumsum(0).cumsum(1)
    return c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]


def _erode(m, k: int):
    return _box_sum(m, k) == k * k


def _dilate(m, k: int):
    return _box_sum(m, k) > 0


def _hsv(a):
    """(h deg, s 0-1, v 0-1) of a float RGB(A) array."""
    import numpy as np

    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    d = mx - mn
    s = np.where(mx > 0, d / np.maximum(mx, 1), 0)
    dd = np.maximum(d, 1e-3)
    h = np.where(mx == r, ((g - b) / dd) % 6, np.where(mx == g, (b - r) / dd + 2, (r - g) / dd + 4)) * 60.0
    return np.where(d < 1e-3, 0, h), s, mx / 255.0


def classify(rgba, mpp: float):
    """Class raster (uint8, NONE..OTHER) of a chart image (RGBA uint8 array).

    Lines are read from the raw pixels, areas from a blurred copy: the 1:250k sheets
    (16 m/px) print their tints as halftone screens (a town is a checker of dark red-brown
    and pink, the sea blue dots on white, woods green dots), which a ~80 m box blur turns
    into the tint colour; at 32 m/px the screens are already solid (no blur).
    Colour rules (HSV), calibrated on GermanyCW (Schwedt, Gryfino, Laage, Schorfheide) and
    Caucasus (Tbilisi, Gori, Kutaisi, Sukhumi) sheets:
      water  blue/cyan hue 170-220 deg, saturation > 0.18 (> 0.10 for the pale lake/sea
             fill, value > 0.7; > 0.12 blurred), value > 0.5; every raw water pixel counts
             (rivers are 1-2 px lines). Lakes are hue ~205-215; the restricted-area discs and
             navy/violet overprint (hue 225-300) are OTHER.
      forest green dominant (G - R >= 10, G - B >= 25), value 0.35-0.92
      town   grey (saturation < 0.22, value 0.28-0.68, not violet: the 1:500k town tint) or dark
             red-brown (hue <= 25 or >= 335, saturation >= 0.3, value < 0.62: the 1:250k
             fill, 16 m/px sheets only), kept where it survives an opening ~120 m wide
             (grey) or ~130 m (brown: roads are the same colour), closed over street/text
             holes
      road   raw red/brown pixels (hue <= 24 or >= 335, saturation >= 0.42, value 0.2-0.85)
             outside towns: the main road lines. The international border is drawn the
             same brown on the GermanyCW sheets and reads as ROAD.
      open   any other light pixel (value > 0.6): background, height tints, fields.
    Overprint (OTHER) inside a town/wood/water area takes that area's class (>= 30 % of a
    ~480 m window)."""
    import numpy as np

    a = rgba.astype(np.float32)
    alpha = a[..., 3]
    h, s, v = _hsv(a)
    k = 5 if mpp <= 20 else 1
    if k > 1:
        blur = np.stack([_box_sum(a[..., c], k) / (k * k) for c in range(3)], axis=-1)
        bh, bs, bv = _hsv(blur)
        br, bg, bb = blur[..., 0], blur[..., 1], blur[..., 2]
    else:
        bh, bs, bv = h, s, v
        br, bg, bb = a[..., 0], a[..., 1], a[..., 2]

    water = (((h >= 170) & (h <= 220) & (s > 0.18) & (v > 0.5))
             | ((h >= 190) & (h <= 220) & (s > 0.10) & (v > 0.7)))  # pale lake/lagoon/sea fill
    water &= _box_sum(water, 5) >= 5  # drop specks of anti-aliased navy text
    water_area = water | (((bh >= 170) & (bh <= 220) & (bs > 0.12) & (bv > 0.55)) if k > 1 else False)
    forest = (bg - br >= 10) & (bg - bb >= 25) & (bv > 0.35) & (bv < 0.92)
    red = ((h <= 24) | (h >= 335)) & (s >= 0.42) & (v > 0.2) & (v < 0.85)
    # grey town tint, but not the lilac airspace bands and navy hatching (violet hue)
    grey = (bs < 0.22) & (bv > 0.28) & (bv < 0.68) & ~((bh >= 215) & (bh <= 300) & (bs >= 0.13))
    kg = max(4, int(round(120.0 / mpp)))  # lines, text and hatching are thinner than this
    town = _dilate(_erode(grey, kg), kg)
    if k > 1:  # the 1:250k red-brown fill; roads are the same brown, up to ~100 m wide
        brown = ((bh <= 25) | (bh >= 335)) & (bs >= 0.3) & (bv < 0.62) & (bv > 0.2)
        kb = max(4, int(round(130.0 / mpp)))
        town |= _dilate(_erode(brown, kb), kb)
    town = _erode(_dilate(town, kg), kg) | town  # close street/text holes
    out = np.full(alpha.shape, OTHER, np.uint8)
    out[v > 0.6] = OPEN
    out[forest & ~town] = FOREST
    out[red & ~town] = ROAD
    out[water_area & ~town] = WATER
    out[water] = WATER
    out[town & ~water] = TOWN
    # Text and symbols printed over a town, wood or lake: the area class around them when
    # it fills >= 30 % of a ~480 m window (an obstacle symbol inside a town is still town).
    kw = max(7, int(round(480.0 / mpp)))
    other = out == OTHER
    best, best_n = np.zeros(out.shape, np.uint8), np.zeros(out.shape, np.int32)
    for c in (WATER, FOREST, TOWN):
        n_c = _box_sum(out == c, kw)
        better = n_c > best_n
        best[better], best_n[better] = c, n_c[better]
    fill = other & (best_n >= 0.3 * kw * kw)
    out[fill] = best[fill]
    out[alpha == 0] = NONE
    return out


class LandClass:
    """Chart classes of one map. lc.at(lat, lon, half_m) -> footprint summary;
    lc.road(lat, lon, within_m) -> nearest chart road pixel."""

    def __init__(self, theater: str, terrain=None, charts: Optional[dcs_charts.Charts] = None):
        self.charts = charts or dcs_charts.Charts(theater, terrain)
        self.levels = [m for m in self.charts.levels if m <= MAX_MPP] or self.charts.levels[:1]

    @functools.lru_cache(maxsize=160)
    def tile_classes(self, name: str):
        t = self.charts._by_name[name]
        return classify(self.charts.image(name), t["mpp"])

    def level_at(self, lat: float, lon: float) -> Optional[float]:
        x, z = self.charts.ll_to_xz(lat, lon)
        for t in self.charts.tiles_at(x, z):
            if t["mpp"] in self.levels:
                return t["mpp"]
        return None

    def grid(self, lat: float, lon: float, half_m: float, mpp: Optional[float] = None):
        """(class grid, mpp, (xx, zz)) of the native pixels in a square around lat/lon."""
        mpp = mpp or self.level_at(lat, lon)
        if mpp is None:
            return None, None, None
        xx, zz = self.charts.patch_grid(lat, lon, half_m, mpp)
        return self.charts.sample_xz(xx, zz, mpp, self.tile_classes), mpp, (xx, zz)

    def at(self, lat: float, lon: float, half_m: float) -> dict[str, Any]:
        """Class shares of the square footprint (half_m each way, DCS grid aligned):
        {mpp, n, share: {class name: 0-1}, blocked: bool, blockers: [names], open: share}.
        blocked = any TOWN, FOREST or WATER pixel in it (a river line is 1-2 px)."""
        import numpy as np

        cls, mpp, _ = self.grid(lat, lon, half_m)
        if cls is None:
            return {"mpp": None, "n": 0, "share": {}, "blocked": False, "blockers": [], "open": 0.0,
                    "charted": False}
        n = cls.size
        cnt = np.bincount(cls.ravel(), minlength=7)
        share = {NAMES[c]: round(float(cnt[c]) / n, 3) for c in range(7) if cnt[c]}
        blockers = [NAMES[c] for c in BLOCKING if cnt[c]]
        return {"mpp": mpp, "n": n, "share": share, "blocked": bool(blockers), "blockers": blockers,
                "open": float(cnt[OPEN] + cnt[ROAD]) / n, "charted": cnt[NONE] < n}

    def road(self, lat: float, lon: float, within_m: float = 150.0) -> dict[str, Any]:
        """Nearest ROAD pixel to lat/lon within within_m: {dist_m, lat, lon, mpp} (dist_m
        None when there is none, mpp None when no chart covers the point)."""
        import numpy as np

        cls, mpp, xz = self.grid(lat, lon, within_m)
        if cls is None:
            return {"dist_m": None, "lat": None, "lon": None, "mpp": None}
        ys, xs = np.nonzero(cls == ROAD)
        if not len(ys):
            return {"dist_m": None, "lat": None, "lon": None, "mpp": mpp}
        c = cls.shape[0] // 2
        dist = np.hypot(ys - c, xs - c) * mpp
        i = int(np.argmin(dist))
        if dist[i] > within_m:
            return {"dist_m": None, "lat": None, "lon": None, "mpp": mpp}
        la, lo = self.charts.xz_to_ll(xz[0][ys[i], xs[i]], xz[1][ys[i], xs[i]])
        return {"dist_m": float(dist[i]), "lat": float(la), "lon": float(lo), "mpp": mpp}

    def area(self, x: float, z: float, half_m: float) -> Optional["Area"]:
        """Class grid around DCS point (x, z) for many footprint tests (site_check, pad_site)."""
        lat, lon = self.charts.xz_to_ll(x, z)
        mpp = self.level_at(lat, lon)
        if mpp is None:
            return None
        return Area(self, x, z, half_m, mpp)

    def road_point(self, lat: float, lon: float, on_m: Optional[float] = None,
                   near_m: float = NEAR_ROAD_M) -> dict[str, Any]:
        """Is this route waypoint / spawn point on a chart road? {state, dist_m, snap, mpp}:
          on      a ROAD pixel within on_m (default max(40 m, 2 px))
          near    the nearest ROAD pixel is on_m..near_m away: `snap` = [lat, lon] of it
          town    inside a chart town (streets are not drawn there): not judged
          hidden  under text/symbol overprint: not judged
          off     no chart road within near_m: a minor road the chart leaves out, or no road
          nochart no chart covers the point."""
        import numpy as np

        r = self.road(lat, lon, near_m)
        mpp = r["mpp"]
        if mpp is None:
            return {"state": "nochart", "dist_m": None, "snap": None, "mpp": None}
        on = on_m if on_m is not None else max(40.0, 2 * mpp)
        if r["dist_m"] is not None and r["dist_m"] <= on:
            return {"state": "on", "dist_m": r["dist_m"], "snap": None, "mpp": mpp}
        cls, _, _ = self.grid(lat, lon, max(50.0, 1.5 * mpp), mpp)
        cnt = np.bincount(cls.ravel(), minlength=7)
        if cnt[TOWN]:
            state = "town"
        elif cnt[OTHER] > 0.3 * cls.size:
            state = "hidden"
        else:
            state = "near" if r["dist_m"] is not None else "off"
        snap = [round(r["lat"], 5), round(r["lon"], 5)] if r["dist_m"] is not None else None
        return {"state": state, "dist_m": r["dist_m"], "snap": snap, "mpp": mpp}


class Area:
    """A class grid around a DCS point with summed-area tables, so a search can test
    thousands of candidate footprints cheaply. Rows run north to south (DCS x falling),
    columns west to east (DCS z rising), one native chart pixel each."""

    def __init__(self, lc: LandClass, x: float, z: float, half_m: float, mpp: float):
        import numpy as np

        self.mpp = mpp
        n = int(math.ceil(half_m / mpp))
        off = np.arange(-n, n + 1) * mpp
        self.x_top, self.z_left = x + n * mpp, z - n * mpp
        zz, xx = np.meshgrid(z + off, x - off)
        self.cls = lc.charts.sample_xz(xx, zz, mpp, lc.tile_classes)
        self.block = np.isin(self.cls, BLOCKING)
        self._sat = {}
        for key, m in (("block", self.block), ("open", np.isin(self.cls, (OPEN, ROAD))),
                       ("none", self.cls == NONE)):
            s = np.zeros((m.shape[0] + 1, m.shape[1] + 1), np.int32)
            s[1:, 1:] = m.astype(np.int32).cumsum(0).cumsum(1)
            self._sat[key] = s

    def _rc(self, x: float, z: float) -> tuple[int, int]:
        return int(round((self.x_top - x) / self.mpp)), int(round((z - self.z_left) / self.mpp))

    def square(self, x: float, z: float, half_m: float) -> dict[str, Any]:
        """Counts in the DCS-grid-aligned square footprint: {n, block, open, charted}."""
        r, c = self._rc(x, z)
        k = int(math.ceil(half_m / self.mpp))
        h, w = self.cls.shape
        r0, r1, c0, c1 = max(0, r - k), min(h, r + k + 1), max(0, c - k), min(w, c + k + 1)
        if r0 >= r1 or c0 >= c1:
            return {"n": 0, "block": 0, "open": 0, "charted": False}

        def cnt(key):
            s = self._sat[key]
            return int(s[r1, c1] - s[r0, c1] - s[r1, c0] + s[r0, c0])

        n = (r1 - r0) * (c1 - c0)
        return {"n": n, "block": cnt("block"), "open": cnt("open"), "charted": cnt("none") < n}

    def classes_at(self, xs, zs):
        """Classes at DCS points (numpy arrays); NONE outside the grid."""
        import numpy as np

        r = np.rint((self.x_top - np.asarray(xs)) / self.mpp).astype(int)
        c = np.rint((np.asarray(zs) - self.z_left) / self.mpp).astype(int)
        h, w = self.cls.shape
        ok = (r >= 0) & (r < h) & (c >= 0) & (c < w)
        out = np.zeros(r.shape, np.uint8)
        out[ok] = self.cls[r[ok], c[ok]]
        return out

    def blockers_in(self, x: float, z: float, half_m: float) -> list[str]:
        """Names of the blocking classes present in a square footprint."""
        import numpy as np

        r, c = self._rc(x, z)
        k = int(math.ceil(half_m / self.mpp))
        sub = self.cls[max(0, r - k):r + k + 1, max(0, c - k):c + k + 1]
        cnt = np.bincount(sub.ravel(), minlength=7)
        return [NAMES[b] for b in BLOCKING if cnt[b]]


#: share of a footprint's pixels that may be blocking before it counts as blocked (chart
#: noise allowance; a river line across a footprint is several % and still blocks)
BLOCK_TOLERANCE = 0.01


@functools.lru_cache(maxsize=4)
def for_theater(theater: str) -> Optional[LandClass]:
    """Shared LandClass of a map, or None when DCS or its raster charts are not installed."""
    try:
        return LandClass(theater)
    except SystemExit:
        return None
    except Exception:  # noqa: BLE001 - a broken chart install must not stop a build
        return None


def for_terrain(terrain) -> Optional[LandClass]:
    """for_theater() of a pydcs terrain object (GermanyColdWar -> germanycw...)."""
    import _ret

    key = getattr(terrain, "theater_key", None)  # dcs_charts.LiteTerrain
    if key is None:
        name = type(terrain).__name__
        key = next((k for k, v in _ret.THEATERS.items() if v == name), None)
    return for_theater(key) if key else None


def check_route_points(lc: LandClass, entry: dict[str, Any], near_m: float = NEAR_ROAD_M) -> dict[str, Any]:
    """Chart road check of one <id>.roads.json entry: every point the builder uses (the
    route start, via points and end - the dcs_* snaps when present - and both convoy
    spawns). {counts: {state: n}, points: [{where, i, lat, lon, state, dist_m, snap}] for
    the points not "on" a road, n}."""
    start = entry.get("dcs_start") or entry.get("start")
    end = entry.get("dcs_end") or entry.get("end")
    via = entry.get("dcs_via") if entry.get("dcs_via") is not None else entry.get("via", [])
    groups = [("start", [start] if start else []), ("via", via), ("end", [end] if end else []),
              ("spawn_from", entry.get("spawn_from") or []), ("spawn_to", entry.get("spawn_to") or [])]
    counts: dict[str, int] = {}
    pts = []
    n = 0
    for where, plist in groups:
        for i, p in enumerate(plist):
            r = lc.road_point(float(p[0]), float(p[1]), near_m=near_m)
            counts[r["state"]] = counts.get(r["state"], 0) + 1
            n += 1
            if r["state"] != "on":
                pts.append({"where": where, "i": i, "lat": round(float(p[0]), 5), "lon": round(float(p[1]), 5),
                            "state": r["state"], "dist_m": None if r["dist_m"] is None else round(r["dist_m"]),
                            "snap": r["snap"]})
    return {"counts": counts, "points": pts, "n": n}


def summary_line(chk: dict[str, Any]) -> str:
    c = chk["counts"]
    return (f"{c.get('on', 0)}/{chk['n']} on chart roads, {c.get('near', 0)} near (<{NEAR_ROAD_M:.0f} m), "
            f"{c.get('off', 0)} off, {c.get('town', 0)} in towns, {c.get('hidden', 0)} under overprint"
            + (f", {c['nochart']} uncharted" if c.get("nochart") else ""))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("at", "png", "road"):
        s = sub.add_parser(name)
        s.add_argument("theater")
        s.add_argument("lat", type=float)
        s.add_argument("lon", type=float)
        s.add_argument("--half", type=float, default=150 if name == "at" else 2000)
        s.add_argument("--within", type=float, default=150)
        s.add_argument("--png", type=Path)
        s.add_argument("--scale", type=int, default=1)
    a = p.parse_args()
    lc = LandClass(a.theater)
    if a.cmd == "at":
        r = lc.at(a.lat, a.lon, a.half)
        print(f"{a.lat:.5f}, {a.lon:.5f} +-{a.half:.0f} m at {r['mpp']} m/px: "
              + ", ".join(f"{k} {v:.0%}" for k, v in sorted(r["share"].items(), key=lambda kv: -kv[1]))
              + ("  BLOCKED by " + "/".join(r["blockers"]) if r["blocked"] else "  clear"))
        return
    if a.cmd == "road":
        r = lc.road(a.lat, a.lon, a.within)
        print(f"nearest chart road: {r['dist_m']:.0f} m at [{r['lat']:.5f}, {r['lon']:.5f}]"
              if r["dist_m"] is not None else f"no chart road within {a.within:.0f} m ({r['mpp']} m/px)")
        return
    import numpy as np
    from PIL import Image

    if not a.png:
        p.error("--png OUT.png")
    rgba, mpp = lc.charts.patch(a.lat, a.lon, a.half, lc.level_at(a.lat, a.lon))
    if rgba is None:
        sys.exit("no chart there")
    cls, _, _ = lc.grid(a.lat, a.lon, a.half, mpp)
    pal = np.zeros((7, 3), np.uint8)
    for c, col in PALETTE.items():
        pal[c] = col
    img = np.concatenate([rgba[..., :3], pal[cls]], axis=1)
    im = Image.fromarray(img)
    if a.scale > 1:
        im = im.resize((im.width * a.scale, im.height * a.scale), Image.Resampling.NEAREST)
    im.save(a.png)
    cnt = np.bincount(cls.ravel(), minlength=7)
    print(f"Wrote {a.png} ({mpp} m/px): " + ", ".join(f"{NAMES[c]} {cnt[c] / cls.size:.0%}" for c in range(7) if cnt[c]))


if __name__ == "__main__":
    main()
