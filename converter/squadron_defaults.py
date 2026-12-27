"""Default secondary tasks for squadrons that have none (owner, 2026-11-25).

A Retribution campaign gives each squadron a primary task and, optionally, a
`secondary` list or alias ("air-to-ground", "air-to-air", "any"). Without one the
squadron flies only its primary task (campaignairwingconfig.py: secondary = []). In
"The Falcon went over the mountain" only 2 squadrons have one, so red had no squadron
for DEAD, escort or SEAD escort: no DEAD package could form, and every strike that
needed an escort was scrubbed. Red flew AEW&C, tankers, CAP and late CAS only.

Here a squadron whose auto-assignable tasks are its primary task alone gets the
family of that task, as the campaign's own "secondary" alias would give it:
  * an air-to-ground primary (CAS, BAI, STRIKE, SEAD, DEAD, ...) -> "air-to-ground"
  * an air-to-air primary (BARCAP, TARCAP, ESCORT, SWEEP, INTERCEPTION) -> "air-to-air"
Support squadrons (AEW&C, tankers, transports) keep their one task. Retribution's
Squadron.set_auto_assignable_mission_types keeps only tasks the aircraft can fly.
"""
from __future__ import annotations

from typing import Any


def fill(game: Any) -> list[str]:
    """Widens primary-only squadrons in `game`. Returns one line per squadron changed."""
    from game.ato.flighttype import FlightType

    a2g = [t for t in FlightType if t.is_air_to_ground and t is not FlightType.AIR_ASSAULT]
    a2a = [t for t in FlightType if t.is_air_to_air]
    changed: list[str] = []
    for coalition in (game.blue, game.red):
        for squadron in coalition.air_wing.iter_squadrons():
            primary = squadron.primary_task
            if set(squadron.auto_assignable_mission_types) - {primary}:
                continue  # the campaign gave it a secondary
            family = a2g if primary.is_air_to_ground else a2a if primary.is_air_to_air else None
            if family is None:
                continue
            squadron.set_auto_assignable_mission_types([primary, *family])
            added = sorted(t.name for t in squadron.auto_assignable_mission_types if t is not primary)
            if added:
                side = "blue" if coalition is game.blue else "red"
                changed.append(f"{side} {squadron.name} ({squadron.aircraft.display_name}, {primary.name}): + {', '.join(added)}")
    return changed
