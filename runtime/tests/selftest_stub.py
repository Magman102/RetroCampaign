"""Runs the test mission's checks (rc_selftest) on the stub: three server starts.

    python runtime/tests/selftest_stub.py [out/syria_north/RetroCampaign_Data.lua] [--lua luajit]

The same header tools/make_test_mission.py puts in a _TEST.miz (short timers, its own
save, stand-in players, the RCTEST checks) is loaded between the data file and the
runtime, and soak_run.lua plays each start until the runtime's own restart (no
scripted captures, no scripted players). Prints every "RCTEST" line and fails when the
three starts do not end with "RCTEST DONE" or a start raised a Lua error.

The stub records and does not fight, so checks that need DCS (a convoy driving, a
JTAC drone, hits, the CTLD troops moving) may FAIL or SKIP here: this proves the test
mission runs through its three starts without script errors, not DCS behaviour. Only
the _TEST.miz on the server does that.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
TESTS = ROOT / "runtime" / "tests"
sys.path.insert(0, str(ROOT))


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("data", nargs="?", default=str(ROOT / "out" / "syria_north" / "RetroCampaign_Data.lua"))
    p.add_argument("--lua", default=None)
    p.add_argument("--out", default="selftest-out")
    p.add_argument("--starts", type=int, default=4)
    p.add_argument("--again", action="store_true", help="keep going after RCTEST DONE: the next start begins the test again")
    p.add_argument("--no-win", action="store_true", help="as make_test_mission.py --no-win (two starts)")
    args = p.parse_args(argv)
    soak = load("rc_soak", TESTS / "soak.py")
    mtm = load("rc_make_test", ROOT / "tools" / "make_test_mission.py")
    lua = args.lua or soak.default_lua()
    out = Path(args.out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    runtime = soak.build_runtime(out / "RetroCampaign.lua")
    pre = soak.prelude(out / "prelude.lua")
    echo = (
        "do local info, warn = env.info, env.warning\n"
        "env.info = function(t, ...) if string.find(tostring(t), 'RCTEST', 1, true) then print(tostring(t)) end return info(t, ...) end\n"
        "env.warning = function(t, ...) if string.find(tostring(t), 'RCTEST', 1, true) then print(tostring(t)) end return warn(t, ...) end\n"
        "end\n"
    )
    # The squadrons' aircraft templates, which the stub leaves empty, as a .miz has them
    # (one unit with type, payload and livery), so the stand-in players can spawn.
    planes = (
        "for _, sq in ipairs(RetroCampaignData.squadrons) do\n"
        "\tlocal t = tostring(sq.dcsType)\n"
        "\tlocal heli = t:find('^Ka%-') or t:find('^Mi%-') or t:find('^AH%-') or t:find('^UH%-') or t:find('^SA342')\n"
        "\t\tor t:find('^CH%-') or t:find('^OH') or t:find('^SH%-')\n"
        "\tfor _, name in pairs(sq.templates or {}) do\n"
        "\t\t_DATABASE.Templates.Groups[name] = { CategoryID = heli and Group.Category.HELICOPTER or Group.Category.AIRPLANE, Template = { name = name,\n"
        "\t\t\tunits = { { name = name .. '-1', type = sq.dcsType, skill = 'High', livery_id = sq.livery,\n"
        "\t\t\t\tpayload = { pylons = {}, fuel = 5000, flare = 30, chaff = 30, gun = 100 } } } } }\n"
        "\tend\nend\n"
    )
    pre.write_text(pre.read_text(encoding="utf-8") + "\n" + planes + mtm.header("stub-1", win=not args.no_win) + echo, encoding="utf-8")
    data = Path(args.data)
    fs_in, lines, fatal = None, [], None
    for start in range(1, args.starts + 1):
        seg = out / f"start{start}"
        seg.mkdir()
        params = {
            "stub": str(TESTS / "dcs_stub.lua"), "data": str(data.resolve()), "prelude": str(pre),
            "runtime": str(runtime), "fsIn": str(fs_in) if fs_in else None, "endSnapIn": None,
            "fsOut": str(seg / "fs.lua"), "endSnapOut": str(seg / "endsnap.lua"),
            "resultOut": str(seg / "result.json"), "segment": start, "seed": start,
            "soakHours": 0, "soakEndHours": 6, "maxMissionHours": 2,
            "winAtHours": 1e9, "nextCaptureAt": None, "counterAtHours": None, "counterDone": False,
            "fpsBase": 60, "players": 0,
        }
        (seg / "params.lua").write_text("return " + soak.lua_value(params) + "\n", encoding="utf-8")
        code, stdout, stderr = soak.run_lua(lua, seg / "params.lua")
        (seg / "stdout.txt").write_text(stdout + "\n--- stderr ---\n" + stderr, encoding="utf-8")
        found = [ln.strip() for ln in stdout.splitlines() if "RCTEST" in ln]
        lines += found
        result_path = seg / "result.json"
        result = json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else {}
        errors = [e for e in result.get("events", []) if e.get("kind") in ("startErrors", "harness")]
        print(f"--- start {start}: {result.get('stopReason', 'FAILED')} after {result.get('missionHours', 0):.2f} h"
              f"{', events ' + str(errors) if errors else ''}")
        for ln in found:
            print("   ", ln)
        if code != 0 or not result_path.exists():
            fatal = (stderr or stdout)[-3000:]
            print(fatal)
            break
        fs_in = seg / "fs.lua"
        if any("RCTEST DONE" in ln for ln in found) and not args.again:
            break
    done = [ln for ln in lines if "RCTEST DONE" in ln]
    errors = [ln for ln in lines if re.search(r"RCTEST FAIL scripts", ln)]
    ok = bool(done) and not errors and not fatal
    stubOnly = [ln for ln in lines if re.search(r"RCTEST FAIL (convoy|ctld): .*(did not move|moved under)", ln)]
    if stubOnly:
        print("(the stub does not drive ground units, so the convoy and CTLD drive checks fail here by design)")
    print("SELFTEST STUB:", "PASSED (ran through)" if ok else "FAILED", "-", done[0] if done else "no RCTEST DONE line")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
