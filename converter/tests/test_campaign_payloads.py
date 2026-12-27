"""Per-campaign loadouts (yaml `retrocampaign_payloads`): payload names and pylon tables."""
from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RETRIBUTION = ROOT / "dcs-retribution-dev"
if RETRIBUTION.is_dir() and str(RETRIBUTION) not in sys.path:
    sys.path.insert(0, str(RETRIBUTION))

from converter import payload_overrides as po  # noqa: E402


def _aircraft(type_id: str, name: str, pylons=(1, 2, 3)):
    unit = types.SimpleNamespace(id=type_id, pylons=set(pylons))
    return types.SimpleNamespace(dcs_unit_type=unit, variant_id=name, display_name=name, name=name)


def _task(name: str, value: str):
    return types.SimpleNamespace(name=name, value=value)


class CampaignTableTest(unittest.TestCase):
    def tearDown(self) -> None:
        po.set_campaign(None)

    def test_names_and_pylon_tables_are_taken(self) -> None:
        warnings: list[str] = []
        n = po.set_campaign({"F-100D": {"STRIKE": "Retribution Strike",
                                         "SEAD": {"3": "{X}", 5: "{Y}"}}}, warnings)
        self.assertEqual(n, 2)
        self.assertEqual(warnings, [])
        self.assertEqual(po.CAMPAIGN["F-100D"]["SEAD"], {3: "{X}", 5: "{Y}"})

    def test_bad_shapes_warn(self) -> None:
        warnings: list[str] = []
        self.assertEqual(po.set_campaign(["x"], warnings), 0)
        self.assertEqual(po.set_campaign({"A": "x", "B": {"CAS": {"zero": "{X}"}}}, warnings), 0)
        self.assertEqual(len(warnings), 3)

    def test_lookup_by_type_or_name_and_task_name_or_value(self) -> None:
        po.set_campaign({"F-4E-45MC": {"OCA/Runway": "a"}, "F-104G Starfighter": {"STRIKE": "b"}})
        self.assertEqual(po._campaign_wanted(_aircraft("F-4E-45MC", "x"), _task("OCA_RUNWAY", "OCA/Runway")), "a")
        self.assertEqual(po._campaign_wanted(_aircraft("F-104G", "F-104G Starfighter"), _task("STRIKE", "Strike")), "b")
        self.assertIsNone(po._campaign_wanted(_aircraft("F-104G", "y"), _task("STRIKE", "Strike")))

    def test_cleared_for_other_campaigns(self) -> None:
        po.set_campaign({"A": {"CAS": "x"}})
        po.set_campaign(None)
        self.assertEqual(po.CAMPAIGN, {})


@unittest.skipUnless(RETRIBUTION.is_dir(), "needs dcs-retribution-dev")
class InlineLoadoutTest(unittest.TestCase):
    def tearDown(self) -> None:
        po.set_campaign(None)

    def test_pylon_table_becomes_a_loadout_and_wins(self) -> None:
        po.set_campaign({"F-100D": {"SEAD": {3: "{GD_F100_TER_MK-82_Snakeye_x3}", 5: "{GD_F100_TER_MK-82_Snakeye_x3}"}}})
        warnings: list[str] = []
        default = object()
        out = po.loadout_for(_aircraft("F-100D", "F-100D Super Sabre", (1, 2, 3, 5, 6, 7)),
                             _task("SEAD", "SEAD"), default, warnings)
        self.assertIsNot(out, default)
        self.assertEqual(warnings, [])
        self.assertEqual({n: w.clsid for n, w in out.pylons.items()},
                         {3: "{GD_F100_TER_MK-82_Snakeye_x3}", 5: "{GD_F100_TER_MK-82_Snakeye_x3}"})

    def test_unknown_weapon_or_pylon_keeps_default(self) -> None:
        po.set_campaign({"F-100D": {"SEAD": {3: "{NO_SUCH_WEAPON}", 4: "{Mk82SNAKEYE}"}}})
        warnings: list[str] = []
        default = object()
        out = po.loadout_for(_aircraft("F-100D", "F-100D Super Sabre", (1, 2, 3, 5, 6, 7)),
                             _task("SEAD", "SEAD"), default, warnings)
        self.assertIs(out, default)
        self.assertEqual(len(warnings), 1)
        self.assertIn("pylon 4 not on the aircraft", warnings[0])
        self.assertIn("{NO_SUCH_WEAPON}", warnings[0])


if __name__ == "__main__":
    unittest.main()
