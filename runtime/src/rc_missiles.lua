-- rc_missiles: long-range missile sites (Retribution's MISSILE sites: Scud-B, and the
-- Iskander, CJ-10, ATACMS, Shahed and V-1 launchers of mods and old factions).
--
-- Retribution gives every missile site a fire task at a target in range each turn
-- (generate_fire_tasks_for_missile_sites, missiongenerator/frontlineconflict...).
-- A live server cannot do that: Dust To Dust has 18 Scud sites with 54 launchers.
-- Owner: "let them use it sparingly as to not cause lag". So each side fires at
-- most one salvo every missiles.intervalSeconds (with some jitter), from one site,
-- at one target: an enemy building with something left standing (highest value
-- first, one of the best few at random), else an enemy airfield, between minRange
-- and the launcher's range. A site that is culled (asleep) is woken for the launch
-- and kept awake for pinSeconds (a Scud takes minutes to set up and fire), then the
-- world may put it to sleep again. Each launch costs the site's base ammoPerLaunch
-- tonnes of ammunition (rc_logistics), and is not made without it.
--
-- Raw API: Group.getByName, controller:pushTask FireAtPoint (as rc_ground's
-- artillery). Cost: one pass over the side's missile sites every checkSeconds, run
-- from the ground live tick (no timer of its own).

RC.missiles = {}
local M = RC.missiles
local D = RC.dcs
local S = RC.state
local T = RC.theater

M.next = {} -- side -> earliest time of its next launch
M.pins = {} -- objective id -> keep it spawned until this time (rc_world culling)
M.pending = {} -- { at, objective, aim, target } launches waiting for a woken site
M.stats = { launches = 0, noTarget = 0, noAmmo = 0 }

local function cfg()
	return RC.config.missiles
end

-- Range (m) of a long-range launcher type, or nil for anything else in the site
-- (its air defence, trucks).
function M.rangeOf(unit)
	local c = cfg()
	local r = c.ranges[unit.type]
	if r then
		return r
	end
	local text = (unit.variant or "") .. " " .. (unit.type or "")
	for _, pattern in ipairs(c.patterns) do
		if string.find(text, pattern) then
			return c.defaultRange
		end
	end
	return nil
end

-- The site's living launcher group: group, longest range (m), launchers alive.
local function launchers(objective)
	local best, bestRange, alive = nil, 0, 0
	for _, group in ipairs(objective.groups) do
		for _, unit in ipairs(group.units) do
			if unit.alive and unit.kind == "vehicle" then
				local r = M.rangeOf(unit)
				if r then
					alive = alive + 1
					if r > bestRange then
						best, bestRange = group, r
					end
				end
			end
		end
	end
	return best, bestRange, alive
end
M.launchers = launchers

function M.sitesOf(side)
	local out = {}
	for _, objective in ipairs(S.objectiveList) do
		if objective.owner == side and (objective.kind == "missile" or objective.category == "missile") then
			local group, range = launchers(objective)
			if group then
				out[#out + 1] = { objective = objective, group = group, range = range }
			end
		end
	end
	return out
end

-- Targets of `side` within reach of `site`: { pos, name, value }, best first.
local function targetsFor(side, site)
	local c = cfg()
	local enemy = T.enemy(side)
	local out = {}
	local function consider(pos, name, value)
		local d = T.distance(site.objective.pos, pos)
		if d >= c.minRange and d <= site.range then
			out[#out + 1] = { pos = pos, name = name, value = value or 0, d = d }
		end
	end
	for _, objective in ipairs(S.objectiveList) do
		if objective.owner == enemy and objective.kind == "building" and objective.pos and (S.unitCounts(objective)) > 0 then
			consider(objective.pos, objective.name, (objective.value or 0) + 1000)
		end
	end
	if #out == 0 then
		for _, cp in ipairs(T.cpsOf(enemy)) do
			if cp.type == "airbase" then
				consider(cp.pos, cp.name, 0)
			end
		end
	end
	table.sort(out, function(a, b)
		if a.value ~= b.value then
			return a.value > b.value
		end
		return a.d < b.d
	end)
	return out
end
M.targetsFor = targetsFor

local function fire(job)
	local ok, group = pcall(Group.getByName, job.group.name)
	if not (ok and group and group:isExist()) then
		D.warn("missiles: " .. job.objective.name .. " is not in DCS; no launch")
		return false
	end
	local controller = group:getController()
	local c = cfg()
	local sent = D.try("missile launch", controller.pushTask, controller, {
		id = "FireAtPoint",
		params = { point = { x = job.aim.x, y = job.aim.y }, radius = c.radius, expendQty = c.salvo, expendQtyEnabled = true },
	})
	if sent and RC.world.noteJunk then
		RC.world.noteJunk(job.aim)
	end
	return sent
end

-- One side's turn: at most one launch.
function M.sideTick(side, now)
	local c = cfg()
	if now < (M.next[side] or 0) then
		return false
	end
	local sites = M.sitesOf(side)
	if #sites == 0 then
		M.next[side] = now + c.intervalSeconds
		return false
	end
	-- The site with the best target; among equals the one with more launchers left.
	local best = nil
	for _, site in ipairs(sites) do
		local targets = targetsFor(side, site)
		if #targets > 0 then
			local pick = targets[RC.ground.random(1, math.min(c.choice, #targets))]
			if not best or pick.value > best.target.value then
				best = { site = site, target = pick }
			end
		end
	end
	local jitter = c.intervalSeconds * c.jitter
	M.next[side] = now + c.intervalSeconds + RC.ground.random() * 2 * jitter - jitter
	if not best then
		M.stats.noTarget = M.stats.noTarget + 1
		return false
	end
	local objective = best.site.objective
	local cp = S.cps[objective.cp]
	if RC.logistics.enabled() and cp and not RC.logistics.consume(cp, 0, c.ammoPerLaunch) then
		M.stats.noAmmo = M.stats.noAmmo + 1
		D.log(string.format("missiles: %s has no ammunition for a launch from %s", cp.name, objective.name))
		return false
	end
	local spread = c.aimSpread
	local aim = { x = best.target.pos.x + RC.ground.random(-spread, spread), y = best.target.pos.y + RC.ground.random(-spread, spread) }
	M.pins[objective.id] = now + c.pinSeconds
	local job = { objective = objective, group = best.site.group, aim = aim, target = best.target }
	if objective.virtual then
		RC.world.wake(objective, true)
		job.at = now + c.wakeSeconds
		M.pending[#M.pending + 1] = job
	elseif not fire(job) then
		return false
	end
	M.stats.launches = M.stats.launches + 1
	D.detail(string.format("missiles: %s launches from %s at %s (%.0f km)%s; next %s launch in %d min",
		side, objective.name, best.target.name, best.target.d / 1000, job.at and " (site woken first)" or "",
		side, math.floor((M.next[side] - now) / 60 + 0.5)))
	return true
end

M.nextCheck = 0

-- From the ground live tick (no timer of its own), every checkSeconds.
function M.tick()
	local c = cfg()
	local now = D.now()
	if not (M.started and c and c.enabled) or now < M.nextCheck then
		return
	end
	M.nextCheck = now + c.checkSeconds
	local keep = {}
	for _, job in ipairs(M.pending) do
		if now >= job.at then
			D.try("missile launch", fire, job)
		else
			keep[#keep + 1] = job
		end
	end
	M.pending = keep
	for id, untilTime in pairs(M.pins) do
		if now >= untilTime then
			M.pins[id] = nil
		end
	end
	for _, side in ipairs({ "blue", "red" }) do
		M.sideTick(side, now)
	end
end

-- Sites the culling must keep spawned now (rc_world).
function M.pinned(out)
	local now = D.now()
	for id, untilTime in pairs(M.pins) do
		if now < untilTime then
			out[id] = true
		end
	end
	return out
end

function M.start()
	local c = cfg()
	if not (c and c.enabled) then
		return
	end
	local now = D.now()
	local counts = {}
	for _, side in ipairs({ "blue", "red" }) do
		local sites = M.sitesOf(side)
		local n = 0
		for _, site in ipairs(sites) do
			local _, _, alive = launchers(site.objective)
			n = n + alive
		end
		counts[#counts + 1] = string.format("%s %d sites (%d launchers)", side, #sites, n)
		-- The first launch comes after a first interval, not at mission start.
		M.next[side] = now + c.firstDelaySeconds + RC.ground.random() * c.intervalSeconds * c.jitter
	end
	D.log("missiles: " .. table.concat(counts, ", ") .. string.format("; at most one salvo per side every %d min",
		math.floor(c.intervalSeconds / 60 + 0.5)))
	M.started = true
end
