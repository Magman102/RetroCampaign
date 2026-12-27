-- rc_marks: F10 map-mark commands (docs/research/f10_qol_ideas.md idea 1).
--
-- A player types a command into an F10 map mark set to their own coalition, for
-- example "tanker 090 30" or "jtac 1511". The first word picks the command (an
-- optional leading "rc" is skipped); modules register their words with M.register.
-- A mark whose first word is not ours is left alone, so players' own notes stay.
-- A handled mark is removed and the answer goes to the player's group (or to the
-- coalition when DCS gives no initiator). Marks set "for all" (coalition -1) are
-- never obeyed: the enemy could read them.
--
-- Raw DCS API: world.event.S_EVENT_MARK_ADDED / S_EVENT_MARK_CHANGE (event.idx,
-- text, pos, coalition, initiator, groupID), trigger.action.removeMark,
-- outTextForGroup / outTextForCoalition. Events arrive through rc_events (one
-- handler). Foothold reads mark commands the same way (zoneCommanderv2 :28088).
-- A mark is usually placed empty and typed afterwards, so MARK_CHANGE is the event
-- that carries the text; both are handled.
-- Cost: one string match per mark event; nothing timed.

RC.marks = {}
local M = RC.marks
local D = RC.dcs

M.commands = {} -- word -> { fn = function(ctx) -> reply text }
M.helpLines = {} -- { group, example, text } in the order modules add them (M.addHelp)
M.groups = {} -- group names in the order they first appear
M.stats = { handled = 0, ignored = 0, failed = 0, own = 0 }

local function cfg()
	return RC.config.marks or {}
end

-- word: lower case, no spaces. fn(ctx) returns the text to send back (or nil).
-- ctx = { side, coalitionId, pos = { x, y }, args = { words after the command, lower case },
--         raw = original text, unit, player, groupId, helicopter,
--         dashed = typed in Foothold's "-word" form }
function M.register(word, fn)
	M.commands[string.lower(word)] = { fn = fn }
end

-- One line of "help": what to type (one example) and what it does, under a group.
function M.addHelp(group, example, text)
	if not M.groups[group] then
		M.groups[group] = true
		M.groups[#M.groups + 1] = group
	end
	M.helpLines[#M.helpLines + 1] = { group = group, example = example, text = text }
end

local function words(text)
	local out = {}
	for w in string.gmatch(string.lower(text), "%S+") do
		out[#out + 1] = w
	end
	return out
end

local function call(object, method)
	if object == nil or type(object[method]) ~= "function" then
		return nil
	end
	local ok, result = pcall(object[method], object)
	return ok and result or nil
end

function M.reply(ctx, text, seconds)
	if not text or text == "" then
		return
	end
	if ctx.groupId then
		D.try("outTextForGroup", trigger.action.outTextForGroup, ctx.groupId, text, seconds or 20)
	elseif ctx.coalitionId == 1 or ctx.coalitionId == 2 then
		D.try("outTextForCoalition", trigger.action.outTextForCoalition, ctx.coalitionId, text, seconds or 20)
	end
end

-- Every command with one example, by group.
function M.help()
	local parts = { "MAP MARK COMMANDS", "Put the text in an F10 map mark set to your coalition (not \"all\"). The mark goes when it is done." }
	for _, group in ipairs(M.groups) do
		parts[#parts + 1] = ""
		parts[#parts + 1] = "-- " .. group .. " --"
		for _, line in ipairs(M.helpLines) do
			if line.group == group then
				parts[#parts + 1] = string.format("  %s  :  %s", line.example, line.text)
			end
		end
	end
	parts[#parts + 1] = ""
	parts[#parts + 1] = "  help  :  this list"
	return table.concat(parts, "\n")
end

function M.onEvent(event)
	if cfg().enabled == false then
		return
	end
	-- The script's own marks (JTAC sightings "JTAC Axeman 1: ...", drawings) come back
	-- as MARK_ADDED events too: never commands (owner's Syria North log).
	if D.isOwnMark and D.isOwnMark(event.idx) then
		M.stats.own = M.stats.own + 1
		return
	end
	local text = event.text
	if type(text) ~= "string" or text == "" or type(event.pos) ~= "table" then
		return
	end
	local list = words(text)
	if list[1] == "rc" then
		table.remove(list, 1)
	end
	-- Foothold's dash form ("-smoke blue", its Zeus.lua game-master marks) is the same
	-- command without the dash. Only for our words: other "-" notes stay the player's.
	local dashed = false
	local bare = string.match(list[1] or "", "^%-+(.+)$")
	if bare and (M.commands[string.match(bare, "^([%w%-]+)") or ""] or bare == "help") then
		list[1], dashed = bare, true
	end
	-- Foothold's "word:value" form ("jtac-code:1688") is "word value".
	local head, rest = string.match(list[1] or "", "^([%w%-]+):(.*)$")
	if head then
		list[1] = head
		if rest ~= "" then
			table.insert(list, 2, rest)
		end
	end
	local word = list[1]
	local command = word and (M.commands[word] or (word == "help" and list[2] == nil and RC.marks.helpCommand))
	if not command then
		return -- not ours
	end
	table.remove(list, 1)
	local unit = event.initiator
	local group = unit and call(unit, "getGroup")
	local ctx = {
		coalitionId = event.coalition, side = D.sideName(event.coalition),
		pos = { x = event.pos.x, y = event.pos.z }, args = list, raw = text, unit = unit, dashed = dashed,
		player = unit and call(unit, "getPlayerName") or nil,
		groupId = event.groupID or (group and call(group, "getID")) or nil,
	}
	if ctx.groupId == 0 then
		ctx.groupId = group and call(group, "getID") or nil
	end
	local desc = unit and call(unit, "getDesc")
	ctx.helicopter = desc ~= nil and desc.category == 1
	if event.coalition ~= 1 and event.coalition ~= 2 then
		M.stats.ignored = M.stats.ignored + 1
		if ctx.groupId then
			M.reply(ctx, "Map command ignored: set the mark to your coalition, not to all.", 15)
		end
		return
	end
	-- An initiator of the other side (a Game Master writing into a coalition mark) is not obeyed.
	local unitSide = unit and call(unit, "getCoalition")
	if unitSide and unitSide ~= event.coalition then
		M.stats.ignored = M.stats.ignored + 1
		return
	end
	if event.idx then
		pcall(trigger.action.removeMark, event.idx)
	end
	local ok, answer = pcall(command.fn, ctx)
	if not ok then
		M.stats.failed = M.stats.failed + 1
		D.err("mark command '" .. tostring(word) .. "': " .. tostring(answer))
		M.reply(ctx, "Map command failed; the server log has the details.", 15)
		return
	end
	M.stats.handled = M.stats.handled + 1
	D.log(string.format("marks: %s %s by %s: %s", ctx.side, text, tostring(ctx.player or "?"), tostring(answer)))
	M.reply(ctx, answer, (type(answer) == "string" and #answer > 300) and 45 or 20)
end

-- "help" on its own lists the commands (registered here so it always exists).
M.helpCommand = { fn = function() return M.help() end }
