"""SAM / radar emplacements built into a DCS map (empty revetments and pads the map
makers placed at real sites), so SAM and radar objectives sit where DCS has the prepared
site, not in an open field.

Two kinds of map:
  - PAINTED sites (Syria): every launcher stands on a round pad, 24 m in radius, painted on
    the terrain in the "Building" layer of <Map>.surface5: rings of six round a radar (S-75,
    S-125, S-200), fours (Kub), with their service roads and berms. `scan` reads them
    offline in seconds: no DCS run.
  - MOUND sites (Sinai): the revetments are scenery objects, so DCS itself is asked once,
    from a mission script (`lua`, then `import`).

  0. python sam_emplacements.py scan THEATER
       finds the painted launcher pads and writes the same two files as `import` (below). It
       also reads the owner's SAM template mission of the map (converter/data/sam_templates,
       from templates/sam/Levant_SAM_Template.miz; Magman102 2026-12-28: "a majority of them are
       already placed perfectly in the levant sam template miz"):
         - where the template's launchers stand on the painted pads, the site takes the whole
           drawn layout (`spots`: radars, trucks, headings), and counts for a whole battery;
         - where they stand beside the pads, the pads win;
         - its SAM sites without painted pads are kept as `drawn` sites: SAMs may use them (a
           painted one first), and they are not reserved ground, for DCS has nothing there.
       Try it first on any map; "no painted launcher pads" means the map needs `lua`.
     python sam_emplacements.py near THEATER LAT LON [--km 25]
       lists the prepared sites round a point. A FOB, a strike target or armour never
       belongs on one (`pad_near`): scenery.py, ingame.py and layers.py leave them out and
       build_campaign.py / validate_campaign.py warn. (Magman102 2026-12-28: Ramtha Line had
       FOB Deraa and FOB Izra on two S-75 sites and bombed two more as "ammo bunkers",
       while its S-75s stood in open fields: the site's six BUNKERHILL shelters look like
       an ammo depot or a small barracks to a script that knows buildings only.)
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
       unused emplacement within --max-km that its own side holds, SAM_SPACING_KM from its
       side's other SAMs and SAM_FRONT_KM behind the front (layers.py's doctrine rules; a SAM
       already closer than that may stay as close as it was). Prints the moves; writes
       SPEC.snapped.yaml, or the spec itself with --write (then run roads/overlay/build
       again). Objectives given as {near: ...} are left alone.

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
#: painted launcher pads (`scan`): one round patch of the house-ground layer, 24-25 m in radius
#: on Syria (829 of them, every one 24 or 25 m; Sinai has none, its sites are mounds)
PAD_LAYER = "building"
PAD_RADIUS_M = (20.0, 30.0)
#: this many pads together are a prepared site and stay free for air defence ...
MIN_SITE_PADS = 3
#: ... pads this far apart are one site (rings are 60-90 m between neighbours, S-200 rings 150)
PAD_LINK_M = 150.0
#: a pad this near the middle of a site is its radar's, the others are launchers'
CENTRE_PAD_M = 35.0
#: anything this close to a launcher pad (m) stands on the site ...
ON_SITE_M = 200.0
#: ... and a FOB's compound (160 m either way) needs this much, or its barracks stand on the pads
FOB_ON_SITE_M = 350.0
#: ... and so do the map's buildings (measured on Syria's 23 identical S-75 sites: shelters,
#: stores and hut 59-189 m from the nearest pad, the next unrelated building 257 m)
SITE_BUILDING_M = 200.0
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
    print(f"{len(pts)} matching objects -> {len(out)} emplacements")
    write_sites(a.theater, str(log), out, "sam_emplacements.py import (DCS scenery dump)")
    by = {}
    for s in out:
        by[s["type"]] = by.get(s["type"], 0) + 1
    print("emplacement types:", ", ".join(f"{k} {v}" for k, v in sorted(by.items(), key=lambda x: -x[1])))
    if types:
        print("all scenery types seen (most common first; use them to refine --match):")
        for k, t in types[:60]:
            print(f"  {k:7}  {t}")


def write_sites(theater: str, source: str, out: list[dict], conv_source: str = "") -> None:
    """The skill's file and the converter's copy (converter/emplacements.py puts SAM layouts on
    these): proper sites only, with every mound piece so support vehicles keep off the berms;
    keyed by pydcs terrain name."""
    DATA.mkdir(parents=True, exist_ok=True)
    f = DATA / f"{map_folder(theater)}.json"
    f.write_text(json.dumps({"theater": theater, "source": source, "sites": out}, indent=1), encoding="utf-8")
    print(f"{len(out)} sites; wrote {f}")
    keep = [{"lat": s["lat"], "lon": s["lon"], "centre_pad": s["centre_pad"],
             "launchers": [l[:2] for l in s["launchers"] if l[2] >= MIN_RING_PIECES],
             "parts": [p[:2] for p in s["parts"]],
             **({k: s[k] for k in ("template", "x", "y", "spots")} if s.get("spots") else {})}
            for s in out if is_proper(s) and not s.get("drawn")]
    conv = _ret.CONVERTER / "converter" / "data" / "emplacements" / f"{PYDCS_NAME[_ret.theater_key(theater)]}.json"
    conv.parent.mkdir(parents=True, exist_ok=True)
    conv.write_text(json.dumps({"theater": theater, "source": conv_source or source, "sites": keep},
                               separators=(",", ":")), encoding="utf-8")
    print(f"{len(keep)} usable SAM sites for the converter; wrote {conv}")


def km(a, b, c, d) -> float:
    return math.hypot((a - c) * 110.6, (b - d) * 111.3 * math.cos(math.radians(a)))


# ------------------------------------------------------------------ prepared sites, for the other tools
_SITES: dict[str, tuple[tuple[int, int], list[dict]]] = {}


def load_sites(theater: str) -> list[dict]:
    """The map's prepared sites (data/emplacements/<Map>.json), [] when none are known."""
    f = DATA / f"{map_folder(theater)}.json"
    if not f.is_file():
        return []
    st = f.stat()
    sig = (st.st_size, st.st_mtime_ns)
    hit = _SITES.get(str(f))
    if hit is None or hit[0] != sig:
        hit = (sig, json.loads(f.read_text(encoding="utf-8")).get("sites", []))
        _SITES[str(f)] = hit
    return hit[1]


def reserved_sites(theater: str) -> list[dict]:
    """Prepared sites that nothing but air defence may stand on: the proper ones and, on a map
    with painted pads, every group of MIN_SITE_PADS+ pads. Not the template mission's `drawn`
    sites: DCS itself has nothing there."""
    return [s for s in load_sites(theater)
            if not s.get("drawn") and (is_proper(s) or len(s.get("pads") or []) >= MIN_SITE_PADS)]


def fields(system: object, site: dict) -> bool:
    """True when the site was drawn for this system ("SA-2/S-75" at the template's SA-2 site)."""
    mine, drawn = str(system or ""), str(site.get("system") or "")
    return bool(drawn) and re.search(rf"\b{re.escape(drawn)}\b", mine, re.I) is not None


def pad_near(theater: str, lat: float, lon: float, within_m: float = ON_SITE_M) -> "tuple[float, dict] | None":
    """(distance m, site) of the prepared site whose nearest launcher pad (or centre) is within
    within_m of a point, else None."""
    best = None
    for s in reserved_sites(theater):
        if abs(s["lat"] - lat) > 0.02 or abs(s["lon"] - lon) > 0.02:
            continue
        pts = s.get("pads") or [p[:2] for p in s.get("launchers", [])]
        d = min(km(lat, lon, p[0], p[1]) for p in [*pts, (s["lat"], s["lon"])]) * 1000
        if d <= within_m and (best is None or d < best[0]):
            best = (d, s)
    return best


def site_buildings(theater: str, buildings: list[dict]) -> set[str]:
    """Ids of the map buildings that are part of a prepared site (its shelters, stores, huts):
    not an ammo depot, not a barracks."""
    cells: dict[tuple[int, int], list[tuple[float, float]]] = {}
    for s in reserved_sites(theater):
        for p in s.get("pads") or [p[:2] for p in s.get("launchers", [])]:
            cells.setdefault((int(p[0] * 200), int(p[1] * 200)), []).append((p[0], p[1]))
    out: set[str] = set()
    if not cells:
        return out
    for b in buildings:
        i, j = int(b["lat"] * 200), int(b["lon"] * 200)  # cells of 0.005 deg: 550 m x 400 m+
        if any(km(b["lat"], b["lon"], la, lo) * 1000 <= SITE_BUILDING_M
               for di in (-1, 0, 1) for dj in (-1, 0, 1) for la, lo in cells.get((i + di, j + dj), ())):
            out.add(str(b["id"]))
    return out


# ------------------------------------------------------------------ painted pads (`scan`)
def painted_pads(theater: str) -> list[tuple[float, float]]:
    """DCS x/z of every round launcher pad painted on the terrain: connected patches of the
    PAD_LAYER that are circles of PAD_RADIUS_M. [] when the map has none (or no surface5)."""
    import numpy as np

    import dcs_surface

    srf = dcs_surface.for_theater(_ret.theater_key(theater))
    if srf is None:
        return []
    out: list[tuple[float, float]] = []
    for i, nd in srf.nodes.items():
        for _n, _cls, layer, boff, bnb, toff, tnb in srf.by_node.get(i, []):
            if str(layer).lower() != PAD_LAYER:
                continue
            P = srf._P(i)
            bi = np.frombuffer(srf.mm, "<u4", count=bnb // 4, offset=srf.H + boff)
            tri = np.frombuffer(srf.mm, "<u4", count=tnb // 4, offset=srf.H + toff).reshape(-1, 3)
            if len(bi) == 0 or len(tri) == 0 or tri.max() >= len(bi) or bi.max() >= len(P):
                continue
            used, idx = np.unique(bi[tri], return_inverse=True)
            xz = np.stack([nd["t"][0] + P[used, 0], nd["t"][1] + P[used, 2]], -1)
            out += circles(xz.astype(float), idx.reshape(-1, 3))
    pads: list[tuple[float, float]] = []
    for p in out:  # the map holds a tile at several levels of detail: one pad each
        if not any(math.hypot(p[0] - q[0], p[1] - q[1]) < 10 for q in pads):
            pads.append(p)
    return pads


def circles(xz, tri) -> list[tuple[float, float]]:
    """Centres of the connected patches of a triangle mesh (points n x 2, triangles m x 3) that
    are filled circles of PAD_RADIUS_M."""
    import numpy as np

    label = np.arange(len(xz))
    while True:  # every point takes the lowest label of its triangles until nothing changes
        low = label[tri].min(1)
        new = label.copy()
        np.minimum.at(new, tri.ravel(), np.repeat(low, 3))
        new = new[new]
        if (new == label).all():
            break
        label = new
    a, b, c = xz[tri[:, 0]], xz[tri[:, 1]], xz[tri[:, 2]]
    area = np.zeros(len(xz))
    np.add.at(area, label[tri[:, 0]],
              0.5 * np.abs((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])))
    out = []
    lo, hi = (math.pi * r * r for r in PAD_RADIUS_M)
    for k in np.nonzero((area > lo * 0.85) & (area < hi))[0]:
        pts = xz[label == k]
        mid = (pts.min(0) + pts.max(0)) / 2
        w, h = np.ptp(pts, axis=0)
        r = float(np.hypot(*(pts - mid).T).max())
        if PAD_RADIUS_M[0] <= r <= PAD_RADIUS_M[1] and 0.85 < w / h < 1.18 and area[k] / (math.pi * r * r) > 0.85:
            out.append((float(mid[0]), float(mid[1])))
    return out


def painted_site(pads: list[tuple[float, float]]) -> dict:
    """One group of painted pads in DCS x/z: {centre, launchers, pads, proper}. Proper: a site for a
    whole battery, MIN_SITE_RINGS+ launcher pads round a middle that is free for the radar."""
    mx, mz = statistics.mean(p[0] for p in pads), statistics.mean(p[1] for p in pads)
    mid = min(pads, key=lambda p: math.hypot(p[0] - mx, p[1] - mz))
    centre, launchers = (mx, mz), list(pads)
    if len(pads) > MIN_SITE_RINGS and math.hypot(mid[0] - mx, mid[1] - mz) <= CENTRE_PAD_M:
        centre = mid
        launchers.remove(mid)
    turn = sorted(math.atan2(p[1] - centre[1], p[0] - centre[0]) for p in launchers)
    gap = max(((b - a) % (2 * math.pi) for a, b in zip(turn, turn[1:] + turn[:1])), default=2 * math.pi)
    free = min(math.hypot(p[0] - centre[0], p[1] - centre[1]) for p in launchers) >= CENTRE_PAD_M
    return {"centre": centre, "launchers": launchers, "pads": pads,
            "proper": len(launchers) >= MIN_SITE_RINGS and free and gap < math.radians(170)}


#: a template launcher this close to the middle of a painted pad stands on it (m), and this
#: share of a site's launchers must, for its drawn layout to be used
TEMPLATE_ON_PAD_M = 5.0
TEMPLATE_SHARE = 0.75


def template_sites(theater: str) -> list[dict]:
    """The SAM sites of the owner's template mission for this map (tools/sam_templates.py), in DCS
    x/y with one spot per drawn unit; [] when the map has none."""
    f = _ret.CONVERTER / "converter" / "data" / "sam_templates" / f"{PYDCS_NAME[_ret.theater_key(theater)]}.json"
    if not f.is_file():
        return []
    return [t for t in json.loads(f.read_text(encoding="utf-8"))["sites"] if t["family"] == "sam"]


def match_template(pads: list[tuple[float, float]], drawn: list[dict]) -> tuple[list[dict], "dict | None"]:
    """(template sites that use this group of painted pads, the one whose launchers stand on them)."""
    here, best = [], None
    for t in drawn:
        far = [min(math.hypot(s["x"] - p[0], s["y"] - p[1]) for p in pads) for s in t["spots"] if s["role"] == "L"]
        if not far or min(far) > PAD_LINK_M:
            continue
        here.append(t)
        share = sum(d <= TEMPLATE_ON_PAD_M for d in far) / len(far)
        # (its radar belongs to the site too: one Dumayr S-75 has it 530 m away in the open)
        radar = min(math.hypot(t["x"] - p[0], t["y"] - p[1]) for p in pads)
        if share >= TEMPLATE_SHARE and radar <= SITE_BUILDING_M and (best is None or share > best[0]):
            best = (share, t)
    return here, best[1] if best else None


def cmd_scan(a) -> None:
    from dcs.mapping import Point

    import dcs_charts

    pads = painted_pads(a.theater)
    groups = [g for g in xz_clusters(pads, PAD_LINK_M) if len(g) >= MIN_SITE_PADS]
    if not groups:
        print(f"no painted launcher pads on {a.theater} ({len(pads)} single pads): ask DCS with "
              f"`sam_emplacements.py lua {a.theater} --miz`, then `import`")
        return
    f = DATA / f"{map_folder(a.theater)}.json"
    old = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    if old.get("sites") and old.get("source") != SCAN_SOURCE and not a.force:
        sys.exit(f"{f} holds {len(old['sites'])} sites from {old.get('source')}: --force replaces them")
    lt = dcs_charts.LiteTerrain(a.theater)

    def ll(p) -> list[float]:
        q = Point(p[0], p[1], lt).latlng()
        return [round(q.lat, 6), round(q.lng, 6)]

    out = []
    drawn, seen = template_sites(a.theater), set()
    for g in groups:
        s = painted_site(g)
        here, best = match_template(g, drawn)
        seen |= {id(t) for t in here}
        if best:  # the owner's own layout on these pads, its radar's place as the middle
            s.update(centre=(best["x"], best["y"]), proper=True)
        la, lo = ll(s["centre"])
        rows = [ll(p) for p in s["pads"]]
        # (three pieces a launcher: what `import` writes for a whole revetment ring)
        out.append({"lat": la, "lon": lo, "centre_pad": s["proper"], "proper": s["proper"], "type": "LAUNCHER_PAD",
                    "count": len(rows), "types": {"LAUNCHER_PAD": len(rows)},
                    "launchers": [ll(p) + [3] for p in s["launchers"]], "other": [], "pads": rows,
                    "parts": [r + ["LAUNCHER_PAD"] for r in rows]})
        if best:
            out[-1].update(template=best["name"], system=best["system"], x=best["x"], y=best["y"], spots=best["spots"])
    painted = len(out)
    for t in drawn:
        if id(t) not in seen:
            la, lo = ll((t["x"], t["y"]))
            spots = [ll((s["x"], s["y"])) + [3] for s in t["spots"] if s["role"] == "L"]
            out.append({"lat": la, "lon": lo, "centre_pad": False, "proper": True, "drawn": True, "type": "TEMPLATE",
                        "count": len(t["spots"]), "types": {}, "launchers": spots, "other": [], "pads": [],
                        "parts": [], "template": t["name"], "system": t["system"]})
    out.sort(key=lambda s: (bool(s.get("drawn")), -len(s["launchers"]), s["lat"]))
    import scenery

    for b in scenery.load(a.theater):  # the shelters round the pads: support vehicles keep off them
        for s in out[:painted]:
            if abs(b["lat"] - s["lat"]) < 0.004 and abs(b["lon"] - s["lon"]) < 0.005:
                s["parts"].append([b["lat"], b["lon"], b["type"]])
    write_sites(a.theater, SCAN_SOURCE, out)
    mine = out[:painted]
    n = sum(s["proper"] for s in mine)
    print(f"{len(pads)} painted pads -> {painted} prepared sites, {n} for a whole SAM battery "
          f"({', '.join(f'{k} pads: {v}' for k, v in sorted(count_by(mine).items(), reverse=True))}); the other "
          f"{painted - n} are part sites (short-range or spare pads)")
    if drawn:
        print(f"template mission: {sum('spots' in s for s in mine)} of them take its drawn layout, "
              f"{len(seen)} of its {len(drawn)} SAM sites use painted pads, the other {len(out) - painted} are kept "
              "as drawn sites")


def count_by(sites_: list[dict]) -> dict[int, int]:
    out: dict[int, int] = {}
    for s in sites_:
        if s["proper"]:
            out[len(s["pads"])] = out.get(len(s["pads"]), 0) + 1
    return out


def xz_clusters(pts: list[tuple[float, float]], link_m: float) -> list[list[tuple[float, float]]]:
    """Single-linkage groups of DCS x/z points."""
    left, out = list(pts), []
    while left:
        group, i = [left.pop()], 0
        while i < len(group):
            near = [q for q in left if math.hypot(q[0] - group[i][0], q[1] - group[i][1]) < link_m]
            for q in near:
                left.remove(q)
            group += near
            i += 1
        out.append(group)
    return out


def cmd_near(a) -> None:
    rows = sorted(((km(a.lat, a.lon, s["lat"], s["lon"]), s) for s in reserved_sites(a.theater)), key=lambda t: t[0])
    if not rows:
        print(f"no prepared sites known on {a.theater}: `sam_emplacements.py scan {a.theater}` (or `lua` / `import`)")
        return
    print(f"DCS's prepared SAM sites within {a.km:g} km (for SAMs only: no FOB, target or armour on them):")
    for d, s in rows:
        if d <= a.km:
            print(f"  {d:5.1f} km  [{s['lat']:.5f}, {s['lon']:.5f}]  {len(s.get('launchers', []))} launcher pads"
                  + ("" if is_proper(s) else "  (part site: short-range systems)"))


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


#: `source` of a file written by `scan`
SCAN_SOURCE = "sam_emplacements.py scan (launcher pads painted on the DCS terrain, surface5)"


def is_proper(s: dict) -> bool:
    if "proper" in s:  # a scanned map says it itself
        return bool(s["proper"])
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
    import layers

    spec_path = a.spec.resolve()
    with open(spec_path, encoding="utf-8", newline="") as fh:  # keep the file's own line endings
        text = fh.read()
    S = layers.read_spec(spec_path)
    if not reserved_sites(S["theater"]):
        sys.exit(f"no prepared sites known on {S['theater']}: run `scan {S['theater']}` (offline), or `lua` in DCS "
                 "and `import`")
    want = tuple(a.types.split(",")) if a.types else SAM_TYPES
    moves = {o["name"]: (s, d) for o, s, d in layers.snap_plan(S, tuple(t for t in want if t != "ewr"), a.max_km)}
    if "ewr" in want:
        # an EWR never takes a SAM site's launcher revetments (Sinai: EWRs moved up to 14 km onto
        # SA-2 rings, leaving the SAMs nowhere to go): only a radar-only emplacement, 5 km at most
        posts = [s for s in load_sites(S["theater"]) if not s.get("launchers")]
        for o in (o for o in S["objs"] if o["type"] == "ewr" and not o["fixed"]):
            best = min(posts, key=lambda s: km(o["lat"], o["lon"], s["lat"], s["lon"]), default=None)
            if best and (d := km(o["lat"], o["lon"], best["lat"], best["lon"])) <= min(a.max_km, 5.0):
                posts.remove(best)
                moves[o["name"]] = (best, d)
    for name, s in layers.site_squatters(S):
        print(f"  {name} stands on the prepared site [{s['lat']:.5f}, {s['lon']:.5f}]: move it, no SAM can use it")
    proper = layers.prepared_sites(S)
    lines = text.splitlines(keepends=True)
    done = 0
    for o in S["objs"]:
        if o["type"] not in want:
            continue
        label = o["name"]
        if label not in moves:
            near = min((km(o["lat"], o["lon"], s["lat"], s["lon"]) for s in proper), default=None)
            print(f"  {label}: " + ("already on a SAM site" if near is not None and near <= layers.SAM_ON_SITE_KM else
                                    "fixed, left alone" if o["fixed"] else
                                    f"no free site of its side within {a.max_km:g} km that keeps the SAM spacing"
                                    + (f" (nearest site {near:.1f} km)" if near is not None else "")))
            continue
        s, d = moves[label]
        rx = re.compile(r"name:\s*[\"']?" + re.escape(label) + r"[\"']?\s*[,}]")
        i = next((i for i, line in enumerate(lines) if rx.search(line) and re.search(r"\bat:\s*\[", line)), None)
        if i is None:
            print(f"  {label}: {d:.1f} km to [{s['lat']:.5f}, {s['lon']:.5f}], but it is not a one-line entry with "
                  "`at: [lat, lon]`: change it by hand")
            continue
        lines[i] = re.sub(r"\bat:\s*\[[^\]]*\]", f"at: [{s['lat']:.5f}, {s['lon']:.5f}]", lines[i], count=1)
        done += 1
        print(f"  {label}: moved {d:.1f} km onto " + (f"the SAM template's {s['system']} site {s['template']}"
              if s.get("drawn") else f"a DCS SAM site ({len(s.get('launchers', []))} launcher pads)"))
    out = spec_path if a.write else spec_path.with_name(spec_path.stem.replace(".spec", "") + ".snapped.spec.yaml")
    with open(out, "w", encoding="utf-8", newline="") as fh:
        fh.write("".join(lines))
    print(f"{done} objectives snapped; wrote {out}" + ("" if a.write else " (copy it over the spec, or use --write)"))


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
    s = sub.add_parser("scan", help="painted launcher pads from the DCS terrain files (offline)")
    s.add_argument("theater")
    s.add_argument("--force", action="store_true", help="replace sites a DCS dump gave")
    s = sub.add_parser("near", help="prepared sites round a point")
    s.add_argument("theater")
    s.add_argument("lat", type=float)
    s.add_argument("lon", type=float)
    s.add_argument("--km", type=float, default=25)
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
