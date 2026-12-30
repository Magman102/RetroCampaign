-- sim_api.lua: what the simulated DCS (sim_world.lua) needs on top of the test stubs,
-- loaded after them and before the runtime (simulate.py).
--
-- The stubs answer the runtime's calls and record them. Here they get the parts a moving
-- world needs: groups by side (coalition.getGroups: without it the runtime switches off its
-- resting ground units and its aircraft count), parked spots and real places for airfields,
-- and a record of every group that appears or is taken away, with the runtime code that did it.

SIM = { births = {}, gone = {}, issues = {}, issueAt = {}, started = false, params = SIM_PARAMS or {} }

local SIDE = { [1] = "red", [2] = "blue" }
for side, c in pairs(RetroCampaignData.meta.sideCountry) do
	STUB.countryCoalition[c.id] = (side == "blue") and 2 or 1
end

-- The side of a DCS group ("blue", "red" or nil). MOOSE's spawns have no country in the stub.
function SIM.sideOf(name, g)
	g = g or STUB.groups[name]
	if not g then return nil end
	if not g.simSide then
		local sq = RC and RC.air and RC.air.groupSquadron and RC.air.groupSquadron[name]
		sq = sq and RC.state.squadrons[sq]
		g.simSide = sq and sq.side or SIDE[STUB.countryCoalition[g.countryId] or 0]
	end
	return g.simSide
end

function SIM.lead(name)
	for _, un in ipairs(STUB.unitsOf(name)) do
		local u = STUB.units[un]
		if u and u.alive then return u, un end
	end
end

function SIM.alive(name)
	local n = 0
	for _, un in ipairs(STUB.unitsOf(name)) do
		if STUB.units[un].alive then n = n + 1 end
	end
	return n
end

-- One thing worth a look, once per kind and subject; the count says how often.
function SIM.issue(kind, subject, text, p)
	local key = kind .. "|" .. tostring(subject)
	local known = SIM.issueAt[key]
	if known then
		known.n = known.n + 1
		return
	end
	local i = { t = STUB.time, kind = kind, text = text, n = 1, x = p and p.x, y = p and (p.z or p.y) }
	SIM.issueAt[key] = i
	SIM.issues[#SIM.issues + 1] = i
end

---------------------------------------------------------------------------
-- Who did it: "rc_ground:1304 < rc_ground:3068" (simulate.py loads each module under its name)
---------------------------------------------------------------------------
local function by()
	local out = {}
	for level = 3, 24 do
		local info = debug.getinfo(level, "Sl")
		if not info then break end
		local module = string.match(info.short_src or "", "(rc_%w+)")
		if module and module ~= "rc_dcs" then
			out[#out + 1] = module .. ":" .. tostring(info.currentline)
			if #out == 4 then break end
		end
	end
	return table.concat(out, " < ")
end

local addGroup = coalition.addGroup
function coalition.addGroup(countryId, category, data)
	local group = addGroup(countryId, category, data)
	local g = STUB.groups[data.name]
	if g then
		g.bornAt = STUB.time
		if data.uncontrolled then -- (parked: not in the air)
			for _, un in ipairs(STUB.unitsOf(data.name)) do STUB.units[un].air = false end
		end
		for i, un in ipairs(STUB.unitsOf(data.name)) do
			local d = data.units[i]
			if d and STUB.units[un] then STUB.units[un].heading = d.heading end
		end
		SIM.births[#SIM.births + 1] = { t = STUB.time, name = data.name, by = by() }
	end
	return group
end

local getByName = Group.getByName
function Group.getByName(name)
	local o = getByName(name)
	if not o then return nil end
	local destroy = o.destroy
	o.destroy = function(self)
		local g = STUB.groups[name]
		if g and g.alive then
			local u = SIM.lead(name)
			SIM.gone[#SIM.gone + 1] = { t = STUB.time, name = name, n = SIM.alive(name), by = by(), category = g.category,
				side = SIM.sideOf(name, g), x = u and u.point.x, y = u and u.point.z,
				record = RC and RC.ground and RC.ground.groups[name] }
		end
		return destroy(self)
	end
	o.getCoalition = function() local s = SIM.sideOf(name) return s == "blue" and 2 or s == "red" and 1 or 0 end
	o.getCategory = function() return STUB.groups[name] and STUB.groups[name].category end
	return o
end

function coalition.getGroups(side, category)
	local out, want = {}, SIDE[side]
	for name, g in pairs(STUB.groups) do
		if g.alive and (category == nil or g.category == category) and SIM.sideOf(name, g) == want then
			out[#out + 1] = Group.getByName(name)
		end
	end
	if category == nil or category == Group.Category.AIRPLANE then
		for _, p in ipairs(STUB.players[side] or {}) do
			if p.unit then out[#out + 1] = p.unit:getGroup() end
		end
	end
	return out
end

-- Units with a side, a type and a velocity, as the events and searches read them.
local unitByName = Unit.getByName
function Unit.getByName(name)
	local o = unitByName(name)
	local u = o and STUB.units[name]
	if not u then return o end
	local g = STUB.groups[u.group]
	o.getCoalition = o.getCoalition or function() local s = SIM.sideOf(u.group) return s == "blue" and 2 or s == "red" and 1 or 0 end
	o.getTypeName = o.getTypeName or function() return u.type end
	o.getDesc = o.getDesc or function()
		local c = g and g.category
		return { category = c == 0 and 0 or c == 1 and 1 or c == 3 and 3 or 2, attributes = {} }
	end
	o.inAir = o.inAir or function() return u.air == true end
	o.getVelocity = o.getVelocity or function() return u.vel or { x = 0, y = 0, z = 0 } end
	return o
end

---------------------------------------------------------------------------
-- Airfields: their places and parking (the stub has them all at 0, 0 without a spot)
---------------------------------------------------------------------------
for _, cp in ipairs(RetroCampaignData.controlPoints) do
	local a = cp.dcsAirbaseName and STUB.airbases[cp.dcsAirbaseName]
	if a then
		a.point = { x = cp.pos.x, y = 100, z = cp.pos.y }
		a.parking = {}
		for i = 1, math.min(cp.parkingTotal or cp.dcsParkingSlots or 0, 80) do
			a.parking[i] = { Term_Index = i, Term_Type = 104, fDistToRW = 300 + i * 10,
				vTerminalPos = { x = cp.pos.x + 300 + (i % 10) * 60, y = 100, z = cp.pos.y + math.floor(i / 10) * 60 } }
		end
	end
	for _, pad in ipairs(cp.helipads or {}) do
		local h = pad.rcName and STUB.airbases[pad.rcName]
		local p = pad.pos or cp.pos
		if h then h.point = { x = p.x, y = 100, z = p.y } end
	end
end

-- The log with mission time, for the report.
SIM.log = {}
for _, level in ipairs({ "info", "warning", "error" }) do
	local original = env[level]
	env[level] = function(s, ...)
		SIM.log[#SIM.log + 1] = { STUB.time, level, tostring(s) }
		return original(s, ...)
	end
end
