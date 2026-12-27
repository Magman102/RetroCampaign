-- Dumps SAM/radar emplacement scenery (SAM_MOUND_0x, NATS_RADAR_01) to dcs.log as SAMDUMP lines.
-- Env.info only: no MissionScripting change. Scans 60 km tiles, one per 0.5 s, so DCS never
-- freezes (a single huge box froze it). Set CENTRE/RADIUS_KM for the area. SAMDUMP_DONE = finished.
local CENTRE_LAT, CENTRE_LON, RADIUS_KM = 30.5, 33.0, 450   -- Sinai; Golan: 33.0, 36.0, 200
local T = 60000
local c = coord.LLtoLO(CENTRE_LAT, CENTRE_LON)
local R = RADIUS_KM * 1000
local tiles = {}
for x = c.x - R, c.x + R - 1, T do for z = c.z - R, c.z + R - 1, T do tiles[#tiles+1] = {x, z} end end
local i, n = 1, 0
local function step()
  local t = tiles[i]
  if not t then env.info("SAMDUMP_DONE " .. n); return nil end
  local vol = {id = world.VolumeType.BOX, params = {min = {x = t[1], y = -100, z = t[2]}, max = {x = t[1] + T, y = 5000, z = t[2] + T}}}
  world.searchObjects(Object.Category.SCENERY, vol, function(o)
    local ty = o:getTypeName() or ""
    if string.find(ty, "^SAM_MOUND_0%d$") or ty == "NATS_RADAR_01" then
      local lat, lon = coord.LOtoLL(o:getPoint())
      env.info(string.format("SAMDUMP %s %.5f %.5f", ty, lat, lon)); n = n + 1
    end
    return true
  end)
  i = i + 1
  return timer.getTime() + 0.5
end
timer.scheduleFunction(step, nil, timer.getTime() + 2)
