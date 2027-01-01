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

CONVERTER_VERSION = "0.6.1"

# Version of the RetroCampaign_Data.lua layout. Bump when the runtime must migrate.
DATA_FORMAT_VERSION = 1

# The Retribution source the converter is written against (plan.md section 0).
# c3a3bda5 is the v1.6.0 release (2027-01-01). Campaigns that fly the F-104G need c9e152de
# (2026-12-11) or later.
# tools/update_retribution.py installs both commits; release/make_release.py ships nothing else.
RETRIBUTION_PINNED_COMMIT = "c3a3bda59adead74a8637bbe45a8492f5ee2f5e9"
# Retribution's pydcs fork, one commit past the one v1.6.0 asks for (922277fe):
# "DCS 2.9.32: Cold War Germany and Kola airfields", 20 new German fields (Ahlhorn, Finsterwalde,
# Kluczewo, Stuttgart...) and Hasvik, Honningsvag and Vardo on Kola. Nothing else changes in it.
PYDCS_PINNED_COMMIT = "162cb86a5e8373735c90929c587bcbac288d914b"
