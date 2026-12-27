"""Finds real sites in OpenStreetMap near a point, to place objectives where the real
thing is (or was).

    python osm_lookup.py LAT LON [--km 5] [--what military] [--name "Gori"]
    python osm_lookup.py --place "Enguri bridge"        (geocode a name first, Nominatim)

--what presets (several allowed, comma separated):
  military   landuse=military, military=* (bases, barracks, ranges, bunkers)
  airfield   aeroway=aerodrome/helipad/runway
  air_defence military=*, tower:type=radar, man_made=radar / antenna domes
  bridge     bridge=yes on primary/trunk/motorway/rail
  road       town/village centres on main roads (place=* near highway=trunk/primary)
  power      power=plant/substation, waterway=dam
  port       harbour, industrial=port, landuse=port, man_made=pier
  fuel       man_made=storage_tank, industrial=oil/fuel, amenity=fuel depots
  industry   landuse=industrial, man_made=works
  comms      man_made=mast/tower (communication), tower:type=communication
  gov        government/office=government, townhall
  rail       railway=station/yard
  place      towns and villages
--name REGEX filters on any name tag (name, name:en, name:ru, name:ka ...).

Prints one line per feature: lat lon | kind | name(s) | key tags | distance. Use the
lat/lon of the feature (its centre) in the spec. OSM shows TODAY's map: check dates
against your sources (e.g. a base that moved after the war).

Only the query point and filters are sent (Overpass mirrors, Nominatim).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import _ret  # noqa: E402,F401  (UTF-8 console)

MIRRORS = [
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
UA = "retribution-campaign-maker/1.0 (DCS campaign tool)"

PRESETS = {
    "military": ['nwr{A}["landuse"="military"]', 'nwr{A}["military"]'],
    "airfield": ['nwr{A}["aeroway"~"aerodrome|helipad|heliport|runway"]'],
    "air_defence": ['nwr{A}["military"]', 'nwr{A}["tower:type"="radar"]', 'nwr{A}["man_made"~"radar|antenna"]'],
    "bridge": ['way{A}["bridge"="yes"]["highway"~"motorway|trunk|primary|secondary"]',
               'way{A}["bridge"="yes"]["railway"="rail"]'],
    "road": ['node{A}["place"~"town|village|city|hamlet"]'],
    "power": ['nwr{A}["power"~"plant|substation|generator"]["power"!="generator"]', 'nwr{A}["waterway"="dam"]',
              'nwr{A}["power"="plant"]'],
    "port": ['nwr{A}["harbour"]', 'nwr{A}["landuse"="port"]', 'nwr{A}["industrial"="port"]',
             'nwr{A}["man_made"="pier"]["name"]'],
    "fuel": ['nwr{A}["man_made"="storage_tank"]["name"]', 'nwr{A}["industrial"~"oil|fuel|depot"]',
             'nwr{A}["landuse"="industrial"]["product"~"oil|fuel"]'],
    "industry": ['nwr{A}["landuse"="industrial"]["name"]', 'nwr{A}["man_made"="works"]'],
    "comms": ['nwr{A}["man_made"~"mast|tower"]["tower:type"~"communication|television"]',
              'nwr{A}["tower:type"="communication"]'],
    "gov": ['nwr{A}["office"="government"]', 'nwr{A}["amenity"="townhall"]', 'nwr{A}["government"]'],
    "rail": ['nwr{A}["railway"~"station|yard"]'],
    "place": ['node{A}["place"~"city|town|village"]'],
}
KEY_TAGS = ("military", "landuse", "aeroway", "power", "plant:source", "waterway", "bridge", "highway", "railway",
            "man_made", "tower:type", "industrial", "harbour", "office", "place", "operator", "ref", "military_service")


def overpass(query: str) -> dict:
    last = None
    for attempt in range(3):
        for url in MIRRORS:
            try:
                req = urllib.request.Request(url, data=urllib.parse.urlencode({"data": query}).encode(),
                                             headers={"User-Agent": UA, "Accept": "application/json"})
                with urllib.request.urlopen(req, timeout=60) as r:
                    text = r.read().decode("utf-8", "replace")
                if text.lstrip().startswith("{"):
                    return json.loads(text)
                last = text[:120]
            except Exception as ex:  # noqa: BLE001 - try the next mirror
                last = ex
        time.sleep(3 * (attempt + 1))
    raise SystemExit(f"Overpass unavailable: {last}")


def geocode(place: str) -> tuple[float, float, str]:
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"q": place, "format": "json", "limit": 5})
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        res = json.load(r)
    if not res:
        raise SystemExit(f"Nominatim found nothing for '{place}'")
    for i, x in enumerate(res):
        print(f"  geocode {i}: {float(x['lat']):.5f} {float(x['lon']):.5f} | {x.get('type')} | {x['display_name'][:110]}")
    return float(res[0]["lat"]), float(res[0]["lon"]), res[0]["display_name"]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("lat", type=float, nargs="?")
    p.add_argument("lon", type=float, nargs="?")
    p.add_argument("--place", help="geocode this name and search around it")
    p.add_argument("--km", type=float, default=5)
    p.add_argument("--what", default="military")
    p.add_argument("--name", default="", help="regex on names")
    p.add_argument("--limit", type=int, default=40)
    a = p.parse_args()
    if a.place:
        a.lat, a.lon, _ = geocode(a.place)
    if a.lat is None:
        p.error("give LAT LON or --place")
    around = f"(around:{int(a.km * 1000)},{a.lat},{a.lon})"
    parts = []
    for w in a.what.split(","):
        w = w.strip()
        if w not in PRESETS:
            sys.exit(f"unknown --what '{w}'. Known: {', '.join(PRESETS)}")
        parts += [q.replace("{A}", around) + ";" for q in PRESETS[w]]
    data = overpass(f"[out:json][timeout:50];({''.join(parts)});out center tags;")
    rx = re.compile(a.name, re.I) if a.name else None
    rows = []
    seen = set()
    for e in data.get("elements", []):
        c = e.get("center") or {"lat": e.get("lat"), "lon": e.get("lon")}
        if c.get("lat") is None:
            continue
        tags = e.get("tags", {})
        names = [v for k, v in tags.items() if k == "name" or k.startswith(("name:", "old_name", "alt_name", "official_name"))]
        if rx and not any(rx.search(n) for n in names):
            continue
        key = (round(c["lat"], 4), round(c["lon"], 4))
        if key in seen:
            continue
        seen.add(key)
        d = math.hypot((c["lat"] - a.lat) * 110.6, (c["lon"] - a.lon) * 111.3 * math.cos(math.radians(a.lat)))
        kt = ", ".join(f"{k}={tags[k]}" for k in KEY_TAGS if k in tags)
        nm = " / ".join(n for n in dict.fromkeys([tags.get("name:en", ""), tags.get("name", "")] + names[:2]) if n)
        rows.append((d, f"{c['lat']:.5f} {c['lon']:.5f} | {e['type'][0]}{e['id']} | {nm or '(no name)'} | {kt} | {d:.1f} km"))
    rows.sort()
    for _, line in rows[: a.limit]:
        print(line)
    print(f"({len(rows)} features within {a.km} km of {a.lat:.4f}, {a.lon:.4f})")


if __name__ == "__main__":
    main()
