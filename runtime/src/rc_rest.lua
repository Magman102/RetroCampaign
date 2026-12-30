-- rc_rest: ground units with nothing to do switch their AI off.
--
-- Owner's dedicated server, LAG_TEST_3 (2026-12-28, The Ramtha Line, about 700 ground
-- units): 15 AI aircraft in the air took the server to 14 fps. The same units with their AI
-- off and 13 aircraft up: 47 fps. The units with their AI on and no aircraft: 49 fps. A third
-- of the units were tanks and APCs parked at their bases, which the unit cap cannot take away
-- near a front.
-- LAG_TEST_4 (same day, this file at work, about 310 units at rest): resting is worth 0.04 to
-- 0.09 of the server's time, 3 to 7 fps at 40. The front lines and their shooting cost more.
--
-- A resting group stands where it stands: visible, a target, scored as ever. It rests while
-- none of this holds (and has not for lingerSeconds):
--   it was hit less than hitSeconds ago
--   an enemy ground group is within groundKm
--   an enemy player's aircraft is within playerKm
--   an enemy aircraft is within its reach + airMarginKm (anti-aircraft guns only)
--   the campaign moves it (rc_defense)
-- Never resting: the front lines, convoys, batteries and all else of rc_ground; ships; early
-- warning radars, and sites that reach farther than maxReachKm or that the radar network runs
-- (MANTIS names, RC|SAM|).
--
-- Raw API: Controller.setOnOff (ground and ship groups; works both ways on the owner's
-- server), coalition.getGroups, Unit.getPlayerName.

RC.rest = {}
local R = RC.rest
local D = RC.dcs
local S = RC.state

R.groups = {} -- resting: group name -> { n = units, at = the spawnedAt it was put to rest with }
R.awakeUntil = {} -- group name -> time (hits, lingering)
R.guardPos = {} -- guard group name -> where it stands
R.stats = { rested = 0, woken = 0 }

local function cfg()
	return RC.config.rest or {}
end

function R.enabled()
	return cfg().enabled == true and S.data ~= nil and coalition ~= nil and coalition.getGroups ~= nil
end

local function switch(name, on)
	local ok, group = pcall(Group.getByName, name)
	if not ok or not group or not group:isExist() then
		return false
	end
	return (D.try("AI on/off " .. name, function()
		group:getController():setOnOff(on)
	end))
end

function R.isResting(name)
	return R.groups[name] ~= nil
end

function R.units()
	local n = 0
	for _, r in pairs(R.groups) do
		n = n + r.n
	end
	return n
end

-- On again, for `seconds` at least.
function R.wake(name, seconds)
	if seconds then
		R.awakeUntil[name] = math.max(R.awakeUntil[name] or 0, D.now() + seconds)
	end
	if not R.groups[name] then
		return false
	end
	R.groups[name] = nil
	R.stats.woken = R.stats.woken + 1
	return switch(name, true)
end

-- The groups that may rest: { name, side, x, y, reach (m; nil: no anti-aircraft guns), n, at }.
function R.candidates()
	local c, out = cfg(), {}
	local moving = RC.defense and RC.defense.moving or {}
	for _, objective in ipairs(S.objectiveList or {}) do
		if not objective.virtual and (objective.owner == "blue" or objective.owner == "red")
			and objective.kind ~= "ewr" and not moving[objective.id] then
			local ad = objective.kind == "sam"
			for _, group in ipairs(objective.groups) do
				if group.spawned and not (ad and string.sub(group.name, 1, 7) == "RC|SAM|") then
					local n, ship = 0, false
					for _, unit in ipairs(group.units) do
						if unit.alive and unit.kind == "vehicle" and not unit.logistics then
							n = n + 1
						end
						ship = ship or unit.kind == "ship"
					end
					local reach = ad and ((group.src and group.src.threatRange) or (objective.src and objective.src.threatRange) or 0) or nil
					if n > 0 and not ship and (reach or 0) <= (c.maxReachKm or 15) * 1000 then
						out[#out + 1] = { name = group.name, side = objective.owner, x = objective.pos.x, y = objective.pos.y,
							reach = reach, n = n, at = group.spawnedAt or 0 }
					end
				end
				-- The site's trucks, a DCS group of their own: they never fight.
				if c.trucks and group.logSpawned then
					local n = 0
					for _, unit in ipairs(group.units) do
						n = n + ((unit.alive and unit.logistics) and 1 or 0)
					end
					if n > 0 then
						out[#out + 1] = { name = RC.world.logName(group), side = objective.owner, x = objective.pos.x, y = objective.pos.y,
							n = n, at = group.logSpawnedAt or 0 }
					end
				end
			end
		end
	end
	for siteId, name in pairs(RC.guards and RC.guards.live or {}) do
		local fit = S.dress and S.dress[siteId]
		local pos = R.guardPos[name] or RC.ground.groupPosition(name)
		R.guardPos[name] = pos
		local side = pos and fit and fit.guard and fit.guard.side
		if side == "blue" or side == "red" then
			out[#out + 1] = { name = name, side = side, x = pos.x, y = pos.y, reach = (c.guardReachKm or 12) * 1000,
				n = 1, at = 0 }
		end
	end
	return out
end

-- Everything that wakes them, by the side it belongs to: ground = { x, y }, air = { x, y, player }.
-- (The ground groups are read every groundSeconds only: they are many, and slow.)
R.ground = { at = nil }

function R.threats()
	local out, now = {}, D.now()
	local fresh = not R.ground.at or now - R.ground.at >= (cfg().groundSeconds or 30)
	if fresh then
		R.ground = { at = now }
	end
	for _, side in ipairs({ "blue", "red" }) do
		local id = D.sideId(side)
		R.ground[side] = R.ground[side] or {}
		local t = { ground = R.ground[side], air = {} }
		out[side] = t
		for _, group in ipairs(fresh and coalition.getGroups(id, Group.Category.GROUND) or {}) do
			local unit = group:isExist() and (group:getUnits() or {})[1]
			if unit and not (unit.isActive and not unit:isActive()) then
				local p = unit:getPoint()
				t.ground[#t.ground + 1] = { p.x, p.z }
			end
		end
		for _, category in ipairs({ Group.Category.AIRPLANE, Group.Category.HELICOPTER }) do
			for _, group in ipairs(coalition.getGroups(id, category) or {}) do
				for _, unit in ipairs(group:isExist() and group:getUnits() or {}) do
					if unit:inAir() and not (unit.isActive and not unit:isActive()) then
						local p = unit:getPoint()
						t.air[#t.air + 1] = { p.x, p.z, unit.getPlayerName and unit:getPlayerName() and true or false }
					end
				end
			end
		end
	end
	return out
end

local function near(list, x, y, km, playersOnly)
	local r2 = km * km * 1e6
	for i = 1, #list do
		local p = list[i]
		if not playersOnly or p[3] then
			local dx, dy = p[1] - x, p[2] - y
			if dx * dx + dy * dy <= r2 then
				return true
			end
		end
	end
	return false
end

-- Has this group something to do?
function R.needed(g, threats)
	local c = cfg()
	local enemy = threats[g.side == "blue" and "red" or "blue"]
	return near(enemy.ground, g.x, g.y, c.groundKm or 10)
		or near(enemy.air, g.x, g.y, c.playerKm or 15, true)
		or (g.reach ~= nil and near(enemy.air, g.x, g.y, g.reach / 1000 + (c.airMarginKm or 15)))
end

function R.tick()
	if not R.enabled() then
		return
	end
	local c, now = cfg(), D.now()
	local threats, seen, put = R.threats(), {}, 0
	for _, g in ipairs(R.candidates()) do
		seen[g.name] = true
		local resting = R.groups[g.name]
		if resting and resting.at ~= g.at then
			R.groups[g.name], resting = nil, nil -- (spawned anew since: its AI is on)
		end
		if R.needed(g, threats) then
			R.wake(g.name, c.lingerSeconds or 120)
		elseif resting then
			resting.n = g.n
		elseif now >= (R.awakeUntil[g.name] or 0) and put < (c.perCheck or 10) and switch(g.name, false) then
			R.groups[g.name] = { n = g.n, at = g.at }
			R.stats.rested = R.stats.rested + 1
			put = put + 1
		end
	end
	local gone = {}
	for name in pairs(R.groups) do
		if not seen[name] then
			gone[#gone + 1] = name -- (dead, culled, captured, or on the move)
		end
	end
	for _, name in ipairs(gone) do
		R.wake(name)
	end
end

function R.summary()
	local n = 0
	for _ in pairs(R.groups) do
		n = n + 1
	end
	return string.format("rest: %d groups (%d units) with nothing to do have their AI off; %d times put to rest, %d woken",
		n, R.units(), R.stats.rested, R.stats.woken)
end

function R.start()
	if not R.enabled() then
		return
	end
	-- A hit wakes the whole group at once.
	world.addEventHandler({ onEvent = function(_, event)
		if event.id ~= world.event.S_EVENT_HIT or not event.target or next(R.groups) == nil then
			return
		end
		local ok, name = pcall(function()
			return event.target:getGroup():getName()
		end)
		if ok and name and R.groups[name] then
			R.wake(name, cfg().hitSeconds or 600)
		end
	end })
	D.every("rest", cfg().checkSeconds or 10, R.tick)
	D.every("rest log", 600, function()
		D.log(R.summary())
	end)
end
