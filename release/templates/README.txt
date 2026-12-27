RetroCampaign converter {VERSION}
=================================

Turns a DCS Retribution campaign into one self-running, persistent DCS mission:
both sides plan and fly their own air war, fight along the front, supply and
capture bases, and the state is saved so the campaign carries on after every
restart. Retribution itself is not needed: its campaign code is in this folder.

Pre-release. Parts of the runtime have only run against test stubs, not in DCS.
docs\GUIDE-0.4-pre.md says what to try and what is known to be open.


1. Setup (once)
---------------
- Windows, DCS World, and Python 3.11 (64-bit) from python.org with the "py launcher".
- Double-click setup.bat. It makes a private Python environment in .venv and
  downloads the Python packages in requirements.txt (about 150 MB).


2. Convert a campaign
---------------------
The easy way: double-click "Converter App.bat". A page opens in your browser
(keep the black window open while you use it):
  - pick a campaign, a Retribution save, or a mission converted earlier,
  - set factions, weather, splash damage and the SDB mod (more under Advanced),
  - Preview shows the campaign on a map (bases, SAM sites, targets, front lines)
    without writing a mission; Convert writes the mission and shows its map,
  - tick "Copy the mission to ..." to put it in Saved Games\DCS\Missions\RetroCampaign.
The map needs internet for its tiles. A Preview and a Convert with the same seed
(Advanced) give the same campaign.

Or the old way, double-click convert.bat:
  1. pick a campaign (type a word to filter the list),
  2. pick the blue and red factions (Enter keeps the campaign's own),
  3. pick the weather (Enter keeps the campaign's own),
  4. Y adds the Modern F-15E SDB mod's enable object (GBU-39 racks on the F-15E;
     the mission does not list the mod as required),
  5. pick the splash damage script: off, standard, or with ground ordnance,
  6. answer Y to copy the mission to Saved Games\DCS\Missions\RetroCampaign.

A campaign .yaml (with its .miz) or a .retribution save can also be dropped on
convert.bat. The result is in out\<campaign>\RetroCampaign_<campaign>.miz.

Weathers (convert.bat asks; by hand: --weather <name>):
  campaign    Retribution's weather for the start date, winds halved
  Default     13:00, light scattered
  Night       21:00, clear
  NightRain   21:00, overcast and rain
  LightRain   15:15, light rain
  RainWind    16:00, overcast and rain, wind
  FogTurb     16:00, fog, strong turbulence
  Dusk        19:20, high scattered
  Dust        12:30, dust storm, strong wind
  HighWind    10:00, 23 kt on the ground
A preset sets the time of day too; the campaign's date stays.

By hand, from this folder (other switches: .venv\Scripts\python.exe -m converter -h):
  .venv\Scripts\python.exe -m converter --campaign black_sea --weather Dusk --install
  .venv\Scripts\python.exe -m converter --campaign TheFalconWentOverTheMountain --sdb
  .venv\Scripts\python.exe -m converter --factions russia


3. Run it in DCS
----------------
- The mission saves its state to Saved Games\DCS\Missions\Saves. For that, DCS's
  Scripts\MissionScripting.lua (in the DCS install folder) must leave io, lfs and
  os available; without it the mission runs but saves nothing (dcs.log then says
  "running WITHOUT saving"). That lets every mission script on the PC read and
  write files, so only do it if you trust the missions you run.
- Open the .miz once in the Mission Editor and save it. The editor fills the
  mission's Required Modules list again when it saves mod objects (the SDB enable
  object): drop the .miz on "Clear Required Modules.bat" afterwards, or players
  without the mod are refused.
- Every 6 hours the mission saves and loads itself again; the campaign carries on.
  On a dedicated server put only this mission in the list, with looping on.
- To start a campaign over, delete Saves\<campaign>_state.lua. A new conversion is
  a new world: an older save is refused.
- dcs.log lines starting with [RC] are the campaign's.

The briefing shows the situation, the weather as a METAR, and each side's radio
channels (tankers, AEW&C, F10 tankers, FOB pads, JTAC codes, airfields).
In-mission help: F10 Campaign menu, and "help" written in an F10 map mark.
Ships: carriers and LHAs steam recovery legs into the wind near their station; the
converter puts each LHA near its side's front, and "lha" in a coalition map mark
moves it. Cargo ships sail Retribution's shipping lanes between two bases of one
side. F10 Campaign > Ships shows them.

Settings: runtime\src\rc_config.lua (every conversion rebuilds the runtime from it).


Contents
--------
converter\            the converter (Python)
runtime\              the mission script (Lua 5.1, MOOSE), sources and build
dcs-retribution-dev\  DCS Retribution's campaign code and data (LGPL-3.0)
lib\                  pydcs (LGPL-3.0)
Moose_.lua            MOOSE (GPL-3.0)
syria.miz             the mission options every conversion uses
docs\                 test guide and changelog
See THIRD_PARTY.txt for the licences.
