"""DCS's own road network (the graph AI convoys drive on), read from the map's
roads\\<Map>.rn4 (landscape4::lRoadNetwork): every road edge between two graph nodes with its
centre line. Used to check route points against the roads DCS really routes on and to route
between points along them (better than the painted surface roads: tree-lined lanes, town
streets and airfield roads are in the graph even where the terrain paints no road strip).

    python rn4.py index MAP              build the cache (one scan of the ~3 GB file, ~1-2 min)
    python rn4.py at MAP LAT LON         nearest DCS road edge
    python rn4.py route MAP LAT LON LAT LON   shortest way along DCS roads

Record layout (found by inspection): ... 00 00 80 3f | 06 00 00 00 | 02 | <type u8> | node_a u32 |
node_b u32 | n_attr u32 | n_attr x (u32 len, key, u32 len, value) e.g. oneway=true | count u32 |
count x (x, height, z) f64, then other per-edge data. Records flagged 01 instead of 02 are the
railways (rail_main, rail_branch, ...): not read. The cache
(campaigns\\_tiles\\rn4_<map>.npz) is rebuilt when the file changes (DCS update); never in git.
"""

from __future__ import annotations

import argparse
import heapq
import math
import mmap
import struct
import sys
import time
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402
import dcs_surface  # noqa: E402

SIG = b"\x00\x00\x80\x3f\x06\x00\x00\x00\x02"
CELL = 2000.0
ROAD_ON_M = 25.0      # a route point this close to a DCS road edge is on it
ROAD_NEAR_M = 150.0   # within this: moved onto it; farther: OFF (rerouted along the graph)
#: edge types (the names in the file header, in order). Railways have no edges in this table;
#: trams are left out.
TYPES = ("track_combine", "motorway", "motorway_steep", "viaduct_motorway", "tramway", "primary", "primary_steep",
         "link", "rail_branch", "track", "link_steep", "secondary", "viaduct_primary_10", "viaduct_primary",
         "viaduct_rail_branch_10", "rail_main", "primary_se", "secondary_steep", "viaduct_link_10", "tegel_tunnel",
         "viaduct_link", "viaduct_rail_m", "viaduct_rail_10", "viaduct_rail", "road_tunnel", "rail_tunnel",
         "viaduct_rail_branch", "viaduct_primary_4", "viaduct_primary_5")
NOT_ROAD = {i for i, n in enumerate(TYPES) if "rail" in n or n == "tramway"}
#: node ids that are no real junction join roads all over the map (Germany CW: 0xFFFFFFFF = "no
#: node", and 14672 with 1,346 edges), so a route "teleported" from one airfield to another
#: through them. A node whose edge ends lie farther apart than this is not a junction.
NODE_SPREAD_M = 2000.0
#: edges overshoot their junction (Germany CW: 45 m median, 167 m at the 90th percentile):
#: stitched as they are, a way runs back and forth at each one and measures ~50 % too long
JOIN_M = 450.0
#: a connected piece of the graph with fewer nodes than this is an island (an airfield's own roads)
ISLAND_NODES = 3000
#: length factors for route(main_roads=True): convoys keep to the main roads (all >= 1)
MAIN_FACTOR = {"secondary": 1.2, "secondary_steep": 1.2, "link": 1.1, "link_steep": 1.1, "track": 2.5,
               "track_combine": 2.5}


def rn4_path(theater: str) -> Optional[Path]:
    from dcs_charts import DCS_FOLDER, dcs_root

    d = dcs_root() / "Mods" / "terrains" / DCS_FOLDER[_ret.theater_key(theater)] / "roads"
    files = sorted(d.glob("*.rn4")) if d.is_dir() else []
    return max(files, key=lambda f: f.stat().st_size) if files else None


def cache_path(theater: str) -> Path:
    from dcs_charts import DCS_FOLDER

    return _ret.CONVERTER / "campaigns" / "_tiles" / f"rn4_{DCS_FOLDER[_ret.theater_key(theater)]}.npz"


def build_index(theater: str, quiet: bool = False) -> Path:
    import numpy as np

    src = rn4_path(theater)
    if src is None:
        raise FileNotFoundError(f"no roads\\*.rn4 for {theater}")
    t0 = time.time()
    f = open(src, "rb")
    mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    size = len(mm)
    na, nb, ty, off = [], [], [], [0]
    chunks = []
    k = 0
    n_bad = 0
    unpack = struct.unpack_from
    while True:
        k = mm.find(SIG, k + 1)
        if k < 0:
            break
        t = mm[k + 9]
        a, b, n_attr = unpack("<III", mm, k + 10)
        q = k + 22
        if n_attr > 8:
            n_bad += 1
            continue
        for _ in range(n_attr):  # key/value strings, e.g. "oneway" = "true" (ramps, links)
            ln = unpack("<I", mm, q)[0]
            q += 4 + ln
            ln = unpack("<I", mm, q)[0]
            q += 4 + ln
        cnt = unpack("<I", mm, q)[0]
        q += 4
        if not 2 <= cnt <= 20000 or q + 24 * cnt > size:
            n_bad += 1
            continue
        v = np.frombuffer(mm, "<f8", count=cnt * 3, offset=q).reshape(-1, 3)
        xz = v[:, [0, 2]]
        if not np.isfinite(xz).all() or np.abs(xz).max() > 5e6:
            n_bad += 1
            continue
        chunks.append(xz.astype(np.float32))
        na.append(a)
        nb.append(b)
        ty.append(t)
        off.append(off[-1] + cnt)
        k = q + 24 * cnt - 1
        if not quiet and len(na) % 200000 == 0:
            print(f"  {len(na)} edges, {k / size:.0%}", flush=True)
    pts = np.concatenate(chunks) if chunks else np.zeros((0, 2), np.float32)
    out = cache_path(theater)
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, pts=pts, off=np.array(off, np.int64), a=np.array(na, np.uint32),
                        b=np.array(nb, np.uint32), t=np.array(ty, np.uint8),
                        src=np.array([str(src), str(size)]))
    if not quiet:
        print(f"{theater}: {len(na)} road edges, {len(pts)} points ({n_bad} skipped) in {time.time() - t0:.0f} s "
              f"-> {out}")
    return out


class RoadNet:
    def __init__(self, theater: str):
        import numpy as np

        cp = cache_path(theater)
        try:
            src = rn4_path(theater)
        except SystemExit:  # no DCS install
            src = None
        if src is None:
            # no DCS here: the road graph exported on the PC (tiles_export.py), if committed
            import tiles_export

            cp = tiles_export.rn4_file(theater)
            if not cp.is_file():
                raise FileNotFoundError("no rn4")
            z = np.load(cp)
        elif cp.is_file():
            z = np.load(cp)
            if str(z["src"][1]) != str(src.stat().st_size):
                z = None
        else:
            z = None
        if z is None:
            build_index(theater, quiet=True)
            z = np.load(cp)
        self.pts, self.off, self.a, self.b, self.t = z["pts"], z["off"], z["a"], z["b"], z["t"]
        # segment arrays: start point index of every segment, and its edge (roads only)
        n = len(self.pts)
        last = np.zeros(n, bool)
        last[self.off[1:] - 1] = True
        seg = np.nonzero(~last)[0]  # segment i: pts[i] -> pts[i+1]
        seg_edge = np.searchsorted(self.off, seg, side="right") - 1
        keep = ~np.isin(self.t[seg_edge], list(NOT_ROAD))
        self.seg, self.seg_edge = seg[keep], seg_edge[keep]
        mid = (self.pts[self.seg] + self.pts[self.seg + 1]) / 2
        key = np.floor(mid / CELL).astype(np.int64)
        self._key = key[:, 0] * 100000 + key[:, 1]
        order = np.argsort(self._key, kind="stable")
        self._order = order
        self._sorted = self._key[order]
        self._adj = None
        self._elen = None

    def _segs_near(self, x: float, z: float, r: float):
        import numpy as np

        out = []
        for cx in range(int(math.floor((x - r - CELL / 2) / CELL)), int(math.floor((x + r + CELL / 2) / CELL)) + 1):
            for cz in range(int(math.floor((z - r - CELL / 2) / CELL)), int(math.floor((z + r + CELL / 2) / CELL)) + 1):
                k = cx * 100000 + cz
                lo = np.searchsorted(self._sorted, k, "left")
                hi = np.searchsorted(self._sorted, k, "right")
                if hi > lo:
                    out.append(self._order[lo:hi])
        return np.concatenate(out) if out else np.zeros(0, np.int64)

    def nearest(self, x: float, z: float, within: float = 300.0, avoid=None) -> Optional[dict[str, Any]]:
        """{dist, x, z, edge, seg (point index), t (0..1 along the segment)} of the nearest road
        (not one of the edges in `avoid`)."""
        import numpy as np

        ss = self._segs_near(x, z, within)
        if avoid:
            ss = ss[~np.isin(self.seg_edge[ss], list(avoid))]
        if len(ss) == 0:
            return None
        i = self.seg[ss]
        p, q = self.pts[i].astype(np.float64), self.pts[i + 1].astype(np.float64)
        d = q - p
        L2 = (d * d).sum(1)
        L2[L2 == 0] = 1e-9
        t = np.clip(((x - p[:, 0]) * d[:, 0] + (z - p[:, 1]) * d[:, 1]) / L2, 0, 1)
        cx, cz = p[:, 0] + t * d[:, 0], p[:, 1] + t * d[:, 1]
        dist = np.hypot(cx - x, cz - z)
        j = int(dist.argmin())
        if dist[j] > within:
            return None
        return {"dist": float(dist[j]), "x": float(cx[j]), "z": float(cz[j]), "edge": int(self.seg_edge[ss[j]]),
                "seg": int(i[j]), "t": float(t[j])}

    def _edge_lengths(self):
        import numpy as np

        if self._elen is None:
            p = self.pts.astype(np.float64)
            cum = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
            self._elen = cum[self.off[1:] - 1] - cum[self.off[:-1]]
        return self._elen

    def edge_len(self, e: int) -> float:
        return float(self._edge_lengths()[e])

    def _graph(self):
        """Edge ends sorted by node: (node ids, node at the other end, edge), without railways,
        self-loops and the ids that are no real junction (NODE_SPREAD_M)."""
        import numpy as np

        if self._adj is None:
            a, b = self.a.astype(np.int64), self.b.astype(np.int64)
            e = np.nonzero((a != b) & ~np.isin(self.t, list(NOT_ROAD)))[0]
            node = np.concatenate([a[e], b[e]])
            other = np.concatenate([b[e], a[e]])
            edge = np.concatenate([e, e])
            pos = np.concatenate([self.pts[self.off[e]], self.pts[self.off[e + 1] - 1]]).astype(np.float64)
            o = np.argsort(node, kind="stable")
            node, other, edge, pos = node[o], other[o], edge[o], pos[o]
            st = np.concatenate([[0], np.nonzero(np.diff(node))[0] + 1])
            spread = np.hypot(*(np.maximum.reduceat(pos, st) - np.minimum.reduceat(pos, st)).T)
            bad = node[st][spread > NODE_SPREAD_M]
            keep = ~np.isin(node, bad) & ~np.isin(other, bad)
            self._adj = (node[keep], other[keep], edge[keep])
        return self._adj

    def _neighbours(self, n: int):
        """[(node, edge)] one road edge away from node n."""
        import numpy as np

        node, other, edge = self._graph()
        lo, hi = np.searchsorted(node, n, "left"), np.searchsorted(node, n, "right")
        return zip(other[lo:hi].tolist(), edge[lo:hi].tolist())

    def _anchor(self, x: float, z: float, within: float) -> Optional[dict[str, Any]]:
        """The nearest road that belongs to the connected network: an airfield's service roads
        are islands in the graph (Lubeck, Wittstock, Damgarten...), no way leads off them. Falls
        back to the nearest road when everything within reach is an island."""
        avoid: set[int] = set()
        first = None
        for _ in range(40):
            s = self.nearest(x, z, within, avoid)
            if s is None:
                return first
            first = first or s
            edges = self._island(s["edge"])
            if edges is None:
                return s
            avoid |= edges
        return first

    def _island(self, edge: int) -> Optional[set[int]]:
        """The edges of the cut-off piece of the graph this edge is in; None when it is in the
        connected network (ISLAND_NODES or more)."""
        seen = {int(self.a[edge]), int(self.b[edge])}
        todo, edges = list(seen), {edge}
        while todo and len(seen) < ISLAND_NODES:
            for m, e in self._neighbours(todo.pop()):
                edges.add(e)
                if m not in seen:
                    seen.add(m)
                    todo.append(m)
        return None if len(seen) >= ISLAND_NODES else edges

    def _edge_pts(self, e: int, reverse: bool = False) -> list[tuple[float, float]]:
        p = [(float(x), float(z)) for x, z in self.pts[self.off[e]:self.off[e + 1]]]
        return p[::-1] if reverse else p

    def route(self, ax: float, az: float, bx: float, bz: float, snap_m: float = 300.0,
              max_factor: float = 3.0, main_roads: bool = False) -> Optional[list[tuple[float, float]]]:
        """Shortest way along DCS road edges from the road nearest A to the road nearest B,
        [(x, z), ...], or None. Dijkstra over the node graph (A* with the straight line).
        main_roads: prefer motorways and main roads over lanes and tracks (MAIN_FACTOR)."""
        sa, sb = self.nearest(ax, az, snap_m), self.nearest(bx, bz, snap_m)
        if sa is None or sb is None:
            return None
        own = self._island(sa["edge"])
        if own is None or sb["edge"] not in own:  # a way inside one airfield stays there
            sa, sb = self._anchor(ax, az, snap_m), self._anchor(bx, bz, snap_m)
        if sa["edge"] == sb["edge"]:
            e = sa["edge"]
            p = self._edge_pts(e)
            i0, i1 = sa["seg"] - self.off[e], sb["seg"] - self.off[e]
            if (i0, sa["t"]) <= (i1, sb["t"]):
                return [(sa["x"], sa["z"])] + p[i0 + 1:i1 + 1] + [(sb["x"], sb["z"])]
            return [(sa["x"], sa["z"])] + p[i1 + 1:i0 + 1][::-1] + [(sb["x"], sb["z"])]
        elen = self._edge_lengths()
        factor = [MAIN_FACTOR.get(n, 1.0) if main_roads else 1.0 for n in TYPES] + [1.0] * 256
        ea, eb = sa["edge"], sb["edge"]
        pa, pb = self._edge_pts(ea), self._edge_pts(eb)
        ia, ib = sa["seg"] - self.off[ea], sb["seg"] - self.off[eb]

        def part(pp, i, t, toward_start):
            """length from the snap point along its edge to the start / end node"""
            x0, z0 = pp[i]
            x1, z1 = pp[i + 1]
            sx, sz = x0 + t * (x1 - x0), z0 + t * (z1 - z0)
            if toward_start:
                way = [(sx, sz)] + pp[:i + 1][::-1]
            else:
                way = [(sx, sz)] + pp[i + 1:]
            return way, sum(math.hypot(q[0] - p[0], q[1] - p[1]) for p, q in zip(way, way[1:]))

        starts = {}
        for toward, node in ((True, int(self.a[ea])), (False, int(self.b[ea]))):
            way, L = part(pa, ia, sa["t"], toward)
            if node not in starts or L < starts[node][0]:
                starts[node] = (L, way)
        ends = {}
        for toward, node in ((True, int(self.a[eb])), (False, int(self.b[eb]))):
            way, L = part(pb, ib, sb["t"], toward)
            if node not in ends or L < ends[node][0]:
                ends[node] = (L, way[::-1])
        node_xy = {}

        def nxy(n):
            return node_xy.get(n)

        for n, (L, way) in starts.items():
            node_xy[n] = way[-1]
        gx, gz = sb["x"], sb["z"]
        straight = math.hypot(gx - sa["x"], gz - sa["z"])
        limit = max_factor * straight + 3000
        best = {n: L for n, (L, _) in starts.items()}
        came: dict[int, tuple[int, int]] = {}
        heap = [(L + math.hypot(node_xy[n][0] - gx, node_xy[n][1] - gz), L, n) for n, L in best.items()]
        heapq.heapify(heap)
        goal, goal_cost = None, float("inf")
        while heap:
            f_, g, n = heapq.heappop(heap)
            if f_ >= goal_cost or g > limit:
                break
            if g > best.get(n, 1e18):
                continue
            if n in ends and g + ends[n][0] < goal_cost:
                goal, goal_cost = n, g + ends[n][0]
            for m, e in self._neighbours(n):
                ng = g + float(elen[e]) * factor[int(self.t[e])]
                if ng < best.get(m, 1e18):
                    best[m] = ng
                    came[m] = (n, e)
                    # node m's position: the far end of edge e
                    pts = self.pts[self.off[e]:self.off[e + 1]]
                    mx, mz = (pts[-1] if int(self.b[e]) == m else pts[0])
                    node_xy[m] = (float(mx), float(mz))
                    heapq.heappush(heap, (ng + math.hypot(mx - gx, mz - gz), ng, m))
        if goal is None:
            return None
        chain = []
        n = goal
        while n in came:
            p, e = came[n]
            chain.append((e, int(self.b[e]) == n))  # edge walked a->b if it ends at n via b
            n = p
        chain.reverse()
        out = list(starts[n][1])
        for e, forward in chain:
            out = _join(out, self._edge_pts(e, reverse=not forward))
        return _join(out, ends[goal][1])


def _join(p: list, q: list) -> list:
    """Way p followed by q, both cut where they come closest near the junction (their ends
    overshoot it: JOIN_M), so the way does not run back and forth there."""
    def near(w, backwards):
        idx, L = [], 0.0
        order = range(len(w) - 1, -1, -1) if backwards else range(len(w))
        last = None
        for i in order:
            if last is not None:
                L += math.hypot(w[i][0] - w[last][0], w[i][1] - w[last][1])
            idx.append(i)
            last = i
            if L > JOIN_M:
                break
        return idx

    if not p or not q:
        return p + q
    best = (float("inf"), len(p) - 1, 0)
    for i in near(p, True):
        for j in near(q, False):
            d = math.hypot(p[i][0] - q[j][0], p[i][1] - q[j][1])
            # the least walking: the gap plus nothing gained by keeping an overshoot
            if d < best[0] - 1.0:
                best = (d, i, j)
    _d, i, j = best
    return p[:i + 1] + q[j:]


def _resample(path: list, k: int) -> list:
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


def _keys(entry: dict) -> dict:
    return {"start": "dcs_start" if entry.get("dcs_start") else "start",
            "end": "dcs_end" if entry.get("dcs_end") else "end",
            "via": "dcs_via" if entry.get("dcs_via") is not None else "via",
            "spawn_from": "spawn_from", "spawn_to": "spawn_to"}


def check_route_points(net: RoadNet, entry: dict[str, Any], terrain) -> dict[str, Any]:
    """Road check of one <id>.roads.json route against DCS's road graph: on / near / off."""
    from dcs.mapping import LatLng, Point

    counts: dict[str, int] = {}
    pts = []
    for where, i, la, lo in dcs_surface.route_points(entry):
        p = Point.from_latlng(LatLng(la, lo), terrain)
        hit = net.nearest(p.x, p.y, ROAD_NEAR_M)
        d = hit["dist"] if hit else float("inf")
        state = "on" if d <= ROAD_ON_M else "near" if d <= ROAD_NEAR_M else "off"
        counts[state] = counts.get(state, 0) + 1
        if state != "on":
            pts.append({"where": where, "i": i, "lat": round(la, 5), "lon": round(lo, 5), "state": state,
                        "dist_m": None if d == float("inf") else round(d)})
    return {"counts": counts, "points": pts, "n": sum(counts.values())}


def snap_route(net: RoadNet, entry: dict[str, Any], terrain) -> list[list]:
    """Moves every route point NEAR a DCS road edge (ROAD_ON_M..ROAD_NEAR_M) onto it, in place.
    Returns [[where, i, old lat, old lon, new lat, new lon, metres]]."""
    from dcs.mapping import LatLng, Point

    keys = _keys(entry)
    out = []
    for where, i, la, lo in dcs_surface.route_points(entry):
        p = Point.from_latlng(LatLng(la, lo), terrain)
        hit = net.nearest(p.x, p.y, ROAD_NEAR_M)
        if hit is None or hit["dist"] <= ROAD_ON_M:
            continue
        q = Point(hit["x"], hit["z"], terrain).latlng()
        new = [round(q.lat, 6), round(q.lng, 6)]
        key = keys[where]
        if where in ("start", "end"):
            entry[key] = new + list(entry[key][2:])
        else:
            entry[key][i] = new + list(entry[key][i][2:])
        out.append([where, i, round(la, 6), round(lo, 6), new[0], new[1], round(hit["dist"])])
    return out


def reroute_off(net: RoadNet, entry: dict[str, Any], terrain) -> list[dict[str, Any]]:
    """Route points OFF the DCS roads (no edge within ROAD_NEAR_M) are replaced, run by run, by
    points along the shortest DCS road between their on-road neighbours (the way DCS itself
    will drive; same spacing, refused beyond 3x the straight line + 3 km). An off run at the
    end of a convoy spawn is cut; an off route end moves to the nearest road within 1 km."""
    from dcs.mapping import LatLng, Point

    def xy(p):
        q = Point.from_latlng(LatLng(float(p[0]), float(p[1])), terrain)
        return q.x, q.y

    def ll(x, z):
        q = Point(x, z, terrain).latlng()
        return [round(q.lat, 6), round(q.lng, 6)]

    def off(p):
        x, z = xy(p)
        return net.nearest(x, z, ROAD_NEAR_M) is None

    keys = _keys(entry)
    changes = []
    seqs = []
    if entry.get(keys["start"]) and entry.get(keys["end"]):
        seqs.append(("route", [entry[keys["start"]]] + list(entry.get(keys["via"]) or []) + [entry[keys["end"]]]))
    for key in ("spawn_from", "spawn_to"):
        if entry.get(key):
            seqs.append((key, list(entry[key])))
    for name, pts in seqs:
        flags = [off(p) for p in pts]
        if not any(flags):
            continue
        new, i = [], 0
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
                if name == "route":
                    for p in run:
                        x, z = xy(p)
                        hit = net.nearest(x, z, 2000)
                        new.append(ll(hit["x"], hit["z"]) + list(p[2:]) if hit else p)
                        if hit:
                            changes.append({"where": name, "kind": "moved", "m": round(hit["dist"])})
                elif j == len(pts) and len(new) >= 3:
                    changes.append({"where": name, "kind": "cut", "n": len(run)})
                else:
                    new += run
                i = j
                continue
            (ax, az), (bx, bz) = xy(new[-1]), xy(pts[j])
            path = net.route(ax, az, bx, bz)
            straight = math.hypot(bx - ax, bz - az)
            plen = sum(math.hypot(q[0] - p[0], q[1] - p[1]) for p, q in zip(path, path[1:])) if path else 0
            if path and len(path) > 1 and plen <= 3 * straight + 3000:
                k = max(1, round(len(run) * plen / max(straight, 1.0)))
                k = min(k, max(1, int(plen // 40)))
                new += [ll(x, z) for x, z in _resample(path, k)]
                changes.append({"where": name, "kind": "rerouted", "n": len(run), "k": k, "road_m": round(plen)})
            else:
                new += run
                changes.append({"where": name, "kind": "left", "n": len(run),
                                "why": "no DCS road link" if not path else f"detour {plen / max(straight, 1):.1f}x"})
            i = j
        if name == "route":
            entry[keys["start"]], entry[keys["end"]] = new[0], new[-1]
            entry[keys["via"]] = new[1:-1]
        else:
            entry[name] = new
    # a convoy spawn with points still off the graph: draw it again along the DCS roads, from its
    # route end back toward the base (where the old line ended), same length, a point every ~150 m
    for key, end_key in (("spawn_from", keys["start"]), ("spawn_to", keys["end"])):
        sp = entry.get(key)
        if not sp or len(sp) < 2 or not entry.get(end_key) or not any(off(p) for p in sp):
            continue
        (ex, ez), (tx, tz) = xy(entry[end_key]), xy(sp[-1])
        old_len = sum(math.hypot(*(a - b for a, b in zip(xy(q), xy(p)))) for p, q in zip(sp, sp[1:]))
        old_len += math.hypot(*(a - b for a, b in zip(xy(sp[0]), (ex, ez))))
        tgt = net._anchor(tx, tz, 5000)
        path = net.route(ex, ez, tgt["x"], tgt["z"]) if tgt else None
        if not path or len(path) < 2:
            changes.append({"where": key, "kind": "left", "n": len(sp), "why": "no DCS road toward the base"})
            continue
        cum = [0.0]
        for (a, b), (c, d) in zip(path, path[1:]):
            cum.append(cum[-1] + math.hypot(c - a, d - b))
        L = min(cum[-1], max(old_len, 1500.0))
        n_pts = max(2, int(L // 150))
        out, j = [], 0
        for i in range(n_pts):
            t = 100.0 + (L - 100.0) * i / max(1, n_pts - 1)  # never ON the route end (Retribution divides by it)
            while j < len(cum) - 2 and cum[j + 1] < t:
                j += 1
            u = (t - cum[j]) / ((cum[j + 1] - cum[j]) or 1e-9)
            (a, b), (c, d) = path[j], path[j + 1]
            out.append(ll(a + u * (c - a), b + u * (d - b)))
        entry[key] = out
        changes.append({"where": key, "kind": "redrawn", "n": len(out), "road_m": round(L)})
    return changes


def summary_line(chk: dict[str, Any]) -> str:
    c = chk["counts"]
    return (f"{c.get('on', 0)}/{chk['n']} on DCS roads (<{ROAD_ON_M:.0f} m of the road graph), {c.get('near', 0)} "
            f"near (<{ROAD_NEAR_M:.0f} m), {c.get('off', 0)} off")


_NETS: dict[str, Any] = {}


def for_theater(theater: str) -> Optional[RoadNet]:
    key = _ret.theater_key(theater)
    if key not in _NETS:
        try:
            _NETS[key] = RoadNet(key)
        except (Exception, SystemExit):  # noqa: BLE001 - no DCS (dcs_root exits) / no rn4 / unknown format
            _NETS[key] = None
    return _NETS[key]


def main() -> None:
    import dcs_charts
    from dcs.mapping import LatLng, Point

    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("index")
    s.add_argument("theater")
    s = sub.add_parser("at")
    s.add_argument("theater")
    s.add_argument("lat", type=float)
    s.add_argument("lon", type=float)
    s = sub.add_parser("route")
    s.add_argument("theater")
    s.add_argument("coords", type=float, nargs=4)
    a = p.parse_args()
    if a.cmd == "index":
        build_index(a.theater)
        return
    net = RoadNet(_ret.theater_key(a.theater))
    lt = dcs_charts.LiteTerrain(a.theater)
    if a.cmd == "at":
        q = Point.from_latlng(LatLng(a.lat, a.lon), lt)
        print(net.nearest(q.x, q.y, 2000))
    else:
        A = Point.from_latlng(LatLng(a.coords[0], a.coords[1]), lt)
        B = Point.from_latlng(LatLng(a.coords[2], a.coords[3]), lt)
        r = net.route(A.x, A.y, B.x, B.y)
        if r is None:
            print("no road route")
            return
        L = sum(math.hypot(q[0] - p_[0], q[1] - p_[1]) for p_, q in zip(r, r[1:]))
        print(f"{L / 1000:.1f} km along DCS roads ({len(r)} points; straight {math.hypot(B.x - A.x, B.y - A.y) / 1000:.1f} km)")


if __name__ == "__main__":
    main()
