"""Strike target placement and crowding: the rules, the checks and the scorecard.

    python targets.py SPEC.yaml [SPEC2.yaml ...]      scorecard + warnings per campaign
    python targets.py --all                           every campaign in <converter>/campaigns (regress.py)

Why (ideas Doc "Campaign maker skill: ideas to improve it", 2026-12-29, measured on main at
a574cd0): the rear layer turned each airfield's own fuel tanks, control tower and nearest power
hub into three strike targets within 1.5 km of the runway; scenery targets skipped the spacing
check; a compound's tanks and sheds became two targets 70-300 m apart; 41 % of Mole Cricket's
strike targets stood more than 100 km behind the front and 38 of 113 had no air defence near.
Starfighter 1968 reads cleanly (few close pairs, few on the bases): it is the reference.

The rules (layers.py plans by them, `layers.py check` and the validator report them):
  - spacing: strike targets of one side STRIKE_SPACING_KM apart; a strike target
    STRIKE_CLEAR_KM from anything but its own air defence; OBJECTIVE_SPACING_KM (0.3 km) is
    only the footprint clearance.
  - bases: inside BASE_KEEP_KM of a base only its own AAA / SHORAD and the builder's
    selective airfield target stand; the rear layer never takes an airfield's own buildings.
  - depth: strike targets in bands behind the front by target set (BANDS): tactical (ammo
    and fuel dumps, HQs, bridges) 10-40 km, operational (rail yards, depots, POL storage,
    garrisons) 30-100 km, strategic (power plants, refineries, industry, national HQs) where
    the real ones stand.
  - defence: an operational or strategic target gets AAA / SHORAD within 1-3 km, or stands
    under a medium/long-range SAM ring (COVER_KM).
  - ownership: a target at least OWNER_MARGIN_KM nearer its own base than any enemy base
    (the builder's clear-ground move is up to 1.5 km, and Retribution gives an objective to
    the nearest base).
  - a strike target is a compound of 2+ buildings, except power and comms nodes that feed
    the IADS (scenery.CAT_MIN).
  - bridges, rail yards, ports and refineries are the real map objects, not placeholder
    factories (scenery.py bridge / rail / port types).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

#: objective types that are strike targets (Retribution builds them as buildings to bomb)
STRIKE_TYPES = {"scenery", "strike", "power", "factory", "ammo", "command", "comms", "fuel", "ware"}
#: a strike target's own air defence: may stand beside it
DEFENCE_TYPES = {"aaa", "shorad", "shorad_west"}
#: medium / long-range SAMs: their ring covers what is under it
RING_TYPES = {"lorad", "lorad_west", "merad", "merad_west"}

STRIKE_SPACING_KM = 3.0
STRIKE_CLEAR_KM = 1.5
BASE_KEEP_KM = 3.0
OWNER_MARGIN_KM = 5.0
#: AAA / SHORAD within this of a target defends it; a MR/LR SAM within COVER_KM covers it
GUNS_KM = 5.0
COVER_KM = 20.0
#: depth bands behind the front (km): (name, from, to, what goes there)
BANDS = (("tactical", 10.0, 40.0, "ammo and fuel dumps, division HQs, bridges"),
         ("operational", 30.0, 100.0, "rail yards, depots, POL storage, army garrisons"),
         ("strategic", 0.0, 1e9, "power plants, refineries, industry, national HQs where the real ones stand"))
#: which band a target set belongs to (scenery categories and objective types)
BAND_OF = {"ammo": "tactical", "bridge": "tactical", "fuel": "tactical", "commandcenter": "tactical",
           "command": "tactical", "ware": "operational", "allycamp": "operational", "comms": "operational",
           "factory": "strategic", "power": "strategic", "oil": "strategic", "derrick": "strategic",
           "strike": "strategic"}

#: name words of a strike objective that should be the real map object (idea 5)
NAME_OBJECTS = (("bridge", r"\bbridge|\bbrücke|\bmost\b", "bridge"),
                ("rail", r"\brail|\bstation\b|\bbahnhof|\bjunction|\byard\b", "rail"),
                ("port", r"\bport\b|\bharbou?r|\bdocks?\b|\bpier\b", "port"),
                ("refinery", r"\brefiner", "fuel"))

#: the reference campaign (scorecard() of campaigns/starfighter_1968 at a574cd0, measured with
#: this file): per strike target, and the base clump. Grades: good up to 1.5x its rate, fair up
#: to 3x, else poor.
REFERENCE = {"name": "Starfighter 1968", "crowded": 0.066, "on_base": 0.115, "deep": 0.033,
             "undefended": 0.31, "base_clump": 4}


def km(a: float, b: float, c: float, d: float) -> float:
    x = (d - b) * math.cos(math.radians((a + c) / 2)) * 111.32
    y = (c - a) * 110.57
    return math.hypot(x, y)


def is_strike(o: dict) -> bool:
    return o["type"] in STRIKE_TYPES or o.get("airfield_target", False)


def target_set(o: dict) -> str:
    """The target set an objective belongs to: its scenery category (bridge, fuel, power...)
    or its type."""
    if o["type"] == "scenery":
        return str(o.get("category") or "").lower() or "strike"
    return o["type"]


def band_of(o: dict) -> str:
    return BAND_OF.get(target_set(o), "operational")


# ------------------------------------------------------------------ positions
def positions(S: dict, report: Optional[Path] = None) -> list[dict]:
    """The spec's objectives (layers.read_spec), moved where the builder put them (MOVED lines
    of build_report.txt) and with the builder's airfield targets added (SCENERY AIRFIELD lines),
    when the report is there."""
    objs = [dict(o) for o in S["objs"]]
    if report and report.is_file():
        rep = report.read_text(encoding="utf-8", errors="replace")
        moved = {m.group(1): (float(m.group(2)), float(m.group(3)))
                 for m in re.finditer(r"^MOVED\s+(.+?): \d+ m to \[([-\d.]+), ([-\d.]+)\]", rep, re.M)}
        for o in objs:
            if o["name"] in moved:
                o["lat"], o["lon"] = moved[o["name"]]
        for m in re.finditer(r"^SCENERY\s+AIRFIELD '(.+?)' \((\w+),.*?-> (.+?) \((\w+),", rep, re.M):
            b = S["bases"].get(m.group(3))
            if b:
                objs.append({"type": "scenery", "category": m.group(2), "name": m.group(1), "side": m.group(4),
                             "lat": b["lat"], "lon": b["lon"], "airfield_target": True})
    return objs


def nearest_base(S: dict, la: float, lo: float, side: Optional[str] = None,
                 foe_of: Optional[str] = None) -> tuple[Optional[str], float]:
    best = (None, 1e9)
    for n, b in S["bases"].items():
        if b["kind"] not in ("airfield", "fob"):
            continue
        if side and b["side"] != side:
            continue
        if foe_of and b["side"] in (foe_of, "neutral"):
            continue
        d = km(la, lo, b["lat"], b["lon"])
        if d < best[1]:
            best = (n, d)
    return best


def front_km(S: dict, la: float, lo: float) -> Optional[float]:
    return min((km(la, lo, a, b) for a, b in S["front_pts"]), default=None)


def defended(objs: list[dict], o: dict) -> bool:
    for p in objs:
        if p is o or p["side"] != o["side"]:
            continue
        d = km(o["lat"], o["lon"], p["lat"], p["lon"])
        if (p["type"] in DEFENCE_TYPES and d <= GUNS_KM) or (p["type"] in RING_TYPES and d <= COVER_KM):
            return True
    return False


# ------------------------------------------------------------------ F10 labels
#: the converter draws each strike site as a ring and a label (rc_draw targetLook: 14 px text
#: on a light background); at a theatre zoom of LABEL_M_PER_PX metres per pixel a label of n
#: characters is about n * 8 px wide and 20 px tall
LABEL_M_PER_PX = 60.0


def label_box(o: dict) -> tuple[float, float]:
    text = f"{o['name']}  {target_set(o).upper()}  8/8"
    return len(text) * 8 * LABEL_M_PER_PX / 1000, 20 * LABEL_M_PER_PX / 1000  # km


def label_clashes(objs: list[dict]) -> list[tuple[str, str]]:
    """Pairs of strike sites whose F10 labels overlap at a theatre zoom (about 1:200,000):
    what reads as a pile of text over one spot."""
    st = [o for o in objs if is_strike(o)]
    out = []
    for i, a in enumerate(st):
        wa, ha = label_box(a)
        for b in st[i + 1:]:
            wb, hb = label_box(b)
            dx = abs(b["lon"] - a["lon"]) * 111.32 * math.cos(math.radians(a["lat"]))
            dy = abs(b["lat"] - a["lat"]) * 110.57
            if dx < (wa + wb) / 2 and dy < (ha + hb) / 2:
                out.append((a["name"], b["name"]))
    return out


# ------------------------------------------------------------------ scorecard
def scorecard(S: dict, report: Optional[Path] = None) -> dict[str, Any]:
    """The five crowding and depth numbers of the ideas Doc, per campaign."""
    objs = positions(S, report)
    st = [o for o in objs if is_strike(o)]
    n = max(len(st), 1)
    crowded = 0
    for o in st:
        if any(p is not o and km(o["lat"], o["lon"], p["lat"], p["lon"]) < 2.0 for p in st):
            crowded += 1
    on_base = sum(1 for o in st if nearest_base(S, o["lat"], o["lon"])[1] <= BASE_KEEP_KM)
    bands = {"front": 0, "tactical": 0, "operational": 0, "deep": 0}
    for o in st:
        f = front_km(S, o["lat"], o["lon"])
        if f is None:
            continue
        bands["front" if f < 10 else "tactical" if f <= 40 else "operational" if f <= 100 else "deep"] += 1
    undefended = [o["name"] for o in st if not defended(objs, o)]
    clump, clump_at = 0, ""
    for bn, b in S["bases"].items():
        if b["kind"] not in ("airfield", "fob"):
            continue
        k = sum(1 for o in objs if km(o["lat"], o["lon"], b["lat"], b["lon"]) <= BASE_KEEP_KM)
        if k > clump:
            clump, clump_at = k, bn
    labels = label_clashes(objs)

    def grade(rate: float, ref: float) -> str:
        return "good" if rate <= ref * 1.5 + 1e-9 else "fair" if rate <= ref * 3 + 1e-9 else "poor"

    r = REFERENCE
    return {"strike": len(st), "crowded": crowded, "on_base": on_base, "bands": bands,
            "undefended": len(undefended), "undefended_names": undefended, "base_clump": clump,
            "base_clump_at": clump_at, "label_clashes": len(labels),
            "grades": {"crowded": grade(crowded / n, r["crowded"]), "on_base": grade(on_base / n, r["on_base"]),
                       "deep": grade(bands["deep"] / n, r["deep"]),
                       "undefended": grade(len(undefended) / n, r["undefended"]),
                       "base_clump": "good" if clump <= r["base_clump"] * 1.5 else
                       "fair" if clump <= r["base_clump"] * 2 else "poor"}}


def scorecard_text(sc: dict) -> str:
    g = sc["grades"]
    b = sc["bands"]
    return "\n".join([
        f"== Strike targets: crowding and depth (scorecard; reference {REFERENCE['name']})",
        f"   strike targets             {sc['strike']}",
        f"   with another within 2 km   {sc['crowded']:4}   {g['crowded']}",
        f"   within {BASE_KEEP_KM:g} km of a base       {sc['on_base']:4}   {g['on_base']}",
        f"   behind the front           0-10 km {b['front']}, 10-40 km {b['tactical']}, 40-100 km {b['operational']}, "
        f"over 100 km {b['deep']}   {g['deep']}",
        f"   no air defence near        {sc['undefended']:4}   {g['undefended']}"
        + (f"   ({', '.join(sc['undefended_names'][:5])}{' ...' if sc['undefended'] > 5 else ''})"
           if sc["undefended"] else ""),
        f"   most objectives round one base (3 km)  {sc['base_clump']} at {sc['base_clump_at']}   {g['base_clump']}",
        f"   F10 labels that overlap    {sc['label_clashes']}",
    ])


# ------------------------------------------------------------------ warnings
def check_lines(S: dict, report: Optional[Path] = None) -> list[tuple[str, str]]:
    """[(level, text)] for `layers.py check` and the validator: the rules in the docstring."""
    objs = positions(S, report)
    out: list[tuple[str, str]] = []
    st = [o for o in objs if is_strike(o) and not o.get("airfield_target")]
    close = []
    for i, a in enumerate(st):
        for b in st[i + 1:]:
            if a["side"] == b["side"]:
                d = km(a["lat"], a["lon"], b["lat"], b["lon"])
                if d < STRIKE_SPACING_KM:
                    close.append((a["name"], b["name"], d))
    if close:
        out.append(("warn", f"strike targets crowded: {len(close)} pairs of one side closer than "
                            f"{STRIKE_SPACING_KM:g} km (" + ", ".join(f"{a} / {b} {d:.1f} km" for a, b, d in close[:5])
                    + (" ..." if len(close) > 5 else "") + "): merge them into one compound target "
                    "(`categories:`) or move one to its depth band"))
    beside = []
    for a in st:
        for b in objs:
            if b is a or is_strike(b) or ((b["type"] in DEFENCE_TYPES or b["type"] in RING_TYPES)
                                           and b["side"] == a["side"]):
                continue  # its own air defence stands beside it
            d = km(a["lat"], a["lon"], b["lat"], b["lon"])
            if d < STRIKE_CLEAR_KM:
                beside.append((a["name"], b["name"], d))
    if beside:
        out.append(("warn", f"strike targets on top of other objectives: " + ", ".join(
            f"{a} / {b} {d * 1000:.0f} m" for a, b, d in beside[:5]) + (" ..." if len(beside) > 5 else "")
            + f" (keep {STRIKE_CLEAR_KM:g} km; only the target's own AAA / SHORAD stands beside it)"))
    hug = []
    for o in objs:
        if o["type"] in DEFENCE_TYPES or o.get("airfield_target") or o.get("fixed"):
            continue
        n, d = nearest_base(S, o["lat"], o["lon"])
        if n and d <= BASE_KEEP_KM:
            hug.append(f"{o['name']} ({d:.1f} km from {n})")
    if hug:
        out.append(("warn", f"{len(hug)} objectives inside {BASE_KEEP_KM:g} km of a base: " + ", ".join(hug[:6])
                    + (" ..." if len(hug) > 6 else "") + " (only the base's own AAA / SHORAD and the builder's "
                    "airfield target stand there; Retribution already targets runways and parked aircraft)"))
    thin = []
    for o in st:
        own_n, own_d = nearest_base(S, o["lat"], o["lon"], side=o["side"])
        foe_n, foe_d = nearest_base(S, o["lat"], o["lon"], foe_of=o["side"])
        if own_n and foe_n and foe_d - own_d < OWNER_MARGIN_KM:
            thin.append(f"{o['name']} ({own_d:.0f} km from {own_n}, {foe_d:.0f} km from {foe_n})")
    if thin:
        out.append(("warn", f"ownership margin: {len(thin)} targets less than {OWNER_MARGIN_KM:g} km nearer their "
                            f"own base than an enemy base: " + ", ".join(thin[:5]) + (" ..." if len(thin) > 5 else "")
                    + " (the builder may move them 1.5 km and flip the owner: move them back)"))
    out += name_object_lines(S, objs)
    sc = scorecard(S, report)
    if sc["label_clashes"]:
        out.append(("warn", f"{sc['label_clashes']} pairs of strike-site labels overlap on the F10 map at theatre "
                            f"zoom (targets.py label_clashes): spread those sites or shorten their names"))
    return out


def name_object_lines(S: dict, objs: list[dict]) -> list[tuple[str, str]]:
    """A placeholder `strike` / `factory` / `ware` objective whose name says bridge, rail,
    port or refinery while the real map object is within 1 km: use the map object."""
    out = []
    try:
        import scenery

        rows = scenery.load(S["theater"])
    except Exception:  # noqa: BLE001 - no dump for this map
        return out
    if not rows:
        return out
    for o in objs:
        if o["type"] == "scenery" or o["type"] not in ("strike", "factory", "ware", "ammo", "fuel"):
            continue
        for word, rx, kind in NAME_OBJECTS:
            if not re.search(rx, str(o["name"]), re.I):
                continue
            hit = None
            for b in scenery.nearby(S["theater"], o["lat"], o["lon"], 1.0):
                t = b[1]["type"] if isinstance(b, tuple) else b["type"]
                if (kind == "bridge" and scenery.is_bridge(t)) or (kind == "rail" and scenery.RAIL_RX.search(t)) \
                        or (kind == "port" and scenery.PORT_RX.search(t)) \
                        or (kind == "fuel" and scenery.category_of(t) == "fuel"):
                    hit = t
                    break
            if hit:
                out.append(("warn", f"{o['name']}: a `{o['type']}` placeholder, but the real {word} is a map object "
                                    f"within 1 km ({hit}): make it `type: scenery, category: "
                                    f"{'bridge' if kind == 'bridge' else 'ware' if kind in ('rail', 'port') else 'fuel'}`"))
            break
    return out


# ------------------------------------------------------------------ CLI
def campaign_specs() -> list[Path]:
    import _ret

    root = _ret.CONVERTER / "campaigns"
    return sorted(p for p in root.glob("*/*.spec.yaml") if not p.parent.name.startswith("_"))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("specs", nargs="*", type=Path)
    p.add_argument("--all", action="store_true", help="every campaign in <converter>/campaigns")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    import layers

    specs = campaign_specs() if a.all else a.specs
    for spec in specs:
        S = layers.read_spec(spec.resolve())
        rep = spec.parent / "build_report.txt"
        sc = scorecard(S, rep)
        if a.json:
            print(json.dumps({"campaign": spec.parent.name, **{k: v for k, v in sc.items() if k != "undefended_names"}}))
            continue
        print(f"\n# {spec.parent.name}")
        print(scorecard_text(sc))
        for lvl, text in check_lines(S, rep):
            print(("WARNING: " if lvl == "warn" else "") + text)


if __name__ == "__main__":
    main()
