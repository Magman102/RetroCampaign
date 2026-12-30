"""SAM sites onto the map's own revetments (converter/emplacements.py), on stand-in
ground objects over pydcs's Sinai terrain (no Retribution needed)."""

from __future__ import annotations

import json
import math
import unittest
from unittest import mock

from dcs.mapping import LatLng, Point

from converter import emplacements


def _terrain():
    from dcs.terrain import Sinai

    return Sinai()


class Kind:  # a Retribution unit type's unit_class
    def __init__(self, name: str) -> None:
        self.name = name


class Unit:
    def __init__(self, cls: str, x: float, y: float) -> None:
        self.unit_type = type("T", (), {"unit_class": Kind(cls)})()
        self.position = type("P", (), {"x": x, "y": y})()


class SamGroundObject:  # the class name is what emplacements.py checks
    def __init__(self, name: str, x: float, y: float, units: list[Unit]) -> None:
        self.name = name
        self.sea_object = False
        self.position = Point(x, y, _terrain())
        group = type("G", (), {})()
        group.units = units
        group.position = type("P", (), {"x": x, "y": y})()
        self.groups = [group]


class EmplacementsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.terrain = _terrain()
        f = emplacements.data_file(self.terrain)
        self.assertIsNotNone(f, "no SAM emplacement data for Sinai")
        site = json.loads(f.read_text(encoding="utf-8"))["sites"][0]
        self.site = site
        self.centre = Point.from_latlng(LatLng(site["lat"], site["lon"]), self.terrain)
        self.pads = [Point.from_latlng(LatLng(p[0], p[1]), self.terrain) for p in site["launchers"]]
        self.parts = [Point.from_latlng(LatLng(p[0], p[1]), self.terrain) for p in site["parts"]]

    def _game(self, tgos):
        cp = type("CP", (), {"ground_objects": tgos})()
        theater = type("T", (), {"terrain": self.terrain, "controlpoints": [cp]})()
        return type("G", (), {"theater": theater})()

    def _sam(self, dx: float, dy: float) -> SamGroundObject:
        x, y = self.centre.x + dx, self.centre.y + dy
        units = [Unit("LAUNCHER", x + 60 * math.cos(a), y + 60 * math.sin(a)) for a in (0, 2, 4)]
        units += [Unit("TRACK_RADAR", x, y), Unit("SEARCH_RADAR", x + 20, y), Unit("LOGISTICS", x - 20, y)]
        return SamGroundObject("SA-3 site", x, y, units)

    def test_a_site_near_an_emplacement_moves_onto_it(self) -> None:
        tgo = self._sam(400, -300)
        report = emplacements.fit_sam_sites(self._game([tgo]))
        self.assertEqual(len(report), 1)
        self.assertEqual(report[0]["launchers"], 3)
        self.assertTrue(report[0]["radar_on_pad"])
        units = tgo.groups[0].units
        for u in units[:3]:
            self.assertLess(min(math.hypot(u.position.x - p.x, u.position.y - p.y) for p in self.pads), 1,
                            "a launcher is not in a revetment")
        self.assertLess(math.hypot(units[3].position.x - self.centre.x, units[3].position.y - self.centre.y), 1,
                        "the tracking radar is not on the centre pad")
        for u in units[4:]:
            self.assertGreaterEqual(min(math.hypot(u.position.x - p.x, u.position.y - p.y) for p in self.parts),
                                    emplacements.PART_CLEAR_M - 0.01, "a support unit stands on a mound")
        self.assertLess(tgo.position.distance_to_point(self.centre), 1)

    def test_a_site_with_a_drawn_layout_uses_it(self) -> None:
        c = self.centre
        spots = [{"role": "T", "type": "SNR_75V", "x": c.x, "y": c.y, "h": 30.0},
                 {"role": "S", "type": "p-19 s-125 sr", "x": c.x + 12, "y": c.y, "h": 0.0}]
        spots += [{"role": "L", "type": "S_75M_Volhov", "x": c.x + 80 * math.cos(a), "y": c.y + 80 * math.sin(a),
                   "h": 0.0} for a in (0, 2, 4)]
        site = {"centre": c, "pads": self.pads[:3], "parts": [], "drawn": {"x": c.x, "y": c.y, "spots": spots}}
        tgo = self._sam(300, 0)
        with mock.patch.object(emplacements, "_sites", return_value=[site]):
            report = emplacements.fit_sam_sites(self._game([tgo]))
        self.assertEqual((report[0]["launchers"], report[0]["radar_on_pad"]), (3, True))
        for u, role in zip(tgo.groups[0].units, "LLLTS"):
            self.assertLess(min(math.hypot(u.position.x - s["x"], u.position.y - s["y"]) for s in spots
                                if s["role"] == role), 1, role)

    def test_a_far_site_and_a_shorad_stay(self) -> None:
        far = self._sam(emplacements.MAX_SNAP_M + 500, 0)
        before = (far.position.x, far.position.y)
        x, y = self.centre.x + 100, self.centre.y
        shorad = SamGroundObject("SA-9", x, y, [Unit("LAUNCHER", x, y), Unit("LAUNCHER", x + 10, y)])
        self.assertEqual(emplacements.fit_sam_sites(self._game([far, shorad])), [])
        self.assertEqual((far.position.x, far.position.y), before)
        self.assertEqual(shorad.position.x, x)

    def test_a_map_without_data_is_left_alone(self) -> None:
        from dcs.terrain import Caucasus

        self.assertIsNone(emplacements.data_file(Caucasus()))
        game = self._game([self._sam(0, 0)])
        game.theater.terrain = Caucasus()
        self.assertEqual(emplacements.fit_sam_sites(game), [])

    def test_the_option_turns_it_off(self) -> None:
        from converter import generate

        self.assertTrue(generate.GenerateOptions(campaign="x").sam_emplacements)
        self.assertFalse(generate.GenerateOptions(campaign="x", sam_emplacements=False).sam_emplacements)


if __name__ == "__main__":
    unittest.main()
