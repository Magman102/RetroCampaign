-- A fake MOOSE for tests: only the classes and methods rc_air / rc_iads call, with the
-- signatures of Moose_.lua. It records calls and checks argument shapes; it does not
-- imitate MOOSE behaviour. Tests drive "ops group on mission" and "mission over".

MSTUB = { wings = {}, squadrons = {}, missions = {}, payloads = 0, mantis = {} }

BASE = {}
_DATABASE = { Templates = { Groups = {} }, AIRBASES = {} } -- filled by the test from the data file
MSTUB.airbaseRegistrations = {}
-- DATABASE:DeleteAirbase / AddAirbase (Moose_.lua :12608): re-registering a moved heliport.
function _DATABASE:DeleteAirbase(name)
	assert(type(name) == "string")
	self.AIRBASES[name] = nil
end
function _DATABASE:AddAirbase(name)
	assert(type(name) == "string")
	if not self.AIRBASES[name] then
		self.AIRBASES[name] = { AirbaseName = name }
		MSTUB.airbaseRegistrations[#MSTUB.airbaseRegistrations + 1] = name
	end
	return self.AIRBASES[name]
end

local function class()
	local c = {}
	c.__index = c
	return c
end

AUFTRAG = class()
AUFTRAG.enrouteTasks = {} -- as in MOOSE: one table on the class, shared by every mission
CONTROLLABLE = {}
function CONTROLLABLE.EnRouteTaskEngageTargetsInZone(_, vec2, radius, types, priority)
	assert(type(vec2.x) == "number" and radius > 0 and #types > 0)
	return { id = "EngageTargetsInZone", params = { point = vec2, zoneRadius = radius, targetTypes = types } }
end
AUFTRAG.Type = {
	ANTISHIP = "Anti Ship", AWACS = "AWACS", BAI = "BAI", BOMBING = "Bombing", BOMBRUNWAY = "Bomb Runway",
	CAP = "CAP", CAS = "CAS", ESCORT = "Escort", INTERCEPT = "Intercept", GCICAP = "Ground Controlled CAP",
	RECOVERYTANKER = "Recovery Tanker", SEAD = "SEAD", STRIKE = "Strike", TANKER = "Tanker",
	CASENHANCED = "CAS Enhanced", LANDATCOORDINATE = "Land at Coordinate", ORBIT = "Orbit",
}

local function newMission(kind, target)
	assert(target ~= nil, kind .. " needs a target/zone/coordinate")
	local m = setmetatable({ kind = kind, target = target, over = false, at = STUB.time }, AUFTRAG)
	if kind == "CAP" or kind == "AWACS" or kind == "TANKER" or kind == "ANTISHIP" then
		table.insert(m.enrouteTasks, { id = "enroute " .. kind }) -- lands in the shared table, as in MOOSE
	end
	MSTUB.missions[#MSTUB.missions + 1] = m
	return m
end

function AUFTRAG:NewCAP(zone, altitude, speed, coord, heading, leg)
	assert(zone.isZone)
	if coord then assert(coord.isCoordinate and heading >= 0 and heading < 360 and leg > 0, "bad racetrack") end
	local m = newMission("CAP", zone)
	m.racetrack = coord ~= nil
	m.zoneName = zone.name
	m.speed, m.altitude, m.radius = speed, altitude, zone.radius
	return m
end
function AUFTRAG:SetROE(roe) assert(type(roe) == "number") self.roe = roe return self end
function AUFTRAG:SetMissionSpeed(knots) assert(type(knots) == "number" and knots > 0) self.speed = knots return self end
function AUFTRAG:SetTime(start, stop) assert(type(start) == "number" and start >= 0) self.startDelay = start return self end
function AUFTRAG:SetROT(rot) assert(type(rot) == "number") self.rot = rot return self end
function AUFTRAG:NewCASENHANCED(zone, altitude) assert(zone.isZone) return newMission("CASENHANCED", zone) end
function AUFTRAG:NewESCORT(group, offset, engageNm, types)
	assert(group and group.isGroup and type(offset) == "table" and type(engageNm) == "number" and #types > 0)
	return newMission("ESCORT", group)
end
function AUFTRAG:SetMissionIngressCoord(coord, altitudeFt, speed)
	assert(coord.isCoordinate and (altitudeFt == nil or type(altitudeFt) == "number"))
	self.ingress = { altitudeFt = altitudeFt }
	return self
end
function AUFTRAG:NewINTERCEPT(target) assert(target and (target.isGroup or target.isUnit)) return newMission("INTERCEPT", target) end
function AUFTRAG:NewAWACS(coord, altitude, speed, heading, leg)
	assert(coord.isCoordinate)
	assert(heading >= 0 and heading < 360 and leg > 0, "bad AWACS racetrack")
	local m = newMission("AWACS", coord)
	m.altitude, m.heading, m.leg = altitude, heading, leg
	return m
end
function AUFTRAG:SetMissionWaypointCoord(coord) assert(coord.isCoordinate) self.waypoint = coord return self end
function AUFTRAG:NewTANKER(coord, altitude, speed, heading, leg)
	assert(coord.isCoordinate)
	assert(heading >= 0 and heading < 360 and leg > 0, "bad tanker racetrack")
	local m = newMission("TANKER", coord)
	m.heading, m.leg = heading, leg
	return m
end
function AUFTRAG:NewRECOVERYTANKER(carrier) assert(carrier.isUnit) return newMission("RECOVERYTANKER", carrier) end
function AUFTRAG:NewBOMBRUNWAY(airbase, altitude) assert(airbase.isAirbase) local m = newMission("BOMBRUNWAY", airbase) m.altitudeFt = altitude return m end
function AUFTRAG:NewSTRIKE(target, altitude) assert(target.isCoordinate or target.isStatic) local m = newMission("STRIKE", target) m.altitudeFt = altitude return m end
function AUFTRAG:NewSEADInZone(zone, altitude, types, duration) assert(zone.isZone) return newMission("SEAD", zone) end
function AUFTRAG:NewBAI(target, altitude) assert(target.isGroup and altitude == nil, "BAI at MOOSE's own attack altitude") return newMission("BAI", target) end
function AUFTRAG:NewSEAD(target, altitude) assert(target.isGroup) return newMission("SEAD", target) end
function AUFTRAG:NewLANDATCOORDINATE(coord, outer, inner, time)
	assert(coord.isCoordinate and time > 0)
	-- As MOOSE (Moose_.lua 90514): speed and altitude are written to `self`, the class.
	rawset(AUFTRAG, "missionSpeed", 150 * 1.852)
	rawset(AUFTRAG, "missionAltitude", 1000 * 0.3048)
	return newMission("LAND", coord)
end
function AUFTRAG:NewORBIT(coord, altitude, speed, heading, leg) assert(coord.isCoordinate and altitude > 0) return newMission("ORBIT", coord) end
function AUFTRAG:NewANTISHIP(target, altitude) assert(target.isGroup) return newMission("ANTISHIP", target) end
function AUFTRAG:SetDuration(d) assert(type(d) == "number") self.duration = d return self end
function AUFTRAG:SetRequiredAssets(n) assert(n >= 1) self.assets = n return self end
function AUFTRAG:AssignSquadrons(list) assert(#list == 1 and list[1].isSquadron) self.squadron = list[1] return self end
function AUFTRAG:AddRequiredPayload(p) assert(p.isPayload) self.payload = p return self end
function AUFTRAG:IsOver() return self.over end
-- Tests set stubStatus ("queued"/"requested") to imitate a request MOOSE keeps refusing.
function AUFTRAG:IsQueued(legion) assert(legion == nil or getmetatable(legion) == AIRWING) return not self.over and self.stubStatus == "queued" end
function AUFTRAG:IsRequested(legion) assert(legion == nil or getmetatable(legion) == AIRWING) return not self.over and self.stubStatus == "requested" end
function AUFTRAG:Cancel() self.over = true self.cancelled = true end
function AUFTRAG:GetOpsGroups() return self.opsGroups or {} end
function AUFTRAG:SetTACAN(channel, morse, unitName, band)
	assert(type(channel) == "number" and channel >= 1 and channel <= 126 and type(morse) == "string" and #morse <= 3)
	assert(band == "X" or band == "Y")
	self.tacan = { channel = channel, morse = morse, band = band }
	return self
end
function AUFTRAG:SetRadio(mhz, modulation)
	assert(type(mhz) == "number" and mhz > 100 and mhz < 400 and (modulation == 0 or modulation == 1))
	self.radio = { mhz = mhz, modulation = modulation }
	return self
end
-- Test driver: a flight group flying this mission (rc_support reads and retasks it).
function MSTUB.flightGroup(mission, name, vec2, callsign)
	local og = { name = name, vec2 = vec2, missions = { mission } }
	function og:GetName() return self.name end
	function og:GetVec2() return self.vec2 end
	function og:GetCallsignName(short) return callsign or "Shell11" end
	-- FLIGHTGROUP's engage interface (rc_gci): EngageTarget pauses the mission and
	-- runs an "Engage_Target" task; cancelling it puts the flight back to cruising.
	og.state = "Cruising"
	function og:Is(state) return self.state == state end
	function og:EngageTarget(target)
		assert(target and target.isGroup, "EngageTarget takes a GROUP")
		assert(self.state == "Cruising", "EngageTarget only from Cruising, was " .. tostring(self.state))
		self.state, self.engaged = "Engaging", target
		self.task = { description = "Engage_Target", id = 1 }
	end
	function og:GetTaskCurrent() return self.task end
	function og:TaskCancel(task)
		assert(task == self.task, "cancelled a task that is not current")
		self.task, self.state, self.engaged = nil, "Cruising", nil
		self.cancels = (self.cancels or 0) + 1
	end
	function og:SwitchROE(roe) assert(type(roe) == "number") self.roe = roe end
	function og:AddMission(m)
		assert(getmetatable(m) == AUFTRAG, "AddMission takes an AUFTRAG")
		self.missions[#self.missions + 1] = m
		m.opsGroups = { self }
		return self
	end
	mission.opsGroups = { og }
	return og
end

SQUADRON = class()
function SQUADRON:New(template, groups, name)
	assert(_DATABASE.Templates.Groups[template], "template missing: " .. tostring(template))
	assert(groups >= 1 and type(name) == "string")
	local s = setmetatable({ isSquadron = true, template = template, groups = groups, name = name }, SQUADRON)
	MSTUB.squadrons[name] = s
	return s
end
function SQUADRON:SetGrouping(n) assert(n >= 1) self.grouping = n return self end
function SQUADRON:SetTakeoffType(t) assert(t == "hot" or t == "cold" or t == "air", "takeoff type " .. tostring(t)) self.takeoff = t return self end
function SQUADRON:SetMissionRange(r) assert(r > 0) self.range = r return self end
function SQUADRON:AddMissionCapability(types, perf)
	assert(#types > 0)
	for _, t in ipairs(types) do assert(t ~= AUFTRAG.Type.ORBIT, "ORBIT added twice (SQUADRON:New has it)") end
	for _, t in ipairs(types) do assert(type(t) == "string") end
	self.capability = types
	return self
end

AIRWING = class()
function AIRWING:New(warehouse, name)
	if not (STUB.statics[warehouse] or STUB.units[warehouse]) then return nil end
	local w = setmetatable({ name = name, warehouse = warehouse, squadrons = {}, missions = {}, started = false,
		countryId = STUB.statics[warehouse] and STUB.statics[warehouse].countryId or nil }, AIRWING)
	w.missionqueue = w.missions -- (LEGION's field name)
	MSTUB.wings[#MSTUB.wings + 1] = w
	return w
end
function AIRWING:SetAirbase(a) assert(a.isAirbase) self.airbase = a return self end
function AIRWING:SetTakeoffHot() self.takeoff = "hot" return self end
function AIRWING:SetTakeoffCold() self.takeoff = "cold" return self end
function AIRWING:SetTakeoffAir() self.takeoff = "air" return self end
function AIRWING:SetDespawnAfterLanding(on) return self end
function AIRWING:AddSquadron(s) assert(s.isSquadron) self.squadrons[#self.squadrons + 1] = s return self end
-- (MOOSE: AIRWING:AddAssetToSquadron(Squadron, Nassets) adds Nassets asset groups)
function AIRWING:AddAssetToSquadron(s, n)
	assert(s.isSquadron and type(n) == "number" and n >= 1 and n == math.floor(n), "bad AddAssetToSquadron")
	local mine = false
	for _, x in ipairs(self.squadrons) do if x == s then mine = true end end
	assert(mine, "AddAssetToSquadron: squadron of another airwing")
	s.groups = s.groups + n
	MSTUB.assetsAdded = (MSTUB.assetsAdded or 0) + n
	return self
end
function AIRWING:NewPayload(template, n, types, perf)
	assert(_DATABASE.Templates.Groups[template], "payload template missing")
	assert(#types > 0)
	for _, t in ipairs(types) do assert(type(t) == "string") end
	MSTUB.payloads = MSTUB.payloads + 1
	return { isPayload = true, template = template }
end
function AIRWING:AddMission(m)
	assert(self.started, "mission added before the airwing started")
	assert(m.squadron and m.assets, "mission without squadron or assets")
	local mine = false
	for _, s in ipairs(self.squadrons) do if s == m.squadron then mine = true end end
	assert(mine, "mission assigned to a squadron of another airwing")
	-- WAREHOUSE:_CheckRequestValid: more asset groups than parking spots is refused (air starts too)
	assert(not (self.airbase and self.airbase.spots) or m.assets <= self.airbase.spots,
		"request refused: " .. tostring(m.assets) .. " groups, " .. tostring(self.airbase and self.airbase.spots) .. " parking spots at " .. self.name)
	self.missions[#self.missions + 1] = m
	m.wing = self
end
function AIRWING:Start() self.started = true end
function AIRWING:Stop() self.stopped = true self.started = false end
function AIRWING:RemoveMission(m)
	assert(getmetatable(m) == AUFTRAG, "RemoveMission takes an AUFTRAG")
	for i = #self.missions, 1, -1 do
		if self.missions[i] == m then table.remove(self.missions, i) end
	end
	MSTUB.removed = (MSTUB.removed or 0) + 1
	return self
end

-- Test driver: MOOSE spawned a flight for this mission. As in MOOSE, the asset is
-- named "<squadron>_AID-<n>" and the airwing's OnBeforeMissionRequest handler (if
-- any) may rename it before the warehouse spawns it under that name (rc_names).
function MSTUB.spawnFor(mission, index)
	local asset = { spawngroupname = mission.squadron.name .. "_AID-" .. index, spawned = false }
	if mission.wing.OnBeforeMissionRequest then
		mission.wing:OnBeforeMissionRequest("x", "MissionRequest", "y", mission, { asset })
	end
	local name = asset.spawngroupname
	local opsGroup = { cohort = { name = mission.squadron.name }, GetName = function() return name end }
	if mission.wing.OnAfterOpsOnMission then
		mission.wing:OnAfterOpsOnMission("x", "OpsOnMission", "y", opsGroup, mission)
	end
	return name
end

COORDINATE = {}
function COORDINATE:NewFromVec2(v) assert(type(v.x) == "number" and type(v.y) == "number") return { isCoordinate = true } end
ZONE_RADIUS = {}
MSTUB.zoneNames = {}
function ZONE_RADIUS:New(name, v, radius, doNotRegister)
	assert(type(v.x) == "number" and radius > 0)
	if not doNotRegister then MSTUB.zoneNames[name] = true end
	return { isZone = true, radius = radius, name = name }
end
AIRBASE = {}
AIRBASE.TerminalType = { HelicopterUsable = 216 }
-- spots: what MOOSE's GetParkingSpotsNumber gives (set for FOB pads: FARP 4, single/invisible 1)
function AIRBASE:FindByName(name)
	local a = STUB.airbases[name]
	if not a then return nil end
	return { isAirbase = true, name = name, spots = a.spots,
		GetParkingSpotsNumber = function(self, termtype) assert(termtype == 216) return a.spots or 0 end }
end
UNIT = {}
function UNIT:FindByName(name) if STUB.units[name] then return { isUnit = true } end end
GROUP = {}
function GROUP:FindByName(name)
	if STUB.groups[name] or (STUB.playerUnits and STUB.playerUnits[name]) then return { isGroup = true, name = name } end
end
STATIC = {}
function STATIC:FindByName(name) if STUB.statics[name] and not STUB.statics[name].data.dead then return { isStatic = true } end end

-- CTLD: records what is registered; the tests fire the "deployed" hooks themselves.
CTLD = class()
CTLD.CargoZoneType = { LOAD = "load", DROP = "drop", MOVE = "move", SHIP = "ship", BEACON = "beacon" }
CTLD_CARGO = { Enum = { VEHICLE = "Vehicle", TROOPS = "Troops", FOB = "FOB", CRATE = "Crate", ENGINEERS = "Engineers", STATIC = "Static" } }
SMOKECOLOR = { Green = 0, Red = 1, White = 2, Orange = 3, Blue = 4 }
MSTUB.ctld = {}
function CTLD:New(side, prefixes, alias)
	assert((side == coalition.side.BLUE or side == coalition.side.RED) and type(prefixes) == "table" and type(alias) == "string")
	local c = setmetatable({ side = side, cargo = {}, zones = {}, started = false }, CTLD)
	MSTUB.ctld[side] = c
	return c
end
local function cargo(self, name, templates, kind, number, mass)
	assert(type(name) == "string" and #templates > 0 and kind ~= nil and number >= 1 and mass > 0, "bad cargo " .. tostring(name))
	for _, t in ipairs(templates) do assert(_DATABASE.Templates.Groups[t], "CTLD template missing: " .. t) end
	self.cargo[#self.cargo + 1] = name
end
function CTLD:AddTroopsCargo(name, templates, kind, number, mass) cargo(self, name, templates, kind, number, mass) end
function CTLD:AddCratesCargo(name, templates, kind, number, mass) cargo(self, name, templates, kind, number, mass) end
function CTLD:AddCratesCargoNoMove(name, templates, kind, number, mass) cargo(self, name, templates, kind, number, mass) end
function CTLD:AddCTLDZone(name, kind, color, active, beacon)
	assert(type(name) == "string" and kind ~= nil)
	if kind == CTLD.CargoZoneType.SHIP then assert(STUB.units[name], "CTLD ship zone without a ship: " .. name)
	else assert(MSTUB.zoneNames[name], "CTLD zone was never created: " .. name) end
	self.zones[name] = active and true or false
end
function CTLD:ActivateZone(name, kind) assert(self.zones[name] ~= nil) self.zones[name] = true end
function CTLD:DeactivateZone(name, kind) assert(self.zones[name] ~= nil) self.zones[name] = false end
function CTLD:__Start(delay) self.started = true end
function CTLD:SetOwnSetPilotGroups(set) assert(set and set.isSet, "not a SET_GROUP") self.UserSetGroup = set return self end

-- SET_GROUP: records the filters (CTLD's own pilot set).
SET_GROUP = {}
SET_GROUP.__index = SET_GROUP
function SET_GROUP:New() return setmetatable({ isSet = true, coalitions = {}, categories = {}, prefixes = {}, started = false }, SET_GROUP) end
function SET_GROUP:FilterCoalitions(c)
	for _, v in ipairs(type(c) == "table" and c or { c }) do assert(v == "blue" or v == "red", "bad coalition " .. tostring(v)) self.coalitions[v] = true end
	return self
end
function SET_GROUP:FilterCategories(c)
	for _, v in ipairs(type(c) == "table" and c or { c }) do
		assert(v == "helicopter" or v == "plane" or v == "ground" or v == "ship" or v == "structure", "bad category " .. tostring(v))
		self.categories[v] = true
	end
	return self
end
function SET_GROUP:FilterPrefixes(p) for _, v in ipairs(type(p) == "table" and p or { p }) do self.prefixes[#self.prefixes + 1] = v end return self end
function SET_GROUP:FilterStart() self.started = true return self end

-- A few of MOOSE's warehouse item names (ENUMS.Storage.weapons: category -> name -> item).
ENUMS = ENUMS or {}
ENUMS.Storage = { weapons = {
	missiles = { AGM_114K = "weapons.missiles.AGM_114K", Vikhr_M = "weapons.missiles.Vikhr_M" },
	nurs = { HYDRA_70_M151 = "weapons.nurs.HYDRA_70_M151" },
} }

MANTIS = class()
function MANTIS:New(name, samPrefix, ewrPrefix, hq, side, dynamic, awacs)
	assert(samPrefix == "RC|SAM|" and ewrPrefix == "RC|EWR|" and (side == "blue" or side == "red"))
	assert(awacs == nil or type(awacs) == "string", "MANTIS takes one AWACS name prefix")
	local m = setmetatable({ side = side, started = false, awacs = awacs, refreshes = 0 }, MANTIS)
	-- The two dynamic sets, filled like SET_GROUP:FilterPrefixes:FilterCoalitions does.
	local function set(prefixes)
		local s = { Set = {} }
		function s:Add(name, object) self.Set[name] = object end
		function s:Remove(name) self.Set[name] = nil end
		local countryId = RC.state.countryId(side)
		for name, g in pairs(STUB.groups) do
			for _, prefix in ipairs(prefixes) do
				if string.sub(name, 1, #prefix) == prefix and g.countryId == countryId then
					s.Set[name] = { isGroup = true }
				end
			end
		end
		return s
	end
	m.SAM_Group = set({ samPrefix })
	m.EWR_Group = set({ samPrefix, ewrPrefix })
	MSTUB.mantis[side] = m
	return m
end
function MANTIS:_RefreshSAMTable() self.refreshes = self.refreshes + 1 end
function MANTIS:Start() self.started = true end

-- CSAR (rc_csar): the fields and internal calls rc_csar uses, with MOOSE's signatures
-- (Moose_.lua CSAR 1.1.39). _AddCsar spawns a one-soldier ground group as MOOSE's
-- SPAWN does; MSTUB.csarDown fires the PilotDown hook MOOSE fires 2 s later.
COORDINATE.New = COORDINATE.New or function(_, x, y, z)
	assert(type(x) == "number" and type(y) == "number" and type(z) == "number", "COORDINATE:New(x, y, z)")
	return { isCoordinate = true, x = x, y = y, z = z }
end
CSAR = class()
CSAR.AircraftType = { ["UH-1H"] = 8, ["Ka-50"] = 0 }
MSTUB.csar = {}
function CSAR:New(side, template, alias)
	assert((side == coalition.side.BLUE or side == coalition.side.RED) and type(alias) == "string")
	assert(_DATABASE.Templates.Groups[template], "CSAR template missing: " .. tostring(template))
	local c = setmetatable({ coalition = side, template = template, alias = alias, downedPilots = {}, downedpilotcounter = 1,
		inTransitGroups = {}, AircraftType = {}, started = false, spawned = 0 }, CSAR)
	for k, v in pairs(CSAR.AircraftType) do c.AircraftType[k] = v end
	MSTUB.csar[side] = c
	return c
end
function CSAR:SetOwnSetPilotGroups(set) assert(set and set.isSet, "not a SET_GROUP") self.UserSetGroup = set return self end
function CSAR:__Start(delay) self.started = true end
function CSAR:_EventHandler(event) return self end
function CSAR:_GetClosestMASH(heli) return -1 end
local function csarGroup(name)
	return {
		GetName = function() return name end,
		IsAlive = function() return STUB.groups[name] ~= nil end,
		GetCoordinate = function()
			local u = STUB.units[name .. "-1"]
			return u and { isCoordinate = true, x = u.point.x, y = 0, z = u.point.z } or nil
		end,
		Destroy = function()
			local g = Group.getByName(name)
			if g then g:destroy() end
		end,
	}
end
function CSAR:_AddCsar(side, countryId, point, typeName, unitName, playerName, freq, noMessage, description, forcedesc)
	assert(type(side) == "number" and type(countryId) == "number" and point and point.isCoordinate, "bad _AddCsar")
	self.spawned = self.spawned + 1
	local name = string.format("Pilot %d-%d#001", self.coalition, self.spawned)
	assert(coalition.addGroup(countryId, Group.Category.GROUND, { name = name, x = point.x, y = point.z, route = {}, tasks = {},
		units = { { name = name .. "-1", type = "Soldier M4", x = point.x, y = point.z, heading = 0 } } }))
	local group = csarGroup(name)
	self.downedPilots[self.downedpilotcounter] = { name = name, group = group, typename = typeName or "", alive = true,
		originalUnit = unitName or "", player = playerName or "AI MIA", desc = description or "", frequency = freq or 444000 }
	self.downedpilotcounter = self.downedpilotcounter + 1
	return group, name
end
function CSAR:_RemoveNameFromDownedPilots(name, force)
	for i, p in pairs(self.downedPilots) do
		if p.name == name then p.alive = false self.downedPilots[i] = nil end
	end
end
-- A pilot ejects and lands: MOOSE's _AddCsar, then its PilotDown hook. Returns the group name.
function MSTUB.csarDown(side, opts)
	local c = MSTUB.csar[side]
	local h = 0
	local group, name = c:_AddCsar(side, 2, COORDINATE:New(opts.x, h, opts.z), opts.type, opts.unit, opts.player, 333000, false)
	if c.OnAfterPilotDown then c:OnAfterPilotDown("Running", "PilotDown", "Running", group, 333, opts.unit, "MGRS", opts.player) end
	return name
end
-- MOOSE's _PickupUnit and _RescuePilots: the hooks they fire.
function MSTUB.csarBoard(side, heliName, groupName)
	local c = MSTUB.csar[side]
	local g = Group.getByName(groupName)
	if g then g:destroy() end
	c:_RemoveNameFromDownedPilots(groupName, true)
	if c.OnAfterBoarded then c:OnAfterBoarded("Running", "Boarded", "Running", heliName, groupName, "desc") end
end
function MSTUB.csarRescue(side, heliName, dcsUnit, n)
	local c = MSTUB.csar[side]
	local heli = { GetName = function() return heliName end, GetPlayerName = function() return dcsUnit and dcsUnit:getPlayerName() end,
		GetDCSObject = function() return dcsUnit end }
	if c.OnAfterRescued then c:OnAfterRescued("Running", "Rescued", "Running", heli, heliName, n or 1) end
end

-- AI rescue helicopters (rc_csar): coalition.addGroup with Group.Category.HELICOPTER,
-- an air start whose route lands with the DCS "Land" task. The unit starts in the air
-- (air = true); a test moves it (point) and puts it down (air = false).
local addGroupBeforeHeli = coalition.addGroup
local function checkHeliRoute(points)
	assert(type(points) == "table" and #points >= 2, "helicopter route needs a start and a landing")
	local lands = 0
	for _, p in ipairs(points) do
		assert(type(p.x) == "number" and type(p.y) == "number" and type(p.alt) == "number" and type(p.speed) == "number"
			and p.speed > 0 and (p.alt_type == "RADIO" or p.alt_type == "BARO") and type(p.type) == "string", "bad helicopter waypoint")
		for _, task in ipairs(p.task and p.task.params and p.task.params.tasks or {}) do
			if task.id == "Land" then
				assert(type(task.params.point.x) == "number" and type(task.params.point.y) == "number"
					and task.params.durationFlag == true and task.params.duration > 0, "bad Land task")
				lands = lands + 1
			end
		end
	end
	assert(lands >= 1, "helicopter route without a Land task")
end
MSTUB.helis = {}
function coalition.addGroup(countryId, category, data)
	if category ~= Group.Category.HELICOPTER then
		return addGroupBeforeHeli(countryId, category, data)
	end
	assert(type(countryId) == "number" and type(data.name) == "string" and #data.units == 1, "bad helicopter group")
	local u = data.units[1]
	assert(type(u.type) == "string" and type(u.alt) == "number" and u.alt > 0 and type(u.speed) == "number"
		and type(u.payload) == "table" and u.payload.fuel > 0, "bad helicopter unit")
	checkHeliRoute(data.route.points)
	STUB.units[u.name] = { group = data.name, alive = true, air = true, point = { x = u.x, y = u.alt, z = u.y }, type = u.type }
	STUB.groups[data.name] = { category = category, countryId = countryId, data = data, alive = true }
	MSTUB.helis[data.name] = u.name
	STUB.routes[data.name] = data.route.points
	return Group.getByName(data.name)
end

-- SPAWN / FLIGHTGROUP (rc_air ramp starts): an uncontrolled group spawned cold on a ramp,
-- then wrapped in a FLIGHTGROUP, given its mission and started.
SPAWN = { Takeoff = { Air = 1, Runway = 2, Hot = 3, Cold = 4 } }
SPAWN.__index = SPAWN
MSTUB.spawns, MSTUB.flightGroups = {}, {}
function SPAWN:NewWithAlias(template, alias)
	assert(type(template) == "string" and type(alias) == "string", "NewWithAlias(template, alias)")
	return setmetatable({ template = template, alias = alias, n = 1 }, SPAWN)
end
function SPAWN:InitUnControlled(on) self.uncontrolled = on return self end
function SPAWN:InitGrouping(n) assert(type(n) == "number" and n >= 1) self.n = n return self end
function SPAWN:SpawnAtAirbase(airbase, takeoff)
	assert(airbase and airbase.isAirbase, "SpawnAtAirbase needs an AIRBASE")
	assert(takeoff == SPAWN.Takeoff.Cold and self.uncontrolled, "ramp starts are cold and uncontrolled")
	if MSTUB.failSpawn then return nil end
	local name = self.alias .. "#001"
	local spots = (STUB.airbases[airbase.name] or {}).parking or {}
	local units = {}
	for i = 1, self.n do
		local spot = spots[i] or { vTerminalPos = { x = 0, y = 0, z = 0 } }
		local unitName = name .. "-" .. string.format("%02d", i)
		units[i] = { name = unitName, type = self.template }
		STUB.units[unitName] = { group = name, alive = true, point = { x = spot.vTerminalPos.x, y = 0, z = spot.vTerminalPos.z }, type = self.template }
	end
	STUB.groups[name] = { category = Group.Category.AIRPLANE, countryId = 0, data = { name = name, units = units }, alive = true }
	MSTUB.spawns[#MSTUB.spawns + 1] = { name = name, airbase = airbase.name, n = self.n, template = self.template }
	return { isGroup = true, name = name, GetName = function() return name end }
end
-- SPAWN:SpawnFromVec2(Vec2, MinHeight, MaxHeight, SpawnIndex) (MOOSE: SpawnFromVec3 at the
-- point): a ground group from the template's units (the test mission's CTLD drop).
function SPAWN:SpawnFromVec2(vec2, minHeight, maxHeight, index)
	assert(type(vec2) == "table" and type(vec2.x) == "number" and type(vec2.y) == "number", "SpawnFromVec2 needs a Vec2")
	local entry = _DATABASE.Templates.Groups[self.template]
	assert(entry and entry.Template and entry.Template.units, "SpawnFromVec2: template missing " .. tostring(self.template))
	if MSTUB.failSpawn then return nil end
	self.count = (self.count or 0) + 1
	local name = string.format("%s#%03d", self.alias, self.count)
	local units = {}
	for i, u in ipairs(entry.Template.units) do
		local unitName = name .. "-" .. i
		units[i] = { name = unitName, type = u.type or "Soldier M4", skill = u.skill }
		STUB.units[unitName] = { group = name, alive = true, point = { x = vec2.x + i * 5, y = 0, z = vec2.y }, type = units[i].type }
	end
	STUB.groups[name] = { category = Group.Category.GROUND, countryId = 0, data = { name = name, units = units }, alive = true }
	local g = { isGroup = true, name = name }
	function g:GetName() return self.name end
	function g:GetDCSObject() return Group.getByName(self.name) end
	return g
end
FLIGHTGROUP = {}
function FLIGHTGROUP:New(group)
	assert(group and group.isGroup and group.GetName, "FLIGHTGROUP:New takes a GROUP")
	-- (MOOSE finds both bases by airbase id, which a FOB pad can share: the wrong one here)
	local fg = { name = group:GetName(), missions = {}, home = "pad with the same id", dest = "pad with the same id" }
	function fg:GetName() return self.name end
	function fg:SetHomebase(a) assert(a and a.isAirbase) self.home = a.name return self end
	function fg:SetDestinationbase(a) assert(a and a.isAirbase) self.dest = a.name return self end
	function fg:SetDespawnAfterLanding() self.despawn = true return self end
	function fg:AddMission(m)
		assert(getmetatable(m) == AUFTRAG, "AddMission takes an AUFTRAG")
		self.missions[#self.missions + 1] = m
		m.opsGroups = { self }
		return self
	end
	function fg:StartUncontrolled(delay)
		assert(delay == nil or (type(delay) == "number" and delay >= 0))
		self.started, self.startDelay = true, delay
		return self
	end
	MSTUB.flightGroups[fg.name] = fg
	return fg
end
