-- rc_names: readable names for the AI groups the commanders send out (owner
-- 2026-12-01: "more human readable group or unit names for ai so people know what
-- they are tasked to do but they still are controllable by the commanders").
--
-- What players see (F10 map, Combined Arms, Tacview, LotATC, dcs.log):
--   ground  "Blue Tanks - Sochi-Adler front #12"      line, reinforcements, infantry
--           "Red Artillery - Kobuleti front #7"        fire support
--           "Blue Supply convoy - to Gudauta #31"      supply trucks
--           "Red Attack convoy - to Gudauta #33", "Blue Artillery convoy - Sochi-Adler front #34"
--           "Red Roadblock - Kutaisi road #9", "Blue Repair crew - ALLIGATOR #40",
--           "Red Motorpool crew - Kobuleti front #22", "Blue Air assault - Gudauta #5",
--           "Red IFVs intercept - Senaki-Kolkhi front #18"
--   air     "Red CAP Kutaisi RCSQ007_AID-12"           (airwing flights)
--           "Blue Strike ALLIGATOR ramp 3#001"         (ramp starts, rc_air)
--
-- The commanders still control every group: the code finds ground groups through
-- RC.ground.groups / unitGroup (keyed by whatever name the group got) and never by
-- parsing it, and air flights through the airwing. Air names keep their MOOSE tail
-- "<squadron>_AID-<n>" whole, because MOOSE's warehouse reads the asset id from it
-- (WAREHOUSE:_GetIDsFromGroupName: split at "#", then "_", then "-") and MANTIS
-- finds AEW&C flights by the "<squadron>_AID" substring (rc_iads). So an air label
-- never holds "_" or "#", nor the capitals AID, WID or RID.
--
-- DCS cannot rename a group after it spawns. A name therefore says the job a group
-- keeps for its life: a reinforcement is named for the front it drives to, so it is
-- right once it joins the line. An airwing flight is named for each sortie when its
-- aircraft are requested (asset.spawngroupname is set before the warehouse spawns
-- it); an airborne flight MOOSE hands a new mission keeps its name, and
-- N.describe(name) gives its current job. names.enabled = false: the old names
-- (RC|F|<side>|<n>, <squadron>_AID-<n>, RC|RAMP|<side>|<n>).
-- MOOSE checked in Moose_.lua: WAREHOUSE:_GetIDsFromGroupName :54801, asset
-- spawngroupname set :108341 and used as the spawn alias :53010/:53562, renamed to
-- the spawned group's name :53354, LEGION:onafterMissionRequest :108121, FSM
-- OnBefore handlers :20330. Not run in DCS.

RC.names = {}
local N = RC.names
local S = RC.state

N.current = {} -- air group name -> its current job ("CAP Kutaisi"), set at request and at each new mission
N.currentCount = 0
N.MAX_CURRENT = 2000 -- (a few hundred flights a mission; past this the table starts again)

local function cfg()
	return RC.config.names or {}
end

function N.enabled()
	return cfg().enabled ~= false
end

local SIDE = { blue = "Blue", red = "Red" }

-- Retribution flight types (rc_air flight.task) as players say them.
N.AIR_TASK = {
	BARCAP = "CAP", TARCAP = "TARCAP", SWEEP = "Sweep", INTERCEPTION = "Intercept", ESCORT = "Escort",
	SEAD = "SEAD", SEAD_ESCORT = "SEAD escort", SEAD_SWEEP = "SEAD sweep", DEAD = "DEAD",
	CAS = "CAS", BAI = "BAI", STRIKE = "Strike", OCA_RUNWAY = "Runway strike", OCA_AIRCRAFT = "Airfield attack",
	ARMED_RECON = "Armed recon", ANTISHIP = "Anti-ship", INTERDICT = "Interdiction",
	AEWC = "AWACS", REFUELING = "Tanker", RECOVERY = "Recovery tanker",
	TRANSPORT = "Transport", AIR_ASSAULT = "Air assault", FERRY = "Ferry",
}

-- Ground unit classes (unitTypes.ground[...].unitClass, rc_ground record.class).
N.CLASS = {
	TANK = "Tanks", IFV = "IFVs", APC = "APCs", ATGM = "ATGMs", RECON = "Recon", AAA = "AAA",
	SHORAD = "SHORAD", MANPAD = "MANPADS", ARTILLERY = "Artillery", INFANTRY = "Infantry",
	LOGI = "Trucks", LOGISTICS = "Trucks", LAUNCHER = "Rockets", COMMAND_POST = "Command post",
}

-- One line of plain text: no control characters, no "|" (rc_ground unit names end
-- in "|<n>"), single spaces, at most `max` characters.
function N.clean(text, max)
	text = string.gsub(tostring(text or ""), "[%c|]", " ")
	text = string.gsub(text, "%s+", " ")
	text = string.gsub(text, "^ ", "")
	text = string.gsub(text, " $", "")
	max = max or cfg().maxPlace or 24
	if #text > max then
		text = string.gsub(string.sub(text, 1, max), " $", "")
	end
	return text
end

-- A label that is safe in front of MOOSE's "<squadron>_AID-<n>" (see the top).
function N.cleanAir(text)
	text = string.gsub(tostring(text or ""), "[_#]", " ")
	text = string.gsub(text, "%S+", function(word)
		if string.find(word, "[AWR]ID") then
			return string.upper(string.sub(word, 1, 1)) .. string.lower(string.sub(word, 2))
		end
		return word
	end)
	return N.clean(text, cfg().maxLabel or 40)
end

local function sideWord(side)
	return (cfg().side ~= false) and SIDE[side] or nil
end

local function join(...)
	local out = {}
	for i = 1, select("#", ...) do
		local part = select(i, ...)
		if part and part ~= "" then
			out[#out + 1] = part
		end
	end
	return table.concat(out, " ")
end

local function cpName(id)
	local cp = id and S.cps[id]
	return cp and N.clean(cp.name) or nil
end

local function frontOf(record)
	local enemy = cpName(record.enemy)
	return enemy and (enemy .. " front") or cpName(record.cp)
end

local function classWord(class)
	return N.CLASS[class or ""] or "Ground"
end

local function emplacementKind(id)
	for _, e in ipairs(S.emplacements or {}) do
		if e.id == id then
			return e.kind
		end
	end
	return nil
end

-- What a live ground group does and where, from its rc_ground record:
-- "Tanks", "Sochi-Adler front". Read again at any time, so a group that changed
-- jobs is described as it is now (N.describe).
function N.groundRole(record)
	local kind = record.kind
	if kind == "front" or kind == "reinforce" or kind == "second" or kind == "infantry" then
		return classWord(record.class), frontOf(record)
	elseif kind == "arty" then
		return "Artillery", frontOf(record)
	elseif kind == "intercept" then
		return classWord(record.class) .. " intercept", frontOf(record)
	elseif kind == "hold" then -- (rc_ground G.carryOn: no front to go to after a capture)
		local own = cpName(record.cp)
		return classWord(record.class), own and (own .. " garrison")
	elseif kind == "roadblock" then
		local own = cpName(record.cp)
		return "Roadblock", own and (own .. " road")
	elseif kind == "convoy" then
		local to = cpName(record.to)
		return "Supply convoy", to and ("to " .. to)
	elseif kind == "attackconvoy" then -- (rc_convoyops: drives into the enemy base to take it)
		local to = cpName(record.to)
		return "Attack convoy", to and ("to " .. to)
	elseif kind == "artyconvoy" then -- (rc_convoyops: shells the front from behind the line)
		local to = cpName(record.to)
		return "Artillery convoy", to and (to .. " front")
	elseif kind == "repair" then
		local objective = record.objective and S.objectives and S.objectives[record.objective]
		return "Repair crew", objective and N.clean(objective.name) or cpName(record.cp)
	elseif kind == "emplacement" then
		local ek = emplacementKind(record.emplacement)
		return (ek == "fob") and "FOB crew" or (ek == "motorpool") and "Motorpool crew" or "Forward post crew",
			frontOf(record)
	elseif kind == "assault" then
		return "Air assault", cpName(record.cp)
	end
	return classWord(record.class), cpName(record.cp)
end

-- DCS name of the `serial`-th ground group (rc_ground spawnGroup).
function N.ground(side, serial, record)
	if not N.enabled() or cfg().ground == false then
		return string.format("RC|F|%s|%d", side, serial)
	end
	local ok, what, where = pcall(N.groundRole, record or {})
	if not ok then
		what, where = "Ground", nil
	end
	local text = join(sideWord(side), what)
	if where then
		text = text .. " - " .. where
	end
	return text .. " #" .. serial
end

-- The job of an air mission: "CAP Kutaisi", "Strike ALLIGATOR", "Intercept".
function N.airJob(mission)
	if type(mission) ~= "table" then
		return nil
	end
	local task = mission.rcTask
	local job = task and (N.AIR_TASK[task] or string.lower((string.gsub(tostring(task), "_", " "))))
	if not job and mission.GetType then
		local ok, kind = pcall(mission.GetType, mission)
		job = ok and kind and tostring(kind) or nil
	end
	if not job then
		return nil
	end
	local entry = mission.rcEntry
	local target = entry and entry.package and entry.package.target or mission.rcTarget
	if type(target) == "table" and target.kind ~= "player" and target.name and cfg().target ~= false then
		job = job .. " " .. N.clean(target.name)
	end
	return job
end

-- Label of a flight of squadron `sq` on `mission`: "Red CAP Kutaisi".
function N.airLabel(mission, side)
	local job = N.airJob(mission)
	if not job then
		return nil
	end
	if not side then
		local sq = mission.rcSquadron and S.squadrons and S.squadrons[mission.rcSquadron]
		side = sq and sq.side
	end
	return N.cleanAir(join(sideWord(side), job))
end

-- MOOSE's own part of an asset's group name, whatever label it had before.
function N.mooseTail(name)
	return string.match(tostring(name or ""), "(%S+_AID%-%d+)$")
end

-- "<label> <squadron>_AID-<n>", or `name` itself when it has no MOOSE tail.
function N.airName(label, name)
	local tail = N.mooseTail(name)
	if not tail then
		return name
	end
	if not label or label == "" or not N.enabled() or cfg().air == false then
		return tail
	end
	return label .. " " .. tail
end

local function remember(groupName, job)
	if N.current[groupName] == nil then
		N.currentCount = N.currentCount + 1
		if N.currentCount > N.MAX_CURRENT then
			N.current, N.currentCount = {}, 1
		end
	end
	N.current[groupName] = job
end

-- Names the not yet spawned assets an airwing is about to request for `mission`
-- (rc_air: wing:OnBeforeMissionRequest). Spawned ones keep their name.
function N.nameAssets(mission, assets)
	if not N.enabled() or cfg().air == false then
		return 0
	end
	local label = N.airLabel(mission)
	if not label then
		return 0
	end
	local n = 0
	for _, asset in pairs(assets or (type(mission) == "table" and mission.assets) or {}) do
		if type(asset) == "table" and not asset.spawned and type(asset.spawngroupname) == "string" then
			local name = N.airName(label, asset.spawngroupname)
			if name ~= asset.spawngroupname then
				asset.spawngroupname = name
				n = n + 1
			end
			remember(name, N.airJob(mission))
		end
	end
	return n
end

-- The ramp-start alias of a flight (rc_air A.rampSpawn): MOOSE SPAWN adds "#001".
-- `entry` is its queued package, `task` the flight's task.
function N.rampAlias(side, serial, entry, task)
	if not N.enabled() or cfg().air == false then
		return string.format("RC|RAMP|%s|%d", side, serial)
	end
	local label = N.airLabel({ rcTask = task, rcEntry = entry }, side) or N.cleanAir(SIDE[side] or tostring(side))
	return label .. " ramp " .. serial
end

-- An air group started on `mission` (rc_air onOpsGroup): remember its job.
function N.noteMission(groupName, mission)
	local job = N.airJob(mission)
	if groupName and job then
		remember(groupName, job)
	end
end

-- What a group does now, in words: "Tanks - Sochi-Adler front", "CAP Kutaisi".
function N.describe(groupName)
	local record = RC.ground and RC.ground.groups and RC.ground.groups[groupName]
	if record then
		local what, where = N.groundRole(record)
		return where and (what .. " - " .. where) or what
	end
	return N.current[groupName]
end

