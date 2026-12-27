"""Campaign settings applied as Retribution's new-game wizard does (review A7).

Retribution's Settings needs its own pydcs fork to import, so a stand-in carries the
part of `Settings.deserialize_state_dict` (settings.py) the glue relies on: a number
for a timedelta field is minutes, text for an enum field is its member.
"""

from __future__ import annotations

import enum
from datetime import timedelta
from typing import Any

from converter.generate import CAMPAIGN_GENERATOR_KEYS, apply_campaign_settings


class Level(enum.Enum):
    EASY = "easy"
    HARD = "hard"


class FakeSettings:
    def __init__(self) -> None:
        self.desired_barcap_mission_duration = timedelta(minutes=60)
        self.difficulty = Level.EASY
        self.plugins = {"ctld": True, "skynet": False}
        self.player_income_multiplier = 1.0

    @staticmethod
    def deserialize_state_dict(state: dict[str, Any]) -> dict[str, Any]:
        s = FakeSettings()
        for key, value in list(state.items()):
            default = s.__dict__.get(key)
            if isinstance(default, enum.Enum) and isinstance(value, str):
                state[key] = type(default)[value.split(".")[-1]] if "." in value else type(default)(value)
            elif isinstance(default, timedelta) and isinstance(value, int):
                state[key] = timedelta(minutes=value)
        return state


def test_campaign_settings_follow_the_wizard() -> None:
    settings = FakeSettings()
    campaign = {
        "desired_barcap_mission_duration": 45,
        "difficulty": "Level.HARD",
        "plugins": {"skynet": True},
        "no_carrier": True,
        "squadron_start_full": False,
        "f9f_panther": True,
        "a4_skyhawk": False,
        "not_a_field": 3,
    }
    original = dict(campaign)
    generator, mods, ignored = apply_campaign_settings(settings, campaign, {"f9f_panther", "a4_skyhawk"})
    assert settings.desired_barcap_mission_duration == timedelta(minutes=45)
    assert settings.difficulty is Level.HARD
    assert settings.plugins == {"ctld": True, "skynet": True}  # merged, not replaced
    assert generator == {"no_carrier": True, "squadrons_start_full": False}
    assert set(generator) <= set(CAMPAIGN_GENERATOR_KEYS.values())
    assert mods == {"f9f_panther"}
    assert ignored == ["not_a_field"]
    assert campaign == original  # the campaign's own dict is left as it was
