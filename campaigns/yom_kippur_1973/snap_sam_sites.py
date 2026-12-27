"""Snap the spec's SAM/EWR objectives to the nearest real DCS emplacement SITE.
usage: python -I snap_sam_sites.py dump.txt spec.yaml [max_km=15] [cluster_m=250]
dump.txt = SAMDUMP lines from dcs.log. The map's emplacements are many SAM_MOUND_0x /
NATS_RADAR_01 scenery pieces per site, so pieces within cluster_m are merged into one site
(centroid) before snapping. CRASH variants and unrelated names are ignored."""
import re, sys, math
dump, spec = sys.argv[1], sys.argv[2]
maxkm = float(sys.argv[3]) if len(sys.argv) > 3 else 15
cl = float(sys.argv[4]) if len(sys.argv) > 4 else 250
def km(a, b, c, d):
    return math.hypot((a - c) * 111.0, (b - d) * 111.0 * math.cos(math.radians(a)))
raw = [(float(a), float(b), t) for t, a, b in
       re.findall(r"SAMDUMP (\S+) (-?[\d.]+) (-?[\d.]+)", open(dump, errors="ignore").read())
       if re.match(r"(SAM_MOUND_0\d|NATS_RADAR_01)$", t)]
sites = []  # [lat_sum, lon_sum, n, kind]
for la, lo, t in raw:
    k = "radar" if t.startswith("NATS") else "sam"
    for s in sites:
        if s[3] == k and km(la, lo, s[0] / s[2], s[1] / s[2]) * 1000 <= cl:
            s[0] += la; s[1] += lo; s[2] += 1; break
    else:
        sites.append([la, lo, 1, k])
pts = [(s[0] / s[2], s[1] / s[2], s[3], s[2]) for s in sites if s[3] == "radar" or s[2] >= 5]  # drop fragments
print(f"{len(raw)} pieces -> {len(pts)} sites ({sum(p[2]=='radar' for p in pts)} radar)")
used, out = set(), []
for line in open(spec, encoding="utf-8"):
    m = re.search(r"type: (merad|lorad|ewr)\b.*at: \[([\d.]+), ([\d.]+)\]", line)
    if m:
        la, lo = float(m.group(2)), float(m.group(3))
        want = "radar" if m.group(1) == "ewr" else "sam"
        best = min(((km(la, lo, p[0], p[1]), i) for i, p in enumerate(pts)
                    if i not in used and p[2] == want), default=None)
        if best and best[0] <= maxkm:
            used.add(best[1]); p = pts[best[1]]
            line = line.replace(f"[{m.group(2)}, {m.group(3)}]", f"[{p[0]:.5f}, {p[1]:.5f}]")
            print(f"snapped {best[0]:5.1f} km  {m.group(1):6} -> site of {p[3]} pieces")
    out.append(line)
open(spec + ".snapped", "w", encoding="utf-8").writelines(out)
