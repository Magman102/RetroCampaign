"""Map preview of a converted campaign: preview.html, one page you open in a browser.

    python -m converter.preview out\\black_sea\\RetroCampaign_Data.lua
    python -m converter.preview out\\black_sea\\RetroCampaign_Data.lua --no-open --out map.html
    convert.bat ... --preview          (the converter writes it next to the mission)

Two views on one map (docs/app-design.md, phase 1):

* Campaign: what Retribution set up and the converter wrote into the data file:
  airfields, FOBs and FARPs, carriers and LHAs, SAM and EWR sites with their rings,
  strike targets, supply routes and Retribution's front line position.
* Server at start: what the converted mission shows after its first ten minutes. The
  built runtime (RetroCampaign.lua) is run outside DCS against the stub the runtime tests
  use (runtime/tests/dcs_stub.lua, driven by runtime/preview/preview_run.lua), so the
  front line, the ground groups at the front and every F10 drawing come from the
  mission's own code, not from a second copy of it here.

The runtime runs in lupa (a converter requirement) or, without lupa, in a `lua5.1` or
`lua` program on the PATH. The page loads Leaflet and the map tiles from the internet.
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Any, Callable, Optional

from . import geo

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STUB = PROJECT_ROOT / "runtime" / "tests" / "dcs_stub.lua"
DRIVER = PROJECT_ROOT / "runtime" / "preview" / "preview_run.lua"
BUILT_RUNTIME = PROJECT_ROOT / "runtime" / "build" / "RetroCampaign.lua"
TEMPLATE = Path(__file__).resolve().parent / "data" / "preview.html"
SECONDS = 600

log = logging.getLogger("ret2dcs")


def _lua_string(text: str) -> str:
    """A Lua long string: paths with backslashes need no escaping."""
    level = 0
    while "]" + "=" * level + "]" in text:
        level += 1
    eq = "=" * level
    return f"[{eq}[{text}]{eq}]"


def run_runtime(data_lua: Path, runtime_lua: Path, seconds: int = SECONDS) -> dict[str, Any]:
    """Runs the mission's first `seconds` outside DCS and returns preview_run.lua's result."""
    paths = [str(Path(p).resolve()) for p in (STUB, data_lua, runtime_lua)]
    try:
        import lupa.lua51 as lua51
    except ImportError:
        lua51 = None
    if lua51 is not None:
        lua = lua51.LuaRuntime(unpack_returned_tuples=True)
        lua.execute("math.randomseed(1)")  # the same picture every time for the same data
        lua.execute("arg = { " + ", ".join(_lua_string(p) for p in paths) + f", '{int(seconds)}' }}")
        text = lua.execute("return dofile(" + _lua_string(str(DRIVER.resolve())) + ")")
    else:
        exe = shutil.which("lua5.1") or shutil.which("lua")
        if not exe:
            raise RuntimeError("neither lupa nor a lua5.1 program is installed; run setup.bat")
        done = subprocess.run(
            [exe, "-e", "PREVIEW_PRINT = true math.randomseed(1)", str(DRIVER), *paths, str(int(seconds))],
            capture_output=True, text=True, encoding="utf-8", timeout=600,
        )
        if "PREVIEW-JSON\n" not in done.stdout:
            raise RuntimeError(f"the runtime run failed: {(done.stderr or done.stdout).strip()[-500:]}")
        text = done.stdout.split("PREVIEW-JSON\n", 1)[1]
    return json.loads(text)


# ---- turning the run into the page's data ---------------------------------------

SAM_CLASS = {"LORAD": "LR", "MERAD": "MR", "SHORAD": "SR", "AAA": "AA", "EWR": "EW"}


def _sam_class(o: dict[str, Any]) -> str:
    task = str(o.get("task") or "").upper()
    if task in SAM_CLASS:
        return SAM_CLASS[task]
    r = o.get("threatRange") or 0
    return "LR" if r >= 40000 else "MR" if r >= 12000 else "SR" if r >= 4000 else "AA"


def _front_bar(route: list[dict[str, float]], progress: float, half: float = 8000.0) -> Optional[dict[str, Any]]:
    """Retribution's line position: the point `progress` metres along the route (blue
    base to red base) and a bar across the route there."""
    if len(route) < 2:
        return None
    left = max(0.0, progress or 0.0)
    for a, b in zip(route, route[1:]):
        dx, dy = b["x"] - a["x"], b["y"] - a["y"]
        seg = (dx * dx + dy * dy) ** 0.5
        if seg <= 0:
            continue
        if left <= seg or b is route[-1]:
            f = min(1.0, left / seg)
            p = {"x": a["x"] + dx * f, "y": a["y"] + dy * f}
            ux, uy = dx / seg, dy / seg
            return {"pos": p, "bar": [{"x": p["x"] - uy * half, "y": p["y"] + ux * half},
                                      {"x": p["x"] + uy * half, "y": p["y"] - ux * half}]}
        left -= seg
    return None


def build_view(run: dict[str, Any]) -> dict[str, Any]:
    """The page's data: everything in latitude/longitude, rounded."""
    meta = run.get("meta") or {}
    to_ll: Callable[[float, float], tuple[float, float]] = geo.converter_for(str(meta.get("theater")))

    def ll(p: Optional[dict[str, float]]) -> Optional[list[float]]:
        if not p:
            return None
        lat, lon = to_ll(p["x"], p["y"])
        return [round(lat, 6), round(lon, 6)]

    def line(points: Optional[list[dict[str, float]]]) -> list[list[float]]:
        return [q for q in (ll(p) for p in points or []) if q]

    camp = run.get("campaign") or {}
    names = {b["id"]: b["name"] for b in camp.get("bases") or []}
    bases = [{
        "name": b["name"], "type": b.get("type"), "owner": b.get("owner"), "ll": ll(b.get("pos")),
        "capture": b.get("captureRadius") if b.get("capturable") else None,
        "squadrons": b.get("squadrons") or [],
    } for b in camp.get("bases") or []]
    objectives = []
    for o in camp.get("objectives") or []:
        if o.get("kind") in ("carrier", "lha"):
            continue  # shown with their base
        entry = {
            "name": o.get("name"), "kind": o.get("kind"), "category": o.get("category"),
            "owner": o.get("owner"), "ll": ll(o.get("pos")), "dead": bool(o.get("dead")),
            "threat": o.get("threatRange"), "detect": o.get("detectionRange"),
            "types": (o.get("types") or [])[:8],
        }
        if o.get("kind") == "sam":
            entry["cls"] = _sam_class(o)
        objectives.append(entry)
    fronts = []
    for f in camp.get("fronts") or []:
        bar = _front_bar(f.get("route") or [], f.get("blueProgress") or 0)
        fronts.append({
            "name": f.get("name"), "route": line(f.get("route")),
            "pos": ll(bar["pos"]) if bar else ll(f.get("pos")),
            "bar": line(bar["bar"]) if bar else [],
            "blue": names.get(f.get("blueCp")), "red": names.get(f.get("redCp")),
        })
    routes = [{"name": r.get("name"), "kind": r.get("kind"), "pts": line(r.get("points")),
               "from": names.get(r.get("from")), "to": names.get(r.get("to"))}
              for r in camp.get("routes") or []]

    srv = run.get("server") or {}
    marks = []
    for m in srv.get("marks") or []:
        entry = {k: m.get(k) for k in ("kind", "color", "fill", "coalition", "lineType", "text", "fontSize")}
        if m.get("center"):
            entry["center"] = ll(m["center"])
            entry["radius"] = m.get("radius")
        if m.get("point"):
            entry["point"] = ll(m["point"])
        if m.get("points"):
            entry["points"] = line(m["points"])
        marks.append(entry)
    front = srv.get("front") or {}
    server = {
        "marks": marks,
        "flot": [line(p) for p in front.get("flot") or []],
        "blue": [line(p) for p in front.get("blue") or []],
        "red": [line(p) for p in front.get("red") or []],
        "groups": [{"side": g.get("side"), "kind": g.get("kind"), "ll": ll(g.get("pos"))}
                   for g in srv.get("groups") or []],
        "errors": srv.get("errors") or [], "errorCount": srv.get("errorCount") or 0,
        "runError": srv.get("runError"), "seconds": srv.get("seconds"),
    }
    return {"meta": meta, "bases": bases, "objectives": objectives, "fronts": fronts,
            "routes": routes, "server": server}


def write_html(view: dict[str, Any], out: Path) -> Path:
    data = json.dumps(view, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    title = f"{view['meta'].get('campaign', 'Campaign')} - RetroCampaign preview"
    html = TEMPLATE.read_text(encoding="utf-8")
    html = html.replace("/*PREVIEW_DATA*/null", data).replace("{{TITLE}}", _html_escape(title))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8", newline="\n")
    return out


def _html_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def make_preview(data_lua: Path, out: Optional[Path] = None, runtime_lua: Optional[Path] = None,
                 seconds: int = SECONDS, open_browser: bool = False) -> tuple[Path, dict[str, Any]]:
    """preview.html for a data file (default: next to it). Returns the path and a summary."""
    data_lua = Path(data_lua)
    out = Path(out) if out else data_lua.parent / "preview.html"
    runtime_lua = Path(runtime_lua) if runtime_lua else BUILT_RUNTIME
    run = run_runtime(data_lua, runtime_lua, seconds)
    view = build_view(run)
    path = write_html(view, out)
    srv = view["server"]
    summary = {
        "bases": len(view["bases"]), "objectives": len(view["objectives"]),
        "fronts": len(view["fronts"]), "f10Drawings": len(srv["marks"]),
        "groupsAtFront": len(srv["groups"]), "runtimeErrors": srv["errorCount"],
        "runtimeFailed": srv["runError"],
    }
    if open_browser:
        webbrowser.open(path.resolve().as_uri())
    return path, summary


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="python -m converter.preview", description=__doc__.splitlines()[0])
    p.add_argument("data", type=Path, help="a RetroCampaign_Data.lua the converter wrote")
    p.add_argument("--out", type=Path, help="page to write (default: preview.html next to the data file)")
    p.add_argument("--runtime", type=Path, help="RetroCampaign.lua to run (default: rebuilt from runtime/src)")
    p.add_argument("--seconds", type=int, default=SECONDS, help="mission time to play before the picture (default 600)")
    p.add_argument("--no-open", action="store_true", help="do not open the page in the browser")
    args = p.parse_args(argv)
    runtime = args.runtime
    if runtime is None:
        try:  # the current runtime sources, as a conversion would build them
            sys.path.insert(0, str(PROJECT_ROOT))
            from tools.build_runtime import build

            runtime = build()
        except ImportError:  # no lupa: the last built runtime
            runtime = BUILT_RUNTIME
    path, summary = make_preview(args.data, args.out, runtime, args.seconds, open_browser=not args.no_open)
    print(json.dumps(summary, indent=2))
    print(f"Preview  : {path}")
    if summary["runtimeFailed"]:
        print(f"The runtime stopped in the preview run: {summary['runtimeFailed']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
