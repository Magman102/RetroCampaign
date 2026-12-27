"""Default secondary tasks (converter/squadron_defaults.py), on stand-in squadrons."""

from __future__ import annotations

import unittest

from converter import generate, squadron_defaults


class FakeSquadron:
    def __init__(self, name: str, primary, auto, capable) -> None:
        self.name = name
        self.primary_task = primary
        self.auto_assignable_mission_types = set(auto)
        self._capable = set(capable)
        self.aircraft = type("A", (), {"display_name": name})()

    def set_auto_assignable_mission_types(self, tasks) -> None:  # as Retribution's
        self.auto_assignable_mission_types = {t for t in tasks if t in self._capable}


class SquadronDefaultsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        generate.setup_retribution()

    def test_primary_only_squadrons_get_their_family(self) -> None:
        from game.ato.flighttype import FlightType as F

        jet = {F.SEAD, F.DEAD, F.STRIKE, F.BAI, F.SEAD_ESCORT, F.ESCORT, F.BARCAP}
        sead = FakeSquadron("Su-34", F.SEAD, {F.SEAD}, jet)
        cap = FakeSquadron("Su-30", F.BARCAP, {F.BARCAP}, jet)
        tanker = FakeSquadron("IL-78", F.REFUELING, {F.REFUELING}, {F.REFUELING})
        given = FakeSquadron("F-16", F.STRIKE, {F.STRIKE, F.ESCORT}, jet)
        wing = type("W", (), {"iter_squadrons": lambda self: iter([sead, cap, tanker, given])})()
        game = type("G", (), {})()
        game.blue = type("C", (), {"air_wing": type("W", (), {"iter_squadrons": lambda self: iter([])})()})()
        game.red = type("C", (), {"air_wing": wing})()
        lines = squadron_defaults.fill(game)
        self.assertEqual(sead.auto_assignable_mission_types, {F.SEAD, F.DEAD, F.STRIKE, F.BAI, F.SEAD_ESCORT})
        self.assertEqual(cap.auto_assignable_mission_types, {F.BARCAP, F.ESCORT})
        self.assertEqual(tanker.auto_assignable_mission_types, {F.REFUELING})  # support: unchanged
        self.assertEqual(given.auto_assignable_mission_types, {F.STRIKE, F.ESCORT})  # had a secondary
        self.assertEqual(len(lines), 2)


if __name__ == "__main__":
    unittest.main()
