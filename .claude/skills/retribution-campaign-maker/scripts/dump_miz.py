"""Wrap dump scripts (scenery.py lua/types/airfields-lua, sam_emplacements.py lua) in a
ready-to-fly mission: MISSION START -> DO SCRIPT FILE for each script, no units. Open it in
DCS (Mission Editor -> Fly, or Instant Action -> Missions), wait for the script's *_DONE
line in dcs.log, then quit. The mission is copied to Saved Games\\DCS\\Missions too.

    python dump_miz.py THEATER SCRIPT.lua [SCRIPT2.lua ...] [--out X.miz] [--no-install]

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


def write(theater: str, scripts: list[Path], out: Path, install: bool = True) -> list[Path]:
    """Write the mission to `out` (and Saved Games\\DCS\\Missions); returns the paths written."""
    import dcs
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
    done = [out]
    if install:
        dest = _ret.SAVED_GAMES_RET.parent / "Missions"  # Saved Games\DCS\Missions
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copy2(out, dest / out.name)
        done.append(dest / out.name)
    return done


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("theater")
    p.add_argument("scripts", nargs="+", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--no-install", action="store_true", help="do not copy into Saved Games\\DCS\\Missions")
    a = p.parse_args()
    out = a.out or a.scripts[0].with_name(f"DUMP_{a.scripts[0].stem}.miz")
    for f in write(a.theater, a.scripts, out, not a.no_install):
        print(f"wrote {f}")


if __name__ == "__main__":
    main()
