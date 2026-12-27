"""The converter app: the command lines it builds, what it serves and refuses, and a map run."""

import json
import shutil
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from converter.app import server

ROOT = Path(__file__).resolve().parents[2]
BLACK_SEA = ROOT / "out" / "black_sea" / "RetroCampaign_Data.lua"


def _lua_available() -> bool:
    try:
        import lupa.lua51  # noqa: F401
        return True
    except ImportError:
        return bool(shutil.which("lua5.1") or shutil.which("lua"))


class BuildArgsTest(unittest.TestCase):
    def test_defaults_leave_switches_out(self):
        args = server.build_args({"campaign": "black_sea"}, {"weather": "campaign", "splash": "off"}, "convert")
        self.assertEqual(args, ["--campaign", "black_sea", "--preview"])

    def test_advanced_iads_both_ways(self):
        on = server.build_args({"campaign": "black_sea"}, {"advancedIads": True}, "convert")
        off = server.build_args({"campaign": "black_sea"}, {"advancedIads": False}, "convert")
        self.assertIn("--advanced-iads", on)
        self.assertIn("--no-advanced-iads", off)
        self.assertNotIn("--advanced-iads", off)

    def test_sam_revetments_on_unless_unticked(self):
        on = server.build_args({"campaign": "black_sea"}, {"samRevetments": True}, "convert")
        off = server.build_args({"campaign": "black_sea"}, {"samRevetments": False}, "convert")
        with tempfile.TemporaryDirectory() as d:  # (a save runs no generator: nothing to place)
            f = Path(d) / "x.retribution"
            f.write_bytes(b"")
            save = server.build_args({"save": str(f)}, {"samRevetments": False}, "convert")
        self.assertNotIn("--no-sam-emplacements", on)
        self.assertIn("--no-sam-emplacements", off)
        self.assertNotIn("--no-sam-emplacements", save)

    def test_sam_templates_on_unless_unticked(self):
        on = server.build_args({"campaign": "black_sea"}, {"samTemplates": True}, "convert")
        off = server.build_args({"campaign": "black_sea"}, {"samTemplates": False}, "convert")
        with tempfile.TemporaryDirectory() as d:  # (a save runs no generator: nothing to place)
            f = Path(d) / "x.retribution"
            f.write_bytes(b"")
            save = server.build_args({"save": str(f)}, {"samTemplates": False}, "convert")
        self.assertNotIn("--no-sam-templates", on)
        self.assertIn("--no-sam-templates", off)
        self.assertNotIn("--no-sam-templates", save)

    def test_preview_writes_no_mission(self):
        args = server.build_args({"campaign": "black_sea"}, {}, "preview")
        self.assertEqual(args[-2:], ["--preview", "--no-miz"])

    def test_options(self):
        args = server.build_args({"campaign": "black_sea"}, {
            "blue": "USA 2005", "red": "", "weather": "night rain", "splash": "ground", "sdb": True,
            "seed": 42, "blueBudget": "", "redBudget": 900, "startDate": "2005-06-01", "inverted": True,
            "noCarrier": False, "bluePersonality": "fires", "install": True, "munitions": "limited"}, "convert")
        joined = " ".join(args)
        for part in ("--blue USA 2005", "--weather NightRain", "--splash ground", "--sdb", "--seed 42",
                     "--red-budget 900", "--start-date 2005-06-01", "--inverted", "--blue-personality fires",
                     "--munitions limited", "--install"):
            self.assertIn(part, joined)
        self.assertNotIn("--red ", joined + " ")
        self.assertNotIn("--no-carrier", joined)
        self.assertNotIn("--blue-budget", joined)

    def test_play_style(self):
        self.assertNotIn("--style", server.build_args({"campaign": "black_sea"}, {"style": "campaign"}, "convert"))
        args = server.build_args({"campaign": "black_sea"}, {"style": "ace_combat"}, "convert")
        self.assertIn("--style ace_combat", " ".join(args))
        self.assertIn("--style normal", " ".join(server.build_args({"campaign": "x"}, {"style": "normal"}, "convert")))
        with self.assertRaises(ValueError):
            server.build_args({"campaign": "black_sea"}, {"style": "top_gun"}, "convert")

    def test_save_keeps_its_factions_and_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            save = Path(tmp) / "x.retribution"
            save.write_text("")
            args = server.build_args({"save": str(save)}, {"blue": "USA 2005", "startDate": "2005-01-01"}, "convert")
        self.assertEqual(args[:2], ["--save", str(save)])
        self.assertNotIn("--blue", args)
        self.assertNotIn("--start-date", args)

    def test_refuses_what_the_cli_does_not_take(self):
        with self.assertRaises(ValueError):
            server.build_args({"campaign": "black_sea"}, {"splash": "everything"}, "convert")
        with self.assertRaises(ValueError):
            server.build_args({"campaign": "--retribution=/x"}, {}, "convert")
        with self.assertRaises(ValueError):
            server.build_args({"save": "/etc/passwd"}, {}, "convert")
        with self.assertRaises(ValueError):
            server.build_args({}, {}, "convert")
        with self.assertRaises(ValueError):
            server.build_args({"campaign": "black_sea"}, {"weather": "sunny"}, "convert")
        with self.assertRaises(ValueError):
            server.build_args({"campaign": "black_sea"}, {}, "delete")
        # anything else the page might send is simply not a switch
        args = server.build_args({"campaign": "black_sea"}, {"retribution": "/x", "mod": ["y"]}, "preview")
        self.assertNotIn("--retribution", args)


class HttpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = server.make_server(18790)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def call(self, path, body=None, headers=None):
        req = urllib.request.Request(self.base + path, data=None if body is None else json.dumps(body).encode(),
                                     headers=headers or {}, method="GET" if body is None else "POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read()) if "json" in r.headers["Content-Type"] else r.read()
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_page_and_info(self):
        status, page = self.call("/")
        self.assertEqual(status, 200)
        self.assertIn(b"RetroCampaign converter", page)
        status, info = self.call("/api/info")
        self.assertEqual(status, 200)
        self.assertIn("NightRain", [w["id"] for w in info["weather"]])

    def test_lists(self):
        for path in ("/api/campaigns", "/api/factions", "/api/saves", "/api/conversions"):
            status, value = self.call(path)
            self.assertEqual(status, 200, path)
            self.assertIsInstance(value, list)

    def test_refuses_other_hosts_and_pages(self):
        self.assertEqual(self.call("/api/info", headers={"Host": "attacker.example"})[0], 403)
        self.assertEqual(self.call("/api/install", {"mission": "x"})[0], 403)  # no app header
        app = {"X-RC-App": "1"}
        self.assertEqual(self.call("/api/install", {"mission": "/etc/passwd"}, app)[0], 400)
        self.assertEqual(self.call("/api/open", {"folder": "/"}, app)[0], 400)
        self.assertEqual(self.call("/preview?path=/etc/passwd")[0], 400)
        self.assertEqual(self.call("/api/jobs/nope")[0], 404)

    def test_install_copies_a_mission_from_out(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory(dir=server.OUT) as conv:
            miz = Path(conv) / "Test.miz"
            miz.write_bytes(b"PK")
            with mock.patch.object(server, "INSTALL_DIR", Path(tmp) / "RetroCampaign"):
                status, value = self.call("/api/install", {"mission": str(miz)}, {"X-RC-App": "1"})
                self.assertEqual(status, 200)
                self.assertTrue((Path(tmp) / "RetroCampaign" / "Test.miz").is_file())

    @unittest.skipUnless(BLACK_SEA.is_file() and _lua_available(), "needs out/black_sea and Lua")
    def test_map_of_a_conversion(self):
        status, job = self.call("/api/show", {"data": str(BLACK_SEA)}, {"X-RC-App": "1"})
        self.assertEqual(status, 200)
        for _ in range(120):
            status, view = self.call(f"/api/jobs/{job['id']}")
            if view["state"] != "running":
                break
            time.sleep(0.5)
        self.assertEqual(view["state"], "done", "\n".join(view["lines"]))
        self.assertTrue(view["lines"][0].startswith("> python -m converter.preview"))
        status, page = self.call("/preview?path=" + urllib.request.quote(view["result"]["preview"]))
        self.assertEqual(status, 200)
        self.assertIn(b"Black Sea", page)


if __name__ == "__main__":
    unittest.main()
