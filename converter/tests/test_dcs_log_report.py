"""tools/dcs_log_report.py (fix-plan B14): per-window figures from a made-up dcs.log."""
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import dcs_log_report as R  # noqa: E402

LOG = """\
2026-11-30 20:00:00.000 INFO    EDCORE (Main): DCS started
2026-11-30 20:00:05.000 ERROR   SCRIPTING (Main): something before the campaign
2026-11-30 20:01:00.000 INFO    SCRIPTING (Main): [RC] RetroCampaign 0.20 starting
2026-11-30 20:05:00.000 WARNING EDCORE (Main): ModelTimeQuantizer: ANTIFREEZE ENABLED
2026-11-30 20:06:00.000 WARNING EDCORE (Main): ModelTimeQuantizer: ANTIFREEZE ENABLED
2026-11-30 20:10:00.000 ERROR   SCRIPTING (Main): [RC] air tick failed: attempt to index nil at line 12
2026-11-30 20:20:00.000 ERROR   SCRIPTING (Main): [RC] air tick failed: attempt to index nil at line 13
2026-11-30 20:25:00.000 ERROR   SCRIPTING (Main): MOOSE: some other script error
2026-11-30 20:30:00.000 INFO    SCRIPTING (Main): [RC] stats: air=3/10/7 units=500 spawnFailed=2 errors=2 campaignH=0.5 luaKB=250000
2026-11-30 20:30:00.500 INFO    SCRIPTING (Main): [RC] timers (avg/max), last 30 min: world wake 62.0/186 ms x60 (124.0 ms/min), front line 11.0/117 ms x30 (11.0 ms/min)
2026-11-30 20:30:01.000 INFO    SCRIPTING (Main): [RC] memory: luaKB now 251000, low 240000, high 300000 since the last line; MOOSE groups=1
2026-11-30 20:55:00.000 INFO    SCRIPTING (Main): [RC] stats: air=3/12/9 units=510 spawnFailed=5 errors=2 campaignH=1.0 luaKB=260000
2026-11-30 20:55:01.000 INFO    SCRIPTING (Main): [RC] memory: luaKB now 260000, low 245000, high 320000 since the last line; MOOSE groups=1
  a continuation line without a time stamp
2026-11-30 21:25:00.000 INFO    SCRIPTING (Main): [RC] stats: air=3/12/9 units=505 spawnFailed=5 errors=2 campaignH=1.5 luaKB=255000
2026-11-30 21:25:01.000 INFO    SCRIPTING (Main): [RC] memory: luaKB now 255000, low 242000, high 310000 since the last line; MOOSE groups=1
2026-11-30 22:00:00.000 INFO    SCRIPTING (Main): [RC] RetroCampaign 0.20 starting
2026-11-30 22:40:00.000 INFO    SCRIPTING (Main): [RC] stats: units=480 spawnFailed=1 luaKB=200000
"""


def test_windows_and_totals():
    sessions = R.parse(io.StringIO(LOG), 30)
    assert [s.version for s in sessions] == ["before the campaign started", "0.20", "0.20"]
    pre, first, second = sessions
    assert sum(w.other_errors for w in pre.windows.values()) == 1
    w0, w1, w2 = (first.windows[i] for i in (0, 1, 2))
    assert (w0.freeze, w0.rc_errors, w0.other_errors) == (2, 2, 1)
    # 20:30 is minute 29 of a session that started 20:01: still the first window.
    assert (w0.units, w0.spawn_failed, w0.lua_low) == (500, 2, 240000)
    assert w0.worst_timer == "world wake 62.0/186 ms x60 (124.0 ms/min)"
    assert (w1.units, w1.spawn_failed, w1.lua_low) == (510, 3, 245000)
    assert (w2.units, w2.spawn_failed, w2.lua_low) == (505, 0, 242000)
    # The repeated error is one key once its numbers are masked.
    assert list(first.errors.values()) == [2]
    # A restart starts its own count: spawnFailed=1 is one failure, not a drop.
    assert second.windows[1].spawn_failed == 1 and second.windows[1].units == 480


def test_report_text():
    out = io.StringIO()
    R.report(R.parse(io.StringIO(LOG), 30), 30, out)
    text = out.getvalue()
    assert "Session 2026-11-30 20:01, 0.20" in text
    assert "total: 2 [RC] errors, 1 other script errors, 5 spawn failures, 2 ANTIFREEZE" in text
    assert "luaKB low points: flat" in text and "units: flat" in text
    assert "2x air tick failed: attempt to index nil at line #" in text


def test_trend_and_empty():
    assert R.trend([100, 100, 100, 150, 160, 170]).startswith("rising")
    assert R.trend([1, 2]) is None
    out = io.StringIO()
    R.report(R.parse(io.StringIO("2026-11-30 20:00:00.000 INFO    EDCORE (Main): hi\n")), 30, out)
    assert "No RetroCampaign session" in out.getvalue()
