-- rc_acecombat: Ace Combat play style for RetroCampaign missions.
--
-- Loaded only when the campaign yaml says `retrocampaign_style: ace_combat` (the converter
-- adds this file after RetroCampaign.lua; Retribution ignores the key). The mission is
-- written with the DCS option "Unlimited weapons" forced on, so every player aircraft,
-- dynamic slots included, keeps its pylons full (the option is for player aircraft; AI
-- flights keep their normal loadouts). This script puts an Ace Combat magazine on top:
--   * MSL - air-to-air missiles: (missiles on the jet) x the loadout's mslPerMissile, at least minMsl
--   * SP  - air-to-ground missiles, bombs, torpedoes: stores x spPerStore (named after the first SP store)
--   * RKT - rockets: rockets x rktPerRocket
--   (the gun is unlimited and not counted)
-- The counter is shown every counterEvery seconds (5 min) when it changed since the pilot last
-- saw it (owner 2026-12-02: no counter after each shot, no HIT / DESTROYED calls, no gun).
-- Nothing is ever taken off the aircraft: an empty magazine only counts. When a magazine is
-- low or empty the pilot hears it at once and again every lowReminder seconds (5 min) until
-- resupplied - the one message that cannot be switched off. Magazines refill after landing
-- at an own base and on take-off from one (a rearmed loadout is re-read).
--
-- F10 > Ace Combat (per group):
--   Ammo counter                     show the counter now
--   Loadout > <name>                 Ace Combat loadout presets with different magazine sizes
--                                    (on the ground at an own base; kept for the pilot's next jets)
--   Messages > Counter every 5 minutes on/off, Resupply and status messages on/off
--              (AMMO LOW always shows)
--
-- Raw DCS API only (no MOOSE): world.addEventHandler, Unit:getAmmo, Unit:inAir, Weapon:getDesc,
-- trigger.action.outTextForGroup, missionCommands.*ForGroup, timer.scheduleFunction.
-- Config: RC_ACE_CONFIG (written by the converter in front of this file) over DEFAULTS.

RC_ACE = RC_ACE or {}
local A = RC_ACE

local DEFAULT_LOADOUTS = {
	{ name = "Standard", mslPerMissile = 8, spPerStore = 4, rktPerRocket = 2, minMsl = 24 },
	{ name = "Missile carrier", mslPerMissile = 12, spPerStore = 2, rktPerRocket = 1, minMsl = 48 },
	{ name = "Strike package", mslPerMissile = 4, spPerStore = 8, rktPerRocket = 4, minMsl = 12 },
	{ name = "Ace (light)", mslPerMissile = 3, spPerStore = 2, rktPerRocket = 1, minMsl = 8 },
}

local DEFAULTS = {
	loadouts = DEFAULT_LOADOUTS,
	defaultLoadout = 1,
	rearm = "land", -- "land" (own base) or "never"
	counterSeconds = 8, -- how long a counter message stays on screen
	counterEvery = 300, -- seconds between counter updates (only when the count changed)
	lowFraction = 0.25,
	lowReminder = 300, -- seconds between AMMO LOW reminders
}

A.config = {}
for k, v in pairs(DEFAULTS) do
	A.config[k] = v
end
for k, v in pairs(RC_ACE_CONFIG or {}) do
	A.config[k] = v
end
local C = A.config
if type(C.loadouts) ~= "table" or #C.loadouts == 0 then
	C.loadouts = DEFAULT_LOADOUTS
end
for _, lo in ipairs(C.loadouts) do
	local base = DEFAULT_LOADOUTS[1]
	for _, k in ipairs({ "mslPerMissile", "spPerStore", "rktPerRocket", "minMsl" }) do
		if type(lo[k]) ~= "number" then
			lo[k] = base[k]
		end
	end
	lo.name = tostring(lo.name or "Loadout")
end
if not C.loadouts[C.defaultLoadout] then
	C.defaultLoadout = 1
end

A.pilots = {} -- unit name -> record
A.menus = {} -- group id -> true
A.prefs = {} -- player name -> { loadout, counter, info } (kept over respawns this mission)
A.stats = { shots = 0, pilots = 0, reminders = 0, counters = 0 }

local function log(text)
	env.info("[RC] acecombat: " .. text)
end

local function now()
	return timer.getTime()
end

local function send(rec, text, seconds)
	if rec and rec.groupId then
		pcall(trigger.action.outTextForGroup, rec.groupId, text, seconds or C.counterSeconds)
	end
end

-- kind: "counter", "info" (switchable), "low" and "menu" (always shown)
local function say(rec, kind, text, seconds)
	if not rec then
		return
	end
	local p = rec.prefs
	if (kind == "counter" and not p.counter) or (kind == "info" and not p.info) then
		return
	end
	send(rec, text, seconds)
end
A.say = say

-- ---- weapons ------------------------------------------------------------------------

local CAT = Weapon and Weapon.Category or { SHELL = 0, MISSILE = 1, ROCKET = 2, BOMB = 3, TORPEDO = 4 }
local AAM = (Weapon and Weapon.MissileCategory and Weapon.MissileCategory.AAM) or 1
local LABEL = { msl = "MSL", sp = "SP", rkt = "RKT" }

-- "msl", "sp", "rkt", "gun" or nil (flares and chaff are not in getAmmo/shot events)
local function slot(desc)
	if type(desc) ~= "table" then
		return nil
	end
	local cat = desc.category
	if cat == CAT.SHELL then
		return "gun"
	elseif cat == CAT.MISSILE then
		return desc.missileCategory == AAM and "msl" or "sp"
	elseif cat == CAT.ROCKET then
		return "rkt"
	elseif cat == CAT.BOMB or cat == CAT.TORPEDO then
		return "sp"
	end
	return nil
end
A.slot = slot

local function shortName(desc)
	local name = desc and (desc.displayName or desc.typeName) or "SP"
	name = tostring(name):gsub("^weapons%.[%w_]+%.", "")
	if #name > 18 then
		name = name:sub(1, 18)
	end
	return name
end

-- Reads the aircraft's stores and sets full magazines for the pilot's loadout preset.
local function loadout(rec, unit)
	local lo = C.loadouts[rec.prefs.loadout] or C.loadouts[1]
	local n = { msl = 0, sp = 0, rkt = 0, gun = 0 }
	local spName
	for _, item in ipairs(unit:getAmmo() or {}) do
		local s = slot(item.desc)
		if s then
			n[s] = n[s] + (item.count or 0)
			if s == "sp" and not spName then
				spName = shortName(item.desc)
			end
		end
	end
	rec.max = {
		msl = n.msl > 0 and math.max(lo.minMsl, n.msl * lo.mslPerMissile) or 0,
		sp = n.sp * lo.spPerStore,
		rkt = n.rkt * lo.rktPerRocket,
	}
	rec.left = { msl = rec.max.msl, sp = rec.max.sp, rkt = rec.max.rkt }
	rec.changed = false
	rec.lastCount = now()
	rec.spName = spName or "SP"
	rec.loadoutName = lo.name
	rec.lastLow = nil
end
A.loadout = loadout

local function counter(rec)
	local parts = {}
	if rec.max.msl > 0 then
		parts[#parts + 1] = string.format("MSL %3d", rec.left.msl)
	end
	if rec.max.sp > 0 then
		parts[#parts + 1] = string.format("SP %s %d", rec.spName, rec.left.sp)
	end
	if rec.max.rkt > 0 then
		parts[#parts + 1] = string.format("RKT %d", rec.left.rkt)
	end
	if #parts == 0 then
		return "NO MISSILES OR SPECIAL WEAPONS"
	end
	return table.concat(parts, "   |   ")
end
A.counter = counter

-- The low/empty magazines as one line, or nil when none is low.
local function lowText(rec)
	local out = {}
	for _, s in ipairs({ "msl", "sp", "rkt" }) do
		local max = rec.max[s]
		if max > 0 and rec.left[s] <= math.floor(max * C.lowFraction) then
			if rec.left[s] <= 0 then
				out[#out + 1] = LABEL[s] .. " EMPTY"
			else
				out[#out + 1] = (s == "msl" and "MISSILES" or LABEL[s]) .. " LOW (" .. rec.left[s] .. ")"
			end
		end
	end
	if #out == 0 then
		return nil
	end
	return table.concat(out, "  -  ") .. "\nRETURN TO BASE FOR RESUPPLY"
end
A.lowText = lowText

local function remindLow(rec, force)
	local text = lowText(rec)
	if not text then
		rec.lastLow = nil
		return false
	end
	local t = now()
	if force or not rec.lastLow or t - rec.lastLow >= C.lowReminder then
		rec.lastLow = t
		A.stats.reminders = A.stats.reminders + 1
		send(rec, counter(rec) .. "\n" .. text, C.counterSeconds)
		rec.changed, rec.lastCount = false, t -- (the counter went with it)
		return true
	end
	return false
end
A.remindLow = remindLow

-- The counter every counterEvery seconds, when it changed since the pilot last saw it.
local function showCounter(rec)
	if not rec.changed or now() - (rec.lastCount or 0) < C.counterEvery then
		return false
	end
	rec.changed, rec.lastCount = false, now()
	A.stats.counters = A.stats.counters + 1
	say(rec, "counter", counter(rec), C.counterSeconds)
	return true
end
A.showCounter = showCounter

-- ---- pilots -------------------------------------------------------------------------

local function prefsFor(player)
	local p = A.prefs[player]
	if not p then
		p = { loadout = C.defaultLoadout, counter = true, info = true }
		A.prefs[player] = p
	end
	return p
end

local function track(unit)
	if not unit or not unit.getPlayerName then
		return nil
	end
	local ok, player = pcall(unit.getPlayerName, unit)
	if not ok or not player then
		return nil
	end
	local name = unit:getName()
	local rec = A.pilots[name]
	if rec and rec.player == player and rec.unitId == unit:getID() then
		return rec
	end
	local group = unit:getGroup()
	rec = {
		player = player,
		unitId = unit:getID(),
		groupId = group and group:getID() or nil,
		coalition = unit:getCoalition(),
		prefs = prefsFor(player),
	}
	loadout(rec, unit)
	A.pilots[name] = rec
	A.stats.pilots = A.stats.pilots + 1
	A.menu(rec)
	say(rec, "info", "ACE COMBAT MODE - unlimited weapons - loadout: " .. rec.loadoutName .. "\n"
		.. counter(rec) .. "\nF10 > Ace Combat: loadouts and message switches", 10)
	return rec
end
A.track = track

local function forget(unit)
	if unit and unit.getName then
		local ok, name = pcall(unit.getName, unit)
		if ok and name then
			A.pilots[name] = nil
		end
	end
end

local function recordOf(unit)
	if not unit or not unit.getName then
		return nil
	end
	local ok, name = pcall(unit.getName, unit)
	if not ok or not name then
		return nil
	end
	return A.pilots[name] or track(unit)
end

-- ---- F10 menu -----------------------------------------------------------------------

local function groupPilots(gid)
	local out = {}
	for name, r in pairs(A.pilots) do
		if r.groupId == gid then
			out[#out + 1] = { name = name, rec = r }
		end
	end
	return out
end

local function onOwnGround(unit, rec)
	if not unit or not unit:isExist() then
		return false
	end
	local okAir, inAir = pcall(unit.inAir, unit)
	if okAir and inAir then
		return false
	end
	-- On the ground: at an own airfield, FARP or ship within 5 km.
	local p = unit:getPoint()
	local ok, bases = pcall(coalition.getAirbases, rec.coalition)
	if not ok or type(bases) ~= "table" then
		return true
	end
	for _, ab in ipairs(bases) do
		local okP, q = pcall(ab.getPoint, ab)
		if okP and q and (p.x - q.x) ^ 2 + (p.z - q.z) ^ 2 < 5000 ^ 2 then
			return true
		end
	end
	return false
end

function A.chooseLoadout(gid, index)
	local lo = C.loadouts[index]
	if not lo then
		return
	end
	for _, e in ipairs(groupPilots(gid)) do
		local rec, unit = e.rec, Unit.getByName(e.name)
		rec.prefs.loadout = index
		if onOwnGround(unit, rec) then
			loadout(rec, unit)
			say(rec, "menu", "LOADOUT: " .. lo.name .. "\n" .. counter(rec), 8)
		else
			say(rec, "menu", "LOADOUT: " .. lo.name .. " - loaded at your next resupply (land at an own base)", 8)
		end
	end
end

local function toggle(gid, key, label)
	for _, e in ipairs(groupPilots(gid)) do
		local p = e.rec.prefs
		p[key] = not p[key]
		say(e.rec, "menu", label .. (p[key] and " ON" or " OFF") .. "  (AMMO LOW always shows)", 5)
	end
end

local function describe(lo)
	return string.format("%s (MSL x%d, SP x%d)", lo.name, lo.mslPerMissile, lo.spPerStore)
end

function A.menu(rec)
	if not rec.groupId or A.menus[rec.groupId] or not missionCommands then
		return
	end
	A.menus[rec.groupId] = true
	local gid = rec.groupId
	local root = missionCommands.addSubMenuForGroup(gid, "Ace Combat")
	missionCommands.addCommandForGroup(gid, "Ammo counter", root, function()
		for _, e in ipairs(groupPilots(gid)) do
			local unit = Unit.getByName(e.name)
			local low = lowText(e.rec)
			say(e.rec, "menu", "LOADOUT: " .. e.rec.loadoutName .. "\n" .. counter(e.rec)
				.. (low and ("\n" .. low) or ""), 8)
		end
	end)
	local lmenu = missionCommands.addSubMenuForGroup(gid, "Loadout", root)
	for i, lo in ipairs(C.loadouts) do
		local index = i
		missionCommands.addCommandForGroup(gid, describe(lo), lmenu, function()
			A.chooseLoadout(gid, index)
		end)
	end
	local mmenu = missionCommands.addSubMenuForGroup(gid, "Messages", root)
	missionCommands.addCommandForGroup(gid, "Counter every 5 minutes on/off", mmenu, function()
		toggle(gid, "counter", "Counter every 5 minutes")
	end)
	missionCommands.addCommandForGroup(gid, "Resupply and status messages on/off", mmenu, function()
		toggle(gid, "info", "Resupply and status messages")
	end)
end

-- ---- events -------------------------------------------------------------------------

local function ownPlace(unit, place)
	if not place or not place.getCoalition then
		return false
	end
	local ok, side = pcall(place.getCoalition, place)
	return ok and side == unit:getCoalition()
end

local function onShot(e)
	local rec = recordOf(e.initiator)
	if not rec or not e.weapon then
		return
	end
	local ok, desc = pcall(e.weapon.getDesc, e.weapon)
	local s = ok and slot(desc) or nil
	if not s or s == "gun" then
		return
	end
	A.stats.shots = A.stats.shots + 1
	local wasLow = lowText(rec) ~= nil
	local before = rec.left[s]
	if before > 0 then
		rec.left[s] = before - 1
		rec.changed = true -- (shown with the next 5-minute counter)
	end
	-- Going low, or the last round of a magazine: tell at once (then every lowReminder seconds).
	if lowText(rec) and (not wasLow or before == 1) then
		remindLow(rec, true)
	end
end

local function refill(rec, unit, why)
	if C.rearm == "never" then
		return
	end
	loadout(rec, unit)
	say(rec, "info", why .. " - loadout: " .. rec.loadoutName .. "\n" .. counter(rec), 8)
end

-- ---- AI keeps its real loadout ------------------------------------------------------
-- DCS's "Unlimited weapons" option reaches AI aircraft too (owner, in DCS 2026-12). So the
-- script counts every AI aircraft's shots and wraps Unit.getAmmo (mission scripting only)
-- so an AI unit reports its loadout minus what it fired. MOOSE (OPSGROUP:_CheckAmmoStatus
-- reads getAmmo) then sees AI flights run dry, and RetroCampaign's flight log with it.
-- A flight with nothing left to attack with goes home: a fighter when its air-to-air
-- missiles are gone, a striker when its bombs, rockets and air-to-ground missiles are gone
-- (MOOSE leaves outofAAMrtb/outofAGMrtb off; the hooks below decide). The script never
-- removes a weapon from any aircraft, player or AI. Guns are estimated from
-- trigger time (gunRate rounds/s). Players are never counted here.

A.ai = {} -- unit name -> { fired = {typeName = n}, gun = rounds, gunStart = t }
A.stats.aiShots, A.stats.aiHome = 0, 0
C.aiAmmo = C.aiAmmo ~= false
C.gunRate = C.gunRate or 50

local AIR_CATS = { [0] = true, [1] = true } -- Unit.Category AIRPLANE, HELICOPTER

local function isAiAircraft(unit)
	if not unit or not unit.getDesc or not unit.getName then
		return false
	end
	local okP, player = pcall(unit.getPlayerName, unit)
	if okP and player then
		return false
	end
	local okD, desc = pcall(unit.getDesc, unit)
	return okD and type(desc) == "table" and AIR_CATS[desc.category] == true
end
A.isAiAircraft = isAiAircraft

local function aiRecord(unit, create)
	local okN, name = pcall(unit.getName, unit)
	if not okN or not name then
		return nil
	end
	local r = A.ai[name]
	if not r and create then
		r = { fired = {}, gun = 0 }
		A.ai[name] = r
	end
	return r
end

-- The real loadout minus what the AI fired (entries at 0 dropped, as DCS does).
local function adjusted(real, r)
	local out, gun = {}, r.gun or 0
	for _, item in ipairs(real or {}) do
		local desc = item.desc or {}
		local n = item.count or 0
		if desc.category == CAT.SHELL then
			local take = math.min(n, math.floor(gun))
			n, gun = n - take, gun - take
		else
			n = n - (r.fired[desc.typeName or "?"] or 0)
		end
		if n > 0 then
			out[#out + 1] = { count = n, desc = item.desc }
		end
	end
	return out
end
A.adjusted = adjusted

local origGetAmmo = Unit and Unit.getAmmo
if C.aiAmmo and origGetAmmo then
	local ok = pcall(function()
		Unit.getAmmo = function(self)
			local real = origGetAmmo(self)
			local okN, name = pcall(Unit.getName, self)
			local r = okN and name and A.ai[name]
			if not r then
				return real
			end
			return adjusted(real, r)
		end
	end)
	A.wrapped = ok
end

local function realCount(unit, typeName)
	local n = 0
	for _, item in ipairs((origGetAmmo and origGetAmmo(unit)) or {}) do
		if item.desc and item.desc.typeName == typeName then
			n = n + (item.count or 0)
		end
	end
	return n
end

local function aiShot(e)
	local unit = e.initiator
	if not C.aiAmmo or not e.weapon or not isAiAircraft(unit) then
		return
	end
	local okD, desc = pcall(e.weapon.getDesc, e.weapon)
	if not okD or type(desc) ~= "table" or desc.category == CAT.SHELL then
		return
	end
	local r = aiRecord(unit, true)
	local key = desc.typeName or "?"
	local fired = r.fired[key] or 0
	-- Counted up to the real loadout only (the count never goes below zero); a weapon is never removed.
	if fired < realCount(unit, key) then
		r.fired[key] = fired + 1
	end
	A.stats.aiShots = A.stats.aiShots + 1
end

local function aiGun(e, starting)
	local unit = e.initiator
	if not C.aiAmmo or not isAiAircraft(unit) then
		return
	end
	local r = aiRecord(unit, true)
	if starting then
		r.gunStart = now()
	elseif r.gunStart then
		r.gun = (r.gun or 0) + (now() - r.gunStart) * C.gunRate
		r.gunStart = nil
	end
end

local function aiForget(unit)
	local okN, name = pcall(unit.getName, unit)
	if okN and name then
		A.ai[name] = nil
	end
end

-- Go home when nothing is left to attack with (called from MOOSE's out-of-ammo events).
function A.goHome(fg)
	if not C.aiAmmo or not fg or not fg.isAI then
		return false
	end
	local okA, now0 = pcall(fg.GetAmmoTot, fg)
	local start = fg.ammo
	if not okA or type(now0) ~= "table" or type(start) ~= "table" then
		return false
	end
	local function attack(a)
		return (a.MissilesAG or 0) + (a.MissilesAS or 0) + (a.Bombs or 0) + (a.Rockets or 0) + (a.Torpedos or 0)
	end
	local striker = attack(start) > 0
	local spent = striker and attack(now0) == 0 or (not striker and (start.MissilesAA or 0) > 0 and (now0.MissilesAA or 0) == 0)
	if not spent or fg.rcAceHome then
		return false
	end
	fg.rcAceHome = true
	fg.rcReason = "out of weapons (Ace Combat: real AI loadout)"
	A.stats.aiHome = A.stats.aiHome + 1
	local base = fg.destbase or fg.homebase
	pcall(fg.__RTB, fg, -5, base)
	return true
end

if C.aiAmmo and FLIGHTGROUP then
	for _, ev in ipairs({ "OutOfMissilesAA", "OutOfMissilesAG", "OutOfBombs", "OutOfRockets", "OutOfAmmo" }) do
		local key = "onafter" .. ev
		local orig = FLIGHTGROUP[key]
		FLIGHTGROUP[key] = function(self, ...)
			local okH, home = pcall(A.goHome, self)
			if okH and home then
				return
			end
			if orig then
				return orig(self, ...)
			end
		end
	end
	A.hooked = true
end

local handler = {}
function handler:onEvent(e)
	local ok, err = pcall(function()
		local id = e.id
		local ev = world.event
		if id == ev.S_EVENT_SHOT then
			aiShot(e)
			onShot(e)
		elseif ev.S_EVENT_SHOOTING_START and id == ev.S_EVENT_SHOOTING_START then
			aiGun(e, true)
		elseif ev.S_EVENT_SHOOTING_END and id == ev.S_EVENT_SHOOTING_END then
			aiGun(e, false)
		elseif id == ev.S_EVENT_BIRTH or id == ev.S_EVENT_PLAYER_ENTER_UNIT then
			local unit = e.initiator
			if unit and unit.getPlayerName then
				-- Dynamic slots: the player name can arrive a moment after the birth.
				timer.scheduleFunction(function()
					if unit:isExist() then
						track(unit)
					end
				end, nil, now() + 1)
			end
		elseif id == ev.S_EVENT_LAND then
			if e.initiator and isAiAircraft(e.initiator) then
				aiForget(e.initiator) -- rearmed on the ground (or despawned by its airwing)
				return
			end
			local rec = recordOf(e.initiator)
			if rec and ownPlace(e.initiator, e.place) then
				refill(rec, e.initiator, "RESUPPLY COMPLETE")
			end
		elseif id == ev.S_EVENT_TAKEOFF then
			local rec = recordOf(e.initiator)
			if rec and ownPlace(e.initiator, e.place) then
				refill(rec, e.initiator, "WEAPONS FREE")
			end
		elseif id == ev.S_EVENT_PLAYER_LEAVE_UNIT or id == ev.S_EVENT_EJECTION or id == ev.S_EVENT_CRASH
			or id == ev.S_EVENT_PILOT_DEAD or (ev.S_EVENT_UNIT_LOST and id == ev.S_EVENT_UNIT_LOST)
			or id == ev.S_EVENT_DEAD then
			forget(e.initiator)
			if e.initiator then
				aiForget(e.initiator)
			end
		end
	end)
	if not ok then
		log("event " .. tostring(e and e.id) .. " failed: " .. tostring(err))
	end
end

world.addEventHandler(handler)
A.handler = handler

-- AMMO LOW reminders: checked every 30 s, sent every lowReminder seconds per pilot.
function A.tick(_, t)
	pcall(function()
		for name, rec in pairs(A.pilots) do
			local unit = Unit.getByName(name)
			if not unit or not unit:isExist() then
				A.pilots[name] = nil
			else
				if not remindLow(rec, false) then
					showCounter(rec)
				end
			end
		end
	end)
	return (t or now()) + 30
end
timer.scheduleFunction(A.tick, nil, now() + 30)

-- Players already in a slot when the script loads (single player: the mission starts with one).
local function scan()
	for _, side in ipairs({ coalition.side.BLUE, coalition.side.RED }) do
		for _, unit in ipairs(coalition.getPlayers(side) or {}) do
			pcall(track, unit)
		end
	end
end
timer.scheduleFunction(function()
	pcall(scan)
end, nil, now() + 2)

local names = {}
for _, lo in ipairs(C.loadouts) do
	names[#names + 1] = lo.name
end
log(string.format("loaded (loadouts: %s; default %s; rearm=%s; AMMO LOW every %ds)",
	table.concat(names, ", "), C.loadouts[C.defaultLoadout].name, tostring(C.rearm), C.lowReminder))
