"""Campaign maker: strike target placement and crowding (targets.py, layers.py), the building
dumps written without pydcs (dump_miz.py, scenery.py), compounds and bridges (scenery.py) and
the map layers exported for the cloud (tiles_export.py). No DCS, no Retribution."""

from __future__ import annotations

import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / ".claude" / "skills" / "retribution-campaign-maker" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import dcs_surface  # noqa: E402
import dump_miz  # noqa: E402
import layers  # noqa: E402
import rn4  # noqa: E402
import scenery  # noqa: E402
import targets  # noqa: E402
import tiles_export  # noqa: E402


def move(la, lo, brg, dk):
    return layers.move(la, lo, brg, dk)


def spec_state(objs, theater="Nevada"):
    """A two-base campaign 100 km apart on a north-south axis, front in the middle."""
    blue = (36.0, -115.0)
    red = move(*blue, 0, 100)
    front = move(*blue, 0, 50)
    return {"theater": theater, "perf": 1, "bases": {
        "Blue AB": {"lat": blue[0], "lon": blue[1], "side": "blue", "kind": "airfield"},
        "Red AB": {"lat": red[0], "lon": red[1], "side": "red", "kind": "airfield"}},
        "objs": objs, "routes": [("Blue AB", "Red AB")], "fronts": [("Blue AB", "Red AB")],
        "advanced_iads": False, "path": Path("/nonexistent/x.spec.yaml"), "roads": {}, "front_pts": [front],
        "squadrons": [], "spec": {"campaign": {}}}


def obj(otype, name, side, la, lo, **kw):
    return dict({"type": otype, "name": name, "side": side, "lat": la, "lon": lo, "category": None}, **kw)


class Scorecard(unittest.TestCase):
    def test_crowding_depth_defence(self):
        b = (36.0, -115.0)
        t1 = move(*b, 0, 20)
        objs = [obj("scenery", "Fuel A", "blue", *t1, category="fuel"),
                obj("scenery", "Works A", "blue", *move(*t1, 90, 0.2), category="factory"),  # crowded pair
                obj("scenery", "Tower", "blue", *move(*b, 45, 1.0), category="commandcenter"),  # on the base
                obj("power", "Power deep", "blue", *move(*b, 180, 80)),  # 130 km behind the front
                obj("aaa", "Guns", "blue", *move(*t1, 0, 1.5))]
        S = spec_state(objs)
        sc = targets.scorecard(S)
        self.assertEqual(sc["strike"], 4)
        self.assertEqual(sc["crowded"], 2)
        self.assertEqual(sc["on_base"], 1)
        self.assertEqual(sc["bands"]["deep"], 1)
        self.assertEqual(sc["undefended"], 2)  # the tower and the deep power plant
        text = " ".join(t for _l, t in targets.check_lines(S))
        self.assertIn("strike targets crowded", text)
        self.assertIn("inside 3 km of a base", text)
        self.assertIn("Scorecard".lower(), targets.scorecard_text(sc).lower())

    def test_ownership_margin(self):
        mid = move(36.0, -115.0, 0, 51)  # 51 km from blue, 49 from red
        S = spec_state([obj("ammo", "Dump", "red", *mid)])
        self.assertTrue(any("ownership margin" in t for _l, t in targets.check_lines(S)))

    def test_label_clashes(self):
        a = move(36.0, -115.0, 0, 30)
        objs = [obj("scenery", "A very long target name", "blue", *a, category="power"),
                obj("scenery", "Another long target name", "blue", *move(*a, 90, 0.5), category="fuel")]
        self.assertEqual(len(targets.label_clashes(objs)), 1)


class Planner(unittest.TestCase):
    def planner(self, objs):
        S = spec_state(objs)
        with mock.patch.object(scenery, "military_bases", return_value=[]), \
                mock.patch.object(scenery, "compounds", return_value=[]), \
                mock.patch.object(scenery, "load", return_value=[]):
            return layers.Planner(S)

    def test_strike_spacing_and_partner(self):
        t = move(36.0, -115.0, 0, 20)
        P = self.planner([obj("scenery", "Fuel A", "blue", *t, category="fuel"),
                          obj("armor", "Garrison", "blue", *move(*t, 90, 8))])
        self.assertTrue(P.crowded("scenery", *move(*t, 0, 2.0), "blue"))  # 2 km < 3 km, same side
        self.assertFalse(P.crowded("scenery", *move(*t, 0, 2.0), "red"))  # the enemy's: 1.5 km
        self.assertFalse(P.crowded("aaa", *move(*t, 0, 1.0), "blue"))  # its own guns stand beside it
        self.assertTrue(P.crowded("ewr", *move(*t, 0, 1.0), "blue"))  # nothing else does
        g = move(*t, 90, 8)
        self.assertTrue(P.crowded("scenery", *move(*g, 0, 0.05), "blue"))  # beside the armour...
        self.assertFalse(P.crowded("scenery", *move(*g, 0, 0.05), "blue", partner=g))  # ...unless its HQ
        self.assertTrue(P.crowded("armor", *move(*g, 0, 1.0), "blue"))  # armour 1.2 km apart

    def test_base_keep_and_margin(self):
        P = self.planner([])
        self.assertIsNotNone(P.near_base(*move(36.0, -115.0, 30, 2.0)))
        self.assertIsNone(P.near_base(*move(36.0, -115.0, 30, 4.0)))
        self.assertTrue(P.margin_ok("blue", *move(36.0, -115.0, 0, 20)))
        self.assertFalse(P.margin_ok("blue", *move(36.0, -115.0, 0, 49)))


class Categories(unittest.TestCase):
    def test_new_map_rules(self):
        cases = {"TEC_A_NEW": "power", "GRADIR": "power", "CEH_ANG_A_NEW": "factory", "KAZARMA2_NEW": "allycamp",
                 "MOST(ROAD)BIG": "bridge", "BRIDGE_PRIMARY50": "bridge", "POWER_TRANS_HUB_1": "power",
                 "MBY_TANK_03": "fuel", "TELE_BASH_NEW": "comms", "KOTELNAYA_A_NEW": "",
                 "AIRFIELD_TELEBRIDGE_RUKAV": ""}
        for t, cat in cases.items():
            self.assertEqual(scenery.category_of(t), cat, t)
        self.assertTrue(scenery.is_bridge("MOSTIK") and not scenery.is_bridge("AIRFIELD_TELEBRIDGE_RUKAV"))
        self.assertEqual(scenery.retribution_category("bridge"), "ware")
        self.assertEqual(scenery.retribution_category("fuel"), "fuel")

    def test_compound_is_one_target(self):
        def b(i, cat, dla):
            return {"id": str(i), "type": "X", "lat": 33.0 + dla, "lon": 36.0, "category": cat, "l": 0, "w": 0, "h": 0}
        rows = [b(1, "fuel", 0), b(2, "fuel", 0.0005), b(3, "factory", 0.001), b(4, "factory", 0.0015),
                b(5, "bridge", 0.002), b(6, "power", 0.1)]
        with mock.patch.object(scenery, "load", return_value=rows):
            got = scenery.compounds("Syria")
        big = got[0]
        self.assertEqual(len(big["buildings"]), 4)  # tanks and sheds together, the bridge left out
        self.assertEqual(big["category"], "fuel")
        self.assertEqual(set(big["categories"]), {"fuel", "factory"})

    def test_choose_buildings_categories(self):
        rows = [{"id": "1", "type": "T", "lat": 33.0, "lon": 36.0, "category": "fuel", "l": 0, "w": 0, "h": 0},
                {"id": "2", "type": "S", "lat": 33.001, "lon": 36.0, "category": "factory", "l": 0, "w": 0, "h": 0}]
        with mock.patch.object(scenery, "load", return_value=rows):
            one = scenery.choose_buildings("Syria", {"category": "fuel", "radius_m": 300}, (33.0, 36.0))
            both = scenery.choose_buildings("Syria", {"category": "fuel", "categories": ["fuel", "factory"],
                                                      "radius_m": 300}, (33.0, 36.0))
        self.assertEqual(len(one), 1)
        self.assertEqual(len(both), 2)


class DumpMission(unittest.TestCase):
    def test_plain_mission_without_pydcs(self):
        with tempfile.TemporaryDirectory() as d:
            a = SimpleNamespace(theater="Caucasus", spec=None, bbox=None, margin_km=30.0, match=None,
                                out=str(Path(d) / "dump_Caucasus.lua"), miz=True, with_types=True, no_install=True,
                                plain=True)
            scenery.cmd_lua(a)
            miz = Path(d) / "DUMP_dump_Caucasus.miz"
            with zipfile.ZipFile(miz) as z:
                names = set(z.namelist())
                mission = z.read("mission").decode()
                res = z.read("l10n/DEFAULT/mapResource").decode()
            self.assertTrue({"mission", "options", "warehouses", "theatre", "l10n/DEFAULT/dictionary",
                             "l10n/DEFAULT/dump_Caucasus.lua", "l10n/DEFAULT/types_Caucasus.lua"} <= names)
            self.assertIn('["theatre"] = "Caucasus"', mission)
            self.assertIn('a_do_script_file(getValueResourceByKey(\\"ResKey_Action_2\\"))', mission)
            self.assertIn('"types_Caucasus.lua"', res)
            self.assertNotIn("__", mission.replace("__index", ""))  # every placeholder filled
            lua = (Path(d) / "dump_Caucasus.lua").read_text()
            self.assertIn('"tec_"', lua)
            self.assertIn('"telebridge"', lua)  # excluded


    def test_dcs_theatre_names(self):
        with tempfile.TemporaryDirectory() as d:
            lua = Path(d) / "x.lua"
            lua.write_text("-- nothing", encoding="utf-8")
            for theater, want in (("Sinai", "SinaiMap"), ("GermanyCW", "GermanyCW"), ("Persian Gulf", "PersianGulf")):
                out = Path(d) / f"{want}.miz"
                dump_miz.write_plain(theater, [lua], out, install=False)
                with zipfile.ZipFile(out) as z:
                    self.assertEqual(z.read("theatre").decode(), want)


class Tiles(unittest.TestCase):
    def test_downsample_keeps_blockers(self):
        c = np.full((8, 8), dcs_surface.OPEN, np.uint8)
        c[0, 0] = dcs_surface.TOWN
        c[5, 5] = dcs_surface.ROAD
        d = tiles_export.downsample(c, 4)
        self.assertEqual(d[0, 0], dcs_surface.TOWN)
        self.assertEqual(d[1, 1], dcs_surface.ROAD)
        self.assertEqual(d[0, 1], dcs_surface.OPEN)

    def test_round_trip(self):
        class FakeSurface:
            def _cell(self, cx, cz, mpp):
                c = np.full((512, 512), dcs_surface.OPEN, np.uint8)
                if (cx, cz) == (0, 0):
                    c[:100, :100] = dcs_surface.FOREST
                return c

            def height_at(self, x, z, r):
                return 100.0 + x / 1000

        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(tiles_export, "DATA", Path(d)), \
                mock.patch.object(dcs_surface, "for_theater", return_value=FakeSurface()):
            tiles_export.export_surface("Nevada", (0.0, 4096.0, 0.0, 4096.0), 16.0)
            dcs_surface.tiles_for_theater.cache_clear()
            st = dcs_surface.SurfaceTiles("nevada")
            area = dcs_surface.SurfaceArea(st, 1800.0, 200.0, 300.0)  # the forest corner: x near 2048, z near 0
            self.assertIn("forest", area.blockers_in(1900.0, 150.0, 40.0))
            self.assertFalse(dcs_surface.SurfaceArea(st, 1000.0, 1000.0, 100).blockers_in(1000.0, 1000.0, 40.0))
            self.assertAlmostEqual(st.height_at(2000.0, 2000.0, 300.0), 102.5, delta=0.6)

    def test_rn4_fallback(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(tiles_export, "DATA", Path(d)), \
                mock.patch.object(rn4, "rn4_path", return_value=None):
            np.savez_compressed(tiles_export.rn4_file("Nevada"), pts=np.array([[0, 0], [100, 0], [200, 0]], np.float32),
                                off=np.array([0, 3], np.int64), a=np.array([1], np.uint32), b=np.array([2], np.uint32),
                                t=np.array([0], np.uint8), src=np.array(["tiles_export", "0"]))
            net = rn4.RoadNet("nevada")
            self.assertEqual(len(net.a), 1)


if __name__ == "__main__":
    unittest.main()
