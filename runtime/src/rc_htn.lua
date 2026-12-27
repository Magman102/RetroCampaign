-- rc_htn: port of game/htn.py (the HTN planner), one-for-one.
--
-- A task is a table:
--   primitive: { name=, preconditions = function(self, state) -> bool,
--                effects = function(self, state), execute = function(self, state) }
--   compound:  { name=, methods = function(self, state) -> array of methods },
--              where a method is an array of tasks.
-- Python builds a compound's methods lazily with a generator; here the array is built
-- on the first visit and an index is kept in the history frame. Difference: a Python
-- generator sees effects that earlier tasks of a failed multi-task method left on the
-- original state object; the array does not. No method in the port relies on that.
--
-- As in Python: the plan list is SHARED between a state and its pushed copy (a task
-- appended before a later backtrack stays in the plan), and state:clone() is shallow.

RC.htn = {}
local H = RC.htn

H.MAX_STEPS = 20000 -- safety net; Black Sea needs a few hundred per plan() call

-- Returns { tasks = {primitive...}, endState = state } or nil if nothing can be planned.
function H.plan(rootTask, state)
	local history = {}
	local plan = {}
	local toProcess = { rootTask }
	local resume = nil -- methods of the compound being resumed after a backtrack
	local steps = 0

	local function pop()
		local frame = table.remove(history)
		if not frame then
			return false
		end
		state, toProcess, plan, resume = frame.state, frame.toProcess, frame.plan, frame.methods
		return true
	end

	while #toProcess > 0 do
		steps = steps + 1
		if steps > H.MAX_STEPS then
			error("HTN planner exceeded " .. H.MAX_STEPS .. " steps")
		end
		local task = table.remove(toProcess, 1)
		if task.methods then
			local entry = resume or { list = task:methods(state), index = 0 }
			entry.index = entry.index + 1
			local method = entry.list[entry.index]
			if method then
				-- Push this task back so we resume it when we pop back to this state.
				local remaining = { task }
				for _, t in ipairs(toProcess) do
					remaining[#remaining + 1] = t
				end
				history[#history + 1] = { state = state:clone(), toProcess = remaining, plan = plan, methods = entry }
				resume = nil
				local nextList = {}
				for _, t in ipairs(method) do
					nextList[#nextList + 1] = t
				end
				for _, t in ipairs(toProcess) do
					nextList[#nextList + 1] = t
				end
				toProcess = nextList
			elseif not pop() then
				return nil -- no valid plan
			end
		else
			if task:preconditions(state) then
				task:effects(state)
				plan[#plan + 1] = task
			elseif not pop() then
				-- Python would raise here; it cannot happen (a primitive is only reached
				-- through a compound, which pushed a frame).
				return nil
			end
		end
	end
	return { tasks = plan, endState = state }
end

---------------------------------------------------------------------------
-- Operational (EXT) tasks (plan 11, fix-plan B11): the side's own decisions that are not
-- Retribution's (EstablishForwardBases, PlaceMotorpools, ProtectSupplyRoutes,
-- PositionAirDefenses) run through the same planner with the same structure: a compound
-- whose methods are tried in order, primitives with preconditions, effects and execute.
-- They are planned where they were decided before (rc_ground, rc_defense), on a small
-- state of their own, so their conditions, order and timing are unchanged.
---------------------------------------------------------------------------

local Scratch = {}
Scratch.__index = Scratch

function Scratch:clone()
	local copy = setmetatable({}, Scratch)
	for k, v in pairs(self) do
		copy[k] = v
	end
	return copy
end

-- A state for an operational task: a plain table with clone().
function H.state(fields)
	return setmetatable(fields or {}, Scratch)
end

function H.primitive(name, pre, eff, exec)
	return {
		name = name,
		preconditions = function(_, state) return pre(state) and true or false end,
		effects = function(_, state) if eff then eff(state) end end,
		execute = function(_, state) return exec(state) end,
	}
end

function H.compound(name, methods)
	return { name = name, methods = function(_, state) return methods(state) end }
end

-- Plans `root` on `state` and executes the plan. Returns the names of the tasks run.
H.ext = { runs = 0, executed = {} } -- (tests, log) task name -> times executed
function H.run(root, state)
	H.ext.runs = H.ext.runs + 1
	local result = H.plan(root, state)
	if not result then
		return {}
	end
	local names = {}
	for _, task in ipairs(result.tasks) do
		task:execute(result.endState)
		names[#names + 1] = task.name
		H.ext.executed[task.name] = (H.ext.executed[task.name] or 0) + 1
	end
	return names
end
