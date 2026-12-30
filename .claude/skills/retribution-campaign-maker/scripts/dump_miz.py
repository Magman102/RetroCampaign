"""Wrap dump scripts (scenery.py lua/types/airfields-lua, sam_emplacements.py lua) in a
ready-to-fly mission: MISSION START -> DO SCRIPT FILE for each script, no units. Open it in
DCS (Mission Editor -> Fly, or Instant Action -> Missions), wait for the script's *_DONE
line in dcs.log, then quit. The mission is copied to Saved Games\\DCS\\Missions too.

    python dump_miz.py THEATER SCRIPT.lua [SCRIPT2.lua ...] [--out X.miz] [--no-install] [--plain]

Without pydcs (the cloud computer, or any Python without the converter's venv) it writes the
mission from data/dump_template (an empty pydcs mission: no units, coalitions, mild weather)
with the theatre and map centre swapped in; `--plain` forces that. Both kinds load the same
way in DCS.

The scripts' own `--miz` flag calls this. Computer-use note: a Claude session driving DCS
through computer use needs the access prompt approved in the Claude desktop app on the PC
itself (not over Remote Control); otherwise the user runs the mission.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402


TEMPLATE = Path(__file__).resolve().parent.parent / "data" / "dump_template"
#: the theatre name DCS writes in a mission (pydcs terrain name) where it differs from the
#: terrain class name: Germany Cold War is "GermanyCW", Sinai "SinaiMap"
DCS_THEATRE = {"germanycw": "GermanyCW", "sinai": "SinaiMap"}
DESCRIPTION = ("Scenery/emplacement dump for {theater} (retribution-campaign-maker). Fly it (spectator is fine, "
               "not paused), wait for the *_DONE line in dcs.log or the 'done' message on screen, then quit.")


def _lua_str(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def map_centre(theater: str) -> tuple[float, float]:
    """Mean DCS x / z (pydcs x / y) of the map's airfields (data/airports): where the editor opens."""
    import airport_cache

    aps = airport_cache.load(theater)
    if not aps:
        return 0.0, 0.0
    return sum(a["x"] for a in aps) / len(aps), sum(a["y"] for a in aps) / len(aps)


def write_plain(theater: str, scripts: list[Path], out: Path, install: bool = True) -> list[Path]:
    """The same mission without pydcs: the template's mission/options/dictionary text with the
    theatre, the map centre and one MISSION START trigger (DO SCRIPT FILE per script)."""
    import zipfile

    terrain = DCS_THEATRE.get(_ret.theater_key(theater), _ret.THEATERS[_ret.theater_key(theater)])
    cx, cy = map_centre(theater)
    keys = [f"ResKey_Action_{k + 1}" for k in range(len(scripts))]
    names = [Path(s).name for s in scripts]
    if len(set(names)) != len(names):
        raise SystemExit("two scripts with one file name: rename one")
    act = "".join(f'a_do_script_file(getValueResourceByKey(\\"{k}\\"));' for k in keys)
    trig = ('["trig"] = \n\t{\n\t\t["actions"] = \n\t\t{\n\t\t\t[1] = "' + act + '",\n\t\t},\n'
            '\t\t["events"] = {},\n\t\t["custom"] = {},\n\t\t["func"] = {},\n'
            '\t\t["flag"] = \n\t\t{\n\t\t\t[1] = true,\n\t\t},\n'
            '\t\t["conditions"] = \n\t\t{\n\t\t\t[1] = "return(true)",\n\t\t},\n'
            '\t\t["customStartup"] = {},\n'
            '\t\t["funcStartup"] = \n\t\t{\n\t\t\t[1] = "if mission.trig.conditions[1]() then '
            'mission.trig.actions[1]() end",\n\t\t},\n\t}, -- end of ["trig"]')
    acts = "".join(f'\t\t\t\t[{k + 1}] = \n\t\t\t\t{{\n\t\t\t\t\t["predicate"] = "a_do_script_file",\n'
                   f'\t\t\t\t\t["file"] = "{key}",\n\t\t\t\t}},\n' for k, key in enumerate(keys))
    rules = ('["trigrules"] = \n\t{\n\t\t[1] = \n\t\t{\n\t\t\t["rules"] = {},\n\t\t\t["eventlist"] = "",\n'
             '\t\t\t["actions"] = \n\t\t\t{\n' + acts + '\t\t\t},\n\t\t\t["predicate"] = "triggerStart",\n'
             '\t\t\t["comment"] = "retribution-campaign-maker dump",\n\t\t},\n\t}, -- end of ["trigrules"]')
    mission = (TEMPLATE / "mission.lua").read_text(encoding="utf-8")
    mission = (mission.replace("__THEATRE__", terrain).replace("__CX__", f"{cx:.0f}").replace("__CY__", f"{cy:.0f}")
               .replace("__TRIG__", trig).replace("__TRIGRULES__", rules))
    dictionary = (TEMPLATE / "dictionary.lua").read_text(encoding="utf-8").replace(
        '["DictKey_descriptionText_1"] = "",',
        f'["DictKey_descriptionText_1"] = {_lua_str(DESCRIPTION.format(theater=terrain))},')
    res = "mapResource = \n{\n" + "".join(f'\t["{k}"] = {_lua_str(n)},\n' for k, n in zip(keys, names)) + \
        "} -- end of mapResource\n"
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mission", mission)
        z.writestr("options", (TEMPLATE / "options.lua").read_text(encoding="utf-8"))
        z.writestr("warehouses", 'warehouses = \n{\n\t["airports"] = {},\n\t["warehouses"] = {},\n} '
                                 '-- end of warehouses\n')
        z.writestr("theatre", terrain)
        z.writestr("l10n/DEFAULT/dictionary", dictionary)
        z.writestr("l10n/DEFAULT/mapResource", res)
        for s, n in zip(scripts, names):
            z.write(str(s), f"l10n/DEFAULT/{n}")
    return _install(out, install)


def _install(out: Path, install: bool) -> list[Path]:
    done = [out]
    if install:
        dest = _ret.SAVED_GAMES_RET.parent / "Missions"  # Saved Games\\DCS\\Missions
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copy2(out, dest / out.name)
        done.append(dest / out.name)
    return done


def write(theater: str, scripts: list[Path], out: Path, install: bool = True, plain: bool = False) -> list[Path]:
    """Write the mission to `out` (and Saved Games\\DCS\\Missions); returns the paths written.
    pydcs when it is there, else the plain template writer."""
    try:
        if plain:
            raise ImportError
        import dcs
    except ImportError:
        return write_plain(theater, scripts, out, install)
    from dcs.triggers import TriggerStart
    from dcs.action import DoScriptFile

    m = dcs.Mission(_ret.load_terrain(theater))
    m.set_description_text(f"Scenery/emplacement dump for {theater} (retribution-campaign-maker). "
                           "Fly it, wait for the *_DONE line in dcs.log, then quit.")
    trig = TriggerStart(comment="retribution-campaign-maker dump")
    for s in scripts:
        trig.add_action(DoScriptFile(m.map_resource.add_resource_file(str(Path(s).resolve()))))
    m.triggerrules.triggers.append(trig)
    out.parent.mkdir(parents=True, exist_ok=True)
    m.save(str(out))
    return _install(out, install)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("theater")
    p.add_argument("scripts", nargs="+", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--no-install", action="store_true", help="do not copy into Saved Games\\DCS\\Missions")
    p.add_argument("--plain", action="store_true", help="write it from data/dump_template, without pydcs")
    a = p.parse_args()
    out = a.out or a.scripts[0].with_name(f"DUMP_{a.scripts[0].stem}.miz")
    for f in write(a.theater, a.scripts, out, not a.no_install, a.plain):
        print(f"wrote {f}")


if __name__ == "__main__":
    main()
