-- rc_frontline: the front line as a picture of the ground units (plan.md section 9,
-- pillar 1; owner: "based on the ground unit position on and around the front").
--
-- For every front (two bases facing each other) the live line groups of both sides
-- are projected on the front's axis (own base -> enemy base):
--   t = how far forward a group stands, s = where it stands across the front.
-- At sample points across the front the blue edge is the (distance-weighted) forward
-- position of the blue groups near that sample, the red edge the same for red, and
-- the FLOT runs half-way between them. Where one side has nobody near, its edge
-- falls back to that side's average, and with no units at all to the campaign's
-- line position. The lines are smoothed (Chaikin) and never cross: the blue edge is
-- kept at least minGap short of the red one.
-- Those lines follow the units alone. The drawn border (F.edges) counts the bases too, and
-- no base is ever behind the enemy's side of it.
--
-- Cost: fronts x samples (about 20) x groups (about 20). No grid, no terrain calls
-- except the optional water test when drawing. Redrawn every draw.front.seconds if a
-- group moved, and at once after a capture, a collapse or a large move.

RC.frontline = {}
local F = RC.frontline
local D = RC.dcs
local S = RC.state
local T = RC.theater

F.marks = {}
F.signature = nil
F.lines = { flot = {}, blue = {}, red = {} } -- last polylines (for tests and debugging)
F.axes = {} -- per FLOT polyline: { ux, uy } pointing from blue to red
F.recomputes = 0

local LINE_KINDS = { front = true, infantry = true, reinforce = true, intercept = true }

-- Live line groups of one front: { blue = { {t=, s=} }, red = { ... } } in the
-- front's own coordinates (origin `centre`, t along blue -> red, s across).
-- Only a reinforcement still driving up (more than unitDepth from the line) is left
-- out. Every group already in the line counts wherever it stands between the two
-- bases. (Live log, Syria North: `centre` is the line position, and it moves with a
-- breakthrough, 21 km in that run. The old depth test then dropped the other side's
-- groups that stayed behind, and that side's edge was drawn as "nobody there", just
-- ahead of the attacker: the line snapped behind the units that had passed each
-- other.)
function F.frontUnits(blueCp, redCp, centre, ux, uy)
	local cfg = RC.config.draw.front
	local out = { blue = {}, red = {} }
	local function project(p)
		local dx, dy = p.x - centre.x, p.y - centre.y
		return dx * ux + dy * uy, -dx * uy + dy * ux
	end
	local blueEnd, redEnd = project(blueCp.pos), project(redCp.pos)
	for name, record in pairs(RC.ground.groups) do
		if LINE_KINDS[record.kind] and ((record.cp == blueCp.id and record.enemy == redCp.id)
			or (record.cp == redCp.id and record.enemy == blueCp.id)) then
			local p = F.positionOf(name)
			if p then
				local t, s = project(p)
				local counts
				if record.kind == "reinforce" then
					counts = math.abs(t) <= cfg.unitDepth -- still on the road from its base: not the line yet
				else
					counts = t >= blueEnd - cfg.baseMargin and t <= redEnd + cfg.baseMargin
				end
				if counts then
					local side = (record.cp == blueCp.id) and "blue" or "red"
					out[side][#out[side] + 1] = { t = t, s = s }
				end
			end
		end
	end
	return out
end

local function mean(list)
	if #list == 0 then
		return nil
	end
	local total = 0
	for _, u in ipairs(list) do
		total = total + u.t
	end
	return total / #list
end

-- Where a side's edge is at lateral position s: its groups near s, weighted by
-- closeness, blended into `fallback` where nobody is near.
local function edgeAt(list, s, fallback, sigma)
	local sumW, sumT = 0.2, 0.2 * fallback
	local s2 = 2 * sigma * sigma
	for _, u in ipairs(list) do
		local d = u.s - s
		local w = math.exp(-d * d / s2)
		sumW, sumT = sumW + w, sumT + w * u.t
	end
	return sumT / sumW
end

-- One front -> flot, blue, red polylines (world coordinates), its axis and the
-- number of groups that shaped it.
function F.frontLines(blueCp, redCp)
	local cfg = RC.config.draw.front
	local centre = RC.ground.linePosition(blueCp, redCp)
	local ax, ay = redCp.pos.x - blueCp.pos.x, redCp.pos.y - blueCp.pos.y
	local len = math.sqrt(ax * ax + ay * ay)
	if len <= 0 then
		return nil
	end
	local ux, uy = ax / len, ay / len
	local units = F.frontUnits(blueCp, redCp, centre, ux, uy)
	local blueMean, redMean = mean(units.blue), mean(units.red)
	if blueMean and not redMean then
		redMean = blueMean + cfg.emptyGap
	elseif redMean and not blueMean then
		blueMean = redMean - cfg.emptyGap
	elseif not blueMean then
		blueMean, redMean = -cfg.emptyGap / 2, cfg.emptyGap / 2
	end
	local lo, hi = -cfg.minHalfWidth, cfg.minHalfWidth
	for _, list in pairs(units) do
		for _, u in ipairs(list) do
			lo, hi = math.min(lo, u.s - cfg.flank), math.max(hi, u.s + cfg.flank)
		end
	end
	local n = math.max(4, math.ceil((hi - lo) / cfg.step))
	local flot, blue, red = {}, {}, {}
	local function world(t, s)
		return { x = centre.x + ux * t - uy * s, y = centre.y + uy * t + ux * s }
	end
	for k = 0, n do
		local s = lo + (hi - lo) * k / n
		local b = edgeAt(units.blue, s, blueMean, cfg.unitSigma)
		local r = edgeAt(units.red, s, redMean, cfg.unitSigma)
		if r - b < cfg.minGap then -- interleaved units: the edges never cross
			local mid = (r + b) / 2
			b, r = mid - cfg.minGap / 2, mid + cfg.minGap / 2
		end
		flot[#flot + 1], blue[#blue + 1], red[#red + 1] = world((b + r) / 2, s), world(b, s), world(r, s)
	end
	local where = { blue = {}, red = {} }
	-- (a group that got past the enemy's base counts at its height: the base still stands)
	local function height(p)
		return (p.x - centre.x) * ux + (p.y - centre.y) * uy
	end
	local blueEnd, redEnd = height(blueCp.pos), height(redCp.pos)
	for side, list in pairs(units) do
		for _, u in ipairs(list) do
			local t = (side == "blue") and math.min(u.t, redEnd) or (side == "red") and math.max(u.t, blueEnd)
			where[side][#where[side] + 1] = world(t, u.s)
		end
	end
	return flot, blue, red, { ux = ux, uy = uy }, #units.blue + #units.red, where
end

-- Chaikin corner cutting; open lines keep their end points.
function F.smooth(line, passes)
	for _ = 1, passes do
		if #line < 3 then
			break
		end
		local out = { line[1] }
		for i = 1, #line - 1 do
			local a, b = line[i], line[i + 1]
			out[#out + 1] = { x = a.x * 0.75 + b.x * 0.25, y = a.y * 0.75 + b.y * 0.25 }
			out[#out + 1] = { x = a.x * 0.25 + b.x * 0.75, y = a.y * 0.25 + b.y * 0.75 }
		end
		out[#out + 1] = line[#line]
		line = out
	end
	return line
end

local function thin(line, maxPoints)
	if #line <= maxPoints then
		return line
	end
	local out, step = {}, (#line - 1) / (maxPoints - 1)
	for k = 0, maxPoints - 1 do
		out[#out + 1] = line[math.floor(k * step + 0.5) + 1]
	end
	return out
end

local function dist(a, b)
	local dx, dy = a.x - b.x, a.y - b.y
	return math.sqrt(dx * dx + dy * dy)
end

-- Even spacing along a polyline: about `spacing` metres, at most maxPoints points,
-- end points kept.
function F.resample(line, spacing, maxPoints)
	local total = 0
	for i = 2, #line do
		total = total + dist(line[i - 1], line[i])
	end
	if #line < 2 or total <= 0 then
		return line
	end
	local n = math.max(2, math.min(maxPoints, math.floor(total / spacing) + 1))
	local step = total / (n - 1)
	local out, walked, target = { { x = line[1].x, y = line[1].y } }, 0, step
	for i = 2, #line do
		local a, b = line[i - 1], line[i]
		local seg = dist(a, b)
		while seg > 0 and walked + seg >= target and #out < n - 1 do
			local f = (target - walked) / seg
			out[#out + 1] = { x = a.x + (b.x - a.x) * f, y = a.y + (b.y - a.y) * f }
			target = target + step
		end
		walked = walked + seg
	end
	out[#out + 1] = { x = line[#line].x, y = line[#line].y }
	return out
end

local function length(line)
	local total = 0
	for i = 2, #line do
		total = total + dist(line[i - 1], line[i])
	end
	return total
end

local function nearest(points, p)
	local best = math.huge
	for _, q in ipairs(points) do
		local dx, dy = q.x - p.x, q.y - p.y
		local d = dx * dx + dy * dy
		if d < best then
			best = d
		end
	end
	return math.sqrt(best)
end

-- A soft "distance to the nearest point" (log-sum-exp over all points within
-- 6 k of the nearest): like the nearest distance, but it blends where two points are
-- about as near, so the border bends smoothly instead of zig-zagging round each
-- group.
-- (Called for every grid point and both sides, so it keeps no table and takes a square
-- root only for the points near enough to count: the same sum as before, owner's
-- dcs.log 2026-12-02: front line 20 ms a check, up to 57.)
-- A point's `reach` (a base) makes it count that much nearer. `crowd`: at most this many
-- points pull together. Without it 40 groups counted 6 ln 40 = 22 km nearer than the one
-- base they stood at, and the line ran far behind the base (owner, 2026-12-30: "include the
-- bases in calculating the drawing so the line doesnt fall way into the backline").
local softNearest
function F.softNearest(points, p, k, crowd)
	return softNearest(points, p, k, crowd)
end
softNearest = function(points, p, k, crowd)
	local px, py = p.x, p.y
	local best2, bestBase = math.huge, math.huge
	for i = 1, #points do
		local q = points[i]
		local dx, dy = q.x - px, q.y - py
		local d2 = dx * dx + dy * dy
		if q.reach then
			bestBase = math.min(bestBase, math.sqrt(d2) - q.reach)
		elseif d2 < best2 then
			best2 = d2
		end
	end
	local best = math.min(math.sqrt(best2), bestBase)
	local reach = best + 6 * k + 1 -- (beyond this a point adds nothing: e >= 6)
	local reach2 = reach * reach
	local sum = 0
	for i = 1, #points do
		local q = points[i]
		local dx, dy = q.x - px, q.y - py
		local d2 = dx * dx + dy * dy
		if q.reach or d2 < reach2 then
			local e = (math.sqrt(d2) - (q.reach or 0) - best) / k
			if e < 6 then
				sum = sum + math.exp(-e)
			end
		end
	end
	return best - k * math.log(crowd and math.min(sum, crowd) or sum)
end

-- The line `offset` metres to one side of `line` (left of its direction for a
-- positive offset).
local function offsetLine(line, offset)
	local out = {}
	for i = 1, #line do
		local a, b = line[math.max(1, i - 1)], line[math.min(#line, i + 1)]
		local dx, dy = b.x - a.x, b.y - a.y
		local len = math.sqrt(dx * dx + dy * dy)
		if len <= 0 then
			len = 1
		end
		out[i] = { x = line[i].x - dy / len * offset, y = line[i].y + dx / len * offset }
	end
	return out
end

-- Marching squares: the polylines where the grid field f crosses `level`. f[i][j]
-- is at (x0 + i h, y0 + j h), i = 0..nx, j = 0..ny. Pieces are linked through the
-- grid edges they share, so each line comes out whole.
function F.contour(f, nx, ny, level, x0, y0, h)
	local segs, byKey = {}, {}
	local function cross(i1, j1, i2, j2)
		local v1, v2 = f[i1][j1] - level, f[i2][j2] - level
		local t = v1 / (v1 - v2)
		return { x = x0 + (i1 + (i2 - i1) * t) * h, y = y0 + (j1 + (j2 - j1) * t) * h }, i1 .. "," .. j1 .. "," .. i2 .. "," .. j2
	end
	local function seg(e1, e2)
		local k = #segs + 1
		segs[k] = { e1[1], e1[2], e2[1], e2[2] }
		for _, key in ipairs({ e1[2], e2[2] }) do
			byKey[key] = byKey[key] or {}
			byKey[key][#byKey[key] + 1] = k
		end
	end
	for i = 0, nx - 1 do
		for j = 0, ny - 1 do
			local a, b = f[i][j] > level, f[i + 1][j] > level
			local c, d = f[i + 1][j + 1] > level, f[i][j + 1] > level
			local e = {}
			if a ~= b then e[1] = { cross(i, j, i + 1, j) } end
			if b ~= c then e[2] = { cross(i + 1, j, i + 1, j + 1) } end
			if c ~= d then e[3] = { cross(i, j + 1, i + 1, j + 1) } end
			if d ~= a then e[4] = { cross(i, j, i, j + 1) } end
			if e[1] and e[2] and e[3] and e[4] then -- saddle: the centre decides
				local centre = (f[i][j] + f[i + 1][j] + f[i + 1][j + 1] + f[i][j + 1]) / 4 > level
				if centre == a then
					seg(e[1], e[2])
					seg(e[3], e[4])
				else
					seg(e[4], e[1])
					seg(e[2], e[3])
				end
			else
				local found = {}
				for k = 1, 4 do
					if e[k] then found[#found + 1] = e[k] end
				end
				if #found == 2 then
					seg(found[1], found[2])
				end
			end
		end
	end
	local used, lines = {}, {}
	local function other(key, k)
		for _, n in ipairs(byKey[key] or {}) do
			if n ~= k and not used[n] then
				return n
			end
		end
	end
	for k, sg in ipairs(segs) do
		if not used[k] then
			used[k] = true
			local line, keys = { sg[1], sg[3] }, { sg[2], sg[4] }
			for _, forward in ipairs({ true, false }) do
				while true do
					local key = forward and keys[#keys] or keys[1]
					local n = other(key, -1)
					if not n then
						break
					end
					used[n] = true
					local t = segs[n]
					local point, nextKey = t[3], t[4]
					if t[4] == key then
						point, nextKey = t[1], t[2]
					end
					if forward then
						line[#line + 1], keys[#keys + 1] = point, nextKey
					else
						table.insert(line, 1, point)
						table.insert(keys, 1, nextKey)
					end
				end
			end
			lines[#lines + 1] = line
		end
	end
	return lines
end

-- The front as ONE drawing (owner: "smoothly denote blue and red battle lines, and
-- maybe combining the two fronts into one bigger drawing"). Every point of the map
-- belongs to the side whose presence is nearer: presence = its bases (counted baseReach
-- nearer than they are) and the live
-- line groups of its fronts (a soft nearest distance, edgeSoftness, so the border
-- curves smoothly). Where the two meet is the border: half-way between the facing
-- units, between the bases elsewhere, running on from one front to the next. The
-- border is smoothed, and the blue edge is drawn edgeGap / 2 on blue's side of it,
-- the red edge the same on red's side, so the two run parallel and never cross.
-- Only the stretch within edgeReach of both sides is drawn (not the border far
-- behind the lines), on a grid over the fronts' bases and groups grown by
-- edgeMargin.
-- Cost: a grid of at most gridMaxCells points x (bases + groups) distances, every
-- recompute (draw.front.seconds), no terrain calls.
function F.edges(presence, area)
	local cfg = RC.config.draw.front
	local out = { blue = {}, red = {}, border = {} }
	if #presence.blue == 0 or #presence.red == 0 or #area == 0 then
		return out
	end
	local x0, x1, y0, y1 = math.huge, -math.huge, math.huge, -math.huge
	for _, q in ipairs(area) do
		x0, x1 = math.min(x0, q.x), math.max(x1, q.x)
		y0, y1 = math.min(y0, q.y), math.max(y1, q.y)
	end
	x0, x1, y0, y1 = x0 - cfg.edgeMargin, x1 + cfg.edgeMargin, y0 - cfg.edgeMargin, y1 + cfg.edgeMargin
	local h = cfg.gridStep
	local nx, ny = math.ceil((x1 - x0) / h), math.ceil((y1 - y0) / h)
	while (nx + 1) * (ny + 1) > cfg.gridMaxCells do
		h = h * 1.25
		nx, ny = math.ceil((x1 - x0) / h), math.ceil((y1 - y0) / h)
	end
	local k = cfg.edgeSoftness
	local function field(p)
		return softNearest(presence.red, p, k, cfg.edgeCrowd) - softNearest(presence.blue, p, k, cfg.edgeCrowd)
	end
	local f = {}
	for i = 0, nx do
		f[i] = {}
		for j = 0, ny do
			f[i][j] = field({ x = x0 + i * h, y = y0 + j * h })
		end
	end
	local function keep(piece)
		if #piece < 2 or length(piece) < cfg.edgeMinLength then
			return
		end
		local border = F.smooth(F.resample(piece, cfg.resampleStep, 400), cfg.smoothPasses + 1)
		border = F.resample(border, cfg.resampleStep, cfg.edgePoints)
		-- which hand is blue's: the field is positive on blue's side
		local m = border[math.floor((#border + 1) / 2)]
		local probe = offsetLine(border, 500)[math.floor((#border + 1) / 2)]
		local hand = (field(probe) >= field(m)) and 1 or -1
		out.border[#out.border + 1] = border
		out.blue[#out.blue + 1] = offsetLine(border, hand * cfg.edgeGap / 2)
		out.red[#out.red + 1] = offsetLine(border, -hand * cfg.edgeGap / 2)
	end
	for _, line in ipairs(F.contour(f, nx, ny, 0, x0, y0, h)) do
		-- keep the stretches close to both sides; drop short scraps
		local piece = {}
		for _, q in ipairs(line) do
			if nearest(presence.blue, q) <= cfg.edgeReach and nearest(presence.red, q) <= cfg.edgeReach then
				piece[#piece + 1] = q
			else
				keep(piece)
				piece = {}
			end
		end
		keep(piece)
	end
	return out
end

-- All fronts -> { flot = {polylines}, blue = {...}, red = {...}, axes = {...} }.
function F.compute()
	local cfg = RC.config.draw.front
	local result = { flot = {}, blue = {}, red = {}, pairs = {} }
	local axes, unitCount = {}, 0
	local presence, area, inArea = { blue = {}, red = {} }, {}, {}
	for _, cp in ipairs(S.cpList) do
		if cp.owner == "blue" then
			for _, enemy in ipairs(T.frontEnemies(cp)) do
				local flot, blue, red, axis, n, where = F.frontLines(cp, enemy)
				if flot then
					result.flot[#result.flot + 1] = flot
					result.blue[#result.blue + 1] = blue
					result.red[#result.red + 1] = red
					result.pairs[#result.pairs + 1] = { blue = cp, red = enemy }
					for side, list in pairs(where) do
						for _, q in ipairs(list) do
							presence[side][#presence[side] + 1] = q
							area[#area + 1] = q
						end
					end
					for _, base in ipairs({ cp, enemy }) do
						if not inArea[base] then
							inArea[base] = true
							area[#area + 1] = base.pos
						end
					end
					axes[#axes + 1] = axis
					unitCount = unitCount + n
				end
			end
		end
	end
	local fronts = #result.flot
	if fronts > 0 then
		-- Points per polyline: the old line style shares maxSegments between all lines;
		-- a band is one shape per front whatever its points; quads are one mark per point.
		local budget = math.max(6, math.floor(cfg.maxSegments / (3 * fronts)))
		if cfg.style == "band" or cfg.style == "edges" then
			budget = cfg.bandPoints
		elseif cfg.style == "quads" then
			budget = cfg.quadPoints
		end
		for _, name in ipairs({ "flot", "blue", "red" }) do
			for k, line in ipairs(result[name]) do
				result[name][k] = thin(F.smooth(line, cfg.smoothPasses), budget)
			end
		end
	end
	result.axes, result.units = axes, unitCount
	if cfg.style == "edges" then
		for _, cp in ipairs(S.cpList) do
			if (cp.owner == "blue" or cp.owner == "red") and cp.pos and cp.type ~= "offmap" then
				local list = presence[cp.owner]
				list[#list + 1] = { x = cp.pos.x, y = cp.pos.y, reach = cfg.baseReach }
			end
		end
		result.edges = F.edges(presence, area)
		result.presence = presence -- (tests: where each side's groups and bases shaped it)
	end
	return result
end

---------------------------------------------------------------------------
-- Drawing (docs/research/map_drawing_overhaul.md, F1 to F4)
---------------------------------------------------------------------------
-- draw.front.style:
--   "edges" (default, owner: "smoothly denote blue and red battle lines, and maybe
--          combining the fronts into one bigger drawing"): the border between the
--          two sides (F.edges) drawn as TWO smooth continuous lines, the blue edge
--          and the red edge, across all the fronts it joins. Each line is one
--          freeform mark: a thin ribbon edgeWidth wide, outline only, which reads as
--          one line at theatre zoom (edgeWidth = 0 draws it out and back as a
--          zero-area shape, not checked in DCS).
--   "band" (F1a): each front is ONE closed freeform outline, out along the
--          blue edge and back along the red edge, no fill (bandFill = true fills it;
--          DCS may fill concave shapes wrongly, not checked).
--   "quads" (F1b): a strip of convex filled quads, one per pair of samples, no outline.
--   "lines": the old style, every segment of the blue edge, red edge and FLOT.
-- Open sea splits a band into pieces (skipWater).
-- F2: a new line is drawn only if one of its points moved more than redrawMove from
--     the drawn line, or after a capture, a collapse or a large move (requestRedraw),
--     or when a side's attack arrow changes.
-- F3: arrows = true: a front where a side attacks gets an arrow for that side only.
-- F4: ticks = true: FLOT ticks (off by default; with a band they are extra lines).
-- Cost: edges 1 mark per edge line, usually 2 in all (more where open sea splits one); band 1 mark per front (more where open sea splits it), quads quadPoints per
-- front, lines up to maxSegments; arrows 0 to 2 per front.

local ATTACKING = { AGGRESSIVE = true, ELIMINATION = true, BREAKTHROUGH = true }

local function isWater(a, b)
	if not (land and land.getSurfaceType and land.SurfaceType) then
		return false
	end
	local ok, surface = pcall(land.getSurfaceType, { x = (a.x + b.x) / 2, y = (a.y + b.y) / 2 })
	return ok and surface == land.SurfaceType.WATER
end

local function wet(a, b)
	return RC.config.draw.front.skipWater and isWater(a, b)
end

local function tick(a, b, i, every, ids)
	local dx, dy = b.x - a.x, b.y - a.y
	local len = math.sqrt(dx * dx + dy * dy)
	if len > 0 then -- a short stroke across the line, alternating sides
		local side = ((i / every) % 2 == 0) and 1 or -1
		local size = RC.config.draw.front.tickLength * side
		ids[#ids + 1] = D.drawLine(a, { x = a.x - dy / len * size, y = a.y + dx / len * size }, RC.colors.flot, 1)
	end
end

local function drawLines(lines, color, lineType, ids, ticks)
	for _, line in ipairs(lines) do
		for i = 1, #line - 1 do
			local a, b = line[i], line[i + 1]
			if not wet(a, b) then
				ids[#ids + 1] = D.drawLine(a, b, color, lineType)
				if ticks and i % ticks == 0 then
					tick(a, b, i, ticks, ids)
				end
			end
		end
	end
end

-- Index runs { first, last } in which neither edge crosses open sea.
local function dryRuns(blue, red)
	local runs, start = {}, nil
	local n = math.min(#blue, #red)
	for i = 1, n - 1 do
		if wet(blue[i], blue[i + 1]) or wet(red[i], red[i + 1]) then
			if start and i > start then
				runs[#runs + 1] = { start, i }
			end
			start = nil
		elseif not start then
			start = i
		end
	end
	if start and n > start then
		runs[#runs + 1] = { start, n }
	end
	return runs
end

local function drawBand(blue, red, ids)
	local cfg = RC.config.draw.front
	local colors = RC.colors
	for _, run in ipairs(dryRuns(blue, red)) do
		local first, last = run[1], run[2]
		if cfg.style == "quads" then
			for k = first, last - 1 do
				ids[#ids + 1] = D.drawPolygon({ blue[k], blue[k + 1], red[k + 1], red[k] }, colors.none, colors.frontBand, 0)
			end
		else
			local points = {}
			for k = first, last do
				points[#points + 1] = blue[k]
			end
			for k = last, first, -1 do
				points[#points + 1] = red[k]
			end
			ids[#ids + 1] = D.drawPolygon(points, colors.flot, cfg.bandFill and colors.frontBand or colors.none, 1)
		end
	end
end

-- Runs { first, last } of one line that do not cross open sea.
local function dryRunsOf(line)
	local runs, start = {}, nil
	for i = 1, #line - 1 do
		if wet(line[i], line[i + 1]) then
			if start and i > start then
				runs[#runs + 1] = { start, i }
			end
			start = nil
		elseif not start then
			start = i
		end
	end
	if start and #line > start then
		runs[#runs + 1] = { start, #line }
	end
	return runs
end

-- A closed thin ribbon around line[first..last]: out along one side, back along the
-- other. With width 0 both sides are the line itself.
function F.ribbon(line, first, last, width)
	local half = width / 2
	local left, right = {}, {}
	for i = first, last do
		local a, b = line[math.max(first, i - 1)], line[math.min(last, i + 1)]
		local dx, dy = b.x - a.x, b.y - a.y
		local len = math.sqrt(dx * dx + dy * dy)
		if len <= 0 then
			len = 1
		end
		local nx, ny = -dy / len * half, dx / len * half
		left[#left + 1] = { x = line[i].x + nx, y = line[i].y + ny }
		right[#right + 1] = { x = line[i].x - nx, y = line[i].y - ny }
	end
	for i = #right, 1, -1 do
		left[#left + 1] = right[i]
	end
	return left
end

local function drawEdge(line, color, ids)
	local cfg = RC.config.draw.front
	for _, run in ipairs(dryRunsOf(line)) do
		ids[#ids + 1] = D.drawPolygon(F.ribbon(line, run[1], run[2], cfg.edgeWidth), color, RC.colors.none, 1)
	end
end

local function attacking(own, enemy)
	return ATTACKING[own.stances and own.stances[enemy.id] or ""] == true
end

-- Which side attacks on each front, as a string (arrows are redrawn when it changes).
local function attackKey(fronts)
	local out = {}
	for k, pair in ipairs(fronts or {}) do
		out[k] = (attacking(pair.blue, pair.red) and "b" or "") .. (attacking(pair.red, pair.blue) and "r" or "")
	end
	return table.concat(out, ",")
end

local function drawArrows(lines, ids)
	local cfg = RC.config.draw.front
	for k, pair in ipairs(lines.pairs or {}) do
		local flot = lines.flot[k]
		if flot and #flot >= 2 then
			local mid = flot[math.floor((#flot + 1) / 2)]
			for _, side in ipairs({ "blue", "red" }) do
				local own, enemy = pair[side], pair[(side == "blue") and "red" or "blue"]
				local dx, dy = enemy.pos.x - own.pos.x, enemy.pos.y - own.pos.y
				local len = math.sqrt(dx * dx + dy * dy)
				if attacking(own, enemy) and len > 0 then
					local ux, uy = dx / len, dy / len
					local shift = cfg.arrowLength * 0.3 * ((side == "blue") and 1 or -1) -- both attack: side by side
					local base = { x = mid.x - uy * shift, y = mid.y + ux * shift }
					local tail = { x = base.x - ux * cfg.arrowLength * 0.6, y = base.y - uy * cfg.arrowLength * 0.6 }
					local head = { x = base.x + ux * cfg.arrowLength * 0.4, y = base.y + uy * cfg.arrowLength * 0.4 }
					-- Hoggit: the arrow points at startPoint, so the head goes first.
					ids[#ids + 1] = D.drawArrow(head, tail, RC.colors[side], RC.colors[side .. "Fill"], 1, D.sideId(side))
				end
			end
		end
	end
end

-- A line group's position, read from DCS once per look: the signature and every
-- front's units share it (F.positions is set only while F.refresh runs).
function F.positionOf(name)
	local cache = F.positions
	if not cache then
		return RC.ground.groupPosition(name)
	end
	local p = cache[name]
	if p == nil then
		p = RC.ground.groupPosition(name) or false
		cache[name] = p
	end
	return p or nil
end

-- What the picture is drawn from: the bases' owners and strengths, and every group each
-- front counts (F.frontUnits, as F.compute takes them) to about half a kilometre, sorted,
-- so the grid is recomputed only when that changes. (It walked every line group instead
-- and missed a group the front stopped counting: a reinforcement that drove back out of
-- unitDepth, or the line position moving away from it; owner 2026-12-27, the line drawn
-- far back for minutes.)
local function signature()
	local parts = {}
	for _, cp in ipairs(S.cpList) do
		parts[#parts + 1] = cp.owner .. math.floor((cp.strength or 0) * 20)
	end
	local points = {}
	for _, cp in ipairs(S.cpList) do
		if cp.owner == "blue" then
			for _, enemy in ipairs(T.frontEnemies(cp)) do
				local centre = RC.ground.linePosition(cp, enemy)
				local ax, ay = enemy.pos.x - cp.pos.x, enemy.pos.y - cp.pos.y
				local len = math.sqrt(ax * ax + ay * ay)
				if centre and len > 0 then
					local ux, uy = ax / len, ay / len
					local units = F.frontUnits(cp, enemy, centre, ux, uy)
					for side, list in pairs(units) do
						for _, u in ipairs(list) do
							local x, y = centre.x + ux * u.t - uy * u.s, centre.y + uy * u.t + ux * u.s
							points[#points + 1] = side .. math.floor(x / 500) .. ":" .. math.floor(y / 500)
						end
					end
				end
			end
		end
	end
	table.sort(points)
	return table.concat(parts, ",") .. "|" .. table.concat(points, ",")
end

-- How far the new lines moved from the drawn ones (the largest point move, m); a
-- different shape (other fronts, other point counts) counts as moved.
local function movedBy(old, new)
	local most = 0
	for _, name in ipairs({ "blue", "red" }) do
		local a, b = old[name] or {}, new[name] or {}
		if #a ~= #b then
			return math.huge
		end
		for k = 1, #b do
			if #a[k] ~= #b[k] then
				return math.huge
			end
			for i = 1, #b[k] do
				local dx, dy = a[k][i].x - b[k][i].x, a[k][i].y - b[k][i].y
				most = math.max(most, dx * dx + dy * dy)
			end
		end
	end
	return math.sqrt(most)
end

-- How far the drawn border edges are from new ones (the "edges" style, owner 2026-12-27:
-- "the frontline drawing is sometimes being moved back ... but corrects itself after a
-- few minutes"). The redraw check compared each front's own blue and red lines, which
-- hardly move when groups drive up or a reinforcement arrives, while the border drawn
-- from all the groups and bases moved many km: in a stub run of The Falcon Went Over
-- the Mountain the drawn line stood 30 km behind the groups for ten minutes, and 7 to
-- 11 km behind for most of an hour. Now the drawn edges themselves are compared: the
-- farthest any point of one is from the other (both ways), m; other pieces count as moved.
local function farthest(a, b)
	local most = 0
	for _, p in ipairs(a) do
		local best = math.huge
		for _, q in ipairs(b) do
			local dx, dy = p.x - q.x, p.y - q.y
			local d = dx * dx + dy * dy
			if d < best then
				best = d
			end
		end
		most = math.max(most, best)
	end
	return math.sqrt(most)
end

local function edgesMovedBy(old, new)
	old, new = old or {}, new or {}
	local most = 0
	for _, name in ipairs({ "blue", "red" }) do
		local a, b = old[name] or {}, new[name] or {}
		if #a ~= #b then
			return math.huge
		end
		local pa, pb = {}, {}
		for _, line in ipairs(a) do
			for _, p in ipairs(line) do
				pa[#pa + 1] = p
			end
		end
		for _, line in ipairs(b) do
			for _, p in ipairs(line) do
				pb[#pb + 1] = p
			end
		end
		if (#pa == 0) ~= (#pb == 0) then
			return math.huge
		end
		most = math.max(most, farthest(pa, pb), farthest(pb, pa))
	end
	return most
end
F.edgesMovedBy = edgesMovedBy

-- Something big happened (a capture, a collapse, the line moved far): redraw now.
function F.requestRedraw()
	F.dirty = true
	-- Soon, not at the next check (checkSeconds is 120 s): one look a few seconds later.
	local delay = RC.config.draw.front.redrawDelaySeconds or 0
	if delay > 0 and not F.redrawPending and timer and timer.scheduleFunction then
		F.redrawPending = true
		timer.scheduleFunction(function()
			F.redrawPending = false
			D.try("front line", F.refresh, false)
			return nil
		end, nil, timer.getTime() + delay)
	end
end

F.skipped = 0 -- recomputes not drawn because the line moved less than redrawMove
F.redraws = 0 -- times the line was drawn

local refresh

function F.refresh(force)
	F.positions = {}
	local ok, result = pcall(refresh, force)
	F.positions = nil
	if not ok then
		error(result, 0)
	end
	return result
end

refresh = function(force)
	local cfg = RC.config.draw.front
	-- Not due: no need to read where the groups are (the signature walks every line group
	-- through DCS). After a recompute that was not drawn, the next one waits recheckSeconds.
	local due = D.now() - (F.drawnAt or -1e9) >= cfg.seconds
		and D.now() - (F.lookedAt or -1e9) >= (cfg.recheckSeconds or 0)
	if not force and not F.dirty and not due then
		return false
	end
	local now = signature()
	if not force and not F.dirty and now == F.signature then
		return false
	end
	local urgent = force or F.dirty
	F.dirty = false
	local ok, lines = pcall(F.compute)
	if not ok then
		D.err("front line: " .. tostring(lines)) -- keep the old drawing
		return false
	end
	F.signature = now
	local arrows = cfg.arrows and attackKey(lines.pairs) or ""
	local moved
	if cfg.style == "edges" then
		moved = edgesMovedBy(F.lines.edges, lines.edges) -- (what is drawn, not the per-front lines)
	else
		moved = movedBy(F.lines, lines)
	end
	if not urgent and F.drawn and arrows == F.arrowKey and moved < cfg.redrawMove then
		F.skipped = F.skipped + 1
		F.lookedAt = D.now()
		return false -- small moves add up: the next look compares with the drawn line again
	end
	F.drawnAt = D.now()
	local ids = {}
	local colors = RC.colors
	local okDraw, message = pcall(function()
		if cfg.style == "edges" then
			local edges = lines.edges or {}
			for _, line in ipairs(edges.blue or {}) do
				drawEdge(line, colors.frontBlue, ids)
			end
			for _, line in ipairs(edges.red or {}) do
				drawEdge(line, colors.frontRed, ids)
			end
		elseif cfg.style == "lines" then
			drawLines(lines.blue, colors.frontBlue, 1, ids)
			drawLines(lines.red, colors.frontRed, 1, ids)
			drawLines(lines.flot, colors.flot, 1, ids, cfg.ticks and cfg.tickEvery or nil)
		else
			for k = 1, #lines.flot do
				drawBand(lines.blue[k], lines.red[k], ids)
			end
			if cfg.ticks then
				for _, line in ipairs(lines.flot) do
					for i = cfg.tickEvery, #line - 1, cfg.tickEvery do
						if not wet(line[i], line[i + 1]) then
							tick(line[i], line[i + 1], i, cfg.tickEvery, ids)
						end
					end
				end
			end
		end
		if cfg.arrows then
			drawArrows(lines, ids)
		end
	end)
	if not okDraw then
		for _, id in ipairs(ids) do
			D.removeMark(id)
		end
		D.err("front line draw: " .. tostring(message))
		return false
	end
	for _, id in ipairs(F.marks) do
		D.removeMark(id)
	end
	F.marks, F.lines, F.drawn, F.arrowKey = ids, lines, true, arrows
	F.axes = lines.axes or {}
	F.recomputes = F.recomputes + 1
	F.redraws = F.redraws + 1
	return true
end

-- A CAP racetrack for a base of `side`: along the drawn front, on the own side of
-- it. Returns station point, heading (degrees), leg (NM); nil without a front nearby.
function F.patrolTrack(pos, side)
	local cfg = RC.config.air
	local best, bestLine, bestIndex, bestAxis = math.huge, nil, nil, nil
	for k, line in ipairs(F.lines.flot or {}) do
		for i, p in ipairs(line) do
			local d = T.distance(p, pos)
			if d < best then
				best, bestLine, bestIndex, bestAxis = d, line, i, F.axes[k]
			end
		end
	end
	if not bestLine or not bestAxis or best > cfg.capFrontMax or #bestLine < 2 then
		return nil
	end
	-- Somewhere along that stretch of front, not always the same spot.
	local i = math.max(1, math.min(#bestLine, bestIndex + math.random(-3, 3)))
	local a, b = bestLine[math.max(1, i - 1)], bestLine[math.min(#bestLine, i + 1)]
	local dx, dy = b.x - a.x, b.y - a.y
	if dx == 0 and dy == 0 then
		return nil
	end
	-- Own side of the line: against the front's axis for blue, along it for red.
	local sign = (side == "blue") and -1 or 1
	local p = bestLine[i]
	local back = cfg.capBehindFront[1] + math.random() * (cfg.capBehindFront[2] - cfg.capBehindFront[1])
	local station = { x = p.x + bestAxis.ux * sign * back, y = p.y + bestAxis.uy * sign * back }
	local heading = math.deg(math.atan2(dy, dx)) % 360
	local leg = cfg.capLegNm[1] + math.random() * (cfg.capLegNm[2] - cfg.capLegNm[1])
	return station, heading, leg
end

function F.start()
	if not RC.config.draw.front.enabled then
		return
	end
	D.try("front line", F.refresh, true)
	D.every("front line", RC.config.draw.front.checkSeconds, function()
		F.refresh(false)
	end)
end
