"""ZELL launchers beside FOB pads (owner 2026-12-26: "add zell launchers for the f104 and
the f100 to both the ctld farps and the spawned farps"): where links.zell_spots puts
them, and the .miz shape MizWriter.place_zell_launchers writes (no Retribution needed).
The runtime's own launchers (FARP sites, forward FOBs, CTLD FARPs) are the stubbed
"zell" scenario of runtime/tests/run_tests.py."""

from __future__ import annotations

import math
import re
import unittest
from pathlib import Path

from converter import export, links
from converter.links import ZELL_LAUNCHERS, pad_layout, zell_spots

#: DCS type -> model of the two launchers.
SHAPES = {"F104 ZELL Platform": "F-104G_ZELL_PLATFORM", "Zell": "ZELL"}


def _six_pads(cx: float, cy: float, heading_deg: float) -> list[tuple[float, float, float]]:
    return pad_layout(cx, cy, math.radians(heading_deg))


class ZellSpotsTest(unittest.TestCase):
    def test_one_of_each_beyond_the_pads_facing_away(self) -> None:
        fob = (0.0, 0.0)
        pads = _six_pads(200.0, 0.0, 0.0)  # pads 200 m north of the FOB, facing north
        spots = zell_spots(pads, fob, lambda x, y, strict: True)
        self.assertEqual([k for k, *_ in spots], [0, 1])
        for _, x, y, heading in spots:
            self.assertAlmostEqual(x, 200.0 + links.ZELL_BACK_M)  # beyond the pads, away from the FOB
            self.assertAlmostEqual(heading, 0.0)  # facing away from the pads
            for p in pads:
                self.assertGreaterEqual(math.hypot(x - p[0], y - p[1]), links.ZELL_CLEAR_M)
        (_, x1, y1, _), (_, x2, y2, _) = spots
        self.assertAlmostEqual(math.hypot(x1 - x2, y1 - y2), links.ZELL_SPACING_M)

    def test_follows_the_pads_bearing(self) -> None:
        pads = _six_pads(0.0, -300.0, 270.0)  # pads west of the FOB
        spots = zell_spots(pads, (0.0, 0.0), lambda x, y, strict: True)
        for _, x, y, heading in spots:
            self.assertLess(y, -300.0 - 50)
            self.assertAlmostEqual(heading, 270.0)

    def test_moves_off_water_and_prefers_open_ground(self) -> None:
        pads = _six_pads(200.0, 0.0, 0.0)
        # Water out to 320 m north; a town (strict only) out to 370 m: the spots move on.
        def on_land(x: float, y: float, strict: bool) -> bool:
            return x > 320.0 and (not strict or x > 370.0)

        spots = zell_spots(pads, (0.0, 0.0), on_land)
        self.assertEqual(len(spots), 2)
        for _, x, *_ in spots:
            self.assertGreater(x, 370.0)

    def test_no_ground_leaves_it_out(self) -> None:
        pads = _six_pads(200.0, 0.0, 0.0)
        self.assertEqual(zell_spots(pads, (0.0, 0.0), lambda x, y, strict: False), [])
        only_east = zell_spots(pads, (0.0, 0.0), lambda x, y, strict: y > 50)
        self.assertEqual([k for k, *_ in only_east], [1])

    def test_types_match_the_runtime(self) -> None:
        # rc_config dress.zell.launchers and miz.py's shapes (MizShapeTest) name the same
        # two objects, as DCS declares them (CoreMods/aircraft F-104/ZELL.lua, F-100D/Entry/Zell.lua).
        self.assertEqual({t for t, _ in ZELL_LAUNCHERS}, set(SHAPES))
        config = (Path(__file__).resolve().parents[2] / "runtime" / "src" / "rc_config.lua").read_text(encoding="utf-8")
        found = dict(re.findall(r'type = "([^"]+)", shapeName = "([^"]+)", aircraft = "F-10', config))
        self.assertEqual(found, SHAPES)

    def test_types_match_pydcs(self) -> None:
        # The pydcs Retribution pins may be older than the F-104G's launcher (3a79b8ed has
        # only the F-100D's); the converter writes both without it, so check what is there.
        from dcs.statics import Heliport

        known = {v.id: v.shape_name for v in vars(Heliport).values() if isinstance(v, type) and v.id in SHAPES}
        self.assertIn("Zell", known)
        self.assertEqual(known, {t: SHAPES[t] for t in known})


class CtldKitTest(unittest.TestCase):
    def test_kit_trucks_exist_in_dcs(self) -> None:
        from dcs.vehicles import vehicle_map

        for units in export.CTLD_FARP_KITS.values():
            for t in units:
                self.assertIn(t, vehicle_map)

    def test_kit_in_both_menus(self) -> None:
        data: dict = {}
        export.add_ctld(data)
        for side in ("blue", "red"):
            kits = [i for i in data["ctld"][side] if i.get("farp")]
            self.assertEqual(len(kits), 1)
            kit = kits[0]
            self.assertEqual((kit["type"], kit["subCategory"], kit["noMove"]), ("FOB", "FARP", True))
            self.assertIn(kit["templates"][0], data["ctld"]["templates"])


class MizShapeTest(unittest.TestCase):
    def test_launchers_are_dynamic_unlimited_heliport_groups(self) -> None:
        import dcs
        from dcs.terrain import Caucasus

        from converter.miz import MizWriter

        m = dcs.Mission(terrain=Caucasus())
        writer = object.__new__(MizWriter)
        writer.m = m
        writer.warnings = []
        writer.helipad_groups = 0
        writer._pad_group_names = set()
        writer.countries = {"blue": m.country("USA")}
        writer.data = {"controlPoints": [{
            "owner": "blue", "id": "1", "name": "Gori",
            "zellLaunchers": [
                {"type": "F104 ZELL Platform", "x": -300000.0, "y": 600000.0, "heading": 90.0, "rcName": "Gori FOB F-104 ZELL"},
                {"type": "Zell", "x": -300000.0, "y": 600070.0, "heading": 90.0, "rcName": "Gori FOB F-100 ZELL"},
            ],
        }]}
        self.assertEqual(writer.place_zell_launchers(), 2)
        self.assertEqual(writer.helipad_groups, 2)  # verify_miz: every heliport group a dynamic FARP
        groups = m.country("USA").static_group
        names = {g.name: g for g in groups}
        self.assertEqual(set(names), {"Gori FOB F-104 ZELL Launcher", "Gori FOB F-100 ZELL Launcher"})
        for g in groups:
            unit = g.units[0]
            d = unit.dict()
            self.assertEqual(d["category"], "Heliports")
            self.assertIn(d["type"], ("F104 ZELL Platform", "Zell"))
            self.assertEqual(d["shape_name"], SHAPES[d["type"]])
            self.assertIsInstance(d["heliport_frequency"], str)
            self.assertEqual(d["tasks"], {})
            self.assertNotIn("dynamicSpawn", d)
            w = m.warehouses.warehouses[unit.id]
            self.assertTrue(w["dynamicSpawn"] and w["allowHotStart"])
            self.assertTrue(w["unlimitedFuel"] and w["unlimitedMunitions"] and w["unlimitedAircrafts"])
            self.assertEqual(w["coalition"], "blue")


if __name__ == "__main__":
    unittest.main()
