"""Site dressing templates (docs/research/strike_target_layouts.md, section 4).

Dressing is the scenery around a target: berms, fences, gates, tents, nets,
parked vehicles. It is never a campaign target. The runtime (rc_dress.lua)
spawns it under a neutral country with names `RC|D|...`, so kills, income and AI
strike aim points stay exactly as they were. Parked vehicles are static objects
(no AI).

Frame of every template: f = metres forward along the site heading, r = metres
to the right, h = heading relative to the site, in degrees. The runtime turns the
site so +f faces the nearest road (a checkpoint: the road runs along f and +f
points toward the own rear).

Row fields:
  t     DCS type name (checked against pydcs here; a missing one is dropped)
  f, r  offsets (m); h relative heading (deg)
  c     cluster: rows that move together when the fit shifts them
  at    infrastructure kits only: anchor on the target box ("F", "B", "L", "R",
        "FL", "FR", "BL", "BR", "C"); f/r are added to that point
  edge  checkpoints only: |r| = road half-width + edge, on the side of sign(r)
  gate  part of the gate set (dropped when a motorpool disperses)
  road  may stand on the road surface (cones, barriers, the boom)
"""

from __future__ import annotations

from typing import Any


def R(t: str, f: float, r: float, h: float = 0, c: str | None = None, **flags: Any) -> dict[str, Any]:
    row: dict[str, Any] = {"t": t, "f": f, "r": r, "h": h}
    if c:
        row["c"] = c
    row.update(flags)
    return row


# Footprints, L along the model's own x axis (its heading) x W across, in metres,
# and whether the object is rigid (buildings, containers, walls: they do not tilt
# with the ground, so they need flatter ground). From the research's EDM boxes;
# vehicles and a few unreadable models are estimates.
SIZES: dict[str, tuple[float, float, bool]] = {
    # dressing statics
    "Sandbag_07": (2.4, 2.6, False), "Sandbag_13": (4.5, 5.9, True), "Sandbag_16": (10.2, 1.5, False),
    "Revetment_x4": (16.2, 1.8, True), "Revetment_x8": (32.2, 1.8, True),
    "HESCO_wallperimeter_1": (15.7, 4.7, True), "HESCO_post_1": (9.9, 11.2, True),
    "HESCO_watchtower_1": (15.7, 14.4, True),
    "Barrier A": (4.1, 1.0, False), "BoomBarrier_closed": (1.5, 6.5, False), "BoomBarrier_open": (1.5, 6.5, False),
    "Cone02": (0.4, 0.4, False), "Concertina wire": (10.0, 1.0, False), "Czech hedgehogs 1": (2.0, 2.0, False),
    "Camouflage01": (8.2, 6.8, False), "Camouflage02": (8.2, 6.8, False), "Camouflage04": (14.1, 10.8, False),
    "Camouflage06": (13.1, 11.9, False), "Camouflage07": (18.8, 18.1, False),
    "Tent03": (16.8, 6.0, True), "Tent04": (14.2, 10.9, True), "FARP Tent": (17.4, 9.9, True),
    "Shelter02": (22.2, 16.5, True), "FARP CP Blindage": (11.8, 10.9, True),
    "FARP Ammo Dump Coating": (8.8, 8.0, False), "FARP Fuel Depot": (5.7, 5.0, False),
    "Container_20ft": (6.2, 2.4, True), "Container_office": (12.4, 2.6, True),
    "Container_generator": (8.3, 2.7, True), "Container_watchtower": (4.7, 6.6, True),
    "Cargo01": (2.0, 2.0, False), "Cargo02": (2.0, 2.0, False), "Cargo03": (1.2, 1.2, False),
    "Cargo05": (1.2, 1.2, False), "Cargo06": (2.0, 2.0, False), "Oil Barrel": (0.8, 0.8, False),
    "Toolbox01": (1.0, 1.0, False), "Pile of Woods": (6.0, 3.0, False),
    "Building08_PBR": (16.0, 7.0, True), "GeneratorF": (5.6, 4.2, True), "Electric power box": (6.7, 13.2, True),
    "Garage A": (30.0, 32.1, True),
    # parked vehicles (static, no AI); estimates
    "Ural-4320T": (7.5, 2.6, False), "GAZ-66": (6.0, 2.4, False), "ZIL-131 KUNG": (7.0, 2.5, False),
    "Ural-4320 APA-5D": (7.5, 2.6, False), "ATZ-10": (9.0, 2.6, False), "ATMZ-5": (7.0, 2.5, False),
    "Ural-375 PBU": (7.5, 2.6, False), "UAZ-469": (4.0, 1.8, False), "SKP-11": (7.0, 2.5, False),
    "BMP-2": (6.7, 3.2, False), "BTR-80": (7.6, 2.9, False), "M-2 Bradley": (6.6, 3.6, False),
    "M-113": (4.9, 2.7, False), "M 818": (7.0, 2.5, False), "Hummer": (4.6, 2.2, False),
    "M1043 HMMWV Armament": (4.6, 2.2, False), "M978 HEMTT Tanker": (10.0, 2.5, False),
    "kamaz_tent_civil": (8.0, 2.5, False), "ural_4230_civil_b": (7.5, 2.6, False),
    "zil-131_civil": (7.0, 2.5, False), "GD-20": (3.5, 1.5, False),
    # Retribution's target statics (the box the infrastructure kits wrap around)
    "Tank": (21.3, 21.3, True), "Tank 2": (17.7, 17.7, True), "Tank 3": (10.7, 10.4, True),
    "Fuel tank": (15.8, 24.8, True), ".Ammunition depot": (55.9, 83.5, True),
    "Hangar A": (17.3, 30.2, True), "Hangar B": (28.0, 31.1, True), "Tech combine": (58.9, 80.2, True),
    "Tech hangar A": (18.0, 35.0, True), "Warehouse": (41.3, 43.2, True),
    "Repair workshop": (61.5, 50.8, True), "Workshop A": (80.0, 64.0, True),
    "Garage B": (30.0, 32.0, True), "Farm B": (30.0, 20.0, True), "Comms tower M": (19.1, 19.1, True),
    "TV tower": (68.0, 52.0, True), ".Command Center": (67.4, 69.3, True), "Barracks 2": (8.0, 36.9, True),
    "Garage small B": (12.0, 8.0, True), "Oil derrick": (15.0, 15.0, True), "Pump station": (15.0, 15.0, True),
    "Subsidiary structure 2": (15.0, 15.0, True),
}

# Nets cover what stands under them, so they are never tested for overlap.
NETS = {"Camouflage01", "Camouflage02", "Camouflage04", "Camouflage06", "Camouflage07"}

# The Mission Editor's category for a static vehicle, by pydcs holder class.
# (pydcs's own writer says "Vehicles"; the runtime tries the ME name first.)
ME_CATEGORY = {
    "Armor": "Armor", "Unarmed": "Unarmed", "AirDefence": "Air Defence",
    "Artillery": "Artillery", "Infantry": "Infantry", "Fortification": "Fortifications",
}


# ---- A. supply point (RC FOB) --------------------------------------------------

def _bladder(r: float, c: str) -> list[dict[str, Any]]:
    return [R("FARP Fuel Depot", 10, r, 0, c), R("Sandbag_16", 4.5, r, 90, c), R("Sandbag_16", 15.5, r, 90, c)]


def _stack(f: float, r: float, c: str) -> list[dict[str, Any]]:
    return [R("FARP Ammo Dump Coating", f, r, 0, c), R("Revetment_x4", f + 7, r, 90, c)]


SUPPLY_RED = (
    _bladder(-70, "fuel1") + _bladder(-50, "fuel2") + _bladder(-30, "fuel3")
    + [R("ATMZ-5", 40, -60, 0, "tanker1"), R("ATZ-10", 40, -40, 0, "tanker2")]
    + _stack(0, 30, "ammo1") + _stack(0, 60, "ammo2") + _stack(-30, 45, "ammo3")
    + [R("Ural-4320T", 35, 35, 0, "truck1"), R("Ural-4320T", 35, 55, 0, "truck2"),
       R("Camouflage04", 35, 45, 0, "net1"),
       R("FARP CP Blindage", -40, 0, 0, "cp"),
       R("FARP Tent", -60, -25, 90, "tent1"), R("FARP Tent", -60, 0, 90, "tent2"),
       R("Sandbag_07", 60, -8, 0, "gate", gate=True), R("Sandbag_07", 60, 8, 0, "gate", gate=True)]
)

SUPPLY_BLUE = [
    R("M978 HEMTT Tanker", 40, -60, 0, "tanker1"), R("M978 HEMTT Tanker", 40, -40, 0, "tanker2"),
    R("HESCO_wallperimeter_1", 18, -50, 90, "fuelwall"),
    R("FARP Fuel Depot", 5, -60, 0, "fuel1"), R("FARP Fuel Depot", 5, -40, 0, "fuel2"),
    R("Oil Barrel", 5, -28, 0, "drums"), R("Oil Barrel", 5, -27, 0, "drums"),
    R("Container_20ft", 0, 30, 0, "ammo1"), R("Container_20ft", 0, 35, 0, "ammo1"),
    R("HESCO_wallperimeter_1", 0, 41, 0, "ammo1"),
    R("Container_20ft", 0, 55, 0, "ammo2"), R("Container_20ft", 0, 60, 0, "ammo2"),
    R("HESCO_wallperimeter_1", 0, 66, 0, "ammo2"),
    R("Cargo03", -15, 30, 0, "cache"), R("Cargo03", -15, 31.5, 0, "cache"), R("Cargo03", -15, 33, 0, "cache"),
    R("Camouflage01", -15, 31.5, 0, "cache"),
    R("M 818", 35, 35, 0, "truck1"), R("M 818", 35, 55, 0, "truck2"),
    R("Container_office", -40, 0, 0, "toc"),
    R("Tent04", -60, -20, 90, "tent1"), R("Tent04", -60, 5, 90, "tent2"),
    R("Container_generator", -45, -45, 0, "gen"),
    R("HESCO_post_1", 60, -12, 0, "gate", gate=True), R("Container_watchtower", 60, 14, 180, "gate", gate=True),
]

# ---- B. motor pool -------------------------------------------------------------

MOTORPOOL_RED = [
    R("BMP-2", 20, -20, 0, "v1"), R("BTR-80", 20, -10, 0, "v2"), R("BMP-2", 20, 0, 0, "v3"),
    R("BTR-80", 20, 10, 0, "v4"), R("BMP-2", 20, 20, 0, "v5"),
    R("Ural-4320T", -10, -20, 0, "v6"), R("Ural-4320T", -10, -10, 0, "v7"), R("Ural-4320T", -10, 0, 0, "v8"),
    R("GAZ-66", -10, 10, 0, "v9"), R("GAZ-66", -10, 20, 0, "v10"),
    R("Garage A", -55, -10, 180, "garage"),
    R("ZIL-131 KUNG", -45, 22, 0, "shop1"), R("Ural-4320 APA-5D", -45, 30, 0, "shop2"),
    R("FARP Tent", -75, 25, 90, "tent"),
    R("ATZ-10", 45, 35, 0, "fuel"),
    R("BoomBarrier_closed", 60, 3, 0, "gate", gate=True, road=True), R("Sandbag_07", 60, -6, 0, "gate", gate=True),
    R("Building08_PBR", 55, -18, 90, "gate", gate=True),
    R("Camouflage07", 20, -15, 0, "net"),
]

MOTORPOOL_BLUE = [
    R("M-2 Bradley", 20, -24, 0, "v1"), R("M-113", 20, -12, 0, "v2"), R("M-2 Bradley", 20, 0, 0, "v3"),
    R("M-113", 20, 12, 0, "v4"), R("M-2 Bradley", 20, 24, 0, "v5"),
    R("M 818", -10, -24, 0, "v6"), R("M 818", -10, -12, 0, "v7"), R("M 818", -10, 0, 0, "v8"),
    R("Hummer", -10, 12, 0, "v9"), R("Hummer", -10, 24, 0, "v10"),
    R("Shelter02", -55, -10, 90, "shelter"),
    R("Toolbox01", -40, -10, 0, "shelter"), R("Toolbox01", -40, -8, 0, "shelter"),
    R("Container_office", -45, 22, 0, "office"), R("Container_generator", -45, 32, 0, "gen"),
    R("M978 HEMTT Tanker", 45, 35, 0, "fuel"),
    R("BoomBarrier_closed", 60, 3, 0, "gate", gate=True, road=True), R("HESCO_post_1", 60, -12, 0, "gate", gate=True),
    R("Container_watchtower", 55, 22, 180, "gate", gate=True),
]

# ---- C. command post -------------------------------------------------------------

CP_RED = [
    R("FARP CP Blindage", 0, 0, 0, "dugout"),
    R("Ural-375 PBU", 40, 15, 200, "c2a"), R("Camouflage04", 40, 15, 200, "c2a"),
    R("ZIL-131 KUNG", 10, 50, 260, "c2b"), R("Camouflage04", 10, 50, 260, "c2b"),
    R("ZIL-131 KUNG", -40, 20, 340, "c2c"), R("Camouflage04", -40, 20, 340, "c2c"),
    R("BTR-80", -15, -45, 40, "btr"), R("Camouflage06", -15, -45, 40, "btr"),
    R("UAZ-469", 30, -30, 120, "cars"), R("UAZ-469", 36, -26, 120, "cars"),
    R("FARP Tent", -60, -20, 90, "tent"),
    R("GeneratorF", -70, 40, 0, "gen"),
    R("Sandbag_07", 75, 0, 0, "post"),
    R("SKP-11", 0, 400, 270, "remote"), R("Camouflage04", 0, 400, 270, "remote"),
]

CP_BLUE = [
    R("M-113", 8, 0, 0, "toc"), R("M-113", -8, 0, 180, "toc"), R("Tent04", 0, 9, 0, "toc"),
    R("Camouflage07", 0, 3, 0, "toc"),
    R("Container_office", -25, -25, 90, "office"),
    R("Hummer", 35, 20, 180, "cars"), R("Hummer", 35, 26, 180, "cars"),
    R("M1043 HMMWV Armament", 35, 32, 180, "cars"),
    R("Container_generator", -55, 30, 0, "gen"),
    R("Tent03", -45, -45, 90, "tent"),
    R("HESCO_post_1", 60, -10, 0, "post1"), R("HESCO_post_1", -60, 10, 0, "post2"),
    R("Hummer", 0, 400, 270, "remote"), R("Camouflage02", 0, 400, 270, "remote"),
]

# ---- D. checkpoint (RC roadblock) --------------------------------------------------
# The road runs along f; traffic from the enemy comes from -f. Blocks stay off the
# carriageway (edge >= 1 m past the road edge) and the boom is open: these are the
# side's own supply roads, and its convoys must still pass.

CHECKPOINT_RED = [
    R("Cone02", -150, 1, 0, "cones", edge=0, road=True), R("Cone02", -150, -1, 0, "cones", edge=0, road=True),
    R("Barrier A", -60, 1, 0, "b1", edge=1, road=True), R("Barrier A", -48, -1, 0, "b2", edge=1, road=True),
    R("Barrier A", -36, 1, 0, "b3", edge=1, road=True),
    R("Czech hedgehogs 1", -24, 1, 0, "h1", edge=3), R("Czech hedgehogs 1", -24, -1, 0, "h2", edge=3),
    R("BoomBarrier_open", 0, 1, 0, "boom", edge=1, road=True),
    R("Sandbag_07", 4, -1, 0, "bags", edge=5),
    R("Building08_PBR", 18, 1, 0, "hut", edge=12),
    R("Concertina wire", -8, 1, 0, "wire1", edge=5), R("Concertina wire", -8, -1, 0, "wire2", edge=5),
]

CHECKPOINT_BLUE = [
    R("Cone02", -150, 1, 0, "cones", edge=0, road=True), R("Cone02", -150, -1, 0, "cones", edge=0, road=True),
    R("Barrier A", -60, 1, 0, "b1", edge=1, road=True), R("Barrier A", -48, -1, 0, "b2", edge=1, road=True),
    R("Barrier A", -36, 1, 0, "b3", edge=1, road=True), R("Barrier A", -24, -1, 0, "b4", edge=1, road=True),
    R("BoomBarrier_open", 0, 1, 0, "boom", edge=1, road=True),
    R("Container_watchtower", 8, 1, 180, "tower", edge=8),
    R("HESCO_wallperimeter_1", 22, 1, 0, "wall", edge=12),
    R("Sandbag_07", 4, -1, 0, "bags", edge=5),
    R("Concertina wire", -8, 1, 0, "wire1", edge=5), R("Concertina wire", -8, -1, 0, "wire2", edge=5),
]

# ---- E. infrastructure kits (around Retribution's own target statics) ---------------

GATE = {
    "red": [R("BoomBarrier_closed", 2, 3, 0, "gate", at="F", road=True), R("Sandbag_07", 2, -6, 0, "gate", at="F"),
            R("Building08_PBR", -6, -18, 90, "gate", at="F"),
            R("Sandbag_13", 3, -3, 0, "postL", at="FL"), R("Sandbag_13", 3, 3, 0, "postR", at="FR")],
    "blue": [R("BoomBarrier_closed", 2, 3, 0, "gate", at="F", road=True), R("Sandbag_07", 2, -6, 0, "gate", at="F"),
             R("Container_office", -6, -20, 90, "gate", at="F"),
             R("HESCO_watchtower_1", 8, -8, 0, "postL", at="FL"), R("HESCO_watchtower_1", 8, 8, 0, "postR", at="FR")],
}


def _ammo(side: str) -> list[dict[str, Any]]:
    rows = []
    for i, r in enumerate((-35, 0, 35)):
        rows += [R("FARP Ammo Dump Coating", -12, r, 0, f"stack{i}", at="B"),
                 R("Revetment_x4", -5, r, 90, f"stack{i}", at="B")]
    return rows


def _fuel(side: str) -> list[dict[str, Any]]:
    tanker = "ATZ-10" if side == "red" else "M978 HEMTT Tanker"
    return [R(tanker, 6, -30, 90, "tanker", at="F")]


def _factory(side: str) -> list[dict[str, Any]]:
    trucks = ["kamaz_tent_civil", "ural_4230_civil_b", "zil-131_civil", "kamaz_tent_civil"]
    rows = [R(t, -5, 10 + 6 * i, 0, f"truck{i}", at="F") for i, t in enumerate(trucks)]
    rows += [R("Container_20ft", -5, -20, 90, "boxes", at="B"), R("Container_20ft", -5, -12, 90, "boxes", at="B"),
             R("Pile of Woods", -6, 15, 90, "wood", at="B")]
    return rows


def _ware(side: str) -> list[dict[str, Any]]:
    truck = "Ural-4320T" if side == "red" else "M 818"
    return [R("Cargo01", -6, 6, 0, "pallets", at="R"), R("Cargo02", -3, 6, 0, "pallets", at="R"),
            R("Cargo05", 0, 6, 0, "pallets", at="R"), R("Cargo06", 3, 6, 0, "pallets", at="R"),
            R("Camouflage04", -1.5, 6, 90, "pallets", at="R"),
            R("GD-20", 9, 6, 90, "forklift", at="R"),
            R(truck, 0, 16, 0, "truck", at="R")]


def _power(side: str) -> list[dict[str, Any]]:
    return [R("Electric power box", -10, -10, 90, "boxes", at="B"), R("Electric power box", -10, 0, 90, "boxes", at="B"),
            R("Electric power box", -10, 10, 90, "boxes", at="B"), R("GeneratorF", -8, 25, 0, "gen", at="B")]


def _comms(side: str) -> list[dict[str, Any]]:
    return [R("Container_generator", -3, -6, 90, "gen", at="B"), R("Electric power box", -3, 10, 90, "box", at="B"),
            R("Sandbag_07", 2, -6, 0, "bags", at="F"), R("Sandbag_07", 2, 6, 0, "bags", at="F")]


def _command(side: str) -> list[dict[str, Any]]:
    # The command post's vehicles and tents beside the compound (template C without
    # its dugout and remote node), off the box's right edge.
    rows = []
    for row in (CP_RED if side == "red" else CP_BLUE):
        if row["c"] not in ("dugout", "remote"):
            rows.append(dict(row, r=row["r"] + 60, at="R"))
    return rows


KITS = {
    # category: (add-on rows per side, gate and corner posts?, berm around the targets?)
    "ammo": (_ammo, True, False),
    "fuel": (_fuel, True, True),
    "factory": (_factory, True, False),
    "ware": (_ware, True, False),
    "power": (_power, True, False),
    "comms": (_comms, False, False),
    "commandcenter": (_command, True, False),
    "fob": (_command, True, False),
    "derrick": (lambda side: [], True, False),
}

TEMPLATES = {
    "supply": {"red": SUPPLY_RED, "blue": SUPPLY_BLUE},
    "motorpool": {"red": MOTORPOOL_RED, "blue": MOTORPOOL_BLUE},
    "cp": {"red": CP_RED, "blue": CP_BLUE},
    "checkpoint": {"red": CHECKPOINT_RED, "blue": CHECKPOINT_BLUE},
}

# Where the live trucks of an RC emplacement stand in its template (f, r, h), and
# where a roadblock's two live vehicles watch the approach.
LIVE_SLOTS = {
    "motorpool": [(-25, -10, 0), (-25, 0, 0), (-25, 10, 0)],
    "supply": [(28, -15, 0), (28, -5, 0), (28, 5, 0), (28, 15, 0)],
    "checkpoint": [(25, -60, 180), (35, 55, 180)],
}

BERM = {"type": "Revetment_x8", "margin": 5, "max": 14}


def _type_info(name: str) -> dict[str, Any] | None:
    import dcs.statics as statics
    import dcs.vehicles as vehicles

    for table in (statics.fortification_map, statics.warehouse_map, statics.cargo_map):
        cls = table.get(name)
        if cls is not None:
            return {
                "dcsType": cls.id, "name": getattr(cls, "name", None),
                "shapeName": getattr(cls, "shape_name", None) or None,
                "category": getattr(cls, "category", None) or "Fortifications",
                "rate": getattr(cls, "rate", None),
            }
    cls = vehicles.vehicle_map.get(name)
    if cls is not None:
        holder = cls.__qualname__.split(".")[0]
        return {"dcsType": cls.id, "name": getattr(cls, "name", None), "category": ME_CATEGORY.get(holder, "Unarmed"),
                "vehicle": True}
    return None


def export() -> tuple[dict[str, Any], dict[str, dict[str, Any]], list[str]]:
    """(layouts for the data file, static type entries to merge, warnings)."""
    warnings: list[str] = []
    types: dict[str, dict[str, Any]] = {}

    def keep(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for row in rows:
            name = row["t"]
            if name not in types:
                info = _type_info(name)
                if info is None:
                    warnings.append(f"dressing: no DCS type {name!r}; row dropped")
                    continue
                size = SIZES.get(name)
                if size:
                    info["size"] = [size[0], size[1]]
                    info["rigid"] = size[2]
                if name in NETS:
                    info["net"] = True
                types[name] = info
            out.append(row)
        return out

    templates = {kind: {side: keep(rows) for side, rows in sides.items()} for kind, sides in TEMPLATES.items()}
    kits: dict[str, Any] = {}
    for category, (addons, gate, berm) in KITS.items():
        kits[category] = {
            side: {"rows": keep((GATE[side] if gate else []) + addons(side)), "berm": berm}
            for side in ("red", "blue")
        }
    keep([R(BERM["type"], 0, 0)])
    layouts = {"templates": templates, "kits": kits, "liveSlots": LIVE_SLOTS, "berm": BERM}
    return layouts, types, warnings


def target_sizes() -> dict[str, dict[str, Any]]:
    """Footprints of Retribution's own statics, to merge into unitTypes.static."""
    return {name: {"size": [s[0], s[1]], "rigid": s[2]} for name, s in SIZES.items()}
