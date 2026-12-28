"""The installed Retribution and pydcs know what the converter's campaigns use (the F-104G, the
airfields of DCS 2.9.32), and tools/update_retribution.py keeps a player's own files."""

import json
import tempfile
import unittest
from pathlib import Path

from converter import PYDCS_PINNED_COMMIT, RETRIBUTION_PINNED_COMMIT
from tools import update_retribution as ur

NEW_AIRFIELDS = {
    "germanycoldwar": (
        "Ahlhorn", "Ahlhorn Highway Strip", "Avno", "Baden-Soellingen", "Bremerhaven", "Bruchsal", "Finsterwalde",
        "Kluczewo", "Kolobrzeg-Bagicz", "Lahr", "Lolland-Falster", "Makowice", "Oldenburg", "Pattonville", "Phalsbourg",
        "Sjobo", "Sniatowo", "Strasbourg Entzeim", "Stuttgart", "Vaerlose"),
    "kola": ("Hasvik", "Honningsvag", "Vardo"),
}


class InstalledTest(unittest.TestCase):
    def test_f104g(self) -> None:
        from dcs.planes import plane_map

        self.assertIn("F-104G", plane_map)
        self.assertTrue((ur.RETRIBUTION / "resources" / "units" / "aircraft" / "F-104G.yaml").is_file())

    def test_new_airfields(self) -> None:
        import importlib

        for terrain, names in NEW_AIRFIELDS.items():
            module = importlib.import_module(f"dcs.terrain.{terrain}.airports")
            known = {v.name for v in vars(module).values() if isinstance(getattr(v, "name", None), str)}
            self.assertEqual(set(names) - known, set(), terrain)


class UpdateTest(unittest.TestCase):
    def folder(self, root: Path, name: str, commit: str, files: dict[str, str]) -> Path:
        folder = root / name
        for path, text in {"resources/gitsha": commit, **files}.items():
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_text(text, encoding="utf-8")
        return folder

    def test_problems(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good = self.folder(root, "good", RETRIBUTION_PINNED_COMMIT + "\n", {})
            old = self.folder(root, "old", "49e8067", {})
            site = root / "site"
            info = site / "pydcs-0.15.0.dist-info"
            info.mkdir(parents=True)
            (info / "direct_url.json").write_text(
                json.dumps({"vcs_info": {"commit_id": PYDCS_PINNED_COMMIT}}), encoding="utf-8")
            self.assertEqual(ur.problems(good, site), [])
            self.assertEqual(len(ur.problems(old, site)), 1)
            self.assertEqual(len(ur.problems(root / "missing", root / "missing")), 2)

    def test_own_files_are_kept(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old = self.folder(Path(tmp), "old", "a", {
                "resources/campaigns/mine.yaml": "mine", "resources/campaigns/mine.miz": "mine",
                "resources/campaigns/stock.yaml": "old stock", "resources/campaigns/notes.txt": "no campaign",
                "resources/factions/mine.json": "{}"})
            new = self.folder(Path(tmp), "new", "b", {
                "resources/campaigns/stock.yaml": "new stock", "resources/factions/stock.json": "{}"})
            self.assertEqual(ur.carry_over(old, new), ["campaigns/mine.miz", "campaigns/mine.yaml", "factions/mine.json"])
            self.assertEqual((new / "resources/campaigns/stock.yaml").read_text(encoding="utf-8"), "new stock")


if __name__ == "__main__":
    unittest.main()
