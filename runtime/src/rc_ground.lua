-- rc_ground: the ground war (plan.md sections 8.4, 8.6, 10.4 and 11).
--   front position   theater/frontline.py:191 (strength ratio along the route)
--   formations       combined-arms line per front, sized by stance
--                    (ai_ground_planner.py group sizes); each side fights from a
--                    stand-off line short of the enemy, it never drives through
--   fire support     artillery behind the line fires at the enemy line
--   reinforcements   groups drive up the road from the base while it has reserves
--   roadblocks       placed by each side on its own supply road, differently each time
--   breakthrough     when the enemy line is gone, an attacking side steps forward
--                    along the road, finally into the enemy base (capture)
--   convoys          bought vehicles travel by road from a rear base; the enemy
--                    commander interdicts them
--   battle impact    sim/missionresultsprocessor.py:208, each side by its own stance
--   capture          triggergenerator.py:183 (3000 m rule) and ControlPoint.capture
--   infantry         mechanised squads (flotgenerator.py:809 puts a squad with every
--                    IFV/APC group): the squad rides in its carrier group, gets out
--                    near where the carrier was sent, advances on foot, and is picked
--                    up again when its side falls back (see "Mechanised squads")
--
-- Front focus (rc_frontfocus): fronts away from players are thin, the one players
-- fight at is filled by reinforcements; frontCaps, lateralFor and the spawn points ask it.
-- Cost: the live pass every ground.liveSeconds over the live groups (a few dozen),
-- worked through in slices of ground.liveSlice.budgetMs (see "Live pass in slices"),
-- the capture check every ground.captureCheckSeconds, the front cycle once per turn.

RC.ground = {}
local G = RC.ground
local D = RC.dcs
local S = RC.state
local T = RC.theater

G.random = math.random
G.groups = {} -- live front groups: name -> { cp = id, enemy = id, side = , units = { [unitName] = variant } }
G.unitGroup = {} -- unit name -> group name
G.casualties = {} -- "cpId|enemyId" -> that side's losses on that front since the last front cycle
G.serial = 0
G.stats = { spawned = 0, lost = 0, captures = 0 }


---------------------------------------------------------------------------
-- Front geometry
---------------------------------------------------------------------------

-- Polyline between two bases: the campaign's supply route if there is one, with its
-- ends snapped to the two bases as frontline.py does ("Snap the beginning and end
-- points to the CPs rather than the convoy waypoints, which are on roads"). A route
-- drawn the reference way ends on the road a few km outside each base (the campaign
-- maker's roads: 3.5 km); unsnapped, every front, roadblock and motorpool distance
-- measured along it from the base was that much farther out than Retribution's.
-- `road` = true: the route as driven, unsnapped (convoy paths, and where reinforcements
-- join the road: 600 m along it, not 600 m from the airfield's centre).
local function routeBetween(a, b, road)
	local routeId = a.routes[b.id]
	local route = routeId and S.data.network.routes[routeId]
	if route and #route.points >= 2 then
		local src = road and G.roadPoints[routeId] or route.points -- (G.checkRoads)
		local reverse = T.distance(src[1], a.pos) > T.distance(src[#src], a.pos)
		local points = {}
		for i = 1, #src do
			points[i] = reverse and src[#src + 1 - i] or src[i]
		end
		if not road then
			points[1], points[#points] = a.pos, b.pos
		end
		return points
	end
	return { a.pos, b.pos }
end

local function pointAlong(points, distance)
	for i = 1, #points - 1 do
		local a, b = points[i], points[i + 1]
		local length = T.distance(a, b)
		if distance <= length or i == #points - 1 then
			local t = (length > 0) and math.min(1, distance / length) or 0
			local heading = math.atan2(b.y - a.y, b.x - a.x) -- radians, 0 = north (x), clockwise to east (y)
			return { x = a.x + (b.x - a.x) * t, y = a.y + (b.y - a.y) * t }, heading
		end
		distance = distance - length
	end
	return points[#points], 0
end

local function alongDistance(route, p)
	local best, bestAlong, walked = math.huge, 0, 0
	for i = 1, #route - 1 do
		local a, b = route[i], route[i + 1]
		local dx, dy = b.x - a.x, b.y - a.y
		local len = math.sqrt(dx * dx + dy * dy)
		local t = (len > 0) and math.max(0, math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / (len * len))) or 0
		local d = T.distance(p, { x = a.x + dx * t, y = a.y + dy * t })
		if d < best then
			best, bestAlong = d, walked + t * len
		end
		walked = walked + len
	end
	return bestAlong
end

local function routeLength(points)
	local total = 0
	for i = 1, #points - 1 do
		total = total + T.distance(points[i], points[i + 1])
	end
	return total
end

-- Smoothed heading of a route at `distance` along it (owner, 2026-12-01: "fix the
-- supply lines snapping directions"). The heading of the one segment the point fell
-- on flipped the whole line, its formations and every stand point the moment the line
-- crossed a bend of the road. Now: the direction from `window` m before to `window` m
-- after the point along the route, blended `axisBlend` toward the straight direction
-- from the route's first to its last point. Turns smoothly as the line moves.
function G.routeHeading(points, distance)
	local cfg = RC.config.ground.routing or {}
	local _, segment = pointAlong(points, distance)
	if cfg.enabled == false or #points < 2 then
		return segment
	end
	local window = cfg.window or 2500
	local length = routeLength(points)
	local a = pointAlong(points, math.max(0, distance - window))
	local b = pointAlong(points, math.min(length, distance + window))
	local vx, vy = b.x - a.x, b.y - a.y
	local norm = math.sqrt(vx * vx + vy * vy)
	if norm < 1 then
		vx, vy, norm = math.cos(segment), math.sin(segment), 1
	end
	vx, vy = vx / norm, vy / norm
	local first, last = points[1], points[#points]
	local cx, cy = last.x - first.x, last.y - first.y
	local cn = math.sqrt(cx * cx + cy * cy)
	local blend = cfg.axisBlend or 0
	if cn >= 1 and blend > 0 then
		vx, vy = vx * (1 - blend) + cx / cn * blend, vy * (1 - blend) + cy / cn * blend
	end
	if vx * vx + vy * vy < 1e-6 then
		return segment
	end
	return math.atan2(vy, vx)
end

-- The route between two bases, how far along it the front stands, and its length.
-- frontline.py: a's share = a.strength / (a.strength + b.strength), kept
-- FRONTLINE_MIN_CP_DISTANCE away from both bases.
local function frontAlong(a, b)
	local points = routeBetween(a, b)
	local length = routeLength(points)
	local sum = (a.strength or 0) + (b.strength or 0)
	local share = (sum > 0) and (a.strength / sum) or 0.5
	local minDistance = S.data.rules.frontlineMinCpDistance or 5000
	local distance = share * length
	if length > 2 * minDistance then
		distance = math.max(minDistance, math.min(length - minDistance, distance))
	else
		distance = length / 2
	end
	return points, distance, length
end

-- Position of the front between `a` and `b`, and the (smoothed) heading from a toward b.
function G.frontPosition(a, b)
	local points, distance = frontAlong(a, b)
	local p = pointAlong(points, distance)
	return p, G.routeHeading(points, distance)
end

---------------------------------------------------------------------------
-- Live ground groups. kind: "front" (line units), "arty", "roadblock",
-- "reinforce" (driving up from the base, becomes "front"), "second" (the second wave
-- waiting behind the line, becomes "reinforce"), "convoy" (supply trucks).
---------------------------------------------------------------------------

local ADVANCE = { AGGRESSIVE = true, ELIMINATION = true, BREAKTHROUGH = true }

G.push = {} -- "cpId|enemyId" -> metres the attacker has pushed past the front this turn
G.nextReinforce = {} -- "cpId|enemyId" -> earliest time of the next reinforcement group
G.nextRoutine = {} -- cpId -> earliest time of the next routine supply convoy to that front base

local function offset(pos, heading, forward, right)
	return {
		x = pos.x + math.cos(heading) * forward - math.sin(heading) * right,
		y = pos.y + math.sin(heading) * forward + math.cos(heading) * right,
	}
end

local function waypoint(p, speed, action)
	return {
		x = p.x, y = p.y, type = "Turning Point", action = action or "Off Road", speed = speed,
		ETA = 0, ETA_locked = false, speed_locked = true,
	}
end

-- A copy of waypoint `wp` at `p`.
local function movedWaypoint(wp, p)
	local copy = {}
	for k, v in pairs(wp) do
		copy[k] = v
	end
	copy.x, copy.y = p.x, p.y
	return copy
end

local function rand(lo, hi)
	return lo + G.random() * (hi - lo)
end

local function frontKey(cp, enemy)
	return cp.id .. "|" .. enemy.id
end

-- The line a side fights from: the front point, moved by any push, as seen from `cp`.
-- Signed metres the line stands beyond its baseline, as seen from `cp` (saved).
local function shiftOf(cp, enemy)
	if cp.owner == "blue" then
		return S.frontShift[cp.id .. "|" .. enemy.id] or 0
	end
	return -(S.frontShift[enemy.id .. "|" .. cp.id] or 0)
end

local function addShift(cp, enemy, metres)
	local key = (cp.owner == "blue") and (cp.id .. "|" .. enemy.id) or (enemy.id .. "|" .. cp.id)
	local signed = (cp.owner == "blue") and metres or -metres
	S.frontShift[key] = (S.frontShift[key] or 0) + signed
	S.touch()
end

-- The line moves along the supply route (it went straight on from where it started
-- along the heading of the road segment there, and on a bending road it left the road,
-- into the sea or a lake where the road follows a coast or a river). `forward` is
-- metres along the route, kept between the two bases.
local function lineOf(cp, enemy)
	local forward = shiftOf(cp, enemy) + (G.push[frontKey(cp, enemy)] or 0) - (G.push[frontKey(enemy, cp)] or 0)
	if (RC.config.ground.routing or {}).enabled == false then
		local front, heading = G.frontPosition(cp, enemy)
		if forward ~= 0 then
			local limit = T.distance(front, enemy.pos)
			local back = T.distance(front, cp.pos)
			forward = math.max(-back, math.min(limit, forward))
			front = offset(front, heading, forward, 0)
		end
		return front, heading
	end
	local points, distance, length = frontAlong(cp, enemy)
	local at = math.max(0, math.min(length, distance + forward))
	return pointAlong(points, at), G.routeHeading(points, at)
end

-- Metres the line can still move toward the enemy base along the route from where
-- the baseline front stands (lineOf clamps `forward` there).
function G.forwardLimit(cp, enemy)
	if (RC.config.ground.routing or {}).enabled == false then
		local front = G.frontPosition(cp, enemy)
		return T.distance(front, enemy.pos)
	end
	local _, distance, length = frontAlong(cp, enemy)
	return length - distance
end
G.lineOf = lineOf

-- Where the line between two bases really is now (baseline + what units have gained).
function G.linePosition(cp, enemy)
	return lineOf(cp, enemy)
end

local function setOptions(name, kind)
	local alarm = RC.config.ground.alarm or {}
	D.setGroupOption(name, 0, 2) -- ROE: open fire
	D.setGroupOption(name, 9, alarm[kind] or alarm.line or 2) -- alarm state
	D.setGroupOption(name, 8, false) -- do not disperse under fire: hold the line
end

local function register(name, record)
	G.groups[name] = record
	for unitName in pairs(record.units) do
		G.unitGroup[unitName] = name
	end
end

-- Spawns `count` vehicles of `variant` in a line abreast at `start`, facing `heading`.
local function spawnGroup(side, variant, count, start, heading, points, record, drivable)
	local info = S.data.unitTypes.ground[variant]
	local countryId = S.countryId(side)
	if not info or not countryId or count < 1 then
		return nil
	end
	G.serial = G.serial + 1
	-- "Blue Tanks - Sochi-Adler front #12" (rc_names; RC|F|<side>|<n> with names off).
	-- Found through G.groups / G.unitGroup only, never by its name's shape.
	local name = RC.names and RC.names.ground(side, G.serial, record) or string.format("RC|F|%s|%d", side, G.serial)
	local units = {}
	record.units = {}
	-- Convoys stand in a column on their road, the leader in front (owner, 2026-11-26:
	-- a convoy laid out abreast, 45-70 m apart across the road, put its outer trucks
	-- in the buildings of the supply site it left, and they never got going).
	local column = (record.kind == "convoy" or record.kind == "repair" or record.kind == "attackconvoy"
		or record.kind == "artyconvoy") and #points >= 2
	local road
	if column then
		road = {}
		for k, wp in ipairs(points) do
			road[k] = { x = wp.x, y = wp.y }
		end
	end
	-- Never in the water (owner, 2026-12-01: a Germany front had tanks and IFVs in a
	-- harbour). The start, every vehicle laid out abreast from it (up to 140 m to the
	-- side, across a quay or a river bank) and the place it is sent to stop at.
	local wet = (RC.config.ground.routing or {}).enabled ~= false
	if wet then
		start = (G.landPoint(start))
		local last = points[#points]
		if last and not column then
			local dry = G.landPoint(last)
			if dry ~= last then
				points[#points] = movedWaypoint(last, dry)
			end
		end
		-- (no way for one of its legs: as far as it can go)
		local easy, bad = G.easyRoute(points)
		if not easy then
			G.stats.noWay = (G.stats.noWay or 0) + 1
			local part = {}
			for k = 1, bad do
				part[k] = points[k]
			end
			easy = G.easyRoute(part) or { points[1] }
		end
		points = easy
	end
	local gap = rand(18, 26)
	for i = 1, count do
		local spacing = (record.mix and not record.spread) and rand(8, 14) or rand(45, 70)
		local right = (i - (count + 1) / 2) * spacing
		local p = offset(start, heading, rand(-15, 15), right)
		if wet and not G.dry(p) then
			-- Wet: the other side of the start, then behind it, then the nearest land.
			local other = offset(start, heading, rand(-15, 15), -right)
			local behind = offset(start, heading, -math.abs(right) - 20, 0)
			p = (G.dry(other) and other) or (G.dry(behind) and behind) or (G.landPoint(p))
		end
		local unitHeading = heading
		if column then
			p, unitHeading = pointAlong(road, (count - i) * gap)
		end
		local slot = record.slots and record.slots[i] -- a site layout (rc_dress) gives fixed places
		if slot then
			p, unitHeading = { x = slot.x, y = slot.y }, slot.h
		end
		local unitName = name .. "|" .. i
		local unitVariant = record.mix and record.mix[(i - 1) % #record.mix + 1] or variant
		local unitInfo = S.data.unitTypes.ground[unitVariant] or info
		units[i] = {
			name = unitName, type = unitInfo.dcsType, x = p.x, y = p.y, heading = unitHeading,
			skill = RC.config.groundSkill, playerCanDrive = drivable ~= false,
		}
		record.units[unitName] = unitVariant
	end
	local ok = D.addGroup(countryId, Group.Category.GROUND, {
		name = name, task = "Ground Nothing", start_time = 0, visible = false, hidden = false,
		x = start.x, y = start.y, units = units, route = { points = points }, tasks = {},
	})
	if not ok then
		return nil
	end
	record.side = side
	record.slots = nil -- (positions only; not kept on the record)
	local last = record.routeLater or points[#points] -- (a deploy's route comes a frame later)
	record.dest = last and { x = last.x, y = last.y } or { x = start.x, y = start.y }
	register(name, record)
	setOptions(name, record.kind)
	G.stats.spawned = G.stats.spawned + count
	if not record.routeLater then
		G.noteWay(name, points)
	end
	if record.routeLater then
		if G.holdingRoutes then
			G.heldRoutes[#G.heldRoutes + 1] = name -- (until front focus has spread the line)
		else
			G.queueDeployRoute(name)
		end
	end
	return name
end

local reroute -- defined below; exported for rc_defense
G.waypoint = waypoint

function G.route(name, points)
	return reroute(name, points)
end

function reroute(name, points)
	local known = G.groups[name] and G.groups[name].noWay
	local aim = points[#points]
	if known and aim then
		if D.now() - known.at < (RC.config.ground.routing.noWaySeconds or 600) and T.distance(known, aim) < 500 then
			return false
		end
		G.groups[name].noWay = nil
	end
	local ok, group = pcall(Group.getByName, name)
	if not ok or not group or not group:isExist() then
		return false
	end
	-- Where it is sent to stop is on land; the waypoints before it may cross water
	-- (fords, bridges).
	local last = points[#points]
	if last and (RC.config.ground.routing or {}).enabled ~= false and G.groups[name] then
		local dry = G.landPoint(last)
		if dry ~= last then
			points[#points] = movedWaypoint(last, dry)
		end
	end
	local record = G.groups[name]
	local easy = G.easyRoute(points)
	if not easy then
		-- (asked again only after noWaySeconds, or for another place)
		G.stats.noWay = (G.stats.noWay or 0) + 1
		if record and last then
			record.noWay = { x = last.x, y = last.y, at = D.now() }
		end
		return false
	end
	points = easy
	local controller = group:getController()
	local ok2 = D.try("route " .. name, controller.setTask, controller,
		{ id = "Mission", params = { route = { points = points } } })
	G.stats.routesSent = (G.stats.routesSent or 0) + 1
	if ok2 and record and points[#points] then
		record.dest = { x = points[#points].x, y = points[#points].y } -- where it was last sent
		record.routeLater = nil -- (sent on already: its deploy route is not needed)
	end
	if ok2 then
		G.noteWay(name, points)
	end
	return ok2
end

local function leadPosition(name)
	local ok, group = pcall(Group.getByName, name)
	if ok and group and group:isExist() then
		local units = group:getUnits()
		if units and units[1] then
			local p = units[1]:getPoint()
			return { x = p.x, y = p.z }
		end
	end
	return nil
end

function G.groupPosition(name)
	return leadPosition(name)
end

---------------------------------------------------------------------------
-- Road-first movement (owner, 2026-12-01: "make the frontline ai prefer more roads
-- and open terrain for movement unless they get stuck or are in trouble ... make sure
-- the ai will still ford rivers").
--
-- A front group sent somewhere far enough drives off road to the nearest road, along
-- the roads (DCS "On Road": its road pathing, over bridges), and off road again only
-- for the last stretch, the way MOOSE's TaskGroundOnRoad does it. Straight off road
-- instead (the old way) when the leg is short, there is no road near either end, the
-- road way is far longer than the straight one, the group is in trouble (lost a
-- vehicle, or an enemy is close) or it got stuck on the road. A group stuck off road
-- tries the road. Only where it stops is kept on land: an off-road leg may still
-- cross a river where DCS lets vehicles ford it.
---------------------------------------------------------------------------

local function routingCfg()
	return RC.config.ground.routing or {}
end

-- Work that asks DCS for a road route, one job a frame (owner's dcs.log 2026-12-02:
-- 13 front groups searched their roads in the first frame of the mission, and a front
-- focus re-spread re-routed every line group of a side at once; each search is up to
-- 1.6 s on Syria). Jobs run in order, one per frame, from a timer of their own; `fn`
-- must check that its group is still there and still wants it. Without a timer (or
-- routing.spreadFrames = false) the job runs at once.
G.frameQueue = {}

local function runFrameQueue()
	local job = table.remove(G.frameQueue, 1)
	if job then
		D.try(job.kind .. " " .. tostring(job.label), job.fn)
	end
	if #G.frameQueue > 0 then
		return timer.getTime() + 0.001 -- (the next frame)
	end
	G.frameQueueRunning = false
	return nil
end

function G.nextFrame(kind, label, fn)
	if routingCfg().spreadFrames == false or not (timer and timer.scheduleFunction and timer.getTime) then
		return fn()
	end
	G.frameQueue[#G.frameQueue + 1] = { kind = kind, label = label, fn = fn }
	if not G.frameQueueRunning then
		G.frameQueueRunning = true
		timer.scheduleFunction(runFrameQueue, nil, timer.getTime() + 0.001)
	end
end

-- Road search counts since the last report, in the log every routing.logMinutes
-- (default 30; 0 = never). G.stats keeps the totals.
G.roadReported = { at = nil }

function G.roadReport(force)
	local minutes = routingCfg().logMinutes or 30
	local now = D.now()
	local r = G.roadReported
	if not force and (minutes <= 0 or (r.at and now - r.at < minutes * 60)) then
		return
	end
	if not r.at then
		r.at = now -- (the first report comes logMinutes after the start)
		if not force then
			return
		end
	end
	local st = G.stats
	local function since(key)
		return (st[key] or 0) - (r[key] or 0)
	end
	D.log(string.format("ground: roads in the last %.0f min: %d road searches (%d slow, %.0f ms in all), %d answered from the kept ones, %d road choices kept; %d legs by road, %d off road; %d routes sent, %d left as they were, %d land searches, %d without a way, longest off-road leg %.1f km",
		(now - r.at) / 60, since("roadSearches"), since("roadSlowSearches"), since("roadSearchMs"),
		since("roadPathsReused"), since("roadPicksKept"), since("roadLegs"), since("directLegs"),
		since("routesSent"), since("waysKept"), since("landSearches"), since("noWay"), (st.longestLeg or 0) / 1000))
	st.longestLeg = 0
	for _, key in ipairs({ "roadSearches", "roadSlowSearches", "roadSearchMs", "roadPathsReused", "roadPicksKept", "roadLegs", "directLegs",
		"routesSent", "waysKept", "landSearches", "noWay" }) do
		r[key] = st[key] or 0
	end
	r.at = now
end

local function moveLog(msg)
	(D.detail or D.log)(msg) -- (per-event detail where the quiet log is in)
end

local function roadNear(p, radius)
	if not (land and land.getClosestPointOnRoads) then
		return nil
	end
	local ok, rx, ry = pcall(land.getClosestPointOnRoads, "roads", p.x, p.y)
	if ok and rx and ry then
		local road = { x = rx, y = ry }
		if T.distance(road, p) <= radius then
			return road
		end
	end
	return nil
end

-- Length of the road way from a to b (land.findPathOnRoads), false when DCS finds
-- none, nil when the call is not there (the test stub).
--
-- DCS searches its road net for the way, and when there is none (an island, a cut road)
-- that takes seconds, all in one frame (owner's dcs.log 2026-12-02: two Peenemunde front
-- groups, 2365 ms and 2256 ms, one after the other). Roads do not move, so every answer
-- is kept (G.roadPaths): a later leg whose road ends both lie within routing.pathReuse m
-- of a known way takes its length plus the extra distance at the ends, and within
-- routing.failReuse m of a leg that had no road way it takes that answer (it drives off
-- road, as it would after the search). At most routing.pathCacheSize answers, the oldest
-- go first; 0 = no reuse (a search every time, as before). A search that takes
-- routing.slowSearchMs or more is named in the log.
G.roadPaths = {}

local function knownRoadLength(a, b, rc)
	local reuse, failReuse = rc.pathReuse or 1500, rc.failReuse or 3000
	for i = #G.roadPaths, 1, -1 do -- (newest first)
		local e = G.roadPaths[i]
		for _, ends in ipairs({ { e.a, e.b }, { e.b, e.a } }) do -- (either way along the road)
			local da, db = T.distance(ends[1], a), T.distance(ends[2], b)
			if e.length and da <= reuse and db <= reuse then
				return e.length + da + db
			elseif not e.length and da <= failReuse and db <= failReuse then
				return false
			end
		end
	end
	return nil
end

-- The search itself: the length, or false.
function G.searchRoad(a, b)
	local rc = routingCfg()
	local keep = rc.pathCacheSize or 300
	-- (rc_frontfocus reads DCS's real clock where os is taken out)
	local clock = RC.frontfocus and RC.frontfocus.realTime or (os and os.clock) or nil
	local t0 = clock and clock() or nil
	local ok, path = pcall(land.findPathOnRoads, "roads", a.x, a.y, b.x, b.y)
	local total = false
	if ok and type(path) == "table" and #path >= 2 then
		total = 0
		for i = 1, #path - 1 do
			total = total + T.distance(path[i], path[i + 1])
		end
	end
	G.stats.roadSearches = (G.stats.roadSearches or 0) + 1
	if t0 then
		local took = ((clock() or t0) - t0) * 1000
		G.stats.roadSearchMs = (G.stats.roadSearchMs or 0) + took
		if took >= (rc.slowSearchMs or 250) then
			G.stats.roadSlowSearches = (G.stats.roadSlowSearches or 0) + 1
			D.log(string.format("ground: road search over %.1f km took %.0f ms (%s); kept for the next legs near it",
				T.distance(a, b) / 1000, took, total and "found" or "no road way"))
		end
	end
	if keep > 0 then
		G.roadPaths[#G.roadPaths + 1] = { a = { x = a.x, y = a.y }, b = { x = b.x, y = b.y }, length = total or nil }
		while #G.roadPaths > keep do
			table.remove(G.roadPaths, 1)
		end
	end
	return total, total and path or nil
end

local function roadLength(a, b)
	if not (land and land.findPathOnRoads) then
		return nil
	end
	local rc = routingCfg()
	if (rc.pathCacheSize or 300) > 0 then
		local known = knownRoadLength(a, b, rc)
		if known ~= nil then
			G.stats.roadPathsReused = (G.stats.roadPathsReused or 0) + 1
			return known
		end
	end
	return G.searchRoad(a, b)
end

---------------------------------------------------------------------------
-- The supply roads, checked once at the mission start (owner's dcs.log 2026-12-23: DCS
-- began to give up on searches as soon as two attack convoys left). A campaign draws a
-- supply route with a few points 20 to 40 km apart, not all of them on a road, and the
-- road nearest to one can be a piece that leads nowhere. Every point is put on a road,
-- each leg is searched once (one search a frame), and a point no road way reaches is
-- moved to another road near it or left out. Convoys and reinforcements drive the result.
---------------------------------------------------------------------------

G.roadPoints = {} -- route id -> its points on connected roads

-- Other roads near `p`: the ones nearest to points around it, `p`'s own first.
local function roadsAround(p)
	local out = {}
	local function try(q)
		local r = roadNear(q, 4000)
		if not r or #out >= 5 then
			return
		end
		for _, o in ipairs(out) do
			if T.distance(o, r) < 200 then
				return
			end
		end
		out[#out + 1] = r
	end
	try(p)
	for _, radius in ipairs({ 800, 2000 }) do
		for k = 0, 5 do
			local a = k * math.pi / 3
			try({ x = p.x + math.cos(a) * radius, y = p.y + math.sin(a) * radius })
		end
	end
	return out
end

function G.checkRoads()
	local rc = routingCfg()
	if rc.enabled == false or rc.checkRoads == false or not (land and land.findPathOnRoads and land.getClosestPointOnRoads) then
		return
	end
	local ids = {}
	for id, route in pairs(S.data.network.routes) do
		if route.kind == "road" and #route.points >= 2 then
			ids[#ids + 1] = id
		end
	end
	table.sort(ids)
	local st = { roads = #ids, moved = 0, left = 0, broken = 0, searches = 0 }
	local step
	local function nameOf(id)
		local r = S.data.network.routes[id]
		local a, b = S.cps[r.from], S.cps[r.to]
		return (a and a.name or "?") .. " - " .. (b and b.name or "?")
	end
	local at, src, out, i, tries, whole = 0, nil, nil, 2, nil, true
	local function nextRoad()
		at = at + 1
		local id = ids[at]
		if not id then
			D.log(string.format("ground: %d supply roads checked with %d searches: %d points moved to a connected road, %d left out, %d roads with a gap",
				st.roads, st.searches, st.moved, st.left, st.broken))
			return
		end
		src, i, tries, whole = S.data.network.routes[id].points, 2, nil, true
		out = { (roadNear(src[1], 4000) or src[1]) }
		G.nextFrame("road check", id, step)
	end
	step = function()
		local id = ids[at]
		-- The pairs to try for this leg: the two nearest roads, then others near the
		-- first point (only at the start of a road: later it is joined already), then others
		-- near the second.
		if not tries then
			tries = { at = 1 }
			local starts = (#out == 1) and roadsAround(src[1]) or { out[#out] }
			local ends = roadsAround(src[i])
			if #starts == 0 then
				starts = { out[#out] }
			end
			if #ends == 0 then
				ends = { src[i] }
			end
			for k = 1, math.max(#starts, #ends) do
				if starts[k] and k > 1 then
					tries[#tries + 1] = { starts[k], ends[1] }
				end
				if ends[k] then
					tries[#tries + 1] = { starts[1], ends[k] }
				end
			end
		end
		local pair = tries[tries.at]
		if pair and tries.at <= (rc.checkTries or 6) then
			st.searches = st.searches + 1
			tries.at = tries.at + 1
			if G.searchRoad(pair[1], pair[2]) then
				if tries.at > 2 then
					st.moved = st.moved + 1
				end
				out[#out] = pair[1]
				out[#out + 1] = pair[2]
				i, tries = i + 1, nil
			end
		elseif i < #src then
			st.left = st.left + 1
			i, tries = i + 1, nil -- (the next point from the last one that is joined)
		else
			whole = false
			out[#out + 1] = roadNear(src[i], 4000) or src[i]
			i = i + 1
		end
		if i <= #src then
			G.nextFrame("road check", id, step)
			return
		end
		G.roadPoints[id] = out
		if not whole then
			st.broken = st.broken + 1
			D.log("ground: DCS finds no road way all along the supply road " .. nameOf(id) .. "; vehicles may stop on it")
		end
		nextRoad()
	end
	nextRoad()
end

-- "road" or "direct": how this group moves now. `straight`: the leg's straight length;
-- trouble sends a group straight on only for a leg of routing.troubleMaxLeg or less
-- (owner, 2026-12-27: groups from a motorpool drove straight across country to the front
-- and stuck in trees and buildings; one hit or one enemy aircraft overhead had sent them
-- off road for all of the 10 km left).
function G.moveMode(record, straight)
	local now = D.now()
	if not record then
		return "road"
	end
	if (record.roadUntil or 0) > now then
		return "road" -- (stuck off road: tries the road even in trouble)
	end
	if (record.directUntil or 0) > now then
		return "direct"
	end
	if (record.troubleUntil or 0) > now then
		local most = routingCfg().troubleMaxLeg or 4000
		if straight and most > 0 and straight > most then
			return "road" -- (too far to fight its way there cross-country)
		end
		return "direct"
	end
	return "road"
end

---------------------------------------------------------------------------
-- Which orders DCS finds no way for (owner's dcs.log 2026-12-23: 181 times "CREATING PATH
-- MAKES TOO LONG" in 50 minutes, and that line names no group). For the first
-- `logWaysMinutes` of a mission the log has, once a minute, the ground orders sent and the
-- groups that had not moved `stoodSeconds` after theirs: DCS lets a group stand while it
-- looks for its way.
---------------------------------------------------------------------------

G.ways = {}
function G.noteWay(name, points)
	local rc = routingCfg()
	if (rc.logWaysMinutes or 0) * 60 < D.now() or #points < 2 then
		return
	end
	local off, longest, road, legs = 0, 0, 0, 0
	for i = 2, #points do
		local d = T.distance(points[i - 1], points[i])
		if points[i].action == "On Road" then
			road = road + d
		else
			off, longest, legs = off + d, math.max(longest, d), legs + 1
		end
	end
	G.ways[#G.ways + 1] = { name = name, at = D.now(), from = leadPosition(name) or { x = points[1].x, y = points[1].y },
		way = off + road, text = string.format("%s@%d off %dx%.1f road %.0f", name, D.now(), legs, longest / 1000, road / 1000) }
end

function G.logWays()
	local rc = routingCfg()
	local wait, now = rc.stoodSeconds or 50, D.now()
	local sent, stood, keep, last = {}, {}, {}, {}
	for _, w in ipairs(G.ways) do
		last[w.name] = w
	end
	for _, w in ipairs(G.ways) do
		if not w.logged then
			sent[#sent + 1], w.logged = w.text, true
		end
		if now - w.at < wait then
			keep[#keep + 1] = w
		elseif last[w.name] == w and w.way > 100 then
			local ok, group = pcall(Group.getByName, w.name)
			local unit = ok and group and group:isExist() and group:getUnits()[1]
			local p = unit and unit:getPoint()
			if p and T.distance({ x = p.x, y = p.z }, w.from) < (rc.stoodMeters or 20) then
				stood[#stood + 1] = string.format("%s@%d", w.name, w.at)
			end
		end
	end
	G.ways = keep
	if #sent > 0 then
		D.log("ways: sent " .. table.concat(sent, "; "))
	end
	if #stood > 0 then
		D.log(string.format("ways: still standing after %d s: %s", wait, table.concat(stood, "; ")))
	end
end

---------------------------------------------------------------------------
-- Ways DCS can find (owner, 2026-12-23: "start work on fixing the convoys").
--
-- DCS looks for a vehicle group's way between two waypoints one search at a time and
-- gives up after some 20 s ("CREATING PATH MAKES TOO LONG" in dcs.log). The owner's
-- log of 2026-12-23: 17 of them in 6.5 minutes, restarted on every live pass, while the
-- server fell from 67 to 42 fps with nobody flying. So every ground route goes through
-- G.easyRoute before DCS gets it: long or steep off-road legs become short legs over
-- ground vehicles can climb, a leg with no such way takes the road, and one without
-- either is not sent at all.
---------------------------------------------------------------------------

local function heightAt(x, y)
	local ok, h = pcall(land.getHeight, { x = x, y = y })
	return ok and tonumber(h) or 0
end

-- Metres of climb per metre a vehicle may meet between two samples; nil: a wall.
-- Returns the cost of driving from a to b (its length, more on slopes and fords), nil
-- when it is too steep. `h`: a height lookup.
local function stretchCost(ax, ay, bx, by, h, rc)
	local d = math.sqrt((bx - ax) ^ 2 + (by - ay) ^ 2)
	if d < 1 then
		return 0
	end
	local most = rc.maxSlope or 0.45
	local n = math.max(1, math.ceil(d / (rc.slopeStep or 125)))
	local cost, last = 0, h(ax, ay)
	local x, y = ax, ay
	for i = 1, n do
		local nx, ny = ax + (bx - ax) * i / n, ay + (by - ay) * i / n
		local nh = h(nx, ny)
		local slope = math.abs(nh - last) / (d / n)
		if slope > most then
			return nil
		end
		local wet = not G.dry({ x = nx, y = ny })
		cost = cost + d / n * (1 + 12 * slope * slope + (wet and (rc.fordCost or 8) or 0))
		x, y, last = nx, ny, nh
	end
	return cost
end

-- Points on the way from `from` to `to` (neither included), at most maxOffRoadLeg
-- apart, over ground vehicles can climb; nil when there is no such way. The straight
-- way if it can be driven, else a search (A*) on a grid of landStep m, up to a third of
-- the distance (at least 1.5 km) to either side.
function G.landWay(from, to)
	local rc = routingCfg()
	local most = rc.maxOffRoadLeg or 2000
	local d = T.distance(from, to)
	if not (land and land.getHeight) or d < 1 then
		return {}
	end
	local ux, uy = (to.x - from.x) / d, (to.y - from.y) / d
	local seen = {}
	local function h(x, y)
		local key = math.floor(x) .. "|" .. math.floor(y)
		local v = seen[key]
		if not v then
			v = heightAt(x, y)
			seen[key] = v
		end
		return v
	end
	local function spaced(points) -- (no leg longer than maxOffRoadLeg)
		local out, last = {}, from
		for i = 1, #points + 1 do
			local p = points[i] or to
			local gap = T.distance(last, p)
			local n = (most > 0) and math.ceil(gap / (most * 1.25)) or 1
			for k = 1, n - 1 do
				out[#out + 1] = { x = last.x + (p.x - last.x) * k / n, y = last.y + (p.y - last.y) * k / n }
			end
			if points[i] then
				out[#out + 1] = p
			end
			last = p
		end
		return out
	end
	local straight = stretchCost(from.x, from.y, to.x, to.y, h, rc)
	if straight and straight <= d * 1.5 then
		return spaced({})
	end
	G.stats.landSearches = (G.stats.landSearches or 0) + 1
	-- The grid: i along the way, j across it.
	local step = math.max(rc.landStep or 250, d / 48)
	local ni = math.max(1, math.floor(d / step + 0.5))
	local nj = math.min(16, math.ceil(math.max(1500, d / 3) / step))
	local di = d / ni
	local function at(i, j)
		return from.x + ux * di * i - uy * step * j, from.y + uy * di * i + ux * step * j
	end
	local width = 2 * nj + 1
	local function id(i, j)
		return (i + 2) * width + (j + nj)
	end
	local g, came, done, cells = {}, {}, {}, {}
	local heap, n = {}, 0
	local function put(f, i, j)
		n = n + 1
		local k = n
		heap[k] = { f, i, j }
		while k > 1 and heap[math.floor(k / 2)][1] > heap[k][1] do
			local up = math.floor(k / 2)
			heap[k], heap[up] = heap[up], heap[k]
			k = up
		end
	end
	local function take()
		local top = heap[1]
		heap[1], heap[n] = heap[n], nil
		n = n - 1
		local k = 1
		while true do
			local c = 2 * k
			if c > n then
				break
			end
			if c < n and heap[c + 1][1] < heap[c][1] then
				c = c + 1
			end
			if heap[k][1] <= heap[c][1] then
				break
			end
			heap[k], heap[c] = heap[c], heap[k]
			k = c
		end
		return top
	end
	local first, goal = id(0, 0), id(ni, 0)
	g[first], cells[first] = 0, { 0, 0 }
	put(d, 0, 0)
	while n > 0 do
		local top = take()
		local i, j = top[2], top[3]
		local here = id(i, j)
		if here == goal then
			break
		end
		if not done[here] then
			done[here] = true
			local x, y = at(i, j)
			for a = -1, 1 do
				for b = -1, 1 do
					local i2, j2 = i + a, j + b
					if (a ~= 0 or b ~= 0) and i2 >= -1 and i2 <= ni + 1 and math.abs(j2) <= nj then
						local there = id(i2, j2)
						if not done[there] then
							local x2, y2 = at(i2, j2)
							local cost = stretchCost(x, y, x2, y2, h, rc)
							if cost and (not g[there] or g[here] + cost < g[there]) then
								g[there], came[there], cells[there] = g[here] + cost, here, { i2, j2 }
								put(g[there] + math.sqrt((to.x - x2) ^ 2 + (to.y - y2) ^ 2), i2, j2)
							end
						end
					end
				end
			end
		end
	end
	if not g[goal] then
		G.stats.landNoWay = (G.stats.landNoWay or 0) + 1
		return nil
	end
	local way, node = {}, came[goal]
	while node and node ~= first do
		local x, y = at(cells[node][1], cells[node][2])
		table.insert(way, 1, { x = x, y = y })
		node = came[node]
	end
	-- Only the corners it needs: as far on as the straight stretch can be driven well.
	local out, last, i = {}, from, 1
	while i <= #way do
		local far = i
		for k = i + 1, #way + 1 do
			local p = way[k] or to
			local gap = T.distance(last, p)
			local cost = gap <= math.max(most, step * 1.5) and stretchCost(last.x, last.y, p.x, p.y, h, rc)
			if not cost or cost > gap * 1.5 then
				break
			end
			far = k
		end
		if far > #way then
			break
		end
		out[#out + 1] = way[far]
		last = way[far]
		i = far + 1
	end
	return spaced(out)
end

-- `points` (waypoints) as DCS can drive them, or nil and the number of the leg that has
-- no way. On the road: every waypoint of a road leg on a road, and a way over land to
-- the road and from it. Off the road: by G.landWay; no way there: by the road between.
function G.easyRoute(points)
	local rc = routingCfg()
	if rc.enabled == false or rc.easyWays == false or #points < 2 or not (land and land.getHeight) then
		return points
	end
	local near = rc.onRoadWithin or 150
	local reach = rc.roadReach or 5000
	local out = { points[1] }
	local function add(p, like, action)
		local last = out[#out]
		if #out > 1 and T.distance(last, p) < 20 then
			return
		end
		out[#out + 1] = waypoint(p, like.speed, action)
	end
	local function overLand(to, like) -- the points before `to`; false: no way
		local from = out[#out]
		if T.distance(from, to) < (rc.landMin or 400) then
			return true
		end
		local way = G.landWay(from, to)
		if not way then
			return false
		end
		for _, p in ipairs(way) do
			add(p, like, "Off Road")
		end
		return true
	end
	-- By the road from where it is to `to`; `out` is as before when that fails.
	local function byRoad(to, like)
		local size = #out
		local from = out[#out]
		local r1, r2 = roadNear(from, reach), roadNear(to, reach)
		if not r1 or not r2 then
			return false
		end
		if T.distance(from, r1) > near then
			if not overLand(r1, like) then
				return false
			end
			add(r1, like, "Off Road")
		end
		add(r2, like, "On Road")
		if T.distance(r2, to) > near and not overLand(to, like) then
			while #out > size do
				out[#out] = nil
			end
			return false
		end
		return true
	end
	for i = 2, #points do
		local wp = points[i]
		if wp.action == "On Road" then
			local from = out[#out]
			local r1, r2 = roadNear(from, reach), roadNear(wp, reach)
			if r1 and T.distance(from, r1) > near and T.distance(from, wp) > near then
				if not overLand(r1, wp) then
					return nil, i - 1
				end
				add(r1, wp, "Off Road")
			end
			if r2 and T.distance(r2, wp) > near then
				if i < #points then
					add(r2, wp, "On Road") -- (a waypoint on the way: the road beside it)
				else
					add(r2, wp, "On Road")
					if not overLand(wp, wp) then
						return nil, i - 1
					end
					out[#out + 1] = movedWaypoint(wp, wp)
					out[#out].action = "Off Road"
				end
			else
				out[#out + 1] = wp
			end
		else
			if not overLand(wp, wp) and not byRoad(wp, wp) then
				return nil, i - 1
			end
			out[#out + 1] = wp
		end
	end
	local before = points[1]
	for i = 2, #out do -- (for the log's report)
		if out[i].action ~= "On Road" then
			G.stats.longestLeg = math.max(G.stats.longestLeg or 0, T.distance(before, out[i]))
		end
		before = out[i]
	end
	return out
end

-- Is this group already on its way to about there? Sending a group again makes DCS look
-- for its whole way again, and an advancing line moved every group's place each minute.
-- A new place within keepMeters of the old one, or within keepShare of what is still to
-- drive, is left alone until it differs more.
function G.keepsWay(name, target)
	local rc = routingCfg()
	local record = G.groups[name]
	local keep = rc.keepMeters or 0
	if keep <= 0 or not record or not record.dest or record.routeLater then
		return false
	end
	local p = leadPosition(name)
	if not p then
		return false
	end
	local left, shift = T.distance(p, record.dest), T.distance(target, record.dest)
	if shift <= math.max(keep, (rc.keepShare or 0.25) * left) then
		G.stats.waysKept = (G.stats.waysKept or 0) + 1
		return true
	end
	return false
end

-- Waypoints from `from` to `to` (both included): by road when the rules above allow
-- it, else straight. `finalAction` is the formation of the last leg ("Rank" for the
-- line). Notes on `record` whether the road was used and where it goes.
function G.legPoints(from, to, speed, finalAction, record)
	local rc = routingCfg()
	if rc.enabled ~= false then
		to = (G.landPoint(to))
	end
	local points = { waypoint(from, speed, "Off Road") }
	local onRoad = false
	local straight = T.distance(from, to)
	if rc.enabled ~= false and rc.roadFirst ~= false and G.moveMode(record, straight) == "road"
		and straight >= (rc.minRoadLeg or 1500) then
		-- The roads it may use: within roadSearch m of both ends, and on a long leg up to
		-- longLegSearch share of it (at most roadReach m), as long as the off-road ends add
		-- up to less than longLegOffRoad of the straight way (owner, 2026-12-27: a place in
		-- the line 2 km from any road sent a group from its motorpool straight across 10 km
		-- of country, into trees and buildings).
		local search = rc.roadSearch or 1500
		if straight >= (rc.longLeg or 4000) then
			search = math.max(search, math.min(rc.roadReach or 5000, straight * (rc.longLegSearch or 0.35)))
		end
		local r1, r2 = roadNear(from, search), roadNear(to, search)
		local ends = (r1 and r2) and (T.distance(from, r1) + T.distance(r2, to)) or math.huge
		if r1 and r2 and T.distance(r1, r2) >= (rc.minRoadLeg or 1500) * 0.5
			and (ends <= (rc.roadSearch or 1500) * 2 or ends <= straight * (rc.longLegOffRoad or 0.6)) then
			-- The group was sent close to here before (a re-spread, a line that moved
			-- a little): it keeps that road choice, no new search (routing.pickReuse m).
			local pick, keep = record and record.roadPick, rc.pickReuse or 1500
			local useRoad
			if pick and keep > 0 and T.distance(pick, to) <= keep then
				useRoad = pick.road
				G.stats.roadPicksKept = (G.stats.roadPicksKept or 0) + 1
			else
				local length = roadLength(r1, r2)
				useRoad = length ~= false and (length == nil or length + ends <= (rc.maxDetour or 2.5) * straight)
				if record and length ~= nil then
					record.roadPick = { x = to.x, y = to.y, road = useRoad }
				end
			end
			if useRoad then
				points[2] = waypoint(r1, speed, "On Road")
				points[3] = waypoint(r2, speed, "On Road")
				onRoad = true
			end
		end
	end
	points[#points + 1] = waypoint(to, speed, finalAction or "Off Road")
	if record then
		record.onRoad = onRoad
		record.moveSpeed, record.moveAction = speed, finalAction
		G.stats.roadLegs = (G.stats.roadLegs or 0) + (onRoad and 1 or 0)
		G.stats.directLegs = (G.stats.directLegs or 0) + (onRoad and 0 or 1)
	end
	return points
end

-- Sends a live group to `to` by legPoints, from where its lead stands.
function G.moveTo(name, to, speed, finalAction)
	local record = G.groups[name]
	local from = leadPosition(name) or to
	return reroute(name, G.legPoints(from, to, speed, finalAction, record))
end

-- A front group's watch, every live tick (kind "front"; "reinforce" for trouble only).
-- On a road route: an enemy within contactRadius, or a lost vehicle (G.unitLost),
-- sends it straight on off road. Stuck (less than stuckMove m in stuckSeconds): from
-- the road to off road, or from off road to the road, a few times.
function G.moveTick(name, record, trouble_only)
	local rc = routingCfg()
	if rc.enabled == false or rc.roadFirst == false or not record.dest
		or record.hunting or record.flank or G.pickingUp(record) then
		return
	end
	local p = leadPosition(name)
	if not p then
		return
	end
	local now = D.now()
	local dest = record.dest
	if T.distance(p, dest) <= 400 then
		record.mvPos, record.mvAt, record.stuckFlips = nil, nil, nil
		return
	end
	local speed = record.moveSpeed or RC.config.ground.advanceSpeed
	if record.onRoad and (record.roadUntil or 0) <= now then
		-- (enemy ground units only: an aircraft passing over is no reason to leave the road)
		if (record.troubleUntil or 0) <= now and G.enemyNear(record.side, p, rc.contactRadius or 3000, true) then
			record.troubleUntil = now + (rc.troubleSeconds or 300)
		end
		local most = rc.troubleMaxLeg or 4000
		if (record.troubleUntil or 0) > now and (most <= 0 or T.distance(p, dest) <= most) then
			G.stats.troubleReroutes = (G.stats.troubleReroutes or 0) + 1
			moveLog("ground: " .. tostring(record.side) .. " " .. name .. " is in contact on the road; it goes straight on off road")
			G.moveTo(name, dest, speed, record.moveAction)
			record.mvPos, record.mvAt = p, now
			return
		end
	end
	if trouble_only then
		return
	end
	if not record.mvPos or T.distance(p, record.mvPos) >= (rc.stuckMove or 60) then
		record.mvPos, record.mvAt = p, now
		return
	end
	local wait = rc.stuckSeconds or 300
	if now - (record.mvAt or now) < wait then
		return
	end
	record.mvAt = now
	if not record.onRoad and (record.troubleUntil or 0) > now then
		return -- (fighting where it stands: DCS halts a group that engages)
	end
	record.stuckFlips = (record.stuckFlips or 0) + 1
	if record.stuckFlips > 4 then
		return
	end
	if record.onRoad then
		record.directUntil, record.roadUntil = now + 3 * wait, nil
	else
		record.roadUntil, record.directUntil = now + 3 * wait, nil
	end
	G.stats.moveFlips = (G.stats.moveFlips or 0) + 1
	moveLog(string.format("ground: %s %s has not moved for %d min; it tries %s", tostring(record.side), name,
		math.floor(wait / 60), record.onRoad and "off road" or "the road"))
	G.moveTo(name, dest, speed, record.moveAction)
end

local function liveCount(record)
	local n = 0
	for _ in pairs(record.units) do
		n = n + 1
	end
	return n
end

local function despawn(name)
	local record = G.groups[name]
	if not record then
		return
	end
	local ok, group = pcall(Group.getByName, name)
	if ok and group and group:isExist() then
		pcall(group.destroy, group)
	end
	for unitName in pairs(record.units) do
		G.unitGroup[unitName] = nil
	end
	G.groups[name] = nil
	if record.dress and RC.dress then
		for _, siteId in ipairs(record.dress) do
			RC.dress.removeSite(siteId, record.dressForget)
		end
	end
end

local function despawnAll(keepConvoys)
	local names = {}
	for name, record in pairs(G.groups) do
		-- (Carriers withdrawing from a lost base, and the squads they are picking up,
		-- finish their drive: rc_ground "Mechanised squads".)
		if not (keepConvoys and (record.kind == "convoy" or record.kind == "emplacement" or record.kind == "repair"
			or record.kind == "withdraw" or record.withdraw)) then
			names[#names + 1] = name
		end
	end
	for _, name in ipairs(names) do
		despawn(name)
	end
end

-- Units of a base that are out in live groups, per variant, and in total.
local function fielded(cp)
	local byVariant, total = {}, 0
	for _, record in pairs(G.groups) do
		if record.cp == cp.id and record.kind ~= "convoy" then
			for _, variant in pairs(record.units) do
				byVariant[variant] = (byVariant[variant] or 0) + 1
				total = total + 1
			end
		end
	end
	return byVariant, total
end
G.fielded = fielded

-- A random variant of one of `classes` that the base still has in reserve.
local function pickVariant(cp, classes, used)
	local pool = {}
	for variant, count in pairs(cp.armor) do
		local info = S.data.unitTypes.ground[variant]
		local free = count - (used[variant] or 0)
		if info and free > 0 then
			for _, class in ipairs(classes) do
				if info.unitClass == class then
					pool[#pool + 1] = { variant = variant, free = free }
				end
			end
		end
	end
	if #pool == 0 then
		return nil
	end
	table.sort(pool, function(a, b) return a.variant < b.variant end)
	local pick = pool[G.random(1, #pool)]
	return pick.variant, pick.free
end

-- Where a group of `class` stands when its side holds, and how far short of the
-- enemy line it stops when it attacks. Close enough to fight, never through.
local function surfaceOk(p)
	if not (land and land.getSurfaceType and land.SurfaceType) then
		return true
	end
	local ok, surface = pcall(land.getSurfaceType, { x = p.x, y = p.y })
	if ok and (surface == land.SurfaceType.WATER or surface == land.SurfaceType.SHALLOW_WATER) then
		return false
	end
	if land.getHeight then
		local okH, h = pcall(land.getHeight, { x = p.x, y = p.y })
		if okH and h then
			local maxSlope = RC.config.ground.maxSlope
			for _, d in ipairs({ { 60, 0 }, { -60, 0 }, { 0, 60 }, { 0, -60 } }) do
				local ok2, h2 = pcall(land.getHeight, { x = p.x + d[1], y = p.y + d[2] })
				if ok2 and h2 and math.abs(h2 - h) / 60 > maxSlope then
					return false
				end
			end
		end
	end
	return true
end

-- Water only (no slope test): vehicles must not be placed or stopped in WATER or
-- SHALLOW_WATER. Waypoints on the way are not tested, so fords and bridges stay open.
function G.dry(p)
	if not (land and land.getSurfaceType and land.SurfaceType) then
		return true
	end
	local ok, surface = pcall(land.getSurfaceType, { x = p.x, y = p.y })
	return not (ok and (surface == land.SurfaceType.WATER or surface == land.SurfaceType.SHALLOW_WATER))
end

-- `p` if it is on land, else the nearest land within `radius` (routing.waterNudge):
-- the nearest road point first, then rings of points outward. Returns the point
-- and whether it is on land (false: no land found, `p` unchanged).
function G.landPoint(p, radius)
	if not p or G.dry(p) then
		return p, true
	end
	local rcfg = RC.config.ground.routing or {}
	radius = radius or rcfg.waterNudge or 1500
	G.stats.waterNudges = (G.stats.waterNudges or 0) + 1
	if land and land.getClosestPointOnRoads then
		local ok, rx, ry = pcall(land.getClosestPointOnRoads, "roads", p.x, p.y)
		local road = ok and rx and ry and { x = rx, y = ry }
		if road and T.distance(road, p) <= radius and G.dry(road) then
			return road, true
		end
	end
	local r = 40
	while true do
		-- (points about 100 m apart on each ring: a quay or a spit is not missed)
		local n = math.max(16, math.ceil(2 * math.pi * r / 100))
		for k = 0, n - 1 do
			local angle = k * 2 * math.pi / n
			local c = { x = p.x + math.cos(angle) * r, y = p.y + math.sin(angle) * r }
			if G.dry(c) then
				return c, true
			end
		end
		if r >= radius then
			break
		end
		r = math.min(radius, r * 1.4)
	end
	G.stats.waterStuck = (G.stats.waterStuck or 0) + 1
	return p, false
end

local function sees(p, target)
	if not target or not (land and land.isVisible and land.getHeight) then
		return true
	end
	local ok, visible = pcall(function()
		local h1 = land.getHeight({ x = p.x, y = p.y })
		local h2 = land.getHeight({ x = target.x, y = target.y })
		return land.isVisible({ x = p.x, y = h1 + 3, z = p.y }, { x = target.x, y = h2 + 3, z = target.y })
	end)
	return not ok or visible
end

-- The best place to stand near `p`: dry, not steep, and if possible in sight of
-- `lookAt`. Tries the point, the nearest road, then rings of random points around.
-- Returns the point and whether it is good ground (false: nothing usable nearby).
function G.groundPoint(p, lookAt)
	local cfg = RC.config.ground
	local fallback = nil
	local function try(c)
		if surfaceOk(c) then
			if sees(c, lookAt) then
				return true
			end
			fallback = fallback or c
		end
		return false
	end
	if try(p) then
		return p, true
	end
	if land and land.getClosestPointOnRoads then
		local ok, rx, ry = pcall(land.getClosestPointOnRoads, "roads", p.x, p.y)
		if ok and rx and ry then
			local road = { x = rx, y = ry }
			if T.distance(road, p) <= cfg.roadSnap and try(road) then
				return road, true
			end
		end
	end
	for _, radius in ipairs({ 300, 600, 1000, 1600, 2400 }) do
		for _ = 1, 6 do
			local angle = G.random() * 2 * math.pi
			local c = { x = p.x + math.cos(angle) * radius, y = p.y + math.sin(angle) * radius }
			if try(c) then
				return c, true
			end
		end
	end
	if fallback then
		return fallback, true -- dry and level, just without a view of the front
	end
	return p, false
end

local function standPoint(cp, enemy, class, lateral, attacking)
	local cfg = RC.config.ground
	local line, heading = lineOf(cp, enemy)
	local band = cfg.depth[class] or cfg.depth.TANK
	local depth = attacking and (cfg.standoff[class] or band[1]) or rand(band[1], band[2])
	local wanted = offset(line, heading, -depth, lateral)
	-- Artillery and air defence need ground, not a view; the line needs both.
	local needsView = class ~= "ARTILLERY" and class ~= "SHORAD"
	local point, good = G.groundPoint(wanted, needsView and line or nil)
	return point, heading, good
end

local function lateralFor(slot, slots, cp, enemy)
	local spread = cp and enemy and RC.frontfocus and RC.frontfocus.lateral(cp, enemy, slot, slots)
	if spread then
		return spread -- (spread across the line, wider toward a joined front)
	end
	local width = RC.config.ground.groupSpacing
	return (slot - (slots + 1) / 2) * width + rand(-0.3, 0.3) * width
end

-- Combined arms: one slot per role, as far as the base has the vehicles.
local SLOT_CLASSES = {
	{ "TANK" }, { "IFV", "APC" }, { "ATGM", "RECON", "TANK" }, { "IFV", "APC", "TANK" }, { "SHORAD" },
}

-- Line groups per side and vehicles per group on a front, and how many line slots it
-- has. With rc_frontfocus: thin on a quiet front, from its unit budget on a hot one;
-- past five slots they go round the combined-arms classes again (slot 6 is a tank
-- group, slot 10 SHORAD).
local function frontCaps(cp, enemy)
	local cfg = RC.config.ground
	local groups, units = cfg.maxGroupsPerSidePerFront, cfg.maxUnitsPerGroup
	if RC.frontfocus and RC.frontfocus.enabled() then
		local g, u = RC.frontfocus.caps(cp, enemy)
		if g then
			return g, u, g
		end
	end
	return groups, units, math.min(#SLOT_CLASSES, groups)
end
G.frontCaps = frontCaps

local function slotClasses(slot)
	return SLOT_CLASSES[(slot - 1) % #SLOT_CLASSES + 1]
end

-- Where a group on RETREAT falls back to: retreatDistance behind its place in the
-- line, but never past its own base (owner, Dust To Dust: blue's line on RETREAT
-- drove back through FOB Tang-e Dalan and on toward the rear). It holds
-- ground.retreatHold in front of the base, toward the enemy, and defends it.
function G.retreatPoint(cp, enemy, class, lateral)
	local cfg = RC.config.ground
	local p, heading = standPoint(cp, enemy, class, lateral, false)
	local target = offset(p, heading, -cfg.retreatDistance, 0)
	local hold = cfg.retreatHold or 0
	-- Ahead of the base toward the enemy (metres along the line's heading).
	local ahead = math.cos(heading) * (target.x - cp.pos.x) + math.sin(heading) * (target.y - cp.pos.y)
	if hold > 0 and ahead < hold then
		target = (G.groundPoint(offset(cp.pos, heading, hold, lateral or 0)))
	end
	return target
end

-- Where a line group goes by its side's stance, and the formation of its last leg
-- (nil: it holds where it stands).
local function frontTarget(cp, enemy, class, lateral)
	local stance = cp.stances[enemy.id] or "DEFENSIVE"
	if stance == "RETREAT" then
		return G.retreatPoint(cp, enemy, class, lateral), "Off Road"
	elseif ADVANCE[stance] and class ~= "SHORAD" then
		return standPoint(cp, enemy, class, lateral, true), "Rank"
	end
	return nil
end

-- A new line group's route from `start`: to its orders by road first (legPoints), or
-- to `place` if it holds and starts away from it (a refill driving up), or nowhere.
local function frontRoute(cp, enemy, class, lateral, start, record, place)
	local speed = RC.config.ground.advanceSpeed
	local target, action = frontTarget(cp, enemy, class, lateral)
	if not target and place and T.distance(start, place) > 300 then
		target, action = place, "Rank"
	end
	if not target then
		return { waypoint(start, 0) }
	end
	-- A deploy spawns the whole line at once: each group waits where it spawned and
	-- gets its route (and its road search) on a frame of its own (spawnGroup).
	if G.deploying and record and routingCfg().spreadFrames ~= false and timer and timer.scheduleFunction then
		record.routeLater = { x = target.x, y = target.y, action = action, place = (target == place) or nil }
		return { waypoint(start, 0) }
	end
	return G.legPoints(start, target, speed, action, record)
end

-- A deploy's route for one new line group, on a frame of its own. The target is taken
-- again from the group's slot as it is now (front focus may have moved it since the
-- spawn); one already sent on (a re-spread, a flank) is skipped.
function G.queueDeployRoute(name)
	G.nextFrame("deploy route", name, function()
		local r = G.groups[name]
		local later = r and r.routeLater
		if not later then
			return
		end
		r.routeLater = nil
		local cp, enemy = S.cps[r.cp], S.cps[r.enemy]
		local target, action = later, later.action
		if cp and enemy and r.kind == "front" and not later.place then
			local now, nowAction = frontTarget(cp, enemy, r.class, r.lateral)
			if now then
				target, action = now, nowAction
			end
		end
		G.moveTo(name, target, RC.config.ground.advanceSpeed, action)
	end)
end

-- Front focus spreads a fresh line about a second after a deploy and moves most of its
-- groups 3 to 5 km (stub run, Syria North, 2026-12-02): routing them at the deploy
-- searched every road twice. While routing.holdForSpread is on and front focus runs,
-- a deploy's routes wait until its next pass (rc_frontfocus FF.tick calls this), at
-- the latest routing.holdSeconds.
G.heldRoutes = {}

function G.releaseHeldRoutes()
	local list = G.heldRoutes
	if #list == 0 then
		return
	end
	G.heldRoutes = {}
	for _, name in ipairs(list) do
		G.queueDeployRoute(name)
	end
end

---------------------------------------------------------------------------
-- Mechanised squads (owner: "the infantry should be brought in mechanised squads
-- and be picked up for retreating"; flotgenerator.py:809 gives every IFV/APC
-- group an infantry squad).
--
-- A squad rides in its carrier group (an IFV or APC group of the line or a
-- reinforcement) as a number on the carrier's record: no DCS units while mounted.
-- When the carrier is within squads.dismountAt of where it was sent, the squad is
-- spawned next to it as an infantry group and walks to its own place in the line
-- (closer to the line than the vehicles), and on with every push. When its side
-- falls back (RETREAT, its line has moved back past it, or its base was lost) the
-- carrier and the squad are both sent to the point between them; once they meet the
-- infantry group is removed and the soldiers are the carrier's number again.
--
-- Despawn and respawn instead of DCS's EmbarkToTransport / Embarking tasks: those
-- are documented and reliable for helicopters only; for ground carriers they need
-- the ME transport setup per unit type and fail silently on many types. A number on
-- a record also saves trivially and costs no live units while mounted.
--
-- Rules: riders in a carrier group that is wiped out die with it. A dismounted
-- squad whose carrier group is gone walks (to its place, back to it when its side
-- falls back); it is lost (cut off) when it stands more than squads.cutOff beyond
-- its own line, when its base or front is gone, or when it was being withdrawn from
-- a lost base. Soldiers come from a per-base manpower pool (cp.infantry, saved):
-- one squad's worth per IFV/APC the base owns, regrowing squads.regrowPerTurn of
-- that per turn. Dead soldiers come off the pool; picked-up and withdrawn ones stay
-- in it, so a restart redeploys exactly the soldiers the base still has.
---------------------------------------------------------------------------

local CARRIER = { IFV = true, APC = true }
G.stats.dismounts, G.stats.pickups, G.stats.squadsLost, G.stats.ridersLost = 0, 0, 0, 0

-- Soldier variants for a squad of `n`: riflemen (no mortars), the last one a
-- MANPADS gunner if the faction has one and the squad has four or more.
local function squadMix(side, n)
	local faction = S.data.factions[side]
	local rifles, manpads = {}, {}
	for _, variant in ipairs(faction and faction.infantryUnits or {}) do
		local info = S.data.unitTypes.ground[variant]
		local label = string.lower(variant .. " " .. (info and info.dcsType or ""))
		if info and not string.find(label, "mortar", 1, true) then
			if info.unitClass == "MANPAD" then
				manpads[#manpads + 1] = variant
			else
				rifles[#rifles + 1] = variant
			end
		end
	end
	if #rifles == 0 or n < 1 then
		return nil
	end
	local mix = {}
	for i = 1, n do
		mix[i] = rifles[(i - 1) % #rifles + 1]
	end
	if #manpads > 0 and n >= 4 then
		mix[n] = manpads[G.random(1, #manpads)]
	end
	return mix
end
G.squadMix = squadMix

-- Manpower: the most soldiers a base keeps (one squad per IFV/APC it owns).
function G.manpowerCap(cp)
	local carriers = 0
	for variant, count in pairs(cp.armor or {}) do
		local info = S.data.unitTypes.ground[variant]
		if info and CARRIER[info.unitClass] then
			carriers = carriers + count
		end
	end
	return carriers * RC.config.ground.infantrySize
end

function G.manpower(cp)
	if cp.infantry == nil then
		cp.infantry = G.manpowerCap(cp) -- a new world, or a save from before squads
	end
	return cp.infantry
end

local function loseSoldiers(cp, n)
	if cp and n > 0 then
		cp.infantry = math.max(0, G.manpower(cp) - n)
		S.touch()
	end
end

-- Soldiers of a base that are out: dismounted squads and riders.
function G.soldiersOut(cp)
	local n = 0
	for _, record in pairs(G.groups) do
		if record.cp == cp.id then
			if record.kind == "infantry" and not record.airborne then
				n = n + liveCount(record)
			elseif record.squad and record.squad.state == "mounted" then
				n = n + record.squad.size
			end
		end
	end
	return n
end

local function squadsAt(cp, enemy)
	local n = 0
	for _, record in pairs(G.groups) do
		if record.squad and record.cp == cp.id and record.enemy == enemy.id then
			n = n + 1
		end
	end
	return n
end

-- Puts a squad into a carrier record before it spawns (IFV/APC groups only).
local function attachSquad(cp, enemy, record)
	local cfg = RC.config.ground
	if not (cfg.squads.enabled and CARRIER[record.class]) or squadsAt(cp, enemy) >= cfg.squads.maxPerSidePerFront then
		return
	end
	local size = math.min(cfg.infantrySize, G.manpower(cp) - G.soldiersOut(cp))
	local mix = size >= 2 and squadMix(cp.owner, size)
	if mix then
		record.squad = { state = "mounted", size = size, mix = mix }
	end
end

-- Signed metres `p` stands beyond `cp`'s own line, toward the enemy.
local function aheadOfLine(cp, enemy, p)
	local line, heading = lineOf(cp, enemy)
	return (p.x - line.x) * math.cos(heading) + (p.y - line.y) * math.sin(heading)
end

-- Where infantry of `cp` stands at this front: its place in the line (closest to the
-- line when attacking), the enemy base when the push has reached it, or back with
-- the vehicles when retreating.
local function infantryTarget(cp, enemy, lateral)
	local stance = cp.stances[enemy.id] or "DEFENSIVE"
	if stance == "RETREAT" then
		local p, heading = standPoint(cp, enemy, "INFANTRY", lateral, false)
		return offset(p, heading, -RC.config.ground.retreatDistance, 0)
	end
	if ADVANCE[stance] and (G.push[frontKey(cp, enemy)] or 0) >= G.forwardLimit(cp, enemy) - 500 then
		return offset(enemy.pos, 0, rand(-300, 300), rand(-300, 300))
	end
	return (standPoint(cp, enemy, "INFANTRY", lateral, ADVANCE[stance] and true or false))
end
G.infantryTarget = infantryTarget

local function walk(name, target)
	local speed = RC.config.ground.squads.footSpeed
	if G.keepsWay(name, target) then
		return true
	end
	return reroute(name, { waypoint(leadPosition(name) or target, speed), waypoint(target, speed) })
end

-- Is this carrier, or this squad's carrier, busy picking the squad up?
function G.pickingUp(record)
	if record.squad then
		return record.squad.state == "pickup"
	end
	local carrier = record.carrier and G.groups[record.carrier]
	return carrier and carrier.squad and carrier.squad.state == "pickup" or false
end

-- Infantry groups on foot at a front that take orders from the line (not being
-- picked up), sorted by name.
function G.infantryAt(cp, enemy)
	local out = {}
	for name, record in pairs(G.groups) do
		if record.kind == "infantry" and record.cp == cp.id and record.enemy == enemy.id and not G.pickingUp(record) and not record.hunting then
			out[#out + 1] = name
		end
	end
	table.sort(out)
	return out
end

-- An infantry group for a front; `at` overrides where (a helicopter's landing zone).
-- Helicopter-borne troops are not drawn from the manpower pool (airborne).
function G.spawnInfantry(cp, enemy, lateral, at)
	local cfg = RC.config.ground
	local mix = squadMix(cp.owner, cfg.infantrySize)
	if not mix then
		return nil
	end
	local start, heading, good = standPoint(cp, enemy, "INFANTRY", lateral, false)
	if at then
		start, good = at, true
	end
	if not good then
		return nil
	end
	local target = infantryTarget(cp, enemy, lateral)
	return spawnGroup(cp.owner, mix[1], #mix, start, heading,
		{ waypoint(start, cfg.squads.footSpeed), waypoint(target, cfg.squads.footSpeed) },
		{ kind = "infantry", cp = cp.id, enemy = enemy.id, class = "INFANTRY", lateral = lateral, mix = mix, airborne = true })
end

-- The squad gets out next to its carrier and walks to its place in the line.
local function dismount(name, record, p)
	local cfg = RC.config.ground
	local sq = record.squad
	local cp, enemy = S.cps[record.cp], S.cps[record.enemy]
	local mix = {}
	for i = 1, sq.size do
		mix[i] = sq.mix[i] or sq.mix[#sq.mix]
	end
	local _, heading = lineOf(cp, enemy)
	local start = offset(p, heading, 30, rand(-20, 20))
	local lateral = (record.lateral or 0) + rand(-0.15, 0.15) * cfg.groupSpacing
	local target = infantryTarget(cp, enemy, lateral)
	local squad = spawnGroup(cp.owner, mix[1], #mix, start, heading,
		{ waypoint(start, cfg.squads.footSpeed), waypoint(target, cfg.squads.footSpeed) },
		{ kind = "infantry", cp = cp.id, enemy = enemy.id, class = "INFANTRY", lateral = lateral, mix = mix, carrier = name })
	if squad then
		sq.state, sq.group = "dismounted", squad
		G.stats.dismounts = G.stats.dismounts + 1
		D.log(string.format("ground: a %s squad (%d men) dismounts at the %s front and advances on foot",
			cp.name, #mix, enemy.name))
	end
	return squad
end

-- Carrier and squad both head for the point between them.
local function startPickup(name, record, why)
	local cfg = RC.config.ground
	local sq = record.squad
	local p, q = leadPosition(name), leadPosition(sq.group)
	if not p or not q then
		return false
	end
	local meet = { x = (p.x + q.x) / 2, y = (p.y + q.y) / 2 }
	reroute(name, { waypoint(p, cfg.advanceSpeed), waypoint(meet, cfg.advanceSpeed) })
	reroute(sq.group, { waypoint(q, cfg.squads.footSpeed), waypoint(meet, cfg.squads.footSpeed) })
	sq.state, sq.since = "pickup", D.now()
	local cp = S.cps[record.cp]
	D.log(string.format("ground: a %s carrier turns back to pick up its squad (%s)", cp and cp.name or "?", why))
	return true
end

local homeward -- defined below

-- After a pickup (or a failed one): where the carrier goes now.
local function afterPickup(name, record)
	if record.kind == "withdraw" then
		record.homeBound = nil
		return homeward(name, record)
	end
	local cp, enemy = S.cps[record.cp], S.cps[record.enemy]
	if not cp or not enemy then
		return
	end
	local speed = RC.config.ground.advanceSpeed
	local stance = cp.stances[enemy.id] or "DEFENSIVE"
	local target, action
	if stance == "RETREAT" then
		target, action = frontTarget(cp, enemy, record.class, record.lateral)
	else
		target, action = (standPoint(cp, enemy, record.class, record.lateral, ADVANCE[stance] and true or false)), "Rank"
	end
	G.moveTo(name, target, speed, action)
end

-- The squad is back in its carrier: the infantry group goes, its survivors ride.
local function mount(name, record)
	local sq = record.squad
	local squad = sq.group and G.groups[sq.group]
	local n = squad and liveCount(squad) or 0
	if sq.group then
		despawn(sq.group)
	end
	sq.state, sq.group, sq.size, sq.since = "mounted", nil, n, nil
	if n == 0 then
		record.squad = nil
	end
	G.stats.pickups = G.stats.pickups + 1
	local cp = S.cps[record.cp]
	D.log(string.format("ground: a %s carrier picked up its squad (%d men)", cp and cp.name or "?", n))
	S.touch()
end

-- A squad nobody can reach: its soldiers are lost.
local function loseSquad(name, record, why)
	local n = liveCount(record)
	local cp = S.cps[record.cp]
	despawn(name)
	if not record.airborne then
		loseSoldiers(cp, n)
	end
	if S.losses[record.side] then
		S.losses[record.side].ground = S.losses[record.side].ground + n
	end
	G.stats.lost = G.stats.lost + n
	local lossKey = record.cp .. "|" .. tostring(record.enemy)
	G.casualties[lossKey] = (G.casualties[lossKey] or 0) + 0.5 * n
	RC.commander.noteLoss(record.side, record.cp, 0.5 * n)
	G.stats.squadsLost = G.stats.squadsLost + 1
	D.log(string.format("ground: a %s squad (%d men) is lost: %s", cp and cp.name or "?", n, why))
	S.touch()
end

-- A withdrawing carrier drives to the base it falls back on and leaves the map there.
function homeward(name, record)
	local cfg = RC.config.ground
	local home = S.cps[record.home]
	if not home or home.owner ~= record.side or D.now() - (record.sentAt or D.now()) > cfg.convoyTimeout then
		despawn(name) -- (its vehicles and riders are already counted at the base)
		return
	end
	local p = leadPosition(name)
	if record.homeBound then
		if p and T.distance(p, home.pos) <= cfg.convoyArrivalRadius
			and not (RC.frontfocus and RC.frontfocus.seen(p)) then -- (it waits while a player is near)
			D.log("ground: " .. (record.squad and "a carrier group" or "a group") .. " withdrew to " .. home.name)
			despawn(name)
		end
		return
	end
	local target = offset(home.pos, 0, rand(-300, 300), rand(-300, 300))
	if reroute(name, { waypoint(p or target, cfg.convoySpeed), waypoint(target, cfg.convoySpeed, "On Road") }) then
		record.homeBound = true
	end
end

-- A line group drives back to its own base and leaves DCS there (rc_frontfocus: a
-- front gone quiet sheds its extra groups). Its vehicles count at the front until
-- then. A squad out on foot is picked up first.
function G.sendHome(name, why)
	local record = G.groups[name]
	local home = record and S.cps[record.cp]
	if not record or not home or home.owner ~= record.side or record.kind == "withdraw" then
		return false
	end
	record.kind, record.enemy, record.flank, record.flankTarget = "withdraw", nil, nil, nil
	record.home, record.sentAt, record.homeBound = home.id, D.now(), nil
	local sq = record.squad
	if sq and sq.state == "dismounted" and sq.group and G.groups[sq.group] then
		local squad = G.groups[sq.group]
		squad.withdraw, squad.enemy = true, nil
		startPickup(name, record, why or "its front is quiet")
	elseif not (sq and sq.state == "pickup") then
		homeward(name, record)
	end
	D.log("ground: a " .. home.name .. " group drives home (" .. (why or "sent home") .. ")")
	return true
end

-- One live tick of a carrier with a squad, a withdrawing carrier, or an infantry group.
local function squadTick(name, record)
	local cfg = RC.config.ground
	if record.kind == "infantry" then
		if record.carrier then
			local carrier = G.groups[record.carrier]
			if carrier and carrier.squad and carrier.squad.group == name then
				return -- its carrier looks after it
			end
			record.carrier = nil -- the carrier group is gone: on foot from here
			D.log("ground: a squad lost its carrier and goes on on foot")
		end
		local cp, enemy = S.cps[record.cp], record.enemy and S.cps[record.enemy]
		if record.withdraw or not cp or not enemy or cp.owner ~= record.side or enemy.owner == record.side then
			return loseSquad(name, record, "cut off, its front is gone")
		end
		local p = leadPosition(name)
		if not p then
			return
		end
		local ahead = aheadOfLine(cp, enemy, p)
		if record.fallingBack and ahead <= cfg.squads.fallBack then
			record.fallingBack, record.retreating = nil, nil
		end
		if ahead > cfg.squads.cutOff and not record.fallingBack then -- (its base fell: it walks back to the next line)
			return loseSquad(name, record, string.format("cut off %.1f km beyond its own line", ahead / 1000))
		end
		local stance = cp.stances[enemy.id] or "DEFENSIVE"
		if (stance == "RETREAT" or ahead > cfg.squads.fallBack) and not record.hunting then
			local target = infantryTarget(cp, enemy, record.lateral)
			if T.distance(p, target) > 300 and not (record.dest and T.distance(record.dest, target) < 300) then
				walk(name, target) -- walks back
				G.stats.walkedBack = (G.stats.walkedBack or 0) + 1
			end
		end
		return
	end
	local sq = record.squad
	if not sq then
		if record.kind == "withdraw" then
			homeward(name, record)
		end
		return
	end
	if sq.state == "mounted" then
		if record.kind == "withdraw" then
			return homeward(name, record)
		end
		local cp, enemy = S.cps[record.cp], record.enemy and S.cps[record.enemy]
		if not cp or not enemy or enemy.owner == cp.owner or (cp.stances[enemy.id] or "DEFENSIVE") == "RETREAT" then
			return -- riders stay in while the side falls back
		end
		local p = leadPosition(name)
		if p and record.dest and T.distance(p, record.dest) <= cfg.squads.dismountAt then
			dismount(name, record, p)
		end
		return
	end
	local squad = sq.group and G.groups[sq.group]
	if not squad or liveCount(squad) == 0 then
		record.squad = nil -- the squad was wiped out on foot
		if sq.state == "pickup" then
			afterPickup(name, record)
		end
		return
	end
	if sq.state == "dismounted" then
		local cp, enemy = S.cps[record.cp], record.enemy and S.cps[record.enemy]
		local q = leadPosition(sq.group)
		if record.kind == "withdraw" then
			startPickup(name, record, "its base was lost")
		elseif cp and enemy and q then
			local stance = cp.stances[enemy.id] or "DEFENSIVE"
			if stance == "RETREAT" then
				startPickup(name, record, "the side retreats")
			elseif aheadOfLine(cp, enemy, q) > cfg.squads.fallBack then
				startPickup(name, record, "the line fell back past the squad")
			end
		end
		return
	end
	-- Picking up.
	local p, q = leadPosition(name), leadPosition(sq.group)
	if p and q and T.distance(p, q) <= cfg.squads.pickupRadius then
		mount(name, record)
		afterPickup(name, record)
	elseif D.now() - (sq.since or D.now()) > cfg.squads.pickupTimeout then
		-- The carrier could not reach it (DCS pathing): the squad walks.
		squad.carrier = nil
		record.squad = nil
		D.log("ground: a carrier could not reach its squad in time; the squad walks")
		afterPickup(name, record)
	elseif p and q then
		-- Both keep heading for the point between them as they close.
		local meet = { x = (p.x + q.x) / 2, y = (p.y + q.y) / 2 }
		if not G.keepsWay(name, meet) then
			reroute(name, { waypoint(p, cfg.advanceSpeed), waypoint(meet, cfg.advanceSpeed) })
		end
		if G.keepsWay(sq.group, meet) then
			return
		end
		reroute(sq.group, { waypoint(q, cfg.squads.footSpeed), waypoint(meet, cfg.squads.footSpeed) })
	end
end
G.squadTick = squadTick

-- How one base's deployable vehicles (T.deployable: front-line capacity, armour,
-- supply) are shared between its fronts. Live log, Syria North: CEYHAN FOB had 5
-- deployable and two fronts; the first front in its list took every vehicle and the
-- Incirlik front got no line at all, so blue "broke through" against nobody. Now
-- every front gets at least ground.frontShare.minPerFront (as far as the base has
-- vehicles; a starving base still fields that skeleton line), the rest goes by the
-- threat: the enemy base's own deployable at that front.
function G.frontShares(cp, fronts)
	local n = #fronts
	local shares = {}
	if n == 0 then
		return shares
	end
	local armor = T.armorTotal(cp)
	local minPer = RC.config.ground.frontShare.minPerFront
	local budget = math.max(T.deployable(cp), math.min(armor, minPer * n))
	local weights, sumW = {}, 0
	for i, enemy in ipairs(fronts) do
		weights[i] = 1 + T.deployable(enemy)
		sumW = sumW + weights[i]
	end
	local given = 0
	for i = 1, n do
		shares[i] = math.floor(budget * weights[i] / sumW)
		given = given + shares[i]
	end
	local floor = math.min(minPer, math.floor(budget / n))
	for i = 1, n do
		if shares[i] < floor then
			given = given + floor - shares[i]
			shares[i] = floor
		end
	end
	local order = {}
	for i = 1, n do
		order[i] = i
	end
	table.sort(order, function(a, b)
		if weights[a] ~= weights[b] then
			return weights[a] > weights[b]
		end
		return fronts[a].id < fronts[b].id
	end)
	local k = 0
	while given < budget do -- the remainder to the most threatened fronts
		local i = order[k % n + 1]
		shares[i], given, k = shares[i] + 1, given + 1, k + 1
	end
	k = 0
	while given > budget and k < 4 * n * (budget + 1) do -- over (the floors): from the least threatened
		local i = order[n - k % n]
		if shares[i] > floor then
			shares[i], given = shares[i] - 1, given - 1
		end
		k = k + 1
	end
	return shares
end

-- Vehicles for one new line group: a size the side's stance allows, at least
-- ground.waves.minUnits, at most `most`; one for SHORAD.
local function groupSize(cp, enemy, class, most)
	local sizes = S.data.rules.groupSizesByStance[cp.stances[enemy.id] or "DEFENSIVE"] or { 2, 4 }
	local size = sizes[G.random(1, #sizes)]
	local waves = RC.config.ground.waves or {}
	if waves.enabled then
		size = math.max(size, waves.minUnits or 1)
	end
	local _, maxUnits = frontCaps(cp, enemy)
	return (class == "SHORAD") and 1 or math.min(size, maxUnits, most)
end

---------------------------------------------------------------------------
-- Leaving a base (owner, 2026-12-28: "make sure the ai never just spawn in they should
-- all have to drive from their motor pool, airbase, or fob"). Whatever joins a front
-- during a mission (refills, reinforcements, artillery, the lines of
-- a base that changed hands, a new motorpool's crew) starts here and drives the supply road. Only the
-- lines a mission starts with stand at the front (ground.leave.opening).
---------------------------------------------------------------------------

-- The supply road from the edge of `cp` toward `enemy`, and how far along it that edge is
-- (m). The campaigns' roads mostly begin 3 to 6 km outside the base: the road from the base
-- to there is searched once (land.findPathOnRoads) and kept. The edge: leave.fobM from a
-- FOB's centre, logistics.airfieldConvoyStart from an airfield's (clear of its runways), at
-- most 40 % of the way to the line.
G.exits = {}
function G.exitRoute(cp, enemy)
	local cfg = RC.config.ground.leave or {}
	local road = routeBetween(cp, enemy, true)
	local want = cfg.fobM or 800
	if cp.type == "airbase" then
		want = RC.config.logistics.airfieldConvoyStart or want
	end
	want = math.max(400, math.floor(math.min(want, 0.4 * T.distance(cp.pos, (lineOf(cp, enemy)))) / 400 + 0.5) * 400)
	local checked = G.roadPoints[cp.routes[enemy.id] or ""] and "+" or ""
	local key = cp.id .. "|" .. enemy.id .. "|" .. want .. checked
	local kept = G.exits[key]
	if kept then
		return kept.route, kept.at
	end
	local route, at = road, 0
	local first = T.distance(road[1], cp.pos)
	if first <= want + 200 then
		local most = 0.4 * routeLength(road)
		while at < most and T.distance((pointAlong(road, at)), cp.pos) < want do
			at = at + 100
		end
	else
		local edge = offset(cp.pos, math.atan2(road[1].y - cp.pos.y, road[1].x - cp.pos.x), want, 0)
		local exit = roadNear(edge, cfg.roadM or 1500)
		local path = nil
		if exit and land.findPathOnRoads then
			local length, points = G.searchRoad(exit, road[1])
			if length and length <= 3 * T.distance(exit, road[1]) + 500 then
				path = points
			end
		elseif exit then
			path = { exit } -- (the test stub has no road search)
		end
		if path then -- (else no road from the base: from where the campaign's road begins)
			route = {}
			for _, p in ipairs(path) do
				route[#route + 1] = { x = p.x, y = p.y }
			end
			for _, p in ipairs(road) do
				route[#route + 1] = p
			end
		end
	end
	G.exits[key] = { route = route, at = at }
	return route, at
end

-- A place on the road out of the nearest open motorpool or forward FOB, else of the
-- base, for a group of `count` vehicles leaving now: { route, at (metres along it),
-- lineAt, start, heading, slots }. Those that left it in the last leave.clearSeconds are
-- still in front of it: it stands behind the last of them, a place farther out. Nil while a
-- player is within leave.hideM of every such place or an enemy near it. `baseOnly`: not from a motorpool.
G.left = {} -- place -> { at = when a group last left it, n = how many just did }
function G.leaveFrom(cp, enemy, count, baseOnly)
	local cfg = RC.config.ground.leave or {}
	local route, edge = G.exitRoute(cp, enemy)
	local line = lineOf(cp, enemy)
	local lineAt = alongDistance(route, line)
	local places = { { id = cp.id, at = edge } }
	if not baseOnly then
		local _, from = G.supportDistance(cp, enemy, line)
		local at = from ~= cp.pos and alongDistance(route, from)
		if at and at < lineAt - 2500 then -- (not one the line has fallen back to, or past)
			table.insert(places, 1, { id = string.format("%.0f|%.0f", from.x, from.y), at = at })
		end
	end
	for _, place in ipairs(places) do
		local left = G.left[place.id]
		local n = left and D.now() - left.at < (cfg.clearSeconds or 60) and left.n or 0
		-- (one behind the other along the road, never up to the line itself)
		local at = math.max(0, math.min(place.at + n * (cfg.stepM or 130), lineAt - 2500 - n * 20))
		local start, heading = pointAlong(route, at)
		start = roadNear(start, 400) or start
		local seen = RC.frontfocus and RC.frontfocus.seen(start, cfg.hideM or 2500)
		if not seen and not G.enemyNear(cp.owner, start, (RC.config.ground.refill or {}).clearRadius or 1500) then
			local slots = {}
			for k = 1, count do
				local p, h = pointAlong(route, at + (count - k) * (cfg.gapM or 22))
				p = roadNear(p, 60) or p
				slots[k] = { x = p.x, y = p.y, h = h }
			end
			G.left[place.id] = { at = D.now(), n = n + 1 }
			return { route = route, at = at, lineAt = lineAt, start = start, heading = heading, slots = slots }
		end
		if seen then
			RC.frontfocus.stats.held = RC.frontfocus.stats.held + 1
		end
	end
	return nil
end

-- Its way: the supply road to 3 km short of the line, then across country to `stand`.
local function driveUp(leave, stand)
	local cfg = RC.config.ground
	local points = { waypoint(leave.start, 0, "On Road") }
	if leave.lineAt - 3000 > leave.at + 500 then
		points[2] = waypoint((pointAlong(leave.route, leave.lineAt - 3000)), cfg.convoySpeed, "On Road")
	end
	points[#points + 1] = waypoint(stand, cfg.advanceSpeed, "Rank")
	return points
end

-- A new line group of `size` that drives up: its name, or nil when it cannot leave. It counts as on the line once it is near it.
local function sendUp(cp, enemy, variant, size, class, lateral, more)
	local leave = G.leaveFrom(cp, enemy, size)
	local stand, _, good = standPoint(cp, enemy, class, lateral, false)
	if not leave or not good then
		return nil
	end
	local record = { kind = "reinforce", cp = cp.id, enemy = enemy.id, class = class, lateral = lateral, slots = leave.slots,
		onRoad = true, moveSpeed = RC.config.ground.advanceSpeed, moveAction = "Rank", sentAt = D.now() } -- (G.moveTick: off the road in trouble)
	for k, v in pairs(more or {}) do
		record[k] = v
	end
	attachSquad(cp, enemy, record) -- an IFV/APC group brings its squad up mounted
	return spawnGroup(cp.owner, variant, size, leave.start, leave.heading, driveUp(leave, stand), record)
end

-- A battery that drives up to its place behind the line; it fires once it is there.
local function sendBattery(cp, enemy, variant, size)
	local leave = G.leaveFrom(cp, enemy, size)
	local lateral = rand(-1, 1) * RC.config.ground.groupSpacing
	local place, _, good = standPoint(cp, enemy, "ARTILLERY", lateral, false)
	if not leave or not good then
		return nil
	end
	-- (its place may be no farther than the base: then it stays on the road out of it)
	local points = { waypoint(leave.start, 0, "On Road") }
	local placeAt = alongDistance(leave.route, place)
	if placeAt > leave.at + 1000 then
		points[2] = waypoint((pointAlong(leave.route, placeAt)), RC.config.ground.convoySpeed, "On Road")
		points[3] = waypoint(place, 10, "Off Road")
	end
	return spawnGroup(cp.owner, variant, size, leave.start, leave.heading, points,
		{ kind = "arty", cp = cp.id, enemy = enemy.id, class = "ARTILLERY", lateral = lateral, slots = leave.slots,
			arriving = #points > 1 or nil, sentAt = D.now() })
end

-- Is a side's second wave, or the new line of a base that changed hands, still on its way?
function G.waveComing(cp, enemy)
	local limit = ((RC.config.ground.leave or {}).arriveMinutes or 25) * 60
	for _, record in pairs(G.groups) do
		if record.wave and record.kind == "reinforce" and record.cp == cp.id and record.enemy == enemy.id
			and D.now() - (record.sentAt or 0) < limit and liveCount(record) > 0 then
			return true
		end
	end
	return false
end

-- The line of one front: up to `budget` vehicles in combined-arms groups.
-- `driving`: they leave the base for it (G.leaveFrom), else they stand there.
local function deployLine(cp, enemy, budget, driving)
	if T.armorTotal(cp) == 0 or budget <= 0 then
		return
	end
	local cfg = RC.config.ground
	local used = fielded(cp)
	local _, maxUnits, slots = frontCaps(cp, enemy)
	-- (at a mission's start part of the line waits behind it: ground.waves)
	local first, second = slots, 0
	if not driving then
		local extra
		first, second, extra = G.planWaves(cp, enemy, slots, budget, used)
		budget = budget + extra
	end
	for slot = 1, first + second do
		local behind = slot > first
		local i, n = slot, first
		if behind then
			i, n = slot - first, second
		end
		local variant, free = nil, 0
		if budget > 0 then
			variant, free = pickVariant(cp, slotClasses(i), used)
			if not variant and (cfg.waves or {}).enabled then -- (no such vehicle here: another, not a gap)
				variant, free = pickVariant(cp, { "TANK", "IFV", "APC", "ATGM", "RECON" }, used)
			end
		end
		if variant then
			local class = S.data.unitTypes.ground[variant].unitClass
			local size = groupSize(cp, enemy, class, math.min(free, budget))
			local lateral = lateralFor(i, n, cp, enemy)
			if driving then
				if sendUp(cp, enemy, variant, size, class, lateral, { slot = slot, wave = true }) then
					used[variant] = (used[variant] or 0) + size
					budget = budget - size
				end
			else
				local start, heading, good = standPoint(cp, enemy, class, lateral, false)
				local place = nil
				-- Spawned farther back, it drives up into its place: ground.deployBack m on
				-- every front (owner, 2026-12-02: "unit spawns a little further away to account
				-- to them immediately moving"), rc_frontfocus's main front startBack when that
				-- is farther (no line appears inside the other's guns).
				local back = good and math.max(cfg.deployBack or 0,
					RC.frontfocus and RC.frontfocus.startBack(cp, enemy) or 0) or 0
				if behind and good then
					back = cfg.waves.behind or 5000 -- (the second wave: it stays there until it is called)
				end
				if back > 0 then
					back = math.min(back, T.distance(start, cp.pos) * 0.6)
					local farBack, farGood = G.groundPoint(offset(start, heading, -back, 0))
					if farGood then
						place, start = start, farBack
					elseif behind then
						good = false
					end
				end
				if good then
					-- Never under enemy units or players (a redeploy after a capture).
					local clear = G.clearStart(cp.owner, start, heading, 1500)
					good, start = clear ~= nil, clear or start
				end
				-- IFV/APC groups bring a mechanised squad (it gets out once in place).
				local record = { kind = behind and "second" or "front", cp = cp.id, enemy = enemy.id, class = class, lateral = lateral, slot = slot }
				local points
				if behind then
					points = { waypoint(start, 0) } -- (its infantry mounts when it is called)
				else
					points = frontRoute(cp, enemy, class, lateral, start, record, place)
					attachSquad(cp, enemy, record)
				end
				if not good then
					G.stats.noGround = (G.stats.noGround or 0) + 1 -- sea or cliff all around: stays at the base
				elseif spawnGroup(cp.owner, variant, size, start, heading, points, record) then
					used[variant] = (used[variant] or 0) + size
					budget = budget - size
				end
			end
		end
	end
end

-- Fire support and the roadblock of one front, from what the lines left.
-- `noGuns`: the roadblock only (topUpFront has seen to the artillery).
local function deploySupport(cp, enemy, driving, noGuns)
	if T.armorTotal(cp) == 0 then
		return
	end
	local cfg = RC.config.ground
	local used = fielded(cp)
	-- Fire support: one artillery group well behind the line.
	local variant, free = nil, 0
	if not noGuns then
		variant, free = pickVariant(cp, { "ARTILLERY" }, used)
	end
	if variant and cfg.artillery and driving then
		local size = math.min(free, 3)
		if sendBattery(cp, enemy, variant, size) then
			used[variant] = (used[variant] or 0) + size
		end
	elseif variant and cfg.artillery then
		local lateral = rand(-1, 1) * cfg.groupSpacing
		local start, heading = standPoint(cp, enemy, "ARTILLERY", lateral, false)
		local size = math.min(free, 3)
		if spawnGroup(cp.owner, variant, size, start, heading, { waypoint(start, 0) },
			{ kind = "arty", cp = cp.id, enemy = enemy.id, class = "ARTILLERY", lateral = lateral }) then
			used[variant] = (used[variant] or 0) + size
		end
	end
	-- A roadblock on the own supply road behind the front (pillar 3: placed by the
	-- side itself, somewhere different every time).
	if cfg.roadblocks then
		local rbVariant, rbFree = pickVariant(cp, { "APC", "IFV", "RECON" }, used)
		local route = routeBetween(cp, enemy)
		local line = G.frontPosition(cp, enemy)
		local toFront = T.distance(cp.pos, line)
		local behind = rand(cfg.roadblockDistance[1], cfg.roadblockDistance[2])
		-- Commander EXT task ProtectSupplyRoutes (plan 11, B11): a vehicle to spare and
		-- room behind the line; its execute places the checkpoint.
		local H = RC.htn
		H.run(H.compound("ProtectSupplyRoutes", function()
			return { { H.primitive("PlaceRoadblock", function() return rbVariant and toFront - behind > 2500 end, nil, function()
			local p, heading = pointAlong(route, math.max(1500, toFront - behind))
			local record = { kind = "roadblock", cp = cp.id, enemy = enemy.id, class = "APC", lateral = 0 }
			-- A checkpoint on the road (rc_dress): barriers, boom, guard hut; the two
			-- vehicles watch the approach from off the road.
			local siteId = "RB|" .. cp.id .. "|" .. enemy.id
			local fit = RC.dress and RC.dress.placeSite(siteId,
				{ kind = "checkpoint", side = cp.owner, anchor = p, toward = cp.pos, heading = heading })
			if fit and fit.live and fit.live[1] then
				record.slots, record.dress = fit.live, { siteId }
				p = { x = fit.live[1].x, y = fit.live[1].y }
			else
				p = offset(p, heading, 0, rand(-60, 60))
			end
			local count, start, points = math.min(rbFree, 2), p, { waypoint(p, 0) }
			if driving then
				local leave = G.leaveFrom(cp, enemy, count, true)
				start, points, record.slots = nil, nil, nil
				if leave then
					start, record.slots = leave.start, leave.slots
					points = { waypoint(start, 0, "On Road"), waypoint(p, cfg.convoySpeed, "On Road") }
				end
			end
			if not (start and spawnGroup(cp.owner, rbVariant, count, start, heading, points, record))
				and record.dress then
				RC.dress.removeSite(siteId)
			end
			end) } }
		end), H.state())
	end
end

-- Front cycle without the despawn (owner 2026-11-30, long server run: "a tunguska
-- continually respawned on the frontlines"). Since the economy runs continuously the
-- front cycle comes every 30 minutes, and it ended in G.deploy: every line group,
-- fighting or not, was despawned and the whole line spawned again in place, so a
-- vehicle killed since the last cycle was back at once. Now live groups stay where they
-- are; a slot of the line that has no live group is refilled from the base's pool,
-- driving up from the base or its motorpool (G.leaveFrom). A SHORAD slot
-- waits ground.refill.shoradMinutes after its vehicle was lost. Artillery is refilled
-- the same way; roadblocks only at a full deploy (mission start, a capture).
G.shoradLostAt = {} -- front key -> mission time a SHORAD vehicle of that front was lost

local function liveFrontGroups(cp, enemy, kind)
	local out = {}
	for _, record in pairs(G.groups) do
		if record.kind == kind and record.cp == cp.id and record.enemy == enemy.id and liveCount(record) > 0 then
			out[#out + 1] = record
		end
	end
	return out
end

-- An enemy unit (players included) within `radius` of `p`? Owner 2026-11-30: as blue's
-- line pushed onto a red FOB, the redeploy spawned red vehicles under the players there.
-- `groundOnly`: enemy ground units only (not aircraft or helicopters flying past).
function G.enemyNear(side, p, radius, groundOnly)
	if not (world and world.searchObjects and Object and Object.Category and world.VolumeType) then
		return false
	end
	local own = D.sideId(side)
	local found = false
	local groundCategory = (Unit and Unit.Category and Unit.Category.GROUND_UNIT) or 2
	pcall(world.searchObjects, Object.Category.UNIT,
		{ id = world.VolumeType.SPHERE, params = { point = { x = p.x, y = land and land.getHeight and land.getHeight({ x = p.x, y = p.y }) or 0, z = p.y }, radius = radius } },
		function(unit)
			local ok, c = pcall(function() return unit:getCoalition() end)
			if ok and c and groundOnly then
				local okDesc, desc = pcall(function() return unit:getDesc() end)
				if okDesc and type(desc) == "table" and desc.category ~= nil and desc.category ~= groundCategory then
					return true -- (an aircraft or a helicopter: look on)
				end
			end
			if ok and c and c ~= 0 and c ~= own then
				found = true
				return false
			end
			return true
		end)
	return found
end

-- A spawn point clear of the enemy: `p` or a point farther back along -heading (up to
-- two more steps of `step` m), or nil.
local function clearStart(side, p, heading, step)
	local radius = (RC.config.ground.refill or {}).clearRadius or 1500
	for k = 0, 2 do
		local c = (k == 0) and p or (G.groundPoint(offset(p, heading, -step * k, 0)))
		if c and not G.enemyNear(side, c, radius) then
			return c
		end
	end
	G.stats.spawnsHeldBack = (G.stats.spawnsHeldBack or 0) + 1
	return nil
end
G.clearStart = clearStart

-- One front's missing line slots and artillery. Returns groups sent.
-- `wave`: the new line of a base that changed hands (no breakthrough while it is on its way).
local function topUpFront(cp, enemy, budget, wave)
	local cfg = RC.config.ground
	local refill = cfg.refill or {}
	local key = frontKey(cp, enemy)
	local live = liveFrontGroups(cp, enemy, "front")
	for _, kind in ipairs({ "reinforce", "second" }) do
		for _, record in ipairs(liveFrontGroups(cp, enemy, kind)) do
			live[#live + 1] = record -- (those on the road and the second wave fill a slot too)
		end
	end
	local onFront = 0
	for _, record in ipairs(live) do
		onFront = onFront + liveCount(record)
	end
	budget = budget - onFront
	local sent = 0
	if T.armorTotal(cp) == 0 then
		return 0
	end
	local stance = cp.stances[enemy.id] or "DEFENSIVE"
	local sizes = S.data.rules.groupSizesByStance[stance] or { 2, 4 }
	local used = fielded(cp)
	local _, maxUnits, slots = frontCaps(cp, enemy)
	-- Which slots still have a live group (a record from before slots were kept is
	-- matched by its class).
	local taken, matched = {}, {}
	for _, record in ipairs(live) do
		if record.slot and record.slot <= slots and not taken[record.slot] then
			taken[record.slot], matched[record] = true, true
		end
	end
	for _, record in ipairs(live) do
		if not matched[record] then
			for slot = 1, slots do
				if not taken[slot] then
					for _, class in ipairs(slotClasses(slot)) do
						if record.class == class then
							taken[slot], matched[record] = true, true
							break
						end
					end
				end
				if matched[record] then break end
			end
		end
	end
	for slot = 1, slots do
		if not taken[slot] and budget > 0 then
			local classes = slotClasses(slot)
			local isShorad = classes[1] == "SHORAD"
			local waited = D.now() - (G.shoradLostAt[key] or -math.huge) >= (refill.shoradMinutes or 30) * 60
			if not isShorad or waited then
				local variant, free = pickVariant(cp, classes, used)
				if variant then
					local class = S.data.unitTypes.ground[variant].unitClass
					local size = math.min(free, sizes[G.random(1, #sizes)], maxUnits, budget)
					if class == "SHORAD" then
						size = 1
					end
					if sendUp(cp, enemy, variant, size, class, lateralFor(slot, slots, cp, enemy), { slot = slot, wave = wave }) then
						used[variant] = (used[variant] or 0) + size
						budget = budget - size
						sent = sent + 1
					end
				end
			end
		end
	end
	-- Artillery: one group behind the line if none is left.
	if cfg.artillery and #liveFrontGroups(cp, enemy, "arty") == 0 then
		local variant, free = pickVariant(cp, { "ARTILLERY" }, used)
		if variant and sendBattery(cp, enemy, variant, math.min(free, 3)) then
			sent = sent + 1
		end
	end
	return sent
end

---------------------------------------------------------------------------
-- The second wave (owner, 2026-12-28: "almost all of the first frontline fighting happens
-- in the first 10 minutes", "only 2 waves that can randomly reinforce when the ai
-- commander feels like it or 40%", "the second wave should already be spawned at the
-- beginning of the mission and this should only be a beginning of the mission thing the
-- reinforcements for the front should come from bases"). At a mission's start a line stands with waves.first of
-- its groups; the rest wait waves.behind m behind it (kind "second"). They move up
-- together when the line is down to waves.callAt of its vehicles, when the commander
-- calls them (G.commanderCalls), or when the fight comes to them. While they wait or
-- move up the side is not broken through. Everything later comes from the bases
-- (G.leaveFrom). Not saved: every mission start deploys the lines anew.
---------------------------------------------------------------------------
G.waves = {} -- frontKey -> { full = the most vehicles its line had, at = when it was deployed }

-- How many of a line's groups stand in it and how many wait behind, of `slots` in all.
-- What counts are the groups the base has vehicles for (`budget` at most, `used`: those
-- out already): of 18 slots Golan 1973's bases fill 7. A line kept to waves.minGroups or
-- fewer by the unit budget stands whole; its second wave comes on top, from what the
-- base has beyond its other fronts' lines (the third value: vehicles over `budget`). A
-- quiet front has none.
function G.planWaves(cp, enemy, slots, budget, used)
	local cfg = RC.config.ground.waves or {}
	local key = frontKey(cp, enemy)
	G.waves[key] = nil
	if not cfg.enabled or (RC.frontfocus and RC.frontfocus.enabled() and RC.frontfocus.isQuiet(cp, enemy)) then
		return slots, 0, 0
	end
	local free = 0
	for variant, n in pairs(cp.armor) do
		local info = S.data.unitTypes.ground[variant]
		if info and info.unitClass ~= "ARTILLERY" and info.unitClass ~= "LOGISTICS" then
			free = free + math.max(0, n - (used[variant] or 0))
		end
	end
	local sizes = S.data.rules.groupSizesByStance[cp.stances[enemy.id] or "DEFENSIVE"] or { 2, 4 }
	local _, maxUnits = frontCaps(cp, enemy)
	local mean = 0
	for _, size in ipairs(sizes) do
		mean = mean + math.min(math.max(size, cfg.minUnits or 1), maxUnits) / #sizes
	end
	local groups = math.max(1, math.min(slots, math.ceil(math.min(free, budget) / mean)))
	local first = math.min(groups, math.max(cfg.minGroups or 1, math.ceil(groups * (cfg.first or 0.6))))
	G.waves[key] = { full = 0, at = D.now() }
	if first < groups then
		return first, groups - first, 0
	end
	local others = (#T.frontEnemies(cp) - 1) * ((RC.config.frontfocus or {}).thinGroups or 2) * maxUnits
	local spare = free - budget - others
	local second = math.min(math.ceil(slots * (1 / (cfg.first or 0.6) - 1)), math.floor(spare / math.max(1, mean)))
	if slots > groups or second < 1 then
		return slots, 0, 0 -- (the base has no more)
	end
	return slots, second, math.min(spare, second * maxUnits)
end

-- The groups of a side's second wave still waiting behind its line.
function G.secondWave(cp, enemy)
	local names = {}
	for name, record in pairs(G.groups) do
		if record.kind == "second" and record.cp == cp.id and record.enemy == enemy.id and liveCount(record) > 0 then
			names[#names + 1] = name
		end
	end
	table.sort(names)
	return names
end

-- Vehicles of the base that are not out. Counted per type, so infantry and other groups
-- that are not base armour do not use it up (Syria North: 10 to 20 vehicles per base,
-- and none were ever sent).
function G.spareVehicles(cp)
	local out, spare = fielded(cp), 0
	for variant, n in pairs(cp.armor) do
		spare = spare + math.max(0, n - (out[variant] or 0))
	end
	return spare
end

-- Does `cp`'s commander send the second wave now, line or no line? By chance, about once
-- in waves.commanderMinutes; his stance, main effort and doctrine move the odds.
local CALLS = { BREAKTHROUGH = 1.5, ELIMINATION = 1.25, AGGRESSIVE = 1.25, RETREAT = 0.5 }
function G.commanderCalls(cp, enemy, waited)
	local cfg = RC.config.ground.waves or {}
	local minutes = cfg.commanderMinutes
	if not minutes or minutes <= 0 or waited < (cfg.commanderFirst or 0) * 60
		or (RC.frontfocus and RC.frontfocus.load() == "slow") then
		return false
	end
	local chance = RC.config.ground.liveSeconds / (minutes * 60) * (CALLS[cp.stances[enemy.id]] or 1)
	local focus = S.commander and S.commander.focus and S.commander.focus[cp.owner]
	if focus and focus.cp == enemy.id then
		chance = chance * 1.5
	end
	chance = chance * (1 + (RC.personality.of(cp.owner).aggressiveness or 0) / 20)
	return G.random() < chance
end

-- One live tick of a side's second wave; `mine`: the vehicles on its line. Returns true
-- when it moves up now.
function G.secondTick(cp, enemy, mine)
	local cfg = RC.config.ground.waves or {}
	local names = G.secondWave(cp, enemy)
	if #names == 0 then
		return false
	end
	local key = frontKey(cp, enemy)
	local w = G.waves[key] or { full = 0, at = D.now() }
	G.waves[key] = w
	w.full = math.max(w.full, mine)
	local line = lineOf(cp, enemy)
	local why = nil
	if mine <= w.full * (cfg.callAt or 0.4) then
		why = "the line is down to"
	else
		for _, name in ipairs(names) do
			local p = leadPosition(name)
			local d = p and T.distance(p, line)
			if d and d < 2500 then
				why = "the fight has come to it, on the line"
			elseif d and d > (cfg.behind or 5000) * 2 + 2500 then
				why = "the line has moved on, with"
			end
		end
	end
	if not why and G.commanderCalls(cp, enemy, D.now() - w.at) then
		why = "its commander calls it, on the line"
	end
	if not why then
		return false
	end
	local vehicles = 0
	for _, name in ipairs(names) do
		local record = G.groups[name]
		vehicles = vehicles + liveCount(record)
		record.kind, record.wave, record.sentAt = "reinforce", true, D.now()
		record.moveSpeed, record.moveAction = RC.config.ground.advanceSpeed, "Rank"
		attachSquad(cp, enemy, record) -- an IFV/APC group brings its squad up mounted
		G.nextFrame("second wave", name, function() -- (one group a frame: a road search each)
			local r = G.groups[name]
			if r and r.enemy == enemy.id and (r.kind == "reinforce" or r.kind == "front") then
				G.moveTo(name, (standPoint(cp, enemy, r.class, r.lateral, false)), RC.config.ground.advanceSpeed, "Rank")
			end
		end)
	end
	G.stats.waves = (G.stats.waves or 0) + 1
	D.log(string.format("ground: the second wave of %s moves up to the %s front: %d groups (%d vehicles); %s %d vehicles",
		cp.name, enemy.name, #names, vehicles, why, mine))
	return true
end

-- Vehicles each front of one base may field, and the order to field them in. With
-- rc_frontfocus's main front: it goes first and may field what its caps hold, beyond
-- its share of the deployable, but leaves the base's other fronts what they field
-- (their share, at most their caps), so no front of the base is left empty.
local function lineBudgets(cp, enemies, shares)
	local FF = RC.frontfocus
	local budgets, order = {}, {}
	for i in ipairs(enemies) do
		budgets[i], order[i] = shares[i], i
	end
	if not (FF and FF.enabled()) then
		return budgets, order
	end
	local main = nil
	for i, enemy in ipairs(enemies) do
		if FF.isMain(cp, enemy) then
			main = i
		end
	end
	if not main then
		return budgets, order
	end
	local others = 0
	for i, enemy in ipairs(enemies) do
		if i ~= main then
			local g, u = frontCaps(cp, enemy)
			others = others + math.min(shares[i], g * u)
		end
	end
	budgets[main] = math.max(shares[main], math.min(FF.lineBudget(cp, enemies[main], shares[main]), T.armorTotal(cp) - others))
	table.remove(order, main)
	table.insert(order, 1, main)
	return budgets, order
end
G.lineBudgets = lineBudgets

-- The front cycle's end: refill what is missing, keep what lives (see above).
function G.topUp()
	local sent, fronts = 0, 0
	D.try("holding groups", G.wakeHolds)
	G.shares = G.shares or {}
	for _, cp in ipairs(S.cpList) do
		if cp.owner ~= "neutral" and cp.src.canDeployGroundUnits then
			local enemies = T.frontEnemies(cp)
			local shares = G.frontShares(cp, enemies)
			local budgets, order = lineBudgets(cp, enemies, shares)
			for _, i in ipairs(order) do
				local enemy = enemies[i]
				G.shares[frontKey(cp, enemy)] = shares[i]
				local ok, n = D.try("top up " .. cp.name, topUpFront, cp, enemy, budgets[i])
				sent = sent + ((ok and n) or 0)
				fronts = fronts + 1
			end
		end
	end
	G.stats.refills = (G.stats.refills or 0) + sent
	local counts = {}
	for _, record in pairs(G.groups) do
		counts[record.kind] = (counts[record.kind] or 0) + 1
	end
	D.log(string.format("ground: fronts topped up, %d groups sent from the rear; %d line groups, %d artillery, %d roadblocks, %d convoys",
		sent, counts.front or 0, counts.arty or 0, counts.roadblock or 0, counts.convoy or 0))
	return sent
end

-- Emplacements after a deploy: overrun where their base fell, dropped where their
-- front is gone, spawned (if not already out) otherwise. `only` limits it to the
-- emplacements of one base's fronts (a capture).
local function settleEmplacements(only)
	for i = #S.emplacements, 1, -1 do
		local e = S.emplacements[i]
		if not only or e.cp == only or e.enemy == only then
			local cp, enemy = S.cps[e.cp], S.cps[e.enemy]
			if cp and cp.owner ~= e.side then
				-- Its base fell: the enemy has it (not a silent despawn, owner).
				D.try("emplacement overrun", G.overrunEmplacement, e, "was lost with its base")
			elseif not cp or not enemy or enemy.owner == e.side then
				table.remove(S.emplacements, i) -- its front no longer exists (the enemy base was taken)
				G.forgetEmplacementDress(e)
				for name, record in pairs(G.groups) do
					if record.kind == "emplacement" and record.emplacement == e.id then
						G.sendHome(name, "the front has moved on") -- (its trucks drive back to the base)
						break
					end
				end
			else
				D.try("emplacement", G.spawnEmplacement, e)
			end
		end
	end
end

function G.deploy()
	local rc = routingCfg()
	local hold = rc.holdForSpread ~= false and RC.frontfocus and RC.frontfocus.enabled
		and RC.frontfocus.enabled() and timer and timer.scheduleFunction and true or false
	G.deploying, G.holdingRoutes = true, hold
	local ok, err = pcall(G.deployAll)
	G.deploying, G.holdingRoutes = false, false
	if hold and #G.heldRoutes > 0 then
		timer.scheduleFunction(function()
			D.try("held routes", G.releaseHeldRoutes)
			return nil
		end, nil, timer.getTime() + (rc.holdSeconds or 10))
	end
	if not ok then
		error(err, 0)
	end
end

function G.deployAll()
	despawnAll(true)
	G.push, G.movedSince, G.waves = {}, {}, {}
	G.blockedSince, G.siegeLogged, G.lastLineDist = {}, {}, {}
	local fronts = 0
	G.shares = {}
	G.deploying = true -- (rc_frontfocus: both sides of a hot front get the same caps)
	local ok, err = pcall(function()
		for _, cp in ipairs(S.cpList) do
			if cp.owner ~= "neutral" and cp.src.canDeployGroundUnits then
				-- Every front's line first, shared out; then artillery and roadblocks.
				local enemies = T.frontEnemies(cp)
				local shares = G.frontShares(cp, enemies)
				-- (rc_frontfocus's main front first, from its caps; see lineBudgets)
				local budgets, order = lineBudgets(cp, enemies, shares)
				for _, i in ipairs(order) do
					local enemy = enemies[i]
					G.shares[frontKey(cp, enemy)] = shares[i]
					D.try("deploy " .. cp.name, deployLine, cp, enemy, budgets[i], (RC.config.ground.leave or {}).opening == false)
					fronts = fronts + 1
				end
				for _, enemy in ipairs(enemies) do
					D.try("deploy support " .. cp.name, deploySupport, cp, enemy, (RC.config.ground.leave or {}).opening == false)
				end
			end
		end
	end)
	G.deploying = false
	if not ok then
		error(err, 0)
	end
	settleEmplacements()
	local counts = {}
	for _, record in pairs(G.groups) do
		counts[record.kind] = (counts[record.kind] or 0) + 1
	end
	D.log(string.format("ground: %d fronts; %d line groups, %d artillery, %d roadblocks, %d convoys",
		fronts / 2, counts.front or 0, counts.arty or 0, counts.roadblock or 0, counts.convoy or 0))
	for _, cp in ipairs(S.cpList) do
		if cp.owner == "blue" then
			for _, enemy in ipairs(T.frontEnemies(cp)) do
				D.log(string.format("ground: front %s (%s, %d deployable, %d line, %d on this front, strength %.2f) vs %s (%s, %d deployable, %d line, %d on this front, strength %.2f), line %+.1f km",
					cp.name, cp.stances[enemy.id] or "DEFENSIVE", T.deployable(cp), T.lineDeployable(cp), G.shares[frontKey(cp, enemy)] or 0, cp.strength or 0,
					enemy.name, enemy.stances[cp.id] or "DEFENSIVE", T.deployable(enemy), T.lineDeployable(enemy), G.shares[frontKey(enemy, cp)] or 0,
					enemy.strength or 0, shiftOf(cp, enemy) / 1000))
			end
		end
	end
end

---------------------------------------------------------------------------
-- A captured base: nobody despawns (owner, 2026-12-29: "When zones are captured none of
-- the units should despawn, they should continue on to the next one"). Until then every
-- group tied to the base was taken out and new ones drove up from the bases. Now, one
-- group a frame:
--   the side that took it  its groups at that front go on to the captured base's next
--                          front (spread over its fronts), else to the nearest own front;
--                          their vehicles are the captured base's from then on
--   the side that lost it  its groups fall back to the line of the base they retreat to
--   supply trucks          turn round and drive home
-- With no front to go to within capture.carryOnKm (men on foot: carryOnFootKm) a group
-- holds where it is, and goes on when its base has a front again (G.wakeHolds). Carriers
-- pick their squad up first. The base's own sites (SAMs, armour: never inside the
-- captured zone, or it could not fall) stay and fight on: G.capture.
---------------------------------------------------------------------------

-- Off the script's books; its units stay in DCS (a side that has no base left).
local function letGo(name)
	local record = G.groups[name]
	for unitName in pairs(record and record.units or {}) do
		G.unitGroup[unitName] = nil
	end
	G.groups[name] = nil
end

-- The front a group standing at `p` goes to from base `cp`: base, enemy. `sent`: vehicles
-- sent to each front so far; every front of `cp` gets its part, the nearest first.
function G.nextFront(side, cp, p, sent, reach)
	local function pick(base, balance)
		local best, bestScore = nil, math.huge
		if base and base.owner == side and base.src.canDeployGroundUnits then
			for _, enemy in ipairs(T.frontEnemies(base)) do
				local d = T.distance(p, (lineOf(base, enemy)))
				local score = d + (balance and (sent[frontKey(base, enemy)] or 0) * 1e6 / (4 + T.deployable(enemy)) or 0)
				if d <= reach and score < bestScore then
					best, bestScore = enemy, score
				end
			end
		end
		return best, bestScore
	end
	local enemy = pick(cp, true)
	if enemy then
		return cp, enemy
	end
	local best, bestEnemy, bestScore = nil, nil, math.huge
	for _, other in ipairs(T.cpsOf(side)) do
		local e, score = pick(other, false)
		if e and score < bestScore then
			best, bestEnemy, bestScore = other, e, score
		end
	end
	return best, bestEnemy
end

local FOOT = { infantry = true, assault = true }
local GUNS = { arty = true, artyconvoy = true }

-- Moves a group's vehicles (or men) from one base's books to another's.
local function rebook(record, from, to)
	if not from or not to or from == to then
		return
	end
	if FOOT[record.kind] then
		local n = record.airborne and 0 or liveCount(record)
		if from.infantry then
			from.infantry = math.max(0, from.infantry - n)
		end
		if to.infantry then
			to.infantry = to.infantry + n
		end
		return
	end
	for _, variant in pairs(record.units) do
		if (from.armor[variant] or 0) > 0 then
			from.armor[variant] = (from.armor[variant] > 1) and (from.armor[variant] - 1) or nil
			to.armor[variant] = (to.armor[variant] or 0) + 1
		end
	end
	local sq = record.squad
	if sq and sq.state == "mounted" and from.infantry and to.infantry then
		from.infantry, to.infantry = math.max(0, from.infantry - sq.size), to.infantry + sq.size
	end
end

-- Sends one group to the front `base` - `enemy` (nil: it holds where it is, as `base`'s).
local function sendOn(name, record, base, enemy)
	local cfg = RC.config.ground
	for _, field in ipairs({ "slot", "hunting", "flank", "flankTarget", "target", "routeLater", "roadPick", "noWay", "mvPos", "mvAt",
		"stuckFlips", "lastPos", "lastMoveAt", "stuckTries", "road", "to", "state", "station", "home", "homeBound", "withdraw",
		"roadUntil", "directUntil", "troubleUntil", "arriving", "arrived", "fallingBack", "retreating" }) do
		record[field] = nil
	end
	record.cp, record.enemy = base.id, enemy and enemy.id or nil
	if record.kind == "assault" then
		record.airborne = true -- (landed by helicopter: not drawn from a base's men)
	end
	local foot, guns = FOOT[record.kind] or record.class == "INFANTRY", GUNS[record.kind] or record.class == "ARTILLERY"
	if not enemy then
		record.kind = "hold"
		return
	end
	record.lateral = rand(-1.5, 1.5) * cfg.groupSpacing
	record.sentAt = D.now()
	if foot then
		record.kind, record.class, record.fallingBack = "infantry", "INFANTRY", true
	elseif guns then
		record.kind, record.class, record.arriving = "arty", "ARTILLERY", true
	else
		-- (`wave`: until it is there, or for leave.arriveMinutes, the enemy does not break through)
		record.kind, record.wave = "reinforce", true
		record.moveSpeed, record.moveAction = cfg.advanceSpeed, "Rank"
	end
	G.nextFrame("carry on", name, function()
		local r = G.groups[name]
		if r ~= record or r.enemy ~= enemy.id or r.cp ~= base.id then
			return
		end
		if foot then
			if not (r.carrier and G.groups[r.carrier]) then -- (its carrier comes for it)
				walk(name, infantryTarget(base, enemy, r.lateral))
			end
			return
		end
		local sq = r.squad
		if sq and sq.state == "dismounted" and sq.group and G.groups[sq.group] and startPickup(name, r, "it moves on") then
			return
		elseif sq and sq.state == "pickup" then
			return -- (afterPickup sends it to its new place)
		end
		G.moveTo(name, (standPoint(base, enemy, r.class, r.lateral, false)), cfg.advanceSpeed, guns and "Off Road" or "Rank")
	end)
end

-- Every group tied to a base that just changed hands (cp.owner is the new side already).
-- `retreat`: the base its old side falls back to, or nil. Returns the vehicles that came
-- to the captured base's books: { [base id] = { [variant] = n } } by where they came from.
function G.carryOn(cp, oldOwner, retreat)
	local ccfg = RC.config.capture
	local names, came, sent = {}, {}, {}
	for name, record in pairs(G.groups) do
		if liveCount(record) > 0 and (record.cp == cp.id or record.enemy == cp.id or record.to == cp.id or record.home == cp.id) then
			names[#names + 1] = name
		end
	end
	table.sort(names)
	local n = { on = 0, back = 0, hold = 0, home = 0 }
	for _, name in ipairs(names) do
		local record = G.groups[name]
		local p = leadPosition(name) or cp.pos
		local reach = ((FOOT[record.kind] or record.class == "INFANTRY") and (ccfg.carryOnFootKm or 25) or (ccfg.carryOnKm or 120)) * 1000
		local won = record.side == cp.owner
		if RC.convoyOps and (record.kind == "attackconvoy" or record.kind == "artyconvoy") then
			local took = won and record.kind == "attackconvoy"
			G.stats.attackCaptures = (G.stats.attackCaptures or 0) + (took and 1 or 0)
			RC.convoyOps.finished(name, record, took and "took" or "recalled")
		end
		if record.kind == "emplacement" or (record.kind == "convoy" and record.to ~= cp.id) then
			n.other = (n.other or 0) + 1 -- (settleEmplacements sees to a motorpool's trucks; a convoy to another base drives on)
		elseif record.kind == "convoy" or record.kind == "repair" or (record.kind == "withdraw" and record.home == cp.id) then
			if not won then
				-- Its base, or where it was going, is lost: its load and its trucks go home.
				local source = S.cps[record.cp]
				local home = (source and source.owner == record.side) and source or retreat
				G.returnLoad(record)
				if record.big and RC.convoyOps then
					RC.convoyOps.finished(name, record, "recalled")
				end
				if home then
					record.kind, record.home, record.sentAt, record.homeBound, record.enemy = "withdraw", home.id, D.now(), nil, nil
					record.cp, record.fuel, record.ammo, record.road = home.id, 0, 0, nil
					homeward(name, record)
					n.home = n.home + 1
				else
					letGo(name)
				end
			end
		elseif record.kind ~= "withdraw" then
			local start = won and cp or retreat
			if not start then
				letGo(name) -- (the side holds nothing any more)
			else
				local from = S.cps[record.cp]
				local base, enemy
				if not won then
					for _, other in ipairs(T.frontEnemies(retreat)) do
						if other == cp and retreat.src.canDeployGroundUnits then
							base, enemy = retreat, cp
						end
					end
				end
				if not base then
					base, enemy = G.nextFront(record.side, start, p, sent, reach)
				end
				base = base or start
				if won then
					rebook(record, from, base)
					if base == cp and from and from ~= cp and not FOOT[record.kind] then
						came[from.id] = came[from.id] or {}
						for _, variant in pairs(record.units) do
							came[from.id][variant] = (came[from.id][variant] or 0) + 1
						end
					end
				else
					rebook(record, retreat, base) -- (the lost base's vehicles are `retreat`'s already)
				end
				if enemy then
					local key = frontKey(base, enemy)
					sent[key] = (sent[key] or 0) + liveCount(record)
					n[won and "on" or "back"] = n[won and "on" or "back"] + 1
				else
					n.hold = n.hold + 1
				end
				sendOn(name, record, base, enemy)
				if not won then
					record.retreating = cp.id -- (on its way out through the base it does not take it back: captureCheck)
				end
			end
		end
	end
	D.log(string.format("ground: %s changed hands: %d %s groups go on to the next front, %d %s groups fall back, %d hold where they are, %d drive home",
		cp.name, n.on, cp.owner, n.back, tostring(oldOwner), n.hold, n.home))
	return came
end

-- Groups that held for want of a front: off to their base's front once it has one.
function G.wakeHolds()
	local names, sent = {}, {}
	for name, record in pairs(G.groups) do
		if record.kind == "hold" and liveCount(record) > 0 then
			names[#names + 1] = name
		end
	end
	table.sort(names)
	for _, name in ipairs(names) do
		local record = G.groups[name]
		local cp, p = S.cps[record.cp], leadPosition(name)
		if cp and cp.owner == record.side and p then
			local ccfg = RC.config.capture
			local base, enemy = G.nextFront(record.side, cp, p, sent,
				(record.class == "INFANTRY" and (ccfg.carryOnFootKm or 25) or (ccfg.carryOnKm or 120)) * 1000)
			if enemy then
				rebook(record, cp, base)
				record.kind = (record.class == "INFANTRY") and "infantry" or "front"
				sendOn(name, record, base, enemy)
				sent[frontKey(base, enemy)] = (sent[frontKey(base, enemy)] or 0) + liveCount(record)
			end
		end
	end
	return #names
end

-- After a capture only the fronts of the captured base have changed: the bases on
-- either side of them make up what their lines miss, by road, once the groups that were
-- there have their new places (G.carryOn); every other front keeps its groups and its push.
function G.redeployAfterCapture(captured)
	local id = captured.id
	G.shares = G.shares or {}
	for _, field in ipairs({ "push", "movedSince", "blockedSince", "siegeLogged", "lastLineDist", "shares", "waves" }) do
		local list = G[field] or {}
		local stale = {}
		for key in pairs(list) do
			local a, b = string.match(key, "^(.-)|(.*)$")
			if a == id or b == id then
				stale[#stale + 1] = key
			end
		end
		for _, key in ipairs(stale) do
			list[key] = nil
		end
	end
	local bases = { captured }
	for _, other in ipairs(captured.connected or {}) do
		bases[#bases + 1] = S.cps[other]
	end
	local fronts = 0
	for _, cp in ipairs(bases) do
		if cp and cp.owner ~= "neutral" and cp.src.canDeployGroundUnits then
			local enemies = T.frontEnemies(cp)
			local shares = G.frontShares(cp, enemies)
			local changed = {}
			for i, enemy in ipairs(enemies) do
				if cp == captured or enemy == captured then
					G.shares[frontKey(cp, enemy)] = shares[i]
					D.try("deploy " .. cp.name, topUpFront, cp, enemy, shares[i], true)
					changed[#changed + 1] = enemy
					fronts = fronts + 1
				end
			end
			for _, enemy in ipairs(changed) do
				D.try("deploy support " .. cp.name, deploySupport, cp, enemy, true, true)
			end
		end
	end
	settleEmplacements(id)
	D.try("holding groups", G.wakeHolds)
	local counts = {}
	for _, record in pairs(G.groups) do
		counts[record.kind] = (counts[record.kind] or 0) + 1
	end
	D.log(string.format("ground: capture of %s: %d new front sides made up; %d line groups (%d on the way), %d artillery, %d roadblocks, %d convoys on the map",
		captured.name, fronts, counts.front or 0, counts.reinforce or 0, counts.arty or 0, counts.roadblock or 0, counts.convoy or 0))
end

---------------------------------------------------------------------------
-- Supply convoys: bought vehicles reach a base by road from a rear base. The enemy
-- commander can interdict them (InterdictReinforcements). Orders stay "pending" at
-- the destination until a convoy arrives, so nothing extra needs saving.
---------------------------------------------------------------------------

-- The friendly connected base farthest from any enemy base, if it is a better
-- (more rearward) place than `cp` itself; nil means "delivered on the spot".
-- Where the vehicles bought for `cp` drive from: only a front base gets them by
-- convoy, from the nearest hub next to it (owner: convoys run the short routes; the
-- rear is simulated, so bought vehicles reach rear bases and hubs at once).
function G.convoySource(cp)
	if not T.hasActiveFront(cp) then
		return nil
	end
	local source, best = nil, math.huge
	for _, id in ipairs(cp.connected) do
		local other = S.cps[id]
		if other and other.owner == cp.owner and (cp.routes[id] or RC.logistics.convoyPath(other, cp))
			and other.src.canDeployGroundUnits
			and not T.hasActiveFront(other) and RC.logistics.tierOf(other) == 1 then
			local d = T.distance(other.pos, cp.pos)
			if d < best then
				source, best = other, d
			end
		end
	end
	return source
end

-- Staggered convoy starts (owner, MP test: supply convoys spawned on top of one
-- another). A convoy whose start is within ground.convoySpawnSpacing of a start used
-- or booked less than ground.convoySpawnGap seconds ago waits in G.convoyQueue; the
-- queue is worked at every dispatch (each ground.liveSeconds). Queued convoys have
-- their load taken already; they are not saved over a restart.
G.convoyStarts = {} -- { pos, at }: recent and booked convoy starts
G.convoyQueue = {} -- { at, side, variant, count, start, heading, points, record, text }
G.stats.convoysQueued = 0

-- Books a start; returns the seconds until it is free.
local function bookConvoyStart(start)
	local cfg = RC.config.ground
	local gap, spacing = cfg.convoySpawnGap or 0, cfg.convoySpawnSpacing or 0
	local now = D.now()
	local at = now
	local keep = {}
	for _, booked in ipairs(G.convoyStarts) do
		if booked.at + gap > now then
			keep[#keep + 1] = booked
			if T.distance(booked.pos, start) < spacing then
				at = math.max(at, booked.at + gap)
			end
		end
	end
	keep[#keep + 1] = { pos = start, at = at }
	G.convoyStarts = keep
	return at - now
end

local function hasConvoyTo(cp)
	for _, record in pairs(G.groups) do
		if record.kind == "convoy" and record.to == cp.id then
			return true
		end
	end
	for _, job in ipairs(G.convoyQueue) do
		if job.record.to == cp.id then
			return true
		end
	end
	return false
end

-- Bought vehicles on the way to `cp`: how many of each type, and when the last convoy left.
local function vehiclesOnRoad(cp)
	local out, last = {}, nil
	local function add(record, at)
		if record.kind == "convoy" and record.to == cp.id then
			last = math.max(last or -1e9, at or 0)
			for variant, n in pairs(record.cargo or {}) do
				out[variant] = (out[variant] or 0) + n
			end
		end
	end
	for _, record in pairs(G.groups) do
		add(record, record.sentAt)
	end
	for _, job in ipairs(G.convoyQueue) do
		add(job.record, job.at)
	end
	return out, last
end

-- Road points for a chain of bases, and the ids of the routes it uses.
local function pathRoute(path)
	local points, ids = {}, {}
	for i = 1, #path - 1 do
		local leg = routeBetween(path[i], path[i + 1], true)
		for j = (i == 1) and 1 or 2, #leg do
			points[#points + 1] = leg[j]
		end
		local routeId = path[i].routes[path[i + 1].id]
		if routeId then
			ids[routeId] = true
		end
	end
	return points, ids
end

-- Supply sites a convoy can load at (owner: most convoys should come from the
-- infrastructure, not the airfield): what each one holds.
local SUPPLY_SITES = { ammo = "ammo", factory = "ammo", fuel = "fuel", derrick = "fuel", ware = "both" }
G.stats.fromSites, G.stats.flownInstead, G.stats.longDrives = 0, 0, 0
G.flyNote = {} -- cp id -> when "no aircraft, the convoy drives" was last logged

-- A living supply site of `supplier` to start a convoy for `cp` from, or nil
-- (logistics.convoyFromInfrastructure of the time, when the base has one). Not one
-- within infrastructureMinDistance of the destination, nor one far behind the base.
-- The kind of site follows the bigger part of the load.
function G.infrastructureSite(supplier, cp, fuelNeed, ammoNeed)
	local lcfg = RC.config.logistics
	if not lcfg.convoyFromInfrastructure or lcfg.convoyFromInfrastructure <= 0
		or G.random() >= lcfg.convoyFromInfrastructure then
		return nil
	end
	local want = (ammoNeed >= fuelNeed) and "ammo" or "fuel"
	local baseDistance = T.distance(supplier.pos, cp.pos)
	local preferred, any = {}, {}
	for _, id in ipairs(supplier.objectives or {}) do
		local objective = S.objectives[id]
		local holds = objective and SUPPLY_SITES[objective.category]
		if holds and objective.owner == supplier.owner and objective.pos and not (objective.src and objective.src.seaObject)
			and (S.unitCounts(objective)) > 0 then
			local d = T.distance(objective.pos, cp.pos)
			if d > lcfg.infrastructureMinDistance and d <= baseDistance + lcfg.infrastructureBehind then
				any[#any + 1] = objective
				if holds == want or holds == "both" then
					preferred[#preferred + 1] = objective
				end
			end
		end
	end
	local list = (#preferred > 0) and preferred or any
	if #list == 0 then
		return nil
	end
	-- The site nearest the base it supplies (owner: convoys close to the front bases).
	table.sort(list, function(a, b)
		local da, db = T.distance(a.pos, cp.pos), T.distance(b.pos, cp.pos)
		if da ~= db then
			return da < db
		end
		return tostring(a.id) < tostring(b.id)
	end)
	return list[1]
end

-- Where a convoy from a supply site starts (owner, 2026-12-02: "find out why these
-- backline supply convoys are stuck"). The old start was the road point nearest the
-- site's centre: at a tank farm or a depot that is a road between the tanks, the
-- trucks stood among the target buildings and statics (and a road through them is
-- blocked for DCS), so they never got going, were sent again from the same place,
-- recalled 24 minutes later, and the next convoy came to the same spot.
-- Now: a road point clear of the site (logistics.siteStart.clear metres beyond its
-- farthest target, at least minRadius from its centre) from which DCS finds a road
-- to the convoy's route; else the point of the route itself nearest the site. The
-- road found is part of the convoy's road, so the column stands on it. A start is
-- found once per site and mission; a site whose convoy got stuck anyway is not
-- used for siteStart.badSeconds (the convoy loads at the base instead).
G.siteStarts = {} -- site id -> { start = point, path = { points to the join }, join = route index } or false
G.badSites = {} -- site id -> time until which convoys do not start there
G.stats.siteStartsClear, G.stats.siteStartsOnRoute = 0, 0

local function siteStartCfg()
	return RC.config.logistics.siteStart or {}
end

-- The site's centre and the farthest of its targets from it.
local function siteFootprint(site)
	local radius = 0
	for _, group in ipairs(site.groups or {}) do
		for _, unit in ipairs(group.units or {}) do
			local p = unit.src and unit.src.pos
			if p then
				radius = math.max(radius, T.distance(p, site.pos))
			end
		end
	end
	return radius
end

-- True when `p` is at least `clear` metres from every target of the site.
local function clearOfSite(site, p, clear)
	for _, group in ipairs(site.groups or {}) do
		for _, unit in ipairs(group.units or {}) do
			local q = unit.src and unit.src.pos
			if q and T.distance(p, q) < clear then
				return false
			end
		end
	end
	return true
end

-- The route point a convoy from `p` joins: the nearest one before the destination.
local function joinIndex(p, route)
	local join, best = 1, math.huge
	for i = 1, #route - 1 do
		local d = T.distance(p, route[i])
		if d < best then
			join, best = i, d
		end
	end
	return join, best
end

-- DCS's road way from a to b, thinned to points `step` m apart, or false when DCS
-- finds none, nil when the call is not there (the test stub).
local function roadPath(a, b, step)
	if not (land and land.findPathOnRoads) then
		return nil
	end
	local ok, path = pcall(land.findPathOnRoads, "roads", a.x, a.y, b.x, b.y)
	if not ok or type(path) ~= "table" or #path < 2 then
		return false
	end
	local out = { { x = path[1].x, y = path[1].y } }
	for i = 2, #path do
		local q = { x = path[i].x, y = path[i].y }
		if i == #path or T.distance(out[#out], q) >= step then
			out[#out + 1] = q
		end
	end
	-- (a path that ends far from b did not find the way)
	if T.distance(out[#out], b) > 500 then
		return false
	end
	return out
end

-- The point of the route nearest `p` (on a segment, not only at a vertex), its
-- segment index and the distance.
local function nearestOnRoute(p, route)
	local bestPoint, bestIndex, best = route[1], 1, math.huge
	for i = 1, #route - 2 do -- (not the last segment: never the destination itself)
		local a, b = route[i], route[i + 1]
		local dx, dy = b.x - a.x, b.y - a.y
		local len2 = dx * dx + dy * dy
		local t = (len2 > 0) and math.max(0, math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / len2)) or 0
		local q = { x = a.x + dx * t, y = a.y + dy * t }
		local d = T.distance(p, q)
		if d < best then
			bestPoint, bestIndex, best = q, i, d
		end
	end
	return bestPoint, bestIndex, best
end

-- Finds the start for a site on `route` (once per site and mission).
local function findSiteStart(site, route)
	local cfg = siteStartCfg()
	local clear = cfg.clear or 150
	local radius = math.max(cfg.minRadius or 300, siteFootprint(site) + clear)
	local snap = RC.config.logistics.infrastructureRoadSnap or 2500
	local p = site.pos
	local candidates = {}
	if land and land.getClosestPointOnRoads then
		local seen = {}
		for _, r in ipairs({ radius, radius * 1.6, radius * 2.5 }) do
			local n = cfg.directions or 12
			for k = 0, n - 1 do
				local a = k * 2 * math.pi / n
				local probe = { x = p.x + math.cos(a) * r, y = p.y + math.sin(a) * r }
				local ok, rx, ry = pcall(land.getClosestPointOnRoads, "roads", probe.x, probe.y)
				if ok and rx and ry then
					local q = { x = rx, y = ry }
					local key = math.floor(rx / 25) .. ":" .. math.floor(ry / 25)
					local d = T.distance(q, p)
					if not seen[key] and d >= radius and d <= snap and clearOfSite(site, q, clear) and G.dry(q) then
						seen[key] = true
						local join, toRoute = joinIndex(q, route)
						candidates[#candidates + 1] = { point = q, join = join, score = toRoute + 0.5 * d }
					end
				end
			end
		end
	end
	table.sort(candidates, function(a, b)
		if a.score ~= b.score then
			return a.score < b.score
		end
		return a.point.x < b.point.x
	end)
	-- The best few: the first from which DCS finds a road to the route.
	for i = 1, math.min(#candidates, cfg.pathTries or 4) do
		local c = candidates[i]
		local path = roadPath(c.point, route[c.join], 100)
		if path ~= false then
			G.stats.siteStartsClear = G.stats.siteStartsClear + 1
			return { start = c.point, path = path or { c.point, route[c.join] }, join = c.join }
		end
	end
	-- None: the convoy's own road where it passes the site, if near enough and clear.
	local q, index, d = nearestOnRoute(p, route)
	if d <= snap and clearOfSite(site, q, clear) then
		G.stats.siteStartsOnRoute = G.stats.siteStartsOnRoute + 1
		return { start = q, path = { q }, join = index + 1 }
	end
	return false
end

-- The road for a convoy loading at `site`: its start, the road to the base route
-- and on along the route. Nil: no good start (the convoy loads at the base).
function G.siteRoute(site, route)
	if #route < 2 or (G.badSites[site.id] or 0) > D.now() then
		return nil
	end
	local key = tostring(site.id) .. "|" .. tostring(math.floor(route[#route].x)) .. "|" .. tostring(math.floor(route[#route].y))
	local found = G.siteStarts[key]
	if found == nil then
		found = findSiteStart(site, route)
		G.siteStarts[key] = found
		if found then
			moveLog(string.format("ground: convoys from %s start %.0f m from it%s", site.name,
				T.distance(found.start, site.pos), (#found.path <= 1) and ", on their road past it" or ", clear of its targets"))
		else
			D.log(string.format("ground: no clear road start near %s; its convoys load at the base", site.name))
		end
	end
	if not found then
		return nil
	end
	local out = {}
	for _, q in ipairs(found.path) do
		out[#out + 1] = { x = q.x, y = q.y }
	end
	for i = found.join, #route do
		if T.distance(out[#out], route[i]) > 1 then
			out[#out + 1] = route[i]
		end
	end
	if #out < 2 then
		return nil
	end
	return out
end

-- A convoy from a site that got stuck: that site is not a start for a while.
function G.siteStuck(siteId)
	if siteId then
		G.badSites[siteId] = D.now() + (siteStartCfg().badSeconds or 7200)
		for key in pairs(G.siteStarts) do
			if string.sub(key, 1, #tostring(siteId) + 1) == tostring(siteId) .. "|" then
				G.siteStarts[key] = nil -- found again once the ban is over
			end
		end
	end
end

-- How far along its road a convoy that loads at the base itself starts: clear of an
-- airfield (logistics.airfieldConvoyStart), 800 m from a FOB or FARP.
local function baseStartDistance(base, route)
	local d = 800
	if base and base.type == "airbase" then
		d = RC.config.logistics.airfieldConvoyStart or d
	end
	d = math.max(0, d - T.distance(base and base.pos or route[1], route[1])) -- (most roads begin outside the base)
	return math.min(d, 0.4 * routeLength(route))
end
G.baseStartDistance = baseStartDistance

-- Is a supply flight already on its way to `cp`?
local function flightInbound(cp)
	for _, entry in ipairs(RC.air.active or {}) do
		if entry.airlift and entry.airlift.destination == cp and not entry.delivered then
			return true
		end
	end
	return false
end
G.flightInbound = flightInbound

-- A haul too long for the road (logistics.maxConvoySeconds): the load is flown in
-- from the stock of a rear base by helicopter or transport plane. Returns true if
-- a flight was sent.
function G.flyInstead(cp, seconds)
	local logistics = RC.logistics
	local side = cp.owner
	local taken = { fuel = 0, ammo = 0 }
	local minutes = math.floor(seconds / 60 + 0.5)
	local sent = RC.air.airlift({
		side = side, pos = cp.pos, destination = cp, kind = "longHaul",
		name = string.format("supplies for %s (%d min by road)", cp.name, minutes),
		canSource = function(base, tons)
			local fuel, ammo = logistics.spare(base)
			return base ~= cp and not T.hasActiveFront(base) and fuel + ammo >= tons
		end,
		onLaunch = function(base, tons)
			taken.fuel, taken.ammo = logistics.take(base, tons)
		end,
		onArrive = function()
			if cp.owner == side then
				logistics.deliver(cp, taken.fuel, taken.ammo)
				logistics.arrived(cp)
				D.log(string.format("logistics: %.0f t of supplies flown in to %s instead of a %d min drive",
					taken.fuel + taken.ammo, cp.name, minutes))
			end
		end,
	})
	if sent then
		G.stats.flownInstead = G.stats.flownInstead + 1
	end
	return sent
end

-- Bought vehicles on a drive longer than maxConvoySeconds (owner, Dust To Dust: red's
-- 25 vehicles for FOB Fars Border rode an 83-minute convoy that started over at every
-- mission start): a transport helicopter flies one light vehicle to the base, a cargo
-- plane up to logistics.vehicleAirlift.planeTons (or one tank) if the base is an
-- airfield (owner, 2026-12-29: no planes for FARPs and FOBs). The vehicles stay on order
-- until the flight arrives; a flight that is lost loses nothing but the flight.
-- Returns true if a flight was sent.
local function vehicleTons(variant)
	local cfg = RC.config.logistics.vehicleAirlift
	local info = S.data.unitTypes.ground[variant]
	return (info and cfg.tons[info.unitClass]) or cfg.tons.default
end

-- Which ordered vehicles fit in `tons` (heaviest first; a plane takes one tank alone).
function G.vehiclesFitting(cp, tons, plane)
	local list = {}
	for variant, n in pairs(cp.pendingOrders or {}) do
		local info = S.data.unitTypes.ground[variant]
		if info and n > 0 then
			list[#list + 1] = { variant = variant, n = n, t = vehicleTons(variant), tank = info.unitClass == "TANK" }
		end
	end
	table.sort(list, function(a, b)
		if a.t ~= b.t then
			return a.t > b.t
		end
		return a.variant < b.variant
	end)
	local load, left, count = {}, tons, 0
	for _, item in ipairs(list) do
		if item.tank then
			if plane and count == 0 then
				load[item.variant] = 1 -- one tank fills a cargo plane
				return load, 1
			end
		else
			local k = math.min(item.n, math.floor(left / item.t))
			if k > 0 then
				load[item.variant] = k
				left = left - k * item.t
				count = count + k
			end
		end
	end
	return load, count
end

function G.flyVehicles(cp, seconds)
	local cfg = RC.config.logistics.vehicleAirlift
	if not (cfg and cfg.enabled) then
		return false
	end
	local side = cp.owner
	local minutes = math.floor(seconds / 60 + 0.5)
	local loaded = {}
	local sent = RC.air.airlift({
		side = side, pos = cp.pos, destination = cp, kind = "vehicles",
		heliTons = cfg.heliTons, planeTons = cfg.planeTons,
		name = string.format("vehicles for %s (%d min by road)", cp.name, minutes),
		canSource = function(base, tons)
			local _, n = G.vehiclesFitting(cp, tons, tons >= cfg.planeTons)
			return base ~= cp and n > 0
		end,
		onLaunch = function(base, tons)
			loaded = G.vehiclesFitting(cp, tons, tons >= cfg.planeTons)
		end,
		onArrive = function()
			if cp.owner ~= side then
				return
			end
			local got, parts = 0, {}
			for variant, n in pairs(loaded) do
				local pending = cp.pendingOrders[variant] or 0
				local take = math.min(n, pending)
				if take > 0 then
					cp.pendingOrders[variant] = (pending - take > 0) and (pending - take) or nil
					cp.armor[variant] = (cp.armor[variant] or 0) + take
					got = got + take
					parts[#parts + 1] = take .. " " .. variant
				end
			end
			if got > 0 then
				S.touch()
				G.stats.vehiclesFlown = (G.stats.vehiclesFlown or 0) + got
				D.log(string.format("logistics: %s flown in to %s instead of a %d min drive",
					table.concat(parts, ", "), cp.name, minutes))
				RC.commander.requestPlan()
			end
		end,
	})
	return sent
end

-- The big supply convoy (owner, 2026-12-02: "make one big 10-15 vehicle convoy and
-- have it as a sort of objective like the foothold supply ... convoys"; "replace",
-- "1 hour cooldown"): convoyOps.supply when it is on, else nil (the small runs).
G.nextBig = {} -- side -> earliest time of that side's next big supply convoy
function G.bigSupply()
	local c = RC.config.convoyOps
	local b = c and c.enabled and c.supply
	return (b and b.enabled) and b or nil
end

function G.nextBigAt(side)
	if not G.nextBig[side] then
		G.nextBig[side] = (G.startedAt or D.now()) + ((G.bigSupply() or {}).firstSeconds or 300)
	end
	return G.nextBig[side]
end

-- The big convoy's column: trucks with `escorts` air defence vehicles of the faction
-- (AAA or SHORAD) spread through it. Nil: trucks only.
function G.bigMix(side, truck, count, escorts)
	if escorts <= 0 or count < 3 or not RC.guards then
		return nil
	end
	local pool = {}
	for _, tier in ipairs({ "aaa", "shorad" }) do
		for _, variant in ipairs(RC.guards.tierUnits(side, tier)) do
			pool[#pool + 1] = variant
		end
	end
	if #pool == 0 then
		return nil
	end
	local mix = {}
	for i = 1, count do
		mix[i] = truck
	end
	escorts = math.min(escorts, math.floor(count / 3))
	for k = 1, escorts do
		mix[math.max(1, math.floor(k * count / (escorts + 1) + 0.5))] = pool[G.random(1, #pool)]
	end
	return mix
end


-- A convoy's vehicles with, at convoyEscortChance, one air defence vehicle of the
-- faction (AAA or SHORAD, rc_guards tiers) in the middle, taking a truck's place so the
-- column stays within maxConvoyTrucks. Nil: trucks only.
function G.convoyMix(side, truck, count)
	local chance = RC.config.ground.convoyEscortChance or 0
	if count < 3 or not RC.guards or G.random() >= chance then
		return nil
	end
	local pool = {}
	for _, tier in ipairs({ "aaa", "shorad" }) do
		for _, variant in ipairs(RC.guards.tierUnits(side, tier)) do
			pool[#pool + 1] = variant
		end
	end
	if #pool == 0 then
		return nil
	end
	local mix = {}
	for i = 1, count do
		mix[i] = truck
	end
	mix[math.ceil(count / 2)] = pool[G.random(1, #pool)]
	G.stats.convoyEscorts = (G.stats.convoyEscorts or 0) + 1
	return mix
end

-- Repair convoys (rc_defense, owner): trucks from a site's base drive to a damaged
-- SAM site with supplies, mend it on arrival and drive home; a convoy whose site is
-- lost on the way turns back with its load. Record kind "repair".
function G.repairConvoys(side)
	local out = {}
	for name, record in pairs(G.groups) do
		if record.kind == "repair" and record.side == side then
			out[#out + 1] = record
		end
	end
	return out
end

function G.repairConvoyFor(objectiveId)
	for name, record in pairs(G.groups) do
		if record.kind == "repair" and record.objective == objectiveId then
			return name, record
		end
	end
	return nil
end

-- Sends a repair convoy from `base` to `objective`. Returns the group name or nil.
function G.sendRepairConvoy(base, objective, dead)
	local side = base.owner
	local trucks = S.data.factions[side] and S.data.factions[side].logisticsUnits or {}
	if #trucks == 0 or G.repairConvoyFor(objective.id) then
		return nil
	end
	local c = RC.config.defense.repair
	local gcfg = RC.config.ground
	local fuel, ammo = 0, 0
	if RC.logistics.enabled() then
		local spareFuel, spareAmmo = RC.logistics.spare(base)
		if spareFuel + spareAmmo < c.supplyTons then
			return nil -- nothing to bring
		end
		fuel, ammo = RC.logistics.take(base, c.supplyTons)
	end
	local count = math.max(gcfg.minConvoyTrucks or 5, math.min(gcfg.maxConvoyTrucks or 10, dead + 3))
	local variant = trucks[G.random(1, #trucks)]
	local dest = objective.pos
	local heading = math.atan2(dest.y - base.pos.y, dest.x - base.pos.x)
	local start = offset(base.pos, heading, math.min(baseStartDistance(base, { base.pos, dest }), 0.4 * T.distance(base.pos, dest)), 0)
	start = G.groundPoint(start) or start
	local points = { waypoint(start, 0, "On Road"), waypoint(dest, gcfg.convoySpeed, "On Road") }
	local record = { kind = "repair", cp = base.id, objective = objective.id, trucks = count, fuel = fuel, ammo = ammo,
		sentAt = D.now(), home = { x = start.x, y = start.y }, variant = variant }
	local mix = G.convoyMix(side, variant, count)
	if mix then
		record.mix, record.spread = mix, true
		count = #mix
	end
	local name = spawnGroup(side, variant, count, start, heading, points, record, false)
	if not name then
		if RC.logistics.enabled() then
			RC.logistics.deliver(base, fuel, ammo)
		end
		return nil
	end
	G.stats.repairConvoys = (G.stats.repairConvoys or 0) + 1
	D.log(string.format("ground: repair convoy %s -> %s (%s): %d trucks, %.0f t of supplies, %d vehicles to replace",
		base.name, objective.name, tostring(objective.src.task), count, fuel + ammo, dead))
	return name
end

local function repairTick(name, record)
	local side = record.side
	local base = S.cps[record.cp]
	local objective = S.objectives[record.objective]
	local c = RC.config.defense.repair
	local function bringBack()
		if base and base.owner == side and RC.logistics.enabled() then
			RC.logistics.deliver(base, record.fuel or 0, record.ammo or 0)
		end
		record.fuel, record.ammo = 0, 0
	end
	if liveCount(record) == 0 then
		D.log(string.format("ground: repair convoy to %s was destroyed (%.0f t of supplies lost)",
			objective and objective.name or "?", (record.fuel or 0) + (record.ammo or 0)))
		G.stats.repairConvoysLost = (G.stats.repairConvoysLost or 0) + 1
		despawn(name)
		return
	end
	if not base or base.owner ~= side then
		despawn(name) -- its base fell
		return
	end
	if D.now() - record.sentAt > c.timeoutSeconds then
		bringBack()
		D.log("ground: repair convoy to " .. (objective and objective.name or "?") .. " timed out and was recalled")
		despawn(name)
		return
	end
	local p = leadPosition(name)
	if not p then
		return
	end
	if record.returning then
		if T.distance(p, record.home) <= RC.config.ground.convoyArrivalRadius then
			bringBack()
			D.log(string.format("ground: repair convoy back at %s", base.name))
			despawn(name)
		end
		return
	end
	local lost = not objective or objective.owner ~= side or not RC.defense.alive(objective)
	if lost then
		record.returning = true
		reroute(name, { waypoint(p, 0, "On Road"), waypoint(record.home, RC.config.ground.convoySpeed, "On Road") })
		D.log(string.format("ground: repair convoy to %s turns back: the site is lost", objective and objective.name or "?"))
		G.stats.repairConvoysTurned = (G.stats.repairConvoysTurned or 0) + 1
		return
	end
	if T.distance(p, objective.pos) <= c.arriveRadius then
		local fixed = RC.defense.repairArrived(objective, side)
		record.fuel, record.ammo = 0, 0 -- spent on the repair
		record.returning = true
		reroute(name, { waypoint(p, 0, "On Road"), waypoint(record.home, RC.config.ground.convoySpeed, "On Road") })
		D.log(string.format("ground: repair convoy reached %s: %d vehicles back; it drives home", objective.name, fixed))
	end
end
G.repairTick = repairTick

-- Convoys over a restart (owner: a long convoy started over at every mission start
-- and never arrived). Every save writes each convoy on the road (and each one still
-- waiting to start) with its trucks, load, cargo and the road it has left; the next
-- mission start puts it back where it was, after the ground units are deployed and
-- before new convoys are sent. The campaign clock does not run between sessions, so
-- nothing is delivered for the time the server was down. A convoy whose sending or
-- receiving base changed hands meanwhile does not drive; its load goes back to the
-- sender if it can.
-- The living vehicles of a mixed column, in column order (record.units only holds
-- the living; unit names end in |<index>).
function G.liveMix(record)
	local rows = {}
	for unitName, variant in pairs(record.units or {}) do
		rows[#rows + 1] = { i = tonumber(string.match(unitName, "|(%d+)$")) or 0, v = variant }
	end
	table.sort(rows, function(a, b) return a.i < b.i end)
	local out = {}
	for i, r in ipairs(rows) do
		out[i] = r.v
	end
	return (#out > 0) and out or nil
end

function G.convoySnapshot()
	local out = {}
	local function pack(record, side, variant, alive, at, road)
		if not (road and #road >= 2) then
			return
		end
		-- The road from the nearest point on it onward.
		local from, best = 1, math.huge
		for i = 1, #road do
			local d = T.distance(at, road[i])
			if d < best then
				from, best = i, d
			end
		end
		local rest = { { x = at.x, y = at.y } }
		for i = math.min(from + 1, #road), #road do
			rest[#rest + 1] = { x = road[i].x, y = road[i].y }
		end
		if #rest < 2 then
			rest[2] = { x = road[#road].x, y = road[#road].y }
		end
		out[#out + 1] = {
			side = side, variant = variant, alive = alive, trucks = record.trucks, cp = record.cp, to = record.to,
			cargo = record.cargo, fuel = record.fuel, ammo = record.ammo, site = record.site, routeIds = record.routeIds,
			road = rest, mix = record.mix and G.liveMix(record) or nil, big = record.big, minutes = record.minutes,
		}
	end
	for name, record in pairs(G.groups) do
		if record.kind == "convoy" and record.road then
			local alive = liveCount(record)
			local at = leadPosition(name)
			if alive > 0 and at then
				pack(record, record.side, record.variant, alive, at, record.road)
			end
		end
	end
	for _, job in ipairs(G.convoyQueue) do
		local record = job.record
		if record.road then
			pack(record, job.side, job.variant, job.count, record.road[1], record.road)
		end
	end
	return out
end

function G.resumeConvoys(saved)
	local resumed, returned = 0, 0
	for _, c in ipairs(saved or {}) do
		local supplier, cp = S.cps[c.cp], S.cps[c.to]
		local trucks = c.variant and S.data.factions[c.side] and c.variant
		if supplier and cp and supplier.owner == c.side and cp.owner == c.side and trucks and c.road and #c.road >= 2 then
			local start = c.road[1]
			local heading = math.atan2(c.road[2].y - start.y, c.road[2].x - start.x)
			local points = { waypoint(start, 0, "On Road") }
			for i = 2, #c.road do
				points[#points + 1] = waypoint(c.road[i], RC.config.ground.convoySpeed, "On Road")
			end
			local record = {
				kind = "convoy", cp = c.cp, to = c.to, cargo = c.cargo or {}, trucks = c.trucks or c.alive,
				fuel = c.fuel, ammo = c.ammo, routeIds = c.routeIds, sentAt = D.now(), site = c.site,
				road = c.road, variant = c.variant, resumed = true, big = c.big, minutes = c.minutes,
			}
			if type(c.mix) == "table" and #c.mix > 0 then
				record.mix, record.spread = c.mix, true
				c.alive = #c.mix
			end
			local name = spawnGroup(c.side, c.variant, c.alive or 1, start, heading, points, record, false)
			if name then
				resumed = resumed + 1
				if record.big and RC.convoyOps then
					RC.convoyOps.departed(name, record, true) -- (back on the map: marks, no new departure call)
				end
			end
		elseif supplier and supplier.owner == c.side and RC.logistics.enabled() then
			RC.logistics.deliver(supplier, c.fuel or 0, c.ammo or 0)
			returned = returned + 1
		end
	end
	if resumed + returned > 0 then
		D.log(string.format("ground: %d convoys back on the road where they were at the last save%s", resumed,
			returned > 0 and string.format(", %d could not go on (their load went back)", returned) or ""))
	end
	G.stats.convoysResumed = (G.stats.convoysResumed or 0) + resumed
	return resumed
end

-- Starts the queued convoys whose turn has come. One whose sending or receiving base
-- changed hands meanwhile does not drive; its load goes back to the sender if it can.
function G.launchQueuedConvoys()
	local now, keep = D.now(), {}
	for _, job in ipairs(G.convoyQueue) do
		if job.at > now then
			keep[#keep + 1] = job
		else
			local record = job.record
			local supplier, cp = S.cps[record.cp], S.cps[record.to]
			local name = nil
			if G.started and supplier and cp and supplier.owner == job.side and cp.owner == job.side then
				record.sentAt = now
				name = spawnGroup(job.side, job.variant, job.count, job.start, job.heading, job.points, record, false)
				if name and record.big and RC.convoyOps then
					RC.convoyOps.departed(name, record)
				end
			end
			if name then
				D.log(string.format("ground: queued convoy %s -> %s starts", supplier.name, cp.name))
			elseif supplier and supplier ~= cp and supplier.owner == job.side and RC.logistics.enabled() then
				RC.logistics.deliver(supplier, record.fuel or 0, record.ammo or 0)
			end
		end
	end
	G.convoyQueue = keep
end

-- Sends convoys to the bases that need one most: bought vehicles waiting at a rear
-- base, and fuel and ammo from the nearest base with a surplus (rc_logistics).
-- Most supply convoys load at one of the sending base's supply sites; a haul of
-- more than logistics.maxConvoySeconds on the road is flown instead (owner).
-- With convoyOps.supply.vehiclesEvery: may another convoy of bought vehicles follow the one
-- that is on its way to `cp`?
local function nextVehicles(cp)
	local every = ((G.bigSupply() or {}).vehiclesEvery or 0)
	if every <= 0 then
		return false
	end
	local _, last = vehiclesOnRoad(cp)
	return last ~= nil and D.now() - last >= every
end

function G.dispatchConvoys()
	if not (G.started and RC.config.ground.convoys) then
		return 0
	end
	local logistics = RC.logistics
	-- One big supply convoy per side instead of the small runs (convoyOps.supply).
	local big = G.bigSupply()
	G.launchQueuedConvoys()
	local limit = RC.config.logistics.maxConvoysPerSide
	local running = { blue = 0, red = 0 }
	for _, record in pairs(G.groups) do
		if record.kind == "convoy" and running[record.side] then
			running[record.side] = running[record.side] + 1
		end
	end
	for _, job in ipairs(G.convoyQueue) do
		if running[job.side] then
			running[job.side] = running[job.side] + 1
		end
	end
	-- Neediest first.
	local lcfg = RC.config.logistics
	local wants = {}
	for _, cp in ipairs(S.cpList) do
		-- Convoys drive only to front bases (the rear and the hubs are filled by the
		-- simulated rear flow, rc_logistics); without logistics, to any base as before.
		local drivable = not logistics.enabled() or T.hasActiveFront(cp) or cp.securing
		if running[cp.owner] and drivable and cp.type ~= "offmap" and cp.type ~= "carrier" and cp.type ~= "lha"
			and (not hasConvoyTo(cp) or nextVehicles(cp)) then
			local cargoCount, cargo, another = 0, {}, hasConvoyTo(cp)
			-- (bought vehicles leave after economy.groundDeliveryMinutes, rc_economy)
			local ready = not RC.economy.ordersReady or RC.economy.ordersReady(cp)
			local onRoad = vehiclesOnRoad(cp)
			for variant, n in pairs(ready and cp.pendingOrders or {}) do
				if n > (onRoad[variant] or 0) then
					cargo[variant] = n - (onRoad[variant] or 0)
					cargoCount = cargoCount + cargo[variant]
				end
			end
			local level = logistics.enabled() and logistics.level(cp) or 1
			if another then
				-- (a convoy is on the way: the next one brings vehicles only)
				if cargoCount > 0 then
					wants[#wants + 1] = { cp = cp, cargoCount = cargoCount, cargo = cargo, level = level, key = level - 0.2 }
				end
			elseif cp.securing then
				-- A newly taken base comes first: it does not work until supplied.
				wants[#wants + 1] = { cp = cp, cargoCount = cargoCount, cargo = cargo, level = -1 }
			elseif G.demandOf(cp) then
				-- A front that could not afford an interception asked for supplies: next after
				-- newly taken bases, topped up to the storage limit.
				wants[#wants + 1] = { cp = cp, cargoCount = cargoCount, cargo = cargo, level = level, key = -0.5, demanded = G.demandOf(cp) }
			elseif cargoCount > 0 or level < lcfg.resupplyBelow then
				-- The commander's priorities (main effort, defensive plan) go first: a
				-- base twice as important is treated as half as well supplied.
				local need = level - (cargoCount > 0 and 0.2 or 0)
				wants[#wants + 1] = { cp = cp, cargoCount = cargoCount, cargo = cargo, level = need,
					key = need / RC.commander.supplyPriority(cp) }
			elseif logistics.enabled() and lcfg.routineConvoySeconds and T.hasActiveFront(cp)
				and (big or D.now() >= (G.nextRoutine[cp.id] or 0)) then
				-- A routine run: a front base is kept stocked up to its storage limit,
				-- so supply traffic runs behind every front all the time (owner).
				local fuelRoom, ammoRoom = logistics.deficit(cp, lcfg.storageFactor)
				if fuelRoom + ammoRoom >= lcfg.truckLoad then
					wants[#wants + 1] = { cp = cp, cargoCount = 0, level = level, key = 10 + level, routine = true }
				end
			end
		end
	end
	table.sort(wants, function(a, b)
		local ka, kb = a.key or a.level, b.key or b.level
		if ka ~= kb then
			return ka < kb
		end
		return a.cp.id < b.cp.id
	end)
	local sent = 0
	local bigOne = big
	for _, want in ipairs(wants) do
		local cp = want.cp
		big = bigOne
		-- Bought vehicles do not wait for the next big convoy: a small one with them alone.
		local apart = big and big.vehiclesApart and want.cargoCount > 0
			and (D.now() < G.nextBigAt(cp.owner) or running[cp.owner] >= 1)
		if apart then
			big = nil
		end
		local trucks = S.data.factions[cp.owner] and S.data.factions[cp.owner].logisticsUnits or {}
		local supplier, path = nil, nil
		if logistics.enabled() then
			supplier, path = logistics.supplierFor(cp)
		end
		if not supplier and want.cargoCount > 0 then
			-- Vehicles only: from the rear base they were bought through, if the road is open.
			local source = G.convoySource(cp)
			if source and not logistics.enabled() then
				supplier, path = source, { source, cp }
			elseif source then
				local road = logistics.convoyPath(source, cp) -- the direct road, or a detour if it is cut (rc_graph)
				if road then
					supplier, path = source, road
				end
			end
		end
		if not supplier and logistics.enabled() and (want.level < 0.5 or cp.securing or want.demanded) then
			-- No road: supplies come by air, from the stock of the nearest base that can spare them.
			local flight = RC.air.airlift({
				side = cp.owner, pos = cp.pos, name = "supplies for " .. cp.name, kind = "supplies", destination = cp,
				onArrive = function(tons)
					logistics.deliver(cp, tons * 0.5, tons * 0.5)
					logistics.arrived(cp)
					D.log(string.format("logistics: %.0f t of supplies flown in to %s", tons, cp.name))
				end,
			})
			if flight and want.demanded then
				G.demandServed(cp, "a supply flight")
			end
		end
		local fill = (want.routine or want.demanded) and lcfg.storageFactor or nil
		-- A routine run leaves logistics.routineConvoyReserve slots free for a base short
		-- of supply (Herbststurm II: five blue fronts' routine runs, 19 to 87 min on the
		-- road, took all three slots at the start, and a starving base got nothing).
		local cap = want.routine and math.max(1, limit - (lcfg.routineConvoyReserve or 0)) or limit
		local bigDue = true
		if big then
			-- The big convoy: everything it carries, to the storage limit; one per side at
			-- a time, every convoyOps.supply.everySeconds. Between runs a newly taken base or
			-- one that asked for supplies gets a supply flight instead.
			fill, cap = lcfg.storageFactor, 1
			bigDue = D.now() >= G.nextBigAt(cp.owner)
			if supplier and logistics.enabled() and (not bigDue or running[cp.owner] >= cap)
				and (cp.securing or want.demanded) and not flightInbound(cp) and not hasConvoyTo(cp) then
				if G.flySupplies(cp, "supplies for " .. cp.name .. " (until the supply convoy)") and want.demanded then
					G.demandServed(cp, "a supply flight")
				end
			end
		end
		if RC.DBG and cp.name=="FOB Deraa" then D.log(string.format("TRACE want cargo %d big %s due %s running %d cap %d sup %s flight %s path %s ready %s lvl %.2f", want.cargoCount, tostring(big~=nil), tostring(bigDue), running[cp.owner], cap, supplier and supplier.name or "nil", tostring(flightInbound(cp)), tostring(path~=nil), tostring(RC.economy.ordersReady(cp)), want.level)) end
		if apart then
			cap = cap + (bigOne.vehiclesExtra or 0)
		end
		if supplier and #trucks > 0 and running[cp.owner] < cap and bigDue and (apart or not flightInbound(cp)) then
			local fuelNeed, ammoNeed = 0, 0
			if logistics.enabled() and not apart then
				fuelNeed, ammoNeed = logistics.deficit(cp, fill)
			end
			-- The road: from a supply site of the sending base, else from the base
			-- (bought vehicles wait at the base itself).
			local route, routeIds = pathRoute(path)
			local site = (want.cargoCount == 0 and supplier ~= cp) and G.infrastructureSite(supplier, cp, fuelNeed, ammoNeed) or nil
			local start, heading
			local siteRoad = site and G.siteRoute(site, route)
			if not siteRoad then
				site = nil
			end
			if site then
				route = siteRoad
				start = route[1]
				heading = math.atan2(route[2].y - start.y, route[2].x - start.x)
			else
				start, heading = pointAlong(route, baseStartDistance(path and path[1] or supplier, route))
			end
			-- Longer than maxConvoySeconds on the road: flown instead, if an aircraft is free.
			local seconds = routeLength(route) / RC.config.ground.convoySpeed
			local flown = false
			if not big and want.cargoCount > 0 and lcfg.maxConvoySeconds and seconds > lcfg.maxConvoySeconds then
				-- Bought vehicles too (owner): by helicopter, or by cargo plane to an airfield near the base.
				flown = G.flyVehicles(cp, seconds)
			end
			if not big and not flown and logistics.enabled() and want.cargoCount == 0 and lcfg.maxConvoySeconds and seconds > lcfg.maxConvoySeconds then
				flown = G.flyInstead(cp, seconds)
				if not flown then
					G.stats.longDrives = G.stats.longDrives + 1
					if D.now() - (G.flyNote[cp.id] or -1e9) >= 1800 then
						G.flyNote[cp.id] = D.now()
						D.detail(string.format("ground: no aircraft free to fly supplies to %s; the convoy drives (%d min)",
							cp.name, math.floor(seconds / 60 + 0.5)))
					end
				end
			end
			if flown then
				if want.routine then
					G.nextRoutine[cp.id] = D.now() + lcfg.routineConvoySeconds * (RC.balance and RC.balance.convoyFactor(cp.owner) or 1)
				end
				if want.demanded then
					G.demandServed(cp, "a supply flight")
				end
			else
				local count = math.ceil((fuelNeed + ammoNeed) / RC.config.logistics.truckLoad) + math.ceil(want.cargoCount / 2)
				count = math.max(RC.config.ground.minConvoyTrucks or 2, math.min(RC.config.ground.maxConvoyTrucks, count))
				if big then
					count = G.random(big.vehicles[1], big.vehicles[2]) -- (escorts included)
				end
				local fuel, ammo = 0, 0
				if logistics.enabled() and supplier ~= cp and not apart then
					fuel, ammo = logistics.load(supplier, cp, count, fill)
				end
				if want.routine then
					G.nextRoutine[cp.id] = D.now() + lcfg.routineConvoySeconds * (RC.balance and RC.balance.convoyFactor(cp.owner) or 1)
				end
				local cargo = want.cargo or {}
				local points = { waypoint(start, 0, "On Road") }
				for i = 2, #route do
					points[#points + 1] = waypoint(route[i], RC.config.ground.convoySpeed, "On Road")
				end
				-- (A routine run with nothing to carry stays at home.)
				local name, wait = nil, 0
				if not (want.routine or want.demanded) or fuel + ammo >= 1 or want.cargoCount > 0 then
					local variant = trucks[G.random(1, #trucks)]
					local road = {}
					for i, p in ipairs(route) do
						road[i] = { x = p.x, y = p.y }
					end
					road[1] = { x = start.x, y = start.y }
					local record = {
						kind = "convoy", cp = supplier.id, to = cp.id, cargo = cargo, trucks = count,
						fuel = fuel, ammo = ammo, routeIds = routeIds, sentAt = D.now(), site = site and site.id or nil,
						road = road, variant = variant,
					}
					record.big = big and true or nil
					record.minutes = math.floor(seconds / 60 + 0.5)
					local mix
					if big then
						mix = G.bigMix(cp.owner, variant, count, big.escorts or 0)
					else
						mix = G.convoyMix(cp.owner, variant, count)
					end
					if mix then
						record.mix, record.spread = mix, true
						count = #mix
					end
					wait = bookConvoyStart(start)
					if wait > 0 then
						-- Another convoy starts here: this one follows when the gap is up.
						G.convoyQueue[#G.convoyQueue + 1] = { at = D.now() + wait, side = cp.owner, variant = variant,
							count = count, start = start, heading = heading, points = points, record = record }
						G.stats.convoysQueued = G.stats.convoysQueued + 1
						name = "queued"
					else
						name = spawnGroup(cp.owner, variant, count, start, heading, points, record, false)
						if name and big and RC.convoyOps then
							RC.convoyOps.departed(name, record)
						end
					end
					if name and big then
						G.nextBig[cp.owner] = D.now() + (big.everySeconds or 3600)
					end
				end
				if name then
					sent = sent + 1
					running[cp.owner] = running[cp.owner] + 1
					if site then
						G.stats.fromSites = G.stats.fromSites + 1
						-- How much this depot feeds the bases (commander depot targets, fix-plan B3).
						S.siteFed[site.id] = (S.siteFed[site.id] or 0) + fuel + ammo
						S.touch()
					end
					D.detail(string.format("ground: convoy %s -> %s: %d trucks, fuel %.0f, ammo %.0f, %d vehicles, %d min on the road%s%s%s",
						site and (site.name .. " (" .. supplier.name .. ")") or supplier.name, cp.name, count, fuel, ammo,
						want.cargoCount, math.floor(seconds / 60 + 0.5), site and ", from a supply site" or "",
						(want.routine and " (routine run)" or "") .. (want.demanded and (" (demanded: " .. want.demanded .. ")") or ""),
						(wait > 0) and string.format(", starts in %d s (another convoy leaves there first)", math.ceil(wait)) or ""))
					if want.demanded then
						G.demandServed(cp, "a convoy")
					end
				elseif logistics.enabled() then
					logistics.deliver(supplier, fuel, ammo) -- could not start: back on the shelf
				end
			end
		end
	end
	if sent > 0 then
		RC.commander.requestPlan()
	end
	return sent
end

---------------------------------------------------------------------------
-- Attack and artillery convoys (owner, 2026-12-02: "add both attack and artillery",
-- after Foothold's attack and artillery convoys; ideas only, no Foothold code).
-- Per side, every convoyOps.attack.everySeconds an attack convoy of the base's own
-- line vehicles drives from a front base along the road to the enemy base of that
-- front and tries to take it (the capture rule, G.captureCheck, counts it like any
-- line group); every convoyOps.artillery.everySeconds an artillery convoy drives up
-- behind the line, shells what it can reach at the enemy base and its front for
-- stationSeconds, and drives home. Both are objectives (rc_convoyops: departure
-- calls, F10 marks, a reward for the side that destroys them). Their vehicles are
-- the base's own (cp.armor): a loss is the base's loss. They are not saved over a
-- restart (nothing is lost: the vehicles are still on the base's books).
---------------------------------------------------------------------------

G.nextOp = { attack = {}, artillery = {} } -- kind -> side -> earliest time of the next one
G.stats.attackConvoys, G.stats.artyConvoys, G.stats.attackCaptures = 0, 0, 0

local OP_KIND = { attack = "attackconvoy", artillery = "artyconvoy" }
G.OP_KIND = OP_KIND
G.despawn = despawn

local function opsCfg(kind)
	local c = RC.config.convoyOps
	local k = c and c.enabled and c[kind]
	return (k and k.enabled) and k or nil
end

local function opRunning(kind, side)
	for _, record in pairs(G.groups) do
		if record.kind == OP_KIND[kind] and record.side == side and liveCount(record) > 0 then
			return true
		end
	end
	return false
end

-- The base's reserve vehicles of `classes` to send: up to `want`, most numerous first,
-- never more than share x its reserve of them. Returns a list of variants.
local function pickVehicles(cp, classes, want, share)
	local rows, total = {}, 0
	local used = fielded(cp) -- (only what the base has in reserve: not what holds its line)
	for variant, count in pairs(cp.armor or {}) do
		local info = S.data.unitTypes.ground[variant]
		local n = count - (used[variant] or 0)
		if info and classes[info.unitClass] and n > 0 then
			rows[#rows + 1] = { v = variant, n = n }
			total = total + n
		end
	end
	table.sort(rows, function(a, b)
		if a.n ~= b.n then
			return a.n > b.n
		end
		return a.v < b.v
	end)
	local count = math.min(want, math.floor(total * share))
	local out = {}
	while #out < count do
		local added = false
		for _, r in ipairs(rows) do
			if #out < count and r.n > 0 then
				out[#out + 1] = r.v
				r.n = r.n - 1
				added = true
			end
		end
		if not added then
			break
		end
	end
	return out
end

-- Distance along `route` of the point of it nearest `p`.
-- The fronts a side could send a convoy across: { cp, enemy } with roads.
local function opFronts(side)
	local out = {}
	for _, cp in ipairs(T.cpsOf(side)) do
		if cp.src.canDeployGroundUnits and cp.type ~= "offmap" and cp.type ~= "carrier" and cp.type ~= "lha" then
			for _, enemy in ipairs(T.frontEnemies(cp)) do
				if enemy.type ~= "offmap" and enemy.type ~= "carrier" and enemy.type ~= "lha" then
					out[#out + 1] = { cp = cp, enemy = enemy }
				end
			end
		end
	end
	return out
end

-- The road from `cp` toward `enemy` and its start (clear of the base).
local function opRoad(cp, enemy)
	local route, startAt = G.exitRoute(cp, enemy)
	if #route < 2 then
		return nil
	end
	local start, heading = pointAlong(route, startAt)
	start = roadNear(start, 2000) or start
	return route, start, heading, startAt
end

-- Sends the side's attack convoy, if one is due and a front base can spare it.
function G.sendAttackConvoy(side)
	local c = opsCfg("attack")
	if not c or opRunning("attack", side) then
		return nil
	end
	-- The weakest enemy base a front base can reach with the most to send.
	local best, bestScore, bestUnits
	for _, f in ipairs(opFronts(side)) do
		if f.enemy.capturable and f.enemy.captureRadius then
			local units = pickVehicles(f.cp, T.LINE_CLASSES, G.random(c.vehicles[1], c.vehicles[2]), c.maxShare or 0.5)
			if #units >= (c.minVehicles or 4) then
				local score = #units - T.lineArmor(f.enemy) * 0.5 + G.random() * 0.1
				if not bestScore or score > bestScore then
					best, bestScore, bestUnits = f, score, units
				end
			end
		end
	end
	if not best then
		return nil
	end
	local cp, enemy = best.cp, best.enemy
	local route, start, heading, startAt = opRoad(cp, enemy)
	if not route then
		return nil
	end
	local speed = RC.config.ground.convoySpeed
	local points = { waypoint(start, 0, "On Road") }
	local walked = 0
	for i = 2, #route do
		walked = walked + T.distance(route[i - 1], route[i])
		if walked > startAt then
			points[#points + 1] = waypoint(route[i], speed, "On Road")
		end
	end
	points[#points + 1] = waypoint(enemy.pos, RC.config.ground.advanceSpeed, "Off Road") -- (into the base)
	local road = {}
	for _, wp in ipairs(points) do
		road[#road + 1] = { x = wp.x, y = wp.y }
	end
	local record = { kind = OP_KIND.attack, road = road, cp = cp.id, enemy = enemy.id, to = enemy.id, mix = bestUnits, spread = false,
		sentAt = D.now(), class = "TANK", minutes = math.floor((routeLength(route) - startAt) / speed / 60 + 0.5) }
	local name = spawnGroup(side, bestUnits[1], #bestUnits, start, heading, points, record, false)
	if not name then
		return nil
	end
	G.stats.attackConvoys = G.stats.attackConvoys + 1
	D.log(string.format("ground: %s attack convoy %s -> %s: %d vehicles", side, cp.name, enemy.name, #bestUnits))
	if RC.convoyOps then
		RC.convoyOps.departed(name, record)
	end
	return name
end

-- Sends the side's artillery convoy, if one is due and a front base has the guns.
function G.sendArtilleryConvoy(side)
	local c = opsCfg("artillery")
	if not c or opRunning("artillery", side) then
		return nil
	end
	local best, bestScore, bestUnits
	for _, f in ipairs(opFronts(side)) do
		local units = pickVehicles(f.cp, { ARTILLERY = true }, G.random(c.vehicles[1], c.vehicles[2]), c.maxShare or 0.75)
		if #units >= (c.minVehicles or 2) then
			-- The front where the enemy holds most (guns soften the strongest line first).
			local score = T.lineArmor(f.enemy) + #units + G.random() * 0.1
			if not bestScore or score > bestScore then
				best, bestScore, bestUnits = f, score, units
			end
		end
	end
	if not best then
		return nil
	end
	local cp, enemy = best.cp, best.enemy
	local route, start, heading, startAt = opRoad(cp, enemy)
	if not route then
		return nil
	end
	-- Where it sets up: behindLine metres short of the line on its road, never nearer
	-- the base than its start.
	local lineAt = alongDistance(route, (lineOf(cp, enemy)))
	local stationAt = math.max(startAt + 500, lineAt - (c.behindLine or 4000))
	local station = (G.landPoint((pointAlong(route, stationAt))))
	local speed = RC.config.ground.convoySpeed
	local points = { waypoint(start, 0, "On Road") }
	local walked = 0
	for i = 2, #route do
		walked = walked + T.distance(route[i - 1], route[i])
		if walked > startAt and walked < stationAt then
			points[#points + 1] = waypoint(route[i], speed, "On Road")
		end
	end
	points[#points + 1] = waypoint(station, speed, "On Road")
	local road = {}
	for _, wp in ipairs(points) do
		road[#road + 1] = { x = wp.x, y = wp.y }
	end
	local record = { kind = OP_KIND.artillery, road = road, cp = cp.id, enemy = enemy.id, to = enemy.id, mix = bestUnits, spread = false,
		sentAt = D.now(), class = "ARTILLERY", station = { x = station.x, y = station.y }, home = { x = start.x, y = start.y },
		state = "moving", minutes = math.floor((stationAt - startAt) / speed / 60 + 0.5) }
	local name = spawnGroup(side, bestUnits[1], #bestUnits, start, heading, points, record, false)
	if not name then
		return nil
	end
	G.stats.artyConvoys = G.stats.artyConvoys + 1
	D.log(string.format("ground: %s artillery convoy %s -> the %s front: %d guns, %.1f km short of the line",
		side, cp.name, enemy.name, #bestUnits, (lineAt - stationAt) / 1000))
	if RC.convoyOps then
		RC.convoyOps.departed(name, record)
	end
	return name
end

-- Due convoys (a live step): one of each kind per side at a time.
function G.convoyOpsTick()
	if not G.started then
		return
	end
	local now = D.now()
	for _, kind in ipairs({ "attack", "artillery" }) do
		local c = opsCfg(kind)
		if c then
			for _, side in ipairs({ "blue", "red" }) do
				if not G.nextOp[kind][side] then
					G.nextOp[kind][side] = (G.startedAt or now) + (c.firstSeconds or 900)
				end
				if now >= G.nextOp[kind][side] and not opRunning(kind, side) then
					local sent = (kind == "attack") and G.sendAttackConvoy(side) or G.sendArtilleryConvoy(side)
					-- Sent or not (nothing to send), the next try waits: retrySeconds when nothing went.
					G.nextOp[kind][side] = now + (sent and c.everySeconds or (c.retrySeconds or 600))
				end
			end
		end
	end
end

-- Something for an artillery convoy at `from` to shell: a living enemy group of the
-- front within range, nearest the enemy base first, else a living target of the
-- enemy base's sites within range. Nil: nothing in reach.
local function artyTarget(record, from, range)
	local enemy = S.cps[record.enemy]
	if not enemy then
		return nil
	end
	local bestPos, best = nil, math.huge
	for name, other in pairs(G.groups) do
		if other.side == enemy.owner and other.cp == enemy.id and liveCount(other) > 0 and other.kind ~= "convoy" then
			local p = leadPosition(name)
			if p and T.distance(p, from) <= range then
				local d = T.distance(p, enemy.pos)
				if d < best then
					bestPos, best = p, d
				end
			end
		end
	end
	if bestPos then
		return bestPos, 120
	end
	for _, id in ipairs(enemy.objectives or {}) do
		local objective = S.objectives[id]
		if objective and objective.owner == enemy.owner then
			for _, group in ipairs(objective.groups) do
				for _, unit in ipairs(group.units) do
					local p = unit.alive and unit.src and unit.src.pos
					if p and T.distance(p, from) <= range then
						local d = T.distance(p, enemy.pos)
						if d < best then
							bestPos, best = p, d
						end
					end
				end
			end
		end
	end
	return bestPos, 80
end

-- One live step of an attack or artillery convoy.
function G.opTick(name, record)
	local side = record.side
	local cp, enemy = S.cps[record.cp], S.cps[record.enemy]
	local kind = (record.kind == OP_KIND.attack) and "attack" or "artillery"
	local c = opsCfg(kind) or {}
	local function finish(outcome)
		if RC.convoyOps then
			RC.convoyOps.finished(name, record, outcome)
		end
		despawn(name)
	end
	if liveCount(record) == 0 then
		finish("destroyed")
		return
	end
	if not cp or cp.owner ~= side then
		finish("recalled") -- (its base fell)
		return
	end
	if kind == "attack" then
		if enemy and enemy.owner == side then
			-- Taken: the survivors stay as the base's (G.capture redeploys the new owner's line).
			G.stats.attackCaptures = G.stats.attackCaptures + 1
			D.log(string.format("ground: %s attack convoy from %s took %s", side, cp.name, enemy.name))
			finish("took")
			return
		end
		if not enemy or D.now() - record.sentAt > (c.timeoutSeconds or 7200) then
			finish("recalled")
			return
		end
		local p = leadPosition(name)
		if p and not record.arrived and T.distance(p, enemy.pos) <= (enemy.captureRadius or 2000) then
			record.arrived = true
			if RC.convoyOps then
				RC.convoyOps.event(name, record, "reached")
			end
		elseif p and not record.arrived and G.stuckCheck(name, record, p) == "stuck" then
			finish("recalled")
		end
		return
	end
	-- Artillery.
	local p = leadPosition(name)
	if not p then
		return
	end
	if record.state == "moving" then
		if not enemy or enemy.owner == side then
			record.state = "home"
		elseif T.distance(p, record.station) <= (c.stationRadius or 500) or D.now() - record.sentAt > (c.driveSeconds or 3600) then
			record.state, record.firingSince, record.nextFire = "firing", D.now(), D.now()
			if RC.convoyOps then
				RC.convoyOps.event(name, record, "firing")
			end
		elseif G.stuckCheck(name, record, p) == "stuck" then
			record.state, record.firingSince, record.nextFire = "firing", D.now(), D.now() -- (fires from where it is)
		end
	end
	if record.state == "firing" then
		if not enemy or enemy.owner == side or D.now() - record.firingSince > (c.stationSeconds or 1800) then
			record.state = "home"
		elseif D.now() >= record.nextFire then
			record.nextFire = D.now() + (c.fireSeconds or 120)
			local aim, radius = artyTarget(record, p, c.rangeMeters or 20000)
			local shells = aim and G.artilleryAllowed(p, aim)
				and (not RC.logistics.enabled() or RC.logistics.consume(cp, 0, RC.config.logistics.ammoPerFireMission))
			if shells then
				local ok, group = pcall(Group.getByName, name)
				if ok and group and group:isExist() then
					local controller = group:getController()
					D.try("artillery convoy fire", controller.pushTask, controller, {
						id = "FireAtPoint",
						params = { point = { x = aim.x + rand(-40, 40), y = aim.y + rand(-40, 40) }, radius = radius,
							expendQty = RC.config.ground.artilleryRounds, expendQtyEnabled = true },
					})
					record.salvos = (record.salvos or 0) + 1
					G.stats.artyConvoySalvos = (G.stats.artyConvoySalvos or 0) + 1
					if RC.world.noteJunk then
						RC.world.noteJunk(aim)
					end
				end
			end
		end
	end
	if record.state == "home" then
		record.state = "returning"
		reroute(name, { waypoint(p, 0, "On Road"), waypoint(record.home, RC.config.ground.convoySpeed, "On Road") })
		if RC.convoyOps then
			RC.convoyOps.event(name, record, "returning")
		end
	elseif record.state == "returning" then
		if T.distance(p, record.home) <= 600 or D.now() - record.sentAt > (c.timeoutSeconds or 7200) then
			finish("home")
		end
	end
end

-- The air bridge: per side, the airfield lowest on supply gets a transport flight
-- (in addition to convoys; the only way in where the road is cut). The load is
-- strategic airlift from outside the theater, not taken from another base.
function G.airBridge()
	local logistics = RC.logistics
	if not (logistics.enabled() and RC.air.ready) then
		return 0
	end
	local sent = 0
	for _, side in ipairs({ "blue", "red" }) do
		local worst, level = nil, RC.config.logistics.airBridgeBelow
		for _, cp in ipairs(T.cpsOf(side)) do
			-- (a base a convoy or another flight is already bringing supplies to waits;
			-- only front and hub airfields: the rear is simulated)
			local tier = logistics.tierOf(cp)
			if cp.type == "airbase" and (tier == 0 or tier == 1) and not hasConvoyTo(cp) and not flightInbound(cp) then
				local l = logistics.level(cp) - (cp.securing and 1 or 0)
				if l < level then
					worst, level = cp, l
				end
			end
		end
		if worst then
			local cp = worst
			if RC.air.airlift({
				side = side, pos = cp.pos, name = "supplies for " .. cp.name, kind = "supplies", destination = cp,
				onArrive = function(tons)
					if cp.owner == side then
						logistics.deliver(cp, tons * 0.5, tons * 0.5)
						logistics.arrived(cp)
						D.log(string.format("logistics: %.0f t of supplies flown in to %s", tons, cp.name))
					end
				end,
			}) then
				sent = sent + 1
			end
		end
	end
	return sent
end

-- A load flown to `cp` from the stock of a base behind the front (helicopter to a FOB
-- or airfield, transport plane to an airfield). Returns true if a flight left.
function G.flySupplies(cp, name)
	local logistics = RC.logistics
	local side = cp.owner
	local taken = { fuel = 0, ammo = 0 }
	return RC.air.airlift({
		side = side, pos = cp.pos, name = name, kind = "frontSupply", destination = cp,
		-- The load comes out of the stock of the base the aircraft flies from.
		canSource = function(base, tons)
			local fuel, ammo = logistics.spare(base)
			return base ~= cp and (logistics.tierOf(base) ~= 0 or not logistics.hasRear(side)) and fuel + ammo >= tons
		end,
		onLaunch = function(base, tons)
			taken.fuel, taken.ammo = logistics.take(base, tons)
		end,
		onArrive = function()
			if cp.owner == side then
				logistics.deliver(cp, taken.fuel, taken.ammo)
				logistics.arrived(cp)
				D.log(string.format("logistics: %.0f t of supplies flown in to %s from the rear", taken.fuel + taken.ammo, cp.name))
			end
		end,
	})
end

-- Supply flights to the front (owner, after the Golan Heights run): per side, every
-- logistics.frontAirSupplySeconds, the front base with the most room in its stores
-- gets a load flown in from a rear base's stock: a helicopter lands it at a FOB or
-- airfield, a transport plane at an airfield.
G.nextAirSupply = {}

function G.frontAirSupply()
	local logistics, lcfg = RC.logistics, RC.config.logistics
	if not (logistics.enabled() and RC.air.ready and lcfg.frontAirSupplySeconds) then
		return 0
	end
	local sent = 0
	for _, side in ipairs({ "blue", "red" }) do
		if D.now() >= (G.nextAirSupply[side] or 0) then
			local best, bestRoom = nil, 0
			for _, cp in ipairs(T.cpsOf(side)) do
				-- Front bases, and hubs one step back (at half weight): airfields, FARPs, FOBs.
				local tier = logistics.tierOf(cp)
				if (tier == 0 or tier == 1) and not hasConvoyTo(cp) and not flightInbound(cp) then
					local fuelRoom, ammoRoom = logistics.deficit(cp, lcfg.storageFactor)
					local fuelTarget, ammoTarget = logistics.target(cp)
					local room = (fuelRoom + ammoRoom) / (fuelTarget + ammoTarget) * ((tier == 0) and 1 or 0.5)
					if fuelRoom + ammoRoom >= RC.config.air.airlift.heliTons and room > bestRoom then
						best, bestRoom = cp, room
					end
				end
			end
			if best then
				if G.flySupplies(best, "front supplies for " .. best.name) then
					sent = sent + 1
				end
				-- Tried or not, the next one waits (no free aircraft: the log says so).
				G.nextAirSupply[side] = D.now() + lcfg.frontAirSupplySeconds
			end
		end
	end
	return sent
end

-- Living enemy convoys for the commander: { name, pos, side, to }.
local function emplacementById(id)
	for _, e in ipairs(S.emplacements) do
		if e.id == id then
			return e
		end
	end
	return nil
end

-- Motorpools have their own commander task (AttackMotorpools); FOBs stay
-- interdiction targets.
local function isMotorpool(record)
	local e = record.kind == "emplacement" and emplacementById(record.emplacement)
	return e and e.kind == "motorpool" and RC.config.commander.motorpools ~= false
end

function G.convoysOf(side)
	local out = {}
	for name, record in pairs(G.groups) do
		if (record.kind == "convoy" or record.kind == "attackconvoy" or record.kind == "artyconvoy")
			and record.side == side and liveCount(record) > 0 then
			out[#out + 1] = { name = name, pos = leadPosition(name) or S.cps[record.cp].pos, to = record.to }
		elseif record.kind == "emplacement" and record.side == side and liveCount(record) > 0 and not isMotorpool(record) then
			out[#out + 1] = { name = name, pos = leadPosition(name) or S.cps[record.cp].pos, to = record.cp }
		end
	end
	table.sort(out, function(a, b) return a.name < b.name end)
	return out
end

-- The motorpools of `side` as commander targets (Retribution's motorpool_targets):
-- { kind = "group", id = group name, cpId, name, pos, units }.
function G.motorpoolsOf(side)
	local out = {}
	for name, record in pairs(G.groups) do
		if record.side == side and liveCount(record) > 0 and isMotorpool(record) then
			local e = emplacementById(record.emplacement)
			local cp = S.cps[record.cp]
			out[#out + 1] = { kind = "group", id = name, cpId = record.cp, pos = leadPosition(name) or e.pos,
				name = "motorpool of " .. (cp and cp.name or "?"), units = liveCount(record) }
		end
	end
	table.sort(out, function(a, b) return a.id < b.id end)
	return out
end

-- Air assault (Retribution's PlanAirAssault). A base is undefended when no live
-- ground unit of its owner stands inside its capture radius: campaign groups,
-- garrison and air-defence vehicles of its objectives (state and lead positions).
function G.undefended(cp)
	if not (cp.capturable and cp.captureRadius) then
		return false
	end
	local owner = cp.owner
	if owner ~= "neutral" then
		for name, record in pairs(G.groups) do
			if record.side == owner and liveCount(record) > 0 and record.kind ~= "convoy" then
				local p = leadPosition(name)
				if p and T.distance(p, cp.pos) <= cp.captureRadius then
					return false
				end
			end
		end
	end
	for _, id in ipairs(cp.objectives or {}) do
		local objective = S.objectives[id]
		if objective and objective.owner == owner then
			for _, group in ipairs(objective.groups) do
				for _, unit in ipairs(group.units) do
					if unit.alive and unit.kind == "vehicle" and T.distance(unit.src.pos, cp.pos) <= cp.captureRadius then
						return false
					end
				end
			end
		end
	end
	return true
end

-- The troops of an air assault, landed at `lz`: they walk to the base centre and
-- take it by the capture rule, front or not (G.captureCheck).
function G.spawnAssault(side, target, lz)
	local cfg = RC.config.ground
	local mix = squadMix(side, cfg.infantrySize)
	if not mix then
		return nil
	end
	local name = spawnGroup(side, mix[1], #mix, lz, 0,
		{ waypoint(lz, cfg.squads.footSpeed), waypoint(target.pos, cfg.squads.footSpeed) },
		{ kind = "assault", cp = target.id, enemy = target.id, class = "INFANTRY", mix = mix })
	if name then
		G.stats.assaults = (G.stats.assaults or 0) + 1
		D.log(string.format("ground: %s air assault troops (%d men) landed at %s", side, #mix, target.name))
	end
	return name
end

-- Stuck vehicles (after Pretense's GroupMonitor.isStuck; ground.stuck): the lead of a
-- convoy or reinforcement that moved less than stuck.minMove in stuck.seconds is sent
-- again from where it stands, by road to where it was going. Returns "moving",
-- "rerouted" or "stuck" (out of tries: the caller recalls it).
G.stats.stuckReroutes, G.stats.stuckGaveUp = 0, 0
-- A convoy that has not moved (owner, 2026-12-02: trucks stood among a depot's tanks):
-- "On Road" again from where it stands is the same blocked way, so it first drives
-- off road to a point of its own road stuck.unstickAhead metres on, then on along
-- the road. Returns true if it was sent.
function G.convoyUnstick(name, record, p)
	local road = record.road
	if not (road and #road >= 2) then
		return false
	end
	local from, best = 1, math.huge
	for i = 1, #road - 1 do
		local d = T.distance(p, road[i])
		if d < best then
			from, best = i, d
		end
	end
	local rest = {}
	for i = from, #road do
		rest[#rest + 1] = road[i]
	end
	local ahead = (RC.config.ground.stuck.unstickAhead or 300) * (record.stuckTries or 1)
	local target, _ = pointAlong(rest, math.min(ahead, routeLength(rest) * 0.5))
	target = (G.landPoint(target))
	local speed = RC.config.ground.convoySpeed
	local points = { waypoint(p, speed, "Off Road"), waypoint(target, speed, "Off Road") }
	for i = 1, #rest do
		if i == #rest or T.distance(rest[i], p) > T.distance(target, p) then
			points[#points + 1] = waypoint(rest[i], speed, "On Road")
		end
	end
	return reroute(name, points) and true or false
end

function G.stuckCheck(name, record, p)
	local cfg = RC.config.ground.stuck
	if not (cfg and cfg.enabled) or not p then
		return "moving"
	end
	local now = D.now()
	if record.scatterUntil and now < record.scatterUntil then
		record.lastPos, record.lastMoveAt = p, now -- (scattered under air attack, not stuck)
		return "moving"
	end
	if not record.lastPos or T.distance(p, record.lastPos) >= cfg.minMove then
		if record.greenToMove and record.lastPos then
			record.greenToMove = nil
			local alarm = RC.config.ground.alarm or {}
			D.setGroupOption(name, 9, alarm[record.kind] or alarm.line or 2)
		end
		record.lastPos, record.lastMoveAt = p, now
		return "moving"
	end
	local convoyish = record.kind == "convoy" or record.kind == "attackconvoy" or record.kind == "artyconvoy"
	if now - (record.lastMoveAt or now) < ((convoyish and cfg.convoySeconds) or cfg.seconds) then
		return "moving"
	end
	record.stuckTries = (record.stuckTries or 0) + 1
	record.lastMoveAt = now
	if record.stuckTries > cfg.reroutes or not record.dest then
		G.stats.stuckGaveUp = G.stats.stuckGaveUp + 1
		return "stuck"
	end
	if convoyish then
		record.greenToMove = true
		D.setGroupOption(name, 9, 1) -- alarm state green: nothing in it stays deployed
	end
	local speed = convoyish and RC.config.ground.convoySpeed or RC.config.ground.advanceSpeed
	if not (record.road and G.convoyUnstick(name, record, p)) then
		reroute(name, { waypoint(p, 0, "On Road"), waypoint(record.dest, speed, "On Road") })
	end
	G.stats.stuckReroutes = G.stats.stuckReroutes + 1
	D.detail(string.format("ground: %s %s has not moved for %d min; sent again from where it stands (try %d of %d)",
		record.side or "?", convoyish and "convoy" or "reinforcement", math.floor(((convoyish and cfg.convoySeconds) or cfg.seconds) / 60),
		record.stuckTries, cfg.reroutes))
	return "rerouted"
end

-- A recalled convoy's fuel and ammo go back to its source base, if its side still holds
-- it; else to the nearest connected base the side holds; else they are lost (Dec 1
-- review: the load went to the source even after the enemy had taken it).
function G.returnLoad(record)
	local fuel, ammo = record.fuel or 0, record.ammo or 0
	if not RC.logistics.enabled() or fuel + ammo <= 0 then
		return nil
	end
	local source = S.cps[record.cp]
	local to = (source and source.owner == record.side) and source or nil
	if not to and source then
		local best = math.huge
		for _, id in ipairs(source.connected or {}) do
			local other = S.cps[id]
			if other and other.owner == record.side and other.type ~= "offmap" then
				local d = T.distance(other.pos, source.pos)
				if d < best then
					to, best = other, d
				end
			end
		end
	end
	if to then
		RC.logistics.deliver(to, fuel, ammo)
	else
		RC.logistics.stats.lost = RC.logistics.stats.lost + fuel + ammo
		D.log(string.format("ground: a recalled %s convoy has no base of its side to go back to; %.0f t of supplies lost",
			tostring(record.side), fuel + ammo))
	end
	return to
end

local function finishConvoy(name, record, arrived)
	local cp = S.cps[record.to]
	local fraction = arrived and (liveCount(record) / record.trucks) or 0
	local delivered, lost = 0, 0
	for variant, n in pairs(record.cargo) do
		local pending = cp.pendingOrders[variant] or 0
		local take = math.min(n, pending)
		local got = math.floor(take * fraction + 0.5)
		if take > 0 then
			cp.pendingOrders[variant] = (pending - take > 0) and (pending - take) or nil
			if got > 0 and cp.owner == record.side then
				cp.armor[variant] = (cp.armor[variant] or 0) + got
			end
			delivered = delivered + got
			lost = lost + take - got
		end
	end
	if arrived and cp.owner == record.side then
		cp.supply = math.min(1, (cp.supply or 1) + RC.config.ground.supplyPerConvoy * fraction)
		if RC.logistics.enabled() then
			RC.logistics.deliver(cp, (record.fuel or 0) * fraction, (record.ammo or 0) * fraction)
		end
		RC.logistics.arrived(cp)
		local rules = S.data.rules
		cp.strength = math.max(rules.baseMinStrength, math.min(rules.baseMaxStrength,
			cp.strength + RC.config.ground.supplyStrength * fraction))
	end
	local supplies = (record.fuel or 0) + (record.ammo or 0)
	RC.logistics.stats.lost = RC.logistics.stats.lost + supplies * (1 - fraction)
	if RC.commander.noteRoad and record.trucks then
		RC.commander.noteRoad(record.side, record.cp, record.to, record.trucks, record.trucks - liveCount(record))
	end
	-- Convoys and helicopters together (owner, after the Syria North run): what a
	-- convoy lost on the road is made up by a supply flight at once, if the base still
	-- needs it and an aircraft is free.
	local lcfg = RC.config.logistics
	if lcfg.airTopUp and RC.logistics.enabled() and record.trucks and liveCount(record) < record.trucks
		and cp.owner == record.side and RC.logistics.level(cp) < lcfg.resupplyBelow and not flightInbound(cp) then
		if G.flySupplies(cp, "supplies for " .. cp.name .. " (convoy losses)") then
			G.stats.topUps = (G.stats.topUps or 0) + 1
			D.log(string.format("logistics: %s lost %d of %d trucks on the way to %s; a supply flight makes it up",
				record.side, record.trucks - liveCount(record), record.trucks, cp.name))
		end
	end
	D.detail(string.format("ground: convoy to %s %s: %d vehicles and %.0f t of supplies delivered, %d vehicles and %.0f t lost",
		cp.name, arrived and "arrived" or "was destroyed", delivered, supplies * fraction, lost, supplies * (1 - fraction)))
	G.stats.convoysArrived = (G.stats.convoysArrived or 0) + (arrived and 1 or 0)
	G.stats.convoysLost = (G.stats.convoysLost or 0) + (arrived and 0 or 1)
	if record.big then
		local big = G.bigSupply() or {}
		if arrived and cp.owner == record.side and (big.arrivalStrength or 0) > 0 then
			-- The big convoy is an objective: its arrival strengthens the base more.
			local rules = S.data.rules
			cp.strength = math.max(rules.baseMinStrength, math.min(rules.baseMaxStrength,
				cp.strength + big.arrivalStrength * fraction))
		end
		if RC.convoyOps then
			RC.convoyOps.finished(name, record, arrived and "arrived" or "destroyed",
				{ tons = supplies * fraction, vehicles = delivered, alive = liveCount(record) })
		end
	end
	despawn(name)
	S.touch()
end

---------------------------------------------------------------------------
-- The live front: reinforcements, pushes, artillery, convoy arrivals. Runs every
-- ground.liveSeconds; this is where the ground war reacts between turns.
---------------------------------------------------------------------------

-- A side's groups at a front and their units; the third value counts only the units
-- that are on the line (a reinforcement still on the road from its base holds nothing:
-- after the Golan Heights run, red's steady trickle of groups on the road kept blue's
-- winning line from ever breaking through).
local function sideAtFront(cp, enemy)
	local groups, units, onLine = {}, 0, 0
	for name, record in pairs(G.groups) do
		if record.cp == cp.id and record.enemy == enemy.id and (record.kind == "front" or record.kind == "reinforce") then
			groups[#groups + 1] = name
			local n = liveCount(record)
			units = units + n
			if record.kind == "front" then
				onLine = onLine + n
			end
		elseif record.cp == cp.id and record.enemy == enemy.id and record.kind == "intercept" then
			-- Interception groups fight on the own side of the line: they hold it, but
			-- take no line orders (they hunt the enemy groups that got past).
			local n = liveCount(record)
			units, onLine = units + n, onLine + n
		end
	end
	return groups, units, onLine
end

-- 0..1: how far `mine` is from parity (0) toward breakthrough superiority (1).
local function edgeOf(mine, theirs)
	if theirs <= 0 then
		return 1
	end
	local ratio = RC.config.ground.momentum.breakthroughRatio
	return math.max(0, math.min(1, (mine / theirs - 1) / (ratio - 1)))
end
G.edgeOf = edgeOf

-- How far this side's momentum on a front is ahead of the enemy's: 0..1.
function G.momentumLead(cp, enemy)
	local mine = G.momentum[cp.id .. "|" .. enemy.id] or 0
	local theirs = G.momentum[enemy.id .. "|" .. cp.id] or 0
	return math.max(0, mine - theirs)
end

local function reinforce(cp, enemy, groups, assault)
	local cfg = RC.config.ground
	local key = frontKey(cp, enemy)
	-- Momentum brings units: the side that is winning the fight fields more groups
	-- and gets them sooner.
	local lead = G.momentumLead(cp, enemy)
	local surge = 0
	if lead >= cfg.momentum.surgeAt then
		surge = math.min(cfg.momentum.surgeGroups, math.ceil(lead * 2 * cfg.momentum.surgeGroups))
	end
	local maxGroups, maxUnits = frontCaps(cp, enemy)
	local have = #groups + #G.secondWave(cp, enemy) -- (they are part of the line)
	if assault then
		if have >= maxGroups + 2 + surge then
			return
		end
	elseif have >= maxGroups + surge or D.now() < (G.nextReinforce[key] or 0) then
		return
	end
	if RC.frontfocus and RC.frontfocus.full and RC.frontfocus.full() then
		return -- (the server is at its hard limit: rc_frontfocus)
	end
	local used = fielded(cp)
	local variant, free = pickVariant(cp, SLOT_CLASSES[G.random(1, #SLOT_CLASSES - 1)], used)
	if not variant then -- that class is used up: any line vehicle the base still has
		variant, free = pickVariant(cp, { "TANK", "IFV", "APC", "ATGM", "RECON" }, used)
	end
	if not variant then
		return
	end
	local pause = rand(cfg.reinforceSeconds[1], cfg.reinforceSeconds[2])
	if RC.frontfocus and RC.frontfocus.enabled() then
		pause = pause * RC.frontfocus.reinforceFactor(cp, enemy) -- (faster where players fight)
	end
	if surge > 0 then
		pause = pause * math.max(cfg.momentum.surgeInterval, 1 - lead * 2 * (1 - cfg.momentum.surgeInterval))
		G.stats.surges = (G.stats.surges or 0) + 1
	end
	G.nextReinforce[key] = D.now() + pause
	local class = S.data.unitTypes.ground[variant].unitClass
	local lateral = (RC.frontfocus and RC.frontfocus.reinforceLateral(cp, enemy)) or rand(-1.5, 1.5) * cfg.groupSpacing
	local size = math.min(free, maxUnits, G.random(2, 4))
	if sendUp(cp, enemy, variant, size, class, lateral) then
		D.detail("ground: " .. cp.name .. " sends " .. (assault and "an assault group" or "reinforcements")
			.. " to the front (" .. variant .. ")"
			.. ((surge > 0) and string.format(" on momentum (lead %.2f, %d extra groups allowed)", lead, surge) or ""))
		return true
	end
	G.nextReinforce[key] = D.now() + 60 -- (a player is near its start: it leaves once nobody is)
end

-- A side that answers the players (balance.answer) and holds less than `gatherBelow` of the
-- enemy's line does not feed its reserve in group by group, which only loses it group by
-- group: it waits for gatherUnits vehicles at the base, then sends them off together.
local function reinforceTogether(cp, enemy, groups)
	local a = RC.balance and RC.balance.answers(cp.owner)
	if not a or (a.gatherGroups or 0) <= 1 or not (RC.frontfocus and RC.frontfocus.isHot(cp, enemy)) then
		return reinforce(cp, enemy, groups)
	end
	local _, _, mine = sideAtFront(cp, enemy)
	local _, _, theirs = sideAtFront(enemy, cp)
	if mine >= theirs * a.gatherBelow then
		return reinforce(cp, enemy, groups)
	end
	local free = G.spareVehicles(cp)
	if mine > 0 and free < a.gatherUnits and next(cp.pendingOrders) then
		return -- (more are on their way to the base)
	end
	local key = frontKey(cp, enemy)
	for _ = 1, a.gatherGroups do
		G.nextReinforce[key] = 0
		if not reinforce(cp, enemy, groups) then
			break
		end
		groups = (sideAtFront(cp, enemy))
	end
end

-- The enemy line is gone: step forward along the road toward the enemy base.
-- Inside a live pass, `fn` runs as a step of its own right after the current step
-- (one group's route per step: road path, ground and view checks cost DCS several
-- milliseconds a group, and a breakthrough re-routed every group of the front in one
-- frame, up to 342 ms, owner's dcs.log 2026-12-02). Outside a pass, one a frame (G.nextFrame).
local function perGroup(kind, label, fn)
	local job = G.liveRunning
	if job then
		job.inserted = job.inserted + 1
		table.insert(job.steps, job.at + job.inserted, { kind = kind, label = label, fn = fn })
	else
		G.nextFrame(kind, label, fn) -- (one group a frame outside a pass: a front focus re-spread)
	end
end

-- Has the line's force come up to where the last push sent it? A push moves the line
-- pushStep (3 km) every live tick (2 min), its vehicles drive about 1 km in that time:
-- the next push waits until half of them are within pushCatchUp m of their places (at
-- most pushMaxWait s), else their cross-country way grows with every push.
G.pushedAt = {} -- frontKey -> mission time of the last push
function G.caughtUp(key, groups)
	local cfg = RC.config.ground.momentum
	local within = cfg.pushCatchUp or 0
	local last = G.pushedAt[key]
	if within <= 0 or not last or D.now() - last >= (cfg.pushMaxWait or 600) then
		return true
	end
	local there, count = 0, 0
	for _, name in ipairs(groups) do
		local record = G.groups[name]
		local p = record and record.dest and leadPosition(name)
		if p then
			count = count + 1
			if T.distance(p, record.dest) <= within then
				there = there + 1
			end
		end
	end
	return count == 0 or there * 2 >= count
end

local function push(cp, enemy, groups, mine, theirs)
	local cfg = RC.config.ground
	local key = frontKey(cp, enemy)
	if not G.caughtUp(key, groups) then
		G.stats.pushesWaited = (G.stats.pushesWaited or 0) + 1
		return
	end
	local limit = G.forwardLimit(cp, enemy) -- (along the route, as lineOf moves the line)
	local pushed = math.min(limit, (G.push[key] or 0) + rand(cfg.pushStep[1], cfg.pushStep[2]))
	if pushed == (G.push[key] or 0) then
		return
	end
	G.push[key] = pushed
	G.pushedAt[key] = D.now()
	local atBase = pushed >= limit - 500
	for _, name in ipairs(groups) do
		perGroup("push route", name, function()
			local record = G.groups[name]
			if not record then
				return -- (gone since the push was decided)
			end
			local target
			if atBase then
				target = offset(enemy.pos, 0, rand(-400, 400), rand(-400, 400))
			else
				target = standPoint(cp, enemy, record.class, record.lateral, true)
			end
			local flank = not atBase and record.flank and RC.frontfocus and RC.frontfocus.flankRoute(name, record, cp, enemy)
			if flank then
				if not G.keepsWay(name, record.flankTarget) then
					reroute(name, flank)
				end
			elseif not G.pickingUp(record) and not record.hunting and not G.keepsWay(name, target) then
				G.moveTo(name, target, cfg.advanceSpeed, "Rank")
			end
		end)
	end
	-- The infantry advances on foot with the push.
	for _, name in ipairs(G.infantryAt(cp, enemy)) do
		walk(name, infantryTarget(cp, enemy, G.groups[name].lateral))
	end
	G.stats.pushes = (G.stats.pushes or 0) + 1
	D.log(string.format("ground: %s breaks through toward %s (%.1f km past the front%s, %d units on the line against %d)",
		cp.name, enemy.name, pushed / 1000, atBase and ", assaulting the base" or "", mine or 0, theirs or 0))
	RC.frontline.requestRedraw()
	RC.commander.requestPlan()
end

---------------------------------------------------------------------------
-- Momentum: the front moves all the time (owner design).
---------------------------------------------------------------------------

G.momentum = {} -- "cpId|enemyId" -> 0..1, built by kills against that enemy's line
G.movedSince = {} -- "cpId|enemyId" -> metres the line moved since the groups were last moved

-- An enemy front unit was killed (rc_events, on the kill event).
function G.kill(victimUnit, byAir)
	local groupName = G.unitGroup[victimUnit]
	local record = groupName and G.groups[groupName]
	if not record or record.kind == "convoy" or not record.enemy then
		return
	end
	local cfg = RC.config.ground.momentum
	local key = record.enemy .. "|" .. record.cp -- the killer's side of that front
	G.momentum[key] = math.min(1, (G.momentum[key] or 0) + (byAir and cfg.perAirKill or cfg.perKill))
end

-- Every line group of cp's side of the front gets its route again; with `only` (a
-- set of group names: rc_frontfocus's re-spread) just those. One group a frame
-- (G.nextFrame): each route can be a road search.
local function rerouteFront(cp, enemy, only)
	local speed = RC.config.ground.advanceSpeed
	local function wanted(name, record)
		return record and record.cp == cp.id and record.enemy == enemy.id and record.kind == "front"
			and not G.pickingUp(record) and not record.hunting and (not only or only[name])
	end
	local names = {}
	for name, record in pairs(G.groups) do
		if wanted(name, record) then
			names[#names + 1] = name
		end
	end
	table.sort(names)
	for _, name in ipairs(names) do
		perGroup("line route", name, function()
			local record = G.groups[name]
			if not wanted(name, record) then
				return
			end
			local flank = record.flank and RC.frontfocus and RC.frontfocus.flankRoute(name, record, cp, enemy)
			if flank then
				if not G.keepsWay(name, record.flankTarget) then
					reroute(name, flank) -- (a flanker keeps to its flank: rc_frontfocus)
				end
			else
				local attackingStance = ADVANCE[cp.stances[enemy.id] or "DEFENSIVE"]
				local target, _, good = standPoint(cp, enemy, record.class, record.lateral,
					attackingStance and record.class ~= "SHORAD")
				if good and not G.keepsWay(name, target) then
					G.moveTo(name, target, speed, "Rank")
				end
			end
		end)
	end
	for _, name in ipairs(G.infantryAt(cp, enemy)) do -- the infantry keeps its place on foot
		if not only or only[name] then
			walk(name, infantryTarget(cp, enemy, G.groups[name].lateral))
		end
	end
end
G.rerouteFront = rerouteFront

-- Distance from the line to the nearest place a push can draw men and vehicles
-- from: the base itself, or one of the side's own forward motorpools or FOBs.
-- A motorpool or FOB set up during the mission opens when its crew, sent from the
-- base by road, is there (or after 40 minutes).
function G.emplacementOpening(e)
	if not e.opening then
		return false
	end
	local p = nil
	for name, record in pairs(G.groups) do
		if record.kind == "emplacement" and record.emplacement == e.id then
			p = leadPosition(name)
		end
	end
	local waited = D.now() - e.opening
	if (p and T.distance(p, e.pos) < 600) or waited > 2400 or waited < 0 then
		e.opening = nil
		return false
	end
	return true
end

local function supportDistance(cp, enemy, line)
	local best, from = T.distance(cp.pos, line), cp.pos
	for _, e in ipairs(S.emplacements) do
		if e.side == cp.owner and e.cp == cp.id and e.enemy == enemy.id and not G.emplacementOpening(e) then
			local d = T.distance(e.pos, line)
			if d < best then
				best, from = d, e.pos
			end
		end
	end
	return best, from
end
G.supportDistance = supportDistance

-- Siege (overnight run, Dust To Dust): after blue took FOB Tang-e Dalan its base had
-- strength 0, so the new front was set 5 km from it. Red, on BREAKTHROUGH with 25
-- vehicles against 10, crept to the edge (advanceLine never goes closer than 3.5 km
-- to the enemy base) within minutes and then stood there for 3.5 campaign hours:
-- blue's line sat back on RETREAT out of reach, nothing died, so no momentum, and a
-- breakthrough needs the enemy line gone or a 3:1 lead with momentum. Now a side with
-- an attacking stance whose line has stood at that edge (or got no closer, within
-- siegeWithin of the base) for momentum.siegeSeconds,
-- and is not outnumbered on the line (siegeRatio), assaults the base with the push
-- (into the capture zone; the contest and hunt rules take it from there).
G.blockedSince = {} -- frontKey -> mission time the attacking line reached the edge
G.siegeLogged = {}
G.lastLineDist = {} -- frontKey -> the line's distance to the enemy base at the last tick

function G.siegeDue(cp, enemy, stance, units, mine, enemyUnits)
	local cfg = RC.config.ground.momentum
	local key = frontKey(cp, enemy)
	-- Stuck: at the edge, or no closer than one tick ago (a bending road: the line
	-- moves along it and gets no nearer), within siegeWithin of the base.
	local d = T.distance((lineOf(cp, enemy)), enemy.pos)
	local last = G.lastLineDist[key]
	G.lastLineDist[key] = d
	-- ...or the line has used up its whole advance along the road (lineOf clamps it
	-- there): Black Sea's bending road ends such a line 9.7 km from the base.
	local forward = shiftOf(cp, enemy) + (G.push[key] or 0) - (G.push[frontKey(enemy, cp)] or 0)
	local atLimit = forward >= G.forwardLimit(cp, enemy) - cfg.creep
	local stuck = atLimit or d - 3500 <= cfg.creep or (last ~= nil and last - d < cfg.creep * 0.5)
	local blocked = cfg.siegeSeconds and units > 0 and ADVANCE[stance] and stuck
		and (d <= (cfg.siegeWithin or 8000) or atLimit)
	if not blocked then
		G.blockedSince[key], G.siegeLogged[key] = nil, nil
		return false
	end
	local now = D.now()
	if not G.blockedSince[key] then
		G.blockedSince[key] = now
		return false
	end
	if now - G.blockedSince[key] < cfg.siegeSeconds or (mine or 0) < (cfg.siegeRatio or 1) * (enemyUnits or 0) then
		return false
	end
	if not G.siegeLogged[key] then
		G.siegeLogged[key] = true
		G.stats.sieges = (G.stats.sieges or 0) + 1
		D.log(string.format("ground: %s has stood at the edge of %s for %d min with no way forward; it assaults the base (%d units on the line against %d)",
			cp.name, enemy.name, math.floor((now - G.blockedSince[key]) / 60 + 0.5), mine or 0, enemyUnits or 0))
	end
	return true
end

-- One live tick of one side at one front. Creep and momentum move the LINE the units
-- hold (owner design: momentum acts on units only; base strength changes only
-- through the battle result each turn). The push needs units on the line and
-- manpower close behind it.
local function advanceLine(cp, enemy, groups, units, enemyUnits, mine)
	local cfg = RC.config.ground.momentum
	local key = frontKey(cp, enemy)
	local m = G.momentum[key] or 0
	local decayed = m * cfg.decay
	G.momentum[key] = (decayed > 0.01) and decayed or nil
	if units == 0 then
		return
	end
	local stance = cp.stances[enemy.id] or "DEFENSIVE"
	local step = (ADVANCE[stance] and cfg.creep or 0) + m * cfg.step
	if step <= 0 then
		return
	end
	step = step * (0.5 + (cp.strength or 0)) / (0.5 + (enemy.strength or 0)) -- health of the two bases
	if enemyUnits > 0 then
		-- Slowed by contact, less so the more the line outnumbers the enemy's.
		step = step * (cfg.contact + (1 - cfg.contact) * edgeOf(mine or units, enemyUnits))
	end
	local line = lineOf(cp, enemy)
	local support = supportDistance(cp, enemy, line)
	local factor = 1 - (support - cfg.supportNear) / (cfg.supportFar - cfg.supportNear)
	step = step * math.max(0, math.min(1, factor))
	-- Never into the enemy base this way: that takes a collapsed line (push) or a capture.
	local room = T.distance(line, enemy.pos) - 3500
	step = math.min(step, room)
	if step <= 1 then
		return
	end
	addShift(cp, enemy, step)
	G.movedSince[key] = (G.movedSince[key] or 0) + step
	G.movedSinceDraw = (G.movedSinceDraw or 0) + step
	if G.movedSinceDraw >= RC.config.draw.front.largeChange then
		G.movedSinceDraw = 0
		RC.frontline.requestRedraw()
	end
	if G.movedSince[key] >= cfg.rerouteEvery then
		G.movedSince[key] = 0
		rerouteFront(cp, enemy)
		rerouteFront(enemy, cp)
		local shift = shiftOf(cp, enemy)
		if shift >= 0 then
			D.detail(string.format("ground: %s gains ground toward %s (line %.1f km past where it started, momentum %.2f, support %.0f km behind)",
				cp.name, enemy.name, shift / 1000, m, support / 1000))
		else
			D.detail(string.format("ground: %s wins back ground from %s (line still %.1f km behind where it started, momentum %.2f, support %.0f km behind)",
				cp.name, enemy.name, -shift / 1000, m, support / 1000))
		end
	end
	-- Momentum is carried by units: a strong push brings an assault group forward.
	if m >= cfg.assaultAt and G.spareVehicles(cp) > 0 and reinforce(cp, enemy, groups, true) then
		G.momentum[key] = math.max(0, (G.momentum[key] or 0) - cfg.assaultCost)
	end
end

---------------------------------------------------------------------------
-- Forward motorpools and FOBs (plan section 11: PlaceMotorpools,
-- EstablishForwardBases). Each side places its own when its line is far from
-- support; they are saved, drawn, attackable, and feed the push.
---------------------------------------------------------------------------

local function emplacementGroup(e)
	for name, record in pairs(G.groups) do
		if record.kind == "emplacement" and record.emplacement == e.id then
			return name
		end
	end
	return nil
end

local function emplacementSites(e)
	return { "E|" .. e.id .. "|A", "E|" .. e.id .. "|C", "E|" .. e.id .. "|P" }
end

function G.forgetEmplacementDress(e)
	if RC.dress then
		for _, siteId in ipairs(emplacementSites(e)) do
			RC.dress.removeSite(siteId, true)
		end
	end
end

-- The site dressing of an emplacement (rc_dress): a motorpool (template B) or a FOB
-- supply point (A) beside the road, the FOB's command post (C) on one side of it and
-- its helicopter pads (P) on the other. Returns
-- the places of the live trucks, or nil (dressing off or no fit).
local function dressEmplacement(e)
	if not RC.dress then
		return nil
	end
	local cfg = RC.config.dress
	local enemy, cp = S.cps[e.enemy], S.cps[e.cp]
	local sites = emplacementSites(e)
	local kind = (e.kind == "fob") and "supply" or "motorpool"
	local scale, dropGate = 1, false
	if kind == "motorpool" and enemy and cp then
		local line = lineOf(cp, enemy)
		if T.distance(e.pos, line) < cfg.dispersal.within then
			scale, dropGate = cfg.dispersal.factor, true -- under threat: spread out
		end
	end
	local fit = RC.dress.placeSite(sites[1], { kind = kind, side = e.side, anchor = e.pos, heading = e.heading or 0,
		away = enemy and enemy.pos, scale = scale, dropGate = dropGate, persist = true })
	if not fit then
		return nil
	end
	if e.kind == "fob" then
		local side = fit.mirror and -1 or 1
		-- The command post and the pads each in a step of their own inside a live pass
		-- (emplace.dressSteps; owner's dcs.log 2026-12-02: a FOB set up with all its
		-- dressing in one step took 70 to 201 ms). They need only the supply point's frame.
		local split = RC.config.ground.emplace.dressSteps ~= false
		local function standing()
			if not split then
				return true
			end
			for _, other in ipairs(S.emplacements) do
				if other == e then
					return true
				end
			end
			return false -- (overrun or removed before its turn)
		end
		local function later(what, fn)
			if split then
				perGroup("emplacement dress", what, function()
					if standing() then
						fn()
					end
				end)
			else
				fn()
			end
		end
		later((cp and cp.name or "?") .. " FOB command post", function()
			RC.dress.placeSite(sites[2], { kind = "cp", side = e.side, persist = true,
				frame = { c = offset(fit.c, fit.h, -40, side * 230), h = fit.h } })
		end)
		-- Helicopter pads on the other side of the supply point, clear of it.
		later((cp and cp.name or "?") .. " FOB pads", function()
			local base = S.cps[e.cp]
			RC.dress.placeSite(sites[3], { kind = "pads", side = e.side, persist = true,
				frame = { c = offset(fit.c, fit.h, -20, -side * cfg.fobPads.offset), h = fit.h },
				label = RC.dress.uniquePadLabel(RC.dress.padLabel((base and base.name) or "Forward", "FOB"), sites[3]) })
		end)
	end
	return fit.live
end

-- `driving`: its trucks leave the base for it; false when they cannot leave now.
local function spawnEmplacement(e, driving)
	local trucks = S.data.factions[e.side] and S.data.factions[e.side].logisticsUnits or {}
	if #trucks == 0 or emplacementGroup(e) then
		return
	end
	local count = (e.kind == "fob") and 4 or 3
	local record = { kind = "emplacement", emplacement = e.id, cp = e.cp, enemy = e.enemy, class = "LOGI", trucks = count }
	local start = e.pos
	local live = dressEmplacement(e)
	if live and #live >= count then
		-- The trucks stand in the layout, off the road (the research's option 1: they
		-- stay the emplacement's live units). The dressing stays when the group is
		-- despawned at a redeploy, and goes with the emplacement.
		record.slots, record.dress, record.dressForget = live, emplacementSites(e), false
		start = { x = live[1].x, y = live[1].y }
	end
	local points = { waypoint(start, 0) }
	local cp, enemy = S.cps[e.cp], S.cps[e.enemy]
	if driving and cp and enemy then
		local leave = G.leaveFrom(cp, enemy, count, true)
		if not leave then
			return false
		end
		points = { waypoint(leave.start, 0, "On Road"), waypoint(start, RC.config.ground.convoySpeed, "On Road") }
		start, record.slots = leave.start, leave.slots
	else
		e.opening = nil -- (there since the mission started)
	end
	spawnGroup(e.side, trucks[G.random(1, #trucks)], count, start, e.heading or 0, points, record, false)
end

G.spawnEmplacement = spawnEmplacement

local function removeEmplacement(e, why)
	for i, other in ipairs(S.emplacements) do
		if other == e then
			table.remove(S.emplacements, i)
			break
		end
	end
	local name = emplacementGroup(e)
	if name then
		despawn(name)
	end
	G.forgetEmplacementDress(e)
	local cp = S.cps[e.cp]
	D.log(string.format("ground: %s %s of %s %s", e.side, e.kind, cp and cp.name or "?", why))
	S.touch()
	RC.commander.requestPlan()
end

-- Overrun (owner, map test 2026-11-28: "make sure the fob and motorpool can get overrun
-- and doesn't despawn when falling back"). An emplacement stays where it is when its
-- own line falls back past it; it is lost only to the enemy: its trucks are blown up
-- (wrecks, not a despawn), its dressing goes like any hit site (rc_dress, after
-- razeSeconds), and a FOB's helicopter pads stop at once (no spawning in enemy hands).
local function overrunEmplacement(e, why)
	for i, other in ipairs(S.emplacements) do
		if other == e then
			table.remove(S.emplacements, i)
			break
		end
	end
	local name = emplacementGroup(e)
	local record = name and G.groups[name]
	local blown = 0
	if record then
		-- (its dressing is condemned below, not removed with the group: no despawn)
		record.overrun, record.dress = true, nil
		local ok, group = pcall(Group.getByName, name)
		for _, unit in ipairs(ok and group and group:isExist() and group:getUnits() or {}) do
			local okP, p = pcall(unit.getPoint, unit)
			if okP and p and D.explode({ x = p.x, y = p.z }, RC.config.ground.emplace.overrunPower or 150) then
				blown = blown + 1
			end
		end
	end
	if RC.dress then
		local enemySide = T.enemy(e.side)
		local sites = emplacementSites(e)
		RC.dress.condemn(sites[1], enemySide)
		RC.dress.condemn(sites[2], enemySide)
		RC.dress.removeSite(sites[3], true) -- (the pads: a FARP must not serve the side that lost it)
	end
	local cp = S.cps[e.cp]
	D.log(string.format("ground: %s %s of %s %s (%d trucks destroyed)", e.side, e.kind, cp and cp.name or "?", why, blown))
	S.touch()
	RC.commander.requestPlan()
end
G.overrunEmplacement = overrunEmplacement

-- Is a ground group of `side` that can fight within `radius` of `pos`?
local NOT_FIGHTING = { convoy = true, emplacement = true, repair = true, withdraw = true }
local function sideNear(pos, side, radius)
	for name, record in pairs(G.groups) do
		if record.side == side and not NOT_FIGHTING[record.kind] and liveCount(record) > 0 then
			local p = leadPosition(name)
			if p and T.distance(p, pos) <= radius then
				return true
			end
		end
	end
	return false
end

local function hasEmplacement(cp, enemy, kind)
	for _, e in ipairs(S.emplacements) do
		if e.side == cp.owner and e.cp == cp.id and e.enemy == enemy.id and e.kind == kind then
			return e
		end
	end
	return nil
end

local function manageEmplacements(cp, enemy)
	local cfg = RC.config.ground.emplace
	if not cfg.enabled then
		return
	end
	local line = lineOf(cp, enemy)
	-- Overrun: enemy ground units at it with none of its own side there, or left deep
	-- on the enemy's side of the line. A line that merely fell back past it leaves it
	-- standing (it can be retaken by the line coming forward again).
	for i = #S.emplacements, 1, -1 do
		local e = S.emplacements[i] -- (nil: an overrun took two out of the list)
		if e and e.side == cp.owner and e.cp == cp.id and e.enemy == enemy.id then
			local behindLine = T.distance(e.pos, cp.pos) < T.distance(line, cp.pos)
			local beyond = behindLine and 0 or T.distance(e.pos, line)
			local radius = cfg.overrunRadius or 1500
			if sideNear(e.pos, enemy.owner, radius) and not sideNear(e.pos, e.side, radius) then
				overrunEmplacement(e, "was overrun by enemy ground units")
			elseif beyond > (cfg.overrunDepth or 3000) then
				overrunEmplacement(e, string.format("was overrun (%.1f km inside enemy ground)", beyond / 1000))
			end
		end
	end
	-- A crew that could not leave its base yet (a player near) tries again.
	for _, e in ipairs(S.emplacements) do
		if e.opening and e.side == cp.owner and e.cp == cp.id and e.enemy == enemy.id and not emplacementGroup(e) and D.now() > e.opening then
			spawnEmplacement(e, true)
		end
	end
	local support = supportDistance(cp, enemy, line)
	-- Commander EXT tasks (plan 11, B11): EstablishForwardBases first, PlaceMotorpools
	-- if no FOB is due; the placement is their execute (G.placeEmplacement).
	local H = RC.htn
	local function task(name, kind, when, behind, cost)
		return H.primitive(name, function(s)
			return s.support > when and not hasEmplacement(cp, enemy, kind) and not (G.emplaceBudget and G.emplaceBudget <= 0)
		end, nil, function()
			G.placeEmplacement(cp, enemy, line, kind, behind, cost)
		end)
	end
	H.run(H.compound("SupportFront", function()
		return {
			{ task("EstablishForwardBases", "fob", cfg.fobWhen, cfg.fobBehind, cfg.fobCost) },
			{ task("PlaceMotorpools", "motorpool", cfg.motorpoolWhen, cfg.motorpoolBehind, cfg.motorpoolCost) },
		}
	end), H.state({ support = support }))
end

-- Sets up a FOB or motorpool behind the front (the execute of EstablishForwardBases and
-- PlaceMotorpools).
function G.placeEmplacement(cp, enemy, line, kind, behind, cost)
	local route = routeBetween(cp, enemy)
	local alongLine = T.distance(cp.pos, line)
	local distance = alongLine - rand(behind[1], behind[2])
	if distance < 3000 then
		return
	end
	local wanted, heading = pointAlong(route, distance)
	local pos, good = G.groundPoint(offset(wanted, heading, 0, rand(-150, 150)), nil)
	if not good then
		return
	end
	-- Paid if there is money (like air defence repairs): a side whose budget is spent,
	-- as Retribution's AI leaves it at turn zero, must still be able to support its line.
	local paid = math.min(cost, math.max(0, S.budget[cp.owner] or 0))
	S.budget[cp.owner] = (S.budget[cp.owner] or 0) - paid
	G.serial = G.serial + 1
	local e = { id = cp.owner .. "-" .. kind .. "-" .. G.serial .. "-" .. math.floor(D.now()),
		kind = kind, side = cp.owner, cp = cp.id, enemy = enemy.id, pos = pos, heading = heading, opening = D.now() }
	S.emplacements[#S.emplacements + 1] = e
	if G.emplaceBudget then
		G.emplaceBudget = G.emplaceBudget - 1
	end
	-- Its trucks and dressing in the next step (inside a live pass), not in the frame
	-- that chose the place (emplace.dressSteps).
	if RC.config.ground.emplace.dressSteps ~= false then
		perGroup("emplacement dress", cp.name .. " " .. kind, function()
			for _, other in ipairs(S.emplacements) do
				if other == e then
					spawnEmplacement(e, true)
					return
				end
			end
		end)
	else
		spawnEmplacement(e, true)
	end
	S.touch()
	D.log(string.format("ground: %s sets up a %s %.0f km behind the %s front (cost %d, paid %d)",
		cp.owner, kind, T.distance(pos, line) / 1000, cp.name, cost, paid))
	RC.commander.requestPlan()
end
G.manageEmplacements = manageEmplacements

-- A front short of infantry asks for a helicopter troop drop behind its line.
function G.requestTroops(cp, enemy)
	local alive = 0
	for _, record in pairs(G.groups) do
		if record.kind == "infantry" and record.cp == cp.id and record.enemy == enemy.id and liveCount(record) > 0 then
			alive = alive + 1
		end
	end
	if alive >= RC.config.ground.infantryGroupsByAir then
		return false
	end
	local lateral = rand(-1.5, 1.5) * RC.config.ground.groupSpacing
	local lz, _, good = standPoint(cp, enemy, "INFANTRY", lateral, false)
	if not good then
		return false
	end
	return RC.air.airlift({
		side = cp.owner, pos = lz, name = "troops for the " .. cp.name .. " front", needsHelicopter = true, kind = "troops",
		onArrive = function()
			if cp.owner == S.cps[cp.id].owner and enemy.owner ~= cp.owner then
				G.spawnInfantry(cp, enemy, lateral, lz)
				D.log("ground: helicopter-borne infantry landed at the " .. cp.name .. " front")
			end
		end,
	})
end

-- Fire missions on what the line sees (idea from AIEN's fire missions): the enemy
-- group of this front that one of our line groups can see within spotRange, the
-- nearest such sighting first, and within maxRange of the battery.
local SPOTTED_KINDS = { front = true, reinforce = true, infantry = true, roadblock = true, arty = true, withdraw = true }
local SPOTTER_KINDS = { front = true, reinforce = true, infantry = true }

local function groundPoint(p, above)
	local h = 0
	if land and land.getHeight then
		local ok, v = pcall(land.getHeight, { x = p.x, y = p.y })
		h = ok and type(v) == "number" and v or 0
	end
	return { x = p.x, y = h + above, z = p.y }
end

local function canSee(a, b)
	if not (land and land.isVisible) then
		return true
	end
	local ok, v = pcall(land.isVisible, groundPoint(a, 3), groundPoint(b, 2))
	return not ok or v == true
end

-- { name, pos, record } of the enemy group a battery of `record` should fire at, or nil.
function G.spotTarget(record, from)
	local cfg = RC.config.ground.artillerySpot
	local cp, enemy = S.cps[record.cp], S.cps[record.enemy]
	if not (cfg and cfg.enabled) or not from or not cp or not enemy then
		return nil
	end
	local spotters, targets = {}, {}
	for name, other in pairs(G.groups) do
		if liveCount(other) > 0 and (other.cp == cp.id or other.cp == enemy.id) then
			if other.side == cp.owner and SPOTTER_KINDS[other.kind] then
				spotters[#spotters + 1] = leadPosition(name)
			elseif other.side == enemy.owner and SPOTTED_KINDS[other.kind] then
				local p = leadPosition(name)
				if p and T.distance(p, from) <= cfg.maxRange then
					targets[#targets + 1] = { name = name, pos = p, record = other }
				end
			end
		end
	end
	local best, bestD = nil, cfg.spotRange
	for _, t in ipairs(targets) do
		for _, s in pairs(spotters) do
			local d = T.distance(s, t.pos)
			if d <= bestD and canSee(s, t.pos) then
				best, bestD = t, d
			end
		end
	end
	return best
end

-- Counter-battery (idea from AIEN): a battery that fires is located by an enemy
-- search radar (a live, powered SAM or EWR site within radarRange), and the nearest
-- enemy battery within maxRange answers at the firing position after `delay`
-- (+-35 %), with `chance`: at the first front tick (liveSeconds) after that. One
-- pending answer per battery; not saved (a restart forgets pending answers).
G.counterFire = {} -- battery name -> { at, target, side, shooter, distance, radar }

local function radarCovers(side, pos, range)
	for _, objective in ipairs(S.objectiveList) do
		if objective.owner == side and (objective.kind == "sam" or objective.kind == "ewr")
			and T.distance(objective.pos, pos) <= range and (S.unitCounts(objective)) > 0
			and not (RC.commander.isDark and RC.commander.isDark(objective)) then
			return objective
		end
	end
	return nil
end

local function counterBattery(record, from)
	local cfg = RC.config.ground.counterBattery
	local enemy = S.cps[record.enemy]
	local side = enemy and enemy.owner
	if not (cfg and cfg.enabled) or not from or (side ~= "blue" and side ~= "red") or side == record.side then
		return
	end
	local radar = radarCovers(side, from, cfg.radarRange)
	if not radar then
		return
	end
	local best, bestD = nil, cfg.maxRange
	for name, other in pairs(G.groups) do
		if other.kind == "arty" and not other.arriving and other.side == side and liveCount(other) > 0 and not G.counterFire[name] then
			local p = leadPosition(name)
			local d = p and T.distance(p, from)
			if d and d <= bestD then
				best, bestD = name, d
			end
		end
	end
	if not best or G.random() >= cfg.chance then
		return
	end
	G.counterFire[best] = { at = D.now() + cfg.delay * rand(0.65, 1.35), target = { x = from.x, y = from.y },
		side = side, shooter = record.side, distance = bestD, radar = radar.name }
end

-- Shells near players (ground.artilleryNearPlayers; research P6). Every shell is a
-- weapon DCS simulates and sends to every client: fire missions whose battery or aim
-- point is within radiusNm of a player fire at most roundsPerMinute rounds a minute
-- together; one that would go over is skipped (it costs no shells). Away from players
-- nothing changes. Returns true when the mission may fire.
G.shellsNearPlayers = {} -- { at, rounds } of the last minute
function G.artilleryAllowed(from, aim)
	local cfg = RC.config.ground.artilleryNearPlayers
	local limit = cfg and cfg.roundsPerMinute or 0
	if limit <= 0 or not RC.world.playerPoints then
		return true
	end
	local r = (cfg.radiusNm or 15) * 1852
	local near = false
	for _, p in ipairs(RC.world.playerPoints()) do
		for _, q in ipairs({ from, aim }) do
			if q and (p.x - q.x) * (p.x - q.x) + (p.y - q.y) * (p.y - q.y) <= r * r then
				near = true
			end
		end
	end
	if not near then
		return true
	end
	local now, fired, keep = D.now(), 0, {}
	for _, f in ipairs(G.shellsNearPlayers) do
		if now - f.at < 60 then
			keep[#keep + 1] = f
			fired = fired + f.rounds
		end
	end
	G.shellsNearPlayers = keep
	local rounds = RC.config.ground.artilleryRounds
	if fired + rounds > limit then
		G.stats.artilleryCapped = (G.stats.artilleryCapped or 0) + 1
		return false
	end
	keep[#keep + 1] = { at = now, rounds = rounds }
	return true
end

-- Counter-battery answers that are due (from the front tick).
function G.counterBatteryTick(now)
	now = now or D.now()
	local due = {}
	for name, answer in pairs(G.counterFire) do
		if now >= answer.at then
			due[#due + 1] = name
		end
	end
	table.sort(due)
	for _, name in ipairs(due) do
		local answer = G.counterFire[name]
		G.counterFire[name] = nil
		local battery = G.groups[name]
		local cp = battery and S.cps[battery.cp]
		-- (near players: at most artilleryNearPlayers.roundsPerMinute, before any shells go)
		local allowed = battery ~= nil and liveCount(battery) > 0 and G.artilleryAllowed(leadPosition(name), answer.target)
		local shells = allowed and cp and (not RC.logistics.enabled()
			or RC.logistics.consume(cp, 0, RC.config.logistics.ammoPerFireMission))
		if battery and liveCount(battery) > 0 and cp and cp.owner == answer.side and shells then
			local ok, group = pcall(Group.getByName, name)
			if ok and group and group:isExist() then
				local controller = group:getController()
				D.try("counter-battery fire", controller.pushTask, controller, {
					id = "FireAtPoint",
					params = { point = answer.target, radius = 150, expendQty = RC.config.ground.artilleryRounds, expendQtyEnabled = true },
				})
				G.stats.counterBattery = (G.stats.counterBattery or 0) + 1
				D.detail(string.format("ground: counter-battery: %s artillery of %s answers %s artillery %.1f km away (located by %s)",
					answer.side, cp.name, tostring(answer.shooter), answer.distance / 1000, answer.radar))
			end
		end
	end
end

local function fireMission(name, record)
	local cp, enemy = S.cps[record.cp], S.cps[record.enemy]
	if not cp or not enemy or enemy.owner == cp.owner then
		return
	end
	local from = leadPosition(name)
	-- Where hits on this side came from first (no line-of-sight checks), then what the line sees.
	local spotted = G.hitTarget(record, from) or G.spotTarget(record, from)
	-- Nothing in sight: only now and then a barrage on the enemy line (owner: craters
	-- and wrecked map buildings piled up and the campaign got laggier).
	local spot = RC.config.ground.artillerySpot
	if not spotted and spot and spot.enabled and G.random() >= (spot.blindChance or 1) then
		return
	end
	-- (near players: at most artilleryNearPlayers.roundsPerMinute; checked at the
	-- target, or the enemy line for a blind barrage)
	if not G.artilleryAllowed(from, spotted and spotted.pos or lineOf(cp, enemy)) then
		return
	end
	if RC.logistics.enabled() and not RC.logistics.consume(cp, 0, RC.config.logistics.ammoPerFireMission) then
		return -- no shells
	end
	local aim, radius
	if spotted and spotted.hit then
		local r = ((RC.config.ground.hitReactions or {}).memory or {}).radius or 150
		aim, radius = { x = spotted.pos.x + rand(-40, 40), y = spotted.pos.y + rand(-40, 40) }, r
		spotted.origin.shots = spotted.origin.shots + 1
		G.stats.hitFire = (G.stats.hitFire or 0) + 1
	elseif spotted then
		aim, radius = { x = spotted.pos.x + rand(-60, 60), y = spotted.pos.y + rand(-60, 60) }, 120
		G.stats.spottedFire = (G.stats.spottedFire or 0) + 1
	else
		local line, heading = lineOf(cp, enemy)
		aim, radius = offset(line, heading, rand(800, 2500), rand(-1.5, 1.5) * RC.config.ground.groupSpacing), 250
		G.stats.blindFire = (G.stats.blindFire or 0) + 1
	end
	if RC.world.noteJunk then
		RC.world.noteJunk(aim) -- (its craters are cleared later)
	end
	local ok, group = pcall(Group.getByName, name)
	if ok and group and group:isExist() then
		local controller = group:getController()
		D.try("fire mission", controller.pushTask, controller, {
			id = "FireAtPoint",
			params = { point = { x = aim.x, y = aim.y }, radius = radius, expendQty = RC.config.ground.artilleryRounds, expendQtyEnabled = true },
		})
		D.try("counter-battery", counterBattery, record, from)
	end
end
G.fireMission = fireMission

---------------------------------------------------------------------------
-- Hit reactions (ideas from AIEN, rebuilt for speed; owner, 2026-12-02: "build
-- whatever you recommend with performance in mind"). rc_events hands every
-- S_EVENT_HIT on a unit to G.onHit. A hit on one of our ground groups costs one
-- table lookup; a group reacts at most every minGap seconds (a gun burst is dozens
-- of hits), and nothing searches the map: no unit searches, no line-of-sight checks.
--   1. memory: where a ground shooter stood, for that side's artillery to fire at
--      first (fireMission; the shooter may be an enemy battery: counter-battery)
--   2. suppress: infantry and soft classes hit by aircraft, ships or artillery
--      hold fire for a few seconds
--   3. dismount: a mounted squad gets out when its carrier is hit (spawned a frame
--      later, G.nextFrame)
--   4. scatter: convoys and artillery hit from the air disperse (DCS's own
--      dispersal option, switched on for a while)
-- Suppression and scatter end from one shared sweep timer that runs only while
-- something is waiting. Nothing here is saved: a restart spawns groups with their
-- normal options.
---------------------------------------------------------------------------

G.hitOrigins = {} -- side that was hit -> { { x, y, at, unit, shots }, ... }
G.reactLater = {} -- { at, what, fn }: suppressions and scatters to end
G.dismountQueued = {} -- carrier group name -> true while its dismount waits for a frame

local function hitCfg()
	return RC.config.ground.hitReactions or {}
end

local function reactSweep()
	local now = D.now()
	local keep, due = {}, {}
	for _, job in ipairs(G.reactLater) do
		if now >= job.at then
			due[#due + 1] = job
		else
			keep[#keep + 1] = job
		end
	end
	G.reactLater = keep
	for _, job in ipairs(due) do
		D.try("hit reaction " .. job.what, job.fn)
	end
	if #G.reactLater > 0 then
		return now + (hitCfg().sweepSeconds or 5)
	end
	G.reactSweeping = false
	return nil
end
G.reactSweep = reactSweep

local function reactLater(seconds, what, fn)
	G.reactLater[#G.reactLater + 1] = { at = D.now() + seconds, what = what, fn = fn }
	if not G.reactSweeping and timer and timer.scheduleFunction then
		G.reactSweeping = true
		timer.scheduleFunction(reactSweep, nil, D.now() + math.min(seconds, hitCfg().sweepSeconds or 5))
	end
end

-- Who fired: { name, pos = {x, y}, side, how = "air" | "ship" | "arty" | "ground" }, or nil.
-- One of our own groups is known without asking DCS; anything else costs getDesc.
local function shooterOf(object)
	if not object then
		return nil
	end
	local function call(method)
		local f = object[method]
		if f then
			local ok, v = pcall(f, object)
			if ok then
				return v
			end
		end
		return nil
	end
	local name = call("getName")
	local point = call("getPoint")
	if not name or not point then
		return nil
	end
	name = tostring(name)
	local shooter = { name = name, pos = { x = point.x, y = point.z } }
	local own = G.unitGroup[name] and G.groups[G.unitGroup[name]]
	if own then
		shooter.side = own.side
		shooter.how = (own.kind == "arty" or own.kind == "artyconvoy" or own.class == "ARTILLERY") and "arty" or "ground"
		return shooter
	end
	local coalitionId = call("getCoalition")
	shooter.side = coalitionId and D.sideName(coalitionId) or nil
	local desc = call("getDesc")
	local category = type(desc) == "table" and desc.category or nil
	local attributes = type(desc) == "table" and desc.attributes or {}
	if category == 0 or category == 1 then
		shooter.how = "air"
	elseif category == 3 then
		shooter.how = "ship"
	elseif attributes.Artillery or attributes.MLRS then
		shooter.how = "arty"
	else
		shooter.how = "ground"
	end
	return shooter
end
G.shooterOf = shooterOf

-- 1. Where the shot came from, for the side that was hit. A place within `merge` m of
-- one already kept is refreshed instead; at most `keep` places per side (the oldest go).
local function rememberHit(record, shooter, victimPoint)
	local cfg = hitCfg().memory
	if not (cfg and cfg.enabled) then
		return
	end
	local p = shooter.pos
	if victimPoint then
		local dx, dy = p.x - victimPoint.x, p.y - victimPoint.z
		local close = cfg.dangerClose or 600
		if dx * dx + dy * dy < close * close then
			G.stats.hitsTooClose = (G.stats.hitsTooClose or 0) + 1
			return -- too close to our own group for shells
		end
	end
	local list = G.hitOrigins[record.side]
	if not list then
		list = {}
		G.hitOrigins[record.side] = list
	end
	local now, merge = D.now(), cfg.merge or 300
	for _, o in ipairs(list) do
		if (o.x - p.x) * (o.x - p.x) + (o.y - p.y) * (o.y - p.y) <= merge * merge then
			o.x, o.y, o.at, o.unit, o.shots = p.x, p.y, now, shooter.name, 0
			return
		end
	end
	list[#list + 1] = { x = p.x, y = p.y, at = now, unit = shooter.name, shots = 0 }
	G.stats.hitOrigins = (G.stats.hitOrigins or 0) + 1
	while #list > (cfg.keep or 12) do
		local oldest = 1
		for i = 2, #list do
			if list[i].at < list[oldest].at then
				oldest = i
			end
		end
		table.remove(list, oldest)
	end
end

-- For a battery of `record` at `from`: the freshest remembered place within reach,
-- as { pos, origin, hit = true }, or nil. Places that are too old or used up go.
-- The shooter is aimed at where it is now if it has stayed within `follow` m.
function G.hitTarget(record, from)
	local cfg = hitCfg()
	local mcfg = cfg.memory
	local list = G.hitOrigins[record.side]
	if not (cfg.enabled and mcfg and mcfg.enabled and from and list and #list > 0) then
		return nil
	end
	local now, maxAge, shots = D.now(), mcfg.memorySeconds or 600, mcfg.shots or 1
	local reach = (RC.config.ground.artillerySpot or {}).maxRange or 25000
	local best = nil
	for i = #list, 1, -1 do
		local o = list[i]
		if now - o.at > maxAge or o.shots >= shots then
			table.remove(list, i)
		elseif (o.x - from.x) * (o.x - from.x) + (o.y - from.y) * (o.y - from.y) <= reach * reach
			and (not best or o.at > best.at) then
			best = o
		end
	end
	if not best then
		return nil
	end
	local pos = { x = best.x, y = best.y }
	if best.unit and Unit and Unit.getByName then
		local ok, unit = pcall(Unit.getByName, best.unit)
		local alive = ok and unit and (not unit.isExist or unit:isExist())
		local ok2, q = false, nil
		if alive then
			ok2, q = pcall(unit.getPoint, unit)
		end
		local follow = mcfg.follow or 600
		if ok2 and q and (q.x - best.x) * (q.x - best.x) + (q.z - best.y) * (q.z - best.y) <= follow * follow then
			pos = { x = q.x, y = q.z }
		end
	end
	return { pos = pos, origin = best, hit = true }
end

-- 2. Infantry and soft classes under fire from aircraft, ships or artillery: weapons
-- hold for a few seconds, then open fire again.
local function suppress(name, record, now)
	local cfg = hitCfg().suppress
	if not (cfg and cfg.enabled) or record.suppressed or now < (record.suppressFree or 0) then
		return
	end
	if not ((cfg.kinds and cfg.kinds[record.kind]) or (cfg.classes and record.class and cfg.classes[record.class])) then
		return
	end
	if not D.setGroupOption(name, 0, 4) then -- ROE: weapon hold
		return
	end
	local range = cfg.seconds or { 15, 45 }
	local hold = rand(range[1], range[2])
	record.suppressed = true
	record.suppressFree = now + hold + (cfg.cooldown or 120)
	G.stats.suppressed = (G.stats.suppressed or 0) + 1
	reactLater(hold, "suppression", function()
		record.suppressed = nil
		if G.groups[name] == record then
			D.setGroupOption(name, 0, 2) -- ROE: open fire again
		end
	end)
end

-- 3. A carrier with its squad aboard is hit: the squad gets out (a frame later).
local function dismountOnHit(name, record)
	local cfg = hitCfg().dismount
	local sq = record.squad
	if not (cfg and cfg.enabled and sq and sq.state == "mounted") or G.dismountQueued[name]
		or (record.kind ~= "front" and record.kind ~= "reinforce") then
		return
	end
	local cp, enemy = S.cps[record.cp], record.enemy and S.cps[record.enemy]
	if not cp or not enemy or enemy.owner == cp.owner or (cp.stances[enemy.id] or "DEFENSIVE") == "RETREAT" then
		return -- riders stay in while the side falls back
	end
	G.dismountQueued[name] = true
	local function run()
		G.dismountQueued[name] = nil
		if G.groups[name] ~= record or record.squad ~= sq or sq.state ~= "mounted" then
			return
		end
		local p = leadPosition(name)
		if not p or (record.kind == "reinforce" and record.dest and T.distance(p, record.dest) > (cfg.within or 4000)) then
			return
		end
		if dismount(name, record, p) then
			G.stats.hitDismounts = (G.stats.hitDismounts or 0) + 1
		end
	end
	if G.nextFrame then
		G.nextFrame("dismount", name, run)
	else
		run()
	end
end

-- 4. A convoy or battery hit from the air scatters: DCS's dispersal option is on for
-- `window` seconds, then off again (front groups hold the line and never scatter).
local function scatter(name, record, now)
	local cfg = hitCfg().scatter
	if not (cfg and cfg.enabled and cfg.kinds and cfg.kinds[record.kind]) or now < (record.scatterUntil or 0) then
		return
	end
	if not D.setGroupOption(name, 8, cfg.seconds or 120) then -- disperse under fire, for this long
		return
	end
	local window = cfg.window or 300
	record.scatterUntil = now + window
	G.stats.scattered = (G.stats.scattered or 0) + 1
	reactLater(window, "scatter", function()
		if G.groups[name] == record then
			D.setGroupOption(name, 8, false) -- back in formation
		end
	end)
end

-- S_EVENT_HIT (rc_events). `targetName`: the hit unit's name, read once there.
function G.onHit(event, targetName)
	local cfg = hitCfg()
	if not cfg.enabled or not targetName then
		return
	end
	local name = G.unitGroup[targetName]
	local record = name and G.groups[name]
	if not record then
		return
	end
	local now = D.now()
	if now - (record.hitAt or -1e9) < (cfg.minGap or 5) then
		return
	end
	record.hitAt = now
	local shooter = shooterOf(event.initiator)
	if shooter and shooter.side == record.side then
		return -- friendly fire
	end
	G.stats.hitReactions = (G.stats.hitReactions or 0) + 1
	if now - (G.hitLogAt or -1e9) >= (cfg.logMinutes or 30) * 60 then
		-- What the reactions did so far, in the log every logMinutes (totals).
		G.hitLogAt = now
		local st = G.stats
		D.log(string.format("ground: hit reactions %d (fire back %d, suppressed %d, dismounts %d, scattered %d, too close %d)",
			st.hitReactions, st.hitFire or 0, st.suppressed or 0, st.hitDismounts or 0, st.scattered or 0, st.hitsTooClose or 0))
	end
	local how = shooter and shooter.how
	if how == "ground" or how == "arty" then
		local victim = event.target
		local ok, p = false, nil
		if victim and victim.getPoint then
			ok, p = pcall(victim.getPoint, victim)
		end
		rememberHit(record, shooter, ok and p or nil)
	end
	if how == "air" or how == "ship" or how == "arty" then
		suppress(name, record, now)
	end
	dismountOnHit(name, record)
	if how == "air" then
		scatter(name, record, now)
	end
end

---------------------------------------------------------------------------
-- Units past the line (owner: "if units pass each other spawn interception units
-- if cost and supply permits, otherwise demand supplies"). An enemy line group that
-- stands more than intercept.passMargin behind the rearmost own line group of a
-- front has got past it; with no own line group at all, every enemy line group is
-- unopposed. The front's base then sends an interception group out of its reserve,
-- from the base or its nearest motorpool/FOB, paid from the side's budget and the
-- base's fuel and ammunition. It drives at the nearest intruder, follows it every
-- live tick, and joins the line when nobody is left past it. A base that cannot pay
-- (no reserve vehicles, budget, or supplies) asks for supplies instead: the convoy
-- dispatcher serves that base next (a convoy, or a supply flight where no road is
-- open), and the log says which.
---------------------------------------------------------------------------

G.nextIntercept = {} -- "cpId|enemyId" -> earliest time of the next interception (or demand)
G.supplyDemand = {} -- cp id -> { at = time, why = text }
G.stats.intercepts, G.stats.interceptsDenied, G.stats.demands = 0, 0, 0

local INTRUDER_KINDS = { front = true, reinforce = true, intercept = true, infantry = true }

-- The enemy groups of `enemy` at this front that are past `cp`'s line, deepest first:
-- { name, pos, along }, and whether `cp` has a line there at all.
function G.intruders(cp, enemy)
	local cfg = RC.config.ground.intercept
	local dx, dy = enemy.pos.x - cp.pos.x, enemy.pos.y - cp.pos.y
	local len = math.sqrt(dx * dx + dy * dy)
	if len <= 0 then
		return {}, false
	end
	local ux, uy = dx / len, dy / len
	local function along(p)
		return (p.x - cp.pos.x) * ux + (p.y - cp.pos.y) * uy
	end
	local rear = nil
	for name, record in pairs(G.groups) do
		if record.kind == "front" and record.cp == cp.id and record.enemy == enemy.id and liveCount(record) > 0 then
			local p = leadPosition(name)
			if p then
				rear = math.min(rear or math.huge, along(p))
			end
		end
	end
	local out = {}
	for name, record in pairs(G.groups) do
		if INTRUDER_KINDS[record.kind] and record.cp == enemy.id and record.enemy == cp.id and liveCount(record) > 0 then
			local p = leadPosition(name)
			if p then
				local a = along(p)
				-- (with no own line: everything that has left its own base area)
				if (rear and a < rear - cfg.passMargin) or (not rear and a < len - cfg.baseArea) then
					out[#out + 1] = { name = name, pos = p, along = a }
				end
			end
		end
	end
	table.sort(out, function(a, b)
		if a.along ~= b.along then
			return a.along < b.along
		end
		return a.name < b.name
	end)
	return out, rear ~= nil
end

-- A base asks for supplies (rc_ground's convoy dispatcher serves it first).
function G.demandSupplies(cp, why)
	if not G.supplyDemand[cp.id] then
		G.stats.demands = G.stats.demands + 1
	end
	G.supplyDemand[cp.id] = { at = D.now(), why = why }
	RC.commander.requestPlan()
end

function G.demandOf(cp)
	local demand = G.supplyDemand[cp.id]
	if demand and (cp.owner == "neutral" or D.now() - demand.at > RC.config.ground.intercept.demandSeconds) then
		G.supplyDemand[cp.id] = nil -- expired
		return nil
	end
	return demand and demand.why or nil
end

function G.demandServed(cp, how)
	local demand = G.supplyDemand[cp.id]
	if demand then
		G.supplyDemand[cp.id] = nil
		D.log(string.format("ground: supplies demanded by %s (%s) are on the way by %s", cp.name, demand.why, how))
	end
end

local INTERCEPT_FIRST = { "TANK", "IFV", "ATGM" }
local INTERCEPT_THEN = { "APC", "RECON" }

-- One front, the defending side `cp`: send an interception group, or demand supplies.
function G.interceptTick(cp, enemy)
	local cfg = RC.config.ground
	local icfg = cfg.intercept
	if not icfg.enabled then
		return
	end
	local key = frontKey(cp, enemy)
	if D.now() < (G.nextIntercept[key] or 0) then
		return
	end
	local intruders, hasLine = G.intruders(cp, enemy)
	if #intruders == 0 then
		return
	end
	local active = 0
	for _, record in pairs(G.groups) do
		if record.kind == "intercept" and record.cp == cp.id and record.enemy == enemy.id then
			active = active + 1
		end
	end
	if active >= icfg.maxPerFront then
		return
	end
	G.nextIntercept[key] = D.now() + icfg.cooldownSeconds
	local what = string.format("%d %s group%s %s", #intruders, enemy.owner, (#intruders == 1) and "" or "s",
		hasLine and "past its line" or "with no line in their way")
	local used = fielded(cp)
	local variant, free = pickVariant(cp, INTERCEPT_FIRST, used)
	if not variant then
		variant, free = pickVariant(cp, INTERCEPT_THEN, used)
	end
	local logistics = RC.logistics
	local lack = nil
	if not variant then
		lack = "no vehicles in reserve"
	elseif (S.budget[cp.owner] or 0) < icfg.budget then
		lack = string.format("budget %d of %d", math.floor(S.budget[cp.owner] or 0), icfg.budget)
	elseif logistics.enabled() then
		local stock = logistics.stockOf(cp)
		if stock.fuel < icfg.fuel or stock.ammo < icfg.ammo then
			lack = string.format("%.1f t fuel and %.1f t ammo at the base, %g and %g needed", stock.fuel, stock.ammo, icfg.fuel, icfg.ammo)
		end
	end
	if lack then
		G.stats.interceptsDenied = G.stats.interceptsDenied + 1
		G.demandSupplies(cp, "interception at the " .. enemy.name .. " front")
		D.log(string.format("ground: %s cannot send an interception group against %s at the %s front (%s); supplies demanded",
			cp.name, what, enemy.name, lack))
		return
	end
	local target = intruders[1]
	local size = math.min(free, cfg.maxUnitsPerGroup, G.random(icfg.groupSize[1], icfg.groupSize[2]))
	local leave = G.leaveFrom(cp, enemy, size) -- (from the base or its forward motorpool)
	if not leave then
		G.nextIntercept[key] = D.now() + 60 -- (a player is near its start)
		return
	end
	local start = leave.start
	local heading = math.atan2(target.pos.y - start.y, target.pos.x - start.x)
	local class = S.data.unitTypes.ground[variant].unitClass
	local name = spawnGroup(cp.owner, variant, size, start, heading,
		{ waypoint(start, 0, "Off Road"), waypoint(target.pos, cfg.advanceSpeed, "Off Road") },
		{ kind = "intercept", cp = cp.id, enemy = enemy.id, class = class, lateral = 0, target = target.name, slots = leave.slots })
	if not name then
		return
	end
	S.budget[cp.owner] = S.budget[cp.owner] - icfg.budget
	if logistics.enabled() then
		logistics.consume(cp, icfg.fuel, icfg.ammo)
	end
	G.stats.intercepts = G.stats.intercepts + 1
	S.touch()
	D.log(string.format("ground: %s sends an interception group (%d x %s) against %s at the %s front (cost %d, %g t fuel, %g t ammo)",
		cp.name, size, variant, what, enemy.name, icfg.budget, logistics.enabled() and icfg.fuel or 0,
		logistics.enabled() and icfg.ammo or 0))
	RC.commander.requestPlan()
end

-- One live tick of an interception group: after the nearest intruder, or into the line.
local function huntTick(name, record)
	local cfg = RC.config.ground
	local cp, enemy = S.cps[record.cp], record.enemy and S.cps[record.enemy]
	if not cp or not enemy or cp.owner ~= record.side or enemy.owner == record.side or record.hunting then
		return
	end
	local p = leadPosition(name)
	if not p then
		return
	end
	local intruders = G.intruders(cp, enemy)
	local best, bestD = nil, math.huge
	for _, intruder in ipairs(intruders) do
		local d = T.distance(p, intruder.pos)
		if d < bestD then
			best, bestD = intruder, d
		end
	end
	if not best then
		-- Nobody is past the line any more: it takes a place in it.
		record.kind, record.target = "front", nil
		record.lateral = rand(-1, 1) * cfg.groupSpacing
		local stance = cp.stances[enemy.id] or "DEFENSIVE"
		local target = standPoint(cp, enemy, record.class, record.lateral, ADVANCE[stance] and true or false)
		reroute(name, { waypoint(p, cfg.advanceSpeed), waypoint(target, cfg.advanceSpeed, "Rank") })
		D.log("ground: an interception group of " .. cp.name .. " has nobody left to hunt and joins the line")
		return
	end
	if not (record.dest and T.distance(record.dest, best.pos) < 300) and not G.keepsWay(name, best.pos) then
		reroute(name, { waypoint(p, cfg.advanceSpeed), waypoint(best.pos, cfg.advanceSpeed, "Off Road") })
	end
	record.target = best.name
end
G.huntTick = huntTick

---------------------------------------------------------------------------
-- Contested bases (owner: "when there are both blue and red units on a zone color
-- the zone purple and make the attacking side hunt down all the units until they
-- capture"). Set by the capture check: while ground units of both sides are inside a
-- base's capture radius (its garrison counts for the defender), the zone is drawn
-- purple (rc_draw) and every attacking line group within contest.huntRadius is routed
-- at the nearest defender in it, again on every check, until the base falls or one
-- side is gone from it. Routing is plain DCS (a Mission task to the defender's
-- position, ROE open fire, alarm red): DCS has no ground "search and engage" task
-- (EngageTargets/EngageTargetsInZone are aircraft en-route tasks), and AI ground
-- units fire at what they see on the way.
---------------------------------------------------------------------------

local HUNT_KINDS = { front = true, reinforce = true, intercept = true, infantry = true, assault = true }
G.stats.contests = 0

function G.endContest(cp, why)
	if not cp.contested then
		return
	end
	cp.contested = nil
	for _, record in pairs(G.groups) do
		if record.hunting == cp.id then
			record.hunting = nil
		end
	end
	D.log(string.format("ground: %s is no longer contested (%s)", cp.name, why))
	if RC.draw.baseChanged then
		D.try("draw contest", RC.draw.baseChanged, cp)
	end
end

-- `targets`: positions of the defenders inside the zone.
function G.contest(cp, attacker, targets)
	local cfg = RC.config.ground
	if not cfg.contest.enabled or #targets == 0 then
		return
	end
	if not cp.contested then
		cp.contested = { since = D.now(), attacker = attacker }
		G.stats.contests = G.stats.contests + 1
		D.log(string.format("ground: %s is contested: %s units are inside with %d %s defenders; %s hunts them down",
			cp.name, attacker, #targets, cp.owner, attacker))
		if RC.draw.baseChanged then
			D.try("draw contest", RC.draw.baseChanged, cp)
		end
	end
	local hunters = 0
	for name, record in pairs(G.groups) do
		if record.side == attacker and HUNT_KINDS[record.kind] and liveCount(record) > 0 and not G.pickingUp(record) then
			local p = leadPosition(name)
			if p and T.distance(p, cp.pos) <= cfg.contest.huntRadius then
				local best, bestD = nil, math.huge
				for _, q in ipairs(targets) do
					local d = T.distance(p, q)
					if d < bestD then
						best, bestD = q, d
					end
				end
				if not (record.hunting == cp.id and record.dest and (T.distance(record.dest, best) < 150 or G.keepsWay(name, best))) then
					local foot = record.kind == "infantry" or record.kind == "assault"
					local speed = foot and cfg.squads.footSpeed or cfg.advanceSpeed
					reroute(name, { waypoint(p, speed), waypoint(best, speed, "Off Road") })
				end
				record.hunting = cp.id
				hunters = hunters + 1
			end
		end
	end
	return hunters
end

---------------------------------------------------------------------------
-- Live pass in slices (owner, 2026-12-02: "Fix the stutter"; DCS froze every 2
-- minutes, the "ground live" timer up to 342 ms). The pass is a list of steps: each
-- live group, the logistics jobs, and per front intercept, reinforce, push, advance,
-- emplacements, air assault; a route that a push or a line move sends goes as one step
-- per group (perGroup). Steps run in the order the one-frame pass ran them, a slice
-- of ground.liveSlice.budgetMs every liveSlice.seconds, so a pass takes a few seconds
-- instead of one long frame. G.liveTick still runs a whole pass at once (tests).
---------------------------------------------------------------------------

local function sliceCfg()
	return RC.config.ground.liveSlice or {}
end

G.stepStats = {} -- kind -> { n, total, max } since the last ground timer line

local function newJob()
	return { steps = {}, at = 0, inserted = 0, slowLogged = 0 }
end

local function addStep(job, kind, label, fn)
	job.steps[#job.steps + 1] = { kind = kind, label = label, fn = fn }
end

-- One front's steps (`cp` against `enemy`); they share what the reinforce step
-- counted, as the one-frame pass did. A front whose base changed hands since is skipped.
local function addFront(job, cp, enemy)
	local owner = cp.owner
	local label = cp.name .. " vs " .. enemy.name
	local ctx = nil
	local function same()
		return cp.owner == owner and enemy.owner ~= owner
	end
	addStep(job, "exit road", label, function()
		if same() then
			G.exitRoute(cp, enemy) -- (searched once, in the first pass: not when a wave leaves)
		end
	end)
	addStep(job, "intercept", label, function()
		if same() then
			-- Enemy groups past this side's line, or no line at all: intercept them first.
			D.try("intercept " .. cp.name, G.interceptTick, cp, enemy)
		end
	end)
	addStep(job, "reinforce", label, function()
		if not same() then
			return
		end
		local groups, units, mine = sideAtFront(cp, enemy)
		local _, _, enemyUnits = sideAtFront(enemy, cp) -- only what stands on the line
		ctx = { groups = groups, units = units, mine = mine, enemyUnits = enemyUnits }
		G.secondTick(cp, enemy, mine)
		-- Losses are made good from the base, group by group.
		if G.spareVehicles(cp) > 0 then
			reinforceTogether(cp, enemy, groups)
		end
	end)
	addStep(job, "push", label, function()
		if not (ctx and same()) then
			return
		end
		local groups, units, mine, enemyUnits = ctx.groups, ctx.units, ctx.mine, ctx.enemyUnits
		local stance = cp.stances[enemy.id] or "DEFENSIVE"
		-- Break through when the enemy line is gone, or when it is outnumbered
		-- (momentum.breakthroughRatio) by a side that is winning the fight.
		local mcfg = RC.config.ground.momentum
		local overwhelmed = mine > 0 and mine >= mcfg.breakthroughRatio * enemyUnits
			and G.momentumLead(cp, enemy) >= mcfg.breakthroughLead
		local besieging = G.siegeDue(cp, enemy, stance, units, mine, enemyUnits)
		if units > 0 and ADVANCE[stance]
			and (besieging or ((enemyUnits == 0 or overwhelmed) and #G.secondWave(enemy, cp) == 0 and not G.waveComing(enemy, cp))) then -- (not while its second wave is to come)
			push(cp, enemy, groups, mine, enemyUnits) -- (its routes: the next steps)
		end
	end)
	addStep(job, "advance", label, function()
		if ctx and same() then
			D.try("advance " .. cp.name, advanceLine, cp, enemy, ctx.groups, ctx.units, ctx.enemyUnits, ctx.mine)
		end
	end)
	addStep(job, "emplacements", label, function()
		if ctx and same() then
			D.try("emplacements " .. cp.name, manageEmplacements, cp, enemy)
		end
	end)
	addStep(job, "air assault", label, function()
		if not (ctx and same()) then
			return
		end
		D.try("air assault " .. cp.name, G.requestTroops, cp, enemy)
		if ctx.units > 0 and ctx.enemyUnits > 0 then
			D.try("helicopter CAS " .. cp.name, RC.air.heliCas,
				{ side = cp.owner, pos = (lineOf(cp, enemy)), name = "the " .. cp.name .. " front" })
		end
	end)
end

-- Has a convoy at `p` arrived? Near the base, or at the end of its road: the roads of a
-- campaign end outside the bases (The Ramtha Line: 4 to 7 km from the centre), and its
-- convoys stood there until they were recalled as stuck (owner's logs, 2026-12-28 and 30:
-- 9 departures, no arrival).
function G.convoyThere(record, p, destination, radius)
	if T.distance(p, destination.pos) <= radius then
		return true
	end
	local last = record.road and record.road[#record.road]
	return last ~= nil and T.distance(p, last) <= (RC.config.ground.roadEndRadius or 500)
		and T.distance(last, destination.pos) <= (RC.config.ground.roadEndKm or 10) * 1000
end

-- A new live pass: its steps, not run yet.
function G.beginLive()
	local job = newJob()
	addStep(job, "securing", nil, function()
		D.try("road report", G.roadReport) -- (the road search counts, every routing.logMinutes)
		-- New FOBs and motorpools per tick, campaign-wide (owner, 2026-11-28: four set up in
		-- one tick, each several groups and its dressing, and DCS hitched; the dcs.log showed
		-- ModelTimeQuantizer ANTIFREEZE right after). The rest come in the next ticks.
		G.emplaceBudget = RC.config.ground.emplace.perTick or 1
		RC.logistics.securingTick()
	end)
	local arrivalRadius = RC.config.ground.convoyArrivalRadius
	local names = {}
	for name in pairs(G.groups) do
		names[#names + 1] = name
	end
	for _, name in ipairs(names) do addStep(job, "group", name, function()
		local record = G.groups[name]
		-- Mechanised squads: dismount, pick up, walk back, withdraw (no timer of their own).
		if record and liveCount(record) > 0
			and (record.squad or record.kind == "infantry" or record.kind == "withdraw") then
			D.try("squad " .. name, squadTick, name, record)
			record = G.groups[name]
		end
		if record and record.kind == "convoy" then
			local destination = S.cps[record.to]
			if liveCount(record) == 0 then
				finishConvoy(name, record, false)
			elseif destination.owner ~= record.side then
				despawn(name) -- the base fell while the convoy was on the road
			elseif D.now() - (record.sentAt or D.now()) > RC.config.ground.convoyTimeout then
				-- Stuck on the way (DCS road pathing): recalled, its load goes back.
				G.returnLoad(record)
				D.detail("ground: convoy to " .. destination.name .. " did not arrive in time and was recalled")
				despawn(name)
			else
				local p = leadPosition(name)
				if p and G.convoyThere(record, p, destination, arrivalRadius) then
					finishConvoy(name, record, true)
				elseif G.stuckCheck(name, record, p) == "stuck" then
					-- Stuck for good: recalled like a convoy out of time, its load goes back.
					G.siteStuck(record.site) -- (its site is no start for a while)
					G.returnLoad(record)
					D.detail("ground: convoy to " .. destination.name .. " is stuck and was recalled")
					despawn(name)
				end
			end
		elseif record and (record.kind == "attackconvoy" or record.kind == "artyconvoy") then
			D.try("convoy op " .. name, G.opTick, name, record)
		elseif record and record.kind == "repair" then
			D.try("repair convoy " .. name, repairTick, name, record)
		elseif record and liveCount(record) == 0 and record.kind ~= "emplacement" then
			despawn(name) -- wiped out: its slot is free for reinforcements
		elseif record and record.kind == "front" then
			D.try("move " .. name, G.moveTick, name, record)
		elseif record and record.kind == "reinforce" then
			D.try("move " .. name, G.moveTick, name, record, true)
			record = G.groups[name]
			local p = leadPosition(name)
			local cp, enemy = S.cps[record.cp], S.cps[record.enemy]
			if p and cp and enemy and T.distance(p, (lineOf(cp, enemy))) < 6000 then
				record.kind, record.retreating = "front", nil -- it has reached the line: to its place in it as it stands now
				rerouteFront(cp, enemy, { [name] = true })
			elseif G.stuckCheck(name, record, p) == "stuck" and not record.squad then
				-- Stuck for good: back to its base (its slot frees for another group).
				D.log("ground: " .. (cp and cp.name or "?") .. " reinforcement is stuck on the way and went back")
				despawn(name)
			end
		elseif record and record.kind == "intercept" then
			D.try("intercept " .. name, huntTick, name, record)
		elseif record and record.arriving and record.kind == "arty" then
			local p = leadPosition(name)
			if p and (T.distance(p, record.dest or p) < 1000 or G.stuckCheck(name, record, p) == "stuck") then
				record.arriving, record.retreating = nil, nil -- in place: it fires from the next pass on
			end
		elseif record and record.kind == "arty" and RC.config.ground.artillery then
			local cp = S.cps[record.cp]
			local stance = cp and cp.stances[record.enemy] or "DEFENSIVE"
			-- How often a battery fires is the side's personality (reconnaissance-fire most).
			local rate = cp and RC.personality.of(cp.owner).artilleryRate or 0.6
			if cp and RC.ops then
				rate = math.min(1, rate * RC.ops.artilleryFactor(cp.owner, record.enemy)) -- a ground push (rc_ops)
			end
			if stance ~= "RETREAT" and G.random() < rate then
				fireMission(name, record)
			end
		end
	end) end
	addStep(job, "counter-battery", nil, function() G.counterBatteryTick() end)
	addStep(job, "wreck clean-up", nil, function() RC.world.cleanupTick() end) -- (time-gated: cleanup.checkSeconds)
	if RC.missiles then
		addStep(job, "missiles", nil, function() RC.missiles.tick() end) -- (time-gated: missiles.checkSeconds)
	end
	addStep(job, "front supply use", nil, function() RC.logistics.frontTick(RC.config.ground.liveSeconds) end)
	addStep(job, "convoys", nil, function() G.dispatchConvoys() end)
	addStep(job, "convoy ops", nil, function() G.convoyOpsTick() end)
	addStep(job, "air bridge", nil, function() G.airBridge() end)
	addStep(job, "front air supply", nil, function() G.frontAirSupply() end)
	-- The fronts as they stand once the groups and convoys above are done.
	addStep(job, "fronts", nil, function()
		for _, cp in ipairs(S.cpList) do
			if cp.owner ~= "neutral" and cp.src.canDeployGroundUnits then
				for _, enemy in ipairs(T.frontEnemies(cp)) do
					addFront(job, cp, enemy)
				end
			end
		end
	end)
	return job
end

-- Runs steps of `job` until `budget` seconds (os.clock) are spent, at least one;
-- with no budget, to the end. Returns true when the pass is done.
function G.stepLive(job, budget)
	local cfg = sliceCfg()
	local clock = os and os.clock or nil
	local started = clock and clock() or nil
	local ran = 0
	while job.at < #job.steps do
		job.at = job.at + 1
		job.inserted = 0
		local step = job.steps[job.at]
		local t0 = clock and clock() or nil
		G.liveRunning = job
		local ok, err = pcall(step.fn)
		G.liveRunning = nil
		if not ok then
			D.err("ground live (" .. step.kind .. (step.label and (" " .. step.label) or "") .. "): " .. tostring(err))
		end
		if t0 then
			local took = clock() - t0
			local stat = G.stepStats[step.kind] or { n = 0, total = 0, max = 0 }
			G.stepStats[step.kind] = stat
			stat.n, stat.total = stat.n + 1, stat.total + took
			if took > stat.max then
				stat.max = took
			end
			-- A step that still takes long by itself: named in the log (a few per pass).
			if took * 1000 >= (cfg.slowStepMs or 60) and job.slowLogged < 3 then
				job.slowLogged = job.slowLogged + 1
				D.log(string.format("ground: slow step %s%s took %.0f ms", step.kind,
					step.label and (" (" .. step.label .. ")") or "", took * 1000))
			end
		end
		ran = ran + 1
		if budget then
			if started then
				if clock() - started >= budget then
					break
				end
			elseif ran >= (cfg.stepsWithoutClock or 6) then
				break
			end
		end
	end
	return job.at >= #job.steps
end

-- The ground step timings since the last call (the 30-minute timer line, rc_main):
-- "kind avg/max ms xruns", costliest first, then a new window.
function G.stepSummary(count)
	local list = {}
	for kind, stat in pairs(G.stepStats) do
		if stat.n > 0 then
			list[#list + 1] = { kind = kind, n = stat.n, total = stat.total, max = stat.max }
		end
	end
	G.stepStats = {}
	if #list == 0 then
		return "no ground steps timed"
	end
	table.sort(list, function(a, b) return a.total > b.total end)
	local parts = {}
	for i = 1, math.min(count or 8, #list) do
		local e = list[i]
		parts[i] = string.format("%s %.1f/%.0f ms x%d", e.kind, e.total / e.n * 1000, e.max * 1000, e.n)
	end
	return table.concat(parts, ", ")
end

-- The live timer: starts a pass and works through it in slices. A pass still under
-- way when the next one is due finishes first (the new one is skipped).
function G.liveStart()
	G.logWays()
	if G.liveJob then
		G.stats.liveOverlaps = (G.stats.liveOverlaps or 0) + 1
		return
	end
	local cfg = sliceCfg()
	local budget = (cfg.budgetMs or 8) / 1000
	local job = G.beginLive()
	G.liveJob = job
	if G.stepLive(job, budget) then
		G.liveJob = nil
		return
	end
	local seconds = cfg.seconds or 0.1
	D.every("ground slice", seconds, function()
		if G.liveJob ~= job then
			return false -- (finished by G.liveTick)
		end
		if G.stepLive(job, budget) then
			G.liveJob = nil
			return false
		end
		return true
	end, seconds)
end

-- A whole live pass at once (a pass under way is finished first).
function G.liveTick()
	local pending = G.liveJob
	if pending then
		G.liveJob = nil
		G.stepLive(pending)
	end
	G.stepLive(G.beginLive())
end

-- A ground unit of ours died (called by rc_events). Returns true if it was ours.
function G.unitLost(unitName)
	local groupName = G.unitGroup[unitName]
	local record = groupName and G.groups[groupName]
	if not record then
		return false
	end
	local variant = record.units[unitName]
	record.units[unitName] = nil
	G.unitGroup[unitName] = nil
	if record.kind == "front" or record.kind == "reinforce" then
		-- In trouble: it leaves the road and goes straight on (G.moveTick).
		record.troubleUntil = D.now() + ((RC.config.ground.routing or {}).troubleSeconds or 300)
	end
	G.stats.lost = G.stats.lost + 1
	if S.losses[record.side] then
		S.losses[record.side].ground = S.losses[record.side].ground + 1
	end
	-- Per front, not per base: a base with two fronts must not count each loss on both.
	local lossKey = record.cp .. "|" .. tostring(record.enemy)
	if record.kind == "infantry" then
		G.casualties[lossKey] = (G.casualties[lossKey] or 0) + 0.5 -- manpower, not vehicles
		if not record.airborne then
			loseSoldiers(S.cps[record.cp], 1) -- off the base's manpower pool
		end
	elseif record.kind == "emplacement" then
		if liveCount(record) == 0 and record.overrun then
			G.groups[groupName] = nil -- (overrun: its wrecks stay; nothing left to keep)
		elseif liveCount(record) == 0 then
			for _, e in ipairs(S.emplacements) do
				if e.id == record.emplacement then
					removeEmplacement(e, "was destroyed")
					break
				end
			end
		end
	elseif record.kind ~= "convoy" then
		local cp = S.cps[record.cp]
		if cp and variant and (cp.armor[variant] or 0) > 0 then
			cp.armor[variant] = (cp.armor[variant] > 1) and (cp.armor[variant] - 1) or nil
		end
		G.casualties[lossKey] = (G.casualties[lossKey] or 0) + 1
		if record.class == "SHORAD" then
			G.shoradLostAt[lossKey] = D.now() -- its slot waits before a new one comes up
		end
		local sq = record.squad
		if sq and liveCount(record) == 0 then
			-- The carrier group is wiped out: riders die with it; a squad on foot walks on.
			if sq.state == "mounted" and sq.size > 0 then
				loseSoldiers(cp, sq.size)
				G.casualties[lossKey] = G.casualties[lossKey] + 0.5 * sq.size
				G.stats.ridersLost = G.stats.ridersLost + sq.size
				if S.losses[record.side] then
					S.losses[record.side].ground = S.losses[record.side].ground + sq.size
				end
				D.log(string.format("ground: %d %s riders died with their carrier group", sq.size, cp and cp.name or "?"))
			else
				local squad = sq.group and G.groups[sq.group]
				if squad then
					squad.carrier = nil
				end
			end
			record.squad = nil
		end
	end
	if record.kind ~= "convoy" then
		RC.commander.noteLoss(record.side, record.cp, (record.kind == "infantry") and 0.5 or 1)
	end
	S.touch()
	RC.commander.requestPlan()
	return true
end

---------------------------------------------------------------------------
-- Battle impact (missionresultsprocessor.py:208)
---------------------------------------------------------------------------

local AGGRESSIVE = { AGGRESSIVE = true, ELIMINATION = true, BREAKTHROUGH = true }
local PASSIVE = { DEFENSIVE = true, AMBUSH = true }

-- Retribution's verdict for side A, judged by A's stance only (missionresultsprocessor.py
-- :208, where A is always blue). Positive = A wins.
local function oneSided(aCas, bCas, aAlive, bAlive, aStance)
	local inf = S.data.rules.battleInfluence
	local delta = 0
	if bCas > aCas then
		local ratio = (1 + bCas) / (1 + aCas)
		if aStance == "BREAKTHROUGH" or ratio > 3 then
			delta = inf.strong
		elseif ratio < 1.5 then
			delta = inf.minor
		else
			delta = inf.normal
		end
	elseif aCas > bCas then
		if AGGRESSIVE[aStance] and aAlive > 2 * bAlive then
			delta = inf.minor -- the "> 3x" branch after this one is unreachable in the source
		elseif aStance == "BREAKTHROUGH" then
			delta = -inf.strong
		else
			delta = -inf.normal
		end
	end
	if delta > 0 and PASSIVE[aStance] then
		delta = math.min(delta, inf.minor)
	end
	return delta
end

-- Strength change for side A (positive = A wins). Without fixes.battleImpactOwnStance only
-- A's stance counts, as in Retribution. With it (owner decision D6: each side is judged by
-- its own stance) the change is the mean of Retribution's verdict from each side's own
-- view, so red's BREAKTHROUGH, red's passive cap and red's "aggressive but losing" rule
-- count as blue's do, and swapping the sides flips the sign (Dec 1 review: before, only
-- RETREAT and the passive cap were mirrored).
function G.battleDelta(aCas, bCas, aAlive, bAlive, aStance, bStance)
	local inf = S.data.rules.battleInfluence
	local both = RC.config.fixes.battleImpactOwnStance
	if aAlive == 0 and (not both or bAlive > 0) then
		return -inf.strong
	elseif bAlive == 0 and aAlive > 0 then
		return inf.strong
	elseif aAlive == 0 then
		return 0 -- (both sides empty: nobody wins)
	end
	if both then
		local aRetreat, bRetreat = aStance == "RETREAT", bStance == "RETREAT"
		if aRetreat and not bRetreat then
			return -inf.strong
		elseif bRetreat and not aRetreat then
			return inf.strong
		elseif aRetreat then
			return 0 -- (both fall back)
		end
		return (oneSided(aCas, bCas, aAlive, bAlive, aStance) - oneSided(bCas, aCas, bAlive, aAlive, bStance)) / 2
	end
	if aStance == "RETREAT" then
		return -inf.strong
	end
	return oneSided(aCas, bCas, aAlive, bAlive, aStance)
end

local function clampStrength(v)
	local rules = S.data.rules
	return math.max(rules.baseMinStrength, math.min(rules.baseMaxStrength, v))
end

-- The front cycle (plan section 7): battle impact per front, then new formations.
-- `scale`: the share of economy.rateHours since the last cycle (rc_economy runs it every
-- economy.frontCycleMinutes); Retribution's per-turn steps are taken x this. nil = 1.
function G.frontCycle(scale)
	scale = scale or 1
	local done = {}
	for _, a in ipairs(S.cpList) do
		if a.owner == "blue" then
			for _, b in ipairs(T.frontEnemies(a)) do
				local key = a.id .. "|" .. b.id
				if not done[key] then
					done[key] = true
					local aCas, bCas = G.casualties[key] or 0, G.casualties[b.id .. "|" .. a.id] or 0
					local delta = G.battleDelta(aCas, bCas,
						T.armorTotal(a), T.armorTotal(b), a.stances[b.id] or "DEFENSIVE", b.stances[a.id] or "DEFENSIVE") * scale
					if delta ~= 0 then
						a.strength = clampStrength(a.strength + delta)
						b.strength = clampStrength(b.strength - delta)
						D.log(string.format("ground: front %s / %s: %s %+.2f (losses %d / %d)", a.name, b.name,
							a.name, delta, aCas, bCas))
					end
				end
			end
		end
	end
	G.casualties = {}
	-- Manpower regrows toward one squad per IFV/APC the base owns (regrowPerTurn per rateHours).
	local regrow = RC.config.ground.squads.regrowPerTurn or 0
	for _, cp in ipairs(S.cpList) do
		if cp.owner ~= "neutral" then
			local cap = G.manpowerCap(cp)
			local have = G.manpower(cp)
			if have < cap then
				-- (fractions are kept: a few soldiers a cycle add up)
				local grow = cap * regrow * scale + (cp.infantryFrac or 0)
				cp.infantry = math.min(cap, have + math.floor(grow))
				cp.infantryFrac = grow - math.floor(grow)
			end
		end
	end
	S.touch()
	G.topUp() -- (no despawn: live groups keep fighting where they are)
end

---------------------------------------------------------------------------
-- Capture (triggergenerator.py:183, controlpoint.py:1034)
---------------------------------------------------------------------------

-- The DCS owner of a base's airfield and of each of its helipads (every FOB pad is
-- its own heliport; owner, Noisy Cricket: a captured FOB's pads stayed red, so the
-- new owner could not base helicopters there). DCS auto-capture stays off.
-- Returns how many were set, and the names that did not take the new side.
function G.setBaseSide(cp, side)
	side = side or cp.owner
	local names = {}
	if cp.airbaseName then
		names[#names + 1] = cp.airbaseName
	end
	for _, pad in ipairs(cp.helipads or {}) do
		if pad.rcName and pad.rcName ~= cp.airbaseName then
			names[#names + 1] = pad.rcName
		end
	end
	for _, launcher in ipairs(cp.zellLaunchers or {}) do -- (the converter's ZELL launchers follow the FOB)
		if launcher.rcName then
			names[#names + 1] = launcher.rcName
		end
	end
	local set, refused = 0, {}
	for _, name in ipairs(names) do
		local airbase = D.airbaseByName(name)
		if airbase then
			D.setAirbaseAutoCapture(airbase, false)
			if D.setAirbaseSide(airbase, side) then
				set = set + 1
				local ok, now = pcall(airbase.getCoalition, airbase)
				if ok and now ~= nil and now ~= D.sideId(side) then
					refused[#refused + 1] = name
				end
			end
		end
	end
	return set, refused
end

-- The new fronts of a base that just changed hands (owner, Dust To Dust: after blue
-- took FOB Tang-e Dalan the next front sat 5 km from it, as the base's strength
-- starts at the minimum, so the line "jumped back" to the base blue had just taken).
-- Each new front starts at capture.newFrontShare of the road from the captured base
-- (halfway by default; never closer than the usual minimum to either base), by a
-- saved shift of the line, when the new owner is the stronger on it: more line
-- vehicles at the captured base (its garrison) than at the enemy base. Otherwise the
-- front stays where Retribution puts it, near the captured base (owner, Dust To Dust:
-- red took FOB Tang-e Dalan back with a 6-man air assault and no line vehicles, and
-- the halfway start threw blue's line, 23 line vehicles strong, 27 km back). The
-- base's strength is unchanged; the fight moves the line from there.
function G.placeNewFronts(cp)
	local share = RC.config.capture.newFrontShare
	if not share or share <= 0 then
		return 0
	end
	local minDistance = S.data.rules.frontlineMinCpDistance or 5000
	local placed = 0
	for _, enemy in ipairs(T.frontEnemies(cp)) do
		local points = routeBetween(cp, enemy)
		local length = routeLength(points)
		local mine, theirs = T.lineArmor(cp), T.lineArmor(enemy)
		if length > 2 * minDistance and mine <= theirs then
			D.log(string.format("ground: the new front %s - %s starts near %s (%d line vehicles there against %d at %s)",
				cp.name, enemy.name, cp.name, mine, theirs, enemy.name))
		elseif length > 2 * minDistance then
			local baseline = T.distance((G.frontPosition(cp, enemy)), cp.pos)
			local wanted = math.max(minDistance, math.min(length - minDistance, share * length))
			local wantedPoint = pointAlong(points, wanted)
			local extra = T.distance(wantedPoint, cp.pos) - baseline
			if extra > 0 then
				addShift(cp, enemy, extra)
				placed = placed + 1
				D.log(string.format("ground: the new front %s - %s starts %.1f km out from %s (halfway along the road)",
					cp.name, enemy.name, T.distance((lineOf(cp, enemy)), cp.pos) / 1000, cp.name))
			end
		end
	end
	return placed
end

local function nearestFriendly(cp, side, wantAirbase)
	local best, bestD = nil, math.huge
	for _, other in ipairs(S.cpList) do
		if other ~= cp and other.owner == side and not other.mapField and (not wantAirbase or other.type == "airbase") then
			local d = T.distance(cp.pos, other.pos)
			if d < bestD then
				best, bestD = other, d
			end
		end
	end
	return best
end

function G.capture(cp, newOwner)
	local oldOwner = cp.owner
	-- Orders are refunded; ground units retreat to a connected friendly base.
	for variant, n in pairs(cp.pendingOrders) do
		S.budget[oldOwner] = S.budget[oldOwner] + n * T.price(variant)
	end
	cp.pendingOrders = {}
	local retreat = nil
	for _, id in ipairs(cp.connected) do
		local other = S.cps[id]
		if other and other.owner == oldOwner then
			retreat = other
			break
		end
	end
	-- The soldiers go with the vehicles.
	local soldiers = G.manpower(cp)
	if retreat then
		G.manpower(retreat)
		retreat.infantry = retreat.infantry + soldiers
	end
	cp.infantry = nil -- the new owner's garrison brings its own
	local fallBack = retreat
	if retreat then
		for variant, n in pairs(cp.armor) do
			retreat.armor[variant] = (retreat.armor[variant] or 0) + n
		end
	else
		-- Cut off: what is in the field makes for the nearest base its side has left.
		fallBack = nearestFriendly(cp, oldOwner)
		if fallBack then
			for variant, n in pairs((fielded(cp))) do
				if S.data.unitTypes.ground[variant] and (cp.armor[variant] or 0) > 0 then
					fallBack.armor[variant] = (fallBack.armor[variant] or 0) + math.min(n, cp.armor[variant])
				end
			end
		end
	end
	cp.armor = {}
	-- Squadrons relocate to the nearest own airfield, or are lost.
	for _, sq in ipairs(S.squadronList) do
		if sq.cp == cp.id then
			local home = nearestFriendly(cp, oldOwner, true)
			if home then
				sq.cp = home.id
			else
				sq.owned, sq.pending = 0, 0
			end
			D.try("rebase " .. sq.name, RC.air.rebase, sq)
		end
	end
	-- Objectives: buildings change hands (in DCS too, the undamaged ones). The rest of the
	-- old owner's sites (SAMs, armour, guns) stay his and fight on behind the line (owner,
	-- 2026-12-29: "none of the units should despawn"); they were removed until then.
	local left, switched, damaged, failed = 0, 0, 0, 0
	for _, id in ipairs(cp.objectives) do
		local objective = S.objectives[id]
		if objective then
			if objective.src.capturable then
				objective.owner = newOwner
				local ok, s, k, f = D.try("buildings of " .. tostring(objective.name), RC.world.changeHands, objective)
				if ok then
					switched, damaged, failed = switched + (s or 0), damaged + (k or 0), failed + (f or 0)
				end
			else
				left = left + ((objective.owner == oldOwner) and (S.unitCounts(objective)) or 0)
			end
		end
	end
	for key in pairs(S.frontShift) do
		if string.find(key, cp.id, 1, true) then
			S.frontShift[key] = nil -- its fronts are gone; new ones start at their baseline
		end
	end
	cp.owner = newOwner
	cp.strength = S.data.rules.baseMinStrength
	cp.stances = {}
	local _, refused = G.setBaseSide(cp, newOwner)
	if #refused > 0 then
		D.warn("ground: " .. cp.name .. ": DCS kept the old side at " .. table.concat(refused, ", "))
	end
	D.log(string.format("ground: %s: %d buildings handed to %s, %d damaged ones left as they are%s; %d helipads",
		cp.name, switched, newOwner, damaged, failed > 0 and string.format(", %d did not spawn again", failed) or "",
		#(cp.helipads or {})))
	-- The groups at its fronts go on, or fall back.
	local okOn, came = D.try("carry on at " .. cp.name, G.carryOn, cp, oldOwner, fallBack)
	came = okOn and came or {}
	-- Garrison (controlpoint.py redeploy_units): part of the vehicles of the
	-- strongest connected base of the new owner moves in, so the next front has a line.
	local donor, donorCount = nil, 0
	for _, id in ipairs(cp.connected) do
		local other = S.cps[id]
		if other and other.owner == newOwner then
			local n = 0
			for _, count in pairs(other.armor) do
				n = n + count
			end
			if n > donorCount then
				donor, donorCount = other, n
			end
		end
	end
	local garrison = 0
	if donor then
		-- (those that took it and went on from here are part of that share; not what the
		-- donor has out at its other fronts)
		local out, here = fielded(donor), came[donor.id] or {}
		for variant, n in pairs(donor.armor) do
			local take = math.floor((n + (here[variant] or 0)) * RC.config.capture.garrisonShare) - (here[variant] or 0)
			take = math.min(take, n - (out[variant] or 0))
			if take > 0 then
				donor.armor[variant] = n - take
				cp.armor[variant] = (cp.armor[variant] or 0) + take
				garrison = garrison + take
			end
		end
	end
	cp.infantry = math.max(G.manpowerCap(cp), G.soldiersOut(cp))
	-- After the garrison has moved in: the new fronts start halfway only where the
	-- new owner is the stronger (G.placeNewFronts).
	D.try("new fronts of " .. cp.name, G.placeNewFronts, cp)
	if RC.logistics.enabled() then
		D.try("logistics capture", RC.logistics.onCapture, cp)
	else
		cp.securing = { since = D.now(), delivered = true }
	end
	D.try("air capture", RC.air.baseCaptured, cp)
	D.log(string.format("ground: %d vehicles from %s garrison %s", garrison, donor and donor.name or "nowhere", cp.name))
	G.stats.captures = G.stats.captures + 1
	S.touch()
	D.log(string.format("ground: %s captured by %s from %s (%d units of its sites stay %s and fight on)", cp.name, newOwner, oldOwner, left, oldOwner))
	D.messageAll(string.upper(newOwner) .. " has captured " .. cp.name, 30)
	RC.commander.requestPlan()
	D.try("commander capture", RC.commander.onBaseLost, cp, oldOwner, newOwner)
	D.try("ground redeploy", G.redeployAfterCapture, cp) -- only its fronts have changed
	RC.frontline.requestRedraw()
	RC.persist.save(true)
	-- Win check (game.py:422): a side without bases has lost (rc_main RC.endgame).
	local zones = 0 -- (a taken neutral airfield is no zone of the campaign: S.addMapFields)
	for _, other in ipairs(T.cpsOf(oldOwner)) do
		zones = zones + (other.mapField and 0 or 1)
	end
	if zones == 0 and (oldOwner == "blue" or oldOwner == "red") then
		D.try("endgame", RC.endgame.won, newOwner, oldOwner)
	end
end

-- Unit positions of a group for one capture check: x1, z1, x2, z2, ... (false when
-- the group is gone). Each group is read from DCS once per check; every base at a front
-- used to read every group again (bases x groups x units API calls every 30 s).
local function readPoints(groupName)
	local ok, group = pcall(Group.getByName, groupName)
	if not ok or not group or not group:isExist() then
		return false
	end
	local list = {}
	for _, unit in ipairs(group:getUnits() or {}) do
		local p = unit:getPoint()
		list[#list + 1] = p.x
		list[#list + 1] = p.z
	end
	return list
end

local function unitsInside(points, groupName, pos, radius)
	local list = points[groupName]
	if list == nil then
		list = readPoints(groupName)
		points[groupName] = list
	end
	if not list then
		return 0
	end
	local n, r2 = 0, radius * radius
	for i = 1, #list, 2 do
		local dx, dy = list[i] - pos.x, list[i + 1] - pos.y
		if dx * dx + dy * dy <= r2 then
			n = n + 1
		end
	end
	return n
end

-- The lead unit's position from the same read (as leadPosition).
local function leadOf(points, groupName)
	local list = points[groupName]
	if list and list[1] then
		return { x = list[1], y = list[2] }
	end
	return nil
end

-- Captured when no ground unit of the owner is inside the radius and at least one
-- attacking ground unit is.
function G.captureCheck()
	-- Troops and vehicles players put down (CTLD) are ground units of their side.
	local placed = RC.ctld and RC.ctld.liveGroups() or {}
	local anyPlaced = next(placed) ~= nil
	-- Air assault troops (G.spawnAssault): they take the base they were sent to,
	-- with or without a front, a neutral one too.
	local assaulted = {}
	for _, record in pairs(G.groups) do
		if record.kind == "assault" and liveCount(record) > 0 then
			assaulted[record.cp] = record.side
		end
	end
	local contested, checked = {}, {}
	local points = {} -- group name -> unit positions, read once for this check
	for _, cp in ipairs(S.cpList) do
		local assault = assaulted[cp.id]
		if assault == cp.owner then
			assault = nil -- (the troops' side holds it now)
		end
		if cp.owner == "neutral" and not assault and anyPlaced and cp.capturable and cp.captureRadius then
			-- A neutral base goes to the side whose players put units down in it (owner,
			-- 2026-12-29: "Make the neutral airfields on the map capturable with CTLD
			-- units"), once that side is alone there.
			local inside = { blue = 0, red = 0 }
			for name, side in pairs(placed) do
				inside[side] = (inside[side] or 0) + unitsInside(points, name, cp.pos, cp.captureRadius)
			end
			local side = (inside.blue > 0 and inside.red == 0) and "blue" or (inside.red > 0 and inside.blue == 0) and "red" or nil
			if side then
				G.capture(cp, side)
			end
		elseif cp.capturable and cp.captureRadius and (cp.owner ~= "neutral" or assault)
			and (anyPlaced or assault or T.hasActiveFront(cp)) then
			local attacker = (cp.owner == "neutral") and assault or T.enemy(cp.owner)
			local attackers, defenders = 0, 0
			local byPlayers = 0
			local targets = {} -- where the defenders inside are (for the hunt)
			checked[cp.id] = true
			for name, side in pairs(placed) do
				local inside = unitsInside(points, name, cp.pos, cp.captureRadius)
				if side == attacker then
					attackers = attackers + inside
					byPlayers = byPlayers + inside
				elseif side == cp.owner then
					defenders = defenders + inside
					if inside > 0 then
						targets[#targets + 1] = leadOf(points, name)
					end
				end
			end
			-- The campaign's own groups only fight over a base at a front; players
			-- may take any base they can clear and land at.
			if byPlayers > 0 or assault or T.hasActiveFront(cp) then
				for name, group in pairs(G.groups) do
					-- Supply trucks and motorpool camps neither take nor hold a base (a red
					-- convoy just leaving Damascus took it straight back after blue's capture).
					-- Nor do carriers and squads withdrawing, or groups that fall back from the
					-- base that just fell.
					local inside = (group.kind == "convoy" or group.kind == "emplacement"
						or group.kind == "withdraw" or group.withdraw or group.retreating == cp.id) and 0
						or unitsInside(points, name, cp.pos, cp.captureRadius)
					if group.side == attacker then
						attackers = attackers + inside
					elseif group.side == cp.owner then
						defenders = defenders + inside
						if inside > 0 then
							targets[#targets + 1] = leadOf(points, name)
						end
					end
				end
			end
			if attackers > 0 then
				-- The base's own garrison and air defences inside the radius also hold it.
				for _, id in ipairs(cp.objectives) do
					local objective = S.objectives[id]
					if objective and objective.owner == cp.owner then
						for _, group in ipairs(objective.groups) do
							for _, unit in ipairs(group.units) do
								if unit.alive and unit.kind == "vehicle"
									and T.distance(unit.src.pos, cp.pos) <= cp.captureRadius then
									defenders = defenders + 1
									targets[#targets + 1] = unit.src.pos
								end
							end
						end
					end
				end
			end
			if attackers > 0 and defenders == 0 then
				G.endContest(cp, "captured")
				D.try("capture " .. cp.name, G.capture, cp, attacker)
				return -- one capture per check; fronts have changed
			elseif attackers > 0 and defenders > 0 and cp.owner ~= "neutral" then
				-- Both sides inside: purple zone, the attacker hunts the defenders down.
				contested[cp.id] = true
				D.try("contest " .. cp.name, G.contest, cp, attacker, targets)
			end
		end
	end
	-- Zones no longer fought over return to their normal colours.
	for _, cp in ipairs(S.cpList) do
		if cp.contested and not contested[cp.id] then
			G.endContest(cp, checked[cp.id] and "one side is gone from it" or "no longer at a front")
		end
	end
end

function G.start()
	if not RC.config.ground.enabled then
		D.log("ground: switched off in the config")
		return
	end
	G.started = true
	G.startedAt = D.now()
	D.try("ground deploy", G.deploy)
	D.try("road check", G.checkRoads)
	D.try("resume convoys", G.resumeConvoys, S.savedConvoys)
	S.savedConvoys = nil
	D.try("convoys", G.dispatchConvoys)
	D.every("ground live", RC.config.ground.liveSeconds, G.liveStart) -- (sliced: G.liveStart)
	D.every("capture", RC.config.ground.captureCheckSeconds, G.captureCheck)
	if RC.frontfocus then
		D.try("front focus", RC.frontfocus.start)
	end
end
