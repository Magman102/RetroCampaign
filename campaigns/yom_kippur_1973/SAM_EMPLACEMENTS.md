# Putting SAM sites on the Sinai map's built-in emplacements

Findings: DCS Sinai ships pre-built SAM/radar emplacements as map scenery (shown as missile/radar
icons in the Geo Names layer); most are empty until a mission puts units on them. Their
coordinates are inside the encrypted/binary terrain data (Map/SinaiMap.gn4, Scenes/*.scn5), not
in any readable file. Retribution/the converter place SAM groups at the placeholder's lat/lon.

Method: 1) open any Sinai mission, run dump_sam_scenery.lua (logs SAMDUMP lines to dcs.log, no
MissionScripting change needed). 2) python -I snap_sam_sites.py dcs.log yom_kippur_1973.spec.yaml
3) copy the .snapped file over the spec, rebuild + revalidate.
Map tiles: D:\DCS World\Mods\terrains\Sinai\RasterCharts\rasterCharts.zip (1309 DDS chart
tiles, 1024px; Pillow opens them) - printed-chart style, not satellite.
