"""Runway length and surface of every airfield of a map, and the rule for which aircraft can
use it. pydcs and Retribution know runway headings but not length or surface, so:

  python runways.py osm THEATER [--names "A,B"] [--spec SPEC]
      OpenStreetMap runways (aeroway=runway, also disused:/abandoned: ones, since many Cold War
      bases are closed today) within 3 km of each airfield: longest length (from the geometry,
      or the length tag) and surface. Cached in <skill>/data/runways/<Map>.json.
  python runways.py ourairports THEATER [--names "A,B"] [--spec SPEC] [--refresh]
      OurAirports (ourairports.com, public domain): the airport within 2 km of each airfield
      (closed ones too) and its longest runway as published (length, width, surface, closed
      flag). No Overpass, no DCS: works on the cloud. Wins over OSM's drawn length, loses to
      DCS and manual values. Its two CSVs (~17 MB) are cached for 30 days in
      campaigns/_tiles/ourairports.
  python runways.py lua THEATER    then, after running it in DCS:   python runways.py import THEATER [LOG]
      DCS's own runways (Airbase:getRunways(): length and width as the map has them). DCS wins
      over OSM for length when both exist.
  python runways.py show THEATER [--names ...] [--min-m 2000]
      the table: field, length, surface, source, DCS runway class (runway_45m ... from the map's
      AirfieldsTaxiways file), and what it can take.
  python runways.py set THEATER "Field" --length 2500 --surface concrete [--note "..."]
      a manual value (from a source you read), which wins over everything
      (manual > DCS > OurAirports > OSM).

min_runway(aircraft) and check(field, aircraft) are used by build_campaign.py and
validate_campaign.py. Rough minimums on a hard surface (SKILL.md "Runways"):
  heavies (bombers, tankers, AWACS, big transports)        2,400 m
  fast jets (MiG-29, Su-27, F-4, F-15, F-16, Tornado ...)  2,000 m
  MiG-21, Su-17/22, Su-25, A-10, F-5, A-4, Mirage F1 ...   1,500 m
  trainers, light aircraft, C-130, An-26                   1,000 m
  Harrier, Viggen (STOL)                                     800 m
  helicopters                                              any (grass is fine)
"""

from __future__ import annotations

import argparse
import json
import os
import math
import re
import sys
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402
import airport_cache  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data" / "runways"
DCS_TERRAINS = Path(os.environ.get("DCS_PATH", r"D:\DCS World")) / "Mods" / "terrains"
PAVED = {"asphalt", "concrete", "paved", "concrete:plates", "concrete:lanes", "paving_stones", "bitumen", "metal",
         "tarmac", "sett", "asphalt;concrete", "concrete;asphalt"}

#: (regex on the Retribution aircraft name, minimum hard runway in metres); first match wins.
MIN_RUNWAY: list[tuple[str, int]] = [
    (r"\bMi-|\bKa-|\bUH-|\bAH-|\bCH-|\bOH-|SA ?342|Gazelle|\bSH-|\bMH-|Lynx|Sea King|Puma|Hind|Hip|Hokum|Apache|"
     r"Cobra|Huey|Chinook|Kiowa|Black ?Hawk|Seahawk|\bHelo|Bo[- ]?105", 0),
    (r"Harrier|AV-8|AJS[- ]?37|Viggen|Yak-38", 800),
    (r"L-39|C-101|MB-339|Yak-52|Hawk T|Alpha ?Jet|TF-51|P-51|P-47|Spitfire|Bf[- ]?109|Fw[- ]?190|Mosquito|I-16|"
     r"OV-10|C-130|Hercules|An-26|An-30|Christen|Super Tucano|A-29|T-45|T-6|PC-|Yak-130|MiG-15|F-86|Sabre|"
     r"Ju[- ]?88|A-20|B-17|B-25|Mi-?G-?19", 1000),
    (r"B-52|B-1|Tu-22|Tu-95|Tu-142|Tu-160|Tu-16|KC-135|KC-10|KC-46|E-3|E-2|A-50|IL-78|IL-76|Il-76|Il-78|C-17|C-5|"
     r"An-124|An-22|S-3B Tanker|E-8|RC-135|Boeing|Airbus|KJ-2000|H-6", 2400),
    (r"MiG-21|Su-17|Su-22|Su-25|A-10|F-5|A-4|Mirage F1|Mirage-F1|F1[A-Z]|J-7|Q-5|Jaguar|A-7|F-104|Hunter|"
     r"MiG-17|SK-60|Saab 105|G-91|Fiat|Super Etendard|Etendard|AMX|MB-326|Draken|J 35", 1500),
]
FAST_JET_M = 2000  # every other fixed-wing aircraft


def map_folder(theater: str) -> str:
    from overlay import TERRAIN_FOLDER

    return TERRAIN_FOLDER[_ret.theater_key(theater)]


def data_file(theater: str) -> Path:
    return DATA / f"{map_folder(theater)}.json"


def load(theater: str) -> dict[str, dict[str, Any]]:
    f = data_file(theater)
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}


def save(theater: str, data: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    data_file(theater).write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")


def min_runway(aircraft: str) -> int:
    for rx, m in MIN_RUNWAY:
        if re.search(rx, aircraft, re.I):
            return m
    return FAST_JET_M


def dcs_class(theater: str, field: str) -> str:
    """runway_45m etc. from the map's AirfieldsTaxiways/<field>.rn5 (the runway width class)."""
    folder = DCS_TERRAINS / map_folder(theater) / "AirfieldsTaxiways"
    f = folder / f"{field}.rn5"
    if not f.is_file():  # DCS file names differ from pydcs names now and then ("Lotnisko Makowice")
        alt = [g for g in folder.glob("*.rn5") if field.lower() in g.stem.lower()] if folder.is_dir() else []
        if len(alt) != 1:
            return ""
        f = alt[0]
    names = set(re.findall(rb"runway_(\d+)m(?![a-z_])", f.read_bytes()[:6000]))
    return ",".join(f"runway_{n.decode()}m" for n in sorted(names, key=int))


def info(theater: str, field: str, data: Optional[dict] = None) -> dict[str, Any]:
    """Best known {length_m, surface, paved, source} of a field (manual > DCS > OurAirports >
    OSM)."""
    d = (data if data is not None else load(theater)).get(field, {})
    out: dict[str, Any] = {"length_m": None, "surface": None, "paved": None, "source": "", "note": ""}
    for src in ("osm", "ourairports", "dcs", "manual"):
        e = d.get(src)
        if not e:
            continue
        if e.get("length_m"):
            out["length_m"] = int(e["length_m"])
            out["source"] = src
        if e.get("surface"):
            out["surface"] = e["surface"]
        if e.get("note"):
            out["note"] = e["note"]
    if out["surface"]:
        out["paved"] = out["surface"].lower() in PAVED
    out["dcs_class"] = dcs_class(theater, field)
    if out["paved"] is None and out["dcs_class"]:
        # DCS draws its paved runways with runway_NNm pieces; a field with none is grass.
        out["paved"] = True
        out["surface"] = out["surface"] or "paved (DCS runway mesh)"
    return out


def check(theater: str, field: str, aircraft: str, data: Optional[dict] = None) -> tuple[str, str]:
    """('ok'|'fail'|'unknown', text) for one aircraft type at one field."""
    need = min_runway(aircraft)
    if need == 0:
        return "ok", "helicopter"
    r = info(theater, field, data)
    if r["paved"] is False:
        return "fail", f"{field} runway is {r['surface']} (not paved); {aircraft} needs a hard runway"
    if r["length_m"] is None:
        return "unknown", f"{field}: runway length unknown (runways.py osm/lua/set); {aircraft} needs {need} m"
    if r["length_m"] < need:
        return "fail", f"{field} runway {r['length_m']} m < {need} m needed by {aircraft}"
    return "ok", f"{r['length_m']} m {r['surface'] or ''}".strip()


# ------------------------------------------------------------------- OSM
def _len_m(geom: list[dict]) -> float:
    """Longest distance between two vertices: a runway drawn as a line or as an area
    (whose perimeter would double it)."""
    best = 0.0
    for i, a in enumerate(geom):
        for b in geom[i + 1:]:
            best = max(best, math.hypot((a["lat"] - b["lat"]) * 110574,
                                        (a["lon"] - b["lon"]) * 111320 * math.cos(math.radians(a["lat"]))))
    return best


def cmd_osm(a) -> None:
    from osm_lookup import overpass

    aps = airport_cache.load(a.theater)
    names = set(a.names.split(",")) if a.names else None
    if a.spec:
        import yaml

        spec = yaml.safe_load(Path(a.spec).read_text(encoding="utf-8"))
        names = (names or set()) | {str(x["airport"]) for x in spec.get("airfields", [])}
    aps = [p for p in aps if (names is None or p["name"] in names) and p.get("runways", 1) > 0]
    data = load(a.theater)
    for i in range(0, len(aps), 8):
        chunk = aps[i:i + 8]
        parts = []
        for p in chunk:
            for k in ("aeroway", "disused:aeroway", "abandoned:aeroway", "was:aeroway"):
                parts.append(f'way["{k}"="runway"](around:3000,{p["lat"]:.5f},{p["lon"]:.5f});')
        try:
            res = overpass(f"[out:json][timeout:60];({''.join(parts)});out tags geom;")
        except Exception as e:  # noqa: BLE001
            print(f"  Overpass failed for {[p['name'] for p in chunk]}: {e}")
            continue
        ways = res.get("elements", [])
        for p in chunk:
            best = None
            for w in ways:
                g = w.get("geometry") or []
                if not g:
                    continue
                mid = g[len(g) // 2]
                dist = math.hypot((mid["lat"] - p["lat"]) * 110.6,
                                  (mid["lon"] - p["lon"]) * 111.3 * math.cos(math.radians(p["lat"])))
                if dist > 3.5:
                    continue
                t = w.get("tags", {})
                length = _len_m(g)
                try:
                    length = max(length, float(re.sub(r"[^\d.]", "", t.get("length", "")) or 0))
                except ValueError:
                    pass
                if best is None or length > best["length_m"]:
                    best = {"length_m": round(length), "surface": t.get("surface", ""),
                            "ref": t.get("ref", ""), "status": next((k.split(":")[0] for k in t if k.endswith(
                                ":aeroway")), "active"), "osm_way": w.get("id")}
            if best:
                data.setdefault(p["name"], {})["osm"] = best
            print(f"  {p['name']:28} " + (f"{best['length_m']:5} m {best['surface'] or '?':10} {best['status']}"
                                          if best else "no OSM runway within 3 km"))
    save(a.theater, data)
    print(f"wrote {data_file(a.theater)}")


# ------------------------------------------------------------------- OurAirports
OURAIRPORTS = "https://raw.githubusercontent.com/davidmegginson/ourairports-data/main/{file}"
FT = 0.3048
#: the OurAirports airport point or a runway end this close to the DCS airfield (further, and
#: WWII fields pick up today's farm strips 2-4 km away)
MATCH_KM = 2.0


def ourairports_dir() -> Path:
    """campaigns/_tiles/ourairports of the converter (gitignored), or OURAIRPORTS_DIR."""
    if os.environ.get("OURAIRPORTS_DIR"):
        return Path(os.environ["OURAIRPORTS_DIR"])
    conv = _ret.CONVERTER
    repo = Path(__file__).resolve().parents[4]  # <repo>/.claude/skills/<skill>/scripts
    if not (conv.is_absolute() and conv.is_dir()) and (repo / "converter").is_dir():
        conv = repo  # a repo clone with no Retribution checkout (the cloud)
    return conv / "campaigns" / "_tiles" / "ourairports"


def ourairports_rows(name: str, refresh: bool = False) -> list[dict[str, str]]:
    """Rows of airports.csv or runways.csv, downloaded when missing, older than 30 days or
    refresh."""
    import csv
    import time
    import urllib.request

    d = ourairports_dir()
    f = d / name
    if refresh or not f.is_file() or time.time() - f.stat().st_mtime > 30 * 86400:
        d.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".part")
        print(f"  downloading OurAirports {name} ...", flush=True)
        with urllib.request.urlopen(OURAIRPORTS.format(file=name), timeout=120) as r:
            tmp.write_bytes(r.read())
        tmp.replace(f)
    with open(f, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def oa_surface(raw: str) -> str:
    """OurAirports' free-text surface (ASP, CONC, ASPH-G, TURF, GRS, GVL, PEM...) as an OSM-style
    word that PAVED knows ('' when unknown)."""
    s = raw.upper()
    asph = bool(re.search(r"ASP|BIT|TAR|BLACKTOP", s))
    conc = bool(re.search(r"CON|PEM", s))
    if asph and conc:
        return "asphalt;concrete"
    for rx, word in ((r"ASP|BIT|TAR|BLACKTOP", "asphalt"), (r"CON|PEM", "concrete"), (r"PAVED|^PAV", "paved"),
                     (r"^MET|MATS|PSP", "metal"), (r"TURF|GRS|GRASS|SOD", "grass"),
                     (r"GVL|GRVL|GRAVEL|^GRV", "gravel"), (r"^GRE|DIRT|EARTH|CLAY|SAND|SOIL|LATERITE", "dirt"),
                     (r"WAT", "water"), (r"SNOW|ICE", "snow")):
        if re.search(rx, s):
            return word
    return ""


def _km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    return math.hypot((lat1 - lat2) * 110.574, (lon1 - lon2) * 111.320 * math.cos(math.radians(lat1)))


def _f(v: str) -> Optional[float]:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def cmd_ourairports(a) -> None:
    aps = airport_cache.load(a.theater)
    names = set(a.names.split(",")) if a.names else None
    if a.spec:
        import yaml

        spec = yaml.safe_load(Path(a.spec).read_text(encoding="utf-8"))
        names = (names or set()) | {str(x["airport"]) for x in spec.get("airfields", [])}
    aps = [p for p in aps if (names is None or p["name"] in names) and p.get("runways", 1) > 0]
    if not aps:
        sys.exit("no airfields to look up")
    lat0, lat1 = min(p["lat"] for p in aps) - 0.1, max(p["lat"] for p in aps) + 0.1
    lon0, lon1 = min(p["lon"] for p in aps) - 0.1, max(p["lon"] for p in aps) + 0.1
    airports = {}
    for r in ourairports_rows("airports.csv", a.refresh):
        la, lo = _f(r["latitude_deg"]), _f(r["longitude_deg"])
        if la is not None and lo is not None and lat0 <= la <= lat1 and lon0 <= lo <= lon1 and \
                r["type"] not in ("heliport", "seaplane_base", "balloonport"):
            airports[r["id"]] = {"ident": r["ident"], "name": r["name"], "type": r["type"], "lat": la, "lon": lo,
                                 "runways": []}
    for r in ourairports_rows("runways.csv", a.refresh):
        ap = airports.get(r["airport_ref"])
        if ap is None:
            continue
        ends = [(_f(r[k + "_latitude_deg"]), _f(r[k + "_longitude_deg"])) for k in ("le", "he")]
        ap["runways"].append({"length_ft": _f(r["length_ft"]), "width_ft": _f(r["width_ft"]),
                              "surface_raw": r["surface"], "closed": r["closed"] == "1",
                              "ref": "/".join(x for x in (r["le_ident"], r["he_ident"]) if x),
                              "ends": [e for e in ends if None not in e]})
    data = load(a.theater)
    for p in aps:
        best = None
        for ap in airports.values():
            # the airport point, or any runway end, near the DCS airfield
            d = min([_km(p["lat"], p["lon"], ap["lat"], ap["lon"])] +
                    [_km(p["lat"], p["lon"], la, lo) for rw in ap["runways"] for la, lo in rw["ends"]])
            rws = [rw for rw in ap["runways"] if rw["length_ft"]]
            if d <= MATCH_KM and rws and (best is None or d < best[0]):
                best = (d, ap, rws)
        if best is None:
            data.get(p["name"], {}).pop("ourairports", None)
            print(f"  {p['name']:28} no OurAirports airport with a runway length within {MATCH_KM:g} km")
            continue
        d, ap, rws = best
        open_rws = [rw for rw in rws if not rw["closed"]]
        rw = max(open_rws or rws, key=lambda x: x["length_ft"])
        e = {"length_m": round(rw["length_ft"] * FT), "surface": oa_surface(rw["surface_raw"]),
             "surface_raw": rw["surface_raw"], "ref": rw["ref"], "ident": ap["ident"], "airport": ap["name"],
             "airport_type": ap["type"], "closed": rw["closed"] or ap["type"] == "closed_airport",
             "match_km": round(d, 1)}
        if rw["width_ft"]:
            e["width_m"] = round(rw["width_ft"] * FT)
        data.setdefault(p["name"], {})["ourairports"] = e
        print(f"  {p['name']:28} {e['length_m']:5} m {e['surface'] or '?':10} {e['ident']:8} {ap['name'][:34]:34} "
              f"{'CLOSED ' if e['closed'] else ''}({d:.1f} km)")
    save(a.theater, data)
    print(f"wrote {data_file(a.theater)} (OurAirports data: public domain, ourairports.com)")


# ------------------------------------------------------------------- DCS
LUA = r"""-- Runway dump for __MAP__ (retribution-campaign-maker runways.py). env.info only.
for _, ab in ipairs(world.getAirbases()) do
  local ok, rws = pcall(function() return ab:getRunways() end)
  if ok and rws then
    for _, r in ipairs(rws) do
      env.info(string.format("RWYDUMP %s|%s|%.0f|%.0f|%.1f", ab:getName(), tostring(r.Name), r.length or 0,
        r.width or 0, math.deg(r.course or 0)))
    end
  end
end
env.info("RWYDUMP_DONE")
trigger.action.outText("Runway dump done (see dcs.log)", 20)
"""


def cmd_lua(a) -> None:
    out = Path(a.out) if a.out else DATA / f"dump_runways_{map_folder(a.theater)}.lua"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(LUA.replace("__MAP__", map_folder(a.theater)), encoding="utf-8")
    print(f"Wrote {out}. Mission editor: new mission on {a.theater}, MISSION START -> DO SCRIPT FILE -> this file; "
          f"start it (a few seconds), then `runways.py import {a.theater}`.")


def cmd_import(a) -> None:
    log = Path(a.log) if a.log else Path.home() / "Saved Games" / "DCS" / "Logs" / "dcs.log"
    rows = re.findall(r"RWYDUMP ([^|\n]+)\|([^|\n]*)\|(\d+)\|(\d+)\|", log.read_text(encoding="utf-8", errors="replace"))
    if not rows:
        sys.exit(f"no RWYDUMP lines in {log}")
    data = load(a.theater)
    for name, rw, length, width in rows:
        e = data.setdefault(name, {}).setdefault("dcs", {"length_m": 0})
        if int(length) > e.get("length_m", 0):
            data[name]["dcs"] = {"length_m": int(length), "width_m": int(width), "runway": rw}
    save(a.theater, data)
    print(f"{len(rows)} runways from DCS -> {data_file(a.theater)}")


def cmd_set(a) -> None:
    data = load(a.theater)
    e = {"length_m": a.length, "surface": a.surface}
    if a.note:
        e["note"] = a.note
    data.setdefault(a.field, {})["manual"] = e
    save(a.theater, data)
    print(a.field, info(a.theater, a.field, data))


def cmd_show(a) -> None:
    data = load(a.theater)
    aps = airport_cache.load(a.theater)
    names = a.names.split(",") if a.names else [p["name"] for p in aps if p.get("runways", 1) > 0]
    for n in names:
        r = info(a.theater, n, data)
        L = r["length_m"]
        can = ("helicopters only" if r["paved"] is False else
               "?" if L is None else
               "heavies" if L >= 2400 else "fast jets" if L >= 2000 else "MiG-21/Su-25/A-10 class" if L >= 1500 else
               "trainers/light" if L >= 1000 else "STOL/helicopters")
        if a.min_m and (L or 0) < a.min_m:
            continue
        print(f"  {n:28} {str(L or '?'):>6} m  {r['surface'] or '?':24} {r['source'] or '-':6} "
              f"{r['dcs_class'] or 'no DCS runway mesh':22} -> {can}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("osm")
    s.add_argument("theater")
    s.add_argument("--names")
    s.add_argument("--spec")
    s = sub.add_parser("ourairports")
    s.add_argument("theater")
    s.add_argument("--names")
    s.add_argument("--spec")
    s.add_argument("--refresh", action="store_true", help="download the OurAirports CSVs again")
    s = sub.add_parser("lua")
    s.add_argument("theater")
    s.add_argument("--out")
    s = sub.add_parser("import")
    s.add_argument("theater")
    s.add_argument("log", nargs="?")
    s = sub.add_parser("set")
    s.add_argument("theater")
    s.add_argument("field")
    s.add_argument("--length", type=int, required=True)
    s.add_argument("--surface", required=True)
    s.add_argument("--note")
    s = sub.add_parser("show")
    s.add_argument("theater")
    s.add_argument("--names")
    s.add_argument("--min-m", type=int, default=0)
    a = p.parse_args()
    {"osm": cmd_osm, "ourairports": cmd_ourairports, "lua": cmd_lua, "import": cmd_import, "set": cmd_set, "show": cmd_show}[a.cmd](a)


if __name__ == "__main__":
    main()
