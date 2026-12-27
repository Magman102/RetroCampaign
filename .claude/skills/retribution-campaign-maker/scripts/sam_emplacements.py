"""SAM / radar emplacements built into a DCS map (empty revetments and pads the map
makers placed at real sites), so SAM and radar objectives sit where DCS has the prepared
site, not in an open field. Their positions are in the map's binary scenery data, so DCS
itself is asked once, from a mission script.

  1. python sam_emplacements.py lua THEATER [--out FILE.lua]
       writes a mission script. Run it once in DCS on that map: any mission (a new empty
       one is fine) with a MISSION START trigger -> DO SCRIPT FILE <that file>, then fly /
       spectate for ~1 minute until dcs.log says SAMDUMP_DONE. It uses env.info only:
       no MissionScripting.lua change needed. It searches the map in 50 km squares, a few
       per second, so DCS does not freeze.
  2. python sam_emplacements.py import THEATER [LOG]      (default LOG: Saved Games\\DCS\\Logs\\dcs.log)
       reads the SAMDUMP lines, chains the parts of one emplacement (within 150 m) into a
       site and writes <skill>/data/emplacements/<Map>.json: per site its centre pad
       (SAM_MOUND_01 on Sinai), launcher pads (centres of the SAM_MOUND_03 revetment
       rings: owner's sinaisam.miz puts each launcher there, 1-2 m off), other berms and
       the raw parts. It also writes the converter's copy (real sites only: centre pad
       or 3+ revetments) to <converter>/converter/data/emplacements/<pydcs terrain>.json;
       converter/emplacements.py puts each converted SAM layout's launchers into the
       revetments and its tracking radar on the centre pad. overlay.py then shows them
       ("DCS SAM/radar emplacements" layer). It also prints every scenery type name seen,
       to refine --match if the map names its emplacements differently.
  3. python sam_emplacements.py snap SPEC.yaml [--max-km 15] [--types lorad,merad,shorad,ewr] [--write]
       moves each SAM/EWR objective of the spec (written `at: [lat, lon]`) to the nearest
       unused emplacement within --max-km. Prints the moves; writes SPEC.snapped.yaml, or
       the spec itself with --write (then run roads/overlay/build again). Objectives given
       as {near: ...} are left alone.

Default --match (case-insensitive Lua patterns on the scenery type name): sam, s%-?75,
s%-?125, s%-?200, sa%-?%d, hawk, nike, radar, revet, emplac, launcher pad. Adjust with
--match on the `lua` command; the type histogram from `import` shows what the map uses.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402
import airport_cache  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data" / "emplacements"
DEFAULT_MATCH = ["sam", "s%-?75", "s%-?125", "s%-?200", "sa%-?%d", "hawk", "nike", "radar", "revet", "emplac",
                 "launcher pad"]
SAM_TYPES = ("lorad", "lorad_west", "merad", "merad_west")  # the site-based systems; SHORAD/EWR stay put

LUA = r"""-- SAM/radar emplacement dump for __MAP__ (retribution-campaign-maker sam_emplacements.py)
-- Fast: the campaign area only, in 10 km squares, as many per frame as an object budget
-- allows; each scenery TYPE is matched against the patterns once (cached), so the millions
-- of fences/trees cost one table lookup each. Writes every matching object to dcs.log as
--   SAMDUMP <type> <lat> <lon>
-- plus SAMDUMP_TYPE <type> <count> for every scenery type seen, and SAMDUMP_DONE <n> at the end.
-- env.info only: no MissionScripting.lua change needed. Keep the mission running (not paused).
local patterns = { __PATTERNS__ }
local x0, x1, z0, z1, step = __X0__, __X1__, __Z0__, __Z1__, 10000
local BUDGET = 200000   -- scenery objects visited per frame before yielding
local cells = {}
for x = x0, x1 - 1, step do
  for z = z0, z1 - 1, step do cells[#cells + 1] = { x = x, z = z } end
end
local n, seen, isMatch, i, visited, lastPct = 0, {}, {}, 0, 0, -10
local find, lower = string.find, string.lower
local function found(o)
  visited = visited + 1
  local ok, t = pcall(o.getTypeName, o)
  if not ok or not t then return true end
  local c = seen[t]
  if c then
    seen[t] = c + 1
  else
    seen[t] = 1
    local l, m = lower(t), false
    for _, p in ipairs(patterns) do if find(l, p) then m = true break end end
    isMatch[t] = m
  end
  if isMatch[t] then
    local lat, lon = coord.LOtoLL(o:getPoint())
    env.info(string.format("SAMDUMP %s %.6f %.6f", string.gsub(t, "%s", "_"), lat, lon))
    n = n + 1
  end
  return true
end
local function work()
  visited = 0
  while visited < BUDGET do
    i = i + 1
    local c = cells[i]
    if not c then
      for t, k in pairs(seen) do env.info("SAMDUMP_TYPE " .. string.gsub(t, "%s", "_") .. " " .. k) end
      env.info("SAMDUMP_DONE " .. n)
      trigger.action.outText("SAM emplacement dump done: " .. n .. " objects (see dcs.log)", 30)
      return nil
    end
    pcall(world.searchObjects, Object.Category.SCENERY, { id = world.VolumeType.BOX, params = {
      min = { x = c.x, y = -500, z = c.z }, max = { x = c.x + step, y = 6000, z = c.z + step } } }, found)
  end
  local pct = math.floor(i * 100 / #cells)
  if pct >= lastPct + 10 then
    lastPct = pct
    trigger.action.outText("SAM emplacement dump: " .. pct .. " %", 3)
  end
  return timer.getTime() + 0.01
end
env.info("SAMDUMP_START __MAP__ " .. #cells .. " squares")
trigger.action.outText("SAM emplacement dump started (" .. #cells .. " squares)", 5)
timer.scheduleFunction(work, nil, timer.getTime() + 0.5)
"""


def map_folder(theater: str) -> str:
    from overlay import TERRAIN_FOLDER

    return TERRAIN_FOLDER[_ret.theater_key(theater)]


def cmd_lua(a) -> None:
    """The search box: the campaign's area (--spec: bases, FOBs and objectives + --margin-km)
    or the map's airfields + margin; DCS x/z rounded out to the 10 km squares."""
    from dcs.mapping import LatLng, Point

    import dcs_charts

    theater = a.theater
    if a.spec:
        import scenery

        theater, (s_, w_, n_, e_) = scenery.spec_area(Path(a.spec), a.margin_km)
    else:
        if not theater:
            sys.exit("give THEATER or --spec SPEC")
        aps = airport_cache.load(theater)
        dla = a.margin_km / 110.6
        s_, n_ = min(p["lat"] for p in aps) - dla, max(p["lat"] for p in aps) + dla
        dlo = a.margin_km / (111.3 * math.cos(math.radians((s_ + n_) / 2)))
        w_, e_ = min(p["lon"] for p in aps) - dlo, max(p["lon"] for p in aps) + dlo
    lt = dcs_charts.LiteTerrain(theater)
    pts = [Point.from_latlng(LatLng(la, lo), lt) for la in (s_, n_) for lo in (w_, e_)]
    step = 10000
    x0 = math.floor(min(p.x for p in pts) / step) * step
    x1 = math.ceil(max(p.x for p in pts) / step) * step
    z0 = math.floor(min(p.y for p in pts) / step) * step
    z1 = math.ceil(max(p.y for p in pts) / step) * step
    pats = a.match.split(",") if a.match else DEFAULT_MATCH
    text = (LUA.replace("__MAP__", map_folder(theater)).replace("__X0__", str(x0)).replace("__X1__", str(x1))
            .replace("__Z0__", str(z0)).replace("__Z1__", str(z1))
            .replace("__PATTERNS__", ", ".join(f'"{p}"' for p in pats)))
    out = Path(a.out) if a.out else (DATA / f"dump_{map_folder(theater)}.lua")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    _write_miz(a, theater, out)
    n = (x1 - x0) // step * ((z1 - z0) // step)
    print(f"Wrote {out}\n{n} squares of 10 km ({(x1 - x0) / 1000:.0f} x {(z1 - z0) / 1000:.0f} km). Mission editor: new "
          f"mission on {theater}, TRIGGERS: MISSION START -> DO SCRIPT FILE -> this file; fly (not paused) until "
          f"the message / dcs.log says SAMDUMP_DONE, then `sam_emplacements.py import {theater}`.")



def map_block(text: str, tag: str, map_name: str) -> str:
    """The log text of the LAST `<tag>_START <map>` run up to its `<tag>_DONE` (one DCS
    session can hold dumps of several maps; only this map's latest run counts)."""
    k = text.rfind(f"{tag}_START {map_name}")
    if k < 0:
        return ""
    e = text.find(f"{tag}_DONE", k)
    return text[k:] if e < 0 else text[k:text.find("\n", e) + 1 or len(text)]


def cmd_import(a) -> None:
    log = Path(a.log) if a.log else Path.home() / "Saved Games" / "DCS" / "Logs" / "dcs.log"
    text = map_block(log.read_text(encoding="utf-8", errors="replace"), "SAMDUMP", map_folder(a.theater))
    pts = [(float(la), float(lo), t) for t, la, lo in re.findall(r"SAMDUMP (\S+) (-?[\d.]+) (-?[\d.]+)", text)]
    types = sorted(((int(k), t) for t, k in re.findall(r"SAMDUMP_TYPE (\S+) (\d+)", text)), reverse=True)
    if not pts:
        sys.exit(f"no SAMDUMP lines in {log} (run the `lua` script in DCS first)")
    # *_CRASH is the same mound's destroyed model at the same spot; drop names that only
    # matched the patterns by accident (an opera house, ATC radars).
    pts = [(la, lo, t.upper().removesuffix("_CRASH")) for la, lo, t in pts]
    pts = list({(round(la, 6), round(lo, 6), t) for la, lo, t in pts if not EXCLUDE.search(t)})
    out = [site_record(c) for c in clusters(pts, SITE_LINK_KM)]
    out.sort(key=lambda s: (-len(s["launchers"]), s["lat"]))
    DATA.mkdir(parents=True, exist_ok=True)
    f = DATA / f"{map_folder(a.theater)}.json"
    f.write_text(json.dumps({"theater": a.theater, "source": str(log), "sites": out}, indent=1), encoding="utf-8")
    print(f"{len(pts)} matching objects -> {len(out)} emplacements; wrote {f}")
    # The converter's copy (converter/emplacements.py puts SAM layouts on these): proper
    # sites only, with every mound piece so support vehicles keep off the berms; keyed by
    # pydcs terrain name.
    keep = [{"lat": s["lat"], "lon": s["lon"], "centre_pad": s["centre_pad"],
             "launchers": [l[:2] for l in s["launchers"] if l[2] >= MIN_RING_PIECES],
             "parts": [p[:2] for p in s["parts"]]}
            for s in out if is_proper(s)]
    conv = _ret.CONVERTER / "converter" / "data" / "emplacements" / f"{PYDCS_NAME[_ret.theater_key(a.theater)]}.json"
    conv.parent.mkdir(parents=True, exist_ok=True)
    conv.write_text(json.dumps({"theater": a.theater, "source": "sam_emplacements.py import (DCS scenery dump)",
                                "sites": keep}, separators=(",", ":")), encoding="utf-8")
    print(f"{len(keep)} usable SAM sites for the converter; wrote {conv}")
    by = {}
    for s in out:
        by[s["type"]] = by.get(s["type"], 0) + 1
    print("emplacement types:", ", ".join(f"{k} {v}" for k, v in sorted(by.items(), key=lambda x: -x[1])))
    if types:
        print("all scenery types seen (most common first; use them to refine --match):")
        for k, t in types[:60]:
            print(f"  {k:7}  {t}")


def km(a, b, c, d) -> float:
    return math.hypot((a - c) * 110.6, (b - d) * 111.3 * math.cos(math.radians(a)))


#: theater key -> pydcs terrain .name (the converter's data file name)
PYDCS_NAME = {
    "afghanistan": "Afghanistan", "caucasus": "Caucasus", "falklands": "Falklands", "germanycw": "GermanyCW",
    "iraq": "Iraq", "kola": "Kola", "marianaislands": "MarianaIslands", "nevada": "Nevada", "normandy": "Normandy",
    "persian gulf": "PersianGulf", "sinai": "SinaiMap", "syria": "Syria", "the channel": "TheChannel",
}
#: scenery that matched the default patterns but is not a SAM emplacement
EXCLUDE = re.compile(r"OPERA|NATS_RADAR|SAMUEL", re.I)
#: parts of one site chain together within this distance (Sinai SA-2 sites: rings at
#: ~80 m from the centre pad, a side berm group out to ~200 m)
SITE_LINK_KM = 0.15
#: mound pieces of one launcher revetment ring lie within this distance of each other
RING_LINK_KM = 0.035
#: Sinai's model names: centre pad, launcher ring pieces, other berms (owner's
#: sinaisam.miz, 2026-11-30: the SNR-75 on SAM_MOUND_01, each launcher in the middle of a
#: ring of three SAM_MOUND_03 pieces, 1-2 m off)
CENTRE_TYPES = ("SAM_MOUND_01",)
RING_TYPES = ("SAM_MOUND_03",)


#: a launcher revetment is a ring of (usually three) pieces; a lone piece is not one
MIN_RING_PIECES = 2
#: a proper SAM site: centre pad and this many revetment rings. Owner, 2026-11-30, on
#: the first demo: a SA-6 put into rows of single mounds (vehicle revetments) was a
#: "random site in nowhere" next to empty real sites.
MIN_SITE_RINGS = 4


def is_proper(s: dict) -> bool:
    return bool(s.get("centre_pad")) and \
        sum(1 for l in s.get("launchers", []) if l[2] >= MIN_RING_PIECES) >= MIN_SITE_RINGS


def clusters(pts: list[tuple], link_km: float) -> list[list[tuple]]:
    """Single-linkage clusters of (lat, lon, ...) points."""
    left = list(pts)
    out = []
    while left:
        group = [left.pop()]
        i = 0
        while i < len(group):
            la, lo = group[i][0], group[i][1]
            near = [p for p in left if km(la, lo, p[0], p[1]) < link_km]
            for p in near:
                left.remove(p)
            group += near
            i += 1
        out.append(group)
    return out


def site_record(parts: list[tuple]) -> dict:
    """One emplacement: its centre pad, launcher pads (ring centres), other berms, parts."""
    rings = [c for c in clusters([p for p in parts if p[2] in RING_TYPES], RING_LINK_KM)]
    launchers = [[round(statistics.mean(p[0] for p in r), 6), round(statistics.mean(p[1] for p in r), 6), len(r)]
                 for r in rings]
    centres = [p for p in parts if p[2] in CENTRE_TYPES]
    if centres:
        c = centres[0]
        centre, has_pad = (c[0], c[1]), True
    else:
        src = launchers or parts
        centre, has_pad = (statistics.mean(p[0] for p in src), statistics.mean(p[1] for p in src)), False
    types: dict[str, int] = {}
    for p in parts:
        types[p[2]] = types.get(p[2], 0) + 1
    other = [[round(p[0], 6), round(p[1], 6), p[2]] for p in parts if p[2] not in RING_TYPES + CENTRE_TYPES]
    return {"lat": round(centre[0], 6), "lon": round(centre[1], 6), "centre_pad": has_pad,
            "type": max(types, key=types.get), "count": len(parts), "types": types,
            "launchers": launchers, "other": other,
            "parts": [[round(p[0], 6), round(p[1], 6), p[2]] for p in parts]}


def cmd_snap(a) -> None:
    import yaml

    spec_path = a.spec.resolve()
    with open(spec_path, encoding="utf-8", newline="") as fh:  # keep the file's own line endings
        text = fh.read()
    spec = yaml.safe_load(text)
    f = DATA / f"{map_folder(spec['campaign']['theater'])}.json"
    if not f.is_file():
        sys.exit(f"{f} missing: run `lua` in DCS, then `import` first")
    sites = json.loads(f.read_text(encoding="utf-8"))["sites"]
    if any("launchers" in s for s in sites):  # newer import: only real sites, not loose berms
        sites = [s for s in sites if is_proper(s)]
    want = set(a.types.split(",")) if a.types else set(SAM_TYPES)
    used: set[int] = set()
    moves = 0
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        m = re.search(r"type:\s*([a-z_]+)\b.*?\bat:\s*\[\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*\]", line)
        if not m or m.group(1) not in want:
            continue
        la, lo = float(m.group(2)), float(m.group(3))
        ewr = m.group(1) == "ewr"
        # an EWR never takes a SAM site's launcher revetments (Sinai: EWRs moved up to 14 km onto
        # SA-2 rings, leaving the SAMs nowhere to go): only a radar-only emplacement, 5 km at most
        best = min(((km(la, lo, s["lat"], s["lon"]), k) for k, s in enumerate(sites)
                    if k not in used and not (ewr and s.get("launchers"))), default=None)
        if ewr and best and best[0] > min(a.max_km, 5.0):
            best = None
        name = re.search(r"name:\s*\"?([^\",}]+)", line)
        label = name.group(1).strip() if name else f"line {i + 1}"
        if best and best[0] <= a.max_km:
            used.add(best[1])
            s = sites[best[1]]
            start = line.rfind("[", 0, m.start(2))
            end = line.index("]", m.end(3)) + 1
            lines[i] = f"{line[:start]}[{s['lat']:.5f}, {s['lon']:.5f}]{line[end:]}"
            moves += 1
            pads = len(s.get("launchers", []))
            print(f"  {label}: moved {best[0]:.1f} km onto a DCS SAM site ({pads} launcher revetments"
                  + (", centre pad)" if s.get("centre_pad") else ")"))
        else:
            print(f"  {label}: no free emplacement within {a.max_km} km"
                  + (f" (nearest {best[0]:.1f} km)" if best else ""))
    out = spec_path if a.write else spec_path.with_name(spec_path.stem.replace(".spec", "") + ".snapped.spec.yaml")
    with open(out, "w", encoding="utf-8", newline="") as fh:
        fh.write("".join(lines))
    print(f"{moves} objectives snapped; wrote {out}" + ("" if a.write else " (copy it over the spec, or use --write)"))


def _write_miz(a, theater: str, lua: Path) -> None:
    """--miz: wrap the script in a ready-to-fly mission (dump_miz.py), also in Saved Games/DCS/Missions."""
    if not getattr(a, "miz", False):
        return
    import dump_miz

    for f in dump_miz.write(theater, [lua], lua.with_name(f"DUMP_{lua.stem}.miz")):
        print(f"Wrote mission {f} (fly it: no mission editor steps)")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("lua")
    s.add_argument("--miz", action="store_true", help="also write a ready-to-fly mission running it (dump_miz.py)")
    s.add_argument("theater", nargs="?")
    s.add_argument("--spec", help="only the campaign's area (bases, FOBs, objectives + --margin-km)")
    s.add_argument("--margin-km", type=float, default=25.0)
    s.add_argument("--out", type=Path)
    s.add_argument("--match", help="comma-separated Lua patterns on scenery type names")
    s = sub.add_parser("import")
    s.add_argument("theater")
    s.add_argument("log", nargs="?")
    s = sub.add_parser("snap")
    s.add_argument("spec", type=Path)
    s.add_argument("--max-km", type=float, default=15)
    s.add_argument("--types", help=f"objective types to snap (default {','.join(SAM_TYPES)})")
    s.add_argument("--write", action="store_true")
    a = p.parse_args()
    globals()["cmd_" + a.cmd](a)


if __name__ == "__main__":
    main()
