-- rc_air: flies the commander's packages with MOOSE (plan.md section 8.3).
--   one AIRWING per base that has squadrons (warehouse object from the .miz),
--   one SQUADRON per Retribution squadron (late-activated templates from the .miz),
--   one AUFTRAG per flight, assigned to exactly the squadron the commander chose.
-- Target choice is the commander's; MOOSE only executes (no CHIEF/COMMANDER).
--
-- Every MOOSE call here was checked against Moose_.lua (69bb1ad): AIRWING:New,
-- AddSquadron, NewPayload, SetAirbase, SetTakeoffHot/Cold/Air, SetDespawnAfterLanding,
-- SQUADRON:New, SetGrouping, SetTakeoffType, COHORT:SetMissionRange, COHORT:SetSkill, AddMissionCapability,
-- AUFTRAG:New*, SetRequiredAssets, AssignSquadrons, AddRequiredPayload, SetDuration,
-- IsOver, IsQueued, IsRequested, GetOpsGroups, Cancel, LEGION:AddMission, OnAfterOpsOnMission.
-- None of it has run in DCS yet.
--
-- Cost: one timer every air.tickSeconds over the active packages (tens), no per-frame
-- work of its own. MOOSE's own AIRWING/FLIGHTGROUP timers are the real cost.

RC.air = {}
local A = RC.air
local D = RC.dcs
local S = RC.state

A.ready = false
A.wings = {} -- control point id -> AIRWING
A.squads = {} -- squadron id -> { moose = SQUADRON, wing = AIRWING, grouping = n, payloads = {task = payload} }
A.active = {} -- packages waiting or flying
A.capRest = {} -- "side|base id" -> time before which no new CAP goes to that station
A.groupSquadron = {} -- MOOSE ops group name -> squadron id (pruned when its package ends)
A.generation = {} -- squadron id -> how often it changed base in this mission
A.squadByMoose = {} -- MOOSE squadron name -> squadron id
A.warehousePoint = {} -- control point id -> where its warehouse object stands
A.lostUnits = {} -- unit names already counted (pruned with the group)
A.lossCause = {} -- killer type name -> aircraft of ours it shot down (telemetry)
A.nextLaunch = {} -- side -> earliest time of its next package launch
A.stats = { launched = 0, flights = 0, skipped = 0, finished = 0, lost = 0, timedOut = 0 }

local NM = 1852
local FT = 0.3048

---------------------------------------------------------------------------
-- Retribution task -> MOOSE mission types (docs/mapping-tables.md)
---------------------------------------------------------------------------

local TASK_TYPES = {
	BARCAP = { "CAP", "GCICAP", "INTERCEPT" },
	TARCAP = { "CAP", "GCICAP", "INTERCEPT" },
	SWEEP = { "CAP", "GCICAP", "INTERCEPT" },
	INTERCEPTION = { "INTERCEPT", "CAP", "GCICAP" },
	ESCORT = { "ESCORT", "CAP" },
	AEWC = { "AWACS" },
	REFUELING = { "TANKER" },
	RECOVERY = { "RECOVERYTANKER", "TANKER" },
	STRIKE = { "STRIKE", "BOMBING" },
	OCA_RUNWAY = { "BOMBRUNWAY" },
	OCA_AIRCRAFT = { "STRIKE", "BOMBING" },
	DEAD = { "BAI", "SEAD" },
	SEAD = { "SEAD" },
	SEAD_ESCORT = { "SEAD" },
	SEAD_SWEEP = { "SEAD" },
	BAI = { "BAI" },
	CAS = { "CAS", "CASENHANCED", "BAI" },
	ARMED_RECON = { "CASENHANCED", "BAI" },
	ANTISHIP = { "ANTISHIP" },
	TRANSPORT = { "LANDATCOORDINATE", "ORBIT" },
	AIR_ASSAULT = { "LANDATCOORDINATE", "ORBIT" },
}

-- Names -> AUFTRAG.Type values, dropping (and logging once) any that do not exist:
-- a nil in the list crashes AIRWING:NewPayload.
local warned = {}
local function missionTypes(task)
	local out = {}
	for _, name in ipairs(TASK_TYPES[task] or {}) do
		local value = AUFTRAG.Type[name]
		if value then
			out[#out + 1] = value
		elseif not warned[name] then
			warned[name] = true
			D.warn("air: AUFTRAG.Type." .. name .. " does not exist in this MOOSE")
		end
	end
	return out
end

local function union(lists)
	local out, seen = {}, {}
	for _, list in ipairs(lists) do
		for _, v in ipairs(list) do
			if not seen[v] then
				seen[v] = true
				out[#out + 1] = v
			end
		end
	end
	return out
end

local function templateExists(name)
	return _DATABASE and _DATABASE.Templates and _DATABASE.Templates.Groups
		and _DATABASE.Templates.Groups[name] ~= nil
end

---------------------------------------------------------------------------
-- Setup: airwings and squadrons
---------------------------------------------------------------------------

-- When a squadron has no Retribution loadout for a task, the nearest relative's.
local PAYLOAD_FAMILY = {
	SEAD_ESCORT = { "SEAD", "SEAD_SWEEP", "DEAD" }, SEAD_SWEEP = { "SEAD", "SEAD_ESCORT", "DEAD" },
	SEAD = { "SEAD_ESCORT", "SEAD_SWEEP", "DEAD" }, DEAD = { "SEAD", "BAI", "STRIKE" },
	ESCORT = { "BARCAP", "TARCAP", "SWEEP", "INTERCEPTION" }, TARCAP = { "BARCAP", "ESCORT", "SWEEP" },
	OCA_AIRCRAFT = { "STRIKE", "BAI" }, OCA_RUNWAY = { "STRIKE" }, ARMED_RECON = { "BAI", "CAS" },
	CAS = { "BAI", "ARMED_RECON" }, BAI = { "CAS", "STRIKE" }, RECOVERY = { "REFUELING" },
}

local SINGLE_SHIP = { AEWC = true, REFUELING = true, RECOVERY = true, TRANSPORT = true, AIR_ASSAULT = true }

-- MOOSE squadron name; a squadron that changed base gets a new one, because its old
-- MOOSE object stays behind in the old airwing.
local function mooseName(sq)
	local generation = A.generation[sq.id] or 0
	return (generation > 0) and (sq.src.mooseName .. "-" .. generation) or sq.src.mooseName
end

A.padSpots = {} -- FOB control point id -> helicopter spots of the pad its airwing flies from

-- MOOSE refuses a request for more asset groups than the home base has parking spots
-- (WAREHOUSE:_CheckRequestValid compares groups with GetParkingSpotsNumber, air starts
-- included). One invisible FARP pad has one spot, so a FOB flight is cut to what fits.
-- Returns the asset groups to request and the aircraft that makes.
local function requiredAssets(sq, squad, n)
	local groups = math.max(1, math.ceil(n / squad.grouping))
	local spots = A.padSpots[sq.cp]
	if spots and spots > 0 and groups > spots then
		groups = spots
	end
	return groups, math.min(n, groups * squad.grouping)
end
A.requiredAssets = requiredAssets

local function addSquadron(wing, sq)
	local primaryTemplate = sq.src.templates and sq.src.templates[sq.primaryTask]
	if not primaryTemplate or not templateExists(primaryTemplate) then
		D.warn("air: no template '" .. tostring(primaryTemplate) .. "' for " .. sq.name .. "; squadron not flying")
		return false
	end
	local grouping = SINGLE_SHIP[sq.primaryTask] and 1 or RC.config.air.grouping
	if sq.owned < grouping then
		grouping = 1
	end
	-- At a FOB every pad is its own heliport with few spots, and MOOSE scans the pad
	-- for every aircraft of an asset, air start or not (WAREHOUSE:_SpawnAssetRequest).
	-- An asset of 2 on a 1-spot pad was refused until the safety net cancelled it
	-- (overnight run: 4 flights). So an asset is never bigger than the pad's spots.
	local spots = A.padSpots[sq.cp]
	if spots and spots > 0 and grouping > spots then
		grouping = spots
	end
	local groups = math.floor(sq.owned / grouping)
	if groups < 1 then
		return false
	end
	local squadron = SQUADRON:New(primaryTemplate, groups, mooseName(sq))
	A.squadByMoose[mooseName(sq)] = sq.id
	squadron:SetGrouping(grouping)
	-- AI skill from a faction key (converter/faction_keys.py). MOOSE's COHORT:New sets
	-- every squadron to Good and spawns its assets with that, whatever the template says.
	if sq.skill then
		squadron:SetSkill(sq.skill)
	end
	-- The airwing's takeoff on the squadron too: MOOSE gives an asset that came back
	-- (despawned after landing) the squadron's own takeoff type, with no fallback to the
	-- airwing's (LEGION, "Asset returned to legion": asset.takeoffType=cohort.takeoffType).
	-- Unset, a FOB helicopter lost its air start after its first sortie and needed a
	-- parking spot on the pad; MOOSE refused it for hours (Dust To Dust log: "Request
	-- denied! Not enough free parking spots", about 700 times in 90 min).
	if wing.rcTakeoff then
		squadron:SetTakeoffType(wing.rcTakeoff)
	end
	local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
	squadron:SetMissionRange(math.floor((info.maxMissionRange or 500 * NM) / NM))

	local tasks = { sq.primaryTask }
	for _, task in ipairs(sq.autoTasks) do
		tasks[#tasks + 1] = task
	end
	local lists = {}
	for _, task in ipairs(tasks) do
		lists[#lists + 1] = missionTypes(task)
	end
	local carrierTanker = sq.primaryTask == "REFUELING" and RC.config.commander.carrierTankersRecoveryOnly
		and (S.cps[sq.cp].type == "carrier" or S.cps[sq.cp].type == "lha")
	if carrierTanker then
		lists = { missionTypes("RECOVERY") }
	end
	local capability = {}
	for _, t in ipairs(union(lists)) do
		-- SQUADRON:New adds ORBIT itself; adding it again logs "Mission capability
		-- already present" (20 times at every start). (The list holds MOOSE's values,
		-- "Orbit", not the key "ORBIT": the first version of this check missed it.)
		if t ~= AUFTRAG.Type.ORBIT then
			capability[#capability + 1] = t
		end
	end
	if #capability == 0 then
		return false -- e.g. transport squadrons: no air task of ours yet
	end
	squadron:AddMissionCapability(capability, 90)
	wing:AddSquadron(squadron)

	-- spare: aircraft the squadron owns that are not in a MOOSE asset group yet
	local entry = { moose = squadron, wing = wing, grouping = grouping, payloads = {}, sqId = sq.id,
		spare = sq.owned - groups * grouping }
	if carrierTanker then
		entry.payloads.RECOVERY = wing:NewPayload(primaryTemplate, -1, missionTypes("RECOVERY"), 90)
		A.squads[sq.id] = entry
		return true
	end
	for task, template in pairs(sq.src.templates) do
		local types = missionTypes(task)
		if #types > 0 and templateExists(template) then
			-- -1 = unlimited: weapons are not stocked until the logistics phase.
			entry.payloads[task] = wing:NewPayload(template, -1, types, (task == sq.primaryTask) and 90 or 80)
		end
	end
	-- Tasks without a Retribution loadout fly with the primary one.
	local fallbackTypes = {}
	for _, task in ipairs(tasks) do
		if not entry.payloads[task] then
			fallbackTypes[#fallbackTypes + 1] = missionTypes(task)
		end
	end
	local extra = union(fallbackTypes)
	if #extra > 0 then
		entry.fallback = wing:NewPayload(primaryTemplate, -1, extra, 50)
	end
	A.squads[sq.id] = entry
	return true
end

local AIR_TO_AIR = { BARCAP = true, TARCAP = true, SWEEP = true, ESCORT = true, INTERCEPTION = true }

-- AI options MOOSE does not set (taken from Foothold's CAP set-up): fighters never
-- go for ground targets, drop empty tanks only, and fire at a range where the
-- missile can still reach a target that turns away, not at maximum range.
-- Combat tasks that get the doctrine's ECM setting (support aircraft keep the default).
local ECM_TASKS = { BARCAP = true, TARCAP = true, SWEEP = true, ESCORT = true, INTERCEPTION = true, SEAD = true,
	SEAD_ESCORT = true, SEAD_SWEEP = true, DEAD = true, STRIKE = true, BAI = true, CAS = true, OCA_RUNWAY = true,
	OCA_AIRCRAFT = true, ANTISHIP = true, INTERDICT = true, ARMED_RECON = true }

local function setFlightOptions(groupName, task, side)
	if not (AI and AI.Option and AI.Option.Air and Group and Group.getByName) then
		return
	end
	local group = Group.getByName(groupName)
	local controller = group and group:isExist() and group:getController()
	if not controller then
		return
	end
	local id, val = AI.Option.Air.id, AI.Option.Air.val
	local function set(option, value)
		if option ~= nil and value ~= nil then
			pcall(controller.setOption, controller, option, value)
		end
	end
	-- (Bingo fuel is left to MOOSE: FLIGHTGROUP switches the DCS option off and
	-- sends the flight home itself.)
	set(id.JETT_TANKS_IF_EMPTY, true)
	-- Nobody throws its weapons away at the first missile warning: the old log
	-- showed every SEAD and BAI mission "failed" with the target untouched.
	set(id.PROHIBIT_JETT, true)
	-- How the doctrine fights (rc_personality tactics): missile attack range for
	-- air-to-air flights (Soviet school: maximum range; NATO: half way to the no-escape
	-- zone) and the jammer for combat flights.
	local tactics = side and RC.personality and RC.personality.of(side).tactics or {}
	if AIR_TO_AIR[task] then
		set(id.PROHIBIT_AG, true)
		local attack = val.MISSILE_ATTACK and (val.MISSILE_ATTACK[tactics.missileAttack or ""]
			or val.MISSILE_ATTACK.TARGET_THREAT_EST)
		set(id.MISSILE_ATTACK, attack)
	end
	if tactics.ecm and ECM_TASKS[task] then
		set(id.ECM_USING, tactics.ecm)
	end
	A.stats.optionsSet = (A.stats.optionsSet or 0) + 1
end

A.setFlightOptions = setFlightOptions -- (tests)

-- Why a flight ends or turns back (owner: "why did these helicopters turn around half
-- way to the frontline"; neither MOOSE at our log level nor the runtime said). Each
-- flight group of ours gets MOOSE user hooks (FSM OnAfter..., which MOOSE itself
-- leaves free on a FLIGHTGROUP): fuel low, out of ammunition, its mission cancelled
-- (with our reason when the runtime cancelled it: mission.rcCancelReason) or done,
-- and turning back (RTB), with the reason it had by then. One line each.
local function flightLabel(og, mission)
	local entry = mission and mission.rcEntry
	local sq = mission and mission.rcSquadron and S.squadrons[mission.rcSquadron]
	local target = entry and entry.package and entry.package.target and entry.package.target.name
	local okC, callsign = pcall(og.GetCallsignName, og)
	local okN, name = pcall(og.GetName, og)
	return string.format("%s %s%s (%s%s%s)", sq and sq.side or "?", tostring(mission and mission.rcTask or "flight"),
		target and (" -> " .. target) or "", (okC and callsign) and (tostring(callsign) .. ", ") or "",
		okN and tostring(name) or "?", sq and (", " .. tostring(sq.name) .. " from " .. S.cps[sq.cp].name) or "")
end

local function minutesSince(mission)
	local entry = mission and mission.rcEntry
	local t = entry and (entry.launchedAt or entry.at)
	return t and math.floor((D.now() - t) / 60 + 0.5) or nil
end

function A.watchFlight(og, mission)
	if type(og) ~= "table" or og.rcWatched then
		return
	end
	og.rcWatched = true
	og.rcMission = mission
	local function say(what)
		local m = minutesSince(og.rcMission)
		D.log(string.format("air: %s %s%s", flightLabel(og, og.rcMission), what,
			m and string.format(" (%d min after launch)", m) or ""))
		A.stats.flightEvents = (A.stats.flightEvents or 0) + 1
	end
	function og:OnAfterFuelLow()
		self.rcReason = "fuel low"
		say("is low on fuel")
	end
	function og:OnAfterOutOfAmmo()
		self.rcReason = "out of ammunition"
		say("is out of ammunition")
	end
	function og:OnAfterMissionCancel(_, _, _, m)
		local why = m and m.rcCancelReason
		if not why then
			-- AUFTRAG:IsReadyToCancel: past its stop time (time on station, duration).
			local okT, ended = pcall(function() return m and m.Tstop and timer.getAbsTime() >= m.Tstop end)
			why = (okT and ended) and "its time window ended" or "by MOOSE"
		end
		self.rcReason = "mission cancelled (" .. why .. ")"
		say("mission cancelled: " .. why)
	end
	function og:OnAfterMissionDone(_, _, _, m)
		self.rcReason = self.rcReason or "mission over"
		local okS, status = pcall(function() return m and m.status end)
		say("mission over" .. ((okS and status) and (" (" .. tostring(status) .. ")") or ""))
	end
	function og:OnAfterRTB(_, _, _, airbase)
		local okA, name = pcall(function() return airbase and airbase:GetName() end)
		-- A FOB pad or airfield by its base's name (rc_stats knows every pad and airfield).
		local base = okA and name and RC.stats and RC.stats.baseByName and RC.stats.baseByName[name]
		if base then
			name = base.name
		end
		local why = self.rcReason
		if not why then
			local okF, low = pcall(self.IsFuelLow, self)
			local okO, out = pcall(self.IsOutOfAmmo, self)
			why = (okF and low) and "fuel low" or (okO and out) and "out of ammunition" or "no reason given by MOOSE"
		end
		say(string.format("turns back to %s: %s", (okA and name) and tostring(name) or "base", why))
	end
end

local function onOpsGroup(opsGroup, mission)
	local cohort = opsGroup and opsGroup.cohort
	local name = cohort and cohort.name
	if not name then
		return
	end
	if mission and mission.rcTask then
		local sq = mission.rcSquadron and S.squadrons[mission.rcSquadron]
		pcall(setFlightOptions, opsGroup:GetName(), mission.rcTask, sq and sq.side)
	end
	if RC.names and mission then
		pcall(RC.names.noteMission, opsGroup:GetName(), mission) -- its job now (rc_names)
	end
	if RC.config.air.logFlightEnds ~= false then
		pcall(A.watchFlight, opsGroup, mission)
	end
	if mission then
		mission.rcGroupNames = mission.rcGroupNames or {}
		table.insert(mission.rcGroupNames, opsGroup:GetName())
	end
	local id = A.squadByMoose[name]
	if id and S.squadrons[id] then
		-- (MOOSE gives an asset the same group name at every spawn: a new sortie is not
		-- the old flight that went home.)
		local groupName = opsGroup:GetName()
		A.homebound[groupName] = nil
		for unitName in pairs(A.landedUnits) do
			if string.sub(unitName, 1, #groupName) == groupName then
				A.landedUnits[unitName] = nil
			end
		end
		A.groupSquadron[groupName] = id
		if mission and mission.rcEntry then
			local groups = mission.rcEntry.groups
			groups[#groups + 1] = opsGroup:GetName()
		end
	end
end

-- The warehouse object an airwing at `cp` is built on. MOOSE takes the airwing's
-- coalition from it, so a base that changed hands needs one of the new owner's
-- country: "<name>|<side>". The original one (from the .miz) is "<name>".
function A.warehouseName(cp)
	local name = cp.src.mooseWarehouse
	if not name or not (cp.type == "airbase" or cp.type == "fob") then
		return name
	end
	local original = cp.src.startingOwner or cp.src.owner
	return (cp.owner == original) and name or (name .. "|" .. cp.owner)
end

-- Makes sure that object exists and no other owner's does. Returns its name and
-- true if it was created just now (MOOSE learns of it one frame later).
function A.ensureWarehouse(cp)
	local wanted = A.warehouseName(cp)
	local base = cp.src.mooseWarehouse
	if not wanted or not (cp.type == "airbase" or cp.type == "fob") then
		return wanted, false
	end
	for _, name in ipairs({ base, base .. "|blue", base .. "|red" }) do
		local ok, static = pcall(StaticObject.getByName, name)
		if ok and static and static:isExist() then
			local point = static:getPoint()
			if point then
				A.warehousePoint[cp.id] = { x = point.x, y = point.z }
			end
			if name ~= wanted then
				pcall(static.destroy, static)
			end
		end
	end
	if D.staticExists(wanted) then
		return wanted, false
	end
	local countryId = S.countryId(cp.owner)
	if not countryId then
		return nil, false
	end
	local at = A.warehousePoint[cp.id] or { x = cp.pos.x + 350, y = cp.pos.y + 350 }
	local made = D.addStatic(countryId, {
		name = wanted, type = "Warehouse", category = "Warehouses", shape_name = "sklad",
		x = at.x, y = at.y, heading = 0,
	})
	return made and wanted or nil, made
end

-- The airwing of one base with every squadron of its owner that is based there.
-- Returns the wing (or nil) and the number of squadrons added now.
function A.makeWing(cp)
	local based = {}
	for _, sq in ipairs(S.squadronList) do
		if sq.cp == cp.id and sq.side == cp.owner and sq.owned > 0 and not A.squads[sq.id] then
			based[#based + 1] = sq
		end
	end
	local warehouse = A.warehouseName(cp)
	if not warehouse or #based == 0 then
		return A.wings[cp.id], 0
	end
	local wing = A.wings[cp.id]
	local isNew = wing == nil
	if isNew then
		local ok, made = D.try("AIRWING " .. cp.name, AIRWING.New, AIRWING, warehouse, "RC AW " .. cp.name .. " " .. cp.owner)
		if not (ok and made) then
			D.warn("air: no AIRWING at " .. cp.name .. " (warehouse object '" .. warehouse .. "' not found)")
			return nil, 0
		end
		wing = made
		local fob = cp.type == "fob"
		local airbaseName = cp.airbaseName
		if fob and not airbaseName then
			-- Every pad is its own DCS heliport: fly from the one with the most spots
			-- (a FARP has 4, a single or invisible pad 1).
			local best = -1
			for _, pad in ipairs(cp.helipads or {}) do
				local airbase = pad.rcName and AIRBASE:FindByName(pad.rcName)
				if airbase then
					local okN, n = pcall(airbase.GetParkingSpotsNumber, airbase, AIRBASE.TerminalType.HelicopterUsable)
					n = okN and tonumber(n) or 0
					if n > best then
						best, airbaseName = n, pad.rcName
					end
				end
			end
			if best >= 0 then
				A.padSpots[cp.id] = best
			end
		end
		if airbaseName then
			local airbase = AIRBASE:FindByName(airbaseName)
			if airbase then
				wing:SetAirbase(airbase)
			end
		end
		local takeoff = fob and RC.config.air.fobTakeoff or RC.config.air.takeoff
		wing.rcTakeoff = (takeoff == "cold" or takeoff == "air") and takeoff or "hot" -- (addSquadron)
		if takeoff == "cold" then
			wing:SetTakeoffCold()
		elseif takeoff == "air" then
			wing:SetTakeoffAir()
		else
			wing:SetTakeoffHot()
		end
		wing:SetDespawnAfterLanding(true)
	end
	local added = 0
	for _, sq in ipairs(based) do
		local okSq, did = D.try("SQUADRON " .. sq.name, addSquadron, wing, sq)
		if okSq and did then
			added = added + 1
		end
	end
	if isNew and added > 0 then
		-- Readable flight names (rc_names): the assets about to be spawned for a
		-- mission are named for it before the warehouse spawns them.
		function wing:OnBeforeMissionRequest(_, _, _, mission, assets)
			if RC.names then
				local okName, message = pcall(RC.names.nameAssets, mission, assets)
				if not okName then
					D.err("air: flight names: " .. tostring(message))
				end
			end
			return true
		end
		function wing:OnAfterOpsOnMission(_, _, _, opsGroup, mission)
			local okHook, message = pcall(onOpsGroup, opsGroup, mission)
			if not okHook then
				D.err("air: ops-on-mission hook: " .. tostring(message))
			end
		end
		wing:Start()
		A.wings[cp.id] = wing
	end
	return A.wings[cp.id], added
end

function A.setup()
	if not (AIRWING and SQUADRON and AUFTRAG and AIRBASE and COORDINATE and ZONE_RADIUS) then
		D.warn("air: MOOSE is not loaded; packages are planned but nothing flies")
		return false
	end
	local wings, squadrons = 0, 0
	for _, cp in ipairs(S.cpList) do
		local _, added = A.makeWing(cp)
		if added > 0 then
			wings = wings + 1
			squadrons = squadrons + added
		end
	end
	A.ready = wings > 0
	D.log("air: " .. wings .. " airwings, " .. squadrons .. " squadrons ready")
	return A.ready
end

---------------------------------------------------------------------------
-- Building one AUFTRAG per flight
---------------------------------------------------------------------------

local function coordinate(pos)
	return COORDINATE:NewFromVec2({ x = pos.x, y = pos.y })
end

local function zoneAround(name, pos, radius)
	return ZONE_RADIUS:New(name, { x = pos.x, y = pos.y }, radius, true)
end

local lastTarget = nil -- { name = , static = bool } or { scenery = unit id }: what the mission being built aims at

-- MOOSE AUFTRAG:NewLANDATCOORDINATE (Moose_.lua 90514-90515) calls SetMissionSpeed and
-- SetMissionAltitude on `self`, which is the AUFTRAG class there, not the new mission:
-- every later mission that sets neither inherited 150 kn and 1000 ft through the class
-- (Dec 1 review: intercepts and escorts after the first helicopter airlift). The class
-- fields are taken off again; a mission that needs them carries its own.
local function clearClassLeaks()
	if not AUFTRAG then
		return
	end
	if rawget(AUFTRAG, "missionSpeed") ~= nil then
		rawset(AUFTRAG, "missionSpeed", nil)
	end
	if rawget(AUFTRAG, "missionAltitude") ~= nil then
		rawset(AUFTRAG, "missionAltitude", nil)
	end
end
A.clearClassLeaks = clearClassLeaks

-- MOOSE bug guard. AUFTRAG.enrouteTasks is a field of the class and AUFTRAG:New never
-- gives a mission its own table, so every mission's enroute task ("engage aircraft
-- in this CAP zone", "engage ships", ...) lands in one shared list, and every
-- flight that starts any mission gets all of them: strikers and SEAD flights left
-- their route to fight in the first CAP's zone. Each mission gets its own list.
local function clearSharedEnroute()
	clearClassLeaks()
	local shared = AUFTRAG and rawget(AUFTRAG, "enrouteTasks")
	if type(shared) == "table" then
		for k in pairs(shared) do
			shared[k] = nil
		end
	end
	return shared
end


local function ownEnroute(mission)
	local shared = AUFTRAG and rawget(AUFTRAG, "enrouteTasks")
	if type(shared) ~= "table" or rawget(mission, "enrouteTasks") ~= nil then
		return
	end
	local own = {}
	for _, task in ipairs(shared) do
		own[#own + 1] = task
	end
	mission.enrouteTasks = own
	clearSharedEnroute()
end
A.ownEnroute = ownEnroute

-- An anti-radiation attack starts close enough for the radar to be emitting.
local function seadApproach(mission, target, sq)
	local base = S.cps[sq.cp]
	if not (base and mission.SetMissionWaypointCoord) then
		return mission
	end
	local cfg = RC.config.air
	local dx, dy = base.pos.x - target.pos.x, base.pos.y - target.pos.y
	local d = math.sqrt(dx * dx + dy * dy)
	if d > 1000 then
		local out = math.min(cfg.seadIngress, d * 0.6)
		local p = { x = target.pos.x + dx / d * out, y = target.pos.y + dy / d * out }
		pcall(mission.SetMissionWaypointCoord, mission, COORDINATE:NewFromVec2({ x = p.x, y = p.y }))
		mission.rcIngress = p
	end
	if CONTROLLABLE and CONTROLLABLE.EnRouteTaskEngageTargetsInZone and type(mission.enrouteTasks) == "table" then
		table.insert(mission.enrouteTasks, CONTROLLABLE.EnRouteTaskEngageTargetsInZone(nil,
			{ x = target.pos.x, y = target.pos.y }, cfg.seadEngageRadius, { "Air Defence" }, 0))
	end
	return mission
end

-- First living DCS object of an objective, as a MOOSE wrapper; nil if none is found.
-- A strike (`wantStatic`) on a site whose living buildings are all map buildings
-- (Retribution scenery targets) aims at the first one's own spot: the building has no
-- DCS name to find, and the objective's centre can be 100 m from any of them.
local function objectiveTarget(objective, wantStatic)
	local scenery = nil
	for _, group in ipairs(objective.groups) do
		for _, unit in ipairs(group.units) do
			if wantStatic and not scenery and unit.alive and unit.kind == "scenery" then
				scenery = unit
			end
			if unit.alive and unit.name then
				if unit.kind == "static" then
					local static = STATIC:FindByName(unit.name, false)
					if static then
						lastTarget = { name = unit.name, static = true }
						return static
					end
				elseif not wantStatic then
					local name = group.name
					local found = GROUP:FindByName(name)
					if found then
						lastTarget = { name = name, static = false }
						return found
					end
					found = GROUP:FindByName(name .. "|S")
					if found then
						lastTarget = { name = name .. "|S", static = false }
						return found
					end
				end
			end
		end
	end
	if scenery then
		local p = S.sceneryTargetPoint(scenery)
		if p and COORDINATE then
			lastTarget = { scenery = scenery.id }
			return COORDINATE:NewFromVec2({ x = p.x, y = p.y })
		end
	end
	return nil
end
A.objectiveTarget = objectiveTarget

local function altitudeFeet(sq)
	local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
	return math.floor((info.cruiseAltitude or 6000) / FT)
end

-- Anti-radiation missiles in a squadron's loadout for `task` (0 if none or unknown).
local function armCount(sq, task)
	local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
	local payload = info.payloads and info.payloads[task]
	return payload and payload.arm or 0
end

-- The squadron's loadout with the most anti-radiation missiles: MOOSE payload and
-- count; nil, 0 when it has none.
local ARM_ORDER = { "SEAD", "SEAD_ESCORT", "SEAD_SWEEP", "DEAD" }
local function armPayload(sq, squad)
	local best, bestN = nil, 0
	for _, task in ipairs(ARM_ORDER) do
		local n = armCount(sq, task)
		if squad.payloads[task] and n > bestN then
			best, bestN = squad.payloads[task], n
		end
	end
	return best, bestN
end
A.armPayload = armPayload

-- A radar SAM that out-ranges short-range weapons: go for it with ARMs first.
local function standoffSite(target)
	local site = target.kind == "objective" and S.objectives[target.id] or nil
	return site ~= nil and (site.kind == "sam" or site.kind == "ewr")
		and S.threatRange(site) >= RC.config.air.armStandoffRange
end

-- A CAP station for a base: out toward the nearest enemy base (give or take), flown
-- as a racetrack across the threat axis, so fighters patrol their side's airspace
-- instead of circling the airfield. Different every time it is planned.
local function capStation(pos, side)
	local cfg = RC.config.air
	local station, heading, leg = RC.frontline.patrolTrack(pos, side)
	if station then
		return station, heading, leg
	end
	local enemy, best = nil, math.huge
	for _, cp in ipairs(S.cpList) do
		if cp.owner ~= side and cp.owner ~= "neutral" and cp.type ~= "offmap" then
			local d = RC.theater.distance(pos, cp.pos)
			if d < best then
				enemy, best = cp, d
			end
		end
	end
	local bearing = enemy and math.atan2(enemy.pos.y - pos.y, enemy.pos.x - pos.x) or 0
	bearing = bearing + (math.random() * 2 - 1) * math.rad(cfg.capBearingSpread)
	local out = cfg.capStationDistance[1] + math.random() * (cfg.capStationDistance[2] - cfg.capStationDistance[1])
	if enemy then
		out = math.min(out, best * 0.45) -- never past the middle ground
	end
	local station = { x = pos.x + math.cos(bearing) * out, y = pos.y + math.sin(bearing) * out }
	local heading = (math.deg(bearing) + 90) % 360
	local leg = cfg.capLegNm[1] + math.random() * (cfg.capLegNm[2] - cfg.capLegNm[1])
	return station, heading, leg
end

-- Stations for tankers and AEW&C (owner, after the Golan Heights run: the tanker
-- orbited over the front, from the friendly base nearest the enemy on a fixed
-- eastbound racetrack). Retribution moves these orbits back out of the threat
-- zones; here the station is searched for in rings around the base the planner
-- picked: both ends of the racetrack must be in own territory (nearest base is
-- own), clear of every live enemy radar SAM by its range plus a margin, of enemy
-- bases and of the front line. A station under a friendly long-range SAM is
-- preferred; one that is not gets its package's fighters as a HAVCAP (rc_commander).
-- Returns { pos, heading (deg), legNm, covered, threat (pos) } or nil.
A.stationCache = {}

local SUPPORT_KIND = { AEWC = "awacs", REFUELING = "tanker" }

local function supportThreats(side)
	local enemy = RC.theater.enemy(side)
	local sams, bases, front, ownSams, ownBases = {}, {}, {}, {}, {}
	for _, objective in ipairs(S.objectiveList) do
		local range = S.threatRange(objective)
		if range > 0 and objective.src.task ~= "AAA" and (objective.owner == enemy or objective.owner == side)
			and (S.unitCounts(objective)) > 0 then
			local list = (objective.owner == enemy) and sams or ownSams
			list[#list + 1] = { pos = objective.pos, range = range }
		end
	end
	for _, cp in ipairs(S.cpList) do
		if cp.type ~= "offmap" and cp.owner ~= "neutral" then
			local list = (cp.owner == side) and ownBases or bases
			list[#list + 1] = cp.pos
		end
	end
	for _, cp in ipairs(RC.theater.cpsOf(side)) do
		for _, other in ipairs(RC.theater.frontEnemies(cp)) do
			local ok, p = pcall(RC.ground.linePosition, cp, other)
			front[#front + 1] = ok and p or { x = (cp.pos.x + other.pos.x) / 2, y = (cp.pos.y + other.pos.y) / 2 }
		end
	end
	return sams, bases, front, ownSams, ownBases
end

-- `forward` (AEW&C only; owner: at least one AEW&C within 100 NM of the front, with
-- an escort): both ends of the racetrack must also be within support.awacs.maxFrontNm
-- of the front line (of an enemy base where there is no front). Without such a
-- station the nearest safe one is used and the log says so. station.forward is
-- true when the limit was met.
function A.supportStation(side, anchor, task, forward)
	local kind = SUPPORT_KIND[task]
	local cfg = RC.config.air.support
	if not (kind and cfg and cfg.enabled) then
		return nil
	end
	local maxFront = forward and task == "AEWC" and cfg[kind].maxFrontNm and cfg[kind].maxFrontNm * 1852 or nil
	local key = string.format("%s|%s|%.0f|%.0f%s", side, task, anchor.x, anchor.y, maxFront and "|forward" or "")
	local cached = A.stationCache[key]
	if cached and D.now() - cached.at < cfg.cacheSeconds then
		return cached.station
	end
	local k = cfg[kind]
	local T = RC.theater
	local sams, bases, front, ownSams, ownBases = supportThreats(side)
	-- The search stays inside the theater: the box around every base, plus a margin.
	local minX, maxX, minY, maxY = math.huge, -math.huge, math.huge, -math.huge
	for _, list in ipairs({ bases, ownBases }) do
		for _, p in ipairs(list) do
			minX, maxX = math.min(minX, p.x), math.max(maxX, p.x)
			minY, maxY = math.min(minY, p.y), math.max(maxY, p.y)
		end
	end
	local margin = cfg.theaterMargin
	local function nearest(p, list)
		local best, at = math.huge, nil
		for _, q in ipairs(list) do
			local d = T.distance(p, q.pos or q)
			if d < best then
				best, at = d, q.pos or q
			end
		end
		return best, at
	end
	local frontRef = (#front > 0) and front or bases
	local function safe(p, limit)
		if p.x < minX - margin or p.x > maxX + margin or p.y < minY - margin or p.y > maxY + margin then
			return false
		end
		local own = nearest(p, ownBases)
		local theirs = nearest(p, bases)
		if theirs <= own or theirs < k.baseStandoff then
			return false
		end
		if nearest(p, front) < k.frontStandoff then
			return false
		end
		if limit and nearest(p, frontRef) > limit then
			return false
		end
		for _, sam in ipairs(sams) do
			if T.distance(p, sam.pos) < sam.range + k.samMargin then
				return false
			end
		end
		return true
	end
	local legM = k.legNm * 1852
	local function search(limit)
		local best, bestScore = nil, math.huge
		local r = 0
		while r <= cfg.searchRadius do
			local bearings = (r == 0) and 1 or cfg.searchBearings
			for i = 0, bearings - 1 do
				local b = 2 * math.pi * i / bearings
				local p = { x = anchor.x + math.cos(b) * r, y = anchor.y + math.sin(b) * r }
				-- The racetrack runs across the threat axis (along the front).
				local _, threat = nearest(p, (#front > 0) and front or bases)
				threat = threat or bases[1]
				if threat then
					local axis = math.atan2(threat.y - p.y, threat.x - p.x)
					for _, turn in ipairs({ math.pi / 2, -math.pi / 2 }) do
						local h = axis + turn
						local tail = { x = p.x + math.cos(h) * legM, y = p.y + math.sin(h) * legM }
						if safe(p, limit) and safe(tail, limit) then
							local mid = { x = (p.x + tail.x) / 2, y = (p.y + tail.y) / 2 }
							local covered = false
							for _, sam in ipairs(ownSams) do
								if sam.range >= cfg.coverMinRange and T.distance(mid, sam.pos) <= sam.range * cfg.coverShare then
									covered = true
									break
								end
							end
							local score = r - (covered and cfg.coverBonus or 0)
							if score < bestScore then
								bestScore = score
								best = { pos = p, heading = math.deg(h) % 360, legNm = k.legNm, covered = covered,
									threat = threat, mid = mid, from = r }
							end
						end
					end
				end
			end
			-- The nearest ring with a station decides, unless SAM cover a little farther out wins.
			if best and (best.covered or r >= best.from + cfg.coverBonus) then
				break
			end
			r = r + cfg.searchStep
		end
		return best
	end
	local best = search(maxFront)
	if best and maxFront then
		best.forward = true
	elseif maxFront then
		best = search(nil)
		if best and D.now() - (A.stationNote[key] or -1e9) >= 1800 then
			A.stationNote[key] = D.now()
			D.warn(string.format("air: no safe AEW&C station for %s within %.0f NM of the front; it orbits %.0f km from its base",
				side, maxFront / 1852, best.from / 1000))
		end
	end
	if not best and D.now() - (A.stationNote[key] or -1e9) >= 1800 then
		A.stationNote[key] = D.now()
		D.warn(string.format("air: no safe %s station for %s within %.0f km; it orbits at its base", kind, side, cfg.searchRadius / 1000))
	end
	A.stationCache[key] = { at = D.now(), station = best }
	return best
end
A.stationNote = {}

-- A HAVCAP for a support station: a CAP racetrack between it and the threat.
local function havcapStation(station)
	local cfg = RC.config.air.support
	local axis = math.atan2(station.threat.y - station.mid.y, station.threat.x - station.mid.x)
	local p = { x = station.pos.x + math.cos(axis) * cfg.havcapAhead, y = station.pos.y + math.sin(axis) * cfg.havcapAhead }
	return p, station.heading, station.legNm
end

-- Reactions (ENUMS.ROE / ENUMS.ROT). ROE 2 = open fire on what the mission names
-- only; weapons free (0, 1) made flights chase targets across the map. ROT 2 =
-- evade incoming fire. Support aircraft (AEW&C, tankers): return fire, and avoid
-- threats altogether (ROT 3).
local function setReactions(mission, support)
	if mission.SetROE then
		pcall(mission.SetROE, mission, support and 3 or RC.config.air.roe)
	end
	if mission.SetROT then
		pcall(mission.SetROT, mission, support and 3 or 2)
	end
	return mission
end

-- rc_support builds a tanker mission of its own when a player moves a tanker.
function A.supportReactions(mission)
	return setReactions(mission, true)
end

-- Returns an AUFTRAG or nil (with a reason) for one flight of a package.
local function buildMission(package, flight, sq)
	local task, target = flight.task, package.target
	local alt = altitudeFeet(sq)
	-- Heavy bombers attack from high (the side's personality bombers.attackFt): above
	-- short-range SAMs and guns, which a bomber raid may fly over (rc_commander
	-- packageTask). MOOSE's strike default is 2,000 ft.
	local bt = RC.personality.of(package.side).bombers or {}
	local strikeAlt = nil
	if RC.commander.isHeavyBomber(S.data.unitTypes.aircraft[sq.aircraft]) and bt.attackFt then
		strikeAlt = math.max(alt, bt.attackFt)
		alt = strikeAlt
	end
	local settings = S.meta.settings
	if task == "BARCAP" or task == "TARCAP" or task == "SWEEP" then
		local station, heading, leg = capStation(target.pos, package.side)
		-- Lone-player guard: a station whose reach would put a second patrol on a lone
		-- enemy player is moved along the front (a few tries; else the farthest one).
		if RC.gci and RC.gci.stationCrowds and RC.gci.stationCrowds(package.side, station, flight.n or 2, package) then
			for _ = 1, 6 do
				local s2, h2, l2 = capStation(target.pos, package.side)
				station, heading, leg = s2, h2, l2
				if not RC.gci.stationCrowds(package.side, s2, flight.n or 2, package) then
					A.stats.loneStationMoved = (A.stats.loneStationMoved or 0) + 1
					break
				end
			end
		end
		local band = RC.config.air.capAltitudeFt
		local capAlt = math.max(band[1], math.min(band[2], alt))
		local mission = AUFTRAG:NewCAP(zoneAround("RC CAP " .. target.name, station, RC.config.air.capRadius),
			capAlt, RC.config.air.capSpeedKias, coordinate(station), heading, leg, { "Air" })
		mission:SetDuration(settings.desired_barcap_mission_duration or 3600)
		mission.rcCapStation = station
		return mission
	elseif task == "AEWC" or task == "REFUELING" then
		-- A tanker station a player set by map mark (rc_support) wins over the AI's.
		local pin = task == "REFUELING" and RC.support and RC.support.pinFor(package.side, target.id)
		local station = (not pin) and A.supportStation(package.side, target.pos, task, target.forward) or nil
		local pos, heading, leg = target.pos, 90, 40
		if pin then
			pos, heading, leg, alt = pin.pos, pin.heading, pin.leg, pin.altFt or alt
		elseif station then
			pos, heading, leg = station.pos, station.heading, station.legNm
		end
		local mission
		if task == "AEWC" then
			mission = AUFTRAG:NewAWACS(coordinate(pos), RC.config.air.awacsAltitudeFt, nil, heading, leg)
			mission:SetDuration(settings.desired_awacs_mission_duration or 7200)
			mission.rcDuration = settings.desired_awacs_mission_duration or 7200
			mission.rcStation = { pos = pos, heading = heading, leg = leg, altFt = RC.config.air.awacsAltitudeFt }
		else
			mission = AUFTRAG:NewTANKER(coordinate(pos), alt, nil, heading, leg)
			mission:SetDuration(settings.desired_tanker_on_station_time or 3600)
			mission.rcDuration = settings.desired_tanker_on_station_time or 3600
			mission.rcStation = { pos = pos, heading = heading, leg = leg, altFt = alt, pinnedBy = pin and pin.by or nil }
		end
		if pin then
			D.log(string.format("air: %s tanker for %s on the station %s set (heading %03.0f, %.0f NM)", package.side,
				tostring(target.name), tostring(pin.by), heading, leg))
		end
		if station then
			D.log(string.format("air: %s %s station %.0f km from %s, heading %03.0f, %s%s", package.side,
				task == "AEWC" and "AEW&C" or "tanker", station.from / 1000, target.name or "its base", station.heading,
				station.forward and "escorted (HAVCAP)" or station.covered and "under friendly SAM cover"
					or "with fighter cover (HAVCAP) if the package has it",
				station.forward and string.format(", within %.0f NM of the front", RC.config.air.support.awacs.maxFrontNm) or ""))
		end
		return mission
	elseif task == "RECOVERY" then
		local carrier = UNIT:FindByName(S.cps[target.id].src.mooseWarehouse or "")
		if not carrier then
			return nil, "carrier unit not found"
		end
		return AUFTRAG:NewRECOVERYTANKER(carrier)
	elseif task == "OCA_RUNWAY" then
		local cp = S.cps[target.id]
		local airbase = cp and cp.airbaseName and AIRBASE:FindByName(cp.airbaseName)
		if not airbase then
			return nil, "airbase not found"
		end
		return AUFTRAG:NewBOMBRUNWAY(airbase, alt)
	elseif task == "OCA_AIRCRAFT" then
		-- A parked aircraft there (rc_parked), else the base itself.
		local aim = RC.parked and RC.parked.strikeTarget and RC.parked.strikeTarget(target.id)
		return AUFTRAG:NewSTRIKE(aim or coordinate(target.pos))
	elseif task == "SEAD_ESCORT" or task == "SEAD_SWEEP" or task == "SEAD" then
		-- Against a SAM site: SEAD on the site itself (anti-radiation weapons on its
		-- radars). Otherwise: suppress whatever radiates around the target.
		local site = target.kind == "objective" and S.objectives[target.id] or nil
		if site and (site.kind == "sam" or site.kind == "ewr") then
			local group = objectiveTarget(site)
			if group then
				return seadApproach(AUFTRAG:NewSEAD(group), target, sq)
			end
		end
		return AUFTRAG:NewSEADInZone(zoneAround("RC SEAD " .. target.name, target.pos, RC.config.air.seadRadius), nil, nil, 1800)
	elseif task == "CAS" or task == "ARMED_RECON" then
		return AUFTRAG:NewCASENHANCED(zoneAround("RC CAS " .. target.name, target.pos, RC.config.air.casRadius))
	elseif task == "ESCORT" then
		-- With a tanker or AEW&C: a HAVCAP, a CAP racetrack between its station and the threat.
		local station = SUPPORT_KIND[package.task] and A.supportStation(package.side, target.pos, package.task, target.forward)
		if station then
			local pos, heading, leg = havcapStation(station)
			local band = RC.config.air.capAltitudeFt
			local mission = AUFTRAG:NewCAP(zoneAround("RC HAVCAP " .. target.name, pos, RC.config.air.capRadius),
				math.max(band[1], math.min(band[2], alt)), RC.config.air.capSpeedKias, coordinate(pos), heading, leg, { "Air" })
			mission:SetDuration((package.task == "AEWC") and (settings.desired_awacs_mission_duration or 7200)
				or (settings.desired_tanker_on_station_time or 3600))
			return mission
		end
		-- Fighter cover over the target area; a true escort needs the escorted group
		-- to be alive first (follow-up: AUFTRAG:NewESCORT from a poll).
		local mission = AUFTRAG:NewCAP(zoneAround("RC TARCAP " .. target.name, target.pos, RC.config.air.capRadius),
			math.min(alt, RC.config.air.capAltitudeFt[2]), RC.config.air.capSpeedKias, nil, nil, nil, { "Air" })
		mission:SetDuration(1800)
		return mission
	end
	if target.kind == "convoy" or target.kind == "group" or target.kind == "ship" then
		-- A convoy, a motorpool's vehicles (AttackMotorpools: BAI, STRIKE as fallback), or
		-- cargo ships at sea (PlanAntiShipping: ANTISHIP on the moving group).
		if task == "STRIKE" then
			return AUFTRAG:NewSTRIKE(coordinate(target.pos), strikeAlt)
		end
		local group = GROUP:FindByName(target.id)
		if not group then
			return nil, "target group is gone"
		end
		if task == "ANTISHIP" then
			return AUFTRAG:NewANTISHIP(group)
		end
		return AUFTRAG:NewBAI(group)
	end
	-- Attacks on an objective
	local objective = target.kind == "objective" and S.objectives[target.id] or nil
	if not objective then
		return nil, "no objective for " .. task
	end
	if task == "STRIKE" then
		return AUFTRAG:NewSTRIKE(objectiveTarget(objective, true) or coordinate(objective.pos), strikeAlt)
	elseif task == "DEAD" or task == "BAI" then
		local group = objectiveTarget(objective)
		if not group then
			return nil, "target group not alive"
		end
		if task == "DEAD" and flight.arm then
			-- anti-radiation missiles on the radars, from altitude
			return seadApproach(AUFTRAG:NewSEAD(group), target, sq)
		end
		return AUFTRAG:NewBAI(group)
	elseif task == "ANTISHIP" then
		local group = objectiveTarget(objective)
		if not group then
			return nil, "target ship not alive"
		end
		return AUFTRAG:NewANTISHIP(group)
	end
	return nil, "no MOOSE mission for task " .. tostring(task)
end

---------------------------------------------------------------------------
-- Launching and tracking packages
---------------------------------------------------------------------------

local function commit(sq, n)
	sq.committed = (sq.committed or 0) + n
	if RC.parked and RC.parked.fit then
		D.try("parked fit", RC.parked.fit, sq) -- its parked statics step aside now
	end
end

-- Finished missions leave their airwing's queue (owner: the campaign got laggier as
-- it ran). MOOSE's LEGION:CheckMissionQueue means to drop a mission 30 min after it
-- is over but only sets a local variable to nil, so every airwing's queue grows all
-- session and is sorted and walked at each status tick. A mission is taken out with
-- LEGION:RemoveMission once it has been over for retireSeconds (a stuck one after an
-- hour). A.retired: { mission, wing, at }.
A.retired = {}

local function retire(entry)
	for i, mission in ipairs(entry.missions or {}) do
		local sq = (mission.rcSquadron and S.squadrons[mission.rcSquadron])
			or (entry.committed[i] and entry.committed[i].sq)
		local squad = sq and A.squads[sq.id]
		if squad and squad.wing and squad.wing.RemoveMission and not mission.rcRetired and not mission.rcDirect then
			mission.rcRetired = true
			A.retired[#A.retired + 1] = { mission = mission, wing = squad.wing, at = D.now() }
		end
	end
end

-- A finished mission's flight groups that are gone from DCS but were never stopped
-- by MOOSE (a group that lands and returns to its airwing, or dies, is stopped by
-- MOOSE itself) still hold their event handlers and timers. Overnight run: MOOSE's
-- event handlers grew from 507 to 855 in 6 campaign hours while flight groups stayed
-- about 20. OPSGROUP:Stop unhooks its events and stops its timers. A group still in
-- DCS is left alone.
function A.stopGoneGroups(mission)
	local ok, groups = pcall(mission.GetOpsGroups, mission)
	if not (ok and type(groups) == "table") then
		return 0
	end
	local stopped = 0
	for _, og in pairs(groups) do
		local okS, isStopped = pcall(og.IsStopped, og)
		local okE, exists = pcall(og.IsExist, og)
		if okS and not isStopped and okE and not exists and og.__Stop then
			if pcall(og.__Stop, og, 1) then
				stopped = stopped + 1
			end
		end
	end
	A.stats.groupsStopped = (A.stats.groupsStopped or 0) + stopped
	return stopped
end

-- A finished mission's MOOSE TARGET (AUFTRAG.engageTarget: one per mission, made
-- by TARGET:New for its zone, coordinate or group) runs a status timer every 30 s
-- while it is "alive" and handles the Dead, UnitLost and RemoveUnit events; nothing
-- stops it when the mission ends (Dust To Dust: TARGET objects holding handlers grew
-- from 13 to 35 in 50 minutes, MOOSE schedulers from 107 to 129). TARGET:Stop ends
-- its status loop (onafterStatus only goes on while IsAlive); its handlers are
-- removed with UnHandleEvent.
function A.stopTarget(mission)
	local target = mission and rawget(mission, "engageTarget")
	if type(target) ~= "table" or not target.Stop or rawget(target, "rcStopped") then
		return false
	end
	target.rcStopped = true
	pcall(target.Stop, target)
	if target.UnHandleEvent and EVENTS then
		for _, event in ipairs({ EVENTS.Dead, EVENTS.UnitLost, EVENTS.RemoveUnit }) do
			if event then
				pcall(target.UnHandleEvent, target, event)
			end
		end
	end
	A.stats.targetsStopped = (A.stats.targetsStopped or 0) + 1
	return true
end

function A.purgeRetired(now)
	now = now or D.now()
	local wait = RC.config.air.retireSeconds or 60
	local keep = {}
	for _, r in ipairs(A.retired) do
		local ok, over = pcall(r.mission.IsOver, r.mission)
		if (ok and over and now - r.at >= wait) or now - r.at > 3600 then
			A.stopGoneGroups(r.mission)
			A.stopTarget(r.mission)
			pcall(r.wing.RemoveMission, r.wing, r.mission)
			A.stats.missionsRemoved = (A.stats.missionsRemoved or 0) + 1
		else
			keep[#keep + 1] = r
		end
	end
	A.retired = keep
end

-- Air starts near players (air.airStartNearPlayers, off by default; research P5): a
-- flight from an airfield with a player within radiusNm starts in the air above it
-- instead of taxiing among the players. MOOSE fixes an asset's takeoff type when the
-- asset is made (LEGION:onafterNewAsset: the squadron's, else the airwing's) and when
-- it comes back (the squadron's), and WAREHOUSE reads asset.takeoffType at the request
-- (air start: no parking check) and at the spawn. So the squadron's type is switched
-- (SQUADRON:SetTakeoffType) together with its assets in stock (COHORT.assets). Switched
-- back at a later launch with no player near. Airfields only: FOBs start in the air.
function A.setStart(squad)
	local cfg = RC.config.air.airStartNearPlayers
	if not (cfg and cfg.enabled) or not squad or not squad.wing or not squad.wing.rcTakeoff
		or squad.wing.rcTakeoff == "air" then
		return nil
	end
	local sq = squad.sqId and S.squadrons[squad.sqId]
	local base = sq and S.cps[sq.cp]
	if not base or base.type ~= "airbase" then
		return nil
	end
	local want = squad.wing.rcTakeoff
	local r = (cfg.radiusNm or 10) * NM
	for _, p in ipairs(RC.world.playerPoints and RC.world.playerPoints() or {}) do
		local dx, dy = p.x - base.pos.x, p.y - base.pos.y
		if dx * dx + dy * dy <= r * r then
			want = "air"
			break
		end
	end
	if (squad.rcStart or squad.wing.rcTakeoff) ~= want then
		squad.moose:SetTakeoffType(want)
		local types = COORDINATE and COORDINATE.WaypointType
		local value = types and ((want == "air" and types.TurningPoint) or (want == "cold" and types.TakeOffParking)
			or types.TakeOffParkingHot)
		local switched = 0
		if value then
			for _, asset in ipairs(squad.moose.assets or {}) do
				if not asset.spawned then
					asset.takeoffType = value
					switched = switched + 1
				end
			end
		end
		A.stats.airStartSwitches = (A.stats.airStartSwitches or 0) + 1
		D.log(string.format("air: %s at %s takes off %s (%s; %d aircraft groups in stock)", sq.name, base.name, want,
			want == "air" and "a player is near the airfield" or "no player near any more", switched))
	end
	squad.rcStart = want
	return want
end

-- FOB pads, the safety net behind addSquadron's takeoff fix. When MOOSE cannot find
-- a free spot on a pad (taken by a parked or landed helicopter), WAREHOUSE refuses the
-- request and tries again at every warehouse status, scanning the pad's parking each
-- time (WAREHOUSE:_FindParkingForAssets). A pad flight still queued or requested
-- (AUFTRAG:IsQueued/IsRequested for its airwing) padStuckSeconds after its start time
-- is cancelled: AUFTRAG:onafterCancel calls a queued or requested mission done at once
-- and LEGION:onafterMissionCancel deletes its request. Its pad then takes no new flight
-- for padRestSeconds, so the commander's next pass does not queue the same refusal.
A.padRest = {} -- control point id -> mission time until which its pad takes no new flight

function A.padResting(sq)
	local untilAt = sq and A.padRest[sq.cp]
	return untilAt ~= nil and D.now() < untilAt
end

function A.checkPad(entry, now)
	local cfg = RC.config.air
	local limit = cfg.padStuckSeconds or 0
	if limit <= 0 then
		return 0
	end
	local cancelled = 0
	for i, mission in ipairs(entry.missions) do
		local sq = (mission.rcSquadron and S.squadrons[mission.rcSquadron])
			or (entry.committed[i] and entry.committed[i].sq)
		local squad = sq and A.squads[sq.id]
		-- A flight MOOSE has spawned is never recalled here: MOOSE can still call its
		-- mission "requested" for the airwing while it flies (Dust To Dust: a Mi-24 air
		-- assault was cancelled 5 min after take-off and turned back halfway).
		local okG, spawnedGroups = pcall(mission.GetOpsGroups, mission)
		local spawned = (mission.rcGroupNames and #mission.rcGroupNames > 0)
			or (okG and type(spawnedGroups) == "table" and next(spawnedGroups) ~= nil)
		if squad and squad.wing and A.padSpots[sq.cp] and not mission.rcPadCancelled and not spawned
			and now - (entry.launchedAt or now) - (mission.rcDelay or 0) >= limit then
			local okQ, queued = pcall(mission.IsQueued, mission, squad.wing)
			local okR, requested = pcall(mission.IsRequested, mission, squad.wing)
			if (okQ and queued) or (okR and requested) then
				mission.rcPadCancelled = true
				mission.rcCancelReason = "no free spot on its pad"
				pcall(mission.Cancel, mission)
				A.padRest[sq.cp] = now + (cfg.padRestSeconds or 0)
				A.stats.padCancelled = (A.stats.padCancelled or 0) + 1
				cancelled = cancelled + 1
				D.log(string.format("air: %s %s from %s cancelled: MOOSE found no free spot on its pad for %d min; the pad rests %d min",
					sq.side, tostring(entry.package.task), S.cps[sq.cp].name, math.floor(limit / 60),
					math.floor((cfg.padRestSeconds or 0) / 60)))
			end
		end
	end
	return cancelled
end

-- A flight group's link to its squadron goes, with its loss bookkeeping.
local function forgetGroup(name)
	A.groupSquadron[name] = nil
	A.homebound[name] = nil
	for unitName in pairs(A.lostUnits) do
		if string.sub(unitName, 1, #name) == name then
			A.lostUnits[unitName] = nil
			A.killCause[unitName], A.lossNoted[unitName] = nil, nil
		end
	end
	for unitName in pairs(A.landedUnits) do
		if string.sub(unitName, 1, #name) == name then
			A.landedUnits[unitName] = nil
		end
	end
end

-- Flights whose mission is over but which still fly home (Dec 1 review: MOOSE calls a
-- mission over when the flight turns for home, and a flight shot down on the way back
-- was never taken off its squadron). They keep their squadron link until the group is
-- gone from DCS (landed and returned to its airwing by MOOSE), or for homeboundSeconds.
A.homebound = {} -- group name -> mission time it was released
A.landedUnits = {} -- unit name -> true: landed since its last takeoff (a removal is no loss)

function A.sweepHomebound(now)
	now = now or D.now()
	local limit = RC.config.air.homeboundSeconds or 14400
	for name, at in pairs(A.homebound) do
		if now - at > limit or not D.groupExists(name) then
			forgetGroup(name)
		end
	end
end

-- S_EVENT_LAND / S_EVENT_TAKEOFF of an aircraft (rc_events). A unit of ours that has
-- landed and is then removed (MOOSE returns it to its airwing; DCS may report that as
-- UNIT_LOST) is not a loss.
function A.unitLanded(unitName, landed)
	local groupName = unitName and string.match(unitName, "^(.*)%-%d+$")
	if not (groupName and A.groupSquadron[groupName]) then
		return false
	end
	A.landedUnits[unitName] = landed and true or nil
	return true
end

local function release(entry)
	if A.rampRelease then
		A.rampRelease(entry)
	end
	retire(entry)
	for _, c in ipairs(entry.committed) do
		c.sq.committed = math.max(0, (c.sq.committed or 0) - c.n)
	end
	entry.committed = {}
	local now = D.now()
	for _, name in ipairs(entry.groups) do
		if A.groupSquadron[name] and D.groupExists(name) then
			A.homebound[name] = now -- still in the air or taxiing home: losses still count
		else
			forgetGroup(name)
		end
	end
	entry.groups = {}
end

local ARM_TASK = { SEAD = true, SEAD_ESCORT = true, SEAD_SWEEP = true }
local ATTACK_TASK = { DEAD = true, BAI = true, CAS = true, STRIKE = true, OCA_RUNWAY = true, OCA_AIRCRAFT = true,
	ARMED_RECON = true, ANTISHIP = true }
local NO_SPEED = { AEWC = true, REFUELING = true, RECOVERY = true, BARCAP = true, TARCAP = true, SWEEP = true,
	ESCORT = true }

-- Decides each flight's loadout before anything is built: anti-radiation tasks fly
-- the squadron's loadout with the most ARMs, and so does a DEAD flight against a
-- stand-off radar SAM. Returns true if any flight of the package carries ARMs.
local function chooseLoadouts(package)
	local standoff = standoffSite(package.target)
	local anyArm = false
	for _, flight in ipairs(package.flights) do
		local sq = S.squadrons[flight.squadron]
		local squad = sq and A.squads[sq.id]
		flight.arm, flight.payload = nil, nil
		if squad then
			if ARM_TASK[flight.task] or (flight.task == "DEAD" and standoff) then
				local payload, n = armPayload(sq, squad)
				if payload then
					flight.payload, flight.arm = payload, n
					anyArm = true
				end
			end
			if not flight.payload then
				local payload = squad.payloads[flight.task]
				for _, relative in ipairs(PAYLOAD_FAMILY[flight.task] or {}) do
					payload = payload or squad.payloads[relative]
				end
				flight.payload = payload or squad.fallback
			end
		end
	end
	return anyArm
end

-- Takeoffs per airfield (owner, after the opening traffic jams): the start delay a
-- flight of `groups` asset groups from `sq`'s base needs so that flights from one
-- airfield or ship leave air.takeoffGap seconds apart per group. `delay`: the delay
-- it has already (strikers behind the ARM carriers). Helicopters, FOBs and air
-- starts are not spaced.
A.nextTakeoff = {} -- base id -> mission time the next group may start
local function takeoffDelay(sq, groups, delay)
	local gap = RC.config.air.takeoffGap or 0
	local base = S.cps[sq.cp]
	local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
	if gap <= 0 or not base or info.helicopter or base.type == "fob" or RC.config.air.takeoff == "air" then
		return delay
	end
	local now = D.now()
	local start = math.max(now + delay, A.nextTakeoff[sq.cp] or 0)
	A.nextTakeoff[sq.cp] = start + gap * math.max(1, groups or 1)
	if start - now > delay + 0.5 then
		A.stats.spacedTakeoffs = (A.stats.spacedTakeoffs or 0) + 1
	end
	return start - now
end

-- Builds the MOOSE mission of one flight (nil, reason when it cannot be built).
local function prepare(package, flight, sq)
	lastTarget = nil
	clearSharedEnroute()
	local ok, mission, reason = pcall(buildMission, package, flight, sq)
	if not (ok and mission) then
		return nil, ok and reason or mission
	end
	ownEnroute(mission)
	mission.rcTarget = lastTarget
	mission.rcTask = flight.task
	mission.rcSquadron = sq.id
	if RC.support and (flight.task == "AEWC" or flight.task == "REFUELING" or flight.task == "RECOVERY") then
		pcall(RC.support.equip, mission, sq) -- TACAN and radio (rc_support)
	end
	setReactions(mission, flight.task == "AEWC" or flight.task == "REFUELING" or flight.task == "RECOVERY")
	local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
	if not NO_SPEED[flight.task] and not info.helicopter and mission.SetMissionSpeed then
		pcall(mission.SetMissionSpeed, mission, RC.config.air.cruiseKnots)
	end
	return mission
end

-- Hands one flight's mission to its airwing, `delay` seconds from now.
local function addToWing(entry, flight, sq, squad, mission, delay)
	local groups, flown = requiredAssets(sq, squad, flight.n)
	if flown < flight.n then
		D.log(string.format("air: %s %s from %s cut to %d aircraft (%d parking spots on its pad)",
			sq.side, flight.task, S.cps[sq.cp].name, flown, A.padSpots[sq.cp] or 0))
	end
	delay = takeoffDelay(sq, groups, delay or 0)
	if delay > 0 and mission.SetTime then
		pcall(mission.SetTime, mission, math.floor(delay + 0.5))
	end
	mission.rcDelay = delay -- (A.checkPad: not stuck before its start time)
	local payload = flight.payload
	local okAdd, message = pcall(function()
		mission:SetRequiredAssets(groups)
		mission:AssignSquadrons({ squad.moose })
		if payload then
			mission:AddRequiredPayload(payload)
		end
		mission.rcEntry = entry
		A.setStart(squad) -- (air.airStartNearPlayers)
		squad.wing:AddMission(mission)
	end)
	if okAdd then
		entry.missions[#entry.missions + 1] = mission
		entry.committed[#entry.committed + 1] = { sq = sq, n = flown }
		commit(sq, flown)
		RC.logistics.sortie(sq, flown, flight.task)
		A.stats.flights = A.stats.flights + 1
		return true
	end
	A.stats.skipped = A.stats.skipped + 1
	D.err("air: " .. flight.task .. " for " .. entry.package.target.name .. ": " .. tostring(message))
	return false
end

-- Real escorts (owner, after the Syria North run). The ingress point of an attack
-- package: on the line from the primary flight's base to the target, escorts.ingressNm
-- out from the target (at most 60 % of the way). Attack flights fly through it
-- (AUFTRAG:SetMissionIngressCoord); the fighter escort follows them up to it.
local function ingressPoint(package)
	local cfg = RC.config.air.escorts
	local first = package.flights and package.flights[1]
	local base = first and S.cps[first.base]
	local t = package.target and package.target.pos
	if not (cfg and cfg.enabled and base and t) then
		return nil
	end
	local dx, dy = base.pos.x - t.x, base.pos.y - t.y
	local d = math.sqrt(dx * dx + dy * dy)
	if d < 5000 then
		return nil
	end
	local out = math.min(cfg.ingressNm * NM, d * 0.6)
	return { x = t.x + dx / d * out, y = t.y + dy / d * out }
end
A.ingressPoint = ingressPoint

---------------------------------------------------------------------------
-- Ramp starts (owner 2026-11-29, "hybrid: next flight only"). A queued attack
-- package's flights from an airfield are spawned cold and uncontrolled on the ramp
-- air.rampStart.leadMinutes before they launch (MOOSE SPAWN:InitUnControlled +
-- SpawnAtAirbase, from the squadron's template for that task, so with its loadout).
-- They stand there as real aircraft players can bomb (a loss counts for the squadron
-- like any other, A.unitLost). At launch each is wrapped in a FLIGHTGROUP
-- (FLIGHTGROUP:New), given its AUFTRAG (OPSGROUP:AddMission) and started
-- (FLIGHTGROUP:StartUncontrolled); it lands at its home field and despawns there
-- (SetHomebase, SetDestinationbase, SetDespawnAfterLanding). These flights skip the AIRWING; the
-- squadron's aircraft are committed from the spawn on. A flight that could not spawn,
-- or whose aircraft were all destroyed on the ramp, launches through the airwing as
-- before. Only a few groups per side at a time (maxGroupsPerSide), only where the
-- field keeps keepFreeSpots parking spots free for players. The parked statics
-- (rc_parked) of the squadron step aside: it removes them when more aircraft are
-- committed than remain on the ground. MOOSE calls checked in Moose_.lua (SPAWN
-- :20737 NewWithAlias, :21032 InitGrouping, :21469 SpawnAtAirbase, :22015
-- InitUnControlled; FLIGHTGROUP :103730 New, :103909 SetHomebase, :103975
-- SetDespawnAfterLanding, :104075 StartUncontrolled; OPSGROUP :113231 AddMission).
-- Not run in DCS.
---------------------------------------------------------------------------

A.ramp = {} -- group name -> { entry, flight, sq }
A.rampSerial = 0

local function rampCfg()
	return RC.config.air.rampStart or {}
end

local function rampGroupsOf(side)
	local n = 0
	for _, r in pairs(A.ramp) do
		if r.sq.side == side and not r.launched then
			n = n + 1
		end
	end
	return n
end

local function airfieldOf(cp)
	return cp and (cp.airbaseName or cp.name)
end

local function freeSpots(cp)
	local ok, ab = pcall(Airbase.getByName, airfieldOf(cp))
	if not (ok and ab and ab.getParking) then
		return 0
	end
	local okP, spots = pcall(ab.getParking, ab, true)
	return (okP and type(spots) == "table") and #spots or 0
end

-- The flights of `entry` that may start on the ramp.
function A.rampFlights(entry)
	local c = rampCfg()
	local out = {}
	if not c.enabled or RC.config.air.takeoff == "air" or SUPPORT_KIND[entry.package.task] then
		return out
	end
	for _, flight in ipairs(entry.package.flights or {}) do
		local sq = S.squadrons[flight.squadron]
		local cp = sq and S.cps[sq.cp]
		local info = sq and S.data.unitTypes.aircraft[sq.aircraft] or {}
		local template = sq and sq.src.templates and sq.src.templates[flight.task]
		if sq and cp and cp.type == "airbase" and cp.owner == sq.side and not info.helicopter and template
			and (ATTACK_TASK[flight.task] or ARM_TASK[flight.task]) and not flight.escort and not flight.onThreat
			and flight.task ~= "ESCORT" and A.squads[sq.id] and not A.padResting(sq) then
			out[#out + 1] = { flight = flight, sq = sq, cp = cp, template = template }
		end
	end
	return out
end

-- Spawns `entry`'s ramp flights (A.tick, leadMinutes before launch). Returns how many.
function A.rampSpawn(entry)
	local c = rampCfg()
	entry.rampTried = true
	if not (SPAWN and SPAWN.NewWithAlias and AIRBASE and AIRBASE.FindByName) then
		return 0
	end
	local spawned = 0
	for _, r in ipairs(A.rampFlights(entry)) do
		local flight, sq, cp = r.flight, r.sq, r.cp
		if rampGroupsOf(sq.side) < (c.maxGroupsPerSide or 0) and sq.owned - (sq.committed or 0) >= flight.n
			and freeSpots(cp) >= flight.n + (c.keepFreeSpots or 0) then
			A.rampSerial = A.rampSerial + 1
			local alias = RC.names and RC.names.rampAlias(sq.side, A.rampSerial, entry, flight.task)
				or string.format("RC|RAMP|%s|%d", sq.side, A.rampSerial)
			local ok, group = pcall(function()
				return SPAWN:NewWithAlias(r.template, alias):InitUnControlled(true):InitGrouping(flight.n)
					:SpawnAtAirbase(AIRBASE:FindByName(airfieldOf(cp)), SPAWN.Takeoff.Cold)
			end)
			local name = ok and group and group.GetName and group:GetName()
			if name then
				flight.ramp = name
				commit(sq, flight.n)
				entry.committed[#entry.committed + 1] = { sq = sq, n = flight.n }
				entry.groups[#entry.groups + 1] = name
				A.groupSquadron[name] = sq.id
				A.ramp[name] = { entry = entry, flight = flight, sq = sq, group = group }
				spawned = spawned + 1
				A.stats.rampSpawned = (A.stats.rampSpawned or 0) + 1
				D.log(string.format("air: %s %s %s on the ramp at %s, cold (%d %s), launch in %d min", sq.side, flight.task,
					tostring(entry.package.target.name), cp.name, flight.n, tostring(sq.dcsType or sq.aircraft),
					math.max(0, math.floor((entry.at - D.now()) / 60 + 0.5))))
			else
				A.stats.rampFailed = (A.stats.rampFailed or 0) + 1
				D.debug("air: ramp start failed for " .. tostring(sq.name) .. ": " .. tostring(group))
			end
		end
	end
	if spawned > 0 and RC.parked and RC.parked.tick then
		D.try("parked step aside", RC.parked.tick) -- its statics make room
	end
	return spawned
end

-- Aircraft of a ramp group still standing.
local function rampAlive(name)
	local ok, group = pcall(Group.getByName, name)
	if not (ok and group and group:isExist()) then
		return 0
	end
	local n = 0
	for _, unit in ipairs(group:getUnits() or {}) do
		if unit:isExist() and (not unit.getLife or unit:getLife() > 0) then
			n = n + 1
		end
	end
	return n
end

-- Takes a ramp group that never launched away (its package was dropped).
local function rampRemove(name)
	local r = A.ramp[name]
	A.ramp[name] = nil
	if r and r.flight then
		r.flight.ramp = nil
	end
	local ok, group = pcall(Group.getByName, name)
	if ok and group and group:isExist() then
		pcall(group.destroy, group)
	end
end

-- Starts a ramp flight on its mission. Returns true, or false to launch it through
-- the airwing instead (its ramp group is then gone and its commitment given back).
function A.rampLaunch(entry, flight, sq, mission, delay)
	local name = flight.ramp
	local r = name and A.ramp[name]
	local alive = name and rampAlive(name) or 0
	if not r or alive == 0 then
		if name then
			rampRemove(name)
			for i, c in ipairs(entry.committed) do
				if c.sq == sq and c.n == flight.n then
					sq.committed = math.max(0, (sq.committed or 0) - c.n)
					table.remove(entry.committed, i)
					break
				end
			end
			A.stats.rampLostOnGround = (A.stats.rampLostOnGround or 0) + 1
		end
		return false
	end
	local ok, message = pcall(function()
		local fg = FLIGHTGROUP:New(r.group)
		local home = AIRBASE:FindByName(airfieldOf(S.cps[sq.cp]))
		-- Both bases: FLIGHTGROUP:New looks its field up by id, and a FOB pad can have the
		-- same id. With only the home base put right, F-104Gs were sent to land on a FOB's
		-- helicopter pad and DCS crashed (The Ramtha Line, 2026-12-30).
		if home then
			fg:SetHomebase(home)
			fg:SetDestinationbase(home)
		end
		if fg.SetDespawnAfterLanding then
			fg:SetDespawnAfterLanding()
		end
		mission.rcEntry = entry
		mission.rcDirect = true
		mission.rcGroupNames = { name }
		fg:AddMission(mission)
		pcall(setFlightOptions, name, flight.task, sq.side)
		if RC.config.air.logFlightEnds ~= false then
			pcall(A.watchFlight, fg, mission)
		end
		delay = takeoffDelay(sq, 1, delay or 0)
		fg:StartUncontrolled(delay > 0 and math.floor(delay + 0.5) or nil)
	end)
	if not ok then
		D.err("air: ramp launch of " .. name .. ": " .. tostring(message))
		return false
	end
	r.launched = true
	entry.missions[#entry.missions + 1] = mission
	-- The aircraft lost on the ramp are already off the squadron (A.unitLost).
	RC.logistics.sortie(sq, alive, flight.task)
	A.stats.flights = A.stats.flights + 1
	A.stats.rampLaunched = (A.stats.rampLaunched or 0) + 1
	return true
end

-- An entry released (over, timed out, or dropped before launch): its ramp groups go.
local function rampRelease(entry)
	for name, r in pairs(A.ramp) do
		if r.entry == entry then
			if r.launched then
				A.ramp[name] = nil -- MOOSE despawns it on landing
			else
				rampRemove(name)
			end
		end
	end
end
A.rampRelease = rampRelease

local function launch(entry)
	local package = entry.package
	local anyArm = chooseLoadouts(package)
	local escorts = RC.config.air.escorts
	entry.ingress = not SUPPORT_KIND[package.task] and ingressPoint(package) or nil
	for _, flight in ipairs(package.flights) do
		local sq = S.squadrons[flight.squadron]
		local squad = sq and A.squads[sq.id]
		local onRamp = flight.ramp ~= nil
		if onRamp then
			-- Committed at the spawn: launched below with its mission (A.rampLaunch); if
			-- its aircraft are gone it falls back to the airwing like any other flight.
			local mission = prepare(package, flight, sq)
			local delay = (anyArm and not flight.arm and ATTACK_TASK[flight.task]) and RC.config.air.strikerDelay or 0
			if mission and entry.ingress and ATTACK_TASK[flight.task] and mission.SetMissionIngressCoord then
				pcall(mission.SetMissionIngressCoord, mission, coordinate(entry.ingress), altitudeFeet(sq))
				mission.rcIngress = entry.ingress
			end
			if not (mission and A.rampLaunch(entry, flight, sq, mission, delay)) then
				if mission and squad and sq.owned - (sq.committed or 0) >= flight.n then
					local fallback = prepare(package, flight, sq)
					if fallback then
						addToWing(entry, flight, sq, squad, fallback, delay)
					end
				else
					A.stats.skipped = A.stats.skipped + 1
				end
			end
		elseif not squad or sq.owned - (sq.committed or 0) < flight.n or A.padResting(sq) then
			A.stats.skipped = A.stats.skipped + 1
		elseif flight.task == "ESCORT" and escorts and escorts.enabled and not SUPPORT_KIND[package.task] then
			-- A real escort: it takes off once the flight it escorts is up (A.escortTick).
			entry.followers = entry.followers or {}
			entry.followers[#entry.followers + 1] = flight
		elseif flight.onThreat then
			-- CAP on demand: an AEW&C or tanker escort waits on the ground until enemy
			-- fighters come near its station (A.releaseHeld, from the tick).
			entry.held = entry.held or {}
			entry.held[#entry.held + 1] = flight
			A.stats.heldEscorts = (A.stats.heldEscorts or 0) + 1
		else
			local mission, reason = prepare(package, flight, sq)
			if mission then
				-- The flights with anti-radiation missiles go first; everything that
				-- has to get close to the target follows once they are on their way.
				local delay = 0
				if anyArm and not flight.arm and ATTACK_TASK[flight.task] then
					delay = RC.config.air.strikerDelay
					mission.rcBehindArms = true
					A.stats.delayed = (A.stats.delayed or 0) + 1
				end
				if flight.arm then
					A.stats.armFlights = (A.stats.armFlights or 0) + 1
				end
				if entry.ingress and ATTACK_TASK[flight.task] and mission.SetMissionIngressCoord then
					pcall(mission.SetMissionIngressCoord, mission, coordinate(entry.ingress), altitudeFeet(sq))
					mission.rcIngress = entry.ingress
				end
				addToWing(entry, flight, sq, squad, mission, delay)
			else
				A.stats.skipped = A.stats.skipped + 1
				D.debug("air: " .. flight.task .. " -> " .. package.target.name .. " skipped: " .. tostring(reason))
				if flight.escort == nil then
					break -- no primary flight: the escorts stay home too
				end
			end
		end
	end
	entry.launched = true
	entry.launchedAt = D.now()
	if #entry.missions > 0 then
		A.stats.launched = A.stats.launched + 1
		if RC.commander.noteSortie then
			RC.commander.noteSortie(package.side, package.target) -- loss memory
		end
	end
end

-- Real escorts. 1) A package's fighter escort takes off when the first flight of
-- the package is up, as a MOOSE escort (AUFTRAG:NewESCORT) on that group. 2) When
-- the escorted group is within escorts.handoverNm of the ingress point, each escort
-- group gets a CAP on the ingress point (escorts.holdMinutes; it covers the way out
-- too) and the escort mission is cancelled: the ingress point is its last station.
local function groupLead(name)
	local ok, group = pcall(Group.getByName, name)
	if ok and group and group:isExist() then
		local units = group:getUnits()
		local p = units and units[1] and units[1]:getPoint()
		if p then
			return { x = p.x, y = p.z }
		end
	end
	return nil
end

local function holdAtIngress(entry, mission)
	local cfg = RC.config.air.escorts
	local package = entry.package
	local at, t = entry.ingress, package.target.pos
	local heading = math.deg(math.atan2(t.y - at.y, t.x - at.x)) % 360
	local band = RC.config.air.capAltitudeFt
	local held = 0
	for _, og in ipairs(mission.GetOpsGroups and mission:GetOpsGroups() or {}) do
		local ok, cap = pcall(function()
			local m = AUFTRAG:NewCAP(zoneAround("RC ESCORT HOLD " .. package.target.name, at, RC.config.air.capRadius),
				band[1], RC.config.air.capSpeedKias, coordinate(at), heading, cfg.holdLegNm, { "Air" })
			m:SetDuration(cfg.holdMinutes * 60)
			return m
		end)
		if ok and cap and og.AddMission then
			pcall(setReactions, cap, false)
			cap.rcTask, cap.rcSquadron = "ESCORT", mission.rcSquadron
			og:AddMission(cap)
			entry.missions[#entry.missions + 1] = cap
			held = held + 1
		end
	end
	mission.rcHolding = true
	if held > 0 then
		mission.rcCancelReason = "holding at the ingress point"
		pcall(mission.Cancel, mission)
		A.stats.escortHolds = (A.stats.escortHolds or 0) + 1
		D.log(string.format("air: %s escort of %s -> %s holds at the ingress point (%d min)", package.side, package.task,
			package.target.name, cfg.holdMinutes))
	end
end

function A.escortTick(entry)
	local cfg = RC.config.air.escorts
	local package = entry.package
	if entry.followers and #entry.followers > 0 then
		local primary = entry.missions[1]
		local name = primary and primary.rcGroupNames and primary.rcGroupNames[1]
		if name and D.groupExists(name) then
			local okG, group = pcall(GROUP.FindByName, GROUP, name)
			local joined = 0
			for _, flight in ipairs(entry.followers) do
				local sq = S.squadrons[flight.squadron]
				local squad = sq and A.squads[sq.id]
				if okG and group and squad and sq.owned - (sq.committed or 0) >= flight.n then
					clearSharedEnroute()
					local ok, mission = pcall(AUFTRAG.NewESCORT, AUFTRAG, group, { x = -150, y = 150, z = 300 }, cfg.engageNm, { "Air" })
					if ok and mission then
						ownEnroute(mission)
						mission.rcTask, mission.rcSquadron, mission.rcEscortOf = "ESCORT", sq.id, name
						setReactions(mission, false)
						if addToWing(entry, flight, sq, squad, mission, 0) then
							entry.escorts = entry.escorts or {}
							entry.escorts[#entry.escorts + 1] = mission
							joined = joined + 1
							A.stats.escortsFlown = (A.stats.escortsFlown or 0) + 1
						end
					end
				end
			end
			entry.followers = nil
			if joined > 0 then
				D.log(string.format("air: %s escort (%d flights) takes off with %s -> %s", package.side, joined,
					package.task, package.target.name))
			end
		elseif D.now() - (entry.launchedAt or D.now()) > cfg.waitSeconds then
			entry.followers = nil -- the escorted flight never came up
		end
	end
	if entry.ingress then
		for _, mission in ipairs(entry.escorts or {}) do
			if not mission.rcHolding then
				local p = groupLead(mission.rcEscortOf)
				if p and RC.theater.distance(p, entry.ingress) <= cfg.handoverNm * NM then
					holdAtIngress(entry, mission)
				end
			end
		end
	end
end

-- CAP on demand: the held escorts of a flying AEW&C or tanker take off once enemy
-- fighters are within cap.escortThreatNm of its station. Returns how many left.
function A.releaseHeld(entry)
	if not entry.held or #entry.held == 0 or #entry.missions == 0 then
		return 0
	end
	local package = entry.package
	local cfg = RC.config.commander.cap or {}
	local station = A.supportStation(package.side, package.target.pos, package.task, package.target.forward)
	local at = station and station.pos or package.target.pos
	local fighters = RC.commander.enemyFightersNear(package.side, at, cfg.escortThreatNm or 100)
	if fighters == 0 then
		return 0
	end
	local keep, sent = {}, 0
	for _, flight in ipairs(entry.held) do
		local sq = S.squadrons[flight.squadron]
		local squad = sq and A.squads[sq.id]
		local mission = squad and sq.owned - (sq.committed or 0) >= flight.n and prepare(package, flight, sq)
		if mission and addToWing(entry, flight, sq, squad, mission, 0) then
			flight.released = true
			sent = sent + 1
			A.stats.releasedEscorts = (A.stats.releasedEscorts or 0) + 1
		else
			keep[#keep + 1] = flight -- no aircraft free just now: tried again next tick
		end
	end
	entry.held = keep
	if sent > 0 then
		D.log(string.format("air: %s %s escort takes off: %d enemy fighters within %d NM of the station",
			package.side, package.task, fighters, cfg.escortThreatNm or 100))
	end
	return sent
end

-- The thing a package was sent against no longer exists (MOOSE raises an error
-- when a flight plans its route to a target without a position).
local function targetGone(entry)
	-- The very group or building a flight was sent against is gone, even if other
	-- parts of the objective still stand.
	for _, mission in ipairs(entry.missions) do
		local aim = mission.rcTarget
		if aim then
			if aim.scenery then
				local unit = S.unitById[aim.scenery]
				if not (unit and unit.alive) then
					return true -- the map building it was sent against is down
				end
			elseif aim.static and not D.staticExists(aim.name) then
				return true
			elseif not aim.static and not D.groupExists(aim.name) then
				return true
			end
		end
	end
	local target = entry.package.target
	if target.kind == "objective" then
		local objective = S.objectives[target.id]
		return objective ~= nil and (S.unitCounts(objective)) == 0
	elseif target.kind == "convoy" or target.kind == "group" or target.kind == "ship" then
		return not D.groupExists(target.id)
	elseif target.kind == "player" then
		local ok, unit = pcall(Unit.getByName, target.unit)
		local exists = ok and unit and unit:isExist()
		return not exists or (unit.getPlayerName and unit:getPlayerName() ~= target.player)
	end
	return false
end
A.targetGone = targetGone

-- AbortNonViableMissions (plan 11, fix-plan B2): why a queued package should not fly
-- any more, or nil. Its base has run out of fuel (or ammunition) for a flight, or a
-- live SAM that was not there at planning time now covers its way in. Checked every
-- air.abortCheckSeconds per package; the target-dead cancel is targetGone.
function A.nonViable(entry, now)
	if (entry.viableAt or 0) > now then
		return nil
	end
	entry.viableAt = now + (RC.config.air.abortCheckSeconds or 60)
	local package = entry.package
	for _, flight in ipairs(package.flights) do
		local sq = S.squadrons[flight.squadron]
		if sq and not flight.ramp and not RC.logistics.canFly(sq, flight.n, flight.task) then
			return "its base " .. tostring(S.cps[sq.cp] and S.cps[sq.cp].name) .. " has no fuel or ammunition left for it"
		end
	end
	local blockers = RC.commander.newRouteBlockers and RC.commander.newRouteBlockers(package) or {}
	if #blockers > 0 then
		return "a live air defence now covers its route (" .. tostring(blockers[1].name) .. ")"
	end
	return nil
end

-- Ends the entry's missions that still run, with the reason for the log.
local function cancelMissions(entry, why)
	for _, mission in ipairs(entry.missions) do
		local ok, over = pcall(mission.IsOver, mission)
		if not (ok and over) then
			mission.rcCancelReason = why
			pcall(mission.Cancel, mission)
		end
	end
end

local function isOver(entry)
	for _, mission in ipairs(entry.missions) do
		local ok, over = pcall(mission.IsOver, mission)
		if ok and not over then
			return false
		end
	end
	return true
end

function A.tick()
	local now = D.now()
	D.try("air retire", A.purgeRetired, now)
	D.try("air homebound", A.sweepHomebound, now)
	D.try("air scaling", A.updateScaling, now) -- (time-gated: scaling.checkSeconds)
	D.try("air basing", A.manageBasing) -- (time-gated: air.basing.checkSeconds)
	local keep = {}
	for _, entry in ipairs(A.active) do
		if entry.launched and not entry.cancelled then
			D.try("air pad", A.checkPad, entry, now) -- (a cancelled flight is over by the next tick)
		end
		if not entry.launched then
			local side = entry.package.side
			local lead = (rampCfg().leadMinutes or 0) * 60
			if not entry.rampTried and lead > 0 and now >= entry.at - lead and not targetGone(entry) then
				D.try("ramp start", A.rampSpawn, entry)
			end
			local abort = nil
			if not targetGone(entry) then
				local ok, why = pcall(A.nonViable, entry, now)
				if not ok then
					D.err("air: viability check failed: " .. tostring(why))
				else
					abort = why
				end
			end
			if targetGone(entry) then
				entry.launched, entry.launchedAt = true, now -- never launch at a dead target
			elseif abort then
				-- Released next tick (no missions: over at once); the commander plans again.
				entry.launched, entry.launchedAt, entry.aborted = true, now, abort
				A.stats.aborted = (A.stats.aborted or 0) + 1
				D.log(string.format("air: %s %s -> %s cancelled before launch: %s", side, tostring(entry.package.task),
					tostring(entry.package.target.name), abort))
				RC.commander.requestPlan(side)
			elseif now >= entry.at and RC.ops and not RC.ops.gateOpen(entry, now) then
				-- Held until its SEAD and CAP fly (rc_ops gate, doctrines with operations.gate).
				entry.at = now + RC.config.operations.gateCheckSeconds
			elseif now >= entry.at and now >= (A.nextLaunch[side] or 0) and not A.loneRecheck(entry, now) then
				-- (held: A.loneRecheck moved entry.at on)
			elseif now >= entry.at and now >= (A.nextLaunch[side] or 0) then
				local opening = now < RC.config.air.openingSeconds
				A.nextLaunch[side] = now + (opening and RC.config.air.openingSpacing or RC.config.air.launchSpacing)
				local ok, message = pcall(launch, entry)
				if not ok then
					D.err("air: launch failed: " .. tostring(message))
					entry.launched, entry.launchedAt = true, now
				end
			end
			keep[#keep + 1] = entry
		elseif entry.airlift and not entry.delivered and (not isOver(entry) or (entry.unload and A.transportUnit(entry)))
			and now - entry.launchedAt <= RC.config.air.packageTimeout then
			if entry.unload then
				D.try("airlift unload", A.unloadTick, entry, now)
			else
				A.checkAirlift(entry)
			end
			keep[#keep + 1] = entry
		elseif entry.airlift and entry.delivered and (entry.unload or (entry.heli and RC.config.air.airlift.despawnHelicopters))
			and not entry.despawnCancelled and (entry.unload or not isOver(entry)) then
			D.try("airlift despawn", A.despawnAirlift, entry, now)
			keep[#keep + 1] = entry
		elseif targetGone(entry) and not entry.cancelled then
			entry.cancelled = true
			for _, mission in ipairs(entry.missions) do
				mission.rcCancelReason = "its target " .. tostring(entry.package.target.name) .. " is gone"
				pcall(mission.Cancel, mission)
			end
			D.log(string.format("air: %s %s -> %s recalled: the target is gone", entry.package.side,
				tostring(entry.package.task), tostring(entry.package.target.name)))
			A.stats.cancelled = (A.stats.cancelled or 0) + 1
			keep[#keep + 1] = entry -- released once MOOSE reports the missions over
		elseif isOver(entry) then
			if entry.package.task == "BARCAP" and not entry.extra then
				-- Ended well before its time on station (shot down, or out of
				-- missiles): the station is not refilled at once.
				local planned = (S.meta.settings.desired_barcap_mission_duration or 3600)
				if now - entry.launchedAt < planned * 0.75 then
					A.capRest[entry.package.side .. "|" .. tostring(entry.package.target.id)] = now + RC.config.air.capRestMinutes * 60
					A.stats.capEndedEarly = (A.stats.capEndedEarly or 0) + 1
				end
			end
			release(entry)
			A.stats.finished = A.stats.finished + 1
			RC.commander.requestPlan(entry.package.side) -- aircraft are free again
		elseif now - entry.launchedAt > RC.config.air.packageTimeout then
			for _, mission in ipairs(entry.missions) do
				mission.rcCancelReason = "still out after the package timeout"
				pcall(mission.Cancel, mission)
			end
			D.log(string.format("air: %s %s -> %s timed out after %d min", entry.package.side,
				tostring(entry.package.task), tostring(entry.package.target.name), math.floor((now - entry.launchedAt) / 60)))
			release(entry)
			A.stats.timedOut = A.stats.timedOut + 1
			RC.commander.requestPlan(entry.package.side)
		else
			if entry.held then
				D.try("held escorts", A.releaseHeld, entry) -- CAP on demand
			end
			if entry.followers or entry.escorts then
				D.try("escorts", A.escortTick, entry) -- real escorts
			end
			keep[#keep + 1] = entry
		end
	end
	A.active = keep
end

local SUPPORT = { BARCAP = true, AEWC = true, REFUELING = true, RECOVERY = true }
-- Not launched while a side's air posture is CONSERVE (deep strikes).
local DEEP = { STRIKE = true, OCA_RUNWAY = true, OCA_AIRCRAFT = true, ANTISHIP = true }

local A2A_LAUNCH = { BARCAP = true, TARCAP = true, SWEEP = true, ESCORT = true, INTERCEPTION = true }

local function packageKey(package)
	return package.task .. "|" .. tostring(package.target.id)
end

local function aircraftOf(package)
	local n = 0
	for _, flight in ipairs(package.flights or {}) do
		-- (an escort held on the ground until enemy fighters come counts once it flies)
		if not flight.onThreat or flight.released then
			n = n + (flight.n or 0)
		end
	end
	return n
end

-- Aircraft of `side` queued or in the air: every active entry, packages, helicopter
-- CAS and airlift alike (planned numbers; an entry counts until it is over).
function A.aircraftUsed(side)
	local n = 0
	for _, entry in ipairs(A.active) do
		if entry.package.side == side then
			n = n + aircraftOf(entry.package)
		end
	end
	return n
end

-- AEW&C, tankers and recovery tankers: limited by the support slots
-- (air.maxSupportPackagesPerSide), not by the aircraft budget.
local OFF_BUDGET = { AEWC = true, REFUELING = true, RECOVERY = true }
A.OFF_BUDGET = OFF_BUDGET

-- A package cut down to at most `max` aircraft, or the package itself when it fits:
-- escort flights to one aircraft each, then escorts dropped (tanker and fighter escorts
-- before SEAD), then the main flights down to two, then one. dcs.log 2026-11-29 / stub
-- replay: with nobody on (8 aircraft) red planned a 6-aircraft anti-ship and a
-- 7-aircraft DEAD package and CAPs of 3 and 4, so its strikes could never fit.
function A.fitPackage(package, max)
	if aircraftOf(package) <= max then
		return package
	end
	local copy = {}
	for k, v in pairs(package) do copy[k] = v end
	local flights = {}
	for i, f in ipairs(package.flights or {}) do
		local c = {}
		for k, v in pairs(f) do c[k] = v end
		flights[i] = c
	end
	copy.flights = flights
	local function total()
		return aircraftOf(copy)
	end
	for _, f in ipairs(flights) do
		if f.escort and total() > max then
			f.n = math.min(f.n or 1, 1)
		end
	end
	for _, kind in ipairs({ "Refuel", "AirToAir", "Sead" }) do
		for i = #flights, 1, -1 do
			if total() > max and flights[i].escort == kind and #flights > 1 then
				table.remove(flights, i)
			end
		end
	end
	for _, floor in ipairs({ 2, 1 }) do
		for _, f in ipairs(flights) do
			while total() > max and (f.n or 0) > floor do
				f.n = f.n - 1
			end
		end
	end
	copy.trimmedFrom = aircraftOf(package)
	A.stats.trimmed = (A.stats.trimmed or 0) + 1
	return copy
end

-- The lone-player guard at launch (rc_gci G.launchRoom; owner 2026-12-17: "it needs to
-- be solved from the point where they spawn"): a package aimed near a lone enemy player
-- over their own ground brings fighters only while that player meets at most
-- gci.loneGuard.soft of them. Returns the package (cut to fit when needed), or nil when
-- a fighter package must wait. A pair is the smallest fighter flight it sends.
function A.loneGuardCut(side, package, exclude)
	local G = RC.gci
	if not (G and G.launchRoom and G.fightersOf) then
		return package
	end
	local fighters = G.fightersOf(package)
	if fighters == 0 then
		return package
	end
	local room = G.launchRoom(side, package.target and package.target.pos, exclude)
	if room == nil or fighters <= room then
		return package
	end
	if room < 2 then
		room = 0
	end
	local fighterTask = A2A_LAUNCH[package.task] == true
	if fighterTask and room == 0 then
		G.stats.launchHeld = (G.stats.launchHeld or 0) + 1
		return nil
	end
	local copy = {}
	for k, v in pairs(package) do copy[k] = v end
	local flights = {}
	local left = room
	for _, f in ipairs(package.flights or {}) do
		local c = {}
		for k, v in pairs(f) do c[k] = v end
		if (fighterTask and not f.escort) or f.escort == "AirToAir" then
			c.n = math.min(c.n or 0, left)
			left = left - c.n
		end
		if (c.n or 0) > 0 then
			flights[#flights + 1] = c
		end
	end
	copy.flights = flights
	copy.loneCutFrom = fighters
	G.stats.launchCut = (G.stats.launchCut or 0) + 1
	return copy
end

-- The lone-player guard again at the launch itself (A.tick): what was planned minutes
-- ago may now meet a lone player who already has company. Cuts the fighters to fit, or
-- holds the package a minute (false); after holdMinutes of holding it is dropped.
-- Flights already spawned on the ramp are left as they are.
function A.loneRecheck(entry, now)
	for _, f in ipairs(entry.package.flights or {}) do
		if f.ramp then
			return true
		end
	end
	local side = entry.package.side
	local package = A.loneGuardCut(side, entry.package, entry)
	if package == nil then
		local c = RC.config.gci.loneGuard or {}
		entry.loneHeldSince = entry.loneHeldSince or now
		if now - entry.loneHeldSince >= (c.holdMinutes or 20) * 60 then
			entry.launched, entry.launchedAt, entry.cancelled = true, now, true
			A.stats.loneDropped = (A.stats.loneDropped or 0) + 1
			D.log(string.format("air: %s %s -> %s dropped: a lone player there already has company",
				side, tostring(entry.package.task), tostring(entry.package.target and entry.package.target.name)))
		else
			entry.at = now + 60
		end
		return false
	end
	entry.package = package
	return true
end

-- The largest package of `task` a side flies: 60 % of its aircraft budget for an attack,
-- 25 % for a CAP, never under 2 (balance stages: 8 aircraft with nobody on).
function A.maxPackage(side, task)
	local budget = A.aircraftBudget(side)
	if budget == math.huge then
		return math.huge
	end
	local share = (task == "BARCAP") and 0.25 or 0.6
	return math.max(2, math.floor(budget * share))
end

-- Aircraft of `side`'s combat packages (CAP and attacks) queued or in the air: what the
-- aircraft budget limits. dcs.log 2026-11-29 (Multi-Part Russia, nobody in a slot):
-- with helicopter CAS, troop lifts, supply flights, AEW&C and tankers counted against
-- the same 8 aircraft, and 4 of them kept for the helicopters, the planned DEAD, CAS and
-- anti-ship packages waited for aircraft all session and only CAPs flew. Helicopters
-- and transports have their own flight caps (balance stages `extras`,
-- air.maxSupplyFlightsPerSide), AEW&C and tankers the support slots.
function A.combatAircraftUsed(side)
	local n = 0
	for _, entry in ipairs(A.active) do
		if entry.package.side == side and not A.isExtra(entry) and not OFF_BUDGET[entry.package.task] then
			n = n + aircraftOf(entry.package)
		end
	end
	return n
end

---------------------------------------------------------------------------
-- Player-count caps (owner; config `balance` and `scaling`). Active players are
-- counted every scaling.checkSeconds; a count changes only after riseSeconds /
-- dropSeconds. The caps come from rc_balance's stages (the AI side, by the players
-- against it), support (the players' side's AI, by its own players) and difficulty.
-- With balance off, the air config's fixed caps. Worked out live, never saved.
---------------------------------------------------------------------------
A.scaling = {
	applied = { blue = 0, red = 0 }, -- player counts in use
	raw = { blue = 0, red = 0 }, -- last count
	pending = {}, -- side -> { at =, dir = } while raw differs from applied
	factor = { blue = 1, red = 1 },
	nextCheck = 0,
	logged = false,
}

local function scalingCfg()
	return RC.config.scaling or {}
end

-- Active players in a unit on each side (raw API coalition.getPlayers): transport
-- types on balance.ignoreTypes are left out.
function A.countPlayers()
	local out = { blue = 0, red = 0 }
	if not (coalition and coalition.getPlayers) then
		return out
	end
	for name, id in pairs({ blue = coalition.side.BLUE, red = coalition.side.RED }) do
		local ok, players = pcall(coalition.getPlayers, id)
		if ok and type(players) == "table" then
			local n = 0
			for _, unit in ipairs(players) do
				local okT, typeName = pcall(function() return unit.getTypeName and unit:getTypeName() end)
				if not (RC.balance and okT and typeName and not RC.balance.counts(typeName)) then
					n = n + 1
				end
			end
			out[name] = n
		end
	end
	return out
end

-- The cap of `kind` for `side`: "attack" (attack packages), "cap" (CAP packages),
-- "aircraft" (AI aircraft queued or in the air), "extras" (helicopter CAS, troop
-- lifts). From rc_balance when it is on, else the air config's fixed numbers.
local FIXED = {
	attack = function(air) return math.max(0, air.maxActivePackagesPerSide - air.maxSupportPackagesPerSide) end,
	cap = function(air) return air.maxCapPackagesPerSide end,
	aircraft = function(air) return air.maxAircraftPerSide end,
	extras = function(air) return air.maxExtraFlightsPerSide end,
}
function A.cap(kind, side)
	local air = RC.config.air
	local fixed = FIXED[kind](air)
	if kind == "aircraft" and (not fixed or fixed <= 0) then
		return fixed -- (no aircraft limit at all)
	end
	local staged = scalingCfg().enabled and RC.balance and RC.balance.cap(kind, side)
	return staged or fixed
end

local function attackSlots(side)
	return A.cap("attack", side)
end
A.attackSlots = attackSlots

local function scalingSummary(side)
	local air = RC.config.air
	return string.format("%s air (%d attack, %d CAP, %s aircraft, %d helicopter flights)", side,
		attackSlots(side), A.cap("cap", side),
		(air.maxAircraftPerSide or 0) > 0 and tostring(A.cap("aircraft", side)) or "no limit",
		A.cap("extras", side))
end

-- Called from A.tick; time-gated by scaling.checkSeconds. Never cancels anything.
function A.updateScaling(now)
	local sc, cfg = A.scaling, scalingCfg()
	now = now or D.now()
	if not cfg.enabled then
		sc.factor.blue, sc.factor.red = 1, 1
		return
	end
	if now < sc.nextCheck then
		return
	end
	sc.nextCheck = now + (cfg.checkSeconds or 60)
	sc.raw = A.countPlayers()
	for _, side in ipairs({ "blue", "red" }) do
		local have, want = sc.applied[side], sc.raw[side]
		if want == have then
			sc.pending[side] = nil
		else
			local dir = (want > have) and "up" or "down"
			if not sc.pending[side] or sc.pending[side].dir ~= dir then
				sc.pending[side] = { at = now, dir = dir }
			end
			local wait = (dir == "up") and (cfg.riseSeconds or 0) or (cfg.dropSeconds or 0)
			if now - sc.pending[side].at >= wait then
				sc.applied[side], sc.pending[side] = want, nil
			end
		end
	end
	-- sc.factor: each side's attack slots now (a change is logged and replanned).
	local before = { blue = sc.factor.blue, red = sc.factor.red }
	local summary = {}
	for _, side in ipairs({ "blue", "red" }) do
		sc.factor[side] = attackSlots(side)
		summary[side] = scalingSummary(side)
	end
	if not sc.logged or sc.lastSummary ~= summary.blue .. summary.red then
		sc.logged, sc.lastSummary = true, summary.blue .. summary.red
		D.log(string.format("scaling: %d blue and %d red active players; %s; %s", sc.applied.blue, sc.applied.red,
			summary.blue, summary.red))
		for _, side in ipairs({ "blue", "red" }) do
			if sc.factor[side] > (before[side] or 0) and RC.commander and RC.commander.requestPlan then
				RC.commander.requestPlan(side) -- the new slots are filled at once
			end
		end
	end
end

-- One line for the F10 status page.
function A.scalingLine(side)
	local cfg = scalingCfg()
	if not cfg.enabled then
		return nil
	end
	local sc = A.scaling
	local enemy = (side == "blue") and "red" or "blue"
	local difficulty = RC.balance and RC.balance.enabled() and RC.config.balance.difficulty or nil
	return string.format("AI air: enemy %d attack / %d CAP, ours %d attack / %d CAP (%d players counted%s)",
		attackSlots(enemy), A.cap("cap", enemy), attackSlots(side), A.cap("cap", side),
		sc.applied.blue + sc.applied.red, difficulty and (", difficulty " .. difficulty) or "")
end

-- How many aircraft `side` may have queued or in the air (air.maxAircraftPerSide,
-- scaled by the player count, then by the commander's air posture).
function A.aircraftBudget(side)
	local budget = RC.config.air.maxAircraftPerSide
	if not budget or budget <= 0 then
		return math.huge
	end
	budget = A.cap("aircraft", side)
	local posture = RC.commander.postureOf and RC.commander.postureOf(side) or "normal"
	if posture == "conserve" then
		budget = math.floor(budget * 0.6 + 0.5)
	elseif posture == "pressure" then
		budget = budget + 4
	end
	-- A server behind on its frames (rc_frontfocus FF.load): fewer AI aircraft. Nothing
	-- in the air is called back; new flights wait.
	local load = RC.frontfocus and RC.frontfocus.load and RC.frontfocus.load() or "ok"
	local share = load ~= "ok" and (RC.config.air.loadShare or {})[load] or 1
	budget = math.floor(budget * share + 0.5)
	local room = A.loadRoom(side)
	if room then
		local c = RC.config.air.loadRoom
		local least = (load == "ok") and math.max(c.minPerSide or 0, math.floor((c.minShare or 0) * (A.cap("aircraft", side) or 0))) or 0
		budget = math.min(budget, math.max(least, A.combatAircraftUsed(side) + room))
	end
	if RC.frontfocus and RC.frontfocus.full and RC.frontfocus.full() then
		budget = math.min(budget, A.combatAircraftUsed(side)) -- (the hard limit: no new ones)
	end
	return math.max(0, budget)
end

-- How many more aircraft `side` may send up by the time the server has to spare
-- (FF.airRoom), less those queued or launched a moment ago: its share is its aircraft cap's
-- (more against many players). Nil: not known.
function A.loadRoom(side)
	local c = RC.config.air.loadRoom or {}
	local room = c.enabled and RC.frontfocus and RC.frontfocus.airRoom and RC.frontfocus.airRoom()
	if not room then
		return nil
	end
	local now = D.now()
	for _, entry in ipairs(A.active) do
		if not entry.cancelled and (not entry.launched or now - (entry.launchedAt or now) < (c.pendingSeconds or 300)) then
			room = room - aircraftOf(entry.package)
		end
	end
	if room < 0 then
		return math.floor(room)
	end
	local own, both = A.cap("aircraft", side) or 0, (A.cap("aircraft", "blue") or 0) + (A.cap("aircraft", "red") or 0)
	return math.floor(room * (both > 0 and own / both or 0.5) + 0.5)
end

-- The personality's extra aircraft (rc_personality airBudget, owner 2026-12-01): its
-- factor over the side's budget, rounded; 0 for a neutral profile or with no budget.
function A.bonusAircraft(side)
	local base = A.aircraftBudget(side)
	if base == math.huge or (RC.frontfocus and RC.frontfocus.load and RC.frontfocus.load() ~= "ok") then
		return 0 -- (nor on a server that is behind)
	end
	local ab = RC.personality and RC.personality.of(side).airBudget or {}
	local factor = tonumber(ab.factor) or 1
	if factor <= 1 then
		return 0
	end
	return math.floor(base * (factor - 1) + 0.5)
end

-- Is `pos` within the personality's nearPlayerNm of any player (either side)?
-- nearPlayerNm 0: true anywhere.
function A.nearPlayer(side, pos)
	local ab = RC.personality and RC.personality.of(side).airBudget or {}
	local nm = tonumber(ab.nearPlayerNm) or 0
	if nm <= 0 then
		return true
	end
	if not pos then
		return false
	end
	local r = nm * NM
	for _, p in ipairs(RC.world.playerPoints and RC.world.playerPoints() or {}) do
		local dx, dy = p.x - pos.x, p.y - pos.y
		if dx * dx + dy * dy <= r * r then
			return true
		end
	end
	return false
end

-- Would `total` combat aircraft be over `limit` for this package? The personality's
-- bonus (A.bonusAircraft) lets a package go up to that much over, when its target is
-- near a player (A.nearPlayer). Counts the launches that used it (stats.bonusLaunches).
function A.overBudget(side, total, limit, bonus, package)
	if total <= limit then
		return false
	end
	local target = package and package.target
	if (bonus or 0) > 0 and total <= limit + bonus and A.nearPlayer(side, target and target.pos) then
		A.stats.bonusLaunches = (A.stats.bonusLaunches or 0) + 1
		return false
	end
	return true
end

-- The planner's packages that are queued or flying for `side` (not airlift, not
-- helicopter CAS, not cancelled): { package =, launched = }. The commander plans
-- against them (commander.planAgainstActive).
function A.activePackages(side)
	local out = {}
	for _, entry in ipairs(A.active) do
		if entry.package.side == side and not A.isExtra(entry) and not entry.cancelled then
			out[#out + 1] = { package = entry.package, launched = entry.launched == true }
		end
	end
	return out
end

-- Hands a side's freshly planned packages to the executor. Only packages that are
-- not already waiting or flying (same task and target) are added, up to the cap;
-- nothing already queued or airborne is dropped or cancelled (plan section 7: a
-- replan may only add). Returns the number added.
function A.assign(side, packages)
	if not A.ready then
		return 0
	end
	local now = D.now()
	-- Player-count scaling: the attack slots and CAP scale, AEW&C/tanker slots do not.
	local supportCap = RC.config.air.maxSupportPackagesPerSide
	local cap = supportCap + attackSlots(side)
	local capCap = A.cap("cap", side)
	-- Air posture (commander): CONSERVE halves the attack slots, PRESSURE adds some.
	local posture = RC.commander.postureOf and RC.commander.postureOf(side) or "normal"
	if posture == "conserve" then
		cap = supportCap + math.max(1, math.floor((cap - supportCap) / 2))
	elseif posture == "pressure" then
		cap = cap + (RC.config.commander.posture.pressureExtra or 2)
	end
	-- Which planned packages get the slots first: the personality's task weights.
	if RC.commander.launchOrder then
		packages = RC.commander.launchOrder(side, packages)
	end
	-- The budget is for combat packages only (A.combatAircraftUsed).
	local used, budget = A.combatAircraftUsed(side), A.aircraftBudget(side)
	local bonus = A.bonusAircraft(side)
	-- The attack slots are the attacks' own: support packages (CAP, AEW&C, tankers) have
	-- theirs (dcs.log 2026-11-29: with nobody on, the one attack slot was taken by the
	-- fifth support package and no strike ever launched).
	local attackCap = cap - supportCap
	local active, support, caps, attacks, keys = 0, 0, 0, 0, {}
	for _, entry in ipairs(A.active) do
		if entry.package.side == side and not A.isExtra(entry) then
			active = active + 1
			if entry.package.task == "BARCAP" then
				caps = caps + 1
			end
			if SUPPORT[entry.package.task] then
				support = support + 1
			else
				attacks = attacks + 1
			end
			keys[packageKey(entry.package)] = true
		end
	end
	-- CAP on demand: a package slot and commander.cap.reserveAircraft of the aircraft
	-- budget are kept for each CAP a side should have and has not yet (its first one,
	-- each carrier's own: A.missingCaps), so they are not stuck behind the opening
	-- strikes, transports and support flights. Such a CAP also gets in past full
	-- support slots, may use the whole aircraft budget, and a carrier's own is outside
	-- the CAP limit (it shares no runway).
	local capc = RC.config.commander.cap
	local reserve = (capc and capc.onDemand) and (capc.reserveAircraft or 4) or 0
	local missing = (reserve > 0) and A.missingCaps(side) or 0
	local added = 0
	for _, planned in ipairs(packages) do
		local package = planned
		if not OFF_BUDGET[planned.task] and planned.task ~= "AIR_ASSAULT" then
			local most = A.maxPackage(side, planned.task)
			if (RC.config.air.loadRoom or {}).fit and budget - used >= 2 then
				most = math.min(most, budget - used) -- (a pair now rather than four that wait for ever)
			end
			package = A.fitPackage(planned, most)
			package = A.loneGuardCut(side, package)
		end
		local loneHeld = package == nil
		package = package or planned
		local key = packageKey(package)
		local isSupport = SUPPORT[package.task]
		local over = package.task == "BARCAP" and S.cps[package.target.id]
		local fleetCap = over and capc and capc.fleetStanding and (over.type == "carrier" or over.type == "lha") and not keys[key]
		local firstCap = package.task == "BARCAP" and reserve > 0 and (caps == 0 or fleetCap)
		local held = firstCap and 0 or missing
		local supportFull = isSupport and support >= supportCap and not firstCap
		-- A target that is culled (beyond the front range, no player near) is not in
		-- DCS: nothing is sent against it.
		local objective = package.target.kind == "objective" and S.objectives[package.target.id] or nil
		if objective and objective.virtual then
			A.stats.culledTargets = (A.stats.culledTargets or 0) + 1
		elseif loneHeld then
			A.stats.loneHeld = (A.stats.loneHeld or 0) + 1 -- (waits: a lone enemy player has their pair)
		elseif package.task == "AIR_ASSAULT" then
			-- Retribution's air assault: a transport helicopter lands troops (A.airAssault).
			if not keys[key] then
				keys[key] = true
				D.try("air assault", A.airAssault, package)
			end
		elseif posture == "conserve" and DEEP[package.task] then
			A.stats.conserved = (A.stats.conserved or 0) + 1
		elseif (not isSupport and attacks >= attackCap)
			or (isSupport and not firstCap and support >= supportCap - held) then
			A.stats.slotsFull = (A.stats.slotsFull or 0) + 1 -- (support slots kept for missing CAPs)
		elseif package.task == "BARCAP" and ((caps >= capCap and not fleetCap)
			or now < (A.capRest[side .. "|" .. tostring(package.target.id)] or 0)) then
			-- (a carrier's own CAP over its deck is outside the CAP limit: no runway to share)
			A.stats.capHeld = (A.stats.capHeld or 0) + 1
		elseif not keys[key] and not supportFull and not OFF_BUDGET[package.task]
			and A.overBudget(side, used + aircraftOf(package), firstCap
				and A.aircraftBudget(side) or (budget - math.min(held * reserve, math.floor(budget / 2))), bonus, package) then
			A.stats.aircraftHeld = (A.stats.aircraftHeld or 0) + 1 -- waits for aircraft to come home
		elseif not keys[key] and not supportFull then
			if not OFF_BUDGET[package.task] then
				used = used + aircraftOf(package)
			end
			keys[key] = true
			if package.task == "BARCAP" then
				caps = caps + 1
			end
			if firstCap then
				missing = math.max(0, missing - 1)
			end
			if isSupport then
				support = support + 1
			else
				attacks = attacks + 1
			end
			A.active[#A.active + 1] = {
				package = package, at = now + (package.offset or 0) + RC.config.air.firstLaunchDelay,
				missions = {}, committed = {}, groups = {}, launched = false,
			}
			added = added + 1
		end
	end
	return added
end

-- Where the campaign's flights are (one point per live group), for culling.
function A.flightPositions()
	local out = {}
	for _, entry in ipairs(A.active) do
		for _, name in ipairs(entry.groups) do
			local ok, group = pcall(Group.getByName, name)
			if ok and group and group:isExist() then
				local units = group:getUnits()
				local p = units and units[1] and units[1]:getPoint()
				if p then
					out[#out + 1] = { x = p.x, y = p.z, side = entry.package.side, task = entry.package.task,
						extra = A.isExtra(entry) and not entry.hunt }
				end
			end
		end
	end
	return out
end

A.killCause = {} -- unit name -> "air" / "ground": what killed it (kill event)
A.lossNoted = {} -- unit name -> { side, target, cause }: written into the loss memory

-- The package a flight group belongs to (nil for helicopter CAS, airlift, hunts).
local function entryOfGroup(groupName)
	for _, entry in ipairs(A.active) do
		if not A.isExtra(entry) then
			for _, name in ipairs(entry.groups) do
				if name == groupName then
					return entry
				end
			end
		end
	end
	return nil
end

-- One of our flights was shot down by `killerType` (from the kill event). `byAir`:
-- the killer was an aircraft (else ground fire or a ship); nil when not known.
function A.noteKill(victimUnit, killerType, byAir)
	local groupName = string.match(victimUnit, "^(.*)%-%d+$")
	if groupName and A.groupSquadron[groupName] then
		killerType = tostring(killerType or "unknown")
		A.lossCause[killerType] = (A.lossCause[killerType] or 0) + 1
		if byAir ~= nil then
			local cause = byAir and "air" or "ground"
			A.killCause[victimUnit] = cause
			local noted = A.lossNoted[victimUnit]
			if noted and noted.cause == "other" then
				-- The unit was already counted lost before its kill event came.
				RC.commander.noteSortieLoss(noted.side, noted.target, cause, "other")
				noted.cause = cause
			end
		end
	end
end

function A.lossSummary()
	local list = {}
	for cause, n in pairs(A.lossCause) do
		list[#list + 1] = { cause = cause, n = n }
	end
	table.sort(list, function(a, b)
		if a.n ~= b.n then
			return a.n > b.n
		end
		return a.cause < b.cause
	end)
	local parts = {}
	for i = 1, math.min(6, #list) do
		parts[i] = list[i].cause .. " " .. list[i].n
	end
	return (#parts > 0) and table.concat(parts, ", ") or "none recorded"
end

-- A DCS aircraft unit died. Returns true if it was one of ours (counted once).
function A.unitLost(unitName)
	if A.lostUnits[unitName] then
		return false
	end
	local groupName = string.match(unitName, "^(.*)%-%d+$")
	local squadronId = groupName and A.groupSquadron[groupName]
	local sq = squadronId and S.squadrons[squadronId]
	if not sq then
		return false
	end
	if A.landedUnits[unitName] then
		-- Landed, then removed (back to its airwing): not a loss.
		A.landedUnits[unitName] = nil
		A.lostUnits[unitName] = true
		return false
	end
	A.lostUnits[unitName] = true
	local entry = entryOfGroup(groupName)
	if entry and RC.commander.noteSortieLoss then
		local cause = A.killCause[unitName] or "other"
		A.lossNoted[unitName] = { side = sq.side, target = entry.package.target, cause = cause }
		RC.commander.noteSortieLoss(sq.side, entry.package.target, cause) -- loss memory
	end
	if RC.support and RC.support.lost then
		pcall(RC.support.lost, groupName) -- a tanker shot down on a player's station
	end
	if RC.commander.noteAirLoss then
		RC.commander.noteAirLoss(sq.side)
	end
	sq.owned = math.max(0, sq.owned - 1)
	sq.lost = sq.lost + 1
	if sq.pilotLimit then
		sq.pilots = math.max(0, sq.pilots - 1)
	end
	A.stats.lost = A.stats.lost + 1
	S.touch()
	return true
end

---------------------------------------------------------------------------
-- Bases changing hands (plan 8.6 capture effects, section 11 ManageAirBasing)
---------------------------------------------------------------------------

-- DCS warehouse of an airfield: aircraft counts follow the owner. AI flights and
-- player slots both draw from it. Raw API (Warehouse.getInventory / setItem),
-- guarded: none of it can be checked outside DCS.
-- Converted with unlimited aircraft (the default): nothing to set. DCS offers every
-- installed type, and squadron counts live in sq.owned, never in the DCS warehouse.
function A.unlimitedAircraft()
	return S.meta ~= nil and S.meta.aircraftStock == "unlimited"
end

function A.stockDcsWarehouse(cp, clear)
	if not cp.airbaseName or A.unlimitedAircraft() then
		return 0
	end
	local airbase = D.airbaseByName(cp.airbaseName)
	if not (airbase and airbase.getWarehouse) then
		return 0
	end
	local ok, warehouse = pcall(airbase.getWarehouse, airbase)
	if not (ok and warehouse and warehouse.setItem) then
		return 0
	end
	local want = {}
	for _, sq in ipairs(S.squadronList) do
		local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
		if sq.side == cp.owner and info.dcsType then
			if sq.cp == cp.id then
				want[info.dcsType] = (want[info.dcsType] or 0) + sq.owned
			end
			-- Players roam freely for now: plenty of airframes of every type the side
			-- flies stand at every airfield it holds (not taken from a squadron).
			if RC.config.capture.playerAirframes > 0 then
				want[info.dcsType] = math.max(want[info.dcsType] or 0, RC.config.capture.playerAirframes)
			end
		end
	end
	-- The .miz lists every aircraft type DCS has at every airfield (one each), so a
	-- warehouse can be given any of them. playerAnyType: all of them are filled;
	-- otherwise the types the owner's squadrons do not fly go to zero.
	if warehouse.getInventory then
		local okInv, inventory = pcall(warehouse.getInventory, warehouse)
		if okInv and type(inventory) == "table" and type(inventory.aircraft) == "table" then
			for name in pairs(inventory.aircraft) do
				if RC.config.capture.playerAnyType and RC.config.capture.playerAirframes > 0 then
					want[name] = math.max(want[name] or 0, RC.config.capture.playerAirframes)
				elseif clear and not want[name] then
					pcall(warehouse.setItem, warehouse, name, 0)
				end
			end
		end
	end
	local set, short = 0, {}
	for dcsType, n in pairs(want) do
		pcall(warehouse.setItem, warehouse, dcsType, n)
		local have = n
		if warehouse.getItemCount then
			local okCount, count = pcall(warehouse.getItemCount, warehouse, dcsType)
			have = (okCount and type(count) == "number") and count or 0
			if have < n and warehouse.addItem then
				pcall(warehouse.addItem, warehouse, dcsType, n - have)
				okCount, count = pcall(warehouse.getItemCount, warehouse, dcsType)
				have = (okCount and type(count) == "number") and count or have
			end
		end
		if have >= n then
			set = set + 1
		else
			short[#short + 1] = dcsType .. " " .. have .. "/" .. n
		end
	end
	if #short > 0 then
		table.sort(short)
		local shown = {}
		for i = 1, math.min(8, #short) do
			shown[i] = short[i]
		end
		D.warn(string.format("air: %s warehouse did not take %d types: %s%s", cp.name, #short,
			table.concat(shown, ", "), (#short > 8) and " ..." or ""))
	end
	return set
end

-- Mission start: every airfield's DCS warehouse is set for its owner.
function A.stockAllWarehouses()
	if A.unlimitedAircraft() then
		D.log("air: airfield aircraft are unlimited (any installed type for players); squadron counts are kept by the script")
		return
	end
	local bases, types = 0, 0
	for _, cp in ipairs(S.cpList) do
		if cp.type == "airbase" and cp.owner ~= "neutral" and cp.airbaseName then
			local n = A.stockDcsWarehouse(cp, true)
			if n > 0 then
				bases, types = bases + 1, types + n
			end
		end
	end
	D.log(string.format("air: DCS warehouses stocked at %d airfields (%d type entries, %d airframes of each)",
		bases, types, RC.config.capture.playerAirframes))
end

-- A squadron's base changed (capture, forward deployment): it joins the airwing of
-- its new base, at once if that wing exists.
function A.rebase(sq)
	A.squads[sq.id] = nil
	A.generation[sq.id] = (A.generation[sq.id] or 0) + 1
	local cp = S.cps[sq.cp]
	if not (cp and sq.side == cp.owner and sq.owned > 0) then
		return false
	end
	if A.wings[cp.id] then
		local ok, did = D.try("SQUADRON " .. sq.name, addSquadron, A.wings[cp.id], sq)
		return ok and did or false
	end
	return A.openBase(cp)
end
A.squadronMoved = A.rebase

-- Bought aircraft arrived (rc_economy): `n` more for a squadron that is in an airwing
-- already. MOOSE counts asset groups of squad.grouping aircraft, so whole groups are
-- added (AIRWING:AddAssetToSquadron); a remainder waits for the next delivery.
function A.reinforce(sq, n)
	local entry = A.squads[sq.id]
	if not entry then
		return A.join(sq)
	end
	entry.spare = (entry.spare or 0) + n
	local groups = math.floor(entry.spare / entry.grouping)
	if groups < 1 or not (entry.wing and entry.wing.AddAssetToSquadron) then
		return false
	end
	entry.wing:AddAssetToSquadron(entry.moose, groups)
	entry.spare = entry.spare - groups * entry.grouping
	return true
end

-- A squadron without an airwing that now has aircraft (it started empty) joins its
-- base's airwing, or opens one. Unlike A.rebase its MOOSE name stays the same, so
-- MANTIS's AEW&C prefix (rc_iads) still matches its flights.
function A.join(sq)
	local cp = S.cps[sq.cp]
	if A.squads[sq.id] or sq.owned <= 0 or not (cp and sq.side == cp.owner) or cp.securing then
		return false -- a base being secured opens with all its squadrons (rc_logistics)
	end
	if A.wings[cp.id] then
		local ok, did = D.try("SQUADRON " .. sq.name, addSquadron, A.wings[cp.id], sq)
		if ok and did then
			D.log(string.format("air: %s (%s) has aircraft now and joins the %s airwing", sq.name, sq.aircraft, cp.name))
		end
		return ok and did or false
	end
	return A.openBase(cp)
end

-- The base was taken: its airwing is gone with its warehouse.
-- The old owner's airwing at a base that changed hands (overnight run, Dust To Dust:
-- after FOB Tang-e Dalan fell, its red airwing logged "Request denied! No airbase"
-- 231 times in 2 hours). Its flights not yet in the air (queued or requested) are
-- cancelled, and the airwing is stopped: WAREHOUSE onafterStop drops its queue,
-- pending requests and stock, unhooks its events and clears its scheduler. Flights
-- already in the air fly on. Returns the number of flights cancelled.
function A.retireWing(cp)
	local wing = A.wings[cp.id]
	A.wings[cp.id] = nil
	if not wing then
		return 0
	end
	local cancelled = 0
	for _, mission in pairs(wing.missionqueue or {}) do
		local okQ, queued = pcall(mission.IsQueued, mission, wing)
		local okR, requested = pcall(mission.IsRequested, mission, wing)
		if (okQ and queued) or (okR and requested) then
			mission.rcCancelReason = "its base was captured"
			if pcall(mission.Cancel, mission) then
				cancelled = cancelled + 1
			end
		end
	end
	if wing.Stop then
		D.try("stop airwing at " .. cp.name, wing.Stop, wing)
	end
	A.stats.wingsRetired = (A.stats.wingsRetired or 0) + 1
	D.log(string.format("air: the old airwing at %s is stopped (%d flights not yet in the air cancelled)", cp.name, cancelled))
	return cancelled
end

function A.baseCaptured(cp)
	A.retireWing(cp)
	if not cp.mapField then
		D.try("warehouse " .. cp.name, A.ensureWarehouse, cp)
	end
	local set = A.stockDcsWarehouse(cp, true)
	if RC.ctld then
		D.try("ctld zone " .. cp.name, RC.ctld.baseCaptured, cp)
	end
	if A.unlimitedAircraft() then
		D.log(string.format("air: %s warehouse handed to %s (aircraft unlimited)", cp.name, cp.owner))
	else
		D.log(string.format("air: %s warehouse handed to %s (%d aircraft types stocked)", cp.name, cp.owner, set))
	end
end

-- Starts air operations of the owner at a base (after a capture, once supplied).
function A.openBase(cp)
	if not (AIRWING and (cp.type == "airbase" or cp.type == "fob")) then
		return false
	end
	local name, created = A.ensureWarehouse(cp)
	if not name then
		return false
	end
	local function open()
		local wing, added = A.makeWing(cp)
		if added > 0 then
			A.ready = true
			A.stockDcsWarehouse(cp, false)
			D.log(string.format("air: %s opens for %s air operations (%d squadrons)", cp.name, cp.owner, added))
			RC.commander.requestPlan(cp.owner)
		end
		return wing ~= nil
	end
	if not created then
		return open()
	end
	D.every("air base", 5, function() -- one frame later MOOSE knows the new warehouse object
		open()
		return false
	end, 5)
	return true
end

-- Section 11 ManageAirBasing, first step: when a captured airfield is ready, the
-- owner moves up to capture.squadrons idle squadrons there if it is clearly closer
-- to the enemy than their present base. The aircraft are not flown over; they
-- appear at the new base (said so in the README).
function A.forwardDeploy(cp)
	local cfg = RC.config.capture
	local side = cp.owner
	if cp.type ~= "airbase" or cfg.squadrons <= 0 then
		return 0
	end
	-- Planes never move to an airfield on an active front (owner). A.manageBasing
	-- moves them up once the front has moved on.
	if RC.theater.hasActiveFront(cp) then
		D.log(string.format("air: %s is on the front; no planes move there yet", cp.name))
		return 0
	end
	local function enemyDistance(pos)
		local best = math.huge
		for _, other in ipairs(S.cpList) do
			if other.owner ~= side and other.owner ~= "neutral" and other.type ~= "offmap" then
				best = math.min(best, RC.theater.distance(pos, other.pos))
			end
		end
		return best
	end
	local here = enemyDistance(cp.pos)
	local parking = cp.src.parkingTotal or 0
	local used = 0
	for _, sq in ipairs(S.squadronList) do
		if sq.cp == cp.id then
			used = used + sq.owned
		end
	end
	local candidates = {}
	for _, sq in ipairs(S.squadronList) do
		local base = S.cps[sq.cp]
		local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
		if sq.side == side and base and base ~= cp and base.type == "airbase" and sq.owned > 0
			and (sq.committed or 0) == 0 and not SINGLE_SHIP[sq.primaryTask] and not info.helicopter then
			local gain = enemyDistance(base.pos) - here
			if gain >= cfg.minGain then
				candidates[#candidates + 1] = { sq = sq, gain = gain }
			end
		end
	end
	table.sort(candidates, function(a, b)
		if a.gain ~= b.gain then
			return a.gain > b.gain
		end
		return a.sq.id < b.sq.id
	end)
	local moved = 0
	for _, c in ipairs(candidates) do
		if moved < cfg.squadrons and (parking == 0 or used + c.sq.owned <= parking) then
			local from = S.cps[c.sq.cp]
			c.sq.cp = cp.id
			used = used + c.sq.owned
			moved = moved + 1
			D.log(string.format("air: %s moves from %s to %s (%d aircraft)", c.sq.name, from.name, cp.name, c.sq.owned))
		end
	end
	if moved > 0 then
		for _, c in ipairs(candidates) do
			if c.sq.cp == cp.id then
				A.squads[c.sq.id] = nil
				A.generation[c.sq.id] = (A.generation[c.sq.id] or 0) + 1
			end
		end
		A.openBase(cp)
		S.touch()
	end
	return moved
end

-- Section 11 ManageAirBasing, second step (owner): during the campaign, squadrons
-- move up to own bases closer to the enemy. Every air.basing.checkSeconds, per
-- side, up to basing.maxMoves idle squadrons move to the base nearest the enemy
-- that is at least basing.minGain closer than their own, that their aircraft can
-- use, and that has parking room. Planes never move to a base on an active front
-- or with a damaged runway; attack helicopters may move to the front. Tankers,
-- AEW&C and transports stay where they are (rear bases suit them). As with
-- forwardDeploy, the aircraft are not flown over: they appear at the new base.
A.movedAt = {} -- squadron id -> when it last moved base (this mission)
A.nextBasing = nil

local function enemyDistanceOf(side, pos)
	local best = math.huge
	for _, other in ipairs(S.cpList) do
		if other.owner ~= side and other.owner ~= "neutral" and other.type ~= "offmap" then
			best = math.min(best, RC.theater.distance(pos, other.pos))
		end
	end
	return best
end

-- May squadron `sq` operate from `cp`? Retribution's can_operate as exported by
-- the converter (squadron.canOperateAt); data from an older converter: airfields
-- for planes, airfields and FOBs with helipads for helicopters.
function A.canUseBase(sq, cp, helicopter)
	local list = sq.src and sq.src.canOperateAt
	if list then
		for _, id in ipairs(list) do
			if tostring(id) == tostring(cp.id) then
				return true
			end
		end
		return false
	end
	if helicopter then
		return cp.type == "airbase" or ((cp.type == "fob" or cp.type == "farp") and #(cp.helipads or {}) > 0)
	end
	return cp.type == "airbase"
end

function A.manageBasing()
	local cfg = RC.config.air.basing
	if not (cfg and cfg.enabled and A.ready) then
		return 0
	end
	local now = D.now()
	if now < (A.nextBasing or cfg.firstCheck or 0) then
		return 0
	end
	A.nextBasing = now + cfg.checkSeconds
	local used = {}
	for _, sq in ipairs(S.squadronList) do
		used[sq.cp] = (used[sq.cp] or 0) + sq.owned
	end
	local function fits(cp, n)
		local parking = cp.src.parkingTotal or 0
		return parking == 0 or (used[cp.id] or 0) + n <= parking
	end
	local moved = 0
	for _, side in ipairs({ "blue", "red" }) do
		local candidates = {}
		for _, sq in ipairs(S.squadronList) do
			local from = S.cps[sq.cp]
			local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
			local heli = info.helicopter and true or false
			if sq.side == side and from and from.owner == side
				and (from.type == "airbase" or from.type == "fob" or from.type == "farp")
				and sq.owned > 0 and (sq.committed or 0) == 0 and A.squads[sq.id] and not SINGLE_SHIP[sq.primaryTask]
				and now - (A.movedAt[sq.id] or -1e9) >= cfg.holdSeconds then
				local here = enemyDistanceOf(side, from.pos)
				local best, bestD = nil, here - cfg.minGain
				for _, cp in ipairs(S.cpList) do
					if cp ~= from and cp.owner == side and not cp.securing and A.canUseBase(sq, cp, heli)
						and (heli or not (RC.theater.hasActiveFront(cp) or cp.runwayDamaged)) and fits(cp, sq.owned) then
						local d = enemyDistanceOf(side, cp.pos)
						if d <= bestD then
							best, bestD = cp, d
						end
					end
				end
				if best then
					candidates[#candidates + 1] = { sq = sq, to = best, gain = here - bestD }
				end
			end
		end
		table.sort(candidates, function(a, b)
			if a.gain ~= b.gain then
				return a.gain > b.gain
			end
			return tostring(a.sq.id) < tostring(b.sq.id)
		end)
		local n = 0
		for _, c in ipairs(candidates) do
			if n < cfg.maxMoves and fits(c.to, c.sq.owned) then
				local from = S.cps[c.sq.cp]
				used[from.id] = (used[from.id] or 0) - c.sq.owned
				used[c.to.id] = (used[c.to.id] or 0) + c.sq.owned
				c.sq.cp = c.to.id
				A.movedAt[c.sq.id] = now
				D.try("rebase " .. c.sq.name, A.rebase, c.sq)
				n, moved = n + 1, moved + 1
				A.stats.squadronMoves = (A.stats.squadronMoves or 0) + 1
				D.log(string.format("air: %s (%s) moves up from %s to %s, %.0f km closer to the enemy (%d aircraft)",
					c.sq.name, c.sq.aircraft, from.name, c.to.name, c.gain / 1000, c.sq.owned))
			end
		end
	end
	if moved > 0 then
		S.touch()
		RC.commander.requestPlan()
	end
	return moved
end

---------------------------------------------------------------------------
-- Airlift (plan 10.4): troops to the front by helicopter, supplies by helicopter or, to
-- an airfield, by transport plane; supply flights land and stand three minutes before
-- the load counts (A.unloadTick). `request`:
--   { side, pos, name, needsHelicopter, onArrive = function(tonsOrNil),
--     canSource = function(baseCp, tons) (optional: may this base send the load),
--     onLaunch = function(baseCp, tons) (optional: the flight is on its way) }
-- Returns true if a transport was sent.
---------------------------------------------------------------------------

A.nextAirlift = {} -- "side|kind" -> earliest time of the next airlift of that kind

-- Runways of the airfield within 3 km of `pos` (an airbase control point): segments
-- { x0, y0, x1, y1, half } from Airbase:getRunways (course in radians, the heading
-- negated; position the runway's middle). Nil when there is no airfield near.
local function runwaysNear(pos)
	for _, cp in ipairs(S.cpList) do
		if cp.type == "airbase" and cp.airbaseName and RC.theater.distance(cp.pos, pos) <= 3000 then
			local airbase = D.airbaseByName(cp.airbaseName)
			local ok, runways = false, nil
			if airbase and airbase.getRunways then
				ok, runways = pcall(airbase.getRunways, airbase)
			end
			local out = {}
			for _, rw in ipairs((ok and type(runways) == "table") and runways or {}) do
				local p = rw.position
				if type(p) == "table" and p.x and p.z and rw.length then
					local h = -(rw.course or 0)
					local dx, dy = math.cos(h) * rw.length / 2, math.sin(h) * rw.length / 2
					out[#out + 1] = { p.x - dx, p.z - dy, p.x + dx, p.z + dy, (rw.width or 60) / 2 }
				end
			end
			return out, cp
		end
	end
	return nil
end

local function segmentDistance(x, y, s)
	local vx, vy = s[3] - s[1], s[4] - s[2]
	local len2 = vx * vx + vy * vy
	local t = len2 > 0 and math.max(0, math.min(1, ((x - s[1]) * vx + (y - s[2]) * vy) / len2)) or 0
	local px, py = s[1] + vx * t - x, s[2] + vy * t - y
	return math.sqrt(px * px + py * py)
end

local function surface(x, y)
	if not (land and land.getSurfaceType) then
		return nil
	end
	local ok, s = pcall(land.getSurfaceType, { x = x, y = y })
	return ok and s or nil
end

-- Open ground for a helicopter near `pos`: `pos` itself when no airfield is near;
-- otherwise the closest point on rings around it that is plain land, clear of every
-- runway by runwayClear, with no runway or taxiway surface within 60 m.
function A.heliLandingPoint(pos)
	local cfg = RC.config.air.airlift
	local runways = runwaysNear(pos)
	if not runways then
		return pos
	end
	local SURF = land and land.SurfaceType or {}
	local clear = cfg.runwayClear or 150
	local function ok(x, y)
		for _, s in ipairs(runways) do
			if segmentDistance(x, y, s) < s[5] + clear then
				return false
			end
		end
		local here = surface(x, y)
		if here ~= nil and here ~= SURF.LAND then
			return false
		end
		for i = 0, 7 do
			local a = i * math.pi / 4
			local s = surface(x + math.cos(a) * 60, y + math.sin(a) * 60)
			if s ~= nil and s == SURF.RUNWAY then
				return false
			end
		end
		return true
	end
	if ok(pos.x, pos.y) then
		return pos
	end
	for radius = 150, cfg.searchRadius or 900, 150 do
		for i = 0, 15 do
			local a = i * math.pi / 8
			local x, y = pos.x + math.cos(a) * radius, pos.y + math.sin(a) * radius
			if ok(x, y) then
				A.stats.heliOffRunway = (A.stats.heliOffRunway or 0) + 1
				return { x = x, y = y }
			end
		end
	end
	return pos
end

-- After the drop (A.checkAirlift): once the helicopter has landed, or despawnSeconds
-- after it arrived, it leaves DCS where it is and its airframe goes back to its
-- squadron's stock (MOOSE OPSGROUP:ReturnToLegion: LEGION:AddAsset, which despawns
-- the group and stops its FLIGHTGROUP). The mission is cancelled a tick later, when
-- no group is left (AUFTRAG:onafterCancel calls it done).
function A.despawnAirlift(entry, now)
	local cfg = RC.config.air.airlift
	if entry.despawned then
		if not entry.despawnCancelled and now - entry.despawned >= 2 then
			entry.despawnCancelled = true
			cancelMissions(entry, "it delivered its cargo and was despawned where it landed")
		end
		return
	end
	local landed = false
	for _, name in ipairs(entry.groups) do
		local ok, group = pcall(Group.getByName, name)
		local unit = ok and group and group:isExist() and group:getUnits()[1]
		if unit then
			local okA, inAir = pcall(unit.inAir, unit)
			landed = landed or (okA and inAir == false)
		end
	end
	if not landed and not entry.unload and now - (entry.deliveredAt or now) < (cfg.despawnSeconds or 240) then
		return
	end
	local returned = 0
	if entry.opsGroup then
		returned = pcall(entry.opsGroup.ReturnToLegion, entry.opsGroup) and 1 or 0
	end
	for _, mission in ipairs(entry.opsGroup and {} or entry.missions) do
		local okG, groups = pcall(mission.GetOpsGroups, mission)
		for _, og in pairs((okG and type(groups) == "table") and groups or {}) do
			if og.ReturnToLegion and pcall(og.ReturnToLegion, og) then
				returned = returned + 1
			end
		end
	end
	entry.despawned = now
	A.stats.airliftsDespawned = (A.stats.airliftsDespawned or 0) + returned
	D.log(string.format("air: %s airlift %s to %s despawned after its drop (%s), back to its squadron",
		entry.package.side, entry.heli and "helicopter" or "plane", tostring(entry.airlift.name), landed and "landed" or "time up"))
end
A.liftNote = {} -- "side|kind" -> when "nothing available" was last logged

-- Helicopter and transport flights are sent outside the planner; they have their
-- own cap (air.maxExtraFlightsPerSide) and do not use up package slots.
function A.isExtra(entry)
	return entry.airlift ~= nil or entry.extra == true
end

-- Supply flights have their own limit (air.maxSupplyFlightsPerSide) and do not use
-- the slots of attack helicopters and troop lifts (in Black Sea, where the gunship
-- squadrons also lift troops, supply flights left no slot for helicopter CAS).
local SUPPLY_KIND = { supplies = true, frontSupply = true, longHaul = true, vehicles = true } -- (vehicles: bought ones on a long drive)

-- May a transport plane serve this request? Supplies: only an airfield, whose runway is
-- in order (owner, 2026-12-29: "dont have planes resupply farps or fobs").
function A.planeServes(request)
	if request.planeAllowed == false then
		return false
	end
	if not SUPPLY_KIND[request.kind or "supplies"] then
		return true
	end
	local cp = request.destination
	return cp ~= nil and cp.type == "airbase" and cp.airbaseName ~= nil and not cp.runwayDamaged
end

-- CAP on demand: aircraft kept free for `side`'s first CAP while it has none queued
-- or flying (commander.cap.reserveAircraft), else 0.
-- CAP on demand: the CAPs `side` should have and has not queued or up: its first
-- one, and one over each carrier or LHA with a free CAP squadron (cap.fleetStanding).
function A.missingCaps(side)
	local capc = RC.config.commander.cap
	if not (capc and capc.onDemand) then
		return 0
	end
	local over, any = {}, false
	for _, entry in ipairs(A.active) do
		if entry.package.side == side and entry.package.task == "BARCAP" and not A.isExtra(entry) and not entry.cancelled then
			any, over[entry.package.target.id] = true, true
		end
	end
	local n = any and 0 or 1
	if capc.fleetStanding then
		for _, cp in ipairs(RC.theater.cpsOf(side)) do
			if (cp.type == "carrier" or cp.type == "lha") and not over[cp.id] then
				for _, sq in ipairs(S.squadronList) do
					if sq.cp == cp.id and sq.side == side and sq.primaryTask == "BARCAP" and A.squads[sq.id]
						and sq.owned - (sq.committed or 0) > 0 then
						n = n + 1
						break
					end
				end
			end
		end
	end
	return n
end

-- Aircraft kept free for those CAPs (helicopters and transports leave them too).
function A.capRoom(side)
	local capc = RC.config.commander.cap
	return A.missingCaps(side) * ((capc and capc.reserveAircraft) or 4)
end

local function extraFull(side, supply)
	local n = 0
	for _, entry in ipairs(A.active) do
		if entry.package.side == side and A.isExtra(entry)
			and ((entry.airlift and SUPPLY_KIND[entry.airlift.kind or "supplies"]) or false) == (supply or false) then
			n = n + 1
		end
	end
	-- Supply flights are logistics: not scaled by the player count.
	local cap = supply and RC.config.air.maxSupplyFlightsPerSide or A.cap("extras", side)
	-- Helicopters and transports have their flight cap only: counted against the
	-- combat aircraft budget they took the aircraft the planned strikes waited for
	-- (dcs.log 2026-11-29; A.combatAircraftUsed).
	local room = n > 0 and A.loadRoom(side)
	return n >= cap or (room and room < 0) or (RC.frontfocus and RC.frontfocus.full and RC.frontfocus.full()) or false
end

local function hasTask(sq, task)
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

function A.mooseNameOf(sq)
	return mooseName(sq)
end

function A.airlift(request)
	local cfg = RC.config.air.airlift
	local slot = request.side .. "|" .. (request.kind or "supplies")
	if not (A.ready and cfg.enabled) or D.now() < (A.nextAirlift[slot] or 0)
		or extraFull(request.side, SUPPLY_KIND[request.kind or "supplies"]) then
		return false
	end
	local best, bestD, bestHeli = nil, math.huge, false
	local planes = A.planeServes(request)
	local unload = SUPPLY_KIND[request.kind or "supplies"] or false
	for _, sq in ipairs(S.squadronList) do
		local squad = A.squads[sq.id]
		local base = S.cps[sq.cp]
		local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
		-- Transport squadrons, and for troops any helicopter squadron that does air assault.
		local can = hasTask(sq, "TRANSPORT") or (request.needsHelicopter and info.helicopter and hasTask(sq, "AIR_ASSAULT"))
		if squad and base and sq.side == request.side and can and not A.padResting(sq)
			and sq.owned - (sq.committed or 0) >= 1 and RC.logistics.canFly(sq, 1, "TRANSPORT") then
			local d = RC.theater.distance(base.pos, request.pos)
			local tons = info.helicopter and (request.heliTons or cfg.heliTons) or (request.planeTons or cfg.planeTons)
			local ok = (not request.needsHelicopter or info.helicopter)
				and (info.helicopter or planes)
				and (not info.helicopter or d <= cfg.troopRange) and d > 3000
				and (not request.canSource or request.canSource(base, tons))
			if ok and d < bestD then
				best, bestD, bestHeli = sq, d, info.helicopter and true or false
			end
		end
	end
	if not best then
		if D.now() - (A.liftNote[slot] or -1e9) >= 1800 then
			A.liftNote[slot] = D.now()
			D.log(string.format("air: %s has no free %s for %s", request.side,
				(request.needsHelicopter or not planes) and ("transport helicopter within " .. math.floor(cfg.troopRange / 1000) .. " km") or "transport aircraft",
				request.name))
		end
		return false
	end
	local squad = A.squads[best.id]
	-- A helicopter lands beside an airfield, off its runways.
	local goal = request.pos
	if bestHeli then
		goal = A.heliLandingPoint(goal)
	end
	clearSharedEnroute()
	local okBuild, mission = pcall(function()
		if bestHeli then
			-- (a supply flight stays down until it has unloaded: A.unloadTick takes it out first)
			local land = AUFTRAG:NewLANDATCOORDINATE(coordinate(goal), nil, nil, unload and cfg.groundSeconds + 240 or 90)
			-- What MOOSE meant to set, on the mission itself (km/h and metres, as
			-- SetMissionSpeed/SetMissionAltitude store them); then off the class.
			local speed, alt = rawget(AUFTRAG, "missionSpeed"), rawget(AUFTRAG, "missionAltitude")
			if land and rawget(land, "missionSpeed") == nil and speed ~= nil then
				land.missionSpeed = speed
			end
			if land and rawget(land, "missionAltitude") == nil and alt ~= nil then
				land.missionAltitude = alt
			end
			clearClassLeaks()
			return land
		end
		local orbit = AUFTRAG:NewORBIT(coordinate(goal), 8000, 250, 0, 5)
		orbit:SetDuration(600)
		return orbit
	end)
	if not okBuild or not mission then
		D.err("air: airlift mission: " .. tostring(mission))
		return false
	end
	local entry = {
		package = { side = request.side, task = "TRANSPORT",
			target = { kind = "airlift", id = "airlift-" .. tostring(D.now()), name = request.name, pos = request.pos },
			flights = { { squadron = best.id, task = "TRANSPORT", n = 1, base = best.cp } } },
		at = D.now(), missions = {}, committed = {}, groups = {}, launched = true, launchedAt = D.now(),
		airlift = request, arrivePos = goal, arriveWithin = bestHeli and 900 or cfg.landWithin, heli = bestHeli,
		unload = unload,
		tons = bestHeli and (request.heliTons or cfg.heliTons) or (request.planeTons or cfg.planeTons),
	}
	ownEnroute(mission)
	local okAdd, message = pcall(function()
		setReactions(mission, true)
		mission:SetRequiredAssets(1)
		mission:AssignSquadrons({ squad.moose })
		local payload = squad.payloads.TRANSPORT or squad.payloads.AIR_ASSAULT or squad.fallback
		if payload then
			mission:AddRequiredPayload(payload)
		end
		mission.rcEntry = entry
		mission.rcTask = "TRANSPORT"
		mission.rcSquadron = best.id
		A.setStart(squad) -- (air.airStartNearPlayers)
		squad.wing:AddMission(mission)
	end)
	if not okAdd then
		D.err("air: airlift launch: " .. tostring(message))
		return false
	end
	entry.missions[1] = mission
	entry.committed[1] = { sq = best, n = 1 }
	commit(best, 1)
	RC.logistics.sortie(best, 1, "TRANSPORT")
	if request.onLaunch then
		D.try("airlift load", request.onLaunch, S.cps[best.cp], entry.tons)
	end
	A.active[#A.active + 1] = entry
	A.nextAirlift[slot] = D.now() + cfg.cooldown
	A.stats.airlifts = (A.stats.airlifts or 0) + 1
	D.log(string.format("air: %s airlift by %s (%s) to %s", request.side, best.name, bestHeli and "helicopter" or "plane", request.name))
	return true
end

-- Retribution's PlanAirAssault (rc_commander): a transport helicopter lands an
-- infantry squad 400 m from the centre of an undefended enemy or neutral base, on the
-- side toward the attacker's nearest base; the troops take it by the capture rule
-- (rc_ground). One per target every airAssault.cooldownMinutes.
A.assaultAt = {}
function A.airAssault(package)
	local cfg = RC.config.commander.airAssault or {}
	local side = package.side
	local cp = S.cps[package.target.id]
	if not cp or cp.owner == side then
		return false
	end
	local key = side .. "|" .. tostring(cp.id)
	if D.now() < (A.assaultAt[key] or 0) then
		return false
	end
	local from, best = nil, math.huge
	for _, other in ipairs(RC.theater.cpsOf(side)) do
		local d = RC.theater.distance(other.pos, cp.pos)
		if other.type ~= "offmap" and d < best then
			from, best = other, d
		end
	end
	local lz = cp.pos
	if from and best > 1 then
		lz = { x = cp.pos.x + (from.pos.x - cp.pos.x) / best * 400, y = cp.pos.y + (from.pos.y - cp.pos.y) / best * 400 }
	end
	local ok = A.airlift({
		side = side, pos = lz, name = "air assault on " .. cp.name, needsHelicopter = true, kind = "assault",
		onArrive = function()
			if cp.owner ~= side and RC.ground.undefended(cp) then
				RC.ground.spawnAssault(side, cp, lz)
			end
		end,
	})
	if ok then
		A.assaultAt[key] = D.now() + (cfg.cooldownMinutes or 45) * 60
		A.stats.airAssaults = (A.stats.airAssaults or 0) + 1
		D.log(string.format("air: %s air assault on %s", side, cp.name))
	end
	return ok
end

-- Attack helicopters over a front. `request`: { side, pos, name }. They are sent
-- outside the package planner: one flight per side every heliCas.cooldown, from
-- the nearest helicopter squadron that flies CAS and is within heliCas.range.
A.nextHeliCas = {}

function A.heliCas(request)
	local cfg = RC.config.air.heliCas
	if not (A.ready and cfg.enabled) or D.now() < (A.nextHeliCas[request.side] or 0) or extraFull(request.side) then
		return false
	end
	local best, bestD = nil, cfg.range
	for _, sq in ipairs(S.squadronList) do
		local squad = A.squads[sq.id]
		local base = S.cps[sq.cp]
		local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
		if squad and base and sq.side == request.side and info.helicopter and hasTask(sq, "CAS")
			and not A.padResting(sq) and sq.owned - (sq.committed or 0) >= 1 and RC.logistics.canFly(sq, 1, "CAS") then
			local d = RC.theater.distance(base.pos, request.pos)
			if d < bestD then
				best, bestD = sq, d
			end
		end
	end
	if not best then
		return false
	end
	local squad = A.squads[best.id]
	local groups, n = requiredAssets(best, squad, math.min(cfg.flight, best.owned - (best.committed or 0)))
	clearSharedEnroute()
	local okBuild, mission = pcall(function()
		local cas = AUFTRAG:NewCASENHANCED(zoneAround("RC HELI CAS " .. request.name, request.pos, RC.config.air.casRadius))
		cas:SetDuration(cfg.duration)
		return cas
	end)
	if not okBuild or not mission then
		D.err("air: helicopter CAS mission: " .. tostring(mission))
		return false
	end
	ownEnroute(mission)
	local entry = {
		package = { side = request.side, task = "CAS",
			target = { kind = "front", id = "helicas-" .. tostring(D.now()), name = request.name, pos = request.pos },
			flights = { { squadron = best.id, task = "CAS", n = n, base = best.cp } } },
		at = D.now(), missions = {}, committed = {}, groups = {}, launched = true, launchedAt = D.now(), extra = true,
	}
	local okAdd, message = pcall(function()
		setReactions(mission, false)
		mission:SetRequiredAssets(groups)
		mission:AssignSquadrons({ squad.moose })
		local payload = squad.payloads.CAS or squad.payloads.BAI or squad.payloads.ARMED_RECON or squad.fallback
		if payload then
			mission:AddRequiredPayload(payload)
		end
		mission.rcEntry = entry
		mission.rcTask = "CAS"
		A.setStart(squad) -- (air.airStartNearPlayers)
		squad.wing:AddMission(mission)
	end)
	if not okAdd then
		D.err("air: helicopter CAS launch: " .. tostring(message))
		return false
	end
	entry.missions[1] = mission
	entry.committed[1] = { sq = best, n = n }
	commit(best, n)
	RC.logistics.sortie(best, n, "CAS")
	A.active[#A.active + 1] = entry
	A.nextHeliCas[request.side] = D.now() + cfg.cooldown
	A.stats.heliCas = (A.stats.heliCas or 0) + 1
	D.log(string.format("air: %s sends %d %s from %s to support %s", request.side, n, best.aircraft, S.cps[best.cp].name, request.name))
	return true
end

-- Hunters (rc_commander.huntKill; idea from Foothold): `side` sends a pair of
-- fighters after the player in `playerUnit`. From the nearest squadron of the side
-- that flies BARCAP or interception from an airfield or ship between hunter.minNm and
-- hunter.maxNm away, with the aircraft free and within the side's aircraft budget.
-- MOOSE AUFTRAG:NewINTERCEPT on the player's group. Returns true when sent.
function A.hunt(side, playerUnit, playerName)
	local cfg = RC.config.commander.hunter
	if not (A.ready and cfg and AUFTRAG and AUFTRAG.NewINTERCEPT and GROUP) then
		return false
	end
	local okP, p = pcall(function() return playerUnit:getPoint() end)
	local okU, unitName = pcall(function() return playerUnit:getName() end)
	local okG, groupName = pcall(function() return playerUnit:getGroup():getName() end)
	if not (okP and p and okU and unitName and okG and groupName) then
		return false
	end
	local pos = { x = p.x, y = p.z }
	-- (lone-player guard: a lone player over their own ground gets a pair at most)
	local flight = cfg.flight
	local room = RC.gci and RC.gci.launchRoom and RC.gci.launchRoom(side, pos)
	if room ~= nil and room < flight then
		if room < 2 then
			RC.gci.stats.launchHeld = (RC.gci.stats.launchHeld or 0) + 1
			D.log("air: " .. side .. " sends no hunter after " .. tostring(playerName) .. ": alone over own ground, enough fighters there")
			return false
		end
		flight = room
		RC.gci.stats.launchCut = (RC.gci.stats.launchCut or 0) + 1
	end
	if A.combatAircraftUsed(side) + flight > A.aircraftBudget(side) then
		D.log("air: " .. side .. " has no aircraft to spare to hunt " .. tostring(playerName))
		return false
	end
	local best, bestD = nil, cfg.maxNm * 1852
	for _, sq in ipairs(S.squadronList) do
		local squad = A.squads[sq.id]
		local base = S.cps[sq.cp]
		local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
		if squad and base and sq.side == side and not info.helicopter and base.owner == side
			and (hasTask(sq, "BARCAP") or hasTask(sq, "INTERCEPTION"))
			and sq.owned - (sq.committed or 0) >= flight and RC.logistics.canFly(sq, flight, "BARCAP") then
			local d = RC.theater.distance(base.pos, pos)
			if d >= cfg.minNm * 1852 and d < bestD then
				best, bestD = sq, d
			end
		end
	end
	if not best then
		return false
	end
	local squad = A.squads[best.id]
	local okT, target = pcall(function()
		return GROUP:FindByName(groupName) or (_DATABASE and _DATABASE.AddGroup and _DATABASE:AddGroup(groupName))
	end)
	if not okT or not target then
		D.warn("air: hunt for " .. tostring(playerName) .. ": MOOSE has no group " .. tostring(groupName))
		return false
	end
	local groups, n = requiredAssets(best, squad, flight)
	clearSharedEnroute()
	local okBuild, mission = pcall(AUFTRAG.NewINTERCEPT, AUFTRAG, target)
	if not okBuild or not mission then
		D.err("air: hunt mission: " .. tostring(mission))
		return false
	end
	ownEnroute(mission)
	local entry = {
		package = { side = side, task = "INTERCEPTION",
			target = { kind = "player", id = "hunt-" .. tostring(playerName), name = tostring(playerName), pos = pos,
				unit = unitName, player = playerName },
			flights = { { squadron = best.id, task = "INTERCEPTION", n = n, base = best.cp } } },
		at = D.now(), missions = {}, committed = {}, groups = {}, launched = true, launchedAt = D.now(), extra = true,
		hunt = playerName,
	}
	local okAdd, message = pcall(function()
		setReactions(mission, false)
		mission:SetRequiredAssets(groups)
		mission:AssignSquadrons({ squad.moose })
		local payload = squad.payloads.INTERCEPTION or squad.payloads.BARCAP or squad.fallback
		if payload then
			mission:AddRequiredPayload(payload)
		end
		mission.rcEntry = entry
		mission.rcTask = "INTERCEPTION"
		A.setStart(squad) -- (air.airStartNearPlayers)
		squad.wing:AddMission(mission)
	end)
	if not okAdd then
		D.err("air: hunt launch: " .. tostring(message))
		return false
	end
	entry.missions[1] = mission
	entry.committed[1] = { sq = best, n = n }
	commit(best, n)
	RC.logistics.sortie(best, n, "BARCAP")
	A.active[#A.active + 1] = entry
	A.stats.hunts = (A.stats.hunts or 0) + 1
	local aircraft = (S.data.unitTypes.aircraft[best.aircraft] or {}).displayName or best.aircraft
	D.log(string.format("air: %s sends %d %s from %s to hunt %s (%.0f NM away)", side, n, best.aircraft,
		S.cps[best.cp].name, tostring(playerName), bestD / 1852))
	local playerSide = (side == "blue") and "red" or "blue"
	if not RC.config.commander.hunter.notify then
		return true
	end
	pcall(trigger.action.outTextForCoalition, D.sideId(playerSide), string.format(
		"%s: the enemy is scrambling %d %s from %s to hunt you down. Watch your six.",
		tostring(playerName), n, tostring(aircraft), S.cps[best.cp].name), 20)
	return true
end

-- The transport of an airlift that is still flying (or standing): its DCS unit, or nil.
function A.transportUnit(entry)
	for _, name in ipairs(entry.groups) do
		local ok, group = pcall(Group.getByName, name)
		if ok and group and group:isExist() then
			local units = group:getUnits()
			if units and units[1] then
				return units[1], name
			end
		end
	end
	return nil
end

local function opsGroupOf(entry)
	for _, mission in ipairs(entry.missions) do
		local ok, groups = pcall(mission.GetOpsGroups, mission)
		for _, og in pairs((ok and type(groups) == "table") and groups or {}) do
			return og
		end
	end
	return nil
end

-- A supply plane near its airfield: its MOOSE flight gets that field as its destination
-- and its mission ends, so MOOSE lands it there (FLIGHTGROUP:_CheckGroupDone -> RTB to
-- the destination base). MOOSE takes a flight of an airwing out one second after it has
-- parked (onafterArrived): not this one, A.unloadTick does when it has unloaded.
function A.landTransport(entry, airbaseName, why)
	local og = entry.opsGroup or opsGroupOf(entry)
	local airbase = airbaseName and AIRBASE and AIRBASE:FindByName(airbaseName)
	if not (og and airbase and og.SetDestinationbase) then
		return false
	end
	entry.opsGroup = og
	og:SetDestinationbase(airbase)
	og.onafterArrived = function() end
	entry.assets = entry.assets or {}
	for _, mission in ipairs(entry.missions) do
		for _, asset in pairs(type(mission.assets) == "table" and mission.assets or {}) do
			table.insert(entry.assets, asset)
		end
	end
	cancelMissions(entry, why)
	for _, asset in ipairs(entry.assets) do
		asset.isReserved = true -- (its mission is over: MOOSE would give it the next one in the air, COHORT:RecruitAssets)
	end
	return true
end

-- MOOSE may use the aircraft of a landed supply plane again.
local function freeTransport(entry)
	for _, asset in ipairs(entry.assets or {}) do
		asset.isReserved = nil
	end
	entry.assets = nil
end

-- A supply flight (owner, 2026-12-29: "supply helicopters or planes should sit on the
-- ground for 3 minutes before despawning and adding supplies to the zone"): what it
-- carries counts once it has stood airlift.groundSeconds at its destination.
function A.unloadTick(entry, now)
	local cfg = RC.config.air.airlift
	local unit = A.transportUnit(entry)
	local p = unit and unit:getPoint()
	if not p then
		return
	end
	local request, cp = entry.airlift, entry.airlift.destination
	local close = RC.theater.distance({ x = p.x, y = p.z }, entry.arrivePos)
	local okA, inAir = pcall(unit.inAir, unit)
	if okA and inAir ~= false then
		entry.flew, entry.landedAt = true, nil
		if not entry.heli then
			if cp and cp.owner ~= request.side and entry.landing ~= "home" then
				-- Its airfield fell: home, with what it carries. (MOOSE takes it in there.)
				local home = S.cps[entry.package.flights[1].base]
				if home and home.airbaseName and A.landTransport(entry, home.airbaseName, "its destination was lost") then
					entry.opsGroup.onafterArrived = nil
					freeTransport(entry)
					entry.unload, entry.landing = false, "home"
					local airbase = AIRBASE:FindByName(home.airbaseName)
					pcall(entry.opsGroup.RTB, entry.opsGroup, airbase)
				end
			elseif not entry.landing and close <= cfg.planeTurnIn then
				entry.landing = A.landTransport(entry, cp and cp.airbaseName, "it lands to unload") and "there" or nil
			end
			return
		end
		if close > entry.arriveWithin then
			entry.nearAt = nil
			return
		end
		entry.nearAt = entry.nearAt or now
		if now - entry.nearAt < cfg.hoverSeconds then
			return
		end
	elseif not entry.flew or close > entry.arriveWithin then
		return -- (still at its own base)
	else
		if not entry.landedAt then
			entry.landedAt = now
			D.log(string.format("air: %s airlift %s to %s is down and unloads (%d s)", request.side,
				entry.heli and "helicopter" or "plane", tostring(request.name), cfg.groundSeconds))
		end
		if now - entry.landedAt < cfg.groundSeconds then
			return
		end
	end
	entry.delivered, entry.deliveredAt = true, now
	D.try("airlift arrival", request.onArrive, entry.tons)
	A.stats.airliftsArrived = (A.stats.airliftsArrived or 0) + 1
	freeTransport(entry)
	A.despawnAirlift(entry, now) -- (with its mission over MOOSE would send it home)
end

-- Has a troop lift reached its destination? Then the troops are down.
function A.checkAirlift(entry)
	for _, name in ipairs(entry.groups) do
		local ok, group = pcall(Group.getByName, name)
		if ok and group and group:isExist() then
			local units = group:getUnits()
			local p = units and units[1] and units[1]:getPoint()
			if p and RC.theater.distance({ x = p.x, y = p.z }, entry.arrivePos or entry.airlift.pos) <= entry.arriveWithin then
				entry.delivered = true
				entry.deliveredAt = D.now()
				D.try("airlift arrival", entry.airlift.onArrive, entry.tons)
				A.stats.airliftsArrived = (A.stats.airliftsArrived or 0) + 1
				return
			end
		end
	end
end

function A.start()
	if not RC.config.air.enabled then
		D.log("air: switched off in the config")
		return
	end
	-- Bases that changed hands in an earlier mission need the new owner's warehouse
	-- object before their airwing can be built.
	local created = false
	if AIRWING then
		for _, cp in ipairs(S.cpList) do
			if (cp.type == "airbase" or cp.type == "fob") and cp.owner ~= "neutral" and cp.src.mooseWarehouse
				and A.warehouseName(cp) ~= cp.src.mooseWarehouse then
				local _, made = A.ensureWarehouse(cp)
				created = created or made
			end
		end
	end
	D.try("warehouses", A.stockAllWarehouses)
	local function go()
		if not A.setup() then
			return
		end
		for _, side in ipairs({ "blue", "red" }) do
			A.assign(side, RC.commander.packages[side])
		end
		D.every("air", RC.config.air.tickSeconds, A.tick)
	end
	if created then
		D.every("air setup", 5, function()
			go()
			return false
		end, 5)
	else
		go()
	end
end
