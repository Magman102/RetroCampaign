"""Unit ids of a converted mission stay clear of the maps' airbase ids."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from converter.miz import FIRST_UNIT_ID, MizWriter


class UnitIdTest(unittest.TestCase):
    def test_pads_never_share_an_airfield_id(self) -> None:
        from dcs.terrain import GermanyColdWar, Syria

        for terrain in (Syria(), GermanyColdWar()):
            with self.subTest(terrain.name):
                game = SimpleNamespace(theater=SimpleNamespace(terrain=terrain))
                writer = MizWriter(game, {"objectives": []})
                first = writer.m.next_unit_id()
                self.assertEqual(first, FIRST_UNIT_ID)
                self.assertGreater(first, 10 * max(a.id for a in terrain.airports.values()))


if __name__ == "__main__":
    unittest.main()
