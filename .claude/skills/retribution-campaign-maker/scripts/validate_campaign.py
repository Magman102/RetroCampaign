"""Checks a campaign the way Retribution and the RetroCampaign converter will load it,
then (unless --no-convert) runs the converter on it end to end.

    python validate_campaign.py CAMPAIGN.yaml [--no-convert] [--install] [--blue NAME] [--red NAME]

Exit code 0 = no errors (warnings may remain). Errors are things that make Retribution
skip or replace something silently (an unknown unit name makes it drop the WHOLE faction
and fall back to "USA 2005" / "Russia 1990"), or make the campaign fail to load.

Also checks every route point in <id>.roads.json (beside the yaml) against the DCS map's
own chart roads (dcs_landclass.py): one warning summing up the points with no chart road
within 150 m (minor roads are not on the charts; check them in the mission editor).
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402

import yaml  # noqa: E402

#: Converter ERROR lines that come from the PC, not the campaign: a broken faction file in
#: Retribution's own folders, or a payload file of an installed aircraft pydcs cannot parse.
ENVIRONMENT_NOISE = [r"Unable to load faction : resources", r"pydcs: Failed to parse Lua",
                     r"Cannot read registry keys on non-Windows OS"]  # the cloud computer (Linux): no DCS registry

errors: list[str] = []
warnings: list[str] = []

#: Faction unit lists (Faction attributes) that can hold mod units.
UNIT_LISTS = ("aircraft", "awacs", "tankers", "frontline_units", "artillery_units", "logistics_units",
              "air_defense_units", "infantry_units", "missiles", "naval_units")

#: Preset location kind -> the GroupTask (enum name) a ground_forces preset must do there: the
#: first task Retribution's start_generator asks for. Other kinds never read ground_forces.
OVERRIDE_TASK = {"long_range_sams": "LORAD", "medium_range_sams": "MERAD", "short_range_sams": "SHORAD",
                 "aaa": "AAA", "armor_groups": "BASE_DEFENSE"}


def mod_package(unit) -> str:
    """'' for a stock DCS unit, else the Retribution pydcs_extensions package that defines it
    (the mod a player needs): 'highdigitsams' for the SA-17 launcher."""
    module = getattr(getattr(unit, "dcs_unit_type", None), "__module__", "") or ""
    return module.split(".")[1] if module.startswith("pydcs_extensions.") else ""


def err(t: str) -> None:
    errors.append(t)
    print("ERROR:  ", t, flush=True)


def warn(t: str) -> None:
    warnings.append(t)
    print("WARNING:", t, flush=True)


def year_of(text) -> int | None:
    m = re.search(r"(1[89]\d\d|20\d\d)", str(text or ""))
    return int(m.group(1)) if m else None


#: Service-entry years for units Retribution lists without one ("?"), so era checks still
#: catch them. Regex on the unit name (case ignored) -> year; first match wins.
ERA_OVERRIDES = [
    (r"\bigla-s\b", 2004), (r"\bigla\b", 1983), (r"\bstinger\b", 1981),
    (r"\bstrela-2\b|\bsa-7\b", 1968), (r"\bstrela-10\b|\bsa-13\b", 1976), (r"\btor\b|\bsa-15\b", 1986),
    (r"\btunguska\b|\bsa-19\b", 1982), (r"\bavenger\b", 1990), (r"\blinebacker\b", 1997),
    (r"\bt-90\b", 1992), (r"\bbmp-3\b", 1987),
]


def era_year(name: str, t) -> int | None:
    y = year_of(getattr(t, "year_introduced", None))
    if y:
        return y
    for rx, yr in ERA_OVERRIDES:
        if re.search(rx, name, re.I):
            return yr
    return None


def check_faction_names(label: str, data: dict, start_year: int | None) -> None:
    """Every name, one by one, so all bad names are reported at once."""
    from game.dcs.aircrafttype import AircraftType
    from game.dcs.groundunittype import GroundUnitType
    from game.dcs.shipunittype import ShipUnitType
    from game.armedforces.forcegroup import ForceGroup
    from converter.wwii_pack import TYPES as WWII_PACK
    import dcs.countries

    if data.get("country") not in {c.name for c in dcs.countries.country_dict.values()}:
        err(f"{label}: country '{data.get('country')}' is not a DCS country (catalog.py countries)")
    lists = {
        "aircrafts": AircraftType, "awacs": AircraftType, "tankers": AircraftType,
        "frontline_units": GroundUnitType, "artillery_units": GroundUnitType,
        "infantry_units": GroundUnitType, "logistics_units": GroundUnitType,
        "air_defense_units": GroundUnitType, "missiles": GroundUnitType,
        "naval_units": ShipUnitType,
    }
    for key, cls in lists.items():
        for name in data.get(key, []) or []:
            try:
                t = cls.named(name)
            except Exception:
                err(f"{label}: {key} '{name}' is not a Retribution unit name (catalog.py)")
                continue
            if getattr(t.dcs_unit_type, "id", None) in WWII_PACK:
                err(f"{label}: {name} needs the paid WWII Assets Pack; take a core DCS unit")
            y = era_year(name, t)
            if start_year and y and y > start_year:
                warn(f"{label}: {name} entered service in {y}, after the campaign starts ({start_year})")
    if data.get("jtac_unit"):
        try:
            AircraftType.named(data["jtac_unit"])
        except Exception:
            err(f"{label}: jtac_unit '{data['jtac_unit']}' is not an aircraft name")
    for g in data.get("preset_groups", []) or []:
        try:
            ForceGroup.from_preset_group(g)
        except Exception:
            err(f"{label}: preset_groups '{g}' does not exist (catalog.py groups)")
    for key in ("carriers",):
        for ship in (data.get(key) or {}):
            try:
                ShipUnitType.named(ship)
            except Exception:
                err(f"{label}: carriers key '{ship}' is not a ship name")
    for needed in ("aircrafts", "frontline_units", "artillery_units", "logistics_units", "infantry_units"):
        if not data.get(needed):
            warn(f"{label}: '{needed}' is empty; Retribution's ground war / procurement needs it")
    if not data.get("awacs"):
        warn(f"{label}: no AWACS (fine for nations without one, but no AEW&C flights)")
    if not data.get("tankers"):
        warn(f"{label}: no tankers")
    if (data.get("requirements") or {}):
        warn(f"{label}: needs mods {sorted(data['requirements'])}; anyone without them cannot fly it")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("campaign", type=Path)
    p.add_argument("--no-convert", action="store_true")
    p.add_argument("--install", action="store_true", help="pass --install to the converter")
    p.add_argument("--blue")
    p.add_argument("--red")
    p.add_argument("--convert-args", default="", help="extra converter switches, one string")
    a = p.parse_args()
    path = a.campaign.resolve()
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)

    print(f"== {path.name}")
    for key in ("name", "theater", "miz", "version", "squadrons"):
        if key not in data:
            err(f"missing required field '{key}'")
    if errors:
        return 1
    if str(data["version"]) != "10.9":
        warn(f"version is {data['version']}; this Retribution source is format 10.9")
    if not (path.parent / data["miz"]).is_file():
        err(f"miz '{data['miz']}' not next to the yaml")
        return 1
    start = data.get("recommended_start_date")
    start_year = start.year if isinstance(start, (datetime.date, datetime.datetime)) else None
    if start is None:
        warn("no recommended_start_date: the converter will use today's date")

    _ret.setup()
    from game.campaignloader.campaign import Campaign
    from game.dcs.aircrafttype import AircraftType
    from game.ato.flighttype import FlightType
    from game.factions import FACTIONS
    from game.factions.faction import Faction
    from game.theater.controlpoint import ControlPointType

    # ---- factions
    factions = {}
    for side, key in (("blue", "recommended_player_faction"), ("red", "recommended_enemy_faction")):
        forced = a.blue if side == "blue" else a.red
        value = forced or data.get(key)
        if isinstance(value, dict):
            check_faction_names(f"{side} faction '{value.get('name')}'", value, start_year)
            try:
                factions[side] = Faction.from_dict(value)
            except Exception as ex:  # noqa: BLE001
                err(f"{side} faction does not load: {type(ex).__name__}: {ex}")
        elif value:
            try:
                factions[side] = FACTIONS[value]
            except KeyError:
                err(f"{side} faction '{value}' is not known to the converter's Retribution "
                    "(catalog.py factions); it would silently become the default")
        else:
            warn(f"no {key}: Retribution uses its default")
    if errors:
        print(f"\n{len(errors)} errors, {len(warnings)} warnings")
        return 1

    # ---- Retribution's mod switches (ModSettings). A faction loses every mod aircraft,
    # vehicle or ship whose switch the campaign's `settings` leave off (A-4E-C needs
    # a4_skyhawk: true): its squadrons silently become another type, with no log line.
    import copy
    import dataclasses
    from game.theater.start_generator import ModSettings

    mod_fields = [f.name for f in dataclasses.fields(ModSettings)]
    camp_settings = data.get("settings") or {}

    def _in_game(fac, ms):
        """The faction as Retribution plays it: after `apply_mod_settings` with these switches."""
        f2 = copy.deepcopy(fac)
        f2.apply_mod_settings(ms)
        return f2

    def _units(f2):
        return {getattr(u, "display_name", None) or str(u) for attr in UNIT_LISTS for u in getattr(f2, attr, None) or []}

    def _presets(f2):
        return {g.name for g in f2.preset_groups or []}

    def _switches(fac, lost, pick) -> list[str]:
        """The switches, off now, that bring back any of `lost` (pick: _units or _presets)."""
        return sorted(n for n in mod_fields if not getattr(base_ms, n)
                      and any(x in pick(_in_game(fac, dataclasses.replace(base_ms, **{n: True}))) for x in lost))

    base_ms = ModSettings(**{n: bool(camp_settings.get(n)) for n in mod_fields})
    all_on = ModSettings(**{n: True for n in mod_fields})
    in_game: dict = {}  # side -> the faction after the campaign's mod switches
    dropped_presets: dict = {}  # side -> {preset group: [switches that keep it]}
    for side, fac in factions.items():
        game_fac = in_game[side] = _in_game(fac, base_ms)
        full_fac = _in_game(fac, all_on)
        # Only what the faction lists: a switch can also ADD a type (f_15_idf puts the F-15I beside
        # every F-15E Suite 4+), and leaving that one out loses nothing.
        lost = sorted((_units(full_fac) & _units(fac)) - _units(game_fac))
        if lost:
            need = _switches(fac, lost, _units)
            err(f"{side} faction '{fac.name}': Retribution removes {lost} unless the campaign turns on its mod "
                f"switch(es) {need}: add them to the spec's campaign.settings (e.g. "
                f"`{need[0] if need else 'a4_skyhawk'}: true`) if the players have the mod, or use stock units "
                "(catalog.py ... --stock); otherwise their squadrons silently become another aircraft")
        # Preset groups go the same way (SA-17, S-300PS... need high_digit_sams): unused ones
        # are harmless, but a `system:` naming one falls back to a random group (checked below).
        lost_p = sorted(_presets(full_fac) - _presets(game_fac))
        if lost_p:
            dropped_presets[side] = {g: _switches(fac, [g], _presets) for g in lost_p}
            need = sorted({s for v in dropped_presets[side].values() for s in v})
            warn(f"{side} faction '{fac.name}': Retribution drops preset group(s) {lost_p} unless the campaign "
                 f"turns on {need}; no site will use them")
        # Mod units that reach the game: DCS cannot spawn them without the mod, and only the
        # faction's `requirements` tells a player he needs it.
        used: dict[str, set] = {}
        for attr in UNIT_LISTS:
            for u in getattr(game_fac, attr, None) or []:
                if mod_package(u):
                    used.setdefault(mod_package(u), set()).add(getattr(u, "display_name", None) or str(u))
        for g in game_fac.preset_groups or []:
            for u in g.units:
                if mod_package(u):
                    used.setdefault(mod_package(u), set()).add(f"{u} (preset group {g.name})")
        if used and not (game_fac.requirements or {}):
            for pkg, names in sorted(used.items()):
                err(f"{side} faction '{fac.name}': {sorted(names)} need the '{pkg}' mod (Retribution's "
                    "pydcs_extensions), but the faction lists no `requirements`: nobody is told to install it "
                    "and DCS cannot spawn them without it. Use stock units (catalog.py ground/groups --stock), "
                    "or add the mod to `requirements` if every player has it")
    if errors:
        print(f"\n{len(errors)} errors, {len(warnings)} warnings")
        return 1

    # ---- theater, exactly as the converter loads it
    campaign = Campaign.from_file(path)
    print(f"Loading the {data['theater']} theater through Retribution...", flush=True)
    try:
        theater = campaign.load_theater(campaign.advanced_iads)
    except Exception as ex:  # noqa: BLE001 - the loader's own crash IS the finding
        import traceback

        where = traceback.extract_tb(ex.__traceback__)[-1]
        err(f"Retribution cannot load the miz: {type(ex).__name__}: {ex} (in {Path(where.filename).name}:"
            f"{where.lineno} {where.name}). Common causes: two identical consecutive points in a route or "
            "convoy spawn, a route end nearest the wrong base, a group with no units")
        print(f"\n{len(errors)} errors, {len(warnings)} warnings")
        return 1
    cps = list(theater.controlpoints)
    owner = {}
    print(f"\n{len(cps)} control points:")
    for cp in cps:
        sc = cp.starting_coalition
        side = "blue" if sc.is_blue else ("red" if sc.is_red else "neutral")
        owner[cp.name] = side
        pl = cp.preset_locations
        counts = {k: len(getattr(pl, k)) for k in (
            "long_range_sams", "medium_range_sams", "short_range_sams", "aaa", "ewrs", "armor_groups",
            "factories", "ammunition_depots", "strike_locations", "missile_sites", "coastal_defenses",
            "ships", "motorpools", "iads_command_center", "iads_connection_node", "iads_power_source")}
        shown = ", ".join(f"{k}={v}" for k, v in counts.items() if v)
        links = ", ".join(sorted(c.name for c in cp.connected_points))
        print(f"  [{side:7}] {cp.name} ({cp.cptype.name}) links: {links or '-'}; {shown or 'no objectives'}")
        if cp.cptype in (ControlPointType.AIRBASE, ControlPointType.FOB) and side != "neutral":
            if not cp.connected_points and cp.cptype == ControlPointType.FOB:
                warn(f"FOB {cp.name} has no supply route (it can never be reinforced or form a front)")
    fronts = [(cp.name, o.name) for cp in cps for o in cp.connected_points
              if owner.get(cp.name) == "blue" and owner.get(o.name) == "red"]
    print(f"\nFronts at start (blue-red routes): "
          f"{fronts or 'none: a neutral base or a missing route sits between the sides'}")
    # Fronts close together (SKILL.md "Few fronts, far apart"); the converter's own measure.
    from converter import links as conv_links

    apart = conv_links.merge_distance(data)
    pairs = [(cp, o) for cp in cps for o in cp.connected_points if (cp.name, o.name) in fronts]
    spots = [conv_links._front_point(*pair) for pair in pairs]
    for i, (cp, o) in enumerate(pairs):
        for j in range(i):
            km = math.dist(spots[i], spots[j]) / 1000
            if km < apart:
                near = pairs[j]
                warn(f"FRONTS {cp.name} - {o.name} and {near[0].name} - {near[1].name} are {km:.0f} km apart (under {apart:g}): "
                     "each is thin; make them one (the converter does where their bases are linked behind the lines)")
    if len(pairs) > 4:
        warn(f"FRONTS {len(pairs)} fronts share each side's vehicles; 2 or 3 fight better")
    for side in ("blue", "red"):
        mine = [cp for cp in cps if owner[cp.name] == side]
        if not any(cp.preset_locations.factories
                   or any(s.category == "factory" for s in cp.preset_locations.scenery) for cp in mine):
            warn(f"{side} has no factory: it can never buy ground units")
        if not mine:
            err(f"{side} owns no control point")

    # ---- DCS's own bases first (ingame.py): a FOB beside a DCS heliport should use its pads
    import ingame

    real = data.get(ingame.YAML_KEY) or {}
    for cp in cps:
        if cp.cptype != ControlPointType.FOB or (real.get(cp.name) or {}).get("heliport"):
            continue
        near = ingame.heliports_near(data["theater"], cp.position.x, cp.position.y, ingame.HELIPORT_M,
                                     {o.name for o in cps} | {e.get("heliport") for e in real.values()})
        if near:
            d, h = near[0]
            warn(f"FOB {cp.name} places its own pads {d:.0f} m from the DCS heliport {h['name']} "
                 f"({len(h['pads'])} pads): rebuild with build_campaign.py, which uses the heliport")

    # ---- objectives vs faction
    def has_task(fac, task: str) -> bool:
        return any(any(t.description == task for t in g.tasks) for g in fac.preset_groups)

    for side, fac in factions.items():
        mine = [cp for cp in cps if owner[cp.name] == side]
        for attr, task in (("long_range_sams", "LORAD"), ("medium_range_sams", "MERAD"),
                           ("short_range_sams", "SHORAD"), ("ewrs", "EarlyWarningRadar")):
            n = sum(len(getattr(cp.preset_locations, attr)) for cp in mine)
            if n and not has_task(fac, task) and task not in ("SHORAD", "EarlyWarningRadar"):
                warn(f"{side} has {n} {task} sites but faction '{fac.name}' has no {task} preset group: "
                     "they are downgraded or left empty")
        n = sum(len(cp.preset_locations.missile_sites) for cp in mine)
        if n and not fac.missiles:
            warn(f"{side} has {n} missile sites but no 'missiles' in its faction")
        n = sum(len(cp.preset_locations.ships) for cp in mine)
        if n and not fac.naval_units:
            warn(f"{side} has {n} ship sites but no 'naval_units'")
        for cp in mine:
            if cp.cptype == ControlPointType.AIRCRAFT_CARRIER_GROUP and not any(
                    u.unit_class.value == "AircraftCarrier" for u in fac.naval_units | set(fac.carriers)):
                warn(f"carrier {cp.name}: faction '{fac.name}' has no aircraft carrier; it will not appear")
            if cp.cptype == ControlPointType.LHA_GROUP and not any(
                    u.unit_class.value == "HelicopterCarrier" for u in fac.naval_units | set(fac.carriers)):
                warn(f"LHA {cp.name}: faction '{fac.name}' has no helicopter carrier; it will not appear")
    # ground_forces (the spec's `system:`): Retribution's start_generator.get_unit_group_for_task
    # uses the preset only if the faction still has it after the mod switches and it does the
    # site's first task; otherwise it logs "Override in ground_forces failed" and puts a random
    # group there (the SA-17 sites of Steel Crescent 2024 all became SA-2s).
    for tgo_name, preset in (data.get("ground_forces") or {}).items():
        found = [(cp, kind) for cp in cps for kind in ("long_range_sams", "medium_range_sams", "short_range_sams",
                 "aaa", "ewrs", "armor_groups", "coastal_defenses", "missile_sites", "ships")
                 for loc in getattr(cp.preset_locations, kind) if loc.original_name == tgo_name]
        if not found:
            err(f"ground_forces '{tgo_name}': no such group in the miz")
            continue
        cp, kind = found[0]
        side = owner[cp.name]
        fac = in_game.get(side)
        if fac is None:
            continue
        label = f"ground_forces {tgo_name} = '{preset}'"
        if kind not in OVERRIDE_TASK:
            warn(f"{label}: Retribution never reads ground_forces for {kind} (it picks a random group for "
                 "the task); drop the `system:`")
            continue
        groups = {g.name: g for g in fac.preset_groups or []}
        if preset in dropped_presets.get(side, {}):
            need = dropped_presets[side][preset]
            err(f"{label}: Retribution drops preset '{preset}' from {fac.name} unless the campaign turns on "
                f"{need}, so this site silently becomes a random group. Use a stock preset "
                f"(catalog.py groups --stock), or add `{need[0] if need else '?'}: true` to campaign.settings "
                "if the players have the mod")
        elif preset not in groups:
            err(f"{label}: not in {fac.name}'s preset_groups, so Retribution ignores it and puts a random "
                "group there; add it to the faction's preset_groups")
        elif OVERRIDE_TASK[kind] not in {t.name for t in groups[preset].tasks}:
            err(f"{label}: preset tasks {sorted(t.name for t in groups[preset].tasks)}, but this {kind} site asks "
                f"for {OVERRIDE_TASK[kind]}, so Retribution puts a random {OVERRIDE_TASK[kind]} group there; "
                "change the objective's type or its system")

    # ---- squadrons
    import best_module
    import runways

    rwy_data = runways.load(data["theater"])
    print("\nRunways of the airfields with fixed-wing squadrons:")
    for cp in cps:
        if cp.cptype == ControlPointType.AIRBASE:
            r = runways.info(data["theater"], cp.name, rwy_data)
            print(f"  {cp.name:24} {r['length_m'] or '?':>5} m  {r['surface'] or '?'} ({r['source'] or 'no data'})")
    by_name = {cp.name: cp for cp in cps}
    by_id = {cp.dcs_airport.id: cp for cp in cps if getattr(cp, "dcs_airport", None) is not None}
    tasks_seen: dict[str, set] = {"blue": set(), "red": set()}
    for key, entries in (data.get("squadrons") or {}).items():
        cp = by_id.get(key) if isinstance(key, int) else by_name.get(key)
        if cp is None:
            err(f"squadrons: base '{key}' is not a control point of this campaign")
            continue
        side = owner[cp.name]
        fac = factions.get(side)
        if cp.cptype == ControlPointType.OFF_MAP and entries:
            # Retribution air-starts these; the converter's runtime cannot, so they never
            # fly in the converted mission (it logs "cannot fly in DCS" at start). Found in
            # Five-Day War (Tu-22M3, A-50, IL-78M at Shaykovka) and Herbststurm II.
            warn(f"{cp.name} is an off-map spawn with {len(entries)} squadron(s): they never fly in the "
                 "converted mission; base them on the nearest rear airfield on the map")
        for e in entries or []:
            try:
                primary = FlightType(e["primary"])
            except Exception:
                err(f"{cp.name}: primary '{e.get('primary')}' is not a task (catalog.py tasks)")
                continue
            if primary == FlightType.INTERCEPTION:
                err(f"{cp.name}: 'Intercept' is not a usable primary task")
            sec = e.get("secondary")
            if isinstance(sec, str) and sec not in ("any", "air-to-air", "air-to-ground"):
                err(f"{cp.name}: secondary '{sec}' must be a list or any / air-to-air / air-to-ground")
            elif isinstance(sec, list):
                for s in sec:
                    try:
                        FlightType(s)
                    except Exception:
                        err(f"{cp.name}: secondary task '{s}' is unknown")
            names = e.get("aircraft") or []
            if not names:
                err(f"{cp.name}: squadron {primary.value} lists no aircraft")
                continue
            first = None
            for n in names:
                try:
                    first = AircraftType.named(e.get("aircraft_type") or n)
                    break
                except Exception:
                    continue
            if first is None:
                warn(f"{cp.name}: none of {names} is an aircraft name (squadron names are fine only if "
                     "they exist in resources/squadrons)")
                continue
            tasks_seen[side].add(primary.value)
            if fac and first not in fac.aircraft | fac.awacs | fac.tankers:
                warn(f"{cp.name}: {first.variant_id} is not in {side} faction '{fac.name}'; Retribution "
                     "will substitute another aircraft able to fly " + primary.value)
            if not first.capable_of(primary):
                err(f"{cp.name}: {first.variant_id} cannot fly its primary task {primary.value}")
            # ControlPoint.can_operate needs a running game; the same rules by base type:
            kind = cp.cptype
            ok = True
            if kind == ControlPointType.AIRCRAFT_CARRIER_GROUP:
                ok = first.carrier_capable
            elif kind == ControlPointType.LHA_GROUP:
                ok = first.lha_capable
            elif kind == ControlPointType.FOB:
                ok = first.helicopter or bool(getattr(cp, "ground_spawns_roadbase", None))
            if not ok:
                err(f"{cp.name} ({kind.name}) cannot operate {first.variant_id}")
            if side == "neutral":
                warn(f"{cp.name} is neutral; its squadrons are ignored")
            # Runways (SKILL.md): fixed wing needs a hard runway long enough for it.
            if kind == ControlPointType.AIRBASE and not first.helicopter:
                status, text = runways.check(data["theater"], cp.name, first.variant_id, rwy_data)
                if status == "fail":
                    err(f"RUNWAY {text} ({primary.value} squadron)")
                elif status == "unknown":
                    warn(f"RUNWAY {text}")
            # Best module (SKILL.md): the best DCS version that fits the year and nation.
            better, note = best_module.best(first.variant_id, start_year or 9999,
                                            getattr(getattr(fac, "country", None), "name", "") if fac else "")
            if better != first.variant_id:
                warn(f"{cp.name}: {first.variant_id} squadron ({primary.value}) - use {better} ({note})")
    for side in ("blue", "red"):
        missing = {"BARCAP", "CAS", "SEAD", "Transport"} - tasks_seen[side]
        if missing:
            warn(f"{side} has no squadron with primary {sorted(missing)} (they may still fly it as secondary)")

    # ---- route points on DCS chart roads (dcs_landclass.py; <id>.roads.json beside the yaml)
    roads_file = path.parent / f"{path.stem}.roads.json"
    dcs_done = False
    if roads_file.is_file():
        # The DCS terrain's painted roads first (dcs_surface.py: the network the map has).
        import dcs_charts
        import dcs_surface

        import rn4

        net = rn4.for_theater(str(data["theater"]))
        srf = net or dcs_surface.for_theater(str(data["theater"]))
        mod = rn4 if net is not None else dcs_surface
        if srf is not None:
            dcs_done = True
            routes = json.loads(roads_file.read_text(encoding="utf-8"))
            lite = dcs_charts.LiteTerrain(str(data["theater"]))
            tot = {}
            off_routes = []
            for e in routes.values():
                chk = mod.check_route_points(srf, e, lite)
                for k, v in chk["counts"].items():
                    tot[k] = tot.get(k, 0) + v
                if chk["counts"].get("off"):
                    off_routes.append(f"{e['from']} - {e['to']} {chk['counts']['off']}")
            print("\nRoute points vs " + ("DCS road network" if net is not None else "DCS terrain roads") + ": "
                  + mod.summary_line({"counts": tot, "n": sum(tot.values())}))
            if tot.get("off"):
                warn(f"{tot['off']} route points are more than {dcs_surface.ROAD_NEAR_M:.0f} m from any DCS road "
                     f"({len(off_routes)} routes: {', '.join(off_routes)}): convoys drive On Road, so add a `via` "
                     "on the right road and rerun roads.py (it lists them as OFF-ROAD)")
    if roads_file.is_file() and not dcs_done:
        import dcs_landclass

        lc = dcs_landclass.for_theater(str(data["theater"]))
        if lc is None:
            print("\nRoute road check skipped: DCS raster charts not found")
        else:
            routes = json.loads(roads_file.read_text(encoding="utf-8"))
            tot: dict[str, int] = {}
            off_routes = []
            for e in routes.values():
                chk = dcs_landclass.check_route_points(lc, e)
                for k, v in chk["counts"].items():
                    tot[k] = tot.get(k, 0) + v
                n_off = chk["counts"].get("off", 0)
                if n_off:
                    off_routes.append(f"{e['from']} - {e['to']} {n_off}")
            n = sum(tot.values())
            print(f"\nRoute points vs DCS chart roads: {tot.get('on', 0)}/{n} on, {tot.get('near', 0)} near "
                  f"(<{dcs_landclass.NEAR_ROAD_M:.0f} m), {tot.get('off', 0)} off, {tot.get('town', 0)} in towns, "
                  f"{tot.get('hidden', 0)} under overprint")
            if tot.get("off"):
                warn(f"{tot['off']} route points have no DCS chart road within {dcs_landclass.NEAR_ROAD_M:.0f} m "
                     f"({len(off_routes)} routes: {', '.join(off_routes)}); minor roads are not on the charts: "
                     "check them in the mission editor (roads.py lists them; --snap-charts for the near ones)")

    # ---- density and depth vs the campaigns that play well (layers.py; the spec beside the yaml)
    spec_file = path.parent / f"{path.stem}.spec.yaml"
    if spec_file.is_file():
        try:
            import layers

            print()
            S = layers.read_spec(spec_file)
            for lvl, text in layers.check_lines(S):
                if lvl == "warn":
                    warn(text)
                elif not text.startswith("== Strike targets"):
                    print(text)
            # the strike target scorecard goes at the very end of validate.log (targets.py)
            import targets

            SCORECARD.append(targets.scorecard_text(targets.scorecard(S, path.parent / "build_report.txt")))
        except Exception as ex:  # noqa: BLE001 - the density check must never stop validation
            print(f"(density check skipped: {type(ex).__name__}: {ex})")

    print(f"\nRetribution checks: {len(errors)} errors, {len(warnings)} warnings")
    if errors:
        return 1
    if a.no_convert:
        return 0

    # ---- the converter itself, as the owner runs it
    py = _ret.CONVERTER / ".venv" / "Scripts" / "python.exe"
    if not py.exists():  # Linux / macOS venv layout
        py = _ret.CONVERTER / ".venv" / "bin" / "python"
    if not py.exists():  # a git worktree without its own venv: the Python running this
        py = Path(sys.executable)
    cmd = [str(py), "-m", "converter",
           "--campaign", str(path), "--seed", "1"]
    if a.blue:
        cmd += ["--blue", a.blue]
    if a.red:
        cmd += ["--red", a.red]
    if a.install:
        cmd += ["--install"]
    cmd += a.convert_args.split()
    print("\nRunning the converter:", " ".join(f'"{c}"' if " " in c else c for c in cmd), flush=True)
    r = subprocess.run(cmd, cwd=str(_ret.CONVERTER), capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    out = (r.stdout or "") + (r.stderr or "")
    tail = out.strip().splitlines()
    print("\n".join(line for line in tail if line.startswith(("WARNING", "ERROR", "Traceback")))[:6000])
    print("\n".join(tail[-12:]))
    log = _ret.CONVERTER / "out" / re.sub(r"[^A-Za-z0-9_-]+", "_", path.stem).strip("_") / "convert_log.txt"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(out, encoding="utf-8")
    print(f"(full converter output: {log})")
    if r.returncode != 0:
        print("CONVERTER FAILED")
        return 1
    noise = [line for line in sorted({l for l in tail if l.startswith("ERROR")}) if any(
        re.search(rx, line) for rx in ENVIRONMENT_NOISE)]
    if noise:
        print("Not about this campaign (this PC's Retribution / DCS install):")
        for line in noise:
            print("  ", line)
    seen = sorted({line for line in tail if line.startswith("ERROR")} - set(noise))
    if seen:
        print(f"CONVERTER RAN, BUT RETRIBUTION REPORTED {len(seen)} ERRORS (fix them):")
        for line in seen:
            print("  ", line)
        return 1
    print("CONVERTER OK")
    return 0


#: printed after everything else (main): the crowding and depth scorecard of the campaign
SCORECARD: list[str] = []

if __name__ == "__main__":
    code = main()
    if SCORECARD:
        print("\n" + "\n".join(SCORECARD))
    sys.exit(code)
