"""Faction keys (converter/faction_keys.py): reading and checking the key, skill lookup."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from converter import faction_keys


ROOKIE = {
    "name": "Syria (test, rookie MiG-21s)",
    faction_keys.KEY: {
        "name": "Rookie MiG-21s",
        "extra_squadrons": [{"aircraft": ["MiG-21bis Fishbed-N"], "count": 2, "size": 12,
                             "primary": "BARCAP"}],
        "skill": {"MiG-21bis Fishbed-N": "Average"},
    },
}


def test_read_key_none_without_key():
    assert faction_keys.read_key({"name": "plain"}) is None
    assert faction_keys.read_key(None) is None


def test_read_key_checks_skill_and_squadrons():
    assert faction_keys.read_key(ROOKIE)["name"] == "Rookie MiG-21s"
    bad = {"name": "x", faction_keys.KEY: {"skill": {"MiG-21bis Fishbed-N": "Rookie"}}}
    with pytest.raises(ValueError):
        faction_keys.read_key(bad)
    bad = {"name": "x", faction_keys.KEY: {"extra_squadrons": [{"count": 2}]}}
    with pytest.raises(ValueError):
        faction_keys.read_key(bad)


def test_raw_faction_prefers_user_folder(tmp_path):
    ret = tmp_path / "ret"
    (ret / "resources" / "factions").mkdir(parents=True)
    (ret / "resources" / "factions" / "a.json").write_text(json.dumps({"name": "N", "v": 1}))
    user = tmp_path / "user"
    (user / "Retribution" / "Factions").mkdir(parents=True)
    (user / "Retribution" / "Factions" / "b.json").write_text(json.dumps({"name": "N", "v": 2}))
    assert faction_keys.raw_faction("N", {}, ret, user)["v"] == 2
    inline = {"recommended_enemy_faction": {"name": "M", "v": 3}}
    assert faction_keys.raw_faction("M", inline, ret, user)["v"] == 3
    assert faction_keys.raw_faction("missing", inline, ret, user) is None


def test_skill_for_matches_names_and_default():
    keys = {"red": {"skill": {"MiG-21bis Fishbed-N": "Average", "*": "High"}}}
    mig21 = SimpleNamespace(variant_id="MiG-21bis Fishbed-N", display_name="MiG-21bis",
                            dcs_unit_type=SimpleNamespace(id="MiG-21Bis"))
    mig23 = SimpleNamespace(variant_id="MiG-23MLD Flogger-K", display_name="MiG-23MLD",
                            dcs_unit_type=SimpleNamespace(id="MiG-23MLD"))
    assert faction_keys.skill_for(keys, "red", mig21) == "Average"
    assert faction_keys.skill_for(keys, "red", mig23) == "High"
    assert faction_keys.skill_for(keys, "blue", mig21) is None
    by_type = {"red": {"skill": {"MiG-21Bis": "Average"}}}
    assert faction_keys.skill_for(by_type, "red", mig21) == "Average"
    assert faction_keys.skill_for(by_type, "red", mig23) is None
