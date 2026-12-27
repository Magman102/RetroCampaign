-- rc_ops: operations, the layer between a side's main effort and its packages.
--
-- Owner: smarter AI by doctrine, using parts of Foothold's director (its operation
-- doctrines, outcome learning, SEAD/CAP gate, feints and reassessment). Nothing is
-- copied: Foothold works on its zones and pre-placed groups; this works on our main
-- effort, Retribution's HTN packages and rc_air's launch queue.
--
--   type        Each main effort (rc_commander) is fought as a series of operations.
--               One type is drawn per operation from the doctrine's weights
--               (personality.operations.weights) x what the target offers (a radar
--               SAM over it favours suppression, an airfield isolation, a strong own
--               front a ground push, no road an air assault, a base just lost a
--               counter-attack) x what worked before (learning).
--   roles       The type reweights the launch order of the packages around the
--               target (operations.roles, x the personality's task weights).
--   gate        Doctrines with operations.gate hold the strikers near the target until
--               a SEAD/DEAD flight is airborne there (while an enemy radar SAM covers
--               it) and a CAP flies near (while enemy fighters are about), at most
--               gateMaxHoldSeconds.
--   feint       With feintMinPlayers people on the server, the doctrine's feintChance:
--               packages at another enemy base go first, the attack waits feintDelay.
--   reassess    Doctrines with operations.reassess: every reassessSeconds, bad losses
--               at the target, a reinforced target or the enemy players moving to
--               another front, confirmed twice, redirect the main effort once to the
--               best other target (near the players when they moved).
--   learning    An operation ends when its main effort does (captured: success;
--               stalled: failure; else judged by the target's lost strength) or after
--               operations.minutes. Outcomes per type decay (learnHalfLifeHours) and
--               scale the type's weight (learnRange); recent repeats count against it.
--               Saved with the campaign (S.commander.ops).
-- Pure logic, no DCS calls.

RC.ops = {}
local O = RC.ops
local S = RC.state
local T = RC.theater
local NM = 1852

O.TYPES = { "suppression", "isolation", "air_assault", "ground_push", "counterattack", "probe" }
O.random = math.random
O.stats = { begun = 0, finished = 0, redirects = 0, feints = 0, gated = 0, gateHeld = 0, gateTimedOut = 0 }
O.nextReassess = { blue = 0, red = 0 }

local ATTACK = { CAS = true, BAI = true, STRIKE = true, OCA_RUNWAY = true, OCA_AIRCRAFT = true, ARMED_RECON = true,
	AIR_ASSAULT = true, INTERDICT = true }
local FEINT_TASKS = { CAS = true, BAI = true, TARCAP = true, SWEEP = true, STRIKE = true, ARMED_RECON = true }
local SEAD_TASKS = { SEAD = true, DEAD = true, SEAD_ESCORT = true, SEAD_SWEEP = true }
local CAP_TASKS = { BARCAP = true, TARCAP = true, SWEEP = true }

local function cfg()
	return RC.config.operations
end

local function enabled()
	local c = cfg()
	return c and c.enabled
end

local function clock()
	if RC.persist and RC.persist.elapsed then
		return RC.persist.elapsed()
	end
	return RC.dcs.now()
end

local function doctrine(side)
	return RC.personality.of(side).operations or {}
end

local function memory(side)
	S.commander.ops = S.commander.ops or {}
	local m = S.commander.ops[side]
	if type(m) ~= "table" then
		m = {}
		S.commander.ops[side] = m
	end
	m.outcomes = m.outcomes or {}
	m.history = m.history or {}
	return m
end

function O.current(side)
	return enabled() and memory(side).current or nil
end

local function radius()
	return RC.config.commander.human.focusRadius or 80000
end

-- Does `side` own a squadron that can fly one of `tasks`?
local function canFly(side, tasks)
	for _, sq in ipairs(S.squadronList) do
		if sq.side == side and (sq.owned or 0) > 0 then
			if tasks[sq.primaryTask] then
				return true
			end
			for _, t in ipairs(sq.autoTasks or {}) do
				if tasks[t] then
					return true
				end
			end
		end
	end
	return false
end

-- How well each operation type fits enemy base `cp` (0: not possible).
function O.fit(side, cp)
	local fit = {}
	local samCover = RC.commander.samsCovering and RC.commander.samsCovering(T.enemy(side), cp.pos) or 0
	fit.suppression = canFly(side, SEAD_TASKS) and (samCover > 0 and 1.75 or 0.5) or 0
	local strikers = canFly(side, { OCA_RUNWAY = true, OCA_AIRCRAFT = true, STRIKE = true })
	fit.isolation = strikers and ((cp.type == "airbase" and 1.75) or (cp.type == "fob" and 1) or 0.6) or 0
	local own, theirs = 0, T.deployable(cp)
	for _, id in ipairs(cp.connected or {}) do
		local other = S.cps[id]
		if other and other.owner == side then
			own = math.max(own, T.deployable(other))
		end
	end
	if own > 0 then
		fit.ground_push = (own >= 0.8 * theirs) and 1.5 or 0.7
	else
		fit.ground_push = 0
	end
	local attackers = canFly(side, { CAS = true, BAI = true, ARMED_RECON = true, AIR_ASSAULT = true })
	fit.air_assault = attackers and ((own > 0) and 1 or 1.75) or 0
	local lost = S.commander.lost and S.commander.lost[side]
	local minutes = RC.personality.of(side).counterattack.minutes
	fit.counterattack = (lost and lost.cp == cp.id and clock() - (lost.at or -1e12) <= minutes * 60) and 3 or 0
	fit.probe = 1
	return fit
end

-- The type's weight from its record and its recent repeats.
function O.learnWeight(side, opType)
	local c = cfg()
	local m = memory(side)
	local row = m.outcomes[opType]
	local weight = 1
	if row then
		local f = 0.5 ^ ((clock() - (row.at or clock())) / (c.learnHalfLifeHours * 3600))
		local perf = ((row.s or 0) * f + (row.p or 0) * f * 0.5 + 1) / ((row.f or 0) * f + 1)
		weight = math.max(c.learnRange[1], math.min(c.learnRange[2], perf))
	end
	for i, h in ipairs(m.history) do
		if h.type == opType then
			local scale = c.repeatPenalty[h.result] or 0
			weight = weight / (1 + (c.history - i + 1) * scale)
		end
	end
	return weight
end

-- Draws an operation type for `cp`. Returns the type and its weights.
function O.pick(side, cp)
	local fit = O.fit(side, cp)
	if fit.counterattack > 0 then
		return "counterattack", { counterattack = fit.counterattack }
	end
	local base = doctrine(side).weights or {}
	local weights, total = {}, 0
	for _, t in ipairs(O.TYPES) do
		local w = (base[t] or 1) * (fit[t] or 0) * O.learnWeight(side, t)
		if w > 0 then
			weights[t] = w
			total = total + w
		end
	end
	local roll = O.random() * total
	for _, t in ipairs(O.TYPES) do
		if weights[t] then
			roll = roll - weights[t]
			if roll <= 0 then
				return t, weights
			end
		end
	end
	return "probe", weights
end

local function hops(from, to, limit)
	local seen, frontier = { [from.id] = 0 }, { from }
	for depth = 1, limit do
		local nextFrontier = {}
		for _, cp in ipairs(frontier) do
			for _, id in ipairs(cp.connected or {}) do
				if seen[id] == nil and S.cps[id] then
					seen[id] = depth
					if id == to.id then
						return depth
					end
					nextFrontier[#nextFrontier + 1] = S.cps[id]
				end
			end
		end
		frontier = nextFrontier
	end
	return nil
end

-- A feint target: another enemy front base at least feintHops links from `cp`.
local function feintTarget(side, cp)
	local c = cfg()
	local list = {}
	for _, other in ipairs(T.cpsOf(T.enemy(side))) do
		if other ~= cp and other.type ~= "offmap" and #T.frontEnemies(other) > 0 then
			local h = hops(cp, other, c.feintHops - 1)
			if not h then
				list[#list + 1] = other
			end
		end
	end
	table.sort(list, function(a, b) return tostring(a.id) < tostring(b.id) end)
	if #list == 0 then
		return nil
	end
	return list[O.random(1, #list)]
end

local function playersOnServer()
	if RC.air and RC.air.countPlayers then
		local ok, counts = pcall(RC.air.countPlayers)
		if ok and type(counts) == "table" then
			return (counts.blue or 0) + (counts.red or 0)
		elseif ok and type(counts) == "number" then
			return counts
		end
	end
	return 0
end

-- A new operation against enemy base `cp` (the main effort).
function O.begin(side, cp, reason)
	if not enabled() or not cp then
		return nil
	end
	local c = cfg()
	local m = memory(side)
	local opType, weights = O.pick(side, cp)
	local now = clock()
	local op = { type = opType, cp = cp.id, since = now, startStrength = cp.strength or 0.5,
		startDeployable = T.deployable(cp), redirects = (reason == "redirect") and 1 or 0, votes = 0 }
	local doc = doctrine(side)
	if playersOnServer() >= c.feintMinPlayers and O.random() < (doc.feintChance or 0) then
		local f = feintTarget(side, cp)
		if f then
			op.feint = { cp = f.id, delay = c.feintDelay[1] + O.random() * (c.feintDelay[2] - c.feintDelay[1]) }
			O.stats.feints = O.stats.feints + 1
		end
	end
	m.current = op
	O.stats.begun = O.stats.begun + 1
	S.touch()
	local parts = {}
	for _, t in ipairs(O.TYPES) do
		if weights[t] then
			parts[#parts + 1] = string.format("%s %.2f", t, weights[t])
		end
	end
	RC.dcs.log(string.format("commander %s: operation %s against %s%s (%s)%s", side, opType, cp.name,
		reason and (" after a " .. reason) or "", table.concat(parts, ", "),
		op.feint and string.format(", feint at %s first", S.cps[op.feint.cp].name) or ""))
	return op
end

-- The current operation ends. result: captured / stalled / redirected / gone / timeout.
function O.finish(side, result)
	local m = memory(side)
	local op = m.current
	if not op then
		return nil
	end
	local c = cfg()
	local cp = S.cps[op.cp]
	local outcome
	if result == "captured" then
		outcome = "success"
	elseif result == "stalled" then
		outcome = "failure"
	elseif cp then
		local drop = (op.startStrength or 0) - (cp.strength or 0)
		if cp.owner == side then
			outcome = "success"
		elseif drop >= c.partialDrop then
			outcome = "partial"
		elseif result == "timeout" then
			outcome = "failure"
		end
	end
	m.current = nil
	O.stats.finished = O.stats.finished + 1
	if outcome then
		local row = m.outcomes[op.type] or { s = 0, p = 0, f = 0 }
		local now = clock()
		local f = 0.5 ^ ((now - (row.at or now)) / (c.learnHalfLifeHours * 3600))
		row.s, row.p, row.f = (row.s or 0) * f, (row.p or 0) * f, (row.f or 0) * f
		local key = (outcome == "success" and "s") or (outcome == "partial" and "p") or "f"
		row[key] = row[key] + 1
		row.at = now
		m.outcomes[op.type] = row
		table.insert(m.history, 1, { type = op.type, result = outcome })
		while #m.history > c.history do
			table.remove(m.history)
		end
	end
	S.touch()
	RC.dcs.log(string.format("commander %s: operation %s against %s ended (%s): %s", side, op.type,
		cp and cp.name or "?", result, outcome or "not judged"))
	return outcome
end

-- Keeps the operation in step with the main effort (rc_commander calls it after each
-- main effort decision): a new main effort, or an operation that ran its time, starts
-- a new one.
function O.sync(side, target)
	if not enabled() then
		return
	end
	local m = memory(side)
	local op = m.current
	if not target then
		if op then
			O.finish(side, "gone")
		end
		return
	end
	if op and op.cp ~= target.id then
		O.finish(side, "gone")
		op = nil
	end
	local hold = RC.personality.of(side).mainEffort.holdFactor or 1
	if op and clock() - op.since >= cfg().minutes * 60 * hold then
		O.finish(side, "timeout")
		op = nil
	end
	if not op then
		O.begin(side, target)
	end
end

local function near(pos, cpId)
	local cp = cpId and S.cps[cpId]
	return pos and cp and T.distance(pos, cp.pos) <= radius()
end

-- Launch order factor for a package (rc_commander.launchOrder).
function O.roleFactor(side, package)
	local op = O.current(side)
	if not op or not package.target then
		return 1
	end
	local pos = package.target.pos
	if op.feint and near(pos, op.feint.cp) and FEINT_TASKS[package.task] then
		return 1.5
	end
	if near(pos, op.cp) then
		local roles = cfg().roles[op.type] or {}
		return roles[package.task] or 1
	end
	return 1
end

-- Artillery fire rate factor at the front of own base `cpId` toward enemy base `enemyId`.
function O.artilleryFactor(side, enemyId)
	local op = O.current(side)
	if op and op.type == "ground_push" and op.cp == enemyId then
		return cfg().groundPushArtillery
	end
	return 1
end

-- After a planning pass (rc_commander.finishPlan): feint timing and the gate.
function O.schedule(side, packages)
	local op = O.current(side)
	if not op then
		return
	end
	local c = cfg()
	local cp = S.cps[op.cp]
	if not cp then
		return
	end
	local feintActive = op.feint and clock() - op.since < op.feint.delay + 1800
	local seadPlanned, capPlanned = false, false
	for _, package in ipairs(packages) do
		local pos = package.target and package.target.pos
		if SEAD_TASKS[package.task] and pos and T.distance(pos, cp.pos) <= c.gateSamNm * NM then
			seadPlanned = true
		elseif CAP_TASKS[package.task] then
			capPlanned = true
		end
	end
	local samCover = RC.commander.samsCovering and RC.commander.samsCovering(T.enemy(side), cp.pos) or 0
	local fighters = RC.commander.enemyFightersNear and RC.commander.enemyFightersNear(side, cp.pos, c.gateThreatNm) or 0
	local gate = doctrine(side).gate and op.type ~= "probe"
	for _, package in ipairs(packages) do
		local pos = package.target and package.target.pos
		if feintActive and pos and near(pos, op.feint.cp) and FEINT_TASKS[package.task] then
			package.offset = math.min(package.offset or 0, 60)
			package.feint = true
		elseif pos and near(pos, op.cp) and ATTACK[package.task] then
			if feintActive then
				package.offset = (package.offset or 0) + op.feint.delay
			end
			if gate and ((seadPlanned and samCover > 0) or (capPlanned and fighters > 0)) then
				package.gate = { cp = op.cp, sead = seadPlanned and samCover > 0, cap = capPlanned and fighters > 0 }
				O.stats.gated = O.stats.gated + 1
			end
		end
	end
end

local function flying(entry)
	if not entry.launched or entry.cancelled then
		return false
	end
	for _, name in ipairs(entry.groups or {}) do
		if RC.dcs.groupExists(name) then
			return true
		end
	end
	return false
end

-- rc_air asks before it launches a gated package. Returns true to launch now.
function O.gateOpen(entry, now)
	local package = entry.package
	local gate = package and package.gate
	if not gate then
		return true
	end
	local c = cfg()
	entry.gateSince = entry.gateSince or now
	local held = now - entry.gateSince
	local seadUp, capUp = not gate.sead, not gate.cap
	for _, other in ipairs(RC.air.active or {}) do
		local p = other.package
		if p and p.side == package.side and p.target and p.target.pos and flying(other) then
			local d = T.distance(p.target.pos, package.target.pos)
			if not seadUp and SEAD_TASKS[p.task] and d <= c.gateSamNm * NM then
				seadUp = true
			elseif not capUp and CAP_TASKS[p.task] and d <= c.gateCapNm * NM then
				capUp = true
			end
		end
	end
	if seadUp and capUp then
		if held > 0 then
			RC.dcs.log(string.format("air: %s %s -> %s launches: %s up (held %d s)", package.side, package.task,
				tostring(package.target.name), (gate.sead and gate.cap) and "its SEAD and CAP are" or (gate.sead and "its SEAD is"
				or "its CAP is"), math.floor(held)))
		end
		return true
	end
	if held >= c.gateMaxHoldSeconds then
		O.stats.gateTimedOut = O.stats.gateTimedOut + 1
		RC.dcs.log(string.format("air: %s %s -> %s launches without its %s after %d s", package.side, package.task,
			tostring(package.target.name), seadUp and "CAP" or "SEAD", math.floor(held)))
		return true
	end
	if held == 0 then
		O.stats.gateHeld = O.stats.gateHeld + 1
		RC.dcs.log(string.format("air: %s %s -> %s holds until its %s flies", package.side, package.task,
			tostring(package.target.name), (not seadUp and not capUp) and "SEAD and CAP" or (not seadUp and "SEAD" or "CAP")))
	end
	return false
end

-- Reassessment (doctrines with operations.reassess), from the commander's watch tick.
function O.reassess(side, now)
	local c = cfg()
	local op = O.current(side)
	if not op or not doctrine(side).reassess or op.redirects >= 1 or now - op.since < c.reassessMinAge then
		return nil
	end
	local cp = S.cps[op.cp]
	if not cp or cp.owner == side then
		return nil
	end
	local C = RC.commander
	local airRisk, groundRisk = 0, 0
	if C.areaRisk then
		airRisk, groundRisk = C.areaRisk(side, { kind = "cp", id = cp.id, cpId = cp.id, pos = cp.pos })
	end
	local badFight = math.max(airRisk or 0, groundRisk or 0) >= c.badFightRisk
	local reinforced = (cp.strength or 0) - (op.startStrength or 0) >= c.reinforced
		or (op.startDeployable > 0 and T.deployable(cp) >= op.startDeployable * (1 + c.reinforced))
	-- Players moved: the most pressured own base is far from the operation.
	local pressured, pressure = nil, 0
	for _, own in ipairs(T.cpsOf(side)) do
		local p = C.pressureOn and C.pressureOn(side, own.id) or 0
		if p > pressure then
			pressured, pressure = own, p
		end
	end
	local playerShift = pressured and pressure >= 10 and T.distance(pressured.pos, cp.pos) > 2 * radius()
	if not (badFight or reinforced or playerShift) then
		op.votes, op.alternative = 0, nil
		return nil
	end
	local currentScore = C.scoreMainEffort(side, cp)
	local best, bestScore = nil, -math.huge
	for _, other in ipairs(T.cpsOf(T.enemy(side))) do
		if other ~= cp and other.type ~= "offmap" and #T.frontEnemies(other) > 0 then
			local score = C.scoreMainEffort(side, other)
			if playerShift and T.distance(other.pos, pressured.pos) <= 2 * radius() then
				score = score * 1.5
			end
			if score > bestScore then
				best, bestScore = other, score
			end
		end
	end
	if not best or bestScore < currentScore * c.redirectRatio then
		op.votes, op.alternative = 0, nil
		return nil
	end
	if op.alternative == best.id then
		op.votes = op.votes + 1
	else
		op.alternative, op.votes = best.id, 1
	end
	if op.votes < c.confirmations then
		return nil
	end
	local why = (playerShift and "players moved to " .. pressured.name) or (badFight and "bad losses")
		or "the target was reinforced"
	O.stats.redirects = O.stats.redirects + 1
	C.redirectMainEffort(side, best, why)
	return best
end

function O.tick()
	if not enabled() then
		return
	end
	local now = clock()
	for _, side in ipairs({ "blue", "red" }) do
		if now >= (O.nextReassess[side] or 0) then
			O.nextReassess[side] = now + cfg().reassessSeconds
			RC.dcs.try("operation " .. side, O.reassess, side, now)
		end
	end
end

function O.describe(side)
	local op = O.current(side)
	if not op then
		return nil
	end
	local cp = S.cps[op.cp]
	return string.format("operation %s against %s%s", op.type, cp and cp.name or "?",
		op.feint and S.cps[op.feint.cp] and (", feint at " .. S.cps[op.feint.cp].name) or "")
end
