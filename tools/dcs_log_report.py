"""Reads a DCS dcs.log and prints how a RetroCampaign session went, per 30 minutes.

    python tools/dcs_log_report.py "C:\\Users\\<you>\\Saved Games\\DCS.openbeta_server\\Logs\\dcs.log"
    python tools/dcs_log_report.py dcs.log --window 60

For soak runs (fix-plan B14, plan Phase 6 and 8): every long run is judged the same way.
Per window of wall-clock time since the mission started (each "RetroCampaign ... starting"
line opens a new session):

  luaKB low   the lowest Lua heap of the window ([RC] memory: ... low N, else [RC] stats luaKB=)
  units       live units at the last [RC] stats line of the window
  errors      [RC] error lines / other SCRIPTING error lines
  spawnFail   spawn failures in the window (rise of [RC] stats spawnFailed=)
  freeze      ModelTimeQuantizer ANTIFREEZE warnings
  worst timer the first (costliest) job of the window's [RC] timers line

Then, per session, the [RC] errors that repeat most and whether the luaKB low points and
unit counts stayed flat. Reads only the log; Python 3 standard library only.
"""
import argparse
import re
import sys
from datetime import datetime

LINE = re.compile(
    r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)(?:\.\d+)?\s+([A-Z]+)\s+(\S+)(?:\s+\(([^)]*)\))?:\s?(.*)$"
)
START = re.compile(r"\[RC\] RetroCampaign (\S+) starting")
STATS = re.compile(r"\[RC\] stats: (.*)")
MEMORY = re.compile(r"\[RC\] memory: luaKB now (\d+), low (\d+), high (\d+)")
TIMERS = re.compile(r"\[RC\] timers \(avg/max\), (?:last \d+ min: )?(.*)")
NUMBERS = re.compile(r"\d+(?:\.\d+)?")


def stat_fields(text):
    out = {}
    for part in text.split():
        if "=" in part:
            key, value = part.split("=", 1)
            try:
                out[key] = float(value.split("/")[0])
            except ValueError:
                pass
    return out


class Window:
    def __init__(self, index):
        self.index = index
        self.lua_low = None
        self.units = None
        self.rc_errors = 0
        self.other_errors = 0
        self.spawn_failed = 0
        self.freeze = 0
        self.worst_timer = ""

    def low(self, kb):
        self.lua_low = kb if self.lua_low is None else min(self.lua_low, kb)


class Session:
    def __init__(self, started, version):
        self.started = started
        self.version = version
        self.windows = {}
        self.errors = {}
        self.last_failed = None

    def window(self, at, minutes):
        index = max(0, int((at - self.started).total_seconds() // (minutes * 60)))
        if index not in self.windows:
            self.windows[index] = Window(index)
        return self.windows[index]


def parse(lines, minutes=30):
    """Returns the sessions found in the log lines (see the module docstring)."""
    sessions = []
    pre = None  # lines before the first RetroCampaign start (DCS start-up, the mission load)
    for raw in lines:
        m = LINE.match(raw.rstrip("\r\n"))
        if not m:
            continue
        stamp, level, source, _, text = m.groups()
        at = datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S")
        start = START.search(text)
        if start:
            sessions.append(Session(at, start.group(1)))
            continue
        if not sessions:
            if pre is None:
                pre = Session(at, "before the campaign started")
            session = pre
        else:
            session = sessions[-1]
        if "ANTIFREEZE" in text:
            session.window(at, minutes).freeze += 1
            continue
        if level == "ERROR" and source.startswith("SCRIPTING"):
            w = session.window(at, minutes)
            if "[RC]" in text:
                w.rc_errors += 1
                key = NUMBERS.sub("#", text.split("[RC]", 1)[1].strip())[:120]
                session.errors[key] = session.errors.get(key, 0) + 1
            else:
                w.other_errors += 1
            continue
        if "[RC]" not in text:
            continue
        w = session.window(at, minutes)
        s = STATS.search(text)
        if s:
            fields = stat_fields(s.group(1))
            if "luaKB" in fields:
                w.low(int(fields["luaKB"]))
            if "units" in fields:
                w.units = int(fields["units"])
            if "spawnFailed" in fields:
                failed = int(fields["spawnFailed"])
                w.spawn_failed += max(0, failed - (session.last_failed or 0))
                session.last_failed = failed
            continue
        mem = MEMORY.search(text)
        if mem:
            w.low(int(mem.group(2)))
            continue
        t = TIMERS.search(text)
        if t:
            w.worst_timer = t.group(1).split(", ")[0].strip()
    if pre is not None and pre.windows:
        for w in pre.windows.values():
            if w.rc_errors or w.other_errors:
                sessions.insert(0, pre)
                break
    return sessions


def trend(values):
    """'flat', 'rising' or 'falling': the last third's mean against the first third's,
    10 % either way counts as flat. None with fewer than 3 values."""
    values = [v for v in values if v is not None]
    if len(values) < 3:
        return None
    third = max(1, len(values) // 3)
    first = sum(values[:third]) / third
    last = sum(values[-third:]) / third
    if first <= 0:
        return "flat"
    change = (last - first) / first
    if change > 0.10:
        return "rising (%+.0f %%)" % (change * 100)
    if change < -0.10:
        return "falling (%+.0f %%)" % (change * 100)
    return "flat (%+.0f %%)" % (change * 100)


def report(sessions, minutes=30, out=sys.stdout):
    if not sessions:
        print("No RetroCampaign session in this log (no '[RC] RetroCampaign ... starting' line).", file=out)
        return
    for session in sessions:
        print("Session %s, %s" % (session.started.strftime("%Y-%m-%d %H:%M"), session.version), file=out)
        print("  %-11s %9s %6s %10s %9s %6s  %s" % ("time", "luaKB low", "units", "errors", "spawnFail", "freeze", "worst timer"), file=out)
        for index in sorted(session.windows):
            w = session.windows[index]
            span = "%d-%d min" % (index * minutes, (index + 1) * minutes)
            print("  %-11s %9s %6s %10s %9d %6d  %s" % (
                span,
                "-" if w.lua_low is None else w.lua_low,
                "-" if w.units is None else w.units,
                "%d/%d" % (w.rc_errors, w.other_errors),
                w.spawn_failed, w.freeze, w.worst_timer), file=out)
        windows = [session.windows[i] for i in sorted(session.windows)]
        totals = (sum(w.rc_errors for w in windows), sum(w.other_errors for w in windows),
                  sum(w.spawn_failed for w in windows), sum(w.freeze for w in windows))
        print("  total: %d [RC] errors, %d other script errors, %d spawn failures, %d ANTIFREEZE" % totals, file=out)
        mem, units = trend([w.lua_low for w in windows]), trend([w.units for w in windows])
        print("  luaKB low points: %s; units: %s" % (mem or "too short to tell", units or "too short to tell"), file=out)
        repeats = sorted(((n, key) for key, n in session.errors.items() if n > 1), reverse=True)[:5]
        if repeats:
            print("  repeating [RC] errors:", file=out)
            for n, key in repeats:
                print("    %5dx %s" % (n, key), file=out)
        print(file=out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("log", help="path to dcs.log")
    parser.add_argument("--window", type=int, default=30, help="minutes per row (default 30)")
    args = parser.parse_args(argv)
    with open(args.log, encoding="utf-8", errors="replace") as f:
        sessions = parse(f, args.window)
    report(sessions, args.window)
    return 0


if __name__ == "__main__":
    sys.exit(main())
