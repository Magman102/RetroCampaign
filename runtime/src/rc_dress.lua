-- rc_dress: site dressing (docs/research/strike_target_layouts.md, section 4).
--
-- The scenery around a strike target: berms, gates, guard posts, tents, nets and
-- parked vehicles, from the templates in the data file (converter/layouts.py).
-- Dressing is never a campaign target: it spawns under a neutral country with
-- names RC|D|<site>|<slot>, is not in any objective, earns nothing and is never an
-- AI aim point. Parked vehicles are static objects (no AI).
--
-- Sites:
--   O|<objective id>   a kit around Retribution's own target statics
--   E|<emplacement>|A  an RC motorpool (template B) or FOB supply point (A)
--   E|<emplacement>|C  the FOB's command post (C)
--   RB|<cp>|<enemy>    an RC roadblock, as a checkpoint (D); not saved, rebuilt
--                      with the roadblock at every redeploy
--
-- Each site is fitted once: turned to the nearest road, every cluster of rows
-- checked for water, road, slope, map buildings and overlap, shifted up to 18 m
-- if it fails, else dropped; a site that loses most of its clusters is tried
-- mirrored. The fit is saved (S.dress), so a restart puts the same objects in the
-- same places without calling the terrain functions again. Destroyed dressing
-- stays destroyed (a wreck) after a restart.
--
-- Raw API: coalition.addStaticObject, StaticObject.getByName, land.*,
-- world.searchObjects. None of the terrain calls are verified in DCS (research 4.6).
-- Cost: one-off. Objective kits spawn after the world, dress.perTick objects every
-- dress.tickSeconds; RC sites spawn with their ground group.

RC.dress = {}
local Dr = RC.dress
local D = RC.dcs
local S = RC.state

Dr.stats = { sites = 0, statics = 0, vehicles = 0, dropped = 0, failed = 0, fits = 0, mirrored = 0, sceneryCalls = 0, capped = 0 }
Dr.live = {} -- siteId -> list of spawned names (this mission start)
Dr.count = 0 -- dressing objects spawned and not removed
Dr.transient = {} -- fits of sites that are not saved (roadblocks)
Dr.vehicleMode = nil -- "me" / "Vehicles" once a parked vehicle spawned; "none" if neither worked
Dr.started = false

local RAD = math.pi / 180
local cos, sin, atan2, sqrt = math.cos, math.sin, math.atan2, math.sqrt

local function cfg()
	return RC.config.dress
end

function Dr.enabled()
	return cfg().enabled and S.data ~= nil and S.data.layouts ~= nil and S.meta.dressCountry ~= nil
end

-- Types the runtime places without the data file: the FOB helipads. SINGLE_HELIPAD
-- is what Retribution uses for FOB pads (tgogenerator.py create_helipad), pydcs
-- category "Heliports", shape "FARP". Footprint: the 20 m pad plus a clear margin.
local BUILTIN = {
	SINGLE_HELIPAD = { category = "Heliports", shapeName = "FARP", size = { 30, 30 }, rigid = true, heliport = true },
}

-- ZELL launchers (dress.zell): one-aircraft heliports, keyed by DCS type. The footprint
-- is the launcher with the aircraft on it and room behind for the rocket's blast.
function Dr.zellDef(t)
	local z = cfg().zell
	for _, def in ipairs(z and z.launchers or {}) do
		if def.type == t then
			return def
		end
	end
	return nil
end

local function zellInfo(t)
	local def = Dr.zellDef(t)
	if not def then
		return nil
	end
	return { category = "Heliports", shapeName = def.shapeName, size = { 40, 24 }, rigid = true, heliport = true, zell = def }
end

local function info(t)
	return zellInfo(t) or S.data.unitTypes.static[t] or BUILTIN[t] or {}
end

---------------------------------------------------------------------------
-- Geometry (x north, y east; heading radians clockwise from north)
---------------------------------------------------------------------------

local function norm(a)
	return a % (2 * math.pi) -- (Lua's % is never negative for a positive divisor)
end

local function at(c, h, f, r)
	return { x = c.x + cos(h) * f - sin(h) * r, y = c.y + sin(h) * f + cos(h) * r }
end

local function toFrame(c, h, p)
	local dx, dy = p.x - c.x, p.y - c.y
	return cos(h) * dx + sin(h) * dy, -sin(h) * dx + cos(h) * dy
end

local function boxOf(t, x, y, h)
	local size = info(t).size
	local L, W = size and size[1] or 10, size and size[2] or 10
	return { x = x, y = y, h = h, a = L / 2, b = W / 2, t = t }
end

local function corners(b)
	local ca, sa = cos(b.h), sin(b.h)
	local out = {}
	for i, s in ipairs({ { 1, 1 }, { 1, -1 }, { -1, -1 }, { -1, 1 } }) do
		local f, r = b.a * s[1], b.b * s[2]
		out[i] = { x = b.x + ca * f - sa * r, y = b.y + sa * f + ca * r }
	end
	return out
end

-- Separating-axis test for two rotated rectangles.
local function overlaps(p, q)
	local cp, cq = corners(p), corners(q)
	for _, poly in ipairs({ cp, cq }) do
		for i = 1, 4 do
			local a, b = poly[i], poly[i % 4 + 1]
			local nx, ny = a.y - b.y, b.x - a.x
			local minP, maxP, minQ, maxQ = math.huge, -math.huge, math.huge, -math.huge
			for _, v in ipairs(cp) do
				local d = nx * v.x + ny * v.y
				minP, maxP = math.min(minP, d), math.max(maxP, d)
			end
			for _, v in ipairs(cq) do
				local d = nx * v.x + ny * v.y
				minQ, maxQ = math.min(minQ, d), math.max(maxQ, d)
			end
			if maxP <= minQ or maxQ <= minP then
				return false
			end
		end
	end
	return true
end

---------------------------------------------------------------------------
-- Terrain and roads
---------------------------------------------------------------------------

local function surfaceAt(x, y)
	if not (land and land.getSurfaceType) then
		return nil
	end
	local ok, s = pcall(land.getSurfaceType, { x = x, y = y })
	return ok and s or nil
end

local function heightAt(x, y)
	if not (land and land.getHeight) then
		return 0
	end
	local ok, h = pcall(land.getHeight, { x = x, y = y })
	return (ok and type(h) == "number") and h or 0
end

local function roadPoint(p, radius)
	if not (land and land.getClosestPointOnRoads) then
		return nil
	end
	local ok, x, y = pcall(land.getClosestPointOnRoads, "roads", p.x, p.y)
	if not (ok and type(x) == "number" and type(y) == "number") then
		return nil
	end
	local q = { x = x, y = y }
	local dx, dy = q.x - p.x, q.y - p.y
	if sqrt(dx * dx + dy * dy) > radius then
		return nil
	end
	return q
end

-- Bearing of the road through p0 (research 3.5): the closest road points to
-- p0 +-40 m along x and along y; the pair farthest apart gives the direction.
function Dr.roadBearing(p0)
	local best, bearing = -1, nil
	for _, d in ipairs({ { 40, 0 }, { 0, 40 } }) do
		local a = roadPoint({ x = p0.x + d[1], y = p0.y + d[2] }, 200)
		local b = roadPoint({ x = p0.x - d[1], y = p0.y - d[2] }, 200)
		if a and b then
			local dx, dy = b.x - a.x, b.y - a.y
			local len = dx * dx + dy * dy
			if len > best and len > 100 then
				best, bearing = len, atan2(dy, dx)
			end
		end
	end
	return bearing
end

-- Half the road's width at p0: steps out across the road while the surface is ROAD.
local function roadHalfWidth(p0, bearing)
	local road = land and land.SurfaceType and land.SurfaceType.ROAD
	if not road then
		return 3.5
	end
	local widest = 0
	for _, side in ipairs({ 1, -1 }) do
		local w = 0
		for step = 1, 12 do
			local p = at(p0, bearing, 0, side * step)
			if surfaceAt(p.x, p.y) ~= road then
				break
			end
			w = step
		end
		widest = math.max(widest, w)
	end
	return (widest >= 2) and widest or 3.5
end

local function groundOk(b, onRoadOk)
	local surf = land and land.SurfaceType or {}
	local pts = corners(b)
	pts[5] = { x = b.x, y = b.y }
	local z = {}
	for i, p in ipairs(pts) do
		local s = surfaceAt(p.x, p.y)
		if s == surf.WATER or s == surf.SHALLOW_WATER or s == surf.RUNWAY or (s == surf.ROAD and not onRoadOk) then
			return false
		end
		if i <= 4 then
			z[i] = heightAt(p.x, p.y)
		end
	end
	-- Slope along each side of the box (corners: 1 front-right, 2 front-left,
	-- 3 back-left, 4 back-right).
	local along = math.abs((z[1] + z[2]) - (z[3] + z[4])) / 2 / math.max(2 * b.a, 0.5)
	local across = math.abs((z[1] + z[4]) - (z[2] + z[3])) / 2 / math.max(2 * b.b, 0.5)
	local limit = info(b.t).rigid and cfg().maxSlopeRigid or cfg().maxSlopeSoft
	return math.max(along, across) <= limit
end

local function sceneryNear(x, y, radius)
	if not (cfg().avoidScenery and world and world.searchObjects and Object and Object.Category
		and Object.Category.SCENERY and world.VolumeType and world.VolumeType.SPHERE) then
		return false
	end
	Dr.stats.sceneryCalls = Dr.stats.sceneryCalls + 1
	local found = false
	pcall(world.searchObjects, Object.Category.SCENERY,
		{ id = world.VolumeType.SPHERE, params = { point = { x = x, y = heightAt(x, y), z = y }, radius = radius } },
		function()
			found = true
			return false -- (one is enough)
		end)
	return found
end

-- Map buildings over a helicopter pad's box `b`. world.searchObjects finds scenery by
-- its centre point, so a pad beside a large building (its centre 30-40 m away, its walls
-- over the pad) passed the plain sceneryNear test (owner 2026-11-30: "the fob pads were
-- inside of building"). Each building within `reach` is taken at its own size: the
-- larger half-extent of its model box (Object.getDesc().box), or 25 m without one, plus
-- `margin` (rotor clearance), against the pad's circle.
local function buildingOverPad(b, reach, margin)
	if not (cfg().avoidScenery and world and world.searchObjects and Object and Object.Category
		and Object.Category.SCENERY and world.VolumeType and world.VolumeType.SPHERE) then
		return false
	end
	Dr.stats.sceneryCalls = Dr.stats.sceneryCalls + 1
	local padR = sqrt(b.a * b.a + b.b * b.b)
	local hit = false
	pcall(world.searchObjects, Object.Category.SCENERY,
		{ id = world.VolumeType.SPHERE, params = { point = { x = b.x, y = heightAt(b.x, b.y), z = b.y }, radius = padR + reach } },
		function(object)
			local okP, p = pcall(function() return object:getPoint() end)
			if not (okP and p) then
				hit = true
				return false
			end
			local r = 25
			local okD, desc = pcall(function() return object:getDesc() end)
			local box = okD and type(desc) == "table" and desc.box
			if box and box.min and box.max then
				r = math.max(math.abs(box.min.x or 0), math.abs(box.max.x or 0), math.abs(box.min.z or 0), math.abs(box.max.z or 0))
			end
			local dx, dy = p.x - b.x, p.z - b.y
			if dx * dx + dy * dy < (r + padR + margin) ^ 2 then
				hit = true
				return false
			end
			return true
		end)
	return hit
end
Dr.buildingOverPad = buildingOverPad

---------------------------------------------------------------------------
-- Fitting
---------------------------------------------------------------------------

local SHIFTS = { { 0, 0 }, { 6, 0 }, { -6, 0 }, { 12, 0 }, { -12, 0 }, { 18, 0 }, { -18, 0 },
	{ 0, 6 }, { 0, -6 }, { 0, 12 }, { 0, -12 }, { 0, 18 }, { 0, -18 } }

-- Helicopter pads look much farther for clear ground (up to 120 m), nearest first.
local PAD_SHIFTS = { { 0, 0 } }
for _, d in ipairs({ 15, 30, 45, 60, 80, 100, 120 }) do
	for _, s in ipairs({ { d, 0 }, { -d, 0 }, { 0, d }, { 0, -d }, { d, d }, { -d, d }, { d, -d }, { -d, -d } }) do
		PAD_SHIFTS[#PAD_SHIFTS + 1] = s
	end
end

-- The converter's FOB pads (Dr.fitCampaignPads) may go farther: up to 300 m (the
-- converter keeps them in its landmap's open ground, but cannot see DCS buildings).
local FAR_PAD_SHIFTS = {}
for _, s in ipairs(PAD_SHIFTS) do
	FAR_PAD_SHIFTS[#FAR_PAD_SHIFTS + 1] = s
end
for _, d in ipairs({ 150, 180, 210, 250, 300 }) do
	for _, s in ipairs({ { d, 0 }, { -d, 0 }, { 0, d }, { 0, -d }, { d, d }, { -d, d }, { d, -d }, { -d, -d } }) do
		FAR_PAD_SHIFTS[#FAR_PAD_SHIFTS + 1] = s
	end
end

-- entries: { slot, t, f, r, rh (deg), c (cluster), road, ring, fixed, far } in the frame
-- (c, h); mirror flips r and the relative heading. obstacles: boxes that must stay
-- clear (target statics, live vehicle slots). Returns placed rows and the number
-- of failed and total clusters.
local function fitEntries(entries, c, h, obstacles, mirror)
	local clusters, order = {}, {}
	for _, e in ipairs(entries) do
		local key = e.c or ("#" .. e.slot)
		if not clusters[key] then
			clusters[key] = {}
			order[#order + 1] = key
		end
		table.insert(clusters[key], e)
	end
	local placed, solid = {}, {}
	for _, b in ipairs(obstacles) do
		solid[#solid + 1] = b
	end
	local failed = 0
	for _, key in ipairs(order) do
		local rows = clusters[key]
		local pad = info(rows[1].t).heliport
		local shifts = rows[1].fixed and { { 0, 0 } } or (pad and (rows[1].far and FAR_PAD_SHIFTS or PAD_SHIFTS)) or SHIFTS
		local accepted = nil
		for _, s in ipairs(shifts) do
			local boxes, ok = {}, true
			local cx, cy, n = 0, 0, 0
			for _, e in ipairs(rows) do
				local r = mirror and -e.r or e.r
				local p = at(c, h, e.f + s[1], r + s[2])
				local rh = (mirror and -e.rh or e.rh) * RAD
				local b = boxOf(e.t, p.x, p.y, h + rh)
				b.ring, b.net = e.ring, info(e.t).net
				if not groundOk(b, e.road) then
					ok = false
					break
				end
				if not b.net then
					for _, other in ipairs(solid) do
						if not (b.ring and other.ring) and overlaps(b, other) then
							ok = false
							break
						end
					end
				end
				if not ok then
					break
				end
				boxes[#boxes + 1] = { e = e, b = b }
				cx, cy, n = cx + p.x, cy + p.y, n + 1
			end
			if ok and n > 0 then
				cx, cy = cx / n, cy / n
				local radius = 0
				for _, item in ipairs(boxes) do
					local dx, dy = item.b.x - cx, item.b.y - cy
					radius = math.max(radius, sqrt(dx * dx + dy * dy) + sqrt(item.b.a ^ 2 + item.b.b ^ 2))
				end
				if sceneryNear(cx, cy, radius + 3) then
					ok = false
				end
				if ok and pad then
					for _, item in ipairs(boxes) do
						if buildingOverPad(item.b, 70, 10) then
							ok = false
							Dr.stats.padsMoved = (Dr.stats.padsMoved or 0) + 1
							break
						end
					end
				end
			end
			if ok then
				accepted = boxes
				break
			end
		end
		if accepted then
			for _, item in ipairs(accepted) do
				placed[#placed + 1] = { s = item.e.slot, t = item.e.t, x = item.b.x, y = item.b.y, h = norm(item.b.h) }
				if not item.b.net then
					solid[#solid + 1] = item.b
				end
			end
		else
			failed = failed + 1
		end
	end
	return placed, failed, #order
end

-- Fits once, mirrored if more than 40 % of the clusters failed (the better wins).
local function fitBest(entries, c, h, obstacles)
	Dr.stats.fits = Dr.stats.fits + 1
	local placed, failed, total = fitEntries(entries, c, h, obstacles, false)
	local mirror = false
	if total > 0 and failed / total > 0.4 then
		local placed2, failed2 = fitEntries(entries, c, h, obstacles, true)
		if failed2 < failed then
			placed, failed, mirror = placed2, failed2, true
			Dr.stats.mirrored = Dr.stats.mirrored + 1
		end
	end
	Dr.stats.dropped = Dr.stats.dropped + failed
	return placed, mirror
end

---------------------------------------------------------------------------
-- Spawning
---------------------------------------------------------------------------

-- Helicopter pads carry a name players read in the slot list (owner 2026-11-30: "make
-- the naming of the fob and farp pads more obvious and clear for players"), e.g.
-- "Gori FOB Pad 1" or "Kobuleti FARP Pad 3": the site's label (opts.label of
-- Dr.placeSite, saved with the site) and the pad's number. Dr.padSite maps such a name
-- back to its site and slot; every other dressing object keeps RC|D|<site>|<slot>.
Dr.padSite = {} -- readable pad name -> { siteId, slot }

local function padLabelOf(siteId)
	local fit = S.dress[siteId] or Dr.transient[siteId]
	return fit and fit.kind == "pads" and fit.label or nil
end

-- `t`: the row's type. A ZELL launcher of a pad site reads "Gori FOB F-104 ZELL".
local function nameOf(siteId, slot, t)
	local label = padLabelOf(siteId)
	if label then
		local def = t and Dr.zellDef(t)
		local name = def and string.format("%s %s", label, def.label) or string.format("%s Pad %s", label, tostring(slot))
		Dr.padSite[name] = { siteId, tostring(slot) }
		return name
	end
	return "RC|D|" .. siteId .. "|" .. slot
end

-- Site and slot of a dressing object's name (readable pad names included).
local function parseName(name)
	name = tostring(name)
	local siteId, slot = string.match(name, "^RC|D|(.+)|(%d+)$")
	if siteId then
		return siteId, slot
	end
	local pad = Dr.padSite[name]
	if pad then
		return pad[1], pad[2]
	end
	return nil
end
Dr.parseName = parseName

-- "<base> FOB" / "<base> FARP" without doubling the word ("CEYHAN FOB " stays
-- "CEYHAN FOB") and without stray spaces.
function Dr.padLabel(baseName, word)
	local base = (string.gsub(string.gsub(tostring(baseName or ""), "%s+", " "), "^%s*(.-)%s*$", "%1"))
	for w in string.gmatch(string.lower(base), "%S+") do
		if w == string.lower(word) then
			return base
		end
	end
	return (base == "" and word) or (base .. " " .. word)
end

-- A label no other pad site uses yet: "Gori FOB", then "Gori FOB 2"...
function Dr.uniquePadLabel(base, siteId)
	local taken = {}
	for _, store in ipairs({ S.dress, Dr.transient }) do
		for id, fit in pairs(store) do
			if id ~= siteId and fit.kind == "pads" and fit.label then
				taken[fit.label] = true
			end
		end
	end
	if not taken[base] then
		return base
	end
	for n = 2, 50 do
		local label = base .. " " .. n
		if not taken[label] then
			return label
		end
	end
	return base .. " " .. siteId
end

local function addStatic(data, countryId)
	local ok, object = pcall(coalition.addStaticObject, countryId or S.meta.dressCountry.id, data)
	return ok and object ~= nil
end

-- Front-line FOB pads are FARPs with dynamic spawn for players (owner, 2026-11-26).
-- A static with dynamicSpawn only works when added as a static group
-- (coalition.addGroup with category -1), as MOOSE's SPAWNSTATIC:InitFARP and
-- UTILS.SpawnFARPAndFunctionalStatics do (Moose_.lua). A plain static is the fallback.
-- `groupName`: the static group's own name (default: the unit's); a ZELL launcher's
-- group is named apart from it, as the Mission Editor names groups.
function Dr.spawnFarp(data, countryId, groupName)
	local unit = {}
	for k, v in pairs(data) do
		unit[k] = v
	end
	unit.category, unit.dynamicSpawn, unit.allowHotStart = "Heliports", true, true
	unit.tasks = unit.tasks or {}
	local ok, object = pcall(coalition.addGroup, countryId, -1,
		{ name = groupName or data.name, x = data.x, y = data.y, heading = data.heading, visible = true, hidden = false,
			units = { unit } })
	if ok and object ~= nil then
		Dr.stats.farps = (Dr.stats.farps or 0) + 1
		return true
	end
	return addStatic(data, countryId)
end

-- "Unlimited" fuel and munitions at a scripted FARP: a script cannot switch a
-- warehouse to unlimited, so it is filled far beyond what players use in a mission
-- (fuel per liquid, every weapon item in MOOSE's ENUMS.Storage.weapons list), as
-- MOOSE's UTILS.SpawnFARPAndFunctionalStatics fills its FARPs. Raw Warehouse API.
-- `def`: the dress.zell launcher entry when the airbase is a ZELL launcher.
function Dr.stockFarp(airbase, def)
	local ok, warehouse = pcall(airbase.getWarehouse, airbase)
	if not (ok and warehouse) then
		return 0
	end
	local c = cfg().farpStock
	if warehouse.setLiquidAmount then
		for liquid = 0, 3 do -- jet fuel, aviation gasoline, MW-50, diesel
			pcall(warehouse.setLiquidAmount, warehouse, liquid, c.fuelKg)
		end
	end
	local items = 0
	local weapons = ENUMS and ENUMS.Storage and ENUMS.Storage.weapons
	if warehouse.setItem and type(weapons) == "table" then
		for _, list in pairs(weapons) do
			if type(list) == "table" then
				for _, item in pairs(list) do
					if pcall(warehouse.setItem, warehouse, item, c.weapons) then
						items = items + 1
					end
				end
			end
		end
	end
	-- A ZELL launcher: its boosters by name, and its own aircraft type for dynamic spawn.
	local z = cfg().zell
	if def and z and warehouse.setItem then
		for _, item in ipairs(z.stockItems or {}) do
			if pcall(warehouse.setItem, warehouse, item, c.weapons) then
				items = items + 1
			end
		end
		if (z.aircraftStock or 0) > 0 then
			pcall(warehouse.setItem, warehouse, def.aircraft, z.aircraftStock)
		end
	end
	Dr.stats.farpItems = (Dr.stats.farpItems or 0) + items
	return items
end

-- Launchers spawned: DCS name -> { def, x, y, side } (the spawn hint, rc_dress zellBirth).
Dr.zellLive = {}

-- Does `side` get ZELL launchers (dress.zell)?
function Dr.zellOn(side)
	local z = cfg().zell
	return z ~= nil and z.enabled and z.sides ~= nil and z.sides[side] == true
end

local function spawnRow(siteId, row, dead, side)
	local i = info(row.t)
	if i.zell and not Dr.zellOn(side) then
		return false, false
	end
	local data = {
		name = nameOf(siteId, row.s, row.t), type = row.t, x = row.x, y = row.y, heading = row.h,
		category = i.category or "Fortifications", shape_name = i.shapeName, rate = i.rate, dead = dead or false,
	}
	if i.heliport then -- the fields of a heliport static (Hoggit addStaticObject example)
		data.heliport_callsign_id, data.heliport_modulation = 1, 0
		data.heliport_frequency = string.format("%.1f", cfg().fobPads.frequency)
	end
	if i.heliport then
		-- A pad belongs to the FOB's side: DCS lets no one use a neutral pad until it is
		-- captured. Auto-capture is off, so the enemy cannot take it; it goes when the
		-- FOB is overrun or destroyed (rc_ground).
		local ok = Dr.spawnFarp(data, side and S.countryId(side) or S.meta.dressCountry.id, i.zell and (data.name .. " Launcher") or nil)
		if ok and Airbase and Airbase.getByName then -- a heliport is an airbase: no DCS auto-capture
			local found, airbase = pcall(Airbase.getByName, data.name)
			if found and airbase then
				D.setAirbaseAutoCapture(airbase, false)
				Dr.stockFarp(airbase, i.zell)
			end
		end
		if ok and i.zell then
			Dr.zellLive[data.name] = { def = i.zell, x = row.x, y = row.y, side = side }
			Dr.stats.zell = (Dr.stats.zell or 0) + 1
		end
		return ok, false
	end
	if not i.vehicle then
		return addStatic(data), false
	end
	-- A parked vehicle: untested in DCS which category addStaticObject wants for a
	-- vehicle type (research 3.4). The Mission Editor's first, then pydcs's.
	if not cfg().staticVehicles or Dr.vehicleMode == "none" then
		return false, true
	end
	data.shape_name = nil
	local modes = Dr.vehicleMode and { Dr.vehicleMode } or { "me", "Vehicles" }
	for _, mode in ipairs(modes) do
		data.category = (mode == "me") and (i.category or "Unarmed") or "Vehicles"
		if addStatic(data) then
			if not Dr.vehicleMode then
				Dr.vehicleMode = mode
				D.log("dress: parked vehicles spawn as statics with category " .. data.category)
			end
			return true, true
		end
	end
	if not Dr.vehicleMode then
		Dr.vehicleMode = "none"
		D.warn("dress: a parked vehicle (" .. row.t .. ") did not spawn as a static with either category; parked vehicles are left out")
	end
	return false, true
end

-- Spawns a fitted site's rows (destroyed ones as wrecks), up to `limit` objects
-- campaign-wide (default dress.maxStatics). Helipads have a use, so the cap never
-- drops them (two per FOB).
-- A pad site's pads as one static group (one FARP, a spot per pad), as in the owner's
-- example mission and as the converter writes the campaign's pads (a FARP of one group
-- per pad has a single spot and MOOSE refuses a 2-ship there). Returns true, or false
-- to spawn them one by one.
-- Shaped as the Mission Editor writes a pad group (converter/miz.py shape_pad_unit):
-- the group named apart from its pads ("Gori FOB Pads"), dynamic spawn only on the
-- first pad (the FARP; the others are its spots), tasks = {}, facing as pad 1. Every
-- pad carrying dynamic spawn, with the group named after pad 1, crashed DCS for a
-- client joining Festung Berlin (2026-11-30).
function Dr.padGroupName(firstPad)
	local base = string.match(firstPad, "^(.-) Pad %d+$") or firstPad
	return base .. " Pads"
end

local function padGroupData(units)
	for k, u in ipairs(units) do
		u.tasks = u.tasks or {}
		if k > 1 then
			u.dynamicSpawn, u.allowHotStart = nil, nil
		end
	end
	return { name = Dr.padGroupName(units[1].name), x = units[1].x, y = units[1].y, heading = units[1].heading,
		visible = true, hidden = false, units = units }
end

local function spawnPadGroup(siteId, fit)
	local countryId = fit.side and S.countryId(fit.side) or S.meta.dressCountry.id
	local dead = fit.dead or {}
	local units = {}
	for _, row in ipairs(fit.rows) do
		local i = info(row.t)
		local wreck = dead[tostring(row.s)] == true
		if i.heliport and not i.zell and (not wreck or RC.config.spawnDeadStatics) then
			units[#units + 1] = {
				name = nameOf(siteId, row.s, row.t), type = row.t, x = row.x, y = row.y, heading = row.h,
				category = "Heliports", shape_name = i.shapeName, dead = wreck,
				heliport_callsign_id = 1, heliport_modulation = 0,
				heliport_frequency = string.format("%.1f", cfg().fobPads.frequency),
				dynamicSpawn = true, allowHotStart = true,
			}
		end
	end
	if #units == 0 then
		Dr.spawnZellRows(siteId, fit)
		return true
	end
	local ok, object = pcall(coalition.addGroup, countryId, -1, padGroupData(units))
	if not (ok and object ~= nil) then
		return false
	end
	local names = Dr.live[siteId] or {}
	Dr.live[siteId] = names
	for _, u in ipairs(units) do
		names[#names + 1] = u.name
		Dr.count = Dr.count + 1
		Dr.stats.statics = Dr.stats.statics + 1
		-- The FARP is an airbase (named after its first pad in DCS): no auto-capture, stocked.
		if Airbase and Airbase.getByName then
			local found, airbase = pcall(Airbase.getByName, u.name)
			if found and airbase then
				D.setAirbaseAutoCapture(airbase, false)
				Dr.stockFarp(airbase)
			end
		end
	end
	Dr.stats.farps = (Dr.stats.farps or 0) + 1
	Dr.stats.padGroups = (Dr.stats.padGroups or 0) + 1
	Dr.spawnZellRows(siteId, fit)
	return true
end

-- A pad site's ZELL launchers: each its own one-aircraft heliport (a static group with
-- dynamic spawn, Dr.spawnFarp), not a spot of the pad FARP: a launcher takes only its
-- own aircraft, and AI helicopter flights (cp.helipads) never see it.
function Dr.spawnZellRows(siteId, fit)
	local dead = fit.dead or {}
	local names = Dr.live[siteId] or {}
	Dr.live[siteId] = names
	local spawned = 0
	for _, row in ipairs(fit.rows) do
		if info(row.t).zell then
			local wreck = dead[tostring(row.s)] == true
			if not wreck or RC.config.spawnDeadStatics then
				local ok = spawnRow(siteId, row, wreck, fit.side)
				if ok then
					names[#names + 1] = nameOf(siteId, row.s, row.t)
					Dr.count = Dr.count + 1
					Dr.stats.statics = Dr.stats.statics + 1
					spawned = spawned + 1
				end
			end
		end
	end
	return spawned
end

local function spawnFit(siteId, fit, limit)
	if fit.razed then
		return
	end
	if fit.kind == "pads" and spawnPadGroup(siteId, fit) then
		Dr.stats.sites = Dr.stats.sites + 1
		return
	end
	limit = limit or cfg().maxStatics
	local names = Dr.live[siteId] or {}
	Dr.live[siteId] = names
	local dead = fit.dead or {}
	for _, row in ipairs(fit.rows) do
		if Dr.count >= limit and not info(row.t).heliport then
			Dr.stats.capped = Dr.stats.capped + 1
		else
			local wreck = dead[tostring(row.s)] == true
			if not wreck or RC.config.spawnDeadStatics then
				local ok, vehicle = spawnRow(siteId, row, wreck, fit.side)
				if ok then
					names[#names + 1] = nameOf(siteId, row.s, row.t)
					Dr.count = Dr.count + 1
					if vehicle then
						Dr.stats.vehicles = Dr.stats.vehicles + 1
					else
						Dr.stats.statics = Dr.stats.statics + 1
					end
				elseif not vehicle then
					Dr.stats.failed = Dr.stats.failed + 1
				end
			end
		end
	end
	Dr.stats.sites = Dr.stats.sites + 1
end

function Dr.removeSite(siteId, forget)
	for _, name in ipairs(Dr.live[siteId] or {}) do
		Dr.zellLive[name] = nil
		local ok, object = pcall(StaticObject.getByName, name)
		if ok and object then
			pcall(object.destroy, object)
		end
		Dr.count = Dr.count - 1
	end
	Dr.live[siteId] = nil
	Dr.transient[siteId] = nil
	if RC.guards then
		RC.guards.remove(siteId)
	end
	if forget and S.dress[siteId] then
		S.dress[siteId] = nil
		S.touch()
	end
end

-- A dressing object died (rc_events): it stays a wreck over restarts.
function Dr.markDead(name)
	local siteId, slot = parseName(name)
	local fit = siteId and S.dress[siteId]
	if fit then
		fit.dead = fit.dead or {}
		if not fit.dead[slot] then
			fit.dead[slot] = true
			S.touch()
		end
	end
	return siteId ~= nil
end

---------------------------------------------------------------------------
-- RC sites: motorpools, FOBs, roadblocks (rc_ground)
---------------------------------------------------------------------------

-- The owner's FARP/FOB (farpfobexample.miz, 2026-11-30): six single helipads in two
-- rows of three, 38 m apart, facing each other across the lane; 40.5 m between the
-- pads of a row. f: along the frame's heading, r: to its right, rh: relative heading.
-- All one cluster ("pads"), so the layout moves as a whole to clear ground, and spawned
-- as one static group: one FARP with a spot per pad (rc_dress spawnPadGroup).
local PAD_LAYOUT = {
	{ f = -19, r = 40.5, rh = 0 }, { f = -19, r = 0, rh = 0 }, { f = -19, r = -40.5, rh = 0 },
	{ f = 19, r = 0, rh = 180 }, { f = 19, r = 40.5, rh = 180 }, { f = 19, r = -40.5, rh = 180 },
}
Dr.PAD_LAYOUT = PAD_LAYOUT
-- Fewer pads keep the shape: 4 = two facing rows of two, 2 = one facing pair, 1 = one.
local PAD_SUBSETS = { [6] = { 1, 2, 3, 4, 5, 6 }, [5] = { 1, 2, 3, 4, 5 }, [4] = { 1, 2, 5, 4 }, [3] = { 1, 2, 3 },
	[2] = { 2, 4 }, [1] = { 2 } }

local function templateRows(kind, side, count)
	if kind == "pads" then -- built in (no data needed)
		local rows = {}
		local n = math.max(0, math.min(count or cfg().fobPads.count, #PAD_LAYOUT))
		for _, k in ipairs(PAD_SUBSETS[n] or {}) do
			local p = PAD_LAYOUT[k]
			rows[#rows + 1] = { t = "SINGLE_HELIPAD", f = p.f, r = p.r, h = p.rh, c = "pads" }
		end
		return rows
	end
	local t = S.data.layouts.templates[kind]
	return t and t[side] or {}
end

local function liveSlots(kind)
	return S.data.layouts.liveSlots and S.data.layouts.liveSlots[kind] or {}
end

local function liveBox(c, h, slot, mirror)
	local p = at(c, h, slot[1], mirror and -slot[2] or slot[2])
	return { x = p.x, y = p.y, h = h + (mirror and -slot[3] or slot[3]) * RAD, a = 4.5, b = 2 }
end

-- ZELL launchers (dress.zell) for a fitted pad site: each launcher its own cluster
-- `back` m behind the pads' centre (-f in the site's frame), `spacing` m apart, facing
-- away from the pads, fitted like a pad (clear ground, no map building within reach,
-- moved up to 120 m) around the pads, which it must not overlap. Added once (fit.zell),
-- to new and saved sites alike; a launcher that finds no ground is left out. Slots
-- 101, 102... so the pads keep theirs.
function Dr.addZellRows(fit, persist)
	local z = cfg().zell
	if fit.zell or not (z and z.enabled and #(z.launchers or {}) > 0) or not fit.c then
		return 0
	end
	local obstacles = {}
	for _, row in ipairs(fit.rows) do
		obstacles[#obstacles + 1] = boxOf(row.t, row.x, row.y, row.h)
	end
	local n = #z.launchers
	local entries = {}
	for k, def in ipairs(z.launchers) do
		entries[k] = { slot = 100 + k, t = def.type, f = -(z.back or 80), r = ((k - 1) - (n - 1) / 2) * (z.spacing or 70),
			rh = 180, c = "zell" .. k }
	end
	local placed, failed = fitEntries(entries, fit.c, fit.h, obstacles, false)
	for _, row in ipairs(placed) do
		fit.rows[#fit.rows + 1] = row
	end
	fit.zell = true
	Dr.stats.zellDropped = (Dr.stats.zellDropped or 0) + failed
	if persist then
		S.touch()
	end
	return #placed
end

-- Places (or re-places from the save) one RC site and spawns it. Returns
-- { c, h, mirror, live = { {x, y, h} } } or nil (dressing off, or no fit).
-- opts: anchor (point, usually on the road), kind, side, away (point the site
-- keeps away from, e.g. the enemy base), toward (checkpoint: own base), heading
-- (fallback), scale, dropGate, frame ({c, h}: use this frame, no road), persist.
function Dr.placeSite(siteId, opts)
	if not Dr.enabled() or not cfg()[opts.kind == "checkpoint" and "checkpoints" or "emplacements"] then
		return nil
	end
	if Dr.live[siteId] then
		return S.dress[siteId] or Dr.transient[siteId]
	end
	local fit = opts.persist and S.dress[siteId] or nil
	if not fit then
		local rows = templateRows(opts.kind, opts.side, opts.count)
		if #rows == 0 then
			return nil
		end
		local scale = opts.scale or 1
		local c, h, half = opts.anchor, opts.heading or 0, 3.5
		if opts.frame then
			c, h = opts.frame.c, opts.frame.h
		else
			local p0 = roadPoint(opts.anchor, cfg().roadSearch)
			local b = p0 and Dr.roadBearing(p0)
			if p0 and b then
				half = roadHalfWidth(p0, b)
				if opts.kind == "checkpoint" then
					-- Along the road, +f toward the own rear (traffic from the enemy at -f).
					c, h = p0, b
					if opts.toward then
						local dx, dy = opts.toward.x - p0.x, opts.toward.y - p0.y
						if cos(h) * dx + sin(h) * dy < 0 then
							h = b + math.pi
						end
					end
				else
					-- Beside the road, +f facing it, front edge 15 m off the road.
					local maxF = 0
					for _, row in ipairs(rows) do
						maxF = math.max(maxF, row.f * scale)
					end
					local back = maxF + 15 + half
					local best = nil
					for _, hh in ipairs({ b + math.pi / 2, b - math.pi / 2 }) do
						local cc = at(p0, hh, -back, 0)
						local score = 0
						if opts.away then
							local dx, dy = cc.x - opts.away.x, cc.y - opts.away.y
							score = dx * dx + dy * dy
						end
						if not best or score > best.score then
							best = { c = cc, h = hh, score = score }
						end
					end
					c, h = best.c, best.h
				end
			elseif opts.kind == "checkpoint" then
				return nil -- no road near: the roadblock stays as it was
			end
		end
		local entries = {}
		for slot, row in ipairs(rows) do
			if not (opts.dropGate and row.gate) then
				local r = row.r * scale
				if row.edge then
					r = ((row.r >= 0) and 1 or -1) * (half + row.edge)
				end
				entries[#entries + 1] = { slot = slot, t = row.t, f = row.f * scale, r = r, rh = row.h,
					c = row.c, road = row.road }
			end
		end
		local slots = liveSlots(opts.kind)
		local function obstacles(mirror)
			local out = {}
			for _, s in ipairs(slots) do
				out[#out + 1] = liveBox(c, h, { s[1] * (opts.kind == "checkpoint" and 1 or scale), s[2] * (opts.kind == "checkpoint" and 1 or scale), s[3] }, mirror)
			end
			return out
		end
		local placed, failed, total = fitEntries(entries, c, h, obstacles(false), false)
		local mirror = false
		if total > 0 and failed / total > 0.4 then
			local placed2, failed2 = fitEntries(entries, c, h, obstacles(true), true)
			if failed2 < failed then
				placed, failed, mirror = placed2, failed2, true
				Dr.stats.mirrored = Dr.stats.mirrored + 1
			end
		end
		-- Pads that do not fit as six try the same shape smaller (4, then 2) before the
		-- site goes without pads.
		if opts.kind == "pads" and #placed == 0 then
			for _, n in ipairs({ 4, 2 }) do
				if n < #entries then
					local fewer = {}
					for k, slot in ipairs(PAD_SUBSETS[n]) do
						local e = entries[slot]
						if e then
							fewer[#fewer + 1] = { slot = k, t = e.t, f = e.f, r = e.r, rh = e.rh, c = e.c }
						end
					end
					placed = fitEntries(fewer, c, h, obstacles(false), false)
					if #placed > 0 then
						Dr.stats.padsReduced = (Dr.stats.padsReduced or 0) + 1
						break
					end
				end
			end
		end
		Dr.stats.fits = Dr.stats.fits + 1
		Dr.stats.dropped = Dr.stats.dropped + failed
		local live = {}
		for i, s in ipairs(slots) do
			local k = (opts.kind == "checkpoint") and 1 or scale
			local b = liveBox(c, h, { s[1] * k, s[2] * k, s[3] }, mirror)
			live[i] = { x = b.x, y = b.y, h = norm(b.h) }
		end
		fit = { c = { x = c.x, y = c.y }, h = norm(h), mirror = mirror, rows = placed, live = live, kind = opts.kind,
			side = opts.side, label = opts.label }
		if opts.persist then
			S.dress[siteId] = fit
			S.touch()
		else
			Dr.transient[siteId] = fit
		end
	end
	if opts.label and fit.kind == "pads" and not fit.label then
		fit.label = opts.label -- (a pad site saved before pads had names)
		S.touch()
	end
	if fit.kind == "pads" then
		Dr.addZellRows(fit, opts.persist) -- (also to a pad site saved before there were launchers)
	end
	spawnFit(siteId, fit)
	if RC.guards and opts.persist and (opts.kind == "motorpool" or opts.kind == "supply") then
		D.try("guards " .. siteId, RC.guards.atSite, siteId, fit, opts.side, opts.kind)
	end
	return fit
end

---------------------------------------------------------------------------
-- Objective kits (around Retribution's statics)
---------------------------------------------------------------------------

local ANCHOR = {
	F = { "F", nil }, B = { "B", nil }, L = { nil, "L" }, R = { nil, "R" }, C = { nil, nil },
	FL = { "F", "L" }, FR = { "F", "R" }, BL = { "B", "L" }, BR = { "B", "R" },
}

local function kitFor(objective)
	local kits = S.data.layouts and S.data.layouts.kits
	local kit = kits and kits[objective.category]
	return kit and kit[objective.owner]
end

-- The objective's target statics as boxes, and their extent in the frame (c, h).
local function targetBoxes(objective)
	local boxes = {}
	for _, group in ipairs(objective.groups) do
		for _, unit in ipairs(group.units) do
			if unit.kind == "static" and unit.src.pos then
				local p = unit.src.pos
				boxes[#boxes + 1] = boxOf(unit.type, p.x, p.y, (p.heading or 0) * RAD)
			end
		end
	end
	return boxes
end

local function extent(boxes, c, h, margin)
	local e = { F = -math.huge, B = math.huge, L = math.huge, R = -math.huge }
	for _, b in ipairs(boxes) do
		for _, p in ipairs(corners(b)) do
			local f, r = toFrame(c, h, p)
			e.F, e.B = math.max(e.F, f), math.min(e.B, f)
			e.L, e.R = math.min(e.L, r), math.max(e.R, r)
		end
	end
	e.F, e.B, e.L, e.R = e.F + margin, e.B - margin, e.L - margin, e.R + margin
	return e
end

-- A site whose targets are map buildings (Retribution scenery units, from a campaign
-- template that uses them) gets no kit: no fences, berms, gates or guard huts among
-- real buildings (owner, 2026-12-01: "leave them off"). Its air defence guards stay
-- (owner, 2026-12-02: "make sure that the strike targets still have the chance to
-- build small defenses"): it gets a fit with no rows, only a centre and a heading for
-- rc_guards to place its group by.
local function hasMapBuildings(objective)
	for _, group in ipairs(objective.groups) do
		for _, unit in ipairs(group.units) do
			if unit.kind == "scenery" then
				return true
			end
		end
	end
	return false
end
Dr.hasMapBuildings = hasMapBuildings

-- The centre of a site's map buildings (their zones), or nil.
local function mapBuildingCentre(objective)
	local sx, sy, n = 0, 0, 0
	for _, group in ipairs(objective.groups) do
		for _, unit in ipairs(group.units) do
			local p = unit.src and (unit.src.pos or (unit.src.zone and unit.src.zone.pos))
			if p then
				sx, sy, n = sx + p.x, sy + p.y, n + 1
			end
		end
	end
	if n == 0 then
		return nil
	end
	return { x = sx / n, y = sy / n }
end

function Dr.fitObjective(objective)
	local kit = kitFor(objective)
	if not kit or not objective.pos then
		return nil
	end
	local mapBuildings = hasMapBuildings(objective)
	local boxes = mapBuildings and {} or targetBoxes(objective)
	if not mapBuildings and #boxes == 0 then
		return nil
	end
	local c = mapBuildings and mapBuildingCentre(objective) or { x = objective.pos.x, y = objective.pos.y }
	local h = (objective.src.heading or 0) * RAD
	local p0 = roadPoint(c, cfg().roadSearch)
	if p0 then
		local b = Dr.roadBearing(p0)
		local dx, dy = p0.x - c.x, p0.y - c.y
		if b and dx * dx + dy * dy > 1 then
			-- +f faces the road: the road's normal closest to the bearing to it.
			local toRoad = atan2(dy, dx)
			local best, bestDiff = nil, nil
			for _, hh in ipairs({ b + math.pi / 2, b - math.pi / 2 }) do
				local diff = math.abs(math.atan2(sin(hh - toRoad), cos(hh - toRoad)))
				if not bestDiff or diff < bestDiff then
					best, bestDiff = hh, diff
				end
			end
			h = best
		end
	end
	if mapBuildings then
		-- No dressing among real buildings: an empty fit, for the guards only.
		return { c = c, h = norm(h), mirror = false, rows = {}, kind = "kit", guardsOnly = true }
	end
	local box = extent(boxes, c, h, 12)
	local entries = {}
	for slot, row in ipairs(kit.rows) do
		local a = ANCHOR[row.at or "C"] or ANCHOR.C
		local f = (a[1] and box[a[1]] or 0) + row.f
		local r = (a[2] and box[a[2]] or 0) + row.r
		entries[#entries + 1] = { slot = slot, t = row.t, f = f, r = r, rh = row.h, c = row.c, road = row.road }
	end
	-- A berm of revetments around fuel tanks, 5 m out, open at the front centre.
	local berm = S.data.layouts.berm
	if kit.berm and berm and info(berm.type).size then
		local e = extent(boxes, c, h, berm.margin or 5)
		local L = info(berm.type).size[1]
		local walls = {}
		local function edge(f0, r0, f1, r1, rh, gapAtZero)
			local len = sqrt((f1 - f0) ^ 2 + (r1 - r0) ^ 2)
			local n = math.max(1, math.ceil(len / L))
			for i = 1, n do
				local t = (i - 0.5) / n
				local f, r = f0 + (f1 - f0) * t, r0 + (r1 - r0) * t
				if not (gapAtZero and math.abs(r) < 12) then
					walls[#walls + 1] = { f = f, r = r, rh = rh }
				end
			end
		end
		edge(e.F, e.L, e.F, e.R, 90, true)
		edge(e.B, e.L, e.B, e.R, 90, false)
		edge(e.B, e.L, e.F, e.L, 0, false)
		edge(e.B, e.R, e.F, e.R, 0, false)
		if #walls <= (berm.max or 14) then
			for i, w in ipairs(walls) do
				entries[#entries + 1] = { slot = 100 + i, t = berm.type, f = w.f, r = w.r, rh = w.rh,
					c = "berm" .. i, ring = true, fixed = true }
			end
		end
	end
	local placed, mirror = fitBest(entries, c, h, boxes)
	return { c = c, h = norm(h), mirror = mirror, rows = placed, kind = "kit" }
end

-- Kits follow the world's culling (owner): a kit is spawned while its objective is
-- live (rc_world wake) and taken out when it sleeps, so the dressing budget
-- (maxStatics) is spent where players are: nearest the fronts and the players first
-- (RC.world.anchors). A kit that would go over the cap takes the place of the live
-- kit farthest from the action, if that one is farther than itself.
Dr.kitQueue = {} -- objectives whose kits wait to spawn
Dr.kitDistance = {} -- siteId -> distance to the nearest anchor when it spawned

local function kitBudget()
	return cfg().maxStatics - (cfg().reserveForSites or 0)
end

local function anchorDistance(pos, anchors)
	local best = math.huge
	for _, a in ipairs(anchors or {}) do
		local dx, dy = a.x - pos.x, a.y - pos.y
		local d = sqrt(dx * dx + dy * dy)
		if d < best then
			best = d
		end
	end
	return best
end

local function currentAnchors()
	if RC.world and RC.world.anchors then
		local ok, list = pcall(RC.world.anchors, (RC.config.cull.rangeNm or 120) * 1852)
		if ok and type(list) == "table" then
			return list
		end
	end
	return {}
end
Dr.anchorDistance = anchorDistance

local function fitFor(objective)
	local siteId = "O|" .. objective.id
	local fit = S.dress[siteId]
	if not fit then
		fit = Dr.fitObjective(objective)
		if fit then
			S.dress[siteId] = fit
			S.touch()
		end
	end
	return siteId, fit
end

-- Makes room for `rows` objects for a kit `distance` from the action: the farthest
-- live kit goes if it is farther. Returns true when there is room.
local function roomFor(rows, distance)
	while Dr.count + rows > kitBudget() do
		local worst, worstD = nil, distance
		for siteId, d in pairs(Dr.kitDistance) do
			if Dr.live[siteId] and d > worstD then
				worst, worstD = siteId, d
			end
		end
		if not worst then
			return false
		end
		Dr.removeSite(worst)
		Dr.kitDistance[worst] = nil
		Dr.stats.evicted = (Dr.stats.evicted or 0) + 1
	end
	return true
end

local function spawnKit(objective, anchors)
	-- (extrasHeld: an air defence site at its core, rc_world: no kit until it is full)
	if objective.owner == "neutral" or objective.virtual or objective.extrasHeld or not kitFor(objective) then
		return 0
	end
	local siteId, fit = fitFor(objective)
	if not fit or fit.razed or Dr.live[siteId] then
		return 0
	end
	local distance = anchorDistance(objective.pos, anchors)
	if not roomFor(#fit.rows, distance) then
		Dr.stats.capped = Dr.stats.capped + #fit.rows
		return 1
	end
	spawnFit(siteId, fit, kitBudget())
	Dr.kitDistance[siteId] = distance
	if RC.guards then
		D.try("guards " .. siteId, RC.guards.atKit, objective, siteId, fit)
	end
	return #fit.rows
end

local function startKitTicker()
	if Dr.kitTicking then
		return
	end
	Dr.kitTicking = true
	D.every("dress spawn", cfg().tickSeconds, function()
		local budget = cfg().perTick
		local anchors = currentAnchors()
		while budget > 0 and #Dr.kitQueue > 0 do
			local objective = table.remove(Dr.kitQueue, 1)
			budget = budget - 4 - spawnKit(objective, anchors) -- a fit costs terrain calls
		end
		if #Dr.kitQueue == 0 then
			Dr.kitTicking = false
			if not Dr.firstSummary then
				Dr.firstSummary = true
				D.log(Dr.summary())
				if RC.guards then
					D.log(RC.guards.summary())
				end
			end
			return false
		end
	end, 1)
end

-- rc_world: an objective woke up (its kit spawns, a few objects per tick) or went to
-- sleep (its kit and guards are taken out; the fit stays saved).
function Dr.wakeKit(objective)
	if not (Dr.started and Dr.enabled() and cfg().infrastructure) or not kitFor(objective) then
		return
	end
	Dr.kitQueue[#Dr.kitQueue + 1] = objective
	startKitTicker()
end

function Dr.sleepKit(objective)
	local siteId = "O|" .. objective.id
	if Dr.live[siteId] then
		Dr.removeSite(siteId)
		Dr.stats.slept = (Dr.stats.slept or 0) + 1
	end
	Dr.kitDistance[siteId] = nil
end

---------------------------------------------------------------------------
-- Hit dressing (owner): the player is paid for it (rc_stats values it), and the
-- whole site is taken away dress.razeSeconds (10 min) after the first enemy hit or
-- loss, for good (fit.razed, saved). A site whose timer was running at a restart is
-- taken away at the start. FOB helipads are never razed (they have a use).
---------------------------------------------------------------------------

-- The side a site belongs to: an objective's owner, else the site's own side.
function Dr.siteSide(siteId)
	local id = string.match(siteId, "^O|(.+)$")
	if id then
		local objective = S.objectives[id] or S.objectives[tonumber(id)]
		return objective and objective.owner or nil
	end
	local fit = S.dress[siteId] or Dr.transient[siteId]
	return fit and fit.side or nil
end

function Dr.siteOf(name)
	return (parseName(name))
end

-- rc_stats: what a dressing object is worth to the player who destroys it.
function Dr.valueOf(name)
	local siteId, slot = parseName(name)
	local fit = siteId and (S.dress[siteId] or Dr.transient[siteId])
	if not fit or fit.kind == "pads" then
		return nil
	end
	local typeName = "site object"
	for _, row in ipairs(fit.rows or {}) do
		if tostring(row.s) == slot then
			typeName = row.t
		end
	end
	local side = Dr.siteSide(siteId)
	if side ~= "blue" and side ~= "red" then
		return nil
	end
	return { name = typeName, where = "site " .. siteId, value = cfg().rewardValue or 50000, kind = "structure", side = side }
end

function Dr.condemn(siteId, bySide)
	local fit = S.dress[siteId] or Dr.transient[siteId]
	if not fit or fit.razed or fit.razeAt or fit.kind == "pads" then
		return false
	end
	local side = Dr.siteSide(siteId)
	if bySide and side and bySide == side then
		return false -- friendly fire does not give a site away
	end
	fit.razeAt = D.now() + (cfg().razeSeconds or 600)
	S.touch()
	D.log(string.format("dress: site %s was hit; it is removed in %d min", siteId, math.floor((cfg().razeSeconds or 600) / 60)))
	return true
end

function Dr.raze(siteId)
	local fit = S.dress[siteId] or Dr.transient[siteId]
	Dr.removeSite(siteId)
	Dr.kitDistance[siteId] = nil
	if fit then
		fit.razed, fit.razeAt = true, nil
		S.touch()
	end
	Dr.stats.razed = (Dr.stats.razed or 0) + 1
	D.log("dress: site " .. siteId .. " removed (hit 10 min ago)")
end

function Dr.razeTick()
	local now = D.now()
	for siteId, fit in pairs(S.dress) do
		if fit.razeAt and now >= fit.razeAt then
			Dr.raze(siteId)
		end
	end
	for siteId, fit in pairs(Dr.transient) do
		if fit.razeAt and now >= fit.razeAt then
			Dr.raze(siteId)
		end
	end
end

-- Mission start, after the world: the kits of the live objectives, nearest the
-- action first, a few objects per tick. Fits come from the save where there is one.
function Dr.start()
	if Dr.started or not Dr.enabled() then
		return
	end
	Dr.started = true
	-- A site whose 10-minute timer was running when the mission ended goes now (the
	-- campaign clock does not run between sessions; D.now starts again at 0).
	for siteId, fit in pairs(S.dress) do
		if fit.razeAt then
			fit.razed, fit.razeAt = true, nil
			Dr.stats.razed = (Dr.stats.razed or 0) + 1
			D.log("dress: site " .. siteId .. " removed (it was hit before the restart)")
			S.touch()
		end
	end
	D.every("dress raze", 15, function()
		Dr.razeTick()
	end, 1)
	Dr.placeAllFarpPads() -- (before the kits: the pads have a use, the cap never drops them)
	if RC.ctld and RC.ctld.placeSavedFarps then
		D.try("ctld farps", RC.ctld.placeSavedFarps) -- (player-built FARPs: pads and ZELL launchers)
	end
	D.try("zell", Dr.startZell)
	if not cfg().infrastructure then
		return
	end
	local anchors = currentAnchors()
	local list = {}
	for _, objective in ipairs(S.objectiveList) do
		if objective.owner ~= "neutral" and not objective.virtual and not objective.extrasHeld and kitFor(objective) then
			list[#list + 1] = { o = objective, d = anchorDistance(objective.pos, anchors) }
		end
	end
	table.sort(list, function(a, b) return a.d < b.d end)
	for _, item in ipairs(list) do
		Dr.kitQueue[#Dr.kitQueue + 1] = item.o
	end
	startKitTicker()
end

---------------------------------------------------------------------------
-- FARP site pads (owner, 2026-11-28: "add farp pads to them like the frontline fobs
-- with dynamic spawns"). Retribution's FARP sites are tents, a command post, an ammo
-- dump and fuel depots, with no helipad. Each gets dress.farpSitePads.count single pads
-- in a row beside it, on the side away from the enemy, clear of its buildings: FARPs
-- with dynamic spawn, stocked like the FOB pads (Dr.spawnFarp), of the site's owner.
-- Placed once and saved; spawned at every start whatever the culling; never razed.
-- When the site changes hands they are taken down and set up for the new owner.
---------------------------------------------------------------------------

function Dr.farpPadSiteId(objective)
	return "F|" .. tostring(objective.id) .. "|P"
end

function Dr.placeFarpPads(objective)
	local p = cfg().farpSitePads
	if not (Dr.enabled() and p and (p.count or 0) > 0 and objective.category == "farp") then
		return nil
	end
	local siteId = Dr.farpPadSiteId(objective)
	local saved = S.dress[siteId]
	if objective.owner ~= "blue" and objective.owner ~= "red" then
		Dr.removeSite(siteId, false)
		return nil
	end
	if saved and saved.side ~= objective.owner then
		Dr.removeSite(siteId, false) -- (same places, the new owner's pads)
		saved.side = objective.owner
		S.touch()
	end
	-- The frame: past the site's farthest building, away from the nearest enemy base.
	local boxes = targetBoxes(objective)
	local cx, cy, n = 0, 0, 0
	for _, b in ipairs(boxes) do
		cx, cy, n = cx + b.x, cy + b.y, n + 1
	end
	if n == 0 then
		cx, cy = objective.pos.x, objective.pos.y
	else
		cx, cy = cx / n, cy / n
	end
	local center = { x = cx, y = cy }
	local reach = 0
	for _, b in ipairs(boxes) do
		reach = math.max(reach, math.sqrt((b.x - cx) ^ 2 + (b.y - cy) ^ 2) + math.max(b.a or 10, b.b or 10))
	end
	local toward = RC.theater.threatHeading(center, objective.owner) or 0
	local h = toward + math.pi -- the pads stand on the site's rear side
	local c = at(center, h, reach + (p.offset or 60), 0)
	local cp = S.cps[objective.cp]
	return Dr.placeSite(siteId, { kind = "pads", side = objective.owner, persist = true, count = p.count,
		frame = { c = c, h = toward }, label = Dr.uniquePadLabel(Dr.padLabel((cp and cp.name) or objective.name, "FARP"), siteId) })
end

-- Every FARP site of the campaign (Dr.start), and one that changed hands (rc_world).
function Dr.placeAllFarpPads()
	local placed = 0
	for _, objective in ipairs(S.objectiveList) do
		local ok, fit = false, nil
		if objective.category == "farp" then
			ok, fit = D.try("farp pads " .. tostring(objective.name), Dr.placeFarpPads, objective)
		end
		if ok and fit then
			placed = placed + 1
		end
	end
	if placed > 0 then
		D.log(string.format("dress: %d FARP sites have dynamic-spawn pads", placed))
	end
	return placed
end

-- The converter's FOB pads and map buildings (owner 2026-11-30, Bernau: "the converter
-- is still placing invisible farps in buildings"). They are mission-editor statics (the
-- AIRWING, captures and the slot list need them from the start), placed where the
-- campaign put its pads; the converter knows water and its landmap's towns and forests,
-- not DCS buildings. At the start each FOB's pads are fitted as one cluster, and a
-- cluster that stands on a building, on water or on a slope is REPORTED with the clear
-- spot found within 300 m (Dr.campaignPadFits, the log). It is never moved here: the
-- first version destroyed the editor's FARP statics and spawned the same names again,
-- and every multiplayer client that joined afterwards crashed DCS (2026-11-30, Festung
-- Berlin on the 414th server: DCS.exe +0xE38429 access violation reading a destroyed
-- airbase's position, under a second after setting up FOB Karlshorst and Genthin, the
-- two FOBs moved, a second time). Returns the number of FOBs whose pads are in the way.
Dr.campaignPadFits = {} -- cp id -> { name, dx, dy, shift } (m, the clear spot found)
function Dr.fitCampaignPads()
	if not (cfg().avoidScenery and world and world.searchObjects) then
		return 0
	end
	local moved = 0
	for _, cp in ipairs(S.cpList) do
		local pads = cp.helipads or {}
		if (cp.type == "fob" or cp.type == "farp") and cp.owner ~= "neutral" and #pads > 0 and pads[1].x then
			local c = { x = 0, y = 0 }
			for _, p in ipairs(pads) do
				c.x, c.y = c.x + p.x / #pads, c.y + p.y / #pads
			end
			local entries = {}
			for i, p in ipairs(pads) do
				-- (every kind checked with a single pad's footprint)
				entries[i] = { slot = i, t = "SINGLE_HELIPAD", f = p.x - c.x, r = p.y - c.y, rh = p.heading or 0, c = "pads", far = true }
			end
			local placed = fitEntries(entries, c, 0, {}, false)
			local shift = (#placed == #pads) and sqrt((placed[1].x - pads[1].x) ^ 2 + (placed[1].y - pads[1].y) ^ 2) or nil
			if not shift then
				D.warn(string.format("dress: %s's helipads stand on buildings or water with no clear ground within 300 m; they stay", cp.name))
			elseif shift >= 1 then
				-- Reported, not moved (see above): the editor's statics stay as they are.
				local dx, dy = placed[1].x - pads[1].x, placed[1].y - pads[1].y
				Dr.campaignPadFits[cp.id] = { name = cp.name, dx = dx, dy = dy, shift = shift }
				moved = moved + 1
				Dr.stats.campaignPadsBlocked = (Dr.stats.campaignPadsBlocked or 0) + 1
				D.warn(string.format("dress: %s's %d helipads stand on a map building, water or a slope; clear ground %.0f m away "
					.. "(%.0f m north, %.0f m east). They are left in place (moving an editor FARP crashes joining clients)",
					cp.name, #pads, shift, dx, dy))
			end
		end
	end
	return moved
end

function Dr.summary()
	local s = Dr.stats
	return string.format("dress: %d sites, %d statics + %d parked vehicles, %d clusters dropped (terrain, roads, map buildings), %d mirrored, %d over the cap, %d failed, %d map-building checks, %d slept, %d made room, %d razed, %d ZELL launchers",
		s.sites, s.statics, s.vehicles, s.dropped, s.mirrored, s.capped, s.failed, s.sceneryCalls, s.slept or 0, s.evicted or 0, s.razed or 0, s.zell or 0)
end

---------------------------------------------------------------------------
-- ZELL launchers: a hint for the player who spawns on one (dress.zell.hint)
---------------------------------------------------------------------------

-- Every launcher a player can spawn on: the runtime's (Dr.zellLive) and the
-- converter's beside FOB pads (cp.zellLaunchers, editor statics). name -> { def, x, y }.
function Dr.zellLaunchers()
	local out = {}
	for _, cp in ipairs(S.cpList or {}) do
		for _, l in ipairs(cp.zellLaunchers or {}) do
			local def = Dr.zellDef(l.type)
			if def and l.rcName then
				out[l.rcName] = { def = def, x = l.x, y = l.y, side = cp.owner }
			end
		end
	end
	for name, l in pairs(Dr.zellLive) do
		out[name] = l
	end
	return out
end

-- The launcher a unit was born on: the birth event's place, else the nearest one of
-- its type within 60 m (a dynamic-spawn birth may come without a place).
function Dr.zellAt(event)
	local unit = event.initiator
	local okT, typeName = pcall(function() return unit:getTypeName() end)
	if not (okT and typeName) then
		return nil
	end
	local all = Dr.zellLaunchers()
	local okP, placeName = pcall(function() return event.place and event.place:getName() end)
	if okP and placeName and all[placeName] and all[placeName].def.aircraft == typeName then
		return placeName, all[placeName]
	end
	local okU, p = pcall(function() return unit:getPoint() end)
	if not (okU and p) then
		return nil
	end
	local best, bestName, bestD = nil, nil, 60 * 60
	for name, l in pairs(all) do
		if l.def.aircraft == typeName and l.x then
			local d = (l.x - p.x) ^ 2 + (l.y - p.z) ^ 2
			if d <= bestD then
				best, bestName, bestD = l, name, d
			end
		end
	end
	return bestName, best
end

function Dr.zellBirth(event)
	local z = cfg().zell
	if not (z and z.enabled and z.hint) or not (event and event.id == world.event.S_EVENT_BIRTH and event.initiator) then
		return false
	end
	local okN, player = pcall(function() return event.initiator:getPlayerName() end)
	if not (okN and player) then
		return false
	end
	local name, l = Dr.zellAt(event)
	if not l then
		return false
	end
	local okG, groupId = pcall(function() return event.initiator:getGroup():getID() end)
	if not (okG and groupId) or not (trigger and trigger.action and trigger.action.outTextForGroup) then
		return false
	end
	local text = string.format("%s: you are on a zero-length launcher. Check that the %s is loaded "
		.. "(rearm menu if it is not), then use the %s's ZELL launch procedure. Launchers are for players only.",
		name, l.def.booster or "ZELL booster", l.def.aircraft)
	D.try("zell hint", trigger.action.outTextForGroup, groupId, text, 25)
	Dr.stats.zellHints = (Dr.stats.zellHints or 0) + 1
	return true
end

function Dr.startZell()
	local z = cfg().zell
	if not (z and z.enabled and z.hint) or Dr.zellHandler or not (world and world.addEventHandler) then
		return
	end
	Dr.zellHandler = {
		onEvent = function(_, event)
			D.try("zell birth", Dr.zellBirth, event)
		end,
	}
	world.addEventHandler(Dr.zellHandler)
end

-- For the stubbed tests.
Dr.geometry = { boxOf = boxOf, overlaps = overlaps, toFrame = toFrame, at = at }
