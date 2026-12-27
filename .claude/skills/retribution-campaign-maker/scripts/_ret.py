"""Shared setup for the campaign-maker scripts.

Every script runs with the RetroCampaign converter's own Python environment and imports
Retribution from the converter's vendored source, exactly as the converter does, so a
campaign that passes here is checked against the same code that will convert it.

    "<converter>\\.venv\\Scripts\\python.exe" <skill>\\scripts\\<script>.py ...

The converter folder: RC_CONVERTER if set; else, when this skill sits inside the
converter repo (<repo>\\.claude\\skills\\retribution-campaign-maker), that repo.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

def _converter_folder() -> Path:
    if os.environ.get("RC_CONVERTER"):
        return Path(os.environ["RC_CONVERTER"])
    repo = Path(__file__).resolve().parents[4]  # <repo>/.claude/skills/<skill>/scripts/_ret.py
    if (repo / "converter").is_dir() and (repo / "dcs-retribution-dev").is_dir():
        return repo
    return repo


CONVERTER = _converter_folder()
RETRIBUTION = CONVERTER / "dcs-retribution-dev"
#: The converter's private Retribution user folder (its "Saved Games\DCS").
CONVERTER_USER_DIR = CONVERTER / ".cache" / "retribution"
#: The owner's real Retribution user folder, read by the Retribution app itself.
SAVED_GAMES_RET = Path.home() / "Saved Games" / "DCS" / "Retribution"

_ready = False

# Place names come in Georgian, Russian, Arabic...: never crash on a cp1252 console.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass


def setup() -> None:
    """Puts the converter on sys.path and runs its setup_retribution (which chdirs into
    the Retribution source). Resolve every user path BEFORE calling this."""
    global _ready
    if _ready:
        return
    if not (RETRIBUTION / "game" / "game.py").is_file():
        sys.exit(f"Retribution source not found at {RETRIBUTION} (set RC_CONVERTER)")
    import logging

    if not logging.getLogger().handlers:
        logging.basicConfig(level=logging.ERROR, format="%(levelname)s %(name)s: %(message)s")
    sys.path.insert(0, str(CONVERTER))
    from converter import generate

    generate.setup_retribution(RETRIBUTION, CONVERTER_USER_DIR)
    _ready = True


#: Campaign `theater:` value (lower case, as Retribution looks up its folder) -> pydcs
#: terrain class name. Only the one terrain needed is instantiated: importing
#: Retribution's theaterloader builds all thirteen, which takes minutes.
THEATERS = {
    "afghanistan": "Afghanistan",
    "caucasus": "Caucasus",
    "falklands": "Falklands",
    "germanycw": "GermanyColdWar",
    "iraq": "Iraq",
    "kola": "Kola",
    "marianaislands": "MarianaIslands",
    "nevada": "Nevada",
    "normandy": "Normandy",
    "persian gulf": "PersianGulf",
    "sinai": "Sinai",
    "syria": "Syria",
    "the channel": "TheChannel",
}

#: The spelling to write into the campaign yaml for each.
THEATER_YAML_NAME = {
    "afghanistan": "Afghanistan", "caucasus": "Caucasus", "falklands": "Falklands",
    "germanycw": "GermanyCW", "iraq": "Iraq", "kola": "Kola",
    "marianaislands": "MarianaIslands", "nevada": "Nevada", "normandy": "Normandy",
    "persian gulf": "Persian Gulf", "sinai": "Sinai", "syria": "Syria",
    "the channel": "The Channel",
}


def theater_key(theater: str) -> str:
    key = theater.strip().lower()
    if key == "mariana islands":
        key = "marianaislands"
    if key not in THEATERS:
        sys.exit(f"Unknown theater '{theater}'. Known: {', '.join(THEATER_YAML_NAME.values())}")
    return key


def load_terrain(theater: str):
    """Instantiated pydcs terrain (Sinai, Syria, Kola, Iraq and Afghanistan take a
    minute or more to load)."""
    import dcs.terrain

    return getattr(dcs.terrain, THEATERS[theater_key(theater)])()
