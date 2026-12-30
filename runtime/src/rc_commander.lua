-- rc_commander: port of Retribution's theater commander (game/commander/*), run for
-- BOTH sides. Pure logic, no DCS calls: it turns the campaign state into a list of
-- air packages per side (rc_air flies them) and aircraft procurement requests.
--
-- Ported in Phase 4 (air tasks): TheaterSupport, ProtectAirSpace, AttackAirInfrastructure,
-- AttackBuildings, AttackShips, DegradeIads, RecoverySupport, with the persistent
-- "threatening / detecting air defences" lists, the target-area check, package
-- fulfilment, squadron choice and escort rules.
-- Phase 5 added the ground-linked roots: DefendBases and CaptureBases (front-line
-- stances, CAS, ammo-depot strikes) and AttackBattlePositions (BAI).
-- 0.3 pre 2 (owner, planner comparison against Retribution 1.6.0-3340, commit
-- c9fb92b, whose game/commander is identical to dcs-retribution-dev here): the last
-- three tasks are ported too: PlanArmedRecon (AttackBattlePositions),
-- PlanAirAssault (CaptureBases) and AttackMotorpools / PlanMotorpoolAttack.
-- Not ported: PlanAntiShipping (cargo ships; the runtime has no sea transport).
-- Source and rule references: docs/retribution-notes.md sections 3 to 5.
--
-- Rules around the HTN (0.3 pre 2; ideas from Foothold's director, applied to bases
-- and fronts, not zones). The HTN still builds every package in Retribution's order.
--   live ATO         a replan starts from what is queued or flying (planAgainstActive)
--   stances          raised at any time, lowered only after a hold (C.applyStances)
--   phases           SHAPE/ASSAULT per front (C.updatePhase)
--   main effort      scored enemy front base with hysteresis (C.chooseMainEffort)
--   counter-attack   a lost base becomes the main effort at once (C.onBaseLost)
--   defensive plan   the most threatened own base(s) (C.updateDefense)
--   air posture      CONSERVE / NORMAL / PRESSURE from recent losses (C.updatePosture)
--   personality      doctrine leanings per side (rc_personality)
-- Their state is saved in S.commander.

RC.commander = {}
local C = RC.commander
local S = RC.state
local T = RC.theater

C.random = math.random -- replaceable in tests
C.packages = { blue = {}, red = {} } -- result of the last planning pass
C.lastStats = { blue = {}, red = {} }
C.needsPlan = { blue = false, red = false } -- set by anything that changes the picture
C.urgent = { blue = false, red = false } -- replan within counterattack.replanSeconds
C.lastPlanAt = { blue = -1e9, red = -1e9 }
C.posture = { blue = nil, red = nil } -- { name, untilAt, reason }
C.airLosses = { blue = {}, red = {} } -- mission times of own aircraft lost (posture window)
C.losses = { blue = {}, red = {} } -- cp id -> { value, at }: decaying losses at a base (defensive plan)

-- Something changed that the commander should react to (both sides by default).
function C.requestPlan(side)
	if side then
		C.needsPlan[side] = true
	else
		C.needsPlan.blue, C.needsPlan.red = true, true
	end
end

-- Campaign seconds (survive restarts); mission seconds where persistence is absent.
local function clock()
	if RC.persist and RC.persist.elapsed then
		return RC.persist.elapsed()
	end
	return RC.dcs.now()
end
C.clock = clock

local function trait(side)
	return RC.personality.of(side)
end

-- A unit or building of `side` died at base `cpId` (rc_ground, rc_state).
function C.noteLoss(side, cpId, amount)
	local list = C.losses[side]
	if not list or not cpId then
		return
	end
	local now = RC.dcs.now()
	local entry = list[cpId]
	local halfLife = RC.config.commander.defensivePlan.lossHalfLife
	local value = 0
	if entry then
		value = entry.value * 0.5 ^ ((now - entry.at) / halfLife)
	end
	list[cpId] = { value = value + (amount or 1), at = now }
end

local function lossesAt(side, cpId)
	local entry = C.losses[side] and C.losses[side][cpId]
	if not entry then
		return 0
	end
	return entry.value * 0.5 ^ ((RC.dcs.now() - entry.at) / RC.config.commander.defensivePlan.lossHalfLife)
end

-- One of `side`'s aircraft was lost (rc_air).
function C.noteAirLoss(side)
	local list = C.airLosses[side]
	if list then
		list[#list + 1] = RC.dcs.now()
	end
end

local function recentAirLosses(side)
	local list = C.airLosses[side] or {}
	local since = RC.dcs.now() - RC.config.commander.posture.windowMinutes * 60
	local keep = {}
	for _, t in ipairs(list) do
		if t >= since then
			keep[#keep + 1] = t
		end
	end
	C.airLosses[side] = keep
	return #keep
end

local NM = 1852
local MAX_THREAT_RANGE_NM = 200
local MIN_ZONE_NM = 3

---------------------------------------------------------------------------
-- Small helpers
---------------------------------------------------------------------------

local function copyList(list)
	local out = {}
	for i, v in ipairs(list) do
		out[i] = v
	end
	return out
end

local function copyMap(map)
	local out = {}
	for k, v in pairs(map) do
		out[k] = v
	end
	return out
end

local function indexOf(list, item)
	for i, v in ipairs(list) do
		if v == item then
			return i
		end
	end
	return nil
end

-- Membership sets for the lists the planner searches over and over (threatening,
-- detecting, a squadron's tasks): a linear search there made one planning pass
-- grow with the square of the list. A set is rebuilt whenever its list's length
-- no longer matches, so a list changed by other code is never answered wrongly.
local memberSets = setmetatable({}, { __mode = "k" })

local function memberSet(list)
	local m = memberSets[list]
	if not m or m.n ~= #list then
		m = { n = #list, set = {} }
		for _, v in ipairs(list) do
			m.set[v] = true
		end
		memberSets[list] = m
	end
	return m.set
end

local function contains(list, item)
	return memberSet(list)[item] == true
end

local function removeItem(list, item)
	local i = indexOf(list, item)
	if i then
		table.remove(list, i)
		memberSets[list] = nil -- (a list may hold the item twice)
	end
end

local function addUnique(list, item)
	local set = memberSet(list)
	if not set[item] then
		list[#list + 1] = item
		set[item] = true
		memberSets[list].n = #list
	end
end

local function aliveUnits(objective)
	return (S.unitCounts(objective))
end

local function isFleet(cp)
	return cp.type == "carrier" or cp.type == "lha"
end

-- True when a squadron of the ship's side based on it can fly BARCAP and has aircraft.
function C.deckFighters(cp)
	for _, sq in ipairs(S.squadronList) do
		if sq.cp == cp.id and sq.side == cp.owner and (sq.owned or 0) > 0 then
			if sq.primaryTask == "BARCAP" then
				return true
			end
			for _, t in ipairs(sq.autoTasks or {}) do
				if t == "BARCAP" then
					return true
				end
			end
		end
	end
	return false
end

local function nearestDistance(pos, cps)
	local best = math.huge
	for _, cp in ipairs(cps) do
		local d = T.distance(pos, cp.pos)
		if d < best then
			best = d
		end
	end
	return best
end

C.focusPos = nil -- the main effort's position, set while a side plans

-- The main effort of a side: { cp = enemy base id, since = campaign s, ... } or nil.
function C.focusOf(side)
	return S.commander.focus[side]
end

local function human()
	local h = RC.config.commander.human
	return h.enabled and h or nil
end

-- A distance as a commander judges it: a little off, and nearer around the main effort.
local function judged(distance, pos)
	local h = human()
	if not h then
		return distance
	end
	distance = distance * (1 + (C.random() * 2 - 1) * h.jitter)
	if C.focusPos and pos and T.distance(pos, C.focusPos) <= h.focusRadius then
		distance = distance * h.focusBonus
	end
	return distance
end

-- `biasOf(item)`: optional factor on the judged distance (personality leanings).
local function sortByRange(items, friendly, posOf, biasOf)
	local keyed = {}
	for i, item in ipairs(items) do
		local pos = posOf(item)
		local d = judged(nearestDistance(pos, friendly), pos)
		if biasOf then
			d = d * (biasOf(item) or 1)
		end
		keyed[i] = { item = item, d = d, i = i }
	end
	table.sort(keyed, function(a, b)
		if a.d ~= b.d then
			return a.d < b.d
		end
		return a.i < b.i
	end)
	local out = {}
	for i, k in ipairs(keyed) do
		out[i] = k.item
	end
	return out
end

-- Distance from point p to the segment a-b.
local function segmentDistance(p, a, b)
	local abx, aby = b.x - a.x, b.y - a.y
	local len2 = abx * abx + aby * aby
	local t = 0
	if len2 > 0 then
		t = ((p.x - a.x) * abx + (p.y - a.y) * aby) / len2
		t = math.max(0, math.min(1, t))
	end
	local dx, dy = a.x + abx * t - p.x, a.y + aby * t - p.y
	return math.sqrt(dx * dx + dy * dy)
end

local function crosses(circles, a, b)
	for _, c in ipairs(circles) do
		if segmentDistance(c.pos, a, b) <= c.r then
			return true
		end
	end
	return false
end

-- packageplanningtask.py:226 get_flight_size
local function flightSize()
	local s = S.meta.settings
	local w2, w3, w4 = s.fpa_2ship_weight or 50, s.fpa_3ship_weight or 35, s.fpa_4ship_weight or 15
	local roll = C.random() * (w2 + w3 + w4)
	if roll < w2 then
		return 2
	elseif roll < w2 + w3 then
		return 3
	end
	return 4
end

-- Retribution's setting, plus the personality's leaning (kept within 0..90).
-- `raw`: the setting alone (D10's random threat range keeps Retribution's chance).
local function aggressiveness(side, raw)
	local s = S.meta.settings
	local base
	if side == "blue" then
		base = s.ownfor_autoplanner_aggressiveness or 20
	else
		base = s.opfor_autoplanner_aggressiveness or 20
	end
	if raw then
		return base
	end
	return math.max(0, math.min(90, base + (trait(side).aggressiveness or 0)))
end

---------------------------------------------------------------------------
-- Theater state (theaterstate.py)
---------------------------------------------------------------------------

local State = {}
State.__index = State

local LIST_FIELDS = {
	"enemyConvoys", "activeFronts", "vulnerableFronts", "battlePositions", "barcapOrder", "aewcTargets", "refuelingTargets", "enemyAirDefenses", "enemyShips",
	"ocaTargets", "strikeTargets", "enemyBarcaps", "fleetCps", "darkDefenses",
	"motorpoolTargets", "assaultTargets", "enemyShipping",
}
local MAP_FIELDS = { "barcapsNeeded", "recoveryTargets", "frontStances", "capRoom" }

-- Shallow, like TheaterState.clone: lists are copied, the persistent lists
-- (threatening, detecting, priorityQueue) stay shared references.
function State:clone()
	local copy = setmetatable({}, State)
	for k, v in pairs(self) do
		copy[k] = v
	end
	for _, field in ipairs(LIST_FIELDS) do
		copy[field] = copyList(self[field])
	end
	for _, field in ipairs(MAP_FIELDS) do
		copy[field] = copyMap(self[field])
	end
	return copy
end

-- threatzones.py: circles projected by the enemy, recomputed after an "elimination".
function State:zones()
	if self._zones then
		return self._zones
	end
	local airbases, radarSams = {}, {}
	local doctrine = S.data.factions[self.enemy].doctrine
	local capReach = (doctrine.cap_max_distance_from_cp or 0) + (doctrine.cap_engagement_range or 0)
	for _, cp in ipairs(self.enemyBarcaps) do
		local r = capReach
		local closest = nearestDistance(cp.pos, self.friendlyAirfields)
		if closest <= 2 * capReach then
			r = math.min(r, 0.45 * closest)
		end
		airbases[#airbases + 1] = { pos = cp.pos, r = r }
	end
	for _, list in ipairs({ self.enemyAirDefenses, self.enemyShips }) do
		for _, objective in ipairs(list) do
			local r = S.radarThreatRange(objective) -- live: dead radars no longer count (review A6)
			r = math.min(r, MAX_THREAT_RANGE_NM * NM)
			if r > MIN_ZONE_NM * NM then
				radarSams[#radarSams + 1] = { pos = objective.pos, r = r }
			end
		end
	end
	self._zones = { airbases = airbases, radarSams = radarSams }
	return self._zones
end

function State:eliminate(objective)
	removeItem(self.enemyAirDefenses, objective)
	removeItem(self.darkDefenses, objective)
	removeItem(self.enemyShips, objective)
	removeItem(self.threatening, objective)
	removeItem(self.detecting, objective)
	self._zones = nil
end

-- objectivefinder.py vulnerable_control_points (the BARCAP one, D11).
local function vulnerableFriendly(side, friendly, enemyAirfields)
	local out = {}
	local range = (S.meta.settings.airbase_threat_range or 100) * NM
	local randomise = RC.config.commander.randomThreatRange[side]
	for _, cp in ipairs(friendly) do
		if cp.type ~= "offmap" then
			if isFleet(cp) then
				out[#out + 1] = cp
			else
				local r = range
				-- D10: randint(1, 100) < aggressiveness -> the threat range counts as 0
				if randomise and C.random(1, 100) < aggressiveness(side, true) then
					r = 0
				end
				for _, airfield in ipairs(enemyAirfields) do
					if T.distance(cp.pos, airfield.pos) < r then
						out[#out + 1] = cp
						break
					end
				end
			end
		end
	end
	return out
end

local AGGRESSIVE_STANCE = { AGGRESSIVE = true, ELIMINATION = true, BREAKTHROUGH = true }

-- Income of one base (income.py, per control point): its own income plus the
-- rewards of its living buildings.
local function cpIncome(cp)
	local rewards = S.data.economy.rewards or {}
	local income = cp.src.incomePerTurn or 0
	for _, id in ipairs(cp.objectives) do
		local objective = S.objectives[id]
		local reward = objective and rewards[objective.category]
		if reward then
			for _, group in ipairs(objective.groups) do
				for _, unit in ipairs(group.units) do
					if unit.alive and (unit.kind == "static" or unit.kind == "scenery") then
						income = income + reward
					end
				end
			end
		end
	end
	return income
end

-- An air defence site whose every network site has lost its power: radar off, out
-- of MANTIS. It is no threat (until the power comes back), only a target.
local function isDark(objective)
	return RC.iads ~= nil and RC.iads.objectiveDark ~= nil and RC.iads.objectiveDark(objective) == true
end

C.isDark = isDark

local function isLongRangeSam(objective)
	local task = objective.src.task
	return objective.kind == "sam" and (task == "LORAD" or task == "MERAD") and (objective.src.threatRange or 0) > 0
end

-- Living, powered long-range radar SAM sites of `owner` whose reach covers `pos`.
local function samsCovering(owner, pos)
	local n = 0
	for _, objective in ipairs(S.objectiveList) do
		if objective.owner == owner and isLongRangeSam(objective) and aliveUnits(objective) > 0 and not isDark(objective)
			and T.distance(objective.pos, pos) <= S.threatRange(objective) then
			n = n + 1
		end
	end
	return n
end

C.samsCovering = samsCovering -- (rc_ops)

-- Did `record` ({ at = campaign s }) happen within the last `minutes`?
local function within(record, minutes)
	return record ~= nil and clock() - (record.at or -1e12) <= minutes * 60
end

local function describeParts(parts)
	local keys = {}
	for k in pairs(parts) do
		keys[#keys + 1] = k
	end
	table.sort(keys)
	local out = {}
	for _, k in ipairs(keys) do
		if math.abs(parts[k]) >= 0.5 then
			out[#out + 1] = string.format("%s %+.0f", k, parts[k])
		end
	end
	return table.concat(out, ", ")
end

local function supplyLevel(cp)
	if RC.logistics and RC.logistics.enabled() then
		return RC.logistics.level(cp)
	end
	return cp.supply or 1
end

---------------------------------------------------------------------------
-- Main effort (Foothold's target score, applied to enemy front bases)
---------------------------------------------------------------------------

-- Score of an enemy base as `side`'s main effort, its parts, and our base facing it.
function C.scoreMainEffort(side, cp)
	local pt = trait(side)
	local w = pt.mainEffort
	local enemy = T.enemy(side)
	local parts = {}
	parts.value = math.min(40, cpIncome(cp)) * w.value
	parts.airfield = ((cp.type == "airbase" and 25) or (cp.type == "fob" and 10) or 0) * w.airfield
	local ourBase, own = nil, -1
	for _, id in ipairs(cp.connected) do
		local other = S.cps[id]
		if other and other.owner == side then
			local d = T.deployable(other)
			if d > own then
				ourBase, own = other, d
			end
		end
	end
	local theirs = T.deployable(cp)
	local ratio = (theirs == 0) and 2 or math.min(2, math.max(0, own) / theirs)
	parts.weakness = (ratio / 2 * 40 + (1 - (cp.strength or 0.5)) * 30) * w.weakness
	parts.supply = ourBase and supplyLevel(ourBase) * 20 * w.supply or 0
	parts.sam = -math.min(140, 35 * samsCovering(enemy, cp.pos)) * w.sam
	parts.cover = math.min(40, 20 * samsCovering(side, cp.pos)) * w.ownCover
	local lost = S.commander.lost[side]
	parts.lost = (lost and lost.cp == cp.id and RC.config.commander.counterattack.enabled
		and within(lost, pt.counterattack.minutes)) and pt.counterattack.weight or 0
	local history = 0
	local size = RC.config.commander.mainEffort.history
	for i, h in ipairs(S.commander.history[side] or {}) do
		local age = size + 1 - i
		if h.cp == cp.id and (h.result == "stalled" or h.result == "redirected") then
			history = history - 25 * age
		elseif h.result == "captured" and indexOf(cp.connected, h.cp) then
			history = history + 15 * age
		end
	end
	parts.history = history
	local nearest = math.huge
	for _, other in ipairs(T.cpsOf(side)) do
		if other.type == "airbase" then
			nearest = math.min(nearest, T.distance(other.pos, cp.pos))
		end
	end
	parts.distance = (nearest < math.huge) and -math.min(20, T.nm(nearest) / 10) or 0
	local score = 100
	for _, v in pairs(parts) do
		score = score + v
	end
	return math.max(1, score), parts, ourBase
end

local function remember(side, cpId, result)
	-- The operation against that base ends with the main effort (rc_ops learns from it).
	local op = RC.ops and RC.ops.current(side)
	if op and op.cp == cpId then
		RC.ops.finish(side, result)
	end
	local list = S.commander.history[side]
	table.insert(list, 1, { cp = cpId, result = result })
	while #list > RC.config.commander.mainEffort.history do
		table.remove(list)
	end
end

-- Keeps or changes `side`'s main effort. Returns the enemy base, or nil.
function C.chooseMainEffort(side, enemies)
	local cfg = RC.config.commander.mainEffort
	local pt = trait(side)
	local enemy = T.enemy(side)
	local candidates = {}
	for _, cp in ipairs(enemies) do
		if cp.type ~= "offmap" and #T.frontEnemies(cp) > 0 then
			candidates[#candidates + 1] = cp
		end
	end
	if #candidates == 0 then
		for _, cp in ipairs(enemies) do
			if cp.type ~= "offmap" and not isFleet(cp) then
				candidates[#candidates + 1] = cp
			end
		end
	end
	if #candidates == 0 then
		S.commander.focus[side] = nil
		if RC.ops then
			RC.ops.sync(side, nil)
		end
		return nil
	end
	local scored = {}
	for _, cp in ipairs(candidates) do
		local score, parts = C.scoreMainEffort(side, cp)
		scored[#scored + 1] = { cp = cp, score = score, parts = parts }
	end
	table.sort(scored, function(a, b)
		if a.score ~= b.score then
			return a.score > b.score
		end
		return tostring(a.cp.id) < tostring(b.cp.id)
	end)

	local now = clock()
	local mem = S.commander.focus[side]
	local current = mem and S.cps[mem.cp]
	local keep = false
	if current and current.owner == enemy then
		keep = true
		local age = now - (mem.since or now)
		local counter = mem.counter and age <= pt.counterattack.minutes * 60
		if not counter and age >= cfg.maxHours * 3600 * pt.mainEffort.holdFactor then
			remember(side, mem.cp, "stalled")
			RC.dcs.log(string.format("commander %s: no progress toward %s after %.1f h; choosing a new main effort",
				side, current.name, age / 3600))
			keep = false
		elseif not counter and age >= cfg.minMinutes * 60 * pt.mainEffort.holdFactor then
			local currentScore, best = 1, nil
			for _, e in ipairs(scored) do
				if e.cp == current then
					currentScore = e.score
				elseif not best then
					best = e
				end
			end
			if best and best.score >= currentScore * cfg.switchRatio + cfg.switchMargin then
				mem.votes = (mem.votes or 0) + 1
			else
				mem.votes = 0
			end
			if mem.votes >= cfg.confirmations then
				remember(side, mem.cp, "redirected")
				RC.dcs.log(string.format("commander %s: %s now looks clearly better than %s (%.0f vs %.0f)",
					side, best.cp.name, current.name, best.score, currentScore))
				keep = false
			end
		end
	elseif mem and current then
		remember(side, mem.cp, current.owner == side and "captured" or "gone")
	end
	if not keep then
		local top = math.min(3, #scored)
		local total = 0
		for i = 1, top do
			total = total + scored[i].score
		end
		local roll = C.random() * total
		local pick = scored[top]
		for i = 1, top do
			roll = roll - scored[i].score
			if roll <= 0 then
				pick = scored[i]
				break
			end
		end
		mem = { cp = pick.cp.id, since = now, votes = 0, score = pick.score }
		S.commander.focus[side] = mem
		S.touch()
		RC.dcs.log(string.format("commander %s: main effort toward %s (score %.0f: %s)", side, pick.cp.name,
			pick.score, describeParts(pick.parts)))
	end
	local target = S.cps[mem.cp]
	for _, e in ipairs(scored) do
		if e.cp == target then
			mem.score = e.score
		end
	end
	if RC.ops then
		RC.ops.sync(side, target) -- a new main effort, or an operation that ran its time
	end
	return target
end

-- rc_ops reassessment: the main effort moves to `cp` at once (bad losses, a reinforced
-- target, the enemy players moved). The old one is remembered as redirected.
function C.redirectMainEffort(side, cp, why)
	local mem = S.commander.focus[side]
	if mem then
		remember(side, mem.cp, "redirected")
	end
	S.commander.focus[side] = { cp = cp.id, since = clock(), votes = 0, score = (C.scoreMainEffort(side, cp)) }
	S.touch()
	RC.dcs.log(string.format("commander %s: main effort redirected to %s: %s", side, cp.name, why))
	if RC.ops then
		RC.ops.begin(side, cp, "redirect")
	end
	C.requestPlan(side)
end

---------------------------------------------------------------------------
-- Counter-attack (Foothold's capture reaction)
---------------------------------------------------------------------------

-- `cp` changed hands (rc_ground calls this after the capture is done).
function C.onBaseLost(cp, oldOwner, newOwner)
	local now = clock()
	if oldOwner == "blue" or oldOwner == "red" then
		S.commander.lost[oldOwner] = { cp = cp.id, at = now }
	end
	if newOwner == "blue" or newOwner == "red" then
		S.commander.gained[newOwner] = { cp = cp.id, at = now }
	end
	local cfg = RC.config.commander
	if (oldOwner == "blue" or oldOwner == "red") and cfg.counterattack.enabled and cfg.mainEffort.enabled then
		local borders = false
		for _, id in ipairs(cp.connected) do
			local other = S.cps[id]
			if other and other.owner == oldOwner then
				borders = true
			end
		end
		if borders then
			local mem = S.commander.focus[oldOwner]
			if mem and mem.cp ~= cp.id then
				remember(oldOwner, mem.cp, "redirected")
			end
			S.commander.focus[oldOwner] = { cp = cp.id, since = now, votes = 0, counter = true }
			RC.dcs.log(string.format("commander %s: counter-attack toward %s (lost to %s)", oldOwner, cp.name, tostring(newOwner)))
		end
		C.needsPlan[oldOwner], C.urgent[oldOwner] = true, true
	end
	if newOwner == "blue" or newOwner == "red" then
		C.needsPlan[newOwner], C.urgent[newOwner] = true, true
	end
	S.touch()
end

---------------------------------------------------------------------------
-- Defensive plan (Foothold's defensive plan, applied to own bases)
---------------------------------------------------------------------------

-- Score of an own base as `side`'s defensive priority (0 when nothing threatens it).
function C.scoreDefense(side, cp)
	local enemy = T.enemy(side)
	local parts = {}
	local fronts = T.frontEnemies(cp)
	parts.front = (#fronts > 0) and 30 or 0
	local stance, momentum = 0, 0
	for _, other in ipairs(fronts) do
		local st = other.stances[cp.id]
		if st == "BREAKTHROUGH" then
			stance = math.max(stance, 60)
		elseif AGGRESSIVE_STANCE[st] then
			stance = math.max(stance, 40)
		end
		if RC.ground and RC.ground.momentumLead then
			momentum = math.max(momentum, RC.ground.momentumLead(other, cp) * 60)
		end
	end
	parts.stance, parts.momentum = stance, momentum
	parts.weak, parts.supply = 0, 0
	if #fronts > 0 then
		parts.weak = (1 - (cp.strength or 1)) * 40
		parts.supply = (1 - supplyLevel(cp)) * 30
	end
	parts.losses = math.min(60, lossesAt(side, cp.id) * 6)
	local theirs = S.commander.focus[enemy]
	parts.target = (theirs and theirs.cp == cp.id) and 50 or 0
	local aircraft = 0
	for _, sq in ipairs(S.squadronList) do
		if sq.cp == cp.id and sq.side == side then
			aircraft = aircraft + sq.owned
		end
	end
	parts.value = ((cp.type == "airbase" and 25) or (cp.type == "fob" and 10) or 0) + math.min(30, aircraft / 2)
		+ math.min(20, cpIncome(cp))
	local gained = S.commander.gained[side]
	parts.gained = (gained and gained.cp == cp.id and within(gained, trait(side).counterattack.minutes)) and 60 or 0
	-- Enemy players flying near it (Foothold's reactive pressure) and convoys that die
	-- on the roads that feed it (loss memory).
	local pcfg, mcfg = RC.config.commander.pressure, RC.config.commander.memory
	parts.players = (pcfg and pcfg.enabled) and math.min(60, C.pressureOn(side, cp.id) * pcfg.defenseWeight) or 0
	parts.roads = (mcfg and mcfg.enabled) and math.min(mcfg.convoyWeight, C.roadRisk(side, cp.id) * mcfg.convoyWeight) or 0
	-- Only a threat makes a base a candidate; its value then ranks it.
	local threat = parts.front + parts.stance + parts.momentum + parts.losses + parts.target + parts.gained
		+ parts.players + parts.roads
	if threat <= 0 then
		return 0, parts
	end
	return (threat + parts.weak + parts.supply + parts.value) * trait(side).defense.weight, parts
end

-- Keeps or changes `side`'s defensive priorities. Returns S.commander.defense[side].
function C.updateDefense(side, friendly)
	local cfg = RC.config.commander.defensivePlan
	local mem = S.commander.defense[side] or {}
	S.commander.defense[side] = mem
	if not cfg.enabled then
		mem.primary, mem.secondary = nil, nil
		return mem
	end
	local scored = {}
	for _, cp in ipairs(friendly) do
		if cp.type ~= "offmap" and not isFleet(cp) then
			local score, parts = C.scoreDefense(side, cp)
			if score >= cfg.threshold then
				scored[#scored + 1] = { cp = cp, score = score, parts = parts }
			end
		end
	end
	table.sort(scored, function(a, b)
		if a.score ~= b.score then
			return a.score > b.score
		end
		return tostring(a.cp.id) < tostring(b.cp.id)
	end)
	local now = clock()
	local current = mem.primary and S.cps[mem.primary]
	local currentScore = nil
	for _, e in ipairs(scored) do
		if e.cp == current then
			currentScore = e.score
		end
	end
	local best = scored[1]
	local keep = current ~= nil and current.owner == side and currentScore ~= nil
	if keep and best and best.cp ~= current then
		if now - (mem.since or now) >= cfg.minMinutes * 60 and best.score >= currentScore * trait(side).defense.switchRatio then
			mem.votes = (mem.votes or 0) + 1
			if mem.votes >= cfg.switchConfirmations then
				keep = false
			end
		else
			mem.votes = 0
		end
	end
	if not keep then
		if best then
			if mem.primary ~= best.cp.id then
				RC.dcs.log(string.format("commander %s: defensive priority %s (score %.0f: %s)", side, best.cp.name,
					best.score, describeParts(best.parts)))
			end
			mem.primary, mem.since, mem.votes = best.cp.id, now, 0
		else
			mem.primary = nil
		end
		S.touch()
	end
	mem.secondary = nil
	for _, e in ipairs(scored) do
		if e.cp.id ~= mem.primary then
			mem.secondary = e.cp.id
			break
		end
	end
	return mem
end

-- How much a base's supply, repairs and reinforcements are favoured (>= 1): the
-- base facing the main effort, the defensive priorities, a base just taken.
function C.supplyPriority(cp)
	local side = cp and cp.owner
	if side ~= "blue" and side ~= "red" then
		return 1
	end
	local pt = trait(side)
	local m = 1
	local focus = S.commander.focus[side]
	if focus and S.cps[focus.cp] and S.cps[focus.cp].owner == T.enemy(side) and indexOf(cp.connected, focus.cp) then
		m = math.max(m, pt.supply.mainEffort)
	end
	local def = S.commander.defense[side]
	if def then
		if def.primary == cp.id then
			m = math.max(m, pt.supply.defense)
		elseif def.secondary == cp.id then
			m = math.max(m, 1 + (pt.supply.defense - 1) / 2)
		end
	end
	local gained = S.commander.gained[side]
	if gained and gained.cp == cp.id and within(gained, pt.counterattack.minutes) then
		m = math.max(m, 1.5)
	end
	return m
end

---------------------------------------------------------------------------
-- Air posture (Foothold's conserve / pressure)
---------------------------------------------------------------------------

local function airReadiness(side)
	local owned, free = 0, 0
	for _, sq in ipairs(S.squadronList) do
		if sq.side == side then
			owned = owned + sq.owned
			free = free + math.max(0, sq.owned - (sq.committed or 0))
		end
	end
	local lost = recentAirLosses(side)
	return lost / math.max(1, owned + lost), (owned > 0) and free / owned or 0, lost, owned
end

-- "conserve", "normal" or "pressure" for `side` (held for a while once chosen).
function C.updatePosture(side)
	local cfg = RC.config.commander.posture
	if not cfg.enabled then
		C.posture[side] = { name = "normal" }
		return "normal"
	end
	local pt = trait(side)
	local lossRatio, spare, lost, owned = airReadiness(side)
	local enemyLoss = airReadiness(T.enemy(side))
	local enemyPosture = C.posture[T.enemy(side)]
	local wanted, reason = "normal", "no heavy losses"
	if lossRatio >= pt.posture.conserveLosses then
		wanted = "conserve"
		reason = string.format("lost %d of %d aircraft in the last %d min", lost, owned + lost, cfg.windowMinutes)
	elseif pt.posture.pressure and spare >= 0.6 and lossRatio < 0.05
		and (enemyLoss > lossRatio + 0.05 or (enemyPosture and enemyPosture.name == "conserve")) then
		wanted = "pressure"
		reason = string.format("%.0f %% of aircraft free, the enemy is losing more", spare * 100)
	end
	local now = RC.dcs.now()
	local current = C.posture[side]
	if current and current.name ~= wanted and now < (current.untilAt or 0) and wanted ~= "conserve" then
		return current.name -- held; heavy losses override the hold
	end
	if not current or current.name ~= wanted then
		local hold = cfg.holdMinutes[1] + C.random() * (cfg.holdMinutes[2] - cfg.holdMinutes[1])
		C.posture[side] = { name = wanted, untilAt = now + hold * 60, reason = reason }
		RC.dcs.log(string.format("commander %s: air posture %s (%s)", side, string.upper(wanted), reason))
	end
	return C.posture[side].name
end

function C.postureOf(side)
	return C.posture[side] and C.posture[side].name or "normal"
end

---------------------------------------------------------------------------
-- Player pressure (idea from Foothold's reactive red, applied to own bases)
---------------------------------------------------------------------------
-- Every pressure.checkSeconds, each enemy player in the air adds 3, 2 and 1 to the
-- three own bases nearest him within rangeNm (fighters and strikers counted apart).
-- The total is a threat in the defensive plan; a base where enemy fighters press
-- hard (capAt) gets one more BARCAP round for holdMinutes, then cooldownMinutes.
-- Mission seconds, not saved: the players are gone after a restart anyway.

C.pressure = { blue = {}, red = {} } -- cp id -> { total, fighters, strikers }
C.pressureCap = { blue = {}, red = {} } -- cp id -> { untilAt, cooldownUntil }
C.nextPressureAt = 0

local FIGHTER_ATTRIBUTES = { "Fighters", "Interceptors", "Multirole fighters" }

local function method(object, name, ...)
	if type(object) ~= "table" and type(object) ~= "userdata" then
		return nil
	end
	local ok, fn = pcall(function() return object[name] end)
	if not ok or type(fn) ~= "function" then
		return nil
	end
	local okCall, result = pcall(fn, object, ...)
	if okCall then
		return result
	end
	return nil
end

-- Players of `sideName` in an aircraft in the air: { pos, fighter, helicopter }.
function C.airbornePlayers(sideName)
	local out = {}
	if not (coalition and coalition.getPlayers and coalition.side) then
		return out
	end
	local id = (sideName == "blue") and coalition.side.BLUE or coalition.side.RED
	local ok, units = pcall(coalition.getPlayers, id)
	if not ok or type(units) ~= "table" then
		return out
	end
	for _, unit in ipairs(units) do
		local p = method(unit, "getPoint")
		local inAir = method(unit, "inAir")
		local desc = method(unit, "getDesc")
		desc = type(desc) == "table" and desc or {}
		local category = desc.category
		if p and inAir ~= false and (category == nil or category == 0 or category == 1) then
			local fighter = false
			if category ~= 1 and type(desc.attributes) == "table" then
				for _, a in ipairs(FIGHTER_ATTRIBUTES) do
					fighter = fighter or desc.attributes[a] == true
				end
			end
			out[#out + 1] = { pos = { x = p.x, y = p.z }, fighter = fighter, helicopter = category == 1 }
		end
	end
	return out
end

-- Pressure on each of `side`'s bases from the enemy's airborne players.
function C.measurePressure(side)
	local cfg = RC.config.commander.pressure
	local out = {}
	local range = cfg.rangeNm * NM
	local bases = {}
	for _, cp in ipairs(T.cpsOf(side)) do
		if cp.type ~= "offmap" then
			bases[#bases + 1] = cp
		end
	end
	for _, player in ipairs(C.airbornePlayers(T.enemy(side))) do
		local near = {}
		for _, cp in ipairs(bases) do
			local d = T.distance(player.pos, cp.pos)
			if d <= range then
				near[#near + 1] = { cp = cp, d = d }
			end
		end
		table.sort(near, function(a, b)
			if a.d ~= b.d then
				return a.d < b.d
			end
			return tostring(a.cp.id) < tostring(b.cp.id)
		end)
		for rank = 1, math.min(3, #near) do
			local id = near[rank].cp.id
			local row = out[id] or { total = 0, fighters = 0, strikers = 0 }
			out[id] = row
			local add = 4 - rank
			row.total = row.total + add
			if player.fighter then
				row.fighters = row.fighters + add
			else
				row.strikers = row.strikers + add
			end
		end
	end
	return out
end

function C.pressureOn(side, cpId)
	local row = C.pressure[side] and C.pressure[side][cpId]
	return row and row.total or 0
end

-- Time-gated (pressure.checkSeconds); rc_main calls it with the replan check.
function C.pressureTick(force)
	local cfg = RC.config.commander.pressure
	if not (cfg and cfg.enabled) then
		return
	end
	local now = RC.dcs.now()
	if not force and now < C.nextPressureAt then
		return
	end
	C.nextPressureAt = now + cfg.checkSeconds
	for _, side in ipairs({ "blue", "red" }) do
		local before = C.pressure[side] or {}
		local measured = C.measurePressure(side)
		C.pressure[side] = measured
		local changed = false
		for id, row in pairs(measured) do
			local was = before[id] and before[id].total or 0
			if (row.total >= cfg.capAt / 2) ~= (was >= cfg.capAt / 2) then
				changed = true
			end
			local cap = C.pressureCap[side][id]
			local cp = S.cps[id]
			if cp and row.total >= cfg.capAt and row.fighters > 0 and not (cap and now < cap.cooldownUntil) then
				C.pressureCap[side][id] = { untilAt = now + cfg.holdMinutes * 60,
					cooldownUntil = now + (cfg.holdMinutes + cfg.cooldownMinutes) * 60 }
				RC.dcs.log(string.format("commander %s: enemy players press %s (pressure %d: fighters %d, strikers %d); one more CAP there for %d min",
					side, cp.name, row.total, row.fighters, row.strikers, cfg.holdMinutes))
				C.urgent[side] = true
				changed = true
			end
		end
		for id, row in pairs(before) do
			if not measured[id] and row.total >= cfg.capAt / 2 then
				changed = true
			end
		end
		if changed then
			C.requestPlan(side)
		end
	end
end

---------------------------------------------------------------------------
-- Loss memory (idea from Foothold's battlefield intelligence)
---------------------------------------------------------------------------
-- S.commander.memory[side] = {
--   areas = { [base id] = { sorties, air, ground, other, at, seen } } -- packages into
--           the area of that base, and aircraft lost there by cause
--   roads = { ["from|to"] = { sent, lost, at, seen } } -- convoy trucks on that road
-- }
-- Numbers fade with halfLifeMinutes; a row unseen for forgetHours is dropped.
-- Campaign seconds, saved.

local function memoryCfg()
	local cfg = RC.config.commander.memory
	return cfg and cfg.enabled and cfg or nil
end

local function memoryOf(side)
	S.commander.memory = S.commander.memory or {}
	local mem = S.commander.memory[side]
	if type(mem) ~= "table" then
		mem = {}
		S.commander.memory[side] = mem
	end
	mem.areas = mem.areas or {}
	mem.roads = mem.roads or {}
	return mem
end

local function fade(row, now, cfg)
	if now - (row.seen or now) > cfg.forgetHours * 3600 then
		return false
	end
	local f = 0.5 ^ (math.max(0, now - (row.at or now)) / (cfg.halfLifeMinutes * 60))
	for k, v in pairs(row) do
		if type(v) == "number" and k ~= "at" and k ~= "seen" then
			row[k] = v * f
		end
	end
	row.at = now
	return true
end

local function memoryRow(list, key, fields, cfg)
	local now = clock()
	local row = list[key]
	if row and not fade(row, now, cfg) then
		row = nil
	end
	if not row then
		row = { at = now, seen = now }
		for _, f in ipairs(fields) do
			row[f] = 0
		end
		list[key] = row
	end
	row.seen = now
	return row
end

local AREA_FIELDS = { "sorties", "air", "ground", "other" }

-- The base whose area a package target lies in (the memory key).
function C.areaOf(target)
	if type(target) ~= "table" then
		return nil
	end
	if target.cpId ~= nil then
		return tostring(target.cpId)
	end
	if target.pos then
		local best, bestD = nil, math.huge
		for _, cp in ipairs(S.cpList) do
			local d = T.distance(cp.pos, target.pos)
			if d < bestD then
				best, bestD = cp, d
			end
		end
		return best and tostring(best.id) or nil
	end
	return nil
end

-- A package of `side` flew into `target`'s area (rc_air, at launch).
function C.noteSortie(side, target)
	local cfg, key = memoryCfg(), C.areaOf(target)
	if not cfg or not key or (side ~= "blue" and side ~= "red") then
		return
	end
	local row = memoryRow(memoryOf(side).areas, key, AREA_FIELDS, cfg)
	row.sorties = row.sorties + 1
	S.touch()
end

-- One of its aircraft was lost there. cause: "air", "ground" or "other". `from`:
-- the cause it was first written down with (a kill event that came late).
function C.noteSortieLoss(side, target, cause, from)
	local cfg, key = memoryCfg(), C.areaOf(target)
	if not cfg or not key or (side ~= "blue" and side ~= "red") then
		return
	end
	local row = memoryRow(memoryOf(side).areas, key, AREA_FIELDS, cfg)
	if from and row[from] then
		row[from] = math.max(0, row[from] - 1)
	end
	cause = (cause == "air" or cause == "ground") and cause or "other"
	row[cause] = row[cause] + 1
	S.touch()
end

-- Aircraft lost per sortie into `target`'s area: to enemy aircraft, to ground fire
-- (0..1). A loss of unknown cause counts half to each.
function C.areaRisk(side, target)
	local cfg, key = memoryCfg(), C.areaOf(target)
	local mem = S.commander.memory and S.commander.memory[side]
	local row = key and mem and mem.areas and mem.areas[key]
	if not cfg or not row then
		return 0, 0
	end
	if not fade(row, clock(), cfg) then
		mem.areas[key] = nil
		return 0, 0
	end
	local exposure = math.max(cfg.minSorties, row.sorties)
	local other = (row.other or 0) * 0.5
	return math.min(1, (row.air + other) / exposure), math.min(1, (row.ground + other) / exposure)
end

-- A convoy of `side` from base `fromId` to `toId` ended with `lost` of `sent` trucks.
function C.noteRoad(side, fromId, toId, sent, lost)
	local cfg = memoryCfg()
	if not cfg or (side ~= "blue" and side ~= "red") or not sent or sent <= 0 then
		return
	end
	local row = memoryRow(memoryOf(side).roads, tostring(fromId) .. "|" .. tostring(toId), { "sent", "lost" }, cfg)
	row.sent = row.sent + sent
	row.lost = row.lost + (lost or 0)
	S.touch()
end

-- Share of trucks lost on the worst road into base `toId` (0..1).
function C.roadRisk(side, toId)
	local cfg = memoryCfg()
	local mem = S.commander.memory and S.commander.memory[side]
	if not cfg or not mem or not mem.roads then
		return 0
	end
	local suffix = "|" .. tostring(toId)
	local worst, now = 0, clock()
	for key, row in pairs(mem.roads) do
		if string.sub(key, -#suffix) == suffix then
			if fade(row, now, cfg) then
				worst = math.max(worst, math.min(1, row.lost / math.max(4, row.sent)))
			else
				mem.roads[key] = nil
			end
		end
	end
	return worst
end

---------------------------------------------------------------------------
-- Hunters (idea from Foothold): an enemy player who keeps killing gets a pair of
-- fighters sent after him
---------------------------------------------------------------------------
-- Counted per player and life (a new life starts at his next birth). Past
-- hunter.groundKills ground or hunter.airKills air kills, each further kill has
-- hunter.chance of a hunt; one hunt per life, cooldownMinutes between hunts.
-- Helicopter pilots are not hunted. Mission seconds, not saved.

C.hunt = { kills = {}, done = {}, nextAt = {}, sent = 0 }

-- A player's new life (rc_events, birth): his count starts again.
function C.huntReset(unit)
	local name = method(unit, "getPlayerName")
	if name then
		C.hunt.kills[name], C.hunt.done[name] = nil, nil
	end
end

-- A kill event (rc_events). Returns true when a hunt was sent.
function C.huntKill(killer, victim)
	local cfg = RC.config.commander.hunter
	if not (cfg and cfg.enabled) then
		return false
	end
	local name = method(killer, "getPlayerName")
	local killerSide = method(killer, "getCoalition")
	local victimSide = method(victim, "getCoalition")
	if not name or not killerSide or not victimSide or killerSide == victimSide then
		return false
	end
	local desc = method(killer, "getDesc")
	if type(desc) == "table" and desc.category == 1 then
		return false -- helicopters are not hunted
	end
	local vdesc = method(victim, "getDesc")
	local air = type(vdesc) == "table" and (vdesc.category == 0 or vdesc.category == 1)
	local row = C.hunt.kills[name] or { ground = 0, air = 0 }
	C.hunt.kills[name] = row
	if air then
		row.air = row.air + 1
	else
		row.ground = row.ground + 1
	end
	local now = RC.dcs.now()
	if C.hunt.done[name] or now < (C.hunt.nextAt[name] or 0) then
		return false
	end
	if row.ground < cfg.groundKills and row.air < cfg.airKills then
		return false
	end
	if C.random() >= cfg.chance then
		return false
	end
	local hunters = T.enemy(RC.dcs.sideName(killerSide))
	if not (RC.air and RC.air.hunt) or not RC.air.hunt(hunters, killer, name) then
		return false
	end
	C.hunt.done[name] = true
	C.hunt.nextAt[name] = now + cfg.cooldownMinutes * 60
	C.hunt.sent = C.hunt.sent + 1
	return true
end

---------------------------------------------------------------------------
-- CAP on demand (Foothold's CAP slots and reactive CAP, with our own threat check)
---------------------------------------------------------------------------
-- Retribution puts a CAP over every base within reach of an enemy airfield, from
-- minute one. Here a side keeps cap.standing CAP stations while no enemy aircraft is
-- near, the first one cap.firstMinutes after the mission start (random per side, as
-- Foothold's CAP slots wait in the hangar). A base with enemy aircraft (AI flights
-- that are not support or transport, or players not in helicopters) within
-- cap.threatNm, or under player pressure, gets its CAP rounds as before. The CAP
-- limit of the executor (air.maxCapPackagesPerSide) still applies.
-- Mission seconds, not saved: every mission start opens quietly.

C.capReadyAt = { blue = nil, red = nil } -- mission s: the standing CAP may be planned
C.capAnnounced = { blue = false, red = false }
C.airThreat = { blue = {}, red = {} } -- cp id -> { n, nearest } (last check)
C.nextCapCheckAt = 0

local function capCfg()
	local cfg = RC.config.commander.cap
	return cfg and cfg.onDemand and cfg or nil
end

local A2A_TASKS = { BARCAP = true, TARCAP = true, SWEEP = true, ESCORT = true, INTERCEPTION = true }
local NO_THREAT_TASKS = { AEWC = true, REFUELING = true, RECOVERY = true, TRANSPORT = true }

-- Aircraft of `side`'s enemy in the air: { pos, fighter }.
function C.enemyAircraft(side)
	local out = {}
	local enemy = T.enemy(side)
	if RC.air and RC.air.flightPositions then
		local ok, list = pcall(RC.air.flightPositions)
		for _, f in ipairs(ok and type(list) == "table" and list or {}) do
			if f.side == enemy and not f.extra and not NO_THREAT_TASKS[f.task or ""] then
				out[#out + 1] = { pos = { x = f.x, y = f.y }, fighter = A2A_TASKS[f.task or ""] == true }
			end
		end
	end
	for _, p in ipairs(C.airbornePlayers(enemy)) do
		if not p.helicopter then
			out[#out + 1] = { pos = p.pos, fighter = p.fighter }
		end
	end
	return out
end

-- Own bases of `side` with enemy aircraft within cap.threatNm.
function C.measureAirThreat(side, aircraft)
	local cfg = RC.config.commander.cap
	local range = cfg.threatNm * NM
	aircraft = aircraft or C.enemyAircraft(side)
	local out = {}
	for _, cp in ipairs(T.cpsOf(side)) do
		if cp.type ~= "offmap" then
			for _, a in ipairs(aircraft) do
				local d = T.distance(a.pos, cp.pos)
				if d <= range then
					local row = out[cp.id] or { n = 0, nearest = d }
					out[cp.id] = row
					row.n = row.n + 1
					row.nearest = math.min(row.nearest, d)
				end
			end
		end
	end
	return out
end

-- Enemy fighters (AI air-to-air flights, fighter players) within `nm` of `pos`.
function C.enemyFightersNear(side, pos, nm)
	local n = 0
	for _, a in ipairs(C.enemyAircraft(side)) do
		if a.fighter and T.distance(a.pos, pos) <= nm * NM then
			n = n + 1
		end
	end
	return n
end

function C.standingCapReady(side)
	local cfg = RC.config.commander.cap
	if not C.capReadyAt[side] then
		local lo, hi = cfg.firstMinutes[1], cfg.firstMinutes[2]
		C.capReadyAt[side] = (lo + C.random() * (hi - lo)) * 60
	end
	return RC.dcs.now() >= C.capReadyAt[side]
end

-- Time-gated (cap.checkSeconds): a base that newly has enemy aircraft near, or the
-- standing CAP's time coming, replans the side soon.
function C.capTick(force)
	local cfg = capCfg()
	if not cfg then
		return
	end
	local now = RC.dcs.now()
	if not force and now < C.nextCapCheckAt then
		return
	end
	C.nextCapCheckAt = now + cfg.checkSeconds
	for _, side in ipairs({ "blue", "red" }) do
		local before = C.airThreat[side] or {}
		local threat = C.measureAirThreat(side)
		C.airThreat[side] = threat
		for id, row in pairs(threat) do
			if not before[id] and S.cps[id] then
				RC.dcs.log(string.format("commander %s: %d enemy aircraft within %d NM of %s (nearest %.0f NM): CAP there",
					side, row.n, cfg.threatNm, S.cps[id].name, row.nearest / NM))
				C.requestPlan(side)
				C.urgent[side] = true
			end
		end
		if not C.capAnnounced[side] and C.standingCapReady(side) then
			C.capAnnounced[side] = true
			RC.dcs.log(string.format("commander %s: the standing CAP may launch now (%.0f min after the start)",
				side, C.capReadyAt[side] / 60))
			C.requestPlan(side)
			C.urgent[side] = true
		end
	end
end

-- The replan check calls this (rc_main): player pressure and CAP on demand.
function C.watchTick()
	C.pressureTick()
	C.capTick()
	if RC.ops then
		RC.ops.tick() -- reassessment (time-gated: operations.reassessSeconds)
	end
end

-- Applied in buildState to the BARCAP bases Retribution's rule picked.
function C.capOnDemand(state)
	local cfg = capCfg()
	if not cfg then
		return
	end
	local side = state.side
	local threat = C.measureAirThreat(side)
	C.airThreat[side] = threat
	local now = RC.dcs.now()
	local rounds = state.barcapRounds or 1
	local order, need = {}, {}
	local function add(cp, n)
		if not need[cp.id] then
			order[#order + 1] = cp
			need[cp.id] = n
		end
	end
	-- 1. Bases with enemy aircraft near or under player pressure, nearest threat first.
	local hot = {}
	for _, cp in ipairs(T.cpsOf(side)) do
		local pressed = C.pressureCap[side] and C.pressureCap[side][cp.id] and now < C.pressureCap[side][cp.id].untilAt
		if cp.type ~= "offmap" and (threat[cp.id] or pressed) then
			hot[#hot + 1] = { cp = cp, d = threat[cp.id] and threat[cp.id].nearest or 0 }
		end
	end
	table.sort(hot, function(a, b)
		if a.d ~= b.d then
			return a.d < b.d
		end
		return tostring(a.cp.id) < tostring(b.cp.id)
	end)
	for _, h in ipairs(hot) do
		local n = state.barcapsNeeded[h.cp.id] or (isFleet(h.cp) and rounds * 2 or rounds)
		add(h.cp, math.max(1, n))
	end
	-- 2. The standing CAP, if no threatened base already has one: the first land base
	-- of Retribution's order (the defensive priority first), else the fleet.
	local ready = C.standingCapReady(side)
	local standing = ready and cfg.standing or 0
	for pass = 1, 2 do
		for _, cp in ipairs(state.barcapOrder) do
			if #order < standing and (pass == 1) ~= isFleet(cp) then
				add(cp, 1)
			end
		end
	end
	-- 3. A carrier or LHA keeps its own standing CAP from its deck (Retribution always
	-- covers the fleet; owner: the carrier mission must still work) - only when fighters
	-- are based on it. dcs.log 2026-11-29: an LHA with no fighters aboard got a standing
	-- CAP of F-16s from a land base, which with the carrier's and the front's took the
	-- side's whole aircraft budget.
	if ready and cfg.fleetStanding then
		for _, cp in ipairs(state.barcapOrder) do
			if isFleet(cp) and C.deckFighters(cp) then
				add(cp, 1)
			end
		end
	end
	state.capHot = #hot
	state.capQuiet = (#hot == 0)
	state.barcapOrder, state.barcapsNeeded = order, need
end

---------------------------------------------------------------------------
-- The live air tasking order: what is already queued or flying is covered
---------------------------------------------------------------------------

-- `entries`: { package =, launched = } from rc_air. Applies each package's effect to
-- the planning state and takes the aircraft of queued (not yet launched) ones out of
-- the free count (launched ones are already in sq.committed).
function C.applyActive(state, entries)
	local n = 0
	for _, entry in ipairs(entries or {}) do
		local package = entry.package
		local target, task = package.target, package.task
		if not entry.launched then
			for _, flight in ipairs(package.flights) do
				if state.free[flight.squadron] then
					state.free[flight.squadron] = math.max(0, state.free[flight.squadron] - flight.n)
				end
			end
		end
		if task == "BARCAP" then
			if state.barcapsNeeded[target.id] then
				state.barcapsNeeded[target.id] = math.max(0, state.barcapsNeeded[target.id] - 1)
			end
		elseif task == "AEWC" or task == "REFUELING" then
			local list = (task == "AEWC") and state.aewcTargets or state.refuelingTargets
			for i = #list, 1, -1 do
				if list[i].id == target.id then
					table.remove(list, i)
				end
			end
		elseif task == "RECOVERY" then
			if state.recoveryTargets[target.id] then
				state.recoveryTargets[target.id] = -1e9
			end
		elseif target.kind == "front" then
			for i = #state.vulnerableFronts, 1, -1 do
				if state.vulnerableFronts[i].key == target.id then
					table.remove(state.vulnerableFronts, i)
				end
			end
		elseif target.kind == "convoy" then
			for i = #state.enemyConvoys, 1, -1 do
				if state.enemyConvoys[i].name == target.id then
					table.remove(state.enemyConvoys, i)
				end
			end
		elseif target.kind == "ship" then
			for i = #(state.enemyShipping or {}), 1, -1 do
				if state.enemyShipping[i].name == target.id then
					table.remove(state.enemyShipping, i)
				end
			end
		elseif target.kind == "group" then
			-- A motorpool's vehicles (AttackMotorpools). rc_ground G.motorpoolsOf builds new
			-- target tables every pass, so the queued package's is not the same table: match
			-- by id (found by the Fulcrum Alert campaign: BAI on Fassberg's motorpool planned
			-- a second time against the queued ATO).
			local list = state.motorpoolTargets or {}
			for i = #list, 1, -1 do
				if list[i].id == target.id then
					table.remove(list, i)
				end
			end
			memberSets[list] = nil
		elseif target.kind == "cp" then
			removeItem(state.ocaTargets, S.cps[target.id])
		elseif target.kind == "objective" then
			local objective = S.objectives[target.id]
			if objective then
				if task == "DEAD" or task == "ANTISHIP" then
					state:eliminate(objective)
				else
					removeItem(state.strikeTargets, objective)
					removeItem(state.battlePositions, objective)
				end
			end
		end
		n = n + 1
	end
	state.covered = n
end

---------------------------------------------------------------------------
-- The planning state of one side
---------------------------------------------------------------------------

function C.buildState(side)
	local enemy = T.enemy(side)
	local settings = S.meta.settings
	local self = setmetatable({ side = side, enemy = enemy }, State)
	self.trait = trait(side)
	local friendly, enemies = T.cpsOf(side), T.cpsOf(enemy)
	self.friendly = friendly
	self.friendlyAirfields = {}
	for _, cp in ipairs(friendly) do
		if cp.type == "airbase" then
			self.friendlyAirfields[#self.friendlyAirfields + 1] = cp
		end
	end
	local enemyAirfields = {}
	for _, cp in ipairs(enemies) do
		if (cp.type == "airbase" and not cp.runwayDamaged) or isFleet(cp) then
			enemyAirfields[#enemyAirfields + 1] = cp
		end
	end
	self.enemyBarcaps = copyList(enemies)

	-- Main effort: the best-scoring enemy front base, held with hysteresis.
	C.focusPos = nil
	if RC.config.commander.mainEffort.enabled and #enemies > 0 then
		self.focus = C.chooseMainEffort(side, enemies)
		C.focusPos = self.focus and self.focus.pos or nil
	end
	-- Defensive plan: the most threatened own bases.
	local defense = C.updateDefense(side, friendly)
	self.defensePrimary = defense.primary and S.cps[defense.primary] or nil
	self.defenseSecondary = defense.secondary and S.cps[defense.secondary] or nil

	-- BARCAP rounds
	local rounds = math.ceil((settings.desired_player_mission_duration or 3600)
		/ (settings.desired_barcap_mission_duration or 3600))
	self.barcapsNeeded, self.barcapOrder = {}, {}
	self.barcapRounds = rounds
	local vulnerable = vulnerableFriendly(side, friendly, enemyAirfields)
	-- The defensive priority gets a CAP even where no enemy airfield reaches it (a front base).
	if self.defensePrimary and not indexOf(vulnerable, self.defensePrimary) and T.hasActiveFront(self.defensePrimary) then
		vulnerable[#vulnerable + 1] = self.defensePrimary
	end
	local limit = RC.config.commander.maxBarcapBases
	if limit and limit > 0 then
		limit = limit + (self.trait.defense.extraBarcap or 0)
		local keyed = {}
		for i, cp in ipairs(vulnerable) do
			local d
			if isFleet(cp) then
				d = -1
			elseif cp == self.defensePrimary then
				d = -0.75
			elseif cp == self.defenseSecondary then
				d = -0.5
			else
				d = nearestDistance(cp.pos, enemies)
			end
			keyed[i] = { cp = cp, d = d, i = i }
		end
		table.sort(keyed, function(a, b)
			if a.d ~= b.d then
				return a.d < b.d
			end
			return a.i < b.i
		end)
		vulnerable = {}
		local land = 0
		for _, k in ipairs(keyed) do
			if isFleet(k.cp) then
				vulnerable[#vulnerable + 1] = k.cp
			elseif land < limit then
				land = land + 1
				vulnerable[#vulnerable + 1] = k.cp
			end
		end
	end
	for _, cp in ipairs(vulnerable) do
		self.barcapsNeeded[cp.id] = isFleet(cp) and rounds * 2 or rounds
		self.barcapOrder[#self.barcapOrder + 1] = cp
	end
	-- Player pressure: a base where enemy fighters press hard gets one more CAP round
	-- (outside the maxBarcapBases limit).
	local now = RC.dcs.now()
	self.pressured = 0
	for id, cap in pairs(C.pressureCap[side] or {}) do
		local cp = S.cps[id]
		if cp and cp.owner == side and now < cap.untilAt then
			if not self.barcapsNeeded[id] then
				self.barcapsNeeded[id] = 0
				self.barcapOrder[#self.barcapOrder + 1] = cp
			end
			self.barcapsNeeded[id] = self.barcapsNeeded[id] + 1
			self.pressured = self.pressured + 1
		end
	end
	-- CAP on demand: only threatened bases and the standing CAP keep their rounds.
	C.capOnDemand(self)

	-- Enemy objectives. Dark air defences (no power) are targets, not threats; culled
	-- objectives (not in DCS) are not targets (a culled SAM still counts as a threat).
	self.enemyAirDefenses, self.enemyShips, self.strikeTargets, self.darkDefenses = {}, {}, {}, {}
	local seenBuilding = {}
	for _, objective in ipairs(S.objectiveList) do
		if objective.owner == enemy and aliveUnits(objective) > 0 then
			if objective.kind == "sam" or objective.kind == "ewr" then
				if isDark(objective) then
					self.darkDefenses[#self.darkDefenses + 1] = objective
				else
					self.enemyAirDefenses[#self.enemyAirDefenses + 1] = objective
				end
			elseif objective.kind == "ship" or objective.kind == "carrier" or objective.kind == "lha" then
				self.enemyShips[#self.enemyShips + 1] = objective
			elseif objective.kind == "building" and objective.category ~= "fob" and not objective.virtual
				and not seenBuilding[objective.name]
				and (not objective.src.isIads or RC.config.commander.strikeIadsBuildings) then
				seenBuilding[objective.name] = true
				self.strikeTargets[#self.strikeTargets + 1] = objective
			end
		end
	end
	self.liveDefenses = {} -- shared by all clones; never shrinks during a pass
	for _, list in ipairs({ self.enemyAirDefenses, self.enemyShips }) do
		for _, objective in ipairs(list) do
			self.liveDefenses[#self.liveDefenses + 1] = objective
		end
	end
	local function posOf(item)
		return item.pos
	end
	local strikeBias = self.trait.strikeBias or {}
	self.strikeTargets = sortByRange(self.strikeTargets, friendly, posOf, function(o)
		return strikeBias[o.category]
	end)

	-- OCA targets: enemy airfields/FOBs with enough aircraft present
	local present = {}
	for _, sq in ipairs(S.squadronList) do
		present[sq.cp] = (present[sq.cp] or 0) + sq.owned
	end
	self.ocaTargets = {}
	local minAircraft = settings.oca_target_autoplanner_min_aircraft_count or 20
	for _, cp in ipairs(enemies) do
		-- (or with aircraft parked in the open, rc_parked: owner, "enemy oca strikes should
		-- also target friendly planes")
		local parked = RC.parked and RC.config.parked.enabled and RC.parked.countAt(cp.id, cp.owner) or 0
		if (cp.type == "airbase" or cp.type == "fob") and ((present[cp.id] or 0) >= minAircraft or parked > 0) then
			self.ocaTargets[#self.ocaTargets + 1] = cp
		end
	end
	self.ocaTargets = sortByRange(self.ocaTargets, friendly, posOf)

	-- AEW&C and tanker stations: distance to the enemy's airbase threat circles
	self.fleetCps, self.recoveryTargets = {}, {}
	self.aewcTargets, self.refuelingTargets = {}, {}
	local farthest, farthestD, closest, closestD = nil, -math.huge, nil, math.huge
	local closestLand, closestLandD = nil, math.huge
	for _, cp in ipairs(friendly) do
		if isFleet(cp) then
			self.fleetCps[#self.fleetCps + 1] = cp
			self.recoveryTargets[cp.id] = 0
			if cp.type == "carrier" then
				self.aewcTargets[#self.aewcTargets + 1] = cp
			end
		end
		if cp.type ~= "offmap" then
			local d = nearestDistance(cp.pos, enemies)
			if d > farthestD then
				farthest, farthestD = cp, d
			end
			if d < closestD then
				closest, closestD = cp, d
			end
			if d < closestLandD and not isFleet(cp) then
				closestLand, closestLandD = cp, d
			end
		end
	end
	-- Owner (MP test): at least one AEW&C within 100 NM of the front, with an escort.
	-- Retribution anchors the land AEW&C at the base farthest from the enemy; here it
	-- is the base nearest the enemy, and rc_air.supportStation keeps its racetrack
	-- inside support.awacs.maxFrontNm of the front (a carrier's AEW&C stays as it was).
	local forward = closestLand or closest
	if forward then
		addUnique(self.aewcTargets, forward)
	end
	self.aewcForward = forward
	if closest then
		self.refuelingTargets[1] = closest
	end

	-- Priority queue of enemy CPs: with an active front first, then nearest, isolated last
	local front, rest, isolated = {}, {}, {}
	for _, cp in ipairs(enemies) do
		if #T.frontEnemies(cp) > 0 then
			front[#front + 1] = cp
		elseif #cp.connected == 0 then
			isolated[#isolated + 1] = cp
		else
			rest[#rest + 1] = cp
		end
	end
	self.priorityQueue = front
	for _, cp in ipairs(sortByRange(rest, friendly, posOf)) do
		self.priorityQueue[#self.priorityQueue + 1] = cp
	end
	for _, cp in ipairs(isolated) do
		self.priorityQueue[#self.priorityQueue + 1] = cp
	end
	self.priorityCp = self.priorityQueue[1]

	-- D1 fixed (owner decision): the ENEMY's convoys are the interdiction targets.
	self.enemyConvoys = RC.ground.convoysOf(enemy)
	-- theaterstate.py enemy_shipping: the enemy's cargo convoys at sea (rc_shipping).
	self.enemyShipping = (RC.shipping and RC.shipping.convoysOf) and RC.shipping.convoysOf(enemy) or {}
	-- objectivefinder.py motorpool_targets: the enemy's motorpools (RC's own forward
	-- vehicle parks, rc_ground), nearest to our bases first.
	self.motorpoolTargets = {}
	if RC.config.commander.motorpools ~= false and RC.ground.motorpoolsOf then
		self.motorpoolTargets = sortByRange(RC.ground.motorpoolsOf(enemy), friendly, function(t) return t.pos end)
	end
	-- theaterstate.py vulnerable_control_points (the air assault one): enemy and
	-- neutral bases next to one of ours with no defender left (rc_ground).
	self.assaultTargets = {}
	local aa = RC.config.commander.airAssault
	if aa and aa.enabled and RC.ground.undefended then
		for _, cp in ipairs(S.cpList) do
			if cp.owner ~= side and cp.type ~= "offmap" and not isFleet(cp) and cp.capturable then
				local adjacent = false
				for _, id in ipairs(cp.connected or {}) do
					adjacent = adjacent or (S.cps[id] and S.cps[id].owner == side)
				end
				if adjacent and RC.ground.undefended(cp) then
					self.assaultTargets[#self.assaultTargets + 1] = cp
				end
			end
		end
		self.assaultTargets = sortByRange(self.assaultTargets, friendly, function(cp) return cp.pos end)
	end

	-- Fronts: one per connected pair (own base, enemy base). Stances start unset.
	-- The stance judgement (+-stanceJitter) is rolled once per stance decision and
	-- kept with the front's stance record.
	self.activeFronts, self.vulnerableFronts, self.frontStances = {}, {}, {}
	local h = human()
	local lost = S.commander.lost[side]
	local counterOn = RC.config.commander.counterattack.enabled and lost ~= nil
		and within(lost, self.trait.counterattack.minutes)
	for _, cp in ipairs(friendly) do
		for _, other in ipairs(T.frontEnemies(cp)) do
			local key = cp.id .. "|" .. other.id
			local record = S.commander.stances[key]
			if not record then
				record = {}
				S.commander.stances[key] = record
			end
			if h and not record.judgement then
				record.judgement = 1 + (C.random() * 2 - 1) * h.stanceJitter
			end
			local front = { key = key, friendly = cp, enemy = other, judgement = h and record.judgement or 1,
				counterattack = (counterOn and lost.cp == other.id) or nil }
			self.activeFronts[#self.activeFronts + 1] = front
			self.vulnerableFronts[#self.vulnerableFronts + 1] = front
		end
	end
	-- Enemy battle positions: living vehicle groups at enemy bases; "blocking" when
	-- within the capture distance of their base (battlepositions.py). Culled groups
	-- are not targets.
	self.battlePositions = {}
	local captureDistance = S.data.rules.captureRadius or 3000
	for _, objective in ipairs(S.objectiveList) do
		if objective.owner == enemy and objective.kind == "vehicleGroup" and aliveUnits(objective) > 0
			and not objective.virtual then
			local base = S.cps[objective.cp]
			objective.blocking = base ~= nil and T.distance(objective.pos, base.pos) < captureDistance
			self.battlePositions[#self.battlePositions + 1] = objective
		end
	end

	-- Persistent lists: shared by every clone (this is how "kill the SAM first" emerges)
	self.threatening, self.detecting = {}, {}

	-- Aircraft free for this planning pass: owned minus already flying
	self.free = {}
	self.baseLoad = {} -- base id -> flights planned from it this pass (shared like `free`)
	for _, sq in ipairs(S.squadronList) do
		if sq.side == side then
			self.free[sq.id] = math.max(0, sq.owned - (sq.committed or 0))
		end
	end
	-- What is already queued or flying is covered (plan section 7, turnless note).
	local active = RC.config.commander.planAgainstActive and RC.air and RC.air.activePackages and RC.air.activePackages(side)
	if active then
		C.applyActive(self, active)
	end
	-- CAPs over land bases that may still launch (rc_air: the CAP limit and what is up).
	self.capRoom = {}
	if RC.config.commander.cap.planWithinLimit and RC.air and RC.air.cap then
		local up = 0
		for _, entry in ipairs(active or {}) do
			local over = entry.package.task == "BARCAP" and S.cps[entry.package.target.id]
			if over and not isFleet(over) then
				up = up + 1
			end
		end
		self.capRoom.land = math.max(0, RC.air.cap("cap", side) - up)
	end
	return self
end

---------------------------------------------------------------------------
-- Squadron choice and package fulfilment (airwing.py:61, packagefulfiller.py:160)
---------------------------------------------------------------------------

-- Owner decision: a tanker squadron based on a carrier (S-3B) flies recovery
-- tanking for its ship and nothing else.
local function isCarrierTanker(sq)
	if not RC.config.commander.carrierTankersRecoveryOnly or sq.primaryTask ~= "REFUELING" then
		return false
	end
	local base = S.cps[sq.cp]
	return base ~= nil and isFleet(base)
end

-- Anti-radiation tasks need an anti-radiation loadout: a squadron without a
-- Retribution SEAD/DEAD payload for its aircraft does not fly them.
local ARM_TASKS = { SEAD = true, SEAD_ESCORT = true, SEAD_SWEEP = true }
local ARM_PAYLOADS = { "SEAD", "SEAD_ESCORT", "SEAD_SWEEP", "DEAD" }

-- A squadron at an off-map spawn has no AIRWING (the converter builds none there:
-- Retribution starts those flights in the air, rc_air does not), so it flies nothing.
-- Five-Day War's A-50, IL-78M and Tu-22M3 at Shaykovka got packages every plan that
-- never launched, and their AEW&C and tanker took support slots from the rest.
function C.grounded(sq)
	local base = S.cps[sq.cp]
	return base ~= nil and base.type == "offmap" and not base.src.mooseWarehouse
end

-- Start line (rc_main): squadrons that cannot fly in this mission.
function C.groundedLine(side)
	local names = {}
	for _, sq in ipairs(S.squadronList) do
		if sq.side == side and (sq.owned or 0) > 0 and C.grounded(sq) then
			names[#names + 1] = string.format("%s (%s at %s)", sq.name, sq.aircraft, S.cps[sq.cp].name)
		end
	end
	if #names == 0 then
		return nil
	end
	return string.format("commander %s: %d squadron(s) at an off-map spawn cannot fly in DCS (no airfield to take off from): %s;"
		.. " base them on a rear airfield in the campaign", side, #names, table.concat(names, ", "))
end

local function canFlyUncached(sq, task)
	if C.grounded(sq) then
		return false
	end
	if isCarrierTanker(sq) then
		return task == "RECOVERY"
	end
	if ARM_TASKS[task] then
		local templates = sq.src.templates or {}
		local payloads = (S.data.unitTypes.aircraft[sq.aircraft] or {}).payloads or {}
		local armed = false
		for _, name in ipairs(ARM_PAYLOADS) do
			-- `arm` = anti-radiation missiles in that loadout (converter); data from
			-- an older converter has no count and is taken on trust.
			if templates[name] and payloads[name] and (payloads[name].arm == nil or payloads[name].arm > 0) then
				armed = true
			end
		end
		if not armed then
			return false
		end
	end
	if sq.primaryTask == task then
		return true
	end
	return contains(sq.autoTasks, task)
end

-- Speed: a planning pass asks canFly the same questions thousands of times. The
-- answer depends only on the squadron's tasks, payloads and home ship, so it is
-- kept for one pass (C.beginPlan clears it), with the squadrons of each side that
-- can fly each task, in S.squadronList order.
local flyCache, flyLists = {}, {}

function C.clearFlyCache()
	flyCache, flyLists = {}, {}
end

local function canFly(sq, task)
	local per = flyCache[sq]
	if not per then
		per = {}
		flyCache[sq] = per
	end
	local answer = per[task]
	if answer == nil then
		answer = canFlyUncached(sq, task)
		per[task] = answer
	end
	return answer
end

local function squadronsFor(side, task)
	local key = side .. "|" .. task
	local list = flyLists[key]
	if not list then
		list = {}
		for _, sq in ipairs(S.squadronList) do
			if sq.side == side and canFly(sq, task) then
				list[#list + 1] = sq
			end
		end
		flyLists[key] = list
	end
	return list
end

local SUPPORT_TASKS = { BARCAP = true, AEWC = true, REFUELING = true, RECOVERY = true, ESCORT = true, TARCAP = true }

local function anySquadronFor(side, task)
	return squadronsFor(side, task)[1] ~= nil
end

-- Heavy bombers (commander.bombers): is `info` (an aircraft type) one?
local heavyTypes
function C.isHeavyBomber(info)
	if not heavyTypes then
		heavyTypes = {}
		for _, t in ipairs(RC.config.commander.bombers and RC.config.commander.bombers.types or {}) do
			heavyTypes[t] = true
		end
	end
	return info ~= nil and heavyTypes[info.dcsType] == true
end

-- The side's bomber doctrine (personality trait `bombers`).
local function bomberTrait(state)
	return (state.trait and state.trait.bombers) or (RC.personality.of(state.side).bombers) or {}
end

-- Best squadron with `n` free aircraft: score = primary mismatch + distance / 75 NM
-- (+ the aircraft-priority term of D4, from the type's taskPriorities, higher first).
-- Heavy bombers count the personality's bombers.prefer[task] NM closer, may fly at
-- least commander.bombers.minRangeNm on those tasks, and keep bombers.reserveShare back.
-- `bomberOnly`: heavy bombers only (a bomber raid, packageTask).
-- Aircraft of `sq` kept out of a `task` package (the side's reserveShare; heavy
-- bombers: their doctrine's bombers.reserveShare if it has one).
local function reserveOf(state, sq, task)
	if SUPPORT_TASKS[task] then
		return 0
	end
	local share = state.trait and state.trait.reserveShare or RC.config.commander.reserveShare
	if C.isHeavyBomber(S.data.unitTypes.aircraft[sq.aircraft]) then
		share = bomberTrait(state).reserveShare or share
	end
	return math.ceil(sq.owned * share)
end

local function bestSquadron(state, pos, task, n, bomberOnly)
	local bcfg = RC.config.commander.bombers or {}
	local bt = bomberTrait(state)
	local preferNm = bt.prefer and bt.prefer[task]
	local best, bestScore = nil, nil
	for _, sq in ipairs(squadronsFor(state.side, task)) do
		local isHeavy = C.isHeavyBomber(S.data.unitTypes.aircraft[sq.aircraft])
		local reserve = reserveOf(state, sq, task)
		if (state.free[sq.id] or 0) >= n + reserve
			and (not sq.pilotLimit or sq.pilots >= n)
			and not (bomberOnly and not isHeavy) then
			local base = S.cps[sq.cp]
			local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
			local distance = base and T.distance(base.pos, pos) or math.huge
			local usable = base and base.owner == state.side and not base.runwayDamaged
			-- Plan 10.5: a base without fuel (or ammo, for attacks) flies nothing.
			if usable and not RC.logistics.canFly(sq, n, task) then
				usable = false
			end
			if usable and task == "RECOVERY" and isCarrierTanker(sq) then
				usable = T.distance(base.pos, pos) < 1000 -- its own ship only
			end
			local heavy = preferNm ~= nil and isHeavy
			local range = info.maxMissionRange
			if range and heavy then
				range = math.max(range, (bcfg.minRangeNm or 0) * 1852)
			end
			if usable and (not range or distance <= range) then
				local priority = info.taskPriorities and info.taskPriorities[task] or 0
				-- Spreading (owner, after the opening traffic jams): every flight already
				-- planned from that base this pass makes it look spreadNm farther away.
				local load = state.baseLoad and state.baseLoad[sq.cp] or 0
				local spread = load * (RC.config.commander.cap and RC.config.commander.cap.spreadNm or 0)
				local score = (sq.primaryTask ~= task and 1 or 0) + (T.nm(distance) + spread) / 75 - priority / 100000
				if heavy then
					score = score - preferNm / 75
				end
				if not bestScore or score < bestScore or (score == bestScore and sq.id < best.id) then
					best, bestScore = sq, score
				end
			end
		end
	end
	return best
end

local function request(side, near, task, number)
	local list = RC.procurement.requests[side]
	for _, r in ipairs(list) do -- Retribution keeps these in an ordered set
		if r.near == near and r.task == task and r.number == number then
			return
		end
	end
	list[#list + 1] = { near = near, task = task, number = number }
end

-- Gives a package's aircraft back to the planning pass.
function C.unfulfil(state, package)
	for _, flight in ipairs(package.flights) do
		state.free[flight.squadron] = (state.free[flight.squadron] or 0) + flight.n
		if state.baseLoad and flight.base and state.baseLoad[flight.base] then
			state.baseLoad[flight.base] = math.max(0, state.baseLoad[flight.base] - 1)
		end
	end
end

-- Main flights the personality's `raids` trait makes bigger (strike and runway attack).
local RAID_TASKS = { STRIKE = true, OCA_RUNWAY = true }
-- Packages whose escorts raids.escortAll always wants.
local RAID_ESCORTED = { STRIKE = true, OCA_RUNWAY = true, OCA_AIRCRAFT = true, DEAD = true }

-- proposals: array of { task = , n = , escort = nil | "AirToAir" | "Sead" | "Refuel" }.
-- Returns a package, or nil (aircraft released, procurement requests filed).
function C.fulfil(state, target, proposals, purchaseMultiplier)
	local side = state.side
	local raids = trait(side).raids or {}
	local flights, reserved, missing = {}, {}, false
	local nearId = target.cpId
	local function reserve(sq, n)
		state.free[sq.id] = state.free[sq.id] - n
		reserved[#reserved + 1] = { sq = sq, n = n }
		if state.baseLoad then
			state.baseLoad[sq.cp] = (state.baseLoad[sq.cp] or 0) + 1
		end
	end
	local function release()
		for _, r in ipairs(reserved) do
			state.free[r.sq.id] = state.free[r.sq.id] + r.n
			if state.baseLoad and state.baseLoad[r.sq.cp] then
				state.baseLoad[r.sq.cp] = math.max(0, state.baseLoad[r.sq.cp] - 1)
			end
		end
	end
	local function planFlight(p, pos)
		local sq = bestSquadron(state, pos, p.task, p.n, p.bomberOnly)
		if not sq then
			return false
		end
		-- A bomber main flight: at least the doctrine's cell (bombers.minFlight) when the
		-- squadron has the aircraft.
		local n = p.n
		local bt = bomberTrait(state)
		if not p.escort and (bt.minFlight or 0) > n and bt.prefer and bt.prefer[p.task]
			and C.isHeavyBomber(S.data.unitTypes.aircraft[sq.aircraft])
			and (state.free[sq.id] or 0) >= bt.minFlight + reserveOf(state, sq, p.task)
			and (not sq.pilotLimit or sq.pilots >= bt.minFlight) then
			n = bt.minFlight
		end
		reserve(sq, n)
		flights[#flights + 1] = { squadron = sq.id, task = p.task, n = n, escort = p.escort, base = sq.cp,
			bomberOnly = p.bomberOnly }
		return true
	end
	-- A main flight: a raid personality first tries it at raids.minFlightSize, then as
	-- proposed (a squadron short of aircraft never scrubs the package).
	local function planMain(p, pos)
		local minN = raids.minFlightSize or 0
		if RAID_TASKS[p.task] and minN > (p.n or 0) and planFlight({ task = p.task, n = minN, bomberOnly = p.bomberOnly }, pos) then
			return true
		end
		return planFlight(p, pos)
	end

	local escorts = {}
	for _, p in ipairs(proposals) do
		if p.escort then
			escorts[#escorts + 1] = p
		elseif missing then
			-- Only to file the request (packagefulfiller step 3).
			if anySquadronFor(side, p.task) and not bestSquadron(state, target.pos, p.task, p.n) then
				request(side, nearId, p.task, p.n * (purchaseMultiplier or 1))
			end
		elseif not anySquadronFor(side, p.task) then
			missing = true -- nobody can ever fly it: no request
		elseif not planMain(p, target.pos) then
			missing = true
			if not p.bomberOnly then -- (a bomber raid that cannot fly is no reason to buy)
				request(side, nearId, p.task, p.n * (purchaseMultiplier or 1))
			end
		end
	end
	if missing or #flights == 0 then
		release()
		return nil
	end
	-- Raid personality: more main flights on the same target, from any squadron that
	-- can fly them. Optional: when none is free the package flies as it is.
	local extra = (raids.strikeFlights or 1) - 1
	if extra > 0 then
		local mains = {}
		for _, f in ipairs(flights) do
			if RAID_TASKS[f.task] then
				mains[#mains + 1] = { task = f.task, n = f.n, bomberOnly = f.bomberOnly }
			end
		end
		for _, m in ipairs(mains) do
			for _ = 1, extra do
				if not planFlight(m, target.pos)
					and not (m.n > 2 and planFlight({ task = m.task, n = 2, bomberOnly = m.bomberOnly }, target.pos)) then
					break
				end
			end
		end
	end

	-- check_needed_escorts: straight line from the primary flight's base to the target
	local primaryBase = S.cps[flights[1].base]
	local zones = state:zones()
	local need = {
		AirToAir = crosses(zones.airbases, primaryBase.pos, target.pos),
		Sead = crosses(zones.radarSams, primaryBase.pos, target.pos),
		Refuel = false,
	}
	-- A tanker or AEW&C station that no friendly long-range SAM covers gets its
	-- fighters as a HAVCAP (owner, after the Golan Heights run); one under SAM cover
	-- does without. The station is searched in rc_air.supportStation. The forward
	-- AEW&C (target.forward, within 100 NM of the front) always has its escort (owner).
	local mainTask = flights[1].task
	if mainTask == "AEWC" or mainTask == "REFUELING" then
		local station = RC.air.supportStation and RC.air.supportStation(side, target.pos, mainTask, target.forward)
		need.AirToAir = (target.forward and true) or not (station and station.covered)
	end
	if RC.config.fixes.tankerEscorts then -- D3 (owner decision): tanker when far from base
		local info = S.data.unitTypes.aircraft[S.squadrons[flights[1].squadron].aircraft] or {}
		if info.maxMissionRange then
			need.Refuel = T.distance(primaryBase.pos, target.pos) > 0.6 * info.maxMissionRange
		end
	end
	-- Loss memory (Foothold's battlefield intelligence): into an area where this
	-- side's flights keep being shot down, an escort flies even where the threat
	-- circles want none. Such an escort is optional: missing, it does not scrub.
	local optional = {}
	local memo = RC.config.commander.memory
	if memo and memo.enabled and mainTask ~= "AEWC" and mainTask ~= "REFUELING" and mainTask ~= "RECOVERY" then
		local airRisk, groundRisk = C.areaRisk(side, target)
		if airRisk >= memo.escortAt and not need.AirToAir then
			need.AirToAir, optional.AirToAir = true, true
		end
		if groundRisk >= memo.escortAt and not need.Sead then
			need.Sead, optional.Sead = true, true
		end
	end
	-- Raid personality: SEAD and fighters with every raid and DEAD package (optional,
	-- like the loss memory's: a missing escort does not scrub it).
	local raidEscort = {} -- (not counted as loss-memory escorts)
	if raids.escortAll and RAID_ESCORTED[mainTask] then
		for _, kind in ipairs({ "Sead", "AirToAir" }) do
			if not need[kind] then
				need[kind], optional[kind], raidEscort[kind] = true, true, true
			end
		end
	end
	-- A bomber raid into medium-SAM cover (personality bombers.over = "medium") needs its
	-- SEAD escort: not optional, and without one there is no raid.
	if proposals.seadRequired then
		need.Sead, optional.Sead, raidEscort.Sead = true, nil, nil
	end
	local remembered = 0
	-- Owner request after the pre2 run (lag): at most commander.escortsPerKind escort
	-- flights of each kind per package. Retribution proposes SEAD_ESCORT, SEAD_SWEEP
	-- and SEAD for one DEAD package; in MOOSE they all fly the same SEAD mission.
	local perKind = RC.config.commander.escortsPerKind
	local kinds = {}
	for _, p in ipairs(escorts) do
		local full = perKind and perKind > 0 and (kinds[p.escort] or 0) >= perKind
		if need[p.escort] and not full and anySquadronFor(side, p.task) then
			kinds[p.escort] = (kinds[p.escort] or 0) + 1
			local planned = planFlight(p, target.pos)
			if planned and optional[p.escort] and not raidEscort[p.escort] then
				remembered = remembered + 1
			end
			if not planned and not optional[p.escort] then
				if p.escort ~= "Refuel" then -- a missing tanker does not scrub the package
					request(side, nearId, p.task, p.n)
					release()
					return nil
				end
			end
		end
	end
	if proposals.seadRequired then
		local sead = false
		for _, f in ipairs(flights) do
			sead = sead or f.escort == "Sead"
		end
		if not sead then -- (no squadron could fly it at all)
			release()
			return nil
		end
	end
	-- CAP on demand: the fighters of an AEW&C or tanker package stay on the ground
	-- until enemy fighters come within cap.escortThreatNm of its station (rc_air).
	local capc = capCfg()
	if capc and capc.escortOnThreat and (mainTask == "AEWC" or mainTask == "REFUELING") then
		for i = 2, #flights do
			if flights[i].escort == "AirToAir" then
				flights[i].onThreat = true
			end
		end
	end
	return { side = side, task = flights[1].task, target = target, flights = flights,
		remembered = (remembered > 0) and remembered or nil }
end

---------------------------------------------------------------------------
-- Target-area check (packageplanningtask.py:133-224)
---------------------------------------------------------------------------

local RANGE_FACTOR = { LORAD = 1.0, MERAD = 1.0, AAA = 0.5 }

-- Living enemy air defences whose (aggressiveness-weighted) threat circle lies across
-- the straight route from `from` to `to` and that are nearer to `from` than the
-- target is. `exclude` is the target itself. Owner request after the first long run:
-- no package is sent past a live SAM; the SAM in the way is dealt with first.
-- How far into air defences a bomber raid may go (personality bombers.over): each
-- defence's level; a raid allowed `over` a level ignores defences up to it.
local DEFENSE_LEVEL = { SHORAD = 1, AAA = 1, MERAD = 2 } -- anything else: 3 (long range, ships)
local OVER_RANK = { none = 0, low = 1, medium = 2 }
local function defenseLevel(objective)
	return DEFENSE_LEVEL[objective.src.task] or 3
end
C.OVER_RANK = OVER_RANK

-- `overRank`: a bomber raid's (OVER_RANK); defences up to that level are not in its way.
function C.routeBlockers(state, from, to, exclude, overRank)
	local out = {}
	local reach = T.distance(from, to)
	local reach2 = reach * reach
	local keep = 100 - aggressiveness(state.side) -- (once per call, not per site)
	-- state.liveDefenses: everything alive NOW, including sites this pass has already
	-- planned a DEAD against. A SAM only stops being in the way once it is dead.
	for _, list in ipairs({ state.liveDefenses }) do
		for _, objective in ipairs(list) do
			-- (cheapest test first: most sites are farther off than the target)
			local op = objective.pos
			local dx, dy = op.x - from.x, op.y - from.y
			if dx * dx + dy * dy < reach2 and objective ~= exclude then
				local threat = S.objectiveRanges(objective).threat
				if threat > 0 and objective.src.task ~= "AAA" and not (overRank and defenseLevel(objective) <= overRank) then
					local r = threat * keep / 100 * (RANGE_FACTOR[objective.src.task] or 0.9)
					if segmentDistance(op, from, to) <= r then
						out[#out + 1] = objective
					end
				end
			end
		end
	end
	return out
end

-- AbortNonViableMissions (plan 11, fix-plan B2): the live air defences that now cover a
-- queued package's way in. It was planned with none (packageTask, avoidLiveSams), so
-- each one is new: a SAM that moved in, was repaired or got its power back. Same rules
-- and live ranges (A6) as at planning time.
function C.newRouteBlockers(package)
	local route = package.route
	if not route or not RC.config.commander.avoidLiveSams or not (package.target and package.target.pos) then
		return {}
	end
	local enemy = package.side == "blue" and "red" or "blue"
	local live = {}
	for _, objective in ipairs(S.objectiveList) do
		if objective.owner == enemy and aliveUnits(objective) > 0 then
			local defense = (objective.kind == "sam" or objective.kind == "ewr") and not isDark(objective)
			local ship = objective.kind == "ship" or objective.kind == "carrier" or objective.kind == "lha"
			if defense or ship then
				live[#live + 1] = objective
			end
		end
	end
	return C.routeBlockers({ side = package.side, liveDefenses = live }, route.from, package.target.pos,
		route.exclude, route.overRank)
end

local function targetAreaOk(state, pos, ignoreIads)
	local threatened = false
	local candidates = {}
	local px, py = pos.x, pos.y
	for _, list in ipairs({ state.enemyAirDefenses, state.enemyShips }) do
		for _, objective in ipairs(list) do
			local op = objective.pos
			local dx, dy = op.x - px, op.y - py -- (T.distance, inlined: called very often)
			local d2 = dx * dx + dy * dy
			local ranges = S.objectiveRanges(objective)
			local detection, threat = ranges.detection, ranges.threat
			-- (most sites reach neither: no square root, no further look)
			if d2 <= detection * detection or d2 <= threat * threat then
				local d = math.sqrt(d2)
				if detection > 0 and d <= detection then
					addUnique(state.detecting, objective)
				end
				if not ignoreIads and threat > 0 and d <= threat then
					candidates[#candidates + 1] = { objective = objective, overlap = threat - d, d = d, threat = threat }
				end
			end
		end
	end
	table.sort(candidates, function(a, b)
		return a.overlap > b.overlap
	end)
	local keep = #candidates > 0 and (100 - aggressiveness(state.side)) or 0
	local worst = 0 -- the highest DEFENSE_LEVEL among the threats over the target
	for _, c in ipairs(candidates) do
		local factor = RANGE_FACTOR[c.objective.src.task] or 0.9
		local weighted = c.d - c.threat * keep / 100 * factor
		if weighted < 0 then
			threatened = true
			worst = math.max(worst, defenseLevel(c.objective))
		end
		addUnique(state.threatening, c.objective) -- D7: every candidate is recorded
	end
	return not threatened, worst
end

-- The worst defence over `pos` as the planner judges it (0 none, 1 SHORAD/AAA, 2 MERAD,
-- 3 long range or ships), for the tests and the log.
function C.worstDefense(state, pos)
	local _, worst = targetAreaOk(state, pos, false)
	return worst
end

---------------------------------------------------------------------------
-- Primitive tasks (tasks/primitive/*.py)
---------------------------------------------------------------------------

local COMMON = {
	{ task = "SEAD_ESCORT", n = 2, escort = "Sead" },
	{ task = "ESCORT", n = 2, escort = "AirToAir" },
	{ task = "SEAD_SWEEP", n = 2, escort = "Sead" },
}

local function withCommon(list, tanker)
	for _, p in ipairs(COMMON) do
		list[#list + 1] = p
	end
	if tanker then
		list[#list + 1] = { task = "REFUELING", n = 1, escort = "Refuel" }
	end
	return list
end

local function targetOfCp(cp)
	return { kind = "cp", id = cp.id, cpId = cp.id, name = cp.name, pos = cp.pos }
end

local function targetOfObjective(objective)
	return { kind = "objective", id = objective.id, cpId = objective.cp, name = objective.name, pos = objective.pos }
end

local ASSAULT_ROLES = { BAI = true, CAS = true, STRIKE = true, INTERDICT = true, ARMED = true, AIR = true }

-- A package task: `pre(state)` cheap checks, `propose()` flights, `eff(state)` effect.
local function packageTask(name, target, def)
	local task = { name = name, target = target }
	function task:preconditions(state)
		if ASSAULT_ROLES[string.match(name, "^(%u+)") or ""] and C.heldByShape(state, target) then
			return false -- assault roles wait until the defences over that front are shaped
		end
		if def.pre and not def.pre(state) then
			return false
		end
		-- Bomber raids (owner 2026-11-30: "make sure they use large bombers when able",
		-- "behave differently with each personality"): a strike or runway attack on a
		-- target whose worst defence is within the personality's bombers.over goes as a
		-- bombers-only raid (escorted as usual) instead of waiting for DEAD: "low" flies
		-- above SHORAD and guns, "medium" into MERAD cover with a SEAD escort it cannot
		-- go without. Long-range SAMs always stop it.
		local bomberRaid, overRank = false, nil
		if def.area then
			local ok, worst = targetAreaOk(state, target.pos, def.ignoreIads)
			if not ok then
				local allowed = OVER_RANK[bomberTrait(state).over or "none"] or 0
				if not (def.bomberRaid and worst <= allowed) then
					return false
				end
				bomberRaid, overRank = true, allowed
			end
		end
		local proposals = def.propose(bomberRaid)
		if bomberRaid and overRank >= 2 then
			proposals.seadRequired = true -- (C.fulfil: no SEAD flight, no raid)
		end
		self.package = C.fulfil(state, target, proposals, def.multiplier)
		if self.package and bomberRaid then
			self.package.bomberRaid = true
		end
		if self.package and def.area and RC.config.commander.avoidLiveSams then
			-- The way in: from the primary flight's base to the target.
			local base = S.cps[self.package.flights[1].base]
			local blockers = C.routeBlockers(state, base.pos, target.pos, def.exclude, overRank)
			if #blockers > 0 then
				if state.blocked then
					state.blocked[target.id] = true
				end
				for _, objective in ipairs(blockers) do
					-- These get DEAD first, unless one is already planned this pass.
					if indexOf(state.enemyAirDefenses, objective) or indexOf(state.enemyShips, objective) then
						addUnique(state.threatening, objective)
					end
				end
				C.unfulfil(state, self.package)
				self.package = nil
				return false
			end
			-- Planned with a clear way in: rc_air cancels it if that changes before it
			-- launches (AbortNonViableMissions, C.newRouteBlockers).
			self.package.route = { from = { x = base.pos.x, y = base.pos.y }, exclude = def.exclude, overRank = overRank }
		end
		if self.package and def.post and not def.post(state) then
			return false
		end
		return self.package ~= nil
	end
	function task:effects(state)
		def.eff(state)
		-- Base effect: aircraft leaving a carrier will need a recovery tanker.
		for _, flight in ipairs(self.package.flights) do
			local base = S.cps[flight.base]
			if base and base.type == "carrier" and state.recoveryTargets[base.id] then
				state.recoveryTargets[base.id] = state.recoveryTargets[base.id] + flight.n
				break
			end
		end
	end
	function task:execute()
		local list = C.building or C.packages[self.package.side]
		list[#list + 1] = self.package
	end
	return task
end

local function PlanBarcap(cp, maxOrders)
	return packageTask("BARCAP " .. cp.name, targetOfCp(cp), {
		pre = function(state)
			return (state.barcapsNeeded[cp.id] or 0) > 0 and (isFleet(cp) or not state.capRoom.land or state.capRoom.land > 0)
		end,
		propose = function() return { { task = "BARCAP", n = flightSize() } } end,
		multiplier = maxOrders,
		eff = function(state)
			state.barcapsNeeded[cp.id] = state.barcapsNeeded[cp.id] - 1
			if state.capRoom.land and not isFleet(cp) then
				state.capRoom.land = state.capRoom.land - 1
			end
		end,
	})
end

local function PlanAewc(cp, forward)
	local target = targetOfCp(cp)
	target.forward = forward or nil -- station near the front, always escorted (rc_air.supportStation)
	return packageTask("AEWC " .. cp.name, target, {
		propose = function() return { { task = "AEWC", n = 1 }, { task = "ESCORT", n = 2, escort = "AirToAir" } } end,
		post = function(state) return indexOf(state.aewcTargets, cp) ~= nil end, -- fulfil first, as in the source
		eff = function(state) removeItem(state.aewcTargets, cp) end,
	})
end

local function PlanRefueling(cp)
	return packageTask("REFUELING " .. cp.name, targetOfCp(cp), {
		propose = function() return { { task = "REFUELING", n = 1 }, { task = "ESCORT", n = 2, escort = "AirToAir" } } end,
		post = function(state) return indexOf(state.refuelingTargets, cp) ~= nil end,
		eff = function(state) removeItem(state.refuelingTargets, cp) end,
	})
end

local function PlanRecovery(cp)
	local needed = RC.config.commander.recoveryMinAircraft
		or ((S.meta.settings.aircraft_per_recovery_tanker or 4) + 4)
	return packageTask("RECOVERY " .. cp.name, targetOfCp(cp), {
		pre = function(state) return (state.recoveryTargets[cp.id] or 0) >= needed end,
		propose = function() return { { task = "RECOVERY", n = 1 } } end,
		-- One recovery tanker per ship per planning pass (the lowered threshold would
		-- otherwise plan several).
		eff = function(state) state.recoveryTargets[cp.id] = -1e9 end,
	})
end

local function PlanStrike(objective)
	local n = aliveUnits(objective)
	return packageTask("STRIKE " .. objective.name, targetOfObjective(objective), {
		pre = function(state) return indexOf(state.strikeTargets, objective) ~= nil end,
		area = true,
		bomberRaid = true,
		propose = function(bomberRaid)
			return withCommon({ { task = "STRIKE", n = math.min(4, math.floor(n / 2) + n % 2), bomberOnly = bomberRaid or nil } },
				S.meta.settings.autoplan_tankers_for_strike)
		end,
		eff = function(state) removeItem(state.strikeTargets, objective) end,
	})
end

local function PlanOcaStrike(cp)
	return packageTask("OCA " .. cp.name, targetOfCp(cp), {
		pre = function(state) return indexOf(state.ocaTargets, cp) ~= nil end,
		area = true,
		bomberRaid = cp.type == "airbase",
		propose = function(bomberRaid)
			local list = {}
			if cp.type == "airbase" then
				list[#list + 1] = { task = "OCA_RUNWAY", n = flightSize(), bomberOnly = bomberRaid or nil }
			end
			if bomberRaid then
				return withCommon(list, S.meta.settings.autoplan_tankers_for_oca) -- (no low OCA/aircraft pass)
			end
			if S.meta.settings.default_start_type == "COLD"
				or (RC.parked and RC.config.parked.enabled and RC.parked.countAt(cp.id, cp.owner) > 0) then
				list[#list + 1] = { task = "OCA_AIRCRAFT", n = 2 } -- (rc_air aims it at a parked aircraft)
			end
			return withCommon(list, S.meta.settings.autoplan_tankers_for_oca)
		end,
		eff = function(state) removeItem(state.ocaTargets, cp) end,
	})
end

local function PlanDead(objective)
	local alive = aliveUnits(objective)
	return packageTask("DEAD " .. objective.name, targetOfObjective(objective), {
		pre = function(state)
			if objective.virtual then
				return false -- culled: not in DCS
			end
			return contains(state.threatening, objective) or contains(state.detecting, objective)
				or indexOf(state.darkDefenses, objective) ~= nil
		end,
		area = true,
		ignoreIads = true,
		exclude = objective,
		propose = function()
			local list = withCommon({ { task = "DEAD", n = math.min(4, math.floor(alive / 2) + 1) } },
				S.meta.settings.autoplan_tankers_for_dead)
			if objective.src.hasLiveRadarSam then
				list[#list + 1] = { task = "SEAD", n = 2, escort = "Sead" }
			end
			return list
		end,
		eff = function(state) state:eliminate(objective) end,
	})
end

local function PlanAntiShip(objective)
	local radar = S.threatRange(objective) > 0
	return packageTask("ANTISHIP " .. objective.name, targetOfObjective(objective), {
		pre = function(state)
			return contains(state.threatening, objective) or objective.src.isControlPoint
		end,
		area = true,
		ignoreIads = true,
		exclude = objective,
		propose = function()
			if radar then -- D8
				return {
					{ task = "ANTISHIP", n = 4 }, { task = "ESCORT", n = 2, escort = "AirToAir" },
					{ task = "SEAD", n = 2, escort = "Sead" },
				}
			end
			return { { task = "ANTISHIP", n = flightSize() }, { task = "ESCORT", n = 2, escort = "AirToAir" } }
		end,
		eff = function(state) state:eliminate(objective) end,
	})
end

local function PlanBai(objective)
	local alive = aliveUnits(objective)
	return packageTask("BAI " .. objective.name, targetOfObjective(objective), {
		pre = function(state) return indexOf(state.battlePositions, objective) ~= nil end,
		area = true,
		propose = function()
			return withCommon({ { task = "BAI", n = math.min(4, math.floor(alive / 4) + 1) } })
		end,
		eff = function(state) removeItem(state.battlePositions, objective) end,
	})
end

local function PlanConvoyInterdiction(convoy)
	local target = { kind = "convoy", id = convoy.name, cpId = convoy.to,
		name = "convoy to " .. (S.cps[convoy.to] and S.cps[convoy.to].name or "?"), pos = convoy.pos }
	return packageTask("INTERDICT " .. convoy.name, target, {
		pre = function(state)
			return RC.config.fixes.convoyInterdiction and indexOf(state.enemyConvoys, convoy) ~= nil
		end,
		area = true,
		propose = function() return withCommon({ { task = "BAI", n = 2 } }) end,
		eff = function(state) removeItem(state.enemyConvoys, convoy) end,
	})
end

-- tasks/primitive/antishipping.py: an enemy cargo convoy at sea (rc_shipping). ANTISHIP
-- (flight size) on its ships plus a 2-ship air-to-air escort, as Retribution proposes.
local function PlanAntiShipping(convoy)
	local target = { kind = "ship", id = convoy.name, cpId = convoy.to,
		name = "cargo ships to " .. (S.cps[convoy.to] and S.cps[convoy.to].name or "?"), pos = convoy.pos }
	return packageTask("ANTISHIPPING " .. convoy.name, target, {
		pre = function(state)
			return RC.config.fixes.convoyInterdiction and indexOf(state.enemyShipping, convoy) ~= nil
		end,
		area = true,
		propose = function()
			return { { task = "ANTISHIP", n = flightSize() }, { task = "ESCORT", n = 2, escort = "AirToAir" } }
		end,
		eff = function(state) removeItem(state.enemyShipping, convoy) end,
	})
end

-- tasks/primitive/armedrecon.py: armed reconnaissance over an enemy base.
local function PlanArmedRecon(cp)
	return packageTask("ARMED_RECON " .. cp.name, targetOfCp(cp), {
		pre = function(state) return indexOf(state.priorityQueue, cp) ~= nil end,
		area = true,
		propose = function() return withCommon({ { task = "ARMED_RECON", n = flightSize() } }) end,
		eff = function(state) removeItem(state.priorityQueue, cp) end,
	})
end

-- tasks/primitive/motorpool.py: BAI on the parked vehicles (preferred), STRIKE as
-- the fallback; flight size from the vehicles there, as Retribution does.
local function PlanMotorpoolAttack(t, task)
	return packageTask(task .. " " .. t.name, t, {
		pre = function(state) return indexOf(state.motorpoolTargets, t) ~= nil and (t.units or 0) > 0 end,
		area = true,
		propose = function()
			local n = t.units or 1
			if task == "BAI" then
				return withCommon({ { task = "BAI", n = math.min(4, math.floor(n / 4) + 1) } })
			end
			return withCommon({ { task = "STRIKE", n = math.min(4, math.floor(n / 2) + n % 2) } },
				S.meta.settings.autoplan_tankers_for_strike)
		end,
		eff = function(state) removeItem(state.motorpoolTargets, t) end,
	})
end

-- tasks/primitive/airassault.py: helicopter-borne troops onto an undefended base.
-- rc_air hands it to the airlift (a transport helicopter lands the troops; they
-- take the base by the capture rule). No escorts: the airlift flies alone.
local function PlanAirAssault(cp)
	return packageTask("AIR_ASSAULT " .. cp.name, targetOfCp(cp), {
		pre = function(state) return indexOf(state.assaultTargets, cp) ~= nil end,
		area = true,
		propose = function() return { { task = "AIR_ASSAULT", n = 1 } } end,
		eff = function(state) removeItem(state.assaultTargets, cp) end,
	})
end

local function frontTarget(front)
	local pos = RC.ground and RC.ground.linePosition(front.friendly, front.enemy) or front.enemy.pos
	return { kind = "front", id = front.key, cpId = front.enemy.id,
		name = front.friendly.name .. "/" .. front.enemy.name, pos = pos }
end

local function PlanCas(front)
	return packageTask("CAS " .. front.key, frontTarget(front), {
		pre = function(state)
			return indexOf(state.vulnerableFronts, front) ~= nil and T.deployable(front.enemy) > 0
		end,
		propose = function()
			return {
				{ task = "CAS", n = flightSize() },
				{ task = "TARCAP", n = 2, escort = "AirToAir" },
				{ task = "SEAD_SWEEP", n = 2, escort = "Sead" },
			}
		end,
		eff = function(state) removeItem(state.vulnerableFronts, front) end,
	})
end

-- D2 fixed (owner decision): strike the enemy's ammo depots when its deployable
-- force is more than 1.5 times what our front can hold.
local function PlanAmmoStrike(front, objective)
	local task = PlanStrike(objective)
	local inner = task.preconditions
	function task:preconditions(state)
		if not RC.config.fixes.ammoDepotStrikes then
			return false
		end
		if T.deployable(front.enemy) <= 1.5 * T.frontLineCapacity(front.friendly) then
			return false
		end
		return inner(self, state)
	end
	return task
end

-- tasks/frontlinestancetask.py
local STANCE_RANK = { RETREAT = 1, DEFENSIVE = 2, AMBUSH = 3, AGGRESSIVE = 4, ELIMINATION = 5, BREAKTHROUGH = 6 }
local STANCE_BALANCE = { BREAKTHROUGH = 2.0, ELIMINATION = 1.5, AGGRESSIVE = 0.8, DEFENSIVE = 0.5, RETREAT = 0 }

local function StanceTask(front, stance)
	local task = { name = stance .. " " .. front.key }
	function task:preconditions(state)
		local current = state.frontStances[front.key]
		if current and STANCE_RANK[current] >= STANCE_RANK[stance] then
			return false -- never downgrade or repeat in one pass
		end
		local own = T.lineDeployable(front.friendly) -- line vehicles only (rc_theater)
		if own == 0 then
			return false
		end
		local enemy = T.lineDeployable(front.enemy)
		local balance = (enemy == 0) and math.huge or (own / enemy)
		balance = balance * (front.judgement or 1) * (state.trait and state.trait.stanceBias or 1)
		balance = balance * (RC.balance and RC.balance.exchange(state.side) or 1)
		if front.counterattack then
			balance = balance * state.trait.counterattack.stanceBonus
		end
		if balance < STANCE_BALANCE[stance] then
			return false
		end
		if stance == "BREAKTHROUGH" then
			for _, position in ipairs(state.battlePositions) do
				if position.cp == front.enemy.id and position.blocking then
					return false
				end
			end
		end
		return true
	end
	function task:effects(state)
		state.frontStances[front.key] = stance
		if stance == "BREAKTHROUGH" then
			removeItem(state.activeFronts, front)
		end
	end
	function task:execute()
		-- Collected for the pass; C.applyStances decides what is written (hold rules).
		local decisions = C.buildingStances
		if decisions then
			local d = decisions[front.key]
			if not d or STANCE_RANK[stance] > STANCE_RANK[d.stance] then
				decisions[front.key] = { front = front, stance = stance }
			end
		else
			front.friendly.stances[front.enemy.id] = stance
			S.touch()
		end
	end
	return task
end

---------------------------------------------------------------------------
-- Compound tasks (tasks/compound/*.py), root order of nextaction.py
---------------------------------------------------------------------------

local function compound(name, methods)
	return { name = name, methods = function(_, state) return methods(state) end }
end

-- `optional` ("oca", "buildings", "bai"): attack targets a commander may simply pass
-- over this time; the personality makes some kinds likelier to be passed over.
local function each(list, make, optional, state)
	local methods = {}
	local h = optional and human() or nil
	local skip = h and h.skipChance or 0
	if h and state and state.trait and state.trait.skip then
		skip = skip * (state.trait.skip[optional] or 1)
	end
	for _, item in ipairs(list) do
		local task = nil
		if not (h and C.random() < skip) then
			task = make(item)
		end
		if task then
			methods[#methods + 1] = { task }
		end
	end
	return methods
end

local TheaterSupport = compound("TheaterSupport", function(state)
	local methods = each(state.aewcTargets, function(cp) return PlanAewc(cp, cp == state.aewcForward) end)
	for _, m in ipairs(each(state.refuelingTargets, PlanRefueling)) do
		methods[#methods + 1] = m
	end
	return methods
end)

local ProtectAirSpace = compound("ProtectAirSpace", function(state)
	return each(state.barcapOrder, function(cp)
		local needed = state.barcapsNeeded[cp.id] or 0
		return needed > 0 and PlanBarcap(cp, needed) or nil
	end)
end)

local function DefendBase(front)
	return compound("DefendBase", function()
		return { { StanceTask(front, "DEFENSIVE") }, { StanceTask(front, "RETREAT") }, { PlanCas(front) } }
	end)
end

local DefendBases = compound("DefendBases", function(state)
	return each(state.activeFronts, DefendBase)
end)

local InterdictReinforcements = compound("InterdictReinforcements", function(state)
	local methods = each(state.enemyConvoys, PlanConvoyInterdiction)
	for _, method in ipairs(each(state.enemyShipping or {}, PlanAntiShipping)) do
		methods[#methods + 1] = method
	end
	return methods
end)

local AttackBattlePositions = compound("AttackBattlePositions", function(state)
	local blocking, defending = {}, {}
	for _, position in ipairs(state.battlePositions) do
		if position.blocking then
			blocking[#blocking + 1] = position
		else
			defending[#defending + 1] = position
		end
	end
	local methods = each(blocking, PlanBai)
	for _, m in ipairs(each(defending, PlanBai, "bai", state)) do
		methods[#methods + 1] = m
	end
	-- Only against the 2 most important bases (attackbattlepositions.py).
	local shown = 0
	for _, cp in ipairs(state.priorityQueue) do
		if shown < 2 and not isFleet(cp) then
			shown = shown + 1
			methods[#methods + 1] = { PlanArmedRecon(cp) }
		end
	end
	return methods
end)

local function CaptureBase(front)
	return compound("CaptureBase", function(state)
		local methods = {
			{ StanceTask(front, "BREAKTHROUGH") },
			{ compound("DestroyEnemyGroundUnits", function()
				return { { StanceTask(front, "ELIMINATION") }, { StanceTask(front, "AGGRESSIVE") }, { PlanCas(front) } }
			end) },
		}
		-- ReduceEnemyFrontLineCapacity: the enemy base's living ammo depots (those that feed
		-- its convoys most first, B3)
		for _, objective in ipairs(C.byFed(state.strikeTargets)) do
			if objective.category == "ammo" and objective.cp == front.enemy.id then
				methods[#methods + 1] = { PlanAmmoStrike(front, objective) }
			end
		end
		return methods
	end)
end

local CaptureBases = compound("CaptureBases", function(state)
	local methods = each(state.activeFronts, CaptureBase)
	local limit = RC.config.commander.airAssault and RC.config.commander.airAssault.perPass or 1
	for i, cp in ipairs(state.assaultTargets) do
		if i <= limit then
			methods[#methods + 1] = { PlanAirAssault(cp) }
		end
	end
	return methods
end)

local AttackMotorpools = compound("AttackMotorpools", function(state)
	local methods = {}
	for _, t in ipairs(state.motorpoolTargets) do
		methods[#methods + 1] = { PlanMotorpoolAttack(t, "BAI") }
		methods[#methods + 1] = { PlanMotorpoolAttack(t, "STRIKE") }
	end
	return methods
end)

local AttackAirInfrastructure = compound("AttackAirInfrastructure", function(state)
	return each(state.ocaTargets, PlanOcaStrike, "oca", state)
end)

-- Depots that feed the enemy's bases first (plan 10.4, fix-plan B3): the supply sites
-- convoys load at (S.siteFed: tonnes sent from each, rc_ground), most first; every other
-- target keeps Retribution's order behind them.
function C.byFed(list)
	local fed = S.siteFed or {}
	local keyed = {}
	for i, objective in ipairs(list) do
		keyed[i] = { o = objective, i = i, fed = fed[objective.id] or 0 }
	end
	table.sort(keyed, function(a, b)
		if a.fed ~= b.fed then
			return a.fed > b.fed
		end
		return a.i < b.i
	end)
	local out = {}
	for i, k in ipairs(keyed) do
		out[i] = k.o
	end
	return out
end

local AttackBuildings = compound("AttackBuildings", function(state)
	return each(C.byFed(state.strikeTargets), function(objective)
		return objective.category ~= "ammo" and PlanStrike(objective) or nil
	end, "buildings", state)
end)

local AttackShips = compound("AttackShips", function(state)
	return each(state.enemyShips, PlanAntiShip)
end)

local function iadsTask(objective)
	if objective.kind == "sam" or objective.kind == "ewr" then
		return PlanDead(objective)
	end
	return PlanAntiShip(objective)
end

local DegradeIads = compound("DegradeIads", function(state)
	-- Roll the defences back from the front (owner request): nearest to our own
	-- bases first, both for the SAMs found in the way and for the long-range sites.
	local rollback = RC.config.commander.iadsRollback
	local threatening = state.threatening
	if rollback then
		threatening = sortByRange(copyList(state.threatening), state.friendly, function(o) return o.pos end)
	end
	local methods = each(threatening, iadsTask)
	local longRange = {}
	for _, objective in ipairs(state.enemyAirDefenses) do
		if objective.src.task == "LORAD" or objective.src.task == "MERAD" then
			local d = state.priorityCp and T.distance(state.priorityCp.pos, objective.pos) or 0
			if rollback then
				d = nearestDistance(objective.pos, state.friendly)
			end
			longRange[#longRange + 1] = { objective = objective, key = judged(d, objective.pos) - S.threatRange(objective), i = #longRange }
		end
	end
	table.sort(longRange, function(a, b)
		if a.key ~= b.key then
			return a.key < b.key
		end
		return a.i < b.i
	end)
	for _, entry in ipairs(longRange) do
		methods[#methods + 1] = { iadsTask(entry.objective) }
	end
	for _, m in ipairs(each(state.detecting, iadsTask)) do
		methods[#methods + 1] = m
	end
	-- Dark sites (no power) last: no threat now, but back in the fight once powered.
	for _, m in ipairs(each(state.darkDefenses, iadsTask)) do
		methods[#methods + 1] = m
	end
	return methods
end)

local RecoverySupport = compound("RecoverySupport", function(state)
	return each(state.fleetCps, PlanRecovery)
end)

-- Attack packages by the kind of job (rc_balance), added to `have`.
function C.jobsOf(packages, have)
	have = have or {}
	for _, package in ipairs(packages) do
		local job = RC.balance.TASK_JOB[package.task]
		if job then
			have[job] = (have[job] or 0) + 1
		end
	end
	return have
end

function C.jobsActive(side)
	local list = {}
	for _, entry in ipairs(RC.air and RC.air.activePackages and RC.air.activePackages(side) or {}) do
		list[#list + 1] = entry.package
	end
	return C.jobsOf(list)
end

-- nextaction.py order (all twelve roots).
local ROOT = compound("PlanNextAction", function(state)
	local roots = {
		{ TheaterSupport }, { ProtectAirSpace }, { DefendBases }, { InterdictReinforcements },
		{ AttackBattlePositions },
		{ CaptureBases }, { AttackAirInfrastructure }, { AttackBuildings }, { AttackMotorpools },
		{ AttackShips }, { DegradeIads }, { RecoverySupport },
	}
	-- The players' jobs are answered in kind (rc_balance): the kind of attack furthest behind
	-- its share goes to the front of the list, the others keep Retribution's order.
	local weights = state and RC.balance and RC.balance.answerWeights(state.side)
	if weights then
		local have = C.jobsOf(C.building or {}, C.jobsActive(state.side))
		local by = { front = { DefendBases, CaptureBases }, armor = { AttackBattlePositions, AttackMotorpools },
			sam = { DegradeIads }, strike = { AttackBuildings, AttackAirInfrastructure } }
		local open = { front = true, armor = true, sam = true, strike = true }
		local out, moved = { roots[1], roots[2] }, {}
		for _ = 1, 4 do
			local job = RC.balance.nextJob(weights, have, open)
			open[job] = nil
			for _, root in ipairs(by[job]) do
				out[#out + 1], moved[root] = { root }, true
			end
		end
		for i = 3, #roots do
			if not moved[roots[i][1]] then
				out[#out + 1] = roots[i]
			end
		end
		return out
	end
	return roots
end)

---------------------------------------------------------------------------
-- Air phases per front (idea from Foothold's SEAD gate)
---------------------------------------------------------------------------

-- C.phase[side] = { name = "SHAPE" while any front shapes, else "ASSAULT",
--                   fronts = { [front key] = { name, since, threats } } }
C.phase = { blue = nil, red = nil }
C.shapeTargets = { blue = {}, red = {} } -- the radar SAM sites that keep fronts in SHAPE

-- A front is in SHAPE while powered radar SAMs cover its line (and, for the main
-- effort's front, its enemy base); else ASSAULT. A front never shapes longer than
-- maxShapeMinutes (x the personality's shapeFactor), stays in ASSAULT at least
-- minAssaultMinutes, and a front against a base just lost is in ASSAULT at once.
function C.updatePhase(side, state)
	local cfg = RC.config.commander.phases
	state.frontAreas = {}
	C.shapeTargets[side] = {}
	local previous = C.phase[side] and C.phase[side].fronts or {}
	local fronts = {}
	local now = RC.dcs.now()
	local maxShape = cfg.maxShapeMinutes * (state.trait and state.trait.shapeFactor or 1)
	local any, seen = false, {}
	for _, front in ipairs(state.activeFronts) do
		local line = RC.ground.linePosition(front.friendly, front.enemy)
		local threats = {}
		if cfg.enabled then
			-- Every powered site alive now, including those a queued DEAD is already
			-- after: a front is shaped when they are dead, not when they are tasked.
			for _, objective in ipairs(state.liveDefenses) do
				if objective.kind == "sam" and (objective.src.task == "LORAD" or objective.src.task == "MERAD") then
					local covered = T.distance(objective.pos, line) <= S.threatRange(objective)
					if not covered and state.focus == front.enemy then
						covered = T.distance(objective.pos, front.enemy.pos) <= cfg.focusRadius
					end
					if covered then
						threats[#threats + 1] = objective
					end
				end
			end
		end
		local wanted = (#threats > 0) and "SHAPE" or "ASSAULT"
		local current = previous[front.key]
		if front.counterattack then
			wanted = "ASSAULT"
		elseif current then
			local minutes = (now - current.since) / 60
			if current.name == "SHAPE" and wanted == "SHAPE" and minutes >= maxShape then
				wanted = "ASSAULT" -- shaping cannot go on for ever
			elseif current.name == "ASSAULT" and minutes < cfg.minAssaultMinutes then
				wanted = "ASSAULT" -- commitment: no flip-flopping
			end
		end
		local record = current
		if not current or current.name ~= wanted then
			record = { name = wanted, since = now }
			RC.dcs.log(string.format("commander %s: front %s/%s air phase %s (%d radar SAM sites cover it)%s",
				side, front.friendly.name, front.enemy.name, wanted, #threats,
				front.counterattack and ", counter-attack" or ""))
		end
		record.threats = #threats
		fronts[front.key] = record
		state.frontAreas[#state.frontAreas + 1] = { key = front.key, pos = line, shaping = record.name == "SHAPE" }
		if record.name == "SHAPE" then
			any = true
			for _, objective in ipairs(threats) do
				if not seen[objective] then
					seen[objective] = true
					table.insert(C.shapeTargets[side], objective)
				end
			end
		end
	end
	local summary = any and "SHAPE" or "ASSAULT"
	C.phase[side] = { name = summary, fronts = fronts }
	return summary
end

-- Is an assault package against `target` held back because a front near it shapes?
-- Targets away from every shaping front are not (no package is routed past a live
-- SAM anyway, C.routeBlockers).
function C.heldByShape(state, target)
	local cfg = RC.config.commander.phases
	if not cfg.enabled then
		return false
	end
	for _, area in ipairs(state.frontAreas or {}) do
		if area.shaping then
			if target.kind == "front" then
				if target.id == area.key then
					return true
				end
			elseif target.pos and T.distance(target.pos, area.pos) <= cfg.areaRadius then
				return true
			end
		end
	end
	return false
end

---------------------------------------------------------------------------
-- Stances that stick
---------------------------------------------------------------------------

-- Writes the stances a pass decided, by the hold rules (config commander.stances and
-- the personality's stanceHoldMinutes / stanceMargin). Returns how many changed.
-- A base with no line vehicles left (rc_theater T.lineDeployable) cannot attack: an
-- attacking stance it still holds drops to DEFENSIVE at once (owner, Dust To Dust:
-- FOB Fars Border kept BREAKTHROUGH with only guns and air defence, as the stance
-- planner proposes nothing for a base with no line vehicles and so never changed it).
local ATTACKING = { AGGRESSIVE = true, ELIMINATION = true, BREAKTHROUGH = true }

function C.dropEmptyStances(side)
	local dropped = 0
	for _, cp in ipairs(T.cpsOf(side)) do
		for _, enemy in ipairs(T.frontEnemies(cp)) do
			local held = cp.stances[enemy.id]
			if held and ATTACKING[held] and T.lineDeployable(cp) == 0 then
				cp.stances[enemy.id] = "DEFENSIVE"
				dropped = dropped + 1
				S.touch()
				RC.dcs.log(string.format("commander %s: %s front toward %s: stance DEFENSIVE (was %s): no line vehicles",
					side, cp.name, enemy.name, held))
			end
		end
	end
	return dropped
end

function C.applyStances(job)
	if job.side then
		RC.dcs.try("empty stances", C.dropEmptyStances, job.side)
	end
	local cfg = RC.config.commander.stances
	local pt = job.state.trait or trait(job.side)
	local now = clock()
	local changed = 0
	for key, d in pairs(job.stances) do
		local front = d.front
		local cp, enemy = front.friendly, front.enemy
		local record = S.commander.stances[key] or {}
		S.commander.stances[key] = record
		local held = cp.stances[enemy.id]
		local wanted = d.stance
		local apply = false
		if not held or not STANCE_RANK[held] or job.turnPass or STANCE_RANK[wanted] >= STANCE_RANK[held] then
			apply = true
		else
			local own, theirs = T.lineDeployable(cp), T.lineDeployable(enemy)
			local balance = (theirs == 0) and math.huge or own / theirs
			balance = balance * (front.judgement or 1) * (pt.stanceBias or 1)
			local need = STANCE_BALANCE[held] or 0.5
			if own == 0 or balance < need * cfg.collapse then
				apply = true -- the front has collapsed: no hold
			elseif balance >= need * (1 - pt.stanceMargin) then
				record.votes = 0 -- still near enough to the held stance
			else
				record.votes = (record.votes or 0) + 1
				apply = record.votes >= cfg.confirmations and now - (record.at or -1e12) >= pt.stanceHoldMinutes * 60
			end
		end
		if apply then
			record.votes = 0
			if wanted ~= held then
				cp.stances[enemy.id] = wanted
				record.at = now
				record.judgement = nil -- a new decision: judged afresh on the next pass
				changed = changed + 1
				S.touch()
				RC.dcs.log(string.format("commander %s: %s front toward %s: stance %s (was %s)", job.side, cp.name,
					enemy.name, wanted, tostring(held)))
			end
		end
	end
	return changed
end

---------------------------------------------------------------------------
-- theatercommander.py:95 plan_missions, then missionscheduler.py offsets
---------------------------------------------------------------------------

-- Planning in slices. The first log showed one planning pass taking up to 207 ms
-- in a single frame; a pass is a loop of independent planner calls (one package
-- each), so it can stop after any of them and go on a second later.
--   job = C.beginPlan(side); repeat until C.stepPlan(job, seconds); C.finishPlan(job)
-- While a job runs, the side's previous packages stay in C.packages; the new list
-- (C.building during a slice) replaces it in finishPlan.
-- `turnPass`: a free pass (the first plan, then every commander.stances.freePassMinutes),
-- which sets stances freely (Retribution decided them afresh at every turn).
function C.beginPlan(side, turnPass)
	C.needsPlan[side] = false
	C.urgent[side] = false
	C.lastPlanAt[side] = RC.dcs.now()
	RC.procurement.requests[side] = {}
	C.updatePosture(side)
	C.clearFlyCache()
	local job = { side = side, loops = 0, retries = 0, slices = 0, packages = {}, stances = {},
		turnPass = turnPass and true or false }
	job.state = C.buildState(side)
	job.state.blocked = {} -- targets whose package waited for a live SAM in the way (shared by clones)
	job.state.phase = C.updatePhase(side, job.state)
	-- Shaping means attacking those sites. Retribution only plans DEAD against a
	-- defence some other package found in its way, and assault packages that would
	-- find them are held back near shaping fronts (first long DCS log: blue flew
	-- nothing but patrols for the whole phase).
	for _, objective in ipairs(C.shapeTargets[side]) do
		-- (not those a queued or flying DEAD is already after)
		if indexOf(job.state.enemyAirDefenses, objective) then
			addUnique(job.state.threatening, objective)
		end
	end
	return job
end

-- Extra planner calls per pass after a call that only found SAMs in the way.
local MAX_RETRIES = 8

-- Runs planner calls until `budget` seconds are used up (nil: until done).
-- Returns true when the pass is complete.
function C.stepPlan(job, budget)
	local clockFn = os and os.clock or nil
	local started = clockFn and clockFn() or nil
	job.slices = job.slices + 1
	C.building = job.packages -- tasks append to the list of the pass being built
	C.buildingStances = job.stances
	local ok, done = pcall(function()
		while job.loops < RC.config.commander.maxPackagesPerSide do
			local before = #job.state.threatening
			local result = RC.htn.plan(ROOT, job.state)
			if not result or #result.tasks == 0 then
				-- Nothing could be planned. A package dropped because a live SAM is in
				-- its way marks that SAM as a threat (packageTask), but DegradeIads had
				-- already listed its targets by then, so the SAM in the way was never
				-- tried. Plan again while that list grows (it only grows, so this ends).
				-- Golan MP test: red's DEADs on the Hawks were all blocked by SHORAD
				-- sites in front of them, and red flew nothing but BARCAP.
				if #job.state.threatening <= before or (job.retries or 0) >= MAX_RETRIES then
					return true -- nothing left that can be planned
				end
				job.retries = (job.retries or 0) + 1
			else
				for _, task in ipairs(result.tasks) do
					task:execute(job.state)
				end
				job.state = result.endState
				job.loops = job.loops + 1
			end
			if budget and (not started or clockFn() - started >= budget) then
				return job.loops >= RC.config.commander.maxPackagesPerSide
			end
		end
		return true
	end)
	C.building = nil
	C.buildingStances = nil
	if not ok then
		RC.dcs.err("commander " .. job.side .. ": " .. tostring(done))
		return true -- keep what was planned so far
	end
	return done
end

function C.planMissions(side, turnPass)
	local job = C.beginPlan(side, turnPass)
	C.stepPlan(job, nil)
	return C.finishPlan(job)
end

function C.finishPlan(job)
	local side, state = job.side, job.state
	local stanceChanges = C.applyStances(job)

	-- Schedule in waves: support at once, then everything that shapes the defences
	-- (DEAD with its SEAD, OCA), and only then the assault roles.
	local packages = job.packages
	C.packages[side] = packages
	local window = S.meta.settings.desired_player_mission_duration or 3600
	local shape, assault = {}, {}
	for _, package in ipairs(packages) do
		if package.task == "BARCAP" or package.task == "AEWC" or package.task == "REFUELING" or package.task == "RECOVERY" then
			package.offset = 0
		elseif package.task == "DEAD" or package.task == "SEAD" or package.task == "OCA_RUNWAY" or package.task == "OCA_AIRCRAFT" then
			shape[#shape + 1] = package
		else
			assault[#assault + 1] = package
		end
	end
	-- Everything inside the window: the assault wave starts at most half way through it
	-- and spreads over what is left (it took a whole window after the shaping wave, so
	-- with many SEAD/DEAD packages - Five-Day War's red against Georgia's SAMs - the last
	-- strikes were set past the next plan).
	local firstAssault = (#shape > 0) and math.min(900 + #shape * 240, window / 2) or 300
	local step = (#shape > 0) and math.min(240, math.max(0, firstAssault - 360) / #shape) or 240
	for i, package in ipairs(shape) do
		package.offset = 120 + (i - 1) * step + C.random() * 120
	end
	local spread = math.max(0, window - 300 - firstAssault)
	for i, package in ipairs(assault) do
		local base = firstAssault + spread * (i - 1) / math.max(1, #assault)
		package.offset = math.max(0, base + (C.random() * 600 - 300))
	end
	if RC.ops then
		RC.ops.schedule(side, packages) -- feint first, strikers gated on their SEAD and CAP
	end

	local byTask, remembered = {}, 0
	for _, package in ipairs(packages) do
		byTask[package.task] = (byTask[package.task] or 0) + 1
		remembered = remembered + (package.remembered or 0)
	end
	local focus = C.focusOf(side)
	local blocked = 0
	for _ in pairs(state.blocked or {}) do
		blocked = blocked + 1
	end
	C.lastStats[side] = { packages = #packages, byTask = byTask, requests = #RC.procurement.requests[side],
		blocked = blocked, retries = job.retries or 0,
		threatening = #state.threatening, phase = state.phase, slices = job.slices, covered = state.covered or 0,
		stanceChanges = stanceChanges, posture = C.postureOf(side),
		memoryEscorts = remembered, pressured = state.pressured or 0,
		capQuiet = state.capQuiet, capHot = state.capHot,
		focus = focus and S.cps[focus.cp] and S.cps[focus.cp].name or nil,
		defense = state.defensePrimary and state.defensePrimary.name or nil,
		operation = RC.ops and RC.ops.describe(side) or nil }
	return packages
end

---------------------------------------------------------------------------
-- Launch order (Foothold's role weights per strategy, here per personality)
---------------------------------------------------------------------------

local SUPPORT_PACKAGE = { BARCAP = true, AEWC = true, REFUELING = true, RECOVERY = true }

-- The order in which rc_air offers a side's planned packages to its launch slots:
-- support first (as planned), then attack packages by the personality's task weight,
-- x1.25 near the main effort and x1.2 near the defensive priority. Ties keep the
-- planner's order.
function C.launchOrder(side, packages)
	local pt = trait(side)
	local weights = pt.taskWeights or {}
	local focus = C.focusOf(side)
	local focusCp = focus and S.cps[focus.cp] or nil
	local def = S.commander.defense[side]
	local primary = def and def.primary and S.cps[def.primary] or nil
	local radius = RC.config.commander.human.focusRadius or 80000
	local keyed = {}
	for i, package in ipairs(packages) do
		local w
		if SUPPORT_PACKAGE[package.task] then
			w = 1000
		else
			w = weights[package.task] or 1
			local pos = package.target and package.target.pos
			if pos and focusCp and T.distance(pos, focusCp.pos) <= radius then
				w = w * 1.25
			end
			if pos and primary and T.distance(pos, primary.pos) <= radius then
				w = w * 1.2
			end
			if RC.ops then
				w = w * RC.ops.roleFactor(side, package) -- the operation's roles (rc_ops)
			end
		end
		keyed[i] = { package = package, w = w, i = i }
	end
	table.sort(keyed, function(a, b)
		if a.w ~= b.w then
			return a.w > b.w
		end
		return a.i < b.i
	end)
	local out = {}
	for i, k in ipairs(keyed) do
		out[i] = k.package
	end
	local answer = RC.balance and RC.balance.answerWeights(side)
	return answer and C.answerOrder(side, out, answer) or out
end

-- The attack packages of `list` in turns by kind of job, so the launch slots are shared as
-- the players share their own jobs (rc_balance).
function C.answerOrder(side, list, weights)
	local out, queues, open, have = {}, {}, {}, C.jobsActive(side)
	local rest = {}
	for _, package in ipairs(list) do
		local job = RC.balance.TASK_JOB[package.task]
		if SUPPORT_PACKAGE[package.task] then
			out[#out + 1] = package
		elseif job then
			queues[job] = queues[job] or {}
			table.insert(queues[job], package)
			open[job] = true
		else
			rest[#rest + 1] = package
		end
	end
	while true do
		local job = RC.balance.nextJob(weights, have, open)
		if not job then
			break
		end
		out[#out + 1] = table.remove(queues[job], 1)
		have[job] = (have[job] or 0) + 1
		open[job] = queues[job][1] and true or nil
	end
	for _, package in ipairs(rest) do
		out[#out + 1] = package
	end
	return out
end

function C.describe(side)
	local stats = C.lastStats[side]
	local parts = {}
	for task, n in pairs(stats.byTask or {}) do
		parts[#parts + 1] = task .. " " .. n
	end
	table.sort(parts)
	local held = ""
	if (stats.blocked or 0) > 0 then
		held = string.format(", %d targets wait behind live SAMs", stats.blocked)
	end
	if (stats.memoryEscorts or 0) > 0 then
		held = held .. string.format(", %d escorts from loss memory", stats.memoryEscorts)
	end
	if (stats.pressured or 0) > 0 then
		held = held .. string.format(", %d bases under player pressure", stats.pressured)
	end
	if stats.operation then
		held = held .. ", " .. stats.operation
	end
	if stats.capQuiet then
		held = held .. (C.standingCapReady(side) and ", CAP: standing only (no enemy aircraft near)"
			or ", CAP: none yet (quiet start)")
	elseif (stats.capHot or 0) > 0 then
		held = held .. string.format(", CAP over %d bases with enemy aircraft near", stats.capHot)
	end
	return string.format("commander %s [%s, %s, %s]: %d packages (%s), %d aircraft requests, %d air defences marked as threats, "
		.. "%d queued/flying taken as covered, main effort %s, defensive priority %s%s",
		side, trait(side).name, tostring(stats.phase), string.upper(tostring(stats.posture or "normal")), stats.packages or 0,
		table.concat(parts, ", "), stats.requests or 0, stats.threatening or 0, stats.covered or 0,
		tostring(stats.focus or "none"), tostring(stats.defense or "none"), held)
end
