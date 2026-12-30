"""Caches every DCS map's airfields (id, name, DCS x/y, lat/lon, parking) to
<skill>/data/airports/<map>.json, so other scripts never wait for a terrain to load.
Heliports (every stand is for helicopters only: Germany's "H FRG 04", Syria's "HC01") also
get `heliport: true` and `pads`, the DCS x/y and stand name of each of DCS's own pads
(ingame.py bases FOBs on them).

    python airport_cache.py [--refresh] [THEATER ...]   (default: every map; big maps take minutes)
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data" / "airports"


def cache_path(theater: str) -> Path:
    return DATA / f"{_ret.THEATERS[_ret.theater_key(theater)]}.json"


def load(theater: str) -> list[dict]:
    """Cached airfields of a map, building the cache on first use."""
    path = cache_path(theater)
    if not path.is_file():
        build(theater)
    return json.loads(path.read_text(encoding="utf-8"))


def build(theater: str) -> None:
    t0 = time.time()
    terrain = _ret.load_terrain(theater)
    rows = []
    for ap in terrain.airport_list():
        ll = ap.position.latlng()
        row = {"id": ap.id, "name": ap.name, "x": ap.position.x, "y": ap.position.y,
               "lat": ll.lat, "lon": ll.lng, "parking": len(ap.parking_slots),
               "runways": len(ap.runways)}
        slots = ap.parking_slots
        if slots and all(s.helicopter and not s.airplanes for s in slots):
            row["heliport"] = True
            row["pads"] = [[round(s.position.x, 2), round(s.position.y, 2), str(s.slot_name)]
                           for s in sorted(slots, key=lambda s: str(s.slot_name))]
        rows.append(row)
    DATA.mkdir(parents=True, exist_ok=True)
    cache_path(theater).write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print(f"{theater}: {len(rows)} airfields ({time.time() - t0:.0f} s)", flush=True)


if __name__ == "__main__":
    args = sys.argv[1:]
    refresh = "--refresh" in args
    names = [a for a in args if a != "--refresh"] or list(_ret.THEATER_YAML_NAME.values())
    for n in names:
        if cache_path(n).is_file() and not refresh:
            print(f"{n}: cached")
            continue
        build(n)
