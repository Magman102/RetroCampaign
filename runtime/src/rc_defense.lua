-- rc_defense: each side looks after its own air defences (plan.md section 11,
-- PositionAirDefenses; Retribution itself never repairs or moves a site).
--
--   Repair    A damaged SAM, AAA or EWR site that has been left alone for a while
--             gets dead vehicles back if its base is still held and supplied: a
--             few per hour (capacity builds up with time), paid from the budget
--             when there is money. The group is spawned again.
--   Scoot     A mobile site that lost a unit moves a few kilometres.
--   Re-site   A mobile site standing at a base without a front moves to where
--             cover is missing: behind a front, or to a held base (a captured one
--             above all) that has no live air defence. It drives there by road.
--
-- "Mobile" = every living vehicle of the site is a self-propelled system or a
-- truck (defense.resite.mobileTypes); S-300, Patriot, NASAMS, emplacements and EWRs stay.
-- A site keeps its base (objective.cp) when it moves; if that base falls, the site
-- is removed with it, as before.
-- Positions are saved (S.unitPos, S.objectivePos), so a moved site is where it was
-- left after a restart. MANTIS finds groups by name, which does not change.
--
-- Raw DCS only: Group.getByName, getUnits, getPoint, controller:setTask (through
-- rc_ground's route helper). Repairs and scoots have run in DCS; re-siting has not.
-- Cost: one pass over the air-defence objectives (about 140 on Black Sea) every
-- defense.checkSeconds; unit position reads only for the few sites on the move.

RC.defense = {}
local X = RC.defense
local D = RC.dcs
local S = RC.state
local T = RC.theater

X.lastHit = {} -- objective id -> time one of its units died
X.credit = {} -- side -> repair capacity saved up (vehicles)
X.moving = {} -- objective id -> { dest = {x, y}, since = time, why = text }
X.stats = { repaired = 0, scoots = 0, resites = 0, arrived = 0 }
X.random = math.random

local function cfg()
	return RC.config.defense
end

local function isAirDefence(objective)
	return objective.kind == "sam" or objective.kind == "ewr"
end

local function counts(objective)
	local alive, dead = 0, 0
	for _, group in ipairs(objective.groups) do
		for _, unit in ipairs(group.units) do
			if unit.kind == "vehicle" then
				if unit.alive then
					alive = alive + 1
				else
					dead = dead + 1
				end
			end
		end
	end
	return alive, dead
end

-- Called by rc_events for every campaign unit that died.
function X.noteLoss(entry)
	if entry and entry.objective and isAirDefence(entry.objective) then
		X.lastHit[entry.objective.id] = D.now()
	end
end

function X.isMobile(objective)
	if objective.kind ~= "sam" then
		return false
	end
	local task = objective.src.task
	if not (task == "SHORAD" or task == "AAA" or task == "MERAD") then
		return false
	end
	local any = false
	for _, group in ipairs(objective.groups) do
		for _, unit in ipairs(group.units) do
			if unit.alive then
				if unit.kind ~= "vehicle" then
					return false
				end
				local ok = false
				for _, pattern in ipairs(cfg().resite.mobileTypes) do
					if string.find(unit.type, pattern, 1, true) then
						ok = true
						break
					end
				end
				if not ok then
					return false
				end
				any = true
			end
		end
	end
	return any
end

---------------------------------------------------------------------------
-- Repair
---------------------------------------------------------------------------

function X.alive(objective)
	return (counts(objective)) > 0
end

-- A repair convoy reached `objective` (rc_ground): its dead vehicles come back, paid
-- from the budget if there is money. Returns how many.
function X.repairArrived(objective, side)
	local c = cfg().repair
	local fixed = 0
	for _, group in ipairs(objective.groups) do
		for _, unit in ipairs(group.units) do
			if unit.kind == "vehicle" and not unit.alive then
				unit.alive = true
				S.aliveChanged()
				S.budget[side] = math.max(0, (S.budget[side] or 0) - c.costPerUnit)
				fixed = fixed + 1
			end
		end
	end
	if fixed > 0 then
		D.try("respawn " .. objective.name, RC.world.respawn, objective)
		X.stats.repaired = X.stats.repaired + fixed
		X.stats.byConvoy = (X.stats.byConvoy or 0) + fixed
		S.touch()
		RC.commander.requestPlan()
	end
	return fixed
end

-- Repairs by convoy: damaged sites above minAlive get a convoy from their base.
function X.repairByConvoy(side)
	local c = cfg().repair
	local now = D.now()
	local running = #RC.ground.repairConvoys(side)
	local sent = 0
	for _, objective in ipairs(S.objectiveList) do
		if running >= c.maxConvoysPerSide then
			break
		end
		local base = S.cps[objective.cp]
		if objective.owner == side and isAirDefence(objective) and base and base.owner == side
			and not X.moving[objective.id] and not RC.ground.repairConvoyFor(objective.id)
			and now - (X.lastHit[objective.id] or -1e9) >= c.quietSeconds
			and (not RC.logistics.enabled() or RC.logistics.level(base) >= c.minSupply) then
			local alive, dead = counts(objective)
			if dead > 0 and alive / (alive + dead) > c.minAlive then
				if RC.ground.sendRepairConvoy(base, objective, dead) then
					running, sent = running + 1, sent + 1
				end
			end
		end
	end
	return sent
end

function X.repair(side)
	local c = cfg().repair
	if not c.enabled then
		return 0
	end
	if c.byConvoy and RC.config.ground.convoys and RC.ground.sendRepairConvoy then
		return X.repairByConvoy(side)
	end
	local now = D.now()
	-- Repair capacity builds up with time (spare vehicles and crews), so a side
	-- whose budget is spent on procurement still mends its sites, only slowly.
	X.credit[side] = math.min(c.maxCredit, (X.credit[side] or 0) + c.unitsPerHour * cfg().checkSeconds / 3600)
	local left = math.min(c.unitsPerCycle, math.floor(X.credit[side]))
	local done = 0
	-- Sites at the commander's priority bases (main effort, defensive plan) first.
	local order = {}
	for i, objective in ipairs(S.objectiveList) do
		if objective.owner == side and isAirDefence(objective) then
			order[#order + 1] = { objective = objective, p = RC.commander.supplyPriority(S.cps[objective.cp]), i = i }
		end
	end
	table.sort(order, function(a, b)
		if a.p ~= b.p then
			return a.p > b.p
		end
		return a.i < b.i
	end)
	for _, entry in ipairs(order) do
		local objective = entry.objective
		if left <= 0 then
			break
		end
		local base = S.cps[objective.cp]
		if objective.owner == side and isAirDefence(objective) and base and base.owner == side
			and not X.moving[objective.id]
			and now - (X.lastHit[objective.id] or -1e9) >= c.quietSeconds
			and (not RC.logistics.enabled() or RC.logistics.level(base) >= c.minSupply) then
			local _, dead = counts(objective)
			if dead > 0 then
				local fixed = 0
				for _, group in ipairs(objective.groups) do
					for _, unit in ipairs(group.units) do
						if left > 0 and unit.kind == "vehicle" and not unit.alive then
							unit.alive = true
							S.aliveChanged()
							X.credit[side] = X.credit[side] - 1
							S.budget[side] = math.max(0, (S.budget[side] or 0) - c.costPerUnit) -- paid if there is money
							left = left - 1
							fixed = fixed + 1
						end
					end
				end
				if fixed > 0 then
					done = done + fixed
					D.try("respawn " .. objective.name, RC.world.respawn, objective)
					D.log(string.format("defense: %s repairs %s (%s): %d vehicles back, budget %.0f",
						side, objective.name, tostring(objective.src.task), fixed, S.budget[side]))
				end
			end
		end
	end
	if done > 0 then
		X.stats.repaired = X.stats.repaired + done
		S.touch()
		RC.commander.requestPlan()
	end
	return done
end

---------------------------------------------------------------------------
-- Moving a site
---------------------------------------------------------------------------

local function leadPoint(objective)
	for _, group in ipairs(objective.groups) do
		local p = group.spawned and RC.ground.groupPosition(group.name)
		if p then
			return p
		end
	end
	return nil
end

-- Writes where the site's living units stand into the saved state.
function X.syncPositions(objective)
	local lead = nil
	for _, group in ipairs(objective.groups) do
		for _, unit in ipairs(group.units) do
			if unit.alive and unit.kind == "vehicle" and unit.name then
				local ok, live = pcall(Unit.getByName, unit.name)
				if ok and live and live:isExist() then
					local p = live:getPoint()
					S.unitPos[unit.id] = { x = p.x, y = p.z }
					lead = lead or S.unitPos[unit.id]
				end
			end
		end
	end
	if lead then
		objective.pos = { x = lead.x, y = lead.y }
		S.objectivePos[objective.id] = objective.pos
		S.touch()
	end
	return lead
end

local function move(objective, dest, byRoad, why)
	local speed = cfg().resite.speed
	local started = 0
	local index = 0
	for _, group in ipairs(objective.groups) do
		local from = group.spawned and RC.ground.groupPosition(group.name)
		if from then
			local to = { x = dest.x + index * 120, y = dest.y + index * 120 }
			index = index + 1
			local points = { RC.ground.waypoint(from, speed, "Off Road") }
			if byRoad then
				points[#points + 1] = RC.ground.waypoint(from, speed, "On Road")
				points[#points + 1] = RC.ground.waypoint(to, speed, "On Road")
			end
			points[#points + 1] = RC.ground.waypoint(to, speed, "Off Road")
			if RC.ground.route(group.name, points) then
				started = started + 1
			end
		end
	end
	if started == 0 then
		return false
	end
	X.moving[objective.id] = { dest = dest, since = D.now(), why = why }
	-- The commander and the map see the site at its destination from now on.
	objective.pos = { x = dest.x, y = dest.y }
	S.objectivePos[objective.id] = objective.pos
	S.touch()
	return true
end

-- Sites on the move: record where they are; finished when the lead vehicle is there.
function X.track()
	local c = cfg().resite
	for id, m in pairs(X.moving) do
		local objective = S.objectives[id]
		local alive = objective and (counts(objective)) or 0
		if not objective or alive == 0 then
			X.moving[id] = nil
		else
			local lead = leadPoint(objective)
			local arrived = lead and T.distance(lead, m.dest) <= c.arriveRadius
			if arrived or D.now() - m.since >= c.timeout then
				X.syncPositions(objective)
				X.moving[id] = nil
				X.stats.arrived = X.stats.arrived + 1
				D.log(string.format("defense: %s %s (%s)", objective.name,
					arrived and "is in its new position" or "stops where it is", m.why))
				RC.commander.requestPlan()
			else
				X.syncPositions(objective)
				objective.pos = { x = m.dest.x, y = m.dest.y } -- still planned as being there
				S.objectivePos[id] = objective.pos
			end
		end
	end
end

local function movingCount(side)
	local n = 0
	for id in pairs(X.moving) do
		local objective = S.objectives[id]
		if objective and objective.owner == side then
			n = n + 1
		end
	end
	return n
end

-- A mobile site that was hit moves a few kilometres.
function X.scoot(side)
	local c = cfg().resite
	local now = D.now()
	local moved = 0
	for _, objective in ipairs(S.objectiveList) do
		local hit = X.lastHit[objective.id]
		if objective.owner == side and hit and not objective.virtual and now - hit <= c.scootWindow and not X.moving[objective.id]
			and (objective.scootedAt or -1e9) < hit and X.isMobile(objective) and movingCount(side) < c.maxMoving then
			local from = leadPoint(objective) or objective.pos
			for _ = 1, 6 do
				local angle = X.random() * 2 * math.pi
				local d = c.scootDistance[1] + X.random() * (c.scootDistance[2] - c.scootDistance[1])
				local p, ok = RC.ground.groundPoint({ x = from.x + math.cos(angle) * d, y = from.y + math.sin(angle) * d })
				if ok and move(objective, p, false, "moved after being hit") then
					objective.scootedAt = now
					moved = moved + 1
					X.stats.scoots = X.stats.scoots + 1
					D.log(string.format("defense: %s (%s) changes position after being hit", objective.name, side))
					break
				end
			end
		end
	end
	return moved
end

-- Live air-defence sites of `side` within `radius` of `pos` (sites on their way count).
local function coverAt(side, pos, radius)
	local n = 0
	for _, objective in ipairs(S.objectiveList) do
		if objective.owner == side and objective.kind == "sam" and T.distance(objective.pos, pos) <= radius
			and (counts(objective)) > 0 then
			n = n + 1
		end
	end
	return n
end

-- Places that lack cover, most urgent first: { pos, name, urgency }.
function X.needs(side)
	local c = cfg().resite
	local out = {}
	for _, cp in ipairs(T.cpsOf(side)) do
		if cp.type == "airbase" or cp.type == "fob" then
			-- The commander's priority bases (main effort, defensive plan) are covered first.
			local priority = (RC.commander.supplyPriority(cp) - 1) * 2
			for _, enemy in ipairs(T.frontEnemies(cp)) do
				local line = RC.ground.linePosition(cp, enemy)
				local dx, dy = cp.pos.x - line.x, cp.pos.y - line.y
				local len = math.sqrt(dx * dx + dy * dy)
				if len > 1 then
					local back = math.min(len * 0.8, c.behindFront[1] + X.random() * (c.behindFront[2] - c.behindFront[1]))
					local p = { x = line.x + dx / len * back, y = line.y + dy / len * back }
					if coverAt(side, p, c.coverRadius) == 0 then
						out[#out + 1] = { pos = p, cp = cp, name = "the " .. cp.name .. " front", urgency = 2 + priority }
					end
				end
			end
			if coverAt(side, cp.pos, c.coverRadius) == 0 then
				out[#out + 1] = { pos = cp.pos, cp = cp, name = cp.name, urgency = (cp.securing and 3 or 1) + priority }
			end
		end
	end
	table.sort(out, function(a, b)
		if a.urgency ~= b.urgency then
			return a.urgency > b.urgency
		end
		return a.name < b.name
	end)
	return out
end

function X.resite(side)
	local c = cfg().resite
	if not c.forward or movingCount(side) >= c.maxMoving then
		return 0
	end
	local needs = X.needs(side)
	if #needs == 0 then
		return 0
	end
	local now = D.now()
	local need = needs[1]
	-- Commander EXT task PositionAirDefenses (plan 11, B11): the precondition is that a
	-- donor exists (found below and kept in the task state), the execute moves it.
	local H = RC.htn
	local state = H.state({ result = 0 })
	H.run(H.compound("PositionAirDefenses", function()
		return { { H.primitive("ResiteAirDefense", function(s)
			s.best, s.bestD = X.findDonor(side, need, now, c)
			return s.best ~= nil
		end, nil, function(s)
			s.result = X.moveDonor(side, need, now, s.best, s.bestD)
		end) } }
	end), state)
	return state.result
end

-- Donor: the nearest mobile site at a base without a front that leaves cover behind.
-- With a road network it must reach the place over its own side's open roads
-- (rc_graph), and "nearest" is by road.
function X.findDonor(side, need, now, c)
	local roads = need.cp and RC.graph.hasRoads(side)
	local best, bestD = nil, c.maxDistance
	for _, objective in ipairs(S.objectiveList) do
		local base = S.cps[objective.cp]
		if objective.owner == side and base and base.owner == side and not T.hasActiveFront(base)
			and not base.securing and not X.moving[objective.id] and not objective.resitedAt and not objective.virtual
			and now - (X.lastHit[objective.id] or -1e9) >= c.scootWindow and X.isMobile(objective) then
			local d = T.distance(objective.pos, need.pos)
			local rank = d
			if roads and d > c.coverRadius then
				local _, cost = RC.graph.path(base, need.cp)
				rank = cost and (cost + T.distance(objective.pos, base.pos)) or nil
			end
			if rank and d > c.coverRadius and d < c.maxDistance and rank < bestD and coverAt(side, objective.pos, c.coverRadius) >= 2 then
				best, bestD = objective, rank
			end
		end
	end
	return best, bestD
end

function X.moveDonor(side, need, now, best, bestD)
	local at = { x = need.pos.x + (X.random() - 0.5) * 3000, y = need.pos.y + (X.random() - 0.5) * 3000 }
	local p, ok = RC.ground.groundPoint(at)
	if not ok or not move(best, p, true, "re-sited to cover " .. need.name) then
		return 0
	end
	best.resitedAt = now
	X.stats.resites = X.stats.resites + 1
	D.log(string.format("defense: %s moves %s (%s) %.0f km to cover %s", side, best.name,
		tostring(best.src.task), bestD / 1000, need.name))
	RC.commander.requestPlan()
	return 1
end

function X.tick()
	X.track()
	for _, side in ipairs({ "blue", "red" }) do
		D.try("defense repair " .. side, X.repair, side)
		if cfg().resite.enabled then
			D.try("defense scoot " .. side, X.scoot, side)
			D.try("defense resite " .. side, X.resite, side)
		end
	end
end

function X.describe()
	local s = X.stats
	return string.format("defense: %d vehicles repaired (%d by convoy), %d scoots, %d re-sites (%d arrived)", s.repaired, s.byConvoy or 0, s.scoots, s.resites, s.arrived)
end

function X.start()
	if not cfg().enabled then
		D.log("defense: switched off in the config")
		return
	end
	D.every("defense", cfg().checkSeconds, X.tick)
end
