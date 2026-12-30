"""Regression table for the skill: the strike-target scorecard (targets.py) of every campaign in
<converter>/campaigns, compared with the last table.

    python regress.py              writes campaigns/_compare/scorecard.md, prints what changed
    python regress.py --no-write   only print

Why (ideas Doc 2026-12-29): a fix to one campaign must not quietly crowd another. Run it after
every change to the planner, the builder or the rules; a number that got worse shows as
`was -> now`. It reads each campaign's spec and build_report.txt only (no rebuild, no DCS).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402

COLS = ("strike", "crowded", "on_base", "deep", "undefended", "base_clump", "label_clashes")
HEAD = "| campaign | strike | within 2 km | on a base | 100+ km back | undefended | base clump | F10 label clashes |"


def rows() -> dict[str, dict]:
    import layers
    import targets

    out = {}
    for spec in targets.campaign_specs():
        try:
            S = layers.read_spec(spec)
            sc = targets.scorecard(S, spec.parent / "build_report.txt")
            out[spec.parent.name] = {"strike": sc["strike"], "crowded": sc["crowded"], "on_base": sc["on_base"],
                                     "deep": sc["bands"]["deep"], "undefended": sc["undefended"],
                                     "base_clump": sc["base_clump"], "label_clashes": sc["label_clashes"]}
        except Exception as ex:  # noqa: BLE001 - one bad spec must not stop the table
            print(f"{spec.parent.name}: skipped ({type(ex).__name__}: {ex})")
    return out


def read_table(path: Path) -> dict[str, dict]:
    old = {}
    if not path.is_file():
        return old
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\| (\S+) \| " + r" \| ".join([r"(\d+)"] * len(COLS)) + r" \|", line)
        if m:
            old[m.group(1)] = {c: int(m.group(k + 2)) for k, c in enumerate(COLS)}
    return old


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--no-write", action="store_true")
    a = p.parse_args()
    path = _ret.CONVERTER / "campaigns" / "_compare" / "scorecard.md"
    old = read_table(path)
    new = rows()
    worse = []
    for cid, r in new.items():
        o = old.get(cid)
        if not o:
            continue
        for c in COLS[1:]:
            if r[c] > o[c]:
                worse.append(f"{cid}: {c} {o[c]} -> {r[c]}")
    lines = ["# Strike targets: crowding and depth, every campaign (regress.py)", "",
             "Lower is better in every column but `strike`. Reference: Starfighter 1968.", "", HEAD,
             "|" + "---|" * (len(COLS) + 1)]
    for cid in sorted(new):
        lines.append(f"| {cid} | " + " | ".join(str(new[cid][c]) for c in COLS) + " |")
    text = "\n".join(lines) + "\n"
    print(text)
    print("Worse than the last table:\n  " + "\n  ".join(worse) if worse else "Nothing got worse than the last table.")
    if not a.no_write:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
