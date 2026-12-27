-- rc_shop: support called by F10 map mark, at any time (Foothold's buy menu,
-- MA_Setup_Sinai_extended.lua :2135-3120; owner: free, no budget, and no menu step:
-- "if you know what to type you don't need the menu"). Limits and cooldowns apply.
-- The marks here (the tanker and JTAC ones are in rc_support and rc_jtac):
--   strike             cruise missiles, one at every enemy unit and building within
--                      shop.cruise.targetRadiusM (5 km) of the mark, from a ship put out
--                      of sight on the nearest open sea (idea 32)
--   smoke [colour]     smoke at the mark (idea 39)
--   -smoke [colour]    the same in Foothold's form (its Zeus.lua): red unless a colour
--                      is given, and red for a colour it does not know
--   smoke enemy        red smoke on 3 enemy positions within 5 km (Foothold's smoke item)
--   flare              3 red flares in 3 bursts over enemy positions within 5 km
--   illum              3 illumination bombs over them (or over the mark)
--   boom / drogue / il78 / il76   short for "tanker boom ..." and so on
-- What can be called, and when, is in F10 Campaign > Support > Status (rc_support).
-- Raw DCS API: trigger.action.smoke / signalFlare / illuminationBomb,
-- land.getSurfaceType, coalition.addGroup (ship), controller pushTask FireAtPoint
-- (weaponType 2097152 = cruise missile, as MOOSE ARTY), world.searchObjects,
-- timer.scheduleFunction. NOT TESTED IN DCS.

RC.shop = {}
local H = RC.shop
local D = RC.dcs
local S = RC.state

H.lastUse = {} -- "side|item" -> time (cooldowns)
H.lastSmoke = {} -- player name or side -> time of the last smoke mark
H.serial = 0
H.stats = { refused = 0, strikes = 0, smokeMarks = 0, markers = 0 }

local NM = 1852
local SMOKE = { green = 0, red = 1, white = 2, orange = 3, blue = 4 }
local SMOKE_NAME = { [0] = "Green", [1] = "Red", [2] = "White", [3] = "Orange", [4] = "Blue" }
local FOOTHOLD_SMOKE = 1 -- "-smoke" with no colour, or one it does not know, is red (Foothold Zeus.lua)

local function cfg()
	return RC.config.shop
end

local function dist(a, b)
	local dx, dy = a.x - b.x, a.y - b.y
	return math.sqrt(dx * dx + dy * dy)
end

local function groundY(p)
	if land and land.getHeight then
		local ok, h = pcall(land.getHeight, { x = p.x, y = p.z })
		if ok and type(h) == "number" then
			return h
		end
	end
	return p.y or 0
end

local function cooldownLeft(side, item)
	local seconds = cfg().cooldownSeconds[item] or 0
	local at = H.lastUse[side .. "|" .. item]
	if not at or seconds <= 0 then
		return 0
	end
	return math.max(0, at + seconds - D.now())
end

local function used(side, item)
	H.lastUse[side .. "|" .. item] = D.now()
end

local function wait(seconds)
	return string.format("next in %d min", math.ceil(seconds / 60))
end

---------------------------------------------------------------------------
-- Idea 32: cruise missile strike from a ship at sea
---------------------------------------------------------------------------

local function isWater(p)
	local ok, s = pcall(land.getSurfaceType, { x = p.x, y = p.y })
	return ok and s == land.SurfaceType.WATER
end

-- The nearest open water to `target` within range: rings of shop.cruise.searchStepKm,
-- shop.cruise.searchBearings each, the spot and 2 km around it all water.
function H.findSea(target)
	local c = cfg().cruise
	if not (land and land.getSurfaceType and land.SurfaceType) then
		return nil
	end
	for r = c.minRangeKm, c.maxRangeKm, c.searchStepKm do
		for i = 0, c.searchBearings - 1 do
			local a = 2 * math.pi * i / c.searchBearings
			local p = { x = target.x + math.cos(a) * r * 1000, y = target.y + math.sin(a) * r * 1000 }
			if isWater(p) and isWater({ x = p.x + 2000, y = p.y }) and isWater({ x = p.x - 2000, y = p.y })
				and isWater({ x = p.x, y = p.y + 2000 }) and isWater({ x = p.x, y = p.y - 2000 }) then
				return p, r
			end
		end
	end
	return nil
end

local CARDINAL = { "north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west" }
local function cardinal(from, to)
	local deg = math.deg(math.atan2(to.y - from.y, to.x - from.x)) % 360
	return CARDINAL[math.floor(((deg + 22.5) % 360) / 45) + 1]
end

-- Every enemy within shop.cruise.targetRadiusM of the mark: ground units (front groups,
-- base defences, through rc_jtac) and statics (buildings, depots; world.searchObjects),
-- air defence first, then the nearest; at most shop.cruise.maxMissiles.
local RANK = { ad = 1, armour = 2, artillery = 3, other = 4, infantry = 5 }
function H.cruiseTargets(side, target)
	local c = cfg().cruise
	local out = {}
	for _, u in ipairs(RC.jtac.enemyUnitsNear(side, target, c.targetRadiusM, nil)) do
		out[#out + 1] = { name = u.unit, point = u.point, what = u.typeName, rank = RANK[u.kind] or 4, d = u.d }
	end
	if world and world.searchObjects and Object and Object.Category and Object.Category.STATIC and world.VolumeType then
		local enemyId = D.sideId(RC.theater.enemy(side))
		local volume = { id = world.VolumeType.SPHERE,
			params = { point = { x = target.x, y = groundY({ x = target.x, z = target.y }), z = target.y }, radius = c.targetRadiusM } }
		pcall(world.searchObjects, Object.Category.STATIC, volume, function(obj)
			local okC, coa = pcall(obj.getCoalition, obj)
			local okE, exists = pcall(obj.isExist, obj)
			local okL, life = pcall(obj.getLife, obj)
			if okC and coa == enemyId and okE and exists and (not okL or (life or 0) > 0) then
				local okN, name = pcall(obj.getName, obj)
				local okT, typeName = pcall(obj.getTypeName, obj)
				local pt = obj:getPoint()
				out[#out + 1] = { name = okN and name or "?", point = pt, what = okT and typeName or "building", rank = 3.5,
					d = dist(target, { x = pt.x, y = pt.z }) }
			end
			return true
		end)
	end
	table.sort(out, function(a, b)
		if a.rank ~= b.rank then
			return a.rank < b.rank
		end
		if a.d ~= b.d then
			return a.d < b.d
		end
		return a.name < b.name
	end)
	while #out > c.maxMissiles do
		table.remove(out)
	end
	return out
end

local function summary(targets)
	local counts, order = {}, {}
	for _, t in ipairs(targets) do
		if not counts[t.what] then
			order[#order + 1] = t.what
		end
		counts[t.what] = (counts[t.what] or 0) + 1
	end
	local parts = {}
	for i, what in ipairs(order) do
		if i > 5 then
			parts[#parts + 1] = "..."
			break
		end
		parts[#parts + 1] = what .. " x" .. counts[what]
	end
	return table.concat(parts, ", ")
end

-- One missile at each enemy target within targetRadiusM of `target`, from a ship on the
-- nearest open sea: one FireAtPoint per target, shop.cruise.salvoSeconds apart.
function H.cruiseStrike(side, target, by)
	local c = cfg().cruise
	local targets = H.cruiseTargets(side, target)
	if #targets == 0 then
		return string.format("No enemy known within %.0f km of that mark.", c.targetRadiusM / 1000), false
	end
	local sea, rangeKm = H.findSea(target)
	if not sea then
		return string.format("No open sea within %d km of that mark: cruise missiles come from a ship.", c.maxRangeKm), false
	end
	H.serial = H.serial + 1
	local name = string.format("RC|CRUISE|%s|%d", side, H.serial)
	local heading = math.atan2(target.y - sea.y, target.x - sea.x) % (2 * math.pi)
	local ok = D.addGroup(S.countryId(side), Group.Category.SHIP, {
		name = name, x = sea.x, y = sea.y, visible = false, hidden = c.hidden,
		units = { { name = name .. "|1", type = c.shipType[side] or c.shipType.blue, x = sea.x, y = sea.y, heading = heading, skill = "Excellent" } },
		route = { points = { { x = sea.x, y = sea.y, type = "Turning Point", action = "Turning Point", speed = 0 } } },
	})
	if not ok then
		return "The strike could not be set up; the server log has the details.", false
	end
	H.stats.strikes = H.stats.strikes + 1
	used(side, "cruise")
	local function controllerOf()
		local okG, group = pcall(Group.getByName, name)
		return okG and group and group:getController() or nil
	end
	timer.scheduleFunction(function()
		local controller = controllerOf()
		if controller then
			pcall(controller.setCommand, controller, { id = "SetInvisible", params = { value = true } })
			pcall(controller.setCommand, controller, { id = "SetImmortal", params = { value = true } })
		end
		return nil
	end, nil, D.now() + 1)
	for i, t in ipairs(targets) do
		local p = { x = t.point.x, y = t.point.z }
		timer.scheduleFunction(function()
			local controller = controllerOf()
			if controller then
				D.try("cruise fire", controller.pushTask, controller, { id = "FireAtPoint", params = {
					point = p, x = p.x, y = p.y, radius = c.aimRadiusM, zoneRadius = c.aimRadiusM,
					expendQty = 1, expendQtyEnabled = true, weaponType = 2097152, alt_type = 1, -- ENUMS.WeaponFlag.CruiseMissile
				} })
			end
			return nil
		end, nil, D.now() + 2 + (i - 1) * c.salvoSeconds)
	end
	timer.scheduleFunction(function()
		local okG, group = pcall(Group.getByName, name)
		if okG and group then
			pcall(group.destroy, group)
		end
		return nil
	end, nil, D.now() + 2 + #targets * c.salvoSeconds + c.despawnSeconds)
	local minutes = math.max(1, math.floor(rangeKm * 1000 / (c.missileKts * NM / 3600) / 60 + 0.5))
	D.log(string.format("shop: %s cruise strike by %s, %d targets, ship %s %.0f km away", side, tostring(by), #targets, name, rangeKm))
	return string.format("Cruise missile strike%s: %d missile%s, one at each enemy within %.0f km of the mark (%s), from a ship %d km %s; first impact in about %d min.",
		by and (" for " .. by) or "", #targets, #targets == 1 and "" or "s", c.targetRadiusM / 1000, summary(targets), rangeKm,
		cardinal(target, sea), minutes), true
end

-- Map mark "strike": cruise missiles at every enemy within 5 km of the mark.
function H.markStrike(ctx)
	local c = cfg().cruise
	if not c.enabled then
		return "Cruise missile strikes are switched off on this server."
	end
	local left = cooldownLeft(ctx.side, "cruise")
	if left > 0 then
		H.stats.refused = H.stats.refused + 1
		return string.format("The ships are reloading: the next strike in %d min.", math.ceil(left / 60))
	end
	local text, done = H.cruiseStrike(ctx.side, ctx.pos, ctx.player)
	if done then
		D.try("outTextForCoalition", trigger.action.outTextForCoalition, ctx.coalitionId, text, 20)
	end
	return text
end

---------------------------------------------------------------------------
-- Smoke, flares, illumination (idea 39; Foothold's smoke / flare / illum items)
---------------------------------------------------------------------------

-- Up to n random units, one per group first.
local function pickUnits(units, n)
	local pool = {}
	for i, u in ipairs(units) do
		pool[i] = u
	end
	for i = #pool, 2, -1 do
		local j = math.random(1, i)
		pool[i], pool[j] = pool[j], pool[i]
	end
	local out, usedGroup, taken = {}, {}, {}
	for pass = 1, 2 do
		for i, u in ipairs(pool) do
			if #out >= n then
				return out
			end
			if not taken[i] and (pass == 2 or not usedGroup[u.group]) then
				out[#out + 1] = u
				taken[i], usedGroup[u.group] = true, true
			end
		end
	end
	return out
end

-- Red smoke, red flares or illumination on enemy positions within markers.radiusM
-- of `center` ({ x, y }). item = "smoke" | "flare" | "illum". Returns the reply.
function H.markers(side, item, center)
	local left = cooldownLeft(side, item)
	if left > 0 then
		H.stats.refused = H.stats.refused + 1
		return "Not yet: " .. wait(left) .. "."
	end
	local c = cfg().markers
	if not c[item] then
		return "That is switched off on this server."
	end
	local units = RC.jtac.enemyUnitsNear(side, center, c.radiusM, nil)
	if #units == 0 and item ~= "illum" then
		return string.format("No enemy known within %.0f km of the mark.", c.radiusM / 1000)
	end
	local picks = pickUnits(units, c.count)
	used(side, item)
	H.stats.markers = H.stats.markers + 1
	local plural = #picks == 1 and "" or "s"
	if item == "smoke" then
		for _, u in ipairs(picks) do
			D.try("smoke", trigger.action.smoke, { x = u.point.x, y = groundY(u.point), z = u.point.z }, 1)
		end
		return string.format("Red smoke on %d enemy position%s near the mark.", #picks, plural)
	elseif item == "flare" then
		local red = (trigger.flareColor and trigger.flareColor.Red) or 1
		for _, u in ipairs(picks) do
			local p = { x = u.point.x, y = groundY(u.point), z = u.point.z }
			for burst = 0, c.flareBursts - 1 do
				timer.scheduleFunction(function()
					D.try("signalFlare", trigger.action.signalFlare, p, red, math.random(0, 359))
					return nil
				end, nil, D.now() + burst * c.flareBurstSeconds + 0.1)
			end
		end
		return string.format("Red flares over %d enemy position%s near the mark.", #picks, plural)
	end
	-- Illumination: over the positions, or over the mark if none is known.
	local points = {}
	for _, u in ipairs(picks) do
		points[#points + 1] = u.point
	end
	if #points == 0 then
		points[1] = { x = center.x, y = 0, z = center.y }
	end
	for _, p in ipairs(points) do
		D.try("illuminationBomb", trigger.action.illuminationBomb, { x = p.x, y = groundY(p) + c.illumHeight, z = p.z }, c.illumPower)
	end
	return string.format("%d illumination bomb%s over %s.", #points, #points == 1 and "" or "s", #picks > 0 and "enemy positions near the mark" or "the mark")
end

-- Map mark "smoke [colour]" (at the mark) or "smoke enemy" (on enemy positions).
function H.markSmoke(ctx)
	if ctx.args[1] == "enemy" or ctx.args[1] == "enemies" then
		return H.markers(ctx.side, "smoke", ctx.pos)
	end
	local c = cfg().markSmoke
	if not c.enabled then
		return "Smoke by map mark is switched off on this server."
	end
	local who = ctx.player or ctx.side
	local now = D.now()
	local at = H.lastSmoke[who]
	if at and now - at < c.cooldownSeconds then
		return string.format("Next smoke in %d s.", math.ceil(c.cooldownSeconds - (now - at)))
	end
	local color = SMOKE[ctx.args[1] or ""] or (ctx.dashed and FOOTHOLD_SMOKE or c.defaultColor)
	local p = { x = ctx.pos.x, y = 0, z = ctx.pos.y }
	D.try("smoke", trigger.action.smoke, { x = p.x, y = groundY(p), z = p.z }, color)
	H.lastSmoke[who] = now
	H.stats.smokeMarks = H.stats.smokeMarks + 1
	return SMOKE_NAME[color] .. " smoke at the mark."
end

-- Lines for Campaign > Support > Status ("By map mark, any time").
function H.readyLines(side)
	local out = {}
	if cfg().cruise.enabled then
		local left = cooldownLeft(side, "cruise")
		out[#out + 1] = "Cruise missile strike (\"strike\"): " .. (left > 0 and wait(left) or "ready")
	end
	local parts = {}
	for _, item in ipairs({ "smoke", "flare", "illum" }) do
		if cfg().markers[item] then
			local left = cooldownLeft(side, item)
			parts[#parts + 1] = string.format("%s %s", item == "smoke" and "smoke enemy" or item, left > 0 and wait(left) or "ready")
		end
	end
	if #parts > 0 then
		out[#out + 1] = "Markers on enemies: " .. table.concat(parts, ", ")
	end
	return out
end

function H.start()
	local c = cfg()
	if not c.enabled then
		D.log("shop: switched off in the config")
		return
	end
	if not RC.marks then
		return
	end
	local M = RC.marks
	-- Short forms of "tanker boom ..." and so on.
	for _, word in ipairs({ "boom", "drogue", "il78", "il76" }) do
		M.register(word, function(ctx)
			table.insert(ctx.args, 1, word)
			return RC.support.markTanker(ctx)
		end)
	end
	local km = string.format("%.0f km", c.cruise.targetRadiusM / 1000)
	if c.cruise.enabled then
		M.register("strike", H.markStrike)
		M.addHelp("Strikes and markers", "strike", "cruise missiles at every enemy unit and building within " .. km .. " of the mark")
	end
	M.register("smoke", H.markSmoke)
	if c.markSmoke.enabled then
		M.addHelp("Strikes and markers", "smoke blue", "smoke at the mark (green, red, white, orange or blue)")
		M.addHelp("Strikes and markers", "-smoke", "Foothold's form: red smoke at the mark (or -smoke blue and so on)")
	end
	if c.markers.smoke then
		M.addHelp("Strikes and markers", "smoke enemy", "red smoke on enemy positions within " .. string.format("%.0f km", c.markers.radiusM / 1000))
	end
	if c.markers.flare then
		M.register("flare", function(ctx) return H.markers(ctx.side, "flare", ctx.pos) end)
		M.register("flares", function(ctx) return H.markers(ctx.side, "flare", ctx.pos) end)
		M.addHelp("Strikes and markers", "flare", "red flares over enemy positions near the mark")
	end
	if c.markers.illum then
		M.register("illum", function(ctx) return H.markers(ctx.side, "illum", ctx.pos) end)
		M.addHelp("Strikes and markers", "illum", "illumination over enemy positions near the mark")
	end
	M.addHelp("Tankers", "boom 090 30", "short for \"tanker boom 090 30\" (also drogue, il78)")
	D.log("shop: map-mark support commands registered")
end
