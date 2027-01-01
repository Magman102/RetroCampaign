"""SAM sites onto the owner's SAM template missions (Syria, Germany Cold War).

The owner's template missions (templates/sam/*.miz: Levant and S3ntry Germany, 2026-12-02)
draw real air-defence sites unit by unit. tools/sam_templates.py turns them into
data/sam_templates/<terrain>.json: per site its family (sam, shorad, aaa, ewr), system
(SA-2, Hawk...) and one spot per drawn unit with its role and heading. After turn 0,
every air-defence ground object Retribution generated moves to the best template site
(owner, 2026-12-02: "if the campaign places SAMs try to put them in the SAM area with
best placement"), with these defaults (offered to the owner the same day):
  - a site of the same family only: long/medium SAMs on SAM sites, short-range on
    short-range sites, guns on AAA sites, early warning radars on radar sites;
  - a site drawn for the same system first, then any other site of the family (an SA-6
    can take an SA-2 site, its launchers on the drawn launcher spots, like Retribution
    PR #983 fits a faction's own system into a drawn site);
  - at most MAX_MOVE_M from where the campaign put it, and never onto a site closer to
    an enemy base than to the ground object's own base;
  - a site the campaign drew unit by unit (Retribution's FIXED prefix, `is_drawn`) stays as
    drawn, and nothing else moves onto the template site it stands on;
  - each site holds one ground object; a ground object with no site in reach stays;
  - a medium/long-range SAM keeps its layer (owner, 2026-12-18: SAM spacing and layers to
    real doctrine): it never moves more than MAX_FORWARD_M nearer the enemy's bases, and
    never onto a site closer than MIN_SAM_GAP_M to another of its side's SAMs unless it was
    already closer than that where the campaign put it.
Every unit takes the drawn spot of its role and the drawn heading. Launchers go on the
launcher spots nearest the site's tracking radar, by bearing; radars, command posts and
trucks on theirs; whatever has no spot left stands just outside the site.

An option: GenerateOptions.sam_templates, `--sam-templates` / `--no-sam-templates`
(owner, 2026-12-02: "have this be another option to use in the converter").
"""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any, Iterable

log = logging.getLogger(__name__)

DATA = Path(__file__).resolve().parent / "data" / "sam_templates"
#: How far a ground object may move onto a template site (m).
MAX_MOVE_M = 15000.0
#: A medium/long-range SAM moves at most this much nearer the enemy's nearest base (m) ...
MAX_FORWARD_M = 5000.0
#: ... and not onto a site this close to another SAM of its side (m), the campaign maker's
#: doctrine spacing (layers.py SAM_SPACING_KM).
MIN_SAM_GAP_M = 12000.0
#: A template site this close to a site the campaign drew itself (FIXED) is taken (m).
DRAWN_SITE_M = 500.0
#: Units with no spot left stand this far outside the site's drawn spots (m) ...
OUTSIDE_GAP_M = 40.0
#: ... and this far from every drawn spot and from each other (m).
CLEAR_M = 25.0

#: Other names of a map's data file (pydcs names).
ALIASES = {"GermanyColdWar": "GermanyCW", "GermanyCW": "GermanyColdWar"}

#: Retribution unit classes (UnitClass names) to template roles. A gun or short-range
#: unit is a shooter on a gun or short-range site and point defence on a SAM site.
RADAR_TRACK = ("TRACK_RADAR", "SEARCH_TRACK_RADAR", "OPTICAL_TRACKER")
RADAR_SEARCH = ("SEARCH_RADAR", "EARLY_WARNING_RADAR", "SPECIALIZED_RADAR")
SHOOTER = ("LAUNCHER", "TELAR")
GUNS = ("SHORAD", "AAA", "MANPAD")

#: Retribution GroupTask names to template families.
FAMILY = {
    "LORAD": "sam",
    "MERAD": "sam",
    "SHORAD": "shorad",
    "AAA": "aaa",
    "EARLY_WARNING_RADAR": "ewr",
}

#: Where a unit of each role goes when its own spots are all taken, in order.
FALLBACK = {
    "L": ("L",),
    "T": ("T", "S", "C"),
    "S": ("S", "T", "C"),
    "C": ("C", "S", "X"),
    "X": ("X", "G", "M"),
    "G": ("G", "M", "X"),
}


def data_file(terrain: Any) -> Path | None:
    """The map's template site file, or None (no template for this map)."""
    for name in (terrain.name, ALIASES.get(terrain.name)):
        if name and (DATA / f"{name}.json").is_file():
            return DATA / f"{name}.json"
    return None


def load_sites(terrain: Any) -> list[dict[str, Any]]:
    f = data_file(terrain)
    if f is None:
        return []
    return json.loads(f.read_text(encoding="utf-8"))["sites"]


def _unit_class(unit: Any) -> str | None:
    try:
        ut = unit.unit_type
    except StopIteration:  # a DCS type Retribution has no unit data for
        return None
    cls = getattr(ut, "unit_class", None) if ut is not None else None
    return getattr(cls, "name", None)


def _type_id(unit: Any) -> str | None:
    return getattr(getattr(unit, "type", None), "id", None)


def _family(tgo: Any) -> str | None:
    """sam / shorad / aaa / ewr for a Retribution air-defence ground object, else None."""
    names = {c.__name__ for c in type(tgo).__mro__}
    if "EwrGroundObject" in names:
        return "ewr"
    if "SamGroundObject" not in names or getattr(tgo, "sea_object", False):
        return None
    task = getattr(tgo, "task", None)
    return FAMILY.get(getattr(task, "name", None) or str(task or ""))


def _role(unit: Any, family: str) -> str:
    c = _unit_class(unit)
    if c in SHOOTER:
        return "L"
    if c in RADAR_TRACK:
        return "T"
    if c in RADAR_SEARCH:
        return "S"
    if c == "COMMAND_POST":
        return "C"
    if c in GUNS:
        return "L" if family in ("shorad", "aaa") else "G"
    return "X"


def _units(tgo: Any) -> list[Any]:
    return [u for g in tgo.groups for u in g.units]


def _dist(ax: float, ay: float, bx: float, by: float) -> float:
    return math.hypot(ax - bx, ay - by)


def _bearing(x: float, y: float, ox: float, oy: float) -> float:
    return math.atan2(y - oy, x - ox)


def _angle(a: float, b: float) -> float:
    return abs((a - b + math.pi) % (2 * math.pi) - math.pi)


def _same_system(tgo: Any, site: dict[str, Any]) -> bool:
    """True when the ground object fields a launcher or tracking radar type drawn at the
    site (an EWR: the same radar)."""
    mine = {_type_id(u) for u in _units(tgo)} - {None}
    drawn = {s["type"] for s in site["spots"] if s["role"] in ("L", "T") or site["family"] == "ewr"}
    return bool(mine & drawn)


def _set_heading(unit: Any, degrees: float) -> None:
    h = getattr(unit.position, "heading", None)
    make = getattr(type(h), "from_degrees", None) if h is not None else None
    if make is not None:
        unit.position.heading = make(degrees)


def _outside_spots(site: dict[str, Any], cx: float, cy: float) -> list[tuple[float, float, float]]:
    """(x, y, bearing) spots on two circles just outside the drawn site."""
    reach = max((_dist(s["x"], s["y"], cx, cy) for s in site["spots"]), default=0.0)
    out = []
    for r in (reach + OUTSIDE_GAP_M, reach + OUTSIDE_GAP_M + 30.0):
        for k in range(72):
            b = math.radians(k * 5)
            x, y = cx + r * math.cos(b), cy + r * math.sin(b)
            if all(_dist(x, y, s["x"], s["y"]) >= CLEAR_M for s in site["spots"]):
                out.append((x, y, b))
    return out


def place(tgo: Any, site: dict[str, Any], family: str) -> dict[str, int]:
    """Moves one ground object onto a template site. Returns counts of units by where
    they went: on a drawn spot, outside the site, or carried along (no room)."""
    old = tgo.position
    ox, oy = old.x, old.y
    cx, cy = site["x"], site["y"]
    dx, dy = cx - ox, cy - oy
    units = _units(tgo)
    roles = {id(u): _role(u, family) for u in units}
    free: dict[str, list[dict[str, Any]]] = {}
    for s in site["spots"]:
        role = s["role"]
        if family == "ewr" and role == "T":
            role = "S"
        elif family in ("shorad", "aaa") and role == "G":
            role = "L"  # the guns of a short-range site are shooter spots too
        free.setdefault(role, []).append(s)
    for spots in free.values():  # nearest the site's centre first
        spots.sort(key=lambda s: _dist(s["x"], s["y"], cx, cy))

    targets: dict[int, tuple[float, float, float | None]] = {}
    # Launchers: as many launcher spots as there are launchers, nearest the centre, then
    # each launcher to the free one whose bearing is closest to its own in the layout.
    launchers = [u for u in units if roles[id(u)] == "L"]
    pads = free.get("L", [])[: len(launchers)]
    for u in sorted(launchers, key=lambda u: _bearing(u.position.x, u.position.y, ox, oy)):
        if not pads:
            break
        b = _bearing(u.position.x, u.position.y, ox, oy)
        pad = min(pads, key=lambda p: _angle(_bearing(p["x"], p["y"], cx, cy), b))
        pads.remove(pad)
        free["L"].remove(pad)
        targets[id(u)] = (pad["x"], pad["y"], pad["h"])
    # Radars, command posts, trucks, point defence: their own spots, then the fallbacks.
    order = {"T": 0, "S": 1, "C": 2, "X": 3, "G": 4}
    for u in sorted((u for u in units if id(u) not in targets and roles[id(u)] != "L"),
                    key=lambda u: order.get(roles[id(u)], 9)):
        for role in FALLBACK.get(roles[id(u)], ("X",)):
            if free.get(role):
                spot = free[role].pop(0)
                targets[id(u)] = (spot["x"], spot["y"], spot["h"])
                break
    # The rest stand just outside the site, each on its own side of the layout.
    outside = _outside_spots(site, cx, cy)
    taken: list[tuple[float, float]] = []
    n_outside = 0
    for u in units:
        if id(u) in targets:
            continue
        want = _bearing(u.position.x, u.position.y, ox, oy)
        ok = [s for s in outside if all(_dist(s[0], s[1], x, y) >= CLEAR_M for x, y in taken)]
        if not ok:
            break
        x, y, _ = min(ok, key=lambda s: _angle(s[2], want))
        targets[id(u)] = (x, y, None)
        taken.append((x, y))
        n_outside += 1
    on_spot = 0
    for u in units:
        x, y, h = targets.get(id(u), (u.position.x + dx, u.position.y + dy, None))
        u.position.x, u.position.y = x, y
        if h is not None:
            _set_heading(u, h)
            on_spot += 1
    for g in tgo.groups:
        g.position.x += dx
        g.position.y += dy
    tgo.position.x, tgo.position.y = cx, cy
    return {"on_spot": on_spot, "outside": n_outside,
            "carried": len(units) - on_spot - n_outside}


def _enemy_bases(cps: list[Any], own: Any) -> list[Any]:
    side = getattr(own, "captured", None)
    out = []
    for cp in cps:
        cap = getattr(cp, "captured", None)
        if cp is own or cap is None or cap == side or getattr(cap, "is_neutral", False):
            continue
        out.append(cp)
    return out


def _own_side(site: dict[str, Any], own: Any, enemies: Iterable[Any]) -> bool:
    """The site is no closer to an enemy base than to the ground object's own base."""
    p = own.position
    mine = _dist(site["x"], site["y"], p.x, p.y)
    return all(_dist(site["x"], site["y"], e.position.x, e.position.y) >= mine for e in enemies)


def _nearest(x: float, y: float, cps: Iterable[Any]) -> float:
    return min((_dist(x, y, c.position.x, c.position.y) for c in cps), default=math.inf)


def _crowds(i: int, site: dict[str, Any], tgos: list[tuple], pos: list[tuple[float, float]],
            fixed: list[tuple] = ()) -> bool:
    """The site is closer than MIN_SAM_GAP_M to another SAM of the same side (where it
    stands now) and closer than the SAM already is to its nearest one."""
    side = getattr(tgos[i][2], "captured", None)
    others = [pos[j] for j, t in enumerate(tgos)
              if j != i and t[1] == "sam" and getattr(t[2], "captured", None) == side]
    others += [(x, y) for sd, x, y in fixed if sd == side]
    if not others:
        return False
    new = min(_dist(site["x"], site["y"], x, y) for x, y in others)
    now = min(_dist(pos[i][0], pos[i][1], x, y) for x, y in others)
    return new < MIN_SAM_GAP_M and new < now


def is_drawn(tgo: Any) -> bool:
    """A site the campaign .miz draws unit by unit: its group name starts with FIXED
    ("FIXED SA-2 Merseburg"). The rule of Retribution's MizCampaignLoader.is_exact_site."""
    name = str(getattr(tgo, "original_name", None) or "").upper()
    return name.startswith("FIXED") and not name[5:6].isalnum()


def fit_template_sites(game: Any, skip_names: Iterable[str] = ()) -> list[dict[str, Any]]:
    """Moves every air-defence ground object onto its best template site in reach.
    `skip_names`: ground objects already placed (on the map's own revetments) or that the
    campaign keeps where it put them (`retrocampaign_fixed_sites`), by name or by the
    campaign's own (original) name. Returns one report per moved object."""
    sites = load_sites(game.theater.terrain)
    if not sites:
        return []
    skipped = set(skip_names)
    cps = list(game.theater.controlpoints)
    tgos = []
    fixed = []  # SAMs that stay where they are (on revetments): (side, x, y)
    for cp in cps:
        enemies = _enemy_bases(cps, cp)
        for tgo in cp.ground_objects:
            if is_drawn(tgo):
                sites = [s for s in sites
                         if _dist(s["x"], s["y"], tgo.position.x, tgo.position.y) > DRAWN_SITE_M]
            if is_drawn(tgo) or tgo.name in skipped or getattr(tgo, "original_name", None) in skipped:
                if _family(tgo) == "sam":
                    fixed.append((getattr(cp, "captured", None), tgo.position.x, tgo.position.y))
                continue
            family = _family(tgo)
            if family is None or not _units(tgo):
                continue
            tgos.append((tgo, family, cp, enemies))
    pos = [(t.position.x, t.position.y) for t, _, _, _ in tgos]
    pairs = []
    for i, (tgo, family, cp, enemies) in enumerate(tgos):
        p = tgo.position
        foe_now = _nearest(p.x, p.y, enemies)
        for k, site in enumerate(sites):
            if site["family"] != family:
                continue
            d = _dist(site["x"], site["y"], p.x, p.y)
            if d > MAX_MOVE_M or not _own_side(site, cp, enemies):
                continue
            if family == "sam" and _nearest(site["x"], site["y"], enemies) < foe_now - MAX_FORWARD_M:
                continue
            same = _same_system(tgo, site)
            pairs.append((0 if same else 1, d, i, k, same))
    pairs.sort(key=lambda t: t[:2])
    used_t: set[int] = set()
    used_s: set[int] = set()
    report = []
    for _, d, i, k, same in pairs:
        if i in used_t or k in used_s:
            continue
        if tgos[i][1] == "sam" and _crowds(i, sites[k], tgos, pos, fixed):
            continue
        used_t.add(i)
        used_s.add(k)
        tgo, family, _, _ = tgos[i]
        site = sites[k]
        counts = place(tgo, site, family)
        pos[i] = (site["x"], site["y"])
        report.append({"name": tgo.name, "site": site["name"], "system": site["system"],
                       "family": family, "same_system": same, "moved_m": round(d), **counts})
        log.info("SAM template: %s moved %.0f m onto %s (%s site%s), %d unit(s) on drawn spots",
                 tgo.name, d, site["name"], site["system"], "" if same else ", other system",
                 counts["on_spot"])
    left = len(tgos) - len(report)
    if left:
        log.info("SAM template: %d air-defence object(s) had no template site in reach and stay put", left)
    return report
