"""Would DCS accept this ground for a helicopter pad? Tells; never moves anything.

    python pad_ground.py MAP LAT LON [--heading 0]     one pad (30 x 30 m) at that spot

At mission start the runtime tests every FOB pad (runtime/src/rc_dress.lua groundOk): no more than
5 % slope along or across the 30 m pad, and no road under its centre or corners. A pad that fails
only gets a line in dcs.log ("helipads stand on a map building, water or a slope"), because
moving an editor FARP crashes joining clients. This is the same test, offline, so the builder can
warn before anybody flies. Where the pads go instead is for whoever writes the spec (`pad_at`).

Ground heights come from DCS's own terrain triangles: the base mesh (material "Surface5.0": Pbase
vertices + TRI) of <Map>\\surface\\<Map>.surface5, finest level of detail first. The first use of a
map scans the file (~15 s) and keeps the offsets in campaigns\\_tiles\\ground_<map>.npz.

Checked against DCS (Syria, Starfighters over Jordan, dcs.log of 2026-12-28): the runtime logs how far
the nearest good spot is, so every spot it tried before is a refusal. At Sabha, Ramtha and
Al-Qurayya all 73 refused spots fail here and the 3 accepted ones pass.

Not seen: map buildings (single houses are in no file we read), trees and water; pad_site.py keeps
the pads out of towns, woods and water.
"""

from __future__ import annotations

import argparse
import functools
import math
import re
import struct
import sys
from pathlib import Path
from typing import Any, Iterable, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402

#: the runtime's numbers (converter/tests/test_pad_ground.py compares them): SINGLE_HELIPAD is
#: 30 x 30 m and rigid (rc_dress), rigid things stand on at most maxSlopeRigid (rc_config)
PAD_HALF_M = 15.0
MAX_SLOPE = 0.05
#: a tested point this close to a road's centreline is on the road for DCS (it refused a pad with
#: 4.4 m to the road, on a 4.99 % slope, and took one with 4.7 m)
ROAD_HALF_M = 4.5
REACH_M = 60.0         # terrain read around the pads
CACHE_VERSION = 1


def cache_file(theater: str) -> Path:
    import dcs_surface

    return dcs_surface.cache_root() / f"ground_{_ret.theater_key(theater)}.npz"


def build_index(theater: str, surface) -> dict[str, Any]:
    """Every tile's base mesh: translation, vertex and triangle offsets, bounding box and vertices
    per m2 (the level of detail)."""
    import numpy as np

    import dcs_surface as ds

    mm, H = surface.mm, surface.H
    head = mm[:H]
    name = lambda s: re.escape(struct.pack("<I", len(s)) + s)  # noqa: E731
    tok = re.compile(re.escape(ds.IDENT) + b"|(?P<mat>" + b"|".join(name(m) for m in ds.MATERIALS)
                     + b")|(?P<attr>" + name(b"Pbase") + b"|" + name(b"TRI") + b")")
    rows: list[list[float]] = []
    t, verts, tri, ground = None, None, None, []

    def tile_done() -> None:
        if not (t and verts and ground):
            return
        P = np.frombuffer(mm, "<f4", count=verts[1] // 4, offset=H + verts[0]).reshape(-1, 3)
        lo, hi = P.min(0), P.max(0)
        dens = len(P) / max(1.0, float((hi[0] - lo[0]) * (hi[2] - lo[2])))
        for g in ground:
            rows.append([*t, *verts, *g, t[0] + lo[0], t[2] + lo[2], t[0] + hi[0], t[2] + hi[2], dens])

    for m in tok.finditer(head):
        p = m.end()
        if m.group("mat"):  # a block's TRI comes before its material, the tile's Pbase after the blocks
            if m.group("mat")[4:] == b"Surface5.0" and tri:
                ground.append(tri)
            tri = None
        elif m.group("attr"):
            nb, off = struct.unpack_from("<QQ", head, p + 8)
            off &= ds.MASK
            if not 0 < nb <= 1 << 34 or off + nb > len(mm) - H:
                continue
            if m.group("attr")[4:] == b"Pbase":
                verts = (off, nb)
            else:
                tri = (off, nb)
        else:
            tile_done()
            t, verts, tri, ground = struct.unpack_from("<3f", head, p), None, None, []
    tile_done()
    if not rows:  # another file layout: say so instead of keeping an empty index
        raise ValueError(f"{theater}: no base mesh found in the surface5 file (its layout changed?)")
    tiles = np.array(rows, dtype=np.float64)
    f = cache_file(theater)
    f.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(f, tiles=tiles, version=CACHE_VERSION, size=len(mm))
    return tiles


@functools.lru_cache(maxsize=4)
def _tiles(theater: str):
    """(dcs_surface.Surface, tiles array), or None on a PC without this map's terrain."""
    import numpy as np

    import dcs_surface

    surface = dcs_surface.for_theater(theater)
    if surface is None:
        return None
    f = cache_file(theater)
    if f.is_file():
        try:
            with np.load(f) as z:
                if int(z["version"]) == CACHE_VERSION and int(z["size"]) == len(surface.mm):
                    return surface, z["tiles"]
        except (OSError, ValueError, KeyError):
            pass  # unreadable or half-written: scan again
    return surface, build_index(theater, surface)


class Ground:
    """Ground height round a point, from triangles [(n, 3 corners, x z height)] and their level of
    detail (n,): the finest triangle over a point wins."""

    def __init__(self, triangles, detail):
        import numpy as np

        a, e1, e2 = triangles[:, 0], triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
        det = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
        ok = np.abs(det) > 1e-6
        self.a, self.e1, self.e2, self.det, self.detail = a[ok], e1[ok], e2[ok], det[ok], detail[ok]

    @classmethod
    def around(cls, theater: str, x: float, z: float, r: float) -> Optional["Ground"]:
        import numpy as np

        got = _tiles(theater)
        if got is None:
            return None
        surface, tiles = got
        mm, H = surface.mm, surface.H
        near = tiles[(tiles[:, 7] <= x + r) & (tiles[:, 9] >= x - r) & (tiles[:, 8] <= z + r) & (tiles[:, 10] >= z - r)]
        out, detail = [], []
        for tx, ty, tz, poff, pnb, toff, tnb, *_box, dens in near:
            P = np.frombuffer(mm, "<f4", count=int(pnb) // 4, offset=H + int(poff)).reshape(-1, 3)
            tri = np.frombuffer(mm, "<u4", count=int(tnb) // 4, offset=H + int(toff)).reshape(-1, 3)
            if not len(tri) or tri.max() >= len(P):
                continue
            xs, zs = P[:, 0][tri] + tx, P[:, 2][tri] + tz
            k = (xs.max(1) >= x - r) & (xs.min(1) <= x + r) & (zs.max(1) >= z - r) & (zs.min(1) <= z + r)
            if k.any():
                out.append(np.stack([xs[k], zs[k], P[:, 1][tri][k] + ty], -1).astype(np.float64))
                detail.append(np.full(int(k.sum()), dens))
        if not out:
            return None
        return cls(np.concatenate(out), np.concatenate(detail))

    def height(self, x: float, z: float) -> Optional[float]:
        import numpy as np

        px, pz = x - self.a[:, 0], z - self.a[:, 1]
        u = (px * self.e2[:, 1] - pz * self.e2[:, 0]) / self.det
        v = (self.e1[:, 0] * pz - self.e1[:, 1] * px) / self.det
        k = np.nonzero((u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6))[0]
        if not len(k):
            return None
        j = k[np.argmax(self.detail[k])]
        return float(self.a[j, 2] + u[j] * self.e1[j, 2] + v[j] * self.e2[j, 2])


def corners(x: float, z: float, heading_deg: float) -> list[tuple[float, float]]:
    """Front-right, front-left, back-left, back-right of a pad (rc_dress corners)."""
    h = math.radians(heading_deg)
    c, s, a = math.cos(h), math.sin(h), PAD_HALF_M
    return [(x + f * c - r * s, z + f * s + r * c) for f, r in ((a, a), (a, -a), (-a, -a), (-a, a))]


def slope(ground: Ground, x: float, z: float, heading_deg: float) -> Optional[float]:
    """rc_dress groundOk: the larger of the slope along and across the pad (0.05 = 5 %)."""
    h = [ground.height(*p) for p in corners(x, z, heading_deg)]
    if any(v is None for v in h):
        return None
    along = abs((h[0] + h[1]) - (h[2] + h[3])) / 2 / (2 * PAD_HALF_M)
    across = abs((h[0] + h[3]) - (h[1] + h[2])) / 2 / (2 * PAD_HALF_M)
    return max(along, across)


def road_m(net, x: float, z: float, heading_deg: float, within: float = 100.0) -> Optional[float]:
    """Distance from the pad's centre and corners to the nearest road's centreline (None: none near)."""
    hits = [net.nearest(px, pz, within) for px, pz in [(x, z), *corners(x, z, heading_deg)]]
    d = [h["dist"] for h in hits if h]
    return min(d) if d else None


def judge(slope_: Optional[float], road: Optional[float]) -> list[str]:
    """What DCS would refuse the pad for; [] = nothing."""
    out = []
    if slope_ is not None and slope_ > MAX_SLOPE:
        out.append(f"{slope_:.1%} slope")
    if road is not None and road <= ROAD_HALF_M:
        out.append("on a road")
    return out


def check_pads(theater: str, pads: Iterable[tuple[float, float, float]]) -> Optional[list[dict[str, Any]]]:
    """[{slope, road_m, problems}] for pads (x, z, heading deg), or None without the DCS terrain."""
    import rn4

    pads = list(pads)
    if not pads:
        return []
    cx, cz = sum(p[0] for p in pads) / len(pads), sum(p[1] for p in pads) / len(pads)
    reach = max(math.hypot(p[0] - cx, p[1] - cz) for p in pads) + REACH_M
    ground = Ground.around(theater, cx, cz, reach)
    if ground is None:
        return None
    net = rn4.for_theater(theater)
    out = []
    for x, z, h in pads:
        s, r = slope(ground, x, z, h), road_m(net, x, z, h) if net is not None else None
        out.append({"slope": s, "road_m": r, "problems": judge(s, r)})
    return out


def summary(results: Optional[list[dict[str, Any]]]) -> tuple[str, str]:
    """(line for the build report, warning or "")."""
    if results is None:
        return "slope and roads not tested (no DCS terrain here)", ""
    slopes = [r["slope"] for r in results if r["slope"] is not None]
    roads = [r["road_m"] for r in results if r["road_m"] is not None]
    line = (f"steepest pad {max(slopes):.1%} (DCS takes {MAX_SLOPE:.0%})" if slopes else "no ground height here") + (
        f", nearest road {min(roads):.0f} m from a pad's edge" if roads else ", no road near")
    bad = [f"pad {i} {' and '.join(r['problems'])}" for i, r in enumerate(results, 1) if r["problems"]]
    if not bad:
        return line, ""
    return line, (f"DCS will refuse the ground under {len(bad)} of {len(results)} pads: {', '.join(bad)} "
                  f"(limit {MAX_SLOPE:.0%} across a {2 * PAD_HALF_M:.0f} m pad, no road under it). Not moved: "
                  "choose the spot yourself with pad_at (pad_ground.py MAP LAT LON tests one)")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("theater")
    p.add_argument("lat", type=float)
    p.add_argument("lon", type=float)
    p.add_argument("--heading", type=float, default=0.0)
    a = p.parse_args()
    from dcs.mapping import LatLng, Point

    import dcs_charts

    q = Point.from_latlng(LatLng(a.lat, a.lon), dcs_charts.LiteTerrain(a.theater))
    got = check_pads(a.theater, [(q.x, q.y, a.heading)])
    if got is None:
        sys.exit("pad_ground: this map's terrain is not on this PC")
    r = got[0]
    print(f"{'DCS refuses it: ' + ' and '.join(r['problems']) if r['problems'] else 'good ground'} "
          f"[{summary(got)[0]}]")


if __name__ == "__main__":
    main()
