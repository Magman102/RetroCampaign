-- soak_run.lua: one server run (one mission start, up to its restart) of the soak test.
-- Driven by runtime/tests/soak.py, one plain Lua 5.1 process per server run:
--
--   lua5.1 soak_run.lua <params.lua>
--
-- (or in lupa, a new LuaRuntime per run, with `arg` set the same way)
--
-- params.lua returns a table (see soak.py): the stub, data, prelude and runtime paths,
-- the file system the last run left (the save files), the seed, where the soak stands
-- (hours so far, the capture plan) and where to write this run's results.
--
-- What this adds to the stub (runtime/tests/dcs_stub.lua), which records and does not
-- fight: time runs on in 5-minute steps until the runtime's own restart ends the
-- mission, and on the way a scripted "war": players fly near fronts in the day and
-- leave at night, front units die at a steady rate, a strike now and then kills
-- objective units, and bases change hands on a plan so the campaign is won and reset
-- once inside the 72 hours. The server's frame rate is a model (fewer frames per
-- second the more ground units are live) so the adaptive unit budget has something to
-- follow. None of this proves DCS behaviour; it proves the bookkeeping holds up.

local realOpen, realWrite, realClock = io.open, io.write, os.clock
local PARAMS = dofile(arg[1])

local function readAll(path)
	local f = assert(realOpen(path, "rb"))
	local text = f:read("*a")
	f:close()
	return text
end

local function writeAll(path, text)
	local f = assert(realOpen(path, "wb"))
	f:write(text)
	f:close()
end

---------------------------------------------------------------------------
-- JSON out (plain tables of strings, numbers, booleans; arrays when 1..n)
---------------------------------------------------------------------------
local function json(v)
	local t = type(v)
	if t == "table" then
		local n = #v
		local isArray = n > 0 or next(v) == nil
		if isArray then
			for k in pairs(v) do
				if type(k) ~= "number" then isArray = false break end
			end
		end
		local out = {}
		if isArray then
			for i = 1, n do out[#out + 1] = json(v[i]) end
			return "[" .. table.concat(out, ",") .. "]"
		end
		local keys = {}
		for k in pairs(v) do keys[#keys + 1] = tostring(k) end
		table.sort(keys)
		for _, k in ipairs(keys) do
			local value = v[k]
			if value == nil then value = v[tonumber(k)] end
			out[#out + 1] = json(k) .. ":" .. json(value)
		end
		return "{" .. table.concat(out, ",") .. "}"
	elseif t == "string" then
		return '"' .. v:gsub('[%c"\\]', function(c)
			local map = { ['"'] = '\\"', ["\\"] = "\\\\", ["\n"] = "\\n", ["\t"] = "\\t", ["\r"] = "\\r" }
			return map[c] or string.format("\\u%04x", string.byte(c))
		end) .. '"'
	elseif t == "number" then
		if v ~= v or v == math.huge or v == -math.huge then return "null" end
		if v == math.floor(v) and math.abs(v) < 1e15 then return string.format("%d", v) end
		return string.format("%.6g", v)
	elseif t == "boolean" then
		return v and "true" or "false"
	end
	return "null"
end

---------------------------------------------------------------------------
-- The server: the same set-up as run_tests.py's Server, with the mission's defaults
-- (MOOSE, culling, scaling, front focus, dressing all as the config has them).
---------------------------------------------------------------------------
local loadStarted = realClock()
math.randomseed(PARAMS.seed)
STUB = nil
dofile(PARAMS.stub)
-- DCS with a desanitized MissionScripting.lua has os.clock; the runtime's planning
-- slices and timer statistics use it.
os.clock = realClock
for path, text in pairs(PARAMS.fsIn and dofile(PARAMS.fsIn) or {}) do STUB.fs[path] = text end

-- The server: its frame time follows what is on the map, and scheduled calls run when a
-- frame is done (dcs_stub STUB.server). soak.py --fps-base, or --server.
local SOAK = { fps = 60, live = 0, ms = 16.1 }
-- --profile (soak.py): the Lua memory every timer function allocates, by where it is
-- defined (D.every jobs also by name, in result.timing). The collector is stopped inside
-- each call, so a call's growth is what it allocated; it runs between the 5-minute steps.
local PROFILE = nil
if PARAMS.profile then
	PROFILE = {}
	local inner = timer.scheduleFunction
	timer.scheduleFunction = function(fn, a, time)
		local info = debug.getinfo(fn, "S")
		local key = (info.short_src or "?"):gsub("^.*[/\\]", "") .. ":" .. tostring(info.linedefined)
		local wrapped
		wrapped = function(arg, t)
			local kb0, c0 = collectgarbage("count"), realClock()
			collectgarbage("stop")
			local ok, nextTime = pcall(fn, arg, t)
			collectgarbage("restart")
			local p = PROFILE[key] or { n = 0, kb = 0, ms = 0, kbmax = 0 }
			PROFILE[key] = p
			local kb = collectgarbage("count") - kb0
			p.n, p.kb, p.ms = p.n + 1, p.kb + kb, p.ms + (realClock() - c0) * 1000
			if kb > p.kbmax then p.kbmax = kb end
			if not ok then error(nextTime, 0) end
			return nextTime
		end
		return inner(wrapped, a, time)
	end
end
-- --profile: each D.every job by name (longest single run, how many over 8 ms and 25 ms:
-- those are the frames a player feels), and the DCS calls it makes. The stub answers
-- them for free; in DCS terrain, visibility and search calls are the dear ones.
local JOBS, API, job = nil, nil, "(start-up and events)"
if PARAMS.profile then
	JOBS, API = {}, {}
	function SOAK_WRAP_EVERY(D)
		local every = D.every
		D.every = function(what, seconds, fn, firstDelay)
			local name = tostring(what):gsub("%d+", "#")
			return every(what, seconds, function(...)
				local before = job
				job = name
				local c0 = realClock()
				local ok, result = pcall(fn, ...)
				local ms = (realClock() - c0) * 1000
				job = before
				local j = JOBS[name] or { n = 0, ms = 0, max = 0, over8 = 0, over25 = 0, at = 0 }
				JOBS[name] = j
				j.n, j.ms = j.n + 1, j.ms + ms
				if ms > j.max then j.max, j.at = ms, STUB.time end
				if ms > 8 then j.over8 = j.over8 + 1 end
				if ms > 25 then j.over25 = j.over25 + 1 end
				if not ok then error(result, 0) end
				return result
			end, firstDelay)
		end
	end
	function SOAK_WRAP_API()
		local function wrap(name, t)
			for key, fn in pairs(t) do
				if type(fn) == "function" then
					local full = name .. "." .. key
					t[key] = function(...)
						local byJob = API[full] or { total = 0, jobs = {} }
						API[full] = byJob
						byJob.total = byJob.total + 1
						byJob.jobs[job] = (byJob.jobs[job] or 0) + 1
						return fn(...)
					end
				end
			end
		end
		wrap("land", land)
		wrap("world", world)
		wrap("coalition", coalition)
		wrap("trigger.action", trigger.action)
		wrap("Group", Group)
		wrap("Unit", Unit)
		wrap("StaticObject", StaticObject)
		wrap("Airbase", Airbase)
	end
end
function STUB.run(untilTime)
	while true do
		local best
		for i, t in ipairs(STUB.timers) do
			if t.time <= untilTime and (not best or t.time < STUB.timers[best].time) then best = i end
		end
		if not best then break end
		local t = table.remove(STUB.timers, best)
		STUB.frameTo(t.time)
		STUB.time = math.max(STUB.time, t.time)
		local nextTime = t.fn(t.arg, STUB.time)
		if nextTime then
			table.insert(STUB.timers, { fn = t.fn, arg = t.arg, time = nextTime })
		end
	end
	STUB.time = untilTime
end

dofile(PARAMS.data)
dofile(PARAMS.prelude) -- PREPLACE, COMMON, the MOOSE stub and PREPLACE_MOOSE (soak.py)
RetroCampaignConfig = RetroCampaignConfig or {}
for k, v in pairs(PARAMS.config or {}) do RetroCampaignConfig[k] = v end

-- Right after the save is read back (a hook soak.py builds into the runtime): the world
-- as restored, before the start-up changes it. Convoys, CTLD, CSAR and ships wait in
-- S.saved* until the world is up; they are compared as saved.
local afterLoad = nil
function SOAK_AFTER_LOAD(restored)
	if not restored then return end
	local S0, P0 = RC.state, RC.persist
	local snap = S0.snapshot(P0.elapsed())
	snap.convoys = S0.savedConvoys
	snap.ctld = S0.savedCtld
	snap.csar = S0.savedCsar
	snap.shipping = S0.savedShipping
	afterLoad = P0.serialize(snap)
end
if SOAK_WRAP_API then SOAK_WRAP_API() end
if PARAMS.noOs then os = nil end -- (a server that frees io and lfs only)
local runtimeOk, runtimeErr = pcall(dofile, PARAMS.runtime)
local loadSeconds = realClock() - loadStarted

local S, G, T, P, FF, W = RC and RC.state, RC and RC.ground, RC and RC.theater, RC and RC.persist,
	RC and RC.frontfocus, RC and RC.world
local NM = 1852
local result = {
	segment = PARAMS.segment, soakHoursAtStart = PARAMS.soakHours, loadSeconds = loadSeconds,
	samples = {}, events = {}, roundTrip = nil, lostAtRestart = nil,
}
local function event(kind, text)
	result.events[#result.events + 1] = { soakHours = PARAMS.soakHours + STUB.time / 3600, kind = kind, text = text }
end

if not runtimeOk then
	result.fatal = "runtime did not load: " .. tostring(runtimeErr)
	writeAll(PARAMS.resultOut, json(result))
	error("SOAK-FATAL " .. result.fatal, 0)
end
-- --profile: the feature-idea hooks the older modules call (rc_ideas I.fire / first /
-- sum), by hook point. They run inside timer calls, where the collector is stopped.
-- --profile: where the CPU goes, by function (a count hook samples the running function
-- every 1000 VM instructions).
local CPU = nil
if PROFILE then
	CPU = {}
	debug.sethook(function()
		local info = debug.getinfo(2, "S")
		if info then
			local key = (info.short_src or "?"):gsub("^.*[/\\]", "") .. ":" .. tostring(info.linedefined)
			CPU[key] = (CPU[key] or 0) + 1
		end
	end, "", 1000)
end
if PROFILE and RC.commander then
	-- Who asks the commanders for a new plan, and how often (each plan is sliced work).
	local real = RC.commander.requestPlan
	RC.commander.requestPlan = function(side)
		local info = debug.getinfo(2, "Sl")
		local key = "requestPlan from " .. (info.short_src or "?"):gsub("^.*[/\\]", "") .. ":" .. tostring(info.currentline)
		local p = PROFILE[key] or { n = 0, kb = 0, ms = 0, kbmax = 0 }
		PROFILE[key] = p
		p.n = p.n + 1
		return real(side)
	end
end
if PROFILE and RC.ideas then
	for _, fname in ipairs({ "fire", "first", "sum" }) do
		local real = RC.ideas[fname]
		RC.ideas[fname] = function(point, ...)
			local kb0, c0 = collectgarbage("count"), realClock()
			local a, b, c = real(point, ...)
			local key = "hook " .. tostring(point)
			local p = PROFILE[key] or { n = 0, kb = 0, ms = 0, kbmax = 0 }
			PROFILE[key] = p
			local kb = collectgarbage("count") - kb0
			p.n, p.kb, p.ms = p.n + 1, p.kb + kb, p.ms + (realClock() - c0) * 1000
			if kb > p.kbmax then p.kbmax = kb end
			return a, b, c
		end
	end
end

---------------------------------------------------------------------------
-- Round trip: what the last run left on disk against what this run loaded.
---------------------------------------------------------------------------
-- Differences between two plain tables (paths), at most `limit`.
local function diff(a, b, path, out, limit)
	if #out >= limit then return end
	if type(a) ~= type(b) then
		out[#out + 1] = path .. ": " .. tostring(a) .. " -> " .. tostring(b)
		return
	end
	if type(a) ~= "table" then
		if a ~= b and not (type(a) == "number" and math.abs(a - b) < 1e-6 * math.max(1, math.abs(a))) then
			out[#out + 1] = path .. ": " .. tostring(a) .. " -> " .. tostring(b)
		end
		return
	end
	local keys = {}
	for k in pairs(a) do keys[k] = true end
	for k in pairs(b) do keys[k] = true end
	local list = {}
	for k in pairs(keys) do list[#list + 1] = k end
	table.sort(list, function(x, y)
		if type(x) ~= type(y) then return type(x) == "number" end
		return x < y
	end)
	for _, k in ipairs(list) do
		diff(a[k], b[k], path .. "." .. tostring(k), out, limit)
		if #out >= limit then return end
	end
end
-- A snapshot as it would be saved, read back (so the comparison sees what a file holds).
local function snapshotNow()
	return assert(loadstring(P.serialize(S.snapshot(P.elapsed()))))()
end
local function withoutClock(t)
	if type(t) == "table" then t.clock = nil end
	return t
end

if PARAMS.endSnapIn then
	-- The last run's world at the moment the mission ended against what this one loaded.
	local before = withoutClock(dofile(PARAMS.endSnapIn))
	local out = {}
	if afterLoad then
		diff(before, withoutClock(assert(loadstring(afterLoad))()), "save", out, 40)
	else
		out[1] = "the save was not restored"
	end
	result.roundTrip = out
	result.restored = S.restored and true or false
end

---------------------------------------------------------------------------
-- Measuring
---------------------------------------------------------------------------
local function count(t) local n = 0 for _ in pairs(t or {}) do n = n + 1 end return n end

local function liveCounts()
	local ground, air, other, groups = 0, 0, 0, 0
	for name, g in pairs(STUB.groups) do
		if g.alive then
			groups = groups + 1
			local n = 0
			for _, u in ipairs(STUB.unitsOf(name)) do
				local st = STUB.units[u]
				if st and st.alive ~= false then n = n + 1 end
			end
			if g.category == Group.Category.GROUND then ground = ground + n
			elseif g.category == Group.Category.AIRPLANE or g.category == Group.Category.HELICOPTER then air = air + n
			else other = other + n end
		end
	end
	local statics = 0
	for _, s in pairs(STUB.statics) do
		if s.alive and not (s.data and s.data.dead) then statics = statics + 1 end
	end
	return ground, air, other, groups, statics
end

local function frameModel(live)
	-- About 60 fps with nothing on the map, 30 at 900 ground units, never under 12.
	local base = PARAMS.fpsBase or 60
	return math.max(12, math.min(base, base - live / 30))
end

local function timerCounts()
	local n = #STUB.timers
	local kinds = {}
	for _, t in ipairs(STUB.timers) do kinds[t.fn] = (kinds[t.fn] or 0) + 1 end
	local distinct, biggest = 0, 0
	for _, c in pairs(kinds) do
		distinct = distinct + 1
		if c > biggest then biggest = c end
	end
	return n, distinct, biggest
end

local function fsBytes()
	local total, files = 0, 0
	for _, text in pairs(STUB.fs) do total, files = total + #text, files + 1 end
	return total, files
end

local function slowestJob()
	local name, worst = nil, 0
	for what, stat in pairs(RC.dcs.timing or {}) do
		if (stat.max or 0) > worst then name, worst = what, stat.max end
	end
	return name, worst
end

local errorsSeen = 0
local trimStub, warnTotal, warnKept, infoTotal -- (defined with the scripted war below)
warnTotal, warnKept, infoTotal = 0, {}, 0
local function newLogLines()
	for i = errorsSeen + 1, #STUB.logs.error do
		event("error", STUB.logs.error[i])
	end
	errorsSeen = #STUB.logs.error
end

local function sample()
	newLogLines()
	trimStub()
	collectgarbage("collect")
	local ground, air, other, groups, statics = liveCounts()
	local timers, timerFns, timerMaxDup = timerCounts()
	local bytes, files = fsBytes()
	local queued = 0
	for _, w in ipairs(MSTUB and MSTUB.wings or {}) do queued = queued + #w.missions end
	local cps = { blue = 0, red = 0, neutral = 0 }
	for _, cp in ipairs(S.cpList) do cps[cp.owner] = (cps[cp.owner] or 0) + 1 end
	local hot = 0
	for _, f in ipairs(FF.eachFront()) do
		if not FF.isQuiet(f.cp, f.enemy) then hot = hot + 1 end
	end
	local slow, slowMax = slowestJob()
	result.samples[#result.samples + 1] = {
		soakHours = PARAMS.soakHours + STUB.time / 3600,
		campaignHours = P.elapsed() / 3600,
		missionMinutes = STUB.time / 60,
		errors = #STUB.logs.error, warnings = warnTotal,
		groundUnits = ground, airUnits = air, shipUnits = other, dcsGroups = groups, statics = statics,
		rcGroups = count(G.groups),
		budget = FF.budgetUnits and FF.budgetUnits() or nil, fpsModel = SOAK.fps,
		luaKB = math.floor(collectgarbage("count")),
		drawings = count(STUB.marks),
		timers = timers, timerFns = timerFns, timerMaxDup = timerMaxDup,
		moosePending = queued, mooseMissions = (MSTUB and (MSTUB.missionsMade or 0) + #MSTUB.missions) or 0,
		saveBytes = P.path and STUB.fs[P.path] and #STUB.fs[P.path] or 0,
		fsBytes = bytes, files = files,
		junk = #(W.junk or {}),
		cpsBlue = cps.blue, cpsRed = cps.red, hotFronts = hot, fronts = #FF.eachFront(),
		won = S.won and S.won.side or nil,
		slowestJob = slow, slowestMs = math.floor(slowMax * 1000 + 0.5),
		players = #STUB.players[1] + #STUB.players[2],
	}
end

---------------------------------------------------------------------------
-- The scripted war
---------------------------------------------------------------------------
local function rand(a, b) return a + math.random() * (b - a) end

local function kill(unitName)
	local st = STUB.units[unitName]
	if not st or st.alive == false then return false end
	st.alive = false
	local p = st.point
	STUB.fire({ id = world.event.S_EVENT_DEAD, time = STUB.time, initiator = {
		getName = function() return unitName end,
		getPoint = function() return { x = p.x, y = 0, z = p.z } end } })
	return true
end

-- Players: in the soak's "day" (hours 8 to 24 of each day) one blue player flies over a
-- front, changing front every 45 minutes; a second blue and one red player join in
-- the evening. Nobody at night, so hot fronts cool and their extra groups go home.
local playerFront = { [1] = nil, [2] = nil }
local function frontPoint(f, forward, right)
	local L, H = G.lineOf(f.cp, f.enemy)
	if not L then return nil end
	return { x = L.x + math.cos(H) * forward - math.sin(H) * right,
		y = L.y + math.sin(H) * forward + math.cos(H) * right }, H
end
local function movePlayers(soakHours)
	local hourOfDay = soakHours % 24
	local fronts = FF.eachFront()
	STUB.players[1], STUB.players[2] = {}, {}
	if hourOfDay < 8 or #fronts == 0 then return end
	local slot = math.floor(soakHours * 60 / 45)
	local function place(side, index, seedOffset)
		local f = fronts[((slot + seedOffset) % #fronts) + 1]
		local p, H = frontPoint(f, rand(-8000, 8000), rand(-6000, 6000))
		if not p then return end
		local list = STUB.players[side]
		list[#list + 1] = { x = p.x, y = p.y, vx = 200 * math.cos(H), vy = 200 * math.sin(H), fighter = index == 1, heli = index == 2 }
	end
	local n = PARAMS.players or 3
	place(2, 1, 0)
	if hourOfDay >= 18 then
		if n >= 2 then place(2, 2, 3) end
		if n >= 3 then place(1, 1, 5) end
		for i = 4, n do place(i % 2 == 0 and 2 or 1, 1, i * 7) end
	end
end

-- Front attrition: every step, each hot front loses a unit or two a side; quiet
-- fronts lose one now and then. Strikes: an objective unit every 40 minutes or so.
local function attrition()
	local victims = {}
	for _, g in pairs(G.groups) do
		if (g.kind == "front" or g.kind == "reinforce" or g.kind == "infantry") and next(g.units) then
			local quiet = not S.cps[g.cp] or not S.cps[g.enemy] or FF.isQuiet(S.cps[g.cp], S.cps[g.enemy])
			local chance = quiet and 0.03 or 0.25
			if math.random() < chance then
				for unitName in pairs(g.units) do victims[#victims + 1] = unitName break end
			end
		end
	end
	table.sort(victims)
	local killed = 0
	for _, name in ipairs(victims) do
		if kill(name) then killed = killed + 1 end
	end
	if math.random() < 300 / 2400 then
		local pool = {}
		for _, o in ipairs(S.objectiveList) do
			if o.owner ~= "neutral" and o.kind ~= "carrier" and o.kind ~= "lha" then
				for _, grp in ipairs(o.groups) do
					for _, u in ipairs(grp.units) do
						if u.alive and u.rcName and STUB.units[u.rcName] and STUB.units[u.rcName].alive ~= false then
							pool[#pool + 1] = u.rcName
						end
					end
				end
			end
		end
		table.sort(pool)
		if #pool > 0 and kill(pool[math.random(#pool)]) then killed = killed + 1 end
	end
	return killed
end

-- Captures: blue takes red bases at a pace that wins the first campaign near
-- PARAMS.winAtHours; red takes one back once (at PARAMS.counterAtHours).
local function frontPair(attacker)
	local best
	for _, cp in ipairs(T.cpsOf(attacker)) do
		for _, enemy in ipairs(T.frontEnemies(cp)) do
			if not best or enemy.id < best.id then best = enemy end
		end
	end
	if not best then
		local list = T.cpsOf(attacker == "blue" and "red" or "blue")
		table.sort(list, function(a, b) return a.id < b.id end)
		best = list[1]
	end
	return best
end

local function captures(soakHours)
	if S.won then return end
	local reds = #T.cpsOf("red")
	if reds == 0 then return end
	local nextAt = PARAMS.nextCaptureAt
	if not nextAt then
		local span = math.max(1, PARAMS.winAtHours - soakHours)
		nextAt = soakHours + span / reds
		PARAMS.nextCaptureAt = nextAt
	end
	if soakHours >= nextAt then
		local target = frontPair("blue")
		if target then
			event("capture", "blue takes " .. target.name)
			G.capture(target, "blue")
		end
		PARAMS.nextCaptureAt = nil
	end
	if PARAMS.counterAtHours and soakHours >= PARAMS.counterAtHours and not PARAMS.counterDone then
		PARAMS.counterDone = true
		local target = frontPair("red")
		if target then
			event("capture", "red takes back " .. target.name)
			G.capture(target, "red")
		end
	end
end

-- Air turnover: MOOSE would fly each mission and finish it; the stub never does.
-- Every mission is over 45 to 120 minutes after it was made (or cancelled sooner).
local function airTurnover()
	for _, m in ipairs(MSTUB and MSTUB.missions or {}) do
		if not m.over then
			m.soakEnd = m.soakEnd or (STUB.time + rand(2700, 7200))
			if STUB.time >= m.soakEnd then m.over = true end
		end
	end
end

-- The stub's own records (log lines, chat text, finished missions) grow with time;
-- DCS keeps none of them in the mission's Lua. Counted, then dropped, so the memory
-- figure is the runtime's (plus the stub's DCS objects).
trimStub = function()
	for _, line in ipairs(STUB.logs.warning) do
		warnTotal = warnTotal + 1
		if #warnKept < 400 then warnKept[#warnKept + 1] = line end
	end
	infoTotal = infoTotal + #STUB.logs.info
	STUB.logs.warning, STUB.logs.info = {}, {}
	STUB.messages, STUB.groupText, STUB.junkCalls = {}, {}, {}
	STUB.smoke, STUB.flares, STUB.illum = {}, {}, {}
	if MSTUB and MSTUB.missions then
		local inQueue = {}
		for _, w in ipairs(MSTUB.wings) do for _, m in ipairs(w.missions) do inQueue[m] = true end end
		local keep = {}
		for _, m in ipairs(MSTUB.missions) do
			if not m.over or inQueue[m] then keep[#keep + 1] = m end
		end
		MSTUB.missionsMade = (MSTUB.missionsMade or 0) + #MSTUB.missions - #keep
		MSTUB.missions = keep
	end
end

local function reloaded()
	if STUB.flags and STUB.flags[tostring(RC.config.restart.flag)] == 1 then return true end
	for _, d in ipairs(STUB.dostrings or {}) do
		if string.find(d.code, "a_load_mission", 1, true) then return true end
	end
	return false
end

---------------------------------------------------------------------------
-- The run
---------------------------------------------------------------------------

-- The server's frames. PARAMS.server: { base, unit, bumpAt, bumpFor, bump, hitches,
-- grain, pauseAt }: ms per frame with nothing on the map, ms per live vehicle, a load
-- that has nothing to do with the cap (from minute bumpAt, for bumpFor minutes, bump ms),
-- hitches per minute (0.3 to 1 s), the real clock's grain in ms, the minute the server
-- pauses for an hour of real time (nobody on it). DCS caps a server at 62 fps.
local SERVE = PARAMS.server
local series = {}
STUB.server = { real = 1000.4 }
local function serverMs()
	if not SERVE then return 1000 / SOAK.fps end
	local ms = (SERVE.base or 4) + (SERVE.unit or 0.03) * SOAK.live
	local minute = STUB.time / 60
	if SERVE.bumpAt and minute >= SERVE.bumpAt and minute < SERVE.bumpAt + (SERVE.bumpFor or 30) then
		ms = ms + (SERVE.bump or 20)
	end
	return math.max(16.07, ms)
end
STUB.server.frame = function()
	local dt = SOAK.ms * (0.9 + 0.25 * math.random()) / 1000
	if SERVE and SERVE.hitches and math.random() < SERVE.hitches * dt / 60 then
		dt = 0.3 + 0.7 * math.random()
	end
	return dt
end
local inner = net and net.dostring_in
net = net or {}
net.dostring_in = function(state, code)
	if state == "gui" then return STUB.gui(state, code) end
	if inner then return inner(state, code) end
end
STUB.realTime = function()
	local grain = (SERVE and SERVE.grain or 1) / 1000
	return math.floor(STUB.server.real / grain) * grain
end
timer.scheduleFunction(function(_, time)
	SOAK.live = liveCounts()
	SOAK.ms = serverMs()
	if SERVE and SERVE.pauseAt and time / 60 >= SERVE.pauseAt then
		SERVE.pauseAt = nil
		STUB.pause(3600.37)
	end
	series[#series + 1] = string.format("%.2f,%d,%d,%.1f,%.1f,%s", time / 60, FF.budgetUnits() or 0, SOAK.live, SOAK.ms,
		(FF.clock and FF.clock.shown or 0) * 1000, FF.load and FF.load() or "?")
	return time + 15
end, nil, STUB.time + 1)
STUB.run(STUB.time + 60)
newLogLines()
if #STUB.logs.error > 0 then event("startErrors", tostring(#STUB.logs.error)) end
sample()

local STEP = 300
local killedTotal = 0
local endBy = PARAMS.soakEndHours
local stopReason = "end of soak"
while true do
	local soakHours = PARAMS.soakHours + STUB.time / 3600
	if soakHours >= endBy then stopReason = "end of soak" break end
	if reloaded() then stopReason = "mission restart" break end
	if STUB.time > PARAMS.maxMissionHours * 3600 then stopReason = "no restart came" event("noRestart", "") break end
	movePlayers(soakHours)
	local ok, err = pcall(function()
		killedTotal = killedTotal + attrition()
		airTurnover()
		captures(soakHours)
	end)
	if not ok then event("harness", tostring(err)) end
	STUB.run(STUB.time + STEP)
	if PROFILE then collectgarbage("collect") end
	local live = liveCounts()
	SOAK.live = live
	SOAK.fps = frameModel(live)
	if SERVE then SOAK.fps = 1000 / serverMs() end
	if math.floor(STUB.time / 1800) ~= math.floor((STUB.time - STEP) / 1800) then sample() end
end
if S.won then event("won", S.won.side .. " won at soak hour " .. string.format("%.1f", PARAMS.soakHours + STUB.time / 3600)) end
local resetDone = P.resetDone and true or false
if resetDone then event("reset", "campaign reset to turn zero") end

-- The world as it stands when the mission ends, before the mission-end save.
local endSnap = nil
if P.available and not resetDone then endSnap = P.serialize(S.snapshot(P.elapsed())) end
-- The mission ends: DCS sends S_EVENT_MISSION_END (the runtime saves on it).
STUB.fire({ id = world.event.S_EVENT_MISSION_END, time = STUB.time })
newLogLines()
sample()
if endSnap then
	local disk = P.path and STUB.fs[P.path]
	if disk then
		local out = {}
		diff(withoutClock(assert(loadstring(endSnap))()), withoutClock(assert(loadstring(disk))()), "save", out, 40)
		result.lostAtRestart = out
	end
	writeAll(PARAMS.endSnapOut, endSnap)
end

-- What this run leaves behind for the next one.
local parts = { "return {\n" }
local paths = {}
for path in pairs(STUB.fs) do paths[#paths + 1] = path end
table.sort(paths)
for _, path in ipairs(paths) do
	parts[#parts + 1] = string.format("[%q] = %q,\n", path, STUB.fs[path])
end
parts[#parts + 1] = "}\n"
writeAll(PARAMS.fsOut, table.concat(parts))

result.stopReason = stopReason
result.missionHours = STUB.time / 3600
result.killedByHarness = killedTotal
result.resetDone = resetDone
result.won = S.won
result.nextCaptureAt = PARAMS.nextCaptureAt
result.counterDone = PARAMS.counterDone or false
result.cpuSeconds = realClock() - loadStarted
local timing = {}
for what, stat in pairs(RC.dcs.timing or {}) do
	timing[what] = { n = stat.n, totalMs = math.floor(stat.total * 1000), maxMs = math.floor(stat.max * 1000),
		kb = math.floor(stat.kb or 0), kbmax = math.floor(stat.kbmax or 0) }
end
result.timing = timing
if PARAMS.serverOut then writeAll(PARAMS.serverOut, "minute,cap,live,ms,read,level\n" .. table.concat(series, "\n") .. "\n") end
if PROFILE then
	local prof = {}
	for key, p in pairs(PROFILE) do
		prof[key] = { n = p.n, kb = math.floor(p.kb), kbmax = math.floor(p.kbmax), ms = math.floor(p.ms) }
	end
	result.profile = prof
	result.jobs, result.api = JOBS, API
	debug.sethook()
	result.cpu = CPU
end
trimStub()
result.warnings = warnKept
result.warningCount = warnTotal
writeAll(PARAMS.resultOut, json(result))
realWrite(string.format("SOAK-SEGMENT %d done: %s at %.2f mission h, %d errors, %.0f s CPU\n",
	PARAMS.segment, stopReason, STUB.time / 3600, #STUB.logs.error, result.cpuSeconds))
