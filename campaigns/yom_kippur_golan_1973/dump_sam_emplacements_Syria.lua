-- SAM/radar emplacement dump for Syria (retribution-campaign-maker sam_emplacements.py)
-- Searches the map's SCENERY in 50 km squares, a few per second, and writes every object
-- whose type name matches one of the patterns to dcs.log as
--   SAMDUMP <type> <lat> <lon>
-- plus SAMDUMP_TYPE <type> <count> for every scenery type seen, and SAMDUMP_DONE <n> at the end.
-- env.info only: no MissionScripting.lua change needed.
local patterns = { "sam", "s%-?75", "s%-?125", "s%-?200", "sa%-?%d", "hawk", "nike", "radar", "revet", "emplac", "launcher pad" }
local cx, cz, half, step = -38612, 35177, 550000, 50000
local cells = {}
for x = cx - half, cx + half - 1, step do
  for z = cz - half, cz + half - 1, step do cells[#cells + 1] = { x = x, z = z } end
end
local n, seen, i = 0, {}, 0
local function match(t)
  local l = string.lower(t)
  for _, p in ipairs(patterns) do if string.find(l, p) then return true end end
  return false
end
local function found(o)
  local ok, t = pcall(function() return o:getTypeName() end)
  t = (ok and t) or "?"
  seen[t] = (seen[t] or 0) + 1
  if match(t) then
    local p = o:getPoint()
    local lat, lon = coord.LOtoLL(p)
    env.info(string.format("SAMDUMP %s %.6f %.6f", string.gsub(t, "%s", "_"), lat, lon))
    n = n + 1
  end
  return true
end
local function nextCells()
  for _ = 1, 4 do
    i = i + 1
    local c = cells[i]
    if not c then
      for t, k in pairs(seen) do env.info("SAMDUMP_TYPE " .. string.gsub(t, "%s", "_") .. " " .. k) end
      env.info("SAMDUMP_DONE " .. n)
      trigger.action.outText("SAM emplacement dump done: " .. n .. " objects (see dcs.log)", 30)
      return nil
    end
    local vol = { id = world.VolumeType.BOX, params = {
      min = { x = c.x, y = -500, z = c.z }, max = { x = c.x + step, y = 6000, z = c.z + step } } }
    pcall(world.searchObjects, Object.Category.SCENERY, vol, found)
  end
  if i % 40 == 0 then trigger.action.outText("SAM emplacement dump: " .. i .. "/" .. #cells .. " squares", 5) end
  return timer.getTime() + 0.2
end
env.info("SAMDUMP_START Syria " .. #cells .. " squares")
timer.scheduleFunction(nextCells, nil, timer.getTime() + 1)
