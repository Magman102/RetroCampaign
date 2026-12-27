"""Runs the converter over every campaign in resources/campaigns (default factions).

    .venv\\Scripts\\python.exe tools\\convert_all.py [--only name1,name2] [--miz]

Writes .cache/convert_all/<campaign>/RetroCampaign_Data.lua and .cache/convert_all/results.json
(one entry per campaign: ok / error + traceback tail + summary counts).
A coverage test for the converter, not part of the delivery.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--only", default="")
    p.add_argument("--miz", action="store_true", help="also write the server .miz")
    args = p.parse_args()

    logging.basicConfig(level=logging.ERROR)
    out_root = ROOT / ".cache" / "convert_all"
    out_root.mkdir(parents=True, exist_ok=True)

    from converter import export, generate

    generate.setup_retribution()
    names = sorted(
        f.stem for f in (ROOT / "dcs-retribution-dev/resources/campaigns").glob("*.yaml")
    )
    if args.only:
        wanted = set(args.only.split(","))
        names = [n for n in names if n in wanted]

    results = {}
    for name in names:
        started = time.time()
        entry: dict = {}
        try:
            game = generate.generate_game(generate.GenerateOptions(campaign=name))
            data, warnings = export.build_data(game)
            summary = export.summarize(data)
            path, constants = export.write_data(data, out_root / name, write_json=False)
            export.verify_lua(path, summary)
            entry = {"ok": True, "summary": summary, "constants": constants,
                     "warnings": len(warnings)}
            if args.miz:
                from converter import miz

                entry["miz"] = miz.write_server_miz(game, data, out_root / name)["checks"]
        except Exception as exc:  # noqa: BLE001 - this is a coverage sweep
            entry = {
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
                "trace": traceback.format_exc().splitlines()[-8:],
            }
        entry["seconds"] = round(time.time() - started, 1)
        results[name] = entry
        print(f"{'OK  ' if entry['ok'] else 'FAIL'} {name} ({entry['seconds']} s)"
              + ("" if entry["ok"] else f"  {entry['error'][:200]}"), flush=True)
        (out_root / "results.json").write_text(json.dumps(results, indent=1))
    failed = [n for n, e in results.items() if not e["ok"]]
    print(f"{len(results) - len(failed)}/{len(results)} converted; failed: {failed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
