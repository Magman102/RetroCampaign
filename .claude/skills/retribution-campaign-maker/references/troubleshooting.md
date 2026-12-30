# Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Faction "does not load: KeyError 'X'" | X is not a Retribution name: `catalog.py` it |
| Objective owned by the wrong side | It is nearer an enemy base: move it or add a base |
| `Motorpool ... inside its capture zone` | Move it > 3.3 km from the base |
| No fronts | No route joins a blue base to a red base |
| Squadron replaced by another type | Aircraft not in the owning faction |
| `Override in ground_forces failed for X` (site becomes another SAM) | Preset X is a mod group Retribution strips (SA-17: High Digit SAMs), not in the faction, or not the objective's task: use a stock preset of that task; the validator reports all three |
| Campaign not in Retribution's wizard | Bad yaml, or version not "10.9"; see the Retribution log |
| `F-100D.lua` / `modern_nato_stock.json` errors | PC noise, not the campaign (see rules) |
| Big maps slow | Sinai/Syria/Iraq/Kola/Afghanistan terrain loads take 1-3 min: run in background |
| No "DCS charts" layer in the overlay | `dcs_charts.py build --spec <spec>` first (tiles in `campaigns\_charts\<Map>`), then rerun overlay.py |
| DCS charts off by a tile or a sheet | The `.sup5` transform comes BEFORE each tile name (see dcs_charts.py); check with a `tile` render at an airfield |
| `RUNWAY ... < N m needed` / `not paved` | Move the squadron to a longer paved field, or `runways.py set` a sourced value if the data is wrong |
| `RUNWAY ... length unknown` | `runways.py ourairports <map>`, `runways.py osm <map> --names X`, DCS dump (`runways.py lua`), or research + `set` |
| An airfield DCS has is "not on the map" | Retribution's pydcs predates it. Upstream pydcs (github.com/pydcs/dcs, `dcs/terrain/<map>/airports.py`) may have it: check that every existing id/name is unchanged, back up and replace the converter venv's `dcs/terrain/<map>/airports.py` (done for GermanyCW, see its PATCHED.txt), rebuild `airport_cache.py <map>`. The Retribution desktop app (PyInstaller build) still cannot load such a campaign: say so |
| `scenery` objective skipped: no buildings | No `scenery.py import` for that map/area yet, or nothing of that category within `radius_m`: `scenery.py find` |
| `SceneryGroupError` in the Retribution load | A blue category zone with no white zone inside or a bad category: rebuild from the spec (never hand-edit zones) |
| `no clear ground within 1500 m` | City site or big forest on the charts: move it in the spec to open ground nearby (`site_check.py LAT LON --half H --max 5000`, `dcs_landclass.py png` to look), or `max_shift_m` |
| A spot the charts call clear is in a village or copse | The charts do not draw villages or small woods: move it by hand (satellite layer), `fixed: true` if needed, or `--osm` |
| Many `OFF-ROAD` route points | With the DCS road graph (rn4) there should be none: a `LEFT` line means no DCS road links the neighbours within 3x the straight line - add a `via` on a road DCS has (`rn4.py at MAP LAT LON`) and rerun roads.py. On the chart fallback: minor roads are not on the 1:500k charts; `roads.py --snap-charts` for the near ones; check in the mission editor |
| `checked: DCS map export 100 m` | No DCS on this computer (the cloud): placement used the coarse map export (geodata.py). Fine for drafts; rebuild on the PC before flying |
| Builder says `NO DCS charts` | DCS not at D:\DCS World (set DCS_PATH) or the map's RasterCharts missing: placement falls back to the landmap only; use `--osm` |
| `DCS will refuse the ground under N of 6 pads` | Too steep, or on a road: pick another spot with `pad_ground.py`, set `pad_at`. In dcs.log the same fault reads `helipads stand on a map building, water or a slope` and names the nearest good ground |
| FOB pads or compound beside the map's own | An old build: rebuild it. `heliport: "H FRG 04"` names one farther than 1.5 km; the FOB must stay within 2.8 km of it |
| `IN-GAME ...: DCS has no heliport ... and no barracks` | Nothing of DCS's there: `ingame.py find <map> LAT LON --km 25` for the nearest, or keep our pads |
| `stands on one of DCS's prepared SAM sites` | A FOB, target or armour on launcher pads: move it (`ingame.py find`), then `sam_emplacements.py snap` |
| `snap` finds nothing | No `import` for that map yet, or the map names its sites differently: re-run `lua --match ...` with names from the `import` type list |
| `strike targets crowded` / `on top of other objectives` (layers.py check, validator) | Strike targets of one side closer than 3 km, or within 1.5 km of anything but their own air defence: merge them into one compound (`categories:`), or move one into its depth band (targets.py) |
| `objectives inside 3 km of a base` | Only the base's own AAA / SHORAD and the builder's airfield target stand there: move the rest out (Retribution already targets runways and parked aircraft) |
| `ownership margin` | The target is less than 5 km nearer its own base than an enemy base; the builder's 1.5 km clear-ground move can hand it to the enemy: move it back |
| `a strike placeholder, but the real bridge ...` | Use the map object: `type: scenery, category: bridge` (rail and port: `ware`; refinery: `fuel`) |
| Scorecard says `poor` (end of validate.log) | Compare with Starfighter 1968 (`targets.py SPEC`, `regress.py`); the warnings above it name the objectives |
| No bridges proposed by `layers.py plan` | The map's building dump predates bridges (Germany, Syria, Sinai dumps of December): fly the short bridge dump for it (`scenery.py lua MAP --match bridge,most,mst --miz`), then `import` |
| Cloud placement too coarse | `tiles_export.py MAP` on the PC with DCS, commit `data/tiles/`; the cloud then reads the PC's terrain layers |
