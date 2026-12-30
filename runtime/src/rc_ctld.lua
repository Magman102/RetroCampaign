-- rc_ctld: player logistics with MOOSE CTLD (troops and crates by helicopter and
-- transport plane), for both coalitions.
--
-- What can be carried, and the template groups it is built from, come from
-- Foothold's CTLD set-up (the converter copies the list and the unit compositions
-- into the data file and the .miz). Foothold's cost, rank and stock rules are not
-- used: everything is free and unlimited. Foothold's own script (9,000 lines tied
-- to its zone commander) is not loaded; this is a small set-up on the same engine.
--
--   Load zones: every airfield and FOB a side holds, and its carriers and LHAs.
--               They follow captures.
--   Captures:   groups players put down (troops, built vehicles) count as ground
--               units of their side in the capture rule, at any enemy base.
--   Building:   crates can be built anywhere, load zones (held airfields and FOBs)
--               included (owner: players reinforce captured FOBs).
--   Saved:      groups players put down within ctld.saveRadiusNm (10 NM) of a FOB or
--               FARP their side holds (a base, or a forward FOB of its own) are
--               saved with the campaign and put back at the next mission start, in
--               place, as ground groups of their side (owner). Others are gone after
--               the restart. Put back, they count for captures again, but MOOSE CTLD
--               does not know them: they cannot be packed up again.
--   Expert:     every group players put down has ctld.skill ("Excellent", DCS's top
--               ground skill), set on the CTLD templates at start (MOOSE SPAWN copies
--               the template when CTLD unloads or builds).
--   Attack:     combat troops and vehicles players put down fight on their own (owner,
--               2026-12-02: "make ctld units dropped by players expert ai that either
--               go to the closest zone to clear and capture it or they go to the closest
--               units and kill them"). See "On the attack" below.
--
-- Checked against Moose_.lua: CTLD:New(Coalition, Prefixes, Alias), AddTroopsCargo,
-- AddCratesCargo, AddCratesCargoNoMove, AddCTLDZone(Name, Type, Color, Active,
-- HasBeacon, Shiplength, Shipwidth), ActivateZone, DeactivateZone,
-- OnAfterTroopsDeployed(From, Event, To, Group, Unit, Troops),
-- OnAfterCratesBuild(From, Event, To, Group, Unit, Vehicle); ZONE_RADIUS:New
-- registers its zone, which AddCTLDZone looks up by name. Started in DCS (menus and zones); no player has used it yet.
-- Cost: MOOSE CTLD's own timers; ours is one table of dropped groups.

RC.ctld = {}
local C = RC.ctld
local D = RC.dcs
local S = RC.state

C.instances = {} -- side -> CTLD
C.groups = {} -- DCS group name -> side: put down by players
C.zones = {} -- control point id -> zone name
C.stats = { troops = 0, built = 0, attackers = 0, toZone = 0, toEnemy = 0, holding = 0, flips = 0 }
C.items = {} -- CTLD template name -> cargo item (both sides)
C.attackers = {} -- DCS group name -> { side, foot, goal, dest, ... }: out on the attack

local function cfg()
	return RC.config.ctld
end

local function register(side, group)
	local ok, name = pcall(function()
		return group:GetName()
	end)
	if ok and name then
		C.groups[name] = side
		return true
	end
	return false
end

-- Live player-placed groups: name -> side (dead ones are dropped from the table).
function C.liveGroups()
	for name in pairs(C.groups) do
		if not D.groupExists(name) then
			C.groups[name] = nil
		end
	end
	return C.groups
end

local function zoneFor(cp)
	local name = C.zones[cp.id]
	if not name then
		name = "RC CTLD " .. cp.name
		ZONE_RADIUS:New(name, { x = cp.pos.x, y = cp.pos.y }, cfg().zoneRadius)
		C.zones[cp.id] = name
	end
	return name
end

local function addCargo(ctld, item)
	for _, template in ipairs(item.templates) do
		if not (_DATABASE and _DATABASE.Templates and _DATABASE.Templates.Groups[template]) then
			return false
		end
	end
	local kind = CTLD_CARGO.Enum[item.type]
	if not kind then
		return false
	end
	if item.troops then
		ctld:AddTroopsCargo(item.name, item.templates, kind, item.number, item.mass, nil, item.subCategory)
	elseif item.noMove then
		ctld:AddCratesCargoNoMove(item.name, item.templates, kind, item.number, item.mass, nil, item.subCategory)
	else
		ctld:AddCratesCargo(item.name, item.templates, kind, item.number, item.mass, nil, item.subCategory)
	end
	return true
end

local function setup(side)
	local items = S.data.ctld and S.data.ctld[side] or {}
	if #items == 0 then
		return nil
	end
	local ctld = CTLD:New((side == "blue") and coalition.side.BLUE or coalition.side.RED, { "RC CTLD pilot" }, "RC CTLD " .. side)
	local c = cfg()
	ctld.useprefix = false
	-- Dynamic-spawn slots (owner, from the 414CARGOCSAR example's SetOwnSetPilotGroups):
	-- their groups have no fixed names. CTLD:onafterStart takes the prefix filter
	-- whenever enableFixedWing is on, so with fixed wing on only "RC CTLD pilot..."
	-- groups got the CTLD menu: no player at all. Our own set is every helicopter and
	-- plane group of the side, dynamic ones joining at birth; CTLD gives menus only to
	-- helicopters and its FixedWingTypes (C-130J-30, Hercules, Bronco...).
	if SET_GROUP and SET_GROUP.New and ctld.SetOwnSetPilotGroups then
		local pilots = SET_GROUP:New():FilterCoalitions(side):FilterCategories({ "helicopter", "plane" }):FilterStart()
		ctld:SetOwnSetPilotGroups(pilots)
	end
	ctld.enableFixedWing = c.fixedWing
	-- C-130J (as the example): loading and unloading with the aircraft's own cargo
	-- system, and DCS dynamic cargo unloaded from it builds like CTLD crates.
	ctld.UseC130LoadAndUnload = c.c130LoadAndUnload
	ctld.UseC130DynamicCargoAutoBuild = c.c130LoadAndUnload and c.c130AutoBuild
	ctld.enableHercules = false
	ctld.dropcratesanywhere = true
	ctld.movetroopstowpzone = false
	ctld.forcehoverload = false
	ctld.hoverautoloading = false
	ctld.usesubcats = true
	ctld.buildtime = c.buildSeconds
	ctld.nobuildinloadzones = false -- (owner: build at the FOBs and in the load zones)
	ctld.enableLoadSave = false
	local added = 0
	local farpOn = c.farp ~= nil and c.farp.enabled
	for _, item in ipairs(items) do
		if not item.farp or farpOn then -- (ctld.farp off: no FARP kit in the menu)
			for _, template in ipairs(item.templates or {}) do
				C.items[template] = item
				C.setSkill(template, c.skill)
			end
			local ok, did = pcall(addCargo, ctld, item)
			if ok and did then
				added = added + 1
			elseif not ok then
				D.warn("ctld: " .. tostring(item.name) .. ": " .. tostring(did))
			end
		end
	end
	local zones = 0
	local color = (side == "blue") and SMOKECOLOR.Blue or SMOKECOLOR.Red
	for _, cp in ipairs(S.cpList) do
		-- (a neutral airfield of the map gets its zone when it is taken: C.baseCaptured)
		if (cp.type == "airbase" or cp.type == "fob") and not (cp.mapField and cp.owner == "neutral") then
			-- Registered for both sides, active for the owner; captures switch them.
			ctld:AddCTLDZone(zoneFor(cp), CTLD.CargoZoneType.LOAD, color, cp.owner == side, false)
			zones = zones + ((cp.owner == side) and 1 or 0)
		elseif (cp.type == "carrier" or cp.type == "lha") and cp.owner == side and cp.src.mooseWarehouse then
			ctld:AddCTLDZone(cp.src.mooseWarehouse, CTLD.CargoZoneType.SHIP, color, true, false, 300, 60)
			zones = zones + 1
		end
	end
	function ctld:OnAfterTroopsDeployed(_, _, _, _, _, troops)
		if register(side, troops) then
			C.stats.troops = C.stats.troops + 1
			D.try("ctld attack", C.enlist, troops:GetName(), side)
		end
	end
	function ctld:OnAfterCratesBuild(_, _, _, _, _, vehicle)
		local okN, vehicleName = pcall(function() return vehicle:GetName() end)
		local farpItem = okN and C.itemOf(vehicleName)
		if farpItem and farpItem.farp then
			-- A FARP kit: its trucks stay (saved like other player groups), and the FARP's
			-- pads and ZELL launchers go up behind them.
			register(side, vehicle)
			C.stats.built = C.stats.built + 1
			D.try("ctld farp", C.buildFarp, side, vehicleName)
			return
		end
		if register(side, vehicle) then
			C.stats.built = C.stats.built + 1
			D.try("ctld attack", C.enlist, vehicle:GetName(), side)
		end
	end
	ctld:__Start(2)
	D.log(string.format("ctld: %s can carry %d kinds of cargo from %d load zones", side, added, zones))
	return ctld
end

---------------------------------------------------------------------------
-- On the attack (owner, 2026-12-02)
--
-- Troops and combat vehicles players put down (not engineers, FOBs, SAM and air
-- defence, artillery, mortars, supply trucks, JTACs or anything that cannot move:
-- ctld.attack's lists) look every few seconds for
--   * an enemy ground unit within attack.engageRadius: they go for it, straight off
--     road, and again at the next one when it is dead;
--   * else the nearer of the nearest enemy ground unit within attack.huntRadius and
--     the nearest enemy base they can capture within attack.zoneRangeKm: a base is
--     driven to road first (rc_ground's road-first legs, PR #14), a unit straight;
--   * inside attack.holdFraction of a base's capture radius with no enemy close: they
--     stay and hold it until the capture check gives it to their side, then go on to
--     the next base.
-- They count for captures as before (rc_ground captureCheck, C.liveGroups). Culling
-- never removes them (it only puts objectives to sleep), and they wake the objectives
-- within attack.wakeRadiusNm of them (rc_world W.anchors), so the garrison of the
-- base they go for is in DCS to be fought, not a record they cannot see.
-- Cost: one timer (from the first group on the attack) every attack.checkSeconds that thinks for at most attack.perTick
-- groups (one search and at most one route each), round robin: no big frame.
---------------------------------------------------------------------------

local function attackCfg()
	return cfg().attack or {}
end

-- Sets every unit of a CTLD template to `skill` (MOOSE SPAWN deep-copies the template
-- from _DATABASE when CTLD unloads or builds).
function C.setSkill(template, skill)
	if not skill then
		return false
	end
	local entry = _DATABASE and _DATABASE.Templates and _DATABASE.Templates.Groups[template]
	local tpl = entry and entry.Template
	if type(tpl) ~= "table" or type(tpl.units) ~= "table" then
		return false
	end
	for _, unit in ipairs(tpl.units) do
		unit.skill = skill
	end
	return true
end

-- The cargo item a group put down by CTLD was spawned from: its name is
-- "<template>-<random>#<index>" (CTLD's alias, then MOOSE SPAWN's index).
function C.itemOf(groupName)
	local base = string.gsub(string.gsub(groupName or "", "#%d+$", ""), "%-%d+$", "")
	return C.items[base], base
end

-- Does this cargo go out and fight?
function C.attacks(item, template)
	local a = attackCfg()
	if not a.enabled or not item or item.noMove then
		return false
	end
	if string.find(string.upper(template or ""), "JTAC", 1, true) or string.find(string.upper(item.name or ""), "JTAC", 1, true) then
		return false
	end
	if (a.holdNames or {})[item.name] then
		return false
	end
	if (a.attackNames or {})[item.name] then
		return true
	end
	if item.type == "TROOPS" then
		return a.troops ~= false
	end
	if item.type == "VEHICLE" then
		return not (a.holdSubCategories or {})[item.subCategory or ""]
	end
	return false -- engineers, FOBs, crates, statics
end

local function groupOptions(name)
	D.setGroupOption(name, 0, 2) -- ROE: open fire
	D.setGroupOption(name, 9, 2) -- alarm state: red
	D.setGroupOption(name, 8, false) -- do not disperse under fire: keep going
end

-- The attack timer starts with the first group on the attack (no idle timer).
local function startTimer()
	if not C.ticking then
		C.ticking = true
		D.every("ctld attack", attackCfg().checkSeconds or 10, C.attackTick)
	end
end

-- A group players just put down: on the attack if its cargo fights.
function C.enlist(name, side, foot, force)
	local item, template = C.itemOf(name)
	if not force and not C.attacks(item, template) then
		return false
	end
	if foot == nil then
		foot = item and item.troops or false
	end
	C.attackers[name] = { side = side, foot = foot and true or false }
	C.stats.attackers = C.stats.attackers + 1
	groupOptions(name)
	startTimer()
	D.log(string.format("ctld: %s %s (%s) goes on the attack", side, name, item and item.name or "put back"))
	D.try("ctld think " .. name, C.think, name, C.attackers[name])
	return true
end

-- The nearest live enemy ground unit within `radius` of `p`: { pos, name }, distance.
function C.nearestEnemy(side, p, radius)
	if not (world and world.searchObjects and Object and Object.Category and world.VolumeType) then
		return nil, math.huge
	end
	local own = D.sideId(side)
	local best, bestD2 = nil, math.huge
	local h = land and land.getHeight and land.getHeight({ x = p.x, y = p.y }) or 0
	pcall(world.searchObjects, Object.Category.UNIT,
		{ id = world.VolumeType.SPHERE, params = { point = { x = p.x, y = h, z = p.y }, radius = radius } },
		function(unit)
			local ok, c, desc, q = pcall(function()
				return unit:getCoalition(), unit:getDesc(), unit:getPoint()
			end)
			if ok and c and c ~= 0 and c ~= own and desc and desc.category == 2 and q then -- (Unit.Category.GROUND_UNIT)
				local dx, dy = q.x - p.x, q.z - p.y
				local d2 = dx * dx + dy * dy
				if d2 < bestD2 then
					local okN, n = pcall(unit.getName, unit)
					best, bestD2 = { pos = { x = q.x, y = q.z }, name = okN and n or "?" }, d2
				end
			end
			return true
		end)
	return best, best and math.sqrt(bestD2) or math.huge
end

-- The nearest enemy base `side` can take (the capture check's rule: capturable, with a
-- capture radius; a neutral one only when they were put down at it, so that they stay
-- until it is taken) within `range` of `p`: cp, distance.
function C.nearestZone(side, p, range)
	local best, bestD = nil, math.huge
	for _, cp in ipairs(S.cpList) do
		if cp.capturable and cp.captureRadius and cp.owner ~= side then
			local d = RC.theater.distance(p, cp.pos)
			if d <= ((cp.owner == "neutral") and cp.captureRadius * 1.5 or range) and d < bestD then
				best, bestD = cp, d
			end
		end
	end
	return best, bestD
end

local function speedOf(rec)
	local g = RC.config.ground
	return rec.foot and (g.squads and g.squads.footSpeed or 3.5) or (g.advanceSpeed or 8)
end

local function send(name, rec, p, goal)
	local G = RC.ground
	local points
	if goal.kind == "zone" and G.legPoints then
		points = G.legPoints(p, goal.pos, speedOf(rec), "Off Road", rec) -- road first
	else
		points = { G.waypoint(p, speedOf(rec), "Off Road"), G.waypoint(goal.pos, speedOf(rec), "Off Road") }
		rec.onRoad = false
	end
	if G.route(name, points) then
		local last = points[#points]
		rec.dest = { x = last.x, y = last.y }
		rec.mvPos, rec.mvAt, rec.flips = p, D.now(), (rec.goalKey == goal.key) and rec.flips or 0
		rec.goalKey = goal.key
		return true
	end
	return false
end

-- One look for one group: what to go for, and a route when that changed.
function C.think(name, rec)
	local a = attackCfg()
	local p = RC.ground.groupPosition(name)
	if not p or not rec then
		return
	end
	local enemy, dE = C.nearestEnemy(rec.side, p, a.huntRadius or 15000)
	local zone, dZ = C.nearestZone(rec.side, p, (a.zoneRangeKm or 60) * 1000)
	local goal
	if enemy and (dE <= (a.engageRadius or 3000) or not zone or dE < dZ) then
		goal = { kind = "enemy", pos = enemy.pos, key = "enemy", label = enemy.name }
	elseif zone then
		if dZ <= zone.captureRadius * (a.holdFraction or 0.5) then
			if rec.goal ~= "hold:" .. zone.id then
				C.stats.holding = C.stats.holding + 1
				D.log(string.format("ctld: %s %s holds %s", rec.side, name, zone.name))
			end
			rec.goal = "hold:" .. zone.id
			return -- (stopped at its waypoint inside the zone)
		end
		goal = { kind = "zone", pos = zone.pos, key = "zone:" .. zone.id, label = zone.name }
	else
		rec.goal = "idle"
		return
	end
	local now = D.now()
	local retarget = a.retargetMeters or 250
	if goal.key ~= rec.goalKey or not rec.dest or (goal.kind == "enemy" and RC.theater.distance(rec.dest, goal.pos) > retarget) then
		if send(name, rec, p, goal) then
			rec.goal = goal.key
			if goal.kind == "zone" then
				C.stats.toZone = C.stats.toZone + 1
			else
				C.stats.toEnemy = C.stats.toEnemy + 1
			end
			(D.detail or D.log)(string.format("ctld: %s %s goes for %s %s (%.1f km)", rec.side, name,
				goal.kind == "zone" and "base" or "enemy unit", tostring(goal.label),
				(goal.kind == "zone" and dZ or dE) / 1000))
		end
		return
	end
	-- Same goal: stuck? (as rc_ground's moveTick) From the road to off road, or from off
	-- road to the road, a few times.
	local rc = RC.config.ground.routing or {}
	if RC.theater.distance(p, rec.dest) <= 400 then
		return
	end
	if not rec.mvPos or RC.theater.distance(p, rec.mvPos) >= (rc.stuckMove or 60) then
		rec.mvPos, rec.mvAt = p, now
		return
	end
	local wait = rc.stuckSeconds or 300
	if now - (rec.mvAt or now) < wait or (rec.flips or 0) >= 4 then
		return
	end
	rec.flips = (rec.flips or 0) + 1
	if rec.onRoad then
		rec.directUntil, rec.roadUntil = now + 3 * wait, nil
	else
		rec.roadUntil, rec.directUntil = now + 3 * wait, nil
	end
	C.stats.flips = C.stats.flips + 1
	D.log(string.format("ctld: %s %s has not moved for %d min; it tries %s", rec.side, name,
		math.floor(wait / 60), rec.onRoad and "off road" or "the road"))
	local keep = rec.flips
	send(name, rec, p, goal)
	rec.flips = keep
end

-- Every attack.checkSeconds: at most attack.perTick groups think, round robin.
function C.attackTick()
	local names = {}
	for name, rec in pairs(C.attackers) do
		if C.groups[name] and D.groupExists(name) then
			names[#names + 1] = name
		else
			C.attackers[name] = nil -- (dead, or packed up again)
		end
	end
	local n = #names
	if n == 0 then
		return
	end
	table.sort(names)
	local per = math.min(n, attackCfg().perTick or 4)
	for _ = 1, per do
		C.turn = ((C.turn or 0) % n) + 1
		local name = names[C.turn]
		D.try("ctld think " .. name, C.think, name, C.attackers[name])
	end
end

-- For the culling (rc_world W.anchors): what is near a group on the attack stays live.
function C.anchors(list)
	local radius = (attackCfg().wakeRadiusNm or 0) * 1852
	if radius <= 0 then
		return
	end
	for name in pairs(C.attackers) do
		local p = RC.ground.groupPosition(name)
		if p then
			list[#list + 1] = { x = p.x, y = p.y, r = radius, ctld = true }
		end
	end
end

---------------------------------------------------------------------------
-- Saved over restarts: player groups near an own FOB or FARP
---------------------------------------------------------------------------

-- Is `pos` within `radius` of a FOB or FARP `side` holds (a control point, or one
-- of its own forward FOBs, rc_ground emplacements)?
function C.nearOwnFob(side, pos, radius)
	for _, cp in ipairs(S.cpList) do
		if cp.owner == side and (cp.type == "fob" or cp.type == "farp")
			and RC.theater.distance(cp.pos, pos) <= radius then
			return cp.name
		end
	end
	for _, e in ipairs(S.emplacements or {}) do
		if e.side == side and e.kind == "fob" and e.pos and RC.theater.distance(e.pos, pos) <= radius then
			return "a forward FOB"
		end
	end
	for siteId, fit in pairs(S.dress or {}) do
		if C.isFarpSite(siteId) and fit.side == side and fit.c and RC.theater.distance(fit.c, pos) <= radius then
			return fit.label or "a CTLD FARP"
		end
	end
	return nil
end

---------------------------------------------------------------------------
-- Player-built FARPs (ctld.farp; owner 2026-12-26: ZELL launchers at "the ctld farps")
--
-- The FARP crates (export.add_ctld: sub-menu "FARP", a fuel and an ammo truck) build
-- their trucks where the crates lie; the FARP itself is a pad site of rc_dress (kind
-- "pads", saved in S.dress under "CF|<side>|<n>"): ctld.farp.pads helicopter pads as
-- one dynamic-spawn FARP, and dress.zell's F-104 and F-100D ZELL launchers, offset m
-- behind the build spot on the side away from the enemy. Placed again from the save at
-- every start (Dr.start). A side keeps maxPerSide; the oldest goes for a new one.
---------------------------------------------------------------------------

function C.isFarpSite(siteId)
	return string.match(tostring(siteId), "^CF|") ~= nil
end

-- The side's saved CTLD FARPs, oldest first: { { id, fit, n } }.
function C.farpSites(side)
	local out = {}
	for siteId, fit in pairs(S.dress or {}) do
		local s, n = string.match(tostring(siteId), "^CF|(%a+)|(%d+)$")
		if s and (not side or s == side) and not fit.razed then
			out[#out + 1] = { id = siteId, fit = fit, n = tonumber(n), side = s }
		end
	end
	table.sort(out, function(a, b) return a.n < b.n end)
	return out
end

local function groupLead(name)
	local ok, group = pcall(Group.getByName, name)
	if not (ok and group) then
		return nil
	end
	local okU, units = pcall(group.getUnits, group)
	local unit = okU and units and units[1]
	local okP, p = pcall(function() return unit:getPoint() end)
	if okP and p then
		return { x = p.x, y = p.z }
	end
	return nil
end

local function nearestBaseName(pos)
	local best, bestD = nil, math.huge
	for _, cp in ipairs(S.cpList) do
		if cp.type ~= "offmap" and cp.pos then
			local d = RC.theater.distance(cp.pos, pos)
			if d < bestD then
				best, bestD = cp, d
			end
		end
	end
	return best and best.name or "Forward"
end

-- Sets up a CTLD FARP behind the group `vehicleName` of `side` built. Returns its site id.
function C.buildFarp(side, vehicleName)
	local f = cfg().farp
	local text
	if not (f and f.enabled) then
		return nil
	end
	local Dr = RC.dress
	local pos = groupLead(vehicleName)
	if not (pos and Dr and Dr.enabled() and RC.config.dress.emplacements) then
		text = "The FARP kit is built, but this mission has site dressing off, so no pads or launchers go up."
	else
		local sites = C.farpSites(side)
		-- A number never used this session: a FARP taken down and one put up under the same
		-- heliport name could trip DCS (an editor FARP destroyed and spawned again under its
		-- name crashed joining clients, 2026-11-30).
		local n = math.max(C.farpSeq or 0, (#sites > 0) and sites[#sites].n or 0) + 1
		C.farpSeq = n
		while #sites >= (f.maxPerSide or 3) and #sites > 0 do
			local old = table.remove(sites, 1)
			Dr.removeSite(old.id, true)
			D.log("ctld: " .. side .. " FARP " .. tostring(old.fit.label) .. " taken down for a new one (ctld.farp.maxPerSide)")
		end
		local siteId = "CF|" .. side .. "|" .. n
		local toward = RC.theater.threatHeading(pos, side) or 0
		local back = toward + math.pi
		local c = { x = pos.x + math.cos(back) * (f.offset or 120), y = pos.y + math.sin(back) * (f.offset or 120) }
		local label = Dr.uniquePadLabel(Dr.padLabel(nearestBaseName(pos) .. " CTLD", "FARP") .. " " .. n, siteId)
		local fit = Dr.placeSite(siteId, { kind = "pads", side = side, persist = true, count = f.pads or 4,
			frame = { c = c, h = toward }, label = label })
		local pads, launchers = 0, 0
		for _, row in ipairs(fit and fit.rows or {}) do
			if Dr.zellDef(row.t) then
				launchers = launchers + 1
			else
				pads = pads + 1
			end
		end
		if fit and pads + launchers == 0 then
			Dr.removeSite(siteId, true)
			fit = nil
		end
		if not fit then
			text = "The FARP kit is built, but no clear ground for its pads was found here. Try a flatter, open spot."
		else
			C.stats.farps = (C.stats.farps or 0) + 1
			D.log(string.format("ctld: %s built %s (%d pads, %d ZELL launchers)", side, label, pads, launchers))
			text = string.format("%s is up: %d helicopter pads%s, all in the slot list. It stays over restarts; "
				.. "your side keeps up to %d CTLD FARPs.", label, pads,
				(launchers > 0 and Dr.zellOn(side)) and string.format(" and %d ZELL launchers (F-104 and F-100D)", launchers) or "",
				f.maxPerSide or 3)
			if trigger and trigger.action and trigger.action.outTextForCoalition then
				pcall(trigger.action.outTextForCoalition, D.sideId(side), text, 20)
			end
			return siteId
		end
	end
	if trigger and trigger.action and trigger.action.outTextForCoalition then
		pcall(trigger.action.outTextForCoalition, D.sideId(side), text, 20)
	end
	return nil
end

-- At the start (Dr.start): every saved CTLD FARP up again, as it was.
function C.placeSavedFarps()
	local f = cfg().farp
	if not (cfg().enabled and f and f.enabled and RC.dress and RC.dress.enabled()) then
		return 0
	end
	local placed = 0
	for _, site in ipairs(C.farpSites(nil)) do
		if RC.dress.placeSite(site.id, { kind = "pads", side = site.fit.side, persist = true, label = site.fit.label }) then
			placed = placed + 1
		end
	end
	if placed > 0 then
		D.log(string.format("ctld: %d player-built FARPs set up again", placed))
	end
	return placed
end

local function unitRow(unit)
	local okT, typeName = pcall(unit.getTypeName, unit)
	local okP, p = pcall(unit.getPoint, unit)
	if not (okT and typeName and okP and p) then
		return nil
	end
	if unit.getLife then
		local okL, life = pcall(unit.getLife, unit)
		if okL and life and life < 1 then
			return nil
		end
	end
	local heading = 0
	local okH, pos = pcall(unit.getPosition, unit)
	if okH and type(pos) == "table" and pos.x then
		heading = math.atan2(pos.x.z, pos.x.x)
	end
	return { type = typeName, x = p.x, y = p.z, heading = heading }
end

-- For the campaign save: { name, side, units = { type, x, y, heading }, attack, foot }.
function C.snapshot()
	local c = cfg()
	if not (c and c.enabled and (c.saveRadiusNm or 0) > 0) then
		return nil
	end
	local radius = c.saveRadiusNm * 1852
	local out = {}
	for name, side in pairs(C.liveGroups()) do
		local ok, group = pcall(Group.getByName, name)
		if ok and group and group:isExist() then
			local units = {}
			for _, unit in ipairs(group:getUnits() or {}) do
				local row = unitRow(unit)
				if row then
					units[#units + 1] = row
				end
			end
			if #units > 0 and C.nearOwnFob(side, units[1], radius) then
				local rec = C.attackers[name]
				out[#out + 1] = { name = name, side = side, units = units,
					attack = rec and true or nil, foot = rec and rec.foot or nil }
			end
		end
	end
	return out
end

-- At mission start: the saved groups go back where they stood, if their side still
-- holds a FOB or FARP within the radius.
function C.restore(saved)
	local c = cfg()
	if not saved or #saved == 0 or not (c and c.enabled) then
		return 0
	end
	local radius = (c.saveRadiusNm or 10) * 1852
	local back, dropped = 0, 0
	local restoredAttack = {}
	for _, g in ipairs(saved) do
		local countryId = S.countryId(g.side)
		local lead = g.units and g.units[1]
		if countryId and lead and C.nearOwnFob(g.side, lead, radius) and not D.groupExists(g.name) then
			local units = {}
			for i, u in ipairs(g.units) do
				units[i] = { name = g.name .. "-" .. i, type = u.type, x = u.x, y = u.y, heading = u.heading or 0,
					skill = c.skill or RC.config.groundSkill, playerCanDrive = true }
			end
			local data = { name = g.name, task = "Ground Nothing", start_time = 0, visible = false, hidden = false,
				x = lead.x, y = lead.y, route = {}, tasks = {}, units = units }
			if D.addGroup(countryId, Group.Category.GROUND, data) then
				C.groups[g.name] = g.side
				back = back + 1
				if g.attack and attackCfg().enabled then
					restoredAttack[#restoredAttack + 1] = g
				end
			end
		else
			dropped = dropped + 1
		end
	end
	C.stats.restored = back
	for _, g in ipairs(restoredAttack) do
		C.attackers[g.name] = { side = g.side, foot = g.foot and true or false } -- (it thinks at the next tick)
		groupOptions(g.name)
		startTimer()
	end
	D.log(string.format("ctld: %d player groups put back near their FOBs%s", back,
		dropped > 0 and string.format(" (%d not: their side holds no FOB near them any more)", dropped) or ""))
	return back
end

-- A base changed hands: its load zone goes to the new owner.
function C.baseCaptured(cp)
	local name = C.zones[cp.id]
	if not name then
		if cp.type == "airbase" or cp.type == "fob" then
			for side, ctld in pairs(C.instances) do
				D.try("ctld zone", ctld.AddCTLDZone, ctld, zoneFor(cp), CTLD.CargoZoneType.LOAD,
					(side == "blue") and SMOKECOLOR.Blue or SMOKECOLOR.Red, side == cp.owner, false)
			end
		end
		return
	end
	for side, ctld in pairs(C.instances) do
		if side == cp.owner then
			pcall(ctld.ActivateZone, ctld, name, CTLD.CargoZoneType.LOAD)
		else
			pcall(ctld.DeactivateZone, ctld, name, CTLD.CargoZoneType.LOAD)
		end
	end
end

function C.start()
	if not cfg().enabled then
		D.log("ctld: switched off in the config")
		return
	end
	D.try("ctld restore", C.restore, S.savedCtld)
	S.savedCtld = nil
	if not (CTLD and CTLD_CARGO and ZONE_RADIUS and SMOKECOLOR) then
		D.warn("ctld: MOOSE CTLD is not loaded; no player logistics")
		return
	end
	for _, side in ipairs({ "blue", "red" }) do
		local ok, ctld = D.try("CTLD " .. side, setup, side)
		if ok and ctld then
			C.instances[side] = ctld
		end
	end
end
