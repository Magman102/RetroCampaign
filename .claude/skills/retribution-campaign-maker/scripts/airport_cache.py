"""Caches every DCS map's airfields (id, name, DCS x/y, lat/lon, parking) to
<skill>/data/airports/<map>.json, so other scripts never wait for a terrain to load.

    python airport_cache.py [THEATER ...]     (default: every map; big maps take minutes)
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
        rows.append({"id": ap.id, "name": ap.name, "x": ap.position.x, "y": ap.position.y,
                     "lat": ll.lat, "lon": ll.lng, "parking": len(ap.parking_slots),
                     "runways": len(ap.runways)})
    DATA.mkdir(parents=True, exist_ok=True)
    cache_path(theater).write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print(f"{theater}: {len(rows)} airfields ({time.time() - t0:.0f} s)", flush=True)


if __name__ == "__main__":
    names = sys.argv[1:] or list(_ret.THEATER_YAML_NAME.values())
    for n in names:
        if cache_path(n).is_file():
            print(f"{n}: cached")
            continue
        build(n)
