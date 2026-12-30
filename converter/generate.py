"""Headless Retribution game generation (plan.md section 5.2).

Builds a full Retribution `Game` from a campaign template and two preset factions with
no GUI, or loads an existing `.retribution` save.

Retribution is imported from its source folder, not installed, and it resolves its
`resources/` folder relative to the current directory. `setup_retribution()` therefore
puts the source on `sys.path` and changes the working directory to it. Call it once,
before importing anything from `game`.
"""

from __future__ import annotations

import dataclasses
import datetime
import logging
import os
import random
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from game import Game

log = logging.getLogger("ret2dcs")

_retribution_root: Optional[Path] = None
_user_dir: Optional[Path] = None

PROJECT_ROOT = Path(__file__).resolve().parent.parent
#: Retribution's own source, next to the converter.
DEFAULT_RETRIBUTION = PROJECT_ROOT / "dcs-retribution-dev"
#: Private "Saved Games/DCS" for Retribution (settings tree, layout cache). Kept out of
#: out/ so that out/ holds only converted missions.
DEFAULT_USER_DIR = PROJECT_ROOT / ".cache" / "retribution"


def setup_retribution(
    source_dir: Path = DEFAULT_RETRIBUTION, user_dir: Path = DEFAULT_USER_DIR, port: int = 16880
) -> None:
    """Makes the Retribution source importable and points it at a private user folder.

    `user_dir` plays the role of "Saved Games/DCS" for Retribution (it creates a
    `Retribution/` tree inside). Use a folder that belongs to the converter so the
    owner's real Retribution settings and custom factions are never touched or mixed in.
    """
    global _retribution_root
    source_dir = Path(source_dir).resolve()
    user_dir = Path(user_dir).resolve()
    if not (source_dir / "game" / "game.py").is_file():
        raise FileNotFoundError(f"{source_dir} is not a Retribution source folder")
    if _retribution_root is not None:
        if _retribution_root != source_dir:
            raise RuntimeError("Retribution is already set up from another folder")
        return
    user_dir.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(source_dir))
    os.chdir(source_dir)

    from dcs.payloads import PayloadDirectories
    from game import persistency

    persistency.setup(str(user_dir), prefer_liberation_payloads=False, port=port)

    # Same as qt_ui.main.inject_custom_payloads: Retribution's own payloads are the
    # fallback behind the payloads of the DCS install that pydcs detects.
    payloads = source_dir / "resources" / "customized_payloads"
    if not payloads.is_dir():
        raise FileNotFoundError(f"Retribution payloads not found at {payloads}")
    PayloadDirectories.set_fallback(payloads)
    _retribution_root = source_dir
    global _user_dir
    _user_dir = user_dir


def retribution_root() -> Path:
    if _retribution_root is None:
        raise RuntimeError("call setup_retribution() first")
    return _retribution_root


def _campaign_yaml(path: Path) -> dict[str, Any]:
    """The campaign yaml as plain data (for in-line factions); {} when unreadable."""
    import yaml

    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {}
    return data if isinstance(data, dict) else {}


def resolve_campaign(campaign: str) -> Path:
    """Accepts a path to a campaign yaml, or a bare name from resources/campaigns."""
    path = Path(campaign)
    if path.suffix.lower() in (".yaml", ".yml") and path.is_file():
        return path.resolve()
    candidate = retribution_root() / "resources" / "campaigns" / f"{campaign}.yaml"
    if candidate.is_file():
        return candidate
    raise FileNotFoundError(
        f"Campaign '{campaign}' is neither a yaml file nor a name in "
        f"{candidate.parent}"
    )


#: The converter's own factions (Modern NATO Stock, Modern Russia Stock). Retribution's
#: folder may have files of the same names; a broken one there (the owner's
#: modern_nato_stock.json holds unrelated text) then no longer matters.
OWN_FACTIONS = Path(__file__).resolve().parent / "data" / "factions"


def _own_faction(name: str) -> Any:
    """The converter's own faction of that name, None when it has none."""
    import json

    from game.factions.faction import Faction

    for path in sorted(OWN_FACTIONS.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("name") == name:
            log.info("Faction %s: the converter's own (%s)", name, path.name)
            return Faction.from_dict(data)
    return None


def get_faction(name: str) -> Any:
    """Looks up a preset faction by its "name" field: Retribution's, else the converter's
    own (OWN_FACTIONS).

    Factions that fail to load (for example because they use a mod unit) are logged
    and skipped by Retribution's FactionLoader, so they simply do not exist here.
    """
    from game.factions import FACTIONS

    try:
        return FACTIONS[name]
    except KeyError:
        own = _own_faction(name)
        if own is not None:
            return own
        available = sorted(FACTIONS.factions.keys())
        raise KeyError(
            f"Unknown faction '{name}'. {len(available)} factions loaded: "
            + ", ".join(available)
        ) from None


#: Automation switches that Retribution only honours for blue (red is always fully
#: automated). Plan pillar 6: both sides run the full AI, so the converter forces all of
#: them on. Values are checked against the Settings class at run time.
FORCED_AUTOMATION = {
    "automate_runway_repair": True,
    "automate_front_line_reinforcements": True,
    "automate_aircraft_reinforcements": True,
    "automate_front_line_stance": True,
    "auto_ato_behavior_awacs": True,
    "auto_ato_behavior_tankers": True,
}


def _force_full_automation(settings: Any) -> None:
    from dcs.forcedoptions import ForcedOptions
    from game.settings import AutoAtoBehavior

    for name, value in FORCED_AUTOMATION.items():
        if not hasattr(settings, name):
            raise AttributeError(f"Retribution Settings has no field '{name}'")
        setattr(settings, name, value)
    if settings.auto_ato_behavior is AutoAtoBehavior.Disabled:
        settings.auto_ato_behavior = AutoAtoBehavior.Default
    # Plan pillar 5: units follow DCS's own fog of war ("Fog of war" = optview_allies).
    # Retribution's default is Views.All.
    settings.map_coalition_visibility = ForcedOptions.Views.Allies


@dataclasses.dataclass
class GenerateOptions:
    campaign: str
    blue_faction: Optional[str] = None  # default: campaign recommendation
    red_faction: Optional[str] = None
    start_date: Optional[datetime.date] = None  # default: campaign recommendation
    blue_budget: Optional[int] = None  # default: campaign recommendation
    red_budget: Optional[int] = None
    inverted: bool = False
    advanced_iads: Optional[bool] = None  # default: campaign yaml `advanced_iads`
    squadrons_start_full: bool = True
    no_carrier: bool = False
    no_lha: bool = False
    no_blue_navy: bool = False
    no_red_navy: bool = False
    mods: tuple[str, ...] = ()  # ModSettings field names to switch on
    #: Seeds Python's `random`. This does NOT make two runs identical: Retribution
    #: picks from sets of unit-type classes, whose order follows memory addresses, and
    #: its ids are uuid4. Keep the written data file (or its .json twin) as the fixture.
    seed: Optional[int] = None
    add_links: bool = True  # link bases when the campaign has no front line
    merge_fronts: bool = True  # fronts close together become one (links.merge_close_fronts)
    add_fob_pads: bool = True  # pads for FOBs that have none
    standard_fob_pads: bool = True  # every FOB's pads: the owner's six-pad FARP (links.py)
    #: SAM sites onto the map's built-in SAM emplacements, where it has them (emplacements.py;
    #: owner 2026-12-02: an option to turn on and off)
    sam_emplacements: bool = True
    #: SAM, SHORAD, AAA and EWR sites onto the owner's template missions' drawn sites
    #: (sam_templates.py: Syria, Germany Cold War; owner 2026-12-02: another option)
    sam_templates: bool = True
    #: Squadrons with only their primary task get its family (squadron_defaults).
    default_secondary: bool = True
    settings_overrides: dict[str, Any] = dataclasses.field(default_factory=dict)


def _note_campaign_format(campaign: Any) -> None:
    """Retribution's new-game wizard hides campaigns of an older major format (or a
    newer one). They still load: every format-10 feature is optional. What an old
    campaign lacks is listed so a surprise in the mission can be traced back to it."""
    from game.version import CAMPAIGN_FORMAT_VERSION

    version = ".".join(str(v) for v in campaign.version)
    current = ".".join(str(v) for v in CAMPAIGN_FORMAT_VERSION)
    if campaign.is_from_future:
        log.warning(
            "Campaign '%s' is format %s, newer than this Retribution source (%s); "
            "features it relies on may be ignored", campaign.name, version, current,
        )
    elif campaign.is_out_of_date or campaign.version == (0, 0):
        log.warning(
            "Campaign '%s' is format %s; Retribution (%s) marks it incompatible and its "
            "wizard does not offer it. It converts, without the format-10 extras: "
            "designer headings for ground objects (random instead), recommended budgets "
            "(defaults), advanced IADS, CTLD zones, preset ground groups, squadron sizes, "
            "convoy spawn routes, motorpools", campaign.name, version, current,
        )


#: Campaign settings the new-game wizard reads as generator options
#: (QGeneratorSettings.update_settings), mapped to GenerateOptions fields.
CAMPAIGN_GENERATOR_KEYS = {
    "no_carrier": "no_carrier",
    "no_lha": "no_lha",
    "no_player_navy": "no_blue_navy",
    "no_enemy_navy": "no_red_navy",
    "squadron_start_full": "squadrons_start_full",
}


def apply_campaign_settings(
    settings: Any, campaign_settings: dict[str, Any], mod_fields: set[str]
) -> tuple[dict[str, bool], set[str], list[str]]:
    """Applies a campaign's `settings:` block as Retribution's new-game wizard does.

    QNewGameSettings._load_campaign_settings: `Settings.deserialize_state_dict` (a
    duration given as a number is minutes and becomes a timedelta, an enum given as
    text becomes its member), then the campaign's plugins are merged over the
    defaults instead of replacing them. QGeneratorSettings.update_settings: the
    generator keys and the mod flags in the same block switch those options on.
    Review A7: they used to be copied raw (45 minutes read as 45 s downstream, enum
    strings, plugins replaced) and the generator and mod keys were dropped.

    Returns the generator options and mods the campaign switches on, and the keys
    that are neither (ignored, as before).
    """
    state = type(settings).deserialize_state_dict(dict(campaign_settings))
    generator: dict[str, bool] = {}
    for key, field in CAMPAIGN_GENERATOR_KEYS.items():
        if key in state:
            generator[field] = bool(state.pop(key))
    mods: set[str] = set()
    for key in [k for k in state if k in mod_fields]:
        if state.pop(key):
            mods.add(key)
    if state.get("plugins"):
        state["plugins"] = {**settings.__dict__.get("plugins", {}), **state["plugins"]}
    ignored: list[str] = []
    for name, value in state.items():
        if hasattr(settings, name):
            setattr(settings, name, value)
        else:
            ignored.append(name)
    return generator, mods, ignored


def generate_game(opts: GenerateOptions) -> "Game":
    """Runs Retribution's own new-game generator and turn-zero setup, without the GUI.

    Does not call qt_ui.main.create_game: it is stale in dev (it does not pass
    GeneratorSettings.squadrons_start_full).
    """
    from game.campaignloader.campaign import Campaign
    from game.settings import Settings
    from game.theater.start_generator import (
        GameGenerator,
        GeneratorSettings,
        ModSettings,
    )

    if opts.seed is not None:
        random.seed(opts.seed)
    campaign = Campaign.from_file(resolve_campaign(opts.campaign))
    _note_campaign_format(campaign)
    blue = get_faction(opts.blue_faction or campaign.recommended_player_faction)
    red = get_faction(opts.red_faction or campaign.recommended_enemy_faction)

    start_date = opts.start_date or campaign.recommended_start_date
    if start_date is None:
        # The new-game wizard falls back to its calendar's default, which is today.
        start_date = datetime.date.today()
        log.warning(
            "Campaign '%s' has no recommended start date; using %s (pass --start-date)",
            campaign.name, start_date.isoformat(),
        )
    start_datetime = datetime.datetime.combine(start_date, datetime.time())

    advanced_iads = (
        campaign.advanced_iads if opts.advanced_iads is None else opts.advanced_iads
    )
    theater = campaign.load_theater(advanced_iads)
    # Before the generator, so that Retribution builds fronts, ground units and
    # helicopter squadrons from them itself (converter/links.py).
    from . import ingame, links

    campaign_data = _campaign_yaml(Path(campaign.path))
    # FOBs on DCS's own heliports and in its own barracks (ingame.py): no pads of ours there.
    ingame_warnings: list[str] = []
    ingame_bases = ingame.parse(campaign_data.get(ingame.KEY), ingame_warnings)
    for line in ingame_warnings:
        log.warning(line)
    added_pads = links.add_fob_pads(theater) if opts.add_fob_pads else []
    standard_pads = (links.standard_fob_pads(theater, keep=ingame.heliport_fobs(ingame_bases))
                     if opts.standard_fob_pads else [])
    added_links = links.add_missing_links(theater) if opts.add_links else []
    if opts.merge_fronts:
        links.merge_close_fronts(theater, links.merge_distance(campaign_data))

    mod_fields = {f.name for f in dataclasses.fields(ModSettings)}
    unknown = set(opts.mods) - mod_fields
    if unknown:
        raise ValueError(f"Unknown mod flags: {sorted(unknown)}")

    settings = Settings()
    # Campaign-recommended settings, as the new-game wizard applies them; the income
    # multipliers after them, as the wizard does.
    campaign_generator, campaign_mods, ignored = apply_campaign_settings(
        settings, campaign.settings or {}, mod_fields
    )
    settings.player_income_multiplier = campaign.recommended_player_income_multiplier
    settings.enemy_income_multiplier = campaign.recommended_enemy_income_multiplier
    for name in ignored:
        log.warning("Campaign setting '%s' is not a Settings field; ignored", name)
    # The command line can only add to what the campaign switches on.
    flags = {field: getattr(opts, field) or campaign_generator.get(field, False)
             for field in CAMPAIGN_GENERATOR_KEYS.values()}
    for field, on in campaign_generator.items():
        if on and not getattr(opts, field):
            log.info("Campaign switches on generator option %s", field)
    if campaign_mods - set(opts.mods):
        log.info("Campaign switches on mods: %s", ", ".join(sorted(campaign_mods - set(opts.mods))))
    mod_names = set(opts.mods) | campaign_mods
    mods = ModSettings(**{name: (name in mod_names) for name in mod_fields})
    for name, value in opts.settings_overrides.items():
        if not hasattr(settings, name):
            raise AttributeError(f"Retribution Settings has no field '{name}'")
        setattr(settings, name, value)
    _force_full_automation(settings)

    generator_settings = GeneratorSettings(
        start_date=start_datetime,
        start_time=campaign.recommended_start_time,
        player_budget=int(
            campaign.recommended_player_money
            if opts.blue_budget is None
            else opts.blue_budget
        ),
        enemy_budget=int(
            campaign.recommended_enemy_money
            if opts.red_budget is None
            else opts.red_budget
        ),
        inverted=opts.inverted,
        advanced_iads=advanced_iads,
        no_carrier=flags["no_carrier"],
        no_lha=flags["no_lha"],
        no_player_navy=flags["no_blue_navy"],
        no_enemy_navy=flags["no_red_navy"],
        tgo_config=campaign.load_ground_forces_config(),
        carrier_config=campaign.load_carrier_config(),
        squadrons_start_full=flags["squadrons_start_full"],
    )

    # Faction keys (faction_keys.py): converter-only extras carried in a faction file,
    # e.g. extra squadrons and AI skill. Read from the factions as chosen for each side.
    from . import faction_keys

    air_wing_config = campaign.load_air_wing_config(theater)
    keys: dict[str, Any] = {}
    key_lines: list[str] = []
    for side, faction in (("blue", blue), ("red", red)):
        key = faction_keys.read_key(
            faction_keys.raw_faction(faction.name, campaign_data, retribution_root(), _user_dir)
        )
        if not key:
            continue
        keys[side] = key
        label = key.get("name") or faction.name
        added = faction_keys.add_extra_squadrons(air_wing_config, theater, side, key, opts.inverted)
        for line in added:
            log.info("Faction key '%s' (%s): %s", label, side, line)
        for aircraft, skill in (key.get("skill") or {}).items():
            log.info("Faction key '%s' (%s): %s skill %s", label, side, aircraft, skill)
        key_lines += [f"{side}: {label}: {line}" for line in added]

    game = GameGenerator(
        blue,
        red,
        theater,
        air_wing_config,
        settings,
        generator_settings,
        mods,
    ).generate()
    widened: list[str] = []
    if opts.default_secondary:
        from . import squadron_defaults

        widened = squadron_defaults.fill(game)
        for line in widened:
            log.info("Default secondary tasks: %s", line)
    # Builds the IADS network, fills squadrons and runs turn-0 procurement. Mission
    # planning is skipped on turn 0 by Retribution itself (coalition.py:192).
    game.begin_turn_0(squadrons_start_full=flags["squadrons_start_full"])
    # SAM units onto the map's prepared revetments (emplacements.py). After turn 0: its
    # setup lays the SAM layouts out again from each site's position, which undid a fit
    # made straight after the generator (launchers back in the stock ring).
    sam_sites: list[dict[str, Any]] = []
    if opts.sam_emplacements:
        from . import emplacements

        sam_sites = emplacements.fit_sam_sites(game)
    template_sites: list[dict[str, Any]] = []
    if opts.sam_templates:
        from . import sam_templates

        # Sites the campaign keeps where it put them (spec `fixed: true`; a historical
        # SAM belt), by the campaign's own objective names.
        kept = {str(n) for n in (campaign_data.get("retrocampaign_fixed_sites") or [])}
        if kept:
            log.info("SAM templates: %d sites kept where the campaign put them (retrocampaign_fixed_sites)", len(kept))
        template_sites = sam_templates.fit_template_sites(game, {s["name"] for s in sam_sites} | kept)

    game._rc_faction_keys = keys  # type: ignore[attr-defined]
    game._rc_ingame_bases = ingame_bases  # type: ignore[attr-defined]
    # Remembered for the export's meta block; not Retribution fields.
    game._rc_source = {  # type: ignore[attr-defined]
        "kind": "generated",
        "campaign_name": campaign.name,
        "campaign_file": Path(campaign.path).name,
        "campaign_version": ".".join(str(v) for v in campaign.version),
        "seed": opts.seed,
        "added_links": added_links,
        "added_fob_pads": added_pads,
        "standard_fob_pads": standard_pads,
        "sam_emplacements": sam_sites,
        "sam_templates": template_sites,
        "widened_squadrons": widened,
        "faction_keys": {side: key.get("name") or "" for side, key in keys.items()},
        "faction_key_squadrons": key_lines,
        "advanced_iads": advanced_iads,
        "inverted": opts.inverted,
        "squadrons_start_full": flags["squadrons_start_full"],
        "start_budget": {
            "blue": generator_settings.player_budget,
            "red": generator_settings.enemy_budget,
        },
    }
    return game


def load_save(path: Path) -> "Game":
    """Loads a `.retribution` save (alternative input, plan.md section 5.1).

    Saves are pickles: only load saves the owner made.
    """
    from game import persistency

    path = Path(path).resolve()
    game = persistency.load_game(str(path))
    if game is None:
        raise RuntimeError(f"Retribution could not load {path}")
    _force_full_automation(game.settings)
    game._rc_source = {  # type: ignore[attr-defined]
        "kind": "save",
        "save_file": path.name,
        "campaign_name": getattr(game, "campaign_name", None),
    }
    return game
