"""Builds a Retribution campaign (.miz template + .yaml descriptor + faction files) from
one spec file. The spec format is in ../references/spec-format.md.

    python build_campaign.py SPEC.yaml [--out FOLDER] [--install] [--osm]

DCS's own things come first (ingame.py; campaign.ingame: false turns it off): a FOB at a DCS
heliport uses that heliport's pads, a FOB in a DCS barracks uses its buildings, and a
placeholder building next to a map building of its kind becomes that building (IN-GAME lines
in build_report.txt).

Placement checks (objectives, FOB compounds, FARP pads): the DCS map's own raster charts
(dcs_landclass.py: no chart town, forest or water in the footprint) and Retribution's
landmap; OpenStreetMap via Overpass only with --osm or campaign.use_osm: true. Every route
waypoint, end and convoy spawn point is checked against the chart roads (ROADCHK and
OFF-ROAD lines in build_report.txt, one summary warning).

Writes FOLDER/<id>/ (default: <converter>\\campaigns\\<id>\\):
    <id>.yaml         campaign descriptor (factions written in-line, so it is self-contained)
    <id>.miz          campaign template with Retribution's placeholder units
    factions/*.json   each custom faction, also usable on its own
    <id>.spec.yaml    copy of the spec it was built from
    build_report.txt  every placed object, its owning control point and any warnings

--install also copies the campaign to Saved Games\\DCS\\Retribution\\Campaigns (the
Retribution app) and to the converter's dcs-retribution-dev\\resources\\campaigns (so it
is in convert.bat's menu), and each faction json to both Retribution Factions folders.

Placeholder rules come from Retribution's mizcampaignloader.py: SAMs, EWRs, ships,
missile/coastal sites and oil platforms are only read from CJTF Red and factories only
from CJTF Blue; supply routes, shipping lanes and convoy spawns only from CJTF Blue.
Who OWNS an objective is decided by the nearest control point, never by its country.
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402
import ingame  # noqa: E402
import pad_ground  # noqa: E402
import pad_site  # noqa: E402

import yaml  # noqa: E402

CAMPAIGN_FORMAT = "10.9"
#: Converter play styles a spec may ask for (campaign.style); see converter/acecombat.py.
STYLES = ("ace_combat",)
#: Objective types the converter's SAM-template move may shift (sam_templates.py).
AIR_DEFENCE_TYPES = ("lorad", "lorad_west", "merad", "merad_west", "shorad", "shorad_west", "aaa", "ewr")

#: objective type -> (country it must be in: "red"/"blue"/"side", kind, unit class path)
OBJECTIVES: dict[str, tuple[str, str, str]] = {
    "lorad": ("red", "vehicle", "AirDefence.S_300PS_5P85C_ln"),
    "lorad_west": ("red", "vehicle", "AirDefence.Patriot_ln"),
    "merad": ("red", "vehicle", "AirDefence.x_5p73_s_125_ln"),
    "merad_west": ("red", "vehicle", "AirDefence.Hawk_ln"),
    "shorad": ("red", "vehicle", "AirDefence.x_2S6_Tunguska"),
    "shorad_west": ("red", "vehicle", "AirDefence.M1097_Avenger"),
    "aaa": ("side", "vehicle", "AirDefence.ZSU_23_4_Shilka"),
    "ewr": ("red", "vehicle", "AirDefence.x_1L13_EWR"),
    "armor": ("side", "vehicle", "Armor.M_1_Abrams"),
    "missile": ("red", "vehicle", "MissilesSS.Scud_B"),
    "coastal": ("red", "vehicle", "MissilesSS.hy_launcher"),
    "ship": ("red", "ship", "USS_Arleigh_Burke_IIa"),
    "factory": ("blue", "static", "Fortification.Workshop_A"),
    "ammo": ("side", "static", "Warehouse._Ammunition_depot"),
    "motorpool": ("side", "static", "Fortification.Garage_A"),
    "strike": ("side", "static", "Fortification.Tech_combine"),
    "oil": ("red", "static", "Fortification.Oil_platform"),
    "command": ("side", "static", "Fortification._Command_Center"),
    "comms": ("side", "static", "Fortification.Comms_tower_M"),
    "power": ("side", "static", "Fortification.GeneratorF"),
}
#: The "_west" placeholders only change what the mission editor shows.
SAM_PLACEHOLDER_HINT = {"lorad": "S-300PS TEL", "lorad_west": "Patriot LN", "merad": "SA-3 LN",
                        "merad_west": "Hawk LN", "shorad": "Tunguska", "shorad_west": "Avenger"}

#: scenery category -> placeholder objective used until the map's buildings are imported
#: (`fallback:` on the objective overrides; `fallback: none` keeps it out)
SCENERY_FALLBACK = {"power": "power", "fuel": "strike", "factory": "factory", "ware": "strike", "oil": "strike",
                    "derrick": "strike", "ammo": "ammo", "comms": "comms", "commandcenter": "command"}

#: minimum distance from an enemy airfield to a FOB or airfield (nm); campaign.min_standoff_nm overrides
FOB_STANDOFF_NM = 20.0

#: Retribution refuses motorpools inside a base's ~2 NM capture zone.
MOTORPOOL_MIN_M = 3300
#: what may stand on one of DCS's prepared SAM sites (sam_emplacements.py)
AIR_DEFENCE = ("lorad", "lorad_west", "merad", "merad_west", "shorad", "shorad_west", "ewr", "aaa")

BLUE = "Combined Joint Task Forces Blue"
RED = "Combined Joint Task Forces Red"


class Builder:
    def __init__(self, spec: dict[str, Any], spec_path: Path, out_root: Path) -> None:
        import dcs

        self.spec = spec
        self.spec_path = spec_path
        c = spec["campaign"]
        self.id = re.sub(r"[^A-Za-z0-9_]+", "_", str(c["id"])).strip("_").lower()
        self.theater_key = _ret.theater_key(c["theater"])
        self.out = out_root / self.id
        self.warnings: list[str] = []
        self.report: list[str] = []
        print(f"Loading the {c['theater']} terrain (big maps take a minute)...", flush=True)
        self.terrain = _ret.load_terrain(c["theater"])
        self.m = dcs.Mission(self.terrain)
        for side, name in (("blue", BLUE), ("red", RED)):
            if self.m.country(name) is None:
                self.m.coalition[side].add_country(dcs.countries.get_by_name(name))
        self.blue = self.m.country(BLUE)
        self.red = self.m.country(RED)
        self.cps: dict[str, dict[str, Any]] = {}  # name -> {side, pos, kind, airport_id}
        self.names: set[str] = set()
        self.ground_forces: dict[str, str] = {}
        self.iads: list[Any] = []
        self.pad_sites: list[dict[str, Any]] = []
        self.scenery_sites: list[dict[str, Any]] = []
        # DCS's own heliports and buildings first (ingame.py)
        self.use_ingame = str(c.get("ingame", True)).lower() not in ("false", "none", "off")
        self.ingame_bases: dict[str, dict[str, Any]] = {}  # FOB name -> retrocampaign_ingame_bases entry
        self.fob_building_ids: set[str] = set()  # map buildings that are a FOB's own compound
        self._faction_cache: dict[str, Any] = {}
        # Placement checks: the DCS map's own raster charts (dcs_landclass.py) and
        # Retribution's landmap; OpenStreetMap (Overpass) only with campaign.use_osm: true
        # or --osm.
        import dcs_landclass

        self.use_osm = bool(c.get("use_osm", False))
        self.osm_cache_path = spec_path.parent / f"{c['id']}.osm_pads.json"
        self.osm_cache: Optional[pad_site.OsmCache] = None
        self.landmap = pad_site.Landmap(self.theater_key)
        self.charts = dcs_landclass.for_terrain(self.terrain)
        self.route_checks: dict[str, dict[str, Any]] = {}

    def enable_osm(self) -> None:
        """Also check placements against OpenStreetMap (campaign.use_osm / --osm)."""
        self.use_osm = True
        self.osm_cache = pad_site.OsmCache(self.osm_cache_path)

    def placement_sources(self) -> str:
        import dcs_surface

        parts = []
        if dcs_surface.for_theater(self.theater_key) is not None:
            parts.append("DCS terrain layers (surface5)")
        elif self.charts is not None:
            parts.append(f"DCS raster charts ({', '.join(f'{m:g}' for m in self.charts.levels)} m/px; "
                         "no surface5 for this map)")
        elif self.geodata() is not None:
            parts.append(f"DCS map export ({self.geodata().landcover_m:g} m land cover, terrain-geodata; "
                         "no DCS install)")
        else:
            parts.append("NO DCS map source (no surface5, no RasterCharts, no map export)")
        if self.landmap.ok:
            parts.append("Retribution landmap")
        if self.use_osm:
            parts.append("OpenStreetMap")
        return " + ".join(parts)

    def geodata(self):
        """The terrain-geodata export of this map (geodata.py), or None: only consulted when
        there is no DCS install."""
        import geodata

        return geodata.for_theater(self.theater_key)

    # ---------------------------------------------------------------- helpers
    def warn(self, text: str) -> None:
        self.warnings.append(text)
        print("WARNING:", text, flush=True)

    def unique(self, name: str) -> str:
        base, n = name, 1
        while name in self.names:
            n += 1
            name = f"{base}-{n}"
        self.names.add(name)
        return name

    def point(self, where: Any, label: str):
        """`[lat, lon]`, `{lat:, lon:}` or `{near: CP, bearing: deg, km: x}`."""
        from dcs.mapping import LatLng, Point

        if isinstance(where, (list, tuple)) and len(where) == 2:
            return Point.from_latlng(LatLng(float(where[0]), float(where[1])), self.terrain)
        if isinstance(where, dict):
            if "lat" in where:
                return Point.from_latlng(LatLng(float(where["lat"]), float(where["lon"])), self.terrain)
            if "near" in where:
                cp = self.cps.get(where["near"])
                if cp is None:
                    raise SystemExit(f"{label}: 'near: {where['near']}' is not a base or FOB in the spec")
                km = float(where.get("km", 3))
                return cp["pos"].point_from_heading(float(where.get("bearing", 0)), km * 1000)
        raise SystemExit(f"{label}: give a position as [lat, lon], {{lat, lon}} or {{near, bearing, km}}")

    @staticmethod
    def unit_class(path: str):
        import dcs.planes, dcs.ships, dcs.statics, dcs.vehicles  # noqa: E401

        modules = {"AirDefence": dcs.vehicles.AirDefence, "Armor": dcs.vehicles.Armor,
                   "MissilesSS": dcs.vehicles.MissilesSS, "Unarmed": dcs.vehicles.Unarmed,
                   "Fortification": dcs.statics.Fortification, "Warehouse": dcs.statics.Warehouse}
        if "." in path:
            mod, attr = path.split(".", 1)
            return getattr(modules[mod], attr)
        return getattr(dcs.ships, path, None) or getattr(dcs.planes, path)

    def country(self, side: str):
        return self.blue if side == "blue" else self.red

    def nearest_cp(self, pos, naval_ok: bool = False) -> tuple[str, float]:
        best, dist = "", float("inf")
        for name, cp in self.cps.items():
            if cp["kind"] == "offmap" or (cp["kind"] in ("carrier", "lha") and not naval_ok):
                continue
            d = pos.distance_to_point(cp["pos"])
            if d < dist:
                best, dist = name, d
        return best, dist

    # ---------------------------------------------------------------- control points
    def airfields(self) -> None:
        for b in self.spec.get("airfields", []):
            key = b["airport"]
            ap = None
            if isinstance(key, int) or str(key).isdigit():
                ap = self.terrain.airports_by_id.get(int(key)) if hasattr(self.terrain, "airports_by_id") else None
                if ap is None:
                    ap = next((a for a in self.terrain.airport_list() if a.id == int(key)), None)
            else:
                ap = self.terrain.airports.get(str(key)) or next(
                    (a for a in self.terrain.airport_list() if a.name.lower() == str(key).lower()), None)
            if ap is None:
                raise SystemExit(f"Airfield '{key}' is not on the {self.spec['campaign']['theater']} map "
                                 f"(catalog.py airports {self.spec['campaign']['theater']})")
            side = b["side"].lower()
            ap = self.m.terrain.airports[ap.name]
            ap.unlimited_aircrafts = bool(b.get("invert", False))  # = captured when inverted
            ap.dynamic_spawn = False
            if side == "neutral":
                ap.set_neutral()
                ap.dynamic_spawn = True
            elif side in ("blue", "red"):
                ap.set_coalition(side)
            else:
                raise SystemExit(f"Airfield {ap.name}: side must be blue, red or neutral")
            self.cps[ap.name] = {"side": side, "pos": ap.position, "kind": "airfield", "airport_id": ap.id,
                                 "spec": b}
            self.names.add(ap.name)
            self.report.append(f"AIRFIELD {ap.name} (id {ap.id}) {side}" + (" invert" if b.get("invert") else ""))

    def fobs(self) -> None:
        import dcs.unit
        from dcs.vehicles import Unarmed

        for f in self.spec.get("fobs", []):
            name = f["name"]
            if name in self.names:
                raise SystemExit(f"FOB name '{name}' is used twice")
            self.names.add(name)
            side = f["side"].lower()
            pos = self.point(f["at"], f"FOB {name}")
            self.off_sam_site(pos, f"FOB {name}", fob=True)
            import site_check

            plan = self.ingame_fob(name, f, pos)
            chk = None if plan and plan["buildings"] else \
                site_check.find_clear(pos, site_check.HALF_M["fob"], self.terrain, self.landmap, self.osm_cache,
                                      use_osm=self.use_osm, charts=self.charts)
            if chk is None:
                pass  # its compound is the map's own barracks: nothing is placed
            elif chk["moved_m"] or not chk["clear"]:
                sug = chk["pos"].latlng()
                self.warn(f"FOB {name}: its compound (barracks, command centre, warehouse) would stand in "
                          f"{chk['why'] or 'blocked ground'}; " + (
                              f"clear ground {chk['moved_m']:.0f} m away at at: [{sug.lat:.5f}, {sug.lng:.5f}] "
                              "(town edge by the road), then rerun roads.py" if chk["clear"] else
                              "no clear ground within 1.5 km: move it to the town edge"))
            else:
                self.report.append(f"CLEAR     FOB {name} compound ({chk['source']})")
            if side == "neutral":
                unit, country = Unarmed.KrAZ6322, self.red
            elif f.get("invisible") or (plan and plan["buildings"]):
                # (Retribution's invisible FOB: no barracks, command centre or garages of its own)
                unit, country = Unarmed.M_818, self.country(side)
            else:
                unit, country = Unarmed.SKP_11, self.country(side)
            g = self.m.vehicle_group(country, name, unit, pos, heading=float(f.get("heading", 0)))
            g.late_activation = bool(f.get("invert", False))
            self.cps[name] = {"side": side, "pos": pos, "kind": "fob", "spec": f}
            if plan and plan["heliport"]:
                self.heliport_pads(name, f, side, pos, plan)
                continue
            pads = max(0, min(6, int(f.get("pads", 6))))
            self.report.append(f"FOB {name} {side} pads={pads}" + (" invisible" if f.get("invisible") else ""))
            if not pads:
                continue
            # The owner's FARP (farpfobexample.miz, 2026-11-30): single helipads in two
            # rows of three facing each other, 38 m apart, 40.5 m between the pads of a
            # row (the converter's links.PAD_LAYOUT: it rebuilds all six around the
            # centroid of these pads, facing away from the FOB). The centre is open
            # ground found by pad_site.py: no chart town, forest or water (and no OSM
            # building/water/trees with use_osm) in the six-pad footprint (+25 m) and
            # outside the landmap's exclusion zones, so neither
            # the converter nor the mission has to move them (the runtime used to
            # respawn blocked pads, which crashed every MP client). pad_at wins.
            site = pad_site.find_site(pos, float(f.get("pad_bearing", 90)), self.terrain, self.landmap,
                                      self.osm_cache, f.get("pad_at"), use_osm=self.use_osm, charts=self.charts)
            pad_side = "blue" if side == "neutral" else side
            placed = []
            for i, (pad_pos, heading) in enumerate(pad_site.pad_points(site["centre"], site["heading"],
                                                                       pad_site.SUBSET[pads])):
                self.m.farp(self.country(pad_side), self.unique(f"{name} Pad {i + 1}"), pad_pos,
                            heading=heading, farp_type=dcs.unit.SingleHeliPad)
                ll = pad_pos.latlng()
                placed.append([round(ll.lat, 6), round(ll.lng, 6)])
            six_pts = [p for p, _ in pad_site.pad_points(site["centre"], site["heading"], pad_site.SUBSET[6])]
            six = [[round(p.latlng().lat, 6), round(p.latlng().lng, 6)] for p in six_pts]
            zell, supply = [], None
            if self.use_ingame:
                # Our own pads: the ZELL launchers and the warehouse beside them, still clear of
                # what the map has there (the converter alone knows only the landmap).
                zell, supply = ingame.beside_pads(self.spec["campaign"]["theater"], self.terrain, site["centre"].x,
                                                  site["centre"].y, [(p.x, p.y) for p in six_pts])
                entry = self.ingame_bases.setdefault(name, {})
                entry.update({k: v for k, v in (("zell", zell), ("supply", supply)) if v})
            c = site["centre"].latlng()
            self.pad_sites.append({"fob": name, "side": side, "pads": pads, "lat": c.lat, "lon": c.lng,
                                   "heading": round(site["heading"], 1), "how": site["how"],
                                   # "osm_clear" = footprint clear on every source used
                                   # (key kept for overlay.py); "source" says which
                                   "osm_clear": site["osm_clear"] and not site.get("osm_error"),
                                   "chart_clear": site.get("chart_clear"), "source": site.get("source"),
                                   "open_share": site["open_share"],
                                   "landmap_strict": site["landmap_strict"], "warning": site["warning"],
                                   "campaign_pads": placed, "converter_pads": six,
                                   "zell": [self.lat_lon(z[0], z[1]) for z in zell],
                                   "supply": self.lat_lon(*supply) if supply else None,
                                   "buildings": [[q["lat"], q["lon"], q["type"], q["role"]]
                                                 for q in (plan["buildings"] if plan else [])],
                                   "footprint": [list(x) for x in pad_site.footprint(site["centre"], site["heading"])]})
            state = (f"OSM NOT reachable ({site['source']})" if site.get("osm_error") else
                     f"clear of towns/woods/water ({site['source']})" if site["osm_clear"] else
                     f"TOWN/WOOD/WATER IN FOOTPRINT ({site['source']})")
            self.report.append(f"PADS {name}: centre {c.lat:.6f}, {c.lng:.6f} ({site['distance']:.0f} m at "
                               f"{site['bearing']:.0f} deg, {site['how']}), {state}, "
                               f"{site['open_share']:.0%} open ground, landmap "
                               + ("clear" if site["landmap_strict"] else "exclusion zone: converter moves them"))
            if site["warning"]:
                self.warn(f"{name} pads: {site['warning']}")
            self.test_pad_ground(name, pad_site.pad_points(site["centre"], site["heading"], pad_site.SUBSET[6]))

    def test_pad_ground(self, name: str, pads: list) -> None:
        """Warns when DCS would refuse the ground under our own pads (too steep, on a road:
        pad_ground.py). It only tells: the pads stay, whoever writes the spec picks another spot
        (Magman102, 2026-12-28: "only warn, don't move")."""
        line, warning = pad_ground.summary(pad_ground.check_pads(
            self.spec["campaign"]["theater"], [(p.x, p.y, h) for p, h in pads]))
        self.report.append(f"PADGROUND {name}: {line}")
        if warning:
            self.warn(f"{name} pads: {warning}")

    def lat_lon(self, x: float, y: float) -> list[float]:
        from dcs.mapping import Point

        q = Point(x, y, self.terrain).latlng()
        return [round(q.lat, 6), round(q.lng, 6)]

    def ingame_fob(self, name: str, f: dict[str, Any], pos) -> Optional[dict[str, Any]]:
        """What DCS itself has where this FOB stands (ingame.py plan_fob): its heliport, its
        barracks, and clear ground for what the map has no counterpart of. None when there is
        neither, or with campaign.ingame: false."""
        if not self.use_ingame:
            return None
        taken = {str(a["airport"]) for a in self.spec.get("airfields", [])} | set(self.cps) | {
            e["heliport"] for e in self.ingame_bases.values() if e.get("heliport")}
        plan = ingame.plan_fob(self.spec["campaign"]["theater"], self.terrain, f, pos, taken, self.fob_building_ids)
        for note in plan["notes"]:
            self.report.append(f"IN-GAME   {name}: {note}")
        h = plan["heliport"]
        if h is None and not plan["buildings"]:
            self.report.append(f"IN-GAME   {name}: DCS has no heliport within {ingame.HELIPORT_M:.0f} m and no barracks "
                               f"within {ingame.BUILDINGS_M:.0f} m; its own pads and compound are placed")
            return None
        self.ingame_bases[name] = ingame.campaign_entry(plan, self.terrain)
        if h is not None:
            self.report.append(f"IN-GAME   {name}: DCS heliport {h['name']} ({len(h['pads'])} pads, "
                               f"{plan['heliport_m']:.0f} m from the FOB); no FARP placed")
        if plan["buildings"]:
            self.fob_building_ids |= {str(b["id"]) for b in plan["buildings"]}
            self.report.append(f"IN-GAME   {name}: compound = the map's own "
                               + ", ".join(f"{b['type']} ({b['role']})" for b in plan["buildings"]))
        return plan

    def heliport_pads(self, name: str, f: dict[str, Any], side: str, pos, plan: dict[str, Any]) -> None:
        """A FOB on a DCS heliport: one Invisible FARP on each of the map's own pads, so that
        Retribution (which knows no heliport FOB) counts them as parking and starts helicopters
        on the painted pads. The converter drops these and uses the heliport itself. Squadrons
        that need more parking than the heliport has get more invisible pads on open ground
        beside it, for Retribution's books only."""
        import dcs.unit
        from dcs.mapping import Point

        h = plan["heliport"]
        points = [Point(p[0], p[1], self.terrain) for p in h["pads"]]
        need = sum(int(s.get("size", 12)) for s in f.get("squadrons") or [])
        centre = Point(h["x"], h["y"], self.terrain)
        extra = max(0, min(12, need) - len(points))
        if extra:
            ground = ingame.Ground(self.spec["campaign"]["theater"], self.terrain, h["x"], h["y"], 900.0, h["pads"])
            taken = [(z[0], z[1], 60.0) for z in plan["zell"]] + ([(*plan["supply"], 45.0)] if plan["supply"] else [])
            for dx, dy in ingame._ring(600.0, start=40.0):
                if extra <= 0:
                    break
                x, y = h["x"] + dx, h["y"] + dy
                if ground.clear(x, y, 14.0, 45.0, 35.0, taken):
                    points.append(Point(x, y, self.terrain))
                    taken.append((x, y, 38.0))
                    extra -= 1
        pad_side = "blue" if side == "neutral" else side
        for i, p in enumerate(points):
            self.m.farp(self.country(pad_side), self.unique(f"{name} Pad {i + 1}"), p, heading=0,
                        farp_type=dcs.unit.InvisibleFARP)
        self.report.append(f"FOB {name} {side} pads={len(h['pads'])} on {h['name']}"
                           + (f" (+{len(points) - len(h['pads'])} invisible for Retribution's parking count)"
                              if len(points) > len(h["pads"]) else ""))
        if need > len(h["pads"]):
            self.report.append(f"IN-GAME   {name}: {need} helicopters on {len(h['pads'])} pads: they take turns "
                               "(`extra_pads: N` on the FOB adds N of our own beside the heliport)")
        entry = self.ingame_bases[name]
        own = max(0, min(6, int(f.get("extra_pads", 0))))
        if own:
            site = pad_site.find_site(centre, float(f.get("pad_bearing", 90)), self.terrain, self.landmap,
                                      self.osm_cache, f.get("pad_at"), use_osm=self.use_osm, charts=self.charts)
            entry["extra_pads"] = [[round(p.x, 1), round(p.y, 1), round(hd, 1)] for p, hd in
                                   pad_site.pad_points(site["centre"], site["heading"], pad_site.SUBSET[own])]
            self.report.append(f"PADS {name}: {own} of our own besides (extra_pads)")
            self.test_pad_ground(name, pad_site.pad_points(site["centre"], site["heading"], pad_site.SUBSET[own]))

        ll = self.lat_lon
        own_ll = [ll(p[0], p[1]) for p in h["pads"]]
        xs, ys = [p[0] for p in h["pads"]], [p[1] for p in h["pads"]]
        box = [(min(xs) - 25, min(ys) - 25), (min(xs) - 25, max(ys) + 25), (max(xs) + 25, max(ys) + 25),
               (max(xs) + 25, min(ys) - 25)]
        c = centre.latlng()
        self.pad_sites.append({"fob": name, "side": side, "pads": len(h["pads"]), "lat": c.lat, "lon": c.lng,
                               "heading": 0, "how": f"DCS heliport {h['name']}", "heliport": h["name"],
                               "osm_clear": True, "chart_clear": True, "source": "the map's own pads",
                               "open_share": 1.0, "landmap_strict": True, "warning": "",
                               "campaign_pads": own_ll,
                               "converter_pads": own_ll + [ll(p[0], p[1]) for p in entry.get("extra_pads", [])],
                               "zell": [ll(z[0], z[1]) for z in plan["zell"]],
                               "supply": ll(*plan["supply"]) if plan["supply"] else None,
                               "buildings": [[b["lat"], b["lon"], b["type"], b["role"]] for b in plan["buildings"]],
                               "footprint": [ll(*q) for q in box]})

    def ingame_target(self, o: dict[str, Any], otype: str, label: str) -> Optional[dict[str, Any]]:
        """A placeholder building close to a map building of its kind becomes a `scenery`
        objective on that building (and its neighbours of the same kind); None: stays."""
        if not self.use_ingame or otype not in ingame.TARGET_CATEGORIES or o.get("fixed") or o.get("ingame") is False:
            return None
        theater = self.spec["campaign"]["theater"]
        pos = self.point(o["at"], f"objective {label}")
        ll = pos.latlng()
        used = self.fob_building_ids | {str(b.get("id")) for st in self.scenery_sites for b in st["buildings"]}
        got = ingame.target_building(theater, otype, ll.lat, ll.lng, used=used)
        if got is None:
            return None
        d, cat, b = got
        before, after = self.nearest_cp(pos)[0], self.nearest_cp(self.terrain_point(b))[0]
        if not before or self.cps[before]["side"] != self.cps[after]["side"]:
            return None  # the real one belongs to the other side
        self.report.append(f"IN-GAME   {label}: the map's own {b['type']} {d:.0f} m away instead of a placed {otype}")
        return dict(o, type="scenery", category=cat, at=[b["lat"], b["lon"]], radius_m=o.get("radius_m", 250),
                    max_buildings=o.get("max_buildings", 6), fallback=otype)

    def naval_bases(self) -> None:
        from dcs.planes import F_15C
        from dcs.ships import LHA_Tarawa, Stennis

        for kind, unit in (("carriers", Stennis), ("lhas", LHA_Tarawa)):
            for c in self.spec.get(kind, []):
                name = c["name"]
                self.names.add(name)
                side = c["side"].lower()
                pos = self.point(c["at"], name)
                g =self.m.ship_group(self.country(side), name, unit, pos, heading=float(c.get("heading", 0)))
                g.late_activation = bool(c.get("invert", False))
                self.cps[name] = {"side": side, "pos": pos, "kind": "carrier" if kind == "carriers" else "lha",
                                  "spec": c}
                self.report.append(f"{kind[:-1].upper()} {name} {side}")
        for o in self.spec.get("off_map", []):
            name = o["name"]
            self.names.add(name)
            side = o["side"].lower()
            pos = self.point(o["at"], name)
            g = self.m.flight_group_inflight(self.country(side), name, F_15C, pos, altitude=8000, speed=800)
            g.late_activation = bool(o.get("invert", False))
            self.cps[name] = {"side": side, "pos": pos, "kind": "offmap", "spec": o}
            self.report.append(f"OFF-MAP {name} {side}")
            if o.get("squadrons"):
                # Retribution starts these flights in the air; the converter's runtime has
                # no air start, so they never fly in the converted mission (Five-Day War's
                # A-50, IL-78M and Tu-22M3; Herbststurm II's B-52H and B-1B).
                self.warn(f"off-map {name} has {len(o['squadrons'])} squadron(s): they fly in Retribution but "
                          f"never in the converted mission (no airfield to take off from); base them on the "
                          f"nearest rear airfield on the map instead")

    # ---------------------------------------------------------------- objectives
    def objectives(self) -> None:
        for i, o in enumerate(self.spec.get("objectives", [])):
            otype = str(o["type"]).lower()
            real = self.ingame_target(o, otype, str(o.get("name", i)))
            if real is not None:
                o, otype = real, "scenery"
            if otype == "scenery":
                if self.scenery_objective(i, o):
                    if o.get("iads"):  # an HQ's own links to its power and comms nodes
                        node = self.scenery_sites[-1]["name"]
                        self.iads.append({node: list(o["iads"])} if isinstance(o["iads"], list) else node)
                    continue
                fb = o.get("fallback", SCENERY_FALLBACK.get(str(o.get("category", "")).lower()))
                if not fb or str(fb).lower() == "none":
                    continue
                self.report.append(f"SCENERY   {o.get('name')!r}: no buildings yet, placeholder '{fb}' instead")
                o = {k: v for k, v in o.items() if k not in ("category", "buildings", "radius_m", "types",
                                                              "max_buildings", "fallback", "min_area_m2")}
                o["type"] = otype = str(fb)
            if otype not in OBJECTIVES:
                raise SystemExit(f"objective {i}: unknown type '{otype}'. Known: {', '.join(OBJECTIVES)}")
            country_rule, kind, cls_path = OBJECTIVES[otype]
            side = str(o.get("side", "red")).lower()
            pos = self.point(o["at"], f"objective {o.get('name', i)}")
            if otype not in AIR_DEFENCE:
                self.off_sam_site(pos, str(o.get("name", i)))
            if otype not in ("ship", "oil") and not o.get("fixed"):
                pos = self.clear_spot(pos, otype, str(o.get("name", i)), float(o.get("max_shift_m", 1500)))
            country_side = side if country_rule == "side" else country_rule
            name = self.unique(str(o.get("name") or f"{otype.upper()}-{i + 1}"))
            unit = self.unit_class(cls_path)
            heading = float(o.get("heading", 0))
            if kind == "vehicle":
                self.m.vehicle_group(self.country(country_side), name, unit, pos, heading=heading)
            elif kind == "ship":
                self.m.ship_group(self.country(country_side), name, unit, pos, heading=heading)
            else:
                self.m.static_group(self.country(country_side), name, unit, pos, heading=heading)
            # no two objectives on one spot (two spec lines, or the clear-ground move put them together)
            if not hasattr(self, "_obj_pos"):
                self._obj_pos = []
            near = [n for n, q in self._obj_pos if q.distance_to_point(pos) < 150]
            if near:
                self.warn(f"{name} stands within 150 m of {', '.join(near[:3])}: stacked objectives; move one in the spec")
            self._obj_pos.append((name, pos))
            owner, dist = self.nearest_cp(pos, naval_ok=(otype == "ship"))
            owner_side = self.cps[owner]["side"] if owner else "?"
            line = f"{otype.upper():9} {name!r} -> {owner} ({owner_side}, {dist / 1000:.1f} km)"
            if o.get("system"):
                self.ground_forces[name] = str(o["system"])
                line += f" system={o['system']}"
            if o.get("iads"):
                self.iads.append({name: list(o["iads"])} if isinstance(o["iads"], list) else name)
            self.report.append(line)
            if owner and owner_side != side and side in ("blue", "red"):
                self.warn(f"{name}: meant for {side}, but its nearest base {owner} is {owner_side}; "
                          "Retribution gives it to the nearest base. Move it, or move the base")
            if otype == "motorpool" and dist < MOTORPOOL_MIN_M:
                self.warn(f"{name} is {dist:.0f} m from {owner}: a motorpool must be more than "
                          f"{MOTORPOOL_MIN_M} m out (its parked vehicles block capture). Retribution errors on it")
            if dist > 60_000 and otype not in ("ship", "oil"):
                self.warn(f"{name} is {dist / 1000:.0f} km from its nearest base {owner}")

    def emplacement_at(self, pos, within_m: float = 400.0) -> Optional[dict]:
        """A DCS prepared SAM/radar site (sam_emplacements.py import) within within_m of pos."""
        if not hasattr(self, "_emplacements"):
            self._emplacements = []
            try:
                import sam_emplacements

                f = sam_emplacements.DATA / f"{sam_emplacements.map_folder(self.spec['campaign']['theater'])}.json"
                if f.is_file():
                    self._emplacements = json.loads(f.read_text(encoding="utf-8")).get("sites", [])
            except Exception:  # noqa: BLE001 - no emplacement data: nothing to keep
                self._emplacements = []
        if not self._emplacements:
            return None
        ll = pos.latlng()
        k = 111.3 * math.cos(math.radians(ll.lat))
        best = min(self._emplacements, key=lambda s: ((s["lat"] - ll.lat) * 110.6) ** 2 + ((s["lon"] - ll.lng) * k) ** 2)
        d = math.hypot((best["lat"] - ll.lat) * 110.6, (best["lon"] - ll.lng) * k) * 1000
        return best if d <= within_m else None

    def off_sam_site(self, pos, label: str, fob: bool = False) -> None:
        """WARNS when a FOB, target or vehicle group stands on one of DCS's prepared SAM sites
        (sam_emplacements.py): launcher pads, berms and shelters that belong to a SAM."""
        import sam_emplacements

        ll = pos.latlng()
        got = sam_emplacements.pad_near(self.spec["campaign"]["theater"], ll.lat, ll.lng,
                                        sam_emplacements.FOB_ON_SITE_M if fob else sam_emplacements.ON_SITE_M)
        if got:
            s = got[1]
            self.warn(f"{label} stands on one of DCS's prepared SAM sites ({len(s['launchers'])} launcher pads round "
                      f"[{s['lat']:.5f}, {s['lon']:.5f}]): only a SAM belongs there. Move it (ingame.py find), and "
                      "give the site to a SAM (sam_emplacements.py snap)")

    def clear_spot(self, pos, otype: str, label: str, max_shift_m: float = 1500.0):
        """site_check.py: out of towns, woods and water (DCS terrain layers /
        charts + Retribution's landmap; + OSM with use_osm). A SAM or radar standing on one
        of DCS's own prepared sites (sam_emplacements.py) stays there: the site's revetments
        and pads are painted as town and road on the map, but they are where it belongs."""
        import site_check

        if otype in AIR_DEFENCE:
            site = self.emplacement_at(pos)
            if site is not None:
                what = f"the SAM template's {site['system']} site" if site.get("drawn") else "a DCS prepared emplacement"
                self.report.append(f"ON SITE   {label}: on {what} ({site.get('type', '?')}, "
                                   f"{len(site.get('launchers', []))} launcher pads): kept")
                return pos

        r = site_check.find_clear(pos, site_check.HALF_M.get(otype, 80), self.terrain, self.landmap,
                                  self.osm_cache, max_shift_m, use_osm=self.use_osm, charts=self.charts)
        if r["moved_m"]:
            ll = r["pos"].latlng()
            self.report.append(f"MOVED     {label}: {r['moved_m']:.0f} m to [{ll.lat:.5f}, {ll.lng:.5f}] "
                               f"({r['why']})")
        elif not r["clear"]:
            self.warn(f"{label}: no clear ground within {max_shift_m:.0f} m ({r['why']}): units will stand in "
                      f"buildings/woods; move it in the spec")
        return r["pos"]

    def scenery_objective(self, i: int, o: dict[str, Any]) -> bool:
        """A map building target: Retribution's blue category zone around white zones, one on
        each building (game/scenery_group.py). Buildings come from scenery.py's DCS dump
        (`buildings: auto`, the default) or are listed in the spec."""
        import scenery
        from dcs.mapping import LatLng, Point

        cat = str(o.get("category", "")).lower()
        name = self.unique(str(o.get("name") or f"{cat.upper()}-{i + 1}"))
        known = tuple(scenery.CATEGORIES) + tuple(scenery.OWN_CATEGORIES)
        for c in [cat] + [str(x).lower() for x in (o.get("categories") or [])]:
            if c not in known:
                raise SystemExit(f"objective {name}: scenery `category:` / `categories:` must be from "
                                 f"{', '.join(known)} (got {c})")
        side = str(o.get("side", "red")).lower()
        centre = self.point(o["at"], f"objective {name}")
        ll = centre.latlng()
        got = [b for b in scenery.choose_buildings(self.spec["campaign"]["theater"], o, (ll.lat, ll.lng))
               if not b.get("id") or str(b["id"]) not in self.fob_building_ids]  # a FOB's own compound
        if not got:
            have = "no building dump for this map yet (scenery.py lua / import)" \
                if not scenery.load(self.spec["campaign"]["theater"]) else \
                f"no {cat} building within {o.get('radius_m', 500)} m (scenery.py find ... to look)"
            self.names.discard(name)
            fb = o.get("fallback", SCENERY_FALLBACK.get(cat))
            if fb and str(fb).lower() != "none":
                self.report.append(f"SCENERY   {name!r}: no buildings - {have}")
            else:
                self.warn(f"{name}: no buildings - {have}; objective skipped")
            return False
        pts = [Point.from_latlng(LatLng(b["lat"], b["lon"]), self.terrain) for b in got]
        if any(b.get("sam_site") for b in got):
            self.off_sam_site(pts[next(k for k, b in enumerate(got) if b.get("sam_site"))], name)
        # zones are written by place_scenery(), after the airfield targets join (overlaps settled)
        self.scenery_sites.append({"name": name, "category": cat, "side": side, "buildings": got, "pts": pts,
                                   "source": "spec"})
        return True

    def objective_points(self) -> list:
        """Positions of the objectives placed so far (placeholder groups and scenery sites), for
        density checks."""
        pts = []
        for side in ("blue", "red", "neutrals"):
            co = self.m.coalition.get(side)
            if co is None:
                continue
            for c in co.countries.values():
                for g in list(c.vehicle_group) + list(c.static_group) + list(c.ship_group):
                    if g.name in self.cps:
                        continue  # a FOB / carrier control point, not an objective
                    pts.append(g.position if getattr(g, "position", None) is not None else g.units[0].position)
        for st in self.scenery_sites:
            if st["pts"]:
                pts.append(st["pts"][0])
        return pts

    def airfield_targets(self) -> None:
        """Airfields' own DCS fuel tanks, ammo bunkers, hangars and airfield buildings as scenery
        targets owned by that airfield (scenery.py airfield_targets) - SELECTIVELY, so strike
        targets don't clump on the airbases (Retribution already makes every airfield a runway
        and parked-aircraft target):
          campaign.airfield_targets: auto (default) - a few airfields per side get ONE target
            each: airfields with few objectives nearby, spread apart, best role first
            (fuel, ammo, buildings, hangars); {max_per_side, per_airfield, spread_km, busy,
            roles, max_buildings} tunes it
          all - every role at every airfield; false / none - no airfield targets
        An airfield's own `targets: [roles]` always gets those; `targets: false` never any."""
        import scenery
        import dcs_surface

        cfg = self.spec["campaign"].get("airfield_targets", "auto")
        if cfg is False or str(cfg).lower() in ("none", "false", "off"):
            return
        mode = "all" if str(cfg).lower() == "all" else "auto"
        cfg = cfg if isinstance(cfg, dict) else {}
        theater = self.spec["campaign"]["theater"]
        if not scenery.load(theater):
            self.report.append("AIRFIELD TARGETS none: no building dump for this map (scenery.py airfields-lua)")
            return
        import airport_cache

        aps = airport_cache.load(theater)
        srf = dcs_surface.for_theater(self.theater_key)
        used = {str(b.get("id")) for st in self.scenery_sites for b in st["buildings"] if b.get("id")}
        used |= self.fob_building_ids
        roles_default = list(cfg.get("roles", scenery.AIRFIELD_DEFAULT_ROLES))
        max_b = int(cfg.get("max_buildings", 8))
        fields = [(n, cp) for n, cp in self.cps.items()
                  if cp["kind"] == "airfield" and cp["side"] in ("blue", "red")
                  and cp["spec"].get("targets", True) is not False]

        def candidates(name, cp, roles):
            ap = next((x for x in aps if x["id"] == cp["airport_id"]), None)
            if ap is None:
                return []
            return scenery.airfield_targets(theater, ap, aps, roles, max_b, surface=srf, skip_ids=used)

        picks: list[tuple[str, dict, list]] = []  # (airfield, cp, targets)
        forced = [(n, cp) for n, cp in fields if isinstance(cp["spec"].get("targets"), (list, str))]
        for n, cp in forced:
            own = cp["spec"]["targets"]
            picks.append((n, cp, candidates(n, cp, [own] if isinstance(own, str) else list(own))))
        if mode == "all":
            for n, cp in fields:
                if (n, cp) not in forced:
                    picks.append((n, cp, candidates(n, cp, roles_default)))
        else:
            per_field = int(cfg.get("per_airfield", 1))
            spread = float(cfg.get("spread_km", 40)) * 1000
            busy = int(cfg.get("busy", 3))
            objs = self.objective_points()
            pool = []
            for n, cp in fields:
                if (n, cp) in forced:
                    continue
                near = sum(1 for q in objs if cp["pos"].distance_to_point(q) <= 5000)
                ts = candidates(n, cp, roles_default)
                # best role first (the order of roles), a role needs 2+ buildings (fuel: 1)
                ts = [t for t in ts if len(t["buildings"]) >= (1 if t["role"] == "fuel" else 2)]
                ts.sort(key=lambda t: roles_default.index(t["role"]))
                if ts and near < busy:
                    pool.append((near, -sum(len(t["buildings"]) for t in ts), n, cp, ts[:per_field]))
            pool.sort(key=lambda r: r[:2])
            for side in ("blue", "red"):
                n_side = sum(1 for _n, cp in fields if cp["side"] == side)
                cap = int(cfg.get("max_per_side", max(1, round(n_side / 4))))
                taken = [cp for _n, cp, _t in picks if cp["side"] == side]
                for _near, _size, n, cp, ts in pool:
                    if cp["side"] != side or len(taken) >= cap:
                        continue
                    if any(cp["pos"].distance_to_point(o["pos"]) < spread for o in taken):
                        continue  # spread them: no two airfield targets close together
                    picks.append((n, cp, ts))
                    taken.append(cp)
        total = 0
        for name, cp, got in picks:
            for t in got:
                if any(str(b["id"]) in used for b in t["buildings"]):
                    t["buildings"] = [b for b in t["buildings"] if str(b["id"]) not in used]
                    if not t["buildings"]:
                        continue
                tname = self.unique(f"{name} {t['label']}")
                pts = [self.terrain_point(b) for b in t["buildings"]]
                self.scenery_sites.append({"name": tname, "category": t["category"], "side": cp["side"],
                                           "buildings": t["buildings"], "pts": pts, "source": "airfield",
                                           "airfield": name})
                used |= {str(b["id"]) for b in t["buildings"]}
                total += 1
        self.report.append(f"AIRFIELD TARGETS {total} at {len({p[0] for p in picks if p[2]})} of {len(fields)} "
                           f"airfields ({mode}; scenery.py airfield lists what each could have)")

    def terrain_point(self, b: dict):
        from dcs.mapping import LatLng, Point

        return Point.from_latlng(LatLng(b["lat"], b["lon"]), self.terrain)

    @staticmethod
    def zone_label(type_name: str, taken: set) -> tuple[str, str]:
        """Mission-editor name for a building's zone ("assign as" scenery): the type in lower case,
        then -1, -2 ... for more of the same type. Returns (zone name, type name)."""
        base = re.sub(r"\s+", "_", type_name.strip().lower()) or "building"
        name, n = base, 0
        while name in taken:
            n += 1
            name = f"{base}-{n}"
        taken.add(name)
        return name, base

    def place_scenery(self) -> None:
        """Writes every scenery target: a blue category zone around white zones, one on each
        building (Retribution game/scenery_group.py). A building serves one target only, and
        each blue zone holds only its own white zones: Retribution gives a white zone to the
        first blue zone that contains it, so an overlap would move buildings between targets."""
        import scenery
        from dcs.mapping import Point

        sites = self.scenery_sites
        seen: set = set()
        for st in sites:
            keep = []
            for b, p in zip(st["buildings"], st["pts"]):
                key = str(b.get("id") or "") or f"{p.x:.0f},{p.y:.0f}"
                if key not in seen:
                    seen.add(key)
                    keep.append((b, p))
            st["buildings"], st["pts"] = [k[0] for k in keep], [k[1] for k in keep]

        def mid_of(pts):
            return Point(sum(p.x for p in pts) / len(pts), sum(p.y for p in pts) / len(pts), self.terrain)

        for _round in range(50):
            changed = False
            for st in sites:
                while st["pts"]:
                    mid = mid_of(st["pts"])
                    own = max(mid.distance_to_point(p) for p in st["pts"])
                    near = min((mid.distance_to_point(q) for o in sites if o is not st for q in o["pts"]),
                               default=float("inf"))
                    if near > own + 10:
                        break
                    far = max(range(len(st["pts"])), key=lambda k: mid.distance_to_point(st["pts"][k]))
                    del st["pts"][far], st["buildings"][far]
                    changed = True
            if not changed:
                break
        taken = set(self.names)
        for st in sites:
            name, cat, got, pts = st["name"], st["category"], st["buildings"], st["pts"]
            if not pts:
                self.names.discard(name)
                self.warn(f"{name}: every building also belongs to a nearer target; skipped")
                continue
            mid = mid_of(pts)
            own = max(mid.distance_to_point(p) for p in pts)
            near = min((mid.distance_to_point(q) for o in sites if o is not st for q in o["pts"]),
                       default=float("inf"))
            r_def = min(own + 60, (own + near) / 2)
            self.m.triggers.add_triggerzone(mid, r_def, name=name, color={1: 0, 2: 0, 3: 1, 4: 0.15},
                                            properties={1: {"key": "PROPERTY_1",
                                                            "value": scenery.retribution_category(cat)}})
            for b, p in zip(got, pts):
                r = max(6.0, min(25.0, 0.3 * min(b.get("l") or 20, b.get("w") or 20)))
                label, base = self.zone_label(b.get("type") or "building", taken)
                # the properties the mission editor gives an "assign as" scenery zone
                props = {1: {"key": "ROLE", "value": ""}, 2: {"key": "VALUE", "value": ""},
                         3: {"key": "OBJECT ID", "value": str(b.get("id") or "")},
                         4: {"key": "NAME", "value": base}}
                self.m.triggers.add_triggerzone(p, r, name=label, color={1: 1, 2: 1, 3: 1, 4: 0.15},
                                                properties=props)
            owner, dist = self.nearest_cp(mid)
            owner_side = self.cps[owner]["side"] if owner else "?"
            tag = "AIRFIELD " if st.get("source") == "airfield" else ""
            self.report.append(f"SCENERY   {tag}{name!r} ({cat}, {len(got)} buildings: "
                               f"{', '.join(sorted({b['type'] for b in got}))}) -> {owner} ({owner_side}, "
                               f"{dist / 1000:.1f} km)")
            side = st.get("side", "red")
            if st.get("airfield") and owner != st["airfield"]:
                self.warn(f"{name}: nearest base is {owner}, not {st['airfield']}; Retribution gives it to {owner}")
            elif owner and owner_side != side and side in ("blue", "red"):
                self.warn(f"{name}: meant for {side}, but its nearest base {owner} is {owner_side}; "
                          "Retribution gives it to the nearest base. Move it, or move the base")
            if dist > 60_000:
                self.warn(f"{name} is {dist / 1000:.0f} km from its nearest base {owner}")

    # ---------------------------------------------------------------- aircraft rules
    def upgrade_modules(self) -> None:
        """Best module (SKILL.md): every squadron flies the best DCS version of its aircraft
        that fits the year and nation; custom factions get it added. Each swap is reported."""
        import best_module

        year = best_module.year_of(self.spec["campaign"].get("start"))
        for name, cp in self.cps.items():
            side = cp["side"]
            if side not in ("blue", "red"):
                continue
            fac = self.faction(side)
            country = fac.get("country", "") if isinstance(fac, dict) else ""
            for s in cp["spec"].get("squadrons") or []:
                ac = [s["aircraft"]] if isinstance(s["aircraft"], str) else list(s["aircraft"])
                out: list[str] = []
                for a in ac:
                    b, note = best_module.best(a, year, country)
                    if b != a:
                        if isinstance(fac, dict):
                            if b not in fac.setdefault("aircrafts", []):
                                fac["aircrafts"].append(b)
                            self.report.append(f"MODULE    {name} {s['primary']}: {a} -> {b} ({note})")
                        else:
                            self.warn(f"{name} {s['primary']}: {b} is the better module for {a}, but stock "
                                      f"faction '{fac}' may not have it; use a custom faction to swap")
                            b = a
                    else:
                        nf = best_module.no_fit_note(a, year)
                        if nf:
                            self.report.append(f"MODULE    {name} {s['primary']}: {nf}")
                    if b not in out:
                        out.append(b)
                s["aircraft"] = out

    def check_standoff(self) -> None:
        """Front spacing (SKILL.md): a TOWN FOB stays FOB_STANDOFF_NM (campaign.min_standoff_nm)
        or more from every enemy airfield. Airfields are never checked, and neither are FOBs
        with `military: true` (on a real army base, barracks or heliport): military sites may
        sit as close to the enemy as they really were."""
        nm = float(self.spec["campaign"].get("min_standoff_nm", FOB_STANDOFF_NM))
        for b, cb in self.cps.items():
            if cb["kind"] != "fob" or cb["side"] not in ("blue", "red") or cb["spec"].get("military"):
                continue
            real = self.ingame_bases.get(b) or {}
            if real.get("heliport") or real.get("buildings"):
                continue  # it stands on DCS's own heliport or in its own barracks
            for a, ca in self.cps.items():
                if ca["kind"] != "airfield" or ca["side"] in (cb["side"], "neutral"):
                    continue
                d = ca["pos"].distance_to_point(cb["pos"]) / 1852
                if d < nm:
                    self.warn(f"town FOB {b} ({cb['side']}) is {d:.1f} nm from enemy airfield {a}: keep town FOBs "
                              f"{nm:.0f} nm or more back (move it), or mark it `military: true` if it really is "
                              "an army base, barracks or heliport")

    def check_runways(self) -> None:
        """Runways (SKILL.md): a fixed-wing squadron needs a hard runway long enough for it."""
        import runways

        theater = self.spec["campaign"]["theater"]
        data = runways.load(theater)
        for name, cp in self.cps.items():
            if cp["kind"] != "airfield":
                continue
            r = runways.info(theater, name, data)
            self.report.append(f"RUNWAY    {name}: {r['length_m'] or '?'} m, {r['surface'] or 'surface ?'} "
                               f"({r['source'] or 'no data'}; DCS {r['dcs_class'] or 'no runway mesh'})"
                               + (f" - {r['note']}" if r["note"] else ""))
            for s in cp["spec"].get("squadrons") or []:
                ac = s["aircraft"] if isinstance(s["aircraft"], str) else s["aircraft"][0]
                status, text = runways.check(theater, name, ac, data)
                if status == "fail":
                    self.warn(f"RUNWAY {text} ({s['primary']} squadron): move the squadron to a longer paved runway")
                elif status == "unknown":
                    self.warn(f"RUNWAY {text}")

    # ---------------------------------------------------------------- routes
    def _route_points(self, r: dict[str, Any], label: str, via_override: Optional[list] = None) -> list:
        for end in ("from", "to"):
            if r[end] not in self.cps:
                raise SystemExit(f"{label}: '{r[end]}' is not a base, FOB or carrier in the spec")
        start, end = self.cps[r["from"]]["pos"], self.cps[r["to"]]["pos"]
        raw = r.get("via", []) if via_override is None else via_override
        via = [self.point(p, label) for p in raw]
        return [start] + via + [end]

    def road_cache(self) -> dict[str, Any]:
        """<id>.roads.json beside the spec (roads.py, dcs_road_check.py --import)."""
        path = self.spec_path.parent / f"{self.spec['campaign']['id']}.roads.json"
        if not path.is_file():
            return {}
        self.road_cache_path = path
        return json.loads(path.read_text(encoding="utf-8"))

    def routes(self) -> None:
        from dcs.point import PointAction
        from dcs.ships import HandyWind
        from dcs.vehicles import Armor

        cache = self.road_cache()
        for i, r in enumerate(self.spec.get("routes", [])):
            if isinstance(r, (list, tuple)):
                r = {"from": r[0], "to": r[1]}
            key = json.dumps([r["from"], r["to"], [list(map(float, p)) for p in r.get("via", [])]])
            entry = cache.get(key)
            source = "hints only"
            override = None
            if entry and entry.get("dcs_via") is not None:
                override, source = entry["dcs_via"], "DCS roads"
            elif entry:
                override, source = entry["via"], "OSM roads"
            elif r.get("road") is not False:
                self.warn(f"route {r['from']} - {r['to']} is not on roads yet: run roads.py on the spec")
            label = f"route {r['from']} - {r['to']}"
            pts = self._route_points(r, label, override)
            if entry and entry.get("start") and entry.get("end"):
                # Reference practice: the route ends ON the road a few km outside each base.
                s = entry.get("dcs_start") or entry["start"]
                e = entry.get("dcs_end") or entry["end"]
                pts[0], pts[-1] = self.point(s, label), self.point(e, label)
                for end, p in (("from", pts[0]), ("to", pts[-1])):
                    near, _ = self.nearest_cp(p)
                    if near != r[end]:
                        self.warn(f"{label}: its {end} end is nearest {near}, so Retribution would join the "
                                  f"route to {near}, not {r[end]}; rerun roads.py with a smaller --end-offset-km")
            if entry and entry.get("gaps"):
                source += f", {len(entry['gaps'])} straight gap(s)"
            g = self.m.vehicle_group(self.blue, self.unique(f"Route {r['from']} - {r['to']}"), Armor.M_113,
                                     pts[0])
            for p in pts[1:]:
                g.add_waypoint(p, PointAction.OffRoad)
            spawns = 0
            for end, key_ in (("from", "spawn_from"), ("to", "spawn_to")):
                sp = (entry or {}).get(key_) or []
                if len(sp) < 3:
                    continue
                # Scout HMMWV, CJTF Blue, "On Road" points along the road behind the route end.
                sp_pts = [self.point(q, label) for q in sp]
                h = self.m.vehicle_group(self.blue, self.unique(f"Convoy spawn {r[end]} ({r['from']} - {r['to']})"),
                                         Armor.M1043_HMMWV_Armament, sp_pts[0], move_formation=PointAction.OnRoad)
                h.points[0].action = PointAction.OnRoad
                for q in sp_pts[1:]:
                    h.add_waypoint(q, PointAction.OnRoad)
                spawns += 1
            km = sum(a.distance_to_point(b) for a, b in zip(pts, pts[1:])) / 1000
            sides = {self.cps[r["from"]]["side"], self.cps[r["to"]]["side"]}
            self.report.append(f"ROUTE {r['from']} - {r['to']} ({km:.0f} km, {len(pts)} waypoints, {source}, "
                               f"{spawns} convoy spawns)" + ("  <- FRONT" if sides == {"blue", "red"} else ""))
            if entry and self.charts is not None:
                self.road_check(label, entry)
        for r in self.spec.get("shipping_lanes", []):
            label = f"lane {r['from']} - {r['to']}"
            if len(r.get("via", [])) < 2:
                raise SystemExit(f"{label}: give at least two 'via' points at sea (first off the "
                                 "'from' port, last off the 'to' port); ships do not avoid land")
            for end in ("from", "to"):
                if r[end] not in self.cps:
                    raise SystemExit(f"{label}: '{r[end]}' is not a base or FOB in the spec")
            # Ships start and end at sea: the lane is the via points only. Retribution
            # gives it to the control points nearest its first and last points.
            pts = [self.point(p, label) for p in r["via"]]
            for end, p in (("from", pts[0]), ("to", pts[-1])):
                near = min((n for n, c in self.cps.items() if c["kind"] != "offmap"),
                           key=lambda n: p.distance_to_point(self.cps[n]["pos"]))
                if near != r[end]:
                    self.warn(f"{label}: its {end} end is nearest {near}, not {r[end]}; move that point")
            g = self.m.ship_group(self.blue, self.unique(f"Lane {r['from']} - {r['to']}"), HandyWind, pts[0])
            for p in pts[1:]:
                g.add_waypoint(p)
            self.report.append(f"LANE {r['from']} - {r['to']}")

    def road_summary(self) -> None:
        """One warning for all route points off the DCS roads (road graph / terrain, or charts)."""
        off = {lab: sum(1 for p in c["points"] if p["state"] == "off") for lab, c in self.route_checks.items()}
        off = {lab: n for lab, n in off.items() if n}
        if off:
            total = sum(c["n"] for c in self.route_checks.values())
            routes = ", ".join(f"{k.replace('route ', '')} {n}" for k, n in off.items())
            if getattr(self, "_srf_roads", None) is not None:
                self.warn(f"{sum(off.values())} of {total} route points are more than 150 m from any DCS road "
                          f"({len(off)} routes: {routes}): convoys drive On Road, so add a `via` on the right road "
                          "and rerun roads.py (OFF-ROAD lines above)")
            elif self.charts is None:
                self.warn(f"{sum(off.values())} of {total} route points have no F10 map road within 150 m "
                          f"({len(off)} routes: {routes}); the DCS map export has main roads only, so check those "
                          "points on the PC (roads.py with DCS installed) or in the mission editor")
            else:
                self.warn(f"{sum(off.values())} of {total} route points have no DCS chart road within 150 m "
                          f"({len(off)} routes: {routes}); the 1:500k/1:250k charts leave out minor roads, so check "
                          "those points in the mission editor, or run roads.py --snap-charts (OFF-ROAD lines above)")

    def road_check(self, label: str, entry: dict[str, Any]) -> None:
        """Every waypoint, route end and convoy spawn point against the DCS roads: the road
        graph (rn4.py), else the terrain's painted roads (dcs_surface.py), else the raster
        charts (dcs_landclass.check_route_points). A ROADCHK line per route, OFF-ROAD
        lines for the points with no road within 150 m."""
        import dcs_landclass
        import dcs_surface

        import rn4

        if not hasattr(self, "_srf_roads"):
            self._rn4 = rn4.for_theater(self.theater_key)  # DCS's road graph first, then the painted roads
            self._srf_roads = self._rn4 or dcs_surface.for_theater(self.theater_key)
        if self._srf_roads is not None:
            import dcs_charts

            mod = rn4 if self._rn4 is not None else dcs_surface
            chk = mod.check_route_points(self._srf_roads, entry, dcs_charts.LiteTerrain(self.theater_key))
            self.route_checks[label] = chk
            self.report.append(f"ROADCHK   {label}: {mod.summary_line(chk)}")
            for p in chk["points"]:
                if p["state"] == "off":
                    self.report.append(f"OFF-ROAD  {label} {p['where']}[{p['i']}] [{p['lat']}, {p['lon']}]: no DCS "
                                       f"road within {dcs_surface.ROAD_NEAR_M:.0f} m")
            return
        if self.charts is None and self.geodata() is not None and self.geodata().has_roads():
            import geodata

            chk = geodata.check_route_points(self.geodata(), entry)
            self.route_checks[label] = chk
            self.report.append(f"ROADCHK   {label}: {geodata.summary_line(chk)}")
            for p in chk["points"]:
                if p["state"] == "off":
                    self.report.append(f"OFF-ROAD  {label} {p['where']}[{p['i']}] [{p['lat']}, {p['lon']}]: no F10 "
                                       f"map road within {geodata.ROAD_NEAR_M:.0f} m (main roads only)")
            return
        if self.charts is None:
            self.report.append(f"ROADCHK   {label}: not checked (no DCS map source)")
            return
        chk = dcs_landclass.check_route_points(self.charts, entry)
        self.route_checks[label] = chk
        self.report.append(f"ROADCHK   {label}: {dcs_landclass.summary_line(chk)}")
        for p in chk["points"]:
            if p["state"] == "off":
                self.report.append(f"OFF-ROAD  {label} {p['where']}[{p['i']}] [{p['lat']}, {p['lon']}]: no chart road "
                                   f"within {dcs_landclass.NEAR_ROAD_M:.0f} m")

    def zones(self) -> None:
        for name, cp in self.cps.items():
            spec = cp["spec"]
            if cp["kind"] not in ("airfield", "fob"):
                continue
            lz = spec.get("ctld")
            if lz is None:
                continue
            for j, z in enumerate(lz if isinstance(lz, list) else [lz]):
                if z is True:
                    z = {"near": name, "bearing": 45, "km": 0.8}
                pos = self.point(z.get("at", z), f"{name} CTLD")
                zname = f"{name} CTLD" + (f"-{j}" if j else "")
                self.m.triggers.add_triggerzone(pos, float(z.get("radius_m", 250)), name=zname)
                self.report.append(f"CTLD ZONE {zname}")

    # ---------------------------------------------------------------- factions and yaml
    def faction(self, side: str) -> Any:
        if side in self._faction_cache:
            return self._faction_cache[side]
        self._faction_cache[side] = self._load_faction(side)
        return self._faction_cache[side]

    def _load_faction(self, side: str) -> Any:
        f = self.spec["factions"][side]
        if isinstance(f, str) and not f.lower().endswith(".json"):
            return f  # a faction Retribution already has, by name
        if isinstance(f, str):
            path = (self.spec_path.parent / f).resolve()
            data = json.loads(path.read_text(encoding="utf-8"))
        else:
            data = dict(f)
        return data

    def squadrons(self) -> dict[Any, list]:
        out: dict[Any, list] = {}
        for name, cp in self.cps.items():
            sq = cp["spec"].get("squadrons")
            if not sq:
                continue
            key = cp["airport_id"] if cp["kind"] == "airfield" else name
            entries = []
            for s in sq:
                e: dict[str, Any] = {"primary": s["primary"]}
                if s.get("secondary") is not None:
                    e["secondary"] = s["secondary"]
                ac = s["aircraft"]
                e["aircraft"] = [ac] if isinstance(ac, str) else list(ac)
                for k in ("size", "name", "nickname", "female_pilot_percentage", "aircraft_type"):
                    if s.get(k) is not None:
                        e[k] = s[k]
                entries.append(e)
            out[key] = entries
        return out

    def write(self) -> Path:
        c = self.spec["campaign"]
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "factions").mkdir(exist_ok=True)

        start = c.get("start")
        if isinstance(start, str):
            start = datetime.datetime.fromisoformat(start)
        if isinstance(start, datetime.datetime):
            self.m.start_time = start
        elif isinstance(start, datetime.date):
            self.m.start_time = datetime.datetime.combine(start, datetime.time(12))

        doc: dict[str, Any] = {
            "name": c["name"],
            "theater": _ret.THEATER_YAML_NAME[self.theater_key],
            "authors": c.get("authors", "Claude campaign maker"),
        }
        factions = {}
        for side, key in (("blue", "recommended_player_faction"), ("red", "recommended_enemy_faction")):
            fac = self.faction(side)
            if isinstance(fac, dict):
                src_f = self.spec["factions"][side]
                if isinstance(src_f, str) and src_f.lower().endswith(".json"):
                    # the spec's own faction file is written below: no second copy under a
                    # name-derived file (two files with one faction name in Retribution's folder)
                    factions[side] = Path(src_f).name
                else:
                    fname = re.sub(r"[^A-Za-z0-9_]+", "_", fac["name"]).strip("_").lower() + ".json"
                    (self.out / "factions" / fname).write_text(json.dumps(fac, indent=2, ensure_ascii=False) + "\n",
                                                               encoding="utf-8")
                    factions[side] = fname
            doc[key] = fac
        doc["description"] = c.get("description", "")
        doc["miz"] = f"{self.id}.miz"
        doc["performance"] = int(c.get("performance", 1))
        doc["version"] = CAMPAIGN_FORMAT
        if start is not None:
            doc["recommended_start_date"] = start
        money = c.get("budget", {})
        if "blue" in money:
            doc["recommended_player_money"] = int(money["blue"])
        if "red" in money:
            doc["recommended_enemy_money"] = int(money["red"])
        income = c.get("income", {})
        if "blue" in income:
            doc["recommended_player_income_multiplier"] = float(income["blue"])
        if "red" in income:
            doc["recommended_enemy_income_multiplier"] = float(income["red"])
        doc["advanced_iads"] = bool(c.get("advanced_iads", False))
        if self.iads and doc["advanced_iads"]:
            doc["iads_config"] = self.iads
        if c.get("settings"):
            for key, value in c["settings"].items():
                if isinstance(value, str) and re.fullmatch(r"\d+:\d\d(:\d\d)?", value.strip()):
                    self.warn(f"settings.{key} = '{value}' is text: Retribution keeps it as a string and "
                              "the RetroCampaign planner fails on it; leave it out or give seconds")
            doc["settings"] = dict(c["settings"])
        if c.get("personality"):
            # RetroCampaign commander doctrine per side; the converter reads it
            # (--blue/--red-personality still win), Retribution ignores the key.
            doc["retrocampaign_personality"] = {k: str(v) for k, v in dict(c["personality"]).items()
                                                if k in ("blue", "red")}
        if c.get("payloads"):
            # Per-campaign loadouts for the converter (DCS type id or Retribution aircraft
            # name -> task -> payload name); Retribution ignores the key, and every other
            # campaign keeps the aircraft's normal loadouts.
            table = c["payloads"]
            if not isinstance(table, dict) or not all(isinstance(v, dict) for v in table.values()):
                self.warn("campaign.payloads must map aircraft -> {task: payload name}; left out")
            else:
                # A task's value is a payload name, or the loadout itself as
                # {pylon number: weapon CLSID} (converter/payload_overrides.py).
                doc["retrocampaign_payloads"] = {
                    str(a): {str(t): ({int(n): str(w) for n, w in p.items()} if isinstance(p, dict) else str(p))
                             for t, p in tasks.items()}
                    for a, tasks in table.items()}
        fixed_sites = [o["name"] for o in self.spec.get("objectives") or []
                       if o.get("fixed") and o.get("type") in AIR_DEFENCE_TYPES]
        if fixed_sites:
            # Air-defence sites the converter must not move onto its SAM template sites
            # (converter/sam_templates.py): `fixed: true` keeps them where the spec put them,
            # in the converted mission too. Retribution ignores the key.
            doc["retrocampaign_fixed_sites"] = fixed_sites
        if any(self.ingame_bases.values()):
            # FOBs on DCS's own heliports and in its own barracks (ingame.py): the converter
            # bases them on the heliport and the map's buildings (converter/ingame.py) instead
            # of placing a FARP and a compound. Retribution ignores the key.
            doc["retrocampaign_ingame_bases"] = {k: v for k, v in self.ingame_bases.items() if v}
        if c.get("merge_fronts_km") is not None:
            # How close two fronts may be before the converter makes them one
            # (converter/links.py merge_close_fronts). Retribution ignores the key.
            doc["retrocampaign_merge_fronts_km"] = float(c["merge_fronts_km"])
        if c.get("runtime"):
            # RetroCampaign runtime settings for this campaign only (rc_config.lua sections,
            # merged over its defaults; the server's RetroCampaignConfig still wins).
            # Retribution ignores the key.
            if not isinstance(c["runtime"], dict):
                self.warn("campaign.runtime must map rc_config sections to settings; left out")
            else:
                doc["retrocampaign_runtime"] = dict(c["runtime"])
        style = str(c.get("style") or "").strip().lower()
        if style:
            # Converter play style (converter/acecombat.py: "ace_combat" = unlimited player
            # weapons, the MSL/SP/GUN counter, story briefings); Retribution ignores the key.
            if style not in STYLES:
                self.warn(f"campaign.style '{style}' unknown (known: {', '.join(STYLES)}); left out")
            else:
                doc["retrocampaign_style"] = style
                if isinstance(c.get(style), dict):
                    doc[f"retrocampaign_{style}"] = dict(c[style])
        story = self.spec.get("story")
        if story:
            # Story briefing for the converter (shared prologue, one text per side);
            # Retribution ignores the key.
            if not isinstance(story, dict) or not (story.get("blue") or story.get("red") or story.get("prologue")):
                self.warn("story must be a mapping with prologue / blue / red texts; left out")
            else:
                doc["retrocampaign_story"] = {k: str(story[k]).rstrip() + "\n"
                                              for k in ("title", "prologue", "blue", "red") if story.get(k)}
        if self.ground_forces:
            doc["ground_forces"] = self.ground_forces
        if self.spec.get("carrier_names"):
            doc["carriers"] = self.spec["carrier_names"]
        doc["squadrons"] = self.squadrons()

        text = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=100, default_flow_style=False)
        # Name every airfield id used as a squadron key.
        id_to_name = {cp["airport_id"]: n for n, cp in self.cps.items() if cp["kind"] == "airfield"}
        text = re.sub(r"^  (\d+):$", lambda mm: f"  {mm.group(1)}:  # {id_to_name.get(int(mm.group(1)), '?')}",
                      text, flags=re.M)
        header = [f"# {c['name']}", "# Built by the retribution-campaign-maker skill from "
                  f"{self.id}.spec.yaml; edit the spec and rebuild rather than this file."]
        for src in c.get("sources", []):
            header.append(f"# Source: {src}")
        yaml_path = self.out / f"{self.id}.yaml"
        yaml_path.write_text("---\n" + "\n".join(header) + "\n" + text, encoding="utf-8")

        self.m.set_description_text(re.sub(r"<[^>]+>", "", str(c.get("description", "")))[:4000])
        self.m.save(str(self.out / f"{self.id}.miz"))
        if self.spec_path.resolve() != (self.out / f"{self.id}.spec.yaml").resolve():
            shutil.copy2(self.spec_path, self.out / f"{self.id}.spec.yaml")
        rc = getattr(self, "road_cache_path", None)
        if rc is not None and rc.resolve() != (self.out / rc.name).resolve():
            shutil.copy2(rc, self.out / rc.name)
        # FARP sites (overlay.py draws them) and, with use_osm, the OSM answers they were
        # checked against.
        if self.osm_cache is not None:
            self.osm_cache.save()
            oc = self.osm_cache_path
            if oc.is_file() and oc.resolve() != (self.out / oc.name).resolve():
                shutil.copy2(oc, self.out / oc.name)
        (self.out / f"{self.id}.pads.json").write_text(json.dumps(self.pad_sites, indent=1), encoding="utf-8")
        # Spec-relative faction files travel with it, so the output folder rebuilds on its own.
        for side in ("blue", "red"):
            f = self.spec["factions"][side]
            if isinstance(f, str) and f.lower().endswith(".json"):
                src = (self.spec_path.parent / f).resolve()
                dst = (self.out / f).resolve()
                dst.parent.mkdir(parents=True, exist_ok=True)
                fac = self.faction(side)
                if isinstance(fac, dict):  # with the best-module additions
                    dst.write_text(json.dumps(fac, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                elif src != dst:
                    shutil.copy2(src, dst)
        (self.out / "build_report.txt").write_text(
            "\n".join(self.report + [""] + [f"WARNING: {w}" for w in self.warnings]) + "\n", encoding="utf-8")
        self.factions_written = factions
        return yaml_path


def install(folder: Path) -> list[str]:
    done = []
    # The campaign yaml is <id>.yaml; <id>.spec.yaml beside it is the builder's input.
    yaml_file = folder / f"{folder.name}.yaml"
    stem = yaml_file.stem
    miz = folder / f"{stem}.miz"
    for dest in (_ret.SAVED_GAMES_RET / "Campaigns", _ret.RETRIBUTION / "resources" / "campaigns"):
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copy2(yaml_file, dest / yaml_file.name)
        shutil.copy2(miz, dest / miz.name)
        done.append(f"{yaml_file.name} + {miz.name} -> {dest}")
    # one file per faction name: an older build may have left a second file with the same
    # faction (Retribution would list it twice); the newest wins
    by_name: dict[str, Path] = {}
    for fac in sorted((folder / "factions").glob("*.json"), key=lambda p: p.stat().st_mtime):
        try:
            nm = json.loads(fac.read_text(encoding="utf-8")).get("name") or fac.stem
        except Exception:  # noqa: BLE001 - not a faction file: install it as it is
            nm = fac.stem
        if nm in by_name:
            done.append(f"skipped {by_name[nm].name}: same faction name as {fac.name} (delete the older file)")
        by_name[nm] = fac
    for fac in by_name.values():
        for dest in (_ret.SAVED_GAMES_RET / "Factions", _ret.CONVERTER_USER_DIR / "Retribution" / "Factions"):
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copy2(fac, dest / fac.name)
            done.append(f"{fac.name} -> {dest}")
    return done


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("spec", type=Path)
    p.add_argument("--out", type=Path, default=_ret.CONVERTER / "campaigns")
    p.add_argument("--install", action="store_true")
    p.add_argument("--osm", action="store_true",
                   help="also check placements against OpenStreetMap (Overpass); default: DCS terrain layers + landmap")
    a = p.parse_args()
    spec_path = a.spec.resolve()
    with open(spec_path, encoding="utf-8") as f:
        spec = yaml.safe_load(f)
    b = Builder(spec, spec_path, a.out.resolve())
    if a.osm or b.use_osm:
        b.enable_osm()
    import dcs_surface

    srf_routes = dcs_surface.for_theater(b.theater_key) is not None
    print(f"Placement checks: {b.placement_sources()}", flush=True)
    b.report.append(f"CHECKS    placement: {b.placement_sources()}; routes: "
                    + ("DCS road network (rn4)" if __import__("rn4").for_theater(b.theater_key) is not None else
                       "DCS terrain roads" if srf_routes else
                       "DCS chart roads" if b.charts is not None else
                       "F10 map roads from the DCS map export (main roads only)"
                       if b.geodata() is not None and b.geodata().has_roads() else "none (no DCS map source)"))
    b.airfields()
    b.fobs()
    b.naval_bases()
    b.objectives()
    b.airfield_targets()
    b.place_scenery()
    b.upgrade_modules()
    b.check_runways()
    b.check_standoff()
    b.routes()
    b.road_summary()
    b.zones()
    sides = {cp["side"] for cp in b.cps.values()}
    if not {"blue", "red"} <= sides:
        b.warn("the campaign needs at least one blue and one red base")
    yaml_path = b.write()
    print("\n".join(b.report))
    print(f"\nWrote {yaml_path} and {yaml_path.with_suffix('.miz').name} ({len(b.warnings)} warnings)")
    if a.install:
        for line in install(b.out):
            print("Installed", line)


if __name__ == "__main__":
    main()
