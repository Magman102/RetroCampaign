-- preview_run.lua: the converted mission's first minutes outside DCS, for the map
-- preview (converter/preview.py, docs/app-design.md).
--
--   lua5.1 preview_run.lua <dcs_stub.lua> <RetroCampaign_Data.lua> <RetroCampaign.lua> [seconds]
--
-- Loads the DCS stub the runtime tests use (runtime/tests/dcs_stub.lua), the data file
-- and the built runtime, plays `seconds` (default 600) of mission time and returns one
-- JSON text: the campaign as converted (bases, objectives, fronts, routes) and what the
-- server shows by then (every F10 drawing with its geometry, the front line the
-- runtime computed, where the ground groups stand). Run from Python with lupa (the
-- converter sets `arg` and calls dofile), or with a plain Lua 5.1 binary, which prints
-- the JSON after a "PREVIEW-JSON" line.
--
-- The stub records what the runtime does; it does not fight. So this is the start-up
-- picture, not a forecast of the war.

local stubPath, dataPath, runtimePath = arg[1], arg[2], arg[3]
local seconds = tonumber(arg[4] or "600") or 600
assert(stubPath and dataPath and runtimePath, "usage: preview_run.lua <stub> <data> <runtime> [seconds]")

local stdoutWrite = io and io.write -- (the stub replaces io with its file system)
STUB = nil
dofile(stubPath)

-- The stub keeps only the kind and colour of each F10 drawing; the preview needs
-- where it is. Wrap the drawing calls (the stub's own checks still run first).
local GEO = {}
local function v2(p) return { x = p.x, y = p.z } end
local A = trigger.action
local function wrap(name, record)
	local original = A[name]
	if not original then return end
	A[name] = function(...)
		local result = original(...)
		record(...)
		return result
	end
end
wrap("circleToAll", function(coa, id, center, radius, color, fill)
	GEO[id] = { center = v2(center), radius = radius, fill = fill }
end)
wrap("lineToAll", function(coa, id, from, to)
	GEO[id] = { points = { v2(from), v2(to) } }
end)
wrap("textToAll", function(coa, id, point, color, fill, fontSize)
	GEO[id] = { point = v2(point), fill = fill, fontSize = fontSize }
end)
wrap("arrowToAll", function(coa, id, from, to, color, fill)
	GEO[id] = { points = { v2(from), v2(to) }, fill = fill }
end)
wrap("markupToAll", function(shape, coa, id, ...)
	local args, pts = { ... }, {}
	local n = 1
	while type(args[n]) == "table" and type(args[n].z) == "number" do
		pts[#pts + 1] = v2(args[n])
		n = n + 1
	end
	GEO[id] = { points = pts, fill = args[n + 1] }
end)
wrap("setMarkupPositionStart", function(id, p)
	local g = GEO[id]
	if not g then return end
	if g.center then g.center = v2(p)
	elseif g.point then g.point = v2(p)
	elseif g.points and g.points[1] then
		local dx, dy = p.x - g.points[1].x, p.z - g.points[1].y
		for _, q in ipairs(g.points) do q.x, q.y = q.x + dx, q.y + dy end
	end
end)

dofile(dataPath)
local D = RetroCampaignData

-- What the converter's .miz holds before any script runs (as runtime/tests PREPLACE):
-- the warehouses of the airfields, and the carriers and LHAs.
for _, cp in ipairs(D.controlPoints) do
	if cp.dcsAirbaseName then
		local items = {}
		for _, sq in ipairs(D.squadrons or {}) do items[sq.dcsType] = 1 end
		STUB.airbases[cp.dcsAirbaseName] = { coalition = 0, autoCapture = true, items = items }
	end
end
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
			end
		end
	end
end

RetroCampaignConfig = RetroCampaignConfig or {}
RetroCampaignConfig.test = { menu = false }
if not D.layouts then -- data converted before site dressing existed
	RetroCampaignConfig.dress = { enabled = false }
end

local ok, err = pcall(dofile, runtimePath)
local runError = not ok and tostring(err) or nil
if ok then
	ok, err = pcall(STUB.run, seconds)
	if not ok then runError = tostring(err) end
end

---------------------------------------------------------------------------
-- Output
---------------------------------------------------------------------------

local function pt(p) return p and { x = p.x, y = p.y } or nil end
local function list(t, f)
	local out = {}
	for _, v in ipairs(t or {}) do
		local r = f(v)
		if r ~= nil then out[#out + 1] = r end
	end
	return out
end

local campaign = { bases = {}, objectives = {}, fronts = {}, routes = {}, lanes = {} }
local squadronsById = {}
for _, sq in ipairs(D.squadrons or {}) do squadronsById[sq.id] = sq end
for _, cp in ipairs(D.controlPoints) do
	campaign.bases[#campaign.bases + 1] = {
		id = cp.id, name = cp.name, type = cp.type, owner = cp.owner, pos = pt(cp.pos),
		captureRadius = cp.captureRadius, capturable = cp.capturable,
		squadrons = list(cp.squadrons, function(id)
			local sq = squadronsById[id]
			if not sq then return nil end
			return (sq.name or "?") .. " (" .. tostring(sq.dcsType or sq.aircraft or "?") .. ")"
		end),
	}
end
for _, o in ipairs(D.objectives) do
	local types, seen, roles = {}, {}, {}
	for _, g in ipairs(o.groups or {}) do
		if g.iadsRole then roles[#roles + 1] = g.iadsRole end
		for _, u in ipairs(g.units or {}) do
			local t = u.type or u.name
			if t and not seen[t] then
				seen[t] = true
				types[#types + 1] = t
			end
		end
	end
	campaign.objectives[#campaign.objectives + 1] = {
		id = o.id, name = o.name, kind = o.kind, category = o.category, task = o.task,
		owner = o.owner, pos = pt(o.pos), dead = o.dead,
		threatRange = o.threatRange, detectionRange = o.detectionRange,
		types = types, roles = roles,
	}
end
for _, fl in ipairs(D.frontLines or {}) do
	campaign.fronts[#campaign.fronts + 1] = {
		name = fl.name, route = list(fl.route, pt), routeLength = fl.routeLength,
		blueProgress = fl.blueProgress, pos = pt(fl.pos), blueCp = fl.blueCp, redCp = fl.redCp,
	}
end
for name, r in pairs((D.network or {}).routes or {}) do
	campaign.routes[#campaign.routes + 1] = { name = name, kind = r.kind, from = r.from, to = r.to, points = list(r.points, pt) }
end
for name, l in pairs((D.network or {}).lanes or (D.network or {}).shippingLanes or {}) do
	campaign.lanes[#campaign.lanes + 1] = { name = name, points = list(l.points, pt) }
end

local server = { marks = {}, front = { flot = {}, blue = {}, red = {} }, groups = {}, errors = {},
	errorCount = #STUB.logs.error, warningCount = #STUB.logs.warning, runError = runError, seconds = STUB.time }
for i = 1, math.min(20, #STUB.logs.error) do server.errors[i] = STUB.logs.error[i] end
for id, m in pairs(STUB.marks) do
	local g = GEO[id]
	if g and m.kind ~= "pin" and m.kind ~= "player" then
		server.marks[#server.marks + 1] = {
			id = id, kind = m.kind, color = m.color, fill = m.fill or g.fill, coalition = m.coalition,
			lineType = m.lineType, text = m.text, fontSize = g.fontSize,
			center = g.center, radius = g.radius, point = g.point, points = g.points,
		}
	end
end
table.sort(server.marks, function(a, b) return a.id < b.id end)
if RC and RC.frontline and RC.frontline.lines then
	for _, key in ipairs({ "flot", "blue", "red" }) do
		for k, line in ipairs(RC.frontline.lines[key] or {}) do
			server.front[key][k] = list(line, pt)
		end
	end
end
if RC and RC.ground and RC.ground.groups then
	for name, record in pairs(RC.ground.groups) do
		local p = RC.ground.groupPosition and RC.ground.groupPosition(name)
		if p then
			server.groups[#server.groups + 1] = { name = name, kind = record.kind, side = record.side, pos = pt(p) }
		end
	end
	table.sort(server.groups, function(a, b) return a.name < b.name end)
end

local out = {
	meta = { campaign = D.meta.campaign, theater = D.meta.theater, startDate = D.meta.startDate,
		startTime = D.meta.startTime, factions = D.meta.factions, converterVersion = D.meta.converterVersion,
		runtimeVersion = RC and RC.VERSION },
	campaign = campaign, server = server,
}

-- A small JSON writer (Lua 5.1 has none). Tables with keys 1..n are arrays.
local function isArray(t)
	local n = 0
	for _ in pairs(t) do n = n + 1 end
	if n == 0 then return true end
	for i = 1, n do if t[i] == nil then return false end end
	return true
end
local ESC = { ['"'] = '\\"', ['\\'] = '\\\\', ['\b'] = '\\b', ['\f'] = '\\f', ['\n'] = '\\n', ['\r'] = '\\r', ['\t'] = '\\t' }
local function encode(v, buf)
	local t = type(v)
	if t == "nil" then buf[#buf + 1] = "null"
	elseif t == "boolean" then buf[#buf + 1] = v and "true" or "false"
	elseif t == "number" then
		if v ~= v or v == math.huge or v == -math.huge then buf[#buf + 1] = "null"
		elseif v == math.floor(v) and math.abs(v) < 1e15 then buf[#buf + 1] = string.format("%d", v)
		else buf[#buf + 1] = string.format("%.3f", v) end
	elseif t == "string" then
		buf[#buf + 1] = '"' .. v:gsub('[%c"\\]', function(c) return ESC[c] or string.format("\\u%04x", c:byte()) end) .. '"'
	elseif t == "table" then
		if isArray(v) then
			buf[#buf + 1] = "["
			for i, x in ipairs(v) do
				if i > 1 then buf[#buf + 1] = "," end
				encode(x, buf)
			end
			buf[#buf + 1] = "]"
		else
			buf[#buf + 1] = "{"
			local first = true
			for k, x in pairs(v) do
				if type(x) ~= "function" then
					if not first then buf[#buf + 1] = "," end
					first = false
					encode(tostring(k), buf)
					buf[#buf + 1] = ":"
					encode(x, buf)
				end
			end
			buf[#buf + 1] = "}"
		end
	else buf[#buf + 1] = "null" end
end
local buf = {}
encode(out, buf)
PREVIEW_JSON = table.concat(buf)
if PREVIEW_PRINT then
	stdoutWrite("PREVIEW-JSON\n", PREVIEW_JSON, "\n")
end
return PREVIEW_JSON
