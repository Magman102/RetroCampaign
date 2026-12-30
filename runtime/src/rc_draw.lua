-- rc_draw: F10 drawings (plan.md section 12; docs/research/map_drawing_overhaul.md).
-- Units are never drawn. Who sees what (U4):
--   everyone        base circles and names, strike target rings, labels and plates,
--                   FOB / motorpool plates, supply routes, contested / captured text,
--                   recent fighting (X1)
--   own coalition   base status lines (B1), FARP pad labels (E2), main effort (X2),
--                   attack arrows (rc_frontline, F3), tanker tracks (rc_support), JTAC
--   fired-on side   SAM memory rings (T1; off by default, draw.intel.samMemory)
--   pilot's side    downed pilots waiting for rescue: F10 mark points (rc_csar; the one
--                   thing on the ground marked where it stands, owner 2026-12-01)
--   draw.targetDetail  target building dots (red, one per living target building)
-- In-place setters (setMarkupText / Color / ColorFill / PositionStart) are used where
-- only text, colour or place changes; draw.setters = false falls back to remove and
-- redraw everywhere. Every part has its own mark budget (draw.budgets, logged once).
--
-- Each drawn thing owns its mark ids and a "signature" (what it looked like when it
-- was drawn). The refresh pass redraws only things whose signature changed, and keeps
-- the old drawing if building the new one fails.
-- Cost: every draw.refreshSeconds one pass over control points and building
-- objectives (Black Sea: 17 + 35), string compares only, marks touched on change.

RC.draw = {}
local R = RC.draw
local D = RC.dcs
local S = RC.state

R.items = {} -- key -> { ids = {...}, signature = "..." }
R.routesDrawn = false

-- What a strike target site is called in its F10 label.
local SITE_NAME = {
	factory = "factory", ammo = "ammo depot", fuel = "fuel depot", oil = "oil facility",
	derrick = "oil derrick", power = "power plant", comms = "comms site", ware = "warehouse",
	warehouse = "warehouse", fob = "FOB", commandcenter = "command post", village = "village",
	allycamp = "camp", farp = "FARP",
}

local function removeItem(key)
	local item = R.items[key]
	if item then
		for _, id in ipairs(item.ids) do
			D.removeMark(id)
		end
		R.items[key] = nil
	end
end

-- Draws with `build(ids)`; replaces the previous drawing only if that worked.
local function redraw(key, signature, build)
	local item = R.items[key]
	if item and item.signature == signature then
		return
	end
	local ids = {}
	local ok, message = pcall(build, ids)
	if not ok or #ids == 0 then
		for _, id in ipairs(ids) do
			D.removeMark(id)
		end
		if not ok then
			D.err("draw " .. key .. ": " .. tostring(message))
		end
		return -- keep the old drawing
	end
	removeItem(key)
	R.items[key] = { ids = ids, signature = signature }
end

local function add(ids, id)
	if id then
		ids[#ids + 1] = id
	end
end

---------------------------------------------------------------------------
-- Bases
---------------------------------------------------------------------------

-- Carriers and LHAs move: use the live position of their first living ship.
local function basePosition(cp)
	if cp.type == "carrier" or cp.type == "lha" then
		for _, objectiveId in ipairs(cp.objectives) do
			local objective = S.objectives[objectiveId]
			if objective and objective.src.isControlPoint then
				for _, group in ipairs(objective.groups) do
					for _, unit in ipairs(group.units) do
						if unit.alive and unit.name then
							local ok, object = pcall(Unit.getByName, unit.name)
							if ok and object and object:isExist() then
								local p = object:getPoint()
								return { x = p.x, y = p.z }
							end
						end
					end
				end
			end
		end
	end
	return cp.pos
end

-- Icons are small vector drawings: each stroke is a list of {east, north} points in
-- a -1..1 box; "poly" strokes are closed and filled, the others are open lines.
local ICONS = {
	-- factory: saw-tooth roof with a tall chimney
	factory = {
		{ poly = true, { -1, -0.8 }, { 1, -0.8 }, { 1, 0.35 }, { 0.5, 0 }, { 0.5, 0.35 }, { 0, 0 }, { 0, 0.35 }, { -0.5, 0 }, { -0.5, -0.1 }, { -1, -0.1 } },
		{ poly = true, { -0.95, -0.1 }, { -0.6, -0.1 }, { -0.6, 1 }, { -0.95, 1 } },
	},
	-- ammo: an earth-covered bunker with a shell inside
	ammo = {
		{ poly = true, { -1, -0.7 }, { 1, -0.7 }, { 0.6, 0.2 }, { 0.25, 0.55 }, { -0.25, 0.55 }, { -0.6, 0.2 } },
		{ poly = true, { -0.14, -0.55 }, { 0.14, -0.55 }, { 0.14, 0.05 }, { 0, 0.35 }, { -0.14, 0.05 } },
	},
	-- fuel: two storage tanks
	fuel = {
		{ poly = true, { -1, -0.7 }, { -0.1, -0.7 }, { -0.1, 0.45 }, { -0.3, 0.7 }, { -0.8, 0.7 }, { -1, 0.45 } },
		{ poly = true, { 0.1, -0.7 }, { 1, -0.7 }, { 1, 0.45 }, { 0.8, 0.7 }, { 0.3, 0.7 }, { 0.1, 0.45 } },
	},
	-- oil: a derrick
	oil = {
		{ poly = true, { -0.7, -0.9 }, { -0.45, -0.9 }, { 0, 0.55 }, { 0.45, -0.9 }, { 0.7, -0.9 }, { 0.12, 1 }, { -0.12, 1 } },
		{ { -0.4, -0.35 }, { 0.4, -0.35 } }, { { -0.25, 0.2 }, { 0.25, 0.2 } },
	},
	-- power: a pylon with two cross-arms
	power = {
		{ poly = true, { -0.5, -1 }, { -0.25, -1 }, { 0, 0.3 }, { 0.25, -1 }, { 0.5, -1 }, { 0.1, 1 }, { -0.1, 1 } },
		{ { -0.8, 0.55 }, { 0.8, 0.55 } }, { { -0.6, 0.15 }, { 0.6, 0.15 } },
	},
	-- comms: a mast with a dish
	comms = {
		{ poly = true, { -0.1, -1 }, { 0.1, -1 }, { 0.1, 0.5 }, { -0.1, 0.5 } },
		{ poly = true, { -0.7, 0.45 }, { 0, 0.2 }, { 0.7, 0.45 }, { 0.35, 0.9 }, { -0.35, 0.9 } },
		{ { -0.6, -1 }, { 0.6, -1 } },
	},
	-- warehouse: a wide shed with a door
	ware = {
		{ poly = true, { -1, -0.7 }, { 1, -0.7 }, { 1, 0.15 }, { 0, 0.75 }, { -1, 0.15 } },
		{ poly = true, { -0.3, -0.7 }, { 0.3, -0.7 }, { 0.3, -0.1 }, { -0.3, -0.1 } },
	},
	-- FOB: a walled compound with a flag
	fob = {
		{ poly = true, { -1, -0.8 }, { 1, -0.8 }, { 1, 0 }, { 0.7, 0 }, { 0.7, 0.25 }, { 0.4, 0.25 }, { 0.4, 0 }, { -1, 0 } },
		{ { -0.5, 0 }, { -0.5, 1 } },
		{ poly = true, { -0.5, 1 }, { 0.3, 0.75 }, { -0.5, 0.5 } },
	},
	ship = {
		{ poly = true, { -1, -0.3 }, { 0.75, -0.3 }, { 1, 0.05 }, { -1, 0.05 } },
		{ poly = true, { -0.3, 0.05 }, { 0.2, 0.05 }, { 0.2, 0.5 }, { -0.3, 0.5 } },
	},
	default = {
		{ poly = true, { -0.7, -0.7 }, { 0.7, -0.7 }, { 0.7, 0.7 }, { -0.7, 0.7 } },
	},
}
ICONS.derrick = ICONS.oil
ICONS.warehouse = ICONS.ware
ICONS.commandcenter = ICONS.fob
R.ICONS = ICONS
-- Not drawn at all: airfields (DCS shows those). FARP sites are drawn again since they
-- got dynamic-spawn pads (owner, 2026-11-28).
local NO_ICON = {}

local function at(pos, size, point)
	return { x = pos.x + point[2] * size, y = pos.y + point[1] * size }
end

-- Draws an icon's strokes: "poly" strokes filled with `body`, the others as lines.
local function drawStrokes(ids, icon, pos, size, outline, body)
	for _, stroke in ipairs(icon) do
		if stroke.poly then
			local points = {}
			for i, point in ipairs(stroke) do
				points[i] = at(pos, size, point)
			end
			add(ids, D.drawPolygon(points, outline, body, 1))
		else
			for i = 1, #stroke - 1 do
				add(ids, D.drawLine(at(pos, size, stroke[i]), at(pos, size, stroke[i + 1]), outline, 1))
			end
		end
	end
end

-- Draws a base or emplacement icon in its owner's colour, body filled strongly and
-- outlined darker so it reads at theatre zoom.
local function drawIcon(ids, icon, pos, size, color)
	local body = { color[1], color[2], color[3], RC.config.draw.iconFill }
	local outline = { color[1] * 0.45, color[2] * 0.45, color[3] * 0.45, 1 }
	drawStrokes(ids, icon, pos, size, outline, body)
end

-- An owner's label colour in a look (draw.targetLook for strike targets, draw.baseLook
-- for bases), else the coalition's own.
local function labelColor(owner, l)
	if owner == "blue" then
		return l.labelBlue or RC.colors.blue
	elseif owner == "red" then
		return l.labelRed or RC.colors.red
	end
	return l.labelNeutral or RC.colors.neutral
end

local function baseLook()
	return RC.config.draw.baseLook or {}
end

local function hasFobBuilding(cp)
	for _, objective in ipairs(S.objectiveList) do
		if objective.cp == cp.id and objective.kind == "building" and objective.category == "fob" then
			return true
		end
	end
	return false
end

local function drawBase(cp)
	if cp.type == "offmap" then
		return -- an off-map spawn point is not a place on the map
	end
	local cfg = RC.config.draw
	local pos = basePosition(cp)
	local last = cp.drawnPos
	if last then
		local dx, dy = pos.x - last.x, pos.y - last.y
		if dx * dx + dy * dy < cfg.carrierMoveThreshold * cfg.carrierMoveThreshold then
			pos = last
		end
	end
	local signature = cp.owner .. "|" .. cp.name .. "|" .. math.floor(pos.x) .. "|" .. math.floor(pos.y)
		.. "|" .. tostring(cp.runwayDamaged) .. "|" .. (cp.contested and "contested" or "")
	redraw("cp:" .. cp.id, signature, function(ids)
		local color = RC.colors[cp.owner] or RC.colors.neutral
		local fill = RC.colors[cp.owner .. "Fill"] or RC.colors.neutralFill
		if cp.contested then
			-- Ground units of both sides inside (rc_ground contest): the zone is purple.
			-- The label keeps the owner's colour.
			fill = RC.colors.contestedFill
		end
		local ring = cp.contested and RC.colors.contested or color
		local radius = cp.captureRadius or cfg.baseRadius
		add(ids, D.drawCircle(pos, radius, ring, fill, 1))
		local icon = nil -- airfields get no icon: DCS draws its own symbol
		if cp.type == "fob" and not hasFobBuilding(cp) then
			icon = ICONS.fob -- (its FOB building, when it has one, is drawn as infrastructure)
		elseif cp.type == "carrier" or cp.type == "lha" then
			icon = ICONS.ship
		end
		if icon then
			local iconPos = { x = pos.x + radius * 0.2, y = pos.y + radius + cfg.baseIconSize * 1.2 }
			drawIcon(ids, icon, iconPos, cfg.baseIconSize, color)
		end
		if cp.type ~= "airbase" or cfg.airfieldLabels then
			local labelAt = { x = pos.x - radius * 1.2, y = pos.y }
			local l = baseLook()
			add(ids, D.drawText(labelAt, cp.name, labelColor(cp.owner, l), l.labelBack or RC.colors.labelBack, l.labelFontSize or 16))
		end
		cp.drawnPos = pos
	end)
end

-- A base's look changed outside the refresh (contested / no longer): redraw it now.
function R.baseChanged(cp)
	if RC.config.draw.bases then
		drawBase(cp)
		if R.baseExtras then
			D.try("draw base extras", R.baseExtras, cp) -- contested time, capture ring, flashing
		end
	end
end

---------------------------------------------------------------------------
-- Strike targets (building objectives): docs/research/target_map_markings.md, A-lite
---------------------------------------------------------------------------
-- Every site gets, for everyone (pillar 5): a solid orange ring around its target
-- buildings, drawn as draw.targetLook.ringLines circles side by side so it reads
-- thick, its inside lightly tinted in the owner's colour, and a label
-- "BONGO  FUEL  3/4" on a near-solid background in the owner's colour ("HIT" appended
-- while under attack). Sizes and colours: draw.targetLook (rc_config).
-- Every living target building gets a small filled red dot at its centre (owner
-- 2026-12-01; it used to be an amber footprint box), drawn to draw.targetDetail and
-- removed when the building dies. Site dressing (RC|D|) and ordinary map buildings
-- never get one, so the dots say which buildings to hit. With draw.plates a site also gets
-- a plate (amber square, category pictogram, owner border) for theatre zoom, placed
-- once off the site, clear of other plates, rings and airfields, with a leader line.
-- Cost per site: ringLines rings + label + one dot per living building (+ 4 to 8 for a plate).
-- A death costs one removeMark and one setMarkupText; the ring and plate are recoloured
-- only when the site's status changes (intact / damaged / destroyed).

R.sites = {} -- objective id -> { owner, detail, status, text, ring, ringExtra = {ids}, label, plate = {ids},
--   boxes = { [unit id] = {ids} } } ("boxes" are the red dots now; the name is kept for the tests)
R.geo = {} -- objective id -> { c = centre, r = ring radius, buildings = { { unit, pos, corners, reach } } }
R.plateAt = nil -- objective id -> { pos } once the plates are laid out

local RAD = math.pi / 180

local function isSite(objective)
	-- (IADS power plants, comms sites and command posts are strike targets too: owner, map test 2026-11-28)
	return (objective.kind == "building" or objective.kind == "iadsBuilding") and not NO_ICON[objective.category]
end

R.isSite, R.siteName = isSite, SITE_NAME -- (rc_direction)

local function removeIds(ids)
	for _, id in ipairs(ids) do
		D.removeMark(id)
	end
end

-- Half length (along the heading) and half width of a building's box (m).
local function footprint(unit)
	local cfg = RC.config.draw
	local m = cfg.boxMargin
	if unit.kind == "scenery" then
		local zone = unit.src.zone
		local half = (zone and zone.radius and zone.radius > 0) and math.min(zone.radius, 60) or cfg.boxFallback / 2
		return half + m, half + m
	end
	local types = S.data and S.data.unitTypes and S.data.unitTypes.static
	local size = types and types[unit.type] and types[unit.type].size
	if size and size[1] and size[2] then
		return size[1] / 2 + m, size[2] / 2 + m
	end
	return cfg.boxFallback / 2 + m, cfg.boxFallback / 2 + m
end

-- Ring centre and radius and each target building's box corners; computed once
-- (target buildings never move).
local function geometry(objective)
	local geo = R.geo[objective.id]
	if geo then
		return geo
	end
	local cfg = RC.config.draw
	local list, sx, sy = {}, 0, 0
	for _, group in ipairs(objective.groups) do
		for _, unit in ipairs(group.units) do
			local p = unit.src.pos or (unit.src.zone and unit.src.zone.pos)
			if p then
				local a, b = footprint(unit)
				local h = (p.heading or 0) * RAD
				local ca, sa = math.cos(h), math.sin(h)
				local corners = {}
				for i, s in ipairs({ { 1, 1 }, { 1, -1 }, { -1, -1 }, { -1, 1 } }) do
					local f, r = a * s[1], b * s[2]
					corners[i] = { x = p.x + ca * f - sa * r, y = p.y + sa * f + ca * r }
				end
				list[#list + 1] = { unit = unit, pos = p, corners = corners, reach = math.sqrt(a * a + b * b) }
				sx, sy = sx + p.x, sy + p.y
			end
		end
	end
	local c = (#list > 0) and { x = sx / #list, y = sy / #list } or objective.pos
	local r = cfg.ringMin
	for _, b in ipairs(list) do
		local dx, dy = b.pos.x - c.x, b.pos.y - c.y
		r = math.max(r, math.sqrt(dx * dx + dy * dy) + b.reach + cfg.ringMargin)
	end
	geo = { c = c, r = r, buildings = list }
	R.geo[objective.id] = geo
	return geo
end

R.siteGeometry = geometry -- (rc_direction)

-- Who sees the building boxes (the ring, label and plate are for everyone).
local function detailCoalitions(owner)
	if RC.config.draw.targetDetail == "enemy" then
		if owner == "red" then
			return { 2 }
		elseif owner == "blue" then
			return { 1 }
		end
	end
	return { -1 }
end

local function siteStatus(objective)
	local alive, total = S.unitCounts(objective)
	if total > 0 and alive == 0 then
		return "destroyed", alive, total
	elseif alive < total then
		return "damaged", alive, total
	end
	return "intact", alive, total
end

-- S2: a site hit or losing a building within draw.attackSeconds is "under attack".
local function underAttack(site)
	return site ~= nil and site.attackedAt ~= nil and D.now() - site.attackedAt < RC.config.draw.attackSeconds
end

-- Short site codes: in the label ("BASILISK  FUEL  8/8") and on plates (S1, E1).
local PLATE_CODE = {
	factory = "FAC", ammo = "AMMO", fuel = "FUEL", oil = "OIL", derrick = "OIL", power = "PWR",
	comms = "COMM", ware = "WH", warehouse = "WH", fob = "FOB", commandcenter = "C2", farp = "FARP",
	village = "VIL", allycamp = "CAMP", motorpool = "MP",
}

-- The label (owner, after the first DCS run: the "fixed, city zoom" picture): name,
-- code, buildings standing, "HIT" while under attack. Short, because DCS text keeps
-- its screen size at every zoom and long labels run into each other.
local function labelText(objective, status, alive, total, attacked)
	local code = PLATE_CODE[objective.category] or SITE_NAME[objective.category] or tostring(objective.category)
	local tail = (status == "destroyed") and "destroyed" or string.format("%d/%d", alive, total)
	local text = string.format("%s  %s  %s", tostring(objective.name), code, tail)
	if attacked and status ~= "destroyed" then
		text = text .. "  HIT"
	end
	return text
end

local function look()
	return RC.config.draw.targetLook or {}
end

local function ringColor(status)
	local l = look()
	if status == "destroyed" then
		return l.ringDead or RC.colors.siteDead
	end
	return l.ringColor or RC.colors.target
end

local function plateFill(status)
	if status == "destroyed" then
		return RC.colors.plateDead
	elseif status == "damaged" then
		return RC.colors.plateDamaged
	end
	return RC.colors.plate
end

-- The site ring: one circle at the ring radius, tinted inside in the owner's colour,
-- plus (targetLook.ringLines - 1) bare circles just inside it so the line reads thick.
-- Returns the main ring's id and the extra ids.
local function drawRing(geo, status, owner)
	local l = look()
	local color = ringColor(status)
	local lineType = l.ringLineType or 1
	local tint = RC.colors.none
	local base = RC.colors[owner]
	if base and (l.ringFillAlpha or 0) > 0 then
		tint = { base[1], base[2], base[3], l.ringFillAlpha }
	end
	local main = D.drawCircle(geo.c, geo.r, color, tint, lineType)
	local extra = {}
	if main then
		local step = l.ringStep or 5
		for i = 1, math.max(0, (l.ringLines or 1) - 1) do
			local r = geo.r - step * i
			if r > step then
				add(extra, D.drawCircle(geo.c, r, color, RC.colors.none, lineType))
			end
		end
	end
	return main, extra
end

-- Above the ring's north-west edge (x is north); the text runs east from there.
local function drawLabel(objective, geo, text)
	local l = look()
	local where = { x = geo.c.x + geo.r + 60, y = geo.c.y - geo.r }
	return D.drawText(where, text, labelColor(objective.owner, l), l.labelBack or RC.colors.labelBack,
		l.labelFontSize or RC.config.draw.siteFontSize)
end

-- A living target building: a small filled red dot at its centre (owner 2026-12-01,
-- in place of the old amber footprint box). The dot says "this one"; it goes when
-- the building dies.
local function drawBox(building, coalitions) -- (a dot: the old name is kept)
	local l = look()
	local ids = {}
	for _, coalitionId in ipairs(coalitions) do
		add(ids, D.drawCircle(building.pos, l.dotRadius or 18, l.dotColor or RC.colors.destroyed,
			l.dotFill or RC.colors.red, 1, coalitionId))
	end
	return ids
end

-- A plate (S1/E1): one square (border `border`, fill `fill`) and one text code, at
-- `pos` with half-size `half`. Returns the square's id (its fill shows the status).
local function drawPlateAt(ids, pos, half, code, border, fill, coalitionId)
	local square = { at(pos, half, { -1, -1 }), at(pos, half, { 1, -1 }), at(pos, half, { 1, 1 }), at(pos, half, { -1, 1 }) }
	local back = D.drawPolygon(square, border, fill, 1, coalitionId)
	add(ids, back)
	-- Text starts at its point and runs east (to check in DCS): start near the west edge.
	add(ids, D.drawText({ x = pos.x + half * 0.35, y = pos.y - half * 0.8 }, code, RC.colors.pictogram, RC.colors.none,
		RC.config.draw.plateFontSize, coalitionId))
	return back
end

local function drawPlate(ids, objective, geo, status)
	local spot = R.plateAt and R.plateAt[objective.id]
	if not spot then
		return nil
	end
	local half = RC.config.draw.plateHalf
	local pos = spot.pos
	local owner = RC.colors[objective.owner] or RC.colors.neutral
	local back = drawPlateAt(ids, pos, half, PLATE_CODE[objective.category] or "TGT", owner, plateFill(status))
	local dx, dy = pos.x - geo.c.x, pos.y - geo.c.y -- leader line: ring edge to plate edge
	local d = math.sqrt(dx * dx + dy * dy)
	if d > geo.r + half * 1.2 then
		local ux, uy = dx / d, dy / d
		add(ids, D.drawLine({ x = geo.c.x + ux * geo.r, y = geo.c.y + uy * geo.r },
			{ x = pos.x - ux * half * 1.15, y = pos.y - uy * half * 1.15 }, owner, 1))
	end
	return back
end

-- Plate positions, once per mission start. Each plate goes off its site (never over
-- the buildings), east first because the label sits north-west, then the other
-- bearings, then farther out. A spot is bad if it is near a placed plate (worst),
-- or near any site ring or airfield. Deterministic: the same data gives the same
-- layout after a restart, so nothing is saved.
local BEARINGS = { 90, 45, 135, 0, 180, 315, 225, 270 } -- degrees clockwise from north

local function layoutPlates(sites)
	local cfg = RC.config.draw
	local half = cfg.plateHalf
	local obstacles = {}
	for _, cp in ipairs(S.cpList) do
		if cp.type == "airbase" and cp.pos then -- DCS draws airfields itself; keep them readable
			obstacles[#obstacles + 1] = { x = cp.pos.x, y = cp.pos.y, r = cp.captureRadius or cfg.baseRadius }
		end
	end
	for _, objective in ipairs(sites) do
		local geo = geometry(objective)
		obstacles[#obstacles + 1] = { x = geo.c.x, y = geo.c.y, r = geo.r }
	end
	local placed, spots = {}, {}
	for _, objective in ipairs(sites) do
		local geo = geometry(objective)
		local best, bestScore = nil, math.huge
		for step = 0, 2 do
			local dist = geo.r + half * (1.8 + step * 1.6)
			for _, deg in ipairs(BEARINGS) do
				local h = deg * RAD
				local p = { x = geo.c.x + math.cos(h) * dist, y = geo.c.y + math.sin(h) * dist }
				local score = step * 0.1
				for _, q in ipairs(placed) do
					if math.abs(p.x - q.x) < half * 2.4 and math.abs(p.y - q.y) < half * 2.4 then
						score = score + 10
					end
				end
				for _, o in ipairs(obstacles) do
					local dx, dy, lim = p.x - o.x, p.y - o.y, o.r + half * 1.5
					if dx * dx + dy * dy < lim * lim then
						score = score + 1
					end
				end
				if score < bestScore then
					best, bestScore = p, score
				end
			end
			if bestScore < 1 then
				break
			end
		end
		placed[#placed + 1] = best
		spots[objective.id] = { pos = best }
	end
	return spots
end

local function removeSite(site)
	if site then
		D.removeMark(site.ring)
		removeIds(site.ringExtra or {})
		D.removeMark(site.label)
		removeIds(site.plate)
		for _, ids in pairs(site.boxes) do
			removeIds(ids)
		end
	end
end

local function buildSite(objective, geo, status, alive, total, coalitions, attackedAt)
	local site = { owner = objective.owner, detail = table.concat(coalitions, ","), status = status, plate = {}, boxes = {},
		ringExtra = {}, attackedAt = attackedAt }
	local ok, message = pcall(function()
		site.ring, site.ringExtra = drawRing(geo, status, objective.owner)
		site.text = labelText(objective, status, alive, total, underAttack(site))
		site.label = drawLabel(objective, geo, site.text)
		for _, b in ipairs(geo.buildings) do
			if b.unit.alive then
				site.boxes[b.unit.id] = drawBox(b, coalitions)
			end
		end
		if RC.config.draw.plates then
			site.plateBack = drawPlate(site.plate, objective, geo, status)
		end
	end)
	if not ok or not site.ring then
		removeSite(site)
		if not ok then
			D.err("draw site " .. tostring(objective.id) .. ": " .. tostring(message))
		end
		return nil
	end
	return site
end

local function drawSite(objective)
	local geo = geometry(objective)
	local status, alive, total = siteStatus(objective)
	local coalitions = detailCoalitions(objective.owner)
	local site = R.sites[objective.id]
	if not site or site.owner ~= objective.owner or site.detail ~= table.concat(coalitions, ",") then
		local built = buildSite(objective, geo, status, alive, total, coalitions, site and site.attackedAt)
		if built then -- (else keep the old drawing)
			removeSite(site)
			R.sites[objective.id] = built
		end
		return
	end
	for _, b in ipairs(geo.buildings) do -- a dead building loses its dot; a rebuilt one gets it back
		local ids = site.boxes[b.unit.id]
		if ids and not b.unit.alive then
			removeIds(ids)
			site.boxes[b.unit.id] = nil
		elseif not ids and b.unit.alive then
			site.boxes[b.unit.id] = drawBox(b, coalitions)
		end
	end
	local text = labelText(objective, status, alive, total, underAttack(site))
	if text ~= site.text then
		if not D.setMarkText(site.label, text) then
			local id = drawLabel(objective, geo, text)
			if id then
				D.removeMark(site.label)
				site.label = id
			end
		end
		site.text = text
	end
	if status ~= site.status then
		-- S3: recolour in place; remove and redraw only if that is off or refused.
		local color = ringColor(status)
		local recoloured = D.setMarkColor(site.ring, color)
		for _, id in ipairs(site.ringExtra or {}) do
			recoloured = D.setMarkColor(id, color) and recoloured
		end
		if not recoloured then
			local ring, extra = drawRing(geo, status, objective.owner)
			if ring then
				D.removeMark(site.ring)
				removeIds(site.ringExtra or {})
				site.ring, site.ringExtra = ring, extra
			end
		end
		if RC.config.draw.plates and not D.setMarkFill(site.plateBack, plateFill(status)) then
			local plate = {}
			local ok, back = D.try("draw plate", drawPlate, plate, objective, geo, status)
			if ok then
				removeIds(site.plate)
				site.plate, site.plateBack = plate, back
			else
				removeIds(plate)
			end
		end
		site.status = status
	end
end

function R.drawSites()
	local sites = {}
	for _, objective in ipairs(S.objectiveList) do
		if isSite(objective) then
			sites[#sites + 1] = objective
		end
	end
	if RC.config.draw.plates and not R.plateAt then
		local ok, spots = D.try("plate layout", layoutPlates, sites)
		R.plateAt = (ok and spots) or {}
	end
	for _, objective in ipairs(sites) do
		drawSite(objective)
	end
end

-- A target building (static or map building) died: update its site now instead of
-- at the next refresh.
function R.siteChanged(objective)
	if objective and RC.config.draw.infrastructure and R.sites[objective.id] and isSite(objective) then
		R.sites[objective.id].attackedAt = D.now() -- S2: "UNDER ATTACK" for attackSeconds
		D.try("draw site", drawSite, objective)
	end
end

-- A target building was hit (S_EVENT_HIT): the site is under attack.
function R.siteHit(objective)
	local site = objective and R.sites[objective.id]
	if site and RC.config.draw.infrastructure and isSite(objective) then
		local fresh = not underAttack(site)
		site.attackedAt = D.now()
		if fresh then -- the label changes once, not on every hit
			D.try("draw site", drawSite, objective)
		end
	end
end

---------------------------------------------------------------------------
-- Supply network (campaign routes): map_drawing_overhaul.md R1 and R2.
---------------------------------------------------------------------------
-- R1 (draw.routeShapes, off until checked in DCS): a route is ONE closed freeform
-- running out along its points and back, which should look like the polyline, instead
-- of one line mark per segment. R2: a restyle that keeps the line type (in use by
-- one side -> the other) recolours the marks in place; a new line type ("cut",
-- idle <-> in use) redraws, because setMarkupTypeLine is not synced in multiplayer.

local function routeStyle(route, status)
	local color = (route.kind == "shipping") and RC.colors.lane or RC.colors.route
	local lineType = (route.kind == "shipping") and 3 or 2
	if status == "cut" then
		color, lineType = RC.colors.destroyed, 3
	elseif string.sub(status, 1, 5) == "used:" then
		-- "in use", never the convoy itself (plan section 12)
		color, lineType = RC.colors[string.sub(status, 6)] or color, 1
	end
	return color, lineType
end

local function drawRoutes()
	local cfg = RC.config.draw
	local routes = S.data.network and S.data.network.routes or {}
	for routeId, route in pairs(routes) do
		local status = RC.logistics.enabled() and RC.logistics.routeStatus(routeId) or "idle"
		local color, lineType = routeStyle(route, status)
		local key = "route:" .. routeId
		local item = R.items[key]
		local signature = route.kind .. status
		if item and item.signature ~= signature and item.lineType == lineType and status ~= "cut"
			and item.status ~= "cut" then
			local recoloured = true
			for _, id in ipairs(item.ids) do
				recoloured = D.setMarkColor(id, color) and recoloured
			end
			if recoloured then
				item.signature, item.status = signature, status
			end
		end
		redraw(key, signature, function(ids)
			if cfg.routeShapes and #route.points >= 3 then
				local points = {}
				for i = 1, #route.points do
					points[#points + 1] = route.points[i]
				end
				for i = #route.points - 1, 2, -1 do
					points[#points + 1] = route.points[i]
				end
				add(ids, D.drawPolygon(points, color, RC.colors.none, lineType))
			else
				for i = 1, #route.points - 1 do
					add(ids, D.drawLine(route.points[i], route.points[i + 1], color, lineType))
				end
			end
			if status == "cut" then
				local cut = RC.logistics.cut[routeId]
				local size = cfg.iconSize * 0.6
				add(ids, D.drawLine(at(cut.pos, size, { -1, -1 }), at(cut.pos, size, { 1, 1 }), RC.colors.destroyed, 1))
				add(ids, D.drawLine(at(cut.pos, size, { -1, 1 }), at(cut.pos, size, { 1, -1 }), RC.colors.destroyed, 1))
			end
		end)
		item = R.items[key]
		if item then
			item.lineType, item.status = lineType, status
		end
	end
end

---------------------------------------------------------------------------
-- Text items: one text mark per key, changed in place (setMarkupText) when only the
-- text changes, redrawn when its place or coalition changes.
---------------------------------------------------------------------------

R.texts = {} -- key -> { id, text, coalition, x, y }

-- `minGap` (s): a text that only changed its words waits this long since its last
-- change (fewer network updates for busy bases). `back`: the background colour.
local function showText(key, pos, text, color, coalitionId, size, minGap, back)
	local t = R.texts[key]
	local x, y = math.floor(pos.x), math.floor(pos.y)
	if t and t.coalition == coalitionId and t.x == x and t.y == y then
		if t.text == text or (minGap and D.now() - (t.at or 0) < minGap) then
			return
		end
		if D.setMarkText(t.id, text) then
			t.text, t.at = text, D.now()
			return
		end
	end
	local id = D.drawText(pos, text, color, back or RC.colors.labelBack, size or RC.config.draw.statusFontSize, coalitionId)
	if id then
		if t then
			D.removeMark(t.id)
		end
		R.texts[key] = { id = id, text = text, coalition = coalitionId, x = x, y = y, at = D.now() }
	end
end

local function hideText(key)
	local t = R.texts[key]
	if t then
		D.removeMark(t.id)
		R.texts[key] = nil
	end
end

local function hideTexts(prefix, keep)
	local gone = {}
	for key in pairs(R.texts) do
		if string.sub(key, 1, #prefix) == prefix and not keep[key] then
			gone[#gone + 1] = key
		end
	end
	for _, key in ipairs(gone) do
		hideText(key)
	end
end

---------------------------------------------------------------------------
-- Bases: B1 own status, B2 contested time and fresh captures, B3 flashing
---------------------------------------------------------------------------

R.capturedAt = {} -- cp id -> { at, owner } after a change of owner seen by the drawing
R.lastOwner = {}

-- An airfield's label, written like a strike target's. (No supply figures: owner
-- 2026-12-28, too long; they are on the Supply page of the F10 menu.) FOBs and ships
-- have their name label only.
local function statusLine(cp)
	return cp.name .. "  " .. (cp.runwayDamaged and "RUNWAY DAMAGED" or "RUNWAY OK")
end

local function flashTick(_, time)
	local cfg = RC.config.draw
	R.flashOn = not R.flashOn
	local n = 0
	for _, cp in ipairs(S.cpList) do
		local item = R.items["cp:" .. cp.id]
		if cp.contested and item and item.ids[1] and n < cfg.flashMax then
			n = n + 1
			D.setMarkColor(item.ids[1], R.flashOn and RC.colors.flash or RC.colors.contested)
		end
	end
	if n > 0 and cfg.flash then
		return time + cfg.flashSeconds
	end
	R.flashing = false
	return nil
end

local function baseExtras(cp)
	local cfg = RC.config.draw
	if cp.type == "offmap" then
		return
	end
	local pos = cp.drawnPos or basePosition(cp)
	local radius = cp.captureRadius or cfg.baseRadius
	local color = RC.colors[cp.owner] or RC.colors.neutral
	-- B1: the owner's own runway label, under an airfield (x is north).
	if cfg.baseStatus and cp.type == "airbase" and (cp.owner == "blue" or cp.owner == "red") then
		local l = baseLook()
		showText("bstat:" .. cp.id, { x = pos.x - radius * 1.2 - cfg.statusOffset, y = pos.y }, statusLine(cp),
			labelColor(cp.owner, l), D.sideId(cp.owner), l.labelFontSize or 16, cfg.statusSeconds, l.labelBack)
	else
		hideText("bstat:" .. cp.id)
	end
	-- B2: a fresh capture keeps a dashed ring in the new owner's colour for a while.
	local last = R.lastOwner[cp.id]
	if last and last ~= cp.owner then
		R.capturedAt[cp.id] = { at = D.now(), owner = cp.owner }
	end
	R.lastOwner[cp.id] = cp.owner
	local captured = R.capturedAt[cp.id]
	if captured and (captured.owner ~= cp.owner or D.now() - captured.at > cfg.capturedSeconds) then
		R.capturedAt[cp.id], captured = nil, nil
	end
	local corner = { x = pos.x + radius + cfg.statusOffset * 0.5, y = pos.y }
	if cp.contested then
		local minutes = math.floor((D.now() - (cp.contested.since or D.now())) / 300) * 5 -- in 5-minute steps
		showText("bcont:" .. cp.id, corner, string.format("CONTESTED %d+ min", minutes), RC.colors.contested, -1)
	elseif captured then
		showText("bcont:" .. cp.id, corner, "CAPTURED by " .. cp.owner, color, -1)
	else
		hideText("bcont:" .. cp.id)
	end
	if captured then
		redraw("capt:" .. cp.id, cp.owner, function(ids)
			add(ids, D.drawCircle(pos, radius * 1.25, color, RC.colors.none, 2))
		end)
	elseif R.items["capt:" .. cp.id] then
		removeItem("capt:" .. cp.id)
	end
	-- B3: flashing contested bases, off by default (setter sync not checked).
	if cfg.flash and cp.contested and not R.flashing and timer and timer.scheduleFunction then
		R.flashing = true
		timer.scheduleFunction(flashTick, nil, D.now() + cfg.flashSeconds)
	end
end
R.baseExtras = baseExtras

---------------------------------------------------------------------------
-- Intel: T1 SAM memory (victim coalition), X1 recent fighting (everyone),
-- X2 main effort (own coalition)
---------------------------------------------------------------------------

R.sams = {} -- key -> { side = victim side, pos, range, label, firedAt, ring, text }
R.fights = {} -- list of { pos, at, id }

local function call(object, method, ...)
	if object == nil or object[method] == nil then
		return nil
	end
	local ok, value = pcall(object[method], object, ...)
	if ok then
		return value
	end
	return nil
end

local function samText(m)
	return string.format("%s - fired %d min ago", m.label, math.floor((D.now() - m.firedAt) / 60))
end

local function removeSam(key)
	local m = R.sams[key]
	if m then
		D.removeMark(m.ring)
		D.removeMark(m.text)
		R.sams[key] = nil
	end
end

local function drawSam(m)
	local coa = D.sideId(m.side)
	local enemy = (m.side == "blue") and "red" or "blue"
	m.ring = D.drawCircle(m.pos, m.range, RC.colors[enemy], RC.colors.none, 2, coa)
	m.text = D.drawText({ x = m.pos.x + m.range * 0.7, y = m.pos.y }, samText(m), RC.colors[enemy], RC.colors.labelBack,
		RC.config.draw.statusFontSize, coa)
	m.shown = samText(m)
end

-- S_EVENT_SHOT: a SAM fired. The coalition it fired at remembers where it was.
function R.onShot(event)
	local cfg = RC.config.draw.intel
	if not (cfg and cfg.samMemory) then
		return
	end
	local shooter = event.initiator
	local name = call(shooter, "getName")
	if not name then
		return
	end
	name = tostring(name)
	local key, range
	local entry = S.byName[name]
	if entry and entry.objective.kind == "sam" then -- a campaign SAM site
		key, range = "o" .. tostring(entry.objective.id), S.threatRange(entry.objective)
	else -- a mobile SAM site (group RC|M|<side>|<n>, rc_mobilesam)
		local groupName = call(call(shooter, "getGroup"), "getName")
		if not (groupName and string.sub(tostring(groupName), 1, 5) == "RC|M|") then
			return -- not a SAM site of the campaign
		end
		key = "m" .. tostring(groupName)
	end
	if not range or range <= 0 then
		local desc = call(event.weapon, "getDesc")
		range = (type(desc) == "table" and type(desc.rangeMaxAltMax) == "number" and desc.rangeMaxAltMax) or cfg.samRange
	end
	local side = call(shooter, "getCoalition")
	local victim = (side == 1) and "blue" or ((side == 2) and "red" or nil)
	local point = call(shooter, "getPoint")
	if not (victim and point) then
		return
	end
	local pos = { x = point.x, y = point.z }
	local label = tostring(call(shooter, "getTypeName") or "SAM")
	local m = R.sams[key]
	if m and m.side == victim then
		m.firedAt = D.now()
		local dx, dy = pos.x - m.pos.x, pos.y - m.pos.y
		if dx * dx + dy * dy > cfg.samMove * cfg.samMove then -- a mobile site moved: move or redraw
			m.pos = pos
			if not (D.setMarkStart(m.ring, pos) and D.setMarkStart(m.text, { x = pos.x + m.range * 0.7, y = pos.y })) then
				D.removeMark(m.ring)
				D.removeMark(m.text)
				drawSam(m)
			end
		end
		return
	end
	removeSam(key)
	-- Cap per side: forget the oldest.
	local count, oldestKey, oldest = 0, nil, math.huge
	for k, other in pairs(R.sams) do
		if other.side == victim then
			count = count + 1
			if other.firedAt < oldest then
				oldestKey, oldest = k, other.firedAt
			end
		end
	end
	if count >= cfg.samMax and oldestKey then
		removeSam(oldestKey)
	end
	m = { side = victim, pos = pos, range = math.min(range, cfg.samRangeMax), label = label, firedAt = D.now() }
	drawSam(m)
	R.sams[key] = m
end

-- How long a fight mark stays: a random time in intel.fightSeconds ({ min, max }, or one number).
local function fightLife(cfg)
	local s = cfg.fightSeconds
	if type(s) == "table" then
		return s[1] + math.random() * math.max(0, (s[2] or s[1]) - s[1])
	end
	return s or 900
end

-- A ground unit of `side` died at `point` (vec3): a small X of recent fighting for
-- everyone, in the colour of the side that lost it (owner), gone after 10 to 20 min.
function R.noteFighting(point, side)
	local cfg = RC.config.draw.intel
	if not (cfg and cfg.fighting and point) then
		return
	end
	local pos = { x = point.x, y = point.z }
	for _, f in ipairs(R.fights) do
		local dx, dy = f.pos.x - pos.x, f.pos.y - pos.y
		if f.side == side and dx * dx + dy * dy < cfg.fightMerge * cfg.fightMerge then
			f.at, f.life = D.now(), fightLife(cfg) -- the same fight: keep its mark, restart its clock
			return
		end
	end
	if #R.fights >= cfg.fightMax then
		local f = table.remove(R.fights, 1) -- the oldest goes
		D.removeMark(f.id)
	end
	local colour = (side == "blue" or side == "red") and RC.colors[side] or RC.colors.destroyed
	local id = D.drawText(pos, cfg.fightText, colour, RC.colors.none, RC.config.draw.statusFontSize + 2)
	if id then
		R.fights[#R.fights + 1] = { pos = pos, at = D.now(), life = fightLife(cfg), id = id, side = side }
	end
end

local function intelRefresh()
	local cfg = RC.config.draw.intel
	local now = D.now()
	local gone = {}
	for key, m in pairs(R.sams) do
		if now - m.firedAt > cfg.samSeconds then
			gone[#gone + 1] = key
		else
			local text = samText(m)
			if text ~= m.shown then
				if D.setMarkText(m.text, text) then
					m.shown = text
				else
					D.removeMark(m.text)
					m.text = D.drawText({ x = m.pos.x + m.range * 0.7, y = m.pos.y }, text,
						RC.colors[(m.side == "blue") and "red" or "blue"], RC.colors.labelBack, RC.config.draw.statusFontSize,
						D.sideId(m.side))
					m.shown = text
				end
			end
		end
	end
	for _, key in ipairs(gone) do
		removeSam(key)
	end
	for i = #R.fights, 1, -1 do
		if now - R.fights[i].at > (R.fights[i].life or fightLife(cfg)) then
			D.removeMark(R.fights[i].id)
			table.remove(R.fights, i)
		end
	end
	-- X2: each side's main effort, for that side only.
	for _, side in ipairs({ "blue", "red" }) do
		local focus = cfg.mainEffort and RC.commander and RC.commander.focusOf and RC.commander.focusOf(side)
		local target = focus and focus.cp and S.cps[focus.cp]
		if target and target.pos then
			local radius = target.captureRadius or RC.config.draw.baseRadius
			showText("focus:" .. side, { x = target.pos.x + radius + RC.config.draw.statusOffset * 1.5, y = target.pos.y },
				"MAIN EFFORT: capture " .. target.name, RC.colors[side], D.sideId(side))
		else
			hideText("focus:" .. side)
		end
	end
end

R.intelRefresh = intelRefresh -- (rc_direction: a new main effort shows at once)

---------------------------------------------------------------------------
-- U3: marks per part of the map, each with its own budget (logged once).
---------------------------------------------------------------------------

R.budgetWarned = {}

function R.markCounts()
	local counts = { front = #(RC.frontline and RC.frontline.marks or {}), bases = 0, targets = 0, routes = 0,
		emplacements = 0, texts = 0, intel = 0 }
	local PART = { cp = "bases", capt = "bases", route = "routes", emp = "emplacements" }
	for key, item in pairs(R.items) do
		local part = PART[string.match(key, "^(%a+):") or ""] or "bases"
		counts[part] = counts[part] + #item.ids
	end
	for _, site in pairs(R.sites) do
		local n = (site.ring and 1 or 0) + #(site.ringExtra or {}) + (site.label and 1 or 0) + #site.plate
		for _, ids in pairs(site.boxes) do
			n = n + #ids
		end
		counts.targets = counts.targets + n
	end
	for _ in pairs(R.texts) do
		counts.texts = counts.texts + 1
	end
	for _, m in pairs(R.sams) do
		counts.intel = counts.intel + (m.ring and 1 or 0) + (m.text and 1 or 0)
	end
	counts.intel = counts.intel + #R.fights
	counts.csar = 0
	for _, mark in pairs(RC.csar and RC.csar.marks or {}) do
		counts.csar = counts.csar + (mark.id and 1 or 0)
	end
	return counts
end

local function checkBudgets()
	local cfg = RC.config.draw
	local counts = R.markCounts()
	for part, limit in pairs(cfg.budgets or {}) do
		if (counts[part] or 0) > limit and not R.budgetWarned[part] then
			R.budgetWarned[part] = true
			D.warn(string.format("draw: %s uses %d marks, over its budget of %d", part, counts[part], limit))
		end
	end
	if D.markCount > cfg.markBudget and not R.budgetWarned.total then
		R.budgetWarned.total = true
		D.warn("draw: " .. D.markCount .. " marks exceed the budget of " .. cfg.markBudget)
	end
end

---------------------------------------------------------------------------

function R.refresh()
	local cfg = RC.config.draw
	if cfg.routes then
		D.try("draw routes", drawRoutes) -- restyled when a road is cut or a convoy uses it
	end
	if cfg.bases then
		for _, cp in ipairs(S.cpList) do
			drawBase(cp)
			D.try("draw base extras", baseExtras, cp)
		end
	end
	if cfg.infrastructure then
		R.drawSites()
	end
	-- E1/E2: forward FOBs and motorpools as plates (code FOB / MP) for everyone, and
	-- each FOB's FARP pad label for its own side; drawn while they stand.
	local standing = {}
	for _, e in ipairs(S.emplacements) do
		local key = "emp:" .. e.id
		standing[key] = true
		redraw(key, e.side .. e.kind .. tostring(cfg.plates), function(ids)
			local color = RC.colors[e.side] or RC.colors.neutral
			local code = (e.kind == "fob") and "FOB" or "MP"
			local half = cfg.plates and cfg.plateHalf * cfg.emplacementScale or cfg.emplacementRadius
			if cfg.plates then
				local fill = { color[1], color[2], color[3], cfg.emplacementFill }
				drawPlateAt(ids, e.pos, half, code, color, fill)
			else -- a small owner ring and the code above its north-west edge, like a site label
				add(ids, D.drawCircle(e.pos, half, color, { color[1], color[2], color[3], 0.15 }, 1))
				-- (a FOB in the bases' look, a motorpool in the strike targets')
				local l = (e.kind == "fob") and baseLook() or look()
				add(ids, D.drawText({ x = e.pos.x + half + 60, y = e.pos.y - half }, code, labelColor(e.side, l),
					l.labelBack or RC.colors.labelBack, l.labelFontSize or cfg.siteFontSize))
			end
			if e.kind == "fob" and cfg.farpPads and (e.side == "blue" or e.side == "red") then
				add(ids, D.drawText({ x = e.pos.x - half * 1.6, y = e.pos.y - half }, "FARP pad", color, RC.colors.labelBack,
					cfg.statusFontSize, D.sideId(e.side)))
			end
		end)
	end
	local gone = {}
	for key in pairs(R.items) do
		if string.sub(key, 1, 4) == "emp:" and not standing[key] then
			gone[#gone + 1] = key
		end
	end
	for _, key in ipairs(gone) do
		removeItem(key)
	end
	D.try("draw intel", intelRefresh)
	checkBudgets()
end

function R.start()
	D.try("draw refresh", R.refresh)
	D.every("draw refresh", RC.config.draw.refreshSeconds, R.refresh)
end
