-- rc_acecombat_ai: the AI part of the Ace Combat play style (converter/acecombat.py).
--
-- An AI flight with nothing left to attack with goes home: a fighter when its air-to-air
-- missiles are gone, a striker when its bombs, rockets and air-to-ground missiles are gone.
-- MOOSE leaves outofAAMrtb/outofAGMrtb off, so without this a flight stays until its fuel or
-- time is up.
--
-- Full style: loaded after rc_acecombat.lua, whose Unit.getAmmo wrapper gives MOOSE the real
-- loadout under DCS's "Unlimited weapons".
-- `retrocampaign_ace_combat: {ai_only: true}`: loaded alone. Weapons are limited, so DCS's own
-- ammo count is already right: nothing is counted or wrapped here (doing both would count every
-- shot twice). No menus, messages, magazines or event handlers; players are never touched.

RC_ACE = RC_ACE or {}
local A = RC_ACE
A.config = A.config or RC_ACE_CONFIG or {}
A.stats = A.stats or {}
A.stats.aiHome = A.stats.aiHome or 0
local C = A.config

-- Go home when nothing is left to attack with (called from MOOSE's out-of-ammo events).
function A.goHome(fg)
	if C.aiAmmo == false or not fg or not fg.isAI then
		return false
	end
	local okA, now0 = pcall(fg.GetAmmoTot, fg)
	local start = fg.ammo
	if not okA or type(now0) ~= "table" or type(start) ~= "table" then
		return false
	end
	local function attack(a)
		return (a.MissilesAG or 0) + (a.MissilesAS or 0) + (a.Bombs or 0) + (a.Rockets or 0) + (a.Torpedos or 0)
	end
	local striker = attack(start) > 0
	local spent = striker and attack(now0) == 0 or (not striker and (start.MissilesAA or 0) > 0 and (now0.MissilesAA or 0) == 0)
	if not spent or fg.rcAceHome then
		return false
	end
	fg.rcAceHome = true
	fg.rcReason = "out of weapons (Ace Combat AI)"
	A.stats.aiHome = A.stats.aiHome + 1
	local base = fg.destbase or fg.homebase
	pcall(fg.__RTB, fg, -5, base)
	return true
end

if C.aiAmmo ~= false and FLIGHTGROUP then
	for _, ev in ipairs({ "OutOfMissilesAA", "OutOfMissilesAG", "OutOfBombs", "OutOfRockets", "OutOfAmmo" }) do
		local key = "onafter" .. ev
		local orig = FLIGHTGROUP[key]
		FLIGHTGROUP[key] = function(self, ...)
			local okH, home = pcall(A.goHome, self)
			if okH and home then
				return
			end
			if orig then
				return orig(self, ...)
			end
		end
	end
	A.hooked = true
end

env.info("[RC] acecombat: AI " .. (A.hooked and "flights go home when out of weapons"
	or "part off (ai_ammo: false, or no MOOSE)"))
