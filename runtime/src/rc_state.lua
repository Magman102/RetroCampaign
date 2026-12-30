-- rc_state: the single in-memory campaign state (plan.md section 6.2).
-- Built from RetroCampaignData at first start. Only this module changes state;
-- other modules call the functions below. Phase 2 adds save/load on top of it.

RC.state = {}
local S = RC.state

S.data = nil -- the converter's table (static facts: types, rules, factions)
S.meta = nil
S.cps = {} -- id -> control point state
S.cpList = {} -- array, data order
S.objectives = {} -- id -> objective state
S.objectiveList = {}
S.byName = {} -- DCS object name -> { objective = , group = , unit = }
S.unitById = {} -- Retribution unit id -> unit state
S.dirty = false
S.restored = false -- true when this start continued from a save file
S.clock = { elapsed = 0, starts = 1 } -- campaign seconds before this mission start
S.losses = nil -- per side: ground, ship, static (units lost since turn zero)
S.kills = nil -- per side: campaign units killed by that side
S.turn = 0 -- campaign periods of economy.rateHours (kept for older saves; nothing runs on it)
S.econ = nil -- the economy clock's saved state (rc_economy)
S.budget = { blue = 0, red = 0 }
S.squadrons = {} -- id -> squadron state
S.squadronList = {}
S.frontBudget = nil -- frontfocus's unit budget, as the server's frame rate moved it
S.mainFront = nil -- frontfocus's main front (pair key of its two bases' ids)
S.frontBudgetStart = nil -- the configured start (budget.liveUnits) it was learned from
S.frontShift = {} -- "blueCpId|redCpId" -> metres the line stands beyond its baseline, toward red
S.emplacements = {} -- forward motorpools and FOBs placed by the sides themselves
S.dress = {} -- siteId -> fitted site dressing (rc_dress), saved so restarts reuse it
S.mobileSams = {} -- side -> list of mobile SAM sites (rc_mobilesam)
S.cutRoutes = {} -- route id -> { turn, pos, type }: roads cut by a destroyed bridge
S.siteFed = {} -- objective id -> tonnes convoys loaded there for a base (rc_ground; commander depot targets)
S.unitPos = {} -- unit id -> { x, y }: where a re-sited unit stands now (else its data position)
S.objectivePos = {} -- objective id -> { x, y }: a re-sited air defence site
S.sceneryDead = {} -- map objects destroyed (bridges matter from Phase 5b); capped list
S.players = {} -- player key (UCID) -> this campaign's player stats (rc_stats)
S.support = { pins = {}, shop = {} } -- tanker stations set by players, F10 tankers (rc_support)
S.jtac = { codes = {}, priority = {}, smoke = {}, active = {} } -- called JTACs, code, priority, smoke per target (rc_jtac)
S.SCENERY_CAP = 500
-- The commanders' memory (rc_commander), saved: main effort, its history, stance
-- holds, defensive plan, bases lost and gained. Times are campaign seconds.
local function newCommanderState()
	return { focus = {}, history = { blue = {}, red = {} }, stances = {}, defense = {}, lost = {}, gained = {},
		memory = {}, ops = {} } -- ops: operations and what each type achieved (rc_ops)
end
S.commander = newCommanderState()

local function newCounters()
	return {
		blue = { ground = 0, ship = 0, static = 0 },
		red = { ground = 0, ship = 0, static = 0 },
		neutral = { ground = 0, ship = 0, static = 0 },
	}
end

local function copyCounts(t)
	local out = {}
	for k, v in pairs(t or {}) do
		out[k] = v
	end
	return out
end

local function newControlPoint(src)
	local cp = {
		id = src.id,
		name = src.name,
		type = src.type,
		owner = src.owner,
		pos = { x = src.pos.x, y = src.pos.y },
		strength = src.strength,
		captureRadius = src.captureRadius,
		capturable = src.capturable,
		airbaseName = src.dcsAirbaseName,
		armor = copyCounts(src.armor),
		connected = src.connected or {},
		routes = src.routes or {},
		shippingLanes = src.shippingLanes or {},
		stances = copyCounts(src.stances),
		objectives = src.objectives or {},
		helipads = src.helipads or {},
		zellLaunchers = src.zellLaunchers or {}, -- the converter's F-104 / F-100D ZELL launchers (rc_dress)
		pendingOrders = {}, -- ground units bought, delivered at the next turn
		supply = 1, -- 0..1, only falls at front bases that are fed by convoy
		runwayDamaged = src.runway and src.runway.damaged or false,
		runwayRepairTurns = src.runway and src.runway.repairTurnsRemaining or nil,
		src = src,
	}
	-- Turn-zero procurement leaves front-line armour "on order" (plan 5.2). Retribution
	-- delivers it at the next turn; here the campaign starts with it delivered.
	local delivered = 0
	for unitType, count in pairs(src.pendingGroundOrders or {}) do
		cp.armor[unitType] = (cp.armor[unitType] or 0) + count
		delivered = delivered + count
	end
	cp.deliveredAtStart = delivered
	return cp
end

local function newSquadron(src)
	return {
		id = src.id,
		side = src.side,
		name = src.name,
		cp = src.cp,
		aircraft = src.aircraft,
		dcsType = src.dcsType,
		primaryTask = src.primaryTask,
		autoTasks = src.autoTasks or {},
		maxSize = src.maxSize,
		owned = src.owned,
		pending = src.pendingDeliveries or 0,
		pilots = src.pilots and src.pilots.active or src.owned,
		pilotLimit = src.pilots and src.pilots.limit or nil,
		lost = 0,
		src = src,
	}
end

-- SAM and EWR sites have two levels of detail while culling is on (cull.lod, rc_world).
function S.hasDetailLevels(kind)
	local cull = RC.config.cull
	return (kind == "sam" or kind == "ewr") and cull.enabled and cull.lod ~= nil and cull.lod.enabled == true
end

local function newObjective(src)
	local objective = {
		id = src.id,
		name = src.name,
		kind = src.kind,
		category = src.category,
		cp = src.cp,
		owner = src.owner,
		pos = src.pos,
		groups = {},
		src = src,
	}
	-- SAM and EWR sites have two levels of detail (rc_world): their logistics trucks
	-- spawn as a group of their own, only with the full site.
	local lod = S.hasDetailLevels(src.kind)
	local groundTypes = S.data and S.data.unitTypes and S.data.unitTypes.ground or {}
	for gi, g in ipairs(src.groups or {}) do
		local group = { id = g.id, name = g.rcName, units = {}, src = g, spawned = false }
		for ui, u in ipairs(g.units) do
			local unit = {
				id = u.id,
				name = u.rcName, -- nil for scenery (map buildings)
				kind = u.kind,
				type = u.type,
				alive = u.alive and true or false,
				src = u,
			}
			if lod and u.kind == "vehicle" and (groundTypes[u.variant] or {}).unitClass == "LOGISTICS" then
				unit.logistics = true
			end
			group.units[ui] = unit
			S.unitById[unit.id] = unit
			if unit.name then
				S.byName[unit.name] = { objective = objective, group = group, unit = unit }
			elseif unit.kind == "scenery" then
				S.sceneryTargets[#S.sceneryTargets + 1] = { unit = unit, objective = objective }
			end
		end
		objective.groups[gi] = group
	end
	return objective
end

-- Returns true, or false and a reason.
function S.init(data)
	if type(data) ~= "table" or type(data.meta) ~= "table" then
		return false, "RetroCampaignData is missing; RetroCampaign_Data.lua must load first"
	end
	if data.meta.dataFormat ~= RC.DATA_FORMAT then
		return false, "data format " .. tostring(data.meta.dataFormat) .. " is not format " .. RC.DATA_FORMAT
	end
	S.data = data
	S.meta = data.meta
	-- A duration a campaign yaml wrote as text ("1:00:00") reached the planner as a
	-- string (Herbststurm 1990: "attempt to perform arithmetic on a string value"
	-- planning blue). Data from an older converter: H:MM:SS / MM:SS / number -> seconds,
	-- anything else dropped (the planner's defaults apply).
	for key, value in pairs(S.meta.settings or {}) do
		if type(value) == "string" and string.find(key, "_duration$") then
			local seconds, ok = 0, true
			for part in string.gmatch(value, "[^:]+") do
				local n = tonumber(part)
				if not n then
					ok = false
					break
				end
				seconds = seconds * 60 + n
			end
			S.meta.settings[key] = ok and seconds or nil
		end
	end
	S.cps, S.cpList, S.objectives, S.objectiveList, S.byName = {}, {}, {}, {}, {}
	S.unitById, S.sceneryDead, S.sceneryTargets = {}, {}, {}
	S.frontShift, S.emplacements, S.cutRoutes, S.siteFed = {}, {}, {}, {}
	S.dress = {}
	S.mobileSams = {}
	S.parked = nil -- parked aircraft (rc_parked)
	S.unitPos, S.objectivePos = {}, {}
	S.players = {}
	S.support = { pins = {}, shop = {} }
	S.jtac = { codes = {}, priority = {}, smoke = {}, active = {} }
	S.commander = newCommanderState()
	S.losses = newCounters()
	S.kills = { blue = 0, red = 0, neutral = 0 }
	S.clock = { elapsed = 0, starts = 1 }
	S.restored = false
	for i, src in ipairs(data.controlPoints) do
		local cp = newControlPoint(src)
		S.cps[cp.id] = cp
		S.cpList[i] = cp
	end
	for i, src in ipairs(data.objectives) do
		local objective = newObjective(src)
		S.objectives[objective.id] = objective
		S.objectiveList[i] = objective
	end
	S.squadrons, S.squadronList = {}, {}
	for i, src in ipairs(data.squadrons or {}) do
		local squadron = newSquadron(src)
		S.squadrons[squadron.id] = squadron
		S.squadronList[i] = squadron
	end
	S.turn = data.meta.turn or 0
	S.budget = { blue = data.economy.budget.blue or 0, red = data.economy.budget.red or 0 }
	S.dirty = true
	return true
end

-- The map's own airfields the campaign does not use (capture.neutralAirfields): neutral
-- control points with no roads, objectives or squadrons. list: { name, x, y } (rc_main
-- reads them from DCS, before the save is restored). One whose centre lies in another
-- base's zone is left out. Returns how many were added.
function S.addMapFields(list)
	local radius = (S.data.rules or {}).captureRadius
	for _, cp in ipairs(S.cpList) do
		radius = radius or cp.captureRadius
	end
	radius = radius or 3000
	table.sort(list, function(a, b) return a.name < b.name end)
	local added = 0
	for _, field in ipairs(list) do
		local id = "AF|" .. field.name
		local free = S.cps[id] == nil
		for _, cp in ipairs(S.cpList) do
			local dx, dy = cp.pos.x - field.x, cp.pos.y - field.y
			free = free and cp.airbaseName ~= field.name and dx * dx + dy * dy > radius * radius
		end
		if free then
			local cp = newControlPoint({ id = id, name = field.name, type = "airbase", owner = "neutral", startingOwner = "neutral",
				pos = { x = field.x, y = field.y }, strength = 1, captureRadius = radius, capturable = true,
				dcsAirbaseName = field.name, canDeployGroundUnits = false, incomePerTurn = 0 })
			cp.mapField = true
			S.cps[id] = cp
			S.cpList[#S.cpList + 1] = cp
			added = added + 1
		end
	end
	return added
end

function S.touch()
	S.dirty = true
end

function S.countryId(side)
	local country = S.meta.sideCountry and S.meta.sideCountry[side]
	return country and country.id or nil
end

local LOSS_KIND = { vehicle = "ground", ship = "ship", static = "static" }

---------------------------------------------------------------------------
-- Threat and detection ranges from the units alive now (Dec 1 review A6). The
-- converter's threatRange is the site at conversion; a site whose radars are dead
-- kept blocking routes and drawing DEAD at full range until its last truck died.
-- Retribution's TheaterGroup.max_threat_range (theatergroup.py:241): a launcher
-- counts only with a living track radar it pairs with (radar_db.py
-- LAUNCHER_TRACKER_PAIRS), a TELAR on its own, anything else by its own range;
-- max_detection_range by the living anti-air units. The radar roles come from
-- data.rules.airDefense (exported by the converter). Cached per group until a unit
-- dies or is repaired (S.aliveChanged).
---------------------------------------------------------------------------

S.aliveVersion = 0
function S.aliveChanged()
	S.aliveVersion = S.aliveVersion + 1
end

-- Data without radar roles (none so far): a threat range over this counts as
-- radar-guided and needs a living unit with a detection range in its group.
local IR_RANGE = 8000

local roleCache = nil
local function radarRoles()
	if roleCache ~= nil then
		return roleCache
	end
	local ad = S.data and S.data.rules and S.data.rules.airDefense
	if type(ad) ~= "table" or type(ad.trackRadars) ~= "table" then
		roleCache = false
		return false
	end
	local function set(list)
		local out = {}
		for _, id in ipairs(list or {}) do
			out[id] = true
		end
		return out
	end
	roleCache = { telars = set(ad.telars), track = set(ad.trackRadars), pairs = ad.launcherTrackerPairs or {} }
	return roleCache
end
S.radarRoles = function(reset)
	if reset then
		roleCache = nil
	end
	return radarRoles()
end

local function typeOf(unit)
	local variant = unit.src and unit.src.variant
	local types = S.data and S.data.unitTypes
	if not (variant and types) then
		return nil
	end
	return (types.ground and types.ground[variant]) or (types.ship and types.ship[variant]) or nil
end

-- threat, radar-only threat, detection (metres) of one state group.
local function computeRanges(group)
	local roles = radarRoles()
	local nonRadar, telar, tel, detection = 0, 0, 0, 0
	local liveTrackers, launchers, guided, detector = {}, {}, 0, false
	for _, unit in ipairs(group.units or {}) do
		local t = unit.alive and unit.src and unit.src.antiAir and typeOf(unit)
		if t then
			local threat = t.threatRange or 0
			local seen = t.detectionRange or 0
			detection = math.max(detection, seen)
			if roles then
				local id = unit.type
				if roles.track[id] then
					liveTrackers[id] = true
				elseif roles.telars[id] then
					telar = math.max(telar, threat)
				elseif unit.kind == "vehicle" and roles.pairs[id] then
					launchers[id] = math.max(launchers[id] or 0, threat)
				else
					nonRadar = math.max(nonRadar, threat)
				end
			elseif seen > 0 then
				detector = true
				tel = math.max(tel, threat)
			elseif threat <= IR_RANGE then
				nonRadar = math.max(nonRadar, threat)
			else
				guided = math.max(guided, threat)
			end
		end
	end
	if roles then
		for id, threat in pairs(launchers) do
			for _, tracker in ipairs(roles.pairs[id]) do
				if liveTrackers[tracker] then
					tel = math.max(tel, threat)
				end
			end
		end
	elseif detector then
		tel = math.max(tel, guided)
	end
	local radar = math.max(tel, telar)
	return math.max(radar, nonRadar), radar, detection
end

local function ranges(group)
	local c = group.rangeCache
	if not c or c.v ~= S.aliveVersion then
		local threat, radar, detection = computeRanges(group)
		c = { v = S.aliveVersion, threat = threat, radar = radar, detection = detection }
		group.rangeCache = c
	end
	return c
end

-- A state group's live ranges: threat, radar-only threat, detection.
function S.groupRanges(group)
	local c = ranges(group)
	return c.threat, c.radar, c.detection
end

-- An objective's three ranges, kept until a unit dies or is repaired or its group list
-- changes. (The planners ask them of every enemy air defence for every target and route:
-- profiled on the stub 2026-12-23, threatRange, detectionRange and the per-group lookup
-- were a quarter of all the runtime's CPU time.)
local function objectiveRanges(objective)
	local groups = objective.groups
	local c = objective.rangeCache
	if c and c.v == S.aliveVersion and c.groups == groups and c.n == (groups and #groups or 0) then
		return c
	end
	local threat, radar, detection = 0, 0, 0
	for _, group in ipairs(groups or {}) do
		local g = ranges(group)
		if g.threat > threat then threat = g.threat end
		if g.radar > radar then radar = g.radar end
		if g.detection > detection then detection = g.detection end
	end
	c = { v = S.aliveVersion, groups = groups, n = groups and #groups or 0, threat = threat, radar = radar, detection = detection }
	objective.rangeCache = c
	return c
end

-- The three at once (.threat, .radar, .detection), for loops over every air defence.
S.objectiveRanges = objectiveRanges

-- An objective's live threat range (TheaterGroundObject.max_threat_range).
function S.threatRange(objective)
	return objectiveRanges(objective).threat
end

function S.radarThreatRange(objective)
	return objectiveRanges(objective).radar
end

function S.detectionRange(objective)
	return objectiveRanges(objective).detection
end

-- A DCS object died. Returns the state entry the first time, nil if the name is not
-- ours or the unit was already dead (DCS sends both "dead" and "unit lost").
function S.markDead(name)
	local entry = S.byName[name]
	if entry and (entry.objective.virtual or not S.partSpawned(entry.group, entry.unit)) then
		return nil -- culled: its DCS objects were removed by us, nobody killed them
	end
	if entry and entry.unit.alive then
		entry.unit.alive = false
		S.aliveChanged()
		local counters = S.losses[entry.objective.owner] or S.losses.neutral
		local kind = LOSS_KIND[entry.unit.kind] or "ground"
		counters[kind] = counters[kind] + 1
		S.dirty = true
		if RC.commander then
			RC.commander.requestPlan() -- a target or a defender is gone
			if RC.commander.noteLoss then
				RC.commander.noteLoss(entry.objective.owner, entry.objective.cp, 1) -- defensive plan
			end
		end
		return entry
	end
	return nil
end

function S.creditKill(side)
	if S.kills[side] then
		S.kills[side] = S.kills[side] + 1
		S.dirty = true
	end
end

-- A map building that is a campaign target (Retribution "scenery" unit) has no name.
-- Retribution knows it as the map object under its trigger zone (MapObjectIsDead on
-- that zone, tgogenerator.py add_trigger_zone_for_scenery). Missions converted since
-- the Dec 1 review carry that trigger, which calls RC.sceneryZoneDead with the unit's
-- id: the exact answer (data meta.sceneryTriggers). For older missions, and for the
-- player stats at the moment of the kill, a dying map object is matched here: the
-- target's zone point must lie within the object's own size (the larger half-extent of
-- its model box plus 5 m, at least 10 m; 15 m when DCS gives no box). It used to be any
-- object within 60 m, so a tree or a house next to a target killed it (review A5).

local function targetPoint(unit)
	local zone = unit.src.zone
	return (zone and zone.pos) or unit.src.pos
end
S.sceneryTargetPoint = targetPoint

function S.sceneryReach(object)
	if object then
		local okD, desc = pcall(function() return object:getDesc() end)
		local box = okD and type(desc) == "table" and desc.box
		if type(box) == "table" and box.min and box.max then
			local half = math.max(math.abs(box.min.x or 0), math.abs(box.max.x or 0),
				math.abs(box.min.z or 0), math.abs(box.max.z or 0))
			return math.max(half + 5, 10)
		end
	end
	return 15
end

-- The living target map building (state entry { unit, objective }) that a map object
-- dying at `point` (DCS vec3) is, or nil. The nearest target within reach, dead or
-- alive: tanks of a depot stand 14 m apart, and one already counted must not pass its
-- death on to its neighbour. `reach` (m): instead of the object's own size.
function S.sceneryTargetAt(point, object, reach)
	reach = reach or S.sceneryReach(object)
	local best, bestD = nil, reach * reach
	for _, entry in ipairs(S.sceneryTargets) do
		local unit = entry.unit
		local p = targetPoint(unit)
		if p then
			local dx, dy = p.x - point.x, p.y - point.z
			local d = dx * dx + dy * dy
			if d <= bestD then
				best, bestD = entry, d
			end
		end
	end
	return best and best.unit.alive and best or nil
end

local function sceneryKilled(entry)
	entry.unit.alive = false
	S.aliveChanged()
	S.dirty = true
	if RC.commander then
		RC.commander.requestPlan()
	end
	return entry.unit, entry.objective
end

-- Returns the target unit and its objective that died with the map object, or nil.
function S.markSceneryDead(point, object)
	local entry = S.sceneryTargetAt(point, object)
	if entry then
		return sceneryKilled(entry)
	end
	return nil
end

-- The mission's MapObjectIsDead trigger of target `id` fired (converter miz.py).
-- Returns the unit and its objective the first time.
function S.sceneryZoneDead(id)
	for _, entry in ipairs(S.sceneryTargets) do
		if tostring(entry.unit.id) == tostring(id) then
			if entry.unit.alive then
				return sceneryKilled(entry)
			end
			return nil
		end
	end
	return nil
end

-- The mission carries one MapObjectIsDead trigger per target map building.
function S.sceneryTriggers()
	return S.meta ~= nil and S.meta.sceneryTriggers == true
end

-- Flag the mission's "scenery destruction zone" trigger of a target watches: DCS
-- restores every map object at a mission load, so the runtime raises it at start for
-- each target that is dead (converter miz.py writes the trigger).
function S.sceneryFlag(unit)
	return "RC_SC_" .. tostring(unit.id)
end

-- Returns the target map building that died with it and its objective, if any. This
-- used to be left to the mission's MapObjectIsDead triggers when it has them, and in
-- the owner's playtest (The Ramtha Line, 2026-12-29: 2106 map objects died, a struck
-- fuel depot among them) not one of its triggers fired, so no struck building ever
-- counted. Now the death itself counts, and the trigger is the second chance.
function S.addSceneryDeath(id, typeName, point, object)
	local unit, objective = S.markSceneryDead(point, object)
	for _, d in ipairs(S.sceneryDead) do
		if d.id == id and id ~= "nil" then
			return unit, objective -- known (the start trigger knocks a ruin down again)
		end
	end
	if #S.sceneryDead < S.SCENERY_CAP then
		-- `seen`: logistics has already looked at it (a repaired bridge is not cut again)
		S.sceneryDead[#S.sceneryDead + 1] = { id = id, type = typeName, x = point.x, y = point.z, seen = true }
		S.dirty = true
	end
	return unit, objective
end

---------------------------------------------------------------------------
-- Snapshot / restore (plan section 13). Only what can change is saved; everything
-- else comes from the data file again. Live DCS handles are never saved.
---------------------------------------------------------------------------

function S.snapshot(elapsedNow)
	local dead = {}
	for id, unit in pairs(S.unitById) do
		if not unit.alive and unit.src.alive then -- died during the campaign
			dead[#dead + 1] = id
		end
	end
	table.sort(dead)
	local cps = {}
	for id, cp in pairs(S.cps) do
		cps[id] = not (cp.mapField and cp.owner == "neutral") and {
			owner = cp.owner, strength = cp.strength, armor = cp.armor, stances = cp.stances,
			pendingOrders = cp.pendingOrders, runwayDamaged = cp.runwayDamaged, supply = cp.supply,
			stock = cp.stock,
			infantry = cp.infantry, -- soldiers (rc_ground mechanised squads)
			securing = cp.securing and true or nil,
			runwayRepairTurns = cp.runwayRepairTurns, -- (older runtimes; read once, then runwayRepairAt)
			runwayRepairAt = cp.runwayRepairAt, -- campaign seconds
			ordersReadyAt = cp.ordersReadyAt,
		} or nil -- (a neutral airfield of the map: nothing to keep)
	end
	local squadrons = {}
	for id, sq in pairs(S.squadrons) do
		squadrons[id] = { cp = sq.cp, owned = sq.owned, pending = sq.pending, pilots = sq.pilots, lost = sq.lost }
	end
	local objectiveOwners = {}
	for id, objective in pairs(S.objectives) do
		if objective.owner ~= objective.src.owner then
			objectiveOwners[id] = objective.owner
		end
	end
	return {
		objectiveOwners = objectiveOwners,
		frontShift = S.frontShift,
		frontBudget = S.frontBudget,
		mainFront = S.mainFront,
		frontBudgetStart = S.frontBudgetStart,
		emplacements = S.emplacements,
		convoys = (RC.ground and RC.ground.convoySnapshot) and RC.ground.convoySnapshot() or nil,
		ctld = (RC.ctld and RC.ctld.snapshot) and RC.ctld.snapshot() or nil,
		csar = (RC.csar and RC.csar.snapshot) and RC.csar.snapshot() or nil, -- downed pilots waiting
		dress = S.dress,
		mobileSams = S.mobileSams,
		naval = S.naval, -- LHA stations moved by map mark (rc_naval)
		shipping = (RC.shipping and RC.shipping.snapshot) and RC.shipping.snapshot() or nil,
		parked = S.parked, -- parked aircraft and their wrecks (rc_parked)
		cutRoutes = S.cutRoutes,
		siteFed = S.siteFed,
		unitPos = S.unitPos,
		objectivePos = S.objectivePos,
		commander = S.commander,
		format = RC.SAVE_FORMAT,
		runtime = RC.VERSION,
		dataId = S.meta.dataId,
		campaign = S.meta.campaign,
		clock = { elapsed = elapsedNow, starts = S.clock.starts },
		turn = S.turn,
		won = S.won, -- { side, at }: the campaign is won and restarts from turn zero (rc_main)
		econ = S.econ, -- the economy clock (rc_economy): last tick, aircraft on the way, pilot fractions
		budget = S.budget,
		cps = cps,
		squadrons = squadrons,
		dead = dead,
		losses = S.losses,
		kills = S.kills,
		sceneryDead = S.sceneryDead,
		players = S.players,
		support = S.support,
		jtac = S.jtac,
	}
end

-- Returns true, or false and a reason (the caller then starts from turn zero).
function S.restore(save)
	if type(save) ~= "table" or type(save.format) ~= "number" then
		return false, "not a RetroCampaign save"
	end
	if save.format > RC.SAVE_FORMAT then
		return false, "save format " .. save.format .. " is newer than this runtime (" .. RC.SAVE_FORMAT .. ")"
	end
	if save.dataId ~= S.meta.dataId then
		return false, "save belongs to another generated world (data id differs)"
	end
	for id, saved in pairs(save.cps or {}) do
		local cp = S.cps[id]
		if cp then
			cp.owner = saved.owner or cp.owner
			cp.strength = saved.strength or cp.strength
			cp.armor = saved.armor or cp.armor
			cp.stances = saved.stances or cp.stances
			cp.pendingOrders = saved.pendingOrders or cp.pendingOrders
			cp.supply = saved.supply or 1
			cp.stock = saved.stock or cp.stock
			cp.infantry = saved.infantry -- nil (older save): rc_ground fills it to the maximum
			cp.securing = saved.securing and { since = 0 } or nil
			cp.runwayDamaged = saved.runwayDamaged or false
			cp.runwayRepairTurns = saved.runwayRepairTurns
			cp.runwayRepairAt = saved.runwayRepairAt
			cp.ordersReadyAt = saved.ordersReadyAt
		end
	end
	for id, saved in pairs(save.squadrons or {}) do
		local sq = S.squadrons[id]
		if sq then
			sq.cp = saved.cp or sq.cp
			sq.owned = saved.owned or sq.owned
			sq.pending = saved.pending or 0
			sq.pilots = saved.pilots or sq.pilots
			sq.lost = saved.lost or 0
		end
	end
	for id, owner in pairs(save.objectiveOwners or {}) do
		if S.objectives[id] then
			S.objectives[id].owner = owner
		end
	end
	S.frontShift = save.frontShift or {}
	S.frontBudget = tonumber(save.frontBudget)
	S.mainFront = type(save.mainFront) == "string" and save.mainFront or nil
	S.frontBudgetStart = tonumber(save.frontBudgetStart)
	S.emplacements = save.emplacements or {}
	S.savedConvoys = save.convoys -- rc_ground resumes them once the world is up
	S.savedCtld = save.ctld -- rc_ctld puts the player groups near FOBs back
	S.savedCsar = save.csar -- rc_csar puts the downed pilots back
	S.dress = save.dress or {}
	S.mobileSams = save.mobileSams or {}
	S.naval = save.naval
	S.savedShipping = save.shipping -- rc_shipping puts its cargo ships back once the world is up
	S.parked = type(save.parked) == "table" and save.parked or nil -- rc_parked puts them back
	S.cutRoutes = save.cutRoutes or {}
	S.siteFed = type(save.siteFed) == "table" and save.siteFed or {}
	S.unitPos = save.unitPos or {}
	S.objectivePos = save.objectivePos or {}
	S.commander = newCommanderState()
	for key, value in pairs(type(save.commander) == "table" and save.commander or {}) do
		if S.commander[key] ~= nil and type(value) == "table" then
			S.commander[key] = value
		end
	end
	S.commander.history.blue = S.commander.history.blue or {}
	S.commander.history.red = S.commander.history.red or {}
	for id, pos in pairs(S.objectivePos) do
		if S.objectives[id] then
			S.objectives[id].pos = { x = pos.x, y = pos.y }
		end
	end
	S.turn = save.turn or S.turn
	S.econ = type(save.econ) == "table" and save.econ or nil
	S.won = type(save.won) == "table" and save.won or nil
	if save.budget then
		S.budget.blue = save.budget.blue or S.budget.blue
		S.budget.red = save.budget.red or S.budget.red
	end
	local applied = 0
	for _, id in ipairs(save.dead or {}) do
		local unit = S.unitById[id]
		if unit and unit.alive then
			unit.alive = false
			applied = applied + 1
		end
		S.aliveChanged()
	end
	for side, counters in pairs(save.losses or {}) do
		if S.losses[side] then
			for kind, n in pairs(counters) do
				S.losses[side][kind] = n
			end
		end
	end
	for side, n in pairs(save.kills or {}) do
		S.kills[side] = n
	end
	S.sceneryDead = save.sceneryDead or {}
	-- Targets struck under a runtime that did not count them: the save still lists the
	-- map objects that died (by position, no size: within 5 m).
	S.sceneryFound = 0
	for _, d in ipairs(S.sceneryDead) do
		local entry = d.x and d.y and S.sceneryTargetAt({ x = d.x, z = d.y }, nil, 5)
		if entry then
			entry.unit.alive = false
			S.aliveChanged()
			S.sceneryFound = S.sceneryFound + 1
		end
	end
	S.players = type(save.players) == "table" and save.players or {} -- older saves: none
	S.support = type(save.support) == "table" and save.support or { pins = {} }
	S.support.pins = S.support.pins or {}
	S.support.shop = type(S.support.shop) == "table" and S.support.shop or {}
	S.jtac = type(save.jtac) == "table" and save.jtac or { codes = {}, priority = {} }
	S.jtac.codes, S.jtac.priority = S.jtac.codes or {}, S.jtac.priority or {}
	S.jtac.smoke, S.jtac.active = S.jtac.smoke or {}, type(S.jtac.active) == "table" and S.jtac.active or {}
	S.clock.elapsed = save.clock and save.clock.elapsed or 0
	S.clock.starts = (save.clock and save.clock.starts or 0) + 1
	S.restored = true
	S.dirty = false
	return true, applied
end

function S.setGroupSpawned(group, spawned)
	group.spawned = spawned
end

-- Is this unit's part of its group in DCS? A SAM or EWR site's logistics trucks are a
-- DCS group of their own (group.logSpawned); everything else spawns with the group.
function S.partSpawned(group, unit)
	if unit.logistics then
		return group.logSpawned == true
	end
	return group.spawned == true
end

function S.unitCounts(objective)
	local alive, total = 0, 0
	for _, group in ipairs(objective.groups) do
		for _, unit in ipairs(group.units) do
			total = total + 1
			if unit.alive then
				alive = alive + 1
			end
		end
	end
	return alive, total
end
