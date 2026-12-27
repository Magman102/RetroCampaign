-- rc_persist: save and load the campaign state (plan.md section 13).
--
-- File: <lfs.writedir()>RetroCampaign/<campaign>_state.lua, a Lua file that returns
-- one table. Written to <file>.tmp first: with os it is then renamed over the file;
-- without os (a server that frees io and lfs only) the file is written next and the
-- .tmp emptied, so a crash mid-write leaves a complete copy either way. Load falls
-- back to the .tmp, then to the backups, when the file itself is unreadable.
-- Rotated backups: <file>.1 (newest) .. .N.
-- Needs io and lfs (desanitized MissionScripting.lua). Without them the campaign runs
-- but does not save.
-- Cost: every saveSeconds, only if state changed: one snapshot + one file write
-- (Dust To Dust: a 219 KB file, 12 to 14 ms and about 1 MB of garbage per save).

RC.persist = {}
local P = RC.persist
local D = RC.dcs
local S = RC.state

P.available = false
P.path = nil
P.saves = 0
P.lastSaveAt = nil
P.startedAt = 0 -- mission time when this run's clock started

---------------------------------------------------------------------------
-- Serializer: plain data only (tables, strings, numbers, booleans).
---------------------------------------------------------------------------

local function keyLess(a, b)
	local ta, tb = type(a), type(b)
	if ta ~= tb then
		return ta == "number"
	end
	return a < b
end

local function writeValue(v, out, depth)
	local t = type(v)
	if t == "table" then
		local keys = {}
		for k in pairs(v) do
			keys[#keys + 1] = k
		end
		table.sort(keys, keyLess)
		local pad = string.rep("\t", depth + 1)
		out[#out + 1] = "{\n"
		for _, k in ipairs(keys) do
			local kt = type(k)
			if kt == "number" then
				out[#out + 1] = pad .. "[" .. tostring(k) .. "] = "
			elseif kt == "string" then
				out[#out + 1] = pad .. "[" .. string.format("%q", k) .. "] = "
			else
				error("cannot save a key of type " .. kt)
			end
			writeValue(v[k], out, depth + 1)
			out[#out + 1] = ",\n"
		end
		out[#out + 1] = string.rep("\t", depth) .. "}"
	elseif t == "string" then
		out[#out + 1] = string.format("%q", v)
	elseif t == "number" then
		if v ~= v or v == math.huge or v == -math.huge then
			error("cannot save the number " .. tostring(v))
		end
		-- Lua 5.1's %d goes through a C long, 32 bits on Windows: whole numbers past 2^31
		-- (player stats in dollars) are written with %.0f, exact up to 2^53.
		if v == math.floor(v) and math.abs(v) < 2147483647 then
			out[#out + 1] = string.format("%d", v)
		elseif v == math.floor(v) and math.abs(v) < 1e15 then
			out[#out + 1] = string.format("%.0f", v)
		else
			out[#out + 1] = string.format("%.14g", v)
		end
	elseif t == "boolean" then
		out[#out + 1] = v and "true" or "false"
	else
		error("cannot save a value of type " .. t)
	end
end

function P.serialize(tbl)
	local out = { "-- RetroCampaign state. Written by the server; do not edit while it runs.\nreturn " }
	writeValue(tbl, out, 0)
	out[#out + 1] = "\n"
	return table.concat(out)
end

---------------------------------------------------------------------------
-- Files
---------------------------------------------------------------------------

local function readFile(path)
	local f = io.open(path, "rb")
	if not f then
		return nil
	end
	local text = f:read("*a")
	f:close()
	return text
end

local function writeFile(path, text)
	local f, err = io.open(path, "wb")
	if not f then
		error("cannot open " .. path .. ": " .. tostring(err))
	end
	f:write(text)
	f:close()
end

local function replaceFile(tmp, target, text)
	if os and os.rename and os.remove then
		writeFile(tmp, text)
		os.remove(target) -- Windows rename does not overwrite
		local ok, err = os.rename(tmp, target)
		if not ok then
			error("cannot rename " .. tmp .. ": " .. tostring(err))
		end
	else
		-- No os library: the complete copy goes to the .tmp before the file is touched,
		-- and is emptied once the file is whole (an empty .tmp is never loaded, so
		-- deleting the file still starts the campaign again).
		writeFile(tmp, text)
		writeFile(target, text)
		writeFile(tmp, "")
	end
end

-- The table a save file returns, or nil and why not.
local function readSave(path)
	local text = readFile(path)
	if not text or text == "" then
		return nil, "missing or empty"
	end
	local chunk, err = loadstring(text, "=state")
	if not chunk then
		return nil, err
	end
	local ok, save = pcall(chunk)
	if not ok then
		return nil, save
	end
	if type(save) ~= "table" then
		return nil, "does not return a table"
	end
	return save
end

-- Reads the table a file written by P.writeAtomic returns. When the file is broken or
-- missing after a crash while saving, the .tmp holds the complete copy (os: the file
-- was removed before the rename; no os: it was half written). Backups <path>.1..n
-- stand in only for a file that exists but is broken: a deleted file means "start
-- again". Returns the table (or nil), the path it came from, why the file itself
-- failed, and whether the file exists.
function P.readTable(path, backups)
	local exists = readFile(path) ~= nil
	local save, err = readSave(path)
	if save then
		return save, path, nil, true
	end
	local candidates = { path .. ".tmp" }
	if exists then
		for i = 1, backups or 0 do
			candidates[#candidates + 1] = path .. "." .. i
		end
	end
	for _, candidate in ipairs(candidates) do
		local copy = readSave(candidate)
		if copy then
			return copy, candidate, err, exists
		end
	end
	return nil, nil, err, exists
end

-- For other files next to the save (rc_stats' all-time file).
function P.readText(path)
	return readFile(path)
end

function P.writeAtomic(path, text)
	replaceFile(path .. ".tmp", path, text)
end

local function safeName(name)
	return (string.gsub(tostring(name), "[^%w%-_]", "_"))
end

-- Where a refused save is kept (never rotated): <campaign>_state.refused.lua.
function P.refusedPath()
	return (string.gsub(P.path, "%.lua$", "")) .. ".refused.lua"
end

-- The campaign was won: the last save is kept where rotation never reaches and the
-- save file says "start again" (rc_main RC.endgame). Saving stops. Returns the copy's
-- path, or nil without a save folder.
function P.resetAfterWin(side)
	if not P.available then
		return nil
	end
	P.save(true)
	local current = readFile(P.path)
	local kept = nil
	if current then
		local stem = (string.gsub(P.path, "%.lua$", "")) .. string.format(".won-%dh", math.floor(P.elapsed() / 3600))
		kept = stem .. ".lua"
		local n = 1
		while readFile(kept) do -- an earlier campaign won at the same hour: never overwrite it
			n = n + 1
			kept = stem .. "-" .. n .. ".lua"
		end
		writeFile(kept, current)
		D.try("backup rotation", P.rotateBackups)
	end
	P.writeAtomic(P.path, P.serialize({ reset = true, wonBy = side, keptAs = kept }))
	P.resetDone = true
	return kept
end

-- Shifts <path>.1..N up by one and copies the current file to <path>.1.
function P.rotateBackups()
	local current = readFile(P.path)
	if not current then
		return
	end
	local n = RC.config.persistence.backups
	for i = n - 1, 1, -1 do
		local text = readFile(P.path .. "." .. i)
		if text then
			writeFile(P.path .. "." .. (i + 1), text)
		end
	end
	writeFile(P.path .. ".1", current)
	-- Copies beyond the limit (left from a larger `backups`, it was 10) are deleted.
	if os and os.remove then
		for i = n + 1, 20 do
			pcall(os.remove, P.path .. "." .. i)
		end
	end
end

---------------------------------------------------------------------------

function P.elapsed()
	return S.clock.elapsed + (D.now() - P.startedAt)
end

-- Saves now if anything changed (or always with force). Returns true if written.
function P.save(force)
	if P.resetDone then
		return false -- the campaign was reset after a win: nothing more is saved
	end
	if P.available and RC.stats and RC.stats.save then
		D.try("stats save", RC.stats.save, force) -- its own file, its own dirty flag
	end
	if not P.available or not (S.dirty or force) then
		return false
	end
	local ok, message = pcall(function()
		local text = P.serialize(S.snapshot(P.elapsed()))
		replaceFile(P.path .. ".tmp", P.path, text)
	end)
	if not ok then
		D.err("save failed: " .. tostring(message))
		return false
	end
	S.dirty = false
	P.saves = P.saves + 1
	P.lastSaveAt = D.now()
	return true
end

-- A save within persistence.soonSeconds, for changes worth more than the autosave
-- interval (a turn, a banked player). Several calls in that time make one save.
P.soonAt = nil
function P.saveSoon()
	if not P.available or P.soonAt then
		return
	end
	P.soonAt = D.now() + (RC.config.persistence.soonSeconds or 10)
	timer.scheduleFunction(function()
		P.soonAt = nil
		D.try("quick save", P.save, false)
		return nil
	end, nil, P.soonAt)
end

-- Call after S.init. Loads the save file if there is one for this data file.
function P.load()
	local cfg = RC.config.persistence
	P.startedAt = D.now()
	if not cfg.enabled then
		D.log("persistence: switched off in the config")
		return false
	end
	if not io or not lfs or not lfs.writedir then
		D.warn("persistence: io/lfs are not available (MissionScripting.lua is sanitized); running WITHOUT saving")
		return false
	end
	local dir = lfs.writedir() .. cfg.folder
	if lfs.mkdir then
		-- Create each level ("Missions", then "Missions/Saves"); existing ones fail quietly.
		local partial = lfs.writedir()
		for part in string.gmatch(cfg.folder, "[^/\\]+") do
			partial = partial .. part
			pcall(lfs.mkdir, partial)
			partial = partial .. "/"
		end
	end
	P.path = dir .. "/" .. safeName(S.meta.campaign) .. "_state.lua"
	P.available = true

	local save, from, err, exists = P.readTable(P.path, cfg.backups)
	if from == P.path then
		D.try("backup rotation", P.rotateBackups)
	else
		if not save then
			if exists then
				D.err("persistence: save file is unreadable (" .. tostring(err) .. ") and no readable copy or backup; starting from turn zero")
			else
				D.log("persistence: no save at " .. P.path .. "; starting from turn zero")
			end
			return false
		end
		D.warn("persistence: " .. P.path .. (exists and (" is unreadable (" .. tostring(err) .. ")") or " is missing")
			.. "; continuing from " .. from .. " (a save was cut short)")
	end
	if type(save) == "table" and save.reset == true then
		-- The campaign was won and reset (rc_main RC.endgame): a fresh start, as wanted.
		D.log("persistence: the campaign was won and reset" .. (save.wonBy and (" (" .. tostring(save.wonBy) .. " won)") or "")
			.. "; starting from turn zero. The won campaign is kept as " .. tostring(save.keptAs or (P.path .. ".1")))
		return false
	end
	local restored, detail = S.restore(save)
	if not restored then
		local text = "persistence: save not used: " .. tostring(detail) .. ". Starting from turn zero; the old file is kept as " .. P.path .. ".1"
		local otherWorld = string.find(tostring(detail), "another generated world", 1, true)
		if not otherWorld then
			-- A save refused for its format (a newer runtime's, or not a save) is the
			-- campaign the owner wants back: .1 is overwritten after `backups` rotations,
			-- so it is also kept once where rotation never goes (Dec 1 review).
			local refused = P.refusedPath()
			if not readFile(refused) then
				local text0 = readFile(from)
				if text0 then
					D.try("keep refused save", writeFile, refused, text0)
					text = text .. " and as " .. refused
				end
			end
		end
		if otherWorld then
			-- Expected after a new conversion (every conversion is a new world): a warning,
			-- not counted as an error (dcs.log 2026-11-29 showed errors=1 for it).
			D.warn(text .. " (the save is from an earlier conversion of this campaign)")
		else
			D.err(text)
		end
		return false
	end
	D.log(string.format("persistence: continued from save (start #%d, %.1f campaign hours, %d units stay dead)",
		S.clock.starts, S.clock.elapsed / 3600, detail))
	return true
end

function P.start()
	if not P.available then
		return
	end
	local cfg = RC.config.persistence
	P.save(true) -- proves the folder is writable at start, not an hour later
	D.every("autosave", cfg.saveSeconds, function()
		P.save(false)
	end)
	D.every("backup", cfg.backupMinutes * 60, function()
		P.save(false)
		P.rotateBackups()
	end)
end
