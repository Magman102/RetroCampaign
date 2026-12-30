-- rc_stats: player stats (owner request, 0.3 pre-release 2).
--
-- Each player is keyed by UCID (net.get_player_info(id, 'ucid'), matched through
-- Unit.getPlayerName and net.get_name); without one (single player) by name, logged.
-- A player who destroys an enemy campaign asset while airborne gets it on a pending
-- list with its real-world cost. The list is banked when the player is on the
-- ground, alive, at a base their side holds (airfield, FARP, FOB, carrier, LHA) a
-- few seconds after landing; it is lost on death, crash, ejection, leaving the
-- aircraft in the air, a landing at an enemy-held base, or the mission ending in
-- the air. After an ejection the downed pilot carries it (owner, 2026-12-29: "CSAR
-- pilots should carry the amount of money they earned and player csar pilots should
-- earn that for returning them"; rc_csar). A landing away from any base keeps it
-- (owner: a helicopter that does not die gets paid once it is at a friendly base). Score only: banked value never
-- reaches the coalition budget (owner decision).
--
-- Two stat sets per player: this campaign (inside the campaign save, S.players) and
-- all time (a server-wide file <persistence.folder>/<stats.file>, survives
-- reconversion). F10 "Stats" per player group, added at birth (dynamic slots).
--
-- Values: real-world unit costs in US dollars of one base year (rc_costs, generated
-- from docs/real_world_costs.csv with a source per figure), looked up by DCS type:
-- objective units by their type, front-line units and squadrons through the data
-- file's unitTypes.*.dcsType. A type with no figure takes its unit class's estimate.
-- Buildings: their static type's cost, else their objective category's estimate.
-- These prices are for stats only: budgets and procurement stay on Retribution's.
--
-- Raw DCS API: net.*, missionCommands.*ForGroup, trigger.action.outTextForGroup,
-- Unit/Weapon methods; all protected. Events arrive through rc_events (one handler).

RC.stats = {}
local St = RC.stats
local D = RC.dcs
local S = RC.state

St.enabled = false
St.players = {} -- DCS unit name -> live player record
St.byGroup = {} -- DCS group id -> live player record
St.menus = {} -- DCS group id -> F10 menu path
St.allTime = {} -- key -> stats (server-wide file)
St.dirty = false
St.path = nil
St.lastHit = {} -- target name -> { rec, t }
St.seen = {} -- target name -> valuation (kept while the target dies)
St.credited = {} -- target name -> true once a player got it
St.weapons = {} -- tracked player weapons (bombs, rockets, air-to-ground missiles)
St.impacts = {} -- { rec, x, z, t }
St.sceneryObjective = {} -- Retribution unit id -> objective (map buildings)
St.baseByName = {} -- airbase / helipad / carrier unit name -> control point
St.warnedNames = {}
St.held = {} -- DCS unit name -> what its player lost by ejecting or vanishing in the air (St.hold)
St.aiEarned = {} -- DCS unit name of an AI aircraft -> dollars of the enemy it has killed
St.stats = { banked = 0, lost = 0, kills = 0 }

St.CATEGORIES = {
	{ id = "value", title = "Value banked" },
	{ id = "air", title = "Air kills" },
	{ id = "ground", title = "Ground kills" },
	{ id = "ship", title = "Ship kills" },
	{ id = "structure", title = "Structures destroyed" },
	{ id = "best", title = "Best sortie" },
	{ id = "rescues", title = "Pilots rescued" }, -- CSAR (rc_csar)
}

local FIELDS = { "value", "air", "ground", "ship", "structure", "best", "sorties", "landings", "deaths", "lost", "flown",
	"rescues" } -- rescues: pilots brought home by CSAR (rc_csar)
local MONEY_FIELDS = { value = true, best = true, lost = true }

local function cfg()
	return RC.config.stats
end

-- The unit every money field is kept in. A record written with another unit (the
-- Retribution points of the first 0.3 pre-release 2 builds) has its money fields
-- cleared once; kill counts, sorties and flight time stay.
St.MONEY = "USD" .. tostring(RC.costs and RC.costs.year or "")

-- "$850K", "$12.3M", "$4.50B".
function St.money(dollars)
	local v = tonumber(dollars) or 0
	local a = math.abs(v)
	if a >= 1e9 then
		return string.format("$%.2fB", v / 1e9)
	elseif a >= 1e6 then
		return string.format("$%.1fM", v / 1e6)
	elseif a >= 1e3 then
		return string.format("$%.0fK", v / 1e3)
	end
	return string.format("$%.0f", v)
end
local money = St.money

local function call(object, method, ...)
	if object and object[method] then
		local ok, value = pcall(object[method], object, ...)
		if ok then
			return value
		end
	end
	return nil
end

local function now()
	return D.now()
end

---------------------------------------------------------------------------
-- Stat records
---------------------------------------------------------------------------

local function newStats(name)
	local st = { name = name, money = St.MONEY }
	for _, f in ipairs(FIELDS) do
		st[f] = 0
	end
	return st
end

-- Clears money fields kept in another unit. Returns how many records it changed.
function St.migrate(store)
	local n = 0
	for _, st in pairs(store) do
		if type(st) == "table" and st.money ~= St.MONEY then
			for f in pairs(MONEY_FIELDS) do
				st[f] = 0
			end
			st.money = St.MONEY
			n = n + 1
		end
	end
	return n
end

-- The stats of `rec` in `store` (S.players or St.allTime), created on first use.
local function statsIn(store, rec)
	local st = store[rec.key]
	if not st then
		st = newStats(rec.name)
		store[rec.key] = st
	end
	for _, f in ipairs(FIELDS) do
		st[f] = st[f] or 0
	end
	st.name = rec.name -- last known name, for display
	return st
end

local function bothStats(rec)
	return statsIn(S.players, rec), statsIn(St.allTime, rec)
end

local function changed()
	S.touch()
	St.dirty = true
end

---------------------------------------------------------------------------
-- Identity
---------------------------------------------------------------------------

-- UCID of the connected player called `playerName`, or nil (single player, no net).
function St.ucidOf(playerName)
	if not (net and net.get_player_list and net.get_name and net.get_player_info) then
		return nil
	end
	local ok, list = pcall(net.get_player_list)
	if not ok or type(list) ~= "table" then
		return nil
	end
	for _, id in ipairs(list) do
		local okName, name = pcall(net.get_name, id)
		if okName and name == playerName then
			local okUcid, ucid = pcall(net.get_player_info, id, "ucid")
			if okUcid and type(ucid) == "string" and ucid ~= "" then
				return ucid
			end
			return nil
		end
	end
	return nil
end

function St.keyOf(playerName)
	local ucid = St.ucidOf(playerName)
	if ucid then
		return ucid
	end
	if not St.warnedNames[playerName] then
		St.warnedNames[playerName] = true
		D.warn("stats: no UCID for player '" .. tostring(playerName) .. "' (single player or no net); stats kept under the name")
	end
	return "name:" .. tostring(playerName)
end

---------------------------------------------------------------------------
-- Messages and menus
---------------------------------------------------------------------------

local function tell(rec, text, seconds)
	if rec and rec.groupId then
		D.try("outTextForGroup", trigger.action.outTextForGroup, rec.groupId, text, seconds or cfg().messageSeconds)
	end
end

local function removeMenu(groupId)
	local path = St.menus[groupId]
	if path and missionCommands and missionCommands.removeItemForGroup then
		pcall(missionCommands.removeItemForGroup, groupId, path)
	end
	St.menus[groupId] = nil
end

local function menuShow(args)
	local rec = St.byGroup[args.groupId]
	local ok, text = pcall(args.build, rec, args)
	if not ok then
		D.err("stats menu: " .. tostring(text))
		return
	end
	D.try("outTextForGroup", trigger.action.outTextForGroup, args.groupId, text, cfg().messageSeconds)
end

local function addMenu(groupId)
	if not (cfg().menus and missionCommands and missionCommands.addSubMenuForGroup) then
		return
	end
	removeMenu(groupId) -- dynamic slots reuse group ids
	local ok, root = D.try("stats menu", missionCommands.addSubMenuForGroup, groupId, "Stats")
	if not ok or not root then
		return
	end
	St.menus[groupId] = root
	local add = missionCommands.addCommandForGroup
	add(groupId, "My stats", root, menuShow, { groupId = groupId, build = St.myStatsText })
	add(groupId, "My pending kills", root, menuShow, { groupId = groupId, build = St.pendingText })
	for _, scope in ipairs({ { id = "campaign", title = "Top 5 this campaign" }, { id = "all", title = "Top 5 all time" } }) do
		local okSub, sub = D.try("stats menu", missionCommands.addSubMenuForGroup, groupId, scope.title, root)
		if okSub and sub then
			for _, cat in ipairs(St.CATEGORIES) do
				add(groupId, cat.title, sub, menuShow, { groupId = groupId, build = St.topText, scope = scope.id, cat = cat.id })
			end
		end
	end
end

---------------------------------------------------------------------------
-- Live player records
---------------------------------------------------------------------------

local function inAir(unit)
	return call(unit, "inAir") == true
end

local function pendingValue(rec)
	local total = 0
	for _, kill in ipairs(rec.pending) do
		total = total + kill.value
	end
	return total
end

local function addFlight(rec)
	if rec.takeoffAt then
		local camp, all = bothStats(rec)
		local seconds = math.max(0, now() - rec.takeoffAt)
		camp.flown = camp.flown + seconds
		all.flown = all.flown + seconds
		rec.takeoffAt = nil
	end
end

local function removeRecord(rec)
	if St.players[rec.unitName] == rec then
		St.players[rec.unitName] = nil
	end
	if rec.groupId and St.byGroup[rec.groupId] == rec then
		St.byGroup[rec.groupId] = nil
		removeMenu(rec.groupId)
	end
	rec.gone = true
end

local function killLines(rec, parts)
	for _, kill in ipairs(rec.pending) do
		parts[#parts + 1] = string.format("  %s%s  %s", kill.name, kill.where and (" (" .. kill.where .. ")") or "", money(kill.value))
	end
end

function St.bank(rec, cp)
	local camp, all = bothStats(rec)
	local total = pendingValue(rec)
	for _, kill in ipairs(rec.pending) do
		camp[kill.kind] = camp[kill.kind] + 1
		all[kill.kind] = all[kill.kind] + 1
	end
	camp.value, all.value = camp.value + total, all.value + total
	camp.best, all.best = math.max(camp.best, total), math.max(all.best, total)
	camp.landings, all.landings = camp.landings + 1, all.landings + 1
	if #rec.pending > 0 then
		local parts = { string.format("Landed safely at %s. Banked:", cp.name) }
		killLines(rec, parts)
		parts[#parts + 1] = string.format("Total %s. This campaign %s, all time %s.", money(total), money(camp.value), money(all.value))
		tell(rec, table.concat(parts, "\n"))
		D.log(string.format("stats: %s banked %d kills worth %s at %s", rec.name, #rec.pending, money(total), cp.name))
		St.stats.banked = St.stats.banked + 1
	end
	rec.pending = {}
	rec.landing = nil
	changed()
	if total > 0 and RC.persist.saveSoon then
		RC.persist.saveSoon() -- banked kills are on disk within seconds, not at the next autosave
	end
end

-- What a player loses by ejecting, or by vanishing in the air (DCS drops a crippled
-- aircraft's player some time before he ejects: the playtest of 2026-12-29 took $102.8M off
-- a pilot 90 s before his ejection), waits here for his downed pilot (St.takeHeld).
local HOLD_SECONDS = 300
function St.hold(rec, total)
	if RC.csar and RC.csar.addEarnings and RC.csar.addEarnings(rec.side, rec.name, rec.unitName, total) then
		return -- (he is down already: a kill of his last weapon)
	end
	St.held[rec.unitName] = { name = rec.name, side = rec.side, pending = rec.pending, value = total, at = now() }
end

-- The money a pilot who just came down carries: a player's by name or aircraft, else
-- what his AI aircraft had destroyed.
function St.takeHeld(playerName, unitName)
	if not St.enabled then
		return 0
	end
	local player = playerName and playerName ~= "" and playerName or nil
	for _, rec in pairs(St.players) do
		if #rec.pending > 0 and ((player and rec.name == player and (rec.dying or rec.unitName == unitName))
			or (not player and rec.unitName == unitName)) then
			St.death(rec, "ejected") -- (the CSAR script heard of it first)
			break
		end
	end
	for name, held in pairs(St.held) do
		if now() - held.at <= HOLD_SECONDS and ((player and held.name == player and (not unitName or name == unitName))
			or (not player and name == unitName)) then
			St.held[name] = nil
			return held.value
		end
	end
	local earned = not player and unitName and St.aiEarned[unitName] or 0
	if earned > 0 then
		St.aiEarned[unitName] = nil
	end
	return earned
end

-- Loses the pending list. `death`: counts a death. `carried`: he may come down with it.
function St.lose(rec, reason, death, carried)
	local camp, all = bothStats(rec)
	if death then
		camp.deaths, all.deaths = camp.deaths + 1, all.deaths + 1
	end
	if #rec.pending > 0 then
		local total = pendingValue(rec)
		camp.lost, all.lost = camp.lost + total, all.lost + total
		local parts = { string.format("Pending kills lost (%s):", reason) }
		killLines(rec, parts)
		parts[#parts + 1] = string.format("Lost %s.", money(total))
		if carried then
			St.hold(rec, total)
			if reason == "ejected" and RC.config.csar and RC.config.csar.enabled then
				parts[#parts + 1] = "Your pilot carries it: a CSAR player who brings the pilot back earns it."
			end
		end
		tell(rec, table.concat(parts, "\n"))
		D.log(string.format("stats: %s lost %d pending kills worth %s (%s)", rec.name, #rec.pending, money(total), reason))
		St.stats.lost = St.stats.lost + 1
	end
	rec.pending = {}
	rec.landing = nil
	changed()
end

function St.register(unit)
	local playerName = call(unit, "getPlayerName")
	local unitName = call(unit, "getName")
	if not playerName or not unitName then
		return nil
	end
	local old = St.players[unitName]
	if old and old.name == playerName then
		return old
	end
	if old then
		St.leave(old)
	end
	local group = call(unit, "getGroup")
	local groupId = call(group, "getID")
	local side = D.sideName(call(unit, "getCoalition") or 0)
	local rec = {
		key = St.keyOf(playerName),
		name = playerName,
		side = side,
		unitName = unitName,
		groupId = groupId,
		typeName = call(unit, "getTypeName"),
		pending = {},
		airborne = inAir(unit),
	}
	if rec.airborne then
		rec.takeoffAt = now()
	end
	St.players[unitName] = rec
	if groupId then
		local previous = St.byGroup[groupId]
		if previous and previous ~= rec then
			St.leave(previous)
		end
		St.byGroup[groupId] = rec
		addMenu(groupId)
	end
	local camp, all = bothStats(rec)
	D.log(string.format("stats: %s (%s) in %s %s", playerName, rec.key, side, tostring(rec.typeName)))
	local held = St.held[unitName]
	if held and held.name == playerName and rec.airborne and now() - held.at <= HOLD_SECONDS then
		-- Still flying the same aircraft: DCS had only lost sight of him.
		St.held[unitName] = nil
		rec.pending = held.pending
		camp.lost, all.lost = math.max(0, camp.lost - held.value), math.max(0, all.lost - held.value)
		D.log(string.format("stats: %s is still flying; %d pending kills worth %s given back", playerName, #rec.pending, money(held.value)))
		changed()
	end
	return rec
end

function St.recordOf(unit)
	local name = call(unit, "getName")
	if not name then
		return nil
	end
	local rec = St.players[name]
	if rec then
		return rec
	end
	if call(unit, "getPlayerName") then
		return St.register(unit)
	end
	return nil
end

-- The player left the aircraft (slot change, disconnect, or the unit is gone).
function St.leave(rec)
	if rec.gone or rec.dying then
		return -- a death being settled: St.death reports it
	end
	if rec.landing and not rec.airborne then
		St.bank(rec, rec.landing.cp) -- on the ground at a friendly base, inside the delay
	elseif rec.airborne then
		addFlight(rec)
		St.lose(rec, "left the aircraft in the air", false, true)
	elseif #rec.pending > 0 then
		St.lose(rec, "left the aircraft away from a friendly base")
	end
	removeRecord(rec)
end

function St.death(rec, reason)
	if rec.gone then
		return
	end
	rec.dying = nil
	addFlight(rec)
	rec.airborne = false
	St.lose(rec, reason, true, reason == "ejected")
	removeRecord(rec)
end

-- DCS sends several events for one loss (dead, unit lost, crash, ejection, pilot dead)
-- in no fixed order: collect them for half a second and report the most telling one,
-- so an ejection is not reported as "killed" because the unit-lost event came first.
local DEATH_RANK = { killed = 1, crashed = 2, ejected = 3 }
function St.dyingEvent(rec, reason)
	if rec.gone then
		return
	end
	if rec.dying then
		if DEATH_RANK[reason] > DEATH_RANK[rec.dying] then
			rec.dying = reason
		end
		return
	end
	rec.dying = reason
	timer.scheduleFunction(function()
		if rec.dying then
			St.death(rec, rec.dying)
		end
		return nil
	end, nil, now() + 0.5)
end

---------------------------------------------------------------------------
-- Bases
---------------------------------------------------------------------------

local function buildBaseNames()
	St.baseByName = {}
	for _, cp in ipairs(S.cpList) do
		if cp.airbaseName then
			St.baseByName[cp.airbaseName] = cp
		end
		for _, pad in ipairs(cp.helipads or {}) do
			if pad.rcName then
				St.baseByName[pad.rcName] = cp
			end
		end
	end
	for _, objective in ipairs(S.objectiveList) do
		if (objective.kind == "carrier" or objective.kind == "lha") and S.cps[objective.cp] then
			for _, group in ipairs(objective.groups) do
				for _, unit in ipairs(group.units) do
					if unit.name then
						St.baseByName[unit.name] = S.cps[objective.cp]
					end
				end
			end
		end
	end
end

-- The control point a landing happened at: the airbase/helipad/ship DCS reports,
-- else the nearest base whose radius contains the point. nil = away from any base.
function St.baseAt(place, point)
	local placeName = call(place, "getName")
	if placeName and St.baseByName[placeName] then
		return St.baseByName[placeName]
	end
	point = point or call(place, "getPoint")
	if not point then
		return nil
	end
	local best, bestD = nil, math.huge
	for _, cp in ipairs(S.cpList) do
		if cp.type ~= "offmap" and cp.type ~= "carrier" and cp.type ~= "lha" then
			local dx, dy = cp.pos.x - point.x, cp.pos.y - point.z
			local d = math.sqrt(dx * dx + dy * dy)
			if d <= (cp.captureRadius or cfg().baseRadius) and d < bestD then
				best, bestD = cp, d
			end
		end
	end
	return best
end

function St.landed(rec, unit, place)
	rec.airborne = false
	addFlight(rec)
	local cp = St.baseAt(place, call(unit, "getPoint"))
	if cp and cp.owner == rec.side then
		local landing = { cp = cp, at = now() }
		rec.landing = landing
		timer.scheduleFunction(function()
			if rec.gone or rec.dying or rec.landing ~= landing or rec.airborne then
				return nil -- left (handled there), or a touch-and-go: the list stays pending
			end
			local live = Unit.getByName(rec.unitName)
			if live and call(live, "isExist") and not inAir(live) and (call(live, "getLife") or 0) >= 1 then
				St.bank(rec, cp)
			end
			return nil
		end, nil, now() + cfg().bankDelay)
	elseif cp then
		St.lose(rec, "landed at " .. cp.name .. ", held by the enemy")
	elseif #rec.pending > 0 then
		tell(rec, string.format("Landed away from a base: %d kills worth %s still pending. Land at a friendly base to bank them.",
			#rec.pending, money(pendingValue(rec))), 15)
	end
end

function St.takeoff(rec, unit)
	if rec.airborne and rec.takeoffAt then
		return
	end
	rec.airborne = true
	rec.takeoffAt = now()
	rec.landing = nil
	local camp, all = bothStats(rec)
	camp.sorties, all.sorties = camp.sorties + 1, all.sorties + 1
	changed()
end

---------------------------------------------------------------------------
-- Valuation: what an object is worth, and whose it is. nil = not a campaign asset.
---------------------------------------------------------------------------

-- Real-world cost in dollars of DCS type `dcsType` (unit class `unitClass` for the
-- fallback), from stats.costOverrides, then rc_costs.
function St.costOf(dcsType, unitClass, group)
	local costs = RC.costs or {}
	local override = dcsType and cfg().costOverrides and cfg().costOverrides[dcsType]
	if tonumber(override) then
		return tonumber(override)
	end
	local cost = dcsType and costs.units and costs.units[dcsType]
	if cost then
		return cost
	end
	cost = unitClass and costs.classes and costs.classes[unitClass]
	if cost then
		return cost
	end
	return (costs.groups and costs.groups[group]) or 0
end

local function typeInfo(group, variant)
	return variant and S.data.unitTypes[group] and S.data.unitTypes[group][variant]
end

-- Cost and display name of Retribution unit type `variant` in `group`
-- ("ground", "ship", "aircraft"); `dcsType` when the caller knows it.
local function priceOf(group, variant, dcsType)
	local info = typeInfo(group, variant)
	dcsType = dcsType or (info and info.dcsType) or variant
	return St.costOf(dcsType, info and info.unitClass, group), info and info.name or variant
end

-- A building: its static type's cost, else the estimate for its objective category.
function St.buildingValue(objective, staticType)
	local costs = RC.costs or {}
	local override = staticType and cfg().costOverrides and cfg().costOverrides[staticType]
	if tonumber(override) then
		return tonumber(override)
	end
	if staticType and costs.units and costs.units[staticType] then
		return costs.units[staticType]
	end
	local structures = costs.structures or {}
	return structures[objective.category] or structures.default or 0
end

local KIND_OF = { vehicle = "ground", ship = "ship", static = "structure", scenery = "structure" }

local function valueEntry(entry)
	local unit, objective = entry.unit, entry.objective
	local kind = KIND_OF[unit.kind] or "ground"
	local value, name
	if unit.kind == "vehicle" then
		value, name = priceOf("ground", unit.src.variant, unit.type)
	elseif unit.kind == "ship" then
		value, name = priceOf("ship", unit.src.variant, unit.type)
	else
		value, name = St.buildingValue(objective, unit.kind == "static" and unit.type or nil), unit.src.name or unit.type
	end
	local pos = S.unitPos[unit.id] or unit.src.pos
	return {
		name = tostring(name or unit.type), where = objective.name, value = value, kind = kind,
		side = objective.owner, pos = pos and { x = pos.x, y = pos.y } or nil,
	}
end

local function isScenery(object)
	if not (Object and Object.Category and Object.getCategory) then
		return false
	end
	local ok, category = pcall(Object.getCategory, object)
	return ok and category == Object.Category.SCENERY
end

-- The target map building a dying map object is (rc_state: by the object's own size).
local function sceneryAt(point, object)
	local entry = S.sceneryTargetAt(point, object)
	return entry and entry.unit or nil
end

-- Valuation of a DCS object (unit, static, scenery) or nil.
function St.valueOf(object, name)
	name = name or call(object, "getName")
	if not name then
		return nil
	end
	name = tostring(name)
	local cached = St.seen[name]
	if cached then
		return cached
	end
	local val = nil
	local entry = S.byName[name]
	if not entry and string.sub(name, 1, 5) == "RC|D|" and RC.dress and RC.dress.valueOf then
		val = RC.dress.valueOf(name) -- site dressing (owner: still pays the player)
		if val then
			val.t = now()
			St.seen[name] = val
		end
		return val
	end
	if not entry and string.sub(name, 1, 5) == "RC|P|" and RC.parked and RC.parked.valueOf then
		val = RC.parked.valueOf(name) -- a parked squadron aircraft (rc_parked): its real-world cost
		if val then
			val.t = now()
			St.seen[name] = val
		end
		return val
	end
	if entry then
		if entry.objective.virtual or not RC.state.partSpawned(entry.group, entry.unit) or not entry.unit.alive then
			return nil
		end
		val = valueEntry(entry)
	elseif RC.ground and RC.ground.unitGroup[name] then
		local record = RC.ground.groups[RC.ground.unitGroup[name]]
		if record then
			local value, display = priceOf("ground", record.units[name])
			val = { name = tostring(display or "vehicle"), where = "front", value = value, kind = "ground", side = record.side }
		end
	else
		local groupName = string.match(name, "^(.*)%-%d+$")
		local squadronId = groupName and RC.air and RC.air.groupSquadron[groupName]
		local sq = squadronId and S.squadrons[squadronId]
		if sq then
			local value, display = priceOf("aircraft", sq.aircraft, sq.dcsType)
			val = { name = tostring(display or sq.dcsType), where = sq.name, value = value, kind = "air", side = sq.side }
		elseif isScenery(object) then
			local point = call(object, "getPoint")
			local unit = point and sceneryAt(point, object)
			local objective = unit and St.sceneryObjective[unit.id]
			if objective then
				val = {
					name = tostring(unit.src.name or "building"), where = objective.name, value = St.buildingValue(objective),
					kind = "structure", side = objective.owner, pos = { x = unit.src.pos.x, y = unit.src.pos.y },
				}
			end
		end
	end
	if not val then
		-- An enemy player's aircraft: counts as an air kill, worth nothing (owner).
		local victimPlayer = call(object, "getPlayerName")
		if victimPlayer then
			local desc = call(object, "getDesc")
			local air = desc and (desc.category == 0 or desc.category == 1)
			val = {
				name = "player " .. tostring(victimPlayer), where = tostring(call(object, "getTypeName")), value = 0,
				kind = air and "air" or "ground", side = D.sideName(call(object, "getCoalition") or 0), player = true,
			}
		end
	end
	if val then
		val.t = now()
		St.seen[name] = val
	end
	return val
end

-- Puts `name` on rec's pending list if it is an enemy campaign asset killed in the air.
function St.credit(rec, name, val, unit)
	if not val or St.credited[name] or rec.gone then
		return false
	end
	if val.side == rec.side or (val.side ~= "blue" and val.side ~= "red") then
		return false -- friendly fire or neutral
	end
	if not rec.airborne then
		local live = unit or Unit.getByName(rec.unitName)
		if not inAir(live) then
			return false -- only kills made in the air count
		end
	end
	St.credited[name] = true
	rec.pending[#rec.pending + 1] = { name = val.name, where = val.where, value = val.value, kind = val.kind }
	St.stats.kills = St.stats.kills + 1
	tell(rec, string.format("Destroyed %s (%s). Pending: %d kills worth %s. Land at a friendly base to bank them.",
		val.name, money(val.value), #rec.pending, money(pendingValue(rec))), 10)
	return true
end

-- An AI aircraft's kill: what its pilot carries if he ejects (rc_csar).
function St.aiKill(killer, victim)
	local desc = call(killer, "getDesc")
	if type(desc) ~= "table" or not (desc.category == 0 or desc.category == 1) then
		return
	end
	local name, val = call(killer, "getName"), St.valueOf(victim)
	local side = D.sideName(call(killer, "getCoalition") or 0)
	if name and val and val.side ~= side and (val.side == "blue" or val.side == "red") then
		name = tostring(name)
		St.aiEarned[name] = (St.aiEarned[name] or 0) + val.value
	end
end

local function liveRecord(rec)
	return rec and not rec.gone and St.players[rec.unitName] == rec
end

-- A campaign object died with no kill event for a player: the last player hit, then
-- a player's weapon impact near it, get the credit.
local function creditDeath(object, name)
	if St.credited[name] then
		return
	end
	local val = St.valueOf(object, name)
	if not val then
		return
	end
	local c = cfg()
	local hit = St.lastHit[name]
	if hit and liveRecord(hit.rec) and now() - hit.t <= c.hitCreditSeconds then
		St.credit(hit.rec, name, val)
		return
	end
	local point = call(object, "getPoint")
	local x, z = point and point.x, point and point.z
	if not x and val.pos then
		x, z = val.pos.x, val.pos.y
	end
	if not x then
		return
	end
	local best = nil
	for _, impact in ipairs(St.impacts) do
		local dx, dz = impact.x - x, impact.z - z
		if now() - impact.t <= c.impactCreditSeconds and dx * dx + dz * dz <= c.impactRadius * c.impactRadius
			and liveRecord(impact.rec) and (not best or impact.t > best.t) then
			best = impact
		end
	end
	if best then
		St.credit(best.rec, name, val)
	end
end

---------------------------------------------------------------------------
-- Player weapons (for buildings, which seldom report a kill or hit)
---------------------------------------------------------------------------

local function trackStep()
	local t = now()
	for i = #St.weapons, 1, -1 do
		local w = St.weapons[i]
		local exists = call(w.weapon, "isExist")
		if exists then
			w.last = call(w.weapon, "getPoint") or w.last
			if t - w.t > 180 then
				table.remove(St.weapons, i)
			end
		else
			table.remove(St.weapons, i)
			if w.last then
				St.impacts[#St.impacts + 1] = { rec = w.rec, x = w.last.x, z = w.last.z, t = t }
				if #St.impacts > 60 then
					table.remove(St.impacts, 1)
				end
			end
		end
	end
	if #St.weapons == 0 then
		St.tracking = false
		return nil
	end
	return t + 0.5
end

local function trackWeapon(rec, weapon)
	local desc = call(weapon, "getDesc")
	if not desc or #St.weapons >= cfg().maxTrackedWeapons then
		return
	end
	-- Weapon.Category: SHELL 0, MISSILE 1, ROCKET 2, BOMB 3; MissileCategory AAM 1, SAM 2.
	local c = desc.category
	if not (c == 3 or c == 2 or (c == 1 and desc.missileCategory ~= 1 and desc.missileCategory ~= 2)) then
		return
	end
	St.weapons[#St.weapons + 1] = { rec = rec, weapon = weapon, t = now(), last = call(weapon, "getPoint") }
	if not St.tracking then
		St.tracking = true
		timer.scheduleFunction(function()
			local ok, nextTime = pcall(trackStep)
			if not ok then
				D.err("stats weapons: " .. tostring(nextTime))
				St.tracking = false
				return nil
			end
			return nextTime
		end, nil, now() + 0.5)
	end
end

---------------------------------------------------------------------------
-- Events (called first by rc_events' handler)
---------------------------------------------------------------------------

function St.onEvent(event)
	if not St.enabled then
		return
	end
	local id = event.id
	local ev = world.event
	if id == ev.S_EVENT_BIRTH or id == ev.S_EVENT_PLAYER_ENTER_UNIT then
		local born = call(event.initiator, "getName")
		if born then
			St.aiEarned[tostring(born)] = nil -- (names are used again: a new sortie starts at nothing)
		end
		if call(event.initiator, "getPlayerName") then
			St.register(event.initiator)
		end
	elseif id == ev.S_EVENT_TAKEOFF or id == ev.S_EVENT_RUNWAY_TAKEOFF then
		local rec = St.recordOf(event.initiator)
		if rec then
			St.takeoff(rec, event.initiator)
		end
	elseif id == ev.S_EVENT_LAND then
		local rec = St.recordOf(event.initiator)
		if rec then
			St.landed(rec, event.initiator, event.place)
		end
	elseif id == ev.S_EVENT_SHOT then
		local rec = St.recordOf(event.initiator)
		if rec and event.weapon then
			trackWeapon(rec, event.weapon)
		end
	elseif id == ev.S_EVENT_HIT then
		local rec = St.recordOf(event.initiator)
		local name = rec and call(event.target, "getName")
		if name and St.valueOf(event.target, name) then
			St.lastHit[tostring(name)] = { rec = rec, t = now() }
		end
	elseif id == ev.S_EVENT_KILL then
		local rec = St.recordOf(event.initiator)
		local name = rec and call(event.target, "getName")
		if name then
			St.credit(rec, tostring(name), St.valueOf(event.target, name), event.initiator)
		elseif not rec then
			St.aiKill(event.initiator, event.target)
		end
	elseif id == ev.S_EVENT_DEAD or id == ev.S_EVENT_UNIT_LOST or id == ev.S_EVENT_CRASH
		or id == ev.S_EVENT_PILOT_DEAD or id == ev.S_EVENT_EJECTION then
		local name = call(event.initiator, "getName")
		local rec = name and St.players[tostring(name)]
		if rec then
			local reason = (id == ev.S_EVENT_EJECTION) and "ejected" or (id == ev.S_EVENT_CRASH) and "crashed" or "killed"
			St.dyingEvent(rec, reason)
		elseif name and (id == ev.S_EVENT_DEAD or id == ev.S_EVENT_UNIT_LOST or id == ev.S_EVENT_CRASH) then
			creditDeath(event.initiator, tostring(name))
		end
	elseif id == ev.S_EVENT_PLAYER_LEAVE_UNIT then
		local name = call(event.initiator, "getName")
		local rec = name and St.players[tostring(name)]
		if rec then
			St.leave(rec)
		end
	elseif id == ev.S_EVENT_MISSION_END then
		for _, rec in pairs(St.players) do
			addFlight(rec)
			if #rec.pending > 0 then
				D.log(string.format("stats: mission end, %s still had %d pending kills worth %s (not banked)",
					rec.name, #rec.pending, money(pendingValue(rec))))
			end
		end
	end
end

-- Every few seconds: players whose unit vanished without an event, and old credit data.
local function sweep()
	local t = now()
	for _, rec in pairs(St.players) do
		local unit = Unit.getByName(rec.unitName)
		if not unit or not call(unit, "isExist") or call(unit, "getPlayerName") ~= rec.name then
			St.leave(rec)
		end
	end
	local c = cfg()
	local keep = math.max(c.hitCreditSeconds, c.impactCreditSeconds) + 60
	for name, hit in pairs(St.lastHit) do
		if t - hit.t > keep then
			St.lastHit[name] = nil
		end
	end
	for name, held in pairs(St.held) do
		if t - held.at > HOLD_SECONDS then
			St.held[name] = nil
		end
	end
	for name, val in pairs(St.seen) do
		if t - val.t > keep then
			St.seen[name] = nil
		end
	end
	for i = #St.impacts, 1, -1 do
		if t - St.impacts[i].t > c.impactCreditSeconds then
			table.remove(St.impacts, i)
		end
	end
end

---------------------------------------------------------------------------
-- Rankings and texts
---------------------------------------------------------------------------

-- Top `n` entries of `scope` ("campaign" or "all") in category `cat`: list of
-- { key, name, n }, best first; ties by name. Zero entries are left out.
function St.top(scope, cat, n)
	local store = (scope == "campaign") and S.players or St.allTime
	local list = {}
	for key, st in pairs(store) do
		local v = tonumber(st[cat]) or 0
		if v > 0 then
			list[#list + 1] = { key = key, name = tostring(st.name or key), n = v }
		end
	end
	table.sort(list, function(a, b)
		if a.n ~= b.n then
			return a.n > b.n
		end
		if a.name ~= b.name then
			return a.name < b.name
		end
		return a.key < b.key
	end)
	local out = {}
	for i = 1, math.min(n or 5, #list) do
		out[i] = list[i]
	end
	return out
end

local function titleOf(cat)
	for _, c in ipairs(St.CATEGORIES) do
		if c.id == cat then
			return c.title
		end
	end
	return cat
end

function St.topText(_, args)
	local parts = { string.format("Top 5 %s: %s", args.scope == "campaign" and "this campaign" or "all time", titleOf(args.cat)) }
	local list = St.top(args.scope, args.cat, 5)
	for i, e in ipairs(list) do
		parts[#parts + 1] = string.format("%d. %s  %s", i, e.name, MONEY_FIELDS[args.cat] and money(e.n) or string.format("%d", e.n))
	end
	if #list == 0 then
		parts[#parts + 1] = "Nobody yet."
	end
	return table.concat(parts, "\n")
end

local function hours(seconds)
	return string.format("%.1f h", (seconds or 0) / 3600)
end

function St.myStatsText(rec)
	if not rec then
		return "No player in this aircraft."
	end
	local camp, all = S.players[rec.key] or newStats(rec.name), St.allTime[rec.key] or newStats(rec.name)
	local parts = { "Stats for " .. rec.name .. "   (this campaign / all time)" }
	local rows = {
		{ "Value banked", "value" }, { "Air kills", "air" }, { "Ground kills", "ground" }, { "Ship kills", "ship" },
		{ "Structures", "structure" }, { "Best sortie", "best" }, { "Sorties", "sorties" },
		{ "Safe landings", "landings" }, { "Deaths", "deaths" }, { "Value lost", "lost" },
		{ "Pilots rescued", "rescues" },
	}
	for _, row in ipairs(rows) do
		local f = row[2]
		if MONEY_FIELDS[f] then
			parts[#parts + 1] = string.format("%s: %s / %s", row[1], money(camp[f]), money(all[f]))
		else
			parts[#parts + 1] = string.format("%s: %d / %d", row[1], camp[f] or 0, all[f] or 0)
		end
	end
	parts[#parts + 1] = string.format("Flight time: %s / %s", hours(camp.flown), hours(all.flown))
	parts[#parts + 1] = string.format("Pending now: %d kills worth %s", #rec.pending, money(pendingValue(rec)))
	return table.concat(parts, "\n")
end

function St.pendingText(rec)
	if not rec then
		return "No player in this aircraft."
	end
	if #rec.pending == 0 then
		return "No pending kills."
	end
	local parts = { "Pending kills (land at a friendly base to bank them):" }
	killLines(rec, parts)
	parts[#parts + 1] = string.format("Total %s.", money(pendingValue(rec)))
	return table.concat(parts, "\n")
end

---------------------------------------------------------------------------
-- CSAR (rc_csar): rescues are banked at once (the rescue ends at a friendly base)
---------------------------------------------------------------------------

-- The player of DCS unit `unit` brought `count` pilots worth `value` dollars home.
function St.rescue(unit, value, count, text)
	if not St.enabled then
		return false
	end
	local rec = St.recordOf(unit)
	if not rec or rec.gone then
		return false
	end
	local camp, all = bothStats(rec)
	camp.rescues, all.rescues = camp.rescues + (count or 1), all.rescues + (count or 1)
	camp.value, all.value = camp.value + value, all.value + value
	tell(rec, string.format("%s\nBanked %s. This campaign %s, all time %s.", text or "Pilots rescued.", money(value),
		money(camp.value), money(all.value)))
	D.log(string.format("stats: %s rescued %d pilots worth %s", rec.name, count or 1, money(value)))
	changed()
	if RC.persist.saveSoon then
		RC.persist.saveSoon()
	end
	return true
end

-- Player `playerName`'s own downed pilot was captured or lost: its value goes to "lost".
function St.pilotLost(playerName, value)
	if not (St.enabled and playerName and playerName ~= "") then
		return false
	end
	local camp, all = bothStats({ key = St.keyOf(playerName), name = playerName })
	camp.lost, all.lost = camp.lost + value, all.lost + value
	changed()
	return true
end

---------------------------------------------------------------------------
-- The all-time file
---------------------------------------------------------------------------

local function loadAllTime()
	St.allTime = {}
	local P = RC.persist
	if not (P.available and lfs and lfs.writedir) then
		D.log("stats: persistence is off; all-time stats live only for this mission")
		return
	end
	St.path = lfs.writedir() .. RC.config.persistence.folder .. "/" .. cfg().file
	local saved, from, err, exists = P.readTable(St.path, 1)
	if saved and type(saved.players) ~= "table" then
		saved, err = nil, "no players table"
	end
	if not saved then
		if exists then
			D.err("stats: all-time file unreadable (" .. tostring(err) .. "); kept as " .. St.path .. ".bad, starting empty")
			pcall(P.writeAtomic, St.path .. ".bad", P.readText(St.path))
		else
			D.log("stats: no all-time stats file yet at " .. St.path)
		end
		return
	end
	if from ~= St.path then
		D.warn("stats: " .. St.path .. (exists and (" is unreadable (" .. tostring(err) .. ")") or " is missing")
			.. "; all-time stats taken from " .. from)
	else
		pcall(P.writeAtomic, St.path .. ".1", P.readText(St.path)) -- one backup per mission start
	end
	St.allTime = saved.players
	local n = 0
	for _ in pairs(St.allTime) do
		n = n + 1
	end
	D.log("stats: all-time stats of " .. n .. " players loaded")
end

-- Called from RC.persist.save. Writes the all-time file if it changed (or force).
function St.save(force)
	if not St.path or not (St.dirty or force) then
		return false
	end
	local text = RC.persist.serialize({ format = 2, money = St.MONEY, runtime = RC.VERSION, players = St.allTime })
	RC.persist.writeAtomic(St.path, text)
	St.dirty = false
	return true
end

function St.start()
	if not cfg().enabled then
		D.log("stats: switched off in the config")
		return
	end
	S.players = S.players or {}
	St.sceneryObjective = {}
	for _, objective in ipairs(S.objectiveList) do
		for _, group in ipairs(objective.groups) do
			for _, unit in ipairs(group.units) do
				if unit.kind == "scenery" then
					St.sceneryObjective[unit.id] = objective
				end
			end
		end
	end
	buildBaseNames()
	loadAllTime()
	local cleared = St.migrate(S.players) + St.migrate(St.allTime)
	if cleared > 0 then
		D.warn("stats: " .. cleared .. " player records kept value in Retribution points; their value banked, best sortie"
			.. " and value lost start again in " .. St.MONEY .. " (kill counts kept)")
		changed()
	end
	St.enabled = true
	D.every("stats sweep", cfg().sweepSeconds, sweep)
	local n = 0
	for _ in pairs(S.players) do
		n = n + 1
	end
	D.log("stats: on (" .. n .. " players in this campaign, score only)")
end
