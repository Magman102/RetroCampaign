-- rc_frontfocus: every front stays in DCS, and the fighting follows the players.
-- Owner, 2026-12-01: "instead of simulating the other front make them have less units
-- but never 0 ... i don't want players to notice them spawning in and out all the time
-- so i'd say even the fronts out in the beginning but by using the reinforcements try
-- to inflate a front where the players are playing without making it impossible to
-- push through, maybe spreading the front or combining when they are close enough";
-- "have them do flanking maneuvers after spreading and try to not completely pass
-- enemy units"; "merging two fronts into a very wide one".
--
-- * QUIET front (no player within hotNm of its line or its groups): a thin line, the
--   same on both sides: thinGroups line groups of up to thinUnits a side (plus its
--   battery, as before). Never empty while the base has line vehicles.
-- * HOT front: its line caps come from the unit budget (below), the same for both
--   sides, and neither side gets more than evenMargin groups over the other's line, so
--   the fight stays even and the players are what tips it. Reinforcements
--   come hotReinforceFactor times as often, and drive up from the base or the forward
--   motorpool into the empty places of the line.
-- * Nothing appears or vanishes in sight: a group does not spawn within hideNm of a
--   player (it waits, or a reinforcement drives up instead), and a group sent home
--   only leaves DCS at its base while no player is within hideNm of it.
-- * COOLING: coolSeconds after nobody was within coolNm, the line groups over
--   thinGroups (and the momentum surge), reinforcements on the way included, drive
--   back to their base, one per side per check, the outermost first.
-- * SPREADING: a fuller line is a wider line (ground.groupSpacing per slot); the groups
--   move sideways into their places as the line fills.
-- * JOINED fronts: two front lines within joinNm of each other, side by side, become
--   one very wide line: each spreads toward the other up to the midpoint, and a player
--   near one heats both.
-- * FLANKING: on a hot front with an attacking stance and at least flank.minGroups line
--   groups, the outermost group at each end swings out past the end of the enemy line
--   and turns in on its flank. It stops level with the enemy's outermost group, never
--   behind it.
-- * The unit budget (owner: 700 to 1200, "prioritizing sam's then the frontlines
--   then objectives"): live campaign ground units. Air defence sites and the ground
--   groups off the hot fronts come first; the sides of the hot fronts
--   share what they leave, up to budget.liveMaxGroupsPerSide x liveMaxUnitsPerGroup
--   and never under today's caps; the other objectives get the rest (rc_world's
--   culling, FF.objectiveRoom). It follows the server's frame rate and is saved
--   (S.frontBudget, with the start it was learned from).
-- * More culling: air defence sites at a quiet front are at their core (rc_world).
-- * MAIN FRONT (owner 2026-12-02: "the fronts are very thin at the start and units die
--   right after spawn, choose one front to be the main one at the start and give 1/3
--   the unit cap then let it spread out with the built system"; "let it cool down"):
--   one front is hot from the start, players or not, for mainFront.holdMinutes, then
--   cools like any front; while hot its sides share mainFront.share of the budget. It deploys and refills from that, not only from the bases' front-line
--   capacity, and its line spawns mainFront.startBack farther back and drives up. The
--   other hot fronts share what is left. Picked by strength or named in the config,
--   saved (S.mainFront), picked again when its front is gone.
--
-- Cost: every checkSeconds one pass over the fronts (tens) against the players and
-- the front groups (a few hundred); reroutes only when a layout or a flank changes.

RC.frontfocus = {}
local FF = RC.frontfocus
local D = RC.dcs
local S = RC.state
local T = RC.theater

local NM = 1852
local LINE_KINDS = { front = true, second = true, intercept = true, reinforce = true }
local ADVANCE = { AGGRESSIVE = true, ELIMINATION = true, BREAKTHROUGH = true }
local SIDE_KINDS = { front = true, reinforce = true, arty = true, infantry = true, intercept = true }

FF.fronts = {} -- pair key -> { a = cp id, b = cp id, hot = bool, coolSince = time }
FF.joins = {} -- pair key -> { pair keys of the fronts it is joined with }
FF.layouts = {} -- "cpId|enemyId" -> signature of the last spread
FF.players = nil -- player points of the last check
FF.stats = { heats = 0, cools = 0, sentHome = 0, flanks = 0, spreads = 0, held = 0 }

local function cfg()
	return RC.config.frontfocus or {}
end

function FF.enabled()
	return cfg().enabled == true and RC.config.ground.enabled ~= false
end

local function pairKey(cp, enemy)
	local a, b = tostring(cp.id), tostring(enemy.id)
	if a > b then
		a, b = b, a
	end
	return a .. "|" .. b
end
FF.pairKey = pairKey

local function offset(pos, heading, forward, right)
	return {
		x = pos.x + math.cos(heading) * forward - math.sin(heading) * right,
		y = pos.y + math.sin(heading) * forward + math.cos(heading) * right,
	}
end

-- (forward, right) of `p` in the frame of a line point facing `heading`.
local function toFrame(line, heading, p)
	local dx, dy = p.x - line.x, p.y - line.y
	return math.cos(heading) * dx + math.sin(heading) * dy, -math.sin(heading) * dx + math.cos(heading) * dy
end
FF.toFrame = toFrame

---------------------------------------------------------------------------
-- Where things are
---------------------------------------------------------------------------

-- Players of both sides: their point and, flying, where they will be leadSeconds ahead.
function FF.playerPoints()
	local out = {}
	if not coalition.getPlayers then
		return out
	end
	local lead = cfg().leadSeconds or 0
	for _, side in ipairs({ coalition.side.BLUE, coalition.side.RED }) do
		local ok, players = pcall(coalition.getPlayers, side)
		if ok and type(players) == "table" then
			for _, unit in ipairs(players) do
				local okP, p = pcall(unit.getPoint, unit)
				if okP and p then
					out[#out + 1] = { x = p.x, y = p.z }
					local okV, v = false, nil
					if lead > 0 and unit.getVelocity then
						okV, v = pcall(unit.getVelocity, unit)
					end
					if okV and type(v) == "table" and type(v.x) == "number" and type(v.z) == "number"
						and v.x * v.x + v.z * v.z > 900 then -- (over 30 m/s: flying)
						out[#out + 1] = { x = p.x + v.x * lead, y = p.z + v.z * lead, lead = true }
					end
				end
			end
		end
	end
	return out
end

-- Is a player (where they are now, not where they will be) within hideNm of `p`, or
-- within `metres` of it (a group leaving its base may be seen from farther off)?
function FF.seen(p, metres)
	if not FF.enabled() or not p then
		return false
	end
	local players = FF.players or FF.playerPoints()
	local r = metres or (cfg().hideNm or 6) * NM
	for _, pp in ipairs(players) do
		if not pp.lead then
			local dx, dy = pp.x - p.x, pp.y - p.y
			if dx * dx + dy * dy <= r * r then
				return true
			end
		end
	end
	return false
end

-- Group names of one front (both sides).
local function frontGroups(cp, enemy)
	local out = {}
	for name, record in pairs(RC.ground.groups) do
		if SIDE_KINDS[record.kind] and ((record.cp == cp.id and record.enemy == enemy.id)
			or (record.cp == enemy.id and record.enemy == cp.id)) then
			out[#out + 1] = name
		end
	end
	table.sort(out)
	return out
end
FF.frontGroups = frontGroups

-- Line groups (kind "front") of one side, without the flankers unless `withFlank`.
local function sideLine(cp, enemy, withFlank)
	local out = {}
	for name, record in pairs(RC.ground.groups) do
		if record.kind == "front" and record.cp == cp.id and record.enemy == enemy.id
			and (withFlank or not record.flank) then
			out[#out + 1] = name
		end
	end
	table.sort(out)
	return out
end
FF.sideLine = sideLine

-- Nearest player point to a front: its line, and every group of it.
local function nearestPlayer(cp, enemy, players)
	if #players == 0 then
		return math.huge
	end
	local points = { (RC.ground.linePosition(cp, enemy)) }
	for _, name in ipairs(frontGroups(cp, enemy)) do
		local p = RC.ground.groupPosition(name)
		if p then
			points[#points + 1] = p
		end
	end
	local best = math.huge
	for _, pp in ipairs(players) do
		for _, p in ipairs(points) do
			local dx, dy = pp.x - p.x, pp.y - p.y
			local d = dx * dx + dy * dy
			if d < best then
				best = d
			end
		end
	end
	return math.sqrt(best)
end

-- Every current front once: { cp, enemy } with cp the blue side where there is one.
local function eachFront()
	local out, seen = {}, {}
	for _, cp in ipairs(S.cpList) do
		if cp.owner ~= "neutral" then
			for _, enemy in ipairs(T.frontEnemies(cp)) do
				local key = pairKey(cp, enemy)
				if not seen[key] then
					seen[key] = true
					out[#out + 1] = { cp = cp, enemy = enemy, key = key }
				end
			end
		end
	end
	return out
end
FF.eachFront = eachFront

---------------------------------------------------------------------------
-- The main front (owner 2026-12-02): one front is hot from the start and holds a
-- share of the unit budget, so the war opens with one real fight instead of thin
-- lines everywhere that die as they spawn. The rest is the system above.
---------------------------------------------------------------------------

FF.main = nil -- pair key of the main front
FF.mainDone = false -- (reselect = false and the main front is gone: none any more)

local function mcfg()
	return cfg().mainFront or {}
end

function FF.mainOn()
	return FF.enabled() and mcfg().enabled ~= false
end

local function named(cp, wanted)
	return cp and type(wanted) == "string" and string.lower(cp.name or "") == string.lower(wanted)
end

-- The main front among `fronts`: the one config.bases names, else the one where the
-- weaker side has the most line vehicles (then the most together, then by key).
function FF.pickMain(fronts, byStrength)
	local want = not byStrength and mcfg().bases or nil
	if type(want) == "string" then
		want = { want }
	end
	local best, bestA, bestB
	for _, front in ipairs(fronts) do
		local cp, enemy = front.cp, front.enemy
		local ok = cp.src.canDeployGroundUnits and enemy.src.canDeployGroundUnits
		if ok and type(want) == "table" and #want > 0 then
			if #want >= 2 then
				ok = (named(cp, want[1]) and named(enemy, want[2])) or (named(cp, want[2]) and named(enemy, want[1]))
			else
				ok = named(cp, want[1]) or named(enemy, want[1])
			end
		end
		if ok then
			local x, y = T.lineArmor(cp), T.lineArmor(enemy)
			local a, b = math.min(x, y), x + y
			if not best or a > bestA or (a == bestA and (b > bestB or (b == bestB and front.key < best.key))) then
				best, bestA, bestB = front, a, b
			end
		end
	end
	if not best and type(want) == "table" and #want > 0 then
		D.warn("frontfocus: no front between the main front's bases " .. table.concat(want, " / ")
			.. " (names as on the F10 map): the main front is picked by strength")
		best = FF.pickMain(fronts, true)
	end
	return best
end

-- The main front's pair key, picked (or taken from the save) the first time it is
-- asked for and again when its front is gone. Once per mission second at most.
function FF.mainKey()
	if not FF.mainOn() then
		return nil
	end
	local now = D.now()
	if FF.mainAt == now then
		return FF.main
	end
	FF.mainAt = now
	local fronts = eachFront()
	local byKey = {}
	for _, front in ipairs(fronts) do
		byKey[front.key] = front
	end
	if FF.main and byKey[FF.main] then
		return FF.main
	end
	if FF.main then
		local old = FF.fronts[FF.main]
		if old then
			old.main = nil
		end
		D.log("frontfocus: the main front is gone" .. (mcfg().reselect == false and "; no main front from now on" or ""))
		FF.main, FF.budget.cache = nil, nil
		if mcfg().reselect == false then
			FF.mainDone, S.mainFront = true, nil
		end
	end
	if FF.mainDone then
		return nil
	end
	local want = mcfg().bases
	local saved = (want == nil) and S.mainFront and byKey[S.mainFront]
	local pick = saved or FF.pickMain(fronts)
	if not pick then
		return nil
	end
	FF.main, S.mainFront, FF.budget.cache = pick.key, pick.key, nil
	FF.mainSince = now -- (it stays hot for holdMinutes from now, then cools like any front)
	local f = FF.fronts[pick.key]
	if f then
		if not f.hot then
			f.hot = true
			FF.stats.heats = FF.stats.heats + 1
		end
		f.coolSince, f.main = nil, true
	end
	D.log(string.format("frontfocus: main front %s / %s (%s; %d / %d line vehicles): hot with %.0f %% of the unit budget, for %d minutes at least",
		pick.cp.name, pick.enemy.name, saved and "kept from the save" or (want and "named in the config" or "both sides strongest there"),
		T.lineArmor(pick.cp), T.lineArmor(pick.enemy), 100 * (mcfg().share or 1 / 3), mcfg().holdMinutes or 30))
	return FF.main
end

function FF.isMain(cp, enemy)
	return cp ~= nil and enemy ~= nil and FF.mainKey() == pairKey(cp, enemy)
end

-- Is the main front still held hot (within holdMinutes of being picked)?
function FF.mainHeld()
	return FF.mainKey() ~= nil and D.now() - (FF.mainSince or -math.huge) < (mcfg().holdMinutes or 30) * 60
end

-- The main front while it is hot: it has its share of the budget (a quiet main front
-- is a thin front like any other).
local function mainHot(cp, enemy)
	if not (FF.enabled() and FF.isMain(cp, enemy)) then
		return false
	end
	local f = FF.fronts[pairKey(cp, enemy)]
	return f ~= nil and f.hot == true
end

-- Is this front quiet (thin)? A front not seen before is judged at once (the start:
-- no players yet, so every front but the main front starts thin and even).
function FF.isQuiet(cp, enemy)
	if not FF.enabled() or not cp or not enemy then
		return false
	end
	local key = pairKey(cp, enemy)
	local main = FF.mainKey() == key
	local f = FF.fronts[key]
	if not f then
		local hot = main or nearestPlayer(cp, enemy, FF.players or FF.playerPoints()) <= (cfg().hotNm or 40) * NM
		f = { a = cp.id, b = enemy.id, hot = hot, main = main or nil }
		FF.fronts[key] = f
	end
	return not f.hot
end

function FF.isHot(cp, enemy)
	return FF.enabled() and not FF.isQuiet(cp, enemy)
end

---------------------------------------------------------------------------
-- The unit budget
---------------------------------------------------------------------------

-- units: the cap now. ceiling / ceilingUntil: a cap the server could not carry, not tried
-- again before then. level: "ok", "tight" or "slow" (FF.load). raised: the cap and the
-- frame time before the last raise. slowSeen: readings in a row over lowerMs.
FF.budget = { units = nil, adjustedAt = nil, cache = nil, level = "ok", slowSeen = 0 }

local function bcfg()
	return cfg().budget or {}
end

function FF.budgetOn()
	return FF.enabled() and bcfg().enabled ~= false
end

function FF.budgetUnits()
	if not FF.budgetOn() then
		return nil
	end
	local b = bcfg()
	if not FF.budget.units then
		local start = b.liveUnits or 900
		local saved = S.frontBudget
		if saved and S.frontBudgetStart ~= start then
			-- (learned from another start, or before starts were saved: begin at the new one)
			D.log(string.format("frontfocus: the unit budget starts at %d again (the saved %d was learned from a start of %s)",
				start, saved, tostring(S.frontBudgetStart or "an older setting")))
			saved, S.frontBudget, S.frontBudgetStart = nil, nil, nil
		elseif saved and saved > start then
			-- (every mission starts at liveUnits and climbs from there: the start-up is
			-- the heaviest time; a cap lowered below it is kept)
			saved, S.frontBudget, S.frontBudgetStart = nil, nil, nil
		end
		FF.budget.units = math.max(b.minUnits or 0, math.min(b.maxUnits or math.huge, saved or start))
	end
	return FF.budget.units
end

-- Ahead of the hot fronts in the budget: air defence sites (SAMs and their radars).
-- Ships and buildings are objectives: never culled, they count with the others, after
-- the hot fronts (statics cost next to nothing).
local function first(objective)
	return objective.kind == "sam" or objective.kind == "ewr"
end

-- Live campaign ground units: (ahead of the hot fronts, the hot fronts' line groups,
-- the other objectives the culling left in DCS, the ground groups off the hot fronts).
-- The first count includes the fourth.
function FF.liveUnits()
	local ahead, fronts, behind, ground = 0, 0, 0, 0
	for _, objective in ipairs(S.objectiveList or {}) do -- (what the culling left in DCS)
		local n = 0
		for _, group in ipairs(objective.groups or {}) do
			-- (a group at rest costs next to nothing: rc_rest)
			if (group.spawned or group.logSpawned) and not (RC.rest and RC.rest.isResting(group.name)) then
				for _, unit in ipairs(group.units) do
					if unit.alive and unit.kind ~= "static" and S.partSpawned(group, unit)
						and not (unit.logistics and group.logSpawned and RC.rest and RC.rest.isResting(RC.world.logName(group))) then
						n = n + 1
					end
				end
			end
		end
		if first(objective) then
			ahead = ahead + n
		else
			behind = behind + n
		end
	end
	for _, record in pairs(RC.ground.groups) do
		local n = 0
		for _ in pairs(record.units or {}) do
			n = n + 1
		end
		local cp, enemy = record.cp and S.cps[record.cp], record.enemy and S.cps[record.enemy]
		local f = cp and enemy and FF.fronts[pairKey(cp, enemy)]
		if LINE_KINDS[record.kind] and f and f.hot then
			fronts = fronts + n
		else
			ground = ground + n
		end
	end
	return ahead + ground, fronts, behind, ground
end

-- Units the budget leaves for the objectives the culling keeps (air defence sites,
-- ships and buildings included: rc_world counts them first): the budget less the ground
-- groups and the hot fronts. `planned`: the lines count at least their caps (the first
-- culling pass, before they have deployed). nil: no budget.
function FF.objectiveRoom(planned)
	local units = FF.budgetUnits()
	if not units then
		return nil
	end
	local _, fronts, _, ground = FF.liveUnits()
	local claim = ground + fronts
	if planned then
		local caps = 0
		for _, f in pairs(FF.fronts) do
			local cp, enemy = S.cps[f.a], S.cps[f.b]
			if cp and enemy then
				local g1, u1 = FF.caps(cp, enemy)
				local g2, u2 = FF.caps(enemy, cp)
				caps = caps + (g1 or 0) * (u1 or 0) + (g2 or 0) * (u2 or 0)
			end
		end
		claim = math.max(claim, caps)
	end
	return math.max(0, units - claim)
end

-- Line groups per side and vehicles per group for a hot front, from the budget (the
-- fixed caps when the budget is off).
function FF.hotCaps(cp, enemy)
	local g = RC.config.ground
	local minG, minU = g.maxGroupsPerSidePerFront, g.maxUnitsPerGroup
	local units = FF.budgetUnits()
	if not units then
		return minG, minU
	end
	local now = D.now()
	local mainKey = FF.mainKey()
	local c = FF.budget.cache
	if not (c and c.at == now) then
		local other = FF.liveUnits()
		local hot = 0
		for key, f in pairs(FF.fronts) do
			if f.hot and key ~= mainKey then
				hot = hot + 1
			end
		end
		c = { at = now, other = other, hot = hot }
		FF.budget.cache = c
	end
	local b = bcfg()
	local maxG = math.max(minG, b.liveMaxGroupsPerSide or 12)
	local maxU = math.max(minU, b.liveMaxUnitsPerGroup or 6)
	-- The main front's share of the budget (both sides together) is kept for it; the
	-- other hot fronts share what is left.
	local mainF = mainKey and FF.fronts[mainKey]
	local reserve = (mainF and mainF.hot) and math.floor(units * math.max(0, math.min(1, mcfg().share or 1 / 3))) or 0
	local perSide
	if mainKey and cp and enemy and pairKey(cp, enemy) == mainKey then
		maxG = math.max(minG, mcfg().maxGroupsPerSide or 18)
		maxU = math.max(minU, mcfg().maxUnitsPerGroup or maxU)
		reserve = math.floor(units * math.max(0, math.min(1, mcfg().share or 1 / 3))) -- (heating now, or hot)
		perSide = math.max(0, math.min(reserve, units - c.other)) / 2 -- (within the budget)
	else
		local n = c.hot
		local f = cp and enemy and FF.fronts[pairKey(cp, enemy)]
		if not f or not f.hot then
			n = n + 1 -- (a front heating now)
		end
		perSide = math.max(0, units - c.other - reserve) / (2 * math.max(1, n))
	end
	local groups = math.max(minG, math.min(maxG, math.floor(perSide / minU)))
	local size = math.max(minU, math.min(maxU, math.floor(perSide / groups)))
	return groups, size
end

-- Vehicles a side may deploy or refill on one front: its share of the base's
-- deployable (rc_ground), or on the main front what its caps hold, if more.
function FF.lineBudget(cp, enemy, share)
	share = share or 0
	if not mainHot(cp, enemy) then
		return share
	end
	local groups, units = FF.hotCaps(cp, enemy)
	return math.max(share, groups * units)
end

-- Metres farther back a line group of this front spawns at a deploy (the main front
-- drives up into its places), 0 elsewhere.
function FF.startBack(cp, enemy)
	if not mainHot(cp, enemy) then
		return 0
	end
	return math.max(0, mcfg().startBack or 0)
end

-- rc_ground's caps: thin and even on a quiet front, the budget's on a hot one.
function FF.caps(cp, enemy)
	if not FF.enabled() then
		return nil
	end
	if FF.isQuiet(cp, enemy) then
		local g = RC.config.ground
		return math.max(1, cfg().thinGroups or 2), math.max(1, math.min(cfg().thinUnits or 4, g.maxUnitsPerGroup))
	end
	-- Even: a side never gets more than evenMargin groups over the other side's line
	-- (and reinforcements on the way), so a short enemy is not met by a wall and a
	-- short friendly side does not face one. Both grow together.
	local groups, units = FF.hotCaps(cp, enemy)
	local margin = cfg().evenMargin
	if margin and not RC.ground.deploying then -- (a deploy gives both sides the same caps)
		local theirs = 0
		for _, record in pairs(RC.ground.groups) do
			if (record.kind == "front" or record.kind == "reinforce" or record.kind == "second") and record.cp == enemy.id and record.enemy == cp.id then
				theirs = theirs + 1
			end
		end
		local extra = RC.balance and RC.balance.extraGroups(cp.owner) or 0
		groups = math.max(math.max(1, cfg().thinGroups or 2), math.min(groups, theirs + margin) + extra)
	end
	return groups, units
end

---------------------------------------------------------------------------
-- The server's frame time, from DCS's own real clock (owner, 2026-12-23: the runtime
-- script alone, no hook, no files, no server edits)
---------------------------------------------------------------------------

-- Real time in seconds, or nil and why. timer.getTime is mission time and os is taken out
-- of missions, but DCS's control API has DCS.getRealTime, and net.dostring_in (which the
-- scheduled restart uses too) can ask the "gui" state for it. DCS's autoexec.cfg can close
-- that way (net.allow_dostring_in); os.clock is used where a server leaves os in.
function FF.realTime()
	local why = "net.dostring_in is not there"
	if net and net.dostring_in then
		local ok, a, b = pcall(net.dostring_in, "gui", "return tostring(DCS.getRealTime())")
		local t = ok and (tonumber(a) or tonumber(b)) -- (result, success; the order changed between versions)
		if t then
			return t
		end
		why = tostring(a) .. ", " .. tostring(b)
	end
	if os and os.clock then
		return os.clock()
	end
	return nil, why
end

-- The server's frames, seen from inside. A frame simulates its mission time in one go; then
-- come the rest of the frame (network, waiting, on a host the picture) and the next one. In a
-- chain of calls a few ms of mission time apart the real clock goes a little from call to call
-- and then 8 to 15 ms at once: a gap, the end of a frame. The real time from gap to gap is the
-- frame. On the owner's dedicated server that gave 34 fps over the five minutes where
-- DKS-Telemetry had 35.1, and on his PC about what his fps counter had (2026-12-28).
-- A full server has next to no gaps, or loses them among heavy pieces of work (his log of
-- 2026-12-23: counting jumps gave 80 "fps" where DKS-Telemetry measured 6, and the cap climbed
-- to 950). So gaps count only while they come evenly. Without them the lag tells it: a call is
-- late by a frame less half its rest, over a constant (`zero`) that the frames set while they
-- can be seen. It stays the same for hours on a server, which makes up for a freeze within
-- seconds. The looks for the lag lie between the chains: a chain slows the server, the lag
-- climbs by 25 ms while it runs, and measured there 35 fps read as 20.
-- (Until 2026-12-28 the lag was measured from the lowest one ever seen: one moment of mission
-- time running ahead made 100 fps read as 9 for the rest of the mission, and the AI held back.)
-- looks: { due, real - due }, chains: { due, FF.chainOf's }, of the last windowSeconds. recent:
-- the lags since the last chain. zero, rest: s. pace: the share of a frame that simulating takes. shown: s a frame. longest: ms.
-- readings: looks since the last change of the cap. reach: how long a chain is, s.
FF.clock = { looks = {}, chains = {}, readings = 0 }

function FF.newClock()
	FF.clock = { looks = {}, chains = {}, readings = 0 }
	return FF.clock
end

-- (sorts the list)
local function middle(list)
	table.sort(list)
	return list[math.max(1, math.ceil(#list / 2))]
end

local function keep(list, entry, seconds)
	list[#list + 1] = entry
	while list[1][1] < entry[1] - seconds do
		table.remove(list, 1)
	end
end

function FF.noteLook(c, due, real)
	local b = bcfg()
	local lag = real - due
	if c.lag and math.abs(lag - c.lag) > (b.pauseSeconds or 10) then
		c.looks, c.chains, c.recent, c.zero, c.maybe = {}, {}, nil, nil, nil -- (the mission was paused)
	end
	c.lag = lag
	c.recent = c.recent or {}
	c.recent[#c.recent + 1] = lag
	keep(c.looks, { due, lag }, b.windowSeconds or 30)
end

-- The gaps of a chain of calls `step` s of mission time apart, with their real times: frames
-- (real s from gap to gap), rests (s a gap is longer than the usual step), pace (real s per s
-- inside a frame).
function FF.chainOf(step, reals)
	local steps, sorted = {}, {}
	for i = 1, #reals - 1 do
		steps[i] = reals[i + 1] - reals[i]
		sorted[i] = steps[i]
	end
	local usual = middle(sorted)
	local o = { frames = {}, rests = {}, pace = usual / step }
	-- Short and long steps: the line lies a third of the way between the middle ones of both kinds.
	local line = usual + math.max(0.001, 0.15 * usual)
	for _ = 1, 4 do
		local long = {}
		for _, s in ipairs(steps) do
			if s > line then
				long[#long + 1] = s
			end
		end
		if not long[1] then
			return o
		end
		line = math.max(usual + math.max(0.001, 0.15 * usual), usual + (middle(long) - usual) / 3)
	end
	local last
	for i, s in ipairs(steps) do
		if s > line then
			o.rests[#o.rests + 1] = s - usual
			if last then
				o.frames[#o.frames + 1] = reals[i + 1] - reals[last + 1]
			end
			last = i
		end
	end
	return o
end

-- The frame time and the rest of a frame in seconds, from the gaps of some chains. Nil when they
-- do not come evenly: the ends of frames do, pieces of work come at any time. (On the owner's
-- server 96 % of the frames were within 40 % of the middle one, 77 % at worst.)
function FF.frameByGaps(chains, least)
	local frames, rests, seen = {}, {}, 0
	for _, chain in ipairs(chains) do
		if #chain.frames >= 3 then
			seen = seen + 1
			for _, f in ipairs(chain.frames) do
				frames[#frames + 1] = f
			end
			for _, r in ipairs(chain.rests) do
				rests[#rests + 1] = r
			end
		end
	end
	if #frames < least or 2 * seen < #chains then
		return nil
	end
	local mid, sum, even = middle(frames), 0, 0
	for _, f in ipairs(frames) do
		if f >= mid * 0.6 and f <= mid * 1.4 then
			sum, even = sum + f, even + 1
		end
	end
	if even < (bcfg().evenShare or 0.75) * #frames then
		return nil
	end
	local frame = sum / even
	return frame, math.min(middle(rests), frame)
end

function FF.noteChain(c, due, step, reals)
	if #reals < 21 then
		return
	end
	local o = FF.chainOf(step, reals)
	o[1] = due
	keep(c.chains, o, bcfg().windowSeconds or 30)
	-- `zero` from this chain's frames and the looks just before it, while all the chains agree on
	-- the frames (a dozen pieces of work can look even by chance): the mean of many, unless it has
	-- really moved, which two chains have to say.
	local lags = c.recent or {}
	c.recent = {}
	local all = FF.frameByGaps(c.chains, 12)
	local frame, rest = FF.frameByGaps({ o }, 5)
	if all and frame and math.abs(frame - all) < 0.3 * all and #lags >= 5 then
		local zero, near = middle(lags) - frame + rest / 2, math.max(0.01, frame / 2)
		c.rest = c.rest and c.rest + (rest - c.rest) / 4 or rest
		if c.zero and math.abs(zero - c.zero) < near then
			c.zero, c.maybe = c.zero + (zero - c.zero) / 4, nil
		elseif not c.zero or c.maybe and math.abs(zero - c.maybe) < near then
			c.zero, c.maybe = zero, nil
		else
			c.maybe = zero
		end
	end
	-- A dozen frames a chain. Without gaps to see: longer, and from the shortest again (the steps
	-- of a long chain are longer than a quick server's frames).
	if #o.frames >= 3 then
		local frames = {}
		for i, f in ipairs(o.frames) do
			frames[i] = f
		end
		c.reach = math.max(0.1, math.min(3, 12 * middle(frames)))
	else
		c.reach = (c.reach or 0.1) < 3 and math.min(3, (c.reach or 0.1) * 2) or 0.1
	end
end

-- Reads the chains and looks and judges the cap (every everySeconds). False: no reading.
function FF.readFrames(c)
	local b = bcfg()
	if #c.chains < (b.minChains or 4) or #c.looks < 20 then
		return false
	end
	local lags, paces = {}, {}
	for i, look in ipairs(c.looks) do
		lags[i] = look[2]
	end
	for i, chain in ipairs(c.chains) do
		paces[i] = chain.pace
	end
	local lag, pace = middle(lags), middle(paces)
	local frame, rest = FF.frameByGaps(c.chains, 12)
	c.byGaps = frame ~= nil
	if not frame and c.zero then
		rest = c.rest
		frame = lag - c.zero + rest / 2
		frame = frame >= 0.001 and frame or nil
	end
	c.pace = math.max(0, frame and rest and 1 - rest / frame or pace)
	-- (Full since before the first look, or since a pause: there may be nothing to measure
	-- from. Without a reserve it is tight, whatever the reading.)
	if not c.byGaps and pace >= (b.noReservePace or 0.8) then
		frame = math.max(frame or 0, (b.lowerMs or 30) / 1000)
		c.pace = math.max(c.pace, math.min(1, pace))
	end
	if not frame then
		return false
	end
	c.shown = frame
	-- (for FF.airRoom, over about a minute)
	c.load = c.load and c.load + (c.pace - c.load) / 3 or c.pace
	if rest and (not c.restSeen or frame * 1000 > (b.cappedMs or 17.5)) then
		c.restSeen = rest -- (at the server's own limit of 62 fps the rest is mostly waiting)
	end
	local flying, now = FF.flying(), D.now()
	c.others = c.others or {}
	keep(c.others, { now, c.load - FF.aircraftCost() * flying }, b.peakSeconds or 600)
	c.flying = flying
	c.longest = math.max(frame, c.zero and lags[#lags] - c.zero or 0) * 1000
	c.readings = c.readings + 1
	FF.judge()
	if now - (c.loggedAt or -math.huge) >= (b.logSeconds or 300) then
		c.loggedAt = now
		local room = FF.airRoom()
		D.log("frontfocus: server " .. FF.frameText() .. ", unit cap " .. tostring(FF.budgetUnits()) .. ", " .. FF.liveText()
			.. (room and string.format(", %d aircraft in the air, room for %.0f", c.flying, room) or ""))
	end
	return true
end

-- Frame time in seconds, nil before the second reading.
function FF.frameTime()
	return FF.clock.readings >= 2 and FF.clock.shown or nil
end

-- Starts the looks and chains (from FF.tick); they keep themselves going.
function FF.watchFrames()
	local b, c, now = bcfg(), FF.clock, D.now()
	-- (The start's spawning and road searches freeze DCS for half a minute: no reading then.)
	if b.adaptive == false or c.running or now < math.max(c.retryAt or 0, b.settleSeconds or 90) then
		return
	end
	local t, why = FF.realTime()
	if not t then
		c.retryAt = now + 600
		if not c.told then
			c.told = true
			D.log(string.format("frontfocus: no real clock (%s): the unit cap stays at %s", why, tostring(FF.budgetUnits())))
		end
		return
	end
	if not c.told then
		c.told = true
		for _ = 1, 50 do
			FF.realTime()
		end
		D.realClock = FF.realTime -- (the timer lines of rc_dcs measure with it)
		D.log(string.format("frontfocus: DCS's real clock works (%.3f ms a look): the unit cap follows the server's frames", ((FF.realTime() or t) - t) * 1000 / 51))
	end
	c.running = true
	local looked, chained, from, step, reals = now, now, nil, nil, nil
	timer.scheduleFunction(function(_, due)
		if FF.clock ~= c then
			return nil -- (another clock runs)
		end
		local ok, nextTime = pcall(function()
			local real = FF.realTime()
			if not real then
				return nil
			end
			if not reals and due - chained < (b.chainSeconds or 2.5) then
				FF.noteLook(c, due, real)
				if due - looked >= (b.everySeconds or 15) then
					looked = due
					FF.readFrames(c)
				end
				-- (not in step with the frames)
				return due + (b.lookSeconds or 0.25) * (0.8 + 0.4 * math.random())
			end
			if not reals then
				from, reals = due, {}
				step = math.max(0.001, (c.reach or 0.1) / 100)
			end
			reals[#reals + 1] = real
			if due - from < (c.reach or 0.1) then
				return due + step
			end
			FF.noteChain(c, from, step, reals)
			reals, chained = nil, due
			return due + (b.lookSeconds or 0.25)
		end)
		if ok and nextTime then
			return nextTime
		end
		c.running, c.retryAt = false, D.now() + 600
		if not ok then
			D.err("frontfocus clock: " .. tostring(nextTime))
		end
		return nil
	end, nil, now + 0.5)
end

function FF.frameText()
	local c = FF.clock
	if not c.shown then
		return "fps not read yet"
	end
	return string.format("%.0f fps, longest lag %.0f ms%s", 1 / math.max(c.shown, 0.001), c.longest or 0,
		c.pace and string.format(", %.0f %% busy", c.pace * 100) or "")
end

-- Aircraft and helicopters in the air, the players' too.
function FF.flying()
	local n = 0
	if coalition and coalition.getGroups then
		for side = 1, 2 do
			for _, category in ipairs({ Group.Category.AIRPLANE, Group.Category.HELICOPTER }) do
				local ok, groups = pcall(coalition.getGroups, side, category)
				for _, group in ipairs(ok and groups or {}) do
					local okU, units = pcall(function() return group:isExist() and group:getUnits() or {} end)
					for _, unit in ipairs(okU and units or {}) do
						-- (a late activated template that has not come yet reads as in the air too: the
						-- playtest of 2026-12-30 had "94 aircraft in the air" with about 16)
						local okA, up = pcall(function() return unit:inAir() and not (unit.isActive and not unit:isActive()) end)
						n = n + (okA and up and 1 or 0)
					end
				end
			end
		end
	end
	return n
end

-- What an aircraft in the air takes of the server's time: more with more ground units awake,
-- since they all look for each other.
function FF.aircraftCost()
	local b = bcfg()
	if (b.loadPerWatch or 0) <= 0 then
		return b.loadPerAircraft or 0.03
	end
	local ahead, fronts, behind = FF.liveUnits()
	return math.max(0.008, math.min(b.loadPerAircraft or 0.03, b.loadPerWatch * (ahead + fronts + behind)))
end

-- How many more AI aircraft the server has time for (negative: too many already), nil
-- before a reading. What is up is never called back, and it costs most once it is over the
-- front, so it has to be known before the launch: LAG_TEST_3 on the owner's server
-- (2026-12-28, 700 ground units) had 55 fps with none in the air, 35 with 7 and 14 with 15.
-- All the rest of the load (ground units, shooting) is taken as high as it was lately.
function FF.airRoom()
	local b, c = bcfg(), FF.clock
	if not FF.budgetOn() or b.adaptive == false or not c.load or not (c.others and c.others[1]) then
		return nil
	end
	local others = {}
	for i, o in ipairs(c.others) do
		others[i] = o[2]
	end
	local newest = others[#others]
	table.sort(others)
	local high = math.max(newest, others[math.max(1, math.floor(#others * (1 - (b.peakShare or 0.2))))])
	local start = (b.startReserve or 0) * math.max(0, 1 - D.now() / ((b.startMinutes or 15) * 60))
	local full = math.max(0.3, math.min(0.85, 1 - (c.restSeen or 0.013) / ((b.fillMs or 60) / 1000)))
	local room = (full - high - start) / FF.aircraftCost() - (c.flying or 0)
	-- (none on a server that is there already: c.load follows over a minute)
	return (c.shown or 0) * 1000 >= (b.fillMs or 60) and math.min(room, 0) or room
end

-- At the owner's hard limit: nothing new comes until the server is clear of it again.
function FF.full()
	return FF.budgetOn() and FF.budget.full == true
end

-- What is really live, for the log: whether a cut took units away, and whether that helped.
function FF.liveText()
	local ahead, fronts, behind = FF.liveUnits()
	local resting = RC.rest and RC.rest.units() or 0
	return string.format("%d units awake, %d of them on hot fronts, %d at rest", ahead + fronts + behind, fronts, resting)
end

-- How the server is doing: "ok", "tight" (over lowerMs a frame) or "slow" (over slowMs).
-- The AI's air force and the reinforcements hold back on it too.
function FF.load()
	return FF.budgetOn() and FF.budget.level or "ok"
end

local function setCap(units, why)
	local B, b = FF.budget, bcfg()
	units = math.floor(units + 0.5)
	if units == B.units then
		return false
	end
	local was = B.units
	B.units, B.adjustedAt, B.cache, B.slowSeen = units, D.now(), nil, 0
	FF.clock.readings, FF.clock.looks, FF.clock.chains = 0, {}, {} -- (the next change is judged on what the server does with this cap)
	S.frontBudget, S.frontBudgetStart = units, b.liveUnits or 500
	D.log(string.format("frontfocus: server %s: the unit cap is now %d (was %d%s), %s", FF.frameText(), units, was, why and (", " .. why) or "", FF.liveText()))
	return true
end

-- Moves the cap on the newest frame time (looked at every 15 s).
-- Down: over lowerMs (50 ms, 20 fps) twice in a row one step, over slowMs (57 ms, 17.5
-- fps) two, over 1.7 x slowMs three, from what is really live; then a wait. A lower cap
-- takes nothing out of DCS (cull.keepSpawned), less comes. Up only on a full minute's
-- readings under raiseMs (20 ms, 50
-- fps), while the cap is nearly used, by raiseUnits at a time. A raise the server felt
-- (raiseFeltMs longer frames) is taken back, and the cap it could not carry is not tried
-- again for ceilingMinutes.
function FF.judge()
	local b, B = bcfg(), FF.budget
	local units = FF.budgetUnits()
	local now = D.now()
	if not units or b.adaptive == false or now - (B.judgedAt or -math.huge) < 10 then
		return
	end
	local t = FF.frameTime()
	if not t then
		return
	end
	B.judgedAt = now
	local ms = t * 1000
	local lower, slow, raise = b.lowerMs or 30, b.slowMs or 40, b.raiseMs or 20
	-- (a minute of readings, and the server not nearly full)
	local sure = FF.clock.readings >= 4 and (FF.clock.pace or 0) < (b.fullPace or 0.6)
	local was = B.level
	B.level = ms >= slow and "slow" or (ms >= lower * (was == "ok" and 1 or 0.9) and "tight" or "ok")
	if B.level ~= was and (B.level == "slow" or was == "slow") then
		D.log(string.format("frontfocus: server %s: %s", FF.frameText(), B.level == "slow"
			and "AI flights and reinforcements hold back until it recovers" or "AI flights and reinforcements go on"))
	end
	local hard = b.hardMs or 62
	local wasFull = B.full or false
	B.full = ms >= hard * (wasFull and 0.92 or 1)
	if B.full ~= wasFull then
		D.log(string.format("frontfocus: server %s: %s", FF.frameText(), B.full
			and "the hard limit: no new AI flights or reinforcements" or "clear of the hard limit"))
	end
	B.slowSeen = ms >= lower and (B.slowSeen or 0) + 1 or 0
	B.easeSince = ms >= (b.easeMs or 24) and (B.easeSince or now) or nil
	local since = now - (B.adjustedAt or -math.huge)
	local ahead, fronts, behind = FF.liveUnits()
	local live = ahead + fronts + behind
	local floor, step = b.minUnits or 300, b.step or 0.1
	if B.slowSeen >= 2 and since >= (ms >= slow and (b.slowSeconds or 75) or (b.lowerSeconds or 180)) then
		local steps = ms >= slow * 1.7 and 3 or (ms >= slow and 2 or 1)
		local from = math.min(units, math.max(live, floor))
		B.ceiling, B.ceilingUntil, B.raised = math.max(floor, from * (1 - step)), now + (b.ceilingMinutes or 30) * 60, nil
		setCap(math.max(math.min(floor, units), from * (1 - step * steps)))
		return
	end
	-- Not slow yet but no longer comfortable, and staying there: a small cut in time.
	local easeFloor = math.max(floor, b.liveUnits or 500)
	if B.easeSince and now - B.easeSince >= (b.easeSeconds or 60) and since >= (b.lowerSeconds or 180) and units > easeFloor then
		local to = math.max(easeFloor, math.min(units, live) * (1 - (b.easeStep or 0.05)))
		B.ceiling, B.ceilingUntil, B.raised = to, now + (b.ceilingMinutes or 30) * 60, nil
		setCap(to, "eased before it is slow")
		return
	end
	local r = B.raised
	if r and since >= 90 then
		B.raised = nil
		if ms >= r.ms + (b.raiseFeltMs or 4) and ms > raise then
			B.ceiling, B.ceilingUntil = r.units, now + (b.ceilingMinutes or 30) * 60
			setCap(r.units, "the server felt the last raise")
			return
		end
	end
	if sure and ms <= raise and since >= (b.adjustSeconds or 120) and live >= 0.85 * units then
		local top = b.maxUnits or 1000
		if B.ceiling and now < (B.ceilingUntil or 0) then
			top = math.min(top, B.ceiling)
		end
		local nextUnits = math.min(top, units + (b.raiseUnits or 50))
		if nextUnits > units then
			B.raised = { units = units, ms = ms }
			setCap(nextUnits)
		end
	end
end

---------------------------------------------------------------------------
-- Reinforcements and the way home
---------------------------------------------------------------------------

-- rc_ground's pause between reinforcement groups is multiplied by this.
function FF.reinforceFactor(cp, enemy)
	if FF.load() == "slow" then
		return 2 -- (a slow server: fresh groups come half as often, also where players fight)
	end
	if FF.isHot(cp, enemy) then
		return cfg().hotReinforceFactor or 0.35
	end
	return 1
end

---------------------------------------------------------------------------
-- Spreading and joined fronts
---------------------------------------------------------------------------

-- Line points of the fronts joined with this one (rc_ground's line of each).
local function joinedPoints(cp, enemy)
	local out = {}
	for _, key in ipairs(FF.joins[pairKey(cp, enemy)] or {}) do
		local f = FF.fronts[key]
		local a, b = f and S.cps[f.a], f and S.cps[f.b]
		if a and b then
			out[#out + 1] = (RC.ground.linePosition(a, b))
		end
	end
	return out
end

-- Left and right edges (metres right of the line point) of a line of `slots` groups:
-- groupSpacing apart, and toward a joined front up to the midpoint between the lines.
function FF.edges(cp, enemy, slots, points)
	local spacing = RC.config.ground.groupSpacing
	local half = (math.max(1, slots) - 1) / 2 * spacing
	local left, right = -half, half
	local line, heading = RC.ground.lineOf(cp, enemy)
	local limit = (cfg().joinNm or 15) * NM
	for _, p in ipairs(points or joinedPoints(cp, enemy)) do
		local f, r = toFrame(line, heading, p)
		if math.abs(r) > math.abs(f) and math.abs(r) <= limit then
			if r > 0 then
				right = math.max(right, r / 2 - spacing / 2)
			else
				left = math.min(left, r / 2 + spacing / 2)
			end
		end
	end
	return left, right
end

-- Edges drawn in so that `count` groups stand at most frontfocus.maxGap apart (owner,
-- 2026-12-28, "it does look kind of thin": 5 groups were spread over the width of 13,
-- and two groups up to a joined front 5 km apart).
local function drawnIn(left, right, count)
	local gap = cfg().maxGap
	local width = right - left
	if not gap or width <= 0 or width <= (count - 1) * gap then
		return left, right
	end
	local share = (count - 1) * gap / width
	return left * share, right * share
end

-- The lateral place of line slot `slot` of `slots` (rc_ground's lateralFor).
function FF.lateral(cp, enemy, slot, slots)
	if not FF.enabled() then
		return nil
	end
	local left, right = FF.edges(cp, enemy, slots)
	left, right = drawnIn(left, right, slots)
	local jitter = (RC.ground.random() - 0.5) * 0.3 * RC.config.ground.groupSpacing
	if slots <= 1 then
		return (left + right) / 2 + jitter
	end
	return left + (slot - 1) * (right - left) / (slots - 1) + jitter
end

-- A reinforcement on a hot front heads for the emptiest place of the line.
function FF.reinforceLateral(cp, enemy)
	if not FF.enabled() then
		return nil
	end
	local slots = FF.caps(cp, enemy)
	local left, right = FF.edges(cp, enemy, slots)
	local taken = {}
	for name, record in pairs(RC.ground.groups) do
		if (record.kind == "front" or record.kind == "reinforce") and record.cp == cp.id and record.enemy == enemy.id then
			taken[#taken + 1] = record.lateral or 0
		end
	end
	local best, bestGap = (left + right) / 2, -1
	for i = 1, slots do
		local lat = slots <= 1 and (left + right) / 2 or left + (i - 1) * (right - left) / (slots - 1)
		local gap = math.huge
		for _, other in ipairs(taken) do
			gap = math.min(gap, math.abs(other - lat))
		end
		if gap > bestGap then
			best, bestGap = lat, gap
		end
	end
	return best
end

-- One side's line groups move into evenly spread places across the line's width
-- (only when the layout changed). Returns true if it moved them.
function FF.spread(cp, enemy)
	local names = sideLine(cp, enemy, false)
	if #names == 0 then
		return false
	end
	local slots = math.max(#names, (FF.caps(cp, enemy)))
	local left, right = FF.edges(cp, enemy, slots)
	left, right = drawnIn(left, right, #names)
	local key = cp.id .. "|" .. enemy.id
	local sig = string.format("%d|%.0f|%.0f", #names, left / 100, right / 100)
	if FF.layouts[key] == sig then
		return false
	end
	-- (not more often than spreadSeconds: a line that keeps sliding sideways does not fight)
	local now = D.now()
	FF.spreadAt = FF.spreadAt or {}
	if FF.layouts[key] and now - (FF.spreadAt[key] or -math.huge) < (cfg().spreadSeconds or 180) then
		return false
	end
	FF.layouts[key], FF.spreadAt[key] = sig, now
	table.sort(names, function(a, b)
		local la, lb = RC.ground.groups[a].lateral or 0, RC.ground.groups[b].lateral or 0
		if la ~= lb then
			return la < lb
		end
		return a < b
	end)
	local spacing = RC.config.ground.groupSpacing
	local n = #names
	local moved = false
	local movedNames = {} -- (only these drive to new places; the rest keep their routes)
	for i, name in ipairs(names) do
		local record = RC.ground.groups[name]
		local lat = n == 1 and (left + right) / 2 or left + (i - 1) * (right - left) / (n - 1)
		if math.abs((record.lateral or 0) - lat) > spacing / 3 then
			record.lateral, moved = lat, true
			movedNames[name] = true
		end
		record.slot = i
	end
	if moved then
		FF.stats.spreads = FF.stats.spreads + 1
		RC.ground.rerouteFront(cp, enemy, movedNames)
	end
	return moved
end

---------------------------------------------------------------------------
-- Flanking
---------------------------------------------------------------------------

local function flankOn(cp, enemy)
	local fc = cfg().flank or {}
	return fc.enabled ~= false and FF.isHot(cp, enemy) and ADVANCE[cp.stances[enemy.id] or "DEFENSIVE"]
end

-- The route of a flanking group: out past the end of the enemy line on its own side,
-- then in on the enemy's flank, level with the enemy's outermost group (never behind
-- it). nil when the group is no flanker or there is no enemy line.
function FF.flankRoute(name, record, cp, enemy)
	if not (record and record.flank and cp and enemy) or not flankOn(cp, enemy) then
		return nil
	end
	local fc = cfg().flank or {}
	local line, heading = RC.ground.lineOf(cp, enemy)
	local edgeF, edgeR
	for other, rec in pairs(RC.ground.groups) do
		if LINE_KINDS[rec.kind] and rec.cp == enemy.id and rec.enemy == cp.id then
			local p = rec.kind == "front" and RC.ground.groupPosition(other)
			if p then
				local f, r = toFrame(line, heading, p)
				-- (only groups at the line: one still far back on its road sent flankers up to
				-- 90 km cross-country)
				if math.abs(f) > (fc.lineDepth or 4000) or math.abs(r) > (fc.lineWidth or 10000) then
					r = nil
				end
				if r and (not edgeR or (record.flank == "right" and r > edgeR) or (record.flank == "left" and r < edgeR)) then
					edgeF, edgeR = f, r
				end
			end
		end
	end
	if not edgeR then
		return nil
	end
	local sign = record.flank == "right" and 1 or -1
	local r = edgeR + sign * (fc.outset or 1200)
	local finalF = edgeF - (fc.short or 200)
	local here = RC.ground.groupPosition(name) or offset(line, heading, 0, record.lateral or 0)
	local hereF = toFrame(line, heading, here)
	local swingF = math.min(hereF, finalF - (fc.swingBack or 2500))
	local swing = offset(line, heading, swingF, r)
	local final = (RC.ground.groundPoint(offset(line, heading, finalF, r)))
	if math.sqrt((swing.x - here.x) ^ 2 + (swing.y - here.y) ^ 2)
		+ math.sqrt((final.x - swing.x) ^ 2 + (final.y - swing.y) ^ 2) > (fc.maxDrive or 12000) then
		return nil -- (too far round: it stays in the line)
	end
	record.flankTarget = { x = final.x, y = final.y }
	local speed = RC.config.ground.advanceSpeed
	local function wp(p, action)
		return { x = p.x, y = p.y, type = "Turning Point", action = action or "Off Road", speed = speed,
			ETA = 0, ETA_locked = false, speed_locked = true }
	end
	return { wp(here), wp(swing), wp(final, "Rank") }
end

-- Picks the flankers of one side and keeps them on their routes.
function FF.flank(cp, enemy)
	local fc = cfg().flank or {}
	local all = sideLine(cp, enemy, true)
	local want = {}
	if flankOn(cp, enemy) and #all >= (fc.minGroups or 6) then
		local sorted = {}
		for _, name in ipairs(all) do
			local class = RC.ground.groups[name].class
			if class ~= "SHORAD" and class ~= "ARTILLERY" then
				sorted[#sorted + 1] = name
			end
		end
		table.sort(sorted, function(a, b)
			local la, lb = RC.ground.groups[a].lateral or 0, RC.ground.groups[b].lateral or 0
			if la ~= lb then
				return la < lb
			end
			return a < b
		end)
		-- A flanker keeps its flank while it lives (no swapping as the line fills);
		-- an end without one gets its outermost group.
		local have = {}
		for _, name in ipairs(sorted) do
			local side = RC.ground.groups[name].flank
			if side and not have[side] then
				have[side], want[name] = name, side
			end
		end
		if #sorted >= 2 then
			if not have.left and want[sorted[1]] == nil then
				want[sorted[1]] = "left"
			end
			if not have.right and want[sorted[#sorted]] == nil then
				want[sorted[#sorted]] = "right"
			end
		end
	end
	local released = false
	local releasedNames = {}
	for _, name in ipairs(all) do
		local record = RC.ground.groups[name]
		if record.flank and record.flank ~= want[name] then
			record.flank, record.flankTarget = nil, nil
			released = true
			releasedNames[name] = true
		end
	end
	if released then
		FF.layouts[cp.id .. "|" .. enemy.id] = nil -- (they go back into the line)
		RC.ground.rerouteFront(cp, enemy, releasedNames)
	end
	for name, side in pairs(want) do
		local record = RC.ground.groups[name]
		local fresh = record.flank ~= side
		record.flank = side
		local old = record.flankTarget
		local points = FF.flankRoute(name, record, cp, enemy)
		if points then
			local target = record.flankTarget
			if (fresh or not RC.ground.keepsWay(name, target)) and (fresh or not old or (target.x - old.x) ^ 2 + (target.y - old.y) ^ 2 > (fc.rerouteMeters or 700) ^ 2) then
				RC.ground.route(name, points)
				if fresh then
					FF.stats.flanks = FF.stats.flanks + 1
					D.log(string.format("frontfocus: %s sends a group round the %s flank toward %s", cp.name, side, enemy.name))
				end
			end
		else
			record.flank = nil
		end
	end
end

---------------------------------------------------------------------------
-- Cooling: extra groups drive home
---------------------------------------------------------------------------

function FF.trim(cp, enemy)
	local g = RC.config.ground
	local keep = (cfg().thinGroups or 2) + ((g.momentum and g.momentum.surgeGroups) or 0)
	local names = sideLine(cp, enemy, true)
	for name, record in pairs(RC.ground.groups) do -- (and reinforcements still on the way)
		if (record.kind == "reinforce" or record.kind == "second") and record.cp == cp.id and record.enemy == enemy.id then
			names[#names + 1] = name
		end
	end
	if #names <= keep then
		return false
	end
	local line, heading = RC.ground.lineOf(cp, enemy)
	local center = 0
	for _, name in ipairs(names) do
		center = center + (RC.ground.groups[name].lateral or 0)
	end
	center = center / #names
	table.sort(names, function(a, b)
		local da = math.abs((RC.ground.groups[a].lateral or 0) - center)
		local db = math.abs((RC.ground.groups[b].lateral or 0) - center)
		if da ~= db then
			return da > db
		end
		return a < b
	end)
	for _, name in ipairs(names) do
		local p = RC.ground.groupPosition(name) or offset(line, heading, 0, 0)
		if not FF.seen(p) and RC.ground.sendHome(name, "its front is quiet again") then
			FF.stats.sentHome = FF.stats.sentHome + 1
			FF.layouts[cp.id .. "|" .. enemy.id] = nil
			return true
		end
	end
	return false
end

---------------------------------------------------------------------------
-- The check
---------------------------------------------------------------------------

local function heat(f, cp, enemy, why)
	f.hot, f.coolSince = true, nil
	FF.budget.cache = nil
	FF.stats.heats = FF.stats.heats + 1
	D.log(string.format("frontfocus: front %s / %s is hot (%s): both sides get reinforcements", cp.name, enemy.name, why))
end

local function cool(f, cp, enemy)
	f.hot, f.coolSince = false, nil
	FF.budget.cache = nil
	FF.stats.cools = FF.stats.cools + 1
	D.log(string.format("frontfocus: front %s / %s is quiet again (no player within %d NM): extra groups drive home",
		cp.name, enemy.name, cfg().coolNm or 55))
end

-- Which fronts are joined: their lines within joinNm of each other, side by side.
local function findJoins(fronts)
	local joins = {}
	local limit = (cfg().joinNm or 15) * NM
	local lines = {}
	for i, front in ipairs(fronts) do
		local p, h = RC.ground.lineOf(front.cp, front.enemy)
		lines[i] = { p = p, h = h }
		joins[front.key] = {}
	end
	for i = 1, #fronts do
		for j = i + 1, #fronts do
			local f, r = toFrame(lines[i].p, lines[i].h, lines[j].p)
			if math.abs(r) > math.abs(f) and f * f + r * r <= limit * limit then
				table.insert(joins[fronts[i].key], fronts[j].key)
				table.insert(joins[fronts[j].key], fronts[i].key)
			end
		end
	end
	return joins
end

function FF.tick()
	if not FF.enabled() then
		return
	end
	local c = cfg()
	local now = D.now()
	local players = FF.playerPoints()
	FF.players = players
	local fronts = eachFront()
	FF.joins = findJoins(fronts)
	local hotR, coolR = (c.hotNm or 40) * NM, (c.coolNm or 55) * NM
	local mainKey = FF.mainKey() -- (a new one if the main front is gone)
	local near, far, current = {}, {}, {}
	for _, front in ipairs(fronts) do
		local d = nearestPlayer(front.cp, front.enemy, players)
		near[front.key], far[front.key] = d <= hotR, d > coolR
		current[front.key] = true
		FF.isQuiet(front.cp, front.enemy) -- (makes its record)
	end
	for _, front in ipairs(fronts) do
		local key = front.key
		local f = FF.fronts[key]
		local wantHot, allFar, why = near[key], far[key], nil
		if near[key] then
			why = "a player is near"
		end
		if key == mainKey and FF.mainHeld() then
			wantHot, why = true, "it is the main front" -- (held hot for holdMinutes, then like any front)
		end
		for _, other in ipairs(FF.joins[key]) do
			if near[other] and not wantHot then
				wantHot, why = true, "a player is near the front it is joined with"
			end
			allFar = allFar and far[other]
		end
		if not f.hot and wantHot then
			heat(f, front.cp, front.enemy, why)
		elseif f.hot and not wantHot and allFar then
			f.coolSince = f.coolSince or now
			if now - f.coolSince >= (c.coolSeconds or 300) then
				cool(f, front.cp, front.enemy)
			end
		elseif f.hot then
			f.coolSince = nil
		end
	end
	for key in pairs(FF.fronts) do
		if not current[key] then
			FF.fronts[key] = nil -- (a capture: the front is gone)
		end
	end
	for _, front in ipairs(fronts) do
		local f = FF.fronts[front.key]
		for _, side in ipairs({ { front.cp, front.enemy }, { front.enemy, front.cp } }) do
			local cp, enemy = side[1], side[2]
			if cp.owner ~= enemy.owner then
				D.try("frontfocus flank " .. cp.name, FF.flank, cp, enemy)
				D.try("frontfocus spread " .. cp.name, FF.spread, cp, enemy)
				if not f.hot then
					D.try("frontfocus home " .. cp.name, FF.trim, cp, enemy)
				end
			end
		end
	end
	-- A deploy's routes waited for this pass's spread (rc_ground G.releaseHeldRoutes).
	if RC.ground.releaseHeldRoutes then
		D.try("frontfocus held routes", RC.ground.releaseHeldRoutes)
	end
	FF.budget.cache = nil
	if FF.budgetOn() then
		FF.watchFrames()
	end
	if now - (FF.loggedAt or -math.huge) >= (c.logMinutes or 30) * 60 then
		FF.loggedAt = now
		D.log("frontfocus: " .. FF.summary())
	end
end

function FF.summary()
	local hot, quiet, joined = 0, 0, 0
	for key, f in pairs(FF.fronts) do
		if f.hot then
			hot = hot + 1
		else
			quiet = quiet + 1
		end
		if FF.joins[key] and #FF.joins[key] > 0 then
			joined = joined + 1
		end
	end
	local s = FF.stats
	local budget = ""
	if FF.budgetUnits() then
		local ahead, fronts, behind = FF.liveUnits()
		budget = string.format("; unit budget %d (%d live: %d air defence and other ground, %d on hot fronts, %d other objectives; server %s)",
			FF.budget.units, ahead + fronts + behind, ahead, fronts, behind,
			FF.frameText())
	end
	local main = FF.main and FF.fronts[FF.main]
	local mainText = ""
	if main and S.cps[main.a] and S.cps[main.b] then
		mainText = string.format("main front %s / %s; ", S.cps[main.a].name, S.cps[main.b].name)
	end
	return mainText .. string.format("%d fronts hot, %d quiet (%d joined); %d times heated, %d cooled, %d groups sent home, %d flank moves, %d spreads, %d spawns held back near players%s",
		hot, quiet, joined, s.heats, s.cools, s.sentHome, s.flanks, s.spreads, s.held, budget)
end

function FF.start()
	if RC.rest then
		D.try("rest", RC.rest.start) -- (ground units with nothing to do switch their AI off)
	end
	if not FF.enabled() then
		D.log("frontfocus: off (every front at the fixed caps)")
		return
	end
	D.every("frontfocus", cfg().checkSeconds or 30, FF.tick, 1)
	local quiet = 0
	for _, f in pairs(FF.fronts) do
		if not f.hot then
			quiet = quiet + 1
		end
	end
	local main = FF.mainKey() and FF.fronts[FF.main]
	D.log(string.format("frontfocus: on; fronts heat up within %d NM of a player (%d thin at the start)%s%s",
		cfg().hotNm or 40, quiet, FF.budgetUnits() and string.format("; hot fronts fill a budget of %d live ground units%s",
			FF.budgetUnits(), bcfg().adaptive == false and "" or " (adapts to the server's frame rate)") or "",
		(main and S.cps[main.a] and S.cps[main.b]) and string.format("; main front %s / %s", S.cps[main.a].name, S.cps[main.b].name) or ""))
end
