"""Better default loadouts for air-to-ground tasks (owner, 2026-11-25).

Retribution picks a task's loadout by payload name ("Retribution CAS", "CAS", ...)
and falls back to another task's, or to nothing. A review of the aircraft in
Modern NATO Stock and Modern Russia Stock found tasks flown with no weapons, with
decoys only, or with unguided weapons where the aircraft carries guided ones.
Each fix here names a payload the aircraft already has (Retribution's own, or the
DCS install's default UnitPayloads), so no pylon list is written by hand. A name
that is not found leaves Retribution's choice and is reported by the converter.

Keys: the DCS type id of the aircraft, then the Retribution FlightType name.
"""
from __future__ import annotations

from typing import Any

#: Overrides whose payload name was not found (the converter lists them as warnings).
MISSING: list[str] = []

#: This campaign's own loadouts (its yaml's `retrocampaign_payloads`, written by the
#: campaign maker from the spec's `campaign.payloads`): aircraft (DCS type id, or the
#: Retribution aircraft name or variant) -> Retribution FlightType name or value -> either
#: a payload name, or the loadout itself as {pylon number: weapon CLSID} (for period fits
#: no shipped payload has, e.g. 1970 bombs on the F-4E). Win over OVERRIDES for this
#: campaign only; empty for every other campaign.
CAMPAIGN: dict[str, dict[str, str | dict[int, str]]] = {}

OVERRIDES: dict[str, dict[str, str]] = {
    # SEAD with only TALD decoys and no anti-radiation missile: four HARMs. Strike had
    # 2 JDAMs: 4. OCA/aircraft used Mavericks on parked aircraft: 8 bombs.
    "FA-18C_hornet": {
        "SEAD": "Retribution SEAD Escort",
        "STRIKE": "AIM-9X*2, AIM-120C-5*1, GBU-31*4, ATFLIR, FUEL",
        "OCA_AIRCRAFT": "AIM-9X*2, AIM-120C-5*1, GBU-38*4, GBU-12*4, ATFLIR, FUEL",
    },
    # Pass 2 (owner: "some F-15E with only 2 JSOWs"): the AI F-15E's DEAD was 2 JSOWs
    # and its Strike 2 JDAMs: 4 JDAMs and 2 JSOWs for both.
    "F-15E": {
        "STRIKE": "AIM-120B*2,AIM-9M*2,FUEL,GBU-31*4,AGM-154C*2",
        "DEAD": "AIM-120B*2,AIM-9M*2,FUEL,GBU-31*4,AGM-154C*2",
    },
    # The Suite 4+ F-15E dropped 2000 lb JDAMs on vehicles (BAI) and GBU-38s at the
    # front: 9 GBU-12 laser bombs, which hit movers. Parked aircraft: CBU-87.
    "F-15ESE": {
        "CAS": "AIM-120C x 2, AIM-9M x 2, GBU-12 x 9, TGP, NVP, FUel Tank x 2",
        "BAI": "AIM-120C x 2, AIM-9M x 2, GBU-12 x 9, TGP, NVP, FUel Tank x 2",
        "ARMED_RECON": "AIM-120C x 2, AIM-9M x 2, GBU-12 x 9, TGP, NVP, FUel Tank x 2",
        "OCA_AIRCRAFT": "AIM-9M x 4, AIM-120C x 2, CBU-87 x 6, TGP",
    },
    # Strike and runway attack carried 2 bombs: 6 JDAMs, and 6 Mk-84s on the runway.
    "A-10C_2": {
        "STRIKE": "GBU-31*2,GBU-38*4,AIM-9*2,TGP,ECM, AIM-9*2",
        "OCA_RUNWAY": "Mk-84*6,AIM-9*2,TGP,ECM",
    },
    # DEAD had 2 Mavericks: 4. OCA/aircraft dropped 2 penetrator JDAMs on parked
    # aircraft: 4 CBU-103 (wind-corrected cluster bombs).
    "F-16C_50": {
        "DEAD": "AIM-120C*2, AIM-9X*2, AGM-65D*4, FUEL*2, ECM, TGP",
        "OCA_AIRCRAFT": "AIM-120C*2, AIM-9X*2, CBU-103*4, FUEL*2, ECM, TGP",
    },
    # DEAD with TV-guided Kh-29T (about 10 km) against SAM sites: Kh-31P from stand-off.
    "Su-34": {"DEAD": "Kh-31P*4,R-73*2,R-27R*2,ECM"},
    # CAS and armed recon had no payload (flew clean): CBU-105 sensor-fuzed cluster
    # bombs, made for vehicle columns.
    "B-52H": {"CAS": "Retribution BAI", "ARMED_RECON": "Retribution BAI"},
    # Strike had no payload; DEAD used Mk-82 dumb bombs from the CAS loadout: 4 HARMs.
    "Tornado IDS": {"STRIKE": "GBU-16*2,AIM-9*2,Fuel*2", "DEAD": "AGM-88*4,AIM-9*2,ECM"},
    # CAS, BAI, DEAD and OCA/aircraft all used the CAS loadout: unguided S-25 rockets
    # and RBK-500 cluster bombs. TV-guided Kh-29T for vehicles, Kh-31P anti-radiation
    # missiles for air defences, cluster bombs kept for parked aircraft.
    "Su-30": {
        "CAS": "Kh-29T*4,R-73*2,R-77*2,ECM",
        "BAI": "Kh-29T*4,R-73*2,R-77*2,ECM",
        "ARMED_RECON": "Kh-29T*4,R-73*2,R-77*2,ECM",
        "DEAD": "Kh-31P*4,R-73*2,R-77*2,ECM",
        "OCA_AIRCRAFT": "RBK-500AO*6,R-73*2,ECM",
    },
    # DEAD used the CAS loadout (Vikhr ATGMs and rockets): anti-radiation missiles.
    "Su-25T": {"DEAD": "SEAD"},
    # Runway attack carried BetAB-500ShP (1993): with restrict_weapons_by_date before
    # then, Retribution's date rule left 2 R-73 and a tank (Fulcrum pack, 1989). The
    # plain BetAB-500 is the same job and older; it also stays after the date rule.
    "MiG-29 Fulcrum": {"OCA_RUNWAY": "4 * BetAB-500, 2 * R-73"},
}


def _pylon_table(value: dict, where: str, warnings: list[str] | None) -> dict[int, str] | None:
    """{pylon: CLSID} from a yaml mapping (keys may be strings); None if malformed."""
    pylons: dict[int, str] = {}
    for key, clsid in value.items():
        try:
            number = int(key)
        except (TypeError, ValueError):
            number = 0
        if number < 1 or not isinstance(clsid, str) or not clsid.strip():
            if warnings is not None:
                warnings.append(f"retrocampaign_payloads {where}: pylon {key!r} -> {clsid!r} is not "
                                "pylon number -> weapon CLSID; ignored")
            return None
        pylons[number] = clsid.strip()
    return pylons or None


def set_campaign(table: Any, warnings: list[str] | None = None) -> int:
    """Sets this run's campaign loadouts from a yaml's `retrocampaign_payloads` (or clears
    them with None). Returns how many (aircraft, task) entries were taken."""
    CAMPAIGN.clear()
    if not table:
        return 0
    if not isinstance(table, dict):
        if warnings is not None:
            warnings.append("retrocampaign_payloads must map aircraft -> {task: payload}; ignored")
        return 0
    count = 0
    for aircraft, tasks in table.items():
        if not isinstance(tasks, dict):
            if warnings is not None:
                warnings.append(f"retrocampaign_payloads {aircraft}: not a task -> payload map; ignored")
            continue
        entry: dict[str, str | dict[int, str]] = {}
        for task, payload in tasks.items():
            if isinstance(payload, dict):
                pylons = _pylon_table(payload, f"{aircraft} {task}", warnings)
                if pylons:
                    entry[str(task)] = pylons
            elif payload:
                entry[str(task)] = str(payload)
        if entry:
            CAMPAIGN[str(aircraft)] = entry
            count += len(entry)
    return count


def _campaign_wanted(aircraft: Any, task: Any) -> str | dict[int, str] | None:
    """The campaign's payload (name or pylon table) for (aircraft, task): the aircraft by DCS type id,
    Retribution name or variant id, the task by FlightType name (CAS, OCA_RUNWAY) or
    value ("OCA/Runway")."""
    if not CAMPAIGN:
        return None
    keys = [aircraft.dcs_unit_type.id, getattr(aircraft, "variant_id", None), getattr(aircraft, "display_name", None),
            str(getattr(aircraft, "name", "") or "") or None]
    for key in keys:
        tasks = CAMPAIGN.get(key) if key else None
        if not tasks:
            continue
        for task_key in (task.name, getattr(task, "value", None)):
            if task_key and task_key in tasks:
                return tasks[task_key]
    return None


def _inline_loadout(aircraft: Any, task: Any, pylons: dict[int, str], warnings: list[str] | None) -> Any:
    """A Loadout from a campaign's {pylon: CLSID} table, or None (with a warning) when a
    pylon is not on the aircraft or a CLSID is not a weapon DCS/pydcs knows."""
    from game.ato.loadouts import Loadout
    from game.data.weapons import Weapon

    known = set(getattr(aircraft.dcs_unit_type, "pylons", ()) or ())
    weapons = {}
    problems = []
    for number, clsid in sorted(pylons.items()):
        if known and number not in known:
            problems.append(f"pylon {number} not on the aircraft")
            continue
        weapon = Weapon.with_clsid(clsid)
        if weapon is None:
            problems.append(f"unknown weapon {clsid!r} on pylon {number}")
            continue
        weapons[number] = weapon
    if problems:
        if warnings is not None:
            warnings.append(f"campaign payload {aircraft.dcs_unit_type.id} {task.name}: "
                            + "; ".join(problems) + " (normal loadout kept)")
        return None
    return Loadout(f"Campaign {task.value}", weapons, date=None, is_custom=True)


def loadout_for(aircraft: Any, task: Any, default: Any, warnings: list[str] | None = None) -> Any:
    """The override for (aircraft, task) if there is one and it exists, else `default`.
    The campaign's own loadouts (CAMPAIGN) come first, then OVERRIDES."""
    from game.ato.loadouts import Loadout

    source = "campaign payload"
    wanted = _campaign_wanted(aircraft, task)
    if isinstance(wanted, dict):
        inline = _inline_loadout(aircraft, task, wanted, warnings)
        return inline if inline is not None else default
    if not wanted:
        source = "payload override"
        wanted = OVERRIDES.get(aircraft.dcs_unit_type.id, {}).get(task.name)
    if not wanted:
        return default
    for loadout in Loadout.iter_for_aircraft(aircraft):
        if loadout.name == wanted:
            return loadout
    if warnings is not None:
        warnings.append(f"{source} {aircraft.dcs_unit_type.id} {task.name}: no payload named {wanted!r}")
    return default
