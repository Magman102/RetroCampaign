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

CONVERTER_VERSION = "0.5.1"

# Version of the RetroCampaign_Data.lua layout. Bump when the runtime must migrate.
DATA_FORMAT_VERSION = 1

# The Retribution source the converter is written against (plan.md section 0).
# dev @ c9e152de (2026-12-11) is the first with the F-104G (PR #1007); campaigns that fly it need it.
RETRIBUTION_PINNED_COMMIT = "c9e152de"
