"""links.merge_close_fronts on a made-up theater (no Retribution generation needed)."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from converter import generate, links  # noqa: E402

generate.setup_retribution()

from dcs.mapping import Point  # noqa: E402
from dcs.terrain import Caucasus  # noqa: E402
from game.theater.controlpoint import Airfield, Fob  # noqa: E402
from game.theater.player import Player  # noqa: E402

TERRAIN = Caucasus()


def base(kind, name, side, x_km, y_km):
    cp = kind.__new__(kind)
    cp.id = cp.name = cp.full_name = name
    cp.position = Point(x_km * 1000, y_km * 1000, TERRAIN)
    cp.starting_coalition = side
    cp.connected_points, cp.convoy_routes, cp.convoy_spawns, cp.stances = [], {}, {}, {}
    return cp


def link(a, b):
    a.create_convoy_route(b, [a.position, b.position], ())
    b.create_convoy_route(a, [b.position, a.position], ())


class MergeFronts(unittest.TestCase):
    def setUp(self):
        # Two fronts 15 km apart, as at Ramtha: airfield - town, and FOB - the same town.
        self.field = base(Airfield, "Field", Player.BLUE, 0, 0)
        self.fob = base(Fob, "Fob", Player.BLUE, 10, 30)
        self.town = base(Fob, "Town", Player.RED, 30, 5)
        self.far = base(Fob, "Far", Player.RED, 30, 100)
        self.outpost = base(Fob, "Outpost", Player.BLUE, 0, 100)
        self.cps = [self.field, self.fob, self.town, self.far, self.outpost]
        for a, b in ((self.field, self.town), (self.fob, self.town), (self.far, self.outpost), (self.town, self.far)):
            link(a, b)
        self.theater = SimpleNamespace(controlpoints=self.cps)

    def test_merges_into_the_airfields_front(self):
        link(self.field, self.fob)
        merged = links.merge_close_fronts(self.theater)
        self.assertEqual([(m["a"], m["b"]) for m in merged], [("Fob", "Town")])
        self.assertNotIn(self.town, self.fob.connected_points)
        self.assertNotIn(self.fob, self.town.connected_points)
        self.assertNotIn(self.town, self.fob.convoy_routes)
        self.assertNotIn(self.town.id, self.fob.stances)
        self.assertIn(self.field, self.fob.connected_points)  # still in the war
        self.assertIn(self.town, self.field.connected_points)  # the kept front
        self.assertIn(self.outpost, self.far.connected_points)  # a far front stays

    def test_keeps_a_front_with_no_way_behind_the_lines(self):
        self.assertEqual(links.merge_close_fronts(self.theater), [])
        self.assertIn(self.town, self.fob.connected_points)

    def test_distance(self):
        link(self.field, self.fob)
        self.assertEqual(links.merge_close_fronts(self.theater, 0), [])
        self.assertEqual(links.merge_close_fronts(self.theater, 5), [])
        self.assertEqual(links.merge_distance({}), links.MERGE_KM)
        self.assertEqual(links.merge_distance({links.MERGE_KEY: 0}), 0)
        self.assertEqual(links.merge_distance({links.MERGE_KEY: "no"}), links.MERGE_KM)


if __name__ == "__main__":
    unittest.main()
