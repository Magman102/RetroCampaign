"""Builds the real-world cost table for player stats.

    .venv\\Scripts\\python.exe tools\\build_costs.py

Reads docs/real_world_costs.csv (one row per DCS type, unit class fallback or
structure category, each with its figure, year and source) and writes:

  runtime/src/rc_costs.lua   RC.costs: dollars of BASE_YEAR per DCS type (read by rc_stats)
  docs/REAL_WORLD_COSTS.md   the table with every source, for people

Every figure is converted to US dollars of BASE_YEAR: amount x usd_rate (US dollars
per unit of the source currency in the figure's year) x CPI[BASE_YEAR] / CPI[year].
Then it checks that every DCS type in the converted data files (out/*/) has its own
row, and lists the Retribution unit types that only get their class's estimate.

These prices are for player stats only. Budgets and procurement use Retribution's.
Run tools/build_runtime.py afterwards to pack rc_costs.lua into the runtime.
"""

from __future__ import annotations

import csv
import glob
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "docs" / "real_world_costs.csv"
LUA = ROOT / "runtime" / "src" / "rc_costs.lua"
MD = ROOT / "docs" / "REAL_WORLD_COSTS.md"
RETRIBUTION_UNITS = ROOT / "dcs-retribution-dev" / "resources" / "units"

BASE_YEAR = 2024

# US Bureau of Labor Statistics, CPI-U, U.S. city average, all items, annual average
# (series CUUR0000SA0, 1982-84 = 100).
CPI = {
    1939: 13.9, 1940: 14.0, 1941: 14.7, 1942: 16.3, 1943: 17.3, 1944: 17.6, 1945: 18.0,
    1946: 19.5, 1947: 22.3, 1948: 24.1, 1949: 23.8, 1950: 24.1, 1951: 26.0, 1952: 26.5, 1953: 26.7, 1954: 26.9,
    1955: 26.8, 1956: 27.2, 1957: 28.1, 1958: 28.9, 1959: 29.1, 1960: 29.6, 1961: 29.9,
    1962: 30.2, 1963: 30.6, 1964: 31.0, 1965: 31.5, 1966: 32.4, 1967: 33.4, 1968: 34.8,
    1969: 36.7, 1970: 38.8, 1971: 40.5, 1972: 41.8, 1973: 44.4, 1974: 49.3, 1975: 53.8,
    1976: 56.9, 1977: 60.6, 1978: 65.2, 1979: 72.6, 1980: 82.4, 1981: 90.9, 1982: 96.5,
    1983: 99.6, 1984: 103.9, 1985: 107.6, 1986: 109.6, 1987: 113.6, 1988: 118.3,
    1989: 124.0, 1990: 130.7, 1991: 136.2, 1992: 140.3, 1993: 144.5, 1994: 148.2,
    1995: 152.4, 1996: 156.9, 1997: 160.5, 1998: 163.0, 1999: 166.6, 2000: 172.2,
    2001: 177.1, 2002: 179.9, 2003: 184.0, 2004: 188.9, 2005: 195.3, 2006: 201.6,
    2007: 207.342, 2008: 215.303, 2009: 214.537, 2010: 218.056, 2011: 224.939,
    2012: 229.594, 2013: 232.957, 2014: 236.736, 2015: 237.017, 2016: 240.007,
    2017: 245.120, 2018: 251.107, 2019: 255.657, 2020: 258.811, 2021: 270.970,
    2022: 292.655, 2023: 304.702, 2024: 313.689,
}

# How the figure was checked while building the table.
CHECKED = {
    "page": "read on the cited page (Wikipedia revision in the CSV) when the table was built",
    "reference": "a published figure from the named source, not re-read when the table was built",
    "derived": "worked out from a sourced figure (a battery price shared out, a contract total divided)",
    "estimate": "no public figure found: estimated from the comparable system named",
}

KINDS = ("aircraft", "ground", "ship", "static", "class", "group", "structure")
SECTION = {
    "aircraft": "Aircraft and helicopters",
    "ground": "Ground units, air defence and radars",
    "ship": "Ships",
    "static": "Buildings and statics (by DCS static type)",
    "structure": "Buildings without a static type (by objective category)",
    "class": "Fallback by Retribution unit class (types with no row of their own)",
    "group": "Last fallback by unit group",
}


def usd_base(row: dict) -> int:
    year = int(row["year"])
    if year not in CPI:
        raise ValueError(f"{row['key']}: no CPI for {year}")
    value = float(row["amount"]) * float(row["usd_rate"] or 1) * CPI[BASE_YEAR] / CPI[year]
    # Three significant figures: the sources are no more precise than that.
    digits = max(0, len(str(int(value))) - 3)
    return int(round(value / 10**digits) * 10**digits)


def load_rows() -> list[dict]:
    rows = []
    with open(CSV, encoding="utf-8", newline="") as f:
        for n, row in enumerate(csv.DictReader(f), start=2):
            if not row["key"] or row["key"].startswith("#"):
                continue
            if row["kind"] not in KINDS:
                raise ValueError(f"line {n}: kind {row['kind']!r} not in {KINDS}")
            if row["estimate"] not in ("yes", "no"):
                raise ValueError(f"line {n}: estimate must be yes or no")
            if row["checked"] not in CHECKED:
                raise ValueError(f"line {n}: checked must be one of {sorted(CHECKED)}")
            if not row["source"].strip():
                raise ValueError(f"line {n}: {row['key']} has no source")
            row["usd"] = usd_base(row)
            rows.append(row)
    keys = [(r["kind"] in ("class", "group", "structure") and r["kind"] or "type", r["key"]) for r in rows]
    dupes = {k for k in keys if keys.count(k) > 1}
    if dupes:
        raise ValueError(f"duplicate rows: {sorted(dupes)}")
    return rows


def lua_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def write_lua(rows: list[dict]) -> None:
    def table(kinds):
        items = sorted((r["key"], r["usd"]) for r in rows if r["kind"] in kinds)
        return "\n".join(f"\t\t[{lua_str(k)}] = {v}," for k, v in items)

    LUA.write_text(
        "-- rc_costs: real-world unit costs for player stats. GENERATED by tools/build_costs.py\n"
        "-- from docs/real_world_costs.csv; edit the CSV (sources are kept there and in\n"
        "-- docs/REAL_WORLD_COSTS.md), not this file. Stats only: the coalition economy,\n"
        f"-- budgets and procurement stay on Retribution's prices.\n"
        f"-- US dollars of {BASE_YEAR} (CPI-U). Keys: DCS type names.\n\n"
        "RC.costs = {\n"
        '\tcurrency = "USD",\n'
        f"\tyear = {BASE_YEAR},\n"
        "\t-- DCS type -> dollars (aircraft, ground units, ships, static objects)\n"
        "\tunits = {\n" + table(("aircraft", "ground", "ship", "static")) + "\n\t},\n"
        "\t-- Retribution unit class -> dollars, for a type with no row of its own\n"
        "\tclasses = {\n" + table(("class",)) + "\n\t},\n"
        "\t-- \"aircraft\" / \"ground\" / \"ship\" -> dollars, the last fallback\n"
        "\tgroups = {\n" + table(("group",)) + "\n\t},\n"
        "\t-- objective category -> dollars, for buildings with no static type of their own\n"
        "\tstructures = {\n" + table(("structure",)) + "\n\t},\n"
        "}\n",
        encoding="utf-8",
        newline="\n",
    )


def money(v: int) -> str:
    if v >= 1e9:
        return f"${v / 1e9:.2f}B"
    if v >= 1e6:
        return f"${v / 1e6:.2f}M"
    if v >= 1e3:
        return f"${v / 1e3:.0f}K"
    return f"${v}"


def original(row: dict) -> str:
    amount = float(row["amount"])
    cur = row["currency"]
    text = f"{amount:,.0f}" if amount >= 1000 else f"{amount:g}"
    rate = "" if cur == "USD" else f" (at {row['usd_rate']} USD)"
    return f"{text} {cur} {row['year']}{rate}"


def md_cell(s: str) -> str:
    return s.replace("|", "\\|").replace("\n", " ")


def write_md(rows: list[dict], coverage: str) -> None:
    lines = [
        "# Real-world unit costs (player stats)",
        "",
        f"Player stats value each kill at the real-world cost of the unit destroyed, in **US dollars of {BASE_YEAR}**.",
        "These prices are for stats only: the coalition economy, budgets and procurement stay on Retribution's prices.",
        "",
        "Generated by `tools/build_costs.py` from [`real_world_costs.csv`](real_world_costs.csv); edit the CSV and run the tool,",
        "then `tools/build_runtime.py`. The runtime reads the result from `runtime/src/rc_costs.lua`;",
        "`RC.config.stats.costOverrides` changes single figures on a server without rebuilding.",
        "",
        "How a figure becomes a price:",
        "",
        f"- **Base:** amount x US dollars per unit of the source currency in the figure's year x CPI-U {BASE_YEAR} / CPI-U of that year",
        "  (US Bureau of Labor Statistics, CPI-U annual average, series CUUR0000SA0), rounded to three significant figures.",
        "- **What is priced:** the unit cost or flyaway cost of one vehicle, aircraft or ship as bought new. Where sources give",
        "  only a programme or contract total, the figure is that total divided by the units delivered, and the row says so.",
        "  Retired types keep their cost when bought, brought to today's money; no depreciation.",
        "- **Air defence sites:** DCS splits a battery into launchers, radars and command posts. A source usually prices",
        "  the battery or one part; the other parts are shared out from it and marked as estimates.",
        "- **Checked** says how far each figure can be trusted:",
        *[f"  - `{k}`: {v}" for k, v in CHECKED.items()],
        "- **Estimate:** no reliable public figure was found for that exact type (`estimate`, and `derived` shares of a",
        "  battery). The price comes from the comparable system named or, for buildings, typical construction costs.",
        "",
        f"{len(rows)} rows: " + ", ".join(f"{sum(r['checked'] == k for r in rows)} {k}" for k in CHECKED) + ".",
        "",
    ]
    for kind in KINDS:
        part = [r for r in rows if r["kind"] == kind]
        if not part:
            continue
        lines += [f"## {SECTION[kind]}", "", "| Key | Name | Price | Figure used | Basis | Checked | Source |", "|---|---|---|---|---|---|---|"]
        for r in sorted(part, key=lambda r: r["key"].lower()):
            lines.append("| " + " | ".join(md_cell(x) for x in (
                f"`{r['key']}`", r["name"], money(r["usd"]), original(r), r["basis"], r["checked"],
                r["source"] + (f" ({r['notes']})" if r["notes"] else ""),
            )) + " |")
        lines.append("")
    lines += ["## Coverage", "", coverage, ""]
    # The pilot training section is written by tools/build_training.py: kept as it is.
    old = MD.read_text(encoding="utf-8") if MD.is_file() else ""
    start, end = old.find(TRAINING_START), old.find(TRAINING_END)
    if start >= 0 and end > start:
        lines += [old[start:end + len(TRAINING_END)], ""]
    MD.write_text("\n".join(lines), encoding="utf-8", newline="\n")


# Markers of the section tools/build_training.py owns in REAL_WORLD_COSTS.md.
TRAINING_START = "<!-- pilot-training:start -->"
TRAINING_END = "<!-- pilot-training:end -->"


def converted_types() -> dict[str, tuple[str, str, set]]:
    """DCS type -> (group, unit class, campaigns) over every converted data file."""
    found: dict[str, tuple[str, str, set]] = {}
    for path in glob.glob(str(ROOT / "out" / "*" / "RetroCampaign_Data.json")):
        camp = Path(path).parent.name
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        for group, types in data["unitTypes"].items():
            for info in types.values():
                entry = found.setdefault(info["dcsType"], (group, info.get("unitClass") or "", set()))
                entry[2].add(camp)
    for path in glob.glob(str(ROOT / "out" / "*" / "RetroCampaign_Data.lua")):
        camp = Path(path).parent.name
        if (Path(path).parent / "RetroCampaign_Data.json").exists():
            continue
        text = Path(path).read_text(encoding="utf-8")
        for m in re.finditer(r'dcsType = "([^"]*)"', text):
            entry = found.setdefault(m.group(1), ("?", "", set()))
            entry[2].add(camp)
    return found


def retribution_types() -> dict[str, str]:
    """DCS type -> Retribution unit class (enum name) from resources/units/*/*.yaml."""
    out = {}
    for path in RETRIBUTION_UNITS.glob("*/*.yaml"):
        text = path.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"^class:\s*(\S+)", text, re.M)
        cls = m.group(1).strip("'\"") if m else ""
        out[path.stem] = cls
    return out


def median(values: list[int]) -> int:
    values = sorted(values)
    mid = len(values) // 2
    value = values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2
    digits = max(0, len(str(int(value))) - 3)
    return int(round(value / 10**digits) * 10**digits)


def fallback_rows(rows: list[dict], found: dict) -> list[dict]:
    """Unit class and group fallbacks: the median price of the priced types of that class
    (group) in the converted campaigns, unless the CSV has an explicit row."""
    price = {r["key"]: r["usd"] for r in rows if r["kind"] in ("aircraft", "ground", "ship")}
    explicit = {(r["kind"], r["key"]) for r in rows}
    out = []
    for kind, index in (("class", 1), ("group", 0)):
        members: dict[str, list[int]] = {}
        for dcs_type, info in found.items():
            if dcs_type in price and info[index] and info[index] not in ("static", "?"):
                members.setdefault(info[index], []).append(price[dcs_type])
        for key, values in sorted(members.items()):
            if (kind, key) in explicit:
                continue
            out.append({
                "key": key, "kind": kind, "name": f"any other {key.lower()}", "amount": str(median(values)),
                "currency": "USD", "usd_rate": "1", "year": str(BASE_YEAR), "basis": "median", "estimate": "yes",
                "checked": "derived", "notes": "",
                "source": f"median of the {len(values)} priced {key} types in the converted campaigns",
                "usd": median(values),
            })
    return out


def main() -> int:
    rows = load_rows()
    priced = {r["key"] for r in rows if r["kind"] in ("aircraft", "ground", "ship", "static")}
    found = converted_types()
    rows += fallback_rows(rows, found)
    missing = sorted(t for t in found if t not in priced)
    ret = retribution_types()
    by_class = sorted(t for t in ret if t not in priced)
    coverage = (
        f"All {len(found) - len(missing)} of {len(found)} DCS types in the converted campaigns (`out/*/`) have a row of their own."
        if not missing else
        f"{len(missing)} DCS types in the converted campaigns have no row of their own and take their class's estimate: "
        + ", ".join(f"`{t}`" for t in missing) + "."
    )
    coverage += (
        f" Of Retribution's {len(ret)} unit types, {len(ret) - len(by_class)} have a row; the other {len(by_class)}"
        " take the estimate for their unit class (or the group fallback) until someone adds a row."
    )
    write_lua(rows)
    write_md(rows, coverage)
    print(f"{len(rows)} rows -> {LUA.relative_to(ROOT)}, {MD.relative_to(ROOT)}")
    print(coverage)
    if missing:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
