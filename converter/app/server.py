"""The converter app: a page in your browser in place of convert.bat's menu.

    Converter App.bat                     (or: .venv\\Scripts\\python.exe -m converter.app)
    python -m converter.app --port 8770 --no-open

A small web server on 127.0.0.1 (Python's own http.server, nothing to install) serves
one page (static/index.html): pick a campaign, a Retribution save or a finished
conversion, set the options convert.bat asks for (and the switches it does not), then
Preview or Convert. Every run is the command line itself (`python -m converter ...`)
in a child process, so the app and convert.bat always do the same thing and each run
starts Retribution fresh. The run's log streams to the page; its map preview
(converter/preview.py) opens in the page when it is done.

Only this computer can reach it: the server listens on 127.0.0.1, answers only requests
addressed to localhost, and takes changes (POST) only from its own page.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse

from .. import CONVERTER_VERSION

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
STATIC = Path(__file__).resolve().parent / "static"
OUT = PROJECT_ROOT / "out"
JOBS_DIR = PROJECT_ROOT / ".cache" / "app"
MISSIONS = Path.home() / "Saved Games" / "DCS" / "Missions"
INSTALL_DIR = MISSIONS / "RetroCampaign"
SAVE_DIRS = [PROJECT_ROOT / "retmissionsave", Path.home() / "Saved Games" / "DCS" / "Retribution" / "Saves"]
DEFAULT_PORT = 8770

PERSONALITIES = ("auto", "airland", "deep_battle", "preemptive", "umbrella", "fires", "air_offensive", "retribution")
FLAGS = {  # option name -> command-line switch (true = switch given)
    "inverted": "--inverted", "advancedIads": "--advanced-iads",  # on in the app by default
    "noSquadronsStartFull": "--no-squadrons-start-full", "noCarrier": "--no-carrier", "noLha": "--no-lha",
    "noBlueNavy": "--no-blue-navy", "noRedNavy": "--no-red-navy", "noLinks": "--no-links",
    "noFobPads": "--no-fob-pads", "campaignPads": "--campaign-pads", "noLhaForward": "--no-lha-forward",
    "sdb": "--sdb", "noDefaultSecondary": "--no-default-secondary",
}
CHOICES = {  # option name -> (switch, allowed values; the first is the default, left out)
    "splash": ("--splash", ("off", "standard", "ground")),
    "style": ("--style", ("campaign", "ace_combat", "normal")),
    "munitions": ("--munitions", ("unlimited", "limited")),
    "aircraft": ("--aircraft", ("unlimited", "limited")),
    "bluePersonality": ("--blue-personality", PERSONALITIES),
    "redPersonality": ("--red-personality", PERSONALITIES),
}
INTS = {"seed": "--seed", "blueBudget": "--blue-budget", "redBudget": "--red-budget"}


def retribution_dir() -> Path:
    from ..generate import DEFAULT_RETRIBUTION

    return DEFAULT_RETRIBUTION


def _main():
    from .. import __main__ as cli

    return cli


# ---- what the page lists -----------------------------------------------------------

def info() -> dict[str, Any]:
    from .. import weather

    ret = retribution_dir()
    cli = _main()
    return {
        "version": CONVERTER_VERSION,
        "retribution": str(ret), "retributionFound": (ret / "game" / "game.py").is_file(),
        "weather": [{"id": k, "label": v} for k, v in weather.CHOICES.items()],
        "personalities": list(PERSONALITIES),
        "installDir": str(INSTALL_DIR), "missionsFound": MISSIONS.is_dir(),
        "sdbInstalled": cli.SDB_MOD_DIR.is_dir(),
    }


def campaigns() -> list[dict[str, Any]]:
    ret = retribution_dir()
    if not (ret / "resources" / "campaigns").is_dir():
        return []
    return [{"id": stem, "name": name, "theater": theater, "old": "old format" in theater}
            for stem, name, theater in _main()._campaign_list(ret)]


def campaign_defaults(campaign: str) -> dict[str, Any]:
    cli = _main()
    ret = retribution_dir()
    if not (ret / "resources" / "campaigns").is_dir():
        raise ValueError(f"no Retribution folder at {ret}")
    blue, red = cli._campaign_factions(ret, campaign)
    from .. import acecombat

    ace = acecombat.from_campaign(acecombat.campaign_yaml(ret, campaign))
    return {"blue": blue, "red": red, "personality": cli._campaign_personality(ret, campaign),
            "style": ace["style"] if ace else None, "aiOnly": acecombat.ai_only(ace),
            "story": bool(ace and ace["story"])}


def factions() -> list[dict[str, str]]:
    if not (retribution_dir() / "resources" / "factions").is_dir():
        return []
    return [{"name": n, "country": c, "note": note} for n, c, note in _main()._faction_list(retribution_dir())]


def _data_campaign(path: Path) -> str:
    """The campaign name from a data file's second line ("-- Campaign: ... | blue: ...")."""
    try:
        with open(path, encoding="utf-8") as f:
            for _ in range(3):
                line = f.readline()
                if line.startswith("-- Campaign:"):
                    return line[len("-- Campaign:"):].split("|")[0].strip()
    except OSError:
        pass
    return path.parent.name


def conversions() -> list[dict[str, Any]]:
    """Finished conversions in out/, newest first."""
    found = []
    for data in OUT.glob("*/RetroCampaign_Data.lua"):
        folder = data.parent
        mizzes = sorted(folder.glob("*.miz"))
        found.append({
            "folder": folder.name, "campaign": _data_campaign(data), "data": str(data),
            "mission": str(mizzes[0]) if mizzes else None,
            "preview": str(folder / "preview.html") if (folder / "preview.html").is_file() else None,
            "modified": datetime.datetime.fromtimestamp(data.stat().st_mtime).isoformat(timespec="minutes"),
        })
    return sorted(found, key=lambda c: c["modified"], reverse=True)


def saves() -> list[dict[str, Any]]:
    found = []
    for folder in SAVE_DIRS:
        if folder.is_dir():
            for path in folder.glob("*.retribution"):
                found.append({"path": str(path), "name": path.name, "folder": str(folder),
                              "modified": datetime.datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="minutes")})
    return sorted(found, key=lambda s: s["modified"], reverse=True)


# ---- runs ---------------------------------------------------------------------------

def build_args(source: dict[str, Any], options: dict[str, Any], mode: str) -> list[str]:
    """The command line for a run. Everything is checked against the known switches:
    the page cannot pass anything else."""
    args: list[str] = []
    if source.get("campaign"):
        campaign = str(source["campaign"])
        if campaign.startswith("-") or (not re.fullmatch(r"[\w .()+,'-]+", campaign) and not Path(campaign).is_file()):
            raise ValueError("unknown campaign")
        args += ["--campaign", campaign]
    elif source.get("save"):
        save = Path(str(source["save"]))
        if save.suffix.lower() != ".retribution" or not save.is_file():
            raise ValueError(f"not a .retribution save: {save}")
        args += ["--save", str(save)]
    else:
        raise ValueError("pick a campaign or a save")
    is_save = "--save" in args
    for side in ("blue", "red"):
        name = str(options.get(side) or "").strip()
        if name and not is_save:
            args += [f"--{side}", name]
    weather = str(options.get("weather") or "campaign")
    if weather != "campaign":
        from .. import weather as wx

        args += ["--weather", wx.resolve(weather)]
    for key, (switch, allowed) in CHOICES.items():
        value = str(options.get(key) or allowed[0])
        if value not in allowed:
            raise ValueError(f"{key}: {value!r} is not one of {', '.join(allowed)}")
        if value != allowed[0]:
            args += [switch, value]
    for key, switch in FLAGS.items():
        if options.get(key) is True:
            args.append(switch)
    if options.get("advancedIads") is False and not is_save:  # the box is on unless unticked
        args.append("--no-advanced-iads")
    if options.get("samRevetments") is False and not is_save:  # on (the converter's default) unless unticked
        args.append("--no-sam-emplacements")
    if options.get("samTemplates") is False and not is_save:  # on (the converter's default) unless unticked
        args.append("--no-sam-templates")
    for key, switch in INTS.items():
        value = options.get(key)
        if value not in (None, ""):
            args += [switch, str(int(value))]
    start = str(options.get("startDate") or "").strip()
    if start and not is_save:
        args += ["--start-date", datetime.date.fromisoformat(start).isoformat()]
    if mode == "preview":
        args += ["--preview", "--no-miz"]
    elif mode == "convert":
        args += ["--preview"]
        if options.get("install") is True:
            args += ["--install"]
    else:
        raise ValueError(f"unknown mode {mode!r}")
    return args


class Job:
    def __init__(self, kind: str, command: list[str], result_file: Optional[Path], title: str) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.kind = kind
        self.title = title
        self.command = command
        self.result_file = result_file
        self.lines: list[str] = []
        self.state = "running"
        self.result: Optional[dict[str, Any]] = None
        self.started = time.time()
        self.ended: Optional[float] = None
        self.proc: Optional[subprocess.Popen] = None
        self.lock = threading.Lock()

    def start(self) -> None:
        shown = ["python" if i == 0 else (f'"{a}"' if " " in a else a) for i, a in enumerate(self.command)]
        self.lines.append("> " + " ".join(shown))
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen(self.command, cwd=PROJECT_ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                                     bufsize=1, env=env, creationflags=flags)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self.proc and self.proc.stdout
        for line in self.proc.stdout:
            with self.lock:
                self.lines.append(line.rstrip("\n"))
        code = self.proc.wait()
        result = None
        if self.result_file and self.result_file.is_file():
            try:
                result = json.loads(self.result_file.read_text(encoding="utf-8"))
            except ValueError:
                result = None
        with self.lock:
            self.result = result if result is not None else self.result
            if self.state == "cancelled":
                pass
            elif code == 0 and self.result is not None:
                self.state = "done"
            else:
                self.state = "failed"
                self.lines.append(f"(the run ended with exit code {code})")
            self.ended = time.time()

    def cancel(self) -> None:
        with self.lock:
            if self.state != "running":
                return
            self.state = "cancelled"
            self.lines.append("(cancelled)")
        if self.proc and self.proc.poll() is None:
            self.proc.kill()

    def view(self, start: int = 0) -> dict[str, Any]:
        with self.lock:
            return {"id": self.id, "kind": self.kind, "title": self.title, "state": self.state,
                    "lines": self.lines[start:], "next": len(self.lines), "result": self.result,
                    "seconds": round((self.ended or time.time()) - self.started, 1)}


class App:
    def __init__(self, python: str = sys.executable) -> None:
        self.python = python
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()

    def running(self) -> Optional[Job]:
        with self.lock:
            return next((j for j in self.jobs.values() if j.state == "running"), None)

    def start_conversion(self, source: dict[str, Any], options: dict[str, Any], mode: str) -> Job:
        if self.running():
            raise ValueError("a run is still going; wait for it or cancel it")
        args = build_args(source, options, mode)
        JOBS_DIR.mkdir(parents=True, exist_ok=True)
        result_file = JOBS_DIR / f"{uuid.uuid4().hex[:12]}.json"
        command = [self.python, "-m", "converter", *args, "--no-browser", "--result-json", str(result_file)]
        title = ("Preview of " if mode == "preview" else "Converting ") + str(source.get("campaign") or Path(str(source.get("save"))).name)
        return self._add(Job(mode, command, result_file, title))

    def start_existing(self, data: str) -> Job:
        if self.running():
            raise ValueError("a run is still going; wait for it or cancel it")
        path = _inside(Path(data), OUT)
        if path.name != "RetroCampaign_Data.lua" or not path.is_file():
            raise ValueError("not a converted data file in out/")
        out = path.parent / "preview.html"
        command = [self.python, "-m", "converter.preview", str(path), "--no-open", "--out", str(out)]
        job = Job("existing", command, None, f"Map of {path.parent.name}")
        mizzes = sorted(path.parent.glob("*.miz"))
        job.result = {"campaign": _data_campaign(path), "outDir": str(path.parent), "data": str(path),
                      "mission": str(mizzes[0]) if mizzes else None, "preview": str(out), "installed": None,
                      "warnings": []}
        return self._add(job)

    def _add(self, job: Job) -> Job:
        with self.lock:
            self.jobs[job.id] = job
        job.start()
        return job


def _inside(path: Path, root: Path) -> Path:
    """`path` resolved, if it lies under `root`; otherwise ValueError."""
    resolved = path.resolve()
    if resolved != root.resolve() and root.resolve() not in resolved.parents:
        raise ValueError(f"{path} is not under {root}")
    return resolved


def install(mission: str) -> str:
    path = _inside(Path(mission), OUT)
    if path.suffix.lower() != ".miz" or not path.is_file():
        raise ValueError("not a converted mission in out/")
    INSTALL_DIR.mkdir(parents=True, exist_ok=True)
    target = INSTALL_DIR / path.name
    shutil.copy2(path, target)
    return str(target)


def open_folder(folder: str) -> None:
    path = _inside(Path(folder), OUT)
    if not path.is_dir():
        path = path.parent
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


# ---- HTTP ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    app: App
    port: int
    server_version = "RetroCampaignApp/" + CONVERTER_VERSION

    def log_message(self, format: str, *args: Any) -> None:  # quiet console
        pass

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        return host in ("127.0.0.1", "localhost")

    def _send(self, status: int, body: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, value: Any, status: int = 200) -> None:
        self._send(status, json.dumps(value, default=str).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, message: str, status: int = 400) -> None:
        self._json({"error": message}, status)

    def do_GET(self) -> None:  # noqa: N802
        if not self._host_ok():
            return self._error("wrong host", 403)
        url = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path in ("/", "/index.html"):
                return self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
            if url.path == "/api/info":
                return self._json(info())
            if url.path == "/api/campaigns":
                return self._json(campaigns())
            if url.path == "/api/campaign":
                return self._json(campaign_defaults(query.get("id", "")))
            if url.path == "/api/factions":
                return self._json(factions())
            if url.path == "/api/conversions":
                return self._json(conversions())
            if url.path == "/api/saves":
                return self._json(saves())
            if url.path.startswith("/api/jobs/"):
                job = self.app.jobs.get(url.path.rsplit("/", 1)[-1])
                if not job:
                    return self._error("no such run", 404)
                return self._json(job.view(int(query.get("from", "0") or 0)))
            if url.path == "/preview":
                path = _inside(Path(query.get("path", "")), OUT)
                if path.suffix.lower() != ".html" or not path.is_file():
                    return self._error("no preview there", 404)
                return self._send(200, path.read_bytes(), "text/html; charset=utf-8")
        except (ValueError, KeyError, OSError) as exc:
            return self._error(str(exc))
        except Exception as exc:  # a bug, or Retribution's files not as expected: say so, keep serving
            return self._error(f"{type(exc).__name__}: {exc}", 500)
        self._error("not found", 404)

    def do_POST(self) -> None:  # noqa: N802
        # Only the app's own page: a cross-site form cannot set this header, and a
        # cross-site script that tries is stopped by the browser's preflight.
        if not self._host_ok() or self.headers.get("X-RC-App") != "1":
            return self._error("not from the app", 403)
        try:
            length = min(int(self.headers.get("Content-Length") or 0), 1_000_000)
            body = json.loads(self.rfile.read(length) or b"{}")
            url = urlparse(self.path)
            if url.path == "/api/run":
                job = self.app.start_conversion(body.get("source") or {}, body.get("options") or {}, body.get("mode", ""))
                return self._json(job.view())
            if url.path == "/api/show":
                return self._json(self.app.start_existing(str(body.get("data", ""))).view())
            if url.path.startswith("/api/jobs/") and url.path.endswith("/cancel"):
                job = self.app.jobs.get(url.path.split("/")[3])
                if not job:
                    return self._error("no such run", 404)
                job.cancel()
                return self._json(job.view())
            if url.path == "/api/install":
                return self._json({"installed": install(str(body.get("mission", "")))})
            if url.path == "/api/open":
                open_folder(str(body.get("folder", "")))
                return self._json({"ok": True})
        except (ValueError, KeyError, OSError, TypeError) as exc:
            return self._error(str(exc))
        except Exception as exc:
            return self._error(f"{type(exc).__name__}: {exc}", 500)
        self._error("not found", 404)


def make_server(port: int = DEFAULT_PORT, app: Optional[App] = None) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"app": app or App()})
    for candidate in [port] + list(range(port + 1, port + 20)):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", candidate), handler)
            server.daemon_threads = True
            return server
        except OSError:  # port in use (another app window): try the next
            continue
    raise OSError(f"no free port from {port}")


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="python -m converter.app", description=__doc__.splitlines()[0])
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--no-open", action="store_true", help="do not open the browser")
    args = p.parse_args(argv)
    server = make_server(args.port)
    url = f"http://localhost:{server.server_address[1]}/"
    print(f"RetroCampaign converter app {CONVERTER_VERSION}: {url}")
    print("Keep this window open while you use the app; close it (or Ctrl+C) to stop.")
    if not args.no_open:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0

