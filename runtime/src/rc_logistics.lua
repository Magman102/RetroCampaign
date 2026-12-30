-- rc_logistics: the supply system (plan.md section 10, pillar 2).
--
-- Commodities: FUEL and AMMO, in abstract tonnes, held per base (cp.stock).
--   production   as it goes (every economy tick) at the owning base: factories make ammo, fuel sites
--                (fuel depots, oil, derricks) make fuel
--   network      the campaign's road routes between bases; a destroyed bridge on a
--                route cuts it until it is repaired
--   tiers        (owner, after the Syria North run) front bases (tier 0, on an active
--                front), hubs one step back (tier 1, next to an own front base) and
--                the rear (tier 2)
--   flow         the rear is simulated: hubs and rear bases are filled from rear bases
--                with a surplus by road, with nothing on the map (L.rearFlow). Only the
--                short leg is driven: a front base gets a convoy from a hub (or a front
--                base) next to it (rc_ground; what the trucks lose on the way is lost).
--                Cargo planes and helicopters fly loads to front and hub fields, FARPs
--                and FOBs.
--   use          front-line forces eat fuel and ammo as they go, artillery spends
--                ammo per fire mission, sorties need fuel and (attacks) ammo
--   effects      no fuel: no sorties from that base. No ammo: no attack sorties, no
--                artillery, ammo depots stop counting toward front capacity, and the
--                base fields less (which pushes its stance to DEFENSIVE or RETREAT)
--   DCS          at airfields the jet-fuel number IS the DCS warehouse: what aircraft
--                take there is read back, what logistics delivers is written in
--
-- Not yet: weapon-by-weapon stocks (munitions stay unlimited in the .miz), rail and
-- sea transport, airlift, virtual (unspawned) convoys.
-- Cost: one pass over bases per economy tick; a warehouse sync every logistics.syncSeconds
-- (one read and one write per airfield).

RC.logistics = {}
local L = RC.logistics
local D = RC.dcs
local S = RC.state
local T = RC.theater

L.cut = {} -- route id -> { at = campaign seconds when it was cut, pos = where, type = scenery type }
L.lastSet = {} -- cp id -> jet fuel (kg) last written to the DCS warehouse
L.stats = { produced = 0, delivered = 0, lost = 0, bridges = 0 }
-- What is used, per side (balance checks): { front, sorties, other }, in tonnes.
L.used = { blue = { front = 0, sorties = 0, other = 0, fuel = 0, ammo = 0 },
	red = { front = 0, sorties = 0, other = 0, fuel = 0, ammo = 0 } }
local function noteUse(side, kind, fuel, ammo)
	local u = L.used[side]
	if u then
		u[kind] = u[kind] + fuel + ammo
		u.fuel, u.ammo = u.fuel + fuel, u.ammo + ammo
	end
end

local function cfg()
	return RC.config.logistics
end

function L.enabled()
	return cfg().enabled
end

---------------------------------------------------------------------------
-- Stocks
---------------------------------------------------------------------------

local function aircraftAt(cp)
	local n = 0
	for _, sq in ipairs(S.squadronList) do
		if sq.cp == cp.id then
			n = n + sq.owned
		end
	end
	return n
end

-- What a base wants to hold: fuel, ammo (tonnes).
function L.target(cp)
	local c = cfg()
	local aircraft = aircraftAt(cp)
	local armor = T.armorTotal(cp)
	return c.fuelBase + c.fuelPerAircraft * aircraft + c.fuelPerVehicle * armor,
		c.ammoBase + c.ammoPerAircraft * aircraft + c.ammoPerVehicle * armor
end

function L.stockOf(cp)
	if not cp.stock then
		local fuel, ammo = L.target(cp)
		cp.stock = { fuel = fuel, ammo = ammo } -- turn zero: every base starts full
	end
	return cp.stock
end

-- 0..1: the scarcer of the two commodities against its target.
function L.level(cp)
	local stock = L.stockOf(cp)
	local fuel, ammo = L.target(cp)
	return math.max(0, math.min(1, stock.fuel / fuel, stock.ammo / ammo))
end

-- Takes fuel and ammo if both are there. Returns true if taken.
function L.consume(cp, fuel, ammo)
	local stock = L.stockOf(cp)
	if stock.fuel < fuel or stock.ammo < ammo then
		return false
	end
	noteUse(cp.owner, "other", fuel, ammo)
	stock.fuel, stock.ammo = stock.fuel - fuel, stock.ammo - ammo
	S.touch()
	return true
end

-- `uncapped`: bought supplies for a front (rc_economy) are kept whole at the base that
-- forwards them, above its own storage limit.
-- A capped delivery fills up to the storage limit and never lowers the stock: a base
-- that holds more (an uncapped delivery, a garrison) keeps it (Dec 1 review: any
-- ordinary delivery used to cut such a stock back to the limit).
local function filled(have, add, limit, uncapped)
	if uncapped then
		return have + add
	end
	return math.min(have + add, math.max(limit, have))
end
L.filled = filled -- (tests)

function L.deliver(cp, fuel, ammo, uncapped)
	local stock = L.stockOf(cp)
	local fuelTarget, ammoTarget = L.target(cp)
	local cap = cfg().storageFactor
	stock.fuel = filled(stock.fuel, fuel, fuelTarget * cap, uncapped)
	stock.ammo = filled(stock.ammo, ammo, ammoTarget * cap, uncapped)
	L.stats.delivered = L.stats.delivered + fuel + ammo
	S.touch()
end

---------------------------------------------------------------------------
-- Sorties (called by the commander and the air executor)
---------------------------------------------------------------------------

local ATTACK = {
	STRIKE = true, BAI = true, CAS = true, DEAD = true, SEAD = true, SEAD_ESCORT = true, SEAD_SWEEP = true,
	ANTISHIP = true, OCA_RUNWAY = true, OCA_AIRCRAFT = true, ARMED_RECON = true,
}

local AIR_TO_AIR = { BARCAP = true, TARCAP = true, SWEEP = true, ESCORT = true, INTERCEPTION = true }

local function sortieNeeds(sq, n, task)
	local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
	local fuel = n * (info.fuelMax or 4000) / 1000
	local ammo = 0
	if ATTACK[task] then
		ammo = n * cfg().ammoPerAttackSortie
	elseif AIR_TO_AIR[task] then
		ammo = n * (cfg().ammoPerAirSortie or 0)
	end
	return fuel, ammo
end

-- Can `n` aircraft of this squadron fly `task` from their base, by its stocks?
function L.canFly(sq, n, task)
	if not L.enabled() then
		return true
	end
	local cp = S.cps[sq.cp]
	if not cp or cp.type == "offmap" then
		return true
	end
	local fuel, ammo = sortieNeeds(sq, n, task)
	local stock = L.stockOf(cp)
	return stock.fuel >= fuel and stock.ammo >= ammo
end

-- A flight launches. At airfields DCS itself takes the fuel from the warehouse (it is
-- read back at the next sync); elsewhere it comes off the stock here.
function L.sortie(sq, n, task)
	if not L.enabled() then
		return
	end
	local cp = S.cps[sq.cp]
	if not cp or cp.type == "offmap" then
		return
	end
	local fuel, ammo = sortieNeeds(sq, n, task)
	local stock = L.stockOf(cp)
	if not (cp.airbaseName and L.lastSet[cp.id]) then
		stock.fuel = math.max(0, stock.fuel - fuel)
	end
	stock.ammo = math.max(0, stock.ammo - ammo)
	noteUse(cp.owner, "sorties", fuel, ammo)
	S.touch()
end

---------------------------------------------------------------------------
-- Network: roads between bases, bridges
---------------------------------------------------------------------------

-- An own base at the other end of one of `cp`'s shipping lanes, or nil.
function L.seaLink(cp)
	for id in pairs(cp.src.shippingLanes or {}) do
		local other = S.cps[id]
		if other and other ~= cp and other.owner == cp.owner then
			return other
		end
	end
	return nil
end

function L.edgeOpen(a, b)
	local routeId = a.routes[b.id]
	return routeId ~= nil and L.cut[routeId] == nil
end

-- Cheapest chain of own bases from `from` to `to` over open roads (rc_graph:
-- Dijkstra on route length; it was the fewest hops), or nil.
function L.path(from, to, maxCost)
	return (RC.graph.path(from, to, maxCost))
end

-- The road a convoy from `from` to its neighbour `to` drives: the direct road if open,
-- else the cheapest other road through own bases up to logistics.detourFactor times
-- the straight line (rc_graph). Returns the chain of bases and its length, or nil.
function L.convoyPath(from, to)
	local limit = T.distance(from.pos, to.pos) * (cfg().detourFactor or 2.5)
	local path, cost = RC.graph.path(from, to, limit)
	if not path then
		return nil
	end
	return path, cost
end

-- The nearest base (by hops) that can spare something for `cp`, and the way there.
-- Supply tier of a base: 0 on an active front, 1 next to an own front base by an open
-- road (a hub), 2 the rear; "sea" for carriers, LHAs and off-map bases.
-- Has `side` any hub or rear base (a base not on a front)? Battle for Syria North's
-- blue has none: then supply flights may load at a front base too.
function L.hasRear(side)
	for _, cp in ipairs(T.cpsOf(side)) do
		local tier = L.tierOf(cp)
		if tier == 1 or tier == 2 then
			return true
		end
	end
	return false
end

function L.tierOf(cp)
	if cp.type == "offmap" or cp.type == "carrier" or cp.type == "lha" then
		return "sea"
	end
	if T.hasActiveFront(cp) then
		return 0
	elseif cp.mapField then
		return 1 -- (no roads: supply flights only)
	end
	for _, id in ipairs(cp.connected or {}) do
		local other = S.cps[id]
		if other and other.owner == cp.owner and T.hasActiveFront(other) and L.edgeOpen(cp, other) then
			return 1
		end
	end
	return 2
end

-- The base a convoy to `cp` comes from, and the road: only a base next to it
-- (owner: convoys run the short routes; the rear is simulated, L.rearFlow). A hub
-- with a surplus first; else a front base that is clearly better off shares.
function L.supplierFor(cp)
	local c = cfg()
	local best, bestPath, bestLength = nil, nil, nil
	for pass = 1, 2 do
		for _, id in ipairs(cp.connected or {}) do
			local other = S.cps[id]
			local road = (other and other ~= cp and other.owner == cp.owner and other.type ~= "offmap"
				and other.type ~= "carrier" and other.type ~= "lha") and { L.convoyPath(other, cp) } or {}
			if road[1] then
				local stock = L.stockOf(other)
				local fuel, ammo = L.target(other)
				local spare = math.max(0, stock.fuel - fuel * c.reserve) + math.max(0, stock.ammo - ammo * c.reserve)
				local front = T.hasActiveFront(other)
				local allowed
				if pass == 1 then
					allowed = spare > c.truckLoad and not front
				else
					allowed = front and spare > c.truckLoad * 2 and L.level(other) >= L.level(cp) + c.frontShareLead
				end
				if allowed then
					local length = road[2]
					if not best or length < bestLength then
						best, bestPath, bestLength = other, road[1], length
					end
				end
			end
		end
		if best then
			break
		end
	end
	return best, bestPath
end

-- What a base is short of: fuel, ammo (tonnes, never negative). `fill` is the share
-- of its target to fill to (default 1; up to storageFactor for a routine top-up).
function L.deficit(cp, fill)
	local stock = L.stockOf(cp)
	local fuel, ammo = L.target(cp)
	fill = fill or 1
	return math.max(0, fuel * fill - stock.fuel), math.max(0, ammo * fill - stock.ammo)
end

-- Tonnes a base can give away and keep `reserve` of its own target.
function L.spare(cp)
	local c = cfg()
	local stock = L.stockOf(cp)
	local fuel, ammo = L.target(cp)
	return math.max(0, stock.fuel - fuel * c.reserve), math.max(0, stock.ammo - ammo * c.reserve)
end

-- Takes up to `tons` that `cp` can spare, ammo first. Returns fuel, ammo taken.
function L.take(cp, tons)
	local spareFuel, spareAmmo = L.spare(cp)
	local ammo = math.min(spareAmmo, tons * 0.5)
	local fuel = math.min(spareFuel, tons - ammo)
	local stock = L.stockOf(cp)
	stock.fuel, stock.ammo = stock.fuel - fuel, stock.ammo - ammo
	S.touch()
	return fuel, ammo
end

-- The front uses fuel and ammo as it goes (every ground live tick, `dt` seconds),
-- so its supply falls during a session and the convoys and supply flights that
-- refill it are seen (owner, after the Golan Heights run: none was).
function L.frontTick(dt)
	if not L.enabled() then
		return
	end
	local c = cfg()
	if c.rearFlow and RC.dcs.now() >= L.nextRearFlow then
		L.nextRearFlow = RC.dcs.now() + c.rearFlow.seconds
		RC.dcs.try("rear flow", L.rearFlow)
	end
	local share = dt / RC.economy.rateSeconds()
	for _, cp in ipairs(S.cpList) do
		if (cp.owner == "blue" or cp.owner == "red") and T.hasActiveFront(cp) then
			local deployed = math.min(T.frontLineCapacity(cp), T.armorTotal(cp))
			local stock = L.stockOf(cp)
			local fuelUse = math.min(stock.fuel, deployed * c.frontFuelPerVehicle * share)
			local ammoUse = math.min(stock.ammo, deployed * c.frontAmmoPerVehicle * share)
			stock.fuel, stock.ammo = stock.fuel - fuelUse, stock.ammo - ammoUse
			noteUse(cp.owner, "front", fuelUse, ammoUse)
		end
	end
	S.touch()
end

-- Loads a convoy of `trucks` at `supplier` for `cp`. Returns fuel, ammo taken.
function L.load(supplier, cp, trucks, fill)
	local c = cfg()
	local room = trucks * c.truckLoad
	local needFuel, needAmmo = L.deficit(cp, fill)
	local stock = L.stockOf(supplier)
	local fuelTarget, ammoTarget = L.target(supplier)
	local spareFuel = math.max(0, stock.fuel - fuelTarget * c.reserve)
	local spareAmmo = math.max(0, stock.ammo - ammoTarget * c.reserve)
	-- Ammo first: a front without ammo is lost faster than one without fuel.
	local ammo = math.min(needAmmo, spareAmmo, room)
	local fuel = math.min(needFuel, spareFuel, room - ammo)
	stock.fuel, stock.ammo = stock.fuel - fuel, stock.ammo - ammo
	S.touch()
	return fuel, ammo
end

local function nearSegment(p, a, b, within)
	local abx, aby = b.x - a.x, b.y - a.y
	local len2 = abx * abx + aby * aby
	local t = 0
	if len2 > 0 then
		t = math.max(0, math.min(1, ((p.x - a.x) * abx + (p.y - a.y) * aby) / len2))
	end
	local dx, dy = a.x + abx * t - p.x, a.y + aby * t - p.y
	return dx * dx + dy * dy <= within * within
end

local function isBridge(typeName)
	local lowered = string.lower(tostring(typeName))
	if string.find(lowered, "telebridge", 1, true) then
		return false -- an airport's jet bridge (Persian Gulf AIRFIELD_TELEBRIDGE_*)
	end
	return string.find(lowered, "bridge", 1, true) ~= nil or string.find(lowered, "most", 1, true) ~= nil
end
L.isBridge = isBridge

-- A repaired road brings its bridge back as a target: every dead campaign target that is a
-- bridge (its zone is named for the map object's type: the campaign maker's "most(road)big",
-- "bridge_primary50") within bridgeDistance of where the cut was. It counts as alive from
-- now, so the next mission load leaves the bridge standing (no ruin trigger) and its
-- MapObjectIsDead trigger can fire again. (DCS cannot rebuild a map object before then.)
function L.reviveBridges(pos)
	if not (pos and S.sceneryTargets) then
		return 0
	end
	local within = cfg().bridgeDistance or 250
	local n = 0
	for _, entry in ipairs(S.sceneryTargets) do
		local unit = entry.unit
		local zone = unit.src and unit.src.zone
		local p = zone and zone.pos
		if not unit.alive and p and isBridge(zone.name or "") then
			local dx, dy = p.x - pos.x, p.y - pos.y
			if dx * dx + dy * dy <= within * within then
				unit.alive = true
				n = n + 1
				if RC.draw and RC.draw.siteChanged then
					RC.draw.siteChanged(entry.objective)
				end
			end
		end
	end
	if n > 0 then
		S.aliveChanged()
		S.dirty = true
		D.log("logistics: " .. n .. " bridge target(s) rebuilt with the road")
	end
	return n
end

-- A map object died (rc_events). A bridge on a supply road cuts that road - every
-- road over it: routes out of one base often share their first stretch (the campaign
-- maker's roads from Senaki-Kolkhi run together for 3 km), and only the first route
-- found was cut, so the others still drove over the fallen bridge.
function L.onSceneryDead(typeName, point)
	if not L.enabled() or not isBridge(typeName) then
		return false
	end
	local p = { x = point.x, y = point.z or point.y }
	local ids = {}
	for routeId, route in pairs(S.data.network.routes) do
		if route.kind == "road" and not L.cut[routeId] then
			for i = 1, #route.points - 1 do
				if nearSegment(p, route.points[i], route.points[i + 1], cfg().bridgeDistance) then
					ids[#ids + 1] = routeId
					break
				end
			end
		end
	end
	if #ids == 0 then
		return false
	end
	table.sort(ids) -- (the log in a fixed order)
	L.cut = S.cutRoutes
	L.stats.bridges = L.stats.bridges + 1
	for _, routeId in ipairs(ids) do
		local route = S.data.network.routes[routeId]
		L.cut[routeId] = { at = RC.economy.now(), pos = p, type = tostring(typeName) }
		local a, b = S.cps[route.from], S.cps[route.to]
		D.log(string.format("logistics: bridge down, the road %s - %s is cut", a and a.name or "?", b and b.name or "?"))
	end
	RC.commander.requestPlan()
	S.touch()
	return true
end

-- "cut", "used" (a convoy is on it) or "idle", for the map drawing.
function L.routeStatus(routeId)
	if L.cut[routeId] then
		return "cut"
	end
	local route = S.data.network.routes[routeId]
	for _, record in pairs(RC.ground.groups) do
		if record.kind == "convoy" and record.routeIds and record.routeIds[routeId] then
			return "used:" .. record.side
		end
	end
	return route and "idle" or "idle"
end

---------------------------------------------------------------------------
-- The simulated rear (owner, after the Syria North run)
---------------------------------------------------------------------------

L.nextRearFlow = 0

-- Every rearFlow.seconds (from the front tick): each hub below rearFlow.hubFill of
-- its target, and each rear base below resupplyBelow, gets supplies from rear bases
-- with a surplus that reach it by an open road, nearest first, at most rearFlow.tons
-- per base and tick. Ammo first. No units: the rear is not on the map.
function L.rearFlow()
	local c = cfg()
	local rf = c.rearFlow
	if not (L.enabled() and rf and rf.enabled) then
		return 0
	end
	local moved = 0
	for _, side in ipairs({ "blue", "red" }) do
		local sources, needy = {}, {}
		for _, cp in ipairs(T.cpsOf(side)) do
			local tier = L.tierOf(cp)
			if tier == 2 then
				sources[#sources + 1] = cp
			end
			if tier == 1 or tier == 2 then
				local fill = (tier == 1) and rf.hubFill or 1
				local below = (tier == 1) and rf.hubFill or c.resupplyBelow
				if L.level(cp) < below then
					local needFuel, needAmmo = L.deficit(cp, fill)
					if needFuel + needAmmo > 1 then
						needy[#needy + 1] = { cp = cp, tier = tier, fuel = needFuel, ammo = needAmmo, level = L.level(cp) }
					end
				end
			end
		end
		table.sort(needy, function(a, b)
			if a.tier ~= b.tier then
				return a.tier < b.tier
			end
			if a.level ~= b.level then
				return a.level < b.level
			end
			return tostring(a.cp.id) < tostring(b.cp.id)
		end)
		for _, need in ipairs(needy) do
			local cp = need.cp
			local near = {}
			for _, source in ipairs(sources) do
				if source ~= cp then
					near[#near + 1] = { cp = source, d = T.distance(source.pos, cp.pos) }
				end
			end
			table.sort(near, function(a, b) return a.d < b.d end)
			local room = rf.tons
			for _, n in ipairs(near) do
				if room <= 0 or need.fuel + need.ammo <= 1 then
					break
				end
				if L.path(n.cp, cp) then
					local spareFuel, spareAmmo = L.spare(n.cp)
					local ammo = math.min(need.ammo, spareAmmo, room)
					local fuel = math.min(need.fuel, spareFuel, room - ammo)
					if fuel + ammo > 0 then
						local stock = L.stockOf(n.cp)
						stock.fuel, stock.ammo = stock.fuel - fuel, stock.ammo - ammo
						L.deliver(cp, fuel, ammo)
						L.arrived(cp) -- (a base just taken in the rear is secured this way)
						need.fuel, need.ammo = need.fuel - fuel, need.ammo - ammo
						room = room - fuel - ammo
						moved = moved + fuel + ammo
					end
				end
			end
		end
	end
	L.stats.rearMoved = (L.stats.rearMoved or 0) + moved
	if moved > 0 then
		D.debug(string.format("logistics: %.0f t moved in the rear (simulated)", moved))
	end
	return moved
end

-- Transport aircraft a side has: helicopters and planes of squadrons that fly
-- TRANSPORT (helicopters also AIR_ASSAULT), owned (+ pending when `withPending`).
local function hasTaskOf(sq, task)
	if sq.primaryTask == task then
		return true
	end
	for _, t in ipairs(sq.autoTasks or {}) do
		if t == task then
			return true
		end
	end
	return false
end

function L.isTransport(sq)
	local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
	if info.helicopter then
		return hasTaskOf(sq, "TRANSPORT") or hasTaskOf(sq, "AIR_ASSAULT"), true
	end
	return hasTaskOf(sq, "TRANSPORT"), false
end

function L.transportCount(side, withPending)
	local helis, planes = 0, 0
	for _, sq in ipairs(S.squadronList) do
		local base = S.cps[sq.cp]
		local transport, heli = L.isTransport(sq)
		if sq.side == side and transport and base and base.owner == side then
			local n = sq.owned + (withPending and sq.pending or 0)
			if heli then
				helis = helis + n
			else
				planes = planes + n
			end
		end
	end
	return helis, planes
end

-- Turn zero (rc_main, a new campaign only): Retribution fills a squadron only up to
-- its base's free parking, so transport squadrons often start empty (Syria North:
-- every blue transport helicopter squadron at Incirlik). Each side's transport
-- squadrons get aircraft up to transport.helicopters / transport.planes, free.
function L.stockTransport()
	local t = cfg().transport
	if not (L.enabled() and t and t.startFill) then
		return 0
	end
	local added = 0
	for _, side in ipairs({ "blue", "red" }) do
		local helis, planes = L.transportCount(side, false)
		for _, sq in ipairs(S.squadronList) do
			local base = S.cps[sq.cp]
			local transport, heli = L.isTransport(sq)
			if sq.side == side and transport and base and base.owner == side then
				local want = heli and (t.helicopters - helis) or (t.planes - planes)
				local n = math.max(0, math.min(want, sq.maxSize - sq.owned))
				if n > 0 then
					sq.owned = sq.owned + n
					if sq.pilotLimit then
						sq.pilots = math.max(sq.pilots or 0, sq.owned)
					end
					added = added + n
					if heli then
						helis = helis + n
					else
						planes = planes + n
					end
					D.log(string.format("logistics: %s %s gets %d %s at turn zero (transport stock)", side, sq.name, n, sq.aircraft))
				end
			end
		end
	end
	if added > 0 then
		S.touch()
	end
	return added
end

---------------------------------------------------------------------------
-- The turn: production, use at the front, bridge repair
---------------------------------------------------------------------------

local PRODUCES = { factory = "ammo", fuel = "fuel", oil = "fuel", derrick = "fuel" }

-- Sides that had no producer of a resource in the campaign as built (Battle for Syria
-- North's blue has no ammunition factory at all): only they get the airfield ration.
-- Worked out from the data file, so destroying a side's last factory never earns it
-- the ration (balance review F2: Falcon's red made 75 % more ammo once its factories
-- were all dead).
local noProducerAtStart = nil
local function lacksProducerByDesign(side, what)
	if not noProducerAtStart then
		noProducerAtStart = { blue = { fuel = true, ammo = true }, red = { fuel = true, ammo = true } }
		for _, objective in ipairs(S.objectiveList) do
			local kind = PRODUCES[objective.category]
			local owner = objective.src and objective.src.owner
			if kind and noProducerAtStart[owner] then
				noProducerAtStart[owner][kind] = false
			end
		end
	end
	return noProducerAtStart[side] and noProducerAtStart[side][what] or false
end
L.lacksProducerByDesign = lacksProducerByDesign

-- Bridges come back after logistics.bridgeRepairMinutes of campaign time (x the
-- owner's repair factor, rc_balance). Cuts saved by an older runtime (by turn) count
-- from the mission start.
function L.repairTick(now)
	if not L.enabled() then
		return 0
	end
	local repaired = 0
	for routeId, cut in pairs(L.cut) do
		if not cut.at then
			cut.at, cut.turn = now, nil
		end
		local route = S.data.network.routes[routeId]
		local a = route and S.cps[route.from]
		local factor = RC.balance and a and RC.balance.repairFactor(a.owner) or 1
		if now - cut.at >= (cfg().bridgeRepairMinutes or 720) * 60 * factor then
			L.cut[routeId] = nil
			repaired = repaired + 1
			D.log("logistics: a bridge is repaired, road " .. routeId .. " is open again")
			L.reviveBridges(cut.pos)
		end
	end
	return repaired
end

-- Production as it goes (owner: no 6 h turn): `share` of the per-rateHours numbers.
-- Called by the economy clock (rc_economy) every economy.tickSeconds. Returns
-- { blue = { fuel, ammo }, red = ... } made in this call.
function L.produce(share)
	local made = { blue = { fuel = 0, ammo = 0 }, red = { fuel = 0, ammo = 0 } }
	if not L.enabled() then
		return made
	end
	local c = cfg()
	for _, cp in ipairs(S.cpList) do
		if made[cp.owner] then
			local fuel, ammo = 0, 0
			if cp.type == "airbase" then
				if lacksProducerByDesign(cp.owner, "fuel") then
					fuel = fuel + c.airbaseTrickle.fuel
				end
				if lacksProducerByDesign(cp.owner, "ammo") then
					ammo = ammo + c.airbaseTrickle.ammo
				end
			end
			for _, id in ipairs(cp.objectives) do
				local objective = S.objectives[id]
				local what = objective and objective.owner == cp.owner and PRODUCES[objective.category]
				if what then
					local alive = S.unitCounts(objective)
					if what == "fuel" then
						fuel = fuel + alive * c.fuelPerSite
					else
						ammo = ammo + alive * c.ammoPerFactory
					end
				end
			end
			local factor = RC.balance and RC.balance.productionFactor(cp.owner) or 1
			fuel, ammo = fuel * share * factor, ammo * share * factor
			if fuel > 0 or ammo > 0 then
				L.deliver(cp, fuel, ammo)
				made[cp.owner].fuel = made[cp.owner].fuel + fuel
				made[cp.owner].ammo = made[cp.owner].ammo + ammo
				L.stats.produced = L.stats.produced + fuel + ammo
			end
			-- What the front uses is taken as it goes (L.frontTick), not here.
		end
	end
	L.floors()
	S.touch()
	return made
end

-- Minimum trickle and replenishment at sea (plan 10.3: the war never freezes).
function L.floors()
	local c = cfg()
	for _, cp in ipairs(S.cpList) do
		if (cp.owner == "blue" or cp.owner == "red") and cp.type ~= "offmap" then
			local stock = L.stockOf(cp)
			local fuelTarget, ammoTarget = L.target(cp)
			if cp.type == "carrier" or cp.type == "lha" then
				stock.fuel, stock.ammo = math.max(stock.fuel, fuelTarget), math.max(stock.ammo, ammoTarget)
			else
				local connected = false
				for _, id in ipairs(cp.connected) do
					local other = S.cps[id]
					if other and other.owner == cp.owner and L.edgeOpen(cp, other) then
						connected = true
						break
					end
				end
				-- A beachhead: no road to an own base, but a shipping lane to one
				-- (Abu Dhabi: blue's FOB across the Gulf). Ships are not simulated;
				-- the lane keeps the base at the sea floor.
				local bySea = L.seaLink(cp)
				if connected then
					stock.fuel = math.max(stock.fuel, fuelTarget * c.trickle)
					stock.ammo = math.max(stock.ammo, ammoTarget * c.trickle)
				end
				if bySea then
					stock.fuel = math.max(stock.fuel, fuelTarget * c.seaTrickle)
					stock.ammo = math.max(stock.ammo, ammoTarget * c.seaTrickle)
				end
			end
		end
	end
end

-- The hourly balance line's logistics part (rc_economy): supply, and what the side
-- made and used since the last line.
function L.balanceLine(side, made)
	local trickle = {}
	for _, what in ipairs({ "fuel", "ammo" }) do
		if lacksProducerByDesign(side, what) then
			trickle[#trickle + 1] = what
		end
	end
	return L.describe(side) .. string.format("; made fuel %.0f, ammo %.0f", made.fuel or 0, made.ammo or 0)
		.. ((#trickle > 0) and ("; no " .. table.concat(trickle, " or ") .. " producer in this campaign, airfields make some") or "")
end

function L.describe(side)
	local n, sum, lowest, lowestName = 0, 0, 2, "-"
	for _, cp in ipairs(S.cpList) do
		if cp.owner == side and cp.type ~= "offmap" then
			local level = L.level(cp)
			n, sum = n + 1, sum + level
			if level < lowest then
				lowest, lowestName = level, cp.name
			end
		end
	end
	local cuts = 0
	for _ in pairs(L.cut) do
		cuts = cuts + 1
	end
	return string.format("logistics %s: supply %.0f%% average, lowest %s %.0f%%, %d roads cut",
		side, (n > 0) and (sum / n * 100) or 0, lowestName, (lowest <= 1) and lowest * 100 or 0, cuts)
end

---------------------------------------------------------------------------
-- DCS warehouses: jet fuel at airfields (plan 10.6; liquid 0 = jet fuel, kg)
---------------------------------------------------------------------------

local function warehouseOf(cp)
	if not cp.airbaseName then
		return nil
	end
	local airbase = D.airbaseByName(cp.airbaseName)
	if not airbase or not airbase.getWarehouse then
		return nil
	end
	local ok, warehouse = pcall(airbase.getWarehouse, airbase)
	if ok and warehouse and warehouse.getLiquidAmount and warehouse.setLiquidAmount then
		return warehouse
	end
	return nil
end

function L.syncWarehouses()
	if not (L.enabled() and cfg().syncWarehouses) then
		return 0
	end
	local synced = 0
	for _, cp in ipairs(S.cpList) do
		if cp.owner ~= "neutral" then
			local warehouse = warehouseOf(cp)
			if warehouse then
				local stock = L.stockOf(cp)
				local last = L.lastSet[cp.id]
				if last then
					-- What aircraft (AI and players) took or returned since the last sync.
					local ok, actual = pcall(warehouse.getLiquidAmount, warehouse, 0)
					if ok and type(actual) == "number" then
						stock.fuel = math.max(0, stock.fuel + (actual - last) / 1000)
					end
				end
				local kg = math.floor(stock.fuel * 1000)
				if pcall(warehouse.setLiquidAmount, warehouse, 0, kg) then
					L.lastSet[cp.id] = kg
					synced = synced + 1
				end
			end
		end
	end
	return synced
end

---------------------------------------------------------------------------
-- A base that changed hands (plan 8.6 + 10): the new owner finds a share of the
-- stocks, and the base only works for it (airwing, squadrons moving in) once a
-- delivery has arrived: a convoy, or an airlift where there is no road. Until then
-- it is first in the queue for convoys. With no delivery at all it still opens
-- after capture.secureTimeout, so the war cannot freeze there.
---------------------------------------------------------------------------

function L.onCapture(cp)
	local c = RC.config.capture
	local stock = L.stockOf(cp)
	stock.fuel, stock.ammo = stock.fuel * c.stockShare, stock.ammo * c.stockShare
	L.lastSet[cp.id] = nil -- the DCS warehouse is set afresh at the next sync
	if cp.mapField then
		stock.fuel, stock.ammo = L.target(cp)
		D.log(string.format("logistics: %s holds %.0f t fuel; supply flights keep it up", cp.name, stock.fuel))
		return -- (a neutral airfield players took: theirs at once, no AI squadrons to wait for)
	end
	cp.securing = { since = D.now() }
	L.stats.captures = (L.stats.captures or 0) + 1
	D.log(string.format("logistics: %s holds %.0f t fuel and %.0f t ammo after its capture; waiting for a delivery",
		cp.name, stock.fuel, stock.ammo))
end

-- A delivery reached `cp` (convoy or airlift).
function L.arrived(cp)
	if cp.securing then
		cp.securing.delivered = true
	end
end

local function secure(cp, why)
	cp.securing = nil
	S.touch()
	D.log(string.format("logistics: %s is secured for %s (%s)", cp.name, cp.owner, why))
	D.messageAll(string.format("%s is now a working %s base", cp.name, string.upper(cp.owner)), 20)
	if cp.type == "airbase" then
		local moved = RC.air.forwardDeploy(cp)
		if moved == 0 then
			RC.air.openBase(cp) -- squadrons bought for it later still need the airwing
		end
	end
	RC.commander.requestPlan()
end

function L.securingTick()
	for _, cp in ipairs(S.cpList) do
		local s = cp.securing
		if s then
			if cp.owner == "neutral" then
				cp.securing = nil
			elseif s.delivered then
				secure(cp, "supplies have arrived")
			elseif D.now() - (s.since or 0) >= RC.config.capture.secureTimeout then
				secure(cp, "no delivery came; it opens on what it has")
			end
		end
	end
end

function L.start()
	if not L.enabled() then
		D.log("logistics: switched off in the config")
		return
	end
	for _, cp in ipairs(S.cpList) do
		L.stockOf(cp)
	end
	L.cut = S.cutRoutes -- saved with the campaign: a cut road stays cut over a restart
	local synced = L.syncWarehouses()
	D.log(L.describe("blue"))
	D.log(L.describe("red"))
	D.log("logistics: jet fuel synced with " .. synced .. " airfield warehouses")
	D.every("logistics sync", cfg().syncSeconds, L.syncWarehouses)
end
