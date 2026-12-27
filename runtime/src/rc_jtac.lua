-- rc_jtac: JTACs players call in (Foothold's JTAC, zoneCommanderv2 :7366;
-- docs/research/f10_qol_ideas.md idea 2).
--
-- A player places an F10 map mark (own coalition) with the text "jtac here", at any
-- time (owner: no menu step): the JTAC starts there and orbits over the mark (owner:
-- not tied to bases). Both sides can call them, whatever the era or faction (owner
-- 2026-12-02: "make jtacs work for all eras and factions using the same reaper
-- drone"); up to jtac.maxPerSide at a time (Foothold: 2), a new one replacing the
-- oldest. Every JTAC is the same drone, jtac.droneType (MQ-9 Reaper), even where the
-- faction has no JTAC or another JTAC aircraft (Retribution has_jtac / jtac_unit,
-- exported as hasJtac / jtacUnit: kind = "faction" and sides = "auto" go back to
-- those). Unlike Foothold's it is visible and can be shot down. A lost JTAC does
-- not come back by itself (owner 2026-12-02: "when the jtac dies do not auto respawn
-- it but keep the cooldown"): its slot stays shut for jtac.lostCooldownSeconds, then
-- a player calls the next one with a "jtac here" mark.
-- It leaves when sent home, when replaced, or jtac.idleSeconds after the side's last
-- player left. JTACs do not come back after a restart (owner).
--
-- Foothold's functions, per JTAC in its own F10 menu "JTAC n: <place>" (top level, owner):
--   Target report (type, place, moving, code, DDM / DMS / MGRS, altitude), 9-line,
--   Next target (a random other one), Select target (the list of what it sees),
--   Smoke on target (50-100 m off, "target is 70 m north of the smoke"),
--   Smoke colour, Flare on target (20-40 m off), Illuminate target,
--   Priority (SAM, armour, infantry, support; cleared when none is in sight),
--   Laser code (dialled digit by digit, 1111-1788), Send home.
-- After a kill: "kill confirmed", the next target 5 s later. Map marks: "jtac 1511" /
-- "jtac-code:1511" (Foothold's), "jtac smoke", "jtac flare", "jtac illum", "jtac next",
-- "jtac report" (the nearest JTAC to the mark).
-- Off by default (owner: the fog of war shows them anyway; jtac.marks = true): owner
-- decision D1, besides the text, every enemy group it sees gets a coalition-only
-- F10 mark ("JTAC Axeman 1: T-72B x3, seen 14:32") that goes after jtac.markSeconds
-- without a sighting. These are the only unit marks the script draws (plan 12).
--
-- What it sees: the enemy front groups (RC.ground.groups) and every other enemy ground
-- unit near it (world.searchObjects: base defences), within range and line of sight.
-- Raw DCS API: coalition.addGroup (airplane with an Orbit task, or a vehicle),
-- Spot.createLaser / createInfraRed, setPoint / setCode / destroy, land.isVisible,
-- land.getHeight, world.searchObjects, coord.LOtoLL / LLtoMGRS, trigger.action.smoke /
-- signalFlare / illuminationBomb / markToCoalition, missionCommands.removeItemForCoalition.
-- NOT TESTED IN DCS: the drone spawn (air start at its station), its orbit, lasing,
-- world.searchObjects for base defences.
-- Cost: a check every jtac.checkSeconds per JTAC (targets in range, one line-of-sight
-- test per unit); the laser refresh every jtac.laseSeconds is one position read.

RC.jtac = {}
local J = RC.jtac
local D = RC.dcs
local S = RC.state
local T = RC.theater

local NM = 1852
local FT = 0.3048

J.slots = { blue = {}, red = {} } -- slot -> JTAC record
J.down = { blue = {}, red = {} } -- slot -> time it opens again, after its JTAC was lost
J.lastPlayers = { blue = -1e9, red = -1e9 } -- last time the side had a player in a slot
J.roots = {} -- side -> true when its JTAC menus are made (each "JTAC n" sits right on the F10 menu, owner)
J.serial = 0
J.stats = { spawned = 0, lost = 0, kills = 0, lased = 0, marks = 0, smoke = 0, flare = 0, illum = 0, called = 0 }

local function cfg()
	return RC.config.jtac
end

local function store()
	S.jtac = S.jtac or {}
	S.jtac.codes = S.jtac.codes or {}
	S.jtac.priority = S.jtac.priority or {}
	S.jtac.smoke = S.jtac.smoke or {}
	S.jtac.active = S.jtac.active or {}
	S.jtac.active.blue = S.jtac.active.blue or {}
	S.jtac.active.red = S.jtac.active.red or {}
	return S.jtac
end

local function say(side, text, seconds)
	D.try("outTextForCoalition", trigger.action.outTextForCoalition, D.sideId(side), text, seconds or 15)
end

-- Target classes (data file unitClass) and their default rank (lower is lased first).
local CLASS_GROUP = {
	SHORAD = "ad", AAA = "ad", MANPAD = "ad", SEARCH_RADAR = "ad", TRACK_RADAR = "ad", SEARCH_TRACK_RADAR = "ad",
	TELAR = "ad", LAUNCHER = "ad", SPECIALIZED_RADAR = "ad", EARLY_WARNING_RADAR = "ad",
	TANK = "armour", IFV = "armour", APC = "armour", ATGM = "armour", RECON = "armour",
	ARTILLERY = "artillery", MISSILE = "artillery",
	INFANTRY = "infantry",
}
local GROUP_RANK = { ad = 1, armour = 2, artillery = 3, other = 4, infantry = 5 }
-- Foothold's priority menu (SAM, Armor, Infantry, Support).
J.PRIORITIES = {
	{ id = "ad", name = "SAM / air defence" },
	{ id = "armour", name = "Armour" },
	{ id = "infantry", name = "Infantry" },
	{ id = "support", name = "Support (artillery, trucks)" },
}
local SMOKE_NAMES = { [0] = "green", [1] = "red", [2] = "white", [3] = "orange", [4] = "blue" }
J.SMOKE_NAMES = SMOKE_NAMES

local function matchesPriority(kind, priority)
	return kind == priority or (priority == "support" and (kind == "artillery" or kind == "other"))
end

local function classOf(variant)
	local info = S.data.unitTypes.ground[variant]
	return info and info.unitClass or "OTHER", info and info.name or tostring(variant)
end

local function groupOfClass(class)
	return CLASS_GROUP[class] or "other"
end

-- DCS type name -> data file variant, for units found by world.searchObjects.
local typeIndex
local function variantOfType(typeName)
	if not typeIndex then
		typeIndex = {}
		for variant, info in pairs(S.data.unitTypes.ground) do
			if info.dcsType and not typeIndex[info.dcsType] then
				typeIndex[info.dcsType] = variant
			end
		end
	end
	return typeIndex[typeName]
end

-- DCS attributes for a unit the data file does not know (Foothold sorts by them).
local ATTRIBUTE_CLASS = {
	{ "SAM TR", "TRACK_RADAR" }, { "IR Guided SAM", "SHORAD" }, { "SAM SR", "SEARCH_RADAR" }, { "AAA", "AAA" },
	{ "Tanks", "TANK" }, { "IFV", "IFV" }, { "APC", "APC" }, { "Artillery", "ARTILLERY" }, { "Infantry", "INFANTRY" },
}
local function classOfUnit(unit)
	local okT, typeName = pcall(unit.getTypeName, unit)
	typeName = okT and typeName or "?"
	local variant = variantOfType(typeName)
	if variant then
		return classOf(variant)
	end
	if unit.hasAttribute then
		for _, pair in ipairs(ATTRIBUTE_CLASS) do
			local ok, has = pcall(unit.hasAttribute, unit, pair[1])
			if ok and has then
				return pair[2], typeName
			end
		end
	end
	return "OTHER", typeName
end

-- DCS laser codes: 4 digits, first 1, second 1-7, third and fourth 1-8 (1113 for FC3).
function J.validCode(n)
	n = tonumber(n)
	if not n or n ~= math.floor(n) or n < 1111 or n > 1788 then
		return false
	end
	local d2, d3, d4 = math.floor(n / 100) % 10, math.floor(n / 10) % 10, n % 10
	return d2 >= 1 and d2 <= 7 and d3 >= 1 and d3 <= 8 and d4 >= 1 and d4 <= 8
end

function J.sideEnabled(side)
	local c = cfg()
	if not c.enabled then
		return false
	end
	local want = c.sides[side]
	if want == "auto" then
		local faction = S.data.factions[side]
		return faction ~= nil and faction.hasJtac == true
	end
	return want == true
end

-- Internal fuel (kg) of drones the campaign's data file may not list.
local DRONE_FUEL = { ["MQ-9 Reaper"] = 1300, ["RQ-1A Predator"] = 300, ["WingLoong-I"] = 1100 }

-- The data file's entry for the aircraft with DCS type `dcsType` (nil when no faction uses it).
local function aircraftOfType(dcsType)
	local list = S.data.unitTypes.aircraft or {}
	if list[dcsType] and list[dcsType].dcsType == dcsType then
		return list[dcsType]
	end
	for _, info in pairs(list) do
		if info.dcsType == dcsType then
			return info
		end
	end
	return nil
end

function J.droneType()
	local t = cfg().droneType
	return (type(t) == "string" and t ~= "") and t or "MQ-9 Reaper"
end

-- "drone" with its DCS type, or "ground" with its vehicle variant.
-- kind "drone" (default): jtac.droneType for every side and era. "faction" ("auto",
-- older configs): the faction's own JTAC aircraft, else a ground JTAC. "ground".
function J.kindFor(side)
	local c = cfg()
	local faction = S.data.factions[side] or {}
	if c.kind ~= "ground" and c.kind ~= "faction" and c.kind ~= "auto" then
		local dcsType = J.droneType()
		local info = aircraftOfType(dcsType)
		return "drone", dcsType, info or { dcsType = dcsType, fuelMax = DRONE_FUEL[dcsType] }
	end
	local plane = faction.jtacUnit and S.data.unitTypes.aircraft[faction.jtacUnit]
	if c.kind ~= "ground" and plane then
		return "drone", plane.dcsType, plane
	end
	local pick
	for _, variant in ipairs(faction.frontlineUnits or {}) do
		local info = S.data.unitTypes.ground[variant]
		if info and info.unitClass == "RECON" then
			pick = variant
			break
		end
	end
	pick = pick or (faction.logisticsUnits or {})[1] or (faction.frontlineUnits or {})[1]
	local info = pick and S.data.unitTypes.ground[pick]
	return "ground", info and info.dcsType or nil, info
end

local function frontKey(cp, enemy)
	return "front|" .. cp.id .. "|" .. enemy.id
end

-- The side's fronts: the main effort first, then by name.
function J.fronts(side)
	local list = {}
	for _, cp in ipairs(T.cpsOf(side)) do
		for _, enemy in ipairs(T.frontEnemies(cp)) do
			list[#list + 1] = { cp = cp, enemy = enemy, key = frontKey(cp, enemy) }
		end
	end
	local focus = RC.commander.focusOf and RC.commander.focusOf(side)
	local focusId = focus and focus.cp
	table.sort(list, function(a, b)
		local fa = (a.enemy.id == focusId or a.cp.id == focusId) and 0 or 1
		local fb = (b.enemy.id == focusId or b.cp.id == focusId) and 0 or 1
		if fa ~= fb then
			return fa < fb
		end
		return a.key < b.key
	end)
	return list
end

-- Fronts and enemy front bases (kept for other helpers; JTACs go to marks): each front and each enemy
-- front base (Foothold's enemy zones, front first). { key, kind = "front"|"base", cp, enemy, label }.
function J.areas(side)
	local out, bases = {}, {}
	for _, f in ipairs(J.fronts(side)) do
		out[#out + 1] = { key = f.key, kind = "front", cp = f.cp.id, enemy = f.enemy.id,
			label = "Front: " .. f.cp.name .. " > " .. f.enemy.name }
		if not bases[f.enemy.id] then
			bases[f.enemy.id] = true
			out[#out + 1] = { key = "base|" .. f.enemy.id, kind = "base", cp = f.cp.id, enemy = f.enemy.id,
				label = "Base: " .. f.enemy.name }
		end
	end
	return out
end

function J.area(side, key)
	for _, a in ipairs(J.areas(side)) do
		if a.key == key then
			return a
		end
	end
	return nil
end

function J.areaName(area)
	if area.kind == "base" then
		return S.cps[area.enemy].name .. " base"
	end
	return S.cps[area.cp].name .. " > " .. S.cps[area.enemy].name .. " front"
end

local function playersOf(side)
	if not (coalition and coalition.getPlayers) then
		return 0
	end
	local ok, list = pcall(coalition.getPlayers, D.sideId(side))
	return (ok and type(list) == "table") and #list or 0
end

local function dist2(a, b)
	local dx, dy = a.x - b.x, a.y - b.y
	return math.sqrt(dx * dx + dy * dy)
end

-- Compass bearing (x north, y east).
local function bearing(from, to)
	return math.deg(math.atan2(to.y - from.y, to.x - from.x)) % 360
end

local CARDINAL = { "N", "NE", "E", "SE", "S", "SW", "W", "NW" }
local CARDINAL_WORD = { "north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west" }
local function cardinal(deg)
	return CARDINAL[math.floor(((deg + 22.5) % 360) / 45) + 1]
end
local function cardinalWord(deg)
	return CARDINAL_WORD[math.floor(((deg + 22.5) % 360) / 45) + 1]
end

local function groundHeight(x, y, fallback)
	if land and land.getHeight then
		local ok, h = pcall(land.getHeight, { x = x, y = y })
		if ok and type(h) == "number" then
			return h
		end
	end
	return fallback or 0
end

-- Where the front line is between two control points.
local function linePoint(cp, enemy)
	local ok, line = pcall(RC.ground.linePosition, cp, enemy)
	if not ok or not line then
		line = { x = (cp.pos.x + enemy.pos.x) / 2, y = (cp.pos.y + enemy.pos.y) / 2 }
	end
	return line
end

-- The middle of an area (front: our line; base: the enemy base).
function J.center(area)
	if area.kind == "base" then
		return S.cps[area.enemy].pos
	end
	return linePoint(S.cps[area.cp], S.cps[area.enemy])
end

-- Where a JTAC is: "12 km NE of Anapa" (the nearest base of either side).
local function placeName(pos)
	local best, bestD = nil, math.huge
	for _, cp in ipairs(S.cpList) do
		if cp.type ~= "offmap" then
			local d = dist2(cp.pos, pos)
			if d < bestD then
				best, bestD = cp, d
			end
		end
	end
	if not best then
		return "the mark"
	end
	if bestD < 2000 then
		return best.name
	end
	return string.format("%.0f km %s of %s", bestD / 1000, cardinal(bearing(best.pos, pos)), best.name)
end
J.placeName = placeName

local function nameOf(rec)
	return rec.place.name
end

---------------------------------------------------------------------------
-- Spawning
---------------------------------------------------------------------------

-- Knots indicated at altFt -> knots true (UTILS.IasToTas's rule).
function J.tasKnots(kias, altFt)
	return kias * (1 + 0.017 * altFt / 1000)
end

local function callsign(side, slot)
	local list = cfg().callsigns[side] or { "JTAC" }
	return string.format("%s %d", list[(slot - 1) % #list + 1], slot)
end

local function spawnDrone(rec, dcsType, info)
	local c = cfg().drone
	local p = { x = rec.place.pos.x, y = rec.place.pos.y }
	local altFt = c.altitudeByType[dcsType] or c.altitudeFt
	local alt = altFt * FT
	-- DCS route and Orbit speeds are true airspeed in m/s. The owner asked for 100 kn
	-- indicated: TAS = IAS * (1 + 0.017 per 1000 ft), MOOSE's rule (UTILS.IasToTas,
	-- Moose_.lua :2602), so 100 KIAS is about 136 kn TAS at 21000 ft.
	local speed = J.tasKnots(c.speedKias, altFt) * 0.514444
	local name = rec.group
	local fuel = info and info.fuelMax or 1000
	local unit = {
		name = rec.unit, type = dcsType, x = p.x, y = p.y, alt = alt, alt_type = "BARO", speed = speed, heading = 0,
		skill = "High", payload = { pylons = {}, fuel = fuel, flare = 0, chaff = 0, gun = 100 },
	}
	local orbit = {
		id = "ComboTask",
		params = { tasks = { {
			number = 1, auto = false, enabled = true, id = "Orbit",
			params = { pattern = "Circle", point = { x = p.x, y = p.y }, altitude = alt, speed = speed },
		} } },
	}
	local ok = D.try("jtac drone " .. name, coalition.addGroup, S.countryId(rec.side), Group.Category.AIRPLANE, {
		name = name, task = "AFAC", x = p.x, y = p.y, units = { unit },
		route = { points = { { x = p.x, y = p.y, alt = alt, alt_type = "BARO", type = "Turning Point", action = "Turning Point",
			speed = speed, task = orbit } } },
	})
	if not ok then
		return false
	end
	D.setGroupOption(name, 0, 4) -- ROE: weapon hold
	D.setGroupOption(name, 1, 2) -- reaction to threat: evade fire
	rec.anchor = p
	rec.altFt = altFt
	return true
end

local function spawnGround(rec, dcsType)
	local want = rec.place.pos
	local p = RC.ground.groundPoint(want, want) or want
	local heading = 0
	local ok = D.addGroup(S.countryId(rec.side), Group.Category.GROUND, {
		name = rec.group, task = "Ground Nothing", x = p.x, y = p.y, visible = false, hidden = false,
		units = { { name = rec.unit, type = dcsType, x = p.x, y = p.y, heading = heading, skill = "High", playerCanDrive = false } },
		route = { points = { { x = p.x, y = p.y, type = "Turning Point", action = "Off Road", speed = 0 } } }, tasks = {},
	})
	if not ok then
		return false
	end
	D.setGroupOption(rec.group, 0, 4) -- ROE: weapon hold (it hides and watches)
	rec.anchor = p
	return true
end

function J.spawn(rec)
	local kind, dcsType, info = J.kindFor(rec.side)
	if not dcsType then
		return false
	end
	J.serial = J.serial + 1
	rec.kind = kind
	rec.dcsType = dcsType
	rec.group = string.format("RC|JTAC|%s|%d", rec.side, J.serial)
	rec.unit = rec.group .. "|1"
	local ok = (kind == "drone") and spawnDrone(rec, dcsType, info) or spawnGround(rec, dcsType)
	if not ok then
		rec.group, rec.unit = nil, nil
		return false
	end
	J.stats.spawned = J.stats.spawned + 1
	rec.spawnedAt = D.now()
	D.log(string.format("jtac: %s %s (%s %s) at %s, code %d", rec.side, rec.callsign, kind, dcsType, nameOf(rec), J.codeOf(rec)))
	say(rec.side, string.format("JTAC %s (%s) on station %s, laser code %d. Its controls: F10 > JTAC %d.",
		rec.callsign, dcsType, nameOf(rec), J.codeOf(rec), rec.slot), 20)
	return true
end

local function stopLaser(rec)
	for _, k in ipairs({ "laser", "ir" }) do
		if rec[k] then
			pcall(rec[k].destroy, rec[k])
			rec[k] = nil
		end
	end
end

local function clearMarks(rec)
	for _, m in pairs(rec.marks) do
		D.removeMark(m.id)
	end
	rec.marks = {}
end

-- Takes the JTAC out of the world (its record stays).
function J.remove(rec)
	stopLaser(rec)
	clearMarks(rec)
	if rec.group then
		local ok, group = pcall(Group.getByName, rec.group)
		if ok and group then
			pcall(group.destroy, group)
		end
	end
	rec.group, rec.unit, rec.target, rec.manual, rec.holdUntil = nil, nil, nil, nil, nil
end

---------------------------------------------------------------------------
-- Seeing and lasing
---------------------------------------------------------------------------

function J.codeOf(rec)
	return store().codes[rec.key] or cfg().codes[(rec.slot - 1) % #cfg().codes + 1]
end

function J.smokeColorOf(rec)
	return store().smoke[rec.key] or cfg().smokeColor
end

local function emitter(rec)
	if not rec.unit then
		return nil
	end
	local ok, unit = pcall(Unit.getByName, rec.unit)
	if ok and unit and unit:isExist() then
		return unit
	end
	return nil
end

local function alive(unit)
	if not unit then
		return false
	end
	local ok, exists = pcall(unit.isExist, unit)
	if not ok or not exists then
		return false
	end
	local okLife, life = pcall(unit.getLife, unit)
	return not okLife or (life or 0) >= 1
end

local function eye(rec, unit)
	local p = unit:getPoint()
	return { x = p.x, y = p.y + ((rec.kind == "ground") and 2.5 or -1), z = p.z }
end

local function inSight(from, p)
	if not (from and land and land.isVisible) then
		return true
	end
	local ok, v = pcall(land.isVisible, from, { x = p.x, y = p.y + 1.5, z = p.z })
	return not ok or v
end

-- Enemy ground units of `side`'s enemy within `radius` of `center` ({x, y}), seen from
-- `from` (vec3; nil: no line-of-sight test). Front groups first, then anything else
-- on the ground (base defences) through world.searchObjects.
-- Returns { unit = name, group = name, class, kind, typeName, point = vec3, d }.
function J.enemyUnitsNear(side, center, radius, from)
	local enemySide = T.enemy(side)
	local out, seen = {}, {}
	local function add(unitName, groupName, class, typeName, p)
		local d = dist2(center, { x = p.x, y = p.z })
		if d <= radius and inSight(from, p) then
			out[#out + 1] = { unit = unitName, group = groupName, class = class, kind = groupOfClass(class),
				typeName = typeName, point = p, d = d }
		end
	end
	for groupName, record in pairs(RC.ground.groups) do
		if record.side == enemySide then
			for unitName, variant in pairs(record.units) do
				seen[unitName] = true
				local ok, unit = pcall(Unit.getByName, unitName)
				if ok and alive(unit) then
					local class, typeName = classOf(variant)
					add(unitName, groupName, class, typeName, unit:getPoint())
				end
			end
		end
	end
	if world and world.searchObjects and Object and Object.Category and world.VolumeType then
		local enemyId = D.sideId(enemySide)
		local volume = { id = world.VolumeType.SPHERE,
			params = { point = { x = center.x, y = groundHeight(center.x, center.y), z = center.y }, radius = radius } }
		pcall(world.searchObjects, Object.Category.UNIT, volume, function(unit)
			local okN, unitName = pcall(unit.getName, unit)
			if not okN or not unitName or seen[unitName] then
				return true
			end
			seen[unitName] = true
			local okC, coa = pcall(unit.getCoalition, unit)
			local okD, desc = pcall(unit.getDesc, unit)
			if okC and coa == enemyId and okD and type(desc) == "table" and desc.category == 2 and alive(unit) then
				local okG, group = pcall(unit.getGroup, unit)
				local groupName = (okG and group and group.getName) and group:getName() or unitName
				local class, typeName = classOfUnit(unit)
				add(unitName, groupName, class, typeName, unit:getPoint())
			end
			return true
		end)
	end
	return out
end

-- Enemy units this JTAC can see.
function J.visible(rec)
	local me = emitter(rec)
	if not me then
		return {}
	end
	local from = eye(rec, me)
	local range = (rec.kind == "drone") and cfg().drone.rangeM or cfg().ground.rangeM
	return J.enemyUnitsNear(rec.side, { x = from.x, y = from.z }, range, from)
end

local function priorityOf(rec)
	return store().priority[rec.key]
end

local function rank(rec, c)
	local priority = priorityOf(rec)
	if priority and matchesPriority(c.kind, priority) then
		return 0
	end
	return GROUP_RANK[c.kind] or 4
end

local function sortSeen(rec, seen)
	table.sort(seen, function(a, b)
		local ra, rb = rank(rec, a), rank(rec, b)
		if ra ~= rb then
			return ra < rb
		end
		if a.d ~= b.d then
			return a.d < b.d
		end
		return a.unit < b.unit
	end)
	return seen
end

local function setSpot(rec, unitName, point)
	local me = emitter(rec)
	if not me or not Spot then
		return false
	end
	local code = J.codeOf(rec)
	local offset = (rec.kind == "ground") and { x = 0, y = 2.5, z = 0 } or { x = 0, y = -1, z = 0 }
	local aim = { x = point.x, y = point.y + 1, z = point.z }
	if rec.laser and rec.target == unitName then
		pcall(rec.laser.setPoint, rec.laser, aim)
		if rec.laserCode ~= code then
			pcall(rec.laser.setCode, rec.laser, code)
			rec.laserCode = code
		end
		if rec.ir then
			pcall(rec.ir.setPoint, rec.ir, aim)
		end
		return true
	end
	stopLaser(rec)
	local ok, laser = pcall(Spot.createLaser, me, offset, aim, code)
	if not ok or not laser then
		D.warn("jtac: laser for " .. rec.callsign .. " failed: " .. tostring(laser))
		return false
	end
	rec.laser, rec.laserCode = laser, code
	local okIr, ir = pcall(Spot.createInfraRed, me, offset, aim)
	rec.ir = okIr and ir or nil
	return true
end

local function lock(rec, c)
	if setSpot(rec, c.unit, c.point) then
		if c.unit ~= rec.target then
			J.stats.lased = J.stats.lased + 1
			rec.lastPoint, rec.moveDir = nil, nil
		end
		rec.target, rec.targetInfo = c.unit, c
		return true
	end
	return false
end

-- Looks around: marks and the Select target menu. Returns what it sees, sorted.
function J.scan(rec)
	local seen = sortSeen(rec, J.visible(rec))
	rec.seen = seen
	J.updateMarks(rec, seen)
	return seen
end

-- Picks and lases a target. opts.random: a random one other than the current
-- (Foothold's Next target); opts.seen: what J.scan just returned.
function J.search(rec, announce, opts)
	opts = opts or {}
	local seen = opts.seen or J.scan(rec)
	local now = D.now()
	for unitName, untilT in pairs(rec.skip) do
		if untilT < now then
			rec.skip[unitName] = nil
		end
	end
	local priority = priorityOf(rec)
	if priority and #seen > 0 then
		local any = false
		for _, c in ipairs(seen) do
			if matchesPriority(c.kind, priority) then
				any = true
				break
			end
		end
		if not any then
			store().priority[rec.key] = nil
			S.touch()
			say(rec.side, string.format("JTAC %s: no priority targets in sight, priority cleared.", rec.callsign), 10)
		end
	end
	local pick
	if opts.random then
		local pool = {}
		for _, c in ipairs(seen) do
			if c.unit ~= rec.target and not rec.skip[c.unit] then
				pool[#pool + 1] = c
			end
		end
		pick = pool[1] and pool[math.random(1, #pool)]
	else
		for _, c in ipairs(seen) do
			if not rec.skip[c.unit] then
				pick = c
				break
			end
		end
	end
	pick = pick or seen[1]
	if not pick then
		if rec.target then
			stopLaser(rec)
			rec.target, rec.manual = nil, nil
		end
		J.refreshSelect(rec)
		return nil
	end
	local changed = pick.unit ~= rec.target
	if lock(rec, pick) then
		rec.manual = nil
		if changed and announce then
			say(rec.side, string.format("JTAC %s: lasing %s, code %d.", rec.callsign, pick.typeName, J.codeOf(rec)), 15)
		end
	end
	J.refreshSelect(rec)
	return pick
end

local function headingWord(dx, dz)
	return cardinalWord(math.deg(math.atan2(dz, dx)) % 360) .. " bound"
end

-- Keeps the spot on the moving target; after a kill "kill confirmed" and, after
-- jtac.killHoldSeconds, the next target (Foothold).
function J.lase()
	local now = D.now()
	for _, side in ipairs({ "blue", "red" }) do
		for _, rec in pairs(J.slots[side]) do
			if rec.target then
				local ok, unit = pcall(Unit.getByName, rec.target)
				if ok and alive(unit) then
					local p = unit:getPoint()
					if rec.lastPoint then
						local dx, dz = p.x - rec.lastPoint.x, p.z - rec.lastPoint.z
						rec.moving = math.sqrt(dx * dx + dz * dz) > 2
						rec.moveDir = rec.moving and headingWord(dx, dz) or nil
					end
					rec.lastPoint = p
					setSpot(rec, rec.target, p)
				else
					J.stats.kills = J.stats.kills + 1
					local what = rec.targetInfo and rec.targetInfo.typeName or "target"
					stopLaser(rec)
					rec.target, rec.manual = nil, nil
					rec.holdUntil = now + cfg().killHoldSeconds
					say(side, string.format("JTAC %s: %s destroyed, kill confirmed.", rec.callsign, what), 10)
				end
			elseif rec.holdUntil and now >= rec.holdUntil then
				rec.holdUntil = nil
				if emitter(rec) then
					local nextOne = J.search(rec, false)
					say(side, nextOne and string.format("JTAC %s: next target %s, code %d.", rec.callsign, nextOne.typeName, J.codeOf(rec))
						or string.format("JTAC %s: no more targets in sight.", rec.callsign), 15)
				end
			end
		end
	end
end

---------------------------------------------------------------------------
-- Map marks on seen groups (owner D1)
---------------------------------------------------------------------------

local function clock()
	local t = (timer.getAbsTime and timer.getAbsTime() or D.now()) % 86400
	return string.format("%02d:%02d", math.floor(t / 3600), math.floor(t % 3600 / 60))
end

function J.updateMarks(rec, seen)
	local c = cfg()
	if not c.marks then
		return
	end
	local now = D.now()
	local groups, order = {}, {}
	for _, s in ipairs(seen) do
		local g = groups[s.group]
		if not g then
			g = { n = 0, point = s.point, typeName = s.typeName, kind = s.kind, d = s.d, types = {} }
			groups[s.group] = g
			order[#order + 1] = s.group
		end
		g.n = g.n + 1
		g.types[s.typeName] = (g.types[s.typeName] or 0) + 1
		if (GROUP_RANK[s.kind] or 4) < (GROUP_RANK[g.kind] or 4) then
			g.kind = s.kind
		end
	end
	table.sort(order, function(a, b)
		local ga, gb = groups[a], groups[b]
		local ra, rb = GROUP_RANK[ga.kind] or 4, GROUP_RANK[gb.kind] or 4
		if ra ~= rb then
			return ra < rb
		end
		return ga.d < gb.d
	end)
	local stamp = clock()
	for i, groupName in ipairs(order) do
		if i > c.maxMarks then
			break
		end
		local g = groups[groupName]
		local names = {}
		for typeName, n in pairs(g.types) do
			names[#names + 1] = typeName .. " x" .. n
		end
		table.sort(names)
		local what = table.concat(names, ", ")
		local m = rec.marks[groupName]
		local moved = m and dist2({ x = m.point.x, y = m.point.z }, { x = g.point.x, y = g.point.z }) > c.markMoveMetres
		if not m or moved or (m.what ~= what and now - m.drawnAt >= c.markRefreshSeconds) then
			if m then
				D.removeMark(m.id)
			end
			local id = D.markPoint({ x = g.point.x, y = g.point.z },
				string.format("JTAC %s: %s, seen %s", rec.callsign, what, stamp), D.sideId(rec.side))
			if id then
				rec.marks[groupName] = { id = id, point = g.point, what = what, drawnAt = now, seenAt = now }
				J.stats.marks = J.stats.marks + 1
			else
				rec.marks[groupName] = nil
			end
		else
			m.seenAt = now
		end
	end
	for groupName, m in pairs(rec.marks) do
		if now - m.seenAt > c.markSeconds then
			D.removeMark(m.id)
			rec.marks[groupName] = nil
		end
	end
end

---------------------------------------------------------------------------
-- Reports
---------------------------------------------------------------------------

local function formatLL(lat, lon)
	local function part(v, pos, neg, width)
		local hemi = v >= 0 and pos or neg
		v = math.abs(v)
		local deg = math.floor(v)
		local min = (v - deg) * 60
		return string.format("%s%0" .. width .. "d %06.3f", hemi, deg, min)
	end
	return part(lat, "N", "S", 2) .. " " .. part(lon, "E", "W", 3)
end

local function formatDMS(lat, lon)
	local function part(v, pos, neg, width)
		local hemi = v >= 0 and pos or neg
		v = math.abs(v)
		local deg = math.floor(v)
		local fm = (v - deg) * 60
		local min = math.floor(fm)
		return string.format("%s%0" .. width .. "d %02d' %05.2f\"", hemi, deg, min, (fm - min) * 60)
	end
	return part(lat, "N", "S", 2) .. " " .. part(lon, "E", "W", 3)
end

local function mgrsOf(lat, lon)
	if not coord.LLtoMGRS then
		return nil
	end
	local ok, m = pcall(coord.LLtoMGRS, lat, lon)
	if ok and type(m) == "table" and m.UTMZone then
		return string.format("%s %s %05d %05d", m.UTMZone, m.MGRSDigraph, math.floor(m.Easting or 0), math.floor(m.Northing or 0))
	end
	return nil
end

function J.locationText(point)
	if not (coord and coord.LOtoLL) then
		return string.format("x %.0f, z %.0f", point.x, point.z)
	end
	local ok, lat, lon = pcall(coord.LOtoLL, point)
	if not ok or not lat then
		return "?"
	end
	local text = formatLL(lat, lon)
	local mgrs = mgrsOf(lat, lon)
	return mgrs and (mgrs .. " | " .. text) or text
end

local function nearestOwnBase(side, pos)
	local best, bestD = nil, math.huge
	for _, cp in ipairs(T.cpsOf(side)) do
		if cp.type ~= "offmap" then
			local d = dist2(cp.pos, pos)
			if d < bestD then
				best, bestD = cp, d
			end
		end
	end
	return best, bestD
end

local function nearestFriendly(side, pos)
	local bestD, bestP = math.huge, nil
	for _, record in pairs(RC.ground.groups) do
		if record.side == side and record.kind ~= "convoy" then
			for unitName in pairs(record.units) do
				local ok, unit = pcall(Unit.getByName, unitName)
				if ok and alive(unit) then
					local p = unit:getPoint()
					local d = dist2(pos, { x = p.x, y = p.z })
					if d < bestD then
						bestD, bestP = d, { x = p.x, y = p.z }
					end
				end
			end
		end
	end
	return bestP, bestD
end

local function priorityName(id)
	for _, p in ipairs(J.PRIORITIES) do
		if p.id == id then
			return p.name
		end
	end
	return tostring(id)
end

local function statusLine(rec)
	if not rec.group then
		return string.format("%d. %s (%s): coming on station", rec.slot, rec.callsign, nameOf(rec))
	end
	local what = rec.target and rec.targetInfo and ("lasing " .. rec.targetInfo.typeName) or "searching"
	local priority = priorityOf(rec)
	return string.format("%d. %s %s (%s), code %d, %s smoke, %s%s", rec.slot, rec.callsign, rec.dcsType or "", nameOf(rec),
		J.codeOf(rec), SMOKE_NAMES[J.smokeColorOf(rec)] or "?", what, priority and (", priority " .. priorityName(priority)) or "")
end

-- A JTAC in the Support status page: { pos, lines } (grouped by base by rc_support).
local function statusItem(rec)
	local state
	if not rec.group then
		state = "coming on station"
	else
		state = rec.target and rec.targetInfo and ("lasing " .. rec.targetInfo.typeName) or "searching"
	end
	local priority = priorityOf(rec)
	return { pos = rec.place.pos, lines = {
		string.format("JTAC %d  %s, %s", rec.slot, rec.callsign, rec.dcsType or "JTAC"),
		string.format("    code %d  |  %s smoke  |  %s%s", J.codeOf(rec), SMOKE_NAMES[J.smokeColorOf(rec)] or "?", state,
			priority and ("  |  priority " .. priorityName(priority)) or ""),
		"    " .. nameOf(rec) .. (rec.by and ("  |  called by " .. rec.by) or ""),
	} }
end

function J.statusItems(side)
	local out = {}
	for slot = 1, cfg().maxPerSide do
		local rec = J.slots[side][slot]
		if rec then
			out[#out + 1] = statusItem(rec)
		end
	end
	return out
end

local function lostCooldown()
	local c = cfg()
	return c.lostCooldownSeconds or c.respawnSeconds or 900
end
J.lostCooldown = lostCooldown

-- Slots of `side` shut after a loss: count, and seconds until the first opens again.
function J.downSlots(side)
	local now = D.now()
	local n, soonest = 0, nil
	for slot = 1, cfg().maxPerSide do
		local untilAt = J.down[side][slot]
		if untilAt and untilAt > now and not J.slots[side][slot] then
			n = n + 1
			soonest = math.min(soonest or math.huge, untilAt - now)
		end
	end
	return n, soonest
end

local function minutes(seconds)
	return math.max(1, math.ceil(seconds / 60))
end

-- One line for "By map mark, any time".
function J.readyLine(side)
	if not J.sideEnabled(side) then
		return "JTAC: your side has none in this campaign"
	end
	local n = 0
	for _ in pairs(J.slots[side]) do
		n = n + 1
	end
	local down, soonest = J.downSlots(side)
	if down > 0 then
		return string.format("JTAC: %d of %d up, %d lost (next one in %d min; \"jtac here\")", n, cfg().maxPerSide, down,
			minutes(soonest))
	end
	return string.format("JTAC: %d of %d up (\"jtac here\"; a new one replaces the oldest)", n, cfg().maxPerSide)
end

function J.status(side)
	local parts = { "JTAC, " .. string.upper(side) .. " SIDE" }
	local items = J.statusItems(side)
	if #items == 0 then
		parts[#parts + 1] = J.sideEnabled(side) and "No JTAC on station." or "Your side has no JTAC in this campaign."
	end
	for _, line in ipairs(RC.support.grouped(side, items)) do
		parts[#parts + 1] = line
	end
	if J.sideEnabled(side) then
		local down, soonest = J.downSlots(side)
		if down > 0 then
			parts[#parts + 1] = string.format("%d JTAC lost: the next one can be called in %d min.", down, minutes(soonest))
		end
		parts[#parts + 1] = ""
		parts[#parts + 1] = string.format("Map mark \"jtac here\" calls one there (up to %d; a new one replaces the oldest).", cfg().maxPerSide)
		parts[#parts + 1] = "\"jtac 1688\", \"jtac smoke\", \"jtac flare\", \"jtac next\", \"jtac report\": the nearest JTAC to the mark."
	end
	return table.concat(parts, "\n")
end

local function targetPoint(rec, c)
	local ok, unit = pcall(Unit.getByName, c.unit)
	return (ok and alive(unit)) and unit:getPoint() or c.point
end

-- Foothold's target report: what, where, moving, code, DDM / DMS / MGRS, altitude.
function J.targetReport(rec)
	if not rec.group then
		return statusLine(rec)
	end
	local c = rec.target and rec.targetInfo
	if not c then
		J.search(rec, false)
		c = rec.target and rec.targetInfo
	end
	if not c then
		return string.format("JTAC %s (%s), code %d: no target in sight.", rec.callsign, nameOf(rec), J.codeOf(rec))
	end
	local p = targetPoint(rec, c)
	local lines = {}
	local priority = priorityOf(rec)
	if priority then
		lines[#lines + 1] = "Priority targets: " .. priorityName(priority)
	end
	lines[#lines + 1] = string.format("JTAC %s (%s) lasing %s%s, laser code %d", rec.callsign, nameOf(rec), c.typeName,
		rec.moving and rec.moveDir and (", moving " .. rec.moveDir) or "", J.codeOf(rec))
	if coord and coord.LOtoLL then
		local ok, lat, lon = pcall(coord.LOtoLL, p)
		if ok and lat then
			lines[#lines + 1] = "DDM:  " .. formatLL(lat, lon)
			lines[#lines + 1] = "DMS:  " .. formatDMS(lat, lon)
			local mgrs = mgrsOf(lat, lon)
			if mgrs then
				lines[#lines + 1] = "MGRS: " .. mgrs
			end
		end
	end
	local h = groundHeight(p.x, p.z, p.y)
	lines[#lines + 1] = string.format("Altitude: %d m / %d ft", math.floor(h + 0.5), math.floor(h / FT + 0.5))
	return table.concat(lines, "\n")
end

-- The 9-line for a JTAC's current target (text; no SRS).
function J.report(rec)
	if not rec.group then
		return statusLine(rec)
	end
	local c = rec.target and rec.targetInfo
	if not c then
		J.search(rec, false)
		c = rec.target and rec.targetInfo
	end
	if not c then
		return string.format("JTAC %s (%s), code %d: no target in sight.", rec.callsign, nameOf(rec), J.codeOf(rec))
	end
	local p = targetPoint(rec, c)
	local pos = { x = p.x, y = p.z }
	local seen = rec.seen or J.visible(rec)
	local lines = {}
	lines[#lines + 1] = string.format("JTAC %s, %s, laser code %d", rec.callsign, nameOf(rec), J.codeOf(rec))
	local base, baseD = nearestOwnBase(rec.side, pos)
	if base then
		lines[#lines + 1] = string.format("1-3 IP: %s, %03.0f true, %.0f NM to target", base.name, bearing(base.pos, pos), baseD / NM)
	end
	local h = groundHeight(p.x, p.z, p.y)
	lines[#lines + 1] = string.format("4   Elevation %d ft MSL", math.floor(h / FT + 0.5))
	local count = 0
	for _, s in ipairs(seen) do
		if s.group == c.group then
			count = count + 1
		end
	end
	lines[#lines + 1] = string.format("5   %s, %d in the group in sight, %s", c.typeName, math.max(1, count),
		rec.moving and "moving" or "stationary")
	lines[#lines + 1] = "6   " .. J.locationText(p)
	lines[#lines + 1] = string.format("7   Mark: laser %d and IR pointer; smoke on request", J.codeOf(rec))
	local fp, fd = nearestFriendly(rec.side, pos)
	if fp then
		lines[#lines + 1] = string.format("8   Friendlies: %s %.1f km", cardinal(bearing(pos, fp)), fd / 1000)
	else
		lines[#lines + 1] = "8   Friendlies: none near"
	end
	if base then
		lines[#lines + 1] = string.format("9   Egress: %s, toward %s", cardinal(bearing(pos, base.pos)), base.name)
	end
	local threats = {}
	for _, s in ipairs(seen) do
		if s.kind == "ad" and dist2(pos, { x = s.point.x, y = s.point.z }) <= 5000 then
			threats[s.typeName] = (threats[s.typeName] or 0) + 1
		end
	end
	local list = {}
	for name, n in pairs(threats) do
		list[#list + 1] = name .. " x" .. n
	end
	table.sort(list)
	lines[#lines + 1] = "Remarks: " .. ((#list > 0) and ("air defence in sight within 5 km: " .. table.concat(list, ", ")) or "no air defence in sight near the target")
	return table.concat(lines, "\n")
end

---------------------------------------------------------------------------
-- Player commands (F10 > JTAC n, and map marks)
---------------------------------------------------------------------------

local function noJtac(side, slot)
	return string.format("No JTAC %d right now.\n%s", slot, J.status(side))
end

local function onStation(side, slot)
	local rec = J.slots[side][slot]
	if rec and rec.group then
		return rec
	end
	return nil
end

function J.cmdTarget(side, slot)
	local rec = J.slots[side][slot]
	return rec and J.targetReport(rec) or noJtac(side, slot)
end

function J.cmdReport(side, slot)
	local rec = J.slots[side][slot]
	return rec and J.report(rec) or noJtac(side, slot)
end

-- Foothold's Next target: a random other target in sight.
function J.cmdNext(side, slot, who)
	local rec = onStation(side, slot)
	if not rec then
		return noJtac(side, slot)
	end
	if rec.target then
		rec.skip[rec.target] = D.now() + 300
	end
	local before = rec.target
	rec.holdUntil = nil
	local pick = J.search(rec, false, { random = true })
	if not pick then
		return string.format("JTAC %s: no target in sight.", rec.callsign)
	end
	return string.format("JTAC %s%s: %s %s, code %d.", rec.callsign, who and (" (for " .. who .. ")") or "",
		pick.unit == before and "only target in sight is still" or "now lasing", pick.typeName, J.codeOf(rec))
end

function J.cmdSelect(side, arg)
	local rec = onStation(side, arg.slot)
	if not rec then
		return noJtac(side, arg.slot)
	end
	for _, c in ipairs(rec.seen or {}) do
		if c.unit == arg.unit then
			local ok, unit = pcall(Unit.getByName, c.unit)
			if not (ok and alive(unit)) then
				break
			end
			c.point = unit:getPoint()
			rec.holdUntil = nil
			if lock(rec, c) then
				rec.manual = true
				J.refreshSelect(rec)
				return J.targetReport(rec)
			end
		end
	end
	return string.format("JTAC %s: that target is no longer in sight.", rec.callsign)
end

-- Foothold: smoke 50-100 m off the target, and where the target is from the smoke.
function J.cmdSmoke(side, slot)
	local rec = onStation(side, slot)
	if not rec then
		return noJtac(side, slot)
	end
	local now = D.now()
	if rec.smokeAt and now - rec.smokeAt < cfg().smokeCooldown then
		return string.format("JTAC %s: smoke is still up, next one in %d s.", rec.callsign, math.ceil(cfg().smokeCooldown - (now - rec.smokeAt)))
	end
	local c = rec.target and rec.targetInfo
	if not c then
		return string.format("JTAC %s: no target to smoke.", rec.callsign)
	end
	local p = targetPoint(rec, c)
	local dist = 50 + 5 * math.random(0, 10)
	local ang = math.random() * 2 * math.pi
	local sp = { x = p.x + dist * math.cos(ang), z = p.z + dist * math.sin(ang) }
	local color = J.smokeColorOf(rec)
	D.try("smoke", trigger.action.smoke, { x = sp.x, y = groundHeight(sp.x, sp.z, p.y), z = sp.z }, color)
	rec.smokeAt = now
	J.stats.smoke = J.stats.smoke + 1
	return string.format("JTAC %s: %s smoke down. The %s is %d m %s of the smoke.", rec.callsign, SMOKE_NAMES[color] or "",
		c.typeName, dist, cardinalWord(bearing({ x = sp.x, y = sp.z }, { x = p.x, y = p.z })))
end

function J.cmdSmokeColor(side, arg)
	local rec = J.slots[side][arg.slot]
	if not rec then
		return noJtac(side, arg.slot)
	end
	store().smoke[rec.key] = arg.color
	S.touch()
	return string.format("JTAC %s: smoke colour %s.", rec.callsign, SMOKE_NAMES[arg.color] or "?")
end

-- Foothold: a red signal flare 20-40 m off the target.
function J.cmdFlare(side, slot)
	local rec = onStation(side, slot)
	if not rec then
		return noJtac(side, slot)
	end
	local now = D.now()
	if rec.flareAt and now - rec.flareAt < cfg().flareCooldown then
		return string.format("JTAC %s: next flare in %d s.", rec.callsign, math.ceil(cfg().flareCooldown - (now - rec.flareAt)))
	end
	local c = rec.target and rec.targetInfo
	if not c then
		return string.format("JTAC %s: no target to mark.", rec.callsign)
	end
	local p = targetPoint(rec, c)
	local steps = { 20, 35, 40 }
	local dist = steps[math.random(1, #steps)]
	local ang = math.random() * 2 * math.pi
	local fp = { x = p.x + dist * math.cos(ang), z = p.z + dist * math.sin(ang) }
	local red = (trigger.flareColor and trigger.flareColor.Red) or 1
	D.try("signalFlare", trigger.action.signalFlare, { x = fp.x, y = groundHeight(fp.x, fp.z, p.y), z = fp.z }, red, math.random(0, 359))
	rec.flareAt = now
	J.stats.flare = J.stats.flare + 1
	return string.format("JTAC %s: red flare fired. The %s is %d m %s of the flare.", rec.callsign, c.typeName, dist,
		cardinalWord(bearing({ x = fp.x, y = fp.z }, { x = p.x, y = p.z })))
end

function J.cmdIllum(side, slot)
	local rec = onStation(side, slot)
	if not rec then
		return noJtac(side, slot)
	end
	local now = D.now()
	if rec.illumAt and now - rec.illumAt < cfg().illumCooldown then
		return string.format("JTAC %s: next illumination in %d s.", rec.callsign, math.ceil(cfg().illumCooldown - (now - rec.illumAt)))
	end
	local c = rec.target and rec.targetInfo
	if not c then
		return string.format("JTAC %s: no target to illuminate.", rec.callsign)
	end
	local p = targetPoint(rec, c)
	D.try("illuminationBomb", trigger.action.illuminationBomb,
		{ x = p.x, y = groundHeight(p.x, p.z, p.y) + cfg().illumHeight, z = p.z }, cfg().illumPower)
	rec.illumAt = now
	J.stats.illum = J.stats.illum + 1
	return string.format("JTAC %s: illumination over the %s.", rec.callsign, c.typeName)
end

function J.cmdPriority(side, arg)
	local rec = J.slots[side][arg.slot]
	if not rec then
		return noJtac(side, arg.slot)
	end
	store().priority[rec.key] = (arg.priority ~= "any") and arg.priority or nil
	S.touch()
	local pick
	if rec.group then
		rec.manual = nil
		pick = J.search(rec, false)
	end
	local name = (arg.priority == "any") and "cleared (threats first)" or priorityName(arg.priority)
	return string.format("JTAC %s: priority %s.%s", rec.callsign, name, pick and (" Lasing " .. pick.typeName .. ".") or "")
end

function J.setCode(rec, code, who)
	if not J.validCode(code) then
		return string.format("%s is not a laser code: 4 digits from 1111 to 1788, second digit 1-7, the others 1-8.", tostring(code))
	end
	store().codes[rec.key] = tonumber(code)
	S.touch()
	if rec.laser then
		pcall(rec.laser.setCode, rec.laser, tonumber(code))
		rec.laserCode = tonumber(code)
	end
	return string.format("JTAC %s (%s): laser code %d%s.", rec.callsign, nameOf(rec), code, who and (", set by " .. who) or "")
end

function J.cmdCode(side, arg)
	local rec = J.slots[side][arg.slot]
	if not rec then
		return noJtac(side, arg.slot)
	end
	return J.setCode(rec, arg.code)
end

function J.cmdDismiss(side, slot)
	local rec = J.slots[side][slot]
	if not rec then
		return noJtac(side, slot)
	end
	J.leave(rec, nil)
	return string.format("JTAC %s (%s) goes home.", rec.callsign, nameOf(rec))
end

-- Map mark "jtac ...": the nearest JTAC of the side to the mark.
function J.markCommand(ctx)
	if ctx.args[1] == "here" then
		local text = J.callIn(ctx.side, ctx.pos, ctx.player) -- a JTAC starts at this mark
		return text
	end
	local best, bestD = nil, math.huge
	for _, rec in pairs(J.slots[ctx.side]) do
		local at = rec.anchor or rec.place.pos
		local d = dist2(at, ctx.pos)
		if d < bestD then
			best, bestD = rec, d
		end
	end
	if not best then
		return J.status(ctx.side)
	end
	local word = ctx.args[1]
	if tonumber(word) then
		local text = J.setCode(best, tonumber(word), ctx.player)
		if J.validCode(word) then
			say(ctx.side, text, 15)
		end
		return text
	elseif word == "smoke" then
		return J.cmdSmoke(ctx.side, best.slot)
	elseif word == "flare" then
		return J.cmdFlare(ctx.side, best.slot)
	elseif word == "illum" or word == "illuminate" then
		return J.cmdIllum(ctx.side, best.slot)
	elseif word == "next" then
		return J.cmdNext(ctx.side, best.slot, ctx.player)
	elseif word == "report" or word == "target" or word == nil then
		return J.targetReport(best)
	elseif word == "9line" then
		return J.report(best)
	end
	return "jtac commands: jtac <code>, jtac smoke, jtac flare, jtac illum, jtac next, jtac report, jtac 9line."
end

---------------------------------------------------------------------------
-- Calling in, leaving, menus
---------------------------------------------------------------------------

local function removeMenu(side, path)
	if path and RC.players.removeItem then
		RC.players.removeItem(side, path)
	end
end

-- Foothold's Select target list: up to 9 per page, "More" for the rest.
function J.refreshSelect(rec)
	if not rec.menu then
		return
	end
	local list = rec.seen or {}
	local names = {}
	for i, c in ipairs(list) do
		if i > cfg().selectMax then
			break
		end
		names[#names + 1] = c.unit
	end
	local signature = table.concat(names, ",") .. "|" .. tostring(rec.target)
	if signature == rec.selectSignature and rec.selectMenu then
		return
	end
	rec.selectSignature = signature
	local P = RC.players
	removeMenu(rec.side, rec.selectMenu)
	rec.selectMenu = P.addSubMenu(rec.side, "Select target", rec.menu)
	if not rec.selectMenu then
		return
	end
	if #names == 0 then
		P.addCommand(rec.side, "No targets in sight", rec.selectMenu, J.cmdTarget, rec.slot)
		return
	end
	local parent = rec.selectMenu
	for i, c in ipairs(list) do
		if i > cfg().selectMax then
			break
		end
		if i >= 10 and (i - 10) % 9 == 0 then
			parent = P.addSubMenu(rec.side, "More", parent) or parent
		end
		local label = string.format("(%d) %s%s", i, c.typeName, c.unit == rec.target and " (lasing)" or "")
		P.addCommand(rec.side, label, parent, J.cmdSelect, { slot = rec.slot, unit = c.unit }, 30)
	end
end

-- Laser code: the side's preset codes first (jtac.codes), then any code dialled digit
-- by digit under "Other code" (Foothold): 1X__ > 1XY_ > 1XYZ. Owner 2026-11-28, "clean
-- up the F10 comm menu": the usual codes are one click away, the 448-code dial is not
-- in the way.
local function addCodeDial(side, slot, parent)
	local P = RC.players
	local menu = P.addSubMenu(side, "Laser code", parent)
	if not menu then
		return
	end
	for _, code in ipairs(cfg().codes or {}) do
		P.addCommand(side, tostring(code), menu, J.cmdCode, { slot = slot, code = code })
	end
	local dial = P.addSubMenu(side, "Other code", menu)
	if not dial then
		return
	end
	for d2 = 1, 7 do
		local m2 = P.addSubMenu(side, string.format("1%d__", d2), dial)
		for d3 = 1, 8 do
			local m3 = m2 and P.addSubMenu(side, string.format("1%d%d_", d2, d3), m2)
			for d4 = 1, 8 do
				local code = 1000 + d2 * 100 + d3 * 10 + d4
				if m3 then
					P.addCommand(side, tostring(code), m3, J.cmdCode, { slot = slot, code = code })
				end
			end
		end
	end
end

function J.buildMenu(rec)
	local P = RC.players
	local side = rec.side
	if not J.roots[side] then
		return
	end
	removeMenu(side, rec.menu)
	rec.menu, rec.selectMenu, rec.selectSignature = nil, nil, nil
	local menu = P.addSubMenu(side, string.format("JTAC %d: %s", rec.slot, nameOf(rec)), nil) -- top level of F10
	if not menu then
		return
	end
	rec.menu = menu
	local slot = rec.slot
	P.addCommand(side, "Target report", menu, J.cmdTarget, slot, 30)
	P.addCommand(side, "9-line", menu, J.cmdReport, slot, 40)
	P.addCommand(side, "Next target", menu, J.cmdNext, slot)
	J.refreshSelect(rec)
	P.addCommand(side, "Smoke on target", menu, J.cmdSmoke, slot)
	local colours = P.addSubMenu(side, "Smoke colour", menu)
	if colours then
		for color = 0, 4 do
			P.addCommand(side, SMOKE_NAMES[color], colours, J.cmdSmokeColor, { slot = slot, color = color })
		end
	end
	P.addCommand(side, "Flare on target", menu, J.cmdFlare, slot)
	P.addCommand(side, "Illuminate target", menu, J.cmdIllum, slot)
	local pr = P.addSubMenu(side, "Priority", menu)
	if pr then
		for _, p in ipairs(J.PRIORITIES) do
			P.addCommand(side, p.name, pr, J.cmdPriority, { slot = slot, priority = p.id })
		end
		P.addCommand(side, "Clear (threats first)", pr, J.cmdPriority, { slot = slot, priority = "any" })
	end
	addCodeDial(side, slot, menu)
	P.addCommand(side, "Send home", menu, J.cmdDismiss, slot)
end

-- pos = { x, y }: where the JTAC starts and orbits (the player's map mark).
local function newRec(side, slot, pos, key)
	J.serial = J.serial + 1
	return { side = side, slot = slot, key = key or string.format("spot|%d|%d", math.floor(pos.x), math.floor(pos.y)),
		place = { pos = { x = pos.x, y = pos.y }, name = placeName(pos) }, callsign = callsign(side, slot), marks = {}, skip = {} }
end

-- The JTAC goes for good (`why`: told to the coalition; nil when asked to; false when lost).
function J.leave(rec, why)
	J.remove(rec)
	removeMenu(rec.side, rec.menu)
	rec.menu, rec.selectMenu = nil, nil
	if J.slots[rec.side][rec.slot] == rec then
		J.slots[rec.side][rec.slot] = nil
	end
	store().active[rec.side][tostring(rec.slot)] = nil
	S.touch()
	D.log(string.format("jtac: %s %s at %s leaves (%s)", rec.side, rec.callsign, nameOf(rec),
		why == false and "lost" or tostring(why or "sent home")))
	if why then
		say(rec.side, string.format("JTAC %s (%s) leaves: %s.", rec.callsign, nameOf(rec), why), 15)
	end
end

-- Can `side` call a JTAC now? (rc_shop asks before the player places the mark.)
function J.canCallIn(side)
	if not (cfg().enabled and J.sideEnabled(side)) then
		return false, "Your side has no JTAC in this campaign."
	end
	-- A lost JTAC's slot stays shut for its cooldown (owner 2026-12-02); a live one
	-- can still be replaced.
	if next(J.slots[side]) == nil then
		local down, soonest = J.downSlots(side)
		if down >= cfg().maxPerSide then
			return false, string.format("No JTAC available: %s shot down. The next one can be called in %d min.",
				down == 1 and "it was" or "they were", minutes(soonest))
		end
	end
	return true
end

-- Calls a JTAC to `pos` ({ x, y }; Foothold: up to jtac.maxPerSide, the oldest replaced).
function J.callIn(side, pos, by)
	local ok, reason = J.canCallIn(side)
	if not ok then
		return reason, false
	end
	local slot
	local now = D.now()
	for i = 1, cfg().maxPerSide do
		if not J.slots[side][i] and not ((J.down[side][i] or 0) > now) then
			slot = i
			break
		end
	end
	if not slot then
		-- Every open slot is taken: the oldest live JTAC goes (a lost one's slot stays shut).
		local oldest
		for _, rec in pairs(J.slots[side]) do
			if not oldest or (rec.calledAt or 0) < (oldest.calledAt or 0) then
				oldest = rec
			end
		end
		slot = oldest.slot
		J.leave(oldest, "called to " .. placeName(pos))
	end
	local rec = newRec(side, slot, pos)
	rec.calledAt = D.now()
	rec.by = by
	J.slots[side][slot] = rec
	store().active[side][tostring(slot)] = { key = rec.key, pos = { x = pos.x, y = pos.y }, by = by }
	S.touch()
	J.stats.called = J.stats.called + 1
	J.buildMenu(rec)
	D.try("jtac spawn", J.spawn, rec)
	if not rec.group then
		return string.format("JTAC %s is on its way to %s.", rec.callsign, nameOf(rec)), true
	end
	return string.format("JTAC %s called to %s (JTAC %d)%s.", rec.callsign, nameOf(rec), slot, by and (" by " .. by) or ""), true
end

-- The JTAC was shot down (or destroyed): it goes, and its slot stays shut for the
-- cooldown. No replacement comes by itself (owner 2026-12-02).
function J.lost(rec)
	local side, now = rec.side, D.now()
	local wait = lostCooldown()
	J.stats.lost = J.stats.lost + 1
	stopLaser(rec)
	rec.group, rec.unit = nil, nil -- (gone already: nothing to destroy)
	D.log("jtac: " .. side .. " " .. rec.callsign .. " lost at " .. nameOf(rec))
	J.leave(rec, false)
	J.down[side][rec.slot] = now + wait
	say(side, string.format("JTAC %s is down (%s). No replacement comes by itself: another can be called with a \"jtac here\" map mark in %d min.",
		rec.callsign, nameOf(rec), minutes(wait)), 20)
end

---------------------------------------------------------------------------
-- The check: targets gone, players gone, deaths, cooldowns, targets
---------------------------------------------------------------------------

function J.check()
	local c = cfg()
	local now = D.now()
	for _, side in ipairs({ "blue", "red" }) do
		local players = playersOf(side)
		if players > 0 then
			J.lastPlayers[side] = now
		end
		local idle = c.needPlayers and now - J.lastPlayers[side] > c.idleSeconds
		local opened = false
		for slot = 1, c.maxPerSide do
			local untilAt = J.down[side][slot]
			if untilAt and untilAt <= now then
				J.down[side][slot] = nil
				opened = true
			end
		end
		if opened and players > 0 and J.sideEnabled(side) then
			say(side, "A JTAC can be called again: place a \"jtac here\" map mark.", 15)
		end
		for slot = 1, c.maxPerSide do
			local rec = J.slots[side][slot]
			if rec then
				if idle or not J.sideEnabled(side) then
					J.leave(rec, "no players of your side on the server")
				elseif rec.group and not emitter(rec) then
					J.lost(rec)
				else
					if not rec.group and (players > 0 or not c.needPlayers) then
						-- Called but its spawn failed: try again (a lost one is gone, not here).
						D.try("jtac spawn", J.spawn, rec)
					end
					if rec.group then
						local okScan, seen = D.try("jtac scan", J.scan, rec)
						seen = okScan and seen or {}
						local keep = false
						if rec.target and not rec.holdUntil then
							for _, s in ipairs(seen) do
								if s.unit == rec.target then
									keep = true
									rec.targetInfo = s
								end
							end
						end
						if keep then
							J.refreshSelect(rec)
						elseif not rec.holdUntil then
							D.try("jtac search", J.search, rec, true, { seen = seen })
						end
					end
				end
			end
		end
	end
end

function J.start()
	local c = cfg()
	if not c.enabled then
		D.log("jtac: switched off in the config")
		return
	end
	-- JTACs do not come back after a restart (owner): what an older save lists is dropped.
	S.jtac = { codes = {}, priority = {}, smoke = {}, active = {} }
	store()
	local any = false
	local now = D.now()
	for _, side in ipairs({ "blue", "red" }) do
		local kind, dcsType = J.kindFor(side)
		local on = J.sideEnabled(side)
		D.log(string.format("jtac: %s %s", side, on and (kind .. " " .. tostring(dcsType)) or "none (faction has no JTAC)"))
		J.lastPlayers[side] = now -- a grace period after a restart
		if on then
			any = true
			-- Each JTAC's own menu ("JTAC 1: <place>") sits right on the F10 menu, for easy
			-- access (owner); it comes with the JTAC and goes with it. The Support status
			-- page still lists them.
			J.roots[side] = true
		end
	end
	if not any then
		return
	end
	if RC.marks then
		RC.marks.register("jtac", J.markCommand)
		RC.marks.register("jtac-code", J.markCommand)
		local M = RC.marks
		M.addHelp("JTAC", "jtac here", string.format("a JTAC comes on station over the mark (up to %d; a new one replaces the oldest)", c.maxPerSide))
		M.addHelp("JTAC", "jtac 1688", "laser code of the nearest JTAC (also jtac-code:1688)")
		M.addHelp("JTAC", "jtac smoke", "smoke near its target (also: jtac flare, jtac illum)")
		M.addHelp("JTAC", "jtac next", "it lases another target")
		M.addHelp("JTAC", "jtac report", "target report with coordinates (jtac 9line: the 9-line)")
	end
	J.running = true
	D.every("jtac", c.checkSeconds, J.check, 5)
	D.every("jtac laser", c.laseSeconds, J.lase, 6)
end
