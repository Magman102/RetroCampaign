"""Command line for the converter.

    convert.bat                               (menu: pick a campaign from the list)
    convert.bat golan                         (menu, list filtered by "golan")
    convert.bat --factions russia             (list the factions, filtered; the menu lists them too)
    convert.bat path\\to\\campaign.yaml           (or drop a .yaml / .miz / .retribution on it)
    python -m converter --campaign black_sea
    python -m converter --campaign black_sea --blue "USA 2005" --red "Russia 2010" --seed 1
    python -m converter --save retmissionsave/testsave.retribution
    python -m converter --campaign black_sea --preview --no-miz   (map preview only, no mission)

Run it from the project folder with the project's Python 3.11 environment
(.venv\\Scripts\\python.exe). Without --out the result goes to out\\<campaign>.
"""

from __future__ import annotations

import argparse
import datetime
import json
import logging
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _campaign_list(retribution: Path) -> list[tuple[str, str, str]]:
    """(file stem, campaign name, theater) of every campaign Retribution ships. The
    theater text carries "old format" when Retribution itself would not offer it."""
    import yaml

    out = []
    for path in sorted((retribution / "resources" / "campaigns").glob("*.yaml"), key=lambda p: p.stem.lower()):
        try:
            with open(path, encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
        except Exception:  # a broken campaign file is simply not offered
            continue
        theater = str(data.get("theater", "?"))
        try:
            major = int(str(data.get("version", "0")).split(".")[0])
        except ValueError:
            major = 0
        if major < 10:
            theater += f", old format {data.get('version', '?')}"
        out.append((path.stem, str(data.get("name", path.stem)), theater))
    return out


def _source_from_path(text: str) -> Optional[list[str]]:
    """A dropped or typed file: campaign .yaml, its .miz, or a .retribution save."""
    path = Path(text.strip().strip('"'))
    if not path.is_file():
        return None
    suffix = path.suffix.lower()
    if suffix == ".retribution":
        return ["--save", str(path)]
    if suffix in (".yaml", ".yml"):
        return ["--campaign", str(path)]
    if suffix == ".miz" and path.with_suffix(".yaml").is_file():
        return ["--campaign", str(path.with_suffix(".yaml"))]
    return None


def _ask(prompt: str, default: str = "") -> str:
    try:
        answer = input(prompt).strip()
    except EOFError:
        answer = ""
    return answer or default


def _faction_dirs(retribution: Path) -> list[tuple[Path, str]]:
    """Where factions come from: the converter's own (data/factions), Retribution's own
    resources, and the converter's private Retribution user folder (not the owner's Saved
    Games). A later one of the same name counts."""
    from .generate import DEFAULT_USER_DIR, OWN_FACTIONS

    return [(OWN_FACTIONS, "converter"), (retribution / "resources" / "factions", ""),
            (DEFAULT_USER_DIR / "Retribution" / "Factions", "custom")]


def _faction_list(retribution: Path) -> list[tuple[str, str, str]]:
    """(name, country, note) of every faction file, by name. A faction whose mods are
    missing is still listed; Retribution skips it when it loads (the run then says so)."""
    found: dict[str, tuple[str, str, str]] = {}
    for folder, note in _faction_dirs(retribution):
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.json")):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:  # a broken faction file is simply not offered
                continue
            name = data.get("name")
            if not isinstance(name, str) or not name:
                continue
            req = data.get("requirements")
            mods = sorted(req.keys()) if isinstance(req, dict) else []
            parts = [p for p in (note, ("needs " + ", ".join(mods)) if mods else "") if p]
            found[name] = (name, str(data.get("country", "?")), "; ".join(parts))
    return sorted(found.values(), key=lambda t: t[0].lower())


def _campaign_factions(retribution: Path, campaign: Optional[str]) -> tuple[str, str]:
    """The campaign's own (recommended) blue and red factions, for the prompt."""
    import yaml

    if not campaign:
        return "", ""
    path = Path(campaign)
    if path.suffix.lower() not in (".yaml", ".yml"):
        path = retribution / "resources" / "campaigns" / f"{campaign}.yaml"
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    except Exception:
        return "", ""

    def name(value) -> str:
        if isinstance(value, dict):  # a faction written into the campaign itself
            return str(value.get("name", "the campaign's own"))
        return str(value or "")

    return name(data.get("recommended_player_faction")), name(data.get("recommended_enemy_faction"))


def _print_factions(shown: list[tuple[str, str, str]], numbers: bool = True) -> None:
    """In columns that fit a 120-character console, numbered for the menu."""
    cells = []
    for i, (name, country, note) in enumerate(shown, 1):
        text = f"{name} ({country}{', ' + note if note else ''})"
        cells.append(f"{i:3}  {text}" if numbers else text)
    width = min(60, max((len(c) for c in cells), default=10) + 2)
    cells = [c if len(c) <= width - 2 else c[:width - 4] + ".." for c in cells]  # (long mod names)
    columns = max(1, 120 // width)
    rows = (len(cells) + columns - 1) // columns
    for r in range(rows):
        line = "".join(cells[r + c * rows].ljust(width) for c in range(columns) if r + c * rows < len(cells))
        print(line.rstrip())


def _pick_faction(side: str, factions: list[tuple[str, str, str]], own: str) -> str:
    """The faction menu: number, text to filter, * for all, Enter = the campaign's own."""
    label = side.capitalize()
    needle = ""
    while True:
        shown = [f for f in factions if needle in (f[0] + " " + f[1]).lower()]
        print()
        print(f"{label} factions" + (f' matching "{needle}"' if needle else "") + f" ({len(shown)}):")
        if shown:
            _print_factions(shown)
        else:
            print("  none")
        own_text = f" ({own})" if own else ""
        answer = _ask(f"{label} faction: number, text to filter (* = all), or Enter = the campaign's own{own_text}: ")
        if not answer:
            return ""
        if answer.isdigit() and 1 <= int(answer) <= len(shown):
            chosen = shown[int(answer) - 1][0]
            print(f"{label}: {chosen}")
            return chosen
        exact = [f for f in factions if f[0].lower() == answer.lower()]
        if exact:
            print(f"{label}: {exact[0][0]}")
            return exact[0][0]
        needle = "" if answer == "*" else answer.lower()


#: The Modern F-15E SDB mod on this PC (only used for the prompt's hint).
SDB_MOD_DIR = Path.home() / "Saved Games" / "DCS" / "Mods" / "tech" / "ModernF15E_SDB"


def _pick_weather() -> str:
    """The weather menu: the campaign's own or one of the 414th presets."""
    from . import weather as wx

    names = wx.choice_names()
    print()
    print("Weather:")
    for i, name in enumerate(names, 1):
        print(f"{i:3}  {wx.CHOICES[name]}")
    while True:
        answer = _ask("Weather: number, or Enter = the campaign's own: ")
        if not answer:
            return "campaign"
        if answer.isdigit() and 1 <= int(answer) <= len(names):
            chosen = names[int(answer) - 1]
        else:
            try:
                chosen = wx.resolve(answer)
            except ValueError:
                print(f'No weather "{answer}".')
                continue
        print(f"Weather: {wx.CHOICES[chosen]}")
        return chosen


def _interactive_options(is_save: bool, retribution: Optional[Path] = None, campaign: Optional[str] = None) -> list[str]:
    args: list[str] = []
    if not is_save:
        factions = _faction_list(retribution) if retribution else []
        own_blue, own_red = _campaign_factions(retribution, campaign) if retribution else ("", "")
        if factions:
            blue = _pick_faction("blue", factions, own_blue)
            red = _pick_faction("red", factions, own_red)
        else:
            blue = _ask("Blue faction (Enter = the campaign's own): ")
            red = _ask("Red faction (Enter = the campaign's own): ")
        if blue:
            args += ["--blue", blue]
        if red:
            args += ["--red", red]
    weather = _pick_weather()
    if weather != "campaign":
        args += ["--weather", weather]
    print()
    print("Splash damage script (Splash Damage 3.4.7):")
    print("  1  off")
    print("  2  standard (bombs, rockets and missiles)")
    print("  3  standard with ground ordnance (artillery and tank shells too)")
    pick = _ask("Splash damage: number, or Enter = off: ", "1")
    splash = {"2": "standard", "3": "ground"}.get(pick.strip(), "off")
    if splash != "off":
        args += ["--splash", splash]
    if not is_save:
        from . import acecombat

        ace = acecombat.from_campaign(acecombat.campaign_yaml(retribution, campaign)) if retribution else None
        print()
        print("Play style:")
        print("  1  the campaign's own" + (" (Ace Combat, AI part only)" if acecombat.ai_only(ace)
                                            else " (Ace Combat)" if ace else " (normal)"))
        print("  2  Ace Combat: unlimited player weapons, MSL / SP counter, loadouts, AI keep real ammo")
        print("  3  normal (Ace Combat off)")
        pick = _ask("Play style: number, or Enter = the campaign's own: ", "1").strip()
        style = {"2": "ace_combat", "3": "normal"}.get(pick)
        if style:
            args += ["--style", style]
    installed = SDB_MOD_DIR.is_dir()
    answer = _ask("Add the Modern F-15E SDB mod's enable object (GBU-39 racks for the F-15E)?"
                  + (" The mod is installed here." if installed else "") + " [y/N]: ", "n")
    if answer.lower().startswith("y"):
        args += ["--sdb"]
    print()
    print("Map preview (a page in your browser: bases, SAM sites, targets and front lines):")
    print("  1  mission and preview")
    print("  2  preview only, no mission written")
    print("  3  mission only")
    pick = _ask("Preview: number, or Enter = mission and preview: ", "1").strip()
    if pick in ("1", "2"):
        args += ["--preview"]
    if pick == "2":
        args += ["--no-miz"]
        return args
    missions = Path.home() / "Saved Games" / "DCS" / "Missions"
    if missions.is_dir():
        answer = _ask(f"Copy the mission to {missions / 'RetroCampaign'}? [Y/n]: ", "y")
        if answer.lower().startswith("y"):
            args += ["--install"]
    return args


def _interactive(retribution: Path, words: list[str]) -> Optional[list[str]]:
    """The menu behind convert.bat. Returns the arguments of a normal run, or None."""
    if len(words) == 1:
        source = _source_from_path(words[0])
        if source:
            return source + _interactive_options(source[0] == "--save", retribution, source[1])
    campaigns = _campaign_list(retribution)
    needle = " ".join(words).lower()
    while True:
        shown = [c for c in campaigns if needle in (c[0] + " " + c[1] + " " + c[2]).lower()]
        if len(shown) == 1 and needle:
            choice = shown[0]
            print(f"Campaign: {choice[1]} [{choice[2]}]")
            return ["--campaign", choice[0]] + _interactive_options(False, retribution, choice[0])
        print()
        for i, (_, name, theater) in enumerate(shown, 1):
            print(f"{i:3}  {name}  [{theater}]")
        if not shown:
            print(f'No campaign matches "{needle}".')
        answer = _ask("\nNumber to convert, text to filter the list (* = all), a file path, or Enter to quit: ")
        if not answer:
            return None
        source = _source_from_path(answer)
        if source:
            return source + _interactive_options(source[0] == "--save", retribution, source[1])
        if answer.isdigit() and 1 <= int(answer) <= len(shown):
            choice = shown[int(answer) - 1]
            print(f"Campaign: {choice[1]} [{choice[2]}]")
            return ["--campaign", choice[0]] + _interactive_options(False, retribution, choice[0])
        needle = "" if answer == "*" else answer.lower()


PERSONALITIES = ("auto", "airland", "deep_battle", "preemptive", "umbrella", "fires", "air_offensive",
                 "retribution")


def _campaign_yaml(retribution: Path, campaign: Optional[str]) -> dict:
    """The campaign's yaml as a dict (empty when there is none or it does not parse)."""
    import yaml

    if not campaign:
        return {}
    path = Path(campaign)
    if path.suffix.lower() not in (".yaml", ".yml"):
        path = retribution / "resources" / "campaigns" / f"{campaign}.yaml"
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _campaign_payloads(retribution: Path, campaign: Optional[str]) -> Any:
    """The campaign's own loadouts (`retrocampaign_payloads: {aircraft: {task: payload}}`,
    from the campaign maker's `campaign.payloads`); Retribution ignores the key."""
    return _campaign_yaml(retribution, campaign).get("retrocampaign_payloads")


def _campaign_runtime(retribution: Path, campaign: Optional[str], warnings: list[str]) -> dict:
    """The runtime settings a campaign asks for (`retrocampaign_runtime: {section: {...}}`,
    merged over rc_config.lua's defaults in the mission; the server's
    RetroCampaignConfig still wins). Retribution ignores the key."""
    wanted = _campaign_yaml(retribution, campaign).get("retrocampaign_runtime")
    if wanted is None:
        return {}
    if not isinstance(wanted, dict) or not all(isinstance(k, str) for k in wanted):
        warnings.append("retrocampaign_runtime must map config sections to settings; ignored")
        return {}
    return wanted


def _campaign_personality(retribution: Path, campaign: Optional[str]) -> dict[str, str]:
    """The doctrine a campaign asks for in its yaml (`retrocampaign_personality:
    {blue: ..., red: ...}`); Retribution ignores the key. Unknown names are dropped."""
    data = _campaign_yaml(retribution, campaign)
    if not data:
        return {}
    wanted = data.get("retrocampaign_personality") or {}
    if not isinstance(wanted, dict):
        return {}
    return {side: str(wanted[side]) for side in ("blue", "red")
            if side in wanted and str(wanted[side]) in PERSONALITIES and str(wanted[side]) != "auto"}


def _personality_report(data_path: Path, chosen: dict[str, str]) -> list[str]:
    """What each side's commander will be. 'auto' is decided by the runtime's own
    rc_personality.guess (the same Lua, run here in lupa), so this shows its pick."""
    try:
        import lupa.lua51 as lua51

        lua = lua51.LuaRuntime(unpack_returned_tuples=True)
        lua.execute("RC = { state = {} }")
        lua.execute((PROJECT_ROOT / "runtime" / "src" / "rc_personality.lua").read_text(encoding="utf-8"))
        lua.execute(Path(data_path).read_text(encoding="utf-8"))
        guess = lua.eval("RC.personality.guess")
        factions = lua.eval("RetroCampaignData.factions")
        lines = []
        for side in ("blue", "red"):
            faction = factions[side]
            if chosen[side] != "auto":
                lines.append(f"{side} commander: {chosen[side]} (set with --{side}-personality "
                             "or the campaign's retrocampaign_personality)")
            else:
                name, why = guess(faction)
                lines.append(f"{side} commander: {name} for {faction['name']} ({why}); "
                             f"--{side}-personality overrides it")
        return lines
    except Exception as exc:  # noqa: BLE001 - only a report
        return [f"commander personalities not checked: {exc}"]


def _slug(text: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in text).strip("_") or "campaign"


class _OncePerMessage(logging.Filter):
    """pydcs repeats the same payload-parse error for every aircraft type."""

    def __init__(self, verbose: bool) -> None:
        super().__init__()
        self.verbose = verbose
        self.seen: set[str] = set()

    def filter(self, record: logging.LogRecord) -> bool:
        # Retribution warns about every mod unit it has incomplete data for (hundreds).
        message = record.getMessage()
        if not self.verbose and record.name == "root" and (
            message.startswith("No data for ")
            or message.endswith(" has no class")
            or "does not specify a max_range" in message
        ):
            return False
        key = f"{record.name}:{record.getMessage()}"
        if key in self.seen:
            return False
        self.seen.add(key)
        if record.name == "pydcs" and record.exc_info:
            record.exc_info = None  # the traceback adds nothing
        return True


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m converter", description=__doc__.splitlines()[0])
    src = p.add_mutually_exclusive_group()
    src.add_argument("--campaign", help="campaign yaml path, or a name in resources/campaigns")
    src.add_argument("--save", type=Path, help="a .retribution save made by the owner")
    p.add_argument("--blue", help='blue faction name, e.g. "USA 2005" (default: campaign)')
    p.add_argument("--red", help='red faction name, e.g. "Russia 2010" (default: campaign)')
    p.add_argument("--start-date", type=datetime.date.fromisoformat, help="YYYY-MM-DD")
    p.add_argument("--blue-budget", type=int)
    p.add_argument("--red-budget", type=int)
    p.add_argument("--inverted", action="store_true", help="swap the starting sides")
    p.add_argument("--advanced-iads", action="store_true", default=None,
                   help="Retribution's advanced IADS (default: the campaign yaml's advanced_iads)")
    p.add_argument("--no-advanced-iads", dest="advanced_iads", action="store_false",
                   help="no advanced IADS, even where the campaign yaml asks for it")
    p.add_argument("--no-squadrons-start-full", action="store_true")
    p.add_argument("--no-carrier", action="store_true")
    p.add_argument("--no-lha", action="store_true")
    p.add_argument("--no-blue-navy", action="store_true")
    p.add_argument("--no-red-navy", action="store_true")
    p.add_argument("--mod", action="append", default=[], help="ModSettings flag to enable")
    p.add_argument("--seed", type=int, help="seed for Python's random (see generate.GenerateOptions.seed)")
    p.add_argument("--out", type=Path, help="output folder (default: out/<campaign>)")
    p.add_argument(
        "--install", nargs="?", const="", metavar="FOLDER",
        help="also copy the .miz to FOLDER (default: Saved Games/DCS/Missions/RetroCampaign)",
    )
    p.add_argument("--no-links", action="store_true",
                   help="do not link bases when the campaign has no front line")
    p.add_argument("--no-merge-fronts", action="store_true",
                   help="keep every front of the campaign (default: fronts under 30 km apart become one; "
                        "the campaign's retrocampaign_merge_fronts_km changes the distance)")
    p.add_argument("--no-default-secondary", action="store_true",
                   help="keep squadrons that have no secondary tasks on their primary task alone")
    p.add_argument("--no-fob-pads", action="store_true",
                   help="do not add helipads to FOBs that have none")
    p.add_argument("--no-zell", action="store_true",
                   help="no F-104 / F-100D ZELL launchers beside FOB pads in the .miz "
                        "(the runtime's own FARPs: dress.zell in the config)")
    p.add_argument("--campaign-pads", action="store_true",
                   help="keep each FOB's pads as the campaign placed them (default: the six-pad FARP)")
    p.add_argument("--sam-emplacements", dest="sam_emplacements", action="store_true", default=True,
                   help="put SAM sites on the map's built-in SAM revetments where it has them "
                        "(converter/data/emplacements: Sinai); the default")
    p.add_argument("--no-sam-emplacements", dest="sam_emplacements", action="store_false",
                   help="leave SAM sites where Retribution lays them out")
    p.add_argument("--sam-templates", dest="sam_templates", action="store_true", default=True,
                   help="move SAM, SHORAD, AAA and EWR sites onto the drawn sites of the SAM template "
                        "missions (converter/data/sam_templates: Syria, Germany Cold War); the default")
    p.add_argument("--no-sam-templates", dest="sam_templates", action="store_false",
                   help="do not use the SAM template missions")
    p.add_argument("pick", nargs="*", help="menu filter, or a .yaml / .miz / .retribution file")
    p.add_argument("--json", action="store_true", help="also write RetroCampaign_Data.json")
    p.add_argument("--no-miz", action="store_true", help="write only the data file")
    p.add_argument("--preview", action="store_true",
                   help="also write preview.html (map of bases, SAM sites, targets and front lines, with the "
                        "mission's own front line from a run of the runtime outside DCS) and open it")
    p.add_argument("--no-browser", action="store_true", help="with --preview: write the page, do not open it")
    p.add_argument("--result-json", type=Path, default=None, metavar="FILE",
                   help="also write the run's summary and file paths to FILE (used by the converter app)")
    p.add_argument(
        "--munitions", choices=("unlimited", "limited"), default="unlimited",
        help="airbase weapon stocks; 'limited' starts every base with no weapons "
        "(only useful once the logistics phase fills them)",
    )
    p.add_argument(
        "--aircraft", choices=("unlimited", "limited"), default="unlimited",
        help="airfield aircraft in the DCS warehouses; 'unlimited' lets players spawn any "
        "installed aircraft, mods included (squadron counts are kept by the script either way)",
    )
    p.add_argument(
        "--retribution", type=Path, default=None,
        help="Retribution source folder",
    )
    p.add_argument(
        "--user-dir", type=Path, default=None,
        help="private folder Retribution may write its settings tree into",
    )
    for side in ("blue", "red"):
        p.add_argument(
            f"--{side}-personality", choices=PERSONALITIES, default="auto",
            help=f"{side} commander's doctrine; 'auto' = best fit for the faction, chosen at mission start",
        )
    p.add_argument("--settings-miz", default=None, metavar="MIZ",
                   help="mission whose mission options, Combined Arms seats and player options are used "
                        "(default: syria.miz in the project folder; 'none' = Retribution's)")
    p.add_argument("--weather", default="campaign", metavar="NAME",
                   help="mission weather: 'campaign' (Retribution's, winds halved) or a 414th preset: "
                        "Default, Night, NightRain, LightRain, RainWind, FogTurb, Dusk, Dust, HighWind "
                        "(its time of day replaces the campaign's; the date stays)")
    p.add_argument("--briefing-image", default=None, metavar="IMAGE",
                   help="briefing picture for every coalition (default: converter/data/"
                        "Screen_241130_180603.jpg; 'none' = no picture)")
    p.add_argument("--splash", choices=("off", "standard", "ground"), default="off",
                   help="add the Splash Damage 3.4.7 script (MIT, converter/data/splash): 'standard', or "
                        "'ground' (shells from artillery and tanks too); default off")
    p.add_argument("--style", choices=("campaign", "normal", "ace_combat"), default="campaign",
                   help="play style: 'campaign' (default) uses the campaign yaml's retrocampaign_style; "
                        "'ace_combat' = unlimited player weapons, the MSL/SP/GUN counter, HIT/DESTROYED calls "
                        "and the yaml's retrocampaign_story briefing (converter/acecombat.py); 'normal' turns it off")
    p.add_argument("--sdb", action="store_true",
                   help="place the Modern F-15E SDB mod's enable object (a hidden ModernF15E_SDB static, "
                        "blue), which turns on its GBU-39 racks; the mission's required modules stay empty")
    p.add_argument("--no-lha-forward", action="store_true",
                   help="leave each LHA where the campaign put it (default: moved to open sea near its "
                        "side's front, clear of enemy air defences)")
    p.add_argument("--factions", nargs="?", const="", metavar="FILTER",
                   help="list the factions (names for --blue / --red), optionally filtered, and stop")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)
    from . import generate

    args.retribution = args.retribution or generate.DEFAULT_RETRIBUTION
    args.user_dir = args.user_dir or generate.DEFAULT_USER_DIR
    if args.factions is not None:
        needle = args.factions.lower()
        shown = [f for f in _faction_list(args.retribution) if needle in (f[0] + " " + f[1]).lower()]
        print(f"{len(shown)} factions" + (f' matching "{args.factions}"' if needle else "") + ":")
        _print_factions(shown, numbers=False)
        return 0
    if not args.campaign and not args.save:
        chosen = _interactive(args.retribution, args.pick)
        if chosen is None:
            return 0
        given = list(argv if argv is not None else sys.argv[1:])
        args = p.parse_args([a for a in given if a not in args.pick] + chosen)
        args.retribution = args.retribution or generate.DEFAULT_RETRIBUTION
        args.user_dir = args.user_dir or generate.DEFAULT_USER_DIR
    if args.out is None:
        name = Path(args.campaign).stem if args.campaign else args.save.stem
        args.out = PROJECT_ROOT / "out" / _slug(name)

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    for handler in logging.getLogger().handlers:
        handler.addFilter(_OncePerMessage(args.verbose))
    logging.getLogger("ret2dcs").setLevel(logging.INFO)
    log = logging.getLogger("ret2dcs")

    # Resolve paths before generate.setup_retribution changes the working directory.
    out_dir = args.out.resolve()
    if args.result_json is not None:
        args.result_json = args.result_json.resolve()
    settings_arg = args.settings_miz
    if settings_arg and settings_arg.lower() != "none":
        settings_arg = str(Path(settings_arg).resolve())
    save_path = args.save.resolve() if args.save else None
    from . import weather as wx

    try:
        weather_choice = wx.resolve(args.weather)
    except ValueError as exc:
        p.error(str(exc))
    image_arg = args.briefing_image
    if image_arg and image_arg.lower() != "none":
        image_arg = str(Path(image_arg).resolve())
    campaign = args.campaign
    if campaign and Path(campaign).suffix.lower() in (".yaml", ".yml"):
        campaign = str(Path(campaign).resolve())

    from . import export

    started = time.time()
    generate.setup_retribution(args.retribution, args.user_dir)
    if save_path is not None:
        game = generate.load_save(save_path)
    else:
        game = generate.generate_game(
            generate.GenerateOptions(
                campaign=campaign,
                blue_faction=args.blue,
                red_faction=args.red,
                start_date=args.start_date,
                blue_budget=args.blue_budget,
                red_budget=args.red_budget,
                inverted=args.inverted,
                advanced_iads=args.advanced_iads,
                squadrons_start_full=not args.no_squadrons_start_full,
                no_carrier=args.no_carrier,
                no_lha=args.no_lha,
                no_blue_navy=args.no_blue_navy,
                no_red_navy=args.no_red_navy,
                mods=tuple(args.mod),
                seed=args.seed,
                add_links=not args.no_links,
                merge_fronts=not args.no_merge_fronts,
                add_fob_pads=not args.no_fob_pads,
                standard_fob_pads=not args.campaign_pads,
                sam_emplacements=args.sam_emplacements,
                sam_templates=args.sam_templates,
                default_secondary=not args.no_default_secondary,
            )
        )
    log.info("Retribution game ready in %.1f s (turn %d)", time.time() - started, game.turn)

    lha_lines: list[str] = []
    if not args.no_lha_forward:
        from . import naval

        lha_lines = naval.place_lhas_forward(game)
        for line in lha_lines:
            log.info("LHA %s", line)
    from . import payload_overrides

    payload_warnings: list[str] = []
    taken = payload_overrides.set_campaign(_campaign_payloads(args.retribution, campaign) if save_path is None else None,
                                           payload_warnings)
    if taken:
        log.info("Campaign loadouts: %d aircraft/task payloads from the campaign (retrocampaign_payloads)", taken)
    export.ZELL_IN_MIZ = not args.no_zell
    data, warnings = export.build_data(game)
    warnings = payload_warnings + warnings
    for warning in warnings:
        log.warning(warning)
    all_warnings = list(warnings)
    chosen = {"blue": args.blue_personality, "red": args.red_personality}
    for side, name in _campaign_personality(args.retribution, campaign).items():
        if chosen[side] == "auto":  # the command line wins over the campaign
            chosen[side] = name
            log.info("%s commander: %s, set by the campaign (retrocampaign_personality)", side, name)
    if any(v != "auto" for v in chosen.values()):
        data["meta"]["personality"] = chosen
    data["meta"]["aircraftStock"] = args.aircraft
    from . import acecombat

    ace = None
    if args.style != "normal":
        ace = acecombat.from_campaign(acecombat.campaign_yaml(args.retribution, campaign), all_warnings)
        if ace is None and args.style == "ace_combat":
            ace = acecombat.forced("ace_combat")
        if ace is not None:
            log.info("play style: Ace Combat (%s%s)",
                     "AI part only: limited weapons, nothing for players" if acecombat.ai_only(ace)
                     else "unlimited player weapons, ammo counter",
                     ", story briefing" if ace["story"] else "")
    runtime_warnings: list[str] = []
    runtime_config = _campaign_runtime(args.retribution, campaign, runtime_warnings) if save_path is None else {}
    for warning in runtime_warnings:
        log.warning(warning)
    if runtime_config:
        data["meta"]["runtimeConfig"] = runtime_config
        log.info("Campaign runtime settings (retrocampaign_runtime): %s", ", ".join(sorted(runtime_config)))
    summary = export.summarize(data)
    path, constants = export.write_data(data, out_dir, write_json=args.json)
    checked = export.verify_lua(path, summary)

    log.info("Wrote %s (%.1f MB, %d Lua constants)", path, path.stat().st_size / 1e6, constants)
    log.info("Loaded in Lua 5.1 and recounted: %s", checked)
    for line in _personality_report(path, chosen):
        log.info(line)

    runtime = None
    if not args.no_miz:
        sys.path.insert(0, str(PROJECT_ROOT))
        from tools.build_runtime import build as build_runtime

        from . import miz

        runtime = build_runtime()
        if settings_arg is None:
            settings_miz = miz.DEFAULT_SETTINGS_MIZ
        elif settings_arg.lower() == "none":
            settings_miz = None
        else:
            settings_miz = Path(settings_arg)
        result = miz.write_server_miz(
            game, data, out_dir, data_lua=path, runtime=runtime, munitions=args.munitions,
            aircraft=args.aircraft, settings_miz=settings_miz, weather=weather_choice,
            briefing_image=(miz.DEFAULT_BRIEFING_IMAGE if image_arg is None
                            else None if image_arg.lower() == "none" else Path(image_arg)),
            sdb=args.sdb, splash=args.splash, ace=ace,
        )
        for warning in result["warnings"]:
            log.warning(warning)
        all_warnings += list(result["warnings"])
        log.info("Wrote %s: %s", result["path"], result["checks"])
        summary["miz"] = {"file": result["path"].name, **result["built"], **result["checks"]}
        if args.install is not None:
            folder = Path(args.install) if args.install else (
                Path.home() / "Saved Games" / "DCS" / "Missions" / "RetroCampaign"
            )
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / result["path"].name
            shutil.copy2(result["path"], target)
            summary["installed"] = str(target)
            log.info("Copied the mission to %s", target)
    preview_path = None
    if args.preview:
        try:
            from . import preview

            if runtime is None:
                sys.path.insert(0, str(PROJECT_ROOT))
                from tools.build_runtime import build as build_runtime

                runtime = build_runtime()
            preview_path, preview_summary = preview.make_preview(
                path, out_dir / "preview.html", runtime, open_browser=not args.no_browser)
            summary["preview"] = {"file": preview_path.name, **preview_summary}
            log.info("Wrote %s: %s", preview_path, preview_summary)
        except Exception as exc:  # noqa: BLE001 - the mission is written; only the picture is missing
            log.warning("map preview not made: %s", exc)
    source = getattr(game, "_rc_source", {}) or {}
    if args.result_json is not None:
        report = {
            "campaign": data["meta"]["campaign"], "theater": data["meta"]["theater"],
            "factions": data["meta"]["factions"], "outDir": str(out_dir), "data": str(path),
            "mission": None if args.no_miz else str(result["path"]),
            "installed": summary.get("installed"),
            "preview": str(preview_path) if preview_path is not None else None,
            "seed": args.seed, "summary": summary, "warnings": all_warnings,
            "addedLinks": len(source.get("added_links") or []), "lha": lha_lines,
        }
        args.result_json.parent.mkdir(parents=True, exist_ok=True)
        args.result_json.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print()
    print(f"Campaign : {data['meta']['campaign']} ({data['meta']['theater']})")
    added = source.get("added_links") or []
    print(f"Fronts   : {summary['frontLines']}" + (f" ({len(added)} links between bases were added)" if added else ""))
    for line in lha_lines:
        print(f"LHA      : {line}")
    if source.get("added_fob_pads"):
        print(f"Pads     : added to {', '.join(source['added_fob_pads'])}")
    if source.get("sam_emplacements"):
        sams = source["sam_emplacements"]
        print(f"SAM sites: {len(sams)} on the map's own revetments ("
              f"{sum(s['launchers'] for s in sams)} launchers in revetments, "
              f"{sum(s['radar_on_pad'] for s in sams)} radars on the centre pad)")
    if source.get("sam_templates"):
        tpl = source["sam_templates"]
        print(f"SAM sites: {len(tpl)} on the template missions' drawn sites ("
              f"{sum(1 for s in tpl if s['same_system'])} on a site of their own system, "
              f"{sum(s['on_spot'] for s in tpl)} units on drawn spots)")
    if source.get("standard_fob_pads"):
        print(f"Pads     : six-pad FARP at {len(source['standard_fob_pads'])} FOB(s); "
              "the mission moves any that sit on a building")
    for base in data["meta"].get("ingameBases") or []:
        parts = ([f"DCS heliport {base['heliport']} ({base['pads']} pads)"] if base["heliport"] else []) + (
            [f"{base['buildings']} of the map's buildings as its compound"] if base["buildings"] else [])
        print(f"In-game  : {base['fob']}: {' and '.join(parts) or 'nothing used'}")
    zell = sum(len(cp.get("zellLaunchers", [])) for cp in data["controlPoints"])
    if zell:
        print(f"ZELL     : {zell} F-104 / F-100D launchers beside FOB pads (dynamic spawn, players only)")
    if not args.no_miz:
        print(f"Weather  : {wx.CHOICES[weather_choice]}")
        if args.sdb:
            print("Mods     : Modern F-15E SDB enable object placed (blue, hidden)")
        if args.splash != "off":
            print(f"Splash   : Splash Damage 3.4.7 ({args.splash})")
        if ace is not None:
            print(("Style    : ACE COMBAT, AI part only - AI flights go home when out of weapons; "
                   "limited weapons, no counter, loadouts or menu" if acecombat.ai_only(ace) else
                   "Style    : ACE COMBAT - unlimited player weapons (dynamic slots too), MSL/SP counter "
                   "every 5 min, loadouts, AMMO LOW; AI keep their real ammo")
                  + (", story briefing per side" if ace["story"] else ""))
        print(f"Mission  : {summary.get('installed') or result['path']}")
    if preview_path is not None:
        failed = summary["preview"].get("runtimeFailed")
        print(f"Preview  : {preview_path}" + (" (opened in your browser)" if not args.no_browser else ""))
        if failed:
            print(f"           the mission script stopped in the preview run: {failed}")
    print("A save from an earlier conversion of this campaign will be refused: this is a new world.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
