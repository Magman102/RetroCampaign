"""Ace Combat play style for a converted campaign.

A campaign yaml asks for it with keys Retribution ignores:

    retrocampaign_style: ace_combat
    retrocampaign_ace_combat:          # optional, every key optional
      loadouts:                        # F10 > Ace Combat > Loadout presets (default: the 4 built in)
      - {name: Standard, msl_per_missile: 8, sp_per_store: 4, rkt_per_rocket: 2, min_msl: 24}
      - {name: Missile carrier, msl_per_missile: 12, sp_per_store: 2, min_msl: 48}
      default_loadout: Standard        # name or 1-based number
      rearm: land                      # land (own base) | never
      counter_every_seconds: 300       # the counter, when it changed, this often
      low_reminder_seconds: 300        # AMMO LOW repeats this often while a magazine is low
      ai_only: true                    # only the AI part (below); everything for players left out
    retrocampaign_story:               # optional story briefing
      title: ...
      prologue: ...                    # both sides (mission description)
      blue: ...                        # blue task page, above the comms
      red: ...                         # red task page, above the comms

The converter then forces DCS's "Unlimited weapons" option on (every player aircraft,
dynamic slots included; the option reaches AI aircraft too, so the script keeps them on
their real loadout), adds runtime/acecombat/rc_acecombat.lua after RetroCampaign.lua (an MSL /
SP / RKT counter every 5 minutes when it changed, loadout presets, AMMO LOW reminders; no hit
calls, the gun is not counted; nothing is ever removed from an aircraft), and writes the story
into the briefing. Nothing changes for any
other campaign, and Retribution plays the campaign as a normal one.

`ai_only: true` keeps the AI part alone (runtime/acecombat/rc_acecombat_ai.lua: an AI flight
goes home when it has nothing left to attack with): weapons stay limited, no counter, loadouts,
F10 menu, messages or mode text. The story briefing is still written when the yaml has one.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = PROJECT_ROOT / "runtime" / "acecombat" / "rc_acecombat.lua"
AI_SCRIPT = PROJECT_ROOT / "runtime" / "acecombat" / "rc_acecombat_ai.lua"
SCRIPT_NAME = "RetroCampaign_AceCombat.lua"
STYLES = ("ace_combat",)

#: yaml key -> (Lua key, type)
OPTIONS: dict[str, tuple[str, type]] = {
    "rearm": ("rearm", str),
    "counter_seconds": ("counterSeconds", int),
    "counter_every_seconds": ("counterEvery", int),
    "low_fraction": ("lowFraction", float),
    "low_reminder_seconds": ("lowReminder", int),
    "ai_ammo": ("aiAmmo", bool),
    "ai_only": ("aiOnly", bool),
    "gun_rate": ("gunRate", int),
}
CHOICES = {"rearm": ("land", "never")}
#: loadout preset keys, yaml -> Lua
LOADOUT_KEYS = {"msl_per_missile": "mslPerMissile", "sp_per_store": "spPerStore",
                "rkt_per_rocket": "rktPerRocket", "min_msl": "minMsl"}
#: Mirror of DEFAULT_LOADOUTS in rc_acecombat.lua (for the briefing text).
DEFAULT_LOADOUTS = [
    {"name": "Standard", "mslPerMissile": 8, "spPerStore": 4, "rktPerRocket": 2, "minMsl": 24},
    {"name": "Missile carrier", "mslPerMissile": 12, "spPerStore": 2, "rktPerRocket": 1, "minMsl": 48},
    {"name": "Strike package", "mslPerMissile": 4, "spPerStore": 8, "rktPerRocket": 4, "minMsl": 12},
    {"name": "Ace (light)", "mslPerMissile": 3, "spPerStore": 2, "rktPerRocket": 1, "minMsl": 8},
]

MODE_TEXT = (
    "ACE COMBAT MODE\n"
    "- Unlimited weapons for every player aircraft (dynamic slots too); AI flights keep their real ammo.\n"
    "- Your magazine is shown every {every} minutes when it changed: MSL (air-to-air missiles),\n"
    "  SP (air-to-ground weapons), RKT (rockets); the gun is unlimited. F10 > Ace Combat > Ammo\n"
    "  counter shows it any time.\n"
    "- Nothing is taken off your jet when a magazine runs dry: AMMO LOW is called at once and every\n"
    "  {reminder} minutes until you {rearm}.\n"
    "- F10 > Ace Combat > Loadout (on the ground at an own base):\n"
    "{loadouts}"
    "- F10 > Ace Combat > Messages: the 5-minute counter and resupply messages can each be\n"
    "  switched off; AMMO LOW always shows.\n"
)


def campaign_yaml(retribution: Path, campaign: Optional[str]) -> dict[str, Any]:
    """The campaign's yaml as a dict ({} for a save, or when it cannot be read)."""
    import yaml

    if not campaign:
        return {}
    path = Path(campaign)
    if path.suffix.lower() not in (".yaml", ".yml"):
        path = Path(retribution) / "resources" / "campaigns" / f"{campaign}.yaml"
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    except Exception:  # noqa: BLE001 - no style rather than no mission
        return {}
    return data if isinstance(data, dict) else {}


def from_campaign(data: dict[str, Any], warnings: Optional[list[str]] = None) -> Optional[dict[str, Any]]:
    """{'style', 'config', 'story'} when the campaign asks for the Ace Combat style, else None."""
    style = str(data.get("retrocampaign_style") or "").strip().lower()
    if style not in STYLES:
        if style and warnings is not None:
            warnings.append(f"retrocampaign_style '{style}' unknown (known: {', '.join(STYLES)}); ignored")
        return None
    return {"style": style, "config": config(data.get("retrocampaign_ace_combat") or {}, warnings),
            "story": story(data.get("retrocampaign_story"))}


def forced(style: str) -> dict[str, Any]:
    """The style chosen on the command line (--style ace_combat) for a campaign without one."""
    return {"style": style, "config": config({}), "story": {}}


def ai_only(ace: Optional[dict[str, Any]]) -> bool:
    """Only the AI part: no unlimited weapons, nothing for players."""
    return bool(ace and (ace.get("config") or {}).get("aiOnly"))


def _warn(warnings: Optional[list[str]], text: str) -> None:
    if warnings is not None:
        warnings.append(text)


def config(raw: Any, warnings: Optional[list[str]] = None) -> dict[str, Any]:
    """The yaml options as the Lua config table (unknown or bad keys dropped with a warning)."""
    out: dict[str, Any] = {}
    if not isinstance(raw, dict):
        return out
    for key, value in raw.items():
        if key in ("loadouts", "default_loadout"):
            continue
        if key not in OPTIONS:
            _warn(warnings, f"retrocampaign_ace_combat.{key} unknown; ignored")
            continue
        lua_key, kind = OPTIONS[key]
        try:
            value = kind(value) if kind is not bool else bool(value)
        except (TypeError, ValueError):
            _warn(warnings, f"retrocampaign_ace_combat.{key} = {value!r} is not {kind.__name__}; ignored")
            continue
        if key in CHOICES and value not in CHOICES[key]:
            _warn(warnings, f"retrocampaign_ace_combat.{key} must be one of {', '.join(CHOICES[key])}; ignored")
            continue
        out[lua_key] = value
    presets = loadouts(raw.get("loadouts"), warnings)
    if presets:
        out["loadouts"] = presets
    if out.get("aiOnly"):
        unused = sorted(set(raw) - {"ai_only", "ai_ammo"})
        if unused:
            _warn(warnings, f"retrocampaign_ace_combat: ai_only leaves out {', '.join(unused)}")
        if out.get("aiAmmo") is False:
            _warn(warnings, "retrocampaign_ace_combat: ai_only with ai_ammo: false leaves nothing on")
        return {k: v for k, v in out.items() if k in ("aiOnly", "aiAmmo")}
    default = raw.get("default_loadout")
    if default is not None:
        names = [p["name"] for p in (presets or DEFAULT_LOADOUTS)]
        if isinstance(default, int) and not isinstance(default, bool) and 1 <= default <= len(names):
            out["defaultLoadout"] = default
        elif str(default) in names:
            out["defaultLoadout"] = names.index(str(default)) + 1
        else:
            _warn(warnings, f"retrocampaign_ace_combat.default_loadout {default!r} is not a loadout; ignored")
    return out


def loadouts(raw: Any, warnings: Optional[list[str]] = None) -> list[dict[str, Any]]:
    """The loadout presets as Lua tables ([] = the script's built-in four)."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        _warn(warnings, "retrocampaign_ace_combat.loadouts must be a list; the built-in loadouts are used")
        return []
    out = []
    for i, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            _warn(warnings, f"loadout {i} is not a mapping; ignored")
            continue
        preset: dict[str, Any] = {"name": str(item.get("name") or f"Loadout {i}")}
        for key, value in item.items():
            if key == "name":
                continue
            if key not in LOADOUT_KEYS:
                _warn(warnings, f"loadout {preset['name']}: {key} unknown; ignored")
                continue
            try:
                preset[LOADOUT_KEYS[key]] = max(0, int(value))
            except (TypeError, ValueError):
                _warn(warnings, f"loadout {preset['name']}: {key} = {value!r} is not a number; ignored")
        out.append(preset)
    return out


def story(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    return {k: str(raw[k]).strip() for k in ("title", "prologue", "blue", "red") if raw.get(k)}


def write_script(ace: dict[str, Any], out_dir: Path) -> Path:
    """`<out_dir>/RetroCampaign_AceCombat.lua`: the config table, then the script (ai_only: its AI
    part alone). Syntax-checked in Lua 5.1."""
    from . import luaser

    text, _ = luaser.dumps("RC_ACE_CONFIG", ace["config"],
                           header="RetroCampaign Ace Combat style: config from the campaign yaml")
    parts = [AI_SCRIPT] if ai_only(ace) else [SCRIPT, AI_SCRIPT]
    body = "\n\n".join([text.rstrip(), *(p.read_text(encoding="utf-8") for p in parts)])
    path = Path(out_dir) / SCRIPT_NAME
    path.write_text(body, encoding="utf-8")
    from lupa import lua51

    lua51.LuaRuntime().execute(f"local f = assert(loadstring({_lua_string(body)})); return true")
    return path


def _lua_string(text: str) -> str:
    level = 0
    while f"]{'=' * level}]" in text:
        level += 1
    eq = "=" * level
    return f"[{eq}[\n{text}]{eq}]"


def mode_text(ace: dict[str, Any]) -> str:
    cfg = ace.get("config") or {}
    presets = cfg.get("loadouts") or DEFAULT_LOADOUTS
    base = DEFAULT_LOADOUTS[0]
    lines = "".join(
        f"    {p['name']}: MSL x{p.get('mslPerMissile', base['mslPerMissile'])} (min "
        f"{p.get('minMsl', base['minMsl'])}), SP x{p.get('spPerStore', base['spPerStore'])}, "
        f"RKT x{p.get('rktPerRocket', base['rktPerRocket'])}\n" for p in presets)
    rearm = "land at an own base" if cfg.get("rearm", "land") == "land" else "end the sortie (no resupply)"
    minutes = int(cfg.get("lowReminder", 300)) / 60
    every = int(cfg.get("counterEvery", 300)) / 60
    return MODE_TEXT.format(reminder=f"{minutes:g}", rearm=rearm, loadouts=lines, every=f"{every:g}")


def briefing(texts: dict[str, str], ace: dict[str, Any]) -> dict[str, str]:
    """The story around the converter's own briefing texts (description, blue, red)."""
    st = ace.get("story") or {}
    title = st.get("title")
    out = dict(texts)
    head = []
    if title:
        head += [title.upper(), ""]
    if st.get("prologue"):
        head += [st["prologue"], ""]
    if head:
        out["description"] = "\n".join(head) + "\n" + "-" * 40 + "\n" + texts.get("description", "")
    for side in ("blue", "red"):
        parts = []
        if st.get(side):
            parts += [st[side], ""]
        if not ai_only(ace):
            parts += [mode_text(ace)]
        if not parts:
            continue
        out[side] = "\n".join(parts) + "\n" + texts.get(side, "")
    return out
