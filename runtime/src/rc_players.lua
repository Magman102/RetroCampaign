-- rc_players: what players see and can ask for (plan.md sections 12 and 17, Phase 7).
-- The same F10 menu for BOTH coalitions (red is a full player side):
--   Campaign > Status         turn, time to the reset, fronts, bases held
--   Campaign > Mission board  the side's packages: flying, waiting, and their targets
--   Campaign > Supply         fuel and ammo at the side's bases, roads cut
-- Raw API: missionCommands.addSubMenuForCoalition / addCommandForCoalition and
-- trigger.action.outTextForCoalition. Text is built only when a player asks.
--   Campaign > Support        one menu (rc_support, rc_shop, rc_jtac): Status (tankers, AEW&C,
--                             JTAC), Map mark commands, F10 tanker controls, the JTAC menus.
--                             Every support asset is called by map mark at any time (rc_marks).
-- Player stats and the F10 "Stats" menu are in rc_stats. Not yet: slot control (needs the server hook), taking a
-- mission from the board.

RC.players = {}
local P = RC.players
local D = RC.dcs
local S = RC.state
local T = RC.theater

P.requests = 0
P.roots = {} -- side -> the "Campaign" menu path (other modules add their entries to it)

local function line(parts, text)
	parts[#parts + 1] = text
end

-- The pages are grouped by base (owner, after the Syria North run: "status outputs
-- should be more readable and sectioned between bases"): a short side summary, then
-- one block per own base, front bases first, each under its own heading.
local KIND = { airbase = "airfield", fob = "FOB", farp = "FARP", carrier = "carrier", lha = "LHA", offmap = "off map" }

local function heading(text)
	return "== " .. text .. " =="
end

local function baseHeading(cp)
	return "-- " .. cp.name .. " (" .. (KIND[cp.type] or tostring(cp.type)) .. ") --"
end

local function pct(x)
	return string.format("%.0f%%", (x or 0) * 100)
end

-- Own bases, those on a front first, then airfields and ships, then the rest; by name.
local function ownBases(side)
	local list = {}
	for _, cp in ipairs(T.cpsOf(side)) do
		if cp.type ~= "offmap" then
			list[#list + 1] = cp
		end
	end
	local function rank(cp)
		if #T.frontEnemies(cp) > 0 then
			return 0
		elseif cp.type == "airbase" or cp.type == "carrier" or cp.type == "lha" then
			return 1
		end
		return 2
	end
	table.sort(list, function(a, b)
		if rank(a) ~= rank(b) then
			return rank(a) < rank(b)
		end
		return tostring(a.name) < tostring(b.name)
	end)
	return list
end

local function squadronsAt(side, cp)
	local n, aircraft = 0, 0
	for _, sq in ipairs(S.squadronList) do
		if sq.side == side and sq.cp == cp.id then
			n = n + 1
			aircraft = aircraft + math.max(0, sq.owned - (sq.committed or 0))
		end
	end
	return n, aircraft
end

local function inbound(side, cp)
	local convoys, flights = 0, 0
	for _, record in pairs(RC.ground.groups or {}) do
		if record.kind == "convoy" and record.side == side and record.to == cp.id then
			convoys = convoys + 1
		end
	end
	for _, entry in ipairs(RC.air.active or {}) do
		local lift = entry.airlift
		if lift and entry.package.side == side and not entry.delivered
			and (lift.destination == cp or (lift.destination and lift.destination.id == cp.id)) then
			flights = flights + 1
		end
	end
	return convoys, flights
end

function P.status(side)
	local parts = {}
	local enemy = T.enemy(side)
	local hours = RC.economy.now() / 3600
	line(parts, heading(string.format("%s - day %d, %02d:%02d campaign time", tostring(S.meta.campaign),
		math.floor(hours / 24) + 1, math.floor(hours % 24), math.floor(hours * 60 % 60))))
	line(parts, string.format("%s vs %s", tostring(S.meta.factions.blue), tostring(S.meta.factions.red)))
	if RC.config.restart.enabled then
		local left = RC.config.restart.hours * 3600 - D.now()
		line(parts, string.format("Mission reset in %d h %02d min (the campaign continues)",
			math.max(0, math.floor(left / 3600)), math.max(0, math.floor(left % 3600 / 60))))
	end
	line(parts, string.format("Bases: %d ours, %d theirs   Budget: %.0f", #T.cpsOf(side), #T.cpsOf(enemy), S.budget[side] or 0))
	-- What players did to the enemy's economy this session (balance review B6).
	if RC.economy.incomeRate then
		local _, startIncome = RC.economy.sessionSummary(enemy)
		local nowIncome = RC.economy.incomeRate(enemy)
		local change = (startIncome and startIncome > 0) and (nowIncome / startIncome - 1) * 100 or 0
		local due, soonest = RC.economy.aircraftDue(enemy)
		local ownDue, ownSoonest = RC.economy.aircraftDue(side)
		local function eta(at)
			local left = math.max(0, (at or 0) - RC.economy.now())
			return string.format("%d h %02d min", math.floor(left / 3600), math.floor(left % 3600 / 60))
		end
		line(parts, string.format("Enemy income: %.0f per %d h (%+.0f %% this session)", nowIncome,
			RC.config.economy.rateHours or 6, change))
		line(parts, string.format("Replacement aircraft: enemy %s; ours %s",
			due > 0 and (due .. ", the first in " .. eta(soonest)) or "none due",
			ownDue > 0 and (ownDue .. ", the first in " .. eta(ownSoonest)) or "none due"))
	end
	local traits = RC.personality.of(side)
	line(parts, string.format("Commander: %s, air posture %s", tostring(traits.title or traits.name),
		string.upper(RC.commander.postureOf(side))))
	local focus = RC.commander.focusOf(side)
	local defense = S.commander.defense[side]
	line(parts, string.format("Main effort: %s   Defending: %s",
		(focus and S.cps[focus.cp]) and (S.cps[focus.cp].name .. (focus.counter and " (counter-attack)" or "")) or "none",
		(defense and defense.primary and S.cps[defense.primary]) and S.cps[defense.primary].name or "none"))
	local scaling = RC.air and RC.air.scalingLine and RC.air.scalingLine(side)
	if scaling then
		line(parts, scaling)
	end
	local network = RC.iads.networkSummary and RC.iads.networkSummary(side)
	if network then
		line(parts, network)
	end
	local fronts = 0
	for _, cp in ipairs(ownBases(side)) do
		local enemies = T.frontEnemies(cp)
		local n, aircraft = squadronsAt(side, cp)
		if #enemies > 0 or n > 0 then
			line(parts, "")
			line(parts, baseHeading(cp))
			line(parts, string.format("  Strength %s   Supply %s", pct(cp.strength),
				RC.logistics.enabled() and pct(RC.logistics.level(cp)) or "100%"))
			for _, other in ipairs(enemies) do
				fronts = fronts + 1
				local shift = 0
				if RC.ground.started then
					local a, b = RC.ground.frontPosition(cp, other), RC.ground.linePosition(cp, other)
					shift = T.distance(a, other.pos) - T.distance(b, other.pos)
				end
				line(parts, string.format("  Front vs %s: %s, line %+.1f km, their strength %s",
					other.name, cp.stances[other.id] or "DEFENSIVE", shift / 1000, pct(other.strength)))
			end
			if n > 0 then
				line(parts, string.format("  Squadrons: %d, %d aircraft ready", n, aircraft))
			end
		end
	end
	if fronts == 0 then
		line(parts, "")
		line(parts, "No ground front at the moment.")
	end
	return table.concat(parts, "\n")
end

function P.board(side)
	local byBase, order, total = {}, {}, 0
	for _, entry in ipairs(RC.air.active) do
		local package = entry.package
		if package.side == side and not entry.cancelled then
			local first = package.flights and package.flights[1]
			local base = first and S.cps[first.base]
			local key = base and base.name or "other"
			if not byBase[key] then
				byBase[key] = {}
				order[#order + 1] = key
			end
			local aircraft = 0
			for _, flight in ipairs(package.flights) do
				aircraft = aircraft + flight.n
			end
			local state
			if entry.launched then
				state = string.format("airborne %d min", math.floor((D.now() - (entry.launchedAt or D.now())) / 60))
			else
				state = string.format("launch in %d min", math.max(0, math.floor((entry.at - D.now()) / 60)))
			end
			table.insert(byBase[key], string.format("  %s -> %s: %d aircraft, %s", package.task, package.target.name, aircraft, state))
			total = total + 1
		end
	end
	local parts = { heading(string.format("Mission board (%s): %d packages", side, total)) }
	if total == 0 then
		line(parts, "Nothing planned right now.")
		return table.concat(parts, "\n")
	end
	table.sort(order)
	local shown = 0
	for _, key in ipairs(order) do
		line(parts, "")
		line(parts, "-- from " .. key .. " --")
		for _, text in ipairs(byBase[key]) do
			if shown < 20 then
				line(parts, text)
				shown = shown + 1
			end
		end
	end
	if total > shown then
		line(parts, string.format("(and %d more)", total - shown))
	end
	return table.concat(parts, "\n")
end

function P.supply(side)
	local parts = { heading("Supply (" .. side .. "): fuel and ammunition in tonnes") }
	if not RC.logistics.enabled() then
		line(parts, "Logistics is switched off.")
		return table.concat(parts, "\n")
	end
	for _, cp in ipairs(ownBases(side)) do
		local stock = RC.logistics.stockOf(cp)
		local fuel, ammo = RC.logistics.target(cp)
		local convoys, flights = inbound(side, cp)
		line(parts, "")
		line(parts, baseHeading(cp) .. (T.hasActiveFront(cp) and "  FRONT" or ""))
		line(parts, string.format("  %s supplied: fuel %.0f of %.0f, ammo %.0f of %.0f",
			pct(RC.logistics.level(cp)), stock.fuel, fuel, stock.ammo, ammo))
		if convoys > 0 or flights > 0 then
			line(parts, string.format("  On the way: %d convoys, %d supply flights", convoys, flights))
		end
	end
	local cuts = {}
	for routeId in pairs(RC.logistics.cut) do
		local route = S.data.network.routes[routeId]
		local a, b = route and S.cps[route.from], route and S.cps[route.to]
		if a and b and (a.owner == side or b.owner == side) then
			cuts[#cuts + 1] = "  " .. a.name .. " - " .. b.name
		end
	end
	if #cuts > 0 then
		table.sort(cuts)
		line(parts, "")
		line(parts, "-- Roads cut --")
		for _, text in ipairs(cuts) do
			line(parts, text)
		end
	end
	return table.concat(parts, "\n")
end

local function show(args)
	P.requests = P.requests + 1
	local ok, text = pcall(args.build, args.side, args.arg)
	if not ok then
		D.err("players menu: " .. tostring(text))
		return
	end
	if text then
		D.try("outTextForCoalition", trigger.action.outTextForCoalition, D.sideId(args.side), text, args.seconds or 25)
	end
end

-- A menu command whose text goes to the coalition: build(side, arg) returns it (or nil).
function P.addCommand(side, name, parent, build, arg, seconds)
	return D.try("menu", missionCommands.addCommandForCoalition, D.sideId(side), name, parent, show,
		{ side = side, build = build, arg = arg, seconds = seconds })
end

function P.addSubMenu(side, name, parent)
	local ok, path = D.try("menu", missionCommands.addSubMenuForCoalition, D.sideId(side), name, parent)
	return ok and path or nil
end

-- Removes a menu entry (and everything under a submenu). Menus that change during
-- the mission (the Support menu's F10 tanker and JTAC entries) are rebuilt this way.
function P.removeItem(side, path)
	if path and missionCommands.removeItemForCoalition then
		D.try("menu remove", missionCommands.removeItemForCoalition, D.sideId(side), path)
	end
end

---------------------------------------------------------------------------
-- Testing aids (RC.config.test). A capture is the same call the capture check
-- makes when the last defender is gone and an attacker stands in the base.
---------------------------------------------------------------------------

RC.test = {}

-- RC.test.capture("Sochi-Adler", "blue"): hands the base over now. Returns true.
function RC.test.capture(baseName, newOwner)
	for _, cp in ipairs(S.cpList) do
		if cp.name == baseName or cp.id == baseName then
			if cp.owner == newOwner or not (newOwner == "blue" or newOwner == "red") or cp.type == "carrier"
				or cp.type == "lha" or cp.type == "offmap" then
				D.warn("test: " .. tostring(baseName) .. " cannot be captured by " .. tostring(newOwner))
				return false
			end
			D.log("test: forced capture of " .. cp.name .. " by " .. newOwner)
			return (D.try("test capture", RC.ground.capture, cp, newOwner))
		end
	end
	D.warn("test: no base named " .. tostring(baseName))
	return false
end

-- RC.test.deliver("Sochi-Adler"): a delivery arrives, so a captured base opens.
function RC.test.deliver(baseName)
	for _, cp in ipairs(S.cpList) do
		if cp.name == baseName or cp.id == baseName then
			RC.logistics.arrived(cp)
			return true
		end
	end
	return false
end

-- The enemy base at a front of `side` that is nearest to falling (lowest strength).
function RC.test.frontBase(side)
	local best = nil
	for _, cp in ipairs(T.cpsOf(side)) do
		for _, enemy in ipairs(T.frontEnemies(cp)) do
			if not best or (enemy.strength or 0) < (best.strength or 0) then
				best = enemy
			end
		end
	end
	return best
end

local function testCapture(side)
	local target = RC.test.frontBase(side)
	if target then
		RC.test.capture(target.name, side)
	else
		D.try("outText", trigger.action.outTextForCoalition, D.sideId(side), "No enemy base at a front.", 10)
	end
end

function P.start()
	if RC.config.test.menu and missionCommands and missionCommands.addSubMenuForCoalition then
		for _, side in ipairs({ "blue", "red" }) do
			local id = D.sideId(side)
			local ok, root = D.try("menu", missionCommands.addSubMenuForCoalition, id, "Campaign test")
			if ok and root then
				missionCommands.addCommandForCoalition(id, "Capture the enemy front base", root, testCapture, side)
				missionCommands.addCommandForCoalition(id, "Delivery arrives at captured bases", root, function()
					for _, cp in ipairs(S.cpList) do
						if cp.securing and cp.owner == side then
							RC.logistics.arrived(cp)
						end
					end
				end)
			end
		end
	end
	if not RC.config.players.menus then
		return
	end
	if not (missionCommands and missionCommands.addSubMenuForCoalition) then
		D.warn("players: missionCommands is not available; no F10 menu")
		return
	end
	for _, side in ipairs({ "blue", "red" }) do
		local id = D.sideId(side)
		local ok, root = D.try("menu", missionCommands.addSubMenuForCoalition, id, "Campaign")
		if ok and root then
			P.roots[side] = root
			-- One args table per entry, created once: no per-click allocation.
			missionCommands.addCommandForCoalition(id, "Status", root, show, { side = side, build = P.status })
			missionCommands.addCommandForCoalition(id, "Mission board", root, show, { side = side, build = P.board })
			missionCommands.addCommandForCoalition(id, "Supply", root, show, { side = side, build = P.supply })
		end
	end
	D.log("players: Campaign menu added for both coalitions")
end

-- The last entry of Campaign (rc_main, after every module added its own). Owner
-- 2026-11-28, "clean up the F10 comm menu": Campaign = Status, Mission board, Supply,
-- Support > (status, map mark commands, F10 tanker controls), Ships.
function P.finishMenus()
	for _, side in ipairs({ "blue", "red" }) do
		local root = P.roots[side]
		if root and RC.naval and RC.naval.describe then
			P.addCommand(side, "Ships", root, RC.naval.describe, nil, 30)
		end
	end
end
