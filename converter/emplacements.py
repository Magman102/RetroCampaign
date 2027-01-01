"""SAM sites onto the SAM emplacements built into the DCS map.

Some maps have prepared SAM sites in their scenery (Sinai: a centre pad SAM_MOUND_01 and
launcher revetments, each a ring of three SAM_MOUND_03 pieces). Retribution knows nothing
of them and lays its SAM layouts out on open ground. After the game is generated, every
SAM ground object within MAX_SNAP_M of a free emplacement is moved onto it:
  - launchers into the revetments, matched by bearing from the site centre so they keep
    their places around the layout (owner's sinaisam.miz, 2026-11-30: each launcher in
    the middle of a ring);
  - the tracking radar onto the centre pad;
  - every other unit (search radar, trucks, generators...) onto flat ground just outside
    the revetments, clear of every mound piece (owner, 2026-11-30, on the first demo:
    shifted with the site they stood "on slopes and in mounds").
A site that carries `spots` (Syria: the owner's SAM template mission has its launchers on the
site's own pads) is filled from that drawn layout instead, radars, trucks and headings too
(sam_templates.place).
Only proper sites count: a centre pad and at least MIN_RINGS revetment rings. Rows of
single mounds (vehicle revetments) are not SAM sites (the first demo put an SA-6 there:
"random sites in nowhere").

The emplacements come from DCS itself (the campaign-maker skill's sam_emplacements.py:
a mission script lists the scenery, `import` groups it into sites) and are kept here as
data/emplacements/<pydcs terrain name>.json. Maps without a file are left as they are.

A site the campaign drew unit by unit (the FIXED prefix, sam_templates.is_drawn) stays as drawn.

An option: GenerateOptions.sam_emplacements, `--sam-emplacements` / `--no-sam-emplacements`
(owner, 2026-12-02: "another option that can be turned on and off in the converter").
"""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any

from .sam_templates import is_drawn

log = logging.getLogger(__name__)

DATA = Path(__file__).resolve().parent / "data" / "emplacements"
#: How far a SAM ground object may move onto an emplacement (m). Campaigns built with the
#: skill already sit on the site centre; this catches hand-made ones a little off.
MAX_SNAP_M = 1500.0
#: A layout needs at least this many launchers to be put on a site (SHORAD singles stay).
MIN_LAUNCHERS = 3
#: A proper site has a centre pad and at least this many launcher revetments.
MIN_RINGS = 4
#: Support units stand this far outside the revetment rings (m from the pads' radius).
OUTER_GAP_M = 45.0
#: ... and at least this far from any mound piece and from each other (m).
PART_CLEAR_M = 30.0
UNIT_GAP_M = 20.0


#: Other names of a map's data file (Retribution's pydcs calls Sinai "SinaiMap", the
#: released pydcs "Sinai").
ALIASES = {"Sinai": "SinaiMap", "SinaiMap": "Sinai", "GermanyColdWar": "GermanyCW", "GermanyCW": "GermanyColdWar"}

LAUNCHER_CLASSES = ("LAUNCHER", "TELAR")
CENTRE_CLASSES = ("TRACK_RADAR", "SEARCH_TRACK_RADAR")
SEARCH_CLASSES = ("SEARCH_RADAR", "EARLY_WARNING_RADAR")


def data_file(terrain: Any) -> Path | None:
    """The map's emplacement file, or None (the map has no prepared SAM sites here)."""
    for name in (terrain.name, ALIASES.get(terrain.name)):
        if name and (DATA / f"{name}.json").is_file():
            return DATA / f"{name}.json"
    return None


def _sites(terrain: Any) -> list[dict[str, Any]]:
    """Proper emplacements of the map in DCS x/y: {centre, pads, parts}."""
    from dcs.mapping import LatLng, Point

    f = data_file(terrain)
    if f is None:
        return []
    out = []
    for s in json.loads(f.read_text(encoding="utf-8"))["sites"]:
        pads = s.get("launchers") or []
        if not s.get("spots") and (not s.get("centre_pad") or len(pads) < MIN_RINGS):
            continue  # loose berms, vehicle revetment rows, partial or ruined sites
        pts = [Point.from_latlng(LatLng(p[0], p[1]), terrain) for p in pads]
        out.append({
            "centre": Point.from_latlng(LatLng(s["lat"], s["lon"]), terrain),
            "pads": pts,
            "parts": [Point.from_latlng(LatLng(p[0], p[1]), terrain) for p in s.get("parts", [])] or pts,
            "drawn": {k: s[k] for k in ("x", "y", "spots")} if s.get("spots") else None,
        })
    return out


def _bearing(p: Any, o: Any) -> float:
    return math.atan2(p.y - o.y, p.x - o.x)


def _angle(a: float, b: float) -> float:
    return abs((a - b + math.pi) % (2 * math.pi) - math.pi)


def _unit_class(unit: Any) -> str | None:
    """The unit's Retribution UnitClass by name ("LAUNCHER", "TRACK_RADAR"...), or None."""
    try:
        ut = unit.unit_type
    except StopIteration:  # a DCS type Retribution has no unit data for
        return None
    cls = getattr(ut, "unit_class", None) if ut is not None else None
    return getattr(cls, "name", None)


def _is_sam(tgo: Any) -> bool:
    """A Retribution SamGroundObject (by class name: no import, so this runs without it)."""
    return any(c.__name__ == "SamGroundObject" for c in type(tgo).__mro__)


def _outer_spots(site: dict[str, Any]) -> list[tuple[float, float, float]]:
    """(x, y, bearing) spots on two circles just outside the revetments, clear of every
    mound piece."""
    c = site["centre"]
    ring = sum(math.hypot(p.x - c.x, p.y - c.y) for p in site["pads"]) / len(site["pads"])
    spots = []
    for r in (ring + OUTER_GAP_M, ring + OUTER_GAP_M + 25.0):
        for k in range(72):
            b = math.radians(k * 5)
            x, y = c.x + r * math.cos(b), c.y + r * math.sin(b)
            if all(math.hypot(x - p.x, y - p.y) >= PART_CLEAR_M for p in site["parts"]):
                spots.append((x, y, b))
    return spots


def _place(tgo: Any, site: dict[str, Any]) -> tuple[int, int]:
    """Moves one ground object onto a site; returns (launchers on pads, radars on centre)."""
    launcher_classes = set(LAUNCHER_CLASSES)
    if site.get("drawn"):
        from . import sam_templates

        units = [u for g in tgo.groups for u in g.units]
        sam_templates.place(tgo, site["drawn"], "sam")
        spots = [s["role"] for s in site["drawn"]["spots"]]
        n = sum(1 for u in units if _unit_class(u) in launcher_classes)
        return min(n, spots.count("L")), int("T" in spots and any(_unit_class(u) in CENTRE_CLASSES for u in units))
    centre_classes = CENTRE_CLASSES
    old = tgo.position
    centre = site["centre"]
    dx, dy = centre.x - old.x, centre.y - old.y
    units = [u for g in tgo.groups for u in g.units]
    launchers = [u for u in units if _unit_class(u) in launcher_classes]
    radar = next((u for c in centre_classes for u in units if _unit_class(u) == c), None)
    targets: dict[int, tuple[float, float]] = {}
    free = list(site["pads"])
    for u in sorted(launchers, key=lambda u: _bearing(u.position, old)):
        if not free:
            break
        b = _bearing(u.position, old)
        pad = min(free, key=lambda p: _angle(_bearing(p, centre), b))
        free.remove(pad)
        targets[id(u)] = (pad.x, pad.y)
    if radar is not None:
        targets[id(radar)] = (centre.x, centre.y)
    # Everything else onto flat ground outside the rings, search radars first, each on
    # the free spot nearest its own side of the layout.
    spots = _outer_spots(site)
    taken: list[tuple[float, float]] = []
    rest = [u for u in units if id(u) not in targets]
    rest.sort(key=lambda u: 0 if _unit_class(u) in SEARCH_CLASSES else 1)
    for u in rest:
        want = _bearing(u.position, old)
        ok = [s for s in spots if all(math.hypot(s[0] - x, s[1] - y) >= UNIT_GAP_M for x, y in taken)]
        if not ok:
            break  # no room left: the rest keep their shifted layout spots
        x, y, _ = min(ok, key=lambda s: _angle(s[2], want))
        targets[id(u)] = (x, y)
        taken.append((x, y))
    for u in units:
        x, y = targets.get(id(u), (u.position.x + dx, u.position.y + dy))
        u.position.x, u.position.y = x, y
    for g in tgo.groups:
        g.position.x += dx
        g.position.y += dy
    tgo.position.x, tgo.position.y = centre.x, centre.y
    on_pads = sum(1 for u in launchers if id(u) in targets)
    return on_pads, int(radar is not None)


def fit_sam_sites(game: Any) -> list[dict[str, Any]]:
    """Puts every SAM ground object near a free emplacement onto it. Returns one report
    per moved object: name, how far it moved, launchers placed / revetments, radar."""
    terrain = game.theater.terrain
    sites = _sites(terrain)
    if not sites:
        return []
    tgos = []
    for cp in game.theater.controlpoints:
        for tgo in cp.ground_objects:
            if not _is_sam(tgo) or getattr(tgo, "sea_object", False) or is_drawn(tgo):
                continue
            units = [u for g in tgo.groups for u in g.units]
            if sum(1 for u in units if _unit_class(u) in LAUNCHER_CLASSES) >= MIN_LAUNCHERS:
                tgos.append(tgo)
    # Nearest pairs first, each site and each ground object used once.
    pairs = sorted(
        (tgo.position.distance_to_point(s["centre"]), i, k)
        for i, tgo in enumerate(tgos) for k, s in enumerate(sites)
        if tgo.position.distance_to_point(s["centre"]) <= MAX_SNAP_M
    )
    used_t: set[int] = set()
    used_s: set[int] = set()
    report = []
    for dist, i, k in pairs:
        if i in used_t or k in used_s:
            continue
        used_t.add(i)
        used_s.add(k)
        tgo = tgos[i]
        n_pads, radar = _place(tgo, sites[k])
        report.append({"name": tgo.name, "moved_m": round(dist), "launchers": n_pads,
                       "revetments": len(sites[k]["pads"]), "radar_on_pad": bool(radar)})
        log.info("SAM emplacement: %s moved %.0f m, %d launcher(s) in %d revetment(s)%s",
                 tgo.name, dist, n_pads, len(sites[k]["pads"]), ", radar on the centre pad" if radar else "")
    return report
