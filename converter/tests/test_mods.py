"""Required modules cleared, octal datalink numbers on templates."""

import sys
from pathlib import Path

from lupa import lua51

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

from clear_required_modules import clear_text  # noqa: E402

MISSION = '''mission =
{
\t["groundControl"] =
\t{
\t}, -- end of ["groundControl"]
\t["requiredModules"] =
\t{
\t\t["ModernF15E SDB"] = "ModernF15E SDB",
\t\t["A-4E-C"] = "A-4E-C",
\t}, -- end of ["requiredModules"]
\t["date"] =
\t{
\t\t["Year"] = 2012,
\t}, -- end of ["date"]
} -- end of mission
'''


def test_clear_required_modules_editor_format():
    new, removed = clear_text(MISSION)
    assert removed == ["ModernF15E SDB", "A-4E-C"]
    lua = lua51.LuaRuntime()
    lua.execute(new)
    m = lua.globals().mission
    assert len(list(m.requiredModules.items())) == 0 and m.date.Year == 2012


def test_clear_required_modules_pydcs_format_is_unchanged():
    text = 'mission = \n{\n\t["requiredModules"] = {},\n\t["date"] = 1,\n}\n'
    new, removed = clear_text(text)
    assert removed == [] and new == text


def test_template_datalink_numbers_are_octal():
    from dcs import planes, terrain
    from dcs.mapping import Point
    from dcs.mission import Mission

    from converter.miz import MizWriter

    m = Mission(terrain.Caucasus())
    usa = m.coalition["blue"].country("USA")
    writer = MizWriter.__new__(MizWriter)
    seen = []
    for i in range(10):
        g = m.flight_group_inflight(usa, f"t{i}", planes.A_10C_2, Point(0, 0, m.terrain), altitude=3000, group_size=1)
        writer._datalink_number(g.units[0])
        seen.append(g.units[0].addpropaircraft["SADL_TN"])
    assert seen[0] == "0101" and seen[7] == "0110"  # 0o107 + 1: no 8 or 9
    assert len(set(seen)) == len(seen)
    assert not any(set(n) & set("89") for n in seen)


def test_pad_names_read_well():
    from converter.export import pad_name

    assert pad_name("Gori", "FOB", 1) == "Gori FOB Pad 1"
    assert pad_name("CEYHAN FOB ", "FOB", 2) == "CEYHAN FOB Pad 2"
    assert pad_name("Kobuleti", "FARP", 3) == "Kobuleti FARP Pad 3"
    assert pad_name("Kutaisi", "AIRBASE", 1) == "Kutaisi Helipad 1"


def _old_pad_group():
    """A six-pad group as 0.5.0 wrote it (Festung Berlin, FOB Karlshorst)."""
    units = {}
    for i in range(1, 7):
        units[i] = {"name": f"FOB Karlshorst Pad {i}", "type": "SINGLE_HELIPAD", "category": "Heliports",
                    "heliport_frequency": 127.5, "dynamicSpawn": True, "allowHotStart": True, "canCargo": False,
                    "heading": 1.64 + i, "x": 0.0, "y": 0.0}
    return {"name": "FOB Karlshorst Pad 1", "heading": 0, "units": units}


def test_pad_groups_are_shaped_as_the_mission_editor_writes_them():
    """DCS crashed for a client joining Festung Berlin: every pad of the six-pad groups
    had dynamic spawn and the group shared pad 1's name. The owner's farpfobexample.miz:
    group named apart, tasks = {}, frequency as text, no canCargo."""
    from converter.miz import pad_group_name, shape_pad_unit

    taken = set()
    assert pad_group_name("FOB Karlshorst Pad 1", taken) == "FOB Karlshorst Pads"
    assert pad_group_name("FOB Karlshorst Pad 1", taken) == "FOB Karlshorst Pads 2"  # never twice
    # The owner's updated example (dynamic spawn, unlimited stock): no flags on any pad,
    # not even the first; they are in the first pad's warehouse entry.
    lead = shape_pad_unit({"heliport_frequency": 127.5, "dynamicSpawn": True, "allowHotStart": True, "canCargo": False}, True)
    spot = shape_pad_unit({"heliport_frequency": 127.5, "dynamicSpawn": True, "allowHotStart": True}, False)
    for pad in (lead, spot):
        assert "dynamicSpawn" not in pad and "allowHotStart" not in pad and "canCargo" not in pad
        assert pad["tasks"] == {} and pad["heliport_frequency"] == "127.5"


def test_refresh_reshapes_old_pad_groups():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    from refresh_runtime import shape_pad_groups

    group = _old_pad_group()
    table = {"coalition": {"red": {"country": {1: {"static": {"group": {1: group}}}}}}}
    assert shape_pad_groups(table) == 1
    assert group["name"] == "FOB Karlshorst Pads"
    assert group["heading"] == group["units"][1]["heading"]
    assert all("dynamicSpawn" not in group["units"][i] and "allowHotStart" not in group["units"][i] for i in range(1, 7))
    assert all(u["heliport_frequency"] == "127.5" and u["tasks"] == {} and "canCargo" not in u for u in group["units"].values())
    assert shape_pad_groups(table) == 0  # already shaped


def test_text_durations_become_seconds():
    """Herbststurm 1990's yaml set desired_player_mission_duration: "1:00:00"; the
    runtime's planner did arithmetic on the string."""
    from converter.export import durations_in_seconds

    out = durations_in_seconds({
        "desired_player_mission_duration": "1:00:00", "desired_barcap_mission_duration": "45:00",
        "desired_awacs_mission_duration": 7200.0, "other_duration": "soon", "name": "1:00:00",
    })
    assert out["desired_player_mission_duration"] == 3600
    assert out["desired_barcap_mission_duration"] == 2700
    assert out["desired_awacs_mission_duration"] == 7200.0
    assert "other_duration" not in out
    assert out["name"] == "1:00:00"  # only *_duration settings


def test_fob_pad_layout_is_the_owners_farp():
    """farpfobexample.miz: six single pads, two facing rows of three, 38 m apart, 40.5 m
    between the pads of a row, the same as the runtime's rc_dress PAD_LAYOUT."""
    import math

    from converter.links import PAD_LAYOUT, pad_layout

    assert len(PAD_LAYOUT) == 6
    rows = pad_layout(1000.0, 2000.0, math.radians(90))  # facing east
    assert abs(sum(x for x, _, _ in rows) / 6 - 1000.0) < 1e-6
    assert abs(sum(y for _, y, _ in rows) / 6 - 2000.0) < 1e-6
    back = [r for r in rows if abs(r[2] - 90) < 1e-6]
    front = [r for r in rows if abs(r[2] - 270) < 1e-6]
    assert len(back) == 3 and len(front) == 3  # two rows facing each other
    assert all(abs(y - 2000.0 + 19) < 1e-6 for _, y, _ in back)  # 19 m behind (west)
    assert all(abs(y - 2000.0 - 19) < 1e-6 for _, y, _ in front)
    xs = sorted(x for x, _, _ in back)
    assert abs(xs[1] - xs[0] - 40.5) < 1e-6 and abs(xs[2] - xs[1] - 40.5) < 1e-6
    runtime = (Path(__file__).resolve().parents[2] / "runtime" / "src" / "rc_dress.lua").read_text(encoding="utf-8")
    assert "{ f = -19, r = 40.5, rh = 0 }, { f = -19, r = 0, rh = 0 }, { f = -19, r = -40.5, rh = 0 }" in runtime


def test_splash_scripts_ship_unchanged_and_load():
    from converter.miz import SPLASH_SCRIPTS

    standard = SPLASH_SCRIPTS["standard"].read_text(encoding="utf-8", errors="replace").splitlines()
    ground = SPLASH_SCRIPTS["ground"].read_text(encoding="utf-8", errors="replace").splitlines()
    diff = [(a, b) for a, b in zip(standard, ground) if a != b]
    assert len(standard) == len(ground) and len(diff) == 1
    assert '["track_groundunitordnance"] = false' in diff[0][0] and '["track_groundunitordnance"] = true' in diff[0][1]
    lua = lua51.LuaRuntime()
    check = lua.eval('function(s) local f, e = loadstring(s, "=splash") return e end')
    for path in SPLASH_SCRIPTS.values():
        assert check(path.read_text(encoding="utf-8", errors="replace")) is None


def test_scenery_targets_get_dead_and_ruin_triggers():
    # Review A5: Retribution's MapObjectIsDead trigger per target map building, and a
    # flag-driven scenery destruction so a dead target stays a ruin after a restart.
    from dcs import terrain
    from dcs.mission import Mission

    from converter.miz import MizWriter

    m = Mission(terrain.Caucasus())
    writer = MizWriter.__new__(MizWriter)
    writer.m = m
    zone = {"name": "Factory", "pos": {"x": -280000.0, "y": 640000.0}, "radius": 30}
    writer.data = {
        "objectives": [
            {"groups": [{"units": [
                {"id": 41, "kind": "scenery", "zone": zone, "alive": True},
                {"id": 41, "kind": "scenery", "zone": zone, "alive": True},  # listed twice: one set
                {"id": 42, "kind": "vehicle", "type": "T-72B"},
            ]}]},
            {"groups": [{"units": [{"id": 43, "kind": "scenery", "zone": dict(zone, name="Depot"), "alive": False}]}]},
        ]
    }
    assert writer.place_scenery_triggers() == 2
    zones = {z.name: z for z in m.triggers.zones()}
    assert set(zones) == {"RC|SC|41", "RC|SC|43"} and zones["RC|SC|41"].hidden
    assert abs(zones["RC|SC|41"].radius - 4.877) < 0.01
    rules = [repr(c) for t in m.triggerrules.triggers for c in t.rules] + \
        [repr(a) for t in m.triggerrules.triggers for a in t.actions]
    zid = zones["RC|SC|41"].id
    assert f"c_dead_zone({zid}, 1)" in rules
    assert 'c_flag_is_true("RC_SC_41")' in rules
    assert f"a_scenery_destruction_zone(100, {zid})" in rules
    scripts = [str(a.text) for t in m.triggerrules.triggers for a in t.actions if type(a).__name__ == "DoScript"]
    assert 'if RC and RC.sceneryZoneDead then RC.sceneryZoneDead("41") end' in scripts, scripts


def test_easy_communication_is_off():
    # Owner, 2026-12-29: "turn off easy comms"; the settings mission's options table had it on.
    from dcs import terrain
    from dcs.mission import Mission

    from converter.miz import MizWriter
    from tools.refresh_runtime import easy_comms_off

    m = Mission(terrain.Caucasus())
    m.options.difficulty.easyCommunication = True
    writer = MizWriter.__new__(MizWriter)
    writer.m, writer.game, writer.ace, writer.warnings = m, None, None, []
    writer._settings = {"mission": {"forcedOptions": {"easyCommunication": True}}}
    import game.missiongenerator.forcedoptionsgenerator as fog

    original = fog.ForcedOptionsGenerator
    fog.ForcedOptionsGenerator = lambda *_: type("G", (), {"generate": lambda self: None})()
    try:
        writer.setup_forced_options()
    finally:
        fog.ForcedOptionsGenerator = original
    assert m.forced_options.dict()["easyCommunication"] is False
    assert '["easyCommunication"]=false' in str(m.options).replace(" ", "")
    # A mission converted before: the refresh turns it off in both places.
    data, n = easy_comms_off(b'["easyCommunication"] = true,\n["easyRadar"] = true, ["easyCommunication"]=true')
    assert n == 2 and data == b'["easyCommunication"] = false,\n["easyRadar"] = true, ["easyCommunication"]=false'
    assert easy_comms_off(data) == (data, 0)
