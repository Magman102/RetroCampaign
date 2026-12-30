"""How long the front line fights: the runtime on the DCS stub with a modelled battle.

    .venv\\Scripts\\python.exe runtime\\tests\\battle_sim.py ramtha_line_1971 [starfighter_1970 ...]
        [--seeds 8] [--minutes 90] [--jobs 4]
        [--slow-server]      the unit cap falls to 350 and 300 in the first 5 minutes, as in
                             the owner's log of 2026-12-28 (else it stays at its start)
        [--player 20]        a player this many km behind blue's side of the main front
        [--model matched]    matched, deadlier or slower (see MODELS)
        [--set NAME=LUA]     another variant, any config line, for example
                             --set "two=RC.config.ground.waves.count = 2" (repeatable)

Compares lines deployed whole (ground.waves off) with the config as it is, and any --set.
battle_sim.lua moves the groups along their routes, lets vehicles shoot at enemies they
see in gun range (DCS's own ranges, from pydcs) and sends the kills to the runtime.

Matched to one real run, The Ramtha Line of 2026-12-28 (main front, 0.5.1): after 16
minutes 40 blue and 11 red vehicles on the line (model 39 / 15), after 35 minutes 10 and
61 lost (10 / 65). A second real run it was not matched to, Starfighters over Jordan: 37
against 9 after 21 minutes (39 / 13), 10 and 56 lost after 36 (22 / 60).
It is a model: no aircraft, artillery, terrain or DCS pathing. Use it to compare settings,
not to predict a mission.

Columns, means over the seeds: vehicles on the main front's line after 3 minutes; kills on the main front; % of them in the first 10 and 20
minutes; the minute half of them had happened; minutes with fighting; the minute of the
first breakthrough there and on any front (none: the length of the run); most line
vehicles on the main front at once; most vehicles in contact at once; most live ground units in
the first 20 minutes; Lua errors.
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
TESTS = ROOT / "runtime" / "tests"
sys.path.insert(0, str(ROOT))

MODEL = dict(kill=1.5, los=2500, hitRange=1500, acquire=150, orderDelay=20, speed=0.8, dt=4)
MODELS = {"matched": {}, "deadlier": dict(kill=4, acquire=60, hitRange=2200), "slower": dict(los=1500)}
SLOW_SERVER = [[58, 350], [316, 300]]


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


def runtime_source() -> str:
    """runtime/src in one piece (runtime/build is left alone)."""
    build = load("rc_build", ROOT / "tools" / "build_runtime.py")
    return "\n".join(f"do\n{(build.SRC / (m + '.lua')).read_text(encoding='utf-8')}\nend" for m in build.MODULES)


def battle(campaign: str, seed: int, minutes: int, model: str, config: str, slow_server: bool, player: float):
    from dcs.vehicles import vehicle_map

    rt = load("rc_run_tests", TESTS / "run_tests.py")
    lua = importlib.import_module("lupa.luajit21").LuaRuntime(unpack_returned_tuples=True)
    lua.execute(f"math.randomseed({seed}) STUB = nil")
    lua.execute((TESTS / "dcs_stub.lua").read_text(encoding="utf-8"))
    lua.execute((ROOT / "out" / campaign / "RetroCampaign_Data.lua").read_text(encoding="utf-8"))
    for source in (rt._dress_inject(), rt.PREPLACE, rt.COMMON, (TESTS / "moose_stub.lua").read_text(encoding="utf-8"), rt.PREPLACE_MOOSE):
        lua.execute(source)
    lua.execute("RetroCampaignConfig = { DEBUG = true, dress = { enabled = false }, test = { menu = false } } "
                "for s, c in pairs(RetroCampaignData.meta.sideCountry) do STUB.countryCoalition[c.id] = (s == 'blue') and 2 or 1 end")
    lua.execute(runtime_source())
    lua.execute(config)
    params = {**MODEL, **MODELS[model], "seed": seed, "ranges": {k: v.threat_range for k, v in vehicle_map.items() if '"' not in k}}
    if slow_server:
        params["cap"] = SLOW_SERVER
    lua.execute("BATTLE_PARAMS = " + lua_value(params))
    lua.execute((TESTS / "battle_sim.lua").read_text(encoding="utf-8"))
    lua.execute(f"""timer.scheduleFunction(function()
        local S, a, b = RC.state, string.match(RC.frontfocus.mainKey(), "^(.-)|(.*)$")
        local line, h = RC.ground.lineOf(S.cps[a], S.cps[b])
        if S.cps[a].owner == "red" then h = h + math.pi end
        STUB.players[2] = {{ {{ x = line.x - math.cos(h) * {player * 1000}, y = line.y - math.sin(h) * {player * 1000} }} }}
        end, nil, 60) STUB.run({minutes * 60})""")
    return lua


def measure(args) -> dict:
    lua, minutes = battle(*args), args[2]
    main = lua.eval("BATTLE.mainKey()")
    names = {cp["id"]: cp["name"].strip() for cp in lua.eval("RC.state.cpList").values()}
    kills = sorted(k["t"] / 60 for k in lua.eval("BATTLE.kills").values() if k["front"] == main)
    breaks: dict = {}
    for line in lua.eval("BATTLE.result()").values():
        if " breaks through toward " in line:
            who, rest = line.split("ground: ")[1].split(" breaks through toward ")
            breaks.setdefault(frozenset((who.strip(), rest.split(" (")[0].strip())), float(line.split()[0]))
    samples = list(lua.eval("BATTLE.samples").values())
    early = next((f for s in samples if s["t"] >= 180 for f in s["fronts"].values() if f["key"] == main), None)
    line_units = [sum(f[k] for k in ("blue", "red", "blueUp", "redUp")) for s in samples for f in s["fronts"].values() if f["key"] == main]
    n = max(1, len(kills))
    return {
        "blue": early["blue"] if early else 0, "red": early["red"] if early else 0,
        "kills": len(kills), "by10%": 100 * sum(t < 10 for t in kills) / n, "by20%": 100 * sum(t < 20 for t in kills) / n,
        "half at": kills[len(kills) // 2] if kills else minutes,
        "fighting": sum(any(abs(t - m) <= 1.5 for t in kills) for m in range(minutes)),
        "break": breaks.get(frozenset(names[i] for i in main.split("|")), minutes), "any break": min(breaks.values(), default=minutes),
        "on line": max(line_units, default=0), "contact": max(s["contact"] for s in samples),
        "live": max(s["live"] for s in samples if s["t"] < 1200), "errors": len(lua.eval("STUB.logs.error")),
    }


def low_priority() -> None:
    try:  # (the owner may be flying on the same PC)
        import ctypes

        ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)
    except Exception:
        pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("campaigns", nargs="+")
    ap.add_argument("--seeds", type=int, default=8)
    ap.add_argument("--minutes", type=int, default=90)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--slow-server", action="store_true")
    ap.add_argument("--player", type=float, default=20)
    ap.add_argument("--model", choices=MODELS, default="matched")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=LUA")
    a = ap.parse_args()
    variants = {"whole line": "RC.config.ground.waves.enabled = false", "as config": ""}
    variants.update(s.split("=", 1) for s in a.set)
    jobs = [(c, seed, a.minutes, a.model, lua, a.slow_server, a.player)
            for c in a.campaigns for lua in variants.values() for seed in range(1, a.seeds + 1)]
    with ProcessPoolExecutor(a.jobs, initializer=low_priority) as pool:
        results = list(pool.map(measure, jobs))
    for i, campaign in enumerate(a.campaigns):
        print(f"{campaign}: {a.seeds} runs of {a.minutes} min each, model {a.model}")
        print(" " * 14 + "".join(f"{k:>10}" for k in results[0]))
        for j, name in enumerate(variants):
            at = (i * len(variants) + j) * a.seeds
            rows = results[at:at + a.seeds]
            print(f"  {name:<12}" + "".join(f"{statistics.mean(r[k] for r in rows):10.1f}" for k in rows[0]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
