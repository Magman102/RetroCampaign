"""Places each LHA closer to its side's front line before the data is exported.

Owner 2026-11-28: "make the Tarawa closer to frontline and movable with the map marks"
(the map marks are the runtime's, rc_naval). Retribution puts the LHA where the campaign's
.miz has it, often far back with the carrier. The converter moves it, as Retribution
itself moves a naval control point at the end of a turn (ControlPoint.process_turn: the
point and every unit of its ground objects by the same offset), so the data file, the
.miz and the runtime all see the new place.

The new place is the open-sea point nearest the side's closest front (or, without
fronts, its base closest to the enemy) that is:

* in Retribution's sea zones (`theater.is_in_sea`), with sea `ROOM_M` all around it;
* at least `STANDOFF_M` from the front point;
* outside every enemy air defence site's threat range plus `SAM_MARGIN_M`, and at least
  `ENEMY_BASE_M` from every enemy base;
* nearer the front than where the LHA already is.

Without such a point the LHA stays where it is. Not checked in DCS: Retribution's sea
zones are drawn by hand per theatre and are coarser than DCS's own coastline; the
runtime's racetrack checks DCS's deep water again before every leg.
"""

from __future__ import annotations

import logging
import math
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from game import Game

log = logging.getLogger("ret2dcs")

STANDOFF_M = 25_000
ROOM_M = 5_000
SAM_MARGIN_M = 10_000
ENEMY_BASE_M = 45_000
RINGS_M = range(STANDOFF_M, 160_001, 5_000)
ANGLES = 72


def _front_point(game: "Game", cp: Any) -> Optional[Any]:
    """The point of the side's front nearest `cp` (or its base nearest the enemy)."""
    side = cp.captured
    fronts = []
    for front in game.theater.conflicts():
        if side in (front.blue_cp.captured, front.red_cp.captured):
            fronts.append(front.position)
    if fronts:
        return min(fronts, key=lambda p: p.distance_to_point(cp.position))
    own = [c for c in game.theater.controlpoints if c.captured == side and c is not cp and not c.is_fleet]
    enemy = [c for c in game.theater.controlpoints if c.captured != side and not c.captured.is_neutral]
    if not own or not enemy:
        return None
    best = min(own, key=lambda c: min(c.position.distance_to_point(e.position) for e in enemy))
    return best.position


def _threats(game: "Game", side: Any) -> list[tuple[Any, float]]:
    """(position, radius) the LHA must stay out of: enemy SAM threat rings and bases."""
    out: list[tuple[Any, float]] = []
    for cp in game.theater.controlpoints:
        if cp.captured == side or cp.captured.is_neutral:
            continue
        out.append((cp.position, ENEMY_BASE_M))
        for tgo in cp.ground_objects:
            try:
                threat = tgo.max_threat_range().meters
            except Exception:  # noqa: BLE001 - a ground object without groups
                threat = 0
            if threat > 0:
                out.append((tgo.position, threat + SAM_MARGIN_M))
    return out


def _open_sea(game: "Game", p: Any, terrain: Any) -> bool:
    """`p` and 8 points ROOM_M around it are in Retribution's sea zones."""
    from dcs.mapping import Point

    theater = game.theater
    if not theater.is_in_sea(p):
        return False
    for i in range(8):
        a = i * math.pi / 4
        if not theater.is_in_sea(Point(p.x + math.cos(a) * ROOM_M, p.y + math.sin(a) * ROOM_M, terrain)):
            return False
    return True


def forward_point(game: "Game", cp: Any) -> Optional[Any]:
    """The new place for LHA `cp`, or None to leave it."""
    from dcs.mapping import Point

    target = _front_point(game, cp)
    if target is None:
        return None
    threats = _threats(game, cp.captured)
    now = cp.position.distance_to_point(target)
    terrain = game.theater.terrain
    for ring in RINGS_M:
        if ring >= now:
            break
        best = None
        for k in range(ANGLES):
            a = 2 * math.pi * k / ANGLES
            p = Point(target.x + math.cos(a) * ring, target.y + math.sin(a) * ring, terrain)
            if any(p.distance_to_point(t) < r for t, r in threats):
                continue
            if not _open_sea(game, p, terrain):
                continue
            d = p.distance_to_point(cp.position)
            if best is None or d < best[0]:  # of the points on this ring, the one nearest the LHA
                best = (d, p)
        if best is not None:
            return best[1]
    return None


def move_control_point(cp: Any, to: Any) -> None:
    """Moves a naval control point and all its ground objects (Retribution's way)."""
    dx, dy = to.x - cp.position.x, to.y - cp.position.y
    cp.position = to
    for tgo in cp.ground_objects:
        tgo.position.x += dx
        tgo.position.y += dy
        for group in tgo.groups:
            for unit in group.units:
                unit.position.x += dx
                unit.position.y += dy


def place_lhas_forward(game: "Game") -> list[str]:
    """Moves every LHA forward; returns one line per LHA for the report."""
    from game.theater.controlpoint import ControlPointType

    lines = []
    for cp in game.theater.controlpoints:
        if cp.cptype != ControlPointType.LHA_GROUP or cp.captured.is_neutral:
            continue
        try:
            to = forward_point(game, cp)
        except Exception as exc:  # noqa: BLE001 - placement is not worth failing the conversion
            lines.append(f"{cp.name}: left where it is ({type(exc).__name__}: {exc})")
            continue
        if to is None:
            lines.append(f"{cp.name}: left where it is (no open sea nearer the front, clear of enemy air defences)")
            continue
        km = cp.position.distance_to_point(to) / 1000
        move_control_point(cp, to)
        lines.append(f"{cp.name}: moved {km:.0f} km towards the front")
    return lines
