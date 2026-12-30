"""Repairs to a campaign's theater before Retribution generates the game.

Fronts too close together become one (`merge_close_fronts`), and two things some
campaigns leave out, which the server campaign needs:

* Supply routes. Air-only campaigns (WRL "Battle for Syria North") connect no bases
  at all, so Retribution creates no front line, no ground units and no convoys.
  `add_missing_links` connects neighbouring land bases with straight routes where
  the ground between them is clear, so the usual rules apply from there on.
* Helipads. A FOB without pads can base no helicopters and gets no airwing.
  `add_fob_pads` gives such a FOB a row of pads.

All run on the theater before GameGenerator, so everything Retribution derives
from them (front lines, starting ground units, stances, squadrons) is its own work.

"Clear" is judged with Retribution's landmap, the only terrain knowledge available
outside DCS: no part of the line over sea, and only a limited share inside the
landmap's exclusion zones (mountains, forests, towns). It is not an elevation check.
"""

from __future__ import annotations

import logging
import math
from typing import Any, Optional

log = logging.getLogger("ret2dcs")

MAX_LINK_KM = 90.0  # longer than this is not a neighbour
MAX_LONE_KM = 45.0  # reach of the fallback link for a base that got none
BYPASS_SHARE = 0.8
FAN_ANGLE_DEG = 30.0  # two links from one base closer than this in bearing: keep the shorter
SAMPLE_M = 250.0
MAX_SEA_M = 400.0  # a river or a harbour basin, not a bay
MAX_EXCLUDED_SHARE = 0.45  # of the line inside exclusion zones
MAX_EXCLUDED_RUN_M = 9000.0  # one unbroken stretch of exclusion zone (a ridge)
ROUTE_STEP_M = 1.0e9  # two points: DCS finds the road between them itself

MERGE_KM = 30.0  # two fronts closer than this are one battle (merge_close_fronts)
MERGE_KEY = "retrocampaign_merge_fronts_km"  # campaign yaml: another distance, 0 = leave them

PAD_COUNT = 4
PAD_SPACING_M = 60.0
PAD_OFFSET_M = 180.0

#: The owner's FARP/FOB (farpfobexample.miz, 2026-11-30): six single helipads in two
#: rows of three facing each other, 38 m apart; 40.5 m between the pads of a row.
#: (forward m, right m, relative heading deg) in the frame of the pad site; the same
#: layout as the runtime's (rc_dress PAD_LAYOUT).
PAD_LAYOUT = (
    (-19.0, 40.5, 0.0), (-19.0, 0.0, 0.0), (-19.0, -40.5, 0.0),
    (19.0, 0.0, 180.0), (19.0, 40.5, 180.0), (19.0, -40.5, 180.0),
)
#: How far the layout may move from where the campaign put its pads (m), nearest first.
PAD_SEARCH_M = (0.0, 40.0, 80.0, 120.0, 160.0, 200.0, 250.0, 300.0)


def _is_land_base(cp: Any) -> bool:
    from game.theater.controlpoint import Airfield, Fob

    return isinstance(cp, (Airfield, Fob))


def _line_report(theater: Any, a: Any, b: Any) -> dict[str, float]:
    """Lengths (m) of the straight line a-b over sea and inside exclusion zones."""
    from dcs.mapping import Point

    length = a.position.distance_to_point(b.position)
    steps = max(2, int(length / SAMPLE_M))
    sea = excluded = run = longest = 0.0
    step = length / steps
    for i in range(1, steps):
        t = i / steps
        p = Point(
            a.position.x + (b.position.x - a.position.x) * t,
            a.position.y + (b.position.y - a.position.y) * t,
            a.position._terrain,
        )
        if theater.is_on_land(p):
            run = 0.0
            continue
        if theater.is_in_sea(p) or not theater.is_on_land(p, ignore_exclusion=True):
            sea += step  # sea, or outside the map's land altogether
            run = 0.0
        else:
            excluded += step
            run += step
            longest = max(longest, run)
    return {"length": length, "sea": sea, "excluded": excluded, "longestExcluded": longest}


def _clear(report: dict[str, float]) -> bool:
    return (
        report["sea"] <= MAX_SEA_M
        and report["excluded"] <= MAX_EXCLUDED_SHARE * report["length"]
        and report["longestExcluded"] <= MAX_EXCLUDED_RUN_M
    )


def _route(a: Any, b: Any) -> list[Any]:
    from dcs.mapping import Point

    length = a.position.distance_to_point(b.position)
    steps = max(1, int(math.ceil(length / ROUTE_STEP_M)))
    return [
        Point(
            a.position.x + (b.position.x - a.position.x) * i / steps,
            a.position.y + (b.position.y - a.position.y) * i / steps,
            a.position._terrain,
        )
        for i in range(steps + 1)
    ]


def _connect(a: Any, b: Any) -> None:
    waypoints = _route(a, b)
    a.create_convoy_route(b, waypoints, tuple())
    b.create_convoy_route(a, list(reversed(waypoints)), tuple())


def _opposing(a: Any, b: Any) -> bool:
    # Before the game exists a base only knows who it starts with.
    x, y = a.starting_coalition, b.starting_coalition
    return x != y and not x.is_neutral and not y.is_neutral


def _has_front(cps: list[Any]) -> bool:
    return any(
        _opposing(cp, other)
        for cp in cps
        for other in cp.connected_points
    )


def add_missing_links(theater: Any) -> list[dict[str, Any]]:
    """Connects land bases when the campaign has no front line. Returns the links made.

    * A campaign with no routes at all gets a network: neighbouring land bases are
      linked, whoever owns them, so the war can go on after the
      first capture.
    * A campaign that has routes but no front (the sides do not touch) only gets the
      closest clear pair of opposing bases linked.
    * A campaign that already has a front is left alone.
    """
    cps = [cp for cp in theater.controlpoints if _is_land_base(cp)]
    if _has_front(cps):
        return []
    has_routes = any(cp.connected_points for cp in cps)

    candidates = []
    for i, a in enumerate(cps):
        for b in cps[i + 1 :]:
            if b in a.connected_points:
                continue
            distance = a.position.distance_to_point(b.position)
            if distance > MAX_LINK_KM * 1000:
                continue
            report = _line_report(theater, a, b)
            if _clear(report):
                candidates.append((distance, a, b, report))
    candidates.sort(key=lambda c: c[0])

    chosen: list[tuple[float, Any, Any, dict[str, float]]] = []
    front = next((c for c in candidates if _opposing(c[1], c[2])), None)
    if front is not None:
        chosen.append(front)
    if not has_routes:
        clear_pairs = {frozenset((c[1], c[2])) for c in candidates}

        # Relative neighbourhood: a link is dropped when a third base is clearly
        # nearer to both ends than they are to each other, and can be reached from
        # both (the way goes through that base).
        def bypassed(a: Any, b: Any, distance: float) -> bool:
            return any(
                c is not a
                and c is not b
                and frozenset((a, c)) in clear_pairs
                and frozenset((c, b)) in clear_pairs
                and max(a.position.distance_to_point(c.position), b.position.distance_to_point(c.position))
                < BYPASS_SHARE * distance
                for c in cps
            )

        # Fan: a far base sees a tight cluster of bases under almost the same bearing
        # and would get a link (and, between enemies, a front) to each of them. A link
        # is dropped when one of its ends already has a shorter link within
        # FAN_ANGLE_DEG of it whose far end can reach this link's far end: the way
        # goes on from that nearer base. Candidates come shortest first.
        def bearing(a: Any, b: Any) -> float:
            return math.atan2(b.position.y - a.position.y, b.position.x - a.position.x)

        def fanned(a: Any, b: Any, distance: float) -> bool:
            for end, far in ((a, b), (b, a)):
                towards = bearing(end, far)
                for _, x, y, _ in chosen:
                    if end is not x and end is not y:
                        continue
                    near = y if end is x else x
                    if near is far or frozenset((near, far)) not in clear_pairs:
                        continue
                    if end.position.distance_to_point(near.position) >= distance:
                        continue
                    turn = abs((bearing(end, near) - towards + math.pi) % (2 * math.pi) - math.pi)
                    if math.degrees(turn) < FAN_ANGLE_DEG:
                        return True
            return False

        for candidate in candidates:
            a, b, distance = candidate[1], candidate[2], candidate[0]
            if candidate not in chosen and not bypassed(a, b, distance) and not fanned(a, b, distance):
                chosen.append(candidate)

        # A base left alone (in hills or a town, by the landmap) is tied to its
        # nearest neighbour if no sea lies between them.
        linked = {cp for c in chosen for cp in (c[1], c[2])}
        for cp in cps:
            if cp in linked:
                continue
            best = None
            for other in cps:
                if other is cp:
                    continue
                distance = cp.position.distance_to_point(other.position)
                if distance > MAX_LONE_KM * 1000 or (best and distance >= best[0]):
                    continue
                report = _line_report(theater, cp, other)
                if report["sea"] <= MAX_SEA_M:
                    best = (distance, cp, other, report)
            if best:
                chosen.append(best)
                linked.update((cp, best[2]))

    if not has_routes:
        # Clusters with no clear ground between them (a mountain range) are joined
        # by the shortest dry link, so the campaign does not end at the range.
        def components() -> list[set[Any]]:
            group: dict[Any, set[Any]] = {cp: {cp} for cp in cps}
            for _, a, b, _ in chosen:
                if group[a] is not group[b]:
                    merged = group[a] | group[b]
                    for cp in merged:
                        group[cp] = merged
            unique: list[set[Any]] = []
            for g in group.values():
                if not any(g is u for u in unique):
                    unique.append(g)
            return unique

        while True:
            parts = [g for g in components() if len(g) > 1]
            if len(parts) < 2:
                break
            best = None
            home = parts[0]
            for a in home:
                for b in cps:
                    if b in home or not any(b in g for g in parts):
                        continue
                    distance = a.position.distance_to_point(b.position)
                    if distance > MAX_LINK_KM * 1000 or (best and distance >= best[0]):
                        continue
                    report = _line_report(theater, a, b)
                    if report["sea"] <= MAX_SEA_M:
                        best = (distance, a, b, report)
            if best is None:
                break
            chosen.append(best)

    made = []
    for distance, a, b, report in sorted(chosen, key=lambda c: c[0]):
        _connect(a, b)
        made.append(
            {
                "a": a.name.strip(),
                "b": b.name.strip(),
                "km": round(distance / 1000, 1),
                "front": _opposing(a, b),
                "excludedShare": round(report["excluded"] / report["length"], 2),
            }
        )
    if made:
        fronts = [m for m in made if m["front"]]
        log.warning(
            "Campaign has no front line: linked %d pairs of bases over clear ground (%d of them fronts: %s)",
            len(made),
            len(fronts),
            ", ".join(f"{m['a']} - {m['b']} {m['km']} km" for m in fronts) or "none",
        )
    elif not _has_front(cps):
        log.warning(
            "Campaign has no front line and no pair of opposing land bases within %d km "
            "with clear ground between them; none was made",
            MAX_LINK_KM,
        )
    return made


def _front_point(a: Any, b: Any) -> tuple[float, float]:
    """Where the front between two bases starts: half-way along their supply route
    (both start at full strength)."""
    points = [(p.x, p.y) for p in a.convoy_routes.get(b, ())] or [
        (a.position.x, a.position.y), (b.position.x, b.position.y)]
    lengths = [math.dist(p, q) for p, q in zip(points, points[1:])]
    left = sum(lengths) / 2
    for (p, q), length in zip(zip(points, points[1:]), lengths):
        if length > 0 and left <= length:
            t = left / length
            return p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t
        left -= length
    return points[-1]


def _reaches(start: Any, goal: Any, side: Any) -> bool:
    """Is there a way from one base to the other over supply routes between bases of `side`?"""
    seen, queue = {id(start)}, [start]
    while queue:
        cp = queue.pop()
        if cp is goal:
            return True
        for other in cp.connected_points:
            if id(other) not in seen and other.starting_coalition == side:
                seen.add(id(other))
                queue.append(other)
    return False


def merge_close_fronts(theater: Any, min_km: float = MERGE_KM) -> list[dict[str, Any]]:
    """Fronts closer together than `min_km` become one. Returns the fronts taken out.

    Owner, 2026-12-28: the lines look thin "partly because of the amount of fronts in
    close proximity". Every front takes its own share of a base's vehicles and of the
    units a server can carry, so two fronts 17 km apart are two thin lines side by side.

    The front of the bigger bases stays (airfields before FOBs, then the one with more
    room between its bases); of the other the supply route between the two sides goes,
    before Retribution shares out the ground units. Its bases stay in the war: only a
    front whose two bases have a way to the kept front's bases behind their own lines
    is taken out, so they feed that front, and are next in line when it moves. A front
    with no such way (Ratzeburg's, 17 km from Luebeck's) stays.
    """
    from game.theater.controlpoint import Airfield

    if min_km <= 0:
        return []
    fronts = []
    for a in theater.controlpoints:
        for b in a.connected_points:
            if _opposing(a, b) and a.starting_coalition.is_blue:
                fields = sum(isinstance(cp, Airfield) for cp in (a, b))
                fronts.append((fields, a.position.distance_to_point(b.position), a, b, _front_point(a, b)))
    fronts.sort(key=lambda f: (-f[0], -f[1], f[2].name, f[3].name))
    kept: list[tuple[Any, Any, tuple[float, float]]] = []
    merged = []
    for _, _, a, b, point in fronts:
        near = sorted((math.dist(point, k[2]) / 1000, i) for i, k in enumerate(kept))
        into = next(((km, kept[i]) for km, i in near if km < min_km
                     and _reaches(a, kept[i][0], a.starting_coalition)
                     and _reaches(b, kept[i][1], b.starting_coalition)), None)
        if into is None:
            kept.append((a, b, point))
            continue
        for x, y in ((a, b), (b, a)):
            x.connected_points.remove(y)
            x.convoy_routes.pop(y, None)
            x.convoy_spawns.pop(y, None)
            x.stances.pop(y.id, None)
        km, (ka, kb, _) = into
        merged.append({"a": a.name.strip(), "b": b.name.strip(), "km": round(km, 1),
                       "into": f"{ka.name.strip()} - {kb.name.strip()}"})
    if merged:
        log.warning("%d of %d fronts merged into the one beside them (under %g km apart): %s", len(merged), len(fronts), min_km,
                    ", ".join(f"{m['a']} - {m['b']} into {m['into']} ({m['km']} km)" for m in merged))
    return merged


def merge_distance(campaign_data: dict[str, Any]) -> float:
    """The campaign's own distance (MERGE_KEY), or MERGE_KM."""
    value = campaign_data.get(MERGE_KEY, MERGE_KM)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        log.warning("%s must be a number of km; using %g", MERGE_KEY, MERGE_KM)
        return MERGE_KM
    return float(value)


def add_fob_pads(theater: Any) -> list[str]:
    """Gives every FOB without helipads a row of PAD_COUNT single pads."""
    from game.point_with_heading import PointWithHeading
    from game.theater.controlpoint import Fob
    from game.utils import Heading

    done = []
    for cp in theater.controlpoints:
        if not isinstance(cp, Fob) or cp.has_helipads:
            continue
        centre: Optional[Any] = None
        for bearing in (90, 270, 0, 180, 45, 135, 225, 315):
            rad = math.radians(bearing)
            # DCS map axes: x north, y east.
            spot = (
                cp.position.x + math.cos(rad) * PAD_OFFSET_M,
                cp.position.y + math.sin(rad) * PAD_OFFSET_M,
            )
            row = math.radians(bearing + 90)
            ends = [
                PointWithHeading(
                    spot[0] + math.cos(row) * PAD_SPACING_M * (i - (PAD_COUNT - 1) / 2),
                    spot[1] + math.sin(row) * PAD_SPACING_M * (i - (PAD_COUNT - 1) / 2),
                    Heading.from_degrees(bearing),
                    cp.position._terrain,
                )
                for i in range(PAD_COUNT)
            ]
            if all(theater.is_on_land(p, ignore_exclusion=True) for p in ends):
                centre = spot
                cp.helipads.extend(ends)
                break
        if centre is None:
            log.warning("FOB %s: no dry ground found for helipads; it stays without", cp.name)
            continue
        done.append(cp.name.strip())
    if done:
        log.warning("Helipads added to FOBs that had none: %s", ", ".join(done))
    return done


def pad_layout(cx: float, cy: float, heading: float) -> list[tuple[float, float, float]]:
    """The six pads of PAD_LAYOUT around (cx, cy) facing `heading` (radians, DCS:
    x north, y east, clockwise): [(x, y, heading_deg)]."""
    fx, fy = math.cos(heading), math.sin(heading)
    rx, ry = -fy, fx
    return [
        (cx + fx * f + rx * r, cy + fy * f + ry * r, (math.degrees(heading) + rh) % 360.0)
        for f, r, rh in PAD_LAYOUT
    ]


#: ZELL launchers beside a FOB's pads (owner 2026-12-26: "add zell launchers for the
#: f104 and the f100 ... in the ret converter"): DCS type, the readable name's word.
#: The runtime's dress.zell lists the same two (rc_config).
ZELL_LAUNCHERS = (("F104 ZELL Platform", "F-104 ZELL"), ("Zell", "F-100 ZELL"))
ZELL_BACK_M = 80.0  # from the pads' centre, on the side away from the FOB
ZELL_SPACING_M = 70.0
ZELL_CLEAR_M = 50.0  # from every pad
#: (forward, right) moves tried when a spot is off land, nearest first.
ZELL_SHIFTS = ((0.0, 0.0), (30.0, 0.0), (0.0, 25.0), (0.0, -25.0), (60.0, 0.0), (30.0, 40.0),
               (30.0, -40.0), (90.0, 0.0), (120.0, 0.0))


def zell_spots(
    pads: list[tuple[float, float, float]],
    centre_of_fob: tuple[float, float],
    on_land: Any,
) -> list[tuple[int, float, float, float]]:
    """Where a FOB's ZELL launchers stand: one per ZELL_LAUNCHERS entry, ZELL_BACK_M
    beyond the pads' centre on the side away from the FOB (the pad layout's frame:
    the converter puts the pads that way from the FOB, standard_fob_pads), ZELL_SPACING_M
    apart, facing away from the pads so the rocket climb goes out over open ground.
    `pads`: [(x, y, heading_deg)]; `on_land(x, y, strict)`: dry ground (strict: also
    outside the landmap's towns and forests). Returns [(k, x, y, heading_deg)]: k the
    ZELL_LAUNCHERS index; a launcher with no ground within the moves is left out."""
    if not pads:
        return []
    cx = sum(p[0] for p in pads) / len(pads)
    cy = sum(p[1] for p in pads) / len(pads)
    fx, fy = cx - centre_of_fob[0], cy - centre_of_fob[1]
    if math.hypot(fx, fy) > 20:
        heading = math.atan2(fy, fx)
    else:
        heading = math.radians(pads[0][2] if len(pads[0]) > 2 else 0.0)
    fx, fy = math.cos(heading), math.sin(heading)
    rx, ry = -fy, fx
    n = len(ZELL_LAUNCHERS)
    spots: list[tuple[int, float, float, float]] = []
    for k in range(n):
        r0 = (k - (n - 1) / 2) * ZELL_SPACING_M
        found = None
        for strict in (True, False):
            for df, dr in ZELL_SHIFTS:
                f, r = ZELL_BACK_M + df, r0 + dr
                x, y = cx + fx * f + rx * r, cy + fy * f + ry * r
                if any(math.hypot(x - p[0], y - p[1]) < ZELL_CLEAR_M for p in pads):
                    continue
                if any(math.hypot(x - q[1], y - q[2]) < ZELL_CLEAR_M for q in spots):
                    continue
                if on_land(x, y, strict):
                    found = (k, x, y, math.degrees(heading) % 360.0)
                    break
            if found:
                break
        if found is not None:
            spots.append(found)
    return spots


def standard_fob_pads(theater: Any, keep: Any = ()) -> list[str]:
    """Every FOB's pads become the owner's layout (owner 2026-11-30: the converter
    placed the campaign's Invisible FARPs, in a line inside a town, "they are not the
    correct farp type"): six single helipads as one FARP, centred where the campaign
    put its pads. The landmap is the only terrain known here: the layout moves up to
    300 m to stay out of its exclusion zones (towns, forests, mountains) and off water,
    else onto any dry ground; DCS buildings are checked by the runtime at mission start
    (rc_dress Dr.fitCampaignPads), which moves the pads clear of them.
    `keep`: FOBs left alone, by name (they stand on DCS's own heliport: ingame.py)."""
    from game.point_with_heading import PointWithHeading
    from game.theater.controlpoint import Fob
    from game.utils import Heading

    done = []
    for cp in theater.controlpoints:
        if not isinstance(cp, Fob) or " ".join(str(cp.name).split()) in keep:
            continue
        pads = list(cp.helipads) + list(cp.helipads_quad) + list(cp.helipads_invisible)
        if not pads:
            continue
        cx = sum(p.x for p in pads) / len(pads)
        cy = sum(p.y for p in pads) / len(pads)
        if math.hypot(cx - cp.position.x, cy - cp.position.y) > 20:
            heading = math.atan2(cy - cp.position.y, cx - cp.position.x)
        else:
            heading = math.radians(getattr(getattr(pads[0], "heading", None), "degrees", 0.0) or 0.0)
        terrain = cp.position._terrain
        found = None
        for strict in (True, False):
            for distance in PAD_SEARCH_M:
                for k in range(8 if distance else 1):
                    a = heading + k * math.pi / 4
                    rows = pad_layout(cx + math.cos(a) * distance, cy + math.sin(a) * distance, heading)
                    points = [PointWithHeading(x, y, Heading.from_degrees(h), terrain) for x, y, h in rows]
                    if all(theater.is_on_land(p, ignore_exclusion=not strict) for p in points):
                        found = points
                        break
                if found:
                    break
            if found:
                break
        if found is None:
            log.warning("FOB %s: no dry ground for the six-pad FARP within %.0f m; its campaign pads stay",
                        cp.name, PAD_SEARCH_M[-1])
            continue
        cp.helipads[:] = found
        cp.helipads_quad[:] = []
        cp.helipads_invisible[:] = []
        done.append(cp.name.strip())
    return done
