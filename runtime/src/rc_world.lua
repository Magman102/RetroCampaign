-- rc_world: puts the campaign's ground objectives into DCS (Phase 1: the whole
-- turn-zero world; the spawn bubble of plan section 14 replaces this in Phase 6).
--
-- Raw API only: coalition.addGroup / coalition.addStaticObject. Groups that the .miz
-- already contains (carriers, LHAs) are adopted by name, never spawned twice.
-- Cost: a one-off queue, spawnGroupsPerTick objects every spawnTickSeconds, then the
-- timer stops. Nothing recurring.

RC.world = {}
local W = RC.world
local D = RC.dcs
local S = RC.state

W.queue = {}
W.stats = { groups = 0, statics = 0, adopted = 0, failed = 0, skippedDead = 0, scenery = 0, units = 0, wrecks = 0, reconciled = 0 }
W.done = false
-- Static name -> its life just after it was spawned (or adopted). A capture hands
-- over only the buildings that still have it (W.changeHands).
W.life0 = {}

local RAD = math.pi / 180

local function unitEntry(unit)
	local p = unit.src.pos
	local moved = S.unitPos[unit.id] -- a re-sited air defence unit
	return {
		name = unit.name,
		type = unit.type,
		x = moved and moved.x or p.x,
		y = moved and moved.y or p.y,
		heading = (p.heading or 0) * RAD,
		skill = RC.config.groundSkill,
		playerCanDrive = false,
	}
end

---------------------------------------------------------------------------
-- Levels of detail (cull.lod; docs/research/sam-culling-fps.md). A SAM or EWR site
-- is asleep, at its core, or full:
--   * core: the groups that can reach the player in the air it is live for (each
--     group's own threatRange + samMarginNm), or every fighting group of a front site
--     while the world is over its unit budget (W.cull.holdExtras);
--   * full: also its extras: its logistics trucks (a DCS group of their own named
--     RC|LOG|..., never RC|SAM|: MANTIS takes its SAM groups by that prefix), its
--     point defence, its dressing kit and its guards. Within playerRangeNm of a
--     player, at a front, or pinned.
-- MANTIS knows a site by its group name (MANTIS:_GetSAMRange), so a site without its
-- trucks or point defence is the same site to it; a group spawned later joins its
-- dynamic set on the birth event. Parts: group.spawned (the group itself, its ships
-- and statics), group.logSpawned (its trucks); group.queued / logQueued while waiting
-- in the wake queue. objective.extrasHeld: trucks, kit and guards are held back.
---------------------------------------------------------------------------

local FULL = { full = true }
W.FULL = FULL

local function lodFor(objective)
	return S.hasDetailLevels(objective.kind)
end
W.hasDetailLevels = lodFor

-- The DCS group of a site group's trucks: "RC|SAM|8|SA-11" -> "RC|LOG|8|SA-11".
function W.logName(group)
	local rest = string.match(tostring(group.name), "^RC|[^|]*|(.*)$")
	return "RC|LOG|" .. (rest or tostring(group.name))
end

local function wantsMain(want, index)
	return want ~= nil and (want.full or want.groups[index] == true)
end

local function wantsLog(want)
	return want ~= nil and want.full == true
end

local function groupIndex(objective, group)
	for gi, g in ipairs(objective.groups) do
		if g == group then
			return gi
		end
	end
	return nil
end

-- SAM and EWR sites face the enemy (owner, map test 2026-11-28): every unit's heading
-- is turned by the same angle, so the site's mean heading points at the nearest base
-- the other side holds (RC.theater.threatHeading), as the front stands when the site
-- spawns. Positions stay as laid out; units the data marks fixedHdg keep theirs. A
-- layout with no clear facing (launchers in a ring) is left as it is.
local FACING = { sam = true, ewr = true }
local function faceEnemy(job, units)
	local o = job.objective
	if not (o and FACING[o.kind] and job.category == Group.Category.GROUND and #units > 0
		and RC.config.faceEnemy ~= false) then
		return
	end
	local cx, cy, sx, sy, n = 0, 0, 0, 0, 0
	for i, u in ipairs(units) do
		cx, cy = cx + u.x, cy + u.y
		if not (job.units[i].src and job.units[i].src.fixedHdg) then
			sx, sy, n = sx + math.sin(u.heading), sy + math.cos(u.heading), n + 1
		end
	end
	if n == 0 or (sx * sx + sy * sy) < (0.3 * n) * (0.3 * n) then
		return
	end
	local want = RC.theater.threatHeading({ x = cx / #units, y = cy / #units }, o.owner)
	if not want then
		return
	end
	local delta = want - math.atan2(sx, sy)
	for i, u in ipairs(units) do
		if not (job.units[i].src and job.units[i].src.fixedHdg) then
			u.heading = (u.heading + delta) % (2 * math.pi)
		end
	end
	W.stats.faced = (W.stats.faced or 0) + 1
end
W.faceEnemy = faceEnemy

local function spawnGroup(job)
	local units = {}
	for i, unit in ipairs(job.units) do
		units[i] = unitEntry(unit)
	end
	faceEnemy(job, units)
	local groupData = {
		name = job.name,
		task = "Ground Nothing",
		start_time = 0,
		visible = false,
		hidden = false,
		taskSelected = true,
		x = units[1].x,
		y = units[1].y,
		route = {},
		tasks = {},
		units = units,
	}
	if job.category == Group.Category.SHIP then
		groupData.task = nil
		groupData.taskSelected = nil
	end
	return D.addGroup(job.countryId, job.category, groupData)
end

local function spawnStatic(job)
	local unit = job.units[1]
	local p = unit.src.pos
	local info = S.data.unitTypes.static[unit.type] or {}
	return D.addStatic(job.countryId, {
		name = unit.name,
		type = unit.type,
		x = p.x,
		y = p.y,
		heading = (p.heading or 0) * RAD,
		category = info.category or "Fortifications",
		shape_name = info.shapeName,
		rate = info.rate,
		dead = job.dead or false,
	})
end

local function lifeOf(static)
	if not (static and static.getLife) then
		return nil
	end
	local ok, life = pcall(static.getLife, static)
	return ok and type(life) == "number" and life or nil
end

local function noteLife(name)
	local ok, static = pcall(StaticObject.getByName, name)
	W.life0[name] = ok and lifeOf(static) or nil
end

local function runJob(job)
	local stats = W.stats
	if job.part == "log" then
		job.group.logQueued = nil
	else
		job.group.queued = nil
	end
	if job.kind == "static" then
		if D.staticExists(job.name) then
			stats.adopted = stats.adopted + 1
			noteLife(job.name)
		elseif spawnStatic(job) then
			if job.dead then
				stats.wrecks = stats.wrecks + 1
				return -- a wreck is scenery, not a living campaign unit
			end
			noteLife(job.name)
			stats.statics = stats.statics + 1
			stats.units = stats.units + 1
		else
			stats.failed = stats.failed + 1
			return
		end
	else
		if job.force then
			-- Repair: adding a group under an existing name replaces it (DCS).
			if not spawnGroup(job) then
				stats.failed = stats.failed + 1
				return
			end
			stats.respawned = (stats.respawned or 0) + 1
		elseif D.groupExists(job.name) then
			stats.adopted = stats.adopted + 1
		elseif spawnGroup(job) then
			stats.groups = stats.groups + 1
			stats.units = stats.units + #job.units
		else
			stats.failed = stats.failed + 1
			return
		end
	end
	if job.part == "log" then
		job.group.logSpawned = true
		job.group.logSpawnedAt = D.now()
		local lod = RC.config.cull.lod
		if lod and lod.trucksAiOff then
			-- (DCS docs: Controller.setOnOff works for ground and ship groups only)
			local ok, live = pcall(Group.getByName, job.name)
			local controller = ok and live and live:getController()
			if controller and controller.setOnOff and D.try("trucks AI off " .. job.name, controller.setOnOff, controller, false) then
				stats.trucksOff = (stats.trucksOff or 0) + 1
			end
		end
		return
	end
	S.setGroupSpawned(job.group, true)
	job.group.spawnedAt = D.now()
	if job.kind == "group" and job.category == Group.Category.SHIP then
		local side = RC.dcs.sideName(coalition.getCountryCoalition and coalition.getCountryCoalition(job.countryId) or -1)
		side = job.side or side
		if RC.config.ships.airTargetsOnly[side] then
			if D.setGroupOption(job.name, 28, 1) then -- engage air units only
				stats.shipsRestricted = (stats.shipsRestricted or 0) + 1
			end
		end
	end
end

-- Builds the spawn jobs for one objective. A Retribution group may mix vehicles,
-- ships and statics; DCS needs one group per category and one object per static.
-- `want`: the parts to build (nil: the whole objective, W.FULL). `missingOnly`: only
-- the parts that are neither in DCS nor waiting in the wake queue.
function W.jobsFor(objective, out, want, missingOnly)
	local countryId = S.countryId(objective.owner)
	if not countryId then
		return -- neutral objectives have no country to spawn under
	end
	want = want or FULL
	for gi, group in ipairs(objective.groups) do
		local main = wantsMain(want, gi) and not (missingOnly and (group.spawned or group.queued))
		local log = wantsLog(want) and not (missingOnly and (group.logSpawned or group.logQueued))
		local vehicles, ships, trucks = {}, {}, {}
		for _, unit in ipairs(group.units) do
			if unit.logistics then
				if log and unit.alive then
					trucks[#trucks + 1] = unit
				end
			elseif not main then
				-- (another part of the site: not now)
			elseif unit.kind == "scenery" then
				W.stats.scenery = W.stats.scenery + 1
			elseif not unit.alive then
				W.stats.skippedDead = W.stats.skippedDead + 1
				if unit.kind == "static" and RC.config.spawnDeadStatics then
					out[#out + 1] = { kind = "static", name = unit.name, units = { unit }, group = group, countryId = countryId,
						dead = true, objective = objective, part = "main" }
				end
			elseif unit.kind == "static" then
				out[#out + 1] = { kind = "static", name = unit.name, units = { unit }, group = group, countryId = countryId,
					objective = objective, part = "main" }
			elseif unit.kind == "ship" then
				ships[#ships + 1] = unit
			else
				vehicles[#vehicles + 1] = unit
			end
		end
		if #vehicles > 0 then
			out[#out + 1] = {
				kind = "group", category = Group.Category.GROUND, name = group.name,
				units = vehicles, group = group, countryId = countryId, objective = objective, part = "main",
			}
		end
		if #ships > 0 then
			out[#out + 1] = {
				kind = "group", category = Group.Category.SHIP, side = objective.owner,
				name = (#vehicles > 0) and (group.name .. "|S") or group.name,
				units = ships, group = group, countryId = countryId, objective = objective, part = "main",
			}
		end
		if #trucks > 0 then
			out[#out + 1] = {
				kind = "group", category = Group.Category.GROUND, name = W.logName(group),
				units = trucks, group = group, countryId = countryId, objective = objective, part = "log",
			}
		end
	end
end

-- A base changed hands (owner: Noisy Cricket, the factory of a captured base stayed
-- red). A static cannot change its country in DCS, so each living building of the
-- objective that is undamaged (its life as when it was spawned) is removed and
-- spawned again under the new owner's country, in the same place. A damaged one is
-- left as it is, in the old owner's colours, until it is destroyed or the world
-- spawns it again (sleep and wake, a restart: then as the new owner's). An objective
-- that is not spawned (culled) spawns as the new owner's when it is woken.
-- Returns switched, damaged (kept), failed.
function W.changeHands(objective)
	local switched, kept, failed = 0, 0, 0
	if RC.guards then
		D.try("guards capture", RC.guards.ownerChanged, objective) -- the new owner's roll
	end
	if objective.category == "farp" and RC.dress and RC.dress.placeFarpPads then
		D.try("farp pads capture", RC.dress.placeFarpPads, objective) -- the new owner's pads
	end
	local countryId = S.countryId(objective.owner)
	if objective.virtual or not countryId then
		return switched, kept, failed
	end
	for _, group in ipairs(objective.groups) do
		for _, unit in ipairs(group.units) do
			if unit.kind == "static" and unit.alive and unit.name then
				local ok, static = pcall(StaticObject.getByName, unit.name)
				if ok and static and static:isExist() then
					local life, base = lifeOf(static), W.life0[unit.name]
					if life and base and life < base - 0.01 then
						kept = kept + 1
					else
						pcall(static.destroy, static) -- (destroy() raises no death event)
						if spawnStatic({ units = { unit }, countryId = countryId }) then
							noteLife(unit.name)
							switched = switched + 1
						else
							failed = failed + 1
						end
					end
				end
			end
		end
	end
	return switched, kept, failed
end

-- Spawns an objective's vehicle and ship groups again from the state (after a
-- repair): living units only, at their current positions. Returns groups spawned.
function W.respawn(objective)
	if objective.virtual then
		return 0 -- culled: the repair is in the state and shows when it is spawned again
	end
	local jobs = {}
	local live = FULL
	if objective.extrasHeld then
		live = { groups = {} } -- a site at its core: its groups in DCS, no trucks
		for gi, group in ipairs(objective.groups) do
			live.groups[gi] = group.spawned or nil
		end
	end
	W.jobsFor(objective, jobs, live)
	local n = 0
	for _, job in ipairs(jobs) do
		if job.kind == "group" and (job.part ~= "log" or job.group.logSpawned) then
			job.force = true
			local ok, message = pcall(runJob, job)
			if ok then
				n = n + 1
			else
				D.err("world respawn " .. tostring(job.name) .. ": " .. tostring(message))
			end
		end
	end
	return n
end

---------------------------------------------------------------------------
-- Reconcile: a safety net for death events DCS did not deliver. Living units of
-- spawned groups are re-checked in slices; one that no longer exists is marked dead.
-- The first full pass only counts: if many objects look missing, the check itself is
-- wrong for this DCS version, so it switches itself off instead of killing the world.
-- Cost: reconcileUnitsPerSlice lookups every reconcileSeconds (Black Sea: a full pass
-- over ~1050 units takes about 4 minutes).
---------------------------------------------------------------------------

local function existsInDcs(unit)
	local getter = (unit.kind == "static") and StaticObject.getByName or Unit.getByName
	local ok, object = pcall(getter, unit.name)
	if not ok or not object or not object:isExist() then
		return false
	end
	if object.getLife then
		local okLife, life = pcall(object.getLife, object)
		if okLife and life and life < 1 then
			return false
		end
	end
	return true
end

function W.startReconcile()
	local list, groupOf = {}, {}
	for _, objective in ipairs(S.objectiveList) do
		for _, group in ipairs(objective.groups) do
			for _, unit in ipairs(group.units) do
				if unit.alive and unit.name then
					list[#list + 1] = unit
					groupOf[unit] = group
				end
			end
		end
	end
	local cursor, trial, missing = 0, true, 0
	if #list == 0 then
		return
	end
	D.every("reconcile", RC.config.reconcileSeconds, function()
		local last = math.min(#list, cursor + RC.config.reconcileUnitsPerSlice)
		while cursor < last do
			cursor = cursor + 1
			local unit = list[cursor]
			-- Culled groups and held-back trucks (not in DCS), and groups spawned less
			-- than a minute ago, are not checked.
			local group = groupOf[unit]
			local since = unit.logistics and group.logSpawnedAt or group.spawnedAt
			local live = S.partSpawned(group, unit) and D.now() - (since or 0) >= 60
			if live and unit.alive and not existsInDcs(unit) then
				if trial then
					missing = missing + 1
				elseif S.markDead(unit.name) then
					W.stats.reconciled = W.stats.reconciled + 1
					RC.events.deaths = RC.events.deaths + 1
				end
			end
		end
		if cursor >= #list then
			cursor = 0
			if trial then
				trial = false
				if missing > math.max(5, #list * 0.1) then
					D.err("reconcile: " .. missing .. " of " .. #list .. " objects look missing right after spawning; the check is switched off")
					return false
				end
			end
		end
	end)
end

---------------------------------------------------------------------------
-- Culling (plan section 14). See RC.config.cull.
-- Cost: every cull.checkSeconds one pass over the objectives (about 220) against
-- the anchors (fronts, flights, players: tens), plus one position read per flight.
---------------------------------------------------------------------------

local NM = 1852
W.cull = { range = nil, wanted = 0, asleep = 0, woken = 0, slept = 0, trimmed = 0, holdExtras = false }
W.wakeQueue = {}

local function cullable(objective)
	-- Never culled: ships, and buildings (depots, factories, oil: where the supplies
	-- come from; statics cost next to nothing). Convoys, front groups and aircraft
	-- are not objectives and are never touched by culling.
	if objective.kind == "carrier" or objective.kind == "lha" or objective.kind == "ship"
		or objective.kind == "building" then
		return false
	end
	for _, group in ipairs(objective.groups) do
		for _, unit in ipairs(group.units) do
			if unit.kind == "ship" then
				return false
			end
		end
	end
	return true
end

W.cullable = cullable

-- Air defence sites (SAMs and their radars) come first in the unit budget: they keep
-- the full front range (cull.rangeNm) while the other objectives' range shrinks
-- (owner: "prioritizing sam's then the frontlines then objectives"). Their extras
-- (trucks, dressing, guards) still go first when over it.
local function airDefence(objective)
	return objective.kind == "sam" or objective.kind == "ewr"
end
W.airDefence = airDefence

-- Vehicles and ships of an objective that `want` puts in DCS (alive). Buildings are not
-- counted: DCS statics cost next to nothing, and they filled a third of the unit cap.
local function unitsFor(objective, want)
	if not want then
		return 0
	end
	local n = 0
	for gi, group in ipairs(objective.groups) do
		local main, log = wantsMain(want, gi), wantsLog(want)
		for _, unit in ipairs(group.units) do
			if unit.alive and unit.kind ~= "scenery" and unit.kind ~= "static"
				and ((unit.logistics and log) or (not unit.logistics and main)) then
				n = n + 1
			end
		end
	end
	return n
end
W.unitsFor = unitsFor

-- Units of an objective that are in DCS now.
local function liveUnits(objective)
	if objective.virtual then
		return 0
	end
	local n = 0
	for _, group in ipairs(objective.groups) do
		for _, unit in ipairs(group.units) do
			if unit.alive and unit.kind ~= "scenery" and S.partSpawned(group, unit) then
				n = n + 1
			end
		end
	end
	return n
end
W.liveUnits = liveUnits

-- What `want` asks for that is neither in DCS nor waiting to spawn.
local function lacking(objective, want)
	if objective.virtual then
		return true
	end
	if want.full and objective.extrasHeld then
		return true
	end
	for gi, group in ipairs(objective.groups) do
		local main = wantsMain(want, gi) and not (group.spawned or group.queued)
		local log = wantsLog(want) and not (group.logSpawned or group.logQueued)
		if main or log then
			for _, unit in ipairs(group.units) do
				if unit.alive and unit.kind ~= "scenery" and ((unit.logistics and log) or (not unit.logistics and main)) then
					return true
				end
			end
		end
	end
	return false
end

-- Is anything in DCS (or waiting) that `want` does not ask for?
local function excess(objective, want)
	if objective.virtual then
		return false
	end
	if not want then
		return true
	end
	if want.full then
		return false
	end
	if not objective.extrasHeld then
		return true
	end
	for gi, group in ipairs(objective.groups) do
		if group.logSpawned or group.logQueued or ((group.spawned or group.queued) and not wantsMain(want, gi)) then
			return true
		end
	end
	return false
end

-- The culling range around a front: frontfocus.objectiveRangeNm (when set) caps it
-- around a quiet front.
function W.frontRange(range, quiet)
	local cap = quiet and RC.config.frontfocus and RC.config.frontfocus.objectiveRangeNm
	return cap and math.min(range, cap * NM) or range
end

-- Where things are happening: { x, y, r }.
function W.anchors(range)
	local cfg = RC.config.cull
	local list = {}
	for _, cp in ipairs(S.cpList) do
		if cp.owner == "blue" then
			for _, enemy in ipairs(RC.theater.frontEnemies(cp)) do
				local ok, p = pcall(RC.ground.linePosition, cp, enemy)
				if not ok or not p then
					p = { x = (cp.pos.x + enemy.pos.x) / 2, y = (cp.pos.y + enemy.pos.y) / 2 }
				end
				-- A quiet front (rc_frontfocus, no player near): its air defence sites are
				-- at their core (no trucks, dressing or guards: nobody is there to see them).
				local sim = RC.frontfocus and RC.frontfocus.isQuiet(cp, enemy) or nil
				list[#list + 1] = { x = p.x, y = p.y, r = W.frontRange(range, sim), front = true, sim = sim }
			end
		end
	end
	if #list == 0 then
		-- No front: the two closest opposing bases stand in for one.
		local best, a, b = math.huge, nil, nil
		for _, cp in ipairs(S.cpList) do
			for _, other in ipairs(S.cpList) do
				if cp.owner == "blue" and other.owner == "red" then
					local d = RC.theater.distance(cp.pos, other.pos)
					if d < best then
						best, a, b = d, cp, other
					end
				end
			end
		end
		if a then
			list[#list + 1] = { x = (a.pos.x + b.pos.x) / 2, y = (a.pos.y + b.pos.y) / 2, r = range, front = true }
		end
	end
	-- Players only: the enemy air defences that can touch them, and what they can see.
	local air = cfg.aircraftRangeNm * NM
	local lead = cfg.leadSeconds or 0
	if coalition.getPlayers then
		for _, side in ipairs({ coalition.side.BLUE, coalition.side.RED }) do
			local ok, players = pcall(coalition.getPlayers, side)
			if ok and type(players) == "table" then
				for _, unit in ipairs(players) do
					local okP, p = pcall(unit.getPoint, unit)
					if okP and p then
						local sideName = (side == coalition.side.BLUE) and "blue" or "red"
						list[#list + 1] = { x = p.x, y = p.z, r = air, side = sideName, air = true }
						list[#list + 1] = { x = p.x, y = p.z, r = cfg.playerRangeNm * NM, visual = true } -- what he can see
						-- Where he will be leadSeconds ahead: the enemy air defences there
						-- wake before he arrives (a check a minute, then the wake queue).
						local okV, v = false, nil
						if lead > 0 and unit.getVelocity then
							okV, v = pcall(unit.getVelocity, unit)
						end
						if okV and type(v) == "table" and type(v.x) == "number" and type(v.z) == "number"
							and v.x * v.x + v.z * v.z > 900 then -- (over 30 m/s: flying)
							list[#list + 1] = { x = p.x + v.x * lead, y = p.z + v.z * lead, r = air, side = sideName,
								air = true, lead = true }
						end
					end
				end
			end
		end
	end
	-- Player-placed CTLD groups on the attack: the garrison of the base they go for
	-- and the enemy around them are in DCS (rc_ctld attack.wakeRadiusNm).
	if RC.ctld and RC.ctld.anchors then
		pcall(RC.ctld.anchors, list)
	end
	return list
end

-- Objective ids that must be live whatever the distance.
local function pinned()
	local out = {}
	if RC.defense then
		for id in pairs(RC.defense.moving) do
			out[id] = true
		end
	end
	if RC.missiles then
		RC.missiles.pinned(out) -- a missile site about to launch
	end
	return out
end

-- What of an objective should be live for these anchors: nil (asleep), W.FULL, or
-- { groups = { [index] = true } } (a SAM or EWR site's core). `factor` scales every
-- radius (the hysteresis); `hold`: front sites keep only their fighting groups.
-- (Every group of a site is taken at the site's position: they stand within a km.)
local reachCache = setmetatable({}, { __mode = "k" })

local function groupReach(objective)
	local list = reachCache[objective]
	if not list then
		list = {}
		local any = false
		for gi, group in ipairs(objective.groups) do
			list[gi] = (group.src and group.src.threatRange) or 0
			any = any or list[gi] > 0
		end
		if not any then -- (data without a reach per group: the site's own)
			for gi = 1, #objective.groups do
				list[gi] = objective.src.threatRange or 0
			end
		end
		reachCache[objective] = list
	end
	return list
end

local function allGroups(objective, core)
	core = core or { groups = {} }
	for gi = 1, #objective.groups do
		core.groups[gi] = true
	end
	return core
end

local function desire(objective, anchors, factor, hold, pins)
	if pins and pins[objective.id] then
		return FULL
	end
	local lod = lodFor(objective)
	local p = objective.pos
	local margin = RC.config.cull.samMarginNm * NM
	local core = nil
	for i = 1, #anchors do
		local a = anchors[i]
		local dx, dy = p.x - a.x, p.y - a.y
		local d2 = dx * dx + dy * dy
		if a.air then
			-- An aircraft: only enemy radars and SAM sites, by how far they reach.
			if objective.owner ~= a.side and objective.kind == "sam" then
				if lod then
					for gi, reach in ipairs(groupReach(objective)) do
						local r = (reach + margin) * factor
						if reach > 0 and d2 <= r * r then
							core = core or { groups = {} }
							core.groups[gi] = true
						end
					end
				else
					local r = ((objective.src.threatRange or 0) + margin) * factor
					if d2 <= r * r then
						return FULL
					end
				end
			elseif objective.owner ~= a.side and objective.kind == "ewr" then
				local r = a.r * factor
				if d2 <= r * r then
					if not lod then
						return FULL
					end
					core = allGroups(objective, core)
				end
			end
		else
			local r = a.r * factor
			if d2 <= r * r then
				local simCore = a.sim and RC.config.frontfocus.coreSitesAtQuietFronts ~= false
				if not (lod and (hold or simCore) and a.front) then
					return FULL
				end
				core = allGroups(objective, core) -- (over budget: a front site without its extras)
			end
		end
	end
	return core
end
W.desire = desire

local function near(objective, anchors, factor)
	return desire(objective, anchors, factor, false, nil) ~= nil
end
W.near = near

-- Takes an objective's spawn jobs out of the wake queue (`keep(job)`: those that stay).
local function purgeQueue(objective, keep)
	local out = {}
	for _, job in ipairs(W.wakeQueue) do
		if job.objective ~= objective or (keep and keep(job)) then
			out[#out + 1] = job
		elseif job.part == "log" then
			job.group.logQueued = nil
		else
			job.group.queued = nil
		end
	end
	W.wakeQueue = out
end

local function destroyGroup(name)
	local ok, live = pcall(Group.getByName, name)
	if ok and live and live:isExist() then
		pcall(live.destroy, live)
	end
end

local function destroyStatics(group)
	for _, unit in ipairs(group.units) do
		if unit.kind == "static" and unit.name then
			local ok, static = pcall(StaticObject.getByName, unit.name)
			if ok and static and static:isExist() then
				pcall(static.destroy, static)
			end
		end
	end
end

local function holdExtras(objective)
	if objective.extrasHeld then
		return
	end
	objective.extrasHeld = true
	if RC.guards then
		RC.guards.sleepObjective(objective)
	end
	if RC.dress and RC.dress.sleepKit then
		RC.dress.sleepKit(objective)
	end
end

-- Takes out what `want` (a core) does not ask for: the trucks, the kit, the guards,
-- and the groups that cannot reach. The objective stays live. Returns units removed.
function W.trim(objective, want)
	if objective.virtual or not want or want.full then
		return 0
	end
	purgeQueue(objective, function(job)
		return job.part ~= "log" and wantsMain(want, groupIndex(objective, job.group))
	end)
	local removed = 0
	for gi, group in ipairs(objective.groups) do
		if group.spawned and not wantsMain(want, gi) then
			for _, unit in ipairs(group.units) do
				if unit.alive and unit.kind ~= "scenery" and not unit.logistics then
					removed = removed + 1
				end
			end
			group.spawned = false -- (before the destroy: rc_state ignores what we remove)
			destroyGroup(group.name)
			destroyGroup(group.name .. "|S")
			destroyStatics(group)
		end
		if group.logSpawned then
			for _, unit in ipairs(group.units) do
				if unit.alive and unit.logistics then
					removed = removed + 1
				end
			end
			group.logSpawned = false
			destroyGroup(W.logName(group))
		end
	end
	holdExtras(objective)
	W.stats.units = math.max(0, W.stats.units - removed)
	W.cull.trimmed = W.cull.trimmed + 1
	return removed
end

-- Removes an objective's DCS objects; its state stays as it is.
function W.sleep(objective)
	W.stats.units = math.max(0, W.stats.units - liveUnits(objective))
	objective.virtual = true
	objective.unwantedSince = nil
	purgeQueue(objective)
	local lod = lodFor(objective)
	for _, group in ipairs(objective.groups) do
		group.spawned = false
		group.logSpawned = false
		destroyGroup(group.name)
		destroyGroup(group.name .. "|S")
		if lod then
			destroyGroup(W.logName(group))
		end
		destroyStatics(group)
	end
	if RC.guards then
		RC.guards.sleepObjective(objective)
	end
	if RC.dress and RC.dress.sleepKit then
		RC.dress.sleepKit(objective)
	end
	objective.extrasHeld = nil
	W.cull.slept = W.cull.slept + 1
end

-- Spawning is also cut by time (owner's Syria North run: waking an area took 365 ms
-- per half-second tick on average, 1.4 s at worst, and DCS raised ANTIFREEZE).
-- At least one object per tick; then stop once spawnBudgetMs is used. Needs os.clock.
local function overBudget(started)
	local budget = (RC.config.spawnBudgetMs or 0) / 1000
	return started ~= nil and budget > 0 and os.clock() - started >= budget
end

---------------------------------------------------------------------------
-- Wreck clean-up (owner: the campaign got laggier as it ran). Every destroyed unit
-- and aircraft leaves a wreck, burning for a while, and shells leave craters; over a
-- session they pile up around the fronts (Syria North: 49 aircraft and dozens of
-- vehicles lost in 1.5 h). Where a campaign unit died or a fire mission landed, the
-- place is written down; after cleanup.minAgeSeconds, with no player within
-- cleanup.playerDistance, DCS's world.removeJunk clears wrecks, debris and craters
-- in a cleanup.radius sphere there. Buildings, statics and map objects stay.
---------------------------------------------------------------------------

W.junk = {} -- { x, y, at }
W.nextCleanup = 0
W.stats.junkRemoved, W.stats.junkSweeps = 0, 0

function W.noteJunk(p)
	local cfg = RC.config.cleanup
	if not (cfg and cfg.enabled and p and p.x and p.y) then
		return
	end
	local r2 = cfg.mergeRadius * cfg.mergeRadius
	for _, j in ipairs(W.junk) do
		local dx, dy = j.x - p.x, j.y - p.y
		if dx * dx + dy * dy <= r2 then
			return -- (that place is cleared anyway, from its first time)
		end
	end
	if #W.junk >= cfg.maxPoints then
		table.remove(W.junk, 1)
	end
	W.junk[#W.junk + 1] = { x = p.x, y = p.y, at = D.now() }
end

local function playerPoints()
	local out = {}
	if not (coalition and coalition.getPlayers) then
		return out
	end
	for _, side in ipairs({ 1, 2 }) do
		local ok, units = pcall(coalition.getPlayers, side)
		for _, unit in ipairs(ok and type(units) == "table" and units or {}) do
			local okP, p = pcall(function() return unit:getPoint() end)
			if okP and p then
				out[#out + 1] = { x = p.x, y = p.z }
			end
		end
	end
	return out
end

W.playerPoints = playerPoints -- { {x, y} } of every player unit (rc_ground's artillery cap, rc_air)

-- Time-gated (cleanup.checkSeconds); the ground live tick calls it.
function W.cleanupTick(now)
	local cfg = RC.config.cleanup
	now = now or D.now()
	if not (cfg and cfg.enabled) or now < W.nextCleanup or #W.junk == 0 then
		return 0
	end
	W.nextCleanup = now + cfg.checkSeconds
	if not (world and world.removeJunk and world.VolumeType) then
		return 0
	end
	local players = playerPoints()
	local keep, removed, places = {}, 0, 0
	local far2 = cfg.playerDistance * cfg.playerDistance
	for _, j in ipairs(W.junk) do
		local seen = false
		for _, p in ipairs(players) do
			local dx, dy = p.x - j.x, p.y - j.y
			seen = seen or dx * dx + dy * dy <= far2
		end
		if now - j.at < cfg.minAgeSeconds or seen then
			keep[#keep + 1] = j
		else
			local h = 0
			if land and land.getHeight then
				local okH, v = pcall(land.getHeight, { x = j.x, y = j.y })
				h = okH and type(v) == "number" and v or 0
			end
			local ok, n = pcall(world.removeJunk, { id = world.VolumeType.SPHERE,
				params = { point = { x = j.x, y = h, z = j.y }, radius = cfg.radius } })
			places = places + 1
			if ok and type(n) == "number" then
				removed = removed + n
			end
		end
	end
	W.junk = keep
	W.stats.junkRemoved = W.stats.junkRemoved + removed
	W.stats.junkSweeps = W.stats.junkSweeps + places
	if places > 0 then
		D.detail(string.format("world: cleared %d wrecks, debris and craters at %d places (%d places wait)", removed, places, #keep))
	end
	return removed
end

local function drainWakeQueue(limit)
	local started = os and os.clock and os.clock() or nil
	local done = 0
	while #W.wakeQueue > 0 and done < limit and not (done > 0 and overBudget(started)) do
		local job = table.remove(W.wakeQueue, 1)
		local ok, message = pcall(runJob, job)
		if not ok then
			W.stats.failed = W.stats.failed + 1
			D.err("world wake " .. tostring(job.name) .. ": " .. tostring(message))
		end
		done = done + 1
	end
end

-- Brings an objective back into DCS, or more of it. `want`: what of it (nil: the whole
-- objective, W.FULL). `now`: spawn it in this call (a package is about to be sent
-- against it); otherwise a few objects per half second. Returns true if anything
-- was asked for.
function W.wake(objective, now, want)
	want = want or FULL
	if not lacking(objective, want) then
		return false
	end
	local asleep = objective.virtual
	objective.virtual = false
	objective.unwantedSince = nil
	local jobs = {}
	W.jobsFor(objective, jobs, want, true)
	if now then
		for _, job in ipairs(jobs) do
			local ok, message = pcall(runJob, job)
			if not ok then
				D.err("world wake " .. tostring(job.name) .. ": " .. tostring(message))
			end
		end
	else
		for _, job in ipairs(jobs) do
			if job.part == "log" then
				job.group.logQueued = true
			else
				job.group.queued = true
			end
			W.wakeQueue[#W.wakeQueue + 1] = job
		end
		if not W.waking and #W.wakeQueue > 0 then
			W.waking = true
			D.every("world wake", RC.config.spawnTickSeconds, function()
				drainWakeQueue(RC.config.spawnGroupsPerTick)
				if #W.wakeQueue == 0 then
					W.waking = false
					return false
				end
			end, RC.config.spawnTickSeconds)
		end
	end
	if want.full then
		if asleep or objective.extrasHeld then
			objective.extrasHeld = nil
			if RC.dress and RC.dress.wakeKit then
				D.try("dress wake", RC.dress.wakeKit, objective) -- its kit, then its guards
			end
		end
	elseif asleep and lodFor(objective) then
		objective.extrasHeld = true -- (woken at its core: no kit, no guards)
	end
	if asleep then
		W.cull.woken = W.cull.woken + 1
	end
	return true
end

-- Anchors for the air defence sites: the same places, at the full front range.
local function fullAnchors(anchors, range)
	local out = {}
	for i = 1, #anchors do
		local a = anchors[i]
		if a.front then
			local b = {}
			for k, v in pairs(a) do
				b[k] = v
			end
			b.r = W.frontRange(range, a.sim)
			a = b
		end
		out[i] = a
	end
	return out
end

-- What the culling wants of an objective: air defence sites by `ad` (the full range),
-- the others by `anchors`.
local function wantOf(objective, anchors, ad, factor, hold, pins)
	return desire(objective, airDefence(objective) and ad or anchors, factor, hold, pins)
end

-- Units that come first: air defence sites at the full range (`hold`: front sites
-- without their extras), ships and buildings (state only, no DCS calls).
local function firstUnits(ad, pins, hold)
	local units = 0
	for _, objective in ipairs(S.objectiveList) do
		if objective.owner ~= "neutral" then
			if not cullable(objective) then
				units = units + unitsFor(objective, FULL)
			elseif airDefence(objective) then
				units = units + unitsFor(objective, desire(objective, ad, 1, hold, pins))
			end
		end
	end
	return units
end

-- Units of the other objectives that would be live with a front range of `range`.
local function wantedUnits(range, anchors, pins)
	for i = 1, #anchors do
		if anchors[i].front then
			anchors[i].r = W.frontRange(range, anchors[i].sim)
		end
	end
	local units = 0
	for _, objective in ipairs(S.objectiveList) do
		if objective.owner ~= "neutral" and cullable(objective) and not airDefence(objective) then
			units = units + unitsFor(objective, desire(objective, anchors, 1, false, pins))
		end
	end
	return units
end

-- The live units the culling may keep: cull.maxLiveUnits, or less when the front
-- focus budget leaves less after the ground groups and the hot fronts (`initial`: the
-- lines count at least their caps, before they have deployed).
function W.unitLimit(initial)
	local limit = RC.config.cull.maxLiveUnits
	local FF = RC.frontfocus
	local room = FF and FF.objectiveRoom and FF.objectiveRoom(initial)
	if room then
		limit = math.min(limit, room)
	end
	return limit
end

W.startWant = setmetatable({}, { __mode = "k" }) -- objective -> what W.start spawns of it

-- One culling pass. `initial`: decide only (W.start spawns what is wanted).
function W.cullTick(initial)
	local cfg = RC.config.cull
	local c = W.cull
	c.range = c.range or cfg.rangeNm * NM
	local anchors = W.anchors(c.range)
	local pins = pinned()
	local lod = (cfg.lod and cfg.lod.enabled) and true or false
	local full = cfg.rangeNm * NM
	c.adRange = c.adRange or full
	local ad = fullAnchors(anchors, c.adRange)
	-- Dynamic ranges: fit the live world into the unit cap (W.unitLimit). Over it, in
	-- this order: the air defence sites' extras go (front sites away from players:
	-- holdExtras), the other objectives' range round the fronts shrinks to lowRangeNm,
	-- then the air defence sites' own range to adMinRangeNm. Under it, back in the
	-- opposite order. What is near a player, or can reach one, stays (W.anchors).
	local limit = W.unitLimit(initial)
	local hold = (c.holdExtras and lod) and true or false
	local held = hold
	local firstN = firstUnits(ad, pins, hold)
	local rest = wantedUnits(c.range, anchors, pins)
	local before = c.range
	local beforeAd = c.adRange
	local behind = RC.frontfocus and RC.frontfocus.load and RC.frontfocus.load() ~= "ok"
	local keep = cfg.keepSpawned and not initial
	local slow = behind and not keep -- (then it may take things out sooner)
	if keep and firstN + rest > limit then
		-- (nothing more comes, and nothing goes for it)
	elseif firstN + rest > limit then
		if lod and not hold then
			hold = true
			firstN = firstUnits(ad, pins, hold)
		end
		local low = math.min(cfg.lowRangeNm or cfg.minRangeNm, cfg.minRangeNm) * NM
		local adLow = math.min(cfg.adMinRangeNm or cfg.rangeNm, cfg.rangeNm) * NM
		local steps = initial and 60 or (slow and (cfg.slowSteps or 4) or 1)
		while firstN + rest > limit and steps > 0 do
			if c.range > low then
				c.range = math.max(low, c.range * cfg.step)
				rest = wantedUnits(c.range, anchors, pins)
			elseif c.adRange > adLow then
				c.adRange = math.max(adLow, c.adRange * cfg.step)
				ad = fullAnchors(anchors, c.adRange)
				firstN = firstUnits(ad, pins, hold)
			else
				break
			end
			steps = steps - 1
		end
	elseif behind then
		-- (nothing comes back while the server is behind)
	elseif c.adRange < full then
		local wider = math.min(full, c.adRange / cfg.step)
		local widerAd = fullAnchors(anchors, wider)
		local more = firstUnits(widerAd, pins, hold)
		if more + rest <= limit * 0.95 then
			c.adRange, ad, firstN = wider, widerAd, more
		end
	elseif c.range < full then
		local wider = math.min(full, c.range / cfg.step)
		local more = wantedUnits(wider, anchors, pins)
		if firstN + more <= limit * 0.95 then
			c.range, rest = wider, more
		else
			wantedUnits(c.range, anchors, pins) -- put the anchors back
		end
	elseif hold then
		local all = firstUnits(ad, pins, false)
		if all + rest <= limit * 0.95 then
			hold, firstN = false, all
		end
	end
	local units = firstN + rest
	c.holdExtras = hold
	c.limit = limit
	if hold ~= held then
		D.log(hold and string.format("world: over the unit budget: front air defence sites away from players are without their trucks, dressing and guards (%d units live, limit %d)", units, limit)
			or string.format("world: front air defence sites have their trucks, dressing and guards again (%d units live)", units))
	end
	if math.abs(c.range - before) > 1 and (initial or math.abs(c.range - (c.loggedRange or 0)) > 15 * NM) then
		c.loggedRange = c.range
		D.log(string.format("world: culling range is now %.0f NM (%d units live inside it)", c.range / NM, units))
	end
	if math.abs(c.adRange - beforeAd) > 1 and (initial or math.abs(c.adRange - (c.loggedAd or full)) > 15 * NM) then
		c.loggedAd = c.adRange
		D.log(string.format("world: air defence sites are live within %.0f NM of a front now, and near players (%d units, limit %d)", c.adRange / NM, units, limit))
	end
	c.wanted = units
	local now = D.now()
	local asleep, removed = 0, 0
	for _, objective in ipairs(S.objectiveList) do
		if objective.owner ~= "neutral" and cullable(objective) then
			local want = wantOf(objective, anchors, ad, 1, hold, pins)
			if initial then
				objective.virtual = want == nil
				objective.extrasHeld = (want ~= nil and not want.full and lodFor(objective)) or nil
				W.startWant[objective] = want
			else
				if want then
					W.wake(objective, false, want) -- (only what is missing)
				end
				local keep, over = want, excess(objective, want)
				if over then
					-- (removed only beyond the hysteresis radius, after lingerSeconds)
					keep = wantOf(objective, anchors, ad, cfg.hysteresis, hold, pins)
					over = excess(objective, keep)
				end
				if over then
					objective.unwantedSince = objective.unwantedSince or now
					local linger = slow and (cfg.slowLingerSeconds or 60) or cfg.lingerSeconds
					if now - objective.unwantedSince >= linger and removed < cfg.removePerCheck * (slow and 2 or 1) then
						if keep then
							W.trim(objective, keep)
						else
							W.sleep(objective)
						end
						objective.unwantedSince = nil
						removed = removed + 1
					end
				else
					objective.unwantedSince = nil
				end
			end
			if objective.virtual then
				asleep = asleep + 1
			end
		end
	end
	c.asleep = asleep
	return asleep
end

function W.cullSummary()
	local c = W.cull
	if not RC.config.cull.enabled then
		return "culling off"
	end
	local core = 0
	for _, objective in ipairs(S.objectiveList) do
		if objective.extrasHeld and not objective.virtual then
			core = core + 1
		end
	end
	return string.format("culling: range %.0f NM (air defences %.0f NM), %d objectives asleep, %d air defence sites at their core%s, %d units wanted live, %d woken, %d put to sleep, %d trimmed",
		(c.range or 0) / NM, (c.adRange or 0) / NM, c.asleep, core, c.holdExtras and " (front extras held: over budget)" or "", c.wanted, c.woken, c.slept, c.trimmed)
end

function W.start(onDone)
	W.queue = {}
	if RC.config.cull.enabled then
		D.try("cull", W.cullTick, true)
	end
	for _, objective in ipairs(S.objectiveList) do
		if not objective.virtual then
			W.jobsFor(objective, W.queue, W.startWant[objective])
		end
	end
	local total = #W.queue
	local index = 0
	D.log("world: " .. total .. " groups and statics queued")
	D.every("world spawn", RC.config.spawnTickSeconds, function()
		local last = math.min(total, index + RC.config.spawnGroupsPerTick)
		local started = os and os.clock and os.clock() or nil
		local first = index
		while index < last and not (index > first and overBudget(started)) do
			index = index + 1
			local job = W.queue[index]
			local ok, message = pcall(runJob, job)
			if not ok then
				W.stats.failed = W.stats.failed + 1
				D.err("world spawn " .. tostring(job.name) .. ": " .. tostring(message))
			end
		end
		if index >= total then
			W.queue = {}
			W.done = true
			local s = W.stats
			D.log(string.format(
				"world: spawned %d groups + %d statics (%d units), adopted %d from the mission, %d failed, %d dead skipped, %d map buildings",
				s.groups, s.statics, s.units, s.adopted, s.failed, s.skippedDead, s.scenery))
			if onDone then
				D.try("world onDone", onDone)
			end
			D.try("reconcile start", W.startReconcile)
			if RC.config.cull.enabled then
				D.log("world: " .. W.cullSummary())
				D.every("cull", RC.config.cull.checkSeconds, function()
					W.cullTick(false)
				end)
			end
			return false
		end
	end, 1)
end
