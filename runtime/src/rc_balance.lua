-- rc_balance: difficulty and player-count stages (owner, 2026-11-28; balance review
-- docs/research/balance_review.md B4/B5). Ideas from Foothold's CAP/CAS/SEAD stage
-- tables and its easy/medium/hard presets; our own tables and code.
--
--   stages    how hard the AI side presses, by the number of active players on the
--             other side (attack packages, CAP packages, aircraft in the air, helicopter
--             flights). With nobody on the server both sides use the first stage.
--   support   the AI of a side that has players of its own, by those players: a lone
--             pilot gets more help, a full server leaves the targets to the players.
--   presets   easy / medium / hard: how the stages are scaled, and the AI side's income,
--             production, restock delivery, repair and convoy times.
--
-- "Active" players: people in a unit that is not on balance.ignoreTypes (transports
-- cannot fight; Foothold leaves such types out of its counts too).
-- Pure logic; the player counts come from rc_air (A.scaling.applied, with its rise and
-- drop delays).

RC.balance = {}
local B = RC.balance

local function cfg()
	return RC.config.balance or {}
end

function B.enabled()
	return cfg().enabled == true
end

local function preset()
	local c = cfg()
	return (c.presets or {})[c.difficulty or "medium"] or (c.presets or {}).medium or {}
end
B.preset = preset

-- "ai": the side the players fight (it gets the difficulty's strength), "players": the
-- players' side (its AI gives the support), "pvp": both sides have players by design.
function B.role(side)
	local ps = cfg().playerSide or "blue"
	if ps == "both" then
		return "pvp"
	end
	return (side == ps) and "players" or "ai"
end

local function stageFor(list, n)
	local pick = list[1]
	for _, s in ipairs(list or {}) do
		if n >= s.players then
			pick = s
		end
	end
	return pick
end

local function counts()
	local applied = RC.air and RC.air.scaling and RC.air.scaling.applied or { blue = 0, red = 0 }
	return applied.blue or 0, applied.red or 0
end

local function scaledValue(v, factor)
	if not v then
		return nil
	end
	return math.max(1, math.floor(v * factor + 0.5))
end

-- Share of land bases `side` held at the start that it has lost since (0 when it holds
-- as many as it did or more).
function B.lostShare(side)
	local own, total, ownStart, totalStart = 0, 0, 0, 0
	for _, cp in ipairs(RC.state.cpList or {}) do
		if cp.type ~= "offmap" and cp.type ~= "carrier" and cp.type ~= "lha" then
			if cp.owner == "blue" or cp.owner == "red" then
				total = total + 1
				own = own + ((cp.owner == side) and 1 or 0)
			end
			local first = cp.src and cp.src.owner
			if first == "blue" or first == "red" then
				totalStart = totalStart + 1
				ownStart = ownStart + ((first == side) and 1 or 0)
			end
		end
	end
	if total == 0 or totalStart == 0 then
		return 0
	end
	return math.max(0, ownStart / totalStart - own / total)
end

-- Extra pressure of the AI side from its personality's `echelons` (rc_personality; Deep
-- Battle's follow-on echelons): growth, losing (each a share, 0.2 = +20 %).
function B.progression(side)
	local p = (RC.personality and RC.personality.of(side).echelons) or {}
	local growth, losing = 0, 0
	if (p.growthPerHour or 0) > 0 then
		local hours = (RC.persist and RC.persist.elapsed and RC.persist.elapsed() or 0) / 3600
		growth = math.min(p.growthMax or 0, hours * p.growthPerHour)
	end
	if (p.losing or 0) > 0 then
		losing = math.min(p.losingMax or 0, B.lostShare(side) * p.losing)
	end
	return growth, losing
end

local function progressionFactor(side)
	local growth, losing = B.progression(side)
	return 1 + growth + losing
end

-- The cap of `kind` ("attack", "cap", "aircraft", "extras") for `side`'s AI, or nil
-- when balance is off (the caller keeps its config value).
function B.cap(kind, side)
	if not B.enabled() then
		return nil
	end
	local c = cfg()
	local blue, red = counts()
	local own = (side == "blue") and blue or red
	local enemy = (side == "blue") and red or blue
	local p = preset()
	local role = B.role(side)
	if blue + red == 0 then
		-- Nobody on: both sides tick over at the first stage.
		return scaledValue(c.stages[1][kind], 1)
	end
	if role == "ai" then
		return scaledValue(stageFor(c.stages, enemy)[kind], (p.pressure or 1) * progressionFactor(side))
	end
	if role == "players" then
		if own == 0 then
			-- (players only on the AI side, e.g. a red slot taken in a PvE campaign)
			return scaledValue(stageFor(c.stages, enemy)[kind], 1)
		end
		return scaledValue(stageFor(c.support, own)[kind], p.support or 1)
	end
	-- PvP: the enemy's players set the pressure; own players take their share.
	local pressure = stageFor(c.stages, enemy)[kind]
	if own > 0 then
		pressure = math.min(pressure, stageFor(c.support, own)[kind])
	end
	return scaledValue(pressure, 1)
end

-- The AI side's economy follows the difficulty; the players' side and PvP stay at x1.
local function aiFactor(side, key)
	if not B.enabled() or B.role(side) ~= "ai" then
		return 1
	end
	return preset()[key] or 1
end

function B.incomeFactor(side)
	return aiFactor(side, "income")
end

function B.productionFactor(side)
	return aiFactor(side, "production")
end

-- Restock delivery time (B1): x this.
function B.deliveryFactor(side)
	return aiFactor(side, "delivery")
end

-- Convoy and routine-run intervals: x this.
function B.convoyFactor(side)
	return aiFactor(side, "convoy")
end

-- Repair times (runways, bridges): x this. The AI side takes longer while fewer than
-- lowPlayerCount players are on (Foothold's "extra red repair time at low player count").
function B.repairFactor(side)
	local f = aiFactor(side, "repair")
	if B.enabled() and B.role(side) == "ai" then
		local blue, red = counts()
		local players = (side == "blue") and red or blue
		if players < (cfg().lowPlayerCount or 2) then
			f = f * (1 + (preset().lowPlayerRepair or 0))
		end
	end
	return f
end

-- Ground reinforcement (procurement's front reserve factor): x this. A big group meets
-- a stronger ground war too: +groundPerStage for each stage above the default one.
function B.reserveFactor(side)
	if not B.enabled() or B.role(side) == "players" then
		return 1
	end
	local c = cfg()
	local blue, red = counts()
	local enemy = (side == "blue") and red or blue
	local index, base = 1, c.defaultStage or 4
	for i, s in ipairs(c.stages) do
		if enemy >= s.players then
			index = i
		end
	end
	return 1 + math.max(0, index - base) * (c.groundPerStage or 0)
end

---------------------------------------------------------------------------
-- The AI side answers what the players do (balance.answer)
---------------------------------------------------------------------------
-- Owner, 2026-12-30: "players would also be doing strikes, clearing sams, and bombing armor
-- groups away from the front, and the red ai commander should match that to makeup the
-- balance".
--   in the air      what the players destroyed lately (deeds, by kind of job) sets the share
--                   of each kind of attack its commander plans and launches (rc_commander)
--   on the ground   the vehicles its fronts lost beyond the enemy's losses come again from
--                   its rear, by road (rc_procurement), and its line may be that much longer
-- Mission time, not saved.
B.JOBS = { "front", "armor", "sam", "strike" }
B.TASK_JOB = { CAS = "front", BAI = "armor", ARMED_RECON = "armor", DEAD = "sam", SEAD = "sam",
	STRIKE = "strike", OCA_AIRCRAFT = "strike", OCA_RUNWAY = "strike", ANTISHIP = "strike" }
B.deeds = { blue = {}, red = {} } -- by the players of a side: job -> { n, at }, fading
B.lineLosses = {} -- side -> { n, at }, fading
B.behind = { blue = 0, red = 0 } -- front vehicles lost beyond the enemy's losses, not yet sent again

local function answerCfg(side)
	local a = cfg().answer
	if not (B.enabled() and a and a.enabled) then
		return nil
	end
	local blue, red = counts()
	return (B.role(side) == "ai" or blue + red == 0) and a or nil
end
B.answers = answerCfg

local OTHER = { blue = "red", red = "blue" }

local function faded(row, now, half)
	return row and row.n * 0.5 ^ ((now - row.at) / half) or 0
end

local function halfLife()
	return ((cfg().answer or {}).halfLifeMinutes or 30) * 60
end

-- A player of `side` destroyed something: `job` is one of B.JOBS.
function B.noteDeed(side, job)
	local rows = B.deeds[side]
	if rows and job then
		local now = RC.dcs.now()
		rows[job] = { n = faded(rows[job], now, halfLife()) + 1, at = now }
	end
end

-- A front vehicle of `side` was lost.
function B.noteLineLoss(side)
	local other = OTHER[side]
	if other then
		local most = (cfg().answer or {}).maxBehind or 40
		B.behind[side] = math.min(most, B.behind[side] + 1)
		B.behind[other] = math.max(0, B.behind[other] - 1)
		local now = RC.dcs.now()
		B.lineLosses[side] = { n = faded(B.lineLosses[side], now, halfLife()) + 1, at = now }
	end
end

-- How much of each job `side`'s AI should fly: job -> weight, nil while the enemy's players
-- have done too little to answer.
function B.answerWeights(side)
	local a = answerCfg(side)
	if not a then
		return nil
	end
	local now, sum, n = RC.dcs.now(), 0, {}
	for _, job in ipairs(B.JOBS) do
		n[job] = faded(B.deeds[OTHER[side]][job], now, halfLife())
		sum = sum + n[job]
	end
	if sum < (a.minDeeds or 3) then
		return nil
	end
	local floor = a.floor or 0.1 -- (no kind of attack is given up altogether)
	for _, job in ipairs(B.JOBS) do
		n[job] = math.max(floor, n[job] / sum)
	end
	return n
end

-- The next of `jobs` to serve: the one furthest behind its weight. `have`: job -> packages.
function B.nextJob(weights, have, open)
	local best, bestKey = nil, math.huge
	for _, job in ipairs(B.JOBS) do
		local key = open[job] and ((have[job] or 0) + 1) / weights[job] or math.huge
		if key < bestKey then
			best, bestKey = job, key
		end
	end
	return best
end

-- How the ground fight has gone for `side` lately: 1 or better to 0.4 (it lost far more line
-- vehicles than the enemy). Its commander judges a front's force ratio by it.
function B.exchange(side)
	local a = answerCfg(side)
	if not a then
		return 1
	end
	local now = RC.dcs.now()
	local own, theirs = faded(B.lineLosses[side], now, halfLife()), faded(B.lineLosses[OTHER[side]], now, halfLife())
	return math.max(0.4, math.min(1, (theirs + 8) / (own + 8)))
end

-- Extra line groups on a hot front for a side that loses more than the enemy.
function B.extraGroups(side)
	local a = answerCfg(side)
	return a and math.min(a.extraGroups or 0, math.floor(B.behind[side] / (a.behindPerGroup or 6))) or 0
end

-- Is this player unit active (counted)? Transports are not.
function B.counts(typeName)
	return not (cfg().ignoreTypes or {})[tostring(typeName)]
end

-- One line for the F10 status page and the log.
function B.describe(side)
	if not B.enabled() then
		return nil
	end
	local blue, red = counts()
	local growth, losing = 0, 0
	if B.role(side) == "ai" then
		growth, losing = B.progression(side)
	end
	return string.format("Difficulty %s; %d blue and %d red players counted; %s AI: %d attack, %d CAP, %d aircraft%s",
		tostring(cfg().difficulty or "medium"), blue, red, side, B.cap("attack", side) or 0, B.cap("cap", side) or 0,
		B.cap("aircraft", side) or 0, (growth + losing > 0)
			and string.format(" (echelons: pressure +%d %% campaign time, +%d %% bases lost)",
				math.floor(growth * 100 + 0.5), math.floor(losing * 100 + 0.5)) or "")
end
