-- rc_csar: combat search and rescue (owner 2026-11-29: "take the csar portion" of
-- Foothold 6.5.6, and pay for a rescue what the pilot's training cost).
--
-- Built on MOOSE's CSAR class, one instance per coalition, following Foothold's design.
-- Foothold's scripts carry no licence, so none of its code is used (owner's rule:
-- Foothold and Pretense give ideas only). What Foothold does, and what we do:
--   * A pilot who ejects over land or sea comes down as a downed-pilot group with a
--     radio beacon (MOOSE: ADF beacon, MAYDAY to the side's helicopters, F10 > CSAR
--     menu: list, who is on board, flare, smoke, smoke at the nearest drop-off).
--   * Landing inside an enemy base: captured at once (Foothold: enemy zone). Landing
--     near an own base: walks home (Foothold: friendly zone), nobody needs to fly.
--   * Pick-up by a helicopter landing next to the pilot or hovering over them (Foothold's
--     hover distance and height); drop-off by landing at an own airfield, FOB or FARP
--     (MOOSE: friendly airbase or "MASH"; our bases added to its nearest-MASH test).
--   * At most csar.maxPilots on the map per side, the oldest goes when a new one comes
--     down (Foothold Max_CSAR_At_Once); AI pilots too, at csar.aiChance (Foothold 50 %).
--   * Saved over the restart and put back, newest first, at most csar.maxRestore.
--   * AI rescue helicopters for red's pilots (Foothold's red CSAR flights): see
--     "AI rescue helicopters" below.
--   * An F10 mark point (DCS's orange circle pin) on each waiting pilot, for the
--     pilot's own side (Foothold's CSAR markers): see "F10 map" below.
--   * Not taken from Foothold: hostile infantry at the pick-up, enemy pilots captured
--     for intel, rank credits.
-- Carried money (owner, 2026-12-29): a pilot who ejects carries what he had earned and
-- not banked (a player's pending kills; the value an AI crew had destroyed; rc_stats
-- St.takeHeld). The player who brings him back banks it on top of the reward below. It
-- is score, like every banked kill: no budget. Saved with the pilot.
-- Rewards (our own): the pilot is worth what the US Air Force spends to train a
-- basic qualified pilot of that type (rc_training, docs/REAL_WORLD_COSTS.md):
--   rescued  -> the rescuing player's stats (score), the side's budget (that value at
--               the campaign's own price rate, see C.budgetRate) and, if the squadron
--               counts pilots, the pilot back in the squadron;
--   home     -> the pilot back in the squadron (no reward: nobody flew);
--   captured, killed on the ground, lost with the helicopter, or not picked up within
--   csar.timeoutMinutes -> the same value off the budget (csar.lossCosts) and into the
--               downed player's "value lost".
--
-- Checked against Moose_.lua (CSAR 1.1.39): CSAR:New(Coalition, Template, Alias), the
-- fields set in setup() (all read by CSAR's own code), SetOwnSetPilotGroups,
-- __Start, OnAfterPilotDown(From, Event, To, Group, Frequency, Leadername,
-- CoordinatesText, Playername), OnAfterBoarded(From, Event, To, Heliname,
-- Woundedgroupname, Description), OnAfterRescued(From, Event, To, HeliUnit, HeliName,
-- PilotsSaved), the downedPilots entries (group, name, typename, originalUnit, player,
-- desc, alive), _AddCsar(coalition, country, COORDINATE, typeName, unitName,
-- playerName, freq, noMessage, description, forcedesc) as CSAR:onafterLoad uses it,
-- _RemoveNameFromDownedPilots(name, force), _GetClosestMASH(heli) -> distance, name,
-- COORDINATE (or -1). The template groups are written by the converter
-- (converter/miz.py place_csar_templates). Stubbed tests only: not run in DCS.

RC.csar = {}
local C = RC.csar
local D = RC.dcs
local S = RC.state

C.instances = {} -- side -> MOOSE CSAR
C.pilots = {} -- downed-pilot group name -> record (on the ground, waiting)
C.carried = {} -- helicopter unit name -> { [group name] = record }
C.aiFlights = {} -- AI rescue helicopter group name -> flight (C.aiTick)
C.aiReadyAt = { blue = 0, red = 0 } -- no launch before (after a helicopter was lost)
C.stats = { down = 0, rescued = 0, home = 0, captured = 0, killed = 0, timeout = 0, lostInHeli = 0, restored = 0,
	ignored = 0, value = 0, aiLaunched = 0, aiRescued = 0, aiLost = 0, aiGaveUp = 0 }
C.rate = nil -- budget units per real-world million dollars (C.budgetRate)

local SIDES = { "blue", "red" }

local function cfg()
	return RC.config.csar
end

local function now()
	return RC.economy and RC.economy.now and RC.economy.now() or D.now()
end

local function call(object, method, ...)
	if object and object[method] then
		local ok, value = pcall(object[method], object, ...)
		if ok then
			return value
		end
	end
	return nil
end

local function money(v)
	return RC.stats and RC.stats.money and RC.stats.money(v) or string.format("$%.0f", v or 0)
end

local function tellSide(side, text, seconds)
	D.try("outTextForCoalition", trigger.action.outTextForCoalition, D.sideId(side), text, seconds or cfg().messageSeconds)
end

---------------------------------------------------------------------------
-- What a pilot is worth
---------------------------------------------------------------------------

-- Dollars (US 2024) and training class of a pilot of DCS type `dcsType`.
function C.valueOf(dcsType, helicopter)
	local t = RC.training or { classes = {}, types = {} }
	local class = dcsType and t.types[dcsType]
	if not class then
		class = helicopter and (t.helicopterDefault or "helo_utility") or (t.default or "f16")
	end
	local override = cfg().valueOverrides and cfg().valueOverrides[class]
	if tonumber(override) then
		return tonumber(override), class
	end
	local entry = t.classes[class]
	return entry and entry.usd or 0, class
end

local function median(list)
	table.sort(list)
	local n = #list
	if n == 0 then
		return nil
	end
	if n % 2 == 1 then
		return list[(n + 1) / 2]
	end
	return (list[n / 2] + list[n / 2 + 1]) / 2
end

-- Budget units per real-world million dollars: the median, over this campaign's
-- aircraft, of Retribution's price divided by the real-world cost in millions
-- (rc_costs). Retribution's budget is nominally in millions, but its prices are game
-- prices (an F-16C costs 22 against $36.2M in rc_costs): this keeps a rescue worth the same
-- share of an aircraft as in the real world. csar.budgetPerMillion when no type has both.
function C.budgetRate()
	if C.rate then
		return C.rate
	end
	local ratios = {}
	local aircraft = S.data and S.data.unitTypes and S.data.unitTypes.aircraft or {}
	for _, info in pairs(aircraft) do
		local price = tonumber(info.price)
		local cost = RC.costs and RC.costs.units and info.dcsType and RC.costs.units[info.dcsType]
		if price and price > 0 and cost and cost > 0 then
			ratios[#ratios + 1] = price / (cost / 1e6)
		end
	end
	C.rate = median(ratios) or cfg().budgetPerMillion
	C.rateTypes = #ratios
	return C.rate
end

-- Budget amount for a pilot worth `usd` dollars.
function C.budgetAmount(usd)
	return (usd or 0) / 1e6 * C.budgetRate() * (cfg().budgetFactor or 1)
end

---------------------------------------------------------------------------
-- Places
---------------------------------------------------------------------------

local BASE_KINDS = { airbase = true, fob = true, farp = true }

-- Nearest control point of `side` (airfield, FOB or FARP) to data point `pos`.
local function nearestBase(side, pos)
	local best, bestD
	for _, cp in ipairs(S.cpList) do
		if cp.owner == side and BASE_KINDS[cp.type] and cp.pos then
			local d = RC.theater.distance(cp.pos, pos)
			if not bestD or d < bestD then
				best, bestD = cp, d
			end
		end
	end
	return best, bestD
end
C.nearestBase = nearestBase

local function enemyOf(side)
	return side == "blue" and "red" or "blue"
end

local function squadronOf(unitName)
	local groupName = unitName and string.match(unitName, "^(.*)%-%d+$")
	local id = groupName and RC.air and RC.air.groupSquadron and RC.air.groupSquadron[groupName]
	return id and S.squadrons[id] and id or nil
end

local function describe(rec)
	local who = (rec.player and rec.player ~= "") and rec.player or "AI pilot"
	return string.format("%s (%s)", who, tostring(rec.type))
end

local function carries(rec, text)
	return (rec.money or 0) > 0 and string.format(text, money(rec.money)) or ""
end

-- More money for a pilot who is down or on board already (his last weapon hit after he
-- ejected). Returns whether there is such a pilot.
function C.addEarnings(side, player, unitName, usd)
	local function his(rec)
		return rec.side == side and not rec.settled and ((rec.player and rec.player == player)
			or (not rec.player and unitName and rec.unit == unitName))
	end
	local lists = { C.pilots }
	for _, list in pairs(C.carried) do
		lists[#lists + 1] = list
	end
	for _, list in ipairs(lists) do
		for _, rec in pairs(list) do
			if his(rec) then
				rec.money = (rec.money or 0) + usd
				S.touch()
				return true
			end
		end
	end
	return false
end

---------------------------------------------------------------------------
-- Settling a pilot: rescued, home, or lost
---------------------------------------------------------------------------

local function squadronBack(rec)
	local sq = rec.squadron and S.squadrons[rec.squadron]
	if sq and sq.pilotLimit then
		sq.pilots = math.min(sq.pilotLimit, (sq.pilots or 0) + 1)
		return true
	end
	return false
end

local LOSS = { captured = "captured", killed = "killed on the ground", timeout = "not picked up in time: captured",
	lostInHeli = "lost with the rescue helicopter" }

-- outcome: "rescued", "home", "captured", "killed", "timeout", "lostInHeli".
-- Returns the budget change.
function C.settle(rec, outcome, rescuer)
	if rec.settled then
		return 0
	end
	rec.settled = outcome
	C.stats[outcome] = (C.stats[outcome] or 0) + 1
	local amount = C.budgetAmount(rec.value)
	local change = 0
	local back = false
	if outcome == "rescued" then
		change = amount
		back = squadronBack(rec)
		C.stats.value = C.stats.value + rec.value
	elseif outcome == "home" then
		back = squadronBack(rec)
	elseif cfg().lossCosts then
		change = -math.min(amount, math.max(0, S.budget[rec.side] or 0))
		if RC.stats and RC.stats.pilotLost then
			pcall(RC.stats.pilotLost, rec.player, rec.value)
		end
	end
	if change ~= 0 then
		S.budget[rec.side] = (S.budget[rec.side] or 0) + change
	end
	S.touch()
	local text
	if outcome == "rescued" then
		text = string.format("CSAR: %s rescued%s. Worth %s%s; budget +%.1f%s.", describe(rec),
			rescuer and (" by " .. rescuer) or "", money(rec.value), carries(rec, " and carrying %s"), change, back and ", pilot back in the squadron" or "")
	elseif outcome == "home" then
		text = string.format("CSAR: %s came down near %s and walked home%s.", describe(rec), rec.homeBase or "an own base",
			back and "; back in the squadron" or "")
	else
		text = string.format("CSAR: %s %s. %s%s.", describe(rec), LOSS[outcome] or outcome, money(rec.value),
			change ~= 0 and string.format(" lost; budget %.1f", change) or " of training lost")
	end
	tellSide(rec.side, text)
	D.log(string.format("csar: %s %s %s (%s, %s%s, budget %+.1f)", rec.side, outcome, describe(rec), tostring(rec.class),
		money(rec.value), carries(rec, ", carrying %s"), change))
	return change
end

-- Takes a waiting pilot off the map (captured, timed out) and out of MOOSE's list.
local function removePilot(rec)
	C.pilots[rec.group] = nil
	local inst = C.instances[rec.side]
	if inst then
		local found, entry = false, nil
		for _, e in pairs(inst.downedPilots or {}) do
			if e.name == rec.group or (e.group and call(e.group, "GetName") == rec.group) then
				found, entry = true, e
				break
			end
		end
		if found and entry.group then
			call(entry.group, "Destroy", false)
		end
		if inst._RemoveNameFromDownedPilots then
			pcall(inst._RemoveNameFromDownedPilots, inst, rec.group, true)
		end
	end
end

---------------------------------------------------------------------------
-- MOOSE CSAR callbacks
---------------------------------------------------------------------------

local function entryOf(inst, groupName)
	for _, e in pairs(inst.downedPilots or {}) do
		if e.group and call(e.group, "GetName") == groupName then
			return e
		end
	end
	return nil
end

-- A new record for MOOSE downed-pilot group `group` of `side`.
local function newRecord(side, groupName, typeName, unitName, player, pos, helicopter)
	local value, class = C.valueOf(typeName, helicopter)
	return {
		side = side, group = groupName, type = typeName or "?", class = class, value = value,
		unit = unitName, player = (player ~= "AI MIA" and player ~= "") and player or nil,
		squadron = squadronOf(unitName), x = pos.x, y = pos.y, downAt = now(),
	}
end

-- A pilot is on the ground (MOOSE PilotDown; frequency: the beacon in kHz).
function C.pilotDown(side, group, frequency)
	local inst = C.instances[side]
	local name = call(group, "GetName")
	if not name or C.pilots[name] then
		return nil -- (restored pilots are registered as they spawn)
	end
	local entry = inst and entryOf(inst, name) or {}
	local coord = call(group, "GetCoordinate")
	if not coord then
		return nil
	end
	local pos = { x = coord.x, y = coord.z }
	local typeName = entry.typename
	local unit = entry.originalUnit and Unit.getByName and Unit.getByName(entry.originalUnit)
	local desc = unit and call(unit, "getDesc")
	local helicopter = desc and desc.category == 1
	local rec = newRecord(side, name, typeName, entry.originalUnit, entry.player, pos, helicopter)
	local khz = tonumber(frequency)
	if khz then
		rec.freq = khz > 0 and khz or false
	end
	C.stats.down = C.stats.down + 1
	if rec.value <= 0 then
		C.stats.ignored = C.stats.ignored + 1
		removePilot(rec) -- an unmanned type: nobody to rescue
		return rec
	end
	if RC.stats and RC.stats.takeHeld then
		local okM, carried = pcall(RC.stats.takeHeld, rec.player, rec.unit)
		rec.money = okM and tonumber(carried) or 0
	end
	C.pilots[name] = rec
	local c = cfg()
	local enemyCp, enemyD = nearestBase(enemyOf(side), pos)
	if enemyCp and enemyD <= c.captureRadius then
		rec.homeBase = enemyCp.name
		removePilot(rec)
		C.settle(rec, "captured")
		return rec
	end
	local ownCp, ownD = nearestBase(side, pos)
	if ownCp and ownD <= c.homeRadius then
		rec.homeBase = ownCp.name
		removePilot(rec)
		C.settle(rec, "home")
		return rec
	end
	S.touch()
	tellSide(side, string.format("CSAR: %s down%s, worth %s%s (budget +%.1f if rescued). Helicopters: F10 > CSAR. %d min to pick up.",
		describe(rec), ownCp and string.format(", %.0f km from %s", ownD / 1000, ownCp.name) or "", money(rec.value),
		carries(rec, " and carrying %s for the player who brings them back"), C.budgetAmount(rec.value), c.timeoutMinutes))
	return rec
end

-- On board a helicopter (MOOSE Boarded).
function C.boarded(side, heliName, groupName)
	local rec = C.pilots[groupName]
	if not rec then
		return nil
	end
	C.pilots[groupName] = nil
	rec.heli = heliName
	C.carried[heliName] = C.carried[heliName] or {}
	C.carried[heliName][groupName] = rec
	S.touch()
	return rec
end

-- Dropped at an own base (MOOSE Rescued): every pilot that helicopter carried.
function C.rescued(side, heliUnit, heliName)
	local list = C.carried[heliName]
	C.carried[heliName] = nil
	if not list then
		return 0
	end
	local player = call(heliUnit, "GetPlayerName")
	local dcsUnit = call(heliUnit, "GetDCSObject") or (Unit.getByName and Unit.getByName(heliName))
	local n, value, lines = 0, 0, {}
	for _, rec in pairs(list) do
		C.settle(rec, "rescued", player)
		n, value = n + 1, value + rec.value + (rec.money or 0)
		lines[#lines + 1] = string.format("  %s  %s%s", describe(rec), money(rec.value), carries(rec, " + %s carried"))
	end
	if n > 0 and player and RC.stats and RC.stats.rescue then
		pcall(RC.stats.rescue, dcsUnit, value, n, "Pilots rescued:\n" .. table.concat(lines, "\n"))
	end
	return n
end

---------------------------------------------------------------------------
-- The check: lost pilots, timeouts, helicopters gone
---------------------------------------------------------------------------

local function unitAlive(name)
	local ok, unit = pcall(Unit.getByName, name)
	if not (ok and unit) then
		return false
	end
	local okE, exists = pcall(unit.isExist, unit)
	return okE and exists == true
end

-- MOOSE CSAR destroys the downed pilot's group at the pick-up and fires Boarded 5 s later
-- (Moose_.lua CSAR:_PickupUnit). A pilot whose group is gone but who is in a helicopter
-- by MOOSE's own list is on board, not dead (Dec 1 review: about one rescue in four was
-- booked as a killed pilot when the check fell in that gap).
local function inTransit(side, groupName)
	local inst = C.instances[side]
	local transit = inst and rawget(inst, "inTransitGroups")
	if type(transit) ~= "table" then
		return false
	end
	for _, groups in pairs(transit) do
		if type(groups) == "table" and groups[groupName] then
			return true
		end
	end
	return false
end
C.inTransit = inTransit

function C.check()
	local limit = cfg().timeoutMinutes * 60
	local grace = cfg().goneGraceSeconds or 15
	local t = now()
	for name, rec in pairs(C.pilots) do
		if not D.groupExists(name) then
			if inTransit(rec.side, name) then
				rec.goneAt = nil -- picked up: Boarded is on its way
			elseif not rec.goneAt then
				rec.goneAt = t -- seen gone once: Boarded may still come
			elseif t - rec.goneAt >= grace then
				C.pilots[name] = nil
				C.settle(rec, "killed")
			end
		elseif limit > 0 and t - (rec.downAt or t) > limit and not rec.aiFlight then
			removePilot(rec)
			C.settle(rec, "timeout")
		end
	end
	for heliName, list in pairs(C.carried) do
		if not unitAlive(heliName) then
			C.carried[heliName] = nil
			for _, rec in pairs(list) do
				C.settle(rec, "lostInHeli")
			end
		end
	end
end

---------------------------------------------------------------------------
-- Save and restore
---------------------------------------------------------------------------

-- Pilots waiting, and those on board (put back where they were picked up).
function C.snapshot()
	if not next(C.instances) then
		return S.savedCsar -- not running: keep what was saved
	end
	local out = {}
	local function add(rec)
		out[#out + 1] = { side = rec.side, type = rec.type, unit = rec.unit, player = rec.player, squadron = rec.squadron,
			x = rec.x, y = rec.y, downAt = rec.downAt, money = rec.money }
	end
	for _, rec in pairs(C.pilots) do
		add(rec)
	end
	for _, list in pairs(C.carried) do
		for _, rec in pairs(list) do
			add(rec)
		end
	end
	for _, flight in pairs(C.aiFlights) do
		for _, rec in ipairs(flight.carried) do
			add(rec) -- on board an AI rescue helicopter: back where it was picked up
		end
	end
	table.sort(out, function(a, b)
		return (a.downAt or 0) > (b.downAt or 0)
	end)
	return out
end

-- A pilot on the ground again at p.x, p.y (a saved one, or one an AI helicopter
-- gave up with): MOOSE spawns the group, we keep the record. Returns it, or nil.
function C.putBack(p)
	local inst = C.instances[p.side]
	if not inst then
		return nil
	end
	local h = land and land.getHeight and land.getHeight({ x = p.x, y = p.y }) or 0
	local ok, group = pcall(inst._AddCsar, inst, D.sideId(p.side), S.countryId(p.side),
		COORDINATE:New(p.x, h, p.y), p.type, p.unit, p.player, nil, true, nil, nil)
	local name = ok and group and call(group, "GetName")
	if not name then
		D.warn("csar: a pilot could not be put back on the ground: " .. tostring(group))
		return nil
	end
	local rec = newRecord(p.side, name, p.type, p.unit, p.player, { x = p.x, y = p.y })
	rec.squadron = (p.squadron and S.squadrons[p.squadron]) and p.squadron or rec.squadron
	rec.downAt = p.downAt or now()
	rec.money = tonumber(p.money) or 0
	C.pilots[name] = rec
	return rec
end

function C.restore(saved)
	if type(saved) ~= "table" or #saved == 0 then
		return 0
	end
	table.sort(saved, function(a, b)
		return (a.downAt or 0) > (b.downAt or 0) -- newest first (Foothold)
	end)
	local maxBack = math.min(cfg().maxRestore, cfg().maxPilots)
	local back, skipped, count = 0, 0, { blue = 0, red = 0 }
	for _, p in ipairs(saved) do
		if C.instances[p.side] and count[p.side] < maxBack and type(p.x) == "number" and type(p.y) == "number" then
			if C.putBack(p) then
				count[p.side] = count[p.side] + 1
				back = back + 1
			else
				skipped = skipped + 1
			end
		else
			skipped = skipped + 1
		end
	end
	C.stats.restored = back
	D.log(string.format("csar: %d downed pilots put back%s", back,
		skipped > 0 and string.format(" (%d not: over csar.maxRestore or no CSAR for the side)", skipped) or ""))
	return back
end

---------------------------------------------------------------------------
-- F10: Campaign > Downed pilots
---------------------------------------------------------------------------

function C.describe(side)
	local parts = { "== Downed pilots ==" }
	local limit = cfg().timeoutMinutes * 60
	local t = now()
	local list = {}
	for _, rec in pairs(C.pilots) do
		if rec.side == side then
			list[#list + 1] = rec
		end
	end
	table.sort(list, function(a, b)
		return a.value > b.value
	end)
	for _, rec in ipairs(list) do
		local cp, d = nearestBase(side, rec)
		local left = limit > 0 and math.max(0, (limit - (t - rec.downAt)) / 60) or nil
		parts[#parts + 1] = string.format("%s: %s%s%s%s", describe(rec), money(rec.value), carries(rec, " + %s carried"),
			cp and string.format(", %.0f km from %s", d / 1000, cp.name) or "",
			left and string.format(", %.0f min left", left) or "")
	end
	local carried = 0
	for _, l in pairs(C.carried) do
		for _, rec in pairs(l) do
			if rec.side == side then
				carried = carried + 1
			end
		end
	end
	if #list == 0 then
		parts[#parts + 1] = "None waiting."
	end
	for _, flight in pairs(C.aiFlights) do
		if flight.side == side then
			parts[#parts + 1] = string.format("AI rescue helicopter (%s from %s): %s", flight.type, flight.home.name,
				#flight.carried > 0 and (#flight.carried .. " on board, flying home") or "on the way")
		end
	end
	parts[#parts + 1] = string.format("On board a helicopter: %d. A rescue pays the pilot's training cost (budget x%.2f per $M).",
		carried, C.budgetRate() * (cfg().budgetFactor or 1))
	parts[#parts + 1] = "Pick up: land next to the pilot or hover low over them; drop off: land at an own airfield, FOB or FARP."
	return table.concat(parts, "\n")
end

---------------------------------------------------------------------------
-- F10 map: a mark on each waiting pilot, for the pilot's own side
-- (owner 2026-12-01: "orange circle map marks for friendly csar like in foothold")
---------------------------------------------------------------------------
-- As Foothold (leka1986/Lekas-Foothold, zoneCommanderv2.lua LogisticCommander
-- createCsarMarker / removeCsarMarker; idea only, our own code): each downed pilot gets
-- a read-only F10 mark point (DCS's own map pin, drawn as an orange circle with its
-- text) for the pilot's coalition only (the enemy sees nothing). Foothold's text:
-- "[player] Lost: N Credits" or "Downed pilot", then "ADF: nnn kHz". Ours: who and the
-- type, the ADF beacon, what a rescue pays, and "AI helicopter on the way" when one is
-- assigned. Drawn while the pilot waits on the ground: down, put back after a restart,
-- or put down again by an AI helicopter that gave up. Gone once the pilot is on board,
-- captured, timed out, killed or walked home. A mark point's text cannot be changed in
-- place, so it is re-made only when its text changes (Foothold does the same). Marks
-- are not saved: they follow C.pilots, which is. csar.marks: enabled, refreshSeconds.
-- Raw DCS markToCoalition through rc_dcs (D.markPoint; rc_marks ignores our own ids).
-- Stubbed tests only: not run in DCS.

C.marks = {} -- downed-pilot group name -> { side, pos, id, text }

local function marksCfg()
	return cfg().marks or {}
end

-- The pilot's ADF beacon in kHz (MOOSE PilotDown gives it; a pilot put back reads
-- MOOSE's own downedPilots entry, in Hz). nil when it has none.
local function freqOf(rec)
	if rec.freq == nil then
		local inst = C.instances[rec.side]
		local entry = inst and entryOf(inst, rec.group)
		local hz = entry and tonumber(entry.frequency)
		rec.freq = (hz and hz > 0) and hz / 1000 or false
	end
	return rec.freq or nil
end

function C.markText(rec)
	local who = (rec.player and rec.player ~= "") and ("[" .. rec.player .. "] " .. tostring(rec.type))
		or ("Downed pilot (" .. tostring(rec.type) .. ")")
	local lines = { who }
	local f = freqOf(rec)
	if f then
		lines[#lines + 1] = string.format("ADF: %.0f kHz", f)
	end
	lines[#lines + 1] = string.format("Rescue: +%.1f budget", C.budgetAmount(rec.value))
	if (rec.money or 0) > 0 then
		lines[#lines + 1] = "Carries " .. money(rec.money)
	end
	if rec.aiFlight and C.aiFlights[rec.aiFlight] then
		lines[#lines + 1] = "AI helicopter on the way"
	end
	return table.concat(lines, "\n")
end

local function unmark(name)
	local mark = C.marks[name]
	if mark then
		D.removeMark(mark.id)
		C.marks[name] = nil
	end
end

-- One mark point per waiting pilot whose group is on the map; re-made when its text changes.
function C.syncMarks()
	local want = {}
	if marksCfg().enabled then
		for name, rec in pairs(C.pilots) do
			if not rec.settled and (rec.value or 0) > 0 and D.groupExists(name) then
				want[name] = rec
			end
		end
	end
	local gone = {}
	for name in pairs(C.marks) do
		if not want[name] then
			gone[#gone + 1] = name
		end
	end
	for _, name in ipairs(gone) do
		unmark(name)
	end
	for name, rec in pairs(want) do
		local text = C.markText(rec)
		local mark = C.marks[name]
		if not (mark and mark.text == text) then
			local pos = { x = rec.x, y = rec.y }
			local id = D.markPoint(pos, text, D.sideId(rec.side))
			if id then
				unmark(name)
				C.marks[name] = { side = rec.side, pos = pos, id = id, text = text }
			end
		end
	end
	return C.marks
end

local function marksNow()
	D.try("csar marks", C.syncMarks)
end

---------------------------------------------------------------------------
-- AI rescue helicopters (owner 2026-11-29: "add the red ai csar helicopters to pick
-- up red pilots"; Foothold 6.5.6's red CSAR flights, our own code)
---------------------------------------------------------------------------
-- A side in csar.aiRescue.sides (red; blue can be switched on) sends AI helicopters
-- for its own downed pilots, at most aiRescue.flights at a time:
--   * for a pilot down at least delayMinutes (the side's players get the first chance),
--     not within clearKm of an enemy airfield, FOB or FARP (Foothold: 5 NM clear of blue
--     zones), from the nearest own airfield, FOB or FARP within rangeKm (Foothold 40 NM);
--   * one of the side's own transport helicopter types (its squadrons, aiRescue.types
--     order), else aiRescue.fallbackType; started in the air over its base, weapons hold,
--     evading fire; it is not taken from a squadron (Foothold's flights are extra too);
--   * it flies to the pilot and lands next to them: on the ground within pickupMeters for
--     pickupSeconds, the pilot is on board. Over the sea it cannot land and hovers: within
--     hoverMeters, under hoverHeightM and slower than hoverKmh for pickupSeconds also
--     takes the pilot on board (the winch). With a seat left it takes the next waiting
--     pilot within chainKm (Foothold chains within 10 NM), then flies home and lands;
--     there it is removed and its pilots are rescued: budget and squadron as a player's
--     rescue, no player stats;
--   * shot down: its pilots are lost (as with a player's helicopter) and the side sends
--     none for cooldownMinutes (Foothold 30 min). A player who picks the pilot up first
--     wins, and the helicopter turns to the next pilot or home. Its base lost: it flies to
--     the nearest own base. After flightMinutes it gives up and its pilots are put down
--     where it is. Flights are not saved; pilots on board go back on the ground where
--     they were picked up.
-- Raw DCS API (coalition.addGroup HELICOPTER, Controller:setTask Mission with the Land
-- task, setOption), as the F10 tankers (rc_support). Stubbed tests only: not run in DCS.

local function aiCfg()
	return cfg().aiRescue
end

function C.aiSides()
	local a = aiCfg()
	if not (a and a.sides) then
		return false
	end
	for _, side in ipairs(SIDES) do
		if a.sides[side] then
			return true
		end
	end
	return false
end

local function seatsOf(dcsType)
	local inst = C.instances.red or C.instances.blue
	return (cfg().capacity and cfg().capacity[dcsType]) or (inst and inst.AircraftType and inst.AircraftType[dcsType])
		or (CSAR and CSAR.AircraftType and CSAR.AircraftType[dcsType]) or 0
end

-- The side's rescue helicopter: the first of aiRescue.types its squadrons fly, else
-- aiRescue.fallbackType[side] (a stock DCS helicopter).
function C.aiType(side)
	local a = aiCfg()
	local own = {}
	for _, sq in ipairs(S.squadronList) do
		local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
		local dcsType = sq.dcsType or info.dcsType
		if sq.side == side and dcsType and info.helicopter ~= false then
			own[dcsType] = true
		end
	end
	for _, dcsType in ipairs(a.types) do
		if own[dcsType] then
			return dcsType
		end
	end
	return a.fallbackType and a.fallbackType[side]
end

local function fuelOf(dcsType)
	for _, info in pairs(S.data.unitTypes.aircraft or {}) do
		if info.dcsType == dcsType and tonumber(info.fuelMax) then
			return info.fuelMax
		end
	end
	return aiCfg().fuelKg[dcsType] or 600
end

local function wp(p, alt, speed, task)
	return { x = p.x, y = p.y, alt = alt, alt_type = "RADIO", type = "Turning Point", action = "Turning Point", speed = speed,
		task = task or { id = "ComboTask", params = { tasks = {} } } }
end

local function landTask(p, seconds)
	return { id = "ComboTask", params = { tasks = { { number = 1, auto = false, enabled = true, id = "Land",
		params = { point = { x = p.x, y = p.y }, durationFlag = true, duration = seconds } } } } }
end

-- From `from`: to the target pilot (land there), then home (land, stay).
local function routeFor(flight, from)
	local a = aiCfg()
	local alt, speed = a.cruiseAltM, a.cruiseKmh / 3.6
	local points = { wp(from, alt, speed) }
	if flight.target then
		points[#points + 1] = wp(flight.target, alt, speed, landTask(flight.target, 900))
	end
	points[#points + 1] = wp(flight.home.pos, alt, speed, landTask(flight.home.pos, 3600))
	return points
end

local function setRoute(flight, from)
	local ok, group = pcall(Group.getByName, flight.group)
	local controller = ok and group and group:getController()
	if controller then
		D.try("csar helicopter route", controller.setTask, controller,
			{ id = "Mission", params = { airborne = true, route = { points = routeFor(flight, from) } } })
	end
end

local function leadOf(flight)
	local ok, group = pcall(Group.getByName, flight.group)
	if not (ok and group) or call(group, "isExist") == false then
		return nil
	end
	local units = call(group, "getUnits")
	local unit = units and units[1]
	if not unit or call(unit, "isExist") == false then
		return nil
	end
	return unit
end

local function flatPos(unit)
	local p = call(unit, "getPoint")
	return p and { x = p.x, y = p.z } or nil
end

-- Hovering low and slow (owner, 2026-12-27: "if there are csar pilots in water the ai cannot
-- pick them up"): over the sea DCS's Land task can only hover, so the helicopter never
-- touches down and a landing alone never took the pilot on board. Within hoverHeightM
-- of the ground or the sea, slower than hoverKmh: the winch, as a player's hover pick-up.
local function hovering(unit, a)
	if call(unit, "inAir") == false then
		return false
	end
	local p = call(unit, "getPoint")
	if not p then
		return false
	end
	local ground = 0
	if land and land.getHeight then
		local ok, h = pcall(land.getHeight, { x = p.x, y = p.z })
		ground = (ok and tonumber(h)) or 0
	end
	if p.y - math.max(0, ground) > (a.hoverHeightM or 30) then
		return false
	end
	local v = call(unit, "getVelocity")
	local speed = v and math.sqrt((v.x or 0) ^ 2 + (v.z or 0) ^ 2) or 0
	return speed * 3.6 <= (a.hoverKmh or 15)
end
C.aiHovering = hovering

local function eligible(rec, a, t)
	if rec.aiFlight or rec.settled or (rec.value or 0) <= 0 then
		return false
	end
	if t - (rec.downAt or t) < a.delayMinutes * 60 then
		return false
	end
	local _, d = nearestBase(enemyOf(rec.side), rec)
	return not d or d >= a.clearKm * 1000
end

local function flightsOf(side)
	local n = 0
	for _, flight in pairs(C.aiFlights) do
		if flight.side == side then
			n = n + 1
		end
	end
	return n
end

local function setOptions(name)
	local air = AI and AI.Option and AI.Option.Air
	if air and air.id and air.val then
		if air.id.ROE and air.val.ROE and air.val.ROE.WEAPON_HOLD then
			D.setGroupOption(name, air.id.ROE, air.val.ROE.WEAPON_HOLD)
		end
		if air.id.REACTION_ON_THREAT and air.val.REACTION_ON_THREAT and air.val.REACTION_ON_THREAT.EVADE_FIRE then
			D.setGroupOption(name, air.id.REACTION_ON_THREAT, air.val.REACTION_ON_THREAT.EVADE_FIRE)
		end
	end
end

-- Sends a helicopter for the side's waiting pilot nearest to an own base. Returns the flight.
function C.aiLaunch(side)
	local a = aiCfg()
	local t = now()
	local best, home, bestD
	for _, rec in pairs(C.pilots) do
		if rec.side == side and eligible(rec, a, t) then
			local cp, d = nearestBase(side, rec)
			if cp and d <= a.rangeKm * 1000 and (not bestD or d < bestD) then
				best, home, bestD = rec, cp, d
			end
		end
	end
	local dcsType = best and C.aiType(side)
	if not dcsType then
		return nil
	end
	C.aiSerial = (C.aiSerial or 0) + 1
	local name = string.format("RC|CSAR|%s|%d", side, C.aiSerial)
	local flight = { group = name, unit = name .. "|1", side = side, type = dcsType, home = home, target = best, carried = {},
		seats = math.max(1, seatsOf(dcsType)), startedAt = t }
	local start = { x = home.pos.x, y = home.pos.y }
	local alt, speed = a.cruiseAltM, a.cruiseKmh / 3.6
	local ok, group = D.try("csar helicopter " .. name, coalition.addGroup, S.countryId(side), Group.Category.HELICOPTER, {
		name = name, task = "Transport", x = start.x, y = start.y,
		units = { { name = flight.unit, type = dcsType, x = start.x, y = start.y, alt = alt, alt_type = "RADIO", speed = speed,
			heading = math.atan2(best.y - start.y, best.x - start.x), skill = "High",
			payload = { pylons = {}, fuel = fuelOf(dcsType), flare = 30, chaff = 0, gun = 100 } } },
		route = { points = routeFor(flight, start) },
	})
	if not (ok and group) then
		C.aiReadyAt[side] = t + a.cooldownMinutes * 60 -- (a type DCS cannot spawn: not every tick)
		return nil
	end
	setOptions(name)
	best.aiFlight = name
	C.aiFlights[name] = flight
	C.stats.aiLaunched = C.stats.aiLaunched + 1
	tellSide(side, string.format("CSAR: an AI rescue %s leaves %s for %s, %.0f km.", dcsType, home.name, describe(best),
		bestD / 1000))
	D.log(string.format("csar: %s AI rescue %s from %s for %s (%.0f km)", side, dcsType, home.name, describe(best), bestD / 1000))
	return flight
end

-- After a pick-up, or when its pilot is gone: the next waiting pilot nearby with a seat
-- left, else home.
local function nextLeg(flight, pos)
	local a = aiCfg()
	local t = now()
	flight.target, flight.onGround = nil, nil
	if #flight.carried < flight.seats then
		local bestD
		for _, rec in pairs(C.pilots) do
			if rec.side == flight.side and eligible(rec, a, t) then
				local d = RC.theater.distance(pos, rec)
				if d <= a.chainKm * 1000 and RC.theater.distance(flight.home.pos, rec) <= a.rangeKm * 1000
					and (not bestD or d < bestD) then
					flight.target, bestD = rec, d
				end
			end
		end
	end
	if flight.target then
		flight.target.aiFlight = flight.group
	end
	setRoute(flight, pos)
end

local function removeFlight(flight)
	C.aiFlights[flight.group] = nil
	if flight.target and flight.target.aiFlight == flight.group then
		flight.target.aiFlight = nil
	end
end

local function destroyFlight(flight)
	local ok, group = pcall(Group.getByName, flight.group)
	if ok and group then
		pcall(group.destroy, group)
	end
end

local function stepFlight(flight, t)
	local a = aiCfg()
	local unit = leadOf(flight)
	if not unit then
		removeFlight(flight)
		C.stats.aiLost = C.stats.aiLost + 1
		C.aiReadyAt[flight.side] = t + a.cooldownMinutes * 60
		tellSide(flight.side, string.format("CSAR: the AI rescue %s from %s is lost%s.", flight.type, flight.home.name,
			#flight.carried > 0 and (" with " .. #flight.carried .. " rescued pilots") or ""))
		for _, rec in ipairs(flight.carried) do
			C.settle(rec, "lostInHeli")
		end
		return
	end
	local pos = flatPos(unit)
	if not pos then
		return
	end
	local onGround = call(unit, "inAir") == false
	if t - flight.startedAt > a.flightMinutes * 60 then
		removeFlight(flight)
		destroyFlight(flight)
		C.stats.aiGaveUp = C.stats.aiGaveUp + 1
		for _, rec in ipairs(flight.carried) do
			C.putBack({ side = rec.side, type = rec.type, unit = rec.unit, player = rec.player, squadron = rec.squadron,
				x = pos.x, y = pos.y, downAt = rec.downAt, money = rec.money })
		end
		D.log("csar: " .. flight.group .. " gave up after " .. a.flightMinutes .. " min")
		return
	end
	if flight.home.owner ~= flight.side then
		local cp = nearestBase(flight.side, pos)
		if cp then
			flight.home = cp
			setRoute(flight, pos)
		end
	end
	if flight.target and C.pilots[flight.target.group] ~= flight.target then
		nextLeg(flight, pos) -- picked up by a player, captured or killed meanwhile
		return
	end
	if flight.target then
		local close = RC.theater.distance(pos, flight.target)
		if (onGround and close <= a.pickupMeters) or (close <= (a.hoverMeters or 60) and hovering(unit, a)) then
			flight.onGround = flight.onGround or t
			if t - flight.onGround >= a.pickupSeconds then
				local rec = flight.target
				removePilot(rec)
				rec.aiFlight = flight.group
				flight.carried[#flight.carried + 1] = rec
				S.touch()
				tellSide(flight.side, string.format("CSAR: the AI rescue %s has %s on board.", flight.type, describe(rec)))
				nextLeg(flight, pos)
			end
		else
			flight.onGround = nil
		end
	elseif onGround and RC.theater.distance(pos, flight.home.pos) <= a.landMeters then
		removeFlight(flight)
		destroyFlight(flight)
		for _, rec in ipairs(flight.carried) do
			C.stats.aiRescued = C.stats.aiRescued + 1
			C.settle(rec, "rescued", "an AI rescue helicopter")
		end
	end
end

function C.aiTick()
	local a = aiCfg()
	local t = now()
	for _, flight in pairs(C.aiFlights) do
		D.try("csar helicopter", stepFlight, flight, t)
	end
	for _, side in ipairs(SIDES) do
		if a.sides[side] and C.instances[side] and t >= (C.aiReadyAt[side] or 0) and flightsOf(side) < a.flights then
			D.try("csar launch", C.aiLaunch, side) -- at most one launch per side and tick
		end
	end
end

---------------------------------------------------------------------------
-- Set-up
---------------------------------------------------------------------------

local function templateExists(name)
	return _DATABASE and _DATABASE.Templates and _DATABASE.Templates.Groups and _DATABASE.Templates.Groups[name] ~= nil
end

local function setup(side)
	local c = cfg()
	local template = c.templates[side]
	if not templateExists(template) then
		D.warn("csar: no template group '" .. tostring(template) .. "' in the mission (converted before CSAR?"
			.. " reconvert); no CSAR for " .. side)
		return nil
	end
	local inst = CSAR:New(D.sideId(side), template, "RC CSAR " .. side)
	if SET_GROUP and SET_GROUP.New and inst.SetOwnSetPilotGroups then
		-- Every helicopter group of the side, dynamic slots joining at birth (as rc_ctld).
		inst:SetOwnSetPilotGroups(SET_GROUP:New():FilterCoalitions(side):FilterCategories({ "helicopter" }):FilterStart())
	end
	inst.useprefix = false
	inst.enableForAI = c.aiPilots
	inst.immortalcrew = c.immortal
	inst.invisiblecrew = false
	inst.autosmoke = c.autoSmoke
	inst.autosmokedistance = c.autoSmokeMeters
	inst.allowFARPRescue = true
	inst.FARPRescueDistance = c.dropRadius
	inst.rescuehoverdistance = c.hoverDistance
	inst.rescuehoverheight = c.hoverHeight
	inst.loadDistance = c.loadDistance
	inst.limitmaxdownedpilots = true
	inst.maxdownedpilots = c.maxPilots
	inst.useFIFOLimitReplacement = true
	inst.PilotWeight = c.pilotWeight
	inst.pilotmustopendoors = c.doorsOpen
	inst.messageTime = c.messageSeconds
	inst.enableLoadSave = false -- saved with the campaign (C.snapshot)
	inst.mashprefix = { "RC CSAR MASH" } -- none placed: our bases are added below
	inst.countryblue = S.countryId("blue") or inst.countryblue
	inst.countryred = S.countryId("red") or inst.countryred
	inst.AircraftType = inst.AircraftType or {}
	for typeName, seats in pairs(c.capacity or {}) do
		inst.AircraftType[typeName] = seats
	end
	-- Drop-off: MOOSE's own test (an own airbase, FARP or ship) and our airfields, FOBs
	-- and FARPs, which DCS may not count as the side's airbase (a FOB is no airbase).
	local closestMash = inst._GetClosestMASH
	function inst:_GetClosestMASH(heli)
		local d, name, coord = closestMash(self, heli)
		local hc = call(heli, "GetCoordinate")
		if hc then
			local cp, cd = nearestBase(side, { x = hc.x, y = hc.z })
			if cp and (d == -1 or cd < d) then
				return cd, cp.name, COORDINATE:New(cp.pos.x, 0, cp.pos.y)
			end
		end
		return d, name, coord
	end
	-- AI pilots survive at csar.aiChance (Foothold: 50 %); players always.
	local handler = inst._EventHandler
	function inst:_EventHandler(event)
		if event and EVENTS and event.id == EVENTS.Ejection and not event.IniPlayerName and math.random() > (cfg().aiChance or 1) then
			C.stats.aiNotSurvived = (C.stats.aiNotSurvived or 0) + 1
			return self
		end
		return handler(self, event)
	end
	function inst:OnAfterPilotDown(_, _, _, group, frequency)
		D.try("csar pilot down", C.pilotDown, side, group, frequency)
		marksNow()
	end
	function inst:OnAfterBoarded(_, _, _, heliName, groupName)
		D.try("csar boarded", C.boarded, side, heliName, groupName)
		marksNow()
	end
	function inst:OnAfterRescued(_, _, _, heliUnit, heliName)
		D.try("csar rescued", C.rescued, side, heliUnit, heliName)
	end
	inst:__Start(2)
	return inst
end

function C.start()
	local c = cfg()
	if not c.enabled then
		D.log("csar: switched off in the config")
		return
	end
	if not (CSAR and CSAR.New and SET_GROUP and COORDINATE) then
		D.warn("csar: MOOSE CSAR is not loaded; no CSAR")
		return
	end
	for _, side in ipairs(SIDES) do
		local ok, inst = D.try("CSAR " .. side, setup, side)
		if ok and inst then
			C.instances[side] = inst
		end
	end
	if not next(C.instances) then
		return
	end
	D.try("csar restore", C.restore, S.savedCsar)
	S.savedCsar = nil
	D.every("csar", c.checkSeconds, C.check)
	if c.marks and c.marks.enabled then
		marksNow() -- pilots put back after the restart
		D.every("csar marks", c.marks.refreshSeconds or c.checkSeconds, C.syncMarks)
	end
	if C.aiSides() then
		D.every("csar ai", c.aiRescue.tickSeconds, C.aiTick)
	end
	for _, side in ipairs(SIDES) do
		local root = RC.players and RC.players.roots and RC.players.roots[side]
		if root and C.instances[side] then
			RC.players.addCommand(side, "Downed pilots", root, C.describe, nil, 30)
		end
	end
	D.log(string.format("csar: on for %s; budget %.3f per real-world $M (median of %d aircraft types), timeout %d min",
		(C.instances.blue and C.instances.red) and "both sides" or (C.instances.blue and "blue" or "red"),
		C.budgetRate(), C.rateTypes or 0, c.timeoutMinutes))
end
