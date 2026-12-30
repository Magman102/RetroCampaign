"""Writes the server .miz (plan.md section 5.4).

The mission holds only what a script cannot create at run time:

* coalitions and countries, start time and weather, forced options ("Fog of war");
* airbase ownership and warehouses with dynamic slots: limited fuel; aircraft
  unlimited by default (any installed type, mods included), or limited;
* carrier and LHA groups, and FOB helipads (a ship or heliport made by script has no
  mission warehouse, so no dynamic slots);
* one MISSION START trigger that loads Moose_.lua, RetroCampaign_Data.lua and
  RetroCampaign.lua, in that order.

Everything else (SAM sites, armour, buildings, ordinary ships) is spawned by the
runtime from the data file, so the save file stays the single source of truth.

Not tested in DCS. `verify_miz` only proves the file is a well-formed mission whose
Lua tables load in a Lua 5.1 VM and contain what this module meant to write.
"""

from __future__ import annotations

import json
import logging
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from game import Game

log = logging.getLogger("ret2dcs")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MOOSE = PROJECT_ROOT / "Moose_.lua"
DEFAULT_RUNTIME = PROJECT_ROOT / "runtime" / "build" / "RetroCampaign.lua"
WSTYPE_FILE = Path(__file__).resolve().parent / "data" / "aircraft_wstype.json"

#: Objective kinds that are placed in the .miz instead of being spawned by script.
PREPLACED_KINDS = ("carrier", "lha")

#: User flag the runtime sets to end the mission (rc_config restart.flag).
END_FLAG = 7701
END_TEXT = "RetroCampaign: scheduled reset"

#: The owner's settings mission (saved in the Mission Editor): its mission options
#: (forcedOptions), Combined Arms seats (groundControl) and player options are used
#: for every conversion. Its weather, date and time are not: those stay the campaign's.
DEFAULT_SETTINGS_MIZ = PROJECT_ROOT / "syria.miz"

#: Modern F-15E SDB mod (Saved Games/DCS/Mods/tech/ModernF15E_SDB): its GBU-39 racks are
#: enabled in a mission that holds one static of this type (the owner's example
#: RetroCampaign_..._mountainSDB.miz: hidden, blue country, category Fortifications).
SDB_ENABLER_TYPE = "ModernF15E_SDB"
SDB_ENABLER_NAME = "Static ModernF15E_SDB-1"
SDB_ENABLER_BEHIND_M = 3000  # behind blue's rearmost base, away from every objective

#: Splash Damage 3.4.7 (Stevey666, MIT; converter/data/splash/SOURCE.txt), unchanged:
#: "standard", or "ground" (the same script with track_groundunitordnance on, so shells
#: from artillery and tanks get the larger explosions and cook-offs too).
SPLASH_DIR = Path(__file__).resolve().parent / "data" / "splash"
SPLASH_SCRIPTS = {
    "standard": SPLASH_DIR / "Splash_Damage_3.4.7_Standard.lua",
    "ground": SPLASH_DIR / "Splash_Damage_3.4.7_Standard_With_Ground_Ordnance.lua",
}

#: Briefing picture for every coalition (owner's choice).
DEFAULT_BRIEFING_IMAGE = Path(__file__).resolve().parent / "data" / "Screen_241130_180603.jpg"

#: Owner: all winds halved (direction kept), no ground turbulence.
WIND_SCALE = 0.5
GROUND_TURBULENCE = 0

# Starting stocks until the logistics phase (5b) owns them. Tonnes.
JET_FUEL_BASE_T = 500
JET_FUEL_PER_AIRCRAFT_T = 50
OTHER_FUEL_T = 100



def shape_pad_unit(d: dict, lead: bool) -> dict:
    """A heliport unit as the Mission Editor writes one in a pad group (the owner's
    farpfobexample.miz with dynamic spawn and unlimited stock on, 2026-11-30): tasks =
    {}, the frequency as text ("127.5"), no canCargo, and NO dynamicSpawn /
    allowHotStart on any pad. The editor keeps those (with dynamicCargo and the
    unlimited flags) in the warehouses entry of the group's first pad, the FARP, which
    _unit_warehouse writes; the other pads have no warehouse. `lead` is that first pad."""
    d.setdefault("tasks", {})
    if "heliport_frequency" in d and not isinstance(d["heliport_frequency"], str):
        d["heliport_frequency"] = "%.1f" % float(d["heliport_frequency"])
    d.pop("canCargo", None)
    d.pop("dynamicSpawn", None)
    d.pop("allowHotStart", None)
    return d


def pad_group_name(first_pad: str, taken: set) -> str:
    """A pad group's own name, never one of its pads' ("FOB Karlshorst Pads" for the
    pads "FOB Karlshorst Pad 1".."6"), as the Mission Editor names groups apart from
    their units."""
    base = first_pad.rsplit(" Pad ", 1)[0] if " Pad " in first_pad else first_pad
    name, n = f"{base} Pads", 2
    while name in taken:
        name, n = f"{base} Pads {n}", n + 1
    taken.add(name)
    return name

#: Unit ids start above every airfield and heliport id of the maps (Syria's go past 200). DCS uses a
#: pad's unit id as its airbase id, and MOOSE finds airbases by id: a pad with an airfield's id gets
#: that airfield's aircraft.
FIRST_UNIT_ID = 10001


class MizWriter:
    def __init__(
        self,
        game: "Game",
        data: dict[str, Any],
        moose: Path = DEFAULT_MOOSE,
        runtime: Path = DEFAULT_RUNTIME,
        munitions: str = "unlimited",
        aircraft: str = "unlimited",
        settings_miz: Optional[Path] = DEFAULT_SETTINGS_MIZ,
        weather: str = "campaign",
        briefing_image: Optional[Path] = DEFAULT_BRIEFING_IMAGE,
        sdb: bool = False,
        splash: str = "off",
        ace: Optional[dict[str, Any]] = None,
        ace_script: Optional[Path] = None,
    ) -> None:
        from dcs.mission import Mission

        from . import weather as wx

        if munitions not in ("unlimited", "limited"):
            raise ValueError("munitions must be 'unlimited' or 'limited'")
        if aircraft not in ("unlimited", "limited"):
            raise ValueError("aircraft must be 'unlimited' or 'limited'")
        self.aircraft = aircraft
        self.weather = wx.resolve(weather)
        self.briefing_image = Path(briefing_image) if briefing_image else None
        self.briefing: dict[str, str] = {}
        self.sdb = sdb
        if splash not in ("off", *SPLASH_SCRIPTS):
            raise ValueError(f"splash must be off, {', '.join(SPLASH_SCRIPTS)}")
        self.splash = splash
        # Ace Combat style (converter/acecombat.py): unlimited player weapons, the
        # counter script after the runtime, the story briefing.
        self.ace = ace
        self.ace_script = Path(ace_script) if ace_script else None
        self.game = game
        self.data = data
        self.moose = Path(moose)
        self.runtime = Path(runtime)
        self.munitions = munitions
        self.warnings: list[str] = []
        self.settings_miz = Path(settings_miz) if settings_miz else None
        self.settings_source: Optional[str] = None
        self._settings: Optional[dict[str, Any]] = None
        self.m = Mission(game.theater.terrain)
        self.m.current_unit_id = FIRST_UNIT_ID - 1
        self.wstypes: dict[str, dict[str, list[int]]] = json.loads(
            WSTYPE_FILE.read_text(encoding="utf-8")
        )
        self.countries: dict[str, Any] = {}
        self.limited_airbases: list[str] = []
        self.unit_names: dict[int, str] = {}
        self.group_names: dict[int, str] = {}
        for objective in data["objectives"]:
            for group in objective["groups"]:
                self.group_names[group["id"]] = group["rcName"]
                for unit in group["units"]:
                    if "rcName" in unit:
                        self.unit_names[unit["id"]] = unit["rcName"]

    # ---- coalitions ---------------------------------------------------------

    def setup_coalitions(self) -> None:
        from dcs.coalition import Coalition
        from dcs.countries import country_dict
        game, m = self.game, self.m
        m.coalition["blue"] = Coalition("blue", bullseye=game.blue.bullseye.to_pydcs())
        m.coalition["red"] = Coalition("red", bullseye=game.red.bullseye.to_pydcs())
        m.coalition["neutrals"] = Coalition(
            "neutrals", bullseye={"x": 0, "y": 0}
        )
        used = set()
        for side in ("blue", "red"):
            country_id = self.data["meta"]["sideCountry"][side]["id"]
            country = country_dict[country_id]()
            m.coalition[side].add_country(country)
            self.countries[side] = country
            used.add(country_id)
        for country_id, cls in country_dict.items():
            if country_id not in used:
                m.coalition["neutrals"].add_country(cls())

    # ---- environment and options -------------------------------------------

    def setup_environment(self) -> None:
        from game.missiongenerator.environmentgenerator import EnvironmentGenerator

        start = self.game.conditions.start_time
        self.m.start_time = start
        try:
            EnvironmentGenerator(self.m, self.game.conditions, start, False).generate()
        except Exception as exc:  # weather is not worth failing the conversion for
            self.warnings.append(f"weather not written ({type(exc).__name__}: {exc})")
        if self.weather != "campaign":
            # A 414th preset (converter/weather.py): its weather and time of day as the
            # owner made them; the campaign's date stays.
            from . import weather as wx

            wx.apply_preset(self.m, self.weather)
            return
        # Owner: the campaign's weather, date and time stay; every wind layer is halved
        # (direction kept) and there is no ground turbulence.
        weather = self.m.weather
        for wind in (weather.wind_at_ground, weather.wind_at_2000, weather.wind_at_8000):
            wind.speed = round(float(wind.speed) * WIND_SCALE, 2)
        weather.turbulence_at_ground = GROUND_TURBULENCE

    def settings(self) -> dict[str, Any]:
        """The settings mission's `mission` and `options` tables ({} when there is none)."""
        if self._settings is not None:
            return self._settings
        self._settings = {}
        path = self.settings_miz
        if not path:
            return self._settings
        if not path.is_file():
            self.warnings.append(f"settings mission {path} not found; Retribution's settings used")
            return self._settings
        try:
            import zipfile

            import dcs.lua

            with zipfile.ZipFile(path) as z:
                mission = dcs.lua.loads(z.read("mission").decode("utf-8"))["mission"]
                options = None
                if "options" in z.namelist():
                    options = dcs.lua.loads(z.read("options").decode("utf-8"))["options"]
            self._settings = {"mission": mission, "options": options}
            self.settings_source = path.name
        except Exception as exc:
            self.warnings.append(f"settings mission {path} not read ({type(exc).__name__}: {exc})")
        return self._settings

    def setup_options(self) -> None:
        """The full options table, as Retribution writes it (missiongenerator.py:78).

        pydcs alone writes a stub; DCS's menus crashed when leaving such a mission
        (found by comparing with a copy the owner re-saved in the Mission Editor).
        """
        import dcs.lua

        from .generate import retribution_root

        # The Mission Editor writes the user's own options into a mission; do the same
        # when they can be found, else use Retribution's default set.
        template = self.settings().get("options")
        if template:
            try:
                self.m.options.load_from_dict(template)
                if template.get("playerName"):  # (pydcs keeps its own "PyDCS" otherwise)
                    self.m.options.playerName = template["playerName"]
                self.options_source = f"{self.settings_source} (settings mission)"
                return
            except Exception as exc:
                self.warnings.append(f"options of the settings mission not used ({type(exc).__name__})")
        candidates = []
        try:
            from dcs import installation

            saved_games = installation.get_dcs_saved_games_directory()
            if saved_games:
                candidates.append(Path(saved_games) / "Config" / "options.lua")
        except Exception:  # no DCS on this machine
            pass
        candidates.append(retribution_root() / "resources" / "default_options.lua")
        for path in candidates:
            try:
                options = dcs.lua.loads(path.read_text(encoding="utf-8"))["options"]
                self.m.options.load_from_dict(options)
                self.options_source = path.name if path.name != "options.lua" else "DCS user options"
                return
            except Exception as exc:
                self.warnings.append(f"options not read from {path} ({type(exc).__name__})")

    def setup_end_trigger(self) -> None:
        """Mission ends when the script raises flag END_FLAG (the 6-hour reset)."""
        from dcs.action import EndMission
        from dcs.condition import FlagIsTrue
        from dcs.triggers import TriggerOnce

        trigger = TriggerOnce(comment="RetroCampaign: end mission for the scheduled reset")
        trigger.add_condition(FlagIsTrue(END_FLAG))
        # A numbered dictionary key, as the Mission Editor makes them (DictKey_...). A
        # bare String("text") used the text itself as the key, which the editor does
        # not make and has to resolve when it reloads the mission after a flight.
        trigger.add_action(EndMission(text=self.m.string(END_TEXT)))
        self.m.triggerrules.triggers.append(trigger)

    def setup_forced_options(self) -> None:
        from dcs.forcedoptions import ForcedOptions
        from game.missiongenerator.forcedoptionsgenerator import ForcedOptionsGenerator

        ForcedOptionsGenerator(self.m, self.game).generate()
        mission = self.settings().get("mission") or {}
        forced = mission.get("forcedOptions")
        if isinstance(forced, dict) and forced:
            # The settings mission's options win; what it leaves unset keeps
            # Retribution's (e.g. unrestricted SATNAV). Keys pydcs does not know
            # (spottingDot) are written as they are.
            fo = self.m.forced_options
            merged = dict(fo.dict())
            merged.update(forced)
            fo.load_from_dict(merged)
            known = set(fo.dict().keys())
            extra = {k: v for k, v in forced.items() if k not in known}
            if extra:
                base = fo.dict
                fo.dict = lambda: {**base(), **extra}  # type: ignore[method-assign]
        ground = mission.get("groundControl")
        if isinstance(ground, dict) and ground.get("roles"):
            try:
                self.m.groundControl.load_from_dict(ground)
            except Exception as exc:
                self.warnings.append(f"Combined Arms seats of the settings mission not used ({type(exc).__name__})")
        from . import acecombat

        # Owner, 2026-12-29: "turn off easy comms". Off whatever the settings mission says,
        # and in the options table too: every mission carried the owner's own
        # "easyCommunication = true" there (options.difficulty).
        self.m.forced_options.easy_communication = False
        self.m.options.difficulty.easyCommunication = False
        # Plan pillar 5 / owner decision (question 2): always "Fog of war".
        self.m.forced_options.options_view = ForcedOptions.Views.Allies
        if self.ace and not acecombat.ai_only(self.ace):
            # DCS "Unlimited weapons": every player aircraft, dynamic slots included,
            # keeps its stores; rc_acecombat.lua counts the Ace Combat magazine on top.
            self.m.forced_options.weapons = True

    # ---- warehouses ---------------------------------------------------------

    def _aircraft_stock(self, cp_id: str) -> tuple[dict[str, Any], int, list[str]]:
        """Warehouse `aircrafts` table for the squadrons based at a control point."""
        types = self.data["unitTypes"]["aircraft"]
        counts: dict[tuple[str, str], int] = {}
        for sq in self.data["squadrons"]:
            category = "helicopters" if types[sq["aircraft"]]["helicopter"] else "planes"
            key = (category, sq["dcsType"])
            # Every type either side flies is listed at every base (count 1 where it
            # is not based): DCS cannot give a base a type later that its warehouse
            # did not list at mission start, and a captured base must be stockable
            # for its new owner. The runtime sets the real counts at start.
            counts.setdefault(key, 0)
            if sq["cp"] == cp_id:
                counts[key] += int(sq["owned"])
        # ...and every other aircraft DCS has a warehouse id for, so that players can
        # be given any type at any airfield (the runtime fills them).
        for category in ("planes", "helicopters"):
            for dcs_type in self.wstypes.get(category, {}):
                counts.setdefault((category, dcs_type), 0)
        stock: dict[str, Any] = {"planes": {}, "helicopters": {}}
        missing: list[str] = []
        total = 0
        for (category, dcs_type), owned in sorted(counts.items()):
            ws = self.wstypes[category].get(dcs_type)
            if ws is None:
                if owned > 0:
                    missing.append(dcs_type)
                continue
            total += owned
            stock[category][dcs_type] = {
                # Never start at 0: DCS dynamic templates misbehave when a count
                # starts at 0 and is raised later (plan 10.5). The runtime corrects it.
                "initialAmount": max(1, owned),
                "unlimited": False,
                "linkDynTempl": 0,
                "wsType": {i + 1: v for i, v in enumerate(ws)},
            }
        return stock, total, missing

    def _apply_stock(self, warehouse: Any, cp_data: dict[str, Any], is_dict: bool) -> None:
        """Sets the limited-warehouse fields on an Airport object or a warehouse dict."""
        stock, total, missing = self._aircraft_stock(cp_data["id"])
        # Unlimited (default): DCS offers every aircraft installed on the server, mod
        # aircraft included, which no fixed list can name. Squadron counts are not in
        # the DCS warehouse; the script keeps them (sq.owned) either way.
        limited_aircraft = self.aircraft == "limited" and not missing
        if missing and self.aircraft == "limited":
            self.warnings.append(
                f"{cp_data['name']}: no warehouse type id for {sorted(missing)}; "
                "aircraft left unlimited at this base"
            )
        jet = JET_FUEL_BASE_T + JET_FUEL_PER_AIRCRAFT_T * total
        values = {
            "coalition": cp_data["owner"].upper() if not is_dict else cp_data["owner"],
            "unlimitedAircrafts": not limited_aircraft,
            "unlimitedFuel": False,
            "unlimitedMunitions": self.munitions == "unlimited",
            "aircrafts": stock if limited_aircraft else {},
            "jet": jet,
            "dynamicSpawn": True,
            "allowHotStart": True,
            "dynamicCargo": True,
        }
        if is_dict:
            warehouse.update(
                {
                    "coalition": values["coalition"],
                    "unlimitedAircrafts": values["unlimitedAircrafts"],
                    "unlimitedFuel": False,
                    "unlimitedMunitions": values["unlimitedMunitions"],
                    "aircrafts": values["aircrafts"],
                    "jet_fuel": {"InitFuel": jet},
                    "gasoline": {"InitFuel": OTHER_FUEL_T},
                    "diesel": {"InitFuel": OTHER_FUEL_T},
                    "methanol_mixture": {"InitFuel": OTHER_FUEL_T},
                    "dynamicSpawn": True,
                    "allowHotStart": True,
                    "dynamicCargo": True,
                }
            )
        else:
            warehouse.unlimited_aircrafts = values["unlimitedAircrafts"]
            warehouse.unlimited_fuel = False
            warehouse.unlimited_munitions = values["unlimitedMunitions"]
            warehouse.aircrafts = values["aircrafts"]
            warehouse.jet_init = jet
            warehouse.gasoline_init = OTHER_FUEL_T
            warehouse.diesel_init = OTHER_FUEL_T
            warehouse.methanol_mixture_init = OTHER_FUEL_T
            warehouse.dynamic_spawn = True
            warehouse.allow_hot_start = True
            warehouse.dynamic_cargo = True

    def setup_airports(self) -> None:
        by_airport = {
            cp["dcsAirbaseId"]: cp
            for cp in self.data["controlPoints"]
            if cp.get("dcsAirbaseId") is not None
        }
        by_heliport = {
            cp["ingameHeliport"]["id"]: cp for cp in self.data["controlPoints"] if cp.get("ingameHeliport")
        }
        self.ingame_heliports = 0
        for airport in self.m.terrain.airports.values():
            if airport.id in by_heliport:
                self._heliport_stock(airport, by_heliport[airport.id])
                continue
            cp = by_airport.get(airport.id)
            if cp is None or cp["owner"] == "neutral":
                airport.set_neutral()
                airport.dynamic_spawn = False
                if cp is None and airport.runways:
                    # Players can take it with CTLD (rc_state S.addMapFields): stocked, so that
                    # it has slots and fuel once it is theirs. Neutral it offers nobody a slot.
                    airport.unlimited_aircrafts = True
                    airport.unlimited_munitions = self.munitions == "unlimited"
                    airport.aircrafts = {}
                    airport.unlimited_fuel = False
                    airport.jet_init = JET_FUEL_BASE_T
                    airport.gasoline_init = airport.diesel_init = airport.methanol_mixture_init = OTHER_FUEL_T
                    airport.dynamic_spawn = airport.allow_hot_start = airport.dynamic_cargo = True
                continue
            airport.set_coalition(cp["owner"])
            self._apply_stock(airport, cp, is_dict=False)
            self.limited_airbases.append(airport.name)

    def _heliport_stock(self, airport: Any, cp: dict[str, Any]) -> None:
        """The map's own heliport as a FOB's pads (converter/ingame.py): stocked like the FARP
        it replaces, dynamic spawn with unlimited fuel, munitions and aircraft for players."""
        if cp["owner"] == "neutral":
            airport.set_neutral()
        else:
            airport.set_coalition(cp["owner"])
        airport.unlimited_aircrafts = True
        airport.unlimited_fuel = True
        airport.unlimited_munitions = True
        airport.aircrafts = {}
        airport.dynamic_spawn = True
        airport.allow_hot_start = True
        airport.dynamic_cargo = True
        self.ingame_heliports += 1

    def _unit_warehouse(self, position: Any, cp: dict[str, Any], stocked: bool, farp: bool = False) -> dict:
        from dcs.terrain.terrain import Airport

        warehouse = Airport(position, self.m.terrain).dict()
        if farp:
            # FOB and front-line FARPs (owner, 2026-11-26): dynamic spawn with unlimited
            # fuel and munitions for players. The script never meters a FARP's stock
            # (rc_logistics syncs airfield jet fuel only).
            warehouse.update(
                {
                    "coalition": cp["owner"],
                    "unlimitedAircrafts": True,
                    "unlimitedFuel": True,
                    "unlimitedMunitions": True,
                    "aircrafts": {},
                    "dynamicSpawn": True,
                    "allowHotStart": True,
                    "dynamicCargo": True,
                }
            )
            return warehouse
        if stocked:
            self._apply_stock(warehouse, cp, is_dict=True)
        else:  # extra pads of the same FOB: owned, but empty
            warehouse.update(
                {
                    "coalition": cp["owner"],
                    "unlimitedAircrafts": self.aircraft == "unlimited",
                    "unlimitedFuel": False,
                    "unlimitedMunitions": self.munitions == "unlimited",
                    "jet_fuel": {"InitFuel": 0},
                    "gasoline": {"InitFuel": 0},
                    "diesel": {"InitFuel": 0},
                    "methanol_mixture": {"InitFuel": 0},
                }
            )
        return warehouse

    # ---- pre-placed objects -------------------------------------------------

    def place_naval_control_points(self) -> int:
        """Carrier and LHA groups, named exactly as in the data file."""
        cps = {cp["id"]: cp for cp in self.data["controlPoints"]}
        placed = 0
        for cp in self.game.theater.controlpoints:
            cp_data = cps[str(cp.id)]
            if cp_data["type"] not in PREPLACED_KINDS or cp_data["owner"] == "neutral":
                continue
            country = self.countries[cp_data["owner"]]
            for tgo in cp.ground_objects:
                if not tgo.is_control_point:
                    continue
                first_of_cp = True
                for group in tgo.groups:
                    units = [u for u in group.units if u.alive and u.is_ship]
                    if not units:
                        continue
                    lead = units[0]
                    sg = self.m.ship_group(
                        country,
                        self.group_names[group.id],
                        lead.type,
                        position=lead.position,
                        heading=lead.position.heading.degrees,
                    )
                    sg.units[0].name = self.unit_names[lead.id]
                    for unit in units[1:]:
                        ship = self.m.ship(self.unit_names[unit.id], unit.type)
                        ship.position = unit.position
                        ship.heading = unit.position.heading.degrees
                        sg.add_unit(ship)
                    # The first ship of the CP's first group is the flight deck.
                    if first_of_cp:
                        self.m.warehouses.warehouses[sg.units[0].id] = self._unit_warehouse(
                            lead.position, cp_data, stocked=True
                        )
                        first_of_cp = False
                    placed += 1
        return placed

    def place_helipads(self) -> int:
        from dcs import unitgroup
        from dcs.mapping import Point
        from dcs.point import StaticPoint
        from dcs.unit import FARP, InvisibleFARP, SingleHeliPad

        classes = {"single": SingleHeliPad, "quad": FARP, "invisible": InvisibleFARP}
        terrain = self.m.terrain
        placed = 0
        self.helipad_groups = 0
        self._pad_group_names: set = set()
        for cp in self.data["controlPoints"]:
            if cp["owner"] == "neutral" or cp.get("dcsAirbaseId") is not None:
                continue
            # One static group per FOB and pad kind (owner): in DCS the pads of one
            # group are one FARP with a spot per pad, named after its first pad, so a
            # helicopter group (2 to 4) can spawn there. One group per pad made each
            # pad its own 1-spot heliport, and MOOSE refused a 2-ship.
            # Shaped as the Mission Editor writes a pad group (shape_pad_unit,
            # pad_group_name): the group named apart from its pads, the first pad the
            # FARP with dynamic spawn and the warehouse, the group facing as pad 1.
            groups: dict[str, unitgroup.StaticGroup] = {}
            for pad_data in cp.get("helipads", []):
                if pad_data["kind"] == "ingame":
                    continue  # the map's own heliport (setup_airports): nothing to place
                pad = classes[pad_data["kind"]](
                    unit_id=self.m.next_unit_id(), name=pad_data["rcName"], terrain=terrain
                )
                pad.position = Point(pad_data["x"], pad_data["y"], terrain)
                pad.heading = pad_data.get("heading", 0)
                sg = groups.get(pad_data["kind"])
                lead = sg is None  # (its warehouse entry, below, carries dynamic spawn)
                unit_dict = pad.dict
                pad.dict = lambda unit_dict=unit_dict, lead=lead: shape_pad_unit(unit_dict(), lead)
                if sg is None:
                    sg = unitgroup.StaticGroup(self.m.next_group_id(),
                                               pad_group_name(pad_data["rcName"], self._pad_group_names))
                    sg.add_point(StaticPoint(pad.position))
                    group_dict = sg.dict

                    def facing_first_pad(group_dict=group_dict, sg=sg) -> dict:
                        d = group_dict()
                        units = d.get("units") or {}
                        first = units.get(1) if isinstance(units, dict) else None
                        if first and "heading" in first:
                            d["heading"] = first["heading"]
                        return d

                    sg.dict = facing_first_pad
                    self.countries[cp["owner"]].add_static_group(sg)
                    groups[pad_data["kind"]] = sg
                    self.helipad_groups += 1
                    # The FARP (the group's first pad) holds the warehouse.
                    self.m.warehouses.warehouses[pad.id] = self._unit_warehouse(
                        pad.position, cp, stocked=len(groups) == 1, farp=True
                    )
                sg.add_unit(pad)
                placed += 1
        return placed

    def place_zell_launchers(self) -> int:
        """The F-104 and F-100D ZELL launchers beside FOB pads (export zell_launchers;
        owner 2026-12-26). Each is DCS's own launcher static ("F104 ZELL Platform",
        "Zell": pydcs statics.Heliport, category Heliports), a one-aircraft heliport in a
        static group of its own, shaped and stocked like a pad group's FARP (dynamic
        spawn, unlimited fuel and munitions, so the booster is in the rearm menu).
        Counted with the pad groups (verify_miz: every heliport group is a dynamic FARP)."""
        from dcs import unitgroup
        from dcs.mapping import Point
        from dcs.point import StaticPoint
        from dcs.unit import BaseFARP

        shapes = {"F104 ZELL Platform": "F-104G_ZELL_PLATFORM", "Zell": "ZELL"}
        terrain = self.m.terrain
        placed = 0
        for cp in self.data["controlPoints"]:
            if cp["owner"] not in self.countries or cp.get("dcsAirbaseId") is not None:
                continue
            for launcher in cp.get("zellLaunchers", []):
                shape = shapes.get(launcher["type"])
                if shape is None:
                    self.warnings.append(f"ZELL launcher {launcher['rcName']}: unknown type {launcher['type']}")
                    continue
                unit = BaseFARP(self.m.next_unit_id(), launcher["rcName"], launcher["type"], shape, 127.5, 0, 1, terrain)
                unit.position = Point(launcher["x"], launcher["y"], terrain)
                unit.heading = launcher.get("heading", 0)

                def unit_dict(unit=unit) -> dict:
                    d = BaseFARP.dict(unit)
                    d["heliport_frequency"] = unit.heliport_frequency
                    d["heliport_modulation"] = unit.heliport_modulation
                    d["heliport_callsign_id"] = unit.heliport_callsign_id
                    return shape_pad_unit(d, True)

                unit.dict = unit_dict
                group_name, n = f"{launcher['rcName']} Launcher", 2
                while group_name in self._pad_group_names:
                    group_name, n = f"{launcher['rcName']} Launcher {n}", n + 1
                self._pad_group_names.add(group_name)
                sg = unitgroup.StaticGroup(self.m.next_group_id(), group_name)
                sg.add_point(StaticPoint(unit.position))
                sg.heading = unit.heading
                self.countries[cp["owner"]].add_static_group(sg)
                sg.add_unit(unit)
                self.m.warehouses.warehouses[unit.id] = self._unit_warehouse(unit.position, cp, stocked=True, farp=True)
                self.helipad_groups += 1
                placed += 1
        return placed

    # ---- air war objects (plan 8.3) ------------------------------------------

    def place_airwing_warehouses(self) -> int:
        """One warehouse building per owned airbase: the object MOOSE builds an AIRWING on.

        It stands in the airfield's own ground-unit area closest to the reference
        point (pydcs `unit_zones`: clear ground beside the runways). Without such an
        area it goes 500 m to the side of the runway.
        """
        import math

        from dcs.mapping import Point
        from dcs.statics import Warehouse

        placed = 0
        for cp in self.data["controlPoints"]:
            name = cp.get("mooseWarehouse")
            if not name or cp["type"] not in ("airbase", "fob") or cp["owner"] not in self.countries:
                continue
            centre = Point(cp["pos"]["x"], cp["pos"]["y"], self.m.terrain)
            if cp["type"] == "fob":
                # Beside the pads: 150 m from the FOB's reference point, away from pad 1. On a
                # DCS heliport: the clear spot the campaign maker found (converter/ingame.py).
                at = cp.get("supplyAt")
                pad = cp.get("ingameHeliport") or cp["helipads"][0]
                dx, dy = centre.x - pad["x"], centre.y - pad["y"]
                length = math.hypot(dx, dy) or 1.0
                position = (Point(at["x"], at["y"], self.m.terrain) if at else
                            Point(centre.x + dx / length * 150, centre.y + dy / length * 150, self.m.terrain))
                group = self.m.static_group(self.countries[cp["owner"]], name, Warehouse.Warehouse, position)
                group.units[0].name = name  # STATIC:FindByName looks for the unit's name
                cp["mooseWarehousePos"] = {"x": round(position.x, 2), "y": round(position.y, 2)}
                placed += 1
                continue
            airport = self.m.terrain.airport_by_id(cp["dcsAirbaseId"])
            zones = list(getattr(airport, "unit_zones", []) or [])
            if zones:
                position = min(
                    (zone.center() for zone in zones),
                    key=lambda c: c.distance_to_point(centre),
                )
            else:
                heading = math.radians((cp.get("heading") or 0) + 90)
                position = Point(
                    centre.x + 500 * math.cos(heading),
                    centre.y + 500 * math.sin(heading),
                    self.m.terrain,
                )
            group = self.m.static_group(
                self.countries[cp["owner"]], name, Warehouse.Warehouse, position
            )
            group.units[0].name = name
            cp["mooseWarehousePos"] = {"x": round(position.x, 2), "y": round(position.y, 2)}
            placed += 1
        return placed

    def place_aircraft_templates(self) -> int:
        """Late-activated one-ship groups: airframe + livery + loadout per task."""
        from dcs.mapping import Point

        squadrons = {}
        for coalition in (self.game.blue, self.game.red):
            for squadron in coalition.air_wing.iter_squadrons():
                squadrons[str(squadron.id)] = squadron
        cps = {cp["id"]: cp for cp in self.data["controlPoints"]}
        types = self.data["unitTypes"]["aircraft"]
        placed = 0
        for sq in self.data["squadrons"]:
            squadron = squadrons.get(sq["id"])
            cp = cps.get(sq["cp"])
            if squadron is None or cp is None or sq["side"] not in self.countries:
                continue
            aircraft_type = squadron.aircraft.dcs_unit_type
            payloads = types[sq["aircraft"]].get("payloads") or {}
            position = Point(cp["pos"]["x"], cp["pos"]["y"], self.m.terrain)
            for task, name in sq["templates"].items():
                try:
                    group = self.m.flight_group_inflight(
                        self.countries[sq["side"]], name, aircraft_type, position,
                        altitude=3000, group_size=1,
                    )
                except Exception as exc:  # a type pydcs cannot place: no template
                    self.warnings.append(
                        f"{sq['name']}: no template for {task} ({type(exc).__name__}: {exc})"
                    )
                    continue
                group.late_activation = True
                unit = group.units[0]
                unit.name = name
                unit.pylons = {
                    int(number): {"CLSID": clsid}
                    for number, clsid in (payloads.get(task, {}).get("pylons") or {}).items()
                }
                if sq.get("livery"):
                    unit.livery_id = sq["livery"]
                if sq.get("skill"):  # faction key (faction_keys.py)
                    from dcs.unit import Skill

                    unit.skill = Skill(sq["skill"])
                self._datalink_number(unit)
                placed += 1
        return placed

    #: (property, octal digits). The Mission Editor numbers an empty SADL TN in decimal
    #: when it saves (0148, 0149...), which MOOSE rejects ("Invalid SADL", dcs.log
    #: 2026-11-29): MOOSE and Retribution read both numbers as octal.
    DATALINK_NUMBERS = (("STN_L16", 5), ("SADL_TN", 4))

    def _datalink_number(self, unit: Any) -> None:
        """A unique octal Link 16 STN / SADL TN for a template that has the property."""
        props = getattr(unit.unit_type, "properties", {}) or {}
        counters = self.__dict__.setdefault("_datalink_counters", {})
        for key, digits in self.DATALINK_NUMBERS:
            if key in props:
                n = counters.get(key, 0o100) + 1  # 0o101 up: clear of the editor's low numbers
                counters[key] = n
                unit.set_property(key, f"{n:0{digits}o}")

    def place_ctld_templates(self) -> int:
        """Late-activated ground groups MOOSE CTLD copies when troops or crates are used."""
        from dcs.mapping import Point
        from dcs.vehicles import vehicle_map

        ctld = self.data.get("ctld") or {}
        home = {}
        for cp in self.data["controlPoints"]:
            if cp["owner"] in self.countries and cp["type"] != "offmap":
                home.setdefault(cp["owner"], cp)
        placed = 0
        for index, (name, template) in enumerate(sorted((ctld.get("templates") or {}).items())):
            side = template["side"]
            cp = home.get(side)
            if cp is None:
                continue
            position = Point(cp["pos"]["x"] + 600 + 40 * index, cp["pos"]["y"] + 600, self.m.terrain)
            try:
                group = self.m.vehicle_group_platoon(
                    self.countries[side], name, [vehicle_map[t] for t in template["units"]], position
                )
            except Exception as exc:  # noqa: BLE001
                self.warnings.append(f"CTLD template {name}: {type(exc).__name__}: {exc}")
                continue
            group.late_activation = True
            placed += 1
        return placed

    #: MOOSE CSAR copies these for a downed pilot (runtime/src/rc_csar.lua,
    #: RC.config.csar.templates): one late-activated soldier per side.
    CSAR_TEMPLATES = {"blue": ("RC CSAR pilot blue", "Soldier M4"), "red": ("RC CSAR pilot red", "Infantry AK")}

    def place_csar_templates(self) -> int:
        """Late-activated one-soldier groups MOOSE CSAR spawns downed pilots from."""
        from dcs.mapping import Point
        from dcs.vehicles import vehicle_map

        home = {}
        for cp in self.data["controlPoints"]:
            if cp["owner"] in self.countries and cp["type"] != "offmap":
                home.setdefault(cp["owner"], cp)
        placed = 0
        for side, (name, unit_type) in self.CSAR_TEMPLATES.items():
            cp = home.get(side)
            if cp is None:
                continue
            position = Point(cp["pos"]["x"] + 600, cp["pos"]["y"] - 600, self.m.terrain)
            try:
                group = self.m.vehicle_group(self.countries[side], name, vehicle_map[unit_type], position)
            except Exception as exc:  # noqa: BLE001
                self.warnings.append(f"CSAR template {name}: {type(exc).__name__}: {exc}")
                continue
            group.late_activation = True
            group.hidden = True
            placed += 1
        return placed

    # ---- mods -------------------------------------------------------------

    def place_sdb_enabler(self) -> int:
        """The Modern F-15E SDB mod's enable object: one hidden static, blue country,
        SDB_ENABLER_BEHIND_M behind blue's rearmost base (away from the red bases)."""
        if not self.sdb:
            return 0
        import math

        from dcs.mapping import Point
        from dcs.unittype import StaticType

        class ModernF15ESDB(StaticType):
            id = SDB_ENABLER_TYPE
            name = SDB_ENABLER_TYPE
            shape_name = "modernf15e_sdb_skid"
            category = "Fortifications"
            rate = 1

        cps = self.data["controlPoints"]
        blue = [c for c in cps if c["owner"] == "blue"]
        red = [c for c in cps if c["owner"] == "red"]
        if not blue:
            self.warnings.append("SDB enable object not placed: blue holds no base")
            return 0

        def nearest_red(c: dict[str, Any]) -> float:
            return min((math.hypot(c["pos"]["x"] - r["pos"]["x"], c["pos"]["y"] - r["pos"]["y"])
                        for r in red), default=0.0)

        rear = max(blue, key=nearest_red)
        x, y = rear["pos"]["x"], rear["pos"]["y"]
        if red:
            ex = sum(r["pos"]["x"] for r in red) / len(red) - x
            ey = sum(r["pos"]["y"] for r in red) / len(red) - y
            length = math.hypot(ex, ey) or 1.0
            x -= ex / length * SDB_ENABLER_BEHIND_M
            y -= ey / length * SDB_ENABLER_BEHIND_M
        group = self.m.static_group(
            self.countries["blue"], SDB_ENABLER_NAME, ModernF15ESDB,
            Point(x, y, self.m.terrain), heading=0, hidden=True,
        )
        group.units[0].name = SDB_ENABLER_NAME + "-1"
        group.hidden_on_mfd = True
        group.hidden_on_planner = True
        return 1

    # ---- target map buildings -----------------------------------------------

    def place_scenery_triggers(self) -> int:
        """One trigger zone and two triggers per target map building (review A5).

        Retribution knows a scenery target as the map object under its trigger zone
        and writes, for each, a 16 ft zone over it and a MapObjectIsDead trigger
        (tgogenerator.py add_trigger_zone_for_scenery). The same here: the trigger
        tells the runtime (``RC.sceneryZoneDead(<unit id>)``), so a tree or a house
        dying next to a target no longer kills it. DCS restores every map object at
        a mission load, so a second trigger knocks the target down again
        (``SceneryDestructionZone`` 100 %, Retribution's own action) once the runtime
        raises its flag ``RC_SC_<unit id>`` at start for each dead target.
        The data says the mission has them (``meta.sceneryTriggers``).
        """
        from dcs.action import DoScript, SceneryDestructionZone
        from dcs.condition import FlagIsTrue, MapObjectIsDead
        from dcs.mapping import Point
        from dcs.triggers import Event, TriggerOnce

        radius = 16 * 0.3048  # Retribution: the smallest valid zone, over the object
        seen: set[str] = set()
        n = 0
        for objective in self.data.get("objectives", []):
            for group in objective.get("groups", []):
                for unit in group.get("units", []):
                    zone = unit.get("zone")
                    if unit.get("kind") != "scenery" or not zone or not zone.get("pos"):
                        continue
                    uid = str(unit["id"])
                    if uid in seen:
                        continue
                    seen.add(uid)
                    pos = zone["pos"]
                    tz = self.m.triggers.add_triggerzone(
                        Point(pos["x"], pos["y"], self.m.terrain), radius, hidden=True, name=f"RC|SC|{uid}"
                    )
                    dead = TriggerOnce(Event.NoEvent, f"RetroCampaign: target map building {uid} destroyed")
                    dead.add_condition(MapObjectIsDead(tz.id))
                    script = f'if RC and RC.sceneryZoneDead then RC.sceneryZoneDead("{uid}") end'
                    dead.add_action(DoScript(self.m.string(script)))
                    self.m.triggerrules.triggers.append(dead)
                    ruin = TriggerOnce(Event.NoEvent, f"RetroCampaign: target map building {uid} stays a ruin")
                    ruin.add_condition(FlagIsTrue(f"RC_SC_{uid}"))
                    ruin.add_action(SceneryDestructionZone(destruction_level=100, zone=tz.id))
                    self.m.triggerrules.triggers.append(ruin)
                    n += 1
        return n

    # ---- scripts ------------------------------------------------------------

    def add_scripts(self, data_lua: Path) -> list[str]:
        from dcs.action import DoScriptFile
        from dcs.triggers import TriggerStart

        from . import acecombat

        files = [self.moose, Path(data_lua), self.runtime]
        if self.splash != "off":
            # After the campaign: it only watches weapons and adds explosions.
            files.append(SPLASH_SCRIPTS[self.splash])
        if self.ace:
            if self.ace_script is None:
                raise ValueError("Ace Combat style without its script (acecombat.write_script)")
            files.append(self.ace_script)
        for f in files:
            if not f.is_file():
                raise FileNotFoundError(f"script for the .miz not found: {f}")
        trigger = TriggerStart(comment="RetroCampaign: load MOOSE, data, runtime"
                               + (", Splash Damage" if self.splash != "off" else "")
                               + ((", Ace Combat AI" if acecombat.ai_only(self.ace) else ", Ace Combat")
                                  if self.ace else ""))
        for f in files:
            ref = self.m.map_resource.add_resource_file(str(f))
            trigger.add_action(DoScriptFile(ref))
        self.m.triggerrules.triggers.append(trigger)
        return [f.name for f in files]

    # ---- all ----------------------------------------------------------------

    def build(self, data_lua: Path) -> dict[str, Any]:
        self.setup_coalitions()
        self.setup_environment()
        self.setup_options()
        self.setup_forced_options()
        self.setup_end_trigger()
        self.setup_airports()
        ships = self.place_naval_control_points()
        pads = self.place_helipads()
        zell = self.place_zell_launchers()
        air_warehouses = self.place_airwing_warehouses()
        templates = self.place_aircraft_templates()
        ctld_templates = self.place_ctld_templates()
        csar_templates = self.place_csar_templates()
        sdb = self.place_sdb_enabler()
        scenery = self.place_scenery_triggers()
        # Owner: no required modules, so players without a mod can join (the Mission
        # Editor adds them again when it saves; tools/clear_required_modules.py).
        self.m.required_modules = {}
        scripts = self.add_scripts(data_lua)
        campaign = self.data["meta"]["campaign"]
        factions = self.data["meta"]["factions"]
        from . import acecombat, briefing
        from . import weather as wx

        try:
            self.briefing = briefing.write(self.m, self.game, self.data, wx.CHOICES[self.weather])
            if self.ace:
                self.briefing = acecombat.briefing(self.briefing, self.ace)
                self.m.set_description_text(self.briefing["description"])
                self.m.set_description_bluetask_text(self.briefing["blue"])
                self.m.set_description_redtask_text(self.briefing["red"])
        except Exception as exc:  # noqa: BLE001 - a plain briefing rather than no mission
            self.warnings.append(f"briefing not written in full ({type(exc).__name__}: {exc})")
            self.m.set_description_text(
                f"RetroCampaign: {campaign}. {factions['blue']} (blue) vs "
                f"{factions['red']} (red). Persistent server campaign generated from "
                "DCS Retribution data."
            )
        if self.briefing_image is not None:
            if self.briefing_image.is_file():
                for add in (self.m.add_picture_blue, self.m.add_picture_red, self.m.add_picture_neutral):
                    add(str(self.briefing_image))
            else:
                self.warnings.append(f"briefing image not found: {self.briefing_image}")
        title = ((self.ace or {}).get("story") or {}).get("title")
        self.m.set_sortie_text(f"{title} - RetroCampaign" if title else f"RetroCampaign - {campaign}")
        return {
            "limitedAirbases": len(self.limited_airbases),
            "navalGroups": ships,
            "helipads": pads,
            "helipadGroups": self.helipad_groups,
            "ingameHeliports": self.ingame_heliports,
            "zellLaunchers": zell,
            "airwingWarehouses": air_warehouses,
            "aircraftTemplates": templates,
            "ctldTemplates": ctld_templates,
            "csarTemplates": csar_templates,
            "scripts": scripts,
            "munitions": self.munitions,
            "aircraft": self.aircraft,
            "weather": self.weather,
            "sdbEnabler": sdb,
            "sceneryTriggers": scenery,
            "splash": self.splash,
            "style": self.ace["style"] if self.ace else None,
            "unlimitedWeapons": bool(self.ace) and not acecombat.ai_only(self.ace),
            "aceAiOnly": acecombat.ai_only(self.ace),
            "briefingImage": self.briefing_image.name if self.briefing_image and self.briefing_image.is_file() else None,
        }


def _safe_name(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in name).strip("_")


def write_server_miz(
    game: "Game",
    data: dict[str, Any],
    out_dir: Path,
    data_lua: Optional[Path] = None,
    moose: Path = DEFAULT_MOOSE,
    runtime: Path = DEFAULT_RUNTIME,
    munitions: str = "unlimited",
    aircraft: str = "unlimited",
    settings_miz: Optional[Path] = DEFAULT_SETTINGS_MIZ,
    weather: str = "campaign",
    briefing_image: Optional[Path] = DEFAULT_BRIEFING_IMAGE,
    sdb: bool = False,
    splash: str = "off",
    ace: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Writes `<out_dir>/RetroCampaign_<campaign>.miz`; returns path, counts, checks."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    data_lua = Path(data_lua) if data_lua else out_dir / "RetroCampaign_Data.lua"
    ace_script = None
    if ace:
        from . import acecombat

        ace_script = acecombat.write_script(ace, out_dir)
    writer = MizWriter(
        game, data, moose=moose, runtime=runtime, munitions=munitions, aircraft=aircraft,
        settings_miz=settings_miz, weather=weather, briefing_image=briefing_image,
        sdb=sdb, splash=splash, ace=ace, ace_script=ace_script,
    )
    built = writer.build(data_lua)
    built["settings"] = writer.settings_source
    path = out_dir / f"RetroCampaign_{_safe_name(data['meta']['campaign'])}.miz"
    writer.m.save(str(path))
    checks = verify_miz(path, data, built)
    return {"path": path, "built": built, "checks": checks, "warnings": writer.warnings,
            "briefing": writer.briefing}


def verify_miz(path: Path, data: dict[str, Any], built: dict[str, Any]) -> dict[str, Any]:
    """Re-opens the .miz and checks its Lua tables in a Lua 5.1 VM. Raises on mismatch."""
    from lupa import lua51

    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        for required in ("mission", "warehouses", "options", "theatre"):
            if required not in names:
                raise AssertionError(f"{path.name}: missing '{required}'")
        for script in built["scripts"]:
            if f"l10n/DEFAULT/{script}" not in names:
                raise AssertionError(f"{path.name}: script {script} not packed")
        mission_src = z.read("mission").decode("utf-8")
        warehouses_src = z.read("warehouses").decode("utf-8")
        map_resource_src = z.read("l10n/DEFAULT/mapResource").decode("utf-8")

    lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    lua.execute(mission_src)
    lua.execute(warehouses_src)
    lua.execute(map_resource_src)
    lua.globals().expected = lua.table_from(
        {
            "airbases": lua.table_from(
                {
                    cp["dcsAirbaseId"]: cp["owner"]
                    for cp in data["controlPoints"]
                    if cp.get("dcsAirbaseId") is not None and cp["owner"] != "neutral"
                }
            ),
            # FOBs on the map's own heliports (converter/ingame.py)
            "heliports": lua.table_from(
                {cp["ingameHeliport"]["id"]: cp["owner"] for cp in data["controlPoints"] if cp.get("ingameHeliport")}
            ),
            "scripts": lua.table_from(built["scripts"]),
            "csarTemplates": lua.table_from(
                [name for side, (name, _) in MizWriter.CSAR_TEMPLATES.items()
                 if any(cp["owner"] == side and cp["type"] != "offmap" for cp in data["controlPoints"])]
            ),
            # The runtime finds these with MOOSE's STATIC:FindByName: a static UNIT name.
            "warehouseObjects": lua.table_from(
                [
                    cp["mooseWarehouse"] for cp in data["controlPoints"]
                    if cp.get("mooseWarehouse") and cp["type"] in ("airbase", "fob")
                    and cp["owner"] in ("blue", "red")
                ]
            ),
        }
    )
    result = lua.eval(
        """
        (function()
            local r = { errors = {} }
            local function err(s) r.errors[#r.errors + 1] = s end
            r.optionsView = mission.forcedOptions and mission.forcedOptions.optionsView
            r.unlimitedWeapons = (mission.forcedOptions and mission.forcedOptions.weapons) == true
            r.requiredModules = 0
            for _ in pairs(mission.requiredModules or {}) do r.requiredModules = r.requiredModules + 1 end
            if r.requiredModules > 0 then err("requiredModules is not empty") end
            r.sdb = 0
            for _, country in pairs(mission.coalition.blue.country or {}) do
                for _, group in pairs(country.static and country.static.group or {}) do
                    for _, unit in pairs(group.units or {}) do
                        if unit.type == "ModernF15E_SDB" then r.sdb = r.sdb + 1 end
                    end
                end
            end
            for _, side in ipairs({ "blue", "red" }) do
                for _, country in pairs(mission.coalition[side].country or {}) do
                    for _, cat in ipairs({ "plane", "helicopter" }) do
                        for _, group in pairs(country[cat] and country[cat].group or {}) do
                            for _, unit in pairs(group.units or {}) do
                                local p = unit.AddPropAircraft or {}
                                for _, key in ipairs({ "SADL_TN", "STN_L16" }) do
                                    if p[key] ~= nil and string.find(tostring(p[key]), "[89]") then
                                        err(unit.name .. " " .. key .. " " .. tostring(p[key]) .. " is not octal")
                                    end
                                end
                            end
                        end
                    end
                end
            end
            if r.optionsView ~= "optview_allies" then err("optionsView is not Fog of war") end
            -- MOOSE CSAR: one late-activated group per side with a base (rc_csar)
            r.csar = 0
            for _, want in pairs(expected.csarTemplates) do
                local found = nil
                for _, side in ipairs({ "blue", "red" }) do
                    for _, country in pairs(mission.coalition[side].country or {}) do
                        for _, group in pairs(country.vehicle and country.vehicle.group or {}) do
                            if group.name == want then found = group end
                        end
                    end
                end
                if not found then err("no CSAR template group " .. want)
                elseif not found.lateActivation then err("CSAR template " .. want .. " is not late-activated")
                else r.csar = r.csar + 1 end
            end
            r.limited, r.dynamic = 0, 0
            for id, side in pairs(expected.airbases) do
                local w = warehouses.airports[id]
                if not w then err("no warehouse for airport " .. id)
                else
                    if string.lower(w.coalition) ~= side then err("airport " .. id .. " owner") end
                    if w.unlimitedFuel then err("airport " .. id .. " fuel unlimited") end
                    if not w.unlimitedAircrafts then r.limited = r.limited + 1 end
                    if w.dynamicSpawn then r.dynamic = r.dynamic + 1 end
                end
            end
            r.heliports = 0
            for id, side in pairs(expected.heliports) do
                local w = warehouses.airports[id]
                if not w then err("no warehouse for heliport " .. id)
                else
                    if string.lower(w.coalition) ~= side then err("heliport " .. id .. " owner") end
                    if not (w.dynamicSpawn and w.allowHotStart and w.unlimitedFuel and w.unlimitedMunitions) then
                        err("heliport " .. id .. " is not stocked like a FARP")
                    end
                    r.heliports = r.heliports + 1
                end
            end
            for id, w in pairs(warehouses.airports) do
                if not expected.airbases[id] and not expected.heliports[id] and string.lower(w.coalition) ~= "neutral" then
                    err("unused airport " .. id .. " is not neutral")
                end
            end
            r.unitWarehouses = 0
            r.farps = 0
            for _, w in pairs(warehouses.warehouses or {}) do
                r.unitWarehouses = r.unitWarehouses + 1
                if w.dynamicSpawn and w.unlimitedFuel and w.unlimitedMunitions then r.farps = r.farps + 1 end
            end
            -- trigger: one start trigger whose actions load the three files in order
            r.scriptOrder = {}
            for _, action in pairs(mission.trig and mission.trig.actions or {}) do
                for key in string.gmatch(action, 'getValueResourceByKey%("([^"]+)"%)') do
                    r.scriptOrder[#r.scriptOrder + 1] = mapResource and mapResource[key] or key
                end
            end
            local staticUnits = {}
            r.padGroups = 0
            for _, side in ipairs({ "blue", "red" }) do
                for _, country in pairs(mission.coalition[side].country or {}) do
                    for _, group in pairs(country.static and country.static.group or {}) do
                        for _, unit in pairs(group.units or {}) do staticUnits[unit.name] = true end
                        -- Pad groups as the Mission Editor writes them (shape_pad_unit): named
                        -- apart from their pads, dynamic spawn only on the first pad, the
                        -- frequency as text (a client crashed DCS joining Festung Berlin).
                        -- (the editor: no dynamic-spawn flags on any pad; they are in the
                        -- first pad's warehouse entry, checked below)
                        local units = group.units or {}
                        if units[1] and units[1].category == "Heliports" then
                            r.padGroups = r.padGroups + 1
                            for _, unit in ipairs(units) do
                                if units[2] and unit.name == group.name then err("pad group " .. group.name .. " shares a pad's name") end
                                if unit.dynamicSpawn or unit.allowHotStart then
                                    err("pad " .. unit.name .. " carries dynamic spawn itself (the editor keeps it in the warehouse)")
                                end
                                if type(unit.heliport_frequency) ~= "string" then err("pad " .. unit.name .. " frequency is not text") end
                                if type(unit.tasks) ~= "table" then err("pad " .. unit.name .. " has no tasks table") end
                            end
                            local w = (warehouses.warehouses or {})[units[1].unitId]
                            if not (w and w.dynamicSpawn and w.unlimitedFuel and w.unlimitedMunitions) then
                                err("pad group " .. group.name .. ": its FARP's warehouse has no dynamic spawn / unlimited stock")
                            end
                        end
                    end
                end
            end
            r.warehouseObjects = 0
            for _, name in pairs(expected.warehouseObjects) do
                if staticUnits[name] then r.warehouseObjects = r.warehouseObjects + 1
                else err("no static unit named " .. name .. " (MOOSE cannot build that AIRWING)") end
            end
            r.groups = { blue = 0, red = 0 }
            for _, side in ipairs({ "blue", "red" }) do
                for _, country in pairs(mission.coalition[side].country or {}) do
                    for _, cat in ipairs({ "ship", "static", "vehicle", "plane", "helicopter" }) do
                        for _ in pairs(country[cat] and country[cat].group or {}) do
                            r.groups[side] = r.groups[side] + 1
                        end
                    end
                end
            end
            return r
        end)()
        """
    )
    errors = list(result.errors.values())
    if errors:
        raise AssertionError(f"{path.name}: " + "; ".join(errors))
    if built.get("aircraft") == "unlimited" and result.limited:
        raise AssertionError(f"{path.name}: {result.limited} airfields have limited aircraft")
    farps = built.get("helipadGroups")
    if farps is not None and result.farps != farps:
        raise AssertionError(f"{path.name}: {result.farps} dynamic unlimited FARP warehouses, {farps} FARP groups")
    order = list(result.scriptOrder.values())
    if result.csar != built.get("csarTemplates", 0):
        raise AssertionError(f"{path.name}: {result.csar} CSAR template groups, {built.get('csarTemplates', 0)} placed")
    if result.sdb != built.get("sdbEnabler", 0):
        raise AssertionError(f"{path.name}: {result.sdb} SDB enable objects, {built.get('sdbEnabler', 0)} placed")
    if order != built["scripts"]:
        raise AssertionError(f"{path.name}: script load order is {order}")
    placed = (
        built["navalGroups"] + built.get("helipadGroups", built["helipads"]) + built["airwingWarehouses"]
        + built["aircraftTemplates"]
        + built["ctldTemplates"]
        + built.get("csarTemplates", 0)
        + built.get("sdbEnabler", 0)
    )
    found = result.groups.blue + result.groups.red
    if found != placed:
        raise AssertionError(f"{path.name}: {found} groups in mission, {placed} placed")
    if built.get("unlimitedWeapons") and not result.unlimitedWeapons:
        raise AssertionError(f"{path.name}: Ace Combat style but unlimited weapons is off")
    if built.get("aceAiOnly") and result.unlimitedWeapons:
        raise AssertionError(f"{path.name}: Ace Combat AI only but unlimited weapons is on")
    return {
        "optionsView": result.optionsView,
        "unlimitedWeapons": bool(result.unlimitedWeapons),
        "ownedAirbases": len(
            [1 for cp in data["controlPoints"]
             if cp.get("dcsAirbaseId") is not None and cp["owner"] != "neutral"]
        ),
        "limitedAircraftAirbases": result.limited,
        "dynamicSpawnAirbases": result.dynamic,
        "unitWarehouses": result.unitWarehouses,
        "dynamicFarps": result.farps,
        "ingameHeliports": result.heliports,
        "airwingWarehouseObjects": result.warehouseObjects,
        "groupsInMission": found,
        "scriptActions": len(order),
        "requiredModules": result.requiredModules,
        "sdbEnabler": result.sdb,
        "csarTemplates": result.csar,
        "sizeMB": round(path.stat().st_size / 1e6, 2),
    }
