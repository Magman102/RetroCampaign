-- map_drawing_dcs_test.lua: the 30-minute DCS check from map_drawing_overhaul.md 4.1.
--
-- What it answers (look at the F10 map, at theatre zoom and zoomed in):
--   1  Does a CONCAVE freeform fill correctly, or does the fill spill outside it?
--   2  How does a long thin band render (the F1 front band), filled and outline-only?
--   3  Does a ZERO-AREA freeform (out along a line and back) draw as a plain line (R1)?
--   4  Text: where is the anchor point (a small cross marks it)? Do sizes 10 / 14 / 20
--      keep their size on screen when you zoom, or scale with the map? Does "\n" break?
--   5  arrowToAll: which end gets the head (Hoggit: the start point)?
--   6  A freeform with 150 points (is there a point limit?)
--   7  Setters, every 5 s: setMarkupColor (circle), setMarkupColorFill (square),
--      setMarkupText (counter), setMarkupPositionStart (a moving circle). Watch from a
--      SECOND client in multiplayer: do the changes reach it?
--   8  Coalition: a text for blue only and one for red only (switch sides to check).
--
-- How to run: a mission with one client slot per side (multiplayer: host plus a second
-- client). Optional trigger zone "MAPTEST" where the drawings go (else the first blue
-- airbase, else the first airbase). Trigger MISSION START -> DO SCRIPT FILE with this
-- file. Then F10 radio menu "Map test": "Draw everything", "Start setter cycle",
-- "Stop setter cycle", "Clear". It writes "[MAPTEST]" lines to dcs.log.
--
-- Raw DCS API only (Lua 5.1, no MOOSE, no MIST): trigger.action.markupToAll,
-- circleToAll, lineToAll, textToAll, arrowToAll, quadToAll, removeMark, setMarkupText,
-- setMarkupColor, setMarkupColorFill, setMarkupPositionStart, outText;
-- trigger.misc.getZone, coalition.getAirbases, world.getAirbases, Airbase:getPoint,
-- timer.scheduleFunction, timer.getTime, missionCommands.addSubMenu / addCommand.
-- Nothing here has been run in DCS yet: it IS the test.

local T = { ids = {}, nextId = 8800000, cycle = false, step = 0 }

local function log(text)
	env.info("[MAPTEST] " .. text)
end

local function say(text)
	trigger.action.outText("[MAPTEST] " .. text, 15)
	log(text)
end

local function newId()
	T.nextId = T.nextId + 1
	T.ids[#T.ids + 1] = T.nextId
	return T.nextId
end

local function try(what, fn, ...)
	local ok, err = pcall(fn, ...)
	if not ok then
		say(what .. " FAILED: " .. tostring(err))
	end
	return ok
end

local function centre()
	local zone = trigger.misc.getZone("MAPTEST")
	if zone and zone.point then
		return { x = zone.point.x, z = zone.point.z }
	end
	local bases = coalition.getAirbases(2)
	if not bases or #bases == 0 then
		bases = world.getAirbases()
	end
	if bases and bases[1] then
		local p = bases[1]:getPoint()
		return { x = p.x + 30000, z = p.z } -- 30 km north of the airfield, clear of its symbol
	end
	return { x = 0, z = 0 }
end

-- x is north, z is east (metres). km helpers around the centre.
local C
local function P(northKm, eastKm)
	return { x = C.x + northKm * 1000, y = 0, z = C.z + eastKm * 1000 }
end

local RED = { 0.9, 0.1, 0.1, 1 }
local BLUE = { 0.1, 0.3, 0.95, 1 }
local AMBER = { 1, 0.72, 0, 1 }
local DARK = { 0.1, 0.1, 0.1, 1 }
local FILL = { 0.45, 0.02, 0.02, 0.25 }
local NONE = { 0, 0, 0, 0 }
local BACK = { 1, 1, 1, 0.55 }

local function label(point, text)
	trigger.action.textToAll(-1, newId(), point, DARK, BACK, 12, true, text)
end

local function cross(point) -- marks a text's anchor point
	local d = 150
	trigger.action.lineToAll(-1, newId(), { x = point.x - d, y = 0, z = point.z }, { x = point.x + d, y = 0, z = point.z }, RED, 1, true, "")
	trigger.action.lineToAll(-1, newId(), { x = point.x, y = 0, z = point.z - d }, { x = point.x, y = 0, z = point.z + d }, RED, 1, true, "")
end

local function freeform(points, color, fill, lineType)
	local args = { 7, -1, newId() }
	for _, p in ipairs(points) do
		args[#args + 1] = p
	end
	args[#args + 1] = color
	args[#args + 1] = fill
	args[#args + 1] = lineType
	args[#args + 1] = true
	args[#args + 1] = ""
	trigger.action.markupToAll(unpack(args))
end

function T.drawAll()
	C = centre()
	-- 1. Concave freeform, filled: a "U" (the fill must stay inside the U).
	try("1 concave", function()
		freeform({ P(0, 0), P(0, 6), P(6, 6), P(6, 4), P(2, 4), P(2, 2), P(6, 2), P(6, 0) }, RED, FILL, 1)
		label(P(7.5, 0), "1 concave U, filled: is the gap between the arms EMPTY?")
	end)
	-- 2. Long thin band (like the F1 front): 40 points per edge, wavy, 1.5 km wide.
	try("2 band", function()
		local filled, outline = {}, {}
		for i = 0, 39 do
			local e = i * 1.0
			filled[#filled + 1] = P(-10 + math.sin(i / 4) * 2, e)
			outline[#outline + 1] = P(-18 + math.sin(i / 4) * 2, e)
		end
		for i = 39, 0, -1 do
			local e = i * 1.0
			filled[#filled + 1] = P(-10 + math.sin(i / 4) * 2 - 1.5, e)
			outline[#outline + 1] = P(-18 + math.sin(i / 4) * 2 - 1.5, e)
		end
		freeform(filled, RED, FILL, 1)
		freeform(outline, RED, NONE, 1)
		label(P(-6.5, 0), "2a long band, filled: fill only between the two wavy edges?")
		label(P(-14.5, 0), "2b long band, outline only (the F1a default)")
	end)
	-- 3. Zero-area freeform: out along a zig-zag and back the same way.
	try("3 zero-area", function()
		local line = { P(-24, 0), P(-26, 5), P(-24, 10), P(-26, 15), P(-24, 20) }
		local pts = {}
		for i = 1, #line do
			pts[#pts + 1] = line[i]
		end
		for i = #line - 1, 2, -1 do
			pts[#pts + 1] = line[i]
		end
		freeform(pts, BLUE, NONE, 2)
		label(P(-22, 0), "3 zero-area freeform (dashed): one clean line, or a mess?")
	end)
	-- 4. Text anchor and size.
	try("4 text", function()
		local sizes = { 10, 14, 20 }
		for k, size in ipairs(sizes) do
			local at = P(-32 - k * 2.5, 0)
			cross(at)
			trigger.action.textToAll(-1, newId(), at, DARK, BACK, size, true, "size " .. size .. ": where is the red cross?")
		end
		local two = P(-42, 0)
		cross(two)
		trigger.action.textToAll(-1, newId(), two, DARK, BACK, 14, true, "line one\nline two (does it break?)")
		label(P(-30, 0), "4 text: zoom in and out: do these keep their size on screen?")
	end)
	-- 5. Arrow from START (east) to END (west): which end has the head?
	try("5 arrow", function()
		trigger.action.arrowToAll(-1, newId(), P(-48, 12), P(-48, 2), BLUE, { 0.1, 0.3, 0.95, 0.3 }, 1, true, "")
		label(P(-46.5, 12), "START")
		label(P(-46.5, 2), "END")
		label(P(-50.5, 2), "5 arrow: head at START (Hoggit) or END?")
	end)
	-- 6. 150 points in one freeform (a circle-ish polygon).
	try("6 many points", function()
		local pts = {}
		for i = 1, 150 do
			local a = i / 150 * 2 * math.pi
			pts[#pts + 1] = P(10 + math.cos(a) * 3, 20 + math.sin(a) * 3)
		end
		freeform(pts, AMBER, { 1, 0.72, 0, 0.2 }, 1)
		label(P(14, 17), "6 freeform with 150 points: complete circle?")
	end)
	-- 7. Setter targets.
	try("7 setter shapes", function()
		T.circle = newId()
		trigger.action.circleToAll(-1, T.circle, P(0, 20), 1500, RED, NONE, 1, true, "")
		T.square = newId()
		trigger.action.quadToAll(-1, T.square, P(-1, 24), P(-1, 27), P(2, 27), P(2, 24), DARK, { 1, 0.72, 0, 0.6 }, 1, true, "")
		T.counter = newId()
		trigger.action.textToAll(-1, T.counter, P(-3, 20), DARK, BACK, 14, true, "counter 0")
		T.mover = newId()
		trigger.action.circleToAll(-1, T.mover, P(-6, 20), 800, BLUE, { 0.1, 0.3, 0.95, 0.3 }, 1, true, "")
		label(P(3, 20), "7 setters: red circle -> colour, square -> fill, counter -> text, blue circle -> moves")
	end)
	-- 8. Coalition-only texts.
	try("8 coalition", function()
		trigger.action.textToAll(2, newId(), P(-55, 0), BLUE, BACK, 14, true, "8 BLUE ONLY: red must not see this")
		trigger.action.textToAll(1, newId(), P(-57, 0), RED, BACK, 14, true, "8 RED ONLY: blue must not see this")
	end)
	say("drawn " .. #T.ids .. " marks around the test centre; see the F10 map")
end

local COLORS = { RED, BLUE, AMBER, DARK }

local function tick(_, time)
	if not T.cycle then
		return nil
	end
	T.step = T.step + 1
	try("setMarkupColor", trigger.action.setMarkupColor, T.circle, COLORS[T.step % 4 + 1])
	try("setMarkupColorFill", trigger.action.setMarkupColorFill, T.square, { COLORS[T.step % 4 + 1][1], COLORS[T.step % 4 + 1][2], COLORS[T.step % 4 + 1][3], 0.6 })
	try("setMarkupText", trigger.action.setMarkupText, T.counter, "counter " .. T.step)
	try("setMarkupPositionStart", trigger.action.setMarkupPositionStart, T.mover, P(-6, 20 + (T.step % 5)))
	log("setter step " .. T.step)
	return time + 5
end

function T.startCycle()
	if not T.circle then
		say("draw everything first")
		return
	end
	if not T.cycle then
		T.cycle = true
		timer.scheduleFunction(tick, nil, timer.getTime() + 5)
		say("setter cycle running: watch from a second client too")
	end
end

function T.stopCycle()
	T.cycle = false
	say("setter cycle stopped at step " .. T.step)
end

function T.clear()
	T.cycle = false
	for _, id in ipairs(T.ids) do
		pcall(trigger.action.removeMark, id)
	end
	T.ids, T.circle = {}, nil
	say("cleared")
end

local root = missionCommands.addSubMenu("Map test")
missionCommands.addCommand("Draw everything", root, T.drawAll)
missionCommands.addCommand("Start setter cycle", root, T.startCycle)
missionCommands.addCommand("Stop setter cycle", root, T.stopCycle)
missionCommands.addCommand("Clear", root, T.clear)
log("loaded; F10 radio menu 'Map test'")
MAPTEST = T
