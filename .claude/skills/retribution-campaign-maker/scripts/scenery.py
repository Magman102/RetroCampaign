"""In-game map buildings (DCS scenery objects) as campaign infrastructure: power stations,
fuel tanks, factories, warehouses, TV towers... Retribution turns them into strike targets
from trigger zones in the campaign miz (a blue zone with the category, white zones on each
building; game/scenery_group.py), and the converter destroys the real building when the
target dies (converter/miz.py place_scenery_triggers). The builder writes those zones from
`type: scenery` objectives (references/spec-format.md); this tool finds the buildings.

Building positions sit in the map's binary scenery data, so DCS is asked once per map/area:

  1. python scenery.py lua THEATER [--spec SPEC | --bbox S W N E] [--match p1,p2] [--out F.lua]
       writes a mission script. Run it once in DCS on that map (new mission, MISSION START ->
       DO SCRIPT FILE, then fly/spectate until dcs.log shows SCNDUMP_DONE; env.info only, no
       MissionScripting change). It writes every infrastructure-looking building (id, type,
       position, footprint) in the area.
  2. python scenery.py import THEATER [LOG]
       reads the SCNDUMP lines into <skill>/data/scenery/<Map>.json (merged with earlier
       imports), classifies each type into a Retribution category, and prints the type list.
  3. python scenery.py find THEATER LAT LON [--km 3] [--category power]
       lists the buildings near a point, nearest first, grouped by category: pick a site.
     python scenery.py pick SPEC
       shows which buildings every `type: scenery` objective of the spec will get.

Retribution categories: power, fuel, factory, ware, ammo, comms, commandcenter, oil, derrick,
farp, fob, allycamp, village, ww2bunker. CATEGORY_RULES below maps DCS type names onto them;
the import prints unknown types so the rules can grow per map.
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
import _ret  # noqa: E402
import airport_cache  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data" / "scenery"

#: Retribution's scenery categories (game/scenery_group.py group_task_for_scenery_group_category)
CATEGORIES = ("allycamp", "ammo", "commandcenter", "comms", "derrick", "factory", "farp", "fob", "fuel", "oil",
              "power", "village", "ware", "ww2bunker")
#: the skill's own categories and the Retribution category each is written as: a bridge is a
#: `ware` target to Retribution (it has no bridge category); the dump keeps them apart so a
#: river crossing never comes out as a "Depot" site
OWN_CATEGORIES = {"bridge": "ware"}


def retribution_category(cat: str) -> str:
    return OWN_CATEGORIES.get(cat, cat)

#: DCS scenery type name (upper case) -> category; first rule that matches wins.
CATEGORY_RULES: list[tuple[str, str]] = [
    # not targets: tiny or everywhere (transformer booths, farm silos, fuel stations, containers)
    (r"BOOTH|GAZ_STATION|GAS_STATION|SILO_\d|WATER_TOWER|CONTAINER|ELECTRICAL_BOX|RW_TOWER|WATCHTOWER|"
     r"AERFIELD|RUNWAY|_CRASH|(?<!WORK)SHOP|HOTEL|FENCE|PIPE_SET|GAS_PIPE|CAFE|KIOSK|TOILET|BUS_STOP|INDUSTRIAL_GARAGE|"
     r"SAFSAIRBASE_WAREHOUSE|GRANARY|^AIRBASE_WAREHOUSE_01$|AIRBASE_AIRPORT_TBILISI_HANGAR", ""),
    # ^ generic sheds placed in every town (Germany CW, Syria)
    # Sinai's generic power-looking models are NOT power plants (2026-12-04: model boxes read
    # from Models/industrial_0x/*.ref, StructTable life values, layout of the 566k-building
    # dump): SUBSTATION_01/02/DOUBLE are 4x11 to 12x19 m transformer boxes (life 10, ~26,000 of
    # them); POWER_STATION_01/02 (35x16x10 m and 25x24x8 m halls, life 80, ~20,600) and
    # GAS_GENERATOR_BUILDING_01 (53x81x35 m, ~2,100) are the filler DCS packs into every
    # industrial zone - 265 of the 281 compounds with 21+ of them sit among factories and fuel
    # tanks, mostly with no power plant in OSM. Big compounds are industrial targets; the real
    # power plants have unique models (RUTENBERG_*, READING_POWER_STATION, ASHDOD_POWER_STATION_*).
    (r"^SUBSTATION_(0\d|DOUBLE)$|^WIND_TURBINE_WINGS$", ""),  # wings: the rotor of each WIND_TURBINE
    (r"^POWER_STATION_0\d$|^GAS_GENERATOR_BUILDING_0\d$|^GAS_WATER_COOLING_0\d$|^GAS_ADMINISTRATION_0\d$",
     "factory"),
    # bridges (any map; Retribution has no bridge category, so a crossing is a `ware` target that
    # is_bridge() names; the converter's runtime cuts every road over a fallen bridge)
    (r"(?<!TELE)BRIDGE|^MOST|^MST|MOSTIK", "bridge"),
    # Caucasus (type survey 2026-12-29): TEC = thermal power plant, GRADIR = cooling tower,
    # KORPUS_ATOM = the nuclear plant halls; TOPLIVO = fuel tank, HIM_BAK_BIG = big chemical tank,
    # the Tuapse refinery; KAZARMA = barracks, AVIASHTAB = air-force HQ; VOKZ / VOK_SIM = stations,
    # PRICHAL = pier, F_SKLAD = depot; TELE_BASH = TV tower, RLS = radar; UKRYTIE = aircraft
    # shelter; CEH = factory hall. (KOTELNAYA boiler houses, SKLAD sheds and BAK tanks stand in
    # every village: not targets.)
    (r"^TEC_|^GRADIR|^KORPUS_ATOM", "power"),
    (r"^TOPLIVO|^HIM_BAK_BIG|^TUAPSE_(PETROLEUM|DEOILER|TOWER)|^MBY_TANK|CHEMICAL_TANK", "fuel"),
    (r"^KAZARMA", "allycamp"),
    (r"^AVIASHTAB", "commandcenter"),
    (r"^VOKZ|^VOK_SIM|^R_VOK|^MORVOK|^PRICHAL|^PIER_0|^F_SKLAD|^UKRYTIE", "ware"),
    (r"^TELE_BASH|^RLS-|^LOKATOR|^RSP-\d|ETISALAT", "comms"),
    (r"^CEH_", "factory"),
    # Persian Gulf (type survey 2026-12-29): substations and power houses, the Minab dam
    (r"^POWER_TRANS_HUB|^POWERHOUSE$|_DAM$", "power"),
    (r"UNDEGRAUND_SHELTER", "ammo"),
    # Sinai unique landmarks (SuezUnique / CairoUnique): canal bridges and the Cairo TV centre
    (r"PONTOON_BRIDGE|EL_FERDAN_BRIDGE", "bridge"),  # (caught by the bridge rule above too)
    (r"^TV_CENTER_0\d$", "comms"),
    # power grid: substations / power hubs, power plants, cooling towers (Retribution: power,
    # an IADS node with advanced_iads)
    (r"POWER_HUB|POWERPLANT|POWER_?PLANT|POWER_?STATION|POWER_TRANS_STATION|SUBSTATION|COOLING_TOWER|"
     r"KRAFTWERK|BOILER_HOUSE|TRANSFORMER|TURBINE|GENERATOR", "power"),
    (r"FUEL_STORAGE|FUEL_TANK|REFINER|OIL_TANK|PETROL|GAS_HOLDER|GASHOLDER|TANK_FARM|STORAGE_TANK|"
     r"LIQ_TANK|AIRBASE_TBILISI_TANK", "fuel"),
    (r"DERRICK|PUMPJACK|OIL_RIG|OIL_PUMP", "derrick"),
    (r"BUNKER|AMMO|MUNITION|ARSENAL|MAGAZIN|IGLOO", "ammo"),  # BUNKERHILL (Syria) too
    (r"RADIO_TOWER|RADIO_TV|TV_TOWER|FUNKTURM|TRANSMITTER|NDB_RADIO|NDB_HIGH_TOWER|ANTENNA|TOWER_FRG|"
     r"LATTICE_TOWER|RSP-10|RSP_|TELECOM|BROADCAST|RELAY|VOR_DME", "comms"),
    (r"KASERNE|MILITARY_BUILDING|HEADQUARTER|_HQ|HQ_|COMMAND|MINISTRY|TOWN_HALL|CITY_HALL|GOVERN|^KDP|"
     r"CG_BUILDING|ARMY_OFFICE", "commandcenter"),  # ARMY_OFFICE_*: Sinai army bases (survey 2026-12-04)
    (r"INDUSTRIAL_|INDUSTRIAL$|CAR_PLANT|MINING_FACTORY|COALMINE|FACTORY|STEEL|CEMENT|FOUNDRY|KOMBINAT|"
     r"COMPRESSOR|CHIMNEY|WORKS|CONCORD_FACIL", "factory"),
    (r"STOCK|TRAIN_DEPOT|RAILWAY_ROOFING|RW_STATION_EU_BIG|PORT_HANGAR|WAREHOUSE|TANK_HANGAR|TANKCOVER|"
     r"HANGAR_MILLITARY|HUNGAR_|HANGARCOVERED|HANGAR_COVER|ELEVATOR|GANTRY|DEPOT|WORKSHOP|RAILSTATION", "ware"),
    (r"BARRACK", "allycamp"),
]
#: buildings that make a MILITARY BASE (barracks, HQs, military hangars, tank covers, bunkers,
#: airbase tanks/towers/radars, helipads): `scenery.py bases` clusters them into bases
MILITARY_RX = re.compile(
    r"KASERNE|MILITARY_BUILDING|MILITARY_TOWER|BARRACK|TANK_HANGAR|HANGAR_MILLITARY|TANKCOVER|BUNKER|"
    r"HUNGAR_|HANGARCOVERED|HANGAR_COVER|AIRBASE_TBILISI_TANK|AIRFIELDS_BUILDING|SOCK_MILITARY|^KDP|RSP-10|RSP_|"
    r"HELIPORT|CG_BUILDING|NDB_RADIO_MILITARY|NDB_HIGH_TOWER|RADAR_ANTENNA|AIRBASE_ANTENNA|US_AFB_|"
    r"MINISTRY_DEFENSE|GATE_USSR|CHECKPOINT|"
    # Sinai (survey 2026-12-04): army offices, army fuel tanks and SAM mounds mark its army bases
    r"ARMY_OFFICE|ARMY_FUEL_TANK|SAM_MOUND|"
    # Caucasus (2026-12-29): barracks, air-force HQs, aircraft shelters, radars
    r"^KAZARMA|^AVIASHTAB|^UKRYTIE|^RLS-|^RSP-\d")


#: military-looking pieces that are scattered everywhere (small bunkers): never base-makers
NOT_BASE_RX = re.compile(r"BUNKER_SMALL|_CRASH|AIRBASE_TBILISI_TANK|US_AFB_LIQ_TANK|HUNGAR_0(42|23|36|41)|"
                         r"US_AFB_HUNGAR_0[59]|US_AFB_BUILDING_1[67]")
# ^ Syria reuses these airbase tanks / hangar models all over towns and industry (10,000s): targets, not
#   base markers. Its bases show AIRFIELDS_BUILDING_*, BUNKERHILL, HANGARCOVERED*, HANGAR_COVER*, KDP, RSP.
#   Persian Gulf (2026-12-29) does the same with US_AFB_HUNGAR_05/09 and US_AFB_BUILDING_16 (20,000 in
#   the Emirates' industrial zones: 809 "army bases" before this line).


#: map objects that are bridges (the converter's runtime reads the same words: rc_logistics isBridge)
BRIDGE_RX = re.compile(r"(?<!TELE)BRIDGE|^MOST|^MST|MOSTIK", re.I)
#: rail stations and depots: the rail-yard target set
RAIL_RX = re.compile(r"TRAIN_DEPOT|RAILWAY_ROOFING|RAILWAY_STATION|RW_STATION|RAILSTATION|^VOKZ|^VOK_SIM|^R_VOK", re.I)
#: ports: piers, port cranes and hangars
PORT_RX = re.compile(r"PORT_HANGAR|PORT_CRANE|CARGO_CRANE|MBY_CRANE|^PIER_0|^PRICHAL|^MORVOK", re.I)


def is_bridge(type_name: str) -> bool:
    return bool(BRIDGE_RX.search(str(type_name)))


def is_military(type_name: str) -> bool:
    t = type_name.upper()
    return bool(MILITARY_RX.search(t)) and not NOT_BASE_RX.search(t)


#: Lua plain substrings (lower case) for the dump: everything any category above wants;
#: DUMP_EXCLUDE drops the not-a-target look-alikes before anything is written.
DEFAULT_MATCH = ["power_hub", "powerplant", "power_station", "powerstation", "substation", "cooling_tower",
                 "kraftwerk", "boiler_house", "transformer", "turbine", "generator", "fuel_storage", "fuel_tank",
                 "refiner", "oil_tank", "gas_holder", "storage_tank", "derrick", "pumpjack", "bunker", "ammo",
                 "arsenal", "radio_tower", "tv_tower", "funkturm", "transmitter", "ndb_radio", "antenna", "tower_frg",
                 "lattice_tower", "rsp-10", "kaserne", "military_building", "headquarter", "command", "industrial_",
                 "car_plant", "mining_factory", "coalmine", "factory", "steel", "cement", "stock", "train_depot",
                 "railway_roofing", "rw_station_eu_big", "port_hangar", "warehouse", "tank_hangar", "tankcover",
                 "hangar_millitary", "elevator", "barrack", "workshop",
                 # Syria and military-base pieces (training survey 2026-12-01)
                 "power_plant", "power_trans_station", "radio_tv", "ndb_high_tower", "vor_dme", "liq_tank",
                 "concord_facil", "ministry", "hungar_", "hangarcovered", "hangar_cover", "bunkerhill",
                 "airbase_tbilisi_tank", "airfields_building", "sock_military", "kdp", "rsp", "radar",
                 "heliport", "cg_building", "us_afb", "military", "checkpoint", "gate_ussr", "railstation",
                 # airfield-native targets (scenery.py airfield)
                 "fire_station", "safshungar", "hangar", "air_base_tower", "igloo",
                 # Sinai army bases and landmarks (survey 2026-12-04)
                 "army_office", "sam_mound", "pontoon_bridge", "el_ferdan", "tv_center", "national_party",
                 # bridges and rail yards as targets (ideas Doc 2026-12-29: real bridges, not placeholder
                 # factories); "most" is the Russian-named bridges' word, as the runtime reads it
                 "bridge", "most", "mst", "railway_station", "rw_station", "vokz", "vok_", "depo",
                 # ports and refineries (target sets)
                 "port_crane", "cargo_crane", "mby_crane", "pier_", "prichal", "refinery",
                 # Caucasus (Russian model names, type survey 2026-12-29): TEC power plants, cooling
                 # towers, factory halls (tseh), barracks, air HQs, fuel / chemical tanks, the Tuapse
                 # refinery, TV towers, radars, shelters
                 "tec_", "gradir", "korpus_atom", "ceh_", "kazarma", "aviashtab", "toplivo", "him_bak_big",
                 "tuapse_petroleum", "tuapse_deoiler", "tuapse_tower", "tele_bash", "rls-", "lokator", "rsp-",
                 "ukrytie", "f_sklad",
                 # Persian Gulf (type survey 2026-12-29): substations, power houses, refinery / chemical
                 # tanks, chimneys, the Minab dam, the Etisalat tower, shelters
                 "power_trans_hub", "powerhouse", "mby_tank", "chemical_tank", "chimney", "_dam",
                 "etisalat", "control_tower", "afb_tower", "shelter"]
DUMP_EXCLUDE = ["telebridge", "helicopter_crane", "constr_crane", "power_trans_line", "tbilisi_block", "booth", "industrial_garage", "industrial_container", "gaz_station", "gas_station", "_crash",
                "airbase_warehouse_01", "airbase_airport_tbilisi_hangar", "granary", "helipad_omni"]

LUA = r"""-- Infrastructure building dump for __MAP__ (retribution-campaign-maker scenery.py)
-- Fast: 10 km squares, as many per frame as an object budget allows; each scenery TYPE is
-- matched once (cached), so houses/trees/fences cost one table lookup each. Writes every
-- infrastructure building (power, fuel, industry, depots, barracks, comms...) to dcs.log as
--   SCNDUMP <id> <type> <lat> <lon> <length_m> <width_m> <height_m>
-- and SCNDUMP_DONE <n> at the end. env.info only. Keep the mission running (not paused).
local patterns = { __PATTERNS__ }
local exclude = { __EXCLUDE__ }
local x0, x1, z0, z1, step = __X0__, __X1__, __Z0__, __Z1__, 10000
local BUDGET = 200000
local cells = { __CELLS__ }
if #cells == 0 then
  for x = x0, x1 - 1, step do for z = z0, z1 - 1, step do cells[#cells + 1] = { x = x, z = z, s = step } end end
end
local n, isMatch, done, i, visited, lastPct = 0, {}, {}, 0, 0, -10
local find, lower, fmt = string.find, string.lower, string.format
local function classify(t)
  local l = lower(t)
  for _, p in ipairs(exclude) do if find(l, p, 1, true) then return false end end
  for _, p in ipairs(patterns) do if find(l, p, 1, true) then return true end end
  return false
end
local function found(o)
  visited = visited + 1
  local ok, t = pcall(o.getTypeName, o)
  if not ok or not t then return true end
  local m = isMatch[t]
  if m == nil then m = classify(t); isMatch[t] = m end
  if m then
    local okn, id = pcall(o.getName, o)
    id = (okn and id) or "?"
    if not done[id] then
      done[id] = true
      local lat, lon = coord.LOtoLL(o:getPoint())
      local L, W, H = 0, 0, 0
      local okd, d = pcall(o.getDesc, o)
      if okd and d and d.box then
        L = d.box.max.x - d.box.min.x; W = d.box.max.z - d.box.min.z; H = d.box.max.y - d.box.min.y
      end
      env.info(fmt("SCNDUMP %s %s %.6f %.6f %.0f %.0f %.0f", tostring(id), string.gsub(t, "%s", "_"), lat, lon, L, W, H))
      n = n + 1
    end
  end
  return true
end
local function work()
  visited = 0
  while visited < BUDGET do
    i = i + 1
    local c = cells[i]
    if not c then
      env.info("SCNDUMP_DONE " .. n)
      trigger.action.outText("Building dump done: " .. n .. " buildings (see dcs.log)", 30)
      return nil
    end
    pcall(world.searchObjects, Object.Category.SCENERY, { id = world.VolumeType.BOX, params = {
      min = { x = c.x, y = -500, z = c.z }, max = { x = c.x + c.s, y = 6000, z = c.z + c.s } } }, found)
  end
  local pct = math.floor(i * 100 / #cells)
  if pct >= lastPct + 10 then lastPct = pct; trigger.action.outText("Building dump: " .. pct .. " %", 3) end
  return timer.getTime() + 0.01
end
env.info("SCNDUMP_START __MAP__ " .. #cells .. " squares")
trigger.action.outText("Building dump started (" .. #cells .. " squares)", 5)
timer.scheduleFunction(work, nil, timer.getTime() + 0.5)
"""


def map_folder(theater: str) -> str:
    from overlay import TERRAIN_FOLDER

    return TERRAIN_FOLDER[_ret.theater_key(theater)]


def data_file(theater: str) -> Path:
    return DATA / f"{map_folder(theater)}.json"


def category_of(type_name: str) -> str:
    t = type_name.upper()
    for rx, cat in CATEGORY_RULES:
        if re.search(rx, t):
            return cat
    return ""


_LOADED: dict[str, tuple[tuple, list[dict[str, Any]]]] = {}


def load(theater: str) -> list[dict[str, Any]]:
    """The map's building dump, parsed once per process (the file is tens of MB and the builder
    asks once per scenery objective); read again when the file changes (a new `import`).
    Buildings that belong to one of DCS's prepared SAM sites carry `sam_site: True`: a SAM
    battery's shelters and huts, which are no ammo depot and no barracks."""
    import sam_emplacements

    f = data_file(theater)
    if not f.is_file():
        return []
    e = sam_emplacements.DATA / f.name
    key, sig = str(f), tuple((s.st_size, s.st_mtime_ns) for s in (p.stat() for p in (f, e) if p.is_file()))
    hit = _LOADED.get(key)
    if hit is None or hit[0] != sig:
        rows = json.loads(f.read_text(encoding="utf-8"))["buildings"]
        on_site = sam_emplacements.site_buildings(theater, rows)
        for b in rows:
            if str(b["id"]) in on_site:
                b["sam_site"] = True
        hit = (sig, rows)
        _LOADED[key] = hit
    return hit[1]


def km(a: float, b: float, c: float, d: float) -> float:
    return math.hypot((a - c) * 110.6, (b - d) * 111.3 * math.cos(math.radians(a)))


def spec_area(spec_path: Path, margin_km: float = 40) -> tuple[str, tuple[float, float, float, float]]:
    """theater, (south, west, north, east) around every base and lat/lon objective of a spec."""
    import yaml

    spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    theater = spec["campaign"]["theater"]
    aps = {a["name"]: a for a in airport_cache.load(theater)}
    pts = []
    for a in spec.get("airfields", []):
        ap = aps.get(str(a["airport"]))
        if ap:
            pts.append((ap["lat"], ap["lon"]))
    for group in ("fobs", "objectives"):
        for o in spec.get(group, []):
            at = o.get("at")
            if isinstance(at, (list, tuple)):
                pts.append((float(at[0]), float(at[1])))
            elif isinstance(at, dict) and "lat" in at:
                pts.append((float(at["lat"]), float(at["lon"])))
    if not pts:
        sys.exit(f"{spec_path}: no positions found")
    la = [p[0] for p in pts]
    lo = [p[1] for p in pts]
    dla = margin_km / 110.6
    dlo = margin_km / (111.3 * math.cos(math.radians(sum(la) / len(la))))
    return theater, (min(la) - dla, min(lo) - dlo, max(la) + dla, max(lo) + dlo)


# ------------------------------------------------------------------- commands
def map_box(theater: str, margin_km: float) -> tuple[int, int, int, int]:
    """Whole-map dump box in DCS metres (x0, x1, z0, z1, on 10 km squares): every airfield of the
    map plus margin_km. Straight from the airfields' own DCS x / z (data/airports): no
    projection, so it needs no pydcs (the cloud computer can write a map's dump)."""
    aps = airport_cache.load(theater)
    if not aps:
        sys.exit(f"no airfield data for {theater} (data/airports)")
    m = margin_km * 1000
    return (math.floor((min(p["x"] for p in aps) - m) / 10000) * 10000,
            math.ceil((max(p["x"] for p in aps) + m) / 10000) * 10000,
            math.floor((min(p["y"] for p in aps) - m) / 10000) * 10000,
            math.ceil((max(p["y"] for p in aps) + m) / 10000) * 10000)


def dump_box(a) -> tuple[str, tuple[int, int, int, int]]:
    """(theater, box) for --spec (its area + margin) or --bbox S W N E, through the map's
    projection (pydcs)."""
    import dcs_charts
    from dcs.mapping import LatLng, Point

    if a.spec:
        theater, (s, w, n, e) = spec_area(Path(a.spec), a.margin_km)
    else:
        theater = a.theater
        s, w, n, e = a.bbox
    lt = dcs_charts.LiteTerrain(theater)  # projection only: no terrain load
    corners = [Point.from_latlng(LatLng(la, lo), lt) for la in (s, n) for lo in (w, e)]
    return theater, (math.floor(min(p.x for p in corners) / 10000) * 10000,
                     math.ceil(max(p.x for p in corners) / 10000) * 10000,
                     math.floor(min(p.y for p in corners) / 10000) * 10000,
                     math.ceil(max(p.y for p in corners) / 10000) * 10000)


def types_script(theater: str, box: tuple[int, int, int, int]) -> str:
    x0, x1, z0, z1 = box
    return (TYPES_LUA.replace("__MAP__", map_folder(theater)).replace("__X0__", str(x0)).replace("__X1__", str(x1))
            .replace("__Z0__", str(z0)).replace("__Z1__", str(z1)).replace("__CELLS__", ""))


def cmd_lua(a) -> None:

    if a.spec or a.bbox:
        theater, (x0, x1, z0, z1) = dump_box(a)
    else:
        theater = a.theater
        if not theater:
            sys.exit("give THEATER (or --spec)")
        x0, x1, z0, z1 = map_box(theater, a.margin_km)
    pats = a.match.split(",") if a.match else DEFAULT_MATCH
    text = (LUA.replace("__MAP__", map_folder(theater)).replace("__X0__", str(x0)).replace("__X1__", str(x1))
            .replace("__Z0__", str(z0)).replace("__Z1__", str(z1)).replace("__CELLS__", "")
            .replace("__PATTERNS__", ", ".join(f'"{p.lower()}"' for p in pats))
            .replace("__EXCLUDE__", ", ".join(f'"{p}"' for p in DUMP_EXCLUDE)))
    out = Path(a.out) if a.out else DATA / f"dump_{map_folder(theater)}.lua"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    extra = []
    if a.with_types:  # a new map: learn every building name in the same flight
        tl = out.with_name(f"types_{map_folder(theater)}.lua")
        tl.write_text(types_script(theater, (x0, x1, z0, z1)), encoding="utf-8")
        extra.append(tl)
        print(f"Wrote {tl} (type survey of the same area: `scenery.py types {theater} --read` after the flight)")
    _write_miz(a, theater, out, extra)
    cells = (x1 - x0) // 10000 * ((z1 - z0) // 10000)
    print(f"Wrote {out}\n{cells} squares of 10 km ({(x1 - x0) / 1000:.0f} x {(z1 - z0) / 1000:.0f} km). Mission editor: "
          f"new mission on {theater}, TRIGGERS: MISSION START -> DO SCRIPT FILE -> this file; fly (not paused) until "
          f"'Building dump done', then `scenery.py import {theater}`.")



def map_block(text: str, tag: str, map_name: str) -> str:
    """The log text of the LAST `<tag>_START <map>` run up to its `<tag>_DONE` (one DCS
    session can hold dumps of several maps; only this map's latest run counts)."""
    k = text.rfind(f"{tag}_START {map_name}")
    if k < 0:
        return ""
    e = text.find(f"{tag}_DONE", k)
    return text[k:] if e < 0 else text[k:text.find("\n", e) + 1 or len(text)]


def cmd_import(a) -> None:
    log = Path(a.log) if a.log else Path.home() / "Saved Games" / "DCS" / "Logs" / "dcs.log"
    text = map_block(log.read_text(encoding="utf-8", errors="replace"), "SCNDUMP", map_folder(a.theater))
    rows = re.findall(r"SCNDUMP (\S+) (\S+) (-?[\d.]+) (-?[\d.]+) (\d+) (\d+) (\d+)", text)
    if not rows:
        sys.exit(f"no SCNDUMP run for {map_folder(a.theater)} in {log} (run the `lua` script in DCS first)")
    old = {} if a.replace else {b["id"]: b for b in load(a.theater)}
    for oid, t, la, lo, L, W, H in rows:
        t = t.upper()
        if t.endswith("_CRASH") or any(x in t.lower() for x in DUMP_EXCLUDE):
            continue  # a destroyed model, or a not-a-target look-alike an older dump wrote
        old[oid] = {"id": oid, "type": t, "lat": round(float(la), 6), "lon": round(float(lo), 6),
                    "l": int(L), "w": int(W), "h": int(H), "category": category_of(t),
                    "military": is_military(t)}
    out = sorted(old.values(), key=lambda b: (b["category"] or "~", b["lat"]))
    DATA.mkdir(parents=True, exist_ok=True)
    data_file(a.theater).write_text(json.dumps({"theater": a.theater, "source": str(log), "buildings": out},
                                               indent=0), encoding="utf-8")
    by_cat: dict[str, int] = {}
    by_type: dict[str, int] = {}
    for b in out:
        by_cat[b["category"] or "(none)"] = by_cat.get(b["category"] or "(none)", 0) + 1
        by_type[b["type"]] = by_type.get(b["type"], 0) + 1
    print(f"{len(rows)} dump lines -> {len(out)} buildings in {data_file(a.theater)}")
    print("by category:", ", ".join(f"{k} {v}" for k, v in sorted(by_cat.items(), key=lambda x: -x[1])))
    print("types (count, category) - add rules to CATEGORY_RULES for useful '(none)' types:")
    for t, k in sorted(by_type.items(), key=lambda x: -x[1])[:120]:
        print(f"  {k:6}  {t:40} {category_of(t) or '(none)'}")


def nearby(theater: str, lat: float, lon: float, radius_km: float, category: Optional[str] = None,
           types: Optional[list[str]] = None, sam_sites: bool = False) -> list[tuple[float, dict]]:
    """(km, building) within radius_km, nearest first. The buildings of DCS's prepared SAM sites
    are left out unless sam_sites (they are in the way, but they are nobody's target or barracks)."""
    out = []
    # a cheap lat/lon box first (km() is never less than either box distance), then the type regexes
    dlat = radius_km / 110.6 + 1e-9
    dlon = radius_km / (111.3 * max(1e-6, math.cos(math.radians(lat)))) + 1e-9
    rxs = [re.compile(t, re.I) for t in types] if types else None
    for b in load(theater):
        if category and b["category"] != category:
            continue
        if b.get("sam_site") and not sam_sites:
            continue
        if abs(b["lat"] - lat) > dlat or abs(b["lon"] - lon) > dlon:
            continue
        if rxs and not any(r.search(b["type"]) for r in rxs):
            continue
        d = km(lat, lon, b["lat"], b["lon"])
        if d <= radius_km:
            out.append((d, b))
    return sorted(out, key=lambda x: x[0])


def cmd_find(a) -> None:
    if not load(a.theater):
        sys.exit(f"no building data for {a.theater}: run `scenery.py lua` in DCS, then `import`")
    rows = nearby(a.theater, a.lat, a.lon, a.km, a.category, sam_sites=True)
    if not rows:
        print("nothing within", a.km, "km")
        return
    for d, b in rows[:a.limit]:
        print(f"  {d:5.2f} km  {b['category'] or '-':13} {b['type']:36} [{b['lat']:.5f}, {b['lon']:.5f}] "
              f"{b['l']}x{b['w']}x{b['h']} m  id {b['id']}"
              + ("  PREPARED SAM SITE: for a SAM, not a target" if b.get("sam_site") else ""))


def choose_buildings(theater: str, o: dict, center: tuple[float, float]) -> list[dict]:
    """The buildings a `type: scenery` objective gets (see spec-format.md)."""
    cat = str(o.get("category", "")).lower()
    explicit = o.get("buildings", "auto")
    if isinstance(explicit, list):
        out = []
        for k, p in enumerate(explicit):
            if isinstance(p, dict):
                out.append({"id": str(p.get("id", "")), "type": p.get("type", "manual"), "lat": float(p["lat"]),
                            "lon": float(p["lon"]), "l": p.get("l", 20), "w": p.get("w", 20), "h": 0})
            else:
                out.append({"id": "", "type": "manual", "lat": float(p[0]), "lon": float(p[1]), "l": 20, "w": 20,
                            "h": 0})
        return out
    radius = float(o.get("radius_m", 500)) / 1000
    types = o.get("types")
    # one compound, one target (ideas Doc 2026-12-29): `categories: [fuel, factory]` takes the
    # buildings of every category listed (a refinery's tanks AND its sheds), `category:` names it
    cats = [str(c).lower() for c in (o.get("categories") or [])] or [cat]

    def look(sam_sites=False):
        if types:
            return nearby(theater, center[0], center[1], radius, None, types, sam_sites=sam_sites)
        got = [r for c in cats for r in nearby(theater, center[0], center[1], radius, c, None, sam_sites=sam_sites)]
        return sorted(got, key=lambda r: r[0])

    # a prepared SAM site's shelters only when nothing else is there (a spec written before
    # 2026-12-28; the builder warns about it)
    rows = look() or look(sam_sites=True)
    # size 0 = unknown (DCS gives scenery no bounding box): keep those
    rows = [r for r in rows if not (r[1]["l"] and r[1]["w"]) or r[1]["l"] * r[1]["w"] >= float(o.get("min_area_m2", 60))]
    return [b for _, b in rows[: int(o.get("max_buildings", 6))]]


def cmd_pick(a) -> None:
    import yaml

    spec = yaml.safe_load(Path(a.spec).read_text(encoding="utf-8"))
    theater = spec["campaign"]["theater"]
    for o in spec.get("objectives", []):
        if str(o.get("type")).lower() != "scenery":
            continue
        at = o["at"]
        if not isinstance(at, (list, tuple)):
            at = (at["lat"], at["lon"]) if "lat" in at else None
        if at is None:
            print(f"{o.get('name')}: give `at` as [lat, lon] for scenery objectives")
            continue
        got = choose_buildings(theater, o, (float(at[0]), float(at[1])))
        print(f"{o.get('name')} ({o.get('category')}): {len(got)} building(s)")
        for b in got:
            print(f"    {b['type']:36} [{b['lat']:.5f}, {b['lon']:.5f}] {b['l']}x{b['w']} m id {b['id']}")


def sites(theater: str, link_m: float = 250.0, categories: Optional[set] = None) -> list[dict[str, Any]]:
    """Buildings of one category within link_m of each other, grouped into target sites:
    [{category, lat, lon, buildings: [...], types: {type: n}}], biggest first. Not the shelters
    of DCS's prepared SAM sites (Syria's 23 S-75 sites used to come out as "Ammo Bunkers")."""
    rows = [b for b in load(theater) if b["category"] and not b.get("sam_site")
            and (categories is None or b["category"] in categories)]
    by_cat: dict[str, list] = {}
    for b in rows:
        by_cat.setdefault(b["category"], []).append(b)
    out = []
    for cat, bs in by_cat.items():
        cell: dict[tuple[int, int], list[int]] = {}
        for k, b in enumerate(bs):
            cell.setdefault((int(b["lat"] * 200), int(b["lon"] * 120)), []).append(k)
        seen = [False] * len(bs)
        for k in range(len(bs)):
            if seen[k]:
                continue
            seen[k] = True
            group, todo = [k], [k]
            while todo:
                q = bs[todo.pop()]
                ci, cj = int(q["lat"] * 200), int(q["lon"] * 120)
                for di in (-1, 0, 1):
                    for dj in (-1, 0, 1):
                        for m in cell.get((ci + di, cj + dj), []):
                            if not seen[m] and km(q["lat"], q["lon"], bs[m]["lat"], bs[m]["lon"]) * 1000 <= link_m:
                                seen[m] = True
                                group.append(m)
                                todo.append(m)
            g = [bs[m] for m in group]
            types: dict[str, int] = {}
            for b in g:
                types[b["type"]] = types.get(b["type"], 0) + 1
            out.append({"category": cat, "lat": sum(b["lat"] for b in g) / len(g),
                        "lon": sum(b["lon"] for b in g) / len(g), "buildings": g, "types": types})
    out.sort(key=lambda x: -len(x["buildings"]))
    return out


#: compound priority: a site with buildings of several categories is named for the first of these
COMPOUND_RANK = ("power", "fuel", "commandcenter", "ammo", "comms", "factory", "ware", "allycamp", "derrick", "oil")


def compounds(theater: str, link_m: float = 250.0, categories: Optional[set] = None) -> list[dict[str, Any]]:
    """Target sites across categories (ideas Doc 2026-12-29, "one compound, one target"): every
    categorised building within link_m of another is one compound, whatever its category, so a
    refinery's tanks and its sheds are ONE target, not a "Fuel Depot" and a "Works" 70-300 m apart
    (Ramtha: Jiza, Ghouta East, As-Samra, Hallabat). Bridges stay out (they are their own targets).
    Each: {category (the main one, COMPOUND_RANK by building count), categories, lat, lon,
    buildings, types}, biggest first."""
    rows = [b for b in load(theater) if b["category"] and b["category"] != "bridge" and not b.get("sam_site")]
    merged = sites_of(rows, link_m)
    out = []
    for st in merged:
        counts: dict[str, int] = {}
        for b in st["buildings"]:
            counts[b["category"]] = counts.get(b["category"], 0) + 1
        # the main category: the highest-ranked one that has enough buildings to count alone
        main = next((c for c in COMPOUND_RANK if counts.get(c, 0) >= CAT_MIN.get(c, 2)), None) or \
            max(counts, key=lambda c: counts[c])
        if categories and main not in categories:
            continue
        out.append(dict(st, category=main, categories=sorted(counts, key=lambda c: -counts[c])))
    return out


def sites_of(rows: list[dict], link_m: float) -> list[dict[str, Any]]:
    """Buildings chained within link_m of each other, as sites (any categories)."""
    cell: dict[tuple[int, int], list[int]] = {}
    for k, b in enumerate(rows):
        cell.setdefault((int(b["lat"] * 200), int(b["lon"] * 120)), []).append(k)
    seen = [False] * len(rows)
    out = []
    for k in range(len(rows)):
        if seen[k]:
            continue
        seen[k] = True
        group, todo = [k], [k]
        while todo:
            q = rows[todo.pop()]
            ci, cj = int(q["lat"] * 200), int(q["lon"] * 120)
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    for m in cell.get((ci + di, cj + dj), []):
                        if not seen[m] and km(q["lat"], q["lon"], rows[m]["lat"], rows[m]["lon"]) * 1000 <= link_m:
                            seen[m] = True
                            group.append(m)
                            todo.append(m)
        g = [rows[m] for m in group]
        types: dict[str, int] = {}
        for b in g:
            types[b["type"]] = types.get(b["type"], 0) + 1
        out.append({"lat": sum(b["lat"] for b in g) / len(g), "lon": sum(b["lon"] for b in g) / len(g),
                    "buildings": g, "types": types})
    out.sort(key=lambda x: -len(x["buildings"]))
    return out


#: least buildings for a site to count, per category (single industrial sheds and small
#: bunkers are in every village; one power hub is a real substation)
CAT_MIN = {"factory": 6, "ware": 3, "allycamp": 4, "ammo": 3, "commandcenter": 2, "power": 1, "fuel": 1,
           "comms": 1, "derrick": 2, "bridge": 1}
#: one-building targets are only for IADS nodes (ideas Doc: "one bomb ends them"): power and comms
SINGLE_OK = {"power", "comms", "bridge"}
#: suggestion order per base
CAT_RANK = {"power": 0, "fuel": 1, "commandcenter": 2, "ammo": 3, "factory": 4, "ware": 5, "comms": 6,
            "allycamp": 7, "derrick": 8, "bridge": 9}
#: what a site of each category is called in a suggested objective name
CAT_LABEL = {"power": "Power", "fuel": "Fuel Depot", "factory": "Industry", "ware": "Depot", "ammo": "Ammo Bunkers",
             "comms": "Comms", "commandcenter": "HQ/Barracks", "allycamp": "Camp", "derrick": "Oil Field",
             "bridge": "Bridge"}


def cmd_suggest(a) -> None:
    """Target sites from the map's own buildings around each base of a spec, as objective
    lines to paste, plus power sites to link to each SAM/EWR (advanced_iads)."""
    import yaml

    spec = yaml.safe_load(Path(a.spec).read_text(encoding="utf-8"))
    theater = spec["campaign"]["theater"]
    if not load(theater):
        sys.exit(f"no building data for {theater}: run `scenery.py lua {theater}` in DCS, then `import`")
    aps = {x["name"]: x for x in airport_cache.load(theater)}
    bases: dict[str, tuple[float, float, str]] = {}
    for b in spec.get("airfields", []):
        ap = aps.get(str(b["airport"]))
        if ap:
            bases[ap["name"]] = (ap["lat"], ap["lon"], str(b["side"]))
    for f in spec.get("fobs", []):
        at = f.get("at")
        if isinstance(at, (list, tuple)):
            bases[f["name"]] = (float(at[0]), float(at[1]), str(f["side"]))
    cats = set(a.categories.split(",")) if a.categories else None
    allsites = sites(theater, a.link_m, cats)

    def owner(la, lo):
        best = min(bases.items(), key=lambda kv: km(la, lo, kv[1][0], kv[1][1]))
        return best[0], best[1][2], km(la, lo, best[1][0], best[1][1])

    print(f"# {len(allsites)} target sites on {theater} ({sum(len(x['buildings']) for x in allsites)} buildings); "
          f"within {a.km:g} km of a base, {a.per_base} per base, biggest first")
    per: dict[str, list] = {}
    for st in allsites:
        name, side, d = owner(st["lat"], st["lon"])
        need = a.min_buildings if a.min_buildings else CAT_MIN.get(st["category"], 2)
        if d <= a.km and len(st["buildings"]) >= need:
            per.setdefault(name, []).append((st, side, d))
    for lst in per.values():  # per base: the most valuable kinds first, then the biggest
        lst.sort(key=lambda t: (CAT_RANK.get(t[0]["category"], 9), -len(t[0]["buildings"])))
    for name, lst in per.items():
        print(f"\n# --- {name} ({bases[name][2]})")
        for st, side, d in lst[:a.per_base]:
            label = CAT_LABEL.get(st["category"], st["category"])
            top = ", ".join(f"{t} x{n}" for t, n in sorted(st["types"].items(), key=lambda x: -x[1])[:3])
            r = max(150, min(800, int(max(km(st["lat"], st["lon"], b["lat"], b["lon"]) for b in st["buildings"]) * 1000)
                             + 80))
            print(f"- {{type: scenery, category: {st['category']}, name: {name} {label} {len(st['buildings'])}, "
                  f"side: {side}, at: [{st['lat']:.5f}, {st['lon']:.5f}], radius_m: {r}, max_buildings: "
                  f"{min(8, len(st['buildings']))}}}   # {d:.1f} km; {top}")
    # real military bases near each campaign base (scenery.py bases): FOB sites (`military: true`)
    # and HQ / hangar / bunker targets
    mf = DATA / f"military_{map_folder(theater)}.json"
    mil = json.loads(mf.read_text(encoding="utf-8"))["bases"] if mf.is_file() else []
    if mil:
        print(f"\n# Military bases (scenery.py bases) within {a.km:g} km: real places for FOBs (`military: true`) "
              "and for HQ/hangar/bunker targets")
        for name, (bl, bo, side) in bases.items():
            near = sorted(((km(bl, bo, m["lat"], m["lon"]), m) for m in mil if m["kind"] == "army base"),
                          key=lambda t: t[0])
            near = [(d, m) for d, m in near if d <= a.km and owner(m["lat"], m["lon"])[0] == name][:3]
            for d, m in near:
                top = ", ".join(f"{t} x{n}" for t, n in sorted(m["types"].items(), key=lambda x: -x[1])[:3])
                print(f"#   {name} ({side}): army base [{m['lat']:.5f}, {m['lon']:.5f}] {d:.1f} km, "
                      f"{m['buildings']} bldgs, r {m['radius_m']} m: {top}")
    if not mil:
        print(f"\n# (no military base list yet: `scenery.py bases {theater}`)")
    # power grid: the nearest power site to each SAM / EWR objective
    power = [x for x in allsites if x["category"] == "power"]
    def at_ll(at):
        if isinstance(at, (list, tuple)):
            return float(at[0]), float(at[1])
        if isinstance(at, dict) and "lat" in at:
            return float(at["lat"]), float(at["lon"])
        if isinstance(at, dict) and at.get("near") in bases:
            bl, bo, _ = bases[at["near"]]
            k, br = float(at.get("km", 3)), math.radians(float(at.get("bearing", 0)))
            return bl + k * math.cos(br) / 110.6, bo + k * math.sin(br) / (111.3 * math.cos(math.radians(bl)))
        return None

    sams = []
    for o in spec.get("objectives", []):
        if str(o.get("type", "")).lower() in ("lorad", "lorad_west", "merad", "merad_west", "ewr"):
            ll = at_ll(o.get("at"))
            if ll:
                sams.append(dict(o, at=[ll[0], ll[1]]))
    if power and sams:
        print("\n# Power grid (advanced_iads): nearest power site per SAM/EWR - add the power objective above "
              "and `iads: [<its name>]` on the SAM")
        for o in sams:
            la, lo = float(o["at"][0]), float(o["at"][1])
            p = min(power, key=lambda x: km(la, lo, x["lat"], x["lon"]))
            d = km(la, lo, p["lat"], p["lon"])
            if d <= a.power_km:
                print(f"#   {o['name']}: power site [{p['lat']:.5f}, {p['lon']:.5f}] {d:.1f} km "
                      f"({', '.join(sorted(p['types']))})")


TYPES_LUA = r"""-- Scenery type survey for __MAP__ (retribution-campaign-maker scenery.py types): every scenery
-- TYPE in the area, how many, and one example position, to learn the map's building names.
-- Writes SCNTYPE <type> <count> <lat> <lon> lines and SCNTYPE_DONE <types> to dcs.log. Fast:
-- one table lookup per object. Keep the mission running (not paused).
local x0, x1, z0, z1, step = __X0__, __X1__, __Z0__, __Z1__, 10000
local BUDGET = 250000
local cells = { __CELLS__ }
if #cells == 0 then
  for x = x0, x1 - 1, step do for z = z0, z1 - 1, step do cells[#cells + 1] = { x = x, z = z, s = step } end end
end
local cnt, first, i, visited = {}, {}, 0, 0
local function found(o)
  visited = visited + 1
  local ok, t = pcall(o.getTypeName, o)
  if not ok or not t then return true end
  local c = cnt[t]
  if c then cnt[t] = c + 1 else cnt[t] = 1; first[t] = o:getPoint() end
  return true
end
local function work()
  visited = 0
  while visited < BUDGET do
    i = i + 1
    local c = cells[i]
    if not c then
      local n = 0
      for t, k in pairs(cnt) do
        local lat, lon = coord.LOtoLL(first[t])
        env.info(string.format("SCNTYPE %s %d %.6f %.6f", string.gsub(t, "%s", "_"), k, lat, lon))
        n = n + 1
      end
      env.info("SCNTYPE_DONE " .. n)
      trigger.action.outText("Type survey done: " .. n .. " types (see dcs.log)", 30)
      return nil
    end
    pcall(world.searchObjects, Object.Category.SCENERY, { id = world.VolumeType.BOX, params = {
      min = { x = c.x, y = -500, z = c.z }, max = { x = c.x + c.s, y = 6000, z = c.z + c.s } } }, found)
  end
  return timer.getTime() + 0.01
end
env.info("SCNTYPE_START __MAP__ " .. #cells .. " squares")
trigger.action.outText("Type survey started (" .. #cells .. " squares)", 5)
timer.scheduleFunction(work, nil, timer.getTime() + 0.5)
"""


def cmd_types(a) -> None:
    """Write the type-survey script for a box (--bbox S W N E), or read its results from
    dcs.log (--read): every type with count, example position and the category it gets."""
    if a.read:
        log = Path(a.log) if a.log else Path.home() / "Saved Games" / "DCS" / "Logs" / "dcs.log"
        text = log.read_text(encoding="utf-8", errors="replace")
        k = text.rfind("SCNTYPE_START")
        rows = re.findall(r"SCNTYPE (\S+) (\d+) (-?[\d.]+) (-?[\d.]+)", text[k:] if k >= 0 else text)
        if not rows:
            sys.exit(f"no SCNTYPE lines in {log}")
        rows = sorted(((int(n), t, float(la), float(lo)) for t, n, la, lo in rows), reverse=True)
        DATA.mkdir(parents=True, exist_ok=True)
        f = DATA / f"types_{map_folder(a.theater)}.txt"
        f.write_text("".join(f"{n} {t} {la:.5f} {lo:.5f} {category_of(t) or '-'}\n" for n, t, la, lo in rows),
                     encoding="utf-8")
        print(f"{len(rows)} types -> {f}")
        for n, t, la, lo in rows[: a.limit]:
            print(f"  {n:8} {t:44} {category_of(t) or '-':14} [{la:.5f}, {lo:.5f}]")
        return
    if a.bbox:
        a.spec = None
        _t, (x0, x1, z0, z1) = dump_box(a)
    else:  # the whole map (every airfield + 30 km)
        x0, x1, z0, z1 = map_box(a.theater, 30.0)
    text = types_script(a.theater, (x0, x1, z0, z1))
    out = Path(a.out) if a.out else DATA / f"types_{map_folder(a.theater)}.lua"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    _write_miz(a, a.theater, out)
    print(f"Wrote {out} ({(x1 - x0) // 10000 * ((z1 - z0) // 10000)} squares of 10 km). Run it in DCS on "
          f"{a.theater} (MISSION START -> DO SCRIPT FILE), wait for 'Type survey done', then "
          f"`scenery.py types {a.theater} --read`.")



def military_bases(theater: str, link_m: float = 400.0, min_buildings: int = 6) -> list[dict[str, Any]]:
    """Military buildings within link_m of each other grouped into bases; 'air base' when
    within 4 km of an airfield, else 'army base'. Biggest first. DCS's prepared SAM sites are
    left out: nine buildings round six launcher pads are a SAM site, not a barracks for a FOB."""
    pts = [b for b in load(theater) if is_military(b["type"]) and not b.get("sam_site")]
    cell: dict[tuple[int, int], list[int]] = {}
    for k, b in enumerate(pts):
        cell.setdefault((int(b["lat"] * 100), int(b["lon"] * 80)), []).append(k)
    seen = [False] * len(pts)
    aps = airport_cache.load(theater)
    out = []
    for k in range(len(pts)):
        if seen[k]:
            continue
        seen[k] = True
        group, todo = [k], [k]
        while todo:
            q = pts[todo.pop()]
            ci, cj = int(q["lat"] * 100), int(q["lon"] * 80)
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    for m in cell.get((ci + di, cj + dj), []):
                        if not seen[m] and km(q["lat"], q["lon"], pts[m]["lat"], pts[m]["lon"]) * 1000 <= link_m:
                            seen[m] = True
                            group.append(m)
                            todo.append(m)
        if len(group) < min_buildings:
            continue
        g = [pts[m] for m in group]
        la = sum(b["lat"] for b in g) / len(g)
        lo = sum(b["lon"] for b in g) / len(g)
        ap = min(aps, key=lambda x: km(la, lo, x["lat"], x["lon"]))
        d_ap = km(la, lo, ap["lat"], ap["lon"])
        types: dict[str, int] = {}
        cats: dict[str, int] = {}
        for b in g:
            types[b["type"]] = types.get(b["type"], 0) + 1
            if b.get("category"):
                cats[b["category"]] = cats.get(b["category"], 0) + 1
        radius = max(km(la, lo, b["lat"], b["lon"]) for b in g) * 1000
        out.append({"kind": "air base" if d_ap <= 4.0 else "army base", "lat": round(la, 5), "lon": round(lo, 5),
                    "radius_m": round(radius), "buildings": len(g), "types": types, "categories": cats,
                    "airfield": ap["name"], "airfield_km": round(d_ap, 1)})
    out.sort(key=lambda x: -x["buildings"])
    return out


def cmd_bases(a) -> None:
    """Writes <skill>/data/scenery/military_<Map>.json and prints the bases (army bases
    first): real places for FOBs (`military: true` on the FOB: exempt from the 20 nm town-FOB
    rule), ground units, and strike targets (their HQs, hangars, bunkers, fuel)."""
    bases = military_bases(a.theater, a.link_m, a.min_buildings)
    f = DATA / f"military_{map_folder(a.theater)}.json"
    f.write_text(json.dumps({"theater": a.theater, "bases": bases}, indent=0), encoding="utf-8")
    army = [b for b in bases if b["kind"] == "army base"]
    air = [b for b in bases if b["kind"] == "air base"]
    print(f"{len(army)} army bases, {len(air)} air-base building groups -> {f}")
    for b in (army[: a.limit] + air[: max(0, a.limit // 3)]):
        top = ", ".join(f"{t} x{n}" for t, n in sorted(b["types"].items(), key=lambda x: -x[1])[:4])
        print(f"  {b['kind']:9} [{b['lat']:.5f}, {b['lon']:.5f}] {b['buildings']:4} bldgs r{b['radius_m']:>5} m  "
              f"({b['airfield']} {b['airfield_km']} km)  {top}")


# ------------------------------------------------------------------ airfield-native targets
#: an airfield's own DCS objects -> (role, Retribution category, objective label); first match wins.
#: Only buildings next to that airfield's runways/taxiways/aprons count (DCS surface "Runway"
#: layer), so the same models in towns (Syria reuses airbase tanks and hangars everywhere) don't.
AIRFIELD_ROLES: list[tuple[str, str, str, str]] = [
    (r"FUEL_STORAGE|FUEL_TANK|LIQ_TANK|AIRBASE_TBILISI_TANK|OIL_TANK|STORAGE_TANK", "fuel", "fuel", "Fuel"),
    (r"BUNKER|AMMO|IGLOO|MUNITION|ARSENAL", "ammo", "ammo", "Ammo"),
    (r"SAFSHUNGAR|HUNGAR_|TANKCOVER|HANGAR|^WAREHOUSE_\d", "hangars", "ware", "Hangars"),
    (r"^KDP|AIR_BASE_TOWER|AIRFIELDS_BUILDING|FIRE_STATION|MILITARY_BUILDING|BARRACK|CG_BUILDING",
     "buildings", "commandcenter", "Buildings"),
    (r"RSP|AIRBASE_ANTENNA|RADAR|NDB|VOR_DME", "navaids", "comms", "Nav Aids"),
]
#: never airfield targets: generic sheds, windsocks, wrecks
AIRFIELD_SKIP_RX = re.compile(r"SAFSAIRBASE_WAREHOUSE|^AIRBASE_WAREHOUSE_01$|SOCK|_CRASH|BOOTH|CONTAINER")
AIRFIELD_DEFAULT_ROLES = ("fuel", "ammo", "hangars", "buildings")
#: Lua substrings for an airfield dump (scenery.py airfields-lua)
AIRFIELD_MATCH = ["airfields_building", "safshungar", "hungar_", "tankcover", "hangar", "warehouse_", "kdp",
                  "air_base_tower", "fire_station", "fuel_storage", "fuel_tank", "liq_tank", "airbase_tbilisi_tank",
                  "oil_tank", "storage_tank", "bunker", "ammo", "igloo", "military_building", "barrack",
                  "cg_building", "rsp", "airbase_antenna", "radar", "ndb", "vor_dme"]


def airfield_role(type_name: str) -> Optional[tuple[str, str, str]]:
    t = type_name.upper()
    if AIRFIELD_SKIP_RX.search(t):
        return None
    for rx, role, cat, label in AIRFIELD_ROLES:
        if re.search(rx, t):
            return role, cat, label
    return None


def _cluster(pts: list[tuple[float, float]], link_m: float) -> list[list[int]]:
    """Index groups of points (x, z metres) chained within link_m."""
    seen = [False] * len(pts)
    out = []
    for k in range(len(pts)):
        if seen[k]:
            continue
        seen[k], g, todo = True, [k], [k]
        while todo:
            q = pts[todo.pop()]
            for m in range(len(pts)):
                if not seen[m] and math.hypot(pts[m][0] - q[0], pts[m][1] - q[1]) <= link_m:
                    seen[m] = True
                    g.append(m)
                    todo.append(m)
        out.append(g)
    return out


def airfield_buildings(theater: str, ap: dict, others=(), radius_km: float = 4.0,
                       runway_m: float = 400.0, surface=None) -> list[dict]:
    """The airfield's own buildings: an airfield type (AIRFIELD_ROLES) within radius_km of the
    airfield, within runway_m of its paved surface (DCS surface "Runway" layer; skipped when
    the map has no surface file) and nearer this airfield than any other. Each comes back with
    `x`, `z` (DCS metres), `role`, `rcat` (Retribution category), `label`, `runway_m`."""
    import dcs_charts
    import dcs_surface
    from dcs.mapping import LatLng, Point

    lt = dcs_charts.LiteTerrain(theater)
    rivals = [o for o in others if o.get("name") != ap.get("name")
              and km(o["lat"], o["lon"], ap["lat"], ap["lon"]) < 2 * radius_km + 1]
    rows = []
    for d, b in nearby(theater, ap["lat"], ap["lon"], radius_km):
        r = airfield_role(b["type"])
        if r is None:
            continue
        if any(km(o["lat"], o["lon"], b["lat"], b["lon"]) < d for o in rivals):
            continue
        p = Point.from_latlng(LatLng(b["lat"], b["lon"]), lt)
        rows.append(dict(b, x=p.x, z=p.y, role=r[0], rcat=r[1], label=r[2]))
    if not rows:
        return []
    srf = surface if surface is not None else dcs_surface.for_theater(theater)
    if srf is not None:
        h = radius_km * 1000 + runway_m
        tris = srf.layer_triangles("Runway", ap["x"] - h, ap["y"] - h, ap["x"] + h, ap["y"] + h)
        if len(tris):
            dist = []
            for k in range(0, len(rows), 64):  # chunks keep the (points x triangles) arrays small
                part = rows[k:k + 64]
                dist += list(dcs_surface.tri_dist([b["x"] for b in part], [b["z"] for b in part], tris))
            for b, dd in zip(rows, dist):
                b["runway_m"] = round(float(dd))
            rows = [b for b in rows if b["runway_m"] <= runway_m]
    return rows


def airfield_targets(theater: str, ap: dict, others=(), roles=AIRFIELD_DEFAULT_ROLES,
                     max_buildings: int = 8, link_m: float = 350.0, radius_km: float = 4.0,
                     runway_m: float = 400.0, surface=None, skip_ids=frozenset()) -> list[dict]:
    """One target per role at the airfield: the role's biggest group of buildings (chained
    within link_m; nearest the airfield on a tie), its max_buildings nearest the group's middle.
    [{role, category, label, x, z, buildings}]"""
    rows = [b for b in airfield_buildings(theater, ap, others, radius_km, runway_m, surface)
            if str(b.get("id")) not in skip_ids]
    out = []
    for role in roles:
        bs = [b for b in rows if b["role"] == role]
        if not bs:
            continue
        groups = _cluster([(b["x"], b["z"]) for b in bs], link_m)

        def key(g):
            cx = sum(bs[m]["x"] for m in g) / len(g)
            cz = sum(bs[m]["z"] for m in g) / len(g)
            return (-len(g), math.hypot(cx - ap["x"], cz - ap["y"]))

        g = [bs[m] for m in min(groups, key=key)]
        cx, cz = sum(b["x"] for b in g) / len(g), sum(b["z"] for b in g) / len(g)
        g.sort(key=lambda b: math.hypot(b["x"] - cx, b["z"] - cz))
        g = g[:max_buildings]
        out.append({"role": role, "category": g[0]["rcat"], "label": g[0]["label"],
                    "x": sum(b["x"] for b in g) / len(g), "z": sum(b["z"] for b in g) / len(g), "buildings": g})
    return out


def cmd_airfield(a) -> None:
    aps = airport_cache.load(a.theater)
    want = [ap for ap in aps if not a.airfield or any(n.lower() in ap["name"].lower() for n in a.airfield)]
    if not load(a.theater):
        sys.exit(f"no building data for {a.theater}: run `scenery.py airfields-lua {a.theater}` in DCS, then import")
    roles = a.roles.split(",") if a.roles else [r[1] for r in AIRFIELD_ROLES]
    for ap in want[:a.limit]:
        ts = airfield_targets(a.theater, ap, aps, roles, a.max_buildings)
        print(f"{ap['name']} (id {ap['id']}): " + (", ".join(f"{t['label']} {len(t['buildings'])}" for t in ts)
                                                    or "no airfield buildings in the dump"))
        if a.verbose:
            for t in ts:
                for b in t["buildings"]:
                    print(f"    {t['label']:9} {b['type']:32} {b.get('runway_m', '?'):>4} m from paving  "
                          f"id {b['id']}")


def cmd_airfields_lua(a) -> None:
    """The building dump script, searching only a square round each airfield, for airfield types:
    minutes instead of the whole-map run. Its lines merge into the map's dump on `import`."""
    import dcs_charts  # noqa: F401 - same projection setup as cmd_lua

    aps = airport_cache.load(a.theater)
    h = a.box_km * 500
    cells = ", ".join(f"{{ x = {ap['x'] - h:.0f}, z = {ap['y'] - h:.0f}, s = {2 * h:.0f} }}" for ap in aps)
    text = (LUA.replace("__MAP__", map_folder(a.theater)).replace("__X0__", "0").replace("__X1__", "0")
            .replace("__Z0__", "0").replace("__Z1__", "0").replace("__CELLS__", cells)
            .replace("__PATTERNS__", ", ".join(f'"{p}"' for p in AIRFIELD_MATCH))
            # Tbilisi-style hangars are generic in towns but real at airfields: keep them here
            .replace("__EXCLUDE__", ", ".join(f'"{p}"' for p in DUMP_EXCLUDE if "tbilisi_hangar" not in p)))
    out = Path(a.out) if a.out else DATA / f"dump_airfields_{map_folder(a.theater)}.lua"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    _write_miz(a, a.theater, out)
    print(f"Wrote {out}\n{len(aps)} airfields, a {a.box_km:g} km square each. Mission editor: new mission on "
          f"{a.theater}, TRIGGERS: MISSION START -> DO SCRIPT FILE -> this file; fly (not paused) until "
          f"'Building dump done', then `scenery.py import {a.theater}` (merges into the map's dump).")


def _write_miz(a, theater: str, lua: Path, extra: Optional[list] = None) -> None:
    """--miz: wrap the script(s) in a ready-to-fly mission (dump_miz.py), also in Saved Games/DCS/Missions
    (not with --no-install: the cloud computer)."""
    if not getattr(a, "miz", False):
        return
    import dump_miz

    for f in dump_miz.write(theater, [lua] + list(extra or []), lua.with_name(f"DUMP_{lua.stem}.miz"),
                            not getattr(a, "no_install", False), getattr(a, "plain", False)):
        print(f"Wrote mission {f} (fly it: no mission editor steps)")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("lua")
    s.add_argument("--miz", action="store_true", help="also write a ready-to-fly mission running it (dump_miz.py)")
    s.add_argument("theater", nargs="?")
    s.add_argument("--margin-km", type=float, default=30.0)
    s.add_argument("--spec")
    s.add_argument("--bbox", type=float, nargs=4, metavar=("S", "W", "N", "E"))
    s.add_argument("--match")
    s.add_argument("--out")
    s.add_argument("--with-types", action="store_true",
                   help="a new map: the type survey (scenery.py types) of the same area in the same mission")
    s.add_argument("--no-install", action="store_true", help="--miz: not into Saved Games\\DCS\\Missions")
    s.add_argument("--plain", action="store_true", help="--miz without pydcs (dump_miz.py --plain)")
    s = sub.add_parser("import")
    s.add_argument("theater")
    s.add_argument("log", nargs="?")
    s.add_argument("--replace", action="store_true", help="drop this map's earlier import instead of merging")
    s = sub.add_parser("find")
    s.add_argument("theater")
    s.add_argument("lat", type=float)
    s.add_argument("lon", type=float)
    s.add_argument("--km", type=float, default=3)
    s.add_argument("--category", choices=CATEGORIES)
    s.add_argument("--limit", type=int, default=40)
    s = sub.add_parser("pick")
    s.add_argument("spec")
    s = sub.add_parser("bases")
    s.add_argument("theater")
    s.add_argument("--link-m", type=float, default=400.0)
    s.add_argument("--min-buildings", type=int, default=6)
    s.add_argument("--limit", type=int, default=40)
    s = sub.add_parser("types")
    s.add_argument("--miz", action="store_true", help="also write a ready-to-fly mission running it (dump_miz.py)")
    s.add_argument("theater")
    s.add_argument("--bbox", type=float, nargs=4, metavar=("S", "W", "N", "E"))
    s.add_argument("--read", action="store_true", help="read the survey from dcs.log")
    s.add_argument("--log")
    s.add_argument("--out")
    s.add_argument("--limit", type=int, default=150)
    s.add_argument("--no-install", action="store_true", help="--miz: not into Saved Games\\DCS\\Missions")
    s.add_argument("--plain", action="store_true", help="--miz without pydcs (dump_miz.py --plain)")
    s = sub.add_parser("suggest")
    s.add_argument("spec")
    s.add_argument("--km", type=float, default=25.0, help="only sites this close to a base")
    s.add_argument("--per-base", type=int, default=6)
    s.add_argument("--min-buildings", type=int, default=0, help="0 = per category (CAT_MIN)")
    s.add_argument("--link-m", type=float, default=250.0, help="buildings this close form one site")
    s.add_argument("--categories", help="e.g. power,fuel,factory")
    s.add_argument("--power-km", type=float, default=15.0)
    s = sub.add_parser("airfield", help="each airfield's own fuel / ammo / hangar / building targets")
    s.add_argument("theater")
    s.add_argument("airfield", nargs="*", help="name parts (default: every airfield)")
    s.add_argument("--roles", help="fuel,ammo,hangars,buildings,navaids (default: all)")
    s.add_argument("--max-buildings", type=int, default=8)
    s.add_argument("--limit", type=int, default=200)
    s.add_argument("-v", "--verbose", action="store_true")
    s = sub.add_parser("airfields-lua", help="DCS script: dump only the airfields' own buildings (fast)")
    s.add_argument("--miz", action="store_true", help="also write a ready-to-fly mission running it (dump_miz.py)")
    s.add_argument("theater")
    s.add_argument("--box-km", type=float, default=9.0, help="square searched round each airfield")
    s.add_argument("--out")
    a = p.parse_args()
    {"airfield": cmd_airfield, "airfields-lua": cmd_airfields_lua, "lua": cmd_lua, "import": cmd_import, "find": cmd_find, "pick": cmd_pick, "suggest": cmd_suggest, "types": cmd_types, "bases": cmd_bases}[a.cmd](a)


if __name__ == "__main__":
    main()
