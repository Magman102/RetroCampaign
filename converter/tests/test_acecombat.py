"""Ace Combat play style (converter/acecombat.py, runtime/acecombat/rc_acecombat.lua)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from lupa import lua51

from converter import acecombat

YAML = {
    "retrocampaign_style": "ace_combat",
    "retrocampaign_ace_combat": {
        "loadouts": [
            {"name": "Standard", "msl_per_missile": 10, "sp_per_store": 4, "rkt_per_rocket": 2, "min_msl": 24},
            {"name": "Ace", "msl_per_missile": 2, "sp_per_store": 1, "min_msl": 4, "colour": "red"},
        ],
        "default_loadout": "Standard",
        "low_reminder_seconds": 300,
        "bogus": 1,
        "rearm": "sometimes",
    },
    "retrocampaign_story": {"title": "Ace Combat - Test", "prologue": "Long ago.", "blue": "Blue lore.",
                            "red": "Red lore."},
}

# A minimal DCS: one player F-15C with 4 AAMs, 2 bombs and a gun; events are fed by hand.
# Menu commands are recorded by name so a test can "press" them.
STUB = r"""
env = { info = function(t) LOG[#LOG + 1] = t end }
LOG, MSG, CMD = {}, {}, {}
Weapon = { Category = { SHELL = 0, MISSILE = 1, ROCKET = 2, BOMB = 3, TORPEDO = 4 },
           MissileCategory = { AAM = 1, SAM = 2, BM = 3, ANTI_SHIP = 4, CRUISE = 5, OTHER = 6 } }
world = { event = { S_EVENT_SHOT = 1, S_EVENT_HIT = 2, S_EVENT_TAKEOFF = 3, S_EVENT_LAND = 4, S_EVENT_CRASH = 5,
                    S_EVENT_EJECTION = 6, S_EVENT_PILOT_DEAD = 9, S_EVENT_BIRTH = 15, S_EVENT_PLAYER_ENTER_UNIT = 20,
                    S_EVENT_PLAYER_LEAVE_UNIT = 21, S_EVENT_KILL = 28, S_EVENT_UNIT_LOST = 30 },
          addEventHandler = function(h) HANDLER = h end }
NOW, JOBS = 0, {}
timer = { getTime = function() return NOW end,
          scheduleFunction = function(f, a, t) JOBS[#JOBS + 1] = { f = f, a = a, t = t } end }
function RUN(t) NOW = t; local due = JOBS; JOBS = {}; for _, j in ipairs(due) do
  if j.t <= t then local nxt = j.f(j.a, t); if nxt then JOBS[#JOBS + 1] = { f = j.f, a = j.a, t = nxt } end
  else JOBS[#JOBS + 1] = j end end end
trigger = { action = { outTextForGroup = function(g, text) MSG[#MSG + 1] = text end } }
AIRBASE = { getPoint = function() return { x = 0, y = 0, z = 0 } end }
coalition = { side = { RED = 1, BLUE = 2 }, getPlayers = function() return {} end,
              getAirbases = function() return { AIRBASE } end }
missionCommands = { addSubMenuForGroup = function(g, name) return { name } end,
                    addCommandForGroup = function(g, name, path, f, arg) CMD[name] = function() f(arg) end end }
local ammo = {
  { count = 4, desc = { category = 1, missileCategory = 1, displayName = "AIM-120C" } },
  { count = 2, desc = { category = 3, displayName = "GBU-12" } },
  { count = 940, desc = { category = 0, displayName = "M61" } },
}
AIR = false
UNIT = { getPlayerName = function() return "Kingfisher" end, getName = function() return "Halcyon 1" end,
         getID = function() return 11 end, getCoalition = function() return 2 end, isExist = function() return true end,
         inAir = function() return AIR end, getPoint = function() return { x = 100, y = 0, z = 100 } end,
         getGroup = function() return { getID = function() return 7 end } end, getAmmo = function() return ammo end }
Unit = { getByName = function() return UNIT end }
function WEAPON(cat, mcat) local w = { destroyed = false }
  w.getDesc = function() return { category = cat, missileCategory = mcat, displayName = "x" } end
  w.destroy = function() w.destroyed = true end
  return w end
function SHOOT(n, cat, mcat) for i = 1, n do HANDLER:onEvent({ id = 1, initiator = UNIT, weapon = WEAPON(cat, mcat) }) end end
BASE = { getCoalition = function() return 2 end }
function COUNT(pattern) local n = 0; for _, m in ipairs(MSG) do if string.find(m, pattern, 1, true) then n = n + 1 end end; return n end
"""


class AceCombatYamlTest(unittest.TestCase):
    def test_from_campaign(self) -> None:
        warnings: list[str] = []
        ace = acecombat.from_campaign(YAML, warnings)
        cfg = ace["config"]
        self.assertEqual(ace["style"], "ace_combat")
        self.assertEqual(cfg["lowReminder"], 300)
        self.assertEqual(cfg["defaultLoadout"], 1)
        self.assertEqual([p["name"] for p in cfg["loadouts"]], ["Standard", "Ace"])
        self.assertEqual(cfg["loadouts"][1], {"name": "Ace", "mslPerMissile": 2, "spPerStore": 1, "minMsl": 4})
        self.assertEqual(len(warnings), 3)  # bogus key, bad rearm choice, unknown loadout key
        self.assertEqual(ace["story"]["blue"], "Blue lore.")

    def test_old_empty_option_is_gone(self) -> None:
        warnings: list[str] = []
        cfg = acecombat.config({"empty": "enforce"}, warnings)
        self.assertNotIn("empty", cfg)
        self.assertTrue(warnings)

    def test_other_campaigns_untouched(self) -> None:
        self.assertIsNone(acecombat.from_campaign({}))
        self.assertIsNone(acecombat.from_campaign({"retrocampaign_personality": {"blue": "airland"}}))
        warnings: list[str] = []
        self.assertIsNone(acecombat.from_campaign({"retrocampaign_style": "top_gun"}, warnings))
        self.assertTrue(warnings)

    def test_briefing_sides_get_their_own_lore(self) -> None:
        ace = acecombat.from_campaign(YAML)
        out = acecombat.briefing({"description": "SITUATION", "blue": "COMMS BLUE", "red": "COMMS RED"}, ace)
        self.assertTrue(out["description"].startswith("ACE COMBAT - TEST"))
        self.assertIn("Long ago.", out["description"])
        self.assertIn("SITUATION", out["description"])
        self.assertIn("Blue lore.", out["blue"])
        self.assertNotIn("Red lore.", out["blue"])
        self.assertIn("Red lore.", out["red"])
        self.assertNotIn("Blue lore.", out["red"])
        self.assertIn("every\n  5 minutes", out["red"])
        self.assertIn("Ace: MSL x2", out["blue"])
        self.assertTrue(out["blue"].rstrip().endswith("COMMS BLUE"))

    def test_briefing_lists_built_in_loadouts(self) -> None:
        text = acecombat.mode_text(acecombat.forced("ace_combat"))
        for name in ("Standard", "Missile carrier", "Strike package", "Ace (light)"):
            self.assertIn(name, text)


class AceCombatLuaTest(unittest.TestCase):
    def setUp(self, data: dict | None = None) -> None:
        ace = acecombat.from_campaign(data or YAML)
        with tempfile.TemporaryDirectory() as tmp:
            script = acecombat.write_script(ace, Path(tmp)).read_text(encoding="utf-8")
        self.lua = lua51.LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUB)
        self.lua.execute(script)
        self.lua.execute("HANDLER:onEvent({ id = 15, initiator = UNIT }); RUN(2)")

    def ev(self, code: str) -> None:
        self.lua.execute(code)

    def left(self, slot: str) -> int:
        return self.lua.eval(f"RC_ACE.pilots['Halcyon 1'].left.{slot}")

    def last(self) -> str:
        return self.lua.eval("MSG[#MSG]")

    def count(self, text: str) -> int:
        return self.lua.eval(f"COUNT({text!r})")

    def test_magazines_from_loadout(self) -> None:
        self.assertEqual(self.left("msl"), 40)  # 4 AAMs x 10, over the minimum 24
        self.assertEqual(self.left("sp"), 8)  # 2 bombs x 4
        self.assertIn("ACE COMBAT MODE", self.lua.eval("MSG[1]"))

    def test_counter_every_five_minutes_when_changed(self) -> None:
        before = self.lua.eval("#MSG")
        self.ev("SHOOT(1, 1, 1); SHOOT(1, 3)")
        self.assertEqual(self.left("msl"), 39)
        self.assertEqual(self.left("sp"), 7)
        self.assertEqual(self.lua.eval("#MSG"), before)  # nothing after a shot
        self.ev("RUN(150)")
        self.assertEqual(self.lua.eval("#MSG"), before)  # not before 5 minutes
        self.ev("RUN(310)")
        self.assertIn("MSL  39", self.last())
        self.assertIn("SP x 7", self.last().replace("SP GBU-12", "SP x"))
        self.assertNotIn("GUN", self.last())  # the gun is not counted
        shown = self.lua.eval("#MSG")
        self.ev("RUN(640)")
        self.assertEqual(self.lua.eval("#MSG"), shown)  # no change: no repeat

    def test_empty_never_removes_weapons(self) -> None:
        self.ev("RC_ACE.pilots['Halcyon 1'].left.msl = 0; W = WEAPON(1, 1); "
                "HANDLER:onEvent({ id = 1, initiator = UNIT, weapon = W })")
        self.assertFalse(self.lua.eval("W.destroyed"))
        self.assertEqual(self.left("msl"), 0)

    def test_low_called_at_once_then_every_five_minutes(self) -> None:
        self.ev("AIR = true; SHOOT(30, 1, 1)")  # 40 -> 10: low at 10 (25 %)
        self.assertEqual(self.count("MISSILES LOW"), 1)
        self.ev("RUN(100); RUN(200)")
        self.assertEqual(self.count("MISSILES LOW"), 1)  # not again within 5 minutes
        self.ev("SHOOT(10, 1, 1)")  # the last one: MSL EMPTY at once
        self.assertEqual(self.count("MSL EMPTY"), 1)
        self.ev("RUN(240); RUN(470)")
        self.assertEqual(self.count("MSL EMPTY"), 1)
        self.ev("RUN(560)")  # 5 min after the empty call
        self.assertEqual(self.count("MSL EMPTY"), 2)
        self.ev("HANDLER:onEvent({ id = 4, initiator = UNIT, place = BASE }); RUN(1200)")
        self.assertEqual(self.left("msl"), 40)
        self.assertEqual(self.count("MSL EMPTY"), 2)  # resupplied: reminders stop

    def test_messages_can_be_switched_off_but_not_ammo_low(self) -> None:
        self.assertIsNone(self.lua.eval("CMD['HIT / DESTROYED calls on/off']"))
        self.ev("CMD['Counter every 5 minutes on/off'](); CMD['Resupply and status messages on/off']()")
        before = self.lua.eval("#MSG")
        self.ev("SHOOT(5, 1, 1); RUN(400)")
        self.ev("HANDLER:onEvent({ id = 4, initiator = UNIT, place = BASE })")
        self.assertEqual(self.lua.eval("#MSG"), before)  # 5-minute counter, resupply: silent
        self.ev("AIR = true; SHOOT(30, 1, 1)")
        self.assertEqual(self.count("MISSILES LOW"), 1)  # AMMO LOW still shows
        self.ev("CMD['Ammo counter']()")
        self.assertIn("MSL", self.last())  # asking still answers

    def test_loadout_presets(self) -> None:
        self.ev("CMD['Ace (MSL x2, SP x1)']()")  # on the ground near an own base
        self.assertEqual(self.left("msl"), 8)  # 4 x 2, over the minimum 4
        self.assertEqual(self.left("sp"), 2)
        self.assertIn("LOADOUT: Ace", self.last())
        self.ev("AIR = true; CMD['Standard (MSL x10, SP x4)']()")  # in the air: at the next resupply
        self.assertEqual(self.left("msl"), 8)
        self.assertIn("next resupply", self.last())
        self.ev("HANDLER:onEvent({ id = 4, initiator = UNIT, place = BASE })")
        self.assertEqual(self.left("msl"), 40)

    def test_built_in_loadouts_without_yaml(self) -> None:
        self.setUp({"retrocampaign_style": "ace_combat"})
        self.assertEqual(self.left("msl"), 32)  # Standard: 4 x 8
        for name in ("Missile carrier (MSL x12, SP x2)", "Strike package (MSL x4, SP x8)", "Ace (light) (MSL x3, SP x2)"):
            self.assertTrue(self.lua.eval(f"CMD[{name!r}] ~= nil"), name)

    def test_no_hit_or_kill_calls(self) -> None:
        before = self.lua.eval("#MSG")
        self.ev("T = { getCoalition = function() return 1 end, getTypeName = function() return 'Su-27' end }; "
                "HANDLER:onEvent({ id = 2, initiator = UNIT, target = T }); "
                "HANDLER:onEvent({ id = 28, initiator = UNIT, target = T })")
        self.assertEqual(self.lua.eval("#MSG"), before)

    def test_ai_shots_ignored(self) -> None:
        self.ev("AI = { getPlayerName = function() return nil end, getName = function() return 'AI 1' end }; "
                "W = WEAPON(1, 1); HANDLER:onEvent({ id = 1, initiator = AI, weapon = W })")
        self.assertFalse(self.lua.eval("W.destroyed"))
        self.assertEqual(self.left("msl"), 40)


# AI units as DCS makes them: objects whose methods come from the Unit class table, so the
# script's Unit.getAmmo wrapper applies. DCS's real getAmmo (unlimited weapons) never drops.
AI_STUB = r"""
world.event.S_EVENT_SHOOTING_START, world.event.S_EVENT_SHOOTING_END, world.event.S_EVENT_DEAD = 23, 24, 8
function Unit.getAmmo(self) return self._ammo end
function Unit.getName(self) return self._name end
function Unit.getPlayerName(self) return nil end
function Unit.getDesc(self) return { category = self._cat } end
function Unit.isExist(self) return true end
function AIUNIT(name, cat, ammo) return setmetatable({ _name = name, _cat = cat, _ammo = ammo }, { __index = Unit }) end
FIGHTER = AIUNIT("Vargr 1", 0, {
  { count = 2, desc = { category = 1, missileCategory = 1, typeName = "R-27R" } },
  { count = 150, desc = { category = 0, typeName = "GSh-30" } },
})
function AISHOOT(u, typeName, cat, mcat) local w = { destroyed = false }
  w.getDesc = function() return { category = cat, missileCategory = mcat, typeName = typeName } end
  w.destroy = function() w.destroyed = true end
  HANDLER:onEvent({ id = 1, initiator = u, weapon = w }); return w end
RTB = {}
FLIGHTGROUP = { onafterOutOfMissilesAA = function(self) ORIG = true end }
function FG(start, unit) return { isAI = true, ammo = start, homebase = "Shayrat",
  GetAmmoTot = function(self) local t = { MissilesAA = 0, Bombs = 0, MissilesAG = 0, Rockets = 0 }
    for _, a in ipairs(unit:getAmmo()) do
      if a.desc.category == 1 and a.desc.missileCategory == 1 then t.MissilesAA = t.MissilesAA + a.count
      elseif a.desc.category == 3 then t.Bombs = t.Bombs + a.count end end
    return t end,
  __RTB = function(self, delay, base) RTB[#RTB + 1] = base end } end
"""


class AceCombatAiTest(unittest.TestCase):
    def setUp(self) -> None:
        ace = acecombat.from_campaign(YAML)
        with tempfile.TemporaryDirectory() as tmp:
            script = acecombat.write_script(ace, Path(tmp)).read_text(encoding="utf-8")
        self.lua = lua51.LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUB)
        self.lua.execute(AI_STUB)
        self.lua.execute(script)

    def aam(self) -> int:
        return self.lua.eval("(function() local n = 0; for _, a in ipairs(FIGHTER:getAmmo()) do "
                             "if a.desc.category == 1 then n = n + a.count end end; return n end)()")

    def test_ai_ammo_drops_with_each_shot(self) -> None:
        self.assertEqual(self.aam(), 2)
        self.lua.execute("AISHOOT(FIGHTER, 'R-27R', 1, 1)")
        self.assertEqual(self.aam(), 1)
        self.lua.execute("AISHOOT(FIGHTER, 'R-27R', 1, 1)")
        self.assertEqual(self.aam(), 0)  # the entry is gone, as DCS reports an empty pylon

    def test_no_weapon_is_ever_removed(self) -> None:
        self.lua.execute("W1 = AISHOOT(FIGHTER, 'R-27R', 1, 1); W2 = AISHOOT(FIGHTER, 'R-27R', 1, 1); "
                         "W3 = AISHOOT(FIGHTER, 'R-27R', 1, 1)")
        for w in ("W1", "W2", "W3"):
            self.assertFalse(self.lua.eval(f"{w}.destroyed"))
        self.assertEqual(self.aam(), 0)  # the count stops at zero

    def test_gun_rounds_estimated_from_trigger_time(self) -> None:
        self.lua.execute("NOW = 10; HANDLER:onEvent({ id = world.event.S_EVENT_SHOOTING_START or 23, initiator = FIGHTER })")
        self.lua.execute("NOW = 12; HANDLER:onEvent({ id = world.event.S_EVENT_SHOOTING_END or 24, initiator = FIGHTER })")
        gun = self.lua.eval("(function() for _, a in ipairs(FIGHTER:getAmmo()) do "
                            "if a.desc.category == 0 then return a.count end end; return 0 end)()")
        self.assertEqual(gun, 50)  # 150 - 2 s x 50 rounds/s

    def test_fighter_goes_home_when_missiles_are_gone(self) -> None:
        self.lua.execute("F = FG({ MissilesAA = 2, Bombs = 0, MissilesAG = 0, Rockets = 0 }, FIGHTER)")
        self.lua.execute("FLIGHTGROUP.onafterOutOfMissilesAA(F)")
        self.assertEqual(self.lua.eval("#RTB"), 0)  # still has its missiles
        self.lua.execute("AISHOOT(FIGHTER, 'R-27R', 1, 1); AISHOOT(FIGHTER, 'R-27R', 1, 1); "
                         "FLIGHTGROUP.onafterOutOfMissilesAA(F)")
        self.assertEqual(self.lua.eval("RTB[1]"), "Shayrat")
        self.lua.execute("FLIGHTGROUP.onafterOutOfMissilesAA(F)")
        self.assertEqual(self.lua.eval("#RTB"), 1)  # only once

    def test_striker_keeps_going_while_it_has_bombs(self) -> None:
        self.lua.execute("STRIKER = AIUNIT('Hammer 1', 0, { "
                         "{ count = 2, desc = { category = 1, missileCategory = 1, typeName = 'R-73' } }, "
                         "{ count = 4, desc = { category = 3, typeName = 'FAB-500' } } }); "
                         "S = FG({ MissilesAA = 2, Bombs = 4, MissilesAG = 0, Rockets = 0 }, STRIKER); "
                         "AISHOOT(STRIKER, 'R-73', 1, 1); AISHOOT(STRIKER, 'R-73', 1, 1); "
                         "FLIGHTGROUP.onafterOutOfMissilesAA(S)")
        self.assertEqual(self.lua.eval("#RTB"), 0)
        self.assertTrue(self.lua.eval("ORIG"))  # MOOSE's own handler still runs
        self.lua.execute("for i = 1, 4 do AISHOOT(STRIKER, 'FAB-500', 3) end; FLIGHTGROUP.onafterOutOfBombs(S)")
        self.assertEqual(self.lua.eval("#RTB"), 1)

    def test_players_are_not_counted(self) -> None:
        self.lua.execute("HANDLER:onEvent({ id = 15, initiator = UNIT }); RUN(2); SHOOT(3, 1, 1)")
        self.assertEqual(self.lua.eval("#UNIT.getAmmo()"), 3)  # the player's real rack is untouched
        self.assertIsNone(self.lua.eval("RC_ACE.ai['Halcyon 1']"))

    def test_ai_landing_rearms(self) -> None:
        self.lua.execute("AISHOOT(FIGHTER, 'R-27R', 1, 1); HANDLER:onEvent({ id = 4, initiator = FIGHTER })")
        self.assertEqual(self.aam(), 2)



AI_ONLY = {"retrocampaign_style": "ace_combat", "retrocampaign_ace_combat": {"ai_only": True},
           "retrocampaign_story": YAML["retrocampaign_story"]}


class AceCombatAiOnlyTest(unittest.TestCase):
    """`ai_only: true`: AI flights go home when out of weapons; nothing else of the style."""

    def setUp(self) -> None:
        self.ace = acecombat.from_campaign(AI_ONLY)
        with tempfile.TemporaryDirectory() as tmp:
            self.script = acecombat.write_script(self.ace, Path(tmp)).read_text(encoding="utf-8")
        self.lua = lua51.LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUB)
        self.lua.execute(AI_STUB)
        self.lua.execute("GETAMMO = Unit.getAmmo")
        self.lua.execute(self.script)

    def test_option(self) -> None:
        self.assertTrue(acecombat.ai_only(self.ace))
        self.assertFalse(acecombat.ai_only(acecombat.from_campaign(YAML)))
        self.assertFalse(acecombat.ai_only(acecombat.forced("ace_combat")))
        self.assertFalse(acecombat.ai_only(None))

    def test_player_options_are_dropped_with_a_warning(self) -> None:
        warnings: list[str] = []
        cfg = acecombat.config({"ai_only": True, "loadouts": [{"name": "X"}], "low_reminder_seconds": 60}, warnings)
        self.assertEqual(cfg, {"aiOnly": True})
        self.assertEqual(len(warnings), 1)
        self.assertIn("loadouts, low_reminder_seconds", warnings[0])

    def test_nothing_for_players(self) -> None:
        self.assertIsNone(self.lua.eval("HANDLER"))  # no event handler
        self.assertEqual(self.lua.eval("#JOBS"), 0)  # no timers
        self.assertEqual(self.lua.eval("#MSG"), 0)
        self.assertIsNone(self.lua.eval("next(CMD)"))  # no F10 menu
        self.assertIsNone(self.lua.eval("RC_ACE.pilots"))
        self.assertNotIn("addSubMenuForGroup", self.script)

    def test_ammo_is_dcs_own_count(self) -> None:
        self.assertTrue(self.lua.eval("Unit.getAmmo == GETAMMO"))  # not wrapped: no shot counted twice

    def test_fighter_goes_home_on_its_last_missile(self) -> None:
        self.lua.execute("F = FG({ MissilesAA = 2, Bombs = 0, MissilesAG = 0, Rockets = 0 }, FIGHTER)")
        self.lua.execute("FIGHTER._ammo[1].count = 1; FLIGHTGROUP.onafterOutOfMissilesAA(F)")
        self.assertEqual(self.lua.eval("#RTB"), 0)  # one left: it stays
        self.lua.execute("table.remove(FIGHTER._ammo, 1); FLIGHTGROUP.onafterOutOfMissilesAA(F)")
        self.assertEqual(self.lua.eval("RTB[1]"), "Shayrat")
        self.assertEqual(self.lua.eval("RC_ACE.stats.aiHome"), 1)

    def test_striker_stays_while_it_has_bombs(self) -> None:
        self.lua.execute("S1 = AIUNIT('Hammer 1', 0, { { count = 4, desc = { category = 3, typeName = 'FAB-500' } } }); "
                         "S = FG({ MissilesAA = 2, Bombs = 4, MissilesAG = 0, Rockets = 0 }, S1); "
                         "FLIGHTGROUP.onafterOutOfMissilesAA(S)")
        self.assertEqual(self.lua.eval("#RTB"), 0)
        self.assertTrue(self.lua.eval("ORIG"))
        self.lua.execute("S1._ammo = {}; FLIGHTGROUP.onafterOutOfBombs(S)")
        self.assertEqual(self.lua.eval("#RTB"), 1)

    def test_player_flight_is_left_alone(self) -> None:
        self.lua.execute("F = FG({ MissilesAA = 2, Bombs = 0, MissilesAG = 0, Rockets = 0 }, FIGHTER); "
                         "F.isAI = false; FIGHTER._ammo = {}; FLIGHTGROUP.onafterOutOfMissilesAA(F)")
        self.assertEqual(self.lua.eval("#RTB"), 0)

    def test_briefing_has_the_story_but_no_mode_text(self) -> None:
        texts = {"description": "SITUATION", "blue": "COMMS BLUE", "red": "COMMS RED"}
        out = acecombat.briefing(texts, self.ace)
        self.assertIn("Blue lore.", out["blue"])
        self.assertNotIn("ACE COMBAT MODE", out["blue"] + out["red"])
        self.assertEqual(acecombat.briefing(texts, dict(self.ace, story={})), texts)


if __name__ == "__main__":
    unittest.main()
