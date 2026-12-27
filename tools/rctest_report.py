"""The test mission's results from dcs.log, as one table per test run.

    python tools/rctest_report.py [path\\to\\dcs.log] [--all]

With no path it reads the newest Saved Games\\DCS*\\Logs\\dcs.log. A _TEST.miz (made with
tools/make_test_mission.py) logs one "[RC] RCTEST <PASS|FAIL|SKIP> <check>: <detail>"
line per check and "[RC] RCTEST DONE ..." when its three starts are through. This prints
the last run (every run with --all): each check, its result and what it saw, then the
verdict. Exit code 0 when the run finished with no FAIL, 1 otherwise.
Standard library only.
"""

from __future__ import annotations

import argparse
import glob
import os
import re
import sys
from pathlib import Path

LINE = re.compile(r"^(?P<time>\S+ \S+)?.*?\[RC\] RCTEST (?P<rest>.*)$")
RESULT = re.compile(r"^(?P<status>PASS|FAIL|SKIP) (?P<name>[\w-]+): (?P<detail>.*)$")
START = re.compile(r"^start: (?P<phase>\w+) \(test start #(?P<n>\d+), build (?P<build>\S+?),")
DONE = re.compile(r"^DONE (?P<text>.*)$")


def default_log() -> Path | None:
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    found = [Path(p) for p in glob.glob(str(home / "Saved Games" / "DCS*" / "Logs" / "dcs.log"))]
    return max(found, key=lambda p: p.stat().st_mtime) if found else None


def parse(lines) -> list[dict]:
    """Test runs in log order: {build, starts: [(n, phase, time)], results: [...], done}."""
    runs: list[dict] = []
    run = None
    for raw in lines:
        m = LINE.match(raw.rstrip("\r\n"))
        if not m:
            continue
        rest, when = m.group("rest").strip(), (m.group("time") or "").strip()
        s = START.match(rest)
        if s:
            n = int(s.group("n"))
            if run is None or n == 1 or s.group("build") != run["build"] or run["done"]:
                run = {"build": s.group("build"), "starts": [], "results": [], "done": None}
                runs.append(run)
            run["starts"].append((n, s.group("phase"), when))
            continue
        if run is None:
            continue
        d = DONE.match(rest)
        if d:
            run["done"] = d.group("text")
            continue
        r = RESULT.match(rest)
        if r:
            start = run["starts"][-1][0] if run["starts"] else 0
            run["results"].append({"start": start, "status": r.group("status"), "name": r.group("name"),
                                   "detail": r.group("detail"), "time": when})
    return runs


def show(run: dict, width: int = 110) -> bool:
    starts = ", ".join(f"#{n} {phase}" + (f" at {when}" if when else "") for n, phase, when in run["starts"])
    print(f"Test run, build {run['build']}: starts {starts}")
    name_w = max([len(r["name"]) for r in run["results"]] + [5])
    for r in run["results"]:
        detail = r["detail"] if len(r["detail"]) <= width else r["detail"][: width - 3] + "..."
        print(f"  #{r['start']}  {r['status']:<4}  {r['name']:<{name_w}}  {detail}")
    fails = [r["name"] for r in run["results"] if r["status"] == "FAIL"]
    if run["done"]:
        print("  Finished:", run["done"])
    else:
        print(f"  Not finished: {len(run['results'])} results so far (three starts, about 40 min, or the mission was stopped)")
    return bool(run["done"]) and not fails


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("log", nargs="?")
    p.add_argument("--all", action="store_true", help="every test run in the log, not only the last")
    args = p.parse_args(argv)
    path = Path(args.log) if args.log else default_log()
    if not path or not path.exists():
        print("No dcs.log found; give its path, e.g. \"%USERPROFILE%\\Saved Games\\DCS.dcs_serverrelease\\Logs\\dcs.log\"")
        return 1
    with open(path, encoding="utf-8", errors="replace") as f:
        runs = parse(f)
    if not runs:
        print(f"No test mission results in {path} (no \"RCTEST start\" line: was a _TEST.miz running?)")
        return 1
    ok = True
    for run in runs if args.all else runs[-1:]:
        ok = show(run)
        print()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
