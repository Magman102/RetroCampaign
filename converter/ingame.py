"""FOBs on what DCS itself has there: its heliport, its barracks (owner 2026-12-28).

Starfighter Summer put two FOBs on real DCS bases and then placed six pads and a compound of
its own beside the map's: "it should prioritize ingame objects instead of placing its own".
The campaign maker finds the map's own heliport and buildings (its scripts/ingame.py) and
writes them into the campaign yaml; Retribution ignores the key:

    retrocampaign_ingame_bases:
      FOB Schwarzenbek:
        heliport: H FRG 04            # the DCS airbase, by pydcs name
        heliport_id: 56
        pads: 6                       # how many stands it has
        zell: [[x, y, heading], ...]  # clear ground for the two ZELL launchers (no in-game twin)
        supply: [x, y]                # clear ground for the airwing's warehouse object
        extra_pads: [[x, y, heading]] # only when the campaign asks for pads of its own besides
        buildings:                    # the map's buildings that are its compound
        - {type: KASERNE_FRG_01, role: command, id: '94619671', x: .., y: ..}

A FOB with nothing of DCS's near it has only `zell` and `supply`: clear ground beside its own pads.

In the mission a FOB on a heliport or in a barracks:
  - has the heliport as its one "pad" (`helipads[1].rcName` = the airbase's name). The runtime
    looks every pad up as an airbase already (airwing, captures, slots, stats), so nothing
    changes there. The entry has no x/y: rc_dress checks the ground under OUR pads by them.
  - gets the heliport's warehouse stocked like a FARP (dynamic spawn, unlimited fuel and
    munitions) in place of a pad group (miz.py setup_airports).
  - has map buildings as its FOB objective (`kind: scenery`, as Retribution's own scenery
    targets): they can be bombed, and stay ruins after a restart.
"""

from __future__ import annotations

import math
from typing import Any, Optional

KEY = "retrocampaign_ingame_bases"
#: Readable names of a FOB's own buildings, by role.
ROLE_NAMES = {"command": "Command Post", "barracks": "Barracks", "garage": "Garage"}
#: Radius (m) of a building's zone in the data: what Retribution's 16 ft trigger zone covers.
ZONE_M = 5.0


def _numbers(raw: Any, least: int) -> Optional[list[float]]:
    if not isinstance(raw, (list, tuple)) or len(raw) < least:
        return None
    try:
        return [float(v) for v in raw]
    except (TypeError, ValueError):
        return None


def parse(raw: Any, warnings: list[str]) -> dict[str, dict[str, Any]]:
    """The yaml's block, checked: {FOB name: entry}. A bad entry is dropped with a warning, so
    that FOB gets the converter's own pads and compound as before."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        warnings.append(f"{KEY} must map FOB names to their DCS base; ignored")
        return {}
    out: dict[str, dict[str, Any]] = {}
    for name, e in raw.items():
        if not isinstance(e, dict):
            warnings.append(f"{KEY} {name}: not a mapping; ignored")
            continue
        entry: dict[str, Any] = {
            "zell": [z for z in (_numbers(q, 3) for q in e.get("zell") or []) if z],
            "supply": _numbers(e.get("supply"), 2),
        }
        if e.get("heliport"):
            entry["heliport"] = str(e["heliport"])
            entry["extra_pads"] = [z for z in (_numbers(q, 3) for q in e.get("extra_pads") or []) if z]
        buildings = []
        for b in e.get("buildings") or []:
            try:
                buildings.append({"type": str(b["type"]), "role": str(b.get("role", "")),
                                  "x": float(b["x"]), "y": float(b["y"])})
            except (KeyError, TypeError, ValueError, AttributeError):
                warnings.append(f"{KEY} {name}: a building without type, x and y was left out")
        entry["buildings"] = buildings
        if entry.get("heliport") or any(entry.values()):
            out[" ".join(str(name).split())] = entry
    return out


def heliport_fobs(bases: dict[str, dict[str, Any]]) -> set[str]:
    """The FOBs whose campaign pads must stay as they are (links.standard_fob_pads)."""
    return {name for name, e in bases.items() if e.get("heliport")}


def _set_buildings(objective: dict[str, Any], name: str, buildings: list[dict[str, Any]],
                   next_id: int, reward: Any) -> int:
    """The FOB objective's units become the map's buildings. Returns the next free unit id."""
    units = []
    count: dict[str, int] = {}
    for b in buildings:
        role = ROLE_NAMES.get(b["role"], "Building")
        count[role] = count.get(role, 0) + 1
        label = f"{name} {role}" + (f" {count[role]}" if count[role] > 1 else "")
        pos = {"x": round(b["x"], 2), "y": round(b["y"], 2)}
        units.append({"id": next_id, "name": label, "dcsName": label, "pos": dict(pos), "alive": True,
                      "kind": "scenery", "mapType": b["type"],
                      "zone": {"name": label, "pos": pos, "radius": ZONE_M}})
        next_id += 1
    group = objective["groups"][0]
    centre = {"x": round(sum(b["x"] for b in buildings) / len(buildings), 2),
              "y": round(sum(b["y"] for b in buildings) / len(buildings), 2)}
    group["units"] = units
    group["pos"] = dict(centre)
    objective["groups"] = [group]
    objective["pos"] = dict(centre)
    objective["income"] = reward * len(units) if reward is not None else None
    return next_id


def apply(data: dict[str, Any], terrain: Any, bases: dict[str, dict[str, Any]], zell: bool,
          warnings: list[str]) -> list[dict[str, Any]]:
    """Puts the campaign's in-game bases into the exported data. Returns one line of facts per
    FOB: {fob, heliport, pads, buildings}. `terrain`: the pydcs terrain (airports by name)."""
    from .export import pad_name
    from .links import ZELL_CLEAR_M, ZELL_LAUNCHERS

    done: list[dict[str, Any]] = []
    if not bases:
        return done
    by_name = {" ".join(str(cp["name"]).split()): cp for cp in data["controlPoints"]}
    owned = {cp["dcsAirbaseId"] for cp in data["controlPoints"] if cp.get("dcsAirbaseId") is not None}
    next_id = max((u["id"] for o in data["objectives"] for g in o["groups"] for u in g["units"]), default=0) + 1
    for name, e in bases.items():
        cp = by_name.get(name)
        if cp is None or cp["type"] != "fob":
            warnings.append(f"{KEY}: the campaign has no FOB '{name}'; ignored")
            continue
        fact: dict[str, Any] = {"fob": cp["name"], "heliport": None, "pads": 0, "buildings": 0}
        if e.get("heliport"):
            airport = terrain.airports.get(e["heliport"])
            if airport is None or airport.id in owned:
                warnings.append(f"{cp['name']}: DCS heliport '{e['heliport']}' "
                                + ("is not on this map" if airport is None else "already belongs to another base")
                                + "; the FOB has the campaign's own pads")
            else:
                owned.add(airport.id)
                spots = len(airport.parking_slots)
                cp["ingameHeliport"] = {"id": airport.id, "name": airport.name, "pads": spots,
                                        "x": round(airport.position.x, 2), "y": round(airport.position.y, 2)}
                pads: list[dict[str, Any]] = [{"kind": "ingame", "rcName": airport.name, "spots": spots}]
                for i, (x, y, heading, *_rest) in enumerate(e["extra_pads"], 1):
                    pads.append({"kind": "single", "x": x, "y": y, "heading": heading,
                                 "rcName": pad_name(cp["name"], "FOB", i)})
                cp["helipads"] = pads
                fact.update(heliport=airport.name, pads=spots)
        # Clear ground for what the map has no twin of. The converter may have moved our own pads
        # since (links.standard_fob_pads): a spot on top of one is dropped, and its own way is kept.
        own = [(p["x"], p["y"]) for p in cp.get("helipads") or [] if "x" in p]

        def clear(spot: list[float]) -> bool:
            return all(math.hypot(spot[0] - x, spot[1] - y) >= ZELL_CLEAR_M for x, y in own)

        if zell and cp["owner"] != "neutral" and cp.get("helipads") and e["zell"] and all(map(clear, e["zell"])):
            base = pad_name(cp["name"], "FOB", 1).rsplit(" Pad ", 1)[0]
            cp["zellLaunchers"] = [
                {"type": dcs_type, "x": z[0], "y": z[1], "heading": z[2], "rcName": f"{base} {word}"}
                for (dcs_type, word), z in zip(ZELL_LAUNCHERS, e["zell"])]
        if e["supply"] and clear(e["supply"]):
            cp["supplyAt"] = {"x": e["supply"][0], "y": e["supply"][1]}
        if e["buildings"]:
            objective = next((o for o in data["objectives"]
                              if o["cp"] == cp["id"] and o["category"] == "fob" and o["groups"]), None)
            if objective is None:
                warnings.append(f"{cp['name']}: no FOB objective to put the map's buildings on")
            else:
                next_id = _set_buildings(objective, cp["name"], e["buildings"], next_id,
                                         objective.get("incomePerStatic"))
                fact["buildings"] = len(e["buildings"])
        if fact["heliport"] or fact["buildings"]:
            done.append(fact)
    return done
