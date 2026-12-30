-- sim_world.lua: a simulated DCS for the RetroCampaign runtime (simulate.py; docs/SIMULATOR.md).
--
-- Taken from Live Theater's preview simulation (web/sim.js: groups that drive their routes,
-- detection, direct and artillery fire, flights that go out, stay on station and come home)
-- and from battle_sim.lua, whose ground fight was matched to two of the owner's real server
-- logs. There the simulation also made the decisions. Here it makes none: the runtime is the
-- commander, exactly as in the mission. It spawns, routes, reinforces, captures and scales;
-- this file moves what it ordered, lets it fight, and tells it as DCS would, with events.
--
-- Not simulated: terrain, DCS's own road finding and traffic jams, real missile and gun
-- physics, MOOSE itself (its missions are flown by the plain flight model below).

local P = SIM.params
local G, S, T, FF, A, D = RC.ground, RC.state, RC.theater, RC.frontfocus, RC.air, RC.dcs
local EV = world.event
local ENEMY = { blue = "red", red = "blue" }
local ID = { red = 1, blue = 2 }
local W = { kills = {}, samples = {}, events = {}, move = {}, seen = {}, tracks = {}, lines = {}, flights = {}, flown = 0, shotDown = 0 }
SIM.world = W

local seed = P.seed * 7919 + 13
local function rnd() -- (own dice: the runtime's math.random is left alone)
	seed = (seed * 16807) % 2147483647
	return seed / 2147483647
end
local function dist(ax, ay, bx, by) return math.sqrt((ax - bx) ^ 2 + (ay - by) ^ 2) end
local function event(kind, text, p, side)
	W.events[#W.events + 1] = { t = STUB.time, kind = kind, text = text, x = p and p.x, y = p and p.y, side = side }
end
local function isGround(g) return g and g.alive and g.category == Group.Category.GROUND end

---------------------------------------------------------------------------
-- What a vehicle can do (battle_sim.lua's table; gun ranges from the campaign data)
---------------------------------------------------------------------------
local CLASS, RANGE = {}, {}
for _, info in pairs(S.data.unitTypes.ground) do
	CLASS[info.dcsType], RANGE[info.dcsType] = info.unitClass, info.threatRange or 0
end
-- { gun against armour, against light vehicles, against infantry, own armour }
local BYCLASS = {
	TANK = { 1.0, 1.4, 0.8, 1.0 }, IFV = { 0.35, 0.8, 0.8, 0.3 }, APC = { 0.02, 0.35, 0.5, 0.2 },
	ATGM = { 1.1, 0.9, 0.2, 0.15 }, RECON = { 0.03, 0.35, 0.5, 0.15 }, INFANTRY = { 0.06, 0.12, 0.3, 0.1 },
	SHORAD = { 0.02, 0.4, 0.5, 0.2 }, AAA = { 0.03, 0.5, 0.6, 0.15 }, ARTILLERY = { 0, 0, 0, 0.25 },
	LOGISTICS = { 0, 0, 0, 0.1 }, MANPADS = { 0, 0, 0.1, 0.1 },
}
local TANKS = {
	["T-34-85"] = { 0.45, 0.5 }, ["T-55"] = { 0.65, 0.8 }, PT_76 = { 0.35, 0.2 }, ["M-60"] = { 1.0, 1.1 }, Chieftain_mk3 = { 1.2, 1.6 },
	Leopard1A3 = { 1.05, 0.7 }, ["T-72B"] = { 1.2, 1.5 }, ["T-80UD"] = { 1.35, 1.8 }, ["T-90"] = { 1.35, 1.9 }, ["M-1 Abrams"] = { 1.5, 2.5 },
	["Leopard-2"] = { 1.5, 2.5 }, Challenger2 = { 1.4, 2.6 }, Merkava_Mk4 = { 1.4, 2.5 }, Leclerc = { 1.5, 2.3 },
}
local profiles = setmetatable({}, { __index = function(t, typeName)
	local c = CLASS[typeName]
	local base = BYCLASS[c or "LOGISTICS"] or BYCLASS.LOGISTICS
	local tank = c == "TANK" and TANKS[typeName]
	local range = BYCLASS[c or ""] and math.min(RANGE[typeName] or 0, 4000) or 0
	if c == "ARTILLERY" or c == "LOGISTICS" then range = 0 end
	if c == "SHORAD" or c == "AAA" then range = math.min(range, 1500) end
	local v = { class = c or "OTHER", range = range, armour = tank and tank[2] or base[4], tank = tank and tank[1] or base[1],
		light = base[2], inf = base[3] }
	rawset(t, typeName, v)
	return v
end })

-- Ground that hides: whether two 300 m cells see each other is fixed for the run.
local CELL = 300
local function visible(ax, ay, bx, by, d)
	local a, b, c, e = math.floor(ax / CELL), math.floor(ay / CELL), math.floor(bx / CELL), math.floor(by / CELL)
	if a > c or (a == c and b > e) then a, b, c, e = c, e, a, b end
	local h = (a * 73856093 + b * 19349663 + c * 83492791 + e * 50331653 + P.seed * 911) % 1000003
	h = (h * 48271 + 12345) % 1000003
	return h / 1000003 < math.exp(-d / P.los)
end

---------------------------------------------------------------------------
-- Driving: the leader follows the route the runtime set, the others keep their places
---------------------------------------------------------------------------
local function asleep(name) return STUB.aiOff and STUB.aiOff[name] or false end

local function drive(dt)
	for name, g in pairs(STUB.groups) do
		local route = isGround(g) and (STUB.routes[name] or g.data.route and g.data.route.points) or nil
		if route and (#route > 1 or STUB.routes[name]) then
			local m = W.move[name]
			if not m or m.route ~= route then
				-- (a fresh order: some seconds until DCS has the way)
				m = { route = route, at = #route > 1 and 2 or 1, wait = P.orderDelay * (0.5 + rnd()) }
				W.move[name] = m
			end
			m.moving = false
			local u = m.at <= #route and SIM.lead(name)
			if u and asleep(name) then
				if dist(u.point.x, u.point.z, route[#route].x, route[#route].y) > 300 then
					SIM.issue("asleep", name, name .. " has a route but its AI is off: it will not move", u.point)
				end
			elseif u and m.wait > 0 then
				m.wait = m.wait - dt
			elseif u then
				local wp = route[m.at]
				local speed = (wp.speed and wp.speed > 0 and wp.speed or 8) * P.speed
				local dx, dy = wp.x - u.point.x, wp.y - u.point.z
				local d = math.sqrt(dx * dx + dy * dy)
				local step = speed * dt
				if d <= step then
					m.at, step = m.at + 1, d
				end
				if d > 1 then
					local mx, my = dx / d * step, dy / d * step
					for _, un in ipairs(STUB.unitsOf(name)) do
						local v = STUB.units[un]
						if v and v.alive then
							v.point = { x = v.point.x + mx, y = 0, z = v.point.z + my }
						end
					end
					m.moving = true
				end
			end
		end
	end
end

---------------------------------------------------------------------------
-- Hits and deaths, told to the runtime as DCS tells it
---------------------------------------------------------------------------
local function objectOf(name) return Unit.getByName(name) or StaticObject.getByName(name) end

local function frontKeyOf(record)
	if not (record and record.cp and record.enemy) then return nil end
	return record.side == "blue" and (record.cp .. "|" .. record.enemy) or (tostring(record.enemy) .. "|" .. record.cp)
end

local function hit(victim, shooterObject)
	local vo = objectOf(victim)
	if vo and shooterObject then
		STUB.fire({ id = EV.S_EVENT_HIT, initiator = shooterObject, target = vo, time = STUB.time })
	end
end

-- how: "ground", "arty", "air", "player", "sam"
local function kill(victim, shooterObject, how, from)
	local u = STUB.units[victim]
	local st = not u and STUB.statics[victim]
	local o = u or st
	if not o or not o.alive then return false end
	local gname = u and u.group
	local g = gname and STUB.groups[gname]
	local record = gname and G.groups[gname]
	local entry = S.byName and S.byName[victim]
	local side = g and SIM.sideOf(gname, g) or entry and entry.objective and entry.objective.owner
	local air = g and (g.category == Group.Category.AIRPLANE or g.category == Group.Category.HELICOPTER)
	W.kills[#W.kills + 1] = { t = STUB.time, side = side, how = how, front = frontKeyOf(record), x = o.point.x, y = o.point.z,
		fx = from and from.x, fy = from and from.y, class = air and "AIRCRAFT" or u and profiles[u.type].class or "BUILDING",
		kind = record and record.kind or air and "air" or "site" }
	local vo = objectOf(victim)
	if shooterObject then
		STUB.fire({ id = EV.S_EVENT_KILL, initiator = shooterObject, target = vo, time = STUB.time })
	end
	o.alive = false
	STUB.fire({ id = EV.S_EVENT_DEAD, initiator = vo, time = STUB.time })
	if g and STUB.groups[gname] == g and SIM.alive(gname) == 0 then g.alive = false end
	return true
end

---------------------------------------------------------------------------
-- The ground fight (battle_sim.lua's model; here every ground unit of both sides is in it,
-- the bases' garrisons, site guards and convoys too)
---------------------------------------------------------------------------
local function living()
	local list = { blue = {}, red = {} }
	for name, g in pairs(STUB.groups) do
		if isGround(g) then
			local side = SIM.sideOf(name, g)
			local l = side and list[side]
			if l then
				local off = asleep(name)
				for _, un in ipairs(STUB.unitsOf(name)) do
					local u = STUB.units[un]
					if u.alive then
						l[#l + 1] = { un = un, u = u, g = name, x = u.point.x, y = u.point.z, p = profiles[u.type], off = off }
					end
				end
			end
		end
	end
	return list
end

local GRID = 4000
local function gridOf(l)
	local grid = {}
	for _, e in ipairs(l) do
		local k = math.floor(e.x / GRID) * 100003 + math.floor(e.y / GRID)
		local c = grid[k] or {}
		grid[k] = c
		c[#c + 1] = e
	end
	return grid
end

W.engaged = {}
local function fight(dt)
	local list = living()
	W.living = list
	local grid = { blue = gridOf(list.blue), red = gridOf(list.red) }
	local contact, deaths, hits = 0, {}, {}
	W.engaged = {}
	for side, l in pairs(list) do
		local other = grid[ENEMY[side]]
		for _, e in ipairs(l) do
			local best, bestD = nil, e.p.range
			if bestD > 0 then
				local cx, cy = math.floor(e.x / GRID), math.floor(e.y / GRID)
				for i = cx - 1, cx + 1 do for j = cy - 1, cy + 1 do
					for _, o in ipairs(other[i * 100003 + j] or {}) do
						local d = dist(o.x, o.y, e.x, e.y)
						if d < bestD and visible(e.x, e.y, o.x, o.y, d) then best, bestD = o, d end
					end
				end end
			end
			if best and e.off then
				-- (rc_rest wakes at 10 km, its ground picture is at most 30 s old)
				if bestD < 3000 then
					SIM.issue("asleep", e.g, string.format("%s has its AI off with an enemy %.1f km away", e.g, bestD / 1000), e.u.point)
				end
			elseif best then
				contact = contact + 1
				W.engaged[e.g] = true
				local since = W.seen[e.un]
				if not since then
					since = STUB.time + P.acquire * (0.3 - math.log(math.max(1e-6, rnd())))
					W.seen[e.un] = since
				end
				if STUB.time >= since then
					local gun = (best.p.class == "TANK") and e.p.tank or (best.p.class == "INFANTRY") and e.p.inf or e.p.light
					local m = W.move[e.g]
					local rate = P.kill * gun * math.exp(-(bestD / P.hitRange) ^ 1.5) / (0.3 + best.p.armour) * ((m and m.moving) and 0.5 or 1)
					if rnd() < 1 - math.exp(-rate * dt / 60) then
						deaths[#deaths + 1] = { best, e }
					elseif rnd() < rate * dt / 30 then
						hits[#hits + 1] = { best, e }
					end
				end
			else
				W.seen[e.un] = nil
			end
		end
	end
	for _, h in ipairs(hits) do
		if h[1].u.alive then hit(h[1].un, Unit.getByName(h[2].un)) end
	end
	for _, d in ipairs(deaths) do
		if d[1].u.alive then kill(d[1].un, Unit.getByName(d[2].un), "ground", d[2]) end
	end
	W.contact = contact
	W.contactMax = math.max(W.contactMax or 0, contact)
end

-- Fire missions the runtime ordered (FireAtPoint): the shells land 40 s later, evenly in the
-- circle it asked for (Live Theater's "indirect" fire, but only where the runtime aims).
W.shells, W.pushAt = {}, 0
local function artillery()
	for i = W.pushAt + 1, #(STUB.pushes or {}) do
		local push = STUB.pushes[i]
		local p = push.task.params
		W.shells[#W.shells + 1] = { at = STUB.time + 40, g = push.group, x = p.point.x, y = p.point.y,
			r = math.max(p.radius or 0, 60), n = p.expendQty }
		W.pushAt = i
	end
	local keep = {}
	for _, s in ipairs(W.shells) do
		if STUB.time < s.at then
			keep[#keep + 1] = s
		else
			local _, un = SIM.lead(s.g)
			local side = un and SIM.sideOf(s.g)
			local shooter = un and Unit.getByName(un)
			local g = STUB.groups[s.g]
			if side and isGround(g) and W.living then
				W.salvos = (W.salvos or 0) + 1
				local lead = STUB.units[un].point
				for _, e in ipairs(W.living[ENEMY[side]]) do
					if e.u.alive and dist(e.x, e.y, s.x, s.y) <= s.r then
						local soft = e.p.class == "TANK" and 0.25 or 1
						if rnd() < 1 - math.exp(-s.n * (12 / s.r) ^ 2 * soft) then
							kill(e.un, shooter, "arty", { x = lead.x, y = lead.z })
						else
							hit(e.un, shooter)
						end
					end
				end
			end
		end
	end
	W.shells = keep
end

---------------------------------------------------------------------------
-- Enemy ground targets for aircraft: living vehicles and buildings near a point
---------------------------------------------------------------------------
local function targetsNear(side, p, radius, vehiclesOnly)
	local out = {}
	for _, e in ipairs(W.living and W.living[ENEMY[side]] or {}) do
		if e.u.alive and dist(e.x, e.y, p.x, p.y) <= radius then out[#out + 1] = e.un end
	end
	if not vehiclesOnly then
		for _, o in ipairs(S.objectiveList) do
			if o.owner == ENEMY[side] and o.pos and dist(o.pos.x, o.pos.y, p.x, p.y) <= radius then
				for _, group in ipairs(o.groups) do
					for _, unit in ipairs(group.units) do
						local st = unit.alive and unit.kind == "static" and unit.name and STUB.statics[unit.name]
						if st and st.alive then out[#out + 1] = unit.name end
					end
				end
			end
		end
	end
	table.sort(out)
	return out
end

local sams = { at = -1e9, blue = {}, red = {} }
local function readSams()
	if STUB.time - sams.at < 60 then return end
	sams = { at = STUB.time, blue = {}, red = {} }
	for _, o in ipairs(S.objectiveList) do
		if o.kind == "sam" and sams[o.owner] and o.pos and S.unitCounts(o) > 0 then
			local live = nil
			for _, group in ipairs(o.groups) do
				if group.spawned and STUB.groups[group.name] and STUB.groups[group.name].alive then live = group.name end
			end
			local range = S.threatRange(o)
			if live and range > 0 then sams[o.owner][#sams[o.owner] + 1] = { x = o.pos.x, y = o.pos.y, r = range * 0.7, g = live } end
		end
	end
end

---------------------------------------------------------------------------
-- AI flights: what the runtime hands MOOSE is flown here (taxi, out, on station or attack,
-- home, land), after Live Theater's airLogic
---------------------------------------------------------------------------
local FIGHTER = { CAP = true, INTERCEPT = true, ESCORT = true }
local STAY = { CAP = 2700, AWACS = 7200, TANKER = 7200, RECOVERYTANKER = 7200, ORBIT = 2700, ESCORT = 1200, CASENHANCED = 1500, INTERCEPT = 900 }
local HEAVY = { AWACS = true, TANKER = true, RECOVERYTANKER = true }

local function place(F)
	for i, un in ipairs(STUB.unitsOf(F.name)) do
		local u = STUB.units[un]
		if u and u.alive then
			u.point = { x = F.x + i * 60, y = F.air and F.alt or 0, z = F.y + i * 60 }
			u.air = F.air
			u.vel = { x = F.vx or 0, y = 0, z = F.vy or 0 }
		end
	end
end

local function targetOf(mission, entry)
	local package = entry and entry.package
	local p = entry and (entry.arrivePos or (entry.airlift and entry.airlift.pos)) or package and package.target and package.target.pos
	return p and { x = p.x, y = p.y } or nil
end

local function newFlight(name, mission, entry, sq, og)
	local cp = S.cps[sq.cp]
	local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
	local lead = SIM.lead(name)
	local F = { name = name, m = mission, entry = entry, side = sq.side, kind = mission.kind, og = og, home = cp,
		x = lead and lead.point.x or cp.pos.x, y = lead and lead.point.z or cp.pos.y, air = false, state = "taxi",
		speed = info.helicopter and 60 or HEAVY[mission.kind] and 180 or mission.kind == "LAND" and 130 or 220,
		alt = info.helicopter and 150 or 5000, type = sq.dcsType, shotAt = 0, id = #W.flights }
	F.target = targetOf(mission, entry) or { x = cp.pos.x, y = cp.pos.y }
	F.readyAt = STUB.time + ((cp.type == "fob" or info.helicopter) and 60 or 300)
	W.flights[name] = F
	W.flown = W.flown + 1
	if og then
		function og:GetVec2() return { x = F.x, y = F.y } end
	end
	return F
end

-- MOOSE has a parking spot and a free aircraft: the flight appears at its base.
local function spawnFlights(mission)
	local sq = S.squadrons[mission.rcSquadron]
	if not sq then return end
	local cp = S.cps[sq.cp]
	local groups, per = mission.assets or 1, mission.squadron and mission.squadron.grouping or 1
	local all = {}
	for i = 1, groups do
		local asset = { spawngroupname = mission.squadron.name .. "_AID-" .. (W.flown + 1), spawned = false }
		if mission.wing.OnBeforeMissionRequest then
			mission.wing:OnBeforeMissionRequest("x", "MissionRequest", "y", mission, { asset })
		end
		local name = asset.spawngroupname
		if STUB.groups[name] then name = name .. "-" .. W.flown end
		local units = {}
		for k = 1, per do
			local un = string.format("%s-%02d", name, k)
			units[k] = { name = un, type = sq.dcsType }
			STUB.units[un] = { group = name, alive = true, air = false, point = { x = cp.pos.x, y = 0, z = cp.pos.y }, type = sq.dcsType }
		end
		local heli = (S.data.unitTypes.aircraft[sq.aircraft] or {}).helicopter
		STUB.groups[name] = { category = heli and Group.Category.HELICOPTER or Group.Category.AIRPLANE, countryId = 0, simSide = sq.side,
			data = { name = name, units = units }, alive = true, bornAt = STUB.time }
		local og = MSTUB.flightGroup(mission, name, { x = cp.pos.x, y = cp.pos.y })
		og.cohort = { name = mission.squadron.name }
		all[#all + 1] = og
		newFlight(name, mission, mission.rcEntry, sq, og)
		if mission.wing.OnAfterOpsOnMission then
			mission.wing:OnAfterOpsOnMission("x", "OpsOnMission", "y", og, mission)
		end
	end
	mission.opsGroups = all
end

local waiting, missionAt = {}, 0
local function requests()
	for i = missionAt + 1, #MSTUB.missions do
		waiting[#waiting + 1] = MSTUB.missions[i]
		missionAt = i
	end
	local keep = {}
	for _, m in ipairs(waiting) do
		if m.wing and not m.simAt then
			m.simAt = STUB.time + (m.startDelay or 0) + 20 + rnd() * 60
			m.stubStatus = "queued"
		end
		if m.over or m.simFlown or STUB.time - m.at > 10800 then
			-- (cancelled before it left, or flown from the ramp)
		elseif m.simAt and STUB.time >= m.simAt then
			m.stubStatus, m.simFlown = nil, true
			spawnFlights(m)
		else
			keep[#keep + 1] = m
		end
	end
	waiting = keep
	-- Ramp starts: the runtime spawned them cold and starts them itself.
	for name, fg in pairs(MSTUB.flightGroups) do
		local m = fg.started and fg.missions[1]
		if m and not W.flights[name] and not fg.simDone and STUB.groups[name] then
			fg.simDone, m.simFlown = true, true
			local r = A.ramp[name]
			local sq = r and r.sq or S.squadrons[m.rcSquadron]
			if sq then
				STUB.groups[name].simSide = sq.side
				newFlight(name, m, r and r.entry or m.rcEntry, sq, nil)
			end
		end
	end
end

local function unitEvent(F, id)
	for _, un in ipairs(STUB.unitsOf(F.name)) do
		if STUB.units[un] and STUB.units[un].alive then
			STUB.fire({ id = id, initiator = Unit.getByName(un), time = STUB.time })
		end
	end
end

-- The mission is over when its last flight has turned for home or is gone.
local function done(F)
	F.done = true
	local m = F.m
	for _, other in pairs(W.flights) do
		if other.m == m and not other.done then return end
	end
	m.over = true
end

local function removeFlight(F, landed)
	W.flights[F.name] = nil
	done(F)
	if STUB.groups[F.name] then -- (landed: MOOSE takes it back into its airwing)
		for _, un in ipairs(STUB.unitsOf(F.name)) do STUB.units[un] = nil end
		STUB.groups[F.name] = nil
	end
	if landed then W.landed = (W.landed or 0) + 1 end
end

local function attack(F)
	local vehicles = F.kind == "BAI" or F.kind == "CASENHANCED" or F.kind == "CAS"
	local list = targetsNear(F.side, F.target, vehicles and 6000 or 2500, vehicles)
	local _, un = SIM.lead(F.name)
	local shooter = un and Unit.getByName(un)
	local n = 0
	for _ = 1, SIM.alive(F.name) do
		if #list > 0 and rnd() < 0.5 then
			local victim = table.remove(list, 1 + math.floor(rnd() * #list) % #list)
			if kill(victim, shooter, "air", { x = F.x, y = F.y }) then n = n + 1 end
		end
	end
	return n
end

W.players = { blue = {}, red = {} }
local function flyTo(F, x, y, dt)
	local d = dist(F.x, F.y, x, y)
	local step = F.speed * dt
	if d <= step then
		F.x, F.y = x, y
		return true
	end
	F.vx, F.vy = (x - F.x) / d * F.speed, (y - F.y) / d * F.speed
	F.x, F.y = F.x + F.vx * dt, F.y + F.vy * dt
	return false
end

local function fly(dt)
	readSams()
	local names = {}
	for name in pairs(W.flights) do names[#names + 1] = name end
	table.sort(names)
	for _, name in ipairs(names) do
		local F = W.flights[name]
		local n = SIM.alive(name)
		if n == 0 or not STUB.groups[name] then
			removeFlight(F)
		elseif F.state == "taxi" then
			if F.m.over then
				removeFlight(F, true)
			elseif STUB.time >= F.readyAt then
				F.air, F.state = true, "out"
				place(F)
				unitEvent(F, EV.S_EVENT_TAKEOFF)
			end
		else
			if F.m.over and F.state ~= "home" and not F.done then F.state = "home" end
			local chase = F.og and F.og.state == "Engaging" and F.og.engaged and F.og.engaged.name
			local prey = chase and SIM.lead(chase)
			if F.state == "home" then
				if not F.done then done(F) end
				if F.home.owner ~= F.side then
					F.home = nil
					local bd = math.huge
					for _, cp in ipairs(T.cpsOf(F.side)) do
						local d = dist(cp.pos.x, cp.pos.y, F.x, F.y)
						if cp.type == "airbase" and d < bd then F.home, bd = cp, d end
					end
				end
				if not F.home then
					removeFlight(F)
				elseif flyTo(F, F.home.pos.x, F.home.pos.y, dt) then
					F.air = false
					place(F)
					unitEvent(F, EV.S_EVENT_LAND)
					removeFlight(F, true)
				end
			elseif prey then
				flyTo(F, prey.point.x, prey.point.z, dt)
			elseif F.state == "out" then
				if flyTo(F, F.target.x, F.target.y, dt) then
					F.state = "station"
					F.leaveAt = STUB.time + (F.kind == "LAND" and 200 or STAY[F.kind] and math.min(F.m.duration or 1e9, STAY[F.kind]) or 60)
					if F.kind == "LAND" then
						F.air = false
						place(F)
						unitEvent(F, EV.S_EVENT_LAND)
					end
				end
			elseif F.state == "station" then
				if F.kind ~= "LAND" then
					local a = (STUB.time / 90 + F.readyAt) % (2 * math.pi)
					flyTo(F, F.target.x + math.cos(a) * 6000, F.target.y + math.sin(a) * 6000, dt)
				end
				if F.kind == "CASENHANCED" and STUB.time >= F.shotAt then
					F.shotAt = STUB.time + 180
					attack(F)
				end
				if STUB.time >= F.leaveAt then
					if not STAY[F.kind] and F.kind ~= "LAND" then attack(F) end
					F.air, F.state = true, "home"
				end
			end
			if W.flights[name] and STUB.groups[name] then place(F) end
		end
	end
	-- Every 30 s: air defences and fighters against what is in reach.
	if STUB.time < (W.airFightAt or 0) then return end
	W.airFightAt = STUB.time + 30
	-- Players are hit less often than the AI (P.playerRisk), and are back 10 minutes later.
	for _, side in ipairs({ "blue", "red" }) do
		for _, q in ipairs(P.focus == "mixed" and W.players[side] or {}) do
			local down = false
			for _, s in ipairs(q.st.air and sams[ENEMY[side]] or {}) do
				down = down or STUB.emission[s.g] ~= false and dist(s.x, s.y, q.x, q.y) < s.r and rnd() < P.samKill * P.playerRisk
			end
			for _, name in ipairs(q.st.air and names or {}) do
				local F = W.flights[name]
				down = down or F and F.air and F.side ~= side and FIGHTER[F.kind] and dist(F.x, F.y, q.x, q.y) < 25000 and rnd() < P.airKill * P.playerRisk
			end
			if down and q.home then
				W.playerDown[side] = W.playerDown[side] + 1
				event("player", q.name .. " is shot down", nil, side)
				q.x, q.y, q.state, q.at, q.st.air, q.vx, q.vy = q.home.pos.x, q.home.pos.y, "ground", STUB.time + 600, false, 0, 0
				q.st.point = { x = q.x, y = 0, z = q.y }
			end
		end
	end
	for _, name in ipairs(names) do
		local F = W.flights[name]
		local g = F and F.air and STUB.groups[name]
		if g then
			local shooter, from
			for _, s in ipairs(sams[ENEMY[F.side]]) do
				if not shooter and STUB.emission[s.g] ~= false and dist(s.x, s.y, F.x, F.y) < s.r and rnd() < P.samKill then
					local _, un = SIM.lead(s.g)
					shooter, from = un and Unit.getByName(un), s
				end
			end
			local _, victim = SIM.lead(name)
			if shooter and victim then
				W.shotDown = W.shotDown + 1
				kill(victim, shooter, "sam", from)
			elseif FIGHTER[F.kind] then
				local prey, bd = nil, 25000
				for _, o in pairs(W.flights) do
					if o.side ~= F.side and o.air then
						local d = dist(o.x, o.y, F.x, F.y)
						if d < bd or (d == bd and prey and o.name < prey.name) then prey, bd = o, d end
					end
				end
				if prey and rnd() < P.airKill then
					local _, pu = SIM.lead(prey.name)
					local _, me = SIM.lead(name)
					if pu and me then
						W.shotDown = W.shotDown + 1
						kill(pu, Unit.getByName(me), "air", { x = F.x, y = F.y })
					end
				end
			end
		end
	end
end

-- Helicopters the runtime adds itself (rescue flights): along their route.
local function flyHelis(dt)
	for name, un in pairs(MSTUB.helis) do
		local u, route = STUB.units[un], STUB.routes[name]
		if u and u.alive and route then
			local m = W.move[name]
			if not m or m.route ~= route then m = { route = route, at = 2 } W.move[name] = m end
			local wp = route[m.at]
			if wp then
				local d = dist(u.point.x, u.point.z, wp.x, wp.y)
				local step = 55 * dt
				if d <= step then m.at, step = m.at + 1, d end
				if d > 1 then
					u.point = { x = u.point.x + (wp.x - u.point.x) / d * step, y = 100, z = u.point.z + (wp.y - u.point.z) / d * step }
				end
				if m.at > #route then u.air = false end
			end
		end
	end
end

---------------------------------------------------------------------------
-- Simulated players: they join and leave on the schedule, take off, fight over a front,
-- (or do another job, see JOBS), come home, rearm and go again.
---------------------------------------------------------------------------
W.playerSerial = 0
local function wantedPlayers(side)
	local n = 0
	for _, row in ipairs(P.players) do
		if STUB.time >= row[1] * 60 then n = row[side == "blue" and 2 or 3] or 0 end
	end
	return n
end

local function playerFronts()
	local out = {}
	for _, f in ipairs(FF.eachFront()) do out[#out + 1] = f end
	table.sort(out, function(a, b)
		local am, bm = FF.isMain(a.cp, a.enemy) and 1 or 0, FF.isMain(b.cp, b.enemy) and 1 or 0
		if am ~= bm then return am > bm end
		return FF.pairKey(a.cp, a.enemy) < FF.pairKey(b.cp, b.enemy)
	end)
	return out
end

local function joinPlayer(side)
	W.playerSerial = W.playerSerial + 1
	local id = W.playerSerial
	local typeName = "F-16C_50"
	for _, sq in ipairs(S.squadronList) do
		local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
		if sq.side == side and info.flyable and not info.helicopter then typeName = sq.dcsType break end
	end
	local name = string.format("Sim pilot %d", id)
	local q = { side = side, name = name, id = id, index = #W.players[side] + 1, state = "ground", at = STUB.time + 120, kills = 0, x = 0, y = 0 }
	STUB.netPlayers[id] = { name = name, ucid = "sim" .. id, side = ID[side] }
	local o, st = STUB.addPlayer({ unit = name .. " jet", player = name, side = ID[side], groupId = 90000 + id })
	q.o, q.st = o, st
	o.getTypeName = function() return typeName end
	o.getDesc = function() return { category = 0, attributes = { Fighters = true, Planes = true } } end
	o.getVelocity = function() return { x = q.vx or 0, y = 0, z = q.vy or 0 } end
	local group = { getID = function() return 90000 + id end, getName = function() return name .. " jet" end,
		isExist = function() return st.alive end, getUnits = function() return { o } end, getCategory = function() return 0 end,
		getCoalition = function() return ID[side] end }
	o.getGroup = function() return group end
	q.entry = { unit = o }
	table.insert(STUB.players[ID[side]], q.entry)
	table.insert(W.players[side], q)
	event("player", name .. " joins " .. side, nil, side)
	return q
end

-- What a pilot does on the next sortie. Real pilots do not all sit over the front (owner,
-- 2026-12-30: "players would also be doing strikes, clearing sams, and bombing armor groups
-- away from the front"): each takes the next job of this list, so a full server does all of
-- them at once and a lone pilot does one after the other. --focus fronts: the front only.
local JOBS = { "front", "sam", "strike", "armor", "front", "strike", "cap", "sam", "armor", "strike" }
local JOB_KINDS = { sam = { sam = true, ewr = true }, armor = { vehicleGroup = true, motorpool = true } }
local NOT_STRIKE = { sam = true, ewr = true, vehicleGroup = true, motorpool = true, ship = true }
W.jobs = {} -- side|job -> sorties
W.playerDown = { blue = 0, red = 0 }

-- A living enemy objective for the job: one of the four nearest the front that no other
-- pilot is at, and for armour one away from the front.
local function jobTarget(q, job, line)
	local list, taken = {}, {}
	for _, o in ipairs(W.players[q.side]) do
		if o ~= q and o.objective then taken[o.objective] = true end
	end
	for _, o in ipairs(S.objectiveList) do
		local fits = JOB_KINDS[job] and JOB_KINDS[job][o.kind] or job == "strike" and not NOT_STRIKE[o.kind]
		if fits and o.owner == ENEMY[q.side] and o.pos and not taken[o] and S.unitCounts(o) > 0 then
			local d = dist(o.pos.x, o.pos.y, line.x, line.y)
			if d < 150000 and (job ~= "armor" or d > 9000) then list[#list + 1] = { o = o, d = d } end
		end
	end
	table.sort(list, function(a, b) if a.d ~= b.d then return a.d < b.d end return tostring(a.o.id) < tostring(b.o.id) end)
	local n = math.min(4, #list)
	return n > 0 and list[1 + math.floor(rnd() * n) % n].o or nil
end

local function pickSortie(q)
	local fronts = playerFronts()
	local f = P.focus == "fronts" and fronts[math.floor((q.index - 1) / 4) % math.max(1, #fronts) + 1] -- (four to a front, the main front first)
		or fronts[(q.index - 1) % math.max(1, #fronts) + 1]
	q.objective, q.job = nil, "front"
	if not f then return end
	q.front = f
	local line = G.lineOf(f.cp, f.enemy)
	if P.focus == "mixed" then
		q.sortie = (q.sortie or 0) + 1
		q.job = JOBS[(q.index + q.sortie - 2) % #JOBS + 1]
		if q.job ~= "front" and q.job ~= "cap" then
			q.objective = jobTarget(q, q.job, line)
			if not q.objective then q.job = "front" end
		end
	end
	local bd = math.huge
	for _, cp in ipairs(T.cpsOf(q.side)) do
		local d = dist(cp.pos.x, cp.pos.y, line.x, line.y)
		if cp.type == "airbase" and d > 15000 and d < bd then q.home, bd = cp, d end
	end
	q.home = q.home or T.cpsOf(q.side)[1]
end

-- Where the job is: the target, the front line, or for fighters a point behind their own line.
local function jobPlace(q)
	if q.objective then return q.objective.pos end
	return q.front and G.lineOf(q.front.cp, q.front.enemy)
end

-- One kill of the job, if there is something to kill.
local function jobKill(q, place)
	if q.job == "cap" then
		local prey, bd = nil, 60000
		for _, o in pairs(W.flights) do
			local d = o.side ~= q.side and o.air and dist(o.x, o.y, q.x, q.y) or math.huge
			if d < bd or (d == bd and prey and o.name < prey.name) then prey, bd = o, d end
		end
		local un = prey and select(2, SIM.lead(prey.name))
		if un then W.shotDown = W.shotDown + 1 end
		return un and kill(un, q.o, "player", { x = q.x, y = q.y })
	end
	local victims = targetsNear(q.side, place, q.job == "front" and 9000 or 2500, q.job == "front" or q.job == "armor")
	return #victims > 0 and kill(victims[1 + math.floor(rnd() * #victims) % #victims], q.o, "player", { x = q.x, y = q.y })
end

local function movePlayer(q, x, y, dt)
	local d = dist(q.x, q.y, x, y)
	local v = 210
	if d <= v * dt then q.x, q.y = x, y return true end
	q.vx, q.vy = (x - q.x) / d * v, (y - q.y) / d * v
	q.x, q.y = q.x + q.vx * dt, q.y + q.vy * dt
	return false
end

local function players(dt)
	for _, side in ipairs({ "blue", "red" }) do
		local list = W.players[side]
		local want = wantedPlayers(side)
		while #list < want do
			local q = joinPlayer(side)
			pickSortie(q)
			if q.home then q.x, q.y = q.home.pos.x, q.home.pos.y end
			q.st.point = { x = q.x, y = 0, z = q.y }
			STUB.fire({ id = EV.S_EVENT_BIRTH, initiator = q.o, time = STUB.time })
		end
		while #list > want do
			local q = table.remove(list)
			STUB.fire({ id = EV.S_EVENT_PLAYER_LEAVE_UNIT, initiator = q.o, time = STUB.time })
			q.st.alive = false
			STUB.netPlayers[q.id] = nil
			local seats = STUB.players[ID[side]]
			for i, e in ipairs(seats) do if e == q.entry then table.remove(seats, i) break end end
			event("player", q.name .. " leaves", nil, side)
		end
		for _, q in ipairs(list) do
			if q.state == "ground" and STUB.time >= q.at then
				pickSortie(q)
				if q.front and q.home then
					q.state, q.st.air = "out", true
					W.jobs[side .. " " .. q.job] = (W.jobs[side .. " " .. q.job] or 0) + 1
					STUB.fire({ id = EV.S_EVENT_TAKEOFF, initiator = q.o, place = Airbase.getByName(q.home.airbaseName or ""), time = STUB.time })
				end
			elseif q.state == "out" or q.state == "station" then
				local f = q.front
				if not q.objective and f.cp.owner == f.enemy.owner then pickSortie(q) end
				local line = jobPlace(q)
				if not line then
					q.state = "home"
				elseif q.state == "out" then
					if movePlayer(q, line.x, line.y, dt) then
						q.state, q.until_, q.nextKill = "station", STUB.time + (q.objective and 900 or 1500), STUB.time + P.playerKill * (0.3 + rnd())
					end
				else
					local a = (STUB.time / 60 + q.id) % (2 * math.pi)
					movePlayer(q, line.x + math.cos(a) * 8000, line.y + math.sin(a) * 8000, dt)
					if STUB.time >= q.nextKill then
						q.nextKill = STUB.time + P.playerKill * (0.5 + rnd())
						if jobKill(q, line) then
							q.kills = q.kills + 1
						elseif q.objective then
							q.state = "home" -- (the target is finished)
						end
					end
					if STUB.time >= q.until_ then q.state = "home" end
				end
			elseif q.state == "home" then
				if movePlayer(q, q.home.pos.x, q.home.pos.y, dt) then
					q.state, q.at, q.st.air, q.vx, q.vy = "ground", STUB.time + 420, false, 0, 0
					q.st.point = { x = q.x, y = 0, z = q.y }
					STUB.fire({ id = EV.S_EVENT_LAND, initiator = q.o, place = Airbase.getByName(q.home.airbaseName or ""), time = STUB.time })
				end
			end
			q.st.point = { x = q.x, y = q.st.air and 5000 or 0, z = q.y }
		end
	end
end

---------------------------------------------------------------------------
-- The server's frame time. DCS simulates in each frame the time that has passed, so a frame
-- is rest / (1 - load). The load is fitted to 27 readings of the owner's server: 24 of the
-- two hour playtest of 2026-12-30 (250 to 420 ground units awake, up to about 24 aircraft)
-- and the three of LAG_TEST_3 (700 awake; 0, 7 and 15 aircraft: 55, 35 and 14 fps). They fit to
-- 0.04 with one rule: an aircraft costs in proportion to the ground units awake that watch it.
-- Players' aircraft count alike (one or two of them were in the readings): P.humanLoad.
---------------------------------------------------------------------------
local REST = 0.013
local function load()
	local awake = 0
	for name, g in pairs(STUB.groups) do
		if isGround(g) and not asleep(name) then awake = awake + SIM.alive(name) end
	end
	local flying = 0
	for _, F in pairs(W.flights) do if F.air then flying = flying + SIM.alive(F.name) end end
	local human = 0
	for _, list in pairs(W.players) do for _, q in ipairs(list) do if q.st.air then human = human + 1 end end end
	W.awake, W.flying, W.human = awake, flying, human
	local busy = 0.13 + awake * 0.00023 + (flying + human * P.humanLoad) * awake * 0.00005
	return math.min(0.95, busy * P.server)
end
W.frame = 0.0161
STUB.server = { real = 1000.4, rest = REST }
STUB.server.frame = function() return W.frame * (0.92 + 0.16 * rnd()) end
STUB.realTime = function() return math.floor(STUB.server.real * 1000) / 1000 end
local dostring = net.dostring_in
net.dostring_in = function(state, code)
	if state == "gui" then return STUB.gui(state, code) end
	return dostring(state, code)
end

---------------------------------------------------------------------------
-- The owner's rules, checked on everything the runtime does
---------------------------------------------------------------------------
local FRONT_KINDS = { front = true, reinforce = true, second = true, intercept = true, arty = true }
local owners = {}
for _, cp in ipairs(S.cpList) do owners[cp.id] = cp.owner end

local function nearestBase(side, x, y)
	local best, bd = nil, math.huge
	for _, cp in ipairs(S.cpList) do
		if cp.owner == side and cp.pos then
			local d = dist(cp.pos.x, cp.pos.y, x, y)
			if d < bd then best, bd = cp.name, d end
		end
	end
	for _, e in ipairs(S.emplacements or {}) do
		if e.side == side and e.pos then
			local d = dist(e.pos.x, e.pos.y, x, y)
			if d < bd then best, bd = "its " .. tostring(e.kind), d end
		end
	end
	return best, bd
end

local function nearestPlayerKm(x, y)
	local best = math.huge
	for _, list in pairs(W.players) do
		for _, q in ipairs(list) do best = math.min(best, dist(q.x, q.y, x, y) / 1000) end
	end
	return best
end

local birthAt, goneAt = 0, 0
local function checkBirths()
	for i = birthAt + 1, #SIM.births do
		birthAt = i
		local b = SIM.births[i]
		local g, record = STUB.groups[b.name], G.groups[b.name]
		local u = g and SIM.lead(b.name)
		if u and isGround(g) and b.t >= P.settle then
			local side, x, y = SIM.sideOf(b.name, g), u.point.x, u.point.z
			W.born = (W.born or 0) + 1
			if record and FRONT_KINDS[record.kind] then
				local base, d = nearestBase(side, x, y)
				event("sent", string.format("%s leaves %s (%d vehicles)", b.name, tostring(base), SIM.alive(b.name)), { x = x, y = y }, side)
				W.sent = (W.sent or 0) + 1
				if d > P.baseReach then
					SIM.issue("spawned away from a base", b.name, string.format("%s appeared %.1f km from the nearest own base or motorpool (%s) [%s]",
						b.name, d / 1000, tostring(base), b.by), u.point)
				end
			end
			local km = nearestPlayerKm(x, y)
			if km < 2.5 then
				SIM.issue("spawned in sight", b.name, string.format("%s appeared %.1f km from a player [%s]", b.name, km, b.by), u.point)
			end
			if side and W.living and not (record and record.kind == "infantry") then
				for _, e in ipairs(W.living[ENEMY[side]]) do
					if e.u.alive and dist(e.x, e.y, x, y) < 1000 and e.p.range > 0 then
						SIM.issue("spawned beside the enemy", b.name, string.format("%s appeared within 1 km of %s [%s]", b.name, e.g, b.by), u.point)
						break
					end
				end
			end
		end
	end
end

local function checkGone()
	for i = goneAt + 1, #SIM.gone do
		goneAt = i
		local b = SIM.gone[i]
		if b.category == Group.Category.GROUND and b.n > 0 and b.x and b.t >= P.settle then
			local kind = b.record and b.record.kind or string.find(b.name, "^RC|G|") and "site guard" or "site"
			local base, d = nearestBase(b.side, b.x, b.y)
			local ok = d <= 5000 and (kind == "withdraw" or kind == "convoy" or kind == "repair" or kind == "attackconvoy" or kind == "artyconvoy")
			local why = ok and "came home" or nil
			if kind == "infantry" and not ok then
				for name, r in pairs(G.groups) do -- (mounted up again)
					local u = r.squad and SIM.lead(name)
					if u and dist(u.point.x, u.point.z, b.x, b.y) < 800 then ok, why = true, "mounted up" break end
				end
			end
			-- Accepted by the owner (2026-12-28): a site no player is near any more goes after
			-- cull.lingerSeconds and comes back as it was. Within 40 NM of a player it is a finding.
			if string.find(kind, "^site") and string.find(b.by, "rc_world") and not string.find(b.by, "rc_ground") and nearestPlayerKm(b.x, b.y) > 74 then
				ok, why = true, "sites the players had left (cull)"
			end
			W.goneBy = W.goneBy or {}
			local key = why or (kind .. ": " .. b.by)
			W.goneBy[key] = (W.goneBy[key] or 0) + 1
			if not ok then
				local captured = W.captureAt and b.t - W.captureAt < 120
				SIM.issue(captured and "despawned at a capture" or "despawned", b.name, string.format(
					"%s (%s, %d alive) was taken out of the mission %.1f km from %s, %s from the nearest player [%s]", b.name, kind, b.n,
					d / 1000, tostring(base), nearestPlayerKm(b.x, b.y) < 1e6 and string.format("%.0f km", nearestPlayerKm(b.x, b.y)) or "nobody on,", b.by),
					{ x = b.x, y = b.y })
			end
		end
	end
end

local function checkCaptures()
	for _, cp in ipairs(S.cpList) do
		if owners[cp.id] ~= cp.owner then
			event("capture", string.format("%s takes %s", cp.owner, cp.name), cp.pos, cp.owner)
			owners[cp.id], W.captureAt = cp.owner, STUB.time
		end
	end
end

---------------------------------------------------------------------------
-- The recording: tracks for the replay, a sample a minute for the report
---------------------------------------------------------------------------
local function r10(v) return math.floor(v / 10 + 0.5) end
local function trackOf(name, side, kind, class, air)
	local tr = W.tracks[name]
	if not tr or tr.gone then
		tr = { name = name, side = side, kind = kind, class = class, air = air or nil, p = {} }
		local key = name
		while W.tracks[key] do key = key .. "'" end
		if key ~= name then W.tracks[key] = W.tracks[name] end
		W.tracks[name] = tr
	end
	return tr
end

-- p: { t, x/10, y/10, living units, state, ... }; state 0 still, 1 moving, 2 in contact, 3 at rest
local function note(tr, x, y, n, state)
	local p, k = tr.p, #tr.p
	local t = math.floor(STUB.time)
	x, y = r10(x), r10(y)
	if k > 0 and p[k - 3] == x and p[k - 2] == y and p[k - 1] == n and p[k] == state then
		tr.last = t
		return
	end
	if k > 0 and tr.last and tr.last > p[k - 4] then -- (stood still until then)
		p[k + 1], p[k + 2], p[k + 3], p[k + 4], p[k + 5] = tr.last, p[k - 3], p[k - 2], p[k - 1], p[k]
		k = k + 5
	end
	p[k + 1], p[k + 2], p[k + 3], p[k + 4], p[k + 5] = t, x, y, n, state
	tr.last = nil
end

local function record()
	for name, g in pairs(STUB.groups) do
		if g.alive and g.category ~= Group.Category.SHIP and g.category ~= -1 then
			local u = SIM.lead(name)
			local air = g.category ~= Group.Category.GROUND
			if u and not (air and not W.flights[name] and not MSTUB.helis[name]) then
				local rec = G.groups[name]
				local tr = trackOf(name, SIM.sideOf(name, g), rec and rec.kind or air and (W.flights[name] and W.flights[name].kind or "HELI") or "site",
					air and "AIR" or profiles[u.type].class, air)
				if rec then tr.kind = rec.kind end
				local m = W.move[name]
				note(tr, u.point.x, u.point.z, SIM.alive(name), air and (u.air and 1 or 0) or W.engaged[name] and 2 or m and m.moving and 1 or asleep(name) and 3 or 0)
			end
		end
	end
	for _, list in pairs(W.players) do
		for _, q in ipairs(list) do
			note(trackOf(q.name, q.side, "PLAYER", "AIR", true), q.x, q.y, 1, q.st.air and 1 or 0)
		end
	end
	for name, tr in pairs(W.tracks) do
		if not tr.gone then
			local g = STUB.groups[name]
			local player = tr.kind == "PLAYER" and STUB.playerUnits[name .. " jet"]
			if not (g and g.alive) and not (player and player.state.alive) then tr.gone = math.floor(STUB.time) end
		end
	end
	local lines = RC.frontline and RC.frontline.lines
	if lines and lines ~= W.lastLines then
		W.lastLines = lines
		local out = { t = math.floor(STUB.time), blue = {}, red = {} }
		local from = lines.edges or lines
		for _, side in ipairs({ "blue", "red" }) do
			for _, line in ipairs(from[side] or {}) do
				local flat = {}
				for _, p in ipairs(line) do flat[#flat + 1] = r10(p.x) flat[#flat + 1] = r10(p.y) end
				out[side][#out[side] + 1] = flat
			end
		end
		W.lines[#W.lines + 1] = out
	end
end

local over, slow, bare = 0, 0, {}
local function sample()
	local fronts, byKey = {}, {}
	for _, f in ipairs(FF.eachFront()) do
		local blue, red = f.cp, f.enemy
		if blue.owner == "red" then blue, red = red, blue end
		local line = G.lineOf(blue, red)
		local row = { key = blue.id .. "|" .. red.id, blueBase = blue.name, redBase = red.name, blue = 0, red = 0, blueUp = 0, redUp = 0,
			hot = FF.isHot(blue, red) and true or false, main = FF.isMain(blue, red) and true or false, x = line.x, y = line.y,
			toBlue = dist(line.x, line.y, blue.pos.x, blue.pos.y), toRed = dist(line.x, line.y, red.pos.x, red.pos.y) }
		byKey[row.key], fronts[#fronts + 1] = row, row
	end
	for name, r in pairs(G.groups) do
		local row = FRONT_KINDS[r.kind] and r.kind ~= "arty" and byKey[frontKeyOf(r) or ""]
		if row then
			local slot = (r.kind == "front" or r.kind == "intercept") and r.side or (r.side .. "Up")
			row[slot] = row[slot] + SIM.alive(name)
		end
	end
	table.sort(fronts, function(a, b) return a.key < b.key end)
	local ahead, hot, behind = FF.liveUnits()
	local up = { blue = 0, red = 0 }
	for _, F in pairs(W.flights) do if F.air then up[F.side] = up[F.side] + SIM.alive(F.name) end end
	local ground = 0
	for name, g in pairs(STUB.groups) do if isGround(g) then ground = ground + SIM.alive(name) end end
	local held = { blue = 0, red = 0, neutral = 0 }
	for _, cp in ipairs(S.cpList) do held[cp.owner] = (held[cp.owner] or 0) + 1 end
	local cap = FF.budgetUnits() or 0
	local s = { t = STUB.time, fronts = fronts, ground = ground, awake = W.awake, counted = ahead + hot + behind, onHot = hot, cap = cap,
		fps = 1 / W.frame, read = FF.frameTime() and 1 / FF.frameTime() or nil, level = FF.load(), blueUp = up.blue, redUp = up.red,
		blueCap = A.cap("aircraft", "blue") or 0, redCap = A.cap("aircraft", "red") or 0, players = #W.players.blue + #W.players.red,
		contact = W.contactMax or 0, room = FF.airRoom(), held = held, budget = { blue = S.budget.blue, red = S.budget.red } }
	W.contactMax = 0
	W.samples[#W.samples + 1] = s
	-- Rules that need time to show.
	-- (what is out already stays when the cap falls: that is the owner's rule, so only growth
	-- over the cap counts)
	local before = W.samples[#W.samples - 10]
	over = before and s.counted > cap * 1.1 and s.counted > before.counted + 10 and before.cap <= cap * 1.1 and over + 1 or 0
	if over == 5 then
		SIM.issue("still growing over the unit cap", math.floor(STUB.time), string.format("%d units awake with a cap of %d, %d ten minutes before", s.counted, cap, before.counted))
	end
	slow = s.fps < 15 and slow + 1 or 0
	if slow == 2 then
		SIM.issue("under 15 fps", math.floor(STUB.time), string.format("the modelled server is at %.0f fps (%d ground units awake, %d AI aircraft up)", s.fps, W.awake, W.flying))
	end
	for _, f in ipairs(fronts) do
		for _, side in ipairs({ "blue", "red" }) do
			local key = f.key .. side
			bare[key] = f.hot and f[side] + f[side .. "Up"] == 0 and (bare[key] or 0) + 1 or 0
			if bare[key] == 10 then
				SIM.issue("hot front left empty", key, string.format("%s has had nobody at the hot front %s / %s for 10 minutes", side, f.blueBase, f.redBase), f)
			end
		end
	end
end

---------------------------------------------------------------------------
-- The clock: a step every P.dt seconds of mission time, between the runtime's own calls
---------------------------------------------------------------------------
W.recordAt, W.sampleAt = 0, 0
local function step(dt)
	players(dt)
	requests()
	fly(dt)
	flyHelis(dt)
	drive(dt)
	fight(dt)
	artillery()
	W.frame = math.max(0.0161, REST / (1 - load()))
	checkCaptures()
	checkBirths()
	checkGone()
	if STUB.time >= W.recordAt then
		W.recordAt = STUB.time + P.recordEvery
		record()
	end
	if STUB.time >= W.sampleAt then
		W.sampleAt = STUB.time + 60
		sample()
	end
end
timer.scheduleFunction(function(_, now)
	local ok, err = pcall(step, P.dt)
	if not ok then
		SIM.broken = SIM.broken or tostring(err)
	end
	return now + P.dt
end, nil, STUB.time + 1)

---------------------------------------------------------------------------
-- Out: one JSON text
---------------------------------------------------------------------------
local function encode(v, buf)
	local t = type(v)
	if t == "number" then
		buf[#buf + 1] = (v ~= v or v == math.huge or v == -math.huge) and "null"
			or v == math.floor(v) and string.format("%.0f", v) or string.format("%.2f", v)
	elseif t == "boolean" then buf[#buf + 1] = tostring(v)
	elseif t == "string" then
		buf[#buf + 1] = '"' .. string.gsub(v, '[%c"\\]', function(c) return string.format("\\u%04x", string.byte(c)) end) .. '"'
	elseif t == "table" then
		if #v > 0 or next(v) == nil then
			buf[#buf + 1] = "["
			for i = 1, #v do
				if i > 1 then buf[#buf + 1] = "," end
				encode(v[i], buf)
			end
			buf[#buf + 1] = "]"
		else
			buf[#buf + 1] = "{"
			local first = true
			for k, x in pairs(v) do
				if type(x) ~= "function" then
					if not first then buf[#buf + 1] = "," end
					first = false
					encode(tostring(k), buf)
					buf[#buf + 1] = ":"
					encode(x, buf)
				end
			end
			buf[#buf + 1] = "}"
		end
	else buf[#buf + 1] = "null" end
end

function SIM.result()
	local M = S.data.meta
	local bases, sites, roads = {}, {}, {}
	local first = {}
	for _, cp in ipairs(S.data.controlPoints) do first[cp.id] = cp.owner end
	for _, cp in ipairs(S.cpList) do
		bases[#bases + 1] = { id = cp.id, name = cp.name, type = cp.type, start = first[cp.id], owner = cp.owner, x = cp.pos.x, y = cp.pos.y,
			radius = cp.captureRadius }
	end
	for _, o in ipairs(S.objectiveList) do
		if o.pos and o.kind ~= "ship" then
			sites[#sites + 1] = { name = o.name, kind = o.kind, category = o.src and o.src.category, side = o.src and o.src.owner or o.owner, x = o.pos.x, y = o.pos.y }
		end
	end
	for _, r in pairs(S.data.network and S.data.network.routes or {}) do
		local flat = {}
		for _, p in ipairs(r.points or r.route or {}) do flat[#flat + 1] = r10(p.x) flat[#flat + 1] = r10(p.y) end
		if #flat >= 4 then roads[#roads + 1] = flat end
	end
	local tracks = {}
	for _, tr in pairs(W.tracks) do tracks[#tracks + 1] = tr end
	table.sort(tracks, function(a, b)
		if a.p[1] ~= b.p[1] then return a.p[1] < b.p[1] end
		return a.name < b.name
	end)
	local logs = {}
	for _, l in ipairs(SIM.log) do logs[#logs + 1] = { t = l[1], level = l[2], text = l[3] } end
	local mainBlue, mainRed
	for _, f in ipairs(W.samples[2] and W.samples[2].fronts or {}) do if f.main then mainBlue, mainRed = f.blueBase, f.redBase end end
	local buf = {}
	encode({ meta = { campaign = M.campaign, theater = M.theater, startDate = M.startDate, startTime = M.startTime, runtime = RC.VERSION },
		seconds = STUB.time, bases = bases, sites = sites, roads = roads, tracks = tracks, lines = W.lines, kills = W.kills, samples = W.samples,
		events = W.events, issues = SIM.issues, log = logs, broken = SIM.broken, main = mainBlue and { mainBlue, mainRed } or nil,
		totals = { flown = W.flown, landed = W.landed or 0, shotDown = W.shotDown, jobs = W.jobs, playerDown = W.playerDown, sent = W.sent or 0, born = W.born or 0, salvos = W.salvos or 0,
			gone = W.goneBy or { none = 0 }, won = S.won and S.won.side } }, buf)
	return table.concat(buf)
end
