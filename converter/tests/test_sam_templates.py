"""SAM sites onto the SAM template missions' drawn sites (converter/sam_templates.py) and
the tool that reads the template missions (tools/sam_templates.py), on stand-in ground
objects (no Retribution or pydcs needed)."""

from __future__ import annotations

import importlib.util
import math
import unittest
from pathlib import Path
from unittest import mock

from converter import sam_templates as st

ROOT = Path(__file__).resolve().parents[2]


def _tool():
    spec = importlib.util.spec_from_file_location("sam_templates_tool", ROOT / "tools" / "sam_templates.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Heading:
    def __init__(self, degrees: float) -> None:
        self.degrees = degrees

    @classmethod
    def from_degrees(cls, degrees: float) -> "Heading":
        return cls(degrees)


class Pos:
    def __init__(self, x: float, y: float) -> None:
        self.x, self.y = x, y
        self.heading = Heading(0)


class Kind:  # a Retribution unit type's unit_class
    def __init__(self, name: str) -> None:
        self.name = name


class Unit:
    def __init__(self, cls: str, type_id: str, x: float, y: float) -> None:
        self.unit_type = type("T", (), {"unit_class": Kind(cls)})()
        self.type = type("D", (), {"id": type_id})
        self.position = Pos(x, y)


class Task:
    def __init__(self, name: str) -> None:
        self.name = name


class SamGroundObject:  # the class name is what sam_templates.py checks
    def __init__(self, name: str, x: float, y: float, units: list[Unit], task: str = "MERAD") -> None:
        self.name = name
        self.sea_object = False
        self.task = Task(task)
        self.position = Pos(x, y)
        group = type("G", (), {})()
        group.units = units
        group.position = Pos(x, y)
        self.groups = [group]


class EwrGroundObject(SamGroundObject):
    pass


class CP:
    def __init__(self, x: float, y: float, side: str, tgos: list) -> None:
        self.position = Pos(x, y)
        self.captured = side
        self.ground_objects = tgos


def _game(cps: list[CP], name: str = "Syria"):
    terrain = type("Terrain", (), {"name": name})()
    theater = type("T", (), {"terrain": terrain, "controlpoints": cps})()
    return type("G", (), {"theater": theater})()


def _site(name: str, system: str, x: float, y: float, family: str = "sam", n: int = 6,
          launcher: str = "S_75M_Volhov", radar: str = "SNR_75V") -> dict:
    spots = [{"role": "T", "type": radar, "x": x, "y": y, "h": 45.0}]
    for k in range(n):
        a = 2 * math.pi * k / n
        spots.append({"role": "L", "type": launcher, "x": x + 80 * math.cos(a), "y": y + 80 * math.sin(a),
                      "h": round(math.degrees(a), 1)})
    spots.append({"role": "S", "type": "p-19 s-125 sr", "x": x + 150, "y": y, "h": 10.0})
    spots.append({"role": "X", "type": "KrAZ6322", "x": x - 150, "y": y, "h": 20.0})
    return {"name": name, "side": "red", "family": family, "system": system, "x": x, "y": y, "spots": spots}


def _sa(name: str, x: float, y: float, launcher: str = "S_75M_Volhov", radar: str = "SNR_75V", n: int = 6,
        task: str = "MERAD") -> SamGroundObject:
    units = [Unit("LAUNCHER", launcher, x + 50 * math.cos(a), y + 50 * math.sin(a))
             for a in (2 * math.pi * k / n for k in range(n))]
    units += [Unit("TRACK_RADAR", radar, x, y), Unit("SEARCH_RADAR", "p-19 s-125 sr", x + 30, y),
              Unit("LOGISTICS", "Ural-375", x - 30, y), Unit("POWER", "generator", x - 40, y)]
    return SamGroundObject(name, x, y, units, task)


def _near(u, x: float, y: float) -> bool:
    return math.hypot(u.position.x - x, u.position.y - y) < 0.5


class FitTest(unittest.TestCase):
    def fit(self, sites: list[dict], cps: list[CP], **kw):
        with mock.patch.object(st, "load_sites", return_value=sites):
            return st.fit_template_sites(_game(cps), **kw)

    def test_a_sam_moves_onto_its_own_system_site_with_drawn_headings(self) -> None:
        site = _site("SA-2 Damascus", "SA-2", 5000, 2000)
        tgo = _sa("SA-2 site", 0, 0)
        report = self.fit([site], [CP(0, 0, "red", [tgo]), CP(60000, 0, "blue", [])])
        self.assertEqual(len(report), 1)
        self.assertTrue(report[0]["same_system"])
        units = tgo.groups[0].units
        pads = [s for s in site["spots"] if s["role"] == "L"]
        for u in units[:6]:
            pad = next((p for p in pads if _near(u, p["x"], p["y"])), None)
            self.assertIsNotNone(pad, "a launcher is not on a drawn launcher spot")
            self.assertEqual(u.position.heading.degrees, pad["h"])
        self.assertTrue(_near(units[6], 5000, 2000), "the tracking radar is not on its drawn spot")
        self.assertEqual(units[6].position.heading.degrees, 45.0)
        self.assertTrue(_near(units[7], 5150, 2000), "the search radar is not on its drawn spot")
        self.assertTrue(_near(units[8], 4850, 2000), "the truck is not on the drawn truck spot")
        # The generator has no spot left: it stands outside the site, clear of every spot.
        self.assertGreaterEqual(min(math.hypot(units[9].position.x - s["x"], units[9].position.y - s["y"])
                                    for s in site["spots"]), st.CLEAR_M - 0.01)
        self.assertTrue(_near(tgo, 5000, 2000))

    def test_its_own_system_comes_before_a_nearer_site_of_another(self) -> None:
        sa6 = _site("SA-6 near", "SA-6", 1000, 0, launcher="Kub 2P25 ln", radar="Kub 1S91 str")
        sa2 = _site("SA-2 far", "SA-2", 9000, 0)
        tgo = _sa("SA-2 site", 0, 0)
        report = self.fit([sa6, sa2], [CP(0, 0, "red", [tgo]), CP(0, 80000, "blue", [])])
        self.assertEqual(report[0]["site"], "SA-2 far")

    def test_another_system_takes_a_site_when_none_of_its_own_is_in_reach(self) -> None:
        site = _site("SA-2 Kiswah", "SA-2", 3000, 0)
        tgo = _sa("SA-6 site", 0, 0, launcher="Kub 2P25 ln", radar="Kub 1S91 str", n=4)
        report = self.fit([site], [CP(0, 0, "red", [tgo]), CP(0, 80000, "blue", [])])
        self.assertEqual(len(report), 1)
        self.assertFalse(report[0]["same_system"])
        pads = [s for s in site["spots"] if s["role"] == "L"]
        for u in tgo.groups[0].units[:4]:
            self.assertTrue(any(_near(u, p["x"], p["y"]) for p in pads))

    def test_a_site_beyond_reach_or_nearer_the_enemy_is_left_alone(self) -> None:
        far = _site("far", "SA-2", st.MAX_MOVE_M + 1000, 0)
        tgo = _sa("SA-2 site", 0, 0)
        self.assertEqual(self.fit([far], [CP(0, 0, "red", [tgo])]), [])
        self.assertTrue(_near(tgo, 0, 0))
        # 8 km from its own base, 6 km from the enemy's: across the line.
        across = _site("across", "SA-2", 8000, 0)
        report = self.fit([across], [CP(0, 0, "red", [tgo]), CP(14000, 0, "blue", [])])
        self.assertEqual(report, [])

    def test_only_sites_of_its_own_family(self) -> None:
        sam = _site("SA-2", "SA-2", 1000, 0)
        shorad = SamGroundObject("SA-8", 0, 0, [Unit("TELAR", "Osa 9A33 ln", 0, 0)], "SHORAD")
        self.assertEqual(self.fit([sam], [CP(0, 0, "red", [shorad])]), [])

    def test_each_site_holds_one_ground_object(self) -> None:
        site = _site("SA-2", "SA-2", 1000, 0)
        a, b = _sa("A", 0, 0), _sa("B", 500, 0)
        report = self.fit([site], [CP(0, 0, "red", [a, b])])
        self.assertEqual([r["name"] for r in report], ["B"])

    def test_an_ewr_goes_to_a_radar_site(self) -> None:
        site = {"name": "REW-1L13", "side": "red", "family": "ewr", "system": "1L13 EWR", "x": 2000, "y": 0,
                "spots": [{"role": "S", "type": "1L13 EWR", "x": 2000, "y": 0, "h": 90.0}]}
        ewr = EwrGroundObject("EWR", 0, 0, [Unit("EARLY_WARNING_RADAR", "1L13 EWR", 0, 0)], "EARLY_WARNING_RADAR")
        report = self.fit([site], [CP(0, 0, "red", [ewr])])
        self.assertEqual(len(report), 1)
        u = ewr.groups[0].units[0]
        self.assertTrue(_near(u, 2000, 0))
        self.assertEqual(u.position.heading.degrees, 90.0)

    def test_a_sam_keeps_its_layer_not_moving_toward_the_enemy(self) -> None:
        # Enemy base 60 km east: a site 7 km nearer the enemy is past MAX_FORWARD_M, one 3 km
        # nearer is fine.
        forward = _site("forward", "SA-2", 7000, 0)
        tgo = _sa("SA-2 site", 0, 0)
        self.assertEqual(self.fit([forward], [CP(-20000, 0, "red", [tgo]), CP(60000, 0, "blue", [])]), [])
        near = _site("near", "SA-2", 3000, 0)
        report = self.fit([near], [CP(-20000, 0, "red", [tgo]), CP(60000, 0, "blue", [])])
        self.assertEqual([r["site"] for r in report], ["near"])

    def test_a_sam_does_not_move_into_another_sams_footprint(self) -> None:
        # The enemy is far south; A stands on a revetment (stays), B 20 km east of it would
        # move to 6 km from A: refused. A site 14 km from A is fine.
        cps = lambda *t: [CP(0, 0, "red", list(t)), CP(-200000, 0, "blue", [])]
        a, b = _sa("A", 0, 0), _sa("B", 0, 20000)
        crowd = _site("crowd", "SA-2", 0, 6000)
        self.assertEqual(self.fit([crowd], cps(a, b), skip_names={"A"}), [])
        self.assertTrue(_near(b, 0, 20000))
        ok = _site("ok", "SA-2", 0, 14000)
        self.assertEqual([r["name"] for r in self.fit([ok], cps(a, b), skip_names={"A"})], ["B"])
        # Two SAMs already 500 m apart may still move apart onto a site.
        c, d = _sa("C", 0, 0), _sa("D", 500, 0)
        self.assertEqual(len(self.fit([_site("s", "SA-2", 1000, 0)], cps(c, d))), 1)
        # The other side's SAMs do not count.
        e, f = _sa("E", 0, 0), _sa("F", 6000, 8000)
        report = self.fit([_site("x", "SA-2", 6000, 0)], [CP(0, 0, "blue", [e]), CP(0, 20000, "green", [f])],
                          skip_names={"F"})
        self.assertEqual([r["name"] for r in report], ["E"])

    def test_objects_already_on_revetments_are_skipped(self) -> None:
        site = _site("SA-2", "SA-2", 1000, 0)
        tgo = _sa("on a revetment", 0, 0)
        self.assertEqual(self.fit([site], [CP(0, 0, "red", [tgo])], skip_names={"on a revetment"}), [])

    def test_a_site_the_campaign_drew_stays_and_keeps_its_ground(self) -> None:
        drawn = _sa("OTTER", 1000, 0)
        drawn.original_name = "FIXED SA-2 Merseburg"
        before = [(u.position.x, u.position.y) for g in drawn.groups for u in g.units]
        radar = EwrGroundObject("EWR", 3000, 0, [Unit("EARLY_WARNING_RADAR", "1L13 EWR", 3000, 0)])
        sites = [_site("own", "SA-2", 1000, 300), _site("taken", "1L13", 1100, 0, family="ewr", n=0),
                 _site("free", "1L13", 8000, 0, family="ewr", n=0)]
        report = self.fit(sites, [CP(0, 0, "red", [drawn, radar]), CP(90000, 0, "blue", [])])
        self.assertEqual([(u.position.x, u.position.y) for g in drawn.groups for u in g.units], before)
        self.assertEqual([(r["name"], r["site"]) for r in report], [("EWR", "free")])

    def test_drawn_names_follow_retributions_rule(self) -> None:
        for name, drawn in (("FIXED SA-6", True), ("fixed-1", True), ("FIXED", True),
                            ("FIXEDWING", False), ("SA-6", False), (None, False)):
            self.assertEqual(st.is_drawn(type("T", (), {"original_name": name})()), drawn, name)

    def test_maps_without_templates_are_left_alone(self) -> None:
        tgo = _sa("SA-2 site", 0, 0)
        self.assertEqual(st.fit_template_sites(_game([CP(0, 0, "red", [tgo])], name="Caucasus")), [])


class DataTest(unittest.TestCase):
    def test_syria_and_germany_have_template_data(self) -> None:
        for name in ("Syria", "GermanyCW", "GermanyColdWar"):
            sites = st.load_sites(type("Terrain", (), {"name": name})())
            self.assertGreater(len(sites), 100, name)
            fams = {s["family"] for s in sites}
            self.assertLessEqual({"sam", "shorad", "ewr"}, fams, name)
            for s in sites:
                self.assertTrue(s["spots"], s["name"])
                if s["family"] == "sam":
                    self.assertTrue(any(p["role"] == "L" for p in s["spots"]), s["name"])


class ToolTest(unittest.TestCase):
    MISSION = '''mission = {
  ["coalition"] = { ["red"] = { ["country"] = { [1] = { ["vehicle"] = { ["group"] = {
    [1] = { ["name"] = "R_SAM_1_1", ["units"] = {
        [1] = { ["type"] = "SNR_75V", ["x"] = 100, ["y"] = 200, ["heading"] = 1.5707963 },
        [2] = { ["type"] = "S_75M_Volhov", ["x"] = 180, ["y"] = 200, ["heading"] = 0 },
        [3] = { ["type"] = "S_75M_Volhov", ["x"] = 20, ["y"] = 200, ["heading"] = 3.14159265 },
    } },
    [2] = { ["name"] = "R_SAM_1_2", ["units"] = {
        [1] = { ["type"] = "Ural-4320T", ["x"] = 100, ["y"] = 400, ["heading"] = 0 },
        [2] = { ["type"] = "Ural-375 ZU-23", ["x"] = 120, ["y"] = 420, ["heading"] = 0 },
    } },
    [3] = { ["name"] = "R_EWR_1", ["units"] = {
        [1] = { ["type"] = "1L13 EWR", ["x"] = 9000, ["y"] = 9000, ["heading"] = 0 },
    } },
    [4] = { ["name"] = "R_AAA_1", ["units"] = {
        [1] = { ["type"] = "ZSU-23-4 Shilka", ["x"] = -9000, ["y"] = 0, ["heading"] = 0 },
    } },
    [5] = { ["name"] = "R_HQ_1", ["units"] = {
        [1] = { ["type"] = "M 818", ["x"] = -20000, ["y"] = 0, ["heading"] = 0 },
    } },
  } } } } } },
} -- end of mission
'''

    def test_groups_become_sites(self) -> None:
        tool = _tool()
        sites, unknown = tool.build_sites(tool.parse_lua(self.MISSION)["mission"])
        by_family = {s["family"]: s for s in sites}
        self.assertEqual(sorted(by_family), ["aaa", "ewr", "sam"])
        sam = by_family["sam"]
        self.assertEqual(sam["system"], "SA-2")
        self.assertEqual(sam["name"], "R_SAM_1_1 + R_SAM_1_2")  # its support group joined it
        self.assertEqual((sam["x"], sam["y"]), (100.0, 200.0))  # centred on the tracking radar
        roles = sorted(p["role"] for p in sam["spots"])
        self.assertEqual(roles, ["G", "L", "L", "T", "X"])
        radar = next(p for p in sam["spots"] if p["role"] == "T")
        self.assertAlmostEqual(radar["h"], 90.0, places=0)
        self.assertEqual(by_family["aaa"]["spots"][0]["role"], "L")  # a gun site's guns shoot
        self.assertNotIn("R_HQ_1", " ".join(s["name"] for s in sites))  # trucks alone are no site
        self.assertEqual(unknown["Ural-4320T"], 1)


if __name__ == "__main__":
    unittest.main()
