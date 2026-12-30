"""Exports a Retribution `Game` to `RetroCampaign_Data.lua` (plan.md section 5.3).

The output is one global Lua table of plain data. Conventions:

* Positions are DCS map coordinates in metres as `{ x = <north>, y = <east> }`, i.e. a
  DCS vec2 (`y` here is `z` in a DCS vec3). Headings are degrees, clockwise from north.
* Sides are the strings "blue", "red", "neutral". `meta.coalitionIds` maps them to
  `coalition.side` numbers.
* Ids are Retribution's own UUID strings (control points, objectives, squadrons, front
  lines) or integers (groups and units inside objectives).
* Unit types are referenced by Retribution variant id (for example "M1A2 Abrams") and
  described once in `unitTypes`. `dcsType` is the DCS type name.
* Tasks use the `FlightType` member names (BARCAP, AEWC, SEAD_ESCORT, ...).
"""

from __future__ import annotations

import dataclasses
import datetime
import enum
import json
import logging
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable, Optional

from . import CONVERTER_VERSION, DATA_FORMAT_VERSION, RETRIBUTION_PINNED_COMMIT, faction_keys, luaser, payload_overrides

if TYPE_CHECKING:
    from game import Game

log = logging.getLogger("ret2dcs")

LUA_GLOBAL = "RetroCampaignData"
DATA_FILE_NAME = "RetroCampaign_Data.lua"

CP_TYPE_NAMES = {
    "AIRBASE": "airbase",
    "AIRCRAFT_CARRIER_GROUP": "carrier",
    "LHA_GROUP": "lha",
    "FARP": "farp",
    "FOB": "fob",
    "OFF_MAP": "offmap",
}

TGO_KINDS = {
    "SamGroundObject": "sam",
    "EwrGroundObject": "ewr",
    "BuildingGroundObject": "building",
    "IadsBuildingGroundObject": "iadsBuilding",
    "VehicleGroupGroundObject": "vehicleGroup",
    "ShipGroundObject": "ship",
    "CarrierGroundObject": "carrier",
    "LhaGroundObject": "lha",
    "MissileSiteGroundObject": "missile",
    "CoastalSiteGroundObject": "coastal",
    "MotorpoolGroundObject": "motorpool",
}


# --------------------------------------------------------------------------- helpers


def _r(value: float) -> float:
    return round(float(value), 2)


def _pt(p: Any) -> dict[str, float]:
    return {"x": _r(p.x), "y": _r(p.y)}


def _pth(p: Any) -> dict[str, float]:
    d = _pt(p)
    heading = getattr(p, "heading", None)
    if heading is not None:
        d["heading"] = _r(heading.degrees)
    return d


def _is_arm(weapon: Any) -> bool:
    """True for an anti-radiation missile (Retribution's resources/weapons data)."""
    from game.data.weapons import WeaponType

    group = getattr(weapon, "weapon_group", None)
    return group is not None and group.type is WeaponType.ARM


def _meters(distance: Any) -> Optional[float]:
    return _r(distance.meters) if distance is not None else None


def _side(player: Any) -> str:
    return player.name.lower()  # Player.BLUE -> "blue"


def _id(obj: Any) -> str:
    return str(obj.id)


def _safe_can_operate(cp: Any, aircraft: Any) -> bool:
    """ControlPoint.can_operate; a control point that cannot answer counts as no."""
    try:
        return bool(cp.can_operate(aircraft))
    except Exception:
        return False


def _counts(units: dict[Any, int]) -> dict[str, int]:
    """{GroundUnitType: n} -> {variant id: n}, stable order, zero counts dropped."""
    out = {u.variant_id: int(n) for u, n in units.items() if n}
    return dict(sorted(out.items()))


def durations_in_seconds(settings: dict[str, Any]) -> dict[str, Any]:
    """A campaign yaml may set a duration as text ("1:00:00"); Retribution keeps the
    string, and the runtime's planner did arithmetic on it ("attempt to perform
    arithmetic on a string value" planning blue, Herbststurm 1990). Every *_duration
    setting written as H:MM:SS, MM:SS or a number in text becomes seconds."""
    out = dict(settings)
    for key, value in settings.items():
        if not (key.endswith("_duration") and isinstance(value, str)):
            continue
        parts = value.strip().split(":")
        try:
            numbers = [float(p) for p in parts]
        except ValueError:
            log.warning("Setting %s = %r is not a duration; left out", key, value)
            del out[key]
            continue
        seconds = 0.0
        for n in numbers:
            seconds = seconds * 60 + n
        out[key] = seconds
    return out


def plain(value: Any, _depth: int = 0) -> Any:
    """Generic conversion of Retribution settings/doctrine objects to plain data."""
    if _depth > 12:
        raise RecursionError("object graph too deep for plain()")
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value
    if isinstance(value, enum.Enum):
        return value.name
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime.timedelta):
        return value.total_seconds()
    if isinstance(value, (datetime.datetime, datetime.date, datetime.time)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, type):
        return getattr(value, "id", value.__name__)
    cls = type(value).__name__
    if cls == "Distance":
        return _r(value.meters)
    if cls == "Speed":
        return _r(value.meters_per_second)
    if cls == "Heading":
        return _r(value.degrees)
    if isinstance(value, dict):
        out: dict[Any, Any] = {}
        for k, v in value.items():
            key = plain(k, _depth + 1)
            if not isinstance(key, (str, int)) or isinstance(key, bool):
                key = str(key)
            out[key] = plain(v, _depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [plain(v, _depth + 1) for v in value if v is not None]
    if isinstance(value, (set, frozenset)):
        items = [plain(v, _depth + 1) for v in value]
        return sorted(items, key=str)
    if dataclasses.is_dataclass(value):
        return {
            f.name: plain(getattr(value, f.name), _depth + 1)
            for f in dataclasses.fields(value)
        }
    raise TypeError(f"plain(): unsupported type {type(value).__name__}")


# ------------------------------------------------------------------ unit type registry


def side_countries(game: "Game") -> dict[str, dict[str, Any]]:
    """The one DCS country each side spawns under (.miz and runtime use the same).

    A DCS country belongs to one coalition only. In a mirror match (both factions
    use the same country) red spawns under "Combined Joint Task Forces Red".
    """
    from dcs.countries import CombinedJointTaskForcesRed

    blue = game.blue.faction.country
    red = game.red.faction.country
    if red.id == blue.id:
        red = CombinedJointTaskForcesRed()
    return {
        "blue": {"id": blue.id, "name": blue.name},
        "red": {"id": red.id, "name": red.name},
    }


class UnitTypeRegistry:
    """Collects every unit type the data refers to and describes each one once."""

    def __init__(self, date: Any = None, factions: tuple = ()) -> None:
        self.ground: dict[str, dict[str, Any]] = {}
        self.ship: dict[str, dict[str, Any]] = {}
        self.aircraft: dict[str, dict[str, Any]] = {}
        self.static: dict[str, dict[str, Any]] = {}
        #: The campaign date when its settings restrict weapons by date (else None), and
        #: the factions (blue, red) whose weapon dates apply (Fulcrum pack, 1989: F-15Cs
        #: carried AIM-120C, F-16s JDAM and AIM-9X, Su-24s KAB-1500LG-Pr).
        self.date = date
        self.factions = tuple(f for f in factions if f is not None)
        self.degraded: dict[str, list[str]] = {}  # type -> tasks whose loadout changed

    def _faction_for(self, a: Any) -> Any:
        """The faction that flies `a` (blue's if both do), else blue's."""
        for faction in self.factions:
            try:
                if a in faction.all_aircrafts:
                    return faction
            except Exception:
                continue
        return self.factions[0] if self.factions else None

    def add(self, unit_type: Any) -> Optional[str]:
        if unit_type is None:
            return None
        cls = type(unit_type).__name__
        if cls == "GroundUnitType":
            self.ground.setdefault(unit_type.variant_id, self._ground(unit_type))
        elif cls == "ShipUnitType":
            self.ship.setdefault(unit_type.variant_id, self._ship(unit_type))
        elif cls == "AircraftType":
            if unit_type.variant_id not in self.aircraft:
                self.aircraft[unit_type.variant_id] = self._aircraft(unit_type)
        else:
            raise TypeError(f"unknown unit type class {cls}")
        return unit_type.variant_id

    def add_all(self, unit_types: Iterable[Any]) -> list[str]:
        return sorted({self.add(u) for u in unit_types if u is not None})  # type: ignore[type-var]

    def add_static(self, dcs_type: Any) -> str:
        if dcs_type.id not in self.static:
            self.static[dcs_type.id] = {
                "dcsType": dcs_type.id,
                "name": getattr(dcs_type, "name", None),
                "shapeName": getattr(dcs_type, "shape_name", None) or None,
                "category": getattr(dcs_type, "category", None) or None,
                "rate": getattr(dcs_type, "rate", None),
            }
        return dcs_type.id

    @staticmethod
    def _common(u: Any) -> dict[str, Any]:
        dcs = u.dcs_unit_type
        return {
            "dcsType": dcs.id,
            "name": u.display_name,
            "unitClass": u.unit_class.name,
            "price": u.price,
            "threatRange": getattr(dcs, "threat_range", None) or None,
            "detectionRange": getattr(dcs, "detection_range", None) or None,
        }

    def _ground(self, u: Any) -> dict[str, Any]:
        d = self._common(u)
        d["spawnWeight"] = u.spawn_weight
        d["reversedHeading"] = u.reversed_heading or None
        return d

    def _ship(self, u: Any) -> dict[str, Any]:
        return self._common(u)

    def _aircraft(self, a: Any) -> dict[str, Any]:
        from game.ato.flighttype import FlightType
        from game.ato.loadouts import Loadout

        dcs = a.dcs_unit_type
        capable = [t for t in FlightType if a.capable_of(t)]
        payloads: dict[str, Any] = {}
        for task in capable:
            loadout = Loadout.default_for_task_and_aircraft(task, dcs)
            # Better air-to-ground loadouts where Retribution's are empty or weak.
            loadout = payload_overrides.loadout_for(a, task, loadout, payload_overrides.MISSING)
            # restrict_weapons_by_date: Retribution's own date rule (Loadout.degrade_for_date:
            # each late weapon gets its period fallback or goes; the faction's
            # weapons_introduction_year_overrides count), after the overrides, which name
            # modern weapons outright.
            if self.date is not None:
                faction = self._faction_for(a)
                if faction is not None:
                    before = {n: w.clsid for n, w in loadout.pylons.items() if w is not None}
                    loadout = loadout.degrade_for_date(a, self.date, faction)
                    after = {n: w.clsid for n, w in loadout.pylons.items() if w is not None}
                    if after != before:
                        self.degraded.setdefault(a.variant_id, []).append(task.name)
            pylons = {
                int(num): weapon.clsid
                for num, weapon in sorted(loadout.pylons.items())
                if weapon is not None
            }
            if not pylons and loadout.name == "Empty":
                continue  # no payload defined for this task; runtime uses a clean jet
            arms = sum(
                1
                for weapon in loadout.pylons.values()
                if weapon is not None and _is_arm(weapon)
            )
            payloads[task.name] = {"name": loadout.name, "pylons": pylons, "arm": arms}
        return {
            "dcsType": dcs.id,
            "name": a.display_name,
            "unitClass": a.unit_class.name,
            "price": a.price,
            "helicopter": bool(a.helicopter),
            "flyable": bool(a.flyable),
            "carrierCapable": bool(a.carrier_capable),
            "lhaCapable": bool(a.lha_capable),
            "maxGroupSize": a.max_group_size,
            "maxMissionRange": _meters(a.max_mission_range),
            "cruiseAltitude": _meters(a.cruise_altitude),
            "combatAltitude": _meters(a.combat_altitude),
            "fuelMax": getattr(dcs, "fuel_max", None),
            "cabinSize": a.cabin_size or None,
            "canCarryCrates": a.can_carry_crates or None,
            "taskPriorities": dict(
                sorted((t.name, int(p)) for t, p in a.task_priorities.items())
            ),
            "payloads": payloads,
        }

    def to_data(self) -> dict[str, Any]:
        return {
            "aircraft": dict(sorted(self.aircraft.items())),
            "ground": dict(sorted(self.ground.items())),
            "ship": dict(sorted(self.ship.items())),
            "static": dict(sorted(self.static.items())),
        }


# ------------------------------------------------------------------------ the exporter


class Exporter:
    def __init__(self, game: "Game") -> None:
        self.game = game
        # Loadouts follow the campaign's date when its settings restrict weapons by date.
        dated = bool(getattr(game.settings, "restrict_weapons_by_date", False))
        self.types = UnitTypeRegistry(
            date=game.date if dated else None,
            factions=(game.blue.faction, game.red.faction),
        )
        self.cps = list(game.theater.controlpoints)
        self.cp_index = {cp: i for i, cp in enumerate(self.cps)}
        self.route_ids: dict[tuple[str, frozenset[Any]], str] = {}
        self.warnings: list[str] = []

    # ---- meta ---------------------------------------------------------------

    def meta(self) -> dict[str, Any]:
        from game.version import VERSION

        game = self.game
        source = dict(getattr(game, "_rc_source", {}) or {})
        return {
            "dataFormat": DATA_FORMAT_VERSION,
            # Identifies this generated world. A save file belongs to one data file.
            "dataId": uuid.uuid4().hex,
            "converterVersion": CONVERTER_VERSION,
            # The .miz carries a MapObjectIsDead trigger and a ruin trigger per target
            # map building (miz.py place_scenery_triggers; runtime rc_state).
            "sceneryTriggers": True,
            "retributionVersion": VERSION,
            "retributionCommit": RETRIBUTION_PINNED_COMMIT[:8],
            "retributionCommitVerified": False,
            "campaign": source.get("campaign_name") or game.campaign_name,
            "source": {k: v for k, v in source.items() if v is not None},
            "theater": game.theater.terrain.name,
            "turn": game.turn,
            "startDate": game.date.isoformat(),
            "startTime": game.conditions.start_time.isoformat(),
            "factions": {
                "blue": game.blue.faction.name,
                "red": game.red.faction.name,
            },
            "coalitionIds": {"neutral": 0, "red": 1, "blue": 2},
            "sideCountry": side_countries(game),
            "coords": "x = DCS x (north), y = DCS z (east), metres; headings in degrees",
            "settings": durations_in_seconds(plain(game.settings)),
        }

    # ---- control points -----------------------------------------------------

    def zell_launchers(self, cp: Any, helipads: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The F-104 and F-100D ZELL launchers beside a FOB's pads (links.zell_spots),
        placed in the .miz as one-aircraft heliports with dynamic spawn (miz.py
        place_zell_launchers). Named like its pads: "Gori FOB F-104 ZELL"."""
        from dcs.mapping import Point

        from .links import ZELL_LAUNCHERS, zell_spots

        theater = self.game.theater
        terrain = cp.position._terrain

        def on_land(x: float, y: float, strict: bool) -> bool:
            try:
                return bool(theater.is_on_land(Point(x, y, terrain), ignore_exclusion=not strict))
            except Exception:  # noqa: BLE001 - no landmap: take the spot
                return True

        pads = [(p["x"], p["y"], p.get("heading", 0.0)) for p in helipads]
        base = pad_name(cp.name, cp.cptype.name, 1).rsplit(" Pad ", 1)[0]  # "Gori FOB"
        out = []
        for k, x, y, heading in zell_spots(pads, (cp.position.x, cp.position.y), on_land):
            dcs_type, word = ZELL_LAUNCHERS[k]
            out.append({"type": dcs_type, "x": _r(x), "y": _r(y), "heading": _r(heading),
                        "rcName": f"{base} {word}"})
        if len(out) < len(ZELL_LAUNCHERS):
            self.warnings.append(f"{cp.name}: {len(ZELL_LAUNCHERS) - len(out)} ZELL launcher(s) found no dry ground beside the pads")
        return out

    def control_point(self, cp: Any) -> dict[str, Any]:
        from game.theater import ParkingType

        all_parking = ParkingType(fixed_wing=True, fixed_wing_stol=True, rotary_wing=True)
        cptype = CP_TYPE_NAMES[cp.cptype.name]
        d: dict[str, Any] = {
            "id": _id(cp),
            "name": cp.name,
            "fullName": cp.full_name if cp.full_name != cp.name else None,
            "type": cptype,
            "owner": _side(cp.captured),
            "startingOwner": _side(cp.starting_coalition),
            "pos": _pt(cp.position),
            "strength": cp.base.strength,
            "captureRadius": None,
            "capturable": cptype in ("airbase", "fob", "farp"),
            "incomePerTurn": cp.income_per_turn,
            "canDeployGroundUnits": bool(cp.can_deploy_ground_units),
            "hasFactory": bool(cp.has_factory),
            "isFleet": bool(cp.is_fleet) or None,
            "armor": _counts(cp.base.armor),
            "pendingGroundOrders": _counts(cp.ground_unit_orders.units),
            "frontLineCapacity": cp.frontline_unit_count_limit,
            "ammoDepotsAlive": cp.active_ammo_depots_count,
            "ammoDepotsTotal": cp.total_ammo_depots_count,
            "connected": [_id(o) for o in cp.connected_points],
            "routes": {},
            "shippingLanes": {},
            "stances": {
                str(other): stance.name for other, stance in cp.stances.items()
            },
            "objectives": [_id(t) for t in cp.connected_objectives],
            "squadrons": [_id(s) for s in cp.squadrons],
            "parkingTotal": cp.total_aircraft_parking(all_parking),
            "parkingUnclaimed": cp.unclaimed_parking(all_parking),
        }
        for unit_type in list(cp.base.armor) + list(cp.ground_unit_orders.units):
            self.types.add(unit_type)
        if d["capturable"]:
            from game.theater.controlpoint import TRIGGER_RADIUS_CAPTURE

            d["captureRadius"] = TRIGGER_RADIUS_CAPTURE

        try:
            d["heading"] = _r(cp.heading.degrees)
        except Exception:  # some CP classes have no meaningful heading
            pass

        airport = getattr(cp, "airport", None)
        if airport is not None:
            d["dcsAirbaseId"] = airport.id
            d["dcsAirbaseName"] = airport.name
            d["dcsParkingSlots"] = len(airport.parking_slots)
            status = cp.runway_status
            d["runway"] = {
                "damaged": bool(status.damaged),
                "repairTurnsRemaining": status.repair_turns_remaining,
            }
        d["runwayOperational"] = bool(cp.runway_is_operational())

        helipads = (
            [dict(_pth(p), kind="single") for p in cp.helipads]
            + [dict(_pth(p), kind="quad") for p in cp.helipads_quad]
            + [dict(_pth(p), kind="invisible") for p in cp.helipads_invisible]
        )
        if helipads:
            # Pads are statics placed in the .miz (a heliport made by script has no
            # warehouse and no dynamic slots), under these names.
            for i, pad in enumerate(helipads, 1):
                # The name players read in the slot list (owner 2026-11-30: "make the
                # naming of the fob and farp pads more obvious"): "<base> FOB Pad 1".
                pad["rcName"] = pad_name(cp.name, cp.cptype.name, i)
            d["helipads"] = helipads
            if ZELL_IN_MIZ and cptype in ("fob", "farp") and d["owner"] != "neutral":
                launchers = self.zell_launchers(cp, helipads)
                if launchers:
                    d["zellLaunchers"] = launchers
        ground_spawns = (
            [dict(_pth(p[0]), kind="roadbase") for p in cp.ground_spawns_roadbase]
            + [dict(_pth(p[0]), kind="large") for p in cp.ground_spawns_large]
            + [dict(_pth(p[0]), kind="small") for p in cp.ground_spawns]
        )
        if ground_spawns:
            d["groundSpawns"] = ground_spawns

        # Some campaigns author a route from a base to itself; it carries nothing.
        for other in cp.convoy_routes:
            if other is cp:
                self.warnings.append(f"{cp.name}: supply route to itself ignored")
                continue
            d["routes"][_id(other)] = self.route_id("road", cp, other)
        for other in cp.shipping_lanes:
            if other is cp:
                self.warnings.append(f"{cp.name}: shipping lane to itself ignored")
                continue
            d["shippingLanes"][_id(other)] = self.route_id("shipping", cp, other)
        return d

    def route_id(self, kind: str, a: Any, b: Any) -> str:
        key = (kind, frozenset((a, b)))
        if key not in self.route_ids:
            prefix = "R" if kind == "road" else "S"
            self.route_ids[key] = f"{prefix}{len(self.route_ids) + 1:03d}"
        return self.route_ids[key]

    # ---- front lines --------------------------------------------------------

    def front_line(self, fl: Any) -> dict[str, Any]:
        blue_stance = fl.blue_cp.stances.get(fl.red_cp.id)
        red_stance = fl.red_cp.stances.get(fl.blue_cp.id)
        return {
            "id": _id(fl),
            "name": fl.name,
            "blueCp": _id(fl.blue_cp),
            "redCp": _id(fl.red_cp),
            "route": [_pt(p) for p in fl.points],
            "routeLength": _r(fl.route_length),
            "blueProgress": _r(fl._blue_route_progress),
            "pos": _pt(fl.position),
            "blueForwardHeading": _r(fl.blue_forward_heading.degrees),
            "stances": {
                "blue": blue_stance.name if blue_stance else None,
                "red": red_stance.name if red_stance else None,
            },
        }

    # ---- objectives ---------------------------------------------------------

    def unit(self, u: Any) -> dict[str, Any]:
        d: dict[str, Any] = {
            "id": u.id,
            "name": u.name,
            "dcsName": u.unit_name,
            "pos": _pth(u.position),
            "alive": bool(u.alive),
        }
        zone = getattr(u, "zone", None)
        if zone is not None:  # SceneryUnit: a map building identified by a zone
            d["kind"] = "scenery"
            d["zone"] = {
                "name": zone.name,
                "pos": _pt(zone.position),
                "radius": getattr(zone, "radius", None),
            }
            return d
        d["type"] = u.type.id
        # Name of the live DCS object (plan section 15). The .miz writer and the
        # runtime both use it verbatim, so DCS events map back to this unit.
        d["rcName"] = f"RC|U|{u.id}|{u.type.id}"
        if u.is_static:
            d["kind"] = "static"
            self.types.add_static(u.type)
        else:
            d["kind"] = "ship" if u.is_ship else "vehicle"
        unit_type = u.unit_type
        if unit_type is not None:
            d["variant"] = self.types.add(unit_type)
        elif not u.is_static:
            self.warnings.append(f"unit {u.unit_name} ({u.type.id}) has no unit type")
        if u.is_anti_air:
            d["antiAir"] = True
        if u.fixed_pos:
            d["fixedPos"] = True
        if u.fixed_hdg:
            d["fixedHdg"] = True
        return d

    def group(self, g: Any) -> dict[str, Any]:
        role = getattr(g, "iads_role", None)
        return {
            "id": g.id,
            "name": g.name,
            "dcsName": g.group_name,
            "rcName": "RC|G|%d|%s" % (g.id, str(g.name).replace("|", "/")),
            "pos": _pth(g.position),
            "iadsRole": role.value if role is not None else None,
            "threatRange": _r(g.max_threat_range().meters) or None,
            "radarThreatRange": _r(g.max_threat_range(radar_only=True).meters) or None,
            "detectionRange": _r(g.max_detection_range().meters) or None,
            "units": [self.unit(u) for u in g.units],
        }

    def objective(self, tgo: Any) -> dict[str, Any]:
        from game.config import REWARDS

        cls = type(tgo).__name__
        kind = TGO_KINDS.get(cls)
        if kind is None:
            self.warnings.append(f"unknown objective class {cls}")
            kind = cls
        statics_alive = sum(1 for s in tgo.statics if s.alive)
        reward = REWARDS.get(tgo.category)
        d: dict[str, Any] = {
            "id": _id(tgo),
            "name": tgo.name,
            "originalName": tgo.original_name,
            "kind": kind,
            "category": tgo.category,
            "task": tgo.task.name if tgo.task is not None else None,
            "cp": _id(tgo.control_point),
            "owner": _side(tgo.control_point.captured),
            "pos": _pt(tgo.position),
            "heading": _r(tgo.heading.degrees),
            "seaObject": bool(tgo.sea_object) or None,
            "dead": bool(tgo.is_dead) or None,
            "isIads": bool(tgo.is_iads) or None,
            "isControlPoint": bool(tgo.is_control_point) or None,
            "capturable": bool(tgo.capturable),
            "purchasable": bool(tgo.purchasable),
            "value": tgo.value,
            "incomePerStatic": reward,
            "income": reward * statics_alive if reward is not None else None,
            "threatRange": _r(tgo.max_threat_range().meters) or None,
            "detectionRange": _r(tgo.max_detection_range().meters) or None,
            "hasLiveRadarSam": bool(tgo.has_live_radar_sam) or None,
            "groups": [self.group(g) for g in tgo.groups],
        }
        return d

    # ---- IADS ---------------------------------------------------------------

    def iads(self) -> dict[str, Any]:
        network = self.game.theater.iads_network
        nodes = []
        for node in network.nodes:
            group = node.group
            tgo = group.ground_object
            nodes.append(
                {
                    "objective": _id(tgo),
                    "group": group.id,
                    "dcsName": group.group_name,
                    "role": group.iads_role.value,
                    "owner": _side(tgo.control_point.captured),
                    "connections": [
                        {
                            "objective": _id(c.ground_object),
                            "group": c.id,
                            "dcsName": c.group_name,
                            "role": c.iads_role.value,
                        }
                        for c in node.connections.values()
                    ],
                }
            )
        from game.theater.iadsnetwork.iadsrole import IadsRole

        return {
            "advanced": bool(network.advanced_iads),
            "config": {k: list(v) for k, v in network.iads_config.items()},
            "connectionRanges": {
                r.value: _r(r.connection_range.meters)
                for r in IadsRole
                if r.connection_range.meters
            },
            "nodes": nodes,
        }

    # ---- squadrons ----------------------------------------------------------

    def squadron(self, sq: Any, side: str) -> dict[str, Any]:
        destination = getattr(sq, "destination", None)
        bases = sq.operating_bases
        return {
            "id": _id(sq),
            "side": side,
            "name": sq.name,
            "nickname": sq.nickname,
            "role": sq.role,
            "country": sq.country.name,
            "countryId": sq.country.id,
            "aircraft": self.types.add(sq.aircraft),
            "dcsType": sq.aircraft.dcs_unit_type.id,
            "playerCapable": bool(sq.aircraft.flyable),
            "cp": _id(sq.location),
            "destination": _id(destination) if destination is not None else None,
            "operatingBases": {
                "shore": bool(bases.shore),
                "carrier": bool(bases.carrier),
                "lha": bool(bases.lha),
            },
            # Land bases this aircraft can operate from (Retribution's can_operate:
            # runway, helipads, ground spawns). The runtime moves squadrons only to these.
            "canOperateAt": [
                _id(cp) for cp in self.cps
                if bases.shore and cp.cptype.name in ("AIRBASE", "FOB", "FARP")
                and _safe_can_operate(cp, sq.aircraft)
            ],
            "maxSize": sq.max_size,
            "owned": sq.owned_aircraft,
            "initial": sq.initial_aircraft,
            "pendingDeliveries": sq.pending_deliveries,
            "primaryTask": sq.primary_task.name,
            "autoTasks": sorted(t.name for t in sq.auto_assignable_mission_types),
            # AI skill from a faction key (faction_keys.py); None = the runtime's default.
            "skill": faction_keys.skill_for(
                getattr(self.game, "_rc_faction_keys", {}), side, sq.aircraft
            ),
            "livery": sq.livery,
            "liverySet": list(sq.livery_set) or None,
            "pilots": {
                "limit": sq.pilot_limit,
                "active": len(sq.active_pilots),
                "roster": [p.name for p in sq.active_pilots],
            },
        }

    # ---- factions -----------------------------------------------------------

    def faction(self, coalition: Any) -> dict[str, Any]:
        f = coalition.faction
        t = self.types
        preset_groups = []
        for fg in coalition.armed_forces.forces:
            preset_groups.append(
                {
                    "name": fg.name,
                    "tasks": [task.name for task in fg.tasks],
                    "units": t.add_all(fg.units),
                    "statics": sorted(t.add_static(s) for s in fg.statics),
                    "layouts": sorted(layout.name for layout in fg.layouts),
                }
            )
        return {
            "name": f.name,
            "country": f.country.name,
            "countryId": f.country.id,
            "doctrine": plain(f.doctrine),
            "aircraft": t.add_all(f.aircraft),
            "awacs": t.add_all(f.awacs),
            "tankers": t.add_all(f.tankers),
            "frontlineUnits": t.add_all(f.frontline_units),
            "artilleryUnits": t.add_all(f.artillery_units),
            "infantryUnits": t.add_all(f.infantry_units),
            "logisticsUnits": t.add_all(f.logistics_units),
            "airDefenseUnits": t.add_all(f.air_defense_units),
            "navalUnits": t.add_all(f.naval_units),
            "missiles": t.add_all(f.missiles),
            "carriers": {
                t.add(ship): sorted(names) for ship, names in f.carriers.items()
            },
            "cargoShip": t.add(f.cargo_ship),
            "hasJtac": bool(f.has_jtac),
            "jtacUnit": t.add(f.jtac_unit),
            "buildingSet": sorted(f.building_set),
            "forceGroups": preset_groups,
        }

    # ---- economy ------------------------------------------------------------

    def economy(self) -> dict[str, Any]:
        from game.config import REWARDS, RUNWAY_REPAIR_COST
        from game.income import Income
        from game.theater import Player

        game = self.game
        source = getattr(game, "_rc_source", {}) or {}

        def income(player: Any) -> dict[str, Any]:
            inc = Income(game, player)
            return {
                "total": inc.total,
                "fromBases": inc.from_bases,
                "fromBuildings": inc.total_buildings,
                "multiplier": inc.multiplier,
            }

        return {
            "budget": {"blue": game.blue.budget, "red": game.red.budget},
            "startBudget": source.get("start_budget"),
            "incomeMultiplier": {
                "blue": game.settings.player_income_multiplier,
                "red": game.settings.enemy_income_multiplier,
            },
            # What Retribution itself computes right now. The Lua port must reproduce
            # these numbers from controlPoints and objectives.
            "incomeCheck": {
                "blue": income(Player.BLUE),
                "red": income(Player.RED),
            },
            "rewards": dict(REWARDS),
            "runwayRepairCost": RUNWAY_REPAIR_COST,
        }

    # ---- network ------------------------------------------------------------

    def network(self) -> dict[str, Any]:
        routes: dict[str, Any] = {}
        for (kind, pair), route_id in self.route_ids.items():
            a, b = sorted(pair, key=lambda cp: self.cp_index[cp])
            points = a.convoy_routes[b] if kind == "road" else a.shipping_lanes[b]
            routes[route_id] = {
                "kind": kind,
                "from": _id(a),
                "to": _id(b),
                "points": [_pt(p) for p in points],
            }

        def links(coalition: Any) -> list[dict[str, Any]]:
            seen: set[frozenset[Any]] = set()
            out = []
            for a, destinations in coalition.transit_network.nodes.items():
                for b, link_type in destinations.items():
                    pair = frozenset((a, b))
                    if pair in seen:
                        continue
                    seen.add(pair)
                    first, second = sorted(pair, key=lambda cp: self.cp_index[cp])
                    out.append(
                        {
                            "a": _id(first),
                            "b": _id(second),
                            "type": link_type.name.lower(),
                        }
                    )
            out.sort(
                key=lambda l: (l["type"], l["a"], l["b"])  # noqa: E741
            )
            return out

        def transfers(coalition: Any) -> list[dict[str, Any]]:
            out = []
            for t in coalition.transfers.pending_transfers:
                transport = t.transport
                out.append(
                    {
                        "origin": _id(t.origin),
                        "destination": _id(t.destination),
                        "position": _id(t.position),
                        "units": _counts(t.units),
                        "transport": type(transport).__name__.lower()
                        if transport is not None
                        else None,
                        "nextStop": _id(transport.destination)
                        if transport is not None
                        else None,
                    }
                )
                for unit_type in t.units:
                    self.types.add(unit_type)
            return out

        game = self.game
        return {
            "routes": dict(sorted(routes.items())),
            "transitLinks": {"blue": links(game.blue), "red": links(game.red)},
            "transfers": {"blue": transfers(game.blue), "red": transfers(game.red)},
            # Road/rail paths between logistics nodes need land.findPathOnRoads and are
            # computed by the runtime on first start (plan 10.1).
            "roadPathsPrecomputed": False,
        }

    # ---- rules --------------------------------------------------------------

    def rules(self) -> dict[str, Any]:
        """Constants read live from the Retribution modules, so the Lua port does not
        hard-code numbers that may drift between Retribution versions."""
        from game import game as game_module
        from game.data import radar_db
        from game.ground_forces import ai_ground_planner as agp
        from game.missiongenerator import flotgenerator as flot
        from game.sim import missionresultsprocessor as mrp
        from game.theater import base, controlpoint, frontline

        def type_ids(types: Iterable[Any]) -> list[str]:
            return sorted(t.id for t in types)

        return {
            "captureRadius": controlpoint.TRIGGER_RADIUS_CAPTURE,
            "freeFrontlineUnitSupply": controlpoint.FREE_FRONTLINE_UNIT_SUPPLY,
            "ammoDepotFrontlineUnitContribution": controlpoint.AMMO_DEPOT_FRONTLINE_UNIT_CONTRIBUTION,
            "frontlineMinCpDistance": frontline.FRONTLINE_MIN_CP_DISTANCE,
            "baseMinStrength": base.BASE_MIN_STRENGTH,
            "baseMaxStrength": base.BASE_MAX_STRENGTH,
            "baseStrengthRecovery": game_module.PLAYER_BASE_STRENGTH_RECOVERY,
            "battleInfluence": {
                "minor": mrp.MINOR_DEFEAT_INFLUENCE,
                "normal": mrp.DEFEAT_INFLUENCE,
                "strong": mrp.STRONG_DEFEAT_INFLUENCE,
            },
            "distanceFromFrontline": {
                role.name: list(dist) for role, dist in agp.DISTANCE_FROM_FRONTLINE.items()
            },
            "groupSizesByStance": {
                stance.name: list(sizes)
                for stance, sizes in agp.GROUP_SIZES_BY_COMBAT_STANCE.items()
            },
            "flot": {
                "retreatDistance": flot.RETREAT_DISTANCE,
                "breakthroughOffensiveDistance": flot.BREAKTHROUGH_OFFENSIVE_DISTANCE,
                "aggressiveMoveDistance": flot.AGGRESIVE_MOVE_DISTANCE,
                "fightDistance": flot.FIGHT_DISTANCE,
                "randomOffsetAttack": flot.RANDOM_OFFSET_ATTACK,
                "infantryGroupSize": flot.INFANTRY_GROUP_SIZE,
            },
            "airDefense": {
                "telars": type_ids(radar_db.TELARS),
                "trackRadars": type_ids(radar_db.TRACK_RADARS),
                "launcherTrackerPairs": {
                    launcher.id: type_ids(trackers)
                    for launcher, trackers in sorted(
                        radar_db.LAUNCHER_TRACKER_PAIRS.items(), key=lambda kv: kv[0].id
                    )
                },
                "unitsWithRadar": type_ids(radar_db.UNITS_WITH_RADAR),
            },
        }

    # ---- everything ---------------------------------------------------------

    def build(self) -> dict[str, Any]:
        game = self.game
        control_points = [self.control_point(cp) for cp in self.cps]
        objectives = [
            self.objective(tgo) for cp in self.cps for tgo in cp.connected_objectives
        ]
        squadrons = [
            self.squadron(sq, side)
            for side, coalition in (("blue", game.blue), ("red", game.red))
            for sq in coalition.air_wing.iter_squadrons()
        ]
        factions = {"blue": self.faction(game.blue), "red": self.faction(game.red)}
        data = {
            "meta": self.meta(),
            "controlPoints": control_points,
            "frontLines": [self.front_line(fl) for fl in game.theater.conflicts()],
            "objectives": objectives,
            "iads": self.iads(),
            "squadrons": squadrons,
            "factions": factions,
            "economy": self.economy(),
            "network": self.network(),
            "rules": self.rules(),
        }
        data["unitTypes"] = self.types.to_data()  # last: filled by everything above
        if self.types.date is not None:
            changed = self.types.degraded
            log.info(
                "Loadouts restricted to %s (restrict_weapons_by_date): %d aircraft types changed%s",
                self.types.date.isoformat(), len(changed),
                (": " + "; ".join(f"{t} ({', '.join(tasks)})" for t, tasks in sorted(changed.items()))) if changed else "",
            )
        unique_unit_ids(data)
        self.warnings.extend(sorted(set(payload_overrides.MISSING)))
        add_dressing(data, self.warnings)
        return data


def unique_unit_ids(data: dict[str, Any]) -> int:
    """Gives map buildings (scenery units) a fresh id where theirs is also an object's.

    Retribution numbers map-building targets apart from the other units, so a few share
    an id with a vehicle or static (Falcon: 3 of 1179). The runtime keys units by id
    (RC.state.unitById, the save's dead list): with a clash, one of the two deaths was
    lost at a restart (stub: a destroyed command centre came back). Scenery units have
    no DCS name built from the id, so only theirs change; the others keep `RC|U|<id>|`.
    Returns how many were renumbered.
    """
    units = [
        u for o in data["objectives"] for g in o["groups"] for u in g["units"]
    ]
    used = {u["id"] for u in units if u.get("kind") != "scenery"}
    next_id = max((u["id"] for u in units), default=0) + 1
    changed = 0
    for u in units:
        if u.get("kind") != "scenery":
            continue
        if u["id"] in used:
            u["id"] = next_id
            next_id += 1
            changed += 1
        used.add(u["id"])
    return changed


def dressing_country(side_countries: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """The neutral country site dressing spawns under (miz.py puts every country the
    two sides do not use into the neutrals coalition)."""
    from dcs.countries import country_dict

    used = {c["id"] for c in side_countries.values()}
    for preferred in (82, 22):  # United Nations Peacekeepers, Switzerland
        if preferred not in used and preferred in country_dict:
            return {"id": preferred, "name": country_dict[preferred].name}
    for country_id, cls in sorted(country_dict.items()):
        if country_id not in used:
            return {"id": country_id, "name": cls.name}
    raise RuntimeError("no neutral country left for site dressing")


def add_dressing(data: dict[str, Any], warnings: list[str]) -> None:
    """Site dressing (converter/layouts.py): templates, the types they use, the
    footprints of Retribution's own statics, and the neutral country."""
    from . import layouts

    templates, types, problems = layouts.export()
    warnings.extend(problems)
    data["layouts"] = templates
    static = data["unitTypes"].setdefault("static", {})
    for name, info in types.items():
        static.setdefault(name, info)
    for name, extra in layouts.target_sizes().items():
        if name in static:
            for key, value in extra.items():
                static[name].setdefault(key, value)
    data["meta"]["dressCountry"] = dressing_country(data["meta"]["sideCountry"])


def build_data(game: "Game") -> tuple[dict[str, Any], list[str]]:
    exporter = Exporter(game)
    data = exporter.build()
    from . import ingame

    # FOBs on DCS's own heliports, with the map's own buildings (before the names: an
    # airwing's warehouse hangs on the pads).
    data["meta"]["ingameBases"] = ingame.apply(
        data, game.theater.terrain, getattr(game, "_rc_ingame_bases", None) or {}, ZELL_IN_MIZ, exporter.warnings)
    add_air_names(data)
    add_ctld(data)
    # Retribution fills a "start full" squadron only up to its base's free parking, so
    # at a crowded field the last squadrons start with nothing (Mozdok: A-50, IL-78, IL-76).
    names = {cp["id"]: cp["name"] for cp in data["controlPoints"]}
    empty = [
        f"{sq['aircraft']} ({sq['side']}, {names.get(sq['cp'], '?')})"
        for sq in data["squadrons"] if sq["owned"] == 0 and sq["pendingDeliveries"] == 0
    ]
    if empty:
        exporter.warnings.append(
            "squadrons with no aircraft at the start (base parking full, or Retribution "
            "bought none): " + ", ".join(empty)
        )
    return data, exporter.warnings


def mantis_sam_keys() -> list[tuple[str, str]]:
    """(key, radar type substring) pairs of MANTIS.SamData in the project's Moose_.lua."""
    import re

    path = Path(__file__).resolve().parent.parent / "Moose_.lua"
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    start = text.find("MANTIS.SamData={")
    if start < 0:
        return []
    end = text.find("\n}", start)
    block = text[start:end if end > 0 else start + 20000]
    return re.findall(r'\["([^"]+)"\]=\{[^}]*Radar="([^"]+)"', block)


def mantis_key_for(unit_types: list[str], keys: list[tuple[str, str]]) -> Optional[str]:
    """The MANTIS SAM key for a group, by the longest radar-name match in its units."""
    best, best_len = None, 0
    for unit_type in unit_types:
        lowered = unit_type.lower()
        if lowered.startswith("nasams"):  # MANTIS's own radar string for NASAMS is "NSAMS"
            return "NASAMS"
        for key, radar in keys:
            if radar.lower() in lowered and len(radar) > best_len:
                best, best_len = key, len(radar)
    return best


def add_ctld(data: dict[str, Any]) -> None:
    """Player logistics (MOOSE CTLD): what can be carried, per side.

    The list and the template compositions come from Foothold's CTLD set-up
    (converter/data/ctld_catalog.json, built by tools/extract_foothold_ctld.py),
    without its cost, rank and stock. Entries whose units DCS itself does not have
    (mod units) are left out. The .miz writer creates one late-activated group per
    template; rc_ctld registers the cargo with MOOSE.
    """
    from dcs.vehicles import vehicle_map

    path = Path(__file__).parent / "data" / "ctld_catalog.json"
    if not path.is_file():
        data["ctld"] = {"blue": [], "red": [], "templates": {}}
        return
    catalog = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, Any] = {"blue": [], "red": [], "templates": {}}
    for side in ("blue", "red"):
        for item in catalog.get(side, []):
            names = item["templates"]
            if not all(
                all(t in vehicle_map for t in catalog["templates"].get(n, ["?"]))
                for n in names
            ):
                continue
            for n in names:
                out["templates"][n] = {"side": side, "units": catalog["templates"][n]}
            out[side].append(
                {
                    "name": item["name"],
                    "templates": names,
                    "troops": item["type"] in ("TROOPS", "ENGINEERS"),
                    "type": item["type"],
                    "number": item["number"],
                    "mass": item["mass"],
                    "subCategory": item.get("subCategory"),
                    "noMove": item["method"] == "AddCratesCargoNoMove",
                }
            )
    # Player-built FARPs (owner 2026-12-26: ZELL launchers at "the ctld farps").
    # Foothold's FARP crates are its own logic and were left out of the catalog; ours
    # build a fuel and an ammo truck, and rc_ctld (ctld.farp) puts helicopter pads and
    # the F-104 / F-100D ZELL launchers (rc_dress, dress.zell) up behind them.
    for side, units in CTLD_FARP_KITS.items():
        if not all(t in vehicle_map for t in units):
            continue
        template = f"CTLD_FARP_Kit_{side.capitalize()}"
        out["templates"][template] = {"side": side, "units": list(units)}
        out[side].append(
            {
                "name": CTLD_FARP_NAME,
                "templates": [template],
                "troops": False,
                "type": "FOB",
                "number": CTLD_FARP_CRATES,
                "mass": CTLD_FARP_MASS_KG,
                "subCategory": "FARP",
                "noMove": True,
                "farp": True,
            }
        )
    data["ctld"] = out


#: The F-104 / F-100D ZELL launchers beside FOB pads in the .miz (--no-zell: off).
ZELL_IN_MIZ = True

#: The CTLD FARP kit (add_ctld): its trucks per side, crates and mass per crate.
CTLD_FARP_NAME = "FARP kit (pads + ZELL launchers)"
CTLD_FARP_KITS = {"blue": ("M978 HEMTT Tanker", "M 818"), "red": ("ATZ-10", "Ural-375")}
CTLD_FARP_CRATES = 2
CTLD_FARP_MASS_KG = 1000


def add_air_names(data: dict[str, Any]) -> None:
    """Names for the MOOSE air war (plan 8.3), shared by the .miz writer and rc_air.

    * `controlPoints[i].mooseWarehouse`: the object an AIRWING is built on. A small
      static for airbases, the flight-deck ship for carriers and LHAs.
    * `squadrons[i].mooseName`, `.templates[task]`: late-activated template group per
      task the squadron can fly and has a Retribution payload for.
    """
    # MANTIS finds air defences by group-name prefix (and coalition), and reads the
    # SAM type from a key in the group name ("SA-11", "Hawk", ...) before it tries the
    # unit types. So: RC|SAM|<id>|<MANTIS key> for groups MANTIS knows, RC|EWR|... for
    # early-warning radars, RC|AAA|... for gun groups (left out of MANTIS on purpose).
    mantis = mantis_sam_keys()
    data["meta"]["mantisSamTypes"] = {}
    for objective in data["objectives"]:
        for group in objective["groups"]:
            if objective["kind"] == "ewr":
                group["rcName"] = group["rcName"].replace("RC|G|", "RC|EWR|", 1)
            elif objective["kind"] == "sam":
                key = mantis_key_for([u.get("type", "") for u in group["units"]], mantis)
                if key:
                    group["rcName"] = f"RC|SAM|{group['id']}|{key}"
                    group["mantisType"] = key
                    counts = data["meta"]["mantisSamTypes"]
                    counts[key] = counts.get(key, 0) + 1
                else:
                    group["rcName"] = group["rcName"].replace("RC|G|", "RC|AAA|", 1)
    ships: dict[str, str] = {}
    for objective in data["objectives"]:
        if objective.get("isControlPoint") and objective["cp"] not in ships:
            for group in objective["groups"]:
                for unit in group["units"]:
                    if unit["alive"] and unit["kind"] == "ship":
                        ships.setdefault(objective["cp"], unit["rcName"])
    for i, cp in enumerate(data["controlPoints"], 1):
        if cp["owner"] == "neutral":
            continue
        if cp["type"] == "airbase" and cp.get("dcsAirbaseName"):
            cp["mooseWarehouse"] = f"RC|WH|{i}"
        elif cp["type"] == "fob" and cp.get("helipads"):
            # Helicopter squadrons are based at FOBs in many campaigns (Golan Heights).
            cp["mooseWarehouse"] = f"RC|WH|{i}"
        elif cp["type"] in ("carrier", "lha") and cp["id"] in ships:
            cp["mooseWarehouse"] = ships[cp["id"]]
    aircraft = data["unitTypes"]["aircraft"]
    for i, sq in enumerate(data["squadrons"], 1):
        payloads = aircraft[sq["aircraft"]].get("payloads") or {}
        tasks = [sq["primaryTask"]] + [t for t in sq["autoTasks"] if t != sq["primaryTask"]]
        sq["mooseName"] = f"RCSQ{i:03d}"
        templates = {t: f"RC|TPL|{i}|{t}" for t in tasks if t in payloads}
        if sq["primaryTask"] not in templates:  # always one airframe template
            templates[sq["primaryTask"]] = f"RC|TPL|{i}|{sq['primaryTask']}"
        sq["templates"] = templates


def pad_name(base: str, cptype: str, i: int) -> str:
    """A helipad's name as players read it in the slot list: "Gori FOB Pad 1",
    "CEYHAN FOB Pad 1" (not "CEYHAN FOB  FOB Pad 1"), "Kutaisi Helipad 2"."""
    base = " ".join(str(base).split())
    word = {"FOB": "FOB", "FARP": "FARP"}.get(cptype)
    if word is None:
        return f"{base} Helipad {i}"
    if word.lower() in base.lower().split():
        return f"{base} Pad {i}"
    return f"{base} {word} Pad {i}"


def summarize(data: dict[str, Any]) -> dict[str, Any]:
    """Counts used for the log line and for checking the Lua file after loading it."""
    units = sum(len(g["units"]) for o in data["objectives"] for g in o["groups"])
    by_owner: dict[str, int] = {}
    for cp in data["controlPoints"]:
        by_owner[cp["owner"]] = by_owner.get(cp["owner"], 0) + 1
    by_kind: dict[str, int] = {}
    for o in data["objectives"]:
        by_kind[o["kind"]] = by_kind.get(o["kind"], 0) + 1
    squadrons = {"blue": 0, "red": 0}
    aircraft = {"blue": 0, "red": 0}
    for s in data["squadrons"]:
        squadrons[s["side"]] += 1
        aircraft[s["side"]] += s["owned"]
    return {
        "controlPoints": len(data["controlPoints"]),
        "controlPointsByOwner": dict(sorted(by_owner.items())),
        "frontLines": len(data["frontLines"]),
        "objectives": len(data["objectives"]),
        "objectivesByKind": dict(sorted(by_kind.items())),
        "objectiveUnits": units,
        "iadsNodes": len(data["iads"]["nodes"]),
        "squadrons": squadrons,
        "aircraft": aircraft,
        "routes": len(data["network"]["routes"]),
        "unitTypes": {k: len(v) for k, v in data["unitTypes"].items()},
        "pendingGroundOrders": sum(
            sum(cp["pendingGroundOrders"].values()) for cp in data["controlPoints"]
        ),
    }


def write_data(
    data: dict[str, Any], out_dir: Path, write_json: bool = False
) -> tuple[Path, int]:
    """Writes RetroCampaign_Data.lua (and optionally a .json twin for Python tests)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    meta = data["meta"]
    header = (
        f"RetroCampaign data file, format {meta['dataFormat']}. Generated by ret2dcs "
        f"{meta['converterVersion']} from Retribution {meta['retributionVersion']}.\n"
        f"Campaign: {meta['campaign']} | blue: {meta['factions']['blue']} | "
        f"red: {meta['factions']['red']} | start {meta['startDate']}\n"
        "Plain data only. Do not edit by hand: re-run the converter."
    )
    text, constants = luaser.dumps(LUA_GLOBAL, data, header)
    if constants > luaser.LUA51_MAX_CONSTANTS:
        raise RuntimeError(
            f"The data has {constants} distinct constants; Lua 5.1 allows "
            f"{luaser.LUA51_MAX_CONSTANTS} per chunk. The file must be split."
        )
    if constants > luaser.LUA51_MAX_CONSTANTS * 0.8:
        log.warning("Data file uses %d of %d Lua constants", constants, luaser.LUA51_MAX_CONSTANTS)
    path = out_dir / DATA_FILE_NAME
    path.write_text(text, encoding="utf-8", newline="\n")
    if write_json:
        (out_dir / "RetroCampaign_Data.json").write_text(
            json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8"
        )
    return path, constants


def verify_lua(path: Path, expected: dict[str, Any]) -> dict[str, Any]:
    """Loads the written file in a real Lua 5.1 VM (lupa) and recounts it.

    Raises if the file does not compile or the counts differ from the Python data.
    """
    import lupa.lua51 as lua51

    lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    version = lua.eval("_VERSION")
    if version != "Lua 5.1":
        raise RuntimeError(f"expected a Lua 5.1 VM, got {version}")
    chunk = Path(path).read_bytes()
    run = lua.eval(
        "function(src, name) local f, err = loadstring(src, name) "
        "if not f then return err end f() return nil end"
    )
    err = run(chunk, "=" + Path(path).name)
    if err is not None:
        raise RuntimeError(f"{path} does not compile in Lua 5.1: {err}")
    counted = lua.eval(
        f"""
        (function()
            local d = {LUA_GLOBAL}
            local units, orders = 0, 0
            for _, o in ipairs(d.objectives) do
                for _, g in ipairs(o.groups) do units = units + #g.units end
            end
            for _, cp in ipairs(d.controlPoints) do
                for _, n in pairs(cp.pendingGroundOrders) do orders = orders + n end
            end
            return #d.controlPoints, #d.frontLines, #d.objectives, units,
                   #d.squadrons, #d.iads.nodes, orders, d.meta.dataFormat
        end)()
        """
    )
    got = dict(
        zip(
            (
                "controlPoints",
                "frontLines",
                "objectives",
                "objectiveUnits",
                "squadrons",
                "iadsNodes",
                "pendingGroundOrders",
                "dataFormat",
            ),
            counted,
        )
    )
    want = {
        "controlPoints": expected["controlPoints"],
        "frontLines": expected["frontLines"],
        "objectives": expected["objectives"],
        "objectiveUnits": expected["objectiveUnits"],
        "squadrons": sum(expected["squadrons"].values()),
        "iadsNodes": expected["iadsNodes"],
        "pendingGroundOrders": expected["pendingGroundOrders"],
        "dataFormat": DATA_FORMAT_VERSION,
    }
    if got != want:
        raise RuntimeError(f"Lua data does not match the export: {got} != {want}")
    return got
