"""The replay page of simulate.py: replay.html, one file with every variant's first run in it.

folder() writes the same page as index.html with the runs beside it as JSON files, for a
web page where one large file loads too slowly.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

TEMPLATE = Path(__file__).with_name("replay.html")
# Lines of the script's log worth reading beside the map.
NOTES = re.compile(r"moves up to|breaks through|changed hands|unit cap is now|hold back until|hard limit|main front .* for \d|assaults|scaling:|squad .* is lost")


def slim(run: dict) -> dict:
    """What the page needs of a run."""
    notes = [{"t": x["t"], "text": re.sub(r"^\[RC\] ", "", x["text"])} for x in run["log"] or []
             if NOTES.search(x["text"]) or x["level"] == "error"]
    out = {k: run[k] or [] for k in ("bases", "roads", "tracks", "lines", "kills", "samples", "events", "issues")}
    keep = ("t", "fronts", "ground", "counted", "cap", "fps", "players", "blueUp", "redUp", "blueCap", "redCap", "room", "held")
    out["samples"] = [{k: s.get(k) for k in keep} for s in out["samples"]]
    for s in out["samples"]:
        s["fronts"] = s["fronts"] or []
    for i in out["issues"]:
        i["text"] = re.sub(r" \[rc_[^\]]*\]$", "", i["text"])
    out["kills"] = [{k: round(v) if isinstance(v, float) else v for k, v in x.items() if k not in ("kind", "front")} for x in out["kills"]]
    return {**out, "seconds": run["minutes"] * 60, "notes": notes}


def _head(runs: list[dict], compare: dict) -> dict:
    meta = runs[0]["meta"]
    return {"title": meta["campaign"] + ", simulated",
            "sub": f"RetroCampaign {meta['runtime']} played by itself for {runs[0]['minutes']} minutes against a simulated DCS. "
                   "The script makes every decision. The driving, shooting, players and server speed are a model.",
            "compare": compare, "start": min(1, len(runs) - 1)}


def _fill(data: dict) -> str:
    text = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    return TEMPLATE.read_text(encoding="utf-8").replace("/*TITLE*/", html.escape(data["title"])).replace("/*DATA*/", text)


def page(runs: list[dict], compare: dict) -> str:
    return _fill({**_head(runs, compare), "runs": [{"name": r["variant"], "run": slim(r)} for r in runs]})


def folder(runs: list[dict], compare: dict, where: Path) -> None:
    where.mkdir(parents=True, exist_ok=True)
    names = []
    for i, r in enumerate(runs):
        (where / f"run-{i}.json").write_text(json.dumps(slim(r), separators=(",", ":")), encoding="utf-8")
        names.append({"name": r["variant"], "file": f"run-{i}.json"})
    (where / "index.html").write_text(_fill({**_head(runs, compare), "runs": names}), encoding="utf-8")
