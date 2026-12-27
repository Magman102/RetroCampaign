-- rc_iads: one MOOSE MANTIS per side (plan.md section 8.6, IADS).
-- SAM groups are named RC|SAM|..., early-warning radars RC|EWR|... by the converter;
-- MANTIS finds them by prefix and coalition and, in dynamic mode, keeps its sets
-- current as groups are spawned or die, so no rebuild is needed.
-- Verified against Moose_.lua: MANTIS:New(name, samprefix, ewrprefix, hq, Coalition,
-- dynamic, awacs, EmOnOff, Padding, Zones), MANTIS:Start (FSM). Runs in DCS.
-- Cost: MANTIS's own detection timer (default 30 s) per side.

RC.iads = {}
local I = RC.iads
local D = RC.dcs
local S = RC.state

I.mantis = {}
I.awacs = {} -- side -> group name prefix of its AEW&C flights

local function count(side, kind)
	local n = 0
	for _, objective in ipairs(S.objectiveList) do
		if objective.owner == side and objective.kind == kind then
			for _, group in ipairs(objective.groups) do
				if group.spawned and string.sub(group.name, 1, 7) == ((kind == "ewr") and "RC|EWR|" or "RC|SAM|") then
					n = n + 1
				end
			end
		end
	end
	return n
end

function I.start()
	if not RC.config.iads.enabled then
		D.log("iads: switched off in the config")
		return
	end
	if not MANTIS then
		D.warn("iads: MOOSE MANTIS is not loaded; SAM sites act on their own")
		return
	end
	for _, side in ipairs({ "blue", "red" }) do
		local sams, ewrs = count(side, "sam"), count(side, "ewr")
		-- Also with no radar left (all destroyed before a restart): MANTIS is dynamic,
		-- so a repaired radar or an AEW&C flight joins the network when it appears.
		if sams > 0 then
			-- AEW&C: MANTIS takes one name prefix. The flights of an airwing are named
			-- "<squadron name>_AID-<n>", so the side's AEW&C squadron name is the prefix.
			-- A squadron with aircraft first; else any AEW&C squadron, which may get
			-- aircraft later in this mission (a squadron can start empty when its base
			-- had no parking left at turn 0), and MANTIS keeps its prefix until restart.
			local awacs, empty = nil, nil
			for _, sq in ipairs(S.squadronList) do
				if sq.side == side and sq.primaryTask == "AEWC" then
					if not awacs and sq.owned > 0 then
						awacs = RC.air.mooseNameOf(sq) .. "_AID"
					elseif not empty then
						empty = RC.air.mooseNameOf(sq) .. "_AID"
					end
				end
			end
			awacs = awacs or empty
			I.awacs[side] = awacs
			local ok, mantis = D.try("MANTIS " .. side, MANTIS.New, MANTIS,
				"RC IADS " .. side, "RC|SAM|", "RC|EWR|", nil, side, true, awacs, true)
			if ok and mantis then
				if D.try("MANTIS start " .. side, mantis.Start, mantis) then
					I.mantis[side] = mantis
					D.log(string.format("iads: %s MANTIS started with %d SAM groups and %d EWR groups, %s",
						side, sams, ewrs, awacs and ("AEW&C prefix " .. awacs) or "no AEW&C squadron"))
				end
			end
		else
			D.log(string.format("iads: %s has no SAM groups (%d EWR groups); no MANTIS", side, ewrs))
		end
	end
	D.try("iads network", I.startNetwork)
end

---------------------------------------------------------------------------
-- Command network: comms, power and command centres (owner request, from the
-- design-document review: make strikes on the air defence nodes matter).
--
-- Retribution's advanced IADS links each radar site to comms buildings
-- (ConnectionNode) and power stations (PowerSource), and gives each side command
-- centres; the converter exports that network (data.iads.nodes). Retribution hands
-- it to Skynet, whose rules are followed here (skynet-iads-compiled.lua:
-- hasWorkingPowerSource, hasActiveConnectionNode, isCommandCenterUsable):
--   * a site with power stations listed needs one of them standing, or it is DARK:
--     radar off, it cannot fight;
--   * a site with comms listed needs one of them standing, or it is AUTONOMOUS:
--     out of the network, radar on, it fights with what it sees itself;
--   * a side with command centres needs one standing that has its own power and
--     comms, or every one of its sites is AUTONOMOUS.
-- A building only counts for its present owner, so a captured comms site cuts the
-- old owner's sites off. Point-defence links are not used.
--
-- "Out of the network" is MANTIS without that group: it is removed from MANTIS's
-- SAM and EWR sets (SET_BASE:Remove; dynamic sets only add groups again on their
-- birth event, so a group respawned by culling is caught and removed again).
-- Verified against Moose_.lua: SET_BASE:Remove(name, noEvent), SET_BASE:Add(name,
-- object), MANTIS.SAM_Group / EWR_Group, MANTIS:_RefreshSAMTable (internal; MANTIS
-- also runs it itself every third status). Raw DCS: Group.enableEmission,
-- Controller:setOption(AI.Option.Ground.id.ALARM_STATE, ...). Not run in DCS yet.
-- Cost: one pass over the linked sites every iads.nodes.checkSeconds.
---------------------------------------------------------------------------

I.sites = {} -- group name -> { name, label, objective, power = {refs}, comms = {refs} }
I.commandCentres = {} -- list of { ref, side, power = {refs}, comms = {refs} }
I.siteState = {} -- group name -> "linked" | "autonomous" | "dark"
I.applied = {} -- group name -> { state, spawnedAt } last applied to the DCS group
I.commandUp = { blue = true, red = true }
I.nodeStats = { autonomous = 0, dark = 0, changes = 0 }

local function nodeCfg()
	return RC.config.iads.nodes
end

-- { objective, group } for a node connection, or nil when it is not in the data.
local function ref(objectiveId, groupId)
	local objective = S.objectives[objectiveId]
	if not objective then
		return nil
	end
	for _, group in ipairs(objective.groups) do
		if group.id == groupId then
			return { objective = objective, group = group }
		end
	end
	return nil
end

local function refAlive(r, side)
	if r.objective.owner ~= side then
		return false -- taken by the enemy: it no longer serves this side
	end
	for _, unit in ipairs(r.group.units) do
		if unit.alive then
			return true
		end
	end
	return false
end

-- Skynet: with no element of that kind listed, the site counts as having it.
local function anyAlive(list, side)
	if #list == 0 then
		return true
	end
	for _, r in ipairs(list) do
		if refAlive(r, side) then
			return true
		end
	end
	return false
end

local SITE_ROLES = { Sam = true, SamAsEwr = true, Ewr = true }

local function inNetworkNames(name)
	return name and (string.sub(name, 1, 7) == "RC|SAM|" or string.sub(name, 1, 7) == "RC|EWR|")
end

function I.buildNetwork()
	I.sites, I.commandCentres = {}, {}
	local links = 0
	for _, node in ipairs((S.data.iads or {}).nodes or {}) do
		local power, comms = {}, {}
		for _, c in ipairs(node.connections or {}) do
			local r = ref(c.objective, c.group)
			if r and c.role == "PowerSource" then
				power[#power + 1] = r
			elseif r and c.role == "ConnectionNode" then
				comms[#comms + 1] = r
			end
		end
		local own = ref(node.objective, node.group)
		if own and node.role == "CommandCenter" then
			I.commandCentres[#I.commandCentres + 1] = { ref = own, side = node.owner, power = power, comms = comms }
		elseif own and SITE_ROLES[node.role] and inNetworkNames(own.group.name) and (#power > 0 or #comms > 0) then
			I.sites[own.group.name] = { name = own.group.name, label = own.objective.name, objective = own.objective,
				power = power, comms = comms }
			links = links + #power + #comms
		end
	end
	local n = 0
	for _ in pairs(I.sites) do
		n = n + 1
	end
	return n, links
end

local function inMantis(side, name)
	local mantis = I.mantis[side]
	if not mantis then
		return false
	end
	for _, set in ipairs({ mantis.SAM_Group, mantis.EWR_Group }) do
		if set and set.Set and set.Set[name] then
			return true
		end
	end
	return false
end

-- Takes `name` out of a side's MANTIS, or puts it back.
local function setInMantis(side, name, inside)
	local mantis = I.mantis[side]
	if not mantis then
		return
	end
	local changed = false
	for _, set in ipairs({ mantis.SAM_Group, mantis.EWR_Group }) do
		if set and set.Set then
			if not inside and set.Set[name] then
				set:Remove(name, true)
				changed = true
			elseif inside and not set.Set[name] and GROUP and GROUP.FindByName
				and (set == mantis.EWR_Group or string.sub(name, 1, 7) == "RC|SAM|") then
				local g = GROUP:FindByName(name)
				if g then
					set:Add(name, g)
					changed = true
				end
			end
		end
	end
	if changed and mantis._RefreshSAMTable then
		D.try("MANTIS refresh " .. side, mantis._RefreshSAMTable, mantis)
	end
end

-- Puts the DCS group into the behaviour of its state.
local function apply(site, state)
	local side = site.objective.owner
	local group = nil
	for _, g in ipairs(site.objective.groups) do
		if g.name == site.name then
			group = g
		end
	end
	if not (group and group.spawned) or site.objective.virtual then
		return -- culled or not spawned: applied when it comes back
	end
	local last = I.applied[site.name]
	local respawned = last and last.spawnedAt ~= group.spawnedAt
	local readded = state ~= "linked" and inMantis(side, site.name)
	if (last and last.state == state or (not last and state == "linked")) and not respawned and not readded then
		return
	end
	local ok, dcsGroup = pcall(Group.getByName, site.name)
	if not (ok and dcsGroup and dcsGroup:isExist()) then
		return
	end
	-- Back in the network from dark: radar on and alarm red again before MANTIS takes the
	-- site back (Dec 1 review: an EWR, which MANTIS never switches, stayed dark for good).
	if state == "linked" and last and last.state == "dark" and not respawned then
		local controller = dcsGroup:getController()
		local ground = AI and AI.Option and AI.Option.Ground
		if controller and ground and ground.id and ground.id.ALARM_STATE then
			D.try("alarm state " .. site.name, controller.setOption, controller, ground.id.ALARM_STATE,
				ground.val.ALARM_STATE.RED)
		end
		if dcsGroup.enableEmission then
			D.try("emission " .. site.name, dcsGroup.enableEmission, dcsGroup, true)
		end
	end
	setInMantis(side, site.name, state == "linked")
	if state ~= "linked" then
		local controller = dcsGroup:getController()
		local ground = AI and AI.Option and AI.Option.Ground
		if controller and ground and ground.id and ground.id.ALARM_STATE then
			local value = (state == "dark") and ground.val.ALARM_STATE.GREEN or ground.val.ALARM_STATE.RED
			D.try("alarm state " .. site.name, controller.setOption, controller, ground.id.ALARM_STATE, value)
		end
		if dcsGroup.enableEmission then
			D.try("emission " .. site.name, dcsGroup.enableEmission, dcsGroup, state ~= "dark")
		end
	end
	I.applied[site.name] = { state = state, spawnedAt = group.spawnedAt }
end

local WHY = {
	dark = "has no power left: radar off",
	autonomous = "is cut off from the network: it fights on its own",
	linked = "is back in the network",
}

function I.nodeTick()
	local up = {}
	for _, side in ipairs({ "blue", "red" }) do
		local any, usable = false, false
		for _, cc in ipairs(I.commandCentres) do
			if cc.side == side then
				any = true
				if refAlive(cc.ref, side) and anyAlive(cc.power, side) and anyAlive(cc.comms, side) then
					usable = true
				end
			end
		end
		up[side] = usable or not any
		if up[side] ~= I.commandUp[side] then
			I.nodeStats.changes = I.nodeStats.changes + 1
			D.log(string.format("iads: %s %s", side, up[side] and "has a working command centre again"
				or "has lost its last working command centre: every site fights on its own"))
		end
		I.commandUp[side] = up[side]
	end
	local autonomous, dark = 0, 0
	for name, site in pairs(I.sites) do
		local side = site.objective.owner
		local state = "linked"
		if side == "blue" or side == "red" then
			if not anyAlive(site.power, side) then
				state = "dark"
			elseif not anyAlive(site.comms, side) or not up[side] then
				state = "autonomous"
			end
		end
		local before = I.siteState[name] or "linked"
		if state ~= before then
			I.nodeStats.changes = I.nodeStats.changes + 1
			D.log(string.format("iads: %s %s %s", side, site.label, WHY[state]))
		end
		I.siteState[name] = state
		if state == "dark" then
			dark = dark + 1
		elseif state == "autonomous" then
			autonomous = autonomous + 1
		end
		if S.unitCounts(site.objective) > 0 then
			apply(site, state)
		end
	end
	I.nodeStats.autonomous, I.nodeStats.dark = autonomous, dark
end

-- For the commander: true when every network site of this objective has lost its
-- power (radar off, out of MANTIS). Objectives outside the network are never dark.
function I.objectiveDark(objective)
	local any = false
	for _, group in ipairs(objective.groups or {}) do
		if I.sites[group.name] then
			any = true
			if I.siteState[group.name] ~= "dark" then
				return false
			end
		end
	end
	return any
end

-- For the status menu, or nil when the side has no linked sites.
function I.networkSummary(side)
	local total, cut, dark = 0, 0, 0
	for name, site in pairs(I.sites) do
		if site.objective.owner == side and S.unitCounts(site.objective) > 0 then
			total = total + 1
			if I.siteState[name] == "autonomous" then
				cut = cut + 1
			elseif I.siteState[name] == "dark" then
				dark = dark + 1
			end
		end
	end
	if total == 0 then
		return nil
	end
	return string.format("Air defence network: %d of %d sites cut off, %d without power%s", cut, total, dark,
		I.commandUp[side] and "" or "; command centre lost")
end

function I.describeNetwork()
	return string.format("iads: network %d sites, %d cut off, %d dark, command blue %s / red %s, %d changes",
		(function() local n = 0 for _ in pairs(I.sites) do n = n + 1 end return n end)(),
		I.nodeStats.autonomous, I.nodeStats.dark, I.commandUp.blue and "up" or "lost", I.commandUp.red and "up" or "lost",
		I.nodeStats.changes)
end

function I.startNetwork()
	if not nodeCfg().enabled then
		return
	end
	local sites, links = I.buildNetwork()
	if sites == 0 and #I.commandCentres == 0 then
		D.log("iads: no command network in this campaign (Retribution's advanced IADS is off for it)")
		return
	end
	D.log(string.format("iads: command network of %d radar sites (%d comms and power links) and %d command centres",
		sites, links, #I.commandCentres))
	D.try("iads network", I.nodeTick)
	D.every("iads network", nodeCfg().checkSeconds, I.nodeTick)
end
