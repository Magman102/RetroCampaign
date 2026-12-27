"""Snap the spec's SAM/EWR objectives to the nearest real DCS emplacement.
usage: python -I snap_sam_sites.py dcs.log yom_kippur_golan_1973.spec.yaml [max_km]
Reads SAMDUMP lines, and for each merad/lorad/ewr objective moves `at:` to the nearest
unused emplacement within max_km (default 15). Prints a diff; writes <spec>.snapped."""
import re, sys, math
log, spec = sys.argv[1], sys.argv[2]
maxkm = float(sys.argv[3]) if len(sys.argv) > 3 else 15
pts = [(float(a), float(b), t) for t, a, b in
       re.findall(r"SAMDUMP (\S+) (-?[\d.]+) (-?[\d.]+)", open(log, errors="ignore").read())]
def km(a, b, c, d):
    return math.hypot((a - c) * 111.0, (b - d) * 111.0 * math.cos(math.radians(a)))
used, out = set(), []
for line in open(spec, encoding="utf-8"):
    m = re.search(r"type: (merad|lorad|ewr|shorad)\b.*at: \[([\d.]+), ([\d.]+)\]", line)
    if m:
        la, lo = float(m.group(2)), float(m.group(3))
        best = min(((km(la, lo, p[0], p[1]), i) for i, p in enumerate(pts) if i not in used), default=None)
        if best and best[0] <= maxkm:
            used.add(best[1]); p = pts[best[1]]
            line = line.replace(f"[{m.group(2)}, {m.group(3)}]", f"[{p[0]:.5f}, {p[1]:.5f}]")
            print(f"snapped {best[0]:.1f} km -> {p[2]}")
    out.append(line)
open(spec + ".snapped", "w", encoding="utf-8").writelines(out)
