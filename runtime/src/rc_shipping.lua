-- rc_shipping: cargo ships on Retribution's shipping lanes (owner 2026-11-28: "make a
-- ship convoy work if the campaign has it for either red or blue").
--
-- A shipping lane joins two bases (data network.routes, kind "shipping"; Gelendzhik -
-- Gudauta, Novorossiysk - Sochi in Multi-Part Russia). While both ends belong to one
-- side, the lane carries fuel and ammunition to the end that needs it: every
-- shipping.sendSeconds (times the balance convoy factor) a convoy leaves the end with
-- spare stock, loaded with what the other end lacks, and sails the lane's points.
-- Like a road convoy (owner 2026-11-29: "make them convoys like the ground ones with the
-- chance for escort ships based on faction or military convoys"): one ship per
-- tonsPerShip of load, up to maxShips, the faction's Retribution cargo ship; at
-- escortChance one warship of the faction's own navy (its smallest class: frigate, then
-- destroyer, then cruiser) sails at its head. At militaryChance a faction with a landing
-- ship (Ropucha) sends a military convoy instead: landing ships, always escorted when
-- it has a warship. An escort that is sunk takes no load with it. At the far end its load is
-- delivered and the ships are removed. A ship that is sunk takes its share of the load
-- with it; a convoy that makes no progress for stuckSeconds, or whose port is lost,
-- gives up (the load goes back to the sender, or is lost with an enemy port).
-- The lane's seaTrickle floor (rc_logistics) stays: it is the base's supply that does
-- not need ships.
--
-- Convoys at sea are saved: after a restart they are put back where they were, with
-- the ships that were still afloat and their load.
--
-- Raw DCS: coalition.addGroup (ship), Group.getByName, getUnits, getPoint,
-- Group:destroy, land.getSurfaceType (deep water at the start of a lane).
-- Stubbed tests only; no cargo ship has sailed a lane in DCS yet.

RC.shipping = {}
local H = RC.shipping
local D = RC.dcs
local S = RC.state
local T = RC.theater
local L = RC.logistics

local KTS = 0.514444

H.convoys = {} -- convoy id -> record (see newConvoy)
H.lastSent = {} -- lane id -> mission time
H.serial = 0
H.stats = { sent = 0, arrived = 0, sunk = 0, ships = 0, gaveUp = 0, delivered = 0 }

local function cfg()
	return RC.config.shipping
end

-- Lanes of the data file: { id, a, b, points } with both ends known.
function H.lanes()
	local out = {}
	for id, route in pairs(S.data.network and S.data.network.routes or {}) do
		if route.kind == "shipping" and S.cps[route.from] and S.cps[route.to] and #(route.points or {}) >= 2 then
			out[#out + 1] = { id = id, a = S.cps[route.from], b = S.cps[route.to], points = route.points }
		end
	end
	table.sort(out, function(x, y) return tostring(x.id) < tostring(y.id) end)
	return out
end

-- The lane's points from `from`'s end, trimmed to deep water at both ends.
function H.path(lane, from)
	local points = {}
	if from == lane.a then
		for i = 1, #lane.points do points[#points + 1] = lane.points[i] end
	else
		for i = #lane.points, 1, -1 do points[#points + 1] = lane.points[i] end
	end
	local first, last = 1, #points
	while first <= last and not RC.naval.deep(points[first]) do first = first + 1 end
	while last >= first and not RC.naval.deep(points[last]) do last = last - 1 end
	if last - first < 1 then
		return nil
	end
	local out = {}
	for i = first, last do out[#out + 1] = { x = points[i].x, y = points[i].y } end
	return out
end

local function shipTypes()
	return S.data.unitTypes.ship or S.data.unitTypes.ships or {}
end

local function shipType(side)
	local faction = S.data.factions[side] or {}
	local key = faction.cargoShip
	local info = key and shipTypes()[key]
	return (info and info.dcsType) or cfg().fallbackType
end

-- The faction's naval units of one Retribution unit class, as DCS types.
function H.navalOfClass(side, class)
	local out = {}
	local faction = S.data.factions[side] or {}
	for _, key in ipairs(faction.navalUnits or {}) do
		local info = shipTypes()[key]
		if info and info.unitClass == class and info.dcsType then
			out[#out + 1] = info.dcsType
		end
	end
	return out
end

local ESCORT_CLASSES = { "FRIGATE", "DESTROYER", "CRUISER" } -- smallest first

-- A warship of the faction to escort a convoy, or nil (no carriers, LHAs, subs).
function H.escortType(side)
	for _, class in ipairs(ESCORT_CLASSES) do
		local list = H.navalOfClass(side, class)
		if #list > 0 then
			return list[math.random(1, #list)]
		end
	end
	return nil
end

-- The make-up of a new convoy: { kind = "cargo"|"military", type, escort (or nil) }.
function H.makeUp(side)
	local c = cfg()
	local landing = H.navalOfClass(side, "LANDING_SHIP")
	if #landing > 0 and math.random() < (c.militaryChance or 0) then
		return { kind = "military", type = landing[math.random(1, #landing)], escort = H.escortType(side) }
	end
	local escort = (math.random() < (c.escortChance or 0)) and H.escortType(side) or nil
	return { kind = "cargo", type = shipType(side), escort = escort }
end

local function groupOf(rec)
	local ok, group = pcall(Group.getByName, rec.group)
	if ok and group and group:isExist() then
		return group
	end
	return nil
end

-- Cargo ships afloat, the lead cargo ship's position, and whether the escort is afloat.
local function afloat(rec)
	local group = groupOf(rec)
	if not group then
		return 0, nil, false
	end
	local n, lead, escort = 0, nil, false
	for _, unit in ipairs(group:getUnits() or {}) do
		if unit:isExist() and (not unit.getLife or unit:getLife() > 0) then
			local name = tostring(unit:getName())
			if string.find(name, "|E", 1, true) then
				escort = true
			else
				n = n + 1
				if not lead then
					local p = unit:getPoint()
					lead = { x = p.x, y = p.z }
				end
			end
		end
	end
	return n, lead, escort
end

-- Spawns the convoy's ships at `at`, heading for the remaining points.
local function spawn(rec, at, ships)
	local c = cfg()
	local points = rec.points
	local nextPoint = points[rec.next] or points[#points]
	local heading = math.atan2(nextPoint.y - at.y, nextPoint.x - at.x)
	local units = {}
	if rec.escort then
		-- The escort at the head of the column, 600 m ahead (or beside the lead in shallows).
		local p = { x = at.x + math.cos(heading) * 600, y = at.y + math.sin(heading) * 600 }
		if not RC.naval.deep(p) then
			p = { x = at.x, y = at.y + 120 }
		end
		units[#units + 1] = { name = rec.group .. "|E1", type = rec.escort, x = p.x, y = p.y, heading = heading,
			skill = "High", playerCanDrive = false }
	end
	for i = 1, ships do
		-- In line astern, 400 m apart, as long as that is deep water.
		local back = (i - 1) * 400
		local p = { x = at.x - math.cos(heading) * back, y = at.y - math.sin(heading) * back }
		if not RC.naval.deep(p) then
			p = { x = at.x + (i - 1) * 60, y = at.y }
		end
		units[#units + 1] = { name = rec.group .. "|" .. i, type = rec.type, x = p.x, y = p.y, heading = heading,
			skill = "Average", playerCanDrive = false }
	end
	local speed = c.kts * KTS
	local route = { { x = at.x, y = at.y, type = "Turning Point", action = "Turning Point", speed = speed, alt = 0,
		ETA = 0, ETA_locked = false, speed_locked = true } }
	for i = rec.next, #points do
		route[#route + 1] = { x = points[i].x, y = points[i].y, type = "Turning Point", action = "Turning Point",
			speed = speed, alt = 0, ETA = 0, ETA_locked = false, speed_locked = true }
	end
	return D.addGroup(S.countryId(rec.side), Group.Category.SHIP, {
		name = rec.group, task = "", visible = false, units = units, route = { points = route },
	})
end

local function laneBusy(laneId)
	for _, rec in pairs(H.convoys) do
		if rec.lane == laneId then
			return true
		end
	end
	return false
end

local function factor(side)
	local B = RC.balance
	return (B and B.convoyFactor) and B.convoyFactor(side) or 1
end

-- Sends a convoy on `lane` if one end needs what the other can spare. Returns the record.
function H.trySend(lane)
	local c = cfg()
	local a, b = lane.a, lane.b
	if a.owner ~= b.owner or a.owner == "neutral" or laneBusy(lane.id) then
		return nil
	end
	local side = a.owner
	local last = H.lastSent[lane.id]
	if last and D.now() - last < c.sendSeconds * factor(side) then
		return nil
	end
	-- The needier end receives.
	local to, from = a, b
	if L.level(b) < L.level(a) then
		to, from = b, a
	end
	local needFuel, needAmmo = L.deficit(to)
	local spareFuel, spareAmmo = L.spare(from)
	local want = math.min(needFuel + needAmmo, c.maxShips * c.tonsPerShip)
	if want < c.minTons or spareFuel + spareAmmo < c.minTons then
		return nil
	end
	local points = H.path(lane, from)
	if not points then
		if not H.noWater then
			H.noWater = {}
		end
		if not H.noWater[lane.id] then
			H.noWater[lane.id] = true
			D.warn("shipping: lane " .. tostring(lane.id) .. " (" .. a.name .. " - " .. b.name .. ") has no deep water at its ends; no ships on it")
		end
		return nil
	end
	-- Take what is needed, ammo in proportion to the need.
	local ammoShare = (needFuel + needAmmo > 0) and needAmmo / (needFuel + needAmmo) or 0.5
	local ammo = math.min(spareAmmo, want * ammoShare)
	local fuel = math.min(spareFuel, want - ammo)
	local stock = L.stockOf(from)
	stock.fuel, stock.ammo = stock.fuel - fuel, stock.ammo - ammo
	S.touch()
	H.serial = H.serial + 1
	local makeUp = H.makeUp(side)
	local rec = {
		id = H.serial, lane = lane.id, side = side, from = from.id, to = to.id, fuel = fuel, ammo = ammo,
		ships = math.max(1, math.min(c.maxShips, math.ceil((fuel + ammo) / c.tonsPerShip))),
		points = points, next = 2, type = makeUp.type, kind = makeUp.kind, escort = makeUp.escort,
		group = string.format("RC|SH|%s|%d", side, H.serial), since = D.now(), progressAt = D.now(),
	}
	local ok = spawn(rec, points[1], rec.ships)
	if not ok and rec.escort then
		-- An escort type DCS cannot spawn (a mod ship missing): the convoy sails without it.
		rec.escort = nil
		ok = spawn(rec, points[1], rec.ships)
	end
	if not ok then
		stock.fuel, stock.ammo = stock.fuel + fuel, stock.ammo + ammo
		return nil
	end
	H.stats.escorted = (H.stats.escorted or 0) + (rec.escort and 1 or 0)
	rec.best = T.distance(points[1], points[#points])
	H.convoys[rec.id] = rec
	H.lastSent[lane.id] = D.now()
	H.stats.sent = H.stats.sent + 1
	D.log(string.format("shipping: %s %s convoy %d sails %s -> %s with %.0f t fuel, %.0f t ammo (%d %s%s)", side, rec.kind,
		rec.id, from.name, to.name, fuel, ammo, rec.ships, rec.type, rec.escort and (", escort " .. rec.escort) or ", no escort"))
	return rec
end

local function finish(rec, why)
	local group = groupOf(rec)
	if group then
		D.try("cargo ship remove", group.destroy, group)
	end
	H.convoys[rec.id] = nil
	S.touch()
	D.log("shipping: " .. rec.side .. " convoy " .. rec.id .. " " .. why)
end

-- Cargo convoys of `side` at sea, as commander targets (Retribution's enemy_shipping,
-- rc_commander PlanAntiShipping): { name = group, id, pos = lead ship, to = port }.
function H.convoysOf(side)
	local out = {}
	for _, rec in pairs(H.convoys) do
		if rec.side == side and (rec.ships or 0) > 0 then
			out[#out + 1] = { name = rec.group, id = rec.id, pos = rec.pos or rec.points[1], to = rec.to }
		end
	end
	table.sort(out, function(a, b) return a.id < b.id end)
	return out
end

-- One convoy: sunk, arrived, stuck, or still sailing.
function H.check(rec)
	local c = cfg()
	local n, lead, escort = afloat(rec)
	if rec.escort and not escort and not rec.escortLost then
		rec.escortLost = true
		H.stats.escortsSunk = (H.stats.escortsSunk or 0) + 1
		S.touch()
		D.log("shipping: " .. rec.side .. " convoy " .. rec.id .. " lost its escort " .. rec.escort)
	end
	if n < rec.ships then
		-- Ships lost since the last check: their share of the load goes down with them.
		local keep = n / rec.ships
		H.stats.sunk = H.stats.sunk + (rec.ships - n)
		rec.fuel, rec.ammo, rec.ships = rec.fuel * keep, rec.ammo * keep, n
		S.touch()
	end
	if n == 0 or not lead then
		finish(rec, "lost: every ship sunk")
		return
	end
	local points = rec.points
	-- The next point is passed when the lead is close to it.
	while rec.next <= #points and T.distance(lead, points[rec.next]) <= c.arriveRadius do
		rec.next = rec.next + 1
	end
	rec.pos = lead
	local to, from = S.cps[rec.to], S.cps[rec.from]
	local left = T.distance(lead, points[#points])
	if left <= c.arriveRadius then
		if to and to.owner == rec.side then
			L.deliver(to, rec.fuel, rec.ammo)
			H.stats.arrived = H.stats.arrived + 1
			H.stats.delivered = H.stats.delivered + rec.fuel + rec.ammo
			finish(rec, string.format("arrived at %s: %.0f t fuel, %.0f t ammo", to.name, rec.fuel, rec.ammo))
		else
			finish(rec, "arrived at a port the enemy holds now; the load is lost")
		end
		return
	end
	if left < rec.best - 500 then
		rec.best, rec.progressAt = left, D.now()
	end
	local stuck = D.now() - rec.progressAt >= c.stuckSeconds
	local old = D.now() - rec.since >= c.maxHours * 3600
	local lost = not to or to.owner ~= rec.side
	if stuck or old or lost then
		H.stats.gaveUp = H.stats.gaveUp + 1
		if from and from.owner == rec.side then
			L.deliver(from, rec.fuel, rec.ammo)
		end
		finish(rec, lost and "turned back: its port was lost" or "gave up (no progress); the load went back to " .. (from and from.name or "?"))
	end
end

function H.tick()
	for _, rec in pairs(H.convoys) do
		D.try("shipping convoy", H.check, rec)
	end
	for _, lane in ipairs(H.lanes()) do
		D.try("shipping send", H.trySend, lane)
	end
	local ships = 0
	for _, rec in pairs(H.convoys) do ships = ships + rec.ships end
	H.stats.ships = ships
end

-- Saved with the campaign (rc_state): the convoys at sea, where they were.
function H.snapshot()
	local out = {}
	for _, rec in pairs(H.convoys) do
		out[#out + 1] = { lane = rec.lane, side = rec.side, from = rec.from, to = rec.to, fuel = rec.fuel, ammo = rec.ammo,
			ships = rec.ships, points = rec.points, next = rec.next, type = rec.type, pos = rec.pos,
			kind = rec.kind, escort = (not rec.escortLost) and rec.escort or nil }
	end
	return out
end

function H.resume(saved)
	local n = 0
	for _, s in ipairs(saved or {}) do
		if S.cps[s.from] and S.cps[s.to] and s.ships and s.ships > 0 and s.points and #s.points >= 2 then
			H.serial = H.serial + 1
			local rec = {
				id = H.serial, lane = s.lane, side = s.side, from = s.from, to = s.to, fuel = s.fuel or 0, ammo = s.ammo or 0,
				ships = s.ships, points = s.points, next = math.max(2, math.min(s.next or 2, #s.points)), type = s.type or shipType(s.side),
				kind = s.kind or "cargo", escort = s.escort,
				group = string.format("RC|SH|%s|%d", s.side, H.serial), since = D.now(), progressAt = D.now(),
			}
			local at = s.pos or s.points[1]
			if spawn(rec, at, rec.ships) then
				rec.best = T.distance(at, rec.points[#rec.points])
				H.convoys[rec.id] = rec
				H.lastSent[rec.lane] = D.now()
				n = n + 1
			end
		end
	end
	if n > 0 then
		D.log("shipping: " .. n .. " convoys at sea put back after the restart")
	end
end

-- Lines for Campaign > Ships.
function H.describe(side)
	local out = {}
	for _, rec in pairs(H.convoys) do
		if rec.side == side then
			local to = S.cps[rec.to]
			local left = rec.pos and T.distance(rec.pos, rec.points[#rec.points]) / 1000 or nil
			out[#out + 1] = string.format("%s convoy to %s: %d %s, %.0f t fuel, %.0f t ammo%s%s",
				rec.kind == "military" and "Military" or "Cargo", to and to.name or "?", rec.ships, rec.type, rec.fuel, rec.ammo,
				(rec.escort and not rec.escortLost) and (", escort " .. rec.escort) or "",
				left and string.format(", %.0f km to go", left) or "")
		end
	end
	table.sort(out)
	local lanes = 0
	for _, lane in ipairs(H.lanes()) do
		if lane.a.owner == side and lane.b.owner == side then lanes = lanes + 1 end
	end
	if lanes > 0 and #out == 0 then
		out[1] = string.format("Shipping lanes open: %d (no cargo convoy at sea now)", lanes)
	end
	return out
end

function H.start()
	if not cfg().enabled then
		return
	end
	if #H.lanes() == 0 then
		D.log("shipping: the campaign has no shipping lanes")
		return
	end
	D.try("resume shipping", H.resume, S.savedShipping)
	S.savedShipping = nil
	D.every("shipping", cfg().checkSeconds, H.tick, 11)
	D.log("shipping: " .. #H.lanes() .. " shipping lanes; cargo ships sail where both ends are one side's")
end
