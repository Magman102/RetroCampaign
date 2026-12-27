"""The DCS map's own charts (the F10 "Map" raster charts) as a georeferenced XYZ tile set,
so overlay.py can show them next to satellite / OpenStreetMap: what is drawn there is what
DCS has (its roads, towns, airfields, the printed SAM/radar symbols), not today's world.

    python dcs_charts.py index THEATER
    python dcs_charts.py build THEATER [--spec SPEC.yaml | --bbox S W N E] [--max-zoom 12]
    python dcs_charts.py tile THEATER LAT LON [--zoom 12] --png OUT.png   (one tile, to look at)

Where the charts are: D:\\DCS World\\Mods\\terrains\\<Map>\\RasterCharts\\ - either one
rasterCharts.zip (Sinai, Syria...) or one zip per tile set in scale folders (Caucasus:
0.25M\\16m_AA00.zip ...). Tiles are 1024 px DDS (DXT); Pillow reads them.

How they are georeferenced: rasterCharts.sup5 lists every tile ("16m_AA00_x0_z0.tif") as a
quad mesh (4 corners, texture coords 0..1, no warp) with an identity 4x4 transform and its
bounding box in DCS world metres [x_min, y, z_min, x_max, y, z_max] (x = north, z = east;
a 16 m/px tile spans 16384 m). The transform + box come BEFORE the tile's name (the first
tile's is in the file header): pairing a name with the record after it shifts every tile
one tile width east and scrambles sheet edges. Image rows run north (x_max) to south,
columns west to east. DCS x/z go to lat/lon through pydcs's projection for that map.
Checked: every airfield on Caucasus (16/32 m/px) and Sinai (32/64 m/px) sits on its
printed symbol. The small-scale sheets (128/256 m/px) are cruder charts (3-15 km off on
Sinai), so tiles are drawn from the finest chart available.

Speed: lat/lon <-> DCS x/z come from pydcs's projection parameters (projection(),
LiteTerrain), not an instantiated terrain (GermanyCW's took ~1 min per run); the index and
zip directories open in < 1 s, a 1024 px DXT tile decodes in ~0.1 s and is cached, so a
`tile` render takes ~1 s and point/footprint queries (dcs_landclass.py) are milliseconds.
A `build` of the whole map at zoom 9-10 is thousands of tiles: keep --full-zoom at 8 and
let the spec box take the higher zooms.

What the charts show (and what they cannot) for placement and road checks: dcs_landclass.py.

Output (build):<converter>\\campaigns\\_charts\\<Map>\\{z}\\{x}\\{y}.png - standard XYZ
(Web Mercator) tiles, found automatically by overlay.py as the "DCS charts" layer when the
campaigns folder is served (python -m http.server --directory campaigns). Zoom 6-10 cover
the whole map; higher zooms only the spec's area (+60 km) or --bbox, to keep it small.
"""

from __future__ import annotations

import argparse
import functools
import io
import json
import math
import re
import struct
import sys
import zipfile
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402

DCS_FOLDER = {  # theater key -> folder in DCS World\Mods\terrains
    "afghanistan": "Afghanistan", "caucasus": "Caucasus", "falklands": "Falklands",
    "germanycw": "GermanyColdWar", "iraq": "Iraq", "kola": "Kola", "marianaislands": "MarianaIslands",
    "nevada": "Nevada", "normandy": "Normandy", "persian gulf": "PersianGulf", "sinai": "Sinai",
    "syria": "Syria", "the channel": "TheChannel",
}
IDENTITY12 = struct.pack("<12f", 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0)
TILE = 256


def dcs_root() -> Path:
    import os

    for c in (os.environ.get("DCS_PATH"), r"D:\DCS World", r"C:\Program Files\Eagle Dynamics\DCS World",
              r"C:\Program Files\Eagle Dynamics\DCS World OpenBeta"):
        if c and Path(c, "Mods", "terrains").is_dir():
            return Path(c)
    sys.exit("DCS World not found (set DCS_PATH)")


def chart_dir(theater: str) -> Path:
    key = _ret.theater_key(theater)
    d = dcs_root() / "Mods" / "terrains" / DCS_FOLDER[key] / "RasterCharts"
    if not d.is_dir():
        sys.exit(f"{d} not found: is the {theater} map installed?")
    return d


def out_root(theater: str) -> Path:
    return _ret.CONVERTER / "campaigns" / "_charts" / DCS_FOLDER[_ret.theater_key(theater)]


def parse_sup5(path: Path) -> list[dict]:
    """[{name, x0, z0, x1, z1, mpp}] for every tile record in rasterCharts.sup5."""
    data = path.read_bytes()
    out = []
    # Each tile's transform + bounding box comes BEFORE its texture name (the first tile's
    # sits in the file header). Taking the one after the name shifts every tile by one
    # tile width (and across set boundaries by whole sheets).
    prev_end = 0
    for m in re.finditer(rb"[0-9A-Za-z_\-]+\.tif(?![a-z.])", data):
        k = data.rfind(IDENTITY12, prev_end, m.start())
        prev_end = m.end()
        if k < 0:
            continue
        fl = struct.unpack_from("<22f", data, k)
        x0, _, z0, x1, _, z1 = fl[16:22]
        if not (x1 > x0 and z1 > z0 and x1 - x0 < 5e6):
            continue
        name = m.group().decode()
        out.append({"name": name, "x0": x0, "z0": z0, "x1": x1, "z1": z1,
                    "mpp": round((x1 - x0) / 1024, 3)})
    return out


def zip_members(d: Path) -> dict[str, tuple[Path, str]]:
    """lower-case tile name ("16m_aa00_x0_z0.tif") -> (zip, member)."""
    out = {}
    for z in sorted(d.rglob("*.zip")):
        try:
            names = zipfile.ZipFile(z).namelist()
        except zipfile.BadZipFile:
            continue
        for n in names:
            low = n.lower()
            if low.endswith(".dds"):
                out[Path(low).name[:-4]] = (z, n)
    return out


def projection(theater: str):
    """(ll_to_xz, xz_to_ll) pyproj transformers of a map, built from pydcs's projection
    parameters WITHOUT instantiating the terrain (GermanyCW's terrain load takes ~1 min;
    this takes ~0.5 s). Same transform as terrain._ll_to_point_transformer."""
    import importlib

    from pyproj import CRS, Transformer

    try:
        mod = importlib.import_module(f"dcs.terrain.{_ret.THEATERS[_ret.theater_key(theater)].lower()}.projection")
    except ImportError:
        # A pydcs without this map's module (the PyPI release has no germanycoldwar): use the
        # projection the terrain-geodata export fitted to the same map, when geodata.py has it.
        import geodata

        gd = geodata.for_theater(theater)
        if gd is None:
            raise
        return _GeoProj(gd.to_xz), _GeoProj(gd.to_ll)
    crs = mod.PARAMETERS.to_crs()
    return Transformer.from_crs(CRS("WGS84"), crs), Transformer.from_crs(crs, CRS("WGS84"))


class _GeoProj:
    """transform(a, b) wrapper, the shape dcs.mapping.Point uses: (lat, lon) -> (x, z) or back."""

    def __init__(self, fn):
        self.fn = fn

    def transform(self, a, b):
        return self.fn(a, b)


class LiteTerrain:
    """Stand-in for a pydcs terrain where only lat/lon <-> DCS x/z is needed
    (dcs.mapping.Point.latlng / from_latlng): ~0.5 s instead of a full terrain load.
    No airports, no heights."""

    def __init__(self, theater: str):
        self.theater_key = _ret.theater_key(theater)
        self._ll_to_point_transformer, self._point_to_ll_transformer = projection(theater)


class Charts:
    """The raster charts of one map. Opening it reads only the small .sup5 index and the
    zip directories (well under a second); a tile is decoded (~0.1 s, 1024 px DXT) the
    first time a query touches it and kept in an LRU cache. The pydcs terrain is NOT
    loaded unless `.terrain` is used (lat/lon <-> DCS x/z come from the map's projection
    parameters directly); pass `terrain=` when the caller already has one."""

    def __init__(self, theater: str, terrain=None):
        self.theater = theater
        d = chart_dir(theater)
        self.tiles = parse_sup5(d / "rasterCharts.sup5")
        files = zip_members(d)
        for t in self.tiles:
            t["file"] = files.get(t["name"].lower())
        missing = [t["name"] for t in self.tiles if not t["file"]]
        self.tiles = [t for t in self.tiles if t["file"]]
        self.missing = missing
        self.levels = sorted({t["mpp"] for t in self.tiles})
        self._by_name = {t["name"]: t for t in self.tiles}
        self._zips: dict[Path, zipfile.ZipFile] = {}
        self._terrain = terrain
        self._ll2xz, self._xz2ll = projection(theater)

    @property
    def terrain(self):
        if self._terrain is None:
            self._terrain = _ret.load_terrain(self.theater)
        return self._terrain

    def by_level(self, mpp: float) -> list[dict]:
        return [t for t in self.tiles if t["mpp"] == mpp]

    @functools.lru_cache(maxsize=48)
    def image(self, name: str, shrink: int = 1):
        """Tile image as RGBA array, box-filtered down by `shrink` (1, 2, 4, 8)."""
        import numpy as np
        from PIL import Image

        t = self._by_name[name]
        zpath, member = t["file"]
        z = self._zips.setdefault(zpath, zipfile.ZipFile(zpath))
        img = Image.open(io.BytesIO(z.read(member))).convert("RGBA")
        if shrink > 1:
            img = img.resize((img.width // shrink, img.height // shrink), Image.Resampling.BOX)
        return np.asarray(img)

    def ll_to_xz(self, lat, lon):
        x, z = self._ll2xz.transform(lat, lon)
        return x, z

    def xz_to_ll(self, x, z):
        lat, lon = self._xz2ll.transform(x, z)
        return lat, lon

    def tiles_at(self, x: float, z: float) -> list[dict]:
        """Tiles covering DCS point (x, z), finest first."""
        return sorted((t for t in self.tiles if t["x0"] <= x < t["x1"] and t["z0"] <= z < t["z1"]),
                      key=lambda t: t["mpp"])

    def finest_level(self, x: float, z: float, max_mpp: float = 64.0) -> Optional[float]:
        """The finest chart scale (m/px) covering (x, z), if it is at most max_mpp."""
        ts = self.tiles_at(x, z)
        return ts[0]["mpp"] if ts and ts[0]["mpp"] <= max_mpp else None

    def sample_xz(self, x, z, mpp: float, fn=None):
        """Native chart pixels of level `mpp` at DCS points (numpy arrays x, z of any equal
        shape): an array of shape x.shape + pixel shape (RGBA, or whatever fn(image) returns
        per tile, e.g. a class raster), zeros where no tile of that level covers a point.
        Only the tiles under the points are decoded. Nearest-pixel lookup, no resampling."""
        import numpy as np

        x = np.asarray(x, float)
        z = np.asarray(z, float)
        out = None
        xmin, xmax, zmin, zmax = x.min(), x.max(), z.min(), z.max()
        for t in self.by_level(mpp):
            if t["x1"] < xmin or t["x0"] > xmax or t["z1"] < zmin or t["z0"] > zmax:
                continue
            inside = (x >= t["x0"]) & (x < t["x1"]) & (z >= t["z0"]) & (z < t["z1"])
            if not inside.any():
                continue
            img = fn(t["name"]) if fn else self.image(t["name"])
            if out is None:
                out = np.zeros(x.shape + img.shape[2:], img.dtype)
            h, w = img.shape[:2]
            col = ((z[inside] - t["z0"]) / (t["z1"] - t["z0"]) * w).astype(int).clip(0, w - 1)
            row = ((t["x1"] - x[inside]) / (t["x1"] - t["x0"]) * h).astype(int).clip(0, h - 1)
            out[inside] = img[row, col]
        if out is None:
            out = np.zeros(x.shape + ((4,) if fn is None else ()), np.uint8)
        return out

    def patch_grid(self, lat: float, lon: float, half_m: float, mpp: float):
        """DCS x/z grids of a square of native pixels (rows north to south, columns west to
        east in DCS grid directions) centred on lat/lon, half_m out each way."""
        import numpy as np

        xc, zc = self.ll_to_xz(lat, lon)
        n = int(math.ceil(half_m / mpp))
        off = np.arange(-n, n + 1) * mpp
        zz, xx = np.meshgrid(zc + off, xc - off)
        return xx, zz

    def patch(self, lat: float, lon: float, half_m: float, mpp: Optional[float] = None):
        """(RGBA array, mpp) of the chart around lat/lon at the finest level there (or mpp)."""
        xc, zc = self.ll_to_xz(lat, lon)
        mpp = mpp or self.finest_level(xc, zc, 1e9)
        if mpp is None:
            return None, None
        xx, zz = self.patch_grid(lat, lon, half_m, mpp)
        return self.sample_xz(xx, zz, mpp), mpp

    def extent_ll(self) -> tuple[float, float, float, float]:
        """(south, west, north, east) covered by the coarsest level."""
        coarse = self.by_level(self.levels[-1])
        tf = self._xz2ll
        lats, lons = [], []
        for t in coarse:
            for x in (t["x0"], t["x1"]):
                for z in (t["z0"], t["z1"]):
                    la, lo = tf.transform(x, z)
                    lats.append(la)
                    lons.append(lo)
        return min(lats), min(lons), max(lats), max(lons)

    def render(self, zoom: int, tx: int, ty: int):
        """One 256 px Web Mercator tile as an RGBA numpy array (None if nothing there)."""
        import numpy as np

        n = 2 ** zoom
        px = (np.arange(TILE) + 0.5) / TILE
        xs = (tx + px) / n * 360.0 - 180.0
        yv = ty + px
        lats = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * yv / n))))
        lon_g, lat_g = np.meshgrid(xs, lats)
        x, z = self.ll_to_xz(lat_g, lon_g)
        # ground metres per output pixel at this latitude
        mpp_out = 40075016.686 * math.cos(math.radians(float(lats.mean()))) / (n * TILE)
        # Prefer fine charts, scaled down: the large-scale sheets are drawn accurately
        # (16/32/64 m/px land on the airfields), the small-scale ones (128/256 m/px) are
        # cruder (3-15 km off on Sinai). So: every level at or below the output
        # resolution within 8x downsampling, FINEST first; then the rest, finest first.
        near = sorted(m for m in self.levels if m * 8 >= mpp_out)
        order = near + sorted(m for m in self.levels if m not in near)
        out = np.zeros((TILE, TILE, 4), np.uint8)
        filled = np.zeros((TILE, TILE), bool)
        xmin, xmax, zmin, zmax = x.min(), x.max(), z.min(), z.max()
        for mpp in order:
            for t in self.by_level(mpp):
                if t["x1"] < xmin or t["x0"] > xmax or t["z1"] < zmin or t["z0"] > zmax:
                    continue
                inside = (~filled) & (x >= t["x0"]) & (x < t["x1"]) & (z >= t["z0"]) & (z < t["z1"])
                if not inside.any():
                    continue
                shrink = 1
                while shrink < 8 and mpp * shrink * 2 <= mpp_out * 1.25:
                    shrink *= 2
                img = self.image(t["name"], shrink)
                h, w = img.shape[:2]
                # image rows run from x_max (north, top) to x_min; columns from z_min (west)
                col = ((z[inside] - t["z0"]) / (t["z1"] - t["z0"]) * w).astype(int).clip(0, w - 1)
                row = ((t["x1"] - x[inside]) / (t["x1"] - t["x0"]) * h).astype(int).clip(0, h - 1)
                pix = img[row, col]
                ok = pix[:, 3] > 0
                idx = np.argwhere(inside)[ok]
                out[idx[:, 0], idx[:, 1]] = pix[ok]
                filled[idx[:, 0], idx[:, 1]] = True
            if filled.all():
                break
        return out if filled.any() else None


def tiles_for(bbox, zoom):
    s, w, n_, e = bbox
    n = 2 ** zoom

    def tx(lon):
        return int((lon + 180) / 360 * n)

    def ty(lat):
        r = math.radians(lat)
        return int((1 - math.asinh(math.tan(r)) / math.pi) / 2 * n)

    for x in range(tx(w), tx(e) + 1):
        for y in range(ty(n_), ty(s) + 1):
            yield x, y


def spec_bbox(spec_path: Path, pad_km: float = 60):
    import yaml

    spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    pts = []
    from airport_cache import load as airports

    aps = {a["name"].lower(): a for a in airports(spec["campaign"]["theater"])}
    aps.update({str(a["id"]): a for a in aps.values()})
    for b in spec.get("airfields", []):
        a = aps.get(str(b["airport"]).lower())
        if a:
            pts.append((a["lat"], a["lon"]))

    def add(at):
        if isinstance(at, (list, tuple)) and len(at) == 2:
            pts.append((float(at[0]), float(at[1])))
        elif isinstance(at, dict) and "lat" in at:
            pts.append((float(at["lat"]), float(at["lon"])))

    for k in ("fobs", "carriers", "lhas", "objectives", "off_map"):
        for o in spec.get(k, []):
            add(o.get("at"))
    if not pts:
        sys.exit("no positions in the spec")
    la = [p[0] for p in pts]
    lo = [p[1] for p in pts]
    dla = pad_km / 111.0
    dlo = pad_km / (111.0 * math.cos(math.radians(sum(la) / len(la))))
    return min(la) - dla, min(lo) - dlo, max(la) + dla, max(lo) + dlo, spec["campaign"]["theater"]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("index")
    s.add_argument("theater")
    s = sub.add_parser("build")
    s.add_argument("theater", nargs="?")
    s.add_argument("--spec", type=Path)
    s.add_argument("--bbox", type=float, nargs=4, metavar=("S", "W", "N", "E"))
    s.add_argument("--min-zoom", type=int, default=6)
    s.add_argument("--full-zoom", type=int, default=10, help="zooms up to this cover the whole map")
    s.add_argument("--max-zoom", type=int, default=12, help="12 ~ 32 m/px, 13 ~ 16 m/px (big)")
    s.add_argument("--out", type=Path)
    s.add_argument("--force", action="store_true", help="redraw tiles that exist")
    s = sub.add_parser("tile")
    s.add_argument("theater")
    s.add_argument("lat", type=float)
    s.add_argument("lon", type=float)
    s.add_argument("--zoom", type=int, default=12)
    s.add_argument("--png", type=Path, required=True)
    s.add_argument("--size", type=int, default=3, help="N x N tiles around the point")
    a = p.parse_args()

    if a.cmd == "index":
        d = chart_dir(a.theater)
        tiles = parse_sup5(d / "rasterCharts.sup5")
        files = zip_members(d)
        lv: dict[float, list] = {}
        for t in tiles:
            lv.setdefault(t["mpp"], []).append(t)
        print(f"{d}: {len(tiles)} tile records, {len(files)} image files")
        for mpp, ts in sorted(lv.items()):
            have = sum(1 for t in ts if t["name"].lower() in files)
            print(f"  {mpp:7.1f} m/px: {len(ts):4} tiles ({have} with images), x {min(t['x0'] for t in ts):.0f}.."
                  f"{max(t['x1'] for t in ts):.0f}, z {min(t['z0'] for t in ts):.0f}..{max(t['z1'] for t in ts):.0f}"
                  f"  e.g. {ts[0]['name']}")
        return

    from PIL import Image

    if a.cmd == "tile":
        ch = Charts(a.theater)
        n = 2 ** a.zoom
        cx = int((a.lon + 180) / 360 * n)
        cy = int((1 - math.asinh(math.tan(math.radians(a.lat))) / math.pi) / 2 * n)
        k = a.size // 2
        canvas = Image.new("RGBA", (TILE * a.size, TILE * a.size), (40, 40, 40, 255))
        for i in range(-k, k + 1):
            for j in range(-k, k + 1):
                arr = ch.render(a.zoom, cx + i, cy + j)
                if arr is not None:
                    canvas.paste(Image.fromarray(arr), ((i + k) * TILE, (j + k) * TILE))
        # mark the point
        fx = ((a.lon + 180) / 360 * n - (cx - k)) * TILE
        fy = ((1 - math.asinh(math.tan(math.radians(a.lat))) / math.pi) / 2 * n - (cy - k)) * TILE
        from PIL import ImageDraw

        dr = ImageDraw.Draw(canvas)
        dr.ellipse([fx - 7, fy - 7, fx + 7, fy + 7], outline=(255, 0, 255, 255), width=3)
        a.png.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(a.png)
        print(f"Wrote {a.png} (levels {ch.levels} m/px)")
        return

    # build
    theater = a.theater
    focus = None
    if a.spec:
        *focus, theater = spec_bbox(a.spec.resolve())
    if a.bbox:
        focus = list(a.bbox)
    if not theater:
        p.error("give THEATER or --spec")
    ch = Charts(theater)
    out = (a.out or out_root(theater)).resolve()
    full = ch.extent_ll()
    print(f"{theater}: {len(ch.tiles)} chart tiles at {ch.levels} m/px; map extent "
          f"{full[0]:.2f},{full[1]:.2f} .. {full[2]:.2f},{full[3]:.2f}", flush=True)
    if ch.missing:
        print(f"  ({len(ch.missing)} index records have no image file)")
    made = skipped = empty = 0
    for zoom in range(a.min_zoom, a.max_zoom + 1):
        box = full if zoom <= a.full_zoom or not focus else focus
        todo = list(tiles_for(box, zoom))
        for x, y in todo:
            f = out / str(zoom) / str(x) / f"{y}.png"
            if f.exists() and not a.force:
                skipped += 1
                continue
            arr = ch.render(zoom, x, y)
            if arr is None:
                empty += 1
                continue
            f.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(arr).save(f, optimize=True)
            made += 1
        print(f"  zoom {zoom}: {len(todo)} tiles in the box (made {made}, kept {skipped}, empty {empty} so far)",
              flush=True)
    meta = {"theater": theater, "levels_mpp": ch.levels, "extent": full, "min_zoom": a.min_zoom,
            "max_zoom": a.max_zoom, "full_zoom": a.full_zoom, "focus": focus}
    (out / "charts.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(f"Wrote {made} tiles to {out}")


if __name__ == "__main__":
    main()
