"""Builds converter/data/ctld_catalog.json from a Foothold mission (one-off tool).

Reads, from an unpacked Foothold .miz:
  * the cargo lists in "Foothold CTLD.lua" (blue) and "Foothold_CTLD_Red.lua" (red):
    menu name, template group names, cargo type, crates or seats, mass, sub-menu;
  * the composition (DCS unit types) of every template group they name, from the
    mission file.
Cost, rank, stock and Foothold's own zone logic are not copied: only what is needed
to offer the same things to carry.

Usage: python tools/extract_foothold_ctld.py <folder with the unpacked .miz>
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CALL = re.compile(
    r'^\s*(\w+):(AddTroopsCargo|AddCratesCargoNoMove|AddCratesCargo)\(\s*"([^"]+)"\s*,\s*\{([^}]*)\}\s*,'
    r"\s*CTLD_CARGO\.Enum\.(\w+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([^,)]+?)\s*(?:,\s*(\"[^\"]*\"|nil))?\s*[,)]"
)


def cargo_list(path: Path) -> list[dict]:
    out, seen = [], set()
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.lstrip().startswith("--"):
            continue
        m = CALL.match(line)
        if not m:
            continue
        _, method, name, templates, enum, number, mass, _stock, sub = m.groups()
        if name in seen or (sub or "").strip('"') == "FARP":
            continue  # FARP building is Foothold's own logic, not a unit to carry
        seen.add(name)
        out.append(
            {
                "name": name,
                "templates": re.findall(r'"([^"]+)"', templates),
                "method": method,
                "type": enum,
                "number": int(number),
                "mass": int(mass),
                "subCategory": sub.strip('"') if sub and sub != "nil" else None,
            }
        )
    return out


def template_units(mission_path: Path) -> dict[str, list[str]]:
    from lupa import LuaRuntime

    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute(mission_path.read_text(encoding="utf-8", errors="replace"))
    walk = lua.eval(
        """function()
            local out = {}
            for _, side in pairs(mission.coalition) do
                for _, country in pairs(side.country or {}) do
                    for _, group in pairs((country.vehicle or {}).group or {}) do
                        local types = {}
                        for _, unit in ipairs(group.units or {}) do types[#types + 1] = unit.type end
                        out[group.name] = table.concat(types, "|")
                    end
                end
            end
            return out
        end"""
    )
    return {str(k): str(v).split("|") for k, v in walk().items()}


def main(argv: list[str]) -> int:
    folder = Path(argv[0])
    scripts = folder / "l10n" / "DEFAULT"
    groups = template_units(folder / "mission")
    catalog = {"blue": cargo_list(scripts / "Foothold CTLD.lua"), "red": cargo_list(scripts / "Foothold_CTLD_Red.lua")}
    templates: dict[str, list[str]] = {}
    for side, items in catalog.items():
        kept = []
        for item in items:
            if all(t in groups for t in item["templates"]):
                for t in item["templates"]:
                    templates[t] = groups[t]
                kept.append(item)
            else:
                print(f"{side}: '{item['name']}' skipped (template group not in the mission)")
        catalog[side] = kept
    catalog["templates"] = templates
    target = ROOT / "converter" / "data" / "ctld_catalog.json"
    target.write_text(json.dumps(catalog, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(catalog['blue'])} blue and {len(catalog['red'])} red cargo entries, {len(templates)} templates -> {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
