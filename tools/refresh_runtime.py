"""Puts the current runtime into converted missions without converting them again.

    .venv\\Scripts\\python.exe tools\\refresh_runtime.py out\\black_sea\\*.miz [more .miz ...]

Builds runtime\\build\\RetroCampaign.lua and replaces l10n/DEFAULT/RetroCampaign.lua in
each mission. The world (data file, ids, statics) stays as it is, so a running
campaign's save still loads. It also repairs one Mission Editor incompatibility of
older conversions: the scheduled-reset End Mission text gets a numbered dictionary
key (DictKey_...) instead of its own text as the key. And it merges each FOB's
helipads, one static group per pad in older conversions, into one FARP group per
base, so helicopter groups can spawn there. And it turns easy communication off (owner,
2026-12-29). Fixes in the converter itself (the mission file, the
data file) need a real conversion, which is a new world.
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

ENTRY = "l10n/DEFAULT/RetroCampaign.lua"


MISSION = "mission"
DICTIONARY = "l10n/DEFAULT/dictionary"
#: The text the converter used as its own dictionary key for the scheduled-reset
#: End Mission action (before the fix in converter/miz.py). The Mission Editor only
#: makes numbered keys (DictKey_...), and it reloads the mission after a flight.
OLD_KEY = "RetroCampaign: scheduled reset"


def repair_dictionary(mission: bytes, dictionary: bytes) -> tuple[bytes, bytes, bool]:
    """Gives the scheduled-reset text a numbered key (DictKey_Translation_<n>, n one
    above maxDictId) in the mission and its dictionary. Returns the new texts and
    whether anything changed. Only the key changes; the text and the trigger stay."""
    m, d = mission.decode("utf-8"), dictionary.decode("utf-8")
    quoted = '"' + OLD_KEY + '"'
    if f"[{quoted}]" not in d:
        return mission, dictionary, False
    found = re.search(r'\["maxDictId"\] = (\d+)', m)
    if not found:
        return mission, dictionary, False
    n = int(found.group(1)) + 1
    key = f"DictKey_Translation_{n}"
    d = d.replace(f"[{quoted}]", f'["{key}"]', 1)
    # The trigger's action code (inside a Lua string, so its quotes are \"), and the
    # editor's rule (KeyDict_text, text).
    escaped_old = '\\"' + OLD_KEY + '\\"'
    escaped_new = '\\"' + key + '\\"'
    m = m.replace("getValueDictByKey(" + escaped_old + ")", "getValueDictByKey(" + escaped_new + ")")
    m = m.replace(f'["KeyDict_text"] = {quoted}', f'["KeyDict_text"] = "{key}"')
    m = m.replace(f'["text"] = {quoted}', f'["text"] = "{key}"')
    m = re.sub(r'(\["maxDictId"\] = )\d+', lambda g: g.group(1) + str(n), m, count=1)
    return m.encode("utf-8"), d.encode("utf-8"), True


PAD_NAME = re.compile(r"^RC\|PAD\|(\d+)\|(\d+)$")


def shape_pad_groups(table: dict) -> int:
    """Every heliport group of two or more pads, shaped as the Mission Editor writes
    one (converter/miz.py shape_pad_unit, pad_group_name): named apart from its pads,
    no dynamic-spawn flags on the pads (the editor keeps them in the first pad's
    warehouse entry), frequency as text, tasks = {}, no canCargo, facing as pad 1.
    Returns the groups changed."""
    from converter.miz import pad_group_name, shape_pad_unit

    changed = 0
    taken = set()
    for coalition in (table.get("coalition") or {}).values():
        for country in (coalition.get("country") or {}).values():
            for group in ((country.get("static") or {}).get("group") or {}).values():
                taken.add(str(group.get("name")))
    for coalition in (table.get("coalition") or {}).values():
        for country in (coalition.get("country") or {}).values():
            for group in ((country.get("static") or {}).get("group") or {}).values():
                units = group.get("units") or {}
                if len(units) < 2 or any((u or {}).get("category") != "Heliports" for u in units.values()):
                    continue
                before = repr(group)
                first = units[min(units)]
                # (dynamic spawn stays in the FARP's warehouse entry, as the editor keeps it)
                for i in sorted(units):
                    shape_pad_unit(units[i], i == min(units))
                names = {str(u.get("name")) for u in units.values()}
                if str(group.get("name")) in names:
                    taken.discard(str(group.get("name")))
                    group["name"] = pad_group_name(str(first.get("name")), taken)
                if "heading" in first:
                    group["heading"] = first["heading"]
                if repr(group) != before:
                    changed += 1
    return changed


def merge_pads(mission: bytes) -> tuple[bytes, int]:
    """Merges each FOB's helipads (static groups RC|PAD|<base>|<n>, one pad each, as
    older conversions wrote them) into one static group per base and pad type: in DCS
    the pads of one group are one FARP with a spot per pad, named after its first pad,
    so helicopter groups can spawn there; then shapes every pad group as the Mission
    Editor does (shape_pad_groups). Returns the mission and the groups merged or shaped."""
    import dcs.lua

    table = dcs.lua.loads(mission.decode("utf-8"))["mission"]
    removed = 0
    for coalition in (table.get("coalition") or {}).values():
        for country in (coalition.get("country") or {}).values():
            static = country.get("static") or {}
            groups = static.get("group") or {}
            keep, leads = [], {}
            for index in sorted(groups):
                group = groups[index]
                units = group.get("units") or {}
                match = PAD_NAME.match(str(units.get(1, {}).get("name", ""))) if len(units) == 1 else None
                if not match:
                    keep.append(group)
                    continue
                key = (match.group(1), units[1].get("type"))
                lead = leads.get(key)
                if lead is None:
                    leads[key] = group
                    keep.append(group)
                else:
                    lead["units"][len(lead["units"]) + 1] = units[1]
                    removed += 1
            if removed:
                static["group"] = {i: g for i, g in enumerate(keep, 1)}
    shaped = shape_pad_groups(table)
    if not removed and not shaped:
        return mission, 0
    return dcs.lua.dumps(table, "mission", 1).encode("utf-8"), removed + shaped


EASY_COMMS = re.compile(rb'(\["easyCommunication"\]\s*=\s*)true')


def easy_comms_off(data: bytes) -> tuple[bytes, int]:
    """Easy communication off in the mission's forced options, or in its options table."""
    return EASY_COMMS.subn(rb"\1false", data)


def refresh(miz: Path, runtime: bytes) -> bool:
    with zipfile.ZipFile(miz) as src:
        names = src.namelist()
        if ENTRY not in names:
            print(f"{miz}: no {ENTRY}, not a RetroCampaign mission; skipped")
            return False
        mission, dictionary, repaired = src.read(MISSION), src.read(DICTIONARY), False
        if DICTIONARY in names:
            mission, dictionary, repaired = repair_dictionary(mission, dictionary)
        mission, merged = merge_pads(mission)
        mission, easy = easy_comms_off(mission)
        options, easy_options = easy_comms_off(src.read("options") if "options" in names else b"")
        easy += easy_options
        if src.read(ENTRY) == runtime and not repaired and not merged and not easy:
            print(f"{miz}: already current")
            return True
        fd, tmp = tempfile.mkstemp(suffix=".miz", dir=miz.parent)
        os.close(fd)
        with zipfile.ZipFile(tmp, "w") as dst:
            for info in src.infolist():
                if info.filename == ENTRY:
                    data = runtime
                elif info.filename == MISSION:
                    data = mission
                elif info.filename == DICTIONARY:
                    data = dictionary
                elif info.filename == "options":
                    data = options
                else:
                    data = src.read(info.filename)
                dst.writestr(info, data, compress_type=info.compress_type)
    shutil.move(tmp, miz)
    print(f"{miz}: runtime replaced" + ("; scheduled-reset text given a numbered dictionary key" if repaired else "")
          + ("; easy communication off" if easy else "")
          + (f"; FOB helipad groups merged / shaped as the Mission Editor writes them ({merged})" if merged else ""))
    return True


def main(argv: list[str]) -> int:
    paths = [Path(p) for pattern in argv for p in (glob.glob(pattern) or [pattern])]
    if not paths:
        print(__doc__)
        return 2
    from tools.build_runtime import build

    runtime = Path(build()).read_bytes()
    ok = all(refresh(p, runtime) for p in paths)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
