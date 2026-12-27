-- Run once in the DCS mission editor / any Sinai mission (DO SCRIPT FILE, or paste in a
-- "ONCE, time more 2" trigger). Writes every scenery object in the Suez/Sinai box whose
-- type name looks like a SAM/radar emplacement to dcs.log (Saved Games\DCS\Logs\dcs.log).
-- It uses env.info only, so it needs NO change to MissionScripting.lua.
-- Then: grep "SAMDUMP" dcs.log > dump.txt  and  run  snap_sam_sites.py dump.txt
local c = {x = 0, z = 0}
local ll = coord.LLtoLO(33.2, 36.2)       -- centre of the Golan/Damascus zone
local vol = {id = world.VolumeType.BOX,
  params = {min = {x = ll.x - 200000, y = -100, z = ll.z - 200000},
            max = {x = ll.x + 200000, y = 5000, z = ll.z + 200000}}}
local n, seen = 0, {}
world.searchObjects(Object.Category.SCENERY, vol, function(o)
  local t = o:getTypeName() or "?"
  seen[t] = (seen[t] or 0) + 1
  if string.find(string.lower(t), "sam") or string.find(string.lower(t), "s75")
     or string.find(string.lower(t), "s%-75") or string.find(string.lower(t), "s125")
     or string.find(string.lower(t), "radar") or string.find(string.lower(t), "revet") then
    local p = o:getPoint()
    local lat, lon = coord.LOtoLL(p)
    env.info(string.format("SAMDUMP %s %.5f %.5f", t, lat, lon))
    n = n + 1
  end
  return true
end)
for t, k in pairs(seen) do env.info("SAMDUMP_TYPE " .. t .. " " .. k) end
env.info("SAMDUMP_DONE " .. n)
