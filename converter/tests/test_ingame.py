"""FOBs on DCS's own heliports and buildings (converter/ingame.py), without a game."""

from __future__ import annotations

import copy
import unittest
from types import SimpleNamespace

from converter import ingame
from converter.briefing import bases_line

ENTRY = {
    "heliport": "H FRG 04", "heliport_id": 56, "pads": 6,
    "zell": [[-88933.1, -659546.8, 105.0], [-89000.7, -659564.9, 105.0]],
    "supply": [-88886.9, -659475.9],
    "buildings": [
        {"type": "KASERNE_FRG_02", "role": "command", "id": "1", "x": -88801.4, "y": -660063.7},
        {"type": "KASERNE_FRG_01", "role": "barracks", "id": "2", "x": -88743.4, "y": -660085.1},
        {"type": "KASERNE_FRG_01", "role": "barracks", "id": "3", "x": -88786.8, "y": -660122.6},
    ],
}


def fob_data() -> dict:
    return {
        "meta": {"factions": {"blue": "NATO"}},
        "controlPoints": [
            {"id": "f1", "name": "FOB Schwarzenbek", "type": "fob", "owner": "blue", "pos": {"x": -88860.0, "y": -660060.0},
             "helipads": [{"kind": "invisible", "x": 1.0, "y": 2.0, "heading": 0.0, "rcName": "FOB Schwarzenbek Pad 1"}],
             "zellLaunchers": [{"type": "Zell", "x": 5.0, "y": 5.0, "heading": 0.0, "rcName": "old"}]},
            {"id": "a1", "name": "Lubeck", "type": "airbase", "owner": "blue", "dcsAirbaseId": 13,
             "pos": {"x": 0.0, "y": 0.0}},
        ],
        "objectives": [
            {"id": "o1", "cp": "f1", "category": "fob", "pos": {"x": 0.0, "y": 0.0}, "incomePerStatic": None, "income": None,
             "groups": [{"id": 1, "pos": {"x": 0.0, "y": 0.0}, "units": [{"id": 41, "kind": "static", "type": "Jerrycan"}]},
                        {"id": 2, "pos": {"x": 0.0, "y": 0.0}, "units": [{"id": 42, "kind": "static", "type": "Jerrycan"}]}]},
            {"id": "o2", "cp": "a1", "category": "fuel", "pos": {"x": 0.0, "y": 0.0},
             "groups": [{"id": 3, "units": [{"id": 77, "kind": "vehicle"}]}]},
        ],
    }


def terrain(**airports: SimpleNamespace) -> SimpleNamespace:
    heliport = SimpleNamespace(id=56, name="H FRG 04", parking_slots=[0] * 6, position=SimpleNamespace(x=-88846.9, y=-659675.9))
    return SimpleNamespace(airports={"H FRG 04": heliport, **airports})


class ParseTest(unittest.TestCase):
    def test_no_block_no_bases(self) -> None:
        warnings: list[str] = []
        self.assertEqual(ingame.parse(None, warnings), {})
        self.assertEqual(warnings, [])

    def test_bad_blocks_are_dropped_with_a_warning(self) -> None:
        warnings: list[str] = []
        self.assertEqual(ingame.parse([1], warnings), {})
        got = ingame.parse({"A": 3, "B": {"buildings": [{"type": "X"}]}, "C": {}}, warnings)
        self.assertEqual(got, {})
        self.assertEqual(len(warnings), 3)

    def test_only_heliport_fobs_keep_their_campaign_pads(self) -> None:
        bases = ingame.parse({"FOB  Schwarzenbek": ENTRY, "FOB Schwerin": {"buildings": ENTRY["buildings"]}}, [])
        self.assertEqual(ingame.heliport_fobs(bases), {"FOB Schwarzenbek"})


class ApplyTest(unittest.TestCase):
    def run_apply(self, entry: dict, data: dict | None = None, zell: bool = True, land=None):
        data = data or fob_data()
        warnings: list[str] = []
        done = ingame.apply(data, land or terrain(), ingame.parse({"FOB Schwarzenbek": entry}, warnings), zell, warnings)
        return data, done, warnings

    def test_the_heliport_is_the_fobs_only_pad(self) -> None:
        data, done, warnings = self.run_apply(ENTRY)
        cp = data["controlPoints"][0]
        self.assertEqual(warnings, [])
        self.assertEqual(done, [{"fob": "FOB Schwarzenbek", "heliport": "H FRG 04", "pads": 6, "buildings": 3}])
        # The runtime looks pads up by rcName as DCS airbases; no x/y: rc_dress leaves it alone.
        self.assertEqual(cp["helipads"], [{"kind": "ingame", "rcName": "H FRG 04", "spots": 6}])
        self.assertEqual(cp["ingameHeliport"]["id"], 56)
        self.assertNotIn("dcsAirbaseId", cp)  # still a FOB: no runway, no limited warehouse

    def test_launchers_and_warehouse_on_the_checked_ground(self) -> None:
        cp = self.run_apply(ENTRY)[0]["controlPoints"][0]
        self.assertEqual([(z["rcName"], z["x"], z["heading"]) for z in cp["zellLaunchers"]],
                         [("FOB Schwarzenbek F-104 ZELL", -88933.1, 105.0), ("FOB Schwarzenbek F-100 ZELL", -89000.7, 105.0)])
        self.assertEqual(cp["supplyAt"], {"x": -88886.9, "y": -659475.9})

    def test_no_zell_leaves_the_launchers_alone(self) -> None:
        cp = self.run_apply(ENTRY, zell=False)[0]["controlPoints"][0]
        self.assertEqual([z["rcName"] for z in cp["zellLaunchers"]], ["old"])

    def test_the_maps_buildings_are_the_fob_objective(self) -> None:
        data = self.run_apply(ENTRY)[0]
        fob, other = data["objectives"]
        self.assertEqual(len(fob["groups"]), 1)
        units = fob["groups"][0]["units"]
        self.assertEqual([u["kind"] for u in units], ["scenery"] * 3)
        self.assertEqual([u["name"] for u in units],
                         ["FOB Schwarzenbek Command Post", "FOB Schwarzenbek Barracks", "FOB Schwarzenbek Barracks 2"])
        self.assertEqual(units[0]["zone"]["pos"], {"x": -88801.4, "y": -660063.7})
        ids = [u["id"] for o in data["objectives"] for g in o["groups"] for u in g["units"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(u["id"] > 77 for u in units))
        self.assertEqual(other["groups"][0]["units"], [{"id": 77, "kind": "vehicle"}])

    def test_unknown_or_taken_heliport_keeps_the_campaign_pads(self) -> None:
        before = fob_data()["controlPoints"][0]["helipads"]
        for entry, land in ((dict(ENTRY, heliport="H FRG 99"), None),
                            (ENTRY, SimpleNamespace(airports={"H FRG 04": SimpleNamespace(id=13, name="H FRG 04")}))):
            data, done, warnings = self.run_apply(entry, land=land)
            self.assertEqual(data["controlPoints"][0]["helipads"], before)
            self.assertEqual(len(warnings), 1)
            self.assertIsNone(done[0]["heliport"])

    def test_extra_pads_are_placed_besides(self) -> None:
        cp = self.run_apply(dict(ENTRY, extra_pads=[[-88000.0, -659000.0, 90.0]]))[0]["controlPoints"][0]
        self.assertEqual([p["kind"] for p in cp["helipads"]], ["ingame", "single"])
        self.assertEqual(cp["helipads"][1]["rcName"], "FOB Schwarzenbek Pad 1")

    def test_a_spot_on_top_of_our_own_pads_is_not_used(self) -> None:
        # The converter may move its six pads after the campaign was built.
        data = fob_data()
        data["controlPoints"][0]["helipads"][0].update(x=-88886.0, y=-659476.0)
        entry = {"zell": [[-88890.0, -659480.0, 0.0], [-88960.0, -659480.0, 0.0]], "supply": ENTRY["supply"]}
        data, done, _ = self.run_apply(entry, data)
        self.assertEqual([z["rcName"] for z in data["controlPoints"][0]["zellLaunchers"]], ["old"])
        self.assertNotIn("supplyAt", data["controlPoints"][0])
        self.assertEqual(done, [])

    def test_a_campaign_without_the_block_is_untouched(self) -> None:
        data, want = fob_data(), fob_data()
        self.assertEqual(ingame.apply(data, terrain(), {}, True, []), [])
        self.assertEqual(data, want)

    def test_briefing_names_the_slots(self) -> None:
        data = self.run_apply(copy.deepcopy(ENTRY))[0]
        self.assertIn("FOB Schwarzenbek (slots at H FRG 04)", bases_line(data, "blue"))


class MizTest(unittest.TestCase):
    def writer(self, owner: str):
        import dcs
        from dcs.terrain import GermanyColdWar

        from converter.miz import MizWriter

        w = object.__new__(MizWriter)
        w.m = dcs.Mission(terrain=GermanyColdWar())
        w.warnings, w.limited_airbases, w.munitions = [], [], "unlimited"
        w.countries = {"blue": w.m.country("USA")}
        data = fob_data()
        data["controlPoints"] = data["controlPoints"][:1]
        data["controlPoints"][0]["owner"] = owner
        ingame.apply(data, w.m.terrain, ingame.parse({"FOB Schwarzenbek": ENTRY}, []), True, [])
        w.data = data
        w.setup_airports()
        return w

    def test_the_heliport_is_stocked_like_a_farp_and_no_pad_is_placed(self) -> None:
        w = self.writer("blue")
        heliport = w.m.terrain.airports["H FRG 04"]
        d = heliport.dict()
        self.assertEqual(str(d["coalition"]).lower(), "blue")
        self.assertTrue(d["dynamicSpawn"] and d["allowHotStart"])
        self.assertTrue(d["unlimitedFuel"] and d["unlimitedMunitions"] and d["unlimitedAircrafts"])
        self.assertEqual(w.ingame_heliports, 1)
        self.assertEqual(w.place_helipads(), 0)
        # The map's other airfields are neutral, stocked for the side that takes one with
        # CTLD (owner, 2026-12-29); its other heliports offer nothing.
        others = [a for a in w.m.terrain.airports.values() if a.id != heliport.id]
        for a in others:
            d = a.dict()
            self.assertEqual(str(d["coalition"]).lower(), "neutral", a.name)
            self.assertEqual(bool(d["dynamicSpawn"]), bool(a.runways), a.name)
            if a.runways:
                self.assertTrue(d["unlimitedAircrafts"] and not d["unlimitedFuel"], a.name)
        self.assertTrue(any(a.runways for a in others))

    def test_a_neutral_fobs_heliport_stays_neutral(self) -> None:
        w = self.writer("neutral")
        self.assertEqual(str(w.m.terrain.airports["H FRG 04"].dict()["coalition"]).lower(), "neutral")


if __name__ == "__main__":
    unittest.main()
