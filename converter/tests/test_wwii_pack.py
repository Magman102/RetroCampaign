"""No mission of ours needs the paid WWII Assets Pack (owner's dcs.log 2026-12-28: the
roadblocks' hedgehogs did not spawn, and Schnellboote turned into landing ships)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from converter import layouts
from converter.wwii_pack import TYPES

CAMPAIGNS = Path(__file__).resolve().parents[2] / "campaigns"

#: Retribution's names of the pack's units, as far as our factions have used them.
FACTION_NAMES = {"FH M2A1 105mm", 'Truck GMC "Jimmy" 6x6 Truck', "C-47 Dakota", "Boat Schnellboot type S130"}


class WwiiPackTest(unittest.TestCase):
    def test_the_dressing_has_none(self) -> None:
        _, types, _ = layouts.export()
        self.assertGreater(len(types), 20)
        self.assertEqual(sorted(set(types) & TYPES), [])
        self.assertEqual(sorted(set(layouts.SIZES) & TYPES), [])

    def test_our_factions_have_none(self) -> None:
        for path in sorted(CAMPAIGNS.glob("*/factions/*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            names = {n for v in data.values() if isinstance(v, list) for n in v if isinstance(n, str)}
            self.assertEqual(sorted(names & FACTION_NAMES), [], path.name)


if __name__ == "__main__":
    unittest.main()
