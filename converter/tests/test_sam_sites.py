"""The campaign maker and DCS's prepared SAM sites (skill scripts/sam_emplacements.py, scenery.py,
layers.py): launcher pads painted on the terrain are found, nothing but air defence is planned on
them, and SAMs move onto them by the doctrine rules (owner, 2026-12-28: Ramtha Line used Syria's
prepared sites as FOBs and strike targets)."""

from __future__ import annotations

import json
import math
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / ".claude" / "skills" / "retribution-campaign-maker" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import layers  # noqa: E402
import sam_emplacements as se  # noqa: E402
import scenery  # noqa: E402

#: what the skill had planned on prepared sites in Ramtha Line: two FOBs, two "ammo bunkers"
RAMTHA = {"FOB Deraa": (32.63650, 36.18220), "FOB Izra": (32.81420, 36.35220),
          "Ammo Bunkers Kahil": (32.62964, 36.35572), "Ammo Bunkers Lajat": (32.99219, 36.34638)}


def disc(x: float, z: float, r: float, n: int = 16) -> tuple[list, list]:
    pts = [(x, z)] + [(x + r * math.cos(2 * math.pi * k / n), z + r * math.sin(2 * math.pi * k / n)) for k in range(n)]
    return pts, [(0, 1 + k, 1 + (k + 1) % n) for k in range(n)]


def ring(n: int, r: float) -> list[tuple[float, float]]:
    return [(r * math.cos(2 * math.pi * k / n), r * math.sin(2 * math.pi * k / n)) for k in range(n)]


class PaintedPads(unittest.TestCase):
    def test_only_round_patches_of_pad_size(self) -> None:
        pts, tri = [], []
        square = ([(500, 0), (543, 0), (543, 43), (500, 43)], [(0, 1, 2), (0, 2, 3)])
        for p, t in (disc(0, 0, 24.5), disc(200, 50, 24.5), disc(400, 0, 60), square):
            tri += [tuple(i + len(pts) for i in q) for q in t]
            pts += p
        got = sorted(se.circles(np.array(pts, float), np.array(tri)))
        self.assertEqual([(round(a), round(b)) for a, b in got], [(0, 0), (200, 50)])

    def test_whole_battery_sites(self) -> None:
        six = se.painted_site(ring(6, 75))
        self.assertTrue(six["proper"])
        self.assertEqual(len(six["launchers"]), 6)
        seven = se.painted_site(ring(6, 85) + [(2.0, 1.0)])  # the radar has a pad of its own
        self.assertEqual((seven["centre"], len(seven["launchers"])), ((2.0, 1.0), 6))
        self.assertFalse(se.painted_site(ring(3, 50))["proper"], "three pads: a part site")
        self.assertFalse(se.painted_site([(0, 60.0 * k) for k in range(5)])["proper"], "a row is no ring")


class SyriaData(unittest.TestCase):
    def test_ramtha_lines_fobs_and_targets_were_on_prepared_sites(self) -> None:
        for name, at in RAMTHA.items():
            got = se.pad_near("syria", *at)
            self.assertIsNotNone(got, name)
            self.assertEqual(len(got[1]["launchers"]), 6, name)

    def test_a_fob_keeps_its_compound_off_the_pads(self) -> None:
        fob = {"FOB": {"lat": 32.63826, "lon": 36.18206, "side": "red", "kind": "fob"}}  # 290 m from the middle
        S = {"theater": "syria", "bases": fob, "objs": []}
        self.assertEqual([n for n, _ in layers.site_squatters(S)], ["FOB"])

    def test_no_barracks_or_ammo_target_on_a_prepared_site(self) -> None:
        bases = json.loads((scenery.DATA / "military_Syria.json").read_text(encoding="utf-8"))["bases"]
        on = [b for b in bases if b["kind"] == "army base" and se.pad_near("syria", b["lat"], b["lon"], 150)]
        self.assertEqual(on, [])
        for name in ("Ammo Bunkers Kahil", "Ammo Bunkers Lajat"):
            self.assertEqual(scenery.nearby("syria", *RAMTHA[name], 0.33, "ammo"), [], name)
            self.assertTrue(scenery.nearby("syria", *RAMTHA[name], 0.33, "ammo", sam_sites=True), name)

    def test_the_converter_has_the_same_sites(self) -> None:
        conv = json.loads((REPO / "converter" / "data" / "emplacements" / "Syria.json").read_text(encoding="utf-8"))
        mine = [s for s in se.load_sites("syria") if se.is_proper(s) and not s.get("drawn")]
        self.assertEqual({(s["lat"], s["lon"]) for s in conv["sites"]}, {(s["lat"], s["lon"]) for s in mine})
        self.assertTrue(all(s.get("spots") or s["centre_pad"] and len(s["launchers"]) >= 4 for s in conv["sites"]))

    def test_the_template_missions_layout_where_it_stands_on_the_pads(self) -> None:
        by = {s.get("template"): s for s in se.load_sites("syria") if not s.get("drawn")}
        self.assertEqual(len([n for n in by if n]), 15)
        self.assertIn("RSAM-SA2-Sayqal-2", by)
        self.assertNotIn("RSAM-SA2-Latakia-2", by, "its launchers stand 100 m beside the pads")
        self.assertNotIn("RSAM-SA2-Dumayr-3", by, "its radar stands 530 m away")
        drawn = [s for s in se.load_sites("syria") if s.get("drawn")]
        self.assertEqual(len(drawn), 159)
        self.assertFalse({id(s) for s in drawn} & {id(s) for s in se.reserved_sites("syria")})


class SnapRules(unittest.TestCase):
    """layers.snap_plan on a flat stand-in map: red base at 33.5 N, blue at 32.0 N, front at 32.75 N."""

    def plan(self, sams, sites, extra=(), **kw):
        S = {"theater": "syria", "front_pts": [(32.75, 36.0)], "routes": [], "fronts": [], "roads": {},
             "bases": {"Red": {"lat": 33.5, "lon": 36.0, "side": "red", "kind": "airfield"},
                       "Blue": {"lat": 32.0, "lon": 36.0, "side": "blue", "kind": "airfield"}},
             "objs": [{"type": t, "name": n, "side": "red", "lat": la, "lon": lo, "fixed": fx}
                      for n, t, la, lo, fx in [*sams, *extra]]}
        rows = [{"lat": la, "lon": lo, "proper": True, "launchers": [[la, lo, 3]] * 6, "pads": [[la, lo]] * 6}
                for la, lo in sites]
        with mock.patch.object(se, "load_sites", return_value=rows):
            return {o["name"]: (s["lat"], s["lon"]) for o, s, _ in layers.snap_plan(S, **kw)}

    def test_moves_onto_the_nearest_free_site(self) -> None:
        self.assertEqual(self.plan([("A", "merad", 33.40, 36.00, False)], [(33.45, 36.00), (33.30, 36.00)]),
                         {"A": (33.45, 36.00)})

    def test_fixed_far_and_enemy_sites_are_left(self) -> None:
        self.assertEqual(self.plan([("A", "merad", 33.40, 36.0, True)], [(33.45, 36.0)]), {})
        self.assertEqual(self.plan([("A", "merad", 33.40, 36.0, False)], [(33.70, 36.0)]), {})
        self.assertEqual(self.plan([("A", "merad", 32.80, 36.0, False)], [(32.70, 36.0)]), {}, "blue ground")

    def test_keeps_spacing_and_the_distance_to_the_front(self) -> None:
        two = [("A", "merad", 33.40, 36.0, False), ("B", "merad", 33.55, 36.0, False)]
        self.assertEqual(self.plan(two, [(33.44, 36.0), (33.50, 36.0)]), {"A": (33.44, 36.0)},
                         "the second site is 7 km from A")
        self.assertEqual(self.plan([("A", "merad", 32.90, 36.0, False)], [(32.80, 36.0)]), {}, "6 km from the front")

    def test_pads_come_before_the_templates_sites(self) -> None:
        def rows(*items):
            return [{"lat": la, "lon": 36.0, "proper": True, "launchers": [[la, 36.0, 3]] * n, "drawn": bool(system),
                     "pads": [] if system else [[la, 36.0]] * n, "system": system} for la, system, n in items]

        S = {"theater": "syria", "front_pts": [], "roads": {}, "bases": {
                "Red": {"lat": 33.5, "lon": 36.0, "side": "red", "kind": "airfield"}},
             "objs": [{"type": "merad", "name": "A", "side": "red", "lat": 33.40, "lon": 36.0, "fixed": False,
                       "system": "SA-2/S-75"}]}
        for want, sites in ((33.48, rows((33.41, "SA-2", 6), (33.48, "", 6))),
                            (33.45, rows((33.41, "SA-3", 5), (33.45, "SA-2", 6))),
                            (None, rows((33.41, "SA-6", 3)))):
            with mock.patch.object(se, "load_sites", return_value=sites):
                self.assertEqual([s["lat"] for _, s, _ in layers.snap_plan(S)], [want] if want else [])

    def test_a_site_with_a_target_on_it_is_not_free(self) -> None:
        self.assertEqual(self.plan([("A", "merad", 33.40, 36.0, False)], [(33.45, 36.0)],
                                   extra=[("Depot", "ammo", 33.45, 36.0, False)]), {})


if __name__ == "__main__":
    unittest.main()
