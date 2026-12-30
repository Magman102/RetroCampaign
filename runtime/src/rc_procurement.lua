-- rc_procurement: port of game/procurement.py (ProcurementAi), run for BOTH sides,
-- made continuous (owner 2026-11-28: commanders decide what to buy, where and how to
-- use it at all times, not every 6 hours). P.tick runs every procurement.checkSeconds:
--   1. runway repairs, the bases with the most aircraft first
--   2. ground reinforcements (Retribution's share and rules, the commander's priority
--      bases first, the difficulty's reserve for a big group)
--   3. aircraft: the commander's requests (missions it could not fill), then the
--      restock of squadrons below their starting strength (balance review B1)
--   4. transport stock
-- Line references are to the dev source; see docs/retribution-notes.md section 7.
-- Pure logic: no DCS calls. Bought vehicles are ready to leave after
-- economy.groundDeliveryMinutes; aircraft arrive after restock.deliveryMinutes (rc_economy).

RC.procurement = {}
local P = RC.procurement
local S = RC.state
local T = RC.theater
local D = RC.dcs

P.random = math.random -- replaceable in tests
P.requests = { blue = {}, red = {} } -- AircraftProcurementRequest lists (from the commander)

local function unitClass(variant)
	local t = S.data.unitTypes.ground[variant]
	return t and t.unitClass or nil
end

local function countsValue(counts)
	local value = 0
	for variant, n in pairs(counts) do
		value = value + n * T.price(variant)
	end
	return value
end

-- Units the faction may buy for the front: front-line and artillery units.
local function groundCatalogue(side)
	local faction = S.data.factions[side]
	local out, seen = {}, {}
	for _, list in ipairs({ faction.frontlineUnits or {}, faction.artilleryUnits or {} }) do
		for _, variant in ipairs(list) do
			if not seen[variant] then
				seen[variant] = true
				out[#out + 1] = variant
			end
		end
	end
	return out
end

-- procurement.py:52 calculate_ground_unit_budget_share
function P.groundShare(side)
	local faction = S.data.factions[side]
	local catalogue = groundCatalogue(side)
	if #catalogue == 0 then
		return 0
	end
	local squadrons = 0
	local aircraftValue = 0
	for _, sq in ipairs(S.squadronList) do
		if sq.side == side then
			squadrons = squadrons + 1
			aircraftValue = aircraftValue + (sq.owned + sq.pending) * T.price(sq.aircraft)
		end
	end
	if #(faction.aircraft or {}) == 0 or squadrons == 0 then
		return 1
	end
	local armorValue = 0
	for _, cp in ipairs(S.cpList) do
		if cp.owner == side then
			armorValue = armorValue + countsValue(cp.armor) + countsValue(cp.pendingOrders)
		end
	end
	local air = (T.setting("auto_procurement_balance", side) or 50) / 100
	-- (A balance of 0 or 100 with one value at zero would be 0/0: Dec 1 review.)
	local whole = aircraftValue * air + armorValue * (1 - air)
	if whole <= 0 then
		return air
	end
	return aircraftValue * air / whole
end

-- procurement.py:256 ground_reinforcement_candidate
function P.reinforcementCandidate(side)
	local best, bestTotal = nil, nil
	local factor = (T.setting("frontline_reserves_factor", side) or 130) / 100
	-- Extension (commander.defensivePlan.procurement): among the front bases that are
	-- below their target, the commander's priority bases (main effort, defensive plan)
	-- count as that much less supplied with armour. Off: Retribution's rule.
	local weighted = RC.config.commander.defensivePlan.procurement and RC.commander and RC.commander.supplyPriority
	-- A big group of players meets a stronger ground war too (rc_balance).
	factor = factor * (RC.balance and RC.balance.reserveFactor(side) or 1)
	local minSupply = RC.logistics.enabled() and RC.config.procurement.reinforceMinSupply or 0
	for _, cp in ipairs(S.cpList) do
		-- (a front base that cannot feed new vehicles gets none: they would stand idle)
		if cp.owner == side and T.hasActiveFront(cp) and T.canRecruit(cp)
			and (minSupply <= 0 or RC.logistics.level(cp) >= minSupply) then
			local allocated = T.allocatedTotal(cp)
			local rank = weighted and allocated / RC.commander.supplyPriority(cp) or allocated
			if allocated < T.frontLineCapacity(cp) * factor and (not bestTotal or rank < bestTotal) then
				best, bestTotal = cp, rank
			end
		end
	end
	if best then
		return best
	end
	bestTotal = nil
	local target = T.setting("reserves_procurement_target", side) or 10
	for _, cp in ipairs(S.cpList) do
		if cp.owner == side and T.canRecruit(cp) then
			local allocated = T.allocatedTotal(cp)
			if allocated < target and (not bestTotal or allocated < bestTotal) then
				best, bestTotal = cp, allocated
			end
		end
	end
	return best
end

-- procurement.py:166 most_needed_unit_class
function P.mostNeededClass(cp, side)
	local ratios = S.data.factions[side].doctrine.ground_unit_procurement_ratios.ratios
	local weightSum = 0
	for _, weight in pairs(ratios) do
		weightSum = weightSum + weight
	end
	local has = {}
	for _, variant in ipairs(groundCatalogue(side)) do
		local class = unitClass(variant)
		if class then
			has[class] = true
		end
	end
	local costByClass, totalCost = {}, 0
	for _, counts in ipairs({ cp.armor, cp.pendingOrders }) do
		for variant, n in pairs(counts) do
			local class = unitClass(variant)
			local cost = n * T.price(variant)
			if class then
				costByClass[class] = (costByClass[class] or 0) + cost
			end
			totalCost = totalCost + cost
		end
	end
	local best, bestFulfilment = "TANK", nil
	-- Fixed order so equal fulfilments resolve the same way every time.
	for _, class in ipairs({ "TANK", "ATGM", "APC", "IFV", "ARTILLERY", "SHORAD", "RECON" }) do
		local weight = ratios[class] or 0
		if has[class] and weight > 0 and weightSum > 0 then
			local desired = weight / weightSum
			local share = (totalCost > 0) and ((costByClass[class] or 0) / totalCost) or 0
			if share < desired then
				local fulfilment = share / desired
				if not bestFulfilment or fulfilment < bestFulfilment then
					best, bestFulfilment = class, fulfilment
				end
			end
		end
	end
	return best
end

-- procurement.py:127 affordable_ground_unit_of_class
function P.affordableUnit(side, class, budget)
	local catalogue = groundCatalogue(side)
	local ofClass, any = {}, {}
	local factionHasClass = false
	for _, variant in ipairs(catalogue) do
		local price = T.price(variant)
		if unitClass(variant) == class then
			factionHasClass = true
			if price <= budget then
				ofClass[#ofClass + 1] = variant
			end
		end
		if price <= budget then
			any[#any + 1] = variant
		end
	end
	local pool = factionHasClass and ofClass or any
	if #pool == 0 then
		return nil
	end
	return pool[P.random(1, #pool)]
end

-- procurement.py:144 reinforce_front_line. Returns the unspent budget and the count.
function P.reinforceFrontLine(side, budget)
	local bought = 0
	while budget > 0 and bought < 500 do -- hard stop: never loop forever
		local cp = P.reinforcementCandidate(side)
		if not cp then
			break
		end
		local variant = P.affordableUnit(side, P.mostNeededClass(cp, side), budget)
		if not variant then
			break
		end
		budget = budget - T.price(variant)
		if not next(cp.pendingOrders) then
			-- ready to leave its rear base after groundDeliveryMinutes (rc_economy)
			cp.ordersReadyAt = RC.economy.now() + (RC.config.economy.groundDeliveryMinutes or 60) * 60
		end
		cp.pendingOrders[variant] = (cp.pendingOrders[variant] or 0) + 1
		bought = bought + 1
	end
	return budget, bought
end

local function canFly(sq, task)
	if sq.primaryTask == task then
		return true
	end
	for _, t in ipairs(sq.autoTasks) do
		if t == task then
			return true
		end
	end
	return false
end

-- procurement.py:213 purchase_aircraft. A request: { near = cpId, task = , number = }.
-- Squadron order: airwing.py best_squadrons_for score (primary-task mismatch +
-- distance / 75 NM); the aircraft-priority term needs the commander (Phase 4).
function P.purchaseAircraft(side, budget)
	local bought = 0
	for _, request in ipairs(P.requests[side]) do
		local near = S.cps[request.near]
		local candidates = {}
		for _, sq in ipairs(S.squadronList) do
			local base = S.cps[sq.cp]
			local heli = (S.data.unitTypes.aircraft[sq.aircraft] or {}).helicopter and true or false
			if sq.side == side and base and base.owner == side and canFly(sq, request.task)
				and (request.helicopter == nil or request.helicopter == heli)
				and sq.owned + sq.pending + request.number <= sq.maxSize
				and (not sq.pilotLimit or sq.pilots > 0) then
				local score = (sq.primaryTask ~= request.task and 1 or 0)
				if near then
					score = score + T.nm(T.distance(base.pos, near.pos)) / 75
				end
				candidates[#candidates + 1] = { sq = sq, score = score }
			end
		end
		table.sort(candidates, function(a, b)
			if a.score ~= b.score then
				return a.score < b.score
			end
			return a.sq.id < b.sq.id
		end)
		for _, candidate in ipairs(candidates) do
			local cost = T.price(candidate.sq.aircraft) * request.number
			if cost <= budget then
				budget = budget - cost
				RC.economy.orderAircraft(candidate.sq, request.number, P.deliverySeconds(side), cost)
				bought = bought + request.number
				break
			end
		end
	end
	P.requests[side] = {}
	return budget, bought
end

-- How long a bought aircraft takes to arrive (restock.deliveryMinutes x the difficulty).
function P.deliverySeconds(side)
	local r = RC.config.procurement.restock or {}
	return (r.deliveryMinutes or 90) * 60 * (RC.balance and RC.balance.deliveryFactor(side) or 1)
end

-- The strength a squadron is refilled to: what it started the campaign with.
function P.restockTarget(sq)
	return math.min(sq.maxSize or 0, (sq.src.owned or 0) + (sq.src.pendingDeliveries or 0))
end

-- Restock (balance review B1): squadrons below their starting strength, refilled from
-- the budget a pair at a time. The commander's order: the share missing, x the tasks
-- it asked for and could not fill, x its priority for the base (main effort, defensive
-- plan), x how badly the squadron was hit. Not for bases about to fall (a plane base on
-- a front at under 30 % strength), not without pilots. Returns budget left, bought.
function P.restock(side, budget, requests)
	local r = RC.config.procurement.restock or {}
	if not r.enabled then
		return budget, 0
	end
	local wanted = {}
	for _, request in ipairs(requests or P.requests[side]) do
		wanted[request.task] = (wanted[request.task] or 0) + request.number
	end
	local candidates = {}
	for _, sq in ipairs(S.squadronList) do
		local base = S.cps[sq.cp]
		local target = P.restockTarget(sq)
		local missing = target - sq.owned - sq.pending
		local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
		local falling = base and not info.helicopter and T.hasActiveFront(base) and (base.strength or 1) < 0.3
		local pilots = not sq.pilotLimit or sq.pilots > sq.owned + sq.pending
		if sq.side == side and base and base.owner == side and missing > 0 and not falling and pilots
			and not (RC.logistics.isTransport and RC.logistics.isTransport(sq)) then
			local need = 1 + (wanted[sq.primaryTask] or 0)
			for _, t in ipairs(sq.autoTasks) do
				need = need + 0.5 * (wanted[t] or 0)
			end
			local priority = RC.commander and RC.commander.supplyPriority and RC.commander.supplyPriority(base) or 1
			local hit = 1 + (sq.lost or 0) / math.max(1, target)
			candidates[#candidates + 1] = { sq = sq, missing = missing, score = missing / target * need * priority * hit }
		end
	end
	table.sort(candidates, function(a, b)
		if a.score ~= b.score then
			return a.score > b.score
		end
		return a.sq.id < b.sq.id
	end)
	local bought, limit = 0, r.maxPerCheck or 6
	for _, c in ipairs(candidates) do
		if bought >= limit then
			break
		end
		local n = math.min(c.missing, 2, limit - bought)
		local cost = T.price(c.sq.aircraft) * n
		if n > 0 and cost <= budget then
			budget = budget - cost
			RC.economy.orderAircraft(c.sq, n, P.deliverySeconds(side), cost)
			bought = bought + n
		end
	end
	return budget, bought
end

-- Bought supplies (procurement.supply): the neediest front base below `below` gets
-- fuel and ammo for its deficit, at most tonsPerCheck and maxBudgetShare of the budget,
-- the commander's priority bases first. Delivered (rc_economy) to the base that
-- supplies it, so convoys still carry it. Returns budget left, tonnes bought.
function P.buySupply(side, budget)
	local c = RC.config.procurement.supply
	if not (c and c.enabled and RC.logistics.enabled()) then
		return budget, 0
	end
	local L = RC.logistics
	local needy = {}
	for _, cp in ipairs(S.cpList) do
		if cp.owner == side and T.hasActiveFront(cp) and cp.type ~= "carrier" and cp.type ~= "lha" then
			local level = L.level(cp)
			if level < c.below then
				local fuelNeed, ammoNeed = L.deficit(cp)
				-- What is on the way, and what the base that supplies it can already spare
				-- (bought loads wait there for a convoy), count.
				local supplier = L.supplierFor(cp)
				local spareFuel, spareAmmo = 0, 0
				if supplier and supplier ~= cp then
					spareFuel, spareAmmo = L.spare(supplier)
				end
				fuelNeed, ammoNeed = math.max(0, fuelNeed - spareFuel), math.max(0, ammoNeed - spareAmmo)
				local open = fuelNeed + ammoNeed - RC.economy.supplyDue(cp)
				if open >= 1 then
					local key = level / (RC.commander and RC.commander.supplyPriority and RC.commander.supplyPriority(cp) or 1)
					needy[#needy + 1] = { cp = cp, key = key, fuel = fuelNeed, ammo = ammoNeed, open = open }
				end
			end
		end
	end
	table.sort(needy, function(a, b)
		if a.key ~= b.key then
			return a.key < b.key
		end
		return a.cp.id < b.cp.id
	end)
	local money = budget * (c.maxBudgetShare or 0.5)
	local spent, bought = 0, 0
	local seconds = (c.deliveryMinutes or 60) * 60 * (RC.balance and RC.balance.deliveryFactor(side) or 1)
	for _, n in ipairs(needy) do
		local tons = math.min(c.tonsPerCheck or 120, n.open)
		local ammo = math.min(n.ammo, tons, (money - spent) / c.ammoCostPerTon)
		local fuel = math.min(n.fuel, tons - ammo, (money - spent - ammo * c.ammoCostPerTon) / c.fuelCostPerTon)
		if ammo + fuel >= 1 then
			local cost = ammo * c.ammoCostPerTon + fuel * c.fuelCostPerTon
			local to = L.supplierFor(n.cp) or n.cp
			RC.economy.orderSupply(to, n.cp, fuel, ammo, seconds)
			RC.dcs.detail(string.format("procurement %s: bought %.0f t of ammo and %.0f t of fuel for %s (%.0f), delivered to %s",
				side, ammo, fuel, n.cp.name, cost, to.name))
			spent, bought = spent + cost, bought + ammo + fuel
		end
	end
	return budget - spent, bought
end

-- Runway repairs (controlpoint.py RunwayStatus.begin_repair), by time: the bases with
-- the most aircraft first. Returns budget left, repairs started.
function P.repairRunways(side, budget)
	local cost = S.data.economy.runwayRepairCost or 100
	local list = {}
	for _, cp in ipairs(S.cpList) do
		if cp.owner == side and cp.runwayDamaged and not cp.runwayRepairAt and not cp.runwayRepairTurns then
			local aircraft = 0
			for _, sq in ipairs(S.squadronList) do
				if sq.cp == cp.id then
					aircraft = aircraft + sq.owned
				end
			end
			list[#list + 1] = { cp = cp, aircraft = aircraft }
		end
	end
	table.sort(list, function(a, b)
		if a.aircraft ~= b.aircraft then
			return a.aircraft > b.aircraft
		end
		return a.cp.id < b.cp.id
	end)
	local repairs = 0
	local factor = RC.balance and RC.balance.repairFactor(side) or 1
	for _, entry in ipairs(list) do
		if budget < cost then
			break
		end
		entry.cp.runwayRepairAt = RC.economy.now() + (RC.config.economy.runwayRepairMinutes or 240) * 60 * factor
		budget = budget - cost
		repairs = repairs + 1
		RC.dcs.log(string.format("economy: %s repairs the runway at %s (%d min)", side, entry.cp.name,
			math.floor((RC.config.economy.runwayRepairMinutes or 240) * factor + 0.5)))
	end
	return budget, repairs
end

-- Line vehicles a front base has or gets.
local function lineOf(cp)
	local n = T.lineArmor(cp)
	for variant, count in pairs(cp.pendingOrders) do
		n = n + (T.LINE_CLASSES[unitClass(variant)] and count or 0)
	end
	return n
end

local function order(cp, variant, n, minutes)
	local ready = RC.economy.now() + minutes * 60
	cp.ordersReadyAt = next(cp.pendingOrders) and math.min(cp.ordersReadyAt or 0, ready) or ready
	cp.pendingOrders[variant] = (cp.pendingOrders[variant] or 0) + n
end

-- Front bases of `side` with less than `below` of the line vehicles they can field, the neediest first.
local function weakFronts(side, below)
	local out = {}
	for _, cp in ipairs(S.cpList) do
		if cp.owner == side and cp.src.canDeployGroundUnits and T.hasActiveFront(cp) then
			local share = lineOf(cp) / math.max(1, T.frontLineCapacity(cp))
			if share < below then
				local weight = RC.commander and RC.commander.supplyPriority and RC.commander.supplyPriority(cp) or 1
				out[#out + 1] = { cp = cp, share = share, rank = share / weight }
			end
		end
	end
	table.sort(out, function(a, b)
		if a.rank ~= b.rank then return a.rank < b.rank end
		return a.cp.id < b.cp.id
	end)
	return out
end

-- Own bases behind `cp` that a road of own bases joins to it, the nearest first.
local function behind(cp)
	local seen, queue, out = { [cp.id] = true }, { cp }, {}
	local head = 1
	while queue[head] do
		local at = queue[head]
		head = head + 1
		for _, id in ipairs(at.connected) do
			local other = S.cps[id]
			if other and other.owner == cp.owner and not seen[id] then
				seen[id] = true
				queue[#queue + 1] = other
				if other.src.canDeployGroundUnits and not T.hasActiveFront(other) then
					out[#out + 1] = other
				end
			end
		end
	end
	return out
end

-- The bases behind a weak front send it their line vehicles, all but `keep`.
function P.sendReserves(side)
	local c, moved = RC.config.procurement.reserves or {}, 0
	if not c.enabled then
		return 0
	end
	for _, weak in ipairs(weakFronts(side, c.below or 0.6)) do
		local cp = weak.cp
		local want = math.min((c.perCheck or 8) - moved, math.ceil(T.frontLineCapacity(cp) * (c.below or 0.6)) - lineOf(cp))
		for _, from in ipairs(behind(cp)) do
			local out = RC.ground.fielded and RC.ground.fielded(from) or {}
			local spare = T.lineArmor(from) - (c.keep or 4)
			local variants = {}
			for variant in pairs(from.armor) do
				variants[#variants + 1] = variant
			end
			table.sort(variants)
			for _, variant in ipairs(variants) do
				local n = T.LINE_CLASSES[unitClass(variant)] and math.min(want, spare, from.armor[variant] - (out[variant] or 0)) or 0
				if n > 0 then
					from.armor[variant] = from.armor[variant] - n
					order(cp, variant, n, c.minutes or 15)
					want, spare, moved = want - n, spare - n, moved + n
				end
			end
		end
	end
	if moved > 0 then
		D.log(string.format("procurement %s: %d vehicles from the rear bases go to the weak fronts", side, moved))
	end
	return moved
end

-- What the fronts lost beyond the enemy's losses comes again (balance.answer): line vehicles
-- of the types the side needs, for its weak fronts, by road from the base behind them.
function P.answerLosses(side)
	local a, sent = RC.balance.answers(side), 0
	if not a or a.share <= 0 then
		return 0
	end
	for _, weak in ipairs(weakFronts(side, a.below)) do
		local cp = weak.cp
		if RC.ground.convoySource(cp) then -- (cut off: nothing comes)
			local want = math.ceil(T.frontLineCapacity(cp) * a.below) - lineOf(cp)
			while want > 0 and sent < a.perCheck and RC.balance.behind[side] >= 1 / a.share do
				local variant = P.affordableUnit(side, P.mostNeededClass(cp, side), math.huge)
				if not variant then
					break
				end
				order(cp, variant, 1, a.minutes)
				RC.balance.behind[side] = RC.balance.behind[side] - 1 / a.share
				want, sent = want - 1, sent + 1
			end
		end
	end
	if sent > 0 then
		D.log(string.format("procurement %s: %d vehicles from the rear make up for what the fronts lost", side, sent))
	end
	return sent
end

-- procurement.py:98 spend_budget, as a check that runs every procurement.checkSeconds.
-- Returns a summary for the log.
function P.tick(side)
	D.try("answer losses", P.answerLosses, side)
	D.try("reserves", P.sendReserves, side)
	local start = S.budget[side]
	local budget, repairs = P.repairRunways(side, start)
	local supplyTons
	budget, supplyTons = P.buySupply(side, budget) -- a starving front first: vehicles there would stand idle
	local share = P.groundShare(side)
	local armorBudget = budget * share
	local left, ground = P.reinforceFrontLine(side, armorBudget)
	budget = budget - armorBudget + left
	-- Transport stock (owner): a side below logistics.transport.helicopters transport
	-- helicopters or .planes cargo planes (owned and on order) buys those first.
	local t = RC.config.logistics and RC.config.logistics.transport
	if t and RC.logistics.transportCount then
		local helis, planes = RC.logistics.transportCount(side, true)
		local front = nil
		for _, cp in ipairs(T.cpsOf(side)) do
			if not front and T.hasActiveFront(cp) then
				front = cp
			end
		end
		local first = {}
		if helis < t.helicopters then
			first[#first + 1] = { near = front and front.id, task = "TRANSPORT", number = math.min(2, t.helicopters - helis), helicopter = true }
		end
		if planes < t.planes then
			first[#first + 1] = { near = front and front.id, task = "TRANSPORT", number = 1, helicopter = false }
		end
		for i = #first, 1, -1 do
			table.insert(P.requests[side], 1, first[i])
		end
	end
	local aircraft, restocked
	local requests = P.requests[side] -- (purchaseAircraft clears them; the restock reads them too)
	budget, aircraft = P.purchaseAircraft(side, budget)
	budget, restocked = P.restock(side, budget, requests)
	S.budget[side] = budget
	if RC.economy.noteSpent then
		RC.economy.noteSpent(side, start - budget, ground)
	end
	S.touch()
	return { repairs = repairs, groundShare = share, ground = ground, aircraft = aircraft + restocked, restock = restocked,
		supply = supplyTons, budget = budget }
end
P.spendBudget = P.tick -- (older name)
