"""Best DCS module per aircraft (SKILL.md "Best module"): a squadron flies the highest-quality
version of its aircraft that Retribution has (the full-fidelity module, not the AI-only or
FC type), when that version fits the campaign's year and the nation.

    python best_module.py [YEAR]        prints the table (and what applies in YEAR)

best(name, year, country) -> (name to use, note or "") is used by build_campaign.py (swaps
squadrons and adds the module to custom factions, listing each swap in build_report.txt)
and validate_campaign.py (warns about a squadron still on the lesser type).
Names are exact Retribution names (catalog.py aircraft). Add a row when a module ships.
"""

from __future__ import annotations

import re
import sys
from typing import Optional

#: lesser type -> list of (better type, first year it fits, country regex it fits or None, note)
#: The first row that fits the year and country wins.
UPGRADES: dict[str, list[tuple[str, int, Optional[str], str]]] = {
    "F-4E Phantom II": [("F-4E-45MC Phantom II", 1968, None, "Heatblur F-4E module")],
    "F-4F Phantom II": [("F-4E-45MC Phantom II", 1968, None,
                         "Heatblur F-4E module standing in for the Luftwaffe F-4F (same airframe family)")],
    "F-14A Tomcat (AI)": [("F-14A Tomcat (Block 95-GR Export)", 1976, r"Iran", "Heatblur F-14A, Iranian export block"),
                          ("F-14A Tomcat (Block 135-GR Late)", 1984, None, "Heatblur F-14A"),
                          ("F-14A Tomcat (Block 135-GR Early)", 1977, None, "Heatblur F-14A")],
    "F-5E Tiger II (FC)": [("F-5E Tiger II", 1975, None, "full-fidelity F-5E")],
    "F-86F Sabre (FC)": [("F-86F Sabre", 1953, None, "full-fidelity F-86F")],
    "MiG-15bis Fagot (FC)": [("MiG-15bis Fagot", 1950, None, "full-fidelity MiG-15bis")],
    "MiG-21MF Fishbed-J": [("MiG-21bis Fishbed-N", 1972, None, "full-fidelity MiG-21bis (the MF is a mod AI type)")],
    "MiG-29A Fulcrum-A": [("MIG-29-FULCRUM", 1983, None, "full-fidelity MiG-29A (9.12) module")],
    "MiG-29G Fulcrum-A": [("MIG-29-FULCRUM", 1983, None, "full-fidelity MiG-29A (9.12) module")],
    "Mi-24V Hind-E": [("Mi-24P Hind-F", 1981, None, "full-fidelity Mi-24P")],
    "Ka-50 Hokum": [("Ka-50 Hokum III", 1995, None, "Black Shark 3")],
    "Ka-50 Hokum (Blackshark 3)": [("Ka-50 Hokum III", 1995, None, "Black Shark 3")],
    "AH-64D Apache Longbow (AI)": [("AH-64D Apache Longbow", 2003, None, "full-fidelity AH-64D")],
    "F-15E Strike Eagle": [("F-15E Strike Eagle (Suite 4+)", 1988, None, "Razbam F-15E")],
    "A-10C Thunderbolt II (Suite 3)": [("A-10C Thunderbolt II (Suite 7)", 2012, None, "A-10C II")],
    "UH-1D Iroquois": [("UH-1H Iroquois", 1967, None, "full-fidelity UH-1H")],
    "[VSN] F-104G Starfighter": [("F-104G Starfighter", 1960, None, "stock F-104G module (DCS, Dec 2026)")],
}
#: types with no full-fidelity version that fits before a year: said in the report, never swapped
NO_FIT: dict[str, tuple[str, int]] = {
    "F-16A": ("F-16CM Fighting Falcon (Block 50)", 1991),
    "A-10A Thunderbolt II": ("A-10C Thunderbolt II (Suite 3)", 2005),
    "Su-25 Frogfoot": ("Su-25T Frogfoot", 1990),
}


def best(name: str, year: int, country: str = "") -> tuple[str, str]:
    for better, since, nation, note in UPGRADES.get(name, []):
        if year >= since and (nation is None or re.search(nation, country or "", re.I)):
            return better, note
    return name, ""


def no_fit_note(name: str, year: int) -> str:
    if name in NO_FIT and year < NO_FIT[name][1]:
        b, y = NO_FIT[name]
        return f"{name}: no full-fidelity version before {y} ({b} is {y}); kept"
    return ""


def year_of(start) -> int:
    m = re.match(r"(\d{4})", str(start or ""))
    return int(m.group(1)) if m else 9999


if __name__ == "__main__":
    yr = int(sys.argv[1]) if len(sys.argv) > 1 else 9999
    for k, rows in UPGRADES.items():
        b, note = best(k, yr)
        print(f"  {k:32} -> {b if b != k else '(nothing fits ' + str(yr) + ')':38} {note}")
    for k in NO_FIT:
        n = no_fit_note(k, yr)
        if n:
            print("  " + n)
