-- rc_mobilesam: mobile SAM sites that the commanders drive around (owner, 2026-11-25;
-- reworked 2026-11-26).
--
-- Each side keeps mobileSam.perSide (1, or 2 when it has two or more active fronts)
-- mobile SAM sites. A site is either SHORAD systems with their own radar (Tor,
-- Pantsir, Osa, Tunguska, Avenger, Linebacker...) and an AAA vehicle, or, at
-- mediumChance, a medium-range site from one of the faction's MERAD presets whose
-- parts all drive (SA-6, SA-11, IRIS-T SLM...; not NASAMS, which does not move in
-- DCS): its radars and command post, launcherCount launchers and one SHORAD vehicle.
--
-- Home base (owner): the side's airbase nearest a front (a second site takes the
-- airbase nearest another front if there is one). The site spawns there and keeps
-- driving inside `radius` (20 NM) of it: to where the commander's air defence cover
-- is weakest (rc_defense X.needs) at needChance, else to a random point, never
-- toward the enemy (frontStandoff from a front line, and nearer own ground than
-- enemy ground). It pauses briefly at each point and moves on.
--
-- It stops only to fight: the site joins its side's MANTIS (rc_iads), which keeps
-- its radar off and switches it on when enemy aircraft are in its engagement zone
-- (SamStateTracker "RED"). Then the site halts where it is, and drives on
-- holdSeconds after MANTIS last had it on. A side without MANTIS uses its own check:
-- an enemy aircraft within wezShort / wezMedium of the site.
--
-- Saved (S.mobileSams): composition, home base, position and the dead. A restart
-- spawns the site where it was (or at its new home if the base changed). The dead
-- stay dead; a site with nothing left is replaced at the next start if the side can
-- pay mobileSam.replaceCost. Like the site guards these are real units, not campaign
-- objectives: JTACs and players see and kill them, the planners do not target them.
-- Group RC|M|<side>|<n>.
--
-- Raw API: coalition.addGroup (RC.dcs.addGroup), Group.getByName, Controller:setTask
-- (via RC.ground.route), coalition.getGroups (fallback check).
-- MOOSE (verified in Moose_.lua): MANTIS.SAM_Group (SET_GROUP) :Add(name, GROUP),
-- MANTIS:_RefreshSAMTable (MANTIS refreshes it itself every third status check, so
-- the position of a moving site stays current), MANTIS.SamStateTracker[groupName].

RC.mobileSam = {}
local M = RC.mobileSam
local D = RC.dcs
local S = RC.state
local T = RC.theater

M.live = {} -- group name -> { side, index }
M.moving = {} -- group name -> movement state (not saved)
M.inMantis = {} -- group name -> true once it is in its side's MANTIS
M.stats = { placed = 0, replaced = 0, lost = 0, legs = 0, stops = 0 }
M.random = math.random

local function cfg()
	return RC.config.mobileSam
end

local function groupName(side, index)
	return "RC|M|" .. side .. "|" .. index
end

local function siteOf(live)
	local list = S.mobileSams and S.mobileSams[live.side]
	return list and list[live.index]
end

-- How many sites a side keeps: two with two or more active fronts, else one (also
-- with no front: it guards the base nearest the enemy).
function M.wanted(side)
	if #T.cpsOf(side) == 0 or #T.cpsOf(T.enemy(side)) == 0 then
		return 0
	end
	local fronts = 0
	for _, cp in ipairs(T.cpsOf(side)) do
		fronts = fronts + #T.frontEnemies(cp)
	end
	return math.min(cfg().perSide or 2, fronts >= 2 and 2 or 1)
end

local LAUNCHER = { LAUNCHER = true, TELAR = true }
local SENSOR = { SEARCH_RADAR = true, TRACK_RADAR = true, SEARCH_TRACK_RADAR = true, COMMAND_POST = true }

local function drives(dcsType)
	for _, pattern in ipairs(cfg().mediumTypes or {}) do
		if string.find(dcsType, pattern, 1, true) then
			return true
		end
	end
	return false
end

-- The faction's mobile medium-range presets: { name, sensors = {variants}, launchers =
-- {variants} } for each MERAD force group with a launcher, a radar, and every launcher,
-- radar and command post a vehicle that drives.
function M.mediumOptions(side)
	local faction = S.data.factions[side]
	local out = {}
	for _, fg in ipairs(faction and faction.forceGroups or {}) do
		local merad = false
		for _, task in ipairs(fg.tasks or {}) do
			merad = merad or task == "MERAD"
		end
		if merad then
			local sensors, launchers, ok = {}, {}, true
			for _, variant in ipairs(fg.units or {}) do
				local info = S.data.unitTypes.ground[variant]
				local class = info and info.unitClass
				if class and (LAUNCHER[class] or SENSOR[class]) then
					if not drives(info.dcsType or "") then
						ok = false
					elseif LAUNCHER[class] then
						launchers[#launchers + 1] = variant
					else
						sensors[#sensors + 1] = variant
					end
				end
			end
			local radar = false
			for _, variant in ipairs(sensors) do
				radar = radar or S.data.unitTypes.ground[variant].unitClass ~= "COMMAND_POST"
			end
			-- (A TELAR carries its own radar: an SA-11 needs its search radar, an SA-6
			-- its Straight Flush, both listed as sensors.)
			if ok and #launchers > 0 and radar then
				out[#out + 1] = { name = fg.name, sensors = sensors, launchers = launchers }
			end
		end
	end
	return out
end

-- A new site's vehicles: a medium-range site at mediumChance when the faction has one,
-- else shoradCount SHORAD systems and one AAA vehicle. Returns units, kind, preset.
function M.compose(side)
	local shorad = RC.guards and RC.guards.tierUnits(side, "shorad") or {}
	local options = M.mediumOptions(side)
	if #options > 0 and M.random() < (cfg().mediumChance or 0) then
		local o = options[M.random(1, #options)]
		local units = {}
		for _, variant in ipairs(o.sensors) do
			units[#units + 1] = variant
		end
		for i = 1, cfg().launcherCount or 3 do
			units[#units + 1] = o.launchers[(i - 1) % #o.launchers + 1]
		end
		if #shorad > 0 then
			units[#units + 1] = shorad[M.random(1, #shorad)]
		end
		return units, "MERAD", o.name
	end
	if #shorad == 0 then
		return nil
	end
	local units = {}
	for i = 1, cfg().shoradCount or 2 do
		units[i] = shorad[M.random(1, #shorad)]
	end
	local aaa = RC.guards.tierUnits(side, "aaa")
	if #aaa > 0 then
		units[#units + 1] = aaa[M.random(1, #aaa)]
	end
	return units, "SHORAD"
end

---------------------------------------------------------------------------
-- Home base and where to drive
---------------------------------------------------------------------------

-- The side's front lines: { pos, cp }. With no active front, the enemy's bases.
local function frontPoints(side)
	local out = {}
	for _, cp in ipairs(T.cpsOf(side)) do
		for _, enemy in ipairs(T.frontEnemies(cp)) do
			out[#out + 1] = { pos = RC.ground.linePosition(cp, enemy), key = cp.id .. "|" .. enemy.id }
		end
	end
	if #out == 0 then
		for _, cp in ipairs(T.cpsOf(T.enemy(side))) do
			if cp.pos and cp.type ~= "offmap" then
				out[#out + 1] = { pos = cp.pos, key = tostring(cp.id) }
			end
		end
	end
	return out
end

local function nearestFront(p, fronts)
	local best, bestD = nil, math.huge
	for _, f in ipairs(fronts) do
		local d = T.distance(p, f.pos)
		if d < bestD then
			best, bestD = f, d
		end
	end
	return best, bestD
end

-- The home base of site `index`: the airbase nearest a front; site 2 the airbase
-- nearest another front if there is one, else the next airbase, else the same. A
-- side without airbases uses its FOBs and FARPs.
function M.homeFor(side, index)
	local fronts = frontPoints(side)
	if #fronts == 0 then
		return nil
	end
	local function ranked(types)
		local out = {}
		for _, cp in ipairs(T.cpsOf(side)) do
			if types[cp.type] and cp.pos then
				local f, d = nearestFront(cp.pos, fronts)
				out[#out + 1] = { cp = cp, front = f and f.key, d = d }
			end
		end
		table.sort(out, function(a, b)
			if a.d ~= b.d then
				return a.d < b.d
			end
			return tostring(a.cp.id) < tostring(b.cp.id)
		end)
		return out
	end
	local list = ranked({ airbase = true })
	if #list == 0 then
		list = ranked({ fob = true, farp = true })
	end
	if #list == 0 then
		return nil
	end
	if index <= 1 or #list == 1 then
		return list[1].cp
	end
	for i = 2, #list do
		if list[i].front ~= list[1].front then
			return list[i].cp
		end
	end
	return list[2].cp
end

-- A point is safe when it is frontStandoff from every front line and nearer the
-- side's own bases than the enemy's.
local function safe(side, p, fronts)
	local c = cfg()
	for _, f in ipairs(fronts) do
		if T.distance(p, f.pos) < c.frontStandoff then
			return false
		end
	end
	local own, enemy = math.huge, math.huge
	for _, cp in ipairs(S.cpList) do
		if cp.pos and cp.type ~= "offmap" then
			local d = T.distance(p, cp.pos)
			if cp.owner == side then
				own = math.min(own, d)
			elseif cp.owner == T.enemy(side) then
				enemy = math.min(enemy, d)
			end
		end
	end
	return own < enemy
end

-- The next place site `site` drives to from `from`: a need inside its patrol circle
-- (needChance), else a random point; legMin from `from`. Returns point, reason.
function M.destination(side, site, from)
	local c = cfg()
	local home = S.cps[site.home]
	if not home then
		return nil
	end
	local fronts = {}
	for _, cp in ipairs(T.cpsOf(side)) do
		for _, enemy in ipairs(T.frontEnemies(cp)) do
			fronts[#fronts + 1] = { pos = RC.ground.linePosition(cp, enemy) }
		end
	end
	local function ok(p)
		return T.distance(p, home.pos) <= c.radius and (not from or T.distance(p, from) >= c.legMin) and safe(side, p, fronts)
	end
	if M.random() < (c.needChance or 0) then
		for _, need in ipairs(RC.defense.needs(side)) do
			if T.distance(need.pos, home.pos) <= c.radius then
				for _ = 1, 4 do
					local a, d = M.random() * 2 * math.pi, 500 + M.random() * 2000
					local p, good = RC.ground.groundPoint({ x = need.pos.x + math.cos(a) * d, y = need.pos.y + math.sin(a) * d })
					if p and good and ok(p) then
						return p, "cover " .. need.name
					end
				end
			end
		end
	end
	for _ = 1, 12 do
		local a, d = M.random() * 2 * math.pi, math.sqrt(M.random()) * c.radius
		local p, good = RC.ground.groundPoint({ x = home.pos.x + math.cos(a) * d, y = home.pos.y + math.sin(a) * d })
		if p and good and ok(p) then
			return p, "patrol"
		end
	end
	return nil
end

-- Where a site starts near its home base: a few kilometres out, off the airfield.
local function startPoint(side, home)
	for _ = 1, 12 do
		local a, d = M.random() * 2 * math.pi, 2000 + M.random() * 2500
		local p, good = RC.ground.groundPoint({ x = home.pos.x + math.cos(a) * d, y = home.pos.y + math.sin(a) * d })
		if p and good then
			return p
		end
	end
	return (RC.ground.groundPoint(home.pos)) or home.pos
end

---------------------------------------------------------------------------
-- Spawning
---------------------------------------------------------------------------

local function spawn(side, index, site)
	local countryId = S.countryId(side)
	if not countryId then
		return false
	end
	local name = groupName(side, index)
	local units = {}
	-- (owner: SAMs spawn facing the enemy; before, each vehicle faced out of the ring)
	local facing = RC.config.faceEnemy ~= false and RC.theater.threatHeading(site.pos, side) or nil
	for i, variant in ipairs(site.units) do
		if not site.dead[tostring(i)] then
			local info = S.data.unitTypes.ground[variant]
			local angle = (i - 1) * 2 * math.pi / #site.units
			local radius = 40
			units[#units + 1] = { name = name .. "|" .. i, type = info and info.dcsType or variant,
				x = site.pos.x + math.cos(angle) * radius, y = site.pos.y + math.sin(angle) * radius,
				heading = facing or angle, skill = RC.config.groundSkill, playerCanDrive = false }
		end
	end
	if #units == 0 then
		return false
	end
	local ok = D.addGroup(countryId, Group.Category.GROUND, { name = name, task = "Ground Nothing", start_time = 0,
		visible = false, hidden = false, taskSelected = true, x = site.pos.x, y = site.pos.y,
		route = { points = { RC.ground.waypoint(site.pos, 0) } }, tasks = {}, units = units })
	if ok then
		M.live[name] = { side = side, index = index }
		M.moving[name] = { since = D.now() }
	end
	return ok
end

local function aliveCount(site)
	local n = 0
	for i = 1, #site.units do
		if not site.dead[tostring(i)] then
			n = n + 1
		end
	end
	return n
end

-- Puts the group into its side's MANTIS (which then runs its radar). True when in.
local function joinMantis(side, name)
	if M.inMantis[name] then
		return true
	end
	local mantis = RC.iads and RC.iads.mantis and RC.iads.mantis[side]
	if not (mantis and mantis.SAM_Group and mantis.SAM_Group.Add and GROUP and GROUP.FindByName) then
		return false
	end
	local g = GROUP:FindByName(name)
	if not g then
		return false
	end
	mantis.SAM_Group:Add(name, g)
	if mantis._RefreshSAMTable then
		D.try("MANTIS refresh " .. side, mantis._RefreshSAMTable, mantis)
	end
	M.inMantis[name] = true
	return true
end

---------------------------------------------------------------------------
-- Driving and stopping
---------------------------------------------------------------------------

-- An enemy aircraft within `range` of `pos` (the check of a side without MANTIS).
local function enemyAirNear(side, pos, range)
	if not (coalition and coalition.getGroups and pos) then
		return false
	end
	local ok, groups = pcall(coalition.getGroups, D.sideId(T.enemy(side)), Group.Category.AIRPLANE)
	if not ok or type(groups) ~= "table" then
		return false
	end
	for _, g in ipairs(groups) do
		local units = g:isExist() and g:getUnits() or {}
		for _, u in ipairs(units) do
			local p = u:isExist() and u:getPoint()
			if p and T.distance(pos, { x = p.x, y = p.z }) <= range then
				return true
			end
		end
	end
	return false
end

-- Is the site fighting: MANTIS has it switched on, or (no MANTIS) enemy aircraft
-- are inside its engagement zone.
function M.engaged(side, name, pos, site)
	local mantis = RC.iads and RC.iads.mantis and RC.iads.mantis[side]
	if mantis and M.inMantis[name] then
		return (mantis.SamStateTracker and mantis.SamStateTracker[name]) == "RED", "MANTIS"
	end
	local c = cfg()
	return enemyAirNear(side, pos, site.kind == "MERAD" and c.wezMedium or c.wezShort), "enemy aircraft in range"
end

-- A site drives in alarm state green and fights in red. MANTIS puts its sites in red with
-- the radar off, and a deployed SA-11 does not drive then (owner's log 2026-12-23: both red
-- SA-11 sites stood after all 18 orders in 44 minutes).
local function setAlarm(name, state)
	D.setGroupOption(name, 9, state)
end

local function drive(name, from, to)
	local c = cfg()
	setAlarm(name, 1)
	local action = (T.distance(from, to) >= c.roadLeg) and "On Road" or "Off Road"
	return RC.ground.route(name, { RC.ground.waypoint(from, c.speed, "Off Road"), RC.ground.waypoint(to, c.speed, action) })
end

local function halt(name, at)
	setAlarm(name, 2)
	return RC.ground.route(name, { RC.ground.waypoint(at, 0, "Off Road") })
end

local function newLeg(name, live, site, pos, mv)
	local dest, why = M.destination(live.side, site, pos)
	if dest and drive(name, pos, dest) then
		mv.dest, mv.why, mv.pauseUntil = dest, why, nil
		mv.lastPos, mv.lastMoveAt = pos, D.now()
		M.stats.legs = M.stats.legs + 1
		return true
	end
	return false
end

function M.tick()
	local c = cfg()
	local now = D.now()
	for name, live in pairs(M.live) do
		local site = siteOf(live)
		if not site or not D.groupExists(name) then
			M.live[name], M.moving[name], M.inMantis[name] = nil, nil, nil
		else
			joinMantis(live.side, name) -- (retried: the MOOSE group may only exist after its birth event)
			local mv = M.moving[name] or { since = now }
			M.moving[name] = mv
			local pos = RC.ground.groupPosition(name) or site.pos
			local engaged, by = M.engaged(live.side, name, pos, site)
			if engaged then
				mv.holdUntil = now + c.holdSeconds
				if not mv.stopped then
					halt(name, pos)
					mv.stopped = true
					M.stats.stops = M.stats.stops + 1
					if now - (mv.stopNote or -1e9) >= 600 then
						mv.stopNote = now
						D.log(string.format("mobile SAM: %s site %d stops to fight (%s)", live.side, live.index, by))
					end
				end
			elseif mv.stopped then
				if now >= (mv.holdUntil or 0) then
					mv.stopped = false
					if not (mv.dest and T.distance(pos, mv.dest) > c.arriveRadius and drive(name, pos, mv.dest)) then
						newLeg(name, live, site, pos, mv)
					end
					mv.lastPos, mv.lastMoveAt = pos, now
				end
			elseif not mv.dest then
				newLeg(name, live, site, pos, mv)
			elseif T.distance(pos, mv.dest) <= c.arriveRadius then
				if not mv.pauseUntil then
					mv.pauseUntil = now + c.pauseSeconds[1] + M.random() * (c.pauseSeconds[2] - c.pauseSeconds[1])
				elseif now >= mv.pauseUntil then
					newLeg(name, live, site, pos, mv)
				end
			else
				-- Not getting anywhere (blocked, or a destination it cannot reach): another one.
				if mv.lastPos and T.distance(pos, mv.lastPos) >= 50 then
					mv.lastPos, mv.lastMoveAt = pos, now
				elseif now - (mv.lastMoveAt or now) >= c.stuckSeconds then
					newLeg(name, live, site, pos, mv)
				elseif now - (mv.lastMoveAt or now) >= 60 then
					setAlarm(name, 1) -- (MANTIS sets red when it starts or takes the site in)
				end
			end
			if T.distance(pos, site.pos) >= 500 then
				site.pos = { x = pos.x, y = pos.y }
				S.touch()
			end
		end
	end
end

---------------------------------------------------------------------------
-- Mission start
---------------------------------------------------------------------------

-- Replace the sites that were wiped out (if the side can pay), find each site's home
-- base, spawn it where it was (same home) or near the home, start the driving.
function M.start()
	local c = cfg()
	if not (c and c.enabled) then
		return
	end
	S.mobileSams = S.mobileSams or {}
	for _, side in ipairs({ "blue", "red" }) do
		local list = S.mobileSams[side] or {}
		S.mobileSams[side] = list
		local fronts, kept = frontPoints(side), {}
		local function frontDistance(cp)
			local _, d = nearestFront(cp.pos, fronts)
			return d
		end
		for index = 1, M.wanted(side) do
			local site = list[index]
			if site and aliveCount(site) == 0 then
				if (S.budget[side] or 0) >= c.replaceCost then
					S.budget[side] = S.budget[side] - c.replaceCost
					site = nil
					M.stats.replaced = M.stats.replaced + 1
				end
			end
			if not site then
				local units, kind, preset = M.compose(side)
				site = units and { units = units, dead = {}, kind = kind, preset = preset } or nil
			end
			local home = M.homeFor(side, index)
			-- Its old home, if still as good as the best within keepHomeWithin.
			local saved = site and site.home and S.cps[site.home]
			if home and saved and saved ~= home and saved.owner == side and saved.type == home.type
				and not kept[saved.id] and frontDistance(saved) <= frontDistance(home) + (c.keepHomeWithin or 0) then
				home = saved
			end
			if home then
				kept[home.id] = true
			end
			if site and home and aliveCount(site) > 0 then
				if site.home ~= home.id or not site.pos or T.distance(site.pos, home.pos) > c.radius * 1.1 then
					site.home, site.pos = home.id, startPoint(side, home)
				end
				list[index] = site
				if spawn(side, index, site) then
					M.stats.placed = M.stats.placed + 1
					local name = groupName(side, index)
					local inMantis = joinMantis(side, name)
					D.log(string.format("mobile SAM: %s site %d (%s, %d vehicles) based at %s, drives within %.0f NM of it%s",
						side, index, site.preset or site.kind or "SHORAD", aliveCount(site), home.name,
						T.nm(c.radius), inMantis and " (radar run by MANTIS)" or ""))
				end
			elseif site then
				list[index] = site -- wiped out and not replaced: kept until the side can pay
			end
		end
	end
	S.touch()
	if not M.ticking then
		M.ticking = true
		D.every("mobile SAMs", c.tickSeconds, M.tick)
	end
end

-- A vehicle died (rc_events): it stays dead over restarts.
function M.markDead(name)
	local side, index, slot = string.match(tostring(name), "^RC|M|(%a+)|(%d+)|(%d+)$")
	local list = side and S.mobileSams and S.mobileSams[side]
	local site = list and list[tonumber(index)]
	if site and not site.dead[slot] then
		site.dead[slot] = true
		M.stats.lost = M.stats.lost + 1
		S.touch()
		if aliveCount(site) == 0 then
			D.log(string.format("mobile SAM: %s site %s destroyed", side, index))
		end
	end
	return site ~= nil
end
