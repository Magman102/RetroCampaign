"""Brings DCS Retribution (dcs-retribution-dev/) and pydcs (.venv) to the versions the
converter is written against. Neither is in git; the commits are pinned in
converter/__init__.py.

    .venv\\Scripts\\python.exe tools\\update_retribution.py --check    what is installed, exit 1 if behind
    .venv\\Scripts\\python.exe tools\\update_retribution.py            download and install what is behind

Needs git. Downloads from github.com/dcs-retribution only, about 150 MB, each at its exact
commit. The old Retribution folder is kept as dcs-retribution-dev.old-<date> (delete it when
the new one works); campaigns and factions you had added to it are copied into the new one.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from converter import PYDCS_PINNED_COMMIT, RETRIBUTION_PINNED_COMMIT  # noqa: E402

RETRIBUTION_URL = "https://github.com/dcs-retribution/dcs-retribution"
PYDCS_URL = "https://github.com/dcs-retribution/pydcs"
RETRIBUTION = ROOT / "dcs-retribution-dev"
SITE = ROOT / ".venv" / "Lib" / "site-packages"
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
#: Retribution's own place for its commit (game/version.py reads it); its builds fill it, a
#: source checkout has none, so this tool writes it.
GITSHA = Path("resources") / "gitsha"
#: Its build channel, beside it. Without "release" the version reads "1.6.0-preview (...)".
CHANNEL = Path("resources") / "channel"
#: What a player adds to the folder: kept over an update.
OWN_FILES = (("campaigns", (".yaml", ".miz")), ("factions", (".json",)))


def retribution_commit(folder: Path = RETRIBUTION) -> Optional[str]:
    path = folder / GITSHA
    return path.read_text(encoding="utf-8").strip() if path.is_file() else None


def pydcs_commit(site: Path = SITE) -> Optional[str]:
    """The git commit the installed pydcs was built from."""
    for path in sorted(site.glob("pydcs-*.dist-info/direct_url.json")):
        info = json.loads(path.read_text(encoding="utf-8"))
        return (info.get("vcs_info") or {}).get("commit_id")
    return None


def problems(folder: Path = RETRIBUTION, site: Path = SITE) -> list[str]:
    """What is not at its pinned commit, in words; empty when all is."""
    out = []
    for name, have, want in (
        ("Retribution (dcs-retribution-dev)", retribution_commit(folder), RETRIBUTION_PINNED_COMMIT),
        ("pydcs (.venv)", pydcs_commit(site), PYDCS_PINNED_COMMIT),
    ):
        if have != want:
            out.append(f"{name} is at {have[:10] if have else 'an unknown version'}, the converter needs {want[:10]}")
    return out


def run(*cmd: str, cwd: Optional[Path] = None) -> None:
    subprocess.run(list(cmd), cwd=cwd, check=True)


def remove_tree(folder: Path) -> None:
    """rmtree that also removes git's read-only files (Windows)."""

    def writable(func, path, _exc):
        os.chmod(path, stat.S_IWRITE)
        func(path)

    shutil.rmtree(folder, onerror=writable)


def fetch(url: str, commit: str, folder: Path) -> None:
    """One commit of a repository, without its history."""
    folder.mkdir(parents=True)
    run("git", "init", "-q", cwd=folder)
    run("git", "fetch", "-q", "--depth", "1", url, commit, cwd=folder)
    run("git", "-c", "advice.detachedHead=false", "checkout", "-q", "FETCH_HEAD", cwd=folder)
    remove_tree(folder / ".git")


def carry_over(old: Path, new: Path) -> list[str]:
    """Copies the campaigns and factions only the old folder has into the new one."""
    copied = []
    for name, suffixes in OWN_FILES:
        source, target = old / "resources" / name, new / "resources" / name
        for path in sorted(source.iterdir()) if source.is_dir() else []:
            if path.is_file() and path.suffix.lower() in suffixes and not (target / path.name).exists():
                shutil.copy2(path, target / path.name)
                copied.append(f"{name}/{path.name}")
    return copied


def backup_name(folder: Path) -> Path:
    base = folder.with_name(f"{folder.name}.old-{datetime.date.today().isoformat()}")
    path, n = base, 2
    while path.exists():
        path, n = base.with_name(f"{base.name}-{n}"), n + 1
    return path


def update_retribution() -> None:
    new = RETRIBUTION.with_name(RETRIBUTION.name + ".new")
    if new.exists():
        remove_tree(new)  # an update that was cut off
    print(f"Downloading Retribution {RETRIBUTION_PINNED_COMMIT[:10]} (about 140 MB)...", flush=True)
    fetch(RETRIBUTION_URL, RETRIBUTION_PINNED_COMMIT, new)
    (new / GITSHA).write_text(RETRIBUTION_PINNED_COMMIT + "\n", encoding="utf-8")
    (new / CHANNEL).write_text("release\n", encoding="utf-8")
    if RETRIBUTION.exists():
        copied = carry_over(RETRIBUTION, new)
        old = backup_name(RETRIBUTION)
        RETRIBUTION.rename(old)
        print(f"  the old version is kept in {old.name}")
        if copied:
            print(f"  kept {len(copied)} files of your own: {', '.join(copied)}")
    new.rename(RETRIBUTION)


def update_pydcs() -> None:
    print(f"Installing pydcs {PYDCS_PINNED_COMMIT[:10]}...", flush=True)
    package = f"pydcs @ git+{PYDCS_URL}@{PYDCS_PINNED_COMMIT}"
    uv = shutil.which("uv")
    if uv:
        run(uv, "pip", "install", "-q", "--python", str(PYTHON), "--reinstall-package", "pydcs", "--no-deps", package)
    else:
        run(str(PYTHON), "-m", "pip", "install", "-q", "--force-reinstall", "--no-deps", package)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--check", action="store_true", help="only say what is behind (exit code 1 if anything is)")
    args = p.parse_args()
    behind = problems()
    if args.check:
        for line in behind:
            print(line)
        if behind:
            print("Update with:  .venv\\Scripts\\python.exe tools\\update_retribution.py")
        return 1 if behind else 0
    if retribution_commit() != RETRIBUTION_PINNED_COMMIT:
        update_retribution()
    if pydcs_commit() != PYDCS_PINNED_COMMIT:
        update_pydcs()
    left = problems()
    print("\n".join(left) if left else
          f"Retribution {RETRIBUTION_PINNED_COMMIT[:10]} and pydcs {PYDCS_PINNED_COMMIT[:10]} are installed.")
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
