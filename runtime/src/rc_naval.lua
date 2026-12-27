-- rc_naval: carriers and LHAs steam a recovery racetrack around their station
-- instead of sitting still (owner: "move with at least a long straight for landing";
-- 2026-11-28: "more reasonable recovery legs and make sure it doesn't run aground";
-- "the Tarawa closer to the front line and movable with the map marks").
--
-- The racetrack is centred on the ship's station: a recovery leg into the wind for
-- naval.recoveryMinutes, at the speed that gives windOverDeckKts of wind over the
-- deck, then back downwind to the start of the leg, and again. The wind is read at
-- the start of every recovery leg, so the track turns with it. Every track is checked
-- for deep water (land.getSurfaceType WATER: not shallow water, not land) every
-- sampleStep along it, `clearance` either side of it and around its ends; a track that
-- fails is turned up to 30 degrees or shortened, and with none clear the ship holds.
--
-- The station is where the .miz put the ship (the converter places the LHA near the
-- front, converter/naval.py). An LHA's station moves with an F10 map mark: "lha" (or
-- "tarawa") in a coalition mark sends the side's LHA there over a clear straight track;
-- the station is saved, so after a restart the LHA sails back to it from its .miz place.
--
-- Raw DCS: atmosphere.getWind, land.getSurfaceType, Unit.getByName, getGroup,
-- controller:setTask with a ship route. Carrier legs have run in DCS (the older,
-- fixed-length legs); the racetrack, the clearance checks and the LHA mark have not.
-- Cost: one position read per carrier every naval.checkSeconds.

RC.naval = {}
local N = RC.naval
local D = RC.dcs
local S = RC.state
local T = RC.theater

local KTS = 0.514444 -- m/s per knot

N.ships = {} -- control point id -> { station, phase, leg = { from, dest, since, kts }, heading, stations, held }
N.stats = { legs = 0, blocked = 0, escorts = 0, moves = 0 }
N.lastMove = {} -- side -> mission time of the last LHA move by mark

local function cfg()
	return RC.config.naval
end

-- Saved LHA stations (map marks): cp id -> { x, y }.
local function savedStations()
	S.naval = S.naval or {}
	S.naval.stations = S.naval.stations or {}
	return S.naval.stations
end

local function deep(p)
	if not (land and land.getSurfaceType and land.SurfaceType) then
		return true
	end
	local ok, surface = pcall(land.getSurfaceType, { x = p.x, y = p.y })
	return ok and (surface == land.SurfaceType.WATER)
end
N.deep = deep

-- Deep water all around `p` at `radius` (8 points) and at `p` itself.
local function roomAt(p, radius)
	if not deep(p) then
		return false
	end
	for i = 0, 7 do
		local a = i * math.pi / 4
		if not deep({ x = p.x + math.cos(a) * radius, y = p.y + math.sin(a) * radius }) then
			return false
		end
	end
	return true
end
N.roomAt = roomAt

-- A track a ship can steam: deep water along it every sampleStep, and `clearance`
-- either side of it once clear of its start (a ship at a station close to the shore
-- can still sail away from it), and room to turn at its end.
function N.clearTrack(from, to, clearance)
	local c = cfg()
	clearance = clearance or c.clearance
	local length = T.distance(from, to)
	if length < 1 then
		return deep(to)
	end
	local ux, uy = (to.x - from.x) / length, (to.y - from.y) / length
	local steps = math.max(2, math.ceil(length / c.sampleStep))
	for i = 1, steps do
		local d = length * i / steps
		local p = { x = from.x + ux * d, y = from.y + uy * d }
		if not deep(p) then
			return false
		end
		if d > clearance then
			if not deep({ x = p.x - uy * clearance, y = p.y + ux * clearance })
				or not deep({ x = p.x + uy * clearance, y = p.y - ux * clearance }) then
				return false
			end
		end
	end
	return roomAt(to, clearance)
end

-- Wind at the deck: heading the ship steers to have it on the bow (radians, DCS x =
-- north, y(z) = east) and its speed in knots; nil without wind.
local function wind(pos)
	if atmosphere and atmosphere.getWind then
		local ok, w = pcall(atmosphere.getWind, { x = pos.x, y = 20, z = pos.y })
		if ok and w then
			local speed = math.sqrt(w.x * w.x + w.z * w.z)
			if speed > 0.5 then
				return math.atan2(-w.z, -w.x), speed / KTS -- getWind is where the air moves TO
			end
		end
	end
	return nil, 0
end

-- Ship speed (knots) on the recovery leg: wind over the deck at windOverDeckKts.
function N.recoveryKts(windKts)
	local c = cfg()
	return math.max(c.minKts, math.min(c.maxKts, c.windOverDeckKts - (windKts or 0)))
end

local function liveGroup(cp)
	local name = cp.src.mooseWarehouse
	if not name then
		return nil
	end
	local ok, unit = pcall(Unit.getByName, name)
	if not (ok and unit and unit:isExist()) then
		return nil
	end
	local p = unit:getPoint()
	return unit:getGroup(), { x = p.x, y = p.z }
end
N.liveGroup = liveGroup

local function sail(group, from, to, kts)
	local controller = group:getController()
	local speed = kts * KTS
	local function point(p)
		return { x = p.x, y = p.y, type = "Turning Point", action = "Turning Point", speed = speed, ETA = 0,
			ETA_locked = false, speed_locked = true, alt = 0 }
	end
	return (D.try("carrier route", controller.setTask, controller,
		{ id = "Mission", params = { route = { points = { point(from), point(to) } } } }))
end

-- The other ship groups of the carrier's own objective (its escort is a separate
-- group in Retribution, so a route given to the carrier does not move it; first
-- long DCS run: "the escort ships don't follow").
-- Returns a list of { group = DCS group, pos = lead position, name = group name }.
function N.escorts(cp, carrierGroup)
	local carrierName = carrierGroup:getName()
	local list = {}
	for _, objective in ipairs(S.objectiveList) do
		if objective.cp == cp.id and objective.src.isControlPoint then
			for _, g in ipairs(objective.groups) do
				if g.name and g.name ~= carrierName then
					local ok, group = pcall(Group.getByName, g.name)
					if ok and group and group:isExist() then
						local units = group:getUnits()
						local lead = units and units[1]
						if lead then
							local p = lead:getPoint()
							list[#list + 1] = { group = group, pos = { x = p.x, y = p.z }, name = g.name }
						end
					end
				end
			end
		end
	end
	return list
end

-- Sends the escorts on the same leg, each keeping the station it had at the start;
-- an escort whose own track is not clear closes up on the carrier's.
local function sailEscorts(cp, ship, group, pos, dest, kts)
	ship.stations = ship.stations or {}
	local moved = 0
	for _, e in ipairs(N.escorts(cp, group)) do
		local station = ship.stations[e.name]
		if not station then
			station = { x = e.pos.x - pos.x, y = e.pos.y - pos.y }
			ship.stations[e.name] = station
		end
		local to = { x = dest.x + station.x, y = dest.y + station.y }
		if not N.clearTrack(e.pos, to, cfg().clearance * 0.5) then
			to = dest -- its own track runs into shallows: follow the carrier's
		end
		-- A little faster than the carrier, so a ship that fell behind catches up.
		if sail(e.group, e.pos, to, kts * cfg().escortSpeedFactor) then
			moved = moved + 1
		end
	end
	N.stats.escorts = moved
	return moved
end

local function startLeg(cp, ship, group, pos, dest, kts, phase)
	if not sail(group, pos, dest, kts) then
		return false
	end
	ship.leg = { from = { x = pos.x, y = pos.y }, dest = dest, since = D.now(), kts = kts }
	ship.phase = phase
	ship.held = nil
	N.stats.legs = N.stats.legs + 1
	sailEscorts(cp, ship, group, pos, dest, kts)
	return true
end

-- The racetrack through the station for the wind now: { start, finish, heading, kts }
-- or nil when no clear one fits.
function N.racetrack(ship, pos)
	local c = cfg()
	local base, windKts = wind(ship.station)
	base = base or ship.heading or 0
	local kts = N.recoveryKts(windKts)
	local full = c.recoveryMinutes * 60 * kts * KTS
	-- Full clearance first; half of it for a station close to the shore.
	for _, room in ipairs({ c.clearance, c.clearance * 0.5 }) do
		for _, share in ipairs({ 1, 0.7, 0.5 }) do
			local length = full * share
			for _, turn in ipairs({ 0, 10, -10, 20, -20, 30, -30 }) do
				local h = base + math.rad(turn)
				local dx, dy = math.cos(h) * length / 2, math.sin(h) * length / 2
				local start = { x = ship.station.x - dx, y = ship.station.y - dy }
				local finish = { x = ship.station.x + dx, y = ship.station.y + dy }
				if N.clearTrack(start, finish, room) and roomAt(start, room) then
					return { start = start, finish = finish, heading = h, kts = kts, length = length, turn = turn, room = room }
				end
			end
		end
	end
	return nil
end

-- The next leg for one ship. Phases: "transit" (to the station), "toStart" (to the
-- start of the recovery leg), "recovery" (into the wind), "return" (downwind to the
-- start). Returns true if it is under way.
function N.newLeg(cp, ship, group, pos)
	local c = cfg()
	if T.distance(pos, ship.station) > c.stationRadius then
		-- Far from the station (an LHA sent by map mark, or back at its .miz place after a restart).
		if N.clearTrack(pos, ship.station) and startLeg(cp, ship, group, pos, ship.station, c.transitKts, "transit") then
			D.log(string.format("naval: %s sails to its station, %.0f km at %.0f knots", cp.name,
				T.distance(pos, ship.station) / 1000, c.transitKts))
			return true
		end
	end
	local track = N.racetrack(ship, pos)
	if not track then
		N.stats.blocked = N.stats.blocked + 1
		if not ship.held then
			ship.held = true
			D.log("naval: " .. cp.name .. " holds at its station (no clear recovery track there)")
		end
		return false
	end
	ship.heading = track.heading
	if ship.phase == "recovery" or ship.phase == "toStart" and T.distance(pos, track.start) > c.arriveRadius then
		-- After a recovery leg, or still short of the start: back to the start, downwind.
		if N.clearTrack(pos, track.start) then
			return startLeg(cp, ship, group, pos, track.start, c.returnKts, ship.phase == "recovery" and "return" or "toStart")
		end
	end
	if T.distance(pos, track.start) <= c.arriveRadius * 2 or ship.phase == "return" then
		if N.clearTrack(pos, track.finish) and startLeg(cp, ship, group, pos, track.finish, track.kts, "recovery") then
			D.log(string.format("naval: %s recovery leg %03d for %.0f km at %.0f knots", cp.name,
				math.floor(math.deg(track.heading) % 360 + 0.5), track.length / 1000, track.kts))
			return true
		end
	end
	-- Anywhere else: to the start of the leg first.
	if N.clearTrack(pos, track.start) then
		return startLeg(cp, ship, group, pos, track.start, c.returnKts, "toStart")
	end
	if N.clearTrack(pos, ship.station) then
		return startLeg(cp, ship, group, pos, ship.station, c.returnKts, "transit")
	end
	N.stats.blocked = N.stats.blocked + 1
	return false
end

local function shipOf(cp, pos)
	local ship = N.ships[cp.id]
	if not ship then
		local saved = savedStations()[cp.id]
		ship = { station = saved and { x = saved.x, y = saved.y } or { x = pos.x, y = pos.y } }
		N.ships[cp.id] = ship
	end
	return ship
end

function N.tick()
	local c = cfg()
	for _, cp in ipairs(S.cpList) do
		if (cp.type == "carrier" or cp.type == "lha") and cp.owner ~= "neutral" then
			local group, pos = liveGroup(cp)
			if group and pos then
				local ship = shipOf(cp, pos)
				local leg = ship.leg
				local due = not leg or T.distance(pos, leg.dest) <= c.arriveRadius or D.now() - leg.since >= c.legTimeout
				if due then
					N.newLeg(cp, ship, group, pos)
				end
			end
		end
	end
end

---------------------------------------------------------------------------
-- LHA station by map mark: "lha" / "tarawa"
---------------------------------------------------------------------------

function N.lhaOf(side)
	for _, cp in ipairs(S.cpList) do
		if cp.type == "lha" and cp.owner == side then
			return cp
		end
	end
	return nil
end

-- Moves `side`'s LHA station to `pos`. Returns the reply text and true when it sails.
function N.moveLha(side, pos)
	local c = cfg()
	local lc = c.lhaMarks or {}
	if not lc.enabled then
		return "Moving the LHA by map mark is switched off on this server.", false
	end
	local cp = N.lhaOf(side)
	if not cp then
		return "Your side has no LHA.", false
	end
	local group, at = liveGroup(cp)
	if not group then
		return cp.name .. " is not afloat.", false
	end
	local last = N.lastMove[side]
	if last and D.now() - last < lc.cooldownSeconds then
		return string.format("%s was moved %d min ago; it can be moved again in %d min.", cp.name,
			math.floor((D.now() - last) / 60), math.ceil((lc.cooldownSeconds - (D.now() - last)) / 60)), false
	end
	local km = T.distance(at, pos) / 1000
	if km > lc.maxKm then
		return string.format("That mark is %.0f km from %s; it moves at most %d km at a time.", km, cp.name, lc.maxKm), false
	end
	if not roomAt(pos, c.clearance) then
		return "Not enough deep water at that mark for " .. cp.name .. " (it needs " .. math.floor(c.clearance / 1000 + 0.5)
			.. " km of open sea around it).", false
	end
	if not N.clearTrack(at, pos) then
		return "Land or shallows lie between " .. cp.name .. " and that mark: put the mark where it can steam straight to.", false
	end
	local ship = shipOf(cp, at)
	ship.station = { x = pos.x, y = pos.y }
	savedStations()[cp.id] = { x = pos.x, y = pos.y }
	S.touch()
	N.lastMove[side] = D.now()
	N.stats.moves = N.stats.moves + 1
	ship.leg, ship.phase = nil, nil
	N.newLeg(cp, ship, group, at)
	D.log(string.format("naval: %s station moved by map mark, %.0f km", cp.name, km))
	return string.format("%s sails to your mark: %.0f km, about %d min at %d knots. It steams its recovery track there.",
		cp.name, km, math.ceil(km * 1000 / (c.transitKts * KTS) / 60), c.transitKts), true
end

local function markLha(ctx)
	if ctx.args[1] == "help" then
		return "lha: your LHA sails to this mark and keeps station there (deep water, a clear straight track)."
	end
	local text = N.moveLha(ctx.side, ctx.pos)
	return text
end

-- Campaign > Ships: the side's carriers and LHA, and its cargo ships at sea.
function N.describe(side)
	local lines = { "Ships" }
	local phases = { transit = "to its station", toStart = "to the start of the recovery leg", recovery = "recovery leg into the wind",
		["return"] = "back downwind" }
	for _, cp in ipairs(S.cpList) do
		if (cp.type == "carrier" or cp.type == "lha") and cp.owner == side then
			local _, pos = liveGroup(cp)
			local ship = N.ships[cp.id]
			if not pos then
				lines[#lines + 1] = cp.name .. ": sunk or not afloat"
			elseif ship and ship.leg then
				local hdg = math.deg(math.atan2(ship.leg.dest.y - pos.y, ship.leg.dest.x - pos.x)) % 360
				lines[#lines + 1] = string.format("%s: %s, heading %03d at %d knots, %.0f km from its station%s", cp.name,
					phases[ship.phase] or "under way", math.floor(hdg + 0.5), math.floor(ship.leg.kts + 0.5),
					T.distance(pos, ship.station) / 1000, (cp.type == "lha") and " (map mark \"lha\" moves it)" or "")
			else
				lines[#lines + 1] = cp.name .. ": holding" .. ((cp.type == "lha") and " (map mark \"lha\" moves it)" or "")
			end
		end
	end
	if RC.shipping and RC.shipping.describe then
		for _, line in ipairs(RC.shipping.describe(side)) do
			lines[#lines + 1] = line
		end
	end
	if #lines == 1 then
		lines[2] = "No ships."
	end
	return table.concat(lines, "\n")
end

function N.start()
	if RC.marks then
		RC.marks.register("lha", markLha)
		RC.marks.register("tarawa", markLha)
		RC.marks.addHelp("Ships", "lha", "your LHA sails to this mark and keeps station there (deep water, clear track)")
	end
	-- (Campaign > Ships is added by rc_players.finishMenus, after the Support menu.)
	if not cfg().enabled then
		D.log("naval: carriers stay where they are (switched off in the config)")
		return
	end
	D.try("naval", N.tick)
	D.every("naval", cfg().checkSeconds, N.tick)
end
