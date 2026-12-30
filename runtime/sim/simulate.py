"""Plays a converted mission outside DCS: the real runtime against a simulated DCS.

    .venv\\Scripts\\python.exe runtime\\sim\\simulate.py <mission.miz | RetroCampaign_Data.lua | campaign in out\\>
        [--minutes 90]          mission time to play
        [--players 4]           blue players from minute 5 on; or a schedule of minute:blue or
                                minute:blue/red steps, for example 0:0,10:4,40:12/3
        [--compare 0,2,6,12]    one run for each of these player counts, side by side
        [--seeds 1]             runs of each with other dice (the first one gives the replay)
        [--runtime mission]     the runtime inside the .miz instead of runtime\\src
        [--set NAME=LUA]        one more variant with this config line (repeatable), for example
                                --set "two waves=RC.config.ground.waves.count = 2"
        [--server 1.0]          the modelled server's load, 1.3 = a 30 % slower one
        [--model kill=1.2]      one number of the model (MODEL below; repeatable)
        [--focus fronts]        fronts: four players to a front, the main front first; spread: one each
        [--jobs 4] [--out sim-out] [--no-replay] [--web]

Writes report.md, runs.json and replay.html (a map of every variant's first run, one file that
opens in any browser; --web: also as a folder for a web server). Exit code 1 when a run had Lua errors.

What it is good for and what it cannot show: docs/SIMULATOR.md.
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import re
import statistics
import sys
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
TESTS = ROOT / "runtime" / "tests"
sys.path.insert(0, str(ROOT))

# battle_sim.py's "matched" model (two of the owner's server logs), the air losses are guesses.
MODEL = dict(kill=1.5, los=2500, hitRange=1500, acquire=150, orderDelay=20, speed=0.8, dt=4,
             samKill=0.08, airKill=0.12, playerKill=240, settle=180, baseReach=4500, recordEvery=20, humanLoad=1, playerRisk=0.25)
MARK = re.compile(r"^-- ===== (rc_\w+) =+\s*$", re.M)


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def lua_value(v) -> str:
    if isinstance(v, dict):
        return "{" + ",".join(f'["{k}"]={lua_value(x)}' for k, x in v.items()) + "}"
    if isinstance(v, (list, tuple)):
        return "{" + ",".join(lua_value(x) for x in v) + "}"
    return json.dumps(v)


def source_modules() -> list[tuple[str, str]]:
    build = load("rc_build", ROOT / "tools" / "build_runtime.py")
    return [(m, (build.SRC / f"{m}.lua").read_text(encoding="utf-8")) for m in build.MODULES]


def split_built(text: str) -> list[tuple[str, str]]:
    """A built RetroCampaign.lua as its modules, so the report can name the code."""
    marks = list(MARK.finditer(text))
    if not marks:
        return [("rc_runtime", text)]
    ends = [m.start() for m in marks[1:]] + [len(text)]
    return [(m.group(1), text[m.end():end].strip("\n")) for m, end in zip(marks, ends)]


def read_mission(path: str, runtime: str) -> tuple[str, str, list[tuple[str, str]]]:
    """(name, the data file, the runtime's modules)."""
    p = Path(path)
    if not p.exists():
        p = ROOT / "out" / path / "RetroCampaign_Data.lua"
    if not p.exists():
        raise SystemExit(f"no mission, data file or converted campaign called {path}")
    if p.suffix.lower() == ".miz":
        with zipfile.ZipFile(p) as z:
            files = {n.rsplit("/", 1)[-1]: n for n in z.namelist()}
            if "RetroCampaign_Data.lua" not in files:
                raise SystemExit(f"{p.name} is not a RetroCampaign mission")
            data = z.read(files["RetroCampaign_Data.lua"]).decode("utf-8")
            built = z.read(files["RetroCampaign.lua"]).decode("utf-8")
        return p.stem, data, split_built(built) if runtime == "mission" else source_modules()
    if runtime == "mission":
        raise SystemExit("--runtime mission needs a .miz")
    name = p.parent.name if p.name == "RetroCampaign_Data.lua" else p.stem
    return name, p.read_text(encoding="utf-8"), source_modules()


def schedule(text: str) -> list[list[float]]:
    if ":" not in text:
        text = f"0:0,5:{text}"
    rows = []
    for part in text.split(","):
        minute, players = part.strip().split(":")
        blue, _, red = players.partition("/")
        rows.append([float(minute), int(blue), int(red or 0)])
    return sorted(rows)


def play(job: dict) -> dict:
    """One run in its own Lua VM."""
    started = time.perf_counter()
    rt = load("rc_run_tests", TESTS / "run_tests.py")
    try:
        lua = importlib.import_module("lupa.luajit21").LuaRuntime(unpack_returned_tuples=True)
    except ImportError:
        lua = importlib.import_module("lupa.lua51").LuaRuntime(unpack_returned_tuples=True)
    lua.execute(f"math.randomseed({job['seed']}) STUB = nil")
    lua.execute((TESTS / "dcs_stub.lua").read_text(encoding="utf-8"))
    lua.execute(job["data"])
    lua.execute("RetroCampaignConfig = { test = { menu = false } } "
                "if not RetroCampaignData.layouts then RetroCampaignConfig.dress = { enabled = false } end")
    for source in (rt.PREPLACE, rt.COMMON, (TESTS / "moose_stub.lua").read_text(encoding="utf-8"), rt.PREPLACE_MOOSE):
        lua.execute(source)
    params = {**MODEL, "seed": job["seed"], "players": job["players"], "server": job["server"], "focus": job["focus"], **job["model"]}
    lua.execute("SIM_PARAMS = " + lua_value(params))
    lua.execute((HERE / "sim_api.lua").read_text(encoding="utf-8"))
    run = lua.eval("function(src, name) local f, err = loadstring(src, '=' .. name) if not f then error(err, 0) end f() end")
    for name, source in job["modules"]:
        if name == "rc_main" and job["config"]:
            run(job["config"], "config")
        run(source, name)
    run((HERE / "sim_world.lua").read_text(encoding="utf-8"), "sim_world")
    lua.execute(f"STUB.run({job['minutes'] * 60})")
    result = json.loads(lua.eval("SIM.result()"))
    result.update(variant=job["variant"], seed=job["seed"], minutes=job["minutes"], config=job["config"],
                  schedule=job["players"], wall=round(time.perf_counter() - started, 1))
    if result.get("broken"):
        raise RuntimeError("the simulator itself failed: " + result["broken"])
    return result


# ---- the report -------------------------------------------------------------------


def as_list(v) -> list:
    return v if isinstance(v, list) else []


def numbers(r: dict) -> dict:
    s = as_list(r["samples"])
    late = [x for x in s if x["t"] >= 600] or s
    kills = as_list(r["kills"])
    mean = lambda k, rows=late: statistics.mean(x[k] for x in rows) if rows else 0
    hot = [sum(f["hot"] for f in as_list(x["fronts"])) for x in late]
    line = [sum(f["blue"] + f["red"] for f in as_list(x["fronts"]) if f["hot"]) for x in late]
    front_kills = [k["t"] / 60 for k in kills if k.get("front")]
    return {
        "Players (most at once)": max((x["players"] for x in s), default=0),
        "Fronts": len(as_list(s[0]["fronts"])) if s else 0,
        "Hot fronts, average": statistics.mean(hot) if hot else 0,
        "Vehicles on hot front lines, average": statistics.mean(line) if line else 0,
        "Front reinforcements sent up": r["totals"]["sent"],
        "Vehicles lost at the fronts": len(front_kills),
        "...of them to players": sum(k["how"] == "player" and bool(k.get("front")) for k in kills),
        "Minutes with fighting at a front": len({int(t) for t in front_kills}),
        "Unit cap at the end": s[-1]["cap"] if s else 0,
        "Ground units awake, most": max((x["counted"] for x in s), default=0),
        "Red AI aircraft allowed at the end": s[-1]["redCap"] if s else 0,
        "Red AI aircraft up, average": mean("redUp"),
        "Blue AI aircraft allowed at the end": s[-1]["blueCap"] if s else 0,
        "Blue AI aircraft up, average": mean("blueUp"),
        "AI aircraft up, most at once": max((x["blueUp"] + x["redUp"] for x in s), default=0),
        "Modelled fps, average": mean("fps"),
        "Modelled fps, lowest": min((x["fps"] for x in late), default=0),
        "Bases captured": sum(e["kind"] == "capture" for e in as_list(r["events"])),
        "Lua errors": sum(x["level"] == "error" for x in as_list(r["log"])),
    }


def table(runs: list[dict], variants: list[str]) -> list[list[str]]:
    """The numbers of every variant, means over its runs: [what, a value for each variant]."""
    rows = {v: [numbers(r) for r in runs if r["variant"] == v] for v in variants}
    out = []
    for key in rows[variants[0]][0]:
        values = [statistics.mean(n[key] for n in rows[v]) for v in variants]
        out.append([key] + [f"{x:.0f}" if abs(x - round(x)) < 0.05 or x >= 100 else f"{x:.1f}" for x in values])
    return out


def report(name: str, runs: list[dict], variants: list[str], minutes: int) -> str:
    out = [f"# {runs[0]['meta']['campaign']}", "",
           f"{minutes} simulated minutes of {name}, runtime {runs[0]['meta']['runtime']}, "
           f"{len(runs) // len(variants)} run(s) of each variant.", ""]
    out += ["| | " + " | ".join(variants) + " |", "|---|" + "---:|" * len(variants)]
    out += ["| " + " | ".join(row) + " |" for row in table(runs, variants)]
    for v in variants:
        r = next(x for x in runs if x["variant"] == v)
        out += ["", f"## {v}", ""]
        issues = as_list(r["issues"])
        kinds: dict[str, list] = {}
        for i in issues:
            kinds.setdefault(i["kind"], []).append(i)
        if not kinds:
            out.append("No rule was broken.")
        for kind, found in kinds.items():
            out.append(f"- **{kind}**: {len(found)}")
            out += [f"  - {i['t'] / 60:.0f} min: {i['text']}" for i in found[:5]]
        errors = [x for x in as_list(r["log"]) if x["level"] == "error"]
        if errors:
            out.append(f"- **Lua errors**: {len(errors)}")
            out += [f"  - {x['t'] / 60:.0f} min: {x['text'][:300]}" for x in errors[:8]]
        captures = [e for e in as_list(r["events"]) if e["kind"] == "capture"]
        if captures:
            out += ["", "Captures: " + "; ".join(f"{e['t'] / 60:.0f} min {e['text']}" for e in captures) + "."]
        gone = {k: n for k, n in r["totals"]["gone"].items() if k != "none"}
        if gone:
            out += ["", "Living ground groups taken out of the mission: " + ", ".join(
                f"{k} ({n})" for k, n in sorted(gone.items(), key=lambda x: -x[1])) + "."]
    return "\n".join(out) + "\n"


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mission")
    ap.add_argument("--minutes", type=int, default=90)
    ap.add_argument("--players", default="4")
    ap.add_argument("--compare", default="")
    ap.add_argument("--seeds", type=int, default=1)
    ap.add_argument("--runtime", choices=("source", "mission"), default="source")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=LUA")
    ap.add_argument("--model", action="append", default=[], metavar="NAME=NUMBER")
    ap.add_argument("--server", type=float, default=1.0)
    ap.add_argument("--focus", choices=("mixed", "fronts", "spread"), default="mixed")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--out", type=Path, default=ROOT / "sim-out")
    ap.add_argument("--web", action="store_true")
    ap.add_argument("--no-replay", action="store_true")
    a = ap.parse_args()
    name, data, modules = read_mission(a.mission, a.runtime)
    counts = [c.strip() for c in a.compare.split(",") if c.strip()]
    if counts:
        variants = {f"{c} player{'' if c == '1' else 's'}": (c, "") for c in counts}
    else:
        variants = {"as it is": (a.players, "")}
    for s in a.set:
        label, _, line = s.partition("=")
        variants[label.strip()] = (a.players, line.strip())
    model = {k: float(v) for k, _, v in (m.partition("=") for m in a.model)}
    if set(model) - set(MODEL):
        raise SystemExit(f"--model knows {', '.join(MODEL)}")
    jobs = [dict(variant=v, seed=seed, minutes=a.minutes, players=schedule(p), config=line, server=a.server,
                 focus=a.focus, model=model, data=data, modules=modules)
            for v, (p, line) in variants.items() for seed in range(1, a.seeds + 1)]
    if len(jobs) == 1 or a.jobs == 1:
        runs = [play(j) for j in jobs]
    else:
        with ProcessPoolExecutor(min(a.jobs, len(jobs))) as pool:
            runs = list(pool.map(play, jobs))
    folder = a.out / slug(name)
    folder.mkdir(parents=True, exist_ok=True)
    text = report(name, runs, list(variants), a.minutes)
    (folder / "report.md").write_text(text, encoding="utf-8")
    (folder / "runs.json").write_text(json.dumps(runs, separators=(",", ":")), encoding="utf-8")
    if not a.no_replay:
        replay = load("rc_replay", HERE / "replay.py")
        first = [next(r for r in runs if r["variant"] == v) for v in variants]
        compare = {"title": f"Averages of {a.seeds} runs each" if a.seeds > 1 else "The numbers", "names": list(variants),
                   "rows": table(runs, list(variants))}
        (folder / "replay.html").write_text(replay.page(first, compare), encoding="utf-8")
        if a.web:
            replay.folder(first, compare, folder / "web")
    print(text)
    print(f"written to {folder} ({sum(r['wall'] for r in runs):.0f} s of computing)")
    return 1 if any(n["Lua errors"] for n in (numbers(r) for r in runs)) else 0


if __name__ == "__main__":
    sys.exit(main())
