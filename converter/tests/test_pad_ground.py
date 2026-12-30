"""The campaign maker's pad test (skill scripts/pad_ground.py): the same rule as the runtime's, and,
on a PC with DCS's Syria map, the same answers DCS gave in a real mission."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / ".claude" / "skills" / "retribution-campaign-maker" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import pad_ground  # noqa: E402
import pad_site  # noqa: E402

#: dcs.log, 2026-12-28, first flight of "Starfighters over Jordan": the pads' centre (DCS x, z), the
#: heading of their layout, and the first shift (m north, m east) DCS found good
FLIGHT = {
    "FOB Sabha": (-303932.6, 47879.4, 53.1, (0, 45)),
    "FOB Ramtha": (-270518.5, -1842.3, 90.0, (-15, 0)),
    "FOB Al-Qurayya": (-276489.0, 58151.0, 90.0, (0, -120)),
}


def shifts() -> list[tuple[int, int]]:
    """rc_dress FAR_PAD_SHIFTS: the order in which the runtime looks for better ground."""
    out = [(0, 0)]
    for d in (15, 30, 45, 60, 80, 100, 120, 150, 180, 210, 250, 300):
        out += [(d, 0), (-d, 0), (0, d), (0, -d), (d, d), (-d, d), (d, -d), (-d, -d)]
    return out


def plane(north: float, east: float) -> pad_ground.Ground:
    """A field rising `north` and `east` metres per metre."""
    p = [(-200.0, -200.0), (-200.0, 200.0), (200.0, 200.0), (200.0, -200.0)]
    v = np.array([[*q, 100 + q[0] * north + q[1] * east] for q in p])
    return pad_ground.Ground(np.array([v[[0, 1, 2]], v[[0, 2, 3]]]), np.array([1.0, 1.0]))


class RuleTest(unittest.TestCase):
    def test_same_numbers_as_the_runtime(self) -> None:
        config = (REPO / "runtime" / "src" / "rc_config.lua").read_text(encoding="utf-8")
        dress = (REPO / "runtime" / "src" / "rc_dress.lua").read_text(encoding="utf-8")
        self.assertEqual(float(re.search(r"maxSlopeRigid = ([\d.]+)", config)[1]), pad_ground.MAX_SLOPE)
        pad = re.search(r"SINGLE_HELIPAD = \{.*?size = \{ (\d+), (\d+) \}, rigid = true", dress)
        self.assertEqual((float(pad[1]), float(pad[2])), (2 * pad_ground.PAD_HALF_M,) * 2)

    def test_slope(self) -> None:
        self.assertAlmostEqual(pad_ground.slope(plane(0, 0), 0, 0, 30), 0.0)
        self.assertAlmostEqual(pad_ground.slope(plane(0.06, 0), 0, 0, 0), 0.06)
        self.assertAlmostEqual(pad_ground.slope(plane(0, 0.06), 0, 0, 0), 0.06)
        self.assertAlmostEqual(pad_ground.slope(plane(0.06, 0), 0, 0, 90), 0.06)

    def test_the_finest_ground_wins(self) -> None:
        coarse = np.array([[[-200, -200, 0], [-200, 200, 0], [200, 0, 0]]], float)
        fine = np.array([[[-20, -20, 7], [-20, 20, 7], [20, 0, 7]]], float)
        g = pad_ground.Ground(np.concatenate([coarse, fine]), np.array([0.001, 0.1]))
        self.assertEqual((g.height(0, 0), g.height(100, 0), g.height(500, 0)), (7.0, 0.0, None))

    def test_warning_names_the_bad_pads_only(self) -> None:
        good = {"slope": 0.02, "road_m": 80.0, "problems": pad_ground.judge(0.02, 80.0)}
        steep = {"slope": 0.071, "road_m": None, "problems": pad_ground.judge(0.071, None)}
        road = {"slope": 0.01, "road_m": 2.0, "problems": pad_ground.judge(0.01, 2.0)}
        self.assertEqual(pad_ground.summary([good, good])[1], "")
        warning = pad_ground.summary([good, steep, road])[1]
        self.assertIn("2 of 3 pads: pad 2 7.1% slope, pad 3 on a road", warning)
        self.assertIn("Not moved", warning)
        self.assertEqual(pad_ground.summary(None)[1], "")  # no DCS on this PC: nothing to say


class FlightLogTest(unittest.TestCase):
    """Every spot DCS tried before the one it reported is a refusal."""

    def test_same_answers_as_dcs(self) -> None:
        if pad_ground._tiles("Syria") is None:
            self.skipTest("DCS's Syria map is not on this PC")
        for fob, (x, z, heading, good) in FLIGHT.items():
            rows = pad_site._offsets(0.0, 0.0, heading, [(f, r) for f, r, _h in pad_site.LAYOUT])
            for shift in shifts():
                pads = [(x + shift[0] + dx, z + shift[1] + dz, heading) for dx, dz in rows]
                got = pad_ground.check_pads("Syria", pads)
                self.assertIsNotNone(got, "the map is here, but no ground was read")
                with self.subTest(fob=fob, shift=shift):
                    self.assertEqual(shift == good, not any(p["problems"] for p in got))
                if shift == good:
                    break


if __name__ == "__main__":
    unittest.main()
