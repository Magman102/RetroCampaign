"""Makes a test mission from a converted one: RetroCampaign_<campaign>_TEST.miz.

    .venv\\Scripts\\python.exe tools\\make_test_mission.py "out\\falcon\\RetroCampaign_The_Falcon_went_over_the_mountain.miz"
        [--minutes 30]      mission length between the test's own restarts (default 30)
        [--players 2-10]    stand-in players, the total changes every 10 min (default 2-10)
        [--no-win]          leave out the win and reset (start 2 only checks the restart)

Owner 2026-12-06: "multiple day runs take too long and are not reliable with player
counts". The test mission is the same world as the mission it comes from, with the
current runtime and, in front of it:

* its own campaign name (<campaign> TEST), so its save, stats and restarts never touch
  the real campaign's;
* short timers: a restart every --minutes, the first supply convoy after 2 min,
  attack and artillery convoys after 5-6 min, a lost JTAC's slot shut for 2 min, the
  main front hot for 10 min, a 2-minute countdown after a win;
* rc_selftest on: stand-in players (AI aircraft the campaign counts as players) and
  the checks, each a "[RC] RCTEST PASS|FAIL|SKIP" line in dcs.log. Start 1 checks
  scripts, SAM placement, a convoy, a JTAC lost and its cooldown, a CTLD troop drop,
  hit reactions, deaths and a capture; start 2 the restart, then takes every red base
  for a win (a few minutes, then the 2-minute countdown); start 3 the reset to turn
  zero, then "RCTEST DONE" two minutes in. About 40 minutes with the default 30, plus
  the mission loads. Left running, the next start begins the test again, so an
  overnight run gives a result every 40 minutes or so. tools/rctest_report.py reads
  the results from dcs.log.

Put the _TEST.miz where the server loads the campaign from (the folder the normal
mission reloads itself from: <Saved Games>\\<server>\\Missions\\RetroCampaign) and
start it on an empty server. Making the test mission again starts a new test (each
build has its own id; the old TEST saves are cleared at its first start).
"""

from __future__ import annotations

import argparse
import datetime
import random
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def header(build_id: str, minutes: float = 30, players: tuple[int, int] = (2, 10), win: bool = True,
           mission_name: str | None = None) -> str:
    """The Lua put in front of the runtime in the test mission. mission_name: the test
    .miz's file name, which the restart reloads (not the normal mission's missionFile)."""
    lo, hi = players
    reload = ""
    if mission_name:
        safe = mission_name.replace("\\", "\\\\").replace('"', '\\"')
        reload = f"""	if lfs and lfs.writedir then
		local r = RetroCampaignConfig.restart
		r.missionFile = lfs.writedir() .. "Missions/" .. (r.missionFolder or "RetroCampaign") .. "/{safe}"
	end
"""
    return f"""-- RetroCampaign TEST mission (tools/make_test_mission.py, build {build_id}).
-- Short timers, its own save (<campaign> TEST), stand-in players and the RCTEST checks.
do
	local function put(dst, src)
		for k, v in pairs(src) do
			if type(v) == "table" and type(dst[k]) == "table" then
				put(dst[k], v)
			else
				dst[k] = v
			end
		end
	end
	RetroCampaignConfig = type(RetroCampaignConfig) == "table" and RetroCampaignConfig or {{}}
	put(RetroCampaignConfig, {{
		selftest = {{ enabled = true, buildId = "{build_id}", win = {"true" if win else "false"},
			standIns = {{ min = {lo}, max = {hi} }} }},
		restart = {{ hours = {minutes / 60:.4f}, warnMinutes = {{ 5, 1 }}, wonMinutes = 2, wonWarnMinutes = {{ 1 }} }},
		convoyOps = {{
			supply = {{ firstSeconds = 120, everySeconds = 900 }},
			attack = {{ firstSeconds = 360, everySeconds = 1200, retrySeconds = 180 }},
			artillery = {{ firstSeconds = 300, everySeconds = 1200, retrySeconds = 180, stationSeconds = 600 }},
		}},
		jtac = {{ lostCooldownSeconds = 120, idleSeconds = 300 }},
		frontfocus = {{ coolSeconds = 120, mainFront = {{ holdMinutes = 10 }} }},
	}})
{reload}	local data = RetroCampaignData
	if type(data) == "table" and type(data.meta) == "table" and type(data.meta.campaign) == "string"
		and not string.find(data.meta.campaign, " TEST$") then
		data.meta.campaign = data.meta.campaign .. " TEST"
	end
end

"""


def test_path(miz: Path) -> Path:
    return miz.with_name(miz.stem + "_TEST.miz")


def parse_players(text: str) -> tuple[int, int]:
    parts = text.replace(" ", "").split("-")
    lo = int(parts[0])
    hi = int(parts[1]) if len(parts) > 1 else lo
    if lo < 0 or hi < lo:
        raise argparse.ArgumentTypeError("players: MIN-MAX, e.g. 2-10")
    return lo, hi


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("miz", type=Path, help="a converted RetroCampaign_<campaign>.miz")
    p.add_argument("--minutes", type=float, default=30, help="mission length between restarts (default 30)")
    p.add_argument("--players", type=parse_players, default=(2, 10), help="stand-in players MIN-MAX (default 2-10)")
    p.add_argument("--no-win", action="store_true", help="no win and reset in start 2")
    args = p.parse_args(argv)
    if not args.miz.is_file():
        print(f"not found: {args.miz}")
        return 2
    if args.miz.stem.endswith("_TEST"):
        print(f"{args.miz} is a test mission already; give the normal one")
        return 2
    from tools.build_runtime import build
    from tools.refresh_runtime import refresh

    build_id = datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + format(random.randrange(16 ** 4), "04x")
    runtime = header(build_id, args.minutes, args.players, not args.no_win, test_path(args.miz).name).encode("utf-8") + Path(build()).read_bytes()
    out = test_path(args.miz)
    shutil.copyfile(args.miz, out)
    if not refresh(out, runtime):
        return 1
    print(f"test mission: {out}\n  build {build_id}; restart every {args.minutes:g} min; stand-in players "
          f"{args.players[0]}-{args.players[1]}; {'no win' if args.no_win else 'win and reset in start 2'}\n"
          "  Put it next to the normal mission on the server and start it with nobody on.\n"
          "  Results: \"[RC] RCTEST\" lines in dcs.log (python tools/rctest_report.py dcs.log).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
