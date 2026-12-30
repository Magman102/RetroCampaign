-- A stand-in ground battle on top of dcs_stub: groups drive their routes, vehicles that
-- see an enemy in gun range shoot at it, and the kills go to the runtime as DCS events.
-- It is a model (what it was matched to: battle_sim.py), not DCS.
local P = BATTLE_PARAMS
local B = { kills = {}, samples = {}, sim = {}, seen = {} }
BATTLE = B
local G, S, T, FF = RC.ground, RC.state, RC.theater, RC.frontfocus

local seed = P.seed * 7919 + 13
local function rnd() -- (own dice: the runtime's math.random is left alone)
	seed = (seed * 16807) % 2147483647
	return seed / 2147483647
end

local CLASS = {}
for _, info in pairs(S.data.unitTypes.ground) do CLASS[info.dcsType] = info.unitClass end
-- { gun against armour, gun against light vehicles, against infantry, own armour }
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
local function profile(typeName)
	local c = CLASS[typeName]
	local base = BYCLASS[c or "LOGISTICS"] or BYCLASS.LOGISTICS
	local t = c == "TANK" and TANKS[typeName]
	local range = math.min(P.ranges[typeName] or 0, 4000)
	if c == "ARTILLERY" or c == "LOGISTICS" then range = 0 end
	if c == "SHORAD" or c == "AAA" then range = math.min(range, 1500) end
	return { class = c, range = range, armour = t and t[2] or base[4], tank = t and t[1] or base[1],
		light = base[2], inf = base[3] }
end
local profiles = setmetatable({}, { __index = function(t, k) local v = profile(k) rawset(t, k, v) return v end })

-- Ground that hides: whether two 300 m cells see each other is fixed for the run.
local CELL = 300
local function visible(ax, ay, bx, by, d)
	local a, b, c, e = math.floor(ax / CELL), math.floor(ay / CELL), math.floor(bx / CELL), math.floor(by / CELL)
	if a > c or (a == c and b > e) then a, b, c, e = c, e, a, b end
	local h = (a * 73856093 + b * 19349663 + c * 83492791 + e * 50331653 + P.seed * 911) % 1000003
	h = (h * 48271 + 12345) % 1000003
	return h / 1000003 < math.exp(-d / P.los)
end

local function lead(name)
	for _, un in ipairs(STUB.unitsOf(name)) do
		local u = STUB.units[un]
		if u and u.alive then return u end
	end
end

-- Movement: the lead drives the route, the rest keep their places beside it.
local function move(dt)
	for name in pairs(G.groups) do
		local g = STUB.groups[name]
		if g and g.alive and g.category == Group.Category.GROUND then
			local m = B.sim[name]
			local route = STUB.routes[name] or g.data.route and g.data.route.points
			if not m or m.route ~= route then
				m = { route = route, at = 1 }
				B.sim[name] = m
				if route and #route > 1 then m.at = 2 end
				-- (a fresh order: some seconds until DCS has the way)
				m.wait = P.orderDelay * (0.5 + rnd())
			end
			m.moving = false
			local u = lead(name)
			if u and route and #route >= 1 and m.at <= #route then
				if m.wait > 0 then
					m.wait = m.wait - dt
				else
					local wp = route[m.at]
					local speed = (wp.speed and wp.speed > 0 and wp.speed or 8) * P.speed
					local dx, dy = wp.x - u.point.x, wp.y - u.point.z
					local d = math.sqrt(dx * dx + dy * dy)
					local step = speed * dt
					if d <= step then
						m.at = m.at + 1
						step = d
					end
					if d > 1 then
						local mx, my = dx / d * step, dy / d * step
						for _, un in ipairs(STUB.unitsOf(name)) do
							local v = STUB.units[un]
							if v and v.alive then v.point = { x = v.point.x + mx, y = 0, z = v.point.z + my } end
						end
						m.moving = true
					end
				end
			end
		end
	end
end

local function kill(victim, shooter, vRecord)
	local u = STUB.units[victim]
	local record = vRecord
	local key = record and record.cp and record.enemy
		and ((record.side == "blue") and (record.cp .. "|" .. record.enemy) or (tostring(record.enemy) .. "|" .. record.cp)) or "-"
	B.kills[#B.kills + 1] = { t = STUB.time, side = record and record.side or "?", class = profiles[u.type].class or "?", front = key,
		kind = record and record.kind or "site" }
	local vo = Unit.getByName(victim)
	local so = Unit.getByName(shooter)
	so.getDesc = function() return { category = 2 } end
	so.getTypeName = function() return STUB.units[shooter].type end
	STUB.fire({ id = world.event.S_EVENT_KILL, initiator = so, target = vo, time = STUB.time })
	u.alive = false
	local gname = u.group
	STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = vo, time = STUB.time })
	local any = false
	for _, un in ipairs(STUB.unitsOf(gname)) do if STUB.units[un] and STUB.units[un].alive then any = true end end
	if not any and STUB.groups[gname] then STUB.groups[gname].alive = false end
end

local function fight(dt)
	-- The living vehicles of the line groups and what stands near them.
	local list = { blue = {}, red = {} }
	for name, record in pairs(G.groups) do
		local g = STUB.groups[name]
		if g and g.alive and record.side and list[record.side] then
			for _, un in ipairs(STUB.unitsOf(name)) do
				local u = STUB.units[un]
				if u and u.alive then
					local l = list[record.side]
					l[#l + 1] = { un = un, u = u, g = name, r = record, x = u.point.x, y = u.point.z, p = profiles[u.type] }
				end
			end
		end
	end
	-- 4 km grid of each side
	local grid = { blue = {}, red = {} }
	for side, l in pairs(list) do
		for _, e in ipairs(l) do
			local k = math.floor(e.x / 4000) .. ":" .. math.floor(e.y / 4000)
			local c = grid[side][k] or {}
			grid[side][k] = c
			c[#c + 1] = e
		end
	end
	local contact, deaths = 0, {}
	for side, l in pairs(list) do
		local other = grid[side == "blue" and "red" or "blue"]
		for _, e in ipairs(l) do
			local best, bestD = nil, e.p.range
			if e.p.range > 0 then
				local cx, cy = math.floor(e.x / 4000), math.floor(e.y / 4000)
				for i = cx - 1, cx + 1 do for j = cy - 1, cy + 1 do
					for _, o in ipairs(other[i .. ":" .. j] or {}) do
						local dx, dy = o.x - e.x, o.y - e.y
						local d = math.sqrt(dx * dx + dy * dy)
						if d < bestD and visible(e.x, e.y, o.x, o.y, d) then best, bestD = o, d end
					end
				end end
			end
			local since = B.seen[e.un]
			if best then
				contact = contact + 1
				if not since then
					since = STUB.time + P.acquire * (0.3 - math.log(math.max(1e-6, rnd())))
					B.seen[e.un] = since
				end
				if STUB.time >= since then
					local gun = (best.p.class == "TANK") and e.p.tank or (best.p.class == "INFANTRY") and e.p.inf or e.p.light
					local hit = math.exp(-(bestD / P.hitRange) ^ 1.5)
					local m = B.sim[e.g]
					local rate = P.kill * gun * hit / (0.3 + best.p.armour) * ((m and m.moving) and 0.5 or 1)
					if rnd() < 1 - math.exp(-rate * dt / 60) then deaths[#deaths + 1] = { best.un, e.un, best.r } end
				end
			else
				B.seen[e.un] = nil
			end
		end
	end
	for _, d in ipairs(deaths) do
		if STUB.units[d[1]] and STUB.units[d[1]].alive and STUB.units[d[2]] then kill(d[1], d[2], d[3]) end
	end
	B.contact = contact
	B.contactMax = math.max(B.contactMax or 0, contact)
end

local function liveGround()
	local n = 0
	for name, g in pairs(STUB.groups) do
		if g.alive and g.category == Group.Category.GROUND then
			for _, un in ipairs(STUB.unitsOf(name)) do if STUB.units[un] and STUB.units[un].alive then n = n + 1 end end
		end
	end
	return n
end

function B.sample()
	local fronts = {}
	for name, r in pairs(G.groups) do
		if r.cp and r.enemy and (r.kind == "front" or r.kind == "reinforce" or r.kind == "second" or r.kind == "intercept") then
			local key = r.side == "blue" and (r.cp .. "|" .. r.enemy) or (tostring(r.enemy) .. "|" .. r.cp)
			local f = fronts[key] or { blue = 0, red = 0, blueUp = 0, redUp = 0 }
			fronts[key] = f
			local n = 0
			for _ in pairs(r.units) do n = n + 1 end
			local slot = (r.kind == "front" or r.kind == "intercept") and r.side or (r.side .. "Up")
			f[slot] = f[slot] + n
		end
	end
	local out = {}
	for key, f in pairs(fronts) do
		local a, b = string.match(key, "^(.-)|(.*)$")
		if S.cps[a] and S.cps[b] and S.cps[a].owner ~= S.cps[b].owner then
			local line = G.lineOf(S.cps[a], S.cps[b])
			f.toRed, f.toBlue = T.distance(line, S.cps[b].pos), T.distance(line, S.cps[a].pos)
		end
		f.key = key
		out[#out + 1] = f
	end
	local live = liveGround()
	B.samples[#B.samples + 1] = { t = STUB.time, fronts = out, live = live, contact = B.contactMax or 0 }
	B.contactMax = 0
end

local DT = P.dt
local function step()
	if not B.main0 and STUB.time > 60 then B.main0 = FF.mainKey() end
	if P.cap then
		for _, c in ipairs(P.cap) do
			if STUB.time >= c[1] and FF.budget.units ~= c[2] and not c.done then
				FF.budget.units, FF.budget.cache, c.done = c[2], nil, true
			end
		end
	end
	move(DT)
	fight(DT)
	if not B.sampledAt or STUB.time - B.sampledAt >= 60 then
		B.sampledAt = STUB.time
		B.sample()
	end
end
timer.scheduleFunction(function(_, now) step() return now + DT end, nil, STUB.time + DT)

-- The breakthroughs and waves in the log.
function B.result()
	local out = {}
	for _, line in ipairs(STUB.logs.info) do
		if string.find(line, "breaks through", 1, true) or string.find(line, "second wave", 1, true) then out[#out + 1] = line end
	end
	return out
end
-- (the stub's log has no times: note them)
local info = env.info
env.info = function(s, ...)
	return info(string.format("%.1f ", STUB.time / 60) .. s, ...)
end
-- The main front of the start, keyed blue|red as the kills and samples are (the runtime's
-- own pair keys are sorted by id).
local redFirst = {}
for _, cp in ipairs(S.cpList) do
	for _, enemy in ipairs(T.frontEnemies(cp)) do
		if cp.owner == "red" then redFirst[cp.id .. "|" .. enemy.id] = true end
	end
end
function B.mainKey()
	local a, b = string.match(B.main0 or FF.mainKey(), "^(.-)|(.*)$")
	return redFirst[a .. "|" .. b] and (b .. "|" .. a) or (a .. "|" .. b)
end
