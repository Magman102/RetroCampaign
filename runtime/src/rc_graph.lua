-- rc_graph: the route graph of the campaign (plan 10.1, fix-plan B4).
--
-- Nodes are bases, edges the campaign's routes (data network.routes: roads, and
-- shipping lanes when asked for), cost = the route's length in metres. A road cut by a
-- destroyed bridge (S.cutRoutes) is no edge until it is repaired. Dijkstra gives the
-- cheapest chain of a side's own bases between two of them. Results are cached and the
-- cache is dropped whenever a road is cut or repaired or a base changes hands (a
-- signature of both is compared on every call, so no caller has to remember to tell
-- the graph). DCS road pathing still drives the vehicles: land.findPathOnRoads is not
-- called at run time. Rail stays out (fix-plan B13).
--
-- No raw DCS calls. Stubbed tests only.

RC.graph = {}
local Gr = RC.graph
local S = RC.state
local T = RC.theater

Gr.stats = { searches = 0, cached = 0, rebuilds = 0 }

local lengths = {} -- route id -> metres (routes never change during a mission)
local cache, cacheKey = {}, nil

-- Length of one route of the data file (its points), in metres.
function Gr.length(routeId)
	local known = lengths[routeId]
	if known then
		return known
	end
	local route = S.data.network and S.data.network.routes and S.data.network.routes[routeId]
	local total = 0
	if route and route.points and #route.points >= 2 then
		for i = 1, #route.points - 1 do
			total = total + T.distance(route.points[i], route.points[i + 1])
		end
	elseif route and S.cps[route.from] and S.cps[route.to] then
		total = T.distance(S.cps[route.from].pos, S.cps[route.to].pos)
	end
	lengths[routeId] = total
	return total
end

-- Is the route usable now (exists, and not cut by a bridge)?
function Gr.open(routeId)
	return routeId ~= nil and S.cutRoutes[routeId] == nil
		and S.data.network ~= nil and S.data.network.routes ~= nil and S.data.network.routes[routeId] ~= nil
end

-- Every base's edges: { [cpId] = { { to = cpId, route = id, kind, cost } } }.
local adjacency = nil
local function edges()
	if adjacency then
		return adjacency
	end
	adjacency = {}
	for routeId, route in pairs(S.data.network and S.data.network.routes or {}) do
		if S.cps[route.from] and S.cps[route.to] and route.from ~= route.to then
			local cost = Gr.length(routeId)
			for _, pair in ipairs({ { route.from, route.to }, { route.to, route.from } }) do
				local list = adjacency[pair[1]] or {}
				adjacency[pair[1]] = list
				list[#list + 1] = { to = pair[2], route = routeId, kind = route.kind, cost = cost }
			end
		end
	end
	for _, list in pairs(adjacency) do
		table.sort(list, function(a, b) return tostring(a.route) < tostring(b.route) end) -- (a fixed order)
	end
	return adjacency
end

-- The state the cached paths depend on: cut roads and base owners.
local function signature()
	local parts = {}
	for routeId in pairs(S.cutRoutes) do
		parts[#parts + 1] = tostring(routeId)
	end
	table.sort(parts)
	parts[#parts + 1] = "|"
	for _, cp in ipairs(S.cpList) do
		parts[#parts + 1] = string.sub(cp.owner or "?", 1, 1)
	end
	return table.concat(parts, ",")
end

local function freshCache()
	local key = signature()
	if key ~= cacheKey then
		if cacheKey then
			Gr.stats.rebuilds = Gr.stats.rebuilds + 1
		end
		cache, cacheKey = {}, key
	end
end

-- Does `side` have any road between two of its bases (cut or not)? Campaigns without a
-- road network give the callers their old straight-line rules.
function Gr.hasRoads(side)
	for id, list in pairs(edges()) do
		local a = S.cps[id]
		for _, e in ipairs(list) do
			local b = S.cps[e.to]
			if e.kind == "road" and a and b and a.owner == side and b.owner == side then
				return true
			end
		end
	end
	return false
end

-- The cheapest chain of `from`'s side's own bases from `from` to `to` over open routes
-- of the given kinds (default roads only). Returns the list of bases (from first),
-- its cost in metres and the set of route ids it uses, or nil when there is none.
-- `maxCost`: paths dearer than this count as none.
function Gr.path(from, to, maxCost, kinds)
	if not from or not to then
		return nil
	end
	kinds = kinds or { road = true }
	local side = from.owner
	if to.owner ~= side then
		return nil
	end
	if from == to then
		return { from }, 0, {}
	end
	freshCache()
	local kindKey = {}
	for k in pairs(kinds) do kindKey[#kindKey + 1] = k end
	table.sort(kindKey)
	local key = tostring(from.id) .. ">" .. tostring(to.id) .. ":" .. table.concat(kindKey, "+")
	local hit = cache[key]
	Gr.stats.searches = Gr.stats.searches + 1
	if hit == nil then
		hit = Gr.search(from, to, kinds) or false
		cache[key] = hit
	else
		Gr.stats.cached = Gr.stats.cached + 1
	end
	if not hit or (maxCost and hit.cost > maxCost) then
		return nil
	end
	local path, ids = {}, {}
	for i, id in ipairs(hit.ids) do path[i] = S.cps[id] end
	for routeId in pairs(hit.routes) do ids[routeId] = true end
	return path, hit.cost, ids
end

-- Dijkstra (no cache): { ids = { cp ids }, cost, routes = { [routeId] = true } } or nil.
function Gr.search(from, to, kinds)
	local side = from.owner
	local adj = edges()
	local dist, previous, via, done = { [from.id] = 0 }, {}, {}, {}
	while true do
		-- The nearest open node (bases are few: a linear scan is enough).
		local at, best = nil, math.huge
		for id, d in pairs(dist) do
			if not done[id] and (d < best or (d == best and at and tostring(id) < tostring(at))) then
				at, best = id, d
			end
		end
		if not at then
			return nil
		end
		if at == to.id then
			break
		end
		done[at] = true
		for _, e in ipairs(adj[at] or {}) do
			local other = S.cps[e.to]
			if kinds[e.kind] and other and other.owner == side and not done[e.to] and Gr.open(e.route) then
				local d = best + e.cost
				if dist[e.to] == nil or d < dist[e.to] then
					dist[e.to], previous[e.to], via[e.to] = d, at, e.route
				end
			end
		end
	end
	local ids, routes = {}, {}
	local at = to.id
	while at do
		table.insert(ids, 1, at)
		if via[at] then
			routes[via[at]] = true
		end
		at = previous[at]
	end
	return { ids = ids, cost = dist[to.id], routes = routes }
end

-- (tests) forget the cached graph, as after loading another data file.
function Gr.reset()
	adjacency, cache, cacheKey, lengths = nil, {}, nil, {}
end
