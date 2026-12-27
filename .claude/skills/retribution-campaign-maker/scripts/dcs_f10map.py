"""The DCS map's own F10 "Map" mode vectors (towns, roads, rivers, power lines, rail,
fields, runways...) decoded from the terrain files, as lat/lon GeoJSON: what DCS draws on
its F10 map, not today's world.

    python dcs_f10map.py THEATER [--out FILE.geojson] [--layers Town,Road,River,ELT]
    python dcs_f10map.py THEATER --summary

Where it is: D:\\DCS World\\Mods\\terrains\\<Map>\\Map\\<Name>.sup5 ("landscape5::sup5File",
25-130 MB). Same container as RasterCharts\\rasterCharts.sup5 (dcs_charts.py):
  - header part: node records, each an identity 3x3 + translation (4x4 float matrix: the
    12 floats 1,0,0,0, 0,1,0,0, 0,0,1,0 then tx, ty, tz, 1) followed by a local bounding
    box; then primitive records belonging to the last node seen.
  - primitive record: b"\\x50\\x02\\x00\\x0c" + 5 zero bytes, u64 vertex bytes, 6-byte vertex
    offset, u32 1, u32 len + primitive name ("LINELIST" or "TRI"), u16 code, u16, u32 1,
    u64 index bytes, u64 index offset; then material "Map4.0", u32 len + LAYER NAME (Town,
    Road, River, ELT = power lines, Rail, Field, Runway, Line = contours, MGRS = grid,
    Undef, or empty), then "colorIndex" (a palette index, as text) and a shaderDefine.
  - data part: vertices are float32 (x, 0, z) in metres local to the node, indices are
    u32 (pairs for LINELIST, triples for TRI). Offsets count from the data start, found
    as the first offset where the first records' vertices and indices check out.
World x (north) = tx + x, world z (east) = tz + z; lat/lon through pydcs's projection of
that map. Checked: Caucasus towns, roads, rivers and power lines sit on the satellite
image at Gori; Germany CW's towns are coarse blobs (all of Berlin is one polygon).

What each map has (2026-11-30): Caucasus Town/Road/River/ELT/Runway; Germany CW only
Town (92 coarse) and Road; Persian Gulf Town/Road/ELT; Sinai Town/Road/Rail/River/Field
plus unnamed classes; Syria decodes only ~1% (its data seems split: TODO).
Forest and field cover for the satellite/"Map" texture is NOT here: it is in
Surface\\<Name>.surface5 (mesh blocks named Field, Forest, Lake, Sea, Beach, Road, River,
Runway; 6-67 GB) and buildings/trees are instanced from Scenes\\<Name>.scn5 (1-9 GB);
neither is decoded yet.
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402
from dcs_charts import DCS_FOLDER, dcs_root  # noqa: E402

IDENT12 = struct.pack("<12f", 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0)
REC = b"\x50\x02\x00\x0c\x00\x00\x00\x00\x00"


def sup5_path(theater: str) -> Path:
    d = dcs_root() / "Mods" / "terrains" / DCS_FOLDER[_ret.theater_key(theater)]
    files = [p for p in d.glob("[Mm]ap/*.sup5")]
    if not files:
        sys.exit(f"no Map/*.sup5 under {d}")
    return files[0]


def decode(path: Path) -> tuple[dict[str, list], int]:
    """{"Layer|PRIM|colorIndex": [geometry]} in DCS x/z (each geometry a list of segments
    or triangles, each a list of (x, z)), and the number of records that did not decode."""
    d = path.read_bytes()
    hdr_end = d.rfind(b"colorIndex") + 400
    recs, tx, tz = [], 0.0, 0.0
    for m in re.finditer(re.escape(IDENT12) + b"|" + re.escape(REC), d[:hdr_end]):
        o = m.end()
        if m.group() == IDENT12:
            tx, _, tz = struct.unpack_from("<3f", d, o)
            continue
        vbytes, = struct.unpack_from("<Q", d, o)
        voff = int.from_bytes(d[o + 8:o + 14], "little")
        one, plen = struct.unpack_from("<II", d, o + 14)
        if one != 1 or plen > 16:
            continue
        prim = d[o + 22:o + 22 + plen].decode("latin1")
        p = o + 22 + plen
        ibytes, ioff = struct.unpack_from("<QQ", d, p + 8)
        q = d.find(b"Map4.0", p, p + 80)
        if q < 0:
            continue
        n, = struct.unpack_from("<I", d, q + 6)
        name = d[q + 10:q + 10 + n].decode("latin1")
        k = d.find(b"colorIndex", q, q + 200)
        ln, = struct.unpack_from("<I", d, k + 18)
        ci = d[k + 22:k + 22 + ln].decode("latin1")
        if vbytes < 1e8 and ibytes < 1e8 and voff < len(d) and ioff < len(d):
            recs.append((name, ci, prim, vbytes, voff, ibytes, ioff, tx, tz))

    def is_v(o):
        a, b, c = struct.unpack_from("<3f", d, o)
        return b == 0.0 and abs(a) < 40000 and abs(c) < 40000

    def ok(o, r):
        nv, ni = r[3] // 12, r[5] // 4
        if nv == 0 or ni == 0 or o + r[6] + r[5] > len(d) or o + r[4] + r[3] > len(d):
            return False
        if not all(is_v(o + r[4] + 12 * i) for i in range(min(nv, 4))):
            return False
        return max(struct.unpack_from(f"<{min(ni, 32)}I", d, o + r[6])) < nv

    o = max(m.end() for m in re.finditer(b"VIEW_IN_MAPTEX|NODEFINITIONS", d[:hdr_end + 2000]))
    probe = [recs[0], recs[1], recs[len(recs) // 2]]
    while o < len(d) and not all(ok(o, r) for r in probe):
        o += 1
    base = o
    layers: dict[str, list] = collections.defaultdict(list)
    bad = 0
    for name, ci, prim, vb, vo, ib, io, tx, tz in recs:
        nv, ni = vb // 12, ib // 4
        if base + vo + vb > len(d) or base + io + ib > len(d):
            bad += 1
            continue
        vs = struct.unpack_from(f"<{nv * 3}f", d, base + vo)
        idx = struct.unpack_from(f"<{ni}I", d, base + io)
        if max(idx, default=0) >= nv:
            bad += 1
            continue
        pts = [(tx + vs[3 * i], tz + vs[3 * i + 2]) for i in range(nv)]
        step = 3 if prim == "TRI" else 2
        layers[f"{name or '?'}|{prim}|{ci}"].append(
            [[pts[idx[j + s]] for s in range(step)] for j in range(0, ni - step + 1, step)])
    return layers, bad


def to_geojson(layers: dict[str, list], theater: str, wanted: set[str] | None) -> dict:
    terrain = _ret.load_terrain(theater)
    tr = terrain._point_to_ll_transformer
    feats = []
    for key, geoms in layers.items():
        layer, prim, ci = key.split("|")
        if wanted and layer not in wanted:
            continue
        for g in geoms:
            parts = [[[round(lo, 6), round(la, 6)] for la, lo in (tr.transform(x, z) for x, z in seg)] for seg in g]
            if prim == "TRI":
                geom = {"type": "MultiPolygon", "coordinates": [[p + [p[0]]] for p in parts]}
            else:
                geom = {"type": "MultiLineString", "coordinates": parts}
            feats.append({"type": "Feature", "properties": {"layer": layer, "color": ci}, "geometry": geom})
    return {"type": "FeatureCollection", "features": feats}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("theater")
    p.add_argument("--out", type=Path)
    p.add_argument("--layers", default="Town,Road,River,ELT,Rail,Field,Runway",
                   help="comma-separated layer names ('all' for every layer except MGRS/Line)")
    p.add_argument("--summary", action="store_true")
    a = p.parse_args()
    path = sup5_path(a.theater)
    layers, bad = decode(path)
    print(f"{path}: {sum(len(v) for v in layers.values())} records decoded, {bad} not")
    for k, v in sorted(layers.items(), key=lambda kv: -len(kv[1])):
        print(f"  {len(v):7d} {k}")
    if a.summary:
        return
    wanted = None if a.layers == "all" else set(a.layers.split(","))
    if wanted is None:
        layers = {k: v for k, v in layers.items() if not k.startswith(("MGRS|", "Line|"))}
    out = a.out or (_ret.CONVERTER / "campaigns" / "_f10map" / f"{DCS_FOLDER[_ret.theater_key(a.theater)]}.geojson")
    out.parent.mkdir(parents=True, exist_ok=True)
    gj = to_geojson(layers, a.theater, wanted)
    out.write_text(json.dumps(gj), encoding="utf-8")
    print(f"Wrote {out} ({len(gj['features'])} features)")


if __name__ == "__main__":
    main()
