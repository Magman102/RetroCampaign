"""Slimmed DCS map layers for computers without DCS (the cloud), made on the PC that has DCS.

    python tiles_export.py MAP [--spec SPEC | --bbox S W N E] [--mpp 16]     surface + roads
    python tiles_export.py MAP --only rn4                                     roads only
    python tiles_export.py info MAP                                           what is committed

Without DCS the tools fell back to the terrain-geodata export: 100 m land cover that overstates
towns, and main roads only (ideas Doc 2026-12-29, idea "cloud builds that match PC builds").
This writes, from the PC's own DCS terrain:
  - data/tiles/surface_<Map>.npz: the DCS terrain layers (dcs_surface: town, forest, water,
    roads, rail, open ground) as class cells of 2,048 m at `--mpp` metres a pixel (16 m: about
    1-2 KB a cell compressed), and ground heights every 500 m. Downsampled so that a pixel is
    town / forest / water when any of its 4 m pixels was (a placement check stays as strict as
    on the PC; it can only be stricter).
  - data/tiles/rn4_<Map>.npz: DCS's road graph (rn4.py), roads only (no rail), cut to the area.
Commit both. dcs_surface.SurfaceTiles and rn4.RoadNet read them where the map's own surface5 /
rn4 files are missing; site_check, pad_site, layers and roads.py then place and route as on
the PC (16 m instead of 4 m pixels). The PC itself never reads them.

The area: a spec's bases and objectives + 40 km (--spec), a box (--bbox), or every airfield of
the map + 30 km (default; Germany CW about 30-60 MB at 16 m).
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data" / "tiles"
CELL_M = 2048.0
HEIGHT_STEP_M = 500.0


def surface_file(theater: str) -> Path:
    return DATA / f"surface_{_ret.THEATERS[_ret.theater_key(theater)]}.npz"


def rn4_file(theater: str) -> Path:
    return DATA / f"rn4_{_ret.THEATERS[_ret.theater_key(theater)]}.npz"


def area_box(a) -> tuple[float, float, float, float]:
    """(x0, x1, z0, z1) in DCS metres."""
    import scenery

    if a.spec or a.bbox:
        if not a.spec:
            a.spec = None
        _t, box = scenery.dump_box(a)
        return box
    return scenery.map_box(a.theater, 30.0)


def downsample(cell, k: int):
    """A class cell at k times the pixel size: town / forest / water win over road / rail, those
    over open ground (any 4 m pixel of a blocker makes the coarse pixel a blocker)."""
    import numpy as np

    import dcs_surface as ds

    n = cell.shape[0] // k
    blocks = cell[:n * k, :n * k].reshape(n, k, n, k).transpose(0, 2, 1, 3).reshape(n, n, k * k)
    out = np.full((n, n), ds.OPEN, np.uint8)
    for cls in (ds.NONE, ds.RAIL, ds.ROAD, ds.FOREST, ds.TOWN, ds.WATER):  # later wins
        if cls == ds.NONE:
            out[(blocks == ds.NONE).all(-1)] = ds.NONE
        else:
            out[(blocks == cls).any(-1)] = cls
    return out


def export_surface(theater: str, box, mpp: float) -> Path:
    import numpy as np

    import dcs_surface

    srf = dcs_surface.for_theater(theater)
    if srf is None:
        sys.exit(f"no DCS terrain layers for {theater} on this computer (dcs_surface: no surface5)")
    x0, x1, z0, z1 = box
    k = int(round(mpp / 4.0))
    cxs = range(int(math.floor(x0 / CELL_M)), int(math.floor(x1 / CELL_M)) + 1)
    czs = range(int(math.floor(z0 / CELL_M)), int(math.floor(z1 / CELL_M)) + 1)
    cells, cx_l, cz_l = [], [], []
    total = len(cxs) * len(czs)
    for i, cx in enumerate(cxs):
        for cz in czs:
            c = srf._cell(cx, cz, 4.0)
            d = downsample(c, k)
            if (d == dcs_surface.NONE).all():
                continue
            cells.append(d)
            cx_l.append(cx)
            cz_l.append(cz)
        print(f"  {(i + 1) * len(czs)}/{total} cells", end="\r", flush=True)
    hx = np.arange(x0, x1 + 1, HEIGHT_STEP_M)
    hz = np.arange(z0, z1 + 1, HEIGHT_STEP_M)
    heights = np.full((len(hx), len(hz)), np.nan, np.float32)
    for i, x in enumerate(hx):
        for j, z in enumerate(hz):
            h = srf.height_at(float(x), float(z), HEIGHT_STEP_M / 2)
            if h is not None:
                heights[i, j] = h
    out = surface_file(theater)
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, cells=np.array(cells, np.uint8), cx=np.array(cx_l, np.int32), cz=np.array(cz_l, np.int32),
                        mpp=np.array(mpp), cell_m=np.array(CELL_M), hx0=np.array(x0), hz0=np.array(z0),
                        hstep=np.array(HEIGHT_STEP_M), heights=heights.astype(np.float16),
                        version=np.array(dcs_surface.SurfaceTiles.VERSION))
    print(f"\n{len(cells)} cells at {mpp:g} m + {heights.size} heights -> {out} ({out.stat().st_size / 1e6:.1f} MB)")
    return out


def export_rn4(theater: str, box) -> Path:
    import numpy as np

    import rn4

    src = rn4.cache_path(theater)
    if rn4.rn4_path(theater) is None:
        sys.exit(f"no DCS road graph for {theater} on this computer (rn4: no roads/*.rn4)")
    if not src.is_file():
        rn4.build_index(theater)
    z = np.load(src)
    pts, off, a, b, t = z["pts"], z["off"], z["a"], z["b"], z["t"]
    x0, x1, z0, z1 = box
    keep_pts, keep_off, ka, kb, kt = [], [0], [], [], []
    for e in range(len(off) - 1):
        if int(t[e]) in rn4.NOT_ROAD:
            continue
        seg = pts[off[e]:off[e + 1]]
        if not ((seg[:, 0] >= x0) & (seg[:, 0] <= x1) & (seg[:, 1] >= z0) & (seg[:, 1] <= z1)).any():
            continue
        keep_pts.append(seg)
        keep_off.append(keep_off[-1] + len(seg))
        ka.append(a[e])
        kb.append(b[e])
        kt.append(t[e])
    out = rn4_file(theater)
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, pts=np.concatenate(keep_pts) if keep_pts else np.zeros((0, 2), np.float32),
                        off=np.array(keep_off, np.int64), a=np.array(ka, np.uint32), b=np.array(kb, np.uint32),
                        t=np.array(kt, np.uint8), src=np.array(["tiles_export", "0"]))
    print(f"{len(ka)} road edges -> {out} ({out.stat().st_size / 1e6:.1f} MB)")
    return out


def info(theater: str) -> None:
    import numpy as np

    for f in (surface_file(theater), rn4_file(theater)):
        if not f.is_file():
            print(f"{f.name}: not made (run this script on the PC with DCS)")
            continue
        z = np.load(f)
        if "cells" in z.files:
            print(f"{f.name}: {len(z['cx'])} cells at {float(z['mpp']):g} m, heights {z['heights'].shape}, "
                  f"{f.stat().st_size / 1e6:.1f} MB")
        else:
            print(f"{f.name}: {len(z['a'])} road edges, {f.stat().st_size / 1e6:.1f} MB")


def main() -> None:
    if len(sys.argv) > 2 and sys.argv[1] == "info":
        info(sys.argv[2])
        return
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("theater")
    p.add_argument("--spec")
    p.add_argument("--bbox", type=float, nargs=4, metavar=("S", "W", "N", "E"))
    p.add_argument("--margin-km", type=float, default=40.0)
    p.add_argument("--mpp", type=float, default=16.0, help="pixel size of the committed cells (4, 8, 16 or 32 m)")
    p.add_argument("--only", choices=("surface", "rn4"))
    a = p.parse_args()
    box = area_box(a)
    if a.only != "rn4":
        export_surface(a.theater, box, a.mpp)
    if a.only != "surface":
        export_rn4(a.theater, box)


if __name__ == "__main__":
    main()
