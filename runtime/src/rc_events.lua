-- rc_events: the one DCS event handler (plan.md sections 6.2 and 8.6).
-- Records into state: deaths of campaign units and statics (dead / unit lost), kill
-- credit per side, destroyed map objects (for bridges, Phase 5b), and saves on
-- mission end. Aircraft losses join in Phase 4 when squadrons fly. Player stats (rc_stats) see every event first.
-- Cost: per event one table lookup; no timers, no per-event tables except one small
-- record per destroyed map object (capped in rc_state).

RC.events = {}
local E = RC.events
local D = RC.dcs
local S = RC.state

E.deaths = 0
E.scenery = 0
E.aircraft = 0

local handler = {}

local function call(object, method)
	if object and object[method] then
		local ok, value = pcall(object[method], object)
		if ok then
			return value
		end
	end
	return nil
end

local function isScenery(object)
	if not (Object and Object.Category and Object.Category.SCENERY) then
		return false
	end
	local category = nil
	if Object.getCategory then
		local ok, value = pcall(Object.getCategory, object)
		if ok then
			category = value
		end
	end
	return category == Object.Category.SCENERY
end

-- A target map building is dead: the log says so, its box and label change now.
local function sceneryTargetDead(unit, objective, how)
	E.sceneryTargets = (E.sceneryTargets or 0) + 1
	local alive, total = S.unitCounts(objective)
	D.log(string.format("events: target map building %s of %s destroyed (%s); %d of %d left",
		tostring(unit.src.name or unit.id), tostring(objective.name), tostring(how), alive, total))
	if RC.draw and (objective.kind == "building" or objective.kind == "iadsBuilding") then
		RC.draw.siteChanged(objective)
	end
end

local function onDead(object)
	local name = call(object, "getName")
	if name and string.sub(tostring(name), 1, 5) == "RC|M|" and RC.mobileSam then
		RC.mobileSam.markDead(tostring(name)) -- mobile SAM site: stays dead over restarts
	end
	if name and string.sub(tostring(name), 1, 5) == "RC|G|" and RC.guards then
		RC.guards.markDead(tostring(name)) -- site air defence: stays dead over restarts
	end
	if name and string.sub(tostring(name), 1, 5) == "RC|P|" and RC.parked then
		if RC.parked.markDead(tostring(name)) then -- parked aircraft: the squadron loses it (rc_parked)
			E.aircraft = E.aircraft + 1
		end
		return
	end
	if name and (string.sub(tostring(name), 1, 5) == "RC|D|" or (RC.dress.padSite and RC.dress.padSite[tostring(name)])) then
		RC.dress.markDead(tostring(name)) -- site dressing: no campaign value
		local siteId = RC.dress.siteOf(name)
		if siteId then
			RC.dress.condemn(siteId) -- the whole site goes in 10 minutes
		end
		return
	end
	-- Where a unit died its wreck is cleared later (rc_world, cleanup).
	local function junkHere()
		local p = call(object, "getPoint")
		if p and RC.world.noteJunk then
			RC.world.noteJunk({ x = p.x, y = p.z })
		end
	end
	local entry = name and S.markDead(tostring(name))
	if entry then
		if entry.unit and (entry.unit.kind == "vehicle" or entry.unit.kind == "ship") then
			junkHere()
		end
		RC.defense.noteLoss(entry)
		E.deaths = E.deaths + 1
		if RC.draw and (entry.objective.kind == "building" or entry.objective.kind == "iadsBuilding") then
			RC.draw.siteChanged(entry.objective) -- its box goes and its label counts down now
		end
		D.debug("lost " .. tostring(name))
		return
	end
	-- (the side, before unitLost forgets the unit: the X is in the colour of the side that lost it)
	local groundGroup = name and RC.ground.unitGroup and RC.ground.unitGroup[tostring(name)]
	local groundSide = groundGroup and RC.ground.groups[groundGroup] and RC.ground.groups[groundGroup].side
	local groundKind = groundSide and RC.ground.groups[groundGroup].kind
	if name and RC.ground.unitLost(tostring(name)) then
		if groundKind == "front" or groundKind == "reinforce" or groundKind == "second" then
			RC.balance.noteLineLoss(groundSide)
		end
		E.deaths = E.deaths + 1
		junkHere()
		if RC.draw and RC.draw.noteFighting then
			RC.draw.noteFighting(call(object, "getPoint"), groundSide) -- X1: recent fighting on the map
		end
		return
	end
	if name and RC.air.unitLost(tostring(name)) then
		E.aircraft = E.aircraft + 1
		junkHere()
		return
	end
	if object and isScenery(object) then
		local point = call(object, "getPoint")
		if point then
			E.scenery = E.scenery + 1
			local typeName = tostring(call(object, "getTypeName"))
			local unit, objective = S.addSceneryDeath(tostring(name), typeName, point, object)
			RC.logistics.onSceneryDead(typeName, point)
			if objective then
				sceneryTargetDead(unit, objective, typeName)
			end
		end
	end
end

-- A player destroyed `victim`: what kind of job that was, for the AI side's answer (rc_balance).
local DEED = { sam = "sam", ewr = "sam", vehicleGroup = "armor", motorpool = "armor" }
function E.playerDeed(player, victim)
	local id = call(player, "getCoalition")
	local entry = S.byName[victim]
	local job = entry and (DEED[entry.objective.kind] or "strike") or RC.ground.unitGroup[victim] and "front"
	if id and job then
		RC.balance.noteDeed(D.sideName(id), job)
	end
end

local function onEvent(event)
	local id = event.id
	local ev = world.event
	-- Player stats first: they value a dying campaign object before the state below
	-- marks it dead. Protected on its own so stats can never stop campaign accounting.
	if RC.stats and RC.stats.enabled then
		local ok, message = pcall(RC.stats.onEvent, event)
		if not ok then
			D.err("stats event: " .. tostring(message))
		end
	end
	if RC.direction and id ~= nil and (id == ev.S_EVENT_BIRTH or id == ev.S_EVENT_PLAYER_ENTER_UNIT) then
		D.try("direction join", RC.direction.onPlayer, event.initiator)
	end
	if id == ev.S_EVENT_DEAD or id == ev.S_EVENT_UNIT_LOST or id == ev.S_EVENT_CRASH then
		onDead(event.initiator)
	elseif id == ev.S_EVENT_HIT then
		local target = call(event.target, "getName")
		if target and RC.ground.onHit then
			-- Ground hit reactions (rc_ground): one table lookup unless it is one of our groups.
			local ok, message = pcall(RC.ground.onHit, event, tostring(target))
			if not ok then
				D.err("ground hit: " .. tostring(message))
			end
		end
		local siteId = target and RC.dress and RC.dress.siteOf and RC.dress.siteOf(target)
		if siteId then
			local side = call(event.initiator, "getCoalition")
			RC.dress.condemn(siteId, side and D.sideName(side) or nil)
		end
		local entry = target and S.byName[tostring(target)]
		if entry and (entry.objective.kind == "building" or entry.objective.kind == "iadsBuilding") and RC.draw and RC.draw.siteHit then
			RC.draw.siteHit(entry.objective) -- S2: the site's label says UNDER ATTACK
		end
	elseif id == ev.S_EVENT_SHOT and RC.draw and RC.draw.onShot then
		local ok, message = pcall(RC.draw.onShot, event) -- T1: SAM memory for the side fired at
		if not ok then
			D.err("draw shot: " .. tostring(message))
		end
	elseif id == ev.S_EVENT_KILL then
		local victim = call(event.target, "getName")
		local desc = call(event.initiator, "getDesc")
		local byAir = nil -- the killer was an aircraft (nil: no killer known)
		if type(desc) == "table" and desc.category ~= nil then
			byAir = desc.category == 0 or desc.category == 1
		end
		if victim then
			RC.air.noteKill(tostring(victim), call(event.initiator, "getTypeName"), byAir)
		end
		if victim and call(event.initiator, "getPlayerName") then
			D.try("player deed", E.playerDeed, event.initiator, tostring(victim))
		end
		if victim and RC.ground.unitGroup[tostring(victim)] then
			-- Kills at the front build momentum; kills from the air (CAS) most of all.
			RC.ground.kill(tostring(victim), byAir == true)
		end
		if RC.commander.huntKill then
			local ok, message = pcall(RC.commander.huntKill, event.initiator, event.target)
			if not ok then
				D.err("hunter: " .. tostring(message))
			end
		end
		if victim and S.byName[tostring(victim)] then
			local side = call(event.initiator, "getCoalition")
			if side then
				S.creditKill(D.sideName(side))
			end
		end
	elseif (id == ev.S_EVENT_LAND or id == ev.S_EVENT_TAKEOFF) and id ~= nil and RC.air.unitLanded then
		local name = call(event.initiator, "getName")
		if name then
			RC.air.unitLanded(tostring(name), id == ev.S_EVENT_LAND)
		end
	elseif id == ev.S_EVENT_BIRTH and id ~= nil and RC.commander.huntReset then
		RC.commander.huntReset(event.initiator) -- a player's new life (hunters)
	elseif (id == ev.S_EVENT_MARK_ADDED or id == ev.S_EVENT_MARK_CHANGE) and id ~= nil and RC.marks then
		RC.marks.onEvent(event) -- F10 map-mark commands (rc_marks)
	elseif id == ev.S_EVENT_BASE_CAPTURED then
		-- Auto-capture is off, so this should not happen; log it if DCS does it anyway.
		D.warn("DCS reported a base capture: " .. tostring(call(event.place, "getName")))
	elseif id == ev.S_EVENT_MISSION_END then
		if RC.persist.resetDone then
			-- After a win the campaign was reset on purpose and nothing more is saved
			-- (soak test 2026-12-01: this said "persistence is off or the write failed").
			D.log("mission end: the campaign was won and reset; the next start is turn zero")
		elseif RC.persist.save(true) then
			D.log("mission end: state saved")
		else
			D.warn("mission end: state NOT saved (persistence is off or the write failed)")
		end
	end
end

function handler:onEvent(event)
	local ok, message = pcall(onEvent, event)
	if not ok then
		D.err("event handler: " .. tostring(message))
	end
end

-- Every handler protected (config events.protectHandlers): DCS's own world.onEvent
-- (Scripts/World/EventHandlers.lua) loops over world.eventHandlers and calls each one
-- unprotected, so one failing handler, ours or anyone's, cuts the event off for the
-- handlers after it, and a spawn that raised the event raises that error. The loop is
-- the same, each call protected; the first error of each handler is logged once.
E.handlerErrors = { total = 0, handlers = 0, seen = {} }

local function eventName(id)
	for name, value in pairs((world and world.event) or {}) do
		if value == id then
			return name
		end
	end
	return tostring(id)
end

function E.handlerFailed(h, err, event)
	local he = E.handlerErrors
	he.total = he.total + 1
	if not he.seen[h] then
		he.seen[h] = true
		he.handlers = he.handlers + 1
		local text = D.errText(err)
		if #text > 400 then
			text = text:sub(1, 400) .. "..."
		end
		D.warn(string.format("events: an event handler failed on %s: %s (it keeps running protected; the other handlers still get every event; later errors are counted in the stats line)",
			eventName(event and event.id), text))
	end
end

function E.protectHandlers()
	local cfg = RC.config.events or {}
	if cfg.protectHandlers == false or E.protected then
		return E.protected or false
	end
	if not (world and type(world.onEvent) == "function" and type(world.eventHandlers) == "table") then
		return false
	end
	E.dcsOnEvent = world.onEvent
	world.onEvent = function(event)
		local handlers = world.eventHandlers
		if type(handlers) ~= "table" then
			return E.dcsOnEvent(event)
		end
		for _, h in pairs(handlers) do
			local fn = type(h) == "table" and h.onEvent
			if fn then
				local ok, err = pcall(fn, h, event)
				if not ok then
					E.handlerFailed(h, err, event)
				end
			end
		end
	end
	E.protected = true
	D.log("events: every event handler runs protected (a failing handler no longer cuts events off or fails spawns)")
	return true
end

function E.start()
	D.try("event handlers", E.protectHandlers)
	world.addEventHandler(handler)
	D.try("scenery ruins", E.raiseSceneryFlags)
end

-- The mission's MapObjectIsDead trigger of a target map building calls this with the
-- target's id (converter miz.py; Retribution's own trigger, tgogenerator.py).
function E.sceneryZoneDead(id)
	local unit, objective = S.sceneryZoneDead(id)
	if not objective then
		return
	end
	sceneryTargetDead(unit, objective, "mission trigger")
end

-- Global, for the mission trigger's DO SCRIPT. Never raises into DCS.
function RC.sceneryZoneDead(id)
	D.try("scenery trigger", E.sceneryZoneDead, id)
end

-- DCS restores every map object at a mission load: each target map building that is
-- dead in the campaign is knocked down again by the mission's flag-driven "scenery
-- destruction zone" trigger (converter miz.py).
function E.raiseSceneryFlags()
	if not S.sceneryTriggers() then
		return 0
	end
	local n = 0
	for _, entry in ipairs(S.sceneryTargets) do
		if not entry.unit.alive then
			trigger.action.setUserFlag(S.sceneryFlag(entry.unit), 1)
			n = n + 1
		end
	end
	if n > 0 then
		D.log("events: " .. n .. " destroyed target map buildings knocked down again")
	end
	return n
end
