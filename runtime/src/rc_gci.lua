-- rc_gci: ground-controlled intercepts and air combat tactics by doctrine.
--
-- Owner: "make the AI feel more intelligent ... according to their faction's
-- doctrine", using parts of the owner's Breakwater A2A script (its commit, collision-
-- course vector, hand-off and maneuver logic is reused here) on our own MOOSE flights.
--
-- MOOSE gives the take-over, not the tactics: FLIGHTGROUP:EngageTarget(GROUP) pauses
-- the flight's CAP and pushes a controlled AttackGroup task; when that task ends (the
-- target is dead, or we cancel it with OPSGROUP:TaskCancel) MOOSE disengages and
-- unpauses the CAP by itself. Commit ranges, the radar picture, GCI vectors and the
-- maneuvers are ours: a vector or maneuver is a DCS route pushed on top of MOOSE's
-- attack task (controller:pushTask) and popped again at the hand-off (popTask), so the
-- flight then flies MOOSE's own attack on its own sensors.
--
-- Per side, every gci.tickSeconds:
--   picture   enemy aircraft (our AI flights and players) that the side can see:
--             ground radar sites within their detection range and above the radar
--             horizon (low flyers hide), airborne AEW&C, and for autonomous doctrines
--             (tactics.control < 0.5) the CAP flights' own radar. A site the IADS has
--             gone dark gives no picture.
--   commit    a CAP flight on station commits on the nearest seen contact inside its
--             commit range (doctrine, with human error), at most gci.maxPerContact
--             flights per contact (massPerContact for massCommit doctrines).
--             underSams doctrines only where an own SAM covers the intercept point.
--   vector    GCI doctrines (control >= 0.5): a collision-course route every
--             revectorSeconds, until handoffNm or until the flight has the enemy on
--             its own sensors (Controller.getDetectedTargets). Autonomous doctrines
--             fly MOOSE's attack from the commit.
--   maneuver  maneuverChance of the commits fly one first, weapons hold for
--             gci.legSeconds: DRAG (turn cold as a decoy), BEAM (notch), LOW (dive),
--             and for a pair committed on one contact BRACKET (pincer) or SPLIT.
--   end       target gone, out of reach (commit range x breakFactor) or
--             maxEngageSeconds: the engage task is cancelled and the CAP resumes;
--             the flight may commit again after recommitSeconds.
--   SEAD      SEAD/DEAD flights of doctrines with seadFreeNm return fire only until
--             that close to their target (some go free earlier), then open fire.
--
-- Raw DCS API: Group.getByName, Unit getPoint/getVelocity/inAir, coalition.getPlayers,
-- land.getHeight, Controller pushTask/popTask/setOption/getDetectedTargets.
-- MOOSE: GROUP:FindByName, FLIGHTGROUP:EngageTarget/GetTaskCurrent/TaskCancel/Is,
-- OPSGROUP:SwitchROE (all in Moose_.lua). Not run in DCS before this build.

RC.gci = {}
local G = RC.gci
local D = RC.dcs
local S = RC.state
local T = RC.theater
local NM = 1852
local KTS = 0.514444
local FT = 0.3048

G.flights = {} -- group name -> state of a committed flight
G.rest = {} -- group name -> time it may commit again
G.commitM = {} -- group name -> its commit range (drawn once, with human error)
G.sead = {} -- group name -> { free, freeAtM }
G.stats = { commits = 0, vectors = 0, handoffs = 0, maneuvers = 0, disengages = 0, seadHeld = 0, seadFree = 0,
	notSeen = 0, outsideSams = 0, contacts = { blue = 0, red = 0 }, seen = { blue = 0, red = 0 } }
G.lastPicture = { blue = {}, red = {} } -- side -> seen contacts (for tests and the log)
G.random = math.random

local CAP_TASKS = { BARCAP = true, TARCAP = true, SWEEP = true }
local SEAD_TASKS = { SEAD = true, DEAD = true, SEAD_ESCORT = true, SEAD_SWEEP = true }
local A2A_TASKS = { BARCAP = true, TARCAP = true, SWEEP = true, ESCORT = true, INTERCEPTION = true }
local RADAR_TASKS = { EARLY_WARNING_RADAR = true, LORAD = true, MERAD = true, SHORAD = true, NAVY = true,
	AIRCRAFT_CARRIER = true, LHA = true }

local function cfg()
	return RC.config.gci
end

local function tacticsOf(side)
	return RC.personality and RC.personality.of(side).tactics or {}
end

local function method(object, name, ...)
	if type(object) ~= "table" or type(object[name]) ~= "function" then
		return nil
	end
	local ok, value = pcall(object[name], object, ...)
	if ok then
		return value
	end
	return nil
end

local function sideId(side)
	return side == "blue" and coalition.side.BLUE or coalition.side.RED
end

local function randRange(r)
	return r[1] + G.random() * (r[2] - r[1])
end

-- Human error of up to +/- max, small values far more likely (Breakwater's jitter).
local function jitter(max)
	return (G.random() - G.random()) * max
end

local function bearing(from, to)
	return math.deg(math.atan2(to.y - from.y, to.x - from.x)) % 360
end

local function offset(p, brg, distance)
	local a = math.rad(brg)
	return { x = p.x + math.cos(a) * distance, y = p.y + math.sin(a) * distance }
end

-- Radar horizon (4/3 earth): metres at which an antenna at h1 sees a target at h2.
local function horizon(h1, h2)
	return 4120 * (math.sqrt(math.max(0, h1)) + math.sqrt(math.max(0, h2)))
end

local function groundHeight(p)
	if land and land.getHeight then
		local ok, h = pcall(land.getHeight, { x = p.x, y = p.y })
		if ok and type(h) == "number" then
			return h
		end
	end
	return 0
end

-- Lead of a DCS group in the air: pos {x, y}, alt (m), vel {x, y}, n units.
local function airborneLead(group)
	local units = method(group, "getUnits")
	if type(units) ~= "table" then
		return nil
	end
	local lead, n = nil, 0
	for _, u in ipairs(units) do
		if method(u, "inAir") ~= false and (u.isExist == nil or method(u, "isExist") ~= false) then
			n = n + 1
			lead = lead or u
		end
	end
	if not lead then
		return nil
	end
	local p = method(lead, "getPoint")
	if not p then
		return nil
	end
	local v = method(lead, "getVelocity") or { x = 0, z = 0 }
	return { pos = { x = p.x, y = p.z }, alt = p.y or 0, vel = { x = v.x or 0, y = v.z or 0 }, n = n }
end

local function dcsGroup(name)
	if not (Group and Group.getByName) then
		return nil
	end
	local ok, group = pcall(Group.getByName, name)
	if ok and group and method(group, "isExist") ~= false then
		return group
	end
	return nil
end

---------------------------------------------------------------------------
-- The picture
---------------------------------------------------------------------------

-- Enemy aircraft of `side`: our AI flights of the enemy and the enemy's players.
function G.contacts(side)
	local enemy = T.enemy(side)
	local out, seenNames = {}, {}
	for _, entry in ipairs(RC.air.active or {}) do
		local package = entry.package
		if package and package.side == enemy and entry.launched then
			for _, name in ipairs(entry.groups or {}) do
				local lead = not seenNames[name] and airborneLead(dcsGroup(name))
				if lead then
					seenNames[name] = true
					lead.name, lead.fighter, lead.task = name, A2A_TASKS[package.task] == true, package.task
					out[#out + 1] = lead
				end
			end
		end
	end
	if coalition and coalition.getPlayers then
		local ok, units = pcall(coalition.getPlayers, sideId(enemy))
		for _, u in ipairs(ok and type(units) == "table" and units or {}) do
			local desc = method(u, "getDesc") or {}
			local group = method(u, "getGroup")
			local name = group and method(group, "getName")
			local p = method(u, "getPoint")
			if p and name and not seenNames[name] and method(u, "inAir") ~= false and desc.category ~= 1
				and desc.category ~= 2 then
				seenNames[name] = true
				local v = method(u, "getVelocity") or { x = 0, z = 0 }
				local attributes = type(desc.attributes) == "table" and desc.attributes or {}
				out[#out + 1] = { name = name, pos = { x = p.x, y = p.z }, alt = p.y or 0, vel = { x = v.x or 0, y = v.z or 0 },
					n = 1, player = true, fighter = attributes.Fighters == true or attributes["Multirole fighters"] == true }
			end
		end
	end
	table.sort(out, function(a, b) return a.name < b.name end)
	return out
end

-- Radar sources of `side`: { pos, height, range, kind }.
function G.sources(side, fighters)
	local c = cfg()
	local out = {}
	for _, objective in ipairs(S.objectiveList) do
		local range = S.detectionRange(objective)
		if objective.owner == side and range >= c.minRadarRange and RADAR_TASKS[objective.src.task or ""]
			and (S.unitCounts(objective)) > 0
			and not (RC.iads and RC.iads.objectiveDark and RC.iads.objectiveDark(objective)) then
			out[#out + 1] = { pos = objective.pos, height = c.radarHeight, range = range, kind = "radar" }
		end
	end
	for _, entry in ipairs(RC.air.active or {}) do
		if entry.package and entry.package.side == side and entry.package.task == "AEWC" and entry.launched then
			for _, name in ipairs(entry.groups or {}) do
				local lead = airborneLead(dcsGroup(name))
				if lead then
					out[#out + 1] = { pos = lead.pos, height = math.max(lead.alt, c.awacsHeight * 0.5),
						range = c.awacsRangeKm * 1000, kind = "awacs" }
				end
			end
		end
	end
	for _, f in ipairs(fighters or {}) do
		out[#out + 1] = { pos = f.pos, height = f.alt, range = c.fighterRadarNm * NM, kind = "fighter", name = f.name }
	end
	return out
end

local function seenBy(sources, contact, onlyKinds)
	local agl = contact.alt - groundHeight(contact.pos)
	for _, s in ipairs(sources) do
		if not onlyKinds or onlyKinds[s.kind] then
			local d = T.distance(s.pos, contact.pos)
			if d <= s.range and d <= horizon(s.height, agl) then
				return true
			end
		end
	end
	return false
end
G.horizon = horizon

---------------------------------------------------------------------------
-- Routes (Breakwater A2A: waypoints, options, intercept point)
---------------------------------------------------------------------------

local function airOption(name, fallback)
	local id = AI and AI.Option and AI.Option.Air and AI.Option.Air.id
	return id and id[name] or fallback
end

local function airValue(option, name, fallback)
	local val = AI and AI.Option and AI.Option.Air and AI.Option.Air.val and AI.Option.Air.val[option]
	return val and val[name] or fallback
end

local function wrappedOption(id, value)
	return { id = "WrappedAction", params = { action = { id = "Option", params = { name = id, value = value } } } }
end

local function waypoint(p, alt, speed, tasks)
	return { x = p.x, y = p.y, alt = alt.m, alt_type = alt.type, type = "Turning Point", action = "Turning Point",
		speed = speed, speed_locked = true, ETA = 0, ETA_locked = false,
		task = { id = "ComboTask", params = { tasks = tasks or {} } } }
end

local function optionTasks(roe)
	return {
		wrappedOption(airOption("ROE", 0), roe),
		wrappedOption(airOption("REACTION_ON_THREAT", 1), airValue("REACTION_ON_THREAT", "EVADE_FIRE", 2)),
	}
end

local function engageAir(rangeNm)
	return { id = "EngageTargets", params = { targetTypes = { "Air" }, priority = 0, maxDistEnabled = true,
		maxDist = rangeNm * NM } }
end

local function orbit(p, alt, speed)
	return { id = "Orbit", params = { pattern = "Circle", point = { x = p.x, y = p.y }, speed = speed,
		altitude = alt.type == "RADIO" and (alt.m + groundHeight(p)) or alt.m } }
end

-- Collision-course point on a moving target: the earliest t > 0 with
-- |target + vel*t - from| = speed*t (Breakwater A2A). None, or more than 10 min
-- away: pure pursuit on its present position.
function G.interceptPoint(from, speed, target)
	local dx, dy = target.pos.x - from.x, target.pos.y - from.y
	local vx, vy = target.vel.x, target.vel.y
	local a = vx * vx + vy * vy - speed * speed
	local b = 2 * (dx * vx + dy * vy)
	local c = dx * dx + dy * dy
	local t
	if math.abs(a) < 1e-6 then
		if b < 0 then
			t = -c / b
		end
	else
		local disc = b * b - 4 * a * c
		if disc >= 0 then
			local r = math.sqrt(disc)
			for _, root in ipairs({ (-b - r) / (2 * a), (-b + r) / (2 * a) }) do
				if root > 0 and (not t or root < t) then
					t = root
				end
			end
		end
	end
	if not t or t > 600 then
		return { x = target.pos.x, y = target.pos.y }
	end
	return { x = target.pos.x + vx * t, y = target.pos.y + vy * t }
end

-- Pushes `points` on top of the flight's task stack (MOOSE's attack stays below).
local function pushRoute(st, points)
	local group = dcsGroup(st.name)
	local controller = group and method(group, "getController")
	if not controller then
		return false
	end
	if st.pushed then
		pcall(controller.popTask, controller)
	end
	local ok = pcall(controller.pushTask, controller, { id = "Mission", params = { route = { points = points } } })
	st.pushed = ok
	return ok
end

local function popRoute(st)
	if not st.pushed then
		return
	end
	local group = dcsGroup(st.name)
	local controller = group and method(group, "getController")
	if controller then
		pcall(controller.popTask, controller)
		pcall(controller.setOption, controller, airOption("ROE", 0), airValue("ROE", "OPEN_FIRE", 2))
	end
	st.pushed = false
end

-- GCI vector: open fire, fly to the intercept point, then on and orbit (so the route
-- never ends while we still hold it).
local function vector(st, lead, target)
	local aim = G.interceptPoint(lead.pos, st.speed, target)
	local brg = bearing(lead.pos, aim) + jitter(cfg().humanError.trackDeg * st.humanError)
	local d = T.distance(lead.pos, aim)
	aim = offset(lead.pos, brg, d)
	local beyond = offset(lead.pos, brg, d + 30 * NM)
	local tasks = optionTasks(airValue("ROE", "OPEN_FIRE", 2))
	tasks[#tasks + 1] = engageAir(80)
	local points = { waypoint(lead.pos, st.alt, st.speed, tasks), waypoint(aim, st.alt, st.speed, {}),
		waypoint(beyond, st.alt, st.speed, { orbit(beyond, st.alt, st.speed) }) }
	if pushRoute(st, points) then
		G.stats.vectors = G.stats.vectors + 1
	end
	st.nextVector = D.now() + st.revector
	st.final = nil
end

-- A maneuver leg: fly `heading` weapons hold for `seconds`, then a final vector.
local function flyLeg(st, lead, heading, seconds, alt)
	local legEnd = offset(lead.pos, heading, st.speed * seconds * 2)
	local hold = airValue("ROE", "WEAPON_HOLD", 4)
	local legAlt = alt or st.alt
	pushRoute(st, { waypoint(lead.pos, legAlt, st.speed, optionTasks(hold)), waypoint(legEnd, legAlt, st.speed, {}),
		waypoint(offset(legEnd, heading, 20 * NM), legAlt, st.speed, { orbit(legEnd, legAlt, st.speed) }) })
	if alt then
		st.alt = alt
	end
	st.phase, st.nextVector, st.final = "leg", D.now() + seconds, true
end

---------------------------------------------------------------------------
-- Flights
---------------------------------------------------------------------------

local function opsGroupOf(entry, name)
	for _, mission in ipairs(entry.missions or {}) do
		for _, og in ipairs(method(mission, "GetOpsGroups") or {}) do
			if method(og, "GetName") == name then
				return og
			end
		end
	end
	return nil
end
G.opsGroupOf = opsGroupOf

-- Own CAP flights of `side` that are on station and free to commit.
function G.freeFighters(side)
	local out = {}
	local now = D.now()
	for _, entry in ipairs(RC.air.active or {}) do
		local package = entry.package
		if package and package.side == side and CAP_TASKS[package.task] and entry.launched and not entry.cancelled
			and not (RC.air.isExtra and RC.air.isExtra(entry)) then
			for _, name in ipairs(entry.groups or {}) do
				if not G.flights[name] and (G.rest[name] or 0) <= now then
					local og = opsGroupOf(entry, name)
					local cruising = og and (method(og, "Is", "Cruising") == true)
					local lead = cruising and airborneLead(dcsGroup(name))
					if lead and type(og.EngageTarget) == "function" then
						lead.name, lead.og, lead.entry = name, og, entry
						out[#out + 1] = lead
					end
				end
			end
		end
	end
	return out
end

-- Own SAM cover (underSams doctrines): is `p` inside a live own radar SAM's range?
local function underOwnSams(side, p)
	for _, objective in ipairs(S.objectiveList) do
		local range = S.threatRange(objective)
		if objective.owner == side and range >= 20000 and objective.src.task ~= "AAA" and (S.unitCounts(objective)) > 0
			and not (RC.iads and RC.iads.objectiveDark and RC.iads.objectiveDark(objective))
			and T.distance(p, objective.pos) <= range then
			return true
		end
	end
	return false
end

local function commitRange(side, name)
	if not G.commitM[name] then
		local tactics = tacticsOf(side)
		local share = cfg().humanError.commitShare * (tactics.humanError or 1)
		G.commitM[name] = randRange(tactics.commitNm or { 40, 60 }) * NM * (1 + jitter(share))
	end
	return G.commitM[name]
end

-- Engaged own flights per contact (a contact is a group name).
local function assigned(contactName)
	local n, list = 0, {}
	for _, st in pairs(G.flights) do
		if st.target == contactName then
			n = n + 1
			list[#list + 1] = st
		end
	end
	return n, list
end

local function pickManeuver(tactics, paired)
	local weights = tactics.maneuvers or {}
	local options, total = {}, 0
	for _, key in ipairs({ "DRAG", "BRACKET", "BEAM", "LOW", "SPLIT" }) do
		local w = weights[key] or 0
		if w > 0 and ((key ~= "BRACKET" and key ~= "SPLIT") or paired) then
			options[#options + 1] = { key = key, w = w }
			total = total + w
		end
	end
	if total <= 0 then
		return nil
	end
	local r = G.random() * total
	for _, o in ipairs(options) do
		r = r - o.w
		if r <= 0 then
			return o.key
		end
	end
	return options[#options].key
end

local function logLine(text)
	D.log("gci: " .. text)
end

-- The maneuver a committed flight flies first (nil: straight in).
local function startManeuver(st, lead, target, partner)
	local c = cfg()
	local key = pickManeuver(tacticsOf(st.side), partner ~= nil)
	if not key then
		return nil
	end
	local seconds = randRange(c.legSeconds)
	local toTarget = bearing(lead.pos, target.pos)
	if key == "DRAG" then
		flyLeg(st, lead, (toTarget + 180) % 360, seconds)
	elseif key == "BEAM" then
		flyLeg(st, lead, (toTarget + (G.random() < 0.5 and -90 or 90)) % 360, seconds)
	elseif key == "LOW" then
		local ft = math.floor(randRange(c.lowFt) / 500 + 0.5) * 500
		flyLeg(st, lead, bearing(lead.pos, G.interceptPoint(lead.pos, st.speed, target)), seconds,
			{ m = ft * FT, type = "RADIO" })
	else -- BRACKET / SPLIT: this flight and its partner turn out to opposite sides
		local angle = (key == "BRACKET") and c.bracketAngle or c.splitAngle
		local side = (partner.turnSide or 1) * -1
		flyLeg(st, lead, (toTarget + side * angle) % 360, seconds)
		st.turnSide = side
		if partner.phase ~= "leg" then
			local plead = airborneLead(dcsGroup(partner.name))
			if plead then
				partner.turnSide = -side
				flyLeg(partner, plead, (bearing(plead.pos, target.pos) - side * angle) % 360, seconds)
				partner.maneuver = key
			end
		end
	end
	st.maneuver = key
	G.stats.maneuvers = G.stats.maneuvers + 1
	return key
end

local function commit(side, fighter, contact)
	local tactics = tacticsOf(side)
	local c = cfg()
	local target = GROUP and GROUP.FindByName and GROUP:FindByName(contact.name)
	if not target then
		return false
	end
	local ok = pcall(fighter.og.EngageTarget, fighter.og, target)
	if not ok then
		return false
	end
	local now = D.now()
	local st = { name = fighter.name, side = side, og = fighter.og, entry = fighter.entry, target = contact.name,
		committedAt = now, speed = c.vectorSpeedKts * KTS, alt = { m = math.max(fighter.alt, 3000), type = "BARO" },
		revector = tactics.revectorSeconds or 30, humanError = tactics.humanError or 1,
		gci = (tactics.control or 0.5) >= 0.5, handoffM = (tactics.handoffNm or 30) * NM,
		breakM = commitRange(side, fighter.name) * c.breakFactor, phase = "engaged" }
	G.flights[fighter.name] = st
	G.stats.commits = G.stats.commits + 1
	local d = T.distance(fighter.pos, contact.pos)
	-- A partner: another own flight that committed on this contact a moment ago.
	local partner = nil
	local _, list = assigned(contact.name)
	for _, other in ipairs(list) do
		if other ~= st and now - other.committedAt <= c.pairSeconds then
			partner = other
		end
	end
	local maneuver = nil
	if G.random() < (tactics.maneuverChance or 0) then
		maneuver = startManeuver(st, fighter, contact, partner)
	end
	if not maneuver and st.gci then
		st.phase = "vector"
		vector(st, fighter, contact)
	end
	logLine(string.format("%s %s flight %s committed on %s%s at %d NM%s", side, fighter.entry.package.task,
		fighter.name, contact.player and "player " or "", contact.name, math.floor(d / NM + 0.5),
		maneuver and (", " .. maneuver) or (st.gci and ", GCI vector" or ", own intercept")))
	return true
end

-- The flight has an enemy aircraft on its own sensors (or by datalink).
local function hasContact(st)
	local group = dcsGroup(st.name)
	local controller = group and method(group, "getController")
	local targets = controller and method(controller, "getDetectedTargets")
	if type(targets) ~= "table" then
		return false
	end
	local enemy = sideId(T.enemy(st.side))
	for _, t in pairs(targets) do
		local obj = t.object
		if obj and method(obj, "getCoalition") == enemy and method(obj, "inAir") == true then
			return true
		end
	end
	return false
end

local function disengage(st, why)
	popRoute(st)
	local task = method(st.og, "GetTaskCurrent")
	if task and task.description == "Engage_Target" then
		pcall(st.og.TaskCancel, st.og, task)
	end
	G.flights[st.name] = nil
	G.rest[st.name] = D.now() + cfg().recommitSeconds
	G.stats.disengages = G.stats.disengages + 1
	logLine(string.format("%s flight %s back to its CAP: %s", st.side, st.name, why))
end

local function contactByName(contacts, name)
	for _, c in ipairs(contacts) do
		if c.name == name then
			return c
		end
	end
	return nil
end

-- One pass over a side's committed flights.
local function updateFlights(side, contacts)
	local now = D.now()
	local c = cfg()
	local names = {}
	for name, st in pairs(G.flights) do
		if st.side == side then
			names[#names + 1] = name
		end
	end
	table.sort(names)
	for _, name in ipairs(names) do
		local st = G.flights[name]
		local lead = airborneLead(dcsGroup(name))
		local target = contactByName(contacts, st.target)
		local engaging = method(st.og, "Is", "Engaging")
		if not lead then
			G.flights[name] = nil -- shot down or landed
		elseif engaging == false then
			G.flights[name] = nil -- MOOSE took it back (target dead, fuel, out of missiles)
			st.pushed = false
		elseif not target then
			disengage(st, "the target is gone")
		elseif T.distance(lead.pos, target.pos) > st.breakM then
			disengage(st, "the target is out of reach")
		elseif now - st.committedAt > c.maxEngageSeconds then
			disengage(st, "engaged too long")
		elseif st.phase == "leg" and now >= st.nextVector then
			st.phase = "vector"
			vector(st, lead, target)
			st.final = true -- one vector after a maneuver, wherever the target is
		elseif st.phase == "vector" and now >= st.nextVector then
			local d = T.distance(lead.pos, target.pos)
			if not st.final and (d <= st.handoffM or hasContact(st)) then
				popRoute(st)
				st.phase, st.handedAt = "engaged", now
				G.stats.handoffs = G.stats.handoffs + 1
				logLine(string.format("%s flight %s handed off at %d NM, fights on its own sensors", side, name,
					math.floor(d / NM + 0.5)))
			elseif st.final then
				st.final = nil
				st.nextVector = now + st.revector
			else
				vector(st, lead, target)
			end
		end
	end
end

-- SEAD/DEAD flights: return fire only until seadFreeNm from their target.
local function updateSead(side)
	local tactics = tacticsOf(side)
	if not tactics.seadFreeNm then
		return
	end
	local roe = RC.config.air.roe
	for _, entry in ipairs(RC.air.active or {}) do
		local package = entry.package
		if package and package.side == side and SEAD_TASKS[package.task] and entry.launched and package.target then
			for _, name in ipairs(entry.groups or {}) do
				local lead = airborneLead(dcsGroup(name))
				local og = lead and opsGroupOf(entry, name)
				if og then
					local st = G.sead[name]
					if not st then
						st = { free = false, freeAtM = tactics.seadFreeNm * NM }
						local d = T.distance(lead.pos, package.target.pos)
						if G.random() < (tactics.seadEarlyChance or 0) and d > st.freeAtM + 10 * NM then
							st.freeAtM = st.freeAtM + 10 * NM + G.random() * (d - st.freeAtM - 10 * NM)
							st.early = true
						end
						G.sead[name] = st
						if d > st.freeAtM then
							pcall(og.SwitchROE, og, airValue("ROE", "RETURN_FIRE", 3))
							G.stats.seadHeld = G.stats.seadHeld + 1
						else
							st.free = true
						end
					end
					if not st.free and T.distance(lead.pos, package.target.pos) <= st.freeAtM then
						st.free = true
						pcall(og.SwitchROE, og, roe)
						G.stats.seadFree = G.stats.seadFree + 1
						logLine(string.format("%s %s flight %s weapons free %d NM from %s%s", side, package.task, name,
							math.floor(T.distance(lead.pos, package.target.pos) / NM + 0.5), tostring(package.target.name),
							st.early and " (early)" or ""))
					end
				end
			end
		end
	end
end


---------------------------------------------------------------------------
-- Lone-player guard (gci.loneGuard, on by default; owner, 2026-12-17: "if a
-- single player gets swarmed on their own side by fighters too much it won't be fun",
-- and "if all the enemy fighters hold fire then they seem dumb ... it needs to be
-- solved from the point where they spawn")
---------------------------------------------------------------------------
-- A player of the other side who flies alone (no other player of their side within
-- aloneNm) over their own side's ground (the nearest land base is theirs) is not
-- swarmed, and no fighter is ever told to hold fire for it:
--   * at launch (rc_air A.assign, A.hunt): a package whose target lies within launchNm
--     of such a player brings fighters only while the fighters already near that player
--     or headed there stay within `soft` aircraft: a fighter package is cut to a pair or
--     waits, a strike's fighter escort is cut or left at home;
--   * GCI does not commit another flight on that player once the fighters near them
--     and committed on them would pass `soft` (the first flight always may, up to
--     `hard`).
-- Fighters already on their own mission fight as normal when the player flies into them.

G.guardNear = { blue = {}, red = {} } -- side -> enemy player group name -> own fighter aircraft near or on them
G.guardCounted = { blue = {}, red = {} } -- side -> own flight name -> true when already in a guardNear count
G.guardNearOnly = { blue = {}, red = {} } -- side -> player -> fighters near or committed only (not just headed there)
G.guardHeaded = { blue = {}, red = {} } -- side -> own flight name -> true when counted only as headed there
G.stats.guardRefused, G.stats.launchCut, G.stats.launchHeld = 0, 0, 0

local function guardCfg()
	local c = cfg().loneGuard
	return c and c.enabled and c or nil
end
G.guardCfg = guardCfg

-- Owner of the nearest land base to `p` (the ground the point is over).
function G.groundOwner(p)
	local best, bestD = nil, math.huge
	for _, cp in ipairs(S.cpList) do
		if cp.pos and cp.type ~= "offmap" and cp.type ~= "carrier" and cp.type ~= "lha"
			and (cp.owner == "blue" or cp.owner == "red") then
			local d = T.distance(cp.pos, p)
			if d < bestD then
				best, bestD = cp.owner, d
			end
		end
	end
	return best
end

-- Enemy players of `side` that the guard looks after: alone, and over own ground.
function G.guardedPlayers(side, contacts)
	local c = guardCfg()
	if not c then
		return {}
	end
	local enemy = T.enemy(side)
	local players = {}
	for _, contact in ipairs(contacts) do
		if contact.player then
			players[#players + 1] = contact
		end
	end
	local out = {}
	for _, p in ipairs(players) do
		local alone = true
		for _, other in ipairs(players) do
			if other ~= p and T.distance(other.pos, p.pos) <= (c.aloneNm or 20) * NM then
				alone = false
			end
		end
		if alone and (c.ownTerritoryOnly == false or G.groundOwner(p.pos) == enemy) then
			out[#out + 1] = p
		end
	end
	return out
end

-- Air-to-air aircraft of a package: the main flights of a fighter task, and fighter
-- escorts of any other package.
local function fightersOf(package)
	local n = 0
	for _, f in ipairs(package.flights or {}) do
		if (not f.onThreat or f.released)
			and ((A2A_TASKS[package.task] and not f.escort) or f.escort == "AirToAir") then
			n = n + (f.n or 0)
		end
	end
	return n
end
G.fightersOf = fightersOf

-- Own airborne air-to-air flights of `side`, escorts of other packages included:
-- { name, pos, n, entry }.
local function ownFighters(side)
	local out, seen = {}, {}
	for _, entry in ipairs(RC.air.active or {}) do
		local package = entry.package
		if package and package.side == side and entry.launched then
			for _, mission in ipairs(entry.missions or {}) do
				if A2A_TASKS[mission.rcTask or package.task] then
					for _, og in ipairs(method(mission, "GetOpsGroups") or {}) do
						local name = method(og, "GetName")
						local lead = name and not seen[name] and airborneLead(dcsGroup(name))
						if lead then
							seen[name] = true
							lead.name, lead.entry = name, entry
							out[#out + 1] = lead
						end
					end
				end
			end
		end
	end
	return out
end

-- Own fighter aircraft near the lone player `p` or committed on them.
local function nearCount(side, p, fighters)
	local c = guardCfg()
	local n, counted, entries = 0, {}, {}
	for _, f in ipairs(fighters) do
		if T.distance(f.pos, p.pos) <= (c.radiusNm or 20) * NM then
			n = n + (f.n or 1)
			counted[f.name], entries[f.entry] = true, true
		end
	end
	for _, f in ipairs(fighters) do
		local st = G.flights[f.name]
		if not counted[f.name] and st and st.side == side and st.target == p.name then
			n = n + (f.n or 1)
			counted[f.name], entries[f.entry] = true, true
		end
	end
	return n, entries, counted
end

-- Everything of `side` on the lone player `p`: fighters near them or committed on them,
-- plus the fighters of the packages aimed within launchNm of them (queued ones at their
-- planned size, flying ones by the aircraft still airborne; just launched, not yet up:
-- planned size). `exclude` is a queued entry being checked itself. Returns n, the
-- fighters near or committed alone, and the names of the airborne flights counted: near
-- or committed ones, and those only headed there.
local loadOn

-- Does a flying patrol of `entry` cover `pos`: its CAP station (rc_air sets
-- mission.rcCapStation) within capRadius, so MOOSE sends it at anything there?
local function covers(entry, pos)
	local r = RC.config.air.capRadius or 46000
	for _, mission in ipairs(entry.missions or {}) do
		if mission.rcCapStation and T.distance(mission.rcCapStation, pos) <= r then
			return true
		end
	end
	return false
end

-- Would a new CAP station of `side` at `station`, bringing `n` fighters, put a lone enemy
-- player inside a second patrol's reach (more than `soft` fighters on them)? `package`
-- is the package being launched (not counted against itself).
function G.stationCrowds(side, station, n, package)
	local c = guardCfg()
	if not c or not station then
		return false
	end
	local guarded = G.guardedPlayers(side, G.contacts(side))
	local r = RC.config.air.capRadius or 46000
	local fighters
	for _, p in ipairs(guarded) do
		if T.distance(station, p.pos) <= r then
			fighters = fighters or ownFighters(side)
			if loadOn(side, p, fighters, package) + n > (c.soft or 2) then
				return true
			end
		end
	end
	return false
end

function loadOn(side, p, fighters, exclude)
	local c = guardCfg()
	local n, entries, counted = nearCount(side, p, fighters)
	local nearOnly, headed = n, {}
	local launchM = (c.launchNm or 30) * NM
	local now = D.now()
	for _, entry in ipairs(RC.air.active or {}) do
		local package = entry.package
		local t = package and package.target and package.target.pos
		if entry ~= exclude and package ~= exclude and package and package.side == side and not entry.cancelled
			and not entries[entry] and t and (T.distance(t, p.pos) <= launchM or covers(entry, p.pos)) then
			entries[entry] = true
			if entry.launched then
				local up = 0
				for _, f in ipairs(fighters) do
					if f.entry == entry then
						up = up + (f.n or 1)
						headed[f.name] = true
					end
				end
				if up == 0 and now - (entry.launchedAt or now) < 900 then
					up = fightersOf(package)
				end
				n = n + up
			else
				n = n + fightersOf(package)
			end
		end
	end
	return n, nearOnly, counted, headed
end

-- Counts what is on each lone enemy player (for the GCI commit check).
function G.guardTick(side, contacts)
	G.guardNear[side], G.guardNearOnly[side], G.guardCounted[side], G.guardHeaded[side] = {}, {}, {}, {}
	if not guardCfg() then
		return
	end
	local guarded = G.guardedPlayers(side, contacts)
	if #guarded == 0 then
		return
	end
	local fighters = ownFighters(side)
	for _, p in ipairs(guarded) do
		local n, nearOnly, counted, headed = loadOn(side, p, fighters)
		G.guardNear[side][p.name], G.guardNearOnly[side][p.name] = n, nearOnly
		for name in pairs(counted) do
			G.guardCounted[side][name] = true
		end
		for name in pairs(headed) do
			G.guardHeaded[side][name] = true
		end
	end
end

-- May `fighter` commit on `contact`? Not when it would take a lone player past `soft`
-- (the first flight on them always may).
function G.guardAllows(side, contact, fighter)
	local c = guardCfg()
	if not c or not contact.player then
		return true
	end
	local near = (G.guardNear[side] or {})[contact.name]
	if near == nil or (G.guardCounted[side] or {})[fighter.name] then
		return true -- not a guarded player, or a flight already near or on them
	end
	-- A flight only headed their way (counted in `near` already) is judged against the
	-- fighters near or committed alone: it may take the first place, not a second.
	local headed = (G.guardHeaded[side] or {})[fighter.name]
	local nearOnly = (G.guardNearOnly[side] or {})[contact.name] or 0
	local base = headed and nearOnly or near
	local n = fighter.n or 1
	if (base > 0 and base + n > (c.soft or 2)) or (base == 0 and n > (c.hard or 4)) then
		G.stats.guardRefused = G.stats.guardRefused + 1
		return false
	end
	G.guardNearOnly[side][contact.name] = nearOnly + n
	if not headed then
		G.guardNear[side][contact.name] = near + n
	end
	G.guardCounted[side][fighter.name] = true
	return true
end

-- Launch check (rc_air): how many fighter aircraft a package of `side` aimed at `pos`
-- may bring, or nil when no lone enemy player is near `pos` (no limit). `exclude` is
-- the queued entry being checked at its own launch (not counted against itself).
function G.launchRoom(side, pos, exclude)
	local c = guardCfg()
	if not c or not pos then
		return nil
	end
	local guarded = G.guardedPlayers(side, G.contacts(side))
	if #guarded == 0 then
		return nil
	end
	local launchM = (c.launchNm or 30) * NM
	local fighters
	local room
	for _, p in ipairs(guarded) do
		if T.distance(pos, p.pos) <= launchM then
			fighters = fighters or ownFighters(side)
			local n = loadOn(side, p, fighters, exclude)
			local r = math.max(0, (c.soft or 2) - n)
			room = room and math.min(room, r) or r
		end
	end
	return room
end

-- One GCI pass for `side`.
function G.sideTick(side)
	local contacts = G.contacts(side)
	local fighters = G.freeFighters(side)
	local tactics = tacticsOf(side)
	local sources = G.sources(side, (tactics.control or 0.5) < 0.5 and fighters or nil)
	local seen = {}
	for _, contact in ipairs(contacts) do
		if seenBy(sources, contact) then
			seen[#seen + 1] = contact
		end
	end
	G.lastPicture[side] = seen
	G.stats.contacts[side], G.stats.seen[side] = #contacts, #seen
	updateFlights(side, contacts)
	G.guardTick(side, contacts)
	local c = cfg()
	local now = D.now()
	for _, fighter in ipairs(fighters) do
		if not G.flights[fighter.name] then
			local reach = commitRange(side, fighter.name)
			local best, bestD = nil, math.huge
			for _, contact in ipairs(seen) do
				local d = T.distance(fighter.pos, contact.pos)
				if d <= reach and d < bestD then
					local n = assigned(contact.name)
					local limit = tactics.massCommit and c.massPerContact or c.maxPerContact
					if (contact.n or 1) >= 3 then
						limit = math.max(limit, 2)
					end
					if n < limit then
						local ok = G.guardAllows(side, contact, fighter)
						if ok and tactics.underSams then
							local aim = G.interceptPoint(fighter.pos, c.vectorSpeedKts * KTS, contact)
							local station = fighter.entry.package.target and fighter.entry.package.target.pos
							ok = underOwnSams(side, aim) or (station and T.distance(aim, station) <= c.homeNm * NM)
							if not ok then
								G.stats.outsideSams = G.stats.outsideSams + 1
							end
						end
						if ok then
							best, bestD = contact, d
						end
					end
				end
			end
			if best then
				commit(side, fighter, best)
			end
		end
	end
	updateSead(side)
	-- Forget the state of flights that are gone.
	for name, st in pairs(G.sead) do
		if not dcsGroup(name) then
			G.sead[name] = nil
		end
	end
	for name, at in pairs(G.rest) do
		if at < now - 3600 then
			G.rest[name] = nil
			G.commitM[name] = nil
		end
	end
end

function G.tick()
	local c = cfg()
	if not (c and c.enabled and RC.air and RC.air.ready) then
		return
	end
	for _, side in ipairs({ "blue", "red" }) do
		D.try("gci " .. side, G.sideTick, side)
	end
end

function G.start()
	local c = cfg()
	if not (c and c.enabled) then
		D.log("gci: switched off in the config")
		return
	end
	D.every("gci", c.tickSeconds, G.tick)
	D.log(string.format("gci: ground-controlled intercepts every %d s (blue %s, red %s)", c.tickSeconds,
		RC.personality.of("blue").name, RC.personality.of("red").name))
end

function G.summary()
	return string.format("gci: picture blue %d/%d, red %d/%d contacts seen; %d commits, %d vectors, %d hand-offs, "
		.. "%d maneuvers, %d back to CAP, %d refused outside own SAM cover; SEAD held %d, freed %d; lone-player guard: "
		.. "%d packages cut, %d held at launch, %d commits refused",
		G.stats.seen.blue or 0, G.stats.contacts.blue or 0, G.stats.seen.red or 0, G.stats.contacts.red or 0,
		G.stats.commits, G.stats.vectors, G.stats.handoffs, G.stats.maneuvers, G.stats.disengages, G.stats.outsideSams,
		G.stats.seadHeld, G.stats.seadFree, G.stats.launchCut, G.stats.launchHeld, G.stats.guardRefused)
end
