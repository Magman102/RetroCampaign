-- rc_theater: read-only questions about the campaign state (plan.md section 6.2).
-- Ports of the small ControlPoint/Income helpers the economy and commander use.
-- Source: game/theater/controlpoint.py, game/income.py (see docs/retribution-notes.md).

RC.theater = {}
local T = RC.theater
local S = RC.state

local NM = 1852

function T.enemy(side)
	if side == "blue" then return "red" end
	if side == "red" then return "blue" end
	return nil
end

function T.distance(a, b)
	local dx, dy = a.x - b.x, a.y - b.y
	return math.sqrt(dx * dx + dy * dy)
end

function T.nm(metres)
	return metres / NM
end

-- The DCS heading (radians, 0 = north, clockwise) from `pos` toward `side`'s nearest
-- enemy: the closest base the other side holds (off-map bases left out). nil if none.
function T.threatHeading(pos, side)
	local enemy = T.enemy(side)
	local best, bestD = nil, math.huge
	for _, cp in ipairs(S.cpList) do
		if cp.owner == enemy and cp.type ~= "offmap" then
			local d = T.distance(pos, cp.pos)
			if d < bestD then
				best, bestD = cp, d
			end
		end
	end
	if not best then
		return nil
	end
	local h = math.atan2(best.pos.y - pos.y, best.pos.x - pos.x)
	return h < 0 and h + 2 * math.pi or h
end

function T.cpsOf(side)
	local out = {}
	for _, cp in ipairs(S.cpList) do
		if cp.owner == side then
			out[#out + 1] = cp
		end
	end
	return out
end

-- Connected control points held by the other side: the active fronts of `cp`.
function T.frontEnemies(cp)
	local out = {}
	local enemy = T.enemy(cp.owner)
	for _, id in ipairs(cp.connected) do
		local other = S.cps[id]
		if other and other.owner == enemy then
			out[#out + 1] = other
		end
	end
	return out
end

function T.hasActiveFront(cp)
	return #T.frontEnemies(cp) > 0
end

-- Living statics of the control point's objectives of one category ("ammo", ...).
function T.aliveStatics(cp, category)
	local n = 0
	for _, id in ipairs(cp.objectives) do
		local objective = S.objectives[id]
		if objective and objective.category == category then
			for _, group in ipairs(objective.groups) do
				for _, unit in ipairs(group.units) do
					if unit.alive and (unit.kind == "static" or unit.kind == "scenery") then -- map buildings count too
						n = n + 1
					end
				end
			end
		end
	end
	return n
end

-- controlpoint.py:1213: min(max supply, 15 + 12 x alive ammo-depot statics).
function T.frontLineCapacity(cp)
	local rules = S.data.rules
	local maxSupply = S.meta.settings.perf_frontline_units_max_supply or 60
	local depots = T.aliveStatics(cp, "ammo")
	-- Plan 8.4: an ammo depot only counts while it is stocked.
	if RC.logistics and RC.logistics.enabled() and RC.logistics.stockOf(cp).ammo <= 0 then
		depots = 0
	end
	return math.min(maxSupply, rules.freeFrontlineUnitSupply + rules.ammoDepotFrontlineUnitContribution * depots)
end

local function total(counts)
	local n = 0
	for _, c in pairs(counts) do
		n = n + c
	end
	return n
end

function T.armorTotal(cp)
	return total(cp.armor)
end

-- "allocated" in Retribution: present + ordered (+ in transfer, from Phase 5b).
function T.allocatedTotal(cp)
	return total(cp.armor) + total(cp.pendingOrders)
end

-- Plan 10.5: a starving base fields less. Applied before the stance rules, so
-- Retribution's own thresholds turn low supply into DEFENSIVE or RETREAT.
function T.supplyFactor(cp)
	local supply = cp.supply or 1
	if RC.logistics and RC.logistics.enabled() then
		supply = RC.logistics.level(cp) -- fuel and ammo actually at the base
	end
	if supply >= 0.5 then
		return 1
	elseif supply >= 0.25 then
		return 0.6
	end
	return 0.3
end

function T.deployable(cp)
	return math.floor(math.min(T.frontLineCapacity(cp), T.armorTotal(cp)) * T.supplyFactor(cp))
end

-- Line vehicles (what can hold or take ground: tanks, IFVs, APCs, ATGM carriers,
-- recon) a base can field, as T.deployable. Artillery and air defence are left out:
-- the commander's stances use this (owner, Dust To Dust: red at FOB Fars Border had
-- 24 "deployable" vehicles, all guns and air defence, and chose BREAKTHROUGH with
-- nothing that could attack).
local LINE_CLASSES = { TANK = true, IFV = true, APC = true, ATGM = true, RECON = true }
T.LINE_CLASSES = LINE_CLASSES

function T.lineArmor(cp)
	local n = 0
	for variant, count in pairs(cp.armor or {}) do
		local info = S.data.unitTypes.ground[variant]
		if info and LINE_CLASSES[info.unitClass] then
			n = n + count
		end
	end
	return n
end

function T.lineDeployable(cp)
	return math.floor(math.min(T.frontLineCapacity(cp), T.lineArmor(cp)) * T.supplyFactor(cp))
end

function T.price(variant)
	local types = S.data.unitTypes
	local t = types.ground[variant] or types.aircraft[variant] or types.ship[variant]
	return t and t.price or 0
end

-- Can this base receive new ground units: it has a factory, or a chain of own
-- connected bases leads to one (the transit network arrives in Phase 5b).
function T.canRecruit(cp)
	if not cp.src.canDeployGroundUnits then
		return false
	end
	local seen, queue = { [cp.id] = true }, { cp }
	local head = 1
	while queue[head] do
		local at = queue[head]
		head = head + 1
		if at.src.hasFactory and T.aliveStatics(at, "factory") > 0 then
			return true
		end
		for _, id in ipairs(at.connected) do
			local other = S.cps[id]
			if other and other.owner == cp.owner and not seen[id] then
				seen[id] = true
				queue[#queue + 1] = other
			end
		end
	end
	return false
end

-- income.py:25. Returns total, fromBases, fromBuildings.
function T.income(side)
	local rewards = S.data.economy.rewards
	local bases, buildings = 0, 0
	for _, cp in ipairs(S.cpList) do
		if cp.owner == side then
			bases = bases + (cp.src.incomePerTurn or 0)
			for _, id in ipairs(cp.objectives) do
				local objective = S.objectives[id]
				local reward = objective and rewards[objective.category]
				if reward then
					for _, group in ipairs(objective.groups) do
						for _, unit in ipairs(group.units) do
							if unit.alive and (unit.kind == "static" or unit.kind == "scenery") then -- map buildings count too
								buildings = buildings + reward
							end
						end
					end
				end
			end
		end
	end
	local multiplier = S.data.economy.incomeMultiplier[side] or 1
	return (bases + buildings) * multiplier, bases, buildings
end

-- Per-side setting: Retribution keeps blue's under the plain name and red's under
-- "<name>_red" (procurement) or "enemy_"/"opfor_" names (handled by the callers).
function T.setting(name, side)
	local settings = S.meta.settings
	if side == "red" and settings[name .. "_red"] ~= nil then
		return settings[name .. "_red"]
	end
	return settings[name]
end
