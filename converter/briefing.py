"""The mission's briefing text: a description with the date, situation, forces,
objectives, with the weather as a METAR and its remarks at the top, then each coalition's comms (its own task page, so neither side reads the
other's frequencies).

The channels are the runtime's own: read from runtime/src/rc_config.lua, and given to
the tanker and AEW&C squadrons in the same order rc_support.P.assign uses (squadron
id order per side). F10 tankers follow rc_support.P.shopTypeFor.

Not tested in DCS: only the text is written here; whether DCS shows every line of a
long task page is not checked.
"""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any, Optional

from . import weather as wx

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RC_CONFIG = PROJECT_ROOT / "runtime" / "src" / "rc_config.lua"
BLURB_HOURS_DEFAULT = 6
#: Mirror of rc_support REFUEL_SYSTEM (what a tanker type refuels).
REFUEL_SYSTEM = {
    "KC-135": "boom", "KC135MPRS": "probe", "KC130": "probe", "KC130J": "probe",
    "KC_10_Extender": "boom and probe", "KC_10_Extender_D": "probe", "IL-78M": "probe",
    "S-3B Tanker": "probe", "A6E": "probe",
}
MORSE_SUFFIX = "123456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def runtime_config(path: Path = RC_CONFIG) -> dict[str, Any]:
    """RC.config as Python dicts (rc_config.lua run in Lua 5.1)."""
    from lupa import lua51

    lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    lua.execute(path.read_text(encoding="utf-8"))
    return wx._plain(lua.eval("RC.config"))


def _list(value: Any) -> list[Any]:
    """A Lua array (dict with 1..n keys) or a list, as a list."""
    if isinstance(value, dict):
        return [value[k] for k in sorted(k for k in value if isinstance(k, int))]
    return list(value or [])


def _mhz(value: float) -> str:
    return f"{value:.3f}"


def _hz_mhz(hz: Optional[int]) -> str:
    return f"{hz / 1e6:.3f}" if hz else ""


def _squadron_type(data: dict[str, Any], sq: dict[str, Any]) -> str:
    info = data["unitTypes"]["aircraft"].get(sq["aircraft"]) or {}
    return str(info.get("name") or sq.get("dcsType") or sq["aircraft"])


def support_channels(data: dict[str, Any], cfg: dict[str, Any], side: str) -> list[str]:
    """Commander's tankers and AEW&C (rc_support P.assign)."""
    c = cfg.get("support") or {}
    if not c.get("enabled", True):
        return []
    mine = [sq for sq in data["squadrons"] if sq["side"] == side]
    tankers = sorted((sq for sq in mine if sq["primaryTask"] == "REFUELING"), key=lambda s: str(s["id"]))
    awacs = sorted((sq for sq in mine if sq["primaryTask"] == "AEWC"), key=lambda s: str(s["id"]))
    step = float(c.get("step", 0.5))
    band = c.get("tacan", {}).get("band", "Y")
    lines = []
    for i, sq in enumerate(awacs):
        mhz = float(c["awacsMHz"][side]) + i * step
        lines.append(f"AEW&C   {_mhz(mhz)} AM   {sq['name']} ({_squadron_type(data, sq)})")
    for i, sq in enumerate(tankers):
        tacan = int(c["tacan"][side]) + i
        morse = ("TK" if side == "blue" else "TR") + MORSE_SUFFIX[i]
        mhz = float(c["tankerMHz"][side]) + i * step
        lines.append(f"Tanker  {_mhz(mhz)} AM   TACAN {tacan}{band} {morse}   {sq['name']} ({_squadron_type(data, sq)})")
    return lines


def _shop_type(data: dict[str, Any], cfg: dict[str, Any], side: str, kind: str) -> Optional[str]:
    shop = (cfg.get("shop") or {}).get("tanker") or {}
    if kind == "il78":
        return "IL-78M" if shop.get("il78") else None
    faction = data["factions"].get(side) or {}
    have: dict[str, str] = {}
    order: list[str] = []
    for name in faction.get("tankers") or []:
        info = data["unitTypes"]["aircraft"].get(name) or {}
        dcs_type = info.get("dcsType")
        if dcs_type and dcs_type not in have:
            have[dcs_type] = str(info.get("name") or name)
            order.append(dcs_type)
    for dcs_type in _list((shop.get("prefer") or {}).get(kind)):
        if dcs_type in have:
            return have[dcs_type]
    want = "boom" if kind == "boom" else "probe"
    for dcs_type in order:
        if want in REFUEL_SYSTEM.get(dcs_type, "probe"):
            return have[dcs_type]
    return None


def shop_channels(data: dict[str, Any], cfg: dict[str, Any], side: str) -> list[str]:
    """F10 tankers called by map mark (rc_support shop tankers)."""
    shop_all = cfg.get("shop") or {}
    shop = shop_all.get("tanker") or {}
    if not shop_all.get("enabled", True) or not shop.get("enabled", True):
        return []
    band = (cfg.get("support") or {}).get("tacan", {}).get("band", "Y")
    titles = {"boom": "Boom", "drogue": "Drogue", "il78": "IL-78"}
    lines = []
    for kind in ("boom", "drogue", "il78"):
        type_name = _shop_type(data, cfg, side, kind)
        if not type_name:
            continue
        tacan = shop["tacan"][side][kind]
        morse = shop["morse"][side][kind]
        mhz = float(shop["mhz"][side][kind])
        lines.append(f"{titles[kind]:<7} {_mhz(mhz)} AM   TACAN {tacan}{band} {morse}   {type_name}")
    return lines


def _airport(cp: Any) -> Any:
    airport = getattr(cp, "dcs_airport", None)
    return airport() if callable(airport) else airport


def airfield_channels(game: Any, data: dict[str, Any], side: str) -> list[str]:
    """ATC of the side's airfields at the start (pydcs airport radios)."""
    owners = {str(cp["id"]): cp["owner"] for cp in data["controlPoints"]}
    rows = []
    for cp in game.theater.controlpoints:
        if owners.get(str(cp.id)) != side:
            continue
        try:
            airport = _airport(cp)
        except Exception:  # noqa: BLE001 - FOBs, carriers: no airport
            airport = None
        radio = getattr(airport, "atc_radio", None) if airport is not None else None
        if radio is None:
            continue
        freqs = " / ".join(f for f in (_hz_mhz(radio.uhf_hz), _hz_mhz(radio.vhf_high_hz)) if f)
        tacan = getattr(airport, "tacan", None)
        rows.append((cp.name, f"{cp.name:<22} {freqs}" + (f"   TACAN {tacan}" if tacan else "")))
    return [r for _, r in sorted(rows)]


def jtac_lines(data: dict[str, Any], cfg: dict[str, Any], side: str) -> list[str]:
    c = cfg.get("jtac") or {}
    if not c.get("enabled", True):
        return []
    want = (c.get("sides") or {}).get(side, "auto")
    has = (data["factions"].get(side) or {}).get("hasJtac") if want == "auto" else want is True
    if not has:
        return []
    codes = ", ".join(str(x) for x in _list(c.get("codes"))[: int(c.get("maxPerSide", 2))])
    return [f"JTAC    laser codes {codes}; call one with a map mark \"jtac\" (F10 Campaign > Support)"]


def comms(game: Any, data: dict[str, Any], cfg: dict[str, Any], side: str) -> str:
    out = [f"COMMS ({side.upper()})", ""]
    support = support_channels(data, cfg, side)
    if support:
        out += ["Commander's support (on station when the commander flies them):"] + support + [""]
    shop = shop_channels(data, cfg, side)
    if shop:
        out += ["F10 tankers (map mark \"tanker boom|drogue|il78\"):"] + shop + [""]
    pads = ((cfg.get("dress") or {}).get("fobPads") or {}).get("frequency")
    if pads:
        out += [f"FOB and FARP pads   {_mhz(float(pads))} AM", ""]
    jtac = jtac_lines(data, cfg, side)
    if jtac:
        out += jtac + [""]
    fields = airfield_channels(game, data, side)
    if fields:
        out += ["Airfields (ATC UHF / VHF MHz) at the start:"] + fields
    return "\n".join(out).rstrip() + "\n"


def main_base(game: Any, data: dict[str, Any], side: str) -> Optional[str]:
    """The side's airfield with the most squadrons (the METAR station)."""
    count: dict[str, int] = {}
    for sq in data["squadrons"]:
        if sq["side"] == side:
            count[str(sq["cp"])] = count.get(str(sq["cp"]), 0) + 1
    best = None
    for cp in game.theater.controlpoints:
        cp_data = next((c for c in data["controlPoints"] if str(c["id"]) == str(cp.id)), None)
        if not cp_data or cp_data["owner"] != side or cp_data["type"] != "airbase":
            continue
        key = (count.get(str(cp.id), 0), cp.name)
        if best is None or key > best[0]:
            best = (key, cp.name)
    return best[1] if best else None


#: Objective categories as target words, in the order the description lists them.
TARGET_WORDS = (
    ("aa", "SAM site", "SAM sites"), ("ewr", "early-warning radar", "early-warning radars"),
    ("armor", "armour group", "armour groups"), ("factory", "factory", "factories"),
    ("ammo", "ammo depot", "ammo depots"), ("fuel", "fuel depot", "fuel depots"),
    ("oil", "oil site", "oil sites"), ("derrick", "oil derrick", "oil derricks"),
    ("ware", "warehouse", "warehouses"), ("power", "power plant", "power plants"),
    ("comms", "comms site", "comms sites"), ("commandcenter", "command centre", "command centres"),
    ("missile", "missile site", "missile sites"), ("coastal", "coastal battery", "coastal batteries"),
    ("ship", "ship group", "ship groups"),
)
#: Squadron tasks that are support, not combat, in the air order of battle.
SUPPORT_TASKS = ("AEWC", "REFUELING", "TRANSPORT", "AIR_ASSAULT")
BASE_LIST_MAX = 12


def _short(name: str) -> str:
    """'F-16CM Fighting Falcon (Block 50)' -> 'F-16CM Fighting Falcon'."""
    return str(name).split(" (")[0].strip()


def _names(items: list[str], most: int = BASE_LIST_MAX) -> str:
    if len(items) > most:
        return ", ".join(items[:most]) + f" and {len(items) - most} more"
    return ", ".join(items)


def bases_line(data: dict[str, Any], side: str) -> str:
    """'Modern NATO (blue) holds 5 airfields, 1 carrier: Batumi, Kobuleti, ...'."""
    kinds = {"airbase": ("airfield", "airfields"), "fob": ("FOB", "FOBs"), "carrier": ("carrier", "carriers"),
             "lha": ("LHA", "LHAs"), "farp": ("FARP", "FARPs")}
    mine = [cp for cp in data["controlPoints"] if cp["owner"] == side and cp["type"] != "offmap"]
    order = list(kinds)
    mine.sort(key=lambda cp: (order.index(cp["type"]) if cp["type"] in order else len(order), cp["name"]))
    counts = []
    for kind, (one, many) in kinds.items():
        n = sum(1 for cp in mine if cp["type"] == kind)
        if n:
            counts.append(f"{n} {one if n == 1 else many}")
    faction = data["meta"]["factions"][side]
    if not mine:
        return f"{faction} ({side}) holds no base."
    # (a FOB on DCS's own heliport has its slots under the heliport's name)
    names = [cp["name"] + (f" (slots at {cp['ingameHeliport']['name']})" if cp.get("ingameHeliport") else "")
             for cp in mine]
    return f"{faction} ({side}) holds {', '.join(counts)}: {_names(names)}."


def fronts_lines(data: dict[str, Any]) -> list[str]:
    names = {str(cp["id"]): cp["name"] for cp in data["controlPoints"]}
    out = []
    for fl in data["frontLines"]:
        blue, red = names.get(str(fl.get("blueCp"))), names.get(str(fl.get("redCp")))
        if blue and red:
            out.append(f"- {blue} (blue) against {red} (red)")
        else:
            out.append("- " + str(fl.get("name", "front")).replace("Front line ", ""))
    return out


def air_line(data: dict[str, Any], side: str) -> str:
    """The side's squadrons by aircraft, combat types first (most aircraft first)."""
    combat: dict[str, int] = {}
    support: dict[str, int] = {}
    for sq in data["squadrons"]:
        if sq["side"] != side:
            continue
        name = _short(_squadron_type(data, sq) if "unitTypes" in data else sq["aircraft"])
        bucket = support if sq.get("primaryTask") in SUPPORT_TASKS else combat
        bucket[name] = bucket.get(name, 0) + int(sq.get("owned", sq.get("initial", 0)) or 0)
    if not combat and not support:
        return f"{side.capitalize()} air: none."

    def listed(d: dict[str, int]) -> str:
        return ", ".join(n for n, _ in sorted(d.items(), key=lambda kv: (-kv[1], kv[0])))

    text = f"{side.capitalize()} air: {listed(combat) or 'no combat aircraft'}"
    if support:
        text += f" (support: {listed(support)})"
    return text + "."


def targets_line(data: dict[str, Any], side: str) -> Optional[str]:
    """What the other side can strike of `side`'s: counts by category."""
    count: dict[str, int] = {}
    for obj in data.get("objectives") or []:
        if obj.get("owner") == side:
            count[obj.get("category")] = count.get(obj.get("category"), 0) + 1
    parts = [f"{count[cat]} {one if count[cat] == 1 else many}" for cat, one, many in TARGET_WORDS if count.get(cat)]
    if not parts:
        return None
    return f"{side.capitalize()} targets: {', '.join(parts)}."


def _station(game: Any, data: dict[str, Any], side: str) -> tuple[Optional[str], Optional[tuple[float, float]]]:
    """(name, (lat, lon)) of the side's main base; lat/lon None when pydcs can't say."""
    name = main_base(game, data, side)
    if not name:
        return None, None
    for cp in game.theater.controlpoints:
        if cp.name == name:
            try:
                ll = cp.position.latlng()
                return name, (float(ll.lat), float(ll.lng))
            except Exception:  # noqa: BLE001 - no terrain transform: no sun times
                return name, None
    return name, None


def situation(game: Any, data: dict[str, Any], cfg: dict[str, Any], weather: dict[str, Any],
              weather_label: str, start: datetime.datetime) -> str:
    """The mission description: when and where with the weather as a METAR and its
    remarks on top, then situation, forces, objectives and where the rest is.
    `weather_label` (the weather choice's name) is not shown: the values are."""
    meta = data["meta"]
    restart = cfg.get("restart") or {}
    hours = restart.get("hours", BLURB_HOURS_DEFAULT)
    offset = None
    tz = getattr(game.theater, "timezone", None)
    if tz is not None:
        try:
            offset = tz.utcoffset(None)
        except Exception:  # noqa: BLE001
            offset = None
    when = start.replace(tzinfo=None)
    date = f"{when.day} {when.strftime('%b %Y')}"
    clock = f"{when:%H:%M} local" + (f" ({when - offset:%H%M}Z)" if offset is not None else "")
    # The weather first, METAR style, so it shows in the first lines (the server list
    # and the mission list show only the start of the description).
    station, latlon = _station(game, data, "blue")
    station = station or meta["theater"]
    sun = wx.sun_times(latlon[0], latlon[1], when.date()) if latlon else None
    out = [
        f"RETROCAMPAIGN: {meta['campaign']}",
        f"{meta['theater']}, {date}, {clock}",
        wx.metar(weather, station, when, offset),
        wx.remarks(weather, sun, offset),
        "",
        "SITUATION",
        bases_line(data, "blue"),
        bases_line(data, "red"),
    ]
    fronts = fronts_lines(data)
    if fronts:
        out.append(f"{len(fronts)} front{'s' if len(fronts) != 1 else ''}:")
        out += fronts
    out += [
        "Both commanders plan and fly their own air war, supply their fronts by convoy and buy "
        "replacements as the campaign runs. The state is saved and the mission restarts every "
        f"{hours:g} hours: the campaign goes on where it was.",
        "",
        "FORCES",
        air_line(data, "blue"),
        air_line(data, "red"),
    ]
    out += [
        "",
        "OBJECTIVES",
        "- Support your ground forces at the fronts (CAS, BAI, SEAD for the strike packages).",
        "- Each front runs between two bases. Once the enemy's line there is gone, your ground forces "
        "advance along the road and take the base behind it.",
        "- Strike factories, depots and convoys to slow the enemy's supply and purchases.",
    ]
    for side in ("blue", "red"):
        line = targets_line(data, side)
        if line:
            out.append(line)
    out.append("A side that loses its last base has lost the campaign"
               + ("; it then starts again from turn zero." if restart.get("resetOnWin", True) else "."))
    out += [
        "",
        "Frequencies, tankers, AEW&C and JTACs are on your coalition's task page. "
        "The F10 menu Campaign has the support list and the status by base.",
    ]
    return "\n".join(out) + "\n"


def write(mission: Any, game: Any, data: dict[str, Any], weather_label: str,
          cfg: Optional[dict[str, Any]] = None) -> dict[str, str]:
    """Sets the description and both task pages of a pydcs Mission; returns the texts."""
    cfg = cfg if cfg is not None else runtime_config()
    weather = wx.table_of(mission)
    texts = {
        "description": situation(game, data, cfg, weather, weather_label, mission.start_time),
        "blue": comms(game, data, cfg, "blue"),
        "red": comms(game, data, cfg, "red"),
    }
    mission.set_description_text(texts["description"])
    mission.set_description_bluetask_text(texts["blue"])
    mission.set_description_redtask_text(texts["red"])
    return texts
