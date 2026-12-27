-- rc_parked: squadron aircraft parked at their home airfields (owner 2026-11-29:
-- "having bought aircraft waiting uncontrolled or alert 5 at their airfields so they
-- are bombable by players like in real life"). Config: RC.config.parked.
--
-- A parked aircraft is one of the squadron's own (sq.owned), not in the air
-- (sq.committed), shown as a static aircraft (category "Planes", the squadron's DCS type
-- and livery) on a free parking spot. Optionally (parked.kind = "uncontrolled") a
-- real uncontrolled one-ship group from the squadron's template (its loadout, at most
-- uncontrolledMax per side). It never starts up (no alert-5 scramble yet) and costs
-- more than a static, so statics are the default.
--   * Destroyed: the squadron loses that aircraft (sq.owned, sq.lost; no pilot), the
--     other side gets parked.rewardShare of its Retribution price, the player who did
--     it gets its real-world value in the player stats (rc_stats). The wreck stays on
--     its spot (saved) for wreckHours, and the field gets no new parked aircraft for
--     refillMinutes.
--   * Needed for a flight (more parked than the squadron has on the ground): the
--     static is removed, nothing is lost. Placement keeps keepFlyable aircraft free.
--   * Saved (S.parked): live ones come back on the same spot after a restart, wrecks
--     stay wrecks.
--   * The enemy commander plans OCA/aircraft against a base with parked aircraft, and
--     rc_air aims the strike at one of them (P.strikeTarget).
-- At most parked.maxPerAirfield on one field (blue 4, red 12, wrecks included), only
-- where most of the parking stays free for players' dynamic spawns; parked.limits is
-- an optional campaign-wide cap per side (0 = none).
--
-- Raw DCS API used (guarded; none of it has run in DCS yet): Airbase.getByName,
-- Airbase:getParking(available) (Term_Index, Term_Type, vTerminalPos, fDistToRW, as
-- MOOSE's AIRBASE:GetParkingData reads them), Airbase:getID, coalition.addStaticObject
-- (category "Planes"/"Helicopters", livery_id, dead), coalition.addGroup with
-- uncontrolled = true, StaticObject/Group :destroy. MOOSE: STATIC:FindByName,
-- GROUP:FindByName (Moose_.lua), _DATABASE.Templates.Groups[name].Template.
--
-- Cost: one timer every parked.checkSeconds walking the squadrons (tens) and the
-- records (at most maxPerAirfield per field); getParking only on candidate fields
-- (below their limit), at most placePerTick placements per side per check. No
-- per-frame work.

RC.parked = {}
local P = RC.parked
local D = RC.dcs
local S = RC.state

P.byName = {} -- DCS unit/static name -> record (live and wrecks)
P.layouts = {} -- airbase name -> { all = spots, clear = { [Term_Index] = metres to the next spot } }
P.retryAt = {} -- cp id .. size -> mission time a field with no room is looked at again
-- A spot whose static did not come is not picked again for badSpotSeconds, and a
-- squadron that failed failLimit times in a row waits failPauseSeconds (owner's dcs.log
-- 2026-12-23: the same squadron's spot failed at every check for 50 minutes, 36 times).
P.badSpots = {} -- cp id -> { [Term_Index] = mission time it may be picked again }
P.fails = {} -- squadron id -> { n = failures in a row, pausedUntil = mission time }
P.stats = { placed = 0, removed = 0, destroyed = 0, restored = 0, wrecks = 0, failed = 0, reward = { blue = 0, red = 0 } }

local function cfg()
	return RC.config.parked
end

local function clock()
	return (RC.persist and RC.persist.elapsed) and RC.persist.elapsed() or D.now()
end

-- Saved state: { nextId, list = { record } }. A record: id, name, sq (squadron id),
-- cp, side, dcsType, x, y, alt, h (radians), spot (Term_Index), kind ("static" or
-- "uncontrolled"), dead (true for a wreck), deadAt (campaign seconds).
local function state()
	S.parked = type(S.parked) == "table" and S.parked or {}
	local st = S.parked
	st.nextId = st.nextId or 1
	st.list = st.list or {}
	return st
end
P.state = state

local function enemyOf(side)
	return (side == "blue") and "red" or "blue"
end

local function aircraftInfo(sq)
	return (S.data.unitTypes and S.data.unitTypes.aircraft and S.data.unitTypes.aircraft[sq.aircraft]) or {}
end

-- Aircraft of the squadron on the ground: owned and not committed to a flight.
local function onGround(sq)
	return (sq.owned or 0) - (sq.committed or 0)
end

function P.parkedOf(sqId)
	local n = 0
	for _, rec in ipairs(state().list) do
		if not rec.dead and rec.sq == sqId then
			n = n + 1
		end
	end
	return n
end

-- Live parked aircraft at a base (`side`: only that side's).
function P.countAt(cpId, side)
	local n = 0
	for _, rec in ipairs(state().list) do
		if not rec.dead and rec.cp == cpId and (not side or rec.side == side) then
			n = n + 1
		end
	end
	return n
end

local function countSide(side)
	local n = 0
	for _, rec in ipairs(state().list) do
		if not rec.dead and rec.side == side then
			n = n + 1
		end
	end
	return n
end

-- Records on a field, wrecks included (they still take the spot).
local function onField(cpId)
	local n = 0
	for _, rec in ipairs(state().list) do
		if rec.cp == cpId then
			n = n + 1
		end
	end
	return n
end

-- A field that lost a parked aircraft less than refillMinutes ago gets no new one.
local function resting(cpId, now)
	for _, rec in ipairs(state().list) do
		if rec.dead and rec.cp == cpId and now - (rec.deadAt or 0) < cfg().refillMinutes * 60 then
			return true
		end
	end
	return false
end

---------------------------------------------------------------------------
-- Which aircraft: long-range bombers first (owner), then strike aircraft, then others.
---------------------------------------------------------------------------

local function preferIndex(dcsType)
	for i, t in ipairs(cfg().preferTypes) do
		if t == dcsType then
			return i
		end
	end
	return nil
end

function P.score(sq)
	local i = preferIndex(sq.dcsType)
	if i then
		return 10000 - i
	end
	local info = aircraftInfo(sq)
	local prio = info.taskPriorities or {}
	local s = (info.maxMissionRange or 0) / 1852 / 10 -- NM / 10
	if prio.STRIKE or prio.OCA_RUNWAY or prio.OCA_AIRCRAFT then
		s = s + 100
	end
	return s
end

local function large(sq)
	local i = preferIndex(sq.dcsType)
	return (i ~= nil and i <= cfg().largeTypes) or (cfg().large[sq.dcsType] == true)
end

local function eligible(sq, cp, now)
	local c = cfg()
	if not cp or cp.type ~= "airbase" or not cp.airbaseName or cp.owner ~= sq.side or cp.securing then
		return false
	end
	local info = aircraftInfo(sq)
	if info.helicopter or c.excludeTypes[sq.dcsType] or c.excludeTasks[sq.primaryTask] then
		return false
	end
	if onGround(sq) - P.parkedOf(sq.id) - 1 < c.keepFlyable then
		return false -- the squadron must still be able to fly without touching them
	end
	if onField(cp.id) >= (c.maxPerAirfield[sq.side] or 1) or resting(cp.id, now) then
		return false
	end
	local f = P.fails[sq.id]
	if f and f.pausedUntil and f.pausedUntil > D.now() then
		return false
	end
	return true
end

---------------------------------------------------------------------------
-- Where: a free parking spot with room around it, on a field that keeps most of its
-- spots free for players' dynamic spawns.
---------------------------------------------------------------------------

-- Airplane spots only: runway (16) and helicopter-only (40) spots are no one's ramp.
local function parkingOf(airbase, available)
	if not (airbase and airbase.getParking) then
		return nil
	end
	local ok, spots = pcall(airbase.getParking, airbase, available)
	if not (ok and type(spots) == "table") then
		return nil
	end
	local out = {}
	for _, spot in ipairs(spots) do
		if spot.Term_Type ~= 16 and spot.Term_Type ~= 40 then
			out[#out + 1] = spot
		end
	end
	return out
end
P.parkingOf = parkingOf

local function spotPos(spot)
	local p = spot and spot.vTerminalPos
	if type(p) == "table" and type(p.x) == "number" and type(p.z) == "number" then
		return p
	end
	return nil
end

-- All of a field's airplane spots and each one's room to the next spot centre. The ramp
-- does not change, so this is read and worked out once per field (layoutCache; the room
-- check was every free spot against every spot, each check).
local function layoutOf(cp, airbase)
	local entry = cfg().layoutCache ~= false and P.layouts[cp.airbaseName]
	if entry then
		return entry.all, entry.clear
	end
	local all = parkingOf(airbase, false)
	if not all or #all == 0 then
		return all, nil
	end
	local clear = {}
	for _, spot in ipairs(all) do
		local p = spotPos(spot)
		if p and spot.Term_Index ~= nil then
			local room = math.huge
			for _, other in ipairs(all) do
				local q = spotPos(other)
				if q and other.Term_Index ~= spot.Term_Index then
					local dx, dz = q.x - p.x, q.z - p.z
					room = math.min(room, math.sqrt(dx * dx + dz * dz))
				end
			end
			clear[spot.Term_Index] = room
		end
	end
	if cfg().layoutCache ~= false then
		P.layouts[cp.airbaseName] = { all = all, clear = clear }
	end
	return all, clear
end

-- Returns the chosen spot or nil and why.
function P.pickSpot(cp, sq)
	local c = cfg()
	local airbase = D.airbaseByName(cp.airbaseName)
	local all, room = layoutOf(cp, airbase)
	local free = parkingOf(airbase, true)
	if not all or not free or #all == 0 then
		return nil, "no parking data"
	end
	local reserve = math.max(c.reserveSpots, math.ceil(#all * c.reserveShare))
	if #free - 1 < reserve then
		return nil, string.format("%d of %d spots free, %d kept for players", #free, #all, reserve)
	end
	local terminals = large(sq) and c.largeTerminals or c.terminals
	local need = large(sq) and c.clearanceLarge or c.clearance
	local taken = {}
	for _, rec in ipairs(state().list) do
		if rec.cp == cp.id and rec.spot then
			taken[rec.spot] = true
		end
	end
	local now = D.now()
	for index, untilTime in pairs(P.badSpots[cp.id] or {}) do
		if untilTime > now then
			taken[index] = true
		end
	end
	local best, bestScore = nil, -math.huge
	for _, spot in ipairs(free) do
		local p = spotPos(spot)
		if p and terminals[spot.Term_Type] and not taken[spot.Term_Index] then
			local clear = room and room[spot.Term_Index]
			if clear == nil then -- (not in the layout: worked out here, as before)
				clear = math.huge
				for _, other in ipairs(all) do
					local q = spotPos(other)
					if q and other.Term_Index ~= spot.Term_Index then
						local dx, dz = q.x - p.x, q.z - p.z
						clear = math.min(clear, math.sqrt(dx * dx + dz * dz))
					end
				end
			end
			-- Room first; then the far end of the ramp (players get the spots near the runway).
			local score = math.min(clear, 3 * need) + 0.01 * (tonumber(spot.fDistToRW) or 0)
			if clear >= need and score > bestScore then
				best, bestScore = spot, score
			end
		end
	end
	if not best then
		return nil, "no free spot with " .. need .. " m of room"
	end
	return best
end

---------------------------------------------------------------------------
-- Spawning and removing
---------------------------------------------------------------------------

local function copy(t)
	if type(t) ~= "table" then
		return t
	end
	local out = {}
	for k, v in pairs(t) do
		out[k] = copy(v)
	end
	return out
end

local function staticData(rec, sq, dead)
	local info = aircraftInfo(sq)
	local h = tonumber(rec.h)
	if not h or h ~= h or h == math.huge or h == -math.huge then
		h = 0 -- (a heading DCS cannot take)
	end
	local livery = sq.src and sq.src.livery or nil
	return {
		name = rec.name, type = rec.dcsType, category = info.helicopter and "Helicopters" or "Planes",
		x = rec.x, y = rec.y, heading = h, livery_id = type(livery) == "string" and livery or nil,
		dead = dead and true or false,
	}
end

local function countryOf(sq)
	return (sq.src and sq.src.countryId) or S.countryId(sq.side)
end

-- An uncontrolled one-ship group from the squadron's template, on the spot.
local function spawnUncontrolled(rec, sq, cp)
	local tplName = sq.src.templates and sq.src.templates[sq.primaryTask]
	local tpl = tplName and _DATABASE and _DATABASE.Templates and _DATABASE.Templates.Groups
		and _DATABASE.Templates.Groups[tplName] and _DATABASE.Templates.Groups[tplName].Template
	local u0 = tpl and tpl.units and tpl.units[1]
	local airbase = D.airbaseByName(cp.airbaseName)
	if not (u0 and airbase and airbase.getID) then
		return false
	end
	local okId, airdromeId = pcall(airbase.getID, airbase)
	if not okId then
		return false
	end
	local unit = {
		name = rec.name, type = rec.dcsType, x = rec.x, y = rec.y, alt = rec.alt or 0, alt_type = "BARO",
		heading = rec.h, speed = 0, skill = u0.skill or "Average", payload = copy(u0.payload) or {},
		livery_id = (sq.src and sq.src.livery) or u0.livery_id, callsign = copy(u0.callsign),
		onboard_num = u0.onboard_num, parking = rec.spot,
	}
	local group = {
		name = "RC|PG|" .. rec.id, task = tpl.task, uncontrolled = true, lateActivation = false,
		units = { unit },
		route = { points = { {
			type = "TakeOffParking", action = "From Parking Area", airdromeId = airdromeId,
			x = rec.x, y = rec.y, alt = rec.alt or 0, alt_type = "BARO", speed = 0,
			task = { id = "ComboTask", params = { tasks = {} } },
		} } },
	}
	local category = aircraftInfo(sq).helicopter and Group.Category.HELICOPTER or Group.Category.AIRPLANE
	local ok, object = pcall(coalition.addGroup, countryOf(sq), category, group)
	return ok and object ~= nil
end

local function spawn(rec, sq, cp)
	if rec.dead then
		return D.addStatic(countryOf(sq), staticData(rec, sq, true))
	end
	if rec.kind == "uncontrolled" then
		if spawnUncontrolled(rec, sq, cp) then
			return true
		end
		rec.kind = "static" -- the template or the call did not work: a static instead
		D.warn("parked: uncontrolled " .. rec.dcsType .. " could not spawn; a static instead")
	end
	return D.addStatic(countryOf(sq), staticData(rec, sq, false))
end

local function despawn(rec)
	if rec.kind == "uncontrolled" then
		local ok, group = pcall(Group.getByName, "RC|PG|" .. rec.id)
		if ok and group then
			pcall(group.destroy, group)
		end
	else
		local ok, static = pcall(StaticObject.getByName, rec.name)
		if ok and static then
			pcall(static.destroy, static)
		end
	end
end

local function forget(rec)
	local list = state().list
	for i = #list, 1, -1 do
		if list[i] == rec then
			table.remove(list, i)
		end
	end
	P.byName[rec.name] = nil
	P.retryAt[rec.cp .. "|small"], P.retryAt[rec.cp .. "|large"] = nil, nil -- (its spot is free again)
end

-- Takes a live parked aircraft away (it flies, the base fell, the squadron moved).
local function remove(rec, why)
	P.byName[rec.name] = nil -- first: a destroy that raises a dead event is not a loss
	despawn(rec)
	forget(rec)
	P.stats.removed = P.stats.removed + 1
	S.touch()
	D.debug("parked: " .. rec.dcsType .. " at " .. tostring(S.cps[rec.cp] and S.cps[rec.cp].name) .. " removed (" .. why .. ")")
end

-- A squadron committed aircraft to a flight (rc_air commit): its newest parked aircraft
-- beyond what it still has on the ground go at once, not at the next tick (a ramp start
-- commits a flight 12 minutes before launch).
function P.fit(sq)
	if not (sq and cfg().enabled) then
		return
	end
	local list = state().list
	for i = #list, 1, -1 do
		local rec = list[i]
		if rec and not rec.dead and rec.sq == sq.id and P.parkedOf(sq.id) > math.max(0, onGround(sq)) then
			remove(rec, "the squadron needs it for a flight")
		end
	end
end

local function uncontrolledCount(side)
	local n = 0
	for _, rec in ipairs(state().list) do
		if not rec.dead and rec.side == side and rec.kind == "uncontrolled" then
			n = n + 1
		end
	end
	return n
end

-- Heading (radians) for an aircraft on a parking spot: nose toward the field's longest
-- runway (the point on its centre line nearest the spot), so it faces out to the
-- taxiway as a parked aircraft does; without runway data, toward the airfield's centre.
-- Owner 2026-11-29 (screenshot, Beslan): every aircraft had the field's one heading.
-- DCS Airbase:getRunways() gives `course` as minus the runway heading, in radians.
function P.spotHeading(cp, p)
	local ok, ab = pcall(Airbase.getByName, cp.name)
	if not (ok and ab) then
		return math.rad(tonumber(cp.src.heading) or 0)
	end
	local okR, runways = pcall(function() return ab.getRunways and ab:getRunways() end)
	local best
	for _, r in ipairs((okR and type(runways) == "table") and runways or {}) do
		if r.position and r.course and (not best or (r.length or 0) > (best.length or 0)) then
			best = r
		end
	end
	local tx, tz
	if best then
		local h = -best.course
		local ux, uz = math.cos(h), math.sin(h)
		local dx, dz = p.x - best.position.x, p.z - best.position.z
		local along = dx * ux + dz * uz
		tx, tz = best.position.x + ux * along, best.position.z + uz * along
	else
		local okP, c = pcall(function() return ab:getPoint() end)
		if not (okP and c) then
			return math.rad(tonumber(cp.src.heading) or 0)
		end
		tx, tz = c.x, c.z
	end
	if math.abs(tx - p.x) + math.abs(tz - p.z) < 1 then
		return math.rad(tonumber(cp.src.heading) or 0)
	end
	return math.atan2(tz - p.z, tx - p.x) % (2 * math.pi)
end

local function place(sq, cp, spot)
	local c = cfg()
	local st = state()
	local p = spotPos(spot)
	local id = st.nextId
	st.nextId = id + 1
	local kind = "static"
	if c.kind == "uncontrolled" and uncontrolledCount(sq.side) < (c.uncontrolledMax[sq.side] or 0) then
		kind = "uncontrolled"
	end
	local rec = {
		id = id, name = "RC|P|" .. id, sq = sq.id, cp = cp.id, side = sq.side, dcsType = sq.dcsType,
		x = p.x, y = p.z, alt = p.y, h = P.spotHeading(cp, p), spot = spot.Term_Index, kind = kind,
	}
	if not spawn(rec, sq, cp) then
		P.stats.failed = P.stats.failed + 1
		local now = D.now()
		P.badSpots[cp.id] = P.badSpots[cp.id] or {}
		if spot.Term_Index ~= nil then
			P.badSpots[cp.id][spot.Term_Index] = now + (c.badSpotSeconds or 3600)
		end
		local f = P.fails[sq.id] or { n = 0 }
		P.fails[sq.id] = f
		f.n = f.n + 1
		if f.n >= (c.failLimit or 3) then
			f.n, f.pausedUntil = 0, now + (c.failPauseSeconds or 1800)
			D.warn(string.format("parked: %s %s of %s at %s did not spawn %d times in a row; that squadron is tried again in %d minutes",
				sq.side, sq.dcsType, sq.name, cp.name, c.failLimit or 3, math.floor((c.failPauseSeconds or 1800) / 60)))
		end
		return nil
	end
	P.fails[sq.id] = nil
	st.list[#st.list + 1] = rec
	P.byName[rec.name] = rec
	P.stats.placed = P.stats.placed + 1
	S.touch()
	if RC.commander and RC.commander.requestPlan then
		RC.commander.requestPlan(enemyOf(sq.side)) -- a new OCA target
	end
	D.log(string.format("parked: %s %s of %s at %s (spot %s, %s)", sq.side, sq.dcsType, sq.name, cp.name,
		tostring(spot.Term_Index), kind))
	return rec
end

---------------------------------------------------------------------------
-- The check: take away what must go, then fill each side up to its limit.
---------------------------------------------------------------------------

local function stillValid(rec)
	local sq = S.squadrons[rec.sq]
	local cp = S.cps[rec.cp]
	if not sq or not cp then
		return false, "gone"
	end
	if sq.cp ~= rec.cp then
		return false, "the squadron moved"
	end
	if cp.owner ~= rec.side or sq.side ~= rec.side then
		return false, "the base changed hands"
	end
	return true
end

function P.tick()
	local c = cfg()
	if not c.enabled then
		return
	end
	local st = state()
	local now = clock()
	-- Wrecks clear after wreckHours (their spot is free again).
	for i = #st.list, 1, -1 do
		local rec = st.list[i]
		if rec.dead and now - (rec.deadAt or 0) >= c.wreckHours * 3600 then
			forget(rec)
			S.touch()
		end
	end
	-- Live ones that must go: invalid, or more parked than the squadron has on the ground
	-- (the newest go first).
	for i = #st.list, 1, -1 do
		local rec = st.list[i]
		if rec and not rec.dead then
			local ok, why = stillValid(rec)
			if not ok then
				remove(rec, why)
			else
				local sq = S.squadrons[rec.sq]
				if P.parkedOf(sq.id) > math.max(0, onGround(sq)) then
					remove(rec, "the squadron needs it for a flight")
				end
			end
		end
	end
	-- Fill up, at most placePerTick per side per check, blue and red taking turns. Each
	-- placement after the first waits placeGapSeconds, so every static is added in a frame
	-- of its own (owner's dcs.log 2026-12-02: 2 to 4 statics added in the frame of the other
	-- minute jobs, then ModelTimeQuantizer ANTIFREEZE); 0 = all now (old).
	local order = {}
	for _ = 1, c.placePerTick do
		order[#order + 1] = "blue"
		order[#order + 1] = "red"
	end
	local gap = c.placeGapSeconds or 0
	local full = {}
	local function fillFrom(i)
		while i <= #order do
			local side = order[i]
			i = i + 1
			if not full[side] then
				if P.placeOne(side) then
					if gap > 0 and i <= #order and timer and timer.scheduleFunction then
						timer.scheduleFunction(function()
							D.try("parked place", fillFrom, i)
							return nil
						end, nil, timer.getTime() + gap)
						return
					end
				else
					full[side] = true -- (nothing more to place for this side in this check)
				end
			end
		end
	end
	fillFrom(1)
end

-- One more parked aircraft for `side` if it has room and a candidate (bombers first;
-- among equals the emptier field, then id). Returns true if one was placed.
function P.placeOne(side)
	local c = cfg()
	if not c.enabled then
		return false
	end
	local limit = (c.limits[side] or 0) > 0 and c.limits[side] or math.huge -- (0: no campaign-wide cap)
	if countSide(side) >= limit then
		return false
	end
	local now = clock()
	local candidates = {}
	for _, sq in ipairs(S.squadronList) do
		if sq.side == side and eligible(sq, S.cps[sq.cp], now) then
			candidates[#candidates + 1] = { sq = sq, score = P.score(sq), field = onField(sq.cp) }
		end
	end
	table.sort(candidates, function(a, b)
		if a.score ~= b.score then
			return a.score > b.score
		end
		if a.field ~= b.field then
			return a.field < b.field
		end
		return a.sq.id < b.sq.id
	end)
	-- A field with no spot for a size has none for the next squadron of that size either
	-- (this look), and is looked at again after retrySeconds (0 = every check, old).
	local tried = {}
	local retry = c.retrySeconds or 0
	local t = D.now()
	for _, cand in ipairs(candidates) do
		local cp = S.cps[cand.sq.cp]
		local key = cp.id .. (large(cand.sq) and "|large" or "|small")
		if not tried[key] and not (retry > 0 and (P.retryAt[key] or -1e9) > t) then
			local spot = P.pickSpot(cp, cand.sq)
			if spot and place(cand.sq, cp, spot) then
				return true
			end
			if not spot then
				tried[key] = true
				if retry > 0 then
					P.retryAt[key] = t + retry
				end
			end
		end
	end
	return false
end

---------------------------------------------------------------------------
-- Destroyed (rc_events), valued (rc_stats), aimed at (rc_air OCA/aircraft)
---------------------------------------------------------------------------

-- A parked aircraft died. Returns the record the first time.
function P.markDead(name)
	local rec = P.byName[tostring(name)]
	if not rec or rec.dead then
		return nil
	end
	local c = cfg()
	local sq = S.squadrons[rec.sq]
	rec.dead = true
	rec.deadAt = clock()
	P.stats.destroyed = P.stats.destroyed + 1
	local cpName = S.cps[rec.cp] and S.cps[rec.cp].name or "?"
	-- Lost only if it really was on the ground (a flight could have taken it in the
	-- seconds before the check removed the static).
	if sq and onGround(sq) >= 1 then
		sq.owned = math.max(0, sq.owned - 1)
		sq.lost = (sq.lost or 0) + 1
	end
	local enemy = enemyOf(rec.side)
	local price = tonumber(sq and aircraftInfo(sq).price) or 0
	local reward = price * c.rewardShare
	if reward > 0 then
		S.budget[enemy] = (S.budget[enemy] or 0) + reward
		P.stats.reward[enemy] = P.stats.reward[enemy] + reward
		if RC.economy and RC.economy.window and RC.economy.window[enemy] then
			RC.economy.window[enemy].income = RC.economy.window[enemy].income + reward -- (the balance line)
		end
	end
	if RC.commander then
		if RC.commander.noteLoss then
			RC.commander.noteLoss(rec.side, rec.cp, 1) -- the base is under attack (defensive plan)
		end
		RC.commander.requestPlan()
	end
	if c.messages then
		pcall(trigger.action.outTextForCoalition, D.sideId(enemy), string.format(
			"Parked %s destroyed at %s. +%.0f budget.", rec.dcsType, cpName, reward), 15)
		pcall(trigger.action.outTextForCoalition, D.sideId(rec.side), string.format(
			"Our parked %s at %s was destroyed on the ground.", rec.dcsType, cpName), 15)
	end
	S.touch()
	D.log(string.format("parked: %s %s of %s destroyed at %s; %s +%.1f budget", rec.side, rec.dcsType,
		sq and sq.name or "?", cpName, enemy, reward))
	return rec
end

-- rc_stats: what a parked aircraft is worth to the player who destroys it.
function P.valueOf(name)
	local rec = P.byName[tostring(name)]
	local sq = rec and not rec.dead and S.squadrons[rec.sq]
	if not sq then
		return nil
	end
	local info = aircraftInfo(sq)
	local value = RC.stats and RC.stats.costOf and RC.stats.costOf(sq.dcsType, info.unitClass, "aircraft") or 0
	return { name = tostring(info.name or sq.dcsType) .. " (parked)", where = S.cps[rec.cp] and S.cps[rec.cp].name or sq.name,
		value = value, kind = "air", side = rec.side, pos = { x = rec.x, y = rec.y } }
end

-- rc_air: what an OCA/aircraft strike on base `cpId` aims at: the most valuable live
-- parked aircraft there (a MOOSE STATIC or GROUP), or nil (then the base itself).
function P.strikeTarget(cpId)
	local best, bestScore = nil, -math.huge
	for _, rec in ipairs(state().list) do
		local sq = S.squadrons[rec.sq]
		if not rec.dead and rec.cp == cpId and sq and P.score(sq) > bestScore then
			best, bestScore = rec, P.score(sq)
		end
	end
	if not best then
		return nil
	end
	if best.kind == "uncontrolled" then
		return GROUP and GROUP:FindByName("RC|PG|" .. best.id) or nil
	end
	return STATIC and STATIC:FindByName(best.name, false) or nil
end

function P.describe()
	local live, wrecks = { blue = 0, red = 0 }, 0
	for _, rec in ipairs(state().list) do
		if rec.dead then
			wrecks = wrecks + 1
		elseif live[rec.side] then
			live[rec.side] = live[rec.side] + 1
		end
	end
	return string.format("parked aircraft: blue %d, red %d, %d wrecks; %d placed, %d removed, %d destroyed (reward blue %.0f, red %.0f)",
		live.blue, live.red, wrecks, P.stats.placed, P.stats.removed,
		P.stats.destroyed, P.stats.reward.blue, P.stats.reward.red)
end

---------------------------------------------------------------------------
-- Start: put back what the save had, then check every checkSeconds.
---------------------------------------------------------------------------

function P.restore()
	local st = state()
	local now = clock()
	P.byName = {}
	local saved, keep = st.list, {}
	st.list = keep -- (parkedOf counts what is kept so far)
	for _, rec in ipairs(saved) do
		local sq, cp = S.squadrons[rec.sq], S.cps[rec.cp]
		local ok = sq and cp and rec.name and rec.x and rec.y
		if ok and rec.dead then
			ok = now - (rec.deadAt or 0) < cfg().wreckHours * 3600
		elseif ok then
			ok = stillValid(rec) and P.parkedOf(sq.id) < onGround(sq)
		end
		if ok then
			keep[#keep + 1] = rec
			if spawn(rec, sq, cp) then
				P.byName[rec.name] = rec
				if rec.dead then
					P.stats.wrecks = P.stats.wrecks + 1
				else
					P.stats.restored = P.stats.restored + 1
				end
			else
				keep[#keep] = nil
			end
		end
	end
	st.list = keep
end

function P.start()
	local c = cfg()
	if not c.enabled then
		return
	end
	D.try("parked restore", P.restore)
	D.every("parked", c.checkSeconds, function()
		P.tick()
	end, c.firstCheckSeconds)
	D.log(string.format("parked: on (%s, per field blue %d red %d, campaign-wide blue %s red %s); %d back from the save, %d wrecks",
		c.kind, c.maxPerAirfield.blue or 0, c.maxPerAirfield.red or 0,
		(c.limits.blue or 0) > 0 and tostring(c.limits.blue) or "no cap", (c.limits.red or 0) > 0 and tostring(c.limits.red) or "no cap",
		P.stats.restored, P.stats.wrecks))
end
