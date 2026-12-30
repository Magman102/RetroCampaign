"""Builds a clean, self-contained converter folder anyone can unzip and use.

    .venv\\Scripts\\python.exe release\\make_release.py          (or Make Release.bat)
    .venv\\Scripts\\python.exe release\\make_release.py --test   also converts one campaign
                                                              from the new folder

Writes release/RetroCampaign-Converter/ and release/RetroCampaign-Converter-<version>.zip.
The folder holds only what a conversion needs:

* converter/ (no tests), runtime/src, runtime/acecombat and the freshly built runtime/build/RetroCampaign.lua,
  tools/build_runtime.py (every conversion rebuilds the runtime), runtime/preview and
  runtime/tests/dcs_stub.lua (the map preview runs the runtime on them), Moose_.lua, syria.miz
  (the mission options every conversion uses), the docs players need;
* Retribution's game code and resources (dcs-retribution-dev: game/, pydcs_extensions/,
  resources/, its LICENSE), without its UI, tests and dev data;
* pydcs in lib/ (copied from this .venv: Retribution pins it to a git commit);
* setup.bat (makes .venv with Python 3.11 and installs requirements.txt), convert.bat,
  Converter App.bat (the converter app in a browser tab),
  README.txt, THIRD_PARTY.txt.

Nothing from the owner's machine goes in: no out/, no .cache, no saves, no .venv.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
NAME = "RetroCampaign-Converter"
TARGET = HERE / NAME
MARKER = ".rc_release"  # only a folder carrying it is ever deleted
TEMPLATES = HERE / "templates"
SITE = ROOT / ".venv" / "Lib" / "site-packages"
RETRIBUTION = ROOT / "dcs-retribution-dev"

IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", "tests")


def version() -> str:
    sys.path.insert(0, str(ROOT))
    import converter

    rc = (ROOT / "runtime" / "src" / "rc_config.lua").read_text(encoding="utf-8")
    runtime = rc.split('RC.VERSION = "', 1)[1].split('"', 1)[0]
    return f"{converter.CONVERTER_VERSION}_runtime-{runtime}"


def clean_target() -> None:
    if TARGET.exists():
        if not (TARGET / MARKER).is_file():
            raise SystemExit(f"{TARGET} exists and is not a release folder; not deleting it")
        shutil.rmtree(TARGET)
    TARGET.mkdir(parents=True)


def copy_tree(src: Path, dst: Path, ignore=IGNORE) -> None:
    if not src.is_dir():
        raise SystemExit(f"missing: {src}")
    shutil.copytree(src, dst, ignore=ignore)


def copy_file(src: Path, dst: Path) -> None:
    if not src.is_file():
        raise SystemExit(f"missing: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def pydcs_dist() -> Path:
    found = sorted(SITE.glob("pydcs-*.dist-info"))
    if not found:
        raise SystemExit(f"pydcs not installed in {SITE}")
    return found[-1]


def build(ver: str) -> None:
    sys.path.insert(0, str(ROOT))
    from tools.build_runtime import build as build_runtime

    runtime = build_runtime()
    clean_target()
    t = TARGET
    copy_tree(ROOT / "converter", t / "converter")
    copy_tree(ROOT / "runtime" / "src", t / "runtime" / "src")
    # The Ace Combat style's scripts (converter/acecombat.py).
    copy_tree(ROOT / "runtime" / "acecombat", t / "runtime" / "acecombat")
    copy_file(runtime, t / "runtime" / "build" / "RetroCampaign.lua")
    # The map preview runs the runtime against the test stub (converter/preview.py).
    copy_tree(ROOT / "runtime" / "preview", t / "runtime" / "preview")
    copy_file(ROOT / "runtime" / "tests" / "dcs_stub.lua", t / "runtime" / "tests" / "dcs_stub.lua")
    copy_file(ROOT / "tools" / "build_runtime.py", t / "tools" / "build_runtime.py")
    copy_file(ROOT / "tools" / "clear_required_modules.py", t / "tools" / "clear_required_modules.py")
    for name in ("Moose_.lua", "syria.miz", "Clear Required Modules.bat"):
        copy_file(ROOT / name, t / name)
    for name in ("GUIDE-0.4-pre.md", "CHANGELOG.md"):
        copy_file(ROOT / "docs" / name, t / "docs" / name)
    # Retribution: what headless game generation imports and reads.
    ret = t / "dcs-retribution-dev"
    for name in ("game", "pydcs_extensions", "resources"):
        copy_tree(RETRIBUTION / name, ret / name)
    drop_broken_factions(ret / "resources" / "factions")
    add_project_campaigns(ret / "resources" / "campaigns")
    for name in ("LICENSE", "README.md", "changelog.md"):
        copy_file(RETRIBUTION / name, ret / name)
    # pydcs, as installed here (Retribution's pinned commit).
    copy_tree(SITE / "dcs", t / "lib" / "dcs")
    dist = pydcs_dist()
    copy_tree(dist, t / "lib" / dist.name)
    for name in ("setup.bat", "convert.bat", "Converter App.bat", "requirements.txt", "README.txt", "THIRD_PARTY.txt"):
        text = (TEMPLATES / name).read_text(encoding="utf-8").replace("{VERSION}", ver)
        newline = "\r\n" if name.endswith((".bat", ".txt")) else "\n"
        with open(t / name, "w", encoding="utf-8", newline=newline) as f:
            f.write(text)
    (t / "out").mkdir()
    (t / MARKER).write_text(ver + "\n", encoding="utf-8")


def drop_broken_factions(folder: Path) -> None:
    """A faction file that is not JSON makes Retribution log an error on every run
    (dcs-retribution-dev/resources/factions/modern_nato_stock.json holds unrelated
    text on the owner's PC): it is left out of the release, and named."""
    import json

    for path in sorted(folder.glob("*.json")):
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError):
            path.unlink()
            print(f"left out (not a JSON faction): resources/factions/{path.name}")


def add_project_campaigns(folder: Path) -> None:
    """The campaign maker's campaigns (campaigns/<id>/<id>.yaml + .miz, factions in-line)
    go into Retribution's campaigns folder, so convert.bat's menu lists them; they
    replace any older copy installed there (the local copy may be stale)."""
    added = []
    for d in sorted((ROOT / "campaigns").iterdir()):
        yaml_file, miz_file = d / f"{d.name}.yaml", d / f"{d.name}.miz"
        if d.is_dir() and not d.name.startswith("_") and yaml_file.is_file() and miz_file.is_file():
            copy_file(yaml_file, folder / yaml_file.name)
            copy_file(miz_file, folder / miz_file.name)
            added.append(d.name)
    print(f"campaigns from campaigns/: {len(added)} ({', '.join(added)})")


def make_zip(ver: str) -> Path:
    path = HERE / f"{NAME}-{ver}.zip"
    if path.exists():
        path.unlink()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in sorted(TARGET.rglob("*")):
            if f.is_file() and f.name != MARKER:
                z.write(f, Path(NAME) / f.relative_to(TARGET))
        z.writestr(f"{NAME}/out/", "")
    return path


def self_test() -> None:
    """Converts one campaign from the release folder with this .venv's Python
    (checks the folder is complete; setup.bat's downloads are not run)."""
    python = ROOT / ".venv" / "Scripts" / "python.exe"
    with tempfile.TemporaryDirectory() as tmp:
        cmd = [str(python), "-m", "converter", "--campaign", "TheFalconWentOverTheMountain",
               "--weather", "Night", "--out", tmp]
        result = subprocess.run(cmd, cwd=TARGET, capture_output=True, text=True)
        if result.returncode != 0:
            print(result.stdout[-3000:], result.stderr[-3000:])
            raise SystemExit("self-test conversion failed")
        miz = list(Path(tmp).glob("*.miz"))
        if not miz:
            raise SystemExit("self-test wrote no .miz")
        print(f"self-test: converted {miz[0].name} from the release folder")
    # The test run must not leave its private Retribution folder in the release.
    shutil.rmtree(TARGET / ".cache", ignore_errors=True)


def check_versions() -> None:
    """The zip is the only place players get Retribution from, so it never ships an older one
    than the converter needs (0.5.1 did: no F-104G, so campaigns that fly it lost a faction)."""
    sys.path.insert(0, str(ROOT))
    from tools.update_retribution import problems

    behind = problems()
    if behind:
        raise SystemExit("\n".join(behind) + "\nRun tools\\update_retribution.py first.")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--test", action="store_true", help="convert one campaign from the new folder")
    p.add_argument("--no-zip", action="store_true")
    args = p.parse_args()
    check_versions()
    ver = version()
    build(ver)
    if args.test:
        self_test()
    size = sum(f.stat().st_size for f in TARGET.rglob("*") if f.is_file())
    print(f"folder: {TARGET} ({size / 1e6:.0f} MB)")
    if not args.no_zip:
        path = make_zip(ver)
        print(f"zip:    {path} ({path.stat().st_size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
