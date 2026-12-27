"""Lists the names Retribution accepts, so factions and campaigns never use a name it
will reject. Every name printed in the first column is exactly what goes into a faction
or campaign file.

    python catalog.py aircraft [FILTER] [--year 2008] [--origin Russia] [--stock]
    python catalog.py ground   [FILTER] [--year 2008] [--class Tank] [--stock]
    python catalog.py ships    [FILTER]
    python catalog.py groups   [FILTER]          preset SAM / navy / coastal groups (preset_groups)
    python catalog.py countries [FILTER]         valid faction "country" values
    python catalog.py airports THEATER [FILTER]  airfield id, name, lat, lon, parking
    python catalog.py weapons  [FILTER]          weapon names and introduction years
    python catalog.py factions [FILTER]          factions Retribution already ships
    python catalog.py settings [FILTER]          campaign `settings:` keys and defaults
    python catalog.py tasks                      squadron primary/secondary task names

FILTER is a case-insensitive substring of any column. --year Y hides units introduced
after Y (units with no year are kept and marked "?"). --stock hides mod units (the "mod"
column names the pydcs_extensions mod a unit needs; a faction using one must list that mod
in "requirements"). For preset groups it also shows "switch:<name>": the Retribution mod
switch without which every faction loses the group (SA-17: MOD:highdigitsams
switch:high_digit_sams); `groups --stock` lists only groups that work in stock DCS.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402


def _all(cls):
    """Every registered variant of a Retribution unit-type class."""
    if not cls._loaded:
        cls._load_all()
    return list(cls._by_name.values())


def _mod(t) -> str:
    """'' for stock DCS units, else the pydcs_extensions module (a mod the player needs)."""
    module = getattr(t.dcs_unit_type, "__module__", "") or ""
    if module.startswith("pydcs_extensions"):
        return "MOD:" + module.split(".")[1]
    return ""


def _year(text) -> int | None:
    m = re.search(r"(1[89]\d\d|20\d\d)", str(text or ""))
    return int(m.group(1)) if m else None


def _keep(row: list, needle: str) -> bool:
    return not needle or needle in " | ".join(str(c) for c in row).lower()


def _print(rows: list[list], header: list[str]) -> None:
    if not rows:
        print("(nothing matches)")
        return
    widths = [max(len(str(r[i])) for r in rows + [header]) for i in range(len(header))]
    widths = [min(w, 60) for w in widths]
    print("  ".join(h.ljust(w) for h, w in zip(header, widths)))
    for r in rows:
        print("  ".join(str(c)[:60].ljust(w) for c, w in zip(r, widths)))
    print(f"({len(rows)} rows)")


def _year_ok(year: int | None, limit: int | None) -> bool:
    return limit is None or year is None or year <= limit


def cmd_aircraft(a) -> None:
    _ret.setup()
    from game.dcs.aircrafttype import AircraftType
    from game.ato.flighttype import FlightType

    rows = []
    for t in sorted(AircraftType.iter_all(), key=lambda t: t.variant_id.lower()):
        y = _year(t.year_introduced)
        if not _year_ok(y, a.year):
            continue
        if a.origin and a.origin.lower() not in str(t.country_of_origin).lower():
            continue
        tasks = [ft.value for ft in FlightType if ft.value not in ("Intercept", "Ferry", "Cargo Transport") and t.capable_of(ft)]
        heli = "heli" if t.dcs_unit_type.helicopter else "plane"
        if a.stock and _mod(t):
            continue
        row = [t.variant_id, y or "?", t.country_of_origin, heli, _mod(t), t.role, ",".join(tasks)]
        if _keep(row, a.filter):
            rows.append(row)
    _print(rows, ["name (use this)", "year", "origin", "kind", "mod", "role", "tasks it can fly"])


def cmd_ground(a) -> None:
    _ret.setup()
    from game.dcs.groundunittype import GroundUnitType

    rows = []
    for t in sorted(_all(GroundUnitType), key=lambda t: t.variant_id.lower()):
        y = _year(t.year_introduced)
        if not _year_ok(y, a.year):
            continue
        if a.cls and a.cls.lower() != t.unit_class.value.lower():
            continue
        if a.stock and _mod(t):
            continue
        row = [t.variant_id, y or "?", t.country_of_origin, t.unit_class.value, _mod(t), t.dcs_id]
        if _keep(row, a.filter):
            rows.append(row)
    _print(rows, ["name (use this)", "year", "origin", "class", "mod", "dcs id"])


def cmd_ships(a) -> None:
    _ret.setup()
    from game.dcs.shipunittype import ShipUnitType

    rows = []
    for t in sorted(_all(ShipUnitType), key=lambda t: t.variant_id.lower()):
        y = _year(t.year_introduced)
        if not _year_ok(y, a.year):
            continue
        if a.stock and _mod(t):
            continue
        row = [t.variant_id, y or "?", t.country_of_origin, t.unit_class.value, _mod(t), t.dcs_id]
        if _keep(row, a.filter):
            rows.append(row)
    _print(rows, ["name (use this)", "year", "origin", "class", "mod", "dcs id"])


def _preset_switches(names: list[str]) -> dict[str, str]:
    """Preset group -> the Retribution mod switch (ModSettings field) it needs: without it
    Faction.apply_mod_settings drops the group from every faction (SA-17: high_digit_sams)."""
    import dataclasses

    from game.factions.faction import Faction
    from game.theater.start_generator import ModSettings

    fields = [f.name for f in dataclasses.fields(ModSettings)]

    def kept(**on) -> set[str]:
        fac = Faction.from_dict({"country": "USA", "name": "catalog", "preset_groups": names})
        fac.apply_mod_settings(ModSettings(**{n: on.get(n, False) for n in fields}))
        return {g.name for g in fac.preset_groups}

    base = kept()
    out: dict[str, str] = {}
    for n in fields:
        for g in kept(**{n: True}) - base:
            out.setdefault(g, n)
    return out


def cmd_groups(a) -> None:
    import yaml

    _ret.setup()
    from game.dcs.groundunittype import GroundUnitType
    from game.dcs.shipunittype import ShipUnitType

    def unit_mod(name: str) -> str:
        for cls in (GroundUnitType, ShipUnitType):
            try:
                return _mod(cls.named(name))
            except Exception:  # noqa: BLE001 - not this kind of unit
                pass
        return ""

    groups = []
    for path in sorted((_ret.RETRIBUTION / "resources" / "groups").glob("*.yaml")):
        with open(path, encoding="utf-8") as f:
            d = yaml.safe_load(f) or {}
        groups.append((d.get("name", path.stem), d))
    switches = _preset_switches([n for n, _ in groups])
    rows = []
    for name, d in groups:
        units = d.get("units", [])
        mod = sorted({m for m in (unit_mod(u) for u in units) if m})
        if name in switches:
            mod.append("switch:" + switches[name])
        if a.stock and mod:
            continue
        row = [name, ",".join(d.get("tasks", [])), " ".join(mod), "; ".join(units)]
        if _keep(row, a.filter):
            rows.append(row)
    _print(rows, ["preset group (preset_groups / ground_forces)", "tasks", "mod",
                  "units (must exist; air_defense_units not needed)"])


def cmd_countries(a) -> None:
    import dcs.countries

    rows = []
    for name in sorted(dcs.countries.country_dict.values(), key=lambda c: c.name):
        row = [name.name, name.id]
        if _keep(row, a.filter):
            rows.append(row)
    _print(rows, ["country (faction 'country')", "dcs id"])


def cmd_airports(a) -> None:
    terrain = _ret.load_terrain(a.theater)
    rows = []
    for ap in sorted(terrain.airport_list(), key=lambda x: x.name):
        ll = ap.position.latlng()
        big = sum(1 for s in ap.parking_slots if getattr(s, "large", False))
        row = [ap.id, ap.name, f"{ll.lat:.5f}", f"{ll.lng:.5f}", len(ap.parking_slots), big, len(ap.runways)]
        if _keep(row, a.filter):
            rows.append(row)
    _print(rows, ["id", "airfield name", "lat", "lon", "parking", "large", "runways"])


def cmd_weapons(a) -> None:
    import yaml

    rows = []
    for path in sorted((_ret.RETRIBUTION / "resources" / "weapons").rglob("*.yaml")):
        with open(path, encoding="utf-8") as f:
            d = yaml.safe_load(f) or {}
        y = d.get("year")
        if not _year_ok(y if isinstance(y, int) else None, a.year):
            continue
        row = [d.get("name", path.stem), y if y is not None else "?", path.parent.name, path.stem]
        if _keep(row, a.filter):
            rows.append(row)
    _print(rows, ["weapon", "year", "kind", "file (weapons_introduction_year_overrides key = 'name')"])


def cmd_factions(a) -> None:
    rows = []
    for folder, note in ((_ret.RETRIBUTION / "resources" / "factions", "stock"),
                         (_ret.CONVERTER_USER_DIR / "Retribution" / "Factions", "converter custom"),
                         (_ret.SAVED_GAMES_RET / "Factions", "Saved Games custom")):
        for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
            try:
                d = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            mods = ",".join(sorted((d.get("requirements") or {}).keys()))
            row = [d.get("name", "?"), d.get("country", "?"), d.get("doctrine", "modern"), note, mods, path.name]
            if _keep(row, a.filter):
                rows.append(row)
    _print(rows, ["faction name", "country", "doctrine", "where", "needs mods", "file"])


def cmd_settings(a) -> None:
    _ret.setup()
    import dataclasses
    from game.settings import Settings

    rows = []
    for f in dataclasses.fields(Settings):
        default = f.default if f.default is not dataclasses.MISSING else (
            f.default_factory() if f.default_factory is not dataclasses.MISSING else "?")  # type: ignore[misc]
        text = str(default)
        if hasattr(default, "name"):
            text = f"{type(default).__name__}.{default.name}"
        row = [f.name, text[:40]]
        if _keep(row, a.filter):
            rows.append(row)
    _print(rows, ["setting", "default"])


def cmd_tasks(a) -> None:
    _ret.setup()
    from game.ato.flighttype import FlightType

    rows = [[ft.value, "a2a" if ft.is_air_to_air else ("a2g" if ft.is_air_to_ground else "")] for ft in FlightType]
    _print(rows, ["FlightType value (primary/secondary)", "alias group"])
    print("secondary may also be one of: any, air-to-air, air-to-ground. Never use 'Intercept' as primary.")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("aircraft", "ground", "ships", "groups", "countries", "weapons", "factions", "settings", "tasks"):
        s = sub.add_parser(name)
        if name != "tasks":
            s.add_argument("filter", nargs="?", default="")
        if name in ("aircraft", "ground", "ships", "weapons"):
            s.add_argument("--year", type=int)
        if name in ("aircraft", "ground", "ships", "groups"):
            s.add_argument("--stock", action="store_true", help="hide units / preset groups that need a mod")
        if name == "aircraft":
            s.add_argument("--origin")
        if name == "ground":
            s.add_argument("--class", dest="cls")
    s = sub.add_parser("airports")
    s.add_argument("theater")
    s.add_argument("filter", nargs="?", default="")
    a = p.parse_args()
    if hasattr(a, "filter"):
        a.filter = a.filter.lower()
    globals()["cmd_" + a.cmd](a)


if __name__ == "__main__":
    main()
