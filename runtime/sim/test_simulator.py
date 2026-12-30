"""Checks of the simulator itself: .venv\\Scripts\\python.exe runtime\\sim\\test_simulator.py

Plays 25 minutes of the Black Sea test conversion twice with the same dice, and once with none on.
"""

from __future__ import annotations

import importlib.util
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("simulate", HERE / "simulate.py")
sim = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sim)


def run(players: str) -> dict:
    _, data, modules = sim.read_mission("black_sea", "source")
    result = sim.play(dict(variant=players, seed=1, minutes=25, players=sim.schedule(players), config="", server=1.0,
                           focus="fronts", model={}, data=data, modules=modules))
    del result["wall"]
    return result


def main() -> None:
    assert sim.schedule("0:0,10:4,40:12/3") == [[0, 0, 0], [10, 4, 0], [40, 12, 3]]
    with ProcessPoolExecutor(3) as pool:
        first, again, empty = pool.map(run, ("4", "4", "0"))
    for r in (first, empty):
        assert not [x for x in r["log"] if x["level"] == "error"], "the runtime had Lua errors"
        assert r["tracks"] and r["samples"][-1]["ground"] > 0, "nothing spawned"
    assert max(s["players"] for s in first["samples"]) == 4 and max(s["players"] for s in empty["samples"]) == 0
    assert any(1 in t["p"][4::5] for t in first["tracks"] if not t.get("air")), "no ground group drove"
    assert first["totals"]["flown"] > 0, "no AI flight flew"
    assert first["samples"][-1]["redCap"] > empty["samples"][-1]["redCap"], "red's air does not scale with the players"
    drop = lambda r: json.dumps([{k: v for k, v in x.items() if k not in ("log", "variant")} for x in (r,)], sort_keys=True)
    same = drop(first) == drop(again)
    replay = sim.load("rc_replay", HERE / "replay.py")
    page = replay.page([first], {"title": "", "names": ["4"], "rows": sim.table([first], ["4"])})
    assert "/*DATA*/" not in page and len(page) > 50000
    print("simulator: ok" + ("" if same else " (two runs with the same dice differ)"))


if __name__ == "__main__":
    main()
