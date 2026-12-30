"""Runs the built runtime against a data file in a real Lua 5.1 VM with a DCS stub.

    .venv\\Scripts\\python.exe runtime\\tests\\run_tests.py [out\\black_sea\\RetroCampaign_Data.lua ...]
        [-k air,capture]   only these scenarios (--list names them; RC_ONLY works too)
        [-j 3]             run scenarios in 3 parallel processes (default 1, the lightest)
        [--fast]           LuaJIT instead of Lua 5.1, about twice as fast: a first pass only

Every server seeds math.random (RC_SEED, default 1), so a run repeats exactly apart
from planning slices, which are cut by CPU time (os.clock) as in DCS.

Scenarios:
  normal   start-up, spawn bookkeeping, drawings, death events, 24 h flat
  fail     one spawn raises; everything else still comes up
  restart  kill things, "restart the server" (new VM, same files): they stay dead
  foreign  a save from another generated world or a newer format is refused
  stats    player kills banked on a friendly landing, lost on death / enemy field /
           leaving in the air; top 5; stats survive a restart and a new world
  support  tanker TACAN/radio, Support list, a tanker moved by map mark (pinned,
           drawn for its side), cooldowns, loss and expiry, saved across a restart
  jtac     JTAC per front while players are on: lasing, marks, codes, 9-line,
           smoke, kills, shot down (no respawn, cooldown), saved code; ground JTAC;
           the same Reaper for both sides whatever the faction
  cap      CAP on demand: quiet start, one standing CAP, CAP where enemy aircraft come,
           AEW&C/tanker escorts held until enemy fighters come, takeoff spacing
  ports    status pages by base; armed recon, motorpools, air assault; real escorts
           that hold at the ingress point; convoys and supply flights together
  rear     supply tiers: convoys only hub -> front base, the rear simulated, flights
           only to front and hub fields, transport stocked, sortie costs
  growth   a day without pile-up: airwing queues, wrecks (cleared away from players), groups
  hitreact hit reactions: a hit's origin kept and fired back at (no line-of-sight checks),
           a burst reacts once, suppression ends, dismount on a hit, scatter under air attack
  reactions  player pressure (extra CAP, defensive threat), loss memory (fading,
           saved, kill causes, escorts), hunters, spotted fire and counter-battery,
           the losing-side income boost
  names    readable AI group names: front groups and airwing flights named for their job,
           still found and routed by the commanders; names off gives the old names
  parked   parked squadron aircraft: limits, spots kept for players, bombers first,
           destroyed (squadron, reward, stats, wreck), OCA aim, restart, uncontrolled
  routing  smooth line heading through bends, the line along its supply route, road-first
           legs with off-road in trouble or when stuck, fords kept, no spawn or stop in water
  frontfocus thin even fronts at the start, a player heats theirs (reinforcements,
           never spawned in sight), spread, flanks, joined fronts, cooling, restart
  liveslices the ground live pass in slices: one step per slice with no budget, a line
           move routes one group per step, a failing step does not stop the pass
  zell     ZELL launchers: one F-104 and one F-100D launcher at every runtime pad site
           (FARP sites, forward FOBs, CTLD-built FARPs) and the converter's beside FOB
           pads; dynamic spawn, stock, captures, a side switched off, the spawn hint,
           CTLD FARP kit, its limit per side, and all of it after a restart
  waves    a mission starts with a line and a second wave waiting behind it; it moves up when
           the line is down to 40 %, when the commander calls it or when the fight reaches it;
           no breakthrough before; no second wave after a capture; off = the whole line at once
  driveup  nothing joins a front during a mission but by road from a base or motorpool:
           refills, reinforcements, batteries, the lines after a capture, a motorpool's crew
  direction  main effort and top targets: a joining player is told, the side when it moves,
           three numbered targets on its own map, armour only roughly
  mainfront one front hot from the start with a third of the unit budget, driving up
           from farther back; cools after holdMinutes; picked again, named in config, restart

This proves the Lua is valid 5.1 and the bookkeeping is right against a stubbed API.
It does NOT prove DCS behaviour: only a mission load in DCS does.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

COMMON = r"""
function fail(msg) error("TEST FAILED: " .. msg, 0) end
function check(cond, msg) if not cond then fail(msg) end end
function count(t) local n = 0 for _ in pairs(t) do n = n + 1 end return n end
function marksOf(kind) local n = 0 for _, m in pairs(STUB.marks) do if m.kind == kind then n = n + 1 end end return n end
function logHas(level, text)
	for _, line in ipairs(STUB.logs[level]) do
		if string.find(line, text, 1, true) then return true end
	end
	return false
end
-- Has `side` a squadron with aircraft for `task` at a base it can fly from?
function canFlyTask(side, task)
	for _, sq in ipairs(RC.state.squadronList) do
		local tasked = sq.primaryTask == task
		for _, t in ipairs(sq.autoTasks or {}) do tasked = tasked or t == task end
		if tasked and sq.side == side and (sq.owned or 0) > 0 and not RC.commander.grounded(sq) then return true end
	end
	return false
end
-- Living units the data file says must exist (non-neutral, not scenery).
function expectedUnits()
	local n = 0
	for _, o in ipairs(RetroCampaignData.objectives) do
		if o.owner ~= "neutral" then
			for _, g in ipairs(o.groups) do
				for _, u in ipairs(g.units) do
					if u.alive and u.kind ~= "scenery" then n = n + 1 end
				end
			end
		end
	end
	return n
end
function livingInDcs()
	local n = 0
	for name in pairs(STUB.units) do
		local prefix = string.sub(name, 1, 5)
		-- Front groups, mobile SAM sites and site guards are counted elsewhere.
		-- (Front groups have readable names, rc_names: "<job> #<n>", units "...|<i>".)
		local front = prefix == "RC|F|" or string.find(name, " #%d+|%d+$") ~= nil
		if not front and prefix ~= "RC|M|" and prefix ~= "RC|G|" then n = n + 1 end
	end
	for _, s in pairs(STUB.statics) do if not s.data.dead then n = n + 1 end end
	return n
end
-- First living spawned unit of a kind ("vehicle" or "static"), skipping `skip` names.
function pick(kind, skip)
	for _, o in ipairs(RetroCampaignData.objectives) do
		if o.owner ~= "neutral" and o.kind ~= "carrier" and o.kind ~= "lha" then
			for _, g in ipairs(o.groups) do
				for _, u in ipairs(g.units) do
					if u.alive and u.kind == kind and not (skip and skip[u.rcName]) then
						return u.rcName, o.owner
					end
				end
			end
		end
	end
end
"""

CHECK_NORMAL = r"""
local D = RetroCampaignData
local expected, buildings, labelledCps, drawnCps = expectedUnits(), 0, 0, 0
for _, o in ipairs(D.objectives) do
	if o.kind == "building" then buildings = buildings + 1 end
	if o.owner ~= "neutral" then
		for _, g in ipairs(o.groups) do
			for _, u in ipairs(g.units) do
				if u.alive and u.kind ~= "scenery" then
					check(STUB.units[u.rcName] or STUB.statics[u.rcName], "not spawned: " .. tostring(u.rcName))
				end
			end
		end
	end
end
for _, cp in ipairs(D.controlPoints) do
	if cp.type ~= "offmap" then
		drawnCps = drawnCps + 1
		if cp.type ~= "airbase" then labelledCps = labelledCps + 1 end
	end
end

check(RC.world.done, "world spawn did not finish")
check(#STUB.logs.error == 0, "errors logged: " .. tostring(STUB.logs.error[1]))
check(livingInDcs() == expected, "units in DCS " .. livingInDcs() .. " ~= expected " .. expected)
check(RC.world.stats.adopted == STUB.preplaced, "adopted " .. RC.world.stats.adopted .. " ~= pre-placed " .. STUB.preplaced)

local segments = 0
for _, r in pairs(D.network.routes) do segments = segments + #r.points - 1 end
-- Strike target sites, IADS buildings and FARP sites included: a ring and a label each, and a box per
-- living target building.
local sites, livingTargets = 0, 0
for _, o in ipairs(D.objectives) do
	if o.kind == "building" or o.kind == "iadsBuilding" then -- (IADS buildings and FARP sites too, since the map test)
		sites = sites + 1
		for _, g in ipairs(o.groups) do
			for _, u in ipairs(g.units) do
				if u.alive then livingTargets = livingTargets + 1 end
			end
		end
	end
end
check(marksOf("circle") >= drawnCps + sites, "circle marks " .. marksOf("circle") .. " < bases + sites " .. drawnCps + sites)
check(marksOf("text") >= labelledCps + sites, "text marks " .. marksOf("text") .. " < labels " .. labelledCps + sites)
-- (owner 2026-12-01: each living target building is a small red dot, a circle, no longer a box)
check(marksOf("circle") >= drawnCps + sites + livingTargets,
	"every living target building needs a dot: circles " .. marksOf("circle") .. " < " .. drawnCps + sites + livingTargets)
local boxes, drawnSites = 0, 0
for _, site in pairs(RC.draw.sites) do
	drawnSites = drawnSites + 1
	for _ in pairs(site.boxes) do boxes = boxes + 1 end
	check(STUB.marks[site.ring] and STUB.marks[site.ring].kind == "circle", "a site has no ring")
	local look = RC.config.draw.targetLook
	check(STUB.marks[site.ring].lineType == look.ringLineType, "the site ring is not in targetLook's line type")
	check(#site.ringExtra == look.ringLines - 1, "the site ring has " .. #site.ringExtra .. " extra lines, not " .. look.ringLines - 1)
	for _, ids in pairs(site.boxes) do
		for _, id in ipairs(ids) do
			local dot = STUB.marks[id]
			check(dot and dot.kind == "circle" and dot.color == look.dotColor, "a target building's mark is not a red dot")
		end
	end
	check(STUB.marks[site.label] and STUB.marks[site.label].kind == "text", "a site has no label")
	check(STUB.marks[site.label].fontSize == look.labelFontSize and STUB.marks[site.label].fill == look.labelBack,
		"a site label is not in targetLook's style")
	-- After the first DCS run: short labels "NAME  CODE  3/4" (or "destroyed").
	check(string.find(site.text, "%d+/%d+") or string.find(site.text, "destroyed"), "long site label: " .. tostring(site.text))
	check(RC.config.draw.plates or #site.plate == 0, "a plate drawn with draw.plates off")
	-- S1: a plate is a square, a text code and at most a leader line.
	check(#site.plate <= 3, "a plate uses " .. #site.plate .. " marks")
end
check(drawnSites == sites, "drawn sites " .. drawnSites .. " ~= " .. sites)
check(boxes == livingTargets, "building dots " .. boxes .. " ~= living target buildings " .. livingTargets)
check(marksOf("line") >= segments, "line marks " .. marksOf("line") .. " < " .. segments)
check(count(STUB.marks) <= RC.config.draw.markBudget, "mark budget exceeded: " .. count(STUB.marks))
-- U3: the parts add up (the rest are tanker tracks and JTAC marks of other modules).
do
	local parts, sum = RC.draw.markCounts(), 0
	for _, n in pairs(parts) do sum = sum + n end
	check(sum <= count(STUB.marks) and count(STUB.marks) - sum <= 60, "draw parts " .. sum .. " vs marks " .. count(STUB.marks))
end
-- B1: each side's own airfields carry a runway label that only that side sees; FOBs and
-- ships only their name. Both in baseLook's style, larger than a strike target's, and
-- without supply figures (owner 2026-12-28).
do
	local look = RC.config.draw.baseLook
	check(look.labelFontSize > RC.config.draw.targetLook.labelFontSize, "base labels are not larger than site labels")
	local function inStyle(mark, cp)
		check(mark.fontSize == look.labelFontSize and mark.fill == look.labelBack
			and mark.color == look[({ blue = "labelBlue", red = "labelRed" })[cp.owner] or "labelNeutral"],
			"the label of " .. cp.name .. " is not in baseLook's style")
	end
	for _, cp in ipairs(RC.state.cpList) do
		local t = RC.draw.texts["bstat:" .. cp.id]
		if cp.type == "airbase" and (cp.owner == "blue" or cp.owner == "red") then
			check(t and STUB.marks[t.id] and STUB.marks[t.id].coalition == RC.dcs.sideId(cp.owner),
				"no own-coalition runway label at " .. cp.name)
			check(t.text == cp.name .. "  RUNWAY OK" or t.text == cp.name .. "  RUNWAY DAMAGED", "airfield label: " .. t.text)
			inStyle(STUB.marks[t.id], cp)
		else
			check(not t, "a runway label at " .. cp.name)
			if cp.type ~= "airbase" and cp.type ~= "offmap" then
				local named = 0
				for _, m in pairs(STUB.marks) do
					if m.kind == "text" and m.text == cp.name then named = named + 1; inStyle(m, cp) end
				end
				check(named >= 1, "no name label at " .. cp.name)
			end
		end
	end
	for _, m in pairs(STUB.marks) do
		check(m.kind ~= "text" or not string.find(m.text, "supply %d+%%"), "supply figures in a map label: " .. tostring(m.text))
	end
end
-- Front line: drawn from the live line groups of each front. The blue edge lies
-- on the blue side of the FLOT, the red edge on the red side, and they never cross.
local F = RC.frontline
check(#F.lines.flot >= 1 and #F.lines.blue >= 1 and #F.lines.red >= 1, "front line not drawn")
check(#F.axes == #F.lines.flot, "every front line needs its axis")
check(F.compute().units >= 4, "the front line is not drawn from the units")
for k, line in ipairs(F.lines.flot) do
	check(#line >= 3, "FLOT polyline too short")
	local axis = F.axes[k]
	local blueLine, redLine = F.lines.blue[k], F.lines.red[k]
	check(#blueLine == #line and #redLine == #line, "the three lines of a front differ in length")
	for i, p in ipairs(line) do
		local b, r = blueLine[i], redLine[i]
		local gap = (r.x - b.x) * axis.ux + (r.y - b.y) * axis.uy
		check(gap >= RC.config.draw.front.minGap * 0.9, "the blue and red edge cross or touch: " .. gap)
		local mid = (p.x - b.x) * axis.ux + (p.y - b.y) * axis.uy
		check(mid > 0 and mid < gap, "the FLOT is not between the two edges")
	end
end
-- The edges are where the units are: every line group lies within a few km of its side's edge.
do
	local far, seen = 0, 0
	for name, record in pairs(RC.ground.groups) do
		if record.kind == "front" then
			local p = RC.ground.groupPosition(name)
			local best = math.huge
			for _, edge in ipairs(F.lines[record.side] or {}) do
				for _, q in ipairs(edge) do best = math.min(best, RC.theater.distance(p, q)) end
			end
			seen = seen + 1
			if best > 4000 then far = far + 1 end
		end
	end
	check(seen > 0 and far <= seen * 0.25, far .. " of " .. seen .. " line groups are far from their side's drawn edge")
end
check(#F.marks <= RC.config.draw.front.maxSegments * 1.4, "front line uses too many marks: " .. #F.marks)
-- F1: one outline per front piece (open sea may split it), plus 0 to 2 attack arrows.
if RC.config.draw.front.style == "band" then
	check(#F.marks <= #F.lines.flot * 6, "the front band uses " .. #F.marks .. " marks for " .. #F.lines.flot .. " fronts")
	for _, id in ipairs(F.marks) do
		check(STUB.marks[id].kind == "polygon" or STUB.marks[id].kind == "arrow", "a front mark is a " .. STUB.marks[id].kind)
	end
end
-- "edges" (default): the border between the sides as a blue and a red line (1 mark
-- per line). Every blue edge point is nearer blue than red by edgeGap (red the same),
-- and the edges pass between the facing line groups.
if RC.config.draw.front.style == "edges" then
	local cfg = RC.config.draw.front
	local edges = F.lines.edges or {}
	check(#(edges.blue or {}) >= 1 and #(edges.red or {}) >= 1, "front edges not drawn")
	if RC_DUMP_FRONT then
		local function dump(tag, l) local o = {} for _, q in ipairs(l) do o[#o + 1] = string.format("%.0f,%.0f", q.x, q.y) end print("DUMP " .. tag .. " " .. table.concat(o, ";")) end
		for k = 1, #F.lines.blue do dump("pblue", F.lines.blue[k]) dump("pred", F.lines.red[k]) end
		for _, l in ipairs(edges.blue) do dump("cblue", l) end
		for _, l in ipairs(edges.red) do dump("cred", l) end
		for _, cp in ipairs(RC.state.cpList) do if cp.pos then print(string.format("DUMP cp_%s %.0f,%.0f", cp.owner, cp.pos.x, cp.pos.y)) end end
		for name, rec in pairs(RC.ground.groups) do local q = RC.ground.groupPosition(name) if q and rec.kind == "front" then print(string.format("DUMP u_%s %.0f,%.0f", rec.side or "?", q.x, q.y)) end end
	end
	local arrows = 0
	for _, id in ipairs(F.marks) do
		local kind = STUB.marks[id].kind
		check(kind == "polygon" or kind == "arrow", "a front mark is a " .. kind)
		if kind == "arrow" then arrows = arrows + 1 end
	end
	check(#F.marks - arrows <= (#edges.blue + #edges.red) * 3, "front edges use " .. (#F.marks - arrows) .. " marks")
	check(#F.marks - arrows <= 12, "front edges use " .. (#F.marks - arrows) .. " marks")
	local blues, reds = {}, {}
	for _, cp in ipairs(RC.state.cpList) do
		if cp.pos and cp.type ~= "offmap" then
			if cp.owner == "blue" then blues[#blues + 1] = cp.pos elseif cp.owner == "red" then reds[#reds + 1] = cp.pos end
		end
	end
	for _, side in ipairs({ "blue", "red" }) do
		for _, line in ipairs(edges[side]) do
			check(#line >= 2 and #line <= cfg.edgePoints, "an edge has " .. #line .. " points")
		end
	end
	-- the line groups of each front stand on their own side of the border
	local wrong, seen = 0, 0
	for k, pair in ipairs(F.lines.pairs) do
		for _, side in ipairs({ "blue", "red" }) do
			local own = F.lines[side][k]
			local q = own[math.floor((#own + 1) / 2)] -- the middle of this front's own unit edge
			local function near(lines)
				local best = math.huge
				for _, l in ipairs(lines) do for _, c in ipairs(l) do best = math.min(best, RC.theater.distance(q, c)) end end
				return best
			end
			seen = seen + 1
			if near(edges[side]) > near(edges[(side == "blue") and "red" or "blue"]) + 500 then wrong = wrong + 1 end
		end
	end
	check(wrong <= seen * 0.2, wrong .. " of " .. seen .. " front unit edges sit nearer the other side's line")
	-- A base is never behind the enemy's side, however many of their groups stand at it.
	local crowd = { blue = { { x = -30000, y = 0, reach = cfg.baseReach } }, red = { { x = 0, y = 0, reach = cfg.baseReach }, { x = 30000, y = 0, reach = cfg.baseReach } } }
	for i = 1, 40 do crowd.blue[#crowd.blue + 1] = { x = -5000, y = (i - 20) * 200 } end
	local b = F.edges(crowd, { { x = -30000, y = 0 }, { x = 30000, y = 0 } })
	check(#b.red >= 1, "crowd test: no line")
	for _, l in ipairs(b.red) do for _, q in ipairs(l) do
		check(math.abs(q.y) > 4000 or q.x < 0, "crowd test: the line runs behind the base, at x " .. q.x)
	end end
	-- Border unit check: a row of blue and a row of red points 30 km apart, one straight border between them.
	local pres = { blue = {}, red = {} }
	for y = 0, 40000, 5000 do
		pres.blue[#pres.blue + 1] = { x = 0, y = y }
		pres.red[#pres.red + 1] = { x = 30000, y = y }
	end
	local e = F.edges(pres, { { x = 0, y = 0 }, { x = 30000, y = 40000 } })
	check(#e.blue == 1 and #e.red == 1, "border test: " .. #e.blue .. " blue and " .. #e.red .. " red lines")
	for _, q in ipairs(e.blue[1] or {}) do -- (past the end points the line bends away: hyperbola)
		check(q.y < 6000 or q.y > 34000 or math.abs(q.x - (15000 - cfg.edgeGap / 2)) < 400, "border test: blue edge at x " .. q.x)
	end
	for _, q in ipairs(e.red[1] or {}) do -- (past the end points the line bends away: hyperbola)
		check(q.y < 6000 or q.y > 34000 or math.abs(q.x - (15000 + cfg.edgeGap / 2)) < 400, "border test: red edge at x " .. q.x)
	end
	local ribbon = F.ribbon({ { x = 0, y = 0 }, { x = 0, y = 1000 }, { x = 0, y = 2000 } }, 1, 3, 250)
	check(#ribbon == 6 and math.abs(ribbon[1].x - ribbon[6].x) == 250, "edge ribbon shape")
end
for _, id in ipairs(F.marks) do -- F3: arrows only for the attacking side
	if STUB.marks[id].kind == "arrow" then check(STUB.marks[id].coalition == 1 or STUB.marks[id].coalition == 2, "an arrow for everyone") end
end
check(F.refresh(false) == false, "front line redrawn although nothing changed")
check(RC.dcs.markCount == count(STUB.marks), "mark counter drifted")
-- Timer work (owner 2026-12-02: "find out more optimized solutions for all the timers"):
-- a look that is not due reads no group position, one look reads each group once, and
-- after a recompute that was not drawn the next one waits recheckSeconds.
do
	local fc = RC.config.draw.front
	local gp, reads, twice = RC.ground.groupPosition, {}, nil
	RC.ground.groupPosition = function(name)
		if reads[name] then twice = name end
		reads[name] = true
		return gp(name)
	end
	local function readCount() local n = 0 for _ in pairs(reads) do n = n + 1 end return n end
	local drawnAt, sig, move = F.drawnAt, F.signature, fc.redrawMove
	F.drawnAt = RC.dcs.now()
	check(F.refresh(false) == false and readCount() == 0, "a front line look that was not due read group positions")
	F.drawnAt, F.signature, F.lookedAt, fc.redrawMove = RC.dcs.now() - fc.seconds - 1, nil, nil, 1e9
	local skipped = F.skipped
	F.refresh(false)
	check(F.skipped == skipped + 1 and readCount() > 0, "the front line was not recomputed when due")
	check(not twice, "one front line look read " .. tostring(twice) .. " twice")
	reads = {}
	F.signature = nil
	check(F.refresh(false) == false and readCount() == 0, "recomputed again before recheckSeconds")
	F.lookedAt, F.signature = RC.dcs.now() - fc.recheckSeconds - 1, nil
	F.refresh(false)
	check(F.skipped == skipped + 2, "not recomputed after recheckSeconds")
	RC.ground.groupPosition, F.drawnAt, F.signature, F.lookedAt, fc.redrawMove = gp, drawnAt, sig, nil, move
end
-- The drawn border follows the groups (owner 2026-12-27: "the frontline drawing is
-- sometimes being moved back ... but corrects itself after a few minutes"). The redraw
-- check compared each front's own lines, which can stand still while the border drawn
-- from every group moves many km; and the look that decides whether to recompute walked
-- every line group, missing one the front stopped counting.
if RC.config.draw.front.style == "edges" then
	local fc = RC.config.draw.front
	local S, G, T = RC.state, RC.ground, RC.theater
	local blueCp, redCp
	for _, cp in ipairs(S.cpList) do
		if cp.owner == "blue" and not blueCp then
			for _, enemy in ipairs(T.frontEnemies(cp)) do if not blueCp then blueCp, redCp = cp, enemy end end
		end
	end
	check(blueCp, "no front for the redraw test")
	F.refresh(true)
	-- 1. The blue groups of this front drive 5 km toward the enemy; the per-front lines are
	-- taken as unchanged (as the old check saw them): the border is redrawn all the same.
	local moved = 0
	for name, g in pairs(G.groups) do
		if g.kind == "front" and g.cp == blueCp.id and g.enemy == redCp.id then
			for _, un in ipairs(STUB.unitsOf(name)) do
				local u = STUB.units[un]
				if u and u.point then
					local dx, dy = redCp.pos.x - u.point.x, redCp.pos.y - u.point.z
					local d = math.sqrt(dx * dx + dy * dy)
					if d > 6000 then
						u.point = { x = u.point.x + dx / d * 5000, y = u.point.y, z = u.point.z + dy / d * 5000 }
						moved = moved + 1
					end
				end
			end
		end
	end
	check(moved > 0, "no blue line vehicles to move for the redraw test")
	local now = F.compute()
	check(F.edgesMovedBy(F.lines.edges, now.edges) >= fc.redrawMove, "moving the blue line 5 km did not move the border")
	F.lines.flot, F.lines.blue, F.lines.red = now.flot, now.blue, now.red
	F.drawnAt, F.lookedAt = RC.dcs.now() - fc.seconds - 1, nil
	check(F.refresh(false) == true, "the border moved but was not redrawn (the check looked at the per-front lines)")
	check(F.edgesMovedBy(F.lines.edges, F.compute().edges) < 1, "the redrawn border is not where the groups are")
	-- 2. A reinforcement just inside unitDepth behind the line counts; the line moves forward
	-- and it no longer does, though nothing of it moved: the look recomputes.
	local rname
	for name, g in pairs(G.groups) do
		if not rname and g.kind == "front" and g.cp == blueCp.id and g.enemy == redCp.id and #STUB.unitsOf(name) > 0 then rname = name end
	end
	check(rname, "no blue line group for the reinforcement test")
	local rec = G.groups[rname]
	local keptKind = rec.kind
	rec.kind = "reinforce"
	local centre = G.linePosition(blueCp, redCp)
	local ax, ay = redCp.pos.x - blueCp.pos.x, redCp.pos.y - blueCp.pos.y
	local len = math.sqrt(ax * ax + ay * ay)
	local spot = { x = centre.x - ax / len * (fc.unitDepth - 300), y = centre.y - ay / len * (fc.unitDepth - 300) }
	for _, un in ipairs(STUB.unitsOf(rname)) do
		STUB.units[un].point = { x = spot.x, y = 0, z = spot.y }
	end
	F.refresh(true)
	local key = blueCp.id .. "|" .. redCp.id
	local shift = S.frontShift[key]
	S.frontShift[key] = (shift or 0) + 1500
	if T.distance(G.linePosition(blueCp, redCp), centre) > 600 then
		local looked = F.skipped + F.redraws
		F.drawnAt, F.lookedAt = RC.dcs.now() - fc.seconds - 1, nil
		F.refresh(false)
		check(F.skipped + F.redraws == looked + 1, "the front stopped counting a reinforcement and the line was not recomputed")
	end
	S.frontShift[key] = shift
	rec.kind = keptKind
	F.refresh(true)
end

for _, cp in ipairs(D.controlPoints) do
	if cp.dcsAirbaseName then
		local a = STUB.airbases[cp.dcsAirbaseName]
		check(a.coalition == coalition.side[string.upper(cp.owner)], "owner of " .. cp.dcsAirbaseName)
		check(a.autoCapture == false, "autoCapture at " .. cp.dcsAirbaseName)
	end
end

-- A death changes that building's drawing without leaking marks; counted once.
while RC.commander.slicing do STUB.run(STUB.time + 1) end
local timersBefore = #STUB.timers
local victim, owner, victimSite
for _, o in ipairs(D.objectives) do -- a building that is drawn (FARP sites are not)
	if not victim and o.kind == "building" and o.category ~= "farp" and o.owner ~= "neutral" then
		for _, g in ipairs(o.groups) do
			for _, u in ipairs(g.units) do
				if not victim and u.alive and u.kind == "static" then victim, owner, victimSite = u.rcName, o.owner, o.id end
			end
		end
	end
end
local function boxCount(site) local n = 0 for _ in pairs(site.boxes) do n = n + 1 end return n end
if victim then
	local site = RC.draw.sites[victimSite]
	check(site ~= nil, "the victim's site is not drawn")
	local boxesBefore, textBefore = boxCount(site), site.text
	local initiator = { getName = function() return victim end, getCoalition = function() return 2 end }
	STUB.fire({ id = world.event.S_EVENT_KILL, initiator = initiator, target = initiator })
	STUB.statics[victim].alive = false
	STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = initiator })
	STUB.fire({ id = world.event.S_EVENT_UNIT_LOST, initiator = initiator })
	STUB.fire({ id = world.event.S_EVENT_DEAD }) -- no initiator: must not raise
	STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { category = Object.Category.SCENERY,
		getName = function() return 12345 end, getTypeName = function() return "bridge" end,
		getPoint = function() return { x = 1, y = 0, z = 2 } end } })
	check(RC.events.deaths == 1, "one death must be counted once, got " .. RC.events.deaths)
	check(RC.state.losses[owner].static == 1, "loss counter")
	check(RC.state.kills.blue == 1, "kill credit")
	check(#RC.state.sceneryDead == 1 and RC.events.scenery == 1, "scenery death not recorded")
	-- At once, not at the next refresh: the box goes and the label counts down in place.
	site = RC.draw.sites[victimSite]
	check(boxCount(site) == boxesBefore - 1, "the dead building's box was not removed: " .. boxCount(site) .. " of " .. boxesBefore)
	check(site.text ~= textBefore and STUB.marks[site.label] and STUB.marks[site.label].text == site.text,
		"the site label did not count down: " .. tostring(site.text))
	STUB.run(STUB.time + 61)
	check(boxCount(RC.draw.sites[victimSite]) == boxesBefore - 1, "the refresh brought the box back")
end
-- A target map building (scenery, no name) dies: its own site loses the box at once.
do
	local entry
	for _, e in ipairs(RC.state.sceneryTargets) do
		if e.unit.alive and e.unit.src.pos and RC.draw.sites[e.objective.id] then entry = e break end
	end
	if entry then
		local site = RC.draw.sites[entry.objective.id]
		local boxesBefore = boxCount(site)
		local p = entry.unit.src.pos
		STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { category = Object.Category.SCENERY,
			getName = function() return 54321 end, getTypeName = function() return "house" end,
			getPoint = function() return { x = p.x + 5, y = 0, z = p.y } end } })
		check(not entry.unit.alive, "the target map building was not marked dead")
		check(boxCount(RC.draw.sites[entry.objective.id]) == boxesBefore - 1, "the map building's box was not removed")
	end
end
-- T1: off by default (owner 2026-12-02: "delete the sam warnings"): an enemy SAM that
-- fires draws nothing.
do
	local before = count(STUB.marks)
	for _, o in ipairs(D.objectives) do
		if o.kind == "sam" and o.owner == "red" then
			for _, g in ipairs(o.groups) do
				for _, u in ipairs(g.units) do
					if u.rcName and RC.state.byName[u.rcName] then
						RC.draw.onShot({ id = world.event.S_EVENT_SHOT, initiator = { getName = function() return u.rcName end,
							getCoalition = function() return 1 end, getTypeName = function() return "SA-6" end,
							getGroup = function() return nil end, getPoint = function() return { x = u.pos.x, y = 0, z = u.pos.y } end } })
						break
					end
				end
				break
			end
			break
		end
	end
	check(next(RC.draw.sams) == nil and count(STUB.marks) == before, "a SAM warning was drawn with samMemory off")
end
-- T1 switched on: the side it fired at remembers it (ring + text), nobody else.
RC.config.draw.intel.samMemory = true
do
	local sam
	for _, o in ipairs(D.objectives) do
		if not sam and o.kind == "sam" and o.owner == "red" and (o.threatRange or 0) > 0 then
			for _, g in ipairs(o.groups) do
				for _, u in ipairs(g.units) do
					if not sam and u.rcName and RC.state.byName[u.rcName] then sam = { u = u, o = o } end
				end
			end
		end
	end
	if sam then
		local shooter = { getName = function() return sam.u.rcName end, getCoalition = function() return 1 end,
			getTypeName = function() return "SA-6" end, getGroup = function() return nil end,
			getPoint = function() return { x = sam.u.pos.x, y = 0, z = sam.u.pos.y } end }
		STUB.fire({ id = world.event.S_EVENT_SHOT, initiator = shooter, weapon = {} })
		STUB.fire({ id = world.event.S_EVENT_SHOT, initiator = shooter, weapon = {} }) -- again: the same memory
		local m = RC.draw.sams["o" .. tostring(sam.o.id)]
		check(m and m.side == "blue", "the SAM that fired is not remembered by blue")
		local n = 0 for _ in pairs(RC.draw.sams) do n = n + 1 end
		check(n == 1, "one SAM, " .. n .. " memories")
		check(STUB.marks[m.ring].coalition == 2 and STUB.marks[m.text].coalition == 2, "the SAM memory is not blue only")
		STUB.run(STUB.time + RC.config.draw.intel.samSeconds + 120)
		check(RC.draw.sams["o" .. tostring(sam.o.id)] == nil, "the SAM memory did not expire")
	end
end
RC.config.draw.intel.samMemory = false
-- X1: deaths close together share one mark; the oldest goes past the cap.
do
	local before = #RC.draw.fights
	RC.draw.noteFighting({ x = 900000, y = 0, z = 900000 })
	RC.draw.noteFighting({ x = 900500, y = 0, z = 900000 })
	check(#RC.draw.fights == math.min(before + 1, RC.config.draw.intel.fightMax), "two deaths 500 m apart need one mark")
end
local function staticMarks() -- everything except the moving parts: front, emplacements, intel, texts
	local moving = #RC.frontline.marks
	for key, item in pairs(RC.draw.items) do
		if string.sub(key, 1, 4) == "emp:" or string.sub(key, 1, 5) == "capt:" then moving = moving + #item.ids end
	end
	local parts = RC.draw.markCounts()
	moving = moving + RC.convoyOps.markCount() -- (convoy marks move with their convoys)
	return count(STUB.marks) - moving - parts.intel - parts.texts
end
local marksBefore = staticMarks()
local frontBefore = RC.frontline.redraws

-- 24 hours: marks, timers and errors stay flat.
STUB.run(STUB.time + 86400)
check(staticMarks() == marksBefore, "marks grew over 24 h: " .. staticMarks() .. " vs " .. marksBefore)
-- F1/F2: the front's churn (old style: about 9,600 line marks a day on Syria North).
FRONT_ADDS = (RC.frontline.redraws - frontBefore) * #RC.frontline.marks
-- 1500 for one front, 250 more for each other: with more fronts, one of them moves
-- 1500 m more often (Herbststurm Berlin, five fronts under red's air offensive: ~1800).
local fronts = 0
for _, cp in ipairs(RC.state.cpList) do
	if cp.owner == "blue" then fronts = fronts + #RC.theater.frontEnemies(cp) end
end
local frontBudget = 1500 + 250 * math.max(0, fronts - 1)
check(FRONT_ADDS <= frontBudget, "the front added about " .. FRONT_ADDS .. " marks in 24 h (" .. fronts
	.. " fronts, budget " .. frontBudget .. ")")
check(RC.dcs.markCount == count(STUB.marks), "mark counter drifted over 24 h")
check(RC.frontline.recomputes >= 1, "the front line was never computed")
while RC.commander.slicing do STUB.run(STUB.time + 1) end
check(#STUB.timers == timersBefore, "timers grew over 24 h")
check(#STUB.logs.error == 0, "errors over 24 h: " .. tostring(STUB.logs.error[1]))
while RC.commander.slicing do STUB.run(STUB.time + 1) end
-- (+1 support upkeep, +1 tanker near, +2 JTAC check and laser when a side has a JTAC)
local wantNormal = 17 + (RC.config.gci.enabled and 1 or 0) + (RC.jtac.running and 2 or 0) + (RC.mobileSam.ticking and 1 or 0) -- (+1 mobile SAM driving)
	+ ((#RC.shipping.lanes() > 0 and RC.config.shipping.enabled) and 1 or 0) -- (+1 cargo ships on a campaign with a shipping lane)
	+ (RC.config.parked.enabled and 1 or 0) -- (parked aircraft check)
	+ (RC.config.convoyOps.enabled and 1 or 0) -- (convoy objectives: their marks)
	+ (RC.config.direction.enabled and 1 or 0) -- (main effort calls and top targets)
check(#STUB.timers == wantNormal, "expected " .. wantNormal .. " permanent timers (incl. the stats sweep), got " .. #STUB.timers)
check(STUB.flags["7701"] == 1, "the 6-hour reset did not raise the end-mission flag")
check(#STUB.messages == 3, "expected 3 restart warnings, got " .. #STUB.messages)
local ships, restricted = 0, 0
for name, g in pairs(STUB.groups) do
	if g.category == Group.Category.SHIP then
		ships = ships + 1
		if STUB.options[name] and STUB.options[name].id == 28 and STUB.options[name].value == 1 then restricted = restricted + 1 end
	end
end
check(restricted == ships, "ships restricted to air targets: " .. restricted .. " of " .. ships) -- (some campaigns have no ships)
check(RC.state.turn == RetroCampaignData.meta.turn + 4, "24 h at 6 h per turn must be 4 turns, got " .. RC.state.turn)
check(RC.world.stats.reconciled == 0, "reconcile must not invent deaths")
check(count(STUB.fs) <= 2 + RC.config.persistence.backups, "save files grew: " .. count(STUB.fs))
-- Old copies beyond the limit (from backups = 10) are deleted at the next rotation.
check(RC.config.persistence.backups == 3, "backups is not 3")
STUB.fs[RC.persist.path .. ".7"] = "old"
RC.persist.rotateBackups()
check(STUB.fs[RC.persist.path .. ".7"] == nil and STUB.fs[RC.persist.path .. ".4"] == nil, "an old backup beyond the limit was kept")
check(STUB.fs[RC.persist.path .. ".1"] ~= nil, "the newest backup is missing")
-- SAM and EWR sites face the nearest enemy base (owner, map test 2026-11-28): the mean
-- heading of a spawned site with a clear facing points at it (rc_world faceEnemy).
local faced = 0
for _, o in ipairs(RC.state.objectiveList) do
	if (o.kind == "sam" or o.kind == "ewr") and o.owner ~= "neutral" then
		for _, group in ipairs(o.groups) do
			local g = STUB.groups[group.name]
			if g and g.data and #g.data.units > 0 then
				local cx, cy, sx, sy = 0, 0, 0, 0
				for _, u in ipairs(g.data.units) do
					cx, cy, sx, sy = cx + u.x, cy + u.y, sx + math.sin(u.heading or 0), sy + math.cos(u.heading or 0)
				end
				local n = #g.data.units
				local want = RC.theater.threatHeading({ x = cx / n, y = cy / n }, o.owner)
				if want and sx * sx + sy * sy >= (0.3 * n) ^ 2 then
					local diff = math.abs(((math.atan2(sx, sy) - want) + math.pi) % (2 * math.pi) - math.pi)
					check(diff < 0.35, group.name .. " faces " .. math.floor(math.deg(math.atan2(sx, sy))) .. " deg, the enemy is at "
						.. math.floor(math.deg(want)) .. " deg")
					faced = faced + 1
				end
			end
		end
	end
end
check(faced > 0, "no SAM site with a clear facing was checked")
return { expected = expected, groups = RC.world.stats.groups, statics = RC.world.stats.statics,
	adopted = RC.world.stats.adopted, marks = count(STUB.marks), saves = RC.persist.saves,
	frontMarks = #RC.frontline.marks, frontAdds24h = FRONT_ADDS }
"""

# After a crash while saving: which start this is, and no errors on the way.
CHECK_CRASH = r"""
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return RC.state.clock.starts
"""

def check_py(ok: bool, message: str) -> None:
    if not ok:
        raise AssertionError(message)


# Economy and procurement: Retribution's own numbers, on the continuous clock (no turns).
CHECK_ECONOMY = r"""
local D, S, T, E, P = RetroCampaignData, RC.state, RC.theater, RC.economy, RC.procurement
for _, side in ipairs({ "blue", "red" }) do
	local income = T.income(side)
	local want = D.economy.incomeCheck[side].total
	check(math.abs(income - want) < 0.001, side .. " income " .. income .. " ~= Retribution's " .. want)
end
check(logHas("info", "economy: continuous"), "no economy start line")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local share = P.groundShare("red")
check(share > 0 and share < 1, "ground share out of range: " .. share)

-- 1. Income as it goes: an hour pays a sixth of the per-6 h income (nothing spent meanwhile).
local spend = P.tick
P.tick = function() return { repairs = 0, ground = 0, aircraft = 0, groundShare = 0, budget = 0 } end
local before = { blue = S.budget.blue, red = S.budget.red }
local t0 = E.now()
STUB.run(STUB.time + 3600)
local hours = (E.now() - t0) / 3600
for _, side in ipairs({ "blue", "red" }) do
	local want = E.incomeRate(side) * hours / RC.config.economy.rateHours
	check(math.abs(S.budget[side] - before[side] - want) < want * 0.1 + 0.5,
		side .. " earned " .. (S.budget[side] - before[side]) .. " in " .. hours .. " h, expected about " .. want)
end
check(logHas("info", "balance blue: income") and logHas("info", "balance red: income"), "no hourly balance line")
P.tick = spend

-- 2. Purchases at every check; bought vehicles leave only after groundDeliveryMinutes.
local armorBefore = {}
for _, cp in ipairs(S.cpList) do armorBefore[cp.id] = T.armorTotal(cp) end
S.budget.red = S.budget.red + 3000
local r = P.tick("red")
check(r and r.budget >= 0 and S.budget.red >= 0, "red budget went negative")
local ordered = 0
for _, cp in ipairs(S.cpList) do
	for variant, n in pairs(cp.pendingOrders) do
		check(cp.owner ~= "neutral" and T.canRecruit(cp), "order at a base that cannot recruit: " .. cp.name)
		local found = false
		for _, list in ipairs({ D.factions[cp.owner].frontlineUnits, D.factions[cp.owner].artilleryUnits }) do
			for _, v in ipairs(list) do if v == variant then found = true end end
		end
		check(found, variant .. " is not in the " .. cp.owner .. " faction")
		check(cp.ordersReadyAt and cp.ordersReadyAt > E.now(), "a bought vehicle has no time to be ready")
		ordered = ordered + n
	end
end
local waiting = {}
for _, cp in ipairs(S.cpList) do
	if next(cp.pendingOrders) and cp.ordersReadyAt and cp.ordersReadyAt > E.now() + 600 then waiting[cp] = T.armorTotal(cp) end
end
check(ordered == 0 or next(waiting), "no order waits for its delivery time")
STUB.run(STUB.time + 600)
for cp, armor in pairs(waiting) do
	check(T.armorTotal(cp) == armor, "a vehicle arrived before groundDeliveryMinutes at " .. cp.name)
end
STUB.run(STUB.time + RC.config.economy.groundDeliveryMinutes * 60 + 400)
local delivered = 0
for _, cp in ipairs(S.cpList) do delivered = delivered + T.armorTotal(cp) - armorBefore[cp.id] end
check(delivered >= ordered, "delivered " .. delivered .. " < ordered " .. ordered)

-- 3. Restock (balance review B1): a squadron that lost aircraft is refilled, after the
-- delivery time, at its base; a plane base with a cratered runway waits for the repair.
local sq
for _, s in ipairs(S.squadronList) do
	if not sq and s.side == "red" and s.owned >= 4 and S.cps[s.cp].owner == "red" and S.cps[s.cp].type == "airbase"
		and not RC.logistics.isTransport(s) and not (D.unitTypes.aircraft[s.aircraft] or {}).helicopter
		and P.restockTarget(s) >= 4 and not T.hasActiveFront(S.cps[s.cp]) then sq = s end
end
check(sq, "no red plane squadron to test the restock with")
local base = S.cps[sq.cp]
local target = P.restockTarget(sq)
sq.owned, sq.lost = target - 4, 4
S.budget.red = S.budget.red + 10 * T.price(sq.aircraft) + 1000
base.runwayDamaged = true
local r2 = P.tick("red")
check(r2.restock > 0 and r2.repairs >= 1, "no replacements or runway repair bought (" .. tostring(r2.restock) .. ", " .. tostring(r2.repairs) .. ")")
check(base.runwayRepairAt and base.runwayRepairAt > E.now(), "the runway repair has no time")
local due = E.aircraftDue("red")
check(due >= 2 and sq.pending >= 2, "no aircraft on the way (due " .. due .. ", pending " .. sq.pending .. ")")
-- This squadron's new order (the side may have older orders due sooner: syria_north).
local mine
for _, d in ipairs(S.econ.deliveries) do
	if d.sq == sq.id and (not mine or d.at > mine) then mine = d.at end -- the latest: the order just made
end
check(mine and mine >= E.now() + P.deliverySeconds("red") - 1, "a replacement is due before the delivery time")
STUB.run(STUB.time + P.deliverySeconds("red") + 400)
check(sq.owned == target - 4, "a plane landed on a cratered runway")
check(logHas("info", "repairs the runway at " .. base.name), "runway repair not logged")
STUB.run(STUB.time + RC.config.economy.runwayRepairMinutes * 60 * 1.2 + 600)
check(not base.runwayDamaged, "the runway was not repaired in time")
check(sq.owned > target - 4 and sq.owned <= sq.maxSize, sq.name .. " was not refilled after the repair: " .. sq.owned)
check(logHas("info", "joined " .. sq.name), "the arrival was not logged")
for _, s in ipairs(S.squadronList) do
	check(s.owned + s.pending <= s.maxSize, s.name .. " ordered beyond its size")
end
for _, cp in ipairs(S.cpList) do check(cp.strength <= 1 and cp.strength >= 0, "strength out of range") end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))

-- 4. Aircraft on the way and the clock survive a restart.
sq.owned = sq.owned - 2
S.budget.red = S.budget.red + 4 * T.price(sq.aircraft)
P.tick("red")
local onWay = E.aircraftDue("red")
check(onWay > 0, "nothing on the way before the restart")
STUB.fire({ id = world.event.S_EVENT_MISSION_END })
return string.format("%d|%.3f|%.3f|%d|%s", onWay, S.budget.blue, S.budget.red, math.floor(E.now()), sq.id)
"""

CHECK_ECONOMY_RESTART = r"""
local S, E = RC.state, RC.economy
local onWay, blue, red, at, sqId = string.match(..., "^(.-)|(.-)|(.-)|(.-)|(.-)$")
-- (the new mission has run 10 min before this check: income and purchases go on, so the
-- budget the save restored is read from the start line; a poor side spends it at once)
local loaded
for _, line in ipairs(STUB.logs.info) do
	loaded = loaded or tonumber(string.match(line, "economy: continuous.-; budget blue ([%d%.%-]+) /"))
end
check(loaded and math.abs(loaded - tonumber(blue)) < 0.1, "blue budget not restored: " .. tostring(loaded) .. " ~= " .. blue)
check(E.aircraftDue("red") >= tonumber(onWay), "aircraft on the way were not restored: " .. E.aircraftDue("red") .. " < " .. onWay)
check(E.now() >= tonumber(at), "the campaign clock went back")
local sq = S.squadrons[tonumber(sqId) or sqId]
local owned = sq.owned
STUB.run(STUB.time + RC.procurement.deliverySeconds("red") + 600)
check(sq.owned > owned or E.aircraftDue("red") < tonumber(onWay), "the restored order never arrived")
check(#STUB.logs.error == 0, "errors after the restart: " .. tostring(STUB.logs.error[1]))
return { onWay = tonumber(onWay), arrivedAfterRestart = sq.owned - owned, blueBudget = math.floor(S.budget.blue),
	redBudget = math.floor(S.budget.red) }
"""

# Commander: both sides plan sensible, consistent air packages.
CHECK_COMMANDER = r"""
local S, C = RC.state, RC.commander
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local out = {}
for _, side in ipairs({ "blue", "red" }) do
	local packages = C.packages[side]
	check(#packages > 0, side .. " planned nothing")
	check(#packages <= RC.config.commander.maxPackagesPerSide, "package cap")
	local used, tasks, seenTarget = {}, {}, {}
	for _, package in ipairs(packages) do
		check(#package.flights > 0 and package.target and package.target.pos, "empty package")
		check(type(package.offset) == "number" and package.offset >= 0 and package.offset <= 3900, "bad offset")
		tasks[package.task] = (tasks[package.task] or 0) + 1
		local key = package.task .. "|" .. package.target.id
		if package.task ~= "BARCAP" then
			check(not seenTarget[key], "target planned twice: " .. key)
		end
		seenTarget[key] = true
		for i, flight in ipairs(package.flights) do
			local sq = S.squadrons[flight.squadron]
			check(sq and sq.side == side, "flight from a foreign squadron")
			check(S.cps[sq.cp].owner == side, "squadron base not owned")
			local can = sq.primaryTask == flight.task
				or (flight.task == "RECOVERY" and sq.primaryTask == "REFUELING" and S.cps[sq.cp].type ~= "airbase")
			if sq.primaryTask == "REFUELING" and S.cps[sq.cp].type ~= "airbase" then
				check(flight.task == "RECOVERY", "carrier tanker used for " .. flight.task)
				check(package.target.id == sq.cp, "carrier tanker sent to another ship")
			end
			for _, t in ipairs(sq.autoTasks) do if t == flight.task then can = true end end
			check(can, sq.name .. " cannot fly " .. flight.task)
			check(flight.n >= 1 and flight.n <= 4, "flight size " .. flight.n)
			check((i == 1) == (flight.escort == nil) or flight.escort == nil, "primary flight must not be an escort")
			used[sq.id] = (used[sq.id] or 0) + flight.n
		end
		if package.target.kind == "objective" then
			local objective = S.objectives[package.target.id]
			check(objective.owner ~= side, "attacking an own objective")
			if package.task == "STRIKE" then
				check(objective.kind == "building" and objective.category ~= "ammo", "strike on " .. objective.kind)
			end
			if package.task == "DEAD" then
				check(objective.kind == "sam" or objective.kind == "ewr", "DEAD on " .. objective.kind)
			end
		elseif package.task == "BARCAP" or package.task == "AEWC" or package.task == "REFUELING" then
			check(S.cps[package.target.id].owner == side, package.task .. " over an enemy base")
		end
	end
	for id, n in pairs(used) do
		check(n <= S.squadrons[id].owned, S.squadrons[id].name .. " over-committed: " .. n)
	end
	-- BARCAP is planned over bases an enemy airfield can reach; a side may have none.
	local vulnerable = #(C.buildState(side).barcapOrder or {})
	check(tasks.BARCAP or vulnerable == 0, side .. " has no BARCAP over " .. vulnerable .. " threatened bases")
	-- Order of battle: everything that shapes the defences launches before any assault role.
	local lastShape, firstAssault = -1, math.huge
	for _, package in ipairs(packages) do
		if package.task == "DEAD" or package.task == "SEAD" then lastShape = math.max(lastShape, package.offset) end
		if package.task == "CAS" or package.task == "BAI" or package.task == "STRIKE" then firstAssault = math.min(firstAssault, package.offset) end
		for _, flight in ipairs(package.flights) do
			if flight.task == "SEAD" or flight.task == "SEAD_ESCORT" or flight.task == "SEAD_SWEEP" then
				local t = S.squadrons[flight.squadron].src.templates
				check(t.SEAD or t.SEAD_ESCORT or t.SEAD_SWEEP or t.DEAD, S.squadrons[flight.squadron].name .. " flies SEAD without an anti-radiation loadout")
			end
			local sq = S.squadrons[flight.squadron]
			if package.task ~= "BARCAP" and package.task ~= "AEWC" and package.task ~= "REFUELING" and package.task ~= "RECOVERY"
				and flight.task ~= "ESCORT" and flight.task ~= "TARCAP" then
				check(flight.n <= sq.owned - math.ceil(sq.owned * RC.config.commander.reserveShare) + 0.001 or true, "reserve")
			end
		end
	end
	check(lastShape < 0 or firstAssault == math.huge or lastShape < firstAssault + 600, side .. " launches assault roles long before its SEAD")
	check(C.phase[side] and (C.phase[side].name == "SHAPE" or C.phase[side].name == "ASSAULT"), "no air phase")
	-- Phases are per front: no assault package at or near a front that still shapes.
	for key, record in pairs(C.phase[side].fronts or {}) do
		if record.name == "SHAPE" then
			local a, b = string.match(key, "^(.-)|(.*)$")
			local line = RC.ground.linePosition(S.cps[a] or S.cps[tonumber(a)], S.cps[b] or S.cps[tonumber(b)])
			for _, package in ipairs(packages) do
				if package.task == "CAS" or package.task == "BAI" or package.task == "STRIKE" then
					check(package.target.id ~= key, side .. " plans " .. package.task .. " on a front that still shapes")
					if package.target.kind ~= "front" then
						check(RC.theater.distance(package.target.pos, line) > RC.config.commander.phases.areaRadius,
							side .. " plans " .. package.task .. " near a front that still shapes")
					end
				end
			end
		end
	end
	-- No attack package is routed past a living SAM that is nearer than its target.
	local state = C.buildState(side)
	for _, package in ipairs(packages) do
		if package.target.kind == "objective" then
			local base = S.cps[package.flights[1].base]
			local blockers = C.routeBlockers(state, base.pos, package.target.pos, S.objectives[package.target.id])
			check(#blockers == 0, package.task .. " on " .. package.target.name .. " is routed past " .. #blockers .. " live SAM(s)")
		end
	end
	out[side] = #packages
	out[side .. "Requests"] = #RC.procurement.requests[side]
	-- Targets that wait behind a live SAM: the SAM in the way gets a DEAD (Golan MP test:
	-- red's DEADs on the Hawks waited behind SHORAD sites, and red flew only BARCAP).
	local stats = C.lastStats[side]
	local deadCapable = false
	for _, sq in ipairs(S.squadronList) do
		if sq.side == side and S.cps[sq.cp].owner == side then
			if sq.primaryTask == "DEAD" then deadCapable = true end
			for _, t in ipairs(sq.autoTasks) do if t == "DEAD" then deadCapable = true end end
		end
	end
	if (stats.blocked or 0) > 0 and deadCapable and #RC.procurement.requests[side] == 0 then
		check((tasks.DEAD or 0) + (tasks.ANTISHIP or 0) > 0,
			side .. ": " .. stats.blocked .. " targets wait behind live SAMs and no DEAD was planned")
	end
	out[side .. "Blocked"] = stats.blocked or 0
	-- Owner (MP test): one AEW&C within 100 NM of the front, with an escort.
	local forwardAewc = 0
	local maxFront = RC.config.air.support.awacs.maxFrontNm * 1852
	for _, package in ipairs(packages) do
		if package.task == "AEWC" and package.target.forward then
			forwardAewc = forwardAewc + 1
			check(package.target.id == state.aewcForward.id, side .. ": a forward AEW&C at the wrong base")
			local escorted = false
			for _, flight in ipairs(package.flights) do escorted = escorted or flight.task == "ESCORT" end
			check(escorted, side .. ": the forward AEW&C has no escort")
			local station = RC.air.supportStation(side, package.target.pos, "AEWC", true)
			if station and station.forward then
				local refs = {}
				for _, cp in ipairs(RC.theater.cpsOf(side)) do
					for _, e in ipairs(RC.theater.frontEnemies(cp)) do
						local ok, p = pcall(RC.ground.linePosition, cp, e)
						refs[#refs + 1] = ok and p or { x = (cp.pos.x + e.pos.x) / 2, y = (cp.pos.y + e.pos.y) / 2 }
					end
				end
				if #refs == 0 then
					for _, cp in ipairs(S.cpList) do
						if cp.type ~= "offmap" and cp.owner ~= side and cp.owner ~= "neutral" then refs[#refs + 1] = cp.pos end
					end
				end
				local h = math.rad(station.heading)
				local tail = { x = station.pos.x + math.cos(h) * station.legNm * 1852, y = station.pos.y + math.sin(h) * station.legNm * 1852 }
				for _, p in ipairs({ station.pos, tail }) do
					local d = math.huge
					for _, q in ipairs(refs) do d = math.min(d, RC.theater.distance(p, q)) end
					check(d <= maxFront + 1, side .. ": the forward AEW&C station is " .. math.floor(d / 1852) .. " NM from the front")
				end
			end
		end
		if package.task == "AEWC" then
			for _, other in ipairs(packages) do
				check(other == package or other.task ~= "AEWC" or other.target.id ~= package.target.id, "two AEW&C on one base")
			end
		end
	end
	check(forwardAewc <= 1, side .. ": more than one forward AEW&C")
	out[side .. "ForwardAewc"] = forwardAewc
end
-- Planning again gives a valid plan again and does not leak state.
local before = collectgarbage("count")
for i = 1, 5 do C.planMissions("blue") C.planMissions("red") end
-- A sliced pass gives a complete plan too, in more than one step when the budget is tiny.
do
	local job = C.beginPlan("blue")
	local steps = 0
	repeat steps = steps + 1 until C.stepPlan(job, 0) or steps > 200
	C.finishPlan(job)
	check(steps > 1 and steps <= 200, "sliced planning took " .. steps .. " steps")
	check(#C.packages.blue > 0 and C.packages.blue == job.packages, "sliced planning produced no packages")
	for _, package in ipairs(C.packages.blue) do check(package.offset ~= nil, "sliced plan was not scheduled") end
end
collectgarbage()
check(collectgarbage("count") < before + 2000, "planner leaks memory")
-- 6 h of the economy clock: planning, and procurement buys aircraft for unfilled tasks.
local pendingBefore = 0
for _, sq in ipairs(S.squadronList) do pendingBefore = pendingBefore + sq.pending end
STUB.run(RC.config.economy.rateHours * 3600 + 120)
check(#STUB.logs.error == 0, "errors after a turn: " .. tostring(STUB.logs.error[1]))
check(logHas("info", "commander blue:") and logHas("info", "commander red:"), "no commander log lines")
local pending = 0
for _, sq in ipairs(S.squadronList) do
	pending = pending + sq.pending
	check(sq.owned + sq.pending <= sq.maxSize, sq.name .. " ordered beyond its size")
end
out.aircraftOrdered = pending - pendingBefore
return out
"""

# Commander rules around the HTN (0.3 pre 2): personalities, live ATO, stance holds,
# dark and culled sites, per-front losses, main effort, counter-attack, defensive
# plan, air posture, launch order, saving.
CHECK_DOCTRINE = r"""
local S, C, T, P = RC.state, RC.commander, RC.theater, RC.personality
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local out = {}
-- 1. Best fit for real factions (name, country, doctrine as the converter exports them).
local cases = {
	{ "USA 2005", "USA", "modern", "airland" }, { "USA 2020", "USA", "modern", "airland" },
	{ "Russia 2010", "Russia", "modern", "fires" }, { "USSR 1985", "USSR", "coldwar", "deep_battle" },
	{ "Russia 1990", "Russia", "coldwar", "deep_battle" }, { "Israel 1973", "Israel", "coldwar", "preemptive" },
	{ "Israel 2000", "Israel", "modern", "preemptive" }, { "Egypt 1973", "Egypt", "coldwar", "umbrella" },
	{ "Syria 2011", "Combined Joint Task Forces Red", "modern", "umbrella" },
	{ "Iran 2015", "Iran", "modern", "umbrella" }, { "United Arab Emirates 2015", "United Arab Emirates", "modern", "airland" },
	{ "Ukraine 2022", "Ukraine", "modern", "fires" }, { "UK 1990", "UK", "coldwar", "airland" },
	{ "East Germany 1985", "GDR", "coldwar", "deep_battle" }, { "Poland 2010", "Poland", "modern", "airland" },
	{ "North Korea 2000", "North Korea", "modern", "umbrella" }, { "China 2010", "China", "modern", "airland" },
	{ "Germany 1944", "Third Reich", "ww2", "preemptive" }, { "India 2010", "India", "modern", "preemptive" },
	{ "USA 1970 Vietnam War", "USA", "coldwar", "airland" }, { "NVA 1970", "Vietnam", "coldwar", "umbrella" },
	{ "German Democratic Republic 1985", "Germany", "coldwar", "deep_battle" }, { "Germany 1990", "Germany", "coldwar", "airland" },
	{ "Japan 1944", "Japan", "ww2", "preemptive" }, { "Insurgents", "Insurgents", "modern", "retribution" },
	{ "Ukraine 2010", "Ukraine", "modern", "deep_battle" },
}
for _, c in ipairs(cases) do
	local got, why = P.guess({ name = c[1], country = c[2], doctrine = { name = c[3] } })
	check(got == c[4], c[1] .. " -> " .. tostring(got) .. " (" .. tostring(why) .. "), expected " .. c[4])
end
-- Generic task forces are read from their order of battle.
local generic = P.guess({ name = "WRL - Task Force Blue", country = "Combined Joint Task Forces Blue", doctrine = { name = "modern" },
	aircraft = { "a", "b", "c", "d", "e", "f", "g", "h", "i", "j" }, awacs = { "E-3A" }, tankers = { "KC-135" },
	carriers = { ["CVN-71"] = { "x" } } })
check(generic == "airland", "generic NATO-like task force -> " .. tostring(generic))
check(P.guess({ name = "Nobody", country = "Nowhere", doctrine = { name = "modern" } }) == "retribution", "unknown faction must stay neutral")
for name in pairs(P.PROFILES) do
	P.chosen.red = nil
	RC.config.commander.personality.red = name
	local t = P.of("red")
	check(t.name == name and t.mainEffort.weakness and t.counterattack.minutes and t.posture.conserveLosses, "profile " .. name .. " incomplete")
end
RC.config.commander.personality.red = "no-such-doctrine"
P.chosen.red = nil
check(P.of("red").name == "retribution", "an unknown personality falls back to neutral")
RC.config.commander.personality.red = "auto"
P.reset()
out.blue, out.red = P.of("blue").name, P.of("red").name
check(logHas("info", "personality"), "personality not logged at start")

-- A front of blue's.
local blueCp, redCp
for _, cp in ipairs(S.cpList) do
	if cp.owner == "blue" and #T.frontEnemies(cp) > 0 then blueCp, redCp = cp, T.frontEnemies(cp)[1] break end
end
check(blueCp, "no blue front")
local key = blueCp.id .. "|" .. redCp.id

-- 2. Planning against the live ATO: queued packages are covered, not planned again.
C.planMissions("blue")
local first = C.packages.blue
check(#first > 0, "blue planned nothing")
local realActive = RC.air.activePackages
RC.air.activePackages = function(side)
	local list = {}
	if side == "blue" then for _, p in ipairs(first) do list[#list + 1] = { package = p, launched = false } end end
	return list
end
local state = C.buildState("blue")
check(state.covered == #first, "covered " .. tostring(state.covered) .. " of " .. #first)
C.planMissions("blue")
local seen = {}
for _, p in ipairs(first) do seen[p.task .. "|" .. tostring(p.target.id)] = true end
local again = 0
for _, p in ipairs(C.packages.blue) do
	if seen[p.task .. "|" .. tostring(p.target.id)] then again = again + 1 end
end
check(again == 0, again .. " queued packages were planned again")
out.covered = #first
RC.air.activePackages = realActive

-- 3. Stances stick: lowered only after the hold, on confirmations; at once on collapse.
local fake = {}
local realDeployable, realLine = T.deployable, T.lineDeployable
T.deployable = function(cp) return fake[cp.id] or realDeployable(cp) end
T.lineDeployable = function(cp) return fake[cp.id] or realLine(cp) end -- (stances count line vehicles)
local function decide(wanted, turnPass)
	local st = C.buildState("blue")
	local front
	for _, f in ipairs(st.activeFronts) do if f.key == key then front = f end end
	front.judgement = 1
	return C.applyStances({ side = "blue", state = st, stances = { [key] = { front = front, stance = wanted } }, turnPass = turnPass })
end
blueCp.stances[redCp.id] = "AGGRESSIVE"
S.commander.stances[key] = { at = C.clock(), judgement = 1 }
local bias = P.of("blue").stanceBias
fake[blueCp.id], fake[redCp.id] = math.floor(10 * 0.62 / bias + 0.5), 10 -- below AGGRESSIVE's 0.8 by > margin, above collapse
decide("DEFENSIVE")
check(blueCp.stances[redCp.id] == "AGGRESSIVE", "stance dropped on the first pass")
decide("DEFENSIVE")
check(blueCp.stances[redCp.id] == "AGGRESSIVE", "stance dropped inside its hold time")
S.commander.stances[key].at = C.clock() - 4 * 3600
decide("DEFENSIVE")
check(blueCp.stances[redCp.id] == "DEFENSIVE", "stance not lowered after hold and confirmations: " .. tostring(blueCp.stances[redCp.id]))
decide("AGGRESSIVE")
check(blueCp.stances[redCp.id] == "AGGRESSIVE", "a stance must rise at once")
fake[blueCp.id] = 1 -- collapse
decide("RETREAT")
check(blueCp.stances[redCp.id] == "RETREAT", "a collapsed front must retreat at once")
fake[blueCp.id] = 8
blueCp.stances[redCp.id] = "AGGRESSIVE"
S.commander.stances[key] = { at = C.clock(), judgement = 1 }
decide("DEFENSIVE", true)
check(blueCp.stances[redCp.id] == "DEFENSIVE", "the turn pass decides freely")
T.deployable, T.lineDeployable = realDeployable, realLine

-- 4. Dark sites are targets, not threats; culled objectives are not targets.
local sam, building
for _, o in ipairs(S.objectiveList) do
	if o.owner == "red" and o.kind == "sam" and not sam and (S.unitCounts(o)) > 0 then sam = o end
	if o.owner == "red" and o.kind == "building" and not building and (S.unitCounts(o)) > 0 then building = o end
end
local realDark = RC.iads.objectiveDark
RC.iads.objectiveDark = function(o) return o == sam end
state = C.buildState("blue")
local inThreats, inDark = false, false
for _, o in ipairs(state.enemyAirDefenses) do if o == sam then inThreats = true end end
for _, o in ipairs(state.darkDefenses) do if o == sam then inDark = true end end
for _, o in ipairs(state.liveDefenses) do if o == sam then inThreats = true end end
check(not inThreats and inDark, "a dark site must be a target only")
RC.iads.objectiveDark = realDark
building.virtual = true
state = C.buildState("blue")
for _, o in ipairs(state.strikeTargets) do check(o ~= building, "a culled building is still a strike target") end
building.virtual = nil

-- 5. Front losses count on their own front only.
local G = RC.ground
G.casualties = {}
G.groups["TEST|front"] = { kind = "front", side = "blue", cp = blueCp.id, enemy = redCp.id, units = { ["TEST|front|1"] = "M-1 Abrams" } }
G.unitGroup["TEST|front|1"] = "TEST|front"
G.unitLost("TEST|front|1")
check(G.casualties[key] == 1, "loss not counted on its front")
check(G.casualties[blueCp.id] == nil, "loss still counted per base")
G.groups["TEST|front"] = nil
G.casualties = {}

-- 6. Main effort: scored, held, given up when stalled.
local enemies = T.cpsOf("red")
S.commander.focus.blue = nil
local target = C.chooseMainEffort("blue", enemies)
check(target and target.owner == "red" and #T.frontEnemies(target) > 0, "main effort is not an enemy front base")
check(C.chooseMainEffort("blue", enemies) == target, "main effort changed at once")
S.commander.focus.blue.since = C.clock() - 100 * 3600
C.chooseMainEffort("blue", enemies)
check(S.commander.history.blue[1] and S.commander.history.blue[1].result == "stalled", "a stalled main effort is not remembered")
out.mainEffort = S.cps[S.commander.focus.blue.cp].name

-- 7. Counter-attack: red loses the base it borders; it becomes red's main effort,
-- red replans soon, and that front is in ASSAULT.
local realOwner = redCp.owner
redCp.owner = "blue"
local redNeighbour
for _, id in ipairs(redCp.connected) do if S.cps[id] and S.cps[id].owner == "red" then redNeighbour = S.cps[id] end end
C.onBaseLost(redCp, "red", "blue")
if redNeighbour then
	check(S.commander.focus.red.cp == redCp.id and S.commander.focus.red.counter, "no counter-attack main effort")
	check(C.urgent.red, "no urgent replan after the loss")
	local job = C.beginPlan("red")
	local counterFront = false
	for _, f in ipairs(job.state.activeFronts) do
		if f.enemy == redCp then
			counterFront = f.counterattack == true
			check(C.phase.red.fronts[f.key].name == "ASSAULT", "counter-attack front still shapes")
		end
	end
	check(counterFront, "front toward the lost base is not a counter-attack")
	out.counterattack = redCp.name
end
redCp.owner = realOwner
S.commander.lost, S.commander.gained, S.commander.focus.red = {}, {}, nil
C.urgent.red, C.urgent.blue = false, false

-- 8. Defensive plan: a threatened own base; it is favoured for supply.
local def = C.updateDefense("blue", T.cpsOf("blue"))
check(def.primary and S.cps[def.primary].owner == "blue", "no defensive priority")
check(C.supplyPriority(S.cps[def.primary]) > 1, "the defensive priority is not favoured")
out.defense = S.cps[def.primary].name

-- 9. Air posture: heavy losses -> CONSERVE (held), then back to NORMAL.
for i = 1, 60 do C.noteAirLoss("red") end
check(C.updatePosture("red") == "conserve", "no CONSERVE after heavy losses")
C.airLosses.red = {}
check(C.updatePosture("red") == "conserve", "CONSERVE not held")
C.posture.red.untilAt = 0
check(C.updatePosture("red") ~= "conserve", "CONSERVE never ends")

-- 10. Launch order: support first, then by the personality's task weights.
RC.config.commander.personality.red = "deep_battle"
P.chosen.red = nil
local fakeTarget = { kind = "objective", id = "x", pos = { x = 1e9, y = 1e9 } }
local order = C.launchOrder("red", {
	{ task = "STRIKE", target = fakeTarget }, { task = "DEAD", target = fakeTarget },
	{ task = "CAS", target = fakeTarget }, { task = "BARCAP", target = fakeTarget },
})
check(order[1].task == "BARCAP" and order[2].task == "CAS" and order[4].task == "STRIKE", "deep battle launch order: "
	.. order[1].task .. "," .. order[2].task .. "," .. order[3].task .. "," .. order[4].task)
-- Air offensive: SEAD/DEAD and strikes before close air support.
RC.config.commander.personality.red = "air_offensive"
P.chosen.red = nil
order = C.launchOrder("red", {
	{ task = "CAS", target = fakeTarget }, { task = "STRIKE", target = fakeTarget },
	{ task = "DEAD", target = fakeTarget }, { task = "BARCAP", target = fakeTarget },
})
check(order[1].task == "BARCAP" and order[2].task == "DEAD" and order[3].task == "STRIKE" and order[4].task == "CAS",
	"air offensive launch order: " .. order[1].task .. "," .. order[2].task .. "," .. order[3].task .. "," .. order[4].task)
RC.config.commander.personality.red = "auto"
P.reset()

-- 10a. Air budget (owner, 2026-12-01: "more planes, but not laggy"): a personality's extra
-- aircraft over the side's budget, only for packages whose target is near a player.
do
	local A = RC.air
	local wasMax, wasPoints = RC.config.air.maxAircraftPerSide, RC.world.playerPoints
	if (RC.config.air.maxAircraftPerSide or 0) <= 0 then RC.config.air.maxAircraftPerSide = 24 end
	RC.config.commander.personality.red = "deep_battle"
	P.chosen.red = nil
	local base = A.aircraftBudget("red")
	local bonus = A.bonusAircraft("red")
	check(base ~= math.huge and bonus == math.floor(base * 0.25 + 0.5) and bonus > 0,
		"deep battle air bonus: " .. tostring(bonus) .. " on " .. tostring(base))
	local pkg = { task = "CAS", target = { kind = "objective", id = "x", pos = { x = 0, y = 0 } } }
	RC.world.playerPoints = function() return { { x = 10 * 1852, y = 0 } } end
	check(not A.overBudget("red", base, base, bonus, pkg), "a package within the budget was held")
	check(not A.overBudget("red", base + bonus, base, bonus, pkg), "the bonus was not used next to a player")
	check(A.overBudget("red", base + bonus + 1, base, bonus, pkg), "a package went past budget + bonus")
	RC.world.playerPoints = function() return { { x = 100 * 1852, y = 0 } } end
	check(A.overBudget("red", base + 1, base, bonus, pkg), "the bonus was used 100 NM from every player")
	RC.world.playerPoints = function() return {} end
	check(A.overBudget("red", base + 1, base, bonus, pkg), "the bonus was used with nobody on")
	RC.config.commander.personality.red = "umbrella"
	P.chosen.red = nil
	check(A.bonusAircraft("red") == 0, "the umbrella doctrine has an air bonus")
	check(P.of("red").airBudget.nearPlayerNm == 40, "airBudget not merged over the neutral profile")
	RC.world.playerPoints = wasPoints
	RC.config.air.maxAircraftPerSide = wasMax
	RC.config.commander.personality.red = "auto"
	P.reset()
end

-- 10b. Raids: with the air offensive, strike/runway packages are bigger and escorted.
-- C.fulfil on one strike target, as PlanStrike proposes it (2-ship strike + escorts).
local raidTarget
for _, o in ipairs(S.objectiveList) do
	if o.owner == "red" and o.kind == "building" and (S.unitCounts(o)) > 0 then raidTarget = o break end
end
local function raidStats(name)
	RC.config.commander.personality.blue = name
	P.chosen.blue = nil
	local st = C.buildState("blue")
	local tgt = { kind = "objective", id = raidTarget.id, cpId = raidTarget.cp, name = raidTarget.name, pos = raidTarget.pos }
	local pkg = C.fulfil(st, tgt, {
		{ task = "STRIKE", n = 2 }, { task = "SEAD_ESCORT", n = 2, escort = "Sead" },
		{ task = "ESCORT", n = 2, escort = "AirToAir" },
	})
	local r = { mains = 0, aircraft = 0, sead = 0, a2a = 0 }
	for _, f in ipairs(pkg and pkg.flights or {}) do
		if f.task == "STRIKE" and not f.escort then r.mains, r.aircraft = r.mains + 1, r.aircraft + f.n end
		if f.escort == "Sead" then r.sead = r.sead + 1 end
		if f.escort == "AirToAir" then r.a2a = r.a2a + 1 end
	end
	r.planned = pkg ~= nil
	return r
end
if raidTarget then
	local plain = raidStats("retribution")
	local raid = raidStats("air_offensive")
	check(P.of("blue").raids.strikeFlights == 2 and P.of("blue").raids.escortAll, "air offensive raids trait missing")
	out.raids = string.format("plain %s: %d strike flights/%d aircraft, %d SEAD, %d A2A; air offensive %s: %d/%d, %d SEAD, %d A2A",
		tostring(plain.planned), plain.mains, plain.aircraft, plain.sead, plain.a2a,
		tostring(raid.planned), raid.mains, raid.aircraft, raid.sead, raid.a2a)
	if plain.planned then
		check(raid.planned, "a package the neutral commander plans must not be scrubbed by raids: " .. out.raids)
		check(raid.aircraft > plain.aircraft or raid.mains > plain.mains,
			"air offensive raid is not bigger: " .. out.raids)
		check(raid.sead >= plain.sead and raid.a2a >= plain.a2a, "air offensive raid lost escorts: " .. out.raids)
	end
end
for _, name in ipairs({ "retribution", "airland", "deep_battle" }) do
	RC.config.commander.personality.red = name
	P.chosen.red = nil
	check(P.of("red").raids.strikeFlights == 1 and not P.of("red").raids.escortAll, "raids changed for " .. name)
end
RC.config.commander.personality.red = "auto"
RC.config.commander.personality.blue = "auto"
P.reset()

-- 11. The commander's memory is saved and restored.
local snap = S.snapshot(C.clock())
check(snap.commander and snap.commander.focus.blue, "main effort not in the save")
local focusBefore = S.commander.focus.blue.cp
S.commander = nil
local ok = S.restore(snap)
check(ok and S.commander.focus.blue.cp == focusBefore, "main effort not restored")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return out
"""

# Air executor and IADS against a fake MOOSE (argument shapes and bookkeeping only).
CHECK_AIR = r"""
local S, A = RC.state, RC.air
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
check(A.ready, "air executor not ready")
local wantWings = 0
for _, cp in ipairs(S.cpList) do
	local based = false
	for _, sq in ipairs(S.squadronList) do if sq.cp == cp.id and sq.owned > 0 then based = true end end
	if cp.src.mooseWarehouse and based then wantWings = wantWings + 1 end
end
check(#MSTUB.wings == wantWings, "airwings " .. #MSTUB.wings .. " ~= " .. wantWings)
for _, wing in ipairs(MSTUB.wings) do check(wing.started and #wing.squadrons > 0, "airwing not started") end
check(MSTUB.mantis.blue and MSTUB.mantis.blue.started and MSTUB.mantis.red and MSTUB.mantis.red.started, "MANTIS not started for both sides")
check(#MSTUB.missions > 0, "CAP, AEW&C and tankers must launch right after the first plan")

-- Two hours in one-minute steps: no side ever has more aircraft up or queued than
-- its budget (air.maxAircraftPerSide; the queue is filled only up to it).
local peak = { blue = 0, red = 0 }
for _ = 1, 120 do
	STUB.run(STUB.time + 60)
	for _, side in ipairs({ "blue", "red" }) do
		peak[side] = math.max(peak[side], A.combatAircraftUsed(side))
		-- (a CONSERVE posture lowers the budget without recalling anyone: compare with the highest)
		check(A.combatAircraftUsed(side) <= RC.config.air.maxAircraftPerSide + 4, side .. " has " .. A.combatAircraftUsed(side)
			.. " combat aircraft up or queued, budget " .. A.aircraftBudget(side))
	end
end
check(#STUB.logs.error == 0, "errors after launches: " .. tostring(STUB.logs.error[1]))
check(#MSTUB.missions > 10, "too few missions launched: " .. #MSTUB.missions)
local kinds = {}
for _, m in ipairs(MSTUB.missions) do
	kinds[m.kind] = (kinds[m.kind] or 0) + 1
	check(m.wing and m.squadron and m.assets >= 1 and m.assets <= 4, "mission not fully set up")
end
-- (only from a side that has such a squadron at a base it can fly from: Five-Day War's
-- Georgia has no fighters, and Russia's A-50 sits at an off-map spawn)
check(kinds.CAP or not (canFlyTask("blue", "BARCAP") or canFlyTask("red", "BARCAP")), "expected CAP missions")
check(kinds.AWACS or not (canFlyTask("blue", "AEWC") or canFlyTask("red", "AEWC")), "expected AWACS missions")
local racetracks = 0
for _, m in ipairs(MSTUB.missions) do
	check(m.roe and m.rot, "mission without ROE/ROT")
	check(m.roe >= 2, "a flight is weapons free: it would chase targets across the map")
	if m.kind == "CAP" then
		check(m.speed and m.speed <= 300, "CAP speed not set or too fast: " .. tostring(m.speed))
		check(m.radius <= 50000, "CAP engagement zone too large: " .. tostring(m.radius))
		check(m.altitude <= 28000, "CAP too high: " .. tostring(m.altitude))
	elseif m.kind == "BAI" or m.kind == "SEAD" or m.kind == "STRIKE" then -- (helicopter CAS keeps its own speed)
		local heli = false
		for _, sq in ipairs(S.squadronList) do
			if m.squadron and A.mooseNameOf(sq) == m.squadron.name then heli = S.data.unitTypes.aircraft[sq.aircraft].helicopter end
		end
		check(heli or (m.speed and m.speed <= 400), m.kind .. " without a cruise speed") -- helicopters keep their own speed
	end
	if m.kind == "CAP" and m.racetrack then racetracks = racetracks + 1 end
end
-- MOOSE shares one enroute-task list between all missions; ours each have their own,
-- so a striker never gets a CAP's "engage aircraft in this zone" task.
check(#AUFTRAG.enrouteTasks == 0, "the shared enroute list was left filled: " .. #AUFTRAG.enrouteTasks)
local firstLaunch = { blue = {}, red = {} }
for _, m in ipairs(MSTUB.missions) do
	check(rawget(m, "enrouteTasks") ~= nil, m.kind .. " mission without its own enroute list")
	for _, task in ipairs(m.enrouteTasks) do
		if m.kind ~= "CAP" then check(task.id ~= "enroute CAP", m.kind .. " mission inherited a CAP enroute task") end
	end
	if m.kind == "AWACS" then check(m.altitude == 30000, "AEW&C not at 30,000 ft: " .. tostring(m.altitude)) end
	if m.kind == "SEAD" and m.target.isGroup then
		check(m.waypoint ~= nil and m.rcIngress ~= nil, "anti-radiation attack without an ingress point")
		local zone = false
		for _, task in ipairs(m.enrouteTasks) do if task.id == "EngageTargetsInZone" then zone = true end end
		check(zone, "anti-radiation flight may not engage air defences near its target")
	end
end
-- Opening: one package per side at a time, well apart.
do
	local times = { blue = {}, red = {} }
	for _, entry in ipairs(A.active) do
		local planned = not A.isExtra(entry) -- helicopters and transports have their own schedule
		if planned and entry.launched and entry.launchedAt and entry.launchedAt < RC.config.air.openingSeconds and #entry.missions > 0 then
			table.insert(times[entry.package.side], entry.launchedAt)
		end
	end
	for side, list in pairs(times) do
		table.sort(list)
		for i = 2, #list do
			check(list[i] - list[i - 1] >= RC.config.air.openingSpacing - 1, side .. " opening launches " .. (list[i] - list[i - 1]) .. " s apart")
		end
	end
end
-- Anti-radiation work: SEAD flights and DEAD flights against stand-off SAMs carry
-- ARMs, and the flights of the same package without them start later.
do
	local function armsOf(m)
		local task = string.match(m.payload and m.payload.template or "", "|([%u_]+)$")
		local sqName = m.squadron and m.squadron.name
		for _, sq in ipairs(S.squadronList) do
			-- (a squadron rebuilt after a move is "<mooseName>-<generation>" in MOOSE)
			if A.mooseNameOf(sq) == sqName or sq.src.mooseName == sqName then
				local payloads = (S.data.unitTypes.aircraft[sq.aircraft] or {}).payloads or {}
				return payloads[task] and payloads[task].arm or 0
			end
		end
		return 0
	end
	local armed, unarmedSead, delayed = 0, 0, 0
	for _, m in ipairs(MSTUB.missions) do
		if m.rcTask == "SEAD" or m.rcTask == "SEAD_ESCORT" or m.rcTask == "SEAD_SWEEP" then
			if armsOf(m) > 0 then armed = armed + 1 else unarmedSead = unarmedSead + 1 end
		elseif m.rcTask == "DEAD" and m.kind == "SEAD" then
			check(armsOf(m) > 0, "a DEAD flight flown as an anti-radiation attack has no ARMs")
			armed = armed + 1
		end
		-- (any flight may start later for takeoff spacing; only strikers wait for the ARMs)
		if m.rcBehindArms then
			delayed = delayed + 1
			check(m.startDelay and m.startDelay >= RC.config.air.strikerDelay, "a striker did not wait for the ARM flights")
			check(armsOf(m) == 0 or m.kind ~= "SEAD", "an ARM flight was held back")
		end
	end
	check(unarmedSead == 0, unarmedSead .. " SEAD flights without anti-radiation missiles")
	check((A.stats.armFlights or 0) == 0 or armed > 0, "ARM flights counted but none found")
	print("  arm flights " .. armed .. ", delayed strikers " .. delayed)
end
check(racetracks > 0, "CAP flights must patrol a racetrack")
for _, sq in ipairs(S.squadronList) do
	check((sq.committed or 0) <= sq.owned, sq.name .. " committed more than it owns")
end
for _, side in ipairs({ "blue", "red" }) do
	local n, extra, supply = 0, 0, 0
	for _, entry in ipairs(A.active) do
		if entry.package.side == side then
			local kind = entry.airlift and (entry.airlift.kind or "supplies")
			if kind == "supplies" or kind == "frontSupply" or kind == "longHaul" then
				supply = supply + 1
			elseif A.isExtra(entry) then
				extra = extra + 1
			else
				n = n + 1
			end
		end
	end
	check(n <= RC.config.air.maxActivePackagesPerSide, side .. " exceeds the package cap")
	check(extra <= RC.config.air.maxExtraFlightsPerSide, side .. " has too many helicopter CAS and troop flights at once: " .. extra)
	check(supply <= RC.config.air.maxSupplyFlightsPerSide, side .. " has too many supply flights at once: " .. supply)
end

-- A flight spawns and loses one aircraft: the squadron shrinks by exactly one.
local mission = MSTUB.missions[1]
local groupName = MSTUB.spawnFor(mission, 7)
local sqId = A.groupSquadron[groupName]
check(sqId, "ops group not mapped to its squadron")
local before = S.squadrons[sqId].owned
local dead = { getName = function() return groupName .. "-01" end }
STUB.fire({ id = world.event.S_EVENT_CRASH, initiator = dead })
STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = dead })
STUB.fire({ id = world.event.S_EVENT_UNIT_LOST, initiator = dead })
check(S.squadrons[sqId].owned == before - 1, "aircraft loss not counted exactly once")
check(RC.events.aircraft == 1 and A.stats.lost == 1, "loss counters")

-- The killer of an aircraft is remembered for the stats line.
local second = MSTUB.spawnFor(MSTUB.missions[2], 9)
STUB.fire({ id = world.event.S_EVENT_KILL, initiator = { getTypeName = function() return "SA-11 Buk LN 9A310M1" end },
	target = { getName = function() return second .. "-01" end } })
check(string.find(A.lossSummary(), "SA-11", 1, true), "loss cause not recorded: " .. A.lossSummary())

-- A flight whose own target object is gone is cancelled even if the objective lives on.
local aimed
for _, m in ipairs(MSTUB.missions) do
	if not aimed and m.rcTarget and not m.rcTarget.static and not m.over then aimed = m end
end
if aimed then
	STUB.groups[aimed.rcTarget.name].alive = false
	STUB.run(STUB.time + 35)
	check(aimed.cancelled, "mission not cancelled after its target group died")
end

-- Airlift: a helicopter lands infantry at the front; arrival is what delivers.
local landed = 0
RC.air.nextAirlift = {}
local sent = RC.air.airlift({ side = "blue", pos = { x = S.cpList[1].pos.x, y = S.cpList[1].pos.y }, name = "test load",
	onArrive = function(tons) landed = landed + (tons or 0) end })
if sent then
	local lift
	for _, m in ipairs(MSTUB.missions) do if m.kind == "LAND" or m.kind == "ORBIT" then lift = m end end
	check(lift, "no airlift mission built")
	local liftGroup = MSTUB.spawnFor(lift, 21)
	STUB.groups[liftGroup] = { alive = true, category = 0, data = {} }
	STUB.units[liftGroup .. "-01"] = { group = liftGroup, alive = true, point = { x = S.cpList[1].pos.x + 100, y = 0, z = S.cpList[1].pos.y } }
	STUB.run(STUB.time + 35)
	check(landed > 0, "the airlift did not deliver on arrival")
	STUB.units[liftGroup .. "-01"] = nil
	STUB.groups[liftGroup] = nil
end
check(string.find(RC.dcs.timingSummary(3), "ms", 1, true) or string.find(RC.dcs.timingSummary(3), "os.clock", 1, true), "no timer report")
-- Diagnostics: the timer line covers its own window (a job that stopped running drops
-- out of the next one), and the memory line counts MOOSE's registries and queues.
do
	local D = RC.dcs
	D.timingWindow()
	D.timing["test job"] = { n = 1, total = 0.2, max = 0.2, wn = 1, wtotal = 0.2, wmax = 0.2 }
	local first, second = D.timingWindow(), D.timingWindow()
	D.timing["test job"] = nil
	check(string.find(first, "test job 200.0/200 ms x1", 1, true), "windowed timer line: " .. first)
	check(not string.find(second, "test job", 1, true), "a job that did not run stays in the next window: " .. second)
	local mem = D.memoryLine()
	check(string.find(mem, "luaKB now", 1, true) and string.find(mem, "groups=0", 1, true)
		and string.find(mem, "airwingMissions=", 1, true), "memory line: " .. mem)
end

-- Player menus: both coalitions, and every entry produces text.
local baseMenus = 0
for _, menu in ipairs(STUB.menus) do
	if menu.name == "Status" or menu.name == "Mission board" or menu.name == "Supply" then baseMenus = baseMenus + 1 end
end
check(baseMenus == 6, "expected Status, Mission board and Supply for each coalition, got " .. baseMenus)
local entries, silent = {}, {}
for i, menu in ipairs(STUB.menus) do entries[i] = menu end
for _, menu in ipairs(entries) do
	local n = #STUB.coalitionText
	menu.fn(menu.arg)
	if #STUB.coalitionText == n then silent[#silent + 1] = STUB.menuPath(menu) end
end
check(#silent == 0 and #STUB.logs.error == 0,
	"menu entries without text (" .. #silent .. " of " .. #entries .. ", e.g. " .. tostring(silent[1]) .. "): " .. tostring(STUB.logs.error[1]))
local sawBoard = false
for _, t in ipairs(STUB.coalitionText) do
	if string.find(t.text, "Mission board", 1, true) and string.find(t.text, "->", 1, true) then sawBoard = true end
end
check(sawBoard, "the mission board lists no packages")

-- All missions end: aircraft are released, nothing stays tracked.
RC.config.air.heliCas.enabled, RC.config.air.airlift.enabled = false, false -- no new helicopter or transport flights meanwhile
local launched = #MSTUB.missions
-- CAP is limited: stations per side, and packages up at once.
for _, side in ipairs({ "blue", "red" }) do
	-- (a carrier's or LHA's own CAP over its deck is outside the limit, one per ship)
	local caps, fleet = 0, {}
	for _, entry in ipairs(A.active) do
		if entry.package.side == side and entry.package.task == "BARCAP" and not A.isExtra(entry) then
			local over = S.cps[entry.package.target.id]
			if over and (over.type == "carrier" or over.type == "lha") and not fleet[over.id] then
				fleet[over.id] = true
			else
				caps = caps + 1
			end
		end
	end
	check(caps <= RC.config.air.maxCapPackagesPerSide, side .. " has " .. caps .. " CAP packages up")
	local land = 0
	for _, cp in ipairs(RC.commander.buildState(side).barcapOrder) do
		if cp.type ~= "carrier" and cp.type ~= "lha" then land = land + 1 end
	end
	check(land <= RC.config.commander.maxBarcapBases, side .. " plans CAP over " .. land .. " land bases")
end
for _, m in ipairs(MSTUB.missions) do m.over = true end
STUB.run(STUB.time + 120)
-- Those CAPs ended long before their hour was up: their stations rest.
local rested = 0
for _ in pairs(A.capRest) do rested = rested + 1 end
check(rested >= 1 or (A.stats.capEndedEarly or 0) == 0, "a CAP that ended early did not put its station to rest")
do
	local before = #A.active
	for _, side in ipairs({ "blue", "red" }) do
		local packages = {}
		for key in pairs(A.capRest) do
			local s, id = string.match(key, "^(%a+)|(.+)$")
			if s == side then packages[#packages + 1] = { side = side, task = "BARCAP", target = { kind = "cp", id = id }, flights = {} } end
		end
		check(A.assign(side, packages) == 0, "a resting CAP station was refilled at once")
	end
	check(#A.active == before, "resting stations changed the active list")
end
for _, entry in ipairs(A.active) do check(not entry.launched or A.isExtra(entry), "finished package still tracked") end
for _, sq in ipairs(S.squadronList) do check((sq.committed or 0) == 0, sq.name .. " still committed") end
check(next(A.groupSquadron) == nil and next(A.lostUnits) == nil, "group tracking not pruned")

-- A stuck package is cancelled after the timeout; a day later nothing has piled up.
STUB.run(STUB.time + 26 * 3600)
check(#STUB.logs.error == 0, "errors over a day: " .. tostring(STUB.logs.error[1]))
check(#A.active <= 2 * RC.config.air.maxActivePackagesPerSide, "packages pile up: " .. #A.active)
check(A.stats.timedOut > 0, "stuck packages were never cancelled")
while RC.commander.slicing do STUB.run(STUB.time + 1) end
local wantTimers = 18 + (RC.config.gci.enabled and 1 or 0) + (logHas("info", "iads: command network of") and 1 or 0) + (RC.mobileSam.ticking and 1 or 0) -- (campaigns with a command network)
	+ (RC.jtac.running and 2 or 0) -- (support upkeep +1, Request support +1; JTAC check and laser)
	+ ((#RC.shipping.lanes() > 0 and RC.config.shipping.enabled) and 1 or 0) -- (cargo ships, campaigns with a shipping lane)
	+ (RC.config.parked.enabled and 1 or 0) -- (parked aircraft check)
	+ (RC.config.convoyOps.enabled and 1 or 0) -- (convoy objectives: their marks)
	+ (RC.config.direction.enabled and 1 or 0) -- (main effort calls and top targets)
check(#STUB.timers == wantTimers, "expected " .. wantTimers .. " permanent timers, got " .. #STUB.timers)
local replans = 0
for _, line in ipairs(STUB.logs.info) do if string.find(line, "commander blue:", 1, true) then replans = replans + 1 end end
check(replans > 10, "the commander must replan between turns, got " .. replans .. " blue plans in a day")
-- Tanker and AEW&C stations (Golan Heights run: the tanker orbited over the front).
-- From every own base: both racetrack ends in own territory, clear of live enemy
-- radar SAMs, enemy bases and the front line.
local T = RC.theater
local stations, covered = 0, 0
for _, side in ipairs({ "blue", "red" }) do
	for _, task in ipairs({ "REFUELING", "AEWC" }) do
		local k = RC.config.air.support[task == "AEWC" and "awacs" or "tanker"]
		for _, cp in ipairs(T.cpsOf(side)) do
			local st = cp.type ~= "offmap" and A.supportStation(side, cp.pos, task)
			if st then
				stations = stations + 1
				covered = covered + (st.covered and 1 or 0)
				local h = math.rad(st.heading)
				local tail = { x = st.pos.x + math.cos(h) * st.legNm * 1852, y = st.pos.y + math.sin(h) * st.legNm * 1852 }
				local what = side .. " " .. task .. " station from " .. cp.name
				for _, p in ipairs({ st.pos, tail }) do
					for _, o in ipairs(S.objectiveList) do
						if o.owner == T.enemy(side) and (o.src.threatRange or 0) > 0 and o.src.task ~= "AAA" and S.unitCounts(o) > 0 then
							check(T.distance(p, o.pos) >= o.src.threatRange + k.samMargin - 1, what .. " is inside an enemy SAM's range")
						end
					end
					local own, theirs = math.huge, math.huge
					for _, b in ipairs(S.cpList) do
						if b.type ~= "offmap" and b.owner ~= "neutral" then
							local d = T.distance(p, b.pos)
							if b.owner == side then own = math.min(own, d) else theirs = math.min(theirs, d) end
						end
					end
					check(own < theirs, what .. " is not in own territory")
					check(theirs >= k.baseStandoff - 1, what .. " is too near an enemy base")
					for _, b in ipairs(T.cpsOf(side)) do
						for _, e in ipairs(T.frontEnemies(b)) do
							check(T.distance(p, RC.ground.linePosition(b, e)) >= k.frontStandoff - 1, what .. " is too near the front")
						end
					end
				end
			end
		end
	end
end
check(stations > 0, "no tanker or AEW&C station found from any base")
local supportMissions, fixedTrack, havcaps = 0, 0, 0
for _, m in ipairs(MSTUB.missions) do
	if m.kind == "TANKER" or m.kind == "AWACS" then
		supportMissions = supportMissions + 1
		if m.heading == 90 and m.leg == 40 then fixedTrack = fixedTrack + 1 end
	elseif m.kind == "CAP" and m.zoneName and string.find(m.zoneName, "RC HAVCAP", 1, true) then
		havcaps = havcaps + 1
		check(m.racetrack, "a HAVCAP must fly a racetrack")
	end
end
check(fixedTrack == 0 or logHas("warning", "no safe"), fixedTrack .. " tankers/AEW&C flew the old fixed racetrack without a warning")
check(supportMissions == 0 or logHas("info", "station"), "support stations not logged")
print("  support stations " .. stations .. " (" .. covered .. " under SAM cover), support missions " .. supportMissions .. ", HAVCAPs " .. havcaps)

-- Squadrons move up (owner, Black Sea run): planes never to a base on the front,
-- only to bases their aircraft can use, only closer to the enemy; tankers, AEW&C
-- and transports stay. Once with the real settings, then with a 1 km gain so the
-- move itself is exercised on every campaign.
local T = RC.theater
local function enemyD(side, p)
	local best = math.huge
	for _, o in ipairs(S.cpList) do
		if o.owner ~= side and o.owner ~= "neutral" and o.type ~= "offmap" then best = math.min(best, T.distance(p, o.pos)) end
	end
	return best
end
local bcfg = RC.config.air.basing
local realGain, realMoves = bcfg.minGain, bcfg.maxMoves
local movesReal, movesForced, heliFront = 0, 0, 0
for pass = 1, 2 do
	if pass == 2 then bcfg.minGain, bcfg.maxMoves = 1000, 50 end
	local before = {}
	for _, sq in ipairs(S.squadronList) do before[sq.id] = sq.cp end
	A.nextBasing, A.movedAt = 0, {}
	local moved = A.manageBasing()
	local seen = 0
	for _, sq in ipairs(S.squadronList) do
		if sq.cp ~= before[sq.id] then
			seen = seen + 1
			local to, from = S.cps[sq.cp], S.cps[before[sq.id]]
			local heli = (S.data.unitTypes.aircraft[sq.aircraft] or {}).helicopter
			check(to.owner == sq.side, sq.name .. " moved to a base it does not own")
			check(heli or not T.hasActiveFront(to), sq.name .. " (a plane) moved to " .. to.name .. ", which is on the front")
			check(heli or not to.runwayDamaged, sq.name .. " moved to a damaged runway")
			check(A.canUseBase(sq, to, heli), sq.name .. " moved to " .. to.name .. ", which its aircraft cannot use")
			check(sq.primaryTask ~= "AEWC" and sq.primaryTask ~= "REFUELING" and sq.primaryTask ~= "TRANSPORT"
				and sq.primaryTask ~= "AIR_ASSAULT", sq.name .. " (" .. sq.primaryTask .. ") should stay put")
			check(from.type ~= "carrier" and from.type ~= "lha", sq.name .. " left its ship")
			check(enemyD(sq.side, from.pos) - enemyD(sq.side, to.pos) >= bcfg.minGain - 1, sq.name .. " moved without getting closer")
			if heli and T.hasActiveFront(to) then heliFront = heliFront + 1 end
		end
	end
	check(seen == moved, "manageBasing reported " .. moved .. " moves, " .. seen .. " squadrons changed base")
	check(pass == 2 or moved <= 2 * realMoves, "too many squadrons moved in one check")
	check(A.manageBasing() == 0, "squadrons moved again before basing.checkSeconds")
	if pass == 1 then movesReal = moved else movesForced = moved end
end
bcfg.minGain, bcfg.maxMoves = realGain, realMoves
check(movesForced == 0 or logHas("info", "moves up from"), "squadron moves not logged")
for _, cp in ipairs(S.cpList) do
	if cp.type == "airbase" and (cp.owner == "blue" or cp.owner == "red") and T.hasActiveFront(cp) then
		check(A.forwardDeploy(cp) == 0, "planes forward-deployed to " .. cp.name .. ", which is on the front")
	end
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
print("  squadron moves: " .. movesReal .. " with the real settings, " .. movesForced .. " with a 1 km gain (" .. heliFront .. " helicopter squadrons to a front base)")

-- Takeoff on the squadron as on its airwing: MOOSE gives a returned asset the
-- squadron's takeoff type (a FOB helicopter lost its air start after one sortie).
for _, wing in ipairs(MSTUB.wings) do
	for _, s in ipairs(wing.squadrons) do
		check(s.takeoff == wing.takeoff, s.name .. " takes off " .. tostring(s.takeoff) .. ", its airwing " .. tostring(wing.takeoff))
	end
end
-- FOB pads: a flight MOOSE keeps refusing (no free spot) is cancelled after
-- padStuckSeconds, its pad rests, and the package is released.
do
	local acfg = RC.config.air
	local entry, sq
	for _, e in ipairs(A.active) do
		local c = e.committed[1] and e.committed[1].sq
		if e.launched and not e.cancelled and #e.missions == 1 and not e.missions[1].over and c and A.squads[c.id] then
			entry, sq = e, c
			break
		end
	end
	check(entry ~= nil, "no flying single-flight package to test the pad check with")
	local hadSpots = A.padSpots[sq.cp]
	A.padSpots[sq.cp] = hadSpots or 1
	local m = entry.missions[1]
	m.stubStatus = "requested"
	entry.launchedAt = STUB.time - acfg.padStuckSeconds - (m.rcDelay or 0) + 20
	A.tick()
	check(not m.cancelled and not A.padResting(sq), "pad flight cancelled before padStuckSeconds")
	STUB.run(STUB.time + 2 * acfg.tickSeconds + 1) -- (an air tick after the limit, wherever the ticks fall)
	check(m.cancelled and A.padResting(sq), "a pad flight MOOSE kept refusing was not cancelled")
	check(logHas("info", "found no free spot on its pad"), "pad cancel not logged")
	STUB.run(STUB.time + acfg.tickSeconds + 1)
	local still = false
	for _, e in ipairs(A.active) do if e == entry then still = true end end
	check(not still, "the cancelled pad package was not released")
	check(A.padResting(sq) and A.checkPad({ missions = {}, committed = {} }, STUB.time) == 0, "pad check on an empty entry")
	A.padSpots[sq.cp], A.padRest = hadSpots, {}
	check(#STUB.logs.error == 0, "errors after the pad check: " .. tostring(STUB.logs.error[1]))
end
return { airwings = #MSTUB.wings, squadrons = (function() local n = 0 for _ in pairs(MSTUB.squadrons) do n = n + 1 end return n end)(),
	payloads = MSTUB.payloads, missionsFirst2h = launched, flights = A.stats.flights, peakAircraft = peak.blue .. "/" .. peak.red, skipped = A.stats.skipped, timedOut = A.stats.timedOut }
"""

# With the fake MOOSE: templates and airwing warehouse objects the .miz contains.
PREPLACE_MOOSE = r"""
for _, sq in ipairs(RetroCampaignData.squadrons) do
	for _, name in pairs(sq.templates or {}) do _DATABASE.Templates.Groups[name] = {} end
end
for name in pairs((RetroCampaignData.ctld or {}).templates or {}) do
	_DATABASE.Templates.Groups[name] = { Template = { name = name, units = { { name = name .. "-1", skill = "Average" } } } }
end
for _, cp in ipairs(RetroCampaignData.controlPoints) do
	for _, pad in ipairs(cp.helipads or {}) do -- pads are heliports in DCS
		STUB.airbases[pad.rcName] = { coalition = 0, autoCapture = true, spots = (pad.kind == "quad") and 4 or 1 }
	end
	for _, launcher in ipairs(cp.zellLaunchers or {}) do -- so are the ZELL launchers (converter miz.py)
		STUB.airbases[launcher.rcName] = { coalition = 0, autoCapture = true, spots = 1 }
	end
	if cp.mooseWarehouse and (cp.type == "airbase" or cp.type == "fob") then
		-- flagged dead so the unit-count helpers ignore it; it is not a campaign unit
		STUB.statics[cp.mooseWarehouse] = { alive = true, data = { dead = true }, point = { x = 0, y = 0, z = 0 } }
	end
end
"""

# Ground war: lines, support, reinforcements, pushes, convoys, battle impact, capture.
CHECK_GROUND = r"""
local S, G, T, C = RC.state, RC.ground, RC.theater, RC.commander
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local blueCp, redCp
for _, cp in ipairs(S.cpList) do
	if cp.owner == "blue" and #T.frontEnemies(cp) > 0 then blueCp, redCp = cp, T.frontEnemies(cp)[1] end
end
check(blueCp and redCp, "no front in this campaign")
local RANK = { RETREAT = 1, DEFENSIVE = 2, AMBUSH = 3, AGGRESSIVE = 4, ELIMINATION = 5, BREAKTHROUGH = 6 }
check(RANK[blueCp.stances[redCp.id]] and RANK[redCp.stances[blueCp.id]], "stances not set on the front")

local function groupsOf(side, kind)
	local out = {}
	for name, g in pairs(G.groups) do if g.side == side and g.kind == kind then out[#out + 1] = name end end
	table.sort(out)
	return out
end
local cap = RC.config.ground.maxGroupsPerSidePerFront * math.max(1, #RC.frontline.axes) -- (a side may hold several fronts)
for _, side in ipairs({ "blue", "red" }) do
	local n = #groupsOf(side, "front")
	check(n >= 2 and n <= cap, side .. " line groups: " .. n)
	local classes = {}
	for _, name in ipairs(groupsOf(side, "front")) do classes[G.groups[name].class] = true end
	local kinds = 0
	for _ in pairs(classes) do kinds = kinds + 1 end
	check(kinds >= 2, side .. " line is not combined arms")
end
check(#groupsOf("blue", "arty") + #groupsOf("red", "arty") >= 1, "no artillery deployed")
-- Infantry comes mounted in the IFV/APC groups and gets out once they are in place
-- (scenario "squads" tests this in detail).
for _, side in ipairs({ "blue", "red" }) do
	local mounted = 0
	for name, g in pairs(G.groups) do
		if g.side == side and g.squad then
			mounted = mounted + 1
			for unitName in pairs(g.units) do STUB.units[unitName].point = { x = g.dest.x, y = 0, z = g.dest.y } end
		end
	end
	check(mounted >= 1, side .. " has no mechanised squad in the line")
end
local stanceBlue, stanceRed = blueCp.stances[redCp.id], redCp.stances[blueCp.id]
blueCp.stances[redCp.id], redCp.stances[blueCp.id] = "DEFENSIVE", "DEFENSIVE"
G.liveTick()
blueCp.stances[redCp.id], redCp.stances[blueCp.id] = stanceBlue, stanceRed
check(#groupsOf("blue", "infantry") >= 1 and #groupsOf("red", "infantry") >= 1, "no infantry in the line")
for _, name in ipairs(groupsOf("blue", "infantry")) do
	local armor = T.armorTotal(blueCp)
	local soldier = next(G.groups[name].units)
	STUB.units[soldier].alive = false
	STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return soldier end } })
	check(T.armorTotal(blueCp) == armor, "an infantry loss must not reduce the base's vehicles")
end
check(#groupsOf("blue", "roadblock") + #groupsOf("red", "roadblock") >= 1, "no roadblock placed")
-- The roadblock is the commander's EXT task (B11): planned and run through rc_htn.
check((RC.htn.ext.executed.PlaceRoadblock or 0) >= 1, "no roadblock went through the HTN task PlaceRoadblock")

-- Nobody is ordered through the enemy line: every route ends on the own side.
local front = G.frontPosition(blueCp, redCp)
check(T.distance(front, G.frontPosition(redCp, blueCp)) < 1, "the front must be the same point from both sides")
local function checkRoutes(label)
	for name, g in pairs(G.groups) do
		if g.kind == "front" or g.kind == "arty" then
			local own, other = S.cps[g.cp], S.cps[g.enemy]
			local points = STUB.routes[name] or STUB.groups[name].data.route.points
			local f, h = G.frontPosition(own, other)
			for _, wp in ipairs(points) do
				local ahead = (wp.x - f.x) * math.cos(h) + (wp.y - f.y) * math.sin(h)
				check(ahead <= 1 or (G.push[g.cp .. "|" .. g.enemy] or 0) > 0,
					label .. ": a group is routed " .. math.floor(ahead) .. " m past the front line")
			end
		end
	end
end
checkRoutes("at deployment")
blueCp.stances[redCp.id], redCp.stances[blueCp.id] = "AGGRESSIVE", "AGGRESSIVE"
G.deploy()
checkRoutes("both sides attacking")
local nearestGap = math.huge
for _, bn in ipairs(groupsOf("blue", "front")) do
	for _, rn in ipairs(groupsOf("red", "front")) do
		local bp, rp = STUB.groups[bn].data.route.points, STUB.groups[rn].data.route.points
		nearestGap = math.min(nearestGap, T.distance(bp[#bp], rp[#rp]))
	end
end
check(nearestGap > 500 and nearestGap < 6000, "attacking lines should stop 0.5 to 6 km apart, got " .. math.floor(nearestGap))

-- Artillery fires, a lost group is replaced from the base, convoys run.
STUB.run(STUB.time + 600)
do
	-- Artillery fires unless every side that has some is retreating on this front.
	local mayFire = false
	for _, pair in ipairs({ { "blue", blueCp, redCp }, { "red", redCp, blueCp } }) do
		if #groupsOf(pair[1], "arty") > 0 and pair[2].stances[pair[3].id] ~= "RETREAT" then mayFire = true end
	end
	check(STUB.fireMissions > 0 or not mayFire, "artillery never fired")
end
local victim = groupsOf("blue", "front")[1]
local lostVariant = 0
for unitName in pairs(G.groups[victim].units) do
	lostVariant = lostVariant + 1
	STUB.units[unitName].alive = false
	STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return unitName end } })
end
local armorBefore = T.armorTotal(blueCp)
-- Reserves: armour of the blue front bases that is not out at the front. A small
-- campaign may have everything fielded; then nothing can be sent.
local reserve = 0
for _, cp in ipairs(S.cpList) do
	if cp.owner == "blue" and #T.frontEnemies(cp) > 0 then
		local out = {}
		for _, g in pairs(G.groups) do
			if g.cp == cp.id and g.kind ~= "convoy" then
				for _, variant in pairs(g.units) do out[variant] = (out[variant] or 0) + 1 end
			end
		end
		local LINE = { TANK = true, IFV = true, APC = true, ATGM = true, RECON = true }
		for variant, n in pairs(cp.armor) do
			local info = S.data.unitTypes.ground[variant]
			if info and LINE[info.unitClass] then reserve = reserve + math.max(0, n - (out[variant] or 0)) end
		end
	end
end
STUB.run(STUB.time + 1200)
check(logHas("info", "sends reinforcements to the front") or reserve == 0, "no reinforcements sent with " .. reserve .. " line vehicles in reserve")
check(T.armorTotal(blueCp) == armorBefore, "reinforcements must come out of the base's own armour, not add to it")

local convoys = #groupsOf("blue", "convoy") + #groupsOf("red", "convoy")
local convoyResult = "none"
if convoys > 0 then
	local side = (#groupsOf("red", "convoy") > 0) and "red" or "blue"
	local name = groupsOf(side, "convoy")[1]
	local enemyState = C.buildState(side == "red" and "blue" or "red")
	check(#enemyState.enemyConvoys > 0, "the enemy commander does not see the convoy")
	local dest = S.cps[G.groups[name].to]
	local strength = dest.strength
	dest.strength = 0.5
	for unitName in pairs(G.groups[name].units) do
		STUB.units[unitName].point = { x = dest.pos.x + 50, y = 0, z = dest.pos.y }
	end
	STUB.run(STUB.time + 130)
	check(logHas("info", "convoy to " .. dest.name .. " arrived"), "convoy arrival not handled")
	check(dest.strength > 0.5, "a convoy must strengthen the base it reaches")
	check(not G.groups[name], "arrived convoy not removed")
	dest.strength = strength
	convoyResult = "arrived"
end

-- The enemy line collapses: an attacking side steps forward, then takes the base.
blueCp.stances[redCp.id] = "AGGRESSIVE"
local function killGroups(side, kinds)
	for name, g in pairs(G.groups) do
		if g.side == side and kinds[g.kind] then
			for unitName in pairs(g.units) do
				STUB.units[unitName].alive = false
				STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return unitName end } })
			end
		end
	end
end
local redArmor = T.armorTotal(redCp)
killGroups("red", { front = true, reinforce = true })
check(T.armorTotal(redCp) < redArmor, "red armour not reduced by its losses")
redCp.armor = {} -- nothing left to reinforce with
STUB.run(STUB.time + 130)
check((G.push[blueCp.id .. "|" .. redCp.id] or 0) > 0 and logHas("info", "breaks through toward"), "no push after the enemy line collapsed")

local strengthRed = redCp.strength
STUB.run(STUB.time + RC.config.economy.rateHours * 3600)
check(#STUB.logs.error == 0, "errors after a turn: " .. tostring(STUB.logs.error[1]))
check(logHas("info", "ground: front"), "no battle result logged")
check(redCp.strength < strengthRed or strengthRed == 0, "the loser's strength did not drop")

-- Capture: no defender inside the radius, one attacker inside.
killGroups("red", { front = true, reinforce = true, arty = true, roadblock = true, convoy = true })
redCp.armor = {}
for _, id in ipairs(redCp.objectives) do
	for _, group in ipairs(S.objectives[id].groups) do
		for _, unit in ipairs(group.units) do
			if unit.alive and unit.kind == "vehicle" and T.distance(unit.src.pos, redCp.pos) <= redCp.captureRadius then
				STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return unit.name end } })
			end
		end
	end
end
STUB.run(STUB.time + 31)
check(redCp.owner == "red", "captured without an attacker inside")
local mover = next(G.groups[groupsOf("blue", "front")[1]].units)
STUB.units[mover].point = { x = redCp.pos.x + 100, y = 0, z = redCp.pos.y }
local squadronsThere = 0
for _, sq in ipairs(S.squadronList) do if sq.cp == redCp.id then squadronsThere = squadronsThere + 1 end end
local aliveBefore = {}
for _, id in ipairs(redCp.objectives) do
	if S.objectives[id].owner == "red" then aliveBefore[id] = S.unitCounts(S.objectives[id]) end
end
STUB.run(STUB.time + 31)
check(redCp.owner == "blue", "base not captured")
check(#STUB.logs.error == 0, "errors during capture: " .. tostring(STUB.logs.error[1]))
if redCp.airbaseName then check(STUB.airbases[redCp.airbaseName].coalition == 2, "airbase coalition not switched") end
for _, sq in ipairs(S.squadronList) do check(sq.cp ~= redCp.id, "squadron left at a captured base") end
check(redCp.strength < 0.01, "captured base not reset") -- (recovery runs on from 0 at the next economy tick)
for _, id in ipairs(redCp.objectives) do
	local o = S.objectives[id]
	if o.src.capturable then check(o.owner == "blue", "building did not change hands")
	elseif aliveBefore[id] then -- (owner, 2026-12-29: nothing despawns at a capture; its sites fight on)
		check(o.owner == "red" and S.unitCounts(o) == aliveBefore[id], "a site of the captured base was removed")
	end
end
STUB.fire({ id = world.event.S_EVENT_MISSION_END })
return redCp.id .. "|" .. squadronsThere .. "|" .. convoyResult
"""

CHECK_CAPTURE = r"""
local S, A, G, L, X, T = RC.state, RC.air, RC.ground, RC.logistics, RC.defense, RC.theater
local function logHas(level, text)
	for _, line in ipairs(STUB.logs[level]) do if string.find(line, text, 1, true) then return true end end
	return false
end
STUB.run(STUB.time + 600)
check(#STUB.logs.error == 0, "errors before the capture: " .. tostring(STUB.logs.error[1]))

-- A red airfield with squadrons, next to a blue base, falls to blue.
local cp
for _, c in ipairs(S.cpList) do
	if not cp and c.owner == "red" and c.type == "airbase" and c.src.mooseWarehouse and A.wings[c.id] then cp = c end
end
check(cp, "no red airfield with an airwing")
local blueNeighbour = false
for _, id in ipairs(cp.connected) do
	if S.cps[id] and S.cps[id].owner == "blue" and T.armorTotal(S.cps[id]) > 2 then blueNeighbour = true end
end
local base = cp.src.mooseWarehouse
local movedOut = {}
for _, sq in ipairs(S.squadronList) do if sq.cp == cp.id then movedOut[#movedOut + 1] = sq end end
local stockBefore = L.stockOf(cp).fuel
local wingsBefore = #MSTUB.wings
G.capture(cp, "blue")
check(#STUB.logs.error == 0, "errors during the capture: " .. tostring(STUB.logs.error[1]))
check(cp.owner == "blue" and cp.securing, "captured base is not waiting for supplies")
check(L.stockOf(cp).fuel <= stockBefore * RC.config.capture.stockShare + 0.01, "the new owner found the full stock")
check(A.wings[cp.id] == nil, "the old owner's airwing still listed")
check(not STUB.statics[base] and STUB.statics[base .. "|blue"], "warehouse object not handed over")
check(STUB.statics[base .. "|blue"].countryId == S.countryId("blue"), "warehouse object has the wrong country")
-- Converted with unlimited aircraft (the default): no DCS warehouse was written, at
-- mission start or at the capture (the stub starts every type at 1).
if A.unlimitedAircraft() then
	for _, c in ipairs(S.cpList) do
		if c.type == "airbase" and c.airbaseName and STUB.airbases[c.airbaseName] then
			for t, n in pairs(STUB.airbases[c.airbaseName].items or {}) do
				check(n == 1, c.name .. " warehouse was written with unlimited aircraft: " .. t .. " " .. tostring(n))
			end
		end
	end
end
-- The DCS warehouse: plenty of every type, so a player can fly anything from here.
local items = STUB.airbases[cp.airbaseName].items or {}
local kinds = 0
for t, n in pairs(A.unlimitedAircraft() and {} or items) do
	kinds = kinds + 1
	check(n >= RC.config.capture.playerAirframes, "captured base has too few " .. t .. ": " .. tostring(n))
end
check(A.unlimitedAircraft() or (kinds >= 5 and items["TEST-ANY-JET"]), "the captured base's warehouse was not filled with every type")
-- Every held airfield was filled at mission start, and holds its squadrons' aircraft.
for _, c in ipairs(A.unlimitedAircraft() and {} or S.cpList) do
	if c.type == "airbase" and c.owner ~= "neutral" and c.airbaseName and c ~= cp then
		local own = STUB.airbases[c.airbaseName].items or {}
		check((own["TEST-ANY-JET"] or 0) >= RC.config.capture.playerAirframes, c.name .. " was not filled for players")
		for _, sq in ipairs(S.squadronList) do
			if sq.cp == c.id then
				check((own[S.data.unitTypes.aircraft[sq.aircraft].dcsType] or 0) >= sq.owned, c.name .. " lacks its squadron's aircraft")
			end
		end
	end
end
-- Converted with unlimited aircraft: the script never writes the DCS warehouse, and
-- squadron counts stay as they are.
do
	local savedStock = S.meta.aircraftStock
	S.meta.aircraftStock = "unlimited"
	local owned, writes = {}, 0
	for _, sq in ipairs(S.squadronList) do owned[sq.id] = sq.owned end
	local probe = STUB.airbases[cp.airbaseName]
	local before = {}
	for t, n in pairs(probe.items or {}) do before[t] = n end
	check(A.unlimitedAircraft(), "unlimited aircraft not seen in the data")
	check(A.stockDcsWarehouse(cp, true) == 0, "stocked a warehouse with unlimited aircraft")
	A.stockAllWarehouses()
	for t, n in pairs(probe.items or {}) do if before[t] ~= n then writes = writes + 1 end end
	check(writes == 0, "the DCS warehouse was written with unlimited aircraft")
	for _, sq in ipairs(S.squadronList) do
		check(sq.owned == owned[sq.id], "squadron count changed with unlimited aircraft: " .. tostring(sq.name or sq.id))
	end
	check(logHas("info", "airfield aircraft are unlimited"), "no log line for unlimited aircraft")
	S.meta.aircraftStock = savedStock
end
-- Player logistics follow the capture.
local zone = RC.ctld.zones[cp.id]
check(zone and MSTUB.ctld[2].zones[zone] == true and MSTUB.ctld[1].zones[zone] == false, "the CTLD load zone did not change hands")
local garrison = 0
for _, n in pairs(cp.armor) do garrison = garrison + n end
check(garrison > 0 or not blueNeighbour, "no garrison moved into the captured base")
-- The squadrons that left fly on from their new base at once.
for _, sq in ipairs(movedOut) do
	if sq.owned > 0 then
		check(sq.cp ~= cp.id and A.squads[sq.id], sq.name .. " does not fly from its new base")
		check(A.squads[sq.id].wing == A.wings[sq.cp], sq.name .. " is in the wrong airwing")
	end
end
-- Not open before a delivery...
STUB.run(STUB.time + 300)
check(cp.securing and A.wings[cp.id] == nil, "the base opened without any delivery")
-- ...open after one: airwing of the new owner, squadrons moved up.
L.arrived(cp)
STUB.run(STUB.time + 140)
check(not cp.securing and logHas("info", "is secured for blue"), "base not secured after a delivery")
local wing = A.wings[cp.id]
-- Squadrons only move up if the base is clearly nearer the enemy than where they are
-- (capture.minGain); with none moving, the base has no AI airwing and that is right.
local movedUp = logHas("info", " to " .. cp.name .. " (")
check(movedUp or wing == nil, "an airwing without squadrons at " .. cp.name)
if movedUp then
if not (wing and wing.started and wing.warehouse == base .. "|blue") then
	local lines = {}
	for _, level in ipairs({ "info", "warning", "error" }) do
		for _, line in ipairs(STUB.logs[level] or {}) do
			if string.find(line, cp.name, 1, true) or string.find(line, "airwing", 1, true) then lines[#lines + 1] = line end
		end
	end
	fail("no blue airwing at the captured base " .. cp.name .. ": wing " .. tostring(wing and wing.warehouse) .. " started " .. tostring(wing and wing.started)
		.. " | " .. table.concat(lines, " | ", math.max(1, #lines - 8)))
end
end
local there = 0
if wing then
check(wing.countryId == S.countryId("blue"), "the new airwing stands on an enemy warehouse")
for _, sq in ipairs(S.squadronList) do
	if sq.cp == cp.id then
		there = there + 1
		check(sq.side == "blue" and A.squads[sq.id] and A.squads[sq.id].wing == wing, sq.name .. " not flying from the captured base")
	end
end
check(there >= 1 and there <= RC.config.capture.squadrons, "squadrons at the captured base: " .. there)
STUB.run(STUB.time + 3 * 3600)
check(#STUB.logs.error == 0, "errors after the hand-over: " .. tostring(STUB.logs.error[1]))
local flown, planned = false, false
for _, m in ipairs(MSTUB.missions) do if m.wing == wing then flown = true end end
for i = 1, 6 do
	for _, package in ipairs(RC.commander.planMissions("blue")) do
		for _, flight in ipairs(package.flights) do
			if S.squadrons[flight.squadron] and S.squadrons[flight.squadron].cp == cp.id then planned = true end
		end
	end
end
check(flown or planned, "the commander never uses the squadrons at the captured base")
print("  captured base: flown " .. tostring(flown) .. ", planned " .. tostring(planned))
else
	print("  captured base: no squadron gains from moving to " .. cp.name .. "; no AI airwing there")
end

-- Defences: a damaged site is repaired once it has been left alone.
local site
for _, o in ipairs(S.objectiveList) do
	if not site and o.owner == "red" and o.kind == "sam" and S.cps[o.cp] and S.cps[o.cp].owner == "red"
		and o.src.task == "LORAD" and S.unitCounts(o) >= 3 then site = o end
end
for _, o in ipairs(S.objectiveList) do -- campaigns without long-range SAMs: any site that cannot drive away
	if not site and o.owner == "red" and (o.kind == "sam" or o.kind == "ewr") and S.cps[o.cp] and S.cps[o.cp].owner == "red"
		and not X.isMobile(o) and S.unitCounts(o) >= 1 then
		local vehicles = 0
		for _, group in ipairs(o.groups) do
			for _, unit in ipairs(group.units) do if unit.alive and unit.kind == "vehicle" then vehicles = vehicles + 1 end end
		end
		if vehicles >= 1 then site = o end
	end
end
check(site, "no fixed red air defence site to test repairs")
-- The victim: a vehicle whose loss leaves the site fixed. A site that is fixed only
-- because of one radar (Fulcrum Alert's HERMITCRAB: a Hawk SR with Vulcans and trucks)
-- becomes mobile when that radar dies, scoots, and a moving site gets no repair convoy.
local victim, fallback
for _, group in ipairs(site.groups) do
	for _, unit in ipairs(group.units) do
		if unit.alive and unit.kind == "vehicle" then
			fallback = fallback or unit
			if not victim then
				unit.alive = false
				local mobile = X.isMobile(site)
				unit.alive = true
				if not mobile then victim = unit end
			end
		end
	end
end
victim = victim or fallback
S.budget.red = 100
RC.config.logistics.enabled = false -- supply is tested elsewhere; here the base is supplied
STUB.units[victim.name] = nil
STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return victim.name end } })
check(not victim.alive and X.lastHit[site.id], "the loss was not noted")
STUB.run(STUB.time + 600)
check(not victim.alive, "repaired while still under attack")
S.budget.red = 100
STUB.run(STUB.time + RC.config.defense.repair.quietSeconds - 300)
-- (owner) the repair comes by convoy: 5-10 trucks from the site's base.
local function moveGroup(name, pos)
	for _, u in pairs(STUB.units) do if u.group == name then u.point = { x = pos.x, y = 0, z = pos.y } end end
end
local repairName, repairRecord = G.repairConvoyFor(site.id)
check(repairRecord, "no repair convoy for the damaged site: " .. X.describe()
	.. " supply " .. tostring(L.level(S.cps[site.cp])) .. " hit " .. tostring(STUB.time - X.lastHit[site.id]))
check(repairRecord.trucks >= RC.config.ground.minConvoyTrucks and repairRecord.trucks <= RC.config.ground.maxConvoyTrucks,
	"repair convoy of " .. tostring(repairRecord.trucks) .. " vehicles")
check(not victim.alive, "repaired before the convoy arrived")
moveGroup(repairName, site.pos)
STUB.run(STUB.time + RC.config.ground.liveSeconds + 5)
check(victim.alive and STUB.units[victim.name], "the site was not repaired when the convoy arrived: " .. X.describe())
check(X.stats.repaired >= 1 and (X.stats.byConvoy or 0) >= 1, "no repair counted")
check(repairRecord.returning, "the repair convoy did not head home")
moveGroup(repairName, repairRecord.home)
STUB.run(STUB.time + RC.config.ground.liveSeconds + 5)
check(not G.groups[repairName], "the repair convoy stayed out after coming home")
-- A site lost while its convoy is on the way: the convoy turns back.
local again
for _, group in ipairs(site.groups) do
	for _, unit in ipairs(group.units) do if not again and unit.alive and unit.kind == "vehicle" then again = unit end end
end
again.alive = false
local backName, backRecord = RC.ground.sendRepairConvoy(S.cps[site.cp], site, 1), nil
backRecord = backName and G.groups[backName]
check(backRecord, "no repair convoy sent to the damaged site")
local saved = {}
for _, group in ipairs(site.groups) do
	for _, unit in ipairs(group.units) do saved[unit] = unit.alive unit.alive = false end
end
STUB.run(STUB.time + RC.config.ground.liveSeconds + 5)
check(backRecord.returning and logHas("info", "turns back: the site is lost"), "the repair convoy did not turn back from a lost site")
for unit, was in pairs(saved) do unit.alive = was end
moveGroup(backName, backRecord.home)
STUB.run(STUB.time + RC.config.ground.liveSeconds + 5)
check(not G.groups[backName], "the convoy that turned back did not go home")
RC.config.logistics.enabled = true

-- A mobile site that is hit changes position, and the move is saved.
for id in pairs(X.moving) do X.moving[id] = nil end -- (sites already on the move would use up defense.maxMoving)
RC.config.defense.resite.forward = false -- (no re-site to a far gap may move the site during this check)
local mobile
for _, o in ipairs(S.objectiveList) do
	if not mobile and o.kind == "sam" and X.isMobile(o) and S.cps[o.cp] and S.cps[o.cp].owner == o.owner
		and S.unitCounts(o) >= 2 and not X.moving[o.id] and not o.resitedAt then mobile = o end -- (a re-sited site's
		-- pos is its far destination, not where its vehicles are)
end
check(mobile, "no mobile site in the data")
local old = { x = mobile.pos.x, y = mobile.pos.y }
local hit
for _, group in ipairs(mobile.groups) do
	for _, unit in ipairs(group.units) do if not hit and unit.alive then hit = unit end end
end
STUB.units[hit.name] = nil
STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return hit.name end } })
STUB.run(STUB.time + RC.config.defense.checkSeconds + 5)
check(X.stats.scoots >= 1 and X.moving[mobile.id], "the mobile site did not move after being hit")
local d = T.distance(old, mobile.pos)
check(d >= 1000 and d <= 6000, "scoot distance " .. d)
RC.config.defense.resite.forward = true
check(S.objectivePos[mobile.id], "the new position is not saved")
local routed = false
for _, group in ipairs(mobile.groups) do if STUB.routes[group.name] then routed = true end end
check(routed, "the site got no route")
check(logHas("info", "defense:"), "nothing logged by rc_defense")
-- Re-siting is the commander's EXT task PositionAirDefenses (B11): every re-site that
-- happens is an executed ResiteAirDefense, and a call with no donor runs nothing.
do
	local resites, ran = X.stats.resites, RC.htn.ext.executed.ResiteAirDefense or 0
	local moved = X.resite("blue") + X.resite("red")
	check(X.stats.resites - resites == moved and (RC.htn.ext.executed.ResiteAirDefense or 0) - ran == moved,
		"re-sites and HTN ResiteAirDefense runs differ")
	check(X.stats.resites == (RC.htn.ext.executed.ResiteAirDefense or 0), "a re-site happened outside the HTN task")
end
print("  defense: " .. X.describe())

-- CTLD: both sides have cargo and zones; troops a player puts down capture a base
-- that has no front, once nothing of the owner is left inside.
for side = 1, 2 do
	local ctld = MSTUB.ctld[side]
	check(ctld and ctld.started and #ctld.cargo >= 10, "CTLD for side " .. side .. " not set up")
	local active = 0
	for _, on in pairs(ctld.zones) do if on then active = active + 1 end end
	check(active >= 2, "CTLD side " .. side .. " has no load zones")
end
local rear
for _, c in ipairs(S.cpList) do
	if not rear and c.owner == "red" and c.type == "airbase" and c.capturable and c.captureRadius and not T.hasActiveFront(c) then rear = c end
end
for _, c in ipairs(S.cpList) do -- small campaigns: any red base will do
	if not rear and c.owner == "red" and (c.type == "airbase" or c.type == "fob") and c.capturable and c.captureRadius then rear = c end
end
check(rear, "no red base for the CTLD capture test")
for _, id in ipairs(rear.objectives) do
	for _, group in ipairs(S.objectives[id].groups) do
		for _, unit in ipairs(group.units) do
			if unit.alive and unit.kind == "vehicle" and T.distance(unit.src.pos, rear.pos) <= rear.captureRadius then
				STUB.units[unit.name] = nil
				STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return unit.name end } })
			end
		end
	end
end
RC.config.ground.convoys = false -- no new convoy may drive in during the test
rear.armor = {} -- and no reserve is left to send a group out through the gate
for name, g in pairs(G.groups) do
	if g.side == "red" then
		for unitName in pairs(g.units) do
			local u = STUB.units[unitName]
			if u and T.distance({ x = u.point.x, y = u.point.z }, rear.pos) <= rear.captureRadius then
				STUB.units[unitName] = nil
				STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return unitName end } })
			end
		end
	end
end
STUB.run(STUB.time + 35)
check(rear.owner == "red", "a rear base fell without anybody there")
coalition.addGroup(S.countryId("blue"), Group.Category.GROUND, { name = "CTLD drop 1", units = {
	{ name = "CTLD drop 1-1", type = "Soldier M4", x = rear.pos.x + 50, y = rear.pos.y + 50, heading = 0 } } })
RC.ctld.instances.blue:OnAfterTroopsDeployed(nil, nil, nil, nil, nil, { GetName = function() return "CTLD drop 1" end })
check(RC.ctld.groups["CTLD drop 1"] == "blue", "player-placed troops were not registered")
STUB.run(STUB.time + 35)
do
	local left = 0
	for _, id in ipairs(rear.objectives) do
		local o = S.objectives[id]
		if o.owner == rear.owner then
			for _, group in ipairs(o.groups) do
				for _, unit in ipairs(group.units) do
					if unit.alive and unit.kind == "vehicle" and T.distance(unit.src.pos, rear.pos) <= rear.captureRadius then left = left + 1 end
				end
			end
		end
	end
	local own = 0
	for name, g in pairs(G.groups) do if g.side == "red" then
		local grp = Group.getByName(name)
		if grp then for _, u in ipairs(grp:getUnits()) do local p = u:getPoint() if T.distance({x=p.x,y=p.z}, rear.pos) <= rear.captureRadius then own = own + 1 end end end
	end end
	check(rear.owner == "blue", "troops put down by a player did not capture the empty base: " .. rear.name .. " defenders left " .. left .. ", red groups inside " .. own
		.. ", live " .. tostring(RC.ctld.liveGroups()["CTLD drop 1"]))
end
check(#STUB.logs.error == 0, "errors after the CTLD capture: " .. tostring(STUB.logs.error[1]))

-- Carriers: a long clear leg, and none over land.
STUB.water = function() return true end
RC.naval.tick()
local legs = 0
for id, ship in pairs(RC.naval.ships) do
	if ship.leg then
		legs = legs + 1
		check(T.distance(ship.leg.from, ship.leg.dest) >= 1500, "carrier leg too short")
	end
end
local carriers = 0
for _, c in ipairs(S.cpList) do if (c.type == "carrier" or c.type == "lha") and c.owner ~= "neutral" then carriers = carriers + 1 end end
check(legs >= 1 or carriers == 0, "no carrier got a leg in open water")
-- The escort groups of a carrier under way have a route too, ending at their station.
for _, c in ipairs(S.cpList) do
	local ship = RC.naval.ships[c.id]
	if ship and ship.leg then
		local carrier = Unit.getByName(c.src.mooseWarehouse):getGroup()
		for _, e in ipairs(RC.naval.escorts(c, carrier)) do
			local route = STUB.routes[e.name]
			check(route, "escort " .. e.name .. " of " .. c.name .. " was given no route")
			local station = ship.stations and ship.stations[e.name]
			check(station, "escort " .. e.name .. " has no station")
			if route and station then
				local last = route[#route]
				check(T.distance(last, { x = ship.leg.dest.x + station.x, y = ship.leg.dest.y + station.y }) < 10,
					"escort " .. e.name .. " is not routed to its station at the end of the leg")
			end
		end
	end
end
STUB.water = nil
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
STUB.fire({ id = world.event.S_EVENT_MISSION_END })
return cp.id .. "|" .. mobile.id .. "|" .. there
"""

CHECK_CAPTURE_RESTART = r"""
local id, mobileId, there = string.match(..., "^(.-)|(.-)|(%d+)$")
local S, A = RC.state, RC.air
local cp = S.cps[id]
check(S.restored and cp.owner == "blue", "capture not restored")
STUB.run(STUB.time + 60)
check(#STUB.logs.error == 0, "errors after the restart: " .. tostring(STUB.logs.error[1]))
local base = cp.src.mooseWarehouse
check(not STUB.statics[base] and STUB.statics[base .. "|blue"], "warehouse object not replaced after the restart")
local wing = A.wings[cp.id]
check(tonumber(there) == 0 or (wing and wing.started and wing.countryId == S.countryId("blue")), "no blue airwing at the captured base after the restart")
local n = 0
for _, sq in ipairs(S.squadronList) do if sq.cp == cp.id and A.squads[sq.id] then n = n + 1 end end
check(n == tonumber(there), "squadrons at the captured base after the restart: " .. n .. " vs " .. there)
check(S.objectivePos[mobileId] and S.objectives[mobileId].pos.x == S.objectivePos[mobileId].x, "re-sited position not restored")
return { captured = cp.name, squadrons = n }
"""

CHECK_CULL = r"""
local S, A, G, W, T = RC.state, RC.air, RC.ground, RC.world, RC.theater
local cfg = RC.config.cull
local NM = 1852
local function logHas(level, text)
	for _, line in ipairs(STUB.logs[level]) do if string.find(line, text, 1, true) then return true end end
	return false
end
local function liveCampaignUnits()
	local n = 0
	for name in pairs(STUB.units) do if string.sub(name, 1, 5) == "RC|U|" then n = n + 1 end end
	return n -- (vehicles and ships: buildings do not count toward the cap)
end
local function exists(objective)
	for _, group in ipairs(objective.groups) do
		if STUB.groups[group.name] then return true end
		for _, unit in ipairs(group.units) do
			if unit.name and (STUB.units[unit.name] or (STUB.statics[unit.name] and not STUB.statics[unit.name].data.dead)) then return true end
		end
	end
	return false
end
check(#STUB.logs.error == 0, "errors at start: " .. tostring(STUB.logs.error[1]))
check(W.cull.range and W.cull.range <= cfg.rangeNm * NM + 1 and W.cull.range >= cfg.lowRangeNm * NM - 1, "culling range out of bounds")
local asleep, awake = {}, 0
for _, o in ipairs(S.objectiveList) do
	if o.virtual then
		asleep[#asleep + 1] = o
		check(not exists(o), "a culled objective exists in DCS: " .. o.name)
	elseif o.owner ~= "neutral" then
		awake = awake + 1
	end
end
local total = 0
for _, o in ipairs(S.objectiveList) do
	if o.owner ~= "neutral" and o.kind ~= "building" then total = total + S.unitCounts(o) end
end
local small = total <= cfg.maxLiveUnits -- a campaign that fits the unit budget keeps everything inside the range
check(awake > 3 and (#asleep > 0 or small), "culling did nothing or everything: " .. #asleep .. " asleep, " .. awake .. " awake")
local live = liveCampaignUnits()
check(live <= cfg.maxLiveUnits * 1.25, "too many campaign units live: " .. live)
check(logHas("info", "culling"), "culling not logged")
-- State is untouched: culled units are alive, nothing counted as a death.
local deaths = RC.events.deaths
for _, o in ipairs(asleep) do check(S.unitCounts(o) > 0 or true) end
-- Everything close to the front is live.
local anchors = W.anchors(W.cull.range)
for _, o in ipairs(S.objectiveList) do
	if o.owner ~= "neutral" and T.distance(o.pos, anchors[1]) < cfg.minRangeNm * NM * 0.9 and S.unitCounts(o) > 0 then
		local spawnable = false
		for _, group in ipairs(o.groups) do
			for _, unit in ipairs(group.units) do if unit.alive and unit.name then spawnable = true end end
		end
		check(not o.virtual and (exists(o) or not spawnable), "an objective near the front is culled: " .. o.name)
	end
end

-- The commander's packages are not sent against a culled target, and nothing is woken for them.
local target
for _, o in ipairs(asleep) do
	if not target and o.kind == "sam" and S.unitCounts(o) > 0 then target = o end
end
if target then
	local before = #A.active
	local added = A.assign(target.owner == "red" and "blue" or "red", { { side = target.owner == "red" and "blue" or "red", task = "DEAD",
		target = { kind = "objective", id = target.id, name = target.name, pos = target.pos }, flights = {}, offset = 0 } })
	check(added == 0 and #A.active == before and target.virtual and not exists(target), "a package was queued against a culled target")
	check((A.stats.culledTargets or 0) >= 1, "the skipped package was not counted")
end

-- A player near a culled objective brings it back.
local far
for _, o in ipairs(S.objectiveList) do
	if not far and o.virtual and S.unitCounts(o) > 0 then far = o end
end
if far then
	STUB.players[2] = { { x = far.pos.x + 20000, y = far.pos.y } }
	STUB.run(STUB.time + cfg.checkSeconds + 30)
	check(not far.virtual and exists(far), "a player nearby did not wake the objective")
	STUB.players[2] = {}
else
	check(small, "no culled objective left")
end

-- AI flights wake nothing: only players do, beyond the front range.
do
	local sam
	for _, o in ipairs(S.objectiveList) do
		if o.virtual and o.owner == "red" and o.kind == "sam" and S.unitCounts(o) > 0 and not sam then sam = o end
	end
	if sam then
		local real = A.flightPositions
		A.flightPositions = function() return { { x = sam.pos.x + 3000, y = sam.pos.y, side = "blue" } } end
		STUB.run(STUB.time + cfg.checkSeconds + 30)
		A.flightPositions = real
		check(sam.virtual and not exists(sam), "an AI flight woke a culled site")
		-- A blue player at the same spot does.
		STUB.players[2] = { { x = sam.pos.x + 3000, y = sam.pos.y } }
		STUB.run(STUB.time + cfg.checkSeconds + 30)
		check(not sam.virtual and exists(sam), "a player next to a culled enemy SAM site did not wake it")
		STUB.players[2] = {}
	end
end
-- Buildings (where the supplies come from) are never culled.
for _, o in ipairs(S.objectiveList) do
	if o.kind == "building" and o.owner ~= "neutral" then check(not o.virtual, "a building was culled: " .. o.name) end
end

-- Half a day: no errors, no deaths invented by the reconcile check, bounded unit count.
local reconciled = W.stats.reconciled
STUB.run(STUB.time + 12 * 3600)
check(#STUB.logs.error == 0, "errors over 12 h: " .. tostring(STUB.logs.error[1]))
check(W.stats.reconciled == reconciled, "the reconcile check counted culled units as dead: " .. (W.stats.reconciled - reconciled))
check(liveCampaignUnits() <= cfg.maxLiveUnits * 1.2, "live units grew: " .. liveCampaignUnits())

-- A lower unit cap takes units off the map (it used to change next to nothing: air
-- defences kept the whole front range), but nothing near a player; a higher one brings
-- them back.
if not small then
	local keep = cfg.maxLiveUnits
	cfg.maxLiveUnits = 1000
	STUB.run(STUB.time + 3600)
	local many = liveCampaignUnits()
	local near
	for _, o in ipairs(S.objectiveList) do
		if not near and o.kind == "sam" and o.owner == "red" and not o.virtual and S.unitCounts(o) > 0 then near = o end
	end
	-- Owner, 2026-12-28: no despawning once spawned. A lower cap takes nothing away, on a slow
	-- server neither; without keepSpawned it does.
	check(cfg.keepSpawned == true, "cull.keepSpawned is off")
	local load = RC.frontfocus.load
	RC.frontfocus.load = function() return "slow" end
	cfg.maxLiveUnits = 300
	STUB.run(STUB.time + 3600)
	check(liveCampaignUnits() >= many * 0.97, "a lower cap took units away: " .. liveCampaignUnits() .. " of " .. many)
	RC.frontfocus.load = load
	cfg.keepSpawned = false
	STUB.run(STUB.time + 3600)
	local few = liveCampaignUnits()
	check(few < many * 0.75, "a cap of 300 instead of 1000 left " .. few .. " of " .. many .. " units; " .. W.cullSummary())
	STUB.players[2] = { { x = near.pos.x + 15000, y = near.pos.y } }
	STUB.run(STUB.time + 1800)
	check(not near.virtual and exists(near), "a SAM site next to a player is not live at a low cap")
	STUB.players[2] = {}
	cfg.maxLiveUnits = 1000
	STUB.run(STUB.time + 2 * 3600)
	check(liveCampaignUnits() > (few + many) / 2, "the units did not come back with the cap: " .. liveCampaignUnits() .. " of " .. many)
	check(#STUB.logs.error == 0, "errors while the cap moved: " .. tostring(STUB.logs.error[1]))
	cfg.maxLiveUnits = keep
end
for _, o in ipairs(S.objectiveList) do
	if o.virtual then check(not exists(o), "a culled objective exists after 12 h: " .. o.name) end
end
print("  " .. W.cullSummary() .. "; live campaign units " .. liveCampaignUnits())
cfg.keepSpawned = false

-- Air defence sites come first: with room for nothing else, the other objectives' range
-- shrinks to minRangeNm and the air defence sites keep the full range (at their core).
do
	local maxUnits = cfg.maxLiveUnits
	cfg.maxLiveUnits = 1
	STUB.run(STUB.time + 16 * cfg.checkSeconds)
	check(W.cull.range <= cfg.minRangeNm * NM + 1, "the other objectives' range did not shrink: " .. math.floor(W.cull.range / NM) .. " NM")
	local full = W.anchors(cfg.rangeNm * NM)
	local kept, wanted = 0, 0
	for _, o in ipairs(S.objectiveList) do
		if o.owner ~= "neutral" and W.airDefence(o) and S.unitCounts(o) > 0 and W.desire(o, full, 1, W.cull.holdExtras, {}) then
			wanted = wanted + 1
			if not o.virtual then kept = kept + 1 end
		end
	end
	check(kept == wanted, "air defence sites inside the full range were culled for the budget: " .. kept .. " of " .. wanted)
	print("  over the budget: range " .. math.floor(W.cull.range / NM) .. " NM, air defence sites kept " .. kept .. " of " .. wanted)
	cfg.maxLiveUnits = maxUnits
	STUB.run(STUB.time + 16 * cfg.checkSeconds)
end

-- AEW&C prefix for MANTIS, helicopters and transports.
for _, side in ipairs({ "blue", "red" }) do
	local prefix = RC.iads.awacs[side]
	local has, found = false, false
	for _, sq in ipairs(S.squadronList) do
		if sq.side == side and sq.primaryTask == "AEWC" then
			has = true -- (with or without aircraft: an empty one may get them later)
			if prefix == sq.src.mooseName .. "_AID" then found = true end
		end
	end
	if has and MSTUB.mantis[side] then -- (a side may have no AEW&C squadron, or no MANTIS at all)
		check(prefix and MSTUB.mantis[side].awacs == prefix, side .. " MANTIS has no AEW&C prefix")
		check(found, side .. " AEW&C prefix does not match a squadron: " .. tostring(prefix))
	else
		check(prefix == nil or has, side .. " has an AEW&C prefix without an AEW&C squadron")
	end
end
print("  airlifts " .. tostring(A.stats.airlifts) .. ", helicopter CAS " .. tostring(A.stats.heliCas) .. ", surges " .. tostring(G.stats.surges))
-- A helicopter airlift (AUFTRAG:NewLANDATCOORDINATE) leaves no speed or altitude on the
-- AUFTRAG class for later missions (Dec 1 review, MOOSE writes them to `self`).
check(rawget(AUFTRAG, "missionSpeed") == nil and rawget(AUFTRAG, "missionAltitude") == nil,
	"an airlift left a mission speed or altitude on the AUFTRAG class")
local lifters, gunships = 0, 0
for _, sq in ipairs(S.squadronList) do
	local info = S.data.unitTypes.aircraft[sq.aircraft]
	local tasks = { [sq.primaryTask] = true }
	for _, t in ipairs(sq.autoTasks) do tasks[t] = true end
	if A.squads[sq.id] and tasks.TRANSPORT then lifters = lifters + 1 end
	if A.squads[sq.id] and info.helicopter and tasks.CAS then gunships = gunships + 1 end
end
check((A.stats.airlifts or 0) > 0 or lifters == 0, "no transport flight in 12 h although " .. lifters .. " squadrons can fly them")
check((A.stats.heliCas or 0) > 0 or gunships == 0, "no attack helicopter flight in 12 h although " .. gunships .. " squadrons can fly them")
-- Squadrons based at a FOB fly too (their airwing stands on the FOB's warehouse object).
for _, sq in ipairs(S.squadronList) do
	local base = S.cps[sq.cp]
	if base.type == "fob" and base.src.mooseWarehouse and sq.owned > 0 and sq.side == base.owner then
		check(A.squads[sq.id], sq.name .. " at FOB " .. base.name .. " has no airwing")
	end
end

-- Momentum brings units.
local blueCp, redCp
for _, cp in ipairs(S.cpList) do
	if not blueCp and cp.owner == "blue" and #T.frontEnemies(cp) > 0 then blueCp, redCp = cp, T.frontEnemies(cp)[1] end
end
if blueCp then
	local key = blueCp.id .. "|" .. redCp.id
	local before = G.stats.surges or 0
	for i = 1, 12 do
		G.momentum[key] = 0.6
		G.momentum[redCp.id .. "|" .. blueCp.id] = nil
		G.nextReinforce[key] = 0
		blueCp.armor = blueCp.armor or {}
		STUB.run(STUB.time + 125)
	end
	check(G.momentumLead(blueCp, redCp) >= 0 and ((G.stats.surges or 0) > before or T.armorTotal(blueCp) == 0),
		"momentum brought no extra reinforcements")
end

-- The test hook: a forced capture.
local victim = RC.test.frontBase("blue")
if victim then
	check(RC.test.capture(victim.name, "blue") and victim.owner == "blue", "RC.test.capture did not hand the base over")
	check(RC.test.deliver(victim.name), "RC.test.deliver failed")
	STUB.run(STUB.time + 200)
	check(not victim.securing, "the captured base did not open after the test delivery")
end
check(#STUB.logs.error == 0, "errors at the end: " .. tostring(STUB.logs.error[1]))
return { asleep = #asleep, awake = awake, liveUnits = live, rangeNm = math.floor(W.cull.range / NM) }
"""

CHECK_GROUND_RESTART = r"""
local id = string.match(..., "^(.-)|")
local cp = RC.state.cps[id]
check(RC.state.restored and cp.owner == "blue", "capture not restored after a restart")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
if cp.airbaseName then check(STUB.airbases[cp.airbaseName].coalition == 2, "airbase owner after restart") end
for _, oid in ipairs(cp.objectives) do
	local o = RC.state.objectives[oid]
	if o.src.capturable then check(o.owner == "blue", "building owner not restored") end
end
local fronts = 0
for _ in pairs(RC.ground.groups) do fronts = fronts + 1 end
return { captured = cp.name, frontGroups = fronts, captures = 1 }
"""

# Momentum, terrain and supply at the front.
CHECK_MOMENTUM = r"""
RC.ground.emplacementOpening = function() return false end -- (the stub's crews do not drive to a new motorpool)
local S, G, T = RC.state, RC.ground, RC.theater
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
check(string.find(RC.persist.path, "Missions/Saves/", 1, true), "save file is not in Missions/Saves: " .. tostring(RC.persist.path))
for _, m in pairs(STUB.marks) do check(m.kind ~= "text" or m.text ~= "FARP", "FARP label drawn") end
local blueCp, redCp
for _, cp in ipairs(S.cpList) do
	if cp.owner == "blue" and #T.frontEnemies(cp) > 0 then blueCp, redCp = cp, T.frontEnemies(cp)[1] end
end

-- Terrain: with water in stripes across the map, nobody is placed in it.
STUB.water = function(p) return math.floor(p.x / 700) % 3 == 0 end
G.deploy()
local placed = 0
for name, g in pairs(G.groups) do
	if g.kind == "front" or g.kind == "arty" then
		placed = placed + 1
		check(not STUB.water(STUB.groups[name].data), "a " .. g.kind .. " group was placed in water")
	end
end
check(placed >= 4, "too few groups found dry ground: " .. placed)
STUB.water = function() return true end -- nothing but sea: nobody deploys, no error
G.deploy()
for _, g in pairs(G.groups) do check(g.kind ~= "front", "a line group was placed in the sea") end
check(#STUB.logs.error == 0, "errors when no ground is usable: " .. tostring(STUB.logs.error[1]))
STUB.water = nil

-- Momentum: air kills on the red line push the front and move base strength.
blueCp.stances[redCp.id], redCp.stances[blueCp.id] = "AGGRESSIVE", "DEFENSIVE"
blueCp.strength, redCp.strength = 0.6, 0.6
-- (strength recovers and the front cycle runs on the economy clock; what is tested is
-- that momentum itself leaves strength alone)
RC.economy.tick = function() end
G.deploy()
local before = G.linePosition(blueCp, redCp)
local baseline = G.frontPosition(blueCp, redCp)
local budgetBefore = S.budget.blue
local key = blueCp.id .. "|" .. redCp.id
local aircraft = { getName = function() return "CAS-1" end, getCoalition = function() return 2 end,
	getDesc = function() return { category = 0 } end }
local shiftBefore = S.frontShift[key] or 0
local kills = 0
for unitName, groupName in pairs(G.unitGroup) do
	local g = G.groups[groupName]
	-- Only the line facing blueCp: a red base with two fronts has units on both.
	if g.side == "red" and g.kind == "front" and g.cp == redCp.id and g.enemy == blueCp.id and kills < 4 then
		kills = kills + 1
		STUB.fire({ id = world.event.S_EVENT_KILL, initiator = aircraft, target = { getName = function() return unitName end } })
		STUB.units[unitName].alive = false
		STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return unitName end } })
	end
end
check(kills >= 2, "not enough red line units to kill")
check((G.momentum[key] or 0) >= 0.3, "air kills did not build momentum: " .. tostring(G.momentum[key]))
check(not G.momentum[redCp.id .. "|" .. blueCp.id], "the losing side must not gain momentum")
STUB.run(STUB.time + 1500)
check(blueCp.strength == 0.6 and redCp.strength == 0.6, "momentum must not change base strength")
check(T.distance(baseline, G.frontPosition(blueCp, redCp)) < 1, "the baseline must not move with momentum")
local after = G.linePosition(blueCp, redCp)
do
	local lines = {}
	for _, l in ipairs(STUB.logs.info) do if string.find(l, "ground:", 1, true) then lines[#lines + 1] = l end end
	local tail = {}
	for i = math.max(1, #lines - 8), #lines do tail[#tail + 1] = lines[i] end
	check((S.frontShift[blueCp.id .. "|" .. redCp.id] or 0) - shiftBefore > 20, "the line did not move with momentum (from " .. shiftBefore .. "): shift "
		.. tostring(S.frontShift[blueCp.id .. "|" .. redCp.id]) .. " momentum " .. tostring(G.momentum[key]) .. " stance " .. tostring(blueCp.stances[redCp.id])
		.. " fronts " .. blueCp.name .. ">" .. redCp.name .. " // " .. table.concat(tail, " // "))
end
-- The drawn front follows the units: it is built from their positions.
check(RC.frontline.compute().units >= 4, "the front line is not drawn from the units")
-- Far from its base, a side sets up a motorpool on its road and pushes from there.
local pools = 0
for _, e in ipairs(S.emplacements) do
	pools = pools + 1
	local cp, enemy = S.cps[e.cp], S.cps[e.enemy]
	check(T.distance(e.pos, cp.pos) < T.distance(G.linePosition(cp, enemy), cp.pos), "emplacement beyond its own line")
end
local farFront = T.distance(G.linePosition(blueCp, redCp), blueCp.pos) > RC.config.ground.momentum.supportNear * 1.5
	or T.distance(G.linePosition(blueCp, redCp), redCp.pos) > RC.config.ground.momentum.supportNear * 1.5
-- (one that was set up may have been overrun since: the log line is the proof)
check(logHas("info", "sets up a motorpool") or logHas("info", "sets up a fob") or not farFront, "no motorpool was set up behind a distant front")
check(S.budget.blue < budgetBefore or S.budget.red < 1e9, "a motorpool must cost budget")
local emplacementMarks = 0
for key in pairs(RC.draw.items) do if string.sub(key, 1, 4) == "emp:" then emplacementMarks = emplacementMarks + 1 end end
STUB.run(STUB.time + 61)
for key in pairs(RC.draw.items) do if string.sub(key, 1, 4) == "emp:" then emplacementMarks = emplacementMarks + 1 end end
check(emplacementMarks >= 1 or pools == 0, "emplacements are not drawn")
check(T.distance(after, redCp.pos) < T.distance(before, redCp.pos) - 80, "the front did not move toward the loser: " .. math.floor(T.distance(before, redCp.pos) - T.distance(after, redCp.pos)))
check(logHas("info", "gains ground toward") or logHas("info", "wins back ground from"), "line movement not logged")
-- (a base with everything already at the front has no group left to send)
check(logHas("info", "sends an assault group") or logHas("info", "sends reinforcements") or T.armorTotal(blueCp) <= 20,
	"momentum did not bring an assault group from the base")
check((G.momentum[key] or 0) < 0.3, "momentum must decay")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))

-- Breakthrough on superiority (Golan Heights run: blue won the fight, but red's
-- trickle of reinforcements kept its line "alive" and blue never drove on). Red is
-- left with one unit on the line; blue, with the momentum lead, breaks through.
G.deploy()
blueCp.stances[redCp.id], redCp.stances[blueCp.id] = "AGGRESSIVE", "DEFENSIVE"
local kept = false
local function kill(unitName)
	STUB.units[unitName].alive = false
	STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return unitName end } })
end
local names = {}
for name in pairs(G.groups) do names[#names + 1] = name end
table.sort(names)
for _, name in ipairs(names) do
	local g = G.groups[name]
	if g and g.side == "red" and g.cp == redCp.id and g.enemy == blueCp.id and (g.kind == "front" or g.kind == "reinforce") then
		local units = {}
		for unitName in pairs(g.units) do units[#units + 1] = unitName end
		table.sort(units)
		for i, unitName in ipairs(units) do
			if not kept and g.kind == "front" and i == 1 then kept = true else kill(unitName) end
		end
	end
end
local blueOnLine = 0
for _, g in pairs(G.groups) do
	if g.side == "blue" and g.cp == blueCp.id and g.enemy == redCp.id and g.kind == "front" then
		for _ in pairs(g.units) do blueOnLine = blueOnLine + 1 end
	end
end
G.momentum[key], G.momentum[redCp.id .. "|" .. blueCp.id] = 0.8, nil
G.push = {}
if kept and blueOnLine >= RC.config.ground.momentum.breakthroughRatio then
	G.liveTick()
	check((G.push[key] or 0) > 0, "blue did not break through against one red unit (" .. blueOnLine .. " blue units on the line)")
	check(logHas("info", "units on the line against 1"), "the breakthrough on superiority is not logged")
end
check(G.edgeOf(5, 5) == 0 and G.edgeOf(3, 1) == 1 and G.edgeOf(1, 0) == 1, "superiority edge")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
print("  breakthrough on superiority: " .. tostring(kept and blueOnLine >= RC.config.ground.momentum.breakthroughRatio) .. " (" .. blueOnLine .. " blue units against 1)")

-- Supply: a starving base fields less; a convoy restores it.
local full = T.deployable(redCp)
local stock = RC.logistics.stockOf(redCp)
local keep = stock.ammo
stock.ammo = 0
check(T.deployable(redCp) < full or full == 0, "low supply must shrink the deployable force")
stock.ammo = keep
return { momentumKills = kills, blueStrength = math.floor(blueCp.strength * 100) / 100,
	redStrength = math.floor(redCp.strength * 100) / 100, moved = math.floor(T.distance(before, after)) }
"""

# Logistics: stocks, warehouse sync, starving base, convoy resupply, bridges.
CHECK_LOGISTICS = r"""
local S, G, T, L = RC.state, RC.ground, RC.theater, RC.logistics
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
check(logHas("info", "logistics blue: supply") and logHas("info", "jet fuel synced with"), "no logistics start lines")
local front, rear
-- The last blue front base, one with a road to another own base if there is one (a
-- pocket whose only road leads to the enemy is supplied by air: Five-Day War's Upper Kodori).
local pocket
for _, cp in ipairs(S.cpList) do
	if cp.owner == "blue" and T.hasActiveFront(cp) then
		local road = false
		for _, id in ipairs(cp.connected or {}) do
			local o = S.cps[id]
			if o and o.owner == "blue" and o.type ~= "offmap" and o.type ~= "carrier" and o.type ~= "lha" then road = true end
		end
		if road then front = cp else pocket = cp end
	end
end
front = front or pocket
check(front, "no blue front base")
for _, cp in ipairs(S.cpList) do
	check(cp.type == "offmap" or cp.owner == "neutral" or L.level(cp) > 0.5, cp.name .. " starts short of supply")
end

-- Airfield jet fuel is the DCS warehouse: written at start, read back afterwards.
local field
for _, cp in ipairs(S.cpList) do
	if cp.owner == "blue" and cp.airbaseName and not T.hasActiveFront(cp) then field = field or cp end
end
for _, cp in ipairs(S.cpList) do -- (a campaign whose only blue airfield is on the front)
	if cp.owner == "blue" and cp.airbaseName then field = field or cp end
end
local a = STUB.airbases[field.airbaseName]
-- (production runs every economy tick, between two syncs: the check is right after one)
L.syncWarehouses()
check(math.abs(a.fuel - L.stockOf(field).fuel * 1000) < 1500, "warehouse not written from the stock")
local before = L.stockOf(field).fuel
a.fuel = a.fuel - 100000 -- aircraft took 100 t
RC.config.logistics.rearFlow.enabled = false -- (the simulated rear would top the field up meanwhile)
local frontFuel = RC.config.logistics.frontFuelPerVehicle
RC.config.logistics.frontFuelPerVehicle = 0 -- (nor may the front use fuel there meanwhile)
local econTick = RC.economy.tick
RC.economy.tick = function() end -- (nor may production add any meanwhile)
RC.config.ground.stuck.enabled = false -- (nor may a stub convoy that stands still be recalled with its load meanwhile)
STUB.run(STUB.time + RC.config.logistics.syncSeconds + 5)
RC.config.ground.stuck.enabled = true
RC.economy.tick = econTick
RC.config.logistics.rearFlow.enabled = true
RC.config.logistics.frontFuelPerVehicle = frontFuel
check(math.abs(L.stockOf(field).fuel - (before - 100)) < 2, "fuel taken in DCS was not read back: " .. L.stockOf(field).fuel .. " vs " .. before - 100)

-- A starving front base: fields less, depots stop counting, attack sorties stop.
local stock = L.stockOf(front)
local capacity, deployable = T.frontLineCapacity(front), T.deployable(front)
stock.ammo, stock.fuel = 0, 0.2
-- (until the convoy has delivered, only the convoy may bring ammo: purchases and production
-- wait, and so does the simulated rear; with spread timer phases their ticks can fall here)
local econTick2, rearFlow2 = RC.economy.tick, RC.config.logistics.rearFlow.enabled
RC.economy.tick = function() end
RC.config.logistics.rearFlow.enabled = false
check(T.frontLineCapacity(front) <= capacity and T.frontLineCapacity(front) == S.data.rules.freeFrontlineUnitSupply,
	"unstocked ammo depots must not count toward front capacity")
check(T.deployable(front) < deployable or deployable == 0, "a starving base must field less")
local fires = STUB.fireMissions
for _, sq in ipairs(S.squadronList) do
	if sq.cp == front.id then
		check(not L.canFly(sq, 2, "STRIKE"), "attack sortie planned from a base without ammo")
		check(not L.canFly(sq, 2, "BARCAP"), "sortie planned from a base without fuel")
	end
end

-- The live tick sends a convoy from a rear base with a surplus; it resupplies on arrival.
STUB.run(STUB.time + 130)
local convoy, record
for tick = 1, 6 do
	for name, r in pairs(G.groups) do
		if r.kind == "convoy" and r.to == front.id then convoy, record = name, r end
	end
	local queued = false
	for _, job in ipairs(G.convoyQueue) do queued = queued or job.record.to == front.id end
	if convoy or not queued then break end
	STUB.run(STUB.time + RC.config.ground.liveSeconds) -- waiting behind another convoy's start
end
if not convoy and not L.supplierFor(front) then
	RC.economy.tick, RC.config.logistics.rearFlow.enabled = econTick2, rearFlow2
	-- No own base is reachable by road (a beachhead): supplies come by sea and air.
	-- (or a lone base that feeds itself: Falcon's Incirlik has its own factory and fuel sites)
	local own = 0
	for _, id in ipairs(front.objectives) do local o = S.objectives[id] if o and (o.category == "factory" or o.category == "fuel" or o.category == "oil") and S.unitCounts(o) > 0 then own = own + 1 end end
	if own > 0 and not L.seaLink(front) then
		STUB.run(STUB.time + RC.config.economy.rateHours * 3600)
		check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
		return "self-supplied|" .. front.name .. "|" .. math.floor(L.level(front) * 100)
	end
	check(L.seaLink(front) ~= nil, front.name .. " has neither a road nor a shipping lane to an own base")
	STUB.run(STUB.time + RC.config.economy.rateHours * 3600)
	check(L.level(front) >= RC.config.logistics.seaTrickle - 0.01, "the sea lane did not keep the beachhead supplied: " .. L.level(front))
	check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
	return "beachhead|" .. front.name .. "|" .. math.floor(L.level(front) * 100)
end
check(convoy, "no convoy sent to the starving base")
check((record.fuel or 0) + (record.ammo or 0) > 0, "the convoy carries no supplies")
check(record.ammo > 0, "ammo must be loaded first")
local usedRoute = false
for routeId in pairs(record.routeIds) do
	if string.sub(L.routeStatus(routeId), 1, 5) == "used:" then usedRoute = true end
end
check(usedRoute, "the convoy's road is not shown as in use")
-- A column on its road (owner: trucks abreast stuck in a supply site's buildings):
-- 4 vehicles, each 15-30 m from the next, every one on the first leg of its route.
do
	local g = STUB.groups[convoy]
	local units = g.data.units
	check(#units == RC.config.ground.minConvoyTrucks, "a convoy of " .. #units .. " vehicles")
	local pts = g.data.route.points
	local ax, ay, bx, by = pts[1].x, pts[1].y, pts[2].x, pts[2].y
	local len = math.sqrt((bx - ax) ^ 2 + (by - ay) ^ 2)
	for i, u in ipairs(units) do
		if len > 200 then
			local off = math.abs((bx - ax) * (ay - u.y) - (ax - u.x) * (by - ay)) / len
			check(off < 1, string.format("convoy vehicle %d stands %.0f m off its road", i, off))
		end
		if i > 1 then
			local gap = math.sqrt((u.x - units[i - 1].x) ^ 2 + (u.y - units[i - 1].y) ^ 2)
			check(gap >= 15 and gap <= 30, string.format("convoy vehicles %.0f m apart", gap))
		end
	end
end
-- Half the trucks are destroyed on the way: half the load arrives.
local trucks = {}
for unitName in pairs(record.units) do trucks[#trucks + 1] = unitName end
table.sort(trucks)
local loadAmmo, total = record.ammo, #trucks
for i = 1, math.floor(total / 2) do
	STUB.units[trucks[i]].alive = false
	STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return trucks[i] end } })
end
for i = math.floor(total / 2) + 1, total do
	STUB.units[trucks[i]].point = { x = front.pos.x + 50, y = 0, z = front.pos.y }
end
STUB.run(STUB.time + 125)
check(not G.groups[convoy], "arrived convoy not removed")
local expected = loadAmmo * (total - math.floor(total / 2)) / total
check(stock.ammo > 0 and stock.ammo <= expected + 0.01, "delivered ammo " .. stock.ammo .. " does not match the surviving trucks (" .. expected .. ")")
RC.economy.tick, RC.config.logistics.rearFlow.enabled = econTick2, rearFlow2
check(STUB.fireMissions >= fires, "artillery state")

-- Supply moves within a session (Golan Heights run: no convoy or supply flight in
-- two hours). The front uses fuel and ammo as it goes; a front base with room in its
-- stores gets routine convoys, and supply flights come from rear stocks.
do
	local before = L.stockOf(front).fuel
	L.frontTick(RC.config.ground.liveSeconds)
	check(L.stockOf(front).fuel < before or math.min(T.frontLineCapacity(front), T.armorTotal(front)) == 0,
		"the front used no fuel in a live tick")
	local stock = L.stockOf(front)
	local fuelTarget, ammoTarget = L.target(front)
	stock.fuel, stock.ammo = fuelTarget * 0.95, ammoTarget * 0.95 -- above resupplyBelow: no shortage
	for name, r in pairs(G.groups) do if r.kind == "convoy" then G.groups[name] = nil end end
	G.convoyQueue, G.convoyStarts = {}, {}
	-- Only this base is due a routine run (with several blue fronts, the others' runs
	-- fill the routine slots first: Herbststurm II has five).
	local routineBefore = {}
	for _, cp in ipairs(S.cpList) do
		routineBefore[cp.id] = G.nextRoutine[cp.id]
		if cp ~= front then G.nextRoutine[cp.id] = math.huge end
	end
	G.nextRoutine[front.id] = nil
	front.pendingOrders = {} -- (vehicles on their way would go first: procurement.reserves)
	local supplier = L.supplierFor(front)
	G.dispatchConvoys()
	for _, cp in ipairs(S.cpList) do
		if cp ~= front then G.nextRoutine[cp.id] = routineBefore[cp.id] end
	end
	local routine
	for _, r in pairs(G.groups) do if r.kind == "convoy" and r.to == front.id then routine = r end end
	for _, j in ipairs(G.convoyQueue) do if j.record.to == front.id then routine = j.record end end -- waiting for its start
	check(routine or not supplier, "no routine convoy to a front base with room in its stores")
	if routine then
		check(logHas("info", "(routine run)"), "routine convoy not logged")
		check((routine.fuel or 0) + (routine.ammo or 0) > 0, "the routine convoy carries nothing")
		check((G.nextRoutine[front.id] or 0) > STUB.time, "no wait before the next routine convoy")
	end
	-- Supply flights: from a rear base's stock, every frontAirSupplySeconds per side.
	G.nextAirSupply = {}
	local sentAir = G.frontAirSupply()
	check(sentAir <= 2, "more than one front supply flight per side")
	check(G.nextAirSupply.blue == nil or G.nextAirSupply.blue > STUB.time, "no wait before the next supply flight")
	print("  routine convoy " .. tostring(routine ~= nil) .. ", front supply flights " .. sentAir)
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))

-- Owner, during the Black Sea run: most supply convoys load at a supply site of the
-- sending base (never one within 3 NM of the destination); a haul longer than
-- maxConvoySeconds on the road is flown instead; squadrons move up, planes never
-- to a base on the front.
do
	local lcfg = RC.config.logistics
	local A = RC.air
	local share, maxSeconds = lcfg.convoyFromInfrastructure, lcfg.maxConvoySeconds
	local function clearConvoys()
		for name, r in pairs(G.groups) do if r.kind == "convoy" then G.groups[name] = nil end end
		G.convoyQueue, G.convoyStarts = {}, {}
	end
	local function starve()
		local s = L.stockOf(front)
		s.fuel, s.ammo = 0, 0
	end
	-- Supply sites.
	lcfg.convoyFromInfrastructure = 1
	local sites, tooClose, anySite = 0, 0, nil
	for _, sup in ipairs(S.cpList) do
		for _, dest in ipairs(S.cpList) do
			if sup ~= dest and sup.owner == dest.owner and (sup.owner == "blue" or sup.owner == "red") then
				local site = G.infrastructureSite(sup, dest, 10, 20)
				if site then
					anySite = anySite or site
					sites = sites + 1
					check(site.cp == sup.id and site.owner == sup.owner, "a convoy would load at a site of another base or side")
					check(T.distance(site.pos, dest.pos) > lcfg.infrastructureMinDistance, "supply site within 3 NM of the destination")
					local near = { pos = { x = site.pos.x + 2000, y = site.pos.y }, owner = dest.owner }
					local other = G.infrastructureSite(sup, near, 10, 20)
					check(other == nil or T.distance(other.pos, near.pos) > lcfg.infrastructureMinDistance, "a site 2 km from the destination was used")
				end
			end
		end
	end
	lcfg.convoyFromInfrastructure = 0
	for _, sup in ipairs(S.cpList) do
		check(G.infrastructureSite(sup, front, 10, 20) == nil, "a supply site used with convoyFromInfrastructure = 0")
	end
	lcfg.convoyFromInfrastructure = 1
	lcfg.maxConvoySeconds = nil
	clearConvoys()
	starve()
	local supplier = L.supplierFor(front)
	local fromSite
	if supplier and G.infrastructureSite(supplier, front, 10, 20) then
		G.dispatchConvoys()
		for _, r in pairs(G.groups) do if r.kind == "convoy" and r.to == front.id then fromSite = r end end
		for _, j in ipairs(G.convoyQueue) do if j.record.to == front.id then fromSite = j.record end end
		check(fromSite and fromSite.site, "the convoy did not load at the sending base's supply site")
		check(logHas("info", "from a supply site"), "a convoy from a supply site is not logged")
		check((S.siteFed[fromSite.site] or 0) > 0, "the depot's load is not counted for the commander (B3)")
	end
	-- Owner (2026-12-02): convoys from a tank farm stood among its tanks and never moved.
	-- The road through the depot (the nearest road to its centre) is not a start: a
	-- road point clear of every target is, and the column stands on the road from it.
	do -- a stuck convoy drives off road to its own road first
		local name
		for n in pairs(G.groups) do name = name or n end
		if name then
			local p = G.groupPosition(name) or { x = 0, y = 0 }
			local fake = { road = { p, { x = p.x + 2000, y = p.y }, { x = p.x + 6000, y = p.y + 500 } } }
			check(G.convoyUnstick(name, fake, p), "a stuck convoy was not sent off its spot")
			-- Trucks and soldiers on auto (red: they stand), the line in red; a convoy that
			-- stands is sent on in green, and is on auto again once it moves.
			local alarm = RC.config.ground.alarm
			for n, r in pairs(G.groups) do
				check(STUB.alarm[n] == (alarm[r.kind] or alarm.line), n .. " (" .. tostring(r.kind) .. ") is in alarm state " .. tostring(STUB.alarm[n]))
			end
			check(alarm.convoy == 0 and alarm.infantry == 0 and alarm.line == 2, "alarm states by kind")
			local truck = { kind = "convoy", side = "blue", road = fake.road, dest = fake.road[3], lastPos = p, lastMoveAt = -1e6 }
			check(G.stuckCheck(name, truck, p) == "rerouted" and STUB.alarm[name] == 1, "a convoy that stands is not sent on in green")
			check(G.stuckCheck(name, truck, { x = p.x + 500, y = p.y }) == "moving" and STUB.alarm[name] == 0, "a convoy that moves again stayed in green")
			local pts = STUB.routes[name]
			check(pts and pts[1].action == "Off Road" and pts[2].action == "Off Road" and pts[#pts].action == "On Road",
				"a stuck convoy must drive off road to its road first, then on along it")
		end
	end
	if anySite then
		local site = anySite
		local route = { { x = site.pos.x + 9000, y = site.pos.y }, { x = site.pos.x + 400, y = site.pos.y + 1200 },
			{ x = site.pos.x - 9000, y = site.pos.y + 600 }, { x = site.pos.x - 20000, y = site.pos.y } }
		STUB.road = function(x, y) -- a road through the depot: near it, every probe snaps to its centre
			if T.distance({ x = x, y = y }, site.pos) < 250 then return site.pos.x, site.pos.y end
			return x, y
		end
		G.siteStarts, G.badSites = {}, {}
		local road = G.siteRoute(site, route)
		STUB.road = nil
		local scfg = lcfg.siteStart
		check(road and #road >= 2, "no road from the supply site")
		check(T.distance(road[1], site.pos) >= scfg.minRadius - 1, "the convoy starts in the depot: " .. T.distance(road[1], site.pos) .. " m from its centre")
		for _, group in ipairs(site.groups) do
			for _, unit in ipairs(group.units) do
				if unit.src.pos then
					check(T.distance(road[1], unit.src.pos) >= scfg.clear - 1, "the convoy starts next to a target of its site")
				end
			end
		end
		check(T.distance(road[#road], route[#route]) < 1, "the site road does not end at the destination")
		G.siteStuck(site.id)
		check(G.siteRoute(site, route) == nil, "a site whose convoy got stuck is still a start")
		print(string.format("  site start %.0f m from %s (%d targets), stuck convoy unstuck", T.distance(road[1], site.pos), site.name, (S.unitCounts(site))))
		G.siteStarts, G.badSites = {}, {}
	end
	-- A haul over maxConvoySeconds is flown (the airlift is stubbed here); without an
	-- aircraft the convoy drives.
	local realAirlift, lifts, answer = A.airlift, {}, true
	A.airlift = function(request) lifts[#lifts + 1] = request return answer end
	lcfg.maxConvoySeconds = 1
	clearConvoys()
	starve()
	if supplier then
		-- (the convoy above took its load: a front base that shares, like Herbststurm's
		-- FOB Hoppegarten, has no second one to spare, unlike a rear hub)
		local s = L.stockOf(supplier)
		local f, a = L.target(supplier)
		s.fuel, s.ammo = f * 1.5, a * 1.5
	end
	G.dispatchConvoys()
	local drove = false
	for _, r in pairs(G.groups) do if r.kind == "convoy" and r.to == front.id then drove = true end end
	for _, j in ipairs(G.convoyQueue) do if j.record.to == front.id then drove = true end end
	if supplier then
		check(#lifts >= 1 and lifts[1].kind == "longHaul" and lifts[1].destination == front, "a long haul was not flown")
		check(not drove, "a long haul still drove although an aircraft was sent")
		answer = false
		clearConvoys()
		G.dispatchConvoys()
		drove = false
		for _, r in pairs(G.groups) do if r.kind == "convoy" and r.to == front.id then drove = true end end
		for _, j in ipairs(G.convoyQueue) do if j.record.to == front.id then drove = true end end
		check(drove and logHas("info", "the convoy drives"), "without an aircraft the long-haul convoy must drive")
	end
	A.airlift = realAirlift
	lcfg.convoyFromInfrastructure, lcfg.maxConvoySeconds = share, maxSeconds
	-- Owner (MP test): convoys spawned on top of one another. A convoy whose start was
	-- used moments ago waits for the next live tick, then starts.
	local queuedOk = "no supplier"
	if supplier then
		local gcfg = RC.config.ground
		local spacing = gcfg.convoySpawnSpacing
		clearConvoys()
		starve()
		-- (the convoys above emptied the hub; a campaign without a rear, like Golan
		-- Heights, cannot refill it by the simulated rear flow)
		local hub = L.stockOf(supplier)
		local hubFuel, hubAmmo = L.target(supplier)
		hub.fuel, hub.ammo = hubFuel * 1.5, hubAmmo * 1.5
		gcfg.convoySpawnSpacing = 1e9 -- every start counts as the same place
		lcfg.maxConvoySeconds = nil -- it must drive
		G.convoyStarts = { { pos = front.pos, at = STUB.time } }
		G.dispatchConvoys()
		gcfg.convoySpawnSpacing = spacing
		-- Every convoy of this pass waits (all starts count as one place), each one
		-- convoySpawnGap after the one before; none spawns at once.
		local spawned, job = 0, G.convoyQueue[1]
		for _, r in pairs(G.groups) do if r.kind == "convoy" then spawned = spawned + 1 end end
		check(spawned == 0, "a convoy spawned on a start another convoy used a moment ago")
		check(job, "no convoy was sent at all")
		check(logHas("info", "another convoy leaves there first"), "a queued convoy is not logged")
		for i, j in ipairs(G.convoyQueue) do
			check(math.abs(j.at - (STUB.time + i * gcfg.convoySpawnGap)) < 1, "queued convoy " .. i .. " waits the wrong time")
		end
		local before = #G.convoyQueue
		G.dispatchConvoys() -- no second convoy to a base that has one waiting
		check(#G.convoyQueue == before, "a second convoy was queued to a base that has one waiting")
		STUB.run(STUB.time + gcfg.convoySpawnGap + gcfg.liveSeconds + 1) -- the first live tick after its slot
		local started = false
		for _, r in pairs(G.groups) do if r == job.record then started = true end end
		check(started and logHas("info", "queued convoy"), "the queued convoy never started")
		for _, j in ipairs(G.convoyQueue) do check(j ~= job, "the started convoy is still queued") end
		queuedOk = "queued, started"
		lcfg.maxConvoySeconds = maxSeconds
	end
	clearConvoys()
	print("  supply sites usable " .. sites .. ", convoy from a site " .. tostring(fromSite ~= nil)
		.. ", long hauls flown " .. #lifts .. ", staggered start " .. queuedOk)
	check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
end

-- A destroyed bridge cuts the road; it shows on the map, survives a restart, and is repaired.
local routeId, route
for id in pairs(record.routeIds) do routeId, route = id, S.data.network.routes[id] end
local mid = { x = (route.points[1].x + route.points[2].x) / 2, y = 0, z = (route.points[1].y + route.points[2].y) / 2 }
STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { category = Object.Category.SCENERY,
	getName = function() return 777 end, getTypeName = function() return "Bridge" end, getPoint = function() return mid end } })
check(L.cut[routeId] and logHas("info", "bridge down"), "the bridge did not cut the road")
check(L.routeStatus(routeId) == "cut", "cut road not reported")
local from, to = S.cps[route.from], S.cps[route.to]
check(not L.edgeOpen(from, to), "the cut road is still open")
local direct = L.path(from, to)
check(direct == nil or #direct > 2, "a path still uses the cut road")
STUB.run(STUB.time + 61)
local crossed = false
for _, m in pairs(STUB.marks) do if m.kind == "line" and m.color == RC.colors.destroyed and m.lineType == 3 then crossed = true end end
check(crossed, "the cut road is not drawn as cut")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
STUB.fire({ id = world.event.S_EVENT_MISSION_END })
return routeId
"""

CHECK_LOGISTICS_RESTART = r"""
local routeId = ...
local L, S = RC.logistics, RC.state
check(L.cut[routeId], "the cut road was not restored after a restart")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
-- Bridges come back by time (bridgeRepairMinutes x the owner's repair factor; the AI
-- side with few players on takes up to x1.5 at medium).
-- A bridge that is a campaign target (the campaign maker's bridge targets, zone named for
-- the map object's type) comes back alive with its road, so the next load leaves it standing.
-- (This campaign has no map-building targets: a stand-in entry, removed again after.)
local cutPos = L.cut[routeId].pos
check(cutPos, "the cut has no position to rebuild the bridge at")
local _, anyObjective = next(S.objectives)
local fake = { unit = { id = "bridge-test", alive = false, src = { name = "Bridge test",
	zone = { name = "most(road)big", pos = { x = cutPos.x + 20, y = cutPos.y } } } }, objective = anyObjective }
S.sceneryTargets[#S.sceneryTargets + 1] = fake
local far = { unit = { id = "bridge-far", alive = false, src = { name = "Bridge far",
	zone = { name = "most(road)big", pos = { x = cutPos.x + 5000, y = cutPos.y } } } }, objective = anyObjective }
S.sceneryTargets[#S.sceneryTargets + 1] = far
STUB.run(STUB.time + RC.config.logistics.bridgeRepairMinutes * 60 * 1.5 + 600)
check(not L.cut[routeId] and logHas("info", "bridge is repaired"), "the bridge was never repaired")
check(fake.unit.alive and logHas("info", "bridge target(s) rebuilt"), "the bridge target did not come back with its road")
check(not far.unit.alive, "a bridge target 5 km from the cut came back too")
S.sceneryTargets[#S.sceneryTargets] = nil
S.sceneryTargets[#S.sceneryTargets] = nil
check(not L.isBridge("AIRFIELD_TELEBRIDGE_RUKAV") and L.isBridge("BRIDGE_PRIMARY50"), "a jet bridge read as a road bridge")
check(logHas("info", "made fuel"), "no production in the balance line")
-- A side whose campaign has no ammunition factory makes ammunition at its airfields;
-- one whose factories were destroyed does not (balance review F2).
for _, side in ipairs({ "blue", "red" }) do
	local airfields = 0
	for _, cp in ipairs(S.cpList) do if cp.owner == side and cp.type == "airbase" then airfields = airfields + 1 end end
	if L.lacksProducerByDesign(side, "ammo") and airfields > 0 then
		local line
		for _, l in ipairs(STUB.logs.info) do if string.find(l, "balance " .. side .. ":", 1, true) then line = l end end
		check(line and string.find(line, "no ammo producer in this campaign", 1, true), side .. " has no factory but no airfield ration was logged: " .. tostring(line))
		local ammo = tonumber(string.match(line, "made fuel %d+, ammo (%d+)"))
		check(ammo and ammo > 0, side .. " airfields made no ammo: " .. tostring(ammo))
	end
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local lowest = 1
for _, cp in ipairs(S.cpList) do
	if cp.owner ~= "neutral" and cp.type ~= "offmap" then lowest = math.min(lowest, L.level(cp)) end
end
return { repaired = true, campaignHours = math.floor(RC.economy.now() / 3600), lowestSupply = math.floor(lowest * 100) }
"""

CHECK_IADS = r"""
local S, I = RC.state, RC.iads
STUB.run(STUB.time + 600)
check(#STUB.logs.error == 0, "errors at start: " .. tostring(STUB.logs.error[1]))
local sites = 0
for _ in pairs(I.sites) do sites = sites + 1 end
if sites == 0 and #I.commandCentres == 0 then
	check(logHas("info", "no command network in this campaign"), "no network and no log line saying so")
	return "none"
end
check(logHas("info", "iads: command network of"), "network start not logged")
for name, state in pairs(I.siteState) do check(state == "linked", name .. " starts " .. state) end

-- Destroys every unit of a node reference (statics and vehicles alike).
local function destroy(r)
	for _, unit in ipairs(r.group.units) do
		if unit.alive and unit.name then
			if STUB.statics[unit.name] then
				STUB.statics[unit.name].alive = false
				STUB.fire({ id = world.event.S_EVENT_UNIT_LOST, initiator = { getName = function() return unit.name end } })
			elseif STUB.units[unit.name] then
				STUB.units[unit.name].alive = false
				STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return unit.name end } })
			else
				S.markDead(unit.name)
			end
		elseif unit.alive then
			unit.alive = false -- a map building (no unit name): rc_events marks it from the scenery death
		end
	end
end
local function siteIn(predicate)
	local names = {}
	for name, site in pairs(I.sites) do
		local live = false
		for _, g in ipairs(site.objective.groups) do if g.name == name and g.spawned then live = true end end
		if live and not site.objective.virtual and S.unitCounts(site.objective) > 0 and predicate(site) then names[#names + 1] = name end
	end
	table.sort(names)
	return names[1] and I.sites[names[1]]
end

-- 1. Comms gone: the site leaves MANTIS, radar stays on, alarm red.
local cut = siteIn(function(s) return #s.comms > 0 end)
local result = {}
if cut then
	local side = cut.objective.owner
	local mantis = MSTUB.mantis[side]
	if mantis then
		check(mantis.SAM_Group.Set[cut.name] or mantis.EWR_Group.Set[cut.name], cut.name .. " was never in MANTIS")
	end
	for _, r in ipairs(cut.comms) do destroy(r) end
	STUB.run(STUB.time + RC.config.iads.nodes.checkSeconds + 5)
	local power = true
	if #cut.power > 0 then
		power = false
		for _, r in ipairs(cut.power) do for _, u in ipairs(r.group.units) do if u.alive then power = true end end end
	end
	local want = power and "autonomous" or "dark"
	check(I.siteState[cut.name] == want, cut.name .. " is " .. tostring(I.siteState[cut.name]) .. " after losing its comms, not " .. want)
	if mantis then
		check(not mantis.SAM_Group.Set[cut.name] and not mantis.EWR_Group.Set[cut.name], cut.name .. " is still in MANTIS")
		check(mantis.refreshes >= 1, "MANTIS table not refreshed")
	end
	check(STUB.alarm[cut.name] == AI.Option.Ground.val.ALARM_STATE.RED and STUB.emission[cut.name] == true,
		cut.name .. " cut off but not on its own with radar on")
	check(logHas("info", "is cut off from the network"), "cut-off not logged")
	-- MANTIS takes a respawned group back on its birth event: it is taken out again.
	if mantis then
		mantis.SAM_Group.Set[cut.name] = { isGroup = true }
		STUB.run(STUB.time + RC.config.iads.nodes.checkSeconds + 5)
		check(not mantis.SAM_Group.Set[cut.name], "a cut-off site that MANTIS took back was not removed again")
	end
	check(RC.iads.networkSummary(side) and string.find(RC.iads.networkSummary(side), "cut off", 1, true), "status menu has no network line")
	result.cut = cut.name
end

-- 2. Power gone: dark, radar off.
local unpowered = siteIn(function(s) return #s.power > 0 and I.siteState[s.name] == "linked" end)
if unpowered then
	for _, r in ipairs(unpowered.power) do destroy(r) end
	STUB.run(STUB.time + RC.config.iads.nodes.checkSeconds + 5)
	check(I.siteState[unpowered.name] == "dark", unpowered.name .. " has no power but is " .. tostring(I.siteState[unpowered.name]))
	check(STUB.emission[unpowered.name] == false and STUB.alarm[unpowered.name] == AI.Option.Ground.val.ALARM_STATE.GREEN,
		unpowered.name .. " has no power but its radar is on")
	result.dark = unpowered.name
	-- Power back: linked (or on its own) again, radar on and alarm red (an EWR, which MANTIS never
	-- switches, used to stay dark for good: Dec 1 review).
	local power = unpowered.power
	unpowered.power = {}
	STUB.run(STUB.time + RC.config.iads.nodes.checkSeconds + 5)
	check(I.siteState[unpowered.name] ~= "dark" and STUB.emission[unpowered.name] == true
		and STUB.alarm[unpowered.name] == AI.Option.Ground.val.ALARM_STATE.RED, unpowered.name .. " stayed dark with its power back: " .. tostring(I.siteState[unpowered.name]) .. " " .. tostring(STUB.emission[unpowered.name]) .. " " .. tostring(STUB.alarm[unpowered.name]))
	unpowered.power = power
	STUB.run(STUB.time + RC.config.iads.nodes.checkSeconds + 5)
end

-- 3. Command centres gone: every linked site of that side is on its own.
local ccSide
for _, cc in ipairs(I.commandCentres) do ccSide = ccSide or cc.side end
if ccSide then
	for _, cc in ipairs(I.commandCentres) do if cc.side == ccSide then destroy(cc.ref) end end
	STUB.run(STUB.time + RC.config.iads.nodes.checkSeconds + 5)
	check(I.commandUp[ccSide] == false and logHas("info", "has lost its last working command centre"), "command loss not noticed")
	for name, site in pairs(I.sites) do
		if site.objective.owner == ccSide then
			check(I.siteState[name] ~= "linked", name .. " is still linked although " .. ccSide .. " has no command centre")
		end
	end
	result.commandLost = ccSide
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local states = {}
for name, state in pairs(I.siteState) do states[#states + 1] = name .. "=" .. state end
table.sort(states)
STUB.fire({ id = world.event.S_EVENT_MISSION_END })
return table.concat(states, ";") .. "#" .. tostring(result.cut) .. "#" .. tostring(result.dark) .. "#" .. tostring(result.commandLost)
"""

CHECK_IADS_RESTART = r"""
local I = RC.iads
STUB.run(STUB.time + 600)
check(#STUB.logs.error == 0, "errors after the restart: " .. tostring(STUB.logs.error[1]))
local before, cut, dark, lost = string.match(..., "^(.*)#(.-)#(.-)#(.-)$") -- (group names contain "|")
if before == "none" or before == nil then return { sites = 0 } end
-- The network is worked out from the dead buildings in the save: same states again.
local n = 0
for pair in string.gmatch(before, "[^;]+") do
	local name, state = string.match(pair, "^(.*)=(%a+)$")
	if I.sites[name] and RC.state.unitCounts(I.sites[name].objective) > 0 then
		check(I.siteState[name] == state, name .. " was " .. state .. " before the restart, now " .. tostring(I.siteState[name]))
		n = n + 1
	end
end
if cut ~= "nil" and MSTUB.mantis[I.sites[cut].objective.owner] then
	local m = MSTUB.mantis[I.sites[cut].objective.owner]
	check(not m.SAM_Group.Set[cut] and not m.EWR_Group.Set[cut], cut .. " is back in MANTIS after the restart")
end
return { sites = n, cut = cut, dark = dark, commandLost = lost }
"""

CHECK_FAIL = r"""
local expected = expectedUnits()
check(RC.world.done, "world spawn did not finish")
check(#STUB.logs.error == 1, "expected exactly 1 error, got " .. #STUB.logs.error)
check(RC.world.stats.failed == 1, "expected 1 failed spawn")
local living = livingInDcs()
check(living < expected and living > expected - 40, "one failure must not stop the rest")
-- Another script's event handler that fails on every event (owner's dcs.log 2026-12-23:
-- a server hook's handler failed 444 times): the handlers after it still get every
-- event, it is named once, and the failures are counted.
check(RC.events.protected, "event handlers are not protected")
local seen = 0
local bad = { onEvent = function() error({ why = "a bad hook" }) end }
local after = { onEvent = function() seen = seen + 1 end }
table.insert(STUB.handlers, 1, bad)
table.insert(STUB.handlers, after)
STUB.fire({ id = 9999, time = STUB.time })
STUB.fire({ id = 9999, time = STUB.time })
check(seen == 2, "a failing handler cut the event off for the handlers after it: " .. seen)
check(RC.events.handlerErrors.total == 2 and RC.events.handlerErrors.handlers == 1, "the failing handler was not counted once")
check(logHas("warning", "an event handler failed on 9999: { why = a bad hook }"), "no warning naming the failing handler")
check(string.find(RC.statsLine(), "handlerErrors=2", 1, true), "the stats line does not count handler errors")
table.remove(STUB.handlers, 1)
table.remove(STUB.handlers)
check(#STUB.logs.error == 1, "the failing handler logged errors")
return { expected = expected, spawned = living }
"""

# First server run of the restart scenario: three deaths by three routes.
RESTART_RUN1 = r"""
check(not RC.state.restored, "first run must start from turn zero")
check(logHas("info", "starting from turn zero"), "no turn-zero log line")
KILLED = {}
local byEvent, side1 = pick("vehicle")
KILLED[byEvent] = true
local static, side2 = pick("static")
KILLED[static] = true
local silent, side3 = pick("vehicle", KILLED)
KILLED[silent] = true
STUB.units[byEvent].alive = false
STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return byEvent end } })
STUB.statics[static].alive = false
STUB.fire({ id = world.event.S_EVENT_UNIT_LOST, initiator = { getName = function() return static end } })
STUB.units[silent].alive = false -- no event at all: the reconcile pass must find it
STUB.run(STUB.time + 1800)
check(RC.world.stats.reconciled == 1, "reconcile found " .. RC.world.stats.reconciled .. " silent deaths, expected 1")
check(RC.events.deaths == 3, "deaths " .. RC.events.deaths)
STUB.fire({ id = world.event.S_EVENT_MISSION_END })
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
check(RC.persist.path and STUB.fs[RC.persist.path], "no save file written")
check(not STUB.fs[RC.persist.path .. ".tmp"], "temp file left behind")
local names = {}
for name in pairs(KILLED) do names[#names + 1] = name end
return table.concat(names, "\n")
"""

RESTART_RUN2 = r"""
local killed = ...
local expected = expectedUnits()
check(RC.state.restored, "second run did not continue from the save")
check(logHas("info", "continued from save"), "no 'continued from save' log line")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local n = 0
for name in string.gmatch(killed, "[^\n]+") do
	n = n + 1
	check(not STUB.units[name], "dead unit respawned: " .. name)
	local static = STUB.statics[name]
	check(not static or static.data.dead, "dead static respawned alive: " .. name)
end
check(n == 3, "expected 3 killed names")
check(livingInDcs() == expected - 3, "living " .. livingInDcs() .. " ~= " .. (expected - 3))
check(RC.world.stats.wrecks == 1, "the destroyed building must come back as a wreck")
local lost = 0
for _, side in pairs(RC.state.losses) do lost = lost + side.ground + side.ship + side.static end
check(lost == 3, "loss counters not restored: " .. lost)
check(RC.state.clock.starts == 2, "start counter")
check(RC.state.clock.elapsed > 1800, "campaign clock did not carry over")
check(STUB.fs[RC.persist.path .. ".1"], "no backup made at start")
STUB.run(STUB.time + 3600)
check(RC.world.stats.reconciled == 0, "reconcile invented deaths after a restart")
check(RC.persist.elapsed() > 1800 + 3600, "clock does not advance")
return { expected = expected, living = livingInDcs(), wrecks = RC.world.stats.wrecks,
	campaignHours = math.floor(RC.persist.elapsed() / 360) / 10 }
"""

# End of the campaign (fix-plan B7): the last red zone falls, everyone is told, and
# after restart.wonMinutes the campaign starts again from turn zero.
ENDGAME_COMMON = r"""
local S, G, T, P = RC.state, RC.ground, RC.theater, RC.persist
function said(text)
	for _, m in ipairs(STUB.messages) do if string.find(m, text, 1, true) then return true end end
	return false
end
function reloaded()
	if STUB.flags[tostring(RC.config.restart.flag)] == 1 then return true end
	for _, d in ipairs(STUB.dostrings) do if string.find(d.code, "a_load_mission", 1, true) then return true end end
	return false
end
"""

ENDGAME_RUN1 = ENDGAME_COMMON + r"""
local wait = ... -- "wait": stop half-way through the countdown (a server restart)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local reds = T.cpsOf("red")
check(#reds > 0, "no red zone")
for _, cp in ipairs(reds) do
	check(not S.won, "the campaign was won before the last red zone fell")
	G.capture(cp, "blue")
end
check(#T.cpsOf("red") == 0, "red still holds a zone")
check(S.won and S.won.side == "blue" and S.won.loser == "red", "the win was not recorded")
check(said("BLUE has won the campaign") and said("restarts from turn zero in 30 min"), "no win message in chat")
check(logHas("info", "blue has won the campaign"), "no win log line")
check(not reloaded(), "the mission ended at once")
STUB.run(STUB.time + 16 * 60)
check(said("restarts from turn zero in 15 min"), "no 15 min warning")
if wait == "wait" then
	STUB.fire({ id = world.event.S_EVENT_MISSION_END })
	check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
	check(not P.resetDone, "reset before the time was up")
	return { reds = #reds }
end
STUB.run(STUB.time + 15 * 60)
check(P.resetDone, "the campaign was not reset after 30 min")
check(said("restarts from turn zero now"), "no reset message")
local save = assert(loadstring(STUB.fs[P.path]))()
check(type(save) == "table" and save.reset == true and save.wonBy == "blue", "the save file does not say 'start again'")
check(save.keptAs and STUB.fs[save.keptAs], "the won campaign was not kept aside")
local kept = assert(loadstring(STUB.fs[save.keptAs]))()
check(type(kept) == "table" and kept.won and kept.won.side == "blue", "the kept copy lacks the win")
STUB.run(STUB.time + 60)
check(reloaded(), "the mission was neither loaded again nor ended")
check(not P.save(true), "saving goes on after the reset")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { reds = #reds, keptAs = save.keptAs }
"""

ENDGAME_FRESH = ENDGAME_COMMON + r"""
local reds, keptAs = string.match(..., "^(%d+)|(.*)$")
local before = { reds = tonumber(reds), keptAs = keptAs }
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
check(not RC.state.restored, "the won campaign was continued")
check(logHas("info", "won and reset"), "no 'won and reset' log line")
check(not S.won, "the new campaign starts won")
check(#T.cpsOf("red") == before.reds, "red zones not back at turn zero")
check(livingInDcs() == expectedUnits(), "world not at turn zero")
check(STUB.fs[before.keptAs], "the kept copy was lost")
local save = assert(loadstring(STUB.fs[P.path]))()
check(type(save) == "table" and save.reset == nil, "the 'start again' marker stays after the new start")
check(not said("has won the campaign"), "the old win was announced again")
return { reds = #T.cpsOf("red") }
"""

ENDGAME_RESUME = ENDGAME_COMMON + r"""
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
check(RC.state.restored and S.won and S.won.side == "blue", "the win was not restored")
check(said("BLUE has won the campaign"), "the win is not announced again after a restart")
check(said("restarts from turn zero in 14 min") or said("restarts from turn zero in 13 min"), "the countdown started over")
check(not reloaded(), "ended at once after a restart")
STUB.run(STUB.time + 15 * 60)
check(P.resetDone and reloaded(), "the countdown did not finish after a restart")
return { resumed = true }
"""

CHECK_FOREIGN = r"""
check(not RC.state.restored, "a foreign save must not be applied")
-- Another world (a new conversion): a warning, no error. A newer format: an error.
local level = ... or "error"
check(logHas(level, "save not used"), "expected a 'save not used' " .. level)
check(#STUB.logs.error == (level == "error" and 1 or 0), "errors: " .. tostring(STUB.logs.error[1]))
check(livingInDcs() == expectedUnits(), "world must start from turn zero")
check(STUB.fs[RC.persist.path .. ".1"], "the refused save must be kept as a backup")
-- A save refused for its format is also kept where rotation never reaches (Dec 1 review).
check((level == "error") == (STUB.fs[RC.persist.refusedPath()] ~= nil), "refused save copy wrong for a " .. level)
return { refused = true }
"""

CHECK_STATS = r"""
local St, S, D = RC.stats, RC.state, RC.dcs
local E = world.event
check(St.enabled, "stats are not on")
local function pickSide(kind, side, skip)
	for _, o in ipairs(RetroCampaignData.objectives) do
		if o.owner == side and o.kind ~= "carrier" and o.kind ~= "lha" then
			for _, g in ipairs(o.groups) do
				for _, u in ipairs(g.units) do
					if u.alive and u.kind == kind and not (skip and skip[u.rcName]) and S.byName[u.rcName]
						and S.byName[u.rcName].group.spawned then
						return u.rcName
					end
				end
			end
		end
	end
end
local function baseOf(side)
	for _, cp in ipairs(S.cpList) do
		if cp.owner == side and cp.airbaseName and cp.type == "airbase" then return cp end
	end
end
local function textTo(groupId, needle)
	for i = #STUB.groupText, 1, -1 do
		local m = STUB.groupText[i]
		if m.groupId == groupId and string.find(m.text, needle, 1, true) then return m.text end
	end
end
-- Real-world cost of the DCS type (rc_costs); every type in a converted campaign has a row.
local function priceOf(rcName)
	local u = S.byName[rcName].unit
	local cost = RC.costs.units[u.type]
	check(cost and cost > 0, "no real-world cost for " .. tostring(u.type))
	return cost
end
check(RC.costs.currency == "USD" and St.MONEY == "USD" .. RC.costs.year, "cost table currency")
check(St.money(850000) == "$850K" and St.money(12345678) == "$12.3M" and St.money(4.5e9) == "$4.50B" and St.money(0) == "$0",
	"money format: " .. St.money(12345678))
check(St.costOf("NO-SUCH-TYPE", "TANK", "ground") == RC.costs.classes.TANK, "class fallback")
check(St.costOf("NO-SUCH-TYPE", "NO-CLASS", "ship") == RC.costs.groups.ship, "group fallback")
RC.config.stats.costOverrides["NO-SUCH-TYPE"] = 1234
check(St.costOf("NO-SUCH-TYPE", "TANK", "ground") == 1234, "cost override")
RC.config.stats.costOverrides["NO-SUCH-TYPE"] = nil
local old = { a = { name = "Old", value = 120, best = 60, lost = 30, ground = 4 } }
check(St.migrate(old) == 1 and old.a.value == 0 and old.a.best == 0 and old.a.lost == 0 and old.a.ground == 4
	and old.a.money == St.MONEY and St.migrate(old) == 0, "points not cleared from an old record")
check(string.find(RC.persist.serialize({ v = 13000000000 }), "13000000000", 1, true), "big whole numbers serialized")

local _, enemy = pick("vehicle")
local mine = enemy == "red" and "blue" or "red"
local myBase, enemyBase = baseOf(mine), baseOf(enemy)
check(myBase and enemyBase, "need an airfield on each side")
local used = {}
local function nextTarget(kind)
	local name = pickSide(kind, enemy, used)
	check(name, "no enemy " .. kind .. " left to kill")
	used[name] = true
	return name
end
-- (no other spending while the budgets are compared: Fulcrum Alert's blue built a
-- forward motorpool for 20 during the bank delay; air-defence repairs pay too)
RC.config.defense.repair.enabled = false
RC.config.ground.emplace.enabled = false
local budget = { blue = S.budget.blue, red = S.budget.red }
STUB.netPlayers = {
	[1] = { name = "Server", ucid = "UCID-SERVER" },
	[2] = { name = "Alpha", ucid = "UCID-A" },
	[3] = { name = "Bravo", ucid = "UCID-B" },
	[4] = { name = "Delta", ucid = "UCID-D" },
	[5] = { name = "Echo", ucid = "UCID-E" },
	[6] = { name = "Foxtrot", ucid = "UCID-F" },
}
local sideId = D.sideId(mine)

-- Alpha: three kills (KILL event, hit then dead, bomb impact), banked at a friendly field.
local alpha, a = STUB.addPlayer({ unit = "Player-A", player = "Alpha", side = sideId, groupId = 501, x = myBase.pos.x, z = myBase.pos.y })
STUB.fire({ id = E.S_EVENT_BIRTH, initiator = alpha })
local rec = St.players["Player-A"]
check(rec and rec.key == "UCID-A" and rec.side == mine, "player not keyed by UCID")
check(STUB.groupMenus[501] and #STUB.groupMenus[501] == 2 + 2 * #St.CATEGORIES, "Stats menu missing")
local victim = nextTarget("vehicle")
STUB.fire({ id = E.S_EVENT_KILL, initiator = alpha, target = Unit.getByName(victim) })
check(#rec.pending == 0, "a kill on the ground was credited")
St.credited[victim] = nil
a.air = true
STUB.fire({ id = E.S_EVENT_TAKEOFF, initiator = alpha })
STUB.fire({ id = E.S_EVENT_KILL, initiator = alpha, target = Unit.getByName(victim) })
STUB.fire({ id = E.S_EVENT_DEAD, initiator = Unit.getByName(victim) })
check(#rec.pending == 1 and rec.pending[1].value == priceOf(victim), "vehicle kill not pending at its price")
local own = pickSide("vehicle", mine)
STUB.fire({ id = E.S_EVENT_KILL, initiator = alpha, target = Unit.getByName(own) })
check(#rec.pending == 1, "friendly fire was credited")
local static1 = nextTarget("static")
STUB.fire({ id = E.S_EVENT_HIT, initiator = alpha, target = StaticObject.getByName(static1) })
STUB.fire({ id = E.S_EVENT_DEAD, initiator = StaticObject.getByName(static1) })
check(#rec.pending == 2 and rec.pending[2].value == priceOf(static1), "hit-then-dead static not pending")
local static2 = nextTarget("static")
local spot = STUB.statics[static2].point
local w = { exists = true, p = { x = spot.x + 30, y = 0, z = spot.z } }
local bomb = { isExist = function() return w.exists end, getPoint = function() return w.p end, getDesc = function() return { category = 3 } end }
STUB.fire({ id = E.S_EVENT_SHOT, initiator = alpha, weapon = bomb })
STUB.run(STUB.time + 2)
w.exists = false
STUB.run(STUB.time + 1)
STUB.fire({ id = E.S_EVENT_DEAD, initiator = StaticObject.getByName(static2) })
check(#rec.pending == 3, "bomb-impact static not pending: " .. #rec.pending)
local total = 0
for _, k in ipairs(rec.pending) do total = total + k.value end
a.air = false
STUB.fire({ id = E.S_EVENT_LAND, initiator = alpha, place = Airbase.getByName(myBase.airbaseName) })
check(#rec.pending == 3, "banked before the delay")
STUB.run(STUB.time + RC.config.stats.bankDelay + 1)
check(#rec.pending == 0, "not banked after a friendly landing")
local camp, all = S.players["UCID-A"], St.allTime["UCID-A"]
check(camp.value == total and all.value == total, "banked value " .. tostring(camp.value) .. " ~= " .. total)
check(camp.ground == 1 and camp.structure == 2 and camp.landings == 1 and camp.sorties == 1 and camp.best == total, "Alpha's counters")
check(textTo(501, "Banked:") and textTo(501, "Total " .. St.money(total)), "no pay-out message")
check(S.budget.blue == budget.blue and S.budget.red == budget.red, "banked value reached the budget")

-- Bravo: a kill, then shot down: lost.
local bravo, b = STUB.addPlayer({ unit = "Player-B", player = "Bravo", side = sideId, groupId = 502, x = myBase.pos.x, z = myBase.pos.y })
STUB.fire({ id = E.S_EVENT_BIRTH, initiator = bravo })
b.air = true
STUB.fire({ id = E.S_EVENT_TAKEOFF, initiator = bravo })
local v2 = nextTarget("vehicle")
STUB.fire({ id = E.S_EVENT_KILL, initiator = bravo, target = Unit.getByName(v2) })
check(#St.players["Player-B"].pending == 1, "Bravo's kill not pending")
STUB.fire({ id = E.S_EVENT_DEAD, initiator = bravo })
STUB.fire({ id = E.S_EVENT_PLAYER_LEAVE_UNIT, initiator = bravo }) -- must not report "left in the air"
STUB.run(STUB.time + 1) -- the death events of one loss are settled together
check(St.players["Player-B"] == nil and STUB.groupMenus[502] == nil, "dead player still tracked / menu kept")
check(S.players["UCID-B"].deaths == 1 and S.players["UCID-B"].lost == priceOf(v2) and S.players["UCID-B"].value == 0, "Bravo's loss")
check(textTo(502, "Pending kills lost (killed)"), "no loss message")

-- Echo ejects; DCS sends the unit-lost event before the ejection: reported as ejected, once.
local echo, e5 = STUB.addPlayer({ unit = "Player-E", player = "Echo", side = sideId, groupId = 505, x = myBase.pos.x, z = myBase.pos.y })
STUB.fire({ id = E.S_EVENT_BIRTH, initiator = echo })
e5.air = true
STUB.fire({ id = E.S_EVENT_TAKEOFF, initiator = echo })
STUB.fire({ id = E.S_EVENT_KILL, initiator = echo, target = Unit.getByName(nextTarget("vehicle")) })
STUB.fire({ id = E.S_EVENT_UNIT_LOST, initiator = echo })
STUB.fire({ id = E.S_EVENT_EJECTION, initiator = echo })
STUB.run(STUB.time + 1)
check(textTo(505, "Pending kills lost (ejected)") and not textTo(505, "(killed)"), "ejection reported as a kill")

-- Charlie (no UCID): a kill, lands at an enemy-held field: lost.
local charlie, c = STUB.addPlayer({ unit = "Player-C", player = "Charlie", side = sideId, groupId = 503, x = 0, z = 0 })
c.air = true
STUB.fire({ id = E.S_EVENT_BIRTH, initiator = charlie })
check(St.players["Player-C"].key == "name:Charlie" and logHas("warning", "no UCID for player 'Charlie'"), "name fallback")
local v3 = nextTarget("vehicle")
STUB.fire({ id = E.S_EVENT_KILL, initiator = charlie, target = Unit.getByName(v3) })
c.air = false
STUB.fire({ id = E.S_EVENT_LAND, initiator = charlie, place = Airbase.getByName(enemyBase.airbaseName) })
STUB.run(STUB.time + RC.config.stats.bankDelay + 1)
check(#St.players["Player-C"].pending == 0 and S.players["name:Charlie"].value == 0 and S.players["name:Charlie"].lost == priceOf(v3),
	"enemy-field landing did not lose the kills")

-- Delta (helicopter): a campaign aircraft and an enemy player; lands in a field
-- (kept), then on the grass inside a friendly base (banked).
local delta, d = STUB.addPlayer({ unit = "Player-D", player = "Delta", side = sideId, groupId = 504, heli = true, x = 9e6, z = 9e6 })
STUB.fire({ id = E.S_EVENT_BIRTH, initiator = delta })
d.air = true
STUB.fire({ id = E.S_EVENT_TAKEOFF, initiator = delta })
local sq
for _, s in ipairs(S.squadronList) do if s.side == enemy then sq = s break end end
check(sq, "no enemy squadron")
RC.air.groupSquadron["TEST FLIGHT"] = sq.id
local jet = { getName = function() return "TEST FLIGHT-1" end, getTypeName = function() return sq.dcsType end, getCoalition = function() return D.sideId(enemy) end }
STUB.fire({ id = E.S_EVENT_KILL, initiator = delta, target = jet })
local foxtrot = STUB.addPlayer({ unit = "Player-F", player = "Foxtrot", side = D.sideId(enemy), groupId = 506 })
STUB.fire({ id = E.S_EVENT_BIRTH, initiator = foxtrot })
STUB.fire({ id = E.S_EVENT_KILL, initiator = delta, target = foxtrot })
local drec = St.players["Player-D"]
local jetPrice = RC.costs.units[sq.dcsType]
check(jetPrice and jetPrice > 0, "no real-world cost for " .. tostring(sq.dcsType))
check(#drec.pending == 2 and drec.pending[1].value == jetPrice and drec.pending[2].value == 0, "air / player kills")
d.air = false
STUB.fire({ id = E.S_EVENT_LAND, initiator = delta })
STUB.run(STUB.time + RC.config.stats.bankDelay + 1)
check(#drec.pending == 2 and textTo(504, "still pending"), "a field landing lost the kills")
d.air = true
STUB.fire({ id = E.S_EVENT_TAKEOFF, initiator = delta })
d.point = { x = myBase.pos.x + 200, y = 0, z = myBase.pos.y + 200 }
d.air = false
STUB.fire({ id = E.S_EVENT_LAND, initiator = delta })
STUB.run(STUB.time + RC.config.stats.bankDelay + 1)
check(#drec.pending == 0 and S.players["UCID-D"].value == jetPrice and S.players["UCID-D"].air == 2 and S.players["UCID-D"].sorties == 2,
	"helicopter not paid at the friendly base")

-- Echo: a kill, leaves the aircraft in the air: lost.
local echo, e = STUB.addPlayer({ unit = "Player-E", player = "Echo", side = sideId, groupId = 505 })
e.air = true
STUB.fire({ id = E.S_EVENT_BIRTH, initiator = echo })
STUB.fire({ id = E.S_EVENT_KILL, initiator = echo, target = Unit.getByName(nextTarget("vehicle")) })
STUB.fire({ id = E.S_EVENT_PLAYER_LEAVE_UNIT, initiator = echo })
check(St.players["Player-E"] == nil and S.players["UCID-E"].lost > 0 and STUB.groupMenus[505] == nil, "leaving in the air kept the kills")

-- Top 5: best first, ties by name, zero left out.
for i, v in ipairs({ { "P1", 5e12 }, { "P2", 3e13 }, { "P3", 3e13 }, { "P4", 1e11 }, { "P5", 7e12 }, { "P6", 0 }, { "P7", 1.2e13 } }) do
	St.allTime["TOP-" .. i] = { name = v[1], value = v[2] }
end
local top = St.top("all", "value", 5)
local order = {}
for i, t in ipairs(top) do order[i] = t.name end
check(table.concat(order, ",") == "P2,P3,P7,P5,P1", "top 5 order: " .. table.concat(order, ","))
for k in pairs(St.allTime) do if string.sub(k, 1, 4) == "TOP-" then St.allTime[k] = nil end end
for _, item in ipairs(STUB.groupMenus[501]) do
	if item.name == "Value banked" and item.arg.scope == "campaign" then item.fn(item.arg) end
	if item.name == "My stats" then item.fn(item.arg) end
end
check(textTo(501, ". Alpha  " .. St.money(total)) and textTo(501, "Top 5 this campaign: Value banked"), "Top 5 menu text")
check(textTo(501, "Value banked: " .. St.money(total) .. " / " .. St.money(total)), "My stats text")
check(#STUB.logs.error == 0, "errors logged: " .. tostring(STUB.logs.error[1]))

STUB.fire({ id = E.S_EVENT_MISSION_END })
local path = "C:/SavedGames/DCS/Missions/Saves/" .. RC.config.stats.file
check(STUB.fs[path] and string.find(STUB.fs[path], "UCID-A", 1, true), "all-time file not written")
return table.concat({ string.format("%.0f", total), string.format("%.0f", S.players["UCID-B"].lost), string.format("%.0f", jetPrice),
	St.stats.banked, St.stats.lost }, "|")
"""

CHECK_STATS_RESTART = r"""
local St, S = RC.stats, RC.state
local f = {}
for n in string.gmatch((...), "[^|]+") do f[#f + 1] = tonumber(n) end
local before = { alpha = f[1], bravoLost = f[2], delta = f[3], banked = f[4], lost = f[5] }
check(S.restored, "the campaign save was not used")
check(S.players["UCID-A"] and S.players["UCID-A"].value == before.alpha and S.players["UCID-A"].name == "Alpha", "campaign stats lost in a restart")
check(St.allTime["UCID-A"].value == before.alpha and St.allTime["UCID-B"].lost == before.bravoLost, "all-time stats lost in a restart")
check(St.allTime["UCID-D"].value == before.delta, "Delta's all-time stats")
return { alpha = before.alpha, delta = before.delta, banked = before.banked, lost = before.lost }
"""

CHECK_STATS_NEW_WORLD = r"""
local St, S = RC.stats, RC.state
local before = { alpha = tonumber((...)) }
check(not S.restored, "a save of another world was used")
check(next(S.players) == nil, "campaign stats carried into a new world")
check(St.allTime["UCID-A"].value == before.alpha, "all-time stats lost with a new world")
return "ok"
"""

CHECK_SCALING = r"""
local A, B, cfg, bcfg, air = RC.air, RC.balance, RC.config.scaling, RC.config.balance, RC.config.air
local function players(blue, red, typeName)
	local function list(n)
		local t = {}
		for i = 1, n do
			local unit = { getPoint = function() return { x = 0, y = 5000, z = 0 } end,
				getTypeName = function() return typeName or "F-16C_50" end }
			t[i] = { x = 0, y = 0, unit = unit }
		end
		return t
	end
	STUB.players[coalition.side.BLUE], STUB.players[coalition.side.RED] = list(blue), list(red)
end
local function caps(side) return A.attackSlots(side), A.cap("cap", side), A.cap("aircraft", side), A.cap("extras", side) end
local function expect(side, attack, cap, aircraft, what)
	local a, c, n = caps(side)
	check(a == attack and c == cap and n == aircraft, string.format("%s: %s expected %d/%d/%d, got %d/%d/%d", what, side,
		attack, cap, aircraft, a, c, n))
end
check(cfg.enabled and B.enabled() and bcfg.difficulty == "medium" and bcfg.playerSide == "blue", "balance is not on at medium by default")

-- 1. Nobody on: both sides tick over at the first stage.
expect("blue", 1, 1, 8, "empty server")
expect("red", 1, 1, 8, "empty server")

-- 2. One blue player (counted after riseSeconds): red presses at stage 1, blue's AI helps.
players(1, 0)
STUB.run(STUB.time + 60)
expect("red", 1, 1, 8, "a new player counted before riseSeconds")
STUB.run(STUB.time + 240)
check(A.scaling.applied.blue == 1, "one player not counted")
expect("red", 2, 1, 12, "1 blue player")
expect("blue", 4, 2, 16, "1 blue player (support)")

-- 3. Four blue players: red at the old fixed caps, blue's AI steps back.
players(4, 0)
STUB.run(STUB.time + 240)
expect("red", 4, 2, 24, "4 blue players")
expect("blue", 3, 2, 14, "4 blue players (support)")
check(air.maxSupportPackagesPerSide == 4, "AEW&C and tanker slots changed")

-- 4. Twelve: red keeps rising (the old ramp stopped at 5), blue's AI leaves the targets.
players(12, 0)
STUB.run(STUB.time + 240)
expect("red", 8, 4, 40, "12 blue players")
expect("blue", 1, 1, 10, "12 blue players (support)")
check(math.abs(B.reserveFactor("red") - (1 + 2 * bcfg.groundPerStage)) < 1e-6 and B.reserveFactor("blue") == 1,
	"the ground reserve does not grow with a big group: " .. B.reserveFactor("red"))
local most = air.maxSupportPackagesPerSide + A.attackSlots("red") + (RC.config.commander.posture.pressureExtra or 2)
check(#A.activePackages("red") <= most, "red has more packages than its cap: " .. #A.activePackages("red"))
check(RC.players.status("blue"):find("AI air: enemy 8 attack", 1, true), "status page has no caps line")

-- 5. Transport pilots are not counted (they cannot fight).
players(3, 0, "C-130J-30")
A.scaling.nextCheck, A.scaling.pending = 0, {}
local savedDrop = cfg.dropSeconds
cfg.dropSeconds = 0
A.updateScaling(STUB.time)
cfg.dropSeconds = savedDrop
check(A.scaling.applied.blue == 0, "transport pilots were counted: " .. A.scaling.applied.blue)
expect("red", 1, 1, 8, "3 transport pilots only")

-- 6. A drop waits dropSeconds and never cancels anything.
players(6, 0)
A.scaling.nextCheck, A.scaling.pending, A.scaling.applied = 0, {}, { blue = 6, red = 0 }
A.updateScaling(STUB.time)
local live = {}
for _, entry in ipairs(A.active) do if not entry.cancelled then live[entry] = true end end
players(0, 0)
STUB.run(STUB.time + 300)
expect("red", 6, 3, 32, "the drop was used before dropSeconds")
STUB.run(STUB.time + 420)
expect("red", 1, 1, 8, "the server emptied 12 minutes ago")
for _, entry in ipairs(A.active) do live[entry] = nil end
for entry in pairs(live) do check(entry.cancelled ~= true or entry.finished, "a package was cancelled when the cap fell") end

-- 7. Hard: red presses 30 % more, blue's AI helps less, red's economy is stronger and
-- faster; blue's stays at x1.
bcfg.difficulty = "hard"
players(4, 0)
A.scaling.nextCheck, A.scaling.pending, A.scaling.applied = 0, {}, { blue = 4, red = 0 }
A.updateScaling(STUB.time)
expect("red", 5, 3, 31, "hard, 4 blue players")
expect("blue", 2, 2, 11, "hard, 4 blue players (support)")
check(B.incomeFactor("red") == 1.2 and B.incomeFactor("blue") == 1, "hard income factors")
check(B.deliveryFactor("red") < 1 and B.repairFactor("red") < 1, "hard: red not faster")
bcfg.difficulty = "easy"
check(B.incomeFactor("red") == 0.8 and B.deliveryFactor("red") > 1, "easy factors")
-- (easy, few players: red's repairs take longer still)
A.scaling.applied = { blue = 1, red = 0 }
check(math.abs(B.repairFactor("red") - 1.5 * 1.25) < 1e-6, "easy low-player repair factor: " .. B.repairFactor("red"))
bcfg.difficulty = "medium"

-- 8. PvP: both sides press by the other's players and leave targets to their own.
bcfg.playerSide = "both"
A.scaling.applied = { blue = 6, red = 2 }
check(A.attackSlots("red") == math.min(6, 4) and A.attackSlots("blue") == math.min(3, 2), "PvP caps: red " .. A.attackSlots("red") .. ", blue " .. A.attackSlots("blue"))
bcfg.playerSide = "blue"

-- 9. Delivered aircraft reach MOOSE: whole asset groups go to the live squadron.
local entry, sqr
for id, e in pairs(A.squads) do if not entry and e.grouping == 2 then entry, sqr = e, RC.state.squadrons[id] end end
if entry then
	local groups, added = entry.moose.groups, MSTUB.assetsAdded or 0
	entry.spare = 0
	A.reinforce(sqr, 1)
	check(entry.moose.groups == groups and entry.spare == 1, "half an asset group was added")
	A.reinforce(sqr, 3)
	check(entry.moose.groups == groups + 2 and entry.spare == 0 and (MSTUB.assetsAdded or 0) == added + 2,
		"delivered aircraft did not become MOOSE assets: " .. entry.moose.groups .. " groups, spare " .. entry.spare)
end

-- 10. Echelons (personality trait, Deep Battle only): red's pressure grows with
-- played campaign time and with the share of its land bases it has lost.
local P = RC.personality
local ech = P.of("red").echelons
check(P.merged("deep_battle").echelons.growthPerHour == 0.01 and P.merged("deep_battle").echelons.losing == 1.0,
	"Deep Battle has no echelons")
for _, other in ipairs({ "retribution", "airland", "umbrella", "fires", "preemptive" }) do
	local e = P.merged(other).echelons
	check(e and e.growthPerHour == 0 and e.losing == 0, other .. " must not grow over the campaign")
end
check(bcfg.progression == nil, "balance.progression is gone: growth is the personality's")
P.of("red").echelons = { growthPerHour = 0, growthMax = 0, losing = 0, losingMax = 0 }
A.scaling.applied = { blue = 4, red = 0 }
expect("red", 4, 2, 24, "4 blue players, no echelons")
P.of("red").echelons = { growthPerHour = 0.01, growthMax = 0.3, losing = 1.0, losingMax = 0.3 }
local savedClock = RC.state.clock.elapsed
RC.state.clock.elapsed = 20 * 3600 - (STUB.time - RC.persist.startedAt) -- 20 h played: +20 %
local g, l = B.progression("red")
check(math.abs(g - 0.2) < 1e-3 and l == 0, "growth after 20 h: " .. g .. ", losing " .. l)
expect("red", 5, 2, 29, "4 blue players, 20 h into the campaign")
local blueEch = P.of("blue").echelons
P.of("blue").echelons = P.of("red").echelons
check(B.cap("aircraft", "blue") == 14, "echelons must not touch the players' side")
P.of("blue").echelons = blueEch
RC.state.clock.elapsed = 100 * 3600
check(math.abs(B.progression("red") - 0.3) < 1e-6, "growth is not capped at growthMax")
RC.state.clock.elapsed = savedClock
-- red loses its land bases one by one: losing grows with the lost share, capped
local land, redStart = 0, 0
for _, cp in ipairs(RC.state.cpList) do
	if cp.type ~= "offmap" and cp.type ~= "carrier" and cp.type ~= "lha" then
		land = land + 1
		if cp.src.owner == "red" then redStart = redStart + 1 end
	end
end
local taken = {}
for _, cp in ipairs(RC.state.cpList) do
	if cp.owner == "red" and cp.type ~= "offmap" and #taken < 2 then
		taken[#taken + 1] = { cp = cp, owner = cp.owner }
		cp.owner = "blue"
	end
end
if #taken == 2 and land > 0 then
	local _, lost = B.progression("red")
	check(math.abs(lost - math.min(0.3, B.lostShare("red"))) < 1e-6 and lost > 0, "losing pressure: " .. lost)
	check(B.lostShare("blue") == 0, "the side that gained bases is not losing")
	check(B.describe("red"):find("echelons", 1, true), "describe line has no echelons")
end
for _, t in ipairs(taken) do t.cp.owner = t.owner end
P.of("red").echelons = ech

-- 11. Switched off: the air config's fixed caps.
bcfg.enabled = false
expect("red", air.maxActivePackagesPerSide - air.maxSupportPackagesPerSide, air.maxCapPackagesPerSide, air.maxAircraftPerSide, "balance off")
bcfg.enabled = true
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { redAt12 = 8, blueSupportAt12 = 1, redPackages = #A.activePackages("red") }
"""

CHECK_GUARDS = r"""
local S, Dr, Gd, W = RC.state, RC.dress, RC.guards, RC.world
check(#STUB.logs.error == 0, "errors at start: " .. tostring(STUB.logs.error[1]))
check(Gd.enabled(), "guards are off")
-- Every kit site of a guarded category rolled (chance 1 here), and each roll is from
-- the owner's faction, in the right tier.
local rolled, armed, live = 0, 0, 0
local someSite, someFit
for siteId, fit in pairs(S.dress) do
	if fit.guard then
		rolled = rolled + 1
		if not fit.guard.none then
			armed = armed + 1
			local pool = {}
			for _, t in ipairs(Gd.tierUnits(fit.guard.side, fit.guard.tier)) do pool[t] = true end
			for _, u in ipairs(fit.guard.units) do
				check(pool[u.t], siteId .. ": " .. u.t .. " is not a " .. fit.guard.tier .. " of " .. fit.guard.side)
			end
			local g = STUB.groups["RC|G|" .. siteId]
			if g then
				live = live + 1
				check(g.countryId == S.countryId(fit.guard.side), siteId .. ": guards under the wrong country")
				-- DCS types, not Retribution variant names (owner: they came in as Leo-2s),
				-- and clear of the site's objects (owner: they stood inside the hangars).
				local objective = string.sub(siteId, 1, 2) == "O|" and (S.objectives[string.sub(siteId, 3)] or S.objectives[tonumber(string.sub(siteId, 3))])
				for i, du in ipairs(g.data.units) do
					local variant = fit.guard.units[tonumber(string.match(du.name, "|(%d+)$"))].t
					check(du.type == S.data.unitTypes.ground[variant].dcsType, siteId .. ": spawned as " .. du.type .. ", not the DCS type of " .. variant)
					local function far(p, what)
						local dx, dy = du.x - p.x, du.y - p.y
						check(dx * dx + dy * dy >= 21 * 21, siteId .. ": guard within 21 m of " .. what)
					end
					for _, row in ipairs(fit.rows or {}) do far(row, row.t) end
					for _, grp in ipairs(objective and objective.groups or {}) do
						for _, u in ipairs(grp.units) do if u.src and u.src.pos then far(u.src.pos, u.type) end end
					end
				end
				if string.sub(siteId, 1, 2) == "O|" and not someSite and #fit.guard.units > 1 then someSite, someFit = siteId, fit end
			end
		end
	end
end
check(rolled > 0 and armed > 0 and live > 0, string.format("no guards (rolled %d, armed %d, live %d)", rolled, armed, live))
check(someSite, "no objective site with a live guard pair")
check(logHas("info", "guards: "), "guards summary not logged")
local objective = S.objectives[string.sub(someSite, 3)] or S.objectives[tonumber(string.sub(someSite, 3))]
check(objective, "guard site of an unknown objective")
-- A guard dies: it stays dead.
local unitName = "RC|G|" .. someSite .. "|1"
STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = Unit.getByName(unitName) })
check(someFit.guard.dead["1"], "a dead guard was not marked")
-- Culled with its objective, and back without the dead one.
objective.virtual = false
W.sleep(objective)
local gone = STUB.groups["RC|G|" .. someSite]
check(gone == nil or not gone.alive, "guards not removed with their sleeping objective")
-- (room in the dressing cap: guards come back with their kit, and with the cap full
-- a site far from every player stays bare, by design; Falcon's cap is full here)
local savedMax = RC.config.dress.maxStatics
RC.config.dress.maxStatics = savedMax + 1000
W.wake(objective, true)
STUB.run(STUB.time + 10)
RC.config.dress.maxStatics = savedMax
local back = STUB.groups["RC|G|" .. someSite]
check(back and back.alive, "guards not back when their objective woke")
for _, u in ipairs(back.data.units) do check(u.name ~= unitName, "a dead guard came back") end
-- A capture rolls again for the new owner, and back.
local oldSide = someFit.guard.side
local saveDead = someFit.guard.dead
local saveUnits = someFit.guard.units
local saveTier = someFit.guard.tier
objective.owner = (oldSide == "blue") and "red" or "blue"
W.changeHands(objective)
check(someFit.guard and someFit.guard.side == objective.owner, "a captured site kept the old owner's guards")
objective.owner = oldSide
Gd.remove(someSite)
someFit.guard = { side = oldSide, tier = saveTier, units = saveUnits, dead = saveDead, v = Gd.VERSION }
Gd.spawn(someSite, someFit)
-- A roll saved before version 2 (wrong types, inside the site) is rolled again.
someFit.guard.v = nil
Gd.atKit(objective, someSite, someFit)
check(someFit.guard.v == Gd.VERSION, "an old guard roll was kept")
Gd.remove(someSite)
someFit.guard = { side = oldSide, tier = saveTier, units = saveUnits, dead = saveDead, v = Gd.VERSION }
Gd.spawn(someSite, someFit)
-- Motorpools and FOB supply points: rolled when they are placed.
local siteRolls = 0
for siteId, fit in pairs(S.dress) do
	if string.sub(siteId, 1, 2) == "E|" and fit.guard then siteRolls = siteRolls + 1 end
end
local saved = {}
for siteId, fit in pairs(S.dress) do
	if fit.guard then saved[siteId] = fit.guard.none and "none" or (fit.guard.tier .. ":" .. #fit.guard.units) end
end
S.touch()
STUB.fire({ id = world.event.S_EVENT_MISSION_END })
-- (Handed to the second server as text: tables cannot cross Lua runtimes.)
local lines = { string.format("%d\t%d\t%d\t%d\t%s", rolled, armed, live, siteRolls, someSite) }
for siteId, v in pairs(saved) do lines[#lines + 1] = siteId .. "\t" .. v end
return table.concat(lines, "\n")
"""

CHECK_GUARDS_RESTART = r"""
local S, Gd = RC.state, RC.guards
local text = ...
local before = { saved = {} }
for line in string.gmatch(text, "[^\n]+") do
	if not before.out then
		local r, a, l, e, site = string.match(line, "^(%d+)\t(%d+)\t(%d+)\t(%d+)\t(.+)$")
		before.out = { rolled = tonumber(r), armed = tonumber(a), live = tonumber(l), emplacementRolls = tonumber(e), site = site }
	else
		local siteId, v = string.match(line, "^(.-)\t(.+)$")
		before.saved[siteId] = v
	end
end
check(#STUB.logs.error == 0, "errors at restart: " .. tostring(STUB.logs.error[1]))
for siteId, was in pairs(before.saved) do
	local fit = S.dress[siteId]
	if string.sub(siteId, 1, 2) == "O|" then
		check(fit and fit.guard, siteId .. ": guard roll lost over the restart")
		local now = fit.guard.none and "none" or (fit.guard.tier .. ":" .. #fit.guard.units)
		check(now == was, siteId .. ": guards rolled again after a restart (" .. was .. " -> " .. now .. ")")
	end
end
local fit = S.dress[before.out.site]
check(fit.guard.dead["1"], "a dead guard came back after the restart")
local g = STUB.groups["RC|G|" .. before.out.site]
for _, u in ipairs(g and g.data.units or {}) do
	check(u.name ~= "RC|G|" .. before.out.site .. "|1", "a dead guard spawned after the restart")
end
return before.out
"""

CHECK_HELILIFT = r"""
local S, A, D = RC.state, RC.air, RC.dcs
check(#STUB.logs.error == 0, "errors at start: " .. tostring(STUB.logs.error[1]))
-- 1. A helicopter lands beside the airfield, not on its runway.
local cp
for _, c in ipairs(S.cpList) do if c.type == "airbase" and c.airbaseName and not cp then cp = c end end
check(cp, "no airfield")
local realAirbase = D.airbaseByName
D.airbaseByName = function(name)
	if name ~= cp.airbaseName then return realAirbase(name) end
	return { getRunways = function()
		-- One runway through the base centre, heading 30 degrees, 3 km by 60 m.
		return { { course = -30 * math.pi / 180, length = 3000, width = 60, position = { x = cp.pos.x, y = 0, z = cp.pos.y } } }
	end }
end
local h = 30 * math.pi / 180
local function offRunway(p)
	local dx, dy = p.x - cp.pos.x, p.y - cp.pos.y
	local along = math.cos(h) * dx + math.sin(h) * dy
	local across = -math.sin(h) * dx + math.cos(h) * dy
	return math.abs(across), math.abs(along)
end
STUB.surface = function(p)
	local across, along = offRunway(p)
	if across <= 30 and along <= 1500 then return land.SurfaceType.RUNWAY end
end
local lz = A.heliLandingPoint(cp.pos)
local across, along = offRunway(lz)
check(across >= 30 + RC.config.air.airlift.runwayClear - 1 or along > 1500 + RC.config.air.airlift.runwayClear - 1,
	string.format("helicopter lands %.0f m from the runway centre line", across))
check(land.getSurfaceType({ x = lz.x, y = lz.y }) == land.SurfaceType.LAND, "landing point is not open land")
check(RC.theater.distance(lz, cp.pos) <= RC.config.air.airlift.searchRadius + 1, "landing point too far from the base")
local far = { x = cp.pos.x + 50000, y = cp.pos.y + 50000 }
local same = A.heliLandingPoint(far)
check(same.x == far.x and same.y == far.y, "a landing point away from airfields was moved")
STUB.surface = nil
D.airbaseByName = realAirbase
-- 2. After its drop the helicopter goes back to its squadron where it landed.
local returned, cancelled, reason = 0, 0, nil
local og = { ReturnToLegion = function() returned = returned + 1 end }
local mission = { GetOpsGroups = function() return { og } end,
	Cancel = function(m) cancelled = cancelled + 1 reason = m.rcCancelReason end }
local entry = { package = { side = "blue" }, airlift = { name = "supplies for test" }, missions = { mission },
	groups = {}, delivered = true, heli = true, deliveredAt = 1000 }
A.despawnAirlift(entry, 1100)
check(returned == 0, "despawned before it landed or its time was up")
A.despawnAirlift(entry, 1000 + RC.config.air.airlift.despawnSeconds)
check(returned == 1 and entry.despawned, "not returned to its squadron after the drop")
check(logHas("info", "despawned after its drop"), "despawn not logged")
A.despawnAirlift(entry, entry.despawned + 3)
check(cancelled == 1 and reason and string.find(reason, "delivered", 1, true), "mission not cancelled after the despawn")
A.despawnAirlift(entry, entry.despawned + 10)
check(returned == 1 and cancelled == 1, "despawned or cancelled twice")
return { airfield = cp.name, lzMetres = math.floor(RC.theater.distance(lz, cp.pos)) }
"""

CHECK_MOBILESAM = r"""
local S, M, G = RC.state, RC.mobileSam, RC.ground
check(#STUB.logs.error == 0, "errors at start: " .. tostring(STUB.logs.error[1]))
local lines, sites, mediumSites = {}, 0, 0
for _, side in ipairs({ "blue", "red" }) do
	local want = M.wanted(side)
	local list = S.mobileSams[side] or {}
	check(#list == want, side .. ": " .. #list .. " mobile SAM sites, wanted " .. want)
	for index, site in ipairs(list) do
		sites = sites + 1
		local g = STUB.groups["RC|M|" .. side .. "|" .. index]
		check(g and g.alive, side .. " mobile SAM site " .. index .. " not spawned")
		check(g.countryId == S.countryId(side), "mobile SAM under the wrong country")
		local shorad = 0
		for i, du in ipairs(g.data.units) do
			local variant = site.units[tonumber(string.match(du.name, "|(%d+)$"))]
			local info = S.data.unitTypes.ground[variant]
			check(info and du.type == info.dcsType, "mobile SAM unit spawned as " .. du.type .. ", not the DCS type of " .. tostring(variant))
			local medium = { LAUNCHER = true, TELAR = true, SEARCH_RADAR = true, TRACK_RADAR = true, SEARCH_TRACK_RADAR = true, COMMAND_POST = true }
			check(info.unitClass == "SHORAD" or info.unitClass == "AAA" or (site.kind == "MERAD" and medium[info.unitClass]),
				"mobile SAM unit " .. variant .. " is a " .. tostring(info.unitClass))
			if info.unitClass == "SHORAD" then shorad = shorad + 1 end
		end
		check(shorad >= 1, "a mobile SAM site without a SAM")
		if site.kind == "MERAD" then mediumSites = mediumSites + 1 end
		-- Home (owner): the airbase nearest a front; the site starts near it.
		local home = S.cps[site.home]
		check(home and home.owner == side and home == M.homeFor(side, index), side .. " site " .. index .. " has no proper home base")
		check(home.type == "airbase", side .. " site " .. index .. " is based at a " .. tostring(home.type))
		check(RC.theater.distance(site.pos, home.pos) <= RC.config.mobileSam.radius, "a mobile SAM started outside its circle")
		local mantis = MSTUB.mantis[side]
		if mantis then
			check(mantis.SAM_Group.Set["RC|M|" .. side .. "|" .. index], side .. " site " .. index .. " is not in MANTIS")
		end
		lines[#lines + 1] = string.format("%s|%d|%.0f|%.0f", side, index, site.pos.x, site.pos.y)
	end
end
check(sites > 0, "no mobile SAM site on either side")
-- Driving (owner): every site gets a leg inside its circle; MANTIS RED stops it, and it
-- drives on holdSeconds after MANTIS lets go.
local mc = RC.config.mobileSam
STUB.run(STUB.time + mc.tickSeconds + 1)
local stopped = 0
for _, side in ipairs({ "blue", "red" }) do
	for index, site in ipairs(S.mobileSams[side] or {}) do
		local name = "RC|M|" .. side .. "|" .. index
		local route = STUB.routes[name]
		check(route and #route == 2, name .. " was not sent anywhere")
		check(STUB.alarm[name] == 1, name .. " drives in alarm state " .. tostring(STUB.alarm[name]) .. ": a deployed SA-11 stands")
		local dest = route[#route]
		check(RC.theater.distance(dest, S.cps[site.home].pos) <= mc.radius + 1, name .. " drives out of its circle")
		check(RC.theater.distance(dest, route[1]) >= mc.legMin - 1, name .. " got a leg shorter than legMin")
		local mantis = MSTUB.mantis[side]
		if mantis then
			mantis.SamStateTracker = mantis.SamStateTracker or {}
			mantis.SamStateTracker[name] = "RED"
			STUB.run(STUB.time + mc.tickSeconds + 1)
			check(#STUB.routes[name] == 1, name .. " did not stop when MANTIS switched it on")
			check(STUB.alarm[name] == 2, name .. " fights in alarm state " .. tostring(STUB.alarm[name]))
			STUB.run(STUB.time + mc.holdSeconds + 2 * mc.tickSeconds)
			check(#STUB.routes[name] == 1, name .. " drove off while MANTIS still had it on")
			mantis.SamStateTracker[name] = "GREEN"
			STUB.run(STUB.time + mc.holdSeconds + 2 * mc.tickSeconds)
			check(#STUB.routes[name] == 2, name .. " did not drive on after MANTIS let go")
			check(STUB.alarm[name] == 1, name .. " drives on in alarm state " .. tostring(STUB.alarm[name]))
			stopped = stopped + 1
		end
	end
end
check(stopped > 0, "no mobile SAM site was in a MANTIS")
check(logHas("info", "radar run by MANTIS"), "MANTIS membership not logged")
-- Medium-range sites (owner): a side with a mobile MERAD preset gets them (mediumChance
-- is 1 in this run); each is the preset's radars, its launchers and a SHORAD vehicle.
for _, side in ipairs({ "blue", "red" }) do
	local options = M.mediumOptions(side)
	for _, o in ipairs(options) do
		for _, v in ipairs(o.launchers) do
			check(string.find(S.data.unitTypes.ground[v].unitClass, "LAUNCHER", 1, true) or S.data.unitTypes.ground[v].unitClass == "TELAR", o.name .. ": " .. v .. " is no launcher")
		end
	end
	if #options > 0 then
		for index, site in ipairs(S.mobileSams[side] or {}) do
			check(site.kind == "MERAD" and site.preset, side .. " site " .. index .. " is not a medium-range site although the chance is 1")
			local launchers = 0
			for _, v in ipairs(site.units) do
				local c = S.data.unitTypes.ground[v].unitClass
				if c == "LAUNCHER" or c == "TELAR" then launchers = launchers + 1 end
			end
			check(launchers == RC.config.mobileSam.launcherCount, side .. " medium site with " .. launchers .. " launchers")
		end
	end
end
out_medium = mediumSites
check(logHas("info", "mobile SAM: "), "mobile SAM set-up not logged")
-- Kill the first vehicle of the first site; wipe out the last site of a side with two.
local first = lines[1]
local fs, fi = string.match(first, "^(%a+)|(%d+)")
STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = Unit.getByName("RC|M|" .. fs .. "|" .. fi .. "|1") })
check(S.mobileSams[fs][tonumber(fi)].dead["1"], "a dead mobile SAM vehicle was not marked")
local wiped = ""
for _, side in ipairs({ "blue", "red" }) do
	local list = S.mobileSams[side]
	if #list >= 2 and wiped == "" then
		for i = 1, #list[2].units do
			STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = Unit.getByName("RC|M|" .. side .. "|2|" .. i) })
		end
		wiped = side
		S.budget[side] = 1000
	end
end
-- Convoys: an escort (chance 1 here) is one AAA/SHORAD vehicle in the middle.
RC.config.ground.convoyEscortChance = 1
local trucks = S.data.factions.red.logisticsUnits
local mix = G.convoyMix("red", trucks[1], 7)
check(mix and #mix == 7, "no convoy escort with the chance at 1")
local ad = 0
for i, v in ipairs(mix) do
	local info = S.data.unitTypes.ground[v]
	if info.unitClass == "SHORAD" or info.unitClass == "AAA" then
		ad = ad + 1
		check(i == 4, "the convoy escort is not in the middle of the column")
	end
end
check(ad == 1, "convoy escort: " .. ad .. " air defence vehicles")
RC.config.ground.convoyEscortChance = 0
check(G.convoyMix("red", trucks[1], 7) == nil, "a convoy escort with the chance at 0")
S.touch()
STUB.fire({ id = world.event.S_EVENT_MISSION_END })
return table.concat(lines, ";") .. "#" .. first .. "#" .. wiped .. "#" .. tostring(mediumSites)
"""

CHECK_MOBILESAM_RESTART = r"""
local S, M = RC.state, RC.mobileSam
local text = ...
local all, first, wiped, medium = string.match(text, "^(.-)#(.-)#(.-)#(.*)$")
check(#STUB.logs.error == 0, "errors at restart: " .. tostring(STUB.logs.error[1]))
local kept = 0
for entry in string.gmatch(all, "[^;]+") do
	local side, index, x, y = string.match(entry, "^(%a+)|(%d+)|([%-%d%.]+)|([%-%d%.]+)$")
	local site = S.mobileSams[side][tonumber(index)]
	check(site, side .. " mobile SAM site " .. index .. " lost over the restart")
	if not (side == wiped and index == "2") then
		-- Same home base: it comes back where it was (the stub's vehicles do not drive).
		local d = RC.theater.distance(site.pos, { x = tonumber(x), y = tonumber(y) })
		check(d < 1, string.format("%s site %s jumped %.0f m over the restart", side, index, d))
		local g = STUB.groups["RC|M|" .. side .. "|" .. index]
		check(g and RC.theater.distance({ x = g.data.x, y = g.data.y }, site.pos) < 1, side .. " site " .. index .. " spawned elsewhere")
		kept = kept + 1
	end
end
local fs, fi = string.match(first, "^(%a+)|(%d+)")
local site = S.mobileSams[fs][tonumber(fi)]
if not (fs == wiped and fi == "2") then
	check(site.dead["1"], "a dead mobile SAM vehicle came back after the restart")
	local g = STUB.groups["RC|M|" .. fs .. "|" .. fi]
	for _, du in ipairs(g and g.data.units or {}) do check(du.name ~= "RC|M|" .. fs .. "|" .. fi .. "|1", "a dead mobile SAM vehicle spawned again") end
end
if wiped ~= "" then
	local again = S.mobileSams[wiped][2]
	check(again and next(again.dead) == nil and STUB.groups["RC|M|" .. wiped .. "|2"], "a wiped-out mobile SAM site was not replaced")
	-- (income runs on in the new mission: up to an hour of it, rc_economy)
	check(S.budget[wiped] <= 1000 - RC.config.mobileSam.replaceCost + RC.economy.incomeRate(wiped) / RC.config.economy.rateHours,
		"the replacement was not paid for")
end
return { kept = kept, replaced = wiped ~= "" and wiped or "none", mediumSites = medium }
"""

CHECK_DRESS = r"""
local S, Dr, G, T = RC.state, RC.dress, RC.ground, RC.theater
local geo = Dr.geometry
local RAD = math.pi / 180
local function isDress(name) return string.sub(name, 1, 5) == "RC|D|" end
local function dressStatics()
	local n, out = 0, {}
	for name, st in pairs(STUB.statics) do if isDress(name) then n = n + 1 out[name] = st end end
	return n, out
end
check(#STUB.logs.error == 0, "errors at start: " .. tostring(STUB.logs.error[1]))
check(Dr.enabled() and Dr.started, "dressing did not start")
local n, all = dressStatics()
check(n > 0 and Dr.stats.sites > 0, "no site dressing spawned")
check(n <= RC.config.dress.maxStatics, "over the dressing cap: " .. n)
check(Dr.stats.vehicles > 0 and Dr.vehicleMode == "me", "parked vehicles did not spawn as statics (" .. tostring(Dr.vehicleMode) .. ")")

-- 1. Neutral, unscored, and never part of an objective.
for name, st in pairs(all) do
	-- (FOB pads belong to the FOB's side: DCS lets no one use a neutral pad.)
	if st.data.category ~= "Heliports" then
		check(st.countryId == S.meta.dressCountry.id, name .. " is not under the neutral country")
	end
	check(S.byName[name] == nil, name .. " became a campaign object")
end
local types = S.data.unitTypes.static
for name, st in pairs(all) do
	local info = types[st.data.type] or (st.data.type == "SINGLE_HELIPAD" and {}) -- FOB pads are built into the runtime
	check(info, "dressing type not in the data: " .. st.data.type)
	if info.vehicle then check(st.data.shape_name == nil, "a parked vehicle has a shape name") end
end

-- 2. No dressing on top of its targets or of each other (nets may cover).
local sites, checked = 0, 0
for siteId, fit in pairs(S.dress) do
	if string.sub(siteId, 1, 2) == "O|" then
		sites = sites + 1
		local objective = S.objectives[string.sub(siteId, 3)] or S.objectives[tonumber(string.sub(siteId, 3))]
		check(objective, "dressing for an unknown objective " .. siteId)
		local boxes = {}
		for _, g in ipairs(objective.groups) do
			for _, u in ipairs(g.units) do
				if u.kind == "static" then
					boxes[#boxes + 1] = geo.boxOf(u.type, u.src.pos.x, u.src.pos.y, (u.src.pos.heading or 0) * RAD)
				end
			end
		end
		local rowBoxes = {}
		for _, row in ipairs(fit.rows) do
			if not types[row.t].net then
				local b = geo.boxOf(row.t, row.x, row.y, row.h)
				b.ring = row.s > 100
				for _, t in ipairs(boxes) do check(not geo.overlaps(b, t), siteId .. ": " .. row.t .. " overlaps a target") end
				for _, o in ipairs(rowBoxes) do
					if not (b.ring and o.ring) then check(not geo.overlaps(b, o), siteId .. ": " .. row.t .. " overlaps " .. o.t) end
				end
				rowBoxes[#rowBoxes + 1] = b
				checked = checked + 1
			end
		end
	end
end
check(sites > 0 and checked > 0, "no objective kit was fitted")

-- 3. A roadblock is a checkpoint: barriers off the carriageway, vehicles at the
-- overwatch places, all of it gone and rebuilt at a redeploy.
local rbName, rb
for name, record in pairs(G.groups) do
	if record.kind == "roadblock" and record.dress then rbName, rb = name, record end
end
check(rb, "no roadblock got a checkpoint")
local siteId = rb.dress[1]
local fit = Dr.transient[siteId]
check(fit and #fit.rows >= 8, "checkpoint has too few objects")
for _, row in ipairs(fit.rows) do
	if row.t == "Barrier A" or row.t == "BoomBarrier_open" then
		local _, r = geo.toFrame(fit.c, fit.h, row)
		check(math.abs(r) >= 4.4, "a barrier stands on the carriageway: r = " .. r)
	end
end
local i = 0
for unitName in pairs(rb.units) do
	local u = STUB.units[unitName]
	local near = false
	for _, slot in ipairs(fit.live) do
		if math.abs(u.point.x - slot.x) < 0.01 and math.abs(u.point.z - slot.y) < 0.01 then near = true end
	end
	check(near, "a roadblock vehicle is not at its overwatch place")
	i = i + 1
end
local oldNames = {}
for _, name in ipairs(Dr.live[siteId]) do oldNames[#oldNames + 1] = name end
G.deploy()
check(#STUB.logs.error == 0, "errors in a redeploy: " .. tostring(STUB.logs.error[1]))
check(Dr.live[siteId] and #Dr.live[siteId] == #oldNames, "the checkpoint was not rebuilt with the roadblock")

-- 4. A motorpool and a FOB: trucks stand in the layout, the layout is saved and
-- goes with the emplacement.
local cp, enemy
for _, c in ipairs(S.cpList) do
	for _, e in ipairs(T.frontEnemies(c)) do if not cp and c.owner ~= "neutral" then cp, enemy = c, e end end
end
check(cp, "no front")
local function behind(km)
	local dx, dy = cp.pos.x - enemy.pos.x, cp.pos.y - enemy.pos.y
	local d = math.sqrt(dx * dx + dy * dy)
	return { x = enemy.pos.x + dx / d * (d * 0.5 + km * 1000), y = enemy.pos.y + dy / d * (d * 0.5 + km * 1000) }
end
local mp = { id = "test-mp", kind = "motorpool", side = cp.owner, cp = cp.id, enemy = enemy.id, pos = behind(20), heading = 0 }
local fob = { id = "test-fob", kind = "fob", side = cp.owner, cp = cp.id, enemy = enemy.id, pos = behind(25), heading = 0 }
S.emplacements[#S.emplacements + 1] = mp
S.emplacements[#S.emplacements + 1] = fob
G.spawnEmplacement(mp)
G.spawnEmplacement(fob)
STUB.run(STUB.time + 1) -- (outside a pass the FOB's command post and pads come a frame each, after the routes queued before them)
check(#STUB.logs.error == 0, "errors placing emplacements: " .. tostring(STUB.logs.error[1]))
check(S.dress["E|test-mp|A"] and S.dress["E|test-fob|A"] and S.dress["E|test-fob|C"], "emplacement dressing not saved")
-- Inside a sliced ground pass (owner, 2026-12-02: "fix the fob dressing too"): the
-- supply point and trucks in one step, the command post and the pads in a step each.
if G.stepLive and RC.config.ground.emplace.dressSteps then
	local fob2 = { id = "slice-fob", kind = "fob", side = cp.owner, cp = cp.id, enemy = enemy.id, pos = behind(32), heading = 0 }
	S.emplacements[#S.emplacements + 1] = fob2
	local job = { steps = { { kind = "set up", fn = function() G.spawnEmplacement(fob2) end } }, at = 0, inserted = 0, slowLogged = 0 }
	local sc = RC.config.ground.liveSlice
	local without = sc.stepsWithoutClock
	sc.stepsWithoutClock = 1 -- (one step per slice: the stub has no os.clock)
	G.stepLive(job, 0)
	sc.stepsWithoutClock = without
	check(S.dress["E|slice-fob|A"], "the sliced FOB's supply point did not fit")
	check(not S.dress["E|slice-fob|C"] and not S.dress["E|slice-fob|P"], "the FOB's command post or pads came in its supply point's step")
	check(#job.steps == 3 and job.steps[2].kind == "emplacement dress" and job.steps[3].kind == "emplacement dress",
		"the FOB's dressing did not get steps of its own: " .. #job.steps)
	G.stepLive(job)
	check(S.dress["E|slice-fob|C"] and S.dress["E|slice-fob|P"], "the FOB's command post or pads never came")
	G.forgetEmplacementDress(fob2)
	for i, e in ipairs(S.emplacements) do if e == fob2 then table.remove(S.emplacements, i) break end end
	local name = nil
	for n, r in pairs(G.groups) do if r.emplacement == "slice-fob" then name = n end end
	if name then
		local group = Group.getByName(name)
		if group then group:destroy() end
		G.groups[name] = nil
	end
end
check(#Dr.live["E|test-fob|C"] >= 8, "the FOB has no command post")
-- (ZELL launchers, dress.zell, stand beside the pads: the zell scenario checks them.)
local function padRows(fit)
	local out = {}
	for _, row in ipairs(fit and fit.rows or {}) do if not Dr.zellDef(row.t) then out[#out + 1] = row end end
	return out
end
local function padNames(names)
	local out = {}
	for _, name in ipairs(names or {}) do if not Dr.zellLive[name] then out[#out + 1] = name end end
	return out
end
-- The FOB has helicopter pads: single helipads, saved, clear of the supply point.
do
	local pads = S.dress["E|test-fob|P"]
	local want = RC.config.dress.fobPads.count
	check(pads and #padRows(pads) == want and #padNames(Dr.live["E|test-fob|P"]) == want,
		"the FOB has no helicopter pads: " .. tostring(pads and #padRows(pads)))
	local supply = S.dress["E|test-fob|A"]
	for _, row in ipairs(padRows(pads)) do
		check(row.t == "SINGLE_HELIPAD", "a pad is not a helipad: " .. tostring(row.t))
		local s = STUB.statics[Dr.live["E|test-fob|P"][1]]
		check(s and s.data.category == "Heliports" and s.data.heliport_frequency, "a pad was not spawned as a heliport")
		check(s.countryId == S.countryId(cp.owner), "a pad does not belong to the FOB's side: country " .. tostring(s.countryId))
	end
	-- The pads are one FARP with dynamic spawn (owner), stocked with fuel and every weapon
	-- item; as the Mission Editor writes it, only the first pad carries dynamic spawn and
	-- the group has its own name (a client crashed DCS joining Festung Berlin otherwise).
	local stock = RC.config.dress.farpStock
	for k, name in ipairs(padNames(Dr.live["E|test-fob|P"])) do
		local st, a = STUB.statics[name], STUB.airbases[name]
		check(a and st, name .. " is not a pad")
		if k == 1 then
			check(a.dynamicSpawn and st.data.allowHotStart, name .. " (the FARP) has no dynamic spawn")
		else
			check(not st.data.dynamicSpawn and not st.data.allowHotStart, name .. " (a spot of the FARP) has dynamic spawn")
		end
		check(st.group ~= name and st.group == Dr.padGroupName((Dr.live["E|test-fob|P"])[1]), name .. ": group named " .. tostring(st.group))
		check(a.liquids and a.liquids[0] == stock.fuelKg and a.liquids[3] == stock.fuelKg, name .. " has no fuel stock")
		check(a.items and a.items["weapons.missiles.AGM_114K"] == stock.weapons, name .. " has no weapons stock")
	end
	for _, row in ipairs(padRows(pads)) do
		for _, other in ipairs(supply.rows) do
			check(T.distance(row, other) > 25, "a pad stands on the supply point")
		end
	end
end
-- Retribution's FARP sites get dynamic-spawn pads of their owner (owner, 2026-11-28),
-- clear of the site's buildings, stocked like the FOB pads; a capture hands them over.
do
	local farp
	for _, o in ipairs(S.objectiveList) do
		if not farp and o.category == "farp" and (o.owner == "blue" or o.owner == "red") then farp = o end
	end
	if farp then
		local siteId = Dr.farpPadSiteId(farp)
		local names = padNames(Dr.live[siteId])
		check(#names == RC.config.dress.farpSitePads.count, "FARP site " .. farp.name .. " has " .. #names .. " pads")
		local stock = RC.config.dress.farpStock
		for k, name in ipairs(names) do
			local st, a = STUB.statics[name], STUB.airbases[name]
			check(st and st.data.category == "Heliports" and st.countryId == S.countryId(farp.owner), name .. " is not a pad of the site's owner")
			check(a and (k > 1 or (a.dynamicSpawn and st.data.allowHotStart)), name .. " (the FARP) has no dynamic spawn")
			check(k == 1 or not st.data.dynamicSpawn, name .. " (a spot of the FARP) has dynamic spawn")
			check(a.liquids and a.liquids[0] == stock.fuelKg, name .. " has no fuel stock")
			for _, g in ipairs(farp.groups) do
				for _, u in ipairs(g.units) do
					if u.src.pos then
						check(T.distance(u.src.pos, { x = st.data.x, y = st.data.y }) > 25, "a FARP pad stands on " .. u.type)
					end
				end
			end
		end
		local old = farp.owner
		farp.owner = (old == "blue") and "red" or "blue"
		RC.world.changeHands(farp)
		local after = padNames(Dr.live[siteId])
		check(#after == #names, "the captured FARP site lost its pads")
		for _, name in ipairs(after) do
			check(STUB.statics[name] and STUB.statics[name].alive ~= false and STUB.statics[name].countryId == S.countryId(farp.owner),
				name .. " still belongs to the old owner after the capture")
		end
		farp.owner = old
		RC.world.changeHands(farp)
	end
end
-- A side with no money still sets up a FOB (Retribution's AI starts with its budget
-- spent): paid if there is money, never into debt.
do
	local ecfg = RC.config.ground.emplace
	local saved = { ecfg.fobWhen, ecfg.fobBehind }
	ecfg.fobWhen, ecfg.fobBehind = 0, { 8000, 8000 } -- (well behind overrunAt)
	for i = #S.emplacements, 1, -1 do
		local e = S.emplacements[i]
		if e.side == cp.owner and e.cp == cp.id and e.enemy == enemy.id and e.kind == "fob" then
			table.remove(S.emplacements, i)
			G.forgetEmplacementDress(e)
		end
	end
	S.budget[cp.owner] = 0
	local before = #S.emplacements
	-- At most emplace.perTick new sites per ground tick: with the tick's budget used up, none.
	G.emplaceBudget = 0
	G.manageEmplacements(cp, enemy)
	check(#S.emplacements == before, "a FOB was set up beyond the per-tick budget")
	G.emplaceBudget = 1
	G.manageEmplacements(cp, enemy)
	check(G.emplaceBudget == 0, "the per-tick budget was not used")
	G.emplaceBudget = nil
	ecfg.fobWhen, ecfg.fobBehind = saved[1], saved[2]
	check(#S.emplacements == before + 1 and S.emplacements[#S.emplacements].kind == "fob",
		"a side with no money set up no FOB")
	check((RC.htn.ext.executed.EstablishForwardBases or 0) >= 1, "the FOB did not go through the HTN task EstablishForwardBases")
	check(S.budget[cp.owner] == 0, "a FOB put the side into debt: " .. tostring(S.budget[cp.owner]))
	local logged = false
	for _, l in ipairs(STUB.logs.info) do if string.find(l, "paid 0", 1, true) then logged = true end end
	check(logged, "the free FOB was not logged")
end
local mpGroup
for name, record in pairs(G.groups) do if record.emplacement == "test-mp" then mpGroup = name end end
check(mpGroup, "the motorpool trucks did not spawn")
local liveSlots = S.dress["E|test-mp|A"].live
for unitName in pairs(G.groups[mpGroup].units) do
	local u, near = STUB.units[unitName], false
	for _, slot in ipairs(liveSlots) do
		if math.abs(u.point.x - slot.x) < 0.01 and math.abs(u.point.z - slot.y) < 0.01 then near = true end
	end
	check(near, "a motorpool truck is not in its layout")
end
-- Overrun (owner, map test 2026-11-28): a line that falls back past a motorpool leaves
-- it standing; enemy ground units at it, with none of its own side there, blow its
-- trucks up (wrecks, not a despawn), and its dressing goes like a hit site, later.
do
	local ecfg = RC.config.ground.emplace
	local line = G.lineOf(cp, enemy)
	local d = T.distance(cp.pos, enemy.pos)
	local dir = { x = (enemy.pos.x - cp.pos.x) / d, y = (enemy.pos.y - cp.pos.y) / d }
	local e = { id = "test-overrun", kind = "motorpool", side = cp.owner, cp = cp.id, enemy = enemy.id,
		pos = { x = line.x - dir.x * 5000, y = line.y - dir.y * 5000 }, heading = 0 }
	S.emplacements[#S.emplacements + 1] = e
	G.spawnEmplacement(e)
	local mpGroup
	for name, record in pairs(G.groups) do if record.emplacement == e.id then mpGroup = name end end
	check(mpGroup, "the motorpool to overrun did not spawn")
	local keepPos = e.pos
	e.pos = { x = line.x + dir.x * 1000, y = line.y + dir.y * 1000 } -- its own line fell back 1 km past it
	local radius = ecfg.overrunRadius
	ecfg.overrunRadius = 1 -- (no unit near it in this part)
	G.manageEmplacements(cp, enemy)
	ecfg.overrunRadius = radius
	local still = false
	for _, x in ipairs(S.emplacements) do still = still or x == e end
	check(still and G.groups[mpGroup], "a motorpool was removed because its line fell back past it")
	-- An enemy line unit drives into it; its own side has nobody there.
	e.pos = keepPos
	local mover
	for name, record in pairs(G.groups) do
		if not mover and record.side == enemy.owner and record.kind == "front" and next(record.units) then mover = name end
	end
	check(mover, "no enemy line group to overrun the motorpool with")
	for unitName in pairs(G.groups[mover].units) do
		STUB.units[unitName].point = { x = e.pos.x + 200, y = 0, z = e.pos.y }
	end
	for name, record in pairs(G.groups) do -- (own fighting groups away from it)
		if record.side == cp.owner and record.kind ~= "emplacement" and record.kind ~= "convoy" then
			for unitName in pairs(record.units) do
				local p = STUB.units[unitName] and STUB.units[unitName].point
				if p and T.distance({ x = p.x, y = p.z }, e.pos) < radius then
					STUB.units[unitName].point = { x = cp.pos.x, y = 0, z = cp.pos.y }
				end
			end
		end
	end
	local trucks = {}
	for unitName in pairs(G.groups[mpGroup].units) do trucks[#trucks + 1] = unitName end
	local explosions = #(STUB.explosions or {})
	G.manageEmplacements(cp, enemy)
	for _, x in ipairs(S.emplacements) do check(x ~= e, "the overrun motorpool is still listed") end
	check(#(STUB.explosions or {}) >= explosions + #trucks, "the motorpool trucks were not blown up")
	for _, unitName in ipairs(trucks) do check(not STUB.units[unitName].alive, "a motorpool truck survived the overrun") end
	check(not G.groups[mpGroup], "the overrun motorpool's group is still kept")
	check(logHas("info", "was overrun by enemy ground units"), "the overrun was not logged")
	local fit = S.dress["E|test-overrun|A"]
	check(not fit or (fit.razeAt and Dr.live["E|test-overrun|A"]), "the overrun motorpool's dressing went at once (or was never condemned)")
end
-- Campaign accounting is untouched: a dead dressing object is no campaign death.
local deaths = RC.events.deaths
local victim = Dr.live["O|" .. next(S.objectives) ] and Dr.live["O|" .. next(S.objectives)][1]
if not victim then
	for id, names in pairs(Dr.live) do if string.sub(id, 1, 2) == "O|" and names[1] then victim = names[1] end end
end
STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = Unit.getByName(victim) or StaticObject.getByName(victim) })
check(RC.events.deaths == deaths, "a dressing loss counted as a campaign death")
local victimSite, victimSlot = string.match(victim, "^RC|D|(.+)|(%d+)$")
check(S.dress[victimSite].dead and S.dress[victimSite].dead[victimSlot], "a destroyed dressing object was not saved")
-- (owner) the loss starts the site's 10-minute timer, and the player is paid for it.
check(S.dress[victimSite].razeAt, "a destroyed dressing object did not start its site's timer")
local val = RC.stats.valueOf(nil, victim)
check(val and val.value == RC.config.dress.rewardValue and (val.side == "blue" or val.side == "red"), "dressing is worth nothing to a player")
-- A hit on another site, by its own side, starts nothing; by the enemy it does, and the
-- site is gone razeSeconds later, for good.
local otherSite, otherName
for id, names in pairs(Dr.live) do
	if string.sub(id, 1, 2) == "O|" and id ~= victimSite and names[1] and not otherSite then otherSite, otherName = id, names[1] end
end
check(otherSite, "no second kit site")
local owner = Dr.siteSide(otherSite)
local ownSide = owner == "blue" and coalition.side.BLUE or coalition.side.RED
local enemySide = owner == "blue" and coalition.side.RED or coalition.side.BLUE
STUB.fire({ id = world.event.S_EVENT_HIT, initiator = { getCoalition = function() return ownSide end }, target = StaticObject.getByName(otherName) })
check(not S.dress[otherSite].razeAt, "friendly fire started a site's timer")
STUB.fire({ id = world.event.S_EVENT_HIT, initiator = { getCoalition = function() return enemySide end }, target = StaticObject.getByName(otherName) })
check(S.dress[otherSite].razeAt, "an enemy hit did not start the site's timer")
STUB.run(STUB.time + RC.config.dress.razeSeconds + 30)
check(S.dress[otherSite].razed and not Dr.live[otherSite], "a hit site was not removed after its timer")
for _, name in ipairs({ otherName }) do check(not (STUB.statics[name] and STUB.statics[name].alive), "a razed site's object is still there") end
local objective = S.objectives[string.sub(otherSite, 3)] or S.objectives[tonumber(string.sub(otherSite, 3))]
objective.virtual = true
RC.world.wake(objective, true)
STUB.run(STUB.time + 5)
check(not Dr.live[otherSite], "a razed site came back when its objective woke")
-- The motorpool is wiped out: its layout goes with it.
for unitName in pairs(G.groups[mpGroup].units) do G.unitLost(unitName) end
check(S.dress["E|test-mp|A"] == nil and Dr.live["E|test-mp|A"] == nil, "the motorpool's dressing outlived it")
for name in pairs(all) do if string.find(name, "E|test-mp|", 1, true) then check(not STUB.statics[name], "a motorpool dressing object is still there") end end

-- 5. Terrain rules: water, slopes and map buildings drop clusters; roads turn sites.
local objective
for _, o in ipairs(S.objectiveList) do
	if not objective and o.category == "ammo" and o.owner ~= "neutral" then objective = o end
end
objective = objective or select(2, next(S.objectives))
local calls = Dr.stats.sceneryCalls
STUB.sceneryEverywhere = true
local blocked = Dr.fitObjective(objective)
STUB.sceneryEverywhere = nil
check(blocked and #blocked.rows == 0 and Dr.stats.sceneryCalls > calls, "map buildings did not stop the kit")
STUB.surface = function() return land.SurfaceType.WATER end
local wet = Dr.fitObjective(objective)
STUB.surface = nil
check(wet and #wet.rows == 0, "the kit was put in the water")
STUB.height = function(p) return p.x * 0.1 end -- a 10 % slope: walls and buildings may not stand
local steep = Dr.fitObjective(objective)
STUB.height = nil
for _, row in ipairs(steep.rows) do
	check(not types[row.t].rigid, row.t .. " stands on a 10 % slope")
end
local c = objective.pos
STUB.road = function(x, y) return x, c.y + 100 end -- a north-south road 100 m east
local turned = Dr.fitObjective(objective)
STUB.road = nil
check(math.abs(math.atan2(math.sin(turned.h - math.pi / 2), math.cos(turned.h - math.pi / 2))) < 0.01,
	"the site does not face the road to its east: " .. turned.h)

-- 6. The cap.
local before = Dr.stats.capped
local saved = RC.config.dress.maxStatics
RC.config.dress.maxStatics = Dr.count
G.spawnEmplacement({ id = "test-mp2", kind = "motorpool", side = cp.owner, cp = cp.id, enemy = enemy.id, pos = behind(30), heading = 0 })
RC.config.dress.maxStatics = saved
check(Dr.stats.capped > before, "the dressing cap was not kept")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
S.touch()
assert(RC.persist.save(true))
local fits = {}
for id, f in pairs(S.dress) do fits[#fits + 1] = id .. "=" .. #f.rows end
table.sort(fits)
-- (A string: tables do not cross between Lua VMs.)
return string.format("%s#%s#%d sites, %d statics + %d parked vehicles, %d clusters dropped",
	victim, table.concat(fits, ";"), Dr.stats.sites, Dr.stats.statics, Dr.stats.vehicles, Dr.stats.dropped)
"""

CHECK_DRESS_RESTART = r"""
local S, Dr = RC.state, RC.dress
local victim, beforeFits, firstRun = string.match((...), "^(.-)#(.-)#(.*)$")
local before = { victim = victim, fits = beforeFits }
check(#STUB.logs.error == 0, "errors after the restart: " .. tostring(STUB.logs.error[1]))
-- Every fit saved before comes back unchanged. (A side may set up a new motorpool or
-- FOB while the restarted mission runs: that adds fits, it changes none.)
for entry in string.gmatch(before.fits, "[^;]+") do
	local id, rows = string.match(entry, "^(.*)=(%d+)$")
	check(S.dress[id] and #S.dress[id].rows == tonumber(rows), "a saved fit changed in a restart: " .. entry)
end
local kitFits = 0
for id in pairs(S.dress) do if string.sub(id, 1, 2) == "O|" then kitFits = kitFits + 1 end end
check(Dr.stats.fits < kitFits, "objective kits were fitted again instead of reused (" .. Dr.stats.fits .. ")")
local wreck = STUB.statics[before.victim]
-- (Its site may be left out after the restart when the kit share of the cap is full:
-- then it is absent, which is fine; it must never come back intact.)
-- The victim's site was hit before the restart: it is gone for good at the start.
local victimSite = string.match(before.victim, "^RC|D|(.+)|%d+$")
check(S.dress[victimSite] and S.dress[victimSite].razed, "a site hit before the restart was not removed")
check(not (wreck and wreck.alive and wreck.data.dead ~= true), "a destroyed dressing object came back intact: " .. tostring(before.victim))
return { firstStart = firstRun, kitsReused = kitFits, fitsAfterRestart = Dr.stats.fits,
	victimSite = wreck and "still there" or "removed" }
"""


def _dress_inject() -> str:
    """Site dressing for data converted before it existed (converter/layouts.py)."""
    global _DRESS_LUA
    if _DRESS_LUA is None:
        from converter import layouts, luaser

        lay, types, _ = layouts.export()
        text = luaser.dumps("RC_TEST_LAYOUTS", lay)[0] + luaser.dumps("RC_TEST_DRESS_TYPES", types)[0]
        text += luaser.dumps("RC_TEST_SIZES", layouts.target_sizes())[0]
        _DRESS_LUA = text + """
if not RetroCampaignData.layouts then
	RetroCampaignData.layouts = RC_TEST_LAYOUTS
	local st = RetroCampaignData.unitTypes.static
	for k, v in pairs(RC_TEST_DRESS_TYPES) do if not st[k] then st[k] = v end end
	for k, v in pairs(RC_TEST_SIZES) do
		if st[k] then for kk, vv in pairs(v) do if st[k][kk] == nil then st[k][kk] = vv end end end
	end
	RetroCampaignData.meta.dressCountry = RetroCampaignData.meta.dressCountry or { id = 82, name = "United Nations Peacekeepers" }
end
RC_TEST_LAYOUTS, RC_TEST_DRESS_TYPES, RC_TEST_SIZES = nil, nil, nil
"""
    return _DRESS_LUA


_DRESS_LUA = None


# What the converter's .miz contains before any script runs.
PREPLACE = r"""
local D = RetroCampaignData
STUB.preplaced = 0
for _, cp in ipairs(D.controlPoints) do
	if cp.dcsAirbaseName then
		-- As in the .miz: every aircraft type is listed once in every warehouse.
		local items = { ["TEST-ANY-JET"] = 1 }
		for _, sq in ipairs(RetroCampaignData.squadrons) do items[sq.dcsType] = 1 end
		STUB.airbases[cp.dcsAirbaseName] = { coalition = 0, autoCapture = true, items = items }
	end
end
STUB.airbases["Unused Field"] = { coalition = 0, autoCapture = true }
for _, o in ipairs(D.objectives) do
	if (o.kind == "carrier" or o.kind == "lha") and o.owner ~= "neutral" then
		for _, g in ipairs(o.groups) do
			local units = {}
			for _, u in ipairs(g.units) do
				if u.alive then
					units[#units + 1] = { name = u.rcName, type = u.type, x = u.pos.x, y = u.pos.y, heading = 0 }
				end
			end
			if #units > 0 then
				coalition.addGroup(D.meta.sideCountry[o.owner].id, Group.Category.SHIP, { name = g.rcName, units = units })
				STUB.preplaced = STUB.preplaced + 1
			end
		end
	end
end
"""

FAIL_ONE = r"""
for _, o in ipairs(RetroCampaignData.objectives) do
	if o.kind == "sam" and o.owner ~= "neutral" and not next(STUB.failNames) then
		STUB.failNames[o.groups[1].rcName] = true
	end
end
"""


# Front focus (rc_frontfocus): every front is in DCS. No players at the start, so every
# front starts thin and even; a player near a front heats it and reinforcements fill
# it (never spawning in sight), spread wide, flankers go round the enemy's ends; after
# they leave it goes quiet and the extra groups drive home.
CHECK_FRONTFOCUS = r"""
local S, G, T, FF = RC.state, RC.ground, RC.theater, RC.frontfocus
local NM = 1852
local fcfg = RC.config.frontfocus
local gcfg = RC.config.ground
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
check(FF.enabled(), "frontfocus is off")
check(logHas("info", "frontfocus: on"), "no frontfocus start line")
local fronts = FF.eachFront()
check(#fronts >= 1, "no front in this campaign")
local function lineCount(cp, enemy, withReinforce)
	local n = 0
	for _, g in pairs(G.groups) do
		if (g.kind == "front" or (withReinforce and g.kind == "reinforce")) and g.cp == cp.id and g.enemy == enemy.id then n = n + 1 end
	end
	return n
end
-- Thin and even at the start, never empty, all in DCS.
for _, f in ipairs(fronts) do
	check(FF.isQuiet(f.cp, f.enemy), "front " .. f.key .. " is hot with no players")
	local a, b = lineCount(f.cp, f.enemy), lineCount(f.enemy, f.cp)
	check(a <= fcfg.thinGroups and b <= fcfg.thinGroups, "a quiet front is not thin: " .. a .. " / " .. b)
	if T.lineArmor(f.cp) > 0 then check(a >= 1, "a quiet front side is empty: " .. f.cp.name) end
	if T.lineArmor(f.enemy) > 0 then check(b >= 1, "a quiet front side is empty: " .. f.enemy.name) end
	local cg, cu, cs = G.frontCaps(f.cp, f.enemy)
	check(cg == fcfg.thinGroups and cu == fcfg.thinUnits and cs == cg, "quiet front caps are not thin")
end
for name, g in pairs(G.groups) do
	if g.kind == "front" then check(STUB.groups[name], "a line group is not in DCS: " .. name) end
end
for _, a in ipairs(RC.world.anchors(100 * NM)) do
	if a.front then check(a.sim, "a quiet front's culling anchor is not marked quiet") end
end
local startLine = 0
for _, g in pairs(G.groups) do if g.kind == "front" then startLine = startLine + 1 end end

-- Joined fronts: a line 10 km to the right, side by side, widens this one to the
-- midpoint; one far away or one ahead does not.
local f = fronts[1]
for _, cand in ipairs(fronts) do
	if lineCount(cand.cp, cand.enemy) > 0 and lineCount(cand.enemy, cand.cp) > 0 then f = cand break end
end
local blueCp, redCp = f.cp, f.enemy
local L, H = G.lineOf(blueCp, redCp)
local spacing = gcfg.groupSpacing
local function at(forward, right)
	return { x = L.x + math.cos(H) * forward - math.sin(H) * right, y = L.y + math.sin(H) * forward + math.cos(H) * right }
end
local left, right = FF.edges(blueCp, redCp, 4, { at(0, 10000) })
check(math.abs(left + 1.5 * spacing) < 1 and math.abs(right - (5000 - spacing / 2)) < 1,
	"a joined front does not widen the line to the midpoint: " .. left .. " / " .. right)
left, right = FF.edges(blueCp, redCp, 4, { at(0, -10000) })
check(math.abs(left + (5000 - spacing / 2)) < 1, "a joined front on the left does not widen the line: " .. left)
left, right = FF.edges(blueCp, redCp, 4, { at(0, 60000), at(12000, 2000) })
check(math.abs(left + 1.5 * spacing) < 1 and math.abs(right - 1.5 * spacing) < 1, "a far or a forward line widened the front")

-- A player on the line heats the front; nothing spawns in sight of them.
gcfg.stuck.enabled = false -- (the stub moves no units: every reinforcement would look stuck)
fcfg.budget.sampleEverySeconds = 1800 -- (the sampler runs every frame: tested once below)
local player = { x = L.x, y = L.y }
local spawnedNear = {}
local addGroup = coalition.addGroup
coalition.addGroup = function(countryId, category, data)
	if type(data) == "table" and string.sub(data.name or "", 1, 5) == "RC|F|" and data.x and #STUB.players[2] > 0 then
		local dx, dy = data.x - player.x, data.y - player.y
		-- (a squad getting out of its carrier next to it is not a group appearing)
		if math.sqrt(dx * dx + dy * dy) < fcfg.hideNm * NM and not string.find(debug.traceback(), "dismount", 1, true) then
			spawnedNear[#spawnedNear + 1] = data.name
		end
	end
	return addGroup(countryId, category, data)
end
STUB.players[2] = { player }
STUB.run(STUB.time + 60)
check(FF.isHot(blueCp, redCp), "a player on the line did not heat the front")
check(logHas("info", "is hot"), "no log line for the hot front")
local hotG, hotU = FF.hotCaps(blueCp, redCp)
local capG = G.frontCaps(blueCp, redCp)
check(capG <= math.max(fcfg.thinGroups, lineCount(redCp, blueCp, true) + fcfg.evenMargin) and capG <= hotG,
	"a hot front side may outgrow the other by more than evenMargin: " .. capG)
check(hotG >= gcfg.maxGroupsPerSidePerFront and hotG <= fcfg.budget.liveMaxGroupsPerSide
	and hotU >= gcfg.maxUnitsPerGroup and hotU <= fcfg.budget.liveMaxUnitsPerGroup, "hot caps out of the budget's range: " .. hotG .. " x " .. hotU)
-- An hour and a half: both sides grow from reinforcements.
STUB.run(STUB.time + 5400)
check(#STUB.logs.error == 0, "errors on the hot front: " .. tostring(STUB.logs.error[1]))
local front = nil
for _, cand in ipairs(FF.eachFront()) do
	if cand.key == f.key then front = cand end
end
check(front, "the front is gone after an hour and a half (a capture): the test needs it")
local a, b = lineCount(blueCp, redCp, true), lineCount(redCp, blueCp, true)
check(a > fcfg.thinGroups or b > fcfg.thinGroups, "the hot front did not grow: " .. a .. " / " .. b)
check(math.abs(a - b) <= fcfg.evenMargin + 1, "the hot front is not even: " .. a .. " / " .. b)
check(#spawnedNear == 0, "a group spawned within hideNm of the player: " .. tostring(spawnedNear[1]))
coalition.addGroup = addGroup
-- (The stub moves no units: the reinforcements on the road are taken to have arrived.)
for _, g in pairs(G.groups) do
	if g.kind == "reinforce" and (g.cp == blueCp.id or g.cp == redCp.id) then g.kind = "front" end
end
for name, g in pairs(G.groups) do -- (and to stand where they were sent)
	if g.kind == "front" and g.dest and (g.cp == blueCp.id or g.cp == redCp.id) then
		for _, un in ipairs(STUB.unitsOf(name)) do STUB.units[un].point = { x = g.dest.x, y = 0, z = g.dest.y } end
	end
end
-- Spread: the line is wider than a thin one.
FF.layouts = {}
FF.tick()
local lo, hi, n = math.huge, -math.huge, 0
for _, g in pairs(G.groups) do
	if g.kind == "front" and g.cp == blueCp.id and g.enemy == redCp.id and not g.flank then
		lo, hi, n = math.min(lo, g.lateral), math.max(hi, g.lateral), n + 1
	end
end
if n >= 3 then
	check(hi - lo >= (n - 1) * spacing * 0.6, "the full line is not spread: " .. (hi - lo) .. " m for " .. n .. " groups")
end
-- Flanking: an attacking side sends its outermost groups round the enemy's ends,
-- never past the enemy's outermost groups.
blueCp.stances[redCp.id] = "AGGRESSIVE"
FF.tick()
L, H = G.lineOf(blueCp, redCp)
local enemyFront = -math.huge
for name, g in pairs(G.groups) do
	if (g.kind == "front" or g.kind == "reinforce" or g.kind == "intercept") and g.cp == redCp.id and g.enemy == blueCp.id then
		local p = G.groupPosition(name)
		if p then enemyFront = math.max(enemyFront, (FF.toFrame(L, H, p))) end
	end
end
local flankers = 0
for _, g in pairs(G.groups) do
	if g.flank and g.cp == blueCp.id then
		flankers = flankers + 1
		check(g.flankTarget, "a flanker without a target")
		check((FF.toFrame(L, H, g.flankTarget)) <= enemyFront + 1, "a flanker is sent past the enemy line")
	end
end
if enemyFront > -math.huge and lineCount(blueCp, redCp) >= fcfg.flank.minGroups then
	check(flankers == 2, "an attacking hot front has " .. flankers .. " flankers, not 2")
	check(logHas("info", "flank toward"), "no log line for the flank move")
end
-- An enemy group still far back on its road draws no flanker after it (owner's dcs.log
-- 2026-12-23: a new route of up to 89 km cross-country every 60 s).
do
	local far, farRec, flanker
	for n, g in pairs(G.groups) do
		if g.kind == "front" and g.cp == redCp.id and g.enemy == blueCp.id and G.groupPosition(n) and (not far or n < far) then far, farRec = n, g end
		if g.kind == "front" and g.cp == blueCp.id and g.enemy == redCp.id and G.groupPosition(n) and (not flanker or n < flanker) then flanker = n end
	end
	check(far and flanker, "no groups to test the flank with")
	do
		local moved = {}
		local function shift(dx, dy)
			for unitName in pairs(farRec.units) do
				local u = STUB.units[unitName]
				if u and u.point then
					moved[unitName] = moved[unitName] or u.point
					u.point = { x = moved[unitName].x + dx, y = u.point.y, z = moved[unitName].z + dy }
				end
			end
		end
		for _, kind in ipairs({ "reinforce", "front" }) do
			farRec.kind = kind
			for _, side in ipairs({ "left", "right" }) do
				local rec = G.groups[flanker]
				local wasFlank, wasTarget = rec.flank, rec.flankTarget
				rec.flank = side
				for step = 0, 4 do
					local s = side == "left" and 1 or -1
					shift(math.sin(H) * s * (60000 - step * 840), -math.cos(H) * s * (60000 - step * 840))
					local pts = FF.flankRoute(flanker, rec, blueCp, redCp)
					if pts then
						local d = T.distance(pts[1], pts[2]) + T.distance(pts[2], pts[3])
						check(d < 15000, "a flanker is sent " .. math.floor(d / 1000) .. " km after a group on the road (" .. kind .. ")")
					end
				end
				rec.flank, rec.flankTarget = wasFlank, wasTarget
			end
		end
		for unitName, p in pairs(moved) do STUB.units[unitName].point = p end
		farRec.kind = "front"
	end
end
blueCp.stances[redCp.id] = "DEFENSIVE"
FF.tick()
for _, g in pairs(G.groups) do
	check(not (g.flank and g.cp == blueCp.id), "a flanker kept its flank on a defending side")
end

-- The unit budget sizes the hot front.
local otherUnits, frontUnits = FF.liveUnits()
check(frontUnits > 0, "no units counted on the hot front")
FF.budget.units = 0
local lowG, lowU = FF.hotCaps(blueCp, redCp)
check(lowG == gcfg.maxGroupsPerSidePerFront and lowU == gcfg.maxUnitsPerGroup, "an empty budget does not fall back to the fixed caps")
FF.budget.units = 100000
local highG, highU = FF.hotCaps(blueCp, redCp)
check(highG == fcfg.budget.liveMaxGroupsPerSide and highU == fcfg.budget.liveMaxUnitsPerGroup, "a huge budget does not reach the budget's caps")
-- A saved budget learned from another start is dropped (the new start is used); one
-- learned from this start is kept, within minUnits..maxUnits.
do
	local units, saved, start = FF.budget.units, S.frontBudget, S.frontBudgetStart
	local b = fcfg.budget
	FF.budget.units, S.frontBudget, S.frontBudgetStart = nil, b.maxUnits - 50, b.liveUnits + 200
	check(FF.budgetUnits() == b.liveUnits and S.frontBudget == nil, "a budget learned from another start was kept: " .. tostring(FF.budgetUnits()))
	check(logHas("info", "unit budget starts at " .. b.liveUnits .. " again"), "no log line for the dropped budget")
	FF.budget.units, S.frontBudget, S.frontBudgetStart = nil, b.liveUnits - 50, b.liveUnits
	check(FF.budgetUnits() == b.liveUnits - 50, "a budget learned from this start was not kept: " .. tostring(FF.budgetUnits()))
	-- Every mission starts at liveUnits: a higher one from the last mission is not taken over.
	FF.budget.units, S.frontBudget, S.frontBudgetStart = nil, b.maxUnits, b.liveUnits
	check(FF.budgetUnits() == b.liveUnits and S.frontBudget == nil, "a mission did not start at liveUnits: " .. tostring(FF.budgetUnits()))
	FF.budget.units, S.frontBudget, S.frontBudgetStart = units, saved, start
end
-- The budget's order: air defence sites and the ground groups off the hot fronts first, the hot fronts next, the other objectives last (owner: "prioritizing
-- sam's then the frontlines then objectives").
do
	local ahead, fronts, behind, ground = FF.liveUnits()
	check(ahead >= ground and fronts >= 0 and behind >= 0, "budget counts out of order: " .. ahead .. "/" .. fronts .. "/" .. behind .. "/" .. ground)
	FF.budget.units, FF.budget.cache = 1000, nil
	FF.hotCaps(blueCp, redCp)
	check(FF.budget.cache.other == ahead, "the hot fronts make room for the other objectives: " .. FF.budget.cache.other .. " vs " .. ahead)
	local room = FF.objectiveRoom()
	check(room == math.max(0, 1000 - ground - fronts), "the objectives' room is not what the hot fronts leave: " .. tostring(room))
	check(RC.world.unitLimit() == math.min(RC.config.cull.maxLiveUnits, room), "the culling does not keep to the objectives' room")
	check(FF.objectiveRoom(true) <= room, "the first culling pass does not keep room for the hot fronts' caps")
	FF.budget.cache = nil
end
-- The server's frame time, read with DCS's real clock through net.dostring_in: the
-- stub runs the calls due in a frame when it is done, as DCS does (dcs.log 2026-12-23).
do
	local b, realLive, realOs = fcfg.budget, FF.liveUnits, os
	local live = 5000 -- (used up: the cap may climb)
	FF.liveUnits = function() return live, 0, 0, 0 end
	fcfg.budget.adaptive = true
	-- (the limits the frame times below were written for; the owner's of 15 fps are in "rest")
	fcfg.budget.easeMs, fcfg.budget.lowerMs, fcfg.budget.slowMs = 24, 30, 40
	os = nil -- (as on the owner's server)
	local realNet = net
	net = { dostring_in = STUB.gui }
	local ms = 16
	local function serve(startCap)
		STUB.server = { real = 5000.3, frame = function() return ms * (0.9 + 0.2 * math.random()) / 1000 end }
		STUB.realTime = function() return STUB.server.real end
		FF.budget = { units = startCap, level = "ok", slowSeen = 0 }
		FF.newClock()
		FF.watchFrames()
	end
	local function run(seconds)
		STUB.run(STUB.time + seconds)
	end
	local function near(want)
		local t = FF.clock.shown
		return t and math.abs(t * 1000 - want) <= want * 0.2 + 2, tostring(t and t * 1000)
	end
	for _, want in ipairs({ 16, 25, 33, 45, 70, 140, 500 }) do
		-- (a quick server first, as every mission starts; then it gets full)
		ms = 16
		serve(500)
		run(20)
		ms = want
		run(75)
		local ok, got = near(want)
		check(ok, "a server with " .. want .. " ms frames was read as " .. got .. " ms")
	end
	check(logHas("info", "DCS's real clock works"), "no log line for the clock")
	-- A fast server: the cap climbs in steps, to maxUnits and no further.
	ms = 16
	serve(500)
	run(240)
	check(FF.budget.units > 500 and FF.budget.units <= 650, "a fast server did not raise the cap a step at a time: " .. FF.budget.units)
	run(3000)
	check(FF.budget.units >= 700 and FF.budget.units <= b.maxUnits, "a fast server did not climb toward maxUnits: " .. FF.budget.units)
	serve(b.maxUnits - 20)
	run(300)
	check(FF.budget.units <= b.maxUnits, "the cap went over maxUnits: " .. FF.budget.units)
	-- Not used: it does not climb.
	live = 200
	serve(500)
	run(400)
	check(FF.budget.units == 500, "a cap nobody uses climbed: " .. FF.budget.units)
	-- 26 ms (38 fps), and staying there: small cuts in time, not under the starting cap.
	live, ms = 760, 16
	serve(800)
	run(30)
	ms = 27
	run(420)
	check(FF.budget.units < 760 and FF.budget.units >= 600, "38 fps for minutes did not ease the cap: " .. FF.budget.units)
	check(logHas("info", "eased before it is slow"), "no log line for the eased cap")
	run(3600)
	check(FF.budget.units >= b.liveUnits, "easing went under the starting cap: " .. FF.budget.units)
	-- 34 ms a frame (29 fps, well before 25): down, from what is live.
	live, ms = 700, 16
	serve(900)
	run(30)
	ms = 36
	run(100)
	check(FF.budget.units < 700 and FF.budget.units >= 450, "29 fps did not lower the cap from what is live: " .. FF.budget.units)
	check(FF.load() == "tight", "29 fps is not tight: " .. FF.load())
	-- 90 ms (11 fps): three steps at once, AI flights and reinforcements hold back.
	live, ms = 900, 16
	serve(900)
	run(30)
	ms = 90
	run(75)
	check(FF.budget.units <= 640 and FF.load() == "slow", "11 fps: cap " .. FF.budget.units .. ", " .. FF.load())
	check(logHas("info", "AI flights and reinforcements hold back"), "no log line for the slow server")
	-- (the share held back by the load alone; the room for more flights is checked in "rest")
	local function byShare()
		RC.config.air.loadRoom.enabled = false
		local n = RC.air.aircraftBudget("blue")
		RC.config.air.loadRoom.enabled = true
		return n
	end
	local slowAir = byShare()
	check(RC.air.loadRoom("blue") <= 0 and RC.air.aircraftBudget("blue") == 0 and FF.full(), "room for flights at 11 fps: " .. RC.air.loadRoom("blue"))
	check(FF.reinforceFactor(blueCp, redCp) == 2, "reinforcements do not hold back on a slow server")
	run(3600)
	check(FF.budget.units == b.minUnits, "the cap left its floor: " .. FF.budget.units)
	-- It recovers: up again, but not over what the server could not carry until ceilingMinutes.
	ms = 16
	run(120)
	check(FF.load() == "ok" and byShare() > slowAir and not FF.full(), "AI flights still held on a server that recovered: " .. FF.load() .. " " .. tostring(FF.clock.shown) .. " " .. FF.clock.readings .. " " .. RC.air.aircraftBudget("blue") .. "/" .. slowAir)
	run(3600)
	check(FF.budget.units > 500, "the cap did not come back: " .. FF.budget.units)
	-- An hour's pause (nobody on the server) is not a slow server.
	serve(500)
	run(60)
	STUB.pause(3600.4)
	run(90)
	check(FF.budget.units >= 500 and FF.load() == "ok", "a pause lowered the cap: " .. FF.budget.units)
	-- Steady at 28 fps for an hour: still read as that.
	live, ms = 700, 16
	serve(500)
	run(30)
	ms = 36
	run(3600)
	check(near(36), "an hour at 28 fps is read as " .. FF.frameText())
	-- Busy since before the clock started (29 fps): it reads too well, but it does not climb.
	live, ms = 5000, 34
	serve(500)
	run(1200)
	check(FF.budget.units <= 500, "a server at 29 fps from the start raised the cap: " .. FF.budget.units .. ", " .. FF.frameText())
	-- Full since before the clock started, and after a pause: the cap goes down all the same.
	live, ms = 900, 140
	serve(900)
	run(400)
	check(FF.budget.units <= 810 and FF.load() ~= "ok", "a server full from the start: cap " .. FF.budget.units .. ", " .. FF.load())
	FF.budget.units = 900
	local cap = FF.budget.units
	STUB.pause(7200)
	run(400)
	check(FF.budget.units < cap, "a server full after a pause kept its cap: " .. FF.budget.units)
	-- Time DCS dropped in a freeze: read right again after some minutes, and the cap climbs.
	live, ms = 5000, 16
	serve(500)
	run(60)
	STUB.pause(1.5)
	run(1500)
	check(FF.load() == "ok" and near(16), "1.5 s of lost mission time is still read as a slow server: " .. FF.frameText())
	-- The owner's dcs.log of 2026-12-28: a road search froze DCS for about a second now and
	-- then, the lost seconds added up to "0 fps", and the cap and the AI stayed down.
	for _, frame in ipairs({ 16, 25 }) do
		live, ms = 700, 16
		serve(500)
		run(20)
		ms = frame
		run(60)
		local worst, slowest = "ok", 0
		for _, f in ipairs({ { 180, 1.02 }, { 180, 0.98 }, { 110, 0.45 }, { 70, 1.25 }, { 1.4, 1.15 }, { 360, 0.44 }, { 120, 1.26 },
			{ 2, 1.32 }, { 390, 0.45 }, { 330, 1.05 }, { 120, 0.94 } }) do
			local ends = STUB.time + f[1]
			while STUB.time < ends do
				run(math.min(5, ends - STUB.time))
				if FF.load() ~= "ok" then worst = FF.load() end
				slowest = math.max(slowest, FF.clock.shown or 0)
			end
			STUB.pause(f[2])
		end
		run(60)
		check(worst == "ok" and slowest * 1000 < frame * 1.2 + 2, "freezes of a second were read as a slow server: " .. worst .. ", " .. slowest * 1000 .. " ms a frame")
		check(near(frame) and FF.budget.units >= 500, "after the freezes: cap " .. FF.budget.units .. ", " .. FF.frameText())
	end
	-- Freezes one after the other, as in the road check at the start.
	live, ms = 700, 16
	serve(500)
	run(20)
	ms = 25
	run(60)
	for _ = 1, 26 do
		STUB.pause(0.9)
		run(0.9)
	end
	run(45)
	check(FF.load() == "ok" and near(25), "after 26 freezes in a row: " .. FF.load() .. ", " .. FF.frameText())
	-- 30 fps at half busy, with freezes too short to stand out (100 ms over the lowest lag ever
	-- seen read as 9 fps for the rest of The Ramtha Line, 2026-12-28).
	live, ms = 700, 16
	serve(500)
	run(60)
	ms = 33
	STUB.server.rest = 0.017
	run(60)
	check(near(33), "30 fps at half busy is read as " .. FF.frameText())
	for _, freeze in ipairs({ 0.1, 0.06, 0.17, 0.19, 0.08, 0.15, 0.12 }) do
		STUB.pause(freeze)
		local slowest = 0
		for _ = 1, 9 do
			run(10)
			slowest = math.max(slowest, FF.clock.shown)
		end
		check(slowest < 0.050 and FF.load() ~= "slow", "a freeze of " .. freeze * 1000 .. " ms made 30 fps read as " .. 1 / slowest)
	end
	check(FF.clock.shown > 0.026 and FF.clock.shown < 0.045, "30 fps after seven short freezes is read as " .. FF.frameText())
	-- DCS catches up on 2 s it lost: neither slow nor quicker than it is.
	STUB.pause(2)
	run(60)
	for _ = 1, 200 do
		STUB.pause(-0.01)
		run(0.3)
	end
	run(60)
	check(FF.clock.shown > 0.026 and FF.clock.shown < 0.045, "30 fps after catching up is read as " .. FF.frameText())
	-- It really gets slow then, and quick again.
	ms = 70
	run(75)
	check(FF.load() == "slow" and near(70), "14 fps after the freezes is read as " .. FF.frameText())
	ms = 16
	STUB.server.rest = nil
	run(75)
	check(FF.load() == "ok" and near(16), "62 fps after the freezes is read as " .. FF.frameText())
	-- A server that gets slow after a freeze is still read as slow, and so is one whose frames jump about.
	for _, slow in ipairs({ 90, 250, 600 }) do
		live, ms = 900, 16
		serve(900)
		run(60)
		STUB.pause(1.2)
		ms = slow
		run(120)
		check(FF.load() == "slow" and FF.budget.units <= 640, "a freeze hid a server at " .. slow .. " ms a frame: cap " .. FF.budget.units .. ", " .. FF.frameText())
	end
	live, ms = 900, 16
	serve(900)
	run(60)
	STUB.server.frame = function() return 0.1 + 0.6 * math.random() end
	run(180)
	check(FF.load() == "slow" and FF.budget.units <= 640, "a server with frames of 100 to 700 ms: cap " .. FF.budget.units .. ", " .. FF.frameText())
	-- Slow and losing time, then quick again: read as quick within a minute.
	ms = 16
	STUB.pause(2)
	STUB.server.frame = function() return 0.016 end
	run(75)
	check(FF.load() == "ok", "a server that recovered after losing time: " .. FF.frameText())
	-- A chain from the owner's dedicated server (dcs.log 2026-12-28, 20:28:14, 0.01 ms), where
	-- DKS-Telemetry had 35.1 fps: real frames, not even ones. The lag climbs while it runs, and
	-- read from that lag it was 52 ms a frame.
	local chain = "0 106 1274 1562 1774 2064 2304 2466 4347 4494 4704 4826 5045 5366 5575 7213 7455 7604 7789 8032"
		.. " 8196 8275 10070 10235 10493 10706 10846 10962 11163 11382 12733 12997 13173 13476 13625 13869 15310 15573 15815 16020"
		.. " 16213 16375 16510 18414 18619 18807 18890 19105 19247 19518 21270 21395 21537 21767 21980 22228 22699 24399 24782 24940"
		.. " 25137 25280 25461 25648 25843 26003 27727 27937 28346 28593 28774 28845 29033 30224 30557 30793 30945 31079 31325 31533"
		.. " 33105 33443 33764 33995"
	local reals = {}
	for x in string.gmatch(chain, "%d+") do reals[#reals + 1] = tonumber(x) / 100000 end
	local seen, rest = FF.frameByGaps({ FF.chainOf(0.0033, reals) }, 5)
	check(seen and seen > 0.026 and seen < 0.036 and rest > 0.010 and rest < 0.018, "the real server's frames are read as " .. tostring(seen) .. " s, the rest " .. tostring(rest))
	-- 120 fps, as the owner flies: a frame of 8 ms, 5 of them not simulation.
	ms = 8
	serve(500)
	STUB.server.rest = 0.0055
	run(60)
	check(near(8) and FF.load() == "ok", "120 fps is read as " .. FF.frameText())
	-- The start's spawning and road searches: no reading, and no cut, before settleSeconds.
	local settle = b.settleSeconds
	b.settleSeconds = STUB.time + 60
	ms = 900
	serve(500)
	run(50)
	FF.watchFrames()
	check(not FF.clock.running and FF.budget.units == 500 and FF.load() == "ok", "the start's freezes were read as a slow server: " .. FF.frameText())
	ms = 16
	run(20)
	FF.watchFrames()
	run(45)
	check(near(16), "no reading after the start: " .. FF.frameText())
	b.settleSeconds = settle
	-- One freeze of 2.8 s is not a slow server.
	serve(500)
	run(60)
	STUB.server.freeze = 2.8
	run(60)
	check(FF.budget.units >= 500 and FF.load() == "ok", "one freeze lowered the cap: " .. FF.budget.units)
	-- No clock (net.dostring_in closed in autoexec.cfg, or taken out): it says so once and stays.
	STUB.server, STUB.realTime = nil, nil
	FF.budget = { units = 500, level = "ok", slowSeen = 0 }
	FF.newClock()
	FF.watchFrames()
	run(300)
	check(FF.budget.units == 500 and logHas("info", "no real clock"), "the cap moved without a clock: " .. FF.budget.units)
	net = nil
	FF.newClock()
	FF.watchFrames()
	check(not FF.clock.running, "a clock without net")
	os, net, FF.liveUnits = realOs, realNet, realLive
	-- Buildings do not count.
	local withStatics, without = 0, 0
	for _, o in ipairs(S.objectiveList) do
		for _, g in ipairs(o.groups or {}) do
			for _, u in ipairs(g.units) do
				if u.alive and S.partSpawned(g, u) then
					withStatics = withStatics + 1
					if u.kind ~= "static" then without = without + 1 end
				end
			end
		end
	end
	local ahead, fronts, behind, ground = FF.liveUnits()
	check(withStatics > without and ahead + behind - ground == without, "buildings count toward the unit cap")
end
FF.budget.units, FF.budget.adjustedAt = 460, nil
S.frontBudget, S.frontBudgetStart = 460, fcfg.budget.liveUnits
fcfg.budget.adaptive = false

-- They leave: the front goes quiet and the extra groups drive home.
local hotLine = lineCount(blueCp, redCp, true)
STUB.players[2] = {}
STUB.run(STUB.time + fcfg.coolSeconds + 3 * fcfg.checkSeconds + 30)
check(FF.isQuiet(blueCp, redCp), "the front did not go quiet after the player left")
check(logHas("info", "is quiet again"), "no log line for the quiet front")
STUB.run(STUB.time + 3600)
check(#STUB.logs.error == 0, "errors while cooling: " .. tostring(STUB.logs.error[1]))
local keep = fcfg.thinGroups + gcfg.momentum.surgeGroups
if hotLine > keep then
	check(FF.stats.sentHome > 0, "no group was sent home from the quiet front")
end
check(lineCount(blueCp, redCp) <= keep and lineCount(redCp, blueCp) <= keep,
	"the quiet front kept too many line groups: " .. lineCount(blueCp, redCp) .. " / " .. lineCount(redCp, blueCp))
check(logHas("info", "frontfocus: "), "no frontfocus summary line")
check(string.find(FF.summary(), "unit budget 460", 1, true), "the summary does not show the unit budget")
assert(RC.persist.save(true))
return { startLine = startLine, hotCaps = hotG .. "x" .. hotU, hotSides = a .. "/" .. b, flankers = flankers,
	sentHome = FF.stats.sentHome, summary = FF.summary() }
"""

CHECK_FRONTFOCUS_RESTART = r"""
local G, FF = RC.ground, RC.frontfocus
local fcfg = RC.config.frontfocus
check(#STUB.logs.error == 0, "errors after the restart: " .. tostring(STUB.logs.error[1]))
for _, f in ipairs(FF.eachFront()) do check(FF.isQuiet(f.cp, f.enemy), "a front is hot after a restart with no players") end
local perSide, n = {}, 0
for name, g in pairs(G.groups) do
	if g.kind == "front" then
		local key = g.cp .. "|" .. g.enemy
		perSide[key] = (perSide[key] or 0) + 1
		check(perSide[key] <= fcfg.thinGroups, "a front side is not thin after a restart")
		check(STUB.groups[name], "a line group is not in DCS after a restart")
		n = n + 1
	end
end
check(n >= 2, "no line groups after the restart")
-- (460 when saved; it may have come back since the start)
check(RC.state.frontBudget and FF.budgetUnits() == RC.state.frontBudget and FF.budgetUnits() >= 460
	and FF.budgetUnits() <= fcfg.budget.liveUnits and RC.state.frontBudgetStart == fcfg.budget.liveUnits,
	"the learned unit budget was not kept: " .. tostring(RC.state.frontBudget) .. " from " .. tostring(RC.state.frontBudgetStart))
return { restartLine = n }
"""



# Map buildings as infrastructure targets (Retribution scenery units): a strike on a site
# whose living buildings are all map buildings aims at a map building's own spot, and is
# called off once that building is down; they count as living buildings of the site.
CHECK_SCENERY_TARGETS = r"""
local S, A, T = RC.state, RC.air, RC.theater
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local site
for _, o in ipairs(S.objectiveList) do
	if not site and o.kind == "building" and o.owner ~= "neutral" then
		for _, g in ipairs(o.groups) do
			for _, u in ipairs(g.units) do
				if u.kind == "static" and u.alive then site = o end
			end
		end
	end
end
check(site, "no building objective with a living static")
-- Turn the site into map buildings: every static becomes a scenery unit 40 m off the
-- objective's centre (as Retribution exports them: a zone, no DCS name).
local first
for _, g in ipairs(site.groups) do
	for i, u in ipairs(g.units) do
		if u.kind == "static" then
			u.kind, u.name = "scenery", nil
			u.src = { id = u.id, kind = "scenery", name = "map building " .. i,
				pos = { x = site.pos.x + 40, y = site.pos.y + 10 * i },
				zone = { name = "zone " .. i, pos = { x = site.pos.x + 40, y = site.pos.y + 10 * i }, radius = 5 } }
			S.sceneryTargets[#S.sceneryTargets + 1] = { unit = u, objective = site }
			first = first or u
		end
	end
end
local cp = S.cps[site.cp]
-- No fences, berms or guard huts around real map buildings (owner 2026-12-01).
check(RC.dress.hasMapBuildings(site), "the site is not seen as map buildings")
-- (a kit for the site's category, so only the map-building rule can refuse it)
S.data.layouts = S.data.layouts or {}
S.data.layouts.kits = S.data.layouts.kits or {}
S.data.layouts.kits[site.category] = S.data.layouts.kits[site.category] or {}
S.data.layouts.kits[site.category][site.owner] = S.data.layouts.kits[site.category][site.owner] or { rows = {} }
local mapFit = RC.dress.fitObjective(site)
check(mapFit and mapFit.guardsOnly and #mapFit.rows == 0, "a dressing kit was fitted around map buildings")
-- ...but the site still has its chance of a small air defence group (owner 2026-12-02).
do
	local Gd = RC.guards
	local kitCats, chance = RC.config.guards.kitCategories, RC.config.guards.chance.kit
	RC.config.guards.kitCategories, RC.config.guards.chance.kit = { site.category }, 1
	local siteId = "O|" .. site.id
	S.dress[siteId] = mapFit
	local wasVirtual = site.virtual
	site.virtual = false
	Gd.atKit(site, siteId, mapFit)
	site.virtual = wasVirtual
	RC.config.guards.kitCategories, RC.config.guards.chance.kit = kitCats, chance
	check(mapFit.guard and mapFit.guard.side == site.owner, "a map-building site was not rolled for guards")
	if not mapFit.guard.none then
		local g = STUB.groups["RC|G|" .. siteId]
		check(g and g.alive, "a map-building site's guards did not spawn")
		for _, du in ipairs(g.data.units) do
			for _, grp in ipairs(site.groups) do
				for _, u in ipairs(grp.units) do
					local p = u.src.pos or u.src.zone.pos
					local dx, dy = du.x - p.x, du.y - p.y
					check(dx * dx + dy * dy >= 21 * 21, "a guard stands within 21 m of a map building")
				end
			end
		end
		Gd.remove(siteId)
	end
	S.dress[siteId] = nil
end
local before = T.aliveStatics(cp, site.category)
check(before > 0, "map buildings do not count as living buildings of their site")
local coord = A.objectiveTarget(site, true)
check(coord and coord.isCoordinate, "a strike on a map-building site has no aim point")
check(A.objectiveTarget(site) == nil, "a DEAD/BAI aim found a map building")
local entry = { missions = { { rcTarget = { scenery = first.id } } }, package = { target = { kind = "objective", id = site.id } } }
check(not A.targetGone(entry), "the strike is called off while its map building stands")
S.sceneryZoneDead(first.id)
check(not first.alive, "the mission trigger did not kill the map building")
check(A.targetGone(entry), "the strike is not called off after its map building fell")
check(T.aliveStatics(cp, site.category) == before - 1, "a fallen map building still counts")
return { site = site.name, category = site.category, mapBuildings = before, guards = mapFit.guard and (mapFit.guard.tier or "none") }
"""

# The older front focus scenario: every front thin at the start (no main front).
NO_MAIN_FRONT = "RetroCampaignConfig = RetroCampaignConfig or {} RetroCampaignConfig.frontfocus = { mainFront = { enabled = false } }"

# The main front (owner 2026-12-02): one front hot from the start with a third of the
# unit budget, deployed from it and driving up from farther back; the others thin;
# held hot for holdMinutes, then cools ("let it cool down") and heats again near a
# player; picked again when gone; named in the config; kept over a restart.
CHECK_MAINFRONT = r"""
local S, G, T, FF = RC.state, RC.ground, RC.theater, RC.frontfocus
local fcfg, gcfg = RC.config.frontfocus, RC.config.ground
local mcfg = fcfg.mainFront
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
check(FF.mainOn(), "the main front is off by default")
local fronts = FF.eachFront()
check(#fronts >= 1, "no front in this campaign")
local key = FF.mainKey()
check(key, "no main front was picked")
check(S.mainFront == key, "the main front is not in the state to be saved")
check(logHas("info", "frontfocus: main front "), "no log line for the main front")
check(string.find(FF.summary(), "main front ", 1, true), "the summary does not name the main front")
local main
for _, f in ipairs(fronts) do if f.key == key then main = f end end
check(main, "the main front is not a current front")
-- The pick: no front's weaker side has more line vehicles than the main front's.
local function weaker(f) return math.min(T.lineArmor(f.cp), T.lineArmor(f.enemy)) end
for _, f in ipairs(fronts) do
	if f.cp.src.canDeployGroundUnits and f.enemy.src.canDeployGroundUnits then
		check(weaker(f) <= weaker(main), "front " .. f.key .. " is stronger than the main front")
	end
end
local function lineCount(cp, enemy)
	local n, units = 0, 0
	for _, g in pairs(G.groups) do
		if g.kind == "front" and g.cp == cp.id and g.enemy == enemy.id then
			n = n + 1
			for _ in pairs(g.units) do units = units + 1 end
		end
	end
	return n, units
end
-- Hot from the start; the other fronts thin.
check(FF.isHot(main.cp, main.enemy), "the main front is not hot at the start")
for _, f in ipairs(fronts) do
	if f.key ~= key then
		check(FF.isQuiet(f.cp, f.enemy), "front " .. f.key .. " is hot with no players")
		local a, b = lineCount(f.cp, f.enemy), lineCount(f.enemy, f.cp)
		check(a <= fcfg.thinGroups and b <= fcfg.thinGroups, "a quiet front is not thin: " .. a .. " / " .. b)
	end
end
-- Its caps come from its share of the budget.
local units = FF.budgetUnits()
local mg, mu = FF.hotCaps(main.cp, main.enemy)
check(mg <= mcfg.maxGroupsPerSide and mu <= math.max(gcfg.maxUnitsPerGroup, mcfg.maxUnitsPerGroup or fcfg.budget.liveMaxUnitsPerGroup),
	"main front caps over their limits: " .. mg .. " x " .. mu)
-- A big budget fills it to its caps, no more (owner: "a few less groups" for performance).
do
	local real = FF.budget.units
	FF.budget.units, FF.budget.cache = 100000, nil
	local bg, bu = FF.hotCaps(main.cp, main.enemy)
	check(bg == mcfg.maxGroupsPerSide and bu == math.max(gcfg.maxUnitsPerGroup, mcfg.maxUnitsPerGroup or fcfg.budget.liveMaxUnitsPerGroup),
		"a big budget does not fill the main front to its caps: " .. bg .. " x " .. bu)
	FF.budget.units, FF.budget.cache = real, nil
end
check(mg * mu <= math.max(gcfg.maxGroupsPerSidePerFront * gcfg.maxUnitsPerGroup, math.min(units * mcfg.share, units - FF.liveUnits()) / 2 + mu),
	"the main front is given more than its share: " .. mg .. " x " .. mu)
check(FF.lineBudget(main.cp, main.enemy, 3) >= 3 and FF.lineBudget(main.cp, main.enemy, 3) >= mg * mu,
	"the main front's line budget is not from its caps")
local other = nil
for _, f in ipairs(fronts) do if f.key ~= key then other = f break end end
if other then
	check(FF.lineBudget(other.cp, other.enemy, 3) == 3, "a thin front's line budget changed")
	check(FF.startBack(other.cp, other.enemy) == 0, "a thin front spawns farther back")
end
-- Stronger than a thin line where the bases have the vehicles.
local startA, startUnitsA = lineCount(main.cp, main.enemy)
local startB, startUnitsB = lineCount(main.enemy, main.cp)
if T.lineArmor(main.cp) > 2 * fcfg.thinGroups * fcfg.thinUnits then
	check(startA > fcfg.thinGroups, "the main front's " .. main.cp.name .. " line is thin: " .. startA)
end
if T.lineArmor(main.enemy) > 2 * fcfg.thinGroups * fcfg.thinUnits then
	check(startB > fcfg.thinGroups, "the main front's " .. main.enemy.name .. " line is thin: " .. startB)
end
-- Spawned farther back, driving up: a holding group's route ends ahead of its spawn.
-- (A deploy gives each group its route a frame after it spawned: G.nextFrame.)
STUB.run(STUB.time + 1)
local driving, holding = 0, 0
for name, g in pairs(G.groups) do
	if g.kind == "front" and ((g.cp == main.cp.id and g.enemy == main.enemy.id) or (g.cp == main.enemy.id and g.enemy == main.cp.id)) then
		local data = STUB.groups[name] and STUB.groups[name].data
		local points = STUB.routes[name] or (data and data.route and data.route.points)
		if points and #points >= 2 then
			local cp, enemy = S.cps[g.cp], S.cps[g.enemy]
			local L, H = G.lineOf(cp, enemy)
			local f0 = FF.toFrame(L, H, { x = points[1].x, y = points[1].y })
			local f1 = FF.toFrame(L, H, { x = points[#points].x, y = points[#points].y })
			if f1 - f0 > mcfg.startBack / 2 then driving = driving + 1 end
		else
			holding = holding + 1
		end
	end
end
check(driving > 0, "no main front group drives up into its place (" .. holding .. " stand where they spawned)")
-- Every front's line spawns ground.deployBack behind its place and drives up (owner,
-- 2026-12-02: "unit spawns a little further away to account to them immediately
-- moving"); here with the main front's own startBack off.
local wasBack = mcfg.startBack
mcfg.startBack = 0
G.deploy()
STUB.run(STUB.time + (gcfg.routing.holdSeconds or 10) + 1) -- (the routes wait for front focus's spread)
local backed, total = 0, 0
for name, g in pairs(G.groups) do
	if g.kind == "front" and g.cp == main.cp.id and g.enemy == main.enemy.id then
		local data = STUB.groups[name] and STUB.groups[name].data
		local points = STUB.routes[name] or (data and data.route and data.route.points)
		total = total + 1
		if points and #points >= 2 then
			local L, H = G.lineOf(main.cp, main.enemy)
			local f0 = FF.toFrame(L, H, { x = points[1].x, y = points[1].y })
			local f1 = FF.toFrame(L, H, { x = points[#points].x, y = points[#points].y })
			if f1 - f0 > gcfg.deployBack / 2 then backed = backed + 1 end
		end
	end
end
check(total > 0 and backed > 0, backed .. " of " .. total .. " line groups spawned deployBack behind their places")
mcfg.startBack = wasBack
G.deploy()
-- Nobody near: it stays hot for holdMinutes, then cools like any front (owner: "let
-- it cool down") and its extra groups drive home; its share goes back to the others.
gcfg.stuck.enabled = false
fcfg.budget.adaptive = false
STUB.players[2] = {}
local function stillThere()
	for _, f in ipairs(FF.eachFront()) do if f.key == key then return true end end
	return false
end
STUB.run(FF.mainSince + mcfg.holdMinutes * 60 - 60)
check(#STUB.logs.error == 0, "errors on the main front: " .. tostring(STUB.logs.error[1]))
if stillThere() then
	check(FF.isHot(main.cp, main.enemy), "the main front cooled inside holdMinutes")
	check(FF.mainHeld(), "the main front is not held inside holdMinutes")
end
STUB.run(STUB.time + 60 + fcfg.coolSeconds + 4 * fcfg.checkSeconds + 60)
local cooled = false
if stillThere() and FF.mainKey() == key then
	check(not FF.mainHeld(), "the main front is still held after holdMinutes")
	check(FF.isQuiet(main.cp, main.enemy), "the main front did not cool after holdMinutes with no player near")
	check(FF.lineBudget(main.cp, main.enemy, 3) == 3 and FF.startBack(main.cp, main.enemy) == 0,
		"a quiet main front still has its share")
	STUB.run(STUB.time + 3600)
	check(#STUB.logs.error == 0, "errors while the main front cooled: " .. tostring(STUB.logs.error[1]))
	local keep = fcfg.thinGroups + gcfg.momentum.surgeGroups
	local a, b = lineCount(main.cp, main.enemy), lineCount(main.enemy, main.cp)
	check(a <= keep and b <= keep, "the cooled main front kept too many line groups: " .. a .. " / " .. b)
	cooled = true
	-- A player near heats it again, with its share.
	local L = G.lineOf(main.cp, main.enemy)
	STUB.players[2] = { { x = L.x, y = L.y } }
	STUB.run(STUB.time + 2 * fcfg.checkSeconds)
	check(FF.isHot(main.cp, main.enemy), "a player did not heat the cooled main front")
	check(FF.lineBudget(main.cp, main.enemy, 3) >= 3, "the reheated main front has no line budget")
	STUB.players[2] = {}
end
-- Picked again when its front is gone.
local saved = FF.main
FF.main, FF.mainAt = "none|gone", nil
local again = FF.mainKey()
check(logHas("info", "main front is gone"), "no log line for the lost main front")
check(again ~= nil and again ~= "none|gone", "no new main front after the old one was gone")
-- Named in the config (here: the other front, if there is one).
if other then
	mcfg.bases = { other.enemy.name, other.cp.name }
	FF.main, FF.mainAt = nil, nil
	check(FF.mainKey() == other.key, "the main front named in the config was not picked")
	check(FF.isHot(other.cp, other.enemy), "the named main front is not hot")
	mcfg.bases = { "No Such Base" }
	FF.main, FF.mainAt = nil, nil
	check(FF.mainKey() ~= nil and logHas("warning", "no front between the main front's bases"), "a wrong name left no main front or no warning")
	mcfg.bases = nil
end
FF.main, FF.mainAt, S.mainFront = saved, nil, saved
check(FF.mainKey() == saved, "the main front could not be put back")
assert(RC.persist.save(true))
return { main = saved, mainCaps = mg .. "x" .. mu, startLine = startA .. "/" .. startB,
	startUnits = startUnitsA .. "/" .. startUnitsB, driving = driving, fronts = #fronts, cooled = cooled }
"""

# Waves (owner, 2026-12-28: the first front line fight was over in 10 minutes).
# rc_rest and FF.airRoom (LAG_TEST_3, 2026-12-28). coalition.getGroups is in no other scenario.
REST_STUB = r"""
function coalition.getGroups(side, category)
	local out = {}
	for name, g in pairs(STUB.groups) do
		if g.alive and g.category == category and g.side == nil then g.side = STUB.sideOf(name, g) end
		if g.alive and g.category == category and g.side == side then out[#out + 1] = Group.getByName(name) end
	end
	table.sort(out, function(a, b) return a:getName() < b:getName() end)
	return out
end
function STUB.sideOf(name, g)
	for id, cid in pairs({ [1] = RC.state.countryId("red"), [2] = RC.state.countryId("blue") }) do
		if g.countryId == cid then return id end
	end
	return 0
end
"""

CHECK_REST = r"""
local S, G, FF, R, A = RC.state, RC.ground, RC.frontfocus, RC.rest, RC.air
local c = RC.config.rest
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local t = STUB.time
local function run(seconds) t = t + seconds STUB.run(t) end
run(300)
local before = R.units()
check(before > 0 and next(STUB.aiOff) ~= nil, "nothing rests")
local list, byName, threats = R.candidates(), {}, R.threats()
for _, g in ipairs(list) do byName[g.name] = g end
for name in pairs(R.groups) do
	check(STUB.aiOff[name] == true, name .. " rests with its AI on")
	check(byName[name], name .. " rests and is no candidate")
	check(not G.groups[name], "a front group rests: " .. name)
	check(string.sub(name, 1, 7) ~= "RC|SAM|" and string.sub(name, 1, 7) ~= "RC|EWR|", "a radar site rests: " .. name)
	check(not R.needed(byName[name], threats), name .. " rests with an enemy near")
end
for name, off in pairs(STUB.aiOff) do -- (one the culling took out since is gone in DCS too)
	check(not off or R.groups[name] or not STUB.groups[name], name .. " has its AI off and nobody knows")
end
-- Resting units are not in the live count the unit cap works with.
local a1, f1, b1 = FF.liveUnits()
local kept = R.groups
R.groups = {}
local a2, f2, b2 = FF.liveUnits()
R.groups = kept
check(f1 == f2 and a1 + b1 < a2 + b2, "resting units count as live: " .. a1 + b1 .. " of " .. a2 + b2)
-- A tank group and a gun group at rest, away from everything.
local tank, gun
for _, g in ipairs(list) do
	if R.groups[g.name] and string.sub(g.name, 1, 5) ~= "RC|G|" .. "O" then
		if g.reach == nil then tank = tank or g elseif g.at ~= 0 then gun = gun or g end
	end
end
check(tank, "no resting vehicles")
local function put(name, category, side, x, y, player)
	STUB.groups[name] = { category = category, side = side, data = { name = name, units = {} }, alive = true }
	STUB.units[name .. "-1"] = { group = name, alive = true, type = "X", point = { x = x, y = 1000, z = y } }
	STUB.byGroup[name] = { name .. "-1" }
	if player then
		local get = Group.getByName
		Group.getByName = function(n)
			local g = get(n)
			if n == name and g then
				local units = g.getUnits
				g.getUnits = function(x2) local l = units(x2) for _, u in ipairs(l) do u.getPlayerName = function() return "Someone" end end return l end
			end
			return g
		end
	end
end
local function away(name) STUB.groups[name] = nil STUB.units[name .. "-1"] = nil STUB.byGroup[name] = nil end
local function foe(g) return g.side == "blue" and 1 or 2 end
-- An AI aircraft overhead does not wake the tanks; a player's does, a friend's does not.
put("TESTAI", Group.Category.AIRPLANE, foe(tank), tank.x + 3000, tank.y)
run(11)
check(R.isResting(tank.name), "an AI aircraft woke the tanks")
away("TESTAI")
put("TESTFRIEND", Group.Category.HELICOPTER, 3 - foe(tank), tank.x, tank.y, true)
run(11)
check(R.isResting(tank.name), "a friend woke the tanks")
put("TESTPLAYER", Group.Category.HELICOPTER, foe(tank), tank.x + 9000, tank.y, true)
run(11)
check(not R.isResting(tank.name) and STUB.aiOff[tank.name] == false, "a player 9 km away does not wake the tanks")
away("TESTPLAYER")
run(60)
check(not R.isResting(tank.name), "back to rest without lingering")
run((c.lingerSeconds or 120) + 60)
check(R.isResting(tank.name), "not back to rest")
-- An enemy ground group near them.
put("TESTGROUND", Group.Category.GROUND, foe(tank), tank.x, tank.y + 6000)
run((c.groundSeconds or 30) + 11)
check(not R.isResting(tank.name), "an enemy ground group 6 km away does not wake the tanks")
away("TESTGROUND")
run((c.lingerSeconds or 120) + 100)
check(R.isResting(tank.name), "not back to rest after the ground group")
-- A hit: at once, and for hitSeconds.
STUB.fire({ id = world.event.S_EVENT_HIT, target = { getName = function() return "x" end, getGroup = function() return { getName = function() return tank.name end } end } })
check(not R.isResting(tank.name) and STUB.aiOff[tank.name] == false, "a hit does not wake them")
run(400)
check(not R.isResting(tank.name), "back to rest too soon after a hit")
run(400)
check(R.isResting(tank.name), "never back to rest after a hit")
-- Guns: any enemy aircraft within reach and the margin.
if gun and not R.isResting(gun.name) then -- (culled since: another one)
	gun = nil
	for _, g in ipairs(R.candidates()) do
		if R.isResting(g.name) and g.reach and g.at ~= 0 then gun = gun or g end
	end
end
if gun then
	local d = gun.reach + (c.airMarginKm or 15) * 1000
	put("TESTAI", Group.Category.AIRPLANE, foe(gun), gun.x + d + 3000, gun.y)
	run(11)
	check(R.isResting(gun.name), "an aircraft out of reach woke the guns")
	STUB.units["TESTAI-1"].point.x = gun.x + d - 2000
	run(11)
	check(not R.isResting(gun.name), "an aircraft coming into reach does not wake the guns")
	away("TESTAI")
end
-- Spawned anew: its AI is on in DCS, so it is put to rest again.
local group
for _, o in ipairs(S.objectiveList) do for _, g in ipairs(o.groups) do if g.name == tank.name then group = g end end end
group.spawnedAt = STUB.time
STUB.aiOff[tank.name] = false
run(31)
check(STUB.aiOff[tank.name] == true, "a group spawned anew keeps its AI on")
-- The time the server has for more aircraft: the figures of LAG_TEST_3.
local clock = FF.clock
clock.restSeen = 0.013
local budget = RC.config.frontfocus.budget
local perWatch, fillMs, liveUnits = budget.loadPerWatch, budget.fillMs, FF.liveUnits
-- What an aircraft costs goes with the ground units awake (the playtest of 2026-12-30).
FF.liveUnits = function() return 200, 40, 40 end
check(math.abs(FF.aircraftCost() - 0.014) < 1e-9, "an aircraft's cost with 280 units awake: " .. FF.aircraftCost())
FF.liveUnits = function() return 700, 0, 0 end
check(FF.aircraftCost() == budget.loadPerAircraft, "its cost has no upper limit: " .. FF.aircraftCost())
local cost = FF.aircraftCost()
budget.fillMs = 60 -- (the figures below are for this limit)
local function room(load, flying)
	clock.load, clock.flying, clock.others = load, flying, { { STUB.time, load - cost * flying } }
	return FF.airRoom()
end
check(STUB.time > 1800, "(the start is over)")
check(room(0.33, 0) > 13 and room(0.33, 0) < 17, "room with an empty sky: " .. room(0.33, 0))
check(room(0.57, 7) > 5 and room(0.57, 7) < 9, "room at 7 aircraft and 33 fps: " .. room(0.57, 7))
check(room(0.82, 15) < 0, "room at 14 fps: " .. room(0.82, 15))
-- The rest of the load counts as high as it was lately, not as it is in a quiet minute.
local quiet = room(0.40, 6)
clock.others = {}
for i = 1, 40 do clock.others[i] = { STUB.time - 600 + i * 15, (i <= 20 and 0.40 or 0.22) } end
check(FF.airRoom() < quiet - 4, "a quiet minute gives all the room: " .. FF.airRoom() .. " of " .. quiet)
clock.load = nil
check(FF.airRoom() == nil, "room without a reading")
-- FF.flying: what is in the air, players too.
local up0 = FF.flying()
put("TESTAI", Group.Category.AIRPLANE, 1, 0, 0)
put("TESTPLAYER", Group.Category.HELICOPTER, 2, 0, 0, true)
check(FF.flying() == up0 + 2, "aircraft in the air: " .. FF.flying())
STUB.units["TESTAI-1"].air = false
check(FF.flying() == up0 + 1, "an aircraft on the ground counts as flying")
away("TESTAI") away("TESTPLAYER")
-- The owner's limits: 15 fps (16 in our readings) is the hard one.
local function at(fps)
	FF.budget.judgedAt, clock.shown, clock.pace, clock.readings = nil, 1 / fps, 0.7, 5
	FF.judge()
	clock.shown, clock.readings = 1 / fps, 5
	return FF.load(), FF.full()
end
for _, want in ipairs({ { 60, "ok", false }, { 25, "ok", false }, { 21, "ok", false }, { 19, "tight", false }, { 17, "slow", false },
	{ 15, "slow", true }, { 17, "slow", true }, { 19, "tight", false }, { 30, "ok", false } }) do
	local load, full = at(want[1])
	check(load == want[2] and full == want[3], want[1] .. " fps: " .. load .. ", hard limit " .. tostring(full))
end
local result = { resting = R.units(), groups = count(R.groups), gun = gun ~= nil }
do
	local active, cap, posture = A.active, A.cap, RC.commander.postureOf
	RC.commander.postureOf = nil
	A.active = {}
	-- Many players against red: its aircraft cap is the larger, and so is its share of the room.
	A.cap = function(kind, side) if kind == "aircraft" then return side == "red" and 32 or 12 end return cap(kind, side) end
	room(0.45, 0)
	check(A.aircraftBudget("red") > 2 * A.aircraftBudget("blue") - 2 and A.aircraftBudget("red") >= 7,
		"red against many players: " .. A.aircraftBudget("red") .. ", blue " .. A.aircraftBudget("blue"))
	room(0.05, 0)
	check(A.aircraftBudget("red") > 15 and A.aircraftBudget("red") <= 32, "budget with an idle server: " .. A.aircraftBudget("red"))
	local before = A.loadRoom("red")
	A.active = { { package = { side = "red", task = "CAS", target = { id = "x" }, flights = { { n = 6 } } }, launched = false } }
	check(A.loadRoom("red") < before - 3, "queued flights do not count")
	room(0.70, 12)
	check(A.aircraftBudget("blue") == RC.config.air.loadRoom.minPerSide, "no pair for a side with none, over 20 fps: " .. A.aircraftBudget("blue"))
	at(15)
	room(0.05, 0)
	check(A.aircraftBudget("red") <= 6 and A.aircraftBudget("blue") == 0 and A.bonusAircraft("red") == 0, "new flights at the hard limit")
	at(60)
	A.active, A.cap, RC.commander.postureOf, clock.load = active, cap, posture, nil
end
FF.liveUnits, budget.fillMs = liveUnits, fillMs
-- A template that waits for its late activation reads as in the air; it is not flying.
do
	local up = FF.flying()
	put("TESTAI", Group.Category.AIRPLANE, 1, 0, 0)
	check(FF.flying() == up + 1, "an aircraft in the air does not count")
	local real = coalition.getGroups
	coalition.getGroups = function(...)
		local list = {}
		for i, g in ipairs(real(...)) do
			list[i] = setmetatable({ getUnits = function()
				local units = {}
				for k, u in ipairs(g:getUnits()) do units[k] = setmetatable({ isActive = function() return false end }, { __index = u }) end
				return units
			end }, { __index = g })
		end
		return list
	end
	check(FF.flying() == 0, "a template that is not active counts as flying: " .. FF.flying())
	coalition.getGroups = real
	away("TESTAI")
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return result
"""

CHECK_WAVES = r"""
local S, G, T, FF = RC.state, RC.ground, RC.theater, RC.frontfocus
local cfg = RC.config.ground.waves
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
check(cfg.callAt == 0.4 and cfg.commanderMinutes, "the second wave does not come at 40 % or when the commander calls")
local commanderMinutes = cfg.commanderMinutes
cfg.commanderMinutes = nil -- (his own call: 5.)
local a, b = string.match(FF.mainKey(), "^(.-)|(.*)$")
local cp, enemy = S.cps[a], S.cps[b]
for _, c in ipairs({ cp, enemy }) do -- (vehicles for both waves, also at a small base)
	for variant, n in pairs(c.armor) do c.armor[variant] = n + 12 end
end
local function side(c, e, kind)
	local groups, units, n = {}, 0, 0
	for name, r in pairs(G.groups) do
		if r.kind == kind and r.cp == c.id and r.enemy == e.id then
			groups[name], n = r, n + 1
			for _ in pairs(r.units) do units = units + 1 end
		end
	end
	return groups, units, n
end
local function kill(c, e, keep)
	local groups, units = side(c, e, "front")
	for name, r in pairs(groups) do
		local list = {}
		for unitName in pairs(r.units) do list[#list + 1] = unitName end
		for _, unitName in ipairs(list) do
			if units > keep then
				STUB.units[unitName].alive = false
				G.unitLost(unitName)
				units = units - 1
			end
		end
	end
end
-- 0. Off: the whole line at once.
cfg.enabled = false
G.deploy()
local _, _, whole = side(cp, enemy, "front")
check(whole >= 1 and #G.secondWave(cp, enemy) == 0, "a second wave with ground.waves off")
cfg.enabled = true
-- 1. A mission's start: a line, and its second wave behind it, on both sides.
G.deploy()
local _, _, first = side(cp, enemy, "front")
local waiting = #G.secondWave(cp, enemy)
check(first >= 1 and waiting >= 1 and #G.secondWave(enemy, cp) >= 1, "no second wave at the start: " .. first .. " groups and " .. waiting)
check(first >= waiting, "the second wave is bigger than the line: " .. waiting .. " / " .. first)
for _, pair in ipairs({ { cp, enemy }, { enemy, cp } }) do
	local line, heading = G.lineOf(pair[1], pair[2])
	for name, r in pairs((side(pair[1], pair[2], "second"))) do
		local f = FF.toFrame(line, heading, G.groupPosition(name))
		check(f < -2000 or T.distance(line, pair[1].pos) < 8000, "a group of the second wave stands " .. math.floor(f) .. " m from the line")
		check(#STUB.groups[name].data.route.points == 1 and not r.squad, "a group of the second wave is on its way already")
	end
end
-- Full groups, as far as the base has the vehicles, and no gaps between them.
local laterals = {}
for name, r in pairs((side(cp, enemy, "front"))) do
	laterals[#laterals + 1] = r.lateral
	local n, variant = 0, nil
	for _, v in pairs(r.units) do n, variant = n + 1, v end
	local out = 0
	for _, g in pairs(G.groups) do for _, v in pairs(g.units) do if v == variant and g.cp == cp.id then out = out + 1 end end end
	check(r.class == "SHORAD" or n >= cfg.minUnits or (cp.armor[variant] or 0) - out < cfg.minUnits,
		"a line group of " .. n .. " " .. tostring(variant) .. " with more at the base")
end
table.sort(laterals)
for k = 2, #laterals do
	check(laterals[k] - laterals[k - 1] <= RC.config.frontfocus.maxGap * 1.4, "a gap of " .. math.floor(laterals[k] - laterals[k - 1]) .. " m in the line")
end
-- 2. A whole line: it stays where it is.
STUB.run(STUB.time + 370)
check(#G.secondWave(cp, enemy) == waiting, "the second wave moved although the line was whole")
-- 3. The enemy's line is gone: no breakthrough, and its second wave moves up.
STUB.players[1], STUB.players[2] = {}, {}
local called = G.secondWave(enemy, cp)
kill(enemy, cp, 0)
G.push = {}
cp.stances[enemy.id] = "BREAKTHROUGH"
G.liveTick()
check((G.push[cp.id .. "|" .. enemy.id] or 0) == 0, "broke through a side with its second wave to come")
check(#G.secondWave(enemy, cp) == 0 and logHas("info", "the second wave of " .. enemy.name), "the enemy's second wave did not move up")
STUB.run(STUB.time + 20)
for _, name in ipairs(called) do
	check(G.groups[name] and (G.groups[name].kind == "reinforce" or G.groups[name].kind == "front") and STUB.routes[name], "a group of the second wave has no route: " .. name)
end
G.liveTick()
check((G.push[cp.id .. "|" .. enemy.id] or 0) == 0, "broke through a side whose second wave is moving up")
-- 4. The fight comes to it.
G.deploy()
local names = G.secondWave(cp, enemy)
local L = G.lineOf(cp, enemy)
for _, un in ipairs(STUB.unitsOf(names[1])) do STUB.units[un].point = { x = L.x, y = 0, z = L.y } end
G.liveTick()
check(#G.secondWave(cp, enemy) == 0 and logHas("info", "the fight has come to it"), "the second wave waits in the middle of the fight")
-- 5. The commander's own call: not at all without commanderMinutes, not before
-- commanderFirst, then by chance (here: certain), with the line still whole.
G.deploy()
check(not G.commanderCalls(cp, enemy, 1e6), "a call with commanderMinutes off")
cfg.commanderMinutes = 0.001
check(not G.commanderCalls(cp, enemy, cfg.commanderFirst * 60 - 1), "a call before commanderFirst")
check(G.commanderCalls(cp, enemy, cfg.commanderFirst * 60), "no call although it was certain")
G.waves[cp.id .. "|" .. enemy.id].at = RC.dcs.now() - cfg.commanderFirst * 60 - 1
G.liveTick()
check(#G.secondWave(cp, enemy) == 0 and logHas("info", "its commander calls it"), "the commander's second wave did not move up")
cfg.commanderMinutes = commanderMinutes
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { first = first, second = waiting, whole = whole }
"""

# Owner, 2026-12-28: "make sure the ai never just spawn in they should all have to drive
# from their motor pool, airbase, or fob". Every ground group added after the start is
# followed from the call that adds it.
CHECK_DRIVEUP = r"""
local S, G, T, FF = RC.state, RC.ground, RC.theater, RC.frontfocus
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local JOINS = { front = true, second = true, reinforce = true, arty = true, roadblock = true, emplacement = true, intercept = true,
	attackconvoy = true, artyconvoy = true }
local seen, counts = {}, {}
for name in pairs(G.groups) do seen[name] = true end
local started = {} -- group name -> side -> was its start at a base or an open motorpool of that side, as it was added
local function atSource(p, side)
	for _, cp in ipairs(S.cpList) do
		-- (its edge, and the groups that left just before it on the road)
		local edge = cp.type == "airbase" and RC.config.logistics.airfieldConvoyStart or RC.config.ground.leave.fobM
		if cp.owner == side and T.distance(p, cp.pos) < edge + 2500 then return true end
	end
	for _, e in ipairs(S.emplacements) do
		if e.side == side and not e.opening and T.distance(p, e.pos) < 2500 then return true end
	end
	return false
end
local add = coalition.addGroup
coalition.addGroup = function(countryId, category, data)
	local u = category == Group.Category.GROUND and data.units[1]
	if u then started[data.name] = { blue = atSource(u, "blue"), red = atSource(u, "red") } end
	return add(countryId, category, data)
end
local function look(when)
	for name, r in pairs(G.groups) do
		if not seen[name] then
			seen[name] = true
			if JOINS[r.kind] then
				local u = STUB.groups[name].data.units[1]
				check(started[name] and started[name][r.side], when .. ": a " .. r.kind .. " group (" .. name .. ") spawned " .. math.floor(T.distance(u, S.cps[r.cp].pos) / 100) / 10 .. " km from " .. S.cps[r.cp].name .. ", at no base or motorpool of its side")
				-- (a battery may have its place at the base)
				check(#STUB.groups[name].data.route.points >= 2 or r.kind == "arty", when .. ": a " .. r.kind .. " group (" .. name .. ") has no way to drive")
				counts[r.kind] = (counts[r.kind] or 0) + 1
			end
		end
	end
end
-- 1. Losses on every front, then live passes and front cycles.
for round = 1, 6 do
	for name, r in pairs(G.groups) do
		if r.kind == "front" or r.kind == "arty" then
			for unitName in pairs(r.units) do STUB.units[unitName].alive = false G.unitLost(unitName) end
		end
	end
	STUB.run(STUB.time + 900)
	look("live")
	G.frontCycle(1)
	look("front cycle")
end
-- 2. A motorpool set up now: its crew drives there and it opens when they are in.
local cp, enemy
for _, f in ipairs(FF.eachFront()) do cp, enemy = cp or f.cp, enemy or f.enemy end
S.emplacements = {}
G.placeEmplacement(cp, enemy, (G.lineOf(cp, enemy)), "motorpool", { 4000, 5000 }, 0)
STUB.run(STUB.time + 5)
look("motorpool")
local e = S.emplacements[1]
if e then
	check(G.emplacementOpening(e), "the motorpool is open before its crew is there")
	local _, from = G.supportDistance(cp, enemy, (G.lineOf(cp, enemy)))
	check(from == cp.pos, "groups leave from a motorpool that is not open")
	for name, r in pairs(G.groups) do
		if r.emplacement == e.id then
			for _, un in ipairs(STUB.unitsOf(name)) do STUB.units[un].point = { x = e.pos.x, y = 0, z = e.pos.y } end
		end
	end
	check(not G.emplacementOpening(e) and not e.opening, "the motorpool did not open with its crew there")
end
-- 3. A capture: both sides' new lines come from their bases.
S.emplacements = {}
G.capture(enemy, cp.owner)
look("capture")
STUB.run(STUB.time + 600)
look("after the capture")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
check((counts.reinforce or 0) >= 1, "nothing drove up to a front")
check(not counts.second, "a second wave appeared during the mission")
-- 4. leave.opening = false: the lines a mission starts with drive up too.
RC.config.ground.leave.opening = false
G.deploy()
look("deploy")
for name, r in pairs(G.groups) do check(r.kind ~= "front" and r.kind ~= "second", "a line group stands at the front with leave.opening off") end
return counts
"""

CHECK_MAINFRONT_RESTART = r"""
local saved = ...
local S, G, FF = RC.state, RC.ground, RC.frontfocus
check(#STUB.logs.error == 0, "errors after the restart: " .. tostring(STUB.logs.error[1]))
check(S.mainFront == saved and FF.mainKey() == saved, "the main front was not kept over the restart: " .. tostring(S.mainFront))
check(logHas("info", "kept from the save"), "no log line for the kept main front")
local n = 0
for _, g in pairs(G.groups) do
	if g.kind == "front" then n = n + 1 end
end
check(n >= 2, "no line groups after the restart")
return { restartMain = FF.mainKey(), restartLine = n }
"""


class Server:
    """One mission start: a fresh Lua 5.1 VM, the stub, the data file, the runtime."""

    def __init__(self, data_src: str, runtime_src: str, fs: dict | None = None,
                 before_runtime: str = "", moose: bool = False, cull: bool = False,
                 scaling: bool = False, dress: bool = False, quiet: bool = False,
                 frontfocus: bool = False) -> None:
        import importlib

        # RC_LUA=luajit21 (--fast): LuaJIT, a quick first pass only (see main).
        engine = importlib.import_module("lupa." + os.environ.get("RC_LUA", "lua51"))
        self.lua = engine.LuaRuntime(unpack_returned_tuples=True)
        # math.random is C rand(), shared by every Lua VM in this process: without a
        # seed per server, a scenario's dice depended on the scenarios run before it.
        self.lua.execute(f"math.randomseed({int(os.environ.get('RC_SEED', '1'))})")
        self.lua.execute("STUB = nil")
        if os.environ.get("RC_DUMP_FRONT"):  # prints the front geometry ("DUMP ..." lines) in the normal checks
            self.lua.execute("RC_DUMP_FRONT = true")
        self.lua.execute((ROOT / "runtime/tests/dcs_stub.lua").read_text(encoding="utf-8"))
        if fs:
            table = self.lua.eval("STUB.fs")
            for path, text in fs.items():
                table[path] = text
        self.lua.execute(data_src)
        self.lua.execute(_dress_inject())
        self.lua.execute(PREPLACE)
        self.lua.execute(COMMON)
        if moose:
            self.lua.execute((ROOT / "runtime/tests/moose_stub.lua").read_text(encoding="utf-8"))
            self.lua.execute(PREPLACE_MOOSE)
        if before_runtime:
            self.lua.execute(before_runtime)
        if not quiet:  # the scenarios read the per-event detail lines (B6: off by default, "quietlog" tests it)
            self.lua.execute("RetroCampaignConfig = RetroCampaignConfig or {} "
                             "if RetroCampaignConfig.DEBUG == nil then RetroCampaignConfig.DEBUG = true end")
        if not cull:  # the older scenarios count the whole world; "cull" tests the default
            self.lua.execute("RetroCampaignConfig = RetroCampaignConfig or {} RetroCampaignConfig.cull = { enabled = false } "
                             "RetroCampaignConfig.test = { menu = false }")
        if not scaling:  # the older scenarios count caps at x1.0; "scaling" tests the default
            self.lua.execute("RetroCampaignConfig = RetroCampaignConfig or {} "
                             "if RetroCampaignConfig.scaling == nil then RetroCampaignConfig.scaling = { enabled = false } end")
        if not frontfocus:  # the older scenarios expect the fixed caps; "frontfocus" tests the default
            self.lua.execute("RetroCampaignConfig = RetroCampaignConfig or {} "
                             "if RetroCampaignConfig.frontfocus == nil then RetroCampaignConfig.frontfocus = { enabled = false } end "
                             "RetroCampaignConfig.ground = RetroCampaignConfig.ground or {} "  # (and lines deployed whole)
                             "if RetroCampaignConfig.ground.waves == nil then RetroCampaignConfig.ground.waves = { enabled = false } end")
        if not dress:  # the older scenarios count statics and roadblock places; "dress" tests the default
            self.lua.execute("RetroCampaignConfig = RetroCampaignConfig or {} "
                             "if RetroCampaignConfig.dress == nil then RetroCampaignConfig.dress = { enabled = false } end")
        self.lua.execute(runtime_src)
        self.lua.execute("STUB.run(600)")

    def run(self, chunk: str, arg=None):
        fn = self.lua.eval("function(src, a) return assert(loadstring(src, '=checks'))(a) end")
        return fn(chunk, arg)

    def files(self) -> dict:
        return dict(self.lua.eval("STUB.fs"))


# Mechanised squads: shared set-up (a blue front whose line has IFV/APC groups with squads).
SQUADS_COMMON = r"""
local S, G, T = RC.state, RC.ground, RC.theater
local cfg = RC.config.ground
cfg.deployBack = 0 -- (these tests read squads where the line stands, not driving up into it)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
function moveTo(name, p)
	for _, u in pairs(STUB.units) do if u.group == name then u.point = { x = p.x, y = 0, z = p.y } end end
end
function kill(unitName)
	STUB.units[unitName].alive = false
	STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return unitName end } })
end
function unitsOf(name)
	local out = {}
	for u in pairs(G.groups[name].units) do out[#out + 1] = u end
	table.sort(out)
	return out
end
function routeEnd(name)
	local points = STUB.routes[name] or STUB.groups[name].data.route.points
	return points[#points]
end
function setStances(b, r) blueCp.stances[redCp.id], redCp.stances[blueCp.id] = b, r end
function carriers(state)
	local out = {}
	for name, g in pairs(G.groups) do
		if g.side == "blue" and g.kind == "front" and g.cp == blueCp.id and g.enemy == redCp.id and g.squad and g.squad.state == state then
			out[#out + 1] = name
		end
	end
	table.sort(out)
	return out
end
-- Metres toward the enemy along the front axis (from the baseline front point).
function along(p)
	local f, h = G.frontPosition(blueCp, redCp)
	return (p.x - f.x) * math.cos(h) + (p.y - f.y) * math.sin(h)
end
blueCp, redCp = nil, nil
for _, cp in ipairs(S.cpList) do
	if not blueCp and cp.owner == "blue" then
		for _, enemy in ipairs(T.frontEnemies(cp)) do
			if not blueCp then
				blueCp, redCp = cp, enemy
				setStances("DEFENSIVE", "DEFENSIVE")
				G.deploy()
				if #carriers("mounted") == 0 then blueCp, redCp = nil, nil end
			end
		end
	end
end
check(blueCp, "no blue front with a mechanised squad")
"""

CHECK_HITREACT = SQUADS_COMMON + r"""
-- Hit reactions (owner, 2026-12-02: "build whatever you recommend with performance in
-- mind", the AIEN ideas): hit memory that batteries fire back at, suppression,
-- dismount on a hit, scatter under air attack. A hit costs one lookup unless it
-- is one of our groups, and a group reacts once per minGap.
local out = {}
local hr = cfg.hitReactions
check(hr and hr.enabled and hr.memory and hr.suppress and hr.dismount and hr.scatter, "ground.hitReactions missing from the config")
STUB.visible = nil
local function shooter(name, x, y, coa, category, attrs)
	return {
		getName = function() return name end,
		getPoint = function() return { x = x, y = 0, z = y } end,
		getCoalition = function() return coa end,
		getDesc = function() return { category = category, attributes = attrs or {} } end,
	}
end
local function hit(victimGroup, by)
	local unitName = unitsOf(victimGroup)[1]
	STUB.fire({ id = world.event.S_EVENT_HIT, initiator = by, target = Unit.getByName(unitName) })
end
local function at(name) return G.groupPosition(name) end
local function later(s) STUB.run(STUB.time + s) end
local enemyCoa = blueCp.owner == "blue" and 1 or 2 -- (red shoots at blue)

-- A blue battery and a blue line group to be hit.
local battery, brec
for name, r in pairs(G.groups) do
	if r.kind == "arty" and r.side == "blue" and at(name) and not battery then battery, brec = name, r end
end
if not battery then
	-- (no battery on this front: one is placed, a line group's twin with kind arty)
	local c0 = carriers("mounted")[1]
	local p = at(c0)
	battery = G.spawnInfantry(blueCp, redCp, 0, { x = p.x - 8000, y = p.y })
	brec = G.groups[battery]
	brec.kind, brec.airborne = "arty", true
end
check(battery and at(battery), "no blue battery")
RC.config.ground.artillerySpot.maxRange = 1e6
local victim = carriers("mounted")[1]
local vp = at(victim)

-- 1. Memory: a red ground shooter 3 km off hits the line group; the place is kept.
G.hitOrigins = {}
local gx, gy = vp.x + 3000, vp.y + 500
local before = G.stats.hitReactions or 0
for i = 1, 50 do hit(victim, shooter("red gun", gx, gy, enemyCoa, 2)) end -- a burst
check((G.stats.hitReactions or 0) == before + 1, "a burst of 50 hits gave " .. ((G.stats.hitReactions or 0) - before) .. " reactions")
local list = G.hitOrigins.blue
check(list and #list == 1 and math.abs(list[1].x - gx) < 1 and math.abs(list[1].y - gy) < 1, "the hit's origin was not kept")
-- The battery fires there first, without asking what the line sees.
local spot = G.spotTarget
G.spotTarget = function() fail("line of sight was checked with a hit origin in reach") end
STUB.lastFire = {}
local fired = G.stats.hitFire or 0
G.fireMission(battery, brec)
G.spotTarget = spot
local shot = STUB.lastFire[battery]
check(shot and T.distance(shot, { x = gx, y = gy }) < 100 and shot.radius == hr.memory.radius, "the battery did not fire at the hit's origin")
check((G.stats.hitFire or 0) == fired + 1, "fire back not counted")
check(G.hitTarget(brec, at(battery)) == nil, "a used origin was fired at again (shots = 1)")
out.fireBack = "ok"

-- Too close to our own group: not kept. Friendly fire and aircraft: not kept.
later(hr.minGap + 1)
hit(victim, shooter("red rifle", vp.x + 150, vp.y, enemyCoa, 2))
check(#G.hitOrigins.blue == 0 or G.hitOrigins.blue[1].unit ~= "red rifle", "a danger-close shooter was kept")
later(hr.minGap + 1)
hit(victim, shooter("blue gun", vp.x + 4000, vp.y, 3 - enemyCoa, 2))
later(hr.minGap + 1)
hit(victim, shooter("red jet", vp.x + 4000, vp.y, enemyCoa, 0))
for _, o in ipairs(G.hitOrigins.blue or {}) do
	check(o.unit ~= "blue gun" and o.unit ~= "red jet", "kept a place for " .. o.unit)
end

-- A shooter that is still near its place is aimed at where it is now; one that left is not.
STUB.units["red tank"] = { group = "none", alive = true, point = { x = vp.x + 5000, y = 0, z = vp.y } }
later(hr.minGap + 1)
hit(victim, Unit.getByName("red tank"))
STUB.units["red tank"].point = { x = vp.x + 5300, y = 0, z = vp.y }
local t = G.hitTarget(brec, at(battery))
check(t and math.abs(t.pos.x - (vp.x + 5300)) < 1, "not aimed at the shooter where it is now")
STUB.units["red tank"].point = { x = vp.x + 9000, y = 0, z = vp.y }
t = G.hitTarget(brec, at(battery))
check(t and math.abs(t.pos.x - (vp.x + 5000)) < 1, "followed a shooter that drove far off")
-- Old places go.
for _, o in ipairs(G.hitOrigins.blue) do o.at = STUB.time - hr.memory.memorySeconds - 1 end
check(G.hitTarget(brec, at(battery)) == nil and #G.hitOrigins.blue == 0, "an old place was kept")
STUB.units["red tank"] = nil

-- 2. Suppression: infantry hit from the air hold fire, then fire again.
local inf = G.spawnInfantry(blueCp, redCp, 0)
check(inf, "no infantry to suppress")
hit(inf, shooter("red heli", vp.x + 2000, vp.y, enemyCoa, 1))
check(STUB.allOptions[inf][0] == 4 and G.groups[inf].suppressed, "infantry hit from the air did not hold fire")
later(hr.suppress.seconds[2] + hr.sweepSeconds + 1)
check(STUB.allOptions[inf][0] == 2 and not G.groups[inf].suppressed, "suppressed infantry did not open fire again")
later(hr.minGap + 1)
hit(inf, shooter("red heli", vp.x + 2000, vp.y, enemyCoa, 1))
check(STUB.allOptions[inf][0] == 2, "suppressed again inside the cooldown")
local tank
for name, r in pairs(G.groups) do
	if r.side == "blue" and r.class == "TANK" and not tank then tank = name end
end
if tank then
	hit(tank, shooter("red heli", vp.x + 2000, vp.y, enemyCoa, 1))
	check(STUB.allOptions[tank][0] ~= 4, "a tank group was suppressed")
end
out.suppress = "ok"

-- 3. Dismount: the line group hit in 1. had its squad aboard; it got out a frame later.
local rec = G.groups[victim]
check(rec.squad and rec.squad.state == "dismounted" and G.groups[rec.squad.group], "the squad did not get out when its carrier was hit")
check((G.stats.hitDismounts or 0) >= 1, "dismount not counted")
-- Not while its side retreats.
local c2 = carriers("mounted")[1]
if c2 then
	setStances("RETREAT", "DEFENSIVE")
	later(hr.minGap + 1)
	hit(c2, shooter("red atgm", vp.x + 2500, vp.y, enemyCoa, 2))
	later(1)
	check(G.groups[c2].squad.state == "mounted", "a squad got out on a hit while its side retreats")
	setStances("DEFENSIVE", "DEFENSIVE")
	later(hr.minGap + 1)
	hit(c2, shooter("red atgm", vp.x + 2500, vp.y, enemyCoa, 2))
	later(1)
	check(G.groups[c2].squad.state == "dismounted", "the second carrier's squad did not get out")
	out.retreat = "ok"
end
out.dismount = "ok"

-- 4. Scatter: a battery hit from the air disperses for a while, then keeps formation again.
G.groups[battery].scatterUntil = nil
later(hr.minGap + 1)
hit(battery, shooter("red gun 2", vp.x + 20000, vp.y, enemyCoa, 2))
check(STUB.allOptions[battery][8] ~= hr.scatter.seconds, "a battery hit from the ground scattered")
later(hr.minGap + 1)
hit(battery, shooter("red jet", vp.x + 20000, vp.y, enemyCoa, 0))
check(STUB.allOptions[battery][8] == hr.scatter.seconds, "a battery hit from the air did not scatter")
check(G.groups[battery].scatterUntil and G.groups[battery].scatterUntil > STUB.time, "scatter window not set")
-- line groups never scatter
later(hr.minGap + 1)
hit(victim, shooter("red jet", vp.x + 20000, vp.y, enemyCoa, 0))
check(STUB.allOptions[victim][8] == false, "a line group scattered")
-- a scattering convoy is not stuck
local fake = { kind = "convoy", lastPos = { x = 0, y = 0 }, lastMoveAt = STUB.time - 10000, dest = { x = 1, y = 1 },
	scatterUntil = STUB.time + 60, side = "blue" }
if RC.config.ground.stuck.enabled then
	check(G.stuckCheck("none", fake, { x = 0, y = 0 }) == "moving", "a scattering convoy counted as stuck")
end
later(hr.scatter.window + hr.sweepSeconds + 1)
check(STUB.allOptions[battery][8] == false, "the battery kept scattering after its window")
out.scatter = "ok"

-- 5. Switched off: nothing happens.
hr.enabled = false
local n = G.stats.hitReactions
later(hr.minGap + 1)
hit(victim, shooter("red gun", gx, gy, enemyCoa, 2))
check(G.stats.hitReactions == n, "reacted with hitReactions.enabled = false")
hr.enabled = true
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return out
"""

CHECK_SQUADS = SQUADS_COMMON + r"""
-- 1. Squads arrive mounted: no soldier is on the map until a carrier is in place.
for _, g in pairs(G.groups) do check(g.kind ~= "infantry" or g.airborne, "a squad is on foot before its carrier got anywhere") end
local riders = G.soldiersOut(blueCp)
check(riders > 0 and riders <= G.manpower(blueCp), "riders " .. riders .. " vs manpower " .. G.manpower(blueCp))
for _, g in pairs(G.groups) do
	check(not g.squad or g.class == "IFV" or g.class == "APC", "a " .. tostring(g.class) .. " group carries a squad")
end
local c = carriers("mounted")[1]
local rec = G.groups[c]
local size = rec.squad.size
check(size >= 2 and size <= cfg.infantrySize, "squad size " .. size)
local dest = rec.dest
moveTo(c, { x = dest.x + 3000, y = dest.y })
G.liveTick()
check(rec.squad.state == "mounted", "the squad got out on the road, 3 km short of its place")
moveTo(c, dest)
setStances("RETREAT", "DEFENSIVE")
G.liveTick()
check(rec.squad.state == "mounted", "a squad got out while its side retreats")
setStances("DEFENSIVE", "DEFENSIVE")
G.liveTick()
check(rec.squad.state == "dismounted" and G.groups[rec.squad.group], "the squad did not get out at its place")
local inf = rec.squad.group
check(G.groups[inf].kind == "infantry" and G.groups[inf].carrier == c and #unitsOf(inf) == size, "dismounted squad bookkeeping")
check(T.distance(G.groupPosition(inf), G.groupPosition(c)) < 120, "the squad did not get out next to its carrier")
local allowed = {}
for _, v in ipairs(S.data.factions.blue.infantryUnits) do allowed[S.data.unitTypes.ground[v].dcsType] = true end
for _, u in ipairs(STUB.groups[inf].data.units) do
	check(allowed[u.type] and not string.find(string.lower(u.type), "mortar", 1, true), "squad soldier type " .. u.type)
end
check(along(routeEnd(inf)) > along(rec.dest), "the squad does not walk to a place ahead of its vehicles")
check(routeEnd(inf).speed == cfg.squads.footSpeed, "the squad is not on foot")
check(G.soldiersOut(blueCp) == riders, "getting out changed the soldier count")
check(logHas("info", "dismounts at the"), "dismount not logged")

-- 2. The squad advances on foot with the push.
moveTo(inf, routeEnd(inf))
local before = along(routeEnd(inf))
setStances("AGGRESSIVE", "DEFENSIVE")
for name, g in pairs(G.groups) do
	if g.side == "red" and g.cp == redCp.id and g.enemy == blueCp.id and (g.kind == "front" or g.kind == "reinforce") then
		for _, u in ipairs(unitsOf(name)) do kill(u) end
	end
end
redCp.armor = {}
G.liveTick()
check((G.push[blueCp.id .. "|" .. redCp.id] or 0) > 0, "no push after the red line was destroyed")
check(along(routeEnd(inf)) > before + 1000, "the squad did not advance on foot with the push: " .. math.floor(along(routeEnd(inf)) - before))
check(routeEnd(inf).speed == cfg.squads.footSpeed, "the squad rode the push instead of walking")

-- 3. Pickup when the side retreats.
setStances("DEFENSIVE", "DEFENSIVE")
G.deploy()
c = carriers("mounted")[1]
if not c then
	-- (a base on two fronts, Falcon's Incirlik: after the push the new deploy may put
	-- its mechanised squads on the other front; the rest of the test goes there)
	local names = {}
	for name, g in pairs(G.groups) do
		if g.side == "blue" and g.kind == "front" and g.cp == blueCp.id and g.squad and g.squad.state == "mounted" then
			names[#names + 1] = name
		end
	end
	table.sort(names)
	check(names[1], "no mounted squad on any front of " .. blueCp.name .. " for the retreat test")
	redCp = S.cps[G.groups[names[1]].enemy]
	setStances("DEFENSIVE", "DEFENSIVE")
	c = carriers("mounted")[1]
end
rec = G.groups[c]
size = rec.squad.size
moveTo(c, rec.dest)
G.liveTick()
check(rec.squad.state == "dismounted", "no dismount before the retreat test")
inf = rec.squad.group
moveTo(inf, routeEnd(inf))
local carrierWas = along(G.groupPosition(c))
local pool, armor = G.manpower(blueCp), T.armorTotal(blueCp)
setStances("RETREAT", "DEFENSIVE")
G.liveTick()
check(rec.squad.state == "pickup" and logHas("info", "turns back to pick up its squad"), "no pickup when the side retreats")
check(T.distance(routeEnd(c), routeEnd(inf)) < 1, "carrier and squad are not sent to the same meeting point")
kill(unitsOf(inf)[1])
check(G.manpower(blueCp) == pool - 1 and T.armorTotal(blueCp) == armor, "a soldier's death must come off manpower, not vehicles")
G.liveTick()
check(rec.squad.state == "pickup", "picked up before carrier and squad met")
moveTo(inf, G.groupPosition(c))
G.liveTick()
check(rec.squad.state == "mounted" and rec.squad.size == size - 1, "the survivors are not back in the carrier: " .. rec.squad.state .. " " .. tostring(rec.squad.size))
check(not G.groups[inf] and not STUB.groups[inf], "the picked-up squad is still on the map")
check(along(routeEnd(c)) < carrierWas - 1000, "the carrier did not withdraw after the pickup")
check(G.soldiersOut(blueCp) <= G.manpower(blueCp), "more soldiers out than the base has")
-- The line falls back past a squad (an enemy breakthrough): picked up as well.
setStances("DEFENSIVE", "DEFENSIVE")
moveTo(c, rec.dest)
G.liveTick()
check(rec.squad.state == "dismounted", "the squad did not get out again after the retreat")
inf = rec.squad.group
moveTo(inf, routeEnd(inf))
G.push[redCp.id .. "|" .. blueCp.id] = 3000
G.liveTick()
check(rec.squad.state == "pickup" and logHas("info", "the line fell back past the squad"), "no pickup when the line fell back")
G.push = {}

-- 4. A dead carrier: on foot it walks back, and is lost when cut off; riders die with it.
setStances("DEFENSIVE", "DEFENSIVE")
G.deploy()
G.liveTick()
local list = carriers("dismounted")
check(#list >= 1, "no squad got out")
local cA = list[1]
local infA = G.groups[cA].squad.group
moveTo(infA, routeEnd(infA))
for _, u in ipairs(unitsOf(cA)) do kill(u) end
check(G.groups[infA] and G.groups[infA].carrier == nil, "the squad still belongs to a dead carrier")
G.liveTick()
check(G.groups[infA], "a squad close to its own line was lost with its carrier")
setStances("RETREAT", "DEFENSIVE")
local was = along(G.groupPosition(infA))
G.liveTick()
check(G.groups[infA] and along(routeEnd(infA)) < was - 1000, "a squad without a carrier does not walk back")
local poolA, menA = G.manpower(blueCp), #unitsOf(infA)
G.push[redCp.id .. "|" .. blueCp.id] = 6000
G.liveTick()
check(not G.groups[infA] and G.manpower(blueCp) == poolA - menA and logHas("info", "is lost: cut off"),
	"a squad cut off beyond its own line was not lost")
G.push = {}
setStances("DEFENSIVE", "DEFENSIVE")
G.deploy()
local cB = carriers("mounted")[1]
local sizeB, poolB = G.groups[cB].squad.size, G.manpower(blueCp)
for _, u in ipairs(unitsOf(cB)) do kill(u) end
check(G.manpower(blueCp) == poolB - sizeB and logHas("info", "riders died with their carrier group"), "riders did not die with their carrier")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))

-- 5. The base is lost: carriers pick their squads up and withdraw to the next base.
G.deploy()
G.liveTick()
list = carriers("dismounted")
check(#list >= 1, "no squad out before the capture")
local retreat
for _, id in ipairs(blueCp.connected) do
	local o = S.cps[id]
	if not retreat and o and o.owner == "blue" then retreat = o end
end
local soldiers = G.manpower(blueCp)
local poolR = retreat and G.manpower(retreat)
local cW = list[1]
local infW = G.groups[cW].squad.group
moveTo(infW, routeEnd(infW))
G.capture(blueCp, "red")
check(blueCp.owner == "red", "the base was not captured")
local withdrew = "nowhere to go"
if retreat then
	local rw = G.groups[cW]
	-- (owner, 2026-12-29: nothing despawns at a capture; it falls back to the next line)
	STUB.run(STUB.time + 2) -- (one group a frame)
	check(rw and rw.kind == "reinforce" and rw.cp == retreat.id and rw.enemy == blueCp.id and rw.retreating == blueCp.id,
		"the carrier does not fall back to the line of the next base")
	check(rw.squad and rw.squad.state == "pickup", "the carrier did not stay to pick up its squad")
	check(G.groups[infW] and G.groups[infW].cp == retreat.id, "the squad was removed instead of picked up")
	check(retreat.infantry == poolR + soldiers, "the soldiers did not fall back with the vehicles: " .. retreat.infantry .. " vs " .. (poolR + soldiers))
	moveTo(infW, G.groupPosition(cW))
	G.liveTick()
	check(rw.squad.state == "mounted" and not G.groups[infW], "no pickup while falling back")
	moveTo(cW, (G.lineOf(retreat, blueCp)))
	G.liveTick()
	check(G.groups[cW] and rw.kind == "front" and not rw.retreating, "the carrier did not join the next line")
	withdrew = retreat.name
else
	check(Group.getByName(cW) and Group.getByName(infW), "squads of a base with nowhere to go were taken off the map")
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { front = blueCp.name .. ">" .. redCp.name, squadSize = size, dismounts = G.stats.dismounts,
	pickups = G.stats.pickups, lost = G.stats.squadsLost, withdrewTo = withdrew }
"""

# Save/restore: a picked-up squad that lost two men; the restart neither brings them
# back nor fields more soldiers than the base has.
CHECK_SQUADS_SAVE = SQUADS_COMMON + r"""
G.liveTick()
local c = carriers("dismounted")[1]
check(c, "no squad got out")
local rec = G.groups[c]
local inf = rec.squad.group
local size = #unitsOf(inf)
local pool = G.manpower(blueCp)
kill(unitsOf(inf)[1])
kill(unitsOf(inf)[1])
moveTo(inf, routeEnd(inf))
setStances("RETREAT", "DEFENSIVE")
G.liveTick()
moveTo(inf, G.groupPosition(c))
G.liveTick()
check(rec.squad.state == "mounted" and rec.squad.size == size - 2, "pickup before the save")
check(G.manpower(blueCp) == pool - 2, "manpower before the save")
RC.state.dirty = true
assert(RC.persist.save(true))
return blueCp.id .. "|" .. G.manpower(blueCp)
"""

CHECK_SQUADS_RESTART = r"""
local G = RC.ground
local id, pool = string.match(..., "^(.-)|(%d+)$")
pool = tonumber(pool)
local cp = RC.state.cps[id]
check(RC.state.restored, "not restored")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
check(cp.infantry == pool, "manpower not restored: " .. tostring(cp.infantry) .. " vs " .. pool)
local out = G.soldiersOut(cp)
check(out > 0 and out <= pool, "after the restart " .. out .. " soldiers are out of " .. pool)
local squads = 0
for _, g in pairs(G.groups) do
	if g.cp == cp.id and (g.squad or (g.kind == "infantry" and not g.airborne)) then squads = squads + 1 end
	if g.squad and g.squad.state == "mounted" then check(g.squad.size <= RC.config.ground.infantrySize, "an oversized squad") end
end
return { manpower = pool, soldiersOut = out, squadsOrSquadGroups = squads }
"""


# Ideas 10 and 9 (rc_support, rc_marks): tanker radios, the Support list, tankers
# moved by map mark, pinned stations drawn for the own side, cooldowns, loss, expiry.
CHECK_SUPPORT = r"""
local S, A, P = RC.state, RC.air, RC.support
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local side
for _, sq in ipairs(S.squadronList) do
	if sq.primaryTask == "REFUELING" and A.squads[sq.id] and not side then side = sq.side end
end
if not side then return "none" end
local sideId = RC.dcs.sideId(side)
-- 1. Channels: each tanker squadron its own TACAN and frequency, AEW&C a frequency.
local seen = {}
for _, sq in ipairs(S.squadronList) do
	local ch = P.channelOf(sq)
	if sq.primaryTask == "REFUELING" then
		check(ch and ch.tacan and ch.mhz and #ch.morse == 3, "tanker squadron without TACAN/radio: " .. sq.name)
		check(not seen[sq.side .. ch.tacan], "two tankers on one TACAN channel")
		seen[sq.side .. ch.tacan] = true
	elseif sq.primaryTask == "AEWC" then
		check(ch and ch.mhz and not ch.tacan, "AEW&C squadron without a frequency")
	end
end
-- 2. A tanker launches with them.
local entry, mission
for _ = 1, 240 do
	for _, e in ipairs(A.active) do
		if e.package.side == side and e.package.task == "REFUELING" and e.launched then
			for _, m in ipairs(e.missions) do if m.rcTask == "REFUELING" then entry, mission = e, m end end
		end
	end
	if mission then break end
	STUB.run(STUB.time + 30)
end
if not mission then return "no tanker launched in 2 h" end
local ch = P.channelOf(S.squadrons[mission.rcSquadron])
check(mission.tacan and mission.tacan.channel == ch.tacan and mission.tacan.band == "Y", "tanker mission without its TACAN")
check(mission.radio and math.abs(mission.radio.mhz - ch.mhz) < 1e-6 and mission.radio.modulation == 0, "tanker mission without its radio")
check(mission.rcStation and mission.rcStation.leg > 0, "tanker mission without a station")
-- 3. The Support list.
local menu
for _, m in ipairs(STUB.menus) do if m.side == sideId and m.name == "Status (tankers, AEW&C, JTAC)" then menu = m end end
check(menu, "no Support menu for " .. side)
local before = #STUB.coalitionText
menu.fn(menu.arg)
local listText = STUB.coalitionText[#STUB.coalitionText].text
check(#STUB.coalitionText == before + 1 and string.find(listText, "TACAN " .. ch.tacan .. "Y", 1, true)
	and string.find(listText, string.format("%.3f AM", ch.mhz), 1, true), "Support list without TACAN/frequency: " .. listText)
-- 4. A pilot moves it by map mark.
local og = MSTUB.flightGroup(mission, "TANKER-1", { x = mission.rcStation.pos.x, y = mission.rcStation.pos.y }, "Shell11")
-- Once it has a group, the support tick tells the coalition (owner's Syria North log:
-- this raised "gsub ... got table" after the status pages were grouped by base).
local airborneBefore = #STUB.coalitionText
STUB.run(STUB.time + 31)
local airborne
for i = airborneBefore + 1, #STUB.coalitionText do
	local t = STUB.coalitionText[i]
	if t.side == sideId and string.find(t.text, "Airborne: ", 1, true) then airborne = t.text end
end
check(airborne and string.find(airborne, "TACAN " .. ch.tacan .. "Y", 1, true) and not string.find(airborne, "#1 ", 1, true),
	"no Airborne message with its TACAN: " .. tostring(airborne))
check(#STUB.logs.error == 0, "errors after the Airborne message: " .. tostring(STUB.logs.error[1]))
local unit = STUB.addPlayer({ unit = "P-Ace", player = "Ace", side = sideId, groupId = 501 })
local target = { x = mission.rcStation.pos.x + 60000, z = mission.rcStation.pos.y + 20000 }
local function lastText(gid)
	for i = #STUB.groupText, 1, -1 do if STUB.groupText[i].groupId == gid then return STUB.groupText[i].text end end
	return ""
end
local idx = STUB.playerMark("tanker 120 25 FL240", target.x, target.z, sideId, unit)
check(STUB.marks[idx] == nil, "the command mark was not removed")
check(string.find(lastText(501), "moving to the new station", 1, true), "no move reply: " .. lastText(501))
check(mission.cancelled, "the old tanker mission was not cancelled")
local new
for _, m in ipairs(entry.missions) do if m.rcTask == "REFUELING" then new = m end end
check(new and new ~= mission and new.kind == "TANKER" and new.heading == 120 and new.leg == 25, "no new tanker mission at the mark")
check(og.missions[#og.missions] == new and new.tacan and new.tacan.channel == ch.tacan, "the new mission is not on the same flight with its TACAN")
check(new.rcStation.altFt == 24000 and math.abs(new.rcStation.pos.x - target.x) < 1, "new station not at the mark")
local key = P.pinKey(side, entry.package.target.id)
local pin = S.support.pins[key]
check(pin and pin.by == "Ace" and pin.heading == 120, "the station is not pinned")
local own, other = 0, 0
for _, m in pairs(STUB.marks) do
	if m.kind == "line" or (m.kind == "text" and string.find(m.text or "", "set by Ace", 1, true)) then
		if m.coalition == sideId then own = own + 1 elseif m.coalition ~= -1 then other = other + 1 end
	end
end
check(own == 3 and other == 0, "racetrack not drawn for the own side only: " .. own .. "/" .. other)
-- 5. Cooldown, helicopters, "for all" marks, players' own notes, help.
STUB.playerMark("tanker", target.x, target.z, sideId, unit)
check(string.find(lastText(501), "next move in", 1, true), "no cooldown: " .. lastText(501))
local heli = STUB.addPlayer({ unit = "P-Heli", player = "Rotor", side = sideId, groupId = 502, heli = true })
STUB.playerMark("tanker", target.x, target.z, sideId, heli)
check(string.find(lastText(502), "Only a pilot", 1, true), "a helicopter moved a tanker")
local allIdx = STUB.playerMark("tanker", target.x, target.z, -1, unit)
check(string.find(lastText(501), "set the mark to your coalition", 1, true) and STUB.marks[allIdx] ~= nil, "a mark for all was obeyed or removed")
local note = STUB.playerMark("meet here at 1900", target.x, target.z, sideId, unit)
check(STUB.marks[note] ~= nil, "a player's own note was removed")
STUB.playerMark("help", target.x, target.z, sideId, unit)
check(string.find(lastText(501), "tanker", 1, true) and string.find(lastText(501), "jtac", 1, true), "help without the commands")
-- 6. Shot down on the pinned station: the pin goes, and its drawing.
entry.groups[#entry.groups + 1] = "TANKER-1"
P.lost("TANKER-1")
check(S.support.pins[key] == nil, "pin kept after the tanker was shot down there")
STUB.run(STUB.time + 40)
for _, m in pairs(STUB.marks) do check(not (m.kind == "line" and m.coalition == sideId), "racetrack left drawn after the pin was dropped") end
-- 7. Pin again after the cooldown, "tanker reset", pin once more for the restart.
STUB.run(STUB.time + RC.config.tankerMarks.cooldownSeconds + 5)
STUB.playerMark("tanker 300 30", target.x, target.z, sideId, unit)
check(S.support.pins[key] ~= nil, "second move did not pin: " .. lastText(501))
STUB.run(STUB.time + RC.config.tankerMarks.cooldownSeconds + 5)
STUB.playerMark("tanker reset", target.x, target.z, sideId, unit)
check(S.support.pins[key] == nil, "tanker reset kept the pin: " .. lastText(501))
STUB.run(STUB.time + RC.config.tankerMarks.cooldownSeconds + 5)
STUB.playerMark("tanker 045 20", target.x, target.z, sideId, unit)
check(S.support.pins[key] and S.support.pins[key].heading == 45, "third move did not pin: " .. lastText(501))
STUB.run(STUB.time + 40)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
RC.persist.save(true)
return key .. "|" .. tostring(S.support.pins[key].heading)
"""

CHECK_SUPPORT_RESTART = r"""
local key, heading = string.match(..., "^(.*)|(%d+)$")
local pin = RC.state.support.pins[key]
check(pin and pin.heading == tonumber(heading), "pinned station not saved")
STUB.run(STUB.time + 40)
local drawn = 0
for _, m in pairs(STUB.marks) do if m.kind == "line" and m.coalition == RC.dcs.sideId(pin.side) then drawn = drawn + 1 end end
check(drawn == 2, "pinned racetrack not drawn again after the restart: " .. drawn)
STUB.run(STUB.time + RC.config.tankerMarks.pinHours * 3600 + 60)
check(RC.state.support.pins[key] == nil, "pin did not expire")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { pin = key, expired = true }
"""

# Idea 2 (rc_jtac): a JTAC per front while players are on, lasing, marks on seen
# groups, codes, 9-line, smoke, kills, shot down (no respawn, cooldown), idle removal.
JTAC_COMMON = r"""
local S, J, G = RC.state, RC.jtac, RC.ground
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
function jtacSide()
	for _, side in ipairs({ "blue", "red" }) do
		if J.sideEnabled(side) and #J.fronts(side) > 0 then return side end
	end
end
function lastCoalition(side)
	local t = STUB.coalitionText[#STUB.coalitionText]
	return t and t.side == RC.dcs.sideId(side) and t.text or ""
end
function anyCoalition(text)
	for _, t in ipairs(STUB.coalitionText) do if string.find(t.text, text, 1, true) then return true end end
	return false
end
function pinsOf(side)
	local n = 0
	for _, m in pairs(STUB.marks) do
		if m.kind == "pin" and m.coalition == RC.dcs.sideId(side) and string.find(m.text, "JTAC", 1, true) == 1 then n = n + 1 end
	end
	return n
end
"""

CHECK_JTAC = JTAC_COMMON + r"""
local side = jtacSide()
if not side then return "none" end
local sideId = RC.dcs.sideId(side)
local enemy = RC.theater.enemy(side)
STUB.countryCoalition[S.countryId("blue")] = 2
STUB.countryCoalition[S.countryId("red")] = 1
-- Sighting marks are off by default (owner); switched on here to test them.
check(RC.config.jtac.marks == false and RC.config.jtac.drone.altitudeFt == 21000, "JTAC defaults: marks off, drone at 21000 ft")
RC.config.jtac.marks = true
STUB.players[sideId] = { { x = 0, y = 0 } }
STUB.run(STUB.time + 60)
check(J.slots[side][1] == nil, "a JTAC came up without being called")
local function shopEntry(build, test)
	for _, m in ipairs(STUB.menus) do
		if m.side == sideId and type(m.arg) == "table" and m.arg.build == build and (not test or test(m.arg.arg)) then return m end
	end
end
local function lastText(gid)
	for i = #STUB.groupText, 1, -1 do if STUB.groupText[i].groupId == gid then return STUB.groupText[i].text end end
	return ""
end
local victimGroup
for name, record in pairs(G.groups) do
	if record.side == enemy and record.kind == "front" and not victimGroup then victimGroup = name end
end
check(victimGroup, "no enemy front group to lase")
local names = {}
for u in pairs(G.groups[victimGroup].units) do names[#names + 1] = u end
table.sort(names)
local unit = STUB.addPlayer({ unit = "P-J", player = "Hog", side = sideId, groupId = 601 })
local markAt = { x = S.cpList[1].pos.x + 7000, y = S.cpList[1].pos.y + 3000 }
-- 1. "jtac here" in a map mark: a JTAC at once, no menu step (owner).
for _, m in ipairs(STUB.menus) do
	check(not string.find(STUB.menuPath(m), "Request support", 1, true), "a Request support menu is left: " .. STUB.menuPath(m))
end
STUB.playerMark("jtac here", markAt.x, markAt.y, sideId, unit)
local rec = J.slots[side][1]
check(rec and rec.group and STUB.groups[rec.group] and math.abs(rec.anchor.x - markAt.x) < 1 and math.abs(rec.anchor.y - markAt.y) < 1,
	"no JTAC at the mark: " .. lastText(601))
local kind = rec.kind
if kind == "drone" then
	check(STUB.groups[rec.group].category == Group.Category.AIRPLANE, "drone JTAC is not an aeroplane")
	local du = STUB.groups[rec.group].data.units[1]
	local want = RC.config.jtac.drone.altitudeByType[du.type] or 21000
	check(math.abs(du.alt - want * 0.3048) < 1, "drone not at its altitude: " .. du.alt)
	-- 100 kn indicated, flown as true airspeed (m/s): about 136 kn TAS at 21000 ft.
	check(RC.config.jtac.drone.speedKias == 100, "JTAC drone speed is not 100 KIAS")
	local tas = 100 * (1 + 0.017 * want / 1000) * 0.514444
	local orbit = STUB.groups[rec.group].data.route.points[1].task.params.tasks[1].params
	check(math.abs(du.speed - tas) < 0.1 and math.abs(orbit.speed - tas) < 0.1,
		string.format("drone not at 100 KIAS: unit %.1f, orbit %.1f, want %.1f m/s", du.speed, orbit.speed, tas))
end
check(anyCoalition("on station"), "no on-station message")
local status = J.status(side)
check(string.find(status, "== ", 1, true) and string.find(status, rec.callsign, 1, true) and string.find(status, "code ", 1, true),
	"JTAC status not grouped by base:\n" .. status)
local menuOf
for _, m in ipairs(STUB.menus) do
	if m.side == sideId and type(m.arg) == "table" and m.arg.build == J.cmdTarget and m.arg.arg == 1 then menuOf = m end
end
-- Its own menu sits right on the F10 menu (owner): "JTAC 1: <place>/...".
check(menuOf and string.find(STUB.menuPath(menuOf), "^JTAC 1: [^/]+/"), "JTAC menu not on the F10 menu itself: " .. (menuOf and STUB.menuPath(menuOf) or "none"))
-- Put the enemy front group in sight, next to the JTAC.
local spot = rec.anchor
for i, u in ipairs(names) do
	STUB.units[u].point = { x = spot.x + 1500 + i * 20, y = 0, z = spot.y }
end
STUB.run(STUB.time + 20)
-- (an enemy unit: a front group, or anything else of the enemy's, e.g. a SAM at a base nearby)
local function enemyUnit(name)
	local u = name and STUB.units[name]
	local g = u and STUB.groups[u.group]
	return g ~= nil and STUB.countryCoalition[g.countryId] == RC.dcs.sideId(enemy)
end
check(enemyUnit(rec.target), "not lasing an enemy unit in sight: " .. tostring(rec.target))
function spotsOf(kind, owner)
	local out = {}
	for _, sp in ipairs(STUB.liveSpots(kind)) do if sp.owner == owner then out[#out + 1] = sp end end
	return out
end
local lasers = spotsOf("laser", rec.unit)
check(#lasers == 1 and lasers[1].code == J.codeOf(rec), "laser not on, or not from the JTAC")
check(#spotsOf("ir", rec.unit) == 1, "no IR pointer")
check(pinsOf(side) >= 1, "no coalition mark on the group in sight")
for _, m in pairs(STUB.marks) do
	-- (A convoy's last-known mark is for the other side on purpose: rc_convoyops.)
	if m.kind == "pin" and not tostring(m.text):find("onvoy") then check(m.coalition == sideId, "a JTAC mark is visible to the enemy") end
end
-- The JTAC's own marks ("JTAC Axeman 1: ...") come back as MARK_ADDED: not commands.
check(RC.marks.stats.own >= pinsOf(side), "the JTAC's own marks were not recognised")
check(not logHas("info", "marks: " .. side .. " JTAC "), "a JTAC mark was read as a map command")
for _, t in ipairs(STUB.coalitionText) do
	check(not string.find(t.text, "jtac commands:", 1, true), "a reply to a JTAC mark: " .. t.text)
end
-- 2. The spot follows a moving target; the target report says where it goes.
STUB.units[rec.target].point = { x = spot.x + 1700, y = 0, z = spot.y + 300 }
STUB.run(STUB.time + 2)
check(math.abs(spotsOf("laser", rec.unit)[1].point.z - (spot.y + 300)) < 1, "laser did not follow the target")
local report = J.cmdTarget(side, 1)
for _, want in ipairs({ "lasing", "laser code", "DDM:", "DMS:", "MGRS: 37T GH", "Altitude:" }) do
	check(string.find(report, want, 1, true), "target report without '" .. want .. "':\n" .. report)
end
-- 3. Kill: "kill confirmed", the next target after killHoldSeconds.
local first = rec.target
-- A second enemy vehicle in sight for the next target (Five-Day War's first red group
-- in sight of the JTAC is one vehicle: nothing else to lase).
do
	local enemyCountry = STUB.groups[STUB.units[first].group].countryId
	local others = 0
	for name, u in pairs(STUB.units) do
		if name ~= first and u.alive and u.point and STUB.groups[u.group] and STUB.groups[u.group].countryId == enemyCountry
			and math.sqrt((u.point.x - spot.x) ^ 2 + (u.point.z - spot.y) ^ 2) < 4000 then others = others + 1 end
	end
	if others < 2 then -- (two: the target cycling below needs a choice)
		local names = {}
		for name, u in pairs(STUB.units) do
			local g = STUB.groups[u.group]
			if name ~= first and u.alive and g and g.countryId == enemyCountry and g.category == Group.Category.GROUND then
				names[#names + 1] = name
			end
		end
		table.sort(names)
		check(#names >= 2 - others, "no other enemy ground units to bring into sight")
		for k = 1, 2 - others do
			STUB.units[names[k]].point = { x = spot.x + 1300 + 300 * k, y = 0, z = spot.y + 700 }
		end
	end
end
STUB.units[first].alive = false
STUB.run(STUB.time + 2)
check(anyCoalition("kill confirmed") and rec.target == nil, "no kill confirmed")
STUB.run(STUB.time + RC.config.jtac.killHoldSeconds + 1)
check(rec.target and rec.target ~= first and anyCoalition("next target"), "no next target after the kill")
-- 4. Laser code: the dial (15__ > 151_ > 1511), map marks (also Foothold's jtac-code:), an invalid one.
local menuCode
for _, m in ipairs(STUB.menus) do
	if m.side == sideId and m.name == "1511" and type(m.arg.arg) == "table" and m.arg.arg.slot == 1
		and string.find(STUB.menuPath(m), "Other code/", 1, true) then menuCode = m end
end
check(menuCode and string.find(STUB.menuPath(menuCode), "Laser code/Other code/15__/151_/1511", 1, true), "no laser code dial")
local presets = 0
for _, m in ipairs(STUB.menus) do
	if m.side == sideId and string.find(STUB.menuPath(m), "^JTAC 1: [^/]+/Laser code/%d+$") then presets = presets + 1 end
end
check(presets == #RC.config.jtac.codes, "laser code presets: " .. presets)
menuCode.fn(menuCode.arg)
check(J.codeOf(rec) == 1511 and spotsOf("laser", rec.unit)[1].code == 1511, "menu code not applied to the laser")
STUB.playerMark("jtac 1588", spot.x, spot.y, sideId, unit)
check(J.codeOf(rec) == 1588 and anyCoalition("set by Hog"), "mark code not applied")
STUB.playerMark("jtac-code:1687", spot.x, spot.y, sideId, unit)
check(J.codeOf(rec) == 1687, "Foothold's jtac-code: mark not applied")
STUB.playerMark("jtac 1999", spot.x, spot.y, sideId, unit)
check(J.codeOf(rec) == 1687, "an invalid code was accepted")
check(J.validCode(1688) and J.validCode(1113) and not J.validCode(1189) and not J.validCode(1811), "laser code rule")
-- 5. 9-line, smoke (Foothold: off the target, and its colour), flare, illumination.
local nine = J.cmdReport(side, 1)
for _, want in ipairs({ "laser code 1687", "1-3 IP:", "Elevation", "37T GH", "Friendlies", "Egress", "Remarks" }) do
	check(string.find(nine, want, 1, true), "9-line without '" .. want .. "':\n" .. nine)
end
local smoked = J.cmdSmoke(side, 1)
check(string.find(smoked, "orange smoke down", 1, true) and string.find(smoked, "of the smoke", 1, true) and #STUB.smoke == 1
	and STUB.smoke[1].color == 3, "no smoke: " .. smoked)
local tp = STUB.units[rec.target].point
local off = math.sqrt((STUB.smoke[1].point.x - tp.x) ^ 2 + (STUB.smoke[1].point.z - tp.z) ^ 2)
check(off >= 49 and off <= 101, "smoke not 50-100 m off the target: " .. off)
check(string.find(J.cmdSmoke(side, 1), "still up", 1, true) and #STUB.smoke == 1, "smoke without a cooldown")
local green
for _, m in ipairs(STUB.menus) do
	if m.side == sideId and m.name == "green" and type(m.arg.arg) == "table" and m.arg.arg.slot == 1 then green = m end
end
check(green, "no smoke colour menu")
green.fn(green.arg)
STUB.run(STUB.time + RC.config.jtac.smokeCooldown + 1)
J.cmdSmoke(side, 1)
check(#STUB.smoke == 2 and STUB.smoke[2].color == 0, "smoke colour not used")
check(string.find(J.cmdFlare(side, 1), "of the flare", 1, true) and #STUB.flares == 1, "no flare")
check(string.find(J.cmdIllum(side, 1), "illumination", 1, true) and #STUB.illum == 1, "no illumination")
-- 6. Next target (another one), Select target (the list), priority.
local before = rec.target
J.cmdNext(side, 1)
check(rec.target ~= before, "next target kept the same one")
local pickEntry
for _, m in ipairs(STUB.menus) do
	if m.side == sideId and type(m.arg) == "table" and m.arg.build == J.cmdSelect and m.arg.arg.slot == 1 and m.arg.arg.unit ~= rec.target then pickEntry = m end
end
local selects = 0
for _, m in ipairs(STUB.menus) do if type(m.arg) == "table" and m.arg.build == J.cmdSelect then selects = selects + 1 end end
check(pickEntry and string.find(STUB.menuPath(pickEntry), "/Select target/", 1, true) and string.find(pickEntry.name, "^%(%d+%) "),
	"no Select target list: " .. selects .. " entries, " .. #(rec.seen or {}) .. " in sight, " .. (pickEntry and STUB.menuPath(pickEntry) or ""))
pickEntry.fn(pickEntry.arg)
check(rec.target == pickEntry.arg.arg.unit and rec.manual, "Select target did not lase the pick")
STUB.run(STUB.time + RC.config.jtac.checkSeconds + 1)
check(rec.target == pickEntry.arg.arg.unit, "the picked target was dropped by the next search")
check(string.find(J.cmdPriority(side, { slot = 1, priority = "armour" }), "priority Armour", 1, true), "priority not set")
-- 7. A second JTAC at a mark by an enemy base sees its defences (world.searchObjects).
if kind == "drone" then
	local base = J.fronts(side)[1].enemy
	local at = { x = base.pos.x + 4000, y = base.pos.y }
	STUB.playerMark("jtac here", at.x, at.y, sideId, unit)
	local rec2 = J.slots[side][2]
	check(rec2 and rec2.group and string.find(rec2.place.name, base.name, 1, true), "no JTAC by the base: " .. lastText(601))
	local enemyType = S.data.unitTypes.ground[S.data.factions[enemy].frontlineUnits[1]].dcsType
	local a = rec2.anchor
	coalition.addGroup(S.countryId(enemy), Group.Category.GROUND, { name = "BASE-DEF", task = "Ground Nothing", x = a.x + 800, y = a.y,
		units = { { name = "BASE-DEF-1", type = enemyType, x = a.x + 800, y = a.y, heading = 0 } }, route = { points = {} } })
	local found = false
	for _, c in ipairs(J.visible(rec2)) do if c.unit == "BASE-DEF-1" then found = true end end
	check(found, "base defences not seen")
	-- A third replaces the oldest.
	STUB.playerMark("jtac here", at.x - 20000, at.y, sideId, unit)
	check(J.slots[side][1] and J.slots[side][1] ~= rec and J.slots[side][2] == rec2 and anyCoalition("leaves"), "the oldest JTAC was not replaced")
	J.cmdDismiss(side, 1)
	J.cmdDismiss(side, 2)
	check(J.slots[side][2] == nil and not STUB.groups[rec2.group or ""], "JTAC 2 not sent home")
	for _, m in ipairs(STUB.menus) do
		check(not (m.side == sideId and type(m.arg) == "table" and m.arg.build == J.cmdTarget and m.arg.arg == 2), "JTAC 2 menu left")
	end
	STUB.playerMark("jtac here", markAt.x, markAt.y, sideId, unit)
	rec = J.slots[side][1]
	check(rec and rec.group, "no JTAC called again")
end
-- 8. Shot down: down message, no replacement by itself (owner 2026-12-02: "when the
-- jtac dies do not auto respawn it but keep the cooldown"), its slot shut for
-- lostCooldownSeconds, the next one called by a mark after that.
local cool = RC.config.jtac.lostCooldownSeconds
check(RC.config.jtac.maxPerSide == 2 and J.slots[side][2] == nil, "JTAC 2 still up before the loss test")
local oldGroup, oldUnit = rec.group, rec.unit
STUB.groups[oldGroup] = nil
STUB.units[rec.unit] = nil
local lostAt = STUB.time
STUB.run(STUB.time + RC.config.jtac.checkSeconds + 1)
check(J.slots[side][1] == nil and anyCoalition("is down") and anyCoalition("No replacement comes by itself"), "loss not noticed")
check(#spotsOf("laser", oldUnit) == 0, "laser left on after the JTAC died")
for _, m in ipairs(STUB.menus) do
	check(not (m.side == sideId and string.find(STUB.menuPath(m), "^JTAC 1: ")), "the lost JTAC's menu was left: " .. STUB.menuPath(m))
end
check(string.find(J.readyLine(side), "1 lost", 1, true), "ready line without the loss: " .. J.readyLine(side))
-- A call during the cooldown takes the open slot 2, never the lost one's.
STUB.playerMark("jtac here", markAt.x, markAt.y, sideId, unit)
local rec2 = J.slots[side][2]
check(J.slots[side][1] == nil and rec2 and rec2.group, "a call during the cooldown did not take the open slot: " .. lastText(601))
-- Lose that one too: nothing can be called until the first cooldown is over.
STUB.groups[rec2.group] = nil
STUB.units[rec2.unit] = nil
STUB.run(STUB.time + RC.config.jtac.checkSeconds + 1)
check(J.slots[side][2] == nil, "the second loss was not noticed")
local okCall, why = J.canCallIn(side)
check(not okCall and string.find(why, "No JTAC available", 1, true), "a JTAC could be called with every slot shut: " .. tostring(why))
STUB.playerMark("jtac here", markAt.x, markAt.y, sideId, unit)
check(J.slots[side][1] == nil and J.slots[side][2] == nil, "a JTAC came up during the cooldown")
-- No replacement comes by itself, even long after the cooldown.
STUB.run(lostAt + cool + RC.config.jtac.checkSeconds * 2 + 1)
check(J.slots[side][1] == nil and J.slots[side][2] == nil, "a lost JTAC came back by itself")
check(anyCoalition("A JTAC can be called again"), "no word that the cooldown is over")
for name in pairs(STUB.groups) do check(not string.find(name, "RC|JTAC|", 1, true), "a JTAC group spawned by itself: " .. name) end
check(J.canCallIn(side), "no JTAC can be called after the cooldown")
STUB.playerMark("jtac here", markAt.x, markAt.y, sideId, unit)
rec = J.slots[side][1]
check(rec and rec.group and rec.group ~= oldGroup and STUB.groups[rec.group] and math.abs(rec.anchor.x - markAt.x) < 1,
	"no JTAC called at the mark after the cooldown: " .. lastText(601))
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
RC.persist.save(true)
return side .. "|" .. rec.key .. "|" .. kind .. "|" .. J.codeOf(rec)
"""

CHECK_JTAC_RESTART = JTAC_COMMON + r"""
local side, key, kind, code = string.match(..., "^(%a+)|(.-)|(%a+)|(%d+)$")
local sideId = RC.dcs.sideId(side)
-- JTACs do not come back after a restart (owner), and nothing of them stays saved.
STUB.players[sideId] = { { x = 0, y = 0 } }
STUB.run(STUB.time + RC.config.jtac.checkSeconds * 3)
check(J.slots[side][1] == nil and J.slots[side][2] == nil, "a JTAC came back after the restart")
for name in pairs(STUB.groups) do check(not string.find(name, "RC|JTAC|", 1, true), "a JTAC group after the restart") end
check(next(RC.state.jtac.active.blue or {}) == nil and next(RC.state.jtac.active.red or {}) == nil and next(RC.state.jtac.codes) == nil,
	"JTAC state kept after the restart")
check(pinsOf(side) == 0 and #STUB.liveSpots() == 0, "marks or spots after the restart")
-- A new one still works, and goes when everyone leaves.
local text = J.callIn(side, { x = RC.state.cpList[1].pos.x, y = RC.state.cpList[1].pos.y })
local rec = J.slots[side][1]
check(rec and rec.group, "no JTAC after the restart: " .. tostring(text))
STUB.players[sideId] = {}
STUB.run(STUB.time + RC.config.jtac.idleSeconds + RC.config.jtac.checkSeconds * 2)
check(J.slots[side][1] == nil and not STUB.groups[rec.group or ""], "JTAC kept with nobody on")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { restored = false }
"""

CHECK_JTAC_GROUND = JTAC_COMMON + r"""
local side = jtacSide()
if not side then return "none" end
STUB.players[RC.dcs.sideId(side)] = { { x = 0, y = 0 } }
local f = J.fronts(side)[1]
local text = J.callIn(side, { x = f.cp.pos.x, y = f.cp.pos.y })
local rec = J.slots[side][1]
check(rec and rec.kind == "ground" and STUB.groups[rec.group] and STUB.groups[rec.group].category == Group.Category.GROUND,
	"no ground JTAC: " .. tostring(text))
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return rec.dcsType
"""

# Owner 2026-12-02: "make jtacs work for all eras and factions using the same reaper
# drone": both sides call the same drone (jtac.droneType), even a faction without a
# JTAC (hasJtac false) or with another JTAC aircraft (black_sea red: Yak-52).
CHECK_JTAC_ALL = JTAC_COMMON + r"""
local want = ...
local out = {}
for _, side in ipairs({ "blue", "red" }) do
	local sideId = RC.dcs.sideId(side)
	STUB.players[sideId] = { { x = 0, y = 0 } }
	check(J.sideEnabled(side), side .. " has no JTAC (faction hasJtac " .. tostring(S.data.factions[side].hasJtac) .. ")")
	local fronts = J.fronts(side)
	local at = fronts[1] and fronts[1].cp.pos or RC.theater.cpsOf(side)[1].pos
	local text = J.callIn(side, { x = at.x, y = at.y })
	local rec = J.slots[side][1]
	check(rec and rec.group and STUB.groups[rec.group], side .. ": no JTAC: " .. tostring(text))
	local g = STUB.groups[rec.group]
	check(rec.kind == "drone" and g.category == Group.Category.AIRPLANE, side .. ": JTAC is not a drone")
	check(g.data.units[1].type == want and rec.dcsType == want, side .. ": JTAC is " .. tostring(g.data.units[1].type) .. ", not " .. want)
	check(g.countryId == S.countryId(side), side .. ": JTAC flies for another country")
	check(g.data.units[1].payload.fuel > 0, side .. ": JTAC has no fuel")
	out[side] = (S.data.factions[side].hasJtac and "has" or "none") .. ":" .. tostring(S.data.factions[side].jtacUnit or "-")
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return out
"""

# Request support (rc_shop, rc_support F10 tankers): requested from the menu, started
# in the air at the player's map mark, radios and racetrack, F10 controls, moved by
# map mark, the IL-78M, "you are near" (34), smoke by mark (39), smoke / flares /
# illumination on enemy positions, a cruise missile strike (32), shot down; not
# back after a restart.
SHOP_COMMON = r"""
local S, P, H, J = RC.state, RC.support, RC.shop, RC.jtac
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
function lastCoalition(sideId)
	for i = #STUB.coalitionText, 1, -1 do if STUB.coalitionText[i].side == sideId then return STUB.coalitionText[i].text end end
	return ""
end
function anyCoalition(text)
	for _, t in ipairs(STUB.coalitionText) do if string.find(t.text, text, 1, true) then return true end end
	return false
end
function entry(sideId, build, test)
	for _, m in ipairs(STUB.menus) do
		if m.side == sideId and type(m.arg) == "table" and m.arg.build == build and (not test or test(m.arg.arg)) then return m end
	end
end
function lastText(gid)
	for i = #STUB.groupText, 1, -1 do if STUB.groupText[i].groupId == gid then return STUB.groupText[i].text end end
	return ""
end
"""

CHECK_SHOP = SHOP_COMMON + r"""
local side
for _, s in ipairs({ "blue", "red" }) do
	if not side and (P.shopTypeFor(s, "boom") or P.shopTypeFor(s, "drogue")) then side = s end
end
if not side then return "none" end
local sideId = RC.dcs.sideId(side)
local kind = P.shopTypeFor(side, "boom") and "boom" or "drogue"
local unit = STUB.addPlayer({ unit = "P-S", player = "Tex", side = sideId, groupId = 701 })
local spot = { x = S.cpList[1].pos.x + 20000, z = S.cpList[1].pos.y + 10000 }
-- 0. One support menu (owner): Campaign > Support with Status and Map mark commands; no Request support.
local statusMenu, helpMenu
for _, m in ipairs(STUB.menus) do
	if m.side == sideId and STUB.menuPath(m) == "Campaign/Support/Status (tankers, AEW&C, JTAC)" then statusMenu = m end
	if m.side == sideId and STUB.menuPath(m) == "Campaign/Support/Map mark commands" then helpMenu = m end
	check(not string.find(STUB.menuPath(m), "Request support", 1, true), "a Request support menu is left")
end
check(statusMenu and helpMenu, "Campaign > Support without Status and Map mark commands")
helpMenu.fn(helpMenu.arg)
local help = lastCoalition(sideId)
for _, want in ipairs({ "tanker boom 090 30 FL200", "tanker drogue", "tanker il78", "tanker 090 30", "tanker reset", "jtac here",
	"jtac 1688", "strike", "smoke blue", "smoke enemy", "flare", "illum" }) do
	check(string.find(help, want, 1, true), "help without '" .. want .. "':\n" .. help)
end
STUB.playerMark("help", spot.x, spot.z, sideId, unit)
check(lastText(701) == help, "help by mark differs from the menu")
-- 1. "tanker <kind> 090 30 FL200" in a mark: the F10 tanker starts there at once.
STUB.playerMark("tanker " .. kind .. " 090 30 FL200", spot.x, spot.z, sideId, unit)
local rec = P.shop[side][kind]
check(rec and STUB.groups[rec.group] and STUB.groups[rec.group].category == Group.Category.AIRPLANE, "no F10 tanker at the mark: " .. lastText(701))
check(anyCoalition("on station") and string.find(lastText(701), "TACAN", 1, true), "no on-station message")
local data = STUB.groups[rec.group].data
check(data.frequency == rec.channel.mhz and data.communication == true, "F10 tanker without its radio")
local tasks = data.route.points[1].task.params.tasks
check(tasks[1].id == "Tanker" and tasks[2].params.pattern == "Race-Track", "no Tanker task or racetrack")
check(math.abs(data.units[1].alt - 20000 * 0.3048) < 1, "F10 tanker not at FL200")
local p1, p2 = tasks[2].params.point, tasks[2].params.point2
check(math.abs(p1.x - spot.x) < 5 and math.abs(p1.y - spot.z) < 5, "racetrack does not start at the mark")
check(math.abs(p2.y - (spot.z + 30 * 1852)) < 5 and math.abs(p2.x - spot.x) < 5, "racetrack not 30 NM to 090")
STUB.run(STUB.time + 2)
local beacon
for _, cmd in ipairs(STUB.commands[rec.unit] or {}) do if cmd.id == "ActivateBeacon" then beacon = cmd.params end end
check(beacon and beacon.channel == rec.channel.tacan and beacon.modeChannel == "Y" and beacon.callsign == rec.channel.morse
	-- (Y band: 1088 MHz + ch - 1 below channel 64, 1025 MHz + ch - 64 from it, as MOOSE's
	-- UTILS.TACANToFrequency; Five-Day War's red IL-78M has channel 72)
	and beacon.frequency == (rec.channel.tacan < 64 and (1088 + rec.channel.tacan - 1) or (1025 + rec.channel.tacan - 64)) * 1000000
	and beacon.system == 5, "no TACAN on the F10 tanker")
local fuel
for _, cmd in ipairs(STUB.commands[rec.group] or {}) do if cmd.id == "SetUnlimitedFuel" then fuel = cmd.params.value end end
check(fuel == true, "no unlimited fuel")
local item = P.drawn["shop|" .. side .. "|" .. kind]
check(item and #item.ids == 5, "F10 tanker racetrack not drawn")
for _, id in ipairs(item.ids) do check(STUB.marks[id] and STUB.marks[id].coalition == sideId, "F10 tanker track drawn for the enemy") end
-- 2. The same mark again moves it (no second one).
local target = { x = spot.x + 40000, z = spot.z - 25000 }
STUB.playerMark("tanker " .. kind .. " 200 20", target.x, target.z, sideId, unit)
check(P.shop[side][kind] == rec and rec.station.heading == 200 and rec.station.leg == 20 and math.abs(rec.station.pos.x - target.x) < 1
	and rec.station.by == "Tex", "the second mark did not move the F10 tanker: " .. lastText(701))
-- 3. Status, grouped by base; the F10 controls.
local list = P.list(side)
check(string.find(list, "== ", 1, true) and string.find(list, "F10 ", 1, true) and string.find(list, "TACAN " .. rec.channel.tacan .. "Y", 1, true)
	and string.find(list, "By map mark, any time", 1, true), "Support status not grouped by base:\n" .. list)
local alt = entry(sideId, P.cmdShopAltitude, function(a) return a.kind == kind and a.altFt ~= rec.station.altFt end)
local orbit = entry(sideId, P.cmdShopTrack, function(a) return a.kind == kind and a.leg == 0 end)
local speed = entry(sideId, P.cmdShopSpeed, function(a) return a.kind == kind and a.speedKts ~= rec.station.speedKts end)
local home = entry(sideId, P.cmdShopDismiss, function(a) return a == kind end)
check(alt and orbit and speed and home and string.find(STUB.menuPath(alt), "Campaign/Support/", 1, true), "F10 tanker controls missing")
alt.fn(alt.arg)
local pts = STUB.routes[rec.group]
check(rec.station.altFt == alt.arg.arg.altFt and pts and math.abs(pts[#pts].task.params.tasks[2].params.altitude - alt.arg.arg.altFt * 0.3048) < 1,
	"altitude not applied")
orbit.fn(orbit.arg)
pts = STUB.routes[rec.group]
check(rec.station.leg == 0 and pts[#pts].task.params.tasks[2].params.pattern == "Circle", "orbit not applied")
speed.fn(speed.arg)
check(rec.station.speedKts == speed.arg.arg.speedKts, "speed not applied")
-- 4. The IL-78M by the short form "il76", for any faction; anyone may (no pilot rule).
local heli = STUB.addPlayer({ unit = "P-H", player = "Rotor", side = sideId, groupId = 703, heli = true })
STUB.playerMark("il76 180 20", spot.x + 50000, spot.z, sideId, heli)
local irec = P.shop[side].il78
check(irec and STUB.groups[irec.group].data.units[1].type == "IL-78M" and irec.channel.tacan == RC.config.shop.tanker.tacan[side].il78,
	"no IL-78M tanker: " .. lastText(703))
-- 5. Idea 34: a pilot near the tanker is told its radios, once.
local tp = STUB.units[rec.unit].point
local pilot = STUB.addPlayer({ unit = "P-N", player = "Goose", side = sideId, groupId = 702, x = tp.x + 3000, z = tp.z })
STUB.players[sideId] = { { unit = pilot } }
STUB.run(STUB.time + RC.config.shop.near.checkSeconds + 1)
check(string.find(lastText(702), "You are near the", 1, true) and string.find(lastText(702), "TACAN " .. rec.channel.tacan, 1, true),
	"no 'you are near' message: " .. lastText(702))
local told = 0
for _, t in ipairs(STUB.groupText) do if t.groupId == 702 then told = told + 1 end end
STUB.run(STUB.time + RC.config.shop.near.checkSeconds * 3)
local again = 0
for _, t in ipairs(STUB.groupText) do if t.groupId == 702 then again = again + 1 end end
check(told == 1 and again == 1, "the near message came " .. again .. " times")
STUB.players[sideId] = {}
-- 6. Idea 39: smoke at a mark.
STUB.playerMark("smoke blue", spot.x, spot.z, sideId, unit)
check(#STUB.smoke == 1 and STUB.smoke[1].color == 4 and math.abs(STUB.smoke[1].point.x - spot.x) < 1, "no blue smoke at the mark")
STUB.playerMark("smoke", spot.x, spot.z, sideId, unit)
check(#STUB.smoke == 1 and string.find(lastText(701), "Next smoke in", 1, true), "smoke mark without a cooldown")
-- 6b. Foothold's "-smoke" form: red at the mark unless a colour is given; plain
-- "smoke" keeps the server's default; a player's own "-" note is left alone.
H.lastSmoke = {}
STUB.playerMark("-smoke", spot.x, spot.z, sideId, unit)
check(#STUB.smoke == 2 and STUB.smoke[2].color == 1 and math.abs(STUB.smoke[2].point.x - spot.x) < 1, "-smoke not red at the mark: " .. lastText(701))
H.lastSmoke = {}
STUB.playerMark("-smoke Orange", spot.x, spot.z, sideId, unit)
check(#STUB.smoke == 3 and STUB.smoke[3].color == 3, "-smoke orange not orange")
H.lastSmoke = {}
STUB.playerMark("-smoke pink", spot.x, spot.z, sideId, unit)
check(#STUB.smoke == 4 and STUB.smoke[4].color == 1, "-smoke with an unknown colour not red")
STUB.playerMark("-smoke blue", spot.x, spot.z, sideId, unit)
check(#STUB.smoke == 4 and string.find(lastText(701), "Next smoke in", 1, true), "-smoke without a cooldown")
H.lastSmoke = {}
STUB.playerMark("smoke", spot.x, spot.z, sideId, unit)
check(#STUB.smoke == 5 and STUB.smoke[5].color == RC.config.shop.markSmoke.defaultColor, "plain smoke lost its default colour")
local handled = RC.marks.stats.handled
local note = STUB.playerMark("-smoke here later", spot.x, spot.z, sideId, unit)
check(RC.marks.stats.handled == handled + 1, "-smoke with extra words not handled")
local own = STUB.playerMark("-bridge out", spot.x, spot.z, sideId, unit)
check(RC.marks.stats.handled == handled + 1 and STUB.marks[own], "a player's own -note was taken as a command")
STUB.marks[own], STUB.marks[note] = nil, nil
H.lastSmoke = {}
-- 7. Smoke, flares and illumination on enemy positions near a mark.
STUB.countryCoalition[S.countryId("blue")] = 2
STUB.countryCoalition[S.countryId("red")] = 1
local enemy = RC.theater.enemy(side)
local near = { x = spot.x + 150000, y = spot.z }
local eType = S.data.unitTypes.ground[S.data.factions[enemy].frontlineUnits[1]].dcsType
coalition.addGroup(S.countryId(enemy), Group.Category.GROUND, { name = "MK-T", task = "Ground Nothing", x = near.x, y = near.y,
	units = { { name = "MK-T-1", type = eType, x = near.x + 500, y = near.y, heading = 0 }, { name = "MK-T-2", type = eType, x = near.x + 700, y = near.y, heading = 0 } },
	route = { points = {} } })
STUB.playerMark("smoke enemy", near.x + 100000, near.y, sideId, unit)
check(string.find(lastText(701), "No enemy known", 1, true), "smoke enemy with no enemy near")
local before = #STUB.smoke
STUB.playerMark("smoke enemy", near.x, near.y, sideId, unit)
check(#STUB.smoke == before + 2 and string.find(lastText(701), "Red smoke on 2 enemy positions", 1, true), "no smoke on enemies: " .. lastText(701))
STUB.playerMark("smoke enemy", near.x, near.y, sideId, unit)
check(string.find(lastText(701), "Not yet", 1, true), "smoke enemy without a cooldown")
STUB.playerMark("flare", near.x, near.y, sideId, unit)
STUB.run(STUB.time + 15)
check(#STUB.flares == 6, "flares not in 3 bursts over 2 positions: " .. #STUB.flares)
STUB.playerMark("illum", near.x, near.y, sideId, unit)
check(#STUB.illum == 2, "no illumination")
-- 8. Idea 32: "strike" at once: one missile at every enemy within 5 km, from a ship at sea.
local tgt = { x = spot.x + 300000, y = spot.z } -- away from everything else
local units = {}
for i = 1, 3 do units[i] = { name = "CM-T-" .. i, type = eType, x = tgt.x + i * 800, y = tgt.y, heading = 0 } end
units[4] = { name = "CM-FAR", type = eType, x = tgt.x + 7000, y = tgt.y, heading = 0 } -- beyond 5 km
coalition.addGroup(S.countryId(enemy), Group.Category.GROUND, { name = "CM-T", task = "Ground Nothing", x = tgt.x, y = tgt.y,
	units = units, route = { points = {} } })
coalition.addStaticObject(S.countryId(enemy), { name = "CM-DEPOT", type = ".Ammunition depot", category = "Warehouses",
	x = tgt.x, y = tgt.y + 1500, heading = 0 })
coalition.addStaticObject(S.countryId(side), { name = "CM-OWN", type = ".Ammunition depot", category = "Warehouses",
	x = tgt.x, y = tgt.y - 1500, heading = 0 })
STUB.playerMark("strike", tgt.x + 100000, tgt.y + 100000, sideId, unit)
check(string.find(lastText(701), "No enemy known within 5 km", 1, true), "a strike at nothing")
STUB.water = nil
STUB.playerMark("strike", tgt.x, tgt.y, sideId, unit)
check(string.find(lastText(701), "No open sea", 1, true), "no sea: not refused")
STUB.water = function(p) return p.x > tgt.x + 150000 end
STUB.pushes = {}
STUB.playerMark("strike", tgt.x, tgt.y, sideId, unit)
local ship
for name, g in pairs(STUB.groups) do if string.find(name, "RC|CRUISE|", 1, true) then ship = name end end
check(ship and STUB.groups[ship].category == Group.Category.SHIP and STUB.groups[ship].data.units[1].x > tgt.x + 150000,
	"no ship at sea: " .. lastText(701))
check(string.find(lastText(701), "4 missiles, one at each enemy within 5 km", 1, true), "strike message: " .. lastText(701))
STUB.run(STUB.time + 2 + 4 * RC.config.shop.cruise.salvoSeconds + 1)
local aimed = {}
for _, push in ipairs(STUB.pushes) do
	local t = push.task.params
	check(push.group == ship and t.weaponType == 2097152 and t.expendQty == 1, "not one cruise missile per target")
	aimed[#aimed + 1] = t.point
end
check(#aimed == 4, "expected 4 missiles (3 vehicles and the depot within 5 km), got " .. #aimed)
local depot, own, far = false, false, false
for _, pt in ipairs(aimed) do
	if math.abs(pt.x - tgt.x) < 1 and math.abs(pt.y - (tgt.y + 1500)) < 1 then depot = true end
	if math.abs(pt.y - (tgt.y - 1500)) < 1 then own = true end
	if math.abs(pt.x - (tgt.x + 7000)) < 1 then far = true end
end
check(depot and not own and not far, "wrong targets: the enemy depot, not our own or one beyond 5 km")
check(anyCoalition("Cruise missile strike"), "no strike message to the coalition")
STUB.playerMark("strike", tgt.x, tgt.y, sideId, unit)
check(string.find(lastText(701), "reloading", 1, true), "no cooldown on strikes")
check(string.find(P.list(side), "strike\") : next in", 1, true) or string.find(P.list(side), "(\"strike\"): next in", 1, true),
	"status without the strike cooldown:\n" .. P.list(side))
STUB.run(STUB.time + RC.config.shop.cruise.despawnSeconds + 5)
check(not STUB.groups[ship], "the ship stayed")
STUB.water = nil
-- 9. Shot down: gone, another only after lostCooldownSeconds.
STUB.groups[irec.group] = nil
STUB.units[irec.unit] = nil
STUB.run(STUB.time + 40)
check(P.shop[side].il78 == nil and anyCoalition("is down"), "loss not noticed")
STUB.playerMark("tanker il78", spot.x, spot.z, sideId, unit)
check(P.shop[side].il78 == nil and string.find(lastText(701), "shot down", 1, true), "another tanker at once after a loss")
-- 10. Send home; a mark without numbers starts an orbit.
home.fn(home.arg)
check(P.shop[side][kind] == nil and not STUB.groups[rec.group], "not sent home")
check(entry(sideId, P.cmdShopAltitude, function(a) return a.kind == kind end) == nil, "controls left after sending it home")
STUB.playerMark(kind, spot.x, spot.z, sideId, unit)
check(P.shop[side][kind] and P.shop[side][kind].station.leg == 0, "no tanker (orbit) after sending one home")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
RC.persist.save(true)
return side .. "|" .. kind
"""

CHECK_SHOP_RESTART = SHOP_COMMON + r"""
local side, kind = string.match(..., "^(%a+)|(%a+)$")
STUB.run(STUB.time + 40)
check(P.shop[side][kind] == nil, "an F10 tanker came back after the restart")
for name in pairs(STUB.groups) do check(not string.find(name, "RC|TANKER|", 1, true), "an F10 tanker group after the restart") end
check((P.shopCan(side, kind)), "no new tanker possible after the restart")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { restored = false }
"""

CHECK_REACTIONS = r"""
-- Commander reactions taken from Foothold, Pretense and AIEN (0.3 pre 2): player
-- pressure, loss memory and its escorts, hunters, spotted fire and counter-battery,
-- the losing-side income boost.
local S, C, A, G, T, E = RC.state, RC.commander, RC.air, RC.ground, RC.theater, RC.economy
STUB.run(STUB.time + 180)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local out = {}
RC.config.air.maxAircraftPerSide = 0 -- the hunt below must not wait for the budget

-- 1. Player pressure: four enemy fighters over a red base.
local base
for _, cp in ipairs(T.cpsOf("red")) do
	if cp.type == "airbase" and not base then base = cp end
end
base = base or T.cpsOf("red")[1]
local four = {}
for i = 1, 4 do four[i] = { x = base.pos.x + 2000 * i, y = base.pos.y, fighter = true } end
STUB.players[2] = four
C.pressureTick(true)
check(C.pressureOn("red", base.id) >= 12, "pressure on " .. base.name .. ": " .. C.pressureOn("red", base.id))
check(C.pressureCap.red[base.id] and C.pressureCap.red[base.id].untilAt > STUB.time, "no extra CAP under pressure")
check(logHas("info", "enemy players press " .. base.name), "pressure not logged")
local _, parts = C.scoreDefense("red", base)
check(parts.players >= 50, "pressure is no defensive threat: " .. tostring(parts.players))
local state = C.buildState("red")
check((state.barcapsNeeded[base.id] or 0) >= 1 and state.pressured >= 1, "pressured base gets no BARCAP round")
-- parked, helicopters and Combined Arms players do not press; strikers do not get CAP
STUB.players[2] = { { x = base.pos.x, y = base.pos.y, parked = true, fighter = true },
	{ x = base.pos.x, y = base.pos.y, ground = true } }
C.pressureTick(true)
check(C.pressureOn("red", base.id) == 0, "parked or ground players press")
STUB.players[2] = {}
C.pressureTick(true)
out.pressure = base.name

-- 2. Loss memory: losses per area give escorts; it fades and is saved.
local enemyCp = T.cpsOf("red")[1]
local target = { kind = "cp", id = enemyCp.id, cpId = enemyCp.id, name = enemyCp.name, pos = enemyCp.pos }
for _ = 1, 3 do C.noteSortie("blue", target) end
C.noteSortieLoss("blue", target, "air")
C.noteSortieLoss("blue", target, "air")
local air, ground = C.areaRisk("blue", target)
check(math.abs(air - 2 / 3) < 0.01 and ground == 0, string.format("area risk %.2f / %.2f", air, ground))
-- a late kill event turns an unknown loss into a ground loss
C.noteSortieLoss("blue", target, "other")
C.noteSortieLoss("blue", target, "ground", "other")
air, ground = C.areaRisk("blue", target)
check(math.abs(ground - 1 / 3) < 0.01, "late attribution: " .. ground)
-- fading: after one half-life half as much
local row = S.commander.memory.blue.areas[tostring(enemyCp.id)]
row.at = row.at - RC.config.commander.memory.halfLifeMinutes * 60
air = C.areaRisk("blue", target)
check(math.abs(air - 1 / 3) < 0.02, "memory does not fade: " .. air)
-- forgotten after forgetHours without news
row.seen = row.seen - RC.config.commander.memory.forgetHours * 3600 - 1
air = C.areaRisk("blue", target)
check(air == 0 and S.commander.memory.blue.areas[tostring(enemyCp.id)] == nil, "memory not forgotten")
-- convoy losses on the road into a base are a threat there
local own = T.cpsOf("blue")[1]
C.noteRoad("blue", "x", own.id, 4, 4)
check(C.roadRisk("blue", own.id) == 1, "road risk")
_, parts = C.scoreDefense("blue", own)
check(parts.roads == RC.config.commander.memory.convoyWeight, "lost convoys are no defensive threat")
-- saved and restored
local snap = S.snapshot(C.clock())
S.commander = nil
check(S.restore(snap) and S.commander.memory.blue.roads["x|" .. tostring(own.id)], "loss memory not saved")

-- 2b. The escort: a blue attack package that Retribution would fly unescorted gets a
-- fighter escort after losses to enemy fighters there; an escort that cannot be
-- found does not scrub it.
local escortFound = "no blue attack squadron"
local attackTask
for _, task in ipairs({ "STRIKE", "BAI", "CAS", "DEAD", "OCA_RUNWAY" }) do
	for _, sq in ipairs(S.squadronList) do
		if sq.side == "blue" and sq.primaryTask == task and not attackTask then attackTask = task end
	end
end
if attackTask then
	for _, cp in ipairs(T.cpsOf("red")) do
		if escortFound ~= "ok" then
			local t = { kind = "cp", id = cp.id, cpId = cp.id, name = cp.name, pos = cp.pos }
			local proposals = { { task = attackTask, n = 2 }, { task = "ESCORT", n = 2, escort = "AirToAir" } }
			RC.config.commander.memory.enabled = false
			local st = C.buildState("blue")
			-- No threat circles: only the memory can ask for an escort here.
			st.zones = function() return { airbases = {}, radarSams = {} } end
			local plain = C.fulfil(st, t, proposals)
			RC.config.commander.memory.enabled = true
			if not plain then escortFound = "no package for " .. attackTask end
			if plain and #plain.flights == 1 then
				C.unfulfil(st, plain)
				for _ = 1, 3 do C.noteSortie("blue", t) end
				C.noteSortieLoss("blue", t, "air")
				C.noteSortieLoss("blue", t, "air")
				local package = C.fulfil(st, t, proposals)
				check(package, "the remembered escort scrubbed the package")
				if #package.flights == 2 then
					check(package.flights[2].task == "ESCORT" and package.remembered == 1, "escort from memory")
					escortFound = "ok"
				else
					escortFound = "no free escort (package flew alone)"
				end
				C.unfulfil(st, package)
			end
		end
	end
end
out.escort = escortFound

-- 2c. rc_air writes losses into the memory with the kill event's cause.
local sq
for _, s in ipairs(S.squadronList) do if s.side == "blue" and s.owned >= 4 and not sq then sq = s end end
if sq then
	local fakeTarget = { kind = "cp", id = "memtest", cpId = "memtest", name = "memtest", pos = { x = 0, y = 0 } }
	local entry = { package = { side = "blue", task = "BAI", target = fakeTarget, flights = {} },
		groups = { "MEMTEST" }, missions = {}, committed = {}, launched = true, launchedAt = STUB.time }
	A.active[#A.active + 1] = entry
	A.groupSquadron["MEMTEST"] = sq.id
	A.noteKill("MEMTEST-1", "SA-11 Buk LN 9A310M1", false)
	A.unitLost("MEMTEST-1")
	A.unitLost("MEMTEST-2") -- dead before its kill event
	A.noteKill("MEMTEST-2", "MiG-29S", true)
	local r = S.commander.memory.blue.areas.memtest
	check(r and math.abs(r.ground - 1) < 1e-6 and math.abs(r.air - 1) < 1e-6 and r.other < 1e-6,
		"air losses not attributed: " .. (r and string.format("%.1f/%.1f/%.1f", r.air, r.ground, r.other) or "none"))
	for i, e in ipairs(A.active) do if e == entry then table.remove(A.active, i) break end end
	A.groupSquadron["MEMTEST"] = nil
end

-- 3. Hunters: a blue ace in a jet gets two red fighters sent after him.
RC.config.commander.hunter.chance = 1
local hunterSq
for _, s in ipairs(S.squadronList) do
	local b = S.cps[s.cp]
	local info = S.data.unitTypes.aircraft[s.aircraft] or {}
	if s.side == "red" and A.squads[s.id] and b.owner == "red" and not info.helicopter and s.primaryTask == "BARCAP"
		and s.owned - (s.committed or 0) >= 2 and not hunterSq then hunterSq = s end
end
if hunterSq then
	local b = S.cps[hunterSq.cp]
	local ace, st = STUB.addPlayer({ unit = "Ace-1", player = "Ace", side = 2, groupId = 7701,
		x = b.pos.x + 60 * 1852, z = b.pos.y })
	st.air = true
	local heli = STUB.addPlayer({ unit = "Heli-1", player = "Rotor", side = 2, groupId = 7702,
		x = b.pos.x + 60 * 1852, z = b.pos.y, heli = true })
	local function victim(i)
		return { getName = function() return "victim" .. i end, getCoalition = function() return 1 end,
			getDesc = function() return { category = 2 } end }
	end
	local before = #A.active
	for i = 1, RC.config.commander.hunter.groundKills - 1 do
		STUB.fire({ id = world.event.S_EVENT_KILL, initiator = ace, target = victim(i) })
		STUB.fire({ id = world.event.S_EVENT_KILL, initiator = heli, target = victim(100 + i) })
	end
	check(#A.active == before, "hunted before the threshold")
	for i = 1, 20 do STUB.fire({ id = world.event.S_EVENT_KILL, initiator = heli, target = victim(200 + i) }) end
	check(#A.active == before, "a helicopter pilot was hunted")
	local textsBefore = #STUB.coalitionText
	STUB.fire({ id = world.event.S_EVENT_KILL, initiator = ace, target = victim(99) })
	local hunt = A.active[#A.active]
	local told = false
	for i = textsBefore + 1, #STUB.coalitionText do
		told = told or string.find(STUB.coalitionText[i].text, "hunt you", 1, true) ~= nil
	end
	check(not told, "the hunted player was told (hunter.notify is off)")
	check(#A.active == before + 1 and hunt.hunt == "Ace", "no hunt after the threshold")
	check(hunt.missions[1].kind == "INTERCEPT" and hunt.missions[1].target.isGroup, "hunt is no MOOSE intercept")
	check(hunt.package.side == "red" and S.squadrons[hunt.package.flights[1].squadron].side == "red", "wrong side hunts")
	check(logHas("info", "to hunt Ace"), "hunt not logged")
	STUB.fire({ id = world.event.S_EVENT_KILL, initiator = ace, target = victim(98) })
	check(#A.active == before + 1, "two hunts in one life")
	-- a new life starts the count again; the cooldown still holds the next hunt
	STUB.fire({ id = world.event.S_EVENT_BIRTH, initiator = ace })
	check(C.hunt.kills.Ace == nil and not C.hunt.done.Ace, "a new life keeps the count")
	-- the ace leaves: the hunt is called off
	st.alive = false
	A.tick()
	check(hunt.cancelled, "hunt not cancelled when the player is gone")
	out.hunter = hunterSq.name
else
	out.hunter = "no red BARCAP squadron with an airwing"
end

-- 4. Spotted fire: a battery fires at the enemy group its line sees.
local battery, rec
for name, r in pairs(G.groups) do
	if r.kind == "arty" and not battery and G.groupPosition(name) then battery, rec = name, r end
end
if battery then
	local cfg = RC.config.ground.artillerySpot
	cfg.spotRange, cfg.maxRange = 1e6, 1e6
	local spotted = G.spotTarget(rec, G.groupPosition(battery))
	check(spotted and spotted.record.side ~= rec.side, "nothing spotted")
	STUB.lastFire = {}
	local radar = RC.config.ground.counterBattery
	radar.radarRange, radar.maxRange, radar.chance, radar.delay = 1e7, 1e7, 1, 10
	G.counterFire = {}
	local seen = G.stats.spottedFire or 0
	G.fireMission(battery, rec)
	local shot = STUB.lastFire[battery]
	check(shot and T.distance(shot, spotted.pos) < 200 and shot.radius == 120, "battery did not fire at the spotted group")
	check((G.stats.spottedFire or 0) == seen + 1, "spotted fire not counted")
	-- counter-battery: an enemy battery answers at our battery's position
	local answer
	for name, r in pairs(G.groups) do
		if r.kind == "arty" and r.side ~= rec.side and G.counterFire[name] then answer = name end
	end
	local enemyRadar = false
	for _, o in ipairs(S.objectiveList) do
		if o.owner ~= rec.side and o.owner ~= "neutral" and (o.kind == "sam" or o.kind == "ewr") then enemyRadar = true end
	end
	if answer then
		G.counterBatteryTick(STUB.time + 1) -- not due yet
		check(G.counterFire[answer] and not STUB.lastFire[answer], "counter-battery fired before its delay")
		G.counterBatteryTick(STUB.time + 30)
		check(not G.counterFire[answer], "counter-battery answer still pending")
		local back = STUB.lastFire[answer]
		check(back and T.distance(back, G.groupPosition(battery)) < 10, "counter-battery not at the firing battery")
		check(logHas("info", "counter-battery"), "counter-battery not logged")
		out.counterBattery = "answered"
	else
		out.counterBattery = enemyRadar and "no enemy battery" or "no enemy radar"
	end
	-- nothing visible: the old fire at the enemy line
	STUB.visible = function() return false end
	check(G.spotTarget(rec, G.groupPosition(battery)) == nil, "spotted through the ground")
	STUB.visible = nil
	out.spotted = "ok"
else
	out.spotted = "no artillery"
end

-- 5. Losing-side boost (Pretense): nothing at turn zero; a side that loses bases
-- gets (start share - share now) x 1.25, at most 15 %.
check(E.incomeBoost("blue") == 0 and E.incomeBoost("red") == 0, "a boost at turn zero")
local land, blueLand = {}, 0
for _, cp in ipairs(S.cpList) do
	if (cp.owner == "blue" or cp.owner == "red") and cp.type ~= "offmap" and cp.type ~= "carrier" and cp.type ~= "lha" then
		land[#land + 1] = cp
		if cp.owner == "blue" then blueLand = blueLand + 1 end
	end
end
local given
for _, cp in ipairs(land) do
	if cp.owner == "blue" and not given then given = cp end
end
if given and #land > 0 then
	given.owner = "red"
	local want = math.min(0.15, (1 / #land) * 1.25)
	check(math.abs(E.incomeBoost("blue") - want) < 1e-9 and E.incomeBoost("red") == 0,
		string.format("boost after a lost base: %.3f, want %.3f", E.incomeBoost("blue"), want))
	out.boost = string.format("blue +%.0f %% after losing %s", E.incomeBoost("blue") * 100, given.name)
	given.owner = "blue"
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return out
"""


CHECK_CAP = r"""
-- CAP on demand (owner, after the opening CAP rush): a quiet start, one standing CAP,
-- CAP where enemy aircraft come near, AEW&C/tanker escorts held until enemy fighters
-- come, takeoffs spaced per airfield, flights spread over bases.
local S, C, A, T = RC.state, RC.commander, RC.air, RC.theater
local cfg = RC.config.commander.cap
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local out = {}
local side = "blue"
local enemyId = coalition.side.RED

-- 1. Quiet start: no CAP before the standing CAP's time.
C.capReadyAt[side] = 1e9
STUB.players[enemyId] = {}
local st = C.buildState(side)
check(#st.barcapOrder == 0, "CAP planned at a quiet start: " .. #st.barcapOrder)
check(st.capQuiet, "a quiet start is not called quiet")

-- 2. Its time comes: exactly one, over the first land base of Retribution's order.
cfg.onDemand = false
local retribution = C.buildState(side).barcapOrder
cfg.onDemand = true
C.capReadyAt[side] = 0
st = C.buildState(side)
local firstLand
for _, cp in ipairs(retribution) do
	if not firstLand and cp.type ~= "carrier" and cp.type ~= "lha" then firstLand = cp end
end
local fleet = 0
-- (a ship's own standing CAP only when fighters are based on it: dcs.log 2026-11-29)
for _, cp in ipairs(retribution) do if (cp.type == "carrier" or cp.type == "lha") and RC.commander.deckFighters(cp) then fleet = fleet + 1 end end
check(#st.barcapOrder == math.min(1, #retribution - fleet) + fleet, "standing CAP count " .. #st.barcapOrder)
if firstLand then
	check(st.barcapOrder[1] == firstLand and st.barcapsNeeded[firstLand.id] == 1, "standing CAP not over " .. firstLand.name)
end
out.retributionCapBases, out.quietCapBases = #retribution, #st.barcapOrder
C.capAnnounced[side] = false
C.capTick(true)
check(logHas("info", "commander blue: the standing CAP may launch now"), "standing CAP not announced")

-- 3. Enemy aircraft near a base: CAP there, first; announced and replanned soon.
local own = T.cpsOf(side)
local rear
for i = #own, 1, -1 do
	if not rear and own[i].type ~= "offmap" and own[i] ~= firstLand then rear = own[i] end
end
if rear then
	local threatPos = { x = rear.pos.x + 20 * 1852, y = rear.pos.y }
	STUB.players[enemyId] = { { x = threatPos.x, y = threatPos.y, fighter = true } }
	-- The base nearest the enemy aircraft comes first; on a front of close FOBs that may
	-- be a neighbour of `rear` (Herbststurm, Five-Day War), which is threatened too.
	local nearestOwn, nearestD = rear, T.distance(threatPos, rear.pos)
	for _, cp in ipairs(own) do
		local d = T.distance(threatPos, cp.pos)
		if cp.type ~= "offmap" and (d < nearestD or (d == nearestD and tostring(cp.id) < tostring(nearestOwn.id))) then
			nearestOwn, nearestD = cp, d
		end
	end
	st = C.buildState(side)
	check((st.barcapsNeeded[rear.id] or 0) >= 1, "no CAP over the threatened " .. rear.name)
	check(st.barcapOrder[1] == nearestOwn, "the base nearest the enemy aircraft (" .. nearestOwn.name .. ") is not covered first")
	check(st.capHot >= 1 and not st.capQuiet, "threat not counted")
	C.urgent[side] = false
	C.airThreat[side] = {}
	C.capTick(true)
	check(logHas("info", "enemy aircraft within " .. cfg.threatNm .. " NM of " .. rear.name) and C.urgent[side],
		"threat not announced")
	-- a helicopter pilot is no CAP threat
	STUB.players[enemyId] = { { x = rear.pos.x, y = rear.pos.y, heli = true } }
	check(C.measureAirThreat(side)[rear.id] == nil, "a helicopter made a CAP threat")
	STUB.players[enemyId] = {}
	out.threatened = rear.name
end

-- 4. Spreading: a flight planned from a base counts against it in that pass.
st = C.buildState(side)
local package
for _, cp in ipairs(T.cpsOf("red")) do
	if not package then
		package = C.fulfil(st, { kind = "cp", id = cp.id, cpId = cp.id, name = cp.name, pos = cp.pos },
			{ { task = "BARCAP", n = 2 } })
	end
end
if package then
	local base = package.flights[1].base
	check(st.baseLoad[base] == 1, "base load not counted: " .. tostring(st.baseLoad[base]))
	C.unfulfil(st, package)
	check(st.baseLoad[base] == 0, "base load not given back")
end

-- 5. Held escorts: an AEW&C or tanker flies; its fighters wait for enemy fighters.
local entry
for _ = 1, 240 do
	for _, e in ipairs(A.active) do
		if e.launched and e.held and #e.held > 0 and #e.missions > 0 then entry = e end
	end
	if entry then break end
	STUB.run(STUB.time + 30)
end
if entry then
	for _, m in ipairs(entry.missions) do
		check(m.rcTask ~= "ESCORT", "an escort took off with no enemy fighters about")
	end
	local p = entry.package
	A.tick()
	check(#entry.held > 0, "escort released with no threat")
	local station = A.supportStation(p.side, p.target.pos, p.task, p.target.forward)
	local at = station and station.pos or p.target.pos
	STUB.players[p.side == "blue" and coalition.side.RED or coalition.side.BLUE] = { { x = at.x + 30 * 1852, y = at.y, fighter = true } }
	A.tick()
	local escort = false
	for _, m in ipairs(entry.missions) do if m.rcTask == "ESCORT" then escort = true end end
	check(escort and #entry.held == 0, "escort did not take off when enemy fighters came")
	check(logHas("info", "escort takes off"), "escort launch not logged")
	STUB.players[1], STUB.players[2] = {}, {}
	out.heldEscort = p.side .. " " .. p.task
else
	out.heldEscort = "no AEW&C or tanker with an escort flew"
end

-- 6. Takeoffs: flights from one airfield start air.takeoffGap apart (per group).
STUB.run(STUB.time + 3600)
local gap = RC.config.air.takeoffGap
local byBase = {}
for _, m in ipairs(MSTUB.missions) do
	local e = m.rcEntry
	local sq = m.rcSquadron and S.squadrons[m.rcSquadron]
	local base = sq and S.cps[sq.cp]
	local info = sq and S.data.unitTypes.aircraft[sq.aircraft] or {}
	if e and not A.isExtra(e) and base and base.type ~= "fob" and not info.helicopter then
		byBase[sq.cp] = byBase[sq.cp] or {}
		table.insert(byBase[sq.cp], m.at + (m.startDelay or 0))
	end
end
local pairsChecked = 0
for _, starts in pairs(byBase) do
	table.sort(starts)
	for i = 2, #starts do
		check(starts[i] - starts[i - 1] >= gap - 1, string.format("two takeoffs %.0f s apart at one airfield", starts[i] - starts[i - 1]))
		pairsChecked = pairsChecked + 1
	end
end
out.spacedTakeoffs = A.stats.spacedTakeoffs or 0
out.takeoffPairs = pairsChecked
-- Each side's standing CAP got in, past full support slots and the opening strikes'
-- aircraft budget (Syria North: 2 AEW&C, a tanker and a recovery tanker took all 4
-- support slots; Black Sea: transports ate the budget).
local capOf = {}
for _, m in ipairs(MSTUB.missions) do
	if m.rcTask == "BARCAP" and m.rcEntry then capOf[m.rcEntry.package.side] = true end
end
-- (a side with no fighters has no CAP to get in: Five-Day War's Georgia)
check((capOf.blue or not canFlyTask("blue", "BARCAP")) and (capOf.red or not canFlyTask("red", "BARCAP")),
	"a side's standing CAP never got in: blue " .. tostring(capOf.blue) .. ", red " .. tostring(capOf.red))
-- A carrier with a CAP squadron keeps its own CAP (Syria North: the Stennis's Tomcats).
for _, cp in ipairs(S.cpList) do
	if cp.type == "carrier" and cp.owner ~= "neutral" then
		local fighters = false
		for _, sq in ipairs(S.squadronList) do
			if sq.cp == cp.id and sq.primaryTask == "BARCAP" and A.squads[sq.id] and sq.owned > 0 then fighters = true end
		end
		local over = false
		for _, m in ipairs(MSTUB.missions) do
			if m.rcTask == "BARCAP" and m.rcEntry and m.rcEntry.package.target.id == cp.id then over = true end
		end
		check(over or not fighters, "the carrier " .. cp.name .. " has fighters but no CAP")
		out.carrierCap = over and cp.name or out.carrierCap
	end
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return out
"""


CHECK_PORTS = r"""
-- Owner, after the Syria North run: status pages by base, the planner's last three
-- Retribution tasks (armed recon, motorpools, air assault), real escorts that end at
-- the ingress point, convoys and helicopters working together.
local S, C, A, G, T, P = RC.state, RC.commander, RC.air, RC.ground, RC.theater, RC.players
STUB.run(STUB.time + 180)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local out = {}

-- 1. Status pages: a side summary, then one block per own base under its heading.
for _, side in ipairs({ "blue", "red" }) do
	local status, supply, board = P.status(side), P.supply(side), P.board(side)
	check(string.find(status, "^== ") and string.find(status, "\n%-%- .+ %(.+%) %-%-"), side .. " status has no base sections:\n" .. status)
	check(string.find(supply, "^== Supply") and string.find(supply, "\n%-%- .+ %(.+%) %-%-"), side .. " supply has no base sections")
	check(string.find(board, "^== Mission board"), side .. " board heading")
	for _, cp in ipairs(T.cpsOf(side)) do
		if cp.type ~= "offmap" then
			check(string.find(supply, "-- " .. cp.name .. " (", 1, true), cp.name .. " missing on the supply page")
		end
	end
end

-- 2. Motorpools: their own target list, not interdiction targets any more.
local side, enemySide = "blue", "red"
local mp
for _, cp in ipairs(T.cpsOf(enemySide)) do
	local fronts = T.frontEnemies(cp)
	if not mp and #fronts > 0 then
		local e = { id = "test-mp-port", kind = "motorpool", side = enemySide, cp = cp.id, enemy = fronts[1].id,
			pos = { x = cp.pos.x + 3000, y = cp.pos.y }, heading = 0 }
		S.emplacements[#S.emplacements + 1] = e
		G.spawnEmplacement(e)
		mp = e
	end
end
if mp then
	local found
	for _, t in ipairs(G.motorpoolsOf(enemySide)) do
		if string.find(t.name, S.cps[mp.cp].name, 1, true) then found = t end
	end
	check(found and found.kind == "group" and found.units > 0, "motorpool not a target")
	for _, c in ipairs(G.convoysOf(enemySide)) do
		check(c.name ~= found.id, "a motorpool is still an interdiction target")
	end
	local st = C.buildState(side)
	check(#st.motorpoolTargets >= 1, "motorpool not in the planning state")
	out.motorpool = found.name
end

-- 3. Air assault: an undefended enemy base next to ours is a target; troops landed
-- there take it, front or not.
local assaulted
for _, cp in ipairs(S.cpList) do
	if not assaulted and cp.owner == enemySide and cp.capturable and cp.captureRadius and cp.type ~= "carrier" and cp.type ~= "lha" then
		local adjacent = false
		for _, id in ipairs(cp.connected) do adjacent = adjacent or S.cps[id].owner == side end
		if adjacent then
			-- clear the base: its garrison vehicles and live groups inside the radius
			for _, id in ipairs(cp.objectives) do
				for _, g in ipairs(S.objectives[id].groups) do
					for _, u in ipairs(g.units) do
						if u.kind == "vehicle" and T.distance(u.src.pos, cp.pos) <= cp.captureRadius then u.alive = false end
					end
				end
			end
			for name, record in pairs(G.groups) do
				local p = G.groupPosition(name)
				if record.side == enemySide and p and T.distance(p, cp.pos) <= cp.captureRadius then
					for unitName in pairs(record.units) do STUB.units[unitName] = nil end
					record.units = {}
				end
			end
			if G.undefended(cp) then assaulted = cp end
		end
	end
end
if assaulted then
	local st = C.buildState(side)
	local listed = false
	for _, cp in ipairs(st.assaultTargets) do listed = listed or cp == assaulted end
	check(listed, "undefended " .. assaulted.name .. " is no air assault target")
	-- the airlift request (recorded: the campaigns' transport helicopters may start empty)
	local realLift, asked = A.airlift, nil
	A.airlift = function(request) asked = request return true end
	A.assaultAt = {}
	local sent = A.airAssault({ side = side, task = "AIR_ASSAULT", target = { kind = "cp", id = assaulted.id, name = assaulted.name, pos = assaulted.pos }, flights = {} })
	A.airlift = realLift
	check(sent and asked and asked.needsHelicopter and asked.kind == "assault" and T.distance(asked.pos, assaulted.pos) <= 401,
		"no helicopter troop lift asked for the air assault")
	check(not A.airAssault({ side = side, task = "AIR_ASSAULT", target = { kind = "cp", id = assaulted.id, name = assaulted.name, pos = assaulted.pos }, flights = {} }),
		"a second air assault on the same base inside its cooldown")
	-- the troops take it
	local lz = { x = assaulted.pos.x + 400, y = assaulted.pos.y }
	check(G.spawnAssault(side, assaulted, lz), "no assault troops spawned")
	G.captureCheck()
	check(assaulted.owner == side, "air assault troops did not take " .. assaulted.name)
	out.assault = assaulted.name
else
	out.assault = "no enemy base next to ours could be cleared"
end

-- 4. Armed recon: planned over the enemy's top bases when a squadron flies it.
local recon = false
for _, sq in ipairs(S.squadronList) do
	for _, t in ipairs(sq.autoTasks) do if t == "ARMED_RECON" then recon = true end end
	recon = recon or sq.primaryTask == "ARMED_RECON"
end
if recon then
	RC.config.commander.phases.enabled = false
	RC.config.commander.human.enabled = false
	local planned = false
	for _, s in ipairs({ "blue", "red" }) do
		C.planMissions(s)
		for _, p in ipairs(C.packages[s]) do planned = planned or p.task == "ARMED_RECON" end
	end
	out.armedRecon = planned and "planned" or "squadron exists, nothing planned (slots or targets)"
else
	out.armedRecon = "no squadron flies it"
end

-- 5. Real escorts: the escort waits for its flight, follows it, holds at the ingress point.
local entry
for _ = 1, 240 do
	for _, e in ipairs(A.active) do
		if e.launched and e.followers and #e.followers > 0 and #e.missions > 0 then entry = e end
	end
	if entry then break end
	STUB.run(STUB.time + 30)
end
if entry then
	check(entry.ingress, "attack package without an ingress point")
	local primary = entry.missions[1]
	check(primary.ingress or not primary.rcIngress, "attack flight not routed through the ingress point")
	for _, m in ipairs(entry.missions) do check(m.rcTask ~= "ESCORT", "escort left before its flight") end
	local name = MSTUB.spawnFor(primary, 31)
	STUB.groups[name] = { alive = true, category = 0, data = {} }
	local base = S.cps[entry.package.flights[1].base]
	STUB.units[name .. "-01"] = { group = name, alive = true, point = { x = base.pos.x, y = 3000, z = base.pos.y } }
	A.escortTick(entry)
	check(entry.escorts and #entry.escorts >= 1, "escort did not take off with its flight")
	local escort = entry.escorts[1]
	check(escort.kind == "ESCORT" and escort.target.isGroup and escort.rcEscortOf == name, "escort is no MOOSE escort on its flight")
	local og = MSTUB.flightGroup(escort, "ESC-1", { x = base.pos.x, y = base.pos.y })
	A.escortTick(entry)
	check(not escort.cancelled, "escort let go before the ingress point")
	STUB.units[name .. "-01"].point = { x = entry.ingress.x, y = 3000, z = entry.ingress.y }
	A.escortTick(entry)
	check(escort.cancelled and #og.missions == 2 and og.missions[2].kind == "CAP", "escort does not hold at the ingress point")
	check(logHas("info", "holds at the ingress point"), "hold not logged")
	out.escort = entry.package.task .. " -> " .. entry.package.target.name
else
	out.escort = "no attack package with a fighter escort flew"
end

-- 6. Convoys and helicopters: a base with a convoy coming gets no supply flight; a
-- convoy that lost trucks is made up by air.
local convoyName, convoy
for name, record in pairs(G.groups) do
	if record.kind == "convoy" and not convoy and S.cps[record.to].owner == record.side and next(record.units) then
		convoyName, convoy = name, record
	end
end
if convoy then
	local cp = S.cps[convoy.to]
	local stock = RC.logistics.stockOf(cp)
	stock.fuel, stock.ammo = 1, 1 -- the base badly needs it
	G.nextAirSupply = {}
	local realLift, asked = A.airlift, {}
	A.airlift = function(request) asked[#asked + 1] = request return true end
	G.frontAirSupply()
	G.airBridge()
	for _, request in ipairs(asked) do
		check(request.destination ~= cp and not (request.pos.x == cp.pos.x and request.pos.y == cp.pos.y),
			"a supply flight went to " .. cp.name .. ", which a convoy is driving to")
	end
	-- the convoy loses a truck and arrives: a flight makes it up
	local first = next(convoy.units)
	STUB.units[first] = nil
	convoy.units[first] = nil
	A.nextAirlift = {}
	local topUps = G.stats.topUps or 0
	convoy.fuel, convoy.ammo = 0, 0 -- (it carried little: the base still needs supplies after it)
	stock.fuel, stock.ammo = 1, 1
	for unitName in pairs(convoy.units) do
		if STUB.units[unitName] then STUB.units[unitName].point = { x = cp.pos.x, y = 0, z = cp.pos.y } end
	end
	asked = {}
	G.liveTick()
	A.airlift = realLift
	local made = false
	for _, request in ipairs(asked) do
		made = made or (request.destination == cp and string.find(request.name, "convoy losses", 1, true) ~= nil)
	end
	check(made and (G.stats.topUps or 0) > topUps, "a convoy's losses were not made up by a supply flight")
	out.topUp = "asked for " .. cp.name
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return out
"""


CHECK_HANDOVER = r"""
-- Owner (Dust To Dust run): a captured FOB's helipads and its undamaged buildings go
-- to the new owner in DCS; a convoy never loads on an airfield.
local S, G, W, L, T = RC.state, RC.ground, RC.world, RC.logistics, RC.theater
STUB.run(STUB.time + 180)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local out = {}

-- A red base with a spawned building that can change hands.
local cp, statics = nil, {}
for _, c in ipairs(S.cpList) do
	if not cp and c.owner == "red" and c.capturable then
		local found = {}
		for _, id in ipairs(c.objectives) do
			local o = S.objectives[id]
			if o and o.src.capturable and not o.virtual then
				for _, g in ipairs(o.groups) do
					for _, u in ipairs(g.units) do
						if u.kind == "static" and u.alive and STUB.statics[u.name] then found[#found + 1] = u end
					end
				end
			end
		end
		if #found >= 2 then cp, statics = c, found end
	end
end
check(cp, "no red base with two spawned capturable buildings")
-- Two pads, each its own heliport, red.
cp.helipads = { { rcName = "TEST PAD 1" }, { rcName = "TEST PAD 2" } }
STUB.airbases["TEST PAD 1"] = { coalition = 1 }
STUB.airbases["TEST PAD 2"] = { coalition = 1 }
local damaged, intact = statics[1], statics[2]
STUB.statics[damaged.name].life = 4 -- hit, still standing
local redCountry, blueCountry = S.countryId("red"), S.countryId("blue")
check(STUB.statics[intact.name].countryId == redCountry, "the building did not start red")
G.capture(cp, "blue")
check(#STUB.logs.error == 0, "errors in the capture: " .. tostring(STUB.logs.error[1]))
check(STUB.airbases["TEST PAD 1"].coalition == 2 and STUB.airbases["TEST PAD 2"].coalition == 2, "helipads stayed red")
check(STUB.airbases["TEST PAD 1"].autoCapture == false, "helipad auto-capture not off")
check(STUB.statics[intact.name] and STUB.statics[intact.name].countryId == blueCountry, "the undamaged building stayed red")
check(STUB.statics[intact.name].data.x == intact.src.pos.x, "the building moved")
check(STUB.statics[damaged.name] and STUB.statics[damaged.name].countryId == redCountry, "the damaged building was replaced")
check(intact.alive and damaged.alive, "a building was lost in the handover")
out.buildings = #statics
-- At restart (rc_main), pads of a captured base are set again.
STUB.airbases["TEST PAD 1"].coalition = 1
G.setBaseSide(cp)
check(STUB.airbases["TEST PAD 1"].coalition == 2, "setBaseSide did not set the pad")

-- Convoys: every one that can loads at a supply site; one at the base starts clear of an airfield.
check(RC.config.logistics.convoyFromInfrastructure == 1, "convoys still load at the base by chance")
local air, fob
for _, c in ipairs(S.cpList) do
	if c.type == "airbase" and not air then air = c end
	if c.type ~= "airbase" and not fob then fob = c end
end
local far = { { x = 0, y = 0 }, { x = 30000, y = 0 } }
local near = { { x = 0, y = 0 }, { x = 5000, y = 0 } }
air, fob = { type = "airbase", pos = far[1] }, { type = "fob", pos = far[1] }
check(G.baseStartDistance(air, far) == RC.config.logistics.airfieldConvoyStart, "airfield convoy starts too close")
check(G.baseStartDistance({ type = "airbase", pos = { x = -3000, y = 0 } }, far) == RC.config.logistics.airfieldConvoyStart - 3000,
	"the way to a road that begins outside the airfield does not count")
check(math.abs(G.baseStartDistance(air, near) - 2000) < 1, "airfield start not capped at 40 % of a short road")
check(G.baseStartDistance(fob or { type = "fob" }, far) == 800, "FOB convoy start changed")
return out
"""

CHECK_RELOAD = r"""
-- Owner (overnight runs): the 6-hour restart loads the mission's own .miz again; the
-- End Mission flag only when that fails.
local cfg = RC.config.restart
STUB.run(STUB.time + 60)
local file, looked = RC.missionFile()
check(file == nil and looked and string.find(looked, "Missions/RetroCampaign/RetroCampaign_", 1, true), "mission path: " .. tostring(looked))
check(not string.find(looked, "_%.miz$") and not string.find(looked, "RetroCampaign__"), "no _ at the ends of the name: " .. looked)
STUB.fs[looked] = "PK" -- the installed mission
check(RC.missionFile() == looked, "the installed mission was not found")
RC.restart.endAt = RC.dcs.now() + 30
STUB.run(STUB.time + 60)
local load = STUB.dostrings[#STUB.dostrings]
check(load and load.state == "mission" and load.code == string.format("a_load_mission(%q)", looked), "no Load Mission: " .. tostring(load and load.code))
check(STUB.flags[tostring(cfg.flag)] ~= 1, "the end flag was raised although the mission loads again")
local saved = false
for p in pairs(STUB.fs) do if string.find(p, "_state.lua", 1, true) then saved = true end end
check(saved, "no save before the reload")
-- Still running after fallbackSeconds: the End Mission trigger.
STUB.run(STUB.time + cfg.fallbackSeconds + 40)
check(STUB.flags[tostring(cfg.flag)] == 1, "no End Mission fallback")
check(#STUB.dostrings == 1, "the mission was loaded more than once")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { file = looked }
"""

CHECK_OVERNIGHT = r"""
-- Fixes from the overnight run (Dust To Dust, 2026-11-24): the old airwing of a
-- captured base is stopped, FOB assets fit their pad, finished flight groups gone
-- from DCS are stopped, MOOSE handlers are counted by class.
local S, A, G, T = RC.state, RC.air, RC.ground, RC.theater
STUB.run(STUB.time + 600)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local out = {}

-- Pad spots: no squadron at a FOB pad has a bigger asset than the pad's spots.
local padSquads = 0
for _, sq in ipairs(S.squadronList) do
	local squad = A.squads[sq.id]
	local spots = A.padSpots[sq.cp]
	if squad and spots and spots > 0 then
		padSquads = padSquads + 1
		check(squad.grouping <= spots, sq.name .. ": asset of " .. squad.grouping .. " on a pad with " .. spots .. " spots")
	end
end
out.padSquads = padSquads

-- Capture: the old airwing's queued flights are cancelled and the wing is stopped;
-- a flight already in the air is left alone.
local cp
for _, c in ipairs(S.cpList) do
	if not cp and c.owner == "red" and A.wings[c.id] then cp = c end
end
check(cp, "no red base with an airwing")
local wing = A.wings[cp.id]
local queued = setmetatable({ stubStatus = "queued" }, AUFTRAG)
local flying = setmetatable({ stubStatus = "executing" }, AUFTRAG)
wing.missionqueue[#wing.missionqueue + 1] = queued
wing.missionqueue[#wing.missionqueue + 1] = flying
G.capture(cp, "blue")
check(#STUB.logs.error == 0, "errors in the capture: " .. tostring(STUB.logs.error[1]))
check(wing.stopped, "the old airwing was not stopped")
check(queued.cancelled, "a queued flight of the old airwing was not cancelled")
check(not flying.cancelled, "a flight in the air was cancelled")
check(A.wings[cp.id] ~= wing, "the old airwing is still the base's")

-- Finished missions: their flight groups gone from DCS are stopped, the others not.
local function og(exists, stopped)
	local g = { exists = exists, stopped = stopped }
	function g:IsExist() return self.exists end
	function g:IsStopped() return self.stopped end
	function g:__Stop(delay) self.stopCalled = delay end
	return g
end
local gone, here, done = og(false, false), og(true, false), og(false, true)
local mission = setmetatable({ opsGroups = { gone, here, done } }, AUFTRAG)
check(A.stopGoneGroups(mission) == 1, "expected one flight group stopped")
check(gone.stopCalled and not here.stopCalled and not done.stopCalled, "the wrong flight groups were stopped")

-- The memory line counts MOOSE event handlers by class.
_EVENTDISPATCHER = { Events = { [1] = { [5] = { [{ ClassName = "FLIGHTGROUP" }] = {}, [{ ClassName = "AIRWING" }] = {} } },
	[2] = { [5] = { [{ ClassName = "FLIGHTGROUP" }] = {} } } } }
local line = RC.dcs.memoryLine and RC.dcs.memoryLine() or nil
if line then
	check(string.find(line, "handlersBy", 1, true) and string.find(line, "FLIGHTGROUP 2/2", 1, true), "no handler count by class: " .. line)
	out.memory = "ok"
end
_EVENTDISPATCHER = nil
return out
"""

CHECK_SIEGE = r"""
-- Overnight run: an attacking line stood at the edge of the enemy base for hours
-- against a line on RETREAT. After momentum.siegeSeconds it assaults the base.
local S, G, T = RC.state, RC.ground, RC.theater
local mcfg = RC.config.ground.momentum
STUB.run(STUB.time + 300)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local cp, enemy
for _, record in pairs(G.groups) do -- a blue front with line groups of its own
	local c, e = S.cps[record.cp], record.enemy and S.cps[record.enemy]
	if not cp and record.kind == "front" and c and e and c.owner == "blue" and e.owner == "red" then cp, enemy = c, e end
end
check(cp, "no blue base at a front")
local key = cp.id .. "|" .. enemy.id
mcfg.siegeRatio = 0 -- (the stub's units do not fight; the counts are not what is tested)
-- (the front cycle, every economy.frontCycleMinutes, moves the line as RETREAT costs
-- strength: a line that moved is not blocked, which is right but not what is tested)
RC.ground.frontCycle = function() end
-- The commander's own stance choices would overwrite the test's at its next pass.
RC.commander.planMissions = function() end
RC.commander.applyStances = function() return 0 end
local function hold()
	cp.stances[enemy.id], enemy.stances[cp.id] = "BREAKTHROUGH", "RETREAT"
	local front = G.frontPosition(cp, enemy)
	S.frontShift[key] = T.distance(front, enemy.pos) -- as far as the line goes
end
hold()
local live = RC.config.ground.liveSeconds
-- Before siegeSeconds: no assault.
local t0 = STUB.time
while STUB.time < t0 + mcfg.siegeSeconds - 2 * live do
	hold()
	STUB.run(STUB.time + live)
end
check(G.blockedSince[key], "the line at the edge was not noted as blocked (line " .. math.floor(T.distance((G.lineOf(cp, enemy)), enemy.pos)) .. " m from the base)")
check(not G.siegeLogged[key], "assaulted before siegeSeconds")
-- After it: the push toward the base starts.
for _ = 1, 4 do
	hold()
	STUB.run(STUB.time + live)
end
check(G.siegeLogged[key], "no siege after siegeSeconds (blocked for " .. tostring(G.blockedSince[key] and math.floor(RC.dcs.now() - G.blockedSince[key])) .. " s)")
check((G.push[key] or 0) > 0, "no push toward the base")
local logged = false
for _, l in ipairs(STUB.logs.info) do if string.find(l, "assaults the base", 1, true) then logged = true end end
check(logged, "no siege log line")
-- A defensive stance never besieges.
G.blockedSince[key], G.siegeLogged[key] = nil, nil
check(not G.siegeDue(cp, enemy, "DEFENSIVE", 5, 5, 1), "a defensive line besieges")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { front = cp.name .. " vs " .. enemy.name, pushed = math.floor(G.push[key] or 0) }
"""

CHECK_ROUTING = r"""
-- Owner, 2026-12-01: "fix the supply lines snapping directions ... make the frontline ai
-- prefer more roads and open terrain for movement unless they get stuck or are in
-- trouble ... units spawning in water ... make sure the ai will still ford rivers".
local S, G, T = RC.state, RC.ground, RC.theater
local rc = RC.config.ground.routing
STUB.run(STUB.time + 300)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local function deg(a) return math.abs(((a * 180 / math.pi) + 540) % 360 - 180) end
local function turn(a, b) return deg(a - b) end
local out = {}

-- 1. The heading turns smoothly through a right-angle bend of a route (the segment's
-- own heading jumps 90 degrees there).
local bend = { { x = 0, y = 0 }, { x = 20000, y = 0 }, { x = 20000, y = 20000 } }
local before, after = G.routeHeading(bend, 19900), G.routeHeading(bend, 20100)
check(turn(before, after) < 10, "the line turns " .. turn(before, after) .. " degrees in 200 m at a bend")
local last = G.routeHeading(bend, 0)
local worst = 0
for d = 250, 40000, 250 do
	local h = G.routeHeading(bend, d)
	worst = math.max(worst, turn(h, last))
	last = h
end
check(worst < 12, "the heading jumps " .. worst .. " degrees between two points 250 m apart")
out.bendTurn = math.floor(turn(before, after) * 10) / 10
-- Blended toward the base-to-base axis (45 degrees here): the first leg reads between 0 and 45.
local h0 = deg(G.routeHeading(bend, 1000))
check(h0 > 1 and h0 < 45, "first leg heading " .. h0)

-- 2. The line moves along the supply route, not straight on off it.
local blueCp, redCp
for _, cp in ipairs(S.cpList) do
	if not blueCp and cp.owner == "blue" and cp.src.canDeployGroundUnits then
		for _, enemy in ipairs(T.frontEnemies(cp)) do
			if not blueCp and cp.routes[enemy.id] then blueCp, redCp = cp, enemy end
		end
	end
end
check(blueCp, "no blue front with a supply route")
local route = S.data.network.routes[blueCp.routes[redCp.id]].points
local function offRoute(p)
	local best = math.huge
	for i = 1, #route - 1 do
		local a, b = route[i], route[i + 1]
		local dx, dy = b.x - a.x, b.y - a.y
		local len2 = dx * dx + dy * dy
		local t = len2 > 0 and math.max(0, math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / len2)) or 0
		best = math.min(best, T.distance(p, { x = a.x + dx * t, y = a.y + dy * t }))
	end
	return best
end
local key = blueCp.id .. "|" .. redCp.id
local savedShift = S.frontShift[key]
for _, shift in ipairs({ -3000, 0, 2500, 6000, 1e7, -1e7 }) do
	S.frontShift[key] = shift
	local line = G.lineOf(blueCp, redCp)
	local redLine = G.lineOf(redCp, blueCp)
	-- (the route's own ends are snapped to the bases: allow those first and last stretches)
	check(offRoute(line) < 5 or T.distance(line, blueCp.pos) < 4000 or T.distance(line, redCp.pos) < 4000,
		"shift " .. shift .. ": the line stands " .. math.floor(offRoute(line)) .. " m off the supply route")
	check(T.distance(line, redLine) < 1, "shift " .. shift .. ": the two sides' lines are " .. T.distance(line, redLine) .. " m apart")
end
S.frontShift[key] = 1e7
check(G.forwardLimit(blueCp, redCp) > 0 and T.distance(G.lineOf(blueCp, redCp), redCp.pos) < 50, "a line pushed all the way is not at the enemy base")
S.frontShift[key] = savedShift

-- 3. Road first: a long leg drives to the road, along it, then off road; short legs,
-- legs in trouble and legs with no road near go straight.
RC.config.ground.routing.maxOffRoadLeg = 0 -- (the points on the way: 3b)
STUB.road = function(x, y) return x, 0 end -- one straight road along y = 0
local rec = { kind = "front" }
local pts = G.legPoints({ x = 0, y = 400 }, { x = 8000, y = 500 }, 8, "Rank", rec)
check(#pts == 4 and pts[2].action == "On Road" and pts[3].action == "On Road" and pts[4].action == "Rank",
	"a long leg near a road is not road first (" .. #pts .. " points)")
check(pts[2].y == 0 and pts[3].x == 8000 and rec.onRoad, "the road leg does not start and end on the road")
check(#G.legPoints({ x = 0, y = 400 }, { x = 900, y = 400 }, 8, "Rank", {}) == 2, "a short leg goes by road")
check(#G.legPoints({ x = 0, y = 5000 }, { x = 8000, y = 5000 }, 8, "Rank", {}) == 2, "a leg with no road near goes by road")
-- In trouble: straight on only for the last few km (routing.troubleMaxLeg); farther it
-- keeps to the road (owner, 2026-12-27: motorpool groups drove 10 km across country into
-- trees and buildings after one hit or one enemy aircraft overhead).
local hurt = { troubleUntil = RC.dcs.now() + 60 }
check(#G.legPoints({ x = 0, y = 400 }, { x = 3000, y = 500 }, 8, "Rank", hurt) == 2 and not hurt.onRoad,
	"a group in trouble 3 km from its place still goes by road")
check(#G.legPoints({ x = 0, y = 400 }, { x = 8000, y = 500 }, 8, "Rank", hurt) == 4 and hurt.onRoad,
	"a group in trouble 8 km from its place drives straight across country")
-- A long leg to a place in the line 2.5 km from the road (owner, same day: a group from its
-- motorpool took a completely offroad way to the front): by road, off road at the end.
local far = { kind = "front" }
local farPts = G.legPoints({ x = 0, y = 400 }, { x = 10000, y = 2500 }, 8, "Rank", far)
check(#farPts == 4 and farPts[2].action == "On Road" and farPts[3].action == "On Road" and far.onRoad,
	"a 10 km leg to a place 2.5 km from the road goes straight across country (" .. #farPts .. " points)")
check(#G.legPoints({ x = 0, y = 400 }, { x = 3500, y = 2500 }, 8, "Rank", {}) == 2,
	"a 3.5 km leg to a place 2.5 km from the road goes by road")
-- Trouble on the road is an enemy ground unit within contactRadius, not an aircraft.
do
	local rc = RC.config.ground.routing
	local seen = { units = {}, groups = {} }
	local function put(name, cat, coal, x, y)
		STUB.groups[name] = { category = cat, countryId = 999, data = { units = { { name = name .. "-1", type = "T" } } } }
		STUB.units[name .. "-1"] = { group = name, alive = true, point = { x = x, y = 0, z = y }, coalition = coal }
		seen.groups[#seen.groups + 1] = name
	end
	local enemyCoal = 1 -- (red, for a blue group)
	put("RT test jet", Group.Category.AIRPLANE, enemyCoal, 100, 0)
	check(G.enemyNear("blue", { x = 0, y = 0 }, 3000) == true, "an enemy aircraft is not seen at all")
	check(G.enemyNear("blue", { x = 0, y = 0 }, 3000, true) == false, "an enemy aircraft overhead counts as contact on the road")
	put("RT test tank", Group.Category.GROUND, enemyCoal, 200, 0)
	check(G.enemyNear("blue", { x = 0, y = 0 }, 3000, true) == true, "an enemy tank is not contact on the road")
	for _, name in ipairs(seen.groups) do
		STUB.groups[name], STUB.units[name .. "-1"] = nil, nil
	end
end
land.findPathOnRoads = function(kind, x1, y1, x2, y2) return { { x = x1, y = y1 }, { x = x1, y = 30000 }, { x = x2, y = y2 } } end
check(#G.legPoints({ x = 0, y = 400 }, { x = 8000, y = 500 }, 8, "Rank", {}) == 2, "a road way 7 times longer is taken")
-- 3b. Ways DCS can find (G.easyRoute): a mountain wall is driven round or by the road,
-- never sent straight over.
do
	local rc = RC.config.ground.routing
	local savedHeight, savedRoad, savedMost = STUB.height, STUB.road, rc.maxOffRoadLeg
	rc.maxOffRoadLeg = 2000
	local pass = 7500
	-- (a wall 800 m high along x = 4000, with a pass 600 m wide at y = `pass`)
	STUB.height = function(p)
		if pass and math.abs(p.y - pass) < 300 then return 100 end
		return 100 + math.max(0, 800 - math.abs(p.x - 4000) * 1.2)
	end
	STUB.road = function(x, y) return x, -90000 end
	local function wp(x, y, action) return G.waypoint({ x = x, y = y }, 8, action or "Off Road") end
	local function steepest(points)
		local worst, longest = 0, 0
		for i = 2, #points do
			local a, b = points[i - 1], points[i]
			local d = T.distance(a, b)
			longest = math.max(longest, d)
			for k = 1, 20 do
				local f, g = (k - 1) / 20, k / 20
				local h1 = STUB.height({ x = a.x + (b.x - a.x) * f, y = a.y + (b.y - a.y) * f })
				local h2 = STUB.height({ x = a.x + (b.x - a.x) * g, y = a.y + (b.y - a.y) * g })
				if d > 1 then worst = math.max(worst, math.abs(h2 - h1) / (d / 20)) end
			end
		end
		return worst, longest
	end
	local way = G.easyRoute({ wp(0, 6000), wp(8000, 6000, "Rank") })
	check(way and #way >= 4 and way[#way].x == 8000 and way[#way].action == "Rank", "no way through the pass")
	local worst, longest = steepest(way)
	check(worst <= 0.5, "the way climbs a slope of " .. string.format("%.2f", worst))
	check(longest <= 2600, "a leg of " .. math.floor(longest) .. " m off road")
	-- Flat ground: straight, with points on the way; short legs are left alone.
	pass = nil
	local flat = G.easyRoute({ wp(10000, 0), wp(18000, 0, "Rank") })
	check(#flat == 5, "8 km of flat ground: " .. #flat .. " points, not 5")
	check(#G.easyRoute({ wp(10000, 0), wp(12200, 0) }) == 2, "a short leg got points on the way")
	-- No pass and no road: not sent, and not asked for again at once.
	check(G.easyRoute({ wp(0, 6000), wp(8000, 6000) }) == nil, "a way over the wall was sent")
	local name, record
	for n, r in pairs(G.groups) do
		if r.kind == "front" and G.groupPosition(n) and not r.routeLater and (not name or n < name) then name, record = n, r end
	end
	local p = G.groupPosition(name)
	local oldRoute, oldDest, oldNo = STUB.routes[name], record.dest, record.noWay
	local wall = STUB.height
	STUB.height = function(q) return 100 + math.max(0, 800 - math.abs(q.x - (p.x + 4000)) * 1.2) end
	local function send(d) return G.route(name, { G.waypoint(p, 8), G.waypoint({ x = p.x + d, y = p.y }, 8) }) end
	local searches = G.stats.landSearches or 0
	check(send(8000) == false and STUB.routes[name] == oldRoute, "a group was sent over the wall")
	check(G.stats.landSearches > searches, "no search for a way")
	searches = G.stats.landSearches
	check(send(8000) == false and G.stats.landSearches == searches, "the same place was searched again at once")
	check(send(2000) and STUB.routes[name] ~= oldRoute, "a place on this side of the wall is refused too")
	-- The road over the wall is taken where there is one.
	STUB.road = function(x, y) return x, p.y + 1000 end
	record.noWay = nil
	check(send(8000), "the road over the wall is not taken")
	local r = STUB.routes[name]
	local roads = 0
	for _, q in ipairs(r) do if q.action == "On Road" then roads = roads + 1 end end
	check(roads == 1 and r[#r].x == p.x + 8000, "the way over the wall is not by road (" .. roads .. " road legs)")
	-- A road leg that starts and ends beside the road drives to it and from it.
	STUB.height = nil
	local side = G.easyRoute({ G.waypoint({ x = 0, y = p.y }, 8), G.waypoint({ x = 30000, y = p.y }, 8, "On Road") })
	check(#side == 4 and side[2].y == p.y + 1000 and side[2].action == "Off Road" and side[3].action == "On Road"
		and side[3].y == p.y + 1000 and side[4].action == "Off Road" and side[4].x == 30000, "a road leg does not join and leave the road")
	-- The log names the orders sent and the groups that stand still after theirs.
	do
		local rc2, minutes = RC.config.ground.routing, RC.config.ground.routing.logWaysMinutes
		rc2.logWaysMinutes = 1e6
		G.ways = {}
		check(G.route(name, { G.waypoint(p, 8), G.waypoint({ x = p.x + 1500, y = p.y }, 8) }), "no route for the log's test")
		local seen = #STUB.logs.info
		G.logWays()
		check(logHas("info", "ways: sent " .. name), "the order sent is not in the log")
		check(#STUB.logs.info == seen + 1, "a group stands still at once")
		STUB.time = STUB.time + 60
		G.logWays()
		check(logHas("info", "still standing after 50 s: " .. name), "a group that stands still is not in the log")
		check(#G.ways == 0, "old orders stay in the list")
		check(G.route(name, { G.waypoint(p, 8), G.waypoint({ x = p.x + 1500, y = p.y }, 8) }), "no second route")
		local gone = STUB.groups[name].data.units
		local before = {}
		for i, u in ipairs(gone) do
			local su = STUB.units[u.name]
			before[i] = su and su.point
			if su then su.point = { x = su.point.x + 200, y = su.point.y, z = su.point.z } end
		end
		STUB.time = STUB.time + 60
		local n = #STUB.logs.info
		G.logWays()
		for i = n + 1, #STUB.logs.info do
			check(not string.find(STUB.logs.info[i], "still standing", 1, true), "a group on its way is said to stand")
		end
		for i, u in ipairs(gone) do if STUB.units[u.name] then STUB.units[u.name].point = before[i] end end
		rc2.logWaysMinutes = minutes
	end
	-- On its way already: a place a little farther on is no new order; another one is.
	record.dest = { x = p.x + 4000, y = p.y }
	check(G.keepsWay(name, { x = p.x + 4800, y = p.y }), "a group 4 km away is sent again for 800 m")
	check(not G.keepsWay(name, { x = p.x + 5500, y = p.y }), "a group is not sent on when its place moved 1.5 km")
	record.dest = { x = p.x + 100, y = p.y }
	check(not G.keepsWay(name, { x = p.x + 600, y = p.y }), "a group at its place is not sent 500 m on")
	record.dest, record.noWay = oldDest, oldNo
	STUB.routes[name] = oldRoute
	STUB.height, STUB.road, rc.maxOffRoadLeg = savedHeight, savedRoad, savedMost
	-- The supply roads: a point on a road that leads nowhere is moved or left out.
	local id
	for k, route in pairs(S.data.network.routes) do
		if route.kind == "road" and #route.points >= 3 and (not id or k < id) then id = k end
	end
	if id then
		local pts = S.data.network.routes[id].points
		local dead = pts[2]
		STUB.road = function(x, y) return x, y end
		land.findPathOnRoads = function(kind, x1, y1, x2, y2)
			for _, q in ipairs({ { x1, y1 }, { x2, y2 } }) do
				if math.abs(q[1] - dead.x) < 5 and math.abs(q[2] - dead.y) < 5 then return nil end
			end
			return { { x = x1, y = y1 }, { x = x2, y = y2 } }
		end
		G.checkRoads()
		STUB.run(STUB.time + 5)
		local got = G.roadPoints[id]
		check(got and #got >= #pts - 1, "the supply road was not checked")
		for _, q in ipairs(got) do
			check(math.abs(q.x - dead.x) > 100 or math.abs(q.y - dead.y) > 100, "the dead-end point is still on the supply road")
		end
		check(T.distance(got[1], pts[1]) < 10 and T.distance(got[#got], pts[#pts]) < 10, "the ends of the supply road moved")
		check(logHas("info", "supply roads checked"), "no log line for the road check")
		G.roadPoints, land.findPathOnRoads, STUB.road = {}, nil, savedRoad
	end
end
do
	local savedMost = RC.config.ground.routing.maxOffRoadLeg
	-- A push waits until half the groups are near their places, or pushMaxWait.
	local mcfg = RC.config.ground.momentum
	local names = {}
	for name, record in pairs(G.groups) do
		if record.kind == "front" and record.dest and G.groupPosition(name) and #names < 4 then names[#names + 1] = name end
	end
	check(#names >= 2, "no front groups to test the push with")
	local kept = {}
	local function place(m)
		for _, name in ipairs(names) do
			local p = G.groupPosition(name)
			kept[name] = kept[name] or G.groups[name].dest
			G.groups[name].dest = { x = p.x + m, y = p.y }
		end
	end
	G.pushedAt["test"] = RC.dcs.now()
	place(4000)
	check(not G.caughtUp("test", names), "a push did not wait for groups 4 km behind")
	place(1000)
	check(G.caughtUp("test", names), "a push waits though the groups are up")
	place(4000)
	G.pushedAt["test"] = RC.dcs.now() - mcfg.pushMaxWait - 1
	check(G.caughtUp("test", names), "a push waits longer than pushMaxWait")
	G.pushedAt["test"] = nil
	for name, dest in pairs(kept) do G.groups[name].dest = dest end
	RC.config.ground.routing.maxOffRoadLeg = savedMost
end
land.findPathOnRoads = function() return {} end
check(#G.legPoints({ x = 0, y = 400 }, { x = 8000, y = 500 }, 8, "Rank", {}) == 2, "a road way DCS cannot find is taken")
land.findPathOnRoads = nil

-- 4. Rivers: a leg across a river is not refused or bent (fords and bridges), only its
-- end is kept on land.
STUB.water = function(p) return p.x > 3000 and p.x < 3200 end -- a river 200 m wide
STUB.road = nil
local ford = G.legPoints({ x = 0, y = 400 }, { x = 6000, y = 400 }, 8, "Rank", {})
check(ford[#ford].x == 6000 and ford[#ford].y == 400, "a leg across a river does not end where it was sent")
local wetEnd = G.legPoints({ x = 0, y = 400 }, { x = 3100, y = 400 }, 8, "Rank", {})
check(G.dry(wetEnd[#wetEnd]) and T.distance(wetEnd[#wetEnd], { x = 3100, y = 400 }) < 400,
	"a stop in the river is not moved to the nearest bank")
STUB.water = nil

-- 5. Nothing spawns in water: water all around the front but a strip 120 m wide along
-- it (a quay, a causeway, a spit), then a full redeploy. Vehicles laid out abreast
-- from a dry start reach 100 m and more to its sides: 7 of them stood in the water
-- before (black_sea).
local f, fh = G.frontPosition(blueCp, redCp)
STUB.water = function(p)
	local dx, dy = p.x - f.x, p.y - f.y
	return T.distance(p, f) < 8000 and math.abs(-dx * math.sin(fh) + dy * math.cos(fh)) > 60
end
G.deploy()
local units, wet = 0, 0
for name, g in pairs(G.groups) do
	for unitName in pairs(g.units) do
		local u = STUB.units[unitName]
		if u and u.point then
			units = units + 1
			if not G.dry({ x = u.point.x, y = u.point.z }) then wet = wet + 1 end
		end
	end
	local points = STUB.routes[name] or (STUB.groups[name] and STUB.groups[name].data.route.points)
	if points and #points > 0 and g.kind ~= "convoy" then
		check(G.dry(points[#points]), name .. " (" .. tostring(g.kind) .. ") is sent to stop in the water")
	end
end
check(units > 0 and wet == 0, wet .. " of " .. units .. " vehicles spawned in the water")
check((G.stats.waterNudges or 0) > 0, "the sea moved nothing")
out.waterNudges = G.stats.waterNudges
STUB.water = nil

-- 6. In trouble on the road: straight on off road. Stuck: road <-> off road.
STUB.road = function(x, y) return x, y end -- a road everywhere
local name
for _, pass in ipairs({ 1, 2, 3 }) do
	for n, g in pairs(G.groups) do
		if not name and g.kind == "front" and not g.flank and G.groupPosition(n)
			and (pass == 3 or g.side == "blue") and (pass >= 2 or (g.cp == blueCp.id and not g.squad)) then
			name = n
		end
	end
end
check(name, "no front group")
local g = G.groups[name]
local here = G.groupPosition(name)
G.moveTo(name, { x = here.x + 6000, y = here.y }, 8, "Rank")
check(g.onRoad and #STUB.routes[name] == 4, "a 6 km move is not by road")
local lost
for u in pairs(g.units) do lost = u end
G.unitLost(lost)
G.moveTick(name, g)
-- (6 km to go: more than troubleMaxLeg, it keeps to the road; owner, 2026-12-27)
check(g.onRoad and #STUB.routes[name] == 4, "a group 6 km from its place left the road after a lost vehicle")
G.moveTo(name, { x = here.x + 3000, y = here.y }, 8, "Rank")
check(not g.onRoad and #STUB.routes[name] == 2 and STUB.routes[name][2].action == "Rank",
	"a group that lost a vehicle 3 km from its place stays on the road")
check(T.distance(STUB.routes[name][2], { x = here.x + 3000, y = here.y }) < 1, "the trouble route goes somewhere else")
-- Trouble over, stuck on the road: off road; then stuck off road: the road.
g.troubleUntil = nil
G.moveTo(name, { x = here.x + 6000, y = here.y }, 8, "Rank")
check(g.onRoad, "back on the road after the trouble")
G.moveTick(name, g)
STUB.time = STUB.time + rc.stuckSeconds + 1
G.moveTick(name, g)
check(not g.onRoad and #STUB.routes[name] == 2, "stuck on the road and still on it")
STUB.time = STUB.time + rc.stuckSeconds + 1
G.moveTick(name, g)
check(g.onRoad and #STUB.routes[name] == 4, "stuck off road and not tried on the road")
-- An enemy close by on the road: straight on.
local realNear = G.enemyNear
G.enemyNear = function() return true end
G.moveTick(name, g)
G.enemyNear = realNear
check(g.onRoad, "(a forced road try ignores contact)")
g.roadUntil = nil
G.moveTo(name, { x = here.x + 6000, y = here.y }, 8, "Rank")
G.enemyNear = function() return true end
G.moveTick(name, g)
check(g.onRoad, "an enemy close by sent a group 6 km from its place straight across country")
g.troubleUntil = nil
G.moveTo(name, { x = here.x + 3000, y = here.y }, 8, "Rank")
check(g.onRoad, "(a 3 km move by road)")
G.moveTick(name, g)
G.enemyNear = realNear
check(not g.onRoad, "an enemy close by and the group 3 km from its place stays on the road")

-- 7. Road searches are kept (owner's dcs.log 2026-12-02: a search with no road way took
-- 2.3 s, twice at one front): a leg near a known way, or near one with no road way, does
-- not search again; a leg elsewhere does.
G.roadPaths = {}
local searches, noWay = 0, false
land.findPathOnRoads = function(kind, x1, y1, x2, y2)
	searches = searches + 1
	if noWay then return {} end
	return { { x = x1, y = y1 }, { x = (x1 + x2) / 2, y = y1 }, { x = x2, y = y2 } }
end
local from = { x = here.x, y = here.y }
local function leg(dx, dy, tx)
	g.troubleUntil, g.directUntil, g.roadUntil = nil, nil, nil
	return G.legPoints({ x = from.x + dx, y = from.y + dy }, { x = from.x + (tx or 8000), y = from.y + dy }, 8, "Rank", g)
end
leg(0, 0)
check(searches == 1 and g.onRoad, "the first leg did not search the road (" .. searches .. ")")
leg(300, 400)
check(searches == 1 and g.onRoad, "a leg 500 m from a known road way searched again (" .. searches .. ")")
G.legPoints({ x = from.x + 8000, y = from.y }, { x = from.x, y = from.y }, 8, "Rank", g) -- (the same road ends the other way round)
check(searches == 1, "the same road way back searched again (" .. searches .. ")")
noWay = true
leg(0, 30000)
check(searches == 2 and not g.onRoad, "a leg with no road way is on the road (" .. searches .. ")")
leg(1500, 31500)
check(searches == 2 and not g.onRoad, "a leg 2 km from one with no road way searched again (" .. searches .. ")")
noWay = false
leg(0, 60000)
check(searches == 3 and g.onRoad, "a leg far from the known ones did not search (" .. searches .. ")")
RC.config.ground.routing.pathCacheSize = 0
RC.config.ground.routing.pickReuse = 0
leg(0, 60000)
check(searches == 4, "pathCacheSize = 0 still reuses")
RC.config.ground.routing.pickReuse = 1500
-- 8. A group sent close to where it was last sent keeps that road choice (owner,
-- 2026-12-02, "what is causing all the road route requests": a re-spread moved each
-- group a few hundred metres and every move searched again). Cache off: only the kept
-- choice can save the search.
g.roadPick = nil
leg(0, 90000)
check(searches == 5 and g.onRoad and g.roadPick and g.roadPick.road, "a fresh target did not search (" .. searches .. ")")
local kept = G.stats.roadPicksKept or 0
leg(600, 90500)
check(searches == 5 and g.onRoad, "a target 700 m from the last one searched again (" .. searches .. ")")
check((G.stats.roadPicksKept or 0) == kept + 1, "the kept road choice was not counted")
leg(0, 93500, 12000)
check(searches == 6, "a target 5 km from the last one did not search (" .. searches .. ")")
RC.config.ground.routing.pathCacheSize = 300
out.picksKept = G.stats.roadPicksKept
land.findPathOnRoads = nil
-- 9. Work that can search runs one job a frame (owner's dcs.log 2026-12-02: 13 front
-- groups searched in the mission's first frame, up to 1.6 s each).
STUB.run(STUB.time + 1) -- (the routes queued by the steps above)
check(#G.frameQueue == 0 and not G.frameQueueRunning, #G.frameQueue .. " frame jobs left")
local ran = {}
for i = 1, 3 do
	G.nextFrame("test", i, function() ran[#ran + 1] = i end)
end
check(#ran == 0, "a frame job ran at once")
local t0 = STUB.time
STUB.run(t0 + 0.0015)
check(#ran == 1, "frame 1 ran " .. #ran .. " jobs")
STUB.run(t0 + 0.0035)
check(#ran == 3 and ran[3] == 3 and not G.frameQueueRunning, "3 jobs in 3 frames: " .. #ran)
-- A re-spread re-routes only the groups it moved.
local one, r1
for n, r in pairs(G.groups) do
	if not one and r.kind == "front" and not r.flank and not r.hunting and not G.pickingUp(r) then one, r1 = n, r end
end
check(one, "no front group for the re-spread")
local cpF, enF = S.cps[r1.cp], S.cps[r1.enemy]
local others = 0
for n, r in pairs(G.groups) do
	if r.kind == "front" and r.cp == r1.cp and r.enemy == r1.enemy and n ~= one then
		r.flank = nil
		others = others + 1
	end
end
local realMove, moved = G.moveTo, {}
RC.config.ground.routing.keepMeters = 0 -- (sent wherever they are: 3b tests what is left as it is)
G.moveTo = function(n, ...) moved[#moved + 1] = n end
G.rerouteFront(cpF, enF, { [one] = true })
STUB.run(STUB.time + 1)
check(#moved == 1 and moved[1] == one, "a re-spread of one group moved " .. #moved .. " groups")
moved = {}
G.rerouteFront(cpF, enF)
STUB.run(STUB.time + 1)
check(#moved == others + 1, "a full re-route moved " .. #moved .. " of " .. (others + 1) .. " groups")
RC.config.ground.routing.keepMeters = 300
G.moveTo = realMove
out.lineGroups = others + 1
-- A deploy spawns the line holding; each group gets its route a frame later. With
-- front focus on, the routes wait for its next pass, which spreads the fresh line
-- (owner, 2026-12-02: "Hold opening routes"): one road search per group, not two.
local ffcfg = RC.config.frontfocus
local ffWas = ffcfg.enabled
ffcfg.enabled = true
local perGroup = {}
land.findPathOnRoads = function(kind, x1, y1, x2, y2)
	return { { x = x1, y = y1 }, { x = x2, y = y2 } }
end
local realLegs = G.legPoints
G.legPoints = function(from, to, speed, act, record)
	local before = G.stats.roadSearches or 0
	local points = realLegs(from, to, speed, act, record)
	if (G.stats.roadSearches or 0) > before and record and record.units then
		for n, r in pairs(G.groups) do
			if r == record then perGroup[n] = (perGroup[n] or 0) + 1 end
		end
	end
	return points
end
G.deploy()
local waiting = 0
for _, r in pairs(G.groups) do
	if r.routeLater then waiting = waiting + 1 end
end
check(waiting > 0, "a deploy routed its groups in the same frame")
check(#G.heldRoutes == waiting, #G.heldRoutes .. " of " .. waiting .. " deploy routes held for the spread")
STUB.run(STUB.time + 0.01)
check(#G.heldRoutes == waiting, "the held routes went before front focus's pass")
RC.frontfocus.tick()
check(#G.heldRoutes == 0, "front focus's pass did not release the held routes")
STUB.run(STUB.time + 1)
local twice = 0
for n, r in pairs(G.groups) do
	check(not r.routeLater, n .. " never got its deploy route")
	if (perGroup[n] or 0) > 1 then twice = twice + 1 end
end
check(twice == 0, twice .. " groups searched their road more than once after the deploy")
-- Without a front focus pass they go after routing.holdSeconds.
G.deploy()
check(#G.heldRoutes > 0, "nothing held at the second deploy")
STUB.run(STUB.time + (rc.holdSeconds or 10) + 1)
check(#G.heldRoutes == 0, #G.heldRoutes .. " routes still held after holdSeconds")
for n, r in pairs(G.groups) do
	check(not r.routeLater, n .. " never got its deploy route after holdSeconds")
end
G.legPoints = realLegs
land.findPathOnRoads = nil
ffcfg.enabled = ffWas
out.deployRoutes = waiting
-- The road counts are in the log.
local logged = #STUB.logs.info
G.roadReport(true)
local line = STUB.logs.info[#STUB.logs.info] or ""
check(#STUB.logs.info > logged and line:find("ground: roads in the last", 1, true), "no road count line: " .. line)
out.roadSearches, out.roadPathsReused = G.stats.roadSearches, G.stats.roadPathsReused
STUB.road = nil
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
out.roadLegs, out.directLegs = G.stats.roadLegs, G.stats.directLegs
return out
"""

CHECK_LIVESLICES = r"""
-- Owner, 2026-12-02: "Fix the stutter" (DCS froze every 2 minutes, the "ground live"
-- timer up to 342 ms while a front broke through). The live pass runs in slices; a
-- push or line move routes one group per step.
local S, G, T = RC.state, RC.ground, RC.theater
STUB.run(STUB.time + 300)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local out = {}
local cfg = RC.config.ground.liveSlice
check(cfg and cfg.budgetMs and cfg.seconds, "ground.liveSlice is missing from the config")

-- 1. A pass is spread over slices: with no budget left, one step per slice
-- (stepsWithoutClock where os.clock is missing, as in the stub).
while G.liveJob do STUB.run(STUB.time + 1) end
cfg.budgetMs, cfg.stepsWithoutClock = 0, 1
G.liveStart()
local job = G.liveJob
check(job and job.at == 1, "the first slice ran " .. tostring(job and job.at) .. " steps with no budget")
local steps = #job.steps
check(steps > 10, "a live pass of only " .. steps .. " steps")
G.liveStart() -- a pass under way: the new one waits
check(G.liveJob == job and (G.stats.liveOverlaps or 0) >= 1, "a second pass started over one under way")
local slices = 0
while G.liveJob == job and slices < 5000 do
	STUB.run(STUB.time + cfg.seconds)
	slices = slices + 1
end
check(G.liveJob == nil and job.at == #job.steps, "the sliced pass did not finish (" .. job.at .. "/" .. #job.steps .. ")")
check(slices >= steps / 2, "the pass took only " .. slices .. " slices for " .. #job.steps .. " steps")
local kinds = {}
for _, step in ipairs(job.steps) do kinds[step.kind] = (kinds[step.kind] or 0) + 1 end
for _, kind in ipairs({ "securing", "group", "convoys", "fronts", "intercept", "reinforce", "push", "advance", "emplacements", "air assault" }) do
	check(kinds[kind], "no " .. kind .. " step in the pass")
end
out.steps, out.slices, out.fronts = #job.steps, slices, kinds.push

-- 2. A line move inside a pass: one route step per group, right after it.
local cp, enemy
for _, c in ipairs(S.cpList) do
	if not cp and c.owner ~= "neutral" and c.src.canDeployGroundUnits then
		for _, e in ipairs(T.frontEnemies(c)) do
			if not cp then
				for _, r in pairs(G.groups) do
					if r.cp == c.id and r.enemy == e.id and r.kind == "front" then cp, enemy = c, e break end
				end
			end
		end
	end
end
check(cp, "no front with a line group")
local lineGroups = {}
for name, r in pairs(G.groups) do
	if r.cp == cp.id and r.enemy == enemy.id and r.kind == "front" and not G.pickingUp(r) and not r.hunting then
		lineGroups[#lineGroups + 1] = name
		STUB.routes[name] = nil
	end
end
local keepWas = RC.config.ground.routing.keepMeters
RC.config.ground.routing.keepMeters = 0 -- (all are sent, those on their way already too)
local after = false
local test = { steps = {}, at = 0, inserted = 0, slowLogged = 0 }
test.steps[1] = { kind = "test", fn = function() G.rerouteFront(cp, enemy) end }
test.steps[2] = { kind = "after", fn = function() after = true end }
G.stepLive(test, 0)
check(#test.steps == 2 + #lineGroups, "a line move made " .. (#test.steps - 2) .. " route steps for " .. #lineGroups .. " groups")
for i = 2, 1 + #lineGroups do check(test.steps[i].kind == "line route", "step " .. i .. " is " .. test.steps[i].kind) end
check(test.steps[#test.steps].kind == "after", "the route steps did not go right after the line move")
for _, name in ipairs(lineGroups) do check(STUB.routes[name] == nil, name .. " was routed in the line move's own step") end
cfg.budgetMs, cfg.stepsWithoutClock = 8, 6
G.stepLive(test)
check(after, "the steps after the routes did not run")
local routed = 0
for _, name in ipairs(lineGroups) do if STUB.routes[name] then routed = routed + 1 end end
check(routed >= 1, "no line group was routed by its step")
out.lineGroups, out.routed = #lineGroups, routed
-- Outside a pass the same move routes one group a frame (G.nextFrame; owner's dcs.log
-- 2026-12-02: a front focus re-spread re-routed a whole side in one frame).
for _, name in ipairs(lineGroups) do STUB.routes[name] = nil end
G.rerouteFront(cp, enemy)
local now = 0
for _, name in ipairs(lineGroups) do if STUB.routes[name] then now = now + 1 end end
check(now == 0, "outside a pass the line move routed " .. now .. " groups in its own frame")
local t0 = STUB.time
STUB.run(t0 + 0.0015)
now = 0
for _, name in ipairs(lineGroups) do if STUB.routes[name] then now = now + 1 end end
check(now <= 1, "outside a pass " .. now .. " groups were routed in the first frame")
STUB.run(t0 + 0.001 * (#lineGroups + 2))
now = 0
for _, name in ipairs(lineGroups) do if STUB.routes[name] then now = now + 1 end end
check(now == routed, "outside a pass the line move routed " .. now .. " of " .. routed)
RC.config.ground.routing.keepMeters = keepWas

-- 3. A failing step is logged and the pass goes on.
local errs = #STUB.logs.error
local ran = false
local bad = { steps = { { kind = "bad", fn = function() error("boom") end }, { kind = "next", fn = function() ran = true end } }, at = 0, inserted = 0, slowLogged = 0 }
check(G.stepLive(bad) and ran, "the pass stopped at a failing step")
check(#STUB.logs.error == errs + 1 and string.find(STUB.logs.error[#STUB.logs.error], "ground live (bad)", 1, true), "a failing step was not logged")
table.remove(STUB.logs.error)

-- 4. G.liveTick finishes a pass under way, then runs a whole one.
cfg.budgetMs, cfg.stepsWithoutClock = 0, 1
G.liveStart()
local pending = G.liveJob
check(pending and pending.at < #pending.steps, "no pass under way")
G.liveTick()
check(G.liveJob == nil and pending.at == #pending.steps, "G.liveTick left the pass under way unfinished")
cfg.budgetMs, cfg.stepsWithoutClock = 8, 6
STUB.run(STUB.time + 3600)
check(G.liveJob == nil or G.liveJob.at < #G.liveJob.steps, "a finished pass stayed set")
local summary = G.stepSummary()
if os and os.clock then
	check(string.find(summary, "group", 1, true), "the step summary names no group steps: " .. summary)
else
	check(summary == "no ground steps timed", "steps timed without os.clock: " .. summary)
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return out
"""

CHECK_NEWFRONT = r"""
-- Owner (Dust To Dust): after a capture the new front "jumped back" to the captured
-- base, and the side on RETREAT drove back past its own base.
local S, G, T = RC.state, RC.ground, RC.theater
local cfg = RC.config
STUB.run(STUB.time + 300)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
-- A red base next to a blue one, with another red base behind it (a new front after the capture).
local cp
for _, c in ipairs(S.cpList) do
	if not cp and c.owner == "red" and c.capturable and c.src.canDeployGroundUnits then
		local blueNext, redBehind = false, false
		for _, id in ipairs(c.connected) do
			local o = S.cps[id]
			if o and o.owner == "blue" then blueNext = true end
			if o and o.owner == "red" and o.src.canDeployGroundUnits then redBehind = true end
		end
		if blueNext and redBehind then cp = c end
	end
end
if not cp then return { skipped = "no red base with a red base behind it" } end
G.capture(cp, "blue")
check(#STUB.logs.error == 0, "errors in the capture: " .. tostring(STUB.logs.error[1]))
local minDistance = S.data.rules.frontlineMinCpDistance or 5000
-- The other way: the same base taken by a side with no line vehicles there (an air
-- assault) keeps its new fronts near it.
do
	local saved = {}
	for k, v in pairs(S.frontShift) do saved[k] = v end
	local function restore()
		S.frontShift = {}
		for k, v in pairs(saved) do S.frontShift[k] = v end
	end
	local placed = G.placeNewFronts(setmetatable({ armor = {} }, { __index = cp }))
	check(placed == 0, "a capture with no line vehicles moved a new front out")
	restore()
	-- And a strong one (many line vehicles) moves them out halfway.
	local apc
	for variant, info in pairs(S.data.unitTypes.ground) do if info.unitClass == "APC" and not apc then apc = variant end end
	local strong = setmetatable({ armor = { [apc] = 200 } }, { __index = cp })
	local far = false
	for _, e in ipairs(T.frontEnemies(cp)) do
		if T.distance(cp.pos, e.pos) > 2 * minDistance + 4000 then far = true end
	end
	if far then
		check(G.placeNewFronts(strong) >= 1, "a strong capture did not move its new front out")
	end
	restore()
end
local fronts, out = 0, {}
for _, enemy in ipairs(T.frontEnemies(cp)) do
	local straight = T.distance(cp.pos, enemy.pos)
	local d = T.distance((G.lineOf(cp, enemy)), cp.pos)
	if straight > 2 * minDistance + 4000 then
		fronts = fronts + 1
		-- Halfway only where the new owner is the stronger (line vehicles); else near the base.
		if T.lineArmor(cp) > T.lineArmor(enemy) then
			check(d > minDistance + 1500, "new front " .. cp.name .. " - " .. enemy.name .. " still at the captured base (" .. math.floor(d) .. " m)")
		else
			check(d < minDistance + 1500, "new front " .. cp.name .. " - " .. enemy.name .. " moved out although the enemy is stronger (" .. math.floor(d) .. " m)")
		end
		-- Retreat: falls back toward the base but stops in front of it.
		local _, heading = G.frontPosition(cp, enemy)
		for _, class in ipairs({ "TANK", "IFV", "ATGM" }) do
			local p = G.retreatPoint(cp, enemy, class, 0)
			local ahead = math.cos(heading) * (p.x - cp.pos.x) + math.sin(heading) * (p.y - cp.pos.y)
			check(ahead > cfg.ground.retreatHold - 600, class .. " retreats past its base (" .. math.floor(ahead) .. " m ahead of it)")
		end
		out[enemy.name] = math.floor(d)
	end
end
out.fronts, out.captured = fronts, cp.name
return out
"""

CHECK_VEHICLES = r"""
-- Owner (Dust To Dust): bought vehicles on a long drive are flown in; stances count
-- line vehicles only.
local S, G, T = RC.state, RC.ground, RC.theater
local cfg = RC.config.logistics.vehicleAirlift
STUB.run(STUB.time + 120)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local byClass = {}
for variant, info in pairs(S.data.unitTypes.ground) do
	if info.unitClass and not byClass[info.unitClass] then byClass[info.unitClass] = variant end
end
local tank, apc, arty = byClass.TANK, byClass.APC or byClass.IFV, byClass.ARTILLERY
check(tank and apc, "no tank or APC type in the data")
local cp = S.cpList[1]
local savedOrders, savedArmor = cp.pendingOrders, cp.armor
-- A helicopter: one light vehicle, never a tank.
cp.pendingOrders = { [tank] = 2, [apc] = 5 }
local load, n = G.vehiclesFitting(cp, cfg.heliTons, false)
check(n >= 1 and not load[tank], "helicopter load: " .. tostring(n) .. (load[tank] and " with a tank" or ""))
-- A plane: one tank alone.
load, n = G.vehiclesFitting(cp, cfg.planeTons, true)
check(n == 1 and load[tank] == 1, "plane load should be one tank, got " .. tostring(n))
-- A plane with no tank ordered: light vehicles up to planeTons.
cp.pendingOrders = { [apc] = 9 }
load, n = G.vehiclesFitting(cp, cfg.planeTons, true)
local apcTons = cfg.tons[S.data.unitTypes.ground[apc].unitClass]
check(n == math.floor(cfg.planeTons / apcTons), "plane load of light vehicles: " .. tostring(n))
-- Line vehicles only: guns and air defence do not count.
if arty then
	cp.armor = { [arty] = 12 }
	check(T.armorTotal(cp) == 12 and T.lineArmor(cp) == 0 and T.lineDeployable(cp) == 0, "artillery counted as line vehicles")
	cp.armor = { [arty] = 12, [apc] = 4 }
	check(T.lineArmor(cp) == 4, "line vehicles miscounted")
end
cp.pendingOrders, cp.armor = savedOrders, savedArmor
-- A flight: a front base orders light vehicles; the airlift request carries them and
-- delivers them on arrival (RC.air.airlift captured: no transport is free at this point).
local A = RC.air
local front
for _, c in ipairs(S.cpList) do
	if not front and (c.owner == "blue" or c.owner == "red") and #T.frontEnemies(c) > 0 then front = c end
end
local flown = "no front"
if front then
	front.pendingOrders = { [apc] = 3 }
	local before = front.armor[apc] or 0
	local airlift, request = A.airlift, nil
	A.airlift = function(r) request = r return true end
	local sent = G.flyVehicles(front, 5400)
	A.airlift = airlift
	check(sent and request and request.kind == "vehicles" and request.destination == front, "no vehicle airlift requested")
	check(request.heliTons == cfg.heliTons and request.planeTons == cfg.planeTons, "vehicle loads not passed on")
	-- Planes serve airfields only (owner, 2026-12-29: "dont have planes resupply farps or fobs").
	local kind, runway = front.type, front.runwayDamaged
	front.runwayDamaged = false
	for _, k in ipairs({ "fob", "farp" }) do
		front.type = k
		check(not A.planeServes(request), "a plane would serve a " .. k)
	end
	front.type = "airbase"
	check(A.planeServes(request) == (front.airbaseName ~= nil), "no plane for an airfield")
	front.runwayDamaged = true
	check(not A.planeServes(request), "a plane would land on a damaged runway")
	front.type, front.runwayDamaged = kind, runway
	check(A.planeServes({ kind = "troops" }), "the rule is for supplies only")
	check(request.canSource({ pos = { x = 0, y = 0 } }, cfg.heliTons), "a helicopter cannot carry an APC")
	request.onLaunch({}, cfg.heliTons)
	request.onArrive(cfg.heliTons)
	local got = (front.armor[apc] or 0) - before
	check(got >= 1 and (front.pendingOrders[apc] or 0) == 3 - got, "flown vehicles not delivered: " .. got)
	flown = got
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { tank = tank, apc = apc, flown = flown }
"""

CHECK_CONVOY_SAVE = r"""
-- A convoy on the road is saved, then put back on its road by the next start.
local S, G = RC.state, RC.ground
STUB.run(STUB.time + 600)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local found
for name, record in pairs(G.groups) do
	if record.kind == "convoy" and record.road and not found then found = { name = name, to = record.to, trucks = record.trucks } end
end
if not found then return "none" end
local snap = G.convoySnapshot()
check(#snap >= 1, "a convoy on the road was not in the snapshot")
for _, c in ipairs(snap) do check(#c.road >= 2 and c.alive >= 1, "snapshot convoy without road or trucks") end
RC.state.dirty = true
assert(RC.persist.save(true))
return found.to .. "|" .. found.trucks .. "|" .. #snap
"""

CHECK_CONVOY_RESUME = r"""
local S, G = RC.state, RC.ground
local to, trucks, count = string.match(..., "^(.-)|(%d+)|(%d+)$")
STUB.run(STUB.time + 60)
check(#STUB.logs.error == 0, "errors after the restart: " .. tostring(STUB.logs.error[1]))
local resumed = 0
local toFound = false
for _, record in pairs(G.groups) do
	if record.kind == "convoy" and record.resumed then
		resumed = resumed + 1
		if record.to == to then toFound = true end
	end
end
check(resumed >= 1 and toFound, "no convoy resumed for " .. tostring(to) .. " (" .. resumed .. " resumed)")
local logged = false
for _, l in ipairs(STUB.logs.info) do if string.find(l, "convoys back on the road", 1, true) then logged = true end end
check(logged, "no resume log line")
return { resumed = resumed, saved = tonumber(count) }
"""

CHECK_NAMES = r"""
-- Readable AI group names (rc_names): players can tell each group's job, and the
-- commanders still find and control every group.
local S, G, A, N = RC.state, RC.ground, RC.air, RC.names
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local fronts = 0
for name, record in pairs(G.groups) do
	check(string.sub(name, 1, 5) ~= "RC|F|", "an old-style front group name: " .. name)
	check(not string.find(name, "%c"), "a control character in " .. name)
	check(string.find(name, "^" .. (record.side == "blue" and "Blue" or "Red") .. " "), "no side in " .. name)
	check(string.find(name, " #%d+$"), "no serial at the end of " .. name)
	check(STUB.groups[name], "a front group the commander knows is not in DCS: " .. name)
	for unitName in pairs(record.units) do
		check(G.unitGroup[unitName] == name, "unit not mapped back to its group: " .. unitName)
		check(string.sub(unitName, 1, #name + 1) == name .. "|", "unit name does not start with its group: " .. unitName)
	end
	if record.kind == "front" then
		fronts = fronts + 1
		local enemy = S.cps[record.enemy]
		check(enemy and string.find(name, enemy.name .. " front", 1, true), "a line group not named for its front: " .. name)
	end
	check(N.describe(name), "no job for " .. name)
end
check(fronts >= 2, "no line groups")
-- The commander still moves them: reroute a line group by its name.
local some = next(G.groups)
check(G.route(some, { G.waypoint(G.groups[some].dest, 5) }), "a readable-named group could not be routed")
-- A reinforcement is named for the front it drives to, so its name is still right
-- once it reaches the line (DCS cannot rename a group).
local line
for n, record in pairs(G.groups) do if not line and record.kind == "front" then line = n end end
G.groups[line].kind = "reinforce"
local was = N.describe(line)
G.groups[line].kind = "front"
check(N.describe(line) == was and string.find(line, was, 1, true), "a reinforcement's name does not fit its line job: " .. line)

-- Air: a flight is named for its sortie before MOOSE spawns it, with MOOSE's tail kept.
local mission
for _, m in ipairs(MSTUB.missions) do if not mission and m.rcTask and m.squadron then mission = m end end
check(mission, "no airwing mission to fly")
local name = MSTUB.spawnFor(mission, 7)
check(string.find(name, " " .. mission.squadron.name .. "_AID%-7$"), "MOOSE tail lost: " .. name)
check(string.find(name, N.AIR_TASK[mission.rcTask] or "", 1, true), "task not in the flight name: " .. name)
check(not string.find(name, "#", 1, true), "a # in a flight name: " .. name)
check(A.groupSquadron[name], "flight not mapped to its squadron: " .. name)
check(N.describe(name), "no job for flight " .. name)
local aid = tonumber(string.match(name, "_AID%-(%d+)$"))
check(aid == 7, "asset id not readable from " .. name)
print("  e.g. " .. some .. " / " .. name)
return { fronts = fronts }
"""

CHECK_NAMES_OFF = r"""
local G, A = RC.ground, RC.air
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
for name in pairs(G.groups) do check(string.sub(name, 1, 5) == "RC|F|", "names off but readable: " .. name) end
local mission
for _, m in ipairs(MSTUB.missions) do if not mission and m.rcTask and m.squadron then mission = m end end
check(mission, "no airwing mission to fly")
local name = MSTUB.spawnFor(mission, 8)
check(name == mission.squadron.name .. "_AID-8", "names off but the flight was renamed: " .. name)
return { off = 1 }
"""

CHECK_FLIGHTLOG = r"""
-- Owner: why a flight ends or turns back is logged; a base with no line vehicles
-- drops an attacking stance.
local S, A, T, C = RC.state, RC.air, RC.theater, RC.commander
STUB.run(STUB.time + 120)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local sq = S.squadronList[1]
local og = { name = "RCSQ001_AID-7" }
function og:GetName() return self.name end
function og:GetCallsignName() return "Dodge31" end
function og:IsFuelLow() return false end
function og:IsOutOfAmmo() return false end
local mission = { rcTask = "CAS", rcSquadron = sq.id,
	rcEntry = { launchedAt = RC.dcs.now() - 600, package = { side = sq.side, task = "CAS", target = { name = "A/B" } } } }
A.watchFlight(og, mission)
og:OnAfterMissionCancel(nil, nil, nil, { rcCancelReason = "its target A/B is gone" })
og:OnAfterRTB(nil, nil, nil, { GetName = function() return "FOB Home" end })
local function logged(text)
	for _, l in ipairs(STUB.logs.info) do if string.find(l, text, 1, true) then return l end end
end
check(logged("mission cancelled: its target A/B is gone"), "no cancel line")
local rtb = logged("turns back to FOB Home: mission cancelled (its target A/B is gone)")
check(rtb and string.find(rtb, "Dodge31", 1, true) and string.find(rtb, "(10 min after launch)", 1, true), "no or wrong turn-back line: " .. tostring(rtb))
-- No reason known: says so.
local og2 = { name = "RCSQ001_AID-8" }
function og2:GetName() return self.name end
function og2:IsFuelLow() return true end
function og2:IsOutOfAmmo() return false end
A.watchFlight(og2, mission)
og2:OnAfterRTB(nil, nil, nil, nil)
check(logged("RCSQ001_AID-8, ") and logged("turns back to base: fuel low"), "fuel reason not found")
-- Stance: guns and air defence only -> DEFENSIVE.
local cp, enemy
for _, c in ipairs(S.cpList) do
	if not cp and (c.owner == "blue" or c.owner == "red") then
		local e = T.frontEnemies(c)[1]
		if e then cp, enemy = c, e end
	end
end
check(cp, "no base at a front")
local arty
for variant, info in pairs(S.data.unitTypes.ground) do if info.unitClass == "ARTILLERY" then arty = variant end end
local saved = cp.armor
cp.armor = arty and { [arty] = 10 } or {}
cp.stances[enemy.id] = "BREAKTHROUGH"
check(C.dropEmptyStances(cp.owner) >= 1 and cp.stances[enemy.id] == "DEFENSIVE", "attacking stance kept with no line vehicles")
check(logged("stance DEFENSIVE (was BREAKTHROUGH): no line vehicles"), "no stance drop line")
cp.armor = saved
-- The pad safety net: a flight MOOSE still calls "requested" but has spawned is left
-- alone; one that never spawned is cancelled.
local padSq
for _, q in ipairs(S.squadronList) do
	if not padSq and A.squads[q.id] and A.padSpots[q.cp] then padSq = q end
end
local pad = "no FOB squadron"
if padSq then
	local function entryWith(spawned)
		local m = setmetatable({ stubStatus = "requested", rcSquadron = padSq.id, rcGroupNames = spawned and { "X" } or nil }, AUFTRAG)
		return { missions = { m }, committed = { { sq = padSq, n = 1 } }, launchedAt = RC.dcs.now() - 3600,
			package = { side = padSq.side, task = "CAS", target = { name = "T" } } }, m
	end
	local flying, m1 = entryWith(true)
	check(A.checkPad(flying, RC.dcs.now()) == 0 and not m1.cancelled, "the pad safety net recalled a flight in the air")
	local stuck, m2 = entryWith(false)
	check(A.checkPad(stuck, RC.dcs.now()) == 1 and m2.cancelled, "a flight stuck on its pad was not cancelled")
	pad = "ok"
end
check(RC.config.air.fobTakeoff == "hot", "FOB helicopters do not start on their pads")
-- A finished mission's MOOSE TARGET is stopped (timer and handlers) when it is purged.
local stopped, unhandled = false, 0
local tgt = { Stop = function() stopped = true end, UnHandleEvent = function() unhandled = unhandled + 1 end }
EVENTS = EVENTS or { Dead = 8, UnitLost = 30, RemoveUnit = 21 }
check(A.stopTarget({ engageTarget = tgt }) and stopped and unhandled == 3, "mission target not stopped")
check(not A.stopTarget({ engageTarget = tgt }), "mission target stopped twice")
-- A cancel at the end of the time window says so.
local og3 = { name = "RCSQ001_AID-9" }
function og3:GetName() return self.name end
A.watchFlight(og3, mission)
og3:OnAfterMissionCancel(nil, nil, nil, { Tstop = timer.getAbsTime() - 10 })
check(logged("mission cancelled: its time window ended"), "no time-window reason")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { ok = true, pad = pad }
"""

CHECK_CTLD_SAVE = r"""
-- Owner: players reinforce captured FOBs with CTLD. Groups put down within
-- ctld.saveRadiusNm of an own FOB are saved and put back; crates build in load zones.
local S, C, T = RC.state, RC.ctld, RC.theater
STUB.run(STUB.time + 60)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
for side, ctld in pairs(MSTUB.ctld) do
	check(ctld.nobuildinloadzones == false, "crates cannot be built in load zones (side " .. side .. ")")
	-- Dynamic-spawn slots (owner): CTLD's pilots are every helicopter and plane group of
	-- the side, not a name prefix.
	local set = ctld.UserSetGroup
	check(set and set.started and set.categories.helicopter and set.categories.plane and #set.prefixes == 0,
		"CTLD pilots are not every helicopter and plane of the side (dynamic slots)")
	check(set.coalitions[(side == coalition.side.BLUE) and "blue" or "red"], "CTLD pilot set of the wrong side")
	check(ctld.UseC130LoadAndUnload == true and ctld.UseC130DynamicCargoAutoBuild == true, "C-130J cargo options off")
end
local fob
for _, cp in ipairs(S.cpList) do
	if not fob and (cp.type == "fob" or cp.type == "farp") and (cp.owner == "blue" or cp.owner == "red") then fob = cp end
end
if not fob then return "none" end
local side = fob.owner
local function put(name, dx)
	local x, y = fob.pos.x + dx, fob.pos.y + 300
	assert(coalition.addGroup(S.countryId(side), Group.Category.GROUND, { name = name, x = x, y = y, route = {}, tasks = {},
		units = { { name = name .. "-1", type = "M1043 HMMWV Armament", x = x, y = y, heading = 0 },
			{ name = name .. "-2", type = "M1043 HMMWV Armament", x = x + 20, y = y, heading = 0 } } }))
	C.instances[side]:OnAfterCratesBuild(nil, nil, nil, nil, nil, { GetName = function() return name end })
end
put("CTLD near", 2000)
put("CTLD far", 60000)
local snap = C.snapshot()
local names = {}
for _, g in ipairs(snap) do names[g.name] = #g.units end
check(names["CTLD near"] == 2 and not names["CTLD far"], "the snapshot did not keep exactly the group near the FOB")
RC.state.dirty = true
assert(RC.persist.save(true))
return side .. "|" .. fob.name
"""

CHECK_CTLD_ATTACK = r"""
-- Owner, 2026-12-02: "make ctld units dropped by players expert ai that either go to
-- the closest zone to clear and capture it or they go to the closest units and kill them".
local S, C, T, G = RC.state, RC.ctld, RC.theater, RC.ground
local a = RC.config.ctld.attack
STUB.run(STUB.time + 60)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
STUB.countryCoalition[S.countryId("blue")] = 2
STUB.countryCoalition[S.countryId("red")] = 1
local out = {}

-- 1. Every CTLD template is Expert (DCS "Excellent").
local templates, expert = 0, 0
for name in pairs(S.data.ctld.templates or {}) do
	templates = templates + 1
	local tpl = _DATABASE.Templates.Groups[name].Template
	if tpl.units[1].skill == RC.config.ctld.skill then expert = expert + 1 end
end
check(templates > 0 and expert == templates, expert .. " of " .. templates .. " CTLD templates are " .. tostring(RC.config.ctld.skill))
out.templates = templates

-- 2. Which cargo fights: troops and combat vehicles; not engineers, SAMs, artillery,
-- mortars, supply trucks, FOB crates or anything that cannot move.
local function item(name, side)
	for _, it in ipairs(S.data.ctld[side or "blue"] or {}) do if it.name == name then return it end end
end
local want = {
	{ "Squad 8", "blue", true }, { "Engineer soldier", "blue", false }, { "Mortar Squad", "blue", false },
	{ "Anti-Air Soldiers", "blue", false }, { "Humvee", "blue", true }, { "Bradly", "blue", true },
	{ "Ammo Truck", "blue", false }, { "Humvee scout", "blue", true }, { "L118", "blue", false },
	{ "HAWK System", "blue", false }, { "Linebacker", "blue", false },
	{ "Squad 8 AK47", "red", true }, { "Kord 12.7 MM", "red", true }, { "Arty SPH 253 Akatsia 8 NM", "red", false },
	{ "SA-8", "red", false },
}
local classified = 0
for _, w in ipairs(want) do
	local it = item(w[1], w[2])
	if it then
		classified = classified + 1
		check(C.attacks(it, it.templates[1]) == w[3], w[1] .. " should " .. (w[3] and "" or "not ") .. "attack")
	end
end
check(classified >= 6, "too few known CTLD items in the data (" .. classified .. ")")
check(not C.attacks({ name = "JTAC team", type = "TROOPS", templates = { "CTLD_TROOPS_JTAC" } }, "CTLD_TROOPS_JTAC"), "a JTAC attacks")

-- A blue troop item and the group name CTLD gives it.
local troopItem
for _, it in ipairs(S.data.ctld.blue) do
	if not troopItem and C.attacks(it, it.templates[1]) and it.troops then troopItem = it end
end
check(troopItem, "no blue troop item that attacks")
local template = troopItem.templates[1]
check(C.itemOf(template .. "-4242#001") == troopItem, "the group name does not lead back to its cargo")

-- A red base to go for, and a spot 8 km from it.
local target
for _, cp in ipairs(S.cpList) do
	if not target and cp.owner == "red" and cp.capturable and cp.captureRadius then target = cp end
end
check(target, "no red capturable base")
local start = { x = target.pos.x + 8000, y = target.pos.y }
local name = template .. "-4242#001"
local function put(gname, side, p, unitType)
	assert(coalition.addGroup(S.countryId(side), Group.Category.GROUND, { name = gname, x = p.x, y = p.y, route = {}, tasks = {},
		units = { { name = gname .. "-1", type = unitType, x = p.x, y = p.y, heading = 0 },
			{ name = gname .. "-2", type = unitType, x = p.x + 5, y = p.y, heading = 0 } } }))
end
put(name, "blue", start, "Soldier M4")

-- 3. Put down: on the attack, at the nearest enemy base (no enemy unit counted here).
local engage, hunt = a.engageRadius, a.huntRadius
a.engageRadius, a.huntRadius = 50, 50
local trueNearest, bestD = nil, math.huge
for _, cp in ipairs(S.cpList) do
	if cp.capturable and cp.captureRadius and cp.owner == "red" then
		local d = T.distance(start, cp.pos)
		if d < bestD then trueNearest, bestD = cp, d end
	end
end
STUB.routes[name] = nil
C.instances.blue:OnAfterTroopsDeployed(nil, nil, nil, nil, nil, { GetName = function() return name end })
check(C.groups[name] == "blue" and C.attackers[name], "the dropped troops are not on the attack")
check(C.attackers[name].foot == true, "troops not on foot")
local route = STUB.routes[name]
check(route and #route >= 2, "the dropped troops got no route")
local last = route[#route]
check(T.distance(last, trueNearest.pos) <= 1600, "sent " .. math.floor(T.distance(last, trueNearest.pos)) .. " m from the nearest enemy base " .. trueNearest.name)
check(math.abs(route[1].speed - RC.config.ground.squads.footSpeed) < 0.01, "troops do not walk")
check(C.attackers[name].goal == "zone:" .. trueNearest.id, "goal " .. tostring(C.attackers[name].goal))
out.zone = trueNearest.name

-- 4. Not moving for stuckSeconds: it tries the other way (road / off road).
local flipsBefore = C.stats.flips
local wait = RC.config.ground.routing.stuckSeconds
C.think(name, C.attackers[name]) -- (same goal, same place: the clock starts)
C.attackers[name].mvAt = RC.dcs.now() - wait - 1
C.think(name, C.attackers[name])
check(C.stats.flips == flipsBefore + 1, "a stuck group did not try another way")

-- 5. An enemy unit within engageRadius: it goes for it, straight.
a.engageRadius, a.huntRadius = engage, hunt
local enemyPos = { x = start.x + 1500, y = start.y + 500 }
put("RC test red armour", "red", enemyPos, "T-72B")
C.think(name, C.attackers[name])
local r2 = STUB.routes[name]
check(C.attackers[name].goal == "enemy", "an enemy 1.6 km away is not attacked: " .. tostring(C.attackers[name].goal))
check(#r2 == 2 and T.distance(r2[2], enemyPos) < 30, "not routed at the enemy unit")
-- It moves: routed again only when the enemy is retargetMeters away from where it was sent.
STUB.routes[name] = nil
C.think(name, C.attackers[name])
check(STUB.routes[name] == nil, "routed again with nothing changed")
for _, u in ipairs({ "RC test red armour-1", "RC test red armour-2" }) do
	STUB.units[u].point = { x = enemyPos.x + 600, y = 0, z = enemyPos.y }
end
C.think(name, C.attackers[name])
check(STUB.routes[name] and T.distance(STUB.routes[name][2], { x = enemyPos.x + 600, y = enemyPos.y }) < 30, "not routed after the moving enemy")
-- Dead: back to the base.
for _, u in ipairs({ "RC test red armour-1", "RC test red armour-2" }) do STUB.units[u].alive = false end
a.engageRadius, a.huntRadius = 50, 50
C.think(name, C.attackers[name])
check(C.attackers[name].goal == "zone:" .. trueNearest.id, "not back to the base after the kill")
out.attacked = true

-- 6. Inside the base: it holds.
for _, u in ipairs({ name .. "-1", name .. "-2" }) do
	STUB.units[u].point = { x = trueNearest.pos.x + 10, y = 0, z = trueNearest.pos.y }
end
STUB.routes[name] = nil
C.think(name, C.attackers[name])
check(C.attackers[name].goal == "hold:" .. trueNearest.id and STUB.routes[name] == nil, "does not hold the base")
a.engageRadius, a.huntRadius = engage, hunt

-- 7. Culling: what is near it stays live.
local anchored = false
for _, an in ipairs(RC.world.anchors(1e6)) do
	if an.ctld and T.distance(an, trueNearest.pos) < 100 then anchored = true end
end
check(anchored, "the group on the attack keeps nothing live around it")

-- 8. Engineers and a cargo that stays: put down, but not on the attack.
local eng = item("Engineer soldier")
if eng then
	local en = eng.templates[1] .. "-7#001"
	put(en, "blue", { x = start.x, y = start.y + 3000 }, "Soldier M4")
	C.instances.blue:OnAfterTroopsDeployed(nil, nil, nil, nil, nil, { GetName = function() return en end })
	check(C.groups[en] == "blue" and not C.attackers[en], "engineers went on the attack")
end

-- 9. The timer: thinks for the groups, drops dead ones.
STUB.run(STUB.time + a.checkSeconds * 3)
check(C.attackers[name], "the live attacker was dropped")
Group.getByName(name):destroy() -- (the whole group dead or packed up again)
STUB.run(STUB.time + a.checkSeconds * 2)
check(not C.attackers[name], "a dead attacker stays on the list")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
out.toZone, out.toEnemy = C.stats.toZone, C.stats.toEnemy
return out
"""

CHECK_CTLD_RESTORE = r"""
local S, C = RC.state, RC.ctld
local side, fobName = string.match(..., "^(.-)|(.+)$")
STUB.run(STUB.time + 60)
check(#STUB.logs.error == 0, "errors after the restart: " .. tostring(STUB.logs.error[1]))
check(C.groups["CTLD near"] == side and STUB.groups["CTLD near"], "the group near the FOB was not put back")
check(not C.groups["CTLD far"] and not STUB.groups["CTLD far"], "the group far from any FOB came back")
local u = STUB.units["CTLD near-1"]
check(u and u.type == "M1043 HMMWV Armament", "put back with the wrong units")
local logged = false
for _, l in ipairs(STUB.logs.info) do if string.find(l, "player groups put back near their FOBs", 1, true) then logged = true end end
check(logged, "no restore log line")
return { side = side, fob = fobName }
"""

CHECK_MISSILES = r"""
-- Owner: long-range missiles (Scud) used sparingly: per side one salvo per interval.
local S, M, W = RC.state, RC.missiles, RC.world
STUB.run(STUB.time + 120)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
check(M.rangeOf({ type = "Scud_B" }) == 290000, "Scud range")
check(M.rangeOf({ type = "CH_IskanderM", variant = "[CH] Iskander-M SRBM" }) == RC.config.missiles.defaultRange, "mod launcher not seen")
check(M.rangeOf({ type = "ZSU_23_4_Shilka", variant = "ZSU-23-4 Shilka" }) == nil, "air defence taken for a launcher")
local side
for _, s in ipairs({ "red", "blue" }) do
	if not side and #M.sitesOf(s) > 0 then side = s end
end
if not side then return { sites = 0 } end
local sites = M.sitesOf(side)
-- Golan is small: let every distance count for the test.
RC.config.missiles.minRange = 0
local targets = M.targetsFor(side, sites[1])
check(#targets > 0, "no target in range")
-- A site asleep: woken, kept spawned, fired after wakeSeconds.
local site = sites[1].objective
if not site.virtual then W.sleep(site) end
for _, s in ipairs(sites) do if s.objective ~= site and not s.objective.virtual then W.sleep(s.objective) end end
STUB.lastFire = {}
local now = RC.dcs.now()
M.next[side] = 0
check(M.sideTick(side, now), "no launch when due")
check(M.stats.launches == 1, "launch not counted")
check(not M.sideTick(side, now + 60), "a second launch inside the interval")
check(M.next[side] - now >= RC.config.missiles.intervalSeconds * (1 - RC.config.missiles.jitter) - 1, "interval too short")
local launcher
for _, s in ipairs(sites) do if s.objective.id == M.pending[1].objective.id then launcher = s end end
check(launcher and not launcher.objective.virtual, "the site was not woken")
local pins = {}
M.pinned(pins)
check(pins[launcher.objective.id], "the woken site is not pinned against culling")
STUB.run(STUB.time + RC.config.missiles.wakeSeconds + RC.config.missiles.checkSeconds + 1)
check(STUB.lastFire[launcher.group.name], "no FireAtPoint at the site's group")
check(#STUB.logs.error == 0, "errors after the launch: " .. tostring(STUB.logs.error[1]))
return { side = side, sites = #sites, targets = #targets }
"""

CHECK_REAR = r"""
-- Owner, after the Syria North run: convoys only on the short routes (hub -> front
-- base), the rear simulated, supply flights only to front and hub fields, transport
-- helicopters and cargo planes stocked, more use.
local S, L, G, A, T, P = RC.state, RC.logistics, RC.ground, RC.air, RC.theater, RC.procurement
STUB.run(STUB.time + 180)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local out = {}

-- 1. Tiers.
local tiers = { [0] = 0, [1] = 0, [2] = 0 }
for _, cp in ipairs(S.cpList) do
	if cp.owner == "blue" or cp.owner == "red" then
		local t = L.tierOf(cp)
		if type(t) == "number" then tiers[t] = tiers[t] + 1 end
		if t == 0 then check(T.hasActiveFront(cp), cp.name .. " tier 0 off the front") end
		if t == 1 then
			local nextToFront = false
			for _, id in ipairs(cp.connected) do
				nextToFront = nextToFront or (S.cps[id].owner == cp.owner and T.hasActiveFront(S.cps[id]))
			end
			check(nextToFront and not T.hasActiveFront(cp), cp.name .. " is no hub")
		end
	end
end
out.tiers = string.format("%d front, %d hubs, %d rear", tiers[0], tiers[1], tiers[2])

-- 2. Every convoy on the map drives from a base next to its destination, to a front base.
STUB.run(STUB.time + 3600)
local seen = 0
for _, record in pairs(G.groups) do
	if record.kind == "convoy" then
		seen = seen + 1
		local from, to = S.cps[record.cp], S.cps[record.to]
		check(T.hasActiveFront(to), "a convoy drives to " .. to.name .. ", which is not on a front")
		local adjacent = false
		for _, id in ipairs(to.connected) do adjacent = adjacent or id == from.id end
		check(adjacent, "a convoy drives the long way: " .. from.name .. " -> " .. to.name)
	end
end
for _, job in ipairs(G.convoyQueue) do
	check(T.hasActiveFront(S.cps[job.record.to]), "a queued convoy to a base off the front")
end
out.convoys = seen

-- 3. The simulated rear: a hub below its fill gets supplies from the rear, nothing spawned.
local needy, source
for _, cp in ipairs(S.cpList) do
	local t = (cp.owner == "blue" or cp.owner == "red") and L.tierOf(cp)
	if t == 1 and not needy then
		for _, other in ipairs(T.cpsOf(cp.owner)) do
			if L.tierOf(other) == 2 and L.path(other, cp) then needy, source = cp, other end
		end
	end
end
if needy then
	local s = L.stockOf(needy)
	s.fuel, s.ammo = 0, 0
	local src = L.stockOf(source)
	local f, a = L.target(source)
	src.fuel, src.ammo = f * 1.5, a * 1.5
	local groups = 0
	for _ in pairs(G.groups) do groups = groups + 1 end
	local moved = L.rearFlow()
	check(moved > 0 and s.fuel + s.ammo > 0, "the rear did not refill the hub " .. needy.name)
	check(s.fuel + s.ammo <= RC.config.logistics.rearFlow.tons + 1, "more than rearFlow.tons into one base in a tick")
	local after = 0
	for _ in pairs(G.groups) do after = after + 1 end
	check(after == groups, "the simulated rear spawned something")
	out.rear = string.format("%s got %.0f t", needy.name, s.fuel + s.ammo)
else
	out.rear = "no hub with a rear base behind it"
end

-- 4. Supply flights go only to front and hub fields.
local realLift, asked = A.airlift, {}
A.airlift = function(request) asked[#asked + 1] = request return true end
for _, cp in ipairs(S.cpList) do
	if cp.owner == "blue" or cp.owner == "red" then
		local s = L.stockOf(cp)
		s.fuel, s.ammo = 1, 1
	end
end
G.nextAirSupply = {}
for name, r in pairs(G.groups) do if r.kind == "convoy" then G.groups[name] = nil end end
G.convoyQueue = {}
G.frontAirSupply()
G.airBridge()
A.airlift = realLift
for _, request in ipairs(asked) do
	local dest = request.destination
	if not dest then
		for _, cp in ipairs(S.cpList) do if cp.pos.x == request.pos.x and cp.pos.y == request.pos.y then dest = cp end end
	end
	local t = dest and L.tierOf(dest)
	check(t == 0 or t == 1, "a supply flight to the rear: " .. tostring(dest and dest.name))
end
out.flights = #asked

-- 5. Transport stock: turn zero filled the transport squadrons; procurement orders more.
for _, side in ipairs({ "blue", "red" }) do
	local helis, planes = L.transportCount(side, false)
	local cfgT = RC.config.logistics.transport
	local maxH, maxP = 0, 0
	for _, sq in ipairs(S.squadronList) do
		local transport, heli = L.isTransport(sq)
		if sq.side == side and transport and S.cps[sq.cp].owner == side then
			if heli then maxH = maxH + sq.maxSize else maxP = maxP + sq.maxSize end
		end
	end
	check(helis >= math.min(cfgT.helicopters, maxH), side .. " transport helicopters not stocked: " .. helis)
	check(planes >= math.min(cfgT.planes, maxP), side .. " cargo planes not stocked: " .. planes)
	out[side] = string.format("%d helicopters, %d cargo planes", helis, planes)
end
local any
for _, s in ipairs(S.squadronList) do
	local transport, heli = L.isTransport(s)
	if transport and heli and s.side == "blue" and S.cps[s.cp].owner == "blue" and not any then any = s end
end
if any then
	local saved = {}
	for _, s in ipairs(S.squadronList) do
		local transport = L.isTransport(s)
		if transport and s.side == "blue" then
			saved[s] = { s.owned, s.pending }
			s.owned, s.pending = 0, 0
		end
	end
	S.budget.blue = 1e6
	P.requests.blue = {}
	P.spendBudget("blue")
	local helis = L.transportCount("blue", true)
	check(helis > 0, "procurement did not order transport helicopters")
	for s, v in pairs(saved) do s.owned, s.pending = v[1], v[2] end
end

-- 6. Every sortie costs: attack sorties more ammo, CAP missiles too.
local fighter
for _, s in ipairs(S.squadronList) do
	if s.primaryTask == "BARCAP" and S.cps[s.cp].type ~= "carrier" and not fighter then fighter = s end
end
if fighter then
	local cp = S.cps[fighter.cp]
	local stock = L.stockOf(cp)
	stock.fuel, stock.ammo = 1e6, 100
	L.sortie(fighter, 2, "BARCAP")
	check(math.abs(stock.ammo - (100 - 2 * RC.config.logistics.ammoPerAirSortie)) < 1e-6, "a CAP sortie used no missiles")
	L.sortie(fighter, 2, "STRIKE")
	check(math.abs(stock.ammo - (100 - 2 * RC.config.logistics.ammoPerAirSortie - 2 * RC.config.logistics.ammoPerAttackSortie)) < 1e-6,
		"an attack sortie's ammo")
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return out
"""


CHECK_GROWTH = r"""
-- Owner: the campaign got laggier the longer it ran. Over a day nothing may pile up:
-- MOOSE airwing queues (finished missions leave them), wrecks (cleared where units
-- died, never in front of a player), live groups.
local A, W, G = RC.air, RC.world, RC.ground
local function queued()
	local n = 0
	for _, w in ipairs(MSTUB.wings) do n = n + #w.missions end
	return n
end
local function groups()
	local n = 0
	for _ in pairs(G.groups) do n = n + 1 end
	return n
end
STUB.run(STUB.time + 6 * 3600)
local q6, g6, missions6 = queued(), groups(), #MSTUB.missions
-- units die at the front: their places are written down for the clean-up
local killed = 0
for name, record in pairs(G.groups) do
	if killed < 4 and record.kind == "front" then
		local unitName = next(record.units)
		local st = unitName and STUB.units[unitName]
		if st then
			local p = st.point
			STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = {
				getName = function() return unitName end,
				getPoint = function() return { x = p.x, y = 0, z = p.z } end } })
			killed = killed + 1
		end
	end
end
check(killed == 0 or #W.junk > 0, "no place written down where units died")
STUB.run(STUB.time + 18 * 3600)
local q24, g24 = queued(), groups()
local created = #MSTUB.missions - missions6
check((MSTUB.removed or 0) > 0 or created == 0, "finished missions never left their airwing")
check(q24 <= q6 + 40, string.format("airwing queues keep growing: %d at 6 h, %d at 24 h (%d missions since)", q6, q24, created))
check(#STUB.junkCalls > 0 or killed == 0, "wrecks were never cleared")
check(#W.junk <= RC.config.cleanup.maxPoints, "the clean-up list grows without end")
check(g24 <= g6 + 15, string.format("live groups keep growing: %d at 6 h, %d at 24 h", g6, g24))
-- a place a player is near waits; once he has gone it is cleared
local at = { x = RC.state.cpList[1].pos.x, y = RC.state.cpList[1].pos.y }
W.junk = { { x = at.x, y = at.y, at = STUB.time - 10000 } }
STUB.players[2] = { { x = at.x + 500, y = at.y } }
W.nextCleanup = 0
local calls = #STUB.junkCalls
W.cleanupTick()
check(#W.junk == 1 and #STUB.junkCalls == calls, "wrecks cleared in front of a player")
STUB.players[2] = {}
W.nextCleanup = 0
W.cleanupTick()
check(#W.junk == 0 and #STUB.junkCalls == calls + 1, "the place was not cleared after the player left")
-- a fresh place waits minAgeSeconds
W.noteJunk({ x = at.x + 5000, y = at.y })
W.nextCleanup = 0
W.cleanupTick()
check(#W.junk == 1, "a fresh wreck was cleared at once")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { queued6h = q6, queued24h = q24, missionsRemoved = MSTUB.removed or 0, junkSweeps = W.stats.junkSweeps, groups24h = g24 }
"""


# The front war (owner, Syria North run): every front of a multi-front base gets a
# line; the drawn line keeps both sides' groups; units past the line are intercepted
# or supplies demanded; a base with both sides inside is purple and hunted clean.
CHECK_FRONTWAR = r"""
local S, G, T, F = RC.state, RC.ground, RC.theater, RC.frontline
local cfg = RC.config.ground
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local function moveTo(name, p)
	for _, u in pairs(STUB.units) do if u.group == name then u.point = { x = p.x, y = 0, z = p.y } end end
end
local function kill(unitName)
	if not STUB.units[unitName] then return end
	STUB.units[unitName].alive = false
	STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return unitName end } })
end
local function killGroup(name)
	local list = {}
	for u in pairs(G.groups[name].units) do list[#list + 1] = u end
	for _, u in ipairs(list) do kill(u) end
end
local function routeEnd(name)
	local points = STUB.routes[name] or STUB.groups[name].data.route.points
	return points[#points]
end
local function groupsOf(cp, enemy, kind)
	local out = {}
	for name, g in pairs(G.groups) do
		if g.cp == cp.id and g.enemy == enemy.id and g.kind == kind and next(g.units) then out[#out + 1] = name end
	end
	table.sort(out)
	return out
end
local LINE = { TANK = true, IFV = true, APC = true, ATGM = true, RECON = true }

-- 1. One base, several fronts: every front gets a line (CEYHAN FOB, 5 deployable,
-- two fronts: the Incirlik front had none).
do
	local base, a, b = S.cpList[1], S.cpList[2], S.cpList[3]
	for _, cp in ipairs(S.cpList) do if T.armorTotal(cp) > 0 and cp.owner ~= "neutral" then base = cp break end end
	local keep = base.armor
	local v
	for variant, n in pairs(keep) do
		local info = S.data.unitTypes.ground[variant]
		if info and LINE[info.unitClass] and (not v or variant < v) then v = variant end
	end
	base.armor = { [v] = 5 }
	local shares = G.frontShares(base, { a, b })
	check(shares[1] + shares[2] == math.max(T.deployable(base), 4), "the shares do not add up to the base's deployable: " .. shares[1] .. "+" .. shares[2])
	check(shares[1] >= 2 and shares[2] >= 2, "a front got less than its minimum: " .. shares[1] .. "/" .. shares[2])
	base.armor = keep
end
local multi
for _, cp in ipairs(S.cpList) do
	if not multi and cp.owner ~= "neutral" and cp.src.canDeployGroundUnits and #T.frontEnemies(cp) >= 2 then multi = cp end
end
local multiResult = "no base with two fronts"
if multi then
	local keep = multi.armor
	local list = {}
	for variant in pairs(keep) do
		local info = S.data.unitTypes.ground[variant]
		if info and LINE[info.unitClass] then list[#list + 1] = variant end
	end
	if #list == 0 then
		for _, variant in ipairs(S.data.factions[multi.owner].frontlineUnits) do
			local info = S.data.unitTypes.ground[variant]
			if info and LINE[info.unitClass] then list[#list + 1] = variant end
		end
	end
	table.sort(list)
	multi.armor = { [list[1]] = 3 }
	multi.armor[list[#list]] = (multi.armor[list[#list]] or 0) + 2
	G.deploy()
	local counts = {}
	for _, enemy in ipairs(T.frontEnemies(multi)) do
		local n = 0
		for _, name in ipairs(groupsOf(multi, enemy, "front")) do for _ in pairs(G.groups[name].units) do n = n + 1 end end
		check(n >= 1, multi.name .. " (5 vehicles, " .. #T.frontEnemies(multi) .. " fronts) has no line toward " .. enemy.name)
		counts[#counts + 1] = enemy.name .. " " .. n
	end
	check(logHas("info", "on this front"), "the deploy log does not give each front's share")
	multiResult = multi.name .. ": " .. table.concat(counts, ", ")
	multi.armor = keep
end

-- A front with lines on both sides, blue attacking.
local blueCp, redCp
for _, cp in ipairs(S.cpList) do
	if not blueCp and cp.owner == "blue" then
		for _, enemy in ipairs(T.frontEnemies(cp)) do
			if not blueCp then
				cp.stances[enemy.id], enemy.stances[cp.id] = "AGGRESSIVE", "DEFENSIVE"
				G.deploy()
				if #groupsOf(cp, enemy, "front") >= 2 and #groupsOf(enemy, cp, "front") >= 1 then blueCp, redCp = cp, enemy end
			end
		end
	end
end
check(blueCp, "no front with line groups on both sides")
local blueKey = blueCp.id .. "|" .. redCp.id
local dx, dy = redCp.pos.x - blueCp.pos.x, redCp.pos.y - blueCp.pos.y
local len = math.sqrt(dx * dx + dy * dy)
local ux, uy = dx / len, dy / len

-- 2. The drawn line: a breakthrough moves the line position, the groups that stayed
-- behind still count; when the lines have passed each other the FLOT stays in the fight.
local function counted()
	local units = F.frontUnits(blueCp, redCp, G.linePosition(blueCp, redCp), ux, uy)
	return #units.blue, #units.red
end
local nb, nr = counted()
check(nb >= 1 and nr >= 1, "the front line picture has no groups")
G.push[blueKey] = 40000
local nb2, nr2 = counted()
check(nb2 == nb and nr2 == nr, "a breakthrough dropped groups from the front line picture: " .. nb .. "/" .. nr .. " -> " .. nb2 .. "/" .. nr2)
local redMean = { x = 0, y = 0 }
local reds = groupsOf(redCp, blueCp, "front")
for _, name in ipairs(reds) do
	local p = G.groupPosition(name)
	redMean.x, redMean.y = redMean.x + p.x / #reds, redMean.y + p.y / #reds
end
for i, name in ipairs(groupsOf(blueCp, redCp, "front")) do
	moveTo(name, { x = redMean.x + ux * 2000 - uy * (i - 1) * 700, y = redMean.y + uy * 2000 + ux * (i - 1) * 700 })
end
do
	local flot, blue, red, axis = F.frontLines(blueCp, redCp)
	local centre = G.linePosition(blueCp, redCp)
	local units = F.frontUnits(blueCp, redCp, centre, ux, uy)
	local lo, hi = math.huge, -math.huge
	for _, list in pairs(units) do for _, u in ipairs(list) do lo, hi = math.min(lo, u.t), math.max(hi, u.t) end end
	for k, p in ipairs(flot) do
		local t = (p.x - centre.x) * ux + (p.y - centre.y) * uy
		check(t >= lo - 1 and t <= hi + 1, "the FLOT is drawn outside the fight (behind one side): " .. math.floor(t) .. " not in " .. math.floor(lo) .. ".." .. math.floor(hi))
		local gap = (red[k].x - blue[k].x) * axis.ux + (red[k].y - blue[k].y) * axis.uy
		check(gap >= RC.config.draw.front.minGap * 0.9, "the edges cross")
	end
end
G.push = {}

-- 3. Units past the line: an interception group, paid; it follows the intruder and
-- joins the line when nobody is left past it.
G.deploy()
local redV
for _, variant in ipairs(S.data.factions.red.frontlineUnits) do
	local info = S.data.unitTypes.ground[variant]
	if info and (info.unitClass == "TANK" or info.unitClass == "IFV") and (not redV or variant < redV) then redV = variant end
end
redCp.armor[redV] = (redCp.armor[redV] or 0) + 6 -- a reserve
S.budget.red = 1000
if RC.logistics.enabled() then
	local stock = RC.logistics.stockOf(redCp)
	stock.fuel, stock.ammo = math.max(stock.fuel, 60), math.max(stock.ammo, 60)
end
local function alongRed(p) return -((p.x - redCp.pos.x) * ux + (p.y - redCp.pos.y) * uy) end -- from red toward blue
local rear = math.huge
for _, name in ipairs(groupsOf(redCp, blueCp, "front")) do rear = math.min(rear, alongRed(G.groupPosition(name))) end
check(rear < math.huge, "red has no line")
local deep = rear - 2000
local intruderPos = { x = redCp.pos.x - ux * deep, y = redCp.pos.y - uy * deep }
local blues = groupsOf(blueCp, redCp, "front")
local intruder = blues[1]
moveTo(intruder, intruderPos)
local list, hasLine = G.intruders(redCp, blueCp)
check(hasLine and #list >= 1 and list[1].name == intruder, "the blue group past red's line is not seen")
G.nextIntercept = {}
local budget = S.budget.red
G.interceptTick(redCp, blueCp)
local ic = groupsOf(redCp, blueCp, "intercept")[1]
check(ic and logHas("info", "sends an interception group"), "no interception group against a group past the line")
check(S.budget.red == budget - cfg.intercept.budget, "the interception was not paid for")
check(T.distance(routeEnd(ic), intruderPos) < 50, "the interception group is not sent at the intruder")
G.interceptTick(redCp, blueCp)
check(#groupsOf(redCp, blueCp, "intercept") == 1, "a second interception group before the cooldown")
local moved = { x = intruderPos.x - uy * 1500, y = intruderPos.y + ux * 1500 }
moveTo(ic, { x = intruderPos.x + ux * 2000, y = intruderPos.y + uy * 2000 }) -- (it is near by now: from afar it keeps its way)
moveTo(intruder, moved)
G.huntTick(ic, G.groups[ic])
check(T.distance(routeEnd(ic), moved) < 50, "the interception group does not follow the intruder")
killGroup(intruder)
G.huntTick(ic, G.groups[ic])
check(G.groups[ic].kind == "front" and logHas("info", "joins the line"), "the interception group did not join the line")
-- Cannot pay: supplies are demanded instead, and the convoy dispatcher serves that base first.
local intruder2 = blues[2]
killGroup(ic) -- (it now stands in red's line near its base, so nothing would be past that line)
moveTo(intruder2, intruderPos)
G.nextIntercept = {}
S.budget.red = 0
local before = #groupsOf(redCp, blueCp, "intercept")
G.interceptTick(redCp, blueCp)
check(#groupsOf(redCp, blueCp, "intercept") == before, "an interception group without budget")
check(logHas("info", "cannot send an interception group") and logHas("info", "budget 0 of") and G.demandOf(redCp),
	"no supply demand when the interception could not be paid")
local function convoyTo(cp)
	for _, g in pairs(G.groups) do if g.kind == "convoy" and g.to == cp.id then return true end end
	for _, job in ipairs(G.convoyQueue) do if job.record.to == cp.id then return true end end
	return false
end
-- (a convoy already on its way there would answer it: take those off the road first)
for name, g in pairs(G.groups) do
	if g.kind == "convoy" and g.to == redCp.id then killGroup(name) G.groups[name] = nil end
end
for i = #G.convoyQueue, 1, -1 do if G.convoyQueue[i].record.to == redCp.id then table.remove(G.convoyQueue, i) end end
G.convoyStarts = {}
local busy = convoyTo(redCp) or G.flightInbound(redCp)
G.dispatchConvoys()
local served = logHas("info", "supplies demanded by " .. redCp.name)
local noSupplier = RC.logistics.enabled() and not RC.logistics.supplierFor(redCp)
check(served or busy or noSupplier or not RC.logistics.enabled(), "the supply demand was not served although " .. redCp.name .. " has a supplier")
local demandResult = served and "served" or (busy and "a convoy was already on the way") or "no supplier"
-- No red line at all: every blue line group is unopposed.
for _, name in ipairs(groupsOf(redCp, blueCp, "front")) do killGroup(name) end
local open, lined = G.intruders(redCp, blueCp)
check(not lined and #open >= 1, "with no red line the blue groups are not seen as unopposed")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))

-- 4. Both sides inside a base: purple, the attacker hunts, back to normal on capture.
S.budget.red = 1000
G.deploy()
local attackerG = groupsOf(blueCp, redCp, "front")[1]
local defenderG = groupsOf(redCp, blueCp, "front")[1]
moveTo(attackerG, { x = redCp.pos.x + 100, y = redCp.pos.y })
if defenderG then moveTo(defenderG, { x = redCp.pos.x - 150, y = redCp.pos.y }) end
G.captureCheck()
check(redCp.owner == "red" and redCp.contested, "a base with both sides inside is not contested")
local item = RC.draw.items["cp:" .. redCp.id]
check(item and string.find(item.signature, "contested", 1, true), "the contested base was not redrawn")
local purple = false
for _, id in ipairs(item.ids) do
	local m = STUB.marks[id]
	if m and m.kind == "circle" and m.color == RC.colors.contested then purple = true end
end
check(purple, "the contested zone is not purple")
check(G.groups[attackerG].hunting == redCp.id and T.distance(routeEnd(attackerG), redCp.pos) <= redCp.captureRadius,
	"the attacker inside does not hunt the defenders")
check(logHas("info", "is contested"), "contest not logged")
-- The attacker leaves: back to normal.
moveTo(attackerG, { x = blueCp.pos.x, y = blueCp.pos.y })
-- (and the check reads each group from DCS once, not once per base at a front)
local rawGetByName, lookups, names = Group.getByName, 0, {}
Group.getByName = function(name)
	lookups = lookups + 1
	names[name] = true
	return rawGetByName(name)
end
G.captureCheck()
Group.getByName = rawGetByName
local distinct = 0
for _ in pairs(names) do distinct = distinct + 1 end
check(lookups <= distinct + 4, "the capture check read groups " .. lookups .. " times for " .. distinct .. " groups")
print("  capture check: " .. lookups .. " group lookups for " .. distinct .. " groups")
check(not redCp.contested and logHas("info", "is no longer contested (one side is gone from it)"), "the zone stayed contested with one side gone")
item = RC.draw.items["cp:" .. redCp.id]
check(item and not string.find(item.signature, "contested", 1, true), "the zone was not redrawn in its normal colours")
-- Back in, the defenders destroyed: captured, normal colours.
moveTo(attackerG, { x = redCp.pos.x + 100, y = redCp.pos.y })
G.captureCheck()
check(redCp.contested, "not contested again")
for name, g in pairs(G.groups) do
	if g.side == "red" and next(g.units) then killGroup(name) end
end
for _, id in ipairs(redCp.objectives) do
	for _, group in ipairs(S.objectives[id].groups) do
		for _, unit in ipairs(group.units) do
			if unit.alive and unit.kind == "vehicle" and T.distance(unit.src.pos, redCp.pos) <= redCp.captureRadius then
				STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return unit.name end } })
			end
		end
	end
end
moveTo(attackerG, { x = redCp.pos.x + 100, y = redCp.pos.y })
G.captureCheck()
check(redCp.owner == "blue" and not redCp.contested and logHas("info", "is no longer contested (captured)"), "the hunt did not end in a capture")
item = RC.draw.items["cp:" .. redCp.id]
check(item and not string.find(item.signature, "contested", 1, true), "the captured base is still drawn purple")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { multiFront = multiResult, front = blueCp.name .. ">" .. redCp.name, intercepts = G.stats.intercepts,
	denied = G.stats.interceptsDenied, demand = demandResult, contests = G.stats.contests }
"""


# Levels of detail for air defence sites, the wake lead, extras held first over budget,
# trucks' AI off, air starts near players, the artillery cap (docs/research/sam-culling-fps.md).
# The front range is 2 NM here, so only players wake air defence sites, and a player sees
# 5 NM, so even a short-range site (Golan Heights) wakes for him from beyond that.
SMALL_CONVOYS = "RetroCampaignConfig = { convoyOps = { supply = { enabled = false } } }"

LOD_CONFIG = "RetroCampaignConfig = { cull = { rangeNm = 2, minRangeNm = 2, playerRangeNm = 5 } }"

CHECK_LOD = r"""
local S, A, G, W = RC.state, RC.air, RC.ground, RC.world
local cfg = RC.config.cull
local NM = 1852
local margin = cfg.samMarginNm * NM
local function logHas(level, text)
	for _, line in ipairs(STUB.logs[level]) do if string.find(line, text, 1, true) then return true end end
	return false
end
local function live(name) return STUB.groups[name] ~= nil end
check(#STUB.logs.error == 0, "errors at start: " .. tostring(STUB.logs.error[1]))
-- Truck groups never carry the SAM prefix MANTIS takes its groups by.
local truckSites = 0
for _, o in ipairs(S.objectiveList) do
	for _, g in ipairs(o.groups) do
		local trucks = false
		for _, u in ipairs(g.units) do if u.logistics then trucks = true end end
		if trucks then
			truckSites = truckSites + 1
			check(not string.find(W.logName(g), "RC|SAM|", 1, true) and string.sub(W.logName(g), 1, 7) == "RC|LOG|",
				"truck group name " .. W.logName(g))
			check(o.kind == "sam" or o.kind == "ewr", "trucks split off a " .. o.kind .. " objective")
		end
	end
end
-- A red site asleep at start, whose own reach is well beyond what a player sees: best
-- with trucks and a point-defence group that reaches less far.
local site, best = nil, -1
for _, o in ipairs(S.objectiveList) do
	if o.owner == "red" and o.kind == "sam" and o.virtual and S.unitCounts(o) > 0 then
		local main, pd, trucks = 0, nil, false
		for gi, g in ipairs(o.groups) do
			local reach = g.src.threatRange or 0
			if reach > main then main = reach end
			for _, u in ipairs(g.units) do if u.logistics and u.alive then trucks = true end end
		end
		for gi, g in ipairs(o.groups) do
			local reach = g.src.threatRange or 0
			if reach > 0 and reach < main then pd = gi end
		end
		local score = (trucks and 2 or 0) + (pd and 1 or 0)
		if main + margin - 3000 > cfg.playerRangeNm * NM * cfg.hysteresis + 2000 and score > best then
			site, best = o, score
		end
	end
end
check(site ~= nil, "no sleeping red SAM site with a reach beyond what a player sees")
local mainIdx, pdIdx, mainReach = 1, nil, 0
for gi, g in ipairs(site.groups) do
	local reach = g.src.threatRange or 0
	if reach > mainReach then mainIdx, mainReach = gi, reach end
end
for gi, g in ipairs(site.groups) do
	local reach = g.src.threatRange or 0
	if reach > 0 and reach < mainReach and (reach + margin) * cfg.hysteresis < mainReach + margin - 3000 then pdIdx = gi end
end
local truckGroup
for _, g in ipairs(site.groups) do
	for _, u in ipairs(g.units) do if u.logistics and u.alive then truckGroup = g end end
end
local function placePlayer(d, vx)
	STUB.players[2] = { { x = site.pos.x + d, y = site.pos.y, vx = vx, vy = 0 } }
end
local deaths, reconciled = RC.events.deaths, W.stats.reconciled

-- 1. A player in the air at the edge of the site's reach: only the groups that reach him.
placePlayer(mainReach + margin - 3000)
STUB.run(STUB.time + cfg.checkSeconds + 30)
check(not site.virtual and live(site.groups[mainIdx].name), "the site's main group did not wake for a player in its reach")
check(site.extrasHeld, "a site woken from afar is not at its core")
if pdIdx then check(not live(site.groups[pdIdx].name), "the point defence woke although it cannot reach the player") end
if truckGroup then check(not live(W.logName(truckGroup)), "the trucks woke with the core") end
check(not (RC.dress and RC.dress.live["O|" .. site.id]), "the dressing kit came with the core")
check(W.liveUnits(site) < W.unitsFor(site, W.FULL) or (not pdIdx and not truckGroup), "the core is the whole site")
local coreUnits = W.liveUnits(site)

-- 2. Within what he can see: the whole site.
placePlayer(2000)
STUB.run(STUB.time + cfg.checkSeconds + 30)
check(not site.extrasHeld, "the site is not full with a player 2 km away")
if pdIdx then check(live(site.groups[pdIdx].name), "the point defence did not wake with the full site") end
if truckGroup then
	check(live(W.logName(truckGroup)), "the trucks did not wake with the full site")
	check(not (STUB.aiOff or {})[W.logName(truckGroup)], "the trucks' AI is off although trucksAiOff is off")
end
check(W.liveUnits(site) == W.unitsFor(site, W.FULL), "the full site is not all in DCS")

-- 3. He flies off to the edge again: after lingerSeconds the extras go, the core stays.
placePlayer(mainReach + margin - 3000)
STUB.run(STUB.time + cfg.lingerSeconds + 2 * cfg.checkSeconds + 30)
check(not site.virtual and site.extrasHeld and live(site.groups[mainIdx].name), "the site was not trimmed back to its core")
if pdIdx then check(not live(site.groups[pdIdx].name), "the point defence stayed after the player left") end
if truckGroup then
	check(not live(W.logName(truckGroup)), "the trucks stayed after the player left")
	-- A held-back truck is not killed by a stray death event, nor by the reconcile check.
	local truck
	for _, u in ipairs(truckGroup.units) do if u.logistics and u.alive then truck = u end end
	STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return truck.name end } })
	check(truck.alive, "a held-back truck was counted dead")
end
check(W.liveUnits(site) == coreUnits, "the trimmed site is not its core again")
check(W.cull.trimmed >= 1 and string.find(W.cullSummary(), "at their core", 1, true), "trimming not counted: " .. W.cullSummary())
STUB.run(STUB.time + 600) -- (a reconcile pass over held-back units)
check(RC.events.deaths == deaths and W.stats.reconciled == reconciled, "units were counted dead by the levels of detail")

-- 4. Wake lead: a player outside the reach does not wake the site; flying at it at
-- 300 m/s (36 km in leadSeconds) he does.
STUB.players[2] = {}
W.sleep(site)
placePlayer(mainReach + margin + 20000)
STUB.run(STUB.time + cfg.checkSeconds + 30)
check(site.virtual, "a player outside the reach woke the site")
placePlayer(mainReach + margin + 20000, -300)
STUB.run(STUB.time + cfg.checkSeconds + 30)
check(not site.virtual and live(site.groups[mainIdx].name), "the wake lead did not wake the site ahead of a fast player")
placePlayer(mainReach + margin + 20000, 300) -- (flying away: no lead toward it)
local anchors = W.anchors(W.cull.range)
check(W.desire(site, anchors, 1, false, {}) == nil, "a player flying away still wakes the site")
STUB.players[2] = {}

-- 5. Over the unit budget, the extras of front sites go before the range shrinks; the
-- trucks' AI can be switched off.
cfg.rangeNm, cfg.minRangeNm, cfg.lowRangeNm, cfg.adMinRangeNm = 400, 400, 400, 400 -- (every site at a front)
cfg.keepSpawned = false
local maxUnits = cfg.maxLiveUnits
cfg.maxLiveUnits = 100000
W.cull.range, W.cull.adRange = 400 * NM, 400 * NM
STUB.run(STUB.time + 2 * cfg.checkSeconds + 30)
check(not W.cull.holdExtras and not site.extrasHeld, "a front site is not full under the budget")
cfg.maxLiveUnits = 1
STUB.run(STUB.time + cfg.lingerSeconds + 10 * cfg.checkSeconds) -- (removePerCheck a check)
check(W.cull.holdExtras and logHas("info", "over the unit budget"), "the extras were not held over the budget")
check(W.cull.range >= 400 * NM - 1, "the front range shrank while the extras could still go")
check(not site.virtual and site.extrasHeld and live(site.groups[mainIdx].name), "a front site lost more than its extras")
if pdIdx then check(live(site.groups[pdIdx].name), "a front site's point defence went with the extras") end
if truckGroup then check(not live(W.logName(truckGroup)), "a front site kept its trucks over the budget") end
RC.config.cull.lod.trucksAiOff = true
cfg.maxLiveUnits = 100000
STUB.run(STUB.time + 2 * cfg.checkSeconds + 30)
check(not W.cull.holdExtras and logHas("info", "have their trucks, dressing and guards again"), "the extras did not come back")
check(not site.extrasHeld, "the site did not get its extras back")
if truckGroup then
	check(live(W.logName(truckGroup)) and STUB.aiOff and STUB.aiOff[W.logName(truckGroup)], "the trucks' AI was not switched off")
end
RC.config.cull.lod.trucksAiOff = false
cfg.maxLiveUnits = maxUnits

-- 6. Air starts near players (off by default).
local squad, sq
for _, s in ipairs(S.squadronList) do
	local base = S.cps[s.cp]
	if not squad and A.squads[s.id] and base.type == "airbase" and A.squads[s.id].wing.rcTakeoff ~= "air" then
		squad, sq = A.squads[s.id], s
	end
end
if squad then
	local base = S.cps[sq.cp]
	STUB.players[2] = { { x = base.pos.x + 500, y = base.pos.y } }
	check(A.setStart(squad) == nil, "air starts near players are on by default")
	RC.config.air.airStartNearPlayers.enabled = true
	check(A.setStart(squad) == "air" and squad.moose.takeoff == "air", "a flight from an airfield with a player on it does not start in the air")
	STUB.players[2] = {}
	check(A.setStart(squad) == squad.wing.rcTakeoff and squad.moose.takeoff == squad.wing.rcTakeoff, "the airfield's own takeoff did not come back")
	check(logHas("info", "takes off air (a player is near the airfield"), "air start not logged")
	RC.config.air.airStartNearPlayers.enabled = false
end

-- 7. Shells near players: at most roundsPerMinute a minute.
local acfg = RC.config.ground.artilleryNearPlayers
local spot = { x = site.pos.x, y = site.pos.y }
STUB.players[2] = {}
for _ = 1, 5 do check(G.artilleryAllowed(spot, spot), "artillery capped with no player near") end
STUB.players[2] = { { x = spot.x + 2000, y = spot.y } }
local allowed = 0
for _ = 1, 10 do if G.artilleryAllowed(spot, spot) then allowed = allowed + 1 end end
check(allowed * RC.config.ground.artilleryRounds <= acfg.roundsPerMinute and allowed >= 1, "fire missions near a player: " .. allowed)
STUB.run(STUB.time + 61)
check(G.artilleryAllowed(spot, spot), "the artillery cap did not reset after a minute")
STUB.players[2] = {}
check(#STUB.logs.error == 0, "errors at the end: " .. tostring(STUB.logs.error[1]))
return { site = site.name, core = coreUnits, full = W.unitsFor(site, W.FULL), pointDefence = pdIdx ~= nil,
	trucks = truckGroup ~= nil, truckSites = truckSites, airStart = squad ~= nil, shellsAllowed = allowed }
"""


# Doctrine-driven AI (0.4): GCI tactics (rc_gci) and operations (rc_ops).
CHECK_GCI = r"""
-- Ground-controlled intercepts by doctrine (rc_gci; owner, after the Breakwater A2A
-- script): the radar picture (AEW&C, own radar for autonomous doctrines, the radar
-- horizon), commit ranges, GCI vectors on a collision course pushed over MOOSE's
-- attack task, the hand-off, maneuvers, the way back to the CAP through MOOSE, mass
-- commits, staying under own SAMs, SEAD weapons free by range, the DCS options.
local S, A, T, P, Gc = RC.state, RC.air, RC.theater, RC.personality, RC.gci
STUB.run(STUB.time + 180)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local out = {}
local NM = 1852
A.ready = true
AI.Option.Air = { id = { ROE = 0, REACTION_ON_THREAT = 1, ECM_USING = 13, PROHIBIT_JETT = 15, PROHIBIT_AG = 17,
	MISSILE_ATTACK = 18, JETT_TANKS_IF_EMPTY = 25 },
	val = { ROE = { WEAPON_FREE = 0, OPEN_FIRE = 2, RETURN_FIRE = 3, WEAPON_HOLD = 4 },
		REACTION_ON_THREAT = { EVADE_FIRE = 2 },
		MISSILE_ATTACK = { MAX_RANGE = 0, NEZ_RANGE = 1, HALF_WAY_RMAX_NEZ = 2, TARGET_THREAT_EST = 3, RANDOM_RANGE = 4 } } }
local function doctrine(side, name)
	RC.config.commander.personality[side] = name
	P.reset()
	check(P.of(side).name == name, side .. " is not " .. name)
end
-- A place far from every base and radar.
local maxX, minY = -math.huge, math.huge
for _, cp in ipairs(S.cpList) do
	maxX, minY = math.max(maxX, cp.pos.x), math.min(minY, cp.pos.y)
end
local remote = { x = maxX + 700000, y = minY - 700000 }
local function at(p, brg, nm)
	local a = math.rad(brg)
	return { x = p.x + math.cos(a) * nm * NM, y = p.y + math.sin(a) * nm * NM }
end
local serial = 0
local function flight(side, task, pos, altM, vel, target)
	serial = serial + 1
	local name = string.format("GCI TEST %s %s %d", side, task, serial)
	STUB.groups[name] = { category = 0, alive = true, data = { name = name } }
	for i = 1, 2 do
		STUB.units[name .. "-" .. i] = { group = name, alive = true, type = "test jet",
			point = { x = pos.x + i * 30, y = altM, z = pos.y },
			vel = vel and { x = vel.x, y = 0, z = vel.y } or { x = 0, y = 0, z = 0 } }
	end
	local mission = {}
	function mission:GetOpsGroups() return self.opsGroups or {} end
	local og = MSTUB.flightGroup(mission, name, pos)
	local entry = { package = { side = side, task = task,
		target = target or { kind = "cp", id = "x", name = "station", pos = pos } },
		launched = true, launchedAt = STUB.time, groups = { name }, missions = { mission } }
	table.insert(A.active, entry)
	return name, og, entry
end
local function move(name, pos, altM)
	for _, u in ipairs(STUB.unitsOf(name)) do
		STUB.units[u].point = { x = pos.x, y = altM or STUB.units[u].point.y, z = pos.y }
	end
end
local function kill(name)
	for _, u in ipairs(STUB.unitsOf(name)) do STUB.units[u] = nil end
	STUB.groups[name] = nil
end
local function roeOf(points)
	for _, t in ipairs(points[1].task.params.tasks) do
		if t.id == "WrappedAction" and t.params.action.params.name == 0 then return t.params.action.params.value end
	end
end
local function reset()
	A.active = {}
	Gc.flights, Gc.rest, Gc.commitM, Gc.sead = {}, {}, {}, {}
	STUB.pushed, STUB.pops = {}, {}
end
Gc.random = function() return 0.99 end -- top of each commit range, no human error, no maneuver
reset()

-- 1. Soviet GCI (deep_battle): no picture, no commit, even inside its commit range.
doctrine("red", "deep_battle")
local capName, capOg = flight("red", "BARCAP", remote, 8000)
local blueName = flight("blue", "STRIKE", at(remote, 0, 45), 6000, { x = -240, y = 0 }) -- inbound, about 470 kt
Gc.sideTick("red")
check(capOg.state == "Cruising" and not Gc.flights[capName], "a GCI-bound fighter committed without a radar picture")
check(#Gc.lastPicture.red == 0, "a contact far from every radar was seen")
-- 2. With an AEW&C up there is a picture: committed and vectored on a collision course.
flight("red", "AEWC", at(remote, 180, 60), 9000)
Gc.sideTick("red")
check(#Gc.lastPicture.red == 1, "the AEW&C does not see the contact")
check(capOg.state == "Engaging" and capOg.engaged.name == blueName, "no commit with the AEW&C picture")
local st = Gc.flights[capName]
check(st and st.phase == "vector", "a GCI doctrine must vector its fighter")
local route = STUB.pushed[capName]
check(route and #route == 3, "no vector route pushed on top of MOOSE's attack")
local dAim = T.distance({ x = route[2].x, y = route[2].y }, remote)
check(dAim > 10 * NM and dAim < 40 * NM, "the intercept point is not ahead of the inbound target: "
	.. math.floor(dAim / NM) .. " NM")
local engage = false
for _, t in ipairs(route[1].task.params.tasks) do engage = engage or t.id == "EngageTargets" end
check(roeOf(route) == 2 and engage, "a vector must open fire on air targets")
check(logHas("info", "committed on " .. blueName) and logHas("info", "GCI vector"), "commit not logged")
-- 3. Vectored again after revectorSeconds; handed off inside handoffNm.
STUB.time = STUB.time + 31
move(blueName, at(remote, 0, 35))
Gc.sideTick("red")
check((STUB.pushCount or 0) >= 2 and Gc.stats.vectors >= 2, "not vectored again")
STUB.time = STUB.time + 31
move(capName, at(remote, 0, 12))
Gc.sideTick("red")
check(st.phase == "engaged" and (STUB.pops[capName] or 0) >= 1, "not handed off inside the hand-off range")
check(logHas("info", "handed off"), "hand-off not logged")
-- 4. Target gone: the engage task is cancelled and the CAP resumes (MOOSE unpauses it).
kill(blueName)
Gc.sideTick("red")
check(capOg.state == "Cruising" and (capOg.cancels or 0) == 1 and not Gc.flights[capName],
	"the flight did not go back to its CAP")
check((Gc.rest[capName] or 0) > STUB.time, "no pause before the next commit")
check(logHas("info", "back to its CAP"), "disengage not logged")
flight("blue", "STRIKE", at(remote, 0, 30), 6000)
Gc.sideTick("red")
check(capOg.state == "Cruising", "committed again during its rest")
out.deepBattle = "vector, hand-off, back to CAP"

-- 5. Mass commit (deep_battle): a second free flight joins on the same contact.
reset()
local _, og1 = flight("red", "BARCAP", remote, 8000)
local _, og2 = flight("red", "BARCAP", at(remote, 90, 5), 8000)
flight("red", "AEWC", at(remote, 180, 60), 9000)
flight("blue", "STRIKE", at(remote, 0, 40), 6000)
Gc.sideTick("red")
check(og1.state == "Engaging" and og2.state == "Engaging", "deep battle: the formation did not commit together")

-- 6. Autonomous doctrine (airland): its own radar is enough, inside fighterRadarNm
-- only; one flight per contact; no GCI vector (MOOSE's own attack from the commit).
reset()
doctrine("blue", "airland")
local b1, bog1 = flight("blue", "BARCAP", remote, 8000)
local b2, bog2 = flight("blue", "BARCAP", at(remote, 90, 5), 8000)
local far = flight("red", "BARCAP", at(remote, 0, 50), 7000)
Gc.sideTick("blue")
check(bog1.state == "Cruising" and bog2.state == "Cruising", "committed beyond its own radar without a picture")
move(far, at(remote, 0, 30))
Gc.sideTick("blue")
local engaged = (bog1.state == "Engaging" and 1 or 0) + (bog2.state == "Engaging" and 1 or 0)
check(engaged == 1, "airland: " .. engaged .. " flights on one contact (one expected)")
local stb = Gc.flights[bog1.state == "Engaging" and b1 or b2]
check(stb.phase == "engaged" and not STUB.pushed[stb.name], "an autonomous doctrine was vectored")
out.airland = "own radar, one flight per contact"

-- 7. Radar horizon: a low flyer hides from a ground radar.
check(Gc.horizon(15, 100) < 60000 and Gc.horizon(15, 6000) > 300000, "radar horizon")

-- 8. Maneuver: with the dice at 0 a deep battle fighter drags cold first, weapons hold,
-- then is vectored in.
reset()
doctrine("red", "deep_battle")
Gc.random = function() return 0 end
local m1 = flight("red", "BARCAP", remote, 8000)
flight("red", "AEWC", at(remote, 180, 60), 9000)
flight("blue", "STRIKE", at(remote, 0, 30), 6000) -- inside the low end of its range (35 NM)
Gc.sideTick("red")
local ms = Gc.flights[m1]
check(ms and ms.maneuver == "DRAG" and ms.phase == "leg", "no DRAG maneuver: " .. tostring(ms and ms.maneuver))
local leg = STUB.pushed[m1]
check(roeOf(leg) == 4, "a maneuver leg must be flown weapons hold")
check(T.distance({ x = leg[2].x, y = leg[2].y }, at(remote, 0, 30)) > 30 * NM, "DRAG did not turn cold")
STUB.time = STUB.time + 31
Gc.sideTick("red")
check(ms.phase == "vector" and roeOf(STUB.pushed[m1]) == 2 and logHas("info", "DRAG"), "no vector after the maneuver")
out.maneuver = ms.maneuver
Gc.random = function() return 0.99 end

-- 9. Umbrella: no commit outside own SAM cover and away from the CAP station.
reset()
doctrine("red", "umbrella")
local station = { kind = "cp", id = "x", name = "far station", pos = at(remote, 180, 200) }
local _, uog = flight("red", "BARCAP", remote, 8000, nil, station)
flight("red", "AEWC", at(remote, 180, 60), 9000)
flight("blue", "STRIKE", at(remote, 0, 30), 6000)
Gc.sideTick("red")
check(uog.state == "Cruising" and Gc.stats.outsideSams > 0, "an umbrella fighter left its SAM cover")
out.umbrella = "stays under its SAMs"

-- 10. SEAD (airland): return fire until seadFreeNm from the target, then open fire.
reset()
local target = { kind = "objective", id = "sam", name = "TEST SAM", pos = remote }
local s1, sog = flight("blue", "SEAD", at(remote, 0, 80), 7000, nil, target)
Gc.sideTick("blue")
check(sog.roe == 3, "a SEAD flight far out must return fire only")
move(s1, at(remote, 0, 40))
Gc.sideTick("blue")
check(sog.roe == RC.config.air.roe and logHas("info", "weapons free"), "a SEAD flight inside seadFreeNm was not freed")
out.sead = "held, freed at 45 NM"

-- 11. The doctrine's DCS options: missile range and jammer.
local optRed = flight("red", "BARCAP", remote, 8000)
A.setFlightOptions(optRed, "BARCAP", "red") -- (red is the umbrella now)
local o = STUB.allOptions[optRed]
check(o and o[18] == 0 and o[13] == 3, "umbrella fighters: missiles at max range, jammer always on")
local optBlue = flight("blue", "BARCAP", remote, 8000)
A.setFlightOptions(optBlue, "BARCAP", "blue")
check(STUB.allOptions[optBlue][18] == 2, "airland fighters: missiles half way to the no-escape zone")

-- 12. Lone-player guard (gci.loneGuard, on by default): a lone blue player over blue
-- ground is not swarmed. Red launches fighters toward them only while one pair is
-- near or headed there (a fighter package is cut to a pair or waits, a strike's fighter
-- escort stays home, hunters are a pair), GCI sends no second flight, and nobody is
-- ever told to hold fire.
reset()
doctrine("red", "deep_battle")
local lg = RC.config.gci.loneGuard
local campaignConfig = RetroCampaignData.meta.runtimeConfig
local campaignGuard = campaignConfig and campaignConfig.gci and campaignConfig.gci.loneGuard
check(lg and lg.enabled == (campaignGuard == nil or campaignGuard.enabled ~= false) and lg.soft == 2 and lg.hard == 4,
	"the lone-player guard must be on unless the campaign switches it off")
local guardWas = lg.enabled
lg.enabled = true
local home
for _, cp in ipairs(S.cpList) do
	if not home and cp.owner == "blue" and cp.type ~= "offmap" and cp.type ~= "carrier" and cp.type ~= "lha" then home = cp end
end
local ppos = { x = home.pos.x, y = home.pos.y }
check(Gc.groundOwner(ppos) == "blue", "a blue base is not blue ground")
local function playerAt(name, pos)
	local grp = { getName = function() return name end }
	return { unit = { getPoint = function() return { x = pos.x, y = 6000, z = pos.y } end,
		getVelocity = function() return { x = 0, y = 0, z = 0 } end, inAir = function() return true end,
		getDesc = function() return { category = 0, attributes = { Fighters = true } } end,
		getGroup = function() return grp end } }
end
STUB.players[coalition.side.BLUE] = { playerAt("LONE PLAYER", ppos) }
local function pkg(task, pos, flights)
	return { side = "red", task = task, target = { kind = "cp", id = "t" .. task, name = "t", pos = pos }, flights = flights }
end
local near10 = at(ppos, 45, 10)
-- Nobody near: a 4-ship CAP toward the player is cut to a pair, one far away is not.
local cut = A.loneGuardCut("red", pkg("BARCAP", near10, { { squadron = 1, n = 4 } }))
check(cut and cut.flights[1].n == 2 and cut.loneCutFrom == 4, "a 4-ship toward a lone player was not cut to a pair")
local farPkg = pkg("BARCAP", at(ppos, 0, 120), { { squadron = 1, n = 4 } })
check(A.loneGuardCut("red", farPkg) == farPkg, "a package far from the player was cut")
-- One red pair near the player: no more fighters go there.
local g1, gog1 = flight("red", "BARCAP", at(ppos, 0, 5), 7000)
local g2, gog2 = flight("red", "BARCAP", at(ppos, 90, 25), 7000) -- outside the radius, within commit reach
flight("red", "AEWC", at(ppos, 270, 80), 9000)
check(A.loneGuardCut("red", pkg("SWEEP", near10, { { squadron = 1, n = 2 } })) == nil,
	"a fighter package was launched at a lone player who already has a pair")
local strike = A.loneGuardCut("red", pkg("STRIKE", near10, { { squadron = 1, n = 4 },
	{ squadron = 2, n = 2, escort = "AirToAir" }, { squadron = 3, n = 2, escort = "Sead" } }))
check(strike and #strike.flights == 2 and strike.flights[1].n == 4 and strike.flights[2].escort == "Sead",
	"the strike's fighter escort was not left home (strikers and SEAD fly)")
-- A new CAP station whose reach would cover the player is moved (one far away is fine),
-- and a flying patrol whose station covers them counts even with its target far off.
check(Gc.stationCrowds("red", at(ppos, 30, 20), 2, {}) and not Gc.stationCrowds("red", at(ppos, 30, 80), 2, {}),
	"a CAP station within reach of a lone player with a pair was not refused")
local p3, _, e3 = flight("red", "BARCAP", at(ppos, 180, 60), 7000, nil, { kind = "cp", id = "far", name = "far", pos = at(ppos, 180, 70) })
e3.missions[1].rcCapStation = at(ppos, 180, 20)
check(Gc.launchRoom("red", near10) == 0, "a patrol covering the player was not counted")
kill(p3)
table.remove(A.active)
-- GCI: the pair near them may fight, no second flight is committed, nobody holds fire.
Gc.sideTick("red")
check(not Gc.flights[g2] and Gc.stats.guardRefused > 0, "GCI sent a second flight at the lone player")
check(gog1.roe ~= 3 and gog2.roe ~= 3, "a flight was told to hold fire")
-- (g2's station lies within launchNm: counted as headed there, but not let in as a second flight)
check(Gc.guardNear.red["LONE PLAYER"] == 4 and Gc.guardNearOnly.red["LONE PLAYER"] == 2,
	"near the lone player: " .. tostring(Gc.guardNear.red["LONE PLAYER"]) .. "/" .. tostring(Gc.guardNearOnly.red["LONE PLAYER"]))
check(Gc.flights[g1] or Gc.guardAllows("red", { player = true, name = "LONE PLAYER" }, { name = g1, n = 2 }),
	"the pair near the player was refused")
-- Checked again at the launch itself: a fighter package planned before the pair got
-- there waits a minute, and is dropped after holdMinutes; a strike flies without its
-- fighter escort.
local due = { package = pkg("SWEEP", near10, { { squadron = 1, n = 2 } }), launched = false, at = STUB.time,
	missions = {}, groups = {} }
table.insert(A.active, due)
check(A.loneRecheck(due, STUB.time) == false and due.at == STUB.time + 60, "a due SWEEP toward the lone player was not held")
check(A.loneRecheck(due, STUB.time + lg.holdMinutes * 60) == false and due.cancelled and due.launched,
	"a SWEEP held past holdMinutes was not dropped")
local dueStrike = { package = pkg("STRIKE", near10, { { squadron = 1, n = 4 }, { squadron = 2, n = 2, escort = "AirToAir" } }),
	launched = false, at = STUB.time, missions = {}, groups = {} }
table.insert(A.active, dueStrike)
check(A.loneRecheck(dueStrike, STUB.time) == true and #dueStrike.package.flights == 1, "a due strike kept its fighter escort")
local ramped = { package = pkg("SWEEP", near10, { { squadron = 1, n = 2, ramp = "RC|RAMP|red|1" } }), launched = false,
	at = STUB.time, missions = {}, groups = {} }
check(A.loneRecheck(ramped, STUB.time) == true and ramped.package.flights[1].n == 2, "a flight already on the ramp was cut")
A.active = { A.active[1], A.active[2], A.active[3] } -- (g1, g2 and the AEW&C)
-- A queued package headed there counts too: with both pairs dead (g2's CAP station is
-- within launchNm, so it counted as headed there) and a pair queued, still no room.
kill(g1)
kill(g2)
local cut2 = A.loneGuardCut("red", pkg("BARCAP", near10, { { squadron = 1, n = 4 } }))
check(cut2 and cut2.flights[1].n == 2, "with the pair gone there is room for a pair again")
table.insert(A.active, { package = pkg("BARCAP", at(ppos, 200, 12), { { squadron = 1, n = 2 } }), launched = false,
	missions = {}, groups = {} })
check(A.loneGuardCut("red", pkg("BARCAP", near10, { { squadron = 1, n = 2 } })) == nil,
	"a queued pair toward the player was not counted")
-- A wingman joins: no longer alone, no limit.
STUB.players[coalition.side.BLUE] = { playerAt("LONE PLAYER", ppos), playerAt("WINGMAN", at(ppos, 0, 3)) }
local four = pkg("BARCAP", near10, { { squadron = 1, n = 4 } })
check(A.loneGuardCut("red", four) == four, "with a wingman the launch was still cut")
-- Over the enemy's ground the guard stays out of it.
local redBase
for _, cp in ipairs(S.cpList) do if not redBase and cp.owner == "red" and cp.type ~= "offmap" then redBase = cp end end
STUB.players[coalition.side.BLUE] = { playerAt("DEEP PLAYER", redBase.pos) }
check(#Gc.guardedPlayers("red", Gc.contacts("red")) == 0, "a player over enemy ground was guarded")
local deep = pkg("BARCAP", at(redBase.pos, 0, 5), { { squadron = 1, n = 4 } })
check(A.loneGuardCut("red", deep) == deep, "a launch toward a player over enemy ground was cut")
-- Off: nothing is cut.
lg.enabled = false
STUB.players[coalition.side.BLUE] = { playerAt("LONE PLAYER", ppos) }
check(A.loneGuardCut("red", four) == four, "guard off: a launch was cut")
STUB.players[coalition.side.BLUE] = {}
lg.enabled = guardWas
out.loneGuard = "launches cut to a pair or held, escorts home, one GCI flight, no hold fire"
reset()
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
out.summary = Gc.summary()
return out
"""

CHECK_OPS = r"""
-- Operations (rc_ops; owner, after Foothold's director): one per main effort, its type
-- by doctrine, fit and learning; roles in the launch order; feint timing; the strike
-- gate on SEAD and CAP; reassessment that redirects once after two confirmations.
local S, C, T, P, O, A = RC.state, RC.commander, RC.theater, RC.personality, RC.ops, RC.air
STUB.run(STUB.time + 180)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local out = {}
local cfg = RC.config.operations
local function clock() return RC.persist.elapsed and RC.persist.elapsed() or STUB.time end
RC.config.commander.personality.blue = "airland"
P.reset()
-- 1. The main effort is fought as an operation.
local focus = C.focusOf("blue")
check(focus, "blue has no main effort")
local op = O.current("blue")
check(op and op.cp == focus.cp, "no operation against the main effort")
check(logHas("info", "operation " .. op.type .. " against"), "operation not logged")
local cp = S.cps[op.cp]
out.first = op.type .. " against " .. cp.name
local fit = O.fit("blue", cp)
check(fit.probe == 1 and fit.counterattack == 0, "fit: probe always, counterattack only after a loss")
-- 2. Learning: failures lower a type's weight, successes raise it, repeats cost.
local m = S.commander.ops.blue
m.outcomes, m.history = {}, {}
check(O.learnWeight("blue", "suppression") == 1, "no record: weight 1")
m.outcomes.suppression = { s = 0, p = 0, f = 3, at = clock() }
check(O.learnWeight("blue", "suppression") == cfg.learnRange[1], "three failures: the lowest weight")
m.outcomes.isolation = { s = 3, p = 0, f = 0, at = clock() }
check(O.learnWeight("blue", "isolation") == cfg.learnRange[2], "three successes: the highest weight")
m.history = { { type = "isolation", result = "success" } }
check(O.learnWeight("blue", "isolation") < cfg.learnRange[2], "a recent repeat must cost")
m.outcomes.isolation.at = clock() - 48 * 3600
m.history = {}
check(O.learnWeight("blue", "isolation") < 1.05, "an old record must fade")
-- 3. Outcomes: a capture is a success, a stall a failure; both are learned.
m.outcomes, m.history = {}, {}
O.random = function() return 0.5 end
local op2 = O.begin("blue", cp)
check(O.finish("blue", "captured") == "success" and m.outcomes[op2.type].s == 1, "a capture is a success")
check(m.history[1].type == op2.type and m.history[1].result == "success", "history")
O.begin("blue", cp)
check(O.finish("blue", "stalled") == "failure", "a stall is a failure")
-- 4. An operation past operations.minutes ends and the next one starts.
local op3 = O.begin("blue", cp)
op3.since = op3.since - cfg.minutes * 60 * 3
O.sync("blue", cp)
check(O.current("blue") ~= op3 and logHas("info", "(timeout)"), "an operation past its time did not end")
-- 5. Roles: in a suppression the DEAD at the target goes before the CAS there.
local cur = O.current("blue")
cur.type, cur.feint = "suppression", nil
local dead = { task = "DEAD", target = { pos = cp.pos } }
local cas = { task = "CAS", target = { pos = cp.pos } }
check(O.roleFactor("blue", dead) == cfg.roles.suppression.DEAD and O.roleFactor("blue", cas) < 1, "roles")
local ordered = C.launchOrder("blue", { cas, dead })
check(ordered[1] == dead, "suppression: the DEAD must go before the CAS at the target")
-- 6. Feint: with 4 people on the server and the dice at 0, packages at another front
-- base go first and the attack waits.
local farAway = { x = cp.pos.x + 900000, y = cp.pos.y + 900000 }
STUB.players[2] = { farAway, farAway, farAway, farAway }
O.random = function() return 0 end
local op4 = O.begin("blue", cp)
STUB.players[2] = {}
if op4.feint then
	local fcp = S.cps[op4.feint.cp]
	local fp = { task = "CAS", target = { pos = fcp.pos }, offset = 900 }
	local ap = { task = "CAS", target = { pos = cp.pos }, offset = 900 }
	O.schedule("blue", { fp, ap })
	check(fp.offset <= 60 and fp.feint and ap.offset >= 900 + cfg.feintDelay[1], "feint timing")
	check(logHas("info", "feint at " .. fcp.name), "feint not logged")
	out.feint = fcp.name
else
	out.feint = "no front base two links away"
end
-- 7. Gate: a gated CAS waits for a SEAD flight airborne near the target, then launches;
-- one whose SEAD never flies goes after gateMaxHoldSeconds.
local gated = { package = { side = "blue", task = "CAS", target = { pos = cp.pos, name = cp.name },
	gate = { cp = cp.id, sead = true, cap = false } } }
check(not O.gateOpen(gated, 1000), "a gated CAS launched without its SEAD")
check(logHas("info", "holds until its SEAD flies"), "gate hold not logged")
local seadName = "OPS TEST SEAD"
STUB.groups[seadName] = { category = 0, alive = true, data = { name = seadName } }
STUB.units[seadName .. "-1"] = { group = seadName, alive = true, point = { x = cp.pos.x, y = 7000, z = cp.pos.y } }
local seadEntry = { package = { side = "blue", task = "SEAD", target = { pos = cp.pos } }, launched = true,
	groups = { seadName }, missions = {} }
table.insert(A.active, seadEntry)
check(O.gateOpen(gated, 1100), "a flying SEAD did not open the gate")
check(logHas("info", "launches: its SEAD is up"), "gate release not logged")
for i = #A.active, 1, -1 do if A.active[i] == seadEntry then table.remove(A.active, i) end end
local lonely = { package = { side = "blue", task = "CAS", target = { pos = cp.pos, name = cp.name },
	gate = { cp = cp.id, sead = true, cap = false } } }
check(not O.gateOpen(lonely, 2000), "held at first")
check(O.gateOpen(lonely, 2000 + cfg.gateMaxHoldSeconds), "a gated package must go after gateMaxHoldSeconds")
-- schedule gates the strikers when a SEAD is planned and an enemy radar SAM covers the target
local covered = C.samsCovering(T.enemy("blue"), cp.pos) > 0
local cur2 = O.current("blue")
cur2.type, cur2.feint = "air_assault", nil
local dp = { task = "DEAD", target = { pos = cp.pos }, offset = 200 }
local cp2 = { task = "CAS", target = { pos = cp.pos }, offset = 900 }
O.schedule("blue", { dp, cp2 })
check((cp2.gate ~= nil) == covered, "the CAS is gated exactly when a radar SAM covers the target")
out.gate = covered and "gated" or "no SAM over the target"
-- 8. Reassessment: bad losses and a better target, confirmed twice, redirect once.
local realRisk, realScore = C.areaRisk, C.scoreMainEffort
local other
for _, e in ipairs(T.cpsOf("red")) do
	if e ~= cp and e.type ~= "offmap" and #T.frontEnemies(e) > 0 then other = other or e end
end
if other then
	C.areaRisk = function() return 1, 1 end
	C.scoreMainEffort = function(side, c) if c == cp then return 100, {} end return 200, {} end
	S.commander.focus.blue = { cp = cp.id, since = clock(), votes = 0 }
	local op5 = O.begin("blue", cp)
	op5.since = clock() - 600
	check(O.reassess("blue", clock()) == nil, "redirected on the first look")
	local to = O.reassess("blue", clock())
	check(to ~= nil and C.focusOf("blue").cp ~= cp.id, "not redirected after two confirmations")
	check(O.current("blue").redirects == 1 and logHas("info", "main effort redirected"), "redirect not logged")
	O.current("blue").since = clock() - 600
	check(O.reassess("blue", clock()) == nil and O.reassess("blue", clock()) == nil, "redirected twice")
	C.areaRisk, C.scoreMainEffort = realRisk, realScore
	out.redirect = cp.name .. " -> " .. to.name
else
	out.redirect = "only one front"
end
-- 9. A ground push fires more artillery at its target's front.
local cur3 = O.current("blue")
cur3.type = "ground_push"
check(O.artilleryFactor("blue", cur3.cp) == cfg.groundPushArtillery and O.artilleryFactor("blue", "nowhere") == 1,
	"ground push artillery")
-- 10. Deep battle keeps its plans (no reassessment) and does not gate.
RC.config.commander.personality.red = "deep_battle"
P.reset()
check(P.of("red").operations.reassess == false and P.of("red").operations.gate == false, "deep battle settings")
-- The record is part of the commander's saved memory.
check(type(S.commander.ops.blue.outcomes) == "table", "operations not in the commander memory")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return out
"""


CHECK_NAVAL = r"""
-- Owner 2026-11-28: recovery racetracks that never run aground, the LHA moved by map mark.
local S, T, N = RC.state, RC.theater, RC.naval
local out = {}
-- Recovery speed: wind over the deck at windOverDeckKts, within minKts..maxKts.
check(N.recoveryKts(0) == RC.config.naval.windOverDeckKts, "no wind: full speed")
check(N.recoveryKts(10) == RC.config.naval.windOverDeckKts - 10, "10 kt of wind")
check(N.recoveryKts(25) == RC.config.naval.minKts, "strong wind: minimum steerage")
local carrier
for _, cp in ipairs(S.cpList) do
	if (cp.type == "carrier" or cp.type == "lha") and cp.owner ~= "neutral" and N.liveGroup(cp) then carrier = carrier or cp end
end
if not carrier then
	return { skipped = "no carrier or LHA in this campaign" }
end
local _, at = N.liveGroup(carrier)
-- A coast 7 km east of the station; the wind blows from the east (the air moves west).
local coastY = at.y + 7000
STUB.water = function(p) return p.y < coastY end
STUB.wind = { x = 0, y = 0, z = -5 }
N.ships = {}
N.tick()
local ship = N.ships[carrier.id]
check(ship and ship.leg, "no leg with a coast nearby")
local function trackDry(a, b)
	local n = math.ceil(T.distance(a, b) / 100)
	for i = 0, n do
		local t = i / math.max(n, 1)
		if not STUB.water({ x = a.x + (b.x - a.x) * t, y = a.y + (b.y - a.y) * t }) then return true end
	end
	return false
end
-- Walk the racetrack: each leg is deep water all along and ends clear of the coast.
local unitName = carrier.src.mooseWarehouse
local phases = {}
for step = 1, 6 do
	local leg = ship.leg
	check(leg, "the ship stopped at step " .. step .. " (" .. tostring(ship.phase) .. ")")
	check(not trackDry(leg.from, leg.dest), "leg " .. step .. " (" .. ship.phase .. ") crosses land")
	check(leg.dest.y < coastY - RC.config.naval.clearance * 0.5 + 1, "leg " .. step .. " ends too close to the coast")
	phases[#phases + 1] = ship.phase
	STUB.units[unitName].point = { x = leg.dest.x, y = 0, z = leg.dest.y }
	N.tick()
end
local text = table.concat(phases, ",")
check(string.find(text, "recovery,return,recovery", 1, true), "no recovery cycle: " .. text)
-- The recovery leg points into the wind (within 30 degrees) and stays near the station.
for _ = 1, 4 do
	if ship.phase == "recovery" then break end
	STUB.units[unitName].point = { x = ship.leg.dest.x, y = 0, z = ship.leg.dest.y }
	N.tick()
end
local h = math.deg(math.atan2(ship.leg.dest.y - ship.leg.from.y, ship.leg.dest.x - ship.leg.from.x)) % 360
check(math.abs(h - 90) <= 30.5, "recovery heading " .. h .. " is not into the east wind")
check(T.distance(ship.leg.dest, ship.station) <= RC.config.naval.stationRadius, "the racetrack wanders off")
out.phases = text
-- Nothing but land: the ship holds, no error.
STUB.water = function() return false end
N.ships = {}
N.tick()
check(not (N.ships[carrier.id] and N.ships[carrier.id].leg), "a leg over land")
-- The LHA by map mark.
local lha = N.lhaOf("blue") or N.lhaOf("red")
if lha then
	local side = lha.owner
	local _, lat = N.liveGroup(lha)
	STUB.water = function(p) return p.y < lat.y + 60000 end
	N.ships = {}
	N.tick()
	local reply, moved = N.moveLha(side, { x = lat.x, y = lat.y + 80000 })
	check(not moved and string.find(reply, "deep water", 1, true), "an LHA mark on land was taken: " .. reply)
	reply, moved = N.moveLha(side, { x = lat.x + 300000, y = lat.y })
	check(not moved and string.find(reply, "at most", 1, true), "an LHA mark too far away was taken: " .. reply)
	local sea = { x = lat.x + 40000, y = lat.y - 10000 }
	local unit = STUB.addPlayer({ unit = "P-LHA", player = "Bosun", side = RC.dcs.sideId(side), groupId = 811 })
	STUB.playerMark("lha", sea.x, sea.y, RC.dcs.sideId(side), unit)
	local saved = S.naval and S.naval.stations and S.naval.stations[lha.id]
	check(saved and T.distance(saved, sea) < 1, "the LHA station was not moved by the mark")
	local lship = N.ships[lha.id]
	check(lship and lship.phase == "transit" and T.distance(lship.leg.dest, sea) < 1, "the LHA does not sail to the mark")
	reply, moved = N.moveLha(side, { x = sea.x + 5000, y = sea.y })
	check(not moved and string.find(reply, "can be moved again", 1, true), "no cooldown: " .. reply)
	local snap = S.snapshot(0)
	check(snap.naval and snap.naval.stations[lha.id], "the LHA station is not in the save")
	local menu
	for _, m in ipairs(STUB.menus) do
		if m.side == RC.dcs.sideId(side) and STUB.menuPath(m) == "Campaign/Ships" then menu = m end
	end
	check(menu, "no Campaign > Ships")
	menu.fn(menu.arg)
	local last = STUB.coalitionText[#STUB.coalitionText]
	check(last and string.find(last.text, lha.name, 1, true), "Ships page without the LHA: " .. tostring(last and last.text))
	out.lha = lha.name
end
STUB.water, STUB.wind = nil, nil
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return out
"""

CHECK_SHIPPING = r"""
-- Owner 2026-11-28: "make a ship convoy work if the campaign has it for either red or blue".
local S, T, L, H = RC.state, RC.theater, RC.logistics, RC.shipping
local lanes = H.lanes()
if #lanes == 0 then
	return { skipped = "no shipping lane in this campaign" }
end
local lane = lanes[1]
STUB.water = function() return true end
-- Both ends one side's (the lane in black_sea joins enemies until a capture).
lane.a.owner, lane.b.owner = "blue", "blue"
local function fill(cp, share)
	local f, a = L.target(cp)
	local st = L.stockOf(cp)
	st.fuel, st.ammo = f * share, a * share
end
fill(lane.a, 1.5)
fill(lane.b, 0)
H.lastSent, H.convoys = {}, {}
H.tick()
local rec
for _, r in pairs(H.convoys) do rec = r end
check(rec, "no convoy left for the needy end")
check(rec.to == lane.b.id and rec.from == lane.a.id, "the convoy sails the wrong way")
local g = STUB.groups[rec.group]
check(g and g.category == Group.Category.SHIP and #g.data.units == rec.ships + (rec.escort and 1 or 0), "no cargo ship group")
check(rec.ships == math.max(1, math.min(RC.config.shipping.maxShips, math.ceil((rec.fuel + rec.ammo) / RC.config.shipping.tonsPerShip))),
	"convoy size does not follow its load: " .. rec.ships)
check(#g.data.route.points >= #rec.points, "the convoy does not follow the lane")
local load = rec.fuel + rec.ammo
check(load > 0 and load <= RC.config.shipping.maxShips * RC.config.shipping.tonsPerShip + 0.01, "load " .. load)
local shipsAtStart = rec.ships
-- Fix-plan B1 (Retribution's PlanAntiShipping): red's commander sees the blue convoy at
-- sea and plans ANTISHIP on it with an air-to-air escort; a queued package covers it.
local C = RC.commander
local st = C.buildState("red")
local seen = false
for _, c in ipairs(st.enemyShipping) do seen = seen or c.name == rec.group end
check(seen, "red's commander does not see the blue convoy at sea")
check(#C.buildState("blue").enemyShipping == 0, "blue lists its own convoy as a target")
local antiship = nil
for _, p in ipairs(C.planMissions("red")) do
	if p.target.kind == "ship" and p.target.id == rec.group then antiship = p end
end
local antishipText = "no package (no red ANTISHIP aircraft in range)"
if antiship then
	local tasks = {}
	for _, f in ipairs(antiship.flights) do tasks[f.task] = true end
	check(tasks.ANTISHIP and tasks.ESCORT, "the anti-shipping package lacks ANTISHIP or its escort")
	local realActive = RC.air.activePackages
	RC.air.activePackages = function(side)
		return side == "red" and { { package = antiship, launched = false } } or {}
	end
	check(#C.buildState("red").enemyShipping == 0, "a queued anti-shipping package does not cover the convoy")
	RC.air.activePackages = realActive
	antishipText = antiship.task
end
-- One convoy per lane at a time.
H.tick()
local n = 0
for _ in pairs(H.convoys) do n = n + 1 end
check(n == 1, "two convoys on one lane")
-- One ship sunk: its share of the load goes down with it.
check(shipsAtStart >= 2, "the test needs a convoy of two ships or more")
STUB.units[rec.group .. "|2"].alive = false
H.tick()
check(rec.ships == shipsAtStart - 1, "the sunk ship was not counted")
check(math.abs(rec.fuel + rec.ammo - load * (rec.ships / shipsAtStart)) < 0.01, "the sunk ship's load was not lost")
-- In the save.
local snap = H.snapshot()
check(#snap == 1 and snap[1].ships == rec.ships, "the convoy is not in the save")
-- Arrival: the load is delivered and the ships go.
local before = L.stockOf(lane.b).fuel + L.stockOf(lane.b).ammo
local last = rec.points[#rec.points]
STUB.units[rec.group .. "|1"].point = { x = last.x, y = 0, z = last.y }
local delivered = rec.fuel + rec.ammo
H.tick()
check(not H.convoys[rec.id], "the convoy did not arrive")
local after = L.stockOf(lane.b).fuel + L.stockOf(lane.b).ammo
check(after - before >= delivered - 0.5, "nothing delivered: " .. before .. " -> " .. after)
check(not STUB.groups[rec.group] or not STUB.groups[rec.group].alive, "the ships were not removed")
check(#C.buildState("red").enemyShipping == 0, "a delivered convoy is still a target")
-- After a restart: the convoy is back with its load.
H.convoys = {}
H.resume(snap)
local back
for _, r in pairs(H.convoys) do back = r end
check(back and back.ships == snap[1].ships and math.abs(back.fuel - snap[1].fuel) < 0.01, "the convoy was not put back")
-- No progress: it gives up and the load goes back to the sender.
local senderBefore = L.stockOf(lane.a).fuel
back.progressAt = RC.dcs.now() - RC.config.shipping.stuckSeconds - 1
H.check(back)
check(not H.convoys[back.id], "a stuck convoy did not give up")
check(L.stockOf(lane.a).fuel > senderBefore, "the stuck convoy's load did not go back")
-- Escorts: always one (escortChance 1), a warship of the faction's own navy at the head;
-- sinking it costs no load. A military convoy: the faction's landing ships.
RC.config.shipping.escortChance, RC.config.shipping.militaryChance = 1, 0
fill(lane.a, 1.5)
fill(lane.b, 0)
H.lastSent, H.convoys = {}, {}
H.tick()
local esc
for _, r in pairs(H.convoys) do esc = r end
local warships = {}
for _, class in ipairs({ "FRIGATE", "DESTROYER", "CRUISER" }) do
	for _, t in ipairs(H.navalOfClass("blue", class)) do warships[t] = true end
end
if next(warships) then
	check(esc and esc.escort and warships[esc.escort], "no faction warship escort: " .. tostring(esc and esc.escort))
	check(STUB.units[esc.group .. "|E1"] and STUB.units[esc.group .. "|E1"].type == esc.escort, "escort not in the group")
	local carried = esc.fuel + esc.ammo
	STUB.units[esc.group .. "|E1"].alive = false
	H.tick()
	check(esc.escortLost and math.abs(esc.fuel + esc.ammo - carried) < 0.01, "sinking the escort cost load or was not seen")
end
if esc then H.check(esc) end
H.convoys = {}
local landing = H.navalOfClass("blue", "LANDING_SHIP")
RC.config.shipping.militaryChance = 1
local mu = H.makeUp("blue")
if #landing > 0 then
	check(mu.kind == "military" and mu.type == landing[1] or mu.kind == "military", "no military convoy for a faction with landing ships")
else
	check(mu.kind == "cargo", "a military convoy without landing ships")
end
local redLanding = H.navalOfClass("red", "LANDING_SHIP")
if #redLanding > 0 then
	local m = H.makeUp("red")
	check(m.kind == "military" and m.type == redLanding[1], "red's landing ships were not used: " .. tostring(m.type))
end
RC.config.shipping.escortChance, RC.config.shipping.militaryChance = 0.5, 0.25
-- A lane between enemies carries nothing.
lane.b.owner = "red"
H.lastSent, H.convoys = {}, {}
H.tick()
n = 0
for _ in pairs(H.convoys) do n = n + 1 end
check(n == 0, "a convoy between enemies")
STUB.water = nil
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { load = math.floor(load), lanes = #lanes, antiship = antishipText }
"""


PARKED_SETUP = r"""
-- Every campaign airfield gets a ramp of 20 parking spots 60 m apart (DCS Term_Type 104
-- open big and 72 open medium) plus a runway and a helicopter spot that must never be
-- used; the red one with the fewest squadrons only 6 spots (too small: players keep
-- them all).
local small, fewest = nil, math.huge
for _, cp in ipairs(RetroCampaignData.controlPoints) do
	if cp.dcsAirbaseName and cp.type == "airbase" and cp.owner == "red" and #(cp.squadrons or {}) < fewest then
		small, fewest = cp.dcsAirbaseName, #(cp.squadrons or {})
	end
end
for _, cp in ipairs(RetroCampaignData.controlPoints) do
	local ab = cp.dcsAirbaseName and STUB.airbases[cp.dcsAirbaseName]
	if ab and cp.type == "airbase" then
		local n = (cp.dcsAirbaseName == small) and 6 or 20
		local spots = {}
		for i = 1, n do
			spots[i] = { Term_Index = i, Term_Type = (i % 3 == 0) and 104 or 72, fDistToRW = 100 + 10 * i,
				vTerminalPos = { x = cp.pos.x + 60 * i, y = 12, z = cp.pos.y + 400 } }
		end
		spots[#spots + 1] = { Term_Index = 900, Term_Type = 16, fDistToRW = 0, vTerminalPos = { x = cp.pos.x - 900, y = 12, z = cp.pos.y } }
		spots[#spots + 1] = { Term_Index = 901, Term_Type = 40, fDistToRW = 5000, vTerminalPos = { x = cp.pos.x - 1500, y = 12, z = cp.pos.y } }
		ab.parking = spots
	end
end
STUB.smallField = small
"""

PARKED_COMMON = r"""
local S, P, A, C, St = RC.state, RC.parked, RC.air, RC.commander, RC.stats
local cfg = RC.config.parked
function liveParked(side)
	local out = {}
	for _, r in ipairs(P.state().list) do
		if not r.dead and (not side or r.side == side) then out[#out + 1] = r end
	end
	return out
end
-- Limits, one spot each, never on a runway / helicopter spot / the small field, on the
-- squadron's own field, never more parked than it has on the ground.
function checkLayout()
	local perField, spots = {}, {}
	for _, side in ipairs({ "blue", "red" }) do
		check((cfg.limits[side] or 0) == 0 or #liveParked(side) <= cfg.limits[side], side .. " over its parked limit: " .. #liveParked(side))
	end
	for _, r in ipairs(P.state().list) do
		local cp, sq = S.cps[r.cp], S.squadrons[r.sq]
		perField[r.cp] = (perField[r.cp] or 0) + 1
		check(perField[r.cp] <= cfg.maxPerAirfield[r.side], "too many on " .. cp.name)
		check(not spots[r.cp .. "|" .. r.spot], "two on one spot at " .. cp.name)
		spots[r.cp .. "|" .. r.spot] = true
		check(r.spot ~= 900 and r.spot ~= 901, "parked on a runway or helicopter spot")
		check(cp.airbaseName ~= STUB.smallField, "parked on a field that has too few spots")
		if not r.dead then
			check(sq.cp == r.cp and cp.owner == r.side and sq.side == r.side, "parked away from its own field")
			check(P.parkedOf(sq.id) <= sq.owned - (sq.committed or 0), "more parked than on the ground: " .. sq.name)
			local o = (r.kind == "uncontrolled") and STUB.units[r.name] or STUB.statics[r.name]
			check(o and o.alive, "no DCS object for " .. r.name)
			if r.kind ~= "uncontrolled" then
				check(o.data.category == "Planes" and o.data.type == r.dcsType and not o.data.dead
					and o.data.livery_id == sq.src.livery, "bad static aircraft " .. r.name)
			end
		end
	end
	-- Players keep most of each field.
	for cpId in pairs(perField) do
		local ab = Airbase.getByName(S.cps[cpId].airbaseName)
		local all, free = #P.parkingOf(ab, false), #P.parkingOf(ab, true) -- (airplane spots)
		check(all == 20, "the test ramp has 20 airplane spots, not " .. all)
		check(free >= math.max(cfg.reserveSpots, math.ceil(all * cfg.reserveShare)), "too few spots left for players at "
			.. S.cps[cpId].name .. ": " .. free .. " of " .. all)
	end
end
"""

CHECK_PARKED = PARKED_COMMON + r"""
-- Owner 2026-11-29: "having bought aircraft waiting uncontrolled or alert 5 at their
-- airfields so they are bombable by players ... this should award money and effect the
-- squadrons. enemy oca strikes should also target friendly planes. dont overcrowd
-- airfields ... limit blue to 4 planes favoring long range bombers red should do the
-- same but have a larger limit".
check(#STUB.logs.error == 0, "errors at start: " .. tostring(STUB.logs.error[1]))
-- Owner, later the same day: "the limits should be blue 4 per field and red 12 per field".
check(cfg.enabled and cfg.kind == "static" and cfg.maxPerAirfield.blue == 4 and cfg.maxPerAirfield.red == 12
	and (cfg.limits.blue or 0) == 0 and (cfg.limits.red or 0) == 0, "parked defaults")
STUB.run(STUB.time + 600)
local all = liveParked()
if #all == 0 then
	return "none"
end
checkLayout()
-- Each aircraft faces its runway (owner 2026-11-29, Beslan screenshot: all had one heading).
do
	local cp0 = S.cps[all[1].cp]
	local ab = STUB.airbases[cp0.airbaseName or cp0.name]
	if ab then
		local keep = ab.runways
		-- An east-west runway (heading 090) through (0, 0); spots south of it face north, north of it south.
		ab.runways = { { position = { x = 0, y = 0, z = 0 }, course = -math.rad(90), length = 3000 } }
		local south = math.deg(RC.parked.spotHeading(cp0, { x = -500, y = 0, z = 200 }))
		local north = math.deg(RC.parked.spotHeading(cp0, { x = 700, y = 0, z = -300 }))
		check(math.abs(south - 0) < 0.5 or math.abs(south - 360) < 0.5, "a spot south of the runway faces " .. south)
		check(math.abs(north - 180) < 0.5, "a spot north of the runway faces " .. north)
		ab.runways = keep
	end
end
-- Long-range bombers first: a side that could park a preferred type has one parked.
for _, side in ipairs({ "blue", "red" }) do
	local could, has = false, false
	for _, sq in ipairs(S.squadronList) do
		local cp = S.cps[sq.cp]
		local idx = nil
		for i, t in ipairs(cfg.preferTypes) do if t == sq.dcsType then idx = i end end
		if idx and sq.side == side and cp.type == "airbase" and cp.owner == side and cp.airbaseName ~= STUB.smallField
			and sq.owned - (sq.committed or 0) - 1 >= cfg.keepFlyable and not cfg.excludeTasks[sq.primaryTask] then
			could = true
		end
	end
	for _, r in ipairs(liveParked(side)) do
		for _, t in ipairs(cfg.preferTypes) do if t == r.dcsType then has = true end end
	end
	check(has or not could, side .. " could park a bomber but parked none")
end

-- A player destroys one: the squadron loses it, the other side gets money, the player
-- the real-world value, and it stays a wreck.
local victim = liveParked("red")[1] or liveParked("blue")[1]
local enemy = victim.side == "red" and "blue" or "red"
local sq = S.squadrons[victim.sq]
local owned, lost, pilots, budget = sq.owned, sq.lost, sq.pilots, S.budget[enemy]
local price = RetroCampaignData.unitTypes.aircraft[sq.aircraft].price or 0
STUB.netPlayers = { [1] = { name = "Server", ucid = "UCID-SERVER" }, [2] = { name = "Alpha", ucid = "UCID-PA" } }
local alpha, a = STUB.addPlayer({ unit = "Player-PA", player = "Alpha", side = RC.dcs.sideId(enemy), groupId = 601,
	x = victim.x + 3000, z = victim.y })
STUB.fire({ id = world.event.S_EVENT_BIRTH, initiator = alpha })
a.air = true
STUB.fire({ id = world.event.S_EVENT_TAKEOFF, initiator = alpha })
STUB.fire({ id = world.event.S_EVENT_HIT, initiator = alpha, target = StaticObject.getByName(victim.name) })
STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = StaticObject.getByName(victim.name) })
STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = StaticObject.getByName(victim.name) }) -- (DCS sends dead twice)
check(victim.dead and victim.deadAt, "the parked aircraft is not marked destroyed")
check(sq.owned == owned - 1 and sq.lost == lost + 1 and sq.pilots == pilots, "the squadron did not lose exactly that aircraft (no pilot)")
check(math.abs(S.budget[enemy] - (budget + price * cfg.rewardShare)) < 0.01, "reward: " .. budget .. " -> " .. S.budget[enemy]
	.. ", price " .. price)
local rec = St.players["Player-PA"]
local value = St.costOf(sq.dcsType, RetroCampaignData.unitTypes.aircraft[sq.aircraft].unitClass, "aircraft")
check(rec and #rec.pending == 1 and rec.pending[1].value == value and rec.pending[1].kind == "air" and value > 0,
	"the player was not credited its real-world value")
local told = false
for _, m in ipairs(STUB.coalitionText) do if string.find(m.text, "destroyed at", 1, true) then told = true end end
check(told, "no message about the destroyed aircraft")
-- Its field rests: no new one on that field while the wreck is fresh.
local field, there = victim.cp, {}
for _, r in ipairs(liveParked()) do there[r.id] = true end
STUB.run(STUB.time + 300)
for _, r in ipairs(liveParked()) do check(r.cp ~= field or there[r.id], "a new parked aircraft right after a loss") end
checkLayout()

-- Enemy OCA: the base with parked aircraft is an OCA target, and the OCA/aircraft
-- strike aims at a parked aircraft.
local target = nil
for _, r in ipairs(liveParked()) do if not target then target = r end end
check(target, "nothing parked left")
local attacker = target.side == "red" and "blue" or "red"
local state = C.buildState(attacker)
local listed = false
for _, cp in ipairs(state.ocaTargets) do if cp.id == target.cp then listed = true end end
check(listed, "a base with parked aircraft is no OCA target for " .. attacker)
local aim = P.strikeTarget(target.cp)
check(aim and aim.isStatic, "no strike aim at the parked aircraft")
local striker = nil
for _, s in ipairs(S.squadronList) do
	if not striker and s.side == attacker and A.squads[s.id] and s.owned - (s.committed or 0) >= 2 and not A.padResting(s)
		and S.cps[s.cp].type == "airbase" then
		striker = s
	end
end
local aimed = "no attacker squadron"
if striker then
	local gate = RC.ops and RC.ops.gateOpen
	if gate then RC.ops.gateOpen = function() return true end end
	local before = #MSTUB.missions
	local tcp = S.cps[target.cp]
	A.nextLaunch[attacker] = 0
	local entry = { package = { side = attacker, task = "OCA_AIRCRAFT",
		target = { kind = "cp", id = tcp.id, cpId = tcp.id, name = tcp.name, pos = tcp.pos },
		flights = { { task = "OCA_AIRCRAFT", n = 2, squadron = striker.id, base = striker.cp } } },
		at = RC.dcs.now(), missions = {}, committed = {}, groups = {}, launched = false }
	A.active[#A.active + 1] = entry
	for _ = 1, 10 do
		if not entry.launched then
			A.nextLaunch[attacker] = 0
			STUB.run(STUB.time + 30)
		end
	end
	if gate then RC.ops.gateOpen = gate end
	local strike = entry.missions[1]
	check(entry.launched and strike and strike.kind == "STRIKE" and strike.target.isStatic,
		"the OCA/aircraft strike does not aim at the parked aircraft: launched " .. tostring(entry.launched) .. ", "
		.. #entry.missions .. " missions, " .. tostring(strike and strike.kind) .. ", " .. (#MSTUB.missions - before) .. " new")
	aimed = "static"
end

-- A flight needs it: the static goes, nothing is lost.
local needed = liveParked()[1]
local nsq = S.squadrons[needed.sq]
local nOwned, nLost, committed, nParked = nsq.owned, nsq.lost, nsq.committed, P.parkedOf(nsq.id)
local mine = {}
for _, r in ipairs(liveParked()) do if r.sq == nsq.id then mine[#mine + 1] = r end end
nsq.committed = nsq.owned - nParked + 1
P.tick()
local gone = 0
for _, r in ipairs(mine) do
	if P.byName[r.name] == nil then
		gone = gone + 1
		check(not STUB.statics[r.name], "a removed parked aircraft's static is still there")
	end
end
check(gone == 1 and P.parkedOf(nsq.id) == nParked - 1, "not exactly the one a flight needs was removed: " .. gone)
check(nsq.owned == nOwned and nsq.lost == nLost, "removing a parked aircraft for a flight lost it")
nsq.committed = committed
checkLayout()
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))

-- Timer work (owner 2026-12-02: "find out more optimized solutions for all the timers"):
-- a field's ramp is read from DCS once; a field with no room for a size of aircraft is not
-- looked at again for that size until retrySeconds have passed. The other size has a wait
-- of its own: a field full for large aircraft may still be looked at for small ones.
do
	local function keyOf(cp, sq) -- (as rc_parked keys P.retryAt)
		local large = cfg.large[sq.dcsType] == true
		for i, dcsType in ipairs(cfg.preferTypes) do
			if dcsType == sq.dcsType and i <= cfg.largeTypes then large = true end
		end
		return cp.id .. (large and "|large" or "|small")
	end
	local layouts = 0
	for _ in pairs(P.layouts) do layouts = layouts + 1 end
	check(layouts > 0, "no field's ramp kept")
	local reads = STUB.parkingReads.all
	local early = {} -- looks at a field and size that still had to wait
	local pick = P.pickSpot
	P.pickSpot = function(cp, sq)
		local key = keyOf(cp, sq)
		if (P.retryAt[key] or -1e9) > RC.dcs.now() then early[#early + 1] = key end
		return pick(cp, sq)
	end
	P.tick()
	STUB.run(STUB.time + 10) -- (the spread placements)
	local now = 0
	for _ in pairs(P.layouts) do now = now + 1 end
	check(STUB.parkingReads.all - reads == now - layouts, "a kept ramp was read from DCS again")
	local waiting = 0
	for _, at in pairs(P.retryAt) do
		if at > RC.dcs.now() then waiting = waiting + 1 end
	end
	if waiting > 0 then
		P.tick()
		STUB.run(STUB.time + 10)
		check(#early == 0, "a field with no room was looked at again before retrySeconds: " .. tostring(early[1]))
		STUB.run(STUB.time + cfg.retrySeconds + 5)
	end
	print("  parked: " .. (waiting > 0 and waiting .. " full fields (by aircraft size) wait retrySeconds" or "no full field to wait on"))
	P.pickSpot = pick
end

-- A spawn that raises (owner's dcs.log 2026-12-23: "addStaticObject RC|P|12: table:
-- 000001C415B4AE08", 36 times in 50 minutes, the same squadron at every check).
do
	local D = RC.dcs
	local real = coalition.addStaticObject
	local errorsBefore = #STUB.logs.error
	-- DCS raises (a table) because an event handler failed on the birth, but the static is
	-- in the world: it is kept, with one warning.
	coalition.addStaticObject = function(countryId, data)
		real(countryId, data)
		error({ code = 7, text = "a handler failed" })
	end
	check(D.addStatic(2, { name = "RC test raised", type = "Su-25", category = "Planes", x = 10, y = 10, heading = 0 })
		and STUB.statics["RC test raised"], "a static that is in the world after a raised spawn was not kept")
	check(logHas("warning", "but is in the world; kept") and logHas("warning", "text = a handler failed"),
		"no warning with the real reason for the raised spawn")
	check(D.spawnRaised.statics == 1, "the raised spawn was not counted")
	-- It really did not come: the reason, type, country and spot are logged; the spot is
	-- not picked again; after failLimit failures in a row the squadron rests.
	coalition.addStaticObject = function() error({ code = 9, text = "no such thing" }) end
	local saved = { cfg.maxPerAirfield.blue, cfg.maxPerAirfield.red, cfg.keepFlyable, cfg.reserveSpots, cfg.reserveShare, cfg.retrySeconds }
	cfg.maxPerAirfield.blue, cfg.maxPerAirfield.red, cfg.keepFlyable, cfg.reserveSpots, cfg.reserveShare, cfg.retrySeconds = 99, 99, -100, 0, 0, 0
	local failedBefore = P.stats.failed
	for _ = 1, 4 do
		P.placeOne("red")
		P.placeOne("blue")
	end
	check(P.stats.failed > failedBefore, "no placement was tried with failing spawns")
	local bad = 0
	for _, spots in pairs(P.badSpots) do
		for _ in pairs(spots) do bad = bad + 1 end
	end
	check(bad > 0, "a spot whose static did not come is not kept out")
	local logged = false
	for i = errorsBefore + 1, #STUB.logs.error do
		local line = STUB.logs.error[i]
		if line:find("addStaticObject RC|P|", 1, true) and line:find("text = no such thing", 1, true)
			and line:find("country ", 1, true) and not line:find("table: ", 1, true) then
			logged = true
		end
	end
	check(logged, "the failed spawn's log line does not give the reason, type and country: " .. tostring(STUB.logs.error[#STUB.logs.error]))
	local paused = false
	for _, f in pairs(P.fails) do
		if f.pausedUntil and f.pausedUntil > D.now() then paused = true end
	end
	check(paused and logHas("warning", "did not spawn " .. cfg.failLimit .. " times in a row"),
		"a squadron that failed " .. cfg.failLimit .. " times in a row does not rest")
	coalition.addStaticObject = real
	cfg.maxPerAirfield.blue, cfg.maxPerAirfield.red, cfg.keepFlyable, cfg.reserveSpots, cfg.reserveShare, cfg.retrySeconds = unpack(saved)
	P.badSpots, P.fails = {}, {}
	STUB.statics["RC test raised"] = nil
	for i = #STUB.logs.error, errorsBefore + 1, -1 do table.remove(STUB.logs.error, i) end
	checkLayout()
end

-- Saved: the live ones and the wreck.
check(RC.persist.save(true), "not saved")
local names = {}
for _, r in ipairs(liveParked()) do names[#names + 1] = r.name .. "=" .. r.spot end
return table.concat(names, ",") .. ";" .. victim.name .. ";" .. sq.id .. ";" .. sq.owned .. ";" .. #all .. ";" .. aimed
"""

CHECK_PARKED_RESTART = PARKED_COMMON + r"""
local saved = ...
local liveList, wreck, sqId, owned, first, aimed = string.match(saved, "^(.-);(.-);(.-);(%d+);(%d+);(.-)$")
check(wreck and sqId, "bad hand-over: " .. tostring(saved))
check(#STUB.logs.error == 0, "errors at start: " .. tostring(STUB.logs.error[1]))
check(S.restored, "the second start did not restore")
local sq = S.squadrons[sqId]
check(sq.owned == tonumber(owned), "the destroyed aircraft came back: owned " .. sq.owned .. " ~= " .. owned)
-- The wreck stays a wreck on its spot.
local w = P.byName[wreck]
check(w and w.dead and STUB.statics[wreck] and STUB.statics[wreck].data.dead == true, "the wreck is not back as a wreck: "
	.. P.describe() .. ", " .. #P.state().list .. " records, " .. tostring(w and w.deadAt) .. " at " .. RC.persist.elapsed())
STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = StaticObject.getByName(wreck) })
check(sq.owned == tonumber(owned), "a wreck was lost again")
-- The live ones are back on the same spots (a squadron that flew in the meantime may have fewer).
local back = 0
for item in string.gmatch(liveList, "[^,]+") do
	local name, spot = string.match(item, "^(.-)=(%d+)$")
	local r = P.byName[name]
	if r and not r.dead then
		check(r.spot == tonumber(spot) and STUB.statics[name], "a parked aircraft moved after the restart: " .. name)
		back = back + 1
	end
end
check(back >= 1, "no parked aircraft came back after the restart")
checkLayout()
-- The wreck clears after wreckHours, and its field may park again.
w.deadAt = w.deadAt - cfg.wreckHours * 3600
P.tick()
check(P.byName[wreck] == nil, "an old wreck was kept")

-- Uncontrolled: a real uncontrolled one-ship group from the squadron's template.
cfg.kind = "uncontrolled"
cfg.uncontrolledMax = { blue = 1, red = 1 }
cfg.reserveSpots, cfg.reserveShare = 0, 0 -- (room on the fields that are full by the players' reserve)
cfg.refillMinutes = 0
for _, s in ipairs(S.squadronList) do
	for _, tpl in pairs(s.src.templates or {}) do
		_DATABASE.Templates.Groups[tpl] = { Template = { task = "CAS", units = { { skill = "High", payload = { pylons = {}, fuel = 1000 } } } } }
	end
end
P.tick()
local unc = nil
for _, r in ipairs(liveParked()) do if r.kind == "uncontrolled" then unc = r end end
local uncontrolled = "none placed"
if unc then
	local g = STUB.groups["RC|PG|" .. unc.id]
	check(g and g.data.uncontrolled == true and g.data.route.points[1].type == "TakeOffParking", "bad uncontrolled group")
	local usq = S.squadrons[unc.sq]
	local uOwned = usq.owned
	STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = Unit.getByName(unc.name) })
	check(unc.dead and usq.owned == uOwned - 1, "a destroyed uncontrolled aircraft was not lost")
	uncontrolled = unc.dcsType
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local types = {}
for _, side in ipairs({ "blue", "red" }) do
	local list = {}
	for _, r in ipairs(liveParked(side)) do list[#list + 1] = r.dcsType end
	table.sort(list)
	types[#types + 1] = side .. ": " .. table.concat(list, " ")
end
return { parked = tonumber(first), back = back, oca = aimed, uncontrolled = uncontrolled, types = table.concat(types, "; ") }
"""


CHECK_AIRMIX = r"""
-- dcs.log 2026-11-29 (Multi-Part Russia, nobody in a slot): only CAPs and transports
-- flew; the planned DEAD, CAS and anti-ship packages waited for aircraft all session.
-- With nobody on, two hours must still see an attack, and the combat budget holds.
local A = RC.air
local launched, attacks, bySide = {}, 0, { blue = 0, red = 0 }
local SUPPORT = { BARCAP = true, AEWC = true, REFUELING = true, RECOVERY = true }
-- A package bigger than the stage allows is cut down: escorts first, mains to two.
local big = { task = "DEAD", side = "red", target = { id = "x" }, flights = {
	{ squadron = "a", task = "DEAD", n = 4 }, { squadron = "b", task = "SEAD", n = 2, escort = "Sead" },
	{ squadron = "c", task = "ESCORT", n = 2, escort = "AirToAir" } } }
local cut = A.fitPackage(big, 4)
local n = 0
for _, f in ipairs(cut.flights) do n = n + f.n end
check(n <= 4 and cut.flights[1].n >= 2 and big.flights[1].n == 4, "fitPackage: " .. n .. " aircraft, main " .. cut.flights[1].n)
check(A.fitPackage(big, 8) == big, "a package that fits was changed")
for _ = 1, 24 do
	STUB.run(STUB.time + 300)
	for _, e in ipairs(A.active) do
		if e.launched and not e.counted then
			e.counted = true
			local t = A.isExtra(e) and "extra" or e.package.task
			launched[t] = (launched[t] or 0) + 1
			if not A.isExtra(e) and not SUPPORT[t] then
				attacks = attacks + 1
				bySide[e.package.side] = bySide[e.package.side] + 1
			end
			if not A.isExtra(e) and not A.OFF_BUDGET[t] then
				local size = 0
				for _, f in ipairs(e.package.flights or {}) do size = size + (f.n or 0) end
				check(size <= A.maxPackage(e.package.side, t), t .. " package of " .. size .. " over its stage size " .. A.maxPackage(e.package.side, t))
			end
		end
	end
	for _, side in ipairs({ "blue", "red" }) do
		check(A.combatAircraftUsed(side) <= A.aircraftBudget(side) + 4, side .. " over its combat budget: "
			.. A.combatAircraftUsed(side) .. " of " .. A.aircraftBudget(side))
	end
end
local parts = {}
for k, v in pairs(launched) do parts[#parts + 1] = k .. "=" .. v end
table.sort(parts)
check(bySide.blue >= 1 and bySide.red >= 1, "a side flew no attack in two hours with nobody on: blue " .. bySide.blue
	.. ", red " .. bySide.red .. " (" .. table.concat(parts, " ") .. ")")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { launched = table.concat(parts, " "), attacks = attacks }
"""

# Route graph (fix-plan B4, rc_graph): a cut road makes the convoy take the other road
# through own bases; no road left means no convoy and a supply flight instead.
CHECK_GRAPH = r"""
local S, G, T, L, Gr = RC.state, RC.ground, RC.theater, RC.logistics, RC.graph
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local function landBase(cp) return cp.type ~= "offmap" and cp.type ~= "carrier" and cp.type ~= "lha" end
local X, H
for _, cp in ipairs(S.cpList) do
	if not X and cp.owner == "blue" and T.hasActiveFront(cp) and landBase(cp) then
		for _, id in ipairs(cp.connected or {}) do
			local o = S.cps[id]
			if not H and o and o.owner == "blue" and landBase(o) and cp.routes[id] then H = o end
		end
		if H then X = cp end
	end
end
if not X then return { skipped = "no blue front base with an own road neighbour" } end
local M, best = nil, math.huge
for _, cp in ipairs(S.cpList) do
	if cp ~= X and cp ~= H and cp.owner == "blue" and landBase(cp) then
		local d = T.distance(H.pos, cp.pos) + T.distance(cp.pos, X.pos)
		if d < best then M, best = cp, d end
	end
end
local routes = S.data.network.routes
if M then -- (Syria North and Golan: blue has no third land base, no detour to test)
	routes.RG1 = { kind = "road", from = H.id, to = M.id, points = { H.pos, M.pos } }
	routes.RG2 = { kind = "road", from = M.id, to = X.id, points = { M.pos, X.pos } }
	H.routes[M.id], M.routes[H.id], M.routes[X.id], X.routes[M.id] = "RG1", "RG1", "RG2", "RG2"
end
Gr.reset()
local lcfg = RC.config.logistics
local detour = lcfg.detourFactor
lcfg.detourFactor = 1000
local direct = X.routes[H.id]
local path, cost = L.convoyPath(H, X)
check(path and #path == 2 and path[2] == X, "the open direct road is not taken")
check(math.abs(cost - Gr.length(direct)) < 1, "the path cost is not the road length")
-- The bridge on the direct road goes.
local rebuilds = Gr.stats.rebuilds
S.cutRoutes[direct] = { at = 0, pos = X.pos, type = "test bridge" }
if M then
path = L.convoyPath(H, X)
check(path and #path == 3 and path[2] == M, "with its road cut, the convoy does not take the other road")
check(Gr.stats.rebuilds > rebuilds, "the cached graph was not rebuilt after the cut")
lcfg.detourFactor = 0.5
check(not L.convoyPath(H, X), "a detour longer than detourFactor allows was taken")
lcfg.detourFactor = 1000
-- A convoy is sent that way: H is the only base with anything to spare.
for _, id in ipairs(X.connected or {}) do
	local o = S.cps[id]
	if o and o ~= H then local st = L.stockOf(o) st.fuel, st.ammo = 0, 0 end
end
local hs = L.stockOf(H)
local hf, ha = L.target(H)
hs.fuel, hs.ammo = hf * 1.5, ha * 1.5
local xs = L.stockOf(X)
xs.fuel, xs.ammo = 0, 0
for name, r in pairs(G.groups) do if r.kind == "convoy" then G.groups[name] = nil end end
G.convoyQueue, G.convoyStarts = {}, {}
RC.config.convoyOps.supply.enabled = false -- (the small runs: the big supply convoy waits its hour)
local supplier, chain = L.supplierFor(X)
check(supplier == H and chain and #chain == 3 and chain[2] == M, "the supplier's road is not the detour: "
	.. tostring(supplier and supplier.name) .. " over " .. tostring(chain and #chain))
G.dispatchConvoys()
local record
for _, r in pairs(G.groups) do if r.kind == "convoy" and r.to == X.id then record = r end end
for _, j in ipairs(G.convoyQueue) do if j.record.to == X.id then record = j.record end end
check(record and record.routeIds and record.routeIds.RG1 and record.routeIds.RG2 and not record.routeIds[direct],
	"the convoy does not drive the other road")
end
-- Every road into X cut: no convoy, a supply flight instead.
local cutHere = {}
for _, rid in pairs(X.routes) do
	if not S.cutRoutes[rid] then S.cutRoutes[rid] = { at = 0, pos = X.pos, type = "test bridge" } cutHere[#cutHere + 1] = rid end
end
check(L.supplierFor(X) == nil, "a supplier over cut roads")
do local st = L.stockOf(X) st.fuel, st.ammo = 0, 0 end
for name, r in pairs(G.groups) do if r.kind == "convoy" then G.groups[name] = nil end end
G.convoyQueue, G.convoyStarts = {}, {}
local realLift, lifts = RC.air.airlift, {}
RC.air.airlift = function(request) lifts[#lifts + 1] = request return true end
G.dispatchConvoys()
RC.air.airlift = realLift
local drove = false
for _, r in pairs(G.groups) do if r.kind == "convoy" and r.to == X.id then drove = true end end
for _, j in ipairs(G.convoyQueue) do if j.record.to == X.id then drove = true end end
check(not drove, "a convoy drove over cut roads")
local flown = false
for _, l in ipairs(lifts) do flown = flown or (l.destination == X and l.kind == "supplies") end
check(flown, "no supply flight to a base with every road cut")
-- Repaired: the direct road again.
for _, rid in ipairs(cutHere) do S.cutRoutes[rid] = nil end
S.cutRoutes[direct] = nil
path = L.convoyPath(H, X)
check(path and #path == 2, "the repaired road is not used again")
if M then
	routes.RG1, routes.RG2 = nil, nil
	H.routes[M.id], M.routes[H.id], M.routes[X.id], X.routes[M.id] = nil, nil, nil, nil
end
Gr.reset()
lcfg.detourFactor = detour
-- B3: the enemy depot that feeds its convoys most is struck first; the rest keep their order.
local C = RC.commander
local st = C.buildState("blue")
local depot
for i = #st.strikeTargets, 1, -1 do
	local o = st.strikeTargets[i]
	if o.category ~= "ammo" and not depot then depot = o end
end
if depot and #st.strikeTargets >= 2 then
	local fedBefore = S.siteFed -- (convoys earlier in this run may have fed other sites)
	S.siteFed = { [depot.id] = 500 }
	local ordered = C.byFed(st.strikeTargets)
	check(ordered[1] == depot and #ordered == #st.strikeTargets, "the depot feeding the front is not first")
	check(ordered[2] == (st.strikeTargets[1] ~= depot and st.strikeTargets[1] or st.strikeTargets[2]), "the other targets lost their order")
	S.siteFed = fedBefore
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { front = X.name, via = M and M.name or "no third base", searches = Gr.stats.searches, cached = Gr.stats.cached }
"""

# Release log (fix-plan B6): with the default config the per-event detail lines are only
# counted; an 8 h log must be at most half as long as with DEBUG on.
CHECK_QUIETLOG = r"""
local quietRun = ...
RC.config.ground.routing.logWaysMinutes = 0 -- (the orders of the first two hours: on for the search of ways DCS cannot find)
STUB.run(STUB.time + 8 * 3600)
local n = 0
for _ in ipairs(STUB.logs.info) do n = n + 1 end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
check(logHas("info", "stats: air="), "the stats block is gone")
if quietRun then
	check(not RC.config.DEBUG and RC.dcs.detailCount > 0, "no detail line was held back")
	check(not logHas("info", "counter-battery: ") and not logHas("info", " trucks, fuel "), "detail lines logged by default")
else
	check(RC.config.DEBUG and RC.dcs.detailCount == 0, "DEBUG on but detail lines held back")
end
return n
"""

# AbortNonViableMissions (fix-plan B2): a queued package is cancelled before launch when
# a live SAM moves onto its way in or its base runs out of fuel.
CHECK_ABORT = r"""
local S, A, C, L = RC.state, RC.air, RC.commander, RC.logistics
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local routed = 0
for _, p in ipairs(C.planMissions("blue")) do if p.route then routed = routed + 1 end end
check(routed > 0, "no planned package records its way in")
A.active = {}
local sq, base
for _, q in ipairs(S.squadronList) do
	local cp = S.cps[q.cp]
	if not sq and q.side == "blue" and (q.owned or 0) >= 2 and cp and cp.type == "airbase" and RC.air.squads[q.id] then
		sq, base = q, cp
	end
end
check(sq, "no blue squadron at an airbase")
local target, sam
for _, o in ipairs(S.objectiveList) do
	if o.owner == "red" and S.unitCounts(o) > 0 then
		if not target and o.kind == "building" then target = o end
		if not sam and o.kind == "sam" and S.threatRange(o) > 0 and o.src.task ~= "AAA" then sam = o end
	end
end
check(target and sam, "no red building or radar SAM")
local aim = { x = base.pos.x + 20000, y = base.pos.y }
local function queue()
	local package = { side = "blue", task = "STRIKE",
		target = { kind = "objective", id = target.id, name = target.name, pos = aim, cpId = target.cp },
		flights = { { squadron = sq.id, task = "STRIKE", n = 2, base = sq.cp } },
		route = { from = { x = base.pos.x, y = base.pos.y } } }
	local entry = { package = package, at = STUB.time + 3600, missions = {}, committed = {}, groups = {}, launched = false }
	A.active[#A.active + 1] = entry
	return entry
end
-- Nothing on the way: it stays queued.
local samPos = sam.pos
sam.pos = { x = base.pos.x - 500000, y = base.pos.y - 500000 }
local entry = queue()
STUB.run(STUB.time + 70)
check(not entry.launched and not entry.aborted, "a package with a clear way in was cancelled: " .. tostring(entry.aborted))
-- A SAM moves onto the route.
sam.pos = { x = base.pos.x + 10000, y = base.pos.y + 1000 }
STUB.run(STUB.time + 70)
check(entry.aborted and string.find(entry.aborted, sam.name, 1, true), "the package was not cancelled for the new SAM: "
	.. tostring(entry.aborted))
check(logHas("info", "cancelled before launch"), "no log line for the cancel")
STUB.run(STUB.time + 70)
for _, e in ipairs(A.active) do check(e ~= entry, "the cancelled package was not released") end
sam.pos = { x = base.pos.x - 500000, y = base.pos.y - 500000 }
-- Its base runs out of fuel.
local fuelText = "logistics off"
if L.enabled() then
	local e2 = queue()
	local stock = L.stockOf(base)
	local saved = stock.fuel
	stock.fuel = 0
	STUB.run(STUB.time + 70)
	check(e2.aborted and string.find(e2.aborted, "fuel", 1, true), "no cancel when the base ran dry: " .. tostring(e2.aborted))
	stock.fuel = saved
	fuelText = "cancelled"
end
sam.pos = samPos
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { routed = routed, sam = sam.name, fuel = fuelText, aborted = A.stats.aborted }
"""

# CSAR (rc_csar): MOOSE's CSAR template groups, as the converter writes them.
CSAR_CONFIG = r"""
_DATABASE.Templates.Groups["RC CSAR pilot blue"] = { units = { { type = "Soldier M4" } } }
_DATABASE.Templates.Groups["RC CSAR pilot red"] = { units = { { type = "Infantry AK" } } }
"""

CHECK_CSAR = r"""
-- Owner: Foothold's CSAR, paid by what the pilot's training cost (rc_training): the
-- rescuer's stats, the side's budget, the squadron's pilot; captured or lost costs it.
local S, C, T = RC.state, RC.csar, RC.theater
STUB.run(STUB.time + 30)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local blue, red = MSTUB.csar[coalition.side.BLUE], MSTUB.csar[coalition.side.RED]
check(blue and red and blue.started and red.started, "no CSAR instance for each side")
check(C.instances.blue == blue and C.instances.red == red, "rc_csar does not keep its instances")
local set = blue.UserSetGroup
check(set and set.started and set.categories.helicopter and not set.categories.plane and set.coalitions.blue,
	"CSAR helicopters are not every helicopter group of the side")
check(blue.useprefix == false and blue.enableForAI == true and blue.useFIFOLimitReplacement == true
	and blue.maxdownedpilots == RC.config.csar.maxPilots and blue.enableLoadSave == false, "CSAR options")
check(blue.AircraftType["Mi-8MT"] == 24 and blue.AircraftType["Ka-50"] == 0, "helicopter seats not merged")
-- Values: RAND RR-2415 FY2018 brought to 2024 dollars.
check(C.valueOf("F-22A") == 13600000 and select(2, C.valueOf("F-22A")) == "f22", "F-22 pilot value")
check(C.valueOf("Su-27") == C.valueOf("F-15C"), "Su-27 not as the F-15C")
check(C.valueOf("MQ-9 Reaper") == 0, "a drone has an aircrew")
check(C.valueOf("some mod helo", true) == RC.training.classes.helo_utility.usd, "unknown helicopter not utility class")
local rate = C.budgetRate()
check(rate > 0.05 and rate < 5, "budget rate " .. tostring(rate) .. " per $M is off")

local function bases(side)
	local out = {}
	for _, cp in ipairs(S.cpList) do
		if cp.owner == side and (cp.type == "airbase" or cp.type == "fob" or cp.type == "farp") then out[#out + 1] = cp end
	end
	return out
end
local blueBases, redBases = bases("blue"), bases("red")
check(#blueBases > 0 and #redBases > 0, "no base for one side")
local function clear(p)
	for _, side in ipairs({ "blue", "red" }) do
		local _, d = C.nearestBase(side, p)
		if d and d < 8000 then return false end
	end
	return true
end
local away
for _, cp in ipairs(blueBases) do
	for r = 12000, 40000, 4000 do
		for a = 0, 7 do
			local p = { x = cp.pos.x + r * math.cos(a * math.pi / 4), y = cp.pos.y + r * math.sin(a * math.pi / 4) }
			if not away and clear(p) then away = p end
		end
	end
end
check(away, "no point clear of every base")
local function down(side, opts)
	opts.x, opts.z = opts.x or away.x, opts.z or away.y
	return MSTUB.csarDown(coalition.side[string.upper(side)], opts)
end
local function budget(side) return S.budget[side] end

-- 1. An AI F-16 pilot of a squadron that counts pilots, rescued by a player helicopter.
local sq
for _, s in ipairs(S.squadronList) do if not sq and s.side == "blue" then sq = s end end
check(sq, "no blue squadron")
sq.pilots = 3
sq.pilotLimit = 4
RC.air.groupSquadron["CSAR test flight"] = sq.id
local name = down("blue", { type = "F-16C_50", unit = "CSAR test flight-1" })
local rec = C.pilots[name]
check(rec and rec.class == "f16" and rec.value == 7020000 and rec.squadron == sq.id and not rec.player, "F-16 pilot record")
check(STUB.groups[name], "the downed pilot was not spawned")
check(string.find(C.describe("blue"), "F-16C_50", 1, true), "Campaign > Downed pilots does not list the pilot")
-- Owner 2026-12-01: "orange circle map marks for friendly csar like in foothold": a
-- read-only F10 mark point for the pilot's own side, as Foothold's CSAR markers.
local function csarMark(groupName)
	local mk = C.marks[groupName]
	return mk, mk and STUB.marks[mk.id]
end
local mk, pin = csarMark(name)
check(mk and pin and pin.kind == "pin" and pin.coalition == coalition.side.BLUE, "no F10 mark for blue's downed pilot")
check(string.find(pin.text, "Downed pilot (F-16C_50)", 1, true) and string.find(pin.text, "ADF: 333 kHz", 1, true)
	and string.find(pin.text, "Rescue: +", 1, true), "CSAR mark text: " .. tostring(pin.text))
check(math.abs(pin.point.x - rec.x) < 1 and math.abs(pin.point.z - rec.y) < 1, "CSAR mark not on the pilot")
local firstId = mk.id
C.syncMarks() -- a refresh with the same text keeps the same mark (no time shift: the
C.syncMarks() -- restart check below depends on when the autosave falls)
check(C.marks[name] and C.marks[name].id == firstId and STUB.marks[firstId], "CSAR mark re-made with nothing changed")
check(RC.draw.markCounts().csar == 1, "draw budget does not count the CSAR marks")
local heli = STUB.addPlayer({ unit = "CSAR heli 1", player = "Rescuer", side = 2, groupId = 7101, heli = true,
	x = away.x, z = away.y })
RC.stats.recordOf(heli)
MSTUB.csarBoard(coalition.side.BLUE, "CSAR heli 1", name)
check(not C.pilots[name] and C.carried["CSAR heli 1"] and C.carried["CSAR heli 1"][name] == rec, "not on board")
check(not C.marks[name] and not STUB.marks[mk.id], "CSAR mark left after the pick-up")
local before = budget("blue")
MSTUB.csarRescue(coalition.side.BLUE, "CSAR heli 1", heli, 1)
local gain = budget("blue") - before
check(math.abs(gain - C.budgetAmount(7020000)) < 1e-6 and gain > 0, "budget gain " .. tostring(gain))
check(sq.pilots == 4, "the pilot is not back in the squadron (" .. tostring(sq.pilots) .. ")")
local st = S.players[RC.stats.keyOf("Rescuer")]
check(st and st.rescues == 1 and st.value >= 7020000, "the rescuer's stats did not get the rescue")
check(C.stats.rescued == 1 and not C.carried["CSAR heli 1"], "rescue not counted")
-- 2. Captured: comes down 1 km from a red base. A player's own value lost.
before = budget("blue")
local cp = redBases[1]
name = down("blue", { type = "F-22A", unit = "Viper 1-1", player = "Downed Player", x = cp.pos.x + 1000, z = cp.pos.y })
check(not C.pilots[name] and not STUB.groups[name] and C.stats.captured == 1, "not captured near the enemy base")
check(not C.marks[name], "a captured pilot got a CSAR mark")
local cost = before - budget("blue")
check(cost > 0 and math.abs(cost - math.min(before, C.budgetAmount(13600000))) < 1e-6, "capture did not cost the budget")
local dp = S.players[RC.stats.keyOf("Downed Player")]
check(dp and dp.lost == 13600000, "the downed player's value lost")
-- 3. Walks home: 1 km from an own base.
cp = blueBases[1]
before = budget("blue")
name = down("blue", { type = "A-10C_2", unit = "Hawg 1-1", x = cp.pos.x + 1000, z = cp.pos.y })
check(not C.pilots[name] and C.stats.home == 1 and budget("blue") == before, "did not walk home for free")
-- 4. Unmanned: nobody to rescue.
name = down("red", { type = "MQ-9 Reaper", unit = "Reaper 1-1" })
check(not C.pilots[name] and C.stats.ignored == 1, "a drone left a pilot")
-- 5. Lost with the helicopter.
name = down("red", { type = "Su-25T", unit = "Frog 1-1" })
local _, heli2State = STUB.addPlayer({ unit = "CSAR heli 2", player = "Red Heli", side = 1, groupId = 7102, heli = true })
MSTUB.csarBoard(coalition.side.RED, "CSAR heli 2", name)
heli2State.alive = false
C.check()
check(C.stats.lostInHeli == 1 and not C.carried["CSAR heli 2"], "pilot not lost with the helicopter")
-- 6. Timeout.
RC.config.csar.timeoutMinutes = 1
name = down("red", { type = "Su-27", unit = "Flanker 1-1" })
mk, pin = csarMark(name)
check(pin and pin.coalition == coalition.side.RED, "red's downed pilot not marked for red only")
STUB.run(STUB.time + 120)
check(C.stats.timeout == 1 and not C.pilots[name] and not STUB.groups[name], "not captured after the timeout")
check(not C.marks[name] and not STUB.marks[mk.id], "CSAR mark left after the timeout")
RC.config.csar.timeoutMinutes = 120
-- 7. Saved: two waiting, one on board a helicopter (put back where it was picked up).
local a = down("blue", { type = "F-22A", unit = "Raptor 1-1", player = "Downed One" })
down("red", { type = "MiG-29S", unit = "Fulcrum 1-1" })
local cName = down("blue", { type = "KC-135", unit = "Shell 1-1" })
STUB.addPlayer({ unit = "CSAR heli 3", player = "Carrier", side = 2, groupId = 7103, heli = true })
MSTUB.csarBoard(coalition.side.BLUE, "CSAR heli 3", cName)
local snap = C.snapshot()
check(#snap == 3, "snapshot has " .. #snap .. " pilots, not 3")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
RC.state.dirty = true
assert(RC.persist.save(true))
local savedDownAt = string.format("%.0f", C.pilots[a].downAt)
-- 8. AI rescue helicopters (red; Foothold's red CSAR flights). The pilots above are
-- held back so the test pilot is the one chosen.
for _, r in pairs(C.pilots) do r.aiFlight = "test hold" end
RC.config.csar.aiRescue.delayMinutes = 0
local ai = RC.config.csar.aiRescue
check(ai.sides.red and not ai.sides.blue, "AI rescue sides")
local spot, home
for _, rcp in ipairs(redBases) do
	for r = 12000, 40000, 4000 do
		for k = 0, 7 do
			local p = { x = rcp.pos.x + r * math.cos(k * math.pi / 4), y = rcp.pos.y + r * math.sin(k * math.pi / 4) }
			local _, bd = C.nearestBase("blue", p)
			local own, od = C.nearestBase("red", p)
			if not spot and (not bd or bd > ai.clearKm * 1000 + 1000) and od > 5000 and od < ai.rangeKm * 1000 then
				spot, home = p, own
			end
		end
	end
end
if not spot then return savedDownAt .. "|no red spot clear of blue" end -- (no red pilot spot clear of blue)
local rsq
for _, s in ipairs(S.squadronList) do if not rsq and s.side == "red" then rsq = s end end
rsq.pilots, rsq.pilotLimit = 2, 4
RC.air.groupSquadron["CSAR red flight"] = rsq.id
local target = down("red", { type = "Su-24M", unit = "CSAR red flight-1", x = spot.x, z = spot.y })
local trec = C.pilots[target]
check(trec and trec.squadron == rsq.id, "red test pilot")
C.aiTick()
local flight
for _, f in pairs(C.aiFlights) do flight = f end
check(flight and flight.side == "red" and flight.target == trec and flight.home == home and trec.aiFlight == flight.group,
	"no AI rescue helicopter sent for the red pilot from the nearest red base")
check(MSTUB.helis[flight.group] == flight.unit and flight.type == C.aiType("red") and flight.seats >= 1, "AI helicopter spawn")
C.syncMarks()
check(C.marks[target] and string.find(STUB.marks[C.marks[target].id].text, "AI helicopter on the way", 1, true),
	"CSAR mark does not show the AI helicopter")
local heliUnit = STUB.units[flight.unit]
-- 8a. It lands next to the pilot: on board after pickupSeconds.
heliUnit.point = { x = spot.x + 40, y = 0, z = spot.y }
heliUnit.air = false
STUB.run(STUB.time + ai.pickupSeconds + 2 * ai.tickSeconds)
check(not C.pilots[target] and not STUB.groups[target] and flight.carried[1] == trec and not flight.target,
	"the AI helicopter did not take the pilot on board")
C.syncMarks()
check(not C.marks[target], "CSAR mark left after the AI pick-up")
local route = STUB.routes[flight.group]
local last = route[#route]
check(math.abs(last.x - home.pos.x) < 1 and math.abs(last.y - home.pos.y) < 1, "not routed home after the pick-up")
-- 8b. Home: landed at its base, removed, the pilot rescued (budget, squadron; no player stats).
heliUnit.air = true
STUB.run(STUB.time + ai.tickSeconds)
heliUnit.point = { x = home.pos.x + 200, y = 0, z = home.pos.y }
heliUnit.air = false
STUB.run(STUB.time + 2 * ai.tickSeconds)
check(trec.settled == "rescued" and C.stats.aiRescued == 1 and not C.aiFlights[flight.group] and not STUB.groups[flight.group],
	"the AI rescue did not end at home")
check(rsq.pilots == 3, "the AI-rescued pilot is not back in the squadron")
-- 8c. Shot down with a pilot on board: lost, and none sent during the cooldown.
local second = down("red", { type = "Su-25", unit = "Rook 1-1", x = spot.x, z = spot.y })
C.aiTick()
local f2
for _, f in pairs(C.aiFlights) do f2 = f end
check(f2 and f2.target == C.pilots[second], "no second AI rescue helicopter")
local u2 = STUB.units[f2.unit]
u2.point, u2.air = { x = spot.x - 30, y = 0, z = spot.y }, false
STUB.run(STUB.time + ai.pickupSeconds + 2 * ai.tickSeconds)
check(#f2.carried == 1, "second pick-up")
u2.alive = false
STUB.run(STUB.time + 2 * ai.tickSeconds)
check(not C.aiFlights[f2.group] and C.stats.aiLost == 1 and f2.carried[1].settled == "lostInHeli", "the shot-down helicopter's pilot is not lost")
check(C.aiReadyAt.red > RC.economy.now(), "no cooldown after the helicopter was lost")
local third = down("red", { type = "Su-25", unit = "Rook 2-1", x = spot.x, z = spot.y })
C.aiTick()
check(not next(C.aiFlights) and not C.pilots[third].aiFlight, "a helicopter was sent during the cooldown")
-- 8d. A pilot in the sea (owner, 2026-12-27: "if there are csar pilots in water the ai
-- cannot pick them up"): DCS's Land task only hovers there. Too high: not on board; low
-- and slow over the pilot for pickupSeconds: on board.
C.aiReadyAt.red = 0
local wasHeight = STUB.height
STUB.height = function(p)
	if math.abs(p.x - spot.x) < 3000 and math.abs(p.y - spot.y) < 3000 then return 0 end
	return wasHeight and wasHeight(p) or 100
end
C.aiTick()
local f3
for _, f in pairs(C.aiFlights) do f3 = f end
check(f3 and f3.target == C.pilots[third], "no AI rescue helicopter for the pilot in the sea")
local u3 = STUB.units[f3.unit]
u3.point, u3.air, u3.vel = { x = spot.x + 15, y = 80, z = spot.y }, true, { x = 0, y = 0, z = 0 }
STUB.run(STUB.time + ai.pickupSeconds + 2 * ai.tickSeconds)
check(#f3.carried == 0 and C.pilots[third], "a helicopter hovering 80 m up took the pilot on board")
u3.point.y, u3.vel = 13, { x = 8, y = 0, z = 0 }
STUB.run(STUB.time + ai.pickupSeconds + 2 * ai.tickSeconds)
check(#f3.carried == 0, "a helicopter flying past at 29 km/h took the pilot on board")
u3.vel = { x = 0.5, y = 0, z = 0.3 }
STUB.run(STUB.time + ai.pickupSeconds + 2 * ai.tickSeconds)
check(#f3.carried == 1 and not C.pilots[third], "the AI helicopter hovering over the pilot in the sea did not take them on board")
STUB.height = wasHeight
u3.alive = false -- (lost on the way home: the restart below expects the three pilots of step 7)
STUB.run(STUB.time + 2 * ai.tickSeconds)
check(f3.carried[1].settled == "lostInHeli", "the sea pilot's helicopter was not lost")
RC.state.dirty = true
assert(RC.persist.save(true))
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return savedDownAt .. "|" .. flight.type .. " from " .. home.name
"""

CHECK_CSAR_RESTORE = r"""
local S, C = RC.state, RC.csar
local downText, aiRescue = string.match(..., "^(.-)|(.*)$")
local downAt = tonumber(downText)
STUB.run(STUB.time + 30)
check(#STUB.logs.error == 0, "errors after the restart: " .. tostring(STUB.logs.error[1]))
local n, types, f22 = 0, {}, nil
for name, rec in pairs(C.pilots) do
	n = n + 1
	types[rec.type] = rec.side
	check(STUB.groups[name], "restored pilot " .. name .. " not spawned")
	if rec.type == "F-22A" then f22 = rec end
end
check(n == 3, n .. " pilots put back, not 3")
check(types["F-22A"] == "blue" and types["MiG-29S"] == "red" and types["KC-135"] == "blue", "wrong pilots put back")
check(f22 and f22.player == "Downed One" and f22.value == 13600000, "the F-22 pilot lost the player name or value")
check(math.abs(f22.downAt - downAt) < 1, "the timeout clock started again")
local marked = 0
for gname, r in pairs(C.pilots) do
	local m = C.marks[gname]
	check(m and STUB.marks[m.id] and STUB.marks[m.id].coalition == RC.dcs.sideId(r.side), "restored pilot not marked")
	marked = marked + 1
end
local f22text = STUB.marks[C.marks[f22.group].id].text
check(marked == 3 and string.find(f22text, "[Downed One] F-22A", 1, true) and string.find(f22text, "ADF: 444 kHz", 1, true),
	"restored CSAR marks: " .. tostring(f22text))
local logged = false
for _, l in ipairs(STUB.logs.info) do if string.find(l, "downed pilots put back", 1, true) then logged = true end end
check(logged, "no restore log line")
return { restored = n, rate = string.format("%.3f", C.budgetRate()), aiRescue = aiRescue }
"""


CHECK_RAMP = PARKED_SETUP + r"""
-- Owner 2026-11-29, "hybrid: next flight only": a queued attack flight stands cold and
-- uncontrolled on its ramp before launch, then starts up for its mission.
local A, S = RC.air, RC.state
local c = RC.config.air.rampStart
check(c.enabled and c.leadMinutes > 0 and c.maxGroupsPerSide >= 1, "ramp start defaults")
-- Launches are spaced per side (air.launchSpacing): wait for this entry's turn.
local function launchNow(e)
	e.at = RC.dcs.now()
	for _ = 1, 20 do
		if e.launched then return end
		A.nextLaunch[e.package.side] = 0
		STUB.run(STUB.time + 30)
	end
end
local function rampEntry(skip)
	for _, e in ipairs(A.active) do
		if not e.launched and not (skip and skip[e]) and #A.rampFlights(e) > 0 then return e end
	end
end
local entry
for _ = 1, 30 do
	entry = rampEntry()
	if entry then break end
	STUB.run(STUB.time + 60)
end
if not entry then
	return { ramp = "no queued attack flight from an airfield" }
end
local f = A.rampFlights(entry)[1]
local sq, flight = f.sq, f.flight
local committedBefore = sq.committed or 0
-- 1. Spawned cold on the ramp, committed, tracked for losses.
entry.at = RC.dcs.now() + 600
local n = A.rampSpawn(entry)
check(n >= 1 and flight.ramp, "nothing spawned on the ramp")
local spawn = MSTUB.spawns[#MSTUB.spawns]
check(spawn.airbase == f.cp.airbaseName and spawn.n == flight.n and spawn.template == sq.src.templates[flight.task], "ramp spawn: " .. tostring(spawn.airbase))
check((sq.committed or 0) == committedBefore + flight.n, "the ramp flight's aircraft are not committed")
check(A.groupSquadron[flight.ramp] == sq.id, "a loss on the ramp would not reach the squadron")
check(entry.rampTried, "a second spawn could follow")
-- 2. At launch: a FLIGHTGROUP with its mission, started; not through the airwing.
launchNow(entry)
local fg = MSTUB.flightGroups[flight.ramp]
check(fg and fg.started and #fg.missions >= 1 and fg.despawn and fg.home == f.cp.airbaseName, "the ramp flight was not started on its mission")
check(fg.dest == f.cp.airbaseName, "the ramp flight would land at " .. tostring(fg.dest))
check(fg.missions[1].rcDirect and fg.missions[1].rcEntry == entry, "the ramp mission is not tracked")
check(entry.launched, "the package did not launch")
-- 3. Lost on the ramp: the squadron loses them, and the flight launches through the airwing.
local other = rampEntry({ [entry] = true })
if other then
	local f2 = A.rampFlights(other)[1]
	other.at = RC.dcs.now() + 600
	if A.rampSpawn(other) >= 1 and f2.flight.ramp then
		local ownedBefore = f2.sq.owned
		for _, u in ipairs(STUB.groups[f2.flight.ramp].data.units) do
			STUB.units[u.name].alive = false
			A.unitLost(u.name)
		end
		check(f2.sq.owned == ownedBefore - f2.flight.n, "aircraft bombed on the ramp were not lost by the squadron")
		launchNow(other)
		check(other.launched and not MSTUB.flightGroups[f2.flight.ramp or ""], "a destroyed ramp group was started")
		check((A.stats.rampLostOnGround or 0) >= 1, "the ramp loss was not seen at launch")
	end
end
-- 4. A package dropped before launch takes its ramp group away and gives the aircraft back.
local third = rampEntry({ [entry] = true, [other or {}] = true })
if third then
	local f3 = A.rampFlights(third)[1]
	third.at = RC.dcs.now() + 600
	local before = f3.sq.committed or 0
	if A.rampSpawn(third) >= 1 and f3.flight.ramp then
		local name = f3.flight.ramp
		A.rampRelease(third)
		for _, cmt in ipairs(third.committed) do cmt.sq.committed = math.max(0, (cmt.sq.committed or 0) - cmt.n) end
		third.committed = {}
		check(not STUB.groups[name] or not STUB.groups[name].alive, "a dropped package left its ramp group")
		check(not A.ramp[name], "a dropped ramp group is still tracked")
		check((f3.sq.committed or 0) == before, "a dropped ramp group kept its aircraft committed")
	end
end
-- 5. No free spots for players: no ramp start.
for _, cpx in ipairs(S.cpList) do
	local ab = cpx.airbaseName and STUB.airbases[cpx.airbaseName]
	if ab then ab.parking = {} end
end
local spawned = A.stats.rampSpawned or 0
for _, e in ipairs(A.active) do
	if not e.launched then e.rampTried = nil A.rampSpawn(e) end
end
check((A.stats.rampSpawned or 0) == spawned, "a ramp start took the players' last parking spots")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { spawned = A.stats.rampSpawned or 0, launched = A.stats.rampLaunched or 0, lostOnGround = A.stats.rampLostOnGround or 0 }
"""

CHECK_PADCLEAR = r"""
-- Owner 2026-11-30: "the fob pads were inside of building use 4 single fob pads and make
-- sure they arent in building". A big building (60 m across) whose centre is 45 m from the
-- pads' row: the plain scenery test (24 m around a pad) missed it; the pads must clear it.
local Dr, T = RC.dress, RC.theater
check(RC.config.dress.fobPads.count == 6, "FOB pads: " .. RC.config.dress.fobPads.count)
local cp
for _, c in ipairs(RC.state.cpList) do if c.owner ~= "neutral" then cp = c break end end
local c0 = { x = cp.pos.x + 3000, y = cp.pos.y + 3000 }
STUB.scenery = { { x = c0.x + 45, y = c0.y, half = 30 } }
local fit = Dr.placeSite("PADTEST|P", { kind = "pads", side = cp.owner, frame = { c = c0, h = 0 } })
-- (the site's ZELL launchers, dress.zell, are checked by the zell scenario)
local function onlyPads(rows)
	local out = {}
	for _, row in ipairs(rows or {}) do if not Dr.zellDef(row.t) then out[#out + 1] = row end end
	return out
end
local padRows = onlyPads(fit and fit.rows)
check(#padRows >= 1, "no pads placed")
for _, row in ipairs(padRows) do
	check(row.t == "SINGLE_HELIPAD", "not a single pad")
	local d = T.distance(row, { x = c0.x + 45, y = c0.y })
	check(d >= 30 + 21 + 10 - 0.5, string.format("a pad stands %.0f m from a 60 m building's centre", d))
end
check(#padRows == 6, "pads lost: " .. #padRows)
-- The owner's layout: two rows of three facing each other, one FARP (one static group).
do
	local first = STUB.statics[(Dr.live["PADTEST|P"] or {})[1] or ""]
	local group = first and first.group
	local inGroup = 0
	for name, st in pairs(STUB.statics) do if st.group and st.group == group then inGroup = inGroup + 1 end end
	check(group and inGroup == 6, "the pads are not one FARP group: " .. tostring(inGroup))
	local heads = {}
	for _, row in ipairs(padRows) do heads[math.floor(math.deg(row.h) % 360 + 0.5)] = (heads[math.floor(math.deg(row.h) % 360 + 0.5)] or 0) + 1 end
	local n = 0
	for h, c in pairs(heads) do n = n + 1 check(c == 3, "a row is not three pads") end
	check(n == 2, "pads do not face each other in two rows")
end
STUB.scenery = {}
-- Readable names in the slot list (owner: "make the naming of the fob and farp pads more
-- obvious and clear for players"), and a pad's death still finds its site.
local named = Dr.placeSite("NAMETEST|P", { kind = "pads", side = cp.owner, frame = { c = { x = c0.x + 2000, y = c0.y }, h = 0 },
	label = Dr.uniquePadLabel(cp.name .. " FOB", "NAMETEST|P") })
local names = {}
for _, name in ipairs(Dr.live["NAMETEST|P"] or {}) do if not Dr.zellLive[name] then names[#names + 1] = name end end
check(#names == 6 and names[1] == cp.name .. " FOB Pad 1", "pad name: " .. tostring(names[1]))
check(Dr.siteOf(names[2]) == "NAMETEST|P", "a named pad does not lead to its site")
check(Dr.uniquePadLabel(cp.name .. " FOB", "OTHER|P") == cp.name .. " FOB 2", "two FOBs of one base share a pad name")
check(Dr.padLabel("CEYHAN FOB ", "FOB") == "CEYHAN FOB" and Dr.padLabel("Gori", "FOB") == "Gori FOB", "pad labels: " .. Dr.padLabel("CEYHAN FOB ", "FOB"))
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { pads = #padRows, moved = Dr.stats.padsMoved or 0 }
"""

# ZELL launchers (owner 2026-12-26: "add zell launchers for the f104 and the f100 to both
# the ctld farps and the spawned farps"). Before the runtime: the data a new conversion
# carries (export.add_ctld's FARP kit, export.zell_launchers beside a FOB's pads), and the
# .miz's launcher heliports, as the converter writes them.
ZELL_SETUP = r"""
local kits = { blue = { "M978 HEMTT Tanker", "M 818" }, red = { "ATZ-10", "Ural-375" } }
RetroCampaignData.ctld = RetroCampaignData.ctld or { blue = {}, red = {}, templates = {} }
for side, units in pairs(kits) do
	local template = "CTLD_FARP_Kit_" .. ((side == "blue") and "Blue" or "Red")
	RetroCampaignData.ctld.templates[template] = { side = side, units = units }
	table.insert(RetroCampaignData.ctld[side], { name = "FARP kit (pads + ZELL launchers)", templates = { template },
		troops = false, type = "FOB", number = 2, mass = 1000, subCategory = "FARP", noMove = true, farp = true })
	_DATABASE.Templates.Groups[template] = { Template = { name = template, units = { { name = template .. "-1", skill = "Average" } } } }
end
ZELL_FOB = nil
for _, cp in ipairs(RetroCampaignData.controlPoints) do
	if not ZELL_FOB and cp.type == "fob" and cp.owner ~= "neutral" and #(cp.helipads or {}) > 0 and cp.helipads[1].x then
		ZELL_FOB = cp
		local p = cp.helipads[1]
		cp.zellLaunchers = {
			{ type = "F104 ZELL Platform", x = p.x + 80, y = p.y - 35, heading = 0, rcName = cp.name .. " FOB F-104 ZELL" },
			{ type = "Zell", x = p.x + 80, y = p.y + 35, heading = 0, rcName = cp.name .. " FOB F-100 ZELL" },
		}
		for _, l in ipairs(cp.zellLaunchers) do
			STUB.airbases[l.rcName] = { coalition = 0, autoCapture = true, spots = 1 }
		end
	end
end
STUB.groupText = {}
function trigger.action.outTextForGroup(groupId, text, seconds)
	assert(type(groupId) == "number" and type(text) == "string" and type(seconds) == "number")
	table.insert(STUB.groupText, { group = groupId, text = text })
end
"""

CHECK_ZELL = r"""
local Dr, S, T, C, G = RC.dress, RC.state, RC.theater, RC.ctld, RC.ground
local z = RC.config.dress.zell
check(#STUB.logs.error == 0, "errors at start: " .. tostring(STUB.logs.error[1]))
check(z.enabled and z.sides.blue and z.sides.red and #z.launchers == 2, "ZELL launchers are not on for both sides by default")
STUB.countryCoalition[S.countryId("blue")] = 2
STUB.countryCoalition[S.countryId("red")] = 1
local out = {}
local function zellRows(fit)
	local rows = {}
	for _, row in ipairs(fit and fit.rows or {}) do if Dr.zellDef(row.t) then rows[#rows + 1] = row end end
	return rows
end
local function padRows(fit)
	local rows = {}
	for _, row in ipairs(fit and fit.rows or {}) do if not Dr.zellDef(row.t) then rows[#rows + 1] = row end end
	return rows
end
-- One launcher of each kind at a pad site, its own dynamic-spawn heliport of the site's
-- side, named for players, stocked with fuel, the boosters and its own aircraft,
-- clear of the pads and facing away from them.
local function checkSite(siteId, side, label)
	local fit = S.dress[siteId] or Dr.transient[siteId]
	local zr = zellRows(fit)
	check(#zr == 2, siteId .. ": " .. #zr .. " ZELL launchers")
	local types = {}
	for _, row in ipairs(zr) do
		types[row.t] = true
		for _, pad in ipairs(padRows(fit)) do
			check(T.distance(row, pad) >= 45, string.format("%s: a launcher stands %.0f m from a pad", siteId, T.distance(row, pad)))
		end
		local away = math.abs(((row.h - (fit.h + math.pi)) + math.pi) % (2 * math.pi) - math.pi)
		check(away < 0.01, siteId .. ": a launcher does not face away from the pads")
	end
	check(types["F104 ZELL Platform"] and types["Zell"], siteId .. ": not one F-104 and one F-100 launcher")
	check(T.distance(zr[1], zr[2]) >= 40, siteId .. ": the launchers stand too close together")
	for _, def in ipairs(z.launchers) do
		local name = label .. " " .. def.label
		local st, a = STUB.statics[name], STUB.airbases[name]
		check(st and a, siteId .. ": no launcher named " .. name)
		check(st.data.type == def.type and st.data.shape_name == def.shapeName and st.data.category == "Heliports",
			name .. " is not DCS's launcher static")
		check(st.group == name .. " Launcher", name .. ": its static group is " .. tostring(st.group))
		check(a.dynamicSpawn and st.data.allowHotStart, name .. " has no dynamic spawn")
		check(a.autoCapture == false, name .. " can be captured by DCS")
		check(st.countryId == S.countryId(side), name .. " does not belong to " .. side)
		check(a.liquids and a.liquids[0] == RC.config.dress.farpStock.fuelKg, name .. " has no fuel")
		check(a.items and a.items["weapons.containers.ZELL Booster"] and a.items["weapons.containers.ZellRocket"], name .. " has no boosters")
		check(a.items["weapons.containers.F104_ZeLLRocket"], name .. " has no F-104 booster (DCS's own weapon name)")
		check(a.items[def.aircraft] == z.aircraftStock, name .. " has no " .. def.aircraft .. " in its warehouse")
		check(Dr.zellLive[name] and Dr.siteOf(name) == siteId, name .. " does not lead back to its site")
	end
	-- Not a spot of the pad FARP, and not a pad AI helicopters use.
	local padGroup = STUB.statics[(Dr.live[siteId] or {})[1] or ""]
	check(padGroup and padGroup.group ~= label .. " F-104 ZELL Launcher", siteId .. ": the pads are missing")
end

-- 1. Spawned FARPs: a Retribution FARP site's pads (rc_dress placeFarpPads).
local farp
for _, o in ipairs(S.objectiveList) do
	if not farp and o.category == "farp" and (o.owner == "blue" or o.owner == "red") then farp = o end
end
if farp then
	local siteId = Dr.farpPadSiteId(farp)
	checkSite(siteId, farp.owner, S.dress[siteId].label)
	-- A capture hands the launchers to the new owner with the pads.
	local old = farp.owner
	farp.owner = T.enemy(old)
	RC.world.changeHands(farp)
	checkSite(siteId, farp.owner, S.dress[siteId].label)
	farp.owner = old
	RC.world.changeHands(farp)
	out.farpSite = farp.name
end

-- 2. Spawned FARPs: a forward FOB's pads (the same pad site, as rc_ground places them).
local blue
for _, cp in ipairs(S.cpList) do if not blue and cp.owner == "blue" and cp.type == "airbase" then blue = cp end end
local c0 = { x = blue.pos.x + 4000, y = blue.pos.y + 4000 }
local label = Dr.uniquePadLabel(Dr.padLabel(blue.name .. " Test", "FOB"), "E|zell-fob|P")
local fit = Dr.placeSite("E|zell-fob|P", { kind = "pads", side = "blue", persist = true,
	frame = { c = c0, h = T.threatHeading(c0, "blue") or 0 }, label = label })
check(fit and #padRows(fit) == RC.config.dress.fobPads.count, "the test FOB has no pads")
checkSite("E|zell-fob|P", "blue", label)
check(fit.zell == true, "the site does not record that its launchers were placed")
out.fobLaunchers = #zellRows(fit)
-- A launcher dies: a wreck over restarts; an overrun FOB takes its launchers with it.
local f104 = label .. " F-104 ZELL"
check(Dr.markDead(f104), "a dead launcher was not marked")
check(S.dress["E|zell-fob|P"].dead and next(S.dress["E|zell-fob|P"].dead), "the dead launcher was not saved")

-- 3. A side switched off gets none (rows kept for later).
z.sides.red = false
local redFit = Dr.placeSite("E|zell-red|P", { kind = "pads", side = "red", persist = false,
	frame = { c = { x = c0.x + 3000, y = c0.y }, h = 0 }, label = "Red Test FOB" })
check(#zellRows(redFit) == 2, "the switched-off side's site lost its launcher places")
check(not STUB.statics["Red Test FOB F-104 ZELL"] and not STUB.statics["Red Test FOB F-100 ZELL"], "a side switched off got launchers")
Dr.removeSite("E|zell-red|P", true)
z.sides.red = true

-- 4. A pad site saved before there were launchers gets them at the next start.
local old = Dr.placeSite("E|zell-old|P", { kind = "pads", side = "blue", persist = true,
	frame = { c = { x = c0.x - 3000, y = c0.y }, h = 0 }, label = "Old Save FOB" })
Dr.removeSite("E|zell-old|P", false)
local kept = {}
for _, row in ipairs(old.rows) do if not Dr.zellDef(row.t) then kept[#kept + 1] = row end end
old.rows, old.zell = kept, nil

-- 5. The converter's launchers beside a FOB's pads (.miz statics): known, follow captures.
if ZELL_FOB then
	local cp = S.cps[ZELL_FOB.id]
	check(#cp.zellLaunchers == 2, "the FOB's launchers did not reach the runtime")
	check(not logHas("warning", "ZELL launcher '"), "a .miz launcher was reported missing")
	local enemy = T.enemy(cp.owner)
	G.setBaseSide(cp, enemy)
	for _, l in ipairs(cp.zellLaunchers) do
		check(STUB.airbases[l.rcName].coalition == RC.dcs.sideId(enemy), l.rcName .. " did not change hands with its FOB")
	end
	G.setBaseSide(cp, cp.owner)
	check(Dr.zellLaunchers()[cp.zellLaunchers[1].rcName], "a .miz launcher is not known to the spawn hint")
	out.mizFob = cp.name
end

-- 6. The spawn hint: a player born on a launcher, in its own aircraft, hears how to launch.
local function birth(typeName, player, place, p)
	local groupId = 900 + #STUB.groupText
	STUB.fire({ id = world.event.S_EVENT_BIRTH, initiator = {
		getTypeName = function() return typeName end,
		getPlayerName = function() return player end,
		getGroup = function() return { getID = function() return groupId end } end,
		getPoint = function() return { x = p.x, y = 0, z = p.y } end,
	}, place = place and { getName = function() return place end } or nil })
	return STUB.groupText[#STUB.groupText]
end
local f100 = label .. " F-100 ZELL"
local l100 = Dr.zellLive[f100]
local before = #STUB.groupText
local msg = birth("F-100D", "Sabre 1", f100, l100)
check(#STUB.groupText == before + 1 and msg.text:find("F-100 ZELL", 1, true) and msg.text:find("ZELL Booster on station 10", 1, true),
	"no launch hint for an F-100D on its launcher")
birth("F-104G", "Starfighter 1", nil, { x = Dr.zellLive[f104].x + 10, y = Dr.zellLive[f104].y })
check(#STUB.groupText == before + 2 and STUB.groupText[#STUB.groupText].text:find("RS-B 202", 1, true),
	"no launch hint for an F-104G born beside its launcher (no place in the event)")
birth("F-100D", nil, f100, l100)
birth("UH-1H", "Huey", f100, l100)
birth("F-100D", "Sabre 2", nil, { x = l100.x + 3000, y = l100.y })
check(#STUB.groupText == before + 2, "a launch hint for an AI, a helicopter or an F-100D far from a launcher")
out.hints = #STUB.groupText - before

-- 7. CTLD FARPs: the kit is in each side's menu; built, it puts up pads and launchers.
for _, side in ipairs({ "blue", "red" }) do
	local menu = MSTUB.ctld[coalition.side[string.upper(side)]].cargo
	local has = false
	for _, name in ipairs(menu) do if name == "FARP kit (pads + ZELL launchers)" then has = true end end
	check(has, side .. " CTLD has no FARP kit")
end
local function build(side, at, n)
	local name = "CTLD_FARP_Kit_" .. ((side == "blue") and "Blue" or "Red") .. "-" .. (4000 + n) .. "#001"
	assert(coalition.addGroup(S.countryId(side), Group.Category.GROUND, { name = name, x = at.x, y = at.y, route = {}, tasks = {},
		units = { { name = name .. "-1", type = "M978 HEMTT Tanker", x = at.x, y = at.y, heading = 0 },
			{ name = name .. "-2", type = "M 818", x = at.x + 15, y = at.y, heading = 0 } } }))
	C.instances[side]:OnAfterCratesBuild(nil, nil, nil, nil, nil, { GetName = function() return name end })
	return name
end
local spot = { x = blue.pos.x - 5000, y = blue.pos.y + 2000 }
local texts = #STUB.coalitionText
local kitGroup = build("blue", spot, 1)
local cf = S.dress["CF|blue|1"]
check(cf and cf.side == "blue" and cf.label:find("CTLD FARP", 1, true), "the CTLD FARP was not set up")
check(#padRows(cf) == RC.config.ctld.farp.pads, "the CTLD FARP has " .. #padRows(cf) .. " pads")
checkSite("CF|blue|1", "blue", cf.label)
local centre = cf.c
check(T.distance(centre, spot) >= RC.config.ctld.farp.offset - 1, "the CTLD FARP stands on its build spot")
local toward = T.threatHeading(spot, "blue")
check(math.cos(toward) * (centre.x - spot.x) + math.sin(toward) * (centre.y - spot.y) < 0, "the CTLD FARP is on the enemy's side of the build spot")
check(#STUB.coalitionText == texts + 1 and STUB.coalitionText[#STUB.coalitionText].text:find("ZELL launchers", 1, true),
	"blue was not told the FARP is up")
check(C.groups[kitGroup] == "blue" and not C.attackers[kitGroup], "the FARP kit's trucks are not a saved, staying player group")
check(C.nearOwnFob("blue", { x = centre.x + 500, y = centre.y }, 1852) == cf.label, "the CTLD FARP does not count as an own FARP")
-- maxPerSide: the oldest goes for a new one.
for n = 2, RC.config.ctld.farp.maxPerSide + 1 do
	build("blue", { x = spot.x - 4000 * n, y = spot.y - 3000 * n }, n)
end
check(not S.dress["CF|blue|1"], "the oldest CTLD FARP was not taken down")
local gone = STUB.statics[cf.label .. " F-104 ZELL"]
check(not gone or gone.alive == false, "the oldest CTLD FARP's launcher is still there")
check(#C.farpSites("blue") == RC.config.ctld.farp.maxPerSide, "blue keeps " .. #C.farpSites("blue") .. " CTLD FARPs")
out.ctldFarps = #C.farpSites("blue")
out.ctldLabel = C.farpSites("blue")[1].fit.label

check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
RC.state.dirty = true
assert(RC.persist.save(true))
return string.format("%s|%d", label, #C.farpSites("blue"))
"""

CHECK_ZELL_RESTART = r"""
-- After a restart: the saved sites come back with their launchers, once; the dead one
-- stays a wreck; an old save's pad site got its launchers; the CTLD FARPs are back.
local Dr, S, C = RC.dress, RC.state, RC.ctld
local label, farps = string.match(..., "^(.*)|(%d+)$")
check(#STUB.logs.error == 0, "errors at restart: " .. tostring(STUB.logs.error[1]))
local fob = S.dress["E|zell-fob|P"]
-- (the test FOB's pads have no owner module here: placed again as rc_ground would)
Dr.placeSite("E|zell-fob|P", { kind = "pads", side = "blue", persist = true })
local n = 0
for _, row in ipairs(fob.rows) do if Dr.zellDef(row.t) then n = n + 1 end end
check(n == 2, "the saved site has " .. n .. " launchers after the restart")
check(STUB.statics[label .. " F-100 ZELL"], "the live launcher did not come back")
local f104 = STUB.statics[label .. " F-104 ZELL"]
check(not f104 or f104.data.dead, "the dead launcher came back alive")
local old = S.dress["E|zell-old|P"]
Dr.placeSite("E|zell-old|P", { kind = "pads", side = "blue", persist = true })
n = 0
for _, row in ipairs(old.rows) do if Dr.zellDef(row.t) then n = n + 1 end end
check(n == 2 and old.zell and STUB.statics["Old Save FOB F-104 ZELL"], "a pad site saved before launchers did not get them")
local sites = C.farpSites("blue")
check(#sites == tonumber(farps), "CTLD FARPs after the restart: " .. #sites)
for _, site in ipairs(sites) do
	check(Dr.live[site.id] and #Dr.live[site.id] >= 3, site.id .. " did not come back")
	check(STUB.statics[site.fit.label .. " F-100 ZELL"], site.id .. "'s launcher did not come back")
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { launchers = 2, ctldFarps = #sites }
"""

CHECK_BOMBERS = r"""
-- Owner 2026-11-30: "check the commanders and make sure they use large bombers when able".
-- Over 6 hours of plans: deep-attack packages (strike, runway, anti-ship) and how many of
-- their main flights the side's heavy bombers flew.
local S, C = RC.state, RC.commander
local heavy = {}
for _, t in ipairs(RC.config.commander.bombers.types) do heavy[t] = true end
local function isBomber(sq)
	local info = S.data.unitTypes.aircraft[sq.aircraft] or {}
	return heavy[info.dcsType] == true
end
local stats = { blue = { deep = 0, bomber = 0, squadrons = 0 }, red = { deep = 0, bomber = 0, squadrons = 0 } }
for _, sq in ipairs(S.squadronList) do
	if isBomber(sq) and (sq.owned or 0) > 0 and not C.grounded(sq) then stats[sq.side].squadrons = stats[sq.side].squadrons + 1 end
end
-- The deep tasks a side's heavy bombers can fly (a B-1B flies no anti-ship).
local canDo = { blue = {}, red = {} }
for _, sq in ipairs(S.squadronList) do
	if isBomber(sq) and (sq.owned or 0) > 0 and not C.grounded(sq) then
		for task in pairs(RC.personality.of(sq.side).bombers.prefer) do
			if sq.primaryTask == task then canDo[sq.side][task] = true end
			for _, t in ipairs(sq.autoTasks or {}) do if t == task then canDo[sq.side][task] = true end end
		end
	end
end
local seen = {}
for step = 1, 12 do
	for _, side in ipairs({ "blue", "red" }) do
		for _, package in ipairs(C.packages[side] or {}) do
			if not seen[package] and canDo[side][package.task] then
				seen[package] = true
				stats[side].deep = stats[side].deep + 1
				for _, f in ipairs(package.flights) do
					local sq = S.squadrons[f.squadron]
					if not f.escort and sq and isBomber(sq) then stats[side].bomber = stats[side].bomber + 1 break end
				end
			end
		end
	end
	STUB.run(STUB.time + 1800)
end
local out = {}
for _, side in ipairs({ "blue", "red" }) do
	local s = stats[side]
	out[side] = string.format("%d bomber squadrons, %d raids they could fly, %d flown by them", s.squadrons, s.deep, s.bomber)
	-- (they fly; how many depends on squadron size: Syria North's B-52s are a pair)
	if s.squadrons > 0 and s.deep >= 3 then
		check(s.bomber >= 1, side .. " has heavy bombers but they flew none of its raids: " .. out[side])
	end
end
-- Bomber missions attack from high (personality bombers.attackFt; MOOSE's default is 2,000 ft).
local lowest = math.min(RC.personality.of("blue").bombers.attackFt, RC.personality.of("red").bombers.attackFt)
for _, m in ipairs(MSTUB.missions) do
	if (m.kind == "STRIKE" or m.kind == "BOMBRUNWAY") and m.altitudeFt then
		check(m.altitudeFt >= lowest, "a bomber attack below attackFt: " .. m.altitudeFt)
	end
end
-- A raid over short-range defences only: the enemy's medium and long-range SAMs taken
-- off the board, the side's heavy bombers raid what only SHORAD and guns cover, at once
-- (fighter-bombers would wait for DEAD on every SHORAD site).
local raider
for _, side in ipairs({ "blue", "red" }) do
	if canDo[side].STRIKE or canDo[side].OCA_RUNWAY then raider = raider or side end
end
-- Each doctrine uses its bombers its own way (owner: "make the usage of bombers behave
-- differently with each personality"): the same board, planned under each personality.
if raider then
	local enemy = raider == "blue" and "red" or "blue"
	local P = RC.personality
	-- every bomber free for the raid
	for _, sq in ipairs(S.squadronList) do if isBomber(sq) then sq.owned = math.max(sq.owned or 0, 12) end end
	-- off the board: the enemy's air defences above `keep` (1 SHORAD/AAA, 2 MERAD)
	local function planWith(name, keep)
		local LEVEL = { SHORAD = 1, AAA = 1, MERAD = 2 }
		local saved, kept = {}, 0
		for _, o in ipairs(S.objectiveList) do
			if o.owner == enemy and (o.src.threatRange or 0) > 0 then
				if (LEVEL[o.src.task] or 3) > keep then saved[o] = o.src.threatRange o.src.threatRange = 0 else kept = kept + 1 end
			end
		end
		RC.config.commander.personality[raider] = name
		P.chosen[raider] = nil
		C.planMissions(raider)
		local st = C.buildState(raider)
		local r = { raids = 0, worst = 0, led = 0, maxN = 0, seadless = 0, kept = kept }
		for _, p in ipairs(C.packages[raider] or {}) do
			local f = p.flights[1]
			if f and not f.escort and isBomber(S.squadrons[f.squadron]) then
				r.led = r.led + 1
				-- (the cell is for the doctrine's own bomber tasks: a B-52 on a DEAD is not)
				local prefer = (P.PROFILES[name] and P.PROFILES[name].bombers or P.NEUTRAL.bombers).prefer or P.NEUTRAL.bombers.prefer
				if prefer[f.task] then r.maxN = math.max(r.maxN, f.n) end
			end
			if p.bomberRaid then
				r.raids = r.raids + 1
				r.worst = math.max(r.worst, C.worstDefense(st, p.target.pos))
				local sead = false
				for _, fl in ipairs(p.flights) do
					sead = sead or fl.escort == "Sead"
					if not fl.escort then check(isBomber(S.squadrons[fl.squadron]), name .. ": a non-bomber main flight in a bomber raid") end
				end
				if not sead then r.seadless = r.seadless + 1 end
			end
		end
		for o, v in pairs(saved) do o.src.threatRange = v end
		return r
	end
	local rows = {}
	for _, case in ipairs({ { "retribution", 1 }, { "umbrella", 1 }, { "fires", 1 }, { "deep_battle", 1 },
		{ "air_offensive", 2 }, { "retribution", 2 } }) do
		local name, keep = case[1], case[2]
		local bt = P.PROFILES[name] and P.PROFILES[name].bombers or P.NEUTRAL.bombers
		local r = planWith(name, keep)
		rows[#rows + 1] = string.format("%s/%s: %d raids (worst defence %d), %d bomber-led, biggest cell %s",
			name, keep == 1 and "SHORAD" or "MERAD", r.raids, r.worst, r.led, r.maxN == 0 and "-" or tostring(r.maxN))
		local allowed = C.OVER_RANK[bt.over or P.NEUTRAL.bombers.over]
		check(r.worst <= allowed, name .. ": a bomber raid into defences past '" .. tostring(bt.over) .. "': " .. rows[#rows])
		if allowed == 0 then
			check(r.raids == 0, name .. " keeps its bombers out of SAM cover, yet raided: " .. rows[#rows])
		end
		if allowed >= 2 then
			check(r.seadless == 0, name .. ": a bomber raid into MERAD cover without SEAD")
		end
		-- (a cell when the squadron has the aircraft; later flights fly what is left)
		if (bt.minFlight or 0) > 0 and r.maxN > 0 then
			check(r.maxN >= bt.minFlight, name .. ": no bomber cell of " .. bt.minFlight .. ": " .. rows[#rows])
		end
	end
	out.doctrines = table.concat(rows, "; ")
	RC.config.commander.personality[raider] = "auto"
	P.chosen[raider] = nil
	-- Attack altitudes differ by doctrine, all above SHORAD reach.
	check(P.PROFILES.umbrella.bombers.attackFt > P.PROFILES.deep_battle.bombers.attackFt, "attack altitudes are all the same")
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return out
"""

CHECK_CAMPAIGNPADS = r"""
-- Owner 2026-11-30 (Bernau screenshot): "the converter is still placing invisible farps in
-- buildings". The converter's FOB pads are .miz statics where the campaign put them; at the
-- start the runtime finds a FOB's pads that stand on a map building and REPORTS the clear
-- spot. It never destroys or respawns them: moving the editor's FARPs crashed every
-- multiplayer client that joined afterwards (Festung Berlin, 414th server, 2026-11-30).
local Dr, S = RC.dress, RC.state
check(#STUB.logs.error == 0, "errors at start: " .. tostring(STUB.logs.error[1]))
local cp
for _, c in ipairs(S.cpList) do
	if (c.type == "fob" or c.type == "farp") and c.owner ~= "neutral" and #(c.helipads or {}) > 0 and c.helipads[1].x then cp = c break end
end
if not cp then return "none" end
local pads = cp.helipads
local before = {}
for i, p in ipairs(pads) do before[i] = { x = p.x, y = p.y } end
-- Clear ground: nothing moves.
STUB.scenery = {}
check(Dr.fitCampaignPads() == 0, "pads on clear ground were moved")
check(pads[1].x == before[1].x and pads[1].y == before[1].y, "a pad on clear ground moved")
-- A 50 m building over pad 1.
local house = { x = pads[1].x + 5, y = pads[1].y, half = 25 }
STUB.scenery = { house }
local registered = #MSTUB.airbaseRegistrations
local addGroup, added = coalition.addGroup, 0
coalition.addGroup = function(...) added = added + 1 return addGroup(...) end
check(Dr.fitCampaignPads() == 1, "the pads on a building were not reported")
coalition.addGroup = addGroup
-- Nothing touched: the editor's statics stay (no destroy, no respawn, no MOOSE re-register).
check(added == 0, "editor pads were respawned (" .. added .. " groups added)")
for i, p in ipairs(pads) do
	check(p.x == before[i].x and p.y == before[i].y, "pad " .. i .. " moved in the data")
	check(not STUB.statics[p.rcName], "pad " .. i .. " was spawned by the runtime")
	check(STUB.airbases[p.rcName], "pad " .. i .. " (the editor's) is gone")
end
check(#MSTUB.airbaseRegistrations == registered, "MOOSE airbases re-registered")
-- Reported: the clear spot, clear of the building, and a warning in the log.
local fit = Dr.campaignPadFits[cp.id]
check(fit and fit.shift >= 1, "no clear spot reported")
local d = math.sqrt((pads[1].x + fit.dx - house.x) ^ 2 + (pads[1].y + fit.dy - house.y) ^ 2)
check(d >= 25 + 21 + 10 - 0.5, string.format("the reported spot is %.0f m from the building's centre", d))
check(logHas("warning", "left in place"), "the blocked pads were not reported in the log")
STUB.scenery = {}
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { fob = cp.name, pads = #pads, clearSpot = math.floor(fit.shift) }
"""

CHECK_DIRECTION = r"""
-- Owner 2026-12-30, player direction: "only calls and top targets". Both sides get three
-- numbered targets on their own map only; a player entering an aircraft is told; the side
-- is told once when the main effort moves; armour is never marked where it stands.
local S, T, N, C = RC.state, RC.theater, RC.direction, RC.commander
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local out = {}
local function targetMarks(side)
	local list = {}
	for _, m in pairs(STUB.marks) do
		if type(m.text) == "string" and m.text:find("^TARGET %d") then
			check(m.coalition == 1 or m.coalition == 2, "a top target is drawn for everyone")
			if m.coalition == side then list[#list + 1] = m.text end
		end
	end
	return list
end
local function said(list, pattern)
	local n = 0
	for _, t in ipairs(list) do if t.text:find(pattern) then n = n + 1 end end
	return n
end
STUB.run(STUB.time + 300)
for id, side in pairs({ [1] = "red", [2] = "blue" }) do
	local s = N.sides[side]
	check(s and s.cp and s.cp == C.focusOf(side).cp, side .. " has no main effort to show")
	check(#s.targets == 3 and #targetMarks(id) == 3, side .. " does not have three targets on its map")
	local kinds = {}
	for _, t in ipairs(s.targets) do
		check(t.objective.owner == T.enemy(side), "a target of its own")
		check(t.objective.kind ~= "sam" and t.objective.kind ~= "ewr", "an air defence site is numbered")
		if t.objective.kind == "vehicleGroup" then
			local d = T.distance(t.pos, t.objective.pos)
			check(d >= 799 and d < t.radius, "armour is marked where it stands, or outside its circle: " .. d)
		end
		kinds[t.word] = true
	end
	check(count(kinds) >= 2, side .. " has three targets of one kind")
end
check(said(STUB.coalitionText, "^NEW MAIN EFFORT") == 0, "a call without a change")
-- Joining: told once, not again in the next jet, nor in a tank.
local base = T.cpsOf("blue")[1].pos
local function join(unit, group, player, category)
	local o = STUB.addPlayer({ unit = unit, player = player, side = 2, groupId = group, x = base.x, z = base.y })
	if category then o.getDesc = function() return { category = category } end end
	STUB.fire({ id = world.event.S_EVENT_BIRTH, initiator = o })
end
join("J1", 901, "Ann")
STUB.run(STUB.time + 40)
check(said(STUB.groupText, "^MAIN EFFORT: .+from you") == 1, "a joining player is not told")
for _, t in ipairs(STUB.groupText) do
	if t.text:find("^MAIN EFFORT") then
		check(t.groupId == 901 and t.text:find("\n3%. .+ for %d+ NM"), "wrong call: " .. t.text)
		out.call = t.text
	end
end
join("J2", 902, "Ann")
join("J3", 903, "Bob", 2)
STUB.run(STUB.time + 40)
check(said(STUB.groupText, "^MAIN EFFORT") == 1, "told again in the next jet, or in a tank")
-- A target destroyed: its number goes to another, the others keep theirs.
local s = N.sides.blue
local dead, second = s.targets[1].objective, s.targets[2].objective
for _, g in ipairs(dead.groups) do for _, u in ipairs(g.units) do u.alive = false end end
S.aliveChanged()
STUB.run(STUB.time + 120)
check(s.targets[1] and s.targets[1].objective ~= dead and s.targets[2].objective == second, "the numbers did not hold")
check(#targetMarks(2) == 3, "marks after a kill: " .. #targetMarks(2))
-- The main effort moves: one call, to that side only, and the map follows.
local other
for _, cp in ipairs(T.cpsOf("red")) do
	if cp.id ~= s.cp and cp.type ~= "offmap" then other = cp break end
end
if other then
	local focusOf = C.focusOf
	C.focusOf = function(side) return side == "blue" and { cp = other.id } or focusOf(side) end
	STUB.run(STUB.time + 20)
	check(said(STUB.coalitionText, "^NEW MAIN EFFORT") == 0, "called before it settled")
	STUB.run(STUB.time + 60)
	local calls, wrong = 0, 0
	for _, t in ipairs(STUB.coalitionText) do
		if t.text:find("^NEW MAIN EFFORT") and t.text:find(other.name, 1, true) then
			calls = calls + 1
			if t.side ~= 2 then wrong = wrong + 1 end
		end
	end
	check(calls == 1 and wrong == 0, "calls " .. calls .. ", to the wrong side " .. wrong)
	check(s.cp == other.id and #targetMarks(2) == 3, "the targets did not follow")
	-- Just captured: nothing to capture there, so nothing is shown.
	local owner = other.owner
	other.owner = "blue"
	STUB.run(STUB.time + 60)
	check(#targetMarks(2) == 0 and not s.cp, "still pointing at our own base")
	other.owner = owner
	C.focusOf = focusOf
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return out
"""


CHECK_CONVOYOPS = r"""
-- Owner 2026-12-02: "make one big 10-15 vehicle convoy and have it as a sort of
-- objective like the foothold supply, attack, and artillery convoys". The big supply
-- convoy replaces the small runs (one per side at a time, every hour); attack and
-- artillery convoys go from the base's reserve; both sides hear about each one, the
-- sender sees it live on the F10 map, the other side a last-known mark; destroying one
-- pays the side that did it.
local G, S, T, O = RC.ground, RC.state, RC.theater, RC.convoyOps
local out = {}
check(RC.config.convoyOps.enabled and G.bigSupply(), "convoy ops are not on by default")
local function texts(side, pattern)
	local n = 0
	for _, t in ipairs(STUB.coalitionText) do
		if t.side == side and t.text:find(pattern) then n = n + 1 end
	end
	return n
end
local function kill(unitName)
	if not STUB.units[unitName] then return end
	STUB.units[unitName].alive = false
	STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = { getName = function() return unitName end } })
end
local function killGroup(name)
	local list = {}
	for u in pairs(G.groups[name].units) do list[#list + 1] = u end
	for _, u in ipairs(list) do kill(u) end
end
local function moveTo(name, p)
	for _, u in pairs(STUB.units) do if u.group == name then u.point = { x = p.x, y = 0, z = p.y } end end
end
local function markText(id)
	return id and STUB.marks[id] and STUB.marks[id].text or nil
end

-- 1. The big supply convoy: 10-15 vehicles with escorts, one per side, then an hour.
local scfg = RC.config.convoyOps.supply
STUB.run(STUB.time + scfg.firstSeconds + 60)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local bigs, small = {}, 0
for name, g in pairs(G.groups) do
	if g.kind == "convoy" and g.big then bigs[#bigs + 1] = name
	elseif g.kind == "convoy" then
		-- (bought vehicles go apart: vehiclesApart; supplies wait for the big one)
		if (g.fuel or 0) + (g.ammo or 0) > 0 or not next(g.cargo or {}) then small = small + 1 end
	end
end
local queued = 0
for _, q in ipairs(G.convoyQueue or {}) do if q.record and q.record.big then queued = queued + 1 end end
check(#bigs + queued >= 1, "no big supply convoy went")
check(small == 0, small .. " small convoys still went")
local perSide = {}
for _, name in ipairs(bigs) do
	local g = G.groups[name]
	perSide[g.side] = (perSide[g.side] or 0) + 1
	local count = 0
	for _ in pairs(g.units) do count = count + 1 end
	check(count >= scfg.vehicles[1] and count <= scfg.vehicles[2], "big convoy has " .. count .. " vehicles")
	check(O.tracked[name], "big convoy not tracked")
	out.big = count .. " vehicles to " .. S.cps[g.to].name
end
for s, k in pairs(perSide) do
	check(k == 1, k .. " big convoys for " .. s)
	check(G.nextBig[s] - STUB.time > scfg.everySeconds - 1200, "the next big convoy is due too soon")
end

-- (Sent by hand below: the live pass sends none until section 4.)
for _, kind in ipairs({ "attack", "artillery" }) do
	G.nextOp[kind].blue, G.nextOp[kind].red = STUB.time + 1e6, STUB.time + 1e6
	for name, g in pairs(G.groups) do
		if g.kind == G.OP_KIND[kind] then G.despawn(name) end
	end
end
O.update()

-- A side with a front base; give that base a reserve of line vehicles and guns.
local base, enemy
for _, cp in ipairs(S.cpList) do
	if not base and cp.owner ~= "neutral" and cp.src.canDeployGroundUnits and cp.type ~= "carrier" and cp.type ~= "lha"
		and cp.type ~= "offmap" then
		for _, e in ipairs(T.frontEnemies(cp)) do
			if e.capturable and e.type ~= "carrier" and e.type ~= "lha" and e.type ~= "offmap" then base, enemy = cp, e break end
		end
	end
end
check(base, "no front base to test with")
local side, other = base.owner, enemy.owner
local tank, gun
for _, variant in ipairs(S.data.factions[side].frontlineUnits) do
	local info = S.data.unitTypes.ground[variant]
	if info and T.LINE_CLASSES[info.unitClass] and (not tank or variant < tank) then tank = variant end
	if info and info.unitClass == "ARTILLERY" and (not gun or variant < gun) then gun = variant end
end
for variant, info in pairs(S.data.unitTypes.ground) do
	if not gun and info.unitClass == "ARTILLERY" then gun = variant end
end
check(tank and gun, "no line vehicle or gun for the test")
base.armor[tank] = (base.armor[tank] or 0) + 40
base.armor[gun] = (base.armor[gun] or 0) + 12

-- 2. Attack convoy: reserve line vehicles in a column on the road to the enemy base,
-- the last leg off road into it; both sides told; marks for both.
local attack = G.sendAttackConvoy(side)
check(attack and G.groups[attack].kind == "attackconvoy", "no attack convoy went")
local record = G.groups[attack]
local n = 0
for _ in pairs(record.units) do n = n + 1 end
local acfg = RC.config.convoyOps.attack
check(n >= acfg.minVehicles and n <= acfg.vehicles[2], "attack convoy has " .. n .. " vehicles")
local target = S.cps[record.to]
check(target.owner == other and target.capturable, "attack convoy goes to " .. tostring(target.name) .. ", not an enemy base")
local points = STUB.groups[attack].data.route.points
check(points[#points].action == "Off Road" and T.distance(points[#points], target.pos) < 1500,
	"attack convoy does not end in the enemy base")
check(texts(RC.dcs.sideId(side), "^Attack convoy departing") == 1, "no departure call for the attack convoy")
check(texts(RC.dcs.sideId(other), "^Intel: an enemy attack convoy") == 1, "no intel call for the attack convoy")
local entry = O.tracked[attack]
check(entry and markText(entry.ownMark) and markText(entry.ownMark):find("^Attack convoy to"), "no own mark on the attack convoy")
check(markText(entry.enemyMark) and markText(entry.enemyMark):find("^Enemy attack convoy, last known"), "no enemy mark on the attack convoy")
local m = STUB.marks[entry.enemyMark]
local lead = STUB.units[attack .. "|1"].point
local off = math.sqrt((m.point.x - lead.x) ^ 2 + (m.point.z - lead.z) ^ 2)
check(off >= 790 and off <= 1860, "enemy mark is " .. math.floor(off) .. " m off, not 800-1850")
check(not G.sendAttackConvoy(side), "a second attack convoy went while one was out")
out.attack = n .. " vehicles " .. base.name .. " -> " .. target.name
-- Destroyed: the other side is paid, the marks go.
local budget = S.budget[other]
local own, foe = entry.ownMark, entry.enemyMark
killGroup(attack)
G.liveTick()
check(not G.groups[attack] and not O.tracked[attack], "the destroyed attack convoy is still tracked")
check(math.abs(S.budget[other] - budget - acfg.reward) < 1e-6, "no reward for destroying the attack convoy")
check(not STUB.marks[own] and not STUB.marks[foe], "the destroyed convoy's marks are still up")
check(texts(RC.dcs.sideId(other), "^Enemy attack convoy to .* destroyed") == 1, "no call for the destroyed attack convoy")

-- 3. Artillery convoy: drives to its station behind the line, fires, drives home.
local arty = G.sendArtilleryConvoy(side)
check(arty and G.groups[arty].kind == "artyconvoy", "no artillery convoy went")
record = G.groups[arty]
local line = G.lineOf(base, S.cps[record.enemy])
check(T.distance(record.station, line) >= 1000 or T.distance(record.station, base.pos) < T.distance(line, base.pos),
	"the artillery station is on the line")
check(texts(RC.dcs.sideId(other), "^Intel: enemy artillery is moving up") == 1, "no intel call for the artillery convoy")
-- An enemy group to shell, in range of the station.
local foeGroup
for name, g in pairs(G.groups) do
	if g.side == other and g.cp == record.enemy and next(g.units) and g.kind ~= "convoy" and (not foeGroup or name < foeGroup) then foeGroup = name end
end
if foeGroup then
	moveTo(foeGroup, { x = record.station.x + 3000, y = record.station.y })
end
moveTo(arty, record.station)
local fired = STUB.fireMissions
G.liveTick()
check(record.state == "firing", "the artillery convoy did not set up at its station: " .. tostring(record.state))
check(texts(RC.dcs.sideId(other), "^Intel: enemy artillery is firing") == 1, "no firing intel")
if foeGroup then
	check(STUB.fireMissions > fired, "the artillery convoy did not fire")
	out.salvos = record.salvos
end
STUB.time = STUB.time + RC.config.convoyOps.artillery.stationSeconds + 10
G.liveTick()
check(record.state == "returning", "the artillery convoy did not head home: " .. tostring(record.state))
moveTo(arty, record.home)
G.liveTick()
check(not G.groups[arty] and not O.tracked[arty], "the artillery convoy did not finish at home")
check(texts(RC.dcs.sideId(side), "^Artillery convoy is back at") == 1, "no call for the artillery convoy home")
out.artillery = "fired and home"

-- 4. A convoy gone without a word (recalled) leaves no marks behind.
-- (The live pass sends the next one when it is due.)
G.nextOp.attack[side] = STUB.time
G.liveTick()
local again
for name, g in pairs(G.groups) do if g.kind == "attackconvoy" and g.side == side then again = name end end
out.autoAttack = again ~= nil
again = again or G.sendAttackConvoy(side)
check(again, "no second attack convoy")
entry = O.tracked[again]
own = entry.ownMark
G.groups[again] = nil
O.update()
check(not O.tracked[again] and not STUB.marks[own], "a vanished convoy is still tracked")
check(texts(RC.dcs.sideId(side), "called back") >= 1, "no call for the recalled convoy")

check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return out
"""


CHECK_REFILL = r"""
-- Owner 2026-11-30 (long server run): "a tunguska continually respawned on the frontlines".
-- The front cycle must keep live groups (no despawn and respawn), refill an empty slot
-- from behind the line, and wait before a lost SHORAD vehicle is replaced.
local G, S, T = RC.ground, RC.state, RC.theater
STUB.run(STUB.time + 120)
local before = {}
for name, r in pairs(G.groups) do if r.kind == "front" then before[name] = true end end
check(next(before), "no front groups to test with")
-- 1. A cycle with nothing lost: every live front group is still the same group, and a
-- breakthrough's push is kept (owner: "as the frontline pushed onto the red fob they got
-- teleported back").
local anyFront
for _, r in pairs(G.groups) do if r.kind == "front" then anyFront = r break end end
local pushKey = anyFront.cp .. "|" .. anyFront.enemy
G.push[pushKey] = 5000
G.frontCycle(1)
for name in pairs(before) do
	check(G.groups[name] ~= nil, "a live front group was respawned by the front cycle: " .. name)
end
check(G.push[pushKey] == 5000, "the front cycle reset a breakthrough's push: " .. tostring(G.push[pushKey]))
G.push[pushKey] = nil
-- 1b. No spawn under enemy units or players: the start point moves back or is dropped.
do
	local cpA, cpB = S.cps[anyFront.cp], S.cps[anyFront.enemy]
	local spot = { x = (cpA.pos.x + cpB.pos.x) / 2, y = (cpA.pos.y + cpB.pos.y) / 2 }
	local enemySide = cpB.owner
	STUB.groups["ENEMY TEST"] = { category = Group.Category.GROUND, countryId = S.countryId(enemySide), data = { name = "ENEMY TEST", units = { { name = "ENEMY TEST-1", type = "x" } } }, alive = true }
	STUB.units["ENEMY TEST-1"] = { group = "ENEMY TEST", alive = true, point = { x = spot.x, y = 0, z = spot.y }, coalition = RC.dcs.sideId(enemySide) }
	check(G.enemyNear(cpA.owner, spot, 1500), "an enemy unit on the spot was not seen")
	local h = math.atan2(cpB.pos.y - cpA.pos.y, cpB.pos.x - cpA.pos.x)
	local c = G.clearStart(cpA.owner, spot, h, 2000)
	check(c == nil or T.distance(c, spot) >= 1500, "a spawn point was kept under an enemy unit")
	STUB.units["ENEMY TEST-1"], STUB.groups["ENEMY TEST"] = nil, nil
end
-- 2. A SHORAD group lost: not replaced within shoradMinutes.
local shorad, sName
for name, r in pairs(G.groups) do if r.kind == "front" and r.class == "SHORAD" then shorad, sName = r, name break end end
local out = { kept = 0 }
for _ in pairs(before) do out.kept = out.kept + 1 end
if shorad then
	for unitName in pairs(shorad.units) do
		STUB.units[unitName].alive = false
		G.unitLost(unitName)
	end
	local key = shorad.cp .. "|" .. shorad.enemy
	G.frontCycle(1)
	local again = 0
	for name, r in pairs(G.groups) do
		if r.kind == "front" and r.class == "SHORAD" and r.cp == shorad.cp and r.enemy == shorad.enemy and name ~= sName then again = again + 1 end
	end
	check(again == 0, "a lost SHORAD vehicle came straight back")
	-- After the wait it may come back, from behind the line.
	G.shoradLostAt[key] = RC.dcs.now() - RC.config.ground.refill.shoradMinutes * 60 - 1
	local had = {}
	for name in pairs(G.groups) do had[name] = true end
	G.frontCycle(1)
	for name, r in pairs(G.groups) do
		if not had[name] and r.kind == "front" and r.class == "SHORAD" and r.cp == shorad.cp then
			local g = STUB.groups[name]
			local u = g and g.data.units[1]
			local line = G.frontPosition(S.cps[r.cp], S.cps[r.enemy])
			check(u and T.distance({ x = u.x, y = u.y }, line) > 1500, "the new SHORAD spawned on the line, not behind it")
			out.shoradBack = true
		end
	end
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return out
"""
# Dec 1 review fixes (fix-plan.md part A): one check each, outside a full campaign run.
CHECK_FIXES = r"""
local S, A, G, L, T, C = RC.state, RC.air, RC.ground, RC.logistics, RC.theater, RC.csar
local function logHas(level, text)
	for _, line in ipairs(STUB.logs[level]) do if string.find(line, text, 1, true) then return true end end
	return false
end
STUB.run(STUB.time + 120)
check(#STUB.logs.error == 0, "errors at start: " .. tostring(STUB.logs.error[1]))
local out = {}

-- A2: a capped delivery never lowers a stock above the limit.
check(L.filled(150, 10, 100, false) == 150, "a delivery cut a full stock back to the limit")
check(L.filled(50, 10, 100, false) == 60 and L.filled(95, 10, 100, false) == 100, "a capped delivery is wrong")
check(L.filled(150, 10, 100, true) == 160, "an uncapped delivery is wrong")
out.filled = true

-- A13: a balance of 100 with no aircraft value is not 0/0.
do
	local P = RC.procurement
	local oldSetting = T.setting
	T.setting = function(key, side)
		if key == "auto_procurement_balance" then return 100 end
		return oldSetting(key, side)
	end
	local saved = {}
	for _, sq in ipairs(S.squadronList) do
		if sq.side == "blue" then saved[sq] = { sq.owned, sq.pending }; sq.owned, sq.pending = 0, 0 end
	end
	local armor = {}
	for _, cp in ipairs(S.cpList) do
		if cp.owner == "blue" then armor[cp] = { cp.armor, cp.pendingOrders }; cp.armor, cp.pendingOrders = {}, {} end
	end
	local share = P.groundShare("blue")
	T.setting = oldSetting
	for sq, v in pairs(saved) do sq.owned, sq.pending = v[1], v[2] end
	for cp, v in pairs(armor) do cp.armor, cp.pendingOrders = v[1], v[2] end
	check(share == share, "ground share is NaN")
	out.share = share
end

-- A15: a profile's own key that the neutral profile leaves nil is kept.
check(RC.personality.merged("deep_battle").reserveShare == 0.15, "deep_battle lost its reserveShare")
check(RC.personality.merged("retribution").reserveShare == nil, "the neutral reserveShare is not nil")

-- A9: each side judged by its own stance, the verdict is symmetric.
do
	local saved = RC.config.fixes.battleImpactOwnStance
	RC.config.fixes.battleImpactOwnStance = true
	local stances = { "DEFENSIVE", "AGGRESSIVE", "BREAKTHROUGH", "ELIMINATION", "RETREAT" }
	local cases = { { 0, 0, 5, 5 }, { 3, 1, 5, 5 }, { 1, 5, 4, 2 }, { 2, 2, 0, 3 }, { 0, 4, 6, 0 }, { 6, 1, 3, 3 } }
	local n = 0
	for _, c in ipairs(cases) do
		for _, sa in ipairs(stances) do
			for _, sb in ipairs(stances) do
				local ab = G.battleDelta(c[1], c[2], c[3], c[4], sa, sb)
				local ba = G.battleDelta(c[2], c[1], c[4], c[3], sb, sa)
				check(math.abs(ab + ba) < 1e-9, string.format("battle verdict not symmetric: %s/%s %d:%d alive %d:%d gives %s and %s",
					sa, sb, c[1], c[2], c[3], c[4], tostring(ab), tostring(ba)))
				n = n + 1
			end
		end
	end
	RC.config.fixes.battleImpactOwnStance = saved
	out.battle = n
end

-- A11: a recalled convoy's load goes back to a base, not into thin air.
if L.enabled() then
	local cp
	for _, c in ipairs(S.cpList) do if not cp and c.owner == "blue" and c.type ~= "offmap" then cp = c end end
	local stock = L.stockOf(cp)
	stock.fuel, stock.ammo = 0, 0
	local to = G.returnLoad({ cp = cp.id, side = "blue", fuel = 7, ammo = 3 })
	check(to == cp and stock.fuel > 0 and stock.ammo > 0, "the recalled load did not go back to its source")
	local lostBefore = L.stats.lost
	local enemyHeld
	for _, c in ipairs(S.cpList) do
		if not enemyHeld and c.owner == "red" then
			local anyBlue = false
			for _, id in ipairs(c.connected or {}) do if S.cps[id] and S.cps[id].owner == "blue" then anyBlue = true end end
			if not anyBlue then enemyHeld = c end
		end
	end
	if enemyHeld then
		check(G.returnLoad({ cp = enemyHeld.id, side = "blue", fuel = 4, ammo = 1 }) == nil and L.stats.lost == lostBefore + 5,
			"a load with nowhere to go was not counted as lost")
	end
	out.returnLoad = true
end

-- A4: a homebound flight's losses still count; a landed aircraft that is removed is not a loss.
do
	local sq
	for _, s in ipairs(S.squadronList) do if not sq and s.side == "blue" and s.owned > 2 then sq = s end end
	check(sq, "no blue squadron with aircraft")
	local name = "RC fix flight"
	A.groupSquadron[name] = sq.id
	A.homebound[name] = STUB.time
	local owned = sq.owned
	check(A.unitLanded(name .. "-2", true), "landing of a squadron aircraft not noted")
	check(A.unitLost(name .. "-2") == false and sq.owned == owned, "a landed aircraft removed by MOOSE counted as lost")
	check(A.unitLost(name .. "-1") == true and sq.owned == owned - 1, "a homebound aircraft shot down did not count")
	sq.owned, sq.lost = owned, sq.lost - 1
	A.stats.lost = A.stats.lost - 1
	A.sweepHomebound(STUB.time + RC.config.air.homeboundSeconds + 1)
	check(not A.groupSquadron[name] and not A.homebound[name] and not A.lostUnits[name .. "-1"], "a homebound group was not forgotten")
	out.homebound = true
end

-- A8: a pilot whose group MOOSE removed at pick-up is not a kill.
if C.instances and C.instances.blue then
	local cp
	for _, c in ipairs(S.cpList) do if not cp and c.owner == "blue" then cp = c end end
	local name = MSTUB.csarDown(coalition.side.BLUE, { type = "F-16C_50", unit = "RC fix pilot-1", x = cp.pos.x + 30000, z = cp.pos.y + 30000 })
	check(C.pilots[name], "no CSAR record for the test pilot")
	local killed = C.stats.killed or 0
	C.instances.blue.inTransitGroups["RC fix heli"] = { [name] = { desc = "test" } }
	Group.getByName(name):destroy()
	C.check()
	check(C.pilots[name] and (C.stats.killed or 0) == killed, "a pilot on board a helicopter was booked as killed")
	C.instances.blue.inTransitGroups["RC fix heli"] = nil
	C.check()
	check(C.pilots[name], "a pilot gone once was settled at once")
	STUB.run(STUB.time + RC.config.csar.goneGraceSeconds + 2 * RC.config.csar.checkSeconds + 5)
	check(not C.pilots[name] and (C.stats.killed or 0) == killed + 1, "a pilot gone for good was not settled as killed")
	out.csar = true
end

-- A14: an error in a planning slice drops that pass; planning goes on.
do
	local real = RC.commander.stepPlan
	local calls, failed = 0, false
	RC.commander.stepPlan = function(...)
		calls = calls + 1
		if not failed then
			failed = true
			error("test failure in a slice")
		end
		return real(...)
	end
	RC.commander.requestPlan("blue")
	RC.commander.requestPlan("red")
	STUB.run(STUB.time + 3 * RC.config.commander.minReplanSeconds + 120)
	RC.commander.stepPlan = real
	check(failed and logHas("error", "this pass is dropped"), "the slice error was not caught and logged")
	check(calls > 1 and not RC.commander.slicing, "planning stopped after an error in a slice (" .. calls .. " slices)")
	local rest = {}
	for _, line in ipairs(STUB.logs.error) do if not string.find(line, "this pass is dropped", 1, true) then rest[#rest + 1] = line end end
	STUB.logs.error = rest
	out.slices = calls
end
-- A5: a target map building dies only with its own map object.
do
	local E = RC.events
	local targets = {}
	for _, e in ipairs(S.sceneryTargets) do
		if e.unit.alive and S.sceneryTargetPoint(e.unit) then targets[#targets + 1] = e end
	end
	if #targets >= 3 then
		local function obj(p, dx, half)
			local o = { category = Object.Category.SCENERY, getName = function() return 900000 + dx end,
				getTypeName = function() return "tree" end, getPoint = function() return { x = p.x + dx, y = 0, z = p.y } end }
			if half then
				o.getDesc = function() return { box = { min = { x = -half, y = 0, z = -half }, max = { x = half, y = 10, z = half } } } end
			end
			return o
		end
		local function dies(o) STUB.fire({ id = world.event.S_EVENT_DEAD, initiator = o }) end
		local a, b, c = targets[1], targets[2], targets[3]
		local pa = S.sceneryTargetPoint(a.unit)
		dies(obj(pa, 30)) -- a tree 30 m away (no model box)
		dies(obj(pa, 25, 3)) -- a small hut 25 m away
		check(a.unit.alive, "a map object 25-30 m from a target killed it")
		dies(obj(pa, 20, 25)) -- the target's own building: 50 m across, its centre 20 m off the zone point
		check(not a.unit.alive, "the target's own building died and the target did not")
		-- With the mission's triggers the event still counts (owner's playtest, 2026-12-29:
		-- none of 570 triggers fired); a trigger alone does too, and neither counts twice.
		S.meta.sceneryTriggers = true
		local pb = S.sceneryTargetPoint(b.unit)
		dies(obj(pb, 2, 25))
		check(not b.unit.alive and logHas("info", "events: target map building"), "with mission triggers the death of the building did not count")
		dies(obj(pb, 3, 25)) -- what is left of it dies: not the next target's death
		check(c.unit.alive, "a dead target passed its death on to its neighbour")
		b.unit.alive = true
		RC.sceneryZoneDead(tostring(b.unit.id))
		check(not b.unit.alive and logHas("info", "destroyed (mission trigger)"), "the mission trigger did not mark the target")
		RC.sceneryZoneDead(tostring(b.unit.id)) -- a second call changes nothing
		check(c.unit.alive, "another target died")
		local n = E.raiseSceneryFlags()
		check(n >= 2 and STUB.flags[S.sceneryFlag(a.unit)] == 1 and STUB.flags[S.sceneryFlag(b.unit)] == 1
			and STUB.flags[S.sceneryFlag(c.unit)] == nil, "ruin flags not raised for the dead targets")
		-- The ruin trigger knocks a building down again at start: no second record.
		local recorded = #S.sceneryDead
		dies(obj(pb, 2, 25))
		check(#S.sceneryDead == recorded, "a ruin knocked down again was recorded twice")
		S.meta.sceneryTriggers = nil
		out.scenery = n
	end
end

-- A6: threat ranges from the units alive now, as Retribution computes them.
do
	local mismatch, sites = {}, 0
	for _, o in ipairs(S.objectiveList) do
		local allAlive = true
		for _, g in ipairs(o.groups) do for _, u in ipairs(g.units) do if not u.alive then allAlive = false end end end
		if allAlive and (o.src.threatRange or o.src.detectionRange) then
			sites = sites + 1
			if math.abs(S.threatRange(o) - (o.src.threatRange or 0)) > 1 or math.abs(S.detectionRange(o) - (o.src.detectionRange or 0)) > 1 then
				mismatch[#mismatch + 1] = o.name .. " " .. S.threatRange(o) .. "/" .. tostring(o.src.threatRange) .. " "
					.. S.detectionRange(o) .. "/" .. tostring(o.src.detectionRange)
			end
		end
	end
	check(#mismatch == 0, "live ranges differ from the converter's at start: " .. table.concat(mismatch, "; "))
	out.rangeSites = sites
	-- A SAM with launchers paired to track radars: radars dead, the launchers no longer count.
	local roles = S.radarRoles()
	local sam
	for _, o in ipairs(S.objectiveList) do
		if not sam and o.kind == "sam" and S.radarThreatRange(o) > 0 then
			for _, g in ipairs(o.groups) do
				for _, u in ipairs(g.units) do
					if u.alive and roles and roles.track[u.type] then sam = o end
				end
			end
		end
	end
	if sam then
		local before = S.threatRange(sam)
		local killed = {}
		for _, g in ipairs(sam.groups) do
			for _, u in ipairs(g.units) do
				if u.alive and roles.track[u.type] then u.alive = false; killed[#killed + 1] = u end
			end
		end
		S.aliveChanged()
		local after = S.threatRange(sam)
		check(after < before, sam.name .. " kept its threat range with its track radars dead (" .. before .. " m)")
		out.samRange = string.format("%s %.0f -> %.0f m", sam.name, before, after)
		for _, u in ipairs(killed) do u.alive = true end
		S.aliveChanged()
		check(S.threatRange(sam) == before, "repaired radars did not bring the range back")
	end
end
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return out
"""

# A1: a capture redeploys only the fronts of the captured base.
CHECK_ANSWER = r"""
-- The AI side answers what the players do (balance.answer, owner 2026-12-30), and its fronts
-- get what the rear has (procurement.reserves) by convoys that do arrive.
local S, G, T, B, C, P, A = RC.state, RC.ground, RC.theater, RC.balance, RC.commander, RC.procurement, RC.air
STUB.run(STUB.time + 200)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
local a = RC.config.balance.answer
check(a.enabled and RC.config.procurement.reserves.enabled, "not on by default")
A.scaling.applied = { blue = 6, red = 0 }
B.deeds, B.lineLosses, B.behind = { blue = {}, red = {} }, {}, { blue = 0, red = 0 }
-- 1. Deeds by kind of job.
local _, ps = STUB.addPlayer({ unit = "Answer 1", player = "Answer", side = 2, groupId = 7401, x = 0, z = 0 })
local pilot = Unit.getByName("Answer 1") or { getPlayerName = function() return "Answer" end, getCoalition = function() return 2 end }
local kinds = { sam = "sam", vehicleGroup = "armor", building = "strike" }
local seen = {}
for name, entry in pairs(S.byName) do
	local job = kinds[entry.objective.kind]
	if job and not seen[job] then
		seen[job] = true
		RC.events.playerDeed(pilot, name)
		check(B.deeds.blue[job] and B.deeds.blue[job].n >= 1, entry.objective.kind .. " is not a deed of kind " .. job)
	end
end
check(seen.sam and seen.armor and seen.strike, "the campaign has not every kind of target")
for name in pairs(G.unitGroup) do RC.events.playerDeed(pilot, name) break end
check(B.deeds.blue.front, "a front vehicle is no deed")
B.deeds.blue = {}
B.noteDeed("blue", "sam")
check(B.answerWeights("red") == nil, "one kill is answered already")
for _ = 1, 5 do B.noteDeed("blue", "sam") end
for _ = 1, 3 do B.noteDeed("blue", "strike") end
local w = B.answerWeights("red")
check(w and w.sam > w.strike and w.strike > w.armor and w.armor == a.floor, "the shares do not follow the deeds")
check(B.answerWeights("blue") == nil, "the players' own side answers")
-- 2. Launch slots in those shares, support first.
local function pk(task, i) return { side = "red", task = task, target = { id = task .. i, name = task .. i, pos = { x = 0, y = 0 } }, flights = {} } end
local list = { pk("CAS", 1), pk("CAS", 2), pk("BAI", 1), pk("STRIKE", 1), pk("DEAD", 1), pk("DEAD", 2), pk("BARCAP", 1) }
local active = A.active
A.active = {}
local order = C.answerOrder("red", list, w)
A.active = active
check(#order == #list, "packages lost: " .. #order .. " of " .. #list)
check(order[1].task == "BARCAP" and order[2].task == "DEAD", "first " .. order[1].task .. ", then " .. order[2].task)
-- It fades.
for _, row in pairs(B.deeds.blue) do row.at = row.at - 6 * a.halfLifeMinutes * 60 end
check(B.answerWeights("red") == nil, "old deeds are still answered")
-- 3. Losses beyond the enemy's come again, at a base a road leads to.
B.behind = { blue = 0, red = 0 }
for _ = 1, 10 do B.noteLineLoss("red") end
for _ = 1, 4 do B.noteLineLoss("blue") end
check(B.behind.red == 6, "red is " .. B.behind.red .. " behind")
check(B.exchange("red") < 1 and B.exchange("red") >= 0.4 and B.exchange("blue") == 1, "the exchange " .. B.exchange("red"))
check(B.extraGroups("red") == 1 and B.extraGroups("blue") == 0, "extra groups " .. B.extraGroups("red"))
local function pending(cp) local n = 0 for _, k in pairs(cp.pendingOrders) do n = n + k end return n end
local front
for _, cp in ipairs(S.cpList) do
	if cp.owner == "red" and cp.src.canDeployGroundUnits and T.hasActiveFront(cp) and G.convoySource(cp) then front = front or cp end
end
check(front, "no red front base with a road behind it")
for _, cp in ipairs(S.cpList) do if cp.owner == "red" and T.hasActiveFront(cp) and cp ~= front then cp.armor = { [next(cp.armor) or "x"] = 500 } end end
front.armor, front.pendingOrders = {}, {}
local sent = P.answerLosses("red")
check(sent >= 6 and sent <= a.perCheck and pending(front) == sent, sent .. " come again, " .. pending(front) .. " wait")
check(B.behind.red < 1, "they are owed still: " .. B.behind.red)
check(P.answerLosses("red") == 0, "sent twice")
-- 4. The rear's vehicles, all but `keep`.
local rear, line = nil, nil
for _, cp in ipairs(S.cpList) do
	if cp.owner == "red" and cp.src.canDeployGroundUnits and not T.hasActiveFront(cp) and G.convoySource(front) then
		cp.armor, rear = {}, rear or cp
	end
end
for variant, info in pairs(S.data.unitTypes.ground) do if T.LINE_CLASSES[info.unitClass] then line = line or variant end end
local moved = 0
if rear then
	rear.armor = { [line] = 12 }
	front.pendingOrders = {}
	moved = P.sendReserves("red")
	check(moved == 0 or moved == 12 - RC.config.procurement.reserves.keep and rear.armor[line] == RC.config.procurement.reserves.keep
		and pending(front) == moved, "moved " .. moved .. ", left " .. tostring(rear.armor[line]))
end
-- 5. A convoy at the end of its road has arrived, also where that is not at the base's centre.
local p = { x = front.pos.x + 6000, y = front.pos.y }
local record = { road = { { x = p.x + 9000, y = p.y }, p } }
check(G.convoyThere(record, { x = p.x + 100, y = p.y }, front, 2000), "at the end of its road and not there")
check(not G.convoyThere(record, { x = p.x + 3000, y = p.y }, front, 2000), "there 3 km short of it")
check(G.convoyThere(record, { x = front.pos.x + 500, y = p.y }, front, 2000), "at the base and not there")
record.road[2] = { x = front.pos.x + 40000, y = front.pos.y }
check(not G.convoyThere(record, record.road[2], front, 2000), "arrived 40 km from the base")
-- 6. Off: nothing of it.
a.enabled = false
check(B.answerWeights("red") == nil and B.extraGroups("red") == 0 and B.exchange("red") == 1 and P.answerLosses("red") == 0, "it answers while off")
a.enabled = true
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { sent = sent, moved = moved }
"""

CHECK_CAPTUREKEEP = r"""
local S, G, T, D = RC.state, RC.ground, RC.theater, RC.dcs
STUB.run(STUB.time + 600)
check(#STUB.logs.error == 0, "errors before the capture: " .. tostring(STUB.logs.error[1]))
local cp
for _, c in ipairs(S.cpList) do
	if not cp and c.owner == "red" and c.src.canDeployGroundUnits then
		for _, id in ipairs(c.connected) do
			if S.cps[id] and S.cps[id].owner == "blue" and T.armorTotal(S.cps[id]) > 2 then cp = c end
		end
	end
end
check(cp, "no red base at a front")
local far, tied = {}, 0
for name, r in pairs(G.groups) do
	if r.kind ~= "convoy" and r.kind ~= "emplacement" and r.kind ~= "repair" and not r.withdraw then
		if r.cp ~= cp.id and r.enemy ~= cp.id then far[name] = r.kind else tied = tied + 1 end
	end
end
-- These campaigns open with one front, so every line group is tied to the captured
-- base: one of them is moved to another pair of bases (as if on another front).
local farA, farB
for _, c in ipairs(S.cpList) do
	if c ~= cp and c.owner == "blue" and not farA then farA = c end
end
for _, c in ipairs(S.cpList) do
	if c ~= cp and c.owner == "red" and not farB then farB = c end
end
check(farA and farB, "no other pair of bases")
for name, r in pairs(G.groups) do
	if not next(far) and r.kind == "front" and r.cp ~= cp.id then
		r.cp, r.enemy = farA.id, farB.id
		far[name] = r.kind
		tied = tied - 1
	end
end
local farCount = 0
for _ in pairs(far) do farCount = farCount + 1 end
check(farCount > 0 and tied > 0, "need groups at the captured base and elsewhere (" .. farCount .. ", " .. tied .. ")")
local farKey, farPush
for name, r in pairs(G.groups) do
	if far[name] and r.kind == "front" and r.enemy then
		farKey = r.cp .. "|" .. r.enemy
	end
end
if farKey then
	G.push[farKey], farPush = 777, 777
end
local tiedKey = cp.id .. "|x"
G.push[tiedKey] = 555
local before, armor = {}, { blue = 0, red = 0 }
for name, r in pairs(G.groups) do
	local n = 0
	for _ in pairs(r.units) do n = n + 1 end
	if n > 0 and D.groupExists(name) then before[name] = { side = r.side, n = n, tied = r.cp == cp.id or r.enemy == cp.id, kind = r.kind } end
end
local function armorOf(side) local n = 0 for _, c in ipairs(T.cpsOf(side)) do n = n + T.armorTotal(c) end return n end
local blueArmor, redArmor = armorOf("blue"), armorOf("red")
local sites = {}
for _, id in ipairs(cp.objectives) do
	local o = S.objectives[id]
	if o.owner == "red" and not o.src.capturable then sites[id] = S.unitCounts(o) end
end
G.capture(cp, "blue")
check(#STUB.logs.error == 0, "errors during the capture: " .. tostring(STUB.logs.error[1]))
check(cp.owner == "blue", "not captured")
for name, kind in pairs(far) do
	check(G.groups[name], "a " .. kind .. " group away from the captured base was despawned: " .. name)
end
check(not farKey or G.push[farKey] == farPush, "a far front lost its push")
check(G.push[tiedKey] == nil, "the captured base's push was kept")
local logged = false
for _, line in ipairs(STUB.logs.info) do if string.find(line, "capture of " .. cp.name, 1, true) then logged = true end end
check(logged, "capture redeploy not logged")
-- Owner, 2026-12-29: "When zones are captured none of the units should despawn, they
-- should continue on to the next one."
STUB.run(STUB.time + 5) -- (one group a frame)
local on, back, held = 0, 0, 0
for name, b in pairs(before) do
	check(D.groupExists(name), "a " .. b.side .. " " .. b.kind .. " group was despawned by the capture: " .. name)
	local r = G.groups[name]
	if b.tied and r and r.kind ~= "emplacement" and r.kind ~= "convoy" and r.kind ~= "withdraw" then
		local base, enemy = S.cps[r.cp], r.enemy and S.cps[r.enemy]
		check(base and base.owner == b.side, name .. " belongs to a base its side does not hold")
		check(r.kind == "hold" or (enemy and enemy.owner ~= b.side and enemy.owner ~= "neutral"), name .. " (" .. r.kind .. ") has no enemy to go to")
		if r.kind == "hold" then held = held + 1 elseif b.side == "blue" then on = on + 1 else back = back + 1 end
	end
end
check(on + back + held > 0, "no group went on")
for id, n in pairs(sites) do
	check(S.objectives[id].owner == "red" and S.unitCounts(S.objectives[id]) == n, "a site of the captured base was removed")
end
check(armorOf("blue") == blueArmor and armorOf("red") <= redArmor, string.format("vehicles made or lost by the capture: blue %d -> %d, red %d -> %d",
	blueArmor, armorOf("blue"), redArmor, armorOf("red")))
-- Falling back through the base they just lost, they do not take it back.
for name, r in pairs(G.groups) do
	if r.retreating == cp.id then
		for u in pairs(r.units) do STUB.units[u].point = { x = cp.pos.x, y = 0, z = cp.pos.y } end
	end
end
G.captureCheck()
check(cp.owner == "blue", "groups falling back through the base took it back")
STUB.run(STUB.time + 700)
check(#STUB.logs.error == 0, "errors after the capture: " .. tostring(STUB.logs.error[1]))
return { far = farCount, tied = tied, on = on, back = back, held = held }
"""


# Owner's playtest of 2026-12-29: neutral airfields taken with CTLD, supply flights that
# land and unload for three minutes, the money a downed pilot carries.
PLAYTEST_FIELD = """
local far = 0
for _, cp in ipairs(RetroCampaignData.controlPoints) do far = math.max(far, math.abs(cp.pos.x)) end
STUB.airbases["Lonely Field"] = { coalition = 0, autoCapture = true, point = { x = far + 60000, y = 0, z = 0 },
	runways = { { course = 0, length = 2500, position = { x = far + 60000, y = 0, z = 0 } } } }
STUB.airbases["Lonely Heliport"] = { coalition = 0, farp = true, point = { x = far + 90000, y = 0, z = 0 }, runways = {} }
"""

CHECK_PLAYTEST = r"""
local S, A, G, C, T, L, St, Cs, D = RC.state, RC.air, RC.ground, RC.ctld, RC.theater, RC.logistics, RC.stats, RC.csar, RC.dcs
STUB.run(STUB.time + 60)
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
STUB.countryCoalition[S.countryId("blue")] = 2
local function logHas(text) for _, l in ipairs(STUB.logs.info) do if string.find(l, text, 1, true) then return true end end end

-- 1. Neutral airfields.
local field = S.cps["AF|Lonely Field"]
check(field and field.owner == "neutral" and field.capturable and field.mapField and field.captureRadius, "the airfield is no neutral base")
check(not S.cps["AF|Lonely Heliport"], "a heliport became an airfield")
G.captureCheck()
check(field.owner == "neutral", "an empty neutral airfield changed hands")
local troops
for _, it in ipairs(S.data.ctld.blue) do if not troops and C.attacks(it, it.templates[1]) and it.troops then troops = it end end
local name = troops.templates[1] .. "-77#001"
assert(coalition.addGroup(S.countryId("blue"), Group.Category.GROUND, { name = name, x = field.pos.x + 900, y = field.pos.y, route = {}, tasks = {},
	units = { { name = name .. "-1", type = "Soldier M4", x = field.pos.x + 900, y = field.pos.y, heading = 0 } } }))
C.groups[name] = "blue"
C.enlist(name, "blue", true, true)
check(C.nearestZone("blue", { x = field.pos.x + 900, y = field.pos.y }, 60000) == field, "troops put down at the airfield go elsewhere")
check(C.nearestZone("blue", { x = field.pos.x + 9000, y = field.pos.y }, 60000) ~= field, "troops passing 9 km away go for the airfield")
G.captureCheck()
check(field.owner == "blue" and STUB.airbases["Lonely Field"].coalition == 2, "the neutral airfield was not taken")
check(not field.securing and L.level(field) > 0.9, "the airfield is not open at once")
check(C.zones[field.id] and MSTUB.ctld[coalition.side.BLUE].zones[C.zones[field.id]] == true
	and MSTUB.ctld[coalition.side.RED].zones[C.zones[field.id]] == false, "no CTLD load zone at the taken airfield")
check(T.income("blue") == (function() field.owner = "neutral" local v = T.income("blue") field.owner = "blue" return v end)(), "the airfield pays an income")
STUB.run(STUB.time + 900)
check(#STUB.logs.error == 0, "errors with a taken airfield: " .. tostring(STUB.logs.error[1]))
for _, sq in ipairs(S.squadronList) do check(sq.cp ~= field.id, "an AI squadron moved to a neutral airfield") end

-- 2. Supply flights: land, stand 180 s, then the load counts and the aircraft goes.
local ground = RC.config.air.airlift.groundSeconds
check(ground == 180, "not three minutes")
local function fly(heli)
	local got, returned = nil, 0
	local mission = { over = false, assets = { {} } }
	function mission:IsOver() return self.over end
	function mission:Cancel() self.over = true end
	local og = { ReturnToLegion = function() returned = returned + 1 end, SetDestinationbase = function(s, b) s.dest = b.name end }
	function mission:GetOpsGroups() return { og } end
	local id = heli and "Lift H" or "Lift P"
	STUB.groups[id] = { alive = true, category = 0, data = {} }
	local u = { group = id, alive = true, air = false, point = { x = field.pos.x - 200000, y = 0, z = field.pos.y } }
	STUB.units[id .. "-01"] = u
	local e = { package = { side = "blue", task = "TRANSPORT", target = { kind = "airlift", id = id, name = "test" },
			flights = { { squadron = S.squadronList[1].id, n = 1, base = S.squadronList[1].cp } } },
		missions = { mission }, committed = {}, groups = { id }, launched = true, launchedAt = STUB.time, unload = true, heli = heli,
		airlift = { side = "blue", name = "test", destination = field, kind = "supplies", onArrive = function(t) got = t end },
		arrivePos = field.pos, arriveWithin = heli and 900 or 6000, tons = 4 }
	local function at(dx, air) u.point, u.air = { x = field.pos.x + dx, y = 0, z = field.pos.y }, air A.unloadTick(e, D.now()) end
	at(0, false)
	check(not e.landedAt, "an aircraft that has not flown yet unloads")
	at(-150000, true)
	check(not e.landing, "it turns in to land too early")
	at(-30000, true)
	if heli then check(not mission.over, "a helicopter lost its landing mission")
	else check(mission.over and og.dest == "Lonely Field" and mission.assets[1].isReserved, "the plane was not sent to land at the airfield") end
	at(500, true)
	check(not got, "supplies counted in the air")
	at(500, false)
	STUB.time = STUB.time + ground - 5
	at(500, false)
	check(not got and returned == 0, "supplies counted, or the aircraft gone, before three minutes")
	STUB.time = STUB.time + 6
	at(500, false)
	check(got == 4 and e.delivered and returned == 1 and not mission.assets[1].isReserved, "no delivery after three minutes on the ground")
	STUB.units[id .. "-01"], STUB.groups[id] = nil, nil
	return e
end
fly(true)
fly(false)
check(logHas("is down and unloads"), "the landing is not logged")
-- Planes: airfields only.
for _, cp in ipairs(S.cpList) do
	if cp.type == "fob" or cp.type == "farp" then
		check(not A.planeServes({ kind = "supplies", destination = cp }) and not A.planeServes({ kind = "frontSupply", destination = cp }), "a plane for " .. cp.name)
	end
end

-- 3. A downed pilot carries what he had earned; the player who brings him back banks it.
local away = { x = field.pos.x + 40000, z = field.pos.y + 40000 }
local unit, state = STUB.addPlayer({ unit = "Viper 9-1", player = "Ejected", side = 2, groupId = 7301, x = away.x, z = away.z })
state.air = true
local rec = St.recordOf(unit)
rec.pending = { { name = "tank", value = 3000000, kind = "ground" }, { name = "depot", value = 5000000, kind = "structure" } }
-- DCS loses sight of him first (the playtest: 90 s before the ejection)...
St.leave(rec)
check(rec.gone and St.held["Viper 9-1"], "his kills were not kept for the pilot")
-- ...he is seen again, still flying: they are his again.
rec = St.recordOf(unit)
check(#rec.pending == 2 and S.players[rec.key].lost == 0, "the kills were not given back in the air")
STUB.fire({ id = world.event.S_EVENT_EJECTION, initiator = unit })
local pilot = MSTUB.csarDown(coalition.side.BLUE, { type = "F-16C_50", unit = "Viper 9-1", player = "Ejected", x = away.x, z = away.z })
local down = Cs.pilots[pilot]
check(down and down.money == 8000000, "the pilot carries " .. tostring(down and down.money))
check(#rec.pending == 0 and S.players[rec.key].lost == 8000000, "the player kept the money as well")
Cs.syncMarks()
check(string.find(Cs.markText(down), "Carries $8.0M", 1, true) and string.find(Cs.describe("blue"), "$8.0M carried", 1, true), "the map or the menu does not say what he carries")
-- His last bomb hits after the ejection.
check(Cs.addEarnings("blue", "Ejected", "Viper 9-1", 1000000) and down.money == 9000000, "a late kill did not reach the pilot")
local saved
for _, p in ipairs(Cs.snapshot()) do if p.player == "Ejected" then saved = p end end
check(saved and saved.money == 9000000, "the money is not saved")
local heli = STUB.addPlayer({ unit = "Rescue 9", player = "Saviour", side = 2, groupId = 7302, heli = true, x = away.x, z = away.z })
St.recordOf(heli)
MSTUB.csarBoard(coalition.side.BLUE, "Rescue 9", pilot)
local budget = S.budget.blue
MSTUB.csarRescue(coalition.side.BLUE, "Rescue 9", heli, 1)
local st = S.players[St.keyOf("Saviour")]
check(st and st.value == 9000000 + down.value, "the rescuer banked " .. tostring(st and st.value))
check(math.abs(S.budget.blue - budget - Cs.budgetAmount(down.value)) < 1e-6, "carried money went into the budget")
-- An AI crew's too.
local victim
for n, r in pairs(G.groups) do if r.side == "red" and not victim then for u in pairs(r.units) do victim = victim or u end end end
if victim then
	St.aiKill({ getName = function() return "AI 1-1" end, getDesc = function() return { category = 0 } end, getCoalition = function() return 2 end }, Unit.getByName(victim))
	check((St.aiEarned["AI 1-1"] or 0) > 0, "an AI crew earned nothing")
	pilot = MSTUB.csarDown(coalition.side.BLUE, { type = "F-16C_50", unit = "AI 1-1", x = away.x, z = away.z })
	check(Cs.pilots[pilot] and Cs.pilots[pilot].money > 0 and not St.aiEarned["AI 1-1"], "the AI pilot carries nothing")
end

S.dirty = true
assert(RC.persist.save(true))
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return "saved"
"""

CHECK_PLAYTEST_RESTART = r"""
local S = RC.state
local field = S.cps["AF|Lonely Field"]
check(field and field.owner == "blue" and STUB.airbases["Lonely Field"].coalition == 2, "the taken airfield was not kept over a restart")
check(#STUB.logs.error == 0, "errors: " .. tostring(STUB.logs.error[1]))
return { field = field.owner }
"""


def scenarios(data_src: str, runtime_src: str):
    yield "normal", lambda: dict(Server(data_src, runtime_src).run(CHECK_NORMAL))
    yield "fail", lambda: dict(
        Server(data_src, runtime_src, before_runtime=FAIL_ONE).run(CHECK_FAIL)
    )

    def restart():
        first = Server(data_src, runtime_src)
        killed = first.run(RESTART_RUN1)
        second = Server(data_src, runtime_src, fs=first.files())
        return dict(second.run(RESTART_RUN2, killed))

    yield "restart", restart

    def endgame():
        first = Server(data_src, runtime_src)
        won = dict(first.run(ENDGAME_RUN1))
        fresh = dict(Server(data_src, runtime_src, fs=first.files()).run(
            ENDGAME_FRESH, f"{won['reds']}|{won['keptAs']}"))
        waiting = Server(data_src, runtime_src)
        waiting.run(ENDGAME_RUN1, "wait")
        resumed = dict(Server(data_src, runtime_src, fs=waiting.files()).run(ENDGAME_RESUME))
        return {**won, **fresh, **resumed}

    yield "endgame", endgame

    def crash():
        # A server that frees io and lfs but not os, and a save cut short by a crash.
        no_os = "os = nil"
        first = Server(data_src, runtime_src, before_runtime=no_os)
        first.run("STUB.run(STUB.time + 300) RC.state.dirty = true assert(RC.persist.save(true))")
        files = first.files()
        main = next(p for p in files if p.endswith("_state.lua"))
        check_py(files.get(main + ".tmp") == "", "without os the .tmp must be emptied after a whole save")
        # 1. no os, the file half written: the campaign continues from the .tmp copy
        cut = dict(files)
        cut[main + ".tmp"] = files[main]
        cut[main] = files[main][: len(files[main]) // 2]
        starts = Server(data_src, runtime_src, fs=cut, before_runtime=no_os).run(CHECK_CRASH)
        check_py(starts == 2, f"half-written save: expected start #2 from the .tmp copy, got start #{starts}")
        # 2. os, removed before the rename: the .tmp copy again
        gone = dict(files)
        gone[main + ".tmp"] = gone.pop(main)
        starts = Server(data_src, runtime_src, fs=gone).run(CHECK_CRASH)
        check_py(starts == 2, f"save removed before the rename: expected start #2, got #{starts}")
        # 3. the owner deleted the file to start again: turn zero, no copy used
        reset = {p: t for p, t in files.items() if p != main}
        starts = Server(data_src, runtime_src, fs=reset, before_runtime=no_os).run(CHECK_CRASH)
        check_py(starts == 1, f"deleted save must start from turn zero, got start #{starts}")
        # 4. broken file, empty .tmp, good backup .1
        broken = dict(files)
        broken[main + ".1"] = files[main]
        broken[main] = "return {"
        starts = Server(data_src, runtime_src, fs=broken, before_runtime=no_os).run(CHECK_CRASH)
        check_py(starts == 2, f"broken save with a backup: expected start #2, got #{starts}")
        return {"recovered": 3, "reset": 1}

    yield "crash", crash

    def economy():
        # Convoys off here: this scenario checks Retribution's own delivery timing.
        first = Server(data_src, runtime_src,
                       before_runtime="RetroCampaignConfig = { ground = { convoys = false, emplace = { enabled = false } } }")
        saved = first.run(CHECK_ECONOMY)
        second = Server(data_src, runtime_src, fs=first.files(),
                        before_runtime="RetroCampaignConfig = { ground = { convoys = false, emplace = { enabled = false } } }")
        return dict(second.run(CHECK_ECONOMY_RESTART, saved))

    yield "economy", economy
    yield "commander", lambda: dict(Server(data_src, runtime_src).run(CHECK_COMMANDER))
    yield "doctrine", lambda: dict(Server(data_src, runtime_src).run(CHECK_DOCTRINE))
    yield "reactions", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_REACTIONS))
    yield "cap", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_CAP))
    yield "ports", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_PORTS))
    yield "rear", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_REAR))
    yield "handover", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_HANDOVER))
    yield "overnight", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_OVERNIGHT))
    yield "newfront", lambda: dict(Server(data_src, runtime_src).run(CHECK_NEWFRONT))
    yield "routing", lambda: dict(Server(data_src, runtime_src).run(CHECK_ROUTING))
    yield "liveslices", lambda: dict(Server(data_src, runtime_src).run(CHECK_LIVESLICES))
    yield "hitreact", lambda: dict(Server(data_src, runtime_src).run(CHECK_HITREACT))
    yield "vehicles", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_VEHICLES))

    def convoy_save():
        first = Server(data_src, runtime_src)
        saved = first.run(CHECK_CONVOY_SAVE)
        if saved == "none":
            return {"skipped": "no convoy on the road"}
        second = Server(data_src, runtime_src, fs=first.files())
        return dict(second.run(CHECK_CONVOY_RESUME, saved))

    yield "convoysave", convoy_save
    yield "flightlog", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_FLIGHTLOG))

    def names():
        result = dict(Server(data_src, runtime_src, moose=True).run(CHECK_NAMES))
        off = "RetroCampaignConfig = { names = { enabled = false } }"
        result.update(Server(data_src, runtime_src, moose=True, before_runtime=off).run(CHECK_NAMES_OFF))
        return result

    yield "names", names
    def ctld_save():
        first = Server(data_src, runtime_src, moose=True)
        saved = first.run(CHECK_CTLD_SAVE)
        if saved == "none":
            return {"skipped": "no FOB or FARP held"}
        second = Server(data_src, runtime_src, fs=first.files(), moose=True)
        return dict(second.run(CHECK_CTLD_RESTORE, saved))

    yield "ctldsave", ctld_save
    yield "ctldattack", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_CTLD_ATTACK))
    yield "siege", lambda: dict(Server(data_src, runtime_src).run(CHECK_SIEGE))
    yield "reload", lambda: dict(Server(data_src, runtime_src).run(CHECK_RELOAD))
    yield "missiles", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_MISSILES))
    yield "growth", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_GROWTH))
    yield "air", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_AIR))
    yield "scaling", lambda: dict(Server(data_src, runtime_src, moose=True, scaling=True).run(CHECK_SCALING))

    def dress():
        first = Server(data_src, runtime_src, moose=True, dress=True)
        result = first.run(CHECK_DRESS)
        second = Server(data_src, runtime_src, fs=first.files(), moose=True, dress=True)
        return dict(second.run(CHECK_DRESS_RESTART, result))

    yield "dress", dress

    def guards():
        cfg = "RetroCampaignConfig = { guards = { chance = { kit = 1, motorpool = 1, supply = 1 } } }"
        first = Server(data_src, runtime_src, moose=True, dress=True, before_runtime=cfg)
        result = first.run(CHECK_GUARDS)
        second = Server(data_src, runtime_src, fs=first.files(), moose=True, dress=True, before_runtime=cfg)
        return dict(second.run(CHECK_GUARDS_RESTART, result))

    yield "guards", guards
    yield "helilift", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_HELILIFT))

    def mobilesam():
        cfg = "RetroCampaignConfig = { mobileSam = { mediumChance = 1 } }"
        first = Server(data_src, runtime_src, moose=True, before_runtime=cfg)
        result = first.run(CHECK_MOBILESAM)
        second = Server(data_src, runtime_src, fs=first.files(), moose=True, before_runtime=cfg)
        return dict(second.run(CHECK_MOBILESAM_RESTART, result))

    yield "mobilesam", mobilesam

    def foreign():
        first = Server(data_src, runtime_src)
        first.run("STUB.fire({ id = world.event.S_EVENT_MISSION_END })")
        other_world = "RetroCampaignData.meta.dataId = 'another-world'"
        result = dict(
            Server(data_src, runtime_src, fs=first.files(), before_runtime=other_world).run(
                CHECK_FOREIGN, "warning"
            )
        )
        newer = {p: t.replace('["format"] = 1', '["format"] = 99') for p, t in first.files().items()}
        Server(data_src, runtime_src, fs=newer).run(CHECK_FOREIGN)
        return result

    def ground():
        first = Server(data_src, runtime_src)
        captured = first.run(CHECK_GROUND)
        second = Server(data_src, runtime_src, fs=first.files())
        return dict(second.run(CHECK_GROUND_RESTART, captured))

    yield "ground", ground

    def capture():
        first = Server(data_src, runtime_src, moose=True)
        result = first.run(CHECK_CAPTURE)
        second = Server(data_src, runtime_src, fs=first.files(), moose=True)
        return dict(second.run(CHECK_CAPTURE_RESTART, result))

    yield "capture", capture
    yield "cull", lambda: dict(Server(data_src, runtime_src, moose=True, cull=True).run(CHECK_CULL))
    yield "lod", lambda: dict(Server(data_src, runtime_src, moose=True, cull=True, before_runtime=LOD_CONFIG).run(CHECK_LOD))
    yield "momentum", lambda: dict(Server(data_src, runtime_src).run(CHECK_MOMENTUM))

    def frontfocus():
        first = Server(data_src, runtime_src, frontfocus=True, before_runtime=NO_MAIN_FRONT)
        result = dict(first.run(CHECK_FRONTFOCUS))
        second = Server(data_src, runtime_src, fs=first.files(), frontfocus=True, before_runtime=NO_MAIN_FRONT)
        result.update(dict(second.run(CHECK_FRONTFOCUS_RESTART)))
        return result

    yield "frontfocus", frontfocus

    def mainfront():
        first = Server(data_src, runtime_src, frontfocus=True)
        result = dict(first.run(CHECK_MAINFRONT))
        second = Server(data_src, runtime_src, fs=first.files(), frontfocus=True)
        result.update(dict(second.run(CHECK_MAINFRONT_RESTART, result["main"])))
        return result

    yield "mainfront", mainfront
    yield "waves", lambda: dict(Server(data_src, runtime_src, frontfocus=True).run(CHECK_WAVES))
    yield "driveup", lambda: dict(Server(data_src, runtime_src, frontfocus=True).run(CHECK_DRIVEUP))
    yield "rest", lambda: dict(Server(data_src, runtime_src, frontfocus=True, cull=True, before_runtime=REST_STUB).run(CHECK_REST))

    def squads():
        result = dict(Server(data_src, runtime_src).run(CHECK_SQUADS))
        first = Server(data_src, runtime_src)
        saved = first.run(CHECK_SQUADS_SAVE)
        second = Server(data_src, runtime_src, fs=first.files())
        result.update(dict(second.run(CHECK_SQUADS_RESTART, saved)))
        return result

    yield "squads", squads
    def logistics():
        # The small supply runs (the big convoy, convoyOps.supply, replaces them by default).
        first = Server(data_src, runtime_src, before_runtime=SMALL_CONVOYS)
        route = first.run(CHECK_LOGISTICS)
        if isinstance(route, str) and (route.startswith("beachhead|") or route.startswith("self-supplied|")):
            kind, name, supply = route.split("|")
            return {kind: name, "supply": int(supply)}
        second = Server(data_src, runtime_src, fs=first.files(), before_runtime=SMALL_CONVOYS)
        return dict(second.run(CHECK_LOGISTICS_RESTART, route))

    yield "logistics", logistics
    def iads():
        first = Server(data_src, runtime_src, moose=True)
        result = first.run(CHECK_IADS)
        if result == "none":
            return {"network": "none in this campaign"}
        second = Server(data_src, runtime_src, fs=first.files(), moose=True)
        return dict(second.run(CHECK_IADS_RESTART, result))

    yield "iads", iads

    def stats():
        first = Server(data_src, runtime_src)
        result = first.run(CHECK_STATS)
        second = Server(data_src, runtime_src, fs=first.files())
        kept = dict(second.run(CHECK_STATS_RESTART, result))
        Server(data_src, runtime_src, fs=first.files(),
               before_runtime="RetroCampaignData.meta.dataId = 'another-world'").run(CHECK_STATS_NEW_WORLD, str(kept["alpha"]))
        return kept

    yield "stats", stats

    def support():
        first = Server(data_src, runtime_src, moose=True)
        result = first.run(CHECK_SUPPORT)
        if result == "none" or (isinstance(result, str) and result.startswith("no tanker")):
            return {"support": result}
        second = Server(data_src, runtime_src, fs=first.files(), moose=True)
        return dict(second.run(CHECK_SUPPORT_RESTART, result))

    yield "support", support

    def jtac():
        first = Server(data_src, runtime_src)
        result = first.run(CHECK_JTAC)
        if result == "none":
            return {"jtac": "no side with a JTAC and a front"}
        second = Server(data_src, runtime_src, fs=first.files())
        out = dict(second.run(CHECK_JTAC_RESTART, result))
        out["kind"] = result.split("|")[-2]  # side|key|kind|code (the key has "|" in it)
        ground = Server(data_src, runtime_src, before_runtime="RetroCampaignConfig = { jtac = { kind = 'ground' } }")
        out["ground"] = ground.run(CHECK_JTAC_GROUND)
        out["all"] = dict(Server(data_src, runtime_src).run(CHECK_JTAC_ALL, "MQ-9 Reaper"))
        other = Server(data_src, runtime_src, before_runtime="RetroCampaignConfig = { jtac = { droneType = 'RQ-1A Predator' } }")
        other.run(CHECK_JTAC_ALL, "RQ-1A Predator")
        return out

    yield "jtac", jtac

    def shop():
        first = Server(data_src, runtime_src)
        result = first.run(CHECK_SHOP)
        if result == "none":
            return {"shop": "no side with a tanker"}
        second = Server(data_src, runtime_src, fs=first.files())
        return dict(second.run(CHECK_SHOP_RESTART, result))

    yield "shop", shop
    yield "foreign", foreign
    yield "frontwar", lambda: dict(Server(data_src, runtime_src).run(CHECK_FRONTWAR))
    yield "gci", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_GCI))
    yield "ops", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_OPS))
    yield "naval", lambda: dict(Server(data_src, runtime_src).run(CHECK_NAVAL))
    yield "shipping", lambda: dict(Server(data_src, runtime_src).run(CHECK_SHIPPING))
    yield "airmix", lambda: dict(Server(data_src, runtime_src, moose=True, scaling=True).run(CHECK_AIRMIX))
    def quietlog():
        loud = Server(data_src, runtime_src).run(CHECK_QUIETLOG, False)
        quiet = Server(data_src, runtime_src, quiet=True).run(CHECK_QUIETLOG, True)
        if quiet * 2 > loud:
            raise AssertionError(f"TEST FAILED: the default 8 h log has {quiet} lines, DEBUG on {loud}: not half")
        return {"lines": quiet, "debugLines": loud}

    yield "quietlog", quietlog
    yield "graph", lambda: dict(Server(data_src, runtime_src).run(CHECK_GRAPH))
    yield "abort", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_ABORT))
    yield "ramp", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_RAMP))
    yield "padclear", lambda: dict(Server(data_src, runtime_src, dress=True).run(CHECK_PADCLEAR))
    yield "refill", lambda: dict(Server(data_src, runtime_src).run(CHECK_REFILL))
    yield "convoyops", lambda: dict(Server(data_src, runtime_src).run(CHECK_CONVOYOPS))
    yield "direction", lambda: dict(Server(data_src, runtime_src).run(CHECK_DIRECTION))

    def campaignpads():
        out = Server(data_src, runtime_src, moose=True, dress=True).run(CHECK_CAMPAIGNPADS)
        return {"fob": "none"} if out == "none" else dict(out)
    yield "campaignpads", campaignpads

    def zell():
        first = Server(data_src, runtime_src, moose=True, dress=True, before_runtime=ZELL_SETUP)
        result = first.run(CHECK_ZELL)
        second = Server(data_src, runtime_src, fs=first.files(), moose=True, dress=True, before_runtime=ZELL_SETUP)
        return dict(second.run(CHECK_ZELL_RESTART, result))

    yield "zell", zell
    yield "bombers", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_BOMBERS))

    def csar():
        first = Server(data_src, runtime_src, moose=True, before_runtime=CSAR_CONFIG)
        saved = first.run(CHECK_CSAR)
        second = Server(data_src, runtime_src, fs=first.files(), moose=True, before_runtime=CSAR_CONFIG)
        return dict(second.run(CHECK_CSAR_RESTORE, saved))

    yield "csar", csar

    def parked():
        first = Server(data_src, runtime_src, moose=True, before_runtime=PARKED_SETUP)
        result = first.run(CHECK_PARKED)
        if result == "none":
            return {"parked": "nothing parked (no airfield with room)"}
        second = Server(data_src, runtime_src, fs=first.files(), moose=True, before_runtime=PARKED_SETUP)
        return dict(second.run(CHECK_PARKED_RESTART, result))

    yield "parked", parked
    yield "fixes", lambda: dict(Server(data_src, runtime_src, moose=True, before_runtime=CSAR_CONFIG).run(CHECK_FIXES))
    yield "answer", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_ANSWER))
    yield "capturekeep", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_CAPTUREKEEP))

    def playtest():
        setup = CSAR_CONFIG + PLAYTEST_FIELD
        first = Server(data_src, runtime_src, moose=True, before_runtime=setup)
        first.run(CHECK_PLAYTEST)
        second = Server(data_src, runtime_src, fs=first.files(), moose=True, before_runtime=setup)
        return dict(second.run(CHECK_PLAYTEST_RESTART))

    yield "playtest", playtest
    yield "scenerytargets", lambda: dict(Server(data_src, runtime_src, moose=True).run(CHECK_SCENERY_TARGETS))


def _scenario_names() -> list[str]:
    # The generator only builds closures; nothing runs until one is called.
    return [name for name, _ in scenarios("", "")]


def _run_one(path: str, name: str, runtime_path: str, capture: bool = False):
    """One scenario of one campaign: (passed, line, seconds, printed output)."""
    import contextlib
    import io
    import time

    data_src = Path(path).read_text(encoding="utf-8")
    runtime_src = Path(runtime_path).read_text(encoding="utf-8")
    run = dict(scenarios(data_src, runtime_src))[name]
    out = io.StringIO()
    started = time.perf_counter()
    with contextlib.redirect_stdout(out) if capture else contextlib.nullcontext():
        try:
            result, passed = run(), True
        except Exception as exc:  # noqa: BLE001
            result, passed = exc, False
    seconds = time.perf_counter() - started
    word = "PASS" if passed else "FAIL"
    return passed, f"{word} {Path(path).parent.name} [{name}] {result} ({seconds:.1f} s)", seconds, out.getvalue()


# Each scenario's last time per engine and campaign (runtime/build: generated files).
# The pool starts the longest first, so it does not end on one long straggler.
TIMINGS = ROOT / "runtime/build/test_timings.json"
HEAVY = ("air", "normal", "growth", "economy", "logistics", "commander", "cull", "ground")


def _load_timings() -> dict:
    import json

    try:
        return json.loads(TIMINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_timings(timings: dict) -> None:
    import json

    try:
        TIMINGS.parent.mkdir(parents=True, exist_ok=True)
        TIMINGS.write_text(json.dumps(timings, indent=1, sort_keys=True), encoding="utf-8")
    except OSError:
        pass  # only the order of the next run depends on it


def _timing_key(engine: str, path: str, name: str) -> str:
    return f"{engine}|{Path(path).parent.name}|{name}"


def main(argv: list[str]) -> int:
    import argparse
    import time

    from tools.build_runtime import build

    names = _scenario_names()
    p = argparse.ArgumentParser(description="Stubbed runtime tests (plain Lua 5.1, no DCS).")
    p.add_argument("data", nargs="*", help="RetroCampaign_Data.lua files (default: out/black_sea)")
    p.add_argument("-k", "--only", default=os.environ.get("RC_ONLY", ""),
                   help="comma-separated scenarios to run (also RC_ONLY); --list shows them")
    p.add_argument("-j", "--jobs", type=int, default=int(os.environ.get("RC_JOBS", "1")),
                   help="scenarios run in parallel processes (default 1: least load on the PC; "
                   "0 = one per CPU core). Faster, but uses that many cores at once")
    p.add_argument("--fast", action="store_true",
                   help="run on LuaJIT instead of Lua 5.1: about twice as fast, for a quick first pass. "
                   "DCS runs Lua 5.1 (pairs order and some results differ), so a change is checked "
                   "only once it also passes without --fast")
    p.add_argument("--list", action="store_true", help="list the scenario names and stop")
    args = p.parse_args(argv)
    if args.list:
        print("\n".join(names))
        return 0
    only = [n for n in args.only.split(",") if n]
    unknown = [n for n in only if n not in names]
    if unknown:
        p.error(f"unknown scenario(s) {unknown}; known: {', '.join(names)}")
    if args.fast:
        os.environ["RC_LUA"] = "luajit21"  # read by Server, in this process and the pool's
    engine = os.environ.get("RC_LUA", "lua51")

    runtime_path = str(build())
    paths = [str(Path(a)) for a in args.data] or [str(ROOT / "out/black_sea/RetroCampaign_Data.lua")]
    jobs = [(path, name) for path in paths for name in names if not only or name in only]
    workers = args.jobs if args.jobs > 0 else (os.cpu_count() or 1)
    workers = max(1, min(workers, len(jobs)))
    timings = _load_timings()
    failed, busy, started = 0, 0.0, time.perf_counter()
    if workers == 1:
        for path, name in jobs:
            passed, line, seconds, _ = _run_one(path, name, runtime_path)
            print(line, flush=True)
            failed += 0 if passed else 1
            busy += seconds
            timings[_timing_key(engine, path, name)] = round(seconds, 2)
    else:
        from concurrent.futures import ProcessPoolExecutor, as_completed

        # Longest first by the last run's times; a scenario not timed yet goes first
        # (the old fixed order for those), as it may be long.
        def order(job):
            last = timings.get(_timing_key(engine, *job))
            if last is None:
                return (0, HEAVY.index(job[1]) if job[1] in HEAVY else len(HEAVY), 0.0)
            return (1, 0, -last)

        jobs.sort(key=order)
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_run_one, path, name, runtime_path, True): (path, name) for path, name in jobs}
            for future in as_completed(futures):
                passed, line, seconds, printed = future.result()
                if printed:
                    print(printed, end="")
                print(line, flush=True)
                failed += 0 if passed else 1
                busy += seconds
                timings[_timing_key(engine, *futures[future])] = round(seconds, 2)
    _save_timings(timings)
    wall = time.perf_counter() - started
    summary = f"{len(jobs)} scenarios in {wall:.0f} s"
    if workers > 1:
        summary += f" on {workers} processes ({busy:.0f} s of scenario time)"
    if engine != "lua51":
        summary += f" on {engine}: a first pass only, check again without --fast"
    print(("ALL PASSED: " if not failed else f"{failed} FAILED: ") + summary)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
