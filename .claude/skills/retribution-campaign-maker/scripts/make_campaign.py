"""The whole build of a campaign in one command, in the order the skill's workflow sets.

    python make_campaign.py SPEC.yaml [--dcs] [--install] [--from STEP] [--skip a,b]

Steps (each is the script the workflow names; a step that fails stops the run):
    roads      roads.py SPEC [--dcs]                 routes on the real (DCS) roads
    density    layers.py check SPEC                  density, placement, strike targets (report only)
    ingame     ingame.py check SPEC                  what DCS's own heliports / barracks / buildings offer
    build      build_campaign.py SPEC [--install]    the .miz and .yaml
    validate   validate_campaign.py <id>.yaml        Retribution's loader + a full converter run
    overlay    overlay.py SPEC                       the map to look at (+ the F10 label preview)

Why (ideas Doc 2026-12-29, "one command for the whole pipeline"): a build was about ten tool
runs in a set order, and a skipped step (roads after moving a FOB, the validator after a fix)
was the usual mistake. `layers.py plan` and `scenery.py suggest` are not steps: they propose
spec lines that you choose and paste. Writes <spec folder>/<id>.make.txt: one line per step
(OK / FAILED / skipped, seconds, the step's last lines), then the scorecard.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
STEPS = ("roads", "density", "ingame", "build", "validate", "overlay")


def commands(spec: Path, cid: str, a) -> dict[str, list[str]]:
    py = sys.executable
    yaml_path = spec.parent / f"{cid}.yaml"
    return {
        "roads": [py, str(HERE / "roads.py"), str(spec)] + (["--dcs"] if a.dcs else []),
        "density": [py, str(HERE / "layers.py"), "check", str(spec)],
        "ingame": [py, str(HERE / "ingame.py"), "check", str(spec)],
        "build": [py, str(HERE / "build_campaign.py"), str(spec)] + (["--install"] if a.install else []),
        "validate": [py, str(HERE / "validate_campaign.py"), str(yaml_path)] + (["--install"] if a.install else []),
        "overlay": [py, str(HERE / "overlay.py"), str(spec)],
    }


def blocker(step: str, code: int, out: str) -> str:
    """Why a step stops the run, or '' to go on."""
    if code != 0:
        return f"exit code {code}"
    if step == "build" and "Traceback" in out:
        return "the builder raised an error"
    if step == "validate" and "CONVERTER OK" not in out and "--no-convert" not in out:
        return "no CONVERTER OK"
    return ""


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("spec", type=Path)
    p.add_argument("--dcs", action="store_true", help="roads.py --dcs: DCS's own road graph (a PC with DCS)")
    p.add_argument("--install", action="store_true", help="build and validate with --install")
    p.add_argument("--from", dest="start", choices=STEPS, help="start at this step")
    p.add_argument("--skip", default="", help="steps to leave out, comma separated")
    a = p.parse_args()
    import yaml

    spec = a.spec.resolve()
    cid = yaml.safe_load(spec.read_text(encoding="utf-8"))["campaign"]["id"]
    cmds = commands(spec, cid, a)
    skip = {s.strip() for s in a.skip.split(",") if s.strip()}
    started = a.start is None
    lines = [f"make_campaign.py {spec.name}  ({time.strftime('%Y-%m-%d %H:%M')})"]
    code = 0
    for step in STEPS:
        started = started or step == a.start
        if not started or step in skip:
            lines.append(f"{step:9} skipped")
            continue
        print(f"\n===== {step}: {' '.join(cmds[step][1:])}", flush=True)
        t0 = time.time()
        r = subprocess.run(cmds[step], capture_output=True, text=True, encoding="utf-8", errors="replace")
        out = (r.stdout or "") + (r.stderr or "")
        print(out[-6000:])
        why = blocker(step, r.returncode, out)
        tail = " | ".join(x.strip() for x in (r.stdout or out).strip().splitlines()[-3:])[:300]
        lines.append(f"{step:9} {'FAILED' if why else 'OK':6} {time.time() - t0:6.0f} s  {why + ': ' if why else ''}{tail}")
        if step == "validate":
            (spec.parent / "validate.log").write_text(out, encoding="utf-8")
        if why:
            code = 1
            lines.append(f"stopped at {step}: fix it, then `make_campaign.py {spec.name} --from {step}`")
            break
    try:
        sys.path.insert(0, str(HERE))
        import layers
        import targets

        lines.append("")
        lines.append(targets.scorecard_text(targets.scorecard(layers.read_spec(spec), spec.parent / "build_report.txt")))
    except Exception as ex:  # noqa: BLE001
        lines.append(f"(scorecard skipped: {type(ex).__name__}: {ex})")
    summary = "\n".join(lines)
    (spec.parent / f"{cid}.make.txt").write_text(summary + "\n", encoding="utf-8")
    print("\n" + summary)
    return code


if __name__ == "__main__":
    sys.exit(main())
