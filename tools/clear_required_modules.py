"""Empties the Required Modules list of one or more .miz files.

    .venv\\Scripts\\python.exe tools\\clear_required_modules.py <mission.miz> [...]
    (or drop the missions on "Clear Required Modules.bat")

The converter writes every mission with an empty list. The Mission Editor fills it
again when it saves a mission that holds mod objects (the Modern F-15E SDB enable
object, mod aircraft), and DCS then refuses players without those mods. Only the
`mission` entry is rewritten; every other file in the .miz is copied as it is, and
the original is kept as <name>.miz.bak. Close the mission in DCS first.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

# Depth-1 key of the mission table, as the editor or pydcs writes it.
BLOCK_RE = re.compile(
    r'^(\t\["requiredModules"\] ?= ?)(\{\},|\n\t\{\n.*?^\t\},(?: -- end of \["requiredModules"\])?)\n',
    re.M | re.S,
)
NAME_RE = re.compile(r'\["([^"]+)"\]\s*=')


def clear_text(text: str) -> tuple[str, list[str]]:
    """(mission text with an empty list, the module names removed)."""
    found = BLOCK_RE.search(text)
    if not found:
        raise ValueError("no requiredModules table in the mission")
    removed = NAME_RE.findall(found.group(2))
    new = text[: found.start()] + found.group(1) + "{},\n" + text[found.end():]
    return new, removed


def clear_miz(path: Path) -> list[str]:
    path = Path(path)
    with zipfile.ZipFile(path) as z:
        mission = z.read("mission").decode("utf-8", "surrogateescape")
    new, removed = clear_text(mission)
    if new == mission:
        return removed
    shutil.copy2(path, str(path) + ".bak")
    fd, tmp = tempfile.mkstemp(suffix=".miz", dir=str(path.parent))
    os.close(fd)
    try:
        with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for info in zin.infolist():
                data = zin.read(info.filename)
                if info.filename == "mission":
                    data = new.encode("utf-8", "surrogateescape")
                zout.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return removed


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    status = 0
    for arg in argv:
        try:
            removed = clear_miz(Path(arg))
        except PermissionError:
            print(f"{arg}: cannot write it - is it open in DCS or the Mission Editor?")
            status = 1
            continue
        except Exception as exc:  # noqa: BLE001 - report and go on with the next file
            print(f"{arg}: {exc}")
            status = 1
            continue
        print(f"{Path(arg).name}: " + (f"removed {', '.join(removed)}" if removed else "already empty"))
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
