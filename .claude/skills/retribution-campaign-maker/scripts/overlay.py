"""Draws a spec on real-world maps, to check every placement against reality.

    python overlay.py SPEC.yaml [--out FILE.html]

Writes <id>.overlay.html beside the spec (or FILE). Open it in a browser (the built-in
browser pane cannot open file://: serve the campaigns folder with python -m http.server);
layers: satellite (Esri World Imagery), OpenStreetMap, OpenTopoMap, plus the DCS map's own
town positions; when they exist, the DCS map's own F10 charts (dcs_charts.py build, base
layer "DCS charts") and its built-in SAM/radar emplacements (sam_emplacements.py import).
"DCS map" layers: the F10 map's own roads, railways, rivers, power lines, borders, town
outlines and place names from the DCS map export (geodata.py; no DCS install needed, 10
maps), clipped to the campaign area; roads and towns are on at the start (--no-dcs-map
leaves them out).
No third-party DCS map tile server is used (the old Syria alt-view layer from
maps.bigbeautifulboards.com was removed): DCS's own map comes only from the local charts
and the DCS map export.

Shown: airfields and FOBs (with the 3 km capture ring and the 3.3 km motorpool limit),
every objective by type and side (with a thin line to the base that will OWN it, red if
that base is the other side), supply routes as built (solid = on roads, dashed = straight
gap or hints only), shipping lanes, CTLD zones, and each FOB's helipads as built
(<id>.pads.json from build_campaign.py: the six pads the converter makes, the campaign's
own pads and the footprint checked against OSM buildings; jump with #name=<FOB> pads).

Zoom to a place: append #lat,lon,zoom to the URL (e.g. ...overlay.html#42.228,43.968,14),
or #name=Tskhinvali to jump to a base or objective by name.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ret  # noqa: E402

import yaml  # noqa: E402

TERRAIN_FOLDER = {  # theater key -> folder in DCS World\Mods\terrains
    "afghanistan": "Afghanistan", "caucasus": "Caucasus", "falklands": "Falklands",
    "germanycw": "GermanyColdWar", "iraq": "Iraq", "kola": "Kola", "marianaislands": "MarianaIslands",
    "nevada": "Nevada", "normandy": "Normandy", "persian gulf": "PersianGulf", "sinai": "Sinai",
    "syria": "Syria", "the channel": "TheChannel",
}
DATA = Path(__file__).resolve().parent.parent / "data"


def charts_layer(theater_key: str, out_html: Path, charts_dir: Path | None) -> dict | None:
    """The DCS chart tiles (dcs_charts.py build) as a URL relative to the overlay page."""
    import os

    d = charts_dir or (_ret.CONVERTER / "campaigns" / "_charts" / TERRAIN_FOLDER[theater_key])
    meta = d / "charts.json"
    if not meta.is_file():
        return None
    m = json.loads(meta.read_text(encoding="utf-8"))
    try:
        rel = os.path.relpath(d, out_html.parent).replace("\\", "/")
    except ValueError:  # another drive
        rel = "file:///" + str(d).replace("\\", "/")
    return {"url": rel + "/{z}/{x}/{y}.png", "minZoom": m.get("min_zoom", 6), "maxNativeZoom": m.get("max_zoom", 12),
            "focus": m.get("focus"), "fullZoom": m.get("full_zoom", 10)}


#: export layer -> (overlay name, simplify tolerance m, on at the start)
DCS_MAP_LAYERS = {
    "roads": ("DCS map: roads", 25.0, True),
    "urban_areas": ("DCS map: towns", 25.0, True),
    "railways": ("DCS map: railways", 25.0, False),
    "rivers": ("DCS map: rivers", 40.0, False),
    "power_lines": ("DCS map: power lines", 25.0, False),
    "borders": ("DCS map: borders", 60.0, False),
}


def dcs_map_layer(theater_key: str, pts: list[tuple[float, float]], pad_km: float = 40.0) -> dict | None:
    """The F10 map's vectors (geodata.py export) around the campaign: the bounding box of
    `pts` (lat, lon) plus pad_km. {"layers": {name: {"title", "on", "kind", "items": [...]}},
    "places": [...], "source"} with lat/lon rounded to 5 decimals, or None for a map the export
    does not cover (or no download possible)."""
    import geodata
    import numpy as np
    import shapely

    gd = geodata.for_theater(theater_key)
    if gd is None or not pts:
        return None
    xz = [gd.to_xz(la, lo) for la, lo in pts]
    pad = pad_km * 1000
    box = shapely.box(min(z for _, z in xz) - pad, min(x for x, _ in xz) - pad,
                      max(z for _, z in xz) + pad, max(x for x, _ in xz) + pad)
    inv = gd._proj[1]

    def ll(coords) -> list:
        c = np.asarray(coords, float)
        lon, lat = inv.transform(c[:, 0], c[:, 1])  # (easting = z, northing = x)
        return np.round(np.stack([lat, lon], 1), 5).tolist()

    def parts(g):
        return list(g.geoms) if hasattr(g, "geoms") else [g]

    out: dict = {}
    for name, (title, tol, on) in DCS_MAP_LAYERS.items():
        items = []
        for g in gd.layer(name):
            if not g.intersects(box):
                continue
            for p in parts(shapely.intersection(g, box).simplify(tol)):
                if p.is_empty:
                    continue
                if p.geom_type == "Polygon":
                    items.append([ll(p.exterior.coords)] + [ll(r.coords) for r in p.interiors])
                elif p.geom_type == "LineString" and len(p.coords) >= 2:
                    items.append(ll(p.coords))
        if items:
            out[name] = {"title": title, "on": on, "kind": "polygon" if name == "urban_areas" else "line",
                         "items": items}
    places = [{"name": p["name"], "lat": round(p["lat"], 5), "lon": round(p["lon"], 5)} for p in gd.places
              if box.contains(shapely.Point(p["z"], p["x"]))]
    if not out and not places:
        return None
    return {"layers": out, "places": places, "source": geodata.manifest()["source"]}


def emplacements(theater_key: str) -> list[dict]:
    """SAM/radar emplacements of the DCS map (sam_emplacements.py import), if dumped."""
    f = DATA / "emplacements" / f"{TERRAIN_FOLDER[theater_key]}.json"
    if not f.is_file():
        return []
    return json.loads(f.read_text(encoding="utf-8")).get("sites", [])


def dcs_root() -> Path:
    import os

    for c in (os.environ.get("DCS_PATH"), r"D:\DCS World", r"C:\Program Files\Eagle Dynamics\DCS World",
              r"C:\Program Files\Eagle Dynamics\DCS World OpenBeta"):
        if c and Path(c, "Mods", "terrains").is_dir():
            return Path(c)
    return Path(r"D:\DCS World")


def dcs_towns(theater_key: str) -> list[dict]:
    path = dcs_root() / "Mods" / "terrains" / TERRAIN_FOLDER[theater_key] / "Map" / "towns.lua"
    if not path.is_file():
        return []
    out = []
    rx = re.compile(r'\["([^"]+)"\]\s*=\s*\{\s*latitude\s*=\s*([-\d.]+),\s*longitude\s*=\s*([-\d.]+)')
    for m in rx.finditer(path.read_text(encoding="utf-8", errors="replace")):
        out.append({"name": m.group(1).title(), "lat": float(m.group(2)), "lon": float(m.group(3))})
    return out


def latlon(where, cps: dict, label: str):
    if isinstance(where, (list, tuple)):
        return float(where[0]), float(where[1])
    if isinstance(where, dict) and "lat" in where:
        return float(where["lat"]), float(where["lon"])
    if isinstance(where, dict) and "near" in where:
        base = cps.get(where["near"])
        if base is None:
            sys.exit(f"{label}: near '{where['near']}' unknown")
        b = math.radians(float(where.get("bearing", 0)))
        d = float(where.get("km", 3))
        lat = base[0] + d * math.cos(b) / 110.574
        lon = base[1] + d * math.sin(b) / (111.320 * math.cos(math.radians(base[0])))
        return lat, lon
    sys.exit(f"{label}: bad position {where!r}")


def build(spec_path: Path) -> dict:
    spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    c = spec["campaign"]
    tkey = _ret.theater_key(c["theater"])
    cps: dict[str, tuple[float, float]] = {}
    bases = []
    terrain = _ret.load_terrain(c["theater"]) if spec.get("airfields") else None
    for b in spec.get("airfields", []):
        ap = next(a for a in terrain.airport_list()
                  if str(a.id) == str(b["airport"]) or a.name.lower() == str(b["airport"]).lower())
        ll = ap.position.latlng()
        cps[ap.name] = (ll.lat, ll.lng)
        bases.append({"name": ap.name, "kind": "airfield", "side": b["side"], "lat": ll.lat, "lon": ll.lng,
                      "squadrons": [f"{s['primary']}: {s['aircraft'] if isinstance(s['aircraft'], str) else s['aircraft'][0]}"
                                    for s in b.get("squadrons", [])]})
    for kind in ("fobs", "carriers", "lhas", "off_map"):
        for f in spec.get(kind, []):
            lat, lon = latlon(f["at"], cps, f["name"])
            cps[f["name"]] = (lat, lon)
            bases.append({"name": f["name"], "kind": kind.rstrip("s"), "side": f["side"], "lat": lat, "lon": lon,
                          "squadrons": [f"{s['primary']}: {s['aircraft'] if isinstance(s['aircraft'], str) else s['aircraft'][0]}"
                                        for s in f.get("squadrons", [])]})
    land = [n for n, b in zip(cps, bases) if b["kind"] in ("airfield", "fob")]
    side_of = {b["name"]: b["side"] for b in bases}

    def nearest(lat, lon, naval=False):
        best, bd = None, 1e9
        for b in bases:
            if b["kind"] == "off_map" or (b["kind"] in ("carrier", "lha") and not naval):
                continue
            d = math.hypot((lat - b["lat"]) * 110.6, (lon - b["lon"]) * 111.3 * math.cos(math.radians(lat)))
            if d < bd:
                best, bd = b["name"], d
        return best, bd

    objs = []
    for i, o in enumerate(spec.get("objectives", [])):
        name = o.get("name") or f"{o['type'].upper()}-{i + 1}"
        lat, lon = latlon(o["at"], cps, name)
        owner, d = nearest(lat, lon, naval=o["type"] == "ship")
        objs.append({"name": name, "type": o["type"], "side": o.get("side", "red"), "lat": lat, "lon": lon,
                     "system": o.get("system") or o.get("category", ""), "owner": owner, "owner_side": side_of.get(owner, "?"),
                     "owner_km": round(d, 1)})

    cache_path = spec_path.parent / f"{c['id']}.roads.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.is_file() else {}
    routes = []
    for r in spec.get("routes", []):
        if isinstance(r, (list, tuple)):
            r = {"from": r[0], "to": r[1]}
        key = json.dumps([r["from"], r["to"], [list(map(float, p)) for p in r.get("via", [])]])
        e = cache.get(key)
        via = (e.get("dcs_via") if e and e.get("dcs_via") is not None else (e["via"] if e else r.get("via", [])))
        a_end = (e.get("dcs_start") or e.get("start")) if e else None
        b_end = (e.get("dcs_end") or e.get("end")) if e else None
        pts = ([list(a_end)] if a_end else [list(cps[r["from"]])]) + [list(map(float, v)) for v in via] +               ([list(b_end)] if b_end else [list(cps[r["to"]])])
        front = {side_of.get(r["from"]), side_of.get(r["to"])} == {"blue", "red"}
        routes.append({"name": f"{r['from']} - {r['to']}", "pts": pts, "front": front,
                       "onroad": bool(e), "dcs": bool(e and e.get("dcs_via") is not None),
                       "gaps": (e or {}).get("gaps", []), "hints": r.get("via", []),
                       "km": (e or {}).get("road_km"),
                       "spawns": [s for s in ((e or {}).get("spawn_from") or [], (e or {}).get("spawn_to") or []) if s],
                       "links": [[list(cps[r["from"]]), pts[0]], [pts[-1], list(cps[r["to"]])]] if e else []})
    pads_path = spec_path.parent / f"{c['id']}.pads.json"
    pads = json.loads(pads_path.read_text(encoding="utf-8")) if pads_path.is_file() else []
    lanes = []
    for r in spec.get("shipping_lanes", []):
        lanes.append({"name": f"{r['from']} - {r['to']}", "pts": [list(map(float, v)) for v in r.get("via", [])]})
    return {"title": c["name"], "start": str(c.get("start", "")), "bases": bases, "objectives": objs,
            "routes": routes, "lanes": lanes, "pads": pads, "towns": dcs_towns(tkey), "emplacements": emplacements(tkey),
            "charts": None, "dcs_map": None, "theater_key": tkey}


HTML = r"""<!doctype html><html><head><meta charset="utf-8"><title>__TITLE__</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>html,body,#map{height:100%;margin:0;font:12px system-ui,sans-serif}
.lbl{background:rgba(20,20,20,.75);color:#fff;border:0;box-shadow:none;padding:1px 4px;font-size:11px}
.lbl.blue{color:#9cf}.lbl.red{color:#f99}.lbl.neutral{color:#ddd}.lbl.town{color:#ffd27a;background:rgba(0,0,0,.45)}
.lbl.place{color:#fff;background:rgba(0,0,0,.35);font-size:10px}
.legend{background:#fff;padding:6px 8px;line-height:1.5;border-radius:4px}
.ico{font:bold 10px system-ui;color:#fff;border:2px solid #000;border-radius:3px;text-align:center;line-height:14px}
</style></head><body><div id="map"></div><script>
const D = __DATA__;
const map = L.map('map', {preferCanvas:true});
const sat = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {maxZoom:19, attribution:'Esri World Imagery'});
const osm = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {maxZoom:19, attribution:'&copy; OpenStreetMap'});
const topo = L.tileLayer('https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png', {maxZoom:17, attribution:'OpenTopoMap'});
const roadsRef = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}', {maxZoom:19});
sat.addTo(map); roadsRef.addTo(map);
const col = s => s==='blue' ? '#2f7bff' : s==='red' ? '#ff3030' : '#bbbbbb';
const ABBR = {lorad:'LR',lorad_west:'LR',merad:'MR',merad_west:'MR',shorad:'SR',shorad_west:'SR',aaa:'AA',ewr:'EW',
  armor:'AR',missile:'MS',coastal:'CO',ship:'SH',factory:'FA',ammo:'AM',motorpool:'MP',strike:'ST',oil:'OI',
  command:'C2',comms:'CM',power:'PW'};
const gBases=L.layerGroup().addTo(map), gObj=L.layerGroup().addTo(map), gRoutes=L.layerGroup().addTo(map),
      gRings=L.layerGroup().addTo(map), gOwn=L.layerGroup().addTo(map), gTowns=L.layerGroup(), gHints=L.layerGroup();
const index = {}; const all = [];
for (const b of D.bases) {
  const ll=[b.lat,b.lon]; all.push(ll); index[b.name.toLowerCase()]=ll;
  const sym = b.kind==='airfield'?'✈':b.kind==='fob'?'F':b.kind==='carrier'?'CV':b.kind==='lha'?'LHA':'OFF';
  L.marker(ll,{icon:L.divIcon({className:'',html:`<div class="ico" style="background:${col(b.side)};width:22px">${sym}</div>`,iconSize:[26,18]})})
   .bindTooltip(b.name,{permanent:true,direction:'right',className:'lbl '+b.side})
   .bindPopup(`<b>${b.name}</b> (${b.kind}, ${b.side})<br>${b.squadrons.join('<br>')}<br>${b.lat.toFixed(4)}, ${b.lon.toFixed(4)}`).addTo(gBases);
  if (b.kind==='airfield'||b.kind==='fob') {
    L.circle(ll,{radius:3000,color:col(b.side),weight:1,fill:false,dashArray:'4 4'}).bindTooltip('3 km capture zone').addTo(gRings);
    L.circle(ll,{radius:3300,color:'#ff0',weight:.6,fill:false,opacity:.5}).addTo(gRings);
  }
}
for (const o of D.objectives) {
  const ll=[o.lat,o.lon]; all.push(ll); index[o.name.toLowerCase()]=ll;
  const bad = o.owner_side!==o.side;
  L.marker(ll,{icon:L.divIcon({className:'',html:`<div class="ico" style="background:${col(o.side)};width:18px;border-color:${bad?'#ff0':'#000'}">${ABBR[o.type]||'?'}</div>`,iconSize:[22,18]})})
   .bindTooltip(o.name,{permanent:true,direction:'right',className:'lbl '+o.side})
   .bindPopup(`<b>${o.name}</b><br>${o.type}${o.system?' ('+o.system+')':''}, meant for ${o.side}<br>owned by <b>${o.owner}</b> (${o.owner_side}, ${o.owner_km} km)${bad?'<br><b style=color:red>WRONG SIDE</b>':''}<br>${o.lat.toFixed(5)}, ${o.lon.toFixed(5)}`).addTo(gObj);
  const b = D.bases.find(x=>x.name===o.owner);
  if (b) L.polyline([ll,[b.lat,b.lon]],{color:bad?'#ff0':col(o.owner_side),weight:bad?3:1,opacity:.6}).addTo(gOwn);
}
for (const r of D.routes) {
  const c = r.front ? '#ff8c00' : '#00e5ff';
  L.polyline(r.pts,{color:'#000',weight:6,opacity:.5}).addTo(gRoutes);
  L.polyline(r.pts,{color:c,weight:3,dashArray:r.onroad?null:'8 8'}).bindTooltip(`${r.name}${r.front?' (FRONT)':''}<br>${r.dcs?'snapped to DCS roads':r.onroad?'OSM roads':'NOT ON ROADS (hints only)'}${r.km?'<br>'+r.km+' km':''}`).addTo(gRoutes);
  r.pts.slice(1,-1).forEach(p=>L.circleMarker(p,{radius:3,color:'#fff',weight:1,fillColor:c,fillOpacity:1}).addTo(gRoutes));
  for (const g of r.gaps) L.polyline([g.from,g.to],{color:'#ff00ff',weight:5,dashArray:'2 6'}).bindTooltip(`straight gap ${g.straight_km} km: closed on today's map`).addTo(gRoutes);
  for (const s of r.spawns) L.polyline(s,{color:'#39ff14',weight:4}).bindTooltip('convoy spawn (Scout HMMWV, on road)').addTo(gRoutes);
  for (const l of r.links) L.polyline(l,{color:c,weight:1,dashArray:'2 4',opacity:.8}).addTo(gRoutes);
  for (const h of r.hints) L.circleMarker(h,{radius:6,color:'#ff00ff',weight:2,fill:false}).bindTooltip('via hint').addTo(gHints);
}
const gPads=L.layerGroup().addTo(map);
for (const s of D.pads||[]) {  // FARP sites written by build_campaign.py (<id>.pads.json)
  const bad = !s.osm_clear || !s.landmap_strict;
  L.polygon(s.footprint,{color:bad?'#ff0':'#fff',weight:1.5,dashArray:'4 3',fill:true,fillOpacity:.08})
   .bindTooltip(`${s.fob} ${s.heliport?'on '+s.heliport:'FARP footprint (6 pads + 25 m)'}: ${s.how}<br>${s.osm_clear?'clear of towns, woods and water':'<b>town/wood/water in it, or unchecked</b>'} (${s.source||'OSM'}), ${Math.round((s.open_share||0)*100)}% open ground, landmap ${s.landmap_strict?'clear':'<b>exclusion zone</b>'}${s.warning?'<br>'+s.warning:''}`).addTo(gPads);
  for (const p of s.converter_pads) L.circle(p,{radius:9,color:'#fff',weight:1,fillColor:col(s.side),fillOpacity:.25}).bindTooltip('converted mission pad').addTo(gPads);
  for (const p of s.campaign_pads) L.circle(p,{radius:4,color:'#000',weight:1,fillColor:'#fff',fillOpacity:1}).bindTooltip('campaign pad (Retribution)').addTo(gPads);
  // a FOB on a DCS heliport (ingame.py): the map's buildings it uses, the ZELL launchers, the warehouse
  for (const h of s.buildings||[]) L.circle([h[0],h[1]],{radius:14,color:col(s.side),weight:2,fillOpacity:.35}).bindTooltip(`${s.fob}: ${h[2]} (${h[3]}, the map's own)`).addTo(gPads);
  for (const z of s.zell||[]) L.circle(z,{radius:14,color:'#ff00ff',weight:2,fillOpacity:.35}).bindTooltip('ZELL launcher (placed)').addTo(gPads);
  if (s.supply) L.circle(s.supply,{radius:10,color:'#ff0',weight:2,fillOpacity:.35}).bindTooltip('airwing warehouse (placed)').addTo(gPads);
  const b = D.bases.find(x=>x.name===s.fob);
  if (b) L.polyline([[b.lat,b.lon],[s.lat,s.lon]],{color:'#fff',weight:1,dashArray:'2 4',opacity:.7}).addTo(gPads);
  index[(s.fob+' pads').toLowerCase()] = [s.lat,s.lon];
}
for (const l of D.lanes) L.polyline(l.pts,{color:'#fff',weight:2,dashArray:'10 6'}).bindTooltip('shipping lane '+l.name).addTo(gRoutes);
for (const t of D.towns) L.circleMarker([t.lat,t.lon],{radius:2,color:'#ffd27a'}).bindTooltip(t.name,{permanent:true,direction:'top',className:'lbl town'}).addTo(gTowns);
const bases = {'Satellite':sat,'OpenStreetMap':osm,'Topographic':topo};
if (D.charts) {  // the DCS map's own F10 charts (dcs_charts.py build): what DCS has, not today's world
  bases['DCS charts (F10 map)'] = L.tileLayer(D.charts.url, {minZoom:D.charts.minZoom, maxNativeZoom:D.charts.maxNativeZoom,
    maxZoom:19, attribution:'DCS World raster charts', errorTileUrl:''});
}
const overlays = {'Road names (on satellite)':roadsRef,'Bases':gBases,'Objectives':gObj,'Ownership lines':gOwn,'Routes':gRoutes,
   'Capture rings':gRings,'FOB pads':gPads,'Via hints':gHints,'DCS towns':gTowns};
if (D.emplacements && D.emplacements.length) {  // SAM/radar emplacements built into the DCS map (sam_emplacements.py)
  const gEmp = L.layerGroup().addTo(map);
  for (const e of D.emplacements) L.circleMarker([e.lat,e.lon],{radius:5,color:'#ff00ff',weight:2,fillColor:'#000',fillOpacity:.4})
    .bindTooltip(`DCS emplacement: ${e.type}${e.count>1?' ('+e.count+' parts)':''}`).addTo(gEmp);
  overlays['DCS SAM/radar emplacements'] = gEmp;
}
if (D.dcs_map) {  // the F10 map's own vectors (geodata.py: DCS map export): what DCS draws, not today's world
  const STY = {roads:{color:'#ffb000',weight:2.5,opacity:.9}, railways:{color:'#222',weight:3,dashArray:'6 4',opacity:.9},
    rivers:{color:'#3aa0ff',weight:2,opacity:.9}, power_lines:{color:'#c8c8c8',weight:1,dashArray:'2 3'},
    borders:{color:'#d040ff',weight:2,dashArray:'10 5'}, urban_areas:{color:'#ff7a00',weight:1,fillColor:'#ff7a00',fillOpacity:.25}};
  for (const [k, l] of Object.entries(D.dcs_map.layers)) {
    const g = L.layerGroup();
    for (const it of l.items) (l.kind==='polygon' ? L.polygon(it, STY[k]) : L.polyline(it, STY[k]))
      .bindTooltip(l.title.replace('DCS map: ','DCS F10 map ')).addTo(g);
    if (l.on) g.addTo(map);
    overlays[l.title] = g;
  }
  if (D.dcs_map.places.length) {
    const g = L.layerGroup();
    for (const p of D.dcs_map.places) L.circleMarker([p.lat,p.lon],{radius:2,color:'#fff',weight:1})
      .bindTooltip(p.name,{direction:'top',className:'lbl place'}).addTo(g);
    overlays['DCS map: place names'] = g;
  }
}
L.control.layers(bases, overlays, {collapsed:false}).addTo(map);
const lg = L.control({position:'bottomleft'}); lg.onAdd=()=>{const d=L.DomUtil.create('div','legend');
 d.innerHTML=`<b>${D.title}</b> ${D.start}<br><span style="color:#ff8c00">━</span> front route &nbsp;<span style="color:#00e5ff">━</span> supply route &nbsp;- - - not on roads<br><span style="color:#39ff14">━</span> convoy spawn &nbsp;<span style="color:#f0f">┅</span> straight gap (closed today) &nbsp;yellow = owned by the wrong side<br>FOB pads: big circles = converted mission's 6 pads, dots = campaign pads, dashed box = footprint checked for buildings (yellow = problem)<br>LR/MR/SR SAM · AA · EW radar · AR armour · FA factory · AM ammo · MP motorpool · ST strike · C2/CM/PW IADS · SH ship`;return d}; lg.addTo(map);
function go(){ const h=decodeURIComponent(location.hash.slice(1));
  if (h.startsWith('name=')) { const ll=index[h.slice(5).toLowerCase()]; if (ll) { map.setView(ll,14); return; } }
  const p=h.split(',').map(Number); if (p.length===3 && p.every(x=>!isNaN(x))) { map.setView([p[0],p[1]],p[2]); return; }
  map.fitBounds(L.latLngBounds(all).pad(0.05)); }
window.addEventListener('hashchange',go); go();
</script></body></html>"""


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("spec", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--charts", type=Path, help="DCS chart tile folder (default: campaigns/_charts/<Map>, "
                                               "made by dcs_charts.py build)")
    p.add_argument("--no-dcs-map", action="store_true",
                   help="leave out the F10 map roads/towns/rivers layers (geodata.py DCS map export)")
    a = p.parse_args()
    spec_path = a.spec.resolve()
    data = build(spec_path)
    spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    out = (a.out or spec_path.parent / f"{spec['campaign']['id']}.overlay.html").resolve()
    data["charts"] = charts_layer(data["theater_key"], out, a.charts.resolve() if a.charts else None)
    if not a.no_dcs_map:
        pts = [(b["lat"], b["lon"]) for b in data["bases"] if b["kind"] in ("airfield", "fob")]
        pts += [(o["lat"], o["lon"]) for o in data["objectives"]]
        data["dcs_map"] = dcs_map_layer(data["theater_key"], pts)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(HTML.replace("__TITLE__", data["title"]).replace("__DATA__", json.dumps(data)), encoding="utf-8")
    wrong = [o for o in data["objectives"] if o["owner_side"] != o["side"]]
    off = [r["name"] for r in data["routes"] if not r["onroad"]]
    print(f"Wrote {out}")
    print("file:///" + str(out).replace("\\", "/").replace(" ", "%20"))
    print(f"{len(data['bases'])} bases, {len(data['objectives'])} objectives, {len(data['routes'])} routes, "
          f"{len(data['towns'])} DCS towns, {len(data['emplacements'])} DCS emplacements, DCS charts: "
          + ("yes" if data["charts"] else "no (dcs_charts.py build --spec SPEC)") + ", DCS map vectors: "
          + (", ".join(f"{len(v['items'])} {k}" for k, v in data["dcs_map"]["layers"].items())
             + f", {len(data['dcs_map']['places'])} places" if data["dcs_map"]
             else "no" if a.no_dcs_map else "no (map not in the DCS map export)"))
    for o in wrong:
        print(f"WRONG SIDE: {o['name']} is meant for {o['side']} but {o['owner']} ({o['owner_side']}) owns it")
    for r in off:
        print(f"NOT ON ROADS: {r} (run roads.py)")
    fobs = [b["name"] for b in data["bases"] if b["kind"] == "fob"]
    sited = {s["fob"]: s for s in data["pads"]}
    for n in fobs:
        s = sited.get(n)
        if s is None:
            print(f"PADS NOT DRAWN: {n} (no {spec['campaign']['id']}.pads.json entry: rebuild with build_campaign.py)")
        elif not s["osm_clear"] or not s["landmap_strict"]:
            print(f"PADS CHECK: {n} pads are not on clear ground ({s['warning'] or 'see the overlay'})")
    # F10 map preview (ideas Doc 2026-12-29): the converter draws each strike site as a ring and a
    # label; labels of sites too close together pile up at theatre zoom. Seen here, before DCS.
    try:
        import layers
        import targets

        S = layers.read_spec(spec_path)
        clashes = targets.label_clashes(targets.positions(S, spec_path.parent / "build_report.txt"))
        print(f"F10 LABELS: {len(clashes)} pairs of strike-site labels would overlap at theatre zoom"
              + (": " + ", ".join(f"{a} / {b}" for a, b in clashes[:8]) + (" ..." if len(clashes) > 8 else "")
                 if clashes else ""))
    except Exception as ex:  # noqa: BLE001 - a preview, never a reason to fail the overlay
        print(f"(F10 label preview skipped: {type(ex).__name__}: {ex})")


if __name__ == "__main__":
    main()
