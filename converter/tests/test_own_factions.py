"""The converter's own factions (data/factions): offered in every list and used when
Retribution's folder has none of that name, or a broken file."""

import json

from converter import __main__ as cli
from converter import generate
from converter.generate import OWN_FACTIONS

NAMES = {"Modern NATO Stock", "Modern Russia Stock"}


def test_own_factions_are_whole():
    found = {}
    for path in OWN_FACTIONS.glob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        found[data["name"]] = data
    assert set(found) == NAMES
    for data in found.values():
        assert data["requirements"] == {}  # stock DCS units only
        for key in ("aircrafts", "awacs", "tankers", "frontline_units", "artillery_units", "air_defense_units",
                    "infantry_units", "logistics_units", "naval_units", "preset_groups", "carrier_names"):
            assert data[key], (data["name"], key)
            assert len(set(data[key])) == len(data[key])


def test_listed_without_and_despite_retributions_files(tmp_path, monkeypatch):
    # (not this PC's own custom factions, which count before both)
    monkeypatch.setattr(generate, "DEFAULT_USER_DIR", tmp_path / "user")
    folder = tmp_path / "resources" / "factions"
    folder.mkdir(parents=True)
    # (as on the owner's PC: that file holds unrelated text)
    (folder / "modern_nato_stock.json").write_text("not a faction", encoding="utf-8")
    assert NAMES <= {name for name, _, _ in cli._faction_list(tmp_path)}
    # A good file of the same name in Retribution's folder is the one that counts.
    (folder / "x.json").write_text(json.dumps({"name": "Modern Russia Stock", "country": "Russia"}), encoding="utf-8")
    notes = {name: note for name, _, note in cli._faction_list(tmp_path)}
    assert notes["Modern Russia Stock"] == "" and notes["Modern NATO Stock"] == "converter"
