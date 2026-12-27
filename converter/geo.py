"""DCS map coordinates to latitude and longitude, without pyproj.

Every DCS terrain is a Transverse Mercator projection on WGS84; pydcs keeps the
parameters per terrain (dcs/terrain/<map>/projection.py, the table below is copied from
pydcs 1.0.0). DCS x is the northing and DCS z (the converter's `y`) the easting.

The series are Krüger's to n^4 (as in Karney 2011 and PROJ's etmerc): millimetre
accuracy across every DCS map. A terrain missing here (a map newer than the table) is
looked up in the installed pydcs instead, which the converter ships with.
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Callable

# terrain name (Retribution's game.theater.terrain.name) ->
#   (central meridian, false easting, false northing, scale factor)
TERRAINS: dict[str, tuple[float, float, float, float]] = {
    "Afghanistan": (63, -300150.0, -3759657.0, 0.9996),
    "Caucasus": (33, -99516.9999999732, -4998114.999999984, 0.9996),
    "Falklands": (-57, 147639.99999997593, 5815417.000000032, 0.9996),
    "GermanyCW": (21, 35427.619999985734, -6061633.128000011, 0.9996),
    "Kola": (21, -62702.00000000087, -7543624.999999979, 0.9996),
    "MarianaIslands": (147, 238417.99999989968, -1491840.000000048, 0.9996),
    "Nevada": (-117, -193996.80999964548, -4410028.063999966, 0.9996),
    "Normandy": (-3, -195526.00000000204, -5484812.999999951, 0.9996),
    "PersianGulf": (57, 75755.99999999645, -2894933.0000000377, 0.9996),
    "Sinai": (33, 169221.9999999585, -3325312.9999999693, 0.9996),
    "Syria": (39, 282801.00000003993, -3879865.9999999935, 0.9996),
    "TheChannel": (3, 99376.00000000288, -5636889.00000001, 0.9996),
}
ALIASES = {"SinaiMap": "Sinai", "Germany": "GermanyCW", "Marianas": "MarianaIslands",
           "SouthAtlantic": "Falklands", "Channel": "TheChannel"}

_A = 6378137.0
_F = 1 / 298.257223563
_N = _F / (2 - _F)
_RECT = _A / (1 + _N) * (1 + _N ** 2 / 4 + _N ** 4 / 64)
_n = _N
_ALPHA = (_n / 2 - 2 * _n ** 2 / 3 + 5 * _n ** 3 / 16 + 41 * _n ** 4 / 180,
          13 * _n ** 2 / 48 - 3 * _n ** 3 / 5 + 557 * _n ** 4 / 1440,
          61 * _n ** 3 / 240 - 103 * _n ** 4 / 140,
          49561 * _n ** 4 / 161280)
_BETA = (_n / 2 - 2 * _n ** 2 / 3 + 37 * _n ** 3 / 96 - _n ** 4 / 360,
         _n ** 2 / 48 + _n ** 3 / 15 - 437 * _n ** 4 / 1440,
         17 * _n ** 3 / 480 - 37 * _n ** 4 / 840,
         4397 * _n ** 4 / 161280)
_DELTA = (2 * _n - 2 * _n ** 2 / 3 - 2 * _n ** 3 + 116 * _n ** 4 / 45,
          7 * _n ** 2 / 3 - 8 * _n ** 3 / 5 - 227 * _n ** 4 / 45,
          56 * _n ** 3 / 15 - 136 * _n ** 4 / 35,
          4279 * _n ** 4 / 630)
_E2N = 2 * math.sqrt(_N) / (1 + _N)


def _params(terrain: str) -> tuple[float, float, float, float] | None:
    return TERRAINS.get(terrain) or TERRAINS.get(ALIASES.get(terrain, ""))


def tm_to_ll(northing: float, easting: float, params: tuple[float, float, float, float]) -> tuple[float, float]:
    """Inverse Transverse Mercator: (lat, lon) in degrees."""
    lon0, fe, fn, k0 = params
    xi = (northing - fn) / (k0 * _RECT)
    eta = (easting - fe) / (k0 * _RECT)
    xi_p, eta_p = xi, eta
    for j, b in enumerate(_BETA, 1):
        xi_p -= b * math.sin(2 * j * xi) * math.cosh(2 * j * eta)
        eta_p -= b * math.cos(2 * j * xi) * math.sinh(2 * j * eta)
    chi = math.asin(math.sin(xi_p) / math.cosh(eta_p))
    lat = chi + sum(d * math.sin(2 * j * chi) for j, d in enumerate(_DELTA, 1))
    lon = math.radians(lon0) + math.atan2(math.sinh(eta_p), math.cos(xi_p))
    return math.degrees(lat), math.degrees(lon)


def ll_to_tm(lat: float, lon: float, params: tuple[float, float, float, float]) -> tuple[float, float]:
    """Forward Transverse Mercator: (northing, easting) in metres (DCS x, z)."""
    lon0, fe, fn, k0 = params
    phi = math.radians(lat)
    dl = math.radians(lon - lon0)
    t = math.sinh(math.atanh(math.sin(phi)) - _E2N * math.atanh(_E2N * math.sin(phi)))
    xi_p = math.atan2(t, math.cos(dl))
    eta_p = math.atanh(math.sin(dl) / math.sqrt(1 + t * t))
    xi, eta = xi_p, eta_p
    for j, a in enumerate(_ALPHA, 1):
        xi += a * math.sin(2 * j * xi_p) * math.cosh(2 * j * eta_p)
        eta += a * math.cos(2 * j * xi_p) * math.sinh(2 * j * eta_p)
    return fn + k0 * _RECT * xi, fe + k0 * _RECT * eta


@lru_cache(maxsize=None)
def converter_for(terrain: str) -> Callable[[float, float], tuple[float, float]]:
    """A function (DCS x, DCS z) -> (lat, lon) for this terrain."""
    params = _params(terrain)
    if params is not None:
        return lambda x, y: tm_to_ll(x, y, params)
    try:  # a map newer than the table: ask pydcs
        import dcs.terrain as terrains
        from dcs.mapping import Point

        for name in dir(terrains):
            cls = getattr(terrains, name)
            if isinstance(cls, type) and name.lower() == terrain.lower():
                t = cls()
                return lambda x, y: tuple(Point(x, y, t).latlng().as_list())  # type: ignore[return-value]
    except Exception:  # noqa: BLE001 - no pydcs here: the error below says what is missing
        pass
    raise KeyError(f"no map projection for terrain {terrain!r}")
