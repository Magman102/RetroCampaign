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
