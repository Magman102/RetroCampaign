"""Turns SAM template missions into the converter's SAM site data.

usage: python -I tools/sam_templates.py [templates/sam/*.miz]

A template mission is any .miz with air-defence sites drawn unit by unit (the owner's
Levant and S3ntry Germany missions, 2026-12-02). Every vehicle group of any side is read;
groups that hold launchers or tracking radars are SAM sites, and radar-only, gun-only and
truck groups within JOIN_M of one join it (the "_2" support group of a Germany site).
What is left becomes an EWR site (radars) or an AAA site (guns). Each unit becomes a spot
with its role, DCS type and heading, in DCS x/y metres of the mission's map.

Output: converter/data/sam_templates/<theatre>.json, read by converter/sam_templates.py.
No pydcs or Retribution needed: the mission file is read with a small Lua table parser.
"""

from __future__ import annotations

import json
import math
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "converter" / "data" / "sam_templates"

#: Unit groups closer than this (m, unit to unit) are one site.
JOIN_M = 300.0

# role: L launcher, T tracking radar, S search radar, C command post, X support (trucks,
# power), G guns, M manpads. family: sam (long/medium range), shorad, aaa, ewr.
SAM, SHORAD = "sam", "shorad"
TYPES: dict[str, tuple[str, str | None, str | None]] = {
    # SA-2 / SA-3 / SA-5 / SA-6 / SA-10 / SA-11
    "S_75M_Volhov": ("L", "SA-2", SAM),
    "SNR_75V": ("T", "SA-2", SAM),
    "RD_75": ("S", None, None),
    "p-19 s-125 sr": ("S", None, None),
    "5p73 s-125 ln": ("L", "SA-3", SAM),
    "snr s-125 tr": ("T", "SA-3", SAM),
    "S-200_Launcher": ("L", "SA-5", SAM),
    "RPC_5N62V": ("T", "SA-5", SAM),
    "RLS_19J6": ("S", None, None),
    "Kub 2P25 ln": ("L", "SA-6", SAM),
    "Kub 1S91 str": ("T", "SA-6", SAM),
    "S-300PS 5P85C ln": ("L", "SA-10", SAM),
    "S-300PS 5P85D ln": ("L", "SA-10", SAM),
    "S-300PS 40B6M tr": ("T", "SA-10", SAM),
    "S-300PS 40B6MD sr": ("S", None, None),
    "S-300PS 64H6E sr": ("S", None, None),
    "S-300PS 54K6 cp": ("C", None, None),
    "SA-11 Buk LN 9A310M1": ("L", "SA-11", SAM),
    "SA-11 Buk SR 9S18M1": ("S", None, None),
    "SA-11 Buk CC 9S470M1": ("C", None, None),
    # Hawk / Patriot
    "Hawk ln": ("L", "Hawk", SAM),
    "Hawk tr": ("T", "Hawk", SAM),
    "Hawk sr": ("S", None, None),
    "Hawk cwar": ("S", None, None),
    "Hawk pcp": ("C", None, None),
    "Patriot ln": ("L", "Patriot", SAM),
    "Patriot str": ("T", "Patriot", SAM),
    "Patriot ECS": ("C", None, None),
    "Patriot AMG": ("C", None, None),
    "Patriot cp": ("C", None, None),
    "Patriot EPP": ("X", None, None),
    # Short range
    "rapier_fsa_launcher": ("L", "Rapier", SHORAD),
    "rapier_fsa_blindfire_radar": ("T", "Rapier", SHORAD),
    "rapier_fsa_optical_tracker_unit": ("T", "Rapier", SHORAD),
    "Roland ADS": ("L", "Roland", SHORAD),
    "Roland Radar": ("S", None, None),
    "Osa 9A33 ln": ("L", "SA-8", SHORAD),
    "Strela-1 9P31": ("L", "SA-9", SHORAD),
    "Strela-10M3": ("L", "SA-13", SHORAD),
    "Tor 9A331": ("L", "SA-15", SHORAD),
    "2S6 Tunguska": ("L", "SA-19", SHORAD),
    "M48 Chaparral": ("L", "Chaparral", SHORAD),
    "M1097 Avenger": ("L", "Avenger", SHORAD),
    # Guns and manpads
    "ZSU-23-4 Shilka": ("G", None, None),
    "ZSU_57_2": ("G", None, None),
    "Ural-375 ZU-23": ("G", None, None),
    "ZU-23 Emplacement": ("G", None, None),
    "ZU-23 Emplacement Closed": ("G", None, None),
    "S-60_Type59_Artillery": ("G", None, None),
    "KS-19": ("G", None, None),
    "Vulcan": ("G", None, None),
    "Gepard": ("G", None, None),
    "Soldier stinger": ("M", None, None),
    "SA-18 Igla manpad": ("M", None, None),
    "SA-18 Igla-S manpad": ("M", None, None),
    # Early warning radars
    "1L13 EWR": ("S", None, None),
    "55G6 EWR": ("S", None, None),
    "FPS-117 Dome": ("S", None, None),
    "FPS-117": ("S", None, None),
    "P14_SR": ("S", None, None),
    "FPS-117 ECS": ("C", None, None),
}
#: Not part of any site.
SKIP = {"TACAN_beacon"}


# --- a small reader for the mission's Lua table ------------------------------------
_TOK = re.compile(
    r'\s*(?:--\[\[.*?\]\]|--[^\n]*(?:\n|$)|(\[\[.*?\]\])|("(?:[^"\\]|\\.)*")'
    r"|(-?\d+\.?\d*(?:[eE][-+]?\d+)?)|(true|false|nil)\b|([A-Za-z_][A-Za-z_0-9]*)|(.))",
    re.S,
)


def _unescape(s: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), s)


def parse_lua(text: str) -> dict:
    """`name = {...}` assignments of a DCS mission file as Python dicts."""
    toks: list[tuple[str, object]] = []
    for m in _TOK.finditer(text):
        lb, st, num, kw, name, ch = m.groups()
        if lb is not None:
            toks.append(("v", lb[2:-2]))
        elif st is not None:
            toks.append(("v", _unescape(st[1:-1])))
        elif num is not None:
            toks.append(("v", float(num) if any(c in num for c in ".eE") else int(num)))
        elif kw is not None:
            toks.append(("v", {"true": True, "false": False, "nil": None}[kw]))
        elif name is not None:
            toks.append(("id", name))
        elif ch and ch.strip():
            toks.append(("c", ch))
    pos = 0

    def value() -> object:
        nonlocal pos
        kind, v = toks[pos]
        pos += 1
        if kind == "c" and v == "{":
            return table()
        return v

    def table() -> dict:
        nonlocal pos
        out: dict = {}
        n = 1
        while True:
            kind, v = toks[pos]
            if kind == "c" and v == "}":
                pos += 1
                return out
            if kind == "c" and v in ",;":
                pos += 1
            elif kind == "c" and v == "[":
                pos += 1
                key = value()
                pos += 2  # ] =
                out[key] = value()
            elif kind == "id" and toks[pos + 1] == ("c", "="):
                pos += 2
                out[v] = value()
            else:
                out[n] = value()
                n += 1

    top: dict = {}
    while pos < len(toks):
        kind, v = toks[pos]
        if kind == "id" and pos + 1 < len(toks) and toks[pos + 1] == ("c", "="):
            pos += 2
            top[v] = value()
        else:
            pos += 1
    return top


# --- sites ----------------------------------------------------------------------------
def _groups(mission: dict) -> list[dict]:
    out = []
    for side, coalition in (mission.get("coalition") or {}).items():
        for country in (coalition.get("country") or {}).values():
            for g in ((country.get("vehicle") or {}).get("group") or {}).values():
                units = []
                for u in (g.get("units") or {}).values():
                    if u["type"] in SKIP:
                        continue
                    role, system, family = TYPES.get(u["type"], ("X", None, None))
                    units.append({
                        "role": role, "type": u["type"], "system": system, "family": family,
                        "x": round(float(u["x"]), 1), "y": round(float(u["y"]), 1),
                        "h": round(math.degrees(float(u.get("heading", 0))) % 360, 1),
                    })
                if units:
                    out.append({"name": g.get("name", ""), "side": side, "units": units})
    return out


def _kind(group: dict) -> str:
    roles = {u["role"] for u in group["units"]}
    if roles & {"L", "T"}:
        return "site"
    if "S" in roles:
        return "radar"
    if "G" in roles:
        return "guns"
    return "support"


def _gap(a: dict, b: dict) -> float:
    return min(math.hypot(p["x"] - q["x"], p["y"] - q["y"]) for p in a["units"] for q in b["units"])


def _near(a: dict, b: dict) -> bool:
    ax = [u["x"] for u in a["units"]]
    ay = [u["y"] for u in a["units"]]
    bx = [u["x"] for u in b["units"]]
    by = [u["y"] for u in b["units"]]
    if min(bx) - max(ax) > JOIN_M or min(ax) - max(bx) > JOIN_M:
        return False
    if min(by) - max(ay) > JOIN_M or min(ay) - max(by) > JOIN_M:
        return False
    return _gap(a, b) <= JOIN_M


def build_sites(mission: dict) -> tuple[list[dict], Counter]:
    groups = _groups(mission)
    unknown = Counter(u["type"] for g in groups for u in g["units"] if u["type"] not in TYPES)
    sites = [dict(g, names=[g["name"]]) for g in groups if _kind(g) == "site"]
    rest = [g for g in groups if _kind(g) != "site"]
    # Radar, gun and truck groups next to a site join it (nearest site).
    left = []
    for g in rest:
        near = [s for s in sites if _near(s, g)]
        if near:
            s = min(near, key=lambda s: _gap(s, g))
            s["units"] = s["units"] + g["units"]
            s["names"].append(g["name"])
        else:
            left.append(g)
    # What is left: radar and gun groups make their own sites, joining each other.
    loose: list[dict] = []
    for g in left:
        if _kind(g) == "support":
            continue
        near = [s for s in loose if _near(s, g)]
        if near:
            near[0]["units"] = near[0]["units"] + g["units"]
            near[0]["names"].append(g["name"])
        else:
            loose.append(dict(g, names=[g["name"]]))
    out = []
    for s in sites + loose:
        units = s["units"]
        shooters = [u for u in units if u["role"] == "L"]
        if shooters:
            family = Counter(u["family"] for u in shooters).most_common(1)[0][0]
            system = Counter(u["system"] for u in shooters).most_common(1)[0][0]
        elif any(u["role"] == "T" for u in units):
            t = next(u for u in units if u["role"] == "T")
            family, system = t["family"], t["system"]
        elif any(u["role"] == "S" for u in units):
            family, system = "ewr", Counter(u["type"] for u in units if u["role"] == "S").most_common(1)[0][0]
        else:
            family, system = "aaa", Counter(u["type"] for u in units if u["role"] == "G").most_common(1)[0][0]
        if family == "aaa":
            # The guns of a gun site are its shooters.
            units = [dict(u, role="L") if u["role"] == "G" else u for u in units]
        centre = next((u for u in units if u["role"] == "T"), None)
        if centre is None:
            pts = [u for u in units if u["role"] == "L"] or [u for u in units if u["role"] == "S"] or units
            cx, cy = sum(u["x"] for u in pts) / len(pts), sum(u["y"] for u in pts) / len(pts)
        else:
            cx, cy = centre["x"], centre["y"]
        out.append({
            "name": " + ".join(s["names"]),
            "side": s["side"],
            "family": family,
            "system": system,
            "x": round(cx, 1),
            "y": round(cy, 1),
            "spots": [{k: u[k] for k in ("role", "type", "x", "y", "h")} for u in units],
        })
    return out, unknown


def read_mission(miz: Path) -> tuple[str, dict]:
    with zipfile.ZipFile(miz) as z:
        theatre = z.read("theatre").decode("utf-8").strip()
        text = z.read("mission").decode("utf-8", "replace")
    return theatre, parse_lua(text)["mission"]


def main(argv: list[str]) -> int:
    files = [Path(a) for a in argv] or sorted((ROOT / "templates" / "sam").glob("*.miz"))
    by_theatre: dict[str, list[dict]] = {}
    sources: dict[str, list[str]] = {}
    for f in files:
        theatre, mission = read_mission(f)
        sites, unknown = build_sites(mission)
        by_theatre.setdefault(theatre, []).extend(sites)
        sources.setdefault(theatre, []).append(f.name)
        fam = Counter(s["family"] for s in sites)
        print(f"{f.name}: {theatre}, {len(sites)} sites ({', '.join(f'{v} {k}' for k, v in sorted(fam.items()))})")
        if unknown:
            print("  types not in the table (support spots):", ", ".join(f"{k} x{v}" for k, v in unknown.items()))
    OUT.mkdir(parents=True, exist_ok=True)
    for theatre, sites in by_theatre.items():
        path = OUT / f"{theatre}.json"
        path.write_text(json.dumps({
            "theater": theatre,
            "source": "tools/sam_templates.py from " + ", ".join(sources[theatre]),
            "coords": "DCS x (north), y (east) in metres; h = unit heading in degrees",
            "sites": sites,
        }, separators=(",", ":")), encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
