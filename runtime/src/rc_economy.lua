-- rc_economy: the economy clock (plan.md section 7, made continuous: owner 2026-11-28,
-- "move away from the 6 hour turn ... the campaign should be dynamic at all times").
--
-- Every economy.tickSeconds of campaign time:
--   income        each side earns its income (Retribution's per-turn number, pro rata of
--                 economy.rateHours), x the losing-side boost and the difficulty (rc_balance)
--   production    fuel and ammo from the living sites, the same way (rc_logistics.produce)
--   recovery      base strength and squadron pilots, pro rata
--   deliveries    bought aircraft whose time has come join their squadron (rc_air adds
--                 the MOOSE assets); bought vehicles become ready to leave their rear base
--   repairs       runways and bridges whose repair time is over
-- Every economy.frontCycleMinutes: the front cycle (battle impact, manpower, new formations).
-- Every procurement.checkSeconds: each side's purchases (rc_procurement.tick).
-- Every economy.balanceLogMinutes: one balance line per side in the log.
-- The clock is campaign time (RC.persist.elapsed): it only runs while the mission runs,
-- so server downtime adds nothing. The 6 h are now only the mission restart.
-- Cost: one pass over bases and squadrons per tick (every 5 min).

RC.economy = {}
local E = RC.economy
local D = RC.dcs
local S = RC.state
local T = RC.theater

E.ticks = 0
-- What happened since the last balance line, per side (rc_players shows the session).
E.window = nil
E.session = nil

local SIDES = { "blue", "red" }

local function cfg()
	return RC.config.economy
end

-- Campaign seconds (saved across restarts).
function E.now()
	return RC.persist and RC.persist.elapsed and RC.persist.elapsed() or D.now()
end

-- Retribution's per-turn rates are per this many seconds.
function E.rateSeconds()
	return (cfg().rateHours or 6) * 3600
end

local function newWindow()
	local w = {}
	for _, side in ipairs(SIDES) do
		w[side] = { income = 0, fuel = 0, ammo = 0, bought = 0, boughtGround = 0, arrived = 0, lost = 0, spent = 0 }
	end
	return w
end

-- The saved clock state (S.econ): when the last tick ran, aircraft on the way, pilot
-- fractions, the next front cycle.
local function state()
	S.econ = S.econ or {}
	local st = S.econ
	st.deliveries = st.deliveries or {}
	st.pilotFrac = st.pilotFrac or {}
	return st
end
E.state = state

-- Called by rc_procurement: `n` aircraft for squadron `sq`, due in `seconds`.
function E.orderAircraft(sq, n, seconds, cost)
	local st = state()
	sq.pending = sq.pending + n
	st.deliveries[#st.deliveries + 1] = { sq = sq.id, n = n, at = E.now() + seconds, cost = cost }
	if E.window then
		E.window[sq.side].bought = E.window[sq.side].bought + n
		E.session[sq.side].bought = E.session[sq.side].bought + n
	end
	S.touch()
end

-- Bought supplies (rc_procurement.buySupply): `fuel`/`ammo` tonnes for front base `for`,
-- delivered to base `to` in `seconds`.
function E.orderSupply(to, forCp, fuel, ammo, seconds)
	local st = state()
	st.supply = st.supply or {}
	st.supply[#st.supply + 1] = { to = to.id, forCp = forCp.id, fuel = fuel, ammo = ammo, at = E.now() + seconds, side = to.owner }
	S.touch()
end

-- Tonnes of bought supplies on the way for front base `cp`.
function E.supplyDue(cp)
	local n = 0
	for _, s in ipairs(state().supply or {}) do
		if s.forCp == cp.id then
			n = n + s.fuel + s.ammo
		end
	end
	return n
end

local function deliverSupply(now)
	local st = state()
	local keep = {}
	for _, s in ipairs(st.supply or {}) do
		local to = S.cps[s.to]
		if s.at > now then
			keep[#keep + 1] = s
		elseif to and to.owner == s.side then
			RC.logistics.deliver(to, s.fuel, s.ammo, true)
			D.detail(string.format("economy: %.0f t of bought supplies reached %s", s.fuel + s.ammo, to.name))
		end -- (a base lost meanwhile: the load is lost with it)
	end
	st.supply = keep
end

-- Aircraft due for `side`: count and the soonest arrival (campaign seconds), for F10.
function E.aircraftDue(side)
	local n, soonest = 0, nil
	for _, d in ipairs(state().deliveries) do
		local sq = S.squadrons[d.sq]
		if sq and sq.side == side then
			n = n + d.n
			soonest = (not soonest or d.at < soonest) and d.at or soonest
		end
	end
	return n, soonest
end

-- A bought plane lands at a base with fuel and a runway; a helicopter needs only fuel.
local function canReceive(sq)
	local cp = S.cps[sq.cp]
	if not cp or cp.owner ~= sq.side then
		return false
	end
	local heli = (S.data.unitTypes.aircraft[sq.aircraft] or {}).helicopter
	if cp.runwayDamaged and not heli and cp.type == "airbase" then
		return false
	end
	if RC.logistics.enabled() and cp.type ~= "carrier" and cp.type ~= "lha" and cp.type ~= "offmap" then
		return RC.logistics.stockOf(cp).fuel > 0
	end
	return true
end

local function deliverAircraft(now)
	local st = state()
	local keep, arrived = {}, 0
	local retry = ((RC.config.procurement.restock or {}).retryMinutes or 10) * 60
	for _, d in ipairs(st.deliveries) do
		local sq = S.squadrons[d.sq]
		if not sq then
			-- (a squadron that no longer exists: dropped)
		elseif d.at > now then
			keep[#keep + 1] = d
		elseif not canReceive(sq) then
			d.at = now + retry -- no fuel or no runway at its base: waits
			keep[#keep + 1] = d
		else
			local room = math.max(0, sq.maxSize - sq.owned)
			local n = math.min(d.n, room)
			sq.pending = math.max(0, sq.pending - d.n)
			if d.n > n and d.cost then
				S.budget[sq.side] = S.budget[sq.side] + (d.n - n) * d.cost / d.n -- no room: refunded
			end
			if n > 0 then
				local wasEmpty = sq.owned == 0
				sq.owned = sq.owned + n
				arrived = arrived + n
				if E.window then
					E.window[sq.side].arrived = E.window[sq.side].arrived + n
					E.session[sq.side].arrived = E.session[sq.side].arrived + n
				end
				if RC.air then
					if wasEmpty and RC.air.join then
						D.try("air join " .. sq.name, RC.air.join, sq)
					elseif RC.air.reinforce then
						D.try("air reinforce " .. sq.name, RC.air.reinforce, sq, n)
					end
				end
				D.log(string.format("economy: %d %s joined %s at %s (%d now)", n, sq.aircraft, sq.name,
					S.cps[sq.cp] and S.cps[sq.cp].name or "?", sq.owned))
			end
		end
	end
	st.deliveries = keep
	return arrived
end

-- Pilots back per rateHours (squadron.py:262 replenish_lost_pilots), pro rata.
local function pilots(share)
	local settings = S.meta.settings
	if not (settings.enable_squadron_pilot_limits) then
		return
	end
	local st = state()
	for _, sq in ipairs(S.squadronList) do
		if sq.pilotLimit and sq.pilots < sq.pilotLimit then
			local frac = (st.pilotFrac[sq.id] or 0) + (settings.squadron_replenishment_rate or 4) * share
			local add = math.min(math.floor(frac), sq.pilotLimit - sq.pilots)
			sq.pilots = sq.pilots + add
			st.pilotFrac[sq.id] = frac - math.floor(frac)
		end
	end
end

-- Bought vehicles are ready to leave after groundDeliveryMinutes (rc_ground's convoys
-- carry them from there); a base no convoy can reach gets them on the spot then.
function E.ordersReady(cp)
	return not cp.ordersReadyAt or E.now() >= cp.ordersReadyAt
end

local function bases(share, now)
	local delivered, repaired = 0, 0
	for _, cp in ipairs(S.cpList) do
		local byConvoy = RC.ground.started and RC.config.ground.convoys
			and cp.owner ~= "neutral" and RC.ground.convoySource(cp) ~= nil
		if next(cp.pendingOrders) and E.ordersReady(cp) and not byConvoy then
			for variant, n in pairs(cp.pendingOrders) do
				cp.armor[variant] = (cp.armor[variant] or 0) + n
				delivered = delivered + n
			end
			cp.pendingOrders = {}
		end
		if not next(cp.pendingOrders) then
			cp.ordersReadyAt = nil
		end
		-- (an older save's repair, in turns: from now)
		if cp.runwayRepairTurns and not cp.runwayRepairAt then
			cp.runwayRepairAt = now + (cfg().runwayRepairMinutes or 240) * 60
			cp.runwayRepairTurns = nil
		end
		if cp.runwayRepairAt and now >= cp.runwayRepairAt then
			cp.runwayRepairAt = nil
			cp.runwayDamaged = false
			repaired = repaired + 1
			D.log("economy: the runway at " .. cp.name .. " is repaired")
		end
		-- base.py:42 affect_strength, clamped; both sides (plan section 7), pro rata
		if cp.owner ~= "neutral" and cp.strength then
			local rules = S.data.rules
			local onFront = RC.theater.hasActiveFront(cp)
			local recovery = onFront and cfg().frontRecovery or rules.baseStrengthRecovery
			cp.strength = math.max(rules.baseMinStrength, math.min(rules.baseMaxStrength, cp.strength + recovery * share))
			-- Without the logistics module, supply is a simple per-rate number.
			if not RC.logistics.enabled() then
				if onFront and RC.ground.started and RC.config.ground.convoys and RC.ground.convoySource(cp) then
					cp.supply = math.max(0, (cp.supply or 1) - RC.config.ground.supplyPerTurn * share)
				else
					cp.supply = 1
				end
			end
		end
	end
	return delivered, repaired
end

-- Losing-side boost (idea from Pretense's loss compensation): a side whose share of
-- the land bases has fallen below its share at the campaign start gets (start share
-- - share now) x lossCompensation more income, at most lossCompensationMax. Measured
-- from the start, not from 50 %, so a campaign that gives one side fewer bases by
-- design is not changed at the start. Carriers, LHAs and off-map bases do not count.
function E.incomeBoost(side)
	local c = cfg()
	local k = c.lossCompensation or 0
	if k <= 0 then
		return 0
	end
	local own, total, ownStart, totalStart = 0, 0, 0, 0
	for _, cp in ipairs(S.cpList) do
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
	return math.max(0, math.min(c.lossCompensationMax or 0.15, (ownStart / totalStart - own / total) * k))
end

-- Income per rateHours now (what the F10 page and the balance line show).
function E.incomeRate(side)
	local factor = RC.balance and RC.balance.incomeFactor(side) or 1
	return T.income(side) * (1 + E.incomeBoost(side)) * factor
end

local function balanceLine(side)
	local w = E.window[side]
	local owned, pending = 0, 0
	for _, sq in ipairs(S.squadronList) do
		if sq.side == side then
			owned, pending = owned + sq.owned, pending + sq.pending
		end
	end
	local lost = S.losses[side] and S.losses[side].aircraft or 0
	local bal = RC.balance and RC.balance.describe(side)
	return string.format("balance %s: income %.0f per %d h (earned %.0f, spent %.0f), budget %.0f; aircraft %d + %d due, "
		.. "%d bought, %d arrived, %d lost in all; %d vehicles bought; %s%s", side, E.incomeRate(side), cfg().rateHours or 6,
		w.income, w.spent, S.budget[side], owned, pending, w.bought, w.arrived, lost, w.boughtGround,
		RC.logistics.balanceLine and RC.logistics.balanceLine(side, w) or "", bal and ("; " .. bal) or "")
end

-- Called by rc_procurement when it spends (balance line, F10).
function E.noteSpent(side, amount, groundUnits)
	if E.window then
		E.window[side].spent = E.window[side].spent + amount
		E.window[side].boughtGround = E.window[side].boughtGround + (groundUnits or 0)
		E.session[side].spent = E.session[side].spent + amount
	end
end

-- One tick of the clock. `now`: campaign seconds (tests may pass it).
function E.tick(now)
	now = now or E.now()
	if not E.window then
		E.window, E.session = newWindow(), newWindow()
	end
	local st = state()
	st.at = st.at or now
	local dt = math.max(0, math.min(now - st.at, cfg().maxTickSeconds or 1800))
	st.at = now
	E.ticks = E.ticks + 1
	S.turn = math.floor(now / E.rateSeconds()) -- (kept for older readers and saves; nothing runs on it)
	if dt > 0 then
		local share = dt / E.rateSeconds()
		for _, side in ipairs(SIDES) do
			local income = E.incomeRate(side) * share
			S.budget[side] = S.budget[side] + income
			E.window[side].income = E.window[side].income + income
			E.session[side].income = E.session[side].income + income
		end
		local made = RC.logistics.produce and RC.logistics.produce(share)
		if made then
			for _, side in ipairs(SIDES) do
				E.window[side].fuel = E.window[side].fuel + made[side].fuel
				E.window[side].ammo = E.window[side].ammo + made[side].ammo
			end
		end
		pilots(share)
		bases(share, now)
	end
	deliverAircraft(now)
	deliverSupply(now)
	if RC.logistics.repairTick then
		RC.logistics.repairTick(now)
	end
	-- The front cycle: battle impact and new formations (Retribution per turn).
	local cycle = (cfg().frontCycleMinutes or 30) * 60
	st.frontAt = st.frontAt or now
	if RC.ground.started and now - st.frontAt >= cycle then
		local scale = math.min(now - st.frontAt, 4 * cycle) / E.rateSeconds()
		st.frontAt = now
		D.try("front cycle", RC.ground.frontCycle, scale)
	end
	-- Purchases.
	local pcfg = RC.config.procurement
	st.buyAt = st.buyAt or (now - pcfg.checkSeconds) -- the first check soon after the start
	if now - st.buyAt >= pcfg.checkSeconds then
		st.buyAt = now
		for _, side in ipairs(SIDES) do
			local ok, r = D.try("procurement " .. side, RC.procurement.tick, side)
			if ok and r and (r.ground > 0 or r.aircraft > 0 or r.repairs > 0) then
				D.log(string.format("procurement %s: %d runway repairs, %d ground units (ground share %.2f), %d aircraft "
					.. "(%d replacements), budget left %.1f", side, r.repairs, r.ground, r.groundShare, r.aircraft,
					r.restock or 0, r.budget))
			end
		end
	end
	-- The balance line.
	local every = (cfg().balanceLogMinutes or 60) * 60
	st.logAt = st.logAt or now
	if now - st.logAt >= every then
		st.logAt = now
		for _, side in ipairs(SIDES) do
			D.log(balanceLine(side))
		end
		E.window = newWindow()
	end
	S.touch()
end

-- This session's totals for `side` (F10 status page): income earned, aircraft bought
-- and arrived, and the income now against the income at the mission start.
function E.sessionSummary(side)
	return E.session and E.session[side] or nil, E.startIncome and E.startIncome[side] or nil
end

function E.start()
	if not cfg().enabled then
		D.log("economy: switched off in the config")
		return
	end
	E.window, E.session = newWindow(), newWindow()
	E.startIncome = { blue = E.incomeRate("blue"), red = E.incomeRate("red") }
	local st = state()
	st.at = st.at or E.now()
	-- Aircraft on order with no delivery time (Retribution's pending deliveries in the
	-- data file, or an older save, delivered "next turn"): due after the restock delay.
	local onWay = {}
	for _, d in ipairs(st.deliveries) do
		onWay[d.sq] = (onWay[d.sq] or 0) + d.n
	end
	for _, sq in ipairs(S.squadronList) do
		local missing = sq.pending - (onWay[sq.id] or 0)
		if missing > 0 then
			st.deliveries[#st.deliveries + 1] = { sq = sq.id, n = missing, at = E.now() + RC.procurement.deliverySeconds(sq.side),
				cost = missing * T.price(sq.aircraft) }
		end
	end
	D.log(string.format("economy: continuous, a tick every %d s; income per %d h: blue %.1f / red %.1f; budget blue %.1f / red %.1f; %d aircraft on the way",
		cfg().tickSeconds, cfg().rateHours or 6, E.startIncome.blue, E.startIncome.red, S.budget.blue, S.budget.red,
		#st.deliveries))
	D.every("economy", cfg().tickSeconds, function()
		E.tick()
	end)
end
