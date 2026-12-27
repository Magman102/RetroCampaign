-- rc_convoyops.lua - convoys as objectives: the big supply convoy, attack convoys and
-- artillery convoys (rc_ground sends and drives them; this module tells both sides).
--
-- Owner, 2026-12-02: "make one big 10-15 vehicle convoy and have it as a sort of
-- objective like the foothold supply, attack, and artillery convoys". The ideas come
-- from Foothold's convoys (no Foothold code is used): the side that sends a convoy
-- hears it leave and sees it live on its F10 map; the other side gets an intel call
-- and a last-known mark that is a little off and only refreshed every few minutes, so
-- it has to go and look. Destroying a convoy pays the side that did it
-- (convoyOps.<kind>.reward, campaign budget).
--
-- DCS API: trigger.action.outTextForCoalition, markToCoalition / removeMark (through
-- RC.dcs), timer.getAbsTime for the time on a last-known mark.

RC.convoyOps = {}
local O = RC.convoyOps
local D = RC.dcs
local S = RC.state
local T = RC.theater

O.tracked = {} -- group name -> { kind, side, from, to, total, ownMark, enemyMark, nextOwn, nextEnemy }
O.stats = { departed = 0, arrived = 0, destroyed = 0, took = 0, recalled = 0, home = 0, rewards = 0 }
O.random = math.random

local KIND = { convoy = "supply", attackconvoy = "attack", artyconvoy = "artillery" }
local LABEL = { supply = "Supply convoy", attack = "Attack convoy", artillery = "Artillery convoy" }

local function cfg()
	return RC.config.convoyOps or {}
end

local function kindCfg(kind)
	return cfg()[kind] or {}
end

local function tell(side, text)
	if cfg().messages == false then
		return
	end
	D.try("outTextForCoalition", trigger.action.outTextForCoalition, D.sideId(side), text, cfg().messageSeconds or 20)
end

local function cpName(id)
	local cp = id and S.cps[id]
	return cp and cp.name or "?"
end

local function alive(record)
	local n = 0
	for _ in pairs(record.units or {}) do
		n = n + 1
	end
	return n
end

local function clock()
	local t = (timer.getAbsTime and timer.getAbsTime() or D.now()) % 86400
	return string.format("%02d:%02d", math.floor(t / 3600), math.floor(t % 3600 / 60))
end

local function leadOf(name)
	local ok, group = pcall(Group.getByName, name)
	if ok and group and group:isExist() then
		local units = group:getUnits()
		if units and units[1] then
			local p = units[1]:getPoint()
			return { x = p.x, y = p.z }
		end
	end
	return nil
end

-- "about 6 km northeast of X": where something is, said vaguely (artillery intel).
local COMPASS = { "north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest" }
local function vaguely(p, cp)
	if not cp then
		return "on the front"
	end
	local h = math.atan2(p.y - cp.pos.y, p.x - cp.pos.x) -- 0 = north (x), clockwise to east (y)
	local octant = math.floor(((math.deg(h) + 22.5) % 360) / 45) + 1
	return string.format("about %d km %s of %s", math.floor(T.distance(p, cp.pos) / 1000 + 0.5), COMPASS[octant], cp.name)
end

local function unmark(entry)
	D.removeMark(entry.ownMark)
	D.removeMark(entry.enemyMark)
	entry.ownMark, entry.enemyMark = nil, nil
end

-- Own side: the convoy where it is now. Enemy: where it was, a little off.
local function refreshMarks(name, entry, now, force)
	local record = RC.ground.groups[name]
	local p = record and leadOf(name)
	if not p then
		return
	end
	local m = cfg().marks or {}
	if m.own ~= false and (force or now >= (entry.nextOwn or 0)) then
		D.removeMark(entry.ownMark)
		entry.ownMark = D.markPoint(p, string.format("%s to %s (%d/%d vehicles)", LABEL[entry.kind],
			cpName(entry.to), alive(record), entry.total), D.sideId(entry.side))
		entry.nextOwn = now + (m.ownSeconds or 60)
	end
	if m.enemy ~= false and (force or now >= (entry.nextEnemy or 0)) then
		local off = m.offset or { 800, 1850 }
		local r, a = off[1] + O.random() * (off[2] - off[1]), O.random() * 2 * math.pi
		local q = { x = p.x + math.cos(a) * r, y = p.y + math.sin(a) * r }
		D.removeMark(entry.enemyMark)
		entry.enemyMark = D.markPoint(q, string.format("Enemy %s, last known %s", LABEL[entry.kind]:lower(), clock()),
			D.sideId(T.enemy(entry.side)))
		entry.nextEnemy = now + (m.enemySeconds or 300)
	end
end

-- A convoy has left (`resumed`: back on the map after a restart; marks, no calls).
function O.departed(name, record, resumed)
	local kind = KIND[record.kind]
	if not kind or not name or name == "queued" then
		return
	end
	local entry = { kind = kind, side = record.side, from = record.cp, to = record.to or record.enemy,
		total = record.total or alive(record) }
	record.total = entry.total
	O.tracked[name] = entry
	local side, enemy = record.side, T.enemy(record.side)
	local from, to = cpName(entry.from), cpName(entry.to)
	if not resumed then
		O.stats.departed = O.stats.departed + 1
		local minutes = record.minutes and string.format(", about %d min on the road", record.minutes) or ""
		if kind == "supply" then
			tell(side, string.format("Supply convoy departing %s for %s: %d vehicles%s. Keep it safe; it is on your F10 map.",
				from, to, entry.total, minutes))
			tell(enemy, string.format("Intel: an enemy supply convoy is moving out from %s toward %s. Last known position is on the F10 map.",
				from, to))
		elseif kind == "attack" then
			tell(side, string.format("Attack convoy departing %s to take %s: %d vehicles%s.", from, to, entry.total, minutes))
			tell(enemy, string.format("Intel: an enemy attack convoy is heading for %s from %s. Last known position is on the F10 map.",
				to, from))
		else
			tell(side, string.format("Artillery convoy departing %s for the %s front: %d guns%s.", from, to, entry.total, minutes))
			tell(enemy, string.format("Intel: enemy artillery is moving up from %s toward the %s front.", from, to))
		end
		D.log(string.format("convoy ops: %s %s %s -> %s, %d vehicles", side, kind, from, to, entry.total))
	end
	refreshMarks(name, entry, D.now(), true)
end

-- Something happened on the way: "reached" (attack convoy at the base), "firing" and
-- "returning" (artillery convoy).
function O.event(name, record, what)
	local entry = O.tracked[name]
	if not entry then
		return
	end
	local side, enemy = entry.side, T.enemy(entry.side)
	local from, to = cpName(entry.from), cpName(entry.to)
	if what == "reached" then
		tell(side, string.format("Attack convoy has reached %s.", to))
		tell(enemy, string.format("%s is under attack by an enemy convoy!", to))
	elseif what == "firing" then
		tell(side, string.format("Artillery convoy in position, firing on the %s front.", to))
		local p = leadOf(name)
		tell(enemy, string.format("Intel: enemy artillery is firing on the %s front from %s.", to,
			p and vaguely(p, S.cps[entry.to]) or "behind their line"))
	elseif what == "returning" then
		tell(side, string.format("Artillery convoy is done firing and heading back to %s.", from))
	end
end

-- A convoy is done: "arrived", "destroyed", "took", "home" or "recalled".
function O.finished(name, record, outcome, info)
	local entry = O.tracked[name]
	if not entry then
		return
	end
	O.tracked[name] = nil
	unmark(entry)
	O.stats[outcome] = (O.stats[outcome] or 0) + 1
	local side, enemy = entry.side, T.enemy(entry.side)
	local from, to = cpName(entry.from), cpName(entry.to)
	local label = LABEL[entry.kind]
	if outcome == "destroyed" then
		local reward = kindCfg(entry.kind).reward or 0
		if reward > 0 and S.budget and S.budget[enemy] then
			S.budget[enemy] = S.budget[enemy] + reward
			O.stats.rewards = O.stats.rewards + reward
			S.touch()
		end
		local loss = (entry.kind == "supply") and " Its load is lost." or ""
		tell(side, string.format("%s from %s to %s was destroyed.%s", label, from, to, loss))
		tell(enemy, string.format("Enemy %s to %s destroyed!%s", label:lower(), to,
			reward > 0 and string.format(" +%d to your budget.", reward) or ""))
	elseif outcome == "arrived" then
		info = info or {}
		tell(side, string.format("Supply convoy reached %s: %.0f t of supplies, %d of %d vehicles made it. %s is stronger.",
			to, info.tons or 0, info.alive or alive(record), entry.total, to))
		tell(enemy, string.format("Intel: the enemy supply convoy reached %s.", to))
	elseif outcome == "took" then
		tell(side, string.format("Attack convoy from %s took %s!", from, to))
		tell(enemy, string.format("%s fell to an enemy attack convoy.", to))
	elseif outcome == "home" then
		tell(side, string.format("Artillery convoy is back at %s after %d fire missions.", from, record and record.salvos or 0))
	else
		tell(side, string.format("%s to %s was called back.", label, to))
	end
	D.log(string.format("convoy ops: %s %s %s -> %s %s", side, entry.kind, from, to, outcome))
end

-- Marks, and convoys gone without a word (recalled: stuck or out of time).
function O.update()
	local now = D.now()
	local names = {}
	for name in pairs(O.tracked) do
		names[#names + 1] = name
	end
	table.sort(names)
	for _, name in ipairs(names) do
		local entry = O.tracked[name]
		local record = RC.ground.groups[name]
		if not record then
			O.finished(name, { units = {} }, "recalled")
		elseif entry then
			refreshMarks(name, entry, now, false)
		end
	end
end

function O.start()
	if not cfg().enabled then
		return
	end
	D.every("convoy ops", cfg().updateSeconds or 20, function()
		O.update()
		return true
	end, 10)
end

-- F10 marks up now (they move with the convoys).
function O.markCount()
	local n = 0
	for _, entry in pairs(O.tracked) do
		n = n + (entry.ownMark and 1 or 0) + (entry.enemyMark and 1 or 0)
	end
	return n
end

function O.describe()
	local s = O.stats
	return string.format("convoy ops: %d departed, %d arrived, %d destroyed, %d bases taken, %d recalled, %d budget paid out",
		s.departed, s.arrived, s.destroyed, s.took, s.recalled, s.rewards)
end
