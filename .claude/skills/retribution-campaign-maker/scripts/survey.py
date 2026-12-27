"""Surveys example Retribution campaigns (yaml + miz) and reports how their authors build
them: control points, squadron setups, objective placement distances, route waypoint
spacing, convoy spawns, FOB pads, CTLD zones, settings and naming.

    python survey.py [FOLDER_OR_YAML ...] [--out DIR] [--min-version 10.0]

Default input: the converter's dcs-retribution-dev\\resources\\campaigns. Writes
DIR/survey.json (every campaign) and DIR/survey.md (the distributions). The .miz is read
as Lua directly (no terrain load); airfield positions come from airport_cache.py.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402
import airport_cache  # noqa: E402

import yaml  # noqa: E402

CJTF_BLUE, CJTF_RED = 80, 81


def ids():
    from dcs.planes import A_10A, AJS37, C_130, F_15C
    from dcs.ships import HandyWind, LHA_Tarawa, Stennis, USS_Arleigh_Burke_IIa
    from dcs.statics import Fortification, Warehouse
    from dcs.vehicles import AirDefence as AD, Armor, MissilesSS, Unarmed

    return {
        "offmap": {F_15C.id}, "gs": {A_10A.id}, "gs_road": {AJS37.id}, "gs_large": {C_130.id},
        "carrier": {Stennis.id}, "lha": {LHA_Tarawa.id}, "route": {Armor.M_113.id}, "lane": {HandyWind.id},
        "convoy_spawn": {Armor.M1043_HMMWV_Armament.id}, "fob": {Unarmed.SKP_11.id},
        "fob_invisible": {Unarmed.M_818.id}, "fob_neutral": {Unarmed.KrAZ6322.id},
        "oil": {Fortification.Oil_platform.id}, "ship": {USS_Arleigh_Burke_IIa.id},
        "missile": {MissilesSS.Scud_B.id}, "coastal": {MissilesSS.hy_launcher.id},
        "command": {Fortification._Command_Center.id}, "comms": {Fortification.Comms_tower_M.id},
        "power": {Fortification.GeneratorF.id},
        "lorad": {AD.Patriot_ln.id, AD.S_300PS_5P85C_ln.id, AD.S_300PS_5P85D_ln.id},
        "merad": {AD.Hawk_ln.id, AD.S_75M_Volhov.id, AD.x_5p73_s_125_ln.id, AD.NASAMS_LN_B.id, AD.NASAMS_LN_C.id},
        "shorad": {AD.M1097_Avenger.id, AD.rapier_fsa_launcher.id, AD.x_2S6_Tunguska.id, AD.Strela_1_9P31.id},
        "aaa": {AD.flak18.id, AD.Vulcan.id, AD.ZSU_23_4_Shilka.id}, "ewr": {AD.x_1L13_EWR.id},
        "armor": {Armor.M_1_Abrams.id}, "factory": {Fortification.Workshop_A.id},
        "ammo": {Warehouse._Ammunition_depot.id}, "motorpool": {Fortification.Garage_A.id},
        "strike": {Fortification.Tech_combine.id},
        "pad_invisible": {"Invisible FARP"}, "pad_single": {"SINGLE_HELIPAD"}, "pad_farp": {"FARP"},
    }


def lv(t):
    """Lua array (dict 1..n) -> list."""
    if isinstance(t, dict):
        return [t[k] for k in sorted(t) if isinstance(k, int)]
    return list(t or [])


def dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def pct(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    lo, hi = math.floor(k), math.ceil(k)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def summary(xs, scale=1.0, nd=1):
    xs = [x * scale for x in xs if x is not None]
    if not xs:
        return "-"
    return (f"n={len(xs)} p10={pct(xs, .1):.{nd}f} median={statistics.median(xs):.{nd}f} "
            f"p90={pct(xs, .9):.{nd}f} max={max(xs):.{nd}f}")


def survey_one(yaml_path: Path, T: dict) -> dict | None:
    with open(yaml_path, encoding="utf-8") as f:
        y = yaml.safe_load(f) or {}
    if "miz" not in y:
        return None
    miz = yaml_path.parent / y["miz"]
    if not miz.is_file():
        return None
    from dcs import lua

    z = zipfile.ZipFile(miz)
    m = lua.loads(z.read("mission").decode("utf-8", "replace"))["mission"]
    try:
        wh = lua.loads(z.read("warehouses").decode("utf-8", "replace"))["warehouses"]
    except KeyError:
        wh = {"airports": {}}
    theater = str(y.get("theater", "?"))
    try:
        aps = {a["id"]: a for a in airport_cache.load(theater)}
    except SystemExit:
        aps = {}

    rec = {"file": yaml_path.name, "name": y.get("name"), "theater": theater, "version": str(y.get("version", "0")),
           "performance": y.get("performance"), "start": str(y.get("recommended_start_date", "")),
           "factions": {s: ("inline:" + str(v.get("name"))) if isinstance(v, dict) else v
                        for s, v in (("blue", y.get("recommended_player_faction")),
                                     ("red", y.get("recommended_enemy_faction")))},
           "money": [y.get("recommended_player_money"), y.get("recommended_enemy_money")],
           "income": [y.get("recommended_player_income_multiplier"), y.get("recommended_enemy_income_multiplier")],
           "settings": sorted((y.get("settings") or {}).keys()), "advanced_iads": bool(y.get("advanced_iads")),
           "iads_config": len(y.get("iads_config") or []), "ground_forces": len(y.get("ground_forces") or {}),
           "carriers_override": bool(y.get("carriers"))}

    # ---- squadrons
    sq = y.get("squadrons") or {}
    entries = [e for v in sq.values() for e in (v or [])]
    rec["squadrons"] = {
        "bases": len(sq), "count": len(entries),
        "sizes": [e.get("size") for e in entries if e.get("size")],
        "primary": Counter(str(e.get("primary")) for e in entries),
        "secondary": Counter(("list" if isinstance(e.get("secondary"), list) else str(e.get("secondary")))
                             for e in entries),
        "aircraft_options": [len(e.get("aircraft") or []) for e in entries],
        "named": sum(1 for e in entries if e.get("name")),
        "per_base": [len(v or []) for v in sq.values()],
        "key_kind": Counter("id" if isinstance(k, int) else "name" for k in sq),
    }

    # ---- control points
    cps = []  # (kind, side, (x, y), name)
    for k, a in (wh.get("airports") or {}).items():
        coal = str(a.get("coalition", "NEUTRAL")).upper()
        dyn = bool(a.get("dynamicSpawn"))
        if coal in ("BLUE", "RED") or (coal == "NEUTRAL" and dyn):
            side = "neutral" if dyn else coal.lower()
            ap = aps.get(int(k))
            if ap:
                cps.append(("airfield", side, (ap["x"], ap["y"]), ap["name"], bool(a.get("unlimitedAircrafts"))))
    groups = defaultdict(list)  # category -> [(group, country_id, kind)]
    rev = {t: cat for cat, ts in T.items() for t in ts}
    for side in ("blue", "red"):
        for c in lv((m["coalition"].get(side) or {}).get("country")):
            cid = c.get("id")
            for kind in ("vehicle", "static", "ship", "plane", "helicopter"):
                for g in lv((c.get(kind) or {}).get("group")):
                    units = lv(g.get("units"))
                    if not units:
                        continue
                    cat = rev.get(units[0].get("type"))
                    groups[cat or "other"].append((g, cid, kind, units[0]))
    for cat, kind in (("fob", "fob"), ("fob_invisible", "fob"), ("fob_neutral", "fob"), ("carrier", "carrier"),
                      ("lha", "lha"), ("offmap", "offmap")):
        for g, cid, _, u in groups.get(cat, []):
            side = "neutral" if cat == "fob_neutral" else ("blue" if cid == CJTF_BLUE else "red")
            cps.append((kind, side, (g.get("x", u["x"]), g.get("y", u["y"])), str(g.get("name")),
                        bool(g.get("lateActivation"))))
    land = [c for c in cps if c[0] in ("airfield", "fob")]
    rec["cps"] = Counter(f"{c[0]}:{c[1]}" for c in cps)
    rec["invert_marked"] = sum(1 for c in cps if c[4])

    def nearest(p, naval=False):
        pool = [c for c in cps if c[0] in ("airfield", "fob") or (naval and c[0] in ("carrier", "lha"))]
        if not pool:
            return None, None
        c = min(pool, key=lambda c: dist(p, c[2]))
        return c, dist(p, c[2])

    # ---- objectives: distance to owning CP, heading set, names, country
    obj = {}
    for cat in ("lorad", "merad", "shorad", "aaa", "ewr", "armor", "missile", "coastal", "ship", "factory", "ammo",
                "motorpool", "strike", "oil", "command", "comms", "power"):
        ds, heads, names, own = [], 0, [], Counter()
        for g, cid, _, u in groups.get(cat, []):
            c, d = nearest((u["x"], u["y"]), naval=cat == "ship")
            if d is not None:
                ds.append(d)
                own[c[1]] += 1
            if abs(float(u.get("heading", 0) or 0)) > 1e-3:
                heads += 1
            names.append(str(g.get("name")))
        if ds or names:
            obj[cat] = {"n": len(names), "dist_m": ds, "heading_set": heads, "names": names[:6], "owners": own}
    rec["objectives"] = obj
    rec["objectives_per_cp"] = round(sum(o["n"] for o in obj.values()) / max(1, len(land)), 1)

    # ---- supply routes
    routes = []
    for g, cid, _, u in groups.get("route", []):
        pts = [(p["x"], p["y"]) for p in lv((g.get("route") or {}).get("points"))]
        acts = Counter(str(p.get("action")) for p in lv((g.get("route") or {}).get("points")))
        if len(pts) < 2:
            continue
        segs = [dist(a, b) for a, b in zip(pts, pts[1:])]
        _, d0 = nearest(pts[0])
        _, d1 = nearest(pts[-1])
        straight = dist(pts[0], pts[-1])
        routes.append({"name": str(g.get("name")), "points": len(pts), "len_m": sum(segs), "straight_m": straight,
                       "segs": segs, "end_dist_m": [d0, d1], "actions": acts})
    rec["routes"] = routes
    spawns = []
    for g, cid, _, u in groups.get("convoy_spawn", []):
        pts = [(p["x"], p["y"]) for p in lv((g.get("route") or {}).get("points"))]
        spawns.append({"points": len(pts), "len_m": sum(dist(a, b) for a, b in zip(pts, pts[1:])),
                       "to_cp_m": nearest(pts[0])[1] if pts else None})
    rec["convoy_spawns"] = spawns
    rec["lanes"] = [len(lv((g.get("route") or {}).get("points"))) for g, *_ in groups.get("lane", [])]

    # ---- FOB pads and ground spawns
    pads = []
    for cat in ("pad_invisible", "pad_single", "pad_farp"):
        for g, cid, _, u in groups.get(cat, []):
            c, d = nearest((u["x"], u["y"]))
            pads.append({"type": cat, "cp_kind": c[0] if c else None, "cp": c[3] if c else None, "dist_m": d})
    rec["pads"] = pads
    rec["ground_spawns"] = {k: len(groups.get(k, [])) for k in ("gs", "gs_road", "gs_large")}

    # ---- trigger zones
    zones = lv((m.get("triggers") or {}).get("zones"))
    cp_names = [c[3] for c in cps]
    ctld = [z for z in zones if " CTLD" in str(z.get("name"))]
    rec["ctld"] = [{"radius": z.get("radius"), "cp": next((n for n in cp_names if str(z["name"]).startswith(n)), None),
                    "dist_m": nearest((z["x"], z["y"]))[1]} for z in ctld]
    rec["rebel_zones"] = sum(1 for z in zones if str(z.get("name", "")).startswith("Rebels"))

    def col(z):
        c = lv(z.get("color")) or [1, 1, 1, 1]
        return tuple(round(float(v), 2) for v in c[:3])

    rec["scenery_groups"] = sum(1 for z in zones if col(z) == (0.0, 0.0, 1.0))
    rec["scenery_buildings"] = sum(1 for z in zones if col(z) == (1.0, 1.0, 1.0) and " CTLD" not in str(z.get("name"))
                                   and "Rebels" not in str(z.get("name")))
    rec["influence_zones"] = sum(1 for z in zones if col(z) == (1.0, 0.0, 0.0) and lv(z.get("properties")))
    return rec


def report(recs: list[dict], min_version: float) -> str:
    def ver(r):
        try:
            return float(".".join(r["version"].split(".")[:2]))
        except ValueError:
            return 0.0

    cur = [r for r in recs if ver(r) >= min_version]
    out = [f"# Retribution campaign survey", "",
           f"{len(recs)} campaigns read; {len(cur)} at format >= {min_version} are summarised below "
           "(distances in km unless noted).", ""]
    vc = Counter(r["version"] for r in recs)
    out += ["## Formats", ", ".join(f"{k}: {v}" for k, v in sorted(vc.items())), ""]
    out += ["## Theaters", ", ".join(f"{k}: {v}" for k, v in Counter(r["theater"] for r in cur).most_common()), ""]

    out += ["## Control points per campaign"]
    for key in ("airfield:blue", "airfield:red", "airfield:neutral", "fob:blue", "fob:red", "fob:neutral",
                "carrier:blue", "carrier:red", "lha:blue", "offmap:blue", "offmap:red"):
        out.append(f"- {key}: {summary([r['cps'].get(key, 0) for r in cur], nd=0)}")
    out.append(f"- objectives per land CP: {summary([r['objectives_per_cp'] for r in cur])}")
    out.append(f"- campaigns marking invert bases: {sum(1 for r in cur if r['invert_marked'])}/{len(cur)}")
    out.append("")

    out += ["## Squadrons"]
    out.append(f"- squadrons per campaign: {summary([r['squadrons']['count'] for r in cur], nd=0)}")
    out.append(f"- squadrons per base: {summary([x for r in cur for x in r['squadrons']['per_base']], nd=0)}")
    out.append(f"- size (when given): {summary([x for r in cur for x in r['squadrons']['sizes']], nd=0)}; "
               f"campaigns giving sizes: {sum(1 for r in cur if r['squadrons']['sizes'])}/{len(cur)}")
    pc = Counter()
    sc = Counter()
    for r in cur:
        pc.update(r["squadrons"]["primary"])
        sc.update(r["squadrons"]["secondary"])
    out.append("- primary tasks: " + ", ".join(f"{k} {v}" for k, v in pc.most_common()))
    out.append("- secondary: " + ", ".join(f"{k} {v}" for k, v in sc.most_common()))
    out.append(f"- aircraft options per squadron: {summary([x for r in cur for x in r['squadrons']['aircraft_options']], nd=0)}")
    out.append(f"- named squadrons: {sum(r['squadrons']['named'] for r in cur)} of "
               f"{sum(r['squadrons']['count'] for r in cur)}")
    kk = Counter()
    for r in cur:
        kk.update(r["squadrons"]["key_kind"])
    out.append(f"- base keys: {dict(kk)}")
    out.append("")

    out += ["## Objective distance from the owning control point (km)", "",
            "| type | sites | p10 | median | p90 | max | heading set |", "|---|---|---|---|---|---|---|"]
    cats = sorted({c for r in cur for c in r["objectives"]})
    for c in cats:
        ds = [d / 1000 for r in cur for d in r["objectives"].get(c, {}).get("dist_m", [])]
        n = sum(r["objectives"].get(c, {}).get("n", 0) for r in cur)
        hs = sum(r["objectives"].get(c, {}).get("heading_set", 0) for r in cur)
        if ds:
            out.append(f"| {c} | {n} | {pct(ds, .1):.1f} | {statistics.median(ds):.1f} | {pct(ds, .9):.1f} | "
                       f"{max(ds):.1f} | {100 * hs / max(1, n):.0f}% |")
    out.append("")
    out += ["Group name samples:"]
    for c in cats:
        names = [n for r in cur for n in r["objectives"].get(c, {}).get("names", [])][:8]
        out.append(f"- {c}: {', '.join(names)}")
    out.append("")

    rs = [x for r in cur for x in r["routes"]]
    out += ["## Supply routes (M113)"]
    out.append(f"- routes per campaign: {summary([len(r['routes']) for r in cur], nd=0)}")
    out.append(f"- waypoints per route (incl. ends): {summary([x['points'] for x in rs], nd=0)}")
    out.append(f"- route length: {summary([x['len_m'] for x in rs], 1 / 1000)}")
    out.append(f"- waypoint spacing: {summary([s for x in rs for s in x['segs']], 1 / 1000, 2)}")
    out.append(f"- length / straight line: {summary([x['len_m'] / x['straight_m'] for x in rs if x['straight_m'] > 0], nd=2)}")
    out.append(f"- km of route per waypoint: {summary([x['len_m'] / 1000 / max(1, x['points'] - 1) for x in rs])}")
    out.append(f"- first/last waypoint from its CP: {summary([d for x in rs for d in x['end_dist_m'] if d is not None], 1 / 1000, 2)}")
    ac = Counter()
    for x in rs:
        ac.update(x["actions"])
    out.append(f"- waypoint actions: {dict(ac)}")
    sp = [x for r in cur for x in r["convoy_spawns"]]
    out.append(f"- campaigns with convoy spawns (Scout HMMWV): {sum(1 for r in cur if r['convoy_spawns'])}/{len(cur)}; "
               f"spawn length {summary([x['len_m'] for x in sp], 1 / 1000, 2)}; "
               f"from CP {summary([x['to_cp_m'] for x in sp], 1 / 1000, 2)}")
    out.append(f"- shipping lanes: {sum(len(r['lanes']) for r in cur)} in "
               f"{sum(1 for r in cur if r['lanes'])} campaigns; points {summary([x for r in cur for x in r['lanes']], nd=0)}")
    out.append("")

    pads = [p for r in cur for p in r["pads"]]
    out += ["## Helipads, ground spawns, zones"]
    for t in ("pad_invisible", "pad_single", "pad_farp"):
        ps = [p for p in pads if p["type"] == t]
        out.append(f"- {t}: {len(ps)} (at FOBs {sum(1 for p in ps if p['cp_kind'] == 'fob')}); "
                   f"from CP {summary([p['dist_m'] for p in ps], 1 / 1000, 2)}")
    per_fob = Counter((r["file"], p["cp"]) for r in cur for p in r["pads"] if p["cp_kind"] == "fob")
    out.append(f"- pads per FOB that has pads: {summary(list(per_fob.values()), nd=0)}")
    gs = Counter()
    for r in cur:
        gs.update(r["ground_spawns"])
    out.append(f"- ground spawns: {dict(gs)}")
    ct = [c for r in cur for c in r["ctld"]]
    out.append(f"- CTLD zones: {len(ct)} in {sum(1 for r in cur if r['ctld'])} campaigns; radius m "
               f"{summary([c['radius'] for c in ct], nd=0)}; from CP {summary([c['dist_m'] for c in ct], 1 / 1000, 2)}")
    out.append(f"- scenery objective groups (blue zones): {sum(r['scenery_groups'] for r in cur)} in "
               f"{sum(1 for r in cur if r['scenery_groups'])} campaigns")
    out.append(f"- influence zones: {sum(r['influence_zones'] for r in cur)}; rebel zones: {sum(r['rebel_zones'] for r in cur)}")
    out.append("")

    out += ["## Economy, settings, factions"]
    out.append(f"- player money: {summary([r['money'][0] for r in cur if r['money'][0]], nd=0)}; "
               f"enemy money: {summary([r['money'][1] for r in cur if r['money'][1]], nd=0)}")
    out.append(f"- income multipliers blue/red: {summary([r['income'][0] for r in cur if r['income'][0]], nd=2)} / "
               f"{summary([r['income'][1] for r in cur if r['income'][1]], nd=2)}")
    st = Counter(k for r in cur for k in r["settings"])
    out.append("- settings used: " + ", ".join(f"{k} {v}" for k, v in st.most_common(30)))
    out.append(f"- advanced IADS: {sum(r['advanced_iads'] for r in cur)}; iads_config: "
               f"{sum(1 for r in cur if r['iads_config'])}; ground_forces: {sum(1 for r in cur if r['ground_forces'])}; "
               f"carrier overrides: {sum(r['carriers_override'] for r in cur)}")
    out.append(f"- in-line factions: {sum(1 for r in cur for v in r['factions'].values() if str(v).startswith('inline'))}")
    out.append(f"- performance: {dict(Counter(r['performance'] for r in cur))}")
    out.append("")
    out += ["## Campaigns", "", "| file | ver | map | CPs | routes | wp/route | km/wp | sqn | objectives | spawns | CTLD |",
            "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(cur, key=lambda r: r["file"]):
        rs_ = r["routes"]
        wp = statistics.median([x["points"] for x in rs_]) if rs_ else 0
        kmwp = statistics.median([x["len_m"] / 1000 / max(1, x["points"] - 1) for x in rs_]) if rs_ else 0
        out.append(f"| {r['file']} | {r['version']} | {r['theater']} | {sum(r['cps'].values())} | {len(rs_)} | "
                   f"{wp:.0f} | {kmwp:.1f} | {r['squadrons']['count']} | "
                   f"{sum(o['n'] for o in r['objectives'].values())} | {len(r['convoy_spawns'])} | {len(r['ctld'])} |")
    return "\n".join(out) + "\n"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("inputs", nargs="*", type=Path)
    p.add_argument("--out", type=Path, default=Path(__file__).resolve().parent.parent / "data")
    p.add_argument("--min-version", type=float, default=10.0)
    p.add_argument("--include-skill", action="store_true",
                   help="also survey campaigns this skill built (skipped by default: not examples)")
    a = p.parse_args()
    paths = []
    for i in (a.inputs or [_ret.RETRIBUTION / "resources" / "campaigns"]):
        paths += sorted(i.glob("*.yaml")) if i.is_dir() else [i]
    T = ids()
    recs = []
    for path in paths:
        if not a.include_skill and "Built by the retribution-campaign-maker" in path.read_text(encoding="utf-8", errors="replace")[:600]:
            continue  # our own campaigns are not examples
        try:
            r = survey_one(path, T)
        except Exception as ex:  # noqa: BLE001 - one broken example must not stop the survey
            print(f"skip {path.name}: {type(ex).__name__}: {ex}")
            continue
        if r:
            recs.append(r)
            print(f"{path.name}: {sum(r['cps'].values())} CPs, {len(r['routes'])} routes", flush=True)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "survey.json").write_text(json.dumps(recs, indent=1, default=str), encoding="utf-8")
    (a.out / "survey.md").write_text(report(recs, a.min_version), encoding="utf-8")
    print(f"\nWrote {a.out / 'survey.md'} and survey.json ({len(recs)} campaigns)")


if __name__ == "__main__":
    main()
