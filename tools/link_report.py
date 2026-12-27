"""Prints, for every pair of land bases within 90 km, what converter/links.py measures.

    .venv\Scripts\python.exe tools\link_report.py WRL_Battle4SyriaNorth [name filter ...]

Columns: distance, km of the straight line over sea, km inside landmap exclusion
zones, the longest unbroken excluded stretch, and whether the pair counts as clear.
"""
import sys, logging
from pathlib import Path
logging.disable(logging.CRITICAL)
root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
from converter import generate, links
generate.setup_retribution()
from game.campaignloader.campaign import Campaign
c = Campaign.from_file(generate.resolve_campaign(sys.argv[1]))
t = c.load_theater(c.advanced_iads)
cps = [cp for cp in t.controlpoints if links._is_land_base(cp)]
want = sys.argv[2:]
for i, a in enumerate(cps):
    for b in cps[i+1:]:
        if want and not any(w.lower() in a.name.lower() or w.lower() in b.name.lower() for w in want): continue
        d = a.position.distance_to_point(b.position)
        if d > 90000: continue
        r = links._line_report(t, a, b)
        print(f"{a.name.strip():16} {b.name.strip():16} {d/1000:5.1f} km sea {r['sea']/1000:5.1f} excl {r['excluded']/1000:5.1f} run {r['longestExcluded']/1000:5.1f} clear={links._clear(r)}")
