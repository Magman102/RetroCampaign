"""The DCS terrain's own land-cover layers, decoded from <Map>\\surface\\<Map>.surface5: exactly
what the mission editor's / F10 map's "ALT" view draws (orange towns, dark forest, light
fields, blue rivers and lakes, red roads, rail, runways). Offline, from the DCS install.

    python dcs_surface.py index MAP                       (once per map: ~1-3 min, cached)
    python dcs_surface.py show MAP LAT LON --png x.png [--half 3000] [--mpp 4]
    python dcs_surface.py at MAP LAT LON [--half 160]

Format (decoded 2026-12-01 on Germany CW; "landscape5::Surface5File"):
  - u32 2, u32 0x30, u64 H = descriptor size; descriptors from 0x30, DATA from H.
  - nodes: an identity 3x3 + translation (12 floats 1,0,0,0, 0,1,0,0, 0,0,1,0, then tx, ty, tz)
    then blocks. A block = u32 len + material ("Surface5.0" base mesh, "Splatmap5.1" painted
    layers, "Simple5.1", "Lake5.1"...) + u32 len + LAYER ("Land", "Town", "Field", "Forest",
    "Road", "River", "Rail", "Runway", "Lake", "lake", "Beach"...) followed by its attribute
    descriptors: u32 len + name + u16 type + u16 element size + u32 flag + u64 bytes + u64
    offset (offsets into DATA; the top 16 bits are flags: mask with 2^48 - 1).
  - the base mesh of a node: "Pbase" float32 x, y, z (metres, local to the node).
  - a painted layer block: "baseIndex" u32 per vertex = index into its node's Pbase,
    "TRI" u32 x 3 per triangle; its vertices sit on base-mesh vertices
    ("parametricUVW" 0x1c = at the vertex), so world x = tx + Pbase[i].x, z = tz + Pbase[i].z.
Several levels of detail overlap; the finest wins when rasterising (smaller blocks drawn last).

Layer names differ per map: Germany CW paints forest as "Simple5.1 Forest" and towns as
"Splatmap5.1 Town"; Syria paints forest as "Simple5.1 Trees", towns as "Blend5.1 Town" and
"SurfaceVaryHouse5.1 Building", and both have the sea as "Sea5.1 Sea" (checked 2026-12-01).
Classes: OPEN (Land, Field, Beach, Grass), FOREST (Forest, Trees), TOWN (Town, Building),
WATER (River, Lake, lake, Sea), ROAD (Road, Runway), RAIL. Individual buildings are not in these layers
(they are scenery); towns are the built-up fill the F10 map paints orange.
"""

from __future__ import annotations

import argparse
import functools
import json
import math
import mmap
import re
import struct
import sys
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402

NONE, OPEN, TOWN, FOREST, WATER, ROAD, RAIL = range(7)
NAMES = {NONE: "none", OPEN: "open", TOWN: "town", FOREST: "forest", WATER: "water", ROAD: "road", RAIL: "rail"}
BLOCKING = (TOWN, FOREST, WATER)
PALETTE = {NONE: (40, 40, 40), OPEN: (120, 175, 120), TOWN: (240, 170, 90), FOREST: (50, 90, 40),
           WATER: (60, 130, 170), ROAD: (170, 30, 20), RAIL: (20, 20, 20)}
LAYER_CLASS = {"land": OPEN, "field": OPEN, "beach": OPEN, "grass": OPEN, "town": TOWN, "forest": FOREST,
               "trees": FOREST, "building": TOWN,
               "river": WATER, "lake": WATER, "sea": WATER, "water": WATER, "road": ROAD, "runway": ROAD,
               "rail": RAIL}
#: (material, layer) pairs that paint another class than the layer name says: the house-ground
#: meshes ("SurfaceVaryHouse...", layer "Land") are the built-up areas of towns and villages. The
#: "Runway" layer has two materials: Runway5.1 is the paving (runways, aprons, helicopter pads), and
#: Splatmap5.1 (Germany) the grass of the whole base inside its fence. Read as paving, that hid the
#: woods and open fields of every base (2026-12-28, checked against F10 screenshots of H FRG 04/07).
MAT_LAYER_CLASS = {("SurfaceVaryHouseLod5.1", "land"): TOWN, ("SurfaceVaryHouse5.1", "land"): TOWN,
                   ("Splatmap5.1", "runway"): OPEN}


def layer_class(mat: str, layer: str) -> Optional[int]:
    return MAT_LAYER_CLASS.get((mat, layer.lower()), LAYER_CLASS.get(layer.lower()))


#: draw order (later wins): open ground, forest, town, water, roads, rail
DRAW_ORDER = (OPEN, FOREST, TOWN, WATER, ROAD, RAIL)
#: bump when the layers read change, so the cached index is built again
INDEX_VERSION = 5
IDENT = struct.pack("<12f", 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0)
MASK = (1 << 48) - 1
MATERIALS = (b"Surface5.0", b"Splatmap5.1", b"Simple5.1", b"Lake5.1", b"Sea5.1", b"Blend5.1",
             b"SurfaceVaryHouse5.1", b"Runway5.1", b"RunwayOnlay5.1",
             b"SurfaceVaryHouseLod5.1", b"OnlayMarks5.1")


def surface_path(theater: str) -> Optional[Path]:
    from dcs_charts import DCS_FOLDER, dcs_root

    d = dcs_root() / "Mods" / "terrains" / DCS_FOLDER[_ret.theater_key(theater)] / "surface"
    files = sorted(d.glob("*.surface5")) if d.is_dir() else []
    return files[0] if files else None


def map_sup5_path(theater: str) -> Optional[Path]:
    """<Map>/map/<Map>.sup5: the F10 map's own vector layer ("Map4.0" blocks: town fill
    polygons, road/river/rail lines, MGRS grid, place names)."""
    from dcs_charts import DCS_FOLDER, dcs_root

    d = dcs_root() / "Mods" / "terrains" / DCS_FOLDER[_ret.theater_key(theater)] / "map"
    files = sorted(d.glob("*.sup5")) if d.is_dir() else []
    return files[0] if files else None


def map_town_blocks(path: Path) -> dict[str, Any]:
    """The F10 map's town fill: "Map4.0" blocks of layer "Town" with triangles (TRI) in
    map/<Map>.sup5. Layout as surface5: a block's attributes (P = float32 x, y, z local to the
    node, TRI = u32 x 3) come before its "Map4.0" + layer header; the node translation follows
    the identity 3x3 before them. Offsets are into DATA (from H)."""
    import numpy as np

    raw = path.read_bytes()
    H = struct.unpack_from("<Q", raw, 8)[0]
    head = raw[:H]
    tok = re.compile(re.escape(IDENT) + b"|(?P<a>\x01\x00\x00\x00P|\x03\x00\x00\x00TRI|"
                     b"\x08\x00\x00\x00LINELIST)|(?P<h>\x06\x00\x00\x00Map4\\.0)")
    t = (0.0, 0.0)
    cur: dict = {}
    out = []
    for m in tok.finditer(head, 0x30):
        p = m.end()
        if m.group("h"):
            n = struct.unpack_from("<I", head, p)[0]
            if head[p + 4:p + 4 + n] == b"Town" and "P" in cur and "TRI" in cur:
                (poff, pnb), (toff, tnb) = cur["P"], cur["TRI"]
                P = np.frombuffer(raw, "<f4", count=pnb // 4, offset=H + poff).reshape(-1, 3)
                out.append([t[0], t[1], poff, pnb, toff, tnb,
                            float(t[0] + P[:, 0].min()), float(t[1] + P[:, 2].min()),
                            float(t[0] + P[:, 0].max()), float(t[1] + P[:, 2].max())])
            cur = {}
        elif m.group("a"):
            nb, off = struct.unpack_from("<QQ", head, p + 8)
            off &= MASK
            # the name bytes also turn up inside other descriptors (a LINELIST's byte count can
            # read "P"): keep only a descriptor that points inside DATA
            if 0 < nb and off + nb <= len(raw) - H:
                cur[m.group("a")[4:].decode()] = (off, nb)
        else:
            tx, _ty, tz = struct.unpack_from("<3f", head, p)
            t = (tx, tz)
    return {"file": str(path), "H": H, "size": len(raw), "town": out}


def cache_root() -> Path:
    """Where decoded indexes and drawn cells are cached on this PC (never in git)."""
    import os

    return Path(os.environ.get("DCS_SURFACE_CACHE") or (_ret.CONVERTER / "campaigns" / "_tiles"))


def cache_path(theater: str) -> Path:
    return cache_root() / f"surface_{_ret.theater_key(theater)}.json"


def route_points(entry: dict[str, Any]) -> list[tuple[str, int, float, float]]:
    """The points the builder uses from one <id>.roads.json entry (dcs_* snaps first)."""
    start = entry.get("dcs_start") or entry.get("start")
    end = entry.get("dcs_end") or entry.get("end")
    via = entry.get("dcs_via") if entry.get("dcs_via") is not None else entry.get("via", [])
    out = []
    for where, plist in (("start", [start] if start else []), ("via", via), ("end", [end] if end else []),
                         ("spawn_from", entry.get("spawn_from") or []), ("spawn_to", entry.get("spawn_to") or [])):
        for i, p in enumerate(plist):
            out.append((where, i, float(p[0]), float(p[1])))
    return out


def build_index(theater: str, quiet: bool = False) -> dict[str, Any]:
    """Scans the descriptors once: nodes (translation, Pbase) and painted blocks (layer,
    baseIndex, TRI). Stores node bounding boxes (from Pbase) for area queries."""
    import time

    import numpy as np

    path = surface_path(theater)
    if path is None:
        raise FileNotFoundError("no surface5 for this map")
    t0 = time.time()
    f = open(path, "rb")
    mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    H = struct.unpack_from("<Q", mm, 8)[0]
    head = mm[:H]
    mats = b"|".join(re.escape(struct.pack("<I", len(m)) + m) for m in MATERIALS)
    attrs = b"|".join(re.escape(struct.pack("<I", len(a)) + a) for a in (b"Pbase", b"baseIndex", b"TRI"))
    tok = re.compile(re.escape(IDENT) + b"|(?P<mat>" + mats + b")|(?P<attr>" + attrs + b")")
    nodes: list[dict] = []
    blocks: list[dict] = []
    node = None
    pending: dict = {}  # a painted block's baseIndex / TRI come BEFORE its material + layer name
    for m in tok.finditer(head):
        p = m.end()
        if m.group("mat"):
            if node is None:
                continue
            n = struct.unpack_from("<I", head, p)[0]
            layer = head[p + 4:p + 4 + n].decode("latin1") if n < 40 else ""
            mat = m.group("mat")[4:].decode()
            if mat != "Surface5.0" and layer_class(mat, layer) is not None:
                blocks.append({"node": len(nodes) - 1, "mat": mat, "layer": layer, **pending})
            pending = {}
            continue
        if m.group("attr"):
            name = m.group("attr")[4:]
            nb, off = struct.unpack_from("<QQ", head, p + 8)
            off &= MASK
            if nb <= 0 or nb > 1 << 34 or off + nb > len(mm) - H:
                continue
            if name == b"Pbase" and node is not None:
                node["P"] = (off, nb)
            else:
                pending[name.decode()] = (off, nb)
            continue
        tx, ty, tz = struct.unpack_from("<3f", head, p)
        node = {"t": (tx, tz)}
        nodes.append(node)
        pending = {}
    # bounding boxes of nodes that own painted blocks
    used = {b["node"] for b in blocks if "baseIndex" in b and "TRI" in b}
    out_nodes = {}
    for i in used:
        nd = nodes[i]
        if "P" not in nd:
            continue
        off, nb = nd["P"]
        P = np.frombuffer(mm, "<f4", count=nb // 4, offset=H + off).reshape(-1, 3)
        tx, tz = nd["t"]
        out_nodes[i] = {"t": [tx, tz], "P": [off, nb],
                        "bbox": [float(tx + P[:, 0].min()), float(tz + P[:, 2].min()),
                                 float(tx + P[:, 0].max()), float(tz + P[:, 2].max())]}
    out_blocks = [[b["node"], layer_class(b["mat"], b["layer"]), b["layer"], b["baseIndex"][0], b["baseIndex"][1],
                   b["TRI"][0], b["TRI"][1]] for b in blocks
                  if "baseIndex" in b and "TRI" in b and b["node"] in out_nodes]
    idx = {"version": INDEX_VERSION, "file": str(path), "H": H, "size": len(mm), "nodes": {str(k): v for k, v in out_nodes.items()},
           "blocks": out_blocks}
    mp = map_sup5_path(theater)
    if mp is not None:
        try:
            idx["map"] = map_town_blocks(mp)
        except Exception:  # noqa: BLE001 - unknown layout: towns from surface5 only
            idx["map"] = None
    cp = cache_path(theater)
    cp.parent.mkdir(parents=True, exist_ok=True)
    cp.write_text(json.dumps(idx, separators=(",", ":")), encoding="utf-8")
    if not quiet:
        layers: dict[str, int] = {}
        for b in out_blocks:
            layers[b[2]] = layers.get(b[2], 0) + 1
        if idx.get("map"):
            layers["F10 map Town"] = len(idx["map"]["town"])
        print(f"{len(nodes)} nodes, {len(out_blocks)} painted blocks on {len(out_nodes)} nodes in "
              f"{time.time() - t0:.0f} s -> {cp}\n  " + ", ".join(f"{k} {v}" for k, v in sorted(layers.items())))
    return idx


class Surface:
    def __init__(self, theater: str):
        self.theater = theater
        cp = cache_path(theater)
        path = surface_path(theater)
        if path is None:
            raise FileNotFoundError("no surface5")
        idx = None
        if cp.is_file():
            idx = json.loads(cp.read_text(encoding="utf-8"))
            if (idx.get("version") != INDEX_VERSION or idx.get("file") != str(path)
                    or idx.get("size") != path.stat().st_size):
                idx = None  # DCS updated the map: rebuild
        self.idx = idx or build_index(theater, quiet=True)
        self.f = open(path, "rb")
        self.mm = mmap.mmap(self.f.fileno(), 0, access=mmap.ACCESS_READ)
        self.H = self.idx["H"]
        self.nodes = {int(k): v for k, v in self.idx["nodes"].items()}
        mp = self.idx.get("map") or {}
        self.map_town = mp.get("town") or []
        self.map_mm = None
        if self.map_town and Path(mp["file"]).is_file():
            self.map_f = open(mp["file"], "rb")
            self.map_mm = mmap.mmap(self.map_f.fileno(), 0, access=mmap.ACCESS_READ)
            self.map_H = mp["H"]
        self.by_node: dict[int, list] = {}
        for b in self.idx["blocks"]:
            self.by_node.setdefault(b[0], []).append(b)

    @functools.lru_cache(maxsize=256)
    def _P(self, node: int):
        import numpy as np

        off, nb = self.nodes[node]["P"]
        return np.frombuffer(self.mm, "<f4", count=nb // 4, offset=self.H + off).reshape(-1, 3)

    #: triangles are kept when their bounding box comes this close to the query box (metres): the
    #: rest cannot paint a pixel of it, and dropping them is what makes rasterising fast (a block
    #: covers its whole node, often many km, while a raster cell is 2 km)
    CLIP_MARGIN_M = 16.0

    def triangles(self, x0: float, z0: float, x1: float, z1: float) -> list[tuple[int, float, Any]]:
        """[(class, detail, triangles (n, 3, 2) world x/z)] of painted blocks touching the box
        (only the triangles that reach into it). detail: the node's vertices per m2. The map holds
        each tile at several levels of detail, and the finest (the one with the roads) must be
        painted last. The tile's area does not tell them apart: at Hagenow the coarse copy is
        0.1 % smaller, and painted over the roads (2026-12-28)."""
        import numpy as np

        m = self.CLIP_MARGIN_M
        out = []
        for i, nd in self.nodes.items():
            bx0, bz0, bx1, bz1 = nd["bbox"]
            if bx1 < x0 or bx0 > x1 or bz1 < z0 or bz0 > z1:
                continue
            P = self._P(i)
            tx, tz = nd["t"]
            detail = len(P) / max(1.0, (bx1 - bx0) * (bz1 - bz0))
            for _n, cls, _layer, boff, bnb, toff, tnb in self.by_node.get(i, []):
                bi = np.frombuffer(self.mm, "<u4", count=bnb // 4, offset=self.H + boff)
                tri = np.frombuffer(self.mm, "<u4", count=tnb // 4, offset=self.H + toff).reshape(-1, 3)
                if len(bi) == 0 or len(tri) == 0 or tri.max() >= len(bi) or bi.max() >= len(P):
                    continue
                v = P[bi[tri]]  # (n, 3, 3)
                xs, zs = tx + v[..., 0], tz + v[..., 2]
                keep = ((xs.max(1) >= x0 - m) & (xs.min(1) <= x1 + m) &
                        (zs.max(1) >= z0 - m) & (zs.min(1) <= z1 + m))
                if keep.any():
                    out.append((cls, detail, np.stack([xs[keep], zs[keep]], -1)))
        # the F10 map's own town fill (map/<Map>.sup5): drawn first, under every surface layer
        if self.map_mm is not None:
            for tx, tz, poff, pnb, toff, tnb, bx0, bz0, bx1, bz1 in self.map_town:
                if bx1 < x0 - m or bx0 > x1 + m or bz1 < z0 - m or bz0 > z1 + m:
                    continue
                P = np.frombuffer(self.map_mm, "<f4", count=pnb // 4, offset=self.map_H + poff).reshape(-1, 3)
                tri = np.frombuffer(self.map_mm, "<u4", count=tnb // 4, offset=self.map_H + toff).reshape(-1, 3)
                if len(tri) == 0 or tri.max() >= len(P):
                    continue
                v = P[tri]
                xs, zs = tx + v[..., 0], tz + v[..., 2]
                keep = ((xs.max(1) >= x0 - m) & (xs.min(1) <= x1 + m) &
                        (zs.max(1) >= z0 - m) & (zs.min(1) <= z1 + m))
                if keep.any():
                    out.append((TOWN, -1.0, np.stack([xs[keep], zs[keep]], -1)))
        return out

    def layer_triangles(self, layer: str, x0: float, z0: float, x1: float, z1: float):
        """(n, 3, 2) world x/z triangles of one surface layer (e.g. "Runway": runways, taxiways,
        aprons and shelter loops) reaching into the box."""
        import numpy as np

        want = layer.lower()
        out = []
        for i, nd in self.nodes.items():
            bx0, bz0, bx1, bz1 = nd["bbox"]
            if bx1 < x0 or bx0 > x1 or bz1 < z0 or bz0 > z1:
                continue
            blocks = [b for b in self.by_node.get(i, []) if str(b[2]).lower() == want]
            if not blocks:
                continue
            P = self._P(i)
            tx, tz = nd["t"]
            for _n, _cls, _layer, boff, bnb, toff, tnb in blocks:
                bi = np.frombuffer(self.mm, "<u4", count=bnb // 4, offset=self.H + boff)
                tri = np.frombuffer(self.mm, "<u4", count=tnb // 4, offset=self.H + toff).reshape(-1, 3)
                if len(bi) == 0 or len(tri) == 0 or tri.max() >= len(bi) or bi.max() >= len(P):
                    continue
                v = P[bi[tri]]
                xs, zs = tx + v[..., 0], tz + v[..., 2]
                keep = (xs.max(1) >= x0) & (xs.min(1) <= x1) & (zs.max(1) >= z0) & (zs.min(1) <= z1)
                if keep.any():
                    out.append(np.stack([xs[keep], zs[keep]], -1))
        return np.concatenate(out) if out else np.zeros((0, 3, 2))

    def height_at(self, x: float, z: float, r: float = 200.0) -> Optional[float]:
        """Highest terrain-mesh vertex within r metres of DCS x/z (the surface vertices carry the
        ground height), or None where the map has none."""
        import numpy as np

        best = None
        for i, nd in self.nodes.items():
            bx0, bz0, bx1, bz1 = nd["bbox"]
            if bx1 < x - r or bx0 > x + r or bz1 < z - r or bz0 > z + r:
                continue
            P = self._P(i)
            tx, tz = nd["t"]
            m = (np.abs(P[:, 0] + tx - x) <= r) & (np.abs(P[:, 2] + tz - z) <= r)
            if m.any():
                h = float(P[m, 1].max())
                best = h if best is None else max(best, h)
        return best

    CELL_M = 2048.0

    #: bump when the rasterising changes, so cells cached on disk are drawn again
    CELL_CACHE_VERSION = 6

    def cell_dir(self) -> Path:
        """Disk cache of drawn cells, next to the index; keyed by the surface5 size so a DCS map
        update draws them again."""
        return cache_path(self.theater).with_name(
            f"surface_{_ret.theater_key(self.theater)}_cells_v{self.CELL_CACHE_VERSION}_{self.idx.get('size', 0)}")

    @functools.lru_cache(maxsize=384)
    def _cell(self, cx: int, cz: int, mpp: float):
        """Class raster of one CELL_M square (cell cx, cz: x from cx*CELL_M, z from cz*CELL_M),
        rows north -> south: cached in memory and on disk, so nearby searches, road checks, the
        builder and the validator share the drawing (the first draw of a cell is the slow part)."""
        import numpy as np

        f = self.cell_dir() / f"{cx}_{cz}_{mpp:g}.npz"
        if f.is_file():
            try:
                with np.load(f) as z:
                    return z["c"]
            except Exception:  # noqa: BLE001 - a half-written file: draw it again
                pass
        h = self.CELL_M / 2
        out = self._draw(cx * self.CELL_M + h, cz * self.CELL_M + h, h, mpp, edge=False)
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name(f.stem + ".tmp.npz")
            np.savez_compressed(tmp, c=out)  # ~5-20 KB a cell (256 KB raw)
            tmp.replace(f)
        except OSError:
            pass  # read-only cache folder: keep the drawing in memory only
        return out

    @staticmethod
    def _fill(d, tris_px, cls: int) -> None:
        """Fills triangles (n, 3, 2) of pixel col/row onto ImageDraw d with class cls: the same
        call ImageDraw.polygon(xy, fill=cls) makes, without its per-call Python overhead."""
        ink = d._getink(None, int(cls))[1]
        dp = d.draw.draw_polygon
        for xy in tris_px.reshape(-1, 6).tolist():
            dp(xy, ink, 1)

    def raster(self, x: float, z: float, half_m: float, mpp: float = 4.0):
        """Class grid (rows north -> south, cols west -> east) centred on DCS x/z, assembled
        from cached cells."""
        import numpy as np

        if mpp != 4.0 or half_m > 6000:
            return self._draw(x, z, half_m, mpp)
        n = int(math.ceil(2 * half_m / mpp)) + 1
        C = self.CELL_M
        npx = int(C / mpp)
        out = np.full((n, n), NONE, np.uint8)
        x_top, z_left = x + half_m, z - half_m
        for cx in range(int(math.floor((x - half_m) / C)), int(math.floor((x + half_m) / C)) + 1):
            for cz in range(int(math.floor((z - half_m) / C)), int(math.floor((z + half_m) / C)) + 1):
                cell = self._cell(cx, cz, mpp)
                # cell row 0 = x (cx+1)*C, col 0 = z cz*C
                r0 = int(round((x_top - (cx + 1) * C) / mpp))
                c0 = int(round((cz * C - z_left) / mpp))
                rs, cs = max(0, r0), max(0, c0)
                re_, ce = min(n, r0 + npx), min(n, c0 + npx)
                if rs < re_ and cs < ce:
                    out[rs:re_, cs:ce] = cell[rs - r0:re_ - r0, cs - c0:ce - c0]
        return out

    def _draw(self, x: float, z: float, half_m: float, mpp: float = 4.0, edge: bool = True):
        import numpy as np
        from PIL import Image, ImageDraw

        if not edge:  # a cell: exactly CELL_M / mpp pixels, pixel centres inside the cell
            n = int(round(2 * half_m / mpp))
            x_top, z_left = x + half_m, z - half_m
            img = Image.new("L", (n, n), NONE)
            d = ImageDraw.Draw(img)
            tris = self.triangles(x - half_m, z - half_m, x + half_m, z + half_m)
            tris.sort(key=lambda t: (t[1], DRAW_ORDER.index(t[0])))
            for cls, _a, tri in tris:
                cols = (tri[..., 1] - z_left) / mpp - 0.5
                rows = (x_top - tri[..., 0]) / mpp - 0.5
                self._fill(d, np.stack([cols, rows], -1), cls)
            out = np.array(img)
            if tris:
                out[out == NONE] = OPEN
            return out

        n = int(math.ceil(2 * half_m / mpp)) + 1
        x_top, z_left = x + half_m, z - half_m
        img = Image.new("L", (n, n), NONE)
        d = ImageDraw.Draw(img)
        tris = self.triangles(x - half_m, z - half_m, x + half_m, z + half_m)
        # coarse levels of detail first, then finer; within a level by class draw order
        tris.sort(key=lambda t: (t[1], DRAW_ORDER.index(t[0])))
        for cls, _a, tri in tris:
            cols = (tri[..., 1] - z_left) / mpp
            rows = (x_top - tri[..., 0]) / mpp
            self._fill(d, np.stack([cols, rows], -1), cls)
        out = np.array(img)
        if tris:
            out[out == NONE] = OPEN  # unpainted terrain = plain land (the map's mid green); the sea is
            # not painted either: site_check also tests Retribution's landmap, which knows it
        return out


@functools.lru_cache(maxsize=4)
def for_theater(theater: str) -> Optional[Surface]:
    try:
        return Surface(_ret.theater_key(theater))
    except (Exception, SystemExit):  # noqa: BLE001 - no DCS (dcs_root exits) / no surface5 / unknown format
        return None


class SurfaceTiles:
    """The DCS terrain layers as committed class cells (tiles_export.py, made on the PC with DCS):
    the same raster() and height_at() as Surface, for a computer without DCS. Coarser (16 m
    pixels by default, upsampled to what is asked) and only where the export reached."""

    VERSION = 1

    def __init__(self, theater: str):
        import numpy as np

        import tiles_export

        f = tiles_export.surface_file(theater)
        if not f.is_file():
            raise FileNotFoundError(f)
        z = np.load(f)
        if int(z["version"]) != self.VERSION:
            raise ValueError("old export")
        self.theater = theater
        self.mpp_src = float(z["mpp"])
        self.cell_m = float(z["cell_m"])
        self.cells = {(int(a), int(b)): k for k, (a, b) in enumerate(zip(z["cx"], z["cz"]))}
        self._cells = z["cells"]
        self.hx0, self.hz0, self.hstep = float(z["hx0"]), float(z["hz0"]), float(z["hstep"])
        self.heights = z["heights"].astype(np.float32)
        self.idx = {"size": 0}
        self.source = f"DCS terrain layers exported on the PC ({self.mpp_src:g} m, tiles_export.py)"

    def _cell(self, cx: int, cz: int, mpp: float):
        import numpy as np

        k = self.cells.get((cx, cz))
        n = int(round(self.cell_m / mpp))
        if k is None:
            return np.full((n, n), NONE, np.uint8)
        c = self._cells[k]
        f = self.mpp_src / mpp
        if f >= 1 and abs(f - round(f)) < 1e-6:
            r = int(round(f))
            return np.repeat(np.repeat(c, r, 0), r, 1)[:n, :n]
        idx = np.minimum((np.arange(n) * mpp / self.mpp_src).astype(int), c.shape[0] - 1)
        return c[np.ix_(idx, idx)]

    def raster(self, x: float, z: float, half_m: float, mpp: float = 4.0):
        import numpy as np

        n = int(math.ceil(2 * half_m / mpp)) + 1
        C = self.cell_m
        npx = int(C / mpp)
        out = np.full((n, n), NONE, np.uint8)
        x_top, z_left = x + half_m, z - half_m
        for cx in range(int(math.floor((x - half_m) / C)), int(math.floor((x + half_m) / C)) + 1):
            for cz in range(int(math.floor((z - half_m) / C)), int(math.floor((z + half_m) / C)) + 1):
                cell = self._cell(cx, cz, mpp)
                r0 = int(round((x_top - (cx + 1) * C) / mpp))
                c0 = int(round((cz * C - z_left) / mpp))
                rs, cs = max(0, r0), max(0, c0)
                re_, ce = min(n, r0 + npx), min(n, c0 + npx)
                if rs < re_ and cs < ce:
                    out[rs:re_, cs:ce] = cell[rs - r0:re_ - r0, cs - c0:ce - c0]
        return out

    def height_at(self, x: float, z: float, r: float = 200.0) -> Optional[float]:
        import numpy as np

        h = self.heights
        i0 = int(math.floor((x - r - self.hx0) / self.hstep))
        i1 = int(math.ceil((x + r - self.hx0) / self.hstep))
        j0 = int(math.floor((z - r - self.hz0) / self.hstep))
        j1 = int(math.ceil((z + r - self.hz0) / self.hstep))
        sub = h[max(0, i0):max(0, min(h.shape[0], i1 + 1)), max(0, j0):max(0, min(h.shape[1], j1 + 1))]
        if sub.size == 0 or np.isnan(sub).all():
            return None
        return float(np.nanmax(sub))


@functools.lru_cache(maxsize=4)
def tiles_for_theater(theater: str) -> Optional[SurfaceTiles]:
    try:
        return SurfaceTiles(_ret.theater_key(theater))
    except Exception:  # noqa: BLE001 - not exported for this map
        return None


def area_source(theater: str):
    """What a placement check reads the DCS terrain layers from: the map's own surface5 (a PC
    with DCS), else the cells exported from it (tiles_export.py), else None (then geodata)."""
    return for_theater(theater) or tiles_for_theater(theater)


def tri_dist(px, pz, tris):
    """Distance (m) from each point to the nearest of the triangles (n, 3, 2); 0 inside one."""
    import numpy as np

    px, pz = np.asarray(px, float), np.asarray(pz, float)
    if len(tris) == 0:
        return np.full(px.shape, np.inf)
    P = np.stack([px, pz], -1)[:, None, :]          # (m, 1, 2)
    a, b, c = tris[None, :, 0], tris[None, :, 1], tris[None, :, 2]

    def seg(p, u, v):
        d = v - u
        t = np.clip(((p - u) * d).sum(-1) / np.maximum((d * d).sum(-1), 1e-9), 0, 1)
        q = u + t[..., None] * d
        return np.hypot(*(p - q).transpose(2, 0, 1))

    dist = np.minimum(np.minimum(seg(P, a, b), seg(P, b, c)), seg(P, c, a))

    def cross(u, v, p):
        return (v[..., 0] - u[..., 0]) * (p[..., 1] - u[..., 1]) - (v[..., 1] - u[..., 1]) * (p[..., 0] - u[..., 0])

    s1, s2, s3 = cross(a, b, P), cross(b, c, P), cross(c, a, P)
    inside = ((s1 >= 0) & (s2 >= 0) & (s3 >= 0)) | ((s1 <= 0) & (s2 <= 0) & (s3 <= 0))
    dist[inside] = 0.0
    return dist.min(1)


class SurfaceArea:
    """Class grid around a DCS point; same interface as dcs_landclass.Area."""

    def __init__(self, s: Surface, x: float, z: float, half_m: float, grid_m: float = 4.0):
        import numpy as np

        self.x0, self.z0, self.mpp = x, z, grid_m
        self.cls = s.raster(x, z, half_m, grid_m)
        self.k = (self.cls.shape[0] - 1) // 2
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
        import numpy as np

        import dcs_landclass as dl

        h, w = self.cls.shape
        r = np.rint(self.k - (np.asarray(xs) - self.x0) / self.mpp).astype(np.int64)
        c = np.rint(self.k + (np.asarray(zs) - self.z0) / self.mpp).astype(np.int64)
        inside = (r >= 0) & (r < h) & (c >= 0) & (c < w)
        own = np.full(r.shape, NONE, np.uint8)
        own[inside] = self.cls[r[inside], c[inside]]
        lut = np.array([dl.NONE, dl.OPEN, dl.TOWN, dl.FOREST, dl.WATER, dl.ROAD, dl.ROAD], np.uint8)
        return lut[own]

    def road_nearest(self, x: float, z: float, within_m: float) -> Optional[tuple[float, float, float]]:
        """(distance, x, z) of the nearest painted road pixel within within_m, or None."""
        import numpy as np

        r0, r1, c0, c1 = self._box(x, z, within_m)
        sub = self.cls[r0:r1, c0:c1]
        rr, cc = np.nonzero(sub == ROAD)
        if len(rr) == 0:
            return None
        r = self.k - (x - self.x0) / self.mpp - r0
        c = self.k + (z - self.z0) / self.mpp - c0
        d = np.hypot(rr - r, cc - c)
        k = int(d.argmin())
        if d[k] * self.mpp > within_m:
            return None
        return float(d[k] * self.mpp), self.x0 + (self.k - (rr[k] + r0)) * self.mpp, self.z0 + (cc[k] + c0 - self.k) * self.mpp

    def road_dist(self, x: float, z: float, within_m: float) -> Optional[float]:
        import numpy as np

        r0, r1, c0, c1 = self._box(x, z, within_m)
        sub = self.cls[r0:r1, c0:c1]
        if sub.size == 0 or (sub == NONE).mean() > 0.5:
            return None
        rr, cc = np.nonzero(sub == ROAD)
        if len(rr) == 0:
            return float("inf")
        r = self.k - (x - self.x0) / self.mpp - r0
        c = self.k + (z - self.z0) / self.mpp - c0
        return float(np.hypot(rr - r, cc - c).min() * self.mpp)


BLOCK_TOLERANCE = 0.005
ROAD_ON_M = 25.0     # a route point this close to a painted DCS road is on it
ROAD_NEAR_M = 150.0


def in_town(area: "SurfaceArea", x: float, z: float, half_m: float = 30.0) -> bool:
    """The point is inside a painted town (most of a small square is TOWN)."""
    r0, r1, c0, c1 = area._box(x, z, half_m)
    sub = area.cls[r0:r1, c0:c1]
    return sub.size > 0 and float((sub == TOWN).mean()) > 0.5


def check_route_points(srf: Surface, entry: dict[str, Any], terrain) -> dict[str, Any]:
    """Road check of one <id>.roads.json route against the DCS terrain's painted roads (the
    roads the map really has; tracks included, rail not): on / near / off per point."""
    from dcs.mapping import LatLng, Point

    areas: dict[tuple[int, int], SurfaceArea] = {}
    counts: dict[str, int] = {}
    pts = []
    for where, i, la, lo in route_points(entry):
        p = Point.from_latlng(LatLng(la, lo), terrain)
        key = (int(p.x // 3000), int(p.y // 3000))
        if key not in areas:
            areas[key] = SurfaceArea(srf, key[0] * 3000 + 1500, key[1] * 3000 + 1500, 1500 + ROAD_NEAR_M + 20)
        d = areas[key].road_dist(p.x, p.y, ROAD_NEAR_M)
        state = "unknown" if d is None else "on" if d <= ROAD_ON_M else "near" if d <= ROAD_NEAR_M else "off"
        if state in ("near", "off") and in_town(areas[key], p.x, p.y):
            state = "town"  # DCS draws town streets as town texture, not road strips: not judged
        counts[state] = counts.get(state, 0) + 1
        if state != "on":
            pts.append({"where": where, "i": i, "lat": round(la, 5), "lon": round(lo, 5), "state": state,
                        "dist_m": None if d is None or d == float("inf") else round(d)})
    return {"counts": counts, "points": pts, "n": sum(counts.values())}


def snap_route(srf: Surface, entry: dict[str, Any], terrain) -> list[list]:
    """Moves every route point that is NEAR a painted DCS road (ROAD_ON_M..ROAD_NEAR_M) onto
    the nearest road pixel, in place (the dcs_* lists when present, else start/via/end, and
    the convoy spawns). Returns [[where, i, old lat, old lon, new lat, new lon, metres]]."""
    from dcs.mapping import LatLng, Point

    keys = {"start": "dcs_start" if entry.get("dcs_start") else "start",
            "end": "dcs_end" if entry.get("dcs_end") else "end",
            "via": "dcs_via" if entry.get("dcs_via") is not None else "via",
            "spawn_from": "spawn_from", "spawn_to": "spawn_to"}
    out = []
    for where, i, la, lo in route_points(entry):
        p = Point.from_latlng(LatLng(la, lo), terrain)
        a = SurfaceArea(srf, p.x, p.y, ROAD_NEAR_M + 20)
        hit = a.road_nearest(p.x, p.y, ROAD_NEAR_M)
        if hit is None or hit[0] <= ROAD_ON_M:
            continue
        q = Point(hit[1] , hit[2], terrain).latlng()
        new = [round(q.lat, 6), round(q.lng, 6)]
        key = keys[where]
        if where in ("start", "end"):
            old = entry[key]
            entry[key] = new + list(old[2:])
        else:
            old = entry[key][i]
            entry[key][i] = new + list(old[2:])
        out.append([where, i, round(la, 6), round(lo, 6), new[0], new[1], round(hit[0])])
    return out


def road_path(srf: Surface, ax: float, az: float, bx: float, bz: float, margin_m: float = 1500.0,
              mpp: float = 4.0) -> Optional[list[tuple[float, float]]]:
    """Shortest way from DCS point A to B along the roads painted on the DCS terrain (A* over the
    road pixels, 8-connected, one pixel of slack so thin diagonals connect; through towns, whose
    streets DCS draws as town texture, not road strips, at 4x the cost): [(x, z), ...] from
    the road pixel nearest A to the one nearest B, or None (no road link inside the window, a
    point farther than 300 m from any road, or a way that crosses more than 400 m of open ground
    or forest). Rail crossings count as road; short unpainted gaps cost 25x."""
    import heapq

    import numpy as np

    cx, cz = (ax + bx) / 2, (az + bz) / 2
    half = max(abs(ax - bx), abs(az - bz)) / 2 + margin_m
    if half > 6000:
        return None  # too far for one window: the caller splits the run
    cls = srf.raster(cx, cz, half, mpp)
    road = cls == ROAD
    grow = road.copy()
    grow[1:, :] |= road[:-1, :]
    grow[:-1, :] |= road[1:, :]
    grow[:, 1:] |= road[:, :-1]
    grow[:, :-1] |= road[:, 1:]
    town = cls == TOWN
    rail = cls == RAIL  # rail is painted over the road where they cross: a crossing, not a break
    gap = (cls == OPEN) | (cls == FOREST)  # short unpainted bits of road: crossable, at a steep cost
    n = cls.shape[0]

    def rc(x, z):
        return int(round((cx + half - x) / mpp)), int(round((z - (cz - half)) / mpp))

    def xz(r, c):
        return cx + half - r * mpp, cz - half + c * mpp

    def nearest(x, z):
        r, c = rc(x, z)
        k = int(300 / mpp)
        r0, r1, c0, c1 = max(0, r - k), min(n, r + k + 1), max(0, c - k), min(n, c + k + 1)
        rr, cc = np.nonzero(road[r0:r1, c0:c1])
        if len(rr) == 0:
            return None
        j = int(np.hypot(rr + r0 - r, cc + c0 - c).argmin())
        return int(rr[j] + r0), int(cc[j] + c0)

    s0, g0 = nearest(ax, az), nearest(bx, bz)
    if s0 is None or g0 is None:
        return None
    steps = [(-1, -1, 1.4142), (-1, 0, 1.0), (-1, 1, 1.4142), (0, -1, 1.0), (0, 1, 1.0), (1, -1, 1.4142),
             (1, 0, 1.0), (1, 1, 1.4142)]
    gr, gc = g0
    best = {s0: 0.0}
    came: dict = {}
    heap = [(math.hypot(s0[0] - gr, s0[1] - gc), 0.0, s0)]
    while heap:
        _f, g, cur = heapq.heappop(heap)
        if cur == g0:
            break
        if g > best.get(cur, 1e18):
            continue
        r, c = cur
        for dr, dc, w in steps:
            q = (r + dr, c + dc)
            if not (0 <= q[0] < n and 0 <= q[1] < n):
                continue
            if road[q]:
                cost = w
            elif rail[q]:
                cost = w * 1.5
            elif grow[q]:
                cost = w * 3
            elif town[q]:
                cost = w * 4
            elif gap[q]:
                cost = w * 25
            else:
                continue  # water, unpainted
            ng = g + cost
            if ng < best.get(q, 1e18):
                best[q] = ng
                came[q] = cur
                heapq.heappush(heap, (ng + math.hypot(q[0] - gr, q[1] - gc), ng, q))
    if g0 not in came and g0 != s0:
        return None
    path, cur = [g0], g0
    while cur != s0:
        cur = came[cur]
        path.append(cur)
    path.reverse()
    bridged = sum(1 for q in path if gap[q] and not grow[q]) * mpp
    if bridged > 400:
        return None  # the way leaves the roads for too long: not a road link
    return [xz(r, c) for r, c in path]


def _resample(path: list[tuple[float, float]], k: int) -> list[tuple[float, float]]:
    """k points at equal distances strictly between the ends of a polyline."""
    cum = [0.0]
    for (a, b), (c, d) in zip(path, path[1:]):
        cum.append(cum[-1] + math.hypot(c - a, d - b))
    out, j = [], 0
    for i in range(1, k + 1):
        t = cum[-1] * i / (k + 1)
        while j < len(cum) - 2 and cum[j + 1] < t:
            j += 1
        seg = (cum[j + 1] - cum[j]) or 1e-9
        u = (t - cum[j]) / seg
        (a, b), (c, d) = path[j], path[j + 1]
        out.append((a + u * (c - a), b + u * (d - b)))
    return out


def reroute_off(srf: Surface, entry: dict[str, Any], terrain) -> list[dict[str, Any]]:
    """Puts route points that are OFF the DCS roads (more than ROAD_NEAR_M from any painted road)
    back on them, in place: each run of off points between two on-road neighbours is replaced by
    points along the shortest DCS road between those neighbours (same spacing; refused when the
    road way is a detour of more than 2.5x the straight line + 1 km). A run at the far end of a
    convoy spawn (no neighbour after it) is cut off; a lone off route end moves to the nearest
    road within 600 m. Returns what changed."""
    from dcs.mapping import LatLng, Point

    def xy(p):
        q = Point.from_latlng(LatLng(float(p[0]), float(p[1])), terrain)
        return q.x, q.y

    def ll(x, z):
        q = Point(x, z, terrain).latlng()
        return [round(q.lat, 6), round(q.lng, 6)]

    def off(p):
        x, z = xy(p)
        a = SurfaceArea(srf, x, z, ROAD_NEAR_M + 20)
        d = a.road_dist(x, z, ROAD_NEAR_M)
        return d is not None and d > ROAD_NEAR_M and not in_town(a, x, z)

    changes = []
    k_start = "dcs_start" if entry.get("dcs_start") else "start"
    k_end = "dcs_end" if entry.get("dcs_end") else "end"
    k_via = "dcs_via" if entry.get("dcs_via") is not None else "via"
    seqs = []
    if entry.get(k_start) and entry.get(k_end):
        seqs.append(("route", [entry[k_start]] + list(entry.get(k_via) or []) + [entry[k_end]]))
    for key in ("spawn_from", "spawn_to"):
        if entry.get(key):
            seqs.append((key, list(entry[key])))
    for name, pts in seqs:
        flags = [off(p) for p in pts]
        if not any(flags):
            continue
        new = []
        i = 0
        while i < len(pts):
            if not flags[i]:
                new.append(pts[i])
                i += 1
                continue
            j = i
            while j < len(pts) and flags[j]:
                j += 1
            run = pts[i:j]
            if i == 0 or j == len(pts):
                if name == "route":  # a route end itself: nearest road within 600 m
                    for p in run:
                        x, z = xy(p)
                        hit = SurfaceArea(srf, x, z, 620).road_nearest(x, z, 600)
                        new.append(ll(hit[1], hit[2]) + list(p[2:]) if hit else p)
                        if hit:
                            changes.append({"where": name, "kind": "moved", "m": round(hit[0])})
                elif j == len(pts) and len(new) >= 3:
                    changes.append({"where": name, "kind": "cut", "n": len(run)})  # spawn tail off the roads
                else:
                    new += run
                i = j
                continue
            a, b = new[-1], pts[j]
            (ax, az), (bx, bz) = xy(a), xy(b)
            path = road_path(srf, ax, az, bx, bz)
            straight = math.hypot(bx - ax, bz - az)
            plen = sum(math.hypot(q[0] - p[0], q[1] - p[1]) for p, q in zip(path, path[1:])) if path else 0
            if path and len(path) > 1 and plen <= 2.5 * straight + 1000:
                k = max(1, round(len(run) * plen / max(straight, 1.0)))
                k = min(k, max(1, int(plen // 40)))
                for x, z in _resample(path, k):
                    new.append(ll(x, z))
                changes.append({"where": name, "kind": "rerouted", "n": len(run), "k": k, "road_m": round(plen)})
            else:
                new += run
                changes.append({"where": name, "kind": "left", "n": len(run),
                                "why": "no DCS road link" if not path else f"detour {plen / max(straight, 1):.1f}x"})
            i = j
        if name == "route":
            entry[k_start], entry[k_end] = new[0], new[-1]
            entry[k_via] = new[1:-1]
        else:
            entry[name] = new
    return changes


def summary_line(chk: dict[str, Any]) -> str:
    c = chk["counts"]
    return (f"{c.get('on', 0)}/{chk['n']} on DCS roads (<{ROAD_ON_M:.0f} m), {c.get('near', 0)} near "
            f"(<{ROAD_NEAR_M:.0f} m), {c.get('off', 0)} off" + (f", {c['town']} in towns (streets: not judged)"
                                                                  if c.get("town") else "")
            + (f", {c['unknown']} unknown" if c.get("unknown") else ""))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("index")
    s.add_argument("theater")
    for name in ("show", "at"):
        s = sub.add_parser(name)
        s.add_argument("theater")
        s.add_argument("lat", type=float)
        s.add_argument("lon", type=float)
        s.add_argument("--half", type=float, default=3000 if name == "show" else 160)
        s.add_argument("--mpp", type=float, default=4.0)
        if name == "show":
            s.add_argument("--png", type=Path, required=True)
    a = p.parse_args()
    if a.cmd == "index":
        build_index(a.theater)
        return
    import numpy as np

    from dcs_charts import LiteTerrain
    from dcs.mapping import LatLng, Point

    srf = for_theater(a.theater)
    if srf is None:
        sys.exit("no surface5 for this map (or it did not decode)")
    c = Point.from_latlng(LatLng(a.lat, a.lon), LiteTerrain(a.theater))
    cls = srf.raster(c.x, c.y, a.half, a.mpp)
    if a.cmd == "at":
        u, n = np.unique(cls, return_counts=True)
        print({NAMES[int(k)]: f"{v / cls.size:.0%}" for k, v in zip(u, n)})
        return
    from PIL import Image, ImageDraw

    pal = np.zeros((7, 3), np.uint8)
    for k, col in PALETTE.items():
        pal[k] = col
    img = Image.fromarray(pal[cls])
    m = img.width / 2
    ImageDraw.Draw(img).ellipse([m - 7, m - 7, m + 7, m + 7], outline=(255, 0, 255), width=3)
    a.png.parent.mkdir(parents=True, exist_ok=True)
    img.save(a.png)
    print(f"Wrote {a.png} ({img.width} px, {a.mpp:g} m/px)")


if __name__ == "__main__":
    main()
