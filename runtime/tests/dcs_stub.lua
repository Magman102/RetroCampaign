-- A minimal stand-in for the DCS scripting API, for tests in plain Lua 5.1.
-- It records what the runtime does; it does not simulate DCS behaviour.
-- Only functions the runtime calls are present, with the real signatures.

STUB = {
	time = 0,
	logs = { info = {}, warning = {}, error = {} },
	timers = {},
	groups = {}, -- name -> { category, countryId, data, alive }
	statics = {},
	units = {}, -- name -> { group = name, point = vec3 }
	airbases = {}, -- name -> { coalition, autoCapture }
	marks = {}, -- id -> { kind = , ... }
	handlers = {},
	failNames = {}, -- names whose spawn raises (to test isolation)
	byGroup = {}, -- group name -> unit names in spawn order (see STUB.unitsOf)
	parkingReads = { all = 0, free = 0 }, -- Airbase:getParking calls (rc_parked keeps a field's ramp)
}

-- Units by group (test speed: Group:getUnits used to scan every unit in the world).
-- Every new key of STUB.units is recorded, also one a test adds directly; entries
-- are checked against STUB.units on use, so removals need no bookkeeping.
setmetatable(STUB.units, { __newindex = function(t, k, v)
	rawset(t, k, v)
	if type(v) == "table" and v.group then
		local list = STUB.byGroup[v.group]
		if not list then
			list = {}
			STUB.byGroup[v.group] = list
		end
		list[#list + 1] = k
	end
end })

function STUB.unitsOf(group)
	local list = STUB.byGroup[group]
	if not list then return {} end
	local out, seen, dirty = {}, {}, false
	for _, name in ipairs(list) do
		local u = rawget(STUB.units, name)
		if u and u.group == group and not seen[name] then
			seen[name] = true
			out[#out + 1] = name
		else
			dirty = true
		end
	end
	if dirty then
		local clean = {}
		for i, name in ipairs(out) do clean[i] = name end
		STUB.byGroup[group] = clean
	end
	return out
end

env = {
	info = function(s) table.insert(STUB.logs.info, s) end,
	warning = function(s) table.insert(STUB.logs.warning, s) end,
	error = function(s) table.insert(STUB.logs.error, s) end,
}

timer = {
	getTime = function() return STUB.time end,
	getAbsTime = function() return 43200 + STUB.time end, -- (seconds since midnight; the stub's missions start at noon)
	scheduleFunction = function(fn, arg, time)
		table.insert(STUB.timers, { fn = fn, arg = arg, time = time })
	end,
}

-- A server with frames (nil: every call runs at its own time), as the owner's dcs.log of
-- 2026-12-23 shows DCS: a frame simulates the mission time that passed since the last one
-- began, bit by bit, so real time goes on between the calls of one frame (0.8 to 1.1 ms per
-- ms of mission time on a server that is full), then come the rest of the frame and, on a
-- fast server, a wait. frame(): the length of the next frame in seconds. Of it 9 ms (rest,
-- in seconds; more where the server also draws the picture) are not simulation, so long
-- frames are nearly all simulation. real: the real time now.
STUB.server = nil
function STUB.frameTo(due)
	local sv = STUB.server
	if not sv then return end
	if not sv.start then
		sv.start, sv.from, sv.done, sv.length = sv.real, STUB.time, STUB.time, sv.frame()
	end
	while sv.done < due do
		-- (many quiet frames at once: all but the last few in one go)
		local gap = due - sv.done
		if gap > 20 * sv.length then
			local skip = gap - 10 * sv.length
			sv.start, sv.from, sv.done = sv.start + skip, sv.from + skip, sv.done + skip
		end
		-- The next frame begins when this one is over, and simulates as long as this one took.
		sv.start, sv.from, sv.done = sv.start + sv.length, sv.done, sv.done + sv.length
		sv.length = sv.freeze or sv.frame()
		sv.freeze = nil
	end
	local pace = math.max(0.25, 1 - (sv.rest or 0.009) / math.max(sv.length, 0.001))
	sv.real = math.max(sv.real, sv.start + (due - sv.from) * pace)
end

-- Nobody on it: real time goes on, mission time does not.
function STUB.pause(seconds)
	local sv = STUB.server
	sv.real, sv.start = sv.real + seconds, sv.start and sv.start + seconds
end

-- DCS.getRealTime through net.dostring_in("gui", ...), while STUB.realTime is set.
STUB.gui = function(state, code)
	if state == "gui" and STUB.realTime and string.find(code, "DCS.getRealTime", 1, true) then
		return tostring(STUB.realTime()), true
	end
	return "", false
end

-- Runs scheduled functions until `untilTime`, in time order.
function STUB.run(untilTime)
	while true do
		local best
		for i, t in ipairs(STUB.timers) do
			if t.time <= untilTime and (not best or t.time < STUB.timers[best].time) then
				best = i
			end
		end
		if not best then break end
		local t = table.remove(STUB.timers, best)
		STUB.frameTo(t.time)
		STUB.time = math.max(STUB.time, t.time)
		local nextTime = t.fn(t.arg, STUB.time)
		if nextTime then
			table.insert(STUB.timers, { fn = t.fn, arg = t.arg, time = nextTime })
		end
	end
	STUB.time = untilTime
end

coalition = { side = { NEUTRAL = 0, RED = 1, BLUE = 2 } }
country = { id = {} }
world = { event = { S_EVENT_CRASH = 5, S_EVENT_DEAD = 8, S_EVENT_BASE_CAPTURED = 10, S_EVENT_MISSION_END = 12, S_EVENT_KILL = 28, S_EVENT_UNIT_LOST = 30 } }
Object = { Category = { UNIT = 1, WEAPON = 2, STATIC = 3, BASE = 4, SCENERY = 5, CARGO = 6 } }
function Object.getCategory(o) return o.category end

-- In-memory file system shared across "restarts" (STUB.fs is injected by the test).
STUB.fs = STUB.fs or {}
io = {
	open = function(path, mode)
		if string.sub(mode, 1, 1) == "r" then
			local text = STUB.fs[path]
			if not text then return nil, "no such file" end
			return { read = function() return text end, close = function() end }
		end
		local parts = {}
		return {
			write = function(_, s) parts[#parts + 1] = s end,
			close = function()
				STUB.fs[path] = table.concat(parts)
			end,
		}
	end,
}
lfs = { writedir = function() return "C:/SavedGames/DCS/" end, mkdir = function() return true end }
-- lfs.dir(path): an iterator over the names in a folder ("." and ".." first, as in DCS).
function lfs.dir(dir)
	local prefix = string.gsub(dir, "/+$", "") .. "/"
	local names, seen = { ".", ".." }, {}
	for path in pairs(STUB.fs) do
		if string.sub(path, 1, #prefix) == prefix then
			local name = string.match(string.sub(path, #prefix + 1), "^[^/]+")
			if name and not seen[name] then
				seen[name] = true
				names[#names + 1] = name
			end
		end
	end
	local i = 0
	return function()
		i = i + 1
		return names[i]
	end
end
os = {
	remove = function(path) STUB.fs[path] = nil return true end,
	rename = function(a, b)
		if not STUB.fs[a] then return nil, "no such file" end
		STUB.fs[b] = STUB.fs[a]
		STUB.fs[a] = nil
		return true
	end,
}

Group = { Category = { AIRPLANE = 0, HELICOPTER = 1, GROUND = 2, SHIP = 3, TRAIN = 4 } }
Unit = {}
StaticObject = {}
Airbase = {}

STUB.ids, STUB.nextId, STUB.commands = {}, 1000, {}
STUB.countryCoalition = {} -- country id -> coalition id (a test fills it for world.searchObjects)
local function idOf(name)
	if not STUB.ids[name] then
		STUB.nextId = STUB.nextId + 1
		STUB.ids[name] = STUB.nextId
	end
	return STUB.ids[name]
end
local function object(name, store)
	return {
		isExist = function() return store[name] ~= nil and store[name].alive end,
		getName = function() return name end,
		getID = function() return idOf(name) end,
		getPoint = function() return store[name].point end,
		getLife = function() return store[name].alive and (store[name].life or 10) or 0 end, -- a test sets .life (damage)
		getUnits = function()
			local out = {}
			for _, unitName in ipairs(STUB.unitsOf(name)) do
				local u = STUB.units[unitName]
				if u.alive then
					-- (u.air = false: on the ground; u.vel = { x, y, z } m/s: rc_gci reads both)
					out[#out + 1] = { getPoint = function() return u.point end, getName = function() return unitName end,
						getTypeName = function() return u.type end, inAir = function() return u.air ~= false end,
						getVelocity = function() return u.vel or { x = 0, y = 0, z = 0 } end,
						isExist = function() return u.alive end }
				end
			end
			return out
		end,
		destroy = function()
			for _, unitName in ipairs(STUB.unitsOf(name)) do
				STUB.units[unitName] = nil
			end
			store[name] = nil
		end,
		enableEmission = function(_, on) STUB.emission[name] = on end,
		getController = function()
			return {
				setOnOff = function(_, on) assert(type(on) == "boolean") STUB.aiOff = STUB.aiOff or {} STUB.aiOff[name] = not on end,
				setOption = function(_, id, value)
					STUB.allOptions = STUB.allOptions or {}
					STUB.allOptions[name] = STUB.allOptions[name] or {}
					STUB.allOptions[name][id] = value
					if id == 28 then STUB.options[name] = { id = id, value = value } end
					if id == 9 then STUB.alarm[name] = value end
				end,
				setTask = function(_, task)
					assert(task.id == "Mission" and #task.params.route.points >= 1, "bad route task")
					STUB.routes[name] = task.params.route.points
				end,
				pushTask = function(_, task)
					if task.id == "Mission" then -- a GCI vector or maneuver on top of MOOSE's task (rc_gci)
						assert(#task.params.route.points >= 2, "bad pushed route")
						for _, p in ipairs(task.params.route.points) do
							assert(type(p.x) == "number" and type(p.alt) == "number" and type(p.speed) == "number"
								and (p.alt_type == "BARO" or p.alt_type == "RADIO"), "bad pushed waypoint")
						end
						STUB.pushed = STUB.pushed or {}
						STUB.pushed[name] = task.params.route.points
						STUB.pushCount = (STUB.pushCount or 0) + 1
						return
					end
					assert(task.id == "FireAtPoint" and type(task.params.point.x) == "number" and task.params.expendQty > 0)
					STUB.fireMissions = STUB.fireMissions + 1
					STUB.lastPush = { group = name, task = task }
					STUB.pushes = STUB.pushes or {}
					table.insert(STUB.pushes, STUB.lastPush)
					STUB.lastFire = STUB.lastFire or {}
					STUB.lastFire[name] = { x = task.params.point.x, y = task.params.point.y, radius = task.params.radius }
				end,
				popTask = function()
					STUB.pops = STUB.pops or {}
					STUB.pops[name] = (STUB.pops[name] or 0) + 1
					if STUB.pushed then STUB.pushed[name] = nil end
				end,
				getDetectedTargets = function()
					return (STUB.detected and STUB.detected[name]) or {}
				end,
				setCommand = function(_, command)
					assert(type(command) == "table" and type(command.id) == "string" and type(command.params) == "table", "bad command")
					if command.id == "ActivateBeacon" then
						local p = command.params
						assert(type(p.frequency) == "number" and type(p.channel) == "number" and type(p.unitId) == "number"
							and type(p.callsign) == "string", "bad beacon")
					end
					STUB.commands[name] = STUB.commands[name] or {}
					table.insert(STUB.commands[name], command)
				end,
			}
		end,
	}
end

function coalition.addGroup(countryId, category, data)
	assert(type(countryId) == "number", "countryId must be a number")
	if category == -1 then
		-- A static group (a FARP with dynamic spawn, as MOOSE's SPAWNSTATIC:InitFARP adds it).
		assert(type(data.name) == "string" and #data.units >= 1, "static group needs a name and units")
		for _, u in ipairs(data.units) do
			assert(u.category == "Heliports" and type(u.type) == "string" and type(u.name) == "string", "bad static group unit")
			assert(not STUB.statics[u.name], "duplicate static name " .. u.name)
			if STUB.failNames[u.name] then error("stub: forced failure") end
			STUB.statics[u.name] = { countryId = countryId, data = u, alive = true, point = { x = u.x, y = 0, z = u.y }, group = data.name }
			STUB.airbases[u.name] = STUB.airbases[u.name] or { farp = true, dynamicSpawn = u.dynamicSpawn }
		end
		return object(data.units[1].name, STUB.statics)
	end
	assert(category == Group.Category.GROUND or category == Group.Category.SHIP or category == Group.Category.AIRPLANE, "bad category")
	assert(type(data.name) == "string" and #data.units > 0, "group needs a name and units")
	if category == Group.Category.AIRPLANE and data.uncontrolled then
		-- An uncontrolled aircraft on a parking spot (rc_parked): from parking, no AI task.
		local wp = data.route.points[1]
		assert(wp.type == "TakeOffParking" and type(wp.airdromeId) == "number" and #data.units == 1, "bad parked group")
		assert(data.units[1].parking ~= nil and type(data.units[1].payload) == "table", "bad parked unit")
	elseif category == Group.Category.AIRPLANE then
		-- An air start: altitude, speed, payload and a route with an Orbit task (rc_jtac).
		for _, u in ipairs(data.units) do
			assert(type(u.alt) == "number" and u.alt > 100 and type(u.speed) == "number" and type(u.payload) == "table", "bad air unit")
		end
		local orbit = false
		for _, wp in ipairs(data.route.points) do
			for _, t in ipairs(wp.task and wp.task.id == "ComboTask" and wp.task.params.tasks or {}) do
				if t.id == "Orbit" then
					orbit = true
					assert(t.params.pattern == "Circle" or (t.params.pattern == "Race-Track" and type(t.params.point2.x) == "number"), "bad orbit")
				end
			end
		end
		assert(orbit, "air group without an orbit")
	end
	if STUB.failNames[data.name] then error("stub: forced failure") end
	if STUB.groups[data.name] then
		-- DCS replaces a group that is added under an existing name.
		for _, unitName in ipairs(STUB.unitsOf(data.name)) do
			STUB.units[unitName] = nil
		end
		STUB.groups[data.name] = nil
		STUB.replaced = (STUB.replaced or 0) + 1
	end
	for _, u in ipairs(data.units) do
		assert(type(u.type) == "string" and type(u.x) == "number" and type(u.y) == "number", "bad unit")
		assert(u.heading >= -7 and u.heading <= 7, "heading must be radians")
		assert(not STUB.units[u.name], "duplicate unit name " .. u.name)
		STUB.units[u.name] = { group = data.name, alive = true, point = { x = u.x, y = 0, z = u.y }, type = u.type }
	end
	STUB.groups[data.name] = { category = category, countryId = countryId, data = data, alive = true }
	return object(data.name, STUB.groups)
end

function coalition.addStaticObject(countryId, data)
	assert(type(countryId) == "number" and type(data.name) == "string" and type(data.type) == "string")
	assert(type(data.category) == "string", "static needs a category")
	if STUB.failNames[data.name] then error("stub: forced failure") end
	assert(not STUB.statics[data.name], "duplicate static name " .. data.name)
	STUB.statics[data.name] = { countryId = countryId, data = data, alive = true, point = { x = data.x, y = 0, z = data.y } }
	return object(data.name, STUB.statics)
end

function Group.getByName(name)
	if STUB.groups[name] then return object(name, STUB.groups) end
	return nil
end

function Unit.getByName(name)
	if STUB.units[name] then
		local o = object(name, STUB.units)
		o.getGroup = function() return Group.getByName(STUB.units[name].group) end
		return o
	end
	return nil
end

-- side id -> list of { x, y } player positions; optional: fighter = true (a fighter
-- type), heli = true, ground = true (Combined Arms), parked = true (not in the air).
-- Without the options a unit has only getPoint, as the older tests expect.
STUB.players = { [1] = {}, [2] = {} }
function coalition.getPlayers(side)
	local out = {}
	for _, p in ipairs(STUB.players[side] or {}) do
		local u = p.unit or { getPoint = function() return { x = p.x, y = 5000, z = p.y } end } -- p.unit: a STUB.addPlayer unit
		if not p.unit and p.vx then -- (a moving player: its velocity, m/s, map x and y)
			u.getVelocity = function() return { x = p.vx, y = 0, z = p.vy or 0 } end
		end
		if not p.unit and (p.fighter or p.heli or p.ground or p.parked) then
			u.inAir = function() return not p.parked and not p.ground end
			u.getDesc = function()
				return { category = (p.ground and 2) or (p.heli and 1) or 0,
					attributes = p.fighter and { Fighters = true } or {} }
			end
		end
		out[#out + 1] = u
	end
	return out
end

atmosphere = {}
function atmosphere.getWind(p)
	assert(type(p.x) == "number" and type(p.z) == "number")
	return STUB.wind or { x = 0, y = 0, z = 0 }
end

function StaticObject.getByName(name)
	if STUB.statics[name] then return object(name, STUB.statics) end
	return nil
end

local function airbaseObject(name)
	local a = STUB.airbases[name]
	return {
		getName = function() return name end,
		getID = function() return idOf(name) end,
		-- (a test's own airfield: a.point, a.runways)
		getPoint = function() return a.point or { x = 0, y = 0, z = 0 } end,
		getDesc = function() return { category = a.farp and 1 or 0 } end,
		-- Parking spots (rc_parked): a test sets a.parking = { { Term_Index, Term_Type,
		-- vTerminalPos, fDistToRW, taken = bool } }; none otherwise. available: free ones only.
		getParking = function(_, available)
			local key = available and "free" or "all"
			STUB.parkingReads[key] = STUB.parkingReads[key] + 1
			local out = {}
			for _, spot in ipairs(a.parking or {}) do
				local blocked = spot.taken
				if available and not blocked then
					-- a static or unit standing on it (DCS: the spot is not available)
					for _, s in pairs(STUB.statics) do
						local dx, dz = s.point.x - spot.vTerminalPos.x, s.point.z - spot.vTerminalPos.z
						if dx * dx + dz * dz < 4 then blocked = true end
					end
				end
				if not available or not blocked then
					out[#out + 1] = { Term_Index = spot.Term_Index, Term_Type = spot.Term_Type, fDistToRW = spot.fDistToRW,
						TO_AC = false, vTerminalPos = { x = spot.vTerminalPos.x, y = spot.vTerminalPos.y, z = spot.vTerminalPos.z } }
				end
			end
			return out
		end,
		-- Runways (rc_parked headings): a test sets a.runways = { { position = vec3, course = -heading rad, length } }.
		getRunways = function() return a.runways or {} end,
		autoCapture = function(_, on) a.autoCapture = on end,
		setCoalition = function(_, side) a.coalition = side end,
		getCoalition = function() return a.coalition end,
		getWarehouse = function()
			return {
				getLiquidAmount = function(_, liquid) assert(liquid == 0) return a.fuel or 0 end,
				setLiquidAmount = function(_, liquid, kg)
					assert(liquid >= 0 and liquid <= 3 and kg >= 0)
					if liquid == 0 then a.fuel = kg end
					a.liquids = a.liquids or {}
					a.liquids[liquid] = kg
				end,
				getInventory = function() a.items = a.items or {} return { aircraft = a.items, weapon = {}, liquids = {} } end,
				getItemCount = function(_, item) return (a.items or {})[item] or 0 end,
				setItem = function(_, item, n)
					assert(type(item) == "string" and type(n) == "number" and n >= 0)
					a.items = a.items or {}
					a.items[item] = (n > 0) and n or nil
				end,
			}
		end,
	}
end

function Airbase.getByName(name)
	if STUB.airbases[name] then return airbaseObject(name) end
	return nil
end

function world.getAirbases()
	local out = {}
	for name in pairs(STUB.airbases) do out[#out + 1] = airbaseObject(name) end
	return out
end

function world.addEventHandler(h) table.insert(STUB.handlers, h) end

-- As DCS's Scripts/World/EventHandlers.lua: world.onEvent calls every handler in turn,
-- unprotected (a failing handler raises out of it). The runtime may wrap it.
world.eventHandlers = STUB.handlers
function world.onEvent(event)
	for _, h in pairs(world.eventHandlers) do h:onEvent(event) end
end

function STUB.fire(event)
	world.onEvent(event)
end

local function isVec3(p) return type(p) == "table" and type(p.x) == "number" and type(p.z) == "number" end
local function isColor(c) return type(c) == "table" and #c == 4 end
local function isCoalition(c) return c == -1 or c == 0 or c == 1 or c == 2 end
local function newMark(id, mark)
	assert(type(id) == "number" and not STUB.marks[id], "mark id must be new")
	STUB.marks[id] = mark
end

missionCommands = {}
STUB.menus, STUB.coalitionText = {}, {}
function missionCommands.addSubMenuForCoalition(side, name, parent)
	assert((side == 1 or side == 2) and type(name) == "string")
	return { side, name, parent = parent }
end
function missionCommands.addCommandForCoalition(side, name, path, fn, arg)
	assert((side == 1 or side == 2) and type(name) == "string" and type(path) == "table" and type(fn) == "function")
	local handle = { side, name, parent = path, command = true }
	table.insert(STUB.menus, { side = side, name = name, fn = fn, arg = arg, path = path, handle = handle })
	return handle
end
STUB.menusRemoved = 0
local function under(path, item)
	while item do
		if item == path then return true end
		item = item.parent
	end
	return false
end
function missionCommands.removeItemForCoalition(side, path)
	assert((side == 1 or side == 2) and type(path) == "table", "removeItemForCoalition needs a path")
	local keep = {}
	for _, m in ipairs(STUB.menus) do
		if m.side == side and (m.handle == path or under(path, m.path)) then
			STUB.menusRemoved = STUB.menusRemoved + 1
		else
			keep[#keep + 1] = m
		end
	end
	STUB.menus = keep
end
-- The menu path of an entry as text: "Campaign/JTAC/JTAC 1: .../Next target".
function STUB.menuPath(m)
	local parts = { m.name }
	local item = m.path
	while item do
		table.insert(parts, 1, item[2])
		item = item.parent
	end
	return table.concat(parts, "/")
end
trigger = { action = {} }
function trigger.action.outTextForCoalition(side, text, seconds)
	assert((side == 1 or side == 2) and type(text) == "string" and #text > 0 and type(seconds) == "number")
	table.insert(STUB.coalitionText, { side = side, text = text })
end
STUB.options, STUB.flags, STUB.messages, STUB.routes, STUB.fireMissions = {}, {}, {}, {}, 0
STUB.alarm, STUB.emission = {}, {}
-- Only the ground options: rc_air's flight options stay off in the tests (no AI.Option.Air).
AI = { Option = { Ground = { id = { ALARM_STATE = 9 }, val = { ALARM_STATE = { AUTO = 0, GREEN = 1, RED = 2 } } } } }
function trigger.action.outText(text, seconds) assert(type(text) == "string" and type(seconds) == "number") table.insert(STUB.messages, text) end
function trigger.action.setUserFlag(flag, value) STUB.flags[tostring(flag)] = value end
-- (Hoggit: trigger.action.explosion(Vec3 point, number power). The stub kills living
-- units within 20 m and fires their death events, as DCS would.)
function trigger.action.explosion(point, power)
	assert(type(point) == "table" and type(point.x) == "number" and type(point.z) == "number" and type(power) == "number",
		"bad explosion")
	STUB.explosions = STUB.explosions or {}
	STUB.explosions[#STUB.explosions + 1] = { x = point.x, y = point.z, power = power }
	for name, u in pairs(STUB.units) do
		local p = u.point
		if u.alive and p and (p.x - point.x) ^ 2 + (p.z - point.z) ^ 2 < 400 then
			u.alive = false
			STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return name end,
				getPoint = function() return p end } })
		end
	end
end

function trigger.action.circleToAll(coa, id, center, radius, color, fill, lineType, readOnly, message)
	assert(isCoalition(coa) and isVec3(center) and radius > 0 and isColor(color) and isColor(fill))
	assert(type(lineType) == "number" and readOnly == true)
	newMark(id, { kind = "circle", lineType = lineType, color = color, coalition = coa })
end

function trigger.action.lineToAll(coa, id, from, to, color, lineType, readOnly, message)
	assert(isCoalition(coa) and isVec3(from) and isVec3(to) and isColor(color) and type(lineType) == "number")
	newMark(id, { kind = "line", lineType = lineType, color = color, coalition = coa })
end

function trigger.action.textToAll(coa, id, point, color, fill, fontSize, readOnly, text)
	assert(isCoalition(coa) and isVec3(point) and isColor(color) and isColor(fill))
	assert(type(fontSize) == "number" and type(text) == "string")
	newMark(id, { kind = "text", text = text, color = color, coalition = coa, fill = fill, fontSize = fontSize })
end

function trigger.action.markupToAll(shape, coa, id, ...)
	local args = { ... }
	assert(shape == 7 and isCoalition(coa), "only freeform shapes are used")
	local n = 0
	while isVec3(args[n + 1]) do n = n + 1 end
	assert(n >= 3, "a freeform shape needs 3 or more points, got " .. n)
	assert(isColor(args[n + 1]) and isColor(args[n + 2]) and type(args[n + 3]) == "number" and args[n + 4] == true)
	newMark(id, { kind = "polygon", points = n, lineType = args[n + 3], color = args[n + 1], coalition = coa })
end

land = { SurfaceType = { LAND = 1, SHALLOW_WATER = 2, WATER = 3, ROAD = 4, RUNWAY = 5 } }
function land.getSurfaceType(p)
	assert(type(p.x) == "number" and type(p.y) == "number")
	if STUB.water and STUB.water(p) then return land.SurfaceType.WATER end
	if STUB.surface then
		local s = STUB.surface(p)
		if s then return s end
	end
	return land.SurfaceType.LAND
end
function land.getHeight(p)
	assert(type(p.x) == "number" and type(p.y) == "number")
	return STUB.height and STUB.height(p) or 100
end
-- STUB.visible(a, b): optional line-of-sight rule for a test (default: everything is visible).
function land.isVisible(a, b)
	assert(type(a.z) == "number" and type(b.z) == "number")
	if STUB.visible then return STUB.visible(a, b) end
	return true
end
function land.getClosestPointOnRoads(kind, x, y)
	assert(kind == "roads" or kind == "rails")
	assert(type(x) == "number" and type(y) == "number")
	if STUB.road then return STUB.road(x, y) end -- a test's road network
	return x, y
end

-- world.searchObjects over STUB.scenery ({ x, y } points), or every search finds
-- one when STUB.sceneryEverywhere is set.
world.VolumeType = { SEGMENT = 0, BOX = 1, SPHERE = 2, PYRAMID = 3 }
-- world.removeJunk(volume): the test reads STUB.junkCalls; returns how many were removed.
STUB.junkCalls = {}
function world.removeJunk(volume)
	assert(volume.id == world.VolumeType.SPHERE and type(volume.params.point.z) == "number" and volume.params.radius > 0)
	STUB.junkCalls[#STUB.junkCalls + 1] = volume.params
	return 3
end
STUB.scenery = {}
STUB.sceneryCalls = 0
STUB.unitSearches = 0
local function searchUnits(volume, handler)
	STUB.unitSearches = STUB.unitSearches + 1
	local c, r, n = volume.params.point, volume.params.radius, 0
	for unitName, u in pairs(STUB.units) do
		local g = STUB.groups[u.group]
		if u.alive and g and u.point then
			local dx, dz = u.point.x - c.x, u.point.z - c.z
			if dx * dx + dz * dz <= r * r then
				local o = Unit.getByName(unitName)
				local typeName = "?"
				for _, du in ipairs(g.data and g.data.units or {}) do
					if du.name == unitName then typeName = du.type end
				end
				o.getCoalition = function() return u.coalition or STUB.countryCoalition[g.countryId] or 0 end
				o.getDesc = function() return { category = (g.category == Group.Category.GROUND) and 2 or 0 } end
				o.getTypeName = function() return typeName end
				n = n + 1
				if handler(o) == false then break end
			end
		end
	end
	return n
end
function world.searchObjects(category, volume, handler)
	assert(category == Object.Category.SCENERY or category == Object.Category.UNIT or category == Object.Category.STATIC,
		"searchObjects: only scenery, units and statics are stubbed")
	assert(volume.id == world.VolumeType.SPHERE and type(volume.params.radius) == "number"
		and type(volume.params.point.z) == "number", "searchObjects: bad sphere")
	if category == Object.Category.UNIT then return searchUnits(volume, handler) end
	if category == Object.Category.STATIC then
		local c, r, n = volume.params.point, volume.params.radius, 0
		for name, st in pairs(STUB.statics) do
			local dx, dz = st.point.x - c.x, st.point.z - c.z
			if st.alive and dx * dx + dz * dz <= r * r then
				local o = StaticObject.getByName(name)
				o.getCoalition = function() return STUB.countryCoalition[st.countryId] or 0 end
				o.getTypeName = function() return st.data.type end
				n = n + 1
				if handler(o) == false then break end
			end
		end
		return n
	end
	STUB.sceneryCalls = STUB.sceneryCalls + 1
	local c, r, n = volume.params.point, volume.params.radius, 0
	local found = {}
	if STUB.sceneryEverywhere then
		found[1] = { x = c.x, y = c.z }
	end
	for _, s in ipairs(STUB.scenery) do
		local dx, dy = s.x - c.x, s.y - c.z
		if dx * dx + dy * dy <= r * r then found[#found + 1] = s end
	end
	for _, s in ipairs(found) do
		n = n + 1
		local o = { getPoint = function() return { x = s.x, y = 0, z = s.y } end }
		if s.half then -- a building with a model box (half-extent, m)
			o.getDesc = function() return { box = { min = { x = -s.half, y = 0, z = -s.half }, max = { x = s.half, y = 20, z = s.half } } } end
		end
		if handler(o) == false then break end
	end
	return n
end

function trigger.action.setMarkupText(id, text)
	assert(STUB.marks[id] and STUB.marks[id].kind == "text", "setMarkupText on a mark that is not text: " .. tostring(id))
	assert(type(text) == "string")
	STUB.marks[id].text = text
end

-- In-place markup setters and the arrow (rc_draw / rc_frontline, map_drawing_overhaul.md).
STUB.markUpdates = 0
function trigger.action.arrowToAll(coa, id, startPoint, endPoint, color, fill, lineType, readOnly, message)
	assert((coa == -1 or coa == 0 or coa == 1 or coa == 2) and type(startPoint.z) == "number" and type(endPoint.z) == "number")
	assert(type(color) == "table" and #color == 4 and type(fill) == "table" and #fill == 4 and readOnly == true)
	newMark(id, { kind = "arrow", lineType = lineType, color = color, coalition = coa })
end
function trigger.action.setMarkupColor(id, color)
	assert(STUB.marks[id], "setMarkupColor on an unknown mark " .. tostring(id))
	assert(type(color) == "table" and #color == 4)
	STUB.marks[id].color = color
	STUB.markUpdates = STUB.markUpdates + 1
end
function trigger.action.setMarkupColorFill(id, color)
	assert(STUB.marks[id], "setMarkupColorFill on an unknown mark " .. tostring(id))
	assert(type(color) == "table" and #color == 4)
	STUB.marks[id].fill = color
	STUB.markUpdates = STUB.markUpdates + 1
end
function trigger.action.setMarkupPositionStart(id, point)
	assert(STUB.marks[id], "setMarkupPositionStart on an unknown mark " .. tostring(id))
	assert(type(point) == "table" and type(point.z) == "number")
	STUB.markUpdates = STUB.markUpdates + 1
end

function trigger.action.removeMark(id)
	assert(STUB.marks[id], "removing unknown mark " .. tostring(id))
	STUB.marks[id] = nil
end

---------------------------------------------------------------------------
-- Players (rc_stats): net, player units, group menus and group messages.
---------------------------------------------------------------------------

-- Real ids (DCS world.event); only the ones rc_stats reads besides the above.
world.event.S_EVENT_SHOT = 1
world.event.S_EVENT_HIT = 2
world.event.S_EVENT_TAKEOFF = 3
world.event.S_EVENT_LAND = 4
world.event.S_EVENT_EJECTION = 6
world.event.S_EVENT_PILOT_DEAD = 9
world.event.S_EVENT_BIRTH = 15
world.event.S_EVENT_PLAYER_ENTER_UNIT = 20
world.event.S_EVENT_PLAYER_LEAVE_UNIT = 21
world.event.S_EVENT_RUNWAY_TAKEOFF = 54

STUB.netPlayers = {} -- player id -> { name = , ucid = }
STUB.dostrings = {}
net = {
	dostring_in = function(state, code)
		assert(type(state) == "string" and type(code) == "string")
		STUB.dostrings[#STUB.dostrings + 1] = { state = state, code = code }
		return ""
	end,
	get_player_list = function()
		local out = {}
		for id in pairs(STUB.netPlayers) do out[#out + 1] = id end
		table.sort(out)
		return out
	end,
	get_name = function(id) assert(type(id) == "number") return STUB.netPlayers[id] and STUB.netPlayers[id].name end,
	get_player_info = function(id, attribute)
		assert(type(id) == "number")
		local p = STUB.netPlayers[id]
		if attribute then return p and p[attribute] end
		return p
	end,
}

-- A player's aircraft. opts: unit, player, side (1/2), groupId, x, z, heli. Returns
-- the DCS object and its state ({ air, alive, player, point }) for the test to change.
STUB.playerUnits = {}
function STUB.addPlayer(opts)
	local st = { air = false, alive = true, player = opts.player, point = { x = opts.x or 0, y = 0, z = opts.z or 0 } }
	local o = {
		getName = function() return opts.unit end,
		getPlayerName = function() return st.alive and st.player or nil end,
		getCoalition = function() return opts.side end,
		getTypeName = function() return opts.heli and "UH-1H" or "F-16C_50" end,
		getDesc = function() return { category = opts.heli and 1 or 0 } end,
		getGroup = function() return { getID = function() return opts.groupId end, getName = function() return opts.unit end } end,
		inAir = function() return st.air end,
		isExist = function() return st.alive end,
		getLife = function() return st.alive and 10 or 0 end,
		getPoint = function() return st.point end,
	}
	STUB.playerUnits[opts.unit] = { obj = o, state = st }
	return o, st
end
local unitByName = Unit.getByName
function Unit.getByName(name)
	local p = STUB.playerUnits[name]
	if p then return p.state.alive and p.obj or nil end
	return unitByName(name)
end

STUB.groupMenus, STUB.groupText, STUB.menuRemoved = {}, {}, 0
function missionCommands.addSubMenuForGroup(groupId, name, parent)
	assert(type(groupId) == "number" and type(name) == "string")
	STUB.groupMenus[groupId] = STUB.groupMenus[groupId] or {}
	return { groupId, name, parent }
end
function missionCommands.addCommandForGroup(groupId, name, path, fn, arg)
	assert(type(groupId) == "number" and type(name) == "string" and type(path) == "table" and type(fn) == "function")
	table.insert(STUB.groupMenus[groupId], { name = name, path = path, fn = fn, arg = arg })
end
function missionCommands.removeItemForGroup(groupId, path)
	assert(type(groupId) == "number" and type(path) == "table")
	STUB.groupMenus[groupId] = nil
	STUB.menuRemoved = STUB.menuRemoved + 1
end
function trigger.action.outTextForGroup(groupId, text, seconds)
	assert(type(groupId) == "number" and type(text) == "string" and #text > 0 and type(seconds) == "number")
	table.insert(STUB.groupText, { groupId = groupId, text = text })
end

---------------------------------------------------------------------------
-- Map marks, lasers, smoke, coordinates (rc_marks, rc_support, rc_jtac)
---------------------------------------------------------------------------

world.event.S_EVENT_MARK_ADDED = 25
world.event.S_EVENT_MARK_CHANGE = 26
world.event.S_EVENT_MARK_REMOVED = 27
radio = { modulation = { AM = 0, FM = 1 } }

function trigger.action.markToCoalition(id, text, point, coa, readOnly, message)
	assert(type(id) == "number" and type(text) == "string" and isVec3(point) and (coa == 1 or coa == 2))
	assert(readOnly == true, "script marks must be read-only")
	newMark(id, { kind = "pin", text = text, coalition = coa, point = point })
	-- DCS tells every handler about it, as for a player's mark (no initiator).
	STUB.fire({ id = world.event.S_EVENT_MARK_ADDED, idx = id, text = text, pos = point, coalition = coa })
end

STUB.smoke, STUB.illum, STUB.flares = {}, {}, {}
trigger.flareColor = { Green = 0, Red = 1, White = 2, Yellow = 3 }
function trigger.action.signalFlare(point, color, azimuth)
	assert(isVec3(point) and type(color) == "number" and color >= 0 and color <= 3 and type(azimuth) == "number")
	table.insert(STUB.flares, { point = point, color = color })
end
function trigger.action.smoke(point, color)
	assert(isVec3(point) and type(color) == "number" and color >= 0 and color <= 4)
	table.insert(STUB.smoke, { point = point, color = color })
end
function trigger.action.illuminationBomb(point, power)
	assert(isVec3(point) and type(power) == "number" and power >= 1 and power <= 1000000)
	table.insert(STUB.illum, { point = point, power = power })
end

-- Spot: records the live spots; a test reads STUB.spots.
STUB.spots = {}
Spot = {}
local function newSpot(kind, unit, offset, point, code)
	assert(unit and unit.getName, "spot needs a unit")
	assert(type(offset) == "table" and type(offset.y) == "number" and isVec3(point))
	local s = { kind = kind, owner = unit:getName(), point = point, code = code, alive = true }
	function s:setPoint(p) assert(isVec3(p) and self.alive) self.point = p end
	function s:setCode(c) assert(kind == "laser" and type(c) == "number" and self.alive) self.code = c end
	function s:destroy() self.alive = false end
	table.insert(STUB.spots, s)
	return s
end
function Spot.createLaser(unit, offset, point, code)
	assert(type(code) == "number" and code >= 1111 and code <= 1788)
	return newSpot("laser", unit, offset, point, code)
end
function Spot.createInfraRed(unit, offset, point) return newSpot("ir", unit, offset, point) end
function STUB.liveSpots(kind)
	local out = {}
	for _, s in ipairs(STUB.spots) do if s.alive and (not kind or s.kind == kind) then out[#out + 1] = s end end
	return out
end

-- Flat-earth coordinates good enough for formatting tests.
coord = {}
function coord.LOtoLL(p)
	assert(isVec3(p))
	return 43 + p.x / 111000, 41 + p.z / 81000, p.y
end
function coord.LLtoMGRS(lat, lon)
	assert(type(lat) == "number" and type(lon) == "number")
	return { UTMZone = "37T", MGRSDigraph = "GH", Easting = math.floor((lon * 1000) % 100000), Northing = math.floor((lat * 1000) % 100000) }
end

-- A map mark a player placed: fires MARK_CHANGE with its text, as DCS does once
-- the text is typed. `unit` is a STUB.addPlayer object or nil (no initiator).
STUB.nextPlayerMark = 100
function STUB.playerMark(text, x, z, coa, unit)
	STUB.nextPlayerMark = STUB.nextPlayerMark + 1
	local idx = STUB.nextPlayerMark
	STUB.marks[idx] = { kind = "player", text = text }
	STUB.fire({ id = world.event.S_EVENT_MARK_CHANGE, idx = idx, text = text, pos = { x = x, y = 0, z = z },
		coalition = coa, initiator = unit, groupID = unit and unit:getGroup():getID() or nil })
	return idx
end
