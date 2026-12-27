-- rc_personality: how each side's commander thinks (owner request, 0.3 pre 2).
--
-- A personality is a set of leanings modelled on a real doctrine. It never replaces
-- Retribution's planner: the HTN still decides which packages are possible, in its
-- own order. The personality only acts around it:
--   taskWeights      which planned packages get the limited launch slots first
--                    (Foothold's per-strategy role weights)
--   aggressiveness   added to Retribution's autoplanner aggressiveness (how close to
--                    a SAM's reach a package may go)
--   stance*          how the force ratio at a front is judged, how long a stance holds
--   shapeFactor      how long the air arm may spend on SEAD/DEAD before assault roles fly
--   mainEffort       what makes an enemy base worth the main effort
--   counterattack    how hard and how long a lost base is fought for
--   defense          how much the side cares for its threatened bases
--   posture          how many aircraft losses per hour make it conserve its air arm
--   supply           how strongly convoys and repairs favour the main effort / defence
--   artilleryRate    chance per live tick that a battery fires (rc_ground)
--   tactics          how its fighters fight (rc_gci, after the owner's Breakwater A2A):
--                    control (0 autonomous .. 1 bound to ground control: commits only
--                    on the ground radar / AEW&C picture and is vectored in), commit
--                    and hand-off ranges, maneuver chance and weights, mass commits,
--                    staying under own SAM cover, DCS missile attack range and ECM,
--                    SEAD flights weapons free only this close to their target
--   operations       how its main effort is fought (rc_ops, after Foothold's director):
--                    operation type weights, feint chance, reassessment, the strike gate
--   raids            how big its strike and runway-attack packages are (rc_commander
--                    C.fulfil): strikeFlights main flights per package, each at least
--                    minFlightSize aircraft when the squadron has them, and escortAll =
--                    SEAD and fighter escorts on every raid and DEAD package, wanted or
--                    not (optional: a missing escort does not scrub the raid)
--   airBudget        extra combat aircraft over the side's budget (air.maxAircraftPerSide
--                    after the player-count stages and the air posture), owner 2026-12-01:
--                    factor 1.25 = 25 % more, only for packages whose target lies within
--                    nearPlayerNm of a player (0: anywhere), so the bigger air war is where
--                    people fly and costs no frame rate elsewhere (rc_air A.overBudget)
--   echelons         follow-on forces over the campaign (rc_balance B.progression; owner
--                    2026-12-17): the AI side's pressure grows growthPerHour per played
--                    hour (at most growthMax) as later echelons arrive, and by `losing` x
--                    the share of its land bases lost (at most losingMax) as reserves are
--                    committed to restore the offensive. Off (0) for every doctrine but
--                    Deep Battle; it never touches a side with players
--   bombers          how it uses heavy bombers (commander.bombers.types): the tasks it
--                    prefers them for and by how much, how far into SAM cover a
--                    bombers-only raid goes (none / over SHORAD / into MERAD with SEAD),
--                    its bomber cell, how many it keeps back, their attack altitude
--
-- Which personality a side gets: RC.config.commander.personality[side] if it is not
-- "auto"; else meta.personality[side] from the converter (--blue-personality ...);
-- else P.guess() from the faction (name, country, era, order of battle).
-- "retribution" is the neutral profile: every leaning off.
-- Pure logic, no DCS calls.

RC.personality = {}
local P = RC.personality
local S = RC.state

-- Every knob at its neutral value. Profiles below only list what they change.
P.NEUTRAL = {
	name = "retribution",
	title = "Retribution default",
	basis = "No doctrine: Retribution's planner as it is.",
	taskWeights = {},
	aggressiveness = 0,
	stanceBias = 1,
	stanceHoldMinutes = 45,
	stanceMargin = 0.15,
	shapeFactor = 1,
	reserveShare = nil, -- nil: commander.reserveShare
	skip = { oca = 1, buildings = 1, bai = 1 }, -- x human.skipChance for optional attacks
	strikeBias = {}, -- building category -> judged-distance factor (< 1: struck sooner)
	mainEffort = { value = 1, airfield = 1, weakness = 1, supply = 1, sam = 1, ownCover = 0, holdFactor = 1 },
	counterattack = { minutes = 30, weight = 80, stanceBonus = 1.2 },
	defense = { weight = 1, extraBarcap = 0, switchRatio = 1.2 },
	posture = { conserveLosses = 0.15, pressure = true },
	airBudget = { factor = 1, nearPlayerNm = 40 },
	supply = { mainEffort = 1.8, defense = 1.6 },
	echelons = { growthPerHour = 0, growthMax = 0, losing = 0, losingMax = 0 },
	artilleryRate = 0.6,
	-- The new layers at middle values (Retribution has neither GCI nor operations).
	tactics = {
		control = 0.5, commitNm = { 40, 60 }, handoffNm = 30, revectorSeconds = 30,
		maneuverChance = 0.15, maneuvers = { DRAG = 1, BRACKET = 1, BEAM = 1, LOW = 1, SPLIT = 1 },
		massCommit = false, underSams = false,
		missileAttack = nil, -- DCS AI.Option.Air.val.MISSILE_ATTACK name; nil: TARGET_THREAT_EST
		ecm = nil, -- DCS ECM_USING value 0..3; nil: the DCS default
		seadFreeNm = nil, seadEarlyChance = 0, -- nil: SEAD flights keep the mission's ROE
		humanError = 1,
	},
	operations = {
		weights = { suppression = 1, isolation = 1, air_assault = 1, ground_push = 1, counterattack = 1, probe = 1 },
		feintChance = 0.2, reassess = true, gate = true,
	},
	-- Package size as Retribution plans it: one main flight, escorts only where the
	-- threat circles want them.
	raids = { strikeFlights = 1, minFlightSize = 0, escortAll = false },
	-- Heavy bombers (commander.bombers.types; owner: "make the usage of bombers behave
	-- differently with each personality"). rc_commander / rc_air:
	--   prefer      task -> NM a bomber squadron counts closer when the commander picks
	--               who flies it (only these tasks prefer bombers; also where their
	--               commander.bombers.minRangeNm applies)
	--   over        the worst air defence over a strike or runway target that a
	--               bombers-only raid still flies into: "none" (wait for DEAD), "low"
	--               (SHORAD and guns: they fly above), "medium" (MERAD too, only with a
	--               SEAD escort; long-range SAMs always stop them)
	--   minFlight   main bomber flights at least this big when the squadron has them
	--   reserveShare of each bomber squadron kept back (nil: the side's reserveShare)
	--   attackFt    strike and runway attacks flown from at least this high
	bombers = {
		prefer = { STRIKE = 250, OCA_RUNWAY = 250, ANTISHIP = 250 },
		over = "low", minFlight = 0, reserveShare = nil, attackFt = 30000,
	},
}

P.PROFILES = {
	-- US Army FM 100-5 (1982) AirLand Battle and the air campaign of 1991 (Warden's
	-- "five rings": leadership, key production, infrastructure, population, forces).
	-- Win the air first, take the enemy's air defences apart in order, strike what
	-- holds the enemy system together, then manoeuvre on the ground with air support.
	airland = {
		title = "AirLand Battle",
		-- B-52 cells of three on the enemy system and on the follow-on forces (FOFA;
		-- the Republican Guard 1991), from high over the point defences.
		bombers = {
			prefer = { STRIKE = 250, OCA_RUNWAY = 250, ANTISHIP = 200, BAI = 200 },
			over = "low", minFlight = 3, attackFt = 30000,
		},
		basis = "US/NATO AirLand Battle (FM 100-5, 1982) and the 1991 air campaign: air superiority and "
			.. "SEAD first, then deep strikes on the enemy system, then the ground offensive.",
		taskWeights = { DEAD = 1.6, SEAD = 1.5, OCA_RUNWAY = 1.5, OCA_AIRCRAFT = 1.4, STRIKE = 1.3, BAI = 1.1,
			CAS = 1.0, ANTISHIP = 1.1 },
		stanceBias = 0.95,
		stanceHoldMinutes = 60,
		shapeFactor = 1.5,
		skip = { oca = 0.5, buildings = 0.7, bai = 1 },
		strikeBias = { power = 0.7, comms = 0.7, commandcenter = 0.7, fuel = 0.8, oil = 0.8 },
		mainEffort = { value = 1.1, airfield = 1.5, weakness = 1, supply = 1, sam = 0.7, ownCover = 0, holdFactor = 1.2 },
		counterattack = { minutes = 30, weight = 60, stanceBonus = 1.15 },
		posture = { conserveLosses = 0.12, pressure = true },
		airBudget = { factor = 1.15, nearPlayerNm = 40 }, -- AirLand: air superiority first, a larger air arm in the fight
		-- AWACS-fed fighters that commit on their own picture and fly their own
		-- intercept; sweeps and pincers; anti-radiation shooters free from far out.
		tactics = {
			control = 0.2, commitNm = { 50, 70 }, handoffNm = 40, revectorSeconds = 30,
			maneuverChance = 0.2, maneuvers = { BRACKET = 3, SPLIT = 2, DRAG = 1, BEAM = 1, LOW = 0 },
			massCommit = false, underSams = false, missileAttack = "HALF_WAY_RMAX_NEZ", ecm = 2,
			seadFreeNm = 45, seadEarlyChance = 0.1, humanError = 0.8,
		},
		-- Suppression and isolation first; strikers wait for SEAD and the CAP; feints.
		operations = {
			weights = { suppression = 1.6, isolation = 1.4, air_assault = 1.0, ground_push = 0.9, counterattack = 0.9,
				probe = 0.7 },
			feintChance = 0.35, reassess = true, gate = true,
		},
	},
	-- Soviet deep operations (Triandafillov, Tukhachevsky; Cold War operational
	-- manoeuvre groups). Mass on a breakthrough sector, keep echelons coming, strike
	-- the enemy's reserves and supply in depth; frontal aviation works for the ground
	-- offensive, the ground-based air defence covers the force. Losses are accepted.
	deep_battle = {
		title = "Deep Battle",
		-- Long-range aviation in regiment raids on the operational depth: airfields first,
		-- then depots, headquarters and the reserves on the move.
		bombers = {
			prefer = { OCA_RUNWAY = 350, STRIKE = 300, ANTISHIP = 300, BAI = 200 },
			over = "low", minFlight = 4, attackFt = 25000,
		},
		basis = "Soviet deep operations (Triandafillov, Tukhachevsky; Cold War OMGs): mass on one breakthrough "
			.. "sector, frontal aviation for the ground battle, strike reserves and supply in depth.",
		aggressiveness = 10,
		taskWeights = { CAS = 1.6, BAI = 1.5, DEAD = 0.9, OCA_RUNWAY = 0.9, OCA_AIRCRAFT = 0.8, STRIKE = 0.7,
			ANTISHIP = 0.8 },
		stanceBias = 1.15,
		stanceHoldMinutes = 75,
		shapeFactor = 0.6,
		reserveShare = 0.15,
		skip = { oca = 1.3, buildings = 1.5, bai = 0.5 },
		mainEffort = { value = 0.8, airfield = 0.8, weakness = 1.5, supply = 1.3, sam = 0.5, ownCover = 0, holdFactor = 1.4 },
		counterattack = { minutes = 30, weight = 70, stanceBonus = 1.25 },
		defense = { weight = 0.9, extraBarcap = 0, switchRatio = 1.3 },
		posture = { conserveLosses = 0.25, pressure = true },
		airBudget = { factor = 1.25, nearPlayerNm = 40 }, -- Deep Battle: mass, echelons committed where the battle is
		supply = { mainEffort = 2.5, defense = 1.4 },
		-- Echelonment (Soviet operational art, 1936 to the 1980s; GSFG's plans for Central
		-- Europe): the first echelon opens the offensive, the second and third (and later
		-- the operational manoeuvre group) are fed in as it goes on, and reserves are thrown
		-- in where the attack stalls or ground is lost, losses accepted. In the air: about
		-- 1 % more pressure per played hour, up to +30 %, and up to +30 % more as its
		-- bases fall. (Tuned in the Autobahn Strips 1970 soak, owner 2026-12-17.)
		echelons = { growthPerHour = 0.01, growthMax = 0.3, losing = 1.0, losingMax = 0.3 },
		artilleryRate = 0.75,
		-- Soviet ground-controlled interception: the fighter is committed and vectored by
		-- the ground controller (no commit without the radar picture), formations
		-- commit together, split and bracket; missiles at maximum range.
		tactics = {
			control = 0.9, commitNm = { 35, 50 }, handoffNm = 25, revectorSeconds = 30,
			maneuverChance = 0.3, maneuvers = { SPLIT = 3, BRACKET = 2, DRAG = 1, LOW = 1, BEAM = 0 },
			massCommit = true, underSams = false, missileAttack = "MAX_RANGE", ecm = 2,
			seadFreeNm = 30, seadEarlyChance = 0.15, humanError = 1.2,
		},
		-- Breakthrough by the ground force with frontal aviation over it; deception
		-- (maskirovka) feints; plans are kept, not reassessed; losses accepted (no gate).
		operations = {
			weights = { suppression = 0.8, isolation = 0.8, air_assault = 1.4, ground_push = 1.7, counterattack = 1.1,
				probe = 0.5 },
			feintChance = 0.4, reassess = false, gate = false,
		},
	},
	-- Israeli doctrine: a short war carried to enemy ground. Operation Focus (1967)
	-- opened with the enemy's air forces on the ground, Mole Cricket 19 (1982) took
	-- an air defence system apart in one afternoon, and 1973 taught immediate
	-- counter-attack. Fast decisions, little patience for attrition.
	preemptive = {
		title = "Pre-emption",
		-- Every heavy aircraft against the enemy's airfields first (Operation Focus);
		-- other targets go to the fighter-bombers.
		bombers = {
			prefer = { OCA_RUNWAY = 400, STRIKE = 150 },
			over = "low", minFlight = 2, attackFt = 25000,
		},
		basis = "Israeli doctrine (Operation Focus 1967, Mole Cricket 19 1982, the 1973 counter-attacks): "
			.. "hit air power first, roll the SAMs back fast, decide quickly, counter-attack at once.",
		aggressiveness = 10,
		taskWeights = { OCA_RUNWAY = 1.8, OCA_AIRCRAFT = 1.8, DEAD = 1.5, SEAD = 1.4, CAS = 1.2, BAI = 1.2,
			STRIKE = 0.9 },
		stanceBias = 1.1,
		stanceHoldMinutes = 40,
		shapeFactor = 0.9,
		skip = { oca = 0.3, buildings = 1.2, bai = 0.8 },
		mainEffort = { value = 1, airfield = 1.3, weakness = 1.3, supply = 1, sam = 1, ownCover = 0, holdFactor = 0.7 },
		counterattack = { minutes = 45, weight = 100, stanceBonus = 1.3 },
		posture = { conserveLosses = 0.10, pressure = true },
		airBudget = { factor = 1.2, nearPlayerNm = 40 }, -- Pre-emption: a strong first blow
		-- Long commits and aggressive pincers; decisions in the cockpit.
		tactics = {
			control = 0.3, commitNm = { 55, 75 }, handoffNm = 35, revectorSeconds = 30,
			maneuverChance = 0.35, maneuvers = { BRACKET = 3, DRAG = 2, LOW = 1, BEAM = 1, SPLIT = 1 },
			massCommit = false, underSams = false, missileAttack = "NEZ_RANGE", ecm = 2,
			seadFreeNm = 35, seadEarlyChance = 0.25, humanError = 0.8,
		},
		-- Air power first (runways), quick reassessment, a gate.
		operations = {
			weights = { suppression = 1.4, isolation = 1.8, air_assault = 1.2, ground_push = 1.0, counterattack = 1.3,
				probe = 0.5 },
			feintChance = 0.3, reassess = true, gate = true,
		},
	},
	-- Fighting under an air defence umbrella for limited aims: Egypt crossing the
	-- canal in October 1973 and holding under its SAM belt, North Vietnam and Serbia
	-- (1999) keeping their air defences alive, Iran's mosaic defence. The air arm is
	-- preserved, the ground force advances only where its own SAMs reach, and what was
	-- lost is fought for.
	umbrella = {
		title = "Air Defence Umbrella",
		-- Bombers are scarce and kept: half held back, never into any SAM cover, used on
		-- ships and the odd strike (Egypt's Tu-16s with stand-off missiles, 1973).
		bombers = {
			prefer = { ANTISHIP = 150, STRIKE = 100 },
			over = "none", minFlight = 0, reserveShare = 0.5, attackFt = 33000,
		},
		basis = "Limited aims under a SAM umbrella (Egypt 1973, North Vietnam, Serbia 1999, Iran's mosaic "
			.. "defence): preserve the air arm, advance only under own air defence, defend and counter-attack.",
		aggressiveness = -5,
		taskWeights = { BARCAP = 1.3, CAS = 1.3, BAI = 1.1, DEAD = 1.0, OCA_RUNWAY = 0.7, OCA_AIRCRAFT = 0.7,
			STRIKE = 0.6, ANTISHIP = 0.9 },
		stanceBias = 0.85,
		stanceHoldMinutes = 60,
		shapeFactor = 0.8,
		skip = { oca = 1.5, buildings = 1.5, bai = 1 },
		mainEffort = { value = 1, airfield = 0.8, weakness = 1.1, supply = 1.2, sam = 1.3, ownCover = 1, holdFactor = 1 },
		counterattack = { minutes = 40, weight = 90, stanceBonus = 1.2 },
		defense = { weight = 1.5, extraBarcap = 1, switchRatio = 1.1 },
		posture = { conserveLosses = 0.12, pressure = false },
		airBudget = { factor = 1, nearPlayerNm = 40 }, -- Umbrella: the SAMs fight, the air arm stays as it is
		supply = { mainEffort = 1.4, defense = 2.2 },
		-- Fighters under their own SAM belt, controlled from the ground; ambushes low
		-- and from the beam, drags that pull the enemy into the SAMs (North Vietnam's
		-- MiGs, Serbia 1999); jammers always on.
		tactics = {
			control = 0.8, commitNm = { 25, 40 }, handoffNm = 20, revectorSeconds = 30,
			maneuverChance = 0.45, maneuvers = { DRAG = 3, LOW = 3, BEAM = 2, BRACKET = 1, SPLIT = 0 },
			massCommit = false, underSams = true, missileAttack = "MAX_RANGE", ecm = 3,
			seadFreeNm = 25, seadEarlyChance = 0.1, humanError = 1.2,
		},
		-- Probes and counter-attacks; little interest in isolation.
		operations = {
			weights = { suppression = 0.7, isolation = 0.5, air_assault = 1.0, ground_push = 0.8, counterattack = 1.6,
				probe = 1.4 },
			feintChance = 0.1, reassess = true, gate = true,
		},
	},
	-- Reconnaissance-fire: the modern Russian way (2014 on): drones and artillery find
	-- and destroy, the ground force grinds forward slowly behind massed fires, aviation
	-- stays over its own air defence and strikes infrastructure from stand-off.
	fires = {
		title = "Reconnaissance-Fire",
		-- Long-range aviation against infrastructure (power, fuel, rail) and kept out of
		-- SAM reach: strikes only where no air defence covers the target.
		bombers = {
			prefer = { STRIKE = 400, OCA_RUNWAY = 150, ANTISHIP = 200 },
			over = "none", minFlight = 2, attackFt = 33000,
		},
		basis = "Modern Russian reconnaissance-fire / reconnaissance-strike practice (2014 on): massed "
			.. "artillery, a slow methodical advance, aviation kept out of enemy SAM reach, strikes on infrastructure.",
		aggressiveness = -10,
		taskWeights = { BAI = 1.3, STRIKE = 1.3, CAS = 0.9, DEAD = 0.8, SEAD = 0.8, OCA_RUNWAY = 0.9,
			OCA_AIRCRAFT = 0.9 },
		stanceBias = 1.0,
		stanceHoldMinutes = 90,
		shapeFactor = 0.8,
		skip = { oca = 1.2, buildings = 0.8, bai = 0.7 },
		strikeBias = { power = 0.6, fuel = 0.7, oil = 0.7, factory = 0.8, ammo = 0.8 },
		mainEffort = { value = 1, airfield = 0.9, weakness = 1.2, supply = 1.5, sam = 1.4, ownCover = 0.5, holdFactor = 1.5 },
		counterattack = { minutes = 30, weight = 50, stanceBonus = 1.1 },
		defense = { weight = 1.1, extraBarcap = 0, switchRatio = 1.2 },
		posture = { conserveLosses = 0.20, pressure = true },
		airBudget = { factor = 1.1, nearPlayerNm = 40 }, -- Reconnaissance-fire: a few more strikers for the fires
		supply = { mainEffort = 2.0, defense = 1.6 },
		artilleryRate = 0.85,
		-- Ground-controlled, short commits over own air defence, stand-off missiles.
		tactics = {
			control = 0.85, commitNm = { 30, 45 }, handoffNm = 25, revectorSeconds = 30,
			maneuverChance = 0.2, maneuvers = { BEAM = 2, DRAG = 1, LOW = 1, BRACKET = 1, SPLIT = 0 },
			massCommit = false, underSams = true, missileAttack = "MAX_RANGE", ecm = 2,
			seadFreeNm = 30, seadEarlyChance = 0.1, humanError = 1,
		},
		-- Fires and a slow ground push; methodical (reassessed, gated).
		operations = {
			weights = { suppression = 1.2, isolation = 1.1, air_assault = 0.8, ground_push = 1.3, counterattack = 1.0,
				probe = 1.0 },
			feintChance = 0.2, reassess = true, gate = true,
		},
	},
	-- The strategic air offensive (owner request, Herbststurm 1990): Linebacker II
	-- (1972), the Desert Storm air campaign (1991), Allied Force (1999). Roll the air
	-- defences back with massed SEAD/DEAD first, then strike the enemy system in depth
	-- with large escorted bomber raids; the ground war waits for the air war.
	air_offensive = {
		title = "Air Offensive",
		basis = "Strategic air offensive (Linebacker II 1972, Desert Storm 1991, Allied Force 1999): massed "
			.. "SEAD/DEAD to roll back the air defences, then large escorted bomber raids on the enemy system in depth.",
		aggressiveness = 5,
		taskWeights = { DEAD = 1.9, SEAD = 1.8, STRIKE = 1.7, OCA_RUNWAY = 1.6, OCA_AIRCRAFT = 1.3, BAI = 1.0,
			CAS = 0.7, ANTISHIP = 1.0 },
		stanceBias = 0.9,
		stanceHoldMinutes = 75,
		shapeFactor = 2.0,
		reserveShare = 0.15,
		skip = { oca = 0.4, buildings = 0.4, bai = 1.2 },
		strikeBias = { power = 0.6, comms = 0.6, commandcenter = 0.6, fuel = 0.7, ware = 0.7, factory = 0.7,
			derrick = 0.7, ammo = 0.8 },
		mainEffort = { value = 1.2, airfield = 1.4, weakness = 1, supply = 1.2, sam = 0.6, ownCover = 0, holdFactor = 1.3 },
		counterattack = { minutes = 30, weight = 50, stanceBonus = 1.1 },
		posture = { conserveLosses = 0.18, pressure = true },
		airBudget = { factor = 1.35, nearPlayerNm = 40 }, -- Air offensive: the air arm is the main effort
		artilleryRate = 0.5,
		-- Two 4-ship strike flights per raid, SEAD and fighters with every one.
		raids = { strikeFlights = 2, minFlightSize = 4, escortAll = true },
		-- The bomber stream is the main weapon (Linebacker II: B-52 cells into SA-2
		-- cover behind Wild Weasels and chaff): raids into medium-SAM cover with a SEAD
		-- escort; long-range SAMs are rolled back first.
		bombers = {
			prefer = { STRIKE = 400, OCA_RUNWAY = 400, ANTISHIP = 250, BAI = 150 },
			over = "medium", minFlight = 3, attackFt = 33000,
		},
		-- AWACS-fed sweeps that commit together ahead of the raid; anti-radiation
		-- shooters weapons free from far out; jammers always on.
		tactics = {
			control = 0.3, commitNm = { 50, 70 }, handoffNm = 40, revectorSeconds = 30,
			maneuverChance = 0.2, maneuvers = { BRACKET = 3, SPLIT = 2, DRAG = 1, BEAM = 1, LOW = 0 },
			massCommit = true, underSams = false, missileAttack = "HALF_WAY_RMAX_NEZ", ecm = 3,
			seadFreeNm = 60, seadEarlyChance = 0.35, humanError = 0.8,
		},
		-- Suppression and isolation above all; strikers gated on their SEAD and CAP.
		operations = {
			weights = { suppression = 2.0, isolation = 1.6, air_assault = 0.6, ground_push = 0.7, counterattack = 0.8,
				probe = 0.5 },
			feintChance = 0.25, reassess = true, gate = true,
		},
	},
}
P.PROFILES.retribution = {}

local function merged(name)
	local profile = P.PROFILES[name] or {}
	local out = {}
	for k, v in pairs(P.NEUTRAL) do
		if type(v) == "table" then
			local t = {}
			for kk, vv in pairs(v) do
				t[kk] = vv
			end
			for kk, vv in pairs(profile[k] or {}) do
				t[kk] = vv
			end
			out[k] = t
		elseif profile[k] ~= nil then
			out[k] = profile[k]
		else
			out[k] = v
		end
	end
	-- Keys the neutral profile leaves nil (reserveShare: "nil = commander.reserveShare")
	-- are the profile's own; pairs() over NEUTRAL never meets them (Dec 1 review).
	for k, v in pairs(profile) do
		if out[k] == nil then
			out[k] = v
		end
	end
	out.name = P.PROFILES[name] and name or "retribution"
	return out
end
P.merged = merged -- (tests)

---------------------------------------------------------------------------
-- Best fit for a faction
---------------------------------------------------------------------------

-- First of `words` found in `text`; words of up to 4 letters must stand alone
-- ("uk" must not match "ukraine", "pla" not "plan").
local function has(text, words)
	for _, w in ipairs(words) do
		if #w <= 4 and string.match(w, "^%a+$") then
			if string.find(text, "%f[%a]" .. w .. "%f[%A]") then
				return w
			end
		elseif string.find(text, w, 1, true) then
			return w
		end
	end
	return nil
end

local function count(t)
	local n = 0
	for _ in pairs(t or {}) do
		n = n + 1
	end
	return n
end

-- ("nva" is left out on purpose: in Retribution's factions it is North Vietnam's army.)
local WARSAW_PACT = { "east german", "german democratic", "gdr", "czechoslovak", "czech", "hungar", "bulgaria",
	"romania", "poland", "polish" }
local US = { "usa", "united states", "usaf", "usmc", "us navy" }
local IRREGULAR = { "insurgent", "taliban", "militia", "toyota" }
local UMBRELLA = { "north korea", "dprk", "egypt", "syria", "iraq", "libya", "algeria", "north vietnam", "vietnam",
	"serbia", "yugoslav", "iran", "cuba", "sudan", "angola", "pakistan" }
local WEST = { "usa", "united states", "usaf", "usmc", "us navy", "u.s.", "america", "uk", "united kingdom",
	"great britain", "britain", "royal", "france", "french", "germany", "german", "canada", "australia",
	"netherlands", "dutch", "belgium", "norway", "denmark", "italy", "spain", "turkey", "greece", "portugal",
	"nato", "japan", "south korea", "taiwan", "sweden", "finland", "saudi", "emirates", "uae", "qatar",
	"kuwait", "bahrain", "oman", "jordan", "new zealand", "china", "chinese", "pla", "people's liberation" }

-- Returns profile name, reason. Pure: only reads the faction table.
function P.guess(faction)
	faction = faction or {}
	local name = tostring(faction.name or "")
	local text = string.lower(name .. " | " .. tostring(faction.country or ""))
	local doctrine = string.lower(tostring(faction.doctrine and faction.doctrine.name or "modern"))
	local year = tonumber(string.match(name, "(%d%d%d%d)"))
	if not year then
		year = (doctrine == "ww2" and 1943) or (doctrine == "coldwar" and 1975) or 2010
	end
	local w = has(text, { "israel", "idf" })
	if w then
		return "preemptive", "Israel: pre-emption and rapid decision"
	end
	if has(text, { "india" }) then
		return "preemptive", "India: Cold Start, fast limited offensives"
	end
	if year < 1946 and has(text, { "german", "germany", "reich", "wehrmacht" }) then
		return "preemptive", "1940s Germany: Bewegungskrieg, a fast decisive war"
	end
	if year < 1946 and has(text, { "japan" }) then
		return "preemptive", "1940s Japan: the opening blow against enemy air and naval power"
	end
	w = has(text, IRREGULAR)
	if w then
		return "retribution", "irregular forces (" .. w .. "): no conventional doctrine"
	end
	-- Before the name lists below, so that "USA 1970 Vietnam War" is not read as Vietnam.
	w = has(text, US)
	if w then
		return "airland", "US forces (" .. w .. "): AirLand Battle / air power"
	end
	if has(text, { "russia", "soviet", "ussr", "russian" }) then
		if year >= 2008 then
			return "fires", "Russia after 2008: reconnaissance-fire"
		end
		return "deep_battle", "Soviet Union / Russia before 2008: deep operations"
	end
	if has(text, { "ukrain", "belarus" }) then
		if year >= 2014 then
			return "fires", "Ukraine/Belarus after 2014: artillery-led, Soviet-school forces"
		end
		return "deep_battle", "Soviet-school forces: deep operations"
	end
	w = has(text, WARSAW_PACT)
	if w then
		if year < 1991 then
			return "deep_battle", "Warsaw Pact (" .. w .. "): Soviet deep operations"
		end
		return "airland", "NATO member (" .. w .. ") after 1991: AirLand doctrine"
	end
	w = has(text, UMBRELLA)
	if w then
		return "umbrella", "Air-defence-centred forces (" .. w .. "): fight under the SAM umbrella"
	end
	w = has(text, WEST)
	if w then
		if w == "china" or w == "chinese" or w == "pla" or w == "people's liberation" then
			return "airland", "China: systems-destruction warfare, strikes on the enemy system first"
		end
		return "airland", "US/NATO-school air force (" .. w .. "): AirLand Battle"
	end
	-- No name match (Retribution's generic task forces, mods): read the order of battle.
	local aircraft = #(faction.aircraft or {})
	local airDefense = #(faction.airDefenseUnits or {})
	local artillery = #(faction.artilleryUnits or {})
	local frontline = #(faction.frontlineUnits or {})
	if aircraft + airDefense + frontline == 0 then
		return "retribution", "no doctrine recognised in the faction"
	end
	local scores = {
		airland = ((#(faction.awacs or {}) > 0) and 1 or 0) + ((#(faction.tankers or {}) > 0) and 1 or 0)
			+ ((count(faction.carriers) > 0) and 1 or 0) + ((aircraft >= 10) and 1 or 0),
		umbrella = ((airDefense > 0 and airDefense >= aircraft) and 1 or 0)
			+ ((aircraft > 0 and #(faction.tankers or {}) == 0) and 1 or 0)
			+ ((aircraft > 0 and #(faction.awacs or {}) == 0) and 0.5 or 0),
		deep_battle = ((frontline >= 12) and 1 or 0) + ((doctrine == "coldwar") and 1 or 0) + ((aircraft < 8) and 0.5 or 0),
		fires = ((artillery >= 4) and 1.5 or 0) + ((doctrine == "modern") and 0.5 or 0) + ((frontline >= 12) and 0.5 or 0),
	}
	local best, bestScore = "retribution", 1.99
	for _, key in ipairs({ "airland", "umbrella", "fires", "deep_battle" }) do
		if scores[key] > bestScore then
			best, bestScore = key, scores[key]
		end
	end
	if best == "retribution" then
		return best, "no doctrine recognised in the faction"
	end
	return best, string.format("order of battle (%d aircraft types, %d air defence, %d artillery types)",
		aircraft, airDefense, artillery)
end

---------------------------------------------------------------------------
-- The personality of a side
---------------------------------------------------------------------------

P.chosen = {} -- side -> { name, reason, traits }

function P.choose(side)
	local cfg = RC.config.commander.personality or {}
	local wanted = cfg[side]
	local name, reason
	if wanted and wanted ~= "auto" then
		name, reason = wanted, "set in the config"
	elseif S.meta and S.meta.personality and S.meta.personality[side] and S.meta.personality[side] ~= "auto" then
		name, reason = S.meta.personality[side], "set by the converter"
	else
		name, reason = P.guess(S.data and S.data.factions and S.data.factions[side])
	end
	if not P.PROFILES[name] then
		reason = "unknown personality '" .. tostring(name) .. "', using retribution"
		name = "retribution"
	end
	P.chosen[side] = { name = name, reason = reason, traits = merged(name) }
	return P.chosen[side]
end

-- Trait table of a side (merged over the neutral profile).
function P.of(side)
	local c = P.chosen[side] or P.choose(side)
	return c.traits
end

function P.describe(side)
	local c = P.chosen[side] or P.choose(side)
	local t = c.traits
	local faction = S.data and S.data.factions and S.data.factions[side]
	return string.format("commander %s (%s): personality %s [%s] - %s", side,
		tostring(faction and faction.name or "?"), t.name, c.reason, t.title or "")
end

function P.reset()
	P.chosen = {}
end
