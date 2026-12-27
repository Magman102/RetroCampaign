-- rc_support: tankers and AEW&C that players can find and move
-- (docs/research/f10_qol_ideas.md ideas 10 and 9).
--
-- Idea 10, radios: every tanker squadron of a side gets its own A/A TACAN channel
-- (Y band) and UHF frequency, every AEW&C squadron its own frequency, counted up in
-- squadron order so they stay the same across restarts. rc_air puts them on each
-- mission (AUFTRAG:SetTACAN / SetRadio; MOOSE switches them on when the flight
-- starts the mission, OPSGROUP :113890). F10 Campaign > Support lists the side's
-- tankers and AEW&C: callsign, type, boom or probe, TACAN, frequency, station, time left.
--
-- Idea 9, tanker by map mark: a pilot of the side writes "tanker" into a coalition
-- map mark (optionally "tanker 090 30 FL220", a callsign, "boom"/"probe" or "#2" for the
-- list number). The nearest matching tanker flies there. Owner decision D3: anywhere the
-- player wants, no stand-off from the front or SAMs. The station is pinned for that
-- base: the next AI tanker for it flies the player's racetrack until the pin expires
-- (tankerMarks.pinHours) or "tanker reset". The pinned racetrack is drawn for the
-- own coalition only (owner D4). A tanker shot down on a pinned station drops the pin.
-- The commander still decides when tankers fly; players decide where.
--
-- Moving a flying tanker: MOOSE does not re-route a running TANKER orbit (FLIGHTGROUP
-- updates moving orbits only for ORBIT/RECOVERYTANKER/CAP/AWACS, Moose_.lua :104157),
-- so a new AUFTRAG:NewTANKER is added to the same flight group (OPSGROUP:AddMission
-- :113231) and the old mission is cancelled (AUFTRAG:Cancel -> the group finishes it
-- and takes the next queued one). NOT TESTED IN DCS.
-- Checked against Moose_.lua: AUFTRAG:NewTANKER :90614, SetTACAN :91770, SetRadio
-- :91764, SetDuration, GetOpsGroups :92246, Cancel, OPSGROUP:AddMission :113231,
-- GetCallsignName :117018, GetVec2 :111584, COORDINATE:NewFromVec2.
--
-- F10 tankers (Foothold's dynamic Arco / Texaco, zoneCommanderv2 :107687): started in
-- the air where a player puts an F10 map mark, at any time, no menu step ("tanker boom
-- 090 30 FL200"; owner: not tied to bases; the same mark again moves it). One boom, one
-- drogue and one IL-78M (the IL-76 tanker, any faction) per side at a time,
-- independent of the commander's (no squadron, no package), free. Own TACAN and
-- frequency (shop.tanker), unlimited fuel; it stays until shot down or sent home and
-- does not come back after a restart (owner). Players control it from F10 Campaign >
-- Support > <tanker> controls: racetrack, altitude, speed, send home; and by map mark.
-- F10 Campaign > Support is the one support menu (owner): a status page grouped by
-- base (JTACs too), the map-mark commands and the F10 tanker controls; each JTAC's menu is on the F10 menu itself (rc_jtac). A player within 5 NM of any tanker of his
-- side is told its TACAN, frequency and altitude once (idea 34, Foothold's
-- proximity watch).
-- Raw DCS API: coalition.addGroup (air start, Tanker + Orbit tasks), controller
-- setTask (Mission route to the new orbit), setCommand ActivateBeacon (TACAN, as
-- Foothold :7590), SetUnlimitedFuel, SetInvisible, SetImmortal. NOT TESTED IN DCS.
-- Cost: one timer every 30 s over the active packages (tens); marks drawn on change.

RC.support = {}
local P = RC.support
local D = RC.dcs
local S = RC.state

local NM = 1852
local FT = 0.3048

P.channels = {} -- squadron id -> { tacan = n, morse = "TK1", mhz = 251.0, kind = "tanker"|"awacs" }
P.lastMove = {} -- pin key -> time of the last move (cooldown)
P.playerMove = {} -- player name -> time of the player's last move
P.drawn = {} -- pin key -> { ids = {...}, signature = "..." }
P.announced = {} -- mission -> true once its flight was reported airborne
P.stats = { moves = 0, rejected = 0, pinsDropped = 0, retasked = 0 }

local SUPPORT_TASK = { REFUELING = true, AEWC = true, RECOVERY = true }

-- Boom or probe-and-drogue by DCS type (the data file does not say).
local REFUEL_SYSTEM = {
	["KC-135"] = "boom", ["KC135MPRS"] = "probe", ["KC130"] = "probe", ["KC130J"] = "probe",
	["KC_10_Extender"] = "boom and probe", ["KC_10_Extender_D"] = "probe", ["IL-78M"] = "probe",
	["S-3B Tanker"] = "probe", ["A6E"] = "probe",
}

local function cfg()
	return RC.config.support
end

local function shopCfgOf()
	return RC.config.shop.tanker
end

local function markCfg()
	return RC.config.tankerMarks
end

local function pins()
	S.support = S.support or { pins = {} }
	S.support.pins = S.support.pins or {}
	return S.support.pins
end

local function elapsed()
	return RC.persist and RC.persist.elapsed and RC.persist.elapsed() or D.now()
end

local function dcsTypeOf(sq)
	local info = sq and S.data.unitTypes.aircraft[sq.aircraft]
	return info and info.dcsType or (sq and sq.aircraft) or "?"
end

function P.refuelSystem(dcsType)
	return REFUEL_SYSTEM[dcsType] or "probe"
end

-- What a receiver needs, in players' words: "boom", "drogue", "boom and drogue".
local function systemName(dcsType)
	return (string.gsub(P.refuelSystem(dcsType), "probe", "drogue"))
end
P.systemName = systemName

local function isTanker(sq)
	return sq.primaryTask == "REFUELING"
end

local function isAwacs(sq)
	return sq.primaryTask == "AEWC"
end

---------------------------------------------------------------------------
-- Idea 10: channels
---------------------------------------------------------------------------

-- Channels for every tanker and AEW&C squadron, in squadron id order per side.
function P.assign()
	local c = cfg()
	for _, side in ipairs({ "blue", "red" }) do
		local tankers, awacs = {}, {}
		for _, sq in ipairs(S.squadronList) do
			if sq.side == side then
				if isTanker(sq) then
					tankers[#tankers + 1] = sq
				elseif isAwacs(sq) then
					awacs[#awacs + 1] = sq
				end
			end
		end
		table.sort(tankers, function(a, b) return tostring(a.id) < tostring(b.id) end)
		table.sort(awacs, function(a, b) return tostring(a.id) < tostring(b.id) end)
		for i, sq in ipairs(tankers) do
			P.channels[sq.id] = {
				kind = "tanker",
				tacan = c.tacan[side] + i - 1,
				morse = ((side == "blue") and "TK" or "TR") .. string.sub("123456789ABCDEFGHJKLMNPQRSTUVWXYZ", i, i),
				mhz = c.tankerMHz[side] + (i - 1) * c.step,
			}
		end
		for i, sq in ipairs(awacs) do
			P.channels[sq.id] = { kind = "awacs", mhz = c.awacsMHz[side] + (i - 1) * c.step }
		end
	end
end

function P.channelOf(sq)
	if not sq then
		return nil
	end
	if not P.channels[sq.id] and (isTanker(sq) or isAwacs(sq)) then
		P.assign()
	end
	return P.channels[sq.id]
end

local function am()
	return (radio and radio.modulation and radio.modulation.AM) or 0
end

-- Called by rc_air for every support mission it builds.
function P.equip(mission, sq)
	if not cfg().enabled then
		return
	end
	local ch = P.channelOf(sq)
	if not ch then
		return
	end
	if ch.tacan and mission.SetTACAN then
		pcall(mission.SetTACAN, mission, ch.tacan, ch.morse, nil, cfg().tacan.band)
	end
	if ch.mhz and mission.SetRadio then
		pcall(mission.SetRadio, mission, ch.mhz, am())
	end
	mission.rcChannel = ch
end

---------------------------------------------------------------------------
-- Pins (player stations)
---------------------------------------------------------------------------

function P.pinKey(side, cpId)
	return side .. "|" .. tostring(cpId)
end

-- The pinned station for a base, or nil (expired pins are dropped here).
function P.pinFor(side, cpId)
	local key = P.pinKey(side, cpId)
	local pin = pins()[key]
	if pin and elapsed() - (pin.at or 0) > markCfg().pinHours * 3600 then
		P.dropPin(key, "expired")
		return nil
	end
	return pin
end

local function racetrackEnd(pin)
	local h = math.rad(pin.heading)
	return { x = pin.pos.x + math.cos(h) * pin.leg * NM, y = pin.pos.y + math.sin(h) * pin.leg * NM }
end

local function undraw(key)
	local item = P.drawn[key]
	if item then
		for _, id in ipairs(item.ids) do
			D.removeMark(id)
		end
		P.drawn[key] = nil
	end
end

local function sideColor(side)
	return (side == "blue") and RC.colors.blue or RC.colors.red
end

-- The pinned racetrack, own coalition only: the two legs, both ends, a label.
local function draw(key, pin)
	if not markCfg().draw then
		return
	end
	local signature = string.format("%.0f|%.0f|%.0f|%.0f|%s", pin.pos.x, pin.pos.y, pin.heading, pin.leg, tostring(pin.label))
	local item = P.drawn[key]
	if item and item.signature == signature then
		return
	end
	undraw(key)
	local side = pin.side
	local coa = D.sideId(side)
	local color = sideColor(side)
	local a, b = pin.pos, racetrackEnd(pin)
	-- The two long sides of the racetrack, 4 NM apart (DCS flies it about that wide).
	local h = math.rad(pin.heading + 90)
	local off = { x = math.cos(h) * 2 * NM, y = math.sin(h) * 2 * NM }
	local ids = {}
	local function add(id)
		if id then
			ids[#ids + 1] = id
		end
	end
	add(D.drawLine({ x = a.x + off.x, y = a.y + off.y }, { x = b.x + off.x, y = b.y + off.y }, color, 1, coa))
	add(D.drawLine({ x = a.x - off.x, y = a.y - off.y }, { x = b.x - off.x, y = b.y - off.y }, color, 1, coa))
	add(D.drawCircle(a, 2 * NM, color, RC.colors.none, 1, coa))
	add(D.drawCircle(b, 2 * NM, color, RC.colors.none, 1, coa))
	add(D.drawText({ x = a.x + off.x * 2, y = a.y + off.y * 2 }, pin.label or "Tanker station", color, RC.colors.labelBack, 12, coa))
	P.drawn[key] = { ids = ids, signature = signature }
end

function P.dropPin(key, why)
	local pin = pins()[key]
	if not pin then
		return
	end
	pins()[key] = nil
	undraw(key)
	P.stats.pinsDropped = P.stats.pinsDropped + 1
	S.touch()
	D.log("support: tanker station " .. key .. " no longer pinned (" .. tostring(why) .. ")")
	if why ~= "expired" and why ~= "reset" then
		D.try("outTextForCoalition", trigger.action.outTextForCoalition, D.sideId(pin.side),
			"Tanker station set by " .. tostring(pin.by or "a player") .. " dropped: " .. tostring(why) .. ". The AI picks its own again.", 20)
	end
end

---------------------------------------------------------------------------
-- What is up: the side's support flights
---------------------------------------------------------------------------

local function bearingDistance(from, to)
	local dx, dy = to.x - from.x, to.y - from.y
	local brg = math.deg(math.atan2(dy, dx)) % 360
	return brg, math.sqrt(dx * dx + dy * dy)
end

local function nearestOwnBase(side, pos)
	local best, bestD = nil, math.huge
	for _, cp in ipairs(RC.theater.cpsOf(side)) do
		if cp.type ~= "offmap" then
			local _, d = bearingDistance(cp.pos, pos)
			if d < bestD then
				best, bestD = cp, d
			end
		end
	end
	return best
end

-- The mission's flight groups that are alive in DCS (MOOSE assigns them before they
-- spawn; OPSGROUP:IsAlive :112005 is false until then).
local function groupsOf(mission)
	local ok, list = pcall(mission.GetOpsGroups, mission)
	local out = {}
	if ok and type(list) == "table" then
		for _, og in pairs(list) do
			local okAlive, isAlive = true, true
			if og.IsAlive then
				okAlive, isAlive = pcall(og.IsAlive, og)
			end
			if okAlive and isAlive then
				out[#out + 1] = og
			end
		end
	end
	return out
end

local function callsignOf(mission)
	for _, og in ipairs(groupsOf(mission)) do
		local ok, name = pcall(og.GetCallsignName, og, true)
		-- (MOOSE answers "Ghostrider11" when it has no live element yet)
		if ok and type(name) == "string" and name ~= "" and name ~= "Ghostrider11" then
			return name
		end
	end
	return nil
end

local function positionOf(mission)
	for _, og in ipairs(groupsOf(mission)) do
		local ok, v = pcall(og.GetVec2, og)
		if ok and type(v) == "table" and v.x then
			return { x = v.x, y = v.y }
		end
	end
	return nil
end

-- The support flights of a side: { entry, mission, sq, task } in a stable order.
function P.flights(side, tasks)
	local out = {}
	for _, entry in ipairs(RC.air.active) do
		local package = entry.package
		if package.side == side and SUPPORT_TASK[package.task] and not entry.cancelled then
			for _, mission in ipairs(entry.missions or {}) do
				if SUPPORT_TASK[mission.rcTask] and (not tasks or tasks[mission.rcTask]) then
					out[#out + 1] = { entry = entry, mission = mission, sq = S.squadrons[mission.rcSquadron], task = mission.rcTask }
				end
			end
			-- Not launched yet: the package's support flight, still without a mission.
			if not entry.launched then
				for _, flight in ipairs(package.flights) do
					if SUPPORT_TASK[flight.task] and (not tasks or tasks[flight.task]) then
						out[#out + 1] = { entry = entry, sq = S.squadrons[flight.squadron], task = flight.task }
					end
				end
			end
		end
	end
	return out
end

local TASK_NAME = { REFUELING = "Tanker", AEWC = "AEW&C", RECOVERY = "Recovery tanker" }

-- Groups status items under "== <base> ==" headings, bases by name. An item is
-- { base = cp (or nil), pos = { x, y } (its nearest own base is used), lines = { ... } }.
function P.grouped(side, items)
	local groups, order = {}, {}
	for _, item in ipairs(items) do
		local base = item.base or (item.pos and nearestOwnBase(side, item.pos))
		local name = base and base.name or "Elsewhere"
		if not groups[name] then
			groups[name] = {}
			order[#order + 1] = name
		end
		for _, line in ipairs(item.lines) do
			table.insert(groups[name], line)
		end
	end
	table.sort(order)
	local out = {}
	for _, name in ipairs(order) do
		out[#out + 1] = ""
		out[#out + 1] = "== " .. name .. " =="
		for _, line in ipairs(groups[name]) do
			out[#out + 1] = line
		end
	end
	return out
end

-- A commander's tanker or AEW&C: #n, what, radios, station, time.
local function describe(f, index)
	local sq, mission, entry = f.sq, f.mission, f.entry
	local dcsType = dcsTypeOf(sq)
	local ch = (mission and mission.rcChannel) or P.channelOf(sq)
	local name = mission and callsignOf(mission)
	local lines = {}
	lines[1] = string.format("#%d %s%s, %s%s", index, TASK_NAME[f.task] or f.task, name and (" " .. name) or "", dcsType,
		f.task ~= "AEWC" and (" (" .. systemName(dcsType) .. ")") or "")
	local radios = {}
	if ch and ch.tacan then
		radios[#radios + 1] = string.format("TACAN %d%s %s", ch.tacan, cfg().tacan.band, ch.morse)
	end
	if ch and ch.mhz then
		radios[#radios + 1] = string.format("%.3f AM", ch.mhz)
	end
	if #radios > 0 then
		lines[#lines + 1] = "    " .. table.concat(radios, "  |  ")
	end
	local where = {}
	local station = mission and mission.rcStation
	-- Its base: the base it serves, else its squadron's, else the nearest to its station.
	local cp = entry.package.target
	local base = (cp and cp.owner == entry.package.side and cp.type ~= "offmap" and cp.pos) and cp or nil
	local home = sq and S.cps[sq.cp]
	if not base and not station and home and home.owner == entry.package.side then
		base = home
	end
	if station then
		base = base or nearestOwnBase(entry.package.side, station.pos)
		where[#where + 1] = string.format("FL%03d", math.floor((station.altFt or 0) / 100 + 0.5))
		if base then
			local brg, d = bearingDistance(base.pos, station.pos)
			where[#where + 1] = string.format("station %03.0f/%.0f NM", brg, d / NM)
		end
		if station.pinnedBy then
			where[#where + 1] = "set by " .. station.pinnedBy
		end
	end
	if not entry.launched then
		where[#where + 1] = string.format("launches in %d min", math.max(0, math.floor((entry.at - D.now()) / 60)))
	elseif mission then
		local duration = mission.rcDuration or 3600
		local left = duration - (D.now() - (entry.launchedAt or D.now()))
		where[#where + 1] = string.format("%s, %d min left", #groupsOf(mission) > 0 and "airborne" or "starting up", math.max(0, math.floor(left / 60)))
	end
	if #where > 0 then
		lines[#lines + 1] = "    " .. table.concat(where, "  |  ")
	end
	return { base = base, pos = station and station.pos, lines = lines }
end

-- F10 Campaign > Support > Status: everything up, grouped by base, then what can be
-- called by map mark.
function P.list(side)
	local parts = { "SUPPORT, " .. string.upper(side) .. " SIDE" }
	local items = {}
	local list = P.flights(side)
	for i, f in ipairs(list) do
		items[#items + 1] = describe(f, i)
	end
	for j, rec in ipairs(P.shopList and P.shopList(side) or {}) do
		items[#items + 1] = P.shopItem(rec, #list + j)
	end
	for _, item in ipairs(RC.jtac and RC.jtac.statusItems and RC.jtac.statusItems(side) or {}) do
		items[#items + 1] = item
	end
	if #items == 0 then
		parts[#parts + 1] = ""
		parts[#parts + 1] = "Nothing up or planned right now."
	end
	for _, line in ipairs(P.grouped(side, items)) do
		parts[#parts + 1] = line
	end
	parts[#parts + 1] = ""
	parts[#parts + 1] = "== By map mark, any time =="
	for _, line in ipairs(P.readyLines(side)) do
		parts[#parts + 1] = line
	end
	local n = 0
	for _, pin in pairs(pins()) do
		if pin.side == side then
			n = n + 1
		end
	end
	if n > 0 then
		parts[#parts + 1] = string.format("  Tanker stations set by players: %d (drawn on the F10 map)", n)
	end
	parts[#parts + 1] = "  \"help\" in a map mark lists every command."
	return table.concat(parts, "\n")
end

-- What can be called now: F10 tankers, JTAC, strike and markers (rc_shop).
function P.readyLines(side)
	local out = {}
	if RC.config.shop.enabled and shopCfgOf().enabled and cfg().enabled then
		local parts = {}
		for _, kind in ipairs(P.SHOP_KINDS) do
			local t = P.shopTypeFor(side, kind)
			if t then
				local ok, reason = P.shopCan(side, kind)
				local state = ok and "ready" or (P.shop[side][kind] and "up") or "not yet"
				if not ok and not P.shop[side][kind] then
					local at = P.shopDown[side .. "|" .. kind]
					if at and at > D.now() then
						state = string.format("next in %d min", math.ceil((at - D.now()) / 60))
					end
				end
				parts[#parts + 1] = (kind == "il78") and ("IL-78M " .. state) or string.format("%s (%s) %s", kind, t.name, state)
			end
		end
		if #parts > 0 then
			out[#out + 1] = "  F10 tankers: " .. table.concat(parts, ", ")
		end
	end
	if RC.jtac and RC.jtac.readyLine then
		out[#out + 1] = "  " .. RC.jtac.readyLine(side)
	end
	if RC.shop and RC.shop.readyLines then
		for _, line in ipairs(RC.shop.readyLines(side)) do
			out[#out + 1] = "  " .. line
		end
	end
	return out
end

---------------------------------------------------------------------------
-- Idea 9: moving a tanker
---------------------------------------------------------------------------

-- Replaces a flying tanker's mission by one at the new station. Returns true if done.
function P.retask(entry, mission, station)
	local groups = groupsOf(mission)
	if #groups == 0 then
		return false
	end
	local remaining = math.max(markCfg().minRemainingSeconds,
		(mission.rcDuration or 3600) - (D.now() - (entry.launchedAt or D.now())))
	local new = AUFTRAG:NewTANKER(COORDINATE:NewFromVec2({ x = station.pos.x, y = station.pos.y }), station.altFt, nil,
		station.heading, station.leg)
	new:SetDuration(remaining)
	RC.air.supportReactions(new)
	local ch = mission.rcChannel
	if ch then
		if ch.tacan then
			new:SetTACAN(ch.tacan, ch.morse, nil, cfg().tacan.band)
		end
		if ch.mhz then
			new:SetRadio(ch.mhz, am())
		end
	end
	new.rcTask, new.rcEntry, new.rcSquadron, new.rcChannel = mission.rcTask, entry, mission.rcSquadron, ch
	new.rcStation, new.rcDuration = station, remaining
	for _, og in ipairs(groups) do
		og:AddMission(new)
	end
	pcall(mission.Cancel, mission)
	for i, m in ipairs(entry.missions) do
		if m == mission then
			entry.missions[i] = new
		end
	end
	P.announced[new] = true
	P.stats.retasked = P.stats.retasked + 1
	return true
end

local function parseArgs(args)
	local out = { words = {} }
	local numbers = {}
	for _, w in ipairs(args) do
		local fl = string.match(w, "^fl(%d%d%d?)$")
		local index = string.match(w, "^#(%d+)$")
		if fl then
			out.altFt = tonumber(fl) * 100
		elseif index then
			out.index = tonumber(index)
		elseif tonumber(w) then
			numbers[#numbers + 1] = tonumber(w)
		else
			out.words[#out.words + 1] = w
		end
	end
	-- Numbers: heading, then leg. A single number from 1 to 9 is the list number.
	if #numbers == 1 and numbers[1] >= 1 and numbers[1] <= 9 and numbers[1] == math.floor(numbers[1]) and not out.index then
		out.index = numbers[1]
	else
		if numbers[1] and numbers[1] >= 0 and numbers[1] <= 360 then
			out.heading = math.floor(numbers[1]) % 360
		end
		if numbers[2] and numbers[2] > 0 then
			out.leg = numbers[2]
		end
	end
	return out
end

local function matches(f, word, index, i)
	if index then
		return index == i
	end
	if not word then
		return true
	end
	local dcsType = dcsTypeOf(f.sq)
	if word == "drogue" then
		word = "probe"
	end
	if word == "f10" then
		return false
	end
	if word == "boom" or word == "probe" then
		return string.find(P.refuelSystem(dcsType), word, 1, true) ~= nil
	end
	local name = f.mission and callsignOf(f.mission)
	return (name and string.find(string.lower(name), word, 1, true) ~= nil)
		or string.find(string.lower(dcsType), word, 1, true) ~= nil
end

P.parseArgs = parseArgs
local KIND_WORD = { boom = "boom", drogue = "drogue", probe = "drogue", il78 = "il78", il76 = "il78",
	["il-78"] = "il78", ["il-76"] = "il78" }

-- Mark command "tanker ...". Returns the reply.
--   tanker boom|drogue|il78 [hdg] [leg] [FLxxx]  the side's F10 tanker of that kind:
--                                                 started at the mark, or moved there
--   tanker [hdg] [leg] [FLxxx] [#n | callsign]    moves the nearest tanker of the side
--   tanker reset                                  the commander's station back to the AI
function P.markTanker(ctx)
	local c = markCfg()
	local args = parseArgs(ctx.args)
	local kind = KIND_WORD[args.words[1] or ""]
	if kind then
		return P.markShopKind(ctx, kind, args)
	end
	if not c.enabled then
		return "Moving tankers by map mark is switched off on this server."
	end
	if c.who == "pilots" and (not ctx.player or ctx.helicopter) then
		P.stats.rejected = P.stats.rejected + 1
		return "Only a pilot in an aeroplane can move a tanker."
	end
	local side = ctx.side
	local reset = args.words[1] == "reset" or args.words[1] == "ai"
	local word = (not reset) and args.words[1] or args.words[2]
	-- The side's tankers (the list order of Campaign > Support, tankers only).
	local all = P.flights(side)
	local candidates = {}
	for i, f in ipairs(all) do
		if f.task == "REFUELING" and matches(f, word, args.index, i) then
			candidates[#candidates + 1] = f
		end
	end
	-- The side's F10 tankers, numbered after the commander's in the Support list.
	for j, rec in ipairs(P.shopList and P.shopList(side) or {}) do
		local system = P.refuelSystem(rec.dcsType)
		local ok
		if args.index then
			ok = args.index == #all + j
		elseif not word or word == "f10" or word == rec.kind or ((word == "il76" or word == "il-78") and rec.kind == "il78") then
			ok = true
		elseif word == "boom" then
			ok = string.find(system, "boom", 1, true) ~= nil
		elseif word == "probe" or word == "drogue" then
			ok = rec.kind == "drogue" or string.find(system, "probe", 1, true) ~= nil
		else
			ok = string.find(string.lower(rec.dcsType .. " " .. rec.typeName), word, 1, true) ~= nil
		end
		if ok then
			local okU, unit = pcall(Unit.getByName, rec.unit)
			local p = okU and unit and unit:getPoint()
			candidates[#candidates + 1] = { shop = rec, at = p and { x = p.x, y = p.z } or rec.station.pos }
		end
	end
	if #candidates == 0 then
		P.stats.rejected = P.stats.rejected + 1
		return "No tanker of yours " .. (word and ("matching '" .. word .. "' ") or "") .. "is up or planned. Your own one: \"tanker boom 090 30 FL200\" (or drogue, il78)."
	end
	-- The nearest one to the mark.
	local best, bestD = nil, math.huge
	for _, f in ipairs(candidates) do
		local at = f.at or (f.mission and (positionOf(f.mission) or (f.mission.rcStation and f.mission.rcStation.pos))) or f.entry.package.target.pos
		local _, d = bearingDistance(at, ctx.pos)
		if d < bestD then
			best, bestD = f, d
		end
	end
	if best.shop then
		return P.markShopTanker(ctx, best.shop, args, reset)
	end
	local entry = best.entry
	local key = P.pinKey(side, entry.package.target.id)
	if reset then
		if not pins()[key] then
			return "That tanker is already on the AI's own station."
		end
		P.dropPin(key, "reset")
		return "Tanker station given back to the AI; the next tanker for " .. tostring(entry.package.target.name) .. " picks its own."
	end
	local now = D.now()
	local wait = math.max((P.lastMove[key] or -1e9) + c.cooldownSeconds - now,
		(ctx.player and P.playerMove[ctx.player] or -1e9) + c.playerCooldownSeconds - now)
	if wait > 0 then
		P.stats.rejected = P.stats.rejected + 1
		return string.format("That tanker was moved a moment ago; next move in %d min.", math.ceil(wait / 60))
	end
	local old = best.mission and best.mission.rcStation
	local leg = math.max(5, math.min(c.maxLegNm, args.leg or (old and old.leg) or c.defaultLegNm))
	local station = {
		pos = { x = ctx.pos.x, y = ctx.pos.y },
		heading = args.heading or (old and old.heading) or 90,
		leg = leg,
		altFt = args.altFt or (old and old.altFt) or 22000,
	}
	local name = (best.mission and callsignOf(best.mission)) or dcsTypeOf(best.sq)
	local ch = (best.mission and best.mission.rcChannel) or P.channelOf(best.sq)
	local label = string.format("%s%s, set by %s", name, (ch and ch.tacan) and string.format(" TACAN %d%s", ch.tacan, cfg().tacan.band) or "",
		tostring(ctx.player or "a player"))
	station.pinnedBy = ctx.player or "a player"
	pins()[key] = {
		side = side, pos = station.pos, heading = station.heading, leg = station.leg, altFt = station.altFt,
		by = station.pinnedBy, at = elapsed(), label = label, cp = entry.package.target.id,
	}
	S.touch()
	draw(key, pins()[key])
	P.lastMove[key] = now
	if ctx.player then
		P.playerMove[ctx.player] = now
	end
	P.stats.moves = P.stats.moves + 1
	local from = best.mission and positionOf(best.mission)
	local moved, note = false, " It has not launched yet and will fly there when it does."
	if best.mission then
		moved = P.retask(entry, best.mission, station)
		note = ""
		if not moved then
			-- MOOSE has not spawned it yet: moved as soon as it has (P.tick).
			entry.pendingStation = station
			best.mission.rcStation = station
			note = " It is still starting up and will go there once airborne."
		end
	end
	local distance = from and string.format(", %.0f NM away", (select(2, bearingDistance(from, station.pos))) / NM) or ""
	local text = string.format("%s moving to the new station%s: heading %03d, %d NM leg, FL%03d.%s", name, distance,
		station.heading, station.leg, math.floor(station.altFt / 100 + 0.5), note)
	D.try("outTextForCoalition", trigger.action.outTextForCoalition, D.sideId(side),
		string.format("Tanker %s moved by %s.", name, tostring(ctx.player or "a player")), 15)
	return text
end

---------------------------------------------------------------------------
-- F10 tankers (bought from Campaign > Request support, rc_shop)
---------------------------------------------------------------------------

P.shop = { blue = {}, red = {} } -- side -> kind ("boom" | "drogue") -> live record
P.shopDown = {} -- "side|kind" -> time another may be requested after a loss
P.shopMenus = { blue = {}, red = {} } -- side -> kind -> its controls submenu
P.supportMenus = {} -- side -> Campaign > Support
P.serial = 0
P.SHOP_KINDS = { "boom", "drogue", "il78" }
P.near = {} -- player name -> tanker key -> true once told (cleared beyond shop.near.resetNm)

local shopCfg = shopCfgOf

-- The faction's tanker of a kind: { dcsType, name, fuel } or nil. "il78": the IL-78M
-- for any faction (owner asked for an IL-76 tanker option).
function P.shopTypeFor(side, kind)
	if kind == "il78" then
		if not shopCfg().il78 then
			return nil
		end
		local info = S.data.unitTypes.aircraft["IL-78M"]
		return { dcsType = "IL-78M", name = "IL-78M", fuel = info and info.fuelMax or 90000 }
	end
	local faction = S.data.factions[side] or {}
	local have, order = {}, {}
	for _, name in ipairs(faction.tankers or {}) do
		local info = S.data.unitTypes.aircraft[name]
		if info and info.dcsType and not have[info.dcsType] then
			have[info.dcsType] = { dcsType = info.dcsType, name = info.name or name, fuel = info.fuelMax }
			order[#order + 1] = info.dcsType
		end
	end
	for _, dcsType in ipairs(shopCfg().prefer[kind] or {}) do
		if have[dcsType] then
			return have[dcsType]
		end
	end
	local want = (kind == "boom") and "boom" or "probe"
	for _, dcsType in ipairs(order) do
		if string.find(P.refuelSystem(dcsType), want, 1, true) then
			return have[dcsType]
		end
	end
	return nil
end

function P.shopChannel(side, kind)
	local c = shopCfg()
	return { tacan = c.tacan[side][kind], morse = c.morse[side][kind], mhz = c.mhz[side][kind] }
end

-- A/A TACAN channel -> Hz (UTILS.TACANToFrequency, Moose_.lua :3119).
local function tacanHz(channel, mode)
	local a, b = 1151, 64
	if channel < 64 then
		b = 1
	end
	if mode == "Y" then
		a = (channel < 64) and 1088 or 1025
	elseif channel < 64 then
		a = 962
	end
	return (a + channel - b) * 1000000
end

local KIND_TITLE = { boom = "Boom", drogue = "Drogue", il78 = "IL-78" }
local function shopName(rec)
	if rec.kind == "il78" then
		return "IL-78M tanker (drogue)"
	end
	return string.format("%s tanker (%s)", KIND_TITLE[rec.kind] or rec.kind, rec.typeName)
end
P.shopName = shopName

-- Tanker + Orbit (circle, or race-track along heading for leg NM).
local function orbitTask(station)
	local params = { altitude = station.altFt * FT, speed = station.speedKts * 0.514444,
		point = { x = station.pos.x, y = station.pos.y } }
	if (station.leg or 0) > 0 then
		params.pattern = "Race-Track"
		params.point2 = racetrackEnd(station)
	else
		params.pattern = "Circle"
	end
	return {
		id = "ComboTask",
		params = { tasks = {
			{ number = 1, auto = false, enabled = true, id = "Tanker", params = {} },
			{ number = 2, auto = false, enabled = true, id = "Orbit", params = params },
		} },
	}
end

local function shopDrawKey(rec)
	return "shop|" .. rec.side .. "|" .. rec.kind
end

local function drawShop(rec)
	local ch, st = rec.channel, rec.station
	draw(shopDrawKey(rec), {
		side = rec.side, pos = st.pos, heading = st.heading, leg = st.leg,
		label = string.format("%s TACAN %d%s", shopName(rec), ch.tacan, cfg().tacan.band),
	})
end

-- Fuel, protection, ROE and the TACAN, once the group is in the world.
local function applyShopCommands(rec)
	local c = shopCfg()
	local okG, group = pcall(Group.getByName, rec.group)
	if not okG or not group then
		return false
	end
	local controller = group:getController()
	if controller and controller.setCommand then
		pcall(controller.setCommand, controller, { id = "SetUnlimitedFuel", params = { value = c.unlimitedFuel == true } })
		if c.invisible then
			pcall(controller.setCommand, controller, { id = "SetInvisible", params = { value = true } })
		end
		if c.immortal then
			pcall(controller.setCommand, controller, { id = "SetImmortal", params = { value = true } })
		end
	end
	D.setGroupOption(rec.group, 0, 4) -- ROE: weapon hold
	D.setGroupOption(rec.group, 1, 2) -- reaction to threat: evade fire
	local okU, unit = pcall(Unit.getByName, rec.unit)
	if okU and unit and unit.getController and unit.getID then
		local uc = unit:getController()
		local okId, id = pcall(unit.getID, unit)
		local ch, band = rec.channel, cfg().tacan.band
		if uc and uc.setCommand and okId then
			pcall(uc.setCommand, uc, { id = "ActivateBeacon", params = {
				type = 4, system = (band == "X") and 4 or 5, -- BEACON.Type.TACAN, System.TACAN_TANKER_X / _Y
				callsign = ch.morse, frequency = tacanHz(ch.tacan, band), AA = true, unitId = id,
				channel = ch.tacan, modeChannel = band, bearing = true,
			} })
		end
	end
	return true
end

local function later(seconds, fn, ...)
	local args = { ... }
	timer.scheduleFunction(function()
		D.try("support later", fn, unpack(args))
		return nil
	end, nil, D.now() + seconds)
end

-- Can `side` have an F10 tanker of `kind` now? (rc_shop asks before it charges.)
function P.shopCan(side, kind)
	if not (cfg().enabled and RC.config.shop.enabled and shopCfg().enabled) then
		return false, "F10 tankers are switched off on this server."
	end
	local t = P.shopTypeFor(side, kind)
	if not t then
		return false, "Your side has no " .. kind .. " tanker in this campaign."
	end
	local rec = P.shop[side][kind]
	if rec then
		return false, shopName(rec) .. " is already up (F10 Campaign > Support)."
	end
	local at = P.shopDown[side .. "|" .. kind]
	if at and at > D.now() then
		return false, string.format("The last %s tanker was shot down; another one in %d min.", kind, math.ceil((at - D.now()) / 60))
	end
	return true, t
end

local function stationText(rec)
	local st = rec.station
	local track = (st.leg or 0) > 0 and string.format("racetrack %03d, %d NM leg", st.heading, st.leg) or "orbit"
	return string.format("FL%03d, %d kt, %s", math.floor(st.altFt / 100 + 0.5), st.speedKts, track)
end

local function radioText(rec)
	local ch = rec.channel
	return string.format("TACAN %d%s %s, %.3f AM", ch.tacan, cfg().tacan.band, ch.morse, ch.mhz)
end

-- Starts an F10 tanker in the air. station = { pos = {x, y}, heading, leg, altFt?,
-- speedKts?, by?, place? (a name for messages) }. Returns the record, or nil.
function P.spawnShopTanker(side, kind, station)
	local t = P.shopTypeFor(side, kind)
	if not t then
		return nil
	end
	local c = shopCfg()
	P.serial = P.serial + 1
	local rec = { side = side, kind = kind, dcsType = t.dcsType, typeName = t.name, channel = P.shopChannel(side, kind) }
	rec.group = string.format("RC|TANKER|%s|%s|%d", side, kind, P.serial)
	rec.unit = rec.group .. "|1"
	station.altFt = station.altFt or c.altitudeFt[kind]
	station.speedKts = station.speedKts or c.speedKts[kind]
	station.heading = (station.heading or 0) % 360
	station.leg = station.leg or 0
	rec.station = station
	local h = math.rad(station.heading)
	local alt, speed = station.altFt * FT, station.speedKts * 0.514444
	-- It starts 2 NM short of the station, heading along the racetrack (Foothold: 2 NM).
	local start = { x = station.pos.x - math.cos(h) * 2 * NM, y = station.pos.y - math.sin(h) * 2 * NM }
	local ok = D.try("F10 tanker " .. rec.group, coalition.addGroup, S.countryId(side), Group.Category.AIRPLANE, {
		name = rec.group, task = "Refueling", x = start.x, y = start.y,
		frequency = rec.channel.mhz, modulation = 0, communication = true,
		units = { { name = rec.unit, type = t.dcsType, x = start.x, y = start.y, alt = alt, alt_type = "BARO", speed = speed,
			heading = h, skill = "High", payload = { pylons = {}, fuel = t.fuel or 50000, flare = 0, chaff = 0, gun = 100 } } },
		route = { points = { { x = start.x, y = start.y, alt = alt, alt_type = "BARO", type = "Turning Point",
			action = "Turning Point", speed = speed, task = orbitTask(station) } } },
	})
	if not ok then
		return nil
	end
	P.shop[side][kind] = rec
	rec.spawnedAt = D.now()
	later(1, applyShopCommands, rec)
	drawShop(rec)
	P.buildShopMenu(side, kind)
	D.log(string.format("support: %s F10 %s tanker %s at %s, %s", side, kind, t.dcsType, tostring(station.place), stationText(rec)))
	D.try("outTextForCoalition", trigger.action.outTextForCoalition, D.sideId(side),
		string.format("%s on station%s%s: %s, %s. F10 Campaign > Support for its controls.", shopName(rec),
			station.place and (" " .. station.place) or "", station.by and (", called by " .. station.by) or "",
			radioText(rec), stationText(rec)), 20)
	return rec
end

-- Sends an F10 tanker to its (changed) station: a new route with the orbit at the end.
function P.shopRoute(rec)
	local okG, group = pcall(Group.getByName, rec.group)
	if not okG or not group then
		return false
	end
	local controller = group:getController()
	local st = rec.station
	local alt, speed = st.altFt * FT, st.speedKts * 0.514444
	local okU, unit = pcall(Unit.getByName, rec.unit)
	local here = (okU and unit) and unit:getPoint() or { x = st.pos.x, y = alt, z = st.pos.y }
	local route = { points = {
		{ x = here.x, y = here.z, alt = alt, alt_type = "BARO", type = "Turning Point", action = "Turning Point", speed = speed },
		{ x = st.pos.x, y = st.pos.y, alt = alt, alt_type = "BARO", type = "Turning Point", action = "Turning Point",
			speed = speed, task = orbitTask(st) },
	} }
	local ok = controller and pcall(controller.setTask, controller, { id = "Mission", params = { route = route } })
	later(1, applyShopCommands, rec) -- the TACAN again, in case the new task dropped it
	drawShop(rec)
	return ok and true or false
end

local function shopRec(side, kind)
	return P.shop[side] and P.shop[side][kind]
end

local function noShop(kind)
	return "No F10 " .. kind .. " tanker up. Start one with a map mark: tanker " .. kind .. " 090 30 FL200."
end

function P.shopInfo(side, kind)
	local rec = shopRec(side, kind)
	if not rec then
		return noShop(kind)
	end
	local st = rec.station
	local base = nearestOwnBase(side, st.pos)
	local where = ""
	if base then
		local brg, d = bearingDistance(base.pos, st.pos)
		where = string.format(", station %03.0f/%.0f NM from %s", brg, d / NM, base.name)
	end
	return string.format("%s (%s): %s, %s%s%s.", shopName(rec), P.refuelSystem(rec.dcsType), radioText(rec), stationText(rec), where,
		st.by and (", set by " .. st.by) or "")
end

-- Moves an F10 tanker; fields of `change` (pos, heading, leg, altFt, speedKts, place, by) replace the station's.
function P.shopChange(side, kind, change)
	local rec = shopRec(side, kind)
	if not rec then
		return noShop(kind)
	end
	for k, v in pairs(change) do
		rec.station[k] = v
	end
	if change.pos and not change.place then
		rec.station.place = RC.jtac.placeName(change.pos)
	end
	rec.station.heading = (rec.station.heading or 0) % 360
	P.stats.moves = P.stats.moves + 1
	if not P.shopRoute(rec) then
		return shopName(rec) .. " could not be re-routed; the server log has the details."
	end
	local text = string.format("%s: %s%s.", shopName(rec), stationText(rec),
		rec.station.place and (", " .. rec.station.place) or "")
	return text
end

-- F10 commands: arg = { kind, heading, leg } (racetrack at the current station) /
-- { kind, altFt } / { kind, speedKts }. Moving it elsewhere: the "tanker" map mark.
function P.cmdShopTrack(side, arg)
	return P.shopChange(side, arg.kind, { heading = arg.heading, leg = arg.leg })
end

function P.cmdShopAltitude(side, arg)
	return P.shopChange(side, arg.kind, { altFt = arg.altFt })
end

function P.cmdShopSpeed(side, arg)
	return P.shopChange(side, arg.kind, { speedKts = arg.speedKts })
end

local function removeShop(rec)
	P.shop[rec.side][rec.kind] = nil
	undraw(shopDrawKey(rec))
	local menu = P.shopMenus[rec.side][rec.kind]
	if menu then
		RC.players.removeItem(rec.side, menu)
		P.shopMenus[rec.side][rec.kind] = nil
	end
end

function P.cmdShopDismiss(side, kind)
	local rec = shopRec(side, kind)
	if not rec then
		return noShop(kind)
	end
	local okG, group = pcall(Group.getByName, rec.group)
	if okG and group then
		pcall(group.destroy, group)
	end
	removeShop(rec)
	return shopName(rec) .. " leaves its station and goes home."
end

-- Campaign > Support > <tanker>: info, move, altitude, speed, send home.
function P.buildShopMenu(side, kind)
	local R = RC.players
	local old = P.shopMenus[side][kind]
	if old then
		R.removeItem(side, old)
		P.shopMenus[side][kind] = nil
	end
	local rec = shopRec(side, kind)
	local parent = P.supportMenus[side]
	if not (rec and parent) then
		return
	end
	local c = shopCfg()
	local menu = R.addSubMenu(side, shopName(rec) .. " controls", parent)
	if not menu then
		return
	end
	P.shopMenus[side][kind] = menu
	R.addCommand(side, "Info", menu, P.shopInfo, kind)
	local track = R.addSubMenu(side, "Racetrack", menu)
	if track then
		R.addCommand(side, "Orbit", track, P.cmdShopTrack, { kind = kind, heading = rec.station.heading, leg = 0 })
		for _, h in ipairs({ 360, 45, 90, 135, 180, 225, 270, 315 }) do
			local hm = R.addSubMenu(side, string.format("Hot %03d", h), track)
			if hm then
				for _, leg in ipairs({ 10, 20, 30, 40, 50 }) do
					R.addCommand(side, leg .. " NM leg", hm, P.cmdShopTrack, { kind = kind, heading = h % 360, leg = leg })
				end
			end
		end
	end
	R.addCommand(side, "Move it: map mark", menu, function()
		return "Move it with an F10 map mark (your coalition) where it should go: \"tanker " .. kind .. " 090 30 FL200\" (heading, leg NM, altitude)."
	end)
	local alt = R.addSubMenu(side, "Altitude", menu)
	if alt then
		for _, ft in ipairs(c.altitudeOptions[kind]) do
			R.addCommand(side, string.format("FL%03d", math.floor(ft / 100)), alt, P.cmdShopAltitude, { kind = kind, altFt = ft })
		end
	end
	local spd = R.addSubMenu(side, "Speed", menu)
	if spd then
		for _, kts in ipairs(c.speedOptions[kind]) do
			R.addCommand(side, kts .. " kt", spd, P.cmdShopSpeed, { kind = kind, speedKts = kts })
		end
	end
	R.addCommand(side, "Send home", menu, P.cmdShopDismiss, kind)
end

local function shopAlive(rec)
	local ok, unit = pcall(Unit.getByName, rec.unit)
	if not (ok and unit) then
		return false
	end
	local okE, exists = pcall(unit.isExist, unit)
	return okE and exists
end

-- Losses.
function P.shopTick()
	local now = D.now()
	for _, side in ipairs({ "blue", "red" }) do
		for _, kind in ipairs(P.SHOP_KINDS) do
			local rec = P.shop[side][kind]
			if rec and now - (rec.spawnedAt or now) > 2 and not shopAlive(rec) then
				removeShop(rec)
				P.shopDown[side .. "|" .. kind] = now + shopCfg().lostCooldownSeconds
				D.log("support: " .. side .. " F10 " .. kind .. " tanker lost")
				D.try("outTextForCoalition", trigger.action.outTextForCoalition, D.sideId(side),
					string.format("%s is down. Another one can be requested in %d min.", shopName(rec),
						math.ceil(shopCfg().lostCooldownSeconds / 60)), 20)
			end
		end
	end
end

-- Every tanker of a side with its position and what a pilot needs to join it.
function P.tankersFor(side)
	local out = {}
	for _, kind in ipairs(P.SHOP_KINDS) do
		local rec = P.shop[side][kind]
		if rec then
			local ok, unit = pcall(Unit.getByName, rec.unit)
			local p = ok and unit and unit:getPoint()
			if p then
				out[#out + 1] = { key = shopDrawKey(rec), pos = { x = p.x, y = p.z },
					text = string.format("You are near the %s: %s, %s.", shopName(rec), radioText(rec), stationText(rec)) }
			end
		end
	end
	for _, f in ipairs(P.flights(side, { REFUELING = true })) do
		local pos = f.mission and positionOf(f.mission)
		if pos then
			local dcsType = dcsTypeOf(f.sq)
			local ch = f.mission.rcChannel or P.channelOf(f.sq)
			local st = f.mission.rcStation
			out[#out + 1] = { key = tostring(f.mission), pos = pos,
				text = string.format("You are near %s %s (%s)%s%s%s.", callsignOf(f.mission) or "the tanker", dcsType, P.refuelSystem(dcsType),
					(ch and ch.tacan) and string.format(": TACAN %d%s %s", ch.tacan, cfg().tacan.band, ch.morse) or "",
					(ch and ch.mhz) and string.format(", %.3f AM", ch.mhz) or "",
					(st and st.altFt) and string.format(", FL%03d", math.floor(st.altFt / 100 + 0.5)) or "") }
		end
	end
	return out
end

-- Idea 34 (Foothold's proximity watch): a pilot who comes within shop.near.radiusNm
-- of a tanker of his side is told its TACAN, frequency and altitude, once until he
-- has been more than shop.near.resetNm away.
function P.nearTick()
	local c = RC.config.shop.near
	if not (c and c.enabled and coalition and coalition.getPlayers) then
		return
	end
	local radius, reset = c.radiusNm * NM, c.resetNm * NM
	for _, side in ipairs({ "blue", "red" }) do
		local tankers = P.tankersFor(side)
		if #tankers > 0 then
			local ok, players = pcall(coalition.getPlayers, D.sideId(side))
			for _, u in ipairs((ok and type(players) == "table") and players or {}) do
				local okN, name = pcall(u.getPlayerName, u)
				local okD, desc = pcall(u.getDesc, u)
				local okP, p = pcall(u.getPoint, u)
				if okN and name and okP and p and not (okD and type(desc) == "table" and desc.category == 1) then
					local told = P.near[name] or {}
					P.near[name] = told
					for _, t in ipairs(tankers) do
						local _, d = bearingDistance(t.pos, { x = p.x, y = p.z })
						if d <= radius and not told[t.key] then
							told[t.key] = true
							local okG, group = pcall(u.getGroup, u)
							local okI, id = false, nil
							if okG and group then
								okI, id = pcall(group.getID, group)
							end
							if okI and id then
								D.try("outTextForGroup", trigger.action.outTextForGroup, id, t.text, 20)
							end
						elseif d > reset then
							told[t.key] = nil
						end
					end
				end
			end
		end
	end
end

-- Map mark "tanker ..." that picked an F10 tanker: it flies there (no pin; it is the
-- players' own). Same cooldowns as the commander's tankers.
function P.markShopTanker(ctx, rec, args, reset)
	local c = markCfg()
	if reset then
		return shopName(rec) .. " is your own F10 tanker: it stays where you put it. Campaign > Support > its controls > Send home."
	end
	local key = shopDrawKey(rec)
	local now = D.now()
	local wait = math.max((P.lastMove[key] or -1e9) + c.cooldownSeconds - now,
		(ctx.player and P.playerMove[ctx.player] or -1e9) + c.playerCooldownSeconds - now)
	if wait > 0 then
		P.stats.rejected = P.stats.rejected + 1
		return string.format("That tanker was moved a moment ago; next move in %d min.", math.ceil(wait / 60))
	end
	local st = rec.station
	local change = {
		pos = { x = ctx.pos.x, y = ctx.pos.y },
		heading = args.heading or st.heading,
		leg = math.max(0, math.min(c.maxLegNm, args.leg or st.leg or c.defaultLegNm)),
		altFt = args.altFt or st.altFt,
		by = ctx.player or "a player",
	}
	P.lastMove[key] = now
	if ctx.player then
		P.playerMove[ctx.player] = now
	end
	local text = P.shopChange(ctx.side, rec.kind, change)
	D.try("outTextForCoalition", trigger.action.outTextForCoalition, D.sideId(ctx.side),
		string.format("%s moved by %s.", shopName(rec), tostring(ctx.player or "a player")), 15)
	return text
end

-- Map mark "tanker boom|drogue|il78 ...": the side's F10 tanker of that kind starts at
-- the mark, or, if it is up, moves there. Anyone of the coalition may (no pilot rule).
function P.markShopKind(ctx, kind, args)
	local rec = P.shop[ctx.side] and P.shop[ctx.side][kind]
	if rec then
		return P.markShopTanker(ctx, rec, args, args.words[2] == "reset")
	end
	local ok, reason = P.shopCan(ctx.side, kind)
	if not ok then
		return reason
	end
	local c = markCfg()
	local leg = args.leg or (args.heading and c.defaultLegNm) or 0
	rec = P.spawnShopTanker(ctx.side, kind, {
		pos = { x = ctx.pos.x, y = ctx.pos.y }, heading = args.heading or 45, leg = math.min(c.maxLegNm, leg),
		altFt = args.altFt, by = ctx.player, place = RC.jtac.placeName(ctx.pos),
	})
	if not rec then
		return "The tanker could not be started; the server log has the details."
	end
	return P.shopInfo(ctx.side, kind)
end

-- An F10 tanker in the status page.
function P.shopItem(rec, index)
	local st = rec.station
	local lines = {
		string.format("#%d F10 %s tanker, %s (%s)", index, rec.kind == "il78" and "IL-78M" or rec.kind, rec.typeName, systemName(rec.dcsType)),
		"    " .. string.gsub(radioText(rec), ", ", "  |  "),
		"    " .. stationText(rec) .. (st.place and ("  |  " .. st.place) or "") .. (st.by and ("  |  set by " .. st.by) or ""),
	}
	return { pos = st.pos, lines = lines }
end

-- The side's F10 tankers in Support list order.
function P.shopList(side)
	local out = {}
	for _, kind in ipairs(P.SHOP_KINDS) do
		if P.shop[side][kind] then
			out[#out + 1] = P.shop[side][kind]
		end
	end
	return out
end

---------------------------------------------------------------------------
-- Upkeep
---------------------------------------------------------------------------

-- A flying tanker lost an aircraft (rc_air.unitLost): its pinned station is dropped.
function P.lost(groupName)
	if not markCfg().clearPinOnLoss then
		return
	end
	for _, entry in ipairs(RC.air.active) do
		if entry.package.task == "REFUELING" then
			for _, name in ipairs(entry.groups or {}) do
				if name == groupName then
					local key = P.pinKey(entry.package.side, entry.package.target.id)
					if pins()[key] then
						P.dropPin(key, "the tanker was shot down on it")
					end
					return
				end
			end
		end
	end
end

function P.tick()
	D.try("F10 tankers", P.shopTick)
	-- Pins: expire, keep drawn.
	for key, pin in pairs(pins()) do
		if P.pinFor(pin.side, pin.cp) then
			draw(key, pin)
		end
	end
	for key in pairs(P.drawn) do
		local side, kind = string.match(key, "^shop|(%a+)|(%a+)$")
		if side then
			if not (P.shop[side] and P.shop[side][kind]) then
				undraw(key)
			end
		elseif not pins()[key] then
			undraw(key)
		end
	end
	for _, side in ipairs({ "blue", "red" }) do
		for _, f in ipairs(P.flights(side)) do
			local mission, entry = f.mission, f.entry
			if mission and entry.pendingStation and f.task == "REFUELING" then
				if P.retask(entry, mission, entry.pendingStation) then
					entry.pendingStation = nil
				end
			end
			if mission and cfg().announce and not P.announced[mission] and #groupsOf(mission) > 0 then
				P.announced[mission] = true
				-- (describe returns { base, pos, lines } since the status pages are grouped by
				-- base; the owner's Syria North log had this raise "gsub ... got table")
				local d = describe(f, 1)
				local text = table.concat(d.lines or {}, "\n"):gsub("^#1 ", "")
				D.try("outTextForCoalition", trigger.action.outTextForCoalition, D.sideId(side), "Airborne: " .. text, 20)
			end
		end
	end
	for mission in pairs(P.announced) do
		local ok, over = pcall(mission.IsOver, mission)
		if ok and over then
			P.announced[mission] = nil
		end
	end
end

function P.start()
	if not cfg().enabled then
		return
	end
	P.assign()
	-- F10 tankers do not come back after a restart (owner); older saves may list them.
	S.support.shop = {}
	local n = 0
	for _ in pairs(P.channels) do
		n = n + 1
	end
	D.log("support: radios for " .. n .. " tanker/AEW&C squadrons")
	if RC.marks then
		RC.marks.register("tanker", P.markTanker)
		local M = RC.marks
		M.addHelp("Tankers", "tanker boom 090 30 FL200", "your boom tanker starts here (or moves here): heading 090, 30 NM leg, FL200")
		M.addHelp("Tankers", "tanker drogue 270 20", "the same for the drogue (probe) tanker; no numbers: it orbits here")
		M.addHelp("Tankers", "tanker il78", "the IL-78M (IL-76 tanker, drogue)")
		M.addHelp("Tankers", "tanker 090 30", "moves the nearest tanker of yours here (pilots; \"#2\" or a callsign picks one)")
		M.addHelp("Tankers", "tanker reset", "gives a commander's tanker station back to the AI")
	end
	if RC.players.roots then
		for _, side in ipairs({ "blue", "red" }) do
			local root = RC.players.roots[side]
			if root then
				-- Campaign > Support, the one support menu: status, the map-mark commands,
				-- then one controls menu per F10 tanker (each JTAC's menu is on the F10 menu itself, rc_jtac).
				P.supportMenus[side] = RC.players.addSubMenu(side, "Support", root)
				if P.supportMenus[side] then
					RC.players.addCommand(side, "Status (tankers, AEW&C, JTAC)", P.supportMenus[side], P.list, nil, 45)
					RC.players.addCommand(side, "Map mark commands", P.supportMenus[side], function()
						return RC.marks and RC.marks.help() or "Map marks are switched off."
					end, nil, 45)
				end
			end
		end
	end
	D.every("support", 30, P.tick, 5)
	if RC.config.shop.near and RC.config.shop.near.enabled then
		D.every("tanker near", RC.config.shop.near.checkSeconds, P.nearTick, 7)
	end
end
