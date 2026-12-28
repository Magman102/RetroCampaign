"""ret2dcs converter: Retribution campaign template + two preset factions -> RetroCampaign data.

See plan.md section 5. Runs under Python 3.11 with dcs-retribution-dev/requirements.txt.
"""

import sys as _sys
from pathlib import Path as _Path

# The release folder (release/make_release.py) ships pydcs in lib/ (Retribution pins it
# to a git commit, so pip would need git); it comes before any installed copy.
_LIB = _Path(__file__).resolve().parent.parent / "lib"
if _LIB.is_dir() and str(_LIB) not in _sys.path:
    _sys.path.insert(0, str(_LIB))

CONVERTER_VERSION = "0.5.4"

# Version of the RetroCampaign_Data.lua layout. Bump when the runtime must migrate.
DATA_FORMAT_VERSION = 1

# The Retribution source the converter is written against (plan.md section 0).
# dev @ c9e152de (2026-12-11) is the first with the F-104G (PR #1007); campaigns that fly it need it.
# tools/update_retribution.py installs both commits; release/make_release.py ships nothing else.
RETRIBUTION_PINNED_COMMIT = "c9e152de70a13da21619ca36ccb1b55953e22f06"
# Retribution's pydcs fork, one commit past the one that Retribution commit asks for (922277fe):
# "DCS 2.9.32: Cold War Germany and Kola airfields", 20 new German fields (Ahlhorn, Finsterwalde,
# Kluczewo, Stuttgart...) and Hasvik, Honningsvag and Vardo on Kola. Nothing else changes in it.
PYDCS_PINNED_COMMIT = "162cb86a5e8373735c90929c587bcbac288d914b"
