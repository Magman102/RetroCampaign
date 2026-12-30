-- Building dump for Syria (retribution-campaign-maker scenery.py)
-- Writes every SCENERY object in the area whose type matches a pattern to dcs.log as
--   SCNDUMP <id> <type> <lat> <lon> <length_m> <width_m> <height_m>
-- plus SCNDUMP_TYPE <type> <count> for every type seen and SCNDUMP_DONE <n> at the end.
-- env.info only: no MissionScripting.lua change needed.
local patterns = { "power", "station", "substation", "transformer", "cooling", "turbine", "fuel", "oil", "tank", "petrol", "gas", "refin", "derrick", "pump", "ammo", "bunker", "arsenal", "magazin", "tower", "radio", "antenna", "mast", "comm", "relay", "tv", "hq", "command", "admin", "govern", "factory", "plant", "works", "mill", "cement", "steel", "industr", "boiler", "chimney", "compressor", "warehouse", "storage", "depot", "hangar", "shed", "silo", "elevator", "barrack", "kaserne", "workshop", "garage", "kraftwerk", "kombinat", "lager" }
local x0, x1, z0, z1, step = -410000, 70000, -170000, 170000, 10000
local cells = {}
for x = x0, x1 - 1, step do for z = z0, z1 - 1, step do cells[#cells + 1] = { x = x, z = z } end end
local n, seen, i, done = 0, {}, 0, {}
local function match(t)
  local l = string.lower(t)
  for _, p in ipairs(patterns) do if string.find(l, p, 1, true) then return true end end
  return false
end
local function found(o)
  local ok, t = pcall(function() return o:getTypeName() end)
  t = (ok and t) or "?"
  seen[t] = (seen[t] or 0) + 1
  if match(t) then
    local okn, id = pcall(function() return o:getName() end)
    id = (okn and id) or "?"
    if not done[id] then
      done[id] = true
      local p = o:getPoint()
      local lat, lon = coord.LOtoLL(p)
      local L, W, H = 0, 0, 0
      local okd, d = pcall(function() return o:getDesc() end)
      if okd and d and d.box then
        L = d.box.max.x - d.box.min.x; W = d.box.max.z - d.box.min.z; H = d.box.max.y - d.box.min.y
      end
      env.info(string.format("SCNDUMP %s %s %.6f %.6f %.0f %.0f %.0f", tostring(id), string.gsub(t, "%s", "_"),
        lat, lon, L, W, H))
      n = n + 1
    end
  end
  return true
end
local function nextCells()
  for _ = 1, 3 do
    i = i + 1
    local c = cells[i]
    if not c then
      for t, k in pairs(seen) do env.info("SCNDUMP_TYPE " .. string.gsub(t, "%s", "_") .. " " .. k) end
      env.info("SCNDUMP_DONE " .. n)
      trigger.action.outText("Building dump done: " .. n .. " buildings (see dcs.log)", 30)
      return nil
    end
    local vol = { id = world.VolumeType.BOX, params = {
      min = { x = c.x, y = -500, z = c.z }, max = { x = c.x + step, y = 6000, z = c.z + step } } }
    pcall(world.searchObjects, Object.Category.SCENERY, vol, found)
  end
  if i % 60 == 0 then trigger.action.outText("Building dump: " .. i .. "/" .. #cells .. " squares", 5) end
  return timer.getTime() + 0.1
end
env.info("SCNDUMP_START Syria " .. #cells .. " squares")
timer.scheduleFunction(nextCells, nil, timer.getTime() + 1)
