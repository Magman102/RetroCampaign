"""DCS map data WITHOUT a DCS install: the terrain-geodata export (land cover, heights, the
F10 map's roads/rail/rivers/power lines/borders/town outlines, place names) of 10 DCS maps,
made from the DCS terrain files by github.com/dharmab/dcs-docs (tools/terrain-geodata, MIT
licence, (c) 2026 Dharma Bellamkonda). The fallback for checks on a computer without DCS
(the cloud), after the DCS install's own files (dcs_surface, rn4, dcs_charts) and before
Retribution's landmap alone.

    python geodata.py fetch [MAP ... | all]        download into campaigns/_tiles/geodata (pinned, checksummed)
    python geodata.py info MAP                     what the export has for a map
    python geodata.py at MAP LAT LON [--half 160]  land cover classes in a footprint
    python geodata.py road MAP LAT LON             nearest F10 map road
    python geodata.py height MAP LAT LON           ground height (1 km grid)
    python geodata.py place MAP NAME               named places matching NAME (regex)

Maps: Afghanistan, Caucasus, GermanyCW, Kola, MarianaIslands, Nevada, Normandy, Persian Gulf,
Sinai, Syria (not Falklands, Iraq, The Channel). Files are pinned to one commit of that repo
in data/geodata_manifest.json and checked by SHA-256; ~73 MB for all 10, cached on each
computer (campaigns/_tiles, never in git). A missing map is downloaded the first time a check
needs it (set GEODATA_AUTO_FETCH=0 to stop that).

What it is good for, and not (read before trusting a result):
  - Coordinates are DCS x/z already (file easting = DCS z, northing = DCS x).
  - Land cover is 100 m pixels: each pixel the class of the terrain mesh under its centre.
    "town" is the house-ground texture, so it OVERestimates built-up land (whole valleys of
    villages in Syria); small woods and single buildings are not seen. A footprint check here
    is coarse: good enough to keep objectives out of towns, lakes and big forests on a
    computer without DCS, not a substitute for dcs_surface (4 m) on the PC.
  - Roads are the F10 map's drawn roads: MAIN roads only, not DCS's road graph (rn4). A route
    point far from them may still be on a minor DCS road, so the road check only reports; it
    never moves points. Germany CW has 215 road lines and 30 town outlines; both Marianas maps
    have no roads at all.
  - Heights are a 1 km grid (point samples): fine for "high ground around", not for a slope.
  - Rebuild finer on the PC with the original tool (25 m land cover, 50 m heights):
    uv run terrain-geodata export --out <dir> --terrain Syria --landcover-resolution 25
    --elevation-resolution 50, then point GEODATA_DIR at <dir>.
"""

from __future__ import annotations

import argparse
import csv
import functools
import hashlib
import json
import math
import os
import re
import sqlite3
import sys
import urllib.request
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402

SKILL = Path(__file__).resolve().parent.parent
MANIFEST = SKILL / "data" / "geodata_manifest.json"
RAW = "https://raw.githubusercontent.com/dharmab/dcs-docs/{commit}/{path}/{map}/{file}"
FILES = ("terrain.json", "places.csv", "features.gpkg", "landcover.tif", "elevation.tif")

#: campaign theater key -> the export's folder name
FOLDER = {
    "afghanistan": "Afghanistan", "caucasus": "Caucasus", "germanycw": "GermanyCW", "kola": "Kola",
    "marianaislands": "MarianaIslands", "nevada": "Nevada", "normandy": "Normandy",
    "persian gulf": "PersianGulf", "sinai": "SinaiMap", "syria": "Syria",
}

# Same class codes as dcs_surface, so site_check/pad_site treat both alike.
NONE, OPEN, TOWN, FOREST, WATER, ROAD, RAIL = range(7)
NAMES = {NONE: "none", OPEN: "open", TOWN: "town", FOREST: "forest", WATER: "water", ROAD: "road", RAIL: "rail"}
BLOCKING = (TOWN, FOREST, WATER)
#: export land cover value -> class (0 nodata, 1 land, 2 field, 3 forest, 4 town, 5 beach,
#: 6 river, 7 lake, 8 sea, 9 runway)
LANDCOVER = [NONE, OPEN, OPEN, FOREST, TOWN, OPEN, WATER, WATER, WATER, ROAD]
#: A footprint may have this share of blocking cells and still pass (a 100 m pixel is far
#: coarser than a footprint edge, so one stray pixel corner should not fail it).
BLOCK_TOLERANCE = 0.02
ROAD_ON_M = 40.0     # F10 map roads are generalised drawings: a looser "on" than dcs_surface's 25 m
ROAD_NEAR_M = 150.0
GRID_M = 20.0        # the footprint raster: land cover pixels resampled (nearest) to 20 m cells


class GeodataError(RuntimeError):
    pass


def manifest() -> dict[str, Any]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def cache_root() -> Path:
    """Where the downloaded export lives on this computer: GEODATA_DIR (e.g. a finer export of
    your own, same layout), else campaigns/_tiles/geodata (never in git)."""
    if os.environ.get("GEODATA_DIR"):
        return Path(os.environ["GEODATA_DIR"])
    conv = _ret.CONVERTER
    repo = SKILL.parents[2]  # <repo>/.claude/skills/<skill>
    if not (conv.is_absolute() and conv.is_dir()) and (repo / "converter").is_dir():
        conv = repo  # a repo clone with no Retribution checkout (the cloud): cache inside it
    return conv / "campaigns" / "_tiles" / "geodata"


def folder(theater: str) -> Optional[str]:
    return FOLDER.get(_ret.theater_key(theater))


def map_dir(theater: str) -> Optional[Path]:
    f = folder(theater)
    return cache_root() / f if f else None


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(theater: str, quiet: bool = False) -> Path:
    """Downloads (or re-checks) one map's files; returns its folder. Raises GeodataError."""
    f = folder(theater)
    if f is None:
        raise GeodataError(f"the terrain-geodata export has no {theater} map")
    if os.environ.get("GEODATA_DIR"):  # an export of your own: used as it is
        d = Path(os.environ["GEODATA_DIR"]) / f
        if not (d / "landcover.tif").is_file():
            raise GeodataError(f"{d} has no landcover.tif")
        return d
    m = manifest()
    d = cache_root() / f
    d.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        want = m["maps"][f][name]
        p = d / name
        if p.is_file() and p.stat().st_size == want["size"] and _sha(p) == want["sha256"]:
            continue
        url = RAW.format(commit=m["commit"], path=m["path"], map=f, file=name)
        if not quiet:
            print(f"  {f}/{name} ({want['size'] / 1e6:.1f} MB) ...", flush=True)
        tmp = p.with_suffix(p.suffix + ".part")
        try:
            with urllib.request.urlopen(url, timeout=120) as r, open(tmp, "wb") as out:
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    out.write(chunk)
        except OSError as ex:
            tmp.unlink(missing_ok=True)
            raise GeodataError(f"download failed: {url}: {ex}") from ex
        if tmp.stat().st_size != want["size"] or _sha(tmp) != want["sha256"]:
            tmp.unlink(missing_ok=True)
            raise GeodataError(f"{f}/{name}: checksum mismatch, not used")
        tmp.replace(p)
    (d / "SOURCE.txt").write_text(
        f"{m['source']}\ncommit {m['commit']}, {m['path']}/{f}\n", encoding="utf-8")
    return d


# --------------------------------------------------------------------------- readers

def _read_tif(path: Path):
    """(array, x_top (DCS x of the top edge), z_left, pixel size, nodata) of a single-band
    GeoTIFF as terrain-geodata writes it (north-up, square pixels, first page = full size)."""
    import numpy as np
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    with Image.open(path) as im:
        im.seek(0)
        scale = im.tag_v2.get(33550)  # ModelPixelScale
        tie = im.tag_v2.get(33922)    # ModelTiepoint: (i, j, k, E, N, h)
        nod = im.tag_v2.get(42113)    # GDAL_NODATA
        if not scale or not tie:
            raise GeodataError(f"{path.name}: no georeferencing tags")
        if im.mode == "P":
            im = im.copy()
            arr = np.asarray(im, dtype=np.uint8)
        else:
            arr = np.asarray(im)
    px = float(scale[0])
    z_left = float(tie[3]) - float(tie[0]) * px
    x_top = float(tie[4]) + float(tie[1]) * px
    nodata = None
    if nod not in (None, ""):
        try:
            nodata = float(str(nod).strip("\x00 "))
        except ValueError:
            nodata = None
    return arr, x_top, z_left, px, nodata


def _gpkg_wkb(blob: bytes) -> bytes:
    """The WKB inside a GeoPackage geometry blob (strips the GP header and envelope)."""
    if blob[:2] != b"GP":
        raise GeodataError("not a GeoPackage geometry")
    flags = blob[3]
    env = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}.get((flags >> 1) & 0x07, 0)
    return blob[8 + env:]


class GeoData:
    """One map's export. Opening is cheap; each part loads on first use and stays loaded."""

    def __init__(self, theater: str, auto_fetch: Optional[bool] = None):
        self.theater_key = _ret.theater_key(theater)
        self.folder = folder(theater)
        if self.folder is None:
            raise GeodataError(f"the terrain-geodata export has no {theater} map")
        d = map_dir(theater)
        if auto_fetch is None:
            auto_fetch = os.environ.get("GEODATA_AUTO_FETCH", "1") != "0"
        if not (d and all((d / n).is_file() for n in FILES)):
            if not auto_fetch:
                raise GeodataError(f"no terrain-geodata files for {theater} (geodata.py fetch {theater})")
            d = fetch(theater, quiet=True)
        self.dir = d
        self.info = json.loads((d / "terrain.json").read_text(encoding="utf-8"))

    # ---- land cover
    @functools.cached_property
    def _lc(self):
        import numpy as np

        arr, x_top, z_left, px, _ = _read_tif(self.dir / "landcover.tif")
        lut = np.array(LANDCOVER + [NONE] * (256 - len(LANDCOVER)), np.uint8)
        return lut[arr], x_top, z_left, px

    @property
    def landcover_m(self) -> float:
        return self._lc[3]

    def classes(self, xs, zs):
        """Class code (NONE...RAIL) at DCS x/z arrays (nearest land cover pixel)."""
        import numpy as np

        cls, x_top, z_left, px = self._lc
        r = np.floor((x_top - np.asarray(xs, float)) / px).astype(np.int64)
        c = np.floor((np.asarray(zs, float) - z_left) / px).astype(np.int64)
        h, w = cls.shape
        inside = (r >= 0) & (r < h) & (c >= 0) & (c < w)
        out = np.full(r.shape, NONE, np.uint8)
        out[inside] = cls[r[inside], c[inside]]
        return out

    # ---- heights
    @functools.cached_property
    def _el(self):
        return _read_tif(self.dir / "elevation.tif")

    def height_at(self, x: float, z: float, r: float = 0.0) -> Optional[float]:
        """Ground height (m) at DCS x/z from the 1 km grid (bilinear), None at sea or off the
        map. r is accepted for dcs_surface.Surface.height_at compatibility and ignored."""
        arr, x_top, z_left, px, nodata = self._el
        fr = (x_top - x) / px - 0.5
        fc = (z - z_left) / px - 0.5
        r0, c0 = int(math.floor(fr)), int(math.floor(fc))
        h, w = arr.shape
        vals, wts = [], []
        for dr in (0, 1):
            for dc in (0, 1):
                rr, cc = r0 + dr, c0 + dc
                if 0 <= rr < h and 0 <= cc < w:
                    v = float(arr[rr, cc])
                    if nodata is not None and v == nodata:
                        continue
                    wt = (1 - abs(fr - rr)) * (1 - abs(fc - cc))
                    if wt > 0:
                        vals.append(v)
                        wts.append(wt)
        if not wts:
            return None
        return sum(v * w_ for v, w_ in zip(vals, wts)) / sum(wts)

    # ---- vector layers
    @functools.lru_cache(maxsize=None)
    def layer(self, name: str) -> list:
        """Shapely geometries of a features.gpkg layer (roads, railways, rivers, power_lines,
        borders, urban_areas, places), in DCS (z, x) = (easting, northing)."""
        import shapely

        con = sqlite3.connect(f"file:{self.dir / 'features.gpkg'}?mode=ro", uri=True)
        try:
            known = {r[0] for r in con.execute("SELECT table_name FROM gpkg_geometry_columns")}
            if name not in known:
                return []
            rows = con.execute(f'SELECT geom FROM "{name}"').fetchall()
        finally:
            con.close()
        return [shapely.from_wkb(_gpkg_wkb(r[0])) for r in rows if r[0]]

    @functools.lru_cache(maxsize=None)
    def _tree(self, name: str):
        import shapely

        geoms = self.layer(name)
        return (shapely.STRtree(geoms), geoms) if geoms else (None, [])

    def nearest(self, x: float, z: float, within_m: float = ROAD_NEAR_M, layer: str = "roads") -> Optional[dict]:
        """{"dist", "x", "z"} of the nearest point on a line layer (default the F10 map's
        roads) within within_m, or None. Same shape as rn4.RoadNet.nearest."""
        import shapely

        tree, geoms = self._tree(layer)
        if tree is None:
            return None
        p = shapely.Point(z, x)
        i, d = tree.query_nearest(p, max_distance=within_m, return_distance=True)
        if len(i) == 0:
            return None
        g = geoms[int(i[0])]
        q = g.interpolate(g.project(p))
        return {"dist": float(d[0]), "x": float(q.y), "z": float(q.x)}

    def has_roads(self) -> bool:
        return bool(self.layer("roads"))

    # ---- offline road routing (roads.py fallback when OSRM/Valhalla cannot be reached)
    #: vertices this close are one node; line ends this close to any vertex join it
    JOIN_M = 25.0
    END_JOIN_M = 80.0
    #: a dead end with nothing within END_JOIN_M joins the nearest vertex this close
    GAP_JOIN_M = 1500.0

    @functools.cached_property
    def _road_graph(self):
        """Graph of the F10 map's main roads: (node coords [(x, z)], adjacency {i: [(j, m)]},
        KD lookup). Vertices are merged on a JOIN_M grid; dead ends within END_JOIN_M of
        another road's vertex are joined to it (the export splits roads at tile edges and
        leaves junctions a few metres apart)."""
        import numpy as np
        import shapely

        index: dict[tuple[int, int], int] = {}
        coords: list[tuple[float, float]] = []
        adj: dict[int, list[tuple[int, float]]] = {}
        ends: list[int] = []

        def node(x: float, z: float) -> int:
            k = (int(round(x / self.JOIN_M)), int(round(z / self.JOIN_M)))
            i = index.get(k)
            if i is None:
                i = index[k] = len(coords)
                coords.append((x, z))
            return i

        def link(i: int, j: int) -> None:
            if i == j:
                return
            (x1, z1), (x2, z2) = coords[i], coords[j]
            d = math.hypot(x1 - x2, z1 - z2)
            adj.setdefault(i, []).append((j, d))
            adj.setdefault(j, []).append((i, d))

        for g in self.layer("roads"):
            parts = getattr(g, "geoms", [g])
            for line in parts:
                pts = list(line.coords)
                if len(pts) < 2:
                    continue
                ids = [node(p[1], p[0]) for p in pts]  # layer is (z, x)
                for a, b in zip(ids, ids[1:]):
                    link(a, b)
                ends += [ids[0], ids[-1]]
        pts = shapely.points(np.array(coords))
        tree = shapely.STRtree(pts)
        for e in set(ends):
            if len(adj.get(e, [])) != 1:
                continue
            near = [int(j) for j in tree.query(pts[e], predicate="dwithin", distance=self.END_JOIN_M)]
            near = [j for j in near if j != e and j not in {k for k, _ in adj[e]}]
            for j in near:
                link(e, j)
            if not near:  # a road the export cut short: join it to the nearest other road
                far = [int(j) for j in tree.query(pts[e], predicate="dwithin", distance=self.GAP_JOIN_M)]
                far = [j for j in far if j != e and j not in {k for k, _ in adj[e]}]
                if far:
                    x0, z0 = coords[e]
                    j = min(far, key=lambda j: math.hypot(coords[j][0] - x0, coords[j][1] - z0))
                    # only toward another road, not back along its own line
                    if math.hypot(coords[j][0] - x0, coords[j][1] - z0) > self.END_JOIN_M:
                        link(e, j)
        return coords, adj, tree

    def route(self, a: tuple[float, float], b: tuple[float, float], snap_m: float = 8000.0):
        """Shortest drive over the F10 map's main roads from lat/lon a to b:
        ([(lat, lon)...], km) or None when either end is more than snap_m from a road or no
        road joins them. The line starts and ends at a and b (straight to the road)."""
        import heapq

        coords, adj, tree = self._road_graph
        ax, az = self.to_xz(*a)
        bx, bz = self.to_xz(*b)
        import shapely

        def nearest(x: float, z: float):
            i, d = tree.query_nearest(shapely.Point(x, z), max_distance=snap_m, return_distance=True)
            return (int(i[0]), float(d[0])) if len(i) else (None, None)

        s, da = nearest(ax, az)
        t, db = nearest(bx, bz)
        if s is None or t is None:
            return None
        dist = {s: 0.0}
        prev: dict[int, int] = {}
        heap = [(math.hypot(coords[s][0] - bx, coords[s][1] - bz), 0.0, s)]
        while heap:
            _, d, u = heapq.heappop(heap)
            if u == t:
                break
            if d > dist.get(u, float("inf")):
                continue
            for v, w in adj.get(u, []):
                nd = d + w
                if nd < dist.get(v, float("inf")):
                    dist[v] = nd
                    prev[v] = u
                    h = math.hypot(coords[v][0] - bx, coords[v][1] - bz)
                    heapq.heappush(heap, (nd + h, nd, v))
        if t not in dist:
            return None
        path = [t]
        while path[-1] != s:
            path.append(prev[path[-1]])
        path.reverse()
        line = [a] + [self.to_ll(*coords[i]) for i in path] + [b]
        return line, (dist[t] + da + db) / 1000.0

    @functools.cached_property
    def _proj(self):
        from pyproj import Transformer

        crs = self.info["crs"]["proj4"]
        return (Transformer.from_crs("EPSG:4326", crs, always_xy=True),
                Transformer.from_crs(crs, "EPSG:4326", always_xy=True))

    def to_xz(self, lat: float, lon: float) -> tuple[float, float]:
        """DCS x, z of a lat/lon, by the map's own projection (fitted to 0.1 m by the export)."""
        e, n = self._proj[0].transform(lon, lat)
        return n, e

    def to_ll(self, x: float, z: float) -> tuple[float, float]:
        lon, lat = self._proj[1].transform(z, x)
        return lat, lon

    @functools.cached_property
    def places(self) -> list[dict]:
        with open(self.dir / "places.csv", encoding="utf-8") as fh:
            return [{"name": r["name"], "lat": float(r["latitude"]), "lon": float(r["longitude"]),
                     "x": float(r["x"]), "z": float(r["z"])} for r in csv.DictReader(fh)]


class GeoArea:
    """A footprint checker over one area, with the same interface as dcs_surface.SurfaceArea
    (known_share, square, blockers_in, classes_at, road_dist), from the 100 m land cover
    resampled to GRID_M cells."""

    def __init__(self, gd: GeoData, x: float, z: float, half_m: float, grid_m: float = GRID_M):
        import numpy as np

        self.gd, self.x0, self.z0, self.mpp = gd, x, z, grid_m
        self.k = int(math.ceil(half_m / grid_m))
        idx = np.arange(-self.k, self.k + 1)
        rr, cc = np.meshgrid(idx, idx, indexing="ij")
        xs, zs = x - rr * grid_m, z + cc * grid_m  # rows run north -> south, columns west -> east
        self.cls = gd.classes(xs, zs)
        self.known_share = float((self.cls != NONE).mean())

        def sat(m):
            t = np.zeros((m.shape[0] + 1, m.shape[1] + 1), np.int64)
            t[1:, 1:] = m.astype(np.int64).cumsum(0).cumsum(1)
            return t

        self._sat = {"block": sat(np.isin(self.cls, BLOCKING)), "open": sat((self.cls == OPEN) | (self.cls == ROAD)),
                     "known": sat(self.cls != NONE)}
        self._each = {c: sat(self.cls == c) for c in BLOCKING}

    def _box(self, x, z, half_m):
        r = int(round(self.k - (x - self.x0) / self.mpp))
        c = int(round(self.k + (z - self.z0) / self.mpp))
        k = int(math.ceil(half_m / self.mpp))
        h, w = self.cls.shape
        return max(0, r - k), min(h, r + k + 1), max(0, c - k), min(w, c + k + 1)

    @staticmethod
    def _cnt(s, r0, r1, c0, c1) -> int:
        return int(s[r1, c1] - s[r0, c1] - s[r1, c0] + s[r0, c0])

    def square(self, x: float, z: float, half_m: float) -> dict[str, Any]:
        r0, r1, c0, c1 = self._box(x, z, half_m)
        if r0 >= r1 or c0 >= c1:
            return {"n": 0, "block": 0, "open": 0, "charted": False}
        known = self._cnt(self._sat["known"], r0, r1, c0, c1)
        return {"n": known, "block": self._cnt(self._sat["block"], r0, r1, c0, c1),
                "open": self._cnt(self._sat["open"], r0, r1, c0, c1), "charted": known > 0.5 * (r1 - r0) * (c1 - c0)}

    def blockers_in(self, x: float, z: float, half_m: float) -> list[str]:
        r0, r1, c0, c1 = self._box(x, z, half_m)
        return [NAMES[c] for c in BLOCKING if self._cnt(self._each[c], r0, r1, c0, c1) > 0]

    def classes_at(self, xs, zs):
        return self.gd.classes(xs, zs)

    def road_dist(self, x: float, z: float, within_m: float) -> Optional[float]:
        hit = self.gd.nearest(x, z, within_m)
        return hit["dist"] if hit else float("inf")


_OPEN: dict[str, Optional[GeoData]] = {}
_WHY: dict[str, str] = {}


def for_theater(theater: str) -> Optional[GeoData]:
    """The map's export, or None (map not in the export, no download possible...); the reason
    is in why(theater)."""
    key = _ret.theater_key(theater)
    if key not in _OPEN:
        try:
            _OPEN[key] = GeoData(key)
        except (Exception, SystemExit) as ex:  # noqa: BLE001 - a fallback must never stop a build
            _OPEN[key], _WHY[key] = None, str(ex)
    return _OPEN[key]


def why(theater: str) -> str:
    return _WHY.get(_ret.theater_key(theater), "")


def source_name(gd: GeoData) -> str:
    return f"DCS map export {gd.landcover_m:g} m (terrain-geodata; no DCS install)"


# --------------------------------------------------------------------------- road check

def check_route_points(gd: GeoData, entry: dict[str, Any], terrain=None) -> dict[str, Any]:
    """Road check of one <id>.roads.json route against the F10 map's roads: on / near / off.
    Same result shape as rn4/dcs_surface check_route_points (terrain is not needed: the
    export carries its own projection). Reports only."""
    import dcs_surface

    counts: dict[str, int] = {}
    pts = []
    for where, i, la, lo in dcs_surface.route_points(entry):
        x, z = gd.to_xz(la, lo)
        hit = gd.nearest(x, z, ROAD_NEAR_M)
        d = hit["dist"] if hit else float("inf")
        state = "on" if d <= ROAD_ON_M else "near" if d <= ROAD_NEAR_M else "off"
        counts[state] = counts.get(state, 0) + 1
        if state != "on":
            pts.append({"where": where, "i": i, "lat": round(la, 5), "lon": round(lo, 5), "state": state,
                        "dist_m": None if d == float("inf") else round(d)})
    return {"counts": counts, "points": pts, "n": sum(counts.values())}


def summary_line(chk: dict[str, Any]) -> str:
    c = chk["counts"]
    return (f"{c.get('on', 0)}/{chk['n']} on F10 map roads (<{ROAD_ON_M:.0f} m), {c.get('near', 0)} near "
            f"(<{ROAD_NEAR_M:.0f} m), {c.get('off', 0)} off (main roads only: off may still be a minor DCS road)")


# --------------------------------------------------------------------------- CLI

def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("fetch")
    s.add_argument("maps", nargs="*", default=["all"])
    s = sub.add_parser("info")
    s.add_argument("theater")
    for name in ("at", "road", "height"):
        s = sub.add_parser(name)
        s.add_argument("theater")
        s.add_argument("lat", type=float)
        s.add_argument("lon", type=float)
        if name == "at":
            s.add_argument("--half", type=float, default=160)
    s = sub.add_parser("place")
    s.add_argument("theater")
    s.add_argument("name")
    a = p.parse_args()

    if a.cmd == "fetch":
        keys = list(FOLDER) if a.maps in (["all"], []) else [_ret.theater_key(m) for m in a.maps]
        for k in keys:
            print(f"{_ret.THEATER_YAML_NAME[k]}:")
            try:
                print(f"  ok: {fetch(k)}")
            except GeodataError as ex:
                print(f"  FAILED: {ex}")
        return
    gd = for_theater(a.theater)
    if gd is None:
        sys.exit(f"no terrain-geodata for {a.theater}: {why(a.theater)}")
    if a.cmd == "info":
        print(f"{gd.folder}: {gd.dir}")
        print(f"  land cover {gd.landcover_m:g} m/px, heights {gd._el[3]:g} m/px")
        for name, n in ((gd.info.get("features") or {}).get("layers") or {}).items():
            print(f"  {name:12} {n}")
        return
    if a.cmd == "place":
        rx = re.compile(a.name, re.I)
        for pl in gd.places:
            if rx.search(pl["name"]):
                print(f"{pl['lat']:.5f} {pl['lon']:.5f}  {pl['name']}")
        return
    x, z = gd.to_xz(a.lat, a.lon)
    if a.cmd == "height":
        h = gd.height_at(x, z)
        print("sea / off the map" if h is None else f"{h:.0f} m (1 km grid)")
    elif a.cmd == "road":
        hit = gd.nearest(x, z, 5000)
        if hit is None:
            print("no F10 map road within 5 km")
        else:
            la, lo = gd.to_ll(hit["x"], hit["z"])
            print(f"{hit['dist']:.0f} m to the nearest F10 map road, at [{la:.5f}, {lo:.5f}]")
    else:
        ga = GeoArea(gd, x, z, a.half + 40)
        sq = ga.square(x, z, a.half)
        b = ga.blockers_in(x, z, a.half)
        print(f"{sq['n']} cells of {GRID_M:g} m (from {gd.landcover_m:g} m land cover): open {sq['open']}, "
              f"blocking {sq['block']} ({'/'.join(b) or 'none'}) -> "
              f"{'CLEAR' if not sq['n'] or sq['block'] <= BLOCK_TOLERANCE * sq['n'] else 'NOT clear'}")


if __name__ == "__main__":
    main()
