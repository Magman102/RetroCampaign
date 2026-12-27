-- rc_dcs: thin wrappers around the raw DCS API. Every call is protected and logged
-- with an [RC] line, so one failing call cannot stop the campaign (plan rule 16.4).

RC.dcs = {}
local D = RC.dcs

D.errorCount = 0

function D.log(text)
	env.info("[RC] " .. tostring(text))
end

function D.warn(text)
	env.warning("[RC] " .. tostring(text))
end

function D.err(text)
	D.errorCount = D.errorCount + 1
	env.error("[RC] " .. tostring(text))
end

-- A per-event detail line (fix-plan B6): logged like D.log when RC.config.DEBUG is on,
-- else only counted (D.detailCount, in the stats block).
D.detailCount = 0
function D.detail(text)
	if RC.config.DEBUG then
		env.info("[RC] " .. tostring(text))
	else
		D.detailCount = D.detailCount + 1
	end
end

function D.debug(text)
	if RC.config.DEBUG then
		env.info("[RC][debug] " .. tostring(text))
	end
end

-- An error value as text. DCS can raise a table from an API call (dcs.log 2026-12-23:
-- "addStaticObject RC|P|12: table: 000001C415B4AE08", 36 times, nothing else said):
-- its fields are written out, two levels deep, so the log shows the real reason.
function D.errText(e, depth)
	if type(e) ~= "table" then
		return tostring(e)
	end
	local mt = getmetatable(e)
	if type(mt) == "table" and mt.__tostring then
		local ok, text = pcall(tostring, e)
		if ok then
			return text
		end
	end
	depth = depth or 2
	local parts, n = {}, 0
	for k, v in pairs(e) do
		n = n + 1
		if n > 12 then
			parts[#parts + 1] = "..."
			break
		end
		local text
		if type(v) == "table" then
			text = depth > 1 and D.errText(v, depth - 1) or "{...}"
		else
			text = tostring(v)
		end
		if #text > 300 then
			text = text:sub(1, 300) .. "..."
		end
		parts[#parts + 1] = tostring(k) .. " = " .. text
	end
	return "{ " .. table.concat(parts, ", ") .. " }"
end

-- Calls fn(...) protected. Returns ok, result. Logs the error with `what`.
function D.try(what, fn, ...)
	local ok, result = pcall(fn, ...)
	if not ok then
		D.err(what .. ": " .. D.errText(result))
		return false, nil, result
	end
	return true, result
end

-- The costliest timers so far: "name avg/max ms", worst first (docs/optimization.md).
function D.timingSummary(count)
	local list = {}
	for name, stat in pairs(D.timing) do
		if stat.n > 0 then
			list[#list + 1] = { name = name, avg = stat.total / stat.n * 1000, max = stat.max * 1000, total = stat.total }
		end
	end
	table.sort(list, function(a, b) return a.total > b.total end)
	local parts = {}
	for i = 1, math.min(count or 5, #list) do
		parts[i] = string.format("%s %.1f/%.0f ms", list[i].name, list[i].avg, list[i].max)
	end
	return (#parts > 0) and table.concat(parts, ", ") or "no timing (os.clock is not available)"
end

-- The timers of the window since the last call, worst first, then a new window.
-- Lists every job over 0.5 ms average or 50 ms max in the window (at least the top 3):
-- "name avg/max ms xruns (ms per minute)". Start-up jobs drop out once they stop
-- running, so the jobs that run all session show (the since-start summary above kept
-- world spawn, dress spawn and world wake in its top places all session).
D.windowStart = 0
local function sumKb(list)
	local s = 0
	for _, e in ipairs(list) do
		s = s + (e.kb or 0)
	end
	return s
end

function D.timingWindow()
	local now = D.now()
	local span = math.max(1, now - D.windowStart)
	D.windowStart = now
	local list, memory = {}, {}
	for name, stat in pairs(D.timing) do
		if stat.wn > 0 then
			list[#list + 1] = { name = name, n = stat.wn, total = stat.wtotal, avg = stat.wtotal / stat.wn * 1000, max = stat.wmax * 1000 }
		end
		if (stat.wcn or 0) > 0 and (stat.wkb or 0) > 0 then
			memory[#memory + 1] = { name = name, n = stat.wcn, kb = stat.wkb, max = stat.wkbmax or 0 }
		end
		stat.wn, stat.wtotal, stat.wmax = 0, 0, 0
		stat.wcn, stat.wkb, stat.wkbmax = 0, 0, 0
	end
	if #list == 0 then
		if #memory > 0 then
			-- No os.clock (DCS's own MissionScripting.lua): the Lua memory each job left
			-- behind instead, the busiest first (garbage the collector has to clear is
			-- CPU time too).
			table.sort(memory, function(a, b) return a.kb > b.kb end)
			local parts = {}
			for i = 1, math.min(10, #memory) do
				local e = memory[i]
				parts[i] = string.format("%s %.0f KB x%d (max %.0f)", e.name, e.kb, e.n, e.max)
			end
			return string.format("last %.0f min, no os.clock so Lua memory per job instead (%.0f KB/min in all): ", span / 60,
				sumKb(memory) * 60 / span) .. table.concat(parts, ", ")
		end
		return (os and os.clock) and string.format("last %.0f min: no timer ran", span / 60)
			or "no timing (os.clock is not available)"
	end
	table.sort(list, function(a, b) return a.total > b.total end)
	local parts = {}
	for i, e in ipairs(list) do
		if #parts < 16 and (i <= 3 or e.avg >= 0.5 or e.max >= 50) then
			parts[#parts + 1] = string.format("%s %.1f/%.0f ms x%d (%.1f ms/min)", e.name, e.avg, e.max, e.n, e.total * 60000 / span)
		end
	end
	return string.format("last %.0f min: ", span / 60) .. table.concat(parts, ", ")
end

---------------------------------------------------------------------------
-- Memory: the Lua heap's low and high between two memory lines (sampled after every
-- D.every job run, so no timer of its own), and
-- the size of MOOSE's own registries, to tell which one grows over a session. Read
-- with pairs only; nothing in MOOSE is changed. Fields as in Moose_.lua: DATABASE
-- (GROUPS, UNITS, STATICS, FLIGHTGROUPS), SCHEDULEDISPATCHER (Schedule[scheduler][id],
-- KeepAlive), EVENT (Events[id][priority][class]), LEGION missionqueue and WAREHOUSE
-- queue/pending.
---------------------------------------------------------------------------

D.heap = { low = nil, high = nil }

function D.sampleHeap()
	local kb = collectgarbage("count")
	local h = D.heap
	if not h.low or kb < h.low then
		h.low = kb
	end
	if not h.high or kb > h.high then
		h.high = kb
	end
end

local function countKeys(t, depth)
	if type(t) ~= "table" then
		return 0
	end
	local n = 0
	for _, v in pairs(t) do
		n = n + ((depth or 1) > 1 and countKeys(v, depth - 1) or 1)
	end
	return n
end

local function mooseCounts()
	local parts = {}
	local db = rawget(_G, "_DATABASE")
	if type(db) == "table" then
		parts[#parts + 1] = string.format("groups=%d units=%d statics=%d flightgroups=%d",
			countKeys(db.GROUPS), countKeys(db.UNITS), countKeys(db.STATICS), countKeys(db.FLIGHTGROUPS))
	end
	local sd = rawget(_G, "_SCHEDULEDISPATCHER")
	if type(sd) == "table" then
		parts[#parts + 1] = string.format("schedulers=%d scheduled=%d keepAlive=%d",
			countKeys(sd.Schedule), countKeys(sd.Schedule, 2), countKeys(sd.KeepAlive))
	end
	local ev = rawget(_G, "_EVENTDISPATCHER")
	if type(ev) == "table" then
		parts[#parts + 1] = "eventHandlers=" .. countKeys(ev.Events, 3)
		-- By the class of the object that holds them (EVENT:Init keys the handlers by
		-- that object, in weak tables): which kind of MOOSE object stays subscribed.
		local byClass, objects = {}, {}
		for _, priorities in pairs(type(ev.Events) == "table" and ev.Events or {}) do
			for _, owners in pairs(type(priorities) == "table" and priorities or {}) do
				for owner in pairs(type(owners) == "table" and owners or {}) do
					local name = type(owner) == "table" and rawget(owner, "ClassName") or nil
					if not name and type(owner) == "table" then
						local okName, n = pcall(function() return owner.ClassName end)
						name = okName and n or nil
					end
					name = tostring(name or "?")
					byClass[name] = (byClass[name] or 0) + 1
					objects[owner] = name
				end
			end
		end
		local distinct = {}
		for _, name in pairs(objects) do
			distinct[name] = (distinct[name] or 0) + 1
		end
		local list = {}
		for name, n in pairs(byClass) do
			list[#list + 1] = { name = name, n = n }
		end
		table.sort(list, function(a, b)
			if a.n ~= b.n then
				return a.n > b.n
			end
			return a.name < b.name
		end)
		local top = {}
		for i = 1, math.min(6, #list) do
			top[#top + 1] = string.format("%s %d/%d", list[i].name, list[i].n, distinct[list[i].name] or 0)
		end
		if #top > 0 then
			parts[#parts + 1] = "handlersBy(handlers/objects)=" .. table.concat(top, ",")
		end
	end
	if RC.air and RC.air.wings then
		local missions, requests = 0, 0
		for _, wing in pairs(RC.air.wings) do
			missions = missions + countKeys(wing.missionqueue)
			requests = requests + countKeys(wing.queue) + countKeys(wing.pending)
		end
		parts[#parts + 1] = string.format("airwingMissions=%d warehouseRequests=%d", missions, requests)
	end
	return table.concat(parts, " ")
end

-- One line, then a new window: "memory: luaKB now/low/high; MOOSE: ...".
function D.memoryLine()
	D.sampleHeap()
	local h = D.heap
	local ok, moose = pcall(mooseCounts)
	local line = string.format("memory: luaKB now %d, low %d, high %d since the last line; MOOSE %s",
		math.floor(collectgarbage("count")), math.floor(h.low), math.floor(h.high),
		ok and moose ~= "" and moose or ("not counted" .. (ok and "" or (": " .. tostring(moose)))))
	h.low, h.high = nil, nil
	return line
end

function D.now()
	return timer.getTime()
end

-- Data-file point {x = north, y = east} -> DCS vec3 on the ground plane.
function D.vec3(p)
	return { x = p.x, y = 0, z = p.y }
end

local SIDE_ID = { neutral = 0, red = 1, blue = 2 }
local SIDE_NAME = { [0] = "neutral", [1] = "red", [2] = "blue" }

function D.sideId(side)
	return SIDE_ID[side] or 0
end

function D.sideName(id)
	return SIDE_NAME[id] or "neutral"
end

-- Permanent repeating timer. fn() runs every `seconds` until it returns false.
D.timing = {} -- timer name -> { n = runs, total = seconds, max = seconds }

-- Timer phases (owner's dcs.log, 2026-12-02: about ten jobs on a 60 s period, the
-- ground pass every 120 s and the parked check (first run at 120 s) all started
-- together, so they ran in the same frame every minute, and DCS logged ModelTimeQuantizer
-- ANTIFREEZE right after most of those minutes). With timers.spreadPhases each repeating
-- job gets its own offset on its first run, within its period and at most
-- timers.maxOffsetSeconds: a golden-ratio sequence, so jobs registered one after
-- another land far apart and jobs that share a period run in different frames. Only
-- the first run moves; the period stays. Jobs under timers.minPeriodSeconds, and jobs
-- asked to run sooner than their period (firstDelay < seconds: start-up work), keep
-- their time.
D.phaseIndex = 0
function D.phaseOffset(seconds, firstDelay)
	local tcfg = (RC.config and RC.config.timers) or {}
	if tcfg.spreadPhases == false or seconds < (tcfg.minPeriodSeconds or 5)
		or (firstDelay and firstDelay < seconds) then
		return 0
	end
	D.phaseIndex = D.phaseIndex + 1
	local fraction = (D.phaseIndex * 0.6180339887) % 1
	return fraction * math.min(seconds, tcfg.maxOffsetSeconds or 30)
end

function D.every(what, seconds, fn, firstDelay)
	-- n/total/max since the mission started; wn/wtotal/wmax since the last timer line
	-- (D.timingWindow). A re-started job keeps its numbers.
	-- kb/wkb/kbmax: Lua memory each run left behind (garbage and growth; a run in which
	-- the collector ran counts nothing). Read even where os.clock is missing, so the
	-- timer line names the busiest jobs on a server with DCS's own MissionScripting.lua.
	local stat = D.timing[what] or { n = 0, total = 0, max = 0, wn = 0, wtotal = 0, wmax = 0 }
	stat.kb, stat.wkb, stat.kbmax, stat.wkbmax = stat.kb or 0, stat.wkb or 0, stat.kbmax or 0, stat.wkbmax or 0
	D.timing[what] = stat
	timer.scheduleFunction(function(_, time)
		-- (D.realClock: DCS's real clock, from rc_frontfocus, where os is taken out)
		local clock = os and os.clock or D.realClock
		local started = clock and clock() or nil
		local kb0 = collectgarbage("count")
		local ok, result = pcall(fn)
		local grown = collectgarbage("count") - kb0
		stat.cn, stat.wcn = (stat.cn or 0) + 1, (stat.wcn or 0) + 1
		if grown > 0 then
			stat.kb, stat.wkb = stat.kb + grown, stat.wkb + grown
			if grown > stat.kbmax then
				stat.kbmax = grown
			end
			if grown > stat.wkbmax then
				stat.wkbmax = grown
			end
		end
		if started then
			local took = (clock() or started) - started
			stat.n, stat.total = stat.n + 1, stat.total + took
			stat.wn, stat.wtotal = stat.wn + 1, stat.wtotal + took
			if took > stat.max then
				stat.max = took
			end
			if took > stat.wmax then
				stat.wmax = took
			end
		end
		D.sampleHeap() -- (the memory line's low and high: one collectgarbage("count") per job run)
		if not ok then
			D.err(what .. ": " .. tostring(result))
		elseif result == false then
			return nil
		end
		return time + seconds
	end, nil, timer.getTime() + (firstDelay or seconds) + D.phaseOffset(seconds, firstDelay))
end

---------------------------------------------------------------------------
-- Spawning
---------------------------------------------------------------------------

function D.groupExists(name)
	local ok, group = pcall(Group.getByName, name)
	return ok and group ~= nil and group:isExist()
end

function D.staticExists(name)
	local ok, static = pcall(StaticObject.getByName, name)
	return ok and static ~= nil and static:isExist()
end

-- A spawn call raises the errors of the event handlers its birth event runs into: DCS's
-- world.onEvent (Scripts/World/EventHandlers.lua) calls every handler unprotected, so
-- a failing handler (another script's, or a server hook's) makes coalition.addGroup /
-- addStaticObject raise although the object is in the world. Such a spawn is kept, with
-- one warning per kind; one that really did not come is logged with what was asked.
D.spawnRaised = { groups = 0, statics = 0, warned = {} }

local function raisedButThere(kind, name, err)
	local raised = D.spawnRaised
	raised[kind] = raised[kind] + 1
	if not raised.warned[kind] then
		raised.warned[kind] = true
		D.warn(string.format("%s %s raised (%s) but is in the world; kept (an event handler failed on its birth: later ones are counted in the stats line)",
			kind == "groups" and "addGroup" or "addStaticObject", tostring(name), D.errText(err)))
	end
end

local function describeSpawn(countryId, data)
	local u = data.units and data.units[1] or data
	return string.format("country %s, type %s, category %s, x %s, y %s, heading %s",
		tostring(countryId), tostring(u.type), tostring(data.category), tostring(u.x), tostring(u.y), tostring(u.heading))
end

-- category: Group.Category.GROUND or Group.Category.SHIP. Returns true on success.
function D.addGroup(countryId, category, groupData)
	local ok, group = pcall(coalition.addGroup, countryId, category, groupData)
	if ok then
		return group ~= nil
	end
	if groupData.name and D.groupExists(groupData.name) then
		raisedButThere("groups", groupData.name, group)
		return true
	end
	D.err("addGroup " .. tostring(groupData.name) .. ": " .. D.errText(group) .. " (" .. describeSpawn(countryId, groupData) .. ")")
	return false
end

function D.addStatic(countryId, staticData)
	local ok, static = pcall(coalition.addStaticObject, countryId, staticData)
	if ok then
		return static ~= nil
	end
	if staticData.name and D.staticExists(staticData.name) then
		raisedButThere("statics", staticData.name, static)
		return true
	end
	D.err("addStaticObject " .. tostring(staticData.name) .. ": " .. D.errText(static) .. " (" .. describeSpawn(countryId, staticData) .. ")")
	return false
end

-- AI option on a group's controller (raw option ids, e.g. 28 = restrict targets).
function D.setGroupOption(groupName, optionId, value)
	local ok, group = pcall(Group.getByName, groupName)
	if not ok or not group then
		return false
	end
	local controller = group:getController()
	if not controller then
		return false
	end
	return (D.try("setOption " .. groupName, controller.setOption, controller, optionId, value))
end

function D.messageAll(text, seconds)
	D.try("outText", trigger.action.outText, text, seconds or 15)
end

---------------------------------------------------------------------------
-- Airbases
---------------------------------------------------------------------------

function D.airbaseByName(name)
	local ok, airbase = pcall(Airbase.getByName, name)
	if ok then
		return airbase
	end
	return nil
end

-- autoCapture/setCoalition exist since DCS 2.8.8; guarded because they cannot be
-- verified outside DCS.
function D.setAirbaseAutoCapture(airbase, on)
	if airbase and airbase.autoCapture then
		return (D.try("autoCapture", airbase.autoCapture, airbase, on))
	end
	return false
end

function D.setAirbaseSide(airbase, side)
	if airbase and airbase.setCoalition then
		return (D.try("setCoalition", airbase.setCoalition, airbase, D.sideId(side)))
	end
	return false
end

---------------------------------------------------------------------------
-- F10 markups. Ids come from one counter; callers keep the ids they own.
---------------------------------------------------------------------------

D.markCount = 0
local nextMarkId = nil

function D.newMarkId()
	nextMarkId = (nextMarkId or RC.config.draw.markIdBase) + 1
	return nextMarkId
end

-- Was this mark id handed out by D.newMarkId (a mark or drawing the script made)?
-- DCS sends MARK_ADDED for those too; rc_marks must not read them as commands.
function D.isOwnMark(id)
	return type(id) == "number" and nextMarkId ~= nil and id > RC.config.draw.markIdBase and id <= nextMarkId
end

local function markAdded(ok, id)
	if ok then
		D.markCount = D.markCount + 1
		return id
	end
	return nil
end

-- Markups are read-only and drawn for everyone (coalition -1) unless a caller passes
-- a coalition (0 neutral, 1 red, 2 blue): in multiplayer a client sees -1 and its own.
function D.drawCircle(center, radius, color, fill, lineType, coalitionId)
	local id = D.newMarkId()
	local ok = D.try("circleToAll", trigger.action.circleToAll, coalitionId or -1, id, D.vec3(center), radius, color, fill, lineType or 1, true, "")
	return markAdded(ok, id)
end

function D.drawLine(from, to, color, lineType, coalitionId)
	local id = D.newMarkId()
	local ok = D.try("lineToAll", trigger.action.lineToAll, coalitionId or -1, id, D.vec3(from), D.vec3(to), color, lineType or 1, true, "")
	return markAdded(ok, id)
end

-- Closed shape (freeform markup, shape id 7) through 3 or more points.
function D.drawPolygon(points, color, fill, lineType, coalitionId)
	local id = D.newMarkId()
	local args = { 7, coalitionId or -1, id }
	for _, p in ipairs(points) do
		args[#args + 1] = D.vec3(p)
	end
	args[#args + 1] = color
	args[#args + 1] = fill
	args[#args + 1] = lineType or 1
	args[#args + 1] = true
	args[#args + 1] = ""
	local ok = D.try("markupToAll", trigger.action.markupToAll, unpack(args))
	return markAdded(ok, id)
end

function D.drawText(point, text, color, fill, fontSize, coalitionId)
	local id = D.newMarkId()
	local ok = D.try("textToAll", trigger.action.textToAll, coalitionId or -1, id, D.vec3(point), color, fill, fontSize, true, text)
	return markAdded(ok, id)
end

-- Changes the text of a text markup in place. Returns false if DCS refused (the
-- caller then removes and redraws). Not verified in multiplayer.
function D.setMarkText(id, text)
	if not (id and RC.config.draw.setters ~= false and trigger.action.setMarkupText) then
		return false
	end
	return D.try("setMarkupText", trigger.action.setMarkupText, id, text) and true or false
end

-- Arrow (Hoggit: it points at startPoint, so `head` is passed first).
function D.drawArrow(head, tail, color, fill, lineType, coalitionId)
	local id = D.newMarkId()
	local ok = D.try("arrowToAll", trigger.action.arrowToAll, coalitionId or -1, id, D.vec3(head), D.vec3(tail), color, fill, lineType or 1, true, "")
	return markAdded(ok, id)
end

-- In-place changes (map_drawing_overhaul.md U1). Each returns false when it is off
-- (draw.setters = false, the remove-and-redraw fallback) or DCS refused, and the
-- caller then redraws. None is verified to reach multiplayer clients.
local function setter(name, id, value)
	local fn = trigger.action[name]
	if not (id and RC.config.draw.setters ~= false and fn) then
		return false
	end
	return D.try(name, fn, id, value) and true or false
end

function D.setMarkColor(id, color)
	return setter("setMarkupColor", id, color)
end

function D.setMarkFill(id, color)
	return setter("setMarkupColorFill", id, color)
end

function D.setMarkStart(id, point)
	return setter("setMarkupPositionStart", id, point and D.vec3(point))
end

-- An explosion at map point {x, y} (trigger.action.explosion(vec3, power), Hoggit):
-- what is there is destroyed and leaves a wreck. Returns true if the call went through.
function D.explode(point, power)
	local ok = pcall(trigger.action.explosion, D.vec3(point), power)
	return ok
end

function D.removeMark(id)
	if id then
		if D.try("removeMark", trigger.action.removeMark, id) then
			D.markCount = D.markCount - 1
		end
	end
end

-- An F10 map pin (with text) for one coalition (1 red, 2 blue), read-only. Marks
-- like this are what players place themselves; rc_jtac uses them for seen targets.
function D.markPoint(point, text, coalitionId)
	local id = D.newMarkId()
	local ok = D.try("markToCoalition", trigger.action.markToCoalition, id, text, D.vec3(point), coalitionId, true)
	return markAdded(ok, id)
end
