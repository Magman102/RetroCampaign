"""Soak test: many simulated hours of one campaign on the stub, with real restarts.

    python runtime/tests/soak.py [out/black_sea/RetroCampaign_Data.lua ...]
        [--hours 72]        simulated hours per campaign (default 72)
        [--seed 1]          math.random seed of the first run (each run adds its number)
        [--win-at 52]       soak hour by which blue has taken every red base (the win and
                            reset to turn zero then happen inside the soak); 0 = no captures
        [--counter-at 20]   soak hour at which red takes one base back; 0 = never
        [--lua lua5.1]      the Lua 5.1 program (DCS runs 5.1); luajit is about 2x faster;
                            lupa runs each server in-process (default when no lua5.1 is on
                            the PATH, as on Windows with the converter's .venv)
        [--server JSON]     a modelled server with frames, for the unit cap (see --help)
        [--out soak-out]    where the report, the samples (CSV) and each run's files go

Each server run is its own Lua process, as a DCS mission start is: the stub, the data
file, the runtime built from runtime/src, then mission time fast-forwarded in 5-minute
steps until the runtime's own scheduled restart (restart.hours, 6 by default) ends the
mission. The save files it leaves are the only thing the next run gets. On the way
runtime/tests/soak_run.lua plays a scripted war: players over fronts by day, steady
front losses, strikes, a capture plan that wins and resets the campaign.

Tracked every 30 minutes: Lua errors, live ground units against the unit budget, DCS
groups, Lua memory, F10 drawings, timers, MOOSE missions, save size. At every restart:
what the world held at mission end against what the save kept and what the next run
loaded (round-trip). Needs a lua5.1 (or luajit) program on the PATH, or lupa.

This proves bookkeeping over time against a stubbed API. It does NOT prove DCS
behaviour (AI, the engine's own memory, network load): only a real server run does.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import importlib.util
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
TESTS = ROOT / "runtime" / "tests"


def build_runtime(path: Path) -> Path:
    """runtime/src -> one file, as tools/build_runtime.py (without its lupa syntax check)."""
    spec = importlib.util.spec_from_file_location("rc_build", ROOT / "tools" / "build_runtime.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    parts = ["-- RetroCampaign.lua built for the soak test from runtime/src.", ""]
    for module in mod.MODULES:
        source = (mod.SRC / f"{module}.lua").read_text(encoding="utf-8")
        parts += [f"-- ===== {module} " + "=" * (60 - len(module)), "do", source.rstrip("\n"), "end", ""]
        if module == "rc_dcs":
            # --profile: time every D.every job by name, whatever clock the runtime has.
            parts += ["if SOAK_WRAP_EVERY then SOAK_WRAP_EVERY(RC.dcs) end", ""]
        if module == "rc_persist":
            # The soak's round-trip check: the world right after the save is read back,
            # before the rest of the start-up (commander, deploy) changes it.
            parts += ["do", "local load = RC.persist.load",
                      "RC.persist.load = function(...)",
                      "\tlocal result = load(...)",
                      "\tif SOAK_AFTER_LOAD then SOAK_AFTER_LOAD(result) end",
                      "\treturn result", "end", "end", ""]
    path.write_text("\n".join(parts), encoding="utf-8", newline="\n")
    return path


def prelude(path: Path) -> Path:
    """What run_tests.py's Server runs between the data file and the runtime."""
    spec = importlib.util.spec_from_file_location("rc_run_tests", TESTS / "run_tests.py")
    rt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rt)
    text = "\n".join([
        rt.PREPLACE,
        rt.COMMON,
        (TESTS / "moose_stub.lua").read_text(encoding="utf-8"),
        rt.PREPLACE_MOOSE,
        # CSAR pilot templates, as a conversion since CSAR has them (the out/ data is older)
        '_DATABASE.Templates.Groups["RC CSAR pilot blue"] = _DATABASE.Templates.Groups["RC CSAR pilot blue"]'
        ' or { units = { { type = "Soldier M4" } } }',
        '_DATABASE.Templates.Groups["RC CSAR pilot red"] = _DATABASE.Templates.Groups["RC CSAR pilot red"]'
        ' or { units = { { type = "Infantry AK" } } }',
    ])
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def lua_str(s: str) -> str:
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"


def lua_value(v) -> str:
    if v is None:
        return "nil"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return lua_str(v)
    if isinstance(v, dict):
        return "{" + ", ".join(f"[{lua_str(str(k))}] = {lua_value(x)}" for k, x in v.items()) + "}"
    raise TypeError(type(v))


def run_lua(lua: str, params_path: Path) -> tuple[int, str, str]:
    """One server run: a lua5.1/luajit process, or (lua == "lupa") a new lupa Lua 5.1 VM."""
    script = str(TESTS / "soak_run.lua")
    if lua == "lupa":
        from lupa import lua51

        vm = lua51.LuaRuntime(unpack_returned_tuples=True)
        vm.execute("arg = { " + lua_str(str(params_path)) + " }")
        try:
            vm.execute("dofile(" + lua_str(script) + ")")
        except Exception as e:  # lupa.LuaError
            return 1, "", str(e)
        return 0, "", ""
    proc = subprocess.run([lua, script, str(params_path)], capture_output=True, text=True)
    return proc.returncode, proc.stdout, proc.stderr


def write_profile(path: Path, runs: list[dict]) -> None:
    """--profile: Lua memory allocated per timer function (where defined) and per D.every job."""
    funcs: dict[str, dict] = {}
    jobs: dict[str, dict] = {}
    hours = sum(r.get("missionHours", 0) for r in runs if "missionHours" in r) or 1
    for r in runs:
        for key, p in (r.get("profile") or {}).items():
            f = funcs.setdefault(key, {"n": 0, "kb": 0, "ms": 0, "kbmax": 0})
            f["n"] += p["n"]; f["kb"] += p["kb"]; f["ms"] += p["ms"]; f["kbmax"] = max(f["kbmax"], p["kbmax"])
        for key, t in (r.get("timing") or {}).items():
            j = jobs.setdefault(key, {"n": 0, "kb": 0, "kbmax": 0, "ms": 0})
            j["n"] += t["n"]; j["kb"] += t.get("kb", 0); j["ms"] += t.get("totalMs", 0)
            j["kbmax"] = max(j["kbmax"], t.get("kbmax", 0))
    lines = [f"Lua memory allocated over {hours:.1f} mission hours (MB per hour, calls, max KB in one call, CPU ms)", "",
             "Timer functions, by where they are defined:"]
    for key, f in sorted(funcs.items(), key=lambda kv: -kv[1]["kb"])[:40]:
        lines.append(f"  {f['kb'] / 1024 / hours:9.1f} MB/h  x{f['n']:<8} max {f['kbmax']:>7} KB  {f['ms']:>8} ms  {key}")
    lines += ["", "D.every jobs, by name:"]
    for key, j in sorted(jobs.items(), key=lambda kv: -kv[1]["kb"])[:40]:
        lines.append(f"  {j['kb'] / 1024 / hours:9.1f} MB/h  x{j['n']:<8} max {j['kbmax']:>7} KB  {j['ms']:>8} ms  {key}")
    named: dict[str, dict] = {}
    api: dict[str, dict] = {}
    for r in runs:
        for key, t in (r.get("jobs") or {}).items():
            j = named.setdefault(key, {"n": 0, "ms": 0, "max": 0, "at": 0, "over8": 0, "over25": 0})
            for k in ("n", "ms", "over8", "over25"):
                j[k] += t[k]
            if t["max"] > j["max"]:
                j["max"], j["at"] = t["max"], t["at"]
        for key, a in (r.get("api") or {}).items():
            c = api.setdefault(key, {"total": 0, "jobs": {}})
            c["total"] += a["total"]
            for who, n in (a["jobs"] or {}).items():
                c["jobs"][who] = c["jobs"].get(who, 0) + n
    lines += ["", "Longest single run of each job (ms; runs over 8 ms and over 25 ms; mission minute of the longest):"]
    for key, j in sorted(named.items(), key=lambda kv: -kv[1]["max"])[:30]:
        lines.append(f"  {j['max']:7.1f} ms  >8: {j['over8']:<5} >25: {j['over25']:<4} at {j['at'] / 60:5.0f} min  "
                     f"avg {j['ms'] / max(1, j['n']):6.2f} ms  x{j['n']:<7} {key}")
    lines += ["", "DCS calls per mission minute, and the jobs that make them:"]
    for key, a in sorted(api.items(), key=lambda kv: -kv[1]["total"])[:35]:
        top = ", ".join(f"{who} {n / hours / 60:.1f}" for who, n in sorted(a["jobs"].items(), key=lambda kv: -kv[1])[:5])
        lines.append(f"  {a['total'] / hours / 60:9.1f}/min  {key}: {top}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:30]), flush=True)


def default_lua() -> str:
    found = shutil.which("lua5.1") or shutil.which("lua")
    if found:
        return found
    try:
        import lupa.lua51  # noqa: F401  (the converter's own requirement, in its .venv)
        return "lupa"
    except ImportError:
        return "lua5.1"


SAMPLE_FIELDS = [
    "soakHours", "campaignHours", "missionMinutes", "errors", "warnings", "groundUnits", "airUnits",
    "shipUnits", "dcsGroups", "statics", "rcGroups", "budget", "fpsModel", "luaKB", "drawings",
    "timers", "timerFns", "timerMaxDup", "moosePending", "mooseMissions", "saveBytes", "fsBytes",
    "files", "junk", "cpsBlue", "cpsRed", "fronts", "hotFronts", "won", "slowestJob", "slowestMs",
    "players",
]


def soak(data: Path, out: Path, hours: float, seed: int, win_at: float, counter_at: float,
         lua: str, runtime: Path, pre: Path, fps_base: float = 60, players: int = 3,
         profile: bool = False, no_os: bool = False, config: dict | None = None,
         server: dict | None = None) -> dict:
    name = data.parent.name or data.stem
    work = out / name
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    soak_hours, segment = 0.0, 0
    win_at_base, counter_at_base = win_at, counter_at
    fs_in, end_snap = None, None
    next_capture, counter_done = None, False
    runs, samples, events = [], [], []
    started = time.perf_counter()
    while soak_hours < hours - 1e-6:
        segment += 1
        seg = work / f"run{segment:02d}"
        seg.mkdir()
        params = {
            "stub": str(TESTS / "dcs_stub.lua"), "data": str(data.resolve()), "prelude": str(pre),
            "runtime": str(runtime), "fsIn": str(fs_in) if fs_in else None,
            "endSnapIn": str(end_snap) if end_snap else None,
            "fsOut": str(seg / "fs.lua"), "endSnapOut": str(seg / "endsnap.lua"),
            "resultOut": str(seg / "result.json"), "segment": segment, "seed": seed + segment - 1,
            "soakHours": soak_hours, "soakEndHours": hours, "maxMissionHours": 12,
            "winAtHours": win_at if win_at > 0 else 1e9, "nextCaptureAt": next_capture,
            "counterAtHours": counter_at if counter_at > 0 else None, "counterDone": counter_done,
            "fpsBase": fps_base, "players": players, "profile": profile,
            "noOs": no_os, "config": config or {},
            "server": server, "serverOut": str(seg / "server.csv"),
        }
        params_path = seg / "params.lua"
        params_path.write_text("return " + lua_value(params) + "\n", encoding="utf-8")
        t0 = time.perf_counter()
        code, stdout, stderr = run_lua(lua, params_path)
        (seg / "stdout.txt").write_text(stdout + "\n--- stderr ---\n" + stderr, encoding="utf-8")
        result_path = seg / "result.json"
        if code != 0 or not result_path.exists():
            runs.append({"segment": segment, "fatal": (stderr or stdout)[-2000:]})
            print(f"[{name}] run {segment}: FAILED (exit {code})\n{stderr[-2000:]}", flush=True)
            break
        result = json.loads(result_path.read_text(encoding="utf-8"))
        result["wallSeconds"] = round(time.perf_counter() - t0, 1)
        result["fsOutBytes"] = (seg / "fs.lua").stat().st_size
        runs.append(result)
        samples += [dict(s, segment=segment) for s in result["samples"]]
        events += [dict(e, segment=segment) for e in result["events"]]
        last = result["samples"][-1] if result["samples"] else {}
        print(f"[{name}] run {segment}: {result['stopReason']} after {result['missionHours']:.2f} h, "
              f"soak h {soak_hours + result['missionHours']:.1f}, errors {last.get('errors')}, "
              f"ground {last.get('groundUnits')}/{last.get('budget')}, lua {last.get('luaKB')} KB, "
              f"save {last.get('saveBytes')} B, round-trip diffs {len(result.get('roundTrip') or [])}, "
              f"{result['wallSeconds']} s", flush=True)
        soak_hours += result["missionHours"]
        fs_in = seg / "fs.lua"
        end_snap = seg / "endsnap.lua" if (seg / "endsnap.lua").exists() else None
        if result.get("resetDone"):
            end_snap = None  # a reset starts from turn zero: nothing to compare
        next_capture = result.get("nextCaptureAt")
        if result.get("resetDone"):
            # The won campaign starts again: the next one is taken at the same pace
            # from here (so it is not won again at once), and red takes one back again.
            win_at = soak_hours + win_at_base if win_at_base > 0 else 0
            next_capture, counter_at = None, soak_hours + counter_at_base if counter_at_base > 0 else 0
            counter_done = False
            continue
        counter_done = result.get("counterDone", False)
        if result["stopReason"] == "no restart came":
            break
    with open(work / "samples.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["segment"] + SAMPLE_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(samples)
    summary = summarize(name, hours, runs, samples, events, time.perf_counter() - started)
    (work / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    if profile:
        write_profile(work / "profile.txt", runs)
    (work / "runs.json").write_text(json.dumps(runs, indent=1), encoding="utf-8")
    return summary


def summarize(name, hours, runs, samples, events, wall) -> dict:
    ok_runs = [r for r in runs if "fatal" not in r]
    errors = [e for e in events if e["kind"] in ("error", "harness", "startErrors")]
    s = samples or [{}]

    def series(key):
        return [x.get(key) for x in samples if isinstance(x.get(key), (int, float))]

    def first_last_max(key):
        v = series(key)
        return {"first": v[0] if v else None, "last": v[-1] if v else None, "max": max(v) if v else None}

    # Growth that matters: values at the same point of each run (its first sample after
    # start), so the day/night cycle and the run's own ramp-up do not look like a leak.
    starts = {}
    for x in samples:
        starts.setdefault(x["segment"], x)
    per_run_start = [starts[k] for k in sorted(starts)]
    # Over the unit cap: a quarter over it in two samples running (a cap just lowered takes
    # the culling some minutes; near players and at the fronts a minimum always stays).
    def over(x: dict) -> bool:
        return bool(x.get("budget")) and x.get("groundUnits", 0) > x["budget"] * 1.25

    over_budget = [b for a, b in zip(samples, samples[1:]) if a["segment"] == b["segment"] and over(a) and over(b)]
    round_trip = {r["segment"]: r.get("roundTrip") for r in ok_runs if r.get("roundTrip")}
    lost = {r["segment"]: r.get("lostAtRestart") for r in ok_runs if r.get("lostAtRestart")}
    return {
        "campaign": name,
        "soakHours": round(sum(r.get("missionHours", 0) for r in ok_runs), 2),
        "targetHours": hours,
        "runs": len(runs),
        "fatal": [r for r in runs if "fatal" in r],
        "stopReasons": [r.get("stopReason") for r in ok_runs],
        "errors": len(errors),
        "errorLines": sorted({e["text"] for e in errors})[:30],
        "warnings": sum(r.get("warningCount", 0) for r in ok_runs),
        "won": [e["text"] for e in events if e["kind"] == "won"],
        "reset": any(r.get("resetDone") for r in ok_runs),
        "captures": [e["text"] for e in events if e["kind"] == "capture"],
        "groundUnits": first_last_max("groundUnits"),
        "budget": first_last_max("budget"),
        "overBudgetSamples": len(over_budget),
        "luaKB": first_last_max("luaKB"),
        "luaKBAtRunStart": [x.get("luaKB") for x in per_run_start],
        "drawings": first_last_max("drawings"),
        "drawingsAtRunStart": [x.get("drawings") for x in per_run_start],
        "timers": first_last_max("timers"),
        "timersAtRunStart": [x.get("timers") for x in per_run_start],
        "mooseMissions": first_last_max("mooseMissions"),
        "moosePending": first_last_max("moosePending"),
        "saveBytes": first_last_max("saveBytes"),
        "fsBytes": first_last_max("fsBytes"),
        "files": first_last_max("files"),
        "rcGroups": first_last_max("rcGroups"),
        "slowestMs": first_last_max("slowestMs"),
        "roundTripDiffs": round_trip,
        "lostAtRestart": lost,
        "killedByHarness": sum(r.get("killedByHarness", 0) for r in ok_runs),
        "wallSeconds": round(wall, 1),
    }


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description="Soak test on the stub (plain Lua 5.1, no DCS).")
    p.add_argument("data", nargs="*", help="RetroCampaign_Data.lua files (default: out/black_sea)")
    p.add_argument("--hours", type=float, default=72)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--win-at", type=float, default=52)
    p.add_argument("--counter-at", type=float, default=20)
    p.add_argument("--fps-base", type=float, default=60,
                   help="the modelled server frame rate with nothing on the map (falls 1 fps per 30 "
                   "ground units); 35 makes the adaptive unit budget shrink")
    p.add_argument("--players", type=int, default=3,
                   help="players by day: 1 blue all day, then from 18:00 a second blue and a red; "
                   "more spread over every front")
    p.add_argument("--lua", default=default_lua(),
                   help="lua5.1 (default when on the PATH), luajit (faster), or lupa (in-process, "
                   "the converter's .venv on Windows)")
    p.add_argument("--out", type=Path, default=ROOT / "soak-out")
    p.add_argument("--profile", action="store_true",
                   help="also write profile.txt: the Lua memory each timer function allocates (where Lua "
                   "memory and garbage collection come from; dcs.log 2026-12-23: 250 to 380 MB in 30 minutes)")
    p.add_argument("--no-os", action="store_true",
                   help="run without os, as on a server whose MissionScripting.lua frees io and lfs only")
    p.add_argument("--config", default="{}", help="RetroCampaignConfig as JSON, over the runtime's settings")
    p.add_argument("--server", default="", help="the modelled server as JSON (soak_run.lua SERVE): "
                   '{"base": 4, "unit": 0.035} = 4 ms a frame and 0.035 ms per live vehicle; bumpAt, bumpFor, '
                   "bump, hitches, grain, pauseAt. Each run's server.csv has the cap, the live vehicles, the "
                   "frame time and what the runtime read")
    args = p.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    runtime = build_runtime(args.out / "RetroCampaign.lua")
    pre = prelude(args.out / "prelude.lua")
    datas = [Path(d) for d in args.data] or [ROOT / "out" / "black_sea" / "RetroCampaign_Data.lua"]
    summaries = []
    for data in datas:
        summaries.append(soak(data, args.out, args.hours, args.seed, args.win_at, args.counter_at,
                              args.lua, runtime.resolve(), pre.resolve(), args.fps_base, args.players,
                              args.profile, args.no_os, json.loads(args.config),
                              json.loads(args.server) if args.server else None))
    (args.out / "summary.json").write_text(json.dumps(summaries, indent=1), encoding="utf-8")
    failed = False
    for s in summaries:
        bad = (s["fatal"] or s["errors"] or s["overBudgetSamples"] or s["roundTripDiffs"] or s["lostAtRestart"]
               or s["soakHours"] < s["targetHours"] - 0.01)
        failed = failed or bool(bad)
        print(f"{s['campaign']}: {'FAIL' if bad else 'PASS'} - {s['soakHours']} h in {s['runs']} runs, "
              f"{s['errors']} errors, ground max {s['groundUnits']['max']} (budget {s['budget']['last']}), "
              f"Lua {s['luaKB']['first']} -> {s['luaKB']['last']} KB, save {s['saveBytes']['last']} B, "
              f"round-trip diffs in {len(s['roundTripDiffs'])} runs, won {s['won']}, {s['wallSeconds']} s")
    print(f"report: {args.out} ({datetime.datetime.now():%Y-%m-%d %H:%M})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
