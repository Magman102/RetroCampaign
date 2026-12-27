"""Faction keys: converter-only extras a faction file can carry.

A faction JSON may hold a `retrocampaign_faction_key` block. Retribution ignores the key
(Faction.from_dict reads only its own fields), so the same file still loads in the
Retribution app; the converter reads it from the faction file itself and applies it to
whichever side flies that faction. Pick a faction with a key (for example "Syria 1982
(rookie MiG-21s)") and the extras come with it; pick the plain faction and they do not.

    "retrocampaign_faction_key": {
      "name": "Rookie MiG-21s",
      "extra_squadrons": [
        {"aircraft": ["MiG-21bis Fishbed-N"], "count": 2, "size": 12,
         "primary": "BARCAP", "secondary": "air-to-air",
         "name": "Rookie MiG-21 Squadron", "bases": ["Al-Dumayr", "Khalkhalah"]}
      ],
      "skill": {"MiG-21bis Fishbed-N": "Average"}
    }

* `extra_squadrons`: added to the campaign's own squadrons before Retribution builds the
  air wing. `count` squadrons of `size`; `primary`/`secondary` as in a campaign yaml.
  `bases` (optional) are tried in order, one squadron per base, round robin; without it
  the side's airfields that already fly that aircraft are used, then its other airfields,
  each by free parking and only where the whole squadron still fits. Numbered names
  ("... 1", "... 2") when count > 1.
* `skill`: DCS AI skill per aircraft (Retribution name, variant name or DCS type id;
  "*" = every other aircraft of that side). Average, Good, High, Excellent or Random.
  Written on the squadron (the runtime sets it on the MOOSE squadron, whose own default
  is Good) and on its template groups. Aircraft not listed keep the runtime's default.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Iterable, Optional

log = logging.getLogger(__name__)

KEY = "retrocampaign_faction_key"
SKILLS = ("Average", "Good", "High", "Excellent", "Random")


def _faction_files(retribution: Path, user_dir: Optional[Path]) -> Iterable[Path]:
    folders = [retribution / "resources" / "factions"]
    if user_dir is not None:
        folders.append(user_dir / "Retribution" / "Factions")
    for folder in folders:
        if folder.is_dir():
            yield from sorted(folder.glob("*.json"))


def raw_faction(
    name: str,
    campaign_data: Optional[dict[str, Any]] = None,
    retribution: Optional[Path] = None,
    user_dir: Optional[Path] = None,
) -> Optional[dict[str, Any]]:
    """The faction's own JSON (as a dict) by its "name", or None.

    In-line factions of the campaign yaml first (the campaign's own), then the faction
    folders Retribution loads (its resources, then the user's Factions folder; the
    user's wins, as in Retribution's FactionLoader, so it is read last)."""
    found: Optional[dict[str, Any]] = None
    for key in ("recommended_player_faction", "recommended_enemy_faction"):
        value = (campaign_data or {}).get(key)
        if isinstance(value, dict) and value.get("name") == name:
            found = value
    if retribution is not None:
        for path in _faction_files(retribution, user_dir):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(data, dict) and data.get("name") == name:
                found = data
    return found


def read_key(faction: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """The key block, checked; raises ValueError on a malformed one."""
    if not faction or KEY not in faction:
        return None
    key = faction[KEY]
    if not isinstance(key, dict):
        raise ValueError(f"{faction.get('name')}: {KEY} must be an object")
    for entry in key.get("extra_squadrons") or []:
        if not entry.get("aircraft") or not entry.get("primary"):
            raise ValueError(f"{faction.get('name')}: extra squadron needs aircraft and primary: {entry}")
    for aircraft, skill in (key.get("skill") or {}).items():
        if skill not in SKILLS:
            raise ValueError(
                f"{faction.get('name')}: skill '{skill}' for {aircraft} is not one of {', '.join(SKILLS)}"
            )
    return key


def _side_points(theater: Any, side: str, inverted: bool) -> list[Any]:
    """The side's control points as they will start (after an inversion)."""
    from game.theater.player import Player

    out = []
    for cp in theater.controlpoints:
        start = cp.starting_coalition
        if start.is_neutral:
            continue
        if inverted:  # as GameGenerator.prepare_theater turns them
            start = Player.BLUE if cp.captured_invert else Player.RED
        if (side == "blue") == start.is_blue:
            out.append(cp)
    return out


def _parking(cp: Any) -> int:
    """Parking spots of an airfield (0 when Retribution cannot tell)."""
    try:
        return sum(1 for _ in cp.parking_slots)
    except Exception:  # noqa: BLE001 - only a sort key
        return 0


def _aircraft_names(config: Any) -> set[str]:
    return {str(a) for a in (config.aircraft or [])}


def add_extra_squadrons(
    air_wing_config: Any, theater: Any, side: str, key: dict[str, Any], inverted: bool = False
) -> list[str]:
    """Adds the key's extra squadrons to the campaign's air wing config (in place).
    Returns one log line per squadron added."""
    from game.campaignloader.campaignairwingconfig import SquadronConfig
    from game.theater.controlpoint import ControlPointType

    lines: list[str] = []
    points = _side_points(theater, side, inverted)
    airbases = [cp for cp in points if cp.cptype is ControlPointType.AIRBASE]
    by_name = {cp.name: cp for cp in points}
    for entry in key.get("extra_squadrons") or []:
        aircraft = entry["aircraft"] if isinstance(entry["aircraft"], list) else [entry["aircraft"]]
        count = int(entry.get("count", 1))
        wanted = [by_name[b] for b in entry.get("bases") or [] if b in by_name]
        for b in entry.get("bases") or []:
            if b not in by_name:
                lines.append(f"base '{b}' is not a {side} control point; skipped")
        size = int(entry.get("size", 12))

        def free(cp: Any) -> int:  # parking left after the squadrons already there
            return _parking(cp) - sum(c.max_size for c in air_wing_config.by_location.get(cp, []))

        if not wanted:
            # Airfields that already fly the type, then the rest; each by free parking, and
            # only where a whole squadron still fits (Retribution fills squadrons up to the
            # parking, so an extra one on a full field takes aircraft from the others).
            flying = sorted(
                (cp for cp in airbases
                 if any(_aircraft_names(c) & set(aircraft)
                        for c in air_wing_config.by_location.get(cp, []))),
                key=lambda cp: -free(cp),
            )
            rest = sorted((cp for cp in airbases if cp not in flying), key=lambda cp: -free(cp))
            wanted = [cp for cp in flying + rest if free(cp) >= size] or flying + rest
        if not wanted:
            lines.append(f"no {side} airfield for {aircraft[0]}; extra squadrons skipped")
            continue
        for i in range(count):
            base = wanted[i % len(wanted)]
            name = entry.get("name")
            if name and count > 1:
                name = f"{name} {i + 1}"
            data = {
                "primary": entry["primary"],
                "secondary": entry.get("secondary", "any"),
                "aircraft": aircraft,
                "size": size,
            }
            if name:
                data["name"] = name
            if entry.get("nickname"):
                data["nickname"] = entry["nickname"]
            air_wing_config.by_location.setdefault(base, []).append(SquadronConfig.from_data(data))
            lines.append(f"+{data['size']} {aircraft[0]} ({data['primary']}) at {base.name}"
                         + (f" as {name}" if name else ""))
    return lines


def skill_for(keys: dict[str, Any], side: str, aircraft: Any) -> Optional[str]:
    """The key's skill for this side's aircraft (a Retribution AircraftType), or None."""
    skills = ((keys or {}).get(side) or {}).get("skill") or {}
    if not skills:
        return None
    names = {
        str(getattr(aircraft, "variant_id", "")),
        str(getattr(aircraft, "display_name", "")),
    }
    try:
        names.add(aircraft.dcs_unit_type.id)
    except AttributeError:
        pass
    for name, skill in skills.items():
        if name != "*" and name in names:
            return skill
    return skills.get("*")
