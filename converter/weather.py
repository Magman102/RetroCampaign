"""Weather choices for the server mission, and the METAR line of its briefing.

The presets are the owner's 414th Training Redux weathers (its WeatherBuilder
presets, plus the base mission's own as "Default"), in `converter/data/weather/`.
Each is the Mission Editor's weather table with a start time of day. A preset is
written into the mission as it is (no wind halving); its time of day replaces the
campaign's, the campaign's date stays.

"campaign" keeps Retribution's own weather for the start date, with every wind layer
halved and no ground turbulence (the owner's rule before the presets).

Not tested in DCS: the tables are the editor's own, written back the same way.
"""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any, Optional

PRESET_DIR = Path(__file__).resolve().parent / "data" / "weather"

#: Choice -> label, in the order the 414th mission's Weather/Restart menu shows them.
CHOICES: dict[str, str] = {
    "campaign": "Campaign (Retribution's weather for the start date)",
    "Default": "414 Default (13:00, light scattered)",
    "Night": "Night (21:00, clear)",
    "NightRain": "Night Rain (21:00, overcast and rain, automatic fog)",
    "LightRain": "Light Rain (15:15, light rain, automatic fog)",
    "RainWind": "Rain/Wind (16:00, overcast and rain, gusty)",
    "FogTurb": "Fog/Turbulence (16:00, fog, strong turbulence)",
    "Dusk": "Dusk (19:20, high scattered)",
    "Dust": "Dust Storm (12:30, dust, strong wind)",
    "HighWind": "High Wind/Crosswind (10:00, 23 kt on the ground)",
}

MPS_TO_KT = 1.943844
M_TO_FT = 3.28084
MMHG_TO_HPA = 1.333224


def choice_names() -> list[str]:
    return list(CHOICES)


def resolve(name: Optional[str]) -> str:
    """A choice by name, case and punctuation ignored ("night rain" -> "NightRain")."""
    if not name:
        return "campaign"
    key = "".join(c for c in name.lower() if c.isalnum())
    for choice in CHOICES:
        if choice.lower() == key:
            return choice
    raise ValueError(f"unknown weather {name!r}; choose one of: {', '.join(CHOICES)}")


def _plain(value: Any) -> Any:
    """A lupa table as dicts (integer keys stay integers)."""
    if hasattr(value, "items"):
        return {k: _plain(v) for k, v in value.items()}
    return value


def load_preset(name: str) -> tuple[dict[str, Any], int]:
    """(the weather table, start time in seconds after midnight) of a preset."""
    from lupa import lua51

    path = PRESET_DIR / f"{name}.lua"
    if not path.is_file():
        raise FileNotFoundError(f"weather preset not found: {path}")
    lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    lua.execute(path.read_text(encoding="utf-8"))
    g = lua.globals()
    weather = _plain(g.weather)
    # Cyclones are only used by dynamic weather (type_weather 2) and their centres are
    # Caucasus map coordinates; every preset is static (type_weather 0).
    weather.pop("cyclones", None)
    weather["type_weather"] = 0
    return weather, int(g.start_time)


def apply_preset(mission: Any, name: str) -> dict[str, Any]:
    """Writes preset `name` into a pydcs Mission: its weather table as is, its time of
    day on the mission's date. Returns the table (for the METAR)."""
    weather, seconds = load_preset(name)
    # pydcs's Weather.load_from_dict misreads some keys (it looks for "visiblity" and
    # drops fog2), so the editor's own table is what the mission saves.
    mission.weather.dict = lambda: dict(weather)
    start = mission.start_time
    mission.start_time = start.replace(
        hour=seconds // 3600, minute=seconds % 3600 // 60, second=seconds % 60, microsecond=0
    )
    return weather


def table_of(mission: Any) -> dict[str, Any]:
    """The weather table the mission will save (preset or pydcs's)."""
    return mission.weather.dict()


# ---- METAR ------------------------------------------------------------------


def _cover(preset: Optional[str], density: int) -> str:
    """METAR cover of a DCS cloud preset (by its editor name) or legacy density 0-10."""
    if preset:
        from dcs.cloud_presets import CLOUD_PRESETS

        cloud = CLOUD_PRESETS.get(preset)
        ui = cloud.value.ui_name if cloud is not None else preset
        ui = ui.lower()
        if "light scattered" in ui:
            return "FEW"
        if "scattered" in ui:
            return "SCT"
        if "broken" in ui or "light rain" in ui:
            return "BKN"
        if "overcast" in ui:
            return "OVC"
        return "SCT"
    if density <= 0:
        return ""
    if density <= 2:
        return "FEW"
    if density <= 5:
        return "SCT"
    if density <= 8:
        return "BKN"
    return "OVC"


def _precipitation(weather: dict[str, Any]) -> str:
    clouds = weather.get("clouds") or {}
    preset = str(clouds.get("preset") or "")
    if preset in ("RainyPreset1", "RainyPreset2", "RainyPreset3"):  # "Overcast And Rain"
        return "RA"
    if preset.startswith("RainyPreset") or preset.startswith("NEWRAINPRESET"):
        return "-RA"
    rain = clouds.get("iprecptns", 0)
    if rain == 2:
        return "TSRA"
    if rain == 1:
        return "RA"
    return ""


def _visibility(weather: dict[str, Any]) -> tuple[int, list[str]]:
    """(metres, phenomena) at the ground."""
    metres = int((weather.get("visibility") or {}).get("distance", 80000))
    phenomena: list[str] = []
    fog2 = weather.get("fog2") or {}
    manual = fog2.get("manual") or {}
    if fog2.get("mode") == 4 and manual:  # 4: manual fog; 2 is DCS's automatic fog
        first = manual[min(manual)]
        fog_vis = int(first.get("visibility", metres))
        if fog_vis < metres:
            metres = fog_vis
            phenomena.append("FG" if fog_vis < 1000 else "BR")
    elif weather.get("enable_fog"):
        fog_vis = int((weather.get("fog") or {}).get("visibility", metres) or metres)
        if fog_vis < metres:
            metres = fog_vis
            phenomena.append("FG" if fog_vis < 1000 else "BR")
    if weather.get("enable_dust"):
        dust = int(weather.get("dust_density", 0) or 0)
        if dust and dust < metres:
            metres = dust
        phenomena.append("DU")
    rain = _precipitation(weather)
    if rain:
        metres = min(metres, 5000 if rain.startswith("-") else 3000)
        phenomena.insert(0, rain)
    return metres, phenomena


def metar(weather: dict[str, Any], station: str, when: datetime.datetime,
          utc_offset: Optional[datetime.timedelta] = None) -> str:
    """A METAR-style line for `weather` (a mission weather table) at `station`.

    DCS stores the direction a wind blows towards; a METAR gives where it comes from.
    The time is converted to Zulu with the theatre's offset when it is known.
    """
    zulu = when - utc_offset if utc_offset is not None else when
    stamp = f"{zulu.day:02d}{zulu.hour:02d}{zulu.minute:02d}Z" if utc_offset is not None else (
        f"{when.day:02d}{when.hour:02d}{when.minute:02d}L")
    ground = (weather.get("wind") or {}).get("atGround") or {}
    speed = round(float(ground.get("speed", 0)) * MPS_TO_KT)
    if speed < 1:
        wind = "00000KT"
    else:
        frm = (int(round(float(ground.get("dir", 0)))) + 180) % 360
        frm = frm or 360
        # No gust group: DCS's ground turbulence has no documented unit to turn into knots.
        wind = f"{frm:03d}{speed:02d}KT"
    metres, phenomena = _visibility(weather)
    vis = "9999" if metres >= 10000 else f"{max(0, metres // 100 * 100):04d}"
    clouds = weather.get("clouds") or {}
    cover = _cover(clouds.get("preset"), int(clouds.get("density", 0) or 0))
    if cover:
        base_ft = int(float(clouds.get("base", 0)) * M_TO_FT / 100)
        sky = f"{cover}{base_ft:03d}"
    else:
        sky = "SKC" if metres >= 10000 and not phenomena else "NSC"
    temp = round(float((weather.get("season") or {}).get("temperature", 15)))
    # Dew point: a rough spread, smaller in rain and fog.
    spread = 1 if any(p in ("FG", "BR", "RA", "-RA", "TSRA") for p in phenomena) else 8
    dew = temp - spread

    def t(value: int) -> str:
        return f"M{abs(value):02d}" if value < 0 else f"{value:02d}"

    qnh_mmhg = float(weather.get("qnh", 760))
    hpa = round(qnh_mmhg * MMHG_TO_HPA)
    inhg = round(qnh_mmhg / 25.4 * 100)
    parts = ["METAR", station, stamp, wind, vis] + phenomena + [sky, f"{t(temp)}/{t(dew)}", f"Q{hpa:04d}", f"A{inhg:04d}"]
    return " ".join(parts)


# ---- remarks ----------------------------------------------------------------
# What a METAR leaves out, in the same short style (the RMK line under it): winds
# aloft, fog tops, turbulence, QNH in mmHg for Russian altimeters, sunrise and sunset.

#: DCS's wind layers above the ground: 2,000 m and 8,000 m.
ALOFT = (("at2000", 6600), ("at8000", 26000))


def wind_group(layer: dict[str, Any]) -> str:
    """'06316KT' (from, METAR style) or '00000KT'."""
    kt = round(float((layer or {}).get("speed", 0) or 0) * MPS_TO_KT)
    if kt < 1:
        return "00000KT"
    frm = (int(round(float(layer.get("dir", 0) or 0))) + 180) % 360 or 360
    return f"{frm:03d}{kt:02d}KT"


def turbulence(weather: dict[str, Any]) -> Optional[str]:
    """Ground turbulence as LGT / MOD / SEV. DCS documents no unit for it, so only a
    rough level: the 414th presets use 7 (light rain), 12 (gusty), 24 and 36 (strong)."""
    value = float(weather.get("groundTurbulence", 0) or 0)
    if value <= 0:
        return None
    return "LGT" if value < 10 else "MOD" if value < 20 else "SEV"


def _fog(weather: dict[str, Any]) -> Optional[str]:
    fog2 = weather.get("fog2") or {}
    manual = fog2.get("manual") or {}
    if fog2.get("mode") == 4 and manual:
        layer = manual[min(manual)]
    elif fog2.get("mode") == 2:
        return "FG AUTO"
    elif weather.get("enable_fog"):
        layer = weather.get("fog") or {}
    else:
        return None
    top = int(round(float(layer.get("thickness", 0) or 0) * M_TO_FT / 100) * 100)
    return f"FG TOP {top}FT"


def sun_times(lat: float, lon: float, day: datetime.date) -> Optional[tuple[float, float]]:
    """(sunrise, sunset) in hours UTC on `day` (NOAA's sunrise equation, a minute or
    two off); None when the sun does not rise or set that day."""
    import math

    gamma = 2 * math.pi / 365 * (day.timetuple().tm_yday - 1)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(gamma) - 0.032077 * math.sin(gamma)
                       - 0.014615 * math.cos(2 * gamma) - 0.040849 * math.sin(2 * gamma))
    decl = (0.006918 - 0.399912 * math.cos(gamma) + 0.070257 * math.sin(gamma)
            - 0.006758 * math.cos(2 * gamma) + 0.000907 * math.sin(2 * gamma)
            - 0.002697 * math.cos(3 * gamma) + 0.00148 * math.sin(3 * gamma))
    phi = math.radians(lat)
    cos_ha = (math.cos(math.radians(90.833)) / (math.cos(phi) * math.cos(decl))
              - math.tan(phi) * math.tan(decl))
    if not -1 <= cos_ha <= 1:
        return None
    ha = math.degrees(math.acos(cos_ha))
    rise = (720 - 4 * (lon + ha) - eqtime) / 60
    sett = (720 - 4 * (lon - ha) - eqtime) / 60
    return rise % 24, sett % 24


def _hhmm(hours: float) -> str:
    minutes = int(round(hours * 60)) % (24 * 60)
    return f"{minutes // 60:02d}{minutes % 60:02d}"


def remarks(weather: dict[str, Any], sun: Optional[tuple[float, float]] = None,
            utc_offset: Optional[datetime.timedelta] = None) -> str:
    """'RMK WND 6600FT 06316KT 26000FT 09820KT TURB MOD QNH 742MMHG SR 0740L SS 1658L'.
    `sun` is (sunrise, sunset) in hours UTC: local (L) when the offset is known,
    else Zulu (Z)."""
    wind = weather.get("wind") or {}
    parts = ["RMK WND"]
    for key, ft in ALOFT:
        parts += [f"{ft}FT", wind_group(wind.get(key) or {})]
    fog = _fog(weather)
    if fog:
        parts.append(fog)
    turb = turbulence(weather)
    if turb:
        parts += ["TURB", turb]
    parts.append(f"QNH {round(float(weather.get('qnh', 760) or 760))}MMHG")
    if sun is not None:
        shift, mark = (utc_offset.total_seconds() / 3600, "L") if utc_offset is not None else (0.0, "Z")
        parts += [f"SR {_hhmm(sun[0] + shift)}{mark}", f"SS {_hhmm(sun[1] + shift)}{mark}"]
    return " ".join(parts)
