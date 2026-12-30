"""Concatenates runtime/src/rc_*.lua into runtime/build/RetroCampaign.lua.

    .venv\\Scripts\\python.exe tools\\build_runtime.py

Every source file and the result are syntax-checked in a real Lua 5.1 VM (lupa),
because DCS embeds Lua 5.1.
"""

from __future__ import annotations

import datetime
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "runtime" / "src"
OUT = ROOT / "runtime" / "build" / "RetroCampaign.lua"

# Load order matters: each module uses the ones above it.
MODULES = [
    "rc_config",
    "rc_dcs",
    "rc_state",
    "rc_persist",
    "rc_theater",
    "rc_graph",
    "rc_balance",
    "rc_procurement",
    "rc_names",
    "rc_htn",
    "rc_personality",
    "rc_commander",
    "rc_ops",
    "rc_air",
    "rc_gci",
    "rc_iads",
    "rc_ground",
    "rc_logistics",
    "rc_convoyops",
    "rc_frontline",
    "rc_frontfocus",
    "rc_rest",
    "rc_defense",
    "rc_mobilesam",
    "rc_naval",
    "rc_shipping",
    "rc_missiles",
    "rc_ctld",
    "rc_players",
    "rc_marks",
    "rc_support",
    "rc_jtac",
    "rc_shop",
    "rc_costs",
    "rc_training",
    "rc_stats",
    "rc_economy",
    "rc_csar",
    "rc_world",
    "rc_dress",
    "rc_guards",
    "rc_parked",
    "rc_events",
    "rc_draw",
    "rc_direction",
    "rc_selftest",
    "rc_main",
]


def syntax_check(lua, name: str, source: str) -> None:
    check = lua.eval(
        "function(src, name) local f, err = loadstring(src, name) "
        "if f then return nil end return err end"
    )
    error = check(source, "=" + name)
    if error:
        raise SyntaxError(f"Lua 5.1 syntax error: {error}")


def build() -> Path:
    from lupa import lua51

    lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    extra = sorted(p.stem for p in SRC.glob("rc_*.lua") if p.stem not in MODULES)
    if extra:
        raise RuntimeError(f"source files missing from MODULES: {extra}")
    parts = [
        "-- RetroCampaign.lua - persistent dynamic campaign runtime for DCS World.",
        "-- Built from runtime/src by tools/build_runtime.py on "
        + datetime.date.today().isoformat()
        + ". Do not edit; edit the sources.",
        "-- Campaign logic ported from DCS Retribution (LGPL-3.0),",
        "-- https://github.com/dcs-retribution/dcs-retribution. This file is LGPL-3.0.",
        "-- Lua 5.1. Load after Moose_.lua and RetroCampaign_Data.lua.",
        "",
    ]
    for module in MODULES:
        source = (SRC / f"{module}.lua").read_text(encoding="utf-8")
        syntax_check(lua, module, source)
        parts.append(f"-- ===== {module} " + "=" * (60 - len(module)))
        # Each module in its own block so its locals stay private (and the chunk
        # stays far below Lua's 200-locals-per-function limit).
        parts.append("do")
        parts.append(source.rstrip("\n"))
        parts.append("end")
        parts.append("")
    text = "\n".join(parts)
    syntax_check(lua, "RetroCampaign", text)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8", newline="\n")
    return OUT


if __name__ == "__main__":
    path = build()
    print(f"built {path} ({path.stat().st_size / 1024:.1f} KB, {len(MODULES)} modules)")
    sys.exit(0)
