"""Per-campaign runtime settings (yaml `retrocampaign_runtime`) and their merge in rc_config."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from converter.__main__ import _campaign_runtime

ROOT = Path(__file__).resolve().parents[2]


class CampaignRuntimeTest(unittest.TestCase):
    def _yaml(self, text: str) -> Path:
        d = Path(tempfile.mkdtemp())
        p = d / "c.yaml"
        p.write_text(text, encoding="utf-8")
        return p

    def test_sections_are_read(self) -> None:
        p = self._yaml("name: x\nretrocampaign_runtime:\n  gci:\n    loneGuard: {enabled: true, soft: 2}\n")
        warnings: list[str] = []
        self.assertEqual(_campaign_runtime(ROOT, str(p), warnings),
                         {"gci": {"loneGuard": {"enabled": True, "soft": 2}}})
        self.assertEqual(warnings, [])

    def test_missing_or_bad_shape(self) -> None:
        warnings: list[str] = []
        self.assertEqual(_campaign_runtime(ROOT, str(self._yaml("name: x\n")), warnings), {})
        self.assertEqual(_campaign_runtime(ROOT, str(self._yaml("retrocampaign_runtime: [1, 2]\n")), warnings), {})
        self.assertEqual(len(warnings), 1)

    def test_merge_order_in_the_runtime(self) -> None:
        try:
            import lupa.lua51 as lua51
        except ImportError:
            self.skipTest("needs lupa")
        lua = lua51.LuaRuntime(unpack_returned_tuples=True)
        lua.execute("RC = {} RetroCampaignData = { meta = { runtimeConfig = { gci = { loneGuard = { enabled = true } }, "
                    "balance = { progression = { losing = 1 } } } } } "
                    "RetroCampaignConfig = { balance = { progression = { losing = 0.5 } } }")
        lua.execute((ROOT / "runtime" / "src" / "rc_config.lua").read_text(encoding="utf-8"))
        self.assertTrue(lua.eval("RC.config.gci.loneGuard.enabled"))
        self.assertEqual(lua.eval("RC.config.gci.loneGuard.soft"), 2)  # defaults kept
        self.assertEqual(lua.eval("RC.config.balance.progression.losing"), 0.5)  # the admin wins


if __name__ == "__main__":
    unittest.main()
