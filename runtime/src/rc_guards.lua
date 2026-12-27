-- rc_guards: air defence at guarded sites (owner, 2026-11-25).
--
-- The military guards its infrastructure: a dressed objective with a gate and guard
-- posts (rc_dress kits: depots, factories, power, command posts...), a forward
-- motorpool and a FOB supply point each have a chance of a small air defence group
-- of the site owner's faction, from a MANPADS pair up to a SHORAD vehicle (Tor,
-- Pantsir, Avenger, Gepard...). The units come from the faction itself:
--   manpad  infantry_units of class MANPAD (Igla, Stinger)
--   aaa     air_defense_units of class AAA (Shilka, Gepard, ZU-23)
--   shorad  air_defense_units of class SHORAD (Tor, Pantsir, Strela-10, Avenger)
-- A tier the faction does not have falls to the next one down.
--
-- The roll is made once per site and saved with the site's fit (S.dress[siteId].guard),
-- so a restart puts the same group back; its dead stay dead. A captured objective rolls
-- again for its new owner. Guards of an objective sleep and wake with it (rc_world
-- culling); those of motorpools and FOBs live with the site, and go when it goes.
-- They are real units of the side's country (not neutral like the dressing), unscored
-- for income and not in any objective: the commanders do not plan against them, but
-- JTACs see them and players can kill them. Group RC|G|<site>, units RC|G|<site>|<n>.
--
-- Raw API: coalition.addGroup (RC.dcs.addGroup), Group.getByName, land.getSurfaceType.

RC.guards = {}
local Gd = RC.guards
local D = RC.dcs
local S = RC.state

Gd.live = {} -- siteId -> group name (this mission start)
Gd.stats = { rolled = 0, armed = 0, manpad = 0, aaa = 0, shorad = 0, spawned = 0, failed = 0, lost = 0 }

local TIERS = { "manpad", "aaa", "shorad" }
local CLASS = { manpad = "MANPAD", aaa = "AAA", shorad = "SHORAD" }

local function cfg()
	return RC.config.guards
end

function Gd.enabled()
	local c = cfg()
	return c ~= nil and c.enabled and S.data ~= nil
end

function Gd.random()
	return math.random()
end

-- The faction's unit types of a tier.
function Gd.tierUnits(side, tier)
	local faction = S.data.factions and S.data.factions[side]
	if not faction then
		return {}
	end
	local list = (tier == "manpad") and faction.infantryUnits or faction.airDefenseUnits
	local out = {}
	for _, name in ipairs(list or {}) do
		local info = S.data.unitTypes.ground[name]
		if info and info.unitClass == CLASS[tier] then
			out[#out + 1] = name
		end
	end
	return out
end

-- Picks a tier by weight among those the faction has (one it lacks gives its weight
-- to the next tier down).
local function pickTier(side)
	local c = cfg()
	local have, total = {}, 0
	local carry = 0
	for i = #TIERS, 1, -1 do
		local tier = TIERS[i]
		local w = (c.weights[tier] or 0) + carry
		if #Gd.tierUnits(side, tier) > 0 then
			have[tier] = w
			total = total + w
			carry = 0
		else
			carry = w
		end
	end
	if total <= 0 then
		return nil
	end
	local roll = Gd.random() * total
	for _, tier in ipairs(TIERS) do
		if have[tier] then
			roll = roll - have[tier]
			if roll < 0 then
				return tier
			end
		end
	end
	for i = #TIERS, 1, -1 do
		if have[TIERS[i]] then
			return TIERS[i]
		end
	end
	return nil
end

local function landOk(x, y)
	if not (land and land.getSurfaceType and land.SurfaceType) then
		return true
	end
	local ok, s = pcall(land.getSurfaceType, { x = x, y = y })
	if not ok then
		return true
	end
	return s == land.SurfaceType.LAND or s == land.SurfaceType.ROAD
end

local function at(c, h, f, r)
	return { x = c.x + math.cos(h) * f - math.sin(h) * r, y = c.y + math.sin(h) * f + math.cos(h) * r }
end

-- Map buildings and other objects within `radius` of a point (world.searchObjects;
-- false when the call is not there, as in the stubbed tests).
local function sceneryNear(x, y, radius)
	if not (world and world.searchObjects and Object and Object.Category and world.VolumeType) then
		return false
	end
	local found = false
	local volume = { id = world.VolumeType.SPHERE, params = { point = { x = x, y = land and land.getHeight and land.getHeight({ x = x, y = y }) or 0, z = y }, radius = radius } }
	for _, category in ipairs({ Object.Category.SCENERY, Object.Category.STATIC }) do
		pcall(world.searchObjects, category, volume, function()
			found = true
			return false
		end)
		if found then
			return true
		end
	end
	return false
end
Gd.sceneryNear = sceneryNear

-- What the group must keep clear of: the site's dressing rows, its live trucks and,
-- for an objective, its target statics and vehicles (owner: guards spawned inside
-- the hangars).
local function obstacles(fit, objective)
	local pts = {}
	for _, row in ipairs(fit.rows or {}) do
		pts[#pts + 1] = { x = row.x, y = row.y }
	end
	for _, l in ipairs(fit.live or {}) do
		pts[#pts + 1] = { x = l.x, y = l.y }
	end
	for _, group in ipairs(objective and objective.groups or {}) do
		for _, unit in ipairs(group.units) do
			local p = unit.src and (unit.src.pos or (unit.src.zone and unit.src.zone.pos)) -- (a map building: its zone)
			if p then
				pts[#pts + 1] = { x = p.x, y = p.y }
			end
		end
	end
	return pts
end

-- Places outside the site: beyond the far edge of everything it holds (in the site's
-- frame: +f toward the road), then the sides, then the corners.
local CLEAR = 22 -- m from any site object or map building

local function placeUnits(fit, types, objective)
	local h = fit.h or 0
	local pts = obstacles(fit, objective)
	local minF, maxF, minR, maxR = -20, 20, -20, 20
	for _, p in ipairs(pts) do
		local dx, dy = p.x - fit.c.x, p.y - fit.c.y
		local f = math.cos(h) * dx + math.sin(h) * dy
		local r = -math.sin(h) * dx + math.cos(h) * dy
		minF, maxF = math.min(minF, f), math.max(maxF, f)
		minR, maxR = math.min(minR, r), math.max(maxR, r)
	end
	local gap = 40
	local spots = {
		{ minF - gap, 0 }, { minF - gap, (minR + maxR) / 2 + 40 }, { minF - gap, (minR + maxR) / 2 - 40 },
		{ (minF + maxF) / 2, maxR + gap }, { (minF + maxF) / 2, minR - gap },
		{ minF - gap, maxR + gap }, { minF - gap, minR - gap },
		{ minF - 2 * gap, 0 }, { (minF + maxF) / 2, maxR + 2 * gap }, { (minF + maxF) / 2, minR - 2 * gap },
		-- (farther out, for sites among map buildings, where the near spots are often built up)
		{ maxF + 2 * gap, 0 }, { minF - 3 * gap, 0 }, { (minF + maxF) / 2, maxR + 3 * gap }, { (minF + maxF) / 2, minR - 3 * gap },
	}
	for _, spot in ipairs(spots) do
		local units, ok = {}, true
		for i, t in ipairs(types) do
			local p = at(fit.c, h, spot[1], spot[2] + (i - (#types + 1) / 2) * 14)
			ok = landOk(p.x, p.y) and not sceneryNear(p.x, p.y, CLEAR)
			for _, q in ipairs(pts) do
				if not ok then
					break
				end
				local dx, dy = p.x - q.x, p.y - q.y
				ok = dx * dx + dy * dy >= CLEAR * CLEAR
			end
			if not ok then
				break
			end
			units[i] = { t = t, x = p.x, y = p.y, h = (h + math.pi) % (2 * math.pi) } -- facing away from the road
		end
		if ok then
			return units
		end
	end
	return nil
end
Gd.placeUnits = placeUnits

-- The roll for a site: { side, tier, units = { t, x, y, h }, dead = {} }, or
-- { side, none = true }.
Gd.VERSION = 2 -- rolls of version 1 named Retribution variants instead of DCS types

function Gd.roll(fit, side, kind, objective)
	local c = cfg()
	Gd.stats.rolled = Gd.stats.rolled + 1
	local chance = c.chance[kind] or 0
	if Gd.random() >= chance then
		return { side = side, none = true, v = Gd.VERSION }
	end
	local tier = pickTier(side)
	if not tier then
		return { side = side, none = true, v = Gd.VERSION }
	end
	local pool = Gd.tierUnits(side, tier)
	local n = c.count[tier] or 1
	local types = {}
	for i = 1, n do
		types[i] = pool[math.random(1, #pool)]
	end
	local units = placeUnits(fit, types, objective)
	if not units then
		return { side = side, none = true, v = Gd.VERSION }
	end
	return { side = side, tier = tier, units = units, dead = {}, v = Gd.VERSION }
end

local function groupName(siteId)
	return "RC|G|" .. siteId
end

local function countLive()
	local n = 0
	for _ in pairs(Gd.live) do
		n = n + 1
	end
	return n
end

function Gd.spawn(siteId, fit)
	local g = fit and fit.guard
	if not g or g.none or Gd.live[siteId] then
		return false
	end
	if countLive() >= (cfg().maxGroups or 40) then
		return false
	end
	local countryId = S.countryId(g.side)
	if not countryId then
		return false
	end
	local units = {}
	for i, u in ipairs(g.units) do
		if not (g.dead and g.dead[tostring(i)]) then
			local info = S.data.unitTypes.ground[u.t]
			units[#units + 1] = { name = groupName(siteId) .. "|" .. i, type = info and info.dcsType or u.t, x = u.x, y = u.y,
				heading = u.h or 0, skill = RC.config.groundSkill, playerCanDrive = false }
		end
	end
	if #units == 0 then
		return false
	end
	local data = { name = groupName(siteId), task = "Ground Nothing", start_time = 0, visible = false, hidden = false,
		taskSelected = true, x = units[1].x, y = units[1].y, route = {}, tasks = {}, units = units }
	if D.addGroup(countryId, Group.Category.GROUND, data) then
		Gd.live[siteId] = data.name
		Gd.stats.spawned = Gd.stats.spawned + 1
		return true
	end
	Gd.stats.failed = Gd.stats.failed + 1
	return false
end

-- Takes the site's group out of DCS (its roll stays saved with the fit).
function Gd.remove(siteId)
	local name = Gd.live[siteId]
	if not name then
		return
	end
	local ok, group = pcall(Group.getByName, name)
	if ok and group and group:isExist() then
		pcall(group.destroy, group)
	end
	Gd.live[siteId] = nil
end

local function ensureRoll(siteId, fit, side, kind, objective)
	-- A captured site, or a roll from before VERSION 2 (wrong unit types, placed
	-- inside the site): rolled again.
	if fit.guard and (fit.guard.side ~= side or (fit.guard.v or 1) < Gd.VERSION) then
		Gd.remove(siteId)
		fit.guard = nil
	end
	if not fit.guard then
		fit.guard = Gd.roll(fit, side, kind, objective)
		if not fit.guard.none then
			Gd.stats.armed = Gd.stats.armed + 1
			Gd.stats[fit.guard.tier] = Gd.stats[fit.guard.tier] + 1
		end
		S.touch()
	end
end

local function kitGuarded(objective)
	for _, category in ipairs(cfg().kitCategories or {}) do
		if category == objective.category then
			return true
		end
	end
	return false
end

-- An objective's kit has spawned (rc_dress), or the objective woke up.
function Gd.atKit(objective, siteId, fit)
	if not Gd.enabled() or not fit or fit.razed or objective.owner == "neutral" or not kitGuarded(objective) then
		return
	end
	ensureRoll(siteId, fit, objective.owner, "kit", objective)
	if not objective.virtual and not objective.extrasHeld then -- (an air defence site at its core: none)
		Gd.spawn(siteId, fit)
	end
end

-- A motorpool or FOB supply point has spawned (rc_dress.placeSite).
function Gd.atSite(siteId, fit, side, kind)
	if not Gd.enabled() or not fit or fit.razed or not side then
		return
	end
	ensureRoll(siteId, fit, side, kind)
	Gd.spawn(siteId, fit)
end

-- rc_world culling and captures.
function Gd.sleepObjective(objective)
	Gd.remove("O|" .. objective.id)
end

function Gd.wakeObjective(objective)
	local siteId = "O|" .. objective.id
	local fit = S.dress and S.dress[siteId]
	if fit and RC.dress and RC.dress.live[siteId] then
		Gd.atKit(objective, siteId, fit)
	end
end

function Gd.ownerChanged(objective)
	local siteId = "O|" .. objective.id
	local fit = S.dress and S.dress[siteId]
	if fit and fit.guard then
		Gd.remove(siteId)
		fit.guard = nil
		S.touch()
		if RC.dress and RC.dress.live[siteId] then
			Gd.atKit(objective, siteId, fit)
		end
	end
end

-- A guard died (rc_events): it stays dead over restarts.
function Gd.markDead(name)
	local siteId, slot = string.match(name, "^RC|G|(.+)|(%d+)$")
	local fit = siteId and S.dress and S.dress[siteId]
	if fit and fit.guard and fit.guard.dead and not fit.guard.dead[slot] then
		fit.guard.dead[slot] = true
		Gd.stats.lost = Gd.stats.lost + 1
		S.touch()
	end
	return siteId ~= nil
end

function Gd.summary()
	local s = Gd.stats
	return string.format("guards: %d sites rolled, %d armed (%d MANPADS, %d AAA, %d SHORAD), %d groups live, %d failed, %d lost",
		s.rolled, s.armed, s.manpad, s.aaa, s.shorad, countLive(), s.failed, s.lost)
end
