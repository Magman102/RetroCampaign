-- rc_direction: tells players where to go (owner 2026-12-30: "how to provide more player
-- direction in the mission"; picked "only calls and top targets").
--   joining   a player who enters an aircraft gets the side's main effort and top
--             targets with bearing and distance from where they sit (their group only)
--   change    the whole side is told when its main effort moves to another base
--   map       three numbered targets per side, drawn for that side only
-- The main effort is the AI commander's (rc_commander focusOf), so players and AI fight
-- for the same base. The targets are picked here: near that base, worth hitting, away
-- from live radar SAMs where there is a choice, not three of a kind. A number stays on
-- its target until it is destroyed, changes hands or the main effort moves.
-- Fog of war: strike sites are on everyone's map already and are marked where they
-- stand. Armour groups are not, so they get a wide circle that is a little off, never
-- their position. SAM sites are never numbered.
-- No F10 menu. Raw DCS API: trigger.action.outTextForCoalition / outTextForGroup.

RC.direction = {}
local N = RC.direction
local D = RC.dcs
local S = RC.state
local T = RC.theater

N.sides = {} -- side -> { cp = main effort shown, heard = last one told, wait, since, targets = { [1..n] }, marks }
N.waiting = {} -- unit name -> { unit, at }: players to brief once they sit in the aircraft
N.briefed = {} -- player name -> { at, cp }
N.stats = { calls = 0, briefs = 0, picks = 0 }

local function cfg()
	return RC.config.direction or {}
end

local function call(object, method)
	if not object or type(object[method]) ~= "function" then
		return nil
	end
	local ok, result = pcall(object[method], object)
	return ok and result or nil
end

---------------------------------------------------------------------------
-- The targets
---------------------------------------------------------------------------

local function sideState(side)
	local s = N.sides[side]
	if not s then
		s = { targets = {}, marks = {} }
		N.sides[side] = s
	end
	return s
end

-- "armour", "fuel depot"...: what a target is, or nil if it is not one for players.
local function wordOf(objective)
	if objective.kind == "vehicleGroup" then
		return "armour"
	elseif RC.draw.isSite(objective) then
		return RC.draw.siteName[objective.category] or tostring(objective.category)
	end
	return nil
end

local function weightOf(objective)
	local weights = cfg().weights or {}
	if objective.kind == "vehicleGroup" then
		return weights.armour or 1
	end
	return weights[objective.category] or weights.other or 0.5
end

local function stillGood(side, target)
	local objective = target.objective
	if objective.owner ~= T.enemy(side) then
		return false
	end
	local alive, total = S.unitCounts(objective)
	return total > 0 and alive / total > (cfg().doneShare or 0.2)
end

-- Where the target is said to be, and the radius of its circle. An armour group's
-- circle is moved by an amount fixed per group, so watching it gives nothing away.
local function placeOf(objective)
	if objective.kind ~= "vehicleGroup" then
		local geo = RC.draw.siteGeometry(objective)
		return geo.c, geo.r + (cfg().siteMargin or 250)
	end
	local seed = 7
	for i = 1, #tostring(objective.id) do
		seed = (seed * 31 + string.byte(tostring(objective.id), i)) % 99991
	end
	local off = cfg().armourOffset or { 800, 1850 }
	local out = off[1] + (off[2] - off[1]) * ((seed % 100) / 99)
	local angle = (math.floor(seed / 100) % 360) * math.pi / 180
	return { x = objective.pos.x + math.cos(angle) * out, y = objective.pos.y + math.sin(angle) * out },
		cfg().armourRadius or 3000
end

-- Fills the empty numbers of `side` for the main effort `cp`.
function N.pick(side, cp)
	local s, c = sideState(side), cfg()
	local taken, kinds, free = {}, {}, 0
	for i = 1, c.targets or 3 do
		local target = s.targets[i]
		if target then
			taken[target.objective.id] = true
			kinds[target.word] = (kinds[target.word] or 0) + 1
		else
			free = free + 1
		end
	end
	if free == 0 then
		return
	end
	local enemy = T.enemy(side)
	local list = {}
	for _, objective in ipairs(S.objectiveList) do
		if objective.owner == enemy and not taken[objective.id] and objective.pos then
			local word = wordOf(objective)
			if word and stillGood(side, { objective = objective }) then
				local score = weightOf(objective) / (1 + T.distance(objective.pos, cp.pos) / (c.nearMeters or 25000))
				if objective.cp == cp.id then
					score = score * (c.ownBaseFactor or 1.5)
				end
				list[#list + 1] = { objective = objective, word = word, score = score }
			end
		end
	end
	for _, entry in ipairs(list) do
		if RC.commander.samsCovering(enemy, entry.objective.pos) > 0 then
			entry.score = entry.score * (c.samFactor or 0.4)
		end
	end
	for i = 1, c.targets or 3 do
		if not s.targets[i] then
			local best, bestAt, bestScore = nil, nil, 0
			for at, entry in ipairs(list) do
				local score = entry.score * (c.sameKindFactor or 0.4) ^ (kinds[entry.word] or 0)
				if score > bestScore or (score == bestScore and best
					and tostring(entry.objective.id) < tostring(best.objective.id)) then
					best, bestAt, bestScore = entry, at, score
				end
			end
			if not best then
				break
			end
			table.remove(list, bestAt)
			kinds[best.word] = (kinds[best.word] or 0) + 1
			best.pos, best.radius = placeOf(best.objective)
			s.targets[i] = best
			N.stats.picks = N.stats.picks + 1
			D.detail(string.format("direction: %s top target %d is %s (%s)", side, i, tostring(best.objective.name), best.word))
		end
	end
end

---------------------------------------------------------------------------
-- The map
---------------------------------------------------------------------------

local function unmark(s, i)
	for _, id in ipairs(s.marks[i] or {}) do
		D.removeMark(id)
	end
	s.marks[i] = nil
end

local function mark(side, i)
	local s, c = sideState(side), cfg()
	local target = s.targets[i]
	if not target or s.marks[i] then
		return
	end
	local look, ids, who = c.look or {}, {}, D.sideId(side)
	ids[#ids + 1] = D.drawCircle(target.pos, target.radius, look.ring, look.fill, 1, who)
	-- Below the circle: a site's own label is above it.
	ids[#ids + 1] = D.drawText({ x = target.pos.x - target.radius - 60, y = target.pos.y - target.radius },
		string.format("TARGET %d  %s  %s", i, tostring(target.objective.name), target.word),
		look.text, look.back, look.fontSize or 16, who)
	s.marks[i] = ids
end

local function clear(side)
	local s = sideState(side)
	for i = 1, cfg().targets or 3 do
		unmark(s, i)
		s.targets[i] = nil
	end
end

---------------------------------------------------------------------------
-- The words
---------------------------------------------------------------------------

-- "040 for 22 NM" from one point to another.
local function way(from, to)
	local degrees = math.deg(math.atan2(to.y - from.y, to.x - from.x)) % 360
	return string.format("%03d for %d NM", math.floor(degrees + 0.5) % 360, math.floor(T.nm(T.distance(from, to)) + 0.5))
end

-- The call: main effort and targets, from `from` ("you", or a base's name).
function N.text(side, from, fromName)
	local s = N.sides[side]
	local cp = s and s.cp and S.cps[s.cp]
	if not cp then
		return nil
	end
	local focus = RC.commander.focusOf(side)
	local lines = { string.format("MAIN EFFORT: %s %s, %s from %s",
		(focus and focus.counter and focus.cp == cp.id) and "retake" or "capture", cp.name, way(from, cp.pos), fromName) }
	for i = 1, cfg().targets or 3 do
		local target = s.targets[i]
		if target then
			lines[#lines + 1] = string.format("%d. %s, %s, %s", i, tostring(target.objective.name), target.word, way(from, target.pos))
		end
	end
	if #lines > 1 then
		table.insert(lines, 2, "Top targets, numbered on your F10 map:")
	end
	return table.concat(lines, "\n")
end

local function nearestOwn(side, pos)
	local best, bestD = nil, math.huge
	for _, cp in ipairs(T.cpsOf(side)) do
		local d = T.distance(cp.pos, pos)
		if cp.type ~= "offmap" and d < bestD then
			best, bestD = cp, d
		end
	end
	return best
end

local function announce(side)
	local cp = S.cps[N.sides[side].cp]
	local from = nearestOwn(side, cp.pos)
	local text = from and N.text(side, from.pos, from.name)
	if text then
		N.stats.calls = N.stats.calls + 1
		D.log(string.format("direction: %s told of its new main effort, %s", side, cp.name))
		D.try("outTextForCoalition", trigger.action.outTextForCoalition, D.sideId(side), "NEW " .. text, cfg().messageSeconds or 25)
	end
end

---------------------------------------------------------------------------
-- Players joining (rc_events: birth and enter-unit)
---------------------------------------------------------------------------

function N.onPlayer(unit)
	if cfg().enabled == false or cfg().joinCall == false then
		return
	end
	local player, name = call(unit, "getPlayerName"), call(unit, "getName")
	if not player or not name then
		return
	end
	local desc = call(unit, "getDesc")
	if type(desc) == "table" and desc.category and desc.category ~= 0 and desc.category ~= 1 then
		return -- a tank or a ship (Combined Arms)
	end
	N.waiting[name] = N.waiting[name] or { unit = unit, at = D.now() + (cfg().joinDelaySeconds or 15) }
end

local function brief(name, entry)
	local player = call(entry.unit, "getPlayerName")
	local group = call(entry.unit, "getGroup")
	local groupId, point = call(group, "getID"), call(entry.unit, "getPoint")
	local side = D.sideName(call(entry.unit, "getCoalition") or 0)
	if not player or not groupId or not point or (side ~= "blue" and side ~= "red") then
		N.waiting[name] = nil -- left again
		return
	end
	local s = N.sides[side]
	if not (s and s.cp) then
		return -- the commander has not chosen yet: next tick
	end
	N.waiting[name] = nil
	-- A new jet soon after the last one is not told the same again.
	local last = N.briefed[player]
	if last and last.side == side and last.cp == s.cp and D.now() - last.at < (cfg().joinRepeatSeconds or 900) then
		return
	end
	local text = N.text(side, { x = point.x, y = point.z }, "you")
	if text then
		N.briefed[player] = { at = D.now(), cp = s.cp, side = side }
		N.stats.briefs = N.stats.briefs + 1
		D.try("outTextForGroup", trigger.action.outTextForGroup, groupId, text, cfg().messageSeconds or 25)
	end
end

---------------------------------------------------------------------------

local function sideTick(side)
	local s, now = sideState(side), D.now()
	local focus = RC.commander.focusOf(side)
	local cp = focus and S.cps[focus.cp]
	if cp and cp.owner ~= T.enemy(side) then
		cp = nil -- just taken: the commander picks the next one within a minute or so
	end
	local id = cp and cp.id or nil
	if id ~= s.cp then
		-- Not on the first look: after a capture the main effort can change twice.
		if id ~= s.wait then
			s.wait, s.since = id, now
		end
		if s.cp and now - s.since < (cfg().settleSeconds or 30) then
			return
		end
		clear(side)
		s.cp, s.wait, s.nextPick = id, nil, nil
		if cp then
			D.try("draw intel", RC.draw.intelRefresh) -- the MAIN EFFORT label moves with the call
		end
	else
		s.wait = nil
	end
	if not cp then
		return
	end
	local open = false
	for i = 1, cfg().targets or 3 do
		if s.targets[i] and not stillGood(side, s.targets[i]) then
			unmark(s, i)
			s.targets[i] = nil
		end
		open = open or not s.targets[i]
	end
	if open and now >= (s.nextPick or 0) then
		s.nextPick = now + (cfg().pickSeconds or 60) -- (none left to pick: look again then)
		N.pick(side, cp)
	end
	for i = 1, cfg().targets or 3 do
		mark(side, i)
	end
	if s.heard ~= s.cp then
		-- The first one after a start is no change: players joining hear it anyway.
		if s.heard and cfg().changeCall ~= false then
			announce(side)
		end
		s.heard = s.cp
	end
end

function N.tick()
	if S.won then
		clear("blue")
		clear("red")
		return false
	end
	D.try("direction blue", sideTick, "blue")
	D.try("direction red", sideTick, "red")
	for name, entry in pairs(N.waiting) do
		if D.now() >= entry.at then
			local ok = D.try("direction brief", brief, name, entry)
			if not ok then
				N.waiting[name] = nil
			end
		end
	end
	return true
end

function N.start()
	if cfg().enabled == false or RC.config.commander.enabled == false then
		return
	end
	D.every("direction", cfg().checkSeconds or 10, N.tick)
	D.log("direction: main effort calls and top targets on for both sides")
end
