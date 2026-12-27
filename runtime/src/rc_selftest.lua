-- rc_selftest: the test mission's own checks and stand-in players (owner 2026-12-06:
-- "i need a better way to test the converter. multiple day runs take too long and are
-- not reliable with player counts"). Off unless RC.config.selftest.enabled, which
-- tools/make_test_mission.py sets in a RetroCampaign_<campaign>_TEST.miz together with
-- short timers (restart every 30 min, convoys within minutes, 2-minute win countdown)
-- and its own save (<campaign> TEST), so the real campaign is never touched.
--
-- Stand-in players (owner: "can get shot down and respawn and around from 2-10
-- players"): AI aircraft of each side, flying their squadrons' own loadouts over the
-- fronts (attack types engage ground units, fighters air). coalition.getPlayers is
-- wrapped so the campaign counts them as players: fronts heat, JTACs can be called,
-- CAP on demand and GCI see them. Their total changes every changeMinutes; one that is
-- shot down or lands comes back after respawnSeconds.
--
-- Checks: each writes one line to dcs.log, "[RC] RCTEST PASS|FAIL|SKIP <name>: <detail>"
-- (tools/rctest_report.py reads them). The test mission runs three starts by itself:
--   start 1 (a new test): scripts, sam, convoy, jtac, ctld, hits, deaths, capture,
--                         then the scheduled restart (30 min)
--   start 2 (from the save): restart (what was killed and taken is kept), then win:
--                         every red base is taken, the countdown, the reset
--   start 3 (turn zero again): reset, then "RCTEST DONE n passed, n failed, n skipped"
-- Later starts are a soak with the same stand-ins: "scripts" is checked at each.
-- What the test did is kept in <campaign> TEST_selftest.lua next to the save.
--
-- DCS API: coalition.addGroup, Group/Unit.getByName, land.getSurfaceType,
-- trigger.action.explode, world.addEventHandler (S_EVENT_HIT), lfs/io/os for the file.

RC.selftest = {}
local ST = RC.selftest
local D = RC.dcs
local S = RC.state
local T = RC.theater

ST.results = {} -- this start's results, in order: { name, status, detail }
ST.checks = {} -- name -> running check
ST.errors = 0
ST.firstError = nil
ST.hits = 0
ST.standIns = { blue = {}, red = {} } -- seat list per side: { group, unit, spawnedAt, readyAt }
ST.target = 0
ST.serial = 0
ST.stats = { spawned = 0, lost = 0, sentHome = 0, failed = 0 }

local function cfg()
	return RC.config.selftest or {}
end

local function standCfg()
	return cfg().standIns or {}
end

function ST.enabled()
	return cfg().enabled == true
end

---------------------------------------------------------------------------
-- Results
---------------------------------------------------------------------------

function ST.report(name, status, detail)
	local line = string.format("RCTEST %s %s: %s", status, name, tostring(detail or ""))
	if status == "FAIL" then
		D.warn(line)
	else
		D.log(line)
	end
	ST.results[#ST.results + 1] = { name = name, status = status, detail = detail }
	if ST.file then
		ST.file.results = ST.file.results or {}
		local list = ST.file.results
		list[#list + 1] = { name = name, status = status, detail = tostring(detail or ""), start = ST.file.start }
		ST.saveFile()
	end
end

---------------------------------------------------------------------------
-- The test's own file (next to the save)
---------------------------------------------------------------------------

local function safeName(name)
	return (string.gsub(tostring(name), "[^%w%-_]", "_"))
end

local function saveDir()
	if not (lfs and lfs.writedir) then
		return nil
	end
	local folder = (RC.config.persistence and RC.config.persistence.folder) or "Missions/Saves"
	return lfs.writedir() .. folder
end

local function campaignName()
	local data = RetroCampaignData
	return type(data) == "table" and type(data.meta) == "table" and data.meta.campaign or nil
end

local function filePath()
	local dir, name = saveDir(), campaignName()
	if not dir or not name then
		return nil
	end
	return dir .. "/" .. safeName(name) .. "_selftest.lua"
end

function ST.saveFile()
	local path = filePath()
	if not path or not ST.file or not (io and io.open) then
		return false
	end
	local ok, err = pcall(RC.persist.writeAtomic, path, RC.persist.serialize(ST.file))
	if not ok then
		D.warn("selftest: cannot write " .. path .. ": " .. tostring(err))
	end
	return ok
end

local function readFile()
	local path = filePath()
	if not path or not (io and io.open) then
		return nil
	end
	local ok, data = pcall(RC.persist.readTable, path, 0)
	return ok and type(data) == "table" and data or nil
end

-- A new test mission (another buildId) starts a new test: the old TEST saves go.
-- Runs when this file loads, before the save is read (rc_main RC.start). Only files
-- of a campaign whose name ends in " TEST" are ever removed.
function ST.clearOldTest()
	local name = campaignName()
	if not ST.enabled() or not name or not string.find(name, " TEST$") then
		return
	end
	local dir = saveDir()
	if not dir or not (lfs and lfs.dir and os and os.remove) then
		return
	end
	local old = readFile()
	local id = cfg().buildId
	-- A new build starts a new test, and so does the start after a finished one (the
	-- summary was written): leave the server on and it runs the test again and again.
	if not id or (old and old.buildId == id and old.phase ~= "finished") then
		return
	end
	local prefix = safeName(name) .. "_"
	local removed = 0
	local ok = pcall(function()
		for entry in lfs.dir(dir) do
			if string.sub(entry, 1, #prefix) == prefix then
				if os.remove(dir .. "/" .. entry) then
					removed = removed + 1
				end
			end
		end
	end)
	D.log(string.format("selftest: %s (build %s): %d old TEST files removed%s",
		old and old.buildId == id and "test finished last time, starting it again" or "new test mission", tostring(id), removed,
		ok and "" or " (folder not readable)"))
end

---------------------------------------------------------------------------
-- Script errors: every D.err of this start is counted
---------------------------------------------------------------------------

local function countErrors()
	if ST.errWrapped then
		return
	end
	ST.errWrapped = true
	local original = D.err
	D.err = function(text)
		ST.errors = ST.errors + 1
		ST.firstError = ST.firstError or tostring(text)
		return original(text)
	end
end

---------------------------------------------------------------------------
-- Stand-in players
---------------------------------------------------------------------------

local function unitAlive(name)
	local ok, unit = pcall(Unit.getByName, name)
	if not ok or not unit then
		return nil
	end
	local okE, exists = pcall(unit.isExist, unit)
	if not okE or not exists then
		return nil
	end
	local okL, life = pcall(unit.getLife, unit)
	if okL and type(life) == "number" and life < 1 then
		return nil
	end
	return unit
end
ST.unitAlive = unitAlive

-- A stand-in unit seen by the campaign as a player: every method is the unit's own,
-- getPlayerName gives the stand-in's name.
ST.proxies = {}
local function proxyOf(unit, unitName, playerName)
	local p = ST.proxies[unitName]
	if p and p.unit == unit then
		return p.proxy
	end
	local cache = {}
	local proxy = setmetatable({}, {
		__index = function(_, key)
			if key == "getPlayerName" then
				return function()
					return playerName
				end
			end
			local v = unit[key]
			if type(v) ~= "function" then
				return v
			end
			local f = cache[key]
			if not f then
				f = function(_, ...)
					return v(unit, ...)
				end
				cache[key] = f
			end
			return f
		end,
	})
	ST.proxies[unitName] = { unit = unit, proxy = proxy }
	return proxy
end

function ST.wrapPlayers()
	if ST.playersWrapped or not (coalition and coalition.getPlayers) then
		return
	end
	ST.playersWrapped = true
	local real = coalition.getPlayers
	coalition.getPlayers = function(sideId)
		local list = real(sideId)
		if type(list) ~= "table" then
			list = {}
		end
		local side = (sideId == coalition.side.BLUE and "blue") or (sideId == coalition.side.RED and "red") or nil
		for _, seat in ipairs(side and ST.standIns[side] or {}) do
			if seat.unit then
				local unit = unitAlive(seat.unit)
				if unit then
					list[#list + 1] = proxyOf(unit, seat.unit, seat.player)
				end
			end
		end
		return list
	end
end

-- How many stand-ins a side has up now.
function ST.liveStandIns(side)
	local n = 0
	for _, seat in ipairs(ST.standIns[side]) do
		if seat.unit and unitAlive(seat.unit) then
			n = n + 1
		end
	end
	return n
end

local ATTACK = { CAS = true, BAI = true }
local TASKS = { "CAS", "BAI", "BARCAP", "TARCAP", "ESCORT", "SWEEP", "INTERCEPTION" }

-- The side's aircraft templates a stand-in can fly: { name, task, attack }.
function ST.templates(side)
	local out = {}
	local db = _DATABASE and _DATABASE.Templates and _DATABASE.Templates.Groups or {}
	for _, sq in ipairs(S.squadronList or {}) do
		local list = sq.side == side and sq.src and sq.src.templates
		if list then
			for _, task in ipairs(TASKS) do
				local name = list[task]
				local entry = name and db[name]
				local tpl = entry and entry.Template
				local isPlane = not entry or entry.CategoryID == nil or entry.CategoryID == Group.Category.AIRPLANE
				if tpl and type(tpl.units) == "table" and tpl.units[1] and isPlane then
					out[#out + 1] = { name = name, task = task, attack = ATTACK[task] == true }
					break
				end
			end
		end
	end
	return out
end

local function copy(t)
	if type(t) ~= "table" then
		return t
	end
	local out = {}
	for k, v in pairs(t) do
		out[k] = copy(v)
	end
	return out
end

-- Front points of a side: { pos, enemyPos }.
function ST.fronts(side)
	local out = {}
	for _, cp in ipairs(T.cpsOf(side)) do
		for _, enemy in ipairs(T.frontEnemies(cp)) do
			local ok, line = pcall(RC.ground.linePosition, cp, enemy)
			if not ok or type(line) ~= "table" or not line.x then
				line = { x = (cp.pos.x + enemy.pos.x) / 2, y = (cp.pos.y + enemy.pos.y) / 2 }
			end
			out[#out + 1] = { pos = { x = line.x, y = line.y }, cp = cp, enemy = enemy }
		end
	end
	return out
end

local function toward(from, to, metres)
	local dx, dy = to.x - from.x, to.y - from.y
	local d = math.sqrt(dx * dx + dy * dy)
	if d < 1 then
		return { x = from.x, y = from.y }
	end
	local k = math.min(1, metres / d)
	return { x = from.x + dx * k, y = from.y + dy * k }
end

function ST.spawnStandIn(side, seat)
	local list = ST.templates(side)
	local fronts = ST.fronts(side)
	if #list == 0 or #fronts == 0 then
		return false, (#list == 0) and "no squadron template" or "no front"
	end
	local pick = list[math.random(#list)]
	local front = fronts[math.random(#fronts)]
	local sc = standCfg()
	local tpl = copy(_DATABASE.Templates.Groups[pick.name].Template)
	local src = tpl.units[1]
	ST.serial = ST.serial + 1
	local name = string.format("RCTEST|%s|%d", side, ST.serial)
	local alt = pick.attack and (sc.attackAltitude or 4000) or (sc.fighterAltitude or 7500)
	-- Start behind the own side of the front, toward the own base.
	local start = toward(front.pos, front.cp.pos, sc.startBackMeters or 25000)
	local heading = math.atan2(front.pos.y - start.y, front.pos.x - start.x)
	local speed = 200
	local engage = pick.attack
		and { id = "EngageTargets", params = { targetTypes = { "Ground Units" }, maxDist = 20000, priority = 0 } }
		or { id = "EngageTargets", params = { targetTypes = { "Air" }, maxDist = 60000, priority = 0 } }
	local unit = {
		name = name .. "|1", type = src.type, x = start.x, y = start.y, alt = alt, alt_type = "BARO", speed = speed,
		heading = heading, skill = "High", payload = copy(src.payload), livery_id = src.livery_id,
		callsign = copy(src.callsign), onboard_num = string.format("%03d", ST.serial % 1000),
	}
	local orbit = { id = "Orbit", params = { pattern = "Circle", point = { x = front.pos.x, y = front.pos.y }, altitude = alt, speed = speed } }
	local group = {
		name = name, task = pick.attack and "CAS" or "CAP", x = start.x, y = start.y, units = { unit },
		route = { points = {
			{ x = start.x, y = start.y, alt = alt, alt_type = "BARO", type = "Turning Point", action = "Turning Point", speed = speed,
				task = { id = "ComboTask", params = { tasks = {} } } },
			{ x = front.pos.x, y = front.pos.y, alt = alt, alt_type = "BARO", type = "Turning Point", action = "Turning Point", speed = speed,
				task = { id = "ComboTask", params = { tasks = {
					{ number = 1, auto = false, enabled = true, id = engage.id, params = engage.params },
					{ number = 2, auto = false, enabled = true, id = orbit.id, params = orbit.params },
				} } } },
		} },
	}
	local ok = D.try("stand-in " .. name, coalition.addGroup, S.countryId(side), Group.Category.AIRPLANE, group)
	if not ok or not unitAlive(unit.name) then
		ST.stats.failed = ST.stats.failed + 1
		return false, "spawn failed (" .. tostring(src.type) .. ")"
	end
	D.setGroupOption(name, 0, 0) -- ROE: weapons free
	seat.group, seat.unit, seat.spawnedAt = name, unit.name, D.now()
	seat.player = string.format("RCTEST %s %d", side, ST.serial)
	seat.type = src.type
	ST.stats.spawned = ST.stats.spawned + 1
	D.log(string.format("selftest: stand-in %s %s (%s, %s) to the %s > %s front", side, seat.player, tostring(src.type),
		pick.task, front.cp.name, front.enemy.name))
	return true
end

local function sendHome(seat)
	local ok, group = pcall(Group.getByName, seat.group)
	if ok and group then
		pcall(group.destroy, group)
	end
	seat.group, seat.unit = nil, nil
	ST.stats.sentHome = ST.stats.sentHome + 1
end

-- A new random total; split between the sides (each at least one when the total allows).
function ST.newTarget()
	local sc = standCfg()
	local lo, hi = sc.min or 2, sc.max or 10
	ST.target = math.random(lo, math.max(lo, hi))
	local blue = math.floor(ST.target / 2 + math.random(0, 1) * (ST.target % 2))
	ST.want = { blue = blue, red = ST.target - blue }
	ST.nextChange = D.now() + (sc.changeMinutes or 10) * 60
	D.log(string.format("selftest: stand-in players now %d (blue %d, red %d)", ST.target, ST.want.blue, ST.want.red))
end

function ST.standInTick()
	local sc = standCfg()
	local now = D.now()
	if not ST.want or now >= (ST.nextChange or 0) then
		ST.newTarget()
	end
	for _, side in ipairs({ "blue", "red" }) do
		local seats = ST.standIns[side]
		local want = ST.want[side]
		while #seats < want do
			seats[#seats + 1] = { readyAt = now }
		end
		while #seats > want do
			local seat = table.remove(seats)
			if seat.group then
				sendHome(seat)
			end
		end
		local spawned = false
		for _, seat in ipairs(seats) do
			if seat.unit then
				local unit = unitAlive(seat.unit)
				local okAir, inAir = false, nil
				if unit then
					okAir, inAir = pcall(unit.inAir, unit)
				end
				local old = now - (seat.spawnedAt or now) > (sc.lifeMinutes or 45) * 60
				if not unit or (okAir and inAir == false and now - (seat.spawnedAt or now) > 60) then
					-- Shot down, crashed or landed: back after respawnSeconds.
					if not unit then
						ST.stats.lost = ST.stats.lost + 1
					end
					sendHome(seat)
					seat.readyAt = now + (sc.respawnSeconds or 120)
				elseif old then
					sendHome(seat)
					seat.readyAt = now + 10
				end
			end
			if not seat.unit and not spawned and now >= (seat.readyAt or 0) then
				spawned = true -- (one spawn per side per tick)
				local ok, why = ST.spawnStandIn(side, seat)
				if not ok then
					seat.readyAt = now + 60
					D.warn("selftest: stand-in " .. side .. " not spawned: " .. tostring(why))
				end
			end
		end
	end
end

---------------------------------------------------------------------------
-- Checks
---------------------------------------------------------------------------

-- Adds a check: `begin` runs once at `at` (mission seconds), then `poll` every
-- checkSeconds until it returns a status ("PASS", "FAIL", "SKIP") and a detail, or
-- `timeout` seconds after `at` (then onTimeout(ctx) gives the result).
function ST.add(name, at, timeout, begin, poll, onTimeout)
	ST.serialCheck = (ST.serialCheck or 0) + 1
	ST.checks[name] = { name = name, at = at, deadline = at + timeout, begin = begin, poll = poll,
		onTimeout = onTimeout, ctx = {}, order = ST.serialCheck }
end

local function finish(check, status, detail)
	ST.checks[check.name] = nil
	ST.report(check.name, status, detail)
end

function ST.runChecks()
	local now = D.now()
	local names = {}
	for name in pairs(ST.checks) do
		names[#names + 1] = name
	end
	table.sort(names, function(a, b)
		return ST.checks[a].order < ST.checks[b].order
	end)
	for _, name in ipairs(names) do
		local check = ST.checks[name]
		if check and now >= check.at then
			local ok, status, detail = true, nil, nil
			if not check.begun then
				check.begun = true
				if check.begin then
					ok, status, detail = pcall(check.begin, check.ctx)
				end
			elseif check.poll then
				ok, status, detail = pcall(check.poll, check.ctx)
			end
			if not ok then
				finish(check, "FAIL", "the check itself raised: " .. tostring(status))
			elseif status then
				finish(check, status, detail)
			elseif now >= check.deadline then
				if check.onTimeout then
					local okT, s, d = pcall(check.onTimeout, check.ctx)
					finish(check, okT and s or "FAIL", okT and d or ("timeout handler raised: " .. tostring(s)))
				else
					finish(check, "FAIL", string.format("no result within %d min", math.floor((check.deadline - check.at) / 60 + 0.5)))
				end
			end
		end
	end
	-- Unfinished checks are failed just before the scheduled restart ends the mission.
	local r = RC.restart
	if r and r.endAt and r.endAt - now <= 45 and not ST.cutOff then
		ST.cutOff = true
		for _, name in ipairs(names) do
			local check = ST.checks[name]
			if check and check.cutAtRestart ~= false then
				finish(check, "FAIL", "not finished before the scheduled restart")
			end
		end
	end
end

local function surfaceWet(p)
	if not (land and land.getSurfaceType and land.SurfaceType) then
		return false
	end
	local ok, s = pcall(land.getSurfaceType, { x = p.x, y = p.z })
	return ok and (s == land.SurfaceType.WATER or s == land.SurfaceType.SHALLOW_WATER)
end

local function dist(a, b)
	local dx, dy = a.x - b.x, a.y - b.y
	return math.sqrt(dx * dx + dy * dy)
end

local function minutes(seconds)
	return string.format("%.1f min", seconds / 60)
end

-- Ground started (the world is spawned, fronts deployed).
local function ready()
	return RC.ground and RC.ground.started == true and RC.ground.startedAt or nil
end

-- scripts: no [RC] error lines this start (checked near the end of the start).
-- after: the name of a check to wait for (the win, whose captures run after this start's
-- other checks), so its errors count too.
function ST.addScripts(at, timeout, after)
	local function verdict()
		if after and ST.checks[after] then
			return nil
		end
		if ST.errors == 0 then
			return "PASS", "no script errors this start"
		end
		return "FAIL", string.format("%d script error(s) this start; first: %s", ST.errors, tostring(ST.firstError))
	end
	ST.add("scripts", at, timeout or 60, verdict, verdict, function()
		local status, detail = verdict()
		if status then
			return status, detail
		end
		return "FAIL", "still waiting for the " .. tostring(after) .. " check"
	end)
	ST.checks.scripts.cutAtRestart = false
end

-- sam: every SAM unit in DCS is on land, where the data put it, not on top of another.
function ST.addSam(at)
	ST.add("sam", at, 120, function()
		local sites, units, wet, overlap, off, worst = 0, 0, 0, 0, 0, 0
		local wetNames = {}
		for _, objective in ipairs(S.objectiveList) do
			if objective.kind == "sam" then
				local points, any = {}, false
				for _, group in ipairs(objective.groups) do
					for _, u in ipairs(group.units) do
						local live = u.name and u.alive and unitAlive(u.name)
						if live then
							local okP, p = pcall(live.getPoint, live)
							if okP and p then
								any = true
								units = units + 1
								if surfaceWet(p) then
									wet = wet + 1
									wetNames[#wetNames + 1] = objective.name
								end
								local want = u.src and u.src.pos
								if want then
									local d = dist({ x = p.x, y = p.z }, want)
									if d > 50 then
										off = off + 1
									end
									worst = math.max(worst, d)
								end
								for _, q in ipairs(points) do
									if dist(q, { x = p.x, y = p.z }) < 3 then
										overlap = overlap + 1
									end
								end
								points[#points + 1] = { x = p.x, y = p.z }
							end
						end
					end
				end
				if any then
					sites = sites + 1
				end
			end
		end
		if units == 0 then
			return "SKIP", "no SAM site in DCS yet"
		end
		local detail = string.format("%d sites, %d units in DCS: %d in water, %d on top of another, %d more than 50 m from the data (worst %.0f m)",
			sites, units, wet, overlap, off, worst)
		if wet > 0 then
			detail = detail .. "; in water: " .. table.concat(wetNames, ", ", 1, math.min(5, #wetNames))
		end
		return (wet == 0 and overlap == 0) and "PASS" or "FAIL", detail
	end)
end

-- convoy: a convoy leaves and drives (300 m within 6 min), or gets where it goes.
function ST.addConvoy(at, timeout)
	ST.add("convoy", at, timeout, nil, function(ctx)
		local O, G = RC.convoyOps, RC.ground
		if not ctx.name then
			for name, entry in pairs(O and O.tracked or {}) do
				local p = G.groupPosition(name)
				if p then
					ctx.name, ctx.kind, ctx.from, ctx.at = name, entry.kind, p, D.now()
					ctx.label = string.format("%s convoy %s -> %s", entry.kind, S.cps[entry.from] and S.cps[entry.from].name or "?",
						S.cps[entry.to] and S.cps[entry.to].name or "?")
					ctx.total = entry.total
					break
				end
			end
			return nil
		end
		if not (O.tracked[ctx.name]) then
			local record = G.groups[ctx.name]
			if not record then
				-- Finished: the outcome counters say how.
				return (O.stats.recalled or 0) > 0 and "FAIL" or "PASS", ctx.label .. " finished (" ..
					string.format("arrived %d, destroyed %d, took %d, home %d, recalled %d", O.stats.arrived or 0, O.stats.destroyed or 0,
						O.stats.took or 0, O.stats.home or 0, O.stats.recalled or 0) .. ")"
			end
		end
		local p = G.groupPosition(ctx.name)
		if p then
			local moved = dist(p, ctx.from)
			if moved >= 300 then
				return "PASS", string.format("%s, %d vehicles, drove %.0f m in %s", ctx.label, ctx.total or 0, moved, minutes(D.now() - ctx.at))
			end
			if D.now() - ctx.at > 360 then
				return "FAIL", string.format("%s did not move (%.0f m in 6 min): stuck at the start", ctx.label, moved)
			end
		end
		return nil
	end, function(ctx)
		if ctx.name then
			return "FAIL", (ctx.label or ctx.name) .. ": no result in time"
		end
		return "FAIL", string.format("no convoy left in %s (departed %d)", minutes(timeout), RC.convoyOps.stats.departed or 0)
	end)
end

-- jtac: called (as a player would), spawned, lost, slot shut, no auto respawn, opened.
function ST.addJtac(at, timeout)
	ST.add("jtac", at, timeout, nil, function(ctx)
		local J = RC.jtac
		if not (J and RC.config.jtac.enabled) then
			return "SKIP", "JTACs are off"
		end
		local now = D.now()
		if not ctx.rec then
			local side
			for _, s in ipairs({ "blue", "red" }) do
				if not side and J.sideEnabled(s) and ST.liveStandIns(s) > 0 and #ST.fronts(s) > 0 then
					side = s
				end
			end
			if not side then
				return nil -- (waits for a stand-in)
			end
			local front = ST.fronts(side)[1]
			local text, ok = J.callIn(side, front.pos, "RCTEST")
			if not ok then
				return "FAIL", "call refused: " .. tostring(text)
			end
			for _, rec in pairs(J.slots[side]) do
				if rec.by == "RCTEST" then
					ctx.rec = rec
				end
			end
			if not ctx.rec then
				return "FAIL", "called but no JTAC record: " .. tostring(text)
			end
			ctx.side, ctx.slot, ctx.calledAt = side, ctx.rec.slot, now
			return nil
		end
		local rec, side = ctx.rec, ctx.side
		if not ctx.spawnedAt then
			if rec.unit and unitAlive(rec.unit) then
				ctx.spawnedAt, ctx.unit, ctx.type = now, rec.unit, rec.dcsType
			elseif now - ctx.calledAt > 90 then
				return "FAIL", "called, but no drone in DCS after 90 s"
			end
			return nil
		end
		if not ctx.killedAt then
			-- A short look for a target first (lasing is reported, not required).
			if rec.target and not ctx.lased then
				ctx.lased = true
			end
			if not ctx.lased and now - ctx.spawnedAt < 60 then
				return nil
			end
			local unit = unitAlive(ctx.unit)
			if unit then
				local okP, p = pcall(unit.getPoint, unit)
				if okP and p then
					pcall(trigger.action.explosion, p, 400)
				end
			end
			ctx.killedAt = now
			return nil
		end
		if not ctx.lostAt then
			local unit = unitAlive(ctx.unit)
			if unit and now - ctx.killedAt > 15 and not ctx.destroyed then
				ctx.destroyed = true
				pcall(unit.destroy, unit) -- (the explosion missed it)
			end
			if J.slots[side][ctx.slot] ~= rec and J.down[side][ctx.slot] then
				ctx.lostAt = now
				ctx.cooldown = J.down[side][ctx.slot] - now
			elseif now - ctx.killedAt > 120 then
				return "FAIL", "drone killed, but the JTAC was not marked lost within 2 min"
			end
			return nil
		end
		local slotNow = J.slots[side][ctx.slot]
		if slotNow and slotNow.by ~= "RCTEST-again" then
			return "FAIL", "a JTAC came back by itself in slot " .. ctx.slot .. " (no auto respawn wanted)"
		end
		if not J.down[side][ctx.slot] then
			return "PASS", string.format("%s %s spawned in %.0f s, %s, lost and slot %d shut for %.0f s, opened again; no auto respawn",
				side, tostring(ctx.type), ctx.spawnedAt - ctx.calledAt, ctx.lased and "lased a target" or "no target lased in 60 s",
				ctx.slot, now - ctx.lostAt)
		end
		return nil
	end, function(ctx)
		if not ctx.rec then
			return "SKIP", "no side had a stand-in player and a front to call a JTAC to"
		end
		return "FAIL", "stopped at: " .. (ctx.lostAt and "waiting for the slot to open" or ctx.killedAt and "waiting for the loss"
			or ctx.spawnedAt and "the kill" or "the spawn")
	end)
end

-- ctld: a troop drop as a player's, enlisted on the attack, routed, moving.
function ST.addCtld(at, timeout)
	ST.add("ctld", at, timeout, function(ctx)
		local C = RC.ctld
		if not (C and RC.config.ctld.enabled and SPAWN) then
			return "SKIP", "CTLD is off"
		end
		local db = _DATABASE and _DATABASE.Templates and _DATABASE.Templates.Groups or {}
		for _, side in ipairs({ "blue", "red" }) do
			local fronts = ST.fronts(side)
			if C.instances[side] and #fronts > 0 then
				for _, item in ipairs(S.data.ctld and S.data.ctld[side] or {}) do
					local template = item.templates and item.templates[1]
					if item.troops and template and db[template] and C.attacks(item, template) then
						ctx.side, ctx.item, ctx.template = side, item, template
						ctx.front = fronts[1]
						break
					end
				end
			end
			if ctx.item then
				break
			end
		end
		if not ctx.item then
			return "SKIP", "no troop cargo that goes on the attack"
		end
		-- Put down 1.5 km on the own side of the line, as a helicopter would.
		local p = toward(ctx.front.pos, ctx.front.cp.pos, 1500)
		local spawner = SPAWN:NewWithAlias(ctx.template, ctx.template .. "-" .. math.random(1000, 9999))
		local group = spawner:SpawnFromVec2({ x = p.x, y = p.y })
		if not group then
			return "FAIL", "MOOSE could not spawn " .. ctx.template
		end
		ctx.name = group:GetName()
		ctx.at, ctx.from = D.now(), p
		local inst = C.instances[ctx.side]
		inst:OnAfterTroopsDeployed(nil, nil, nil, nil, nil, group)
		local skill = nil
		local entry = db[ctx.template]
		if entry and entry.Template and entry.Template.units and entry.Template.units[1] then
			skill = entry.Template.units[1].skill
		end
		ctx.skill = skill
		return nil
	end, function(ctx)
		local C = RC.ctld
		local rec = C.attackers[ctx.name]
		if not C.groups[ctx.name] then
			return "FAIL", ctx.name .. " was not registered as a player's group"
		end
		if not rec then
			return "FAIL", ctx.item.name .. " was put down but did not go on the attack"
		end
		local p = RC.ground.groupPosition(ctx.name)
		if not p then
			return "FAIL", ctx.name .. " is gone from DCS"
		end
		local moved = dist(p, ctx.from)
		if rec.dest and moved >= 150 then
			local want = RC.config.ctld.skill
			local skillOk = not want or ctx.skill == want
			return skillOk and "PASS" or "FAIL", string.format("%s %s (%s) put down, on the attack (goal %s), drove %.0f m in %s; skill %s",
				ctx.side, ctx.item.name, ctx.name, tostring(rec.goalKey), moved, minutes(D.now() - ctx.at), tostring(ctx.skill))
		end
		return nil
	end, function(ctx)
		local rec = ctx.name and RC.ctld.attackers[ctx.name]
		return "FAIL", string.format("%s: on the attack %s, routed %s, but moved under 150 m", tostring(ctx.name),
			rec and "yes" or "no", rec and rec.dest and "yes" or "no")
	end)
end

-- hits: a campaign ground group hit in DCS reacts (fire back, suppress, dismount, scatter).
function ST.addHits(at, timeout)
	ST.add("hits", at, timeout, function(ctx)
		ctx.base = RC.ground.stats.hitReactions or 0
		ctx.hits = ST.hits
		return nil
	end, function(ctx)
		local st = RC.ground.stats
		if (st.hitReactions or 0) > ctx.base then
			return "PASS", string.format("%d hits on campaign ground units, %d reactions (fire back %d, suppressed %d, dismounts %d, scattered %d)",
				ST.hits - ctx.hits, (st.hitReactions or 0) - ctx.base, st.hitFire or 0, st.suppressed or 0, st.hitDismounts or 0, st.scattered or 0)
		end
		return nil
	end, function(ctx)
		if ST.hits - ctx.hits > 0 then
			return "FAIL", string.format("%d hits on campaign ground units but no reaction", ST.hits - ctx.hits)
		end
		return "SKIP", "no campaign ground unit was hit in " .. minutes(timeout) .. " (hit reactions not exercised)"
	end)
end

-- deaths: a red site blown up in DCS is dead in the campaign's books (kept for start 2).
function ST.addDeaths(at)
	ST.add("deaths", at, 120, function(ctx)
		for _, objective in ipairs(S.objectiveList) do
			if objective.owner == "red" and objective.kind ~= "sam" and objective.kind ~= "ewr" and not ctx.units then
				for _, group in ipairs(objective.groups) do
					local names = {}
					for _, u in ipairs(group.units) do
						if u.name and u.alive and u.kind == "vehicle" and unitAlive(u.name) then
							names[#names + 1] = u.name
						end
					end
					if #names > 0 and #names <= 8 then
						ctx.units, ctx.objective = names, objective.name
						break
					end
				end
			end
		end
		if not ctx.units then
			return "SKIP", "no red site with vehicles in DCS"
		end
		for _, name in ipairs(ctx.units) do
			local unit = unitAlive(name)
			if unit then
				local okP, p = pcall(unit.getPoint, unit)
				if okP and p then
					pcall(trigger.action.explosion, p, 800)
				end
			end
		end
		ctx.at = D.now()
		return nil
	end, function(ctx)
		if D.now() - ctx.at < 60 then
			return nil
		end
		local dead, gone = 0, 0
		for _, name in ipairs(ctx.units) do
			if not unitAlive(name) then
				gone = gone + 1
				local entry = S.byName[name]
				if entry and entry.unit.alive == false then
					dead = dead + 1
				end
			end
		end
		if gone == 0 then
			return "SKIP", ctx.objective .. ": the explosions killed nothing"
		end
		-- Only units DCS no longer has count, and each of them must be dead in the books.
		local kept = {}
		for _, name in ipairs(ctx.units) do
			if not unitAlive(name) then
				kept[#kept + 1] = name
			end
		end
		ST.file.killed = kept
		ST.saveFile()
		return dead == gone and "PASS" or "FAIL", string.format("%s: %d of %d units destroyed in DCS, %d dead in the campaign", ctx.objective,
			gone, #ctx.units, dead)
	end)
end

-- One red base at a front taken by force (the capture path players and convoys use).
local function captureTarget()
	if #T.cpsOf("red") <= 1 then
		return nil
	end
	local best, bestN
	for _, cp in ipairs(T.cpsOf("red")) do
		if cp.capturable and cp.type ~= "offmap" and cp.type ~= "carrier" and cp.type ~= "lha" and T.hasActiveFront(cp) then
			local n = #(cp.objectives or {})
			if not best or n < bestN then
				best, bestN = cp, n
			end
		end
	end
	return best
end

function ST.addCapture(at)
	ST.add("capture", at, 120, function(ctx)
		local cp = captureTarget()
		if not cp then
			return "SKIP", "no red base at a front to take (or red has only one base)"
		end
		ctx.cp, ctx.errors = cp, ST.errors
		local ok = D.try("selftest capture", RC.ground.capture, cp, "blue")
		if not ok then
			return "FAIL", "the capture of " .. cp.name .. " raised an error: " .. tostring(ST.firstError)
		end
		ctx.at = D.now()
		return nil
	end, function(ctx)
		local cp = ctx.cp
		if D.now() - ctx.at < 30 then
			return nil
		end
		local problems = {}
		if cp.owner ~= "blue" then
			problems[#problems + 1] = "the campaign still says " .. tostring(cp.owner)
		end
		local airbaseName = cp.airbaseName or (cp.src and cp.src.dcsAirbaseName)
		if airbaseName and Airbase and Airbase.getByName then
			local okA, ab = pcall(Airbase.getByName, airbaseName)
			if okA and ab then
				local okC, c = pcall(ab.getCoalition, ab)
				if okC and c ~= coalition.side.BLUE then
					problems[#problems + 1] = "DCS airbase side is " .. tostring(c)
				end
			end
		end
		if ST.errors > ctx.errors then
			problems[#problems + 1] = string.format("%d script error(s) since the capture", ST.errors - ctx.errors)
		end
		ST.file.captured = cp.id
		ST.file.capturedName = cp.name
		ST.saveFile()
		if #problems > 0 then
			return "FAIL", cp.name .. ": " .. table.concat(problems, "; ")
		end
		return "PASS", string.format("%s taken by blue: campaign, DCS base side and fronts updated, saved", cp.name)
	end)
end

-- restart (start 2): the save came back with what start 1 killed and took.
function ST.addRestart(at)
	ST.add("restart", at, 120, function()
		local f = ST.file
		local problems, notes = {}, {}
		if not S.restored then
			problems[#problems + 1] = "the save was not loaded"
		end
		local before = ST.prevStarts
		if before and S.clock.starts ~= before + 1 then
			problems[#problems + 1] = string.format("start number %d, expected %d", S.clock.starts or -1, before + 1)
		end
		local dead, back = 0, 0
		for _, name in ipairs(f.killed or {}) do
			local entry = S.byName[name]
			if entry and entry.unit.alive == false and not unitAlive(name) then
				dead = dead + 1
			else
				back = back + 1
			end
		end
		if back > 0 then
			problems[#problems + 1] = back .. " killed unit(s) came back"
		end
		notes[#notes + 1] = string.format("%d killed units stay dead", dead)
		if f.captured then
			local cp = S.cps[f.captured]
			if not cp or cp.owner ~= "blue" then
				problems[#problems + 1] = tostring(f.capturedName) .. " is not blue any more"
			else
				notes[#notes + 1] = cp.name .. " still blue"
			end
		end
		notes[#notes + 1] = string.format("campaign %.1f h, start #%d", S.clock.elapsed / 3600, S.clock.starts or 0)
		if #problems > 0 then
			return "FAIL", table.concat(problems, "; ") .. " (" .. table.concat(notes, ", ") .. ")"
		end
		return "PASS", table.concat(notes, ", ")
	end)
end

-- win (start 2): every red base taken one by one, the campaign won, the reset counted down.
function ST.addWin(at, timeout)
	ST.add("win", at, timeout, function(ctx)
		ctx.queue = {}
		for _, cp in ipairs(T.cpsOf("red")) do
			ctx.queue[#ctx.queue + 1] = cp
		end
		ctx.total, ctx.nextAt = #ctx.queue, D.now()
		return nil
	end, function(ctx)
		if S.won then
			if S.won.side ~= "blue" then
				return "FAIL", "the campaign says " .. tostring(S.won.side) .. " won"
			end
			ST.file.phase = "awaitReset"
			ST.file.wonAt = S.clock.elapsed
			ST.saveFile()
			return "PASS", string.format("blue won after %d captures; the reset comes in %d min", ctx.total,
				RC.config.restart.wonMinutes or 30)
		end
		if D.now() >= ctx.nextAt then
			ctx.nextAt = D.now() + 20
			local cp = table.remove(ctx.queue, 1)
			while cp and cp.owner ~= "red" do
				cp = table.remove(ctx.queue, 1)
			end
			if cp then
				D.try("selftest win capture", RC.ground.capture, cp, "blue")
			elseif #T.cpsOf("red") > 0 then
				for _, left in ipairs(T.cpsOf("red")) do
					ctx.queue[#ctx.queue + 1] = left
				end
			end
		end
		return nil
	end, function(ctx)
		return "FAIL", string.format("no win: red still holds %d base(s)", #T.cpsOf("red"))
	end)
	ST.checks.win.cutAtRestart = false
end

-- reset (start 3): the campaign started again from turn zero.
function ST.addReset(at)
	ST.add("reset", at, 60, function()
		if S.restored then
			return "FAIL", "the old save was loaded again: the campaign did not start from turn zero"
		end
		if S.won then
			return "FAIL", "the win is still in the campaign"
		end
		return "PASS", string.format("turn zero again (start #%d, blue %d bases, red %d)", S.clock.starts or 0,
			#T.cpsOf("blue"), #T.cpsOf("red"))
	end)
end

function ST.summary()
	local pass, fail, skip, failed = 0, 0, 0, {}
	for _, r in ipairs(ST.file.results or {}) do
		if r.status == "PASS" then
			pass = pass + 1
		elseif r.status == "FAIL" then
			fail = fail + 1
			failed[#failed + 1] = r.name
		else
			skip = skip + 1
		end
	end
	D.log(string.format("RCTEST DONE %d passed, %d failed, %d skipped%s", pass, fail, skip,
		fail > 0 and (" (failed: " .. table.concat(failed, ", ") .. ")") or ""))
	ST.file.phase = "finished"
	ST.saveFile()
end

---------------------------------------------------------------------------
-- Start
---------------------------------------------------------------------------

local function onHit(event)
	if not event or event.id ~= world.event.S_EVENT_HIT or not event.target then
		return
	end
	local ok, name = pcall(event.target.getName, event.target)
	if ok and name and RC.ground.unitGroup[name] then
		ST.hits = ST.hits + 1
	end
end

-- Which start of the test this is, from the save and the test's own file.
function ST.phase()
	local f = readFile()
	if f and f.buildId == cfg().buildId then
		if f.phase == "awaitReset" then
			return S.restored and "resetMissing" or "reset", f
		end
		if f.phase == "start1" then
			return S.restored and "restart" or "restartLost", f
		end
		if S.restored then
			return "soak", f
		end
	end
	return "new", nil
end

-- The closing "RCTEST DONE" line, after the named check (the win) finishes, and only
-- when that check did not hand over to the reset start.
function ST.addSummary(at, after)
	local function write()
		if after and ST.checks[after] then
			return nil
		end
		if ST.file.phase == "awaitReset" then
			return "SKIP", "(the reset start writes the summary)"
		end
		ST.summary()
		return "SKIP", "(summary written)"
	end
	ST.add("summary", at, after and 15 * 60 or 60, write, write, function()
		ST.summary()
		return "SKIP", "(summary written)"
	end)
	ST.checks.summary.cutAtRestart = false
end

function ST.start()
	if not ST.enabled() then
		return
	end
	ST.wrapPlayers()
	local phase, f = ST.phase()
	ST.file = f or { buildId = cfg().buildId, results = {} }
	ST.file.start = (ST.file.start or 0) + 1
	ST.prevStarts = ST.file.starts
	local restartAt = (RC.config.restart.enabled and RC.restart.endAt) or math.huge
	D.log(string.format("RCTEST start: %s (test start #%d, build %s, restart in %s)", phase, ST.file.start, tostring(cfg().buildId),
		restartAt < math.huge and minutes(restartAt - D.now()) or "never"))
	if world and world.addEventHandler then
		world.addEventHandler({ onEvent = function(_, event)
			pcall(onHit, event)
		end })
	end
	-- Everything waits for the world and the fronts (rc_ground start).
	D.every("selftest wait", 5, function()
		local at = ready()
		if not at then
			return true
		end
		local now = D.now()
		local endAt = restartAt < math.huge and restartAt or (now + 3600)
		if phase == "new" then
			ST.file.phase = "start1"
			ST.file.results = {}
			ST.addSam(now + 60)
			ST.addDeaths(now + 120)
			ST.addConvoy(now + 30, 14 * 60)
			ST.addJtac(now + 60, 10 * 60)
			ST.addCtld(now + 90, 8 * 60)
			ST.addHits(now, math.max(300, endAt - now - 240))
			ST.addCapture(math.max(now + 300, (cfg().captureAtMinutes or 18) * 60))
			ST.addScripts(endAt - 120)
		elseif phase == "restart" then
			-- Done after this start unless the win passes (it sets awaitReset for the reset check).
			ST.file.phase = "done"
			ST.addRestart(now + 30)
			if cfg().win ~= false then
				ST.addWin(now + 90, 12 * 60)
				ST.addScripts(now + 100, 13 * 60, "win")
				ST.addSummary(now + 110, "win")
			else
				ST.addScripts(now + 80)
				ST.addSummary(now + 90)
			end
		elseif phase == "reset" then
			ST.file.phase = "done"
			ST.addReset(now + 10)
			ST.addScripts(now + 120)
			ST.addSummary(now + 130)
		elseif phase == "restartLost" then
			ST.report("restart", "FAIL", "start 1's save was not loaded after the scheduled restart: the campaign began again")
			ST.file.phase = "done"
			ST.addScripts(now + 120)
			ST.addSummary(now + 130)
		elseif phase == "resetMissing" then
			ST.report("reset", "FAIL", "the mission started again with the won save still in place")
			ST.file.phase = "done"
			ST.addScripts(now + 120)
			ST.addSummary(now + 130)
		else
			ST.addScripts(endAt - 120)
		end
		ST.file.starts = S.clock.starts
		ST.saveFile()
		if standCfg().enabled ~= false then
			D.every("selftest stand-ins", 15, function()
				ST.standInTick()
				return true
			end, 1)
		end
		D.every("selftest checks", cfg().checkSeconds or 5, function()
			ST.runChecks()
			return true
		end, 1)
		D.every("selftest log", 600, function()
			D.log(string.format("selftest: stand-ins live blue %d red %d of %d; spawned %d, lost %d, sent home %d, spawn failed %d; %d script errors",
				ST.liveStandIns("blue"), ST.liveStandIns("red"), ST.target, ST.stats.spawned, ST.stats.lost, ST.stats.sentHome,
				ST.stats.failed, ST.errors))
			return true
		end)
		return false
	end, 5)
end

-- A summary check writes nothing itself (its timeout result is not a test result).
local report = ST.report
function ST.report(name, status, detail)
	if name == "summary" then
		return
	end
	return report(name, status, detail)
end

if ST.enabled() then
	countErrors() -- (from here on: start-up errors count too)
	D.try("selftest clear", ST.clearOldTest)
end
