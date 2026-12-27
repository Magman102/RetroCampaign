"""Tests for the Lua 5.1 serializer and for a written data file (if one exists).

    .venv\\Scripts\\python.exe -m unittest discover converter\\tests
"""

from __future__ import annotations

import unittest
from pathlib import Path

from lupa import lua51

from converter import luaser

ROOT = Path(__file__).resolve().parent.parent.parent
FIXTURE = ROOT / "out" / "black_sea" / "RetroCampaign_Data.lua"


def load(text: str, name: str):
    lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    lua.execute(text)
    return lua, lua.globals()[name]


class LuaSerializerTest(unittest.TestCase):
    def test_round_trip(self) -> None:
        data = {
            "name": 'He said "hi"\\ \n tab\t',
            "end": 1,  # Lua keyword as a key
            "with space": True,
            "list": [1, 2.5, "x", False],
            "nested": {"a": {"b": [{"c": 1}]}},
            "dropped": None,
            "unicode": "Zürich – 北",
            7: "int key",
        }
        text, constants = luaser.dumps("T", data)
        lua, t = load(text, "T")
        self.assertEqual(t["name"], data["name"])
        self.assertEqual(t["end"], 1)
        self.assertIs(t["with space"], True)
        self.assertEqual(list(t["list"].values()), [1, 2.5, "x", False])
        self.assertEqual(t["nested"]["a"]["b"][1]["c"], 1)
        self.assertIsNone(t["dropped"])
        self.assertEqual(t["unicode"], data["unicode"])
        self.assertEqual(t[7], "int key")
        self.assertGreater(constants, 10)

    def test_rejects_bad_values(self) -> None:
        with self.assertRaises(ValueError):
            luaser.dumps("T", {"a": [1, None]})
        with self.assertRaises(ValueError):
            luaser.dumps("T", {"a": float("nan")})
        with self.assertRaises(TypeError):
            luaser.dumps("T", {"a": object()})
        with self.assertRaises(ValueError):
            luaser.dumps("not an identifier", {})


@unittest.skipUnless(FIXTURE.is_file(), "convert black_sea first")
class BlackSeaFixtureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lua, cls.data = load(FIXTURE.read_text(encoding="utf-8"), "RetroCampaignData")

    def test_shape(self) -> None:
        d = self.data
        self.assertEqual(d.meta.dataFormat, 1)
        self.assertEqual(len(d.controlPoints), 17)
        self.assertEqual(len(d.objectives), 217)
        self.assertEqual(len(d.frontLines), 1)
        # The country follows the faction chosen at conversion (USA, CJTF Blue, ...).
        blue, red = d.meta.sideCountry.blue.id, d.meta.sideCountry.red.id
        self.assertIsInstance(blue, int)
        self.assertIsInstance(red, int)
        self.assertNotEqual(blue, red)

    def test_names_are_unique_and_references_resolve(self) -> None:
        check = self.lua.eval(
            """
            function(d)
                local names, cps, objs, unitIds = {}, {}, {}, {}
                for _, cp in ipairs(d.controlPoints) do cps[cp.id] = cp end
                for _, o in ipairs(d.objectives) do
                    objs[o.id] = o
                    if not cps[o.cp] then return "objective without control point: " .. o.name end
                    for _, g in ipairs(o.groups) do
                        if names[g.rcName] then return "duplicate " .. g.rcName end
                        names[g.rcName] = true
                        for _, u in ipairs(g.units) do
                            -- (the save keys deaths by unit id: map buildings too)
                            if unitIds[u.id] then return "duplicate unit id " .. u.id .. " in " .. o.name end
                            unitIds[u.id] = true
                            if u.rcName then
                                if names[u.rcName] then return "duplicate " .. u.rcName end
                                names[u.rcName] = true
                            elseif u.kind ~= "scenery" then
                                return "unit without a DCS name in " .. o.name
                            end
                        end
                    end
                end
                for _, cp in ipairs(d.controlPoints) do
                    for _, id in ipairs(cp.objectives) do
                        if not objs[id] then return "dangling objective id at " .. cp.name end
                    end
                    for _, id in ipairs(cp.connected) do
                        if not cps[id] then return "dangling connection at " .. cp.name end
                    end
                    for other, route in pairs(cp.routes) do
                        if not d.network.routes[route] then return "missing route " .. route end
                    end
                end
                for _, o in ipairs(d.objectives) do
                    for _, g in ipairs(o.groups) do
                        local prefix = string.sub(g.rcName, 1, 7)
                        if prefix == "RC|SAM|" and not g.mantisType then return "SAM group MANTIS cannot identify: " .. g.rcName end
                        if o.kind == "ewr" and prefix ~= "RC|EWR|" then return "EWR without the EWR prefix: " .. g.rcName end
                    end
                end
                for _, s in ipairs(d.squadrons) do
                    if not cps[s.cp] then return "squadron without base: " .. s.name end
                    if not d.unitTypes.aircraft[s.aircraft] then return "unknown aircraft " .. s.aircraft end
                end
                return nil
            end
            """
        )
        self.assertIsNone(check(self.data))


if __name__ == "__main__":
    unittest.main()
