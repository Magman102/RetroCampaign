"""Weather presets, the METAR line and the briefing's comms channels."""

import datetime
import re

import pytest

from converter import briefing
from converter import weather as wx

METAR_RE = re.compile(
    r"^METAR \S+ \d{6}Z (00000KT|\d{5}KT) \d{4}( \S+)* (FEW|SCT|BKN|OVC)\d{3} M?\d{2}/M?\d{2} Q\d{3,4} A\d{4}$"
)


@pytest.mark.parametrize("name", [n for n in wx.choice_names() if n != "campaign"])
def test_every_preset_loads_and_reads_as_metar(name):
    weather, start = wx.load_preset(name)
    assert 0 <= start < 86400
    assert weather["type_weather"] == 0 and "cyclones" not in weather
    line = wx.metar(weather, "Incirlik", datetime.datetime(2019, 6, 4, 12, 0), datetime.timedelta(hours=3))
    assert METAR_RE.match(line), line


def test_metar_wind_is_where_it_comes_from():
    weather, _ = wx.load_preset("HighWind")  # DCS dir 5 (blowing towards), 12 m/s
    line = wx.metar(weather, "X", datetime.datetime(2019, 6, 4, 10, 0), datetime.timedelta(hours=3))
    assert " 18523KT " in line and " 040700Z " in line


def test_metar_weather_groups():
    assert " RA " in wx.metar(wx.load_preset("NightRain")[0], "X", datetime.datetime(2019, 1, 1), None)
    assert " DU " in wx.metar(wx.load_preset("Dust")[0], "X", datetime.datetime(2019, 1, 1), None)
    assert " BR " in wx.metar(wx.load_preset("FogTurb")[0], "X", datetime.datetime(2019, 1, 1), None)
    assert " M01/" in wx.metar(wx.load_preset("LightRain")[0], "X", datetime.datetime(2019, 1, 1), None)


def test_resolve():
    assert wx.resolve(None) == "campaign"
    assert wx.resolve("night rain") == "NightRain"
    assert wx.resolve("Fog/Turb") == "FogTurb"
    with pytest.raises(ValueError):
        wx.resolve("sunny")


def test_comms_follow_the_runtime_assignment():
    cfg = briefing.runtime_config()
    data = {
        "unitTypes": {"aircraft": {
            "KC-135": {"name": "KC-135 Stratotanker", "dcsType": "KC-135"},
            "E-3A": {"name": "E-3A", "dcsType": "E-3A"},
            "S-3B": {"name": "S-3B Tanker", "dcsType": "S-3B Tanker"},
        }},
        "factions": {"blue": {"tankers": ["KC-135", "S-3B"], "hasJtac": True}},
        "squadrons": [
            {"id": "b", "side": "blue", "name": "Second", "primaryTask": "REFUELING", "aircraft": "S-3B"},
            {"id": "a", "side": "blue", "name": "First", "primaryTask": "REFUELING", "aircraft": "KC-135"},
            {"id": "c", "side": "blue", "name": "Eyes", "primaryTask": "AEWC", "aircraft": "E-3A"},
            {"id": "d", "side": "red", "name": "Red", "primaryTask": "REFUELING", "aircraft": "KC-135"},
        ],
    }
    lines = briefing.support_channels(data, cfg, "blue")
    assert lines[0].startswith("AEW&C   255.000 AM")
    assert "251.000 AM   TACAN 51Y TK1   First" in lines[1]
    assert "251.500 AM   TACAN 52Y TK2   Second" in lines[2]
    shop = briefing.shop_channels(data, cfg, "blue")
    assert shop[0].startswith("Boom    241.000 AM   TACAN 41Y TKB   KC-135")
    assert shop[1].startswith("Drogue  242.000 AM   TACAN 42Y TKD   S-3B")
    assert briefing.jtac_lines(data, cfg, "blue")[0].startswith("JTAC    laser codes 1688, 1687")


# ---- the description --------------------------------------------------------


def test_remarks_add_what_the_metar_leaves_out():
    weather, _ = wx.load_preset("FogTurb")
    assert wx.remarks(weather) == "RMK WND 6600FT 08821KT 26000FT 10225KT FG TOP 4600FT TURB SEV QNH 775MMHG"
    assert " FG AUTO TURB LGT " in wx.remarks(wx.load_preset("NightRain")[0])
    calm = {"wind": {}, "qnh": 760}
    assert wx.remarks(calm) == "RMK WND 6600FT 00000KT 26000FT 00000KT QNH 760MMHG"


def test_sun_times():
    rise, sett = wx.sun_times(51.48, 0.0, datetime.date(2026, 6, 21))  # Greenwich
    assert abs(rise - 3.73) < 0.1 and abs(sett - 20.35) < 0.1
    assert wx.sun_times(80.0, 0.0, datetime.date(2026, 6, 21)) is None  # midnight sun
    weather = wx.load_preset("Default")[0]
    # real: 04:43 and 21:21 BST
    assert wx.remarks(weather, (rise, sett), datetime.timedelta(hours=1)).endswith(" SR 0442L SS 2120L")
    assert wx.remarks(weather, (rise, sett)).endswith(" SR 0342Z SS 2020Z")


class _NS:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def _campaign():
    data = {
        "meta": {"campaign": "Test Valley", "theater": "Caucasus",
                 "factions": {"blue": "NATO Test", "red": "Red Test"}},
        "controlPoints": [
            {"id": "b1", "name": "Kutaisi", "owner": "blue", "type": "airbase"},
            {"id": "b2", "name": "Senaki", "owner": "blue", "type": "airbase"},
            {"id": "r1", "name": "Sochi", "owner": "red", "type": "airbase"},
            {"id": "r2", "name": "FOB Adler", "owner": "red", "type": "fob"},
            {"id": "r3", "name": "Offmap", "owner": "red", "type": "offmap"},
        ],
        "frontLines": [{"name": "Front line Senaki/Sochi", "blueCp": "b2", "redCp": "r1"}],
        "squadrons": [
            {"side": "blue", "cp": "b1", "aircraft": "F-16CM Fighting Falcon (Block 50)", "primaryTask": "SEAD", "owned": 12},
            {"side": "blue", "cp": "b1", "aircraft": "KC-135 Stratotanker", "primaryTask": "REFUELING", "owned": 2},
            {"side": "red", "cp": "r1", "aircraft": "MiG-29A Fulcrum", "primaryTask": "BARCAP", "owned": 12},
        ],
        "objectives": [
            {"owner": "red", "category": "aa"}, {"owner": "red", "category": "aa"},
            {"owner": "red", "category": "factory"}, {"owner": "blue", "category": "ammo"},
        ],
    }
    cps = [_NS(name=c["name"], id=c["id"], position=_NS(latlng=lambda: _NS(lat=42.2, lng=42.5)))
           for c in data["controlPoints"]]
    game = _NS(theater=_NS(controlpoints=cps, timezone=datetime.timezone(datetime.timedelta(hours=4))))
    return game, data


def test_description_has_the_weather_and_the_situation():
    game, data = _campaign()
    weather, _ = wx.load_preset("RainWind")
    text = briefing.situation(game, data, briefing.runtime_config(), weather,
                              wx.CHOICES["RainWind"], datetime.datetime(2004, 1, 7, 16, 0))
    head = text.splitlines()
    # The first lines: when and where, then the weather as a METAR and its remarks
    assert head[0] == "RETROCAMPAIGN: Test Valley"
    assert head[1] == "Caucasus, 7 Jan 2004, 16:00 local (1200Z)"
    assert METAR_RE.match(head[2]) and head[2] == "METAR Kutaisi 071200Z 11207KT 3000 RA OVC095 23/22 Q0990 A2923"
    assert head[3].startswith("RMK WND 6600FT 06316KT 26000FT 09820KT TURB MOD QNH 742MMHG SR ")
    assert head[3].endswith("L") and len(head[2]) <= 80 and len(head[3]) <= 80
    # Situation and forces
    assert "NATO Test (blue) holds 2 airfields: Kutaisi, Senaki." in text
    assert "Red Test (red) holds 1 airfield, 1 FOB: Sochi, FOB Adler." in text
    assert "- Senaki (blue) against Sochi (red)" in text
    assert "Blue air: F-16CM Fighting Falcon (support: KC-135 Stratotanker)." in text
    assert "Red targets: 2 SAM sites, 1 factory." in text and "Blue targets: 1 ammo depot." in text
    # The values, not the choice's name
    assert "Rain/Wind" not in text

def test_description_with_campaign_weather_from_pydcs():
    from dcs.terrain import Caucasus
    from dcs.weather import Weather

    w = Weather(Caucasus())
    w.wind_at_ground.speed, w.wind_at_ground.direction = 5, 90
    w.qnh = 765
    game, data = _campaign()
    text = briefing.situation(game, data, briefing.runtime_config(), w.dict(),
                              wx.CHOICES["campaign"], datetime.datetime(2004, 1, 7, 9, 30))
    metar = text.splitlines()[2]
    assert metar.startswith("METAR Kutaisi 070530Z 27010KT 9999 ") and " Q1020 " in metar
    assert "Retribution's weather" not in text
