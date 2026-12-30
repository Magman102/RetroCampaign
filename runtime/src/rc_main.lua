-- rc_main: start-up. Phase 1 = static world: state from the data file, airbase
-- owners, the turn-zero world, and the always-on base/infrastructure drawings.
-- Phase 2 = persistence: the save file is applied before anything is spawned.
--
-- The mission must load, in this order (the converter's .miz does):
--   1. Moose_.lua   2. RetroCampaign_Data.lua   3. RetroCampaign.lua
-- Editor objects expected: none besides what the converter's .miz contains
-- (carrier/LHA groups and FOB helipads named RC|...). Everything else is spawned.

local D = RC.dcs
local S = RC.state

local function validate()
	local problems = 0
	if not BASE then
		D.warn("validate: MOOSE is not loaded (needed from Phase 4, not for the static world)")
	end
	for _, side in ipairs({ "blue", "red" }) do
		if not S.countryId(side) then
			D.err("validate: no country for side " .. side)
			problems = problems + 1
		end
	end
	for _, cp in ipairs(S.cpList) do
		if cp.airbaseName and not D.airbaseByName(cp.airbaseName) then
			D.err("validate: airbase '" .. cp.airbaseName .. "' of " .. cp.name .. " not found on this map")
			problems = problems + 1
		end
		for _, pad in ipairs(cp.helipads) do
			if pad.rcName and not D.staticExists(pad.rcName) and not D.airbaseByName(pad.rcName) then
				D.warn("validate: helipad '" .. pad.rcName .. "' of " .. cp.name .. " is not in the mission")
			end
		end
		for _, launcher in ipairs(cp.zellLaunchers or {}) do
			if launcher.rcName and not D.staticExists(launcher.rcName) and not D.airbaseByName(launcher.rcName) then
				D.warn("validate: ZELL launcher '" .. launcher.rcName .. "' of " .. cp.name .. " is not in the mission"
					.. " (it needs DCS with the F-100D or F-104 objects)")
			end
		end
	end
	return problems
end

local function setAirbaseOwners()
	if not RC.config.controlAirbaseOwners then
		return
	end
	local set, frozen = 0, 0
	-- Stop DCS from flipping any airbase by itself, campaign base or not.
	local ok, airbases = pcall(world.getAirbases)
	if ok and airbases then
		for _, airbase in ipairs(airbases) do
			if D.setAirbaseAutoCapture(airbase, false) then
				frozen = frozen + 1
			end
		end
	end
	-- Airfields and FOB helipads (a FOB captured in an earlier session has red pads
	-- in the .miz).
	for _, cp in ipairs(S.cpList) do
		set = set + (RC.ground.setBaseSide(cp))
	end
	D.log("airbases: auto-capture off at " .. frozen .. ", owner set at " .. set)
end

---------------------------------------------------------------------------
-- The scheduled restart (rc_config restart).
---------------------------------------------------------------------------

RC.restart = { warned = {} }

-- The mission's own .miz, or nil and the path that was looked for.
function RC.missionFile()
	local cfg = RC.config.restart
	local candidates = {}
	if cfg.missionFile and cfg.missionFile ~= "" then
		candidates[#candidates + 1] = cfg.missionFile
	end
	if lfs and lfs.writedir then
		-- converter/miz.py _safe_name: other characters become _, no _ at either end.
		local name = (string.gsub(tostring(S.meta.campaign), "[^%w%-_]", "_"))
		name = (string.gsub(name, "^_+", ""))
		name = (string.gsub(name, "_+$", ""))
		candidates[#candidates + 1] = lfs.writedir() .. "Missions/" .. cfg.missionFolder .. "/RetroCampaign_" .. name .. ".miz"
	end
	if io and io.open then
		for _, path in ipairs(candidates) do
			local ok, f = pcall(io.open, path, "rb")
			if ok and f then
				f:close()
				return path
			end
		end
	end
	return nil, candidates[#candidates]
end

local function endMission(why)
	local r = RC.restart
	if r.flagged then
		return
	end
	r.flagged = true
	D.log("restart: " .. why .. "; ending the mission (End Mission trigger)")
	D.try("end flag", trigger.action.setUserFlag, tostring(RC.config.restart.flag), 1)
end

function RC.restartTick()
	local cfg, r = RC.config.restart, RC.restart
	local now = D.now()
	local left = r.endAt - now
	for _, minutes in ipairs(cfg.warnMinutes) do
		if not r.warned[minutes] and left <= minutes * 60 and left > 0 then
			r.warned[minutes] = true
			D.messageAll("Server mission restarts in " .. minutes .. " min. The campaign continues where it is."
				.. (RC.stats.enabled and " Land at a friendly base to bank your pending kills." or ""), 30)
		end
	end
	if left > 0 then
		return
	end
	if not r.ended then
		r.ended = true
		RC.persist.save(true)
		local file, looked = nil, nil
		if cfg.reload then
			file, looked = RC.missionFile()
		end
		if file and net and net.dostring_in then
			-- %q: the Windows path's backslashes stay as they are.
			local ok = D.try("load mission", net.dostring_in, "mission", string.format("a_load_mission(%q)", file))
			if ok then
				r.fallbackAt = now + cfg.fallbackSeconds
				D.log("restart: state saved, loading the mission again: " .. file)
				return
			end
			endMission("the mission could not be loaded again")
		elseif cfg.reload then
			endMission("state saved; mission file not found" .. (looked and (" (" .. looked .. ")") or ""))
		else
			endMission("state saved")
		end
	elseif r.fallbackAt and now >= r.fallbackAt then
		r.fallbackAt = nil
		endMission("the mission is still running " .. cfg.fallbackSeconds .. " s after loading it again")
	end
end

---------------------------------------------------------------------------
-- End of the campaign (fix-plan B7; owner 2026-12-01: "once all the zones are clear
-- send a message in chat with a restart to 0"). A side that holds no zone has lost
-- (game.py:422, checked at every capture). Everyone is told in chat; after
-- restart.wonMinutes the save is kept aside, the save file says "start again", and the
-- mission is loaded again (or ended), so the campaign restarts from turn zero. The win
-- is in the save, so a server restart during the wait carries on counting down.
---------------------------------------------------------------------------

RC.endgame = { warned = {} }
local EG = RC.endgame

local function wonLeft()
	local cfg = RC.config.restart
	return (cfg.wonMinutes or 30) * 60 - (RC.persist.elapsed() - (S.won.at or 0))
end

local function minutesText(seconds)
	local m = math.max(1, math.floor(seconds / 60 + 0.5))
	return m .. " min"
end

function EG.announce(resumed)
	local w = S.won
	D.messageAll(string.format("%s has won the campaign: %s holds no zone. The campaign restarts from turn zero in %s.",
		string.upper(tostring(w.side)), w.loser and tostring(w.loser) or "the other side", minutesText(wonLeft())), 60)
	D.log(string.format("endgame: %s won%s; the campaign restarts from turn zero in %.0f s",
		tostring(w.side), resumed and " (before this mission start)" or "", wonLeft()))
end

function EG.won(winner, loser)
	if S.won then
		return false
	end
	S.won = { side = winner, loser = loser, at = RC.persist.elapsed() }
	S.touch()
	D.log("endgame: " .. tostring(loser) .. " holds no zone; " .. tostring(winner) .. " has won the campaign")
	if not RC.config.restart.resetOnWin then
		D.messageAll(string.upper(tostring(winner)) .. " has won the campaign.", 120)
		return true
	end
	EG.announce(false)
	EG.schedule()
	RC.persist.save(true)
	return true
end

function EG.schedule()
	if EG.scheduled then
		return
	end
	EG.scheduled = true
	D.every("endgame", 20, EG.tick)
end

function EG.tick()
	if not S.won or EG.done then
		return false
	end
	local left = wonLeft()
	for _, minutes in ipairs(RC.config.restart.wonWarnMinutes or {}) do
		if not EG.warned[minutes] and left <= minutes * 60 and left > 0 then
			EG.warned[minutes] = true
			D.messageAll("The campaign restarts from turn zero in " .. minutes .. " min.", 30)
		end
	end
	if left > 0 then
		return true
	end
	EG.reset()
	return false
end

function EG.reset()
	EG.done = true
	local side = S.won.side
	local kept = RC.persist.resetAfterWin(side)
	D.log("endgame: the campaign restarts from turn zero" .. (kept and ("; the won campaign is kept as " .. kept) or " (no save folder)"))
	D.messageAll("The campaign restarts from turn zero now.", 30)
	local r = RC.restart
	if RC.config.restart.enabled and r.endAt then
		for _, minutes in ipairs(RC.config.restart.warnMinutes or {}) do
			r.warned[minutes] = true
		end
		r.endAt = D.now() -- the restart tick loads the mission again (or ends it)
	else
		endMission("the campaign was won and restarts from turn zero")
	end
end

-- At start: a win from before this mission start carries on counting down.
function EG.start()
	if S.won and RC.config.restart.resetOnWin then
		EG.announce(true)
		EG.schedule()
	end
end

function RC.statsLine()
	local w = RC.world.stats
	return string.format(
		"stats: air=%d/%d/%d aircraft=%d/%d lostAircraft=%d groups=%d statics=%d wrecks=%d units=%d adopted=%d spawnFailed=%d deaths=%d reconciled=%d scenery=%d saves=%d marks=%d errors=%d details=%d campaignH=%.1f luaKB=%d handlerErrors=%d spawnsRaised=%d",
		#RC.air.active, RC.air.stats.flights, RC.air.stats.finished,
		RC.air.aircraftUsed and RC.air.aircraftUsed("blue") or 0, RC.air.aircraftUsed and RC.air.aircraftUsed("red") or 0,
		RC.air.stats.lost,
		w.groups, w.statics, w.wrecks, w.units, w.adopted, w.failed, RC.events.deaths, w.reconciled,
		RC.events.scenery, RC.persist.saves, D.markCount, D.errorCount, D.detailCount, RC.persist.elapsed() / 3600,
		math.floor(collectgarbage("count")),
		RC.events.handlerErrors and RC.events.handlerErrors.total or 0,
		D.spawnRaised and (D.spawnRaised.groups + D.spawnRaised.statics) or 0)
end

-- The map's airfields that are no campaign base: neutral, for players to take
-- (S.addMapFields). Airfields with a runway only, no heliports.
function RC.addMapFields()
	if not RC.config.capture.neutralAirfields then
		return 0
	end
	local ok, airbases = pcall(world.getAirbases)
	local list = {}
	for _, airbase in ipairs(ok and type(airbases) == "table" and airbases or {}) do
		local okA, name, point, category, runways = pcall(function()
			local desc = airbase:getDesc()
			return airbase:getName(), airbase:getPoint(), desc and desc.category, airbase:getRunways()
		end)
		if okA and name and point and category == ((Airbase.Category or {}).AIRDROME or 0) and type(runways) == "table" and #runways > 0 then
			list[#list + 1] = { name = name, x = point.x, y = point.z }
		end
	end
	local n = S.addMapFields(list)
	if n > 0 then
		D.log("airbases: " .. n .. " airfields of the map are neutral and can be taken with CTLD troops or vehicles")
	end
	return n
end

function RC.start()
	D.log("RetroCampaign " .. RC.VERSION .. " starting")
	-- MOOSE's per-player "Settings" F10 menu: off. It cluttered the F10 menu and raised
	-- "attempt to index field '?'" (Moose_.lua MENU_INDEX:SetGroupMenu) when a player
	-- entered a dynamic slot (server log 2026-11-30). SETTINGS:SetPlayerMenuOff, :9462.
	if _SETTINGS and _SETTINGS.SetPlayerMenuOff then
		pcall(_SETTINGS.SetPlayerMenuOff, _SETTINGS)
	end
	local ok, reason = S.init(RetroCampaignData)
	if not ok then
		D.err("cannot start: " .. tostring(reason))
		return false
	end
	local meta = S.meta
	D.log(string.format("campaign '%s' on %s: %s (blue) vs %s (red), %d control points, %d objectives",
		tostring(meta.campaign), tostring(meta.theater), tostring(meta.factions.blue),
		tostring(meta.factions.red), #S.cpList, #S.objectiveList))

	D.try("neutral airfields", RC.addMapFields) -- before the save: some may have been taken
	D.try("persistence load", RC.persist.load)
	if S.clock.starts == 1 then
		D.try("transport stock", RC.logistics.stockTransport) -- a new campaign only
	end

	-- The converter's FOB pads checked against map buildings (reported, never moved:
	-- moving an editor FARP crashed every client that joined afterwards).
	D.try("campaign pads", RC.dress.fitCampaignPads)

	local problems = validate()
	if problems > 0 then
		D.err("validate: " .. problems .. " problem(s); features that need the missing objects are off")
	end

	D.try("stats", RC.stats.start) -- before events: players can spawn at once
	D.try("events", RC.events.start)
	D.try("airbase owners", setAirbaseOwners)
	D.try("draw", RC.draw.start)
	if RC.config.spawnWorld then
		D.try("world", RC.world.start, function()
			RC.draw.refresh()
			-- The air war and IADS need the world to exist (targets, SAM groups).
			D.try("air", RC.air.start)
			D.try("iads", RC.iads.start)
			D.try("gci", RC.gci.start) -- after the air defences: they give the radar picture
			D.try("logistics", RC.logistics.start)
			D.try("ground", RC.ground.start)
			D.try("convoy ops", RC.convoyOps.start)
			D.try("front line", RC.frontline.start)
			D.try("defense", RC.defense.start)
			D.try("mobile SAMs", RC.mobileSam.start) -- after the fronts and the air defences
			D.try("naval", RC.naval.start)
			D.try("shipping", RC.shipping.start)
			D.try("missiles", RC.missiles.start)
			D.try("ctld", RC.ctld.start)
			D.try("players", RC.players.start)
			D.try("support", RC.support.start) -- after players: adds to the Campaign menu
			D.try("jtac", RC.jtac.start)
			D.try("shop", RC.shop.start) -- after support and jtac: Request support uses both
			D.try("csar", RC.csar.start) -- after players: Campaign > Downed pilots
			D.try("menus", RC.players.finishMenus) -- Campaign > Ships, Map mark commands: last
			D.try("direction", RC.direction.start) -- after the fronts, for the main effort
			D.try("dress", RC.dress.start) -- after everything that fights
			D.try("parked", RC.parked.start) -- after the air war: squadrons and their bases
			D.log(RC.statsLine())
		end)
	end
	if RC.config.commander.enabled then
		for _, side in ipairs({ "blue", "red" }) do
			D.log(RC.personality.describe(side))
			local grounded = RC.commander.groundedLine(side)
			if grounded then
				D.warn(grounded)
			end
		end
		-- `turnPass`: a free pass decides stances freely (rc_commander).
		local function plan(side, turnPass)
			local started = os and os.clock and os.clock() or nil
			RC.commander.planMissions(side, turnPass)
			local took = started and string.format(" [%.0f ms]", (os.clock() - started) * 1000) or ""
			D.log(RC.commander.describe(side) .. took)
			if RC.air.ready then
				local n = RC.air.assign(side, RC.commander.packages[side])
				D.log("air: " .. n .. " " .. side .. " packages queued")
			end
		end
		-- First plan of this mission start (a free pass: stances decided afresh); then
		-- whenever something changed (requestPlan) or the top-up interval passed. There
		-- are no turns: every stances.freePassMinutes a replan is a free pass.
		local cfg = RC.config.commander
		local lastFree = {}
		for _, side in ipairs({ "blue", "red" }) do
			lastFree[side] = D.now()
			D.try("planning " .. side, plan, side, true)
		end
		-- Replans run in slices so no single frame carries a whole planning pass.
		local job = nil
		local function replan(side)
			local free = D.now() - (lastFree[side] or 0) >= (cfg.stances.freePassMinutes or 60) * 60
			if free then
				lastFree[side] = D.now()
			end
			job = RC.commander.beginPlan(side, free)
			RC.commander.slicing = true
			local planned = job
			local spent = 0
			D.every("commander slice", cfg.sliceSeconds, function()
				local started = os and os.clock and os.clock() or nil
				local okStep, done = pcall(RC.commander.stepPlan, planned, cfg.sliceBudgetMs / 1000)
				spent = spent + (started and (os.clock() - started) or 0)
				if not okStep then
					-- Dec 1 review: an error here used to repeat at every slice and kept
					-- `job` set, so neither side planned again. The pass is dropped and
					-- the side asks for a new one.
					D.err("planning " .. side .. " (slice): " .. tostring(done) .. "; this pass is dropped")
					if job == planned then
						job = nil
						RC.commander.slicing = false
					end
					RC.commander.lastPlanAt[side] = D.now()
					RC.commander.requestPlan(side)
					return false
				end
				if not done then
					return true
				end
				RC.commander.finishPlan(planned)
				D.log(string.format("%s [%.0f ms in %d slices]", RC.commander.describe(side), spent * 1000, planned.slices))
				if RC.air.ready then
					local n = RC.air.assign(side, RC.commander.packages[side])
					D.log("air: " .. n .. " " .. side .. " packages queued")
				end
				if job == planned then
					job = nil
					RC.commander.slicing = false
				end
				return false
			end, cfg.sliceSeconds)
		end
		D.every("commander", cfg.replanCheckSeconds, function()
			D.try("air watch", RC.commander.watchTick) -- player pressure, CAP on demand (time-gated)
			if job then
				return -- one planning pass at a time
			end
			local now = D.now()
			for _, side in ipairs({ "blue", "red" }) do
				local since = now - RC.commander.lastPlanAt[side]
				-- A base just lost or taken (counter-attack) replans within a minute.
				local soon = RC.commander.urgent[side] and since >= cfg.counterattack.replanSeconds
				if not job and (soon or (RC.commander.needsPlan[side] and since >= cfg.minReplanSeconds)
					or since >= cfg.topUpSeconds) then
					D.try("replanning " .. side, replan, side)
				end
			end
		end)
	end
	D.try("economy", RC.economy.start)
	D.try("persistence start", RC.persist.start)
	D.try("endgame", RC.endgame.start)
	if RC.config.restart.enabled then
		local cfg = RC.config.restart
		RC.restart.endAt = cfg.hours * 3600
		local file = cfg.reload and RC.missionFile()
		D.log(string.format("restart: this mission %s after %.1f h; the campaign continues from the save",
			file and ("loads again (" .. file .. ")") or "ends", cfg.hours))
		D.every("restart", 20, RC.restartTick)
	end
	-- The test mission's checks and stand-in players (rc_selftest; off in normal missions).
	D.try("selftest", RC.selftest.start)
	-- One stats line every 30 minutes (the balance line is rc_economy's, every hour).
	D.every("stats", 1800, function()
		D.log(RC.statsLine())
		D.log("air losses by killer: " .. RC.air.lossSummary())
		D.log(RC.defense.describe())
		D.log(RC.iads.describeNetwork())
		D.log(RC.gci.summary())
		D.log("world: " .. RC.world.cullSummary())
		if RC.parked and RC.config.parked.enabled then
			D.log(RC.parked.describe())
		end
		D.log("timers (avg/max), " .. D.timingWindow())
		if RC.ground.stepSummary then
			D.log("ground steps (avg/max), last 30 min: " .. RC.ground.stepSummary())
		end
		D.log(D.memoryLine())
	end)
	return true
end

local ok, message = pcall(RC.start)
if not ok then
	env.error("[RC] start failed: " .. tostring(message))
end
