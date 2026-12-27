"""Map preview: projection, Retribution's front position, and a full run when Lua is here."""

import shutil
import unittest
from pathlib import Path

from converter import geo, preview

ROOT = Path(__file__).resolve().parents[2]
BLACK_SEA = ROOT / "out" / "black_sea" / "RetroCampaign_Data.lua"


def _lua_available() -> bool:
    try:
        import lupa.lua51  # noqa: F401
        return True
    except ImportError:
        return bool(shutil.which("lua5.1") or shutil.which("lua"))


class GeoTest(unittest.TestCase):
    def test_anapa(self):
        # Anapa-Vityazevo in the black_sea data; the airfield is at about 45.00 N, 37.35 E.
        lat, lon = geo.converter_for("Caucasus")(-5412.41, 243128.82)
        self.assertAlmostEqual(lat, 45.0049, places=3)
        self.assertAlmostEqual(lon, 37.3478, places=3)

    def test_round_trip_every_terrain(self):
        for name, params in geo.TERRAINS.items():
            lon0 = params[0]
            lat = -51.7 if name == "Falklands" else 15.2 if name == "MarianaIslands" else 40.0
            for dlon in (-6, 0, 7):
                n, e = geo.ll_to_tm(lat, lon0 + dlon, params)
                la, lo = geo.tm_to_ll(n, e, params)
                self.assertAlmostEqual(la, lat, places=8, msg=name)
                self.assertAlmostEqual(lo, lon0 + dlon, places=8, msg=name)

    def test_unknown_terrain(self):
        with self.assertRaises(KeyError):
            geo.converter_for("NoSuchMap")


class FrontBarTest(unittest.TestCase):
    def test_position_along_route(self):
        route = [{"x": 0, "y": 0}, {"x": 1000, "y": 0}, {"x": 1000, "y": 1000}]
        bar = preview._front_bar(route, 1500, half=100)
        self.assertAlmostEqual(bar["pos"]["x"], 1000)
        self.assertAlmostEqual(bar["pos"]["y"], 500)
        self.assertAlmostEqual(abs(bar["bar"][0]["x"] - bar["bar"][1]["x"]), 200)

    def test_beyond_the_end_stays_on_the_route(self):
        bar = preview._front_bar([{"x": 0, "y": 0}, {"x": 10, "y": 0}], 99)
        self.assertAlmostEqual(bar["pos"]["x"], 10)


@unittest.skipUnless(_lua_available() and BLACK_SEA.is_file(), "no Lua 5.1 (lupa or lua5.1) or no test data")
class PreviewRunTest(unittest.TestCase):
    def test_black_sea(self):
        run = preview.run_runtime(BLACK_SEA, preview.BUILT_RUNTIME, 600)
        srv = run["server"]
        self.assertIsNone(srv.get("runError"))
        self.assertEqual(srv["errorCount"], 0, srv.get("errors"))
        self.assertGreaterEqual(len(srv["front"]["flot"]), 1)
        self.assertTrue(srv["marks"])
        view = preview.build_view(run)
        self.assertEqual(len(view["bases"]), 17)
        self.assertTrue(any(o.get("cls") == "LR" for o in view["objectives"]))
        lat, lon = view["server"]["flot"][0][0]
        self.assertTrue(42 < lat < 46 and 36 < lon < 47)  # the Sochi - Gudauta front
        for m in view["server"]["marks"]:
            self.assertTrue(m.get("center") or m.get("point") or m.get("points"), m)

    def test_page(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            out, summary = preview.make_preview(BLACK_SEA, Path(tmp) / "p.html", preview.BUILT_RUNTIME)
            html = out.read_text(encoding="utf-8")
            self.assertNotIn("/*PREVIEW_DATA*/null", html)
            self.assertIn("Caucasus - Black Sea", html)
            self.assertEqual(summary["fronts"], 1)


if __name__ == "__main__":
    unittest.main()
